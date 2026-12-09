"""แปลงและตรวจสอบข้อมูลสถานีดับเพลิงและเหตุเพลิงไหม้ Legacy XML (พ.ศ., สลับพิกัด, ยุบรวมเหตุแจ้งซ้ำหลายช่องทาง)"""

import math
import re
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import ValidationError

from core.schemas import (
    FireDataQuality,
    FireIncidentRecord,
    FireIssue,
    FireStationQuality,
    FireStationRecord,
)

TH_TZ = timezone(timedelta(hours=7))
MAX_XML_BYTES = 5 * 1024 * 1024  # 5 MB safety cap
DUPLICATE_RADIUS_KM = 0.30  # 300 เมตร
DUPLICATE_WINDOW_MINUTES = 30.0  # 30 นาที

FORBIDDEN_XML_DECL_PATTERN = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
BE_DATETIME_PATTERN = re.compile(r"\A(\d{2})/(\d{2})/(\d{4})\s+(\d{2}):(\d{2})\Z")
BE_MONTH_PATTERN = re.compile(r"\A(\d{4})-(\d{2})\Z")


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """ใช้ภายใน parsers.py เฉพาะเพื่อยุบรวมใบแจ้งเหตุเพลิงไหม้เดียวกันที่ถูกแจ้งซ้ำหลายช่องทางเท่านั้น"""
    radius_earth_km = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * radius_earth_km * math.asin(min(1.0, math.sqrt(a)))


def _safe_parse_xml(raw_bytes: bytes, source_label: str) -> ET.Element:
    if not isinstance(raw_bytes, (bytes, bytearray)) or len(raw_bytes) == 0:
        raise ValueError(f"ข้อมูล XML จาก {source_label} ว่างเปล่าหรือไม่ใช่ไบต์")
    if len(raw_bytes) > MAX_XML_BYTES:
        raise ValueError(f"ขนาดข้อมูล XML จาก {source_label} เกินเพดานความปลอดภัย ({MAX_XML_BYTES} bytes)")

    try:
        xml_text = bytes(raw_bytes).decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        raise ValueError(f"ถอดรหัส UTF-8 ของ XML จาก {source_label} ไม่สำเร็จ") from None

    if FORBIDDEN_XML_DECL_PATTERN.search(xml_text):
        raise ValueError(f"ปฏิเสธข้อมูล XML จาก {source_label} ที่มี DOCTYPE หรือ ENTITY เพื่อความปลอดภัย")

    try:
        return ET.fromstring(xml_text)
    except ET.ParseError:
        raise ValueError(f"โครงสร้าง XML จาก {source_label} ไม่ถูกต้องหรือไม่สมบูรณ์") from None


def parse_be_datetime_th(raw: Any, field_name: str) -> datetime:
    """แปลงข้อความวันเวลา พ.ศ. รูปแบบ 'วว/ดด/ปปปป ชช:นน' เป็น datetime เขตเวลาไทย (+07:00)"""
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"ฟิลด์ '{field_name}' ว่างเปล่าหรือไม่ใช่ข้อความ")
    cleaned = raw.strip()
    m = BE_DATETIME_PATTERN.match(cleaned)
    if not m:
        raise ValueError(f"ฟิลด์ '{field_name}' ไม่ตรงรูปแบบ 'วว/ดด/ปปปป ชช:นน' (พ.ศ.)")
    dd, mm, year_be, hh, mi = (int(m.group(i)) for i in range(1, 6))
    if not (2400 <= year_be <= 2600):
        raise ValueError(f"ปีใน '{field_name}' ไม่อยู่ในช่วงปี พ.ศ. ที่สมเหตุสมผล (2400–2600)")
    year_ce = year_be - 543
    try:
        return datetime(year_ce, mm, dd, hh, mi, tzinfo=TH_TZ)
    except ValueError:
        raise ValueError(f"วันเวลาใน '{field_name}' ไม่มีอยู่จริงตามปฏิทิน") from None


