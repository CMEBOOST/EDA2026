"""ดึงข้อมูลปริมาณจราจรรายชั่วโมง จ.อุบลราชธานี จาก sim-traffic (OAuth2 + Cache + SQLite)"""

import logging
import re
import time
from datetime import date, datetime
from typing import Any

from django.core.cache import cache
from django.db import transaction
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import (
    TrafficDataQuality,
    TrafficIssue,
    TrafficReadingRecord,
    TrafficSensorRecord,
    TrafficUbonReportResponse,
)
from core.settings import settings

from . import parsers
from .models import TrafficReading, TrafficSensor, TrafficSyncMeta
from .parsers import TH_TZ

logger = logging.getLogger(__name__)

UBON_PROVINCE_TH = "อุบลราชธานี"
TRAFFIC_TOKEN_CACHE_KEY = "traffic:oauth_token:v1"
TRAFFIC_CACHE_TIMEOUT = 60 * 15
TRAFFIC_DB_FALLBACK_CACHE_TIMEOUT = 60
READINGS_PAGE_SIZE = 1000
MAX_PAGES_PER_CHUNK = 100
MAX_429_RETRIES = 2
RATE_LIMIT_RETRY_DELAY_SEC = 5.0


def _cache_key(year: int) -> str:
    return f"traffic:province_34:year_{year}:v1"


