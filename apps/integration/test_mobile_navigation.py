from django.template.loader import render_to_string
from django.test import SimpleTestCase


class MobileNavigationTemplateTests(SimpleTestCase):
    def test_base_layout_exposes_accessible_mobile_navigation(self):
        rendered = render_to_string("base.html")

        self.assertIn('id="mobile-nav-toggle"', rendered)
        self.assertIn('aria-controls="primary-sidebar"', rendered)
        self.assertIn('aria-expanded="false"', rendered)
        self.assertIn('id="primary-sidebar"', rendered)
        self.assertIn('id="mobile-nav-backdrop"', rendered)
