"""แปลงและตรวจสอบข้อมูลทะเบียนพาณิชย์ (TIS-620/cp874 CSV & JSON คีย์ไทย) และปฏิทินวันหยุด (UTF-8 CSV)"""

import csv
import io
import re
from collections import Counter, defaultdict
from datetime import date
from typing import Any, Literal, Mapping

from pydantic import ValidationError

from core.schemas import (
    RegistryDataQuality,
    RegistryEstablishmentRecord,
    RegistryHolidayRecord,
    RegistryIssue,
)

MAX_CSV_BYTES = 10 * 1024 * 1024  # 10 MB safety cap
BE_DATE_PATTERN = re.compile(r"\A(\d{2})/(\d{2})/(\d{4})\Z")
ISO_DATE_PATTERN = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z")
DISTRICT_PATTERN = re.compile(r"(?:^|\s)อ\.([^\s,]+)")
SUBDISTRICT_PATTERN = re.compile(r"(?:^|\s)ต\.([^\s,]+)")

REQUIRED_ESTABLISHMENT_COLUMNS = {
    "ลำดับ",
    "เลขทะเบียนนิติบุคคล",
    "เลขสาขา",
    "ประเภทผู้ประกอบการ",
    "ชื่อผู้ประกอบการ",
    "ชื่อร้าน",
    "รหัสประเภทธุรกิจ",
    "ประเภทธุรกิจ",
    "ที่ตั้ง",
    "จังหวัด",
    "ละติจูด",
    "ลองจิจูด",
    "วันที่จดทะเบียน",
    "สถานะ",
    "วันที่เลิกกิจการ",
}
REQUIRED_HOLIDAY_COLUMNS = {"holiday_date", "holiday_name", "holiday_type"}


def parse_be_date(raw: Any, field_name: str) -> date | None:
    """แปลงวันที่รูปแบบ วว/ดด/ปปปป (พ.ศ. 2400..2600) เป็น datetime.date (ค.ศ.)"""
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError(f"คอลัมน์ '{field_name}' ต้องเป็นข้อความวันที่ พ.ศ.")
    cleaned = raw.strip()
    if not cleaned:
        return None
    m = BE_DATE_PATTERN.match(cleaned)
    if not m:
        raise ValueError(f"คอลัมน์ '{field_name}' ค่า '{cleaned}' ไม่ตรงรูปแบบ วว/ดด/ปปปป (พ.ศ.)")
    day, month, year_be = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (2400 <= year_be <= 2600):
        raise ValueError(
            f"คอลัมน์ '{field_name}' ปี '{year_be}' ไม่อยู่ในช่วงปี พ.ศ. ที่สมเหตุสมผล (2400–2600)"
        )
    year_ce = year_be - 543
    try:
        return date(year_ce, month, day)
    except ValueError:
        raise ValueError(
            f"คอลัมน์ '{field_name}' วันที่ '{cleaned}' ไม่มีอยู่จริงตามปฏิทิน"
        ) from None


def extract_ubon_sublocation(address_th: str) -> tuple[str | None, str | None]:
    """สกัดชื่ออำเภอ (อ.) และตำบล (ต.) จากที่ตั้งภาษาไทย หากไม่มีคืนค่า None"""
    if not isinstance(address_th, str):
        return None, None
    m_dist = DISTRICT_PATTERN.search(address_th)
    m_sub = SUBDISTRICT_PATTERN.search(address_th)
    district = m_dist.group(1).strip() if m_dist else None
    subdistrict = m_sub.group(1).strip() if m_sub else None
    return district or None, subdistrict or None


def _clean_text(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, bool):
        raise ValueError("ค่าข้อความต้องไม่ใช่ boolean")
    return str(val).strip()


