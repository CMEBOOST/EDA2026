"""แปลงและตรวจคุณภาพข้อมูลเสาสัญญาณและไฟล์รายวัน .jsonl.gz จาก sim-telecom"""

import calendar
import gzip
import io
import json
import zlib
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from core.schemas import (
    TelcoDataQuality,
    TelcoFileEntry,
    TelcoFootfallRecord,
    TelcoIssue,
    TelcoTowerQuality,
    TelcoTowerRecord,
)

TH_TZ = timezone(timedelta(hours=7))
MAX_PLAUSIBLE_ACTIVE_USERS = 200_000
MAX_COMPRESSED_BYTES = 10 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024


def month_chunks(start: date, end: date) -> list[tuple[date, date]]:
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
    tower: TelcoTowerRecord,
    start: date,
    end: date,
) -> tuple[date, date] | None:
    a = max(start, tower.installed_date)
    if a > end:
        return None
    return a, end


def _parse_utc_to_thai(raw: Any, file_name: str) -> datetime:
    if not isinstance(raw, str) or ":" not in raw:
        raise ValueError(f"ค่า hour_start '{raw}' ใน {file_name} ไม่ใช่วันที่และเวลา")
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"รูปแบบ hour_start '{raw}' ใน {file_name} ไม่ถูกต้อง") from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TH_TZ)


def parse_towers(payload: Any, province_code: str = "34") -> list[TelcoTowerRecord]:
    if not isinstance(payload, list):
        raise ValueError("ข้อมูล /v1/towers ไม่ใช่รายการ (list)")

    records: list[TelcoTowerRecord] = []
    seen: set[str] = set()
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("รายการเสาสัญญาณใน /v1/towers ไม่ใช่ JSON object")
        rec = TelcoTowerRecord.model_validate(item)
        if rec.province_code != province_code:
            continue
        if rec.tower_id not in seen:
            seen.add(rec.tower_id)
            records.append(rec)

    records.sort(key=lambda r: r.tower_id)
    return records


def select_files_for_thai_year(
    payload: Any,
    year: int,
) -> tuple[list[TelcoFileEntry], list[str], list[TelcoIssue]]:
    """
    เลือกไฟล์รายวัน UTC ที่ครอบคลุมปีปฏิทินไทย `year` (+07:00)
    ซึ่งต้องเริ่มตั้งแต่วันที่ 31 ธ.ค. ของปีก่อนหน้า (17:00Z = 00:00+07:00 ของ 1 ม.ค.) ถึง 31 ธ.ค. ของปีนั้น
    """
    if not isinstance(payload, list):
        raise ValueError("ข้อมูล /v1/files ไม่ใช่รายการ (list)")

    utc_start = date(year - 1, 12, 31)
    utc_end = date(year, 12, 31)

    by_date: dict[date, TelcoFileEntry] = {}
    for item in payload:
        if not isinstance(item, dict):
            raise ValueError("รายการไฟล์ใน /v1/files ไม่ใช่ JSON object")
        entry = TelcoFileEntry.model_validate(item)
        if utc_start <= entry.date_utc <= utc_end and entry.date_utc not in by_date:
            by_date[entry.date_utc] = entry

    expected_days = (utc_end - utc_start).days + 1
    expected_dates = {utc_start + timedelta(days=i) for i in range(expected_days)}
    missing_dates = sorted(expected_dates - set(by_date.keys()))
    missing_files = [f"footfall_{d:%Y%m%d}.jsonl.gz" for d in missing_dates]

    issues: list[TelcoIssue] = []
    if missing_files:
        sample = ", ".join(missing_files[:3])
        if len(missing_files) > 3:
            sample += ", ..."
        issues.append(
            TelcoIssue(
                tower_id="ALL",
                period_label=str(year),
                issue_type="missing_file",
                count=len(missing_files),
                detail=f"ไม่พบไฟล์รายวันใน /v1/files จำนวน {len(missing_files)} ไฟล์ ({sample})",
            )
        )

    selected = [by_date[d] for d in sorted(by_date.keys())]
    return selected, missing_files, issues


def parse_footfall_gzip_bytes(
    raw_bytes: bytes,
    file_name: str,
    target_tower_ids: set[str],
    year: int,
    max_compressed_bytes: int = MAX_COMPRESSED_BYTES,
    max_uncompressed_bytes: int = MAX_UNCOMPRESSED_BYTES,
) -> tuple[list[TelcoFootfallRecord], list[TelcoIssue]]:
    if len(raw_bytes) > max_compressed_bytes:
        raise ValueError(
            f"ไฟล์ {file_name} มีขนาดบีบอัดเกินเพดานความปลอดภัย ({len(raw_bytes)} bytes)"
        )
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(raw_bytes)) as gz:
            decompressed = gz.read(max_uncompressed_bytes + 1)
        if len(decompressed) > max_uncompressed_bytes:
            raise ValueError(
                f"ไฟล์ {file_name} หลังคลายบีบอัดมีขนาดเกินเพดานความปลอดภัย ({max_uncompressed_bytes} bytes)"
            )
        text = decompressed.decode("utf-8")
    except ValueError:
        raise
    except (gzip.BadGzipFile, EOFError, zlib.error, OSError, UnicodeDecodeError):
        raise ValueError(f"ไฟล์ {file_name} เสียหายหรือไม่ใช่ไฟล์ gzip UTF-8 ที่ถูกต้อง") from None

    records: list[TelcoFootfallRecord] = []
    issues: list[TelcoIssue] = []

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            raise ValueError(
                f"ข้อมูลบรรทัดที่ {line_no} ในไฟล์ {file_name} ไม่ใช่ JSON ที่ถูกต้อง"
            ) from None
        if not isinstance(row, dict):
            raise ValueError(f"ข้อมูลบรรทัดที่ {line_no} ในไฟล์ {file_name} ไม่ใช่ JSON object")

        tid = row.get("tower_id")
        if tid not in target_tower_ids:
            continue

        hs_th = _parse_utc_to_thai(row.get("hour_start"), file_name)
        if hs_th.year != year:
            continue

        rec = TelcoFootfallRecord.model_validate(
            {
                "tower_id": tid,
                "hour_start": hs_th,
                "active_users": row.get("active_users"),
            }
        )
        if rec.active_users is not None and not (0 <= rec.active_users <= MAX_PLAUSIBLE_ACTIVE_USERS):
            bad_val = rec.active_users
            rec = rec.model_copy(update={"active_users": None})
            issues.append(
                TelcoIssue(
                    tower_id=tid,
                    period_label=hs_th.strftime("%Y-%m-%d %H:%M"),
                    issue_type="out_of_range",
                    detail=(
                        f"ค่า active_users={bad_val} อยู่นอกช่วง 0..{MAX_PLAUSIBLE_ACTIVE_USERS} — เก็บเป็น None"
                    ),
                )
            )
        records.append(rec)

    return records, issues


