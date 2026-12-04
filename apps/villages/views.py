from collections import defaultdict
from typing import Any

from django.db import DatabaseError
from django.shortcuts import render

from core.schemas import VillagesReportResponse
from core.settings import settings

from . import services

TARGET_INCOME_THRESHOLD = 100_000.0


def _sanitize_text(text: str) -> str:
    api_key = settings.X_API_Key
    if api_key and api_key in text:
        return text.replace(api_key, "[REDACTED]")
    return text


def _build_dashboard_context(
    report: VillagesReportResponse,
    data_from: str,
) -> dict[str, Any]:
    sorted_villages = sorted(
        report.villages,
        key=lambda v: (-v.avg_income_per_person, v.village_code),
    )

    villages_payload = []
    target_villages_count = 0
    target_population = 0
    total_population = 0
    total_households = 0
    total_low_income_households = 0

    district_bucket: dict[str, dict[str, float]] = defaultdict(
        lambda: {"count": 0, "income_sum": 0.0, "population": 0}
    )

    for v in sorted_villages:
        is_target = v.avg_income_per_person >= TARGET_INCOME_THRESHOLD
        if is_target:
            target_villages_count += 1
            target_population += v.population

        total_population += v.population
        total_households += v.households
        total_low_income_households += v.low_income_households

        d = district_bucket[v.district]
        d["count"] += 1
        d["income_sum"] += v.avg_income_per_person
        d["population"] += v.population

        item = v.model_dump()
        item["is_target"] = is_target
        villages_payload.append(item)

    incomes = [v.avg_income_per_person for v in sorted_villages]
    districts = sorted(district_bucket.keys())

    # เรียงรายอำเภอตามจำนวนหมู่บ้านมากไปน้อย (และรายได้เฉลี่ยมากไปน้อยเมื่อเท่ากัน)
    ordered_districts = sorted(
        district_bucket.items(),
        key=lambda kv: (
            -kv[1]["count"],
            -(kv[1]["income_sum"] / kv[1]["count"] if kv[1]["count"] else 0.0),
            kv[0],
        ),
    )

    top10 = sorted_villages[:10]
    charts_payload = {
        "top10": {
            "labels": [f"{v.name} ({v.district})" for v in top10],
            "codes": [v.village_code for v in top10],
            "districts": [v.district for v in top10],
            "incomes": [round(v.avg_income_per_person, 2) for v in top10],
            "populations": [v.population for v in top10],
            "is_target": [
                v.avg_income_per_person >= TARGET_INCOME_THRESHOLD for v in top10
            ],
        },
        "by_district": {
            "labels": [name for name, _ in ordered_districts],
            "village_counts": [int(agg["count"]) for _, agg in ordered_districts],
            "avg_incomes": [
                round(agg["income_sum"] / agg["count"], 2) if agg["count"] else 0.0
                for _, agg in ordered_districts
            ],
            "populations": [int(agg["population"]) for _, agg in ordered_districts],
        },
    }

    stats = {
        "total_raw": report.data_quality.total_raw_villages,
        "kept_count": report.data_quality.kept_villages,
        "district_count": len(districts),
        "target_villages_count": target_villages_count,
        "target_population": target_population,
        "total_population": total_population,
        "total_households": total_households,
        "total_low_income_households": total_low_income_households,
        "year_2568_count": report.data_quality.year_2568_count,
        "fallback_2567_count": len(report.data_quality.fallback_2567_villages),
        "dropped_count": len(report.data_quality.dropped_villages),
        "max_income": max(incomes) if incomes else 0.0,
        "min_income": min(incomes) if incomes else 0.0,
    }

    return {
        "report": report,
        "data_from": data_from,
        "error_message": None,
        "stats": stats,
        "districts": districts,
        "villages_payload": villages_payload,
        "charts_payload": charts_payload,
    }


def home(request):
    force_refresh = request.GET.get("refresh") == "1"
    try:
        report, data_from = services.get_villages_report(
            province="อุบลราชธานี",
            force_refresh=force_refresh,
        )
        context = _build_dashboard_context(report=report, data_from=data_from)
    except (RuntimeError, DatabaseError) as exc:
        clean_err = _sanitize_text(str(exc)).strip()
        context = {
            "report": None,
            "data_from": "error",
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลหมู่บ้านได้ในขณะนี้",
            "stats": None,
            "districts": [],
            "villages_payload": [],
            "charts_payload": {"top10": {}, "by_district": {}},
        }

    return render(request, "villages/villages.html", context)
