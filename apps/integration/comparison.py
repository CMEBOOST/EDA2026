from collections import defaultdict
from typing import Literal

from core.schemas import Company, RealEstateListingRecord, WeatherDailyRecord
from .analysis import haversine_km
from .schemas import (
    CandidateBaseline,
    CandidateBusinessEvidence,
    ChartDataset,
    ComparisonAdvantage,
    ComparisonDimension,
    ComparisonMetricRow,
    DimensionChart,
    HeadToHeadComparison,
    IntegrationReport,
    IntegrationSnapshot,
    MetricEvidence,
    StageGateRow,
    StageGateTier,
)


VERIFIED_RECOMMENDED_ID = "RE283305"
VERIFIED_CHALLENGER_ID = "RE868352"
OPEN_SAENSUK_LAT = 15.193104
OPEN_SAENSUK_LON = 104.867352
CAMP_SUNPASIT_LAT = 15.20126
CAMP_SUNPASIT_LON = 104.870812
VERIFIED_COORD_TOLERANCE_KM = 0.5
MISSING_TEXT = "ไม่มีข้อมูล"

LEFT_COLOR = "#059669"
RIGHT_VERIFIED_COLOR = "#e11d48"
RIGHT_NEUTRAL_COLOR = "#64748b"
THAI_MONTHS = (
    "ม.ค.",
    "ก.พ.",
    "มี.ค.",
    "เม.ย.",
    "พ.ค.",
    "มิ.ย.",
    "ก.ค.",
    "ส.ค.",
    "ก.ย.",
    "ต.ค.",
    "พ.ย.",
    "ธ.ค.",
)


def _metric_map(items: list[MetricEvidence]) -> dict[str, MetricEvidence]:
    return {item.key: item for item in items}


def _num(metrics: dict[str, MetricEvidence], key: str) -> float | None:
    item = metrics.get(key)
    if item is None or item.suppressed or not isinstance(item.value, (int, float)):
        return None
    return float(item.value)


def _str_val(metrics: dict[str, MetricEvidence], key: str) -> str | None:
    item = metrics.get(key)
    if item is None or item.suppressed or item.value is None:
        return None
    return str(item.value)


def _min_prefixed(
    metrics: dict[str, MetricEvidence],
    prefix: str,
) -> float | None:
    values = [
        float(item.value)
        for key, item in metrics.items()
        if key.startswith(prefix)
        and not item.suppressed
        and isinstance(item.value, (int, float))
    ]
    return min(values) if values else None


def _peak_prefixed(
    metrics: dict[str, MetricEvidence],
    prefix: str,
    suffix: str = "",
) -> tuple[str, float] | None:
    candidates: list[tuple[str, float]] = []
    for key, item in metrics.items():
        if not key.startswith(prefix) or (suffix and not key.endswith(suffix)):
            continue
        if item.suppressed or not isinstance(item.value, (int, float)):
            continue
        hour_part = key[len(prefix) :]
        if suffix:
            hour_part = hour_part[: -len(suffix)]
        candidates.append((hour_part.strip(":_"), float(item.value)))
    if not candidates:
        return None
    return max(candidates, key=lambda pair: pair[1])


def _compare_higher(
    left: float | None,
    right: float | None,
    tol: float = 1e-6,
) -> ComparisonAdvantage:
    if left is None or right is None:
        return "context"
    if abs(left - right) <= tol:
        return "tie"
    return "left" if left > right else "right"


def _compare_lower(
    left: float | None,
    right: float | None,
    tol: float = 1e-6,
) -> ComparisonAdvantage:
    if left is None or right is None:
        return "context"
    if abs(left - right) <= tol:
        return "tie"
    return "left" if left < right else "right"


def _compare_distance_with_coverage(
    l_dist: float | None,
    l_cnt: float | None,
    r_dist: float | None,
    r_cnt: float | None,
    tol: float = 0.02,
) -> ComparisonAdvantage:
    if l_dist is not None and r_dist is not None:
        return _compare_lower(l_dist, r_dist, tol=tol)
    if l_dist is not None and r_cnt == 0:
        return "left"
    if r_dist is not None and l_cnt == 0:
        return "right"
    if l_cnt == 0 and r_cnt == 0:
        return "tie"
    return "context"


def _parse_thai_dmy(value: str | None) -> tuple[int, int, int] | None:
    if not value:
        return None
    parts = value.strip().split("/")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    day, month, year = (int(part) for part in parts)
    return (year, month, day)


def _verdict(
    advantage: Literal["left", "right", "tie"],
    left_id: str,
    right_id: str,
) -> str:
    if advantage == "left":
        return f"{left_id} ได้เปรียบ"
    if advantage == "right":
        return f"{right_id} ได้เปรียบ"
    return "ใกล้เคียงกัน"


def _fmt_float(value: float | None, digits: int = 2, unit: str = "") -> str:
    if value is None:
        return MISSING_TEXT
    suffix = f" {unit}" if unit else ""
    return f"{value:,.{digits}f}{suffix}"


def _fmt_int(value: float | int | None, unit: str = "") -> str:
    if value is None:
        return MISSING_TEXT
    suffix = f" {unit}" if unit else ""
    return f"{int(round(value)):,}{suffix}"


def _fmt_floors_width(listing: RealEstateListingRecord) -> str:
    parts = []
    if listing.floors is not None:
        parts.append(f"{listing.floors} ชั้น")
    if listing.width_m is not None:
        parts.append(f"กว้าง {listing.width_m:.1f} ม.")
    return " · ".join(parts) if parts else MISSING_TEXT


def _company_industry_summary(
    baseline: CandidateBaseline,
    companies_by_id: dict[str, Company],
) -> str:
    if not baseline.companies:
        return "ไม่มีสถานประกอบการเข้าเกณฑ์"
    office_count = 0
    for match in baseline.companies:
        company = companies_by_id.get(match.entity_id)
        if company and (
            "การเงิน" in company.industry_th or "สำนักงาน" in company.industry_th
        ):
            office_count += 1
    if office_count:
        return f"{len(baseline.companies)} แห่ง (กลุ่มการเงิน/สำนักงาน {office_count} แห่ง)"
    return f"{len(baseline.companies)} แห่ง"


def _industry_contributions(
    baseline: CandidateBaseline,
    companies_by_id: dict[str, Company],
) -> dict[str, float]:
    totals: dict[str, float] = defaultdict(float)
    for match in baseline.companies:
        company = companies_by_id.get(match.entity_id)
        label = company.industry_th if company else "ไม่ระบุอุตสาหกรรม"
        totals[label] += match.contribution
    if baseline.target_village_population > 0:
        totals["ประชากรหมู่บ้านรายได้สูง"] += float(
            baseline.target_village_population
        )
    return dict(totals)


def _build_demand_chart(
    left: CandidateBaseline,
    right: CandidateBaseline,
    companies_by_id: dict[str, Company],
    right_color: str,
) -> DimensionChart | None:
    l_ind = _industry_contributions(left, companies_by_id)
    r_ind = _industry_contributions(right, companies_by_id)
    all_industries = sorted(
        set(l_ind) | set(r_ind),
        key=lambda name: -max(l_ind.get(name, 0.0), r_ind.get(name, 0.0)),
    )
    if not all_industries:
        return None

    labels = [*all_industries, "รวมกำลังซื้อ Baseline"]
    left_data = [
        *(round(l_ind.get(name, 0.0), 2) for name in all_industries),
        round(left.total_target_people, 2),
    ]
    right_data = [
        *(round(r_ind.get(name, 0.0), 2) for name in all_industries),
        round(right.total_target_people, 2),
    ]
    return DimensionChart(
        chart_id="chart-demand_profile",
        title="โครงสร้างลูกค้าเป้าหมายถ่วงน้ำหนัก แยกตามกลุ่มอุตสาหกรรมในรัศมี 2 กม.",
        subtitle="เปรียบเทียบที่มาของกำลังซื้อ (คน) แยกตามภาคธุรกิจของนายจ้างและประชากรหมู่บ้านที่เข้าเกณฑ์",
        kind="bar",
        labels=labels,
        datasets=[
            ChartDataset(
                label=left.listing.listing_id,
                data=left_data,
                color=LEFT_COLOR,
            ),
            ChartDataset(
                label=right.listing.listing_id,
                data=right_data,
                color=right_color,
            ),
        ],
        y_label="จำนวนกลุ่มเป้าหมายประมาณการ (คน)",
    )


