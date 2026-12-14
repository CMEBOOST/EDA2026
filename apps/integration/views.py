from django.shortcuts import render

from .analysis import build_map_markers
from .comparison import build_head_to_head_comparison, build_stage_gate_ranking
from .services import build_integration_report, load_snapshot


MAP_SERVICE_OPTIONS = (
    {"service": "realestate", "label": "ทำเลห้องเช่า", "color": "#2563eb"},
    {"service": "labor", "label": "สถานประกอบการ", "color": "#16a34a"},
    {"service": "villages", "label": "หมู่บ้าน", "color": "#ca8a04"},
    {"service": "registry", "label": "กิจการทะเบียน", "color": "#9333ea"},
    {"service": "traffic", "label": "จุดตรวจจราจร", "color": "#ea580c"},
    {"service": "telco", "label": "เสาโทรศัพท์", "color": "#0891b2"},
    {"service": "weather", "label": "สถานีอากาศ", "color": "#475569"},
    {"service": "fire", "label": "สถานี / เหตุเพลิงไหม้", "color": "#dc2626"},
    {"service": "hospital", "label": "สถานพยาบาล", "color": "#e11d48"},
)

DATA_LINEAGE_ROWS = (
    {
        "service": "realestate",
        "source": "HTML Scraping",
        "tables": "RealEstateListing",
        "join_fields": "listing_id, latitude, longitude",
        "role": "anchor",
        "role_label": "Anchor",
        "role_badge_class": "bg-blue-100 text-blue-800",
    },
    {
        "service": "labor",
        "source": "REST API (JSON)",
        "tables": "LaborCompany, LaborWorker",
        "join_fields": "ภายใน: company_id | ข้ามระบบ: latitude, longitude + monthly_salary >= 35,000, sample_weight",
        "role": "baseline",
        "role_label": "Baseline",
        "role_badge_class": "bg-emerald-100 text-emerald-800",
    },
    {
        "service": "villages",
        "source": "Excel จปฐ. (.xlsx)",
        "tables": "Village",
        "join_fields": "ข้ามระบบ: latitude, longitude, data_year (2568→2567), avg_income_per_person >= 100,000",
        "role": "baseline",
        "role_label": "Baseline",
        "role_badge_class": "bg-emerald-100 text-emerald-800",
    },
    {
        "service": "registry",
        "source": "CSV (cp874) + holidays.csv",
        "tables": "RegistryEstablishment, RegistryHoliday",
        "join_fields": "กิจการ: (registration_no, branch_no), latitude, longitude, tsic_code | วันหยุด: holiday_date ↔ POS",
        "role": "market",
        "role_label": "Market",
        "role_badge_class": "bg-amber-100 text-amber-800",
    },
    {
        "service": "pos",
        "source": "REST API (Cursor JSON)",
        "tables": "PosStore, PosTransaction, PosCustomer, PosProduct",
        "join_fields": "ภายใน: store_code, customer_id, txn_id | ข้ามระบบ: txn_time (date) ↔ holiday_date",
        "role": "market",
        "role_label": "Market",
        "role_badge_class": "bg-amber-100 text-amber-800",
    },
    {
        "service": "traffic",
        "source": "REST API (JSON)",
        "tables": "TrafficSensor, TrafficReading",
        "join_fields": "ภายใน: sensor_id, period_start | ข้ามระบบ: latitude, longitude",
        "role": "context",
        "role_label": "Context",
        "role_badge_class": "bg-cyan-100 text-cyan-800",
    },
    {
        "service": "telco",
        "source": "REST API + .jsonl.gz",
        "tables": "TelcoTower, TelcoFootfall",
        "join_fields": "ภายใน: tower_id, hour_start | ข้ามระบบ: latitude, longitude",
        "role": "context",
        "role_label": "Context",
        "role_badge_class": "bg-cyan-100 text-cyan-800",
    },
    {
        "service": "weather",
        "source": "REST API (JSON)",
        "tables": "WeatherStation, WeatherDaily",
        "join_fields": "ภายใน: station_id, obs_date | ข้ามระบบ: latitude, longitude",
        "role": "context",
        "role_label": "Context",
        "role_badge_class": "bg-cyan-100 text-cyan-800",
    },
    {
        "service": "fire",
        "source": "XML รายเดือน",
        "tables": "FireStation, FireIncident",
        "join_fields": "ภายใน: station_id, cluster_primary_id | ข้ามระบบ: latitude, longitude",
        "role": "context",
        "role_label": "Context",
        "role_badge_class": "bg-cyan-100 text-cyan-800",
    },
    {
        "service": "hospital",
        "source": "FHIR API (JSON)",
        "tables": "HospitalOrganization, HospitalPatient, HospitalEncounter",
        "join_fields": "ภายใน: hospital_code, patient_id, person_key | ข้ามระบบ: latitude, longitude",
        "role": "context",
        "role_label": "Context",
        "role_badge_class": "bg-cyan-100 text-cyan-800",
    },
)

