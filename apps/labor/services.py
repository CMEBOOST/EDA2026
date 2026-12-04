import logging
from django.core.cache import cache
from django.db import transaction
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import Company, LaborApiResponse, Location, Worker, WorkerHome
from core.settings import settings

from .models import LaborCompany, LaborSyncMeta, LaborWorker

logger = logging.getLogger(__name__)

LABOR_PAGE_SIZE = 50
LABOR_CACHE_TIMEOUT = 60 * 10
LABOR_DB_FALLBACK_CACHE_TIMEOUT = 60


def _cache_key(province: str) -> str:
    return f"labor:companies:{province}:all:v2"


def _sanitize_error(message: str) -> str:
    sanitized = message
    for secret in (settings.X_API_Key, settings.client_secret):
        if secret and secret in sanitized:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    return sanitized


def _fetch_all_pages(province: str) -> LaborApiResponse:
    base_url = settings.service_labor.rstrip("/")
    url = f"{base_url}/api/companies"
    auth = (settings.X_API_Key, settings.client_secret)

    all_companies: list[Company] = []
    seen_company_ids: set[int] = set()
    offset = 0
    expected_total: int | None = None

    while True:
        params = {
            "province": province,
            "offset": offset,
            "limit": LABOR_PAGE_SIZE,
        }
        response = http_client.get(url, params=params, auth=auth)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError("ข้อมูลตอบกลับจาก Labor API ไม่ใช่รูปแบบ JSON ที่ถูกต้อง") from exc

        page = LaborApiResponse.model_validate(payload)
        if expected_total is None:
            expected_total = page.total

        if not page.companies:
            break

        for comp in page.companies:
            if comp.company_id not in seen_company_ids:
                seen_company_ids.add(comp.company_id)
                all_companies.append(comp)

        offset += len(page.companies)
        if offset >= expected_total:
            break

    if expected_total is not None and len(all_companies) < expected_total:
        raise ValueError(
            f"ได้รับข้อมูลบริษัทไม่ครบตามจำนวนทั้งหมด ({len(all_companies)}/{expected_total})"
        )

    return LaborApiResponse(
        total=len(all_companies),
        offset=0,
        limit=max(len(all_companies), LABOR_PAGE_SIZE),
        companies=all_companies,
    )


def _save_labor_to_db(
    province: str,
    report: LaborApiResponse,
) -> LaborApiResponse:
    kept_company_ids = [c.company_id for c in report.companies]
    total_workers = 0

    with transaction.atomic():
        LaborCompany.objects.filter(province_name_th=province).exclude(
            company_id__in=kept_company_ids
        ).delete()

        for comp in report.companies:
            comp_obj, _ = LaborCompany.objects.update_or_create(
                company_id=comp.company_id,
                defaults={
                    "registration_no": comp.registration_no,
                    "company_name_th": comp.company_name_th,
                    "industry_th": comp.industry_th,
                    "tsic_section": comp.tsic_section,
                    "province_name_th": comp.province_name_th,
                    "latitude": comp.location.lat,
                    "longitude": comp.location.lon,
                    "employees": comp.employees,
                    "work_days": comp.work_days,
                    "shifts": comp.shifts,
                    "founded_date": comp.founded_date,
                },
            )

            worker_ids = [w.worker_id for w in comp.workers]
            comp_obj.workers.exclude(worker_id__in=worker_ids).delete()

            for w in comp.workers:
                total_workers += 1
                LaborWorker.objects.update_or_create(
                    worker_id=w.worker_id,
                    defaults={
                        "company": comp_obj,
                        "person_key": w.person_key,
                        "sex": w.sex,
                        "birth_year": w.birth_year,
                        "education": w.education,
                        "shift_start": w.shift_start,
                        "monthly_salary": w.monthly_salary,
                        "commute_mode": w.commute_mode,
                        "home_lat": w.home.lat,
                        "home_lon": w.home.lon,
                        "home_province": w.home.province,
                        "sample_weight": w.sample_weight,
                    },
                )

        meta, _ = LaborSyncMeta.objects.update_or_create(
            province=province,
            defaults={
                "total_companies": len(report.companies),
                "total_sampled_workers": total_workers,
            },
        )

    return report.model_copy(update={"synced_at": meta.synced_at})


def _load_labor_from_db(
    province: str,
    upstream_warning: str,
) -> LaborApiResponse | None:
    meta = LaborSyncMeta.objects.filter(province=province).first()
    if meta is None:
        return None

    db_companies = list(
        LaborCompany.objects.filter(province_name_th=province)
        .prefetch_related("workers")
        .order_by("company_id")
    )
    if not db_companies and meta.total_companies > 0:
        return None

    companies = [
        Company(
            company_id=c.company_id,
            registration_no=c.registration_no,
            company_name_th=c.company_name_th,
            industry_th=c.industry_th,
            tsic_section=c.tsic_section,
            province_name_th=c.province_name_th,
            location=Location(lat=c.latitude, lon=c.longitude),
            employees=c.employees,
            work_days=c.work_days,
            shifts=list(c.shifts or []),
            founded_date=c.founded_date,
            workers=[
                Worker(
                    worker_id=w.worker_id,
                    person_key=w.person_key,
                    sex=w.sex,
                    birth_year=w.birth_year,
                    education=w.education,
                    shift_start=w.shift_start,
                    monthly_salary=w.monthly_salary,
                    commute_mode=w.commute_mode,
                    home=WorkerHome(
                        lat=w.home_lat,
                        lon=w.home_lon,
                        province=w.home_province,
                    ),
                    sample_weight=w.sample_weight,
                )
                for w in c.workers.all()
            ],
        )
        for c in db_companies
    ]

    return LaborApiResponse(
        total=len(companies),
        offset=0,
        limit=max(len(companies), LABOR_PAGE_SIZE),
        companies=companies,
        synced_at=meta.synced_at,
        upstream_warning=upstream_warning,
    )


def get_labor_companies(
    province: str = "อุบลราชธานี",
    force_refresh: bool = False,
) -> tuple[LaborApiResponse, str]:
    """ดึงข้อมูลนายจ้างและลูกจ้างของจังหวัดที่ระบุครบทุกหน้า พร้อมจัดการ Cache และ DB Fallback"""
    key = _cache_key(province)

    if not force_refresh:
        cached_data = cache.get(key)
        if cached_data is not None:
            return cached_data, "cache"

    try:
        fetched = _fetch_all_pages(province=province)
        saved = _save_labor_to_db(province=province, report=fetched)
        cache.set(key, saved, timeout=LABOR_CACHE_TIMEOUT)
        return saved, "api"

    except (RuntimeError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูลจากต้นทางไม่ผ่านการตรวจสอบ Schema ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = _sanitize_error(raw_msg)
        logger.warning(
            "ไม่สามารถดึงข้อมูลแรงงานสดได้ (%s): กำลังตรวจสอบข้อมูลสำรองในฐานข้อมูล",
            safe_reason,
        )
        warning_msg = (
            f"ดึงข้อมูลสดจาก API ไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
        )
        fallback = _load_labor_from_db(
            province=province,
            upstream_warning=warning_msg,
        )
        if fallback is not None:
            cache.set(key, fallback, timeout=LABOR_DB_FALLBACK_CACHE_TIMEOUT)
            return fallback, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลแรงงานจังหวัด{province} จาก API ได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from exc
