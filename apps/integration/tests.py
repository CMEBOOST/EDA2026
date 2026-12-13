from contextlib import ExitStack
from datetime import date, datetime, timezone
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.urls import resolve, reverse

from apps.fire.models import FireIncident, FireStation, FireSyncMeta
from apps.hospital.models import (
    HospitalEncounter,
    HospitalOrganization,
    HospitalPatient,
    HospitalSyncMeta,
)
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


class IntegrationRoutingTests(SimpleTestCase):
    def test_integration_route_resolves_without_replacing_root(self):
        self.assertEqual(reverse("integration"), "/integration/")
        self.assertEqual(resolve("/integration/").url_name, "integration")
        self.assertEqual(resolve("/").url_name, "realestate")

    def test_integration_page_renders_the_analysis(self):
        from apps.integration.schemas import IntegrationSnapshot

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=IntegrationSnapshot(),
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)


class IntegrationSchemaTests(SimpleTestCase):
    def test_report_has_separate_empty_analysis_tracks(self):
        from apps.integration.schemas import IntegrationReport

        report = IntegrationReport(generated_at=datetime.now(timezone.utc))

        self.assertEqual(report.baseline, [])
        self.assertEqual(report.business_evidence, [])
        self.assertEqual(report.source_status, [])


class SnapshotLoaderTests(TestCase):
    synced_at = datetime(2025, 1, 1, tzinfo=timezone.utc)

    @classmethod
    def setUpTestData(cls):
        RealEstateListing.objects.create(
            listing_id="listing-1",
            title="Test listing",
            rent_baht=25000,
            area_sqm=100,
            address="Test address",
            latitude=15.2,
            longitude=104.8,
        )
        cls._sync(RealEstateChallengeMeta.objects.create(total_listings=1))

        company = LaborCompany.objects.create(
            company_id=1,
            company_name_th="Test employer",
            industry_th="Retail",
            tsic_section="G",
            province_name_th="อุบลราชธานี",
            latitude=15.2,
            longitude=104.8,
            employees=1,
            work_days="จันทร์-ศุกร์",
            founded_date="2020",
        )
        LaborWorker.objects.create(
            worker_id=1,
            company=company,
            person_key="synthetic-person",
            sex="ไม่ระบุ",
            birth_year=1990,
            education="ปริญญาตรี",
            shift_start="09:00",
            monthly_salary=35000,
            commute_mode="รถยนต์",
            home_lat=15.3,
            home_lon=104.9,
            home_province="อุบลราชธานี",
            sample_weight=1.5,
        )
        cls._sync(
            LaborSyncMeta.objects.create(
                province="อุบลราชธานี",
                total_companies=1,
                total_sampled_workers=1,
            )
        )

        Village.objects.create(
            village_code="34010401",
            province="อุบลราชธานี",
            name="Test village",
            moo=1,
            subdistrict="Test subdistrict",
            district="Test district",
            latitude=15.2,
            longitude=104.8,
            households=10,
            population=30,
            avg_income_per_person=100000,
            low_income_households=0,
            reported_date="01/01/2568",
            data_year=2568,
        )
        cls._sync(
            VillageSyncMeta.objects.create(
                province="อุบลราชธานี",
                total_raw_villages=2,
                kept_villages=1,
                year_2568_count=0,
                fallback_2567_villages=[
                    {
                        "village_code": "34010401",
                        "name": "Test village",
                        "reason": "Incomplete 2568 source row.",
                    }
                ],
                dropped_villages=[
                    {
                        "village_code": "34010402",
                        "name": "Dropped village",
                        "reason": "Incomplete in both source years.",
                    }
                ],
            )
        )

        PosStore.objects.create(
            store_code="store-1",
            store_name="Test store",
            store_type="premium",
            province_code="34",
            size_sqm=100,
            open_date="2025-01-01",
        )
        PosProduct.objects.create(
            sku="sku-1",
            product_name="Test product",
            category="food",
            unit_price=100,
            unit_cost=50,
        )
        PosCustomer.objects.create(
            customer_id="customer-1",
            gender="unknown",
            birth_year=1990,
            province_code="34",
            signup_date="2025-01-01",
            member_tier="regular",
            monthly_income=35000,
        )
        PosTransaction.objects.create(
            txn_id=1,
            txn_time=cls.synced_at,
            store_code="store-1",
            customer_id="customer-1",
            channel="in_store",
            payment_method="cash",
            basket_size=1,
            total_amount=100,
        )
        cls._sync(PosSyncMeta.objects.create())

        RegistryEstablishment.objects.create(
            source_seq=1,
            registration_no="1234567890123",
            branch_no="00001",
            entity_type="นิติบุคคล",
            store_name="Test registered store",
            tsic_code="47111",
            business_type_th="Test business",
            address_th="Test address",
            province="อุบลราชธานี",
            latitude=15.2,
            longitude=104.8,
            registered_date=date(2020, 1, 1),
            status="ยังดำเนินกิจการ",
        )
        RegistryHoliday.objects.create(
            holiday_date=date(2025, 1, 1),
            holiday_name="Test holiday",
            holiday_type="national",
        )
        cls._sync(
            RegistrySyncMeta.objects.create(
                province="อุบลราชธานี",
                holiday_year=2025,
            )
        )

        sensor = TrafficSensor.objects.create(
            sensor_id="sensor-1",
            road_name_th="Test road",
            road_class="urban",
            direction_th="north",
            province_name_th="อุบลราชธานี",
            lanes=2,
            sensor_type="loop",
            installed_date=date(2020, 1, 1),
            latitude=15.2,
            longitude=104.8,
        )
        TrafficReading.objects.create(
            sensor=sensor,
            period_start=cls.synced_at,
            period_end=datetime(2025, 1, 1, 1, tzinfo=timezone.utc),
            car_count=1,
            motorcycle_count=2,
            heavy_vehicle_count=0,
            avg_speed_kmh=30,
        )
        cls._sync(
            TrafficSyncMeta.objects.create(
                province="อุบลราชธานี",
                year=2025,
                sensor_count=1,
                reading_count=1,
            )
        )

        tower = TelcoTower.objects.create(
            tower_id="CT3401",
            province_code="34",
            operator="Test operator",
            technology="5G",
            latitude=15.2,
            longitude=104.8,
            installed_date=date(2020, 1, 1),
        )
        TelcoFootfall.objects.create(
            tower=tower,
            hour_start=cls.synced_at,
            active_users=None,
        )
        cls._sync(
            TelcoSyncMeta.objects.create(
                province_code="34",
                year=2025,
                tower_count=1,
                reading_count=1,
            )
        )

        station = WeatherStation.objects.create(
            station_id="weather-1",
            station_name="Test weather station",
            province_name_th="อุบลราชธานี",
            district_th="Test district",
            latitude=15.2,
            longitude=104.8,
            opened_date=date(2020, 1, 1),
        )
        WeatherDaily.objects.create(
            station=station,
            obs_date=date(2025, 1, 1),
            temp_max_c=30,
            temp_min_c=20,
            rainfall_mm=None,
            pm25_ugm3=None,
        )
        cls._sync(
            WeatherSyncMeta.objects.create(
                province="อุบลราชธานี",
                year=2025,
                station_count=1,
                daily_count=1,
            )
        )

        fire_station = FireStation.objects.create(
            station_id="FS3401",
            province_code="34",
            station_name="Test fire station",
            province_name_th="อุบลราชธานี",
            latitude=15.2,
            longitude=104.8,
            fire_engines=1,
        )
        FireIncident.objects.create(
            station=fire_station,
            incident_id=1,
            reported_at=cls.synced_at,
            report_channel="phone",
            latitude=15.2,
            longitude=104.8,
            province_name_th="อุบลราชธานี",
            incident_type="building",
            cause="unknown",
            duration_minutes=10,
            injuries=0,
            deaths=0,
            damage_baht=0,
            cluster_primary_id=1,
        )
        cls._sync(
            FireSyncMeta.objects.create(
                province="อุบลราชธานี",
                year=2025,
                station_count=1,
                incident_count=1,
                unique_event_count=1,
            )
        )

        hospital = HospitalOrganization.objects.create(
            hospital_code="34001",
            province_code="34",
            name="Test hospital",
            hospital_type="hospital",
            province="อุบลราชธานี",
            latitude=15.2,
            longitude=104.8,
            beds=10,
        )
        patient = HospitalPatient.objects.create(
            organization=hospital,
            patient_id="synthetic-patient",
            hn="SYNTHETIC-HN",
            person_key="synthetic-person",
        )
        HospitalEncounter.objects.create(
            organization=hospital,
            patient=patient,
            encounter_id="synthetic-encounter",
            encounter_class="AMB",
            status="finished",
            start_time=cls.synced_at,
        )
        cls._sync(
            HospitalSyncMeta.objects.create(
                province="อุบลราชธานี",
                year=2025,
                org_count=1,
                patient_count=1,
                encounter_count=1,
            )
        )

    @classmethod
    def _sync(cls, metadata):
        metadata.__class__.objects.filter(pk=metadata.pk).update(
            synced_at=cls.synced_at
        )

    def test_snapshot_loads_all_sources_and_reports_counts_and_sync_time(self):
        from apps.integration.services import load_snapshot

        snapshot = load_snapshot()
        statuses = {status.service: status for status in snapshot.source_status}

        self.assertEqual(len(snapshot.listings), 1)
        self.assertEqual(len(snapshot.companies), 1)
        self.assertEqual(len(snapshot.companies[0].workers), 1)
        self.assertEqual(len(snapshot.villages), 1)
        self.assertEqual(
            snapshot.village_data_quality.fallback_2567_villages[0].village_code,
            "34010401",
        )
        self.assertEqual(
            snapshot.village_data_quality.dropped_villages[0].village_code,
            "34010402",
        )
        self.assertEqual(len(snapshot.pos_stores), 1)
        self.assertEqual(len(snapshot.pos_products), 1)
        self.assertEqual(len(snapshot.pos_customers), 1)
        self.assertEqual(len(snapshot.pos_transactions), 1)
        self.assertEqual(len(snapshot.registry_establishments), 1)
        self.assertEqual(len(snapshot.registry_holidays), 1)
        self.assertEqual(len(snapshot.traffic_sensors), 1)
        self.assertEqual(len(snapshot.traffic_readings), 1)
        self.assertEqual(len(snapshot.telco_towers), 1)
        self.assertIsNone(snapshot.telco_readings[0].active_users)
        self.assertEqual(len(snapshot.weather_stations), 1)
        self.assertEqual(len(snapshot.weather_daily), 1)
        self.assertEqual(len(snapshot.fire_stations), 1)
        self.assertEqual(len(snapshot.fire_incidents), 1)
        self.assertEqual(len(snapshot.hospital_organizations), 1)

        expected_counts = {
            "realestate": 1,
            "labor": 2,
            "villages": 1,
            "pos": 4,
            "registry": 2,
            "traffic": 2,
            "telco": 2,
            "weather": 2,
            "fire": 2,
            "hospital": 1,
        }
        self.assertEqual(
            {service: status.record_count for service, status in statuses.items()},
            expected_counts,
        )
        self.assertTrue(all(status.status == "available" for status in statuses.values()))
        self.assertTrue(
            all(status.synced_at == self.synced_at for status in statuses.values())
        )

    def test_source_without_rows_or_sync_metadata_is_unavailable(self):
        from apps.integration.services import get_source_status

        RealEstateListing.objects.all().delete()
        RealEstateChallengeMeta.objects.all().delete()

        status = {
            item.service: item for item in get_source_status()
        }["realestate"]

        self.assertEqual(status.status, "unavailable")
        self.assertEqual(status.record_count, 0)
        self.assertIsNone(status.synced_at)

    def test_snapshot_does_not_call_service_getters_or_http_client(self):
        from apps.integration.services import load_snapshot

        getter_targets = (
            "apps.realestate.services.get_realestate_challenge",
            "apps.realestate.services.get_realestate_listings",
            "apps.labor.services.get_labor_companies",
            "apps.villages.services.get_villages_report",
            "apps.pos.services.get_pos_ubon_data",
            "apps.registry.services.get_registry_ubon_data",
            "apps.traffic.services.get_traffic_ubon_data",
            "apps.telco.services.get_telco_ubon_data",
            "apps.weather.services.get_weather_ubon_data",
            "apps.fire.services.get_fire_ubon_data",
            "apps.hospital.services.get_hospital_ubon_data",
        )
        with ExitStack() as stack:
            getters = [
                stack.enter_context(patch(target)) for target in getter_targets
            ]
            http_get = stack.enter_context(
                patch("core.http_client.http_client.get")
            )
            load_snapshot()

        for getter in getters:
            getter.assert_not_called()
        http_get.assert_not_called()