def _parse_number(val: Any, field_name: str, as_int: bool = False) -> int | float:
    if isinstance(val, bool) or val is None:
        raise ValueError(f"คอลัมน์ '{field_name}' ขาดค่าตัวเลขที่ถูกต้อง")
    if isinstance(val, (int, float)):
        if as_int:
            if isinstance(val, float) and not val.is_integer():
                raise ValueError(f"คอลัมน์ '{field_name}' ต้องเป็นจำนวนเต็ม")
            return int(val)
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            raise ValueError(f"คอลัมน์ '{field_name}' เป็นค่าว่าง")
        try:
            return int(s) if as_int else float(s)
        except ValueError:
            raise ValueError(f"คอลัมน์ '{field_name}' ค่า '{s}' แปลงเป็นตัวเลขไม่ได้") from None
    raise ValueError(f"คอลัมน์ '{field_name}' ชนิดข้อมูลไม่ถูกต้อง")


def _parse_establishment_row(
    row: Mapping[str, Any],
    row_label: str,
) -> tuple[RegistryEstablishmentRecord, list[RegistryIssue]]:
    missing_cols = REQUIRED_ESTABLISHMENT_COLUMNS - set(row.keys())
    if missing_cols:
        raise ValueError(f"แถว {row_label} ขาดคอลัมน์บังคับ: {sorted(missing_cols)}")

    seq = int(_parse_number(row["ลำดับ"], "ลำดับ", as_int=True))
    reg_no = _clean_text(row["เลขทะเบียนนิติบุคคล"])
    branch_raw = row["เลขสาขา"]
    branch_clean = _clean_text(branch_raw) if branch_raw is not None else ""
    entity_type = _clean_text(row["ประเภทผู้ประกอบการ"])
    owner_raw = _clean_text(row["ชื่อผู้ประกอบการ"]) or None
    store_name = _clean_text(row["ชื่อร้าน"])
    tsic_code = _clean_text(row["รหัสประเภทธุรกิจ"])
    business_type_th = _clean_text(row["ประเภทธุรกิจ"])
    address_th = _clean_text(row["ที่ตั้ง"])
    province = _clean_text(row["จังหวัด"])
    lat = float(_parse_number(row["ละติจูด"], "ละติจูด", as_int=False))
    lon = float(_parse_number(row["ลองจิจูด"], "ลองจิจูด", as_int=False))
    reg_date = parse_be_date(row["วันที่จดทะเบียน"], "วันที่จดทะเบียน")
    if reg_date is None:
        raise ValueError(f"แถวลำดับ {seq} ไม่มีวันที่จดทะเบียน")
    status = _clean_text(row["สถานะ"])
    diss_date = parse_be_date(row["วันที่เลิกกิจการ"], "วันที่เลิกกิจการ")

    issues: list[RegistryIssue] = []
    if status == "เลิกกิจการ" and diss_date is None:
        issues.append(
            RegistryIssue(
                record_key=f"seq:{seq}",
                issue_type="status_date_mismatch",
                detail=f"กิจการ '{store_name}' (ลำดับ {seq}) มีสถานะเลิกกิจการแต่ไม่ระบุวันที่เลิกกิจการ",
            )
        )
    elif status == "ยังดำเนินกิจการ" and diss_date is not None:
        issues.append(
            RegistryIssue(
                record_key=f"seq:{seq}",
                issue_type="status_date_mismatch",
                detail=(
                    f"กิจการ '{store_name}' (ลำดับ {seq}) มีสถานะยังดำเนินกิจการ"
                    f"แต่มีวันที่เลิกกิจการ ({diss_date.isoformat()}) — ตัดวันที่เลิกกิจการที่ขัดแย้งออก"
                ),
            )
        )
        diss_date = None

    if diss_date is not None and diss_date < reg_date:
        issues.append(
            RegistryIssue(
                record_key=f"seq:{seq}",
                issue_type="status_date_mismatch",
                detail=(
                    f"กิจการ '{store_name}' (ลำดับ {seq}) มีวันที่เลิกกิจการ ({diss_date.isoformat()}) "
                    f"ก่อนวันที่จดทะเบียน ({reg_date.isoformat()}) — ตัดวันที่เลิกกิจการที่ขัดแย้งออก"
                ),
            )
        )
        diss_date = None

    district_th, subdistrict_th = extract_ubon_sublocation(address_th)

    try:
        rec = RegistryEstablishmentRecord(
            source_seq=seq,
            registration_no=reg_no,
            branch_no=branch_clean,
            entity_type=entity_type,
            owner_name=owner_raw,
            store_name=store_name,
            tsic_code=tsic_code,
            business_type_th=business_type_th,
            address_th=address_th,
            district_th=district_th,
            subdistrict_th=subdistrict_th,
            province=province,
            latitude=lat,
            longitude=lon,
            registered_date=reg_date,
            status=status,
            dissolved_date=diss_date,
        )
    except ValidationError as exc:
        raise ValueError(
            f"ข้อมูลทะเบียนพาณิชย์ลำดับ {seq} ไม่ผ่านเกณฑ์ Schema ({exc.error_count()} จุด)"
        ) from None

    return rec, issues


