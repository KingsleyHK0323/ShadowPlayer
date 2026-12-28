"""Stage required third-party notices under the hosted runner's temporary root."""

from __future__ import annotations

import importlib.metadata
import hashlib
import os
from pathlib import Path, PurePosixPath
import platform
import re
import struct
import sys


# OpenAI-Codex_SourceCode02
VERSION = "1.1.1"
NOTICE_STAGE_NAME = "ShadowPlayer_1.1.1_x64_notices"
UPSTREAM_LICENSE_STAGE_NAME = "ShadowPlayer_1.1.1_x64_licenses"
EXPECTED_PYTHON_VERSION = "3.14.11"
EXPECTED_PYINSTALLER_VERSION = "6.22.3"
EXPECTED_TCL_VERSION = "9.0"
EXPECTED_TK_VERSION = "9.0"
EXPECTED_TCL_PATCHLEVEL = "9.0.5"
TCL_LICENSE_SHA256 = "c0a69a2bfd757361ec7e6143973b103c90409316b49e9c88db26ad6388e79f16"
TK_LICENSE_SHA256 = "2cde822b93ca16ae535c954b7dfe658b4ad10df2a193628d1b358f1765e8b198"
TCL_LICENSE_INPUT = "Tcl-license.terms"
TK_LICENSE_INPUT = "Tk-license.terms"
MAX_NOTICE_BYTES = 2 * 1024 * 1024
MAX_NOTICE_TOTAL_BYTES = 8 * 1024 * 1024
MAX_NOTICE_FILES_PER_PACKAGE = 8
LICENSE_SUFFIXES = {"", ".txt", ".md", ".rst", ".terms"}


class BundlePreparationError(ValueError):
    """A fixed, non-sensitive bundle preparation failure."""


def _is_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return True
    attributes = getattr(info, "st_file_attributes", 0)
    return path.is_symlink() or bool(attributes & 0x400)


def _read_notice(path: Path) -> bytes:
    if _is_reparse(path) or not path.is_file():
        raise BundlePreparationError("A required license notice is unavailable.")
    try:
        size = path.stat().st_size
        if not 0 < size <= MAX_NOTICE_BYTES:
            raise BundlePreparationError("A required license notice has an invalid size.")
        content = path.read_bytes()
    except OSError:
        raise BundlePreparationError("A required license notice is unavailable.") from None
    if len(content) != size:
        raise BundlePreparationError("A required license notice changed during staging.")
    return content


def _python_license(base_prefix: Path) -> tuple[str, bytes]:
    for name in ("LICENSE.txt", "LICENSE", "LICENSE.md"):
        candidate = base_prefix / name
        if candidate.is_file() and not _is_reparse(candidate):
            return "Python-LICENSE" + (candidate.suffix or ".txt"), _read_notice(candidate)
    raise BundlePreparationError("The Python license notice is unavailable.")


def _tcl_tk_licenses(
    runner_temp: Path,
    tcl_version: str,
    tk_version: str,
    tcl_patchlevel: str,
) -> list[tuple[str, bytes]]:
    if (tcl_version != EXPECTED_TCL_VERSION or tk_version != EXPECTED_TK_VERSION
            or tcl_patchlevel != EXPECTED_TCL_PATCHLEVEL):
        raise BundlePreparationError("The build requires the verified Tcl/Tk 9.0.5 runtime.")
    root = runner_temp / UPSTREAM_LICENSE_STAGE_NAME
    if _is_reparse(root) or not root.is_dir():
        raise BundlePreparationError("The verified Tcl/Tk license inputs are unavailable.")
    expected_names = {TCL_LICENSE_INPUT, TK_LICENSE_INPUT}
    try:
        entries = list(root.iterdir())
    except OSError:
        raise BundlePreparationError("The verified Tcl/Tk license inputs are unavailable.") from None
    if len(entries) != 2 or {entry.name for entry in entries} != expected_names:
        raise BundlePreparationError("The Tcl/Tk license input set is invalid.")

    verified = []
    for name, output_name, expected_digest in (
        (TCL_LICENSE_INPUT, "Tcl-9.0.5-license.terms", TCL_LICENSE_SHA256),
        (TK_LICENSE_INPUT, "Tk-9.0.5-license.terms", TK_LICENSE_SHA256),
    ):
        content = _read_notice(root / name)
        if hashlib.sha256(content).hexdigest() != expected_digest:
            raise BundlePreparationError("A Tcl/Tk upstream license input failed SHA-256 verification.")
        verified.append((output_name, content))
    return verified


def _compiled_tcl_tk_identity() -> tuple[str, str, str]:
    try:
        import _tkinter
        import tkinter

        interpreter = tkinter.Tcl()
        patchlevel = interpreter.eval("info patchlevel")
        if not isinstance(patchlevel, str):
            raise BundlePreparationError("The Tcl runtime version could not be verified.")
        return str(_tkinter.TCL_VERSION), str(_tkinter.TK_VERSION), patchlevel
    except BundlePreparationError:
        raise
    except Exception:
        raise BundlePreparationError("The Tcl runtime version could not be verified.") from None


def _is_license_name(name: str) -> bool:
    path = PurePosixPath(name)
    stem = path.name.casefold()
    suffix = path.suffix.casefold()
    return (stem.startswith(("license", "copying", "notice"))
            and suffix in LICENSE_SUFFIXES)