def _build_demand_dimension(
    left: CandidateBaseline,
    right: CandidateBaseline,
    left_ev: CandidateBusinessEvidence,
    companies_by_id: dict[str, Company],
    right_color: str,
) -> ComparisonDimension:
    left_id = left.listing.listing_id
    right_id = right.listing.listing_id
    demand_map = _metric_map(left_ev.demand)
    avg_ticket = _num(demand_map, "pos_average_ticket_baht_2025")
    avg_basket = _num(demand_map, "pos_average_basket_size_2025")
    pos_peak = _peak_prefixed(demand_map, "pos_transactions_hour_", "_2025")

    pos_behavior = MISSING_TEXT
    if avg_ticket is not None and avg_basket is not None:
        pos_behavior = f"{avg_ticket:,.2f} บ./บิล · {avg_basket:.1f} ชิ้น/บิล"
        if pos_peak:
            pos_behavior += f" (พีค {pos_peak[0]}:00 น.)"

    sample_adv = _compare_higher(
        float(left.target_worker_sample_count),
        float(right.target_worker_sample_count),
    )
    total_adv = _compare_higher(
        left.total_target_people,
        right.total_target_people,
    )

    if {sample_adv, total_adv} == {"left", "right"}:
        dim_adv: Literal["left", "right", "tie"] = "tie"
        if sample_adv == "left":
            summary = (
                f"{left_id} มีจำนวนตัวอย่างพนักงานเงินเดือน ≥ 35,000 บ. ตัวจริงมากกว่า "
                f"({left.target_worker_sample_count} vs {right.target_worker_sample_count} คน) "
                f"ขณะที่ {right_id} มีค่าประมาณการถ่วงน้ำหนักสูงกว่าเล็กน้อย "
                f"({right.total_target_people:,.2f} vs {left.total_target_people:,.2f})"
            )
        else:
            summary = (
                f"{right_id} มีจำนวนตัวอย่างพนักงานเงินเดือน ≥ 35,000 บ. มากกว่า "
                f"ขณะที่ {left_id} มีค่าประมาณการถ่วงน้ำหนักสูงกว่า"
            )
    elif total_adv in ("left", "right"):
        dim_adv = total_adv
        summary = (
            "เปรียบเทียบฐานกำลังซื้อพนักงานรายได้สูงและหมู่บ้านที่เข้าเกณฑ์ในรัศมี 2 กม. "
            "ควบคู่กับขนาดตะกร้าสินค้าอ้างอิงจาก POS"
        )
    else:
        dim_adv = "tie"
        summary = "ฐานกำลังซื้อตามเกณฑ์ Baseline ในรัศมี 2 กม. อยู่ในระดับเดียวกัน"

    rows = [
        ComparisonMetricRow(
            label="ตัวอย่างแรงงานรายได้ ≥ 35,000 บ. (คนจริง)",
            left_value=_fmt_int(left.target_worker_sample_count, "คน"),
            right_value=_fmt_int(right.target_worker_sample_count, "คน"),
            advantage=sample_adv,
        ),
        ComparisonMetricRow(
            label="แรงงานประมาณการถ่วงน้ำหนัก (weighted)",
            left_value=_fmt_float(left.target_workers_estimate, 2, "คน"),
            right_value=_fmt_float(right.target_workers_estimate, 2, "คน"),
            advantage=_compare_higher(
                left.target_workers_estimate, right.target_workers_estimate
            ),
        ),
        ComparisonMetricRow(
            label="ประชากรหมู่บ้านรายได้ ≥ 100,000 บ./ปี",
            left_value=_fmt_int(left.target_village_population, "คน"),
            right_value=_fmt_int(right.target_village_population, "คน"),
            advantage=_compare_higher(
                float(left.target_village_population),
                float(right.target_village_population),
            ),
        ),
        ComparisonMetricRow(
            label="สถานประกอบการที่มีกลุ่มเป้าหมายใน 2 กม.",
            left_value=_company_industry_summary(left, companies_by_id),
            right_value=_company_industry_summary(right, companies_by_id),
            advantage="context",
        ),
        ComparisonMetricRow(
            label="พฤติกรรมตะกร้าสินค้าอ้างอิง (POS ปี 2025)",
            left_value=pos_behavior,
            right_value=pos_behavior,
            advantage="context",
            note="ข้อมูลอ้างอิงร้านเดิม ใช้สะท้อนว่าลูกค้าซื้อครั้งละหลายชิ้นและต้องการที่จอดรถ",
        ),
    ]
    return ComparisonDimension(
        key="demand_profile",
        title="กำลังซื้อและโปรไฟล์ลูกค้าเป้าหมาย",
        source_services=["labor", "villages", "pos"],
        advantage=dim_adv,
        verdict_label=_verdict(dim_adv, left_id, right_id),
        summary=summary,
        rows=rows,
        chart=_build_demand_chart(left, right, companies_by_id, right_color),
    )


def _build_premises_dimension(
    left: CandidateBaseline,
    right: CandidateBaseline,
    right_color: str,
) -> ComparisonDimension:
    left_l = left.listing
    right_l = right.listing
    left_id = left_l.listing_id
    right_id = right_l.listing_id

    left_psm = left_l.rent_baht / left_l.area_sqm
    right_psm = right_l.rent_baht / right_l.area_sqm

    rent_adv = _compare_lower(left_l.rent_baht, right_l.rent_baht)
    psm_adv = _compare_lower(left_psm, right_psm)
    area_adv = _compare_higher(left_l.area_sqm, right_l.area_sqm)
    park_adv = _compare_higher(
        float(left_l.parking_slots), float(right_l.parking_slots)
    )

    scored = (rent_adv, psm_adv, area_adv, park_adv)
    left_wins = sum(adv == "left" for adv in scored)
    right_wins = sum(adv == "right" for adv in scored)
    if left_wins > right_wins:
        dim_adv: Literal["left", "right", "tie"] = "left"
    elif right_wins > left_wins:
        dim_adv = "right"
    else:
        dim_adv = "tie"

    rent_diff = right_l.rent_baht - left_l.rent_baht
    if rent_diff > 0 and left_l.parking_slots > right_l.parking_slots:
        summary = (
            f"{left_id} ประหยัดค่าเช่าได้เดือนละ {rent_diff:,.0f} บ. "
            f"({rent_diff * 12:,.0f} บ./ปี) และมีที่จอดรถ {left_l.parking_slots} คัน "
            f"รองรับลูกค้าซื้อสินค้านำเข้าตะกร้าใหญ่ ขณะที่ {right_id} มีที่จอดรถ "
            f"{right_l.parking_slots} คัน"
        )
    else:
        summary = "เปรียบเทียบต้นทุนค่าเช่า พื้นที่ใช้สอย โครงสร้างอาคาร และที่จอดรถตามประกาศ"

    rows = [
        ComparisonMetricRow(
            label="ค่าเช่ารายเดือน",
            left_value=_fmt_float(left_l.rent_baht, 0, "บาท/เดือน"),
            right_value=_fmt_float(right_l.rent_baht, 0, "บาท/เดือน"),
            advantage=rent_adv,
        ),
        ComparisonMetricRow(
            label="ค่าเช่าต่อตารางเมตร",
            left_value=_fmt_float(left_psm, 2, "บาท/ตร.ม."),
            right_value=_fmt_float(right_psm, 2, "บาท/ตร.ม."),
            advantage=psm_adv,
        ),
        ComparisonMetricRow(
            label="พื้นที่ใช้สอยตามประกาศ",
            left_value=_fmt_float(left_l.area_sqm, 0, "ตร.ม."),
            right_value=_fmt_float(right_l.area_sqm, 0, "ตร.ม."),
            advantage=area_adv,
        ),
        ComparisonMetricRow(
            label="จำนวนชั้น / หน้ากว้าง",
            left_value=_fmt_floors_width(left_l),
            right_value=_fmt_floors_width(right_l),
            advantage="context",
        ),
        ComparisonMetricRow(
            label="จำนวนที่จอดรถตามประกาศ",
            left_value=_fmt_int(left_l.parking_slots, "คัน"),
            right_value=_fmt_int(right_l.parking_slots, "คัน"),
            advantage=park_adv,
        ),
        ComparisonMetricRow(
            label="วันที่พร้อมให้เช่า",
            left_value=left_l.available_from or MISSING_TEXT,
            right_value=right_l.available_from or MISSING_TEXT,
            advantage="context",
        ),
    ]
    left_per_1k = left.total_target_people / (left_l.rent_baht / 1000.0)
    right_per_1k = right.total_target_people / (right_l.rent_baht / 1000.0)
    premises_chart = DimensionChart(
        chart_id="chart-premises_cost",
        title="เปรียบเทียบต้นทุนค่าเช่า ความคุ้มค่า และศักยภาพรองรับลูกค้า (ที่จอดรถ / ชั้นอาคาร)",
        subtitle="เทียบค่าเช่ารายเดือน (พันบาท) สัดส่วนลูกค้าเป้าหมายต่อค่าเช่า 1,000 บ. จำนวนชั้น และที่จอดรถ",
        kind="bar",
        labels=[
            "ค่าเช่ารายเดือน (พันบาท)",
            "ค่าเช่าต่อ 100 ตร.ม. (พันบาท)",
            "ลูกค้าต่อค่าเช่า 1,000 บ. (คน)",
            "จำนวนชั้นอาคาร (ชั้น)",
            "ที่จอดรถ (คัน)",
        ],
        datasets=[
            ChartDataset(
                label=left_id,
                data=[
                    round(left_l.rent_baht / 1000.0, 2),
                    round(left_psm / 10.0, 2),
                    round(left_per_1k, 2),
                    float(left_l.floors) if left_l.floors is not None else None,
                    float(left_l.parking_slots),
                ],
                color=LEFT_COLOR,
            ),
            ChartDataset(
                label=right_id,
                data=[
                    round(right_l.rent_baht / 1000.0, 2),
                    round(right_psm / 10.0, 2),
                    round(right_per_1k, 2),
                    float(right_l.floors) if right_l.floors is not None else None,
                    float(right_l.parking_slots),
                ],
                color=right_color,
            ),
        ],
        y_label="ค่าเปรียบเทียบตามหน่วยของแต่ละตัวชี้วัด",
    )
    return ComparisonDimension(
        key="premises_cost",
        title="กายภาพอาคาร ต้นทุนค่าเช่า และที่จอดรถ",
        source_services=["realestate", "pos"],
        advantage=dim_adv,
        verdict_label=_verdict(dim_adv, left_id, right_id),
        summary=summary,
        rows=rows,
        chart=premises_chart,
    )


