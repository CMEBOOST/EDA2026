from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase
from pydantic import ValidationError

from core.schemas import (
    RegistryDataQuality,
    RegistryEstablishmentRecord,
    RegistryHolidayRecord,
    RegistryIssue,
    RegistryUbonReportResponse,
)

from .models import RegistryEstablishment, RegistryHoliday, RegistrySyncMeta


def _est_dict(**overrides):
    base = {
        "source_seq": 773,
        "registration_no": "0345561000123",
        "branch_no": "00082",
        "entity_type": "นิติบุคคล",
        "owner_name": "บริษัท อีดีเอ รีเทล จำกัด",
        "store_name": "EDA ไฮเปอร์ อุบลราชธานี 1",
        "tsic_code": "47111",
        "business_type_th": "ขายปลีกในซูเปอร์มาร์เก็ตและไฮเปอร์มาร์เก็ต",
        "address_th": "เลขที่ 221 หมู่ 11 ถ.พหลโยธิน ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
        "district_th": "วารินชำราบ",
        "subdistrict_th": "แสนสุข",
        "province": "อุบลราชธานี",
        "latitude": 15.191959,
        "longitude": 104.874347,
        "registered_date": date(2017, 9, 13),
        "status": "ยังดำเนินกิจการ",
        "dissolved_date": None,
    }
    base.update(overrides)
    return base


class RegistrySchemaAndModelTests(TestCase):
    def test_establishment_schema_normalizes_branch_and_validates_fields(self):
        rec_hq = RegistryEstablishmentRecord(**_est_dict(branch_no=None, owner_name="  "))
        self.assertEqual(rec_hq.branch_no, "")
        self.assertIsNone(rec_hq.owner_name)
        self.assertTrue(rec_hq.is_active)

        rec_closed = RegistryEstablishmentRecord(
            **_est_dict(
                source_seq=392,
                registration_no="3494402069567",
                branch_no="",
                entity_type="บุคคลธรรมดา",
                status="เลิกกิจการ",
                dissolved_date=date(2020, 1, 18),
            )
        )
        self.assertFalse(rec_closed.is_active)

        with self.assertRaises(ValidationError):
            RegistryEstablishmentRecord(**_est_dict(latitude=True))
        with self.assertRaises(ValidationError):
            RegistryEstablishmentRecord(**_est_dict(longitude=False))
        with self.assertRaises(ValidationError):
            RegistryEstablishmentRecord(**_est_dict(latitude=1.5))
        with self.assertRaises(ValidationError):
            RegistryEstablishmentRecord(**_est_dict(registration_no="12345"))
        with self.assertRaises(ValidationError):
            RegistryEstablishmentRecord(**_est_dict(registration_no="0345561000123\n"))
        with self.assertRaises(ValidationError):
            RegistryEstablishmentRecord(**_est_dict(branch_no="82"))
        with self.assertRaises(ValidationError):
            RegistryEstablishmentRecord(**_est_dict(tsic_code="4711"))

    def test_establishment_model_enforces_unique_reg_and_empty_branch_in_sqlite(self):
        RegistryEstablishment.objects.create(**_est_dict(source_seq=97, registration_no="3467044711998", branch_no=""))
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RegistryEstablishment.objects.create(
                    **_est_dict(source_seq=98, registration_no="3467044711998", branch_no="")
                )

        # Same registration_no with distinct 5-digit branch_no is allowed
        b1 = RegistryEstablishment.objects.create(**_est_dict(source_seq=773, branch_no="00082"))
        b2 = RegistryEstablishment.objects.create(**_est_dict(source_seq=4, branch_no="00053"))
        self.assertNotEqual(b1.pk, b2.pk)

    def test_holiday_schema_and_model_allow_same_date_distinct_names_and_flag_official(self):
        h_nat = RegistryHolidayRecord(
            holiday_date=date(2025, 4, 13),
            holiday_name="วันสงกรานต์",
            holiday_type="national",
        )
        h_sub = RegistryHolidayRecord(
            holiday_date=date(2025, 4, 7),
            holiday_name="ชดเชยวันจักรี",
            holiday_type="substitute",
        )
        h_obs = RegistryHolidayRecord(
            holiday_date=date(2025, 4, 13),
            holiday_name="วันผู้สูงอายุแห่งชาติ",
            holiday_type="observance",
        )
        h_shop = RegistryHolidayRecord(
            holiday_date=date(2025, 11, 11),
            holiday_name="11.11 ช้อปปิ้งออนไลน์",
            holiday_type="shopping_event",
        )
        self.assertTrue(h_nat.is_official_holiday)
        self.assertTrue(h_sub.is_official_holiday)
        self.assertFalse(h_obs.is_official_holiday)
        self.assertFalse(h_shop.is_official_holiday)

        RegistryHoliday.objects.create(**h_nat.model_dump())
        RegistryHoliday.objects.create(**h_obs.model_dump())
        self.assertEqual(RegistryHoliday.objects.filter(holiday_date=date(2025, 4, 13)).count(), 2)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RegistryHoliday.objects.create(**h_nat.model_dump())

        report = RegistryUbonReportResponse(
            establishments=[],
            holidays=[h_nat, h_obs, h_shop],
            data_quality=RegistryDataQuality(
                issues=[
                    RegistryIssue(
                        record_key="2025-04-13",
                        issue_type="duplicate_holiday_date",
                        count=2,
                        detail="มี 2 รายการในวันเดียวกัน",
                    )
                ]
            ),
        )
        meta = RegistrySyncMeta.objects.create(
            province="อุบลราชธานี",
            holiday_year=2025,
            establishment_count=0,
            holiday_count=3,
            quality=report.data_quality.model_dump(mode="json"),
        )
        self.assertEqual(meta.holiday_count, 3)