def build_quality(
    towers: list[TelcoTowerRecord],
    readings: list[TelcoFootfallRecord],
    issues: list[TelcoIssue],
    year: int,
    expected_files: int,
    fetched_files: int,
    missing_files: list[str],
) -> TelcoDataQuality:
    year_start, year_end = date(year, 1, 1), date(year, 12, 31)

    rows_by_tower: dict[str, list[TelcoFootfallRecord]] = defaultdict(list)
    for r in readings:
        rows_by_tower[r.tower_id].append(r)

    oor_by_tower: dict[str, int] = defaultdict(int)
    oor_keys: set[tuple[str, str]] = set()
    for iss in issues:
        if iss.issue_type == "out_of_range":
            oor_by_tower[iss.tower_id] += iss.count
            if iss.period_label:
                oor_keys.add((iss.tower_id, iss.period_label))

    all_issues = list(issues)
    tower_qualities: list[TelcoTowerQuality] = []

    for t in towers:
        rng = active_range(t, year_start, year_end)
        t_rows = rows_by_tower.get(t.tower_id, [])
        if rng is None:
            tower_qualities.append(
                TelcoTowerQuality(
                    tower_id=t.tower_id,
                    expected_hours=0,
                    received_hours=0,
                    valid_hours=0,
                    suppressed_hours=0,
                    missing_hours=0,
                    out_of_range_count=oor_by_tower.get(t.tower_id, 0),
                )
            )
            continue

        by_dt = {r.hour_start.astimezone(TH_TZ): r for r in t_rows}
        total_expected = 0
        total_received = 0
        total_valid = 0
        total_suppressed = 0

        for cs, ce in month_chunks(*rng):
            chunk_expected = ((ce - cs).days + 1) * 24
            chunk_rows = [
                r for dt, r in by_dt.items() if cs <= dt.date() <= ce
            ]
            chunk_received = min(len(chunk_rows), chunk_expected)
            chunk_valid = sum(1 for r in chunk_rows if r.active_users is not None)
            # นับเฉพาะ null ที่เกิดจากการปิดบังความเป็นส่วนตัว (ไม่นับรวมแถวที่ถูกตัดเพราะ out_of_range)
            chunk_suppressed = sum(
                1
                for r in chunk_rows
                if r.active_users is None
                and (t.tower_id, r.hour_start.astimezone(TH_TZ).strftime("%Y-%m-%d %H:%M"))
                not in oor_keys
            )
            chunk_missing = max(0, chunk_expected - chunk_received)

            total_expected += chunk_expected
            total_received += chunk_received
            total_valid += chunk_valid
            total_suppressed += chunk_suppressed

            month_label = f"{cs.year}-{cs.month:02d}"
            if chunk_missing > 0:
                all_issues.append(
                    TelcoIssue(
                        tower_id=t.tower_id,
                        period_label=month_label,
                        issue_type="missing_hours_month",
                        count=chunk_missing,
                        detail=(
                            f"เดือน {month_label} ขาดแถวข้อมูล {chunk_missing} ชั่วโมง "
                            f"(ได้รับ {chunk_received}/{chunk_expected} ชม. — ไม่เติมค่า 0)"
                        ),
                    )
                )
            if chunk_suppressed > 0:
                all_issues.append(
                    TelcoIssue(
                        tower_id=t.tower_id,
                        period_label=month_label,
                        issue_type="suppressed_null_month",
                        count=chunk_suppressed,
                        detail=(
                            f"เดือน {month_label} มีค่า active_users เป็น null (ปิดบังความเป็นส่วนตัว) {chunk_suppressed} ชั่วโมง"
                        ),
                    )
                )

        tower_qualities.append(
            TelcoTowerQuality(
                tower_id=t.tower_id,
                expected_hours=total_expected,
                received_hours=total_received,
                valid_hours=total_valid,
                suppressed_hours=total_suppressed,
                missing_hours=max(0, total_expected - total_received),
                out_of_range_count=oor_by_tower.get(t.tower_id, 0),
            )
        )

    all_issues.sort(key=lambda i: (i.tower_id, i.period_label or "", i.issue_type))
    return TelcoDataQuality(
        expected_files=expected_files,
        fetched_files=fetched_files,
        missing_files=missing_files,
        towers=tower_qualities,
        issues=all_issues,
    )
