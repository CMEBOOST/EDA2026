import math

from core.schemas import Company, RealEstateListingRecord, VillageRecord
from .schemas import (
    BaselineMatch,
    CandidateBaseline,
    IntegrationSnapshot,
)


EARTH_RADIUS_KM = 6371.0
ASSIGNMENT_RADIUS_KM = 2.0
MINIMUM_WORKER_SALARY = 35000.0
MINIMUM_VILLAGE_INCOME = 100000.0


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
