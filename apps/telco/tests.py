from datetime import date, datetime, timedelta, timezone

from django.db import IntegrityError, transaction
from django.test import TestCase
from pydantic import ValidationError

from core.schemas import TelcoFileEntry, TelcoFootfallRecord, TelcoTowerRecord

from .models import TelcoFootfall, TelcoTower

TH_TZ = timezone(timedelta(hours=7))


def _tower_dict(**overrides):
    data = {
        "tower_id": "CT340067",
        "operator": "ผู้ให้บริการ C",
        "technology": "4G",
        "latitude": 15.195249,
        "longitude": 104.872324,
        "installed_date": "2016-06-20",
    }
    data.update(overrides)
    return data


class TelcoSchemaAndModelTests(TestCase):
    def test_tower_record_extracts_province_code_and_validates_coordinates(self):
        rec = TelcoTowerRecord(**_tower_dict())
        self.assertEqual(rec.province_code, "34")
        self.assertEqual(rec.installed_date, date(2016, 6, 20))

        with self.assertRaises(ValidationError):
            TelcoTowerRecord(**_tower_dict(tower_id="BAD_ID"))
        with self.assertRaises(ValidationError):
            TelcoTowerRecord(**_tower_dict(latitude=45.0))
        with self.assertRaises(ValidationError):
            TelcoTowerRecord(**_tower_dict(latitude=True))

    def test_file_entry_guards_filename_and_footfall_supports_null_not_bool(self):
        valid_file = TelcoFileEntry(name="footfall_20250115.jsonl.gz", date_utc="2025-01-15")
        self.assertEqual(valid_file.date_utc, date(2025, 1, 15))

        with self.assertRaises(ValidationError):
            TelcoFileEntry(name="../footfall_20250115.jsonl.gz", date_utc="2025-01-15")

        masked = TelcoFootfallRecord(
            tower_id="CT340067",
            hour_start=datetime(2025, 1, 15, 7, 0, tzinfo=TH_TZ),
            active_users=None,
        )
        self.assertIsNone(masked.active_users)

        with self.assertRaises(ValidationError):
            TelcoFootfallRecord(
                tower_id="CT340067",
                hour_start=datetime(2025, 1, 15, 7, 0, tzinfo=TH_TZ),
                active_users=True,
            )

    def test_footfall_model_unique_per_tower_and_hour_start(self):
        t_rec = TelcoTowerRecord(**_tower_dict())
        tower = TelcoTower.objects.create(**t_rec.model_dump())
        hs = datetime(2025, 1, 1, 0, 0, tzinfo=TH_TZ)
        TelcoFootfall.objects.create(tower=tower, hour_start=hs, active_users=500)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TelcoFootfall.objects.create(tower=tower, hour_start=hs, active_users=600)


# ---------------------------------------------------------------------------
# Task 2: Gzip JSONL Parser & 503-Resilient Service Tests
# ---------------------------------------------------------------------------
import gzip  # noqa: E402
import json  # noqa: E402
from unittest.mock import MagicMock, patch  # noqa: E402

from django.core.cache import cache  # noqa: E402

from core.settings import settings  # noqa: E402

from . import parsers, services  # noqa: E402
from .models import TelcoSyncMeta  # noqa: E402


def _gz_jsonl(rows: list[dict]) -> bytes:
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    return gzip.compress(text.encode("utf-8"))