class AssignmentBaselineTests(SimpleTestCase):
    def _listing(self, listing_id="listing-1", latitude=15.0, longitude=104.0):
        from core.schemas import RealEstateListingRecord

        return RealEstateListingRecord(
            listing_id=listing_id,
            title="Test listing",
            rent_baht=25000,
            area_sqm=100,
            address="Test address",
            latitude=latitude,
            longitude=longitude,
        )

    def _worker(
        self,
        worker_id=1,
        monthly_salary=35000,
        sample_weight=1.0,
        home_lat=15.0,
        home_lon=104.0,
    ):
        from core.schemas import Worker, WorkerHome

        return Worker(
            worker_id=worker_id,
            person_key=f"synthetic-{worker_id}",
            sex="ไม่ระบุ",
            birth_year=1990,
            education="ปริญญาตรี",
            shift_start="09:00",
            monthly_salary=monthly_salary,
            commute_mode="รถยนต์",
            home=WorkerHome(
                lat=home_lat,
                lon=home_lon,
                province="อุบลราชธานี",
            ),
            sample_weight=sample_weight,
        )

    def _company(self, company_id=1, latitude=15.0, longitude=104.0, workers=None):
        from core.schemas import Company, Location

        return Company(
            company_id=company_id,
            company_name_th=f"Test employer {company_id}",
            industry_th="Retail",
            tsic_section="G",
            province_name_th="อุบลราชธานี",
            location=Location(lat=latitude, lon=longitude),
            employees=len(workers or []),
            work_days="จันทร์-ศุกร์",
            shifts=[],
            founded_date="2020",
            workers=workers or [],
        )

    def _village(
        self,
        village_code,
        income,
        population=10,
        data_year=2568,
        latitude=15.0,
        longitude=104.0,
    ):
        from core.schemas import VillageRecord

        return VillageRecord(
            village_code=village_code,
            name=f"Test village {village_code}",
            moo=1,
            subdistrict="Test subdistrict",
            district="Test district",
            latitude=latitude,
            longitude=longitude,
            households=5,
            population=population,
            avg_income_per_person=income,
            low_income_households=0,
            reported_date="01/01/2568",
            data_year=data_year,
        )

    def _snapshot(self, listings, companies=None, villages=None, quality=None):
        from apps.integration.schemas import IntegrationSnapshot

        return IntegrationSnapshot(
            listings=listings,
            companies=companies or [],
            villages=villages or [],
            village_data_quality=quality,
        )

    def _baseline(self, snapshot):
        from apps.integration.analysis import build_assignment_baseline

        return build_assignment_baseline(snapshot)

    def test_haversine_returns_distance_in_kilometers(self):
        from apps.integration.analysis import haversine_km

        self.assertAlmostEqual(haversine_km(0, 0, 0, 1), 111.195, places=2)

    def test_includes_a_company_at_the_exact_two_kilometer_boundary(self):
        listing = self._listing()
        company = self._company(
            workers=[self._worker(sample_weight=2.5)]
        )
        snapshot = self._snapshot([listing], [company])

        with patch("apps.integration.analysis.haversine_km", return_value=2.0):
            baseline = self._baseline(snapshot)

        self.assertEqual(baseline[0].target_workers_estimate, 2.5)

    def test_salary_threshold_is_inclusive_and_uses_sample_weight(self):
        company = self._company(
            workers=[
                self._worker(
                    worker_id=1,
                    monthly_salary=35000,
                    sample_weight=2.5,
                    home_lat=15.1,
                    home_lon=104.1,
                ),
                self._worker(
                    worker_id=2,
                    monthly_salary=34999,
                    sample_weight=100,
                ),
            ]
        )

        baseline = self._baseline(self._snapshot([self._listing()], [company]))

        self.assertEqual(baseline[0].target_worker_sample_count, 1)
        self.assertEqual(baseline[0].target_workers_estimate, 2.5)

    def test_workplace_distance_is_used_instead_of_worker_home(self):
        company = self._company(
            latitude=15.1,
            workers=[self._worker(home_lat=15.0, home_lon=104.0)],
        )

        baseline = self._baseline(self._snapshot([self._listing()], [company]))

        self.assertEqual(baseline[0].target_workers_estimate, 0)
        self.assertEqual(baseline[0].companies, [])

    def test_duplicate_companies_and_villages_contribute_only_once(self):
        company = self._company(
            workers=[self._worker(sample_weight=1.5)]
        )
        village = self._village("34010401", income=100000, population=50)

        baseline = self._baseline(
            self._snapshot(
                [self._listing()],
                [company, company.model_copy(deep=True)],
                [village, village.model_copy(deep=True)],
            )
        )

        self.assertEqual(baseline[0].target_workers_estimate, 1.5)
        self.assertEqual(baseline[0].target_village_population, 50)
        self.assertEqual(len(baseline[0].companies), 1)
        self.assertEqual(len(baseline[0].villages), 1)

    def test_village_income_threshold_and_fallback_quality_are_preserved(self):
        from core.schemas import VillageDataQuality, VillageIssue

        quality = VillageDataQuality(
            total_raw_villages=3,
            kept_villages=2,
            year_2568_count=1,
            fallback_2567_villages=[
                VillageIssue(
                    village_code="fallback-1",
                    name="Fallback village",
                    reason="2568 income fields were incomplete.",
                )
            ],
            dropped_villages=[
                VillageIssue(
                    village_code="dropped-1",
                    name="Dropped village",
                    reason="Both source years were incomplete.",
                )
            ],
        )
        baseline = self._baseline(
            self._snapshot(
                [self._listing()],
                villages=[
                    self._village("fallback-1", income=100000, population=25, data_year=2567),
                    self._village("below-threshold", income=99999, population=80),
                ],
                quality=quality,
            )
        )

        self.assertEqual(baseline[0].target_village_population, 25)
        self.assertEqual(baseline[0].villages[0].data_year, 2567)
        self.assertTrue(any("fallback-1" in warning for warning in baseline[0].warnings))
        self.assertTrue(any("dropped-1" in warning for warning in baseline[0].warnings))
        self.assertFalse(any("below-threshold" in warning for warning in baseline[0].warnings))

    def test_incomplete_village_from_both_years_is_excluded_and_reported(self):
        from core.schemas import VillageDataQuality, VillageIssue

        quality = VillageDataQuality(
            total_raw_villages=1,
            kept_villages=0,
            year_2568_count=0,
            dropped_villages=[
                VillageIssue(
                    village_code="incomplete",
                    name="Incomplete village",
                    reason="Income fields are missing in both years.",
                )
            ],
        )
        baseline = self._baseline(
            self._snapshot([self._listing()], quality=quality)
        )

        self.assertEqual(baseline[0].target_village_population, 0)
        self.assertTrue(any("incomplete" in warning for warning in baseline[0].warnings))

    def test_results_sort_by_population_then_listing_id(self):
        baseline = self._baseline(
            self._snapshot(
                [self._listing("B"), self._listing("A")],
                villages=[self._village("34010401", income=100000, population=50)],
            )
        )

        self.assertEqual(
            [item.listing.listing_id for item in baseline],
            ["A", "B"],
        )


