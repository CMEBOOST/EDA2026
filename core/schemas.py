import re
from datetime import date, datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

# 1. โมเดลพิกัดสถานที่ทำงานของบริษัท
class Location(BaseModel):
    lat: float
    lon: float

# 2. โมเดลที่อยู่บ้านของลูกจ้าง
class WorkerHome(BaseModel):
    lat: float
    lon: float
    province: str

# 3. โมเดลข้อมูลลูกจ้าง (ตัวสำคัญในการคำนวณเงินเดือนและ sample_weight)
class Worker(BaseModel):
    worker_id: int
    person_key: str
    sex: str
    birth_year: int
    education: str
    shift_start: str
    monthly_salary: float
    commute_mode: str
    home: WorkerHome
    sample_weight: float

# 4. โมเดลข้อมูลบริษัท/นายจ้าง
class Company(BaseModel):
    company_id: int
    registration_no: str | None = None
    company_name_th: str
    industry_th: str
    tsic_section: str
    province_name_th: str
    location: Location
    employees: int
    work_days: str
    shifts: List[str]
    founded_date: str
    workers: List[Worker] = Field(default_factory=list)

# 5. โมเดล Root Response รวมทั้งหมด
class LaborApiResponse(BaseModel):
    total: int
    offset: int
    limit: int
    companies: List[Company]
    synced_at: datetime | None = None
    upstream_warning: str | None = None


# ==========================================
# Schemas สำหรับข้อมูลหมู่บ้าน (จปฐ. / villages)
# ==========================================
class VillageIssue(BaseModel):
    village_code: str
    name: str
    reason: str


class VillageDataQuality(BaseModel):
    total_raw_villages: int = Field(ge=0)
    kept_villages: int = Field(ge=0)
    year_2568_count: int = Field(ge=0)
    fallback_2567_villages: List[VillageIssue] = Field(default_factory=list)
    dropped_villages: List[VillageIssue] = Field(default_factory=list)


class VillageRecord(BaseModel):
    village_code: str = Field(min_length=1)
    name: str = Field(min_length=1)
    moo: int = Field(ge=1)
    subdistrict: str = Field(min_length=1)
    district: str = Field(min_length=1)
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)
    households: int = Field(ge=0)
    population: int = Field(ge=0)
    avg_income_per_person: float = Field(ge=0)
    low_income_households: int = Field(ge=0)
    reported_date: str = Field(min_length=1)
    data_year: Literal[2568, 2567]


class VillagesReportResponse(BaseModel):
    province: str
    villages: List[VillageRecord] = Field(default_factory=list)
    data_quality: VillageDataQuality
    synced_at: datetime | None = None
    upstream_warning: str | None = None


# ==========================================
# Schemas สำหรับข้อมูลห้องเช่า (realestate)
# ==========================================
class RealEstateChallenge(BaseModel):
    title: str | None = None
    brief: List[str] = Field(default_factory=list)
    sections: dict[str, List[str]] = Field(default_factory=dict)
    deliverables: List[str] = Field(default_factory=list)
    criteria: List[str] = Field(default_factory=list)
    data_requirements: List[str] = Field(default_factory=list)
    synced_at: datetime | None = None
    upstream_warning: str | None = None


class RealEstateListingRecord(BaseModel):
    listing_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    rent_baht: float = Field(gt=0)
    area_sqm: float = Field(gt=0)
    floors: int | None = Field(default=None, ge=1)
    width_m: float | None = Field(default=None, gt=0)
    parking_slots: int = Field(default=0, ge=0)
    parking_text: str = Field(default="ไม่มี", min_length=1)
    available_from: str | None = None
    address: str = Field(min_length=1)
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)
    map_url: str | None = None

    def to_template_dict(self) -> dict:
        area_str = (
            f"{int(self.area_sqm)} ตร.ม."
            if float(self.area_sqm).is_integer()
            else f"{self.area_sqm:g} ตร.ม."
        )
        width_str = (
            f"{self.width_m:.1f} ม."
            if self.width_m is not None
            else "-"
        )
        return {
            "id": self.listing_id,
            "listing_id": self.listing_id,
            "title": self.title,
            "rent": f"฿{self.rent_baht:,.0f} / เดือน",
            "rent_baht": self.rent_baht,
            "area": area_str,
            "area_sqm": self.area_sqm,
            "floor": f"{self.floors} ชั้น" if self.floors is not None else "-",
            "floors": self.floors,
            "width": width_str,
            "width_m": self.width_m,
            "parking": self.parking_text,
            "parking_slots": self.parking_slots,
            "available_from": self.available_from,
            "address": self.address,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "map_url": self.map_url,
        }


