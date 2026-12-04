from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field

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
