from datetime import datetime, timezone
from django.db import IntegrityError, transaction
from django.test import TestCase
from pydantic import ValidationError

from core.schemas import (
    PosCustomerRecord,
    PosProductRecord,
    PosStoreRecord,
    PosTransactionRecord,
    PosUbonReportResponse,
    RegistryEstablishmentRecord,
    RegistryUbonReportResponse,
)
from apps.pos.models import (
    PosCustomer,
    PosProduct,
    PosStore,
    PosSyncMeta,
    PosTransaction,
)


class PosSchemaAndModelTests(TestCase):
    def test_schemas_and_models_support_nullable_fields_and_uniqueness(self):
        store_rec = PosStoreRecord(
            store_code="S3401",
            store_name="ไฮเปอร์มาร์เก็ต อุบลราชธานี 1",
            store_type="hyper",
            province_code="34",
            size_sqm=12300.0,
            open_date="2017-11-06",
            registry_branch_no=None,
        )
        prod_rec = PosProductRecord(
            sku="MEA-011",
            product_name="เนื้อวัวนำเข้า",
            category="meat_seafood",
            unit_price=467.0,
            unit_cost=350.0,
        )
        cust_rec = PosCustomerRecord(
            customer_id="C-000013",
            gender="F",
            birth_year=1993,
            province_code="34",
            signup_date="2024-03-09",
            member_tier="gold",
            monthly_income=48000.0,
            village_code="34150201",
        )
        txn_rec = PosTransactionRecord(
            txn_id=200081,
            txn_time="2025-12-31T20:54:47+07:00",
            store_code="S3401",
            customer_id=None,
            channel="in_store",
            payment_method="qr_promptpay",
            basket_size=6,
            total_amount=369.0,
        )
        report = PosUbonReportResponse(
            stores=[store_rec],
            products=[prod_rec],
            customers=[cust_rec],
            transactions=[txn_rec],
        )
        self.assertEqual(report.province_code, "34")
        self.assertIsNotNone(report.transactions[0].txn_time.tzinfo)

        with self.assertRaises(ValidationError):
            PosProductRecord(
                sku="BAD-1",
                product_name="ราคาติดลบ",
                category="snacks",
                unit_price=-5.0,
                unit_cost=1.0,
            )

        # ทดสอบ ORM Models และ Uniqueness
        PosStore.objects.create(**store_rec.model_dump())
        PosProduct.objects.create(**prod_rec.model_dump())
        PosCustomer.objects.create(**cust_rec.model_dump())
        PosTransaction.objects.create(**txn_rec.model_dump())
        meta = PosSyncMeta.objects.create(
            province_code="34",
            year=2025,
            store_count=1,
            product_count=1,
            customer_count=1,
            transaction_count=1,
        )
        self.assertIsNotNone(meta.synced_at)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PosTransaction.objects.create(**txn_rec.model_dump())


from unittest.mock import MagicMock, patch
from django.core.cache import cache

from core.settings import settings
from apps.pos.services import get_pos_ubon_data


def _mock_json_resp(payload: dict) -> MagicMock:
    r = MagicMock()
    r.status_code = 200
    r.headers = {"content-type": "application/json"}
    r.json.return_value = payload
    return r


class PosServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    def _build_full_sync_side_effect(self):
        stores_resp = _mock_json_resp(
            {
                "data": [
                    {
                        "store_code": "S1001",
                        "store_name": "สาขากรุงเทพ",
                        "store_type": "super",
                        "province_code": "10",
                        "size_sqm": 2200,
                        "open_date": "2016-05-30",
                        "registry_branch_no": "00074",
                    },
                    {
                        "store_code": "S3401",
                        "store_name": "ไฮเปอร์มาร์เก็ต อุบลราชธานี 1",
                        "store_type": "hyper",
                        "province_code": "34",
                        "size_sqm": 12300,
                        "open_date": "2017-11-06",
                        "registry_branch_no": "00082",
                    },
                ]
            }
        )
        products_resp = _mock_json_resp(
            {
                "data": [
                    {
                        "sku": "MEA-011",
                        "product_name": "เนื้อวัว",
                        "category": "meat_seafood",
                        "unit_price": 467.0,
                        "unit_cost": 350.0,
                    }
                ]
            }
        )
        cust_p1 = _mock_json_resp(
            {
                "data": [
                    {
                        "customer_id": "C-000001",
                        "gender": "M",
                        "birth_year": 1976,
                        "province_code": "10",
                        "signup_date": "2024-12-24",
                        "member_tier": "silver",
                        "monthly_income": 20000.0,
                        "village_code": "10470201",
                    },
                    {
                        "customer_id": "C-000013",
                        "gender": "F",
                        "birth_year": 1993,
                        "province_code": "34",
                        "signup_date": "2024-03-09",
                        "member_tier": "gold",
                        "monthly_income": 45000.0,
                        "village_code": "34150201",
                    },
                ],
                "next_cursor": "CUR_P2",
            }
        )
        cust_p2 = _mock_json_resp(
            {
                "data": [
                    {
                        "customer_id": "C-000099",
                        "gender": "M",
                        "birth_year": 1988,
                        "province_code": "34",
                        "signup_date": "2024-06-01",
                        "member_tier": "standard",
                        "monthly_income": 28000.0,
                        "village_code": "34010401",
                    }
                ],
                "next_cursor": None,
            }
        )
        # 12 เดือนของปี 2025 (เฉพาะเดือน 1 และ 12 มีใบเสร็จ ที่เหลือว่าง)
        tx_months = []
        for m in range(1, 13):
            if m == 1:
                tx_months.append(
                    _mock_json_resp(
                        {
                            "data": [
                                {
                                    "txn_id": 92200,
                                    "txn_time": "2025-01-01T09:48:46+07:00",
                                    "store_code": "S3401",
                                    "customer_id": "C-000013",
                                    "channel": "in_store",
                                    "payment_method": "credit_card",
                                    "basket_size": 8,
                                    "total_amount": 960.04,
                                }
                            ],
                            "next_cursor": None,
                        }
                    )
                )
            elif m == 12:
                tx_months.append(
                    _mock_json_resp(
                        {
                            "data": [
                                {
                                    "txn_id": 200081,
                                    "txn_time": "2025-12-31T20:54:47+07:00",
                                    "store_code": "S3401",
                                    "customer_id": None,
                                    "channel": "in_store",
                                    "payment_method": "qr_promptpay",
                                    "basket_size": 6,
                                    "total_amount": 369.0,
                                }
                            ],
                            "next_cursor": None,
                        }
                    )
                )
            else:
                tx_months.append(_mock_json_resp({"data": [], "next_cursor": None}))

        return [stores_resp, products_resp, cust_p1, cust_p2] + tx_months

    @patch("apps.pos.services.time.sleep", return_value=None)
    @patch("apps.pos.services.http_client.get")
    def test_full_sync_filters_ubon_persists_bulk_and_loads_fast_from_db(
        self, mock_get, _mock_sleep
    ):
        mock_get.side_effect = self._build_full_sync_side_effect()

        report1, src1 = get_pos_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src1, "api")
        self.assertEqual(len(report1.stores), 1)
        self.assertEqual(report1.stores[0].store_code, "S3401")
        self.assertEqual(len(report1.products), 1)
        self.assertEqual(len(report1.customers), 2)
        self.assertEqual(len(report1.transactions), 2)
        self.assertIsNotNone(report1.synced_at)

        # ตรวจใน SQLite ว่าคัดเฉพาะสาขา/สมาชิกอุบล (province_code='34')
        self.assertEqual(PosStore.objects.count(), 1)
        self.assertEqual(PosCustomer.objects.count(), 2)
        self.assertEqual(PosTransaction.objects.count(), 2)

        # รอบ 2 ได้จาก RAM cache
        _, src2 = get_pos_ubon_data(year=2025)
        self.assertEqual(src2, "cache")
        self.assertEqual(mock_get.call_count, 16)

        # ล้าง RAM cache แต่ใน SQLite มีข้อมูลแล้ว -> force_refresh=False ต้องโหลดจาก DB ทันทีโดยไม่ยิง HTTP ซ้ำ!
        cache.clear()
        report3, src3 = get_pos_ubon_data(year=2025, force_refresh=False)
        self.assertEqual(src3, "database")
        self.assertIsNone(report3.upstream_warning)
        self.assertEqual(len(report3.customers), 2)
        self.assertEqual(mock_get.call_count, 16)

    @patch("apps.pos.services.time.sleep", return_value=None)
    @patch("apps.pos.services.http_client.get")
    def test_retries_on_429_and_guards_duplicate_cursor(self, mock_get, mock_sleep):
        effects = self._build_full_sync_side_effect()
        # แทรก HTTP Error 429 ก่อนดึง /v1/products 1 ครั้ง -> ต้อง retry ผ่านสำเร็จ
        effects.insert(1, RuntimeError("HTTP Error 429 จาก https://sim-pos: rate limit"))
        # เปลี่ยน cust_p2 ให้ส่ง next_cursor เดิมซ้ำ ("CUR_P2") -> ต้องหยุดลูปไม่ค้าง
        effects[4] = _mock_json_resp(
            {
                "data": [
                    {
                        "customer_id": "C-000099",
                        "gender": "M",
                        "birth_year": 1988,
                        "province_code": "34",
                        "signup_date": "2024-06-01",
                        "member_tier": "standard",
                        "monthly_income": 28000.0,
                        "village_code": "34010401",
                    }
                ],
                "next_cursor": "CUR_P2",
            }
        )
        mock_get.side_effect = effects

        report, src = get_pos_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src, "api")
        self.assertEqual(len(report.customers), 2)
        mock_sleep.assert_called()

    @patch("apps.pos.services.time.sleep", return_value=None)
    @patch("apps.pos.services.http_client.get")
    def test_force_refresh_failure_preserves_db_and_redacts_api_key(
        self, mock_get, _mock_sleep
    ):
        mock_get.side_effect = self._build_full_sync_side_effect()
        get_pos_ubon_data(year=2025, force_refresh=True)

        mock_get.side_effect = RuntimeError(
            f"HTTP Error 503 key={settings.X_API_Key}"
        )
        fb, src = get_pos_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src, "database")
        self.assertEqual(len(fb.customers), 2)
        self.assertNotIn(settings.X_API_Key, fb.upstream_warning or "")
        self.assertIn("[REDACTED]", fb.upstream_warning or "")

    @patch("apps.pos.services.time.sleep", return_value=None)
    @patch("apps.pos.services.http_client.get")
    def test_empty_db_and_api_failure_raises_runtime_error(self, mock_get, _mock_sleep):
        mock_get.side_effect = RuntimeError("Network error")
        with self.assertRaises(RuntimeError):
            get_pos_ubon_data(year=2025, force_refresh=True)

    @patch("apps.pos.services.time.sleep", return_value=None)
    @patch("apps.pos.services.http_client.get")
    def test_malformed_cursor_data_rejected_and_db_load_preserves_thai_timezone(
        self, mock_get, _mock_sleep
    ):
        effects = self._build_full_sync_side_effect()
        # เพิ่มใบเสร็จช่วงรอยต่อเที่ยงคืนเวลาไทย (02:00+07:00 ของ 1 ม.ค. 2025 = 19:00Z ของ 31 ธ.ค. 2024)
        effects[4] = _mock_json_resp(
            {
                "data": [
                    {
                        "txn_id": 90001,
                        "txn_time": "2025-01-01T02:15:00+07:00",
                        "store_code": "S3401",
                        "customer_id": "C-999999",  # สมาชิกต่างจังหวัด
                        "channel": "in_store",
                        "payment_method": "cash",
                        "basket_size": 2,
                        "total_amount": 150.0,
                    }
                ],
                "next_cursor": None,
            }
        )
        mock_get.side_effect = effects
        get_pos_ubon_data(year=2025, force_refresh=True)

        # โหลดกลับจาก SQLite ต้องยังคงเป็นเวลาไทย (+07:00, hour == 2 ไม่เลื่อนเป็น 19 UTC!)
        cache.clear()
        db_rep, db_src = get_pos_ubon_data(year=2025, force_refresh=False)
        self.assertEqual(db_src, "database")
        tx_90001 = [t for t in db_rep.transactions if t.txn_id == 90001][0]
        self.assertEqual(tx_90001.txn_time.hour, 2)
        self.assertEqual(tx_90001.customer_id, "C-999999")

        # กรณี /v1/customers ส่ง {"data": null} ผิดรูปแบบ ต้องไม่ล้างข้อมูลเดิมใน DB และสลับใช้ DB Fallback
        bad_effects = self._build_full_sync_side_effect()
        bad_effects[2] = _mock_json_resp({"data": None})
        mock_get.side_effect = bad_effects
        fb, fb_src = get_pos_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(fb_src, "database")
        self.assertIsNotNone(fb.upstream_warning)
        self.assertEqual(len(fb.customers), 2)


