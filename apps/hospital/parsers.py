"""แปลงและตรวจสอบข้อมูล FHIR R4 อย่างย่อ (Organization, Patient, Encounter) จาก sim-hospital"""

import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any

from pydantic import ValidationError

from core.schemas import (
    HospitalDataQuality,
    HospitalEncounterRecord,
    HospitalIssue,
    HospitalOrganizationQuality,
    HospitalOrganizationRecord,
    HospitalPatientRecord,
)

TH_TZ = timezone(timedelta(hours=7))
UBON_PROVINCE_CODE = "34"
ISO_DATE_PATTERN = re.compile(r"\A\d{4}-\d{2}-\d{2}\Z")
ICD10_NORMALIZED_PATTERN = re.compile(r"\A[A-Z]\d{2}[A-Z0-9]{0,4}\Z")

ENCOUNTER_CLASS_MAP: dict[str, str] = {
    "AMB": "OPD",
    "OPD": "OPD",
    "EMER": "ER",
    "ER": "ER",
    "IMP": "IPD",
    "IPD": "IPD",
}


def normalize_icd10(raw: Any) -> tuple[str | None, str | None]:
    """คืน (icd10_raw_clean, icd10_normalized) โดยตัดจุดและแปลงเป็นตัวพิมพ์ใหญ่; หากรหัสผิดรูปคืน (raw, None)"""
    if raw is None:
        return None, None
    if isinstance(raw, bool) or not isinstance(raw, str):
        return str(raw), None
    cleaned = raw.strip()
    if not cleaned:
        return None, None
    compact = cleaned.replace(".", "").upper()
    if not ICD10_NORMALIZED_PATTERN.match(compact):
        return cleaned, None
    return cleaned, compact


def _parse_iso_date(raw: Any, field_name: str) -> date | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValueError(f"ฟิลด์ '{field_name}' ต้องเป็นข้อความวันที่ YYYY-MM-DD")
    cleaned = raw.strip()
    if not cleaned:
        return None
    if not ISO_DATE_PATTERN.match(cleaned):
        raise ValueError(f"ฟิลด์ '{field_name}' ไม่ตรงรูปแบบวันที่ YYYY-MM-DD")
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        raise ValueError(f"ฟิลด์ '{field_name}' เป็นวันที่ไม่มีอยู่จริงตามปฏิทิน") from None


def _parse_aware_thai_datetime(raw: Any, field_name: str) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"ฟิลด์ '{field_name}' ต้องเป็นข้อความวันเวลา ISO-8601")
    cleaned = raw.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        raise ValueError(f"ฟิลด์ '{field_name}' แปลงเป็นวันเวลา ISO-8601 ไม่ได้") from None
    if dt.tzinfo is None:
        raise ValueError(f"ฟิลด์ '{field_name}' ไม่มีข้อมูลเขตเวลา (timezone)")
    return dt.astimezone(TH_TZ)