class TelcoParserTests(TestCase):
    def test_parse_towers_filters_ct34_and_rejects_non_list(self):
        payload = [
            _tower_dict(tower_id="CT340067"),
            _tower_dict(tower_id="CT100001", latitude=13.681243, longitude=100.591241),
        ]
        towers = parsers.parse_towers(payload, province_code="34")
        self.assertEqual([t.tower_id for t in towers], ["CT340067"])

        with self.assertRaises(ValueError):
            parsers.parse_towers({"data": payload}, province_code="34")

    def test_select_files_for_thai_year_includes_prev_dec_31_and_flags_missing(self):
        payload = [
            {"name": "footfall_20231231.jsonl.gz", "date_utc": "2023-12-31"},
            {"name": "footfall_20241231.jsonl.gz", "date_utc": "2024-12-31"},
            {"name": "footfall_20250101.jsonl.gz", "date_utc": "2025-01-01"},
        ]
        selected, missing_files, issues = parsers.select_files_for_thai_year(payload, year=2025)
        self.assertEqual(
            [f.name for f in selected],
            ["footfall_20241231.jsonl.gz", "footfall_20250101.jsonl.gz"],
        )
        # ปี 2025 ต้องคาดหวัง 366 ไฟล์ (2024-12-31 ถึง 2025-12-31) -> หายไป 364 ไฟล์
        self.assertEqual(len(missing_files), 364)
        self.assertTrue(any(i.issue_type == "missing_file" for i in issues))

    def test_parse_footfall_gzip_handles_thai_year_boundary_nulls_and_corrupt_bytes(self):
        gz = _gz_jsonl(
            [
                # 2024-12-31 23:00+07:00 -> อยู่ปีไทย 2024 ต้องตัดออก
                {"tower_id": "CT340067", "hour_start": "2024-12-31T16:00:00Z", "active_users": 400},
                # 2025-01-01 00:00+07:00 -> ชั่วโมงแรกของปีไทย 2025 ต้องเก็บ!
                {"tower_id": "CT340067", "hour_start": "2024-12-31T17:00:00Z", "active_users": 500},
                # active_users เป็น null (ถูกปิดบังตามเกณฑ์ความเป็นส่วนตัว) -> ต้องเก็บเป็น None
                {"tower_id": "CT340067", "hour_start": "2024-12-31T18:00:00Z", "active_users": None},
                # ค่าติดลบผิดปกติ -> แปลงเป็น None + issue out_of_range
                {"tower_id": "CT340067", "hour_start": "2024-12-31T19:00:00Z", "active_users": -12},
                # เสาจังหวัดอื่น -> ข้าม
                {"tower_id": "CT100001", "hour_start": "2024-12-31T17:00:00Z", "active_users": 999},
            ]
        )
        records, issues = parsers.parse_footfall_gzip_bytes(
            gz,
            file_name="footfall_20241231.jsonl.gz",
            target_tower_ids={"CT340067"},
            year=2025,
        )
        self.assertEqual(len(records), 3)
        self.assertEqual(records[0].hour_start, datetime(2025, 1, 1, 0, 0, tzinfo=TH_TZ))
        self.assertEqual(records[0].active_users, 500)
        self.assertIsNone(records[1].active_users)
        self.assertIsNone(records[2].active_users)
        self.assertEqual([i.issue_type for i in issues], ["out_of_range"])

        with self.assertRaises(ValueError):
            parsers.parse_footfall_gzip_bytes(
                b"not-valid-gzip", "footfall_20250101.jsonl.gz", {"CT340067"}, 2025
            )
        with self.assertRaises(ValueError):
            parsers.parse_footfall_gzip_bytes(
                gzip.compress(b"{broken_json\n"),
                "footfall_20250101.jsonl.gz",
                {"CT340067"},
                2025,
            )

    def test_build_quality_separates_suppressed_hours_from_missing_hours(self):
        tower = TelcoTowerRecord(**_tower_dict(installed_date="2025-12-31"))
        readings = [
            TelcoFootfallRecord(
                tower_id="CT340067",
                hour_start=datetime(2025, 12, 31, h, 0, tzinfo=TH_TZ),
                active_users=(None if h < 2 else 120),
            )
            for h in range(20)  # ได้รับ 20 ชม. (เป็น null 2 ชม., มีค่า 18 ชม., ขาดหาย 4 ชม.)
        ]
        q = parsers.build_quality(
            towers=[tower],
            readings=readings,
            issues=[],
            year=2025,
            expected_files=366,
            fetched_files=366,
            missing_files=[],
        )
        tq = q.towers[0]
        self.assertEqual(tq.expected_hours, 24)
        self.assertEqual(tq.received_hours, 20)
        self.assertEqual(tq.valid_hours, 18)
        self.assertEqual(tq.suppressed_hours, 2)
        self.assertEqual(tq.missing_hours, 4)


