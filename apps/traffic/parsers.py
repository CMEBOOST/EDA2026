"""แปลงและตรวจคุณภาพข้อมูลจาก sim-traffic (GeoJSON sensors & hourly readings)"""

import calendar
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from core.schemas import (
    TRAFFIC_MEASURE_FIELDS,
    TrafficDataQuality,
    TrafficIssue,
    TrafficReadingRecord,
    TrafficSensorQuality,
    TrafficSensorRecord,
)

TH_TZ = timezone(timedelta(hours=7))

PLAUSIBLE_RANGES: dict[str, tuple[float, float]] = {
    "car_count": (0.0, 50_000.0),
    "motorcycle_count": (0.0, 50_000.0),
    "heavy_vehicle_count": (0.0, 50_000.0),
    "avg_speed_kmh": (0.0, 200.0),
}


def month_chunks(start: date, end: date) -> list[tuple[date, date]]:
    """ตัดช่วงวันที่เป็นก้อนตามเดือนปฏิทิน (ก้อนละไม่เกิน 31 วัน) รวมปลายทั้งสองข้าง"""
    if start > end:
        return []
    chunks: list[tuple[date, date]] = []
    cursor = start
    while cursor <= end:
        month_end = date(
            cursor.year,
            cursor.month,
            calendar.monthrange(cursor.year, cursor.month)[1],
        )
        chunk_end = min(month_end, end)
        chunks.append((cursor, chunk_end))
        cursor = chunk_end + timedelta(days=1)
    return chunks


def active_range(
    sensor: TrafficSensorRecord,
    start: date,
    end: date,
) -> tuple[date, date] | None:
    """ช่วงวันที่เซนเซอร์ติดตั้งใช้งานอยู่ภายใน [start, end]"""
    a = max(start, sensor.installed_date)
    b = min(end, sensor.removed_date) if sensor.removed_date else end
    if a > b:
        return None
    return a, b


def _parse_thai_datetime(raw: Any, sensor_id: str) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"ค่า period_end ของ {sensor_id} ไม่ใช่ข้อความวันที่เวลา")
    text = raw.strip()
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"รูปแบบ period_end '{text}' ของ {sensor_id} ไม่ถูกต้อง") from None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=TH_TZ)
    return dt.astimezone(TH_TZ)


def parse_sensors_geojson(payload: Any, province: str) -> list[TrafficSensorRecord]:
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        raise ValueError("ข้อมูล /api/sensors ไม่ใช่ GeoJSON FeatureCollection")
    features = payload.get("features")
    if not isinstance(features, list):
        raise ValueError("ข้อมูล /api/sensors ไม่มีฟิลด์ features ที่เป็นรายการ")

    records: list[TrafficSensorRecord] = []
    seen: set[str] = set()
    for feat in features:
        if not isinstance(feat, dict):
            raise ValueError("รายการ Feature ใน /api/sensors ไม่ใช่ JSON object")
        props = feat.get("properties")
        geom = feat.get("geometry")
        if not isinstance(props, dict) or not isinstance(geom, dict):
            raise ValueError("Feature ใน /api/sensors ขาด properties หรือ geometry")
        if props.get("province_name_th") != province:
            continue
        if geom.get("type") != "Point":
            raise ValueError(f"เซนเซอร์ {props.get('sensor_id')} ไม่ได้ใช้ geometry แบบ Point")
        coords = geom.get("coordinates")
        if (
            not isinstance(coords, (list, tuple))
            or len(coords) < 2
            or isinstance(coords[0], bool)
            or isinstance(coords[1], bool)
            or not isinstance(coords[0], (int, float))
            or not isinstance(coords[1], (int, float))
        ):
            raise ValueError(f"พิกัด GeoJSON ของเซนเซอร์ {props.get('sensor_id')} ไม่ถูกต้อง")

        # GeoJSON เรียง [longitude, latitude] ต้องสลับเป็น latitude, longitude
        rec = TrafficSensorRecord.model_validate(
            {
                **props,
                "longitude": float(coords[0]),
                "latitude": float(coords[1]),
            }
        )
        if rec.sensor_id not in seen:
            seen.add(rec.sensor_id)
            records.append(rec)

    records.sort(key=lambda r: r.sensor_id)
    return records


