"""Offline checks for the hosted Linux CPython license notice."""

from __future__ import annotations

from contextlib import redirect_stderr
import hashlib
import io
import importlib.util
import os
from pathlib import Path, PurePosixPath
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


LINUX_PACKAGING = Path(__file__).resolve().parents[3] / "packaging" / "linux"


def _load_packaging_module(name, filename):
    spec = importlib.util.spec_from_file_location(name, LINUX_PACKAGING / filename)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load the Linux packaging module {name}.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dependencies = _load_packaging_module("shadowplayer_linux_test_dependencies", "dependencies.py")
with patch.dict(sys.modules, {"dependencies": dependencies}):
    linux_build = _load_packaging_module("shadowplayer_linux_test_build", "build.py")


linux_inventory = _load_packaging_module("shadowplayer_linux_test_inventory", "inventory.py")


class LinuxSnapshotIdentityTests(unittest.TestCase):
    def test_candidate_identity_agrees_between_build_and_inventory(self):
        names = {
            "deb": "ShadowPlayer_1.1.1_amd64.deb",
            "tar": "ShadowPlayer_1.1.1_linux-x86_64.tar.gz",
        }
        self.assertEqual(linux_build.VERSION, "1.1.1")
        self.assertEqual(linux_inventory.VERSION, linux_build.VERSION)
        self.assertEqual({"deb": linux_build.DEB_FILENAME, "tar": linux_build.TAR_FILENAME}, names)
        self.assertEqual(linux_inventory.ARTIFACTS, names)
        self.assertEqual(linux_build.CHECKSUM_FILENAME, "SHA256SUMS-linux-x86_64.txt")
        self.assertEqual(linux_inventory.SUMS, linux_build.CHECKSUM_FILENAME)
        self.assertEqual(dependencies.USER_AGENT, "ShadowPlayer-Linux-Packaging/1.1.1")
        self.assertIn(b"Name=ShadowPlayer\n", linux_build._desktop_entry())
        self.assertIn(b"Comment=ShadowPlayer Snapshot v1.1.1\n", linux_build._desktop_entry())
        self.assertIn(b"Exec=/usr/bin/shadowplayer\n", linux_build._desktop_entry())

    def test_inventory_rejects_previous_snapshot_even_with_matching_hashes(self):
        for version in ("1.1.1", "1.1.0", "1.0.2", "1.0.1"):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                files = {
                    f"ShadowPlayer_{version}_amd64.deb": b"synthetic Debian package",
                    f"ShadowPlayer_{version}_linux-x86_64.tar.gz": b"synthetic portable archive",
                }
                hashes = {}
                for name, payload in files.items():
                    (root / name).write_bytes(payload)
                    hashes[name] = hashlib.sha256(payload).hexdigest()
                (root / linux_inventory.SUMS).write_bytes(
                    "".join(f"{digest}  {name}\n" for name, digest in hashes.items()).encode("ascii")
                )
                if version == "1.1.1":
                    self.assertEqual(linux_inventory.artifact_hashes(root), hashes)
                else:
                    with self.assertRaisesRegex(linux_inventory.InventoryError, "^artifact_names$"):
                        linux_inventory.artifact_hashes(root)

    def test_inventory_regular_rejects_missing_and_unsafe_paths(self):
        # OpenAI-Codex_SourceCode05
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(strict=True)
            file_name = linux_inventory.SUMS
            with self.assertRaisesRegex(linux_inventory.InventoryError, "^missing_path$"):
                linux_inventory.regular(root / file_name, 1024)

            for form, path in (
                ("relative", Path(file_name)),
                ("parent traversal", root / ".." / root.name / file_name),
            ):
                with self.subTest(form=form), self.assertRaisesRegex(
                    linux_inventory.InventoryError, "^unsafe_path$",
                ):
                    linux_inventory.regular(path, 1024)


class PythonNoticeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.prefix = self.root / "setup-python"
        self.stdlib = self.prefix / "lib" / "python3.14"
        self.stdlib.mkdir(parents=True)
        self.notices = self.root / "notices"
        self.notices.mkdir()

    def copy(self, *, prefix=None, reported_stdlib=None, version=(3, 14, 11),
             platlibdir="lib", abiflags="", runtime_prefix=None):
        prefix = self.prefix if prefix is None else prefix
        runtime_prefix = prefix if runtime_prefix is None else runtime_prefix
        reported_stdlib = self.stdlib if reported_stdlib is None else reported_stdlib
        runtime = SimpleNamespace(
            implementation=SimpleNamespace(name="cpython"),
            version_info=version, base_prefix=str(runtime_prefix),
            platlibdir=platlibdir, abiflags=abiflags,
        )
        with patch.object(linux_build, "sys", runtime), \
             patch.object(linux_build.sysconfig, "get_path", return_value=str(reported_stdlib)) as path:
            result = linux_build._python_notice(prefix, self.notices)
            path.assert_called_once_with("stdlib")
            return result

    def test_rejects_wrong_patch_prefix_or_stdlib_before_opening_files(self):
        wrong_version = self.prefix / "lib" / "python3.13"
        outside = self.root / "other" / "lib" / "python3.14"
        for path in (wrong_version, outside):
            path.mkdir(parents=True)
            (path / "LICENSE.txt").write_bytes(b"wrong runtime")
        for context in (
            {"version": (3, 14, 10)},
            {"reported_stdlib": wrong_version},
            {"reported_stdlib": outside},
            {"runtime_prefix": self.root / "other"},
            {"platlibdir": ".."},
        ):
            with self.subTest(context=context), patch.object(linux_build.os, "open") as open_file:
                with self.assertRaises(linux_build.LinuxBuildError):
                    self.copy(**context)
                open_file.assert_not_called()
        self.assertEqual(tuple(self.notices.iterdir()), ())

    @unittest.skipUnless(sys.platform == "linux", "Linux directory-descriptor notice handling")
    def test_copies_cpython_stdlib_license_exactly_and_preserves_original(self):
        source = self.stdlib / "LICENSE.txt"
        original = b"Complete CPython notice fixture\r\nSecond line.\n"
        source.write_bytes(original)
        prefix_notice = self.prefix / "LICENSE.txt"
        prefix_notice.write_bytes(b"Legacy prefix fixture")
        name, size = self.copy()
        target = self.notices / name
        self.assertEqual((name, size), ("Python-LICENSE.txt", len(original)))
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(prefix_notice.read_bytes(), b"Legacy prefix fixture")
        target.write_bytes(b"Existing output")
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "already exists"):
            self.copy()
        self.assertEqual(target.read_bytes(), b"Existing output")
        self.assertEqual(source.read_bytes(), original)

    @unittest.skipUnless(sys.platform == "linux", "Linux directory-descriptor notice handling")
    def test_matches_platlibdir_and_threaded_abi(self):
        stdlib = self.prefix / "lib64" / "python3.14t"
        stdlib.mkdir(parents=True)
        (stdlib / "LICENSE.txt").write_bytes(b"Threaded CPython")
        name, size = self.copy(reported_stdlib=stdlib, platlibdir="lib64", abiflags="t")
        self.assertEqual(size, len(b"Threaded CPython"))
        self.assertEqual((self.notices / name).read_bytes(), b"Threaded CPython")

    @unittest.skipUnless(sys.platform == "linux", "Linux directory-descriptor notice handling")
    def test_retains_prefix_fallback_and_rejects_missing_notice(self):
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "license notice is unavailable"):
            self.copy()
        source = self.prefix / "LICENSE.md"
        source.write_bytes(b"Legacy complete notice")
        name, size = self.copy()
        self.assertEqual((name, size), ("Python-LICENSE.md", len(b"Legacy complete notice")))
        self.assertEqual((self.notices / name).read_bytes(), source.read_bytes())

    @unittest.skipUnless(sys.platform == "linux", "Linux directory-descriptor notice handling")
    def test_rejects_intermediate_directory_links(self):
        link = self.root / "other-prefix"
        link.mkdir()
        (link / "lib").symlink_to(self.stdlib.parent, target_is_directory=True)
        (self.stdlib / "LICENSE.txt").write_bytes(b"Outside selected prefix")
        (link / "LICENSE").write_bytes(b"Fallback must not hide a linked standard library")
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "could not be read safely"):
            self.copy(prefix=link, reported_stdlib=link / "lib" / "python3.14")
        self.assertEqual(tuple(self.notices.iterdir()), ())

    @unittest.skipUnless(sys.platform == "linux", "Linux directory-descriptor notice handling")
    def test_rejects_linked_notices_even_with_a_legacy_fallback(self):
        outside = self.root / "outside.txt"
        outside.write_bytes(b"Outside notice")
        canonical = self.stdlib / "LICENSE.txt"
        canonical.symlink_to(outside)
        (self.prefix / "LICENSE").write_bytes(b"Fallback must not hide a linked notice")
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "bounded regular file"):
            self.copy()
        canonical.unlink()
        os.link(outside, canonical)
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "bounded regular file"):
            self.copy()
        self.assertEqual(outside.read_bytes(), b"Outside notice")
        self.assertEqual(tuple(self.notices.iterdir()), ())

    @unittest.skipUnless(sys.platform == "linux", "Linux directory-descriptor notice handling")
    def test_rejects_empty_or_oversized_notice(self):
        source = self.stdlib / "LICENSE.txt"
        for data in (b"", b"x" * (linux_build.MAX_NOTICE_FILE_BYTES + 1)):
            source.write_bytes(data)
            with self.assertRaisesRegex(linux_build.LinuxBuildError, "bounded regular file"):
                self.copy()
            self.assertEqual(source.stat().st_size, len(data))
            self.assertEqual(tuple(self.notices.iterdir()), ())


class DistributionNoticeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def create_notices(self, names):
        for index, name in enumerate(names):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"Complete fixture notice {index}\n".encode("ascii"))

    def lookup(self, name, version, items):
        distribution = SimpleNamespace(
            version=version, files=items, locate_file=lambda item: self.root / item,
        )
        with patch.object(linux_build.importlib.metadata, "distribution", return_value=distribution):
            return linux_build._distribution_license_files(name)[1]

    def test_setup_tools_keeps_vendored_notices_within_the_fixed_limit(self):
        paths = ["setuptools-82.0.1.dist-info/licenses/LICENSE"] + [
            f"setuptools/_vendor/example{index}.dist-info/licenses/LICENSE"
            for index in range(29)
        ] + [
            "setuptools/_vendor/packaging.dist-info/licenses/LICENSE.APACHE",
            "setuptools/_vendor/packaging.dist-info/licenses/LICENSE.BSD",
        ]
        self.create_notices(paths)
        returned = self.lookup("setuptools", "82.0.1", paths)
        self.assertEqual({file.relative_to(self.root).as_posix() for _, _, file in returned},
                         set(paths))
        self.assertEqual(len(returned), 32)
        extra = "setuptools/_vendor/extra.dist-info/licenses/LICENSE"
        self.create_notices([extra])
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "too many notice files"):
            self.lookup("setuptools", "82.0.1", paths + [extra])
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "fixed pin"):
            self.lookup("setuptools", "82.0.0", paths)

    def test_packaging_requires_its_three_original_license_files(self):
        license_root = "packaging-26.0.dist-info/licenses/"
        names = ("LICENSE", "LICENSE.APACHE", "LICENSE.BSD")
        required = [license_root + name for name in names]
        unrelated = license_root + "LICENSE.UNKNOWN"
        self.create_notices([*required, unrelated])
        found = self.lookup("packaging", "26.0", [*required, unrelated])
        self.assertEqual({name for _, name, _ in found}, set(names))
        staged = self.root / "staged"
        staged.mkdir()
        for _key, name, source in found:
            linux_build._copy_notice(source, staged, name)
            self.assertEqual((staged / name).read_bytes(), source.read_bytes())
        for omitted in required:
            with self.subTest(omitted=omitted):
                with self.assertRaisesRegex(linux_build.LinuxBuildError, "required license component"):
                    self.lookup("packaging", "26.0", [p for p in required if p != omitted])
        wrong_directory = "other.dist-info/licenses/LICENSE.BSD"
        self.create_notices([wrong_directory])
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "required license component"):
            self.lookup("packaging", "26.0", [*required[:2], wrong_directory])

    def test_other_pins_keep_the_original_limit_and_reject_unsafe_input(self):
        paths = [f"altgraph-0.17.5.dist-info/licenses/src{index}/LICENSE" for index in range(9)]
        self.create_notices(paths)
        self.assertEqual(len(self.lookup("altgraph", "0.17.5", paths[:8])), 8)
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "too many notice files"):
            self.lookup("altgraph", "0.17.5", paths)
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "notice path is invalid"):
            self.lookup("altgraph", "0.17.5", ["../LICENSE"])
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "notice path is duplicated"):
            self.lookup("altgraph", "0.17.5", [paths[0], paths[0]])
        (self.root / paths[0]).write_bytes(b"")
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "bounded ordinary file"):
            self.lookup("altgraph", "0.17.5", paths[:1])


class DebianSonameAdvisoryTests(unittest.TestCase):
    def resolve(self, stderr, *, inventory, stdout="shlibs:Depends=libc6 (>= 2.34)\n",
                returncode=0):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            library = root / "synthetic.so"
            library.write_bytes(b"ELF inventory fixture")
            process = SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)
            with (patch.object(linux_build, "_elf_inventory", return_value=((library,), inventory)),
                  patch.object(linux_build.shutil, "which", return_value="readelf"),
                  patch.object(linux_build.subprocess, "run", return_value=process),
                  patch.object(linux_build, "_bundled_python_api_exports", return_value=frozenset()),
                  redirect_stderr(io.StringIO()) as diagnostic):
                dependencies = linux_build._debian_dependencies(root, root)
            return dependencies, diagnostic.getvalue()

    @staticmethod
    def warning(soname):
        return f"dpkg-shlibdeps: warning: can't extract name and version from library name '{soname}'\n"

    def test_accepts_and_counts_only_verified_unversioned_sonames(self):
        tcl, tk = "libtcl8.6.so", "libtk8.6.so"
        fields, diagnostic = self.resolve(self.warning(tcl) + self.warning(tk), inventory=(tcl, tk))
        self.assertEqual(fields, "libc6 (>= 2.34), libxi6")
        self.assertEqual(diagnostic, "dpkg-shlibdeps verified unversioned bundled SONAME advisories: 2.\n")

    def test_rejects_nonbundled_versioned_and_unproven_diagnostics(self):
        tcl = "libtcl8.6.so"
        cases = (
            (self.warning(tcl), (), "unverified SONAME advisory"),
            (self.warning("libsample-2.so"), ("libsample-2.so",), "unverified SONAME advisory"),
            (self.warning("libsample.so.2"), ("libsample.so.2",), "unclassified warning"),
            (self.warning(tcl) + "dpkg-shlibdeps: warning: unsupported advisory\n",
             (tcl,), "unclassified warning"),
            (self.warning(tcl) + "dpkg-shlibdeps: warning: symbol unresolved_api used by "
             "private-fixture found in none of the libraries\n", (tcl,), "clean result"),
            (self.warning(tcl) + "dpkg-shlibdeps: warning: symbol library_api used by "
             "private-fixture found in none of the libraries\n", (tcl,), "unproven missing symbol"),
        )
        for message, inventory, failure in cases:
            with self.subTest(failure=failure), self.assertRaisesRegex(linux_build.LinuxBuildError, failure):
                self.resolve(message, inventory=inventory)

    # OpenAI-Codex_SourceCode05
    def test_hyphenated_version_uses_the_dpkg_key_without_weakening_other_checks(self):
        self.assertEqual(linux_build._shlibs_local_key("libfoo-4abc.so"), ("libfoo", "4abc"))
        self.assertEqual(linux_build._shlibs_local_key("lib-4.so"), ("lib", "4"))
        self.assertEqual(linux_build._shlibs_local_key("libfoo-4abc-5rc.so"), ("libfoo-4abc", "5rc"))
        self.assertEqual(linux_build._shlibs_local_key("libfoo.so.4.1"), ("libfoo", "4.1"))
        self.assertEqual(linux_build._shlibs_local_key("libfoo-alpha.so"), ("libfoo-alpha", "0"))
        with self.assertRaises(linux_build.LinuxBuildError):
            linux_build._shlibs_local_key("libfoo-4/colon.so")
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "unverified SONAME advisory"):
            self.resolve(self.warning("libfoo-4abc.so"), inventory=("libfoo-4abc.so",))

    def test_only_public_sonames_also_verified_in_the_bundle_are_disclosed(self):
        names = ("libtk8.6.so", "libunknown-SECRET.so")
        lines = (
            "dpkg-shlibdeps: warning: /private/a has an unexpected SONAME (libtk8.6.so)\n"
            "dpkg-shlibdeps: warning: /private/b has an unexpected SONAME (libunknown-SECRET.so)\n"
            "dpkg-shlibdeps: warning: /private/c has an unexpected SONAME (libtcl8.6.so)\n"
        )
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "unknown-format") as failure:
            self.resolve(lines, inventory=names)
        message = str(failure.exception)
        self.assertIn("unexpected SONAME (libtk8.6.so)", message)
        self.assertIn("unexpected SONAME (<soname>)", message)
        for raw in ("/private", "libunknown-SECRET.so", "libtcl8.6.so"):
            self.assertNotIn(raw, message)

    def test_verified_advisory_does_not_allow_missing_dependencies_or_failure(self):
        soname = "libtk8.6.so"
        for context in ({"stdout": ""}, {"stdout": "shlibs:Depends=\n"}, {"returncode": 2}):
            with self.subTest(context=context), self.assertRaises(linux_build.LinuxBuildError):
                self.resolve(self.warning(soname), inventory=(soname,), **context)


class DebianPythonSymbolWarningTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.workspace = Path(scratch.name).resolve()
        self.app_root = self.workspace / "bundle"
        self.app_root.mkdir()
        self.runtime = self.app_root / "libpython3.14.so.1.0"
        self.extension = self.app_root / "fixture.cpython-314-x86_64-linux-gnu.so"
        self.unknown = self.app_root / "unscanned-fixture.so"
        for path in (self.runtime, self.extension, self.unknown):
            path.write_bytes(b"ELF inventory fixture")
        self.tables = {
            self.runtime: (frozenset(("PyLong_FromLong", "_Py_Dealloc")), frozenset()),
            self.extension: (
                frozenset(("PyInit_fixture",)), frozenset(("PyLong_FromLong", "_Py_Dealloc")),
            ),
        }

    @staticmethod
    def public_warning(path, symbol):
        return f"dpkg-shlibdeps: warning: symbol {symbol} used by {path} found in none of the libraries"

    @staticmethod
    def plugin_warning(path, symbol):
        return (
            f"dpkg-shlibdeps: warning: {path} contains an unresolvable reference to "
            f"symbol {symbol}: it's probably a plugin"
        )

    def resolve(self, lines, *, stdout="shlibs:Depends=libc6 (>= 2.34)\n", returncode=0, inventory=None):
        result = SimpleNamespace(returncode=returncode, stdout=stdout, stderr="\n".join(lines))
        if inventory is None:
            inventory = ((self.runtime, self.extension), ("libpython3.14.so.1.0",))
        scan_dir = Path(tempfile.mkdtemp(dir=self.workspace))
        with (patch.object(linux_build, "_elf_inventory", return_value=inventory),
              patch.object(linux_build.shutil, "which", return_value="readelf"),
              patch.object(linux_build.subprocess, "run", return_value=result) as process,
              patch.object(linux_build, "_readelf_dynamic_symbols",
                           side_effect=lambda path, _readelf: self.tables[path]) as readelf,
              redirect_stderr(io.StringIO()) as diagnostic):
            fields = linux_build._debian_dependencies(self.app_root, scan_dir)
        return fields, diagnostic.getvalue(), process, readelf

    # OpenAI-Codex_SourceCode05
    @staticmethod
    def diversion_lines(package, original, archive):
        warning = "dpkg-shlibdeps: warning: diversions involved - output may be incorrect"
        return [warning, f" diversion by {package} from: {original}",
                warning, f" diversion by {package} to: {archive}"]

    def verify_diversion_fixture(self, *, merged=True, missing_archive=False, mismatch=False,
                                 installed=True, official=True, field=True, ambiguous=False):
        original = ("/lib/x86_64-linux-gnu/libc.so.6" if merged
                    else "/usr/lib/x86_64-linux-gnu/libc.so.6")
        canonical = "/usr/lib/x86_64-linux-gnu/libc.so.6"
        archive = original + ".usr-is-merged"
        package = "libc6"
        version = "2.39-0ubuntu8.7"
        lines = self.diversion_lines(package, original, archive)
        pair = [lines[1].strip(), lines[3].strip()]
        calls = []

        def database(tool, *args):
            calls.append((tool, *args))
            if "--listpackage" in args:
                return [package]
            if "--truename" in args:
                return [archive + ".unrelated" if mismatch else archive]
            if "--search" in args:
                return pair + ([f"libc6:amd64: {canonical}"] if args[-1] == canonical else [])
            if "--show" in args:
                status = "install ok installed" if installed else "install ok unpacked"
                return [f"libc6:amd64\tamd64\t{status}\t{version}"]
            if tool == "apt-cache":
                origin = "azure.archive.ubuntu.com" if official else "archive.ubuntu.com.example.invalid"
                return self.noble_archive_policy_fixture([
                    f" *** {version} 500",
                    f"        500 http://{origin}/ubuntu noble-updates/main amd64 Packages",
                    "        100 /var/lib/dpkg/status",
                ], version=version)[1]
            self.fail(f"Unexpected read-only tool {tool}")

        def system_library(path):
            return PurePosixPath(canonical if path in (original, canonical) else path)

        traces = f"dpkg-shlibdeps: debug: Library libc.so.6 found in {original}\n"
        if ambiguous:
            traces += "dpkg-shlibdeps: debug: Library libc.so.6 found in /usr/lib/x86_64-linux-gnu/other.so.6\n"
        traces += "shlibs:Depends=" + ("libc6 (>= 2.34)" if field else "libgcc-s1") + "\n"
        with (patch.object(linux_build, "_diversion_query", side_effect=database),
              patch.object(linux_build, "_diversion_system_library", side_effect=system_library),
              patch.object(linux_build, "_diversion_archive",
                           return_value=None if merged or missing_archive else PurePosixPath(archive)),
              patch.object(linux_build, "_diversion_elf") as elf,
              patch.object(linux_build, "_diversion_library_checksum") as checksum):
            fields, diagnostic, _process, _readelf = self.resolve(lines + lines, stdout=traces)
        return fields, diagnostic, calls, elf.call_args_list, checksum.call_args_list

    def test_verifies_repeated_official_merged_usr_pair_without_archive(self):
        fields, diagnostic, calls, elf, checksum = self.verify_diversion_fixture()
        self.assertEqual(fields, "libc6 (>= 2.34), libxi6")
        self.assertEqual(diagnostic, "dpkg-shlibdeps verified system library diversions: 1 (libc6/libc.so.6).\n")
        self.assertEqual(sum("--listpackage" in call for call in calls), 1)
        self.assertEqual(sum("--truename" in call for call in calls), 1)
        self.assertEqual(sum(call[0] == "apt-cache" for call in calls), 1)
        self.assertEqual([call.args for call in elf], [(PurePosixPath("/usr/lib/x86_64-linux-gnu/libc.so.6"), "libc.so.6")])
        self.assertEqual(len(checksum), 1)

    # OpenAI-Codex_SourceCode05
    def test_diversion_package_cache_proves_the_exact_architecture(self):
        version = "2.39-0ubuntu8.7"
        identity = [f"libc6:amd64\tamd64\tinstall ok installed\t{version}"]
        _, policy = self.noble_archive_policy_fixture([
            f" *** {version} 500",
            "        500 http://azure.archive.ubuntu.com/ubuntu noble-updates/main amd64 Packages",
            "        100 /var/lib/dpkg/status",
        ], version=version)
        checked = {}
        with patch.object(linux_build, "_diversion_query", side_effect=[identity, policy, identity]) as query:
            self.assertEqual(linux_build._installed_ubuntu_package("libc6", checked), "libc6:amd64")
            self.assertEqual(linux_build._installed_ubuntu_package("libc6:amd64", checked), "libc6:amd64")
            self.assertEqual(query.call_count, 2)
            self.assertEqual(query.call_args.args, ("apt-cache", "policy", "--", "libc6:amd64"))
            with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=package-architecture"):
                linux_build._installed_ubuntu_package("libc6:all", checked)
            self.assertEqual(query.call_count, 3)
        self.assertEqual(checked, {"libc6": "libc6:amd64", "libc6:amd64": "libc6:amd64"})

        checked.clear()
        with patch.object(linux_build, "_diversion_query", side_effect=[identity, policy]):
            self.assertEqual(linux_build._installed_ubuntu_package("libc6:amd64", checked), "libc6:amd64")
        self.assertNotIn("libc6", checked)

    # OpenAI-Codex_SourceCode05
    @staticmethod
    def noble_archive_policy_fixture(index_rows, *, installed=None, candidate=None,
                                     version="2.39-0ubuntu8.7", package="libc6", architecture="amd64"):
        installed = version if installed is None else installed
        candidate = installed if candidate is None else candidate
        binary_package = package if architecture == "all" else f"{package}:{architecture}"
        identity = [f"{binary_package}\t{architecture}\tinstall ok installed\t{version}"]
        policy = [
            f"{package}:", f"  Installed: {installed}", f"  Candidate: {candidate}",
            "  Version table:", *index_rows,
        ]
        return identity, policy

    def test_diversion_accepts_official_regional_ec2_archive_indexes(self):
        cases = (
            ("http://us-west-2.ec2.archive.ubuntu.com/ubuntu", "noble/main", "amd64"),
            ("https://eu-west-1.ec2.archive.ubuntu.com/ubuntu", "noble-updates/main", "amd64"),
            ("http://ap-southeast-2.ec2.archive.ubuntu.com/ubuntu/", "noble-security/main", "amd64"),
            ("http://ca-central-1.ec2.archive.ubuntu.com/ubuntu", "noble-updates/universe", "all"),
            ("http://archive.ubuntu.com/ubuntu", "noble/main", "amd64"),
            ("http://azure.archive.ubuntu.com/ubuntu", "noble-updates/main", "amd64"),
            ("https://security.ubuntu.com/ubuntu", "noble-security/main", "amd64"),
        )
        for mirror, suite, architecture in cases:
            with self.subTest(mirror=mirror, suite=suite, architecture=architecture):
                identity, policy = self.noble_archive_policy_fixture([
                    " *** 2.39-0ubuntu8.7 500",
                    f"        500 {mirror} {suite} {architecture} Packages",
                    "        100 /var/lib/dpkg/status",
                ])
                checked = {}
                with patch.object(linux_build, "_diversion_query", side_effect=[identity, policy]):
                    self.assertEqual(linux_build._installed_ubuntu_package("libc6", checked), "libc6:amd64")
                self.assertEqual(checked, {"libc6": "libc6:amd64", "libc6:amd64": "libc6:amd64"})

    def test_diversion_rejects_lookalikes_and_invalid_archive_index_fields(self):
        trusted = "http://us-west-2.ec2.archive.ubuntu.com/ubuntu"
        cases = (
            ("https://us-west-2.ec2.archive.ubuntu.com.example.invalid/ubuntu", "noble/main amd64", "index-mirror"),
            ("http://prefix.us-west-2.ec2.archive.ubuntu.com/ubuntu", "noble/main amd64", "index-mirror"),
            ("http://us-west-2.snap.ec2.archive.ubuntu.com/ubuntu", "noble/main amd64", "index-mirror"),
            ("http://us-west-9.ec2.archive.ubuntu.com/ubuntu", "noble/main amd64", "index-mirror"),
            ("http://unknown.ec2.archive.ubuntu.com/ubuntu", "noble/main amd64", "index-mirror"),
            ("http://ec2.archive.ubuntu.com/ubuntu", "noble/main amd64", "index-mirror"),
            ("http://security.ubuntu.com/ubuntu", "noble-updates/main amd64", "index-suite"),
            (trusted, "jammy/main amd64", "index-suite"),
            (trusted, "noble/restricted amd64", "index-component"),
            (trusted, "noble/main arm64", "index-architecture"),
            (trusted + "/private-token", "noble/main amd64", "index-format"),
            ("http://name:private-token@us-west-2.ec2.archive.ubuntu.com/ubuntu",
             "noble/main amd64", "index-format"),
        )
        for mirror, fields, detail in cases:
            with self.subTest(mirror=mirror, fields=fields):
                identity, policy = self.noble_archive_policy_fixture([
                    " *** 2.39-0ubuntu8.7 500",
                    f"        500 {mirror} {fields} Packages",
                    "        100 /var/lib/dpkg/status",
                ])
                checked = {}
                with (patch.object(linux_build, "_diversion_query", side_effect=[identity, policy]),
                      self.assertRaisesRegex(linux_build.LinuxBuildError,
                                             f"reason=package-archive-origin detail={detail}") as failure):
                    linux_build._installed_ubuntu_package("libc6", checked)
                self.assertEqual(checked, {})
                self.assertNotIn("ubuntu.com", str(failure.exception))
                self.assertNotIn("private-token", str(failure.exception))

    def test_diversion_does_not_borrow_ec2_origin_from_another_package_version(self):
        newer = [
            "     2.39-0ubuntu8.8 500",
            "        500 http://us-west-2.ec2.archive.ubuntu.com/ubuntu noble-updates/main amd64 Packages",
        ]
        status_only = [" *** 2.39-0ubuntu8.7 100", "        100 /var/lib/dpkg/status"]
        cases = (
            ("2.39-0ubuntu8.8", newer + status_only, "installed-version-mismatch"),
            ("2.39-0ubuntu8.7", newer, "installed-version-not-indexed"),
            ("2.39-0ubuntu8.7", status_only + newer, "index-missing"),
        )
        for installed, rows, detail in cases:
            with self.subTest(detail=detail):
                identity, policy = self.noble_archive_policy_fixture(rows, installed=installed)
                checked = {}
                with (patch.object(linux_build, "_diversion_query", side_effect=[identity, policy]),
                      self.assertRaisesRegex(linux_build.LinuxBuildError,
                                             f"reason=package-archive-origin detail={detail}") as failure):
                    linux_build._installed_ubuntu_package("libc6", checked)
                self.assertEqual(checked, {})
                self.assertNotIn("/var/lib", str(failure.exception))
                self.assertNotIn("2.39-0ubuntu8", str(failure.exception))

    # OpenAI-Codex_SourceCode05
    def test_diversion_accepts_apt_phased_and_signed_headers_with_ascii_padding(self):
        identity, policy = self.noble_archive_policy_fixture([
            "     2.39-0ubuntu8.8 -25 (phased 20%)",
            "        500 http://azure.archive.ubuntu.com/ubuntu noble-updates/main amd64 Packages",
            " *** 2.39-0ubuntu8.7 -100 (phased 0%)  ",
            "\t500 http://azure.archive.ubuntu.com/ubuntu noble/main amd64 Packages\t ",
            "        100 /var/lib/dpkg/status",
        ], candidate="2.39-0ubuntu8.8")
        policy[0] = "libc6:amd64:"
        policy[1] += "\t"
        checked = {}
        with patch.object(linux_build, "_diversion_query", side_effect=[identity, policy]):
            self.assertEqual(linux_build._installed_ubuntu_package("libc6", checked), "libc6:amd64")
        self.assertEqual(checked, {"libc6": "libc6:amd64", "libc6:amd64": "libc6:amd64"})

    def test_diversion_does_not_borrow_archive_from_later_phased_version(self):
        version = "2.39-0ubuntu8.7"
        newer = "2.39-0ubuntu8.8"
        identity, policy = self.noble_archive_policy_fixture([
            f" *** {version} 100",
            "        100 /var/lib/dpkg/status",
            f"     {newer} -25 (phased 20%)",
            "        500 https://azure.archive.ubuntu.com/ubuntu noble-updates/main amd64 Packages",
        ], candidate=newer)
        checked = {}
        with (patch.object(linux_build, "_diversion_query", side_effect=[identity, policy]),
              self.assertRaisesRegex(linux_build.LinuxBuildError,
                                     "detail=index-missing package=libc6 candidate=different "
                                     "phased-installed=no phased-other=yes source=status-only") as failure):
            linux_build._installed_ubuntu_package("libc6", checked)
        self.assertEqual(checked, {})
        for private in (version, newer, "azure.archive", "/var/lib"):
            self.assertNotIn(private, str(failure.exception))

    def test_diversion_policy_rejects_bad_structure_even_after_official_index(self):
        version = "2.39-0ubuntu8.7"
        index = "        500 http://archive.ubuntu.com/ubuntu noble/main amd64 Packages"
        current = f" *** {version} 500"
        cases = (
            (3, "  Version tables:", "policy-header-format"),
            (2, "  Candidate: 2.39-0ubuntu8.8", "candidate-version-not-indexed"),
            (1, "  Installed: (none)", "installed-version-mismatch"),
            (0, "libc6:all:", "policy-header-format"),
            (4, f"     {version} 500", "installed-marker-mismatch"),
            (4, " *** 2.39-0ubuntu8.8 500", "installed-marker-mismatch"),
            (4, index, "index-before-version"),
            (6, current, "duplicate-version"),
            (6, "  Version table:", "version-header-format"),
            (6, "     2.39-0ubuntu8.8 -25 (phased 101%)", "version-header-format"),
            (6, "     2.39-0ubuntu8.8 -25 (unknown 20%)", "version-header-format"),
            (6, "        private-token", "index-row-format"),
            (6, "\u00a0" + index, "policy-text-format"),
            (6, "        -500 https://archive.ubuntu.com/ubuntu noble/main amd64 Packages", "index-priority"),
        )
        for position, line, detail in cases:
            with self.subTest(detail=detail):
                identity, policy = self.noble_archive_policy_fixture([current, index, f"     {version}+1 500"])
                policy[position] = line
                checked = {}
                with (patch.object(linux_build, "_diversion_query", side_effect=[identity, policy]),
                      self.assertRaisesRegex(linux_build.LinuxBuildError, f"detail={detail}") as failure):
                    linux_build._installed_ubuntu_package("libc6", checked)
                self.assertEqual(checked, {})
                self.assertNotIn("archive.ubuntu.com", str(failure.exception))
                self.assertNotIn("private-token", str(failure.exception))

    def test_diversion_rejects_mixed_origin_without_disclosing_unlisted_package(self):
        package = "private-package-id"
        identity, policy = self.noble_archive_policy_fixture([
            " *** 2.39-0ubuntu8.7 500",
            "        500 https://archive.ubuntu.com/ubuntu noble/main amd64 Packages",
            "        500 https://private.example/ubuntu noble/main amd64 Packages",
        ], package=package)
        with (patch.object(linux_build, "_diversion_query", side_effect=[identity, policy]),
              self.assertRaisesRegex(linux_build.LinuxBuildError,
                                     "detail=index-mirror package=other candidate=same "
                                     "phased-installed=no phased-other=no "
                                     r"source=third-party\+ubuntu-archive") as failure):
            linux_build._installed_ubuntu_package(package, {})
        self.assertNotIn(package, str(failure.exception))
        self.assertNotIn("private.example", str(failure.exception))

    def test_diversion_requires_the_bare_apt_lookup_for_architecture_all(self):
        identity, policy = self.noble_archive_policy_fixture([
            " *** 2.39-0ubuntu8.7 500",
            "        500 https://archive.ubuntu.com/ubuntu noble/main amd64 Packages",
        ], package="public-data", architecture="all", candidate="(none)")
        checked = {}
        with patch.object(linux_build, "_diversion_query", side_effect=[identity, policy]) as query:
            self.assertEqual(linux_build._installed_ubuntu_package("public-data:all", checked), "public-data")
            self.assertEqual(query.call_args.args, ("apt-cache", "policy", "--", "public-data"))
        self.assertEqual(checked, {"public-data:all": "public-data"})

    def test_diversion_rejects_disagreeing_dpkg_identity_before_archive_lookup(self):
        cases = (
            ("libc6:all\tamd64\tinstall ok installed\t2.39", "package-architecture"),
            ("other:amd64\tamd64\tinstall ok installed\t2.39", "package-identity"),
        )
        for record, reason in cases:
            with (self.subTest(reason=reason),
                  patch.object(linux_build, "_diversion_query", return_value=[record]) as query,
                  self.assertRaisesRegex(linux_build.LinuxBuildError, f"reason={reason}")):
                linux_build._installed_ubuntu_package("libc6", {})
            query.assert_called_once()

    def test_diversion_reports_only_independently_proved_names(self):
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=missing-provider-dependency") as failure:
            self.verify_diversion_fixture(field=False)
        self.assertIn("diverter=libc6 provider=libc6 soname=libc.so.6", str(failure.exception))
        self.assertNotIn("/lib/", str(failure.exception))
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=resolver-provider") as failure:
            self.verify_diversion_fixture(ambiguous=True)
        message = str(failure.exception)
        self.assertIn("diverter=libc6", message)
        self.assertNotIn("provider=", message)
        self.assertNotIn("soname=", message)
        self.assertNotIn("other.so.6", message)

    def test_missing_depends_field_stops_before_diversion_queries(self):
        path = "/lib/x86_64-linux-gnu/libc.so.6"
        lines = self.diversion_lines("libc6", path, path + ".usr-is-merged")
        trace = f"dpkg-shlibdeps: debug: Library libc.so.6 found in {path}\n"
        with (patch.object(linux_build, "_diversion_query") as query,
              self.assertRaisesRegex(linux_build.LinuxBuildError, "dependencies could not be resolved")):
            self.resolve(lines, stdout=trace)
        query.assert_not_called()

    def test_diversion_tool_failure_preserves_only_fixed_operation_code(self):
        result = SimpleNamespace(returncode=1, stdout="/tmp/PRIVATE_FROM", stderr="private-token\n")
        with (patch.object(linux_build.subprocess, "run", return_value=result),
              self.assertRaisesRegex(linux_build.LinuxBuildError,
                                     "reason=query-failed operation=divert-target") as failure):
            linux_build._diversion_query("dpkg-divert", "--truename", "/tmp/PRIVATE_FROM")
        self.assertNotIn("/tmp", str(failure.exception))
        self.assertNotIn("private-token", str(failure.exception))

    def test_verifies_archived_file_for_non_merged_system_diversion(self):
        _fields, _diagnostic, _calls, elf, checksum = self.verify_diversion_fixture(merged=False)
        self.assertEqual(len(elf), 2)
        self.assertEqual(len(checksum), 2)
        self.assertTrue(str(elf[1].args[0]).endswith(".usr-is-merged"))

    def test_diversion_requires_exact_ledger_origin_provider_and_dependency(self):
        cases = (
            ({"mismatch": True}, "diversion-database"),
            ({"installed": False}, "package-not-installed"),
            ({"official": False}, "package-archive-origin"),
            ({"merged": False, "missing_archive": True}, "archive-not-merged"),
            ({"field": False}, "missing-provider-dependency"),
            ({"ambiguous": True}, "resolver-provider"),
        )
        for inputs, reason in cases:
            with (self.subTest(reason=reason),
                  self.assertRaisesRegex(linux_build.LinuxBuildError, f"reason={reason}") as failure):
                self.verify_diversion_fixture(**inputs)
            self.assertNotIn("/usr/", str(failure.exception))
            self.assertNotIn("/lib/", str(failure.exception))

    def test_unpaired_local_and_malformed_diversion_lines_have_no_exemption(self):
        original = "/lib/x86_64-linux-gnu/libc.so.6"
        archive = original + ".usr-is-merged"
        lines = self.diversion_lines("libc6", original, archive)
        cases = (
            lines[:2],
            lines[2:] + lines[:2],
            lines[:3] + [lines[3].replace("libc6", "libgcc-s1")],
            [line.replace("diversion by libc6", "local diversion") for line in lines],
            lines + ["dpkg-shlibdeps: warning: PRIVATE-UNRELATED"],
        )
        for stderr in cases:
            with (self.subTest(stderr=stderr), patch.object(linux_build, "_diversion_query") as query,
                  self.assertRaisesRegex(linux_build.LinuxBuildError, "unknown-format") as failure):
                self.resolve(stderr)
            query.assert_not_called()
            self.assertNotIn("/lib/", str(failure.exception))
            self.assertNotIn("PRIVATE-UNRELATED", str(failure.exception))

    def test_diversion_traversal_and_nonzero_exit_fail_without_system_queries(self):
        original = "/lib/x86_64-linux-gnu/libc.so.6"
        cases = (
            (self.diversion_lines("libc6", "/lib/../usr/lib/libc.so.6", original + ".distrib"), 0, "system-path"),
            (self.diversion_lines("libc6", original, original + ".distrib"), 2, "tool-exit"),
        )
        for lines, returncode, reason in cases:
            with (self.subTest(reason=reason), patch.object(linux_build, "_diversion_query") as query,
                  self.assertRaisesRegex(linux_build.LinuxBuildError, reason)):
                self.resolve(lines, returncode=returncode)
            query.assert_not_called()

    def test_diversion_requires_package_file_content_and_matching_elf_soname(self):
        payload = self.workspace / "verified-library.so"
        payload.write_bytes(b"fixture")
        package_path = "usr/lib/x86_64-linux-gnu/libc.so.6"
        checksum = hashlib.md5(b"fixture", usedforsecurity=False).hexdigest()
        with patch.object(linux_build, "_diversion_query", return_value=[f"{checksum}  {package_path}"]):
            linux_build._diversion_library_checksum(payload, "libc6:amd64", {package_path})
            payload.write_bytes(b"changed")
            with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=library-checksum"):
                linux_build._diversion_library_checksum(payload, "libc6:amd64", {package_path})
        header = ["  Class: ELF64", "  Type: DYN (Shared object file)", "  Machine: Advanced Micro Devices X86-64"]
        with patch.object(linux_build, "_diversion_query", return_value=header + [" 0x01 (SONAME) [libc.so.6]"]):
            linux_build._diversion_elf(payload, "libc.so.6")
            with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=library-elf"):
                linux_build._diversion_elf(payload, "libother.so.6")

    # OpenAI-Codex_SourceCode05
    def test_debian_scan_uses_verified_soname_paths_from_the_real_elf_inventory(self):
        soname = "libreadline.so.8"
        other_soname = "libzfixture.so.1"
        provider = "libreadline8t64"
        qualified = provider + ":amd64"
        version = "8.2-4build1"
        alias = f"/lib/x86_64-linux-gnu/{soname}"
        original = alias + ".2"
        canonical = "/usr" + original
        archive = original + ".usr-is-merged"
        warnings = self.diversion_lines(provider, original, archive)
        pair = [warnings[1].strip(), warnings[3].strip()]
        system_bytes = self.workspace / "system-library-fixture"
        known_bytes = b"\x7fELF same verified file"
        system_bytes.write_bytes(known_bytes)
        bundled = self.app_root / "zzz-lib" / soname
        other = self.app_root / "aaa-lib" / other_soname
        for path in (bundled, other):
            path.parent.mkdir()
            path.write_bytes(known_bytes)
        unknown = self.app_root / "PRIVATE-UNSCANNED" / soname
        unknown.parent.mkdir()
        unknown.write_bytes(b"This file is outside the ELF inventory")

        # Model the hosted filesystem at its I/O boundary without using host libraries.
        directories = {"/", "/lib", "/lib/x86_64-linux-gnu", "/usr", "/usr/lib", "/usr/lib/x86_64-linux-gnu"}
        targets = {
            "/lib": "/usr/lib",
            "/lib/x86_64-linux-gnu": "/usr/lib/x86_64-linux-gnu",
            alias: canonical,
            "/usr" + alias: canonical,
            original: canonical,
        }
        links = {"/lib", alias, "/usr" + alias}

        class SystemPath(PurePosixPath):
            def lstat(self):
                value = str(self)
                if value in links:
                    mode = linux_build.stat.S_IFLNK | 0o777
                elif value in directories:
                    mode = linux_build.stat.S_IFDIR | 0o755
                elif value in (original, canonical):
                    mode = linux_build.stat.S_IFREG | 0o644
                else:
                    raise FileNotFoundError
                return SimpleNamespace(st_uid=0, st_mode=mode, st_size=len(known_bytes))

            def is_symlink(self):
                return str(self) in links

            def resolve(self, *, strict=False):
                if strict:
                    self.lstat()
                return SystemPath(targets.get(str(self), str(self)))

            def open(self, *args, **kwargs):
                if str(self) != canonical:
                    raise FileNotFoundError
                return system_bytes.open(*args, **kwargs)

        def filesystem_path(value):
            value = str(value)
            if value.startswith(("/lib/", "/usr/lib/")):
                return SystemPath(value)
            return Path(value)

        names_for_readelf = {str(bundled): soname, str(other): other_soname, canonical: soname}
        checksum = hashlib.md5(known_bytes, usedforsecurity=False).hexdigest()
        for mode, failure_reason in (
            ("matching", None),
            ("different-bytes", "bundle-content"),
            ("unknown", "bundle-inventory-file"),
            ("noncanonical", "bundle-inventory-spelling"),
            ("unproved-exclusion", "missing-provider-dependency"),
        ):
            with self.subTest(mode=mode):
                workspace = Path(tempfile.mkdtemp(dir=self.workspace))
                bundled.write_bytes(known_bytes if mode != "different-bytes" else b"\x7fELF different file")
                trace_path = str(bundled)
                if mode == "unknown":
                    trace_path = str(unknown)
                elif mode == "noncanonical":
                    trace_path = str(bundled.parent) + os.sep * 2 + bundled.name

                def external_tool(args, **kwargs):
                    tool = Path(args[0]).name
                    if tool == "readelf":
                        target = args[-1]
                        name = names_for_readelf.get(target)
                        self.assertIsNotNone(name, target)
                        header = ("  Class: ELF64\n  Type: DYN (Shared object file)\n"
                                  "  Machine: Advanced Micro Devices X86-64\n")
                        dynamic = ("Dynamic section at offset 0x100 contains 1 entries:\n"
                                   f" 0x000000000000000e (SONAME) Library soname: [{name}]\n")
                        stdout = (header if "--file-header" in args else "") + (dynamic if "--dynamic" in args else "")
                    elif tool == "dpkg-shlibdeps":
                        self.assertEqual(kwargs["cwd"], workspace)
                        self.assertEqual(set(arg[2:] for arg in args if arg.startswith("-e")),
                                         {str(bundled), str(other)})
                        self.assertEqual([arg[2:] for arg in args if arg.startswith("-l")],
                                         sorted((str(bundled.parent), str(other.parent))))
                        self.assertEqual((workspace / "debian" / "shlibs.local").read_text(encoding="utf-8"),
                                         "libreadline 8 shadowplayer\nlibzfixture 1 shadowplayer\n")
                        stdout = (
                            f"dpkg-shlibdeps: debug: Library {soname} found in {trace_path}\n"
                            f"dpkg-shlibdeps: debug: Library {soname} found in {alias}\n"
                            f"dpkg-shlibdeps: debug: Library {soname} found in /usr{alias}\n"
                        )
                        if mode != "unproved-exclusion":
                            stdout += (
                                f"dpkg-shlibdeps: debug:  Looking up shlibs dependency of {soname} provided by ''\n"
                                "dpkg-shlibdeps: debug:  Found shadowplayer in debian/shlibs.local\n"
                            )
                        stdout += "shlibs:Depends=libc6 (>= 2.34)\n"
                        return SimpleNamespace(returncode=0, stdout=stdout, stderr="\n".join(warnings))
                    elif tool == "dpkg-divert":
                        self.assertEqual(args[-1], original)
                        stdout = (provider if "--listpackage" in args else archive) + "\n"
                    elif tool == "dpkg-query" and "--search" in args:
                        self.assertIn(args[-1], (original, canonical))
                        found = pair if args[-1] == original else [f"{qualified}: {canonical}"]
                        stdout = "\n".join(found) + "\n"
                    elif tool == "dpkg-query" and "--show" in args:
                        self.assertIn(args[-1], (provider, qualified))
                        stdout = f"{qualified}\tamd64\tinstall ok installed\t{version}\n"
                    elif tool == "dpkg-query" and "--control-show" in args:
                        self.assertEqual(args[-2:], [qualified, "md5sums"])
                        stdout = f"{checksum}  {canonical.lstrip('/')}\n"
                    elif tool == "apt-cache":
                        self.assertEqual(args[1:], ["policy", "--", qualified])
                        _, records = self.noble_archive_policy_fixture([
                            f" *** {version} 500",
                            "        500 https://archive.ubuntu.com/ubuntu noble/main amd64 Packages",
                            "        100 /var/lib/dpkg/status",
                        ], version=version, package=provider)
                        stdout = "\n".join(records) + "\n"
                    else:
                        self.fail(f"Unexpected external tool {tool}")
                    return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

                with (patch.object(linux_build, "Path", side_effect=filesystem_path),
                      patch.object(linux_build.shutil, "which", return_value="readelf"),
                      patch.object(linux_build.subprocess, "run", side_effect=external_tool),
                      redirect_stderr(io.StringIO()) as diagnostic):
                    if failure_reason is None:
                        self.assertEqual(linux_build._debian_dependencies(self.app_root, workspace),
                                         "libc6 (>= 2.34), libxi6, libreadline8t64")
                        self.assertIn("libreadline8t64/libreadline.so.8", diagnostic.getvalue())
                        _files, names = linux_build._elf_inventory(self.app_root)
                        self.assertEqual(list(names.items()), [(soname, bundled), (other_soname, other)])
                        self.assertTrue(all(path.is_absolute() for path in names.values()))
                    else:
                        with self.assertRaisesRegex(linux_build.LinuxBuildError, failure_reason) as failure:
                            linux_build._debian_dependencies(self.app_root, workspace)
                        self.assertNotIn(str(self.workspace), str(failure.exception))
                        self.assertNotIn("PRIVATE-UNSCANNED", str(failure.exception))

    # OpenAI-Codex_SourceCode05
    def run_readline_diversion(self, *, candidates=None, system_candidate=True, bundle_candidate=True,
                               local_lookup="", keep_dependency=True, contents=b"matching library",
                               in_inventory=True, different_alias=False, bundle_elf_soname=None,
                               versioned_file=True):
        soname = "libreadline.so.8"
        package = "libreadline8t64"
        qualified = f"{package}:amd64"
        version = "8.2-4build1"
        alias = f"/lib/x86_64-linux-gnu/{soname}"
        original = alias + ".2" if versioned_file else alias
        archive = original + ".usr-is-merged"
        canonical = PurePosixPath("/usr" + alias + ".2")
        bundled = self.app_root / soname
        bundled.write_bytes(contents)
        system_bytes = self.workspace / "system-library-fixture"
        system_bytes.write_bytes(b"matching library")
        lines = self.diversion_lines(package, original, archive)
        pair = [lines[1].strip(), lines[3].strip()]
        actual_comparison = linux_build._diversion_identical_files

        def database(tool, *args):
            if "--listpackage" in args:
                return [package]
            if "--truename" in args:
                return [archive]
            if "--search" in args:
                return pair + ([f"{qualified}: {canonical}"] if args[-1] == str(canonical) else [])
            if "--show" in args:
                return [f"{qualified}\tamd64\tinstall ok installed\t{version}"]
            if tool == "apt-cache":
                return self.noble_archive_policy_fixture([
                    f" *** {version} 500",
                    "        500 https://archive.ubuntu.com/ubuntu noble/main amd64 Packages",
                    "        100 /var/lib/dpkg/status",
                ], version=version, package=package)[1]
            if tool == "readelf":
                label = (bundle_elf_soname or soname) if args[-1] == str(bundled) else soname
                return [
                    "  Class: ELF64", "  Type: DYN (Shared object file)",
                    "  Machine: Advanced Micro Devices X86-64", f" 0x01 (SONAME) [{label}]",
                ]
            self.fail(f"Unexpected read-only tool {tool}")

        def system_library(value):
            if value in (original, str(canonical), "/usr" + alias):
                return canonical
            if value == alias:
                return canonical.with_name("libother.so.8.2") if different_alias else canonical
            if value == "/usr/lib/x86_64-linux-gnu/libother.so.8":
                return canonical.with_name("libother.so.8.2")
            raise linux_build._diversion_failed("system-path", detail="path-format")

        files = (self.runtime, self.extension)
        sonames = {"libpython3.14.so.1.0": self.runtime, soname: bundled}
        if in_inventory:
            files += (bundled,)
        traces = list(candidates or ())
        if system_candidate:
            traces.append(alias)
        if bundle_candidate:
            traces.append(str(bundled))
        stdout = "".join(f"dpkg-shlibdeps: debug: Library {soname} found in {path}\n" for path in traces)
        if local_lookup is not None:
            stdout += (
                f"dpkg-shlibdeps: debug:  Looking up shlibs dependency of {soname} provided by '{local_lookup}'\n"
                "dpkg-shlibdeps: debug:  Found shadowplayer in debian/shlibs.local\n"
            )
        stdout += f"shlibs:Depends=libc6 (>= 2.34){', ' + package if keep_dependency else ''}\n"
        with (patch.object(linux_build, "_diversion_query", side_effect=database),
              patch.object(linux_build, "_diversion_system_library", side_effect=system_library),
              patch.object(linux_build, "_diversion_archive", return_value=None),
              patch.object(linux_build, "_diversion_identical_files",
                           side_effect=lambda path, _canonical: actual_comparison(path, system_bytes)) as compare,
              patch.object(linux_build, "_diversion_library_checksum") as checksum):
            fields, diagnostic, _process, _readelf = self.resolve(lines, stdout=stdout, inventory=(files, sonames))
        self.assertEqual(checksum.call_args.args, (
            canonical, qualified, {str(canonical).lstrip("/"), original.lstrip("/")},
        ))
        return fields, diagnostic, compare.call_count

    def test_diversion_maps_versioned_real_file_to_soname_with_checked_bundle_and_system(self):
        for versioned_file in (False, True):
            with self.subTest(versioned_file=versioned_file):
                fields, diagnostic, comparisons = self.run_readline_diversion(versioned_file=versioned_file)
                self.assertEqual(fields, "libc6 (>= 2.34), libreadline8t64, libxi6")
                self.assertEqual(comparisons, 1)
                self.assertEqual(
                    diagnostic,
                    "dpkg-shlibdeps verified system library diversions: 1 (libreadline8t64/libreadline.so.8).\n",
                )

    def test_diversion_requires_identical_bundle_and_exact_local_self_exclusion_to_add_dependency(self):
        fields, _diagnostic, comparisons = self.run_readline_diversion(keep_dependency=False)
        self.assertEqual(fields, "libc6 (>= 2.34), libxi6, libreadline8t64")
        self.assertEqual(comparisons, 1)
        for options in ({"local_lookup": None}, {"local_lookup": "unrelated"}, {"bundle_candidate": False}):
            with (self.subTest(options=options),
                  self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=missing-provider-dependency")):
                self.run_readline_diversion(keep_dependency=False, **options)

    def test_diversion_rejects_unproved_candidates_without_disclosing_paths(self):
        bad_path = str(self.workspace / "PRIVATE-CANDIDATE" / "libreadline.so.8")
        traversal = str(self.app_root / ".." / "PRIVATE-TRAVERSAL" / "libreadline.so.8")
        cases = (
            ({"system_candidate": False}, "no-system-candidate"),
            ({"candidates": [bad_path]}, "path-format"),
            ({"candidates": [traversal]}, "bundle-inventory-spelling"),
            ({"candidates": ["/usr/lib/x86_64-linux-gnu/libother.so.8"]}, "conflicting-system-candidate"),
            ({"different_alias": True}, "soname-alias"),
            ({"in_inventory": False}, "bundle-inventory-file"),
            ({"contents": b"matching librarY"}, "bundle-content"),
            ({"bundle_elf_soname": "libunverified.so.8"}, "library-elf"),
        )
        for options, reason in cases:
            with (self.subTest(reason=reason),
                  self.assertRaisesRegex(linux_build.LinuxBuildError, reason) as failure):
                self.run_readline_diversion(**options)
            message = str(failure.exception)
            self.assertIn("stage=resolver", message)
            for private in ("PRIVATE-CANDIDATE", "PRIVATE-TRAVERSAL", "libunverified.so.8", "/usr/lib/"):
                self.assertNotIn(private, message)

    def test_diversion_rejects_bundle_reparse_and_preserves_parent_ownership_reason(self):
        bundled = self.app_root / "libreadline.so.8"
        bundled.write_bytes(b"matching library")
        with (patch.object(linux_build, "_is_reparse", side_effect=lambda path: path == self.app_root),
              patch.object(linux_build, "_diversion_elf") as elf,
              self.assertRaisesRegex(linux_build.LinuxBuildError, "detail=bundle-path")):
            linux_build._verify_bundled_diversion_candidate(
                str(bundled), bundled, bundled.name, bundled, self.app_root,
                frozenset((bundled,)), {bundled.name: bundled},
            )
        elf.assert_not_called()

        def root_metadata(path):
            return SimpleNamespace(st_uid=0, st_mode=0o40777 if path.name == "lib" else 0o100644)

        with (patch.object(Path, "lstat", autospec=True, side_effect=root_metadata),
              self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=path-owner.*stage=original") as failure):
            linux_build._diversion_check(
                "original", linux_build._diversion_system_library, "/lib/PRIVATE-LIBRARY.so.8",
            )
        self.assertNotIn("PRIVATE-LIBRARY", str(failure.exception))

    def test_deb_readback_requires_the_final_depends_field(self):
        dependencies, _diagnostic, _comparisons = self.run_readline_diversion(keep_dependency=False)
        (self.app_root / "LICENSE").write_bytes(b"license fixture")
        members = "\n".join((
            "./opt/shadowplayer/ShadowPlayer", "./opt/shadowplayer/ShadowPlayerEngine",
            "./opt/shadowplayer/ShadowPlayerPractice",
            "./opt/shadowplayer/_internal/", "./usr/bin/shadowplayer -> /opt/shadowplayer/ShadowPlayer",
            "./usr/share/applications/shadowplayer.desktop",
        ))
        for observed in (dependencies, "libc6 (>= 2.34), libxi6"):
            with self.subTest(observed=observed):
                work_root = Path(tempfile.mkdtemp(dir=self.workspace))
                archive = work_root / "fixture.deb"

                def deb_tool(args, **_kwargs):
                    if args[1] == "--build":
                        archive.write_bytes(b"deb fixture")
                        stdout = ""
                    elif args[1] == "--field":
                        self.assertEqual(args[3:], ["Package", "Version", "Architecture", "Depends"])
                        stdout = (
                            f"Package: shadowplayer\nVersion: {linux_build.VERSION}\n"
                            f"Architecture: {linux_build.ARCHITECTURE}\nDepends: {observed}\n"
                        )
                    else:
                        self.assertEqual(args[1], "--contents")
                        stdout = members
                    return SimpleNamespace(returncode=0, stdout=stdout, stderr="")

                with (patch.object(linux_build, "_debian_dependencies", return_value=dependencies),
                      patch.object(Path, "symlink_to"),
                      patch.object(linux_build.subprocess, "run", side_effect=deb_tool)):
                    if observed == dependencies:
                        linux_build._debian_package(self.app_root, archive, work_root, {"opt/shadowplayer": ("dir", 0o755)})
                    else:
                        with self.assertRaisesRegex(linux_build.LinuxBuildError, "identity or contents"):
                            linux_build._debian_package(self.app_root, archive, work_root, {"opt/shadowplayer": ("dir", 0o755)})

    def test_dpkg_environment_excludes_loader_overrides_only_in_child(self):
        loader_vars = {"LD_LIBRARY_PATH": "/private/python", "LD_PRELOAD": "/private/preload",
                       "LD_AUDIT": "/private/audit", "PATH": "/usr/bin"}
        with patch.dict(os.environ, loader_vars):
            fields, _diagnostic, process, _readelf = self.resolve([])
            command = process.call_args.args[0]
            child_environment = process.call_args.kwargs["env"]
            self.assertEqual(os.environ["LD_LIBRARY_PATH"], loader_vars["LD_LIBRARY_PATH"])
        self.assertIn("libc6", fields)
        self.assertEqual(child_environment["LC_ALL"], "C")
        self.assertEqual(child_environment["PATH"], "/usr/bin")
        self.assertFalse(any(name.startswith("LD_") for name in child_environment))
        self.assertTrue(any(argument.startswith("-l") for argument in command))

    def test_verifies_both_warning_forms_and_caches_the_extension_symbol_table(self):
        fields, diagnostic, process, readelf = self.resolve(
            [
                self.public_warning(self.extension, "PyLong_FromLong"),
                self.plugin_warning(self.extension, "_Py_Dealloc"),
                self.plugin_warning(self.extension, "PyLong_FromLong"),
            ],
            stdout=(
                "dpkg-shlibdeps: debug: inspecting a private build location\n"
                "shlibs:Depends=libc6 (>= 2.34)\n"
                "dpkg-shlibdeps: debug: completed inspection\n"
            ),
        )
        self.assertEqual(fields, "libc6 (>= 2.34), libxi6")
        self.assertEqual(
            diagnostic,
            "dpkg-shlibdeps verified bundled CPython API advisories (public=1 plugin=2 extensions=1).\n",
        )
        self.assertEqual(process.call_args.args[0][:4], ["dpkg-shlibdeps", "-v", "-O", "-xshadowplayer"])
        self.assertEqual(process.call_args.kwargs["env"]["LC_ALL"], "C")
        self.assertEqual([entry.args[0] for entry in readelf.call_args_list],
                         [self.runtime, self.extension])

    def test_rejects_unknown_paths_without_disclosing_them(self):
        outside = self.workspace / "PRIVATE-PATH" / "component.so"
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=unverified-extension-path") as failure:
            self.resolve([self.plugin_warning(outside, "PyLong_FromLong")])
        self.assertNotIn("PRIVATE-PATH", str(failure.exception))
        self.assertNotIn(str(self.workspace), str(failure.exception))

    def test_rejects_existing_but_unscanned_elf_paths(self):
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=unverified-extension-path"):
            self.resolve([self.public_warning(self.unknown, "PyLong_FromLong")])

    def test_rejects_symbols_without_a_matching_runtime_definition(self):
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=no-runtime-export") as failure:
            self.resolve([self.plugin_warning(self.extension, "PyUnprovenFixture")])
        self.assertIn("component=bundled-elf", str(failure.exception))
        self.assertNotIn(self.extension.name, str(failure.exception))
        self.assertNotIn("PyUnprovenFixture", str(failure.exception))
        self.assertNotIn(str(self.workspace), str(failure.exception))

    def test_rejects_an_elf_without_an_exported_python_entry_point(self):
        self.tables[self.extension] = (frozenset(), frozenset(("PyLong_FromLong",)))
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=no-extension-entry-point") as failure:
            self.resolve([self.public_warning(self.extension, "PyLong_FromLong")])
        self.assertIn("symbol=PyLong_FromLong", str(failure.exception))
        self.assertNotIn(str(self.workspace), str(failure.exception))

    def test_rejects_an_absent_undefined_symbol_reference(self):
        self.tables[self.extension] = (frozenset(("PyInit_fixture",)), frozenset())
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=no-undefined-reference"):
            self.resolve([self.plugin_warning(self.extension, "_Py_Dealloc")])

    def test_rejects_suppressed_warnings_even_after_an_eligible_warning(self):
        for summary, count in (
            ("1 similar warning has been skipped (use -v to see it)", 1),
            ("12 other similar warnings have been skipped (use -v to see them all)", 12),
        ):
            with self.subTest(summary=summary):
                with self.assertRaisesRegex(
                    linux_build.LinuxBuildError, rf"kind=skipped-warnings line=2 count={count}",
                ):
                    self.resolve([
                        self.plugin_warning(self.extension, "_Py_Dealloc"),
                        "dpkg-shlibdeps: warning: " + summary,
                    ])

    def test_reports_a_fixed_unknown_category_without_raw_diagnostic(self):
        with self.assertRaisesRegex(
            linux_build.LinuxBuildError, "kind=warning line=1 reason=unknown-format",
        ) as failure:
            self.resolve(["dpkg-shlibdeps: warning: UNTRUSTED PRINTABLE FIXTURE"])
        self.assertNotIn("UNTRUSTED PRINTABLE FIXTURE", str(failure.exception))

    def test_reports_distinct_public_templates_without_diagnostic_arguments(self):
        prefix = "dpkg-shlibdeps: warning: "
        lines = [
            prefix + "couldn't parse dynamic symbol definition: USERDATA PyFakeTOKEN " + str(self.workspace),
            prefix + "couldn't parse dynamic symbol definition: SECOND-HIDDEN",
            prefix + "couldn't parse dynamic relocation record: PRIVATE-RELOCATION",
            prefix + f"{self.workspace}/username has an unexpected SONAME (libprivate-token.so)",
            prefix + f"shared libs info file '{self.workspace}/username' line 9876: bad line 'PRIVATE-LINE'",
            prefix + "deprecated use of LD_LIBRARY_PATH with private library directory which interferes with "
            "cross-building, please use -l option instead",
            prefix + "diversions involved - output may be incorrect",
        ]
        with self.assertRaises(linux_build.LinuxBuildError) as failure:
            self.resolve(lines)
        message = str(failure.exception)
        for code in ("dynamic-symbol-definition", "dynamic-relocation-record", "unexpected-soname",
                     "invalid-shlibs", "private-library-search"):
            self.assertEqual(message.count(f"template={code}:"), 1)
        self.assertIn("couldn't parse dynamic symbol definition: <record>", message)
        self.assertIn("<path> has an unexpected SONAME (<soname>)", message)
        self.assertIn("shared libs info file '<quoted>' line <number>: bad line '<value>'", message)
        self.assertIn("Additional ELF dependency resolver diagnostic categories were omitted.", message)
        self.assertNotIn("template=diversion", message)
        for raw in (str(self.workspace), "USERDATA", "PyFakeTOKEN", "SECOND-HIDDEN", "PRIVATE-RELOCATION",
                    "libprivate-token.so", "9876", "PRIVATE-LINE", "username"):
            self.assertNotIn(raw, message)

    def test_unknown_shape_has_no_token_content_and_failed_exit_still_blocks(self):
        with self.assertRaises(linux_build.LinuxBuildError) as failure:
            self.resolve([
                "dpkg-shlibdeps: warning: TOKEN123 /private/runner/id 4111111 ⚿",
                "dpkg-shlibdeps: warning: TOKEN456 /another/hidden/id 4222222 ✓",
            ], returncode=2)
        message = str(failure.exception)
        self.assertIn("kind=tool-exit code=2", message)
        self.assertEqual(message.count("reason=unknown-format"), 1)
        self.assertIn("shape=identifier,path-like,number,non-ascii length=17-64 words=1-4", message)
        for raw in ("TOKEN123", "TOKEN456", "/private", "/another", "4111111", "4222222", "⚿", "✓"):
            self.assertNotIn(raw, message)

    def test_verbose_limits_are_checked_before_diagnostic_classification(self):
        cases = (
            ({"MAX_ELF_RESOLVER_STDOUT": 4}, [], "ééé", "output exceeds its limit"),
            ({"MAX_ELF_RESOLVER_STDERR": 4}, ["ééé"], "", "output exceeds its limit"),
            ({"MAX_ELF_DIAGNOSTIC_LINES": 1}, ["PRIVATE", "LOCATION"], "", "structure exceeds its limit"),
            ({"MAX_ELF_DIAGNOSTIC_LINE": 4}, ["PRIVATE"], "", "structure exceeds its limit"),
        )
        for limits, lines, stdout, expected in cases:
            with (self.subTest(limits=limits), patch.multiple(linux_build, **limits),
                  self.assertRaisesRegex(linux_build.LinuxBuildError, expected) as failure):
                self.resolve(lines, stdout=stdout)
            self.assertNotIn("PRIVATE", str(failure.exception))

    def test_origin_diversion_and_error_templates_only_report_fixed_text(self):
        with self.assertRaises(linux_build.LinuxBuildError) as failure:
            self.resolve([
                f"dpkg-shlibdeps: warning: $ORIGIN is used in RPATH of {self.extension} and the corresponding "
                "directory could not be identified due to lack of DEBIAN sub-directory in the root of package's build tree",
                "dpkg-shlibdeps: warning: diversions involved - output may be incorrect",
                f"dpkg-shlibdeps: error: cannot find library libPRIVATE.so needed by {self.extension} "
                "(ELF format: 'PRIVATE-FORMAT' abi: 'PRIVATE-ABI'; RPATH: '/private/token')",
            ])
        message = str(failure.exception)
        self.assertIn("template=origin-rpath: $ORIGIN is used in RPATH of <path>", message)
        self.assertIn("template=diversion: diversions involved - output may be incorrect", message)
        self.assertIn("(ELF format: '<value>' abi: '<value>'; RPATH: '<value>')", message)
        for raw in (str(self.workspace), self.extension.name, "libPRIVATE.so",
                    "PRIVATE-FORMAT", "PRIVATE-ABI", "/private/token"):
            self.assertNotIn(raw, message)

    def test_large_suppressed_counts_report_a_fixed_category(self):
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "count=above-limit") as failure:
            self.resolve(["dpkg-shlibdeps: warning: 987654321 other similar warnings have been skipped "
                          "(use -v to see them all)"])
        self.assertNotIn("987654321", str(failure.exception))

    def test_rejects_fatal_library_errors_and_duplicate_fields(self):
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "reason=missing-library"):
            self.resolve(["dpkg-shlibdeps: error: cannot find library missing-fixture.so"], returncode=2)
        with self.assertRaisesRegex(linux_build.LinuxBuildError, "dependencies could not be resolved"):
            self.resolve([], stdout="shlibs:Depends=libc6\nshlibs:Depends=libc6\n")


