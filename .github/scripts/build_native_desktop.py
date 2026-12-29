# Authored by: OpenAI-Codex_PackageCI
# Modified by: OpenAI-Codex_GitHubREPOManager02
"""Build the locked native desktop package on a public GitHub-hosted runner."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

REPOSITORY = "KingsleyHK0323/ShadowPlayer"
CRATES_IO = "registry+https://github.com/rust-lang/crates.io-index"
SLINT_LICENSE = "LicenseRef-Slint-Royalty-free-2.0"
# OpenAI-Codex_GitHubREPOManager02
NOTICE_PINS = {
    "clipboard-win@5.5.1": {
        "repository": "https://github.com/DoumanAsh/clipboard-win",
        "url": "https://github.com/DoumanAsh/clipboard-win/blob/f5c82a7986ab40b61fc11969cdc10a243e73c175/LICENSE",
        "size": 1338,
        "sha256": "c9bff75738922193e67fa726fa225535870d2aa1059f91452c411736284ad566",
        "spdx": "BSL-1.0",
        "crate_sha256": "6972a9d60fcd316c19fb3fd476a164a844692b6941f705552e4787a66217f44c",
    },
    "nom@7.1.3": {
        "repository": "https://github.com/Geal/nom",
        "url": "https://github.com/rust-bakery/nom/blob/869f8972a4383b13cf89574fda28cb7dbfd56517/LICENSE",
        "size": 1065,
        "sha256": "4dbda04344456f09a7a588140455413a9ac59b6b26a1ef7cdf9c800c012d87f0",
        "spdx": "MIT",
        "crate_sha256": "d273983c5a657a70a3e8f2a01329822f3b8c8172b73826411a55751e404a0a4a",
    },
}
LICENSE_NAMES = re.compile(r"^(?:LICENSE|LICENCE|COPYING|COPYRIGHT|NOTICE)(?:[._-].*)?$", re.I)
PUBLIC_URL = re.compile(r"""https?://[^\s<>"']+""", re.I)
PRIVATE_TEXT = re.compile(
    r"(?i)(?:file://|(?<![A-Za-z0-9_])[a-z]:[\\/]"
    r"|\\\\[^\\/\s]+[\\/][^\\/\s]+|(?<!:)//[^\\/\s]+/[^\\/\s]+"
    r"|/(?:home|users|root|runner|github/workspace|tmp|opt|var|mnt)/"
    r"|~(?:[A-Za-z0-9_.-]+)?[\\/]|%USERPROFILE%|%HOMEPATH%|\$\{?HOME\}?"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"
)


def contains_private_text(text: str) -> bool:
    """Exclude public web URLs before checking for local paths and credentials."""
    def mask_url(match: re.Match) -> str:
        try:
            url = urlsplit(match.group(0))
            if "\\" in match.group(0):
                return "file://"
            host = url.hostname or ""
            if not host or url.username is not None or url.password is not None:
                return "file://"
            if host.lower() in ("localhost",) or host.lower().endswith((".localhost", ".local")):
                return "file://"
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                pass
            else:
                if not address.is_global:
                    return "file://"
            return "PUBLIC_URL"
        except ValueError:
            return "file://"

    return PRIVATE_TEXT.search(PUBLIC_URL.sub(mask_url, text)) is not None



class ContractError(ValueError):
    """A fixed, path-free contract error."""


class NoticeErrors(ContractError):
    def __init__(self, errors: list[str], count: int):
        super().__init__("Dependency notice validation failed")
        self.errors = errors[:32]
        self.count = count


def package_label(package: dict) -> str:
    name, version = package.get("name"), package.get("version")
    if (isinstance(name, str) and isinstance(version, str)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name)
            and re.fullmatch(r"[A-Za-z0-9.+-]{1,64}", version)):
        return f"{name}@{version}"
    return "unknown-package"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


# OpenAI-Codex_BuildStageW: report only exact, approved build stages.
CARGO_BUILD_STAGES = (
    (("cargo", "build", "--release", "--locked", "--offline"), "cargo-build-desktop"),
    (("cargo", "build", "--offline", "--release", "--locked", "--example", "first_journey"),
     "cargo-build-first-journey"),
    (("cargo", "build", "--release", "--locked", "--offline", "--example", "video_decode_qa"),
     "cargo-build-video-decode-qa"),
)


def failure_stage(args: list[str]) -> str:
    for command, stage in CARGO_BUILD_STAGES:
        if args == list(command):
            return stage
    return "subprocess"

def run(args: list[str], cwd: Path, env: dict[str, str]) -> str:
    result = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="strict", check=False)
    require(result.returncode == 0, f"{failure_stage(args)} failed")
    return result.stdout.strip()


def regular(path: Path) -> Path:
    require(path.is_file() and not path.is_symlink(), "Expected a regular file")
    return path


def contained(path: Path, root: Path) -> Path:
    resolved = path.resolve(strict=True)
    require(resolved.is_relative_to(root.resolve(strict=True)), "Path outside permitted root")
    require(not path.is_symlink(), "Linked paths are not permitted")
    return resolved


def lock_packages(lock: dict) -> dict[tuple[str, str], str]:
    packages = {}
    local = 0
    for package in lock["package"]:
        try:
            key = (package["name"], package["version"])
            source = package.get("source")
            if source is None:
                require(key == ("shadowplayer-desktop", "1.1.1") and "checksum" not in package,
                        "Unexpected local package")
                local += 1
            else:
                checksum = package.get("checksum", "")
                require(source == CRATES_IO and re.fullmatch(r"[0-9a-f]{64}", checksum) is not None,
                        "Only checksummed crates.io packages are permitted")
                require(key not in packages, "Duplicate locked package")
                packages[key] = checksum
        except ContractError as error:
            raise ContractError(f"{package_label(package)}: {error}") from None
    require(local == 1 and bool(packages), "Invalid lockfile package list")
    return packages


def safe_license_text(path: Path, package_root: Path) -> str:
    contained(path, package_root)
    regular(path)
    require(path.suffix.lower() not in (".html", ".htm"), "HTML license files are not accepted")
    require(path.stat().st_size <= 1024 * 1024, "License text exceeds size limit")
    text = path.read_text(encoding="utf-8")
    require(bool(text.strip()) and not contains_private_text(text), "Unsafe license text")
    return text


