from core.http_client import http_client
from core.settings import settings
from core.schemas import LaborApiResponse
from django.core.cache import cache


def get_labor_companies(offset: int = 0, limit: int = 20) -> tuple[LaborApiResponse, str]:
    # ผูก cache key กับ offset และ limit
    cache_key = f"labor:companies:offset_{offset}:limit_{limit}:v1"
    cached_data = cache.get(cache_key)

    if cached_data is not None:
        return cached_data, "cache"
    
    base_url = settings.service_labor.rstrip("/")
    url = f"{base_url}/api/companies"
    params = {
        "province": "อุบลราชธานี",
        "offset": offset,
        "limit": limit,
    }
    
    auth = (settings.X_API_Key, settings.client_secret)
    # เรียกผ่าน shared client
    response = http_client.get(url, params=params, auth=auth)
    
    # Validate รอบเดียว
    validated_data = LaborApiResponse.model_validate(response.json())
    cache.set(cache_key, validated_data, timeout=60 * 10)
    return validated_data, "api"
