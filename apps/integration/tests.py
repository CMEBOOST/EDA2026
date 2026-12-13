from datetime import datetime, timezone

from django.test import SimpleTestCase
from django.urls import resolve, reverse


class IntegrationRoutingTests(SimpleTestCase):
    def test_integration_route_resolves_without_replacing_root(self):
        self.assertEqual(reverse("integration"), "/integration/")
        self.assertEqual(resolve("/integration/").url_name, "integration")
        self.assertEqual(resolve("/").url_name, "realestate")

    def test_integration_page_reports_not_implemented_until_analysis_exists(self):
        response = self.client.get("/integration/")

        self.assertEqual(response.status_code, 501)


class IntegrationSchemaTests(SimpleTestCase):
    def test_report_has_separate_empty_analysis_tracks(self):
        from apps.integration.schemas import IntegrationReport

        report = IntegrationReport(generated_at=datetime.now(timezone.utc))

        self.assertEqual(report.baseline, [])
        self.assertEqual(report.business_evidence, [])
        self.assertEqual(report.source_status, [])
