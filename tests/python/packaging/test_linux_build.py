"""Offline checks for the hosted Linux CPython license notice."""

from __future__ import annotations

from contextlib import redirect_stderr
import io
import importlib.util
import os
from pathlib import Path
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

    def test_verified_advisory_does_not_allow_missing_dependencies_or_failure(self):
        soname = "libtk8.6.so"
        for context in ({"stdout": ""}, {"stdout": "shlibs:Depends=\n"}, {"returncode": 2}):
            with self.subTest(context=context), self.assertRaises(linux_build.LinuxBuildError):
                self.resolve(self.warning(soname), inventory=(soname,), **context)


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_SourceCode04