def license_files(package: dict, registry_root: Path) -> list[tuple[str, str]]:
    manifest = contained(regular(Path(package["manifest_path"])), registry_root)
    root = manifest.parent
    paths = set()
    html_found = False
    declared = package.get("license_file")
    if declared:
        path = Path(declared)
        if not path.is_absolute():
            path = root / path
        paths.add(contained(path, root))
    for directory in (root, root / "LICENSES", root / "licenses"):
        if not directory.exists():
            continue
        contained(directory, root)
        require(directory.is_dir(), "Invalid license directory")
        for path in directory.iterdir():
            if not path.is_file():
                continue
            if LICENSE_NAMES.fullmatch(path.name) or (
                    directory != root and path.suffix.lower() in (".txt", ".md", ".rst", ".terms", ".html", ".htm")):
                if path.suffix.lower() in (".html", ".htm"):
                    html_found = True
                else:
                    paths.add(contained(path, root))
    require(not html_found or bool(paths), "Only HTML license evidence is available")
    return [(path.name, safe_license_text(path, root)) for path in sorted(paths)]


def target_triple(platform: str, rustc_verbose: str) -> str:
    """Require the native host triple used by the hosted package job."""
    expected = {"win32": "x86_64-pc-windows-msvc", "linux": "x86_64-unknown-linux-gnu"}
    require(platform in expected, "Unsupported metadata platform")
    hosts = re.findall(r"^host: ([^\r\n]+)$", rustc_verbose, re.MULTILINE)
    require(hosts == [expected[platform]], "Unexpected Rust host triple")
    return expected[platform]


def reachable_packages(metadata: dict, locked: dict) -> tuple[dict, list]:
    """Validate the full package table and walk the platform-filtered resolve graph."""
    packages, keys, local = {}, set(), []
    for package in metadata["packages"]:
        identity = package["id"]
        key = (package["name"], package["version"])
        require(isinstance(identity, str) and bool(identity) and identity not in packages,
                "Invalid or duplicate metadata ID")
        require(key not in keys, "Duplicate metadata package")
        keys.add(key)
        if package["source"] is None:
            require(key == ("shadowplayer-desktop", "1.1.1"), "Unexpected local metadata package")
            local.append(identity)
        else:
            require(package["source"] == CRATES_IO and key in locked,
                    "Metadata differs from lockfile")
        packages[identity] = package
    resolve = metadata["resolve"]
    require(isinstance(resolve, dict) and len(local) == 1 and resolve.get("root") == local[0],
            "Invalid metadata root")
    nodes = {}
    for node in resolve["nodes"]:
        identity, dependencies = node["id"], node["dependencies"]
        require(identity in packages and identity not in nodes and isinstance(dependencies, list),
                "Invalid or duplicate resolve node")
        require(all(isinstance(dep, str) for dep in dependencies), "Invalid dependency ID")
        nodes[identity] = dependencies
    require(bool(nodes) and local[0] in nodes, "Empty resolve graph or missing root")
    require(all(dep in nodes for dependencies in nodes.values() for dep in dependencies),
            "Missing resolve dependency")
    visited, pending = set(), [local[0]]
    while pending:
        identity = pending.pop()
        if identity not in visited:
            visited.add(identity)
            pending.extend(nodes[identity])
    return packages, [packages[identity] for identity in visited]


def platform_packages(full: dict, filtered: dict, locked: dict) -> tuple[dict, list]:
    """Check both tables and select only packages reachable on the hosted platform."""
    full_packages, _ = reachable_packages(full, locked)
    platform_table, reachable = reachable_packages(filtered, locked)
    for identity, package in platform_table.items():
        original = full_packages.get(identity)
        require(original is not None and all(package[field] == original[field]
                for field in ("id", "name", "version", "source")), "Platform metadata identity mismatch")
    return full_packages, [full_packages[package["id"]] for package in reachable]