def _distribution_notices(distribution_lookup, package_name: str) -> list[tuple[str, bytes]]:
    try:
        distribution = distribution_lookup(package_name)
        files = distribution.files or ()
        candidates = sorted(
            (item for item in files if _is_license_name(str(item))),
            key=lambda item: str(item).casefold(),
        )
    except Exception:
        raise BundlePreparationError("A bundled package license notice is unavailable.") from None
    if not candidates or len(candidates) > MAX_NOTICE_FILES_PER_PACKAGE:
        raise BundlePreparationError("A bundled package license notice is missing or ambiguous.")

    notices = []
    seen_content_names = set()
    for index, item in enumerate(candidates, start=1):
        basename = PurePosixPath(str(item)).name
        safe_basename = re.sub(r"[^A-Za-z0-9._-]", "_", basename)
        filename = f"{package_name}-Notice-{index:02d}-{safe_basename}"
        folded = filename.casefold()
        if folded in seen_content_names:
            raise BundlePreparationError("A bundled package license notice is ambiguous.")
        seen_content_names.add(folded)
        try:
            source = Path(distribution.locate_file(item))
        except Exception:
            raise BundlePreparationError("A bundled package license notice is unavailable.") from None
        notices.append((filename, _read_notice(source)))
    return notices


def prepare_notices(
    runner_temp: Path,
    base_prefix: Path,
    distribution_lookup=importlib.metadata.distribution,
    *,
    python_version: str | None = None,
    tcl_version: str | None = None,
    tk_version: str | None = None,
    tcl_patchlevel: str | None = None,
    public_commit: str | None = None,
) -> Path:
    """Create one exclusive staging directory containing bounded license texts."""

    runner_temp = Path(runner_temp)
    if not runner_temp.is_absolute() or _is_reparse(runner_temp) or not runner_temp.is_dir():
        raise BundlePreparationError("The hosted runner temporary directory is unavailable.")
    if not isinstance(public_commit, str) or not re.fullmatch(r"[0-9a-f]{40}", public_commit):
        raise BundlePreparationError("The public build commit is missing or invalid.")
    stage = runner_temp / NOTICE_STAGE_NAME
    python_version = platform.python_version() if python_version is None else python_version
    if python_version != EXPECTED_PYTHON_VERSION:
        raise BundlePreparationError("The build requires Python 3.14.11 x64.")
    if tcl_version is None or tk_version is None or tcl_patchlevel is None:
        actual_tcl, actual_tk, actual_patchlevel = _compiled_tcl_tk_identity()
        tcl_version = actual_tcl if tcl_version is None else tcl_version
        tk_version = actual_tk if tk_version is None else tk_version
        tcl_patchlevel = actual_patchlevel if tcl_patchlevel is None else tcl_patchlevel
    notices = [_python_license(Path(base_prefix))]
    notices.extend(_tcl_tk_licenses(runner_temp, tcl_version, tk_version, tcl_patchlevel))
    distributions = {}
    for package_name in ("Pillow", "PyInstaller"):
        try:
            distribution = distribution_lookup(package_name)
            package_version = str(distribution.version)
        except Exception:
            raise BundlePreparationError("A bundled package license notice is unavailable.") from None
        if package_name == "PyInstaller" and package_version != EXPECTED_PYINSTALLER_VERSION:
            raise BundlePreparationError("The build requires PyInstaller 6.22.3.")
        distributions[package_name] = (distribution, package_version)
        notices.extend(_distribution_notices(
            lambda _name, selected=distribution: selected, package_name,
        ))
    total = sum(len(content) for _name, content in notices)
    if total > MAX_NOTICE_TOTAL_BYTES:
        raise BundlePreparationError("The license notice set exceeds its size limit.")

    try:
        stage.mkdir()
    except OSError:
        raise BundlePreparationError("The notice staging directory already exists or is unavailable.") from None
    notice_dir = stage / "ThirdPartyNotices"
    try:
        commit_file = stage / "build-commit.txt"
        with commit_file.open("xb") as stream:
            stream.write(public_commit.encode("ascii") + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        notice_dir.mkdir()
        for name, content in notices:
            target = notice_dir / name
            with target.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        versions = []
        for package_name in ("Pillow", "PyInstaller"):
            versions.append(f"{package_name} {distributions[package_name][1]}")
        version_label = python_version
        overview = (
            "Third-party components included in this ShadowPlayer bundle.\n"
            f"Python {version_label} and its license notice are listed in Python-LICENSE.\n"
            "Tcl and Tk 9.0.5 license terms were verified against immutable upstream SHA-256 values.\n"
            "Package versions are listed below with their separate notices.\n"
            + "\n".join(versions) + "\n"
            + "The ShadowPlayer license is provided at the bundle root.\n"
        ).encode("utf-8")
        with (notice_dir / "README.txt").open("xb") as stream:
            stream.write(overview)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        raise BundlePreparationError("The license notices could not be staged.") from None
    return stage


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments != ["--prepare-notices"]:
        return 2
    if (sys.platform != "win32" or sys.version_info[:3] != (3, 14, 11)
            or struct.calcsize("P") != 8):
        return 2
    runner_temp_value = os.environ.get("RUNNER_TEMP")
    public_commit = os.environ.get("GITHUB_SHA")
    if not runner_temp_value or not public_commit:
        return 2
    try:
        prepare_notices(
            Path(runner_temp_value), Path(sys.base_prefix), public_commit=public_commit,
        )
    except BundlePreparationError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_snapshot111_identity