class MarketEvidenceTests(SimpleTestCase):
    def _listing(
        self,
        listing_id="listing-1",
        rent_baht=25000,
        area_sqm=100,
        parking_slots=2,
    ):
        from core.schemas import RealEstateListingRecord

        return RealEstateListingRecord(
            listing_id=listing_id,
            title=f"Test listing {listing_id}",
            rent_baht=rent_baht,
            area_sqm=area_sqm,
            parking_slots=parking_slots,
            address="Test address",
            latitude=15.0,
            longitude=104.0,
        )

    def _snapshot(
        self,
        listings=None,
        stores=None,
        products=None,
        customers=None,
        transactions=None,
        villages=None,
        establishments=None,
        holidays=None,
    ):
        from apps.integration.schemas import IntegrationSnapshot, SourceStatus

        return IntegrationSnapshot(
            listings=listings or [self._listing()],
            pos_stores=stores or [],
            pos_products=products or [],
            pos_customers=customers or [],
            pos_transactions=transactions or [],
            villages=villages or [],
            registry_establishments=establishments or [],
            registry_holidays=holidays or [],
            source_status=[
                SourceStatus(
                    service="realestate",
                    status="available",
                    record_count=len(listings or [self._listing()]),
                ),
                SourceStatus(
                    service="pos",
                    status=(
                        "available"
                        if stores or products or customers or transactions
                        else "unavailable"
                    ),
                    record_count=len(stores or [])
                    + len(products or [])
                    + len(customers or [])
                    + len(transactions or []),
                ),
                SourceStatus(
                    service="registry",
                    status="available" if establishments or holidays else "unavailable",
                    record_count=len(establishments or []) + len(holidays or []),
                ),
            ],
        )

    def _establishment(
        self,
        source_seq,
        tsic_code,
        business_type_th,
        status="ยังดำเนินกิจการ",
        latitude=15.0,
        longitude=104.0,
    ):
        from core.schemas import RegistryEstablishmentRecord

        return RegistryEstablishmentRecord(
            source_seq=source_seq,
            registration_no=f"{source_seq:013d}",
            branch_no=f"{source_seq:05d}",
            entity_type="นิติบุคคล",
            store_name=f"Test business {source_seq}",
            tsic_code=tsic_code,
            business_type_th=business_type_th,
            address_th="Test address",
            province="อุบลราชธานี",
            latitude=latitude,
            longitude=longitude,
            registered_date=date(2020, 1, 1),
            status=status,
            dissolved_date=date(2024, 1, 1) if status == "เลิกกิจการ" else None,
        )

    def _metric(self, evidence, key):
        metrics = evidence.demand + evidence.premises + evidence.competition
        return next(metric for metric in metrics if metric.key == key)

    def _build(self, snapshot):
        from apps.integration.analysis import build_market_evidence

        return build_market_evidence(snapshot)

    def test_pos_uses_local_2025_data_and_does_not_infer_category_sales(self):
        from core.schemas import (
            PosProductRecord,
            PosStoreRecord,
            PosTransactionRecord,
        )

        store = PosStoreRecord(
            store_code="store-1",
            store_name="Test store",
            store_type="premium",
            province_code="34",
            size_sqm=100,
            open_date="2020-01-01",
        )
        products = [
            PosProductRecord(
                sku=f"sku-{index}",
                product_name=f"Catalog item {index}",
                category="imported-food",
                unit_price=100,
                unit_cost=50,
            )
            for index in range(2)
        ]
        transactions = [
            PosTransactionRecord(
                txn_id=1,
                txn_time=datetime(2024, 12, 31, 17, tzinfo=timezone.utc),
                store_code="store-1",
                customer_id=None,
                channel="in_store",
                payment_method="cash",
                basket_size=1,
                total_amount=100,
            ),
            PosTransactionRecord(
                txn_id=2,
                txn_time=datetime(2025, 12, 31, 16, 59, tzinfo=timezone.utc),
                store_code="store-1",
                customer_id="customer-1",
                channel="in_store",
                payment_method="cash",
                basket_size=2,
                total_amount=200,
            ),
            PosTransactionRecord(
                txn_id=3,
                txn_time=datetime(2025, 12, 31, 17, tzinfo=timezone.utc),
                store_code="store-1",
                customer_id="customer-2",
                channel="in_store",
                payment_method="cash",
                basket_size=3,
                total_amount=300,
            ),
        ]
        evidence = self._build(
            self._snapshot(
                stores=[store],
                products=products,
                transactions=transactions,
            )
        )["listing-1"]

        txn_count = self._metric(evidence, "pos_transaction_count_2025")
        gross_sales = self._metric(evidence, "pos_gross_sales_baht_2025")
        missing_customer = self._metric(
            evidence,
            "pos_transactions_without_customer_id_2025",
        )
        catalog_count = self._metric(
            evidence,
            "catalog_products_category:imported-food",
        )

        self.assertEqual(txn_count.value, 2)
        self.assertEqual(txn_count.period_start, date(2025, 1, 1))
        self.assertEqual(txn_count.period_end, date(2025, 12, 31))
        self.assertEqual(gross_sales.value, 300)
        self.assertEqual(missing_customer.value, 1)
        self.assertEqual(catalog_count.value, 2)
        self.assertTrue(catalog_count.warning)
        self.assertFalse(any("sales_by_category" in metric.key for metric in evidence.demand))

    def test_pos_member_evidence_never_exposes_village_counts(self):
        from core.schemas import PosCustomerRecord, VillageRecord

        customers = [
            PosCustomerRecord(
                customer_id=f"small-{index}",
                gender="unknown",
                birth_year=1990,
                province_code="34",
                signup_date="2025-01-01",
                member_tier="small-tier",
                monthly_income=30000,
                village_code="34010401",
            )
            for index in range(9)
        ] + [
            PosCustomerRecord(
                customer_id=f"large-{index}",
                gender="unknown",
                birth_year=1990,
                province_code="34",
                signup_date="2025-01-01",
                member_tier="large-tier",
                monthly_income=30000,
                village_code="34010402",
            )
            for index in range(10)
        ]
        villages = [
            VillageRecord(
                village_code=code,
                name=f"Test village {code}",
                moo=1,
                subdistrict="Test subdistrict",
                district="Test district",
                latitude=15.0,
                longitude=104.0,
                households=10,
                population=30,
                avg_income_per_person=50000,
                low_income_households=0,
                reported_date="01/01/2568",
                data_year=2568,
            )
            for code in ("34010401", "34010402")
        ]
        evidence = self._build(
            self._snapshot(customers=customers, villages=villages)
        )["listing-1"]

        self.assertFalse(
            any(
                metric.key.startswith("pos_members_village:")
                for metric in evidence.demand
            )
        )
        self.assertEqual(
            self._metric(evidence, "pos_members_tier:large-tier").value,
            10,
        )
        suppressed = self._metric(evidence, "pos_member_groups_suppressed")
        self.assertIsNone(suppressed.value)
        self.assertTrue(suppressed.suppressed)
        self.assertNotIn(
            "pos_members_tier:small-tier",
            [metric.key for metric in evidence.demand],
        )

    def test_registry_mapping_separates_categories_and_closed_businesses(self):
        establishments = [
            self._establishment(1, "47111", "ร้านค้าปลีกอาหาร"),
            self._establishment(2, "47213", "ร้านเบเกอรี่"),
            self._establishment(3, "56101", "ร้านกาแฟ"),
            self._establishment(4, "99999", "กิจการอื่น"),
            self._establishment(5, "47111", "ร้านค้าปลีกเดิม", status="เลิกกิจการ"),
            self._establishment(6, "99998", "ร้านอาหารตามสั่ง"),
        ]
        evidence = self._build(
            self._snapshot(establishments=establishments)
        )["listing-1"]

        classifications = {
            item.source_seq: item for item in evidence.business_classifications
        }

        self.assertEqual(classifications[1].category, "direct_competitor")
        self.assertEqual(classifications[2].category, "substitute")
        self.assertEqual(classifications[3].category, "complement")
        self.assertEqual(classifications[4].category, "other")
        self.assertEqual(classifications[6].category, "complement")
        self.assertIn("Business description", classifications[6].basis)
        self.assertFalse(classifications[5].is_active)
        self.assertEqual(
            self._metric(
                evidence,
                "registry_active_direct_competitor_within_2km",
            ).value,
            1,
        )
        self.assertEqual(
            self._metric(evidence, "registry_closed_within_2km").value,
            1,
        )
        self.assertTrue(classifications[1].basis)

    def test_each_listing_receives_its_own_premises_metrics(self):
        listings = [
            self._listing("listing-a", rent_baht=20000, area_sqm=80, parking_slots=1),
            self._listing("listing-b", rent_baht=40000, area_sqm=120, parking_slots=4),
        ]
        evidence = self._build(self._snapshot(listings=listings))

        self.assertEqual(
            self._metric(evidence["listing-a"], "listing_rent_baht").value,
            20000,
        )
        self.assertEqual(
            self._metric(evidence["listing-a"], "listing_area_sqm").value,
            80,
        )
        self.assertEqual(
            self._metric(evidence["listing-a"], "listing_parking_slots").value,
            1,
        )
        self.assertEqual(
            self._metric(evidence["listing-b"], "listing_rent_baht").value,
            40000,
        )
        self.assertEqual(
            self._metric(evidence["listing-b"], "listing_area_sqm").value,
            120,
        )
        self.assertEqual(
            self._metric(evidence["listing-b"], "listing_parking_slots").value,
            4,
        )