def _build_access_chart(
    left_id: str,
    right_id: str,
    left_ev: CandidateBusinessEvidence,
    right_ev: CandidateBusinessEvidence,
    right_color: str,
) -> DimensionChart | None:
    demand_map = _metric_map(left_ev.demand)
    l_acc = _metric_map(left_ev.access)
    r_acc = _metric_map(right_ev.access)

    hours = [f"{hour:02d}" for hour in range(24)]
    labels = [f"{hour}:00" for hour in hours]

    pos_hourly = [
        _num(demand_map, f"pos_transactions_hour_{hour}_2025")
        for hour in hours
    ]
    l_trf_hourly = [
        _num(l_acc, f"traffic_average_vehicles_hour:{hour}")
        for hour in hours
    ]
    l_tel_hourly = [
        _num(l_acc, f"telco_average_active_users_hour:{hour}")
        for hour in hours
    ]
    r_tel_hourly = [
        _num(r_acc, f"telco_average_active_users_hour:{hour}")
        for hour in hours
    ]

    has_any_pos = any(val is not None for val in pos_hourly)
    datasets: list[ChartDataset] = []
    if has_any_pos:
        datasets.append(
            ChartDataset(
                label="ใบเสร็จ POS รายชั่วโมง (ปี 2025)",
                data=[
                    round(val, 1) if val is not None else 0.0
                    for val in pos_hourly
                ],
                chart_type="bar",
                color="#93c5fd",
                y_axis_id="y",
            )
        )
    if any(val is not None for val in l_trf_hourly):
        datasets.append(
            ChartDataset(
                label=f"ปริมาณรถเฉลี่ยรอบ {left_id} (คัน/ชม.)",
                data=[
                    round(val, 1) if val is not None else None
                    for val in l_trf_hourly
                ],
                chart_type="line",
                color="#ea580c",
                y_axis_id="y",
            )
        )

    has_y1 = False
    if any(val is not None for val in l_tel_hourly):
        has_y1 = True
        datasets.append(
            ChartDataset(
                label=f"ผู้ใช้มือถือ Telco รอบ {left_id} (คน/ชม.)",
                data=[
                    round(val, 1) if val is not None else None
                    for val in l_tel_hourly
                ],
                chart_type="line",
                color=LEFT_COLOR,
                y_axis_id="y1",
            )
        )
    if any(val is not None for val in r_tel_hourly) and r_tel_hourly != l_tel_hourly:
        has_y1 = True
        datasets.append(
            ChartDataset(
                label=f"ผู้ใช้มือถือ Telco รอบ {right_id} (คน/ชม.)",
                data=[
                    round(val, 1) if val is not None else None
                    for val in r_tel_hourly
                ],
                chart_type="line",
                color=right_color,
                y_axis_id="y1",
                dashed=True,
            )
        )

    if not datasets:
        return None

    return DimensionChart(
        chart_id="chart-access_mobility",
        title="ความสอดคล้องรายชั่วโมง 24 ชม. ระหว่างจังหวะซื้อ POS ปริมาณจราจร และความหนาแน่นมือถือ",
        subtitle="บูรณาการแกนเวลา (เวลาไทย) ข้าม 3 บริการ เพื่อตรวจความสอดคล้องของทราฟฟิกหน้าทำเลกับชั่วโมงขายดี",
        kind="combo",
        labels=labels,
        datasets=datasets,
        y_label="ใบเสร็จ POS / ปริมาณรถเฉลี่ย",
        y1_label="ผู้ใช้งานมือถือเฉลี่ย (คน/reading)" if has_y1 else None,
    )


def _build_access_dimension(
    left: CandidateBaseline,
    right: CandidateBaseline,
    left_ev: CandidateBusinessEvidence,
    right_ev: CandidateBusinessEvidence,
    right_color: str,
) -> ComparisonDimension:
    left_id = left.listing.listing_id
    right_id = right.listing.listing_id
    l_map = _metric_map(left_ev.access)
    r_map = _metric_map(right_ev.access)

    l_trf_cnt = _num(l_map, "traffic_sensors_within_2km")
    r_trf_cnt = _num(r_map, "traffic_sensors_within_2km")
    l_trf_dist = _min_prefixed(l_map, "traffic_sensor_distance_km:")
    r_trf_dist = _min_prefixed(r_map, "traffic_sensor_distance_km:")
    l_trf_peak = _peak_prefixed(l_map, "traffic_average_vehicles_hour:")
    r_trf_peak = _peak_prefixed(r_map, "traffic_average_vehicles_hour:")

    l_tel_cnt = _num(l_map, "telco_towers_within_2km")
    r_tel_cnt = _num(r_map, "telco_towers_within_2km")
    l_tel_dist = _min_prefixed(l_map, "telco_tower_distance_km:")
    r_tel_dist = _min_prefixed(r_map, "telco_tower_distance_km:")
    l_tel_peak = _peak_prefixed(l_map, "telco_average_active_users_hour:")
    r_tel_peak = _peak_prefixed(r_map, "telco_average_active_users_hour:")

    trf_cnt_adv = _compare_higher(l_trf_cnt, r_trf_cnt)
    trf_dist_adv = _compare_distance_with_coverage(
        l_trf_dist, l_trf_cnt, r_trf_dist, r_trf_cnt, tol=0.02
    )
    tel_dist_adv = _compare_distance_with_coverage(
        l_tel_dist, l_tel_cnt, r_tel_dist, r_tel_cnt, tol=0.02
    )

    scored = (trf_cnt_adv, trf_dist_adv, tel_dist_adv)
    left_wins = sum(adv == "left" for adv in scored)
    right_wins = sum(adv == "right" for adv in scored)
    if left_wins > right_wins:
        dim_adv: Literal["left", "right", "tie"] = "left"
    elif right_wins > left_wins:
        dim_adv = "right"
    else:
        dim_adv = "tie"

    if (
        l_trf_dist is not None
        and r_trf_dist is not None
        and l_trf_dist < r_trf_dist
        and dim_adv == "left"
    ):
        summary = (
            f"{left_id} ตั้งอยู่ใกล้จุดตรวจจราจรหลัก ({l_trf_dist:.2f} vs {r_trf_dist:.2f} กม.) "
            f"และเสาสัญญาณมือถือมากกว่า สะท้อนการเกาะแนวถนนพาณิชย์ที่มีคนสัญจรหนาแน่น"
        )
    else:
        summary = "เปรียบเทียบระยะห่างถึงจุดตรวจวัดจราจรและเสาโทรศัพท์เคลื่อนที่ในรัศมี 2 กม."

    def _fmt_peak(peak: tuple[str, float] | None, unit: str) -> str:
        if peak is None:
            return MISSING_TEXT
        return f"{peak[1]:,.1f} {unit} (ช่วง {peak[0]}:00 น.)"

    def _fmt_trf_dist(dist: float | None, cnt: float | None) -> str:
        if dist is not None:
            return f"{dist:.2f} กม."
        if cnt == 0:
            return "ไม่มีในรัศมี 2 กม. (0 จุด)"
        return MISSING_TEXT

    def _fmt_tel_dist(dist: float | None, cnt: float | None) -> str:
        if dist is not None:
            return f"{dist:.2f} กม. ({int(cnt or 0)} เสา)"
        if cnt == 0:
            return "ไม่มีในรัศมี 2 กม. (0 เสา)"
        return MISSING_TEXT

    rows = [
        ComparisonMetricRow(
            label="จุดตรวจจราจรในรัศมี 2 กม.",
            left_value=_fmt_int(l_trf_cnt, "จุด"),
            right_value=_fmt_int(r_trf_cnt, "จุด"),
            advantage=trf_cnt_adv,
        ),
        ComparisonMetricRow(
            label="ระยะถึงจุดตรวจจราจรที่ใกล้ที่สุด",
            left_value=_fmt_trf_dist(l_trf_dist, l_trf_cnt),
            right_value=_fmt_trf_dist(r_trf_dist, r_trf_cnt),
            advantage=trf_dist_adv,
        ),
        ComparisonMetricRow(
            label="ปริมาณรถเฉลี่ยสูงสุดรายชั่วโมง",
            left_value=_fmt_peak(l_trf_peak, "คัน/reading"),
            right_value=_fmt_peak(r_trf_peak, "คัน/reading"),
            advantage=_compare_higher(
                l_trf_peak[1] if l_trf_peak else None,
                r_trf_peak[1] if r_trf_peak else None,
            ),
        ),
        ComparisonMetricRow(
            label="ระยะถึงเสาโทรศัพท์ที่ใกล้ที่สุด (ใน 2 กม.)",
            left_value=_fmt_tel_dist(l_tel_dist, l_tel_cnt),
            right_value=_fmt_tel_dist(r_tel_dist, r_tel_cnt),
            advantage=tel_dist_adv,
        ),
        ComparisonMetricRow(
            label="ผู้ใช้งานมือถือเฉลี่ยสูงสุดรายชั่วโมง",
            left_value=_fmt_peak(l_tel_peak, "ผู้ใช้/reading"),
            right_value=_fmt_peak(r_tel_peak, "ผู้ใช้/reading"),
            advantage=_compare_higher(
                l_tel_peak[1] if l_tel_peak else None,
                r_tel_peak[1] if r_tel_peak else None,
            ),
        ),
    ]
    return ComparisonDimension(
        key="access_mobility",
        title="การเข้าถึง การจราจร และความหนาแน่นผู้ใช้งาน",
        source_services=["traffic", "telco"],
        advantage=dim_adv,
        verdict_label=_verdict(dim_adv, left_id, right_id),
        summary=summary,
        rows=rows,
        chart=_build_access_chart(
            left_id, right_id, left_ev, right_ev, right_color
        ),
    )


