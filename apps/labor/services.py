from django.http import response
import httpx
from core.settings import settings
from core.schemas import LaborApiResponse


#ทดสอบดึง api

def get_labor_companies(offset: int = 0, limit: int = 20) -> LaborApiResponse:
    base_url = settings.service_labor.rstrip("/")
    url = f"{base_url}/api/companies"
    params = {
        "province": "อุบลราชธานี",
        "offset": offset,
        "limit": limit,
    }
    response = httpx.get(
        url,
        auth=(settings.X_API_Key, settings.client_secret),
        params=params,
        timeout=settings.api_timeout,
    )
    response.raise_for_status()
    # นำ JSON dict ไป Validate ผ่าน Pydantic Schema
    raw_data = response.json()
    validated_data = LaborApiResponse.model_validate(raw_data)
    
    return validated_data


#ทดสอบ
# if __name__ == "__main__":
#     data = get_labor_companies(limit=2)
#     print(f"Total companies: {data.total}")
#     for company in data.companies:
#         print(f"- {company.company_name_th} (พิกัด: {company.location.lat}, {company.location.lon})")
#         print(f"  มีข้อมูลตัวอย่างลูกจ้าง: {len(company.workers)} คน")