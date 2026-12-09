from datetime import datetime, timedelta, timezone

from django.db import IntegrityError, transaction
from django.test import TestCase
from pydantic import ValidationError

from core.schemas import (
    FireDataQuality,
    FireIncidentRecord,
    FireIssue,
    FireStationQuality,
    FireStationRecord,
    FireUbonReportResponse,
)

from .models import FireIncident, FireStation, FireSyncMeta

TH_TZ = timezone(timedelta(hours=7))


def _station_dict(**overrides):
    base = {
        "station_id": "FS3401",
        "station_name": "สถานีดับเพลิงและกู้ภัยอุบลราชธานี",
        "province_name_th": "อุบลราชธานี",
        "latitude": 15.223370,
        "longitude": 104.807783,
        "fire_engines": 6,
    }
    base.update(overrides)
    return base


def _incident_dict(**overrides):
    base = {
        "incident_id": 5321,
        "reported_at": datetime(2025, 1, 6, 9, 17, tzinfo=TH_TZ),
        "report_channel": "สายด่วน 199",
        "latitude": 15.154383,
        "longitude": 105.077285,
        "coords_swapped": False,
        "province_name_th": "อุบลราชธานี",
        "incident_type": "ไฟไหม้หญ้า/ไร่/ป่า",
        "cause": "การเผาในที่โล่ง",
        "station_id": "FS3402",
        "response_minutes": 39.8,
        "duration_minutes": 97,
        "injuries": 0,
        "deaths": 0,
        "damage_baht": 24200,
        "cluster_primary_id": 5321,
        "is_duplicate_report": False,
    }
    base.update(overrides)
    return base