class RealEstateListingsResponse(BaseModel):
    listings: List[RealEstateListingRecord] = Field(default_factory=list)
    synced_at: datetime | None = None
    upstream_warning: str | None = None


# ==========================================
# Schemas สำหรับข้อมูลระบบขายหน้าร้าน (pos)
# ==========================================
class PosStoreRecord(BaseModel):
    store_code: str = Field(min_length=1)
    store_name: str = Field(min_length=1)
    store_type: str = Field(min_length=1)
    province_code: str = Field(min_length=1)
    size_sqm: float = Field(ge=0)
    open_date: str = Field(min_length=1)
    registry_branch_no: str | None = None


class PosProductRecord(BaseModel):
    sku: str = Field(min_length=1)
    product_name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    unit_price: float = Field(ge=0)
    unit_cost: float = Field(ge=0)


class PosCustomerRecord(BaseModel):
    customer_id: str = Field(min_length=1)
    gender: str = Field(min_length=1)
    birth_year: int = Field(ge=1900, le=2100)
    province_code: str = Field(min_length=1)
    signup_date: str = Field(min_length=1)
    member_tier: str = Field(min_length=1)
    monthly_income: float = Field(ge=0)
    village_code: str | None = None


class PosTransactionRecord(BaseModel):
    txn_id: int = Field(ge=1)
    txn_time: datetime
    store_code: str = Field(min_length=1)
    customer_id: str | None = None
    channel: str = Field(min_length=1)
    payment_method: str = Field(min_length=1)
    basket_size: int = Field(ge=0)
    total_amount: float = Field(ge=0)


class PosUbonReportResponse(BaseModel):
    province_code: str = "34"
    year: int = 2025
    stores: List[PosStoreRecord] = Field(default_factory=list)
    products: List[PosProductRecord] = Field(default_factory=list)
    customers: List[PosCustomerRecord] = Field(default_factory=list)
    transactions: List[PosTransactionRecord] = Field(default_factory=list)
    synced_at: datetime | None = None
    upstream_warning: str | None = None


# ---------------------------------------------------------------------------
# Weather (sim-weather) — สถานีตรวจอากาศและค่าตรวจวัดรายวัน
# ---------------------------------------------------------------------------
WEATHER_MISSING_VALUE = -999
WEATHER_MEASURE_FIELDS = ("temp_max_c", "temp_min_c", "rainfall_mm", "pm25_ugm3")


class WeatherStationRecord(BaseModel):
    station_id: str = Field(min_length=1)
    station_name: str = Field(min_length=1)
    province_name_th: str = Field(min_length=1)
    district_th: str = Field(min_length=1)
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)
    elevation_m: float | None = None
    opened_date: date
    closed_date: date | None = None
    has_pm25_sensor: bool


class WeatherDailyRecord(BaseModel):
    station_id: str = Field(min_length=1)
    obs_date: date
    temp_max_c: float | None = None
    temp_min_c: float | None = None
    rainfall_mm: float | None = None
    pm25_ugm3: float | None = None

    @field_validator(*WEATHER_MEASURE_FIELDS, mode="before")
    @classmethod
    def _missing_sentinel_to_none(cls, value: Any) -> Any:
        # API ส่งค่าที่วัดไม่ได้เป็น -999 (ไม่ใช่ null) ต้องแปลงก่อนคำนวณ
        if value is None:
            return None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if float(value) == float(WEATHER_MISSING_VALUE):
                return None
        return value


