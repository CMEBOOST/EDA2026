from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase
from pydantic import ValidationError

from core.schemas import WeatherDailyRecord, WeatherStationRecord

from .models import WeatherDaily, WeatherStation


def _station_dict(**overrides):
    data = {
        "station_id": "ST135",
        "station_name": "สถานีตรวจอากาศวารินชำราบ",
        "province_name_th": "อุบลราชธานี",
        "district_th": "วารินชำราบ",
        "latitude": 15.195969,
        "longitude": 104.858878,
        "elevation_m": 143,
        "opened_date": "2019-06-29",
        "closed_date": None,
        "has_pm25_sensor": True,
    }
    data.update(overrides)
    return data


class WeatherSchemaAndModelTests(TestCase):
    def test_daily_record_converts_minus_999_to_none(self):
        rec = WeatherDailyRecord(
            station_id="ST135",
            obs_date="2025-01-01",
            temp_max_c=-999,
            temp_min_c=23.2,
            rainfall_mm=-999.0,
            pm25_ugm3=16.0,
        )
        self.assertIsNone(rec.temp_max_c)
        self.assertIsNone(rec.rainfall_mm)
        self.assertEqual(rec.temp_min_c, 23.2)
        self.assertEqual(rec.pm25_ugm3, 16.0)
        self.assertEqual(rec.obs_date, date(2025, 1, 1))

    def test_station_record_rejects_out_of_thailand_coordinates(self):
        with self.assertRaises(ValidationError):
            WeatherStationRecord(**_station_dict(latitude=40.0))

    def test_daily_unique_per_station_and_date(self):
        rec = WeatherStationRecord(**_station_dict())
        station = WeatherStation.objects.create(**rec.model_dump())
        WeatherDaily.objects.create(station=station, obs_date=date(2025, 1, 1))
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WeatherDaily.objects.create(station=station, obs_date=date(2025, 1, 1))


# ---------------------------------------------------------------------------
# Task 2: parser + service
# ---------------------------------------------------------------------------
from datetime import timedelta  # noqa: E402
from unittest.mock import MagicMock, patch  # noqa: E402

from django.core.cache import cache  # noqa: E402

from core.settings import settings  # noqa: E402

from . import parsers, services  # noqa: E402
from .models import WeatherSyncMeta  # noqa: E402


def _obs(d: date, **overrides):
    row = {
        "obs_date": d.isoformat(),
        "temp_max_c": 31.0,
        "temp_min_c": 22.0,
        "rainfall_mm": 0.0,
        "pm25_ugm3": 15.0,
    }
    row.update(overrides)
    return row


def _daily_payload(station_id: str, start: date, end: date, skip=()):
    rows = []
    d = start
    while d <= end:
        if d not in skip:
            rows.append(_obs(d))
        d += timedelta(days=1)
    return {
        "station_id": station_id,
        "units": {"temp": "°C", "rainfall": "mm", "pm25": "µg/m³"},
        "missing_value": -999,
        "observations": rows,
    }


def _resp(payload):
    r = MagicMock()
    r.json.return_value = payload
    return r