def _dedupe_and_sort_establishments(
    records: list[RegistryEstablishmentRecord],
    issues: list[RegistryIssue],
) -> list[RegistryEstablishmentRecord]:
    records_sorted = sorted(records, key=lambda r: r.source_seq)
    deduped: list[RegistryEstablishmentRecord] = []
    seen_seqs: set[int] = set()
    seen_reg_branch: set[tuple[str, str]] = set()

    for rec in records_sorted:
        rb = (rec.registration_no, rec.branch_no)
        if rec.source_seq in seen_seqs or rb in seen_reg_branch:
            issues.append(
                RegistryIssue(
                    record_key=f"seq:{rec.source_seq}",
                    issue_type="invalid_row",
                    detail=(
                        f"พบแถวซ้ำซ้อนของเลขทะเบียน {rec.registration_no} สาขา '{rec.branch_no or 'สำนักงานใหญ่'}' "
                        f"(ลำดับ {rec.source_seq}) — ข้ามแถวซ้ำ"
                    ),
                )
            )
            continue
        seen_seqs.add(rec.source_seq)
        seen_reg_branch.add(rb)
        deduped.append(rec)

    return deduped


def parse_registry_csv_bytes(
    raw_bytes: bytes,
    province: str = "อุบลราชธานี",
) -> tuple[list[RegistryEstablishmentRecord], int, list[RegistryIssue]]:
    """ถอดรหัสไฟล์ commerce_registry.csv (TIS-620 / cp874) และกรองเฉพาะจังหวัดเป้าหมาย"""
    if not isinstance(raw_bytes, (bytes, bytearray)) or len(raw_bytes) == 0:
        raise ValueError("ไฟล์ CSV ทะเบียนพาณิชย์ว่างเปล่าหรือไม่ใช่ข้อมูลไบต์")
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise ValueError(f"ขนาดไฟล์ CSV ทะเบียนพาณิชย์เกินเพดานความปลอดภัย ({MAX_CSV_BYTES} bytes)")

    try:
        text = bytes(raw_bytes).decode("cp874", errors="strict")
    except UnicodeDecodeError:
        raise ValueError("ถอดรหัสไฟล์ทะเบียนพาณิชย์ด้วย TIS-620 (cp874) ไม่สำเร็จ") from None

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("ไม่พบหัวตารางในไฟล์ CSV ทะเบียนพาณิชย์")
    header_set = {h.strip() for h in reader.fieldnames if h}
    missing = REQUIRED_ESTABLISHMENT_COLUMNS - header_set
    if missing:
        raise ValueError(f"หัวตาราง CSV ทะเบียนพาณิชย์ไม่ครบถ้วน ขาดคอลัมน์: {sorted(missing)}")

    nationwide_count = 0
    establishments: list[RegistryEstablishmentRecord] = []
    issues: list[RegistryIssue] = []

    for idx, raw_row in enumerate(reader, start=2):
        if None in raw_row:
            raise ValueError(f"แถว CSV บรรทัดที่ {idx} มีจำนวนคอลัมน์เกินกว่าหัวตาราง")
        normalized_row = {k.strip(): v for k, v in raw_row.items() if k is not None}
        if not any(str(v or "").strip() for v in normalized_row.values()):
            continue
        nationwide_count += 1
        if _clean_text(normalized_row.get("จังหวัด")) != province:
            continue
        rec, row_issues = _parse_establishment_row(normalized_row, row_label=f"CSV#{idx}")
        establishments.append(rec)
        issues.extend(row_issues)

    if nationwide_count == 0:
        raise ValueError("ไฟล์ CSV ทะเบียนพาณิชย์ไม่มีข้อมูลแถวใดเลย")

    deduped = _dedupe_and_sort_establishments(establishments, issues)
    return deduped, nationwide_count, issues