class FireSchemaAndModelTests(TestCase):
    def test_station_schema_extracts_province_code_and_rejects_bools(self):
        st = FireStationRecord(**_station_dict())
        self.assertEqual(st.province_code, "34")
        self.assertEqual(st.fire_engines, 6)

        with self.assertRaises(ValidationError):
            FireStationRecord(**_station_dict(latitude=True))
        with self.assertRaises(ValidationError):
            FireStationRecord(**_station_dict(longitude=False))
        with self.assertRaises(ValidationError):
            FireStationRecord(**_station_dict(fire_engines=True))
        with self.assertRaises(ValidationError):
            FireStationRecord(**_station_dict(fire_engines=-1))
        with self.assertRaises(ValidationError):
            FireStationRecord(**_station_dict(station_id="FS3"))
        with self.assertRaises(ValidationError):
            FireStationRecord(**_station_dict(station_id="FS3401\n"))
        with self.assertRaises(ValidationError):
            FireStationRecord(**_station_dict(province_code="10"))

    def test_incident_schema_preserves_none_response_and_rejects_bools_and_naive_dt(self):
        inc = FireIncidentRecord(**_incident_dict(response_minutes=None))
        self.assertIsNone(inc.response_minutes)

        for bool_field in (
            "incident_id",
            "latitude",
            "longitude",
            "response_minutes",
            "duration_minutes",
            "injuries",
            "deaths",
            "damage_baht",
            "cluster_primary_id",
        ):
            with self.assertRaises(ValidationError, msg=f"Should reject bool on {bool_field}"):
                FireIncidentRecord(**_incident_dict(**{bool_field: True}))

        with self.assertRaises(ValidationError):
            FireIncidentRecord(**_incident_dict(response_minutes=-0.1))
        with self.assertRaises(ValidationError):
            FireIncidentRecord(**_incident_dict(damage_baht=-100))
        with self.assertRaises(ValidationError):
            FireIncidentRecord(**_incident_dict(reported_at=datetime(2025, 1, 6, 9, 17)))

    def test_models_enforce_unique_constraints_and_relations(self):
        st = FireStation.objects.create(
            station_id="FS3402",
            province_code="34",
            station_name="สถานีดับเพลิงอุบลราชธานี 2",
            province_name_th="อุบลราชธานี",
            latitude=15.208706,
            longitude=104.838526,
            fire_engines=4,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                FireStation.objects.create(
                    station_id="FS3402",
                    province_code="34",
                    station_name="ซ้ำ",
                    province_name_th="อุบลราชธานี",
                    latitude=15.2,
                    longitude=104.8,
                    fire_engines=2,
                )

        FireIncident.objects.create(
            station=st,
            incident_id=5321,
            reported_at=datetime(2025, 1, 6, 9, 17, tzinfo=TH_TZ),
            report_channel="สายด่วน 199",
            latitude=15.154383,
            longitude=105.077285,
            coords_swapped=False,
            province_name_th="อุบลราชธานี",
            incident_type="ไฟไหม้หญ้า/ไร่/ป่า",
            cause="การเผาในที่โล่ง",
            response_minutes=None,
            duration_minutes=97,
            injuries=0,
            deaths=0,
            damage_baht=24200,
            cluster_primary_id=5321,
            is_duplicate_report=False,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                FireIncident.objects.create(
                    station=st,
                    incident_id=5321,
                    reported_at=datetime(2025, 1, 6, 9, 20, tzinfo=TH_TZ),
                    report_channel="แอปพลิเคชัน",
                    latitude=15.154383,
                    longitude=105.077285,
                    province_name_th="อุบลราชธานี",
                    incident_type="ไฟไหม้หญ้า/ไร่/ป่า",
                    cause="การเผาในที่โล่ง",
                    duration_minutes=97,
                    injuries=0,
                    deaths=0,
                    damage_baht=24200,
                    cluster_primary_id=5321,
                )

        dq = FireDataQuality(
            fetched_months=12,
            ubon_station_count=1,
            stations=[
                FireStationQuality(
                    station_id="FS3402",
                    raw_report_count=1,
                    unique_event_count=1,
                    duplicate_report_count=0,
                    missing_response_count=1,
                    swapped_coords_count=0,
                )
            ],
            issues=[
                FireIssue(
                    record_key="incident:5321",
                    issue_type="missing_response_minutes",
                    detail="ทดสอบ",
                )
            ],
        )
        rep = FireUbonReportResponse(data_quality=dq)
        meta = FireSyncMeta.objects.create(
            province="อุบลราชธานี",
            year=2025,
            fetched_months=12,
            station_count=1,
            incident_count=1,
            unique_event_count=1,
            quality=rep.data_quality.model_dump(mode="json"),
        )
        self.assertEqual(meta.fetched_months, 12)


# ---------------------------------------------------------------------------
# Task 2: Legacy XML Parser, Duplicate Clusterer & Service Tests
# ---------------------------------------------------------------------------
from unittest.mock import MagicMock, patch  # noqa: E402

from django.core.cache import cache  # noqa: E402

from core.settings import settings  # noqa: E402

from . import parsers, services  # noqa: E402


def _make_stations_xml() -> bytes:
    xml = """<?xml version='1.0' encoding='utf-8'?>
<stations>
  <station>
    <station_id>FS1001</station_id>
    <station_name>สถานีดับเพลิงและกู้ภัยกรุงเทพมหานคร</station_name>
    <province_name_th>กรุงเทพมหานคร</province_name_th>
    <latitude>13.770375</latitude>
    <longitude>100.557737</longitude>
    <fire_engines>4</fire_engines>
  </station>
  <station>
    <station_id>FS3401</station_id>
    <station_name>สถานีดับเพลิงและกู้ภัยอุบลราชธานี</station_name>
    <province_name_th>อุบลราชธานี</province_name_th>
    <latitude>15.223370</latitude>
    <longitude>104.807783</longitude>
    <fire_engines>6</fire_engines>
  </station>
  <station>
    <station_id>FS3402</station_id>
    <station_name>สถานีดับเพลิงอุบลราชธานี 2</station_name>
    <province_name_th>อุบลราชธานี</province_name_th>
    <latitude>15.208706</latitude>
    <longitude>104.838526</longitude>
    <fire_engines>4</fire_engines>
  </station>
</stations>"""
    return xml.encode("utf-8")


def _make_incidents_xml(month_be: str, rows: list[dict], count_override: int | None = None) -> bytes:
    cnt = len(rows) if count_override is None else count_override
    if not rows and cnt == 0:
        return f"<?xml version='1.0' encoding='utf-8'?>\n<incidents month=\"{month_be}\" count=\"0\" />".encode(
            "utf-8"
        )
    parts = [f"<?xml version='1.0' encoding='utf-8'?>\n<incidents month=\"{month_be}\" count=\"{cnt}\">"]
    for r in rows:
        resp_val = "" if r.get("response_minutes") is None else str(r["response_minutes"])
        parts.append(
            f"""  <incident>
    <incident_id>{r['incident_id']}</incident_id>
    <reported_at>{r['reported_at']}</reported_at>
    <report_channel>{r.get('report_channel', 'สายด่วน 199')}</report_channel>
    <latitude>{r['latitude']}</latitude>
    <longitude>{r['longitude']}</longitude>
    <province_name_th>{r.get('province_name_th', 'อุบลราชธานี')}</province_name_th>
    <incident_type>{r.get('incident_type', 'ไฟไหม้หญ้า/ไร่/ป่า')}</incident_type>
    <cause>{r.get('cause', 'การเผาในที่โล่ง')}</cause>
    <station_id>{r.get('station_id', 'FS3401')}</station_id>
    <response_minutes>{resp_val}</response_minutes>
    <duration_minutes>{r.get('duration_minutes', 60)}</duration_minutes>
    <injuries>{r.get('injuries', 0)}</injuries>
    <deaths>{r.get('deaths', 0)}</deaths>
    <damage_baht>{r.get('damage_baht', 0)}</damage_baht>
  </incident>"""
        )
    parts.append("</incidents>")
    return "\n".join(parts).encode("utf-8")


def _mock_bytes_resp(raw: bytes) -> MagicMock:
    m = MagicMock()
    m.content = raw
    return m


class FireParserTests(TestCase):
    def test_xml_security_dtd_entity_count_and_month_guards(self):
        # 1) Block <!DOCTYPE and <!ENTITY before ET.fromstring
        xxe_xml = b"""<?xml version="1.0"?>
<!DOCTYPE lolz [<!ENTITY lol "lol">]>
<stations></stations>"""
        with self.assertRaises(ValueError):
            parsers.parse_stations_xml_bytes(xxe_xml)

        # 2) Malformed XML
        with self.assertRaises(ValueError):
            parsers.parse_stations_xml_bytes(b"<stations><station></stations>")

        # 3) Mismatched month attribute
        bad_month = _make_incidents_xml("2568-02", [])
        with self.assertRaises(ValueError):
            parsers.parse_incidents_xml_bytes(bad_month, expected_be_month="2568-01")

        # 4) Mismatched count attribute (truncated XML)
        truncated = _make_incidents_xml(
            "2568-01",
            [
                {
                    "incident_id": 1,
                    "reported_at": "06/01/2568 09:17",
                    "latitude": "15.154383",
                    "longitude": "105.077285",
                    "response_minutes": "20.5",
                }
            ],
            count_override=5,
        )
        with self.assertRaises(ValueError):
            parsers.parse_incidents_xml_bytes(truncated, expected_be_month="2568-01")

    def test_parse_be_datetime_and_normalize_swapped_coordinates(self):
        dt = parsers.parse_be_datetime_th("10/01/2568 12:55", "reported_at")
        self.assertEqual(dt, datetime(2025, 1, 10, 12, 55, tzinfo=TH_TZ))

        with self.assertRaises(ValueError):
            parsers.parse_be_datetime_th("10/01/2025 12:55", "reported_at")
        with self.assertRaises(ValueError):
            parsers.parse_be_datetime_th("31/02/2568 12:55", "reported_at")

        lat, lon, swapped = parsers.normalize_thai_coordinates(104.618724, 15.198297)
        self.assertTrue(swapped)
        self.assertAlmostEqual(lat, 15.198297)
        self.assertAlmostEqual(lon, 104.618724)

        with self.assertRaises(ValueError):
            parsers.normalize_thai_coordinates(0.0, 0.0)

    def test_duplicate_clustering_across_channels_and_month_boundary_prevents_double_counting(self):
        stations, nationwide_st = parsers.parse_stations_xml_bytes(_make_stations_xml())
        self.assertEqual(nationwide_st, 3)
        self.assertEqual([s.station_id for s in stations], ["FS3401", "FS3402"])
        valid_sids = {s.station_id for s in stations}

        # Month 2568-03: swapped coords #5360, duplicate pair (#7372 + #7376, 45m & 8m apart),
        # standalone missing response (#7543), and late-night #8999 at 31/03/2568 23:56
        m3_xml = _make_incidents_xml(
            "2568-03",
            [
                {
                    "incident_id": 5300,
                    "reported_at": "01/03/2568 10:00",
                    "latitude": "17.449059",
                    "longitude": "103.034365",
                    "province_name_th": "อุดรธานี",
                    "station_id": "FS4101",
                    "response_minutes": "20.0",
                },
                {
                    "incident_id": 5360,
                    "reported_at": "10/03/2568 12:55",
                    "latitude": "104.618724",
                    "longitude": "15.198297",
                    "station_id": "FS3401",
                    "response_minutes": "34.3",
                    "damage_baht": 4400,
                },
                {
                    "incident_id": 7372,
                    "reported_at": "14/03/2568 11:40",
                    "report_channel": "สายด่วน 199",
                    "latitude": "15.200000",
                    "longitude": "104.850000",
                    "station_id": "FS3402",
                    "response_minutes": None,
                    "injuries": 1,
                    "deaths": 1,
                    "damage_baht": 4000,
                },
                {
                    "incident_id": 7376,
                    "reported_at": "14/03/2568 11:48",
                    "report_channel": "แอปพลิเคชัน",
                    "latitude": "15.200300",
                    "longitude": "104.850200",
                    "station_id": "FS3402",
                    "response_minutes": "35.0",
                    "injuries": 1,
                    "deaths": 1,
                    "damage_baht": 4000,
                },
                {
                    "incident_id": 7543,
                    "reported_at": "16/03/2568 14:35",
                    "latitude": "15.350000",
                    "longitude": "104.900000",
                    "station_id": "FS3401",
                    "response_minutes": None,
                    "damage_baht": 1000,
                },
                {
                    "incident_id": 8999,
                    "reported_at": "31/03/2568 23:56",
                    "report_channel": "สายด่วน 199",
                    "latitude": "15.190000",
                    "longitude": "104.860000",
                    "station_id": "FS3402",
                    "response_minutes": "12.0",
                    "damage_baht": 2000,
                },
            ],
        )
        # Month 2568-04: cross-month duplicate #9001 at 01/04/2568 00:02 (6 min & ~22m from #8999)
        m4_xml = _make_incidents_xml(
            "2568-04",
            [
                {
                    "incident_id": 9001,
                    "reported_at": "01/04/2568 00:02",
                    "report_channel": "แอปพลิเคชัน",
                    "latitude": "15.190150",
                    "longitude": "104.860100",
                    "station_id": "FS3402",
                    "response_minutes": None,
                    "damage_baht": 2000,
                }
            ],
        )
        # Month 2568-08: zero Ubon incidents (1 other-province incident)
        m8_xml = _make_incidents_xml(
            "2568-08",
            [
                {
                    "incident_id": 9700,
                    "reported_at": "15/08/2568 10:00",
                    "latitude": "17.449059",
                    "longitude": "103.034365",
                    "province_name_th": "อุดรธานี",
                    "station_id": "FS4101",
                    "response_minutes": "15.0",
                }
            ],
        )

        recs3, nat3, iss3 = parsers.parse_incidents_xml_bytes(
            m3_xml, expected_be_month="2568-03", valid_station_ids=valid_sids
        )
        recs4, nat4, iss4 = parsers.parse_incidents_xml_bytes(
            m4_xml, expected_be_month="2568-04", valid_station_ids=valid_sids
        )
        recs8, nat8, iss8 = parsers.parse_incidents_xml_bytes(
            m8_xml, expected_be_month="2568-08", valid_station_ids=valid_sids
        )
        self.assertEqual(len(recs8), 0)

        clustered, cluster_issues = parsers.assign_duplicate_clusters(recs3 + recs4 + recs8)
        self.assertEqual(len(clustered), 6)

        unique_events = parsers.summarize_unique_events(clustered)
        self.assertEqual(len(unique_events), 4)  # 5360, 7372(+7376), 7543, 8999(+9001)
        by_cid = {ev["cluster_primary_id"]: ev for ev in unique_events}
        self.assertEqual(by_cid[7372]["injuries"], 1)
        self.assertEqual(by_cid[7372]["deaths"], 1)
        self.assertEqual(by_cid[7372]["damage_baht"], 4000)
        self.assertEqual(by_cid[7372]["response_minutes"], 35.0)
        self.assertEqual(by_cid[8999]["report_count"], 2)
        self.assertIsNone(by_cid[7543]["response_minutes"])

        dq = parsers.build_quality(
            stations=stations,
            incidents=clustered,
            issues=iss3 + iss4 + iss8 + cluster_issues,
            fetched_months=3,
            expected_months=3,
            nationwide_station_count=nationwide_st,
            nationwide_incident_rows=nat3 + nat4 + nat8,
            zero_ubon_months=["2568-08"],
        )
        self.assertEqual(dq.raw_incident_rows, 6)
        self.assertEqual(dq.unique_event_count, 4)
        self.assertEqual(dq.duplicate_report_rows, 2)
        self.assertEqual(dq.swapped_coords_rows, 1)
        self.assertEqual(dq.raw_missing_response_rows, 3)
        self.assertEqual(dq.primary_missing_response_events, 1)
        issue_types = {i.issue_type for i in dq.issues}
        self.assertTrue(
            {
                "swapped_coordinates",
                "duplicate_incident_report",
                "missing_response_minutes",
                "zero_incident_month",
            }.issubset(issue_types)
        )


class FireServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    def _build_12_month_handler(self, counts_by_station: dict[str, int]):
        stations_xml = _make_stations_xml()

        def handler(url, params=None, headers=None, auth=None):
            if url.endswith("/ws/stations.xml"):
                return _mock_bytes_resp(stations_xml)
            m_be = (params or {}).get("month", "")
            self.assertTrue(m_be.startswith("2568-"), f"Must use B.E. month, got {m_be}")
            m_num = int(m_be.split("-")[1])
            if m_num == 1:
                rows = []
                seq = 5000
                for sid, cnt in sorted(counts_by_station.items()):
                    for idx in range(cnt):
                        seq += 1
                        rows.append(
                            {
                                "incident_id": seq,
                                "reported_at": f"{idx + 1:02d}/01/2568 00:30",
                                "latitude": f"{15.10 + idx * 0.05:.6f}",
                                "longitude": f"{104.70 + idx * 0.05:.6f}",
                                "station_id": sid,
                                "response_minutes": "25.0",
                                "damage_baht": 1500,
                            }
                        )
                return _mock_bytes_resp(_make_incidents_xml(m_be, rows))
            # Months 02..12: 0 Ubon rows (valid empty or other-province rows)
            return _mock_bytes_resp(_make_incidents_xml(m_be, []))

        return handler

    @patch("apps.fire.services.time.sleep", return_value=None)
    @patch("apps.fire.services.http_client.get")
    def test_sync_12_be_months_persists_resyncs_blocks_degradation_and_redacts_secrets(
        self, mock_get, _sleep
    ):
        # 1) Initial 12-month sync (FS3401=2, FS3402=2 -> 4 incidents)
        mock_get.side_effect = self._build_12_month_handler({"FS3401": 2, "FS3402": 2})
        rep, src = services.get_fire_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src, "api")
        self.assertEqual(rep.year_be, 2568)
        self.assertEqual(rep.data_quality.fetched_months, 12)
        self.assertEqual(len(rep.stations), 2)
        self.assertEqual(len(rep.incidents), 4)

        # Reload from SQLite preserves +07:00
        cache.clear()
        rep_db, src_db = services.get_fire_ubon_data(year=2025, force_refresh=False)
        self.assertEqual(src_db, "database")
        self.assertEqual(rep_db.incidents[0].reported_at.utcoffset(), timedelta(hours=7))
        self.assertEqual(rep_db.incidents[0].reported_at.hour, 0)

        # 2) Normal second resync adding +1 incident on FS3401 -> 5 incidents
        mock_get.side_effect = self._build_12_month_handler({"FS3401": 3, "FS3402": 2})
        rep2, src2 = services.get_fire_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src2, "api")
        self.assertEqual(len(rep2.incidents), 5)
        self.assertEqual(FireIncident.objects.count(), 5)

        # 3) Per-station degradation (FS3401=6, FS3402=1 -> total 7 > 5, but FS3402 dropped 2->1!)
        mock_get.side_effect = self._build_12_month_handler({"FS3401": 6, "FS3402": 1})
        rep_deg, src_deg = services.get_fire_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src_deg, "database")
        self.assertEqual(len(rep_deg.incidents), 5)
        self.assertEqual(FireIncident.objects.count(), 5)

        # 4) Secret leak redaction on upstream failure
        mock_get.side_effect = RuntimeError(
            f"HTTP Error 401 X-API-Key={settings.X_API_Key} "
            f"secret={settings.client_secret} Bearer tok_fire_999"
        )
        rep_err, src_err = services.get_fire_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src_err, "database")
        self.assertNotIn(settings.X_API_Key, rep_err.upstream_warning or "")
        self.assertNotIn(settings.client_secret, rep_err.upstream_warning or "")
        self.assertNotIn("tok_fire_999", rep_err.upstream_warning or "")


