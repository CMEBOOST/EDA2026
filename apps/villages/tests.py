from django.core.cache import cache
from django.test import SimpleTestCase
from pydantic import ValidationError

# ป้องกันไม่ให้ config.urls -> apps.realestate.views ยิง HTTP จริงตอน Django รัน system check ก่อนเริ่ม TestCase
cache.add("realestate:listings:v2", [], timeout=300)

from core.schemas import (
    VillageDataQuality,
    VillageIssue,
    VillageRecord,
    VillagesReportResponse,
)


class VillageSchemaTests(SimpleTestCase):
    def test_valid_village_record_and_response(self):
        rec = VillageRecord(
            village_code="34010401",
            name="บ้านหนองหิน",
            moo=1,
            subdistrict="หัวเรือ",
            district="เมืองอุบลราชธานี",
            latitude=15.371661,
            longitude=104.83176,
            households=254,
            population=864,
            avg_income_per_person=71000.0,
            low_income_households=13,
            reported_date="05/03/2568",
            data_year=2568,
        )
        quality = VillageDataQuality(
            total_raw_villages=2,
            kept_villages=1,
            year_2568_count=1,
            fallback_2567_villages=[],
            dropped_villages=[
                VillageIssue(
                    village_code="34010702",
                    name="บ้านบ่อทอง",
                    reason="ไม่มีข้อมูลรายได้ทั้งปี 2568 และ 2567",
                )
            ],
        )
        report = VillagesReportResponse(
            province="อุบลราชธานี",
            villages=[rec],
            data_quality=quality,
        )
        self.assertEqual(report.villages[0].data_year, 2568)
        self.assertIsNone(report.synced_at)
        self.assertIsNone(report.upstream_warning)

    def test_invalid_coordinates_rejected(self):
        with self.assertRaises(ValidationError):
            VillageRecord(
                village_code="34010401",
                name="บ้านสลับพิกัด",
                moo=1,
                subdistrict="หัวเรือ",
                district="เมืองอุบลราชธานี",
                latitude=104.83176,
                longitude=15.371661,
                households=100,
                population=300,
                avg_income_per_person=50000.0,
                low_income_households=5,
                reported_date="05/03/2568",
                data_year=2568,
            )

    def test_negative_metrics_or_invalid_year_rejected(self):
        with self.assertRaises(ValidationError):
            VillageRecord(
                village_code="34010401",
                name="บ้านค่าติดลบ",
                moo=1,
                subdistrict="หัวเรือ",
                district="เมืองอุบลราชธานี",
                latitude=15.371661,
                longitude=104.83176,
                households=100,
                population=300,
                avg_income_per_person=-10.0,
                low_income_households=5,
                reported_date="05/03/2568",
                data_year=2568,
            )


from django.db import IntegrityError
from django.test import TestCase

from apps.villages.models import Village, VillageSyncMeta


