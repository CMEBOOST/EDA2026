from typing import List, Optional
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