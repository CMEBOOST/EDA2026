from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from core.schemas import (
    Company,
    FireIncidentRecord,
    FireStationRecord,
    HospitalOrganizationRecord,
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
    VillageRecord,
    WeatherDailyRecord,
    WeatherStationRecord,
)


ServiceName = Literal[
    "realestate",
    "labor",
    "villages",
    "pos",
    "registry",
    "traffic",
    "telco",
    "weather",
    "fire",
    "hospital",
]
BusinessCategory = Literal[
    "direct_competitor",
    "substitute",
    "complement",
    "other",
]


class SourceStatus(BaseModel):
    service: ServiceName
    status: Literal["available", "partial", "unavailable"]
    record_count: int = Field(default=0, ge=0)
    synced_at: datetime | None = None
    period_start: date | datetime | None = None
    period_end: date | datetime | None = None
    warning: str | None = None


class IntegrationSnapshot(BaseModel):
    listings: list[RealEstateListingRecord] = Field(default_factory=list)
    companies: list[Company] = Field(default_factory=list)
    villages: list[VillageRecord] = Field(default_factory=list)
    village_data_quality: VillageDataQuality | None = None
    pos_stores: list[PosStoreRecord] = Field(default_factory=list)
    pos_products: list[PosProductRecord] = Field(default_factory=list)
    pos_customers: list[PosCustomerRecord] = Field(default_factory=list)
    pos_transactions: list[PosTransactionRecord] = Field(default_factory=list)
    registry_establishments: list[RegistryEstablishmentRecord] = Field(
        default_factory=list
    )
    registry_holidays: list[RegistryHolidayRecord] = Field(default_factory=list)
    traffic_sensors: list[TrafficSensorRecord] = Field(default_factory=list)
    traffic_readings: list[TrafficReadingRecord] = Field(default_factory=list)
    telco_towers: list[TelcoTowerRecord] = Field(default_factory=list)
    telco_readings: list[TelcoFootfallRecord] = Field(default_factory=list)
    weather_stations: list[WeatherStationRecord] = Field(default_factory=list)
    weather_daily: list[WeatherDailyRecord] = Field(default_factory=list)
    fire_stations: list[FireStationRecord] = Field(default_factory=list)
    fire_incidents: list[FireIncidentRecord] = Field(default_factory=list)
    hospital_organizations: list[HospitalOrganizationRecord] = Field(
        default_factory=list
    )
    source_status: list[SourceStatus] = Field(default_factory=list)


class IntegrationMapMarker(BaseModel):
    service: ServiceName
    feature_id: str = Field(min_length=1)
    label: str = Field(min_length=1)
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)
    popup_details: list[tuple[str, str]] = Field(default_factory=list)


class MetricEvidence(BaseModel):
    key: str
    label: str
    value: int | float | str | None = None
    unit: str | None = None
    source_services: list[ServiceName] = Field(default_factory=list)
    period_start: date | datetime | None = None
    period_end: date | datetime | None = None
    is_proxy: bool = False
    suppressed: bool = False
    warning: str | None = None


class BusinessClassification(BaseModel):
    source_seq: int
    store_name: str
    tsic_code: str
    business_type_th: str
    category: BusinessCategory
    is_active: bool
    distance_km: float = Field(ge=0)
    basis: str


class BaselineMatch(BaseModel):
    entity_id: str
    distance_km: float = Field(ge=0)
    contribution: float = Field(ge=0)
    data_year: int | None = None


class CandidateBaseline(BaseModel):
    listing: RealEstateListingRecord
    target_worker_sample_count: int = Field(ge=0)
    target_workers_estimate: float = Field(ge=0)
    target_village_population: int = Field(ge=0)
    total_target_people: float = Field(ge=0)
    companies: list[BaselineMatch] = Field(default_factory=list)
    villages: list[BaselineMatch] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CandidateBusinessEvidence(BaseModel):
    listing_id: str
    demand: list[MetricEvidence] = Field(default_factory=list)
    competition: list[MetricEvidence] = Field(default_factory=list)
    premises: list[MetricEvidence] = Field(default_factory=list)
    business_classifications: list[BusinessClassification] = Field(
        default_factory=list
    )
    access: list[MetricEvidence] = Field(default_factory=list)
    operating_context: list[MetricEvidence] = Field(default_factory=list)
    risk: list[MetricEvidence] = Field(default_factory=list)


class IntegrationReport(BaseModel):
    generated_at: datetime
    baseline: list[CandidateBaseline] = Field(default_factory=list)
    business_evidence: list[CandidateBusinessEvidence] = Field(
        default_factory=list
    )
    source_status: list[SourceStatus] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


ComparisonAdvantage = Literal["left", "right", "tie", "context"]


class ChartDataset(BaseModel):
    label: str
    data: list[float | None] = Field(default_factory=list)
    chart_type: Literal["bar", "line"] = "bar"
    color: str
    y_axis_id: Literal["y", "y1"] = "y"
    dashed: bool = False


class DimensionChart(BaseModel):
    chart_id: str
    title: str
    subtitle: str
    kind: Literal["bar", "horizontal_bar", "combo"]
    labels: list[str] = Field(default_factory=list)
    datasets: list[ChartDataset] = Field(default_factory=list)
    y_label: str
    y1_label: str | None = None


class ComparisonMetricRow(BaseModel):
    label: str
    left_value: str
    right_value: str
    advantage: ComparisonAdvantage = "context"
    note: str | None = None


class ComparisonDimension(BaseModel):
    key: str
    title: str
    source_services: list[ServiceName] = Field(default_factory=list)
    advantage: Literal["left", "right", "tie"]
    verdict_label: str
    summary: str
    rows: list[ComparisonMetricRow] = Field(default_factory=list)
    chart: DimensionChart | None = None


class HeadToHeadComparison(BaseModel):
    left: CandidateBaseline
    right: CandidateBaseline
    is_verified_pair: bool = False
    ground_truth_alert: str | None = None
    key_reasons: list[str] = Field(default_factory=list)
    tradeoffs: list[str] = Field(default_factory=list)
    dimensions: list[ComparisonDimension] = Field(default_factory=list)


StageGateTier = Literal["tier_a", "tier_b", "tier_c", "disqualified"]


class StageGateRow(BaseModel):
    listing: RealEstateListingRecord
    baseline_rank: int = Field(ge=1)
    tier: StageGateTier
    tier_label: str
    passes_open_zone: bool
    passes_parking: bool
    passes_store_size: bool
    gate_summary: str
    total_target_people: float = Field(ge=0)
    target_worker_sample_count: int = Field(ge=0)
    target_people_per_1k_rent: float = Field(ge=0)
    rent_per_sqm: float = Field(gt=0)
    nearest_traffic_km: float | None = None
    direct_competitors: int | None = None
    complements: int | None = None
    positioning_note: str
