"""ดึงข้อมูลผู้ใช้งานเสาสัญญาณมือถือรายชั่วโมง จ.อุบลราชธานี จาก sim-telecom (503 Retry + Concurrent Gzip + SQLite)"""

import logging
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from typing import Any
from urllib.parse import quote, quote_plus

from django.core.cache import cache
from django.db import transaction
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import (
    TelcoDataQuality,
    TelcoFileEntry,
    TelcoFootfallRecord,
    TelcoIssue,
    TelcoTowerRecord,
    TelcoUbonReportResponse,
)
from core.settings import settings

from . import parsers
from .models import TelcoFootfall, TelcoSyncMeta, TelcoTower
from .parsers import TH_TZ

logger = logging.getLogger(__name__)

UBON_PROVINCE_CODE = "34"
TELCO_CACHE_TIMEOUT = 60 * 15
TELCO_DB_FALLBACK_CACHE_TIMEOUT = 60
CONCURRENT_FILE_WORKERS = 8
MAX_TRANSIENT_RETRIES = 6
RETRY_BASE_DELAY_SEC = 0.35
RETRYABLE_ERROR_MARKERS = (
    "HTTP Error 503",
    "HTTP Error 502",
    "HTTP Error 504",
    "HTTP Error 429",
    "Request timeout",
    "Network error",
)


def _cache_key(province_code: str, year: int) -> str:
    return f"telco:province_{province_code}:year_{year}:v1"


