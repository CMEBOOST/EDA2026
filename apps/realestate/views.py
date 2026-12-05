from django.db import DatabaseError
from django.shortcuts import render
from pydantic import ValidationError

from core.schemas import RealEstateChallenge
from core.settings import settings

from . import services


def _sanitize_text(text: str) -> str:
    api_key = settings.X_API_Key
    if api_key and api_key in text:
        return text.replace(api_key, "[REDACTED]")
    return text


def realestate(request):
    force_refresh = request.GET.get("refresh") == "1"

    try:
        listings_resp, data_from = services.get_realestate_listings(
            force_refresh=force_refresh
        )
        warnings: list[str] = []
        if listings_resp.upstream_warning:
            warnings.append(listings_resp.upstream_warning)

        try:
            challenge_obj, _ = services.get_realestate_challenge(
                force_refresh=force_refresh
            )
            if challenge_obj.upstream_warning:
                warnings.append(challenge_obj.upstream_warning)
        except (RuntimeError, DatabaseError, ValidationError) as chall_exc:
            challenge_obj = RealEstateChallenge()
            warnings.append(
                f"ไม่สามารถดึงรายละเอียดโจทย์ล่าสุดได้ ({_sanitize_text(str(chall_exc))})"
            )

        combined_warning = " | ".join(warnings) if warnings else None
        report_for_view = listings_resp.model_copy(
            update={"upstream_warning": combined_warning}
        )

        listings_dicts = [item.to_template_dict() for item in listings_resp.listings]
        rents = [item.rent_baht for item in listings_resp.listings]
        areas = [item.area_sqm for item in listings_resp.listings]

        stats = {
            "min_rent": min(rents) if rents else 0.0,
            "max_rent": max(rents) if rents else 0.0,
            "min_area": min(areas) if areas else 0.0,
            "max_area": max(areas) if areas else 0.0,
        }

        context = {
            "report": report_for_view,
            "challenge": challenge_obj.model_dump(),
            "data": listings_dicts,
            "data_from": data_from,
            "stats": stats,
            "error_message": None,
        }
    except (RuntimeError, DatabaseError, ValidationError) as exc:
        clean_err = _sanitize_text(str(exc)).strip()
        context = {
            "report": None,
            "challenge": {},
            "data": [],
            "data_from": "error",
            "stats": None,
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลประกาศห้องเช่าได้ในขณะนี้",
        }

    return render(request, "realestate/realestate.html", context)
