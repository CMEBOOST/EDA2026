from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

from django.db import DatabaseError
from django.shortcuts import render
from pydantic import ValidationError

from core.schemas import FireIncidentRecord, FireUbonReportResponse

from . import parsers, services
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
CAUSE_ORDER = [
    "การเผาในที่โล่ง",
    "ไม่ทราบสาเหตุ",
    "บุหรี่/ธูปเทียน",
    "ประกอบอาหาร",
    "ไฟฟ้าลัดวงจร",
]
CHANNEL_ORDER = [
    "สายด่วน 199",
    "แอปพลิเคชัน",
    "วิทยุสื่อสาร/บันทึกมือ",
]
ISSUE_TYPE_LABELS = {
    "swapped_coordinates": "สลับค่าละติจูดและลองจิจูด (Swapped Lat/Lon)",
    "duplicate_incident_report": "เหตุเดียวกันถูกแจ้งซ้ำหลายช่องทาง (ยุบรวมคลัสเตอร์)",
    "missing_response_minutes": "แท็ก <response_minutes> ว่างเปล่า (เก็บเป็น None)",
    "zero_incident_month": "เดือนฤดูฝนไม่มีเหตุในจังหวัด (0 รายการ)",
    "orphan_station_reference": "รายงานอ้างอิงสถานีไม่อยู่ในจังหวัดเป้าหมาย",
}


def _format_be_datetime(dt: datetime) -> str:
    th = dt.astimezone(TH_TZ)
    return f"{th.day:02d}/{th.month:02d}/{th.year + 543} {th.hour:02d}:{th.minute:02d}"


def _mean_or_none(values: list[float], digits: int = 1) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), digits)


def _build_scope_series(
    events: list[dict[str, Any]],
    raw_rows: list[FireIncidentRecord],
) -> dict[str, Any]:
    monthly_open = [0] * 12
    monthly_struct = [0] * 12
    monthly_other = [0] * 12
    hourly_counts = [0] * 24
    cause_events: Counter[str] = Counter()
    cause_damage: Counter[str] = Counter()

    for ev in events:
        dt = ev["reported_at"].astimezone(TH_TZ)
        m_idx = dt.month - 1
        hourly_counts[dt.hour] += 1
        itype = ev["incident_type"]
        if itype == "ไฟไหม้หญ้า/ไร่/ป่า":
            monthly_open[m_idx] += 1
        elif itype == "บ้านเรือน":
            monthly_struct[m_idx] += 1
        else:
            monthly_other[m_idx] += 1

        cause_events[ev["cause"]] += 1
        cause_damage[ev["cause"]] += int(ev["damage_baht"])

    all_causes = list(CAUSE_ORDER)
    for c in sorted(cause_events.keys()):
        if c not in all_causes:
            all_causes.append(c)

    prim_ch: Counter[str] = Counter()
    dup_ch: Counter[str] = Counter()
    for r in raw_rows:
        if r.is_duplicate_report:
            dup_ch[r.report_channel] += 1
        else:
            prim_ch[r.report_channel] += 1

    all_channels = list(CHANNEL_ORDER)
    for ch in sorted(set(prim_ch.keys()) | set(dup_ch.keys())):
        if ch not in all_channels:
            all_channels.append(ch)

    return {
        "monthly_open_burn": monthly_open,
        "monthly_structure": monthly_struct,
        "monthly_other": monthly_other,
        "cause_labels": all_causes,
        "cause_event_counts": [cause_events[c] for c in all_causes],
        "cause_damage_baht": [cause_damage[c] for c in all_causes],
        "channel_labels": all_channels,
        "channel_primary_counts": [prim_ch[ch] for ch in all_channels],
        "channel_duplicate_counts": [dup_ch[ch] for ch in all_channels],
        "hourly_event_counts": hourly_counts,
    }


