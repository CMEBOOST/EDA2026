from collections import Counter, defaultdict
from datetime import date, datetime
import math
from zoneinfo import ZoneInfo

from core.schemas import (
    Company,
    FireIncidentRecord,
    FireStationRecord,
    HospitalOrganizationRecord,
    PosCustomerRecord,
    PosProductRecord,
    PosTransactionRecord,
    RealEstateListingRecord,
    RegistryEstablishmentRecord,
    RegistryHolidayRecord,
    TelcoFootfallRecord,
    TelcoTowerRecord,
    TrafficReadingRecord,
    TrafficSensorRecord,
    VillageRecord,
    WeatherDailyRecord,
    WeatherStationRecord,
)
from .schemas import (
    BaselineMatch,
    BusinessCategory,
    BusinessClassification,
    CandidateBaseline,
    CandidateBusinessEvidence,
    IntegrationMapMarker,
    IntegrationSnapshot,
    MetricEvidence,
    ServiceName,
)


EARTH_RADIUS_KM = 6371.0
ASSIGNMENT_RADIUS_KM = 2.0
MINIMUM_WORKER_SALARY = 35000.0
MINIMUM_VILLAGE_INCOME = 100000.0
BUSINESS_EVIDENCE_RADIUS_KM = 2.0
POS_ANALYSIS_YEAR = 2025
THAILAND_TIMEZONE = ZoneInfo("Asia/Bangkok")
POS_PERIOD_START = date(2025, 1, 1)
POS_PERIOD_END = date(2025, 12, 31)
POS_PERIOD_START_LOCAL = datetime(2025, 1, 1, tzinfo=THAILAND_TIMEZONE)
POS_PERIOD_END_LOCAL = datetime(2026, 1, 1, tzinfo=THAILAND_TIMEZONE)

BUSINESS_CATEGORIES: tuple[BusinessCategory, ...] = (
    "direct_competitor",
    "substitute",
    "complement",
    "other",
)
BUSINESS_MAPPING_WARNING = (
    "Provisional TSIC/description mapping; review classifications before using "
    "as decision evidence. The registry may omit informal or unregistered businesses."
)
POS_PROXY_WARNING = (
    "POS reflects the existing store(s) only and is not a forecast for a new site."
)
NO_SKU_SALES_WARNING = (
    "The catalog has no transaction-line-to-SKU relation; catalog counts are "
    "not product sales or category demand."
)