class LocationContextTests(SimpleTestCase):
    def _listing(self):
        from core.schemas import RealEstateListingRecord

        return RealEstateListingRecord(
            listing_id="listing-1",
            title="Test listing",
            rent_baht=25000,
            area_sqm=100,
            address="Test address",
            latitude=15.0,
            longitude=104.0,
        )

    def _snapshot(self, **data):
        from apps.integration.schemas import IntegrationSnapshot, SourceStatus

        services = {
            "traffic": ("traffic_sensors", "traffic_readings"),
            "telco": ("telco_towers", "telco_readings"),
            "weather": ("weather_stations", "weather_daily"),
            "fire": ("fire_stations", "fire_incidents"),
            "hospital": ("hospital_organizations",),
        }
        source_status = []
        for service, fields in services.items():
            count = sum(len(data.get(field, [])) for field in fields)
            source_status.append(
                SourceStatus(
                    service=service,
                    status="available" if count else "unavailable",
                    record_count=count,
                )
            )
        return IntegrationSnapshot(
            listings=[self._listing()],
            source_status=source_status,
            **data,
        )

    def _metric(self, evidence, key):
        metrics = evidence.access + evidence.operating_context + evidence.risk
        return next(metric for metric in metrics if metric.key == key)

    def _build(self, snapshot):
        from apps.integration.analysis import build_location_context

        return build_location_context(snapshot)

    def test_hourly_readings_use_thailand_local_date_and_hour(self):
        from core.schemas import (
            TelcoFootfallRecord,
            TelcoTowerRecord,
            TrafficReadingRecord,
            TrafficSensorRecord,
        )

        sensor = TrafficSensorRecord(
            sensor_id="sensor-1",
            road_name_th="Test road",
            road_class="urban",
            direction_th="north",
            province_name_th="อุบลราชธานี",
            lanes=2,
            sensor_type="loop",
            installed_date=date(2020, 1, 1),
            latitude=15.0,
            longitude=104.0,
        )
        tower = TelcoTowerRecord(
            tower_id="CT3401",
            province_code="34",
            operator="Test operator",
            technology="5G",
            latitude=15.0,
            longitude=104.0,
            installed_date=date(2020, 1, 1),
        )
        utc_readings = [
            datetime(2025, 12, 31, 16, tzinfo=timezone.utc),
            datetime(2025, 12, 31, 17, tzinfo=timezone.utc),
        ]
        snapshot = self._snapshot(
            traffic_sensors=[sensor],
            traffic_readings=[
                TrafficReadingRecord(
                    sensor_id="sensor-1",
                    period_start=timestamp,
                    period_end=timestamp.replace(
                        hour=timestamp.hour + 1
                    ),
                    car_count=2,
                    motorcycle_count=1,
                    heavy_vehicle_count=0,
                    avg_speed_kmh=30,
                )
                for timestamp in utc_readings
            ],
            telco_towers=[tower],
            telco_readings=[
                TelcoFootfallRecord(
                    tower_id="CT3401",
                    hour_start=timestamp,
                    active_users=20,
                )
                for timestamp in utc_readings
            ],
        )

        evidence = self._build(snapshot)["listing-1"]

        traffic_coverage = self._metric(
            evidence,
            "traffic_readings_within_2km",
        )
        telco_coverage = self._metric(
            evidence,
            "telco_readings_within_2km",
        )
        self.assertEqual(traffic_coverage.value, 2)
        self.assertEqual(traffic_coverage.period_start, date(2025, 12, 31))
        self.assertEqual(traffic_coverage.period_end, date(2026, 1, 1))
        self.assertEqual(telco_coverage.value, 2)
        self.assertEqual(telco_coverage.period_start, date(2025, 12, 31))
        self.assertEqual(telco_coverage.period_end, date(2026, 1, 1))
        self.assertFalse(
            any(
                metric.key.startswith(
                    ("traffic_readings_date:", "telco_readings_date:")
                )
                for metric in evidence.access
            )
        )
        self.assertEqual(
            self._metric(evidence, "traffic_average_vehicles_hour:23").value,
            3,
        )
        self.assertEqual(
            self._metric(evidence, "traffic_average_vehicles_hour:00").value,
            3,
        )
        self.assertEqual(
            self._metric(evidence, "telco_average_active_users_hour:00").value,
            20,
        )

    def test_telco_null_is_reported_as_unknown_not_zero(self):
        from core.schemas import TelcoFootfallRecord, TelcoTowerRecord

        tower = TelcoTowerRecord(
            tower_id="CT3401",
            province_code="34",
            operator="Test operator",
            technology="5G",
            latitude=15.0,
            longitude=104.0,
            installed_date=date(2020, 1, 1),
        )
        snapshot = self._snapshot(
            telco_towers=[tower],
            telco_readings=[
                TelcoFootfallRecord(
                    tower_id="CT3401",
                    hour_start=datetime(2025, 1, 1, tzinfo=timezone.utc),
                    active_users=None,
                )
            ],
        )

        evidence = self._build(snapshot)["listing-1"]
        unknown = self._metric(evidence, "telco_unknown_readings")

        self.assertEqual(unknown.value, 1)
        hourly = self._metric(evidence, "telco_average_active_users_hour:07")
        self.assertIsNone(hourly.value)
        self.assertTrue(hourly.suppressed)

    def test_weather_uses_nearest_station_and_keeps_unobserved_dates_missing(self):
        from core.schemas import WeatherDailyRecord, WeatherStationRecord

        nearest = WeatherStationRecord(
            station_id="nearest",
            station_name="Nearest station",
            province_name_th="อุบลราชธานี",
            district_th="Test district",
            latitude=15.0,
            longitude=104.0,
            opened_date=date(2020, 1, 1),
            has_pm25_sensor=True,
        )
        farther = nearest.model_copy(
            update={
                "station_id": "farther",
                "station_name": "Farther station",
                "latitude": 15.2,
            }
        )
        snapshot = self._snapshot(
            weather_stations=[nearest, farther],
            weather_daily=[
                WeatherDailyRecord(
                    station_id="nearest",
                    obs_date=date(2025, 1, 2),
                    temp_max_c=10,
                    temp_min_c=5,
                    rainfall_mm=None,
                    pm25_ugm3=None,
                ),
                WeatherDailyRecord(
                    station_id="farther",
                    obs_date=date(2025, 1, 2),
                    temp_max_c=100,
                ),
            ],
        )

        evidence = self._build(snapshot)["listing-1"]

        self.assertEqual(
            self._metric(evidence, "weather_nearest_station_id").value,
            "nearest",
        )
        self.assertEqual(
            self._metric(evidence, "weather_average_temp_max_c").value,
            10,
        )
        self.assertEqual(
            self._metric(evidence, "weather_observed_days").value,
            1,
        )
        self.assertFalse(
            any(metric.key == "weather_day:2025-01-01" for metric in evidence.operating_context)
        )

    def test_fire_duplicate_reports_count_as_one_event(self):
        from core.schemas import FireIncidentRecord

        primary = FireIncidentRecord(
            incident_id=100,
            reported_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
            report_channel="phone",
            latitude=15.0,
            longitude=104.0,
            province_name_th="อุบลราชธานี",
            incident_type="building",
            cause="unknown",
            station_id="FS3401",
            response_minutes=5,
            duration_minutes=10,
            injuries=0,
            deaths=0,
            damage_baht=0,
            cluster_primary_id=100,
        )
        duplicate = primary.model_copy(
            update={
                "incident_id": 101,
                "cluster_primary_id": 100,
                "is_duplicate_report": True,
            }
        )
        evidence = self._build(
            self._snapshot(fire_incidents=[primary, duplicate])
        )["listing-1"]

        metric = self._metric(evidence, "fire_unique_events_within_2km")

        self.assertEqual(metric.value, 1)
        self.assertTrue(metric.is_proxy)

    def test_hospital_context_uses_organizations_only(self):
        from core.schemas import HospitalOrganizationRecord

        hospital = HospitalOrganizationRecord(
            hospital_code="34001",
            province_code="34",
            name="Test hospital",
            hospital_type="hospital",
            province="อุบลราชธานี",
            latitude=15.0,
            longitude=104.0,
            beds=10,
        )
        evidence = self._build(
            self._snapshot(hospital_organizations=[hospital])
        )["listing-1"]

        self.assertEqual(
            self._metric(evidence, "hospital_organizations_within_2km").value,
            1,
        )
        self.assertEqual(
            self._metric(evidence, "hospital_nearest_beds").value,
            10,
        )
        self.assertFalse(
            any(
                "patient" in metric.key or "encounter" in metric.key
                for metric in (
                    evidence.access + evidence.operating_context + evidence.risk
                )
            )
        )


