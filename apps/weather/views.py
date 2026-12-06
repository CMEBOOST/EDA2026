from collections import defaultdict
import re
from typing import Any

from django.db import DatabaseError
from django.shortcuts import render
from pydantic import ValidationError

from core.schemas import WeatherDailyRecord, WeatherUbonReportResponse
from core.settings import settings

from . import services

PM25_THAI_STD_UGM3 = 37.5
HEAVY_RAIN_MM = 35.0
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
ISSUE_TYPE_LABELS = {
    "missing_day": "ขาดข้อมูลทั้งวัน (ไม่มีแถว)",
    "missing_value": "ค่าที่วัดไม่ได้ (-999)",
    "duplicate_day": "แถวซ้ำในวันเดียวกัน",
    "out_of_requested_range": "วันที่อยู่นอกช่วงที่ขอ",
    "out_of_range": "ค่าผิดปกติทางกายภาพ",
}


def _sanitize_text(text: str) -> str:
    sanitized = text
    api_key = settings.X_API_Key
    if api_key and api_key in sanitized:
        sanitized = sanitized.replace(api_key, "[REDACTED]")
    return re.sub(
        r"(appid=)[^&\s'\"]+",
        r"\1[REDACTED]",
        sanitized,
        flags=re.IGNORECASE,
    )


def _mean_or_none(values: list[float], digits: int = 1) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), digits)


def _build_monthly_series(
    rows: list[WeatherDailyRecord],
    station_divisor: int = 1,
) -> dict[str, list[float | int | None]]:
    tmax_by_m: dict[int, list[float]] = defaultdict(list)
    tmin_by_m: dict[int, list[float]] = defaultdict(list)
    rain_by_m: dict[int, list[float]] = defaultdict(list)
    pm25_by_m: dict[int, list[float]] = defaultdict(list)
    rainy_cnt_by_m: dict[int, int] = defaultdict(int)
    pm25_exceed_by_m: dict[int, int] = defaultdict(int)
    rain_stations_by_m: dict[int, set[str]] = defaultdict(set)

    for r in rows:
        m = r.obs_date.month
        if r.temp_max_c is not None:
            tmax_by_m[m].append(r.temp_max_c)
        if r.temp_min_c is not None:
            tmin_by_m[m].append(r.temp_min_c)
        if r.rainfall_mm is not None:
            rain_by_m[m].append(r.rainfall_mm)
            rain_stations_by_m[m].add(r.station_id)
            if r.rainfall_mm > 0.0:
                rainy_cnt_by_m[m] += 1
        if r.pm25_ugm3 is not None:
            pm25_by_m[m].append(r.pm25_ugm3)
            if r.pm25_ugm3 > PM25_THAI_STD_UGM3:
                pm25_exceed_by_m[m] += 1

    avg_temp_max: list[float | None] = []
    avg_temp_min: list[float | None] = []
    total_rain_mm: list[float | None] = []
    rainy_days: list[float | int | None] = []
    avg_pm25: list[float | None] = []
    pm25_exceed_days: list[int | None] = []

    for m in range(1, 13):
        avg_temp_max.append(_mean_or_none(tmax_by_m[m]))
        avg_temp_min.append(_mean_or_none(tmin_by_m[m]))
        avg_pm25.append(_mean_or_none(pm25_by_m[m]))

        if rain_by_m[m]:
            denom = (
                max(len(rain_stations_by_m[m]), 1)
                if station_divisor > 1
                else 1
            )
            total_rain_mm.append(round(sum(rain_by_m[m]) / denom, 1))
            rainy_val = (
                round(rainy_cnt_by_m[m] / denom, 1)
                if denom > 1
                else rainy_cnt_by_m[m]
            )
            rainy_days.append(rainy_val)
        else:
            total_rain_mm.append(None)
            rainy_days.append(None)

        pm25_exceed_days.append(
            pm25_exceed_by_m[m] if pm25_by_m[m] else None
        )

    return {
        "avg_temp_max": avg_temp_max,
        "avg_temp_min": avg_temp_min,
        "total_rain_mm": total_rain_mm,
        "rainy_days": rainy_days,
        "avg_pm25": avg_pm25,
        "pm25_exceed_days": pm25_exceed_days,
    }