def _build_competition_dimension(
    left: CandidateBaseline,
    right: CandidateBaseline,
    left_ev: CandidateBusinessEvidence,
    right_ev: CandidateBusinessEvidence,
    right_color: str,
) -> ComparisonDimension:
    left_id = left.listing.listing_id
    right_id = right.listing.listing_id
    l_map = _metric_map(left_ev.competition)
    r_map = _metric_map(right_ev.competition)

    l_total = _num(l_map, "registry_active_total_within_2km")
    r_total = _num(r_map, "registry_active_total_within_2km")
    l_direct = _num(l_map, "registry_active_direct_competitor_within_2km")
    r_direct = _num(r_map, "registry_active_direct_competitor_within_2km")
    l_sub = _num(l_map, "registry_active_substitute_within_2km")
    r_sub = _num(r_map, "registry_active_substitute_within_2km")
    l_comp = _num(l_map, "registry_active_complement_within_2km")
    r_comp = _num(r_map, "registry_active_complement_within_2km")

    direct_adv = _compare_lower(l_direct, r_direct)
    comp_adv = _compare_higher(l_comp, r_comp)

    if direct_adv in ("left", "right"):
        dim_adv: Literal["left", "right", "tie"] = direct_adv
    elif comp_adv in ("left", "right"):
        dim_adv = comp_adv
    else:
        dim_adv = "tie"

    if direct_adv == "tie" and comp_adv == "left":
        summary = (
            f"จำนวนคู่แข่งทางตรงในรัศมี 2 กม. เท่ากัน ({int(l_direct or 0)} แห่ง) "
            f"แต่ {left_id} มีธุรกิจเกื้อหนุน (ร้านอาหาร/คาเฟ่ที่ยังเปิดอยู่) มากกว่า "
            f"({int(l_comp or 0)} vs {int(r_comp or 0)} แห่ง) ช่วยดึงทราฟฟิกกลุ่มกินดื่มในย่านการค้า"
        )
    else:
        summary = "เปรียบเทียบคู่แข่งทางตรง สินค้าทดแทน และร้านค้าเกื้อหนุนจากทะเบียนพาณิชย์ในรัศมี 2 กม."

    rows = [
        ComparisonMetricRow(
            label="คู่แข่งทางตรงที่ยังเปิดอยู่ (direct competitor)",
            left_value=_fmt_int(l_direct, "กิจการ"),
            right_value=_fmt_int(r_direct, "กิจการ"),
            advantage=direct_adv,
        ),
        ComparisonMetricRow(
            label="ธุรกิจสินค้าทดแทน (substitute)",
            left_value=_fmt_int(l_sub, "กิจการ"),
            right_value=_fmt_int(r_sub, "กิจการ"),
            advantage=_compare_lower(l_sub, r_sub),
        ),
        ComparisonMetricRow(
            label="ธุรกิจเกื้อหนุน ร้านอาหาร/คาเฟ่ (complement)",
            left_value=_fmt_int(l_comp, "กิจการ"),
            right_value=_fmt_int(r_comp, "กิจการ"),
            advantage=comp_adv,
        ),
        ComparisonMetricRow(
            label="กิจการในทะเบียนที่ยังเปิดรวมทั้งหมด (ใน 2 กม.)",
            left_value=_fmt_int(l_total, "กิจการ"),
            right_value=_fmt_int(r_total, "กิจการ"),
            advantage="context",
        ),
    ]
    l_other = _num(l_map, "registry_active_other_within_2km")
    r_other = _num(r_map, "registry_active_other_within_2km")
    comp_chart = None
    if any(
        val is not None
        for val in (l_total, r_total, l_direct, r_direct, l_comp, r_comp)
    ):
        comp_chart = DimensionChart(
            chart_id="chart-competition_ecosystem",
            title="องค์ประกอบกิจการในทะเบียนพาณิชย์ภายในรัศมี 2 กม. แยกตามบทบาทธุรกิจ",
            subtitle="เปรียบเทียบจำนวนคู่แข่งทางตรง สินค้าทดแทน ร้านอาหาร/คาเฟ่เกื้อหนุน และความคึกคักรวมของย่าน",
            kind="bar",
            labels=[
                "คู่แข่งทางตรง",
                "สินค้าทดแทน",
                "ร้านเกื้อหนุน (อาหาร/คาเฟ่)",
                "ธุรกิจเปิดทำการอื่น",
                "รวมกิจการที่ยังเปิด",
            ],
            datasets=[
                ChartDataset(
                    label=left_id,
                    data=[l_direct, l_sub, l_comp, l_other, l_total],
                    color=LEFT_COLOR,
                ),
                ChartDataset(
                    label=right_id,
                    data=[r_direct, r_sub, r_comp, r_other, r_total],
                    color=right_color,
                ),
            ],
            y_label="จำนวนกิจการที่ยังเปิดดำเนินการ (แห่ง)",
        )

    return ComparisonDimension(
        key="competition_ecosystem",
        title="การแข่งขันและระบบนิเวศร้านค้ารอบข้าง",
        source_services=["registry", "pos"],
        advantage=dim_adv,
        verdict_label=_verdict(dim_adv, left_id, right_id),
        summary=summary,
        rows=rows,
        chart=comp_chart,
    )