DATA_QUALITY_HANDLING_ROWS = (
    {
        "service": "fire",
        "category": "coords_time",
        "category_label": "พิกัด / เวลา / รูปแบบ",
        "category_badge_class": "bg-blue-100 text-blue-800",
        "issue_title": "พิกัดสลับช่องและวันที่ พ.ศ.",
        "issue_codes": "swapped_coordinates, parse_be_datetime_th",
        "handling": "ตรวจและสลับค่า latitude/longitude กลับอัตโนมัติพร้อมติด flag coords_swapped และแปลงวันที่ภาษาไทย พ.ศ. เป็น ค.ศ.",
        "impact": "ป้องกันจุดเหตุเพลิงไหม้หลุดออกนอกแผนที่และช่วงเดือนคลาดเคลื่อน",
    },
    {
        "service": "fire",
        "category": "dup_ref",
        "category_label": "ข้อมูลซ้ำ / อ้างอิงผิด",
        "category_badge_class": "bg-amber-100 text-amber-800",
        "issue_title": "ใบแจ้งซ้ำหลายช่องทาง / อ้างสถานีต่างจังหวัด / ขาดเวลาตอบสนอง",
        "issue_codes": "duplicate_incident_report, orphan_station_reference, missing_response_minutes, zero_incident_month",
        "handling": "ยุบเหตุซ้ำ (<= 300 ม. และ <= 30 นาที) เข้าคลัสเตอร์เดียว คัดสถานีต่างจังหวัดออก เก็บค่า response_minutes ที่ว่างเป็น None และยืนยันเดือน 0 เหตุ",
        "impact": "ไม่นับยอดความเสียหาย/บาดเจ็บ/เสียชีวิตเบิ้ลใน integration",
    },
    {
        "service": "hospital",
        "category": "coords_time",
        "category_label": "พิกัด / เวลา / รูปแบบ",
        "category_badge_class": "bg-blue-100 text-blue-800",
        "issue_title": "รหัส ICD-10 มีจุด-ไม่มีจุดปะปน และรหัสผิดรูปแบบ",
        "issue_codes": "icd10_format_mixed, invalid_icd10",
        "handling": "normalize รหัส ICD-10 ให้เป็นมาตรฐานเดียว และตั้ง icd10_code เป็น None หากไม่ตรงรูปแบบมาตรฐาน",
        "impact": "รวมกลุ่มโรคจริงได้ถูกต้อง ไม่แยกนับโรคเดียวกันเป็นคนละรหัส",
    },
    {
        "service": "hospital",
        "category": "dup_ref",
        "category_label": "ข้อมูลซ้ำ / อ้างอิงผิด",
        "category_badge_class": "bg-amber-100 text-amber-800",
        "issue_title": "ผู้ป่วย 1 คนมีหลาย HN / ข้อมูลเพศ-วันเกิดขัดแย้ง / Encounter อ้างอิงผิด",
        "issue_codes": "multi_hn_person, person_demographics_conflict, registered_before_birth, orphan_encounter, out_of_year, village_out_of_province",
        "handling": "รวมคนด้วย person_key คัด orphan_encounter และ out_of_year ออก เก็บวันลงทะเบียนก่อนวันเกิดไว้ตรวจสอบโดยไม่ใช้คำนวณอายุ",
        "impact": "แยกจำนวนผู้ป่วยไม่ซ้ำ (unique person) และขอบเขตบริการในจังหวัดได้แม่นยำ",
    },
    {
        "service": "registry",
        "category": "coords_time",
        "category_label": "พิกัด / เวลา / รูปแบบ",
        "category_badge_class": "bg-blue-100 text-blue-800",
        "issue_title": "CSV เข้ารหัส cp874, วันที่ พ.ศ. และสถานะขัดแย้งกับวันที่เลิก",
        "issue_codes": "cp874, status_date_mismatch, closed_establishment",
        "handling": "ถอดรหัส TIS-620 (cp874) แปลง พ.ศ. เป็น ค.ศ. ตัด dissolved_date ที่ขัดแย้งกับสถานะ และคัดร้านที่เลิกกิจการออกจากการนับคู่แข่ง",
        "impact": "ไม่นำร้านที่ปิดกิจการแล้วมานับเป็นคู่แข่งปัจจุบัน",
    },
    {
        "service": "registry",
        "category": "dup_ref",
        "category_label": "ข้อมูลซ้ำ / อ้างอิงผิด",
        "category_badge_class": "bg-amber-100 text-amber-800",
        "issue_title": "ชื่อร้านซ้ำกัน และวันหยุดซ้อนวันเดียวกัน / วันแคมเปญช้อปปิ้งปะปน",
        "issue_codes": "duplicate_store_name, invalid_row, duplicate_holiday_date, non_official_holiday",
        "handling": "ใช้คู่ (registration_no, branch_no) แทนชื่อร้าน ยุบวันหยุดซ้อนเป็นระดับวัน และแยก shopping_event / observance ออกจากวันหยุดราชการ",
        "impact": "ป้องกันยอดขาย POS เบิ้ลเมื่อเชื่อมกับปฏิทินวันหยุดรายวัน",
    },
    {
        "service": "telco",
        "category": "missing_range",
        "category_label": "ค่าขาดหาย / นอกช่วง",
        "category_badge_class": "bg-rose-100 text-rose-800",
        "issue_title": "ไฟล์รายวันขาดหาย / ชั่วโมงขาด / ค่า null ปิดบังความเป็นส่วนตัว / ค่านอกช่วง",
        "issue_codes": "missing_file, missing_hours_month, suppressed_null_month, out_of_range",
        "handling": "แปลงเวลา UTC เป็น +07:00 เก็บชั่วโมงที่ขาดและค่า out_of_range เป็น None (ไม่เติม 0) และแยกนับ suppressed_null_month",
        "impact": "ค่าเฉลี่ยความหนาแน่นผู้ใช้มือถือไม่ถูกดึงลงด้วยเลข 0 เทียม",
    },
    {
        "service": "traffic",
        "category": "coords_time",
        "category_label": "พิกัด / เวลา / รูปแบบ",
        "category_badge_class": "bg-blue-100 text-blue-800",
        "issue_title": "Timestamp เป็น period_end และข้อมูลชั่วโมงซ้ำ/นอกช่วง",
        "issue_codes": "period_end -> period_start, duplicate_hour, out_of_requested_range, out_of_range, missing_hours_month",
        "handling": "ลบ 1 ชั่วโมงเป็น period_start เก็บแถวแรกเมื่อชั่วโมงซ้ำ ตั้งค่านอก PLAUSIBLE_RANGES เป็น None และคงชั่วโมงที่ขาดไว้โดยไม่เติม 0",
        "impact": "จัดกลุ่มชั่วโมงเร่งด่วนและรายวันตรงเวลาจริงใน +07:00",
    },
    {
        "service": "weather",
        "category": "missing_range",
        "category_label": "ค่าขาดหาย / นอกช่วง",
        "category_badge_class": "bg-rose-100 text-rose-800",
        "issue_title": "ค่า sentinel -999, อุณหภูมิ min > max, วันหายและวันซ้ำ",
        "issue_codes": "-999 -> None, out_of_range, missing_day, duplicate_day, out_of_requested_range",
        "handling": "แปลง -999 และค่านอกช่วง PLAUSIBLE_RANGES (รวมถึงกรณี temp_min_c > temp_max_c) เป็น None และบันทึกวันหายใน missing_day",
        "impact": "ป้องกันค่า -999 ทำให้ค่าเฉลี่ยอุณหภูมิ/ฝน/PM2.5 เพี้ยน",
    },
    {
        "service": "villages",
        "category": "missing_range",
        "category_label": "ค่าขาดหาย / นอกช่วง",
        "category_badge_class": "bg-rose-100 text-rose-800",
        "issue_title": "ข้อมูลรายได้/ครัวเรือนปี 2568 ขาดหายบางหมู่บ้าน",
        "issue_codes": "fallback_2567_villages, dropped_villages",
        "handling": "ใช้ข้อมูลปี 2568 เป็นหลัก หากขาดรายได้หรือครัวเรือนต่ำกว่าเกณฑ์ให้ fallback ใช้ปี 2567 แทน และคัดออกเฉพาะหมู่บ้านที่ขาดทั้ง 2 ปี",
        "impact": "รักษาความครอบคลุมของประชากรเป้าหมายรอบทำเลพร้อมแจ้งคำเตือนในรายงาน",
    },
    {
        "service": "labor / pos / realestate",
        "category": "missing_range",
        "category_badge_class": "bg-rose-100 text-rose-800",
        "issue_title": "API Rate Limit (429), Pagination, HTML Scraping และระบบล่มชั่วคราว",
        "issue_codes": "upstream_warning, DB fallback, Schema Validation",
        "handling": "ตรวจ Pydantic Schema ทุกแถว ตัด ID ซ้ำ ทำ retry เมื่อเจอ 429 (pos) แกะพิกัดจากลิงก์/ข้อความ (realestate) และ fallback อ่านจาก DB พร้อมแจ้ง upstream_warning",
        "impact": "ระบบยังแสดงผลได้อย่างต่อเนื่องโดยไม่เงียบข้อผิดพลาดหรือแสดงข้อมูลปลอม",
    },
    {
        "service": "integration",
        "category": "integration",
        "category_label": "ข้อจำกัดเชิงธุรกิจ",
        "category_badge_class": "bg-purple-100 text-purple-800",
        "issue_title": "ข้อจำกัดการตีความข้ามระบบ (Proxy, Catalog, TSIC Mapping, Spatial Radius)",
        "issue_codes": "POS_PROXY_WARNING, NO_SKU_SALES_WARNING, BUSINESS_MAPPING_WARNING, LOCATION_CONTEXT_WARNING",
        "handling": "แนบคำเตือนกำกับ MetricEvidence ทุกตัวที่มาจากสาขาเดิม, แค็ตตาล็อกที่ไม่มีคีย์เชื่อม SKU, การจัดกลุ่ม TSIC เบื้องต้น และบริบทพื้นที่ใกล้เคียง",
        "impact": "ช่วยให้ผู้ตัดสินใจไม่ตีความข้อมูลบริบทเป็นยอดพยากรณ์โดยตรง",
    },
)


