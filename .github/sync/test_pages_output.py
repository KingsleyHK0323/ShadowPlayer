"""Pure and filesystem-boundary checks for pages_output."""

# Modified by: OpenAI-Codex_pages_output45
# Modified by: OpenAI-Codex_GitHubREPOManager01

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from pages_output import (
    APP_UI_PAGES,
    CANONICAL_ROOT,
    FEATURE_PAGES,
    FUTURE_INSTALLED_FILES,
    ROOT_PAGES,
    SITEMAP_NAMESPACE,
    OutputError,
    _ReferenceParser,
    _collect_asset_closure,
    _extract_js_references,
    _is_publishable_resource_path,
    _validate_public_document,
    is_safe_relative_path,
    public_page_paths,
    release_resource_paths,
    resolve_local_reference,
    robots_allows_pages,
    validate_and_rewrite_sitemap,
    validate_output_boundary,
    validate_film_caption_paths,
    validate_video_manifest,
)


class RelativePathTests(unittest.TestCase):
    def test_safe_relative_paths_accept_only_normal_repo_paths(self) -> None:
        self.assertTrue(is_safe_relative_path("assets/site.css"))
        self.assertTrue(is_safe_relative_path("docs/architecture.md"))
        for value in ("", "../secret", "/absolute/file", "C:/outside", "assets\\site.css", "assets//site.css", "assets/./site.css", ".git/config", "NUL.txt", "assets/bad:name.css"):
            with self.subTest(value=value):
                self.assertFalse(is_safe_relative_path(value))
        self.assertTrue(is_safe_relative_path(".github/workflows/site.yml"))
        self.assertFalse(_is_publishable_resource_path(".github/workflows/site.yml"))

    def test_local_reference_resolution_stays_inside_site(self) -> None:
        self.assertEqual(resolve_local_reference("features/nav-ai.html", "../assets/feature-details.js?v=1"), "assets/feature-details.js")
        self.assertEqual(resolve_local_reference("index.html", "/ShadowPlayer/assets/site.css"), "assets/site.css")
        self.assertIsNone(resolve_local_reference("index.html", "https://example.invalid/site.css"))
        self.assertIsNone(resolve_local_reference("index.html", "data:image/svg+xml;base64,AA=="))
        with self.assertRaises(OutputError):
            resolve_local_reference("features/nav-ai.html", "../../outside.css")

    def test_future_and_dynamic_resource_allowlist_is_narrow(self) -> None:
        self.assertTrue(_is_publishable_resource_path("assets/film-captions/01-tour/ja.vtt"))
        self.assertFalse(_is_publishable_resource_path("assets/film-captions/ja/01-tour.vtt"))
        self.assertTrue(_is_publishable_resource_path("assets/film-links.mjs"))
        self.assertTrue(_is_publishable_resource_path("assets/releases.mjs"))
        self.assertTrue(_is_publishable_resource_path("data/installed-files.json"))
        self.assertFalse(_is_publishable_resource_path("data/other.json"))
        for generated in ("assets/version.json", "assets/versions.json", "assets/tests.json", "assets/releases.atom"):
            with self.subTest(generated=generated):
                self.assertFalse(_is_publishable_resource_path(generated))
        self.assertFalse(_is_publishable_resource_path("assets/backgrounds/demo.html"))
        self.assertFalse(_is_publishable_resource_path("tests/site-regressions.mjs"))