class LocationMapFeatureTests(SimpleTestCase):
    def _snapshot(self, **data):
        from apps.integration.schemas import IntegrationSnapshot

        return IntegrationSnapshot(**data)

    def _build(self, snapshot):
        from apps.integration import analysis

        builder = getattr(analysis, "build_map_markers", None)
        self.assertTrue(callable(builder), "build_map_markers must be implemented")
        return builder(snapshot)

    def _listing(self):
        from core.schemas import RealEstateListingRecord

        return RealEstateListingRecord(
            listing_id="listing-1",
            title="Test listing",
            rent_baht=25000,
            area_sqm=100,
            address="Test address",
            latitude=15.0,
            longitude=104.0,
        )

    def _company(self, *, include_worker=False):
        from core.schemas import Company, Location, Worker, WorkerHome

        workers = []
        if include_worker:
            workers.append(
                Worker(
                    worker_id=1,
                    person_key="private-worker-key",
                    sex="unknown",
                    birth_year=1990,
                    education="secondary",
                    shift_start="08:00",
                    monthly_salary=50000,
                    commute_mode="car",
                    home=WorkerHome(
                        lat=16.0,
                        lon=105.0,
                        province="อุบลราชธานี",
                    ),
                    sample_weight=1,
                )
            )
        return Company(
            company_id=1,
            company_name_th="Test company",
            industry_th="Retail",
            tsic_section="G",
            province_name_th="อุบลราชธานี",
            location=Location(lat=15.1, lon=104.9),
            employees=1,
            work_days="Monday-Friday",
            shifts=["day"],
            founded_date="2020-01-01",
            workers=workers,
        )

    def _village(self):
        from core.schemas import VillageRecord

        return VillageRecord(
            village_code="34010401",
            name="Test village",
            moo=1,
            subdistrict="Test subdistrict",
            district="Test district",
            latitude=15.2,
            longitude=104.8,
            households=10,
            population=30,
            avg_income_per_person=120000,
            low_income_households=0,
            reported_date="2025-01-01",
            data_year=2568,
        )

    def _establishment(self, *, owner_name=None):
        from core.schemas import RegistryEstablishmentRecord

        return RegistryEstablishmentRecord(
            source_seq=1,
            registration_no="1234567890123",
            branch_no="00082",
            entity_type="นิติบุคคล",
            owner_name=owner_name,
            store_name="Test market",
            tsic_code="47111",
            business_type_th="Retail",
            address_th="Private owner address",
            province="อุบลราชธานี",
            latitude=15.3,
            longitude=104.7,
            registered_date=date(2020, 1, 1),
            status="ยังดำเนินกิจการ",
        )

    def _traffic_sensor(self):
        from core.schemas import TrafficSensorRecord

        return TrafficSensorRecord(
            sensor_id="sensor-1",
            road_name_th="Test road",
            road_class="urban",
            direction_th="north",
            province_name_th="อุบลราชธานี",
            lanes=2,
            sensor_type="loop",
            installed_date=date(2020, 1, 1),
            latitude=15.4,
            longitude=104.6,
        )

    def _telco_tower(self):
        from core.schemas import TelcoTowerRecord

        return TelcoTowerRecord(
            tower_id="CT340100",
            operator="Test operator",
            technology="5G",
            latitude=15.5,
            longitude=104.5,
            installed_date=date(2020, 1, 1),
        )

    def _weather_station(self):
        from core.schemas import WeatherStationRecord

        return WeatherStationRecord(
            station_id="weather-1",
            station_name="Test weather station",
            province_name_th="อุบลราชธานี",
            district_th="Test district",
            latitude=15.6,
            longitude=104.4,
            opened_date=date(2020, 1, 1),
            has_pm25_sensor=True,
        )

    def _fire_station(self):
        from core.schemas import FireStationRecord

        return FireStationRecord(
            station_id="FS3401",
            station_name="Test fire station",
            province_name_th="อุบลราชธานี",
            latitude=15.7,
            longitude=104.3,
            fire_engines=1,
        )

    def _fire_incident(self, incident_id, cluster_primary_id):
        from core.schemas import FireIncidentRecord

        return FireIncidentRecord(
            incident_id=incident_id,
            reported_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
            report_channel="phone",
            latitude=15.8,
            longitude=104.2,
            province_name_th="อุบลราชธานี",
            incident_type="building",
            cause="unknown",
            station_id="FS3401",
            response_minutes=5,
            duration_minutes=10,
            injuries=0,
            deaths=0,
            damage_baht=0,
            cluster_primary_id=cluster_primary_id,
        )

    def _hospital(self):
        from core.schemas import HospitalOrganizationRecord

        return HospitalOrganizationRecord(
            hospital_code="34001",
            name="Test hospital",
            hospital_type="hospital",
            province="อุบลราชธานี",
            latitude=15.9,
            longitude=104.1,
            beds=10,
        )

    def test_build_map_markers_includes_supported_service_locations(self):
        from collections import Counter

        snapshot = self._snapshot(
            listings=[self._listing()],
            companies=[self._company(include_worker=True)],
            villages=[self._village()],
            registry_establishments=[self._establishment()],
            traffic_sensors=[self._traffic_sensor()],
            telco_towers=[self._telco_tower()],
            weather_stations=[self._weather_station()],
            fire_stations=[self._fire_station()],
            hospital_organizations=[self._hospital()],
        )

        markers = self._build(snapshot)

        self.assertEqual(
            Counter(marker.service for marker in markers),
            Counter(
                {
                    "realestate": 1,
                    "labor": 1,
                    "villages": 1,
                    "registry": 1,
                    "traffic": 1,
                    "telco": 1,
                    "weather": 1,
                    "fire": 1,
                    "hospital": 1,
                }
            ),
        )
        company_marker = next(
            marker for marker in markers if marker.service == "labor"
        )
        self.assertEqual(
            (company_marker.latitude, company_marker.longitude),
            (15.1, 104.9),
        )

    def test_build_map_markers_uses_infrastructure_locations_not_readings(self):
        from collections import Counter
        from datetime import timedelta

        from core.schemas import (
            TelcoFootfallRecord,
            TrafficReadingRecord,
            WeatherDailyRecord,
        )

        timestamp = datetime(2025, 1, 1, tzinfo=timezone.utc)
        snapshot = self._snapshot(
            traffic_sensors=[self._traffic_sensor()],
            traffic_readings=[
                TrafficReadingRecord(
                    sensor_id="sensor-1",
                    period_start=timestamp + timedelta(hours=index),
                    period_end=timestamp + timedelta(hours=index + 1),
                )
                for index in range(2)
            ],
            telco_towers=[self._telco_tower()],
            telco_readings=[
                TelcoFootfallRecord(
                    tower_id="CT340100",
                    hour_start=timestamp + timedelta(hours=index),
                    active_users=20,
                )
                for index in range(2)
            ],
            weather_stations=[self._weather_station()],
            weather_daily=[
                WeatherDailyRecord(
                    station_id="weather-1",
                    obs_date=date(2025, 1, 1) + timedelta(days=index),
                    temp_max_c=20,
                )
                for index in range(2)
            ],
        )

        markers = self._build(snapshot)

        self.assertEqual(
            Counter(marker.service for marker in markers),
            Counter({"traffic": 1, "telco": 1, "weather": 1}),
        )

    def test_build_map_markers_deduplicates_fire_incidents(self):
        snapshot = self._snapshot(
            fire_incidents=[
                self._fire_incident(100, 100),
                self._fire_incident(101, 100),
                self._fire_incident(102, 102),
            ]
        )

        markers = self._build(snapshot)

        self.assertEqual(len(markers), 2)
        self.assertEqual(
            {marker.feature_id for marker in markers},
            {"fire-incident-100", "fire-incident-102"},
        )

    def test_build_map_markers_omits_pos_and_personal_details(self):
        from core.schemas import PosCustomerRecord, PosStoreRecord

        snapshot = self._snapshot(
            pos_stores=[
                PosStoreRecord(
                    store_code="S3401",
                    store_name="Test POS",
                    store_type="hypermarket",
                    province_code="34",
                    size_sqm=1000,
                    open_date="2020-01-01",
                    registry_branch_no="00082",
                )
            ],
            pos_customers=[
                PosCustomerRecord(
                    customer_id="private-customer-id",
                    gender="unknown",
                    birth_year=1990,
                    province_code="34",
                    signup_date="2025-01-01",
                    member_tier="regular",
                    monthly_income=30000,
                    village_code="34010401",
                )
            ],
            companies=[self._company(include_worker=True)],
            registry_establishments=[
                self._establishment(owner_name="Private owner name")
            ],
            hospital_organizations=[self._hospital()],
        )

        markers = self._build(snapshot)
        serialized = repr([marker.model_dump() for marker in markers])

        self.assertFalse(any(marker.service == "pos" for marker in markers))
        self.assertNotIn("private-customer-id", serialized)
        self.assertNotIn("private-worker-key", serialized)
        self.assertNotIn("Private owner name", serialized)
        self.assertNotIn("Private owner address", serialized)


