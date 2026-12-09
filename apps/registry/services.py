"""บริการดึงข้อมูลทะเบียนพาณิชย์ จ.อุบลราชธานี และปฏิทินวันหยุดปี 2025 จาก sim-registry"""

import logging
import math
import random
import re
import time
from typing import Any, Literal, Mapping
from urllib.parse import quote, quote_plus

from django.core.cache import cache
from django.db import transaction
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import (
    RegistryDataQuality,
    RegistryEstablishmentRecord,
    RegistryHolidayRecord,
    RegistryIssue,
    RegistryUbonReportResponse,
)
from core.settings import settings

from . import parsers
from .models import RegistryEstablishment, RegistryHoliday, RegistrySyncMeta

logger = logging.getLogger(__name__)

UBON_PROVINCE_TH = "อุบลราชธานี"
REGISTRY_CACHE_TIMEOUT = 60 * 15
REGISTRY_DB_FALLBACK_CACHE_TIMEOUT = 60
SEARCH_PAGE_SIZE = 100
MAX_SEARCH_PAGES = 50
MAX_TRANSIENT_RETRIES = 3
RETRY_BASE_DELAY_SEC = 0.35
RETRYABLE_ERROR_MARKERS = (
    "HTTP Error 502",
    "HTTP Error 503",
    "HTTP Error 504",
    "HTTP Error 429",
    "Request timeout",
    "Network error",
)
HOST_OUTAGE_MARKERS = (
    "Request timeout",
    "Network error",
    "HTTP Error 429",
)


def _cache_key(province: str, year: int) -> str:
    return f"registry:province_{province}:year_{year}:v1"


