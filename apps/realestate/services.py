import logging
import time
from urllib.parse import urljoin

from django.core.cache import cache
from django.db import transaction
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import (
    RealEstateChallenge,
    RealEstateListingRecord,
    RealEstateListingsResponse,
)
from core.settings import settings

from .models import RealEstateChallengeMeta, RealEstateListing
from .parsers import (
    has_next_page_html,
    parse_challenge_html,
    parse_listing_detail_html,
    parse_listing_links_html,
)

logger = logging.getLogger(__name__)

REALESTATE_CHALLENGE_CACHE_KEY = "realestate:challenge:v2"
REALESTATE_LISTINGS_CACHE_KEY = "realestate:listings:v3"
REALESTATE_CHALLENGE_CACHE_TIMEOUT = 24 * 60 * 60
REALESTATE_LISTINGS_CACHE_TIMEOUT = 15 * 60
REALESTATE_DB_FALLBACK_CACHE_TIMEOUT = 60
MAX_LISTING_PAGES = 20
DETAIL_FETCH_DELAY_SEC = 0.15


def _sanitize_error(message: str) -> str:
    sanitized = message
    api_key = settings.X_API_Key
    if api_key and api_key in sanitized:
        sanitized = sanitized.replace(api_key, "[REDACTED]")
    if len(sanitized) > 240:
        sanitized = sanitized[:240] + "..."
    if "HTTP Error 409" in sanitized or "HTTP Error 429" in sanitized:
        return f"API ติดจำกัดความถี่ (Rate Limit — รอประมาณ 1 นาทีแล้วลองใหม่): {sanitized}"
    return sanitized


def _save_challenge_to_db(challenge: RealEstateChallenge) -> RealEstateChallenge:
    payload = challenge.model_dump(exclude={"synced_at", "upstream_warning"})
    meta, _ = RealEstateChallengeMeta.objects.update_or_create(
        key="default",
        defaults={"challenge": payload},
    )
    return challenge.model_copy(update={"synced_at": meta.synced_at})


def _load_challenge_from_db(upstream_warning: str) -> RealEstateChallenge | None:
    meta = RealEstateChallengeMeta.objects.filter(key="default").first()
    if meta is None or not meta.challenge:
        return None
    chall = RealEstateChallenge.model_validate(meta.challenge)
    return chall.model_copy(
        update={
            "synced_at": meta.synced_at,
            "upstream_warning": upstream_warning,
        }
    )


def _save_listings_to_db(
    listings: list[RealEstateListingRecord],
) -> RealEstateListingsResponse:
    kept_ids = [item.listing_id for item in listings]

    with transaction.atomic():
        RealEstateListing.objects.exclude(listing_id__in=kept_ids).delete()

        for item in listings:
            RealEstateListing.objects.update_or_create(
                listing_id=item.listing_id,
                defaults={
                    "title": item.title,
                    "rent_baht": item.rent_baht,
                    "area_sqm": item.area_sqm,
                    "floors": item.floors,
                    "width_m": item.width_m,
                    "parking_slots": item.parking_slots,
                    "parking_text": item.parking_text,
                    "available_from": item.available_from,
                    "address": item.address,
                    "latitude": item.latitude,
                    "longitude": item.longitude,
                    "map_url": item.map_url,
                },
            )

        meta, _ = RealEstateChallengeMeta.objects.get_or_create(key="default")
        meta.total_listings = len(listings)
        meta.save(update_fields=["total_listings", "synced_at"])

    ordered = sorted(listings, key=lambda x: x.listing_id)
    return RealEstateListingsResponse(
        listings=ordered,
        synced_at=meta.synced_at,
    )


def _load_listings_from_db(
    upstream_warning: str,
) -> RealEstateListingsResponse | None:
    db_rows = list(RealEstateListing.objects.order_by("listing_id"))
    if not db_rows:
        return None

    meta = RealEstateChallengeMeta.objects.filter(key="default").first()
    synced_at = meta.synced_at if meta else db_rows[0].updated_at

    records = [
        RealEstateListingRecord(
            listing_id=r.listing_id,
            title=r.title,
            rent_baht=r.rent_baht,
            area_sqm=r.area_sqm,
            floors=r.floors,
            width_m=r.width_m,
            parking_slots=r.parking_slots,
            parking_text=r.parking_text,
            available_from=r.available_from,
            address=r.address,
            latitude=r.latitude,
            longitude=r.longitude,
            map_url=r.map_url,
        )
        for r in db_rows
    ]

    return RealEstateListingsResponse(
        listings=records,
        synced_at=synced_at,
        upstream_warning=upstream_warning,
    )


