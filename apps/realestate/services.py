import re
import time
from urllib.parse import urljoin
import logging

import httpx
from bs4 import BeautifulSoup
from django.core.cache import cache

from core.settings import settings

from .models import Realestate_model

logger = logging.getLogger(__name__)

data_from = None
def getChallenge() -> dict:
    cache_key = "realestate:challenge:v1"
    cached_data = cache.get(cache_key)

    if cached_data is not None:
        return cached_data
    
    response = httpx.get(
        settings.service_realestate,
        headers={"X-API-Key": settings.X_API_Key},
        timeout=settings.api_timeout,
    )

    if response.status_code == 409:
        raise RuntimeError(
            "Real Estate API rate limit: รออย่างน้อย 1 นาทีแล้วลองใหม่"
        )

    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    title = soup.select_one("h2")
    brief = soup.select_one("div.brief")
    brief_paragraphs = (
        [paragraph.get_text(" ", strip=True) for paragraph in brief.select("p")]
        if brief
        else []
    )

    sections = {}
    for heading in soup.select("h3"):
        heading_text = heading.get_text(" ", strip=True)
        content = []

        for sibling in heading.find_next_siblings():
            if sibling.name == "h3":
                break

            if sibling.name in {"p", "ol", "ul"}:
                if sibling.name in {"ol", "ul"}:
                    content.extend(
                        item.get_text(" ", strip=True)
                        for item in sibling.select("li")
                    )
                elif heading_text != "สิ่งที่ต้องส่ง":
                    content.append(sibling.get_text(" ", strip=True))

        sections[heading_text] = content

    challenge = {
        "title": title.get_text(" ", strip=True) if title else None,
        "brief": brief_paragraphs,
        "sections": sections,
        "deliverables": sections.get("สิ่งที่ต้องส่ง", []),
        "criteria": sections.get("เกณฑ์ตัดสิน", []),
        "data_requirements": sections.get("ข้อมูล", []),
    }

    cache.set(cache_key, challenge, timeout=24 * 60 * 60)
    Realestate_model.objects.update_or_create(
        pk=1,
        defaults={"challenge": challenge}
    )
    data_from = "API"
    return challenge


def getData() -> tuple[list[dict], str]:
    cache_key = "realestate:listings:v2"
    cached_data = cache.get(cache_key)

    if cached_data is not None:
        return cached_data, "cache"

    try:
        headers = {"X-API-Key": settings.X_API_Key}
        all_listings = []

        for page in range(1, 4):
            url = f"{settings.service_realestate}/listings"

            response = httpx.get(
                url,
                params={"page": page},
                headers=headers,
                timeout=settings.api_timeout,
            )

            if response.status_code == 409:
                raise RuntimeError(
                    "Real Estate API rate limit: รออย่างน้อย 1 นาทีแล้วลองใหม่"
                )

            response.raise_for_status()

            soup = BeautifulSoup(response.text, "html.parser")
            cards = soup.select("div.card")

            if not cards:
                break

            for card in cards:
                detail_link = card.select_one("a[href^='/listings/']")
                if detail_link is None:
                    continue

                detail_url = urljoin(
                    settings.service_realestate,
                    detail_link["href"],
                )

                detail_response = httpx.get(
                    detail_url,
                    headers=headers,
                    timeout=settings.api_timeout,
                )

                if detail_response.status_code == 409:
                    raise RuntimeError(
                        "Real Estate API rate limit: รออย่างน้อย 1 นาทีแล้วลองใหม่"
                    )

                detail_response.raise_for_status()

                detail = BeautifulSoup(
                    detail_response.text,
                    "html.parser",
                )

                properties = {}

                for row in detail.select("table.spec tr"):
                    cells = row.find_all(["th", "td"])

                    if len(cells) >= 2:
                        label = cells[0].get_text(" ", strip=True).rstrip(":")
                        value = cells[1].get_text(" ", strip=True)
                        properties[label] = value

                listing_id = detail_link["href"].rstrip("/").split("/")[-1]

                coordinate_link = detail.select_one(
                    ".map a, a[href*='google.com/maps']"
                )

                latitude = None
                longitude = None

                if coordinate_link:
                    href = coordinate_link.get("href", "")
                    coordinates = re.search(
                        r"[?&]q=([0-9.-]+),([0-9.-]+)",
                        href,
                    )

                    if coordinates:
                        latitude = coordinates.group(1)
                        longitude = coordinates.group(2)

                map_frame = detail.select_one("div.map iframe")
                map_url = map_frame["src"] if map_frame else None

                all_listings.append({
                    "id": listing_id,
                    "title": (
                        detail.select_one("h1").get_text(" ", strip=True)
                        if detail.select_one("h1")
                        else None
                    ),
                    "rent": properties.get("ค่าเช่า"),
                    "area": properties.get("พื้นที่ใช้สอย"),
                    "floor": properties.get("จำนวนชั้น"),
                    "width": properties.get("หน้ากว้าง"),
                    "parking": properties.get("ที่จอดรถ"),
                    "available_from": properties.get("ว่างตั้งแต่"),
                    "address": properties.get("ที่ตั้ง"),
                    "latitude": latitude,
                    "longitude": longitude,
                    "map_url": map_url,
                })

                time.sleep(0.2)


        cache.set(cache_key, all_listings, timeout=15 * 60)

        Realestate_model.objects.update_or_create(
            pk=1,
            defaults={"data": all_listings}
        )

        return all_listings, "api"
    except Exception as exc:
        logger.warning(f"ไม่สามารถดึงข้อมูล Real Estate สดได้: {exc} กำลังลองดึงข้อมูลสำรองจาก DB")
        # 3. Fallback: ค้นหาแถวสำรองใน Database
        record = Realestate_model.objects.filter(pk=1).first()
        
        # ถ้ามีข้อมูลสำรอง และไม่ใช่ลิสต์ว่าง
        if record and record.data:
            # เก็บเข้า cache สั้นๆ (เช่น 1 นาที) เพื่อไม่ให้ทุก request วิ่งมากวน DB และ API ซ้ำๆ ในช่วงที่ติด Rate limit
            cache.set(cache_key, record.data, timeout=60)
            return record.data, "database"
        # ถ้าใน DB ก็ไม่มีข้อมูลสำรองเลย (เช่น รันระบบครั้งแรกสุด) ให้ Raise Error ออกไป
        raise RuntimeError("ไม่สามารถดึงข้อมูลสดได้ และไม่มีข้อมูลสำรองในฐานข้อมูล") from exc