class WeatherIssue(BaseModel):
    station_id: str
    obs_date: date | None = None
    issue_type: Literal[
        "missing_day",
        "missing_value",
        "duplicate_day",
        "out_of_requested_range",
        "out_of_range",
    ]
    field: str | None = None
    detail: str


class WeatherStationQuality(BaseModel):
    station_id: str
    expected_days: int = Field(ge=0)
    received_days: int = Field(ge=0)
    missing_days: int = Field(ge=0)
    missing_values: Dict[str, int] = Field(default_factory=dict)


class WeatherDataQuality(BaseModel):
    stations: List[WeatherStationQuality] = Field(default_factory=list)
    issues: List[WeatherIssue] = Field(default_factory=list)


class WeatherUbonReportResponse(BaseModel):
    province: str = "อุบลราชธานี"
    year: int = 2025
    stations: List[WeatherStationRecord] = Field(default_factory=list)
    daily: List[WeatherDailyRecord] = Field(default_factory=list)
    data_quality: WeatherDataQuality = Field(default_factory=WeatherDataQuality)
    synced_at: datetime | None = None
    upstream_warning: str | None = None


# ---------------------------------------------------------------------------
# Traffic (sim-traffic) — จุดตรวจวัดจราจร (GeoJSON) และปริมาณรถรายชั่วโมง
# ---------------------------------------------------------------------------
TRAFFIC_MEASURE_FIELDS = (
    "car_count",
    "motorcycle_count",
    "heavy_vehicle_count",
    "avg_speed_kmh",
)


class TrafficSensorRecord(BaseModel):
    sensor_id: str = Field(min_length=1)
    road_name_th: str = Field(min_length=1)
    road_class: str = Field(min_length=1)
    direction_th: str = Field(min_length=1)
    province_name_th: str = Field(min_length=1)
    lanes: int = Field(ge=1)
    sensor_type: str = Field(min_length=1)
    speed_limit_kmh: float | None = None
    installed_date: date
    removed_date: date | None = None
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)


class TrafficReadingRecord(BaseModel):
    sensor_id: str = Field(min_length=1)
    period_start: datetime
    period_end: datetime
    car_count: int | None = None
    motorcycle_count: int | None = None
    heavy_vehicle_count: int | None = None
    avg_speed_kmh: float | None = None

    @property
    def total_vehicles(self) -> int | None:
        if (
            self.car_count is None
            or self.motorcycle_count is None
            or self.heavy_vehicle_count is None
        ):
            return None
        return self.car_count + self.motorcycle_count + self.heavy_vehicle_count


class TrafficIssue(BaseModel):
    sensor_id: str
    period_label: str | None = None
    issue_type: Literal[
        "missing_hours_month",
        "duplicate_hour",
        "out_of_requested_range",
        "out_of_range",
    ]
    field: str | None = None
    count: int = 1
    detail: str


class TrafficSensorQuality(BaseModel):
    sensor_id: str
    expected_hours: int = Field(ge=0)
    received_hours: int = Field(ge=0)
    missing_hours: int = Field(ge=0)
    out_of_range_count: int = Field(ge=0)


class TrafficDataQuality(BaseModel):
    sensors: List[TrafficSensorQuality] = Field(default_factory=list)
    issues: List[TrafficIssue] = Field(default_factory=list)


class TrafficUbonReportResponse(BaseModel):
    province: str = "อุบลราชธานี"
    year: int = 2025
    sensors: List[TrafficSensorRecord] = Field(default_factory=list)
    readings: List[TrafficReadingRecord] = Field(default_factory=list)
    data_quality: TrafficDataQuality = Field(default_factory=TrafficDataQuality)
    synced_at: datetime | None = None
    upstream_warning: str | None = None