def _http_json_resp(payload):
    m = MagicMock()
    m.json.return_value = payload
    return m


def _http_bytes_resp(raw: bytes):
    m = MagicMock()
    m.content = raw
    return m


class TelcoServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    @patch("apps.telco.services.time.sleep", return_value=None)
    @patch("apps.telco.services.http_client.get")
    def test_retries_random_503_persists_thai_tz_and_reloads_from_db(
        self, mock_get, mock_sleep
    ):
        flaky_state = {"towers_503": 0, "file_503": 0}
        gz_dec31 = _gz_jsonl(
            [
                {"tower_id": "CT340067", "hour_start": "2024-12-31T16:00:00Z", "active_users": 300},
                {"tower_id": "CT340067", "hour_start": "2024-12-31T17:00:00Z", "active_users": 450},
            ]
        )
        gz_jan01 = _gz_jsonl(
            [
                {"tower_id": "CT340067", "hour_start": "2025-01-01T00:00:00Z", "active_users": None},
            ]
        )

        def fake_get(url, params=None, headers=None, auth=None):
            self.assertEqual(headers, {"Authorization": f"Bearer {settings.X_API_Key}"})
            if url.endswith("/v1/towers"):
                if flaky_state["towers_503"] < 2:
                    flaky_state["towers_503"] += 1
                    raise RuntimeError("HTTP Error 503 จาก https://sim-telecom/v1/towers: Service Unavailable")
                return _http_json_resp([_tower_dict(installed_date="2025-01-01")])
            if url.endswith("/v1/files"):
                return _http_json_resp(
                    [
                        {"name": "footfall_20241231.jsonl.gz", "date_utc": "2024-12-31"},
                        {"name": "footfall_20250101.jsonl.gz", "date_utc": "2025-01-01"},
                    ]
                )
            if url.endswith("footfall_20241231.jsonl.gz"):
                if flaky_state["file_503"] < 1:
                    flaky_state["file_503"] += 1
                    raise RuntimeError("HTTP Error 503 จาก https://sim-telecom/v1/files/footfall_20241231.jsonl.gz")
                return _http_bytes_resp(gz_dec31)
            if url.endswith("footfall_20250101.jsonl.gz"):
                return _http_bytes_resp(gz_jan01)
            raise AssertionError(f"Unexpected URL {url}")

        mock_get.side_effect = fake_get
        report, src = services.get_telco_ubon_data(year=2025, force_refresh=True)

        self.assertEqual(src, "api")
        self.assertTrue(mock_sleep.called)
        self.assertEqual(len(report.towers), 1)
        self.assertEqual(len(report.readings), 2)
        self.assertEqual(TelcoFootfall.objects.count(), 2)

        # ทดสอบโหลดซ้ำจาก SQLite ต้องไม่เรียก HTTP และรักษาชั่วโมงไทย +07:00 (00:00 น. และ 07:00 น.)
        cache.clear()
        mock_get.reset_mock()
        reloaded, src2 = services.get_telco_ubon_data(year=2025)
        self.assertEqual(src2, "database")
        mock_get.assert_not_called()
        self.assertEqual(reloaded.readings[0].hour_start, datetime(2025, 1, 1, 0, 0, tzinfo=TH_TZ))
        self.assertEqual(reloaded.readings[0].active_users, 450)
        self.assertEqual(reloaded.readings[1].hour_start, datetime(2025, 1, 1, 7, 0, tzinfo=TH_TZ))
        self.assertIsNone(reloaded.readings[1].active_users)

    @patch("apps.telco.services.time.sleep", return_value=None)
    @patch("apps.telco.services.http_client.get")
    def test_mid_sync_failure_preserves_db_cleans_stale_towers_and_redacts_key(
        self, mock_get, _sleep
    ):
        # 1. กรณี DB ว่างและเกิดข้อผิดพลาดที่มี API Key รั่วออกมา ต้องถูกปิดบังและตัด exception chain
        mock_get.side_effect = RuntimeError(
            f"HTTP Error 401 Authorization: Bearer {settings.X_API_Key}"
        )
        with self.assertRaises(RuntimeError) as ctx:
            services.get_telco_ubon_data(year=2025, force_refresh=True)
        self.assertNotIn(settings.X_API_Key, str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))
        self.assertIsNone(ctx.exception.__cause__)

        # 2. มีเสาเก่า CT349999 ค้างใน DB -> ซิงค์สำเร็จรอบใหม่ต้องลบเสาเก่าออก
        TelcoTower.objects.create(**TelcoTowerRecord(**_tower_dict(tower_id="CT349999")).model_dump())

        def ok_get(url, params=None, headers=None, auth=None):
            if url.endswith("/v1/towers"):
                return _http_json_resp([_tower_dict(tower_id="CT340067", installed_date="2025-12-31")])
            if url.endswith("/v1/files"):
                return _http_json_resp([{"name": "footfall_20251231.jsonl.gz", "date_utc": "2025-12-31"}])
            return _http_bytes_resp(
                _gz_jsonl([{"tower_id": "CT340067", "hour_start": "2025-12-31T01:00:00Z", "active_users": 200}])
            )

        mock_get.side_effect = ok_get
        services.get_telco_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(
            list(TelcoTower.objects.values_list("tower_id", flat=True)),
            ["CT340067"],
        )
        self.assertEqual(TelcoSyncMeta.objects.get(year=2025).tower_count, 1)

        # 3. ซิงค์รอบถัดไปไฟล์หนึ่งล้มเหลวทุกครั้ง -> ห้ามลบข้อมูลเดิมใน SQLite
        def fail_file_get(url, params=None, headers=None, auth=None):
            if url.endswith("/v1/towers"):
                return _http_json_resp([_tower_dict(tower_id="CT340067", installed_date="2025-12-31")])
            if url.endswith("/v1/files"):
                return _http_json_resp([{"name": "footfall_20251231.jsonl.gz", "date_utc": "2025-12-31"}])
            raise RuntimeError("HTTP Error 503 persistent outage")

        mock_get.side_effect = fail_file_get
        fb_rep, fb_src = services.get_telco_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(fb_src, "database")
        self.assertIsNotNone(fb_rep.upstream_warning)
        self.assertEqual(TelcoFootfall.objects.count(), 1)