def parse_registry_search_pages(
    pages: list[dict[str, Any]],
    province: str = "อุบลราชธานี",
) -> tuple[list[RegistryEstablishmentRecord], list[RegistryIssue]]:
    """แปลงข้อมูล JSON คีย์ภาษาไทยจาก /api/search ทุกหน้ารวมกัน พร้อมตรวจความครบถ้วน"""
    if not isinstance(pages, list) or not pages:
        raise ValueError("ไม่ได้รับหน้าข้อมูลจาก /api/search")

    first = pages[0]
    if not isinstance(first, dict) or "ผลลัพธ์ทั้งหมด" not in first or "ข้อมูล" not in first:
        raise ValueError("โครงสร้าง JSON จาก /api/search ไม่มีคีย์ 'ผลลัพธ์ทั้งหมด' หรือ 'ข้อมูล'")

    expected_total = first["ผลลัพธ์ทั้งหมด"]
    if isinstance(expected_total, bool) or not isinstance(expected_total, int) or expected_total < 0:
        raise ValueError("ค่า 'ผลลัพธ์ทั้งหมด' จาก /api/search ไม่ถูกต้อง")

    raw_items: list[dict[str, Any]] = []
    for p_idx, page_obj in enumerate(pages, start=1):
        if not isinstance(page_obj, dict) or not isinstance(page_obj.get("ข้อมูล"), list):
            raise ValueError(f"โครงสร้าง JSON หน้า {p_idx} จาก /api/search ไม่ถูกต้อง")
        if page_obj.get("ผลลัพธ์ทั้งหมด") != expected_total:
            raise ValueError("จำนวน 'ผลลัพธ์ทั้งหมด' เปลี่ยนแปลงระหว่างดึงหลายหน้าจาก /api/search")
        for item in page_obj["ข้อมูล"]:
            if not isinstance(item, dict):
                raise ValueError(f"รายการข้อมูลในหน้า {p_idx} ไม่ใช่อ็อบเจกต์ JSON")
            raw_items.append(item)

    if len(raw_items) != expected_total:
        raise ValueError(
            f"ดึงข้อมูลจาก /api/search ได้ไม่ครบ ({len(raw_items)}/{expected_total} รายการ)"
        )

    establishments: list[RegistryEstablishmentRecord] = []
    issues: list[RegistryIssue] = []
    for idx, item in enumerate(raw_items, start=1):
        if _clean_text(item.get("จังหวัด")) != province:
            continue
        rec, row_issues = _parse_establishment_row(item, row_label=f"API#{idx}")
        establishments.append(rec)
        issues.extend(row_issues)

    deduped = _dedupe_and_sort_establishments(establishments, issues)
    return deduped, issues