def _build_weather_chart(
    station_id: str | None,
    weather_daily: list[WeatherDailyRecord],
) -> DimensionChart | None:
    if not station_id or not weather_daily:
        return None
    station_rows = [
        row for row in weather_daily if row.station_id == station_id
    ]
    if not station_rows:
        return None

    pm_by_month: dict[int, list[float]] = defaultdict(list)
    tmax_by_month: dict[int, list[float]] = defaultdict(list)
    for row in station_rows:
        month = row.obs_date.month
        if row.pm25_ugm3 is not None:
            pm_by_month[month].append(float(row.pm25_ugm3))
        if row.temp_max_c is not None:
            tmax_by_month[month].append(float(row.temp_max_c))

    pm_series = [
        round(sum(pm_by_month[m]) / len(pm_by_month[m]), 1)
        if pm_by_month[m]
        else None
        for m in range(1, 13)
    ]
    tmax_series = [
        round(sum(tmax_by_month[m]) / len(tmax_by_month[m]), 1)
        if tmax_by_month[m]
        else None
        for m in range(1, 13)
    ]
    if not any(v is not None for v in pm_series + tmax_series):
        return None

    datasets: list[ChartDataset] = []
    if any(v is not None for v in pm_series):
        datasets.append(
            ChartDataset(
                label=f"ค่าฝุ่น PM2.5 เฉลี่ย ({station_id})",
                data=pm_series,
                chart_type="bar",
                color="#fbbf24",
                y_axis_id="y",
            )
        )
    has_y1 = False
    if any(v is not None for v in tmax_series):
        has_y1 = True
        datasets.append(
            ChartDataset(
                label=f"อุณหภูมิสูงสุดเฉลี่ย °C ({station_id})",
                data=tmax_series,
                chart_type="line",
                color="#dc2626",
                y_axis_id="y1",
            )
        )

    return DimensionChart(
        chart_id="chart-weather_operations",
        title=f"แนวโน้มฝุ่น PM2.5 และอุณหภูมิสูงสุดรายเดือน (สถานีใกล้ทำเล {station_id})",
        subtitle="แสดงช่วงเดือนอากาศร้อนจัดและฝุ่นสูงที่ต้องพึ่งพาระบบปรับอากาศและห้องเก็บสินค้าปิดมิดชิด",
        kind="combo",
        labels=list(THAI_MONTHS),
        datasets=datasets,
        y_label="PM2.5 เฉลี่ย (µg/m³)",
        y1_label="อุณหภูมิสูงสุดเฉลี่ย (°C)" if has_y1 else None,
    )


def _build_weather_dimension(
    left: CandidateBaseline,
    right: CandidateBaseline,
    left_ev: CandidateBusinessEvidence,
    right_ev: CandidateBusinessEvidence,
    weather_daily: list[WeatherDailyRecord],
) -> ComparisonDimension:
    left_id = left.listing.listing_id
    right_id = right.listing.listing_id
    l_map = _metric_map(left_ev.operating_context)
    r_map = _metric_map(right_ev.operating_context)

    l_st = _str_val(l_map, "weather_nearest_station_id")
    r_st = _str_val(r_map, "weather_nearest_station_id")
    l_dist = _num(l_map, "weather_nearest_station_distance_km")
    r_dist = _num(r_map, "weather_nearest_station_distance_km")
    l_tmax = _num(l_map, "weather_average_temp_max_c")
    r_tmax = _num(r_map, "weather_average_temp_max_c")
    l_rain = _num(l_map, "weather_average_rainfall_mm")
    r_rain = _num(r_map, "weather_average_rainfall_mm")
    l_pm25 = _num(l_map, "weather_average_pm25_ugm3")
    r_pm25 = _num(r_map, "weather_average_pm25_ugm3")

    tmax_adv = _compare_lower(l_tmax, r_tmax, tol=0.1)
    pm_adv = _compare_lower(l_pm25, r_pm25, tol=0.1)
    if pm_adv in ("left", "right"):
        dim_adv: Literal["left", "right", "tie"] = pm_adv
    elif tmax_adv in ("left", "right"):
        dim_adv = tmax_adv
    else:
        dim_adv = "tie"

    if l_st and l_st == r_st and l_tmax is not None and l_pm25 is not None:
        summary = (
            f"ทั้งสองทำเลอ้างอิงสถานี {l_st} เดียวกัน (อุณหภูมิสูงสุดเฉลี่ย {l_tmax:.1f}°C, "
            f"PM2.5 เฉลี่ย {l_pm25:.1f} µg/m³) จึงต้องออกแบบเป็นร้านระบบปิดติดเครื่องปรับอากาศเพื่อรักษาคุณภาพอาหารพรีเมียมเหมือนกัน"
        )
    elif l_st and l_st == r_st:
        summary = f"ทั้งสองทำเลอ้างอิงสถานีตรวจวัดอากาศ {l_st} เดียวกัน"
    else:
        summary = "เปรียบเทียบข้อมูลอุณหภูมิ ฝน และฝุ่น PM2.5 จากสถานีตรวจวัดที่ใกล้ที่สุด"

    rows = [
        ComparisonMetricRow(
            label="สถานีอากาศใกล้สุดและระยะห่าง",
            left_value=(
                f"{l_st} ({l_dist:.2f} กม.)"
                if l_st and l_dist is not None
                else MISSING_TEXT
            ),
            right_value=(
                f"{r_st} ({r_dist:.2f} กม.)"
                if r_st and r_dist is not None
                else MISSING_TEXT
            ),
            advantage="context",
        ),
        ComparisonMetricRow(
            label="อุณหภูมิสูงสุดเฉลี่ย",
            left_value=_fmt_float(l_tmax, 1, "°C"),
            right_value=_fmt_float(r_tmax, 1, "°C"),
            advantage=tmax_adv,
        ),
        ComparisonMetricRow(
            label="ปริมาณฝนเฉลี่ยรายวัน",
            left_value=_fmt_float(l_rain, 2, "มม."),
            right_value=_fmt_float(r_rain, 2, "มม."),
            advantage="context",
        ),
        ComparisonMetricRow(
            label="ค่าฝุ่น PM2.5 เฉลี่ย",
            left_value=_fmt_float(l_pm25, 1, "µg/m³"),
            right_value=_fmt_float(r_pm25, 1, "µg/m³"),
            advantage=pm_adv,
        ),
    ]
    return ComparisonDimension(
        key="weather_operations",
        title="สภาพอากาศและการดูแลคุณภาพสินค้า",
        source_services=["weather"],
        advantage=dim_adv,
        verdict_label=_verdict(dim_adv, left_id, right_id),
        summary=summary,
        rows=rows,
        chart=_build_weather_chart(l_st or r_st, weather_daily),
    )


