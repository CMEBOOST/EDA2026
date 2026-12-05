from django.test import SimpleTestCase
from pydantic import ValidationError

from core.schemas import (
    RealEstateChallenge,
    RealEstateListingRecord,
    RealEstateListingsResponse,
)
from apps.realestate.parsers import (
    normalize_legacy_listing_dict,
    parse_challenge_html,
    parse_listing_detail_html,
    parse_listing_links_html,
)


SAMPLE_CHALLENGE_HTML = """
<html><body>
  <h2>โจทย์กลุ่ม 4: ร้านสินค้านำเข้าและอาหารพรีเมียม</h2>
  <div class="brief"><p>ร้านขายสินค้าราคาสูง</p></div>
  <h3>เกณฑ์ตัดสิน</h3>
  <p>ลูกค้าเป้าหมายในรัศมี 2 กม.</p>
  <h3>สิ่งที่ต้องส่ง</h3>
  <ol><li>ตารางจัดอันดับ 7 ห้อง</li><li>กราฟอย่างน้อย 3 ภาพ</li></ol>
  <h3>ข้อมูล</h3>
  <p>พิกัด ขนาด และค่าเช่า</p>
</body></html>
"""

SAMPLE_LISTINGS_PAGE_HTML = """
<html><body>
  <div class="card"><a href="/listings/RE283305">ดูรายละเอียด</a></div>
  <div class="card"><a href="/listings/RE545465/">ดูรายละเอียด</a></div>
</body></html>
"""

SAMPLE_DETAIL_HTML = """
<html><body>
  <header><h1>บ้านเช่าดอทคอม</h1></header>
  <h2>ให้เช่าอาคารพาณิชย์ 4 ชั้น ต.แสนสุข อ.วารินชำราบ</h2>
  <table class="spec">
    <tr><td>รหัสประกาศ:</td><td>RE283305</td></tr>
    <tr><td>ค่าเช่า:</td><td>฿18,300 / เดือน</td></tr>
    <tr><td>พื้นที่ใช้สอย:</td><td>87 ตร.ม.</td></tr>
    <tr><td>จำนวนชั้น:</td><td>4 ชั้น</td></tr>
    <tr><td>หน้ากว้าง:</td><td>5.4 ม.</td></tr>
    <tr><td>ที่จอดรถ:</td><td>2 คัน</td></tr>
    <tr><td>ว่างตั้งแต่:</td><td>21/3/2569</td></tr>
    <tr><td>ที่ตั้ง:</td><td>ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี</td></tr>
    <tr><td>พิกัด:</td><td>15.193104, 104.867352</td></tr>
  </table>
  <div class="map">
    <iframe src="https://www.openstreetmap.org/export/embed.html?marker=15.193104,104.867352"></iframe>
    <a href="https://www.google.com/maps?q=15.193104,104.867352">แผนที่</a>
  </div>
</body></html>
"""