def parse_holidays_csv_bytes(
    raw_bytes: bytes,
    year: int = 2025,
) -> tuple[list[RegistryHolidayRecord], int, list[RegistryIssue]]:
    """ถอดรหัสไฟล์ holidays.csv (UTF-8) และกรองเฉพาะปี ค.ศ. ที่ต้องการ"""
    if not isinstance(raw_bytes, (bytes, bytearray)) or len(raw_bytes) == 0:
        raise ValueError("ไฟล์ CSV วันหยุดว่างเปล่าหรือไม่ใช่ข้อมูลไบต์")
    if len(raw_bytes) > MAX_CSV_BYTES:
        raise ValueError(f"ขนาดไฟล์ CSV วันหยุดเกินเพดานความปลอดภัย ({MAX_CSV_BYTES} bytes)")

    try:
        text = bytes(raw_bytes).decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        raise ValueError("ถอดรหัสไฟล์ holidays.csv ด้วย UTF-8 ไม่สำเร็จ") from None

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("ไม่พบหัวตารางในไฟล์ holidays.csv")
    header_set = {h.strip() for h in reader.fieldnames if h}
    missing = REQUIRED_HOLIDAY_COLUMNS - header_set
    if missing:
        raise ValueError(f"หัวตาราง holidays.csv ขาดคอลัมน์บังคับ: {sorted(missing)}")

    total_all_years = 0
    year_records: list[RegistryHolidayRecord] = []
    issues: list[RegistryIssue] = []
    seen_pairs: set[tuple[date, str]] = set()

    for idx, raw_row in enumerate(reader, start=2):
        if None in raw_row:
            raise ValueError(f"แถว holidays.csv บรรทัดที่ {idx} มีคอลัมน์เกินกว่าหัวตาราง")
        row = {k.strip(): v for k, v in raw_row.items() if k is not None}
        if not any(str(v or "").strip() for v in row.values()):
            continue

        raw_date = _clean_text(row.get("holiday_date"))
        if not ISO_DATE_PATTERN.match(raw_date):
            raise ValueError(f"วันที่ใน holidays.csv บรรทัดที่ {idx} ('{raw_date}') ไม่ตรงรูปแบบ YYYY-MM-DD")
        try:
            parsed_date = date.fromisoformat(raw_date)
        except ValueError:
            raise ValueError(f"วันที่ใน holidays.csv บรรทัดที่ {idx} ('{raw_date}') ไม่มีอยู่จริง") from None

        try:
            rec = RegistryHolidayRecord(
                holiday_date=parsed_date,
                holiday_name=_clean_text(row.get("holiday_name")),
                holiday_type=_clean_text(row.get("holiday_type")),
            )
        except ValidationError as exc:
            raise ValueError(
                f"ข้อมูลวันหยุดบรรทัดที่ {idx} ไม่ผ่านเกณฑ์ Schema ({exc.error_count()} จุด)"
            ) from None

        total_all_years += 1
        if rec.holiday_date.year != year:
            continue

        pair = (rec.holiday_date, rec.holiday_name)
        if pair in seen_pairs:
            issues.append(
                RegistryIssue(
                    record_key=rec.holiday_date.isoformat(),
                    issue_type="invalid_row",
                    detail=f"พบแถววันหยุดซ้ำชื่อเดียวกันในวันที่ {rec.holiday_date.isoformat()} ({rec.holiday_name}) — ข้ามแถวซ้ำ",
                )
            )
            continue
        seen_pairs.add(pair)
        year_records.append(rec)

    if total_all_years == 0:
        raise ValueError("ไฟล์ holidays.csv ไม่มีข้อมูลแถวใดเลย")

    year_records.sort(key=lambda r: (r.holiday_date, r.holiday_name))
    return year_records, total_all_years, issues