def _build_risk_dimension(
    left: CandidateBaseline,
    right: CandidateBaseline,
    left_ev: CandidateBusinessEvidence,
    right_ev: CandidateBusinessEvidence,
    right_color: str,
) -> ComparisonDimension:
    left_id = left.listing.listing_id
    right_id = right.listing.listing_id
    l_map = _metric_map(left_ev.risk)
    r_map = _metric_map(right_ev.risk)

    l_fire_dist = _num(l_map, "fire_nearest_station_distance_km")
    r_fire_dist = _num(r_map, "fire_nearest_station_distance_km")
    l_fire_cnt = _num(l_map, "fire_unique_events_within_2km")
    r_fire_cnt = _num(r_map, "fire_unique_events_within_2km")
    l_hosp_dist = _num(l_map, "hospital_nearest_distance_km")
    r_hosp_dist = _num(r_map, "hospital_nearest_distance_km")

    fire_dist_adv = _compare_lower(l_fire_dist, r_fire_dist, tol=0.05)
    fire_cnt_adv = _compare_lower(l_fire_cnt, r_fire_cnt)
    hosp_dist_adv = _compare_lower(l_hosp_dist, r_hosp_dist, tol=0.05)

    left_wins = sum(
        adv == "left" for adv in (fire_dist_adv, fire_cnt_adv, hosp_dist_adv)
    )
    right_wins = sum(
        adv == "right" for adv in (fire_dist_adv, fire_cnt_adv, hosp_dist_adv)
    )
    if left_wins > right_wins:
        dim_adv: Literal["left", "right", "tie"] = "left"
    elif right_wins > left_wins:
        dim_adv = "right"
    else:
        dim_adv = "tie"

    summary = (
        f"ระยะห่างสถานีดับเพลิงใกล้เคียงกันมาก แต่ {right_id} มีประวัติเหตุเพลิงไหม้ในรัศมี 2 กม. น้อยกว่าเล็กน้อย "
        f"({int(r_fire_cnt or 0)} vs {int(l_fire_cnt or 0)} เหตุ) จึงควรติดตั้งระบบป้องกันอัคคีภัยและประกันภัยร้านค้าเป็นมาตรฐาน"
        if l_fire_cnt is not None
        and r_fire_cnt is not None
        and r_fire_cnt < l_fire_cnt
        else "เปรียบเทียบระยะเข้าถึงสถานีดับเพลิง ประวัติอัคคีภัยในรัศมี 2 กม. และระยะถึงสถานพยาบาล"
    )

    rows = [
        ComparisonMetricRow(
            label="ระยะถึงสถานีดับเพลิงที่ใกล้ที่สุด",
            left_value=_fmt_float(l_fire_dist, 2, "กม."),
            right_value=_fmt_float(r_fire_dist, 2, "กม."),
            advantage=fire_dist_adv,
        ),
        ComparisonMetricRow(
            label="เหตุเพลิงไหม้ไม่ซ้ำในรัศมี 2 กม.",
            left_value=_fmt_int(l_fire_cnt, "เหตุการณ์"),
            right_value=_fmt_int(r_fire_cnt, "เหตุการณ์"),
            advantage=fire_cnt_adv,
        ),
        ComparisonMetricRow(
            label="ระยะถึงสถานพยาบาลที่ใกล้ที่สุด",
            left_value=_fmt_float(l_hosp_dist, 2, "กม."),
            right_value=_fmt_float(r_hosp_dist, 2, "กม."),
            advantage=hosp_dist_adv,
        ),
    ]
    risk_chart = None
    if any(
        val is not None
        for val in (
            l_fire_dist,
            r_fire_dist,
            l_fire_cnt,
            r_fire_cnt,
            l_hosp_dist,
            r_hosp_dist,
        )
    ):
        risk_chart = DimensionChart(
            chart_id="chart-risk_safety",
            title="เปรียบเทียบระยะเข้าถึงบริการฉุกเฉินและประวัติอัคคีภัยในรัศมี 2 กม.",
            subtitle="เทียบระยะทางถึงสถานีดับเพลิง จำนวนเหตุเพลิงไหม้ไม่ซ้ำในอดีต และระยะถึงสถานพยาบาลใกล้สุด",
            kind="bar",
            labels=[
                "ระยะถึงสถานีดับเพลิง (กม.)",
                "เหตุเพลิงไหม้ใน 2 กม. (ครั้ง)",
                "ระยะถึงสถานพยาบาล (กม.)",
            ],
            datasets=[
                ChartDataset(
                    label=left_id,
                    data=[
                        round(l_fire_dist, 2) if l_fire_dist is not None else None,
                        l_fire_cnt,
                        round(l_hosp_dist, 2) if l_hosp_dist is not None else None,
                    ],
                    color=LEFT_COLOR,
                ),
                ChartDataset(
                    label=right_id,
                    data=[
                        round(r_fire_dist, 2) if r_fire_dist is not None else None,
                        r_fire_cnt,
                        round(r_hosp_dist, 2) if r_hosp_dist is not None else None,
                    ],
                    color=right_color,
                ),
            ],
            y_label="ระยะทาง (กม.) / จำนวนเหตุการณ์ (ครั้ง)",
        )

    return ComparisonDimension(
        key="risk_safety",
        title="ความเสี่ยงและความปลอดภัยด้านบริการฉุกเฉิน",
        source_services=["fire", "hospital"],
        advantage=dim_adv,
        verdict_label=_verdict(dim_adv, left_id, right_id),
        summary=summary,
        rows=rows,
        chart=risk_chart,
    )


def _build_spatial_ground_truth_dimension(
    left: CandidateBaseline,
    right: CandidateBaseline,
    left_ev: CandidateBusinessEvidence,
    right_ev: CandidateBusinessEvidence,
    right_color: str,
) -> ComparisonDimension:
    left_id = left.listing.listing_id
    right_id = right.listing.listing_id
    l_acc = _metric_map(left_ev.access)
    r_acc = _metric_map(right_ev.access)
    l_trf = _min_prefixed(l_acc, "traffic_sensor_distance_km:")
    r_trf = _min_prefixed(r_acc, "traffic_sensor_distance_km:")
    l_tel = _min_prefixed(l_acc, "telco_tower_distance_km:")
    r_tel = _min_prefixed(r_acc, "telco_tower_distance_km:")
    l_shop = min(
        (
            b.distance_km
            for b in left_ev.business_classifications
            if b.is_active
        ),
        default=None,
    )
    r_shop = min(
        (
            b.distance_km
            for b in right_ev.business_classifications
            if b.is_active
        ),
        default=None,
    )
    l_anchor = min(
        (
            b.distance_km
            for b in left_ev.business_classifications
            if b.is_active and b.category in ("direct_competitor", "complement")
        ),
        default=None,
    )
    r_anchor = min(
        (
            b.distance_km
            for b in right_ev.business_classifications
            if b.is_active and b.category in ("direct_competitor", "complement")
        ),
        default=None,
    )

    spatial_pairs = [
        ("จุดตรวจจราจรถนนหลักใกล้สุด", l_trf, r_trf),
        ("เสาโทรศัพท์เคลื่อนที่ใกล้สุด", l_tel, r_tel),
        ("ร้านค้าพาณิชย์เปิดทำการใกล้สุด", l_shop, r_shop),
        ("ห้าง/ร้านอาหาร-คาเฟ่เปิดทำการใกล้สุด", l_anchor, r_anchor),
    ]
    active_pairs = [
        item for item in spatial_pairs if item[1] is not None or item[2] is not None
    ]
    if not active_pairs:
        active_pairs = [
            (
                "ระยะจากย่านเมืองเปิด ต.แสนสุข",
                haversine_km(
                    left.listing.latitude,
                    left.listing.longitude,
                    OPEN_SAENSUK_LAT,
                    OPEN_SAENSUK_LON,
                ),
                haversine_km(
                    right.listing.latitude,
                    right.listing.longitude,
                    OPEN_SAENSUK_LAT,
                    OPEN_SAENSUK_LON,
                ),
            )
        ]

    spatial_chart = DimensionChart(
        chart_id="chart-spatial_ground_truth",
        title="ระยะห่างจากพิกัดทำเลถึงโครงข่ายเมืองเปิดและถนนพาณิชย์ (กม. — ยิ่งสั้นยิ่งเข้าถึงง่าย)",
        subtitle="หลักฐานเชิงระยะทางที่สอดคล้องกับภาพถ่ายดาวเทียม: RE868352 อยู่ลึกในเขตทหารจึงห่างถนนหลักและร้านค้าเปิดมากกว่า",
        kind="horizontal_bar",
        labels=[item[0] for item in active_pairs],
        datasets=[
            ChartDataset(
                label=f"{left_id} (ย่านพาณิชย์เปิด)",
                data=[
                    round(item[1], 2) if item[1] is not None else None
                    for item in active_pairs
                ],
                color=LEFT_COLOR,
            ),
            ChartDataset(
                label=f"{right_id} (พิกัดในเขตทหาร)",
                data=[
                    round(item[2], 2) if item[2] is not None else None
                    for item in active_pairs
                ],
                color=right_color,
            ),
        ],
        y_label="ระยะทางเส้นตรง (กิโลเมตร)",
    )
    return ComparisonDimension(
        key="spatial_ground_truth",
        title="บริบทพื้นที่จริงและการเข้าถึงเชิงกายภาพ (Spatial Ground-Truth)",
        source_services=["realestate"],
        advantage="left",
        verdict_label=f"{left_id} ได้เปรียบขาดลอย (Deal-breaker)",
        summary=(
            f"จากการตรวจสอบพิกัดบนแผนที่ดาวเทียม พิกัดของ {right_id} "
            f"({right.listing.latitude:.6f}, {right.listing.longitude:.6f}) "
            f"อยู่ลึกเข้าไปภายในเขตทหารของค่ายสรรพสิทธิประสงค์ (มทบ.22) ติดสนามกอล์ฟค่ายฯ "
            f"สหกรณ์ออมทรัพย์ค่ายฯ และศูนย์การฝึก นศท. ขณะที่วงรัศมี Haversine 2 กม. วัดระยะเส้นตรงข้ามรั้วค่าย "
            f"โดยไม่รับรู้ด่านควบคุมการเข้า-ออก ทำให้ไม่เหมาะอย่างยิ่งต่อการเปิดร้านค้าปลีกพรีเมียมสำหรับลูกค้าทั่วไป"
        ),
        rows=[
            ComparisonMetricRow(
                label="ลักษณะพื้นที่ตามพิกัดจริง",
                left_value="ย่านพาณิชย์และชุมชนเมืองเปิด (ต.แสนสุข อ.วารินชำราบ)",
                right_value="ภายในเขตทหาร ค่ายสรรพสิทธิประสงค์ (มทบ.22) ติดสนามกอล์ฟ/พื้นที่ฝึก",
                advantage="left",
            ),
            ComparisonMetricRow(
                label="ข้อจำกัดการเข้าถึงของลูกค้าทั่วไป",
                left_value="ถนนเปิดเสรี ลูกค้าขาจรและรถขนส่งแวะจอดเข้า-ออกได้ตลอด",
                right_value="พื้นที่ราชการทหารควบคุมการเข้า-ออก ไม่มีทราฟฟิกลูกค้าขาจรภายนอก",
                advantage="left",
            ),
            ComparisonMetricRow(
                label="ผลกระทบต่อค่า Baseline 2 กม.",
                left_value="รัศมี 2 กม. เชื่อมต่อโครงข่ายถนนเมืองโดยไม่มีรั้วค่ายกั้น",
                right_value="Haversine 2 กม. ลากข้ามรั้วค่ายไปนับหน่วยงานภายนอก (Spatial Barrier Blindness)",
                advantage="left",
            ),
        ],
        chart=spatial_chart,
    )