def unique_json_object(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate notice evidence key")
        result[key] = value
    return result


def validate_notice_evidence(document: dict, packages: dict, locked: dict) -> dict:
    """Verify both pinned upstream texts even when a package is not reachable."""
    require(isinstance(document, dict) and set(document) == {"schema", "modifiedBy", "texts"}
            and type(document["schema"]) is int and document["schema"] == 1
            and document["modifiedBy"] == "OpenAI-Codex_native111_notice_evidence",
            "Invalid notice evidence schema")
    texts = document["texts"]
    require(isinstance(texts, dict) and set(texts) == set(NOTICE_PINS),
            "Invalid notice evidence entries")
    by_key = {(p["name"], p["version"]): p for p in packages.values()}
    for label, pin in NOTICE_PINS.items():
        key = tuple(label.rsplit("@", 1))
        package = by_key.get(key)
        require(package is not None and package["source"] == CRATES_IO
                and package.get("license") == pin["spdx"]
                and locked.get(key) == pin["crate_sha256"], "Notice package identity mismatch")
        repository = (package.get("repository") or "").rstrip("/").removesuffix(".git")
        require(repository == pin["repository"],
                "Notice repository mismatch")
        text = texts[label]
        require(isinstance(text, str), "Invalid notice text")
        encoded = text.encode("utf-8", errors="strict")
        require(len(encoded) == pin["size"] and hashlib.sha256(encoded).hexdigest() == pin["sha256"]
                and not contains_private_text(text), "Notice text hash or size mismatch")
    return texts


def load_notice_evidence(root: Path, packages: dict, locked: dict) -> dict:
    path = root / ".github/desktop/upstream-notices.json"
    info = probe_stat(path, single_link=True)
    contained(regular(path), root / ".github/desktop")
    require(info.st_size <= 32768, "Notice evidence exceeds size limit")
    document = json.loads(path.read_bytes().decode("utf-8", errors="strict"),
                          object_pairs_hook=unique_json_object)
    return validate_notice_evidence(document, packages, locked)


NOM_EXAMPLES = frozenset(("custom_error", "json", "json_iterator", "iterator", "s_expression", "string"))


def validate_package_targets(package: dict, source_root: Path, locked: dict) -> None:
    """Validate target paths, allowing only the six pinned, absent nom examples."""
    manifest = contained(regular(Path(package["manifest_path"])), source_root)
    root = manifest.parent
    key = (package["name"], package["version"])
    targets = package["targets"]
    require(isinstance(targets, list) and bool(targets), "Missing package targets")
    kinds = {"lib", "rlib", "dylib", "cdylib", "staticlib", "proc-macro", "bin",
             "custom-build", "example", "test", "bench"}
    for target in targets:
        kind = target["kind"]
        require(isinstance(kind, list) and bool(kind) and all(k in kinds for k in kind),
                "Unknown package target kind")
        path = Path(target["src_path"])
        require(path.is_absolute() and ".." not in path.parts
                and path.resolve(strict=False) == path.absolute()
                and path.is_relative_to(root), "Invalid package target path")
        for part in (path, *path.parents):
            if part == root:
                break
            if part.exists() or part.is_symlink():
                info = part.lstat()
                require(not (getattr(info, "st_file_attributes", 0) &
                            getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
                        and not stat.S_ISLNK(info.st_mode), "Linked package target")
        name = target.get("name")
        absent_nom_example = (key == ("nom", "7.1.3") and package["source"] == CRATES_IO
                              and locked.get(key) == NOTICE_PINS["nom@7.1.3"]["crate_sha256"]
                              and kind == ["example"] and name in NOM_EXAMPLES
                              and path == root / "examples" / (name + ".rs"))
        if not path.exists() and absent_nom_example:
            continue
        require(path.is_file(), "Missing or invalid package target")
        contained(regular(path), root)


def pinned_local_license(package: dict, registry_root: Path, label: str) -> list[tuple[str, str]]:
    """Check any bundled license files and the exact local nom LICENSE."""
    root = contained(regular(Path(package["manifest_path"])), registry_root).parent
    pin = NOTICE_PINS[label]
    local = root / "LICENSE"
    if label == "nom@7.1.3" or local.exists() or local.is_symlink():
        contained(regular(local), root)
        data = local.read_bytes()
        data.decode("utf-8", errors="strict")
        require(len(data) == pin["size"] and hashlib.sha256(data).hexdigest() == pin["sha256"],
                "Local pinned license mismatch")
    return license_files(package, registry_root)


# OpenAI-Codex_NoticeFormatM
def canonical_notice_text(text: str) -> str:
    """Normalize output whitespace only after upstream evidence is verified."""
    require(isinstance(text, str) and "\0" not in text, "Invalid notice text")
    text.encode("utf-8", errors="strict")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip(" \t") for line in text.split("\n"))
    return text.rstrip("\n") + "\n"


def notices(packages: list, locked: dict[tuple[str, str], str], registry_root: Path,
            desktop: Path, evidence: dict) -> str:
    sections = [
        "ShadowPlayer native desktop — third-party technical notices",
        "Slint is developed by SixtyFPS GmbH and contributors.",
        f"Selected Slint licensing reference: {SLINT_LICENSE}",
        "This inventory records dependency metadata and bundled license texts.",
    ]
    seen = set()
    shared = set()
    needs_shared = set()
    slint = False
    errors = []
    error_count = 0
    for package in sorted(packages, key=lambda p: (p["name"], p["version"])):
        try:
            source_root = desktop if package["source"] is None else registry_root
            validate_package_targets(package, source_root, locked)
            key = (package["name"], package["version"])
            require(key not in seen, "Duplicate metadata package")
            seen.add(key)
            if package["source"] is None:
                require(key == ("shadowplayer-desktop", "1.1.1"), "Unexpected local metadata package")
                continue
            require(package["source"] == CRATES_IO and key in locked, "Metadata differs from lockfile")
            require(re.fullmatch(r"[A-Za-z0-9_-]+", key[0]) is not None and
                    re.fullmatch(r"[A-Za-z0-9.+-]+", key[1]) is not None, "Invalid package identity")
            license_id = package.get("license") or ""
            require(bool(license_id) or bool(package.get("license_file")), "Missing license metadata")
            require(re.fullmatch(r"[A-Za-z0-9 .()+/-]*", license_id) is not None,
                    "Invalid license expression")
            if key[0] == "slint":
                require(SLINT_LICENSE in license_id, "Slint license reference is missing")
                slint = True
            label = package_label(package)
            files = (pinned_local_license(package, registry_root, label) if label in NOTICE_PINS
                     else license_files(package, registry_root))
            if not files and label not in NOTICE_PINS:
                # A dual MIT/Apache package can reference the shared texts collected below.
                require(license_id in ("MIT", "Apache-2.0", "MIT OR Apache-2.0",
                                       "Apache-2.0 OR MIT"), "Missing local license text")
                needs_shared.add("MIT" if license_id == "MIT" else "Apache-2.0")
            section = [f"{key[0]} {key[1]}", f"License: {license_id or 'See local license file'}",
                       f"Crates.io SHA256: {locked[key]}"]
            if label in NOTICE_PINS:
                pin = NOTICE_PINS[label]
                section.extend((f"Upstream license: {pin['url']}",
                                f"License SHA256: {pin['sha256']}", evidence[label]))
            for name, text in files:
                if "Permission is hereby granted" in text and "THE SOFTWARE IS PROVIDED" in text.upper():
                    shared.add("MIT")
                if "Apache License" in text and "Version 2.0" in text:
                    shared.add("Apache-2.0")
                require(re.fullmatch(r"[A-Za-z0-9_.+-]+", name) is not None, "Invalid license filename")
                section.extend((f"--- {name} ---", text))
            sections.append("\n".join(section))
        except (OSError, ValueError, KeyError, TypeError, UnicodeError) as error:
            error_count += 1
            if len(errors) < 32:
                reason = str(error) if isinstance(error, ContractError) else type(error).__name__
                errors.append(f"{package_label(package)}: {reason}")
    if error_count:
        raise NoticeErrors(errors, error_count)
    require(needs_shared <= shared, "Required shared license text is missing")
    require(slint and ("shadowplayer-desktop", "1.1.1") in seen, "Missing desktop or Slint metadata")
    # Retain the verified evidence for both pinned packages on either platform.
    for label, pin in NOTICE_PINS.items():
        sections.append(f"Verified upstream evidence: {label}\n{pin['url']}\n"
                        f"SPDX: {pin['spdx']}\nCrates.io SHA256: {pin['crate_sha256']}\n"
                        f"License SHA256: {pin['sha256']}\n{evidence[label]}")
    result = canonical_notice_text("\n\n".join(sections) + "\n")
    require(result.startswith("ShadowPlayer native desktop — third-party technical notices\n")
            and f"Selected Slint licensing reference: {SLINT_LICENSE}\n" in result
            and re.search(r"(?m)^slint [0-9][A-Za-z0-9.+-]*$", result) is not None,
            "Invalid native notice format")
    require(len(result.encode("utf-8")) <= 32 * 1024 * 1024 and not contains_private_text(result),
            "Notices exceed limits or contain private paths")
    return result


# OpenAI-Codex_JourneyProbeFix
def probe_stat(path: Path, *, directory: bool = False, single_link: bool = False):
    """Reject links and reparse points while allowing Cargo's source hard links."""
    info = path.lstat()
    require(not (getattr(info, "st_file_attributes", 0) &
                 getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)), "Linked probe path")
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
            "Invalid probe path type")
    require(path.resolve(strict=True) == path.absolute(), "Linked probe path")
    if not directory:
        require(info.st_size > 0 and info.st_nlink >= 1 and
                (not single_link or info.st_nlink == 1), "Invalid probe file")
    return info