# ---------------------------------------------------------------------------
# Task 3: View & Dashboard UI Tests
# ---------------------------------------------------------------------------
from core.schemas import (  # noqa: E402
    TelcoDataQuality,
    TelcoIssue,
    TelcoTowerQuality,
    TelcoUbonReportResponse,
)


def _sample_telco_report(upstream_warning: str | None = None) -> TelcoUbonReportResponse:
    t1 = TelcoTowerRecord(**_tower_dict(tower_id="CT340067", operator="ผู้ให้บริการ C", technology="4G"))
    t2 = TelcoTowerRecord(
        **_tower_dict(
            tower_id="CT340068",
            operator="ผู้ให้บริการ B",
            technology="5G",
            latitude=15.189474,
            longitude=104.87244,
        )
    )
    readings = [
        # CT340067 เวลา 08:00 ทั้งวันที่ 1 และ 2 ม.ค. = 600 คน (เฉลี่ย = 600.0)
        TelcoFootfallRecord(
            tower_id="CT340067",
            hour_start=datetime(2025, 1, 1, 8, 0, tzinfo=TH_TZ),
            active_users=600,
        ),
        TelcoFootfallRecord(
            tower_id="CT340067",
            hour_start=datetime(2025, 1, 2, 8, 0, tzinfo=TH_TZ),
            active_users=600,
        ),
        # CT340067 เวลา 03:00 ถูกปิดบังค่า (null)
        TelcoFootfallRecord(
            tower_id="CT340067",
            hour_start=datetime(2025, 1, 1, 3, 0, tzinfo=TH_TZ),
            active_users=None,
        ),
        # CT340068 เวลา 08:00 วันที่ 1 ม.ค. = 1000 คน, วันที่ 2 ม.ค. ถูกปิดบังค่า (null) -> เฉลี่ยเฉพาะค่าจริง = 1000.0
        TelcoFootfallRecord(
            tower_id="CT340068",
            hour_start=datetime(2025, 1, 1, 8, 0, tzinfo=TH_TZ),
            active_users=1000,
        ),
        TelcoFootfallRecord(
            tower_id="CT340068",
            hour_start=datetime(2025, 1, 2, 8, 0, tzinfo=TH_TZ),
            active_users=None,
        ),
    ]
    quality = TelcoDataQuality(
        expected_files=366,
        fetched_files=366,
        missing_files=[],
        towers=[
            TelcoTowerQuality(
                tower_id="CT340067",
                expected_hours=48,
                received_hours=3,
                valid_hours=2,
                suppressed_hours=1,
                missing_hours=45,
                out_of_range_count=0,
            ),
            TelcoTowerQuality(
                tower_id="CT340068",
                expected_hours=48,
                received_hours=2,
                valid_hours=1,
                suppressed_hours=1,
                missing_hours=46,
                out_of_range_count=0,
            ),
        ],
        issues=[
            TelcoIssue(
                tower_id="CT340067",
                period_label="2025-01",
                issue_type="suppressed_null_month",
                count=1,
                detail="เดือน 2025-01 มีค่า null 1 ชั่วโมง",
            )
        ],
    )
    return TelcoUbonReportResponse(
        province_code="34",
        year=2025,
        towers=[t1, t2],
        readings=readings,
        data_quality=quality,
        synced_at=datetime(2026, 12, 7, 14, 0, tzinfo=timezone.utc),
        upstream_warning=upstream_warning,
    )