def build_head_to_head_comparison(
    snapshot: IntegrationSnapshot,
    report: IntegrationReport,
) -> HeadToHeadComparison | None:
    if len(report.baseline) < 2:
        return None

    baseline_by_id = {
        item.listing.listing_id: item for item in report.baseline
    }
    evidence_by_id = {
        item.listing_id: item for item in report.business_evidence
    }
    companies_by_id = {
        str(company.company_id): company for company in snapshot.companies
    }

    rec_candidate = baseline_by_id.get(VERIFIED_RECOMMENDED_ID)
    chal_candidate = baseline_by_id.get(VERIFIED_CHALLENGER_ID)
    is_verified_pair = False
    if rec_candidate is not None and chal_candidate is not None:
        rec_distance_km = haversine_km(
            rec_candidate.listing.latitude,
            rec_candidate.listing.longitude,
            OPEN_SAENSUK_LAT,
            OPEN_SAENSUK_LON,
        )
        camp_distance_km = haversine_km(
            chal_candidate.listing.latitude,
            chal_candidate.listing.longitude,
            CAMP_SUNPASIT_LAT,
            CAMP_SUNPASIT_LON,
        )
        if (
            rec_distance_km <= VERIFIED_COORD_TOLERANCE_KM
            and camp_distance_km <= VERIFIED_COORD_TOLERANCE_KM
        ):
            is_verified_pair = True

    if is_verified_pair and rec_candidate and chal_candidate:
        left = rec_candidate
        right = chal_candidate
    else:
        left = report.baseline[0]
        right = report.baseline[1]

    left_ev = evidence_by_id.get(
        left.listing.listing_id,
        CandidateBusinessEvidence(listing_id=left.listing.listing_id),
    )
    right_ev = evidence_by_id.get(
        right.listing.listing_id,
        CandidateBusinessEvidence(listing_id=right.listing.listing_id),
    )

    right_color = (
        RIGHT_VERIFIED_COLOR if is_verified_pair else RIGHT_NEUTRAL_COLOR
    )
    dimensions: list[ComparisonDimension] = []
    if is_verified_pair:
        dimensions.append(
            _build_spatial_ground_truth_dimension(
                left, right, left_ev, right_ev, right_color
            )
        )

    dimensions.extend(
        [
            _build_demand_dimension(
                left, right, left_ev, companies_by_id, right_color
            ),
            _build_premises_dimension(left, right, right_color),
            _build_access_dimension(
                left, right, left_ev, right_ev, right_color
            ),
            _build_competition_dimension(
                left, right, left_ev, right_ev, right_color
            ),
            _build_weather_dimension(
                left, right, left_ev, right_ev, snapshot.weather_daily
            ),
            _build_risk_dimension(
                left, right, left_ev, right_ev, right_color
            ),
        ]
    )

    ground_truth_alert = None
    key_reasons: list[str] = []
    tradeoffs: list[str] = []

    if is_verified_pair:
        ground_truth_alert = (
            f"ข้อค้นพบชี้ขาดจากการตรวจสอบพื้นที่จริง (Ground-Truth Verification): "
            f"แม้ {right.listing.listing_id} จะได้อันดับ 1 ตามสูตร Baseline "
            f"({right.total_target_people:,.2f} คน) แต่พิกัด ({right.listing.latitude:.6f}, "
            f"{right.listing.longitude:.6f}) ตกอยู่ลึกภายในเขตทหารค่ายสรรพสิทธิประสงค์ (มทบ.22) "
            f"ติดสนามกอล์ฟค่ายฯ สหกรณ์ออมทรัพย์ค่ายฯ และศูนย์การฝึก นศท. ซึ่งเป็นพื้นที่ควบคุมการเข้า-ออก "
            f"วงรัศมีเส้นตรง 2 กม. กวาดนับพนักงานนอกรั้วค่ายโดยไม่คำนึงถึงกำแพงและด่านตรวจ "
            f"จึงไม่เหมาะสำหรับร้านค้าปลีกสินค้านำเข้าและอาหารพรีเมียม"
        )

        open_reason = (
            f"ทำเลพาณิชย์เปิดที่เข้าถึงได้จริง: {left.listing.listing_id} "
            f"ตั้งอยู่ในโซนเมืองเปิดนอกเขตค่ายทหาร ลูกค้าภายนอกและรถขนส่งเข้า-ออกได้อิสระ"
        )
        if left.target_worker_sample_count > right.target_worker_sample_count:
            open_reason += (
                f" และมีจำนวนตัวอย่างพนักงานรายได้ ≥ 35,000 บ. มากกว่า "
                f"({left.target_worker_sample_count} vs {right.target_worker_sample_count} คน)"
            )
        key_reasons.append(open_reason)

        rent_saving = right.listing.rent_baht - left.listing.rent_baht
        if left.listing.parking_slots > right.listing.parking_slots:
            premises_reason = (
                f"มีที่จอดรถรองรับลูกค้า: มีที่จอดรถ {left.listing.parking_slots} คัน "
                f"(เทียบกับ {right.listing.parking_slots} คันของ {right.listing.listing_id})"
            )
            if left.listing.floors and left.listing.floors > 1:
                premises_reason += (
                    f" และเป็นอาคาร {left.listing.floors} ชั้น แยกหน้าร้านกับพื้นที่เก็บสต็อกได้"
                )
            if rent_saving > 0:
                premises_reason += (
                    f" พร้อมประหยัดค่าเช่า {rent_saving:,.0f} บ./เดือน ({rent_saving * 12:,.0f} บ./ปี)"
                )
            key_reasons.append(premises_reason)
        elif rent_saving > 0:
            key_reasons.append(
                f"ต้นทุนค่าเช่าต่ำกว่า: ประหยัดค่าเช่าได้ {rent_saving:,.0f} บ./เดือน ({rent_saving * 12:,.0f} บ./ปี)"
            )

        l_trf_dist = _min_prefixed(
            _metric_map(left_ev.access), "traffic_sensor_distance_km:"
        )
        r_trf_dist = _min_prefixed(
            _metric_map(right_ev.access), "traffic_sensor_distance_km:"
        )
        pos_peak = _peak_prefixed(
            _metric_map(left_ev.demand), "pos_transactions_hour_", "_2025"
        )
        if (
            l_trf_dist is not None
            and r_trf_dist is not None
            and l_trf_dist < r_trf_dist
        ):
            access_reason = (
                f"เกาะแนวสัญจรหลักดีกว่า: อยู่ใกล้จุดตรวจจราจร {l_trf_dist:.2f} กม. "
                f"(เทียบกับ {r_trf_dist:.2f} กม.)"
            )
            if pos_peak:
                access_reason += (
                    f" สอดคล้องกับช่วงเวลาใบเสร็จ POS สูงสุด ({pos_peak[0]}:00 น.)"
                )
            key_reasons.append(access_reason)

        if right.total_target_people > left.total_target_people:
            tradeoffs.append(
                f"ตัวเลขประชากรเป้าหมายถ่วงน้ำหนัก (Baseline): {left.listing.listing_id} มีค่าประมาณการรวม "
                f"{left.total_target_people:,.2f} คน น้อยกว่า {right.listing.listing_id} ({right.total_target_people:,.2f} คน)"
            )
        if right.listing.area_sqm > left.listing.area_sqm:
            tradeoffs.append(
                f"พื้นที่ใช้สอยและหน้ากว้าง: {left.listing.listing_id} มีพื้นที่รวม {left.listing.area_sqm:.0f} ตร.ม. "
                f"(กว้าง {left.listing.width_m or '-'} ม.) เล็กกว่า {right.listing.listing_id} "
                f"({right.listing.area_sqm:.0f} ตร.ม. กว้าง {right.listing.width_m or '-'} ม.) จึงต้องออกแบบป้ายหน้าร้านและจัดโซนชั้น 1 ให้เด่น"
            )
        left_avail = _parse_thai_dmy(left.listing.available_from)
        right_avail = _parse_thai_dmy(right.listing.available_from)
        if left_avail and right_avail and left_avail > right_avail:
            tradeoffs.append(
                f"กำหนดพร้อมเข้าพื้นที่: {left.listing.listing_id} พร้อมเช่า {left.listing.available_from} "
                f"(ช้ากว่า {right.listing.listing_id} ที่พร้อม {right.listing.available_from}) "
                f"ควรใช้ช่วงรอดำเนินการออกแบบตกแต่งและสั่งนำเข้าสินค้าล่วงหน้า"
            )
        l_fire_cnt = _num(
            _metric_map(left_ev.risk), "fire_unique_events_within_2km"
        )
        r_fire_cnt = _num(
            _metric_map(right_ev.risk), "fire_unique_events_within_2km"
        )
        if (
            l_fire_cnt is not None
            and r_fire_cnt is not None
            and r_fire_cnt < l_fire_cnt
        ):
            tradeoffs.append(
                f"ประวัติอัคคีภัยในรัศมี 2 กม.: {left.listing.listing_id} มีประวัติเหตุเพลิงไหม้ {int(l_fire_cnt)} เหตุการณ์ "
                f"(มากกว่า {right.listing.listing_id} ที่มี {int(r_fire_cnt)} เหตุการณ์) จึงควรติดตั้งระบบแจ้งเตือนและประกันอัคคีภัยให้รัดกุม"
            )

    return HeadToHeadComparison(
        left=left,
        right=right,
        is_verified_pair=is_verified_pair,
        ground_truth_alert=ground_truth_alert,
        key_reasons=key_reasons,
        tradeoffs=tradeoffs,
        dimensions=dimensions,
    )