def probe_identity(info, *, windows: bool | None = None):
    """Compare path and handle identity using the same Windows clock."""
    # OpenAI-Codex_WinProbeClock
    if windows is None:
        windows = os.name == "nt"
    clock = getattr(info, "st_birthtime_ns", info.st_ctime_ns) if windows else info.st_ctime_ns
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, clock)


def journey_handoff(temp: Path, platform: str) -> tuple[Path, str]:
    """Copy the fixed Cargo example into a fresh, independent hosted directory."""
    require(platform in ("win32", "linux"), "Unsupported journey platform")
    target = temp / "shadowplayer-package-target"
    examples = target / "release/examples"
    name = "first_journey.exe" if platform == "win32" else "first_journey"
    source = examples / name
    for directory in (temp, target, target / "release", examples):
        probe_stat(directory, directory=True)
    original = probe_stat(source)
    identity = probe_identity(original)
    with source.open("rb") as incoming:
        incoming_info = os.fstat(incoming.fileno())
        require(probe_identity(incoming_info) == identity, "Journey source changed")
        digest = hashlib.file_digest(incoming, "sha256").hexdigest()
        incoming.seek(0)
        stage = temp / "shadowplayer-journey-probe"
        stage.mkdir(mode=0o700)
        stage_info = probe_stat(stage, directory=True)
        destination = stage / name
        with destination.open("xb") as outgoing:
            shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
            if platform == "linux":
                os.fchmod(outgoing.fileno(), 0o700)
        incoming.seek(0)
        require(hashlib.file_digest(incoming, "sha256").hexdigest() == digest,
                "Journey source content changed")
        finished = os.fstat(incoming.fileno())
        require(probe_identity(finished) == identity and
                finished.st_ctime_ns == incoming_info.st_ctime_ns, "Journey source identity changed")
    require(probe_identity(probe_stat(source)) == identity, "Journey source was replaced")
    current_stage = probe_stat(stage, directory=True)
    require((current_stage.st_dev, current_stage.st_ino) == (stage_info.st_dev, stage_info.st_ino),
            "Journey stage was replaced")
    staged = probe_stat(destination, single_link=True)
    require(staged.st_size == original.st_size and
            (staged.st_dev, staged.st_ino) != (original.st_dev, original.st_ino),
            "Journey copy is not independent")
    if platform == "linux":
        require(os.access(destination, os.X_OK), "Journey copy is not executable")
    with destination.open("rb") as copied:
        copied_info = os.fstat(copied.fileno())
        require(probe_identity(copied_info) == probe_identity(staged), "Journey copy was replaced")
        require(hashlib.file_digest(copied, "sha256").hexdigest() == digest,
                "Journey copy hash mismatch")
        finished = os.fstat(copied.fileno())
        require(probe_identity(finished) == probe_identity(staged) and
                finished.st_ctime_ns == copied_info.st_ctime_ns, "Journey copy changed")
    require(probe_identity(probe_stat(destination, single_link=True)) == probe_identity(staged),
            "Journey copy changed")
    return destination, digest


# OpenAI-Codex_BuildVideoNative
CHILD_ENV_KEYS = frozenset({
    "PATH", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "SYSTEMROOT", "SYSTEMDRIVE",
    "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR", "OS", "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "LOCALAPPDATA",
    "APPDATA", "RUSTUP_HOME", "VCTOOLSINSTALLDIR", "VSINSTALLDIR", "VCINSTALLDIR",
    "WINDOWSSDKDIR", "WINDOWSSDKVERSION", "UNIVERSALCRTSDKDIR", "UCRTVERSION",
    "INCLUDE", "LIB", "LIBPATH", "SSL_CERT_FILE", "SSL_CERT_DIR",
    "GITHUB_ACTIONS", "RUNNER_ENVIRONMENT", "RUNNER_ARCH", "RUNNER_TEMP", "IMAGEOS",
    "GITHUB_REPOSITORY", "GITHUB_REF", "GITHUB_EVENT_NAME", "GITHUB_SHA",
    "SHADOWPLAYER_VIDEO_TOOLS", "SHADOWPLAYER_VIDEO_SOURCE_SHA256",
    "SHADOWPLAYER_FFMPEG_SHA256", "SHADOWPLAYER_FFPROBE_SHA256",
})
# OpenAI-Codex_VideoGateAD: allow only fixed codes emitted by the Rust QA and decoder.
VIDEO_QA_STAGES = frozenset({
    "cancelled", "clip", "container", "container_limit", "crop", "decode",
    "decode_failed", "decode_limit", "empty_clip", "environment", "external_reference", "failure_boundary",
    "feature", "fingerprint", "fixture", "frame_limit", "frames", "hash_limit",
    "hash_read", "hash_unavailable", "image_limit", "input_limit", "input_read", "invalid_region",
    "invalid_request", "lifetime", "mask", "nonlocal_path", "path_unavailable", "preview",
    "probe_cancel", "probe_dimensions", "probe_failed", "probe_lifetime", "probe_limit", "probe_memory_limit",
    "probe_source", "probe_timeout", "probe_tool", "probe_tools", "process_start", "process_wait",
    "motion", "timing", "seek_feature", "seek_scope", "seek_start", "serialization", "source_changed", "start",
    "terminal", "timeout", "timestamp", "tool_hash", "unsafe_path", "unsafe_tool",
    "unsupported_media", "unsupported_platform", "windows_rust_version", "worker_failed", "worker_start",
})