class RealEstateParserAndSchemaTests(SimpleTestCase):
    def test_parse_challenge_html(self):
        chall = parse_challenge_html(SAMPLE_CHALLENGE_HTML)
        self.assertIsInstance(chall, RealEstateChallenge)
        self.assertEqual(chall.title, "โจทย์กลุ่ม 4: ร้านสินค้านำเข้าและอาหารพรีเมียม")
        self.assertEqual(chall.brief, ["ร้านขายสินค้าราคาสูง"])
        self.assertEqual(len(chall.deliverables), 2)
        self.assertEqual(chall.criteria, ["ลูกค้าเป้าหมายในรัศมี 2 กม."])

    def test_parse_listing_links_html(self):
        links = parse_listing_links_html(SAMPLE_LISTINGS_PAGE_HTML)
        self.assertEqual(links, ["/listings/RE283305", "/listings/RE545465/"])

    def test_parse_detail_uses_h2_title_and_normalizes_numbers(self):
        rec = parse_listing_detail_html(SAMPLE_DETAIL_HTML, listing_id="RE283305")
        self.assertEqual(rec.listing_id, "RE283305")
        self.assertEqual(rec.title, "ให้เช่าอาคารพาณิชย์ 4 ชั้น ต.แสนสุข อ.วารินชำราบ")
        self.assertEqual(rec.rent_baht, 18300.0)
        self.assertEqual(rec.area_sqm, 87.0)
        self.assertEqual(rec.floors, 4)
        self.assertEqual(rec.width_m, 5.4)
        self.assertEqual(rec.parking_slots, 2)
        self.assertEqual(rec.parking_text, "2 คัน")
        self.assertEqual(rec.latitude, 15.193104)
        self.assertEqual(rec.longitude, 104.867352)

        tpl = rec.to_template_dict()
        self.assertEqual(tpl["id"], "RE283305")
        self.assertIn("18,300", tpl["rent"])
        self.assertIn("87", tpl["area"])
        self.assertEqual(tpl["latitude"], 15.193104)

    def test_parse_detail_falls_back_to_spec_coords_and_no_parking(self):
        html_no_gmaps = """
        <html><body>
          <h2>พื้นที่ร้านค้า ชั้นเดียว</h2>
          <table class="spec">
            <tr><td>ค่าเช่า</td><td>21,800 บาท</td></tr>
            <tr><td>พื้นที่ใช้สอย</td><td>101.5 ตร.ม.</td></tr>
            <tr><td>จำนวนชั้น</td><td>1 ชั้น</td></tr>
            <tr><td>หน้ากว้าง</td><td>10.9 ม.</td></tr>
            <tr><td>ที่จอดรถ</td><td>ไม่มี</td></tr>
            <tr><td>ที่ตั้ง</td><td>ต.แสนสุข อ.วารินชำราบ</td></tr>
            <tr><td>พิกัด</td><td>15.201260, 104.870812</td></tr>
          </table>
        </body></html>
        """
        rec = parse_listing_detail_html(html_no_gmaps, listing_id="RE868352")
        self.assertEqual(rec.rent_baht, 21800.0)
        self.assertEqual(rec.area_sqm, 101.5)
        self.assertEqual(rec.parking_slots, 0)
        self.assertEqual(rec.parking_text, "ไม่มี")
        self.assertEqual(rec.latitude, 15.201260)
        self.assertEqual(rec.longitude, 104.870812)

    def test_normalize_legacy_listing_dict_and_reject_invalid_coords(self):
        legacy = {
            "id": "RE545465",
            "title": "บ้านเช่าดอทคอม",
            "rent": "฿14,800 / เดือน",
            "area": "78 ตร.ม.",
            "floor": "2 ชั้น",
            "width": "14.6 ม.",
            "parking": "ไม่มี",
            "available_from": "19/3/2569",
            "address": "ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
            "latitude": "15.179359",
            "longitude": "104.860392",
            "map_url": None,
        }
        rec = normalize_legacy_listing_dict(legacy)
        self.assertEqual(rec.listing_id, "RE545465")
        self.assertEqual(rec.rent_baht, 14800.0)
        self.assertEqual(rec.parking_slots, 0)

        with self.assertRaises(ValidationError):
            RealEstateListingRecord(
                listing_id="RE000001",
                title="พิกัดสลับ",
                rent_baht=10000.0,
                area_sqm=50.0,
                address="อุบลราชธานี",
                latitude=104.86,
                longitude=15.19,
            )


from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.realestate.models import RealEstateChallengeMeta, RealEstateListing


