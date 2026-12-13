from datetime import datetime

from django.db import models
from django.db.models import Max
from django.utils import timezone

from apps.fire.models import FireIncident, FireStation, FireSyncMeta
from apps.hospital.models import HospitalOrganization, HospitalSyncMeta
from apps.labor.models import LaborCompany, LaborSyncMeta, LaborWorker
from apps.pos.models import (
    PosCustomer,
    PosProduct,
    PosStore,
    PosSyncMeta,
    PosTransaction,
)
from apps.realestate.models import RealEstateChallengeMeta, RealEstateListing
from apps.registry.models import (
    RegistryEstablishment,
    RegistryHoliday,
    RegistrySyncMeta,
)
from apps.telco.models import TelcoFootfall, TelcoSyncMeta, TelcoTower
from apps.traffic.models import TrafficReading, TrafficSensor, TrafficSyncMeta
from apps.villages.models import Village, VillageSyncMeta
from apps.weather.models import WeatherDaily, WeatherStation, WeatherSyncMeta
from core.schemas import (
    Company,
    FireIncidentRecord,
    FireStationRecord,
    HospitalOrganizationRecord,
    Location,
    PosCustomerRecord,
    PosProductRecord,
    PosStoreRecord,
    PosTransactionRecord,
    RealEstateListingRecord,
    RegistryEstablishmentRecord,
    RegistryHolidayRecord,
    TelcoFootfallRecord,
    TelcoTowerRecord,
    TrafficReadingRecord,
    TrafficSensorRecord,
    VillageDataQuality,
    VillageIssue,
    VillageRecord,
    WeatherDailyRecord,
    WeatherStationRecord,
    Worker,
    WorkerHome,
)
from .analysis import (
    build_assignment_baseline,
    build_location_context,
    build_market_evidence,
)
from .schemas import (
    CandidateBusinessEvidence,
    IntegrationReport,
    IntegrationSnapshot,
    ServiceName,
    SourceStatus,
)


def _village_data_quality() -> VillageDataQuality | None:
    metadata = VillageSyncMeta.objects.order_by("-synced_at").first()
    if metadata is None:
        return None
    return VillageDataQuality(
        total_raw_villages=metadata.total_raw_villages,
        kept_villages=metadata.kept_villages,
        year_2568_count=metadata.year_2568_count,
        fallback_2567_villages=[
            VillageIssue.model_validate(item)
            for item in metadata.fallback_2567_villages
        ],
        dropped_villages=[
            VillageIssue.model_validate(item)
            for item in metadata.dropped_villages
        ],
    )


def _latest_sync(model: type[models.Model]) -> datetime | None:
    return model.objects.aggregate(synced_at=Max("synced_at"))["synced_at"]


def _build_source_status(
    service: ServiceName,
    record_counts: dict[str, int],
    synced_at: datetime | None,
    warning: str | None = None,
) -> SourceStatus:
    record_count = sum(record_counts.values())
    empty_tables = [name for name, count in record_counts.items() if count == 0]
    warnings = []

    if record_count == 0:
        status = "unavailable"
        warnings.append("No persisted records are available.")
    elif synced_at is None:
        status = "partial"
        warnings.append("Sync metadata is unavailable.")
    elif empty_tables:
        status = "partial"
        warnings.append(f"No records in: {', '.join(empty_tables)}.")
    else:
        status = "available"

    if warning:
        warnings.append(warning)

    return SourceStatus(
        service=service,
        status=status,
        record_count=record_count,
        synced_at=synced_at,
        warning=" ".join(warnings) or None,
    )


