"""ดึงข้อมูลอากาศรายวันของจังหวัดอุบลราชธานีจาก sim-weather: Cache -> SQLite -> Live API"""

import logging
import re
import time
from datetime import date
from typing import Any

from django.core.cache import cache
from django.db import transaction
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import (
    WeatherDailyRecord,
    WeatherDataQuality,
    WeatherIssue,
    WeatherStationRecord,
    WeatherUbonReportResponse,
)
from core.settings import settings

from . import parsers
from .models import WeatherDaily, WeatherStation, WeatherSyncMeta

logger = logging.getLogger(__name__)

UBON_PROVINCE_TH = "อุบลราชธานี"
WEATHER_CACHE_TIMEOUT = 60 * 15
WEATHER_DB_FALLBACK_CACHE_TIMEOUT = 60
MAX_429_RETRIES = 2
RATE_LIMIT_RETRY_DELAY_SEC = 5.0


def _cache_key(year: int) -> str:
    return f"weather:province_34:year_{year}:v1"


def _sanitize_error(message: str) -> str:
    # API key อยู่ใน query string (?appid=) จึงต้องลบออกจากทุกข้อความรวมถึงกรณีถูก URL-encode
    sanitized = message
    api_key = settings.X_API_Key
    if api_key and api_key in sanitized:
        sanitized = sanitized.replace(api_key, "[REDACTED]")
    sanitized = re.sub(
        r"(appid=)[^&\s'\"]+",
        r"\1[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )
    if len(sanitized) > 240:
        sanitized = sanitized[:240] + "..."
    return sanitized


def _get_json(url: str, params: dict[str, Any]) -> Any:
    query = {**params, "appid": settings.X_API_Key}
    for attempt in range(MAX_429_RETRIES + 1):
        try:
            resp = http_client.get(url, params=query)
        except RuntimeError as exc:
            if "HTTP Error 429" in str(exc) and attempt < MAX_429_RETRIES:
                time.sleep(RATE_LIMIT_RETRY_DELAY_SEC * (attempt + 1))
                continue
            # ตัด exception chain ของ httpx ซึ่งมี URL เต็มพร้อม appid
            raise RuntimeError(_sanitize_error(str(exc))) from None
        try:
            return resp.json()
        except ValueError:
            raise ValueError(f"แปลงข้อมูล JSON จาก {url} ไม่สำเร็จ") from None
    raise RuntimeError(f"เรียก {url} ไม่สำเร็จหลังลองซ้ำ {MAX_429_RETRIES} ครั้ง")


def _fetch_from_api(year: int) -> WeatherUbonReportResponse:
    base_url = settings.service_weather.rstrip("/")
    year_start, year_end = date(year, 1, 1), date(year, 12, 31)

    stations = parsers.parse_stations(
        _get_json(f"{base_url}/data/stations", params={}),
        province=UBON_PROVINCE_TH,
    )
    if not stations:
        raise ValueError(f"ไม่พบสถานีตรวจอากาศในจังหวัด{UBON_PROVINCE_TH}")

    daily: list[WeatherDailyRecord] = []
    issues: list[WeatherIssue] = []
    for st in stations:
        rng = parsers.active_range(st, year_start, year_end)
        if rng is None:
            continue
        for chunk_start, chunk_end in parsers.month_chunks(*rng):
            payload = _get_json(
                f"{base_url}/data/daily",
                params={
                    "station_id": st.station_id,
                    "start": chunk_start.isoformat(),
                    "end": chunk_end.isoformat(),
                },
            )
            records, chunk_issues = parsers.parse_daily(
                payload, st.station_id, chunk_start, chunk_end
            )
            daily.extend(records)
            issues.extend(chunk_issues)

    quality = parsers.build_quality(stations, daily, issues, start=year_start, end=year_end)
    return WeatherUbonReportResponse(
        province=UBON_PROVINCE_TH,
        year=year,
        stations=stations,
        daily=daily,
        data_quality=quality,
    )


def _save_to_db(report: WeatherUbonReportResponse) -> WeatherUbonReportResponse:
    year_start, year_end = date(report.year, 1, 1), date(report.year, 12, 31)
    with transaction.atomic():
        station_objs: dict[str, WeatherStation] = {}
        for st in report.stations:
            obj, _ = WeatherStation.objects.update_or_create(
                station_id=st.station_id,
                defaults=st.model_dump(exclude={"station_id"}),
            )
            station_objs[st.station_id] = obj

        WeatherStation.objects.filter(province_name_th=report.province).exclude(
            station_id__in=station_objs.keys()
        ).delete()

        WeatherDaily.objects.filter(
            station__province_name_th=report.province,
            obs_date__gte=year_start,
            obs_date__lte=year_end,
        ).delete()
        WeatherDaily.objects.bulk_create(
            [
                WeatherDaily(
                    station=station_objs[d.station_id],
                    **d.model_dump(exclude={"station_id"}),
                )
                for d in report.daily
            ],
            batch_size=500,
        )

        meta, _ = WeatherSyncMeta.objects.update_or_create(
            province=report.province,
            year=report.year,
            defaults={
                "station_count": len(report.stations),
                "daily_count": len(report.daily),
                "quality": report.data_quality.model_dump(mode="json"),
            },
        )
    return report.model_copy(update={"synced_at": meta.synced_at})


def _load_from_db(
    year: int,
    upstream_warning: str | None = None,
) -> WeatherUbonReportResponse | None:
    meta = WeatherSyncMeta.objects.filter(province=UBON_PROVINCE_TH, year=year).first()
    if meta is None or meta.station_count == 0:
        return None

    db_stations = list(WeatherStation.objects.filter(province_name_th=UBON_PROVINCE_TH))
    db_daily = list(
        WeatherDaily.objects.filter(
            station__province_name_th=UBON_PROVINCE_TH,
            obs_date__gte=date(year, 1, 1),
            obs_date__lte=date(year, 12, 31),
        )
        .select_related("station")
        .order_by("station__station_id", "obs_date")
    )

    return WeatherUbonReportResponse(
        province=UBON_PROVINCE_TH,
        year=year,
        stations=[
            WeatherStationRecord(
                station_id=s.station_id,
                station_name=s.station_name,
                province_name_th=s.province_name_th,
                district_th=s.district_th,
                latitude=s.latitude,
                longitude=s.longitude,
                elevation_m=s.elevation_m,
                opened_date=s.opened_date,
                closed_date=s.closed_date,
                has_pm25_sensor=s.has_pm25_sensor,
            )
            for s in db_stations
        ],
        daily=[
            WeatherDailyRecord(
                station_id=d.station.station_id,
                obs_date=d.obs_date,
                temp_max_c=d.temp_max_c,
                temp_min_c=d.temp_min_c,
                rainfall_mm=d.rainfall_mm,
                pm25_ugm3=d.pm25_ugm3,
            )
            for d in db_daily
        ],
        data_quality=WeatherDataQuality.model_validate(meta.quality or {}),
        synced_at=meta.synced_at,
        upstream_warning=upstream_warning,
    )


def get_weather_ubon_data(
    year: int = 2025,
    force_refresh: bool = False,
) -> tuple[WeatherUbonReportResponse, str]:
    """คืน (report, data_from) โดย data_from เป็น "cache" | "database" | "api" """
    key = _cache_key(year)

    if not force_refresh:
        cached = cache.get(key)
        if cached is not None:
            return cached, "cache"
        existing = _load_from_db(year)
        if existing is not None:
            cache.set(key, existing, timeout=WEATHER_CACHE_TIMEOUT)
            return existing, "database"

    try:
        fetched = _fetch_from_api(year)
        saved = _save_to_db(fetched)
        cache.set(key, saved, timeout=WEATHER_CACHE_TIMEOUT)
        return saved, "api"
    except (RuntimeError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูลอากาศไม่ผ่านการตรวจสอบ Schema ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = _sanitize_error(raw_msg)
        logger.warning("ดึงข้อมูลอากาศสดไม่สำเร็จ (%s): ตรวจสอบข้อมูลสำรองในฐานข้อมูล", safe_reason)

        fallback = _load_from_db(
            year,
            upstream_warning=(
                f"ดึงข้อมูลอากาศสดจาก API ไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
            ),
        )
        if fallback is not None:
            cache.set(key, fallback, timeout=WEATHER_DB_FALLBACK_CACHE_TIMEOUT)
            return fallback, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลอากาศจังหวัด{UBON_PROVINCE_TH}ได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from None