MIN_FULL_STORE_AREA_SQM = 60.0
MIN_PARKING_SLOTS = 1
MIN_TIER_B_PEOPLE_PER_1K_RENT = 10.0


def _is_verified_camp_listing(listing: RealEstateListingRecord) -> bool:
    if listing.listing_id != VERIFIED_CHALLENGER_ID:
        return False
    return (
        haversine_km(
            listing.latitude,
            listing.longitude,
            CAMP_SUNPASIT_LAT,
            CAMP_SUNPASIT_LON,
        )
        <= VERIFIED_COORD_TOLERANCE_KM
    )


def build_stage_gate_ranking(
    snapshot: IntegrationSnapshot,
    report: IntegrationReport,
) -> list[StageGateRow]:
    if not report.baseline:
        return []

    evidence_by_id = {
        item.listing_id: item for item in report.business_evidence
    }

    staged: list[tuple[tuple[int, float, float, float, str], StageGateRow]] = []
    tier_order_map: dict[StageGateTier, int] = {
        "tier_a": 1,
        "tier_b": 2,
        "tier_c": 3,
        "disqualified": 4,
    }
    tier_label_map: dict[StageGateTier, str] = {
        "tier_a": "Tier A",
        "tier_b": "Tier B",
        "tier_c": "Tier C",
        "disqualified": "คัดออก",
    }

    for baseline_rank, item in enumerate(report.baseline, start=1):
        listing = item.listing
        ev = evidence_by_id.get(
            listing.listing_id,
            CandidateBusinessEvidence(listing_id=listing.listing_id),
        )
        acc_map = _metric_map(ev.access)
        comp_map = _metric_map(ev.competition)

        traffic_cnt = _num(acc_map, "traffic_sensors_within_2km")
        nearest_traffic_km = _min_prefixed(
            acc_map, "traffic_sensor_distance_km:"
        )
        direct_comp_raw = _num(
            comp_map, "registry_active_direct_competitor_within_2km"
        )
        comp_raw = _num(comp_map, "registry_active_complement_within_2km")
        direct_competitors = (
            int(round(direct_comp_raw)) if direct_comp_raw is not None else None
        )
        complements = int(round(comp_raw)) if comp_raw is not None else None

        passes_open_zone = not _is_verified_camp_listing(listing)
        passes_parking = listing.parking_slots >= MIN_PARKING_SLOTS
        passes_store_size = listing.area_sqm >= MIN_FULL_STORE_AREA_SQM

        rent_per_sqm = listing.rent_baht / listing.area_sqm
        people_per_1k_rent = item.total_target_people / (
            listing.rent_baht / 1000.0
        )
        has_mobility_or_efficiency = (
            (traffic_cnt is not None and traffic_cnt >= 1)
            or people_per_1k_rent >= MIN_TIER_B_PEOPLE_PER_1K_RENT
        )

        if not passes_open_zone:
            tier: StageGateTier = "disqualified"
        elif passes_parking and passes_store_size:
            tier = "tier_a"
        elif (passes_parking or passes_store_size) and has_mobility_or_efficiency:
            tier = "tier_b"
        else:
            tier = "tier_c"

        floors_part = f" ({listing.floors} ชั้น)" if listing.floors else ""
        if not passes_open_zone:
            gate_summary = (
                f"ในเขตทหาร (มทบ.22) · {listing.area_sqm:.0f} ตร.ม.{floors_part} · "
                f"จอด {listing.parking_slots} คัน"
            )
            positioning_note = (
                "ไม่ผ่านด่านพื้นที่จริง: พิกัดอยู่ในพื้นที่ควบคุมค่ายสรรพสิทธิประสงค์ "
                "ลูกค้าทั่วไปเข้าไม่ถึง แม้ค่า Baseline จะสูงสุด"
            )
        elif tier == "tier_a":
            gate_summary = (
                f"เมืองเปิด · {listing.area_sqm:.0f} ตร.ม.{floors_part} · "
                f"จอด {listing.parking_slots} คัน"
            )
            notes = ["ผ่านครบทุกด่านกายภาพ"]
            if nearest_traffic_km is not None:
                notes.append(f"ใกล้จุดจราจร {nearest_traffic_km:.2f} กม.")
            if listing.parking_slots >= 10:
                notes.append(f"เด่นเรื่องที่จอดรถ ({listing.parking_slots} คัน) และค่าเช่า/ตร.ม. ต่ำ")
            elif people_per_1k_rent >= 15:
                notes.append("สัดส่วนลูกค้าเป้าหมายต่อค่าเช่าสูง")
            positioning_note = " · ".join(notes)
        elif tier == "tier_b":
            gate_summary = (
                f"เมืองเปิด · {listing.area_sqm:.0f} ตร.ม.{floors_part} · "
                f"จอด {listing.parking_slots} คัน"
            )
            if not passes_parking:
                positioning_note = (
                    "พื้นที่และกำลังซื้อต่อค่าเช่าอยู่ในเกณฑ์ดี แต่ติดข้อจำกัดไม่มีที่จอดรถของตัวเอง"
                )
            else:
                positioning_note = (
                    f"ที่จอดรถสะดวก ({listing.parking_slots} คัน) แต่พื้นที่ขายเล็กกว่า {MIN_FULL_STORE_AREA_SQM:.0f} ตร.ม. เหมาะเป็นสาขาขนาดกะทัดรัด"
                )
        else:
            gate_summary = (
                f"เมืองเปิด · {listing.area_sqm:.0f} ตร.ม.{floors_part} · "
                f"จอด {listing.parking_slots} คัน"
            )
            issues = []
            if not passes_parking:
                issues.append("ไม่มีที่จอดรถ")
            if not passes_store_size:
                issues.append(f"พื้นที่เล็ก ({listing.area_sqm:.0f} ตร.ม.)")
            if traffic_cnt == 0:
                issues.append("ไม่มีจุดตรวจจราจรในรัศมี 2 กม.")
            positioning_note = (
                "ข้อจำกัด: " + " · ".join(issues)
                if issues
                else "อัตราส่วนกำลังซื้อต่อค่าเช่าต่ำกว่ากลุ่ม Tier A/B"
            )

        row = StageGateRow(
            listing=listing,
            baseline_rank=baseline_rank,
            tier=tier,
            tier_label=tier_label_map[tier],
            passes_open_zone=passes_open_zone,
            passes_parking=passes_parking,
            passes_store_size=passes_store_size,
            gate_summary=gate_summary,
            total_target_people=item.total_target_people,
            target_worker_sample_count=item.target_worker_sample_count,
            target_people_per_1k_rent=people_per_1k_rent,
            rent_per_sqm=rent_per_sqm,
            nearest_traffic_km=nearest_traffic_km,
            direct_competitors=direct_competitors,
            complements=complements,
            positioning_note=positioning_note,
        )
        sort_key = (
            tier_order_map[tier],
            -round(people_per_1k_rent, 6),
            -round(item.total_target_people, 6),
            round(rent_per_sqm, 6),
            listing.listing_id,
        )
        staged.append((sort_key, row))

    staged.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in staged]