class ReadelfDynamicSymbolTests(unittest.TestCase):
    def test_only_dynamic_external_exports_and_exact_symbol_versions_can_prove_use(self):
        result = SimpleNamespace(returncode=0, stderr="", stdout=(
            "\nSymbol table '.dynsym' contains 7 entries:\n"
            "   Num:    Value          Size Type    Bind   Vis      Ndx Name\n"
            "     0: 0000000000000000     0 NOTYPE  LOCAL  DEFAULT  UND\n"
            "     1: 0000000000001010    26 FUNC    GLOBAL DEFAULT   12 PyInit_fixture\n"
            "     2: 0000000000000000     0 FUNC    GLOBAL DEFAULT  UND PyFoo@V1 (2)\n"
            "     3: 0000000000001020    16 FUNC    GLOBAL HIDDEN    12 PyHidden\n"
            "     4: 0000000000001030    16 FUNC    LOCAL  DEFAULT   12 PyLocal\n"
            "     5: 0000000000001040    16 FUNC    WEAK   PROTECTED 12 PyDefault@@V2\n"
            "     6: 0000000000001050    16 FUNC    GLOBAL DEFAULT   12 PyOld@V1\n"
        ))
        with patch.object(linux_build.subprocess, "run", return_value=result) as readelf:
            defined, undefined = linux_build._readelf_dynamic_symbols(Path("fixture.so"), "readelf")
        self.assertEqual(defined, {"PyInit_fixture", "PyDefault", "PyDefault@V2", "PyOld@V1"})
        self.assertEqual(undefined, {"PyFoo@V1"})
        self.assertEqual(readelf.call_args.kwargs["env"]["LC_ALL"], "C")


