#!/usr/bin/env python3
"""Generate a source-input CycloneDX inventory without resolving dependencies."""
# Signature: OpenAI-Codex_SourceCode03

from __future__ import annotations

import ast
import datetime as dt
import json
import os
import re
import stat
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote


MAX_TEXT_BYTES = 8 * 1024 * 1024
MAX_TREE_FILES = 12000
MAX_TREE_BYTES = 64 * 1024 * 1024
MAX_BOM_BYTES = 4 * 1024 * 1024
SIGNATURE = "OpenAI-Codex_SourceCode03"
SHA_RE = re.compile(r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")
REQ_RE = re.compile(
    r"^([A-Za-z0-9][A-Za-z0-9._-]{0,127})=="
    r"([A-Za-z0-9][A-Za-z0-9.+_-]{0,127})"
    r" --hash=sha256:([0-9a-fA-F]{64})$"
)
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
TFM_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]{0,63}$")
PIL_RE = re.compile(r"(?m)^\s*(?:from\s+PIL(?:\.|\s)|import\s+PIL(?:\W|$))")
UUID_NAMESPACE = uuid.UUID("47b4753d-0f1b-5e0a-a1f4-898df39d2bf4")


class SbomError(ValueError):
    """A fixed, non-sensitive validation failure."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _reject_reparse(path: Path) -> None:
    try:
        info = os.lstat(path)
    except OSError:
        raise SbomError("input_unavailable") from None
    if stat.S_ISLNK(info.st_mode):
        raise SbomError("reparse_not_allowed")
    if getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
        raise SbomError("reparse_not_allowed")


def _check_chain(path: Path, *, required: bool) -> Path:
    absolute = Path(os.path.abspath(os.fspath(path)))
    for item in reversed([absolute, *absolute.parents]):
        if os.path.lexists(item):
            _reject_reparse(item)
        elif required:
            raise SbomError("input_unavailable")
    return absolute


def _read_bytes(path: Path, limit: int = MAX_TEXT_BYTES) -> bytes:
    _check_chain(path, required=True)
    try:
        if not path.is_file():
            raise SbomError("input_unavailable")
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
    except SbomError:
        raise
    except OSError:
        raise SbomError("input_unavailable") from None
    if len(data) > limit:
        raise SbomError("input_too_large")
    return data


def _read_text(path: Path, limit: int = MAX_TEXT_BYTES) -> str:
    try:
        return _read_bytes(path, limit).decode("utf-8")
    except UnicodeDecodeError:
        raise SbomError("input_encoding_invalid") from None


def _relative(root: Path, path: Path) -> str:
    try:
        return Path(os.path.abspath(path)).relative_to(Path(os.path.abspath(root))).as_posix()
    except ValueError:
        raise SbomError("source_path_invalid") from None


def _walk_error(_error: OSError) -> None:
    raise SbomError("source_tree_invalid") from None


def _walk(root: Path) -> list[Path]:
    _check_chain(root, required=True)
    if not root.is_dir():
        raise SbomError("source_directory_missing")
    result: list[Path] = []
    total = 0
    try:
        for current, dirs, files in os.walk(root, topdown=True, followlinks=False, onerror=_walk_error):
            current_path = Path(current)
            dirs.sort()
            files.sort()
            for name in dirs:
                item = current_path / name
                _reject_reparse(item)
                if not item.is_dir():
                    raise SbomError("source_tree_invalid")
            for name in files:
                item = current_path / name
                _reject_reparse(item)
                if not item.is_file():
                    raise SbomError("source_tree_invalid")
                result.append(item)
                total += item.stat().st_size
                if len(result) > MAX_TREE_FILES or total > MAX_TREE_BYTES:
                    raise SbomError("source_tree_too_large")
    except SbomError:
        raise
    except OSError:
        raise SbomError("source_tree_invalid") from None
    return result


def _commit(source: Path) -> str:
    git = source / ".git"
    _check_chain(git, required=True)
    if not git.is_dir():
        raise SbomError("git_metadata_unsupported")
    head = _read_text(git / "HEAD", 4096).strip()
    if SHA_RE.fullmatch(head):
        return head.lower()
    if not head.startswith("ref: "):
        raise SbomError("source_commit_unavailable")
    ref = head[5:]
    parts = ref.split("/")
    if not ref or any(part in ("", ".", "..") for part in parts):
        raise SbomError("source_commit_invalid")
    if any(not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", part) for part in parts):
        raise SbomError("source_commit_invalid")
    loose = git.joinpath(*parts)
    if os.path.lexists(loose):
        value = _read_text(loose, 4096).strip()
        if SHA_RE.fullmatch(value):
            return value.lower()
        raise SbomError("source_commit_invalid")
    packed_path = git / "packed-refs"
    if not os.path.lexists(packed_path):
        raise SbomError("source_commit_unavailable")
    for line in _read_text(packed_path).splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1] == ref and SHA_RE.fullmatch(fields[0]):
            return fields[0].lower()
    raise SbomError("source_commit_unavailable")


def _normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirements(text: str) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = REQ_RE.fullmatch(line)
        if match is None:
            raise SbomError("requirement_declaration_invalid")
        name, version, digest = match.groups()
        key = _normalise(name)
        if key in seen:
            raise SbomError("requirement_duplicate")
        seen.add(key)
        result.append({"name": name, "key": key, "version": version, "sha256": digest.lower()})
    if not result:
        raise SbomError("requirement_set_empty")
    return result


LINUX_WHEEL_NAMES = frozenset((
    "altgraph", "packaging", "pillow", "pyinstaller", "pyinstaller-hooks-contrib",
    "python-xlib", "setuptools", "six",
))
MAX_LINUX_DECLARATION_BYTES = 128 * 1024
MAX_LINUX_AST_NODES = 20000


def _linux_wheels(path: Path) -> list[dict[str, str]]:
    """Read the fixed Linux wheel declaration without importing or executing it."""
    try:
        tree = ast.parse(_read_text(path, MAX_LINUX_DECLARATION_BYTES), filename="linux-dependencies")
    except (SyntaxError, ValueError, RecursionError):
        raise SbomError("linux_wheel_declaration_invalid") from None

    nodes = []
    for node in ast.walk(tree):
        if len(nodes) >= MAX_LINUX_AST_NODES:
            raise SbomError("linux_wheel_declaration_invalid")
        nodes.append(node)
    declarations = [
        node for node in tree.body
        if isinstance(node, ast.Assign) and len(node.targets) == 1
        and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "PINNED_WHEELS"
    ]
    stores = [
        node for node in nodes if isinstance(node, ast.Name) and node.id == "PINNED_WHEELS"
        and isinstance(node.ctx, (ast.Store, ast.Del))
    ]
    other_binding = any(
        (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
         and node.name == "PINNED_WHEELS")
        or (isinstance(node, ast.arg) and node.arg == "PINNED_WHEELS")
        or (isinstance(node, ast.alias) and (node.asname or node.name.split(".")[0]) == "PINNED_WHEELS")
        for node in nodes
    )
    if (len(declarations) != 1 or len(stores) != 1
            or stores[0] is not declarations[0].targets[0] or other_binding
            or not isinstance(declarations[0].value, ast.Tuple)):
        raise SbomError("linux_wheel_declaration_invalid")

    result = []
    seen = set()
    for row in declarations[0].value.elts:
        if (not isinstance(row, ast.Tuple) or len(row.elts) != 5
                or any(not isinstance(value, ast.Constant) or type(value.value) is not str
                       for value in row.elts)):
            raise SbomError("linux_wheel_declaration_invalid")
        name, distribution, version, filename, digest = (value.value for value in row.elts)
        if (not NAME_RE.fullmatch(name) or not NAME_RE.fullmatch(distribution)
                or _normalise(name) != _normalise(distribution)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_]{0,127}", version)
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or not filename.endswith(".whl") or len(filename) > 255):
            raise SbomError("linux_wheel_declaration_invalid")
        parts = filename[:-4].split("-")
        tag = r"[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*"
        if (len(parts) != 5 or _normalise(parts[0]) != _normalise(name)
                or parts[1] != version or not all(re.fullmatch(tag, part) for part in parts[2:])):
            raise SbomError("linux_wheel_declaration_invalid")
        platforms = parts[4].split(".")
        linux_tag = r"(?:manylinux(?:[0-9]+|_[0-9]+_[0-9]+)|musllinux_[0-9]+_[0-9]+|linux)_x86_64"
        if platforms != ["any"] and not all(re.fullmatch(linux_tag, value) for value in platforms):
            raise SbomError("linux_wheel_declaration_invalid")
        key = _normalise(name)
        if key in seen:
            raise SbomError("linux_wheel_declaration_invalid")
        seen.add(key)
        result.append({"name": name, "key": key, "version": version,
                       "filename": filename, "sha256": digest})
    if seen != LINUX_WHEEL_NAMES:
        raise SbomError("linux_wheel_declaration_invalid")
    return result


def _tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _direct_text(root: ET.Element, name: str) -> str | None:
    nodes = [node for node in root.iter() if _tag(node) == name]
    if len(nodes) != 1 or nodes[0].attrib.get("Condition"):
        return None
    value = (nodes[0].text or "").strip()
    return value or None


def _parse_project(path: Path, relative: str) -> tuple[dict[str, object], list[dict[str, str]]]:
    data = _read_bytes(path)
    upper = data.upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise SbomError("dotnet_xml_unsafe")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise SbomError("dotnet_xml_invalid") from None
    if any(_tag(node) == "Import" for node in root.iter()):
        raise SbomError("dotnet_import_unsupported")
    if any("Condition" in node.attrib for node in root.iter()):
        raise SbomError("dotnet_condition_unsupported")
    name = path.stem
    if not NAME_RE.fullmatch(name):
        raise SbomError("dotnet_project_name_invalid")
    one = [node for node in root.iter() if _tag(node) == "TargetFramework"]
    many = [node for node in root.iter() if _tag(node) == "TargetFrameworks"]
    if len(one) + len(many) != 1:
        raise SbomError("dotnet_tfm_ambiguous")
    if one:
        if one[0].attrib.get("Condition"):
            raise SbomError("dotnet_tfm_invalid")
        frameworks = [(one[0].text or "").strip()]
    else:
        if many[0].attrib.get("Condition"):
            raise SbomError("dotnet_tfm_invalid")
        frameworks = [(many[0].text or "").strip().split(";")]
        frameworks = frameworks[0]
    frameworks = [value.strip() for value in frameworks if value and value.strip()]
    if not frameworks or len(set(frameworks)) != len(frameworks) or any(not TFM_RE.fullmatch(v) for v in frameworks):
        raise SbomError("dotnet_tfm_invalid")
    project_ref = "urn:shadowplayer:dotnet-project:" + name
    project: dict[str, object] = {
        "name": name,
        "relative": relative,
        "frameworks": sorted(frameworks),
        "ref": project_ref,
    }
    packages: list[dict[str, str]] = []
    local: dict[str, str] = {}
    for node in root.iter():
        if _tag(node) != "PackageReference":
            continue
        if node.attrib.get("Condition"):
            raise SbomError("dotnet_package_condition_unsupported")
        package_name = node.attrib.get("Include") or node.attrib.get("Update")
        if not package_name or not NAME_RE.fullmatch(package_name):
            raise SbomError("dotnet_package_id_invalid")
        versions = []
        if "Version" in node.attrib:
            versions.append(node.attrib["Version"].strip())
        versions.extend((child.text or "").strip() for child in list(node) if _tag(child) == "Version")
        if len(versions) != 1 or not versions[0]:
            raise SbomError("dotnet_package_version_unresolved")
        version = versions[0]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,127}", version):
            raise SbomError("dotnet_package_version_invalid")
        key = package_name.casefold()
        if key in local:
            if local[key] != version:
                raise SbomError("dotnet_package_conflict")
            continue
        local[key] = version
        packages.append({
            "name": package_name,
            "version": version,
            "project_ref": project_ref,
            "evidence": relative,
        })
    return project, packages


def _dotnet(source: Path) -> tuple[list[dict[str, object]], list[dict[str, str]]]:
    root = source / "src" / "dotnet"
    if not os.path.lexists(root):
        raise SbomError("dotnet_source_missing")
    projects: list[dict[str, object]] = []
    packages: list[dict[str, str]] = []
    for path in _walk(root):
        if path.suffix.casefold() != ".csproj":
            continue
        project, refs = _parse_project(path, _relative(source, path))
        if any(item["ref"] == project["ref"] for item in projects):
            raise SbomError("dotnet_project_duplicate")
        projects.append(project)
        packages.extend(refs)
    if not projects:
        raise SbomError("dotnet_project_missing")
    return projects, packages


def _pillow_imports(source: Path) -> list[str]:
    root = source / "src" / "python"
    if not os.path.lexists(root):
        raise SbomError("python_source_missing")
    evidence: list[str] = []
    for path in _walk(root):
        if path.suffix.casefold() != ".py":
            continue
        try:
            text = _read_bytes(path, 2 * 1024 * 1024).decode("utf-8")
        except UnicodeDecodeError:
            raise SbomError("python_source_encoding_invalid") from None
        if PIL_RE.search(text):
            evidence.append(_relative(source, path))
    return sorted(evidence)


def _prop(name: str, value: str) -> dict[str, str]:
    return {"name": name, "value": value}


def _purl(ecosystem: str, name: str, version: str | None = None) -> str:
    value = "pkg:" + ecosystem + "/" + quote(name, safe="-._~")
    return value if version is None else value + "@" + quote(version, safe="-._~")


def build_bom(source_root: str | os.PathLike[str], *, timestamp: str | None = None) -> dict[str, object]:
    source = _check_chain(Path(source_root), required=True)
    if not source.is_dir():
        raise SbomError("source_directory_missing")
    commit = _commit(source)
    lock = source / "packaging" / "windows" / "beta" / "requirements-build.txt"
    python_packages = _requirements(_read_text(lock))
    linux_packages = _linux_wheels(source / "packaging" / "linux" / "dependencies.py")
    projects, nuget = _dotnet(source)
    pillow_evidence = _pillow_imports(source)
    if not pillow_evidence:
        raise SbomError("pillow_runtime_evidence_missing")
    if timestamp is None:
        timestamp = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", timestamp):
        raise SbomError("timestamp_invalid")

    root_ref = "urn:shadowplayer:source-build"
    components: list[dict[str, object]] = []
    root_deps: list[str] = []
    project_deps: dict[str, list[str]] = {}
    wheel_groups: dict[tuple[str, str], dict[str, object]] = {}
    python_evidence = []
    for packages, platform, source_path in (
        (python_packages, "windows-build", "packaging/windows/beta/requirements-build.txt"),
        (linux_packages, "linux-x86_64-build", "packaging/linux/dependencies.py"),
    ):
        for item in packages:
            key = (item["key"], item["version"])
            group = wheel_groups.setdefault(key, {"name": item["name"], "evidence": []})
            record = {"platform": platform, "source": source_path, "sha256": item["sha256"]}
            if "filename" in item:
                record["filename"] = item["filename"]
            group["evidence"].append(record)
            python_evidence.append((*key, platform, source_path, item.get("filename", ""), item["sha256"]))

    for (key, version), group in sorted(wheel_groups.items()):
        ref = _purl("pypi", key, version)
        records = group["evidence"]
        properties = [
            _prop("shadowplayer:dependency-scope", "build"),
            _prop("shadowplayer:hash-meaning", "Declared source lock hashes; package bytes were not downloaded or reverified."),
        ]
        for source_path in sorted({record["source"] for record in records}):
            properties.append(_prop("shadowplayer:evidence-source", source_path))
        for record in records:
            properties.append(_prop("shadowplayer:wheel-evidence", json.dumps(record, sort_keys=True, separators=(",", ":"))))
        if key == "pillow":
            properties.append(_prop("shadowplayer:runtime-use", "PIL is imported by source; installer contents are not established."))
            properties.extend(_prop("shadowplayer:runtime-source-evidence", path) for path in pillow_evidence[:128])
        components.append({
            "type": "library",
            "name": group["name"],
            "version": version,
            "scope": "required",
            "bom-ref": ref,
            "purl": ref,
            "hashes": [{"alg": "SHA-256", "content": digest}
                       for digest in sorted({record["sha256"] for record in records})],
            "properties": properties,
        })
        root_deps.append(ref)

    for project in projects:
        ref = str(project["ref"])
        project_deps[ref] = []
        components.append({
            "type": "application",
            "name": project["name"],
            "bom-ref": ref,
            "properties": [
                _prop("shadowplayer:dependency-scope", "source"),
                _prop("shadowplayer:evidence-source", str(project["relative"])),
                _prop("shadowplayer:target-frameworks", ",".join(project["frameworks"])),
                _prop("shadowplayer:package-reference-count", str(sum(1 for item in nuget if item["project_ref"] == ref))),
            ],
        })
        root_deps.append(ref)

    # NuGet identity is case-insensitive, while PURL name spelling is preserved.
    nuget_components: dict[tuple[str, str], dict[str, object]] = {}
    for item in nuget:
        identity = (item["name"].casefold(), item["version"])
        if identity not in nuget_components:
            ref = _purl("nuget", item["name"], item["version"])
            nuget_components[identity] = {
                "type": "library",
                "name": item["name"],
                "version": item["version"],
                "scope": "required",
                "bom-ref": ref,
                "purl": ref,
                "properties": [
                    _prop("shadowplayer:dependency-scope", "source-project"),
                    _prop("shadowplayer:evidence-source", item["evidence"]),
                ],
            }
        else:
            ref = str(nuget_components[identity]["bom-ref"])
            evidence = _prop("shadowplayer:evidence-source", item["evidence"])
            if evidence not in nuget_components[identity]["properties"]:
                nuget_components[identity]["properties"].append(evidence)
        project_deps[item["project_ref"]].append(ref)
    components.extend(nuget_components.values())

    dependencies = [{"ref": root_ref, "dependsOn": sorted(root_deps)}]
    dependencies.extend(
        {"ref": ref, "dependsOn": sorted(set(values))}
        for ref, values in sorted(project_deps.items())
    )
    evidence = {
        "commit": commit,
        "python": sorted(python_evidence),
        "projects": sorted((str(x["name"]), tuple(x["frameworks"])) for x in projects),
        "nuget": sorted((x["name"].casefold(), x["version"], x["project_ref"]) for x in nuget),
        "pillow": pillow_evidence,
    }
    serial = str(uuid.uuid5(UUID_NAMESPACE, json.dumps(evidence, sort_keys=True)))
    return {
        "$schema": "https://cyclonedx.org/schema/bom-1.6.schema.json",
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": "urn:uuid:" + serial,
        "version": 1,
        "metadata": {
            "timestamp": timestamp,
            "component": {
                "type": "application",
                "name": "ShadowPlayer Source Build Inputs",
                "version": commit,
                "bom-ref": root_ref,
                "properties": [
                    _prop("shadowplayer:signature", SIGNATURE),
                    _prop("shadowplayer:source-commit", commit),
                    _prop("shadowplayer:inventory-scope", "source build inputs"),
                    _prop("shadowplayer:installer-content", "Not established by this source inventory."),
                    _prop("shadowplayer:license-evidence", "No license is inferred; consult the repository license and package notices."),
                ],
            },
        },
        "components": sorted(components, key=lambda item: str(item["bom-ref"])),
        "dependencies": dependencies,
    }


def render_bom(bom: dict[str, object]) -> bytes:
    try:
        data = (json.dumps(bom, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError):
        raise SbomError("bom_serialization_failed") from None
    if len(data) > MAX_BOM_BYTES:
        raise SbomError("bom_too_large")
    return data


def _ensure_directory(path: Path) -> None:
    absolute = Path(os.path.abspath(os.fspath(path)))
    _check_chain(absolute, required=False)
    if os.path.lexists(absolute):
        _reject_reparse(absolute)
        if not absolute.is_dir():
            raise SbomError("output_directory_invalid")
        return
    _ensure_directory(absolute.parent)
    try:
        os.mkdir(absolute)
    except FileExistsError:
        pass
    except OSError:
        raise SbomError("output_directory_create_failed") from None
    _reject_reparse(absolute)
    if not absolute.is_dir():
        raise SbomError("output_directory_invalid")


def write_bom(source_root: str | os.PathLike[str], out_root: str | os.PathLike[str]) -> None:
    payload = render_bom(build_bom(source_root))
    out = _check_chain(Path(out_root), required=True)
    if not out.is_dir():
        raise SbomError("output_directory_invalid")
    docs = out / "docs"
    _ensure_directory(docs)
    destination = docs / "sbom.cdx.json"
    _check_chain(destination, required=False)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    try:
        descriptor = os.open(destination, flags, 0o600)
    except FileExistsError:
        raise SbomError("output_exists") from None
    except OSError:
        raise SbomError("output_create_failed") from None
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        raise SbomError("output_write_failed") from None
    if _read_bytes(destination, MAX_BOM_BYTES) != payload:
        raise SbomError("output_verification_failed")


def _arguments(argv: list[str]) -> tuple[str, str] | None:
    if argv == ["--help"]:
        return None
    if len(argv) != 4:
        raise SbomError("arguments_invalid")
    values: dict[str, str] = {}
    for index in (0, 2):
        key, value = argv[index], argv[index + 1]
        if key not in ("--source", "--out") or key in values or not value:
            raise SbomError("arguments_invalid")
        values[key] = value
    if set(values) != {"--source", "--out"}:
        raise SbomError("arguments_invalid")
    return values["--source"], values["--out"]


def main(argv: list[str] | None = None) -> int:
    try:
        parsed = _arguments(list(sys.argv[1:] if argv is None else argv))
        if parsed is None:
            sys.stdout.write("Usage: python3 -B .github/sync/sbom.py --source SOURCE_ROOT --out OUT\n")
            return 0
        write_bom(parsed[0], parsed[1])
        sys.stdout.write("SBOM_GENERATED\n")
        return 0
    except SbomError as error:
        sys.stderr.write("SBOM_ERROR " + error.code + "\n")
        return 2
    except OSError:
        sys.stderr.write("SBOM_ERROR io_failure\n")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
# Signature: OpenAI-Codex_GitHubREPOManager02