def normalize_thai_coordinates(raw_lat: float, raw_lon: float) -> tuple[float, float, bool]:
    """ตรวจกรอบพิกัดประเทศไทย (lat 5..21, lon 97..106) และสลับกลับอัตโนมัติเมื่อต้นทางส่งสลับแกน"""
    if isinstance(raw_lat, bool) or isinstance(raw_lon, bool):
        raise ValueError("ค่าพิกัดต้องเป็นตัวเลข ไม่ใช่ boolean")
    lat_f = float(raw_lat)
    lon_f = float(raw_lon)
    if not (math.isfinite(lat_f) and math.isfinite(lon_f)):
        raise ValueError("ค่าพิกัดต้องเป็นตัวเลขจำกัด (finite)")
    if 5.0 <= lat_f <= 21.0 and 97.0 <= lon_f <= 106.0:
        return lat_f, lon_f, False
    if 5.0 <= lon_f <= 21.0 and 97.0 <= lat_f <= 106.0:
        return lon_f, lat_f, True
    raise ValueError("ค่าพิกัดอยู่นอกขอบเขตประเทศไทยทั้งแกนปกติและแกนสลับ")


def _child_text(elem: ET.Element, tag: str) -> str | None:
    ch = elem.find(tag)
    if ch is None or ch.text is None:
        return None
    cleaned = ch.text.strip()
    return cleaned if cleaned else None


def _parse_required_int(raw: str | None, field_name: str) -> int:
    if raw is None:
        raise ValueError(f"แท็ก <{field_name}> ว่างเปล่า")
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"แท็ก <{field_name}> แปลงเป็นจำนวนเต็มไม่ได้") from None


def _parse_required_float(raw: str | None, field_name: str) -> float:
    if raw is None:
        raise ValueError(f"แท็ก <{field_name}> ว่างเปล่า")
    try:
        val = float(raw)
    except ValueError:
        raise ValueError(f"แท็ก <{field_name}> แปลงเป็นตัวเลขทศนิยมไม่ได้") from None
    if not math.isfinite(val):
        raise ValueError(f"แท็ก <{field_name}> ไม่ใช่ตัวเลขจำกัด")
    return val


def parse_stations_xml_bytes(
    raw_bytes: bytes,
    province: str = "อุบลราชธานี",
) -> tuple[list[FireStationRecord], int]:
    """แปลง /ws/stations.xml และกรองเฉพาะจังหวัดเป้าหมาย คืน (stations, nationwide_count)"""
    root = _safe_parse_xml(raw_bytes, source_label="/ws/stations.xml")
    if root.tag != "stations":
        raise ValueError("ราก XML ของสถานีดับเพลิงต้องเป็น <stations>")

    station_elems = root.findall("station")
    if not station_elems:
        raise ValueError("ไม่พบรายการ <station> ใน /ws/stations.xml")

    nationwide_count = 0
    matched: list[FireStationRecord] = []
    seen_ids: set[str] = set()

    for idx, el in enumerate(station_elems, start=1):
        nationwide_count += 1
        prov_th = _child_text(el, "province_name_th") or ""
        if prov_th != province:
            continue

        sid = _child_text(el, "station_id") or ""
        if not sid or sid in seen_ids:
            continue

        raw_lat = _parse_required_float(_child_text(el, "latitude"), "latitude")
        raw_lon = _parse_required_float(_child_text(el, "longitude"), "longitude")
        lat, lon, _ = normalize_thai_coordinates(raw_lat, raw_lon)

        try:
            st_rec = FireStationRecord(
                station_id=sid,
                station_name=_child_text(el, "station_name") or "",
                province_name_th=prov_th,
                latitude=lat,
                longitude=lon,
                fire_engines=_parse_required_int(_child_text(el, "fire_engines"), "fire_engines"),
            )
        except ValidationError as exc:
            raise ValueError(
                f"ข้อมูลสถานีดับเพลิงลำดับที่ {idx} ไม่ผ่านเกณฑ์ Schema ({exc.error_count()} จุด)"
            ) from None

        seen_ids.add(sid)
        matched.append(st_rec)

    matched.sort(key=lambda s: s.station_id)
    return matched, nationwide_count