VIDEO_QA_OK = "VIDEO_DECODE_QA_OK cases=5 frames=10 clip_frames=5"


def child_environment(environ: dict[str, str]) -> dict[str, str]:
    """Pass only the hosted toolchain and explicit public build inputs to children."""
    return {key: value for key, value in environ.items() if key.upper() in CHILD_ENV_KEYS}


def video_inputs(root: Path, temp: Path, platform: str) -> dict[str, str]:
    """Verify the hosted FFmpeg bundle with the same contract used by packaging."""
    require(platform in ("win32", "linux"), "Unsupported video platform")
    tools = temp / "shadowplayer-video-tools"
    require(os.environ.get("SHADOWPLAYER_VIDEO_TOOLS") == str(tools),
            "Unexpected video tools directory")
    expected = {"ffmpeg": os.environ.get("SHADOWPLAYER_FFMPEG_SHA256", ""),
                "ffprobe": os.environ.get("SHADOWPLAYER_FFPROBE_SHA256", "")}
    require(all(re.fullmatch(r"[0-9a-f]{64}", value) for value in expected.values()),
            "Invalid video binary hashes")
    module_path = contained(regular(root / "packaging/shared/video_tools.py"), root)
    probe_stat(module_path)
    # run_path does not write bytecode into the checkout.
    module = runpy.run_path(str(module_path))
    require(os.environ.get("SHADOWPLAYER_VIDEO_SOURCE_SHA256") == module["SOURCE_SHA256"],
            "Unexpected video source hash")
    scratch = temp / "shadowplayer-video-verified"
    scratch.mkdir(mode=0o700)
    module["stage_video_tools"](scratch, temp, platform=platform)
    actual = module["verify_video_tools"](scratch, platform=platform, expected=expected)
    require(actual == expected, "Video tool verification failed")
    return expected


# OpenAI-Codex_TimingHostAP: Preserve the ordered hosted timing receipt.
TIMING_QA_OK = "VIDEO_TIMING_QA_OK frames=4 clip_frames=2"
CENTER_QA_OK = "VIDEO_CENTER_QA_OK frames=4 dx_px=20 dy_px=0 masked=0 clip_frames=2"
MOTION_QA_OK = "VIDEO_MOTION_QA_OK frames=4 patches=2 masked=0 clip_frames=2"
MOTION_MAX_BYTES = 1024 * 1024


def _motion_shade(x: int, y: int, salt: int) -> int:
    n = ((x + y * 16 + salt) * 0x9e3779b9) & 0xffffffff
    n ^= n >> 16
    n = (n * 0x85ebca6b) & 0xffffffff
    n ^= n >> 13
    return 30 + n % 190


def motion_frames() -> bytes:
    """Return four fixed 160x160 BGR0 frames at 10 Hz."""
    frames = bytearray()
    for first_dx, second_dx in ((0, 0), (1, -1), (1, -1), (0, 0)):
        for py in range(160):
            y = py // 10
            for px in range(160):
                x = px // 10
                if 2 + first_dx <= x < 6 + first_dx and 2 <= y < 6:
                    value = _motion_shade(x - 2 - first_dx, y - 2, 501)
                elif 10 + second_dx <= x < 14 + second_dx and 8 <= y < 12:
                    value = _motion_shade(x - 10 - second_dx, y - 8, 913)
                else:
                    value = _motion_shade(x, y, 17)
                frames.extend((value, value, value, 0))
    return bytes(frames)


# OpenAI-Codex_CenterBuildAN: Mirror the fixed continuous center scene.
def center_frames() -> bytes:
    """Return four fixed 160x160 BGR0 center frames at 10 Hz."""
    frames = bytearray()
    for dx in (0, 1, 2, 2):
        for py in range(160):
            y = py // 10
            for px in range(160):
                x = px // 10
                value = (_motion_shade(x - dx, y, 337) if 6 + dx <= x < 10 + dx and 6 <= y < 10
                         else _motion_shade(x, y, 17))
                frames.extend((value, value, value, 0))
    return bytes(frames)


def _temporal_tool(temp: Path, platform: str, hashes: dict[str, str], name: str = "ffmpeg"):
    require(temp.is_absolute() and platform in ("win32", "linux") and name in ("ffmpeg", "ffprobe")
            and type(hashes) is dict and set(hashes) == {"ffmpeg", "ffprobe"}
            and all(type(v) is str and re.fullmatch(r"[0-9a-f]{64}", v) for v in hashes.values()),
            "Invalid motion tool contract")
    path = temp / "shadowplayer-video-verified" / "VideoTools" / (
        name + (".exe" if platform == "win32" else ""))
    identity = probe_identity(probe_stat(path, single_link=True))
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require(probe_identity(opened) == identity, "Motion tool changed")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        finished = os.fstat(stream.fileno())
        require(probe_identity(finished) == identity and finished.st_ctime_ns == opened.st_ctime_ns,
                "Motion tool changed")
    require(digest == hashes[name] and probe_identity(probe_stat(path, single_link=True)) == identity,
            "Motion tool hash changed")
    return path, identity


