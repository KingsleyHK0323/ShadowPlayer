"""Static publication contract tests for optional isolated preview fixtures."""

# Modified by: OpenAI-Codex_GitHubREPOManager02

from __future__ import annotations

import base64
import posixpath
import tempfile
import unittest
from pathlib import Path

import pages_output
import verify_output


CSP = (
    "default-src 'none'; script-src 'self'; script-src-attr 'none'; "
    "style-src 'self' 'unsafe-inline'; img-src data:; connect-src 'none'; "
    "object-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'self' about:"
)


def write(root: Path, relative: str, content: str) -> None:
    destination = root.joinpath(*relative.split("/"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content, encoding="utf-8")


def preview_fixture(root: Path) -> set[str]:
    """Create only the explicit publication contract in a temporary directory."""
    tracked = set(pages_output.PREVIEW_PAGES | pages_output.PREVIEW_ASSETS)
    tracked.update({"index.html", "app-ui/index.html", pages_output.PREVIEW_BRAND})
    brand = b"\x89PNG\r\n\x1a\nfixture"
    brand_path = root.joinpath(*pages_output.PREVIEW_BRAND.split("/"))
    brand_path.parent.mkdir(parents=True, exist_ok=True)
    brand_path.write_bytes(brand)
    image = base64.b64encode(brand).decode("ascii")
    for asset in pages_output.PREVIEW_ASSETS:
        write(root, asset, "/* fixture */\n")
    for page in pages_output.PREVIEW_PAGES:
        resources = []
        for asset in sorted(pages_output.PREVIEW_PAGE_RESOURCES[page]):
            reference = posixpath.relpath(asset, posixpath.dirname(page))
            resources.append(
                f'<link rel="stylesheet" href="{reference}">'
                if asset.endswith(".css") else f'<script src="{reference}"></script>'
            )
        write(root, page, '<meta name="robots" content="noindex">'
              f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'
              f'<img src="data:image/png;base64,{image}" alt="">'
              + "".join(resources))
    for page in ("index.html", "app-ui/index.html"):
        base = posixpath.dirname(page) or "."
        entry = posixpath.relpath("app-ui/preview/index.html", base)
        scripts = "".join(
            f'<script src="{posixpath.relpath(asset, base)}"></script>'
            for asset in ("app-ui/preview/copy.js", "app-ui/preview-entry.js")
        )
        write(root, page, scripts + f'<a data-preview-entry href="{entry}?lang=en#release">Preview</a>')
    return tracked


class PreviewPublicationTests(unittest.TestCase):
    def test_historical_site_without_preview_keeps_canonical_inventory(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write(root, "index.html", "<h1>Home</h1>")
            write(root, "app-ui/index.html", "<h1>App</h1>")
            tracked = set(pages_output.ROOT_PAGES | pages_output.APP_UI_PAGES | pages_output.FEATURE_PAGES)
            self.assertEqual(pages_output.preview_inventory(root, tracked), frozenset())
            self.assertEqual(len(pages_output.public_page_paths(tracked | {"installed-files.html"})), 30)
            verify_output._verify_preview_inventory(set())

    def test_complete_bundle_is_separate_from_canonical_pages(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tracked = preview_fixture(root)
            expected = pages_output.PREVIEW_PAGES | pages_output.PREVIEW_ASSETS
            self.assertEqual(pages_output.preview_inventory(root, tracked), expected)
            self.assertTrue(pages_output.PREVIEW_PAGES.isdisjoint(pages_output.public_page_paths(
                tracked | pages_output.ROOT_PAGES | pages_output.APP_UI_PAGES | pages_output.FEATURE_PAGES
            )))
            verify_output._verify_preview_inventory(set(expected) | {pages_output.PREVIEW_BRAND})
            for asset in pages_output.PREVIEW_ASSETS:
                self.assertTrue(pages_output._is_publishable_resource_path(asset))
            for path in ("app-ui/preview/private.js", "app-ui/preview/design/draft.css",
                         "app-ui/preview/design/index.html", "app-ui/preview/../private.js"):
                self.assertFalse(pages_output._is_publishable_resource_path(path))

    def test_missing_tracked_files_and_entry_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tracked = preview_fixture(root)
            for missing in ("app-ui/preview/design/lessons.js", "app-ui/preview/design/options.js",
                            "app-ui/preview/design/safety.js", "app-ui/preview/release/index.html",
                            "app-ui/preview-entry.js"):
                with self.subTest(missing=missing), self.assertRaises(pages_output.OutputError):
                    pages_output.preview_inventory(root, tracked - {missing})
            write(root, "app-ui/index.html", "<h1>Missing entry</h1>")
            with self.assertRaises(pages_output.OutputError):
                pages_output.preview_inventory(root, tracked)

    def test_unsafe_policy_references_and_navigation_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tracked = preview_fixture(root)
            page = "app-ui/preview/index.html"
            target = root.joinpath(*page.split("/"))
            original = target.read_text(encoding="utf-8")
            for modified in (
                original.replace("noindex", "index"),
                original.replace("connect-src 'none'", "connect-src *"),
                original.replace("default-src", "script-src-elem *; default-src"),
                original + '<script src="https://example.invalid/a.js"></script>',
                original + '<script src="../../../../outside.js"></script>',
                original + '<script>doSomething()</script>',
                original + '<button onclick="doSomething()">Action</button>',
                original + '<a href="../../../../outside.html">Outside</a>',
                original.replace('href="preview.css"', 'href="missing.css"'),
            ):
                with self.subTest(modified=modified), self.assertRaises(pages_output.OutputError):
                    write(root, page, modified)
                    pages_output.preview_inventory(root, tracked)
            write(root, page, original)

    def test_verifier_rejects_partial_or_extra_preview_output(self) -> None:
        expected = pages_output.PREVIEW_PAGES | pages_output.PREVIEW_ASSETS
        complete = set(expected) | {pages_output.PREVIEW_BRAND}
        for paths in (complete - {"app-ui/preview/design/player.js"},
                      complete | {"app-ui/preview/private.js"}, set(expected)):
            with self.assertRaises(verify_output.VerificationError):
                verify_output._verify_preview_inventory(paths)

    def test_embedded_brand_and_asset_references_are_checked(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            tracked = preview_fixture(root)
            with self.assertRaises(pages_output.OutputError):
                pages_output.preview_inventory(root, tracked - {pages_output.PREVIEW_BRAND})
            brand = root.joinpath(*pages_output.PREVIEW_BRAND.split("/"))
            brand.write_bytes(b"\x89PNG\r\n\x1a\nchanged")
            with self.assertRaises(pages_output.OutputError):
                pages_output.preview_inventory(root, tracked)
            tracked = preview_fixture(root)
            write(root, "app-ui/preview/design/safety.js", 'const path = "../../private.js";')
            with self.assertRaises(pages_output.OutputError):
                pages_output.preview_inventory(root, tracked)


if __name__ == "__main__":
    unittest.main()
