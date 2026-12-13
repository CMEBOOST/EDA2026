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

    def test_integration_page_reports_not_implemented_until_analysis_exists(self):
        response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 501)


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
        cls._sync(VillageSyncMeta.objects.create(province="อุบลราชธานี"))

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