def parse_readings_page(
    payload: Any,
    sensor_id: str,
    start: date,
    end: date,
    seen_starts: set[datetime] | None = None,
) -> tuple[list[TrafficReadingRecord], int, list[TrafficIssue]]:
    if not isinstance(payload, dict):
        raise ValueError(f"ข้อมูล /api/readings ของ {sensor_id} ไม่ใช่ JSON object")
    resp_sensor = payload.get("sensor_id")
    if resp_sensor is not None and resp_sensor != sensor_id:
        raise ValueError(
            f"ข้อมูล /api/readings ส่ง sensor_id={resp_sensor} ไม่ตรงกับที่ขอ ({sensor_id})"
        )
    items = payload.get("items")
    if not isinstance(items, list):
        raise ValueError(f"ข้อมูล /api/readings ของ {sensor_id} ไม่มีฟิลด์ items ที่เป็นรายการ")

    raw_total_pages = payload.get("total_pages", 1)
    if isinstance(raw_total_pages, bool) or not isinstance(raw_total_pages, int) or raw_total_pages < 1:
        raise ValueError(f"ค่า total_pages ของ {sensor_id} ไม่ถูกต้อง")

    seen = seen_starts if seen_starts is not None else set()
    records: list[TrafficReadingRecord] = []
    issues: list[TrafficIssue] = []

    for row in items:
        if not isinstance(row, dict):
            raise ValueError(f"แถวข้อมูลจราจรของ {sensor_id} ไม่ใช่ JSON object")
        period_end = _parse_thai_datetime(row.get("period_end"), sensor_id)
        # period_end คือจุดสิ้นสุดชั่วโมงที่นับ เช่น 2025-02-01 00:00 = ชั่วโมง 23:00-24:00 ของ 2025-01-31
        period_start = period_end - timedelta(hours=1)
        period_label = period_start.strftime("%Y-%m-%d %H:%M")

        if not (start <= period_start.date() <= end):
            issues.append(
                TrafficIssue(
                    sensor_id=sensor_id,
                    period_label=period_label,
                    issue_type="out_of_requested_range",
                    detail=f"ชั่วโมงเริ่มนับ ({period_label}) อยู่นอกช่วงที่ขอ {start}..{end} — ตัดออก",
                )
            )
            continue

        if period_start in seen:
            issues.append(
                TrafficIssue(
                    sensor_id=sensor_id,
                    period_label=period_label,
                    issue_type="duplicate_hour",
                    detail="พบข้อมูลซ้ำในชั่วโมงเดียวกัน — เก็บแถวแรก",
                )
            )
            continue
        seen.add(period_start)

        rec = TrafficReadingRecord.model_validate(
            {
                "sensor_id": sensor_id,
                "period_start": period_start,
                "period_end": period_end,
                "car_count": row.get("car_count"),
                "motorcycle_count": row.get("motorcycle_count"),
                "heavy_vehicle_count": row.get("heavy_vehicle_count"),
                "avg_speed_kmh": row.get("avg_speed_kmh"),
            }
        )

        updates: dict[str, None] = {}
        for field in TRAFFIC_MEASURE_FIELDS:
            val = getattr(rec, field)
            lo, hi = PLAUSIBLE_RANGES[field]
            if val is not None and not (lo <= float(val) <= hi):
                updates[field] = None
                issues.append(
                    TrafficIssue(
                        sensor_id=sensor_id,
                        period_label=period_label,
                        issue_type="out_of_range",
                        field=field,
                        detail=f"ค่า {val} อยู่นอกช่วงที่เป็นไปได้ ({lo}..{hi}) — เก็บเป็น None",
                    )
                )
        if updates:
            rec = rec.model_copy(update=updates)

        records.append(rec)

    records.sort(key=lambda r: r.period_start)
    return records, raw_total_pages, issues


def build_quality(
    sensors: list[TrafficSensorRecord],
    readings: list[TrafficReadingRecord],
    issues: list[TrafficIssue],
    start: date,
    end: date,
) -> TrafficDataQuality:
    starts_by_sensor: dict[str, set[datetime]] = defaultdict(set)
    for r in readings:
        starts_by_sensor[r.sensor_id].add(r.period_start.astimezone(TH_TZ))

    out_of_range_by_sensor: dict[str, int] = defaultdict(int)
    for iss in issues:
        if iss.issue_type == "out_of_range":
            out_of_range_by_sensor[iss.sensor_id] += iss.count

    all_issues = list(issues)
    sensor_qualities: list[TrafficSensorQuality] = []

    for s in sensors:
        rng = active_range(s, start, end)
        seen_starts = starts_by_sensor.get(s.sensor_id, set())
        if rng is None:
            sensor_qualities.append(
                TrafficSensorQuality(
                    sensor_id=s.sensor_id,
                    expected_hours=0,
                    received_hours=0,
                    missing_hours=0,
                    out_of_range_count=out_of_range_by_sensor.get(s.sensor_id, 0),
                )
            )
            continue

        total_expected = 0
        total_received = 0
        for cs, ce in month_chunks(*rng):
            chunk_expected = ((ce - cs).days + 1) * 24
            chunk_received = sum(
                1 for dt in seen_starts if cs <= dt.date() <= ce
            )
            chunk_missing = max(0, chunk_expected - chunk_received)
            total_expected += chunk_expected
            total_received += min(chunk_received, chunk_expected)

            if chunk_missing > 0:
                month_label = f"{cs.year}-{cs.month:02d}"
                all_issues.append(
                    TrafficIssue(
                        sensor_id=s.sensor_id,
                        period_label=month_label,
                        issue_type="missing_hours_month",
                        count=chunk_missing,
                        detail=(
                            f"เดือน {month_label} ขาดข้อมูล {chunk_missing} ชั่วโมง "
                            f"(ได้รับ {chunk_received}/{chunk_expected} ชม. — ไม่เติมค่า 0)"
                        ),
                    )
                )

        sensor_qualities.append(
            TrafficSensorQuality(
                sensor_id=s.sensor_id,
                expected_hours=total_expected,
                received_hours=total_received,
                missing_hours=max(0, total_expected - total_received),
                out_of_range_count=out_of_range_by_sensor.get(s.sensor_id, 0),
            )
        )

    all_issues.sort(key=lambda i: (i.sensor_id, i.period_label or "", i.issue_type))
    return TrafficDataQuality(sensors=sensor_qualities, issues=all_issues)
