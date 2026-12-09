"""บริการดึงข้อมูลสถานีดับเพลิงและเหตุเพลิงไหม้ Legacy XML รายเดือน (พ.ศ.) จ.อุบลราชธานี จาก sim-fire"""

import logging
import random
import re
import time
from datetime import datetime
from typing import Any, Mapping
from urllib.parse import quote, quote_plus

from django.core.cache import cache
from django.db import DatabaseError, transaction
from django.db.models import Q
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import (
    FireDataQuality,
    FireIncidentRecord,
    FireIssue,
    FireStationRecord,
    FireUbonReportResponse,
)
from core.settings import settings

from . import parsers
from .models import FireIncident, FireStation, FireSyncMeta
from .parsers import TH_TZ

logger = logging.getLogger(__name__)

UBON_PROVINCE_TH = "อุบลราชธานี"
FIRE_CACHE_TIMEOUT = 60 * 15
FIRE_DB_FALLBACK_CACHE_TIMEOUT = 60
MAX_TRANSIENT_RETRIES = 4
RETRY_BASE_DELAY_SEC = 0.35
RETRYABLE_ERROR_MARKERS = (
    "HTTP Error 502",
    "HTTP Error 503",
    "HTTP Error 504",
    "HTTP Error 429",
    "Request timeout",
    "Network error",
)


def _cache_key(province: str, year: int) -> str:
    return f"fire:province_{province}:year_{year}:v1"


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


def _get_bytes_with_retry(
    url: str,
    params: Mapping[str, Any] | None = None,
) -> bytes:
    headers = {"X-API-Key": settings.X_API_Key}
    for attempt in range(MAX_TRANSIENT_RETRIES + 1):
        try:
            resp = http_client.get(url, params=params, headers=headers)
            raw = resp.content
            if not isinstance(raw, (bytes, bytearray)):
                raise ValueError(f"ผลลัพธ์จาก {url} ไม่ใช่ข้อมูลไบต์ XML")
            return bytes(raw)
        except RuntimeError as exc:
            msg = str(exc)
            is_retryable = any(marker in msg for marker in RETRYABLE_ERROR_MARKERS)
            if is_retryable and attempt < MAX_TRANSIENT_RETRIES:
                delay = RETRY_BASE_DELAY_SEC * (attempt + 1) + random.uniform(0.0, 0.2)
                if "HTTP Error 429" in msg:
                    delay = max(delay, 2.5 * (attempt + 1))
                time.sleep(delay)
                continue
            raise RuntimeError(sanitize_error(msg)) from None

    raise RuntimeError(f"เรียก {url} ไม่สำเร็จหลังลองซ้ำ {MAX_TRANSIENT_RETRIES} ครั้ง")


def _fetch_from_api(province: str, year: int) -> FireUbonReportResponse:
    base_url = settings.service_fire.rstrip("/")
    year_be = year + 543

    stations_raw = _get_bytes_with_retry(f"{base_url}/ws/stations.xml")
    stations, nationwide_stations = parsers.parse_stations_xml_bytes(
        stations_raw,
        province=province,
    )
    if not stations:
        raise ValueError(f"ไม่พบสถานีดับเพลิงของจังหวัด {province} ใน /ws/stations.xml")

    valid_station_ids = {s.station_id for s in stations}
    raw_incidents: list[FireIncidentRecord] = []
    all_issues: list[FireIssue] = []
    nationwide_incidents = 0
    zero_ubon_months: list[str] = []
    fetched_months = 0

    for m in range(1, 13):
        be_month = f"{year_be}-{m:02d}"
        inc_raw = _get_bytes_with_retry(
            f"{base_url}/ws/incidents.xml",
            params={"month": be_month},
        )
        m_recs, m_nationwide, m_issues = parsers.parse_incidents_xml_bytes(
            inc_raw,
            expected_be_month=be_month,
            province=province,
            valid_station_ids=valid_station_ids,
        )
        fetched_months += 1
        nationwide_incidents += m_nationwide
        if not m_recs:
            zero_ubon_months.append(be_month)
        raw_incidents.extend(m_recs)
        all_issues.extend(m_issues)

    if not raw_incidents:
        raise ValueError(
            f"ไม่พบข้อมูลเหตุเพลิงไหม้ของจังหวัด {province} ตลอดทั้งปี พ.ศ. {year_be}"
        )

    clustered, cluster_issues = parsers.assign_duplicate_clusters(raw_incidents)
    all_issues.extend(cluster_issues)

    quality = parsers.build_quality(
        stations=stations,
        incidents=clustered,
        issues=all_issues,
        fetched_months=fetched_months,
        expected_months=12,
        nationwide_station_count=nationwide_stations,
        nationwide_incident_rows=nationwide_incidents,
        zero_ubon_months=zero_ubon_months,
    )
    return FireUbonReportResponse(
        province=province,
        year=year,
        year_be=year_be,
        stations=stations,
        incidents=clustered,
        data_quality=quality,
    )