def parse_incidents_xml_bytes(
    raw_bytes: bytes,
    expected_be_month: str,
    province: str = "อุบลราชธานี",
    valid_station_ids: set[str] | None = None,
) -> tuple[list[FireIncidentRecord], int, list[FireIssue]]:
    """แปลง /ws/incidents.xml?month=2568-MM หนึ่งเดือน พร้อมแก้พิกัดสลับและรักษาค่าว่างเป็น None"""
    if not BE_MONTH_PATTERN.match(expected_be_month):
        raise ValueError("รูปแบบ expected_be_month ต้องเป็น YYYY-MM (พ.ศ.)")

    root = _safe_parse_xml(raw_bytes, source_label=f"/ws/incidents.xml?month={expected_be_month}")
    if root.tag != "incidents":
        raise ValueError(f"ราก XML ของเดือน {expected_be_month} ต้องเป็น <incidents>")

    attr_month = (root.attrib.get("month") or "").strip()
    if attr_month != expected_be_month:
        raise ValueError(
            f"แอตทริบิวต์ month ใน XML ('{attr_month}') ไม่ตรงกับเดือนที่ขอ ('{expected_be_month}')"
        )

    raw_count = root.attrib.get("count")
    if raw_count is None:
        raise ValueError(f"XML เดือน {expected_be_month} ไม่มีแอตทริบิวต์ count")
    try:
        expected_count = int(raw_count)
    except ValueError:
        raise ValueError(f"แอตทริบิวต์ count ของเดือน {expected_be_month} ไม่ใช่ตัวเลข") from None
    if expected_count < 0:
        raise ValueError(f"แอตทริบิวต์ count ของเดือน {expected_be_month} ติดลบไม่ได้")

    inc_elems = root.findall("incident")
    if len(inc_elems) != expected_count:
        raise ValueError(
            f"จำนวน <incident> ของเดือน {expected_be_month} ไม่ครบตาม count ({len(inc_elems)}/{expected_count})"
        )

    records: list[FireIncidentRecord] = []
    issues: list[FireIssue] = []
    orphan_station_count = 0

    for idx, el in enumerate(inc_elems, start=1):
        prov_th = _child_text(el, "province_name_th") or ""
        if prov_th != province:
            continue

        inc_id = _parse_required_int(_child_text(el, "incident_id"), "incident_id")
        station_id = _child_text(el, "station_id") or ""
        if valid_station_ids is not None and station_id not in valid_station_ids:
            orphan_station_count += 1
            continue

        reported_at = parse_be_datetime_th(_child_text(el, "reported_at"), "reported_at")
        row_be_month = f"{reported_at.year + 543}-{reported_at.month:02d}"
        if row_be_month != expected_be_month:
            raise ValueError(
                f"รายงานเหตุ #{inc_id} มีเดือนใน reported_at ({row_be_month}) ไม่ตรงกับไฟล์เดือน {expected_be_month}"
            )

        raw_lat = _parse_required_float(_child_text(el, "latitude"), "latitude")
        raw_lon = _parse_required_float(_child_text(el, "longitude"), "longitude")
        lat, lon, swapped = normalize_thai_coordinates(raw_lat, raw_lon)
        if swapped:
            issues.append(
                FireIssue(
                    record_key=f"incident:{inc_id}",
                    issue_type="swapped_coordinates",
                    detail=(
                        f"รายงานเหตุ #{inc_id} ({reported_at.strftime('%Y-%m-%d %H:%M')}) "
                        f"ส่งค่าละติจูด/ลองจิจูดสลับช่องกัน ({raw_lat:.6f}, {raw_lon:.6f}) "
                        f"— สลับกลับเป็น ({lat:.6f}, {lon:.6f}) อัตโนมัติ"
                    ),
                )
            )

        resp_raw = _child_text(el, "response_minutes")
        resp_min = _parse_required_float(resp_raw, "response_minutes") if resp_raw is not None else None

        try:
            rec = FireIncidentRecord(
                incident_id=inc_id,
                reported_at=reported_at,
                report_channel=_child_text(el, "report_channel") or "",
                latitude=lat,
                longitude=lon,
                coords_swapped=swapped,
                province_name_th=prov_th,
                incident_type=_child_text(el, "incident_type") or "",
                cause=_child_text(el, "cause") or "",
                station_id=station_id,
                response_minutes=resp_min,
                duration_minutes=_parse_required_int(
                    _child_text(el, "duration_minutes"), "duration_minutes"
                ),
                injuries=_parse_required_int(_child_text(el, "injuries"), "injuries"),
                deaths=_parse_required_int(_child_text(el, "deaths"), "deaths"),
                damage_baht=_parse_required_int(_child_text(el, "damage_baht"), "damage_baht"),
                cluster_primary_id=inc_id,
                is_duplicate_report=False,
            )
        except ValidationError as exc:
            raise ValueError(
                f"รายงานเพลิงไหม้ #{inc_id} (ลำดับ {idx}) ไม่ผ่านเกณฑ์ Schema ({exc.error_count()} จุด)"
            ) from None

        records.append(rec)

    if orphan_station_count > 0:
        issues.append(
            FireIssue(
                record_key=f"month:{expected_be_month}:orphan_station",
                issue_type="orphan_station_reference",
                count=orphan_station_count,
                detail=(
                    f"เดือน {expected_be_month} พบรายงานเพลิงไหม้ที่อ้างอิงรหัสสถานีไม่อยู่ในจังหวัดเป้าหมาย {orphan_station_count} รายการ — คัดออก"
                ),
            )
        )

    return records, expected_count, issues