class WeatherParserTests(TestCase):
    def test_month_chunks_2025(self):
        chunks = parsers.month_chunks(date(2025, 1, 1), date(2025, 12, 31))
        self.assertEqual(len(chunks), 12)
        self.assertEqual(chunks[0], (date(2025, 1, 1), date(2025, 1, 31)))
        self.assertEqual(chunks[1][1], date(2025, 2, 28))
        self.assertEqual(chunks[-1], (date(2025, 12, 1), date(2025, 12, 31)))
        for s, e in chunks:
            self.assertLessEqual((e - s).days + 1, 31)

    def test_month_chunks_respects_opened_mid_year(self):
        self.assertEqual(
            parsers.month_chunks(date(2025, 6, 15), date(2025, 7, 31)),
            [(date(2025, 6, 15), date(2025, 6, 30)), (date(2025, 7, 1), date(2025, 7, 31))],
        )

    def test_parse_stations_filters_province_and_rejects_non_list(self):
        payload = [
            _station_dict(),
            _station_dict(station_id="ST105", province_name_th="ปทุมธานี", latitude=14.04, longitude=100.41),
        ]
        records = parsers.parse_stations(payload, province="อุบลราชธานี")
        self.assertEqual([r.station_id for r in records], ["ST135"])
        with self.assertRaises(ValueError):
            parsers.parse_stations({"data": payload}, province="อุบลราชธานี")

    def test_parse_daily_flags_duplicate_out_of_range_and_negative_values(self):
        start, end = date(2025, 1, 1), date(2025, 1, 31)
        payload = {
            "observations": [
                _obs(date(2025, 1, 1)),
                _obs(date(2025, 1, 1), temp_max_c=40.0),  # ซ้ำ
                _obs(date(2025, 2, 5)),  # นอกช่วงที่ขอ
                _obs(date(2025, 1, 2), rainfall_mm=-3.0),  # ค่าติดลบที่ไม่ใช่ -999
                _obs(date(2025, 1, 3), temp_min_c=35.0, temp_max_c=30.0),  # min > max
                _obs(date(2025, 1, 4), pm25_ugm3=-999),  # วัดไม่ได้
            ]
        }
        records, issues = parsers.parse_daily(payload, "ST135", start, end)
        dates = [r.obs_date for r in records]
        self.assertEqual(dates, [date(2025, 1, 1), date(2025, 1, 2), date(2025, 1, 3), date(2025, 1, 4)])
        by_date = {r.obs_date: r for r in records}
        self.assertEqual(by_date[date(2025, 1, 1)].temp_max_c, 31.0)  # เก็บแถวแรก
        self.assertIsNone(by_date[date(2025, 1, 2)].rainfall_mm)
        self.assertIsNone(by_date[date(2025, 1, 3)].temp_min_c)
        self.assertIsNone(by_date[date(2025, 1, 3)].temp_max_c)
        self.assertIsNone(by_date[date(2025, 1, 4)].pm25_ugm3)
        types = {i.issue_type for i in issues}
        self.assertEqual(
            types,
            {"duplicate_day", "out_of_requested_range", "out_of_range"},
        )
        # -999 ไม่ใช่ issue ราย-แถว แต่ถูกนับใน build_quality
        self.assertFalse(any(i.issue_type == "missing_value" for i in issues))

    def test_parse_daily_rejects_non_list_observations(self):
        with self.assertRaises(ValueError):
            parsers.parse_daily({"observations": None}, "ST135", date(2025, 1, 1), date(2025, 1, 31))
        with self.assertRaises(ValueError):
            parsers.parse_daily([], "ST135", date(2025, 1, 1), date(2025, 1, 31))

    def test_parse_daily_rejects_mismatched_station_id(self):
        payload = _daily_payload("ST999", date(2025, 1, 1), date(2025, 1, 3))
        with self.assertRaises(ValueError):
            parsers.parse_daily(payload, "ST135", date(2025, 1, 1), date(2025, 1, 3))

    def test_build_quality_counts_missing_day_and_values(self):
        station = WeatherStationRecord(**_station_dict())
        payload = _daily_payload("ST135", date(2025, 1, 1), date(2025, 1, 31), skip={date(2025, 1, 10)})
        payload["observations"][0]["pm25_ugm3"] = -999
        records, issues = parsers.parse_daily(payload, "ST135", date(2025, 1, 1), date(2025, 1, 31))
        quality = parsers.build_quality(
            [station], records, issues, start=date(2025, 1, 1), end=date(2025, 1, 31)
        )
        sq = quality.stations[0]
        self.assertEqual(sq.expected_days, 31)
        self.assertEqual(sq.received_days, 30)
        self.assertEqual(sq.missing_days, 1)
        self.assertEqual(sq.missing_values["pm25_ugm3"], 1)
        self.assertEqual(sq.missing_values["temp_max_c"], 0)
        missing = [i for i in quality.issues if i.issue_type == "missing_day"]
        self.assertEqual([i.obs_date for i in missing], [date(2025, 1, 10)])

    def test_active_range_clamps_opened_and_closed_dates(self):
        st = WeatherStationRecord(**_station_dict(opened_date="2025-06-15", closed_date="2025-08-01"))
        self.assertEqual(
            parsers.active_range(st, date(2025, 1, 1), date(2025, 12, 31)),
            (date(2025, 6, 15), date(2025, 8, 1)),
        )
        closed_before = WeatherStationRecord(**_station_dict(closed_date="2024-12-31"))
        self.assertIsNone(parsers.active_range(closed_before, date(2025, 1, 1), date(2025, 12, 31)))