class IntegrationViewTests(SimpleTestCase):
    def _listing(self, index):
        from core.schemas import RealEstateListingRecord

        return RealEstateListingRecord(
            listing_id=f"listing-{index}",
            title=f"Test listing {index}",
            rent_baht=20000 + index * 1000,
            area_sqm=80 + index * 5,
            parking_slots=index,
            address=f"Test address {index}",
            latitude=15.0,
            longitude=104.0,
        )

    def _snapshot(self, listings=None, source_status=None, **source_data):
        from apps.integration.schemas import IntegrationSnapshot, SourceStatus

        if listings is None:
            listings = [self._listing(index) for index in range(1, 8)]
        if source_status is None:
            synced_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
            source_status = [
                SourceStatus(
                    service="realestate",
                    status="available",
                    record_count=len(listings),
                    synced_at=synced_at,
                ),
                SourceStatus(
                    service="pos",
                    status="unavailable",
                    record_count=0,
                    warning="No persisted records are available.",
                ),
                SourceStatus(
                    service="villages",
                    status="partial",
                    record_count=43,
                    synced_at=synced_at,
                    warning="One village used the 2567 fallback.",
                ),
            ]
        return IntegrationSnapshot(
            listings=listings,
            source_status=source_status,
            **source_data,
        )

    def test_view_renders_separate_tracks_for_all_seven_listings(self):
        snapshot = self._snapshot()

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ) as load_snapshot:
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        load_snapshot.assert_called_once_with()
        report = response.context["report"]
        self.assertEqual(len(report.baseline), 7)
        self.assertEqual(len(report.business_evidence), 7)
        self.assertEqual(
            {item.listing_id for item in report.business_evidence},
            {item.listing.listing_id for item in report.baseline},
        )
        self.assertFalse(hasattr(report, "business_score"))
        self.assertContains(response, "Baseline ตามโจทย์")
        self.assertContains(response, "หลักฐานเชิงธุรกิจ")
        self.assertContains(response, "ไม่มีการคำนวณคะแนนรวม")
        self.assertContains(response, "อุปสงค์และลูกค้า")
        self.assertContains(response, "การเข้าถึงและการเดินทาง")
        self.assertContains(response, "สถานที่และพื้นที่")
        self.assertContains(response, "ความเสี่ยงและบริบทบริการ")
        self.assertContains(response, 'href="/integration/"')
        self.assertEqual(reverse("realestate"), "/")

    def test_view_renders_map_markers_and_service_filter_panel(self):
        from core.schemas import PosStoreRecord

        snapshot = self._snapshot(
            pos_stores=[
                PosStoreRecord(
                    store_code="S3401",
                    store_name="Test POS",
                    store_type="hypermarket",
                    province_code="34",
                    size_sqm=1000,
                    open_date="2020-01-01",
                    registry_branch_no="00082",
                )
            ]
        )

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="integration-map"')
        self.assertContains(response, 'id="integration-map-data"')
        self.assertContains(response, 'id="map-service-filters"')
        markers = response.context.get("map_markers", [])
        self.assertEqual(len(markers), 7)
        self.assertTrue(all(marker["service"] == "realestate" for marker in markers))
        self.assertNotContains(response, "Test POS")

    def test_view_renders_responsive_service_filters_and_radius_control(self):
        snapshot = self._snapshot()

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["map_rental_marker_count"], 7)
        self.assertContains(response, 'id="map-service-filters"')
        self.assertContains(response, 'id="map-service-select-all"')
        self.assertContains(response, 'id="map-service-clear-all"')
        self.assertContains(response, 'id="map-radius-toggle"')
        for service in (
            "realestate",
            "labor",
            "villages",
            "registry",
            "traffic",
            "telco",
            "weather",
            "fire",
            "hospital",
        ):
            self.assertContains(response, f'data-service-filter="{service}"')
            self.assertContains(response, f'data-marker-count="{service}"')

    def test_map_radius_layer_uses_configured_distance(self):
        snapshot = self._snapshot()

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        rental_markers = [
            marker
            for marker in response.context["map_markers"]
            if marker["service"] == "realestate"
        ]
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-radius-meters="2000"')
        self.assertEqual(len(rental_markers), 7)
        self.assertEqual(response.context["map_rental_marker_count"], 7)

    def test_radius_control_is_unavailable_without_rental_markers(self):
        snapshot = self._snapshot(listings=[])

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["map_rental_marker_count"], 0)
        self.assertContains(response, 'id="integration-map"')
        self.assertRegex(
            response.content.decode(),
            r'<input[^>]*id="map-radius-toggle"[^>]*disabled',
        )

    def test_view_renders_empty_map_state_without_locations(self):
        snapshot = self._snapshot(listings=[])

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="integration-map"')
        self.assertEqual(response.context.get("map_markers"), [])
        self.assertContains(response, "ไม่มีตำแหน่งที่มีพิกัดสำหรับแสดงบนแผนที่")

    def test_view_serializes_popup_values_with_json_script(self):
        malicious_title = '<img src=x onerror="alert(1)">'
        snapshot = self._snapshot(
            listings=[
                self._listing(1).model_copy(update={"title": malicious_title})
            ]
        )

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, malicious_title)
        self.assertContains(response, r"\u003Cimg")

    def test_unavailable_source_and_quality_warnings_are_visible(self):
        from apps.integration.schemas import SourceStatus

        snapshot = self._snapshot(
            listings=[self._listing(1)],
            source_status=[
                SourceStatus(
                    service="realestate",
                    status="available",
                    record_count=1,
                    synced_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
                ),
                SourceStatus(
                    service="pos",
                    status="unavailable",
                    record_count=0,
                    warning="No POS records have been synced.",
                ),
                SourceStatus(
                    service="villages",
                    status="partial",
                    record_count=1,
                    synced_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
                    warning="One village was dropped for incomplete income data.",
                ),
            ],
        )

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "ไม่พร้อมใช้งาน")
        self.assertContains(response, "No POS records have been synced.")
        self.assertContains(
            response,
            "One village was dropped for incomplete income data.",
        )
        self.assertContains(response, "ไม่ทราบ")
        self.assertContains(response, "Village quality metadata is unavailable.")

    def test_page_bounds_daily_context_html_size(self):
        from datetime import timedelta

        from core.schemas import (
            TelcoFootfallRecord,
            TelcoTowerRecord,
            TrafficReadingRecord,
            TrafficSensorRecord,
        )

        sensor = TrafficSensorRecord(
            sensor_id="sensor-1",
            road_name_th="Test road",
            road_class="urban",
            direction_th="north",
            province_name_th="อุบลราชธานี",
            lanes=2,
            sensor_type="loop",
            installed_date=date(2020, 1, 1),
            latitude=15.0,
            longitude=104.0,
        )
        tower = TelcoTowerRecord(
            tower_id="CT3401",
            province_code="34",
            operator="Test operator",
            technology="5G",
            latitude=15.0,
            longitude=104.0,
            installed_date=date(2020, 1, 1),
        )
        readings = [
            datetime(2025, 1, 1, 3, tzinfo=timezone.utc)
            + timedelta(days=index)
            for index in range(365)
        ]
        snapshot = self._snapshot(
            traffic_sensors=[sensor],
            traffic_readings=[
                TrafficReadingRecord(
                    sensor_id=sensor.sensor_id,
                    period_start=timestamp,
                    period_end=timestamp + timedelta(hours=1),
                    car_count=2,
                    motorcycle_count=1,
                    heavy_vehicle_count=0,
                    avg_speed_kmh=30,
                )
                for timestamp in readings
            ],
            telco_towers=[tower],
            telco_readings=[
                TelcoFootfallRecord(
                    tower_id=tower.tower_id,
                    hour_start=timestamp,
                    active_users=20,
                )
                for timestamp in readings
            ],
        )

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        self.assertLess(len(response.content), 1_000_000)
        evidence = response.context["report"].business_evidence[0]
        traffic_coverage = next(
            metric
            for metric in evidence.access
            if metric.key == "traffic_readings_within_2km"
        )
        telco_coverage = next(
            metric
            for metric in evidence.access
            if metric.key == "telco_readings_within_2km"
        )
        self.assertEqual(traffic_coverage.period_start, date(2025, 1, 1))
        self.assertEqual(traffic_coverage.period_end, date(2025, 12, 31))
        self.assertEqual(telco_coverage.period_start, date(2025, 1, 1))
        self.assertEqual(telco_coverage.period_end, date(2025, 12, 31))

    def test_view_renders_verified_head_to_head_analysis_for_re283305_and_re868352(
        self,
    ):
        from core.schemas import RealEstateListingRecord

        listings = [
            RealEstateListingRecord(
                listing_id="RE868352",
                title="ให้เช่าพื้นที่ร้านค้า 1 ชั้น ต.แสนสุข อ.วารินชำราบ",
                rent_baht=21800,
                area_sqm=101,
                floors=1,
                width_m=10.9,
                parking_slots=0,
                available_from="24/1/2569",
                address="ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                latitude=15.20126,
                longitude=104.870812,
            ),
            RealEstateListingRecord(
                listing_id="RE283305",
                title="ให้เช่าอาคารพาณิชย์ 4 ชั้น ต.แสนสุข อ.วารินชำราบ",
                rent_baht=18300,
                area_sqm=87,
                floors=4,
                width_m=5.4,
                parking_slots=2,
                available_from="21/3/2569",
                address="ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                latitude=15.193104,
                longitude=104.867352,
            ),
        ]
        snapshot = self._snapshot(listings=listings)

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        head_to_head = response.context["head_to_head"]
        self.assertIsNotNone(head_to_head)
        self.assertTrue(head_to_head.is_verified_pair)
        self.assertFalse(hasattr(response.context["report"], "business_score"))
        self.assertContains(response, "ค่ายสรรพสิทธิประสงค์")
        self.assertContains(response, "RE283305")
        self.assertContains(response, "RE868352")
        self.assertContains(response, "ไม่มีการคำนวณคะแนนรวม")

    def test_synthetic_listings_do_not_render_military_camp_ground_truth(self):
        snapshot = self._snapshot()

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        head_to_head = response.context["head_to_head"]
        self.assertIsNotNone(head_to_head)
        self.assertFalse(head_to_head.is_verified_pair)
        self.assertNotContains(response, "ค่ายสรรพสิทธิประสงค์")

    def test_view_renders_stage_gate_tier_table_for_all_listings(self):
        snapshot = self._snapshot()

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        stage_gate_rows = response.context["stage_gate_rows"]
        self.assertEqual(len(stage_gate_rows), 7)
        self.assertContains(response, "การจัดลำดับและจัดกลุ่มทำเลหลายมิติ")
        self.assertContains(response, "คน / ค่าเช่า 1,000 บ.")
        self.assertContains(response, "Tier A")

    def test_view_renders_eda_chart_canvases_for_head_to_head_dimensions(self):
        from core.schemas import RealEstateListingRecord

        listings = [
            RealEstateListingRecord(
                listing_id="RE868352",
                title="Camp listing",
                rent_baht=21800,
                area_sqm=101,
                floors=1,
                parking_slots=0,
                address="ต.แสนสุข",
                latitude=15.20126,
                longitude=104.870812,
            ),
            RealEstateListingRecord(
                listing_id="RE283305",
                title="Open listing",
                rent_baht=18300,
                area_sqm=87,
                floors=4,
                parking_slots=2,
                address="ต.แสนสุข",
                latitude=15.193104,
                longitude=104.867352,
            ),
        ]
        snapshot = self._snapshot(listings=listings)

        with patch(
            "apps.integration.views.load_snapshot",
            return_value=snapshot,
        ):
            response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 200)
        charts_json = response.context["head_to_head_charts"]
        self.assertTrue(len(charts_json) >= 2)
        self.assertContains(response, 'id="integration-dimension-charts"')
        self.assertContains(response, 'id="chart-spatial_ground_truth"')
        self.assertContains(response, 'id="chart-premises_cost"')