class NativeLinuxPackagingTests(unittest.TestCase):
    """Check the staged native inputs and archive modes using synthetic files."""

    def test_native_stage_requires_fixed_paths_valid_elf_and_bounded_notice(self):
        with tempfile.TemporaryDirectory() as raw:
            runner = Path(raw).resolve()
            release = runner / "shadowplayer-package-target" / "release"
            release.mkdir(parents=True)
            desktop = release / "shadowplayer-desktop"
            header = bytearray(64)
            header[:6] = b"\x7fELF\x02\x01"
            header[16:20] = b"\x03\x00\x3e\x00"
            desktop.write_bytes(header)
            notice = runner / "shadowplayer-native-notices.txt"
            notice.write_text("ShadowPlayer native desktop — third-party technical notices\nSynthetic notices.\n", encoding="utf-8", newline="\n")
            app = runner / "app"
            (app / "ThirdPartyNotices").mkdir(parents=True)
            env = {"SHADOWPLAYER_NATIVE_DESKTOP": str(desktop), "SHADOWPLAYER_NATIVE_NOTICES": str(notice),
                   "SHADOWPLAYER_NATIVE_DESKTOP_SHA256": hashlib.sha256(header).hexdigest(),
                   "SHADOWPLAYER_NATIVE_NOTICES_SHA256": hashlib.sha256(notice.read_bytes()).hexdigest()}
            with patch.dict(os.environ, env):
                with patch.dict(os.environ, {"SHADOWPLAYER_NATIVE_DESKTOP": str(runner / "other")}):
                    with self.assertRaises(linux_build.LinuxBuildError):
                        linux_build._stage_native_desktop(app, runner)
                with patch.object(linux_build, "MAX_NATIVE_NOTICE_BYTES", 4):
                    with self.assertRaises(linux_build.LinuxBuildError):
                        linux_build._stage_native_desktop(app, runner)
                for key in ("SHADOWPLAYER_NATIVE_DESKTOP_SHA256", "SHADOWPLAYER_NATIVE_NOTICES_SHA256"):
                    with patch.dict(os.environ, {key: "0" * 64}):
                        with self.assertRaises(linux_build.LinuxBuildError):
                            linux_build._stage_native_desktop(app, runner)
                desktop.write_bytes(b"not an ELF")
                with self.assertRaises(linux_build.LinuxBuildError):
                    linux_build._stage_native_desktop(app, runner)
                desktop.write_bytes(header)
                linux_build._stage_native_desktop(app, runner)
            self.assertEqual((app / "ShadowPlayer").read_bytes(), header)
            self.assertEqual((app / "ThirdPartyNotices" / linux_build.NATIVE_NOTICE_NAME).read_bytes(),
                             notice.read_bytes())

    def test_tar_records_all_three_launchers_as_executable(self):
        import tarfile
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            app = root / "app"
            app.mkdir()
            names = ("ShadowPlayer", "ShadowPlayerEngine", "ShadowPlayerPractice")
            for name in names:
                (app / name).write_bytes(b"synthetic")
            archive = root / "payload.tar.gz"
            linux_build._write_tarball(app, archive)
            with tarfile.open(archive, "r:gz") as payload:
                for name in names:
                    self.assertEqual(payload.getmember("ShadowPlayer/" + name).mode, 0o755)


