import sys
import unittest
from unittest.mock import patch
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from framework_site import assemble, documentation_links, local_links, prepare, redirect_page, site_address
from redirect_legacy_docs import redirect_legacy_docs


class FrameworkSitePathsTests(unittest.TestCase):
    @patch("framework_site.render_tutorial")
    def test_builder_assembly_includes_temporal_module(self, render):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary)
            registry = destination / 'registry.json'
            registry.write_text('{}')
            def create_tutorial(output, quarto):
                page = output / 'docs/tutorial/index.html'
                page.parent.mkdir(parents=True, exist_ok=True)
                page.write_text('<a href="https://builder.globallightcommons.org/">Builder</a>')
            render.side_effect = create_tutorial
            assemble(root / 'builder', registry, destination / 'site', 'https://example.org/glc')
            self.assertIn("https://example.org/glc/builder/", (destination / "site/docs/tutorial/index.html").read_text())
            script = destination / 'site/builder/temporal-metadata.js'
            self.assertEqual(script.read_text(), (root / 'builder/temporal-metadata.js').read_text())

    def test_canonical_urls_are_rewritten_once(self):
        for prefix in ("", "/glc-framework", "https://docs.globallightcommons.org"):
            for source in ("https://docs.globallightcommons.org/docs/tutorial/",
                           "https://globallightcommons.github.io/glc-framework/docs/tutorial/"):
                self.assertEqual(local_links(source, prefix), prefix + "/docs/tutorial/")

    def test_overview_is_available_at_root_and_docs(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "source"
            prepare(root / "viewer", destination, "https://docs.globallightcommons.org")
            home = (destination / "pages/framework-home.md").read_text()
            docs = (destination / "pages/home.md").read_text()
            self.assertEqual(home.replace("permalink: /\n", "permalink: /docs/\n", 1), docs)
            self.assertIn("Your first GLC data package", home)

    def test_legacy_html_redirects_keep_raw_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            for route in ("index.html", "schemas/index.html", "registry/index.html"):
                path = output / route
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("old page")
            raw = output / "package.json"
            raw.write_text('{"name":"example"}')
            redirect_legacy_docs(output)
            self.assertIn('href="https://docs.globallightcommons.org/"', (output / "index.html").read_text())
            self.assertIn('href="https://docs.globallightcommons.org/docs/schemas/"', (output / "schemas/index.html").read_text())
            self.assertIn('href="https://docs.globallightcommons.org/registry/"', (output / "registry/index.html").read_text())
            self.assertIn("location.search + location.hash", (output / "schemas/index.html").read_text())
            self.assertEqual(raw.read_text(), '{"name":"example"}')

    def test_root_and_project_addresses(self):
        self.assertEqual(site_address("https://framework.globallightcommons.org/"),
                         ("https://framework.globallightcommons.org", ""))
        self.assertEqual(site_address("https://globallightcommons.github.io/glc-framework/"),
                         ("https://globallightcommons.github.io", "/glc-framework"))

    def test_documentation_routes_do_not_rewrite_schema_or_repository_identities(self):
        text = "{{ '/schemas/' | relative_url }} {{ '/organizing-datasets/' | relative_url }} https://github.com/owner/repo/schemas/3.0.2/schema.json"
        converted = documentation_links(text)
        self.assertIn("'/docs/schemas/'", converted)
        self.assertIn("'/docs/organizing-datasets/'", converted)
        self.assertIn("https://github.com/owner/repo/schemas/3.0.2/schema.json", converted)
        self.assertEqual(documentation_links('"schemas/3.0.2/schema.json"'), '"schemas/3.0.2/schema.json"')

    def test_registry_and_assets_are_not_nested_under_docs(self):
        for prefix in ("", "/glc-framework"):
            text = local_links("https://docs.globallightcommons.org/registry/ https://docs.globallightcommons.org/assets/logo.png https://builder.globallightcommons.org/ https://docs.globallightcommons.org/profile/", prefix)
            self.assertEqual(text, f"{prefix}/registry/ {prefix}/assets/logo.png {prefix}/builder/ {prefix}/docs/profile/")

    def test_redirects_keep_query_and_fragment(self):
        redirect = redirect_page("/glc-framework/docs/schemas/")
        self.assertIn("location.search + location.hash", redirect)
        self.assertIn('href="/glc-framework/docs/schemas/"', redirect)

    def test_monorepo_registry_feed_uses_combined_site_base_path(self):
        source = "https://globallightcommons.github.io/glc-framework/registry/registry.json"
        for prefix in ("", "/glc-framework"):
            self.assertEqual(local_links(source, prefix), f"{prefix}/registry/registry.json")


if __name__ == "__main__":
    unittest.main()