class VillageModelTests(TestCase):
    def test_create_and_filter_villages_and_sync_meta(self):
        Village.objects.create(
            village_code="34010401",
            province="อุบลราชธานี",
            name="บ้านหนองหิน",
            moo=1,
            subdistrict="หัวเรือ",
            district="เมืองอุบลราชธานี",
            latitude=15.371661,
            longitude=104.83176,
            households=254,
            population=864,
            avg_income_per_person=71000.0,
            low_income_households=13,
            reported_date="05/03/2568",
            data_year=2568,
        )
        Village.objects.create(
            village_code="34010101",
            province="อุบลราชธานี",
            name="บ้านในเมือง",
            moo=1,
            subdistrict="ในเมือง",
            district="เมืองอุบลราชธานี",
            latitude=15.228686,
            longitude=104.856422,
            households=300,
            population=1100,
            avg_income_per_person=125000.0,
            low_income_households=2,
            reported_date="10/03/2568",
            data_year=2568,
        )
        high_income = Village.objects.filter(avg_income_per_person__gte=100000)
        self.assertEqual(high_income.count(), 1)
        self.assertEqual(high_income.first().village_code, "34010101")

        meta = VillageSyncMeta.objects.create(
            province="อุบลราชธานี",
            total_raw_villages=44,
            kept_villages=43,
            year_2568_count=42,
            fallback_2567_villages=[
                {"village_code": "34152601", "name": "บ้านโพธิ์ไทร", "reason": "fallback 2567"}
            ],
            dropped_villages=[
                {"village_code": "34010702", "name": "บ้านบ่อทอง", "reason": "missing both"}
            ],
        )
        self.assertIsNotNone(meta.synced_at)

    def test_village_code_is_unique(self):
        Village.objects.create(
            village_code="34010401",
            province="อุบลราชธานี",
            name="บ้านหนองหิน",
            moo=1,
            subdistrict="หัวเรือ",
            district="เมืองอุบลราชธานี",
            latitude=15.371661,
            longitude=104.83176,
            households=254,
            population=864,
            avg_income_per_person=71000.0,
            low_income_households=13,
            reported_date="05/03/2568",
            data_year=2568,
        )
        with self.assertRaises(IntegrityError):
            Village.objects.create(
                village_code="34010401",
                province="อุบลราชธานี",
                name="บ้านซ้ำ",
                moo=2,
                subdistrict="หัวเรือ",
                district="เมืองอุบลราชธานี",
                latitude=15.37,
                longitude=104.83,
                households=100,
                population=300,
                avg_income_per_person=60000.0,
                low_income_households=5,
                reported_date="05/03/2568",
                data_year=2568,
            )


import io
import openpyxl

from apps.villages.parsers import parse_villages_excel


REQUIRED_HEADERS = [
    "รหัสหมู่บ้าน",
    "ชื่อหมู่บ้าน",
    "หมู่ที่",
    "ตำบล",
    "อำเภอ",
    "ละติจูด",
    "ลองจิจูด",
    "จำนวนครัวเรือน",
    "จำนวนประชากร",
    "รายได้เฉลี่ยต่อคนต่อปี (บาท)",
    "ครัวเรือนรายได้ต่ำกว่าเกณฑ์",
    "วันที่รายงาน",
]


def build_test_workbook_bytes(
    rows_2568: list[list] | None = None,
    rows_2567: list[list] | None = None,
    headers: list[str] | None = None,
    include_2568: bool = True,
    include_2567: bool = True,
) -> bytes:
    wb = openpyxl.Workbook()
    default_ws = wb.active
    wb.remove(default_ws)
    col_headers = headers if headers is not None else REQUIRED_HEADERS

    def populate_sheet(title: str, data_rows: list[list]):
        ws = wb.create_sheet(title=title)
        ws.append([f"รายงานข้อมูลความจำเป็นพื้นฐาน (จปฐ.) ปี {title}"])
        ws.append(["จังหวัดอุบลราชธานี"])
        ws.append([])
        ws.append(col_headers)
        for r in data_rows:
            ws.append(r)

    if include_2567:
        populate_sheet("2567", rows_2567 or [])
    if include_2568:
        populate_sheet("2568", rows_2568 or [])
    if not wb.sheetnames:
        wb.create_sheet(title="Other")

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue()