class VideoToolsPayloadTests(unittest.TestCase):
    """Keep video tools mandatory in both Linux package formats."""

    def test_staging_rejects_missing_or_invalid_tools(self):
        with (patch.object(linux_build.video_tools, "stage_video_tools",
                           side_effect=linux_build.video_tools.VideoToolsError("invalid_video_tools")) as stage,
              self.assertRaises(linux_build.LinuxBuildError)):
            linux_build._stage_video_tools(Path("payload"), Path("runner"))
        stage.assert_called_once_with(Path("payload"), Path("runner"), platform="linux")

    @unittest.skipIf(os.name != "posix", "POSIX payload modes are required")
    def test_payload_verifies_video_tools_before_packaging(self):
        with tempfile.TemporaryDirectory() as raw:
            app = Path(raw) / "payload"
            app.mkdir()
            commit = "a" * 40
            for name in ("ShadowPlayer", "ShadowPlayerEngine", "ShadowPlayerPractice", "LICENSE",
                         "ThirdPartyNotices/README.txt", "ThirdPartyNotices/shadowplayer-native-notices.txt",
                         "_internal/shadowplayer_worker/assets/shadowplayer-app-icon.png",
                         "_internal/shadowplayer_worker/assets/build-commit.txt",
                         "_internal/Xlib/__init__.py", "_internal/libpython3.14.so",
                         "VideoTools/ffmpeg", "VideoTools/ffprobe"):
                path = app / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((commit + "\n").encode() if name.endswith("build-commit.txt") else b"fixture")
                path.chmod(0o755 if name in ("ShadowPlayer", "ShadowPlayerEngine", "ShadowPlayerPractice") else 0o644)
            with (patch.object(linux_build.video_tools, "verify_video_tools",
                               side_effect=linux_build.video_tools.VideoToolsError("invalid_video_tools")) as verify,
                  self.assertRaises(linux_build.LinuxBuildError)):
                linux_build._validate_payload(app, commit)
            verify.assert_called_once_with(app, platform="linux")

    def test_tar_preserves_video_executable_modes(self):
        import tarfile
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            app = root / "payload"
            tools = app / "VideoTools"
            tools.mkdir(parents=True)
            for name in ("ffmpeg", "ffprobe", "build-info.json"):
                (tools / name).write_bytes(b"fixture")
            archive = root / "payload.tar.gz"
            linux_build._write_tarball(app, archive)
            with tarfile.open(archive, "r:gz") as payload:
                for name in ("ffmpeg", "ffprobe"):
                    self.assertEqual(payload.getmember("ShadowPlayer/VideoTools/" + name).mode, 0o755)
                self.assertEqual(payload.getmember("ShadowPlayer/VideoTools/build-info.json").mode, 0o644)


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_DualFix07_SC04
# Signature: OpenAI-Codex_Snapshot102_SC04
# Signature: OpenAI-Codex_SourceCode04_Snap110Linux01

# Signature: OpenAI-Codex_LinuxPack
# OpenAI-Codex_VideoPackLinux