def get_source_status() -> list[SourceStatus]:
    return [
        _build_source_status(
            "realestate",
            {"listings": RealEstateListing.objects.count()},
            _latest_sync(RealEstateChallengeMeta),
        ),
        _build_source_status(
            "labor",
            {
                "companies": LaborCompany.objects.count(),
                "workers": LaborWorker.objects.count(),
            },
            _latest_sync(LaborSyncMeta),
        ),
        _build_source_status(
            "villages",
            {"villages": Village.objects.count()},
            _latest_sync(VillageSyncMeta),
        ),
        _build_source_status(
            "pos",
            {
                "stores": PosStore.objects.count(),
                "products": PosProduct.objects.count(),
                "customers": PosCustomer.objects.count(),
                "transactions": PosTransaction.objects.count(),
            },
            _latest_sync(PosSyncMeta),
        ),
        _build_source_status(
            "registry",
            {
                "establishments": RegistryEstablishment.objects.count(),
                "holidays": RegistryHoliday.objects.count(),
            },
            _latest_sync(RegistrySyncMeta),
        ),
        _build_source_status(
            "traffic",
            {
                "sensors": TrafficSensor.objects.count(),
                "readings": TrafficReading.objects.count(),
            },
            _latest_sync(TrafficSyncMeta),
        ),
        _build_source_status(
            "telco",
            {
                "towers": TelcoTower.objects.count(),
                "readings": TelcoFootfall.objects.count(),
            },
            _latest_sync(TelcoSyncMeta),
        ),
        _build_source_status(
            "weather",
            {
                "stations": WeatherStation.objects.count(),
                "daily readings": WeatherDaily.objects.count(),
            },
            _latest_sync(WeatherSyncMeta),
        ),
        _build_source_status(
            "fire",
            {
                "stations": FireStation.objects.count(),
                "incidents": FireIncident.objects.count(),
            },
            _latest_sync(FireSyncMeta),
        ),
        _build_source_status(
            "hospital",
            {"organizations": HospitalOrganization.objects.count()},
            _latest_sync(HospitalSyncMeta),
            warning="Patient and encounter records are intentionally excluded.",
        ),
    ]