def get_realestate_challenge(
    force_refresh: bool = False,
) -> tuple[RealEstateChallenge, str]:
    if not force_refresh:
        cached = cache.get(REALESTATE_CHALLENGE_CACHE_KEY)
        if cached is not None:
            return cached, "cache"

    base_url = settings.service_realestate.rstrip("/")
    headers = {"X-API-Key": settings.X_API_Key}

    try:
        response = http_client.get(base_url, headers=headers)
        parsed = parse_challenge_html(response.text)
        saved = _save_challenge_to_db(parsed)
        cache.set(
            REALESTATE_CHALLENGE_CACHE_KEY,
            saved,
            timeout=REALESTATE_CHALLENGE_CACHE_TIMEOUT,
        )
        return saved, "api"
    except (RuntimeError, ValidationError, ValueError) as exc:
        safe_reason = _sanitize_error(str(exc))
        logger.warning(
            "ไม่สามารถดึงหน้าโจทย์ Real Estate สดได้ (%s): กำลังตรวจสอบข้อมูลสำรองในฐานข้อมูล",
            safe_reason,
        )
        fb = _load_challenge_from_db(
            upstream_warning=f"ดึงโจทย์สดไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองจากฐานข้อมูล"
        )
        if fb is not None:
            cache.set(
                REALESTATE_CHALLENGE_CACHE_KEY,
                fb,
                timeout=REALESTATE_DB_FALLBACK_CACHE_TIMEOUT,
            )
            return fb, "database"
        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลโจทย์ Real Estate ได้ ({safe_reason}) และไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from exc


def get_realestate_listings(
    force_refresh: bool = False,
) -> tuple[RealEstateListingsResponse, str]:
    if not force_refresh:
        cached = cache.get(REALESTATE_LISTINGS_CACHE_KEY)
        if cached is not None:
            return cached, "cache"

    base_url = settings.service_realestate.rstrip("/")
    headers = {"X-API-Key": settings.X_API_Key}

    try:
        seen_ids: set[str] = set()
        collected: list[RealEstateListingRecord] = []

        for page in range(1, MAX_LISTING_PAGES + 1):
            list_url = f"{base_url}/listings"
            page_resp = http_client.get(
                list_url,
                params={"page": page},
                headers=headers,
            )
            hrefs = parse_listing_links_html(page_resp.text)
            if not hrefs:
                break

            new_in_page = 0
            for href in hrefs:
                lid = href.rstrip("/").split("/")[-1].strip()
                if not lid or lid in seen_ids:
                    continue
                seen_ids.add(lid)
                new_in_page += 1

                detail_url = urljoin(f"{base_url}/", href.lstrip("/"))
                detail_resp = http_client.get(detail_url, headers=headers)
                record = parse_listing_detail_html(detail_resp.text, listing_id=lid)
                if record.listing_id not in seen_ids or record.listing_id == lid:
                    seen_ids.add(record.listing_id)
                    if all(x.listing_id != record.listing_id for x in collected):
                        collected.append(record)
                time.sleep(DETAIL_FETCH_DELAY_SEC)

            if new_in_page == 0 or not has_next_page_html(page_resp.text, page + 1):
                break

        if not collected:
            raise ValueError("ไม่พบรายการประกาศห้องเช่าจากหน้าเว็บไซต์ต้นทาง")

        saved_response = _save_listings_to_db(collected)
        cache.set(
            REALESTATE_LISTINGS_CACHE_KEY,
            saved_response,
            timeout=REALESTATE_LISTINGS_CACHE_TIMEOUT,
        )
        return saved_response, "api"

    except (RuntimeError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูลประกาศไม่ผ่านเกณฑ์ตรวจสอบ ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = _sanitize_error(raw_msg)
        logger.warning(
            "ไม่สามารถดึงประกาศ Real Estate สดได้ (%s): กำลังตรวจสอบข้อมูลสำรองในฐานข้อมูล",
            safe_reason,
        )
        warning_msg = (
            f"ดึงข้อมูลประกาศสดจาก API ไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
        )
        fallback = _load_listings_from_db(upstream_warning=warning_msg)
        if fallback is not None:
            cache.set(
                REALESTATE_LISTINGS_CACHE_KEY,
                fallback,
                timeout=REALESTATE_DB_FALLBACK_CACHE_TIMEOUT,
            )
            return fallback, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูลประกาศ Real Estate ได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from exc


def getChallenge(force_refresh: bool = False) -> dict:
    """Backward-compatible helper คืน dict ของโจทย์"""
    challenge, _ = get_realestate_challenge(force_refresh=force_refresh)
    return challenge.model_dump()


def getData(force_refresh: bool = False) -> tuple[list[dict], str]:
    """Backward-compatible helper คืน list[dict] สำหรับหน้าเว็บ"""
    resp, source = get_realestate_listings(force_refresh=force_refresh)
    return [item.to_template_dict() for item in resp.listings], source