def assign_duplicate_clusters(
    records: list[FireIncidentRecord],
) -> tuple[list[FireIncidentRecord], list[FireIssue]]:
    """จัดคลัสเตอร์เหตุเพลิงไหม้เดียวกันที่ถูกแจ้งซ้ำหลายช่องทาง (<= 300 เมตร และ <= 30 นาที)"""
    dedup_by_id: dict[int, FireIncidentRecord] = {}
    for r in sorted(records, key=lambda x: (x.reported_at, x.incident_id)):
        if r.incident_id not in dedup_by_id:
            dedup_by_id[r.incident_id] = r

    ordered = sorted(dedup_by_id.values(), key=lambda x: (x.reported_at, x.incident_id))
    primaries: list[FireIncidentRecord] = []
    clustered_out: list[FireIncidentRecord] = []
    issues: list[FireIssue] = []

    for rec in ordered:
        matched_primary: FireIncidentRecord | None = None
        matched_dist_m = 0.0
        matched_dt_min = 0.0

        for prim in reversed(primaries):
            dt_min = (rec.reported_at - prim.reported_at).total_seconds() / 60.0
            if dt_min > DUPLICATE_WINDOW_MINUTES:
                break
            if rec.province_name_th != prim.province_name_th:
                continue
            dist_km = _haversine_km(
                prim.latitude,
                prim.longitude,
                rec.latitude,
                rec.longitude,
            )
            if dist_km <= DUPLICATE_RADIUS_KM:
                matched_primary = prim
                matched_dist_m = dist_km * 1000.0
                matched_dt_min = dt_min
                break

        if matched_primary is None:
            updated = rec.model_copy(
                update={
                    "cluster_primary_id": rec.incident_id,
                    "is_duplicate_report": False,
                }
            )
            primaries.append(updated)
            clustered_out.append(updated)
        else:
            updated = rec.model_copy(
                update={
                    "cluster_primary_id": matched_primary.incident_id,
                    "is_duplicate_report": True,
                }
            )
            clustered_out.append(updated)
            issues.append(
                FireIssue(
                    record_key=f"cluster:{matched_primary.incident_id}<-{rec.incident_id}",
                    issue_type="duplicate_incident_report",
                    detail=(
                        f"ใบแจ้งเหตุ #{rec.incident_id} ({rec.report_channel}) เกิดห่างจากเหตุหลัก "
                        f"#{matched_primary.incident_id} ({matched_primary.report_channel}) เพียง "
                        f"{matched_dist_m:.1f} เมตร และห่างเวลา {matched_dt_min:.1f} นาที "
                        f"— ยุบรวมเข้าคลัสเตอร์เดียวกันเพื่อไม่ให้นับความเสียหาย/บาดเจ็บ/เสียชีวิตซ้ำ"
                    ),
                )
            )

    return clustered_out, issues


def summarize_unique_events(records: list[FireIncidentRecord]) -> list[dict[str, Any]]:
    """ยุบรวมแต่ละคลัสเตอร์เป็น 1 เหตุการณ์จริงสำหรับคำนวณ KPI และกราฟ EDA โดยไม่เบิ้ลยอด"""
    clusters: dict[int, list[FireIncidentRecord]] = defaultdict(list)
    for r in sorted(records, key=lambda x: (x.reported_at, x.incident_id)):
        clusters[r.cluster_primary_id].append(r)

    events: list[dict[str, Any]] = []
    for cid, members in clusters.items():
        primary = members[0]
        first_resp = next(
            (m.response_minutes for m in members if m.response_minutes is not None),
            None,
        )
        channels: list[str] = []
        for m in members:
            if m.report_channel not in channels:
                channels.append(m.report_channel)

        events.append(
            {
                "cluster_primary_id": cid,
                "reported_at": primary.reported_at.astimezone(TH_TZ),
                "station_id": primary.station_id,
                "incident_type": primary.incident_type,
                "cause": primary.cause,
                "primary_channel": primary.report_channel,
                "channels": channels,
                "report_count": len(members),
                "member_ids": [m.incident_id for m in members],
                "latitude": primary.latitude,
                "longitude": primary.longitude,
                "any_coords_swapped": any(m.coords_swapped for m in members),
                "response_minutes": first_resp,
                "duration_minutes": max(m.duration_minutes for m in members),
                "injuries": max(m.injuries for m in members),
                "deaths": max(m.deaths for m in members),
                "damage_baht": max(m.damage_baht for m in members),
            }
        )

    events.sort(key=lambda ev: (ev["reported_at"], ev["cluster_primary_id"]))
    return events


