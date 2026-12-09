from collections import Counter, defaultdict
from datetime import date
from statistics import median
from typing import Any

from django.db import DatabaseError
from django.shortcuts import render
from pydantic import ValidationError

from core.schemas import (
    HospitalEncounterRecord,
    HospitalPatientRecord,
    HospitalUbonReportResponse,
)

from . import services
from .parsers import TH_TZ

THAI_MONTHS = [
    "ม.ค.",
    "ก.พ.",
    "มี.ค.",
    "เม.ย.",
    "พ.ค.",
    "มิ.ย.",
    "ก.ค.",
    "ส.ค.",
    "ก.ย.",
    "ต.ค.",
    "พ.ย.",
    "ธ.ค.",
]
AGE_BRACKETS = ["0–17 ปี", "18–34 ปี", "35–49 ปี", "50–64 ปี", "65+ ปี"]
INSURANCE_ORDER = ["บัตรทอง", "ประกันสังคม", "ข้าราชการ"]
ISSUE_TYPE_LABELS = {
    "icd10_format_mixed": "รหัสโรค ICD-10 ปนรูปแบบมีจุดและไม่มีจุด",
    "invalid_icd10": "รหัสโรคผิดรูปแบบมาตรฐาน ICD-10",
    "multi_hn_person": "ผู้ป่วยคนเดียวมีหลาย HN ข้ามโรงพยาบาล",
    "person_demographics_conflict": "ข้อมูลเพศ/วันเกิดไม่ตรงกันระหว่าง HN ของคนเดียวกัน",
    "registered_before_birth": "วันลงทะเบียนผู้ป่วย (registered_date) ก่อนวันเกิด",
    "village_out_of_province": "ผู้ป่วยนอกเขต จ.อุบลราชธานี มารับบริการ",
    "orphan_encounter": "Encounter อ้างอิงผู้ป่วยที่ไม่อยู่ในทะเบียน",
    "out_of_year": "Encounter อยู่นอกปีปฏิทินเป้าหมาย",
    "missing_value": "ค่าข้อมูลขาดหาย (เก็บเป็น None)",
}


def _icd_chapter_label(code: str | None) -> str:
    if not code:
        return "ไม่ระบุ/รหัสผิดรูป"
    first = code[0].upper()
    if first == "I":
        return "ระบบไหลเวียนเลือด / ความดัน (I)"
    if first == "J":
        return "ระบบทางเดินหายใจ (J)"
    if first == "E":
        return "ต่อมไร้ท่อ / เบาหวาน / เมตาบอลิซึม (E)"
    if first == "M":
        return "กล้ามเนื้อและกระดูก (M)"
    if first == "Z":
        return "ตรวจสุขภาพและบริการป้องกัน (Z)"
    if first in {"A", "B"}:
        return "โรคติดเชื้อ (A–B)"
    if first in {"V", "W", "X", "Y", "S", "T"}:
        return "อุบัติเหตุและการบาดเจ็บ (S–Y)"
    return f"หมวดอื่นๆ ({first})"


def _is_reg_before_birth(p: HospitalPatientRecord) -> bool:
    return (
        p.registered_date is not None
        and p.birth_date is not None
        and p.registered_date < p.birth_date
    )


def _age_bracket_index(birth_date: date | None, ref_date: date) -> int | None:
    if birth_date is None or birth_date > ref_date:
        return None
    age = (
        ref_date.year
        - birth_date.year
        - ((ref_date.month, ref_date.day) < (birth_date.month, birth_date.day))
    )
    if age < 0 or age > 130:
        return None
    if age <= 17:
        return 0
    if age <= 34:
        return 1
    if age <= 49:
        return 2
    if age <= 64:
        return 3
    return 4


def _mean_or_none(values: list[int | float], digits: int = 1) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), digits)


def _median_or_none(values: list[int | float], digits: int = 1) -> float | None:
    if not values:
        return None
    return round(float(median(values)), digits)