class RealEstateModelTests(TestCase):
    def test_create_filter_and_unique_listing_id(self):
        RealEstateListing.objects.create(
            listing_id="RE283305",
            title="อาคารพาณิชย์ 4 ชั้น",
            rent_baht=18300.0,
            area_sqm=87.0,
            floors=4,
            width_m=5.4,
            parking_slots=2,
            parking_text="2 คัน",
            available_from="21/3/2569",
            address="ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
            latitude=15.193104,
            longitude=104.867352,
            map_url=None,
        )
        RealEstateListing.objects.create(
            listing_id="RE880327",
            title="ตึกแถว 2 ชั้น",
            rent_baht=7500.0,
            area_sqm=50.0,
            floors=2,
            width_m=7.0,
            parking_slots=4,
            parking_text="4 คัน",
            available_from="4/3/2569",
            address="ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
            latitude=15.192047,
            longitude=104.849959,
            map_url=None,
        )
        affordable = RealEstateListing.objects.filter(rent_baht__lte=10000.0)
        self.assertEqual(affordable.count(), 1)
        self.assertEqual(affordable.first().listing_id, "RE880327")

        meta = RealEstateChallengeMeta.objects.create(
            key="default",
            challenge={"title": "โจทย์กลุ่ม 4"},
            total_listings=2,
        )
        self.assertIsNotNone(meta.synced_at)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                RealEstateListing.objects.create(
                    listing_id="RE283305",
                    title="ซ้ำ",
                    rent_baht=12000.0,
                    area_sqm=60.0,
                    address="อุบลราชธานี",
                    latitude=15.19,
                    longitude=104.86,
                )


from unittest.mock import MagicMock, patch
from django.core.cache import cache

from core.settings import settings
from apps.realestate.services import (
    getChallenge,
    getData,
    get_realestate_challenge,
    get_realestate_listings,
)


class RealEstateServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    def _html_resp(self, text: str) -> MagicMock:
        r = MagicMock()
        r.status_code = 200
        r.headers = {"content-type": "text/html; charset=utf-8"}
        r.text = text
        return r

    @patch("apps.realestate.services.time.sleep", return_value=None)
    @patch("apps.realestate.services.http_client.get")
    def test_fetches_pages_via_http_client_persists_relational_rows_and_caches(
        self, mock_get, _mock_sleep
    ):
        page1 = """
        <html><body>
          <div class="card"><a href="/listings/RE283305">1</a></div>
        </body></html>
        """
        page2_empty = "<html><body></body></html>"
        mock_get.side_effect = [
            self._html_resp(page1),
            self._html_resp(SAMPLE_DETAIL_HTML),
            self._html_resp(page2_empty),
        ]

        res1, src1 = get_realestate_listings(force_refresh=True)
        self.assertEqual(src1, "api")
        self.assertEqual(len(res1.listings), 1)
        self.assertEqual(res1.listings[0].listing_id, "RE283305")
        self.assertEqual(res1.listings[0].rent_baht, 18300.0)
        self.assertIsNotNone(res1.synced_at)

        # ตรวจว่าส่ง header X-API-Key ผ่าน shared http_client
        first_call = mock_get.call_args_list[0]
        self.assertEqual(first_call.kwargs["headers"], {"X-API-Key": settings.X_API_Key})

        # ตรวจตาราง RealEstateListing
        self.assertEqual(RealEstateListing.objects.count(), 1)
        db_row = RealEstateListing.objects.get(listing_id="RE283305")
        self.assertEqual(db_row.rent_baht, 18300.0)
        self.assertEqual(db_row.area_sqm, 87.0)

        # เรียกซ้ำได้จาก cache
        res2, src2 = get_realestate_listings()
        self.assertEqual(src2, "cache")
        self.assertEqual(len(res2.listings), 1)
        self.assertEqual(mock_get.call_count, 3)

        # Backward-compatible getData() คืน list[dict] พร้อมฟิลด์เดิมครบ
        legacy_list, src3 = getData()
        self.assertEqual(src3, "cache")
        self.assertEqual(legacy_list[0]["id"], "RE283305")
        self.assertEqual(legacy_list[0]["rent_baht"], 18300.0)

    @patch("apps.realestate.services.time.sleep", return_value=None)
    @patch("apps.realestate.services.http_client.get")
    def test_rate_limit_or_network_error_falls_back_to_db_with_redacted_warning(
        self, mock_get, _mock_sleep
    ):
        RealEstateListing.objects.create(
            listing_id="RE283305",
            title="ให้เช่าอาคารพาณิชย์ 4 ชั้น",
            rent_baht=18300.0,
            area_sqm=87.0,
            floors=4,
            width_m=5.4,
            parking_slots=2,
            parking_text="2 คัน",
            available_from="21/3/2569",
            address="ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
            latitude=15.193104,
            longitude=104.867352,
            map_url=None,
        )
        RealEstateChallengeMeta.objects.create(
            key="default",
            challenge={"title": "โจทย์กลุ่ม 4", "deliverables": ["ตาราง 7 ห้อง"]},
            total_listings=1,
        )

        mock_get.side_effect = RuntimeError(
            f"HTTP Error 429 จากต้นทาง key={settings.X_API_Key}"
        )
        fb_listings, src = get_realestate_listings(force_refresh=True)
        self.assertEqual(src, "database")
        self.assertEqual(len(fb_listings.listings), 1)
        self.assertNotIn(settings.X_API_Key, fb_listings.upstream_warning or "")
        self.assertIn("[REDACTED]", fb_listings.upstream_warning or "")

        fb_chall, chall_src = get_realestate_challenge(force_refresh=True)
        self.assertEqual(chall_src, "database")
        self.assertEqual(fb_chall.title, "โจทย์กลุ่ม 4")
        self.assertEqual(getChallenge()["title"], "โจทย์กลุ่ม 4")

    @patch("apps.realestate.services.http_client.get")
    def test_api_failure_with_empty_db_raises_runtime_error(self, mock_get):
        mock_get.side_effect = RuntimeError("HTTP Error 503")
        with self.assertRaises(RuntimeError):
            get_realestate_listings(force_refresh=True)


