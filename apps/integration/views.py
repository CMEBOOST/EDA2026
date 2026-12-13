from django.shortcuts import render

from .analysis import build_map_markers
from .comparison import build_head_to_head_comparison, build_stage_gate_ranking
from .services import build_integration_report, load_snapshot


MAP_SERVICE_OPTIONS = (
    {"service": "realestate", "label": "ทำเลห้องเช่า", "color": "#2563eb"},
    {"service": "labor", "label": "สถานประกอบการ", "color": "#16a34a"},
    {"service": "villages", "label": "หมู่บ้าน", "color": "#ca8a04"},
    {"service": "registry", "label": "กิจการทะเบียน", "color": "#9333ea"},
    {"service": "traffic", "label": "จุดตรวจจราจร", "color": "#ea580c"},
    {"service": "telco", "label": "เสาโทรศัพท์", "color": "#0891b2"},
    {"service": "weather", "label": "สถานีอากาศ", "color": "#475569"},
    {"service": "fire", "label": "สถานี / เหตุเพลิงไหม้", "color": "#dc2626"},
    {"service": "hospital", "label": "สถานพยาบาล", "color": "#e11d48"},
)


def integration(request):
    snapshot = load_snapshot()
    report = build_integration_report(snapshot)
    head_to_head = build_head_to_head_comparison(snapshot, report)
    head_to_head_charts = (
        [
            dim.chart.model_dump(mode="json")
            for dim in head_to_head.dimensions
            if dim.chart is not None
        ]
        if head_to_head
        else []
    )
    stage_gate_rows = build_stage_gate_ranking(snapshot, report)
    map_markers = [
        marker.model_dump(mode="json")
        for marker in build_map_markers(snapshot)
    ]
    map_rental_marker_count = sum(
        marker["service"] == "realestate" for marker in map_markers
    )
    evidence_by_listing = {
        evidence.listing_id: evidence
        for evidence in report.business_evidence
    }
    candidate_rows = []
    for baseline in report.baseline:
        evidence = evidence_by_listing[baseline.listing.listing_id]
        candidate_rows.append(
            {
                "baseline": baseline,
                "evidence_groups": [
                    {"title": "อุปสงค์และลูกค้า", "metrics": evidence.demand},
                    {
                        "title": "การเข้าถึงและการเดินทาง",
                        "metrics": evidence.access,
                    },
                    {"title": "การแข่งขัน", "metrics": evidence.competition},
                    {"title": "สถานที่และพื้นที่", "metrics": evidence.premises},
                    {
                        "title": "บริบทการดำเนินงาน",
                        "metrics": evidence.operating_context,
                    },
                    {
                        "title": "ความเสี่ยงและบริบทบริการ",
                        "metrics": evidence.risk,
                    },
                ],
                "classifications": evidence.business_classifications,
            }
        )
    return render(
        request,
        "integration/integration.html",
        {
            "report": report,
            "head_to_head": head_to_head,
            "head_to_head_charts": head_to_head_charts,
            "stage_gate_rows": stage_gate_rows,
            "candidate_rows": candidate_rows,
            "map_markers": map_markers,
            "map_rental_marker_count": map_rental_marker_count,
            "map_service_options": MAP_SERVICE_OPTIONS,
        },
    )
