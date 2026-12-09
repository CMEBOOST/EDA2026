from datetime import date, datetime, timedelta, timezone

from django.db import IntegrityError, transaction
from django.test import TestCase
from pydantic import ValidationError

from core.schemas import (
    HospitalDataQuality,
    HospitalEncounterRecord,
    HospitalIssue,
    HospitalOrganizationQuality,
    HospitalOrganizationRecord,
    HospitalPatientRecord,
    HospitalUbonReportResponse,
)

from .models import (
    HospitalEncounter,
    HospitalOrganization,
    HospitalPatient,
    HospitalSyncMeta,
)

TH_TZ = timezone(timedelta(hours=7))


def _org_dict(**overrides):
    base = {
        "hospital_code": "34028",
        "name": "โรงพยาบาลอุบลราชธานี",
        "hospital_type": "โรงพยาบาลทั่วไป",
        "province": "อุบลราชธานี",
        "latitude": 15.244,
        "longitude": 104.848,
        "beds": 843,
    }
    base.update(overrides)
    return base


def _patient_dict(**overrides):
    base = {
        "patient_id": "34028-47-0100241",
        "hospital_code": "34028",
        "hn": "47-0100241",
        "person_key": "3c5193327e623133",
        "gender": "male",
        "birth_date": date(1977, 3, 25),
        "village_code": "34151801",
        "insurance_scheme": "ประกันสังคม",
        "registered_date": date(2004, 10, 14),
    }
    base.update(overrides)
    return base


def _encounter_dict(**overrides):
    base = {
        "encounter_id": "57827",
        "hospital_code": "34028",
        "patient_id": "34028-47-0100241",
        "encounter_class": "OPD",
        "status": "finished",
        "start_time": datetime(2025, 1, 2, 8, 48, tzinfo=TH_TZ),
        "icd10_raw": "J06.9",
        "icd10_code": "J069",
        "diagnosis_th": "ติดเชื้อทางเดินหายใจส่วนบนเฉียบพลัน",
        "cost_baht": 197,
    }
    base.update(overrides)
    return base


