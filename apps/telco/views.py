from collections import defaultdict
from datetime import date
from typing import Any

from django.db import DatabaseError
from django.shortcuts import render
from pydantic import ValidationError

from core.schemas import TelcoFootfallRecord, TelcoUbonReportResponse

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
THAI_WEEKDAYS = [
    "จันทร์",
    "อังคาร",
    "พุธ",
    "พฤหัสบดี",
    "ศุกร์",
    "เสาร์",
    "อาทิตย์",
]
ISSUE_TYPE_LABELS = {
    "missing_file": "ไม่พบไฟล์รายวัน (.jsonl.gz)",
    "missing_hours_month": "ชั่วโมงขาดหายรายเดือน (ไม่มีแถว)",
    "suppressed_null_month": "ค่าถูกปิดบังตามเกณฑ์ความเป็นส่วนตัว (null)",
    "duplicate_hour": "ข้อมูลซ้ำในชั่วโมงเดียวกัน",
    "out_of_range": "ค่าผิดปกติทางกายภาพ",
}


def _mean_or_none(values: list[float], digits: int = 1) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), digits)


def _build_tower_scope_series(
    rows: list[TelcoFootfallRecord],
    oor_keys: set[tuple[str, str]],
) -> dict[str, Any]:
    hour_users: dict[int, list[float]] = defaultdict(list)
    hour_suppressed: dict[int, int] = defaultdict(int)
    weekday_hour_users: dict[int, dict[int, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    month_hour_users: dict[int, dict[int, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )

    for r in rows:
        dt = r.hour_start.astimezone(TH_TZ)
        h = dt.hour
        wd = dt.date().weekday()
        m = dt.date().month
        if r.active_users is not None:
            val = float(r.active_users)
            hour_users[h].append(val)
            weekday_hour_users[wd][h].append(val)
            month_hour_users[m][h].append(val)
        elif (r.tower_id, dt.strftime("%Y-%m-%d %H:%M")) not in oor_keys:
            hour_suppressed[h] += 1

    def _stratified_mean(by_hour: dict[int, list[float]]) -> float | None:
        h_means = [
            sum(vals) / len(vals)
            for h in range(24)
            if (vals := by_hour.get(h))
        ]
        return _mean_or_none(h_means, digits=1)

    return {
        "hourly_avg_users": [_mean_or_none(hour_users[h], digits=1) for h in range(24)],
        "hourly_suppressed_counts": [hour_suppressed[h] for h in range(24)],
        "weekday_avg_hourly_users": [
            _stratified_mean(weekday_hour_users[wd]) for wd in range(7)
        ],
        "monthly_avg_hourly_users": [
            _stratified_mean(month_hour_users[m]) for m in range(1, 13)
        ],
    }


def _build_all_scope_series(tower_scopes: list[dict[str, Any]]) -> dict[str, Any]:
    def _sum_means(field: str, length: int) -> list[float | None]:
        out: list[float | None] = []
        for idx in range(length):
            vals = [
                sc[field][idx]
                for sc in tower_scopes
                if sc[field][idx] is not None
            ]
            out.append(round(sum(vals), 1) if vals else None)
        return out

    return {
        # รวมค่าเฉลี่ยรายเสาในแต่ละช่วงเวลา เพื่อไม่ให้เสาที่ถูกปิดบังค่า (null) ถูกนับเป็น 0 คน
        "hourly_avg_users": _sum_means("hourly_avg_users", 24),
        "hourly_suppressed_counts": [
            sum(sc["hourly_suppressed_counts"][h] for sc in tower_scopes)
            for h in range(24)
        ],
        "weekday_avg_hourly_users": _sum_means("weekday_avg_hourly_users", 7),
        "monthly_avg_hourly_users": _sum_means("monthly_avg_hourly_users", 12),
    }


def _build_telco_context(
    report: TelcoUbonReportResponse,
    data_from: str,
) -> dict[str, Any]:
    tower_by_id = {t.tower_id: t for t in report.towers}
    quality_by_id = {q.tower_id: q for q in report.data_quality.towers}
    oor_keys = {
        (i.tower_id, i.period_label)
        for i in report.data_quality.issues
        if i.issue_type == "out_of_range" and i.period_label
    }
    rows_by_tower: dict[str, list[TelcoFootfallRecord]] = defaultdict(list)

    max_single_hour_users: int | None = None
    max_single_hour_tower = "-"

    daily_buckets: dict[tuple[date, str], dict[str, Any]] = {}

    for r in report.readings:
        rows_by_tower[r.tower_id].append(r)
        dt = r.hour_start.astimezone(TH_TZ)
        d = dt.date()
        h = dt.hour

        if r.active_users is not None:
            if max_single_hour_users is None or r.active_users > max_single_hour_users:
                max_single_hour_users = r.active_users
                max_single_hour_tower = r.tower_id

        b_key = (d, r.tower_id)
        if b_key not in daily_buckets:
            daily_buckets[b_key] = {
                "received_hours": 0,
                "suppressed_hours": 0,
                "vals": [],
                "peak_val": None,
                "peak_hour": None,
            }
        b = daily_buckets[b_key]
        b["received_hours"] += 1
        if r.active_users is None:
            if (r.tower_id, dt.strftime("%Y-%m-%d %H:%M")) not in oor_keys:
                b["suppressed_hours"] += 1
        else:
            b["vals"].append(float(r.active_users))
            if b["peak_val"] is None or r.active_users > b["peak_val"]:
                b["peak_val"] = r.active_users
                b["peak_hour"] = h

    daily_summary_payload: list[dict[str, Any]] = []
    for (d, tid), b in daily_buckets.items():
        tw = tower_by_id.get(tid)
        wd = d.weekday()
        ph = b["peak_hour"]
        daily_summary_payload.append(
            {
                "obs_date": d.isoformat(),
                "month": d.month,
                "weekday_idx": wd,
                "weekday_th": THAI_WEEKDAYS[wd],
                "is_weekend": wd >= 5,
                "tower_id": tid,
                "operator": tw.operator if tw else "-",
                "technology": tw.technology if tw else "-",
                "received_hours": b["received_hours"],
                "valid_hours": len(b["vals"]),
                "suppressed_hours": b["suppressed_hours"],
                "has_missing_hours": b["received_hours"] < 24,
                "has_suppressed_hours": b["suppressed_hours"] > 0,
                "avg_active_users": _mean_or_none(b["vals"], digits=1),
                "peak_active_users": b["peak_val"],
                "peak_hour_label": f"{ph:02d}:00–{(ph + 1) % 24:02d}:00" if ph is not None else "-",
            }
        )
    daily_summary_payload.sort(
        key=lambda x: (x["obs_date"], x["tower_id"]), reverse=True
    )

    scopes: dict[str, dict[str, Any]] = {}
    tower_scope_list: list[dict[str, Any]] = []
    towers_summary: list[dict[str, Any]] = []

    expected_hours_total = 0
    received_hours_total = 0
    valid_hours_total = 0
    suppressed_hours_total = 0
    missing_hours_total = 0

    busiest_tower_id = "-"
    busiest_tower_avg: float | None = None
    operators_set: set[str] = set()

    for t in report.towers:
        operators_set.add(t.operator)
        t_rows = rows_by_tower.get(t.tower_id, [])
        t_scope = _build_tower_scope_series(t_rows, oor_keys=oor_keys)
        scopes[t.tower_id] = t_scope
        tower_scope_list.append(t_scope)

        tq = quality_by_id.get(t.tower_id)
        exp_h = tq.expected_hours if tq else 0
        rec_h = tq.received_hours if tq else len(t_rows)
        val_h = tq.valid_hours if tq else sum(1 for x in t_rows if x.active_users is not None)
        sup_h = (
            tq.suppressed_hours
            if tq
            else sum(
                1
                for x in t_rows
                if x.active_users is None
                and (
                    t.tower_id,
                    x.hour_start.astimezone(TH_TZ).strftime("%Y-%m-%d %H:%M"),
                )
                not in oor_keys
            )
        )
        miss_h = tq.missing_hours if tq else 0

        expected_hours_total += exp_h
        received_hours_total += rec_h
        valid_hours_total += val_h
        suppressed_hours_total += sup_h
        missing_hours_total += miss_h

        t_vals = [float(x.active_users) for x in t_rows if x.active_users is not None]
        # ใช้ค่าเฉลี่ยแบบถ่วงน้ำหนักทั้ง 24 ชั่วโมงเท่ากัน (Hour-Stratified Mean) เพื่อไม่ให้ชั่วโมงดึกที่ถูกปิดบังค่าดึงค่าเฉลี่ยเอนไปทางกลางวัน
        t_hourly_non_null = [v for v in t_scope["hourly_avg_users"] if v is not None]
        t_avg = _mean_or_none(t_hourly_non_null, digits=1)
        t_max = int(max(t_vals)) if t_vals else None
        t_min = int(min(t_vals)) if t_vals else None

        if t_avg is not None and (busiest_tower_avg is None or t_avg > busiest_tower_avg):
            busiest_tower_avg = t_avg
            busiest_tower_id = t.tower_id

        # หาชั่วโมงพีคประจำเสา
        t_best_h: int | None = None
        t_best_val: float | None = None
        for h_idx, h_val in enumerate(t_scope["hourly_avg_users"]):
            if h_val is not None and (t_best_val is None or h_val > t_best_val):
                t_best_val = h_val
                t_best_h = h_idx

        towers_summary.append(
            {
                "tower_id": t.tower_id,
                "operator": t.operator,
                "technology": t.technology,
                "latitude": t.latitude,
                "longitude": t.longitude,
                "installed_date": t.installed_date.isoformat(),
                "expected_hours": exp_h,
                "received_hours": rec_h,
                "valid_hours": val_h,
                "suppressed_hours": sup_h,
                "missing_hours": miss_h,
                "avg_active_users": t_avg,
                "peak_active_users": t_max,
                "min_active_users": t_min,
                "peak_hour_label": (
                    f"{t_best_h:02d}:00–{(t_best_h + 1) % 24:02d}:00"
                    if t_best_h is not None
                    else "-"
                ),
            }
        )

    scopes["ALL"] = _build_all_scope_series(tower_scope_list)

    tower_avgs = [
        t["avg_active_users"] for t in towers_summary if t["avg_active_users"] is not None
    ]
    combined_avg_hourly_users = round(sum(tower_avgs), 1) if tower_avgs else None

    all_hourly = scopes["ALL"]["hourly_avg_users"]
    best_h: int | None = None
    best_h_val: float | None = None
    for h_idx, h_val in enumerate(all_hourly):
        if h_val is not None and (best_h_val is None or h_val > best_h_val):
            best_h_val = h_val
            best_h = h_idx

    peak_hour_label = (
        f"{best_h:02d}:00–{(best_h + 1) % 24:02d}:00 น." if best_h is not None else "-"
    )

    completeness_pct = (
        round(received_hours_total / expected_hours_total * 100.0, 1)
        if expected_hours_total > 0
        else 0.0
    )

    stats = {
        "tower_count": len(report.towers),
        "reading_count": len(report.readings),
        "expected_hours_total": expected_hours_total,
        "received_hours_total": received_hours_total,
        "valid_hours_total": valid_hours_total,
        "suppressed_hours_total": suppressed_hours_total,
        "missing_hours_total": missing_hours_total,
        "fetched_files": report.data_quality.fetched_files,
        "expected_files": report.data_quality.expected_files,
        "missing_files_count": len(report.data_quality.missing_files),
        "completeness_pct": completeness_pct,
        "combined_avg_hourly_users": combined_avg_hourly_users,
        "peak_hour_label": peak_hour_label,
        "peak_hour_avg_users": best_h_val,
        "busiest_tower_id": busiest_tower_id,
        "busiest_tower_avg_users": busiest_tower_avg,
        "max_single_hour_users": max_single_hour_users,
        "max_single_hour_tower": max_single_hour_tower,
    }

    quality_issues = []
    for iss in report.data_quality.issues:
        tw = tower_by_id.get(iss.tower_id)
        quality_issues.append(
            {
                "tower_id": iss.tower_id,
                "operator": tw.operator if tw else "ทุกเสา",
                "period_label": iss.period_label or "-",
                "issue_type": iss.issue_type,
                "issue_label": ISSUE_TYPE_LABELS.get(iss.issue_type, iss.issue_type),
                "count": iss.count,
                "detail": iss.detail,
            }
        )

    charts_payload = {
        "hour_labels": [f"{h:02d}:00" for h in range(24)],
        "weekday_labels": THAI_WEEKDAYS,
        "month_labels": THAI_MONTHS,
        "scopes": scopes,
        "tower_compare": {
            "labels": [f"{t['tower_id']} ({t['technology']})" for t in towers_summary],
            "avg_users": [t["avg_active_users"] for t in towers_summary],
            "peak_users": [t["peak_active_users"] for t in towers_summary],
            "suppressed_hours": [t["suppressed_hours"] for t in towers_summary],
        },
    }

    months_choices = [
        {"num": idx + 1, "label": label} for idx, label in enumerate(THAI_MONTHS)
    ]

    return {
        "report": report,
        "data_from": data_from,
        "error_message": None,
        "stats": stats,
        "towers_summary": towers_summary,
        "operators": sorted(operators_set),
        "quality_issues": quality_issues,
        "months_choices": months_choices,
        "charts_payload": charts_payload,
        "daily_summary_payload": daily_summary_payload,
    }


def get_telco(request):
    force_refresh = request.GET.get("refresh") == "1"
    try:
        report, data_from = services.get_telco_ubon_data(
            year=2025,
            force_refresh=force_refresh,
        )
        context = _build_telco_context(report=report, data_from=data_from)
    except (RuntimeError, DatabaseError, ValidationError, ValueError) as exc:
        clean_err = services.sanitize_error(str(exc)).strip()
        context = {
            "report": None,
            "data_from": "error",
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลผู้ใช้งานเสาสัญญาณมือถือได้ในขณะนี้",
            "stats": None,
            "towers_summary": [],
            "operators": [],
            "quality_issues": [],
            "months_choices": [],
            "charts_payload": {},
            "daily_summary_payload": [],
        }

    return render(request, "telco/telco.html", context)