UBON_A = _station_dict()
UBON_B = _station_dict(
    station_id="ST376",
    station_name="สถานีตรวจอากาศเมืองอุบลราชธานี",
    district_th="เมืองอุบลราชธานี",
    latitude=15.251713,
    longitude=104.850537,
    opened_date="2018-03-03",
)
OTHER = _station_dict(
    station_id="ST105", province_name_th="ปทุมธานี", latitude=14.04, longitude=100.41
)


def _fake_get_factory(fail_on_call: int | None = None, fail_message: str = ""):
    calls = {"n": 0}

    def fake_get(url, params=None, headers=None, auth=None):
        calls["n"] += 1
        if fail_on_call is not None and calls["n"] == fail_on_call:
            raise RuntimeError(fail_message)
        if url.endswith("/data/stations"):
            return _resp([UBON_A, UBON_B, OTHER])
        start = date.fromisoformat(params["start"])
        end = date.fromisoformat(params["end"])
        skip = {date(2025, 1, 10)} if params["station_id"] == "ST135" else set()
        return _resp(_daily_payload(params["station_id"], start, end, skip=skip))

    return fake_get


class WeatherServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch("apps.weather.services.time.sleep", return_value=None)
    @patch("apps.weather.services.http_client.get")
    def test_full_sync_filters_ubon_and_persists(self, mock_get, _sleep):
        mock_get.side_effect = _fake_get_factory()
        report, data_from = services.get_weather_ubon_data(year=2025, force_refresh=True)

        self.assertEqual(data_from, "api")
        self.assertEqual(mock_get.call_count, 1 + 2 * 12)
        for call in mock_get.call_args_list:
            params = call.kwargs.get("params") or {}
            self.assertEqual(params.get("appid"), settings.X_API_Key)
            if "start" in params:
                span = date.fromisoformat(params["end"]) - date.fromisoformat(params["start"])
                self.assertLessEqual(span.days + 1, 31)
        self.assertEqual(WeatherStation.objects.count(), 2)
        self.assertEqual(WeatherDaily.objects.count(), 365 * 2 - 1)
        self.assertEqual({s.station_id for s in report.stations}, {"ST135", "ST376"})
        q = {s.station_id: s for s in report.data_quality.stations}
        self.assertEqual(q["ST135"].missing_days, 1)
        self.assertEqual(q["ST376"].missing_days, 0)
        meta = WeatherSyncMeta.objects.get(province="อุบลราชธานี", year=2025)
        self.assertEqual(meta.daily_count, 729)

    @patch("apps.weather.services.time.sleep", return_value=None)
    @patch("apps.weather.services.http_client.get")
    def test_second_call_loads_from_db_without_http(self, mock_get, _sleep):
        mock_get.side_effect = _fake_get_factory()
        services.get_weather_ubon_data(year=2025, force_refresh=True)
        cache.clear()
        mock_get.reset_mock()

        report, data_from = services.get_weather_ubon_data(year=2025)
        self.assertEqual(data_from, "database")
        mock_get.assert_not_called()
        self.assertEqual(len(report.daily), 729)
        q = {s.station_id: s for s in report.data_quality.stations}
        self.assertEqual(q["ST135"].missing_days, 1)

    @patch("apps.weather.services.time.sleep", return_value=None)
    @patch("apps.weather.services.http_client.get")
    def test_failure_mid_sync_preserves_db_and_redacts_key(self, mock_get, _sleep):
        mock_get.side_effect = _fake_get_factory()
        services.get_weather_ubon_data(year=2025, force_refresh=True)
        before = WeatherDaily.objects.count()

        mock_get.reset_mock()
        mock_get.side_effect = _fake_get_factory(
            fail_on_call=5,
            fail_message=f"HTTP Error 500 จาก https://x/data/daily?appid={settings.X_API_Key}",
        )
        report, data_from = services.get_weather_ubon_data(year=2025, force_refresh=True)

        self.assertEqual(data_from, "database")
        self.assertEqual(WeatherDaily.objects.count(), before)
        self.assertIn("[REDACTED]", report.upstream_warning)
        self.assertNotIn(settings.X_API_Key, report.upstream_warning)

    @patch("apps.weather.services.time.sleep", return_value=None)
    @patch("apps.weather.services.http_client.get")
    def test_retries_on_429(self, mock_get, mock_sleep):
        inner = _fake_get_factory()
        state = {"raised": False}

        def flaky(url, params=None, headers=None, auth=None):
            if not state["raised"] and url.endswith("/data/daily"):
                state["raised"] = True
                raise RuntimeError("HTTP Error 429 จาก https://x/data/daily: Too Many Requests")
            return inner(url, params=params, headers=headers, auth=auth)

        mock_get.side_effect = flaky
        _, data_from = services.get_weather_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(data_from, "api")
        self.assertTrue(mock_sleep.called)

    @patch("apps.weather.services.time.sleep", return_value=None)
    @patch("apps.weather.services.http_client.get")
    def test_empty_db_and_api_failure_raises_runtime_error(self, mock_get, _sleep):
        mock_get.side_effect = RuntimeError(
            f"HTTP Error 401 จาก https://x/data/stations?appid={settings.X_API_Key}"
        )
        with self.assertRaises(RuntimeError) as ctx:
            services.get_weather_ubon_data(year=2025, force_refresh=True)
        self.assertNotIn(settings.X_API_Key, str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)
        self.assertTrue(ctx.exception.__suppress_context__)


