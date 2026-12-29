# Authored by: OpenAI-Codex_PackageCI
"""Static contract tests for the native desktop packaging helper."""

import hashlib
import importlib.util
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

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


# OpenAI-Codex_JourneyProbeFix
class JourneyHandoffTests(unittest.TestCase):
    def source(self, temp, name="first_journey.exe"):
        source = temp / "shadowplayer-package-target/release/examples" / name
        source.parent.mkdir(parents=True)
        source.write_bytes(b"probe")
        return source

    def test_cargo_hardlink_is_copied_independently(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            source = self.source(temp)
            os.link(source, source.with_name("cargo-dependency"))
            self.assertGreater(source.stat().st_nlink, 1)
            copied, digest = build.journey_handoff(temp, "win32")
            self.assertEqual(copied, temp / "shadowplayer-journey-probe/first_journey.exe")
            self.assertEqual(copied.stat().st_nlink, 1)
            self.assertEqual(copied.read_bytes(), b"probe")
            self.assertEqual(digest, hashlib.sha256(b"probe").hexdigest())
            self.assertFalse(os.path.samefile(source, copied))

    def test_rejects_reparse_points_and_symlinks(self):
        for mode, attributes in ((stat.S_IFREG, 0x400), (stat.S_IFLNK, 0)):
            info = SimpleNamespace(st_mode=mode, st_file_attributes=attributes)
            with self.subTest(mode=mode, attributes=attributes):
                with patch.object(Path, "lstat", return_value=info), self.assertRaises(ValueError):
                    build.probe_stat(Path("unused"))

    def test_occupied_stage_is_never_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            self.source(temp)
            stage = temp / "shadowplayer-journey-probe"
            stage.mkdir()
            marker = stage / "existing"
            marker.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                build.journey_handoff(temp, "win32")
            self.assertEqual(marker.read_bytes(), b"keep")

    def test_replaced_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            self.source(temp)
            with patch.object(build, "probe_identity", side_effect=[(1,), (1,), (1,), (2,)]):
                with self.assertRaises(ValueError):
                    build.journey_handoff(temp, "win32")

    def test_corrupt_copy_is_rejected(self):
        def corrupt(incoming, outgoing, length):
            outgoing.write(b"X" * len(incoming.read(length)))

        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            self.source(temp)
            with patch.object(build.shutil, "copyfileobj", side_effect=corrupt):
                with self.assertRaises(ValueError):
                    build.journey_handoff(temp, "win32")

    @unittest.skipUnless(build.sys.platform == "linux", "Linux executable mode")
    def test_linux_copy_is_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            self.source(temp, "first_journey")
            copied, _ = build.journey_handoff(temp, "linux")
            self.assertTrue(os.access(copied, os.X_OK))

    def test_rejects_empty_or_unsupported_probe(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            self.source(temp).write_bytes(b"")
            for platform in ("win32", "unsupported"):
                with self.subTest(platform=platform), self.assertRaises(ValueError):
                    build.journey_handoff(temp, platform)


# OpenAI-Codex_GitHubREPOManager02
class FileIdentityClockTests(unittest.TestCase):
    # OpenAI-Codex_WinProbeClock
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "desktop/layout_evidence.py"
        spec = importlib.util.spec_from_file_location("layout_evidence", path)
        cls.layout = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.layout)

    def test_platform_clocks_and_replacement_fields(self):
        fields = dict(st_mode=stat.S_IFREG, st_nlink=1, st_size=10, st_dev=2,
                      st_ino=3, st_mtime_ns=4, st_ctime_ns=5, st_birthtime_ns=6)
        original = SimpleNamespace(**fields)
        changed_ctime = SimpleNamespace(**(fields | {"st_ctime_ns": 7}))
        for identity in (build.probe_identity, self.layout.file_identity):
            with self.subTest(identity=identity.__name__):
                self.assertEqual(identity(original, windows=True), identity(changed_ctime, windows=True))
                self.assertNotEqual(identity(original, windows=False), identity(changed_ctime, windows=False))
                for field in ("st_birthtime_ns", "st_dev", "st_ino", "st_size", "st_mtime_ns"):
                    changed = SimpleNamespace(**(fields | {field: fields[field] + 1}))
                    self.assertNotEqual(identity(original, windows=True), identity(changed, windows=True))
                legacy = SimpleNamespace(**{k: v for k, v in fields.items() if k != "st_birthtime_ns"})
                self.assertEqual(identity(legacy, windows=True), identity(legacy, windows=False))

    def test_regular_file_path_and_handle_agree(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "sample"
            path.write_bytes(b"sample")
            with path.open("rb") as stream:
                opened = os.fstat(stream.fileno())
                for identity in (build.probe_identity, self.layout.file_identity):
                    self.assertEqual(identity(path.lstat()), identity(opened))
                    self.assertEqual(opened.st_ctime_ns, os.fstat(stream.fileno()).st_ctime_ns)


class MetadataGraphTests(unittest.TestCase):
    def setUp(self):
        self.packages = [
            {"id": "root", "name": "shadowplayer-desktop", "version": "1.1.1", "source": None},
            *({"id": name, "name": name, "version": "1.0.0", "source": build.CRATES_IO}
              for name in ("build", "macro", "windows", "linux")),
        ]
        self.locked = {(p["name"], p["version"]): "a" * 64 for p in self.packages[1:]}

    def metadata(self, platform):
        return {"packages": self.packages, "resolve": {"root": "root", "nodes": [
            {"id": "root", "dependencies": ["build", platform]},
            {"id": "build", "dependencies": ["macro"]},
            {"id": "macro", "dependencies": ["build"]},
            {"id": platform, "dependencies": []},
        ]}}

    def test_target_graph_includes_build_and_proc_macro_dependencies(self):
        for platform, other in (("windows", "linux"), ("linux", "windows")):
            with self.subTest(platform=platform):
                all_packages, reachable = build.reachable_packages(self.metadata(platform), self.locked)
                self.assertEqual(len(all_packages), 5)
                self.assertEqual({p["id"] for p in reachable}, {"root", "build", "macro", platform})
                self.assertNotIn(other, {p["id"] for p in reachable})

    def test_platform_can_omit_other_platform_packages(self):
        full = self.metadata("windows")
        filtered = self.metadata("linux")
        filtered["packages"] = [p for p in filtered["packages"] if p["id"] != "windows"]
        table, reachable = build.platform_packages(full, filtered, self.locked)
        self.assertIn("windows", table)
        self.assertNotIn("windows", {p["id"] for p in reachable})
        changed = dict(filtered, packages=[dict(p) for p in filtered["packages"]])
        changed["packages"][-1]["name"] = "other"
        with self.assertRaises(ValueError):
            build.platform_packages(full, changed, self.locked | {("other", "1.0.0"): "a" * 64})

    def test_rejects_invalid_graphs(self):
        import copy

        valid = self.metadata("windows")
        invalid = []
        for change in ("empty", "missing-root", "wrong-root", "duplicate-node", "unknown-dependency",
                       "unknown-node", "duplicate-package", "unlocked-inactive-package"):
            data = copy.deepcopy(valid)
            graph = data["resolve"]
            if change == "empty":
                graph["nodes"] = []
            elif change == "missing-root":
                graph["nodes"].pop(0)
            elif change == "wrong-root":
                graph["root"] = "build"
            elif change == "duplicate-node":
                graph["nodes"].append(graph["nodes"][0])
            elif change == "unknown-dependency":
                graph["nodes"][0]["dependencies"].append("missing")
            elif change == "unknown-node":
                graph["nodes"].append({"id": "missing", "dependencies": []})
            elif change == "duplicate-package":
                data["packages"].append(data["packages"][0])
            else:
                data["packages"][-1]["source"] = "git+https://example.org/repo"
            invalid.append((change, data))
        for change, data in invalid:
            with self.subTest(change=change), self.assertRaises(ValueError):
                build.reachable_packages(data, self.locked)

    def test_requires_exact_native_host_on_both_platforms(self):
        hosts = {"win32": "x86_64-pc-windows-msvc", "linux": "x86_64-unknown-linux-gnu"}
        for platform, host in hosts.items():
            with self.subTest(platform=platform):
                self.assertEqual(build.target_triple(platform, "rustc 1.95.0\nhost: " + host), host)
                for invalid in ("", "host: aarch64-unknown-linux-gnu",
                                "host: " + host + "\nhost: " + host):
                    with self.assertRaises(ValueError):
                        build.target_triple(platform, invalid)


# OpenAI-Codex_GitHubREPOManager02
class PackageTargetTests(unittest.TestCase):
    def test_only_exact_missing_nom_examples_are_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            manifest = root / "Cargo.toml"
            manifest.write_text("[package]\n", encoding="utf-8")
            (root / "src").mkdir()
            (root / "src/lib.rs").write_text("pub fn example() {}\n", encoding="utf-8")
            targets = [{"kind": ["lib"], "name": "nom", "src_path": str(root / "src/lib.rs")}]
            targets.extend({"kind": ["example"], "name": name,
                            "src_path": str(root / "examples" / (name + ".rs"))}
                           for name in build.NOM_EXAMPLES)
            package = {"name": "nom", "version": "7.1.3", "source": build.CRATES_IO,
                       "manifest_path": str(manifest), "targets": targets}
            locked = {("nom", "7.1.3"): build.NOTICE_PINS["nom@7.1.3"]["crate_sha256"]}
            build.validate_package_targets(package, root, locked)
            for target in ({"kind": ["bench"], "name": "json", "src_path": str(root / "examples/json.rs")},
                           {"kind": ["test"], "name": "json", "src_path": str(root / "tests/json.rs")},
                           {"kind": ["lib"], "name": "json", "src_path": str(root / "src/missing.rs")},
                           {"kind": ["example"], "name": "other", "src_path": str(root / "examples/other.rs")},
                           {"kind": ["example"], "name": "json", "src_path": str(root / "elsewhere/json.rs")},
                           {"kind": ["example"], "name": "json", "src_path": str(root / "../json.rs")}):
                with self.subTest(target=target), self.assertRaises(ValueError):
                    build.validate_package_targets(package | {"targets": [target]}, root, locked)
            with self.assertRaises(ValueError):
                build.validate_package_targets(package, root, {})
            (root / "examples").mkdir()
            (root / "examples/json.rs").write_text("fn main() {}\n", encoding="utf-8")
            build.validate_package_targets(package, root, locked)

    def test_pinned_local_license_must_match_upstream_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            manifest = root / "Cargo.toml"
            manifest.write_text("[package]\n", encoding="utf-8")
            license_file = root / "LICENSE"
            content = b"Synthetic license text"
            license_file.write_bytes(content)
            package = {"manifest_path": str(manifest)}
            pin = {"size": len(content), "sha256": hashlib.sha256(content).hexdigest()}
            with patch.dict(build.NOTICE_PINS, {"nom@7.1.3": pin}, clear=True):
                self.assertEqual(build.pinned_local_license(package, root, "nom@7.1.3")[0][0], "LICENSE")
                license_file.write_bytes(content + b"x")
                with self.assertRaises(ValueError):
                    build.pinned_local_license(package, root, "nom@7.1.3")


# OpenAI-Codex_GitHubREPOManager02
class UpstreamEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.text = "Synthetic license evidence\n"
        self.pin = {"repository": "https://github.com/example/nom",
                    "url": "https://github.com/example/nom/blob/commit/LICENSE",
                    "size": len(self.text.encode("utf-8")),
                    "sha256": hashlib.sha256(self.text.encode("utf-8")).hexdigest(),
                    "spdx": "MIT", "crate_sha256": "a" * 64}
        self.package = {"id": "nom", "name": "nom", "version": "7.1.3",
                        "source": build.CRATES_IO, "license": "MIT",
                        "repository": "https://github.com/example/nom"}
        self.document = {"schema": 1, "modifiedBy": "OpenAI-Codex_native111_notice_evidence",
                         "texts": {"nom@7.1.3": self.text}}
        self.locked = {("nom", "7.1.3"): "a" * 64}

    def test_requires_exact_pinned_text_and_package_provenance(self):
        with patch.dict(build.NOTICE_PINS, {"nom@7.1.3": self.pin}, clear=True):
            self.assertEqual(build.validate_notice_evidence(
                self.document, {"nom": self.package}, self.locked), self.document["texts"])
            for change in ({"source": "git+https://example.org/nom"}, {"license": "Apache-2.0"},
                           {"repository": "https://github.com/example/other"}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    build.validate_notice_evidence(self.document, {"nom": self.package | change}, self.locked)
            with self.assertRaises(ValueError):
                build.validate_notice_evidence(self.document, {"nom": self.package}, {})
            for text in ("", self.text + "x", self.text.replace("Synthetic", "Different")):
                with self.subTest(text=text), self.assertRaises(ValueError):
                    build.validate_notice_evidence(
                        self.document | {"texts": {"nom@7.1.3": text}}, {"nom": self.package}, self.locked)

    def test_rejects_schema_extra_entries_and_duplicate_keys(self):
        with patch.dict(build.NOTICE_PINS, {"nom@7.1.3": self.pin}, clear=True):
            for document in (self.document | {"schema": True}, self.document | {"schema": 2},
                             self.document | {"modifiedBy": "other"}, self.document | {"extra": 1},
                             self.document | {"texts": {}},
                             self.document | {"texts": {"nom@7.1.3": self.text, "other": self.text}}):
                with self.subTest(document=document), self.assertRaises(ValueError):
                    build.validate_notice_evidence(document, {"nom": self.package}, self.locked)
        with self.assertRaises(ValueError):
            build.unique_json_object([("schema", 1), ("schema", 1)])

    def test_validates_both_pins_even_when_one_is_not_reachable(self):
        second = self.package | {"id": "clipboard", "name": "clipboard-win", "version": "5.5.1",
                                 "license": "BSL-1.0", "repository": "https://github.com/example/clipboard"}
        second_pin = self.pin | {"repository": "https://github.com/example/clipboard",
                                 "url": "https://github.com/example/clipboard/blob/commit/LICENSE",
                                 "spdx": "BSL-1.0", "crate_sha256": "b" * 64}
        pins = {"nom@7.1.3": self.pin, "clipboard-win@5.5.1": second_pin}
        document = self.document | {"texts": {"nom@7.1.3": self.text, "clipboard-win@5.5.1": self.text}}
        packages = {"nom": self.package, "clipboard": second}
        locked = self.locked | {("clipboard-win", "5.5.1"): "b" * 64}
        root = {"id": "root", "name": "shadowplayer-desktop", "version": "1.1.1", "source": None}
        full = {"packages": [root, self.package, second], "resolve": {"root": "root", "nodes": [
            {"id": "root", "dependencies": ["nom", "clipboard"]},
            {"id": "nom", "dependencies": []}, {"id": "clipboard", "dependencies": []}]}}
        linux = {"packages": [root, self.package], "resolve": {"root": "root", "nodes": [
            {"id": "root", "dependencies": ["nom"]}, {"id": "nom", "dependencies": []}]}}
        with patch.dict(build.NOTICE_PINS, pins, clear=True):
            table, reachable = build.platform_packages(full, linux, locked)
            self.assertNotIn("clipboard", {p["id"] for p in reachable})
            self.assertEqual(build.validate_notice_evidence(document, table, locked), document["texts"])
            broken = document | {"texts": document["texts"] | {"clipboard-win@5.5.1": self.text + "x"}}
            with self.assertRaises(ValueError):
                build.validate_notice_evidence(broken, packages, locked)
            with self.assertRaises(ValueError):
                build.validate_notice_evidence(document, {"nom": self.package}, locked)

    def test_real_pins_are_version_specific_and_complete(self):
        self.assertEqual(set(build.NOTICE_PINS), {"clipboard-win@5.5.1", "nom@7.1.3"})
        self.assertEqual(build.NOTICE_PINS["clipboard-win@5.5.1"]["spdx"], "BSL-1.0")
        self.assertEqual(build.NOTICE_PINS["nom@7.1.3"]["spdx"], "MIT")
        self.assertEqual(build.NOTICE_PINS["nom@7.1.3"]["repository"], "https://github.com/Geal/nom")
        self.assertEqual(build.NOTICE_PINS["clipboard-win@5.5.1"]["repository"],
                         "https://github.com/DoumanAsh/clipboard-win")
        for pin in build.NOTICE_PINS.values():
            self.assertEqual(len(pin["sha256"]), 64)
            self.assertEqual(len(pin["crate_sha256"]), 64)
            self.assertTrue(pin["url"].startswith("https://github.com/"))


# OpenAI-Codex_NoticeFormatM
class NativeNoticeReceiverTests(unittest.TestCase):
    @staticmethod
    def load_module(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_generated_notices_match_receivers(self):
        root = Path(__file__).resolve().parents[2]
        windows = self.load_module("notice_stage_bundle", root / "packaging/windows/beta/stage_bundle.py")
        linux_dir = root / "packaging/linux"
        dependencies = self.load_module("dependencies", linux_dir / "dependencies.py")
        with patch.dict(sys.modules, {"dependencies": dependencies}):
            linux = self.load_module("notice_linux_build", linux_dir / "build.py")

        raw = "Synthetic upstream license \t\r\nCopyright example  \r\n"
        encoded = raw.encode("utf-8")
        pin = {"repository": "https://github.com/example/nom", "url": "https://github.com/example/nom/LICENSE",
               "size": len(encoded), "sha256": hashlib.sha256(encoded).hexdigest(),
               "spdx": "MIT", "crate_sha256": "a" * 64}
        nom = {"name": "nom", "version": "7.1.3", "source": build.CRATES_IO,
               "license": "MIT", "repository": pin["repository"]}
        slint = {"name": "slint", "version": "1.0.0", "source": build.CRATES_IO,
                 "license": build.SLINT_LICENSE}
        desktop = {"name": "shadowplayer-desktop", "version": "1.1.1", "source": None}
        locked = {("nom", "7.1.3"): "a" * 64, ("slint", "1.0.0"): "b" * 64}
        document = {"schema": 1, "modifiedBy": "OpenAI-Codex_native111_notice_evidence",
                    "texts": {"nom@7.1.3": raw}}
        with patch.dict(build.NOTICE_PINS, {"nom@7.1.3": pin}, clear=True), \
                patch.object(build, "validate_package_targets"), \
                patch.object(build, "license_files", return_value=[("LICENSE", "Slint license \t\r")]), \
                patch.object(build, "pinned_local_license", return_value=[("LICENSE", raw)]):
            evidence = build.validate_notice_evidence(document, {"nom": nom}, locked)
            result = build.notices([desktop, slint, nom], locked, Path("."), Path("."), evidence)
            with self.assertRaises(ValueError):
                build.validate_notice_evidence(document | {"texts": {"nom@7.1.3": raw.rstrip()}},
                                             {"nom": nom}, locked)

        self.assertIn("Selected Slint licensing reference: LicenseRef-Slint-Royalty-free-2.0\n", result)
        self.assertNotIn("LicenseRef-Slint-Royalty-free-2.0.\n", result)
        self.assertIn("slint 1.0.0\n", result)
        self.assertIn("Copyright example\n", result)
        for value in (pin["sha256"], pin["crate_sha256"], pin["url"]):
            self.assertIn(value, result)
        self.assertNotIn("\r", result)
        self.assertTrue(result.endswith("\n") and not result.endswith("\n\n"))
        self.assertFalse(any(line.endswith((" ", "\t")) for line in result.splitlines()))

        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            notice = temp / "shadowplayer-native-notices.txt"
            notice.write_bytes(result.encode("utf-8"))
            windows.validate_native_notices(notice)
            executable = temp / "shadowplayer-package-target/release/shadowplayer-desktop"
            executable.parent.mkdir(parents=True)
            header = bytearray(64)
            header[:6] = b"\x7fELF\x02\x01"
            header[16:18] = (2).to_bytes(2, "little")
            header[18:20] = (62).to_bytes(2, "little")
            executable.write_bytes(header)
            app = temp / "app"
            (app / "ThirdPartyNotices").mkdir(parents=True)
            environment = {"SHADOWPLAYER_NATIVE_DESKTOP": str(executable),
                           "SHADOWPLAYER_NATIVE_NOTICES": str(notice),
                           "SHADOWPLAYER_NATIVE_DESKTOP_SHA256": hashlib.sha256(header).hexdigest(),
                           "SHADOWPLAYER_NATIVE_NOTICES_SHA256": hashlib.sha256(notice.read_bytes()).hexdigest()}
            with patch.dict(os.environ, environment):
                linux._stage_native_desktop(app, temp)
            self.assertEqual((app / "ThirdPartyNotices/shadowplayer-native-notices.txt").read_bytes(),
                             notice.read_bytes())
            for broken in (result.replace("2.0\n", "2.0.\n"), result + "\n",
                           result.replace("slint 1.0.0\n", "slint invalid\n")):
                notice.write_bytes(broken.encode("utf-8"))
                with self.subTest(broken=broken[:80]), self.assertRaises(windows.BundleStageError):
                    windows.validate_native_notices(notice)
            for index, broken in enumerate((result.replace("\n", "\r\n"),
                                             result.replace("Copyright example", "Copyright\0example"),
                                             result.replace("Copyright example", "Copyright example "))):
                notice.write_bytes(broken.encode("utf-8"))
                environment["SHADOWPLAYER_NATIVE_NOTICES_SHA256"] = hashlib.sha256(notice.read_bytes()).hexdigest()
                bad_app = temp / f"bad-{index}"
                (bad_app / "ThirdPartyNotices").mkdir(parents=True)
                with patch.dict(os.environ, environment), self.assertRaises(linux.LinuxBuildError):
                    linux._stage_native_desktop(bad_app, temp)

    def test_invalid_notice_data_is_rejected(self):
        for text in ("bad\0text", "\ud800"):
            with self.subTest(text=repr(text)), self.assertRaises((ValueError, UnicodeError)):
                build.canonical_notice_text(text)


# OpenAI-Codex_BuildVideoNative
class VideoContractTests(unittest.TestCase):
    def test_child_environment_excludes_unrelated_credentials(self):
        env = build.child_environment({
            "PATH": "toolchain", "GITHUB_SHA": "a" * 40,
            "GITHUB_TOKEN": "synthetic", "UNRELATED_SECRET": "synthetic",
            "SHADOWPLAYER_FFMPEG_SHA256": "b" * 64,
        })
        self.assertEqual(set(env), {"PATH", "GITHUB_SHA", "SHADOWPLAYER_FFMPEG_SHA256"})

    def test_video_inputs_require_exact_path_and_lowercase_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            env = {"SHADOWPLAYER_VIDEO_TOOLS": str(temp / "shadowplayer-video-tools"),
                   "SHADOWPLAYER_FFMPEG_SHA256": "a" * 64,
                   "SHADOWPLAYER_FFPROBE_SHA256": "b" * 64,
                   "SHADOWPLAYER_VIDEO_SOURCE_SHA256": "c" * 64}
            for change in ({"SHADOWPLAYER_VIDEO_TOOLS": str(temp / "other")},
                           {"SHADOWPLAYER_FFMPEG_SHA256": "A" * 64},
                           {"SHADOWPLAYER_FFPROBE_SHA256": ""}):
                with self.subTest(change=change), patch.dict(os.environ, env | change, clear=True):
                    with self.assertRaises(ValueError):
                        build.video_inputs(temp, temp, "linux")

    def test_video_inputs_verify_source_and_both_binary_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            temp = root / "runner"
            temp.mkdir()
            module = root / "packaging/shared/video_tools.py"
            module.parent.mkdir(parents=True)
            module.write_bytes(b"# synthetic module fixture\n")
            expected = {"ffmpeg": "a" * 64, "ffprobe": "b" * 64}
            env = {"SHADOWPLAYER_VIDEO_TOOLS": str(temp / "shadowplayer-video-tools"),
                   "SHADOWPLAYER_FFMPEG_SHA256": expected["ffmpeg"],
                   "SHADOWPLAYER_FFPROBE_SHA256": expected["ffprobe"],
                   "SHADOWPLAYER_VIDEO_SOURCE_SHA256": "c" * 64}
            with patch.dict(os.environ, env, clear=True), \
                    patch.object(build.runpy, "run_path") as load:
                api = {"SOURCE_SHA256": "c" * 64}
                api["stage_video_tools"] = unittest.mock.Mock()
                api["verify_video_tools"] = unittest.mock.Mock(return_value=expected)
                load.return_value = api
                self.assertEqual(build.video_inputs(root, temp, "linux"), expected)
                scratch = temp / "shadowplayer-video-verified"
                api["stage_video_tools"].assert_called_once_with(scratch, temp, platform="linux")
                api["verify_video_tools"].assert_called_once_with(scratch, platform="linux", expected=expected)
            with patch.dict(os.environ, env, clear=True), \
                    patch.object(build.runpy, "run_path", return_value={"SOURCE_SHA256": "d" * 64}):
                with self.assertRaises(ValueError):
                    build.video_inputs(root, temp, "linux")

    def test_video_inputs_reject_mismatched_verified_hashes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            temp = root / "runner"
            temp.mkdir()
            module = root / "packaging/shared/video_tools.py"
            module.parent.mkdir(parents=True)
            module.write_bytes(b"# synthetic module fixture\n")
            env = {"SHADOWPLAYER_VIDEO_TOOLS": str(temp / "shadowplayer-video-tools"),
                   "SHADOWPLAYER_FFMPEG_SHA256": "a" * 64,
                   "SHADOWPLAYER_FFPROBE_SHA256": "b" * 64,
                   "SHADOWPLAYER_VIDEO_SOURCE_SHA256": "c" * 64}
            api = {"SOURCE_SHA256": "c" * 64, "stage_video_tools": unittest.mock.Mock(),
                   "verify_video_tools": unittest.mock.Mock(return_value={"ffmpeg": "d" * 64})}
            with patch.dict(os.environ, env, clear=True), \
                    patch.object(build.runpy, "run_path", return_value=api):
                with self.assertRaises(ValueError):
                    build.video_inputs(root, temp, "win32")

    # OpenAI-Codex_VideoGateAD: keep mocked success markers out of hosted logs.
    def test_video_qa_checks_exit_and_fixed_final_line(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            binary = root / "example"
            binary.write_bytes(b"synthetic executable")
            cases = (
                (0, "progress\n" + build.TIMING_QA_OK + "\n" + build.CENTER_QA_OK + "\n" + build.MOTION_QA_OK + "\n" + build.VIDEO_QA_OK + "\n", "", None),
                (0, build.VIDEO_QA_OK + "\n", "", "stage=terminal, case=unknown"),
                (0, build.MOTION_QA_OK + "\n" + build.MOTION_QA_OK + "\n" + build.VIDEO_QA_OK + "\n", "", "stage=terminal, case=unknown"),
                (0, build.VIDEO_QA_OK + "\n" + build.MOTION_QA_OK + "\n", "", "stage=terminal, case=unknown"),
                (0, "VIDEO_MOTION_QA_OK private\n" + build.VIDEO_QA_OK + "\n", "", "stage=terminal, case=unknown"),
                (1, "", "VIDEO_DECODE_QA_FAILED stage=motion\n", "stage=motion, case=unknown"),
                (0, build.VIDEO_QA_OK + "\nextra\n", "", "stage=terminal, case=unknown"),
                (1, "", "VIDEO_DECODE_QA_FAILED stage=mask\n", "stage=mask, case=unknown"),
                (1, "VIDEO_DECODE_QA_CASE_BEGIN case=1\nVIDEO_DECODE_QA_CASE_BEGIN case=2\n",
                 "VIDEO_DECODE_QA_FAILED stage=seek_feature\n", "stage=seek_feature, case=2"),
                (1, "VIDEO_DECODE_QA_CASE_BEGIN case=1\n",
                 "VIDEO_DECODE_QA_FAILED stage=probe_dimensions\n", "stage=probe_dimensions, case=1"),
                (1, "VIDEO_DECODE_QA_CASE_BEGIN case=6\n",
                 "VIDEO_DECODE_QA_FAILED stage=seek_scope\n", "stage=seek_scope, case=unknown"),
                (1, "VIDEO_DECODE_QA_CASE_BEGIN case=2\n",
                 "VIDEO_DECODE_QA_FAILED stage=probe_lifetime\n", "stage=probe_lifetime, case=unknown"),
                (1, "VIDEO_DECODE_QA_CASE_BEGIN case=1 private\n",
                 "VIDEO_DECODE_QA_FAILED stage=private_secret\n", "stage=terminal, case=unknown"),
                (1, build.VIDEO_QA_OK + "\n", "untrusted diagnostic\n", "stage=terminal, case=unknown"),
                (1, "", "VIDEO_DECODE_QA_FAILED stage=mask private\n", "stage=terminal, case=unknown"),
            )
            for code, stdout, stderr, failure in cases:
                result = SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr)
                captured = StringIO()
                with self.subTest(code=code, failure=failure), redirect_stdout(captured), \
                        patch.object(build.subprocess, "run", return_value=result) as run:
                    if failure:
                        with self.assertRaises(ValueError) as error:
                            build.run_video_qa(binary, root, {})
                        self.assertEqual(str(error.exception), f"Video decode QA failed ({failure})")
                        self.assertEqual(captured.getvalue(), "")
                    else:
                        build.run_video_qa(binary, root, {})
                        self.assertEqual(captured.getvalue(), "\n".join((build.TIMING_QA_OK, build.CENTER_QA_OK, build.MOTION_QA_OK, build.VIDEO_QA_OK)) + "\n")
                    self.assertEqual(run.call_args.kwargs["timeout"], 480)

    # OpenAI-Codex_TimingHostAP: Test the fixed decoded timeline and reject altered reports.
    def test_timing_probe_requires_exact_stream_and_pts(self):
        import json
        report = {"streams": [{"codec_name": "ffv1", "width": 160, "height": 160, "time_base": "1/1000"}],
                  "frames": [{"pts": n} for n in (2000, 2100, 2300, 2400)]}
        self.assertIsNone(build.timing_probe_issue(json.dumps(report)))
        for values in ((0, 100, 300, 400), (2000, 2100, 2200, 2300),
                       (2000, 2100, 2400, 2300), (2000, 2100, 2100, 2400)):
            report["frames"] = [{"pts": n} for n in values]
            self.assertEqual(build.timing_probe_issue(json.dumps(report)), "timing")
        report["frames"] = [{"pts": n} for n in (2000, 2100, 2300, 2400)]
        for clock in ("0/1000", "1/0", "1/1000 extra", None):
            report["streams"][0]["time_base"] = clock
            self.assertEqual(build.timing_probe_issue(json.dumps(report)), "clock")
        report["streams"][0]["time_base"] = "1/1000"
        for frame in ({"pts": True}, {"pts": "2400"}, {"pts": 2400, "extra": 1}, {}):
            report["frames"][-1] = frame
            self.assertEqual(build.timing_probe_issue(json.dumps(report)), "fields")
        self.assertEqual(build.timing_probe_issue('{"frames":[],"frames":[]}'), "fields")

    def test_timing_receipt_requires_one_exact_ordered_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            binary = root / "example"
            binary.write_bytes(b"synthetic executable")
            t, c, m, v = build.TIMING_QA_OK, build.CENTER_QA_OK, build.MOTION_QA_OK, build.VIDEO_QA_OK
            for lines, valid in (((t, c, m, v), True), ((c, m, v), False), ((t, t, c, m, v), False),
                                 ((c, t, m, v), False), ((t + " private", c, m, v), False),
                                 ((t, c, m, v, "extra"), False)):
                result = SimpleNamespace(returncode=0, stdout="\n".join(lines) + "\n", stderr="")
                with self.subTest(lines=lines), redirect_stdout(StringIO()), \
                        patch.object(build.subprocess, "run", return_value=result):
                    if valid:
                        build.run_video_qa(binary, root, {})
                    else:
                        with self.assertRaises(ValueError):
                            build.run_video_qa(binary, root, {})
            result = SimpleNamespace(returncode=1, stdout="", stderr="VIDEO_DECODE_QA_FAILED stage=timing\n")
            with patch.object(build.subprocess, "run", return_value=result), self.assertRaises(ValueError) as failure:
                build.run_video_qa(binary, root, {})
            self.assertEqual(str(failure.exception), "Video decode QA failed (stage=timing, case=unknown)")

    def test_timing_fixture_requires_both_verified_tools_and_new_path(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            build_dir = temp / "shadowplayer-video-build"
            build_dir.mkdir()
            tools = temp / "shadowplayer-video-verified/VideoTools"
            tools.mkdir(parents=True)
            for name in ("ffmpeg", "ffprobe"):
                (tools / name).write_bytes(b"synthetic tool")
            digest = hashlib.sha256(b"synthetic tool").hexdigest()
            hashes = {"ffmpeg": digest, "ffprobe": digest}
            target = build_dir / "synthetic-timing.mkv"
            target.write_bytes(b"occupied")
            with patch.object(build.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    build.make_timing_fixture(temp, "linux", hashes, {})
                run.assert_not_called()
                self.assertEqual(target.read_bytes(), b"occupied")
            # The occupied file is deliberately preserved; use a separate fresh directory below.
            with tempfile.TemporaryDirectory() as fresh:
                fresh = Path(fresh).resolve()
                (fresh / "shadowplayer-video-build").mkdir()
                fresh_tools = fresh / "shadowplayer-video-verified/VideoTools"
                fresh_tools.mkdir(parents=True)
                (fresh_tools / "ffmpeg").write_bytes(b"synthetic tool")
                (fresh_tools / "ffprobe").write_bytes(b"changed")
                encoded = b"\x1a\x45\xdf\xa3synthetic"
                with patch.object(build.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=encoded)):
                    with self.assertRaises(ValueError):
                        build.make_timing_fixture(fresh, "linux", hashes, {})
                self.assertFalse((fresh / "shadowplayer-video-build/synthetic-timing.mkv").exists())

    # OpenAI-Codex_TimingHostAP: Exercise the command contract with synthetic tool results.
    def test_timing_fixture_uses_verified_tools_and_exact_output(self):
        import json
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            (temp / "shadowplayer-video-build").mkdir()
            tools = temp / "shadowplayer-video-verified/VideoTools"
            tools.mkdir(parents=True)
            for name in ("ffmpeg", "ffprobe"):
                (tools / name).write_bytes(b"synthetic tool")
            digest = hashlib.sha256(b"synthetic tool").hexdigest()
            hashes = {"ffmpeg": digest, "ffprobe": digest}
            encoded = b"\x1a\x45\xdf\xa3synthetic"
            report = {"streams": [{"codec_name": "ffv1", "width": 160, "height": 160, "time_base": "1/1000"}],
                      "frames": [{"pts": n} for n in (2000, 2100, 2300, 2400)]}
            results = [SimpleNamespace(returncode=0, stdout=encoded),
                       SimpleNamespace(returncode=0, stdout=json.dumps(report).encode("utf-8"))]
            with patch.object(build.subprocess, "run", side_effect=results) as run:
                target = build.make_timing_fixture(temp, "linux", hashes, {"GITHUB_TOKEN": "private"})
            self.assertEqual(target.read_bytes(), encoded)
            encode, probe = run.call_args_list
            args = encode.args[0]
            self.assertEqual(args[0], str(tools / "ffmpeg"))
            self.assertEqual(args[args.index("-threads") + 1], "1")
            self.assertEqual(args[args.index("-vf") + 1], "setpts='PTS+if(gte(N,2),1,0)'")
            self.assertEqual(args[args.index("-fps_mode") + 1], "passthrough")
            self.assertEqual(args[args.index("-output_ts_offset") + 1], "2.0")
            self.assertEqual(probe.args[0][0], str(tools / "ffprobe"))
            self.assertEqual(probe.kwargs["input"], encoded)
            self.assertNotIn("GITHUB_TOKEN", encode.kwargs["env"])
            self.assertNotIn("GITHUB_TOKEN", probe.kwargs["env"])

    # OpenAI-Codex_CenterBuildAN: Check fixed synthetic frames without invoking FFmpeg.
    def test_center_frames_match_continuous_scene(self):
        data = build.center_frames()
        size = 160 * 160 * 4
        self.assertEqual(len(data), size * 4)
        frames = [data[i * size:(i + 1) * size] for i in range(4)]

        def pixel(frame, x, y):
            offset = ((y * 10) * 160 + x * 10) * 4
            return frame[offset:offset + 4]

        self.assertEqual(frames[2], frames[3])
        self.assertNotEqual(frames[0], frames[1])
        self.assertNotEqual(frames[1], frames[2])
        self.assertEqual(pixel(frames[0], 6, 6), pixel(frames[1], 7, 6))
        self.assertEqual(pixel(frames[0], 6, 6), pixel(frames[2], 8, 6))
        self.assertEqual(pixel(frames[0], 0, 0), bytes((145, 145, 145, 0)))
        self.assertEqual(pixel(frames[0], 6, 6), bytes((88, 88, 88, 0)))
        self.assertEqual(pixel(frames[1], 6, 6), bytes((115, 115, 115, 0)))

    def test_center_fixture_requires_verified_tool_and_fresh_output(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            build_dir = temp / "shadowplayer-video-build"
            build_dir.mkdir()
            tools = temp / "shadowplayer-video-verified/VideoTools"
            tools.mkdir(parents=True)
            tool = tools / "ffmpeg"
            hashes = {"ffmpeg": hashlib.sha256(b"synthetic tool").hexdigest(), "ffprobe": "b" * 64}
            with patch.object(build.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    build.make_center_fixture(temp, "linux", hashes, {})
                tool.write_bytes(b"changed tool")
                with self.assertRaises(ValueError):
                    build.make_center_fixture(temp, "linux", hashes, {})
                tool.write_bytes(b"synthetic tool")
                target = build_dir / "synthetic-center.mkv"
                target.write_bytes(b"occupied")
                with self.assertRaises(ValueError):
                    build.make_center_fixture(temp, "linux", hashes, {})
                run.assert_not_called()
                self.assertEqual(target.read_bytes(), b"occupied")

    def test_center_marker_requires_exact_unique_terminal_order(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            binary = root / "example"
            binary.write_bytes(b"synthetic executable")
            c, m, v = build.CENTER_QA_OK, build.MOTION_QA_OK, build.VIDEO_QA_OK
            for lines, valid in (((c, m, v), True), ((m, v), False), ((c, c, m, v), False),
                                 ((m, c, v), False), ((c + " private", m, v), False),
                                 ((c, m, v, "extra"), False)):
                result = SimpleNamespace(returncode=0, stdout="\n".join((build.TIMING_QA_OK, *lines)) + "\n", stderr="")
                captured = StringIO()
                with self.subTest(valid=valid, lines=lines), redirect_stdout(captured), \
                        patch.object(build.subprocess, "run", return_value=result):
                    if valid:
                        build.run_video_qa(binary, root, {})
                        self.assertEqual(captured.getvalue(), "\n".join((build.TIMING_QA_OK, c, m, v)) + "\n")
                    else:
                        with self.assertRaises(ValueError):
                            build.run_video_qa(binary, root, {})
                        self.assertEqual(captured.getvalue(), "")

    def test_motion_frames_match_patch_scene(self):
        data = build.motion_frames()
        size = 160 * 160 * 4
        self.assertEqual(len(data), size * 4)
        frames = [data[i * size:(i + 1) * size] for i in range(4)]

        def pixel(frame, grid_x, grid_y):
            offset = ((grid_y * 10) * 160 + grid_x * 10) * 4
            return frame[offset:offset + 4]

        self.assertEqual(frames[0], frames[3])
        self.assertEqual(frames[1], frames[2])
        self.assertNotEqual(frames[0], frames[1])
        self.assertEqual(pixel(frames[0], 0, 0), bytes((145, 145, 145, 0)))
        self.assertEqual(pixel(frames[0], 2, 2), bytes((73, 73, 73, 0)))
        self.assertEqual(pixel(frames[1], 3, 2), bytes((73, 73, 73, 0)))
        self.assertEqual(pixel(frames[0], 10, 8), bytes((56, 56, 56, 0)))
        self.assertEqual(pixel(frames[1], 9, 8), bytes((56, 56, 56, 0)))

    def test_motion_fixture_requires_verified_tool_and_fresh_output(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            build_dir = temp / "shadowplayer-video-build"
            build_dir.mkdir()
            tools = temp / "shadowplayer-video-verified/VideoTools"
            tools.mkdir(parents=True)
            tool = tools / "ffmpeg"
            hashes = {"ffmpeg": hashlib.sha256(b"synthetic tool").hexdigest(), "ffprobe": "b" * 64}
            env = {"PATH": "hosted", "GITHUB_TOKEN": "private"}
            with patch.object(build.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    build.make_motion_fixture(temp, "linux", hashes, env)
                tool.write_bytes(b"changed tool")
                with self.assertRaises(ValueError):
                    build.make_motion_fixture(temp, "linux", hashes, env)
                run.assert_not_called()
            tool.write_bytes(b"synthetic tool")
            target = build_dir / "synthetic-motion.mkv"
            target.write_bytes(b"occupied")
            with patch.object(build.subprocess, "run") as run:
                with self.assertRaises(ValueError):
                    build.make_motion_fixture(temp, "linux", hashes, env)
                run.assert_not_called()
            self.assertEqual(target.read_bytes(), b"occupied")

    def test_motion_fixture_accepts_only_bounded_success(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            build_dir = temp / "shadowplayer-video-build"
            build_dir.mkdir()
            tools = temp / "shadowplayer-video-verified/VideoTools"
            tools.mkdir(parents=True)
            (tools / "ffmpeg").write_bytes(b"synthetic tool")
            hashes = {"ffmpeg": hashlib.sha256(b"synthetic tool").hexdigest(), "ffprobe": "b" * 64}
            env = {"PATH": "hosted", "GITHUB_TOKEN": "private"}
            for result in (SimpleNamespace(returncode=1, stdout=b"private"),
                           SimpleNamespace(returncode=0, stdout=b"invalid"),
                           SimpleNamespace(returncode=0, stdout=b"\x1aE\xdf\xa3" + b"x" * build.MOTION_MAX_BYTES)):
                with self.subTest(result=result.returncode), patch.object(build.subprocess, "run", return_value=result):
                    with self.assertRaises(ValueError) as failure:
                        build.make_motion_fixture(temp, "linux", hashes, env)
                    self.assertNotIn("private", str(failure.exception))
                    self.assertFalse((build_dir / "synthetic-motion.mkv").exists())
            result = SimpleNamespace(returncode=0, stdout=b"\x1aE\xdf\xa3synthetic")
            with patch.object(build.subprocess, "run", return_value=result) as run:
                target = build.make_motion_fixture(temp, "linux", hashes, env)
            self.assertEqual(target, build_dir / "synthetic-motion.mkv")
            self.assertEqual(target.read_bytes(), result.stdout)
            call = run.call_args
            self.assertEqual(call.args[0][0], str(tools / "ffmpeg"))
            self.assertEqual(call.args[0][-1], "pipe:1")
            self.assertIn("pipe:0", call.args[0])
            self.assertEqual(len(call.kwargs["input"]), 160 * 160 * 4 * 4)
            self.assertEqual(call.kwargs["timeout"], 60)
            self.assertNotIn("GITHUB_TOKEN", call.kwargs["env"])

    def test_video_qa_start_and_timeout_do_not_disclose_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            binary = root / "example"
            binary.write_bytes(b"synthetic executable")
            for error, stage in ((OSError("private"), "start"),
                                 (build.subprocess.TimeoutExpired("private", 480), "lifetime")):
                captured = StringIO()
                with self.subTest(stage=stage), redirect_stdout(captured), \
                        patch.object(build.subprocess, "run", side_effect=error):
                    with self.assertRaises(ValueError) as failure:
                        build.run_video_qa(binary, root, {})
                    self.assertEqual(str(failure.exception),
                                     f"Video decode QA failed (stage={stage}, case=unknown)")
                    self.assertEqual(captured.getvalue(), "")



# OpenAI-Codex_BuildStageW: keep subprocess diagnostics bounded and path-free.
class BuildStageTests(unittest.TestCase):
    def test_exact_build_failures_report_only_fixed_stages(self):
        cases = (
            (["cargo", "build", "--release", "--locked", "--offline"], "cargo-build-desktop"),
            (["cargo", "build", "--offline", "--release", "--locked", "--example", "first_journey"],
             "cargo-build-first-journey"),
            (["cargo", "build", "--release", "--locked", "--offline", "--example", "video_decode_qa"],
             "cargo-build-video-decode-qa"),
        )
        result = SimpleNamespace(returncode=17, stdout="private-output", stderr="private-error")
        for args, stage in cases:
            with self.subTest(stage=stage), patch.object(build.subprocess, "run", return_value=result):
                with self.assertRaises(ValueError) as caught:
                    build.run(args, Path("private-directory"), {"PRIVATE": "private-value"})
                self.assertEqual(str(caught.exception), stage + " failed")

    def test_unknown_and_forged_commands_use_safe_fallback(self):
        cases = (
            [], ["private-command", "private-argument"],
            ["cargo", "build", "--release", "--locked", "--offline", "private-argument"],
            ["cargo", "build", "--release", "--locked", "--offline", "--example", "private-argument"],
            ["cargo", "build", "--offline", "--release", "--locked", "--example", "video_decode_qa"],
        )
        result = SimpleNamespace(returncode=1, stdout="private-output", stderr="private-error")
        for args in cases:
            with self.subTest(args=args), patch.object(build.subprocess, "run", return_value=result):
                with self.assertRaises(ValueError) as caught:
                    build.run(args, Path("private-directory"), {"PRIVATE": "private-value"})
                self.assertEqual(str(caught.exception), "subprocess failed")

    def test_success_preserves_captured_stdout_contract(self):
        args = ["cargo", "build", "--release", "--locked", "--offline"]
        cwd = Path("synthetic-directory")
        env = {"SYNTHETIC": "value"}
        result = SimpleNamespace(returncode=0, stdout="  result\n", stderr="private-error")
        with patch.object(build.subprocess, "run", return_value=result) as run:
            self.assertEqual(build.run(args, cwd, env), "result")
        run.assert_called_once_with(args, cwd=cwd, env=env, capture_output=True, text=True,
                                    encoding="utf-8", errors="strict", check=False)

if __name__ == "__main__":
    unittest.main()