# ---------------------------------------------------------------------------
# Task 2: Parser & Service Tests (cp874 CSV, Thai-JSON Pagination, Holidays, Fallback)
# ---------------------------------------------------------------------------
import csv  # noqa: E402
import io  # noqa: E402
from unittest.mock import MagicMock, patch  # noqa: E402

from django.core.cache import cache  # noqa: E402

from core.settings import settings  # noqa: E402

from . import parsers, services  # noqa: E402

CSV_HEADERS = [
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
]


def _make_cp874_csv(rows: list[dict[str, str]]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_HEADERS)
    writer.writeheader()
    for r in rows:
        writer.writerow(r)
    return buf.getvalue().encode("cp874")


def _sample_csv_rows() -> list[dict[str, str]]:
    return [
        {
            "ลำดับ": "4",
            "เลขทะเบียนนิติบุคคล": "0345561000123",
            "เลขสาขา": "00053",
            "ประเภทผู้ประกอบการ": "นิติบุคคล",
            "ชื่อผู้ประกอบการ": "บริษัท อีดีเอ รีเทล จำกัด",
            "ชื่อร้าน": "อีดีเอ ซูเปอร์ นนทบุรี 1",
            "รหัสประเภทธุรกิจ": "47111",
            "ประเภทธุรกิจ": "ขายปลีกในซูเปอร์มาร์เก็ตและไฮเปอร์มาร์เก็ต",
            "ที่ตั้ง": "เลขที่ 26 หมู่ 6 ถ.มิตรภาพ ต.ท่าทราย อ.เมืองนนทบุรี จ.นนทบุรี",
            "จังหวัด": "นนทบุรี",
            "ละติจูด": "13.881060",
            "ลองจิจูด": "100.512990",
            "วันที่จดทะเบียน": "13/10/2561",
            "สถานะ": "ยังดำเนินกิจการ",
            "วันที่เลิกกิจการ": "",
        },
        {
            "ลำดับ": "97",
            "เลขทะเบียนนิติบุคคล": "3467044711998",
            "เลขสาขา": "",
            "ประเภทผู้ประกอบการ": "บุคคลธรรมดา",
            "ชื่อผู้ประกอบการ": "",
            "ชื่อร้าน": "ครัวริมมูล",
            "รหัสประเภทธุรกิจ": "56101",
            "ประเภทธุรกิจ": "ร้านอาหาร",
            "ที่ตั้ง": "เลขที่ 479/87 หมู่ 13 ถ.ชยางกูร ต.วารินชำราบ อ.วารินชำราบ จ.อุบลราชธานี",
            "จังหวัด": "อุบลราชธานี",
            "ละติจูด": "15.189710",
            "ลองจิจูด": "104.851762",
            "วันที่จดทะเบียน": "06/07/2564",
            "สถานะ": "ยังดำเนินกิจการ",
            "วันที่เลิกกิจการ": "",
        },
        {
            "ลำดับ": "717",
            "เลขทะเบียนนิติบุคคล": "0862491055527",
            "เลขสาขา": "",
            "ประเภทผู้ประกอบการ": "นิติบุคคล",
            "ชื่อผู้ประกอบการ": "ห้างหุ้นส่วนจำกัด ริมมูลพาณิชย์",
            "ชื่อร้าน": "ครัวริมมูล",
            "รหัสประเภทธุรกิจ": "56101",
            "ประเภทธุรกิจ": "ร้านอาหาร",
            "ที่ตั้ง": "เลขที่ 837 หมู่ 15 ถ.สุขุมวิท ต.ปทุม อ.เมืองอุบลราชธานี จ.อุบลราชธานี",
            "จังหวัด": "อุบลราชธานี",
            "ละติจูด": "15.224426",
            "ลองจิจูด": "104.885412",
            "วันที่จดทะเบียน": "18/08/2561",
            "สถานะ": "ยังดำเนินกิจการ",
            "วันที่เลิกกิจการ": "",
        },
        {
            "ลำดับ": "773",
            "เลขทะเบียนนิติบุคคล": "0345561000123",
            "เลขสาขา": "00082",
            "ประเภทผู้ประกอบการ": "นิติบุคคล",
            "ชื่อผู้ประกอบการ": "บริษัท อีดีเอ รีเทล จำกัด",
            "ชื่อร้าน": "EDA ไฮเปอร์ อุบลราชธานี 1",
            "รหัสประเภทธุรกิจ": "47111",
            "ประเภทธุรกิจ": "ขายปลีกในซูเปอร์มาร์เก็ตและไฮเปอร์มาร์เก็ต",
            "ที่ตั้ง": "เลขที่ 221 หมู่ 11 ถ.พหลโยธิน ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
            "จังหวัด": "อุบลราชธานี",
            "ละติจูด": "15.191959",
            "ลองจิจูด": "104.874347",
            "วันที่จดทะเบียน": "13/09/2560",
            "สถานะ": "ยังดำเนินกิจการ",
            "วันที่เลิกกิจการ": "",
        },
        {
            "ลำดับ": "392",
            "เลขทะเบียนนิติบุคคล": "3494402069567",
            "เลขสาขา": "",
            "ประเภทผู้ประกอบการ": "บุคคลธรรมดา",
            "ชื่อผู้ประกอบการ": "",
            "ชื่อร้าน": "ข้าวหอม มินิมาร์ท",
            "รหัสประเภทธุรกิจ": "47112",
            "ประเภทธุรกิจ": "ร้านสะดวกซื้อและมินิมาร์ท",
            "ที่ตั้ง": "เลขที่ 7 หมู่ 11 ถ.ชยางกูร ต.วารินชำราบ อ.วารินชำราบ จ.อุบลราชธานี",
            "จังหวัด": "อุบลราชธานี",
            "ละติจูด": "15.189955",
            "ลองจิจูด": "104.856423",
            "วันที่จดทะเบียน": "10/09/2560",
            "สถานะ": "เลิกกิจการ",
            "วันที่เลิกกิจการ": "18/01/2563",
        },
    ]