def _extract_extensions(ext_list: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(ext_list, list):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for item in ext_list:
        if isinstance(item, dict) and isinstance(item.get("url"), str):
            out[item["url"].strip()] = item
    return out


def parse_organizations_bundle(
    bundle: Any,
    province: str = "อุบลราชธานี",
) -> tuple[list[HospitalOrganizationRecord], int]:
    """แปลง FHIR Bundle ของ Organization และคัดเฉพาะจังหวัดเป้าหมาย"""
    if not isinstance(bundle, dict) or bundle.get("resourceType") != "Bundle":
        raise ValueError("ข้อมูล Organization ไม่ใช่ FHIR Bundle ที่ถูกต้อง")
    entries = bundle.get("entry")
    if entries is None:
        entries = []
    if not isinstance(entries, list):
        raise ValueError("ฟิลด์ entry ใน Organization Bundle ต้องเป็นรายการ")

    total = bundle.get("total")
    if total is not None:
        if isinstance(total, bool) or not isinstance(total, int) or total < 0:
            raise ValueError("ค่า total ใน Organization Bundle ไม่ถูกต้อง")
        if len(entries) != total:
            raise ValueError(f"จำนวน Organization ไม่ตรงกับ total ({len(entries)}/{total})")

    nationwide_count = 0
    matched: list[HospitalOrganizationRecord] = []
    seen_codes: set[str] = set()

    for idx, entry in enumerate(entries, start=1):
        res = entry.get("resource") if isinstance(entry, dict) else None
        if not isinstance(res, dict) or res.get("resourceType") != "Organization":
            raise ValueError(f"รายการ Organization ลำดับที่ {idx} ไม่ใช่ resourceType Organization")
        nationwide_count += 1

        addr_list = res.get("address")
        state = ""
        if isinstance(addr_list, list) and addr_list and isinstance(addr_list[0], dict):
            state = str(addr_list[0].get("state") or "").strip()
        if state != province:
            continue

        hcode = str(res.get("id") or "").strip()
        if not hcode or hcode in seen_codes:
            continue

        type_list = res.get("type")
        htype = ""
        if isinstance(type_list, list) and type_list and isinstance(type_list[0], dict):
            htype = str(type_list[0].get("text") or "").strip()

        pos = res.get("position") if isinstance(res.get("position"), dict) else {}
        exts = _extract_extensions(res.get("extension"))
        beds_ext = exts.get("beds", {})
        beds_val = beds_ext.get("valueInteger") if "valueInteger" in beds_ext else None

        try:
            org_rec = HospitalOrganizationRecord(
                hospital_code=hcode,
                name=str(res.get("name") or "").strip(),
                hospital_type=htype or "ไม่ระบุประเภท",
                province=state,
                latitude=pos.get("latitude"),
                longitude=pos.get("longitude"),
                beds=beds_val,
            )
        except ValidationError as exc:
            raise ValueError(
                f"ข้อมูลโรงพยาบาลรหัส '{hcode}' ไม่ผ่านเกณฑ์ Schema ({exc.error_count()} จุด)"
            ) from None

        seen_codes.add(hcode)
        matched.append(org_rec)

    matched.sort(key=lambda o: o.hospital_code)
    return matched, nationwide_count


def parse_patients_entries(
    entries: list[dict[str, Any]],
    hospital_code: str,
) -> tuple[list[HospitalPatientRecord], list[HospitalIssue]]:
    """แปลงรายการ FHIR Patient entry ของหนึ่งโรงพยาบาล (ไม่ใส่ข้อมูลส่วนบุคคลลงใน HospitalIssue)"""
    if not isinstance(entries, list):
        raise ValueError("รายการ Patient entries ต้องเป็น list")

    patients: list[HospitalPatientRecord] = []
    seen_ids: set[str] = set()
    missing_field_counts: Counter[str] = Counter()

    for idx, entry in enumerate(entries, start=1):
        res = entry.get("resource") if isinstance(entry, dict) else None
        if not isinstance(res, dict) or res.get("resourceType") != "Patient":
            raise ValueError(f"รายการ Patient ลำดับที่ {idx} ของ รพ.{hospital_code} ไม่ถูกต้อง")

        pid = str(res.get("id") or "").strip()
        if not pid.startswith(f"{hospital_code}-"):
            raise ValueError(
                f"รหัส Patient.id รูปแบบไม่ตรงกับโรงพยาบาล {hospital_code} (ลำดับที่ {idx})"
            )
        if pid in seen_ids:
            continue

        managed_ref = ""
        if isinstance(res.get("managingOrganization"), dict):
            managed_ref = str(res["managingOrganization"].get("reference") or "").strip()
        if managed_ref and managed_ref != f"Organization/{hospital_code}":
            raise ValueError(
                f"managingOrganization '{managed_ref}' ไม่ตรงกับ Organization/{hospital_code}"
            )

        idents: dict[str, str] = {}
        if isinstance(res.get("identifier"), list):
            for ident in res["identifier"]:
                if isinstance(ident, dict) and isinstance(ident.get("system"), str):
                    val = str(ident.get("value") or "").strip()
                    if val:
                        idents[ident["system"].strip()] = val

        hn = idents.get("hn") or pid[len(hospital_code) + 1 :]
        person_key = idents.get("person_key") or ""
        if not person_key:
            raise ValueError(f"ข้อมูลผู้ป่วยของ รพ.{hospital_code} ลำดับที่ {idx} ขาด person_key")

        raw_gender = str(res.get("gender") or "unknown").strip().lower()
        gender = raw_gender if raw_gender in {"male", "female", "other", "unknown"} else "unknown"

        birth_date = _parse_iso_date(res.get("birthDate"), "birthDate")
        if birth_date is None:
            missing_field_counts["birthDate"] += 1

        village_code: str | None = None
        if isinstance(res.get("address"), list):
            for addr in res["address"]:
                if isinstance(addr, dict):
                    a_exts = _extract_extensions(addr.get("extension"))
                    if "village_code" in a_exts:
                        v_raw = a_exts["village_code"].get("valueString")
                        if isinstance(v_raw, str) and v_raw.strip():
                            village_code = v_raw.strip()
                            break
        if village_code is None:
            missing_field_counts["village_code"] += 1

        exts = _extract_extensions(res.get("extension"))
        ins_raw = exts.get("insurance_scheme", {}).get("valueString")
        insurance = str(ins_raw).strip() if isinstance(ins_raw, str) and ins_raw.strip() else None
        if insurance is None:
            missing_field_counts["insurance_scheme"] += 1

        reg_raw = exts.get("registered_date", {}).get("valueDate")
        reg_date = _parse_iso_date(reg_raw, "registered_date")

        try:
            pt_rec = HospitalPatientRecord(
                patient_id=pid,
                hospital_code=hospital_code,
                hn=hn,
                person_key=person_key,
                gender=gender,
                birth_date=birth_date,
                village_code=village_code,
                insurance_scheme=insurance,
                registered_date=reg_date,
            )
        except ValidationError as exc:
            raise ValueError(
                f"ข้อมูลผู้ป่วยของ รพ.{hospital_code} ลำดับที่ {idx} ไม่ผ่านเกณฑ์ Schema ({exc.error_count()} จุด)"
            ) from None

        seen_ids.add(pid)
        patients.append(pt_rec)

    issues: list[HospitalIssue] = []
    for fname, cnt in sorted(missing_field_counts.items()):
        issues.append(
            HospitalIssue(
                record_key=f"org:{hospital_code}:patient.{fname}",
                issue_type="missing_value",
                count=cnt,
                detail=f"รพ.{hospital_code} มีทะเบียนผู้ป่วยที่ขาดค่า '{fname}' จำนวน {cnt} รายการ (เก็บเป็น None)",
            )
        )

    patients.sort(key=lambda p: p.patient_id)
    return patients, issues


def parse_encounters_entries(
    entries: list[dict[str, Any]],
    hospital_code: str,
    year: int,
    known_patient_ids: set[str],
) -> tuple[list[HospitalEncounterRecord], int, int, list[HospitalIssue]]:
    """แปลงรายการ FHIR Encounter ของหนึ่งโรงพยาบาล พร้อมกรองปีเป้าหมายและตรวจรหัส ICD-10"""
    if not isinstance(entries, list):
        raise ValueError("รายการ Encounter entries ต้องเป็น list")

    encounters: list[HospitalEncounterRecord] = []
    seen_eids: set[str] = set()
    dotted_count = 0
    undotted_count = 0
    orphan_count = 0
    out_of_year_count = 0
    invalid_icd_count = 0
    missing_counts: Counter[str] = Counter()

    for idx, entry in enumerate(entries, start=1):
        res = entry.get("resource") if isinstance(entry, dict) else None
        if not isinstance(res, dict) or res.get("resourceType") != "Encounter":
            raise ValueError(f"รายการ Encounter ลำดับที่ {idx} ของ รพ.{hospital_code} ไม่ถูกต้อง")

        eid = str(res.get("id") or "").strip()
        if not eid:
            raise ValueError(f"รายการ Encounter ลำดับที่ {idx} ของ รพ.{hospital_code} ไม่มี id")
        if eid in seen_eids:
            continue

        sp_ref = ""
        if isinstance(res.get("serviceProvider"), dict):
            sp_ref = str(res["serviceProvider"].get("reference") or "").strip()
        if sp_ref and sp_ref != f"Organization/{hospital_code}":
            raise ValueError(
                f"Encounter/{eid} มี serviceProvider '{sp_ref}' ไม่ตรงกับ Organization/{hospital_code}"
            )

        period = res.get("period") if isinstance(res.get("period"), dict) else {}
        start_th = _parse_aware_thai_datetime(period.get("start"), "Encounter.period.start")
        if start_th.year != year:
            out_of_year_count += 1
            continue

        subj = res.get("subject") if isinstance(res.get("subject"), dict) else {}
        subj_ref = str(subj.get("reference") or "").strip()
        if not subj_ref.startswith("Patient/"):
            raise ValueError(f"Encounter/{eid} มี subject.reference ไม่ถูกต้อง")
        patient_id = subj_ref[len("Patient/") :].strip()
        if patient_id not in known_patient_ids:
            orphan_count += 1
            continue

        cls_obj = res.get("class") if isinstance(res.get("class"), dict) else {}
        raw_cls_code = str(cls_obj.get("code") or "").strip().upper()
        raw_cls_disp = str(cls_obj.get("display") or "").strip().upper()
        mapped_cls = ENCOUNTER_CLASS_MAP.get(raw_cls_code) or ENCOUNTER_CLASS_MAP.get(raw_cls_disp)
        if mapped_cls is None:
            raise ValueError(
                f"Encounter/{eid} มีประเภทการรับบริการไม่รู้จัก (code='{raw_cls_code}', display='{raw_cls_disp}')"
            )

        raw_icd: Any = None
        diag_th: str | None = None
        rc_list = res.get("reasonCode")
        if isinstance(rc_list, list) and rc_list and isinstance(rc_list[0], dict):
            coding_list = rc_list[0].get("coding")
            if isinstance(coding_list, list) and coding_list and isinstance(coding_list[0], dict):
                raw_icd = coding_list[0].get("code")
                d_val = coding_list[0].get("display")
                if isinstance(d_val, str) and d_val.strip():
                    diag_th = d_val.strip()

        icd_clean, icd_norm = normalize_icd10(raw_icd)
        if icd_clean is None:
            missing_counts["icd10_code"] += 1
        elif icd_norm is None:
            invalid_icd_count += 1
        elif len(icd_norm) >= 4:
            # รหัสหมวด 3 หลัก (เช่น I10, A91) ไม่มีจุดทศนิยมตามมาตรฐาน WHO ICD-10 อยู่แล้ว จึงนับเฉพาะรหัสย่อย 4+ หลัก
            if "." in icd_clean:
                dotted_count += 1
            else:
                undotted_count += 1

        exts = _extract_extensions(res.get("extension"))
        cost_ext = exts.get("cost_baht", {})
        cost_val = cost_ext.get("valueInteger") if "valueInteger" in cost_ext else None
        if cost_val is None:
            missing_counts["cost_baht"] += 1

        status_str = str(res.get("status") or "unknown").strip()

        try:
            enc_rec = HospitalEncounterRecord(
                encounter_id=eid,
                hospital_code=hospital_code,
                patient_id=patient_id,
                encounter_class=mapped_cls,
                status=status_str,
                start_time=start_th,
                icd10_raw=icd_clean,
                icd10_code=icd_norm,
                diagnosis_th=diag_th,
                cost_baht=cost_val,
            )
        except ValidationError as exc:
            raise ValueError(
                f"Encounter/{eid} ของ รพ.{hospital_code} ไม่ผ่านเกณฑ์ Schema ({exc.error_count()} จุด)"
            ) from None

        seen_eids.add(eid)
        encounters.append(enc_rec)

    issues: list[HospitalIssue] = []
    if orphan_count > 0:
        issues.append(
            HospitalIssue(
                record_key=f"org:{hospital_code}:orphan_encounter",
                issue_type="orphan_encounter",
                count=orphan_count,
                detail=(
                    f"รพ.{hospital_code} พบ Encounter ที่อ้างอิงผู้ป่วยไม่อยู่ในทะเบียนโรงพยาบาล {orphan_count} รายการ "
                    f"— คัดออกเพื่อรักษาความสมบูรณ์ของ ForeignKey"
                ),
            )
        )
    if out_of_year_count > 0:
        issues.append(
            HospitalIssue(
                record_key=f"org:{hospital_code}:out_of_year",
                issue_type="out_of_year",
                count=out_of_year_count,
                detail=(
                    f"รพ.{hospital_code} พบ Encounter ที่เวลาเริ่มรับบริการ (+07:00) อยู่นอกปี {year} จำนวน {out_of_year_count} รายการ — คัดออก"
                ),
            )
        )
    if invalid_icd_count > 0:
        issues.append(
            HospitalIssue(
                record_key=f"org:{hospital_code}:invalid_icd10",
                issue_type="invalid_icd10",
                count=invalid_icd_count,
                detail=(
                    f"รพ.{hospital_code} พบรหัสโรคไม่ตรงรูปแบบมาตรฐาน ICD-10 จำนวน {invalid_icd_count} ครั้ง "
                    f"— ตั้ง icd10_code เป็น None และไม่นำค่าดิบไปแสดงผลเพื่อป้องกันข้อมูลผิดช่องรั่วไหล"
                ),
            )
        )
    for fname, cnt in sorted(missing_counts.items()):
        issues.append(
            HospitalIssue(
                record_key=f"org:{hospital_code}:encounter.{fname}",
                issue_type="missing_value",
                count=cnt,
                detail=f"รพ.{hospital_code} มี Encounter ที่ขาดค่า '{fname}' จำนวน {cnt} ครั้ง (เก็บเป็น None)",
            )
        )

    encounters.sort(key=lambda e: (e.start_time, e.encounter_id))
    return encounters, dotted_count, undotted_count, issues


def build_quality(
    organizations: list[HospitalOrganizationRecord],
    patients: list[HospitalPatientRecord],
    encounters: list[HospitalEncounterRecord],
    org_qualities: list[HospitalOrganizationQuality],
    issues: list[HospitalIssue],
    nationwide_org_count: int = 0,
) -> HospitalDataQuality:
    """สรุปรายงานคุณภาพข้อมูลระดับ Aggregate (ปราศจาก HN หรือ person_key รายบุคคลในข้อความ issue)"""
    all_issues: list[HospitalIssue] = []

    by_person: dict[str, list[HospitalPatientRecord]] = defaultdict(list)
    pk_by_pid: dict[str, str] = {}
    reg_before_birth_by_org: Counter[str] = Counter()
    out_of_prov_by_prefix: Counter[str] = Counter()
    ubon_prefix_count = 0

    for p in patients:
        by_person[p.person_key].append(p)
        pk_by_pid[p.patient_id] = p.person_key
        if (
            p.registered_date is not None
            and p.birth_date is not None
            and p.registered_date < p.birth_date
        ):
            reg_before_birth_by_org[p.hospital_code] += 1

        if p.village_code:
            if p.village_code.startswith(UBON_PROVINCE_CODE):
                ubon_prefix_count += 1
            else:
                out_of_prov_by_prefix[p.village_code[:2]] += 1

    multi_hn_persons = 0
    conflict_persons = 0
    for _pk, group in by_person.items():
        if len(group) > 1:
            multi_hn_persons += 1
            genders = {g.gender for g in group}
            births = {g.birth_date for g in group if g.birth_date is not None}
            if len(genders) > 1 or len(births) > 1:
                conflict_persons += 1

    # 1. ICD-10 mixed formatting across/within hospitals
    raw_codes = {e.icd10_raw for e in encounters if e.icd10_code is not None and e.icd10_raw}
    norm_codes = {e.icd10_code for e in encounters if e.icd10_code is not None}
    total_dotted = sum(oq.dotted_icd10_count for oq in org_qualities)
    total_undotted = sum(oq.undotted_icd10_count for oq in org_qualities)
    if (total_dotted > 0 and total_undotted > 0) or len(raw_codes) > len(norm_codes):
        per_org_txt = ", ".join(
            f"รพ.{oq.hospital_code} (4+ หลักมีจุด {oq.dotted_icd10_count} / ไม่มีจุด {oq.undotted_icd10_count})"
            for oq in org_qualities
        )
        all_issues.append(
            HospitalIssue(
                record_key="icd10:dot_vs_nodot",
                issue_type="icd10_format_mixed",
                count=max(len(raw_codes) - len(norm_codes), 1),
                detail=(
                    f"รหัสโรคย่อย ICD-10 (4+ หลัก) เขียนปะปนทั้งแบบมีจุดและไม่มีจุด ({per_org_txt}) "
                    f"ทำให้รหัสดิบ {len(raw_codes)} รูปแบบ ยุบรวมเหลือ {len(norm_codes)} โรคจริงหลัง Normalize"
                ),
            )
        )

    # 2. Multi-HN persons
    if multi_hn_persons > 0:
        extra_hns = len(patients) - len(by_person)
        all_issues.append(
            HospitalIssue(
                record_key="patient:person_key_dedup",
                issue_type="multi_hn_person",
                count=multi_hn_persons,
                detail=(
                    f"พบผู้ป่วย {multi_hn_persons} คนที่มีเวชระเบียนหลายโรงพยาบาล (รวม HN ซ้ำซ้อน {extra_hns} ใบ) "
                    f"— ใช้ person_key รวมคนไม่ซ้ำเหลือ {len(by_person)} คนจริง"
                ),
            )
        )

    # 3. Conflicting demographics across HNs of same person_key
    if conflict_persons > 0:
        all_issues.append(
            HospitalIssue(
                record_key="patient:demographics_conflict",
                issue_type="person_demographics_conflict",
                count=conflict_persons,
                detail=(
                    f"พบผู้ป่วย {conflict_persons} คนที่ข้อมูลเพศหรือวันเกิดไม่ตรงกันระหว่างโรงพยาบาล "
                    f"— เลือกใช้ข้อมูลจากแถวตัวแทนที่เรียงตามรหัสเวชระเบียนคงที่"
                ),
            )
        )

    # 4. registered_date before birth_date
    total_reg_before_birth = sum(reg_before_birth_by_org.values())
    if total_reg_before_birth > 0:
        breakdown = ", ".join(
            f"รพ.{hcode}: {cnt} HN" for hcode, cnt in sorted(reg_before_birth_by_org.items())
        )
        all_issues.append(
            HospitalIssue(
                record_key="patient:registered_before_birth",
                issue_type="registered_before_birth",
                count=total_reg_before_birth,
                detail=(
                    f"พบวันลงทะเบียนผู้ป่วย (registered_date) ก่อนวันเกิด (birthDate) รวม {total_reg_before_birth} HN "
                    f"({breakdown}) — เก็บค่าดิบไว้ตรวจสอบโดยไม่นำไปใช้คำนวณอายุ"
                ),
            )
        )

    # 5. Out-of-province village_code
    total_out_of_prov = sum(out_of_prov_by_prefix.values())
    if total_out_of_prov > 0:
        prov_breakdown = ", ".join(
            f"รหัสจังหวัด '{pref}xxxxxx': {cnt} HN"
            for pref, cnt in sorted(out_of_prov_by_prefix.items())
        )
        all_issues.append(
            HospitalIssue(
                record_key="patient:village_out_of_province",
                issue_type="village_out_of_province",
                count=total_out_of_prov,
                detail=(
                    f"พบผู้ป่วยนอกเขต จ.อุบลราชธานี มารับบริการรวม {total_out_of_prov} HN ({prov_breakdown}) "
                    f"— แยกออกจากกลุ่มหมู่บ้านในจังหวัด ('34xxxxxx' จำนวน {ubon_prefix_count} HN)"
                ),
            )
        )

    all_issues.extend(issues)

    active_pids = {e.patient_id for e in encounters}
    active_pks = {pk_by_pid[pid] for pid in active_pids if pid in pk_by_pid}

    return HospitalDataQuality(
        nationwide_org_count=nationwide_org_count,
        ubon_org_count=len(organizations),
        total_patient_hn_rows=len(patients),
        unique_person_count=len(by_person),
        multi_hn_person_count=multi_hn_persons,
        active_2025_hn_count=len(active_pids),
        active_2025_person_count=len(active_pks),
        registered_before_birth_count=total_reg_before_birth,
        ubon_prefix_village_hn_count=ubon_prefix_count,
        out_of_province_village_hn_count=total_out_of_prov,
        total_encounter_rows=len(encounters),
        raw_distinct_icd10_count=len(raw_codes),
        normalized_distinct_icd10_count=len(norm_codes),
        organizations=sorted(org_qualities, key=lambda o: o.hospital_code),
        issues=all_issues,
    )