def _sanitize_error(message: str, extra_secrets: tuple[str, ...] = ()) -> str:
    sanitized = message
    for secret in (settings.X_API_Key, settings.client_secret, *extra_secrets):
        if secret and secret in sanitized:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    sanitized = re.sub(
        r"(Bearer\s+)[A-Za-z0-9._\-+/=~]+",
        r"\1[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(
        r'("access_token"\s*:\s*")[^"]+(")',
        r"\1[REDACTED]\2",
        sanitized,
        flags=re.IGNORECASE,
    )
    sanitized = re.sub(
        r"((?:client_id|client_secret|access_token)=)[^&\s'\"]+",
        r"\1[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )
    if len(sanitized) > 240:
        sanitized = sanitized[:240] + "..."
    return sanitized


def _get_oauth_token(force_new: bool = False) -> str:
    if not force_new:
        cached_tok = cache.get(TRAFFIC_TOKEN_CACHE_KEY)
        if isinstance(cached_tok, str) and cached_tok:
            return cached_tok

    token_url = f"{settings.service_traffic.rstrip('/')}/oauth/token"
    form_data = {
        "grant_type": "client_credentials",
        "client_id": settings.X_API_Key,
        "client_secret": settings.client_secret,
    }

    for attempt in range(MAX_429_RETRIES + 1):
        try:
            resp = http_client.post(token_url, data=form_data)
        except RuntimeError as exc:
            if "HTTP Error 429" in str(exc) and attempt < MAX_429_RETRIES:
                time.sleep(RATE_LIMIT_RETRY_DELAY_SEC * (attempt + 1))
                continue
            raise RuntimeError(_sanitize_error(str(exc))) from None

        try:
            payload = resp.json()
        except ValueError:
            raise ValueError("แปลงข้อมูล JSON จาก /oauth/token ไม่สำเร็จ") from None

        if not isinstance(payload, dict):
            raise ValueError("ข้อมูลตอบกลับจาก /oauth/token ไม่ใช่ JSON object")

        token = payload.get("access_token")
        if not isinstance(token, str) or not token.strip():
            raise ValueError("ไม่พบ access_token ที่ใช้งานได้จาก /oauth/token")

        raw_exp = payload.get("expires_in", 300)
        ttl = (
            max(30, min(int(raw_exp) - 30, 240))
            if isinstance(raw_exp, (int, float)) and not isinstance(raw_exp, bool)
            else 240
        )
        cache.set(TRAFFIC_TOKEN_CACHE_KEY, token, timeout=ttl)
        return token

    raise RuntimeError("ขอ OAuth2 token จากระบบจราจรไม่สำเร็จหลังลองซ้ำ")


def _authorized_get_json(url: str, params: dict[str, Any] | None = None) -> Any:
    token = _get_oauth_token(force_new=False)
    refreshed_401 = False
    retries_429 = 0

    while True:
        headers = {"Authorization": f"Bearer {token}"}
        try:
            resp = http_client.get(url, params=params, headers=headers)
        except RuntimeError as exc:
            msg = str(exc)
            # กรณี token หมดอายุระหว่างดึงข้อมูล (อายุ 5 นาที) ให้ขอใหม่และลองซ้ำ 1 ครั้งโดยไม่หักโควต้า 429
            if "HTTP Error 401" in msg and not refreshed_401:
                refreshed_401 = True
                cache.delete(TRAFFIC_TOKEN_CACHE_KEY)
                token = _get_oauth_token(force_new=True)
                continue
            if "HTTP Error 429" in msg and retries_429 < MAX_429_RETRIES:
                retries_429 += 1
                time.sleep(RATE_LIMIT_RETRY_DELAY_SEC * retries_429)
                continue
            raise RuntimeError(_sanitize_error(msg, extra_secrets=(token,))) from None

        try:
            return resp.json()
        except ValueError:
            raise ValueError(f"แปลงข้อมูล JSON จาก {url} ไม่สำเร็จ") from None


def _fetch_from_api(year: int) -> TrafficUbonReportResponse:
    base_url = settings.service_traffic.rstrip("/")
    year_start, year_end = date(year, 1, 1), date(year, 12, 31)

    sensors_payload = _authorized_get_json(f"{base_url}/api/sensors")
    sensors = parsers.parse_sensors_geojson(sensors_payload, province=UBON_PROVINCE_TH)
    if not sensors:
        raise ValueError(f"ไม่พบจุดตรวจวัดจราจรในจังหวัด{UBON_PROVINCE_TH}")

    readings: list[TrafficReadingRecord] = []
    issues: list[TrafficIssue] = []

    for sensor in sensors:
        rng = parsers.active_range(sensor, year_start, year_end)
        if rng is None:
            continue
        seen_sensor_starts: set[datetime] = set()
        for chunk_start, chunk_end in parsers.month_chunks(*rng):
            page = 1
            while page <= MAX_PAGES_PER_CHUNK:
                payload = _authorized_get_json(
                    f"{base_url}/api/readings",
                    params={
                        "sensor_id": sensor.sensor_id,
                        "start": chunk_start.isoformat(),
                        "end": chunk_end.isoformat(),
                        "page": page,
                        "page_size": READINGS_PAGE_SIZE,
                    },
                )
                page_records, total_pages, page_issues = parsers.parse_readings_page(
                    payload,
                    sensor.sensor_id,
                    chunk_start,
                    chunk_end,
                    seen_starts=seen_sensor_starts,
                )
                if total_pages > MAX_PAGES_PER_CHUNK:
                    raise RuntimeError(
                        f"จำนวนหน้าข้อมูลของเซนเซอร์ {sensor.sensor_id} ({total_pages} หน้า) เกินเพดาน {MAX_PAGES_PER_CHUNK}"
                    )
                readings.extend(page_records)
                issues.extend(page_issues)
                if page >= total_pages:
                    break
                page += 1

    readings.sort(key=lambda r: (r.sensor_id, r.period_start))
    quality = parsers.build_quality(
        sensors, readings, issues, start=year_start, end=year_end
    )
    return TrafficUbonReportResponse(
        province=UBON_PROVINCE_TH,
        year=year,
        sensors=sensors,
        readings=readings,
        data_quality=quality,
    )


def _save_to_db(report: TrafficUbonReportResponse) -> TrafficUbonReportResponse:
    th_start = datetime(report.year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(report.year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)

    with transaction.atomic():
        sensor_objs: dict[str, TrafficSensor] = {}
        for s in report.sensors:
            obj, _ = TrafficSensor.objects.update_or_create(
                sensor_id=s.sensor_id,
                defaults=s.model_dump(exclude={"sensor_id"}),
            )
            sensor_objs[s.sensor_id] = obj

        TrafficSensor.objects.filter(province_name_th=report.province).exclude(
            sensor_id__in=sensor_objs.keys()
        ).delete()

        TrafficReading.objects.filter(
            sensor__province_name_th=report.province,
            period_start__gte=th_start,
            period_start__lt=th_end,
        ).delete()

        TrafficReading.objects.bulk_create(
            [
                TrafficReading(
                    sensor=sensor_objs[r.sensor_id],
                    period_start=r.period_start,
                    period_end=r.period_end,
                    car_count=r.car_count,
                    motorcycle_count=r.motorcycle_count,
                    heavy_vehicle_count=r.heavy_vehicle_count,
                    avg_speed_kmh=r.avg_speed_kmh,
                )
                for r in report.readings
            ],
            batch_size=1000,
        )

        meta, _ = TrafficSyncMeta.objects.update_or_create(
            province=report.province,
            year=report.year,
            defaults={
                "sensor_count": len(report.sensors),
                "reading_count": len(report.readings),
                "quality": report.data_quality.model_dump(mode="json"),
            },
        )
    return report.model_copy(update={"synced_at": meta.synced_at})


def _load_from_db(
    year: int,
    upstream_warning: str | None = None,
) -> TrafficUbonReportResponse | None:
    meta = TrafficSyncMeta.objects.filter(province=UBON_PROVINCE_TH, year=year).first()
    if meta is None or meta.sensor_count == 0:
        return None

    th_start = datetime(year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)

    db_sensors = list(TrafficSensor.objects.filter(province_name_th=UBON_PROVINCE_TH))
    db_readings = list(
        TrafficReading.objects.filter(
            sensor__province_name_th=UBON_PROVINCE_TH,
            period_start__gte=th_start,
            period_start__lt=th_end,
        )
        .select_related("sensor")
        .order_by("sensor__sensor_id", "period_start")
    )

    return TrafficUbonReportResponse(
        province=UBON_PROVINCE_TH,
        year=year,
        sensors=[
            TrafficSensorRecord(
                sensor_id=s.sensor_id,
                road_name_th=s.road_name_th,
                road_class=s.road_class,
                direction_th=s.direction_th,
                province_name_th=s.province_name_th,
                lanes=s.lanes,
                sensor_type=s.sensor_type,
                speed_limit_kmh=s.speed_limit_kmh,
                installed_date=s.installed_date,
                removed_date=s.removed_date,
                latitude=s.latitude,
                longitude=s.longitude,
            )
            for s in db_sensors
        ],
        readings=[
            TrafficReadingRecord(
                sensor_id=r.sensor.sensor_id,
                period_start=r.period_start.astimezone(TH_TZ),
                period_end=r.period_end.astimezone(TH_TZ),
                car_count=r.car_count,
                motorcycle_count=r.motorcycle_count,
                heavy_vehicle_count=r.heavy_vehicle_count,
                avg_speed_kmh=r.avg_speed_kmh,
            )
            for r in db_readings
        ],
        data_quality=TrafficDataQuality.model_validate(meta.quality or {}),
        synced_at=meta.synced_at,
        upstream_warning=upstream_warning,
    )


def get_traffic_ubon_data(
    year: int = 2025,
    force_refresh: bool = False,
) -> tuple[TrafficUbonReportResponse, str]:
    """คืน (report, data_from) โดย data_from เป็น "cache" | "database" | "api" """
    key = _cache_key(year)

    if not force_refresh:
        cached = cache.get(key)
        if cached is not None:
            return cached, "cache"
        existing = _load_from_db(year)
        if existing is not None:
            cache.set(key, existing, timeout=TRAFFIC_CACHE_TIMEOUT)
            return existing, "database"

    try:
        fetched = _fetch_from_api(year)
        saved = _save_to_db(fetched)
        cache.set(key, saved, timeout=TRAFFIC_CACHE_TIMEOUT)
        return saved, "api"
    except (RuntimeError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูลจราจรไม่ผ่านการตรวจสอบ Schema ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = _sanitize_error(raw_msg)
        logger.warning("ดึงข้อมูลจราจรสดไม่สำเร็จ (%s): ตรวจสอบข้อมูลสำรองในฐานข้อมูล", safe_reason)

        fallback = _load_from_db(
            year,
            upstream_warning=(
                f"ดึงข้อมูลจราจรสดจาก API ไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
            ),
        )
        if fallback is not None:
            cache.set(key, fallback, timeout=TRAFFIC_DB_FALLBACK_CACHE_TIMEOUT)
            return fallback, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลจราจรจังหวัด{UBON_PROVINCE_TH}ได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from None
