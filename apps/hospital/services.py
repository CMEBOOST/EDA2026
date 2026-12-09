"""บริการดึงข้อมูลโรงพยาบาล ผู้ป่วย และการมารับบริการ FHIR R4 จ.อุบลราชธานี จาก sim-hospital"""

import logging
import random
import re
import time
from datetime import datetime
from typing import Any, Mapping
from urllib.parse import quote, quote_plus, unquote, urlparse

from django.core.cache import cache
from django.db import DatabaseError, transaction
from django.db.models import Q
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import (
    HospitalDataQuality,
    HospitalEncounterRecord,
    HospitalIssue,
    HospitalOrganizationQuality,
    HospitalOrganizationRecord,
    HospitalPatientRecord,
    HospitalUbonReportResponse,
)
from core.settings import settings

from . import parsers
from .models import (
    HospitalEncounter,
    HospitalOrganization,
    HospitalPatient,
    HospitalSyncMeta,
)
from .parsers import TH_TZ

logger = logging.getLogger(__name__)

UBON_PROVINCE_TH = "อุบลราชธานี"
HOSPITAL_CACHE_TIMEOUT = 60 * 15
HOSPITAL_DB_FALLBACK_CACHE_TIMEOUT = 60
FHIR_PAGE_COUNT = 500
MAX_BUNDLE_PAGES = 100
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
    return f"hospital:province_{province}:year_{year}:v1"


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


def _effective_origin(parsed) -> tuple[str, str, int]:
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    default_port = 443 if scheme == "https" else 80
    port = parsed.port or default_port
    return scheme, host, port


def validate_next_link(next_url: str, base_url: str) -> str:
    """ตรวจสอบ URL หน้าถัดไปจาก FHIR Bundle.link ต้องเป็นโฮสต์เดียวกับ base_url, อยู่ใต้ /fhir/ และไม่มี path traversal"""
    if not isinstance(next_url, str) or not next_url.strip():
        raise ValueError("ลิงก์หน้าถัดไป (next) ใน FHIR Bundle ว่างเปล่า")
    cleaned = next_url.strip()
    if "\\" in cleaned:
        raise ValueError("ปฏิเสธลิงก์หน้าถัดไปที่มีอักขระ backslash ผิดมาตรฐาน")
    parsed = urlparse(cleaned)
    base_parsed = urlparse(base_url.rstrip("/"))
    if (
        parsed.scheme.lower() not in ("http", "https")
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment != ""
        or not parsed.hostname
        or _effective_origin(parsed) != _effective_origin(base_parsed)
    ):
        raise ValueError(
            "ปฏิเสธลิงก์หน้าถัดไป (next) ที่ชี้ไปยังโดเมนหรือพอร์ตอื่นเพื่อความปลอดภัย"
        )

    decoded_path = unquote(parsed.path or "")
    if "\\" in decoded_path or not decoded_path.startswith("/fhir/"):
        raise ValueError(
            "ปฏิเสธลิงก์หน้าถัดไป (next) ที่อยู่นอกเส้นทาง /fhir/ เพื่อความปลอดภัย"
        )
    segments = decoded_path.split("/")
    if any(seg in (".", "..") for seg in segments):
        raise ValueError(
            "ปฏิเสธลิงก์หน้าถัดไป (next) ที่มี path traversal (.. หรือ .) เพื่อความปลอดภัย"
        )
    return cleaned


def _get_json_with_retry(
    url: str,
    params: Mapping[str, Any] | None = None,
) -> Any:
    headers = {"Authorization": f"Bearer {settings.X_API_Key}"}
    for attempt in range(MAX_TRANSIENT_RETRIES + 1):
        try:
            resp = http_client.get(url, params=params, headers=headers)
            try:
                return resp.json()
            except ValueError:
                raise ValueError(f"แปลงข้อมูล JSON จาก {url} ไม่สำเร็จ") from None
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


