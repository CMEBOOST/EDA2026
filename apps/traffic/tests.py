from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import httpx
from django.db import IntegrityError, transaction
from django.test import TestCase
from pydantic import ValidationError

from core.http_client import HttpClient
from core.schemas import TrafficReadingRecord, TrafficSensorRecord

from .models import TrafficReading, TrafficSensor

TH_TZ = timezone(timedelta(hours=7))


def _sensor_props(**overrides):
    data = {
        "sensor_id": "TS34879",
        "road_name_th": "ถ.มิตรภาพ",
        "road_class": "urban",
        "direction_th": "ขาเข้าเมือง",
        "province_name_th": "อุบลราชธานี",
        "lanes": 2,
        "sensor_type": "loop",
        "speed_limit_kmh": 60.0,
        "installed_date": "2021-11-30",
        "removed_date": None,
        "latitude": 15.193255,
        "longitude": 104.872484,
    }
    data.update(overrides)
    return data


class TrafficClientSchemaModelTests(TestCase):
    @patch("core.http_client.httpx.Client")
    def test_http_client_post_handles_success_timeout_and_http_error(self, mock_client_cls):
        client_inst = MagicMock()
        mock_client_cls.return_value.__enter__.return_value = client_inst

        ok_resp = MagicMock()
        ok_resp.raise_for_status.return_value = None
        client_inst.post.return_value = ok_resp

        hc = HttpClient(timeout=5.0)
        res = hc.post("https://example.com/oauth/token", data={"grant_type": "client_credentials"})
        self.assertIs(res, ok_resp)
        client_inst.post.assert_called_once_with(
            "https://example.com/oauth/token",
            data={"grant_type": "client_credentials"},
            json=None,
            headers=None,
            auth=None,
        )

        client_inst.post.side_effect = httpx.TimeoutException("slow")
        with self.assertRaises(RuntimeError) as ctx_timeout:
            hc.post("https://example.com/oauth/token", data={})
        self.assertIn("Request timeout", str(ctx_timeout.exception))

        req = httpx.Request("POST", "https://example.com/oauth/token")
        err_resp = httpx.Response(401, text='{"detail":"invalid_client"}', request=req)
        client_inst.post.side_effect = httpx.HTTPStatusError(
            "401", request=req, response=err_resp
        )
        with self.assertRaises(RuntimeError) as ctx_http:
            hc.post("https://example.com/oauth/token", data={})
        self.assertIn("HTTP Error 401", str(ctx_http.exception))

    def test_sensor_record_rejects_swapped_geojson_coordinates(self):
        # หากเผลอสลับ [lon, lat] เป็น latitude=104.87, longitude=15.19 ต้องถูก Pydantic ปฏิเสธทันที
        with self.assertRaises(ValidationError):
            TrafficSensorRecord(**_sensor_props(latitude=104.872484, longitude=15.193255))

        valid = TrafficSensorRecord(**_sensor_props())
        self.assertEqual(valid.installed_date, date(2021, 11, 30))

    def test_reading_unique_per_sensor_and_period_start(self):
        s_rec = TrafficSensorRecord(**_sensor_props())
        sensor = TrafficSensor.objects.create(**s_rec.model_dump())
        p_start = datetime(2025, 1, 1, 0, 0, tzinfo=TH_TZ)
        p_end = datetime(2025, 1, 1, 1, 0, tzinfo=TH_TZ)
        r_rec = TrafficReadingRecord(
            sensor_id="TS34879",
            period_start=p_start,
            period_end=p_end,
            car_count=44,
            motorcycle_count=17,
            heavy_vehicle_count=8,
            avg_speed_kmh=53.7,
        )
        TrafficReading.objects.create(
            sensor=sensor, **r_rec.model_dump(exclude={"sensor_id"})
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TrafficReading.objects.create(
                    sensor=sensor, **r_rec.model_dump(exclude={"sensor_id"})
                )


# ---------------------------------------------------------------------------
# Task 2: Parser & OAuth2 Service Tests
# ---------------------------------------------------------------------------
from django.core.cache import cache  # noqa: E402

from core.settings import settings  # noqa: E402

from . import parsers, services  # noqa: E402
from .models import TrafficSyncMeta  # noqa: E402


def _geojson_feature(props: dict) -> dict:
    p = dict(props)
    lat = p.pop("latitude")
    lon = p.pop("longitude")
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": p,
    }