def build_quality(
    stations: list[FireStationRecord],
    incidents: list[FireIncidentRecord],
    issues: list[FireIssue],
    fetched_months: int,
    expected_months: int = 12,
    nationwide_station_count: int = 0,
    nationwide_incident_rows: int = 0,
    zero_ubon_months: list[str] | None = None,
) -> FireDataQuality:
    """สร้างรายงานคุณภาพข้อมูลของสถานีดับเพลิงและเหตุเพลิงไหม้ จ.อุบลราชธานี"""
    all_issues: list[FireIssue] = list(issues)
    unique_events = summarize_unique_events(incidents)

    raw_missing_resp = [r for r in incidents if r.response_minutes is None]
    dup_missing_resp_count = sum(1 for r in raw_missing_resp if r.is_duplicate_report)
    prim_missing_events = [ev for ev in unique_events if ev["response_minutes"] is None]

    if raw_missing_resp:
        prim_ids_txt = ", ".join(f"#{ev['cluster_primary_id']}" for ev in prim_missing_events)
        all_issues.append(
            FireIssue(
                record_key="field:response_minutes",
                issue_type="missing_response_minutes",
                count=len(raw_missing_resp),
                detail=(
                    f"พบแท็ก <response_minutes> ว่างเปล่ารวม {len(raw_missing_resp)} รายงาน "
                    f"(เป็นใบแจ้งซ้ำลำดับสอง {dup_missing_resp_count} รายงานซึ่งกู้คืนจากเหตุหลักได้ "
                    f"และเป็นเหตุการณ์หลักที่ไม่มีข้อมูลเวลาตอบสนอง {len(prim_missing_events)} เหตุการณ์: {prim_ids_txt or '-'}) "
                    f"— เก็บเป็น None ไม่แปลงเป็น 0 นาที"
                ),
            )
        )

    if zero_ubon_months:
        months_txt = ", ".join(sorted(zero_ubon_months))
        all_issues.append(
            FireIssue(
                record_key=f"months:{months_txt}",
                issue_type="zero_incident_month",
                count=len(zero_ubon_months),
                detail=(
                    f"เดือน {months_txt} ไม่มีเหตุเพลิงไหม้ใน จ.อุบลราชธานี (0 รายการในช่วงฤดูฝนชุก) "
                    f"— ตรวจสอบ XML ต้นทางครบถ้วนแล้ว ไม่ใช่ข้อมูลขาดหาย"
                ),
            )
        )

    inc_by_station: dict[str, list[FireIncidentRecord]] = defaultdict(list)
    for r in incidents:
        inc_by_station[r.station_id].append(r)

    ev_by_station: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ev in unique_events:
        ev_by_station[ev["station_id"]].append(ev)

    station_qualities: list[FireStationQuality] = []
    for st in sorted(stations, key=lambda s: s.station_id):
        s_recs = inc_by_station[st.station_id]
        s_evs = ev_by_station[st.station_id]
        station_qualities.append(
            FireStationQuality(
                station_id=st.station_id,
                raw_report_count=len(s_recs),
                unique_event_count=len(s_evs),
                duplicate_report_count=sum(1 for r in s_recs if r.is_duplicate_report),
                missing_response_count=sum(1 for r in s_recs if r.response_minutes is None),
                swapped_coords_count=sum(1 for r in s_recs if r.coords_swapped),
            )
        )

    return FireDataQuality(
        expected_months=expected_months,
        fetched_months=fetched_months,
        nationwide_station_count=nationwide_station_count,
        ubon_station_count=len(stations),
        nationwide_incident_rows=nationwide_incident_rows,
        raw_incident_rows=len(incidents),
        unique_event_count=len(unique_events),
        duplicate_report_rows=sum(1 for r in incidents if r.is_duplicate_report),
        swapped_coords_rows=sum(1 for r in incidents if r.coords_swapped),
        raw_missing_response_rows=len(raw_missing_resp),
        primary_missing_response_events=len(prim_missing_events),
        stations=station_qualities,
        issues=all_issues,
    )
