import re
from django.db import migrations, models

NUMBER_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")


def _to_float(val):
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    m = NUMBER_RE.search(str(val).strip())
    return float(m.group(0).replace(",", "")) if m else None


def _to_int(val):
    num = _to_float(val)
    return int(round(num)) if num is not None else None


def migrate_legacy_realestate_data(apps, schema_editor):
    LegacyModel = apps.get_model("realestate", "Realestate_model")
    ListingModel = apps.get_model("realestate", "RealEstateListing")
    MetaModel = apps.get_model("realestate", "RealEstateChallengeMeta")

    legacy = LegacyModel.objects.order_by("-id").first()
    if legacy is None:
        return

    raw_items = legacy.data if isinstance(legacy.data, list) else []
    kept = 0
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        lid = str(item.get("listing_id") or item.get("id") or "").strip()
        rent = _to_float(item.get("rent_baht") if "rent_baht" in item else item.get("rent"))
        area = _to_float(item.get("area_sqm") if "area_sqm" in item else item.get("area"))
        lat = _to_float(item.get("latitude"))
        lon = _to_float(item.get("longitude"))
        if not lid or rent is None or area is None or lat is None or lon is None:
            continue

        raw_parking = str(item.get("parking") or "ไม่มี").strip() or "ไม่มี"
        slots = 0 if "ไม่มี" in raw_parking else (_to_int(raw_parking) or 0)

        ListingModel.objects.update_or_create(
            listing_id=lid,
            defaults={
                "title": str(item.get("title") or lid).strip(),
                "rent_baht": rent,
                "area_sqm": area,
                "floors": _to_int(item.get("floor")),
                "width_m": _to_float(item.get("width")),
                "parking_slots": max(slots, 0),
                "parking_text": raw_parking,
                "available_from": (str(item.get("available_from")).strip() if item.get("available_from") else None),
                "address": str(item.get("address") or "-").strip(),
                "latitude": lat,
                "longitude": lon,
                "map_url": (str(item.get("map_url")).strip() if item.get("map_url") else None),
            },
        )
        kept += 1

    chall = legacy.challenge if isinstance(legacy.challenge, dict) else {}
    if chall or kept > 0:
        MetaModel.objects.update_or_create(
            key="default",
            defaults={
                "challenge": chall,
                "total_listings": kept,
            },
        )


class Migration(migrations.Migration):

    dependencies = [
        ("realestate", "0002_realestate_model_updated_at_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="RealEstateListing",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("listing_id", models.CharField(db_index=True, max_length=30, unique=True)),
                ("title", models.CharField(max_length=255)),
                ("rent_baht", models.FloatField()),
                ("area_sqm", models.FloatField()),
                ("floors", models.PositiveSmallIntegerField(blank=True, null=True)),
                ("width_m", models.FloatField(blank=True, null=True)),
                ("parking_slots", models.PositiveSmallIntegerField(default=0)),
                ("parking_text", models.CharField(default="ไม่มี", max_length=50)),
                ("available_from", models.CharField(blank=True, max_length=50, null=True)),
                ("address", models.TextField()),
                ("latitude", models.FloatField()),
                ("longitude", models.FloatField()),
                ("map_url", models.TextField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["listing_id"],
            },
        ),
        migrations.CreateModel(
            name="RealEstateChallengeMeta",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("key", models.CharField(default="default", max_length=50, unique=True)),
                ("challenge", models.JSONField(blank=True, default=dict)),
                ("total_listings", models.PositiveIntegerField(default=0)),
                ("synced_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.RunPython(migrate_legacy_realestate_data, migrations.RunPython.noop),
        migrations.DeleteModel(
            name="Realestate_model",
        ),
    ]