class HospitalSchemaAndModelTests(TestCase):
    def test_organization_schema_extracts_province_code_and_rejects_bools(self):
        org = HospitalOrganizationRecord(**_org_dict())
        self.assertEqual(org.province_code, "34")
        self.assertEqual(org.beds, 843)

        with self.assertRaises(ValidationError):
            HospitalOrganizationRecord(**_org_dict(latitude=True))
        with self.assertRaises(ValidationError):
            HospitalOrganizationRecord(**_org_dict(longitude=False))
        with self.assertRaises(ValidationError):
            HospitalOrganizationRecord(**_org_dict(beds=True))
        with self.assertRaises(ValidationError):
            HospitalOrganizationRecord(**_org_dict(beds=-1))
        with self.assertRaises(ValidationError):
            HospitalOrganizationRecord(**_org_dict(hospital_code="3402"))
        with self.assertRaises(ValidationError):
            HospitalOrganizationRecord(**_org_dict(hospital_code="34028\n"))
        with self.assertRaises(ValidationError):
            HospitalOrganizationRecord(**_org_dict(province_code="10"))

    def test_patient_and_encounter_schemas_validate_codes_and_reject_bool_cost(self):
        pt = HospitalPatientRecord(**_patient_dict(village_code="  "))
        self.assertIsNone(pt.village_code)

        pt2 = HospitalPatientRecord(**_patient_dict(village_code="34151801"))
        self.assertEqual(pt2.village_code, "34151801")

        with self.assertRaises(ValidationError):
            HospitalPatientRecord(**_patient_dict(village_code="3415"))
        with self.assertRaises(ValidationError):
            HospitalPatientRecord(**_patient_dict(village_code="34151801\n"))
        with self.assertRaises(ValidationError):
            HospitalPatientRecord(**_patient_dict(person_key="   "))

        enc = HospitalEncounterRecord(**_encounter_dict())
        self.assertEqual(enc.icd10_code, "J069")
        with self.assertRaises(ValidationError):
            HospitalEncounterRecord(**_encounter_dict(cost_baht=True))
        with self.assertRaises(ValidationError):
            HospitalEncounterRecord(**_encounter_dict(cost_baht=-50))

    def test_models_enforce_unique_constraints_and_relations(self):
        org = HospitalOrganization.objects.create(
            hospital_code="34028",
            province_code="34",
            name="โรงพยาบาลอุบลราชธานี",
            hospital_type="โรงพยาบาลทั่วไป",
            province="อุบลราชธานี",
            latitude=15.244,
            longitude=104.848,
            beds=843,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                HospitalOrganization.objects.create(
                    hospital_code="34028",
                    province_code="34",
                    name="ซ้ำ",
                    hospital_type="โรงพยาบาลทั่วไป",
                    province="อุบลราชธานี",
                    latitude=15.244,
                    longitude=104.848,
                    beds=100,
                )

        pt = HospitalPatient.objects.create(
            organization=org,
            patient_id="34028-47-0100241",
            hn="47-0100241",
            person_key="3c5193327e623133",
            gender="male",
            birth_date=date(1977, 3, 25),
            village_code="34151801",
            insurance_scheme="ประกันสังคม",
            registered_date=date(2004, 10, 14),
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                HospitalPatient.objects.create(
                    organization=org,
                    patient_id="34028-47-0100241",
                    hn="47-0100241",
                    person_key="other",
                    gender="male",
                )

        HospitalEncounter.objects.create(
            organization=org,
            patient=pt,
            encounter_id="57827",
            encounter_class="OPD",
            status="finished",
            start_time=datetime(2025, 1, 2, 8, 48, tzinfo=TH_TZ),
            icd10_raw="J069",
            icd10_code="J069",
            diagnosis_th="ติดเชื้อทางเดินหายใจส่วนบนเฉียบพลัน",
            cost_baht=197,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                HospitalEncounter.objects.create(
                    organization=org,
                    patient=pt,
                    encounter_id="57827",
                    encounter_class="OPD",
                    status="finished",
                    start_time=datetime(2025, 1, 2, 9, 0, tzinfo=TH_TZ),
                )

        dq = HospitalDataQuality(
            ubon_org_count=1,
            organizations=[
                HospitalOrganizationQuality(
                    hospital_code="34028",
                    patient_hn_count=1,
                    encounter_count=1,
                    dotted_icd10_count=0,
                    undotted_icd10_count=1,
                )
            ],
            issues=[
                HospitalIssue(
                    record_key="34028",
                    issue_type="icd10_format_mixed",
                    detail="ทดสอบ",
                )
            ],
        )
        rep = HospitalUbonReportResponse(data_quality=dq)
        meta = HospitalSyncMeta.objects.create(
            province="อุบลราชธานี",
            year=2025,
            org_count=1,
            patient_count=1,
            encounter_count=1,
            quality=rep.data_quality.model_dump(mode="json"),
        )
        self.assertEqual(meta.encounter_count, 1)


# ---------------------------------------------------------------------------
# Task 2: FHIR Parser & Service Tests (ICD-10, person_key, next-link SSRF/loop/total, DB Fallback)
# ---------------------------------------------------------------------------
from unittest.mock import MagicMock, patch  # noqa: E402

from django.core.cache import cache  # noqa: E402

from core.settings import settings  # noqa: E402

from . import parsers, services  # noqa: E402


def _fhir_org_resource(
    org_id="34028",
    name="โรงพยาบาลอุบลราชธานี",
    org_type="โรงพยาบาลทั่วไป",
    state="อุบลราชธานี",
    lat=15.244,
    lon=104.848,
    beds=843,
):
    return {
        "fullUrl": f"Organization/{org_id}",
        "resource": {
            "resourceType": "Organization",
            "id": org_id,
            "name": name,
            "type": [{"text": org_type}],
            "address": [{"state": state}],
            "position": {"latitude": lat, "longitude": lon},
            "extension": [{"url": "beds", "valueInteger": beds}],
        },
    }


def _fhir_patient_entry(
    org_id="34028",
    hn="47-0100241",
    person_key="pk_001",
    gender="male",
    birth="1977-03-25",
    village="34151801",
    scheme="ประกันสังคม",
    reg_date="2004-10-14",
):
    pid = f"{org_id}-{hn}"
    return {
        "fullUrl": f"Patient/{pid}",
        "resource": {
            "resourceType": "Patient",
            "id": pid,
            "identifier": [
                {"system": "hn", "value": hn},
                {"system": "person_key", "value": person_key},
            ],
            "managingOrganization": {"reference": f"Organization/{org_id}"},
            "gender": gender,
            "birthDate": birth,
            "address": [{"extension": [{"url": "village_code", "valueString": village}]}],
            "extension": [
                {"url": "insurance_scheme", "valueString": scheme},
                {"url": "registered_date", "valueDate": reg_date},
            ],
        },
    }


def _fhir_encounter_entry(
    enc_id="57827",
    org_id="34028",
    patient_id="34028-47-0100241",
    cls_code="AMB",
    cls_disp="OPD",
    start="2025-01-02T08:48:00+07:00",
    icd="J069",
    diag="ติดเชื้อทางเดินหายใจส่วนบนเฉียบพลัน",
    cost=197,
):
    return {
        "fullUrl": f"Encounter/{enc_id}",
        "resource": {
            "resourceType": "Encounter",
            "id": enc_id,
            "status": "finished",
            "class": {"code": cls_code, "display": cls_disp},
            "subject": {"reference": f"Patient/{patient_id}"},
            "serviceProvider": {"reference": f"Organization/{org_id}"},
            "period": {"start": start},
            "reasonCode": [
                {
                    "coding": [
                        {
                            "system": "http://hl7.org/fhir/sid/icd-10",
                            "code": icd,
                            "display": diag,
                        }
                    ]
                }
            ],
            "extension": [{"url": "cost_baht", "valueInteger": cost}],
        },
    }


def _bundle(entries, total=None, next_url=None, self_url="https://sim-hospital.zephyr-dssi.dev/fhir/x"):
    links = [{"relation": "self", "url": self_url}]
    if next_url:
        links.append({"relation": "next", "url": next_url})
    return {
        "resourceType": "Bundle",
        "type": "searchset",
        "total": len(entries) if total is None else total,
        "link": links,
        "entry": entries,
    }


def _mock_json_resp(payload):
    m = MagicMock()
    m.json.return_value = payload
    return m


class HospitalParserTests(TestCase):
    def test_normalize_icd10_handles_dots_case_and_invalid_codes(self):
        self.assertEqual(parsers.normalize_icd10(" J06.9 "), ("J06.9", "J069"))
        self.assertEqual(parsers.normalize_icd10("j069"), ("j069", "J069"))
        self.assertEqual(parsers.normalize_icd10("I10"), ("I10", "I10"))
        self.assertEqual(parsers.normalize_icd10("BAD$$"), ("BAD$$", None))
        self.assertEqual(parsers.normalize_icd10(""), (None, None))
        self.assertEqual(parsers.normalize_icd10(None), (None, None))

    def test_parse_organizations_patients_encounters_and_quality_traps(self):
        org_bundle = _bundle(
            [
                _fhir_org_resource("10000", "รพ.กทม", state="กรุงเทพมหานคร", lat=13.756, lon=100.502),
                _fhir_org_resource("34028", "รพ.อุบลราชธานี", state="อุบลราชธานี", beds=843),
                _fhir_org_resource("34029", "รพ.ป่าตาล", org_type="โรงพยาบาลชุมชน", state="อุบลราชธานี", lat=15.081, lon=104.589, beds=49),
            ]
        )
        orgs, nationwide = parsers.parse_organizations_bundle(org_bundle)
        self.assertEqual(nationwide, 3)
        self.assertEqual([o.hospital_code for o in orgs], ["34028", "34029"])

        # Patients:
        # pk_same has 2 HNs across 34028 & 34029 (same birthDate)
        # pk_conflict has 2 HNs with conflicting birthDate + registered_date < birthDate + out-of-province village 33010101
        pts_34028, p_iss1 = parsers.parse_patients_entries(
            [
                _fhir_patient_entry("34028", "47-0100241", person_key="pk_same", birth="1980-05-10", reg_date="2010-01-01"),
                _fhir_patient_entry("34028", "47-0100999", person_key="pk_conflict", birth="1990-05-10", reg_date="1985-01-01", village="33010101"),
            ],
            hospital_code="34028",
        )
        pts_34029, p_iss2 = parsers.parse_patients_entries(
            [
                _fhir_patient_entry("34029", "47-2100029", person_key="pk_same", birth="1980-05-10", reg_date="2015-06-01"),
                _fhir_patient_entry("34029", "47-2100888", person_key="pk_conflict", birth="1992-05-10", reg_date="2018-01-01"),
            ],
            hospital_code="34029",
        )
        all_pts = pts_34028 + pts_34029
        known_ids = {p.patient_id for p in all_pts}

        # Encounters: J069 (undotted) on 34028, J06.9 (dotted) + invalid ICD + orphan + 2024 out-of-year on 34029
        enc_34028, dot1, undot1, e_iss1 = parsers.parse_encounters_entries(
            [
                _fhir_encounter_entry("1", "34028", "34028-47-0100241", cls_code="AMB", icd="J069", cost=200),
                _fhir_encounter_entry("2", "34028", "34028-47-0100241", cls_code="EMER", cls_disp="ER", icd="I10", cost=800),
            ],
            hospital_code="34028",
            year=2025,
            known_patient_ids=known_ids,
        )
        enc_34029, dot2, undot2, e_iss2 = parsers.parse_encounters_entries(
            [
                _fhir_encounter_entry("3", "34029", "34029-47-2100029", cls_code="IMP", cls_disp="IPD", icd="J06.9", cost=12000),
                _fhir_encounter_entry("4", "34029", "34029-47-2100029", cls_code="AMB", icd="BAD$$", cost=150),
                _fhir_encounter_entry("5", "34029", "34029-99-9999999", cls_code="AMB", icd="I10", cost=150),  # orphan
                _fhir_encounter_entry("6", "34029", "34029-47-2100029", cls_code="AMB", start="2024-12-31T23:30:00+07:00", icd="I10"),  # out of year
            ],
            hospital_code="34029",
            year=2025,
            known_patient_ids=known_ids,
        )

        self.assertEqual(len(enc_34028), 2)
        self.assertEqual(len(enc_34029), 2)  # orphan & out_of_year excluded
        # I10 is a 3-char category code (never has a dot in WHO ICD-10), so only 4+ char J069 counts as undotted!
        self.assertEqual((dot1, undot1), (0, 1))
        self.assertEqual((dot2, undot2), (1, 0))
        self.assertEqual([e.encounter_class for e in enc_34028], ["OPD", "ER"])
        self.assertEqual(enc_34029[0].encounter_class, "IPD")
        self.assertEqual(enc_34029[0].icd10_code, "J069")
        self.assertIsNone(enc_34029[1].icd10_code)

        org_qual = [
            HospitalOrganizationQuality(
                hospital_code="34028",
                patient_hn_count=len(pts_34028),
                encounter_count=len(enc_34028),
                dotted_icd10_count=dot1,
                undotted_icd10_count=undot1,
            ),
            HospitalOrganizationQuality(
                hospital_code="34029",
                patient_hn_count=len(pts_34029),
                encounter_count=len(enc_34029),
                dotted_icd10_count=dot2,
                undotted_icd10_count=undot2,
            ),
        ]
        dq = parsers.build_quality(
            organizations=orgs,
            patients=all_pts,
            encounters=enc_34028 + enc_34029,
            org_qualities=org_qual,
            issues=p_iss1 + p_iss2 + e_iss1 + e_iss2,
            nationwide_org_count=nationwide,
        )
        self.assertEqual(dq.total_patient_hn_rows, 4)
        self.assertEqual(dq.unique_person_count, 2)
        self.assertEqual(dq.multi_hn_person_count, 2)
        self.assertEqual(dq.active_2025_hn_count, 2)
        self.assertEqual(dq.active_2025_person_count, 1)  # both active HNs belong to pk_same!
        self.assertEqual(dq.registered_before_birth_count, 1)
        self.assertEqual(dq.out_of_province_village_hn_count, 1)
        self.assertEqual(dq.ubon_prefix_village_hn_count, 3)
        self.assertEqual(dq.raw_distinct_icd10_count, 3)  # J069, I10, J06.9 (valid codes)
        self.assertEqual(dq.normalized_distinct_icd10_count, 2)  # J069, I10

        issue_types = {i.issue_type for i in dq.issues}
        self.assertTrue(
            {
                "icd10_format_mixed",
                "invalid_icd10",
                "multi_hn_person",
                "person_demographics_conflict",
                "registered_before_birth",
                "village_out_of_province",
                "orphan_encounter",
                "out_of_year",
            }.issubset(issue_types)
        )


    def test_no_raw_pii_echoed_in_date_errors_or_invalid_icd10_issues(self):
        with self.assertRaises(ValueError) as ctx_dt:
            parsers.parse_patients_entries(
                [_fhir_patient_entry("34028", "47-0100241", birth="1980-99-99-PII_BIRTH_SECRET")],
                hospital_code="34028",
            )
        self.assertNotIn("PII_BIRTH_SECRET", str(ctx_dt.exception))

        encs, _d, _u, e_issues = parsers.parse_encounters_entries(
            [
                _fhir_encounter_entry(
                    "99",
                    "34028",
                    "34028-47-0100241",
                    icd="LEAK_HN_47-9999999",
                )
            ],
            hospital_code="34028",
            year=2025,
            known_patient_ids={"34028-47-0100241"},
        )
        self.assertIsNone(encs[0].icd10_code)
        for iss in e_issues:
            self.assertNotIn("LEAK_HN_47-9999999", iss.record_key)
            self.assertNotIn("LEAK_HN_47-9999999", iss.detail)


class HospitalServiceTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_validate_next_link_blocks_cross_origin_traversal_and_allows_default_port(self):
        base = "https://sim-hospital.zephyr-dssi.dev"
        ok = services.validate_next_link(
            "https://sim-hospital.zephyr-dssi.dev/fhir/Patient?organization=34028&_offset=500",
            base,
        )
        self.assertTrue(ok.startswith(base + "/fhir/"))
        ok_port = services.validate_next_link(
            "https://sim-hospital.zephyr-dssi.dev:443/fhir/Patient?organization=34028&_offset=500",
            base,
        )
        self.assertIn("/fhir/Patient", ok_port)

        for bad in (
            "https://attacker.example/fhir/Patient?organization=34028",
            "http://sim-hospital.zephyr-dssi.dev/fhir/Patient",
            "https://sim-hospital.zephyr-dssi.dev/admin/secret",
            "https://sim-hospital.zephyr-dssi.dev/fhir/../admin/secret",
            "https://sim-hospital.zephyr-dssi.dev/fhir/%2e%2e/oauth/token",
            "https://sim-hospital.zephyr-dssi.dev/fhir/Patient\\..\\secret",
            "https://user:pass@sim-hospital.zephyr-dssi.dev/fhir/Patient",
            "https://sim-hospital.zephyr-dssi.dev/fhir/Patient#frag",
            "javascript:alert(1)",
        ):
            with self.assertRaises(ValueError, msg=f"Expected ValueError for {bad}"):
                services.validate_next_link(bad, base)

    @patch("apps.hospital.services.http_client.get")
    def test_sync_follows_next_links_persists_to_sqlite_and_preserves_thai_tz(self, mock_get):
        base = settings.service_hospital.rstrip("/")
        next_pt_url = f"{base}/fhir/Patient?organization=34028&_count=500&_offset=1"

        def ok_api(url, params=None, headers=None, auth=None):
            if url == f"{base}/fhir/Organization":
                return _mock_json_resp(_bundle([_fhir_org_resource("34028")]))
            if url == f"{base}/fhir/Patient" and params:
                return _mock_json_resp(
                    _bundle(
                        [_fhir_patient_entry("34028", "47-0100001", person_key="pk1")],
                        total=2,
                        next_url=next_pt_url,
                    )
                )
            if url == next_pt_url:
                return _mock_json_resp(
                    _bundle(
                        [_fhir_patient_entry("34028", "47-0100002", person_key="pk2")],
                        total=2,
                    )
                )
            if url == f"{base}/fhir/Encounter":
                # Verify date filter uses ["ge2025-01-01", "le2025-12-31"]
                self.assertEqual(params["date"], ["ge2025-01-01", "le2025-12-31"])
                return _mock_json_resp(
                    _bundle(
                        [
                            _fhir_encounter_entry(
                                "101",
                                "34028",
                                "34028-47-0100001",
                                start="2025-01-02T00:30:00+07:00",
                            )
                        ]
                    )
                )
            raise AssertionError(f"Unexpected call: {url} {params}")

        mock_get.side_effect = ok_api
        rep, src = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src, "api")
        self.assertEqual(len(rep.organizations), 1)
        self.assertEqual(len(rep.patients), 2)
        self.assertEqual(len(rep.encounters), 1)

        cache.clear()
        rep_db, src_db = services.get_hospital_ubon_data(year=2025, force_refresh=False)
        self.assertEqual(src_db, "database")
        self.assertEqual(rep_db.encounters[0].start_time.utcoffset(), timedelta(hours=7))
        self.assertEqual(rep_db.encounters[0].start_time.date(), date(2025, 1, 2))
        self.assertEqual(rep_db.encounters[0].start_time.hour, 0)

    @patch("apps.hospital.services.time.sleep", return_value=None)
    @patch("apps.hospital.services.http_client.get")
    def test_ssrf_loop_truncation_degraded_refresh_and_secret_redaction_guards(
        self, mock_get, _sleep
    ):
        base = settings.service_hospital.rstrip("/")

        # Populate valid baseline in SQLite (1 org, 2 patients, 2 encounters)
        def baseline(url, params=None, headers=None, auth=None):
            if url.endswith("/fhir/Organization"):
                return _mock_json_resp(_bundle([_fhir_org_resource("34028")]))
            if url.endswith("/fhir/Patient"):
                return _mock_json_resp(
                    _bundle(
                        [
                            _fhir_patient_entry("34028", "47-0100001", person_key="pk1"),
                            _fhir_patient_entry("34028", "47-0100002", person_key="pk2"),
                        ]
                    )
                )
            return _mock_json_resp(
                _bundle(
                    [
                        _fhir_encounter_entry("101", "34028", "34028-47-0100001"),
                        _fhir_encounter_entry("102", "34028", "34028-47-0100002"),
                    ]
                )
            )

        mock_get.side_effect = baseline
        services.get_hospital_ubon_data(year=2025, force_refresh=True)

        # 1) Evil SSRF next link -> must NOT call attacker URL, falls back to SQLite
        called_hosts = []

        def evil_next(url, params=None, headers=None, auth=None):
            called_hosts.append(url)
            if url.endswith("/fhir/Organization"):
                return _mock_json_resp(_bundle([_fhir_org_resource("34028")]))
            return _mock_json_resp(
                _bundle(
                    [_fhir_patient_entry("34028", "47-0100001", person_key="pk1")],
                    total=2,
                    next_url="https://evil.attacker.tld/fhir/Patient?_offset=1",
                )
            )

        mock_get.side_effect = evil_next
        rep1, src1 = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src1, "database")
        self.assertFalse(any("evil.attacker.tld" in u for u in called_hosts))
        self.assertEqual(len(rep1.patients), 2)

        # 2) Repeated next URL loop -> rejected & falls back to SQLite
        loop_url = f"{base}/fhir/Patient?organization=34028&_offset=1"

        def loop_next(url, params=None, headers=None, auth=None):
            if url.endswith("/fhir/Organization"):
                return _mock_json_resp(_bundle([_fhir_org_resource("34028")]))
            return _mock_json_resp(
                _bundle(
                    [_fhir_patient_entry("34028", "47-0100001", person_key="pk1")],
                    total=5,
                    next_url=loop_url,
                )
            )

        mock_get.side_effect = loop_next
        rep2, src2 = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src2, "database")
        self.assertEqual(len(rep2.patients), 2)

        # 3) Truncated bundle (total=2, returned=1, no next link) -> rejected & falls back
        def truncated(url, params=None, headers=None, auth=None):
            if url.endswith("/fhir/Organization"):
                return _mock_json_resp(_bundle([_fhir_org_resource("34028")]))
            return _mock_json_resp(
                _bundle(
                    [_fhir_patient_entry("34028", "47-0100001", person_key="pk1")],
                    total=2,
                )
            )

        mock_get.side_effect = truncated
        rep3, src3 = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src3, "database")
        self.assertEqual(HospitalPatient.objects.count(), 2)

        # 4) Degraded refresh (1 patient instead of 2) + secret leak redaction
        def degraded(url, params=None, headers=None, auth=None):
            if url.endswith("/fhir/Organization"):
                return _mock_json_resp(_bundle([_fhir_org_resource("34028")]))
            if url.endswith("/fhir/Patient"):
                return _mock_json_resp(
                    _bundle([_fhir_patient_entry("34028", "47-0100001", person_key="pk1")])
                )
            return _mock_json_resp(
                _bundle([_fhir_encounter_entry("101", "34028", "34028-47-0100001")])
            )

        mock_get.side_effect = degraded
        rep4, src4 = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src4, "database")
        self.assertEqual(HospitalPatient.objects.count(), 2)

        mock_get.side_effect = RuntimeError(
            f"HTTP Error 401 key={settings.X_API_Key} "
            f"secret={settings.client_secret} Authorization: Bearer leaked_tok_777"
        )
        rep5, src5 = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src5, "database")
        self.assertNotIn(settings.X_API_Key, rep5.upstream_warning or "")
        self.assertNotIn(settings.client_secret, rep5.upstream_warning or "")
        self.assertNotIn("leaked_tok_777", rep5.upstream_warning or "")

    @patch("apps.hospital.services.time.sleep", return_value=None)
    @patch("apps.hospital.services.http_client.get")
    def test_normal_resync_per_hospital_degradation_and_self_link_loop_guards(
        self, mock_get, _sleep
    ):
        base = settings.service_hospital.rstrip("/")

        def make_two_org_api(enc_counts: dict[str, int], self_loop=False, bad_link=False):
            def _handler(url, params=None, headers=None, auth=None):
                if url.endswith("/fhir/Organization"):
                    return _mock_json_resp(
                        _bundle(
                            [
                                _fhir_org_resource("34028"),
                                _fhir_org_resource("34029", "รพ.ป่าตาล", "โรงพยาบาลชุมชน", lat=15.081, lon=104.589, beds=49),
                            ]
                        )
                    )
                org = (params or {}).get("organization")
                if url.endswith("/fhir/Patient"):
                    if self_loop:
                        self_u = f"{base}/fhir/Patient?organization={org}&_count=500"
                        return _mock_json_resp(
                            _bundle(
                                [_fhir_patient_entry(org, "47-0100001", person_key=f"pk_{org}")],
                                total=2,
                                next_url=self_u,
                                self_url=self_u,
                            )
                        )
                    if bad_link:
                        b = _bundle([_fhir_patient_entry(org, "47-0100001", person_key=f"pk_{org}")])
                        b["link"] = {"relation": "self"}
                        return _mock_json_resp(b)
                    return _mock_json_resp(
                        _bundle([_fhir_patient_entry(org, "47-0100001", person_key=f"pk_{org}")])
                    )
                cnt = enc_counts[org]
                return _mock_json_resp(
                    _bundle(
                        [
                            _fhir_encounter_entry(
                                f"{org}_{i}",
                                org,
                                f"{org}-47-0100001",
                                cost=200 + i,
                            )
                            for i in range(cnt)
                        ]
                    )
                )
            return _handler

        # 1) Initial sync: 34028=2 encs, 34029=2 encs (total 4)
        mock_get.side_effect = make_two_org_api({"34028": 2, "34029": 2})
        rep_init, src_init = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src_init, "api")
        self.assertEqual(len(rep_init.encounters), 4)

        # 2) Normal second resync: 34028 grows to 3 encs, 34029 stays 2 encs (total 5)
        mock_get.side_effect = make_two_org_api({"34028": 3, "34029": 2})
        rep_resync, src_resync = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src_resync, "api")
        self.assertEqual(len(rep_resync.encounters), 5)
        self.assertEqual(HospitalEncounter.objects.count(), 5)

        # 3) Per-hospital degradation: 34028 grows to 6, but 34029 drops from 2 -> 1 (total 7 > 5, must still block!)
        mock_get.side_effect = make_two_org_api({"34028": 6, "34029": 1})
        rep_deg, src_deg = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src_deg, "database")
        self.assertEqual(len(rep_deg.encounters), 5)
        self.assertEqual(HospitalEncounter.objects.count(), 5)

        # 4) Page-1 next pointing to page-1 self URL -> caught immediately on page 1 without refetching page 1!
        called = []
        base_handler = make_two_org_api({"34028": 3, "34029": 2}, self_loop=True)

        def track_self_loop(url, params=None, headers=None, auth=None):
            called.append(url)
            return base_handler(url, params=params, headers=headers, auth=auth)

        mock_get.side_effect = track_self_loop
        rep_loop, src_loop = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src_loop, "database")
        self.assertEqual(len(called), 2)  # Only /fhir/Organization + page 1 of /fhir/Patient!

        # 5) Malformed non-list Bundle.link -> rejected & falls back
        mock_get.side_effect = make_two_org_api({"34028": 3, "34029": 2}, bad_link=True)
        rep_badlink, src_badlink = services.get_hospital_ubon_data(year=2025, force_refresh=True)
        self.assertEqual(src_badlink, "database")


