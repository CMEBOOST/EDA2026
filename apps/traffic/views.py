from collections import defaultdict
from datetime import date
from typing import Any

from django.db import DatabaseError
from django.shortcuts import render
from pydantic import ValidationError

from core.schemas import TrafficReadingRecord, TrafficUbonReportResponse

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
    "missing_hours_month": "ชั่วโมงข้อมูลขาดหายรายเดือน",
    "duplicate_hour": "ข้อมูลซ้ำในชั่วโมงเดียวกัน",
    "out_of_requested_range": "ชั่วโมงอยู่นอกช่วงที่ขอ",
    "out_of_range": "ค่าผิดปกติทางกายภาพ",
}


def _mean_or_none(values: list[float], digits: int = 1) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), digits)


def _build_sensor_scope_series(rows: list[TrafficReadingRecord]) -> dict[str, Any]:
    hour_veh: dict[int, list[float]] = defaultdict(list)
    hour_speeds: dict[int, list[float]] = defaultdict(list)

    date_veh: dict[date, int] = defaultdict(int)
    date_complete_hours: dict[date, int] = defaultdict(int)

    month_veh: dict[int, int] = defaultdict(int)
    month_has_veh: set[int] = set()
    month_speeds: dict[int, list[float]] = defaultdict(list)

    for r in rows:
        dt = r.period_start.astimezone(TH_TZ)
        d = dt.date()
        h = dt.hour
        m = d.month

        veh = r.total_vehicles
        if veh is not None:
            hour_veh[h].append(float(veh))
            date_veh[d] += veh
            date_complete_hours[d] += 1
            month_veh[m] += veh
            month_has_veh.add(m)

        if r.avg_speed_kmh is not None:
            hour_speeds[h].append(r.avg_speed_kmh)
            month_speeds[m].append(r.avg_speed_kmh)

    weekday_full24: dict[int, list[float]] = defaultdict(list)
    weekday_any: dict[int, list[float]] = defaultdict(list)
    for d, total_v in date_veh.items():
        wd = d.weekday()
        weekday_any[wd].append(float(total_v))
        if date_complete_hours[d] == 24:
            weekday_full24[wd].append(float(total_v))

    return {
        "hourly_avg_vehicles": [_mean_or_none(hour_veh[h], digits=1) for h in range(24)],
        "hourly_avg_speed": [_mean_or_none(hour_speeds[h], digits=1) for h in range(24)],
        "weekday_avg_daily_vehicles": [
            _mean_or_none(weekday_full24[wd] or weekday_any[wd], digits=1)
            for wd in range(7)
        ],
        "monthly_total_vehicles": [
            month_veh[m] if m in month_has_veh else None for m in range(1, 13)
        ],
        "monthly_avg_speed": [
            _mean_or_none(month_speeds[m], digits=1) for m in range(1, 13)
        ],
    }


def _build_all_scope_series(
    all_rows: list[TrafficReadingRecord],
    sensor_scopes: list[dict[str, Any]],
) -> dict[str, Any]:
    hour_speeds: dict[int, list[float]] = defaultdict(list)
    month_speeds: dict[int, list[float]] = defaultdict(list)

    for r in all_rows:
        if r.avg_speed_kmh is not None:
            dt = r.period_start.astimezone(TH_TZ)
            hour_speeds[dt.hour].append(r.avg_speed_kmh)
            month_speeds[dt.date().month].append(r.avg_speed_kmh)

    def _sum_across_sensors(field: str, length: int, as_int: bool = False) -> list[Any]:
        out: list[Any] = []
        for idx in range(length):
            vals = [
                sc[field][idx]
                for sc in sensor_scopes
                if sc[field][idx] is not None
            ]
            if not vals:
                out.append(None)
            elif as_int:
                out.append(int(sum(vals)))
            else:
                out.append(round(sum(vals), 1))
        return out

    return {
        # รวมค่าเฉลี่ยรายเซนเซอร์ในแต่ละชั่วโมง/วันในสัปดาห์ เพื่อไม่ให้ชั่วโมงที่เซนเซอร์ฝั่งเดียวขาดหายถูกนับเป็น 0
        "hourly_avg_vehicles": _sum_across_sensors("hourly_avg_vehicles", 24),
        "hourly_avg_speed": [_mean_or_none(hour_speeds[h], digits=1) for h in range(24)],
        "weekday_avg_daily_vehicles": _sum_across_sensors("weekday_avg_daily_vehicles", 7),
        "monthly_total_vehicles": _sum_across_sensors("monthly_total_vehicles", 12, as_int=True),
        "monthly_avg_speed": [
            _mean_or_none(month_speeds[m], digits=1) for m in range(1, 13)
        ],
    }