def _reading_item(period_end_str: str, **overrides) -> dict:
    row = {
        "period_end": period_end_str,
        "car_count": 50,
        "motorcycle_count": 20,
        "heavy_vehicle_count": 5,
        "avg_speed_kmh": 54.0,
    }
    row.update(overrides)
    return row


class TrafficParserTests(TestCase):
    def test_parse_sensors_geojson_extracts_lon_lat_and_filters_province(self):
        payload = {
            "type": "FeatureCollection",
            "features": [
                _geojson_feature(_sensor_props()),
                _geojson_feature(
                    _sensor_props(
                        sensor_id="TS10126",
                        province_name_th="กรุงเทพมหานคร",
                        latitude=13.77684,
                        longitude=100.545931,
                    )
                ),
            ],
        }
        sensors = parsers.parse_sensors_geojson(payload, province="อุบลราชธานี")
        self.assertEqual(len(sensors), 1)
        self.assertEqual(sensors[0].sensor_id, "TS34879")
        self.assertAlmostEqual(sensors[0].latitude, 15.193255)
        self.assertAlmostEqual(sensors[0].longitude, 104.872484)

        with self.assertRaises(ValueError):
            parsers.parse_sensors_geojson({"type": "Point"}, province="อุบลราชธานี")

    def test_parse_readings_page_maps_midnight_period_end_to_previous_day_hour_23(self):
        start, end = date(2025, 1, 1), date(2025, 1, 31)
        payload = {
            "sensor_id": "TS34879",
            "page": 1,
            "page_size": 1000,
            "total_items": 5,
            "total_pages": 1,
            "items": [
                _reading_item("2025-01-01 01:00"),  # -> 2025-01-01 00:00 (+07:00)
                _reading_item("2025-01-01 01:00", car_count=99),  # ซ้ำ
                _reading_item("2025-02-01 00:00"),  # -> 2025-01-31 23:00 (+07:00) ต้องเก็บไว้!
                _reading_item("2025-02-01 01:00"),  # -> 2025-02-01 00:00 นอกช่วง ม.ค.
                _reading_item("2025-01-02 08:00", car_count=-5, avg_speed_kmh=250.0),  # ผิดช่วง
            ],
        }
        records, total_pages, issues = parsers.parse_readings_page(
            payload, "TS34879", start, end
        )
        self.assertEqual(total_pages, 1)
        self.assertEqual(len(records), 3)
        self.assertEqual(records[0].period_start, datetime(2025, 1, 1, 0, 0, tzinfo=TH_TZ))
        self.assertEqual(records[0].car_count, 50)
        # ชั่วโมง 23:00-24:00 ของวันที่ 31 ม.ค. ไม่ถูกตัดทิ้ง
        self.assertEqual(records[-1].period_start, datetime(2025, 1, 31, 23, 0, tzinfo=TH_TZ))
        self.assertEqual(records[-1].period_end, datetime(2025, 2, 1, 0, 0, tzinfo=TH_TZ))
        # แถวค่าผิดช่วงถูกเก็บเป็น None
        self.assertIsNone(records[1].car_count)
        self.assertIsNone(records[1].avg_speed_kmh)
        issue_types = {i.issue_type for i in issues}
        self.assertEqual(
            issue_types,
            {"duplicate_hour", "out_of_requested_range", "out_of_range"},
        )

    def test_build_quality_counts_expected_vs_received_hours_and_clamps_dates(self):
        sensor = TrafficSensorRecord(**_sensor_props(installed_date="2025-12-31"))
        readings = [
            TrafficReadingRecord(
                sensor_id="TS34879",
                period_start=datetime(2025, 12, 31, h, 0, tzinfo=TH_TZ),
                period_end=datetime(2025, 12, 31, h, 0, tzinfo=TH_TZ) + timedelta(hours=1),
                car_count=10,
                motorcycle_count=5,
                heavy_vehicle_count=1,
                avg_speed_kmh=50.0,
            )
            for h in range(22)  # ขาดไป 2 ชั่วโมงจาก 24 ชั่วโมง
        ]
        q = parsers.build_quality(
            [sensor],
            readings,
            issues=[],
            start=date(2025, 1, 1),
            end=date(2025, 12, 31),
        )
        sq = q.sensors[0]
        self.assertEqual(sq.expected_hours, 24)
        self.assertEqual(sq.received_hours, 22)
        self.assertEqual(sq.missing_hours, 2)
        self.assertTrue(any(i.issue_type == "missing_hours_month" for i in q.issues))