# ---------------------------------------------------------------------------
# Task 3: View & Dashboard UI Tests (/hospital/ — Aggregate Only, Zero PII, Esri Tiles)
# ---------------------------------------------------------------------------
from django.urls import reverse  # noqa: E402


def _sample_hospital_report() -> HospitalUbonReportResponse:
    org_bundle = _bundle(
        [
            _fhir_org_resource("34028", "โรงพยาบาลอุบลราชธานี", state="อุบลราชธานี", beds=843),
            _fhir_org_resource(
                "34029",
                "โรงพยาบาลป่าตาล",
                org_type="โรงพยาบาลชุมชน",
                state="อุบลราชธานี",
                lat=15.081,
                lon=104.589,
                beds=49,
            ),
        ]
    )
    orgs, nationwide = parsers.parse_organizations_bundle(org_bundle)
    pts_1, p_iss1 = parsers.parse_patients_entries(
        [
            _fhir_patient_entry(
                "34028",
                "47-0100241",
                person_key="pk_secret_same_01",
                gender="male",
                birth="1980-05-10",
                scheme="ข้าราชการ",
                reg_date="2010-01-01",
            ),
            _fhir_patient_entry(
                "34028",
                "47-0100999",
                person_key="pk_secret_other_02",
                gender="female",
                birth="1990-07-19",
                scheme="บัตรทอง",
                reg_date="1985-01-01",
                village="33010101",
            ),
            _fhir_patient_entry(
                "34028",
                "47-0100777",
                person_key="pk_secret_anom_03",
                gender="female",
                birth="1985-03-15",
                scheme="ประกันสังคม",
                reg_date="1980-01-01",
            ),
        ],
        hospital_code="34028",
    )
    pts_2, p_iss2 = parsers.parse_patients_entries(
        [
            _fhir_patient_entry(
                "34029",
                "47-2100029",
                person_key="pk_secret_same_01",
                gender="male",
                birth="1980-05-10",
                scheme="ข้าราชการ",
                reg_date="2015-06-01",
            ),
            _fhir_patient_entry(
                "34029",
                "47-2100888",
                person_key="pk_secret_other_02",
                gender="female",
                birth="1990-07-19",
                scheme="บัตรทอง",
                reg_date="2018-01-01",
            ),
        ],
        hospital_code="34029",
    )
    all_pts = pts_1 + pts_2
    known = {p.patient_id for p in all_pts}
    enc_1, d1, u1, e_iss1 = parsers.parse_encounters_entries(
        [
            _fhir_encounter_entry("1", "34028", "34028-47-0100241", cls_code="AMB", icd="J069", cost=200),
            _fhir_encounter_entry("2", "34028", "34028-47-0100241", cls_code="EMER", cls_disp="ER", icd="I10", diag="ความดันโลหิตสูง", cost=800),
        ],
        hospital_code="34028",
        year=2025,
        known_patient_ids=known,
    )
    enc_2, d2, u2, e_iss2 = parsers.parse_encounters_entries(
        [
            _fhir_encounter_entry("3", "34029", "34029-47-2100029", cls_code="IMP", cls_disp="IPD", icd="J06.9", cost=12000),
            _fhir_encounter_entry("4", "34029", "34029-47-2100029", cls_code="AMB", icd="I10", diag="ความดันโลหิตสูง", cost=300),
            _fhir_encounter_entry("5", "34029", "34029-47-2100029", cls_code="AMB", icd="PII_BAD_CODE_47-8888", diag="รหัสเสีย", cost=100),
        ],
        hospital_code="34029",
        year=2025,
        known_patient_ids=known,
    )
    oqs = [
        HospitalOrganizationQuality(
            hospital_code="34028",
            patient_hn_count=len(pts_1),
            encounter_count=len(enc_1),
            dotted_icd10_count=d1,
            undotted_icd10_count=u1,
        ),
        HospitalOrganizationQuality(
            hospital_code="34029",
            patient_hn_count=len(pts_2),
            encounter_count=len(enc_2),
            dotted_icd10_count=d2,
            undotted_icd10_count=u2,
        ),
    ]
    dq = parsers.build_quality(
        organizations=orgs,
        patients=all_pts,
        encounters=enc_1 + enc_2,
        org_qualities=oqs,
        issues=p_iss1 + p_iss2 + e_iss1 + e_iss2,
        nationwide_org_count=nationwide,
    )
    return HospitalUbonReportResponse(
        province="อุบลราชธานี",
        year=2025,
        organizations=orgs,
        patients=all_pts,
        encounters=enc_1 + enc_2,
        data_quality=dq,
        synced_at=datetime(2026, 12, 9, 3, 0, tzinfo=timezone.utc),
    )