def _make_holidays_csv() -> bytes:
    text = (
        "\ufeffholiday_date,holiday_name,holiday_type\n"
        "2024-01-01,วันขึ้นปีใหม่,national\n"
        "2025-01-01,วันขึ้นปีใหม่,national\n"
        "2025-04-07,ชดเชยวันจักรี,substitute\n"
        "2025-04-13,วันสงกรานต์,national\n"
        "2025-04-13,วันผู้สูงอายุแห่งชาติ,observance\n"
        "2025-11-11,11.11 ช้อปปิ้งออนไลน์,shopping_event\n"
    )
    return text.encode("utf-8")


def _mock_bytes_resp(raw: bytes) -> MagicMock:
    resp = MagicMock()
    resp.content = raw
    return resp


def _mock_json_resp(payload) -> MagicMock:
    resp = MagicMock()
    resp.json.return_value = payload
    return resp


class RegistryParserTests(TestCase):
    def test_parse_be_date_converts_buddhist_era_and_rejects_gregorian_or_invalid(self):
        self.assertEqual(parsers.parse_be_date("13/09/2560", "วันที่จดทะเบียน"), date(2017, 9, 13))
        self.assertEqual(parsers.parse_be_date("29/02/2567", "วันที่จดทะเบียน"), date(2024, 2, 29))
        self.assertEqual(parsers.parse_be_date("12/11/2568", "วันที่จดทะเบียน"), date(2025, 11, 12))
        self.assertIsNone(parsers.parse_be_date("", "วันที่เลิกกิจการ"))
        self.assertIsNone(parsers.parse_be_date(None, "วันที่เลิกกิจการ"))

        with self.assertRaises(ValueError):
            parsers.parse_be_date("13/09/2017", "วันที่จดทะเบียน")
        with self.assertRaises(ValueError):
            parsers.parse_be_date("29/02/2566", "วันที่จดทะเบียน")
        with self.assertRaises(ValueError):
            parsers.parse_be_date("31/02/2566", "วันที่จดทะเบียน")

    def test_extract_ubon_sublocation_handles_missing_tokens(self):
        dist, sub = parsers.extract_ubon_sublocation(
            "เลขที่ 221 หมู่ 11 ถ.พหลโยธิน ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี"
        )
        self.assertEqual(dist, "วารินชำราบ")
        self.assertEqual(sub, "แสนสุข")

        dist2, sub2 = parsers.extract_ubon_sublocation("เลขที่ 99 ถนนแจ้งสนิท จ.อุบลราชธานี")
        self.assertIsNone(dist2)
        self.assertIsNone(sub2)

    def test_parse_registry_csv_cp874_filters_ubon_and_flags_mismatches(self):
        rows = _sample_csv_rows()
        # Add a dirty row where status is เลิกกิจการ without dissolved_date, and one where dissolved < registered
        dirty_rows = list(rows) + [
            {
                "ลำดับ": "901",
                "เลขทะเบียนนิติบุคคล": "3411111111111",
                "เลขสาขา": "",
                "ประเภทผู้ประกอบการ": "บุคคลธรรมดา",
                "ชื่อผู้ประกอบการ": "",
                "ชื่อร้าน": "ร้านปิดไม่ลงวันที่",
                "รหัสประเภทธุรกิจ": "56101",
                "ประเภทธุรกิจ": "ร้านอาหาร",
                "ที่ตั้ง": "เลขที่ 1 ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                "จังหวัด": "อุบลราชธานี",
                "ละติจูด": "15.180000",
                "ลองจิจูด": "104.860000",
                "วันที่จดทะเบียน": "10/05/2564",
                "สถานะ": "เลิกกิจการ",
                "วันที่เลิกกิจการ": "",
            },
            {
                "ลำดับ": "902",
                "เลขทะเบียนนิติบุคคล": "3422222222222",
                "เลขสาขา": "",
                "ประเภทผู้ประกอบการ": "บุคคลธรรมดา",
                "ชื่อผู้ประกอบการ": "",
                "ชื่อร้าน": "ร้านวันที่ย้อนกลับ",
                "รหัสประเภทธุรกิจ": "56101",
                "ประเภทธุรกิจ": "ร้านอาหาร",
                "ที่ตั้ง": "เลขที่ 2 ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                "จังหวัด": "อุบลราชธานี",
                "ละติจูด": "15.181000",
                "ลองจิจูด": "104.861000",
                "วันที่จดทะเบียน": "10/05/2564",
                "สถานะ": "เลิกกิจการ",
                "วันที่เลิกกิจการ": "01/01/2563",
            },
            {
                "ลำดับ": "903",
                "เลขทะเบียนนิติบุคคล": "3433333333333",
                "เลขสาขา": "",
                "ประเภทผู้ประกอบการ": "บุคคลธรรมดา",
                "ชื่อผู้ประกอบการ": "",
                "ชื่อร้าน": "ร้านยังเปิดแต่มีวันเลิก",
                "รหัสประเภทธุรกิจ": "56101",
                "ประเภทธุรกิจ": "ร้านอาหาร",
                "ที่ตั้ง": "เลขที่ 3 ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                "จังหวัด": "อุบลราชธานี",
                "ละติจูด": "15.182000",
                "ลองจิจูด": "104.862000",
                "วันที่จดทะเบียน": "10/05/2564",
                "สถานะ": "ยังดำเนินกิจการ",
                "วันที่เลิกกิจการ": "01/06/2565",
            },
        ]
        raw_bytes = _make_cp874_csv(dirty_rows)
        ests, nationwide_count, issues = parsers.parse_registry_csv_bytes(raw_bytes)
        self.assertEqual(nationwide_count, 8)
        self.assertEqual(len(ests), 7)
        by_seq = {e.source_seq: e for e in ests}
        self.assertEqual(by_seq[773].branch_no, "00082")
        self.assertEqual(by_seq[773].registered_date, date(2017, 9, 13))
        self.assertIsNone(by_seq[902].dissolved_date)
        self.assertIsNone(by_seq[903].dissolved_date)
        mismatch_issues = [i for i in issues if i.issue_type == "status_date_mismatch"]
        self.assertEqual(len(mismatch_issues), 3)

        # Reject invalid cp874 bytes (0x81 is undefined in cp874 strict mode) and HTML error pages
        with self.assertRaises(ValueError):
            parsers.parse_registry_csv_bytes(b"\x81\x82\x83")
        with self.assertRaises(ValueError):
            parsers.parse_registry_csv_bytes(b"<html><body>502 Bad Gateway</body></html>")

    def test_parse_holidays_and_build_quality_separate_official_from_events_and_duplicates(self):
        holidays, total_all_years, h_issues = parsers.parse_holidays_csv_bytes(
            _make_holidays_csv(), year=2025
        )
        self.assertEqual(total_all_years, 6)
        self.assertEqual(len(holidays), 5)
        self.assertEqual(len(h_issues), 0)

        ests, nationwide_count, e_issues = parsers.parse_registry_csv_bytes(
            _make_cp874_csv(_sample_csv_rows())
        )
        quality = parsers.build_quality(
            establishments=ests,
            holidays=holidays,
            issues=e_issues + h_issues,
            establishment_source="csv_cp874",
            nationwide_csv_rows=nationwide_count,
            holiday_total_rows_all_years=total_all_years,
        )
        self.assertEqual(quality.ubon_total_rows, 4)
        self.assertEqual(quality.ubon_active_rows, 3)
        self.assertEqual(quality.ubon_closed_rows, 1)
        self.assertEqual(quality.holiday_year_rows, 5)
        self.assertEqual(quality.holiday_unique_dates, 4)
        self.assertEqual(quality.official_holiday_dates, 3)
        self.assertEqual(quality.shopping_event_rows, 1)
        self.assertEqual(quality.observance_rows, 1)

        issue_types = {i.issue_type for i in quality.issues}
        self.assertIn("closed_establishment", issue_types)
        self.assertIn("duplicate_store_name", issue_types)
        self.assertIn("duplicate_holiday_date", issue_types)
        self.assertIn("non_official_holiday", issue_types)


class RegistryServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch("apps.registry.services.http_client.get")
    def test_sync_from_csv_and_holidays_persists_to_sqlite_and_reloads(self, mock_get):
        csv_bytes = _make_cp874_csv(_sample_csv_rows())
        hol_bytes = _make_holidays_csv()

        def side_effect(url, params=None, headers=None, auth=None):
            if url.endswith("/download/commerce_registry.csv"):
                return _mock_bytes_resp(csv_bytes)
            if url.endswith("/download/holidays.csv"):
                return _mock_bytes_resp(hol_bytes)
            raise AssertionError(f"Unexpected URL: {url}")

        mock_get.side_effect = side_effect
        report, src = services.get_registry_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src, "api")
        self.assertEqual(report.data_quality.establishment_source, "csv_cp874")
        self.assertEqual(len(report.establishments), 4)
        self.assertEqual(len(report.holidays), 5)
        self.assertEqual(RegistryEstablishment.objects.count(), 4)
        self.assertEqual(RegistryHoliday.objects.count(), 5)

        cache.clear()
        report_db, src_db = services.get_registry_ubon_data(year=2025, force_refresh=False)
        self.assertEqual(src_db, "database")
        self.assertEqual(len(report_db.establishments), 4)
        self.assertEqual(len(report_db.holidays), 5)

    @patch("apps.registry.services.time.sleep", return_value=None)
    @patch("apps.registry.services.http_client.get")
    def test_fallback_to_paginated_search_api_when_csv_endpoint_fails(self, mock_get, _sleep):
        hol_bytes = _make_holidays_csv()
        page1 = {
            "ผลลัพธ์ทั้งหมด": 2,
            "หน้า": 1,
            "จำนวนต่อหน้า": 1,
            "ข้อมูล": [
                {
                    "ลำดับ": 97,
                    "เลขทะเบียนนิติบุคคล": "3467044711998",
                    "เลขสาขา": None,
                    "ประเภทผู้ประกอบการ": "บุคคลธรรมดา",
                    "ชื่อผู้ประกอบการ": None,
                    "ชื่อร้าน": "ครัวริมมูล",
                    "รหัสประเภทธุรกิจ": "56101",
                    "ประเภทธุรกิจ": "ร้านอาหาร",
                    "ที่ตั้ง": "เลขที่ 479/87 หมู่ 13 ถ.ชยางกูร ต.วารินชำราบ อ.วารินชำราบ จ.อุบลราชธานี",
                    "จังหวัด": "อุบลราชธานี",
                    "ละติจูด": 15.18971,
                    "ลองจิจูด": 104.851762,
                    "วันที่จดทะเบียน": "06/07/2564",
                    "สถานะ": "ยังดำเนินกิจการ",
                    "วันที่เลิกกิจการ": None,
                }
            ],
        }
        page2 = {
            "ผลลัพธ์ทั้งหมด": 2,
            "หน้า": 2,
            "จำนวนต่อหน้า": 1,
            "ข้อมูล": [
                {
                    "ลำดับ": 773,
                    "เลขทะเบียนนิติบุคคล": "0345561000123",
                    "เลขสาขา": "00082",
                    "ประเภทผู้ประกอบการ": "นิติบุคคล",
                    "ชื่อผู้ประกอบการ": "บริษัท อีดีเอ รีเทล จำกัด",
                    "ชื่อร้าน": "EDA ไฮเปอร์ อุบลราชธานี 1",
                    "รหัสประเภทธุรกิจ": "47111",
                    "ประเภทธุรกิจ": "ขายปลีกในซูเปอร์มาร์เก็ตและไฮเปอร์มาร์เก็ต",
                    "ที่ตั้ง": "เลขที่ 221 หมู่ 11 ถ.พหลโยธิน ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                    "จังหวัด": "อุบลราชธานี",
                    "ละติจูด": 15.191959,
                    "ลองจิจูด": 104.874347,
                    "วันที่จดทะเบียน": "13/09/2560",
                    "สถานะ": "ยังดำเนินกิจการ",
                    "วันที่เลิกกิจการ": None,
                }
            ],
        }

        def side_effect(url, params=None, headers=None, auth=None):
            if url.endswith("/download/commerce_registry.csv"):
                raise RuntimeError("HTTP Error 500 จาก CSV")
            if url.endswith("/api/search"):
                p = (params or {}).get("page", 1)
                return _mock_json_resp(page1 if p == 1 else page2)
            if url.endswith("/download/holidays.csv"):
                return _mock_bytes_resp(hol_bytes)
            raise AssertionError(f"Unexpected URL: {url}")

        mock_get.side_effect = side_effect
        report, src = services.get_registry_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src, "api")
        self.assertEqual(report.data_quality.establishment_source, "search_api_json")
        self.assertEqual(len(report.establishments), 2)
        self.assertTrue(
            any(i.issue_type == "source_fallback_search_api" for i in report.data_quality.issues)
        )

    @patch("apps.registry.services.time.sleep", return_value=None)
    @patch("apps.registry.services.http_client.get")
    def test_degraded_refresh_and_secret_redaction_preserve_sqlite_db(self, mock_get, _sleep):
        # First populate full DB (4 Ubon establishments, 5 holidays)
        full_csv = _make_cp874_csv(_sample_csv_rows())
        full_hol = _make_holidays_csv()

        def ok_effect(url, params=None, headers=None, auth=None):
            if url.endswith("/download/commerce_registry.csv"):
                return _mock_bytes_resp(full_csv)
            return _mock_bytes_resp(full_hol)

        mock_get.side_effect = ok_effect
        services.get_registry_ubon_data(year=2025, force_refresh=True)

        # Case A: Partial degraded response on refresh (only 1 establishment instead of 4)
        partial_csv = _make_cp874_csv([_sample_csv_rows()[1]])

        def partial_effect(url, params=None, headers=None, auth=None):
            if url.endswith("/download/commerce_registry.csv"):
                return _mock_bytes_resp(partial_csv)
            return _mock_bytes_resp(full_hol)

        mock_get.side_effect = partial_effect
        fallback_rep, src = services.get_registry_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src, "database")
        self.assertEqual(len(fallback_rep.establishments), 4)
        self.assertIsNotNone(fallback_rep.upstream_warning)
        self.assertEqual(RegistryEstablishment.objects.count(), 4)

        # Case B: Total upstream failure leaking X_API_Key and client_secret in error string
        leaked_err = (
            f"HTTP Error 503 key={settings.X_API_Key} "
            f"secret={settings.client_secret} Authorization: Bearer supersecret123"
        )
        mock_get.side_effect = RuntimeError(leaked_err)
        fallback_rep2, src2 = services.get_registry_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src2, "database")
        self.assertNotIn(settings.X_API_Key, fallback_rep2.upstream_warning or "")
        self.assertNotIn(settings.client_secret, fallback_rep2.upstream_warning or "")
        self.assertNotIn("supersecret123", fallback_rep2.upstream_warning or "")

    @patch("apps.registry.services.time.sleep", return_value=None)
    @patch("apps.registry.services.http_client.get")
    def test_search_api_pagination_truncation_and_max_pages_guard(self, mock_get, _sleep):
        # 1) Exceeds MAX_SEARCH_PAGES -> raises RuntimeError when DB is empty
        def overflow_pages(url, params=None, headers=None, auth=None):
            if url.endswith("/download/commerce_registry.csv"):
                raise RuntimeError("HTTP Error 500")
            if url.endswith("/api/search"):
                return _mock_json_resp(
                    {
                        "ผลลัพธ์ทั้งหมด": 99999,
                        "หน้า": 1,
                        "จำนวนต่อหน้า": 100,
                        "ข้อมูล": [],
                    }
                )
            return _mock_bytes_resp(_make_holidays_csv())

        mock_get.side_effect = overflow_pages
        with self.assertRaises(RuntimeError) as ctx:
            services.get_registry_ubon_data(year=2025, force_refresh=True)
        self.assertIn("เกินเพดาน", str(ctx.exception))

        # 2) Truncated items (< ผลลัพธ์ทั้งหมด) -> raises RuntimeError when DB is empty
        def truncated_items(url, params=None, headers=None, auth=None):
            if url.endswith("/download/commerce_registry.csv"):
                raise RuntimeError("HTTP Error 500")
            if url.endswith("/api/search"):
                p = (params or {}).get("page", 1)
                if p == 1:
                    return _mock_json_resp(
                        {
                            "ผลลัพธ์ทั้งหมด": 2,
                            "หน้า": 1,
                            "จำนวนต่อหน้า": 1,
                            "ข้อมูล": [
                                {
                                    "ลำดับ": 97,
                                    "เลขทะเบียนนิติบุคคล": "3467044711998",
                                    "เลขสาขา": None,
                                    "ประเภทผู้ประกอบการ": "บุคคลธรรมดา",
                                    "ชื่อผู้ประกอบการ": None,
                                    "ชื่อร้าน": "ครัวริมมูล",
                                    "รหัสประเภทธุรกิจ": "56101",
                                    "ประเภทธุรกิจ": "ร้านอาหาร",
                                    "ที่ตั้ง": "เลขที่ 1 ต.วารินชำราบ อ.วารินชำราบ จ.อุบลราชธานี",
                                    "จังหวัด": "อุบลราชธานี",
                                    "ละติจูด": 15.18971,
                                    "ลองจิจูด": 104.851762,
                                    "วันที่จดทะเบียน": "06/07/2564",
                                    "สถานะ": "ยังดำเนินกิจการ",
                                    "วันที่เลิกกิจการ": None,
                                }
                            ],
                        }
                    )
                return _mock_json_resp({"ผลลัพธ์ทั้งหมด": 2, "หน้า": 2, "จำนวนต่อหน้า": 1, "ข้อมูล": []})
            return _mock_bytes_resp(_make_holidays_csv())

        mock_get.side_effect = truncated_items
        with self.assertRaises(RuntimeError) as ctx2:
            services.get_registry_ubon_data(year=2025, force_refresh=True)
        self.assertIn("ได้ไม่ครบ", str(ctx2.exception))

        # 3) Malformed จำนวนต่อหน้า = 0 or False -> must reject instead of coercing to 100
        for bad_per_page in (0, False):
            def zero_per_page(url, params=None, headers=None, auth=None, _bp=bad_per_page):
                if url.endswith("/download/commerce_registry.csv"):
                    raise RuntimeError("HTTP Error 500")
                if url.endswith("/api/search"):
                    return _mock_json_resp(
                        {
                            "ผลลัพธ์ทั้งหมด": 1,
                            "หน้า": 1,
                            "จำนวนต่อหน้า": _bp,
                            "ข้อมูล": [],
                        }
                    )
                return _mock_bytes_resp(_make_holidays_csv())

            mock_get.side_effect = zero_per_page
            with self.assertRaises(RuntimeError) as ctx3:
                services.get_registry_ubon_data(year=2025, force_refresh=True)
            self.assertIn("ข้อมูลเมตาการแบ่งหน้า", str(ctx3.exception))

    @patch("apps.registry.services.time.sleep", return_value=None)
    @patch("apps.registry.services.http_client.get")
    def test_host_timeout_skips_redundant_search_api_failover(self, mock_get, _sleep):
        # Populate SQLite first
        full_csv = _make_cp874_csv(_sample_csv_rows())
        full_hol = _make_holidays_csv()
        mock_get.side_effect = lambda url, **kw: (
            _mock_bytes_resp(full_csv)
            if url.endswith("/download/commerce_registry.csv")
            else _mock_bytes_resp(full_hol)
        )
        services.get_registry_ubon_data(year=2025, force_refresh=True)

        called_urls: list[str] = []

        def host_down(url, params=None, headers=None, auth=None):
            called_urls.append(url)
            raise RuntimeError(f"Request timeout ไปยัง {url}: ใช้เวลาเกิน 10.0 วินาที")

        mock_get.side_effect = host_down
        rep, src = services.get_registry_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src, "database")
        self.assertFalse(any(u.endswith("/api/search") for u in called_urls))