from datetime import datetime, timezone
from django.db import OperationalError
from django.urls import reverse


class RealEstateViewTests(TestCase):
    def setUp(self):
        cache.clear()

    def _sample_listings_resp(self, warning: str | None = None) -> RealEstateListingsResponse:
        return RealEstateListingsResponse(
            listings=[
                RealEstateListingRecord(
                    listing_id="RE880327",
                    title="ให้เช่าตึกแถว 2 ชั้น",
                    rent_baht=7500.0,
                    area_sqm=50.0,
                    floors=2,
                    width_m=7.0,
                    parking_slots=4,
                    parking_text="4 คัน",
                    available_from="4/3/2569",
                    address="ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                    latitude=15.192047,
                    longitude=104.849959,
                ),
                RealEstateListingRecord(
                    listing_id="RE868352",
                    title="ให้เช่าพื้นที่ร้านค้า 1 ชั้น",
                    rent_baht=21800.0,
                    area_sqm=101.0,
                    floors=1,
                    width_m=10.9,
                    parking_slots=0,
                    parking_text="ไม่มี",
                    available_from="24/1/2569",
                    address="ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                    latitude=15.201260,
                    longitude=104.870812,
                ),
            ],
            synced_at=datetime(2026, 12, 5, 6, 0, tzinfo=timezone.utc),
            upstream_warning=warning,
        )

    def _sample_challenge(self) -> RealEstateChallenge:
        return RealEstateChallenge(
            title="โจทย์กลุ่ม 4: ร้านสินค้านำเข้าและอาหารพรีเมียม",
            brief=["เป้าหมายคนรายได้สูง"],
            deliverables=["ตารางจัดอันดับห้องเช่าทั้ง 7 ห้อง"],
        )

    def _html_resp(self, text: str) -> MagicMock:
        r = MagicMock()
        r.status_code = 200
        r.headers = {"content-type": "text/html; charset=utf-8"}
        r.text = text
        return r

    @patch("apps.realestate.views.services.get_realestate_challenge")
    @patch("apps.realestate.views.services.get_realestate_listings")
    def test_realestate_view_renders_dynamic_stats_refresh_and_warning(
        self, mock_listings, mock_chall
    ):
        warn = "ดึงข้อมูลประกาศสดจาก API ไม่สำเร็จ — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
        mock_listings.return_value = (
            self._sample_listings_resp(warning=warn),
            "database",
        )
        mock_chall.return_value = (self._sample_challenge(), "cache")

        resp = self.client.get(reverse("realestate") + "?refresh=1")
        self.assertEqual(resp.status_code, 200)
        mock_listings.assert_called_once_with(force_refresh=True)
        mock_chall.assert_called_once_with(force_refresh=True)

        stats = resp.context["stats"]
        self.assertEqual(stats["min_rent"], 7500.0)
        self.assertEqual(stats["max_rent"], 21800.0)
        self.assertEqual(stats["min_area"], 50.0)
        self.assertEqual(stats["max_area"], 101.0)

        html = resp.content.decode("utf-8")
        self.assertIn(warn, html)
        self.assertIn("ซิงค์ล่าสุด:", html)
        self.assertIn("ให้เช่าตึกแถว 2 ชั้น", html)
        self.assertNotIn(settings.X_API_Key, html)

    @patch("apps.realestate.views.services.get_realestate_challenge")
    @patch("apps.realestate.views.services.get_realestate_listings")
    def test_realestate_view_handles_errors_gracefully(self, mock_listings, mock_chall):
        mock_listings.side_effect = OperationalError(
            f"database locked key={settings.X_API_Key}"
        )
        mock_chall.side_effect = RuntimeError("challenge unavailable")

        resp = self.client.get(reverse("realestate"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["data_from"], "error")
        html = resp.content.decode("utf-8")
        self.assertIn("database locked", html)
        self.assertNotIn(settings.X_API_Key, html)

    @patch("apps.realestate.services.time.sleep", return_value=None)
    @patch("apps.realestate.services.http_client.get")
    def test_pager_stops_cleanly_and_partial_page_409_preserves_db(
        self, mock_get, _mock_sleep
    ):
        # หน้าที่มี .pager แต่มีแค่หน้า 1 (ไม่มีลิงก์ไป page=2) -> ต้องไม่ยิงขอ page=2 เกินความจำเป็น
        page1_with_pager = """
        <html><body>
          <div class="card"><a href="/listings/RE283305">1</a></div>
          <div class="pager"><span>หน้า 1</span></div>
        </body></html>
        """
        mock_get.side_effect = [
            self._html_resp(page1_with_pager),
            self._html_resp(SAMPLE_DETAIL_HTML),
        ]
        res, src = get_realestate_listings(force_refresh=True)
        self.assertEqual(src, "api")
        self.assertEqual(len(res.listings), 1)
        self.assertEqual(mock_get.call_count, 2)

        # รอบถัดไปดึงหน้า 1 ได้ แต่ตอนดึง detail ติด HTTP 409 -> ต้องไม่ลบข้อมูลเดิมใน DB และแปลข้อความ Rate Limit ชัดเจน
        page1_new = """
        <html><body>
          <div class="card"><a href="/listings/RE999999">new</a></div>
        </body></html>
        """
        mock_get.side_effect = [
            self._html_resp(page1_new),
            RuntimeError("HTTP Error 409 จาก https://sim-realestate: rate limited"),
        ]
        fb, fb_src = get_realestate_listings(force_refresh=True)
        self.assertEqual(fb_src, "database")
        self.assertEqual(RealEstateListing.objects.count(), 1)
        self.assertEqual(fb.listings[0].listing_id, "RE283305")
        self.assertIn("Rate Limit", fb.upstream_warning or "")

    @patch("apps.realestate.views.services.get_realestate_challenge")
    @patch("apps.realestate.views.services.get_realestate_listings")
    def test_challenge_failure_surfaces_warning_and_template_escapes_popup_html(
        self, mock_listings, mock_chall
    ):
        # จำลองประกาศปกติ แต่โหลดโจทย์ล้มเหลว -> ต้องไม่ซ่อนปัญหาแบบเงียบ
        sample_resp = RealEstateListingsResponse(
            listings=[
                RealEstateListingRecord(
                    listing_id="RE880327",
                    title="ให้เช่าตึกแถว 2 ชั้น",
                    rent_baht=7500.0,
                    area_sqm=50.0,
                    address="ต.แสนสุข อ.วารินชำราบ",
                    latitude=15.192047,
                    longitude=104.849959,
                )
            ]
        )
        mock_listings.return_value = (sample_resp, "api")
        mock_chall.side_effect = RuntimeError("Challenge endpoint timeout")

        resp = self.client.get(reverse("realestate"))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("Challenge endpoint timeout", html)
        self.assertIn("escapeHtml", html)
