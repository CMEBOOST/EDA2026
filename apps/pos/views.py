import logging
from collections import defaultdict
from datetime import timedelta, timezone
from typing import Any

from django.db import DatabaseError
from django.shortcuts import render
from pydantic import ValidationError

from apps.registry import services as registry_services
from core.schemas import PosStoreRecord, PosUbonReportResponse
from core.settings import settings

from . import services

logger = logging.getLogger(__name__)

UBON_PROVINCE_TH = "อุบลราชธานี"
UBON_PROVINCE_CODE = "34"
TH_TZ = timezone(timedelta(hours=7))
THAI_MONTHS = [
    "ม.ค.",
    "ก.พ.",
    "มี.ค.",
    "เม.ย.",
    "พ.ค.",
    "มิ.ย.",
    "ก.ค.",
    "ส.ค.",
    "ก.ย.",
    "ต.ค.",
    "พ.ย.",
    "ธ.ค.",
]
TIER_ORDER = ["standard", "silver", "gold", "business"]
PAYMENT_LABELS = {
    "qr_promptpay": "QR PromptPay",
    "credit_card": "บัตรเครดิต (Credit Card)",
    "cash": "เงินสด (Cash)",
    "debit_card": "บัตรเดบิต (Debit Card)",
    "bank_transfer": "โอนผ่านบัญชีธนาคาร",
}


def _sanitize_text(text: str) -> str:
    api_key = settings.X_API_Key
    if api_key and api_key in text:
        return text.replace(api_key, "[REDACTED]")
    return text


def _get_pos_store_location(
    store: PosStoreRecord | None,
    year: int,
) -> tuple[dict[str, Any] | None, str | None]:
    if store is None or store.province_code != UBON_PROVINCE_CODE:
        return None, "ไม่พบสาขา POS ในจังหวัดอุบลราชธานีสำหรับแสดงตำแหน่ง"
    if not store.registry_branch_no:
        return None, "ไม่มีรหัสสาขาทะเบียนสำหรับยืนยันตำแหน่งร้าน POS"

    try:
        registry_report, _ = registry_services.get_registry_ubon_data(
            year=year,
            force_refresh=False,
        )
    except (RuntimeError, DatabaseError, ValidationError, ValueError) as exc:
        logger.warning(
            "ไม่สามารถยืนยันตำแหน่งสาขา POS จาก Registry ได้: %s",
            _sanitize_text(str(exc)),
        )
        return None, "ไม่สามารถยืนยันตำแหน่งสาขาจากทะเบียนพาณิชย์ได้ในขณะนี้"

    matches = [
        establishment
        for establishment in registry_report.establishments
        if establishment.branch_no == store.registry_branch_no
        and establishment.province == UBON_PROVINCE_TH
        and establishment.is_active
    ]
    if not matches:
        return (
            None,
            f"ไม่พบสาขาทะเบียน {store.registry_branch_no} ในจังหวัดอุบลราชธานี",
        )
    if len(matches) > 1:
        return (
            None,
            f"พบสาขาทะเบียน {store.registry_branch_no} มากกว่าหนึ่งรายการ จึงไม่แสดงแผนที่",
        )

    establishment = matches[0]
    return {
        "store_name": store.store_name,
        "registry_store_name": establishment.store_name,
        "branch_no": establishment.branch_no,
        "address": establishment.address_th,
        "latitude": establishment.latitude,
        "longitude": establishment.longitude,
    }, None