def sanitize_error(message: str) -> str:
    sanitized = message
    for secret in (settings.X_API_Key, settings.client_secret):
        if secret:
            for variant in (secret, quote(secret, safe=""), quote_plus(secret)):
                if variant and variant in sanitized:
                    sanitized = sanitized.replace(variant, "[REDACTED]")
    sanitized = re.sub(
        r"(Bearer\s+)[^\s'\"]+",
        r"\1[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )
    if len(sanitized) > 240:
        sanitized = sanitized[:240] + "..."
    return sanitized


def _get_with_retry(url: str, params: Mapping[str, Any] | None = None) -> Any:
    for attempt in range(MAX_TRANSIENT_RETRIES + 1):
        try:
            return http_client.get(url, params=params)
        except RuntimeError as exc:
            msg = str(exc)
            is_retryable = any(marker in msg for marker in RETRYABLE_ERROR_MARKERS)
            if is_retryable and attempt < MAX_TRANSIENT_RETRIES:
                delay = RETRY_BASE_DELAY_SEC * (attempt + 1) + random.uniform(0.0, 0.2)
                if "HTTP Error 429" in msg:
                    delay = max(delay, 2.0 * (attempt + 1))
                time.sleep(delay)
                continue
            raise RuntimeError(sanitize_error(msg)) from None

    raise RuntimeError(f"เรียก {url} ไม่สำเร็จหลังลองซ้ำ {MAX_TRANSIENT_RETRIES} ครั้ง")


def _fetch_establishments_via_search_api(
    base_url: str,
    province: str,
) -> tuple[list[RegistryEstablishmentRecord], list[RegistryIssue]]:
    pages: list[dict[str, Any]] = []
    page = 1
    total_pages = 1

    while page <= total_pages:
        if page > MAX_SEARCH_PAGES:
            raise ValueError(
                f"จำนวนหน้าของ /api/search ({total_pages} หน้า) เกินเพดานความปลอดภัย {MAX_SEARCH_PAGES} หน้า"
            )
        resp = _get_with_retry(
            f"{base_url}/api/search",
            params={"province": province, "page": page, "page_size": SEARCH_PAGE_SIZE},
        )
        try:
            payload = resp.json()
        except ValueError:
            raise ValueError("แปลงข้อมูล JSON จาก /api/search ไม่สำเร็จ") from None

        if not isinstance(payload, dict):
            raise ValueError("ผลลัพธ์จาก /api/search ไม่ใช่อ็อบเจกต์ JSON")

        if page == 1:
            total = payload.get("ผลลัพธ์ทั้งหมด")
            raw_per_page = payload.get("จำนวนต่อหน้า")
            per_page = SEARCH_PAGE_SIZE if raw_per_page is None else raw_per_page
            if (
                isinstance(total, bool)
                or not isinstance(total, int)
                or total < 0
                or isinstance(per_page, bool)
                or not isinstance(per_page, int)
                or per_page <= 0
            ):
                raise ValueError("ข้อมูลเมตาการแบ่งหน้าของ /api/search ไม่ถูกต้อง")
            total_pages = max(1, math.ceil(total / per_page)) if total > 0 else 1
            if total_pages > MAX_SEARCH_PAGES:
                raise ValueError(
                    f"จำนวนหน้าทั้งหมดจาก /api/search ({total_pages} หน้า) เกินเพดาน {MAX_SEARCH_PAGES} หน้า"
                )

        pages.append(payload)
        items = payload.get("ข้อมูล")
        if not isinstance(items, list) or len(items) == 0:
            break
        page += 1

    return parsers.parse_registry_search_pages(pages, province=province)


def _fetch_from_api(province: str, year: int) -> RegistryUbonReportResponse:
    base_url = settings.service_registry.rstrip("/")
    all_issues: list[RegistryIssue] = []
    est_source: Literal["csv_cp874", "search_api_json"] = "csv_cp874"
    nationwide_rows = 0

    try:
        csv_resp = _get_with_retry(f"{base_url}/download/commerce_registry.csv")
        establishments, nationwide_rows, est_issues = parsers.parse_registry_csv_bytes(
            csv_resp.content,
            province=province,
        )
        all_issues.extend(est_issues)
    except (RuntimeError, ValueError, ValidationError) as csv_exc:
        if isinstance(csv_exc, RuntimeError) and any(
            marker in str(csv_exc) for marker in HOST_OUTAGE_MARKERS
        ):
            raise
        csv_reason = sanitize_error(str(csv_exc))
        logger.warning(
            "ดึงไฟล์ commerce_registry.csv ไม่สำเร็จ (%s) — สลับไปใช้ /api/search สำรอง",
            csv_reason,
        )
        establishments, search_issues = _fetch_establishments_via_search_api(
            base_url=base_url,
            province=province,
        )
        est_source = "search_api_json"
        all_issues.append(
            RegistryIssue(
                record_key="commerce_registry.csv",
                issue_type="source_fallback_search_api",
                detail=f"สลับไปดึงข้อมูลผ่าน /api/search แทนไฟล์ CSV ({csv_reason})",
            )
        )
        all_issues.extend(search_issues)

    if not establishments:
        raise ValueError(f"ไม่พบข้อมูลทะเบียนพาณิชย์ของจังหวัด {province} จากต้นทาง")

    hol_resp = _get_with_retry(f"{base_url}/download/holidays.csv")
    holidays, hol_all_years, hol_issues = parsers.parse_holidays_csv_bytes(
        hol_resp.content,
        year=year,
    )
    if not holidays:
        raise ValueError(f"ไม่พบข้อมูลวันหยุดสำหรับปี {year} ใน holidays.csv")
    all_issues.extend(hol_issues)

    quality = parsers.build_quality(
        establishments=establishments,
        holidays=holidays,
        issues=all_issues,
        establishment_source=est_source,
        nationwide_csv_rows=nationwide_rows,
        holiday_total_rows_all_years=hol_all_years,
    )
    return RegistryUbonReportResponse(
        province=province,
        holiday_year=year,
        establishments=establishments,
        holidays=holidays,
        data_quality=quality,
    )


def _save_to_db(report: RegistryUbonReportResponse) -> RegistryUbonReportResponse:
    with transaction.atomic():
        RegistryEstablishment.objects.filter(province=report.province).delete()
        RegistryEstablishment.objects.bulk_create(
            [
                RegistryEstablishment(
                    source_seq=e.source_seq,
                    registration_no=e.registration_no,
                    branch_no=e.branch_no,
                    entity_type=e.entity_type,
                    owner_name=e.owner_name,
                    store_name=e.store_name,
                    tsic_code=e.tsic_code,
                    business_type_th=e.business_type_th,
                    address_th=e.address_th,
                    district_th=e.district_th,
                    subdistrict_th=e.subdistrict_th,
                    province=e.province,
                    latitude=e.latitude,
                    longitude=e.longitude,
                    registered_date=e.registered_date,
                    status=e.status,
                    dissolved_date=e.dissolved_date,
                )
                for e in report.establishments
            ],
            batch_size=500,
        )

        RegistryHoliday.objects.filter(holiday_date__year=report.holiday_year).delete()
        RegistryHoliday.objects.bulk_create(
            [
                RegistryHoliday(
                    holiday_date=h.holiday_date,
                    holiday_name=h.holiday_name,
                    holiday_type=h.holiday_type,
                )
                for h in report.holidays
            ],
            batch_size=500,
        )

        meta, _ = RegistrySyncMeta.objects.update_or_create(
            province=report.province,
            holiday_year=report.holiday_year,
            defaults={
                "establishment_count": len(report.establishments),
                "holiday_count": len(report.holidays),
                "quality": report.data_quality.model_dump(mode="json"),
            },
        )
    return report.model_copy(update={"synced_at": meta.synced_at})


def _load_from_db(
    province: str,
    year: int,
    upstream_warning: str | None = None,
) -> RegistryUbonReportResponse | None:
    meta = RegistrySyncMeta.objects.filter(province=province, holiday_year=year).first()
    if meta is None or meta.establishment_count == 0:
        return None

    db_ests = list(
        RegistryEstablishment.objects.filter(province=province).order_by("source_seq")
    )
    db_hols = list(
        RegistryHoliday.objects.filter(holiday_date__year=year).order_by(
            "holiday_date", "holiday_name"
        )
    )

    return RegistryUbonReportResponse(
        province=province,
        holiday_year=year,
        establishments=[
            RegistryEstablishmentRecord(
                source_seq=e.source_seq,
                registration_no=e.registration_no,
                branch_no=e.branch_no,
                entity_type=e.entity_type,
                owner_name=e.owner_name,
                store_name=e.store_name,
                tsic_code=e.tsic_code,
                business_type_th=e.business_type_th,
                address_th=e.address_th,
                district_th=e.district_th,
                subdistrict_th=e.subdistrict_th,
                province=e.province,
                latitude=e.latitude,
                longitude=e.longitude,
                registered_date=e.registered_date,
                status=e.status,
                dissolved_date=e.dissolved_date,
            )
            for e in db_ests
        ],
        holidays=[
            RegistryHolidayRecord(
                holiday_date=h.holiday_date,
                holiday_name=h.holiday_name,
                holiday_type=h.holiday_type,
            )
            for h in db_hols
        ],
        data_quality=RegistryDataQuality.model_validate(meta.quality or {}),
        synced_at=meta.synced_at,
        upstream_warning=upstream_warning,
    )


def get_registry_ubon_data(
    year: int = 2025,
    force_refresh: bool = False,
) -> tuple[RegistryUbonReportResponse, str]:
    """คืน (report, data_from) โดย data_from เป็น 'cache' | 'database' | 'api'"""
    province = UBON_PROVINCE_TH
    key = _cache_key(province, year)

    if not force_refresh:
        cached = cache.get(key)
        if cached is not None:
            return cached, "cache"
        existing = _load_from_db(province=province, year=year)
        if existing is not None:
            cache.set(key, existing, timeout=REGISTRY_CACHE_TIMEOUT)
            return existing, "database"

    try:
        fetched = _fetch_from_api(province=province, year=year)
        existing_meta = RegistrySyncMeta.objects.filter(
            province=province,
            holiday_year=year,
        ).first()
        if existing_meta is not None and (
            len(fetched.establishments) < existing_meta.establishment_count
            or len(fetched.holidays) < existing_meta.holiday_count
        ):
            raise RuntimeError(
                f"ข้อมูลต้นทางส่งมาไม่ครบ ({len(fetched.establishments)}/{existing_meta.establishment_count} กิจการ, "
                f"{len(fetched.holidays)}/{existing_meta.holiday_count} วันหยุด)"
            )
        saved = _save_to_db(fetched)
        cache.set(key, saved, timeout=REGISTRY_CACHE_TIMEOUT)
        return saved, "api"
    except (RuntimeError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูลทะเบียนพาณิชย์ไม่ผ่านการตรวจสอบ Schema ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = sanitize_error(raw_msg)
        logger.warning(
            "ดึงข้อมูลทะเบียนพาณิชย์สดไม่สำเร็จ (%s): ตรวจสอบข้อมูลสำรองในฐานข้อมูล",
            safe_reason,
        )

        fallback = _load_from_db(
            province=province,
            year=year,
            upstream_warning=(
                f"ดึงข้อมูลทะเบียนพาณิชย์สดจากต้นทางไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
            ),
        )
        if fallback is not None:
            cache.set(key, fallback, timeout=REGISTRY_DB_FALLBACK_CACHE_TIMEOUT)
            return fallback, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลทะเบียนพาณิชย์จังหวัด {province} ได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from None
