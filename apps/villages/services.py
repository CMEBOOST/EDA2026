import logging
from django.core.cache import cache
from django.db import transaction
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import (
    VillageDataQuality,
    VillageIssue,
    VillageRecord,
    VillagesReportResponse,
)
from core.settings import settings

from .models import Village, VillageSyncMeta
from .parsers import parse_villages_excel

logger = logging.getLogger(__name__)

VILLAGES_CACHE_TIMEOUT = 60 * 10
VILLAGES_DB_FALLBACK_CACHE_TIMEOUT = 60


def _cache_key(province: str) -> str:
    return f"villages:report:{province}:v1"


def _sanitize_error(message: str) -> str:
    api_key = settings.X_API_Key
    if api_key and api_key in message:
        return message.replace(api_key, "[REDACTED]")
    return message


def _save_report_to_db(report: VillagesReportResponse) -> VillagesReportResponse:
    kept_codes = [v.village_code for v in report.villages]

    with transaction.atomic():
        Village.objects.filter(province=report.province).exclude(
            village_code__in=kept_codes
        ).delete()

        for v in report.villages:
            Village.objects.update_or_create(
                village_code=v.village_code,
                defaults={
                    "province": report.province,
                    "name": v.name,
                    "moo": v.moo,
                    "subdistrict": v.subdistrict,
                    "district": v.district,
                    "latitude": v.latitude,
                    "longitude": v.longitude,
                    "households": v.households,
                    "population": v.population,
                    "avg_income_per_person": v.avg_income_per_person,
                    "low_income_households": v.low_income_households,
                    "reported_date": v.reported_date,
                    "data_year": v.data_year,
                },
            )

        meta, _ = VillageSyncMeta.objects.update_or_create(
            province=report.province,
            defaults={
                "total_raw_villages": report.data_quality.total_raw_villages,
                "kept_villages": report.data_quality.kept_villages,
                "year_2568_count": report.data_quality.year_2568_count,
                "fallback_2567_villages": [
                    issue.model_dump()
                    for issue in report.data_quality.fallback_2567_villages
                ],
                "dropped_villages": [
                    issue.model_dump()
                    for issue in report.data_quality.dropped_villages
                ],
            },
        )

    return report.model_copy(update={"synced_at": meta.synced_at})


def _load_report_from_db(
    province: str,
    upstream_warning: str,
) -> VillagesReportResponse | None:
    meta = VillageSyncMeta.objects.filter(province=province).first()
    if meta is None:
        return None

    db_rows = list(
        Village.objects.filter(province=province).order_by("village_code")
    )
    if not db_rows and meta.kept_villages > 0:
        return None

    villages = [
        VillageRecord(
            village_code=row.village_code,
            name=row.name,
            moo=row.moo,
            subdistrict=row.subdistrict,
            district=row.district,
            latitude=row.latitude,
            longitude=row.longitude,
            households=row.households,
            population=row.population,
            avg_income_per_person=row.avg_income_per_person,
            low_income_households=row.low_income_households,
            reported_date=row.reported_date,
            data_year=row.data_year,
        )
        for row in db_rows
    ]

    quality = VillageDataQuality(
        total_raw_villages=meta.total_raw_villages,
        kept_villages=meta.kept_villages,
        year_2568_count=meta.year_2568_count,
        fallback_2567_villages=[
            VillageIssue.model_validate(item)
            for item in meta.fallback_2567_villages
        ],
        dropped_villages=[
            VillageIssue.model_validate(item)
            for item in meta.dropped_villages
        ],
    )

    return VillagesReportResponse(
        province=province,
        villages=villages,
        data_quality=quality,
        synced_at=meta.synced_at,
        upstream_warning=upstream_warning,
    )


def get_villages_report(
    province: str = "อุบลราชธานี",
    force_refresh: bool = False,
) -> tuple[VillagesReportResponse, str]:
    """ดึงข้อมูลรายงาน จปฐ. รายหมู่บ้านของจังหวัดที่ระบุ พร้อมจัดการ Cache และ DB Fallback"""
    key = _cache_key(province)

    if not force_refresh:
        cached_report = cache.get(key)
        if cached_report is not None:
            return cached_report, "cache"

    base_url = settings.service_villages.rstrip("/")
    url = f"{base_url}/jpt/report.xlsx"

    try:
        response = http_client.get(
            url,
            params={"province": province},
            headers={"X-API-Key": settings.X_API_Key},
        )

        content_type = (response.headers or {}).get("content-type", "").lower()
        if "text/html" in content_type or "application/json" in content_type:
            raise ValueError(
                f"ได้รับ Content-Type ที่ไม่ใช่ไฟล์ Excel จากต้นทาง: {content_type}"
            )

        parsed_report = parse_villages_excel(response.content, province=province)
        saved_report = _save_report_to_db(parsed_report)
        cache.set(key, saved_report, timeout=VILLAGES_CACHE_TIMEOUT)
        return saved_report, "api"

    except (RuntimeError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูลจากต้นทางไม่ผ่านการตรวจสอบ Schema ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = _sanitize_error(raw_msg)
        logger.warning(
            "ไม่สามารถดึงข้อมูลหมู่บ้าน จปฐ. สดได้ (%s): กำลังตรวจสอบข้อมูลสำรองในฐานข้อมูล",
            safe_reason,
        )
        warning_msg = (
            f"ดึงข้อมูลสดจาก API ไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
        )
        fallback_report = _load_report_from_db(
            province=province,
            upstream_warning=warning_msg,
        )
        if fallback_report is not None:
            cache.set(
                key,
                fallback_report,
                timeout=VILLAGES_DB_FALLBACK_CACHE_TIMEOUT,
            )
            return fallback_report, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลหมู่บ้าน จปฐ. จังหวัด{province} จาก API ได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from exc
