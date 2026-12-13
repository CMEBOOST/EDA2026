from django.shortcuts import render

from .analysis import build_map_markers
from .services import build_integration_report, load_snapshot


def integration(request):
    snapshot = load_snapshot()
    report = build_integration_report(snapshot)
    map_markers = [
        marker.model_dump(mode="json")
        for marker in build_map_markers(snapshot)
    ]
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
            "candidate_rows": candidate_rows,
            "map_markers": map_markers,
        },
    )