def _fetch_bundle_entries(
    base_url: str,
    path: str,
    params: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """ดึง FHIR Bundle ทุกหน้าตามลิงก์ relation=='next' พร้อมตรวจ total, โดเมน และกันลูปซ้ำ"""
    current_url: str | None = f"{base_url}{path}"
    current_params: Mapping[str, Any] | None = params
    seen_next_urls: set[str] = set()
    all_entries: list[dict[str, Any]] = []
    expected_total: int | None = None
    page_num = 0

    while current_url is not None:
        page_num += 1
        if page_num > MAX_BUNDLE_PAGES:
            raise ValueError(
                f"จำนวนหน้าของ {path} เกินเพดานความปลอดภัย {MAX_BUNDLE_PAGES} หน้า"
            )

        bundle = _get_json_with_retry(current_url, params=current_params)
        current_params = None  # หน้าถัดไปมีพารามิเตอร์อยู่ใน next URL แล้ว

        if not isinstance(bundle, dict) or bundle.get("resourceType") != "Bundle":
            raise ValueError(f"ผลลัพธ์จาก {path} หน้า {page_num} ไม่ใช่ FHIR Bundle")

        page_total = bundle.get("total")
        if isinstance(page_total, bool) or not isinstance(page_total, int) or page_total < 0:
            raise ValueError(f"ค่า total ใน Bundle จาก {path} หน้า {page_num} ไม่ถูกต้อง")
        if expected_total is None:
            expected_total = page_total
        elif page_total != expected_total:
            raise ValueError(
                f"ค่า total ของ {path} เปลี่ยนแปลงระหว่างดึงหลายหน้า ({expected_total} -> {page_total})"
            )

        entries = bundle.get("entry")
        if entries is None:
            entries = []
        if not isinstance(entries, list):
            raise ValueError(f"ฟิลด์ entry จาก {path} หน้า {page_num} ไม่ใช่รายการ")
        all_entries.extend(entries)

        links = bundle.get("link")
        if links is not None and not isinstance(links, list):
            raise ValueError(f"ฟิลด์ link จาก {path} หน้า {page_num} ต้องเป็นรายการ")

        next_candidates: list[str] = []
        if isinstance(links, list):
            for lk in links:
                if not isinstance(lk, dict):
                    raise ValueError(f"สมาชิกใน link จาก {path} หน้า {page_num} ไม่ใช่อ็อบเจกต์")
                rel = lk.get("relation")
                if rel == "self" and isinstance(lk.get("url"), str) and lk["url"].strip():
                    seen_next_urls.add(lk["url"].strip())
                elif rel == "next":
                    raw_next = lk.get("url")
                    if not isinstance(raw_next, str):
                        raise ValueError(f"ลิงก์ next ใน {path} หน้า {page_num} ไม่ใช่ข้อความ")
                    next_candidates.append(validate_next_link(raw_next, base_url=base_url))

        if len(set(next_candidates)) > 1:
            raise ValueError(f"พบลิงก์ next ขัดแย้งกันหลายรายการใน {path} หน้า {page_num}")

        next_url: str | None = None
        if next_candidates:
            validated = next_candidates[0]
            if validated in seen_next_urls:
                raise ValueError(
                    f"ตรวจพบลิงก์ next วนซ้ำเดิมใน {path} หน้า {page_num}"
                )
            seen_next_urls.add(validated)
            next_url = validated

        current_url = next_url

    if expected_total is not None and len(all_entries) != expected_total:
        raise ValueError(
            f"ดึงรายการจาก {path} ได้ไม่ครบตาม Bundle.total ({len(all_entries)}/{expected_total})"
        )

    return all_entries


def _fetch_from_api(province: str, year: int) -> HospitalUbonReportResponse:
    base_url = settings.service_hospital.rstrip("/")

    org_bundle = _get_json_with_retry(f"{base_url}/fhir/Organization")
    orgs, nationwide_orgs = parsers.parse_organizations_bundle(
        org_bundle,
        province=province,
    )
    if not orgs:
        raise ValueError(f"ไม่พบโรงพยาบาลของจังหวัด {province} ใน /fhir/Organization")

    all_patients: list[HospitalPatientRecord] = []
    all_encounters: list[HospitalEncounterRecord] = []
    all_issues: list[HospitalIssue] = []
    org_qualities: list[HospitalOrganizationQuality] = []

    seen_global_eids: set[str] = set()
    for org in orgs:
        pt_entries = _fetch_bundle_entries(
            base_url=base_url,
            path="/fhir/Patient",
            params={"organization": org.hospital_code, "_count": FHIR_PAGE_COUNT},
        )
        pts, pt_issues = parsers.parse_patients_entries(
            pt_entries,
            hospital_code=org.hospital_code,
        )
        all_patients.extend(pts)
        all_issues.extend(pt_issues)

        known_pids = {p.patient_id for p in pts}
        enc_entries = _fetch_bundle_entries(
            base_url=base_url,
            path="/fhir/Encounter",
            params={
                "organization": org.hospital_code,
                "date": [f"ge{year}-01-01", f"le{year}-12-31"],
                "_count": FHIR_PAGE_COUNT,
            },
        )
        encs, dotted, undotted, enc_issues = parsers.parse_encounters_entries(
            enc_entries,
            hospital_code=org.hospital_code,
            year=year,
            known_patient_ids=known_pids,
        )
        deduped_org_encs: list[HospitalEncounterRecord] = []
        for e in encs:
            if e.encounter_id in seen_global_eids:
                continue
            seen_global_eids.add(e.encounter_id)
            deduped_org_encs.append(e)
        all_encounters.extend(deduped_org_encs)
        all_issues.extend(enc_issues)

        org_qualities.append(
            HospitalOrganizationQuality(
                hospital_code=org.hospital_code,
                patient_hn_count=len(pts),
                encounter_count=len(deduped_org_encs),
                dotted_icd10_count=dotted,
                undotted_icd10_count=undotted,
            )
        )

    if not all_patients or not all_encounters:
        raise ValueError(
            f"ข้อมูลผู้ป่วยหรือการมารับบริการปี {year} ของจังหวัด {province} ว่างเปล่า"
        )

    quality = parsers.build_quality(
        organizations=orgs,
        patients=all_patients,
        encounters=all_encounters,
        org_qualities=org_qualities,
        issues=all_issues,
        nationwide_org_count=nationwide_orgs,
    )
    return HospitalUbonReportResponse(
        province=province,
        year=year,
        organizations=orgs,
        patients=all_patients,
        encounters=all_encounters,
        data_quality=quality,
    )


def _save_to_db(report: HospitalUbonReportResponse) -> HospitalUbonReportResponse:
    th_start = datetime(report.year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(report.year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)

    with transaction.atomic():
        org_objs: dict[str, HospitalOrganization] = {}
        for o in report.organizations:
            obj, _ = HospitalOrganization.objects.update_or_create(
                hospital_code=o.hospital_code,
                defaults=o.model_dump(exclude={"hospital_code"}),
            )
            org_objs[o.hospital_code] = obj

        incoming_eids = {e.encounter_id for e in report.encounters}
        HospitalEncounter.objects.filter(
            Q(
                organization__province=report.province,
                start_time__gte=th_start,
                start_time__lt=th_end,
            )
            | Q(encounter_id__in=incoming_eids)
        ).delete()

        # ลบผู้ป่วยและโรงพยาบาลของจังหวัดนี้ที่ไม่อยู่ในชุดซิงค์ล่าสุดและไม่มี Encounter ปีอื่นอ้างอิง
        incoming_pids = {p.patient_id for p in report.patients}
        HospitalPatient.objects.filter(
            organization__province=report.province,
            encounters__isnull=True,
        ).exclude(patient_id__in=incoming_pids).delete()

        HospitalOrganization.objects.filter(
            province=report.province,
            patients__isnull=True,
            encounters__isnull=True,
        ).exclude(hospital_code__in=org_objs.keys()).delete()

        existing_pts = {
            p.patient_id: p
            for p in HospitalPatient.objects.filter(
                Q(organization__province=report.province)
                | Q(patient_id__in=incoming_pids)
            )
        }
        to_create_pts: list[HospitalPatient] = []
        to_update_pts: list[HospitalPatient] = []
        for p in report.patients:
            if p.patient_id in existing_pts:
                obj = existing_pts[p.patient_id]
                obj.organization = org_objs[p.hospital_code]
                obj.hn = p.hn
                obj.person_key = p.person_key
                obj.gender = p.gender
                obj.birth_date = p.birth_date
                obj.village_code = p.village_code
                obj.insurance_scheme = p.insurance_scheme
                obj.registered_date = p.registered_date
                to_update_pts.append(obj)
            else:
                to_create_pts.append(
                    HospitalPatient(
                        organization=org_objs[p.hospital_code],
                        patient_id=p.patient_id,
                        hn=p.hn,
                        person_key=p.person_key,
                        gender=p.gender,
                        birth_date=p.birth_date,
                        village_code=p.village_code,
                        insurance_scheme=p.insurance_scheme,
                        registered_date=p.registered_date,
                    )
                )

        if to_create_pts:
            HospitalPatient.objects.bulk_create(to_create_pts, batch_size=500)
        if to_update_pts:
            HospitalPatient.objects.bulk_update(
                to_update_pts,
                fields=[
                    "organization",
                    "hn",
                    "person_key",
                    "gender",
                    "birth_date",
                    "village_code",
                    "insurance_scheme",
                    "registered_date",
                ],
                batch_size=500,
            )

        pt_objs = {
            p.patient_id: p
            for p in HospitalPatient.objects.filter(
                organization__province=report.province
            )
        }

        HospitalEncounter.objects.bulk_create(
            [
                HospitalEncounter(
                    organization=org_objs[e.hospital_code],
                    patient=pt_objs[e.patient_id],
                    encounter_id=e.encounter_id,
                    encounter_class=e.encounter_class,
                    status=e.status,
                    start_time=e.start_time,
                    icd10_raw=e.icd10_raw,
                    icd10_code=e.icd10_code,
                    diagnosis_th=e.diagnosis_th,
                    cost_baht=e.cost_baht,
                )
                for e in report.encounters
            ],
            batch_size=1000,
        )

        meta, _ = HospitalSyncMeta.objects.update_or_create(
            province=report.province,
            year=report.year,
            defaults={
                "org_count": len(report.organizations),
                "patient_count": len(report.patients),
                "encounter_count": len(report.encounters),
                "quality": report.data_quality.model_dump(mode="json"),
            },
        )
    return report.model_copy(update={"synced_at": meta.synced_at})


def _load_from_db(
    province: str,
    year: int,
    upstream_warning: str | None = None,
) -> HospitalUbonReportResponse | None:
    meta = HospitalSyncMeta.objects.filter(province=province, year=year).first()
    if meta is None or meta.org_count == 0 or meta.patient_count == 0:
        return None

    th_start = datetime(year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)

    db_orgs = list(
        HospitalOrganization.objects.filter(province=province).order_by("hospital_code")
    )
    db_pts = list(
        HospitalPatient.objects.filter(organization__province=province)
        .select_related("organization")
        .order_by("patient_id")
    )
    db_encs = list(
        HospitalEncounter.objects.filter(
            organization__province=province,
            start_time__gte=th_start,
            start_time__lt=th_end,
        )
        .select_related("organization", "patient")
        .order_by("start_time", "encounter_id")
    )
    if not db_orgs or not db_pts or not db_encs:
        return None

    return HospitalUbonReportResponse(
        province=province,
        year=year,
        organizations=[
            HospitalOrganizationRecord(
                hospital_code=o.hospital_code,
                province_code=o.province_code,
                name=o.name,
                hospital_type=o.hospital_type,
                province=o.province,
                latitude=o.latitude,
                longitude=o.longitude,
                beds=o.beds,
            )
            for o in db_orgs
        ],
        patients=[
            HospitalPatientRecord(
                patient_id=p.patient_id,
                hospital_code=p.organization.hospital_code,
                hn=p.hn,
                person_key=p.person_key,
                gender=p.gender,
                birth_date=p.birth_date,
                village_code=p.village_code,
                insurance_scheme=p.insurance_scheme,
                registered_date=p.registered_date,
            )
            for p in db_pts
        ],
        encounters=[
            HospitalEncounterRecord(
                encounter_id=e.encounter_id,
                hospital_code=e.organization.hospital_code,
                patient_id=e.patient.patient_id,
                encounter_class=e.encounter_class,
                status=e.status,
                start_time=e.start_time.astimezone(TH_TZ),
                icd10_raw=e.icd10_raw,
                icd10_code=e.icd10_code,
                diagnosis_th=e.diagnosis_th,
                cost_baht=e.cost_baht,
            )
            for e in db_encs
        ],
        data_quality=HospitalDataQuality.model_validate(meta.quality or {}),
        synced_at=meta.synced_at,
        upstream_warning=upstream_warning,
    )


def get_hospital_ubon_data(
    year: int = 2025,
    force_refresh: bool = False,
) -> tuple[HospitalUbonReportResponse, str]:
    """คืน (report, data_from) โดย data_from เป็น 'cache' | 'database' | 'api'"""
    province = UBON_PROVINCE_TH
    key = _cache_key(province, year)

    if not force_refresh:
        cached = cache.get(key)
        if cached is not None:
            return cached, "cache"
        existing = _load_from_db(province=province, year=year)
        if existing is not None:
            cache.set(key, existing, timeout=HOSPITAL_CACHE_TIMEOUT)
            return existing, "database"

    try:
        fetched = _fetch_from_api(province=province, year=year)
        existing_meta = HospitalSyncMeta.objects.filter(
            province=province,
            year=year,
        ).first()
        if existing_meta is not None:
            if (
                len(fetched.organizations) < existing_meta.org_count
                or len(fetched.patients) < existing_meta.patient_count
                or len(fetched.encounters) < existing_meta.encounter_count
            ):
                raise RuntimeError(
                    f"ข้อมูลต้นทางส่งมาไม่ครบ ({len(fetched.organizations)}/{existing_meta.org_count} รพ., "
                    f"{len(fetched.patients)}/{existing_meta.patient_count} HN, "
                    f"{len(fetched.encounters)}/{existing_meta.encounter_count} ครั้ง)"
                )
            prev_orgs = {
                item.get("hospital_code"): item
                for item in (existing_meta.quality or {}).get("organizations", [])
                if isinstance(item, dict) and item.get("hospital_code")
            }
            for oq in fetched.data_quality.organizations:
                prev = prev_orgs.get(oq.hospital_code)
                if prev and (
                    oq.patient_hn_count < int(prev.get("patient_hn_count", 0))
                    or oq.encounter_count < int(prev.get("encounter_count", 0))
                ):
                    raise RuntimeError(
                        f"ข้อมูลต้นทางของ รพ.{oq.hospital_code} ส่งมาไม่ครบเมื่อเทียบกับฐานข้อมูลเดิม"
                    )
        saved = _save_to_db(fetched)
        cache.set(key, saved, timeout=HOSPITAL_CACHE_TIMEOUT)
        return saved, "api"
    except (RuntimeError, DatabaseError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูลโรงพยาบาลไม่ผ่านการตรวจสอบ Schema ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = sanitize_error(raw_msg)
        logger.warning(
            "ดึงข้อมูลโรงพยาบาลสดไม่สำเร็จ (%s): ตรวจสอบข้อมูลสำรองในฐานข้อมูล",
            safe_reason,
        )

        fallback = _load_from_db(
            province=province,
            year=year,
            upstream_warning=(
                f"ดึงข้อมูลโรงพยาบาลสดจาก API ไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
            ),
        )
        if fallback is not None:
            cache.set(key, fallback, timeout=HOSPITAL_DB_FALLBACK_CACHE_TIMEOUT)
            return fallback, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลโรงพยาบาลจังหวัด {province} ได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from None