def _build_traffic_context(
    report: TrafficUbonReportResponse,
    data_from: str,
) -> dict[str, Any]:
    sensor_by_id = {s.sensor_id: s for s in report.sensors}
    quality_by_id = {q.sensor_id: q for q in report.data_quality.sensors}
    rows_by_sensor: dict[str, list[TrafficReadingRecord]] = defaultdict(list)

    total_cars = 0
    total_motos = 0
    total_heavy = 0
    has_car_any = False
    has_moto_any = False
    has_heavy_any = False

    complete_veh_sum = 0
    complete_cars_sum = 0
    has_complete_veh = False

    all_speeds: list[float] = []
    min_speed_kmh: float | None = None

    daily_buckets: dict[tuple[date, str], dict[str, Any]] = {}

    for r in report.readings:
        rows_by_sensor[r.sensor_id].append(r)
        dt = r.period_start.astimezone(TH_TZ)
        d = dt.date()
        h = dt.hour

        if r.car_count is not None:
            total_cars += r.car_count
            has_car_any = True
        if r.motorcycle_count is not None:
            total_motos += r.motorcycle_count
            has_moto_any = True
        if r.heavy_vehicle_count is not None:
            total_heavy += r.heavy_vehicle_count
            has_heavy_any = True

        veh = r.total_vehicles
        if veh is not None and r.car_count is not None:
            has_complete_veh = True
            complete_veh_sum += veh
            complete_cars_sum += r.car_count

        if r.avg_speed_kmh is not None:
            all_speeds.append(r.avg_speed_kmh)
            if min_speed_kmh is None or r.avg_speed_kmh < min_speed_kmh:
                min_speed_kmh = round(r.avg_speed_kmh, 1)

        b_key = (d, r.sensor_id)
        if b_key not in daily_buckets:
            daily_buckets[b_key] = {
                "received_hours": 0,
                "car": 0,
                "has_car": False,
                "moto": 0,
                "has_moto": False,
                "heavy": 0,
                "has_heavy": False,
                "complete_veh": 0,
                "complete_hours": 0,
                "speeds": [],
                "peak_veh": -1,
                "peak_hour": None,
            }
        b = daily_buckets[b_key]
        b["received_hours"] += 1
        if r.car_count is not None:
            b["car"] += r.car_count
            b["has_car"] = True
        if r.motorcycle_count is not None:
            b["moto"] += r.motorcycle_count
            b["has_moto"] = True
        if r.heavy_vehicle_count is not None:
            b["heavy"] += r.heavy_vehicle_count
            b["has_heavy"] = True
        if veh is not None:
            b["complete_veh"] += veh
            b["complete_hours"] += 1
            if veh > b["peak_veh"]:
                b["peak_veh"] = veh
                b["peak_hour"] = h
        if r.avg_speed_kmh is not None:
            b["speeds"].append(r.avg_speed_kmh)

    daily_summary_payload: list[dict[str, Any]] = []
    for (d, sid), b in daily_buckets.items():
        st = sensor_by_id.get(sid)
        wd = d.weekday()
        ph = b["peak_hour"]
        daily_summary_payload.append(
            {
                "obs_date": d.isoformat(),
                "month": d.month,
                "weekday_idx": wd,
                "weekday_th": THAI_WEEKDAYS[wd],
                "is_weekend": wd >= 5,
                "sensor_id": sid,
                "direction_th": st.direction_th if st else "-",
                "road_name_th": st.road_name_th if st else "-",
                "received_hours": b["received_hours"],
                "has_missing_hours": b["received_hours"] < 24,
                "car_count": b["car"] if b["has_car"] else None,
                "motorcycle_count": b["moto"] if b["has_moto"] else None,
                "heavy_vehicle_count": b["heavy"] if b["has_heavy"] else None,
                "total_vehicles": (
                    b["complete_veh"]
                    if b["complete_hours"] > 0 and b["complete_hours"] == b["received_hours"]
                    else None
                ),
                "avg_speed_kmh": _mean_or_none(b["speeds"], digits=1),
                "peak_hour_label": f"{ph:02d}:00–{(ph + 1) % 24:02d}:00" if ph is not None else "-",
            }
        )
    daily_summary_payload.sort(
        key=lambda x: (x["obs_date"], x["sensor_id"]), reverse=True
    )

    scopes: dict[str, dict[str, Any]] = {}
    sensor_scope_list: list[dict[str, Any]] = []
    sensors_summary: list[dict[str, Any]] = []
    expected_hours_total = 0
    missing_hours_total = 0
    out_of_range_total = 0

    for s in report.sensors:
        s_rows = rows_by_sensor.get(s.sensor_id, [])
        s_scope = _build_sensor_scope_series(s_rows)
        scopes[s.sensor_id] = s_scope
        sensor_scope_list.append(s_scope)

        sq = quality_by_id.get(s.sensor_id)
        exp_h = sq.expected_hours if sq else 0
        rec_h = sq.received_hours if sq else len(s_rows)
        miss_h = sq.missing_hours if sq else 0
        oor_cnt = sq.out_of_range_count if sq else 0

        expected_hours_total += exp_h
        missing_hours_total += miss_h
        out_of_range_total += oor_cnt

        s_car_vals = [x.car_count for x in s_rows if x.car_count is not None]
        s_moto_vals = [x.motorcycle_count for x in s_rows if x.motorcycle_count is not None]
        s_heavy_vals = [
            x.heavy_vehicle_count for x in s_rows if x.heavy_vehicle_count is not None
        ]
        s_complete = [x for x in s_rows if x.total_vehicles is not None]
        s_tot = sum(x.total_vehicles for x in s_complete) if s_complete else None
        s_complete_cars = sum(x.car_count for x in s_complete if x.car_count is not None)

        s_day_totals: dict[date, int] = defaultdict(int)
        s_day_hours: dict[date, int] = defaultdict(int)
        for x in s_complete:
            xd = x.period_start.astimezone(TH_TZ).date()
            s_day_totals[xd] += x.total_vehicles or 0
            s_day_hours[xd] += 1

        full24_days = [float(tot) for d, tot in s_day_totals.items() if s_day_hours[d] == 24]
        any_days = [float(tot) for tot in s_day_totals.values()]
        s_aadt = _mean_or_none(full24_days or any_days, digits=1)

        s_spds = [x.avg_speed_kmh for x in s_rows if x.avg_speed_kmh is not None]

        sensors_summary.append(
            {
                "sensor_id": s.sensor_id,
                "road_name_th": s.road_name_th,
                "road_class": s.road_class,
                "direction_th": s.direction_th,
                "lanes": s.lanes,
                "sensor_type": s.sensor_type,
                "speed_limit_kmh": s.speed_limit_kmh,
                "installed_date": s.installed_date.isoformat(),
                "removed_date": s.removed_date.isoformat() if s.removed_date else None,
                "latitude": s.latitude,
                "longitude": s.longitude,
                "expected_hours": exp_h,
                "received_hours": rec_h,
                "missing_hours": miss_h,
                "total_vehicles": s_tot,
                "aadt": s_aadt,
                "car_count": sum(s_car_vals) if s_car_vals else None,
                "motorcycle_count": sum(s_moto_vals) if s_moto_vals else None,
                "heavy_vehicle_count": sum(s_heavy_vals) if s_heavy_vals else None,
                "car_share_pct": (
                    round(s_complete_cars / s_tot * 100.0, 1)
                    if (s_tot and s_tot > 0)
                    else None
                ),
                "avg_speed_kmh": _mean_or_none(s_spds, digits=1),
                "min_speed_kmh": round(min(s_spds), 1) if s_spds else None,
            }
        )

    scopes["ALL"] = _build_all_scope_series(report.readings, sensor_scope_list)

    total_vehicles = complete_veh_sum if has_complete_veh else None
    car_share_pct = (
        round(complete_cars_sum / total_vehicles * 100.0, 1)
        if (total_vehicles and total_vehicles > 0)
        else None
    )
    sensor_aadts = [s["aadt"] for s in sensors_summary if s["aadt"] is not None]
    corridor_aadt = round(sum(sensor_aadts), 1) if sensor_aadts else None

    all_hourly = scopes["ALL"]["hourly_avg_vehicles"]
    best_h: int | None = None
    best_h_val: float | None = None
    for h_idx, h_val in enumerate(all_hourly):
        if h_val is not None and (best_h_val is None or h_val > best_h_val):
            best_h_val = h_val
            best_h = h_idx

    peak_hour_label = (
        f"{best_h:02d}:00–{(best_h + 1) % 24:02d}:00 น." if best_h is not None else "-"
    )

    reading_count = len(report.readings)
    completeness_pct = (
        round(reading_count / expected_hours_total * 100.0, 1)
        if expected_hours_total > 0
        else 0.0
    )

    stats = {
        "sensor_count": len(report.sensors),
        "reading_count": reading_count,
        "expected_hours_total": expected_hours_total,
        "missing_hours_total": missing_hours_total,
        "out_of_range_total": out_of_range_total,
        "completeness_pct": completeness_pct,
        "total_vehicles": total_vehicles,
        "corridor_aadt": corridor_aadt,
        "total_cars": total_cars if has_car_any else None,
        "total_motorcycles": total_motos if has_moto_any else None,
        "total_heavy": total_heavy if has_heavy_any else None,
        "car_share_pct": car_share_pct,
        "peak_hour_label": peak_hour_label,
        "peak_hour_avg_vehicles": best_h_val,
        "avg_speed_kmh": _mean_or_none(all_speeds, digits=1),
        "min_speed_kmh": min_speed_kmh,
    }

    quality_issues = []
    for iss in report.data_quality.issues:
        st = sensor_by_id.get(iss.sensor_id)
        quality_issues.append(
            {
                "sensor_id": iss.sensor_id,
                "direction_th": st.direction_th if st else "-",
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
        "vehicle_mix": {
            "labels": [f"{s['sensor_id']} ({s['direction_th']})" for s in sensors_summary],
            "cars": [s["car_count"] for s in sensors_summary],
            "motorcycles": [s["motorcycle_count"] for s in sensors_summary],
            "heavy": [s["heavy_vehicle_count"] for s in sensors_summary],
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
        "sensors_summary": sensors_summary,
        "quality_issues": quality_issues,
        "months_choices": months_choices,
        "charts_payload": charts_payload,
        "daily_summary_payload": daily_summary_payload,
    }


def get_traffic(request):
    force_refresh = request.GET.get("refresh") == "1"
    try:
        report, data_from = services.get_traffic_ubon_data(
            year=2025,
            force_refresh=force_refresh,
        )
        context = _build_traffic_context(report=report, data_from=data_from)
    except (RuntimeError, DatabaseError, ValidationError, ValueError) as exc:
        clean_err = services._sanitize_error(str(exc)).strip()
        context = {
            "report": None,
            "data_from": "error",
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลปริมาณจราจรได้ในขณะนี้",
            "stats": None,
            "sensors_summary": [],
            "quality_issues": [],
            "months_choices": [],
            "charts_payload": {},
            "daily_summary_payload": [],
        }

    return render(request, "traffic/traffic.html", context)