class HospitalViewTests(TestCase):
    @patch("apps.hospital.views.services.get_hospital_ubon_data")
    def test_hospital_dashboard_renders_kpis_dedupes_persons_normalizes_icd_and_hides_pii(
        self, mock_get_data
    ):
        mock_get_data.return_value = (_sample_hospital_report(), "database")
        resp = self.client.get(reverse("hospital"))
        self.assertEqual(resp.status_code, 200)
        mock_get_data.assert_called_once_with(year=2025, force_refresh=False)

        html = resp.content.decode("utf-8")
        self.assertIn("โรงพยาบาลและการรับบริการ", html)
        self.assertIn("โรงพยาบาลอุบลราชธานี", html)
        self.assertIn(
            "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
            html,
        )
        self.assertNotIn("tile.openstreetmap.org", html)

        # Strict PII check: no HN, patient_id, person_key, or individual birthDate in HTML/JSON
        for pii_token in (
            "47-0100241",
            "47-0100999",
            "47-2100029",
            "47-2100888",
            "47-0100777",
            "pk_secret_same_01",
            "pk_secret_other_02",
            "pk_secret_anom_03",
            "1980-05-10",
            "1990-07-19",
            "1985-03-15",
            "PII_BAD_CODE_47-8888",
        ):
            self.assertNotIn(pii_token, html)

        stats = resp.context["stats"]
        self.assertEqual(stats["total_organizations"], 2)
        self.assertEqual(stats["total_beds"], 892)
        self.assertEqual(stats["unique_persons"], 3)
        self.assertEqual(stats["valid_age_persons"], 2)
        self.assertEqual(stats["total_patient_hns"], 5)
        self.assertEqual(stats["active_2025_persons"], 1)
        self.assertEqual(stats["active_2025_hns"], 2)
        self.assertEqual(stats["total_encounters"], 5)
        self.assertEqual(stats["opd_count"], 3)
        self.assertEqual(stats["er_count"], 1)
        self.assertEqual(stats["ipd_count"], 1)

        pyramid = resp.context["charts_payload"]["age_gender_pyramid"]
        self.assertEqual(sum(pyramid["male"]) + sum(pyramid["female"]), 2)

        by_icd = {d["icd10_code"]: d for d in resp.context["diseases_payload"]}
        self.assertIn("J069", by_icd)
        self.assertNotIn("J06.9", by_icd)
        self.assertEqual(by_icd["J069"]["visit_count"], 2)
        self.assertEqual(by_icd["J069"]["unique_patients"], 1)
        self.assertEqual(by_icd["J069"]["raw_variants_count"], 2)

    @patch("apps.hospital.views.services.get_hospital_ubon_data")
    def test_hospital_view_refresh_query_param_and_error_redaction(self, mock_get_data):
        mock_get_data.return_value = (_sample_hospital_report(), "api")
        resp_refresh = self.client.get(reverse("hospital") + "?refresh=1")
        self.assertEqual(resp_refresh.status_code, 200)
        mock_get_data.assert_called_once_with(year=2025, force_refresh=True)

        mock_get_data.reset_mock()
        mock_get_data.side_effect = RuntimeError(
            f"FHIR down key={settings.X_API_Key} "
            f"secret={settings.client_secret} Bearer secret_tok_888"
        )
        resp_err = self.client.get(reverse("hospital"))
        self.assertEqual(resp_err.status_code, 200)
        self.assertEqual(resp_err.context["data_from"], "error")
        err_html = resp_err.content.decode("utf-8")
        self.assertNotIn(settings.X_API_Key, err_html)
        self.assertNotIn(settings.client_secret, err_html)
        self.assertNotIn("secret_tok_888", err_html)