class VillageParserTests(SimpleTestCase):
    def test_parse_uses_2568_and_fallbacks_to_2567_and_drops_both_missing(self):
        rows_2568 = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
            ["34152601", "บ้านโพธิ์ไทร", 1, "บุ่งไหม", "วารินชำราบ", 15.204112, 104.961729, 380, 988, None, None, "24/05/2568"],
            ["34010702", "บ้านบ่อทอง", 2, "ปทุม", "เมืองอุบลราชธานี", 15.248191, 104.908608, 145, 497, None, None, "13/03/2568"],
        ]
        rows_2567 = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 255, 875, 81057, 6, "11/04/2567"],
            ["34152601", "บ้านโพธิ์ไทร", 1, "บุ่งไหม", "วารินชำราบ", 15.204112, 104.961729, 374, 989, 52000, 86, "13/05/2567"],
            ["34010702", "บ้านบ่อทอง", 2, "ปทุม", "เมืองอุบลราชธานี", 15.248191, 104.908608, 142, 497, None, None, "18/03/2567"],
        ]
        content = build_test_workbook_bytes(rows_2568=rows_2568, rows_2567=rows_2567)
        result = parse_villages_excel(content, province="อุบลราชธานี")

        self.assertEqual(result.province, "อุบลราชธานี")
        self.assertEqual(result.data_quality.total_raw_villages, 3)
        self.assertEqual(result.data_quality.kept_villages, 2)
        self.assertEqual(result.data_quality.year_2568_count, 1)
        self.assertEqual(len(result.data_quality.fallback_2567_villages), 1)
        self.assertEqual(result.data_quality.fallback_2567_villages[0].village_code, "34152601")
        self.assertEqual(len(result.data_quality.dropped_villages), 1)
        self.assertEqual(result.data_quality.dropped_villages[0].village_code, "34010702")

        by_code = {v.village_code: v for v in result.villages}
        self.assertEqual(by_code["34010401"].data_year, 2568)
        self.assertEqual(by_code["34010401"].avg_income_per_person, 71000.0)
        # ตรวจว่าเมื่อ fallback ไปปี 2567 จะใช้ข้อมูลทั้งแถวของปี 2567 สอดคล้องกัน
        self.assertEqual(by_code["34152601"].data_year, 2567)
        self.assertEqual(by_code["34152601"].households, 374)
        self.assertEqual(by_code["34152601"].population, 989)
        self.assertEqual(by_code["34152601"].avg_income_per_person, 52000.0)
        self.assertEqual(by_code["34152601"].low_income_households, 86)

    def test_parse_village_only_in_2567_is_kept_as_fallback(self):
        rows_2568 = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        rows_2567 = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 255, 875, 81057, 6, "11/04/2567"],
            ["34999901", "บ้านเก่าปี67", 3, "ในเมือง", "เมืองอุบลราชธานี", 15.23, 104.85, 200, 650, 110000, 4, "12/04/2567"],
        ]
        content = build_test_workbook_bytes(rows_2568=rows_2568, rows_2567=rows_2567)
        result = parse_villages_excel(content)

        self.assertEqual(result.data_quality.total_raw_villages, 2)
        self.assertEqual(result.data_quality.kept_villages, 2)
        self.assertEqual(len(result.data_quality.fallback_2567_villages), 1)
        self.assertEqual(result.villages[1].village_code, "34999901")
        self.assertEqual(result.villages[1].data_year, 2567)

    def test_parse_whitespace_or_single_missing_metric_triggers_fallback(self):
        rows_2568 = [
            ["34010401", "บ้านช่องว่าง", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, "   ", 13, "05/03/2568"],
            ["34010501", "บ้านขาดคอลัมน์เดียว", 1, "หนองขอน", "เมืองอุบลราชธานี", 15.307025, 104.745598, 328, 1017, 52000, None, "10/03/2568"],
        ]
        rows_2567 = [
            ["34010401", "บ้านช่องว่าง", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 255, 875, 81057, 6, "11/04/2567"],
            ["34010501", "บ้านขาดคอลัมน์เดียว", 1, "หนองขอน", "เมืองอุบลราชธานี", 15.307025, 104.745598, 329, 1018, 52792, "  ", "29/04/2567"],
        ]
        content = build_test_workbook_bytes(rows_2568=rows_2568, rows_2567=rows_2567)
        result = parse_villages_excel(content)

        self.assertEqual(result.data_quality.kept_villages, 1)
        self.assertEqual(result.villages[0].village_code, "34010401")
        self.assertEqual(result.villages[0].data_year, 2567)
        self.assertEqual(len(result.data_quality.dropped_villages), 1)
        self.assertEqual(result.data_quality.dropped_villages[0].village_code, "34010501")

    def test_parse_missing_required_sheet_raises_value_error(self):
        content = build_test_workbook_bytes(rows_2568=[], include_2567=False)
        with self.assertRaises(ValueError):
            parse_villages_excel(content)

    def test_parse_invalid_header_row_raises_value_error(self):
        bad_headers = ["คอลัมน์ผิด", "ชื่อหมู่บ้าน"]
        content = build_test_workbook_bytes(rows_2568=[], rows_2567=[], headers=bad_headers)
        with self.assertRaises(ValueError):
            parse_villages_excel(content)

    def test_parse_corrupt_bytes_raises_value_error(self):
        with self.assertRaises(ValueError):
            parse_villages_excel(b"not-a-valid-excel-file")