# ---------------------------------------------------------------------------
# Task 3: View & Dashboard UI Tests (/fire/ — Deduplicated KPIs, None-safe response mean, Esri Tiles)
# ---------------------------------------------------------------------------
from django.urls import reverse  # noqa: E402


def _sample_fire_report() -> FireUbonReportResponse:
    stations, nat_st = parsers.parse_stations_xml_bytes(_make_stations_xml())
    valid_sids = {s.station_id for s in stations}
    m3_xml = _make_incidents_xml(
        "2568-03",
        [
            {
                "incident_id": 5360,
                "reported_at": "10/03/2568 12:55",
                "latitude": "104.618724",
                "longitude": "15.198297",
                "incident_type": "ไฟไหม้หญ้า/ไร่/ป่า",
                "cause": "การเผาในที่โล่ง",
                "station_id": "FS3401",
                "response_minutes": "20.0",
                "damage_baht": 4000,
            },
            {
                "incident_id": 7372,
                "reported_at": "14/03/2568 11:40",
                "report_channel": "สายด่วน 199",
                "latitude": "15.200000",
                "longitude": "104.850000",
                "incident_type": "บ้านเรือน",
                "cause": "ไฟฟ้าลัดวงจร",
                "station_id": "FS3402",
                "response_minutes": None,
                "injuries": 1,
                "deaths": 1,
                "damage_baht": 100000,
            },
            {
                "incident_id": 7376,
                "reported_at": "14/03/2568 11:48",
                "report_channel": "แอปพลิเคชัน",
                "latitude": "15.200300",
                "longitude": "104.850200",
                "incident_type": "บ้านเรือน",
                "cause": "ไฟฟ้าลัดวงจร",
                "station_id": "FS3402",
                "response_minutes": "30.0",
                "injuries": 1,
                "deaths": 1,
                "damage_baht": 100000,
            },
            {
                "incident_id": 7543,
                "reported_at": "16/03/2568 14:35",
                "latitude": "15.350000",
                "longitude": "104.900000",
                "incident_type": "ไฟไหม้หญ้า/ไร่/ป่า",
                "cause": "บุหรี่/ธูปเทียน",
                "station_id": "FS3401",
                "response_minutes": None,
                "damage_baht": 1000,
            },
        ],
    )
    recs, nat_inc, iss = parsers.parse_incidents_xml_bytes(
        m3_xml, expected_be_month="2568-03", valid_station_ids=valid_sids
    )
    clustered, c_iss = parsers.assign_duplicate_clusters(recs)
    dq = parsers.build_quality(
        stations=stations,
        incidents=clustered,
        issues=iss + c_iss,
        fetched_months=12,
        expected_months=12,
        nationwide_station_count=nat_st,
        nationwide_incident_rows=nat_inc,
        zero_ubon_months=["2568-08"],
    )
    return FireUbonReportResponse(
        province="อุบลราชธานี",
        year=2025,
        year_be=2568,
        stations=stations,
        incidents=clustered,
        data_quality=dq,
        synced_at=datetime(2026, 12, 9, 3, 40, tzinfo=timezone.utc),
    )