class TelcoViewTests(TestCase):
    @patch("apps.telco.views.services.get_telco_ubon_data")
    def test_telco_view_computes_unbiased_stats_ignores_suppressed_nulls_and_renders_sidebar(
        self, mock_svc
    ):
        mock_svc.return_value = (_sample_telco_report(), "database")

        resp = self.client.get("/telco/")
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, "telco/telco.html")
        mock_svc.assert_called_once_with(year=2025, force_refresh=False)

        html = resp.content.decode("utf-8")
        self.assertIn('href="/telco/"', html)
        self.assertIn("ความหนาแน่นมือถือ (Telco)", html)

        stats = resp.context["stats"]
        self.assertEqual(stats["tower_count"], 2)
        self.assertEqual(stats["suppressed_hours_total"], 2)
        self.assertEqual(stats["missing_hours_total"], 91)
        self.assertEqual(stats["busiest_tower_id"], "CT340068")
        self.assertEqual(stats["peak_hour_label"], "08:00–09:00 น.")

        charts = resp.context["charts_payload"]
        # ชั่วโมง 08:00 รวมสองเสา = 600.0 + 1000.0 = 1600.0 (ห้ามนับ null วันที่ 2 ม.ค. เป็น 0)
        self.assertEqual(charts["scopes"]["ALL"]["hourly_avg_users"][8], 1600.0)
        # ชั่วโมง 03:00 มีเฉพาะแถวที่เป็น null -> ต้องเป็น None ไม่ใช่ 0
        self.assertIsNone(charts["scopes"]["ALL"]["hourly_avg_users"][3])

        by_day_tower = {
            (r["obs_date"], r["tower_id"]): r
            for r in resp.context["daily_summary_payload"]
        }
        # วันที่ 2025-01-02 ของ CT340068 มีแต่ค่า null ทั้งวัน -> avg และ peak ต้องเป็น None ไม่ใช่ 0
        self.assertIsNone(by_day_tower[("2025-01-02", "CT340068")]["avg_active_users"])
        self.assertIsNone(by_day_tower[("2025-01-02", "CT340068")]["peak_active_users"])
        self.assertEqual(by_day_tower[("2025-01-02", "CT340068")]["suppressed_hours"], 1)

    @patch("apps.telco.views.services.get_telco_ubon_data")
    def test_telco_view_refresh_warning_and_error_redaction(self, mock_svc):
        mock_svc.return_value = (
            _sample_telco_report(upstream_warning="สุ่มเจอ 503 เกินจำนวนครั้ง — ใช้ข้อมูลจาก SQLite"),
            "database",
        )
        resp = self.client.get("/telco/?refresh=1")
        self.assertEqual(resp.status_code, 200)
        mock_svc.assert_called_once_with(year=2025, force_refresh=True)
        self.assertContains(resp, "สุ่มเจอ 503 เกินจำนวนครั้ง — ใช้ข้อมูลจาก SQLite")

        mock_svc.reset_mock()
        mock_svc.side_effect = RuntimeError(
            f"HTTP Error 401 Authorization: Bearer {settings.X_API_Key}"
        )
        err_resp = self.client.get("/telco/")
        self.assertEqual(err_resp.status_code, 200)
        self.assertEqual(err_resp.context["data_from"], "error")
        self.assertIsNone(err_resp.context["stats"])
        err_html = err_resp.content.decode("utf-8")
        self.assertIn("[REDACTED]", err_html)
        self.assertNotIn(settings.X_API_Key, err_html)
        self.assertNotIn('id="telco-map"', err_html)

    @patch("apps.telco.services.time.sleep", return_value=None)
    @patch("apps.telco.services.http_client.get")
    def test_partial_files_on_refresh_preserves_full_db_and_retries_timeout(
        self, mock_get, _sleep
    ):
        gz_a = _gz_jsonl([{"tower_id": "CT340067", "hour_start": "2024-12-31T17:00:00Z", "active_users": 400}])
        gz_b = _gz_jsonl([{"tower_id": "CT340067", "hour_start": "2025-01-01T01:00:00Z", "active_users": 500}])

        def full_two_files(url, params=None, headers=None, auth=None):
            if url.endswith("/v1/towers"):
                return _http_json_resp([_tower_dict(installed_date="2025-01-01")])
            if url.endswith("/v1/files"):
                return _http_json_resp(
                    [
                        {"name": "footfall_20241231.jsonl.gz", "date_utc": "2024-12-31"},
                        {"name": "footfall_20250101.jsonl.gz", "date_utc": "2025-01-01"},
                    ]
                )
            if url.endswith("footfall_20241231.jsonl.gz"):
                return _http_bytes_resp(gz_a)
            return _http_bytes_resp(gz_b)

        mock_get.side_effect = full_two_files
        services.get_telco_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(TelcoFootfall.objects.count(), 2)

        # ต้นทางส่งรายการไฟล์แหว่งเหลือ 1 ไฟล์จากเดิมที่มีใน DB 2 ไฟล์ -> ห้ามเซฟทับข้อมูลเดิมใน SQLite!
        def degraded_one_file(url, params=None, headers=None, auth=None):
            if url.endswith("/v1/towers"):
                return _http_json_resp([_tower_dict(installed_date="2025-01-01")])
            if url.endswith("/v1/files"):
                return _http_json_resp(
                    [{"name": "footfall_20250101.jsonl.gz", "date_utc": "2025-01-01"}]
                )
            return _http_bytes_resp(gz_b)

        mock_get.side_effect = degraded_one_file
        fb_rep, fb_src = services.get_telco_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(fb_src, "database")
        self.assertIsNotNone(fb_rep.upstream_warning)
        self.assertEqual(TelcoFootfall.objects.count(), 2)

        # ทดสอบ retry เมื่อเกิด Request timeout ชั่วคราว 1 ครั้ง
        timeout_once = {"hit": False}

        def timeout_then_ok(url, params=None, headers=None, auth=None):
            if not timeout_once["hit"] and url.endswith("/v1/towers"):
                timeout_once["hit"] = True
                raise RuntimeError("Request timeout ไปยัง https://sim-telecom/v1/towers")
            return full_two_files(url, params=params, headers=headers, auth=auth)

        mock_get.side_effect = timeout_then_ok
        ok_rep, ok_src = services.get_telco_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(ok_src, "api")
        self.assertIsNone(ok_rep.upstream_warning)

    @patch("apps.telco.views.services.get_telco_ubon_data")
    def test_gzip_bomb_guard_and_view_oor_exclusion_and_hour_stratified_mean(
        self, mock_svc
    ):
        # 1) ป้องกัน Gzip bomb เกินเพดานขนาดไฟล์หลังแตก
        oversized_gz = gzip.compress(b" " * 4096)
        with self.assertRaises(ValueError):
            parsers.parse_footfall_gzip_bytes(
                oversized_gz,
                file_name="footfall_20250101.jsonl.gz",
                target_tower_ids={"CT340067"},
                year=2025,
                max_uncompressed_bytes=1024,
            )

        # 2) ตรวจการแยก out_of_range ออกจาก suppressed_hours และค่าเฉลี่ยแบบถ่วงชั่วโมงเท่ากัน (Hour-Stratified Mean)
        t1 = TelcoTowerRecord(**_tower_dict(tower_id="CT340130", operator="ผู้ให้บริการ A", technology="4G"))
        readings = [
            # ชั่วโมง 03:00 มีค่าเปิดเผยเพียง 1 วัน = 20 คน
            TelcoFootfallRecord(
                tower_id="CT340130",
                hour_start=datetime(2025, 1, 1, 3, 0, tzinfo=TH_TZ),
                active_users=20,
            ),
            # ชั่วโมง 03:00 วันที่ 2 ถูกปิดบังความเป็นส่วนตัว (null จริง)
            TelcoFootfallRecord(
                tower_id="CT340130",
                hour_start=datetime(2025, 1, 2, 3, 0, tzinfo=TH_TZ),
                active_users=None,
            ),
            # ชั่วโมง 12:00 มีค่าเปิดเผย 3 วัน = 100 คน/วัน
            TelcoFootfallRecord(
                tower_id="CT340130",
                hour_start=datetime(2025, 1, 1, 12, 0, tzinfo=TH_TZ),
                active_users=100,
            ),
            TelcoFootfallRecord(
                tower_id="CT340130",
                hour_start=datetime(2025, 1, 2, 12, 0, tzinfo=TH_TZ),
                active_users=100,
            ),
            TelcoFootfallRecord(
                tower_id="CT340130",
                hour_start=datetime(2025, 1, 3, 12, 0, tzinfo=TH_TZ),
                active_users=100,
            ),
            # ชั่วโมง 15:00 วันที่ 3 ถูกตัดเป็น None เพราะ out_of_range (ไม่ใช่ privacy suppressed!)
            TelcoFootfallRecord(
                tower_id="CT340130",
                hour_start=datetime(2025, 1, 3, 15, 0, tzinfo=TH_TZ),
                active_users=None,
            ),
        ]
        q = TelcoDataQuality(
            expected_files=3,
            fetched_files=3,
            towers=[
                TelcoTowerQuality(
                    tower_id="CT340130",
                    expected_hours=72,
                    received_hours=6,
                    valid_hours=4,
                    suppressed_hours=1,
                    missing_hours=66,
                    out_of_range_count=1,
                )
            ],
            issues=[
                TelcoIssue(
                    tower_id="CT340130",
                    period_label="2025-01-03 15:00",
                    issue_type="out_of_range",
                    count=1,
                    detail="ค่าติดลบ",
                )
            ],
        )
        mock_svc.return_value = (
            TelcoUbonReportResponse(
                province_code="34",
                year=2025,
                towers=[t1],
                readings=readings,
                data_quality=q,
            ),
            "database",
        )

        resp = self.client.get("/telco/")
        self.assertEqual(resp.status_code, 200)
        # ค่าเฉลี่ยรายเสาแบบถ่วงชั่วโมงเท่ากัน = (20.0 + 100.0) / 2 = 60.0 (ไม่ใช่ (20+100+100+100)/4 = 80.0)
        self.assertEqual(resp.context["towers_summary"][0]["avg_active_users"], 60.0)
        self.assertEqual(resp.context["stats"]["combined_avg_hourly_users"], 60.0)

        # ชั่วโมง 15:00 ที่เป็น out_of_range ต้องไม่ถูกนับเป็น suppressed_hours
        self.assertEqual(
            resp.context["charts_payload"]["scopes"]["CT340130"]["hourly_suppressed_counts"][15],
            0,
        )
        by_day = {
            r["obs_date"]: r for r in resp.context["daily_summary_payload"]
        }
        self.assertEqual(by_day["2025-01-03"]["suppressed_hours"], 0)
        self.assertEqual(by_day["2025-01-02"]["suppressed_hours"], 1)
