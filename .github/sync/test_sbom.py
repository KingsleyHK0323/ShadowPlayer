"""Hosted source-input CycloneDX contract tests."""
# Signature: OpenAI-Codex_SourceCode03

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from sbom import SbomError, _linux_wheels, build_bom, render_bom, write_bom


SOURCE_ROOT = Path(__file__).resolve().parents[2]
FIXED_TIME = "2026-12-22T00:00:00Z"
EXPECTED_PYTHON = {
    "setuptools": ("82.0.1", "a59e362652f08dcd477c78bb6e7bd9d80a7995bc73ce773050228a348ce2e5bb"),
    "altgraph": ("0.17.5", "f3a22400bce1b0c701683820ac4f3b159cd301acab067c51c653e06961600597"),
    "pefile": ("2023.2.7", "da185cd2af68c08a6cd4481f7325ed600a88f6a813bad9dea07ab3ef73d8d8d6"),
    "pywin32-ctypes": ("0.2.3", "8a1513379d709975552d202d942d9837758905c8d01eb82b8bcc30918929e7b8"),
    "pyinstaller-hooks-contrib": ("2026.9", "fb3e67dd64122561724c48ad0366ac9e8c16e638b63bf7d85de03bf3fdbf06c3"),
    "packaging": ("26.0", "b36f1fef9334a5588b4166f8bcd26a14e521f2b55e6b9de3aaa80d3ff7a37529"),
    "pillow": ("13.0.0", "f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a"),
    "pyinstaller": ("6.22.3", "500bd58c7bf7e584a8435adccbd763a0b918d5c12b08d74ff50fd79b2915458b"),
}


TEST_LINUX_WHEELS = (
    ("altgraph", "altgraph", "0.17.5", "altgraph-0.17.5-py2.py3-none-any.whl",
     "f3a22400bce1b0c701683820ac4f3b159cd301acab067c51c653e06961600597"),
    ("packaging", "packaging", "26.0", "packaging-26.0-py3-none-any.whl",
     "b36f1fef9334a5588b4166f8bcd26a14e521f2b55e6b9de3aaa80d3ff7a37529"),
    ("Pillow", "Pillow", "13.0.0",
     "pillow-13.0.0-cp314-cp314-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
     "e91c2b1cbeae768c98752e67e717e283d68dae45717b41f2d91eaee648e37b7d"),
    ("PyInstaller", "PyInstaller", "6.22.3",
     "pyinstaller-6.22.3-py3-none-manylinux2014_x86_64.whl",
     "451a4ae14b719365bf1a2f0a99dae7b3463060061c3a394c70d5264cfb439528"),
    ("pyinstaller-hooks-contrib", "pyinstaller-hooks-contrib", "2026.9",
     "pyinstaller_hooks_contrib-2026.9-py3-none-any.whl",
     "fb3e67dd64122561724c48ad0366ac9e8c16e638b63bf7d85de03bf3fdbf06c3"),
    ("python-xlib", "python-xlib", "0.33",
     "python_xlib-0.33-py2.py3-none-any.whl",
     "c3534038d42e0df2f1392a1b30a15a4ff5fdc2b86cfa94f072bf11b10a164398"),
    ("setuptools", "setuptools", "82.0.1", "setuptools-82.0.1-py3-none-any.whl",
     "a59e362652f08dcd477c78bb6e7bd9d80a7995bc73ce773050228a348ce2e5bb"),
    ("six", "six", "1.17.0", "six-1.17.0-py2.py3-none-any.whl",
     "4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274"),
)


def _write_fixture(root: Path, requirements: str, project: str, *, pil_source: str = "from PIL import Image\n") -> None:
    (root / ".git").mkdir(parents=True, exist_ok=True)
    (root / ".git" / "HEAD").write_text("1" * 40 + "\n", encoding="utf-8")
    lock = root / "packaging" / "windows" / "beta" / "requirements-build.txt"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(requirements, encoding="utf-8")
    linux = root / "packaging" / "linux" / "dependencies.py"
    linux.parent.mkdir(parents=True, exist_ok=True)
    linux.write_text(f"PINNED_WHEELS = {TEST_LINUX_WHEELS!r}\n", encoding="utf-8")
    project_path = root / "src" / "dotnet" / "ShadowPlayer.Host" / "ShadowPlayer.Host.csproj"
    project_path.parent.mkdir(parents=True, exist_ok=True)
    project_path.write_text(project, encoding="utf-8")
    python_path = root / "src" / "python" / "shadowplayer_worker" / "sample.py"
    python_path.parent.mkdir(parents=True, exist_ok=True)
    python_path.write_text(pil_source, encoding="utf-8")