class PublicPageTests(unittest.TestCase):
    def test_page_inventory_has_29_pages_and_allows_only_reserved_30th(self) -> None:
        tracked = set(ROOT_PAGES | APP_UI_PAGES | FEATURE_PAGES)
        selected = public_page_paths(tracked | {"README.md", "Change Log.md", "tests/check.mjs"})
        self.assertEqual(len(selected), 29)
        self.assertNotIn("README.md", selected)
        self.assertNotIn("Change Log.md", selected)
        self.assertEqual(len(public_page_paths(tracked | {"installed-files.html"})), 30)

    def test_missing_required_public_page_is_rejected(self) -> None:
        tracked = set(ROOT_PAGES | APP_UI_PAGES | FEATURE_PAGES)
        tracked.remove("features/nav-ai.html")
        with self.assertRaises(OutputError):
            public_page_paths(tracked)

    def test_html_reference_parser_ignores_descriptive_metadata(self) -> None:
        parser = _ReferenceParser()
        parser.feed(
            '<link rel="canonical" href="https://example.invalid/">'
            '<link rel="stylesheet" href="assets/site.css">'
            '<meta name="description" content="A public page description">'
            '<meta property="og:image:width" content="1200">'
            '<meta property="og:image" content="assets/brand/share.png">'
            '<script src="assets/site.js"></script>'
        )
        parser.close()
        self.assertEqual(len(parser.canonicals), 1)
        self.assertEqual(parser.references, ["assets/site.css", "assets/brand/share.png", "assets/site.js"])

    def test_dependency_closure_follows_local_text_assets_and_skips_binary_reparse(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            site = Path(temporary)
            (site / "assets" / "brand").mkdir(parents=True)
            (site / "videos" / "05-hero").mkdir(parents=True)
            (site / "404.html").write_text("<p>Not found</p>", encoding="utf-8")
            (site / "index.html").write_text(
                '<link rel="stylesheet" href="assets/site.css">'
                '<script src="assets/site.js"></script>'
                '<video poster="videos/05-hero/poster.webp"></video>',
                encoding="utf-8",
            )
            (site / "assets" / "site.css").write_text(".brand { background: url(brand/icon.png); }", encoding="utf-8")
            (site / "assets" / "site.js").write_text('import "./module.mjs";', encoding="utf-8")
            (site / "assets" / "module.mjs").write_text('const settings = "./settings.json";', encoding="utf-8")
            (site / "assets" / "settings.json").write_text("{}", encoding="utf-8")
            (site / "assets" / "brand" / "icon.png").write_bytes(b"\x89PNG\x00binary")
            (site / "videos" / "05-hero" / "poster.webp").write_bytes(b"RIFF\x00WEBP")
            tracked = {
                "404.html",
                "index.html",
                "assets/site.css",
                "assets/site.js",
                "assets/module.mjs",
                "assets/settings.json",
                "assets/brand/icon.png",
                "videos/05-hero/poster.webp",
            }
            selected = _collect_asset_closure(
                site,
                tracked,
                {"index.html"},
                allowed_video_paths={"videos/05-hero/poster.webp"},
            )
            expanded = _collect_asset_closure(site, tracked, selected)
            self.assertEqual(
                selected | expanded,
                {"assets/site.css", "assets/site.js", "assets/module.mjs", "assets/settings.json", "assets/brand/icon.png"},
            )
            with self.assertRaises(OutputError):
                _collect_asset_closure(site, tracked, {"index.html"})

    def test_js_comment_refs(self) -> None:
        text = '/* "assets/diagrams/diagram.css" */\n// "./comment-only.js"\nimport "./diagram.js";'
        self.assertEqual(_extract_js_references(text, "assets/diagrams/mount.js"), ("./diagram.js",))

    def test_import_gates(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            site = Path(temporary)
            assets = site / "assets"
            assets.mkdir()
            (site / "404.html").write_text("<p>Not found</p>", encoding="utf-8")
            index = site / "index.html"
            index.write_text('<script src="assets/system.js"></script>', encoding="utf-8")
            references = ("effects/fx.js", "ui/ui.js", "moments/moments.js")
            (assets / "system.js").write_text(
                "\n".join(f"new URL('{path}', HERE);" for path in references),
                encoding="utf-8",
            )
            tracked = {"404.html", "index.html", "assets/system.js"}
            self.assertEqual(_collect_asset_closure(site, tracked, {"index.html"}), {"assets/system.js"})

            index.write_text(
                '<script src="assets/system.js"></script>'
                '<i data-fx></i><i data-ui></i><i data-moment></i>',
                encoding="utf-8",
            )
            for reference in references:
                path = "assets/" + reference
                target = site.joinpath(*path.split("/"))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("export default {};\n", encoding="utf-8")
                tracked.add(path)
            selected = _collect_asset_closure(site, tracked, {"index.html"})
            self.assertEqual(selected, {"assets/system.js"} | {"assets/" + path for path in references})
            with self.assertRaises(OutputError):
                _collect_asset_closure(site, tracked - {"assets/effects/fx.js"}, {"index.html"})

            ui_module = site / "assets" / "ui" / "ui.js"
            ui_module.write_text(
                "new URL('meta.json', base); new URL('fragment.html', base); new URL('fragment.css', base);\n",
                encoding="utf-8",
            )
            index.write_text('<script src="assets/ui/ui.js"></script>', encoding="utf-8")
            self.assertEqual(
                _collect_asset_closure(site, tracked, {"index.html"}),
                {"assets/ui/ui.js"},
            )
            index.write_text(
                '<script src="assets/ui/ui.js"></script><div data-ui-load="calendar"></div>',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(OutputError, "Active data-ui"):
                _collect_asset_closure(site, tracked, {"index.html"})

    def test_diagram_presets(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            site = Path(temporary)
            diagrams = site / "assets" / "diagrams"
            diagrams.mkdir(parents=True)
            (site / "404.html").write_text("<p>Not found</p>", encoding="utf-8")
            index = site / "index.html"
            index.write_text(
                '<script src="assets/diagrams/diagram.js"></script>'
                '<div data-diagram><script type="application/json">{}</script></div>',
                encoding="utf-8",
            )
            (diagrams / "diagram.js").write_text("new URL('presets.json', HERE);\n", encoding="utf-8")
            tracked = {"404.html", "index.html", "assets/diagrams/diagram.js"}
            self.assertEqual(
                _collect_asset_closure(site, tracked, {"index.html"}),
                {"assets/diagrams/diagram.js"},
            )
            index.write_text(
                '<script src="assets/diagrams/diagram.js"></script><div data-diagram="named"></div>',
                encoding="utf-8",
            )
            with self.assertRaises(OutputError):
                _collect_asset_closure(site, tracked, {"index.html"})
            (diagrams / "presets.json").write_text('{"presets":{}}', encoding="utf-8")
            tracked.add("assets/diagrams/presets.json")
            self.assertEqual(
                _collect_asset_closure(site, tracked, {"index.html"}),
                {"assets/diagrams/diagram.js", "assets/diagrams/presets.json"},
            )

    def test_route_download_label_requires_exact_blob_context(self) -> None:
        block = "\n".join((
            'const objectUrl = URL.createObjectURL(blob);',
            'const download = document.createElement("a");',
            'download.href = objectUrl;',
            'download.download = "shadowplayer-route-demo.json";',
            'download.hidden = true;',
            'root.append(download);',
            'download.click();',
            'download.remove();',
            'window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);',
        ))
        label = "shadowplayer-route-demo.json"
        parent = "assets/route-demo.js"
        self.assertEqual(_extract_js_references(block, parent), ())
        self.assertEqual(_extract_js_references(block, "assets/other.js"), (label,))
        for ambiguous in (
            block.replace('document.createElement("a")', 'document.createElement("img")'),
            block.replace("download.href = objectUrl;", "download.href = remoteUrl;"),
            block.replace("download.click();", "download.src = remoteUrl;"),
            "const example = " + chr(96) + "\n" + block + "\n" + chr(96) + ";",
            block + "\n" + block,
        ):
            with self.subTest(context=ambiguous[:60]):
                self.assertIn(label, _extract_js_references(ambiguous, parent))

        for reference in (
            'fetch("shadowplayer-route-demo.json")',
            'import("shadowplayer-route-demo.json")',
            'new URL("shadowplayer-route-demo.json", import.meta.url)',
            'other.href = "shadowplayer-route-demo.json";',
            'other.src = "shadowplayer-route-demo.json";',
            'download.download = "other.json";',
        ):
            expected = "other.json" if "other.json" in reference else label
            with self.subTest(reference=reference):
                self.assertIn(expected, _extract_js_references(block + "\n" + reference, parent))

    def test_route_download_label_does_not_hide_missing_loaded_asset(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            site = Path(temporary)
            (site / "assets").mkdir()
            (site / "404.html").write_text("<p>Not found</p>", encoding="utf-8")
            (site / "index.html").write_text('<script src="assets/route-demo.js"></script>', encoding="utf-8")
            (site / "assets" / "route-demo.js").write_text(
                'fetch("shadowplayer-route-demo.json");\n', encoding="utf-8",
            )
            tracked = {"index.html", "404.html", "assets/route-demo.js"}
            with self.assertRaisesRegex(OutputError, "untracked asset"):
                _collect_asset_closure(site, tracked, {"index.html"})

    def test_learning_labels(self) -> None:
        cases = (
            ("app-ui/learning-data.mjs", 'const names = ["manifest.json", "samples.json"];'),
            ("app-ui/learning-data-model.mjs", 'const names = ["manifest.json", "samples.json", "session-01.json", "operation-log.json", "imported-manifest.json"];'),
        )
        for parent, code in cases:
            self.assertEqual(_extract_js_references(code, parent), ())
        for parent, expression, expected in (
            ("app-ui/learning-data.mjs", 'fetch("manifest.json")', "manifest.json"),
            ("app-ui/learning-data.mjs", 'import("samples.json")', "samples.json"),
            ("app-ui/learning-data-model.mjs", 'new URL("session-01.json", import.meta.url)', "session-01.json"),
        ):
            self.assertEqual(_extract_js_references(expression, parent), (expected,))

    def test_release_root_generated_references_are_scoped_to_release_module(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            site = Path(temporary)
            (site / "assets").mkdir()
            (site / "404.html").write_text("<p>Not found</p>", encoding="utf-8")
            (site / "index.html").write_text(
                '<script type="module" src="assets/releases.mjs"></script>',
                encoding="utf-8",
            )
            references = (
                "data/latest-release.json",
                "version.json",
                "data/releases.json",
                "data/changes.json",
                "data/deployment.json",
                "data/tests.json",
            )
            module_text = "\n".join(f'fetchJson("{path}")' for path in references)
            module_text += '\nconst copy = "./release-strings.json?v=sync45-1";\n'
            module_text += '\nconst sbom = localUrl("docs/sbom.cdx.json");\n'
            (site / "assets" / "releases.mjs").write_text(module_text, encoding="utf-8")
            (site / "assets" / "release-strings.json").write_text("{}", encoding="utf-8")
            tracked = {
                "404.html",
                "index.html",
                "assets/releases.mjs",
                "assets/release-strings.json",
            }
            selected = _collect_asset_closure(site, tracked, {"index.html"})
            self.assertEqual(selected, {"assets/releases.mjs", "assets/release-strings.json"})

            (site / "assets" / "other.mjs").write_text(
                'fetchJson("data/latest-release.json")', encoding="utf-8"
            )
            with self.assertRaises(OutputError):
                _collect_asset_closure(site, tracked | {"assets/other.mjs"}, {"assets/other.mjs"})

            (site / "assets" / "releases.mjs").write_text(
                'localUrl("docs/sbom-other.cdx.json")', encoding="utf-8"
            )
            with self.assertRaises(OutputError):
                _collect_asset_closure(site, tracked, {"index.html"})

            (site / "assets" / "other.mjs").write_text(
                'localUrl("docs/sbom.cdx.json")', encoding="utf-8"
            )
            with self.assertRaises(OutputError):
                _collect_asset_closure(site, tracked | {"assets/other.mjs"}, {"assets/other.mjs"})

    def test_installed_files_parent_data_reference_stays_in_asset_closure(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            site = Path(temporary)
            (site / "assets").mkdir()
            (site / "data").mkdir()
            (site / "404.html").write_text("<p>Not found</p>", encoding="utf-8")
            (site / "installed-files.html").write_text(
                '<link rel="stylesheet" href="assets/installed-files.css?v=installed46-1">'
                '<script type="module" src="assets/installed-files.mjs?v=installed46-1"></script>',
                encoding="utf-8",
            )
            (site / "assets" / "installed-files.css").write_text("body { color: black; }", encoding="utf-8")
            (site / "assets" / "installed-files.mjs").write_text(
                'const strings = "./installed-files-strings.json?v=installed46-1";'
                'const data = "../data/installed-files.json?v=installed46-1";',
                encoding="utf-8",
            )
            (site / "assets" / "installed-files-strings.json").write_text("{}", encoding="utf-8")
            (site / "data" / "installed-files.json").write_text("{}", encoding="utf-8")
            tracked = {
                "404.html",
                "installed-files.html",
                "assets/installed-files.css",
                "assets/installed-files.mjs",
                "assets/installed-files-strings.json",
                "data/installed-files.json",
            }
            selected = _collect_asset_closure(site, tracked, {"installed-files.html"})
            self.assertEqual(
                selected,
                {
                    "assets/installed-files.css",
                    "assets/installed-files.mjs",
                    "assets/installed-files-strings.json",
                    "data/installed-files.json",
                },
            )
    def test_release_strings_are_required_only_with_the_release_module(self) -> None:
        self.assertEqual(release_resource_paths({"assets/release-strings.json"}), frozenset())
        self.assertEqual(
            release_resource_paths({"assets/releases.mjs", "assets/release-strings.json"}),
            frozenset({"assets/releases.mjs", "assets/release-strings.json"}),
        )
        with self.assertRaises(OutputError):
            release_resource_paths({"assets/releases.mjs"})


class LinuxReleaseAssetTests(unittest.TestCase):
    module_path = "assets/linux-release.mjs"
    strings_path = "assets/linux-strings.json"
    release_path = "assets/linux-release.json"
    inventory_path = "assets/installed-linux.json"
    module_text = (
        'const ROOT = new URL("../", import.meta.url);\n'
        'const RELEASE_URL = new URL("./linux-release.json", import.meta.url);\n'
        'const INVENTORY_URL = new URL("./installed-linux.json", import.meta.url);\n'
        'const LATEST_RELEASE_URL = new URL("data/latest-release.json", ROOT);\n'
        'const VERSION_URL = new URL("version.json", ROOT);\n'
        'const STRINGS_URL = new URL("./linux-strings.json?v=linux102-2", import.meta.url);\n'
    )

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.site = Path(temporary.name)
        (self.site / "assets").mkdir()
        (self.site / "404.html").write_text("<p>Not found</p>", encoding="utf-8")
        (self.site / "index.html").write_text(
            '<script type="module" src="assets/linux-release.mjs?v=linux102-3"></script>', encoding="utf-8"
        )
        (self.site / self.module_path).write_text(self.module_text, encoding="utf-8")
        (self.site / self.strings_path).write_text("{}", encoding="utf-8")
        self.tracked = {"404.html", "index.html", self.module_path, self.strings_path}

    def test_exact_linux_module_needs_no_unpublished_metadata(self) -> None:
        expected = {self.module_path, self.strings_path}
        self.assertEqual(_collect_asset_closure(self.site, self.tracked, {"index.html"}), expected)

    def test_linux_metadata_requires_the_complete_tracked_pair(self) -> None:
        release = self.site / self.release_path
        inventory = self.site / self.inventory_path
        pair = {self.release_path, self.inventory_path}
        for relative in pair:
            with self.subTest(tracked_but_missing=relative):
                with self.assertRaisesRegex(OutputError, "absent or present together"):
                    _collect_asset_closure(self.site, self.tracked | {relative}, {"index.html"})
        release.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(OutputError, "absent or present together"):
            _collect_asset_closure(self.site, self.tracked | {self.release_path}, {"index.html"})
        inventory.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(OutputError, "two tracked files"):
            _collect_asset_closure(self.site, self.tracked | {self.inventory_path}, {"index.html"})
        (self.site / "assets" / "unused.json").write_text("{}", encoding="utf-8")
        self.assertEqual(
            _collect_asset_closure(self.site, self.tracked | pair | {"assets/unused.json"}, {"index.html"}),
            {self.module_path, self.strings_path} | pair,
        )

    def test_linux_metadata_refuses_links_directories_and_case_aliases(self) -> None:
        release = self.site / self.release_path
        inventory = self.site / self.inventory_path
        inventory.write_text("{}", encoding="utf-8")
        release.mkdir()
        tracked = self.tracked | {self.release_path, self.inventory_path}
        with self.assertRaisesRegex(OutputError, "regular file"):
            _collect_asset_closure(self.site, tracked, {"index.html"})
        release.rmdir()
        with self.assertRaisesRegex(OutputError, "must not use asset aliases"):
            _collect_asset_closure(
                self.site, self.tracked | {"assets/Linux-Release.json", self.inventory_path}, {"index.html"}
            )
        try:
            release.symlink_to(inventory)
        except (OSError, NotImplementedError):
            return
        with self.assertRaisesRegex(OutputError, "regular file"):
            _collect_asset_closure(self.site, tracked, {"index.html"})

    def test_linux_url_exception_requires_exact_unaliased_declarations(self) -> None:
        for text in (
            self.module_text.replace('new URL("../",', 'new URL("./",'),
            self.module_text.replace('new URL("version.json", ROOT)', 'new URL("version.json", import.meta.url)'),
            self.module_text.replace('"data/latest-release.json"', '"assets/data/latest-release.json"'),
            self.module_text.replace('"./installed-linux.json"', '"./installed-linux.json?unexpected=1"'),
            "/*\n" + self.module_text + "\n*/\n",
            self.module_text + 'fetch("assets/version.json");\n',
            self.module_text + 'fetch("./linux-release.json");\n',
        ):
            with self.subTest(text=text):
                (self.site / self.module_path).write_text(text, encoding="utf-8")
                with self.assertRaises(OutputError):
                    _collect_asset_closure(self.site, self.tracked, {"index.html"})

    def test_other_modules_keep_their_normal_reference_rules(self) -> None:
        other = "assets/other.mjs"
        (self.site / other).write_text(self.module_text, encoding="utf-8")
        with self.assertRaisesRegex(OutputError, "untracked asset"):
            _collect_asset_closure(self.site, self.tracked | {other}, {other})
        (self.site / other).write_text('fetch("data/latest-release.json");', encoding="utf-8")
        with self.assertRaisesRegex(
            OutputError,
            r"^Linux and current Windows release metadata must not use asset aliases: assets/data/latest-release\.json$",
        ):
            _collect_asset_closure(self.site, self.tracked | {other}, {other})
        legacy_tracked = {"404.html", other}
        with self.assertRaisesRegex(
            OutputError, r"^A public page references an untracked asset: assets/data/latest-release\.json$"
        ):
            _collect_asset_closure(self.site, legacy_tracked, {other})
        (self.site / other).write_text('fetch("version.json");', encoding="utf-8")
        with self.assertRaisesRegex(OutputError, "must not use asset aliases"):
            _collect_asset_closure(self.site, self.tracked | {other}, {other})
        # A legacy checkout without the Linux loader still follows the existing rules.
        (self.site / self.inventory_path).write_text("{}", encoding="utf-8")
        self.assertEqual(_collect_asset_closure(self.site, legacy_tracked, {other}), set())


class SitemapTests(unittest.TestCase):
    def test_sitemap_lastmod_is_updated_for_exact_canonical_pages(self) -> None:
        page_map = {
            CANONICAL_ROOT + "/": "index.html",
            CANONICAL_ROOT + "/app-ui/": "app-ui/index.html",
        }
        raw = (
            f'<urlset xmlns="{SITEMAP_NAMESPACE}">'
            f"<url><loc>{CANONICAL_ROOT}/</loc><lastmod>2020-01-01</lastmod></url>"
            f"<url><loc>{CANONICAL_ROOT}/app-ui/</loc></url>"
            "</urlset>"
        ).encode("utf-8")
        result = validate_and_rewrite_sitemap(raw, page_map, {"index.html": "2026-12-22", "app-ui/index.html": "2026-12-15"})
        root = ET.fromstring(result)
        values = {
            row.find(f"{{{SITEMAP_NAMESPACE}}}loc").text: row.find(f"{{{SITEMAP_NAMESPACE}}}lastmod").text
            for row in root.findall(f"{{{SITEMAP_NAMESPACE}}}url")
        }
        self.assertEqual(values[CANONICAL_ROOT + "/"], "2026-12-22")
        self.assertEqual(values[CANONICAL_ROOT + "/app-ui/"], "2026-12-15")

    def test_sitemap_rejects_external_duplicate_and_noncanonical_urls(self) -> None:
        page_map = {CANONICAL_ROOT + "/": "index.html"}
        external = f'<urlset xmlns="{SITEMAP_NAMESPACE}"><url><loc>https://example.invalid/</loc></url></urlset>'.encode()
        duplicate = (
            f'<urlset xmlns="{SITEMAP_NAMESPACE}"><url><loc>{CANONICAL_ROOT}/</loc></url>'
            f'<url><loc>{CANONICAL_ROOT}/</loc></url></urlset>'
        ).encode()
        with self.assertRaises(OutputError):
            validate_and_rewrite_sitemap(external, page_map, {"index.html": "2026-12-22"})
        with self.assertRaises(OutputError):
            validate_and_rewrite_sitemap(duplicate, page_map, {"index.html": "2026-12-22"})

    def test_robots_blocks_disallowed_public_canonical_page(self) -> None:
        pages = [CANONICAL_ROOT + "/legal.html"]
        robots = (
            "User-agent: *\nDisallow: /ShadowPlayer/legal.html\nAllow: /\n"
            f"Sitemap: {CANONICAL_ROOT}/sitemap.xml\n"
        ).encode("utf-8")
        with self.assertRaises(OutputError):
            robots_allows_pages(robots, pages, CANONICAL_ROOT + "/sitemap.xml")

    def test_robots_must_allow_the_sitemap_it_advertises(self) -> None:
        robots = (
            "User-agent: *\nDisallow: /ShadowPlayer/sitemap.xml\n"
            f"Sitemap: {CANONICAL_ROOT}/sitemap.xml\n"
        ).encode("utf-8")
        with self.assertRaises(OutputError):
            robots_allows_pages(robots, (), CANONICAL_ROOT + "/sitemap.xml")


class VideoManifestTests(unittest.TestCase):
    @staticmethod
    def _valid_manifest() -> dict[str, object]:
        identifiers = ("01-tour", "02-website", "03-trailer", "04-tutorial", "05-hero")
        files: dict[str, dict[str, object]] = {}
        videos: list[dict[str, object]] = []
        for identifier in identifiers:
            video_path = f"{identifier}/{identifier}.mp4"
            poster_name = "shadowplayer_05_hero-poster.webp" if identifier == "05-hero" else "poster.webp"
            poster_path = f"{identifier}/{poster_name}"
            video_bytes = f"video:{identifier}".encode("ascii")
            poster_bytes = f"poster:{identifier}".encode("ascii")
            video_hash = hashlib.sha256(video_bytes).hexdigest()
            poster_hash = hashlib.sha256(poster_bytes).hexdigest()
            files[video_path] = {"bytes": len(video_bytes), "sha256": video_hash}
            files[poster_path] = {"bytes": len(poster_bytes), "sha256": poster_hash}
            videos.append(
                {
                    "id": identifier,
                    "src": video_path,
                    "poster": poster_path,
                    "vtt": None,
                    "chapters": None,
                    "webm": None,
                    "bytes": len(video_bytes),
                    "sha256": video_hash,
                    "webmBytes": None,
                    "webmSha256": None,
                }
            )
        return {"version": 1, "videos": videos, "files": files, "sourceFiles": {"01-tour/index.jsx": {"bytes": 1}}}

    def test_manifest_returns_only_finished_artifacts_but_preserves_public_source_metadata(self) -> None:
        manifest = self._valid_manifest()
        raw = json.dumps(manifest).encode("utf-8")
        parsed, artifacts = validate_video_manifest(raw)
        self.assertEqual(parsed["sourceFiles"], manifest["sourceFiles"])
        self.assertEqual(len(artifacts), 10)
        self.assertTrue(all(path.endswith((".mp4", ".webp")) for path in artifacts))

    def test_manifest_rejects_source_code_as_public_video_artifact(self) -> None:
        manifest = self._valid_manifest()
        manifest["files"]["01-tour/index.jsx"] = {"bytes": 1, "sha256": "0" * 64}
        with self.assertRaises(OutputError):
            validate_video_manifest(json.dumps(manifest).encode("utf-8"))


class FilmCaptionTests(unittest.TestCase):
    def test_d10_caption_set_requires_all_68_non_english_film_tracks(self) -> None:
        locales = (
            "en",
            "zh-Hans",
            "zh-Hant",
            "ja",
            "ko",
            "fr",
            "de",
            "es",
            "pt-BR",
            "it",
            "ru",
            "pl",
            "tr",
            "ar",
            "hi",
            "id",
            "th",
            "vi",
        )
        complete = {
            f"assets/film-captions/{film}/{locale}.vtt"
            for locale in locales
            if locale != "en"
            for film in ("01-tour", "02-website", "03-trailer", "04-tutorial")
        }
        self.assertEqual(len(complete), 68)
        selected = validate_film_caption_paths(complete, locales, feature_referenced=True)
        self.assertEqual(selected, frozenset(complete))
        with self.assertRaises(OutputError):
            validate_film_caption_paths(complete - {next(iter(complete))}, locales, feature_referenced=True)
        with self.assertRaises(OutputError):
            validate_film_caption_paths((), locales, feature_referenced=True)
        reversed_layout = {
            f"assets/film-captions/{locale}/{film}.vtt"
            for locale in locales
            if locale != "en"
            for film in ("01-tour", "02-website", "03-trailer", "04-tutorial")
        }
        with self.assertRaises(OutputError):
            validate_film_caption_paths(reversed_layout, locales, feature_referenced=True)

    def test_absent_optional_caption_set_is_allowed_until_feature_uses_it(self) -> None:
        self.assertEqual(validate_film_caption_paths((), ("en", "ja"), feature_referenced=False), frozenset())


class DocumentAndBoundaryTests(unittest.TestCase):
    def test_future_source_document_names_remain_public(self) -> None:
        for relative in ("docs/learning-files.md", "docs/release-sync.md"):
            _validate_public_document(relative, b"# Public integration notes")

    def test_public_english_markdown_is_accepted_and_sensitive_content_rejected(self) -> None:
        _validate_public_document("docs/architecture.md", b"# Architecture\nThis page describes the source layout.\n")
        for content in (
            "# Private note\nC:\\Users\\example\\file.txt\n",
            "# Non-English\n繁體中文\n",
            "# Credential\npassword: ghp_abcdefghijklmnopqrstuvwxyz0123456789\n",
        ):
            with self.subTest(content=content):
                with self.assertRaises(OutputError):
                    _validate_public_document("docs/architecture.md", content.encode("utf-8"))
        with self.assertRaises(OutputError):
            _validate_public_document("docs/private-handoff.md", b"# Handoff\n")

    def test_output_must_be_new_and_outside_both_checkouts(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "website"
            source = root / "source"
            parent = root / "published"
            site.mkdir()
            source.mkdir()
            parent.mkdir()
            valid_output = parent / "pages"
            validate_output_boundary(site, source, valid_output)
            with self.assertRaises(OutputError):
                validate_output_boundary(site, source, site / "pages")
            with self.assertRaises(OutputError):
                validate_output_boundary(site, source, source / "pages")
            valid_output.mkdir()
            with self.assertRaises(OutputError):
                validate_output_boundary(site, source, valid_output)

    def test_output_reparse_parent_is_rejected_when_supported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            site = root / "website"
            source = root / "source"
            site.mkdir()
            source.mkdir()
            link = root / "published-link"
            try:
                link.symlink_to(root, target_is_directory=True)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"Directory symlinks unavailable: {exc}")
            with self.assertRaises(OutputError):
                validate_output_boundary(site, source, link / "pages")


if __name__ == "__main__":
    unittest.main()
# Signature: OpenAI-Codex_GitHubREPOManager02