def integration(request):
    snapshot = load_snapshot()
    report = build_integration_report(snapshot)
    head_to_head = build_head_to_head_comparison(snapshot, report)
    head_to_head_charts = (
        [
            dim.chart.model_dump(mode="json")
            for dim in head_to_head.dimensions
            if dim.chart is not None
        ]
        if head_to_head
        else []
    )
    stage_gate_rows = build_stage_gate_ranking(snapshot, report)
    map_markers = [
        marker.model_dump(mode="json")
        for marker in build_map_markers(snapshot)
    ]
    map_rental_marker_count = sum(
        marker["service"] == "realestate" for marker in map_markers
    )
    evidence_by_listing = {
        evidence.listing_id: evidence
        for evidence in report.business_evidence
    }
    candidate_rows = []
    for baseline in report.baseline:
        evidence = evidence_by_listing[baseline.listing.listing_id]
        candidate_rows.append(
            {
                "baseline": baseline,
                "evidence_groups": [
                    {"title": "อุปสงค์และลูกค้า", "metrics": evidence.demand},
                    {
                        "title": "การเข้าถึงและการเดินทาง",
                        "metrics": evidence.access,
                    },
                    {"title": "การแข่งขัน", "metrics": evidence.competition},
                    {"title": "สถานที่และพื้นที่", "metrics": evidence.premises},
                    {
                        "title": "บริบทการดำเนินงาน",
                        "metrics": evidence.operating_context,
                    },
                    {
                        "title": "ความเสี่ยงและบริบทบริการ",
                        "metrics": evidence.risk,
                    },
                ],
                "classifications": evidence.business_classifications,
            }
        )
    return render(
        request,
        "integration/integration.html",
        {
            "report": report,
            "head_to_head": head_to_head,
            "head_to_head_charts": head_to_head_charts,
            "stage_gate_rows": stage_gate_rows,
            "candidate_rows": candidate_rows,
            "map_markers": map_markers,
            "map_rental_marker_count": map_rental_marker_count,
            "map_service_options": MAP_SERVICE_OPTIONS,
            "data_lineage_rows": DATA_LINEAGE_ROWS,
        },
    )


def data_handling(request):
    snapshot = load_snapshot()
    report = build_integration_report(snapshot)
    available_count = sum(1 for src in report.source_status if src.status == "available")
    partial_count = sum(1 for src in report.source_status if src.status == "partial")
    unavailable_count = sum(1 for src in report.source_status if src.status == "unavailable")
    return render(
        request,
        "integration/datahandling.html",
        {
            "report": report,
            "available_count": available_count,
            "partial_count": partial_count,
            "unavailable_count": unavailable_count,
            "data_quality_rows": DATA_QUALITY_HANDLING_ROWS,
        },
    )