class HeadToHeadComparisonTests(SimpleTestCase):
    def _build(self, snapshot):
        from apps.integration.comparison import build_head_to_head_comparison
        from apps.integration.services import build_integration_report

        report = build_integration_report(snapshot)
        return build_head_to_head_comparison(snapshot, report)

    def test_returns_none_when_fewer_than_two_listings(self):
        from apps.integration.schemas import IntegrationSnapshot
        from core.schemas import RealEstateListingRecord

        self.assertIsNone(self._build(IntegrationSnapshot()))

        one_listing = IntegrationSnapshot(
            listings=[
                RealEstateListingRecord(
                    listing_id="RE283305",
                    title="Single listing",
                    rent_baht=18300,
                    area_sqm=87,
                    address="ต.แสนสุข อ.วารินชำราบ",
                    latitude=15.193104,
                    longitude=104.867352,
                )
            ]
        )
        self.assertIsNone(self._build(one_listing))

    def test_verified_pair_selects_re283305_vs_re868352_and_includes_camp_ground_truth(
        self,
    ):
        from apps.integration.schemas import IntegrationSnapshot
        from core.schemas import RealEstateListingRecord

        snapshot = IntegrationSnapshot(
            listings=[
                RealEstateListingRecord(
                    listing_id="RE868352",
                    title="ให้เช่าพื้นที่ร้านค้า 1 ชั้น ต.แสนสุข อ.วารินชำราบ",
                    rent_baht=21800,
                    area_sqm=101,
                    floors=1,
                    width_m=10.9,
                    parking_slots=0,
                    available_from="24/1/2569",
                    address="ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                    latitude=15.20126,
                    longitude=104.870812,
                ),
                RealEstateListingRecord(
                    listing_id="RE283305",
                    title="ให้เช่าอาคารพาณิชย์ 4 ชั้น ต.แสนสุข อ.วารินชำราบ",
                    rent_baht=18300,
                    area_sqm=87,
                    floors=4,
                    width_m=5.4,
                    parking_slots=2,
                    available_from="21/3/2569",
                    address="ต.แสนสุข อ.วารินชำราบ จ.อุบลราชธานี",
                    latitude=15.193104,
                    longitude=104.867352,
                ),
            ]
        )

        result = self._build(snapshot)
        self.assertIsNotNone(result)
        self.assertTrue(result.is_verified_pair)
        self.assertEqual(result.left.listing.listing_id, "RE283305")
        self.assertEqual(result.right.listing.listing_id, "RE868352")
        self.assertIn("ค่ายสรรพสิทธิประสงค์", result.ground_truth_alert)
        self.assertEqual(len(result.dimensions), 7)
        self.assertEqual(result.dimensions[0].key, "spatial_ground_truth")
        self.assertTrue(len(result.key_reasons) >= 2)
        self.assertTrue(len(result.tradeoffs) >= 1)

    def test_coordinate_mismatch_disables_verified_camp_claim(self):
        from apps.integration.schemas import IntegrationSnapshot
        from core.schemas import RealEstateListingRecord

        snapshot = IntegrationSnapshot(
            listings=[
                RealEstateListingRecord(
                    listing_id="RE868352",
                    title="Shifted listing",
                    rent_baht=21800,
                    area_sqm=101,
                    address="Other zone",
                    latitude=15.10000,
                    longitude=104.80000,
                ),
                RealEstateListingRecord(
                    listing_id="RE283305",
                    title="Candidate listing",
                    rent_baht=18300,
                    area_sqm=87,
                    address="Open zone",
                    latitude=15.193104,
                    longitude=104.867352,
                ),
            ]
        )

        result = self._build(snapshot)
        self.assertIsNotNone(result)
        self.assertFalse(result.is_verified_pair)
        self.assertIsNone(result.ground_truth_alert)
        self.assertEqual(len(result.dimensions), 6)

    def test_synthetic_listings_and_missing_optional_fields_render_neutral_six_dimensions(
        self,
    ):
        from apps.integration.schemas import IntegrationSnapshot
        from core.schemas import RealEstateListingRecord

        snapshot = IntegrationSnapshot(
            listings=[
                RealEstateListingRecord(
                    listing_id="listing-1",
                    title="Synthetic 1",
                    rent_baht=15000,
                    area_sqm=80,
                    floors=None,
                    width_m=None,
                    available_from=None,
                    address="Synthetic Rd 1",
                    latitude=15.19,
                    longitude=104.86,
                ),
                RealEstateListingRecord(
                    listing_id="listing-2",
                    title="Synthetic 2",
                    rent_baht=18000,
                    area_sqm=90,
                    floors=None,
                    width_m=None,
                    available_from=None,
                    address="Synthetic Rd 2",
                    latitude=15.18,
                    longitude=104.85,
                ),
            ]
        )

        result = self._build(snapshot)
        self.assertIsNotNone(result)
        self.assertFalse(result.is_verified_pair)
        self.assertIsNone(result.ground_truth_alert)
        self.assertEqual(len(result.dimensions), 6)
        premises_dim = next(
            dim for dim in result.dimensions if dim.key == "premises_cost"
        )
        floors_row = next(
            row for row in premises_dim.rows if "จำนวนชั้น" in row.label
        )
        self.assertEqual(floors_row.left_value, "ไม่มีข้อมูล")
        self.assertEqual(floors_row.right_value, "ไม่มีข้อมูล")

    def test_review_edge_cases_no_hardcoded_weather_or_unverified_reasons(self):
        from apps.integration.schemas import IntegrationSnapshot
        from core.schemas import (
            Company,
            FireIncidentRecord,
            FireStationRecord,
            Location,
            RealEstateListingRecord,
            TelcoTowerRecord,
            WeatherStationRecord,
            Worker,
            WorkerHome,
        )

        # 1. Coordinate mismatch on RE283305 must also disable is_verified_pair
        shifted_rec_snapshot = IntegrationSnapshot(
            listings=[
                RealEstateListingRecord(
                    listing_id="RE868352",
                    title="Camp listing",
                    rent_baht=21800,
                    area_sqm=101,
                    address="Camp zone",
                    latitude=15.20126,
                    longitude=104.870812,
                ),
                RealEstateListingRecord(
                    listing_id="RE283305",
                    title="Shifted RE283305",
                    rent_baht=18300,
                    area_sqm=87,
                    address="Far away",
                    latitude=15.10000,
                    longitude=104.80000,
                ),
            ]
        )
        self.assertFalse(self._build(shifted_rec_snapshot).is_verified_pair)

        # 2. Same weather station with NO daily readings must NOT claim ~32.6°C,
        #    0 workers must NOT claim "มากกว่า (0 vs 0 คน)",
        #    0 telco towers vs 1 telco tower must give advantage to the side with coverage,
        #    and all 4 dynamic trade-offs appear when right has higher weighted baseline & fewer fires.
        snapshot = IntegrationSnapshot(
            listings=[
                RealEstateListingRecord(
                    listing_id="RE868352",
                    title="Camp listing",
                    rent_baht=21800,
                    area_sqm=101,
                    floors=1,
                    width_m=10.9,
                    parking_slots=0,
                    available_from="24/1/2569",
                    address="ต.แสนสุข",
                    latitude=15.20126,
                    longitude=104.870812,
                ),
                RealEstateListingRecord(
                    listing_id="RE283305",
                    title="Open listing",
                    rent_baht=18300,
                    area_sqm=87,
                    floors=4,
                    width_m=5.4,
                    parking_slots=2,
                    available_from="21/3/2569",
                    address="ต.แสนสุข",
                    latitude=15.193104,
                    longitude=104.867352,
                ),
            ],
            companies=[
                Company(
                    company_id=99,
                    company_name_th="Camp-adjacent Employer",
                    industry_th="ราชการ",
                    tsic_section="O",
                    province_name_th="อุบลราชธานี",
                    location=Location(lat=15.2150, lon=104.8708),
                    employees=50,
                    work_days="จันทร์-ศุกร์",
                    shifts=["08:30"],
                    founded_date="2010",
                    workers=[
                        Worker(
                            worker_id=991,
                            person_key="p-991",
                            sex="ชาย",
                            birth_year=1985,
                            education="ปริญญาตรี",
                            shift_start="08:30",
                            monthly_salary=40000,
                            commute_mode="รถยนต์",
                            home=WorkerHome(
                                lat=15.20, lon=104.87, province="อุบลราชธานี"
                            ),
                            sample_weight=50.0,
                        )
                    ],
                )
            ],
            weather_stations=[
                WeatherStationRecord(
                    station_id="ST999",
                    station_name="Test Station",
                    province_name_th="อุบลราชธานี",
                    district_th="วารินชำราบ",
                    latitude=15.197,
                    longitude=104.869,
                    elevation_m=120,
                    opened_date=date(2020, 1, 1),
                    has_pm25_sensor=True,
                )
            ],
            telco_towers=[
                TelcoTowerRecord(
                    tower_id="CT3401",
                    province_code="34",
                    operator="Op",
                    technology="5G",
                    latitude=15.1800,
                    longitude=104.8673,
                    installed_date=date(2021, 1, 1),
                )
            ],
            fire_stations=[
                FireStationRecord(
                    station_id="FS3401",
                    province_code="34",
                    station_name="วาริน",
                    province_name_th="อุบลราชธานี",
                    latitude=15.19,
                    longitude=104.86,
                    fire_engines=2,
                )
            ],
            fire_incidents=[
                FireIncidentRecord(
                    incident_id=101,
                    reported_at=datetime(2025, 2, 1, tzinfo=timezone.utc),
                    report_channel="199",
                    latitude=15.1800,
                    longitude=104.8673,
                    coords_swapped=False,
                    province_name_th="อุบลราชธานี",
                    incident_type="หญ้าไหม้",
                    cause="ไม่ทราบ",
                    station_id="FS3401",
                    response_minutes=10,
                    duration_minutes=20,
                    injuries=0,
                    deaths=0,
                    damage_baht=0,
                    cluster_primary_id=101,
                    is_duplicate_report=False,
                )
            ],
        )

        result = self._build(snapshot)
        self.assertTrue(result.is_verified_pair)
        weather_dim = next(
            d for d in result.dimensions if d.key == "weather_operations"
        )
        self.assertNotIn("32.6", weather_dim.summary)

        joined_reasons = " ".join(result.key_reasons)
        self.assertNotIn("มากกว่า (0 vs", joined_reasons)

        access_dim = next(
            d for d in result.dimensions if d.key == "access_mobility"
        )
        self.assertEqual(access_dim.advantage, "left")
        telco_row = next(
            r for r in access_dim.rows if "เสาโทรศัพท์" in r.label
        )
        self.assertIn("0 เสา", telco_row.right_value)
        self.assertEqual(telco_row.advantage, "left")

        self.assertEqual(len(result.tradeoffs), 4)


class StageGateRankingTests(SimpleTestCase):
    def _rank(self, snapshot):
        from apps.integration.comparison import build_stage_gate_ranking
        from apps.integration.services import build_integration_report

        report = build_integration_report(snapshot)
        return build_stage_gate_ranking(snapshot, report)

    def test_empty_snapshot_returns_empty_list(self):
        from apps.integration.schemas import IntegrationSnapshot

        self.assertEqual(self._rank(IntegrationSnapshot()), [])

    def test_stage_gate_tiers_and_efficiency_ordering_without_composite_score(
        self,
    ):
        from apps.integration.schemas import IntegrationSnapshot
        from core.schemas import (
            Company,
            Location,
            RealEstateListingRecord,
            TrafficSensorRecord,
            Worker,
            WorkerHome,
        )

        listings = [
            # Camp restricted zone (highest raw baseline, 0 parking) -> disqualified (#5)
            RealEstateListingRecord(
                listing_id="RE868352",
                title="Camp listing",
                rent_baht=21800,
                area_sqm=101,
                parking_slots=0,
                address="ต.แสนสุข",
                latitude=15.20126,
                longitude=104.870812,
            ),
            # Tier A #1: open zone, >=60 sqm, >=1 parking, higher people/1k rent
            RealEstateListingRecord(
                listing_id="RE283305",
                title="Flagship shophouse",
                rent_baht=18300,
                area_sqm=87,
                floors=4,
                parking_slots=2,
                address="ต.แสนสุข",
                latitude=15.193104,
                longitude=104.867352,
            ),
            # Tier A #2: open zone, >=60 sqm, 15 parking, lower people/1k rent
            RealEstateListingRecord(
                listing_id="RE776921",
                title="Value parking shophouse",
                rent_baht=13200,
                area_sqm=94,
                floors=2,
                parking_slots=15,
                address="ต.แสนสุข",
                latitude=15.1820,
                longitude=104.8550,
            ),
            # Tier B #3: open zone, >=60 sqm, 0 parking, but near traffic sensor
            RealEstateListingRecord(
                listing_id="RE890189",
                title="No parking main road",
                rent_baht=15700,
                area_sqm=101,
                parking_slots=0,
                address="ต.แสนสุข",
                latitude=15.1900,
                longitude=104.8650,
            ),
            # Tier C #4: open zone, <60 sqm, 0 traffic sensors, low people/1k rent
            RealEstateListingRecord(
                listing_id="RE880327",
                title="Small isolated unit",
                rent_baht=7500,
                area_sqm=50,
                parking_slots=4,
                address="ต.แสนสุข",
                latitude=15.1500,
                longitude=104.8100,
            ),
        ]
        companies = [
            Company(
                company_id=1,
                company_name_th="Central Office",
                industry_th="การเงินและบริการสำนักงาน",
                tsic_section="K",
                province_name_th="อุบลราชธานี",
                location=Location(lat=15.1970, lon=104.8690),
                employees=100,
                work_days="จันทร์-ศุกร์",
                shifts=["08:30"],
                founded_date="2015",
                workers=[
                    Worker(
                        worker_id=10,
                        person_key="p-10",
                        sex="หญิง",
                        birth_year=1990,
                        education="ปริญญาตรี",
                        shift_start="08:30",
                        monthly_salary=45000,
                        commute_mode="รถยนต์",
                        home=WorkerHome(
                            lat=15.19, lon=104.86, province="อุบลราชธานี"
                        ),
                        sample_weight=300.0,
                    )
                ],
            )
        ]
        sensors = [
            TrafficSensorRecord(
                sensor_id="TS34001",
                road_name_th="ถนนสถลมาร์ค",
                road_class="arterial",
                direction_th="ขาเข้า",
                province_name_th="อุบลราชธานี",
                lanes=4,
                sensor_type="loop",
                speed_limit_kmh=60,
                installed_date=date(2021, 1, 1),
                latitude=15.1920,
                longitude=104.8660,
            )
        ]

        ranked = self._rank(
            IntegrationSnapshot(
                listings=listings,
                companies=companies,
                traffic_sensors=sensors,
            )
        )

        self.assertEqual(
            [row.listing.listing_id for row in ranked],
            ["RE283305", "RE776921", "RE890189", "RE880327", "RE868352"],
        )
        self.assertEqual(
            [row.tier for row in ranked],
            ["tier_a", "tier_a", "tier_b", "tier_c", "disqualified"],
        )
        self.assertAlmostEqual(
            ranked[0].target_people_per_1k_rent,
            300.0 / 18.3,
            places=2,
        )
        self.assertFalse(hasattr(ranked[0], "business_score"))