# ---------------------------------------------------------------------------
# View & Dashboard UI Tests
# ---------------------------------------------------------------------------
from datetime import datetime, timezone  # noqa: E402

from core.schemas import (  # noqa: E402
    WeatherDataQuality,
    WeatherIssue,
    WeatherStationQuality,
    WeatherUbonReportResponse,
)


def _sample_weather_report(upstream_warning: str | None = None) -> WeatherUbonReportResponse:
    stations = [
        WeatherStationRecord(**UBON_A),  # ST135 วารินชำราบ
        WeatherStationRecord(**UBON_B),  # ST376 เมืองอุบลราชธานี
    ]
    daily = [
        WeatherDailyRecord(
            station_id="ST376",
            obs_date=date(2025, 1, 1),
            temp_max_c=34.0,
            temp_min_c=22.0,
            rainfall_mm=0.0,
            pm25_ugm3=20.0,
        ),
        WeatherDailyRecord(
            station_id="ST376",
            obs_date=date(2025, 3, 10),
            temp_max_c=38.0,
            temp_min_c=24.0,
            rainfall_mm=40.0,
            pm25_ugm3=60.0,
        ),
        WeatherDailyRecord(
            station_id="ST376",
            obs_date=date(2025, 3, 11),
            temp_max_c=36.0,
            temp_min_c=23.0,
            rainfall_mm=10.0,
            pm25_ugm3=-999,  # -> None
        ),
        WeatherDailyRecord(
            station_id="ST135",
            obs_date=date(2025, 1, 1),
            temp_max_c=32.0,
            temp_min_c=20.0,
            rainfall_mm=0.0,
            pm25_ugm3=30.0,
        ),
    ]
    quality = WeatherDataQuality(
        stations=[
            WeatherStationQuality(
                station_id="ST135",
                expected_days=2,
                received_days=1,
                missing_days=1,
                missing_values={"temp_max_c": 0, "temp_min_c": 0, "rainfall_mm": 0, "pm25_ugm3": 0},
            ),
            WeatherStationQuality(
                station_id="ST376",
                expected_days=3,
                received_days=3,
                missing_days=0,
                missing_values={"temp_max_c": 0, "temp_min_c": 0, "rainfall_mm": 0, "pm25_ugm3": 1},
            ),
        ],
        issues=[
            WeatherIssue(
                station_id="ST135",
                obs_date=date(2025, 1, 2),
                issue_type="missing_day",
                detail="ไม่มีแถวข้อมูลของวันนี้ (ไม่เติมค่า)",
            )
        ],
    )
    return WeatherUbonReportResponse(
        province="อุบลราชธานี",
        year=2025,
        stations=stations,
        daily=daily,
        data_quality=quality,
        synced_at=datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc),
        upstream_warning=upstream_warning,
    )