def _build_scope_charts(
    encounters: list[HospitalEncounterRecord],
    pk_by_pid: dict[str, str],
) -> dict[str, Any]:
    monthly = {
        "OPD": [0] * 12,
        "ER": [0] * 12,
        "IPD": [0] * 12,
    }
    by_icd_visits: Counter[str] = Counter()
    by_icd_persons: dict[str, set[str]] = defaultdict(set)
    by_icd_names: dict[str, Counter[str]] = defaultdict(Counter)

    for e in encounters:
        dt_th = e.start_time.astimezone(TH_TZ)
        m_idx = dt_th.month - 1
        if e.encounter_class in monthly:
            monthly[e.encounter_class][m_idx] += 1

        code = e.icd10_code or "ไม่ระบุรหัส"
        by_icd_visits[code] += 1
        pk = pk_by_pid.get(e.patient_id)
        if pk:
            by_icd_persons[code].add(pk)
        if e.diagnosis_th:
            by_icd_names[code][e.diagnosis_th] += 1

    top_codes = [code for code, _ in by_icd_visits.most_common(10)]
    top_labels = []
    for code in top_codes:
        disp = by_icd_names[code].most_common(1)[0][0] if by_icd_names[code] else "-"
        short_disp = disp if len(disp) <= 26 else disp[:25] + "…"
        top_labels.append(f"{code} · {short_disp}")

    return {
        "monthly_opd": monthly["OPD"],
        "monthly_er": monthly["ER"],
        "monthly_ipd": monthly["IPD"],
        "top_icd_labels": top_labels,
        "top_icd_visits": [by_icd_visits[c] for c in top_codes],
        "top_icd_persons": [len(by_icd_persons[c]) for c in top_codes],
    }