class DimensionChartsTests(SimpleTestCase):
    def test_verified_pair_builds_charts_for_all_seven_dimensions(self):
        from apps.integration.comparison import build_head_to_head_comparison
        from apps.integration.schemas import IntegrationSnapshot
        from apps.integration.services import build_integration_report
        from core.schemas import (
            Company,
            FireIncidentRecord,
            FireStationRecord,
            HospitalOrganizationRecord,
            Location,
            PosStoreRecord,
            PosTransactionRecord,
            RealEstateListingRecord,
            RegistryEstablishmentRecord,
            TelcoFootfallRecord,
            TelcoTowerRecord,
            TrafficReadingRecord,
            TrafficSensorRecord,
            WeatherDailyRecord,
            WeatherStationRecord,
            Worker,
            WorkerHome,
        )

        snapshot = IntegrationSnapshot(
            listings=[
                RealEstateListingRecord(
                    listing_id="RE868352",
                    title="Camp listing",
                    rent_baht=21800,
                    area_sqm=101,
                    floors=1,
                    width_m=10.9,
                    parking_slots=0,
                    available_from="24/1/2569",
                    address="ต.แสนสุข",
                    latitude=15.20126,
                    longitude=104.870812,
                ),
                RealEstateListingRecord(
                    listing_id="RE283305",
                    title="Open listing",
                    rent_baht=18300,
                    area_sqm=87,
                    floors=4,
                    width_m=5.4,
                    parking_slots=2,
                    available_from="21/3/2569",
                    address="ต.แสนสุข",
                    latitude=15.193104,
                    longitude=104.867352,
                ),
            ],
            companies=[
                Company(
                    company_id=10,
                    company_name_th="Finance Co",
                    industry_th="การเงินและบริการสำนักงาน",
                    tsic_section="K",
                    province_name_th="อุบลราชธานี",
                    location=Location(lat=15.1920, lon=104.8670),
                    employees=30,
                    work_days="จันทร์-ศุกร์",
                    shifts=["08:30"],
                    founded_date="2018",
                    workers=[
                        Worker(
                            worker_id=101,
                            person_key="pk-101",
                            sex="ชาย",
                            birth_year=1990,
                            education="ปริญญาตรี",
                            shift_start="08:30",
                            monthly_salary=42000,
                            commute_mode="รถยนต์",
                            home=WorkerHome(
                                lat=15.19, lon=104.86, province="อุบลราชธานี"
                            ),
                            sample_weight=40.0,
                        )
                    ],
                )
            ],
            pos_stores=[
                PosStoreRecord(
                    store_code="S3401",
                    store_name="EDA Store",
                    store_type="supermarket",
                    province_code="34",
                    size_sqm=200,
                    open_date="2022-01-01",
                    registry_branch_no="00082",
                )
            ],
            pos_transactions=[
                PosTransactionRecord(
                    txn_id=1,
                    txn_time=datetime(2025, 6, 1, 11, 0, tzinfo=timezone.utc),
                    store_code="S3401",
                    customer_id=None,
                    channel="in_store",
                    payment_method="qr",
                    basket_size=15,
                    total_amount=2500.0,
                )
            ],
            registry_establishments=[
                RegistryEstablishmentRecord(
                    source_seq=1,
                    registration_no="1234567890123",
                    branch_no="00001",
                    entity_type="บุคคลธรรมดา",
                    owner_name="นาย ก",
                    store_name="ข้าวหอม คาเฟ่",
                    tsic_code="56301",
                    business_type_th="ร้านกาแฟ",
                    address_th="ต.แสนสุข",
                    district_th="วารินชำราบ",
                    subdistrict_th="แสนสุข",
                    province="อุบลราชธานี",
                    latitude=15.1940,
                    longitude=104.8680,
                    registered_date=date(2021, 5, 1),
                    status="ยังดำเนินกิจการ",
                    dissolved_date=None,
                )
            ],
            traffic_sensors=[
                TrafficSensorRecord(
                    sensor_id="TS34879",
                    road_name_th="ถนนสถลมาร์ค",
                    road_class="arterial",
                    direction_th="ขาเข้า",
                    province_name_th="อุบลราชธานี",
                    lanes=4,
                    sensor_type="loop",
                    speed_limit_kmh=60,
                    installed_date=date(2020, 1, 1),
                    latitude=15.1950,
                    longitude=104.8680,
                )
            ],
            traffic_readings=[
                TrafficReadingRecord(
                    sensor_id="TS34879",
                    period_start=datetime(2025, 6, 1, 10, 0, tzinfo=timezone.utc),
                    period_end=datetime(2025, 6, 1, 11, 0, tzinfo=timezone.utc),
                    car_count=200,
                    motorcycle_count=100,
                    heavy_vehicle_count=10,
                    avg_speed_kmh=48.0,
                )
            ],
            telco_towers=[
                TelcoTowerRecord(
                    tower_id="CT340067",
                    province_code="34",
                    operator="AIS",
                    technology="5G",
                    latitude=15.1960,
                    longitude=104.8690,
                    installed_date=date(2020, 1, 1),
                )
            ],
            telco_readings=[
                TelcoFootfallRecord(
                    tower_id="CT340067",
                    hour_start=datetime(2025, 6, 1, 11, 0, tzinfo=timezone.utc),
                    active_users=1800,
                )
            ],
            weather_stations=[
                WeatherStationRecord(
                    station_id="ST135",
                    station_name="วารินชำราบ",
                    province_name_th="อุบลราชธานี",
                    district_th="วารินชำราบ",
                    latitude=15.195,
                    longitude=104.868,
                    elevation_m=123,
                    opened_date=date(2015, 1, 1),
                    has_pm25_sensor=True,
                )
            ],
            weather_daily=[
                WeatherDailyRecord(
                    station_id="ST135",
                    obs_date=date(2025, 4, 15),
                    temp_max_c=36.5,
                    temp_min_c=25.0,
                    rainfall_mm=0.0,
                    pm25_ugm3=32.0,
                )
            ],
            fire_stations=[
                FireStationRecord(
                    station_id="FS3402",
                    province_code="34",
                    station_name="ดับเพลิงวาริน",
                    province_name_th="อุบลราชธานี",
                    latitude=15.18,
                    longitude=104.85,
                    fire_engines=4,
                )
            ],
            fire_incidents=[
                FireIncidentRecord(
                    incident_id=501,
                    reported_at=datetime(2025, 3, 10, tzinfo=timezone.utc),
                    report_channel="199",
                    latitude=15.192,
                    longitude=104.866,
                    coords_swapped=False,
                    province_name_th="อุบลราชธานี",
                    incident_type="เพลิงไหม้หญ้า",
                    cause="ไม่ทราบ",
                    station_id="FS3402",
                    response_minutes=8,
                    duration_minutes=20,
                    injuries=0,
                    deaths=0,
                    damage_baht=0,
                    cluster_primary_id=501,
                    is_duplicate_report=False,
                )
            ],
            hospital_organizations=[
                HospitalOrganizationRecord(
                    hospital_code="34028",
                    province_code="34",
                    name="รพ.วารินชำราบ",
                    hospital_type="โรงพยาบาลทั่วไป",
                    province="อุบลราชธานี",
                    latitude=15.17,
                    longitude=104.84,
                    beds=400,
                )
            ],
        )

        report = build_integration_report(snapshot)
        h2h = build_head_to_head_comparison(snapshot, report)
        self.assertEqual(len(h2h.dimensions), 7)
        for dim in h2h.dimensions:
            self.assertIsNotNone(
                dim.chart,
                f"Expected EDA chart on dimension {dim.key}",
            )
            self.assertTrue(len(dim.chart.labels) >= 2)
            self.assertTrue(len(dim.chart.datasets) >= 1)

        access_chart = next(
            d.chart for d in h2h.dimensions if d.key == "access_mobility"
        )
        self.assertEqual(access_chart.kind, "combo")
        self.assertEqual(len(access_chart.labels), 24)

        weather_chart = next(
            d.chart for d in h2h.dimensions if d.key == "weather_operations"
        )
        self.assertEqual(len(weather_chart.labels), 12)