from datetime import datetime, timezone
from django.db import OperationalError
from django.urls import reverse


class PosViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.registry_patcher = patch("apps.registry.services.get_registry_ubon_data")
        self.mock_registry = self.registry_patcher.start()
        self.addCleanup(self.registry_patcher.stop)
        self.mock_registry.return_value = (self._sample_registry_report(), "database")

    def _sample_pos_report(self, warning: str | None = None) -> PosUbonReportResponse:
        return PosUbonReportResponse(
            province_code="34",
            year=2025,
            stores=[
                PosStoreRecord(
                    store_code="S3401",
                    store_name="ไฮเปอร์มาร์เก็ต อุบลราชธานี 1",
                    store_type="hyper",
                    province_code="34",
                    size_sqm=12300.0,
                    open_date="2017-11-06",
                    registry_branch_no="00082",
                )
            ],
            products=[
                PosProductRecord(
                    sku="MEA-011",
                    product_name="เนื้อวัวนำเข้า",
                    category="meat_seafood",
                    unit_price=500.0,
                    unit_cost=350.0,
                ),
                PosProductRecord(
                    sku="FREE-001",
                    product_name="สินค้าแถม",
                    category="snacks",
                    unit_price=0.0,
                    unit_cost=0.0,
                ),
            ],
            customers=[
                PosCustomerRecord(
                    customer_id="C-000013",
                    gender="F",
                    birth_year=1993,
                    province_code="34",
                    signup_date="2024-03-09",
                    member_tier="gold",
                    monthly_income=55000.0,
                    village_code="34151502",
                ),
                PosCustomerRecord(
                    customer_id="C-000099",
                    gender="M",
                    birth_year=1988,
                    province_code="34",
                    signup_date="2024-06-01",
                    member_tier="standard",
                    monthly_income=22000.0,
                    village_code="34010401",
                ),
            ],
            transactions=[
                # สมาชิกอุบลฯ ซื้อเวลา 02:30+07:00 (= 19:30Z วันก่อนหน้า ต้องลงชั่วโมง 2 ในเวลาไทย)
                PosTransactionRecord(
                    txn_id=1001,
                    txn_time=datetime(2024, 12, 31, 19, 30, tzinfo=timezone.utc),
                    store_code="S3401",
                    customer_id="C-000013",
                    channel="in_store",
                    payment_method="credit_card",
                    basket_size=10,
                    total_amount=2500.0,
                ),
                # สมาชิกต่างจังหวัด
                PosTransactionRecord(
                    txn_id=1002,
                    txn_time="2025-06-15T14:00:00+07:00",
                    store_code="S3401",
                    customer_id="C-999999",
                    channel="in_store",
                    payment_method="qr_promptpay",
                    basket_size=4,
                    total_amount=500.0,
                ),
                # ลูกค้าขาจรไม่ใช้บัตรสมาชิก
                PosTransactionRecord(
                    txn_id=1003,
                    txn_time="2025-12-20T18:00:00+07:00",
                    store_code="S3401",
                    customer_id=None,
                    channel="app_pickup",
                    payment_method="cash",
                    basket_size=2,
                    total_amount=300.0,
                ),
            ],
            synced_at=datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc),
            upstream_warning=warning,
        )

    @patch("apps.pos.views.services.get_pos_ubon_data")
    def test_pos_view_computes_stats_charts_village_spend_and_sidebar(self, mock_svc):
        mock_svc.return_value = (self._sample_pos_report(), "database")

        url = reverse("pos")
        self.assertEqual(url, "/pos/")
        resp = self.client.get(url)

        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, "pos/pos.html")
        mock_svc.assert_called_once_with(year=2025, force_refresh=False)

        stats = resp.context["stats"]
        self.assertEqual(stats["total_revenue"], 3300.0)
        self.assertEqual(stats["tx_count"], 3)
        self.assertEqual(stats["ubon_member_tx_count"], 1)
        self.assertEqual(stats["visitor_member_tx_count"], 1)
        self.assertEqual(stats["walkin_tx_count"], 1)
        self.assertEqual(stats["high_tier_count"], 1)
        self.assertEqual(stats["avg_margin_pct"], 30.0)

        prods_by_sku = {p["sku"]: p for p in resp.context["products_payload"]}
        self.assertEqual(prods_by_sku["MEA-011"]["margin_pct"], 30.0)
        self.assertEqual(prods_by_sku["FREE-001"]["margin_pct"], 0.0)

        top_villages = resp.context["top_villages_spend"]
        self.assertEqual(top_villages[0]["village_code"], "34151502")
        self.assertEqual(top_villages[0]["total_spend"], 2500.0)

        # ตรวจชั่วโมงในกราฟต้องใช้เวลาไทย (+07:00) ดังนั้นชั่วโมงที่ 2 ต้องมี 1 ใบเสร็จ
        charts = resp.context["charts_payload"]
        hour_2_idx = charts["hourly"]["labels"].index("02:00")
        self.assertEqual(charts["hourly"]["tx_counts"][hour_2_idx], 1)
        # 2024-12-31T19:30Z คือวันที่ 1 ม.ค. 2025 เวลาไทย ต้องอยู่ในเดือน ม.ค. (index 0)
        self.assertEqual(charts["monthly"]["tx_counts"][0], 1)

        html = resp.content.decode("utf-8")
        self.assertIn('href="/pos/"', html)
        self.assertIn("ไฮเปอร์มาร์เก็ต อุบลราชธานี 1", html)
        self.assertIn("pos-charts-data", html)
        self.assertIn("pos-products-data", html)
        self.assertIn("escapeHtml", html)
        self.assertNotIn(settings.X_API_Key, html)

    @patch("apps.pos.views.services.get_pos_ubon_data")
    def test_pos_view_refresh_warning_and_error_handling(self, mock_svc):
        warn = "ดึงข้อมูล POS สดจาก API ไม่สำเร็จ — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
        mock_svc.return_value = (self._sample_pos_report(warning=warn), "database")

        r1 = self.client.get(reverse("pos") + "?refresh=1")
        self.assertEqual(r1.status_code, 200)
        mock_svc.assert_called_once_with(year=2025, force_refresh=True)
        self.assertIn(warn, r1.content.decode("utf-8"))

        mock_svc.side_effect = OperationalError(
            f"sqlite busy key={settings.X_API_Key}"
        )
        r2 = self.client.get(reverse("pos"))
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.context["data_from"], "error")
        self.assertIsNone(r2.context["stats"])
        err_html = r2.content.decode("utf-8")
        self.assertIn("sqlite busy", err_html)
        self.assertNotIn("pos-charts-data", err_html)
        self.assertNotIn(settings.X_API_Key, err_html)

        mock_svc.side_effect = RuntimeError("POS upstream unreachable")
        r3 = self.client.get(reverse("pos"))
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(r3.context["data_from"], "error")
        self.assertNotIn("pos-products-data", r3.content.decode("utf-8"))

    def _sample_registry_report(self) -> RegistryUbonReportResponse:
        return RegistryUbonReportResponse(
            province="อุบลราชธานี",
            establishments=[
                RegistryEstablishmentRecord(
                    source_seq=19,
                    registration_no="0345561000123",
                    branch_no="00082",
                    entity_type="นิติบุคคล",
                    store_name="EDA ไฮเปอร์ อุบลราชธานี 1",
                    tsic_code="47111",
                    business_type_th="ซูเปอร์มาร์เก็ต",
                    address_th="เลขที่ 221 หมู่ 11 ถ.พหลโยธิน ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                    province="อุบลราชธานี",
                    latitude=15.191959,
                    longitude=104.874347,
                    registered_date="2017-09-13",
                    status="ยังดำเนินกิจการ",
                )
            ],
        )

    @patch("apps.pos.views.services.get_pos_ubon_data")
    def test_pos_view_shows_leaflet_for_matching_registry_branch(
        self, mock_pos
    ):
        mock_pos.return_value = (self._sample_pos_report(), "database")

        response = self.client.get(reverse("pos"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="pos-store-map"')
        self.assertContains(response, "pos-store-location-data")
        self.assertContains(
            response,
            "เลขที่ 221 หมู่ 11 ถ.พหลโยธิน ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
        )
        self.assertContains(response, "15.191959")
        self.assertContains(response, "104.874347")
        self.mock_registry.assert_called_once_with(year=2025, force_refresh=False)

    @patch("apps.pos.views.services.get_pos_ubon_data")
    def test_pos_view_does_not_map_ambiguous_registry_branch(
        self, mock_pos
    ):
        mock_pos.return_value = (self._sample_pos_report(), "database")
        report = self._sample_registry_report()
        duplicate = report.establishments[0].model_copy(
            update={
                "source_seq": 20,
                "registration_no": "0345561000456",
                "store_name": "สถานประกอบการอีกแห่ง",
                "latitude": 15.2,
            }
        )
        self.mock_registry.return_value = (
            report.model_copy(update={"establishments": [report.establishments[0], duplicate]}),
            "database",
        )

        response = self.client.get(reverse("pos"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="pos-store-map-unavailable"')
        self.assertNotContains(response, 'id="pos-store-map"')

    @patch("apps.pos.views.services.get_pos_ubon_data")
    def test_registry_failure_keeps_pos_page_available_without_map(
        self, mock_pos
    ):
        mock_pos.return_value = (self._sample_pos_report(), "database")
        self.mock_registry.side_effect = RuntimeError("Registry unavailable")

        response = self.client.get(reverse("pos"))

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(response.context["stats"])
        self.assertContains(response, 'id="pos-store-map-unavailable"')
        self.assertNotContains(response, 'id="pos-store-map"')