def _mock_resp(payload):
    m = MagicMock()
    m.json.return_value = payload
    return m


class TrafficServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch("apps.traffic.services.time.sleep", return_value=None)
    @patch("apps.traffic.services.http_client.get")
    @patch("apps.traffic.services.http_client.post")
    def test_oauth_401_auto_refresh_pagination_and_thai_tz_db_reload(
        self, mock_post, mock_get, _sleep
    ):
        tokens = iter(["tok_first_123", "tok_refreshed_456"])
        mock_post.side_effect = lambda *a, **kw: _mock_resp(
            {"access_token": next(tokens), "token_type": "bearer", "expires_in": 300}
        )

        sensor_in = _sensor_props(sensor_id="TS34879", installed_date="2025-12-01")
        sensor_out = _sensor_props(
            sensor_id="TS34960",
            direction_th="ขาออกเมือง",
            installed_date="2025-12-01",
            latitude=15.193395,
            longitude=104.87246,
        )
        expired_once = {"triggered": False}

        def fake_get(url, params=None, headers=None, auth=None):
            if url.endswith("/api/sensors"):
                return _mock_resp(
                    {
                        "type": "FeatureCollection",
                        "features": [_geojson_feature(sensor_in), _geojson_feature(sensor_out)],
                    }
                )
            # จำลอง token หมดอายุ 401 กลางคัน 1 ครั้ง
            if not expired_once["triggered"] and params["sensor_id"] == "TS34960":
                expired_once["triggered"] = True
                raise RuntimeError('HTTP Error 401 จาก https://x/api/readings: {"detail":"token_expired"}')

            page = params.get("page", 1)
            if params["sensor_id"] == "TS34879":
                # จำลองแบ่งหน้า 2 หน้า และมีแถวข้ามเที่ยงคืน 2026-01-01 00:00 (= 31 ธ.ค. 23:00)
                if page == 1:
                    items = [_reading_item("2025-12-01 01:00", car_count=40)]
                else:
                    items = [_reading_item("2026-01-01 00:00", car_count=80)]
                return _mock_resp(
                    {
                        "sensor_id": "TS34879",
                        "page": page,
                        "page_size": 1000,
                        "total_items": 2,
                        "total_pages": 2,
                        "items": items,
                    }
                )
            return _mock_resp(
                {
                    "sensor_id": "TS34960",
                    "page": 1,
                    "page_size": 1000,
                    "total_items": 1,
                    "total_pages": 1,
                    "items": [_reading_item("2025-12-15 18:00", car_count=120)],
                }
            )

        mock_get.side_effect = fake_get
        report, data_from = services.get_traffic_ubon_data(year=2025, force_refresh=True)

        self.assertEqual(data_from, "api")
        # ขอ token รอบแรก + ขอใหม่อัตโนมัติหลังเจอ 401 = 2 ครั้ง
        self.assertEqual(mock_post.call_count, 2)
        self.assertEqual(len(report.sensors), 2)
        self.assertEqual(len(report.readings), 3)
        self.assertEqual(TrafficSensor.objects.count(), 2)
        self.assertEqual(TrafficReading.objects.count(), 3)

        # ล้างแคชแล้วโหลดจาก SQLite -> ต้องไม่เรียก HTTP และรักษาชั่วโมงไทย +07:00 (23:00 น.)
        cache.clear()
        mock_post.reset_mock()
        mock_get.reset_mock()
        reloaded, src2 = services.get_traffic_ubon_data(year=2025)
        self.assertEqual(src2, "database")
        mock_post.assert_not_called()
        mock_get.assert_not_called()

        ts34879_rows = [r for r in reloaded.readings if r.sensor_id == "TS34879"]
        self.assertEqual(ts34879_rows[-1].period_start.tzinfo, TH_TZ)
        self.assertEqual(ts34879_rows[-1].period_start.date(), date(2025, 12, 31))
        self.assertEqual(ts34879_rows[-1].period_start.hour, 23)

    @patch("apps.traffic.services.time.sleep", return_value=None)
    @patch("apps.traffic.services.http_client.get")
    @patch("apps.traffic.services.http_client.post")
    def test_redacts_secrets_and_bearer_token_and_cleans_stale_sensors(
        self, mock_post, mock_get, _sleep
    ):
        # 1. กรณี DB ว่างและขอ token ล้มเหลว ต้องไม่รั่วไหล client_id / client_secret / Bearer token
        mock_post.side_effect = RuntimeError(
            f"HTTP Error 401 client_id={settings.X_API_Key} secret={settings.client_secret} Bearer super_secret_jwt_999"
        )
        with self.assertRaises(RuntimeError) as ctx:
            services.get_traffic_ubon_data(year=2025, force_refresh=True)
        err_str = str(ctx.exception)
        self.assertNotIn(settings.X_API_Key, err_str)
        self.assertNotIn(settings.client_secret, err_str)
        self.assertNotIn("super_secret_jwt_999", err_str)
        self.assertIn("[REDACTED]", err_str)
        self.assertIsNone(ctx.exception.__cause__)

        # 2. มีเซนเซอร์เก่าค้างใน DB -> เมื่อซิงค์ใหม่เหลือ 1 เซนเซอร์ ตัวเก่าต้องถูกลบออก
        TrafficSensor.objects.create(**TrafficSensorRecord(**_sensor_props(sensor_id="TS_OLD")).model_dump())
        mock_post.side_effect = None
        mock_post.return_value = _mock_resp(
            {"access_token": "tok_ok", "token_type": "bearer", "expires_in": 300}
        )

        def only_one_sensor(url, params=None, headers=None, auth=None):
            if url.endswith("/api/sensors"):
                return _mock_resp(
                    {
                        "type": "FeatureCollection",
                        "features": [
                            _geojson_feature(_sensor_props(installed_date="2025-12-31"))
                        ],
                    }
                )
            return _mock_resp(
                {
                    "sensor_id": "TS34879",
                    "page": 1,
                    "page_size": 1000,
                    "total_items": 1,
                    "total_pages": 1,
                    "items": [_reading_item("2025-12-31 09:00")],
                }
            )

        mock_get.side_effect = only_one_sensor
        services.get_traffic_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(
            list(TrafficSensor.objects.values_list("sensor_id", flat=True)),
            ["TS34879"],
        )
        self.assertEqual(TrafficSyncMeta.objects.get(year=2025).sensor_count, 1)