def _build_pos_context(
    report: PosUbonReportResponse,
    data_from: str,
) -> dict[str, Any]:
    store = report.stores[0] if report.stores else None
    store_location, store_location_error = _get_pos_store_location(
        store=store,
        year=report.year,
    )
    customer_by_id = {c.customer_id: c for c in report.customers}

    # สถิติใบเสร็จ รายเดือน รายชั่วโมง วิธีชำระเงิน และเชื่อมสมาชิก/รหัสหมู่บ้าน
    monthly_rev = [0.0] * 12
    monthly_cnt = [0] * 12
    hourly_rev = [0.0] * 24
    hourly_cnt = [0] * 24
    payment_bucket: dict[str, dict[str, float]] = defaultdict(
        lambda: {"count": 0, "revenue": 0.0}
    )
    tier_tx_bucket: dict[str, dict[str, float]] = defaultdict(
        lambda: {"tx_count": 0, "spend": 0.0}
    )
    village_spend_bucket: dict[str, dict[str, float]] = defaultdict(
        lambda: {"tx_count": 0, "total_spend": 0.0}
    )

    total_revenue = 0.0
    total_items = 0
    ubon_member_tx_count = 0
    visitor_member_tx_count = 0
    walkin_tx_count = 0
    cashless_tx_count = 0

    for tx in report.transactions:
        th_dt = tx.txn_time.astimezone(TH_TZ)
        m_idx = th_dt.month - 1
        h_idx = th_dt.hour

        total_revenue += tx.total_amount
        total_items += tx.basket_size

        monthly_rev[m_idx] += tx.total_amount
        monthly_cnt[m_idx] += 1
        hourly_rev[h_idx] += tx.total_amount
        hourly_cnt[h_idx] += 1

        pay = payment_bucket[tx.payment_method]
        pay["count"] += 1
        pay["revenue"] += tx.total_amount
        if tx.payment_method != "cash":
            cashless_tx_count += 1

        if tx.customer_id is None:
            walkin_tx_count += 1
        elif tx.customer_id in customer_by_id:
            ubon_member_tx_count += 1
            cust = customer_by_id[tx.customer_id]
            tb = tier_tx_bucket[cust.member_tier]
            tb["tx_count"] += 1
            tb["spend"] += tx.total_amount
            if cust.village_code:
                vb = village_spend_bucket[cust.village_code]
                vb["tx_count"] += 1
                vb["total_spend"] += tx.total_amount
        else:
            visitor_member_tx_count += 1

    # สรุปข้อมูลสมาชิกตามระดับบัตรและรหัสหมู่บ้าน
    tier_member_bucket: dict[str, list[float]] = defaultdict(list)
    village_member_bucket: dict[str, list[float]] = defaultdict(list)
    high_tier_count = 0

    for c in report.customers:
        tier_member_bucket[c.member_tier].append(c.monthly_income)
        if c.member_tier in {"gold", "business", "platinum"}:
            high_tier_count += 1
        if c.village_code:
            village_member_bucket[c.village_code].append(c.monthly_income)

    all_tiers = list(TIER_ORDER) + sorted(
        t for t in tier_member_bucket.keys() if t not in TIER_ORDER
    )
    tier_labels = []
    tier_member_counts = []
    tier_avg_incomes = []
    tier_avg_baskets = []
    for t in all_tiers:
        incomes = tier_member_bucket.get(t, [])
        tx_agg = tier_tx_bucket.get(t, {"tx_count": 0, "spend": 0.0})
        if not incomes and not tx_agg["tx_count"]:
            continue
        tier_labels.append(t.upper())
        tier_member_counts.append(len(incomes))
        tier_avg_incomes.append(
            round(sum(incomes) / len(incomes), 2) if incomes else 0.0
        )
        tier_avg_baskets.append(
            round(tx_agg["spend"] / tx_agg["tx_count"], 2)
            if tx_agg["tx_count"]
            else 0.0
        )

    # Top 10 รหัสหมู่บ้านที่มียอดซื้อสะสมสูงสุด
    all_vcodes = set(village_member_bucket.keys()) | set(village_spend_bucket.keys())
    village_rows = []
    for vcode in all_vcodes:
        incomes = village_member_bucket.get(vcode, [])
        sp = village_spend_bucket.get(vcode, {"tx_count": 0, "total_spend": 0.0})
        village_rows.append(
            {
                "village_code": vcode,
                "member_count": len(incomes),
                "tx_count": int(sp["tx_count"]),
                "total_spend": round(sp["total_spend"], 2),
                "avg_monthly_income": (
                    round(sum(incomes) / len(incomes), 2) if incomes else 0.0
                ),
            }
        )
    village_rows.sort(key=lambda r: (-r["total_spend"], -r["member_count"], r["village_code"]))
    top_villages_spend = village_rows[:10]

    # สินค้าและอัตรากำไรขั้นต้น
    products_payload = []
    categories_set = set()
    margin_pcts = []
    for p in report.products:
        categories_set.add(p.category)
        margin_baht = p.unit_price - p.unit_cost
        margin_pct = (margin_baht / p.unit_price * 100.0) if p.unit_price > 0 else 0.0
        if p.unit_price > 0:
            margin_pcts.append(margin_pct)
        products_payload.append(
            {
                "sku": p.sku,
                "product_name": p.product_name,
                "category": p.category,
                "unit_price": round(p.unit_price, 2),
                "unit_cost": round(p.unit_cost, 2),
                "margin_baht": round(margin_baht, 2),
                "margin_pct": round(margin_pct, 2),
            }
        )
    products_payload.sort(key=lambda x: (-x["unit_price"], x["sku"]))

    # เรียงวิธีชำระเงินตามจำนวนบิลมากไปน้อย
    ordered_payments = sorted(
        payment_bucket.items(),
        key=lambda kv: (-kv[1]["count"], kv[0]),
    )

    tx_count = len(report.transactions)
    stats = {
        "total_revenue": round(total_revenue, 2),
        "tx_count": tx_count,
        "avg_basket_value": round(total_revenue / tx_count, 2) if tx_count else 0.0,
        "avg_basket_items": round(total_items / tx_count, 1) if tx_count else 0.0,
        "customer_count": len(report.customers),
        "high_tier_count": high_tier_count,
        "ubon_member_tx_count": ubon_member_tx_count,
        "visitor_member_tx_count": visitor_member_tx_count,
        "walkin_tx_count": walkin_tx_count,
        "cashless_pct": round(cashless_tx_count / tx_count * 100.0, 1) if tx_count else 0.0,
        "product_count": len(report.products),
        "category_count": len(categories_set),
        "avg_margin_pct": (
            round(sum(margin_pcts) / len(margin_pcts), 1) if margin_pcts else 0.0
        ),
    }

    charts_payload = {
        "monthly": {
            "labels": THAI_MONTHS,
            "revenues": [round(v, 2) for v in monthly_rev],
            "tx_counts": monthly_cnt,
        },
        "hourly": {
            "labels": [f"{h:02d}:00" for h in range(24)],
            "tx_counts": hourly_cnt,
            "revenues": [round(v, 2) for v in hourly_rev],
        },
        "tiers": {
            "labels": tier_labels,
            "member_counts": tier_member_counts,
            "avg_incomes": tier_avg_incomes,
            "avg_baskets": tier_avg_baskets,
        },
        "payments": {
            "labels": [PAYMENT_LABELS.get(k, k) for k, _ in ordered_payments],
            "tx_counts": [int(v["count"]) for _, v in ordered_payments],
            "revenues": [round(v["revenue"], 2) for _, v in ordered_payments],
        },
    }

    return {
        "report": report,
        "store": store,
        "store_location": store_location,
        "store_location_error": store_location_error,
        "data_from": data_from,
        "error_message": None,
        "stats": stats,
        "top_villages_spend": top_villages_spend,
        "categories": sorted(categories_set),
        "products_payload": products_payload,
        "charts_payload": charts_payload,
    }


def get_pos(request):
    force_refresh = request.GET.get("refresh") == "1"
    try:
        report, data_from = services.get_pos_ubon_data(
            year=2025,
            force_refresh=force_refresh,
        )
        context = _build_pos_context(report=report, data_from=data_from)
    except (RuntimeError, DatabaseError, ValidationError) as exc:
        clean_err = _sanitize_text(str(exc)).strip()
        context = {
            "report": None,
            "store": None,
            "store_location": None,
            "store_location_error": None,
            "data_from": "error",
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลระบบขายหน้าร้าน (POS) ได้ในขณะนี้",
            "stats": None,
            "top_villages_spend": [],
            "categories": [],
            "products_payload": [],
            "charts_payload": {},
        }

    return render(request, "pos/pos.html", context)
