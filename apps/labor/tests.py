from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import TestCase

# ป้องกันไม่ให้ config.urls -> apps.realestate.views ยิง HTTP จริงตอน Django รัน system check ก่อนเริ่ม TestCase
cache.add("realestate:listings:v2", [], timeout=300)

from core.schemas import LaborApiResponse
from apps.labor.models import LaborCompany, LaborSyncMeta, LaborWorker


class LaborModelTests(TestCase):
    def test_create_company_with_null_registration_and_cascade_workers(self):
        comp = LaborCompany.objects.create(
            company_id=101,
            registration_no=None,
            company_name_th="บริษัท อุบลตัวอย่าง จำกัด",
            industry_th="การผลิต",
            tsic_section="C",
            province_name_th="อุบลราชธานี",
            latitude=15.2287,
            longitude=104.8564,
            employees=50,
            work_days="จันทร์-ศุกร์",
            shifts=["08:00–17:00"],
            founded_date="2020-01-15",
        )
        LaborWorker.objects.create(
            worker_id=469,
            company=comp,
            person_key="05f11d93516a83ce",
            sex="ชาย",
            birth_year=1990,
            education="ปริญญาตรี",
            shift_start="08:00",
            monthly_salary=52000.0,
            commute_mode="รถยนต์ส่วนตัว",
            home_lat=15.11,
            home_lon=104.89,
            home_province="อุบลราชธานี",
            sample_weight=10.0,
        )
        meta = LaborSyncMeta.objects.create(
            province="อุบลราชธานี",
            total_companies=1,
            total_sampled_workers=1,
        )
        self.assertIsNone(comp.registration_no)
        self.assertEqual(comp.workers.count(), 1)
        self.assertIsNotNone(meta.synced_at)

        # ทดสอบว่า LaborApiResponse รองรับฟิลด์ synced_at และ upstream_warning
        schema_obj = LaborApiResponse(total=0, offset=0, limit=50, companies=[])
        self.assertIsNone(schema_obj.synced_at)
        self.assertIsNone(schema_obj.upstream_warning)

        # ทดสอบ Cascade Delete เมื่อลบบริษัท
        comp.delete()
        self.assertEqual(LaborWorker.objects.count(), 0)

    def test_unique_company_and_worker_ids(self):
        comp = LaborCompany.objects.create(
            company_id=101,
            registration_no="0113190842817",
            company_name_th="บริษัท A",
            industry_th="การค้า",
            tsic_section="G",
            province_name_th="อุบลราชธานี",
            latitude=15.22,
            longitude=104.85,
            employees=10,
            work_days="จันทร์-เสาร์",
            shifts=["08:00–17:00"],
            founded_date="2019-05-01",
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                LaborCompany.objects.create(
                    company_id=101,
                    registration_no=None,
                    company_name_th="บริษัท ซ้ำ",
                    industry_th="การค้า",
                    tsic_section="G",
                    province_name_th="อุบลราชธานี",
                    latitude=15.22,
                    longitude=104.85,
                    employees=10,
                    work_days="จันทร์-เสาร์",
                    shifts=[],
                    founded_date="2019-05-01",
                )

        LaborWorker.objects.create(
            worker_id=501,
            company=comp,
            person_key="pk_501",
            sex="ชาย",
            birth_year=1992,
            education="ปวส.",
            shift_start="08:00",
            monthly_salary=35000.0,
            commute_mode="รถยนต์ส่วนตัว",
            home_lat=15.20,
            home_lon=104.86,
            home_province="อุบลราชธานี",
            sample_weight=5.0,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                LaborWorker.objects.create(
                    worker_id=501,
                    company=comp,
                    person_key="pk_dup",
                    sex="หญิง",
                    birth_year=1995,
                    education="ปริญญาตรี",
                    shift_start="09:00",
                    monthly_salary=40000.0,
                    commute_mode="รถยนต์ส่วนตัว",
                    home_lat=15.21,
                    home_lon=104.87,
                    home_province="อุบลราชธานี",
                    sample_weight=3.0,
                )


from unittest.mock import MagicMock, patch

from core.settings import settings
from apps.labor.services import get_labor_companies


def _company_dict(
    company_id: int,
    name: str = "บริษัท A",
    reg_no: str | None = "0113190842817",
    workers: list[dict] | None = None,
) -> dict:
    return {
        "company_id": company_id,
        "registration_no": reg_no,
        "company_name_th": name,
        "industry_th": "การผลิต",
        "tsic_section": "C",
        "province_name_th": "อุบลราชธานี",
        "location": {"lat": 15.2287, "lon": 104.8564},
        "employees": 40,
        "work_days": "จันทร์-ศุกร์",
        "shifts": ["08:00–17:00"],
        "founded_date": "2020-01-15",
        "workers": workers if workers is not None else [],
    }


def _worker_dict(worker_id: int, salary: float = 52000.0, weight: float = 10.0) -> dict:
    return {
        "worker_id": worker_id,
        "person_key": f"pk_{worker_id}",
        "sex": "ชาย",
        "birth_year": 1990,
        "education": "ปริญญาตรี",
        "shift_start": "08:00",
        "monthly_salary": salary,
        "commute_mode": "รถยนต์ส่วนตัว",
        "home": {"lat": 15.11, "lon": 104.89, "province": "อุบลราชธานี"},
        "sample_weight": weight,
    }


def _json_response(payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.status_code = 200
    resp.headers = {"content-type": "application/json"}
    resp.json.return_value = payload
    return resp


class LaborServiceTests(TestCase):
    def setUp(self):
        cache.clear()
        cache.add("realestate:listings:v2", [], timeout=300)

    @patch("apps.labor.services.http_client.get")
    def test_auto_paginates_persists_null_reg_and_caches(self, mock_get):
        # จำลอง API แบ่งเป็น 2 หน้า (หน้าแรกคืน 1 บริษัทแต่ total=2)
        page1 = {
            "total": 2,
            "offset": 0,
            "limit": 1,
            "companies": [
                _company_dict(101, name="บริษัท 1", reg_no=None, workers=[_worker_dict(1, 52000.0, 10.0)])
            ],
        }
        page2 = {
            "total": 2,
            "offset": 1,
            "limit": 1,
            "companies": [
                _company_dict(102, name="บริษัท 2", reg_no="0551362399083", workers=[_worker_dict(2, 28000.0, 5.0)])
            ],
        }
        mock_get.side_effect = [_json_response(page1), _json_response(page2)]

        report1, src1 = get_labor_companies(province="อุบลราชธานี", force_refresh=True)
        self.assertEqual(src1, "api")
        self.assertEqual(mock_get.call_count, 2)
        expected_url = f"{settings.service_labor.rstrip('/')}/api/companies"
        mock_get.assert_any_call(
            expected_url,
            params={"province": "อุบลราชธานี", "offset": 0, "limit": 50},
            auth=(settings.X_API_Key, settings.client_secret),
        )
        mock_get.assert_any_call(
            expected_url,
            params={"province": "อุบลราชธานี", "offset": 1, "limit": 50},
            auth=(settings.X_API_Key, settings.client_secret),
        )
        self.assertEqual(report1.total, 2)
        self.assertEqual(len(report1.companies), 2)
        self.assertIsNone(report1.companies[0].registration_no)
        self.assertIsNotNone(report1.synced_at)

        # ตรวจว่าเซฟลง DB ทั้งบริษัทและลูกจ้างครบ
        self.assertEqual(LaborCompany.objects.filter(province_name_th="อุบลราชธานี").count(), 2)
        self.assertEqual(LaborWorker.objects.count(), 2)
        self.assertIsNone(LaborCompany.objects.get(company_id=101).registration_no)

        # เรียกซ้ำต้องได้จาก cache โดยไม่ยิง HTTP เพิ่ม
        report2, src2 = get_labor_companies(province="อุบลราชธานี")
        self.assertEqual(src2, "cache")
        self.assertEqual(len(report2.companies), 2)
        self.assertEqual(mock_get.call_count, 2)

    @patch("apps.labor.services.http_client.get")
    def test_resync_removes_stale_companies_and_workers_while_keeping_other_provinces(self, mock_get):
        other_prov = LaborCompany.objects.create(
            company_id=999,
            registration_no=None,
            company_name_th="บริษัท ศรีสะเกษ",
            industry_th="การค้า",
            tsic_section="G",
            province_name_th="ศรีสะเกษ",
            latitude=15.11,
            longitude=104.32,
            employees=15,
            work_days="จันทร์-ศุกร์",
            shifts=[],
            founded_date="2021-01-01",
        )
        stale_ubon = LaborCompany.objects.create(
            company_id=888,
            registration_no=None,
            company_name_th="บริษัท เก่าอุบล",
            industry_th="การค้า",
            tsic_section="G",
            province_name_th="อุบลราชธานี",
            latitude=15.22,
            longitude=104.85,
            employees=10,
            work_days="จันทร์-ศุกร์",
            shifts=[],
            founded_date="2020-01-01",
        )
        LaborWorker.objects.create(
            worker_id=8881,
            company=stale_ubon,
            person_key="pk_stale",
            sex="หญิง",
            birth_year=1995,
            education="ม.6",
            shift_start="08:00",
            monthly_salary=18000.0,
            commute_mode="จักรยานยนต์",
            home_lat=15.22,
            home_lon=104.85,
            home_province="อุบลราชธานี",
            sample_weight=4.0,
        )

        payload = {
            "total": 1,
            "offset": 0,
            "limit": 50,
            "companies": [
                _company_dict(101, name="บริษัท ใหม่", reg_no=None, workers=[_worker_dict(1011)])
            ],
        }
        mock_get.return_value = _json_response(payload)

        get_labor_companies(province="อุบลราชธานี", force_refresh=True)
        self.assertFalse(LaborCompany.objects.filter(company_id=888).exists())
        self.assertFalse(LaborWorker.objects.filter(worker_id=8881).exists())
        self.assertTrue(LaborCompany.objects.filter(company_id=other_prov.company_id).exists())
        self.assertEqual(LaborWorker.objects.filter(worker_id=1011).count(), 1)

    @patch("apps.labor.services.http_client.get")
    def test_api_failure_falls_back_to_db_and_redacts_secrets(self, mock_get):
        payload = {
            "total": 1,
            "offset": 0,
            "limit": 50,
            "companies": [
                _company_dict(101, name="บริษัท สำรอง", reg_no=None, workers=[_worker_dict(1011)])
            ],
        }
        mock_get.return_value = _json_response(payload)
        get_labor_companies(province="อุบลราชธานี", force_refresh=True)

        mock_get.side_effect = RuntimeError(
            f"Auth failed user={settings.X_API_Key} secret={settings.client_secret}"
        )
        fallback_report, src = get_labor_companies(province="อุบลราชธานี", force_refresh=True)
        self.assertEqual(src, "database")
        self.assertEqual(len(fallback_report.companies), 1)
        self.assertIsNone(fallback_report.companies[0].registration_no)
        self.assertEqual(len(fallback_report.companies[0].workers), 1)
        self.assertNotIn(settings.X_API_Key, fallback_report.upstream_warning or "")
        self.assertNotIn(settings.client_secret, fallback_report.upstream_warning or "")
        self.assertIn("[REDACTED]", fallback_report.upstream_warning or "")

    @patch("apps.labor.services.http_client.get")
    def test_api_failure_with_empty_db_raises_runtime_error(self, mock_get):
        mock_get.side_effect = RuntimeError("Labor service unavailable")
        with self.assertRaises(RuntimeError):
            get_labor_companies(province="อุบลราชธานี", force_refresh=True)


from datetime import datetime, timezone
from django.db import OperationalError
from django.urls import reverse


class LaborViewTests(TestCase):
    def setUp(self):
        cache.clear()
        cache.add("realestate:listings:v2", [], timeout=300)

    def _sample_labor_response(self, warning: str | None = None) -> LaborApiResponse:
        return LaborApiResponse.model_validate(
            {
                "total": 1,
                "offset": 0,
                "limit": 50,
                "companies": [_company_dict(101, reg_no=None, workers=[_worker_dict(1)])],
                "synced_at": datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc),
                "upstream_warning": warning,
            }
        )

    @patch("apps.labor.views.services.get_labor_companies")
    def test_labor_view_renders_and_supports_refresh_and_warning(self, mock_svc):
        warn = "ดึงข้อมูลสดจาก API ไม่สำเร็จ — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
        mock_svc.return_value = (self._sample_labor_response(warning=warn), "database")

        resp = self.client.get(reverse("labor") + "?refresh=1")
        self.assertEqual(resp.status_code, 200)
        mock_svc.assert_called_once_with(province="อุบลราชธานี", force_refresh=True)
        html = resp.content.decode("utf-8")
        self.assertIn("สำรองจากฐานข้อมูล", html)
        self.assertIn(warn, html)
        self.assertIn("ซิงค์ล่าสุด:", html)
        self.assertNotIn(settings.X_API_Key, html)
        self.assertNotIn(settings.client_secret, html)

    @patch("apps.labor.views.services.get_labor_companies")
    def test_labor_view_handles_runtime_and_db_errors_without_500(self, mock_svc):
        mock_svc.side_effect = OperationalError(
            f"database is locked secret={settings.client_secret}"
        )
        resp = self.client.get(reverse("labor"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["data_from"], "error")
        html = resp.content.decode("utf-8")
        self.assertIn("database is locked", html)
        self.assertNotIn(settings.client_secret, html)

    @patch("apps.labor.services.http_client.get")
    def test_truncated_pagination_and_malformed_response_fall_back_without_wiping_db(self, mock_get):
        good_payload = {
            "total": 1,
            "offset": 0,
            "limit": 50,
            "companies": [
                _company_dict(
                    101,
                    name="บริษัท สมบูรณ์",
                    workers=[_worker_dict(1), _worker_dict(2)],
                )
            ],
        }
        # ซิงค์รอบแรกมีลูกจ้าง 2 คน
        mock_get.return_value = _json_response(good_payload)
        get_labor_companies(province="อุบลราชธานี", force_refresh=True)
        self.assertEqual(LaborWorker.objects.count(), 2)

        # ซิงค์รอบสองบริษัทเดิมเหลือลูกจ้าง 1 คน -> คนที่หายต้องถูกลบ
        updated_payload = {
            "total": 1,
            "offset": 0,
            "limit": 50,
            "companies": [
                _company_dict(101, name="บริษัท สมบูรณ์", workers=[_worker_dict(1)])
            ],
        }
        mock_get.return_value = _json_response(updated_payload)
        get_labor_companies(province="อุบลราชธานี", force_refresh=True)
        self.assertEqual(LaborWorker.objects.count(), 1)

        # กรณี API แจ้ง total=3 แต่คืน companies=[] ก่อนครบ -> ต้องไม่ล้าง DB และต้อง fallback
        truncated_payload = {"total": 3, "offset": 0, "limit": 50, "companies": []}
        mock_get.return_value = _json_response(truncated_payload)
        fb1, src1 = get_labor_companies(province="อุบลราชธานี", force_refresh=True)
        self.assertEqual(src1, "database")
        self.assertEqual(len(fb1.companies), 1)
        self.assertEqual(LaborCompany.objects.count(), 1)

        # กรณี JSON ผิด Schema -> fallback สะอาดไม่มี URL debug ของ Pydantic
        bad_schema_payload = {"total": "not-an-int", "companies": "bad"}
        mock_get.return_value = _json_response(bad_schema_payload)
        fb2, src2 = get_labor_companies(province="อุบลราชธานี", force_refresh=True)
        self.assertEqual(src2, "database")
        self.assertNotIn("errors.pydantic.dev", fb2.upstream_warning or "")

    @patch("apps.labor.views.services.get_labor_companies")
    def test_default_labor_view_uses_cache_without_force_refresh(self, mock_svc):
        mock_svc.return_value = (
            LaborApiResponse(
                total=1,
                offset=0,
                limit=50,
                companies=[_company_dict(101, workers=[_worker_dict(1)])],
            ),
            "api",
        )
        resp = self.client.get(reverse("labor"))
        self.assertEqual(resp.status_code, 200)
        mock_svc.assert_called_once_with(province="อุบลราชธานี", force_refresh=False)
        self.assertIn("สดจาก API", resp.content.decode("utf-8"))
