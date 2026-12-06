# core/http_client.py
from typing import Any, Mapping, Optional, Tuple
import httpx
from core.settings import settings


class HttpClient:
    """Shared HTTP Client สำหรับทุก App ในโปรเจกต์"""

    def __init__(self, timeout: Optional[float] = None):
        self.timeout = timeout or settings.api_timeout

    def get(
        self,
        url: str,
        params: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
        auth: Optional[Tuple[str, str]] = None,
    ) -> httpx.Response:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.get(url, params=params, headers=headers, auth=auth)
                
                # ตรวจสอบ 4xx / 5xx อัตโนมัติ
                response.raise_for_status()
                return response

        except httpx.TimeoutException as exc:
            raise RuntimeError(f"Request timeout ไปยัง {url}: ใช้เวลาเกิน {self.timeout} วินาที") from exc
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"HTTP Error {exc.response.status_code} จาก {url}: {exc.response.text}"
            ) from exc
        except httpx.RequestError as exc:
            raise RuntimeError(f"Network error ขณะเชื่อมต่อไปยัง {url}: {exc}") from exc

    def post(
        self,
        url: str,
        data: Optional[Mapping[str, Any]] = None,
        json: Optional[Any] = None,
        headers: Optional[Mapping[str, str]] = None,
        auth: Optional[Tuple[str, str]] = None,
    ) -> httpx.Response:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(
                    url,
                    data=data,
                    json=json,
                    headers=headers,
                    auth=auth,
                )
                response.raise_for_status()
                return response

        except httpx.TimeoutException as exc:
            raise RuntimeError(f"Request timeout ไปยัง {url}: ใช้เวลาเกิน {self.timeout} วินาที") from exc
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"HTTP Error {exc.response.status_code} จาก {url}: {exc.response.text}"
            ) from exc
        except httpx.RequestError as exc:
            raise RuntimeError(f"Network error ขณะเชื่อมต่อไปยัง {url}: {exc}") from exc


# สร้าง instance กลางไว้ให้ทุก app ดึงไปใช้
http_client = HttpClient()