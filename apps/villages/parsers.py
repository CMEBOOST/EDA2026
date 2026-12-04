import io
import xml.etree.ElementTree as ET
import zlib
from typing import Any
from zipfile import BadZipFile

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException

from core.schemas import (
    VillageDataQuality,
    VillageIssue,
    VillageRecord,
    VillagesReportResponse,
)

PRIMARY_SHEET = "2568"
FALLBACK_SHEET = "2567"
HEADER_ROW_NUMBER = 4

COL_CODE = "รหัสหมู่บ้าน"
COL_NAME = "ชื่อหมู่บ้าน"
COL_MOO = "หมู่ที่"
COL_SUBDISTRICT = "ตำบล"
COL_DISTRICT = "อำเภอ"
COL_LAT = "ละติจูด"
COL_LON = "ลองจิจูด"
COL_HOUSEHOLDS = "จำนวนครัวเรือน"
COL_POPULATION = "จำนวนประชากร"
COL_AVG_INCOME = "รายได้เฉลี่ยต่อคนต่อปี (บาท)"
COL_LOW_INCOME_HH = "ครัวเรือนรายได้ต่ำกว่าเกณฑ์"
COL_REPORTED_DATE = "วันที่รายงาน"

REQUIRED_COLUMNS = (
    COL_CODE,
    COL_NAME,
    COL_MOO,
    COL_SUBDISTRICT,
    COL_DISTRICT,
    COL_LAT,
    COL_LON,
    COL_HOUSEHOLDS,
    COL_POPULATION,
    COL_AVG_INCOME,
    COL_LOW_INCOME_HH,
    COL_REPORTED_DATE,
)


def _clean_cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped != "" else None
    return value


def _normalize_village_code(value: Any) -> str:
    if isinstance(value, bool):
        raise ValueError("รหัสหมู่บ้านไม่ถูกต้อง")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return str(value)
    text = str(value).strip()
    if text.endswith(".0") and text[:-2].isdigit():
        return text[:-2]
    return text


def _require_text(row: dict[str, Any], col: str, code: str, data_year: int) -> str:
    val = row.get(col)
    if val is None or isinstance(val, bool):
        raise ValueError(f"ข้อมูลหมู่บ้านรหัส {code} ปี {data_year} ขาดค่าในคอลัมน์ '{col}'")
    text = str(val).strip()
    if not text:
        raise ValueError(f"ข้อมูลหมู่บ้านรหัส {code} ปี {data_year} มีค่าว่างในคอลัมน์ '{col}'")
    return text


def _require_float(row: dict[str, Any], col: str, code: str, data_year: int) -> float:
    val = row.get(col)
    if val is None or isinstance(val, bool):
        raise ValueError(f"ข้อมูลหมู่บ้านรหัส {code} ปี {data_year} ขาดตัวเลขในคอลัมน์ '{col}'")
    try:
        return float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"ข้อมูลหมู่บ้านรหัส {code} ปี {data_year} แปลงเป็นตัวเลขไม่ได้ในคอลัมน์ '{col}'"
        ) from exc


def _require_int(row: dict[str, Any], col: str, code: str, data_year: int) -> int:
    num = _require_float(row, col, code, data_year)
    if not num.is_integer():
        raise ValueError(
            f"ข้อมูลหมู่บ้านรหัส {code} ปี {data_year} ต้องเป็นจำนวนเต็มในคอลัมน์ '{col}'"
        )
    return int(num)


def _read_sheet_by_code(ws) -> dict[str, dict[str, Any]]:
    header_rows = list(
        ws.iter_rows(
            min_row=HEADER_ROW_NUMBER,
            max_row=HEADER_ROW_NUMBER,
            values_only=True,
        )
    )
    if not header_rows:
        raise ValueError(f"ไม่พบแถวหัวตารางที่แถว {HEADER_ROW_NUMBER} ใน sheet '{ws.title}'")

    raw_headers = [_clean_cell(col) for col in header_rows[0]]
    col_index: dict[str, int] = {
        str(name): idx for idx, name in enumerate(raw_headers) if name is not None
    }

    missing_cols = [col for col in REQUIRED_COLUMNS if col not in col_index]
    if missing_cols:
        raise ValueError(
            f"หัวตารางใน sheet '{ws.title}' ขาดคอลัมน์ที่จำเป็น: {', '.join(missing_cols)}"
        )

    rows_by_code: dict[str, dict[str, Any]] = {}
    for raw_row in ws.iter_rows(min_row=HEADER_ROW_NUMBER + 1, values_only=True):
        cleaned = [_clean_cell(cell) for cell in raw_row]
        if not any(cell is not None for cell in cleaned):
            continue

        def get_val(col_name: str) -> Any:
            idx = col_index[col_name]
            return cleaned[idx] if idx < len(cleaned) else None

        code_val = get_val(COL_CODE)
        if code_val is None:
            continue

        code = _normalize_village_code(code_val)
        if code in rows_by_code:
            raise ValueError(
                f"พบรหัสหมู่บ้านซ้ำ '{code}' ใน sheet '{ws.title}'"
            )
        rows_by_code[code] = {col: get_val(col) for col in REQUIRED_COLUMNS}
        rows_by_code[code][COL_CODE] = code

    return rows_by_code