def _build_hospital_context(
    report: HospitalUbonReportResponse,
    data_from: str,
) -> dict[str, Any]:
    orgs = report.organizations
    patients = report.patients
    encounters = report.encounters
    dq = report.data_quality

    pk_by_pid = {p.patient_id: p.person_key for p in patients}

    # เลือกแถวตัวแทนต่อ person_key อย่างคงที่ (ให้แถวที่วันลงทะเบียนไม่ขัดแย้งกับวันเกิดมาก่อน แล้วเรียงตาม patient_id)
    by_person: dict[str, list[HospitalPatientRecord]] = defaultdict(list)
    for p in patients:
        by_person[p.person_key].append(p)

    rep_patients: list[HospitalPatientRecord] = []
    for _pk, group in sorted(by_person.items(), key=lambda kv: kv[0]):
        chosen = sorted(
            group,
            key=lambda p: (_is_reg_before_birth(p), p.patient_id),
        )[0]
        rep_patients.append(chosen)

    ref_date = date(report.year, 12, 31)
    age_male = [0] * len(AGE_BRACKETS)
    age_female = [0] * len(AGE_BRACKETS)
    valid_age_persons = 0
    person_insurance_counts: Counter[str] = Counter()

    for rp in rep_patients:
        if not _is_reg_before_birth(rp):
            b_idx = _age_bracket_index(rp.birth_date, ref_date=ref_date)
            if b_idx is not None:
                valid_age_persons += 1
                if rp.gender == "male":
                    age_male[b_idx] += 1
                elif rp.gender == "female":
                    age_female[b_idx] += 1
        person_insurance_counts[rp.insurance_scheme or "ไม่ระบุสิทธิ"] += 1

    # สรุปรายโรงพยาบาล
    pts_by_org: dict[str, list[HospitalPatientRecord]] = defaultdict(list)
    for p in patients:
        pts_by_org[p.hospital_code].append(p)

    encs_by_org: dict[str, list[HospitalEncounterRecord]] = defaultdict(list)
    for e in encounters:
        encs_by_org[e.hospital_code].append(e)

    oq_by_code = {oq.hospital_code: oq for oq in dq.organizations}

    hospitals_summary: list[dict[str, Any]] = []
    scopes: dict[str, Any] = {
        "ALL": _build_scope_charts(encounters, pk_by_pid=pk_by_pid)
    }

    for o in orgs:
        o_pts = pts_by_org[o.hospital_code]
        o_encs = encs_by_org[o.hospital_code]
        scopes[o.hospital_code] = _build_scope_charts(o_encs, pk_by_pid=pk_by_pid)

        cls_counts = Counter(e.encounter_class for e in o_encs)
        costs = [e.cost_baht for e in o_encs if e.cost_baht is not None]
        icd_counts = Counter(e.icd10_code for e in o_encs if e.icd10_code)
        icd_names: dict[str, Counter[str]] = defaultdict(Counter)
        for e in o_encs:
            if e.icd10_code and e.diagnosis_th:
                icd_names[e.icd10_code][e.diagnosis_th] += 1

        top_code = icd_counts.most_common(1)[0][0] if icd_counts else "-"
        top_diag = (
            icd_names[top_code].most_common(1)[0][0]
            if top_code != "-" and icd_names[top_code]
            else "-"
        )
        active_org_pks = {
            pk_by_pid[e.patient_id] for e in o_encs if e.patient_id in pk_by_pid
        }
        org_by_pk: dict[str, list[HospitalPatientRecord]] = defaultdict(list)
        for p in o_pts:
            org_by_pk[p.person_key].append(p)
        org_rep_pts = [
            sorted(grp, key=lambda p: (_is_reg_before_birth(p), p.patient_id))[0]
            for grp in org_by_pk.values()
        ]
        ins_org = Counter((p.insurance_scheme or "ไม่ระบุสิทธิ") for p in org_rep_pts)
        oq = oq_by_code.get(o.hospital_code)

        hospitals_summary.append(
            {
                "hospital_code": o.hospital_code,
                "name": o.name,
                "hospital_type": o.hospital_type,
                "beds": o.beds,
                "latitude": o.latitude,
                "longitude": o.longitude,
                "patient_hn_count": len(o_pts),
                "unique_person_count": len(org_rep_pts),
                "active_2025_person_count": len(active_org_pks),
                "encounter_count": len(o_encs),
                "opd_count": cls_counts.get("OPD", 0),
                "er_count": cls_counts.get("ER", 0),
                "ipd_count": cls_counts.get("IPD", 0),
                "avg_cost_baht": _mean_or_none(costs, digits=1),
                "top_icd10_code": top_code,
                "top_diagnosis_th": top_diag,
                "dotted_icd10_count": oq.dotted_icd10_count if oq else 0,
                "undotted_icd10_count": oq.undotted_icd10_count if oq else 0,
                "uc_count": ins_org.get("บัตรทอง", 0),
                "sss_count": ins_org.get("ประกันสังคม", 0),
                "csmbs_count": ins_org.get("ข้าราชการ", 0),
                "unknown_ins_count": ins_org.get("ไม่ระบุสิทธิ", 0),
            }
        )

    # สรุปรายกลุ่มโรค ICD-10 ที่ Normalize แล้ว (ไม่มีข้อมูลรายบุคคล)
    disease_groups: dict[str, list[HospitalEncounterRecord]] = defaultdict(list)
    for e in encounters:
        disease_groups[e.icd10_code or "INVALID"].append(e)

    diseases_payload: list[dict[str, Any]] = []
    for code, grp in disease_groups.items():
        names_cnt = Counter(e.diagnosis_th for e in grp if e.diagnosis_th)
        diag_name = names_cnt.most_common(1)[0][0] if names_cnt else "ไม่ระบุชื่อโรค"
        cls_c = Counter(e.encounter_class for e in grp)
        d_costs = [e.cost_baht for e in grp if e.cost_baht is not None]
        raw_variants = (
            []
            if code == "INVALID"
            else sorted({e.icd10_raw for e in grp if e.icd10_raw})
        )
        uniq_pks = {pk_by_pid[e.patient_id] for e in grp if e.patient_id in pk_by_pid}
        chapter = _icd_chapter_label(None if code == "INVALID" else code)

        diseases_payload.append(
            {
                "icd10_code": code,
                "diagnosis_th": diag_name,
                "chapter_label": chapter,
                "visit_count": len(grp),
                "unique_patients": len(uniq_pks),
                "opd_count": cls_c.get("OPD", 0),
                "er_count": cls_c.get("ER", 0),
                "ipd_count": cls_c.get("IPD", 0),
                "avg_cost_baht": _mean_or_none(d_costs, digits=1),
                "median_cost_baht": _median_or_none(d_costs, digits=1),
                "raw_variants": raw_variants,
                "raw_variants_count": len(raw_variants),
            }
        )

    diseases_payload.sort(key=lambda d: (-d["visit_count"], d["icd10_code"]))
    chapter_choices = sorted({d["chapter_label"] for d in diseases_payload})

    all_cls = Counter(e.encounter_class for e in encounters)
    all_costs = [e.cost_baht for e in encounters if e.cost_baht is not None]
    total_beds = sum(o.beds for o in orgs if o.beds is not None)

    stats = {
        "nationwide_org_count": dq.nationwide_org_count,
        "total_organizations": len(orgs),
        "total_beds": total_beds,
        "total_patient_hns": dq.total_patient_hn_rows,
        "unique_persons": dq.unique_person_count,
        "valid_age_persons": valid_age_persons,
        "multi_hn_persons": dq.multi_hn_person_count,
        "active_2025_hns": dq.active_2025_hn_count,
        "active_2025_persons": dq.active_2025_person_count,
        "total_encounters": len(encounters),
        "opd_count": all_cls.get("OPD", 0),
        "er_count": all_cls.get("ER", 0),
        "ipd_count": all_cls.get("IPD", 0),
        "avg_cost_baht": _mean_or_none(all_costs, digits=1),
        "median_cost_baht": _median_or_none(all_costs, digits=1),
        "raw_distinct_icd10": dq.raw_distinct_icd10_count,
        "normalized_distinct_icd10": dq.normalized_distinct_icd10_count,
        "uc_persons": person_insurance_counts.get("บัตรทอง", 0),
        "sss_persons": person_insurance_counts.get("ประกันสังคม", 0),
        "csmbs_persons": person_insurance_counts.get("ข้าราชการ", 0),
    }

    charts_payload = {
        "month_labels": THAI_MONTHS,
        "scopes": scopes,
        "insurance_by_hospital": {
            "labels": [h["name"] for h in hospitals_summary],
            "uc": [h["uc_count"] for h in hospitals_summary],
            "sss": [h["sss_count"] for h in hospitals_summary],
            "csmbs": [h["csmbs_count"] for h in hospitals_summary],
            "unknown": [h["unknown_ins_count"] for h in hospitals_summary],
        },
        "age_gender_pyramid": {
            "labels": AGE_BRACKETS,
            "male": age_male,
            "female": age_female,
        },
    }

    quality_issues = [
        {
            "record_key": iss.record_key,
            "issue_type": iss.issue_type,
            "issue_label": ISSUE_TYPE_LABELS.get(iss.issue_type, iss.issue_type),
            "count": iss.count,
            "detail": iss.detail,
        }
        for iss in dq.issues
    ]

    # ส่งเฉพาะข้อมูลเมตาของรายงาน ไม่ส่ง report.patients หรือ report.encounters ดิบเข้า Template เพื่อกัน PII รั่วไหล 100%
    report_meta = {
        "province": report.province,
        "year": report.year,
        "synced_at": report.synced_at,
        "upstream_warning": report.upstream_warning,
    }

    return {
        "report_meta": report_meta,
        "data_from": data_from,
        "error_message": None,
        "stats": stats,
        "hospitals_summary": hospitals_summary,
        "chapter_choices": chapter_choices,
        "quality_issues": quality_issues,
        "charts_payload": charts_payload,
        "diseases_payload": diseases_payload,
    }


def get_hospital(request):
    force_refresh = request.GET.get("refresh") == "1"
    try:
        report, data_from = services.get_hospital_ubon_data(
            year=2025,
            force_refresh=force_refresh,
        )
        context = _build_hospital_context(report=report, data_from=data_from)
    except (RuntimeError, DatabaseError, ValidationError, ValueError) as exc:
        clean_err = services.sanitize_error(str(exc)).strip()
        context = {
            "report_meta": None,
            "data_from": "error",
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลโรงพยาบาลและการรับบริการได้ในขณะนี้",
            "stats": None,
            "hospitals_summary": [],
            "chapter_choices": [],
            "quality_issues": [],
            "charts_payload": {},
            "diseases_payload": [],
        }

    return render(request, "hospital/hospital.html", context)