class FireViewTests(TestCase):
    @patch("apps.fire.views.services.get_fire_ubon_data")
    def test_fire_dashboard_renders_kpis_deduplicates_casualties_ignores_none_response_and_uses_esri(
        self, mock_get_data
    ):
        mock_get_data.return_value = (_sample_fire_report(), "database")
        resp = self.client.get(reverse("fire"))
        self.assertEqual(resp.status_code, 200)
        mock_get_data.assert_called_once_with(year=2025, force_refresh=False)

        html = resp.content.decode("utf-8")
        self.assertIn("อัคคีภัยและสถานีดับเพลิง", html)
        self.assertIn("สถานีดับเพลิงอุบลราชธานี 2", html)
        self.assertIn(
            "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
            html,
        )
        self.assertNotIn("tile.openstreetmap.org", html)

        stats = resp.context["stats"]
        self.assertEqual(stats["raw_report_count"], 4)
        self.assertEqual(stats["unique_event_count"], 3)
        self.assertEqual(stats["duplicate_report_count"], 1)
        # Damage must NOT double-count #7372 + #7376 (4000 + 100000 + 1000 = 105000, NOT 205000!)
        self.assertEqual(stats["total_damage_baht"], 105000)
        self.assertEqual(stats["total_injuries"], 1)
        self.assertEqual(stats["total_deaths"], 1)
        # Response mean: only 2 of 3 unique events have response_minutes (20.0 and recovered 30.0 -> 25.0, NOT 50/3=16.7!)
        self.assertAlmostEqual(stats["avg_response_minutes"], 25.0)
        self.assertEqual(stats["valid_response_events"], 2)
        self.assertEqual(stats["structure_fire_events"], 1)
        self.assertEqual(stats["structure_fire_damage_baht"], 100000)

    @patch("apps.fire.views.services.get_fire_ubon_data")
    def test_fire_view_refresh_query_param_and_error_redaction(self, mock_get_data):
        mock_get_data.return_value = (_sample_fire_report(), "api")
        resp_refresh = self.client.get(reverse("fire") + "?refresh=1")
        self.assertEqual(resp_refresh.status_code, 200)
        mock_get_data.assert_called_once_with(year=2025, force_refresh=True)

        mock_get_data.reset_mock()
        mock_get_data.side_effect = RuntimeError(
            f"XML service down key={settings.X_API_Key} "
            f"secret={settings.client_secret} Bearer tok_fire_view_888"
        )
        resp_err = self.client.get(reverse("fire"))
        self.assertEqual(resp_err.status_code, 200)
        self.assertEqual(resp_err.context["data_from"], "error")
        err_html = resp_err.content.decode("utf-8")
        self.assertNotIn(settings.X_API_Key, err_html)
        self.assertNotIn(settings.client_secret, err_html)
        self.assertNotIn("tok_fire_view_888", err_html)
