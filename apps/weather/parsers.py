"""แปลงและตรวจคุณภาพข้อมูลจาก sim-weather (ไม่มีการเรียก HTTP ในไฟล์นี้)"""

import calendar
from datetime import date, timedelta
from typing import Any

from core.schemas import (
    WEATHER_MEASURE_FIELDS,
    WeatherDailyRecord,
    WeatherDataQuality,
    WeatherIssue,
    WeatherStationQuality,
    WeatherStationRecord,
)

MAX_DAYS_PER_REQUEST = 31

# ช่วงค่าที่เป็นไปได้ทางกายภาพ (ค่าที่อยู่นอกช่วงจะถูกเก็บเป็น None พร้อมบันทึก issue)
PLAUSIBLE_RANGES: dict[str, tuple[float, float]] = {
    "temp_max_c": (-10.0, 50.0),
    "temp_min_c": (-10.0, 50.0),
    "rainfall_mm": (0.0, 1000.0),
    "pm25_ugm3": (0.0, 1000.0),
}


def month_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """ตัดช่วงวันที่เป็นก้อนตามเดือนปฏิทิน (ก้อนละไม่เกิน 31 วัน) รวมปลายทั้งสองข้าง"""
    if start > end:
        return []
    chunks: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        month_end = date(cursor.year, cursor.month, calendar.monthrange(cursor.year, cursor.month)[1])
        chunk_end = min(month_end, end)
        chunks.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return chunks


def active_range(
    station: WeatherStationRecord,
    start: date,
    end: date,
) -> tuple[date, date] | None:
    """ช่วงวันที่สถานีเปิดทำการภายใน [start, end]; None ถ้าไม่ทับซ้อนเลย"""
    a = max(start, station.opened_date)
    b = min(end, station.closed_date) if station.closed_date else end
    if a > b:
        return None
    return a, b


def parse_stations(payload: Any, province: str) -> list[WeatherStationRecord]:
    if not isinstance(payload, list):
        raise ValueError("ข้อมูล /data/stations ไม่ใช่รายการ (list)")
    records: list[WeatherStationRecord] = []
    seen: set[str] = set()
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("รายการสถานีจาก /data/stations ไม่ใช่ JSON object")
        if item.get("province_name_th") != province:
            continue
        rec = WeatherStationRecord.model_validate(item)
        if rec.station_id in seen:
            continue
        seen.add(rec.station_id)
        records.append(rec)
    records.sort(key=lambda r: r.station_id)
    return records


def parse_daily(
    payload: Any,
    station_id: str,
    start: date,
    end: date,
) -> tuple[list[WeatherDailyRecord], list[WeatherIssue]]:
    if not isinstance(payload, dict):
        raise ValueError(f"ข้อมูล /data/daily ของ {station_id} ไม่ใช่ JSON object")
    resp_station = payload.get("station_id")
    if resp_station is not None and resp_station != station_id:
        raise ValueError(
            f"ข้อมูล /data/daily ส่ง station_id={resp_station} ไม่ตรงกับที่ขอ ({station_id})"
        )
    observations = payload.get("observations")
    if not isinstance(observations, list):
        raise ValueError(f"ข้อมูล /data/daily ของ {station_id} ไม่มีฟิลด์ observations ที่เป็นรายการ")

    records: list[WeatherDailyRecord] = []
    issues: list[WeatherIssue] = []
    seen_dates: set[date] = set()

    for row in observations:
        if not isinstance(row, dict):
            raise ValueError(f"แถวข้อมูลรายวันของ {station_id} ไม่ใช่ JSON object")
        rec = WeatherDailyRecord.model_validate({**row, "station_id": station_id})

        if not (start <= rec.obs_date <= end):
            issues.append(
                WeatherIssue(
                    station_id=station_id,
                    obs_date=rec.obs_date,
                    issue_type="out_of_requested_range",
                    detail=f"วันที่อยู่นอกช่วงที่ขอ {start}..{end} — ตัดออก",
                )
            )
            continue
        if rec.obs_date in seen_dates:
            issues.append(
                WeatherIssue(
                    station_id=station_id,
                    obs_date=rec.obs_date,
                    issue_type="duplicate_day",
                    detail="พบแถวซ้ำของวันเดียวกัน — เก็บแถวแรก",
                )
            )
            continue
        seen_dates.add(rec.obs_date)

        updates: dict[str, None] = {}
        for field in WEATHER_MEASURE_FIELDS:
            value = getattr(rec, field)
            lo, hi = PLAUSIBLE_RANGES[field]
            if value is not None and not (lo <= value <= hi):
                updates[field] = None
                issues.append(
                    WeatherIssue(
                        station_id=station_id,
                        obs_date=rec.obs_date,
                        issue_type="out_of_range",
                        field=field,
                        detail=f"ค่า {value} อยู่นอกช่วง {lo}..{hi} — เก็บเป็น None",
                    )
                )
        tmax = updates.get("temp_max_c", rec.temp_max_c)
        tmin = updates.get("temp_min_c", rec.temp_min_c)
        if tmax is not None and tmin is not None and tmin > tmax:
            updates["temp_max_c"] = None
            updates["temp_min_c"] = None
            issues.append(
                WeatherIssue(
                    station_id=station_id,
                    obs_date=rec.obs_date,
                    issue_type="out_of_range",
                    field="temp_min_c",
                    detail=f"temp_min_c ({tmin}) สูงกว่า temp_max_c ({tmax}) — เก็บทั้งคู่เป็น None",
                )
            )
        if updates:
            rec = rec.model_copy(update=updates)
        records.append(rec)

    records.sort(key=lambda r: r.obs_date)
    return records, issues


def build_quality(
    stations: list[WeatherStationRecord],
    daily: list[WeatherDailyRecord],
    issues: list[WeatherIssue],
    start: date,
    end: date,
) -> WeatherDataQuality:
    """สรุปวันหายและค่าที่วัดไม่ได้ต่อสถานี พร้อมเพิ่ม issue missing_day ทุกวันที่ไม่มีแถว"""
    by_station: dict[str, list[WeatherDailyRecord]] = {}
    for rec in daily:
        by_station.setdefault(rec.station_id, []).append(rec)

    all_issues = list(issues)
    station_quality: list[WeatherStationQuality] = []
    for st in stations:
        rows = by_station.get(st.station_id, [])
        rng = active_range(st, start, end)
        if rng is None:
            expected_dates: set[date] = set()
        else:
            a, b = rng
            expected_dates = {a + timedelta(days=i) for i in range((b - a).days + 1)}
        received_dates = {r.obs_date for r in rows}
        missing = sorted(expected_dates - received_dates)
        for d in missing:
            all_issues.append(
                WeatherIssue(
                    station_id=st.station_id,
                    obs_date=d,
                    issue_type="missing_day",
                    detail="ไม่มีแถวข้อมูลของวันนี้ (ไม่เติมค่า)",
                )
            )
        missing_values = {
            f: sum(1 for r in rows if getattr(r, f) is None) for f in WEATHER_MEASURE_FIELDS
        }
        station_quality.append(
            WeatherStationQuality(
                station_id=st.station_id,
                expected_days=len(expected_dates),
                received_days=len(received_dates & expected_dates),
                missing_days=len(missing),
                missing_values=missing_values,
            )
        )

    all_issues.sort(key=lambda i: (i.station_id, i.obs_date or date.min, i.issue_type))
    return WeatherDataQuality(stations=station_quality, issues=all_issues)
