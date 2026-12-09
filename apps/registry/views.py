from collections import Counter, defaultdict
from datetime import date
from typing import Any

from django.db import DatabaseError
from django.shortcuts import render
from pydantic import ValidationError

from core.schemas import RegistryUbonReportResponse

from . import services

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
THAI_WEEKDAYS = [
    "จันทร์",
    "อังคาร",
    "พุธ",
    "พฤหัสบดี",
    "ศุกร์",
    "เสาร์",
    "อาทิตย์",
]
HOLIDAY_TYPE_LABELS = {
    "national": "วันหยุดราชการประจำปี",
    "substitute": "วันหยุดชดเชย",
    "observance": "วันสำคัญทั่วไป (ไม่ใช่วันหยุดราชการหลัก)",
    "shopping_event": "แคมเปญช้อปปิ้งออนไลน์ (ไม่ใช่ราชการ)",
}
ISSUE_TYPE_LABELS = {
    "invalid_row": "แถวข้อมูลซ้ำหรือผิดรูปแบบ",
    "status_date_mismatch": "สถานะกิจการขัดแย้งกับวันที่เลิกกิจการ",
    "closed_establishment": "กิจการเลิกดำเนินการแล้ว (ห้ามนับเป็นคู่แข่งปัจจุบัน)",
    "duplicate_store_name": "ชื่อร้านซ้ำกันคนละเลขทะเบียน",
    "duplicate_holiday_date": "วันเดียวมีหลายรายการซ้อนกัน (1:N Join Trap)",
    "non_official_holiday": "รายการที่ไม่ใช่วันหยุดราชการปะปนในไฟล์",
    "source_fallback_search_api": "สลับใช้ API ค้นหาสำรองแทนไฟล์ CSV",
}


def _format_be_date(d: date | None) -> str | None:
    if d is None:
        return None
    return f"{d.day:02d}/{d.month:02d}/{d.year + 543}"