# ---------------------------------------------------------------------------
# Task 3: View & Dashboard UI Tests (/registry/)
# ---------------------------------------------------------------------------
from datetime import datetime, timezone  # noqa: E402

from django.urls import reverse  # noqa: E402


def _sample_registry_report() -> RegistryUbonReportResponse:
    ests, n_count, e_issues = parsers.parse_registry_csv_bytes(
        _make_cp874_csv(_sample_csv_rows())
    )
    hols, h_all, h_issues = parsers.parse_holidays_csv_bytes(
        _make_holidays_csv(), year=2025
    )
    quality = parsers.build_quality(
        establishments=ests,
        holidays=hols,
        issues=e_issues + h_issues,
        establishment_source="csv_cp874",
        nationwide_csv_rows=n_count,
        holiday_total_rows_all_years=h_all,
    )
    return RegistryUbonReportResponse(
        province="อุบลราชธานี",
        holiday_year=2025,
        establishments=ests,
        holidays=hols,
        data_quality=quality,
        synced_at=datetime(2026, 12, 8, 10, 30, tzinfo=timezone.utc),
    )


class RegistryViewTests(TestCase):
    @patch("apps.registry.views.services.get_registry_ubon_data")
    def test_registry_dashboard_renders_sidebar_kpis_and_separates_closed_and_events(
        self, mock_get_data
    ):
        mock_get_data.return_value = (_sample_registry_report(), "database")
        resp = self.client.get(reverse("registry"))
        self.assertEqual(resp.status_code, 200)
        mock_get_data.assert_called_once_with(year=2025, force_refresh=False)

        html = resp.content.decode("utf-8")
        self.assertIn("ทะเบียนพาณิชย์และวันหยุด", html)
        self.assertIn("EDA ไฮเปอร์ อุบลราชธานี 1", html)
        self.assertIn("00082", html)
        self.assertIn(
            "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
            html,
        )
        self.assertNotIn("tile.openstreetmap.org", html)

        stats = resp.context["stats"]
        self.assertEqual(stats["total_establishments"], 4)
        self.assertEqual(stats["active_establishments"], 3)
        self.assertEqual(stats["closed_establishments"], 1)
        self.assertAlmostEqual(stats["retention_pct"], 75.0)
        self.assertEqual(stats["active_hypermarkets"], 1)
        self.assertEqual(stats["official_holiday_dates"], 3)
        self.assertEqual(stats["shopping_event_rows"], 1)
        self.assertEqual(stats["observance_rows"], 1)
        self.assertEqual(stats["overlapping_holiday_dates_count"], 1)

        self.assertEqual(len(resp.context["establishments_payload"]), 4)
        self.assertEqual(len(resp.context["holidays_payload"]), 5)
        self.assertIn("tsic_breakdown", resp.context["charts_payload"])
        self.assertIn("holiday_monthly", resp.context["charts_payload"])

    @patch("apps.registry.views.services.get_registry_ubon_data")
    def test_registry_view_refresh_query_param_and_error_redaction(self, mock_get_data):
        mock_get_data.return_value = (_sample_registry_report(), "api")
        resp_refresh = self.client.get(reverse("registry") + "?refresh=1")
        self.assertEqual(resp_refresh.status_code, 200)
        mock_get_data.assert_called_once_with(year=2025, force_refresh=True)

        mock_get_data.reset_mock()
        mock_get_data.side_effect = RuntimeError(
            f"Upstream down key={settings.X_API_Key} "
            f"secret={settings.client_secret} Bearer secret_tok_999"
        )
        resp_err = self.client.get(reverse("registry"))
        self.assertEqual(resp_err.status_code, 200)
        self.assertEqual(resp_err.context["data_from"], "error")
        err_html = resp_err.content.decode("utf-8")
        self.assertNotIn(settings.X_API_Key, err_html)
        self.assertNotIn(settings.client_secret, err_html)
        self.assertNotIn("secret_tok_999", err_html)