# ---------------------------------------------------------------------------
# Telco (sim-telecom) — เสาสัญญาณมือถือและผู้ใช้งานรายชั่วโมง (.jsonl.gz)
# ---------------------------------------------------------------------------
TELCO_TOWER_ID_PATTERN = re.compile(r"^CT(\d{2})\d{2,}$")
TELCO_FILENAME_PATTERN = re.compile(r"^footfall_\d{8}\.jsonl\.gz$")


class TelcoTowerRecord(BaseModel):
    tower_id: str = Field(min_length=6)
    province_code: str = Field(default="", min_length=2, max_length=2)
    operator: str = Field(min_length=1)
    technology: str = Field(min_length=1)
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)
    installed_date: date

    @field_validator("latitude", "longitude", mode="before")
    @classmethod
    def _reject_bool_coords(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("พิกัดต้องเป็นตัวเลข ไม่ใช่ boolean")
        return value

    @model_validator(mode="before")
    @classmethod
    def _extract_province_code(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        tid = data.get("tower_id")
        if not isinstance(tid, str):
            raise ValueError("tower_id ต้องเป็นข้อความ")
        m = TELCO_TOWER_ID_PATTERN.match(tid.strip())
        if not m:
            raise ValueError(f"รูปแบบ tower_id '{tid}' ไม่ตรงตามมาตรฐาน CT<province_code><seq>")
        out = dict(data)
        out["tower_id"] = tid.strip()
        if not out.get("province_code"):
            out["province_code"] = m.group(1)
        return out


class TelcoFileEntry(BaseModel):
    name: str
    date_utc: date

    @field_validator("name")
    @classmethod
    def _validate_safe_filename(cls, value: str) -> str:
        if not TELCO_FILENAME_PATTERN.match(value):
            raise ValueError(f"ชื่อไฟล์ '{value}' ไม่ตรงรูปแบบ footfall_YYYYMMDD.jsonl.gz")
        return value


class TelcoFootfallRecord(BaseModel):
    tower_id: str = Field(min_length=6)
    hour_start: datetime
    active_users: int | None = None

    @field_validator("active_users", mode="before")
    @classmethod
    def _reject_bool_active_users(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("active_users ต้องเป็นจำนวนเต็มหรือ null ไม่ใช่ boolean")
        return value


class TelcoIssue(BaseModel):
    tower_id: str
    period_label: str | None = None
    issue_type: Literal[
        "missing_file",
        "missing_hours_month",
        "suppressed_null_month",
        "duplicate_hour",
        "out_of_range",
    ]
    count: int = 1
    detail: str


class TelcoTowerQuality(BaseModel):
    tower_id: str
    expected_hours: int = Field(ge=0)
    received_hours: int = Field(ge=0)
    valid_hours: int = Field(ge=0)
    suppressed_hours: int = Field(ge=0)
    missing_hours: int = Field(ge=0)
    out_of_range_count: int = Field(ge=0)


class TelcoDataQuality(BaseModel):
    expected_files: int = 0
    fetched_files: int = 0
    missing_files: List[str] = Field(default_factory=list)
    towers: List[TelcoTowerQuality] = Field(default_factory=list)
    issues: List[TelcoIssue] = Field(default_factory=list)


class TelcoUbonReportResponse(BaseModel):
    province_code: str = "34"
    year: int = 2025
    towers: List[TelcoTowerRecord] = Field(default_factory=list)
    readings: List[TelcoFootfallRecord] = Field(default_factory=list)
    data_quality: TelcoDataQuality = Field(default_factory=TelcoDataQuality)
    synced_at: datetime | None = None
    upstream_warning: str | None = None


# ---------------------------------------------------------------------------
# Registry (sim-registry) — ทะเบียนพาณิชย์ (TIS-620/cp874 + JSON) และปฏิทินวันหยุด
# ---------------------------------------------------------------------------
REGISTRY_REG_NO_PATTERN = re.compile(r"\A\d{13}\Z")
REGISTRY_BRANCH_NO_PATTERN = re.compile(r"\A\d{5}\Z")
REGISTRY_TSIC_PATTERN = re.compile(r"\A\d{5}\Z")


class RegistryEstablishmentRecord(BaseModel):
    source_seq: int = Field(ge=1)
    registration_no: str
    branch_no: str = ""
    entity_type: Literal["บุคคลธรรมดา", "นิติบุคคล"]
    owner_name: str | None = None
    store_name: str = Field(min_length=1)
    tsic_code: str
    business_type_th: str = Field(min_length=1)
    address_th: str = Field(min_length=1)
    district_th: str | None = None
    subdistrict_th: str | None = None
    province: str = Field(min_length=1)
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)
    registered_date: date
    status: Literal["ยังดำเนินกิจการ", "เลิกกิจการ"]
    dissolved_date: date | None = None

    @field_validator("source_seq", "latitude", "longitude", mode="before")
    @classmethod
    def _reject_bool_numbers(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("ค่าตัวเลขหรือพิกัดต้องไม่ใช่ boolean")
        return value

    @field_validator("registration_no", mode="before")
    @classmethod
    def _validate_registration_no(cls, value: Any) -> str:
        if not isinstance(value, str) or not REGISTRY_REG_NO_PATTERN.match(value):
            raise ValueError("เลขทะเบียนนิติบุคคล/พาณิชย์ต้องเป็นตัวเลข 13 หลัก")
        return value

    @field_validator("branch_no", mode="before")
    @classmethod
    def _normalize_branch_no(cls, value: Any) -> str:
        if value is None:
            return ""
        if not isinstance(value, str):
            raise ValueError("เลขสาขาต้องเป็นข้อความหรือค่าว่าง")
        if value.strip() == "":
            return ""
        if not REGISTRY_BRANCH_NO_PATTERN.match(value):
            raise ValueError("เลขสาขาต้องเป็นตัวเลข 5 หลัก (เช่น '00082') หรือค่าว่าง")
        return value

    @field_validator("tsic_code", mode="before")
    @classmethod
    def _validate_tsic_code(cls, value: Any) -> str:
        if not isinstance(value, str) or not REGISTRY_TSIC_PATTERN.match(value):
            raise ValueError("รหัสประเภทธุรกิจ (TSIC) ต้องเป็นตัวเลข 5 หลัก")
        return value

    @field_validator("owner_name", "district_th", "subdistrict_th", mode="before")
    @classmethod
    def _normalize_optional_text(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("ข้อมูลข้อความต้องเป็น string หรือ None")
        cleaned = value.strip()
        return cleaned if cleaned else None

    @property
    def is_active(self) -> bool:
        return self.status == "ยังดำเนินกิจการ"


class RegistryHolidayRecord(BaseModel):
    holiday_date: date
    holiday_name: str = Field(min_length=1)
    holiday_type: Literal["national", "substitute", "observance", "shopping_event"]

    @field_validator("holiday_name", mode="before")
    @classmethod
    def _strip_holiday_name(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("ชื่อวันหยุดต้องเป็นข้อความ")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("ชื่อวันหยุดต้องไม่ว่างเปล่า")
        return cleaned

    @property
    def is_official_holiday(self) -> bool:
        return self.holiday_type in {"national", "substitute"}


class RegistryIssue(BaseModel):
    record_key: str
    issue_type: Literal[
        "invalid_row",
        "status_date_mismatch",
        "closed_establishment",
        "duplicate_store_name",
        "duplicate_holiday_date",
        "non_official_holiday",
        "source_fallback_search_api",
    ]
    count: int = 1
    detail: str


class RegistryDataQuality(BaseModel):
    establishment_source: Literal["csv_cp874", "search_api_json", "database"] = "csv_cp874"
    nationwide_csv_rows: int = 0
    ubon_total_rows: int = 0
    ubon_active_rows: int = 0
    ubon_closed_rows: int = 0
    holiday_total_rows_all_years: int = 0
    holiday_year_rows: int = 0
    holiday_unique_dates: int = 0
    official_holiday_dates: int = 0
    shopping_event_rows: int = 0
    observance_rows: int = 0
    issues: List[RegistryIssue] = Field(default_factory=list)


class RegistryUbonReportResponse(BaseModel):
    province: str = "อุบลราชธานี"
    holiday_year: int = 2025
    establishments: List[RegistryEstablishmentRecord] = Field(default_factory=list)
    holidays: List[RegistryHolidayRecord] = Field(default_factory=list)
    data_quality: RegistryDataQuality = Field(default_factory=RegistryDataQuality)
    synced_at: datetime | None = None
    upstream_warning: str | None = None


# ---------------------------------------------------------------------------
# Hospital (sim-hospital) — โรงพยาบาล ผู้ป่วย และการมารับบริการ (FHIR R4 อย่างย่อ)
# ---------------------------------------------------------------------------
HOSPITAL_CODE_PATTERN = re.compile(r"\A(\d{2})\d{3}\Z")
HOSPITAL_VILLAGE_CODE_PATTERN = re.compile(r"\A\d{8}\Z")


class HospitalOrganizationRecord(BaseModel):
    hospital_code: str
    province_code: str = ""
    name: str = Field(min_length=1)
    hospital_type: str = Field(min_length=1)
    province: str = Field(min_length=1)
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)
    beds: int | None = Field(default=None, ge=0)

    @field_validator("latitude", "longitude", "beds", mode="before")
    @classmethod
    def _reject_bool_numbers(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("ค่าพิกัดและจำนวนเตียงต้องไม่ใช่ boolean")
        return value

    @model_validator(mode="before")
    @classmethod
    def _validate_and_extract_province_code(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        hcode = data.get("hospital_code")
        if not isinstance(hcode, str):
            raise ValueError("hospital_code ต้องเป็นข้อความตัวเลข 5 หลัก")
        m = HOSPITAL_CODE_PATTERN.match(hcode)
        if not m:
            raise ValueError(f"hospital_code '{hcode}' ต้องเป็นตัวเลข 5 หลัก")
        extracted = m.group(1)
        given = data.get("province_code")
        if given not in (None, "") and given != extracted:
            raise ValueError(
                f"province_code '{given}' ไม่ตรงกับรหัสจังหวัด '{extracted}' ใน hospital_code '{hcode}'"
            )
        out = dict(data)
        out["province_code"] = extracted
        return out


class HospitalPatientRecord(BaseModel):
    patient_id: str = Field(min_length=3)
    hospital_code: str
    hn: str = Field(min_length=1)
    person_key: str = Field(min_length=1)
    gender: Literal["male", "female", "other", "unknown"] = "unknown"
    birth_date: date | None = None
    village_code: str | None = None
    insurance_scheme: str | None = None
    registered_date: date | None = None

    @field_validator("hospital_code", mode="before")
    @classmethod
    def _validate_hospital_code(cls, value: Any) -> str:
        if not isinstance(value, str) or not HOSPITAL_CODE_PATTERN.match(value):
            raise ValueError("hospital_code ต้องเป็นตัวเลข 5 หลัก")
        return value

    @field_validator("patient_id", "hn", "person_key", mode="before")
    @classmethod
    def _validate_required_strings(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("รหัสผู้ป่วยและ person_key ต้องเป็นข้อความ")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("รหัสผู้ป่วยและ person_key ต้องไม่ว่างเปล่า")
        return cleaned

    @field_validator("village_code", mode="before")
    @classmethod
    def _validate_village_code(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("village_code ต้องเป็นข้อความตัวเลข 8 หลักหรือ None")
        if value.strip() == "":
            return None
        if not HOSPITAL_VILLAGE_CODE_PATTERN.match(value):
            raise ValueError(f"village_code '{value}' ต้องเป็นตัวเลข 8 หลัก")
        return value

    @field_validator("insurance_scheme", mode="before")
    @classmethod
    def _normalize_insurance(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("สิทธิการรักษาต้องเป็นข้อความหรือ None")
        cleaned = value.strip()
        return cleaned if cleaned else None


class HospitalEncounterRecord(BaseModel):
    encounter_id: str = Field(min_length=1)
    hospital_code: str
    patient_id: str = Field(min_length=3)
    encounter_class: Literal["OPD", "ER", "IPD"]
    status: str = Field(min_length=1)
    start_time: datetime
    icd10_raw: str | None = None
    icd10_code: str | None = None
    diagnosis_th: str | None = None
    cost_baht: int | None = Field(default=None, ge=0)

    @field_validator("hospital_code", mode="before")
    @classmethod
    def _validate_hospital_code(cls, value: Any) -> str:
        if not isinstance(value, str) or not HOSPITAL_CODE_PATTERN.match(value):
            raise ValueError("hospital_code ต้องเป็นตัวเลข 5 หลัก")
        return value

    @field_validator("cost_baht", mode="before")
    @classmethod
    def _reject_bool_cost(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("ค่ารักษาต้องเป็นจำนวนเต็มหรือ None ไม่ใช่ boolean")
        return value


class HospitalIssue(BaseModel):
    record_key: str
    issue_type: Literal[
        "icd10_format_mixed",
        "invalid_icd10",
        "multi_hn_person",
        "person_demographics_conflict",
        "registered_before_birth",
        "village_out_of_province",
        "orphan_encounter",
        "out_of_year",
        "missing_value",
    ]
    count: int = 1
    detail: str


class HospitalOrganizationQuality(BaseModel):
    hospital_code: str
    patient_hn_count: int = Field(ge=0)
    encounter_count: int = Field(ge=0)
    dotted_icd10_count: int = Field(ge=0)
    undotted_icd10_count: int = Field(ge=0)


class HospitalDataQuality(BaseModel):
    nationwide_org_count: int = 0
    ubon_org_count: int = 0
    total_patient_hn_rows: int = 0
    unique_person_count: int = 0
    multi_hn_person_count: int = 0
    active_2025_hn_count: int = 0
    active_2025_person_count: int = 0
    registered_before_birth_count: int = 0
    ubon_prefix_village_hn_count: int = 0
    out_of_province_village_hn_count: int = 0
    total_encounter_rows: int = 0
    raw_distinct_icd10_count: int = 0
    normalized_distinct_icd10_count: int = 0
    organizations: List[HospitalOrganizationQuality] = Field(default_factory=list)
    issues: List[HospitalIssue] = Field(default_factory=list)


class HospitalUbonReportResponse(BaseModel):
    province: str = "อุบลราชธานี"
    year: int = 2025
    organizations: List[HospitalOrganizationRecord] = Field(default_factory=list)
    patients: List[HospitalPatientRecord] = Field(default_factory=list)
    encounters: List[HospitalEncounterRecord] = Field(default_factory=list)
    data_quality: HospitalDataQuality = Field(default_factory=HospitalDataQuality)
    synced_at: datetime | None = None
    upstream_warning: str | None = None


# ---------------------------------------------------------------------------
# Fire (sim-fire) — สถานีดับเพลิงและเหตุเพลิงไหม้รายเดือน (Legacy XML, ปี พ.ศ.)
# ---------------------------------------------------------------------------
FIRE_STATION_ID_PATTERN = re.compile(r"\AFS(\d{2})\d{2,}\Z")


class FireStationRecord(BaseModel):
    station_id: str
    province_code: str = ""
    station_name: str = Field(min_length=1)
    province_name_th: str = Field(min_length=1)
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)
    fire_engines: int = Field(ge=0)

    @field_validator("latitude", "longitude", "fire_engines", mode="before")
    @classmethod
    def _reject_bool_numbers(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("ค่าพิกัดและจำนวนรถดับเพลิงต้องไม่ใช่ boolean")
        return value

    @model_validator(mode="before")
    @classmethod
    def _validate_and_extract_province_code(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        sid = data.get("station_id")
        if not isinstance(sid, str):
            raise ValueError("station_id ต้องเป็นข้อความ")
        m = FIRE_STATION_ID_PATTERN.match(sid)
        if not m:
            raise ValueError(f"station_id '{sid}' ต้องตรงรูปแบบ FS<รหัสจังหวัด><ลำดับ>")
        extracted = m.group(1)
        given = data.get("province_code")
        if given not in (None, "") and given != extracted:
            raise ValueError(
                f"province_code '{given}' ไม่ตรงกับรหัสจังหวัด '{extracted}' ใน station_id '{sid}'"
            )
        out = dict(data)
        out["province_code"] = extracted
        return out


class FireIncidentRecord(BaseModel):
    incident_id: int = Field(ge=1)
    reported_at: datetime
    report_channel: str = Field(min_length=1)
    latitude: float = Field(ge=5.0, le=21.0)
    longitude: float = Field(ge=97.0, le=106.0)
    coords_swapped: bool = False
    province_name_th: str = Field(min_length=1)
    incident_type: str = Field(min_length=1)
    cause: str = Field(min_length=1)
    station_id: str
    response_minutes: float | None = Field(default=None, ge=0.0)
    duration_minutes: int = Field(ge=0)
    injuries: int = Field(ge=0)
    deaths: int = Field(ge=0)
    damage_baht: int = Field(ge=0)
    cluster_primary_id: int = Field(ge=1)
    is_duplicate_report: bool = False

    @field_validator(
        "incident_id",
        "latitude",
        "longitude",
        "response_minutes",
        "duration_minutes",
        "injuries",
        "deaths",
        "damage_baht",
        "cluster_primary_id",
        mode="before",
    )
    @classmethod
    def _reject_bool_numbers(cls, value: Any) -> Any:
        if isinstance(value, bool):
            raise ValueError("ค่าตัวเลขในรายงานเพลิงไหม้ต้องไม่ใช่ boolean")
        return value

    @field_validator("station_id", mode="before")
    @classmethod
    def _validate_station_id(cls, value: Any) -> str:
        if not isinstance(value, str) or not FIRE_STATION_ID_PATTERN.match(value):
            raise ValueError("station_id ต้องตรงรูปแบบ FS<รหัสจังหวัด><ลำดับ>")
        return value

    @field_validator("reported_at")
    @classmethod
    def _require_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reported_at ต้องระบุเขตเวลา (timezone-aware)")
        return value


class FireIssue(BaseModel):
    record_key: str
    issue_type: Literal[
        "swapped_coordinates",
        "duplicate_incident_report",
        "missing_response_minutes",
        "zero_incident_month",
        "orphan_station_reference",
    ]
    count: int = 1
    detail: str


class FireStationQuality(BaseModel):
    station_id: str
    raw_report_count: int = Field(ge=0)
    unique_event_count: int = Field(ge=0)
    duplicate_report_count: int = Field(ge=0)
    missing_response_count: int = Field(ge=0)
    swapped_coords_count: int = Field(ge=0)


class FireDataQuality(BaseModel):
    expected_months: int = 12
    fetched_months: int = 0
    nationwide_station_count: int = 0
    ubon_station_count: int = 0
    nationwide_incident_rows: int = 0
    raw_incident_rows: int = 0
    unique_event_count: int = 0
    duplicate_report_rows: int = 0
    swapped_coords_rows: int = 0
    raw_missing_response_rows: int = 0
    primary_missing_response_events: int = 0
    stations: List[FireStationQuality] = Field(default_factory=list)
    issues: List[FireIssue] = Field(default_factory=list)


class FireUbonReportResponse(BaseModel):
    province: str = "อุบลราชธานี"
    year: int = 2025
    year_be: int = 2568
    stations: List[FireStationRecord] = Field(default_factory=list)
    incidents: List[FireIncidentRecord] = Field(default_factory=list)
    data_quality: FireDataQuality = Field(default_factory=FireDataQuality)
    synced_at: datetime | None = None
    upstream_warning: str | None = None