# ---------------------------------------------------------------------------
# Task 3: View & Dashboard UI Tests
# ---------------------------------------------------------------------------
from core.schemas import (  # noqa: E402
    TrafficDataQuality,
    TrafficIssue,
    TrafficSensorQuality,
    TrafficUbonReportResponse,
)


def _sample_traffic_report(upstream_warning: str | None = None) -> TrafficUbonReportResponse:
    s_in = TrafficSensorRecord(**_sensor_props(sensor_id="TS34879", direction_th="ขาเข้าเมือง"))
    s_out = TrafficSensorRecord(
        **_sensor_props(
            sensor_id="TS34960",
            direction_th="ขาออกเมือง",
            latitude=15.193395,
            longitude=104.87246,
        )
    )
    readings = [
        # วันพุธ 2025-01-01 08:00-09:00 ขาเข้า
        TrafficReadingRecord(
            sensor_id="TS34879",
            period_start=datetime(2025, 1, 1, 8, 0, tzinfo=TH_TZ),
            period_end=datetime(2025, 1, 1, 9, 0, tzinfo=TH_TZ),
            car_count=300,
            motorcycle_count=150,
            heavy_vehicle_count=50,
            avg_speed_kmh=40.0,
        ),
        # วันพุธ 2025-01-01 17:00-18:00 ขาออก (ชั่วโมงพีค, avg_speed_kmh=None ไม่ควรนำไปหารเป็น 0)
        TrafficReadingRecord(
            sensor_id="TS34960",
            period_start=datetime(2025, 1, 1, 17, 0, tzinfo=TH_TZ),
            period_end=datetime(2025, 1, 1, 18, 0, tzinfo=TH_TZ),
            car_count=600,
            motorcycle_count=200,
            heavy_vehicle_count=100,
            avg_speed_kmh=None,
        ),
        # วันเสาร์ 2025-01-04 17:00-18:00 ขาออก
        TrafficReadingRecord(
            sensor_id="TS34960",
            period_start=datetime(2025, 1, 4, 17, 0, tzinfo=TH_TZ),
            period_end=datetime(2025, 1, 4, 18, 0, tzinfo=TH_TZ),
            car_count=300,
            motorcycle_count=50,
            heavy_vehicle_count=50,
            avg_speed_kmh=60.0,
        ),
    ]
    quality = TrafficDataQuality(
        sensors=[
            TrafficSensorQuality(
                sensor_id="TS34879",
                expected_hours=24,
                received_hours=1,
                missing_hours=23,
                out_of_range_count=0,
            ),
            TrafficSensorQuality(
                sensor_id="TS34960",
                expected_hours=48,
                received_hours=2,
                missing_hours=46,
                out_of_range_count=1,
            ),
        ],
        issues=[
            TrafficIssue(
                sensor_id="TS34879",
                period_label="2025-01",
                issue_type="missing_hours_month",
                count=23,
                detail="เดือน 2025-01 ขาดข้อมูล 23 ชั่วโมง",
            )
        ],
    )
    return TrafficUbonReportResponse(
        province="อุบลราชธานี",
        year=2025,
        sensors=[s_in, s_out],
        readings=readings,
        data_quality=quality,
        synced_at=datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc),
        upstream_warning=upstream_warning,
    )