def _save_to_db(report: FireUbonReportResponse) -> FireUbonReportResponse:
    th_start = datetime(report.year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(report.year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)

    with transaction.atomic():
        st_objs: dict[str, FireStation] = {}
        for st in report.stations:
            obj, _ = FireStation.objects.update_or_create(
                station_id=st.station_id,
                defaults=st.model_dump(exclude={"station_id"}),
            )
            st_objs[st.station_id] = obj

        incoming_ids = {r.incident_id for r in report.incidents}
        FireIncident.objects.filter(
            Q(
                province_name_th=report.province,
                reported_at__gte=th_start,
                reported_at__lt=th_end,
            )
            | Q(incident_id__in=incoming_ids)
        ).delete()

        FireStation.objects.filter(
            province_name_th=report.province,
            incidents__isnull=True,
        ).exclude(station_id__in=st_objs.keys()).delete()

        FireIncident.objects.bulk_create(
            [
                FireIncident(
                    station=st_objs[r.station_id],
                    incident_id=r.incident_id,
                    reported_at=r.reported_at,
                    report_channel=r.report_channel,
                    latitude=r.latitude,
                    longitude=r.longitude,
                    coords_swapped=r.coords_swapped,
                    province_name_th=r.province_name_th,
                    incident_type=r.incident_type,
                    cause=r.cause,
                    response_minutes=r.response_minutes,
                    duration_minutes=r.duration_minutes,
                    injuries=r.injuries,
                    deaths=r.deaths,
                    damage_baht=r.damage_baht,
                    cluster_primary_id=r.cluster_primary_id,
                    is_duplicate_report=r.is_duplicate_report,
                )
                for r in report.incidents
            ],
            batch_size=500,
        )

        meta, _ = FireSyncMeta.objects.update_or_create(
            province=report.province,
            year=report.year,
            defaults={
                "fetched_months": report.data_quality.fetched_months,
                "station_count": len(report.stations),
                "incident_count": len(report.incidents),
                "unique_event_count": report.data_quality.unique_event_count,
                "quality": report.data_quality.model_dump(mode="json"),
            },
        )
    return report.model_copy(update={"synced_at": meta.synced_at})


def _load_from_db(
    province: str,
    year: int,
    upstream_warning: str | None = None,
) -> FireUbonReportResponse | None:
    meta = FireSyncMeta.objects.filter(province=province, year=year).first()
    if meta is None or meta.station_count == 0 or meta.incident_count == 0:
        return None

    th_start = datetime(year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)

    db_stations = list(
        FireStation.objects.filter(province_name_th=province).order_by("station_id")
    )
    db_incidents = list(
        FireIncident.objects.filter(
            province_name_th=province,
            reported_at__gte=th_start,
            reported_at__lt=th_end,
        )
        .select_related("station")
        .order_by("reported_at", "incident_id")
    )
    if not db_stations or not db_incidents:
        return None

    return FireUbonReportResponse(
        province=province,
        year=year,
        year_be=year + 543,
        stations=[
            FireStationRecord(
                station_id=s.station_id,
                province_code=s.province_code,
                station_name=s.station_name,
                province_name_th=s.province_name_th,
                latitude=s.latitude,
                longitude=s.longitude,
                fire_engines=s.fire_engines,
            )
            for s in db_stations
        ],
        incidents=[
            FireIncidentRecord(
                incident_id=r.incident_id,
                reported_at=r.reported_at.astimezone(TH_TZ),
                report_channel=r.report_channel,
                latitude=r.latitude,
                longitude=r.longitude,
                coords_swapped=r.coords_swapped,
                province_name_th=r.province_name_th,
                incident_type=r.incident_type,
                cause=r.cause,
                station_id=r.station.station_id,
                response_minutes=r.response_minutes,
                duration_minutes=r.duration_minutes,
                injuries=r.injuries,
                deaths=r.deaths,
                damage_baht=r.damage_baht,
                cluster_primary_id=r.cluster_primary_id,
                is_duplicate_report=r.is_duplicate_report,
            )
            for r in db_incidents
        ],
        data_quality=FireDataQuality.model_validate(meta.quality or {}),
        synced_at=meta.synced_at,
        upstream_warning=upstream_warning,
    )


def get_fire_ubon_data(
    year: int = 2025,
    force_refresh: bool = False,
) -> tuple[FireUbonReportResponse, str]:
    """คืน (report, data_from) โดย data_from เป็น 'cache' | 'database' | 'api'"""
    province = UBON_PROVINCE_TH
    key = _cache_key(province, year)

    if not force_refresh:
        cached = cache.get(key)
        if cached is not None:
            return cached, "cache"
        existing = _load_from_db(province=province, year=year)
        if existing is not None:
            cache.set(key, existing, timeout=FIRE_CACHE_TIMEOUT)
            return existing, "database"

    try:
        fetched = _fetch_from_api(province=province, year=year)
        existing_meta = FireSyncMeta.objects.filter(province=province, year=year).first()
        if existing_meta is not None:
            if (
                fetched.data_quality.fetched_months < existing_meta.fetched_months
                or len(fetched.stations) < existing_meta.station_count
                or len(fetched.incidents) < existing_meta.incident_count
            ):
                raise RuntimeError(
                    f"ข้อมูลต้นทางส่งมาไม่ครบ ({fetched.data_quality.fetched_months}/{existing_meta.fetched_months} เดือน, "
                    f"{len(fetched.stations)}/{existing_meta.station_count} สถานี, "
                    f"{len(fetched.incidents)}/{existing_meta.incident_count} รายงาน)"
                )
            prev_stations = {
                item.get("station_id"): item
                for item in (existing_meta.quality or {}).get("stations", [])
                if isinstance(item, dict) and item.get("station_id")
            }
            for sq in fetched.data_quality.stations:
                prev = prev_stations.get(sq.station_id)
                if prev and sq.raw_report_count < int(prev.get("raw_report_count", 0)):
                    raise RuntimeError(
                        f"ข้อมูลต้นทางของสถานี {sq.station_id} ส่งมาไม่ครบเมื่อเทียบกับฐานข้อมูลเดิม"
                    )

        saved = _save_to_db(fetched)
        cache.set(key, saved, timeout=FIRE_CACHE_TIMEOUT)
        return saved, "api"
    except (RuntimeError, DatabaseError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูลอัคคีภัยไม่ผ่านการตรวจสอบ Schema ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = sanitize_error(raw_msg)
        logger.warning(
            "ดึงข้อมูลอัคคีภัยสดไม่สำเร็จ (%s): ตรวจสอบข้อมูลสำรองในฐานข้อมูล",
            safe_reason,
        )

        fallback = _load_from_db(
            province=province,
            year=year,
            upstream_warning=(
                f"ดึงข้อมูลอัคคีภัยสดจาก XML API ไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
            ),
        )
        if fallback is not None:
            cache.set(key, fallback, timeout=FIRE_DB_FALLBACK_CACHE_TIMEOUT)
            return fallback, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลอัคคีภัยจังหวัด {province} ได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from None
