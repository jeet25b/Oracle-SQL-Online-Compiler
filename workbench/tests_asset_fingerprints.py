from hashlib import sha256
from django.template import Context, engines
from django.test import SimpleTestCase
from oraplay.asset_manifest import asset_url, portal_asset_manifest
from workbench.portal_views import TEMPLATE_ENGINE
from workbench.models import PortalUser
from workbench.tests_static_delivery import StaticDeliveryTests

class AssetFingerprintTests(StaticDeliveryTests):
    def test_hash_matches_contents_and_response_is_immutable(self):
        digest, path = portal_asset_manifest()['theme.css']
        self.assertEqual(digest, sha256(path.read_bytes()).hexdigest()[:16])
        response = self.request(asset_url('theme.css'))
        self.assertTrue(response['status'].startswith('200'))
        self.assertEqual(response['body'], path.read_bytes())
        self.assertIn('immutable', response['headers']['Cache-Control'])
        self.fallback.assert_not_called()

    def test_unknown_fingerprint_is_not_served(self):
        response = self.request('/portal/assets/fingerprinted/0000000000000000/theme.css')
        self.assertEqual(response['body'], b'dynamic')

    def test_private_files_cannot_get_public_urls(self):
        for name in ['../.env', 'templates/base-dashboard.html', '.env']:
            with self.assertRaises(ValueError):
                asset_url(name)

    def test_dashboard_renders_translation_and_fingerprint_tags(self):
        html = TEMPLATE_ENGINE.get_template('base-dashboard.html').render(Context({"user": PortalUser(username="qa")}))
        self.assertIn('lang="en-us"', html)
        self.assertIn('dir="ltr"', html)
        self.assertIn(asset_url('theme.css'), html)
        self.assertNotIn('{% asset_url', html)
        html = engines['django'].from_string("{% asset_url 'theme.css' %}").render({})
        self.assertEqual(html, asset_url('theme.css'))