from unittest.mock import MagicMock, patch

from core.settings import settings
from apps.villages.services import get_villages_report


class VillageServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        cache.add("realestate:listings:v2", [], timeout=300)

    def _mock_excel_response(self, rows_2568: list[list], rows_2567: list[list]) -> MagicMock:
        resp = MagicMock()
        resp.status_code = 200
        resp.headers = {
            "content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        }
        resp.content = build_test_workbook_bytes(rows_2568=rows_2568, rows_2567=rows_2567)
        return resp

    @patch("apps.villages.services.http_client.get")
    def test_fetches_api_persists_to_db_and_caches(self, mock_get):
        rows_2568 = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
            ["34152601", "บ้านโพธิ์ไทร", 1, "บุ่งไหม", "วารินชำราบ", 15.204112, 104.961729, 380, 988, None, None, "24/05/2568"],
            ["34010702", "บ้านบ่อทอง", 2, "ปทุม", "เมืองอุบลราชธานี", 15.248191, 104.908608, 145, 497, None, None, "13/03/2568"],
        ]
        rows_2567 = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 255, 875, 81057, 6, "11/04/2567"],
            ["34152601", "บ้านโพธิ์ไทร", 1, "บุ่งไหม", "วารินชำราบ", 15.204112, 104.961729, 374, 989, 52000, 86, "13/05/2567"],
            ["34010702", "บ้านบ่อทอง", 2, "ปทุม", "เมืองอุบลราชธานี", 15.248191, 104.908608, 142, 497, None, None, "18/03/2567"],
        ]
        mock_get.return_value = self._mock_excel_response(rows_2568, rows_2567)

        report1, source1 = get_villages_report(province="อุบลราชธานี")
        self.assertEqual(source1, "api")
        self.assertEqual(len(report1.villages), 2)
        self.assertIsNotNone(report1.synced_at)
        self.assertIsNone(report1.upstream_warning)

        expected_url = f"{settings.service_villages.rstrip('/')}/jpt/report.xlsx"
        mock_get.assert_called_once_with(
            expected_url,
            params={"province": "อุบลราชธานี"},
            headers={"X-API-Key": settings.X_API_Key},
        )

        # ตรวจว่าบันทึกลง DB ครบถ้วน
        self.assertEqual(Village.objects.filter(province="อุบลราชธานี").count(), 2)
        meta = VillageSyncMeta.objects.get(province="อุบลราชธานี")
        self.assertEqual(meta.total_raw_villages, 3)
        self.assertEqual(meta.kept_villages, 2)
        self.assertEqual(len(meta.dropped_villages), 1)

        # เรียกซ้ำต้องได้จาก cache โดยไม่ยิง HTTP ซ้ำ
        report2, source2 = get_villages_report(province="อุบลราชธานี")
        self.assertEqual(source2, "cache")
        self.assertEqual(len(report2.villages), 2)
        mock_get.assert_called_once()

    @patch("apps.villages.services.http_client.get")
    def test_resync_removes_stale_villages_for_province(self, mock_get):
        Village.objects.create(
            village_code="34000099",
            province="อุบลราชธานี",
            name="บ้านเก่าค้าง",
            moo=1,
            subdistrict="ในเมือง",
            district="เมืองอุบลราชธานี",
            latitude=15.22,
            longitude=104.85,
            households=50,
            population=150,
            avg_income_per_person=90000.0,
            low_income_households=1,
            reported_date="01/03/2567",
            data_year=2567,
        )
        rows = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        mock_get.return_value = self._mock_excel_response(rows, rows)

        get_villages_report(province="อุบลราชธานี", force_refresh=True)
        codes = list(Village.objects.filter(province="อุบลราชธานี").values_list("village_code", flat=True))
        self.assertEqual(codes, ["34010401"])

    @patch("apps.villages.services.http_client.get")
    def test_force_refresh_bypasses_cache_and_updates_db(self, mock_get):
        rows1 = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        rows2 = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 105000, 2, "06/03/2568"],
        ]
        mock_get.side_effect = [
            self._mock_excel_response(rows1, rows1),
            self._mock_excel_response(rows2, rows2),
        ]

        r1, s1 = get_villages_report(province="อุบลราชธานี")
        self.assertEqual(s1, "api")
        self.assertEqual(r1.villages[0].avg_income_per_person, 71000.0)

        r2, s2 = get_villages_report(province="อุบลราชธานี", force_refresh=True)
        self.assertEqual(s2, "api")
        self.assertEqual(r2.villages[0].avg_income_per_person, 105000.0)
        self.assertEqual(
            Village.objects.get(village_code="34010401").avg_income_per_person,
            105000.0,
        )

    @patch("apps.villages.services.http_client.get")
    def test_api_failure_falls_back_to_database_with_explicit_warning(self, mock_get):
        rows = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        mock_get.return_value = self._mock_excel_response(rows, rows)
        get_villages_report(province="อุบลราชธานี")

        cache.delete("villages:report:อุบลราชธานี:v1")
        mock_get.side_effect = RuntimeError("Request timeout ไปยังต้นทาง")

        fallback_report, source = get_villages_report(province="อุบลราชธานี")
        self.assertEqual(source, "database")
        self.assertEqual(len(fallback_report.villages), 1)
        self.assertIsNotNone(fallback_report.synced_at)
        self.assertIn("Request timeout", fallback_report.upstream_warning or "")
        self.assertNotIn(settings.X_API_Key, fallback_report.upstream_warning or "")

    @patch("apps.villages.services.http_client.get")
    def test_api_failure_with_empty_database_raises_runtime_error(self, mock_get):
        mock_get.side_effect = RuntimeError("HTTP Error 503 จากต้นทาง")
        with self.assertRaises(RuntimeError):
            get_villages_report(province="อุบลราชธานี")

    @patch("apps.villages.services.http_client.get")
    def test_html_content_type_rejected_without_corrupting_db(self, mock_get):
        bad_resp = MagicMock()
        bad_resp.status_code = 200
        bad_resp.headers = {"content-type": "text/html; charset=utf-8"}
        bad_resp.content = b"<html>Gateway Error</html>"
        mock_get.return_value = bad_resp

        with self.assertRaises(RuntimeError) as ctx:
            get_villages_report(province="อุบลราชธานี")
        self.assertIn("Content-Type", str(ctx.exception))
        self.assertEqual(Village.objects.count(), 0)

    def test_corrupt_worksheet_xml_falls_back_to_db_instead_of_crashing(self):
        # จำลองข้อมูลดีใน DB ก่อน
        rows = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        good_bytes = build_test_workbook_bytes(rows_2568=rows, rows_2567=rows)
        with patch("apps.villages.services.http_client.get") as mock_get:
            resp = MagicMock(status_code=200, headers={"content-type": "application/octet-stream"}, content=good_bytes)
            mock_get.return_value = resp
            get_villages_report(province="อุบลราชธานี", force_refresh=True)

        # สร้าง zip ที่ xl/worksheets/sheet2.xml พังกลางคัน (กระตุ้น lazy ET.ParseError ตอน iter_rows)
        import zipfile
        corrupt_buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(good_bytes), "r") as zin, zipfile.ZipFile(corrupt_buf, "w") as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename.endswith("sheet2.xml"):
                    data = b"<worksheet><sheetData><row r='1'><c"  # truncated XML
                zout.writestr(item, data)

        cache.delete("villages:report:อุบลราชธานี:v1")
        with patch("apps.villages.services.http_client.get") as mock_get:
            bad_resp = MagicMock(
                status_code=200,
                headers={"content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
                content=corrupt_buf.getvalue(),
            )
            mock_get.return_value = bad_resp
            fallback_report, source = get_villages_report(province="อุบลราชธานี")

        self.assertEqual(source, "database")
        self.assertEqual(len(fallback_report.villages), 1)
        self.assertIn("รูปแบบไฟล์ Excel", fallback_report.upstream_warning or "")

    def test_malformed_row_missing_coords_or_name_falls_back_to_db_and_never_saves_literal_none(self):
        good_rows = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        with patch("apps.villages.services.http_client.get") as mock_get:
            mock_get.return_value = self._mock_excel_response(good_rows, good_rows)
            get_villages_report(province="อุบลราชธานี", force_refresh=True)

        # แถวที่ชื่อหมู่บ้านว่าง (None) หรือละติจูดว่าง (None) ต้องไม่กลายเป็น "None" หรือโยน TypeError ทะลุ DB fallback
        bad_name_rows = [
            ["34010401", None, 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        with self.assertRaises(ValueError):
            parse_villages_excel(build_test_workbook_bytes(bad_name_rows, bad_name_rows))

        bad_lat_rows = [
            ["34010401", "บ้านพิกัดหาย", 1, "หัวเรือ", "เมืองอุบลราชธานี", None, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        cache.delete("villages:report:อุบลราชธานี:v1")
        with patch("apps.villages.services.http_client.get") as mock_get:
            mock_get.return_value = self._mock_excel_response(bad_lat_rows, bad_lat_rows)
            fallback_report, source = get_villages_report(province="อุบลราชธานี")

        self.assertEqual(source, "database")
        self.assertEqual(fallback_report.villages[0].name, "บ้านหนองหิน")

    def test_swapped_coords_in_upstream_excel_falls_back_cleanly_without_pydantic_urls(self):
        good_rows = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        swapped_rows = [
            ["34010401", "บ้านสลับพิกัด", 1, "หัวเรือ", "เมืองอุบลราชธานี", 104.83176, 15.371661, 254, 864, 71000, 13, "05/03/2568"],
        ]
        with patch("apps.villages.services.http_client.get") as mock_get:
            mock_get.side_effect = [
                self._mock_excel_response(good_rows, good_rows),
                self._mock_excel_response(swapped_rows, swapped_rows),
            ]
            get_villages_report(province="อุบลราชธานี", force_refresh=True)
            fallback_report, source = get_villages_report(province="อุบลราชธานี", force_refresh=True)

        self.assertEqual(source, "database")
        self.assertNotIn("errors.pydantic.dev", fallback_report.upstream_warning or "")

    def test_float_village_code_matched_and_duplicate_code_in_same_sheet_rejected(self):
        rows_2568 = [
            [34010401.0, "บ้านรหัสโฟลต", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, None, None, "05/03/2568"],
        ]
        rows_2567 = [
            ["34010401", "บ้านรหัสโฟลต", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 255, 875, 81057, 6, "11/04/2567"],
        ]
        res = parse_villages_excel(build_test_workbook_bytes(rows_2568, rows_2567))
        self.assertEqual(res.data_quality.total_raw_villages, 1)
        self.assertEqual(res.villages[0].village_code, "34010401")

        dup_rows = [
            ["34010401", "บ้านซ้ำ 1", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
            ["34010401", "บ้านซ้ำ 2", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        with self.assertRaises(ValueError):
            parse_villages_excel(build_test_workbook_bytes(dup_rows, dup_rows))

    @patch("apps.villages.services.http_client.get")
    def test_api_key_redacted_if_present_in_error_and_other_provinces_preserved(self, mock_get):
        Village.objects.create(
            village_code="33010101",
            province="ศรีสะเกษ",
            name="บ้านต่างจังหวัด",
            moo=1,
            subdistrict="เมืองเหนือ",
            district="เมืองศรีสะเกษ",
            latitude=15.11,
            longitude=104.32,
            households=100,
            population=320,
            avg_income_per_person=65000.0,
            low_income_households=5,
            reported_date="01/03/2568",
            data_year=2568,
        )
        good_rows = [
            ["34010401", "บ้านหนองหิน", 1, "หัวเรือ", "เมืองอุบลราชธานี", 15.371661, 104.83176, 254, 864, 71000, 13, "05/03/2568"],
        ]
        mock_get.return_value = self._mock_excel_response(good_rows, good_rows)
        get_villages_report(province="อุบลราชธานี", force_refresh=True)
        # หมู่บ้านจังหวัดอื่นต้องไม่ถูกลบไปด้วย
        self.assertTrue(Village.objects.filter(village_code="33010101").exists())

        mock_get.side_effect = RuntimeError(f"Upstream leaked key={settings.X_API_Key}")
        fallback_report, source = get_villages_report(province="อุบลราชธานี", force_refresh=True)
        self.assertEqual(source, "database")
        self.assertNotIn(settings.X_API_Key, fallback_report.upstream_warning or "")
        self.assertIn("[REDACTED]", fallback_report.upstream_warning or "")


from datetime import datetime, timezone
from django.urls import reverse


class VillageViewTests(TestCase):
    def setUp(self):
        cache.clear()
        cache.add("realestate:listings:v2", [], timeout=300)

    def _sample_report(self, upstream_warning: str | None = None) -> VillagesReportResponse:
        villages = [
            VillageRecord(
                village_code="34151502",
                name="บ้านโพธิ์ไทร",
                moo=2,
                subdistrict="คำน้ำแซบ",
                district="วารินชำราบ",
                latitude=15.195,
                longitude=104.865,
                households=120,
                population=434,
                avg_income_per_person=131204.0,
                low_income_households=0,
                reported_date="12/03/2568",
                data_year=2568,
            ),
            VillageRecord(
                village_code="34010401",
                name="บ้านหนองหิน",
                moo=1,
                subdistrict="หัวเรือ",
                district="เมืองอุบลราชธานี",
                latitude=15.371661,
                longitude=104.83176,
                households=254,
                population=864,
                avg_income_per_person=71000.0,
                low_income_households=13,
                reported_date="05/03/2568",
                data_year=2568,
            ),
            VillageRecord(
                village_code="34152601",
                name="บ้านโพธิ์ไทร (บุ่งไหม)",
                moo=1,
                subdistrict="บุ่งไหม",
                district="วารินชำราบ",
                latitude=15.204112,
                longitude=104.961729,
                households=374,
                population=989,
                avg_income_per_person=52000.0,
                low_income_households=86,
                reported_date="13/05/2567",
                data_year=2567,
            ),
        ]
        quality = VillageDataQuality(
            total_raw_villages=4,
            kept_villages=3,
            year_2568_count=2,
            fallback_2567_villages=[
                VillageIssue(
                    village_code="34152601",
                    name="บ้านโพธิ์ไทร (บุ่งไหม)",
                    reason="ข้อมูลปี 2568 ขาดหาย จึงใช้ปี 2567 แทน",
                )
            ],
            dropped_villages=[
                VillageIssue(
                    village_code="34010702",
                    name="บ้านบ่อทอง",
                    reason="ขาดข้อมูลทั้งปี 2568 และ 2567",
                )
            ],
        )
        return VillagesReportResponse(
            province="อุบลราชธานี",
            villages=villages,
            data_quality=quality,
            synced_at=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc),
            upstream_warning=upstream_warning,
        )

    @patch("apps.villages.views.services.get_villages_report")
    def test_villages_view_renders_stats_charts_and_data_quality(self, mock_report):
        mock_report.return_value = (self._sample_report(), "api")

        url = reverse("villages")
        self.assertEqual(url, "/villages/")
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "villages/villages.html")
        mock_report.assert_called_once_with(province="อุบลราชธานี", force_refresh=False)

        stats = response.context["stats"]
        self.assertEqual(stats["total_raw"], 4)
        self.assertEqual(stats["kept_count"], 3)
        self.assertEqual(stats["target_villages_count"], 1)
        self.assertEqual(stats["target_population"], 434)
        self.assertEqual(stats["total_population"], 434 + 864 + 989)
        self.assertEqual(stats["fallback_2567_count"], 1)
        self.assertEqual(stats["dropped_count"], 1)

        charts = response.context["charts_payload"]
        self.assertEqual(charts["top10"]["codes"][0], "34151502")
        self.assertEqual(charts["by_district"]["labels"][0], "วารินชำราบ")
        self.assertEqual(charts["by_district"]["village_counts"][0], 2)

        html = response.content.decode("utf-8")
        self.assertIn("สดจาก API", html)
        self.assertIn("บ้านบ่อทอง", html)
        self.assertIn("villages-data", html)
        self.assertIn("villages-charts-data", html)
        self.assertNotIn(settings.X_API_Key, html)

    @patch("apps.villages.views.services.get_villages_report")
    def test_villages_view_refresh_query_param_triggers_force_refresh(self, mock_report):
        mock_report.return_value = (self._sample_report(), "api")
        response = self.client.get(reverse("villages") + "?refresh=1")
        self.assertEqual(response.status_code, 200)
        mock_report.assert_called_once_with(province="อุบลราชธานี", force_refresh=True)

    @patch("apps.villages.views.services.get_villages_report")
    def test_villages_view_displays_upstream_warning_when_present(self, mock_report):
        warn_text = "ดึงข้อมูลสดจาก API ไม่สำเร็จ (Timeout) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
        mock_report.return_value = (
            self._sample_report(upstream_warning=warn_text),
            "cache",
        )
        response = self.client.get(reverse("villages"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode("utf-8")
        self.assertIn(warn_text, html)

    @patch("apps.villages.views.services.get_villages_report")
    def test_villages_view_handles_service_runtime_error_gracefully(self, mock_report):
        mock_report.side_effect = RuntimeError(
            f"ไม่สามารถดึงข้อมูลหมู่บ้านได้ key={settings.X_API_Key}"
        )
        response = self.client.get(reverse("villages"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["data_from"], "error")
        self.assertIsNone(response.context["stats"])
        html = response.content.decode("utf-8")
        self.assertIn("ไม่สามารถดึงข้อมูลหมู่บ้านได้", html)
        self.assertNotIn(settings.X_API_Key, html)

    @patch("apps.villages.views.services.get_villages_report")
    def test_villages_view_handles_database_error_and_has_sort_and_scroll_hooks(self, mock_report):
        from django.db import OperationalError

        mock_report.side_effect = OperationalError("database is locked")
        err_resp = self.client.get(reverse("villages"))
        self.assertEqual(err_resp.status_code, 200)
        self.assertEqual(err_resp.context["data_from"], "error")
        self.assertIn("database is locked", err_resp.content.decode("utf-8"))

        mock_report.side_effect = None
        mock_report.return_value = (self._sample_report(), "database")
        ok_resp = self.client.get(reverse("villages"))
        ok_html = ok_resp.content.decode("utf-8")
        self.assertIn("scroll-mt-20", ok_html)
        self.assertIn("updateSortIndicators", ok_html)