# OpenAI-Codex_TimingHostAP: Check actual decoded PTS without inferring frame duration.
def timing_probe_issue(report: str) -> str | None:
    """Return a fixed reason when the synthetic Matroska timeline is not exact."""
    if type(report) is not str or not 0 < len(report) <= 16384:
        return "fields"

    def unique(pairs):
        value = dict(pairs)
        if len(value) != len(pairs):
            raise ValueError("Duplicate field")
        return value

    def invalid_constant(_value):
        raise ValueError("Invalid constant")

    try:
        doc = json.loads(report, object_pairs_hook=unique, parse_constant=invalid_constant)
        if (type(doc) is not dict or not {"streams", "frames"} <= doc.keys()
                or not doc.keys() <= {"streams", "frames", "programs", "stream_groups"}
                or any(type(doc[key]) is not list or doc[key]
                       for key in ("programs", "stream_groups") if key in doc)):
            return "fields"
        streams, frames = doc["streams"], doc["frames"]
        if (type(streams) is not list or len(streams) != 1 or type(streams[0]) is not dict
                or set(streams[0]) != {"codec_name", "width", "height", "time_base"}
                or type(frames) is not list or len(frames) != 4
                or any(type(frame) is not dict or set(frame) != {"pts"}
                       or type(frame["pts"]) is not int for frame in frames)):
            return "fields"
        stream = streams[0]
        if (stream["codec_name"] != "ffv1" or type(stream["width"]) is not int
                or type(stream["height"]) is not int or (stream["width"], stream["height"]) != (160, 160)):
            return "stream"
        if type(stream["time_base"]) is not str:
            return "clock"
        match = re.fullmatch(r"([1-9][0-9]{0,8})/([1-9][0-9]{0,8})", stream["time_base"])
        if not match:
            return "clock"
        num, den = map(int, match.groups())
        if any(frame["pts"] * num * 1000 != ms * den
               for frame, ms in zip(frames, (2000, 2100, 2300, 2400))):
            return "timing"
        return None
    except (ValueError, TypeError, OverflowError):
        return "fields"


def _verify_timing_fixture(temp: Path, platform: str, hashes: dict[str, str], env: dict[str, str],
                           data: bytes, directory: Path) -> None:
    ffprobe, identity = _temporal_tool(temp, platform, hashes, "ffprobe")
    require(_temporal_tool(temp, platform, hashes, "ffprobe") == (ffprobe, identity),
            "Timing fixture failed")
    result = subprocess.run(
        [str(ffprobe), "-v", "error", "-protocol_whitelist", "pipe", "-f", "matroska",
         "-show_entries", "stream=codec_name,width,height,time_base:frame=pts",
         "-of", "json", "-i", "pipe:0"],
        input=data, cwd=directory, env=child_environment(env), stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=60, check=False)
    require(_temporal_tool(temp, platform, hashes, "ffprobe") == (ffprobe, identity),
            "Timing fixture failed")
    require(result.returncode == 0 and len(result.stdout) <= 16384, "Timing fixture failed")
    try:
        report = result.stdout.decode("utf-8", errors="strict")
    except UnicodeError:
        raise ContractError("Timing fixture failed") from None
    require(timing_probe_issue(report) is None, "Timing fixture failed")

def _make_temporal_fixture(temp: Path, platform: str, hashes: dict[str, str], env: dict[str, str], kind: str) -> Path:
    """Create only the fixed hosted fixture from verified FFmpeg, without exposing tool output."""
    try:
        require(kind in ("motion", "center", "timing"), "Invalid motion fixture kind")
        ffmpeg, identity = _temporal_tool(temp, platform, hashes)
        directory = temp / "shadowplayer-video-build"
        initial = probe_stat(directory, directory=True)
        destination = directory / {"motion": "synthetic-motion.mkv", "center": "synthetic-center.mkv",
                                 "timing": "synthetic-timing.mkv"}[kind]
        require(not os.path.lexists(destination), "Motion fixture already exists")
        args = [str(ffmpeg), "-nostdin", "-v", "error", "-protocol_whitelist", "pipe",
                "-f", "rawvideo", "-pixel_format", "bgr0", "-video_size", "160x160",
                "-framerate", "10", "-i", "pipe:0", "-frames:v", "4", "-an", "-c:v",
                "ffv1", "-pix_fmt", "bgr0", "-threads", "1", "-f", "matroska", "pipe:1"]
        if kind == "timing":
            # OpenAI-Codex_TimingHostAP: Preserve the nonzero origin and one variable gap.
            args[-3:-3] = ["-vf", "setpts='PTS+if(gte(N,2),1,0)'", "-fps_mode", "passthrough",
                           "-enc_time_base", "1:10", "-output_ts_offset", "2.0"]
        frames = motion_frames() if kind == "motion" else center_frames()
        # Recheck immediately before and after execution. No tool output is logged.
        require(_temporal_tool(temp, platform, hashes) == (ffmpeg, identity), "Motion tool changed")
        result = subprocess.run(args, input=frames, cwd=directory, env=child_environment(env),
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=60, check=False)
        require(_temporal_tool(temp, platform, hashes) == (ffmpeg, identity), "Motion tool changed")
        require(result.returncode == 0 and 0 < len(result.stdout) <= MOTION_MAX_BYTES
                and result.stdout.startswith(b"\x1a\x45\xdf\xa3"), "Motion fixture failed")
        if kind == "timing":
            _verify_timing_fixture(temp, platform, hashes, env, result.stdout, directory)
        current = probe_stat(directory, directory=True)
        require((current.st_dev, current.st_ino) == (initial.st_dev, initial.st_ino),
                "Motion directory changed")
        with destination.open("xb") as output:
            require(output.write(result.stdout) == len(result.stdout), "Motion fixture failed")
        info = probe_stat(destination, single_link=True)
        require(info.st_size == len(result.stdout) <= MOTION_MAX_BYTES, "Motion fixture size changed")
        with destination.open("rb") as stream:
            require(probe_identity(os.fstat(stream.fileno())) == probe_identity(info)
                    and hashlib.file_digest(stream, "sha256").digest() == hashlib.sha256(result.stdout).digest(),
                    "Motion fixture changed")
        require(probe_identity(probe_stat(destination, single_link=True)) == probe_identity(info),
                "Motion fixture changed")
        return destination
    except (OSError, subprocess.SubprocessError):
        raise ContractError("Motion fixture failed") from None


def make_motion_fixture(temp: Path, platform: str, hashes: dict[str, str], env: dict[str, str]) -> Path:
    return _make_temporal_fixture(temp, platform, hashes, env, "motion")