class TrafficViewTests(TestCase):
    @patch("apps.traffic.views.services.get_traffic_ubon_data")
    def test_traffic_view_computes_stats_charts_and_ignores_none_speed(self, mock_svc):
        mock_svc.return_value = (_sample_traffic_report(), "database")

        resp = self.client.get("/traffic/")
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, "traffic/traffic.html")
        mock_svc.assert_called_once_with(year=2025, force_refresh=False)

        html = resp.content.decode("utf-8")
        self.assertIn('href="/traffic/"', html)
        self.assertIn("ปริมาณจราจร (Traffic)", html)

        stats = resp.context["stats"]
        # รถรวม = (300+150+50) + (600+200+100) + (300+50+50) = 500 + 900 + 400 = 1,800 คัน
        self.assertEqual(stats["total_vehicles"], 1800)
        # รถยนต์นั่งรวม = 300 + 600 + 300 = 1,200 คัน (66.7%)
        self.assertEqual(stats["car_share_pct"], 66.7)
        # ความเร็วเฉลี่ยต้องหารเฉพาะ 2 แถวที่มีค่าจริง (40.0 + 60.0) / 2 = 50.0 (ห้ามนับ None เป็น 0)
        self.assertEqual(stats["avg_speed_kmh"], 50.0)
        self.assertEqual(stats["peak_hour_label"], "17:00–18:00 น.")
        self.assertEqual(stats["missing_hours_total"], 69)

        charts = resp.context["charts_payload"]
        self.assertIn("ALL", charts["scopes"])
        self.assertIn("TS34879", charts["scopes"])
        self.assertIn("TS34960", charts["scopes"])
        # ชั่วโมง 02:00 น. ไม่มีข้อมูลเลย ต้องเป็น None ไม่ใช่ 0
        self.assertIsNone(charts["scopes"]["ALL"]["hourly_avg_vehicles"][2])

        daily_rows = resp.context["daily_summary_payload"]
        self.assertEqual(len(daily_rows), 3)
        self.assertTrue(all(r["has_missing_hours"] for r in daily_rows))

    @patch("apps.traffic.views.services.get_traffic_ubon_data")
    def test_traffic_view_refresh_warning_and_error_redaction(self, mock_svc):
        mock_svc.return_value = (
            _sample_traffic_report(upstream_warning="OAuth ช้าชั่วคราว — ใช้ข้อมูลสำรองจาก SQLite"),
            "database",
        )
        resp = self.client.get("/traffic/?refresh=1")
        self.assertEqual(resp.status_code, 200)
        mock_svc.assert_called_once_with(year=2025, force_refresh=True)
        self.assertContains(resp, "OAuth ช้าชั่วคราว — ใช้ข้อมูลสำรองจาก SQLite")

        mock_svc.reset_mock()
        mock_svc.side_effect = RuntimeError(
            f"Auth error client_id={settings.X_API_Key} secret={settings.client_secret} Bearer secret_jwt_token"
        )
        err_resp = self.client.get("/traffic/")
        self.assertEqual(err_resp.status_code, 200)
        self.assertEqual(err_resp.context["data_from"], "error")
        self.assertIsNone(err_resp.context["stats"])
        err_html = err_resp.content.decode("utf-8")
        self.assertIn("[REDACTED]", err_html)
        self.assertNotIn(settings.X_API_Key, err_html)
        self.assertNotIn(settings.client_secret, err_html)
        self.assertNotIn("secret_jwt_token", err_html)
        self.assertNotIn('id="traffic-map"', err_html)

    @patch("apps.traffic.services.time.sleep", return_value=None)
    @patch("apps.traffic.services.http_client.get")
    @patch("apps.traffic.services.http_client.post")
    def test_truncation_guard_preserves_db_and_401_preserves_full_429_retry_budget(
        self, mock_post, mock_get, _sleep
    ):
        mock_post.return_value = _mock_resp(
            {"access_token": "tok_ok", "token_type": "bearer", "expires_in": 300}
        )

        # 1) ซิงค์ข้อมูลตั้งต้น 1 แถวลง DB ก่อน
        def seed_get(url, params=None, headers=None, auth=None):
            if url.endswith("/api/sensors"):
                return _mock_resp(
                    {
                        "type": "FeatureCollection",
                        "features": [
                            _geojson_feature(_sensor_props(installed_date="2025-12-31"))
                        ],
                    }
                )
            return _mock_resp(
                {
                    "sensor_id": "TS34879",
                    "page": 1,
                    "page_size": 1000,
                    "total_items": 1,
                    "total_pages": 1,
                    "items": [_reading_item("2025-12-31 09:00")],
                }
            )

        mock_get.side_effect = seed_get
        services.get_traffic_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(TrafficReading.objects.count(), 1)

        # 2) ต้นทางส่ง total_pages เกิน MAX_PAGES_PER_CHUNK -> ต้องไม่เซฟทับ DB และแจ้งเตือนใน upstream_warning
        def huge_pages_get(url, params=None, headers=None, auth=None):
            if url.endswith("/api/sensors"):
                return _mock_resp(
                    {
                        "type": "FeatureCollection",
                        "features": [
                            _geojson_feature(_sensor_props(installed_date="2025-12-31"))
                        ],
                    }
                )
            return _mock_resp(
                {
                    "sensor_id": "TS34879",
                    "page": 1,
                    "page_size": 10,
                    "total_items": 5000,
                    "total_pages": services.MAX_PAGES_PER_CHUNK + 1,
                    "items": [_reading_item("2025-12-31 10:00")],
                }
            )

        mock_get.side_effect = huge_pages_get
        fallback_rep, src = services.get_traffic_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src, "database")
        self.assertIsNotNone(fallback_rep.upstream_warning)
        self.assertEqual(TrafficReading.objects.count(), 1)

        # 3) เจอ 401 (refresh token) ตามด้วย 429 สองครั้ง แล้วครั้งถัดไป 200 OK -> ต้องผ่านเพราะโควต้า retry 429 แยกจาก 401
        seq = iter(
            [
                RuntimeError('HTTP Error 401: {"detail":"token_expired"}'),
                RuntimeError("HTTP Error 429: rate limit 1"),
                RuntimeError("HTTP Error 429: rate limit 2"),
                _mock_resp(
                    {
                        "type": "FeatureCollection",
                        "features": [
                            _geojson_feature(_sensor_props(installed_date="2025-12-31"))
                        ],
                    }
                ),
                _mock_resp(
                    {
                        "sensor_id": "TS34879",
                        "page": 1,
                        "page_size": 1000,
                        "total_items": 1,
                        "total_pages": 1,
                        "items": [_reading_item("2025-12-31 11:00")],
                    }
                ),
            ]
        )

        def seq_get(url, params=None, headers=None, auth=None):
            val = next(seq)
            if isinstance(val, Exception):
                raise val
            return val

        mock_get.side_effect = seq_get
        ok_rep, ok_src = services.get_traffic_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(ok_src, "api")
        self.assertIsNone(ok_rep.upstream_warning)

    @patch("apps.traffic.views.services.get_traffic_ubon_data")
    def test_view_partial_null_vehicles_and_single_sensor_missing_hour_unbiased(
        self, mock_svc
    ):
        s_in = TrafficSensorRecord(**_sensor_props(sensor_id="TS34879", direction_th="ขาเข้าเมือง"))
        s_out = TrafficSensorRecord(
            **_sensor_props(
                sensor_id="TS34960",
                direction_th="ขาออกเมือง",
                latitude=15.193395,
                longitude=104.87246,
            )
        )
        readings = [
            # TS34879 มีข้อมูล 08:00 ทั้งวันที่ 1 และ 2 ม.ค. (เฉลี่ย = 500.0)
            TrafficReadingRecord(
                sensor_id="TS34879",
                period_start=datetime(2025, 1, 1, 8, 0, tzinfo=TH_TZ),
                period_end=datetime(2025, 1, 1, 9, 0, tzinfo=TH_TZ),
                car_count=300,
                motorcycle_count=150,
                heavy_vehicle_count=50,
                avg_speed_kmh=50.0,
            ),
            TrafficReadingRecord(
                sensor_id="TS34879",
                period_start=datetime(2025, 1, 2, 8, 0, tzinfo=TH_TZ),
                period_end=datetime(2025, 1, 2, 9, 0, tzinfo=TH_TZ),
                car_count=300,
                motorcycle_count=150,
                heavy_vehicle_count=50,
                avg_speed_kmh=50.0,
            ),
            # TS34960 มีข้อมูล 08:00 เฉพาะวันที่ 1 ม.ค. = 700 คัน (วันที่ 2 ม.ค. ขาดหาย!)
            TrafficReadingRecord(
                sensor_id="TS34960",
                period_start=datetime(2025, 1, 1, 8, 0, tzinfo=TH_TZ),
                period_end=datetime(2025, 1, 1, 9, 0, tzinfo=TH_TZ),
                car_count=500,
                motorcycle_count=150,
                heavy_vehicle_count=50,
                avg_speed_kmh=52.0,
            ),
            # วันที่ 3 ม.ค. 09:00 car_count เป็น None (ผิดปกติ) แต่ moto/heavy มีค่า -> total_vehicles ต้องเป็น None
            TrafficReadingRecord(
                sensor_id="TS34879",
                period_start=datetime(2025, 1, 3, 9, 0, tzinfo=TH_TZ),
                period_end=datetime(2025, 1, 3, 10, 0, tzinfo=TH_TZ),
                car_count=None,
                motorcycle_count=40,
                heavy_vehicle_count=10,
                avg_speed_kmh=55.0,
            ),
        ]
        rep = TrafficUbonReportResponse(
            province="อุบลราชธานี",
            year=2025,
            sensors=[s_in, s_out],
            readings=readings,
            data_quality=TrafficDataQuality(),
        )
        mock_svc.return_value = (rep, "database")

        resp = self.client.get("/traffic/")
        self.assertEqual(resp.status_code, 200)
        charts = resp.context["charts_payload"]
        # ชั่วโมง 08:00 ของ ALL ต้องเป็น 500.0 + 700.0 = 1200.0 (ไม่ถูกดึงลงเป็น 850.0 เพราะ TS34960 ขาดวันที่ 2 ม.ค.)
        self.assertEqual(charts["scopes"]["ALL"]["hourly_avg_vehicles"][8], 1200.0)
        # ชั่วโมง 09:00 มีเฉพาะแถวที่ car_count=None จึงห้ามนับเป็น 50.0 คัน
        self.assertIsNone(charts["scopes"]["ALL"]["hourly_avg_vehicles"][9])

        # ในตารางรายวัน วันที่ 2025-01-03 ของ TS34879 มี car_count=None ทั้งวัน -> ต้องเป็น None ไม่ใช่ 0
        by_date = {
            (r["obs_date"], r["sensor_id"]): r
            for r in resp.context["daily_summary_payload"]
        }
        self.assertIsNone(by_date[("2025-01-03", "TS34879")]["car_count"])
        self.assertIsNone(by_date[("2025-01-03", "TS34879")]["total_vehicles"])
        self.assertEqual(by_date[("2025-01-03", "TS34879")]["motorcycle_count"], 40)
