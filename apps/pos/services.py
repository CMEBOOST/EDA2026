import calendar
import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

from django.core.cache import cache
from django.db import transaction
from pydantic import ValidationError

from core.http_client import http_client
from core.schemas import (
    PosCustomerRecord,
    PosProductRecord,
    PosStoreRecord,
    PosTransactionRecord,
    PosUbonReportResponse,
)
from core.settings import settings

from .models import PosCustomer, PosProduct, PosStore, PosSyncMeta, PosTransaction

logger = logging.getLogger(__name__)

UBON_PROVINCE_CODE = "34"
TH_TZ = timezone(timedelta(hours=7))
POS_CACHE_TIMEOUT = 60 * 15
POS_DB_FALLBACK_CACHE_TIMEOUT = 60
MAX_CURSOR_PAGES = 100
MAX_429_RETRIES = 2
RATE_LIMIT_RETRY_DELAY_SEC = 5.0


def _cache_key(province_code: str, year: int) -> str:
    return f"pos:province_{province_code}:year_{year}:v1"


def _sanitize_error(message: str) -> str:
    sanitized = message
    api_key = settings.X_API_Key
    if api_key and api_key in sanitized:
        sanitized = sanitized.replace(api_key, "[REDACTED]")
    if len(sanitized) > 240:
        sanitized = sanitized[:240] + "..."
    return sanitized