def make_center_fixture(temp: Path, platform: str, hashes: dict[str, str], env: dict[str, str]) -> Path:
    return _make_temporal_fixture(temp, platform, hashes, env, "center")


# OpenAI-Codex_TimingHostAP
def make_timing_fixture(temp: Path, platform: str, hashes: dict[str, str], env: dict[str, str]) -> Path:
    try:
        return _make_temporal_fixture(temp, platform, hashes, env, "timing")
    except (ValueError, OSError, subprocess.SubprocessError):
        raise ContractError("Timing fixture failed") from None


def _video_qa_case(lines: list[str]) -> str:
    """Read only the ordered, fixed case markers emitted by the Rust example."""
    # OpenAI-Codex_VideoGateAD: never expose arbitrary subprocess output.
    markers = [line for line in lines if line.startswith("VIDEO_DECODE_QA_CASE_BEGIN")]
    if not 1 <= len(markers) <= 5:
        return "unknown"
    for number, marker in enumerate(markers, 1):
        if marker != f"VIDEO_DECODE_QA_CASE_BEGIN case={number}":
            return "unknown"
    return str(len(markers))


def run_video_qa(binary: Path, cwd: Path, env: dict[str, str]) -> None:
    """Run the hosted-only example and expose only fixed diagnostic stage codes."""
    probe_stat(binary)
    try:
        result = subprocess.run([str(binary)], cwd=cwd, env=env, capture_output=True,
                                text=True, encoding="utf-8", errors="replace",
                                timeout=480, check=False, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise ContractError("Video decode QA failed (stage=lifetime, case=unknown)") from None
    except OSError:
        raise ContractError("Video decode QA failed (stage=start, case=unknown)") from None
    lines = result.stdout.splitlines()
    if result.returncode != 0:
        stderr = result.stderr.splitlines()
        match = re.fullmatch(r"VIDEO_DECODE_QA_FAILED stage=([a-z_]+)",
                             stderr[-1] if stderr else "")
        stage = match.group(1) if match and match.group(1) in VIDEO_QA_STAGES else "terminal"
        raise ContractError(f"Video decode QA failed (stage={stage}, case={_video_qa_case(lines)})")
    timing = [line for line in lines if line.startswith("VIDEO_TIMING_QA")]
    center = [line for line in lines if line.startswith("VIDEO_CENTER_QA")]
    motion = [line for line in lines if line.startswith("VIDEO_MOTION_QA")]
    require(len(lines) >= 4 and lines[-4:] == [TIMING_QA_OK, CENTER_QA_OK, MOTION_QA_OK, VIDEO_QA_OK]
            and timing == [TIMING_QA_OK] and center == [CENTER_QA_OK] and motion == [MOTION_QA_OK] and lines.count(VIDEO_QA_OK) == 1,
            "Video decode QA failed (stage=terminal, case=unknown)")
    print(TIMING_QA_OK)
    print(CENTER_QA_OK)
    print(MOTION_QA_OK)
    print(VIDEO_QA_OK)



def main() -> None:
    require(sys.platform in ("win32", "linux"), "Unsupported platform")
    expected_job = "build" if sys.platform == "win32" else "linux-exchange-package"
    expected_image = ("win25", "win25-vs2026") if sys.platform == "win32" else ("ubuntu24",)
    require(os.environ.get("GITHUB_JOB") == expected_job and
            os.environ.get("ImageOS") in expected_image, "Unexpected package job or image")
    require(os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and
            os.environ.get("RUNNER_ARCH") == "X64" and
            os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("GITHUB_REPOSITORY") == REPOSITORY and
            os.environ.get("GITHUB_REF") == "refs/heads/Source_Code" and
            os.environ.get("GITHUB_EVENT_NAME") in ("push", "workflow_dispatch"),
            "A trusted GitHub-hosted Source_Code runner is required")
    event_path = Path(os.environ["GITHUB_EVENT_PATH"])
    require(regular(event_path).stat().st_size <= 16 * 1024 * 1024, "Invalid event payload")
    event = json.loads(event_path.read_text(encoding="utf-8"))
    require(event.get("repository", {}).get("private") is False, "A public repository is required")
    root = Path(__file__).resolve().parents[2]
    desktop = root / "src/rust/desktop"
    manifest = regular(desktop / "Cargo.toml")
    lock = regular(desktop / "Cargo.lock")
    blueprint = regular(root / ".github/desktop/Cargo.toml")
    build_script = regular(desktop / "build.rs").read_text(encoding="utf-8")
    require("GITHUB_SHA" in build_script and "rustc-env" in build_script,
            "The desktop build script must embed the source SHA")
    require(manifest.read_bytes().replace(b"\r\n", b"\n") ==
            blueprint.read_bytes().replace(b"\r\n", b"\n"), "Manifest differs from blueprint")
    locked = lock_packages(tomllib.loads(lock.read_text(encoding="utf-8")))
    sha = os.environ.get("GITHUB_SHA", "")
    require(re.fullmatch(r"[0-9a-f]{40}", sha) is not None, "Invalid source SHA")
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(temp.is_dir() and "\n" not in str(temp) and "\r" not in str(temp), "Invalid runner temp")
    env = child_environment(dict(os.environ))
    env.update(CARGO_HOME=str(temp / "shadowplayer-package-cargo"),
               CARGO_TARGET_DIR=str(temp / "shadowplayer-package-target"),
               CARGO_REGISTRIES_CRATES_IO_PROTOCOL="sparse",
               CARGO_RESOLVER_INCOMPATIBLE_RUST_VERSIONS="fallback",
               RUSTUP_TOOLCHAIN="stable")
    require(run(["git", "rev-parse", "--show-toplevel"], root, env) and
            Path(run(["git", "rev-parse", "--show-toplevel"], root, env)).resolve() == root,
            "Unexpected checkout root")
    require(run(["git", "rev-parse", "HEAD"], root, env) == sha, "Checkout SHA mismatch")
    run(["git", "diff", "--quiet", "HEAD", "--"], root, env)
    run(["git", "ls-files", "--error-unmatch", "--", "src/rust/desktop/Cargo.toml",
         "src/rust/desktop/Cargo.lock", "src/rust/desktop/build.rs",
         "src/rust/desktop/examples/first_journey.rs",
         "src/rust/desktop/examples/video_decode_qa.rs",
         "src/rust/desktop/src/video_decoder.rs", "src/rust/desktop/src/video_features.rs",
         "packaging/shared/video_tools.py", ".github/desktop/Cargo.toml",
         ".github/desktop/upstream-notices.json"], root, env)
    paths = run(["git", "ls-files", "--stage", "--", "src/rust/desktop",
                 ".github/desktop", ".github/scripts/build_native_desktop.py",
                 "packaging/shared/video_tools.py"], root, env)
    require(bool(paths), "Tracked native sources are required")
    for entry in paths.splitlines():
        header, relative = entry.split("\t", 1)
        require(header.split()[0] in ("100644", "100755"), "Linked native source is forbidden")
        contained(regular(root / relative), root)
    require(not run(["git", "status", "--porcelain=v1", "--untracked-files=all", "--",
                     "src/rust/desktop", ".github/desktop"], root, env),
            "Native source directories must be clean")
    for directory in (root, root / "src", root / "src/rust", desktop):
        for name in (".cargo/config", ".cargo/config.toml"):
            require(not (directory / name).exists(), "Repository Cargo config is forbidden")
    require(any(line.startswith("stable-") for line in
                run(["rustup", "toolchain", "list"], root, env).splitlines()),
            "Preinstalled stable Rust is required")
    version = re.match(r"rustc (\d+)\.(\d+)\.(\d+) ", run(["rustc", "--version"], root, env))
    require(version is not None and tuple(map(int, version.groups())) >= (1, 95, 0),
            "Rust 1.95 or newer is required")
    for name in ("shadowplayer-package-cargo", "shadowplayer-package-target",
                 "shadowplayer-native-notices.txt"):
        require(not (temp / name).exists() and not (temp / name).is_symlink(),
                "Package output must be fresh")
    (temp / "shadowplayer-package-cargo").mkdir()
    run(["cargo", "fetch", "--locked"], desktop, env)
    triple = target_triple(sys.platform, run(["rustc", "-vV"], root, env))
    full_metadata = json.loads(run(["cargo", "metadata", "--offline", "--locked",
                                    "--format-version", "1"], desktop, env))
    platform_metadata = json.loads(run(["cargo", "metadata", "--offline", "--locked",
                                        "--format-version", "1", "--filter-platform", triple], desktop, env))
    packages, reachable = platform_packages(full_metadata, platform_metadata, locked)
    evidence = load_notice_evidence(root, packages, locked)
    registry = temp / "shadowplayer-package-cargo/registry/src"
    notice = notices(reachable, locked, registry, desktop, evidence)
    # OpenAI-Codex_BuildVideoNative: embed only verified public binary hashes.
    video_hashes = video_inputs(root, temp, sys.platform)
    env.update(SHADOWPLAYER_VIDEO_TOOLS=str(temp / "shadowplayer-video-tools"),
               SHADOWPLAYER_VIDEO_SOURCE_SHA256=os.environ["SHADOWPLAYER_VIDEO_SOURCE_SHA256"],
               SHADOWPLAYER_FFMPEG_SHA256=video_hashes["ffmpeg"],
               SHADOWPLAYER_FFPROBE_SHA256=video_hashes["ffprobe"])
    run(["cargo", "build", "--release", "--locked", "--offline"], desktop, env)
    run(["cargo", "build", "--offline", "--release", "--locked", "--example", "first_journey"], desktop, env)
    run(["cargo", "build", "--release", "--locked", "--offline", "--example", "video_decode_qa"], desktop, env)
    qa = temp / "shadowplayer-package-target/release/examples" / (
        "video_decode_qa.exe" if sys.platform == "win32" else "video_decode_qa")
    contained(regular(qa), temp / "shadowplayer-package-target")
    make_motion_fixture(temp, sys.platform, video_hashes, env)
    make_center_fixture(temp, sys.platform, video_hashes, env)
    make_timing_fixture(temp, sys.platform, video_hashes, env)
    run_video_qa(qa, desktop, env)
    journey, journey_digest = journey_handoff(temp, sys.platform)
    binary = temp / "shadowplayer-package-target/release" / (
        "shadowplayer-desktop.exe" if sys.platform == "win32" else "shadowplayer-desktop")
    contained(regular(binary), temp / "shadowplayer-package-target")
    notice_path = temp / "shadowplayer-native-notices.txt"
    with notice_path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(notice)
    with binary.open("rb") as executable:
        digest = hashlib.file_digest(executable, "sha256").hexdigest()
    with notice_path.open("rb") as notice_file:
        notice_digest = hashlib.file_digest(notice_file, "sha256").hexdigest()
    with Path(os.environ["GITHUB_ENV"]).open("a", encoding="utf-8", newline="\n") as output:
        output.write(f"SHADOWPLAYER_NATIVE_DESKTOP={binary}\n")
        output.write(f"SHADOWPLAYER_NATIVE_NOTICES={notice_path}\n")
        output.write(f"SHADOWPLAYER_NATIVE_DESKTOP_SHA256={digest}\n")
        output.write(f"SHADOWPLAYER_NATIVE_NOTICES_SHA256={notice_digest}\n")
        output.write(f"SHADOWPLAYER_JOURNEY_PROBE={journey}\n")
        output.write(f"SHADOWPLAYER_JOURNEY_SHA256={journey_digest}\n")
    print(f"NATIVE_DESKTOP_SHA256={digest}")
    print(f"NATIVE_NOTICES_SHA256={notice_digest}")
    print(f"JOURNEY_PROBE_SHA256={journey_digest}")
    print(f"NATIVE_SOURCE_SHA={sha}")


if __name__ == "__main__":
    try:
        main()
    except NoticeErrors as error:
        print(f"Native notice validation failed for {error.count} package(s).", file=sys.stderr)
        for detail in error.errors:
            print(detail, file=sys.stderr)
        sys.exit(1)
    except (OSError, ValueError, KeyError, TypeError, UnicodeError) as error:
        # Avoid exposing runner paths or subprocess output.
        detail = str(error) if isinstance(error, ContractError) else type(error).__name__
        print(f"Native package preparation failed ({detail}).", file=sys.stderr)
        sys.exit(1)