class WeatherViewTests(TestCase):
    @patch("apps.weather.views.services.get_weather_ubon_data")
    def test_weather_view_computes_stats_ignores_none_in_averages_and_renders_sidebar(
        self, mock_svc
    ):
        mock_svc.return_value = (_sample_weather_report(), "database")

        resp = self.client.get("/weather/")
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, "weather/weather.html")
        mock_svc.assert_called_once_with(year=2025, force_refresh=False)

        html = resp.content.decode("utf-8")
        self.assertIn('href="/weather/"', html)
        self.assertIn("สภาพอากาศและฝุ่น PM2.5", html)

        stats = resp.context["stats"]
        self.assertEqual(stats["station_count"], 2)
        self.assertEqual(stats["daily_count"], 4)
        self.assertEqual(stats["expected_days_total"], 5)
        self.assertEqual(stats["missing_days_total"], 1)
        self.assertEqual(stats["missing_values_total"], 1)
        # ค่าเฉลี่ย PM2.5 ต้องหาร 3 แถวที่มีค่าจริง (20 + 60 + 30) / 3 = 36.7 (ห้ามนับ None เป็น 0)
        self.assertEqual(stats["avg_pm25_ugm3"], 36.7)
        self.assertEqual(stats["pm25_exceed_days"], 1)
        self.assertEqual(stats["rainy_station_days"], 2)
        self.assertEqual(stats["heavy_rain_days"], 1)
        self.assertEqual(stats["max_temp_c"], 38.0)

        charts = resp.context["charts_payload"]
        self.assertIn("ALL", charts["scopes"])
        self.assertIn("ST376", charts["scopes"])
        self.assertIn("ST135", charts["scopes"])
        # เดือน ก.พ. (index 1) ไม่มีข้อมูลเลย ต้องเป็น None ไม่ใช่ 0
        self.assertIsNone(charts["scopes"]["ST376"]["avg_pm25"][1])
        # เดือน มี.ค. (index 2) ของ ST376 มี 60.0 และ None -> ค่าเฉลี่ยต้องเป็น 60.0
        self.assertEqual(charts["scopes"]["ST376"]["avg_pm25"][2], 60.0)

        daily_payload = resp.context["daily_payload"]
        by_key = {(r["station_id"], r["obs_date"]): r for r in daily_payload}
        self.assertEqual(by_key[("ST376", "2025-01-01")]["rainfall_mm"], 0.0)
        self.assertIsNone(by_key[("ST376", "2025-03-11")]["pm25_ugm3"])
        self.assertTrue(by_key[("ST376", "2025-03-11")]["has_missing_value"])

    @patch("apps.weather.views.services.get_weather_ubon_data")
    def test_weather_view_refresh_warning_and_error_redaction(self, mock_svc):
        mock_svc.return_value = (
            _sample_weather_report(upstream_warning="API ขัดข้องชั่วคราว — ใช้ข้อมูลจาก SQLite"),
            "database",
        )
        resp = self.client.get("/weather/?refresh=1")
        self.assertEqual(resp.status_code, 200)
        mock_svc.assert_called_once_with(year=2025, force_refresh=True)
        self.assertContains(resp, "API ขัดข้องชั่วคราว — ใช้ข้อมูลจาก SQLite")

        mock_svc.reset_mock()
        mock_svc.side_effect = RuntimeError(
            f"เชื่อมต่อล้มเหลว appid={settings.X_API_Key}"
        )
        err_resp = self.client.get("/weather/")
        self.assertEqual(err_resp.status_code, 200)
        self.assertEqual(err_resp.context["data_from"], "error")
        self.assertIsNone(err_resp.context["stats"])
        err_html = err_resp.content.decode("utf-8")
        self.assertIn("[REDACTED]", err_html)
        self.assertNotIn(settings.X_API_Key, err_html)
        self.assertNotIn('id="weather-map"', err_html)

    @patch("apps.weather.services.time.sleep", return_value=None)
    @patch("apps.weather.services.http_client.get")
    def test_stale_station_removed_on_resync_and_url_encoded_appid_redacted(
        self, mock_get, _sleep
    ):
        # รอบแรกซิงค์ 2 สถานี (ST135, ST376)
        mock_get.side_effect = _fake_get_factory()
        services.get_weather_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(WeatherStation.objects.count(), 2)

        # รอบสองต้นทางเหลือเฉพาะ ST376 -> ST135 ต้องถูกลบไม่ค้างเป็นผีใน DB
        def only_st376(url, params=None, headers=None, auth=None):
            if url.endswith("/data/stations"):
                return _resp([UBON_B])
            start = date.fromisoformat(params["start"])
            end = date.fromisoformat(params["end"])
            return _resp(_daily_payload(params["station_id"], start, end))

        mock_get.side_effect = only_st376
        services.get_weather_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(
            list(WeatherStation.objects.values_list("station_id", flat=True)),
            ["ST376"],
        )
        cache.clear()
        reloaded, _ = services.get_weather_ubon_data(year=2025)
        self.assertEqual([s.station_id for s in reloaded.stations], ["ST376"])

        # ทดสอบกรณี httpx เข้ารหัส URL ของ appid เป็น %2B / %3D ไม่ตรงกับ string ดิบ
        mock_get.side_effect = RuntimeError(
            "Network error ไปยัง https://x/data/daily?station_id=ST376&appid=raw%2Bencoded%3Dsecret"
        )
        fallback_rep, _ = services.get_weather_ubon_data(year=2025, force_refresh=True)
        self.assertIn("appid=[REDACTED]", fallback_rep.upstream_warning)
        self.assertNotIn("raw%2Bencoded%3Dsecret", fallback_rep.upstream_warning)

    @patch("apps.weather.views.services.get_weather_ubon_data")
    def test_weather_view_preserves_none_when_all_missing_and_excludes_null_rain_station_from_denom(
        self, mock_svc
    ):
        st_a = WeatherStationRecord(**{**UBON_A, "elevation_m": None})  # ST135
        st_b = WeatherStationRecord(**UBON_B)  # ST376
        daily = [
            # ST376 มีฝน 30.0 มม. แต่ค่าอื่นวัดไม่ได้ทั้งหมด
            WeatherDailyRecord(
                station_id="ST376",
                obs_date=date(2025, 1, 5),
                temp_max_c=-999,
                temp_min_c=-999,
                rainfall_mm=30.0,
                pm25_ugm3=-999,
            ),
            # ST135 วัดไม่ได้ทุกค่าในเดือน ม.ค. (rainfall_mm เป็น None)
            WeatherDailyRecord(
                station_id="ST135",
                obs_date=date(2025, 1, 5),
                temp_max_c=-999,
                temp_min_c=-999,
                rainfall_mm=-999,
                pm25_ugm3=-999,
            ),
        ]
        rep = WeatherUbonReportResponse(
            province="อุบลราชธานี",
            year=2025,
            stations=[st_a, st_b],
            daily=daily,
            data_quality=WeatherDataQuality(),
        )
        mock_svc.return_value = (rep, "database")

        resp = self.client.get("/weather/")
        self.assertEqual(resp.status_code, 200)
        stats = resp.context["stats"]
        # ห้ามแปลง None เป็น 0.0 ปลอมเมื่อไม่มีค่าที่วัดได้เลย
        self.assertIsNone(stats["avg_pm25_ugm3"])
        self.assertIsNone(stats["max_pm25_ugm3"])
        self.assertIsNone(stats["avg_temp_max"])
        self.assertIsNone(stats["max_temp_c"])
        # ฝนสะสมเฉลี่ยต่อสถานี และฝนเดือน ม.ค. ของ ALL ต้องหารเฉพาะสถานีที่มีข้อมูลฝนจริง (1 สถานี = 30.0 ไม่ใช่ 15.0)
        self.assertEqual(stats["avg_annual_rain_mm"], 30.0)
        self.assertEqual(
            resp.context["charts_payload"]["scopes"]["ALL"]["total_rain_mm"][0],
            30.0,
        )
        html = resp.content.decode("utf-8")
        self.assertNotIn("สูง  ม.", html)

        # ทดสอบการลบ appid ที่ถูก URL-encode ในหน้า Error ของ View
        mock_svc.side_effect = RuntimeError(
            "Timeout https://x/data/stations?appid=enc%2Bkey%3D123"
        )
        err_html = self.client.get("/weather/").content.decode("utf-8")
        self.assertIn("appid=[REDACTED]", err_html)
        self.assertNotIn("enc%2Bkey%3D123", err_html)