def _has_complete_income_metrics(row: dict[str, Any] | None) -> bool:
    if row is None:
        return False
    return (
        row.get(COL_AVG_INCOME) is not None
        and row.get(COL_LOW_INCOME_HH) is not None
    )


def _to_village_record(row: dict[str, Any], data_year: int) -> VillageRecord:
    code = _normalize_village_code(row[COL_CODE])
    return VillageRecord(
        village_code=code,
        name=_require_text(row, COL_NAME, code, data_year),
        moo=_require_int(row, COL_MOO, code, data_year),
        subdistrict=_require_text(row, COL_SUBDISTRICT, code, data_year),
        district=_require_text(row, COL_DISTRICT, code, data_year),
        latitude=_require_float(row, COL_LAT, code, data_year),
        longitude=_require_float(row, COL_LON, code, data_year),
        households=_require_int(row, COL_HOUSEHOLDS, code, data_year),
        population=_require_int(row, COL_POPULATION, code, data_year),
        avg_income_per_person=_require_float(row, COL_AVG_INCOME, code, data_year),
        low_income_households=_require_int(row, COL_LOW_INCOME_HH, code, data_year),
        reported_date=_require_text(row, COL_REPORTED_DATE, code, data_year),
        data_year=data_year,
    )


def parse_villages_excel(
    content: bytes,
    province: str = "อุบลราชธานี",
) -> VillagesReportResponse:
    if not content:
        raise ValueError("ไฟล์ Excel ว่างเปล่า")

    wb = None
    try:
        wb = openpyxl.load_workbook(
            io.BytesIO(content),
            read_only=True,
            data_only=True,
        )
        for required_sheet in (PRIMARY_SHEET, FALLBACK_SHEET):
            if required_sheet not in wb.sheetnames:
                raise ValueError(
                    f"ไม่พบ sheet ปี '{required_sheet}' ในไฟล์รายงาน จปฐ."
                )

        rows_2568 = _read_sheet_by_code(wb[PRIMARY_SHEET])
        rows_2567 = _read_sheet_by_code(wb[FALLBACK_SHEET])
    except ValueError:
        raise
    except (
        BadZipFile,
        InvalidFileException,
        OSError,
        KeyError,
        ET.ParseError,
        zlib.error,
        EOFError,
    ) as exc:
        raise ValueError("รูปแบบไฟล์ Excel ไม่ถูกต้องหรือไม่สมบูรณ์") from exc
    finally:
        if wb is not None:
            wb.close()

    ordered_codes = list(rows_2568.keys()) + [
        code for code in rows_2567.keys() if code not in rows_2568
    ]

    villages: list[VillageRecord] = []
    fallback_issues: list[VillageIssue] = []
    dropped_issues: list[VillageIssue] = []
    year_2568_count = 0

    for code in ordered_codes:
        r68 = rows_2568.get(code)
        r67 = rows_2567.get(code)
        village_name = str(
            (r68 or {}).get(COL_NAME)
            or (r67 or {}).get(COL_NAME)
            or code
        )

        if _has_complete_income_metrics(r68):
            villages.append(_to_village_record(r68, data_year=2568))
            year_2568_count += 1
        elif _has_complete_income_metrics(r67):
            villages.append(_to_village_record(r67, data_year=2567))
            reason = (
                "ไม่มีแถวข้อมูลใน sheet ปี 2568 จึงใช้ข้อมูลปี 2567 แทน"
                if r68 is None
                else "ข้อมูลรายได้หรือครัวเรือนต่ำกว่าเกณฑ์ปี 2568 ขาดหาย จึงใช้ข้อมูลปี 2567 แทน"
            )
            fallback_issues.append(
                VillageIssue(village_code=code, name=village_name, reason=reason)
            )
        else:
            dropped_issues.append(
                VillageIssue(
                    village_code=code,
                    name=village_name,
                    reason="ข้อมูลรายได้หรือครัวเรือนต่ำกว่าเกณฑ์ขาดหายทั้งปี 2568 และ 2567 จึงตัดออกจากการคำนวณ",
                )
            )

    quality = VillageDataQuality(
        total_raw_villages=len(ordered_codes),
        kept_villages=len(villages),
        year_2568_count=year_2568_count,
        fallback_2567_villages=fallback_issues,
        dropped_villages=dropped_issues,
    )

    return VillagesReportResponse(
        province=province,
        villages=villages,
        data_quality=quality,
    )