def sanitize_error(message: str) -> str:
    sanitized = message
    api_key = settings.X_API_Key
    if api_key:
        for variant in (api_key, quote(api_key, safe=""), quote_plus(api_key)):
            if variant and variant in sanitized:
                sanitized = sanitized.replace(variant, "[REDACTED]")
    sanitized = re.sub(
        r"(Bearer\s+)[A-Za-z0-9._\-+/=~%]+",
        r"\1[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )
    if len(sanitized) > 240:
        sanitized = sanitized[:240] + "..."
    return sanitized


def _get_with_retry(url: str) -> Any:
    headers = {"Authorization": f"Bearer {settings.X_API_Key}"}
    for attempt in range(MAX_TRANSIENT_RETRIES + 1):
        try:
            return http_client.get(url, headers=headers)
        except RuntimeError as exc:
            msg = str(exc)
            is_retryable = any(marker in msg for marker in RETRYABLE_ERROR_MARKERS)
            if is_retryable and attempt < MAX_TRANSIENT_RETRIES:
                delay = RETRY_BASE_DELAY_SEC * (attempt + 1) + random.uniform(0.0, 0.2)
                if "HTTP Error 429" in msg:
                    delay = max(delay, 3.0 * (attempt + 1))
                time.sleep(delay)
                continue
            raise RuntimeError(sanitize_error(msg)) from None

    raise RuntimeError(f"เรียก {url} ไม่สำเร็จหลังลองซ้ำ {MAX_TRANSIENT_RETRIES} ครั้ง")


def _get_json_with_retry(url: str) -> Any:
    resp = _get_with_retry(url)
    try:
        return resp.json()
    except ValueError:
        raise ValueError(f"แปลงข้อมูล JSON จาก {url} ไม่สำเร็จ") from None


def _download_and_parse_file(
    base_url: str,
    entry: TelcoFileEntry,
    target_tower_ids: set[str],
    year: int,
) -> tuple[list[TelcoFootfallRecord], list[TelcoIssue]]:
    resp = _get_with_retry(f"{base_url}/v1/files/{entry.name}")
    raw_bytes = resp.content
    if not isinstance(raw_bytes, (bytes, bytearray)):
        raise ValueError(f"เนื้อหาไฟล์ {entry.name} ไม่ใช่ข้อมูลไบนารี")
    return parsers.parse_footfall_gzip_bytes(
        bytes(raw_bytes),
        file_name=entry.name,
        target_tower_ids=target_tower_ids,
        year=year,
    )


def _fetch_from_api(province_code: str, year: int) -> TelcoUbonReportResponse:
    base_url = settings.service_telco.rstrip("/")

    towers_payload = _get_json_with_retry(f"{base_url}/v1/towers")
    towers = parsers.parse_towers(towers_payload, province_code=province_code)
    if not towers:
        raise ValueError(f"ไม่พบเสาสัญญาณมือถือของรหัสจังหวัด {province_code}")

    files_payload = _get_json_with_retry(f"{base_url}/v1/files")
    selected_files, missing_files, file_issues = parsers.select_files_for_thai_year(
        files_payload, year=year
    )
    if not selected_files:
        raise ValueError(f"ไม่พบไฟล์ข้อมูลรายวันสำหรับปี {year} ใน /v1/files")

    target_ids = {t.tower_id for t in towers}
    expected_files = (date(year, 12, 31) - date(year - 1, 12, 31)).days + 1

    raw_records: list[TelcoFootfallRecord] = []
    all_issues: list[TelcoIssue] = list(file_issues)
    file_results: list[tuple[str, list[TelcoFootfallRecord], list[TelcoIssue]]] = []

    workers = min(CONCURRENT_FILE_WORKERS, len(selected_files))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = {
            executor.submit(
                _download_and_parse_file, base_url, entry, target_ids, year
            ): entry
            for entry in selected_files
        }
        try:
            for fut in as_completed(futures):
                entry = futures[fut]
                recs, iss = fut.result()
                file_results.append((entry.name, recs, iss))
        except Exception:
            for pending in futures:
                pending.cancel()
            raise

    # เรียงผลลัพธ์ตามชื่อไฟล์ก่อนรวม เพื่อให้การตัดแถวซ้ำข้ามไฟล์ได้ผลลัพธ์คงที่เสมอ
    file_results.sort(key=lambda item: item[0])
    for _, recs, iss in file_results:
        raw_records.extend(recs)
        all_issues.extend(iss)

    # เรียงลำดับและตัดแถวซ้ำข้ามไฟล์ (ถ้ามี)
    raw_records.sort(key=lambda r: (r.tower_id, r.hour_start))
    deduped: list[TelcoFootfallRecord] = []
    seen_keys: set[tuple[str, datetime]] = set()
    for rec in raw_records:
        k = (rec.tower_id, rec.hour_start)
        if k in seen_keys:
            all_issues.append(
                TelcoIssue(
                    tower_id=rec.tower_id,
                    period_label=rec.hour_start.strftime("%Y-%m-%d %H:%M"),
                    issue_type="duplicate_hour",
                    detail="พบข้อมูลซ้ำในชั่วโมงเดียวกัน — เก็บแถวแรก",
                )
            )
            continue
        seen_keys.add(k)
        deduped.append(rec)

    quality = parsers.build_quality(
        towers=towers,
        readings=deduped,
        issues=all_issues,
        year=year,
        expected_files=expected_files,
        fetched_files=len(selected_files),
        missing_files=missing_files,
    )
    return TelcoUbonReportResponse(
        province_code=province_code,
        year=year,
        towers=towers,
        readings=deduped,
        data_quality=quality,
    )


def _save_to_db(report: TelcoUbonReportResponse) -> TelcoUbonReportResponse:
    th_start = datetime(report.year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(report.year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)

    with transaction.atomic():
        tower_objs: dict[str, TelcoTower] = {}
        for t in report.towers:
            obj, _ = TelcoTower.objects.update_or_create(
                tower_id=t.tower_id,
                defaults=t.model_dump(exclude={"tower_id"}),
            )
            tower_objs[t.tower_id] = obj

        TelcoFootfall.objects.filter(
            tower__province_code=report.province_code,
            hour_start__gte=th_start,
            hour_start__lt=th_end,
        ).delete()

        TelcoTower.objects.filter(
            province_code=report.province_code,
            footfalls__isnull=True,
        ).exclude(tower_id__in=tower_objs.keys()).delete()

        TelcoFootfall.objects.bulk_create(
            [
                TelcoFootfall(
                    tower=tower_objs[r.tower_id],
                    hour_start=r.hour_start,
                    active_users=r.active_users,
                )
                for r in report.readings
            ],
            batch_size=1000,
        )

        meta, _ = TelcoSyncMeta.objects.update_or_create(
            province_code=report.province_code,
            year=report.year,
            defaults={
                "tower_count": len(report.towers),
                "reading_count": len(report.readings),
                "fetched_files": report.data_quality.fetched_files,
                "quality": report.data_quality.model_dump(mode="json"),
            },
        )
    return report.model_copy(update={"synced_at": meta.synced_at})


def _load_from_db(
    province_code: str,
    year: int,
    upstream_warning: str | None = None,
) -> TelcoUbonReportResponse | None:
    meta = TelcoSyncMeta.objects.filter(province_code=province_code, year=year).first()
    if meta is None or meta.tower_count == 0:
        return None

    th_start = datetime(year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)

    db_towers = list(TelcoTower.objects.filter(province_code=province_code))
    db_readings = list(
        TelcoFootfall.objects.filter(
            tower__province_code=province_code,
            hour_start__gte=th_start,
            hour_start__lt=th_end,
        )
        .select_related("tower")
        .order_by("tower__tower_id", "hour_start")
    )

    return TelcoUbonReportResponse(
        province_code=province_code,
        year=year,
        towers=[
            TelcoTowerRecord(
                tower_id=t.tower_id,
                province_code=t.province_code,
                operator=t.operator,
                technology=t.technology,
                latitude=t.latitude,
                longitude=t.longitude,
                installed_date=t.installed_date,
            )
            for t in db_towers
        ],
        readings=[
            TelcoFootfallRecord(
                tower_id=r.tower.tower_id,
                hour_start=r.hour_start.astimezone(TH_TZ),
                active_users=r.active_users,
            )
            for r in db_readings
        ],
        data_quality=TelcoDataQuality.model_validate(meta.quality or {}),
        synced_at=meta.synced_at,
        upstream_warning=upstream_warning,
    )


def get_telco_ubon_data(
    year: int = 2025,
    force_refresh: bool = False,
) -> tuple[TelcoUbonReportResponse, str]:
    """คืน (report, data_from) โดย data_from เป็น "cache" | "database" | "api" """
    province_code = UBON_PROVINCE_CODE
    key = _cache_key(province_code, year)

    if not force_refresh:
        cached = cache.get(key)
        if cached is not None:
            return cached, "cache"
        existing = _load_from_db(province_code=province_code, year=year)
        if existing is not None:
            cache.set(key, existing, timeout=TELCO_CACHE_TIMEOUT)
            return existing, "database"

    try:
        fetched = _fetch_from_api(province_code=province_code, year=year)
        existing_meta = TelcoSyncMeta.objects.filter(
            province_code=province_code, year=year
        ).first()
        if existing_meta is not None and (
            fetched.data_quality.fetched_files < existing_meta.fetched_files
            or len(fetched.towers) < existing_meta.tower_count
        ):
            raise RuntimeError(
                f"ข้อมูลต้นทางส่งมาไม่ครบ ({fetched.data_quality.fetched_files}/{existing_meta.fetched_files} ไฟล์, "
                f"{len(fetched.towers)}/{existing_meta.tower_count} เสา)"
            )
        saved = _save_to_db(fetched)
        cache.set(key, saved, timeout=TELCO_CACHE_TIMEOUT)
        return saved, "api"
    except (RuntimeError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูลเสาสัญญาณมือถือไม่ผ่านการตรวจสอบ Schema ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = sanitize_error(raw_msg)
        logger.warning(
            "ดึงข้อมูลเสาสัญญาณมือถือสดไม่สำเร็จ (%s): ตรวจสอบข้อมูลสำรองในฐานข้อมูล",
            safe_reason,
        )

        fallback = _load_from_db(
            province_code=province_code,
            year=year,
            upstream_warning=(
                f"ดึงข้อมูลเสาสัญญาณมือถือสดจาก API ไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
            ),
        )
        if fallback is not None:
            cache.set(key, fallback, timeout=TELCO_DB_FALLBACK_CACHE_TIMEOUT)
            return fallback, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลเสาสัญญาณมือถือรหัสจังหวัด {province_code} ได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from None