def load_snapshot() -> IntegrationSnapshot:
    listings = [
        RealEstateListingRecord(
            listing_id=item.listing_id,
            title=item.title,
            rent_baht=item.rent_baht,
            area_sqm=item.area_sqm,
            floors=item.floors,
            width_m=item.width_m,
            parking_slots=item.parking_slots,
            parking_text=item.parking_text,
            available_from=item.available_from,
            address=item.address,
            latitude=item.latitude,
            longitude=item.longitude,
            map_url=item.map_url,
        )
        for item in RealEstateListing.objects.all()
    ]

    companies = []
    for item in LaborCompany.objects.prefetch_related("workers").all():
        workers = [
            Worker(
                worker_id=worker.worker_id,
                person_key=worker.person_key,
                sex=worker.sex,
                birth_year=worker.birth_year,
                education=worker.education,
                shift_start=worker.shift_start,
                monthly_salary=worker.monthly_salary,
                commute_mode=worker.commute_mode,
                home=WorkerHome(
                    lat=worker.home_lat,
                    lon=worker.home_lon,
                    province=worker.home_province,
                ),
                sample_weight=worker.sample_weight,
            )
            for worker in item.workers.all()
        ]
        companies.append(
            Company(
                company_id=item.company_id,
                registration_no=item.registration_no,
                company_name_th=item.company_name_th,
                industry_th=item.industry_th,
                tsic_section=item.tsic_section,
                province_name_th=item.province_name_th,
                location=Location(lat=item.latitude, lon=item.longitude),
                employees=item.employees,
                work_days=item.work_days,
                shifts=item.shifts,
                founded_date=item.founded_date,
                workers=workers,
            )
        )

    villages = [
        VillageRecord(
            village_code=item.village_code,
            name=item.name,
            moo=item.moo,
            subdistrict=item.subdistrict,
            district=item.district,
            latitude=item.latitude,
            longitude=item.longitude,
            households=item.households,
            population=item.population,
            avg_income_per_person=item.avg_income_per_person,
            low_income_households=item.low_income_households,
            reported_date=item.reported_date,
            data_year=item.data_year,
        )
        for item in Village.objects.all()
    ]

    pos_stores = [
        PosStoreRecord(
            store_code=item.store_code,
            store_name=item.store_name,
            store_type=item.store_type,
            province_code=item.province_code,
            size_sqm=item.size_sqm,
            open_date=item.open_date,
            registry_branch_no=item.registry_branch_no,
        )
        for item in PosStore.objects.all()
    ]
    pos_products = [
        PosProductRecord(
            sku=item.sku,
            product_name=item.product_name,
            category=item.category,
            unit_price=item.unit_price,
            unit_cost=item.unit_cost,
        )
        for item in PosProduct.objects.all()
    ]
    pos_customers = [
        PosCustomerRecord(
            customer_id=item.customer_id,
            gender=item.gender,
            birth_year=item.birth_year,
            province_code=item.province_code,
            signup_date=item.signup_date,
            member_tier=item.member_tier,
            monthly_income=item.monthly_income,
            village_code=item.village_code,
        )
        for item in PosCustomer.objects.all()
    ]
    pos_transactions = [
        PosTransactionRecord(
            txn_id=item.txn_id,
            txn_time=item.txn_time,
            store_code=item.store_code,
            customer_id=item.customer_id,
            channel=item.channel,
            payment_method=item.payment_method,
            basket_size=item.basket_size,
            total_amount=item.total_amount,
        )
        for item in PosTransaction.objects.all()
    ]

    registry_establishments = [
        RegistryEstablishmentRecord(
            source_seq=item.source_seq,
            registration_no=item.registration_no,
            branch_no=item.branch_no,
            entity_type=item.entity_type,
            owner_name=item.owner_name,
            store_name=item.store_name,
            tsic_code=item.tsic_code,
            business_type_th=item.business_type_th,
            address_th=item.address_th,
            district_th=item.district_th,
            subdistrict_th=item.subdistrict_th,
            province=item.province,
            latitude=item.latitude,
            longitude=item.longitude,
            registered_date=item.registered_date,
            status=item.status,
            dissolved_date=item.dissolved_date,
        )
        for item in RegistryEstablishment.objects.all()
    ]
    registry_holidays = [
        RegistryHolidayRecord(
            holiday_date=item.holiday_date,
            holiday_name=item.holiday_name,
            holiday_type=item.holiday_type,
        )
        for item in RegistryHoliday.objects.all()
    ]

    traffic_sensors = [
        TrafficSensorRecord(
            sensor_id=item.sensor_id,
            road_name_th=item.road_name_th,
            road_class=item.road_class,
            direction_th=item.direction_th,
            province_name_th=item.province_name_th,
            lanes=item.lanes,
            sensor_type=item.sensor_type,
            speed_limit_kmh=item.speed_limit_kmh,
            installed_date=item.installed_date,
            removed_date=item.removed_date,
            latitude=item.latitude,
            longitude=item.longitude,
        )
        for item in TrafficSensor.objects.all()
    ]
    traffic_readings = [
        TrafficReadingRecord(
            sensor_id=item.sensor.sensor_id,
            period_start=item.period_start,
            period_end=item.period_end,
            car_count=item.car_count,
            motorcycle_count=item.motorcycle_count,
            heavy_vehicle_count=item.heavy_vehicle_count,
            avg_speed_kmh=item.avg_speed_kmh,
        )
        for item in TrafficReading.objects.select_related("sensor").all()
    ]

    telco_towers = [
        TelcoTowerRecord(
            tower_id=item.tower_id,
            province_code=item.province_code,
            operator=item.operator,
            technology=item.technology,
            latitude=item.latitude,
            longitude=item.longitude,
            installed_date=item.installed_date,
        )
        for item in TelcoTower.objects.all()
    ]
    telco_readings = [
        TelcoFootfallRecord(
            tower_id=item.tower.tower_id,
            hour_start=item.hour_start,
            active_users=item.active_users,
        )
        for item in TelcoFootfall.objects.select_related("tower").all()
    ]

    weather_stations = [
        WeatherStationRecord(
            station_id=item.station_id,
            station_name=item.station_name,
            province_name_th=item.province_name_th,
            district_th=item.district_th,
            latitude=item.latitude,
            longitude=item.longitude,
            elevation_m=item.elevation_m,
            opened_date=item.opened_date,
            closed_date=item.closed_date,
            has_pm25_sensor=item.has_pm25_sensor,
        )
        for item in WeatherStation.objects.all()
    ]
    weather_daily = [
        WeatherDailyRecord(
            station_id=item.station.station_id,
            obs_date=item.obs_date,
            temp_max_c=item.temp_max_c,
            temp_min_c=item.temp_min_c,
            rainfall_mm=item.rainfall_mm,
            pm25_ugm3=item.pm25_ugm3,
        )
        for item in WeatherDaily.objects.select_related("station").all()
    ]

    fire_stations = [
        FireStationRecord(
            station_id=item.station_id,
            province_code=item.province_code,
            station_name=item.station_name,
            province_name_th=item.province_name_th,
            latitude=item.latitude,
            longitude=item.longitude,
            fire_engines=item.fire_engines,
        )
        for item in FireStation.objects.all()
    ]
    fire_incidents = [
        FireIncidentRecord(
            incident_id=item.incident_id,
            reported_at=item.reported_at,
            report_channel=item.report_channel,
            latitude=item.latitude,
            longitude=item.longitude,
            coords_swapped=item.coords_swapped,
            province_name_th=item.province_name_th,
            incident_type=item.incident_type,
            cause=item.cause,
            station_id=item.station.station_id,
            response_minutes=item.response_minutes,
            duration_minutes=item.duration_minutes,
            injuries=item.injuries,
            deaths=item.deaths,
            damage_baht=item.damage_baht,
            cluster_primary_id=item.cluster_primary_id,
            is_duplicate_report=item.is_duplicate_report,
        )
        for item in FireIncident.objects.select_related("station").all()
    ]

    hospital_organizations = [
        HospitalOrganizationRecord(
            hospital_code=item.hospital_code,
            province_code=item.province_code,
            name=item.name,
            hospital_type=item.hospital_type,
            province=item.province,
            latitude=item.latitude,
            longitude=item.longitude,
            beds=item.beds,
        )
        for item in HospitalOrganization.objects.all()
    ]

    return IntegrationSnapshot(
        listings=listings,
        companies=companies,
        villages=villages,
        village_data_quality=_village_data_quality(),
        pos_stores=pos_stores,
        pos_products=pos_products,
        pos_customers=pos_customers,
        pos_transactions=pos_transactions,
        registry_establishments=registry_establishments,
        registry_holidays=registry_holidays,
        traffic_sensors=traffic_sensors,
        traffic_readings=traffic_readings,
        telco_towers=telco_towers,
        telco_readings=telco_readings,
        weather_stations=weather_stations,
        weather_daily=weather_daily,
        fire_stations=fire_stations,
        fire_incidents=fire_incidents,
        hospital_organizations=hospital_organizations,
        source_status=get_source_status(),
    )


def build_integration_report(
    snapshot: IntegrationSnapshot,
) -> IntegrationReport:
    baseline = build_assignment_baseline(snapshot)
    market_evidence = build_market_evidence(snapshot)
    location_context = build_location_context(snapshot)
    business_evidence = [
        CandidateBusinessEvidence(
            listing_id=item.listing.listing_id,
            demand=market_evidence[item.listing.listing_id].demand,
            competition=market_evidence[item.listing.listing_id].competition,
            premises=market_evidence[item.listing.listing_id].premises,
            business_classifications=market_evidence[
                item.listing.listing_id
            ].business_classifications,
            access=location_context[item.listing.listing_id].access,
            operating_context=location_context[
                item.listing.listing_id
            ].operating_context,
            risk=location_context[item.listing.listing_id].risk,
        )
        for item in baseline
    ]
    warnings = list(
        dict.fromkeys(
            [
                status.warning
                for status in snapshot.source_status
                if status.warning
            ]
            + [
                warning
                for item in baseline
                for warning in item.warnings
            ]
        )
    )

    return IntegrationReport(
        generated_at=timezone.now(),
        baseline=baseline,
        business_evidence=business_evidence,
        source_status=snapshot.source_status,
        warnings=warnings,
    )