def _build_registry_context(
    report: RegistryUbonReportResponse,
    data_from: str,
) -> dict[str, Any]:
    ests = report.establishments
    hols = report.holidays
    dq = report.data_quality

    total_est = len(ests)
    active_ests = [e for e in ests if e.is_active]
    closed_ests = [e for e in ests if not e.is_active]
    retention_pct = round((len(active_ests) / total_est) * 100.0, 1) if total_est > 0 else 0.0

    active_hypermarkets = [e for e in active_ests if e.tsic_code == "47111"]
    juristic_count = sum(1 for e in ests if e.entity_type == "นิติบุคคล")
    individual_count = sum(1 for e in ests if e.entity_type == "บุคคลธรรมดา")

    # 1. TSIC breakdown (Active vs Closed) sorted by total descending
    tsic_groups: dict[tuple[str, str], dict[str, int]] = defaultdict(
        lambda: {"active": 0, "closed": 0}
    )
    for e in ests:
        key = (e.tsic_code, e.business_type_th)
        if e.is_active:
            tsic_groups[key]["active"] += 1
        else:
            tsic_groups[key]["closed"] += 1

    sorted_tsic = sorted(
        tsic_groups.items(),
        key=lambda item: (-(item[1]["active"] + item[1]["closed"]), item[0][0]),
    )

    # 2. Subdistrict / District breakdown
    subloc_groups: dict[str, dict[str, int]] = defaultdict(
        lambda: {"active": 0, "closed": 0}
    )
    for e in ests:
        if e.subdistrict_th and e.district_th:
            loc_label = f"ต.{e.subdistrict_th} (อ.{e.district_th})"
        elif e.district_th:
            loc_label = f"อ.{e.district_th}"
        else:
            loc_label = "ไม่ระบุตำบล/อำเภอ"
        if e.is_active:
            subloc_groups[loc_label]["active"] += 1
        else:
            subloc_groups[loc_label]["closed"] += 1

    sorted_subloc = sorted(
        subloc_groups.items(),
        key=lambda item: (-(item[1]["active"] + item[1]["closed"]), item[0]),
    )
    top_subdistrict_label = sorted_subloc[0][0] if sorted_subloc else "-"
    top_subdistrict_count = (
        sorted_subloc[0][1]["active"] + sorted_subloc[0][1]["closed"]
        if sorted_subloc
        else 0
    )

    # 3. Registration year (B.E.) trend stacked by entity_type
    years_be_set = {e.registered_date.year + 543 for e in ests}
    if years_be_set:
        min_be, max_be = min(years_be_set), max(years_be_set)
        be_years_axis = list(range(min_be, max_be + 1))
    else:
        be_years_axis = []

    reg_by_be_juristic: Counter[int] = Counter()
    reg_by_be_individual: Counter[int] = Counter()
    for e in ests:
        y_be = e.registered_date.year + 543
        if e.entity_type == "นิติบุคคล":
            reg_by_be_juristic[y_be] += 1
        else:
            reg_by_be_individual[y_be] += 1

    # 4. Holiday analysis & monthly breakdown
    hol_by_date: dict[date, list[Any]] = defaultdict(list)
    for h in hols:
        hol_by_date[h.holiday_date].append(h)

    overlapping_dates = {d for d, items in hol_by_date.items() if len(items) > 1}
    official_dates = {h.holiday_date for h in hols if h.is_official_holiday}

    hol_month_counts: dict[str, list[int]] = {
        "national": [0] * 12,
        "substitute": [0] * 12,
        "observance": [0] * 12,
        "shopping_event": [0] * 12,
    }
    for h in hols:
        m_idx = h.holiday_date.month - 1
        if h.holiday_type in hol_month_counts:
            hol_month_counts[h.holiday_type][m_idx] += 1

    stats = {
        "nationwide_csv_rows": dq.nationwide_csv_rows,
        "establishment_source": dq.establishment_source,
        "total_establishments": total_est,
        "active_establishments": len(active_ests),
        "closed_establishments": len(closed_ests),
        "retention_pct": retention_pct,
        "active_hypermarkets": len(active_hypermarkets),
        "juristic_count": juristic_count,
        "individual_count": individual_count,
        "top_subdistrict_label": top_subdistrict_label,
        "top_subdistrict_count": top_subdistrict_count,
        "holiday_year_rows": len(hols),
        "holiday_unique_dates": len(hol_by_date),
        "official_holiday_dates": len(official_dates),
        "shopping_event_rows": dq.shopping_event_rows,
        "observance_rows": dq.observance_rows,
        "overlapping_holiday_dates_count": len(overlapping_dates),
    }

    hypermarkets_summary = [
        {
            "source_seq": e.source_seq,
            "store_name": e.store_name,
            "owner_name": e.owner_name or "-",
            "registration_no": e.registration_no,
            "branch_no": e.branch_no or "-",
            "is_pos_anchor": e.branch_no == "00082",
            "address_th": e.address_th,
            "latitude": e.latitude,
            "longitude": e.longitude,
            "registered_date_be": _format_be_date(e.registered_date),
        }
        for e in sorted(active_hypermarkets, key=lambda x: (x.branch_no != "00082", x.source_seq))
    ]

    dup_store_names = {
        name for name, c in Counter(e.store_name for e in ests).items() if c > 1
    }

    establishments_payload = [
        {
            "source_seq": e.source_seq,
            "registration_no": e.registration_no,
            "branch_no": e.branch_no or None,
            "entity_type": e.entity_type,
            "owner_name": e.owner_name,
            "store_name": e.store_name,
            "is_duplicate_name": e.store_name in dup_store_names,
            "is_pos_anchor": e.branch_no == "00082",
            "tsic_code": e.tsic_code,
            "business_type_th": e.business_type_th,
            "address_th": e.address_th,
            "district_th": e.district_th,
            "subdistrict_th": e.subdistrict_th,
            "latitude": e.latitude,
            "longitude": e.longitude,
            "registered_date": e.registered_date.isoformat(),
            "registered_date_be": _format_be_date(e.registered_date),
            "status": e.status,
            "is_active": e.is_active,
            "dissolved_date": e.dissolved_date.isoformat() if e.dissolved_date else None,
            "dissolved_date_be": _format_be_date(e.dissolved_date),
        }
        for e in ests
    ]

    holidays_payload = [
        {
            "holiday_date": h.holiday_date.isoformat(),
            "holiday_date_be": _format_be_date(h.holiday_date),
            "weekday_th": THAI_WEEKDAYS[h.holiday_date.weekday()],
            "month_num": h.holiday_date.month,
            "holiday_name": h.holiday_name,
            "holiday_type": h.holiday_type,
            "holiday_type_label": HOLIDAY_TYPE_LABELS.get(h.holiday_type, h.holiday_type),
            "is_official_holiday": h.is_official_holiday,
            "is_overlapping_date": h.holiday_date in overlapping_dates,
        }
        for h in hols
    ]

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

    charts_payload = {
        "tsic_breakdown": {
            "labels": [f"{code} · {bname}" for (code, bname), _ in sorted_tsic],
            "active": [counts["active"] for _, counts in sorted_tsic],
            "closed": [counts["closed"] for _, counts in sorted_tsic],
        },
        "subdistrict_breakdown": {
            "labels": [label for label, _ in sorted_subloc],
            "active": [counts["active"] for _, counts in sorted_subloc],
            "closed": [counts["closed"] for _, counts in sorted_subloc],
        },
        "registration_trend_be": {
            "labels": [f"พ.ศ. {y}" for y in be_years_axis],
            "juristic": [reg_by_be_juristic[y] for y in be_years_axis],
            "individual": [reg_by_be_individual[y] for y in be_years_axis],
        },
        "holiday_monthly": {
            "labels": THAI_MONTHS,
            "national": hol_month_counts["national"],
            "substitute": hol_month_counts["substitute"],
            "observance": hol_month_counts["observance"],
            "shopping_event": hol_month_counts["shopping_event"],
        },
    }

    tsic_choices = [
        {"code": code, "label": f"{code} — {bname}"}
        for (code, bname), _ in sorted_tsic
    ]
    subdistrict_choices = sorted(
        {e.subdistrict_th for e in ests if e.subdistrict_th}
    )

    return {
        "report": report,
        "data_from": data_from,
        "error_message": None,
        "stats": stats,
        "hypermarkets_summary": hypermarkets_summary,
        "quality_issues": quality_issues,
        "tsic_choices": tsic_choices,
        "subdistrict_choices": subdistrict_choices,
        "charts_payload": charts_payload,
        "establishments_payload": establishments_payload,
        "holidays_payload": holidays_payload,
    }


def get_registry(request):
    force_refresh = request.GET.get("refresh") == "1"
    try:
        report, data_from = services.get_registry_ubon_data(
            year=2025,
            force_refresh=force_refresh,
        )
        context = _build_registry_context(report=report, data_from=data_from)
    except (RuntimeError, DatabaseError, ValidationError, ValueError) as exc:
        clean_err = services.sanitize_error(str(exc)).strip()
        context = {
            "report": None,
            "data_from": "error",
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลทะเบียนพาณิชย์และปฏิทินวันหยุดได้ในขณะนี้",
            "stats": None,
            "hypermarkets_summary": [],
            "quality_issues": [],
            "tsic_choices": [],
            "subdistrict_choices": [],
            "charts_payload": {},
            "establishments_payload": [],
            "holidays_payload": [],
        }

    return render(request, "registry/registry.html", context)
