# Authored by: OpenAI-Codex_PackageCI
"""Static contract tests for the native desktop packaging helper."""

import tempfile
import unittest
from pathlib import Path

import build_native_desktop as build


class LockContractTests(unittest.TestCase):
    def setUp(self):
        self.root = {"name": "shadowplayer-desktop", "version": "1.1.1"}
        self.crate = {
            "name": "example", "version": "1.0.0", "source": build.CRATES_IO,
            "checksum": "a" * 64,
        }

    def test_accepts_one_local_and_checksummed_registry_packages(self):
        result = build.lock_packages({"package": [self.root, self.crate]})
        self.assertEqual(result, {("example", "1.0.0"): "a" * 64})

    def test_rejects_untrusted_or_unpinned_packages(self):
        for change in ({"source": "git+https://example.invalid/repo"},
                       {"checksum": "f" * 63}, {"checksum": "A" * 64}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                build.lock_packages({"package": [self.root, self.crate | change]})

    def test_rejects_duplicate_and_extra_local_packages(self):
        for extra in (self.crate, {"name": "other", "version": "1.0.0"}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                build.lock_packages({"package": [self.root, self.crate, extra]})


class NoticeContractTests(unittest.TestCase):
    def test_rejects_private_paths_and_tokens(self):
        for text in ("/home/runner/private", "C:\\Users\\private",
                     "-----BEGIN PRIVATE KEY-----", "ghp_" + "a" * 24):
            with self.subTest(text=text):
                self.assertTrue(build.contains_private_text(text))

    def test_public_license_urls_are_not_local_paths(self):
        for text in ("MIT: https://opensource.org/license/mit/",
                     "Apache: http://www.apache.org/licenses/LICENSE-2.0",
                     "[License](https://www.apache.org/licenses/LICENSE-2.0)"):
            with self.subTest(text=text):
                self.assertFalse(build.contains_private_text(text))

    def test_local_paths_and_file_urls_are_rejected(self):
        for text in ("file:///etc/passwd", r"\\server\share\LICENSE",
                     "//server/share/LICENSE", r"D:\Code\LICENSE", "C:/Users/name",
                     "/home/name/LICENSE", "/Users/name/LICENSE", "~/LICENSE",
                     "https://example.org/C:\\Users\\name",
                     "$HOME/LICENSE", "%USERPROFILE%\\LICENSE",
                     "https://localhost/license", "https://user:pass@example.org/license"):
            with self.subTest(text=text):
                self.assertTrue(build.contains_private_text(text))

    def test_package_labels_never_include_paths(self):
        self.assertEqual(build.package_label({"name": "example", "version": "1.2.3"}),
                         "example@1.2.3")
        self.assertEqual(build.package_label({"name": "/home/user", "version": "1"}),
                         "unknown-package")

    def test_license_file_must_stay_in_package(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "crate"
            package.mkdir()
            outside = root / "LICENSE"
            outside.write_text("License text", encoding="utf-8")
            with self.assertRaises(ValueError):
                build.contained(outside, package)

    def test_html_license_is_not_accepted_as_plain_text(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            license_file = root / "LICENSE.html"
            license_file.write_text("<html>License</html>", encoding="utf-8")
            with self.assertRaises(ValueError):
                build.safe_license_text(license_file, root)

    def test_license_text_rejects_private_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            license_file = root / "LICENSE"
            license_file.write_text("/home/runner/private", encoding="utf-8")
            with self.assertRaises(ValueError):
                build.safe_license_text(license_file, root)


if __name__ == "__main__":
    unittest.main()