def haversine_km(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    latitude1 = math.radians(lat1)
    latitude2 = math.radians(lat2)
    delta_latitude = latitude2 - latitude1
    delta_longitude = math.radians(lon2 - lon1)
    haversine = (
        math.sin(delta_latitude / 2) ** 2
        + math.cos(latitude1)
        * math.cos(latitude2)
        * math.sin(delta_longitude / 2) ** 2
    )
    central_angle = 2 * math.asin(math.sqrt(min(1.0, haversine)))
    return EARTH_RADIUS_KM * central_angle


def _village_quality_warnings(snapshot: IntegrationSnapshot) -> list[str]:
    quality = snapshot.village_data_quality
    if quality is None:
        return ["Village quality metadata is unavailable."]

    warnings = [
        f"Village {issue.village_code} used 2567 fallback: {issue.reason}"
        for issue in quality.fallback_2567_villages
    ]
    warnings.extend(
        f"Village {issue.village_code} was excluded: {issue.reason}"
        for issue in quality.dropped_villages
    )
    return warnings


def _company_matches(
    listing: RealEstateListingRecord,
    companies: list[Company],
) -> tuple[int, float, list[BaselineMatch]]:
    sample_count = 0
    worker_estimate = 0.0
    matches = []
    seen_company_ids = set()
    seen_worker_ids = set()

    for company in sorted(companies, key=lambda item: item.company_id):
        if company.company_id in seen_company_ids:
            continue
        seen_company_ids.add(company.company_id)

        distance = haversine_km(
            listing.latitude,
            listing.longitude,
            company.location.lat,
            company.location.lon,
        )
        if distance > ASSIGNMENT_RADIUS_KM:
            continue

        company_sample_count = 0
        company_estimate = 0.0
        for worker in company.workers:
            if worker.worker_id in seen_worker_ids:
                continue
            if worker.monthly_salary < MINIMUM_WORKER_SALARY:
                continue
            seen_worker_ids.add(worker.worker_id)
            company_sample_count += 1
            company_estimate += worker.sample_weight

        if company_sample_count:
            sample_count += company_sample_count
            worker_estimate += company_estimate
            matches.append(
                BaselineMatch(
                    entity_id=str(company.company_id),
                    distance_km=distance,
                    contribution=company_estimate,
                )
            )

    return sample_count, worker_estimate, matches


def _eligible_villages(villages: list[VillageRecord]) -> list[VillageRecord]:
    by_code: dict[str, VillageRecord] = {}
    for village in villages:
        current = by_code.get(village.village_code)
        if current is None or village.data_year > current.data_year:
            by_code[village.village_code] = village
    return sorted(by_code.values(), key=lambda item: item.village_code)


def _village_matches(
    listing: RealEstateListingRecord,
    villages: list[VillageRecord],
) -> tuple[int, list[BaselineMatch]]:
    population = 0
    matches = []

    for village in _eligible_villages(villages):
        if village.avg_income_per_person < MINIMUM_VILLAGE_INCOME:
            continue
        distance = haversine_km(
            listing.latitude,
            listing.longitude,
            village.latitude,
            village.longitude,
        )
        if distance > ASSIGNMENT_RADIUS_KM:
            continue

        population += village.population
        matches.append(
            BaselineMatch(
                entity_id=village.village_code,
                distance_km=distance,
                contribution=village.population,
                data_year=village.data_year,
            )
        )

    return population, matches


def build_assignment_baseline(
    snapshot: IntegrationSnapshot,
) -> list[CandidateBaseline]:
    quality_warnings = _village_quality_warnings(snapshot)
    baselines = []

    for listing in snapshot.listings:
        worker_count, worker_estimate, company_matches = _company_matches(
            listing,
            snapshot.companies,
        )
        village_population, village_matches = _village_matches(
            listing,
            snapshot.villages,
        )
        baselines.append(
            CandidateBaseline(
                listing=listing,
                target_worker_sample_count=worker_count,
                target_workers_estimate=worker_estimate,
                target_village_population=village_population,
                total_target_people=worker_estimate + village_population,
                companies=company_matches,
                villages=village_matches,
                warnings=quality_warnings.copy(),
            )
        )

    return sorted(
        baselines,
        key=lambda item: (
            -item.total_target_people,
            item.listing.listing_id,
        ),
    )


def _metric(
    key: str,
    label: str,
    value: int | float | str | None,
    unit: str | None,
    source_services: list[ServiceName],
    period_start: date | datetime | None = None,
    period_end: date | datetime | None = None,
    is_proxy: bool = False,
    suppressed: bool = False,
    warning: str | None = None,
) -> MetricEvidence:
    return MetricEvidence(
        key=key,
        label=label,
        value=value,
        unit=unit,
        source_services=source_services,
        period_start=period_start,
        period_end=period_end,
        is_proxy=is_proxy,
        suppressed=suppressed,
        warning=warning,
    )


def _local_transaction_time(transaction: PosTransactionRecord) -> datetime:
    timestamp = transaction.txn_time
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError(
            f"POS transaction {transaction.txn_id} has a timezone-naive timestamp."
        )
    return timestamp.astimezone(THAILAND_TIMEZONE)


def _pos_demand_metrics(snapshot: IntegrationSnapshot) -> list[MetricEvidence]:
    metrics = []
    period_warning = f"{POS_PROXY_WARNING} {NO_SKU_SALES_WARNING}"
    stores = snapshot.pos_stores
    products = snapshot.pos_products
    customers = snapshot.pos_customers
    store_codes = {store.store_code for store in stores}

    metrics.append(
        _metric(
            "pos_store_count",
            "จำนวนสาขา POS ที่สังเกตได้",
            len(stores) if stores else None,
            "สาขา",
            ["pos"],
            is_proxy=True,
            warning=POS_PROXY_WARNING if stores else "ไม่มีข้อมูลสาขา POS",
        )
    )

    transactions_in_period = []
    transactions_outside_store = 0
    for transaction in snapshot.pos_transactions:
        local_time = _local_transaction_time(transaction)
        if not (POS_PERIOD_START_LOCAL <= local_time < POS_PERIOD_END_LOCAL):
            continue
        if transaction.store_code not in store_codes:
            transactions_outside_store += 1
            continue
        transactions_in_period.append((transaction, local_time))

    if transactions_in_period:
        transactions = [item[0] for item in transactions_in_period]
        metrics.extend(
            [
                _metric(
                    "pos_transaction_count_2025",
                    "จำนวนใบเสร็จ POS ปี 2025 (เวลาไทย)",
                    len(transactions),
                    "ใบเสร็จ",
                    ["pos"],
                    POS_PERIOD_START,
                    POS_PERIOD_END,
                    is_proxy=True,
                    warning=period_warning,
                ),
                _metric(
                    "pos_gross_sales_baht_2025",
                    "ยอดขายรวม POS ปี 2025",
                    sum(item.total_amount for item in transactions),
                    "บาท",
                    ["pos"],
                    POS_PERIOD_START,
                    POS_PERIOD_END,
                    is_proxy=True,
                    warning=period_warning,
                ),
                _metric(
                    "pos_average_ticket_baht_2025",
                    "ยอดเฉลี่ยต่อใบเสร็จ POS ปี 2025",
                    sum(item.total_amount for item in transactions)
                    / len(transactions),
                    "บาท/ใบเสร็จ",
                    ["pos"],
                    POS_PERIOD_START,
                    POS_PERIOD_END,
                    is_proxy=True,
                    warning=period_warning,
                ),
                _metric(
                    "pos_average_basket_size_2025",
                    "จำนวนสินค้าเฉลี่ยต่อใบเสร็จ POS ปี 2025",
                    sum(item.basket_size for item in transactions)
                    / len(transactions),
                    "ชิ้น/ใบเสร็จ",
                    ["pos"],
                    POS_PERIOD_START,
                    POS_PERIOD_END,
                    is_proxy=True,
                    warning=period_warning,
                ),
                _metric(
                    "pos_transactions_without_customer_id_2025",
                    "ใบเสร็จที่ไม่มีรหัสสมาชิก POS ปี 2025",
                    sum(item.customer_id is None for item in transactions),
                    "ใบเสร็จ",
                    ["pos"],
                    POS_PERIOD_START,
                    POS_PERIOD_END,
                    is_proxy=True,
                    warning=period_warning,
                ),
            ]
        )
        _add_pos_time_breakdowns(metrics, transactions_in_period, snapshot)
    else:
        missing_transaction_warning = (
            "No linked POS transactions are available in Thailand local year 2025."
        )
        metrics.extend(
            _metric(
                key,
                label,
                None,
                unit,
                ["pos"],
                POS_PERIOD_START,
                POS_PERIOD_END,
                is_proxy=True,
                warning=missing_transaction_warning,
            )
            for key, label, unit in (
                (
                    "pos_transaction_count_2025",
                    "จำนวนใบเสร็จ POS ปี 2025 (เวลาไทย)",
                    "ใบเสร็จ",
                ),
                ("pos_gross_sales_baht_2025", "ยอดขายรวม POS ปี 2025", "บาท"),
                (
                    "pos_average_ticket_baht_2025",
                    "ยอดเฉลี่ยต่อใบเสร็จ POS ปี 2025",
                    "บาท/ใบเสร็จ",
                ),
                (
                    "pos_average_basket_size_2025",
                    "จำนวนสินค้าเฉลี่ยต่อใบเสร็จ POS ปี 2025",
                    "ชิ้น/ใบเสร็จ",
                ),
                (
                    "pos_transactions_without_customer_id_2025",
                    "ใบเสร็จที่ไม่มีรหัสสมาชิก POS ปี 2025",
                    "ใบเสร็จ",
                ),
            )
        )

    if transactions_outside_store:
        metrics.append(
            _metric(
                "pos_transactions_without_matching_store_2025",
                "ใบเสร็จที่ไม่มีสาขา POS ที่ตรงกัน ปี 2025",
                transactions_outside_store,
                "ใบเสร็จ",
                ["pos"],
                POS_PERIOD_START,
                POS_PERIOD_END,
                is_proxy=True,
                warning="Transactions without a matching store are excluded from POS totals.",
            )
        )

    if products:
        product_counts = Counter(product.category for product in products)
        metrics.extend(
            _metric(
                f"catalog_products_category:{category}",
                f"จำนวนสินค้าในแค็ตตาล็อก: {category}",
                count,
                "SKU",
                ["pos"],
                is_proxy=True,
                warning=NO_SKU_SALES_WARNING,
            )
            for category, count in sorted(product_counts.items())
        )
    else:
        metrics.append(
            _metric(
                "catalog_product_count",
                "จำนวนสินค้าในแค็ตตาล็อก",
                None,
                "SKU",
                ["pos"],
                warning="No POS catalog records are available.",
            )
        )

    metrics.extend(_pos_member_metrics(customers))
    return metrics


def _add_pos_time_breakdowns(
    metrics: list[MetricEvidence],
    transactions: list[tuple[PosTransactionRecord, datetime]],
    snapshot: IntegrationSnapshot,
) -> None:
    by_hour = Counter(local_time.hour for _, local_time in transactions)
    metrics.extend(
        _metric(
            f"pos_transactions_hour_{hour:02d}_2025",
            f"ใบเสร็จช่วง {hour:02d}:00 (เวลาไทย)",
            count,
            "ใบเสร็จ",
            ["pos"],
            POS_PERIOD_START,
            POS_PERIOD_END,
            is_proxy=True,
            warning=POS_PROXY_WARNING,
        )
        for hour, count in sorted(by_hour.items())
    )

    segments = {
        "weekday": [item for item in transactions if item[1].weekday() < 5],
        "weekend": [item for item in transactions if item[1].weekday() >= 5],
    }
    for name, group in segments.items():
        if not group:
            continue
        metrics.append(
            _metric(
                f"pos_transactions_{name}_2025",
                f"จำนวนใบเสร็จ POS วัน{'ทำงาน' if name == 'weekday' else 'สุดสัปดาห์'} ปี 2025",
                len(group),
                "ใบเสร็จ",
                ["pos"],
                POS_PERIOD_START,
                POS_PERIOD_END,
                is_proxy=True,
                warning=POS_PROXY_WARNING,
            )
        )

    holiday_dates = {holiday.holiday_date for holiday in snapshot.registry_holidays}
    if holiday_dates:
        holiday_transactions = [
            item for item in transactions if item[1].date() in holiday_dates
        ]
        regular_transactions = [
            item for item in transactions if item[1].date() not in holiday_dates
        ]
        for name, group in (
            ("holiday", holiday_transactions),
            ("non_holiday", regular_transactions),
        ):
            if group:
                metrics.append(
                    _metric(
                        f"pos_transactions_{name}_2025",
                        "จำนวนใบเสร็จ POS ในวันหยุด/กิจกรรม"
                        if name == "holiday"
                        else "จำนวนใบเสร็จ POS ในวันอื่น",
                        len(group),
                        "ใบเสร็จ",
                        ["pos", "registry"],
                        POS_PERIOD_START,
                        POS_PERIOD_END,
                        is_proxy=True,
                        warning=(
                            f"{POS_PROXY_WARNING} Registry holiday/event coverage "
                            "may be incomplete."
                        ),
                    )
                )
    else:
        metrics.append(
            _metric(
                "pos_holiday_comparison_2025",
                "การเปรียบเทียบใบเสร็จวันหยุด/กิจกรรม",
                None,
                None,
                ["pos", "registry"],
                POS_PERIOD_START,
                POS_PERIOD_END,
                is_proxy=True,
                warning="No registry holiday/event records are available.",
            )
        )


def _pos_member_metrics(
    customers: list[PosCustomerRecord],
) -> list[MetricEvidence]:
    if not customers:
        return [
            _metric(
                "pos_member_groups",
                "กลุ่มสมาชิก POS ที่เชื่อมโยงได้",
                None,
                None,
                ["pos"],
                warning="No POS customer records are available.",
            )
        ]

    metrics = []
    suppressed_groups = False
    tiers = Counter(customer.member_tier for customer in customers)
    for tier, count in sorted(tiers.items()):
        if count < 10:
            suppressed_groups = True
            continue
        metrics.append(
            _metric(
                f"pos_members_tier:{tier}",
                f"จำนวนสมาชิก POS ระดับ {tier}",
                count,
                "สมาชิก",
                ["pos"],
                is_proxy=True,
                warning=POS_PROXY_WARNING,
            )
        )

    if suppressed_groups:
        metrics.append(
            _metric(
                "pos_member_groups_suppressed",
                "กลุ่มสมาชิก POS ที่ถูกซ่อนตามเกณฑ์ความเป็นส่วนตัว",
                None,
                None,
                ["pos"],
                is_proxy=True,
                suppressed=True,
                warning=(
                    "Counts and group identifiers below 10 members are suppressed."
                ),
            )
        )
    return metrics


def _premises_metrics(
    listing: RealEstateListingRecord,
) -> list[MetricEvidence]:
    warning = (
        "Listing attributes do not establish lease terms, fit-out cost, visibility, "
        "loading access, utilities, or refrigeration capacity."
    )
    return [
        _metric(
            "listing_rent_baht",
            "ค่าเช่าตามประกาศ",
            listing.rent_baht,
            "บาท/เดือน",
            ["realestate"],
            warning=warning,
        ),
        _metric(
            "listing_area_sqm",
            "พื้นที่ตามประกาศ",
            listing.area_sqm,
            "ตร.ม.",
            ["realestate"],
            warning=warning,
        ),
        _metric(
            "listing_rent_per_sqm_baht",
            "ค่าเช่าต่อพื้นที่ตามประกาศ",
            listing.rent_baht / listing.area_sqm,
            "บาท/ตร.ม./เดือน",
            ["realestate"],
            warning="ค่าเช่าต่อพื้นที่ไม่ใช่ ROI และไม่รวมค่าใช้จ่ายอื่น",
        ),
        _metric(
            "listing_parking_slots",
            "จำนวนที่จอดรถตามประกาศ",
            listing.parking_slots,
            "คัน",
            ["realestate"],
            warning=warning,
        ),
        _metric(
            "listing_available_from",
            "วันที่พร้อมให้เช่าตามประกาศ",
            listing.available_from,
            None,
            ["realestate"],
            warning=warning if listing.available_from else "ประกาศไม่มีวันที่พร้อมให้เช่า",
        ),
    ]


def _classify_business(
    establishment: RegistryEstablishmentRecord,
) -> tuple[BusinessCategory, str]:
    code = establishment.tsic_code
    if code.startswith("4711"):
        return "direct_competitor", f"TSIC prefix {code[:4]} (food-focused retail)"
    if code.startswith(("4719", "4721", "4722")):
        return "substitute", f"TSIC prefix {code[:4]} (related retail)"
    if code.startswith(("561", "562", "563")):
        return "complement", f"TSIC prefix {code[:3]} (food service)"

    description = establishment.business_type_th.casefold()
    keyword_rules = (
        (
            "complement",
            ("ร้านอาหาร", "ร้านกาแฟ", "คาเฟ", "ภัตตาคาร", "เครื่องดื่ม"),
        ),
        (
            "direct_competitor",
            ("ซูเปอร์มาร์เก็ต", "ซุปเปอร์มาร์เก็ต", "ร้านสะดวกซื้อ", "มินิมาร์ท", "ของชำ"),
        ),
        (
            "substitute",
            ("เบเกอรี่", "เบเกอรี", "ร้านขายอาหาร", "ขายอาหาร", "อาหาร"),
        ),
    )
    for category, keywords in keyword_rules:
        for keyword in keywords:
            if keyword.casefold() in description:
                return category, f"Business description contains '{keyword}'"
    return "other", "No provisional TSIC or description rule matched; review manually"


def _competition_metrics(
    listing: RealEstateListingRecord,
    snapshot: IntegrationSnapshot,
) -> tuple[list[MetricEvidence], list[BusinessClassification]]:
    metrics = []
    classifications = []
    nearby = []
    for establishment in snapshot.registry_establishments:
        distance = haversine_km(
            listing.latitude,
            listing.longitude,
            establishment.latitude,
            establishment.longitude,
        )
        if distance > BUSINESS_EVIDENCE_RADIUS_KM:
            continue
        category, basis = _classify_business(establishment)
        classifications.append(
            BusinessClassification(
                source_seq=establishment.source_seq,
                store_name=establishment.store_name,
                tsic_code=establishment.tsic_code,
                business_type_th=establishment.business_type_th,
                category=category,
                is_active=establishment.is_active,
                distance_km=distance,
                basis=basis,
            )
        )
        nearby.append((establishment, category))

    if snapshot.registry_establishments:
        active = [
            (establishment, category)
            for establishment, category in nearby
            if establishment.is_active
        ]
        closed = [
            establishment
            for establishment, _ in nearby
            if not establishment.is_active
        ]
        metrics.append(
            _metric(
                "registry_active_total_within_2km",
                "จำนวนกิจการที่ยังเปิดในทะเบียนภายใน 2 กม.",
                len(active),
                "กิจการ",
                ["registry"],
                is_proxy=True,
                warning=BUSINESS_MAPPING_WARNING,
            )
        )
        metrics.append(
            _metric(
                "registry_closed_within_2km",
                "จำนวนกิจการที่เลิกแล้วในทะเบียนภายใน 2 กม.",
                len(closed),
                "กิจการ",
                ["registry"],
                warning="สถานะมาจากทะเบียน; ตรวจยืนยันภาคสนามก่อนตัดสินใจ",
            )
        )
        for category in BUSINESS_CATEGORIES:
            metrics.append(
                _metric(
                    f"registry_active_{category}_within_2km",
                    f"กิจการที่ยังเปิดในหมวด {category} ภายใน 2 กม.",
                    sum(item_category == category for _, item_category in active),
                    "กิจการ",
                    ["registry"],
                    is_proxy=True,
                    warning=BUSINESS_MAPPING_WARNING,
                )
            )
    else:
        metrics.extend(
            _metric(
                key,
                label,
                None,
                "กิจการ",
                ["registry"],
                is_proxy=True,
                warning="No registry establishment records are available.",
            )
            for key, label in (
                (
                    "registry_active_total_within_2km",
                    "จำนวนกิจการที่ยังเปิดในทะเบียนภายใน 2 กม.",
                ),
                (
                    "registry_closed_within_2km",
                    "จำนวนกิจการที่เลิกแล้วในทะเบียนภายใน 2 กม.",
                ),
                *[
                    (
                        f"registry_active_{category}_within_2km",
                        f"กิจการที่ยังเปิดในหมวด {category} ภายใน 2 กม.",
                    )
                    for category in BUSINESS_CATEGORIES
                ],
            )
        )

    store_branches = {
        store.registry_branch_no
        for store in snapshot.pos_stores
        if store.registry_branch_no
    }
    if store_branches and snapshot.registry_establishments:
        match_count = sum(
            establishment.branch_no in store_branches
            for establishment in snapshot.registry_establishments
        )
        warning = (
            "Branch-number match only; branch numbers may not be unique without "
            "a registration number."
        )
    else:
        match_count = None
        warning = "POS branch number or registry records are unavailable."
    metrics.append(
        _metric(
            "pos_registry_branch_match_count",
            "จำนวนรายการทะเบียนที่ตรงกับเลขสาขา POS",
            match_count,
            "รายการ",
            ["pos", "registry"],
            warning=warning,
        )
    )
    return metrics, classifications


def build_market_evidence(
    snapshot: IntegrationSnapshot,
) -> dict[str, CandidateBusinessEvidence]:
    evidence_by_listing = {}
    for listing in snapshot.listings:
        competition, classifications = _competition_metrics(listing, snapshot)
        evidence_by_listing[listing.listing_id] = CandidateBusinessEvidence(
            listing_id=listing.listing_id,
            demand=_pos_demand_metrics(snapshot),
            competition=competition,
            premises=_premises_metrics(listing),
            business_classifications=classifications,
        )
    return evidence_by_listing


LOCATION_CONTEXT_WARNING = (
    "Historical spatial context or proxy only; it is not a storefront footfall "
    "measure, sales forecast, or causal estimate."
)
WEATHER_MISSING_WARNING = (
    "Only observed daily records from the nearest station are summarized; "
    "missing dates and measurements are not filled."
)
HOSPITAL_PRIVACY_WARNING = (
    "Organization-level facility context only; patient and encounter data are excluded."
)


def _local_timestamp(timestamp: datetime, source_id: str) -> datetime:
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError(f"{source_id} has a timezone-naive timestamp.")
    return timestamp.astimezone(THAILAND_TIMEZONE)


def _local_date_range(
    local_dates: list[date],
) -> tuple[date | None, date | None]:
    if not local_dates:
        return None, None
    return min(local_dates), max(local_dates)


def _nearby_traffic_sensors(
    listing: RealEstateListingRecord,
    sensors: list[TrafficSensorRecord],
) -> list[tuple[TrafficSensorRecord, float]]:
    nearby = []
    for sensor in sensors:
        distance = haversine_km(
            listing.latitude,
            listing.longitude,
            sensor.latitude,
            sensor.longitude,
        )
        if distance <= BUSINESS_EVIDENCE_RADIUS_KM:
            nearby.append((sensor, distance))
    return nearby


def _traffic_context(
    listing: RealEstateListingRecord,
    snapshot: IntegrationSnapshot,
) -> list[MetricEvidence]:
    metrics = []
    nearby = _nearby_traffic_sensors(listing, snapshot.traffic_sensors)
    if snapshot.traffic_sensors:
        metrics.append(
            _metric(
                "traffic_sensors_within_2km",
                "จุดตรวจจราจรภายใน 2 กม.",
                len(nearby),
                "จุด",
                ["traffic"],
                is_proxy=True,
                warning=LOCATION_CONTEXT_WARNING,
            )
        )
    else:
        metrics.append(
            _metric(
                "traffic_sensors_within_2km",
                "จุดตรวจจราจรภายใน 2 กม.",
                None,
                "จุด",
                ["traffic"],
                is_proxy=True,
                warning="No traffic sensor records are available.",
            )
        )

    for sensor, distance in nearby:
        metrics.append(
            _metric(
                f"traffic_sensor_distance_km:{sensor.sensor_id}",
                f"ระยะถึงจุดตรวจจราจร {sensor.sensor_id}",
                distance,
                "กม.",
                ["traffic"],
                is_proxy=True,
                warning=LOCATION_CONTEXT_WARNING,
            )
        )

    nearby_ids = {sensor.sensor_id for sensor, _ in nearby}
    readings = [
        reading
        for reading in snapshot.traffic_readings
        if reading.sensor_id in nearby_ids
    ]
    if not nearby:
        return metrics
    if not readings:
        metrics.append(
            _metric(
                "traffic_readings_within_2km",
                "จำนวนข้อมูลจราจรจากจุดตรวจภายใน 2 กม.",
                None,
                "reading",
                ["traffic"],
                is_proxy=True,
                warning="No traffic readings are available for nearby sensors.",
            )
        )
        return metrics

    timed_readings = [
        (
            reading,
            _local_timestamp(
                reading.period_start,
                f"Traffic reading {reading.sensor_id}",
            ),
        )
        for reading in readings
    ]
    local_dates = [local_time.date() for _, local_time in timed_readings]
    period_start, period_end = _local_date_range(local_dates)
    metrics.append(
        _metric(
            "traffic_readings_within_2km",
            "จำนวนข้อมูลจราจรจากจุดตรวจภายใน 2 กม.",
            len(readings),
            "reading",
            ["traffic"],
            period_start,
            period_end,
            is_proxy=True,
            warning=LOCATION_CONTEXT_WARNING,
        )
    )

    total_vehicles_by_hour = defaultdict(list)
    speed_by_hour = defaultdict(list)
    unknown_vehicle_readings = 0
    for reading, local_time in timed_readings:
        total_vehicles = reading.total_vehicles
        if total_vehicles is None:
            unknown_vehicle_readings += 1
        else:
            total_vehicles_by_hour[local_time.hour].append(total_vehicles)
        if reading.avg_speed_kmh is not None:
            speed_by_hour[local_time.hour].append(reading.avg_speed_kmh)

    observed_hours = sorted(
        {local_time.hour for _, local_time in timed_readings}
    )
    for hour in observed_hours:
        vehicle_values = total_vehicles_by_hour[hour]
        speed_values = speed_by_hour[hour]
        metrics.append(
            _metric(
                f"traffic_average_vehicles_hour:{hour:02d}",
                f"ปริมาณรถเฉลี่ยช่วง {hour:02d}:00 (เวลาไทย)",
                (
                    sum(vehicle_values) / len(vehicle_values)
                    if vehicle_values
                    else None
                ),
                "คัน/reading",
                ["traffic"],
                period_start,
                period_end,
                is_proxy=True,
                warning=(
                    LOCATION_CONTEXT_WARNING
                    if vehicle_values
                    else "Traffic count fields are missing for this hour."
                ),
            )
        )
        if speed_values:
            metrics.append(
                _metric(
                    f"traffic_average_speed_hour:{hour:02d}",
                    f"ความเร็วเฉลี่ยช่วง {hour:02d}:00 (เวลาไทย)",
                    sum(speed_values) / len(speed_values),
                    "กม./ชม.",
                    ["traffic"],
                    period_start,
                    period_end,
                    is_proxy=True,
                    warning=LOCATION_CONTEXT_WARNING,
                )
            )
    if unknown_vehicle_readings:
        metrics.append(
            _metric(
                "traffic_unknown_count_readings",
                "จำนวน reading ที่ปริมาณรถไม่ครบ",
                unknown_vehicle_readings,
                "reading",
                ["traffic"],
                period_start,
                period_end,
                is_proxy=True,
                warning="Missing traffic count values remain unknown.",
            )
        )
    return metrics


def _nearby_telco_towers(
    listing: RealEstateListingRecord,
    towers: list[TelcoTowerRecord],
) -> list[tuple[TelcoTowerRecord, float]]:
    nearby = []
    for tower in towers:
        distance = haversine_km(
            listing.latitude,
            listing.longitude,
            tower.latitude,
            tower.longitude,
        )
        if distance <= BUSINESS_EVIDENCE_RADIUS_KM:
            nearby.append((tower, distance))
    return nearby


def _telco_context(
    listing: RealEstateListingRecord,
    snapshot: IntegrationSnapshot,
) -> list[MetricEvidence]:
    metrics = []
    nearby = _nearby_telco_towers(listing, snapshot.telco_towers)
    if snapshot.telco_towers:
        metrics.append(
            _metric(
                "telco_towers_within_2km",
                "เสาสัญญาณภายใน 2 กม.",
                len(nearby),
                "เสา",
                ["telco"],
                is_proxy=True,
                warning=LOCATION_CONTEXT_WARNING,
            )
        )
    else:
        metrics.append(
            _metric(
                "telco_towers_within_2km",
                "เสาสัญญาณภายใน 2 กม.",
                None,
                "เสา",
                ["telco"],
                is_proxy=True,
                warning="No telco tower records are available.",
            )
        )

    for tower, distance in nearby:
        metrics.append(
            _metric(
                f"telco_tower_distance_km:{tower.tower_id}",
                f"ระยะถึงเสาสัญญาณ {tower.tower_id}",
                distance,
                "กม.",
                ["telco"],
                is_proxy=True,
                warning=LOCATION_CONTEXT_WARNING,
            )
        )

    nearby_ids = {tower.tower_id for tower, _ in nearby}
    readings = [
        reading
        for reading in snapshot.telco_readings
        if reading.tower_id in nearby_ids
    ]
    if not nearby:
        return metrics
    if not readings:
        metrics.append(
            _metric(
                "telco_readings_within_2km",
                "จำนวนข้อมูลกิจกรรมจากเสาภายใน 2 กม.",
                None,
                "reading",
                ["telco"],
                is_proxy=True,
                warning="No telco readings are available for nearby towers.",
            )
        )
        return metrics

    timed_readings = [
        (
            reading,
            _local_timestamp(
                reading.hour_start,
                f"Telco reading {reading.tower_id}",
            ),
        )
        for reading in readings
    ]
    local_dates = [local_time.date() for _, local_time in timed_readings]
    period_start, period_end = _local_date_range(local_dates)
    metrics.append(
        _metric(
            "telco_readings_within_2km",
            "จำนวนข้อมูลกิจกรรมจากเสาภายใน 2 กม.",
            len(readings),
            "reading",
            ["telco"],
            period_start,
            period_end,
            is_proxy=True,
            warning=LOCATION_CONTEXT_WARNING,
        )
    )
    values_by_hour = defaultdict(list)
    observed_hours = set()
    unknown_readings = 0
    for reading, local_time in timed_readings:
        observed_hours.add(local_time.hour)
        if reading.active_users is None:
            unknown_readings += 1
        else:
            values_by_hour[local_time.hour].append(reading.active_users)

    for hour in sorted(observed_hours):
        values = values_by_hour[hour]
        metrics.append(
            _metric(
                f"telco_average_active_users_hour:{hour:02d}",
                f"ผู้ใช้งานเฉลี่ยช่วง {hour:02d}:00 (เวลาไทย)",
                sum(values) / len(values) if values else None,
                "ผู้ใช้/reading",
                ["telco"],
                period_start,
                period_end,
                is_proxy=True,
                suppressed=not values,
                warning=(
                    LOCATION_CONTEXT_WARNING
                    if values
                    else "Telco value is null/suppressed and remains unknown, not zero."
                ),
            )
        )
    if unknown_readings:
        metrics.append(
            _metric(
                "telco_unknown_readings",
                "จำนวน reading ของ Telco ที่ไม่ทราบค่า",
                unknown_readings,
                "reading",
                ["telco"],
                period_start,
                period_end,
                is_proxy=True,
                warning="Null readings remain unknown; they are not converted to zero.",
            )
        )
    return metrics


def _weather_context(
    listing: RealEstateListingRecord,
    snapshot: IntegrationSnapshot,
) -> list[MetricEvidence]:
    if not snapshot.weather_stations:
        return [
            _metric(
                "weather_nearest_station_id",
                "สถานีอากาศที่ใกล้ที่สุด",
                None,
                None,
                ["weather"],
                is_proxy=True,
                warning="No weather station records are available.",
            ),
            _metric(
                "weather_observed_days",
                "จำนวนวันที่มีข้อมูลจากสถานีอากาศที่ใกล้ที่สุด",
                None,
                "วัน",
                ["weather"],
                is_proxy=True,
                warning="No weather station records are available.",
            ),
        ]

    nearest_station, distance = min(
        (
            (
                station,
                haversine_km(
                    listing.latitude,
                    listing.longitude,
                    station.latitude,
                    station.longitude,
                ),
            )
            for station in snapshot.weather_stations
        ),
        key=lambda item: (item[1], item[0].station_id),
    )
    readings = [
        reading
        for reading in snapshot.weather_daily
        if reading.station_id == nearest_station.station_id
    ]
    metrics = [
        _metric(
            "weather_nearest_station_id",
            "สถานีอากาศที่ใกล้ที่สุด",
            nearest_station.station_id,
            None,
            ["weather"],
            is_proxy=True,
            warning=WEATHER_MISSING_WARNING,
        ),
        _metric(
            "weather_nearest_station_distance_km",
            f"ระยะถึงสถานีอากาศ {nearest_station.station_id}",
            distance,
            "กม.",
            ["weather"],
            is_proxy=True,
            warning=LOCATION_CONTEXT_WARNING,
        ),
        _metric(
            "weather_observed_days",
            "จำนวนวันที่มีข้อมูลจากสถานีอากาศที่ใกล้ที่สุด",
            len(readings) if readings else None,
            "วัน",
            ["weather"],
            is_proxy=True,
            warning=(
                WEATHER_MISSING_WARNING
                if readings
                else "No daily readings are available for the nearest station."
            ),
        ),
    ]

    for field, key, label, unit in (
        ("temp_max_c", "weather_average_temp_max_c", "อุณหภูมิสูงสุดเฉลี่ย", "°C"),
        ("temp_min_c", "weather_average_temp_min_c", "อุณหภูมิต่ำสุดเฉลี่ย", "°C"),
        ("rainfall_mm", "weather_average_rainfall_mm", "ปริมาณฝนเฉลี่ย", "มม."),
        ("pm25_ugm3", "weather_average_pm25_ugm3", "PM2.5 เฉลี่ย", "µg/m³"),
    ):
        values = [
            getattr(reading, field)
            for reading in readings
            if getattr(reading, field) is not None
        ]
        metrics.append(
            _metric(
                key,
                label,
                sum(values) / len(values) if values else None,
                unit,
                ["weather"],
                min((reading.obs_date for reading in readings), default=None),
                max((reading.obs_date for reading in readings), default=None),
                is_proxy=True,
                warning=(
                    WEATHER_MISSING_WARNING
                    if values
                    else f"No observed {field} values from the nearest station."
                ),
            )
        )

    missing_values = sum(
        value is None
        for reading in readings
        for value in (
            reading.temp_max_c,
            reading.temp_min_c,
            reading.rainfall_mm,
            reading.pm25_ugm3,
        )
    )
    if missing_values:
        metrics.append(
            _metric(
                "weather_missing_measurements",
                "จำนวนค่าตรวจวัดอากาศที่ขาดหาย",
                missing_values,
                "ค่า",
                ["weather"],
                is_proxy=True,
                warning="Missing weather values are not replaced with zero.",
            )
        )
    return metrics


def _unique_fire_events(
    incidents: list[FireIncidentRecord],
) -> list[FireIncidentRecord]:
    primary_reports = sorted(
        (incident for incident in incidents if not incident.is_duplicate_report),
        key=lambda item: item.incident_id,
    )
    events_by_cluster = {}
    for incident in primary_reports:
        events_by_cluster.setdefault(incident.cluster_primary_id, incident)
    return list(events_by_cluster.values())


def _fire_context(
    listing: RealEstateListingRecord,
    snapshot: IntegrationSnapshot,
) -> list[MetricEvidence]:
    metrics = []
    if snapshot.fire_stations:
        nearest_station, station_distance = min(
            (
                (
                    station,
                    haversine_km(
                        listing.latitude,
                        listing.longitude,
                        station.latitude,
                        station.longitude,
                    ),
                )
                for station in snapshot.fire_stations
            ),
            key=lambda item: (item[1], item[0].station_id),
        )
        metrics.extend(
            [
                _metric(
                    "fire_nearest_station_distance_km",
                    f"ระยะถึงสถานีดับเพลิง {nearest_station.station_id}",
                    station_distance,
                    "กม.",
                    ["fire"],
                    is_proxy=True,
                    warning=LOCATION_CONTEXT_WARNING,
                ),
                _metric(
                    "fire_nearest_station_engines",
                    f"จำนวนรถดับเพลิงที่สถานี {nearest_station.station_id}",
                    nearest_station.fire_engines,
                    "คัน",
                    ["fire"],
                    is_proxy=True,
                    warning="Station equipment is not a response-time guarantee.",
                ),
            ]
        )
    else:
        metrics.append(
            _metric(
                "fire_nearest_station_distance_km",
                "ระยะถึงสถานีดับเพลิงที่ใกล้ที่สุด",
                None,
                "กม.",
                ["fire"],
                is_proxy=True,
                warning="No fire station records are available.",
            )
        )

    unique_events = _unique_fire_events(snapshot.fire_incidents)
    nearby_events = [
        (incident, haversine_km(
            listing.latitude,
            listing.longitude,
            incident.latitude,
            incident.longitude,
        ))
        for incident in unique_events
    ]
    nearby_events = [
        (incident, distance)
        for incident, distance in nearby_events
        if distance <= BUSINESS_EVIDENCE_RADIUS_KM
    ]
    metrics.append(
        _metric(
            "fire_unique_events_within_2km",
            "เหตุไฟไหม้ไม่ซ้ำภายใน 2 กม.",
            len(nearby_events) if snapshot.fire_incidents else None,
            "เหตุ",
            ["fire"],
            is_proxy=True,
            warning=(
                f"{LOCATION_CONTEXT_WARNING} Duplicate reports are collapsed by "
                "cluster primary ID."
                if snapshot.fire_incidents
                else "No fire incident records are available."
            ),
        )
    )
    if nearby_events:
        for incident, distance in nearby_events:
            metrics.append(
                _metric(
                    f"fire_event_distance_km:{incident.cluster_primary_id}",
                    f"ระยะถึงเหตุไฟไหม้ {incident.cluster_primary_id}",
                    distance,
                    "กม.",
                    ["fire"],
                    period_start=incident.reported_at.astimezone(
                        THAILAND_TIMEZONE
                    ).date(),
                    period_end=incident.reported_at.astimezone(
                        THAILAND_TIMEZONE
                    ).date(),
                    is_proxy=True,
                    warning=LOCATION_CONTEXT_WARNING,
                )
            )
    return metrics


def _hospital_context(
    listing: RealEstateListingRecord,
    organizations: list[HospitalOrganizationRecord],
) -> list[MetricEvidence]:
    if not organizations:
        return [
            _metric(
                "hospital_organizations_within_2km",
                "สถานพยาบาลในรัศมี 2 กม.",
                None,
                "แห่ง",
                ["hospital"],
                is_proxy=True,
                warning="No hospital organization records are available.",
            ),
            _metric(
                "hospital_nearest_distance_km",
                "ระยะถึงสถานพยาบาลที่ใกล้ที่สุด",
                None,
                "กม.",
                ["hospital"],
                is_proxy=True,
                warning="No hospital organization records are available.",
            ),
        ]

    distances = [
        (
            organization,
            haversine_km(
                listing.latitude,
                listing.longitude,
                organization.latitude,
                organization.longitude,
            ),
        )
        for organization in organizations
    ]
    nearest, nearest_distance = min(
        distances,
        key=lambda item: (item[1], item[0].hospital_code),
    )
    nearby_count = sum(
        distance <= BUSINESS_EVIDENCE_RADIUS_KM
        for _, distance in distances
    )
    return [
        _metric(
            "hospital_organizations_within_2km",
            "สถานพยาบาลในรัศมี 2 กม.",
            nearby_count,
            "แห่ง",
            ["hospital"],
            is_proxy=True,
            warning=HOSPITAL_PRIVACY_WARNING,
        ),
        _metric(
            "hospital_nearest_distance_km",
            f"ระยะถึงสถานพยาบาล {nearest.hospital_code}",
            nearest_distance,
            "กม.",
            ["hospital"],
            is_proxy=True,
            warning=HOSPITAL_PRIVACY_WARNING,
        ),
        _metric(
            "hospital_nearest_beds",
            f"จำนวนเตียงตามข้อมูลสถานพยาบาล {nearest.hospital_code}",
            nearest.beds,
            "เตียง",
            ["hospital"],
            is_proxy=True,
            warning=HOSPITAL_PRIVACY_WARNING,
        ),
    ]


def build_location_context(
    snapshot: IntegrationSnapshot,
) -> dict[str, CandidateBusinessEvidence]:
    context_by_listing = {}
    for listing in snapshot.listings:
        context_by_listing[listing.listing_id] = CandidateBusinessEvidence(
            listing_id=listing.listing_id,
            access=_traffic_context(listing, snapshot)
            + _telco_context(listing, snapshot),
            operating_context=_weather_context(listing, snapshot),
            risk=_fire_context(listing, snapshot)
            + _hospital_context(listing, snapshot.hospital_organizations),
        )
    return context_by_listing


def build_map_markers(
    snapshot: IntegrationSnapshot,
) -> list[IntegrationMapMarker]:
    markers = []

    def add_marker(
        service: ServiceName,
        feature_id: str,
        label: str,
        latitude: float,
        longitude: float,
        popup_details: list[tuple[str, str]],
    ) -> None:
        markers.append(
            IntegrationMapMarker(
                service=service,
                feature_id=feature_id,
                label=label,
                latitude=latitude,
                longitude=longitude,
                popup_details=popup_details,
            )
        )

    for listing in snapshot.listings:
        add_marker(
            "realestate",
            f"listing-{listing.listing_id}",
            listing.title,
            listing.latitude,
            listing.longitude,
            [
                ("รหัสทำเล", listing.listing_id),
                ("ที่อยู่", listing.address),
                ("ค่าเช่าต่อเดือน", f"{listing.rent_baht:,.0f} บาท"),
            ],
        )

    for company in snapshot.companies:
        add_marker(
            "labor",
            f"company-{company.company_id}",
            company.company_name_th,
            company.location.lat,
            company.location.lon,
            [
                ("ประเภทธุรกิจ", company.industry_th),
                ("จังหวัด", company.province_name_th),
            ],
        )

    for village in snapshot.villages:
        add_marker(
            "villages",
            f"village-{village.village_code}",
            village.name,
            village.latitude,
            village.longitude,
            [
                ("ตำบล / อำเภอ", f"{village.subdistrict} / {village.district}"),
                ("ประชากร", f"{village.population:,} คน"),
                ("ปีข้อมูล", str(village.data_year)),
            ],
        )

    for establishment in snapshot.registry_establishments:
        add_marker(
            "registry",
            f"establishment-{establishment.source_seq}",
            establishment.store_name,
            establishment.latitude,
            establishment.longitude,
            [
                ("ประเภทธุรกิจ", establishment.business_type_th),
                ("สถานะทะเบียน", establishment.status),
                ("ที่อยู่", establishment.address_th),
            ],
        )

    for sensor in snapshot.traffic_sensors:
        add_marker(
            "traffic",
            f"sensor-{sensor.sensor_id}",
            sensor.road_name_th,
            sensor.latitude,
            sensor.longitude,
            [
                ("รหัสจุดตรวจ", sensor.sensor_id),
                ("ทิศทาง", sensor.direction_th),
            ],
        )

    for tower in snapshot.telco_towers:
        add_marker(
            "telco",
            f"tower-{tower.tower_id}",
            tower.tower_id,
            tower.latitude,
            tower.longitude,
            [
                ("ผู้ให้บริการ", tower.operator),
                ("เทคโนโลยี", tower.technology),
            ],
        )

    for station in snapshot.weather_stations:
        add_marker(
            "weather",
            f"weather-station-{station.station_id}",
            station.station_name,
            station.latitude,
            station.longitude,
            [
                ("อำเภอ", station.district_th),
                (
                    "เซนเซอร์ PM2.5",
                    "มี" if station.has_pm25_sensor else "ไม่มี",
                ),
            ],
        )

    for station in snapshot.fire_stations:
        add_marker(
            "fire",
            f"fire-station-{station.station_id}",
            station.station_name,
            station.latitude,
            station.longitude,
            [
                ("รหัสสถานี", station.station_id),
                ("รถดับเพลิง", f"{station.fire_engines} คัน"),
            ],
        )

    incidents_by_cluster = {}
    for incident in sorted(
        snapshot.fire_incidents,
        key=lambda item: (
            item.cluster_primary_id,
            item.incident_id != item.cluster_primary_id,
            item.incident_id,
        ),
    ):
        incidents_by_cluster.setdefault(incident.cluster_primary_id, incident)
    for cluster_id, incident in incidents_by_cluster.items():
        reported_date = _local_timestamp(
            incident.reported_at,
            f"Fire incident {incident.incident_id}",
        ).date()
        add_marker(
            "fire",
            f"fire-incident-{cluster_id}",
            "เหตุเพลิงไหม้",
            incident.latitude,
            incident.longitude,
            [
                ("ประเภทเหตุ", incident.incident_type),
                ("วันที่", reported_date.isoformat()),
            ],
        )

    for hospital in snapshot.hospital_organizations:
        add_marker(
            "hospital",
            f"hospital-{hospital.hospital_code}",
            hospital.name,
            hospital.latitude,
            hospital.longitude,
            [
                ("ประเภทสถานพยาบาล", hospital.hospital_type),
                (
                    "จำนวนเตียง",
                    f"{hospital.beds:,} เตียง"
                    if hospital.beds is not None
                    else "ไม่ระบุ",
                ),
            ],
        )

    return sorted(
        markers,
        key=lambda marker: (marker.service, marker.feature_id),
    )