def _build_fire_context(
    report: FireUbonReportResponse,
    data_from: str,
) -> dict[str, Any]:
    stations = report.stations
    raw_incidents = report.incidents
    dq = report.data_quality

    unique_events = parsers.summarize_unique_events(raw_incidents)
    event_by_cid = {ev["cluster_primary_id"]: ev for ev in unique_events}

    total_events = len(unique_events)
    dry_season_events = sum(
        1 for ev in unique_events if ev["reported_at"].astimezone(TH_TZ).month in {2, 3, 4}
    )
    dry_season_pct = (
        round((dry_season_events / total_events) * 100.0, 1) if total_events > 0 else 0.0
    )

    valid_resps = [
        float(ev["response_minutes"])
        for ev in unique_events
        if ev["response_minutes"] is not None
    ]
    total_damage = sum(int(ev["damage_baht"]) for ev in unique_events)
    total_injuries = sum(int(ev["injuries"]) for ev in unique_events)
    total_deaths = sum(int(ev["deaths"]) for ev in unique_events)

    struct_events = [ev for ev in unique_events if ev["incident_type"] == "บ้านเรือน"]
    struct_damage = sum(int(ev["damage_baht"]) for ev in struct_events)
    struct_damage_pct = (
        round((struct_damage / total_damage) * 100.0, 1) if total_damage > 0 else 0.0
    )

    total_engines = sum(s.fire_engines for s in stations)

    stats = {
        "nationwide_station_count": dq.nationwide_station_count,
        "nationwide_incident_rows": dq.nationwide_incident_rows,
        "fetched_months": dq.fetched_months,
        "expected_months": dq.expected_months,
        "station_count": len(stations),
        "total_fire_engines": total_engines,
        "raw_report_count": len(raw_incidents),
        "unique_event_count": total_events,
        "duplicate_report_count": dq.duplicate_report_rows,
        "swapped_coords_count": dq.swapped_coords_rows,
        "dry_season_events": dry_season_events,
        "dry_season_pct": dry_season_pct,
        "avg_response_minutes": _mean_or_none(valid_resps, digits=1),
        "valid_response_events": len(valid_resps),
        "missing_response_events": dq.primary_missing_response_events,
        "total_damage_baht": total_damage,
        "total_injuries": total_injuries,
        "total_deaths": total_deaths,
        "structure_fire_events": len(struct_events),
        "structure_fire_damage_baht": struct_damage,
        "structure_damage_pct": struct_damage_pct,
    }

    sq_by_id = {sq.station_id: sq for sq in dq.stations}
    ev_by_station: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ev in unique_events:
        ev_by_station[ev["station_id"]].append(ev)

    raw_by_station: dict[str, list[FireIncidentRecord]] = defaultdict(list)
    for r in raw_incidents:
        raw_by_station[r.station_id].append(r)

    stations_summary: list[dict[str, Any]] = []
    scopes: dict[str, Any] = {
        "ALL": _build_scope_series(unique_events, raw_incidents)
    }

    for st in stations:
        s_evs = ev_by_station[st.station_id]
        s_raw = raw_by_station[st.station_id]
        scopes[st.station_id] = _build_scope_series(s_evs, s_raw)
        s_resps = [
            float(ev["response_minutes"])
            for ev in s_evs
            if ev["response_minutes"] is not None
        ]
        sq = sq_by_id.get(st.station_id)
        stations_summary.append(
            {
                "station_id": st.station_id,
                "station_name": st.station_name,
                "fire_engines": st.fire_engines,
                "latitude": st.latitude,
                "longitude": st.longitude,
                "raw_report_count": len(s_raw),
                "unique_event_count": len(s_evs),
                "duplicate_report_count": sq.duplicate_report_count if sq else 0,
                "avg_response_minutes": _mean_or_none(s_resps, digits=1),
                "total_damage_baht": sum(int(ev["damage_baht"]) for ev in s_evs),
                "structure_events": sum(
                    1 for ev in s_evs if ev["incident_type"] == "บ้านเรือน"
                ),
            }
        )

    events_map_payload = [
        {
            "cluster_primary_id": ev["cluster_primary_id"],
            "reported_at_be": _format_be_datetime(ev["reported_at"]),
            "station_id": ev["station_id"],
            "incident_type": ev["incident_type"],
            "cause": ev["cause"],
            "channels_text": " + ".join(ev["channels"]),
            "report_count": ev["report_count"],
            "latitude": ev["latitude"],
            "longitude": ev["longitude"],
            "any_coords_swapped": ev["any_coords_swapped"],
            "response_minutes": ev["response_minutes"],
            "duration_minutes": ev["duration_minutes"],
            "injuries": ev["injuries"],
            "deaths": ev["deaths"],
            "damage_baht": ev["damage_baht"],
        }
        for ev in unique_events
    ]

    # ตารางสำรวจ: มีทั้งแถวดิบและค่าที่ยุบรวมระดับคลัสเตอร์ เพื่อให้สลับโหมด "เฉพาะเหตุการณ์จริง (122)" กับ "รวมใบแจ้งซ้ำ (125)" ได้แม่นยำ
    incidents_table_payload = []
    for r in raw_incidents:
        dt_th = r.reported_at.astimezone(TH_TZ)
        ev = event_by_cid[r.cluster_primary_id]
        incidents_table_payload.append(
            {
                "incident_id": r.incident_id,
                "cluster_primary_id": r.cluster_primary_id,
                "is_duplicate_report": r.is_duplicate_report,
                "cluster_report_count": ev["report_count"],
                "reported_at_iso": dt_th.strftime("%Y-%m-%d %H:%M"),
                "reported_at_be": _format_be_datetime(dt_th),
                "month_num": dt_th.month,
                "station_id": r.station_id,
                "report_channel": r.report_channel,
                "cluster_channels_text": " + ".join(ev["channels"]),
                "incident_type": r.incident_type,
                "cause": r.cause,
                "latitude": r.latitude,
                "longitude": r.longitude,
                "coords_swapped": r.coords_swapped,
                "raw_response_minutes": r.response_minutes,
                "event_response_minutes": ev["response_minutes"],
                "raw_duration_minutes": r.duration_minutes,
                "event_duration_minutes": ev["duration_minutes"],
                "raw_injuries": r.injuries,
                "event_injuries": ev["injuries"],
                "raw_deaths": r.deaths,
                "event_deaths": ev["deaths"],
                "raw_damage_baht": r.damage_baht,
                "event_damage_baht": ev["damage_baht"],
            }
        )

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
        "month_labels": THAI_MONTHS,
        "hour_labels": [f"{h:02d}:00" for h in range(24)],
        "scopes": scopes,
    }

    type_choices = sorted({r.incident_type for r in raw_incidents})
    cause_choices = sorted({r.cause for r in raw_incidents})
    months_choices = [
        {"num": idx + 1, "label": f"{label} {report.year_be}"}
        for idx, label in enumerate(THAI_MONTHS)
    ]

    return {
        "report": report,
        "data_from": data_from,
        "error_message": None,
        "stats": stats,
        "stations_summary": stations_summary,
        "quality_issues": quality_issues,
        "type_choices": type_choices,
        "cause_choices": cause_choices,
        "months_choices": months_choices,
        "charts_payload": charts_payload,
        "events_map_payload": events_map_payload,
        "incidents_table_payload": incidents_table_payload,
    }


def get_fire(request):
    force_refresh = request.GET.get("refresh") == "1"
    try:
        report, data_from = services.get_fire_ubon_data(
            year=2025,
            force_refresh=force_refresh,
        )
        context = _build_fire_context(report=report, data_from=data_from)
    except (RuntimeError, DatabaseError, ValidationError, ValueError) as exc:
        clean_err = services.sanitize_error(str(exc)).strip()
        context = {
            "report": None,
            "data_from": "error",
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลอัคคีภัยและสถานีดับเพลิงได้ในขณะนี้",
            "stats": None,
            "stations_summary": [],
            "quality_issues": [],
            "type_choices": [],
            "cause_choices": [],
            "months_choices": [],
            "charts_payload": {},
            "events_map_payload": [],
            "incidents_table_payload": [],
        }

    return render(request, "fire/fire.html", context)