def _get_json_with_retry(
    url: str,
    headers: dict[str, str],
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    last_exc: Exception | None = None
    for attempt in range(MAX_429_RETRIES + 1):
        try:
            resp = http_client.get(url, params=params, headers=headers)
            data = resp.json()
            if not isinstance(data, dict):
                raise ValueError(f"รูปแบบ JSON จาก {url} ไม่ใช่ object")
            return data
        except RuntimeError as exc:
            last_exc = exc
            if "HTTP Error 429" in str(exc) and attempt < MAX_429_RETRIES:
                time.sleep(RATE_LIMIT_RETRY_DELAY_SEC * (attempt + 1))
                continue
            raise
        except ValueError as exc:
            raise ValueError(f"แปลงข้อมูล JSON จาก {url} ไม่สำเร็จ") from exc

    assert last_exc is not None
    raise last_exc


def _fetch_cursor_items(
    url: str,
    headers: dict[str, str],
    base_params: dict[str, Any],
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    seen_cursors: set[str] = set()
    cursor: str | None = None

    for _ in range(MAX_CURSOR_PAGES):
        params = dict(base_params)
        if cursor is not None:
            params["cursor"] = cursor

        payload = _get_json_with_retry(url, headers=headers, params=params)
        if "data" not in payload or not isinstance(payload["data"], list):
            raise ValueError(f"ข้อมูลจาก {url} ไม่มีฟิลด์ data ที่เป็นรายการ")
        batch = payload["data"]
        if not batch:
            break

        for item in batch:
            if not isinstance(item, dict):
                raise ValueError(f"รายการย่อยจาก {url} ไม่ใช่ JSON object")
            collected.append(item)

        next_cursor = payload.get("next_cursor")
        if not next_cursor or not isinstance(next_cursor, str):
            break
        if next_cursor in seen_cursors:
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor

    return collected


def _fetch_pos_ubon_from_api(
    province_code: str,
    year: int,
) -> PosUbonReportResponse:
    base_url = settings.service_pos.rstrip("/")
    headers = {"X-API-Key": settings.X_API_Key}

    # 1. สาขาในจังหวัดอุบลราชธานี (province_code == "34")
    stores_payload = _get_json_with_retry(f"{base_url}/v1/stores", headers=headers)
    raw_stores = stores_payload.get("data")
    if not isinstance(raw_stores, list):
        raise ValueError("ข้อมูล /v1/stores ไม่มีฟิลด์ data ที่เป็นรายการ")

    ubon_stores = [
        PosStoreRecord.model_validate(s)
        for s in raw_stores
        if isinstance(s, dict) and str(s.get("province_code")) == province_code
    ]
    if not ubon_stores:
        raise ValueError(f"ไม่พบสาขา POS ของรหัสจังหวัด {province_code}")

    # 2. แค็ตตาล็อกสินค้าทั้งหมด
    products_payload = _get_json_with_retry(f"{base_url}/v1/products", headers=headers)
    raw_products = products_payload.get("data")
    if not isinstance(raw_products, list):
        raise ValueError("ข้อมูล /v1/products ไม่มีฟิลด์ data ที่เป็นรายการ")
    products = [
        PosProductRecord.model_validate(p)
        for p in raw_products
        if isinstance(p, dict)
    ]

    # 3. สมาชิกทั้งหมด คัดกรองเฉพาะคนอุบลราชธานี (province_code == "34")
    raw_customers = _fetch_cursor_items(
        f"{base_url}/v1/customers",
        headers=headers,
        base_params={"limit": 500},
    )
    seen_cust_ids: set[str] = set()
    ubon_customers: list[PosCustomerRecord] = []
    for c in raw_customers:
        if str(c.get("province_code")) != province_code:
            continue
        rec = PosCustomerRecord.model_validate(c)
        if rec.customer_id not in seen_cust_ids:
            seen_cust_ids.add(rec.customer_id)
            ubon_customers.append(rec)

    # 4. ใบเสร็จของสาขาในจังหวัดอุบลราชธานี ตลอดทั้ง 12 เดือนของปีที่ระบุ (ช่วงละไม่เกิน 31 วัน)
    seen_txn_ids: set[int] = set()
    transactions: list[PosTransactionRecord] = []
    for store in ubon_stores:
        for month in range(1, 13):
            last_day = calendar.monthrange(year, month)[1]
            start_str = date(year, month, 1).isoformat()
            end_str = date(year, month, last_day).isoformat()
            raw_txs = _fetch_cursor_items(
                f"{base_url}/v1/transactions",
                headers=headers,
                base_params={
                    "start": start_str,
                    "end": end_str,
                    "store_code": store.store_code,
                    "limit": 500,
                },
            )
            for tx in raw_txs:
                tx_rec = PosTransactionRecord.model_validate(tx)
                if tx_rec.txn_id not in seen_txn_ids:
                    seen_txn_ids.add(tx_rec.txn_id)
                    transactions.append(tx_rec)

    return PosUbonReportResponse(
        province_code=province_code,
        year=year,
        stores=ubon_stores,
        products=products,
        customers=ubon_customers,
        transactions=transactions,
    )


def _save_pos_to_db(report: PosUbonReportResponse) -> PosUbonReportResponse:
    store_codes = [s.store_code for s in report.stores]
    th_start = datetime(report.year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(report.year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)

    with transaction.atomic():
        PosStore.objects.filter(province_code=report.province_code).delete()
        PosStore.objects.bulk_create(
            [PosStore(**s.model_dump()) for s in report.stores],
            batch_size=100,
        )

        PosProduct.objects.all().delete()
        PosProduct.objects.bulk_create(
            [PosProduct(**p.model_dump()) for p in report.products],
            batch_size=200,
        )

        PosCustomer.objects.filter(province_code=report.province_code).delete()
        PosCustomer.objects.bulk_create(
            [PosCustomer(**c.model_dump()) for c in report.customers],
            batch_size=500,
        )

        PosTransaction.objects.filter(
            store_code__in=store_codes,
            txn_time__gte=th_start,
            txn_time__lt=th_end,
        ).delete()
        if report.transactions:
            txn_ids = [t.txn_id for t in report.transactions]
            for idx in range(0, len(txn_ids), 500):
                PosTransaction.objects.filter(
                    txn_id__in=txn_ids[idx : idx + 500]
                ).delete()
            PosTransaction.objects.bulk_create(
                [PosTransaction(**t.model_dump()) for t in report.transactions],
                batch_size=500,
            )

        meta, _ = PosSyncMeta.objects.update_or_create(
            province_code=report.province_code,
            year=report.year,
            defaults={
                "store_count": len(report.stores),
                "product_count": len(report.products),
                "customer_count": len(report.customers),
                "transaction_count": len(report.transactions),
            },
        )

    return report.model_copy(update={"synced_at": meta.synced_at})


def _load_pos_from_db(
    province_code: str,
    year: int,
    upstream_warning: str | None = None,
) -> PosUbonReportResponse | None:
    meta = PosSyncMeta.objects.filter(
        province_code=province_code,
        year=year,
    ).first()
    if meta is None:
        return None

    db_stores = list(
        PosStore.objects.filter(province_code=province_code).order_by("store_code")
    )
    if not db_stores and meta.store_count > 0:
        return None

    store_codes = [s.store_code for s in db_stores]
    db_products = list(PosProduct.objects.order_by("sku"))
    db_customers = list(
        PosCustomer.objects.filter(province_code=province_code).order_by("customer_id")
    )
    th_start = datetime(year, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    th_end = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=TH_TZ)
    db_txs = list(
        PosTransaction.objects.filter(
            store_code__in=store_codes,
            txn_time__gte=th_start,
            txn_time__lt=th_end,
        ).order_by("txn_time", "txn_id")
    )

    return PosUbonReportResponse(
        province_code=province_code,
        year=year,
        stores=[
            PosStoreRecord(
                store_code=s.store_code,
                store_name=s.store_name,
                store_type=s.store_type,
                province_code=s.province_code,
                size_sqm=s.size_sqm,
                open_date=s.open_date,
                registry_branch_no=s.registry_branch_no,
            )
            for s in db_stores
        ],
        products=[
            PosProductRecord(
                sku=p.sku,
                product_name=p.product_name,
                category=p.category,
                unit_price=p.unit_price,
                unit_cost=p.unit_cost,
            )
            for p in db_products
        ],
        customers=[
            PosCustomerRecord(
                customer_id=c.customer_id,
                gender=c.gender,
                birth_year=c.birth_year,
                province_code=c.province_code,
                signup_date=c.signup_date,
                member_tier=c.member_tier,
                monthly_income=c.monthly_income,
                village_code=c.village_code,
            )
            for c in db_customers
        ],
        transactions=[
            PosTransactionRecord(
                txn_id=t.txn_id,
                txn_time=t.txn_time.astimezone(TH_TZ),
                store_code=t.store_code,
                customer_id=t.customer_id,
                channel=t.channel,
                payment_method=t.payment_method,
                basket_size=t.basket_size,
                total_amount=t.total_amount,
            )
            for t in db_txs
        ],
        synced_at=meta.synced_at,
        upstream_warning=upstream_warning,
    )


def get_pos_ubon_data(
    year: int = 2025,
    force_refresh: bool = False,
) -> tuple[PosUbonReportResponse, str]:
    """ดึงข้อมูล POS ของจังหวัดอุบลราชธานี (รหัส 34) แบบประหยัดโควต้า API: Cache -> SQLite -> Live API Sync"""
    province_code = UBON_PROVINCE_CODE
    key = _cache_key(province_code, year)

    if not force_refresh:
        cached = cache.get(key)
        if cached is not None:
            return cached, "cache"

        existing_db = _load_pos_from_db(province_code=province_code, year=year)
        if existing_db is not None:
            cache.set(key, existing_db, timeout=POS_CACHE_TIMEOUT)
            return existing_db, "database"

    try:
        fetched = _fetch_pos_ubon_from_api(province_code=province_code, year=year)
        saved = _save_pos_to_db(fetched)
        cache.set(key, saved, timeout=POS_CACHE_TIMEOUT)
        return saved, "api"
    except (RuntimeError, ValidationError, ValueError) as exc:
        if isinstance(exc, ValidationError):
            raw_msg = f"ข้อมูล POS ไม่ผ่านการตรวจสอบ Schema ({exc.error_count()} จุด)"
        else:
            raw_msg = str(exc)
        safe_reason = _sanitize_error(raw_msg)
        logger.warning(
            "ไม่สามารถดึงข้อมูล POS สดได้ (%s): กำลังตรวจสอบข้อมูลสำรองในฐานข้อมูล",
            safe_reason,
        )
        warning_msg = (
            f"ดึงข้อมูล POS สดจาก API ไม่สำเร็จ ({safe_reason}) — แสดงข้อมูลสำรองล่าสุดจากฐานข้อมูล"
        )
        fallback = _load_pos_from_db(
            province_code=province_code,
            year=year,
            upstream_warning=warning_msg,
        )
        if fallback is not None:
            cache.set(key, fallback, timeout=POS_DB_FALLBACK_CACHE_TIMEOUT)
            return fallback, "database"

        raise RuntimeError(
            f"ไม่สามารถดึงข้อมูล POS จังหวัดอุบลราชธานีได้ ({safe_reason}) และยังไม่มีข้อมูลสำรองในฐานข้อมูล"
        ) from exc