def _requirement(name: str = "demo", version: str = "1.0.0", digest: str = "a" * 64) -> str:
    return f"{name}=={version} --hash=sha256:{digest}\n"


def _project(package_refs: str = "") -> str:
    return (
        '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>'
        '<TargetFramework>net10.0</TargetFramework></PropertyGroup>'
        + package_refs
        + "</Project>"
    )


class SbomContractTests(unittest.TestCase):
    def test_current_source_has_eight_locked_inputs_net10_and_runtime_pillow(self) -> None:
        bom = build_bom(SOURCE_ROOT, timestamp=FIXED_TIME)
        self.assertEqual(bom["specVersion"], "1.6")
        self.assertEqual(bom["bomFormat"], "CycloneDX")
        python = {item["purl"]: item for item in bom["components"]
                  if item.get("purl", "").startswith("pkg:pypi/")}
        self.assertEqual(len(python), len({item["bom-ref"] for item in python.values()}))
        for name, (version, digest) in EXPECTED_PYTHON.items():
            component = python[f"pkg:pypi/{name}@{version}"]
            records = [json.loads(prop["value"]) for prop in component["properties"]
                       if prop["name"] == "shadowplayer:wheel-evidence"]
            self.assertIn(("windows-build", digest),
                          {(record["platform"], record["sha256"]) for record in records})
        for name, _distribution, version, filename, digest in TEST_LINUX_WHEELS:
            key = re.sub(r"[-_.]+", "-", name).lower()
            component = python[f"pkg:pypi/{key}@{version}"]
            records = [json.loads(prop["value"]) for prop in component["properties"]
                       if prop["name"] == "shadowplayer:wheel-evidence"]
            self.assertIn({"platform": "linux-x86_64-build", "source": "packaging/linux/dependencies.py",
                           "filename": filename, "sha256": digest}, records)
            self.assertIn(digest, {value["content"] for value in component["hashes"]})
        projects = [item for item in bom["components"] if item["name"] == "ShadowPlayer.Host"]
        self.assertEqual(len(projects), 1)
        properties = projects[0]["properties"]
        self.assertEqual(
            next(value["value"] for value in properties if value["name"] == "shadowplayer:target-frameworks"),
            "net10.0",
        )
        self.assertEqual(
            next(value["value"] for value in properties if value["name"] == "shadowplayer:package-reference-count"),
            "0",
        )
        pillow = next(item for item in bom["components"] if item["name"].lower() == "pillow")
        self.assertTrue(any(value["name"] == "shadowplayer:runtime-source-evidence" for value in pillow["properties"]))
        rendered = render_bom(bom).decode("utf-8")
        self.assertNotIn('"licenses"', rendered)
        self.assertNotIn(str(SOURCE_ROOT), rendered)
        self.assertIn("Not established by this source inventory.", rendered)

    def test_linux_declaration_is_required_and_strict(self) -> None:
        valid = f"PINNED_WHEELS = {TEST_LINUX_WHEELS!r}\n"
        invalid = (
            "",
            "PINNED_WHEELS = tuple()\n",
            valid + valid,
            valid + "PINNED_WHEELS += ()\n",
            valid.replace("f3a22400", "not-a-hash", 1),
            valid.replace("altgraph-0.17.5-py2.py3-none-any.whl", "altgraph-0.17.5-py3-none-win_amd64.whl", 1),
            f"PINNED_WHEELS = {TEST_LINUX_WHEELS[:-1]!r}\n",
            f"PINNED_WHEELS = {(*TEST_LINUX_WHEELS, TEST_LINUX_WHEELS[0])!r}\n",
            "PINNED_WHEELS = __import__('os').getcwd()\n",
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_fixture(root, _requirement(), _project())
            declaration = root / "packaging" / "linux" / "dependencies.py"
            with self.assertRaises(SbomError):
                _linux_wheels(declaration.with_name("missing.py"))
            for text in invalid:
                with self.subTest(text=text[:40]):
                    declaration.write_text(text, encoding="utf-8")
                    with self.assertRaises(SbomError):
                        build_bom(root, timestamp=FIXED_TIME)

    def test_platform_hashes_share_one_ref_and_keep_their_sources(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_fixture(root, _requirement("Pillow", "13.0.0", "b" * 64), _project())
            bom = build_bom(root, timestamp=FIXED_TIME)
            matches = [item for item in bom["components"] if item.get("purl") == "pkg:pypi/pillow@13.0.0"]
            self.assertEqual(len(matches), 1)
            component = matches[0]
            records = [json.loads(prop["value"]) for prop in component["properties"]
                       if prop["name"] == "shadowplayer:wheel-evidence"]
            self.assertEqual({record["platform"] for record in records},
                             {"windows-build", "linux-x86_64-build"})
            self.assertEqual({record["sha256"] for record in records},
                             {value["content"] for value in component["hashes"]})
            self.assertEqual(bom["dependencies"][0]["dependsOn"].count(component["bom-ref"]), 1)

    def test_different_platform_versions_remain_distinct(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_fixture(root, _requirement("Pillow", "12.0.0", "b" * 64), _project())
            bom = build_bom(root, timestamp=FIXED_TIME)
            refs = [item["bom-ref"] for item in bom["components"]
                    if item.get("purl", "").startswith("pkg:pypi/pillow@")]
            self.assertEqual(set(refs), {"pkg:pypi/pillow@12.0.0", "pkg:pypi/pillow@13.0.0"})
            self.assertEqual(len(refs), 2)

    def test_fixed_timestamp_produces_stable_serial_and_bytes(self) -> None:
        first = render_bom(build_bom(SOURCE_ROOT, timestamp=FIXED_TIME))
        second = render_bom(build_bom(SOURCE_ROOT, timestamp=FIXED_TIME))
        self.assertEqual(first, second)

    def test_changed_build_version_and_hash_are_reflected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_fixture(root, _requirement("Example.Package", "1.1.0", "b" * 64), _project())
            bom = build_bom(root, timestamp=FIXED_TIME)
            package = next(item for item in bom["components"] if item["name"] == "Example.Package")
            self.assertEqual(package["version"], "1.1.0")
            self.assertEqual(package["hashes"][0]["content"], "b" * 64)

    def test_missing_build_lock_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".git").mkdir()
            (root / ".git" / "HEAD").write_text("1" * 40, encoding="utf-8")
            with self.assertRaises(SbomError) as caught:
                build_bom(root, timestamp=FIXED_TIME)
            self.assertEqual(caught.exception.code, "input_unavailable")

    def test_duplicate_requirement_is_rejected_without_echoing_input(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lock = _requirement("same_name") + _requirement("same-name", "2.0.0", "c" * 64)
            _write_fixture(root, lock, _project())
            with self.assertRaises(SbomError) as caught:
                build_bom(root, timestamp=FIXED_TIME)
            self.assertEqual(caught.exception.code, "requirement_duplicate")
            self.assertNotIn("same_name", str(caught.exception))

    def test_malicious_requirement_text_is_rejected_safely(self) -> None:
        marker = "do-not-echo-private-path"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _write_fixture(root, f"demo==1.0.0 {marker}\n", _project())
            with self.assertRaises(SbomError) as caught:
                build_bom(root, timestamp=FIXED_TIME)
            self.assertEqual(caught.exception.code, "requirement_declaration_invalid")
            self.assertNotIn(marker, str(caught.exception))

    def test_explicit_dotnet_package_reference_is_included(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reference = '<ItemGroup><PackageReference Include="Example.NuGet" Version="2.4.1" /></ItemGroup>'
            _write_fixture(root, _requirement(), _project(reference))
            bom = build_bom(root, timestamp=FIXED_TIME)
            package = next(item for item in bom["components"] if item["name"] == "Example.NuGet")
            self.assertEqual(package["version"], "2.4.1")
            self.assertEqual(package["purl"], "pkg:nuget/Example.NuGet@2.4.1")
            project = next(item for item in bom["components"] if item["name"] == "ShadowPlayer.Host")
            self.assertEqual(
                next(value["value"] for value in project["properties"] if value["name"] == "shadowplayer:package-reference-count"),
                "1",
            )

    def test_nuget_identity_casefolds_across_projects_while_purl_preserves_display_case(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reference = '<ItemGroup><PackageReference Include="Example.NuGet" Version="2.4.1" /></ItemGroup>'
            _write_fixture(root, _requirement(), _project(reference))
            second_project = root / "src" / "dotnet" / "ShadowPlayer.Tool" / "ShadowPlayer.Tool.csproj"
            second_project.parent.mkdir(parents=True)
            second_project.write_text(
                _project('<ItemGroup><PackageReference Include="example.nuget" Version="2.4.1" /></ItemGroup>'),
                encoding="utf-8",
            )
            bom = build_bom(root, timestamp=FIXED_TIME)

            packages = [item for item in bom["components"] if item.get("purl", "").startswith("pkg:nuget/")]
            self.assertEqual(len(packages), 1)
            package = packages[0]
            self.assertEqual(package["name"], "Example.NuGet")
            self.assertEqual(package["purl"], "pkg:nuget/Example.NuGet@2.4.1")
            evidence = sorted(
                value["value"] for value in package["properties"]
                if value["name"] == "shadowplayer:evidence-source"
            )
            self.assertEqual(
                evidence,
                [
                    "src/dotnet/ShadowPlayer.Host/ShadowPlayer.Host.csproj",
                    "src/dotnet/ShadowPlayer.Tool/ShadowPlayer.Tool.csproj",
                ],
            )

            dependencies = {item["ref"]: item["dependsOn"] for item in bom["dependencies"]}
            self.assertEqual(
                dependencies["urn:shadowplayer:dotnet-project:ShadowPlayer.Host"],
                [package["bom-ref"]],
            )
            self.assertEqual(
                dependencies["urn:shadowplayer:dotnet-project:ShadowPlayer.Tool"],
                [package["bom-ref"]],
            )

    def test_conflicting_dotnet_versions_in_one_project_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            references = (
                '<ItemGroup><PackageReference Include="Example.NuGet" Version="1.0.0" />'
                '<PackageReference Include="Example.NuGet" Version="2.0.0" /></ItemGroup>'
            )
            _write_fixture(root, _requirement(), _project(references))
            with self.assertRaises(SbomError) as caught:
                build_bom(root, timestamp=FIXED_TIME)
            self.assertEqual(caught.exception.code, "dotnet_package_conflict")

    def test_unresolved_and_conditional_dotnet_references_fail_closed(self) -> None:
        cases = (
            ('<ItemGroup><PackageReference Include="Example.NuGet" /></ItemGroup>', "dotnet_package_version_unresolved"),
            ('<ItemGroup><PackageReference Include="Example.NuGet" Version="1.0.0" Condition="x" /></ItemGroup>', "dotnet_condition_unsupported"),
            ('<ItemGroup Condition="x"><PackageReference Include="Example.NuGet" Version="1.0.0" /></ItemGroup>', "dotnet_condition_unsupported"),
        )
        for references, expected in cases:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                _write_fixture(root, _requirement(), _project(references))
                with self.assertRaises(SbomError) as caught:
                    build_bom(root, timestamp=FIXED_TIME)
                self.assertEqual(caught.exception.code, expected)

    def test_unsafe_dotnet_entity_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            xml = '<!DOCTYPE Project [<!ENTITY x SYSTEM "file:///private">]><Project><PropertyGroup><TargetFramework>net10.0</TargetFramework></PropertyGroup></Project>'
            _write_fixture(root, _requirement(), xml)
            with self.assertRaises(SbomError) as caught:
                build_bom(root, timestamp=FIXED_TIME)
            self.assertEqual(caught.exception.code, "dotnet_xml_unsafe")

    def test_output_is_created_once_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "source"
            root.mkdir()
            _write_fixture(root, _requirement(), _project())
            output = Path(directory) / "out"
            output.mkdir()
            write_bom(root, output)
            destination = output / "docs" / "sbom.cdx.json"
            original = destination.read_bytes()
            with self.assertRaises(SbomError) as caught:
                write_bom(root, output)
            self.assertEqual(caught.exception.code, "output_exists")
            self.assertEqual(destination.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
# Signature: OpenAI-Codex_GitHubREPOManager02