def build_quality(
    establishments: list[RegistryEstablishmentRecord],
    holidays: list[RegistryHolidayRecord],
    issues: list[RegistryIssue],
    establishment_source: Literal["csv_cp874", "search_api_json", "database"],
    nationwide_csv_rows: int = 0,
    holiday_total_rows_all_years: int = 0,
) -> RegistryDataQuality:
    """สรุปสถิติและปัญหาคุณภาพข้อมูลของทะเบียนพาณิชย์ จ.อุบลฯ และปฏิทินวันหยุดปีเป้าหมาย"""
    all_issues: list[RegistryIssue] = list(issues)

    active_rows = sum(1 for e in establishments if e.is_active)
    closed_list = [e for e in establishments if not e.is_active]

    for closed in closed_list:
        diss_txt = closed.dissolved_date.isoformat() if closed.dissolved_date else "ไม่ระบุวันที่"
        all_issues.append(
            RegistryIssue(
                record_key=f"seq:{closed.source_seq}",
                issue_type="closed_establishment",
                detail=(
                    f"ร้าน '{closed.store_name}' (TSIC {closed.tsic_code}, ลำดับ {closed.source_seq}) "
                    f"มีสถานะเลิกกิจการเมื่อ {diss_txt} — ต้องคัดออกจากการนับคู่แข่งที่ยังเปิดอยู่"
                ),
            )
        )

    by_store_name: dict[str, list[RegistryEstablishmentRecord]] = defaultdict(list)
    for e in establishments:
        by_store_name[e.store_name].append(e)
    for name, group in sorted(by_store_name.items()):
        if len(group) > 1:
            seqs = ", ".join(str(g.source_seq) for g in group)
            all_issues.append(
                RegistryIssue(
                    record_key=name,
                    issue_type="duplicate_store_name",
                    count=len(group),
                    detail=(
                        f"ชื่อร้าน '{name}' ซ้ำกัน {len(group)} แห่งคนละเลขทะเบียน (ลำดับ {seqs}) "
                        f"— ห้ามใช้ชื่อร้านเป็นคีย์เชื่อมข้อมูล ต้องใช้ (เลขทะเบียน, เลขสาขา)"
                    ),
                )
            )

    by_hol_date: dict[date, list[RegistryHolidayRecord]] = defaultdict(list)
    for h in holidays:
        by_hol_date[h.holiday_date].append(h)
    for h_date, h_group in sorted(by_hol_date.items()):
        if len(h_group) > 1:
            names = " + ".join(f"{x.holiday_name} ({x.holiday_type})" for x in h_group)
            all_issues.append(
                RegistryIssue(
                    record_key=h_date.isoformat(),
                    issue_type="duplicate_holiday_date",
                    count=len(h_group),
                    detail=(
                        f"วันที่ {h_date.isoformat()} มี {len(h_group)} รายการซ้อนกัน ({names}) "
                        f"— ตอนเชื่อมกับยอดขายรายวันต้องยุบเป็นระดับวันก่อนเพื่อป้องกันยอดขายเบิ้ล"
                    ),
                )
            )

    type_counts = Counter(h.holiday_type for h in holidays)
    shopping_count = type_counts.get("shopping_event", 0)
    observance_count = type_counts.get("observance", 0)
    if shopping_count > 0:
        shop_names = ", ".join(
            f"{h.holiday_date.isoformat()} ({h.holiday_name})"
            for h in holidays
            if h.holiday_type == "shopping_event"
        )
        all_issues.append(
            RegistryIssue(
                record_key="holiday_type:shopping_event",
                issue_type="non_official_holiday",
                count=shopping_count,
                detail=(
                    f"พบวันแคมเปญช้อปปิ้งออนไลน์ ({shop_names}) ปะปนในไฟล์ holidays.csv "
                    f"— แยกออกจากวันหยุดราชการ (is_official_holiday=False)"
                ),
            )
        )
    if observance_count > 0:
        obs_names = ", ".join(
            f"{h.holiday_date.isoformat()} ({h.holiday_name})"
            for h in holidays
            if h.holiday_type == "observance"
        )
        all_issues.append(
            RegistryIssue(
                record_key="holiday_type:observance",
                issue_type="non_official_holiday",
                count=observance_count,
                detail=(
                    f"พบวันสำคัญทั่วไปที่ไม่ใช่วันหยุดราชการหลัก ({obs_names}) "
                    f"— แยกประเภท observance ออกจากวันหยุดราชการ"
                ),
            )
        )

    official_dates = {h.holiday_date for h in holidays if h.is_official_holiday}

    return RegistryDataQuality(
        establishment_source=establishment_source,
        nationwide_csv_rows=nationwide_csv_rows,
        ubon_total_rows=len(establishments),
        ubon_active_rows=active_rows,
        ubon_closed_rows=len(closed_list),
        holiday_total_rows_all_years=holiday_total_rows_all_years,
        holiday_year_rows=len(holidays),
        holiday_unique_dates=len(by_hol_date),
        official_holiday_dates=len(official_dates),
        shopping_event_rows=shopping_count,
        observance_rows=observance_count,
        issues=all_issues,
    )
