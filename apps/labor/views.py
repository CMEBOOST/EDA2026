from django.db import DatabaseError
from django.shortcuts import render

from core.settings import settings

from . import services


def _sanitize_text(text: str) -> str:
    sanitized = text
    for secret in (settings.X_API_Key, settings.client_secret):
        if secret and secret in sanitized:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    return sanitized


def get_labor_companies(request):
    force_refresh = request.GET.get("refresh") == "1"
    try:
        data, data_from = services.get_labor_companies(
            province="อุบลราชธานี",
            force_refresh=force_refresh,
        )
        context = {
            "data": data,
            "data_from": data_from,
            "error_message": None,
        }
    except (RuntimeError, DatabaseError) as exc:
        clean_err = _sanitize_text(str(exc)).strip()
        context = {
            "data": None,
            "data_from": "error",
            "error_message": clean_err or "ไม่สามารถดึงข้อมูลสถานประกอบการและแรงงานได้ในขณะนี้",
        }

    return render(request, "labor/labor.html", context)
