# Authored by: OpenAI-Codex_PackageCI
# Modified by: OpenAI-Codex_GitHubREPOManager02
"""Build the locked native desktop package on a public GitHub-hosted runner."""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

REPOSITORY = "KingsleyHK0323/ShadowPlayer"
CRATES_IO = "registry+https://github.com/rust-lang/crates.io-index"
SLINT_LICENSE = "LicenseRef-Slint-Royalty-free-2.0"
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
        self.errors = errors[:10]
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


def run(args: list[str], cwd: Path, env: dict[str, str]) -> str:
    result = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="strict", check=False)
    require(result.returncode == 0, f"{args[0]} {args[1]} failed")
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
    return text.strip()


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


def notices(metadata: dict, locked: dict[tuple[str, str], str], registry_root: Path,
            desktop: Path) -> str:
    sections = [
        "ShadowPlayer native desktop — third-party technical notices",
        "Slint is developed by SixtyFPS GmbH and contributors.",
        f"Selected Slint licensing reference: {SLINT_LICENSE}.",
        "This inventory records dependency metadata and bundled license texts.",
    ]
    seen = set()
    shared = set()
    needs_shared = set()
    slint = False
    errors = []
    error_count = 0
    for package in sorted(metadata["packages"], key=lambda p: (p["name"], p["version"])):
        try:
            source_root = desktop if package["source"] is None else registry_root
            for target in package["targets"]:
                contained(regular(Path(target["src_path"])), source_root)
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
            files = license_files(package, registry_root)
            if not files:
                # A dual MIT/Apache package can reference the shared texts collected below.
                require(license_id in ("MIT", "Apache-2.0", "MIT OR Apache-2.0",
                                       "Apache-2.0 OR MIT"), "Missing local license text")
                needs_shared.add("MIT" if license_id == "MIT" else "Apache-2.0")
            section = [f"{key[0]} {key[1]}", f"License: {license_id or 'See local license file'}",
                       f"Crates.io SHA256: {locked[key]}"]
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
            if len(errors) < 10:
                reason = str(error) if isinstance(error, ContractError) else type(error).__name__
                errors.append(f"{package_label(package)}: {reason}")
    if error_count:
        raise NoticeErrors(errors, error_count)
    require(needs_shared <= shared, "Required shared license text is missing")
    require(slint and ("shadowplayer-desktop", "1.1.1") in seen, "Missing desktop or Slint metadata")
    result = "\n\n".join(sections) + "\n"
    require(len(result.encode("utf-8")) <= 32 * 1024 * 1024 and not contains_private_text(result),
            "Notices exceed limits or contain private paths")
    return result


def main() -> None:
    require(sys.platform in ("win32", "linux"), "Unsupported platform")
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
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("CARGO_", "RUSTFLAGS", "RUSTC", "RUSTDOC"))}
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
         ".github/desktop/Cargo.toml"], root, env)
    paths = run(["git", "ls-files", "--stage", "--", "src/rust/desktop",
                 ".github/desktop", ".github/scripts/build_native_desktop.py"], root, env)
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
    metadata = json.loads(run(["cargo", "metadata", "--offline", "--locked",
                               "--format-version", "1"], desktop, env))
    registry = temp / "shadowplayer-package-cargo/registry/src"
    notice = notices(metadata, locked, registry, desktop)
    run(["cargo", "build", "--release", "--locked", "--offline"], desktop, env)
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
    print(f"NATIVE_DESKTOP_SHA256={digest}")
    print(f"NATIVE_NOTICES_SHA256={notice_digest}")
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