def _build_weather_context(
    report: WeatherUbonReportResponse,
    data_from: str,
) -> dict[str, Any]:
    station_by_id = {s.station_id: s for s in report.stations}
    quality_by_id = {q.station_id: q for q in report.data_quality.stations}
    rows_by_station: dict[str, list[WeatherDailyRecord]] = defaultdict(list)
    for row in report.daily:
        rows_by_station[row.station_id].append(row)

    all_tmax: list[float] = []
    all_tmin: list[float] = []
    all_pm25: list[float] = []
    max_temp_c: float | None = None
    max_temp_station = "-"
    min_temp_c: float | None = None
    max_pm25_ugm3: float | None = None
    max_pm25_station = "-"

    rainy_station_days = 0
    heavy_rain_days = 0
    pm25_exceed_days = 0
    pm25_exceed_dates: set[str] = set()

    daily_payload: list[dict[str, Any]] = []
    for r in report.daily:
        st = station_by_id.get(r.station_id)
        st_name = st.station_name if st else r.station_id
        st_district = st.district_th if st else "-"
        date_iso = r.obs_date.isoformat()

        if r.temp_max_c is not None:
            all_tmax.append(r.temp_max_c)
            if max_temp_c is None or r.temp_max_c > max_temp_c:
                max_temp_c = round(r.temp_max_c, 1)
                max_temp_station = st_district
        if r.temp_min_c is not None:
            all_tmin.append(r.temp_min_c)
            if min_temp_c is None or r.temp_min_c < min_temp_c:
                min_temp_c = round(r.temp_min_c, 1)

        is_rainy = r.rainfall_mm is not None and r.rainfall_mm > 0.0
        if is_rainy:
            rainy_station_days += 1
        if r.rainfall_mm is not None and r.rainfall_mm >= HEAVY_RAIN_MM:
            heavy_rain_days += 1

        is_pm25_exceed = (
            r.pm25_ugm3 is not None and r.pm25_ugm3 > PM25_THAI_STD_UGM3
        )
        if r.pm25_ugm3 is not None:
            all_pm25.append(r.pm25_ugm3)
            if max_pm25_ugm3 is None or r.pm25_ugm3 > max_pm25_ugm3:
                max_pm25_ugm3 = round(r.pm25_ugm3, 1)
                max_pm25_station = st_district
        if is_pm25_exceed:
            pm25_exceed_days += 1
            pm25_exceed_dates.add(date_iso)

        has_missing_value = (
            r.temp_max_c is None
            or r.temp_min_c is None
            or r.rainfall_mm is None
            or r.pm25_ugm3 is None
        )
        daily_payload.append(
            {
                "station_id": r.station_id,
                "station_name": st_name,
                "district_th": st_district,
                "obs_date": date_iso,
                "month": r.obs_date.month,
                "temp_max_c": round(r.temp_max_c, 1) if r.temp_max_c is not None else None,
                "temp_min_c": round(r.temp_min_c, 1) if r.temp_min_c is not None else None,
                "rainfall_mm": round(r.rainfall_mm, 1) if r.rainfall_mm is not None else None,
                "pm25_ugm3": round(r.pm25_ugm3, 1) if r.pm25_ugm3 is not None else None,
                "is_pm25_exceed": is_pm25_exceed,
                "is_rainy": is_rainy,
                "has_missing_value": has_missing_value,
            }
        )

    daily_payload.sort(key=lambda x: (x["obs_date"], x["station_id"]), reverse=True)

    stations_summary: list[dict[str, Any]] = []
    station_annual_rains: list[float] = []
    max_station_rain_mm: float | None = None
    max_rain_station = "-"

    expected_days_total = 0
    missing_days_total = 0
    missing_values_total = 0

    scopes: dict[str, dict[str, Any]] = {
        "ALL": _build_monthly_series(
            report.daily, station_divisor=max(len(report.stations), 1)
        )
    }

    for st in report.stations:
        st_rows = rows_by_station.get(st.station_id, [])
        scopes[st.station_id] = _build_monthly_series(st_rows, station_divisor=1)

        sq = quality_by_id.get(st.station_id)
        exp_days = sq.expected_days if sq else 0
        rec_days = sq.received_days if sq else len(st_rows)
        miss_days = sq.missing_days if sq else 0
        miss_vals_map = sq.missing_values if sq else {}
        miss_vals_sum = sum(miss_vals_map.values())

        expected_days_total += exp_days
        missing_days_total += miss_days
        missing_values_total += miss_vals_sum

        st_tmax = [x.temp_max_c for x in st_rows if x.temp_max_c is not None]
        st_tmin = [x.temp_min_c for x in st_rows if x.temp_min_c is not None]
        st_rain = [x.rainfall_mm for x in st_rows if x.rainfall_mm is not None]
        st_pm25 = [x.pm25_ugm3 for x in st_rows if x.pm25_ugm3 is not None]

        total_rain = round(sum(st_rain), 1) if st_rain else None
        if total_rain is not None:
            station_annual_rains.append(total_rain)
            if max_station_rain_mm is None or total_rain > max_station_rain_mm:
                max_station_rain_mm = total_rain
                max_rain_station = st.district_th

        stations_summary.append(
            {
                "station_id": st.station_id,
                "station_name": st.station_name,
                "district_th": st.district_th,
                "latitude": st.latitude,
                "longitude": st.longitude,
                "elevation_m": st.elevation_m,
                "opened_date": st.opened_date.isoformat(),
                "closed_date": st.closed_date.isoformat() if st.closed_date else None,
                "has_pm25_sensor": st.has_pm25_sensor,
                "expected_days": exp_days,
                "received_days": rec_days,
                "missing_days": miss_days,
                "missing_values_total": miss_vals_sum,
                "missing_pm25_count": miss_vals_map.get("pm25_ugm3", 0),
                "avg_temp_max": _mean_or_none(st_tmax),
                "max_temp_c": round(max(st_tmax), 1) if st_tmax else None,
                "avg_temp_min": _mean_or_none(st_tmin),
                "min_temp_c": round(min(st_tmin), 1) if st_tmin else None,
                "total_rain_mm": total_rain,
                "rainy_days": sum(1 for v in st_rain if v > 0.0),
                "avg_pm25": _mean_or_none(st_pm25),
                "max_pm25": round(max(st_pm25), 1) if st_pm25 else None,
                "pm25_exceed_days": sum(1 for v in st_pm25 if v > PM25_THAI_STD_UGM3),
            }
        )

    quality_issues = []
    for issue in report.data_quality.issues:
        st = station_by_id.get(issue.station_id)
        quality_issues.append(
            {
                "station_id": issue.station_id,
                "station_name": st.station_name if st else issue.station_id,
                "district_th": st.district_th if st else "-",
                "obs_date": issue.obs_date.isoformat() if issue.obs_date else "-",
                "issue_type": issue.issue_type,
                "issue_label": ISSUE_TYPE_LABELS.get(issue.issue_type, issue.issue_type),
                "field": issue.field or "-",
                "detail": issue.detail,
            }
        )

    daily_count = len(report.daily)
    completeness_pct = (
        round(daily_count / expected_days_total * 100.0, 1)
        if expected_days_total > 0
        else 0.0
    )

    stats = {
        "station_count": len(report.stations),
        "daily_count": daily_count,
        "expected_days_total": expected_days_total,
        "missing_days_total": missing_days_total,
        "missing_values_total": missing_values_total,
        "completeness_pct": completeness_pct,
        "avg_temp_max": _mean_or_none(all_tmax),
        "max_temp_c": max_temp_c,
        "max_temp_station": max_temp_station,
        "avg_temp_min": _mean_or_none(all_tmin),
        "min_temp_c": min_temp_c,
        "avg_annual_rain_mm": _mean_or_none(station_annual_rains),
        "max_station_rain_mm": max_station_rain_mm,
        "max_rain_station": max_rain_station,
        "rainy_station_days": rainy_station_days,
        "heavy_rain_days": heavy_rain_days,
        "avg_pm25_ugm3": _mean_or_none(all_pm25),
        "max_pm25_ugm3": max_pm25_ugm3,
        "max_pm25_station": max_pm25_station,
        "pm25_exceed_days": pm25_exceed_days,
        "pm25_exceed_calendar_days": len(pm25_exceed_dates),
        "pm25_threshold": PM25_THAI_STD_UGM3,
        "heavy_rain_threshold": HEAVY_RAIN_MM,
    }

    charts_payload = {
        "labels": THAI_MONTHS,
        "pm25_threshold": PM25_THAI_STD_UGM3,
        "scopes": scopes,
        "station_compare": {
            "labels": [f"{s['district_th']} ({s['station_id']})" for s in stations_summary],
            "station_ids": [s["station_id"] for s in stations_summary],
            "total_rain_mm": [s["total_rain_mm"] for s in stations_summary],
            "rainy_days": [s["rainy_days"] for s in stations_summary],
            "avg_pm25": [s["avg_pm25"] for s in stations_summary],
            "max_pm25": [s["max_pm25"] for s in stations_summary],
            "pm25_exceed_days": [s["pm25_exceed_days"] for s in stations_summary],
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
        "stations_summary": stations_summary,
        "quality_issues": quality_issues,
        "months_choices": months_choices,
        "charts_payload": charts_payload,
        "daily_payload": daily_payload,
    }


def get_weather(request):
    force_refresh = request.GET.get("refresh") == "1"
    try:
        report, data_from = services.get_weather_ubon_data(
            year=2025,
            force_refresh=force_refresh,
        )
        context = _build_weather_context(report=report, data_from=data_from)
    except (RuntimeError, DatabaseError, ValidationError, ValueError) as exc:
        clean_err = _sanitize_text(str(exc)).strip()
        context = {
            "report": None,
            "data_from": "error",
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลสภาพอากาศได้ในขณะนี้",
            "stats": None,
            "stations_summary": [],
            "quality_issues": [],
            "months_choices": [],
            "charts_payload": {},
            "daily_payload": [],
        }

    return render(request, "weather/weather.html", context)
