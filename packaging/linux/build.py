"""Build the hosted Linux x86-64 one-folder payload, deb, archive, and checksums."""

from __future__ import annotations

from contextlib import ExitStack
import gzip
import hashlib
import importlib.metadata
import importlib.util
import io
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import sysconfig
import tarfile
import tempfile

from dependencies import PINNED_WHEELS, PYTHON_VERSION

# OpenAI-Codex_SourceCode04
_guard_spec = importlib.util.spec_from_file_location(
    "shadowplayer_linux_upgrade_guard", Path(__file__).with_name("upgrade_guard.py"),
)
if _guard_spec is None or _guard_spec.loader is None:
    raise ImportError("The Linux upgrade guard is unavailable.")
upgrade_guard = importlib.util.module_from_spec(_guard_spec)
_guard_spec.loader.exec_module(upgrade_guard)

# OpenAI-Codex_VideoPackLinux: load only the repository's shared verifier.
_video_spec = importlib.util.spec_from_file_location(
    "shadowplayer_shared_video_tools", Path(__file__).resolve().parents[1] / "shared" / "video_tools.py",
)
if _video_spec is None or _video_spec.loader is None:
    raise ImportError("The shared video tools verifier is unavailable.")
video_tools = importlib.util.module_from_spec(_video_spec)
_video_spec.loader.exec_module(video_tools)


VERSION = "1.1.1"
PRODUCT_VERSION_LABEL = f"ShadowPlayer Snapshot v{VERSION}"
ARCHITECTURE = "amd64"
DEB_FILENAME = f"ShadowPlayer_{VERSION}_amd64.deb"
TAR_FILENAME = f"ShadowPlayer_{VERSION}_linux-x86_64.tar.gz"
CHECKSUM_FILENAME = "SHA256SUMS-linux-x86_64.txt"
MAX_NOTICE_FILE_BYTES = 2 * 1024 * 1024
MAX_NOTICE_TOTAL_BYTES = 8 * 1024 * 1024
# OpenAI-Codex_LinuxPack: only the generated Rust notice uses this separate bound.
MAX_NATIVE_NOTICE_BYTES = 32 * 1024 * 1024
MAX_NATIVE_DESKTOP_BYTES = 512 * 1024 * 1024
NATIVE_NOTICE_NAME = "shadowplayer-native-notices.txt"
MAX_NOTICE_FILES = 64
MAX_DISTRIBUTION_NOTICE_FILES = 8
MAX_SETUPTOOLS_NOTICE_FILES = 32
MAX_PAYLOAD_FILES = 100_000
MAX_PAYLOAD_BYTES = 2 * 1024 * 1024 * 1024
MAX_ELF_RESOLVER_STDOUT = 32 * 1024 * 1024
MAX_ELF_RESOLVER_STDERR = 2 * 1024 * 1024
MAX_ELF_DIAGNOSTIC_LINES = 4096
MAX_ELF_DIAGNOSTIC_LINE = 8192
MAX_ELF_REPORTED_REASONS = 5
MAX_DIVERSION_LIBRARY_BYTES = 128 * 1024 * 1024
MAX_DPKG_DIVERSION_PAIRS = 32
LICENSE_SUFFIXES = {"", ".txt", ".md", ".rst", ".terms"}
COMPONENT_LICENSE_NAMES = frozenset(("LICENSE.APACHE", "LICENSE.BSD"))
EXPLICIT_RUNTIME_DEPENDENCIES = ("libxi6",)


class LinuxBuildError(RuntimeError):
    """A fixed fail-closed Linux packaging error."""


def _is_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return True
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _regular_file(path: Path, *, limit: int | None = None) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    return (
        stat.S_ISREG(info.st_mode)
        and not _is_reparse(path)
        and info.st_size > 0
        and (limit is None or 0 <= info.st_size <= limit)
    )


def _read_regular(path: Path, *, limit: int) -> bytes:
    if not _regular_file(path, limit=limit):
        raise LinuxBuildError("A required packaging input is not a bounded regular file.")
    try:
        data = path.read_bytes()
    except OSError:
        raise LinuxBuildError("A required packaging input could not be read.") from None
    if len(data) != path.stat().st_size or len(data) > limit:
        raise LinuxBuildError("A packaging input changed while it was read.")
    return data


def _write_exclusive(path: Path, data: bytes, *, mode: int = 0o644) -> None:
    try:
        with path.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        path.chmod(mode)
    except FileExistsError:
        raise LinuxBuildError("A packaging output already exists.") from None
    except OSError:
        raise LinuxBuildError("A packaging output could not be written.") from None


def _runner_identity():
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.environ.get("RUNNER_OS") != "Linux"
            or os.environ.get("RUNNER_ARCH") != "X64"):
        raise LinuxBuildError("A GitHub-hosted Linux x86-64 runner is required.")
    if (sys.platform != "linux" or platform.machine().casefold() not in ("x86_64", "amd64")
            or struct.calcsize("P") != 8 or tuple(sys.version_info[:3]) != PYTHON_VERSION):
        raise LinuxBuildError("The Linux build requires CPython 3.14.11 x86-64.")
    if sys.prefix == sys.base_prefix:
        raise LinuxBuildError("The Linux build requires an isolated Python environment.")
    if not hasattr(platform, "freedesktop_os_release"):
        raise LinuxBuildError("The Ubuntu runner identity is unavailable.")
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        raise LinuxBuildError("The Ubuntu runner identity is unavailable.") from None
    if release.get("ID") != "ubuntu" or release.get("VERSION_ID") != "24.04":
        raise LinuxBuildError("The Linux package target is Ubuntu 24.04 x86-64.")
    runner_temp_value = os.environ.get("RUNNER_TEMP")
    if not runner_temp_value:
        raise LinuxBuildError("The GitHub runner temporary directory is unavailable.")
    runner_temp = Path(runner_temp_value)
    if _is_reparse(runner_temp) or not runner_temp.is_dir():
        raise LinuxBuildError("The GitHub runner temporary directory is unsafe.")
    try:
        runner_temp = runner_temp.resolve(strict=True)
    except (OSError, RuntimeError):
        raise LinuxBuildError("The GitHub runner temporary directory is unavailable.") from None
    return runner_temp


def _output_path(value: str, runner_temp: Path) -> Path:
    if not isinstance(value, str) or not value or "\0" in value:
        raise LinuxBuildError("The output directory is invalid.")
    raw = Path(value)
    if any(part == ".." for part in raw.parts):
        raise LinuxBuildError("The output directory cannot contain parent traversal.")
    candidate = raw if raw.is_absolute() else runner_temp / raw
    if re.fullmatch(r"[A-Za-z0-9._-]{1,128}", candidate.name) is None:
        raise LinuxBuildError("The output directory name is invalid.")
    try:
        parent = candidate.parent.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise LinuxBuildError("The output directory parent is unavailable.") from None
    if parent != runner_temp:
        raise LinuxBuildError("The output directory must be a new direct child of RUNNER_TEMP.")
    if candidate.exists() or candidate.is_symlink():
        raise LinuxBuildError("The output directory must not already exist.")
    return candidate


def _require_build_tools():
    missing = tuple(name for name in (
        "apt-cache", "dpkg-deb", "dpkg-divert", "dpkg-query", "dpkg-shlibdeps", "ldd", "readelf",
    )
                    if shutil.which(name) is None)
    if missing:
        raise LinuxBuildError("The Ubuntu runner is missing a required Debian packaging tool.")


def _required_inputs(source_root: Path, spec_dir: Path) -> dict[str, Path]:
    package_root = source_root / "src" / "python" / "shadowplayer_worker"
    result = {
        "license": source_root / "LICENSE",
        "icon": package_root / "assets" / "shadowplayer-app-icon.png",
        "spec": spec_dir / "ShadowPlayer.spec",
        "gui_entry": spec_dir / "entry_gui.py",
        "practice_entry": spec_dir / "entry_practice.py",
        "xlib_hook": spec_dir / "hook-Xlib.py",
        "runtime_hook": spec_dir / "rthook_xlib.py",
        "dependencies": spec_dir / "dependencies.py",
    }
    for name, path in result.items():
        if not _regular_file(path, limit=4 * 1024 * 1024):
            raise LinuxBuildError(f"A required Linux build input is unavailable: {name}.")
    return result


def _copy_notice(source: Path, target_dir: Path, name: str) -> tuple[str, int]:
    if _is_reparse(source) or not source.is_file():
        raise LinuxBuildError("A required third-party license notice is unavailable.")
    try:
        info = source.stat()
        if not 0 < info.st_size <= MAX_NOTICE_FILE_BYTES:
            raise LinuxBuildError("A third-party license notice has an invalid size.")
        data = source.read_bytes()
    except OSError:
        raise LinuxBuildError("A required third-party license notice is unavailable.") from None
    if len(data) != info.st_size:
        raise LinuxBuildError("A third-party license notice changed while it was read.")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", name):
        raise LinuxBuildError("A third-party license notice name is invalid.")
    _write_exclusive(target_dir / name, data)
    return name, len(data)


def _distribution_license_files(distribution_name: str):
    expected_version = next((pin[2] for pin in PINNED_WHEELS if pin[1] == distribution_name), None)
    if expected_version is None:
        raise LinuxBuildError("A notice lookup did not identify a pinned distribution.")
    try:
        distribution = importlib.metadata.distribution(distribution_name)
        files = distribution.files or ()
        root = Path(distribution.locate_file("")).resolve(strict=True)
    except Exception:
        raise LinuxBuildError("A pinned build distribution license is unavailable.") from None
    if distribution.version != expected_version:
        raise LinuxBuildError("A build distribution version differs from its fixed pin.")

    limit = (MAX_SETUPTOOLS_NOTICE_FILES if distribution_name == "setuptools"
             else MAX_DISTRIBUTION_NOTICE_FILES)
    candidates = []
    seen_paths = set()
    for item in files:
        raw = str(item)
        relative = PurePosixPath(raw)
        basename = relative.name.casefold()
        suffix = Path(relative.name).suffix.casefold()
        if (relative.name not in COMPONENT_LICENSE_NAMES
                and not (basename.startswith(("license", "copying", "notice"))
                         and suffix in LICENSE_SUFFIXES)):
            continue
        if (relative.is_absolute() or ".." in relative.parts or "\\" in raw
                or relative.as_posix() != raw or ":" in raw or "\0" in raw):
            raise LinuxBuildError("A package notice path is invalid.")
        candidate_key = raw.casefold()
        if candidate_key in seen_paths:
            raise LinuxBuildError("A package notice path is duplicated.")
        source = Path(distribution.locate_file(item))
        try:
            resolved = source.resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            raise LinuxBuildError("A package notice could not be resolved.") from None
        if resolved != root.joinpath(*relative.parts):
            raise LinuxBuildError("A package notice points outside its recorded distribution path.")
        if not _regular_file(source, limit=MAX_NOTICE_FILE_BYTES):
            raise LinuxBuildError("A package notice is not a bounded ordinary file.")

        seen_paths.add(candidate_key)
        candidates.append((candidate_key, relative.name, resolved))
        if len(candidates) > limit:
            raise LinuxBuildError("A pinned build distribution has too many notice files.")

    if not candidates:
        raise LinuxBuildError("A pinned build distribution notice set is missing.")
    if distribution_name == "packaging":
        license_dir = f"packaging-{expected_version}.dist-info/licenses/"
        required = {license_dir + name for name in ("LICENSE", *COMPONENT_LICENSE_NAMES)}
        recorded = {source.relative_to(root).as_posix() for _key, _name, source in candidates}
        if not required.issubset(recorded):
            raise LinuxBuildError("The packaging distribution is missing a required license component.")
    candidates.sort(key=lambda item: item[0])
    return distribution, candidates


def _read_python_notice_at(directory_fd: int, filename: str) -> bytes | None:
    """Read an ordinary CPython notice from an already verified directory."""
    try:
        entry = os.stat(filename, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None

    if (not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1
            or not 0 < entry.st_size <= MAX_NOTICE_FILE_BYTES):
        raise LinuxBuildError("The setup-python license notice is not a bounded regular file.")
    fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    try:
        with os.fdopen(fd, "rb", closefd=False) as stream:
            opened = os.fstat(fd)
            if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink != 1
                    or (opened.st_dev, opened.st_ino, opened.st_size)
                    != (entry.st_dev, entry.st_ino, entry.st_size)):
                raise LinuxBuildError("The setup-python license notice changed while it was opened.")
            data = stream.read(MAX_NOTICE_FILE_BYTES + 1)
            after = os.fstat(fd)
            if (len(data) != opened.st_size or after.st_nlink != 1
                    or (after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                    != (opened.st_size, opened.st_mtime_ns, opened.st_ctime_ns)):
                raise LinuxBuildError("The setup-python license notice changed while it was read.")
            return data
    finally:
        os.close(fd)


def _python_notice(base_prefix: Path, notices_dir: Path) -> tuple[str, int]:
    """Stage the notice shipped with the hosted CPython interpreter."""
    major, minor, _patch = PYTHON_VERSION
    if (sys.implementation.name != "cpython" or tuple(sys.version_info[:3]) != PYTHON_VERSION
            or base_prefix != Path(sys.base_prefix) or not base_prefix.is_absolute()
            or ".." in base_prefix.parts):
        raise LinuxBuildError("The setup-python license runtime identity is invalid.")
    platlibdir = sys.platlibdir
    if re.fullmatch(r"[A-Za-z0-9_-]{1,32}", platlibdir) is None:
        raise LinuxBuildError("The setup-python standard library path is invalid.")
    thread_suffix = "t" if "t" in sys.abiflags else ""
    library_parts = (platlibdir, f"python{major}.{minor}{thread_suffix}")
    stdlib = sysconfig.get_path("stdlib")
    if not isinstance(stdlib, str) or Path(stdlib) != base_prefix.joinpath(*library_parts):
        raise LinuxBuildError("The setup-python standard library does not match the runtime prefix.")

    try:
        with ExitStack() as opened:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW

            def open_dir(path: str, parent_fd: int | None = None) -> int:
                fd = os.open(path, flags, dir_fd=parent_fd)
                opened.callback(os.close, fd)
                return fd

            # Pin every directory before opening the next path component.
            prefix_fd = open_dir(base_prefix.anchor)
            for component in base_prefix.parts[1:]:
                prefix_fd = open_dir(component, prefix_fd)
            stdlib_fd = prefix_fd
            for component in library_parts:
                stdlib_fd = open_dir(component, stdlib_fd)

            # CPython's libinstall target puts the complete LICENSE here.
            candidates = ((stdlib_fd, "LICENSE.txt"), (prefix_fd, "LICENSE.txt"),
                          (prefix_fd, "LICENSE"), (prefix_fd, "LICENSE.md"))
            for directory_fd, filename in candidates:
                data = _read_python_notice_at(directory_fd, filename)
                if data is not None:
                    name = "Python-LICENSE" + (Path(filename).suffix or ".txt")
                    break
            else:
                raise LinuxBuildError("The setup-python license notice is unavailable.")
    except OSError:
        raise LinuxBuildError("The setup-python license notice could not be read safely.") from None

    _write_exclusive(notices_dir / name, data)
    return name, len(data)


def _verify_pinned_distributions() -> None:
    for _project, distribution_name, version, _filename, _digest in PINNED_WHEELS:
        try:
            installed = importlib.metadata.version(distribution_name)
        except importlib.metadata.PackageNotFoundError:
            raise LinuxBuildError("A verified Linux build distribution is missing.") from None
        if installed != version:
            raise LinuxBuildError("An installed Linux build distribution differs from its fixed pin.")


def _ldd_library_path(binary: Path, soname: str) -> Path:
    ldd = shutil.which("ldd")
    if ldd is None:
        raise LinuxBuildError("The Ubuntu runner is missing ldd.")
    environment = dict(os.environ)
    environment["LC_ALL"] = "C"
    try:
        result = subprocess.run(
            [ldd, str(binary)], env=environment, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", check=False,
        )
    except OSError:
        raise LinuxBuildError("The setup-python Tcl/Tk runtime could not be resolved.") from None
    if result.returncode != 0 or result.stderr.strip() or "not found" in result.stdout:
        raise LinuxBuildError("The setup-python Tcl/Tk runtime has an unresolved library.")
    pattern = re.compile(
        rf"^\s*{re.escape(soname)}\s+=>\s+(?P<path>/\S+)\s+"
        r"\(0x[0-9A-Fa-f]+\)\s*$",
        re.MULTILINE,
    )
    matches = pattern.findall(result.stdout)
    if len(matches) != 1:
        raise LinuxBuildError("The setup-python Tcl/Tk runtime source is ambiguous.")
    try:
        resolved = Path(matches[0]).resolve(strict=True)
        info = resolved.lstat()
    except (OSError, RuntimeError, ValueError):
        raise LinuxBuildError("The setup-python Tcl/Tk runtime file is unavailable.") from None
    if not stat.S_ISREG(info.st_mode) or _is_reparse(resolved):
        raise LinuxBuildError("The setup-python Tcl/Tk runtime file is unsafe.")
    return resolved


def _dpkg_owner_identity(path: Path):
    dpkg_query = shutil.which("dpkg-query")
    if dpkg_query is None:
        raise LinuxBuildError("The Ubuntu runner is missing dpkg-query.")
    try:
        owner_result = subprocess.run(
            [dpkg_query, "--search", str(path)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", check=False,
        )
    except OSError:
        raise LinuxBuildError("The Tcl/Tk runtime package owner could not be checked.") from None
    if owner_result.returncode != 0 or owner_result.stderr.strip():
        return None
    owner_lines = tuple(line.strip() for line in owner_result.stdout.splitlines() if line.strip())
    if len(owner_lines) != 1 or ": " not in owner_lines[0]:
        raise LinuxBuildError("The Tcl/Tk runtime package owner is ambiguous.")
    package_spec, owned_path = owner_lines[0].split(": ", maxsplit=1)
    if owned_path != str(path) or re.fullmatch(r"[a-z0-9][a-z0-9+.-]*(?::[a-z0-9]+)?", package_spec) is None:
        raise LinuxBuildError("The Tcl/Tk runtime package owner record is invalid.")
    try:
        version_result = subprocess.run(
            [dpkg_query, "--show", "--showformat=${Version}", package_spec],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", check=False,
        )
    except OSError:
        raise LinuxBuildError("The Tcl/Tk runtime package version could not be checked.") from None
    version = version_result.stdout.strip()
    if (version_result.returncode != 0 or version_result.stderr.strip()
            or not version or "\n" in version or "\r" in version):
        raise LinuxBuildError("The Tcl/Tk runtime package version is unavailable.")
    return package_spec.split(":", maxsplit=1)[0], package_spec, version


def _package_upstream_version(version: str) -> str | None:
    match = re.match(r"^(?:[0-9]+:)?(?P<upstream>[0-9]+\.[0-9]+\.[0-9]+)(?:[+~.-].*)?$", version)
    return None if match is None else match.group("upstream")


def _notice_source_identity(path: Path, runtime_path: Path, runtime_owner,
                            allowed_packages: tuple[str, ...]) -> str | None:
    try:
        if _is_reparse(path):
            return None
        resolved = path.resolve(strict=True)
        info = resolved.lstat()
        if not stat.S_ISREG(info.st_mode) or _is_reparse(resolved):
            return None
        base_prefix = Path(sys.base_prefix).resolve(strict=True)
        relative = resolved.relative_to(base_prefix)
        runtime_path.resolve(strict=True).relative_to(base_prefix)
        return f"setup-python CPython 3.14.11 ({relative.as_posix()})"
    except (OSError, RuntimeError, ValueError):
        try:
            resolved = path.resolve(strict=True)
            info = resolved.lstat()
        except (OSError, RuntimeError, ValueError):
            return None
        if not stat.S_ISREG(info.st_mode) or _is_reparse(resolved):
            return None
    if runtime_owner is None:
        return None
    owner = _dpkg_owner_identity(resolved)
    if (owner is None or owner[0] not in allowed_packages
            or owner[2] != runtime_owner[2]):
        return None
    return f"Ubuntu package {owner[1]} version {owner[2]} ({resolved})"


def _debian_copyright_notice(runtime_owner, notice_package: str) -> tuple[Path, str] | None:
    if runtime_owner is None or runtime_owner[0] != notice_package:
        return None
    path = Path("/usr/share/doc") / notice_package / "copyright"
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        return None
    owner = _dpkg_owner_identity(resolved)
    if (owner is None or owner[0] != notice_package
            or owner[2] != runtime_owner[2]):
        return None
    return resolved, f"Ubuntu package {owner[1]} version {owner[2]} ({resolved})"


def _select_tcl_tk_notice(paths: tuple[Path, ...], runtime_path: Path,
                          runtime_owner, allowed_packages: tuple[str, ...],
                          package_name: str) -> tuple[Path, str]:
    for source in paths:
        label = _notice_source_identity(source, runtime_path, runtime_owner, allowed_packages)
        if label is not None:
            return source, label
    fallback = _debian_copyright_notice(runtime_owner, package_name)
    if fallback is None:
        raise LinuxBuildError("A version-matched complete Tcl/Tk license notice is unavailable.")
    return fallback


def _tcl_tk_notices(notices_dir: Path) -> tuple[list[tuple[str, int]], tuple[str, str]]:
    try:
        import _tkinter
        import tkinter

        interpreter = tkinter.Tcl()
        patchlevel = interpreter.eval("info patchlevel")
        provided_tcl = interpreter.eval("package provide Tcl")
        tcl_family = str(_tkinter.TCL_VERSION)
        tk_family = str(_tkinter.TK_VERSION)
        if (not isinstance(patchlevel, str)
                or re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", patchlevel) is None
                or not patchlevel.startswith(tcl_family + ".")
                or provided_tcl != patchlevel
                or re.fullmatch(r"[0-9]+\.[0-9]+", tk_family) is None):
            raise LinuxBuildError("The setup-python Tcl/Tk runtime identity is invalid.")
        tcl_library = Path(interpreter.eval("info library"))
        tk_module = Path(_tkinter.__file__).resolve(strict=True)
        if not _regular_file(tk_module, limit=128 * 1024 * 1024):
            raise LinuxBuildError("The setup-python Tcl/Tk extension module is unavailable.")
        tcl_runtime = _ldd_library_path(tk_module, f"libtcl{tcl_family}.so")
        tk_runtime = _ldd_library_path(tk_module, f"libtk{tk_family}.so")
    except LinuxBuildError:
        raise
    except Exception:
        raise LinuxBuildError("The setup-python Tcl/Tk runtime could not be inspected.") from None
    tcl_owner = _dpkg_owner_identity(tcl_runtime)
    tk_owner = _dpkg_owner_identity(tk_runtime)
    if (tcl_owner is not None and tcl_owner[0] != f"libtcl{tcl_family}"
            or tk_owner is not None and tk_owner[0] != f"libtk{tk_family}"):
        raise LinuxBuildError("The Tcl/Tk runtime package does not match its linked SONAME.")
    if (tcl_owner is not None
            and _package_upstream_version(tcl_owner[2]) != patchlevel):
        raise LinuxBuildError("The Tcl runtime package version differs from its API version.")
    if (tk_owner is not None
            and not (_package_upstream_version(tk_owner[2]) or "").startswith(tk_family + ".")):
        raise LinuxBuildError("The Tk runtime package version differs from its API family.")
    tcl_script_dirs = (
        tcl_library,
        Path(sys.base_prefix) / "lib" / f"tcl{tcl_family}",
        Path(sys.base_prefix) / "share" / "tcltk" / f"tcl{tcl_family}",
        Path("/usr/share/tcltk") / f"tcl{tcl_family}",
        Path("/usr/lib/tcltk") / f"tcl{tcl_family}",
    )
    tcl_license_candidates = tuple(
        directory / "license.terms"
        for directory in tcl_script_dirs
        if _regular_file(directory / "init.tcl", limit=2 * 1024 * 1024)
    )
    tcl_license, tcl_source = _select_tcl_tk_notice(
        tcl_license_candidates, tcl_runtime, tcl_owner,
        (f"tcl{tcl_family}", f"libtcl{tcl_family}"), f"libtcl{tcl_family}",
    )
    tk_script_dirs = (
        Path(sys.base_prefix) / "lib" / f"tk{tk_family}",
        Path(sys.base_prefix) / "share" / "tcltk" / f"tk{tk_family}",
        Path("/usr/share/tcltk") / f"tk{tk_family}",
        Path("/usr/lib/tcltk") / f"tk{tk_family}",
    )
    tk_license_candidates = tuple(
        directory / "license.terms"
        for directory in tk_script_dirs
        if _regular_file(directory / "tk.tcl", limit=2 * 1024 * 1024)
    )
    tk_license, tk_source = _select_tcl_tk_notice(
        tk_license_candidates, tk_runtime, tk_owner,
        (f"tk{tk_family}", f"libtk{tk_family}"), f"libtk{tk_family}",
    )
    tcl_name = f"Tcl-{patchlevel}-{tcl_license.name}"
    tk_name = f"Tk-{tk_family}-{tk_license.name}"
    notices = [
        _copy_notice(tcl_license, notices_dir, tcl_name),
        _copy_notice(tk_license, notices_dir, tk_name),
    ]
    return notices, (
        f"Tcl {patchlevel}: {tcl_source}",
        f"Tk {tk_family}: {tk_source}",
    )


def _prepare_notices(notices_dir: Path) -> None:
    notices_dir.mkdir()
    staged = [_python_notice(Path(sys.base_prefix), notices_dir)]
    tcl_tk_notices, tcl_tk_sources = _tcl_tk_notices(notices_dir)
    staged.extend(tcl_tk_notices)
    for project, distribution_name, _version, _filename, _digest in PINNED_WHEELS:
        _distribution, candidates = _distribution_license_files(distribution_name)
        for index, (_sort_key, source_name, source) in enumerate(candidates, start=1):
            safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", source_name)
            name = f"{project}-Notice-{index:02d}-{safe_name}"
            staged.append(_copy_notice(source, notices_dir, name))
    if len(staged) > MAX_NOTICE_FILES or sum(size for _name, size in staged) > MAX_NOTICE_TOTAL_BYTES:
        raise LinuxBuildError("The third-party notice set exceeds its size limits.")
    lines = [
        f"{PRODUCT_VERSION_LABEL} Linux x86-64 third-party notices.",
        "Original notice and license file contents are preserved in this directory.",
        "",
        "Pinned build distributions:",
    ]
    for project, _distribution_name, version, filename, digest in PINNED_WHEELS:
        lines.append(f"- {project} {version}: https://pypi.org/project/{project}/{version}/")
        lines.append(f"  Wheel: {filename}")
        lines.append(f"  Wheel SHA-256: {digest}")
    lines.extend((
        "",
        "The generated Rust notices are in shadowplayer-native-notices.txt.",
        "",
        "Tcl/Tk runtime and notice sources:"
    ))
    lines.extend(f"- {source}" for source in tcl_tk_sources)
    lines.extend((
        "",
        "python-xlib 0.33 is distributed under GNU LGPL 2.1 or later. Its Python",
        "source is kept replaceable at _internal/Xlib; it is not sealed in the PYZ",
        "archive and is loaded only from the application bundle. The included",
        "six package retains its MIT notice. No package uses the current directory",
        "or user PYTHONPATH for this replaceable module.",
        "",
        "This notice index is attribution and package provenance information. It",
        "does not claim a legal compliance certification.",
        "",
        "Authored by OpenAI-Codex_linux_packaging",
    ))
    readme_data = ("\n".join(lines) + "\n").encode("utf-8")
    if len(staged) + 1 > MAX_NOTICE_FILES or sum(size for _name, size in staged) + len(readme_data) \
            > MAX_NOTICE_TOTAL_BYTES:
        raise LinuxBuildError("The third-party notice index exceeds its size limits.")
    _write_exclusive(notices_dir / "README.txt", readme_data)


def _stage_native_desktop(app_root: Path, runner_temp: Path) -> None:
    """Stage only the two fixed, hosted Rust build outputs."""
    # OpenAI-Codex_LinuxPack
    target = runner_temp / "shadowplayer-package-target"
    release = target / "release"
    desktop = release / "shadowplayer-desktop"
    notices = runner_temp / "shadowplayer-native-notices.txt"
    if (os.environ.get("SHADOWPLAYER_NATIVE_DESKTOP") != str(desktop)
            or os.environ.get("SHADOWPLAYER_NATIVE_NOTICES") != str(notices)
            or any(_is_reparse(path) or not path.is_dir() for path in (runner_temp, target, release))
            or not _regular_file(desktop, limit=MAX_NATIVE_DESKTOP_BYTES)):
        raise LinuxBuildError("The hosted native desktop inputs are invalid.")
    desktop_sha = os.environ.get("SHADOWPLAYER_NATIVE_DESKTOP_SHA256")
    notice_sha = os.environ.get("SHADOWPLAYER_NATIVE_NOTICES_SHA256")
    if (not isinstance(desktop_sha, str) or re.fullmatch(r"[0-9a-f]{64}", desktop_sha) is None
            or not isinstance(notice_sha, str) or re.fullmatch(r"[0-9a-f]{64}", notice_sha) is None):
        raise LinuxBuildError("The hosted native input hashes are invalid.")
    notice = _read_regular(notices, limit=MAX_NATIVE_NOTICE_BYTES)
    try:
        decoded = notice.decode("utf-8")
        if (not decoded.startswith("ShadowPlayer native desktop — third-party technical notices\n")
                or not decoded.endswith("\n") or "\0" in decoded or "\r" in decoded
                or any(line.endswith((" ", "\t")) for line in decoded.splitlines())):
            raise ValueError
    except (UnicodeError, ValueError):
        raise LinuxBuildError("The native notice is not canonical UTF-8 text.") from None
    if hashlib.sha256(notice).hexdigest() != notice_sha:
        raise LinuxBuildError("The native notice hash differs.")
    destination = app_root / "ShadowPlayer"
    try:
        before = desktop.lstat()
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(desktop, flags)
        with os.fdopen(fd, "rb") as source:
            opened = os.fstat(source.fileno())
            identity = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
            if not stat.S_ISREG(opened.st_mode) or identity(before) != identity(opened):
                raise LinuxBuildError("The native desktop input changed.")
            header = source.read(64)
            if (len(header) != 64 or header[:6] != b"\x7fELF\x02\x01"
                    or int.from_bytes(header[16:18], "little") not in (2, 3)
                    or int.from_bytes(header[18:20], "little") != 62):
                raise LinuxBuildError("The native desktop is not an x86-64 ELF executable.")
            source.seek(0)
            digest = hashlib.sha256()
            measured = 0
            while chunk := source.read(65536):
                measured += len(chunk)
                if measured > before.st_size:
                    raise LinuxBuildError("The native desktop input changed.")
                digest.update(chunk)
            if (measured != before.st_size or digest.hexdigest() != desktop_sha
                    or identity(os.fstat(source.fileno())) != identity(before)
                    or identity(desktop.lstat()) != identity(before)):
                raise LinuxBuildError("The native desktop hash differs.")
            source.seek(0)
            copied = 0
            copied_digest = hashlib.sha256()
            with destination.open("xb") as output:
                while chunk := source.read(65536):
                    copied += len(chunk)
                    if copied > before.st_size:
                        raise LinuxBuildError("The native desktop input changed.")
                    copied_digest.update(chunk)
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            if (copied != before.st_size or copied_digest.hexdigest() != desktop_sha
                    or identity(desktop.lstat()) != identity(before)):
                raise LinuxBuildError("The native desktop input changed.")
        destination.chmod(0o755)
        _write_exclusive(app_root / "ThirdPartyNotices" / NATIVE_NOTICE_NAME, notice)
    except OSError:
        raise LinuxBuildError("The native desktop could not be staged.") from None


def _tree_entries(root: Path):
    results = []
    total = 0

    def visit(directory: Path, prefix: PurePosixPath):
        nonlocal total
        if _is_reparse(directory) or not directory.is_dir():
            raise LinuxBuildError("The PyInstaller payload contains an unsafe directory.")
        try:
            entries = sorted(os.scandir(directory), key=lambda item: item.name)
        except OSError:
            raise LinuxBuildError("The PyInstaller payload could not be enumerated.") from None
        for entry in entries:
            name = entry.name
            if (not name or name in (".", "..") or "/" in name or "\\" in name
                    or ":" in name or "\0" in name):
                raise LinuxBuildError("The PyInstaller payload contains an invalid path.")
            path = Path(entry.path)
            relative = prefix / name
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                raise LinuxBuildError("The PyInstaller payload changed while it was enumerated.") from None
            if _is_reparse(path):
                if not path.is_symlink():
                    raise LinuxBuildError("The PyInstaller payload contains a reparse point.")
                try:
                    target = os.readlink(path)
                    resolved = path.resolve(strict=True)
                    resolved.relative_to(root.resolve(strict=True))
                except (OSError, RuntimeError, ValueError):
                    raise LinuxBuildError("The PyInstaller payload contains an external symlink.") from None
                if Path(target).is_absolute() or not target:
                    raise LinuxBuildError("The PyInstaller payload contains an absolute symlink.")
                results.append((relative.as_posix(), path, "symlink", info.st_size))
            elif entry.is_dir(follow_symlinks=False):
                results.append((relative.as_posix(), path, "directory", info.st_size))
                visit(path, relative)
            elif entry.is_file(follow_symlinks=False):
                if not stat.S_ISREG(info.st_mode):
                    raise LinuxBuildError("The PyInstaller payload contains an unsupported file type.")
                total += info.st_size
                if total > MAX_PAYLOAD_BYTES or len(results) >= MAX_PAYLOAD_FILES:
                    raise LinuxBuildError("The PyInstaller payload exceeds its size limits.")
                results.append((relative.as_posix(), path, "file", info.st_size))
            else:
                raise LinuxBuildError("The PyInstaller payload contains an unsupported file type.")

    visit(root, PurePosixPath())
    if len(results) > MAX_PAYLOAD_FILES:
        raise LinuxBuildError("The PyInstaller payload contains too many files.")
    return tuple(sorted(results, key=lambda item: item[0]))


def _stage_video_tools(app_root: Path, runner_temp: Path) -> None:
    try:
        video_tools.stage_video_tools(app_root, runner_temp, platform="linux")
    except video_tools.VideoToolsError:
        raise LinuxBuildError("The hosted video tools could not be staged.") from None


def _validate_payload(app_root: Path, commit: str) -> None:
    entries = _tree_entries(app_root)
    top_names = {PurePosixPath(name).parts[0] for name, _path, _kind, _size in entries}
    if top_names != {
        "ShadowPlayer", "ShadowPlayerEngine", "ShadowPlayerPractice", "_internal", "LICENSE", "ThirdPartyNotices", "VideoTools",
    }:
        raise LinuxBuildError("The PyInstaller payload does not match the one-folder layout.")
    expected_files = (
        "ShadowPlayer",
        "ShadowPlayerEngine",
        "ShadowPlayerPractice",
        "_internal/shadowplayer_worker/assets/shadowplayer-app-icon.png",
        "_internal/shadowplayer_worker/assets/build-commit.txt",
        "_internal/Xlib/__init__.py",
        "LICENSE",
        "ThirdPartyNotices/README.txt",
        "ThirdPartyNotices/shadowplayer-native-notices.txt",
    )
    paths = {name for name, _path, kind, _size in entries if kind == "file"}
    if not set(expected_files).issubset(paths):
        raise LinuxBuildError("The Linux one-folder payload is missing required files.")
    if any(stat.S_IMODE((app_root / name).lstat().st_mode) != 0o755
           for name in ("ShadowPlayer", "ShadowPlayerEngine", "ShadowPlayerPractice")):
        raise LinuxBuildError("The Linux launchers have an invalid mode.")
    internal = app_root / "_internal"
    python_runtime = any(
        path.name.startswith("libpython3.14.so")
        for path in internal.rglob("libpython3.14.so*")
        if path.is_file() and not path.is_symlink()
    )
    if not python_runtime:
        raise LinuxBuildError("The Python runtime library is not bundled in the payload.")
    commit_data = _read_regular(
        internal / "shadowplayer_worker" / "assets" / "build-commit.txt", limit=64,
    )
    if commit_data != commit.encode("ascii") + b"\n":
        raise LinuxBuildError("The payload build identity does not match the requested commit.")
    try:
        video_tools.verify_video_tools(app_root, platform="linux")
    except video_tools.VideoToolsError:
        raise LinuxBuildError("The Linux payload video tools are invalid.") from None


def _elf_inventory(app_root: Path):
    files = []
    sonames = {}
    readelf = shutil.which("readelf")
    if readelf is None:
        raise LinuxBuildError("The Ubuntu runner is missing readelf.")
    environment = dict(os.environ, LC_ALL="C")
    try:
        canonical_root = app_root.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise LinuxBuildError("The ELF inventory root could not be resolved.") from None
    for name, path, kind, _size in _tree_entries(app_root):
        if kind != "file":
            continue
        try:
            with path.open("rb") as stream:
                signature = stream.read(4)
        except OSError:
            raise LinuxBuildError("A payload file could not be inspected.") from None
        if signature == b"\x7fELF":
            try:
                header = subprocess.run(
                    [readelf, "--file-header", str(path)],
                    env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, text=True, encoding="utf-8",
                    errors="replace", check=False,
                )
                dynamic = subprocess.run(
                    [readelf, "--dynamic", "--wide", str(path)],
                    env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, text=True, encoding="utf-8",
                    errors="replace", check=False,
                )
            except OSError:
                raise LinuxBuildError("An ELF inventory command could not be started.") from None
            header_text = header.stdout
            if (header.returncode != 0 or header.stderr.strip()
                    or re.search(r"^\s*Class:\s+ELF64\s*$", header_text, re.MULTILINE) is None
                    or re.search(r"^\s*Machine:.*X86-64\s*$", header_text,
                                 re.MULTILINE | re.IGNORECASE) is None
                    or re.search(r"^\s*Type:\s+(?:DYN|EXEC)\b", header_text,
                                 re.MULTILINE) is None):
                raise LinuxBuildError("The payload contains an unknown or non-x86-64 ELF file.")
            if dynamic.returncode != 0 or dynamic.stderr.strip():
                raise LinuxBuildError("An ELF dynamic section could not be read.")
            dynamic_text = dynamic.stdout
            no_dynamic_section = re.fullmatch(
                r"\s*There is no dynamic section in this file\.\s*", dynamic_text,
            ) is not None
            if not no_dynamic_section:
                if re.search(
                        r"^\s*Dynamic section at offset\s+\S+ contains [0-9]+ entries:\s*$",
                        dynamic_text, re.MULTILINE) is None:
                    raise LinuxBuildError("An ELF dynamic section has an unknown format.")
                soname_tags = re.findall(r"\(SONAME\)", dynamic_text)
                soname_matches = re.findall(
                    r"\(SONAME\).*?\[([A-Za-z0-9_+.-]+)\]", dynamic_text,
                )
                if len(soname_matches) != len(soname_tags) or len(soname_matches) > 1:
                    raise LinuxBuildError("An ELF SONAME value is malformed or ambiguous.")
                if soname_matches:
                    soname = soname_matches[0]
                    canonical_path = canonical_root / name
                    previous = sonames.get(soname)
                    if previous is not None and previous != canonical_path:
                        raise LinuxBuildError("Bundled ELF files have a duplicate SONAME.")
                    sonames[soname] = canonical_path
                needed_tags = re.findall(r"\(NEEDED\)", dynamic_text)
                needed_matches = re.findall(
                    r"\(NEEDED\).*?\[([A-Za-z0-9_+.-]+)\]", dynamic_text,
                )
                if (len(needed_matches) != len(needed_tags)
                        or len(set(needed_matches)) != len(needed_matches)):
                    raise LinuxBuildError("An ELF dependency name is malformed or duplicated.")
            files.append(path)
    if not files:
        raise LinuxBuildError("The bundled ELF runtime files are unavailable.")
    # OpenAI-Codex_SourceCode05: preserve the verified path for resolver trace checks.
    return tuple(files), dict(sorted(sonames.items()))


def _readelf_dynamic_symbols(path: Path, readelf: str):
    try:
        result = subprocess.run(
            [readelf, "--dyn-syms", "--wide", str(path)],
            env=dict(os.environ, LC_ALL="C"), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8",
            errors="replace", check=False,
        )
    except OSError:
        raise LinuxBuildError("An ELF symbol inventory command could not be started.") from None
    if result.returncode != 0 or result.stderr.strip():
        raise LinuxBuildError("An ELF dynamic symbol table could not be inspected.")
    if re.fullmatch(
            r"\s*There is no dynamic symbol table in this file\.\s*", result.stdout,
    ) is not None:
        return frozenset(), frozenset()
    if re.search(
            r"^\s*Symbol table ['\"]\.dynsym['\"] contains [0-9]+ entries:\s*$",
            result.stdout, re.MULTILINE) is None:
        raise LinuxBuildError("An ELF dynamic symbol table has an unknown format.")
    defined = set()
    undefined = set()
    for line in result.stdout.splitlines():
        if re.match(r"^\s*[0-9]+:", line) is None:
            continue
        match = re.match(
            r"^\s*[0-9]+:\s+[0-9A-Fa-f]+\s+(?:[0-9]+|0x[0-9a-fA-F]+)\s+\S+"
            r"\s+(?P<binding>\S+)\s+(?P<visibility>\S+)\s+(?P<section>\S+)"
            r"(?:\s+(?P<name>\S+))?(?:\s+.*)?$",
            line,
        )
        if match is None:
            raise LinuxBuildError("An ELF dynamic symbol row could not be parsed.")
        name = match.group("name")
        if not name:
            continue
        canonical_name = name.replace("@@", "@", 1)
        if canonical_name.startswith("@"):
            raise LinuxBuildError("An ELF dynamic symbol name is invalid.")
        if match.group("section") == "UND":
            undefined.add(canonical_name)
        elif (match.group("binding") in ("GLOBAL", "WEAK")
                and match.group("visibility") in ("DEFAULT", "PROTECTED")):
            defined.add(canonical_name)
            if "@@" in name:
                defined.add(name.split("@@", maxsplit=1)[0])
    return frozenset(defined), frozenset(undefined)


_SHLIBS_HYPHEN_SONAME = re.compile(
    r"(?P<library>lib[A-Za-z0-9_+.-]*)-(?P<version>[0-9][A-Za-z0-9_+.-]*)\.so"
)


def _shlibs_local_key(soname: str) -> tuple[str, str]:
    versioned = re.fullmatch(
        r"(?P<library>lib[A-Za-z0-9_+.-]+)\.so\.(?P<version>[0-9]+(?:\.[0-9]+)*)",
        soname,
    )
    if versioned is not None:
        return versioned.group("library"), versioned.group("version")
    # The dpkg 1.22.6 split_soname branch for <name>-<version>.so is digit-led.
    hyphenated = _SHLIBS_HYPHEN_SONAME.fullmatch(soname)
    if hyphenated is not None:
        return hyphenated.group("library"), hyphenated.group("version")
    unversioned = re.fullmatch(r"(?P<library>lib[A-Za-z0-9_+.-]+)\.so", soname)
    if unversioned is not None:
        return unversioned.group("library"), "0"
    raise LinuxBuildError("A bundled ELF SONAME has no safe Debian shlibs representation.")


def _bundled_python_api_exports(elf_paths: frozenset[Path], readelf: str) -> frozenset[str]:
    candidates = [
        path for path in elf_paths
        if re.fullmatch(r"libpython3\.14\.so(?:\.[0-9]+)*", path.name)
    ]
    if len(candidates) != 1:
        raise LinuxBuildError("The bundled CPython dynamic library is missing or ambiguous.")
    defined, _undefined = _readelf_dynamic_symbols(candidates[0], readelf)
    exports = frozenset(name for name in defined if name.startswith(("Py", "_Py")))
    if not exports:
        raise LinuxBuildError("The bundled CPython API exports could not be verified.")
    return exports


_DPKG_SYMBOL = r"[A-Za-z_][A-Za-z0-9_.$]{0,127}(?:@[A-Za-z0-9_.-]{1,64})?"
_DPKG_SYMBOL_WARNINGS = (
    ("public", re.compile(
        rf"dpkg-shlibdeps: warning: symbol (?P<symbol>{_DPKG_SYMBOL})"
        r" used by (?P<path>.+) found in none of the libraries",
    )),
    ("plugin", re.compile(
        r"dpkg-shlibdeps: warning: (?P<path>.+) contains an unresolvable reference to "
        rf"symbol (?P<symbol>{_DPKG_SYMBOL}): it's probably a plugin",
    )),
)
_DPKG_UNVERSIONED_SONAME = re.compile(
    r"dpkg-shlibdeps: warning: can't extract name and version from library name "
    r"'(?P<soname>lib[A-Za-z0-9_+.-]+\.so)'",
)
_DPKG_SUPPRESSED_WARNINGS = re.compile(
    r"dpkg-shlibdeps: warning: (?P<count>[0-9]{1,9}) "
    r"(?:similar warning has been skipped \(use -v to see it\)|"
    r"other similar warnings have been skipped \(use -v to see them all\))"
)
_DPKG_REDUNDANT_DEPENDENCY = re.compile(
    r"dpkg-shlibdeps: warning: package could avoid a useless dependency if .+ "
    r"(?:was not linked against [A-Za-z0-9_+.-]+ \(it uses none of the library's symbols\)|"
    r"were not linked against [A-Za-z0-9_+.-]+ \(they use none of the library's symbols\))"
)


# C-locale messages from dpkg 1.22.6, scripts/dpkg-shlibdeps.pl.
# OpenAI-Codex_SourceCode05
_DPKG_DIAGNOSTIC_TEMPLATES = (
    ("package-directory",
     "binaries to analyze should already be installed in their package's directory"),
    ("origin-rpath",
     "$ORIGIN is used in RPATH of {path} and the corresponding directory could not be "
     "identified due to lack of DEBIAN sub-directory in the root of package's build tree"),
    ("unneeded-link",
     "{path} should not be linked against {soname} (it uses none of the library's symbols)"),
    ("unexpected-soname", "{path} has an unexpected SONAME ({soname})"),
    # Dpkg/Shlibs/Objdump/Object.pm and Dpkg/Shlibs.pm, also from dpkg 1.22.6.
    ("dynamic-symbol-definition", "couldn't parse dynamic symbol definition: {record}"),
    ("dynamic-relocation-record", "couldn't parse dynamic relocation record: {record}"),
    ("unknown-executable-format", "unknown executable format in file '{quoted}'"),
    ("private-library-search",
     "deprecated use of LD_LIBRARY_PATH with private library directory which interferes with "
     "cross-building, please use -l option instead"),
    ("private-library-search", "use -l option instead of LD_LIBRARY_PATH"),
    ("unversioned-soname", "can't extract name and version from library name '{soname}'"),
    ("missing-library",
     "cannot find library {soname} needed by {path} (ELF format: '{value}' abi: '{value}'; RPATH: '{value}')"),
    ("missing-dependency-info", "no dependency information found for {path} (used by {path})"),
    ("invalid-shlibs", "shared libs info file '{quoted}' line {number}: bad line '{value}'"),
    ("missing-shlibs-file", "unable to open shared libs info file '{quoted}'"),
    ("cannot-open-file", "cannot open file {path}"),
    ("invalid-dependency", "invalid dependency got generated: {path}"),
    ("lookup-output", "unknown output from dpkg --search: '{value}'"),
    ("diversion", "diversions involved - output may be incorrect"),
    ("invalid-admin-directory", "administrative directory '{quoted}' does not exist"),
    ("unknown-dependency-field", "unrecognized dependency field '{value}'"),
    ("dependency-parse", "cannot parse Build-Depends/Build-Depends-Arch field"),
    ("dependency-errors", "cannot continue due to the error above"),
    ("dependency-errors", "cannot continue due to the errors listed above"),
)
_DPKG_DIAGNOSTIC_SLOTS = {
    "path": r".{1,8192}?",
    "quoted": r"[^']{1,8192}",
    "record": r".{1,8192}",
    "value": r"[^']{0,8192}",
    "number": r"[0-9]{1,9}",
    "soname": r"(?P<soname>[A-Za-z0-9_+.-]{1,128})",
}
_DPKG_PUBLIC_BUNDLED_SONAMES = frozenset((
    "libtcl8.6.so", "libtk8.6.so", "libpython3.14.so", "libpython3.14.so.1.0",
))


def _dpkg_diagnostic_template_pattern(template):
    parts = re.split(r"(\{[a-z]+\})", template)
    return re.compile("".join(
        _DPKG_DIAGNOSTIC_SLOTS[part[1:-1]] if index % 2 else re.escape(part)
        for index, part in enumerate(parts)
    ))


_DPKG_PUBLIC_DIAGNOSTICS = tuple(
    (code, template, _dpkg_diagnostic_template_pattern(template))
    for code, template in _DPKG_DIAGNOSTIC_TEMPLATES
)


def _dpkg_size_band(size):
    if size == 0:
        return "empty"
    for limit, label in ((4, "1-4"), (16, "5-16"), (64, "17-64"), (256, "65-256")):
        if size <= limit:
            return label
    return "257+"


def _dpkg_unknown_shape(message):
    words = message.split()
    kinds = []
    for token in words[:6]:
        if re.fullmatch(r"[A-Za-z]+", token):
            kind = "word"
        elif re.fullmatch(r"[0-9]+", token):
            kind = "number"
        elif not token.isascii():
            kind = "non-ascii"
        elif not token.isprintable():
            kind = "control"
        elif "/" in token or "\\" in token:
            kind = "path-like"
        elif re.fullmatch(r"[A-Za-z0-9_@.+-]+", token):
            kind = "identifier"
        else:
            kind = "punctuated"
        kinds.append(kind)
    shape = ",".join(kinds) or "empty"
    if len(words) > 6:
        shape += ",more"
    return f"shape={shape} length={_dpkg_size_band(len(message))} words={_dpkg_size_band(len(words))}"


def _dpkg_public_diagnostic(line, sonames):
    prefix = re.match(r"dpkg-shlibdeps: (warning|error):[ \t]*", line)
    kind = prefix.group(1) if prefix else "stderr"
    body = line[prefix.end():] if prefix else line
    if prefix:
        for code, template, matcher in _DPKG_PUBLIC_DIAGNOSTICS:
            match = matcher.fullmatch(body)
            if match is None:
                continue
            soname = match.groupdict().get("soname")
            public_soname = soname if soname in _DPKG_PUBLIC_BUNDLED_SONAMES and soname in sonames else "<soname>"
            rendered = re.sub(
                r"\{([a-z]+)\}",
                lambda slot: public_soname if slot.group(1) == "soname" else f"<{slot.group(1)}>",
                template,
            )
            return kind, code, f"template={code}: {rendered}"
    return kind, "other", _dpkg_unknown_shape(body)


class _DpkgFailures:
    """Keep the first occurrence of up to five distinct, public diagnostics."""

    def __init__(self):
        self.messages = {}
        self.more = False

    def add(self, key, message):
        if key in self.messages:
            return
        if len(self.messages) >= MAX_ELF_REPORTED_REASONS:
            self.more = True
            return
        self.messages[key] = message

    def add_unclassified(self, line, line_number, sonames):
        kind, code, detail = _dpkg_public_diagnostic(line, sonames)
        self.add(
            ("unknown-format", kind, code, detail),
            "The ELF dependency resolver emitted an unclassified warning "
            f"(kind={kind} line={line_number} reason=unknown-format). {detail}",
        )

    def fail_if_present(self):
        if self.messages:
            summary = "\n".join(self.messages.values())
            if self.more:
                summary += "\nAdditional ELF dependency resolver diagnostic categories were omitted."
            raise LinuxBuildError(summary)


def _unproven_symbol(kind: str, line: int, reason: str, *, verified_component=False,
                     verified_symbol=None):
    context = f"kind={kind} line={line} reason={reason}"
    if verified_component:
        context += " component=bundled-elf"
    if verified_symbol is not None and re.fullmatch(r"(?:Py|_Py)[A-Za-z0-9_]{1,125}", verified_symbol):
        context += f" symbol={verified_symbol}"
    return f"The ELF resolver reported an unproven missing symbol ({context})."


# dpkg 1.22.6 scripts/dpkg-shlibdeps.pl find_packages() and src/query/main.c.
# OpenAI-Codex_SourceCode05
_DPKG_DIVERSION_WARNING = "dpkg-shlibdeps: warning: diversions involved - output may be incorrect"
_DEBIAN_PACKAGE_SPEC = r"[a-z0-9][a-z0-9+.-]{0,99}(?::(?:amd64|all))?"
_DPKG_DIVERSION_DETAIL = re.compile(
    rf" diversion by (?P<package>{_DEBIAN_PACKAGE_SPEC}) (?P<side>from|to): (?P<path>/\S+)"
)
_SYSTEM_LIBRARY_RECORD = re.compile(
    r"/(?:usr/)?lib(?:64)?/(?:[A-Za-z0-9][A-Za-z0-9_+.-]{0,63}/){0,4}"
    r"[A-Za-z0-9][A-Za-z0-9_+.-]{0,159}"
)
# Commercial EC2 regions from the AWS Botocore endpoint table, blob 65cbc2d1e861e12fc113cecd6667571ef4fd0fe0.
# OpenAI-Codex_SourceCode05
_UBUNTU_EC2_REGIONS = frozenset((
    "af-south-1", "ap-east-1", "ap-east-2", "ap-northeast-1", "ap-northeast-2", "ap-northeast-3",
    "ap-south-1", "ap-south-2", "ap-southeast-1", "ap-southeast-2", "ap-southeast-3",
    "ap-southeast-4", "ap-southeast-5", "ap-southeast-6", "ap-southeast-7", "ca-central-1",
    "ca-west-1", "eu-central-1", "eu-central-2", "eu-north-1", "eu-south-1", "eu-south-2",
    "eu-west-1", "eu-west-2", "eu-west-3", "il-central-1", "me-central-1", "me-south-1",
    "mx-central-1", "sa-east-1", "sa-west-1", "us-east-1", "us-east-2", "us-west-1", "us-west-2",
))
_UBUNTU_NOBLE_INDEX = re.compile(
    r" -?[0-9]+ https?://(?P<host>[a-z0-9.-]+)/ubuntu/? "
    r"(?P<suite>[a-z0-9-]+)/(?P<component>[a-z0-9-]+) (?P<architecture>[a-z0-9-]+) Packages"
)


def _ubuntu_archive_host(host):
    if host == "security.ubuntu.com":
        return "security"
    ec2_suffix = ".ec2.archive.ubuntu.com"
    if host.endswith(ec2_suffix):
        return "archive" if host.removesuffix(ec2_suffix) in _UBUNTU_EC2_REGIONS else None
    if (host != "ec2.archive.ubuntu.com"
            and re.fullmatch(r"(?:[a-z0-9-]+\.)?archive\.ubuntu\.com", host) is not None):
        return "archive"
    return None


def _ubuntu_noble_index_rejection(line):
    index = _UBUNTU_NOBLE_INDEX.fullmatch(line)
    if index is None:
        return "index-format"
    origin = _ubuntu_archive_host(index["host"])
    if origin is None:
        return "index-mirror"
    suites = ("noble-security",) if origin == "security" else ("noble", "noble-updates", "noble-security")
    if index["suite"] not in suites:
        return "index-suite"
    if index["component"] not in ("main", "universe"):
        return "index-component"
    if index["architecture"] not in ("amd64", "all"):
        return "index-architecture"
    return None


# APT 2.7.14 apt-private/private-show.cc Policy() emits the C-locale grammar below.
# OpenAI-Codex_SourceCode05
_APT_POLICY_VERSION = r"[0-9][A-Za-z0-9:.+~\-]{0,127}"
_APT_POLICY_VERSION_ROW = re.compile(
    rf"(?: (?P<installed>\*\*\*) +| {{5}})(?P<version>{_APT_POLICY_VERSION}) +"
    r"(?P<priority>-?[0-9]{1,10})(?: \(phased (?P<phase>[0-9]{1,3})%\))?"
)
_APT_POLICY_INDEX_ROW = re.compile(r" {7,}(?P<priority>-?[0-9]{1,10}) +(?P<source>\S.*)")
_APT_POLICY_PUBLIC_PACKAGES = frozenset((
    "libc6", "libc-bin", "libgcc-s1", "libstdc++6", "libssl3t64", "libzstd1", "zlib1g",
    "libtcl8.6", "libtk8.6", "libx11-6", "libxext6", "libxrender1", "libxfixes3", "libxi6",
    "libxcomposite1", "libfontconfig1", "libfreetype6", "libxcursor1", "libxinerama1",
    "libxkbcommon0", "libxrandr2", "libxss1",
))


def _require_ubuntu_apt_policy(policy, *, package, architecture, version):
    candidate_kind = "unread"
    phases = {"installed": "unread", "other": "no"}
    sources = set()
    rejected_indexes = set()

    def fail(detail):
        public_package = package if package in _APT_POLICY_PUBLIC_PACKAGES else "other"
        source = "+".join(sorted(sources - {"status"})) or ("status-only" if sources else "none")
        return _diversion_failed(
            "package-archive-origin",
            detail=f"{detail} package={public_package} candidate={candidate_kind} "
                   f"phased-installed={phases['installed']} phased-other={phases['other']} source={source}",
        )

    # Do not use str.strip() or splitlines() here: non-ASCII whitespace is not APT syntax.
    if any(re.fullmatch(r"[ -~\t]*", line) is None for line in policy):
        raise fail("policy-text-format")
    lines = [line.expandtabs(8).rstrip(" ") for line in policy]
    if (len(lines) < 4 or lines[0] not in (f"{package}:", f"{package}:{architecture}:")
            or lines[3] != "  Version table:"):
        raise fail("policy-header-format")
    installed = re.fullmatch(rf"  Installed: +({_APT_POLICY_VERSION}|\(none\))", lines[1])
    candidate = re.fullmatch(rf"  Candidate: +({_APT_POLICY_VERSION}|\(none\))", lines[2])
    if installed is None or candidate is None:
        raise fail("policy-header-format")
    candidate_version = candidate[1]
    if candidate_version == "(none)":
        candidate_kind = "none"
    else:
        candidate_kind = "same" if candidate_version == version else "different"
    if installed[1] != version:
        raise fail("installed-version-mismatch")

    current = None
    versions = set()
    installed_markers = 0
    for line in lines[4:]:
        header = _APT_POLICY_VERSION_ROW.fullmatch(line)
        if header is not None:
            current = header["version"]
            if current in versions:
                raise fail("duplicate-version")
            versions.add(current)
            phase = header["phase"]
            if phase is not None and int(phase) > 100:
                raise fail("version-header-format")
            if current == version:
                phases["installed"] = "yes" if phase is not None else "no"
            elif phase is not None:
                phases["other"] = "yes"
            if header["installed"] is not None:
                installed_markers += 1
                if current != version:
                    raise fail("installed-marker-mismatch")
            continue

        row = _APT_POLICY_INDEX_ROW.fullmatch(line)
        if row is None:
            # No source row may inherit the previous version past an unrecognised heading.
            if line.startswith("       "):
                if current == version:
                    sources.add("index-format")
                raise fail("index-row-format")
            raise fail("version-header-format")
        if current is None:
            raise fail("index-before-version")
        if current != version:
            continue
        # Only ASCII space/tab was admitted above; preserve token contents exactly.
        normalized = " ".join(row["source"].split())
        if normalized == "/var/lib/dpkg/status":
            sources.add("status")
            continue
        index_line = f" {row['priority']} {normalized}"
        detail = _ubuntu_noble_index_rejection(index_line)
        if int(row["priority"]) <= 0 and detail is None:
            detail = "index-priority"
        if detail is None:
            sources.add("ubuntu-archive")
            continue
        rejected_indexes.add(detail)
        if detail == "index-mirror":
            sources.add("third-party")
        elif detail == "index-format":
            url = normalized.split(" ", 1)[0]
            advertised_host = re.fullmatch(r"https?://([a-z0-9.-]+)(?:/[^ ]*)?", url)
            origin = _ubuntu_archive_host(advertised_host[1]) if advertised_host is not None else None
            sources.add("third-party" if advertised_host is not None and origin is None else "index-format")
        else:
            sources.add("archive-rejected")

    if version not in versions:
        raise fail("installed-version-not-indexed")
    if installed_markers != 1:
        raise fail("installed-marker-mismatch")
    if candidate_version != "(none)" and candidate_version not in versions:
        raise fail("candidate-version-not-indexed")
    if rejected_indexes:
        detail = next(reason for reason in (
            "index-architecture", "index-component", "index-suite", "index-mirror",
            "index-format", "index-priority",
        ) if reason in rejected_indexes)
        raise fail(detail)
    if "ubuntu-archive" not in sources:
        raise fail("index-missing")


def _dpkg_diversion_blocks(lines):
    pairs = {}
    consumed = set()
    for index in range(len(lines) - 3):
        # The query emits each pair in order and shlibdeps prefixes one warning per record.
        if lines[index] != _DPKG_DIVERSION_WARNING or lines[index + 2] != _DPKG_DIVERSION_WARNING:
            continue
        first = _DPKG_DIVERSION_DETAIL.fullmatch(lines[index + 1])
        second = _DPKG_DIVERSION_DETAIL.fullmatch(lines[index + 3])
        if (first is None or second is None or first["side"] != "from" or second["side"] != "to"
                or first["package"] != second["package"]):
            continue
        if index + 1 in consumed:
            continue
        key = (first["package"], first["path"], second["path"])
        pairs.setdefault(key, index + 1)
        consumed.update(range(index + 1, index + 5))
    return pairs, consumed


def _diversion_failed(reason, *, operation=None, detail=None, stage=None):
    context = f"reason={reason}"
    if operation is not None:
        context += f" operation={operation}"
    if detail is not None:
        context += f" detail={detail}"
    if stage is not None:
        context += f" stage={stage}"
    return LinuxBuildError(f"The system library diversion could not be verified ({context}).")


def _diversion_query(tool, *arguments):
    """Run only read-only system queries with an isolated loader and package environment."""
    operations = {
        "dpkg-divert": {"--listpackage": "divert-owner", "--truename": "divert-target"},
        "dpkg-query": {"--show": "package-identity", "--search": "file-owner",
                       "--control-show": "file-checksum-metadata"},
    }
    fallback = {"apt-cache": "archive-policy", "readelf": "elf-inspection"}.get(tool, "system-query")
    operation = next((label for flag, label in operations.get(tool, {}).items() if flag in arguments), fallback)
    try:
        result = subprocess.run(
            [f"/usr/bin/{tool}", *arguments], cwd="/",
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="strict", timeout=15, check=False,
        )
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        raise _diversion_failed("query-failed", operation=operation) from None
    if (result.returncode != 0 or result.stderr
            or len(result.stdout) > MAX_ELF_RESOLVER_STDERR):
        raise _diversion_failed("query-failed", operation=operation)
    if tool == "apt-cache":
        return result.stdout.removesuffix("\n").split("\n")
    return result.stdout.splitlines()


def _root_controlled(path):
    for item in (path, *path.parents):
        info = item.lstat()
        if info.st_uid != 0 or (not stat.S_ISLNK(info.st_mode) and info.st_mode & 0o022):
            raise _diversion_failed("path-owner")


def _diversion_system_library(value):
    if _SYSTEM_LIBRARY_RECORD.fullmatch(value) is None:
        raise _diversion_failed("system-path", detail="path-format")
    path = Path(value)
    try:
        _root_controlled(path)
        resolved = path.resolve(strict=True)
        _root_controlled(resolved)
    except LinuxBuildError:
        raise
    except (OSError, RuntimeError, ValueError):
        raise _diversion_failed("system-path", detail="unresolvable") from None
    if _SYSTEM_LIBRARY_RECORD.fullmatch(str(resolved)) is None:
        raise _diversion_failed("system-path", detail="canonical-format")
    if not _regular_file(resolved, limit=MAX_DIVERSION_LIBRARY_BYTES):
        raise _diversion_failed("system-path", detail="file-type-or-size")
    return resolved


def _diversion_archive(value):
    """A missing archive is valid only when the caller proves a merged-/usr alias."""
    path = Path(value)
    try:
        parent = path.parent.resolve(strict=True)
        _root_controlled(path.parent)
        _root_controlled(parent)
    except LinuxBuildError:
        raise
    except (OSError, RuntimeError, ValueError):
        raise _diversion_failed("archive-path", detail="unresolvable") from None
    if _SYSTEM_LIBRARY_RECORD.fullmatch(str(parent / path.name)) is None:
        raise _diversion_failed("archive-path")
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    except OSError:
        raise _diversion_failed("archive-path") from None
    return _diversion_system_library(value)


def _installed_ubuntu_package(spec, checked):
    # OpenAI-Codex_SourceCode05
    if re.fullmatch(_DEBIAN_PACKAGE_SPEC, spec) is None:
        raise _diversion_failed("package-architecture")
    if spec in checked:
        return checked[spec]
    fields = _diversion_query(
        "dpkg-query", "--admindir=/var/lib/dpkg", "--show",
        "--showformat=${binary:Package}\t${Architecture}\t${Status}\t${Version}\n", "--", spec,
    )
    identity = re.fullmatch(
        rf"({_DEBIAN_PACKAGE_SPEC})\t(amd64|all)\tinstall ok installed\t([A-Za-z0-9:.+~\-]{{1,128}})",
        fields[0] if len(fields) == 1 else "",
    )
    if identity is None:
        raise _diversion_failed("package-not-installed")
    binary, architecture, version = identity.groups()
    requested_base, _, requested_arch = spec.partition(":")
    binary_base, _, binary_arch = binary.partition(":")
    if binary_base != requested_base:
        raise _diversion_failed("package-identity")
    if ((requested_arch and requested_arch != architecture)
            or (binary_arch and binary_arch != architecture)):
        raise _diversion_failed("package-architecture")
    qualified = f"{binary_base}:{architecture}"
    # apt indexes Architecture: all packages under the bare package name.
    policy_spec = binary_base if architecture == "all" else qualified
    policy = _diversion_query("apt-cache", "policy", "--", policy_spec)
    _require_ubuntu_apt_policy(policy, package=binary_base, architecture=architecture, version=version)
    # A qualified lookup does not establish which binary a separate bare-name query selects.
    checked[spec] = binary
    checked[qualified] = binary
    return binary


def _diversion_owner(path, from_line, to_line, *, alias_only=False):
    result = _diversion_query("dpkg-query", "--admindir=/var/lib/dpkg", "--search", "--", path)
    has_diversion = result[:2] == [from_line, to_line]
    if has_diversion:
        result = result[2:]
    if alias_only and has_diversion and not result:
        return None
    if len(result) != 1:
        raise _diversion_failed("library-owner")
    match = re.fullmatch(rf"({_DEBIAN_PACKAGE_SPEC}): {re.escape(path)}", result[0])
    if match is None:
        raise _diversion_failed("library-owner")
    return match[1]


def _diversion_library_checksum(path, package, recorded_paths):
    # dpkg md5sums are the installed package's file-integrity metadata.
    records = _diversion_query("dpkg-query", "--admindir=/var/lib/dpkg", "--control-show", package, "md5sums")
    digests = set()
    for entry in records:
        match = re.fullmatch(r"([a-f0-9]{32})[ \t]+(.+)", entry)
        if match is not None and match[2] in recorded_paths:
            digests.add(match[1])
    if len(digests) != 1:
        raise _diversion_failed("library-checksum")
    digest = hashlib.md5(usedforsecurity=False)
    try:
        with path.open("rb") as stream:
            remaining = MAX_DIVERSION_LIBRARY_BYTES
            while chunk := stream.read(min(remaining + 1, 65536)):
                remaining -= len(chunk)
                if remaining < 0:
                    raise _diversion_failed("library-checksum")
                digest.update(chunk)
    except OSError:
        raise _diversion_failed("library-checksum") from None
    if digest.hexdigest() not in digests:
        raise _diversion_failed("library-checksum")


_DIVERSION_SONAME = re.compile(r"(?:lib|ld-)[A-Za-z0-9_.+-]{1,128}\.so(?:\.[A-Za-z0-9_.+-]+)?")


def _diversion_elf_soname(path):
    info = "\n".join(_diversion_query("readelf", "--file-header", "--dynamic", "--wide", str(path)))
    names = re.findall(r"\(SONAME\).*?\[([A-Za-z0-9_+.-]+)\]", info)
    if (re.search(r"^\s*Class:\s+ELF64\s*$", info, re.MULTILINE) is None
            or re.search(r"^\s*Machine:.*X86-64\s*$", info, re.MULTILINE | re.IGNORECASE) is None
            or re.search(r"^\s*Type:\s+DYN\b", info, re.MULTILINE) is None
            or len(names) != 1 or info.count("(SONAME)") != 1):
        raise _diversion_failed("library-elf")
    return names[0]


def _diversion_elf(path, soname):
    if _diversion_elf_soname(path) != soname:
        raise _diversion_failed("library-elf")


# OpenAI-Codex_SourceCode05
def _diversion_check(stage, check, *args):
    try:
        return check(*args)
    except LinuxBuildError as error:
        raise LinuxBuildError(f"{error} (stage={stage}).") from None


def _diversion_identical_files(bundled, provided):
    try:
        with bundled.open("rb") as left, provided.open("rb") as right:
            remaining = MAX_DIVERSION_LIBRARY_BYTES
            while True:
                chunk = left.read(min(remaining + 1, 65536))
                if chunk != right.read(min(remaining + 1, 65536)) or len(chunk) > remaining:
                    return False
                if not chunk:
                    return remaining < MAX_DIVERSION_LIBRARY_BYTES
                remaining -= len(chunk)
    except OSError:
        raise _diversion_failed("resolver-provider", detail="bundle-read") from None


def _verify_bundled_diversion_candidate(value, path, soname, provided, app_root, elf_paths, bundled_sonames):
    if str(path) != value or ".." in path.parts or path.name != soname:
        raise _diversion_failed("resolver-provider", detail="bundle-inventory-spelling")
    if path not in elf_paths:
        raise _diversion_failed("resolver-provider", detail="bundle-inventory-file")
    if not isinstance(bundled_sonames, dict):
        raise _diversion_failed("resolver-provider", detail="bundle-inventory-type")
    if bundled_sonames.get(soname) != path:
        raise _diversion_failed("resolver-provider", detail="bundle-inventory-soname")
    try:
        if (path.resolve(strict=True) != path
                or any(_is_reparse(item) for item in (path, *path.parents) if item.is_relative_to(app_root))
                or not _regular_file(path, limit=MAX_DIVERSION_LIBRARY_BYTES)):
            raise _diversion_failed("resolver-provider", detail="bundle-path")
    except LinuxBuildError:
        raise
    except (OSError, RuntimeError, ValueError):
        raise _diversion_failed("resolver-provider", detail="bundle-path") from None
    _diversion_elf(path, soname)
    if not _diversion_identical_files(path, provided):
        raise _diversion_failed("resolver-provider", detail="bundle-content")


def _verify_diversion_candidates(candidates, *, soname, provided, app_root, elf_paths, bundled_sonames):
    system_matched = False
    bundle_matched = False
    for value in sorted(candidates):
        path = Path(value)
        if app_root is not None and path.is_absolute() and path.is_relative_to(app_root):
            _diversion_check(
                "resolver", _verify_bundled_diversion_candidate,
                value, path, soname, provided, app_root, elf_paths, bundled_sonames,
            )
            bundle_matched = True
        elif _diversion_check("resolver", _diversion_system_library, value) == provided:
            system_matched = True
        else:
            raise _diversion_failed("resolver-provider", detail="conflicting-system-candidate", stage="resolver")
    if not system_matched:
        raise _diversion_failed("resolver-provider", detail="no-system-candidate", stage="resolver")
    return bundle_matched


def _verify_dpkg_diversion(package, original, archive, traces, dependencies, checked, evidence, *,
                           app_root=None, elf_paths=frozenset(), bundled_sonames=(),
                           local_shlibs=None, explicit_providers=None):
    if _SYSTEM_LIBRARY_RECORD.fullmatch(original) is None:
        raise _diversion_failed("system-path", detail="path-format", stage="original")
    if original == archive or _SYSTEM_LIBRARY_RECORD.fullmatch(archive) is None:
        raise _diversion_failed("system-path", detail="path-format", stage="archive")
    soname = PurePosixPath(original).name
    if _DIVERSION_SONAME.fullmatch(soname) is None:
        raise _diversion_failed("library-soname")
    if (_diversion_query("dpkg-divert", "--admindir=/var/lib/dpkg", "--listpackage", original) != [package]
            or _diversion_query("dpkg-divert", "--admindir=/var/lib/dpkg", "--truename", original) != [archive]):
        raise _diversion_failed("diversion-database")
    diverter = _installed_ubuntu_package(package, checked)
    evidence["diverter"] = diverter.split(":", 1)[0]
    provided = _diversion_check("original", _diversion_system_library, original)
    archived = _diversion_check("archive", _diversion_archive, archive)
    merged_alias = (
        original.startswith(("/lib/", "/lib64/"))
        and str(provided).startswith(("/usr/lib/", "/usr/lib64/"))
        and _diversion_check("merged-alias", _diversion_system_library, "/usr" + original) == provided
    )
    if archived is None and (not merged_alias or archive != original + ".usr-is-merged"):
        raise _diversion_failed("archive-not-merged", stage="archive")
    if archived is not None and archived == provided:
        raise _diversion_failed("archive-path", detail="same-file", stage="archive")
    if app_root is not None and traces and soname not in traces:
        # A diversion can name a versioned file while the trace names its public SONAME.
        soname = _diversion_check("resolver", _diversion_elf_soname, provided)
        if (_DIVERSION_SONAME.fullmatch(soname) is None
                or _diversion_check("resolver", _diversion_system_library,
                                    str(PurePosixPath(original).with_name(soname))) != provided):
            raise _diversion_failed("resolver-provider", detail="soname-alias", stage="resolver")
    bundle_matched = _verify_diversion_candidates(
        traces.get(soname, ()), soname=soname, provided=provided,
        app_root=app_root, elf_paths=elf_paths, bundled_sonames=bundled_sonames,
    )
    from_line = f"diversion by {package} from: {original}"
    to_line = f"diversion by {package} to: {archive}"
    owner = _diversion_owner(str(provided), from_line, to_line)
    if original != str(provided):
        historical = _diversion_owner(original, from_line, to_line, alias_only=merged_alias)
        if historical is not None and historical != owner:
            raise _diversion_failed("library-owner")
    owner_spec = _installed_ubuntu_package(owner, checked)
    provider_package = owner_spec.split(":", 1)[0]
    evidence["provider"] = provider_package
    _diversion_check("original", _diversion_elf, provided, soname)
    recorded_paths = {str(provided).lstrip("/"), original.lstrip("/")}
    _diversion_check("original", _diversion_library_checksum, provided, owner_spec, recorded_paths)
    evidence["soname"] = soname
    if archived is not None:
        _diversion_check("archive", _diversion_elf, archived, soname)
        _diversion_check("archive", _diversion_library_checksum, archived, owner_spec, recorded_paths)
    if provider_package not in dependencies:
        # Only the exact local self-dependency observed for identical bytes may be replaced.
        local_providers = () if local_shlibs is None else local_shlibs.get(soname, ())
        if (explicit_providers is None or not bundle_matched
                or set(local_providers).isdisjoint(("", owner, owner_spec, provider_package))):
            raise _diversion_failed("missing-provider-dependency")
        explicit_providers.add(provider_package)
    return provider_package, soname


def _verify_dpkg_diversions(pairs, stdout, dependencies, *, app_root=None, elf_paths=frozenset(),
                            bundled_sonames=(), explicit_providers=None):
    traces = {}
    local_shlibs = {}
    records = stdout.splitlines()
    lookup = re.compile(
        rf"dpkg-shlibdeps: debug:  Looking up shlibs dependency of ([A-Za-z0-9_+.-]+) "
        rf"provided by '({_DEBIAN_PACKAGE_SPEC})?'"
    )
    for index, line in enumerate(records):
        match = re.fullmatch(r"dpkg-shlibdeps: debug: Library ([A-Za-z0-9_+.-]+) found in (.+)", line)
        if match is not None:
            traces.setdefault(match[1], set()).add(match[2])
        elif (explicit_providers is not None and index + 1 < len(records)
              and records[index + 1] == "dpkg-shlibdeps: debug:  Found shadowplayer in debian/shlibs.local"):
            match = lookup.fullmatch(line)
            if match is not None:
                local_shlibs.setdefault(match[1], set()).add(match[2] or "")
    checked = {}
    proved = set()
    pending_providers = None if explicit_providers is None else set()
    failures = _DpkgFailures()
    for (package, original, archive), line in pairs.items():
        evidence = {}
        try:
            proved.add(_verify_dpkg_diversion(
                package, original, archive, traces, dependencies, checked, evidence,
                app_root=app_root, elf_paths=elf_paths, bundled_sonames=bundled_sonames,
                local_shlibs=local_shlibs, explicit_providers=pending_providers,
            ))
        except LinuxBuildError as error:
            # Names appear only after their package or file proof succeeds.
            verified = tuple(
                f"{key}={evidence[key]}" for key in ("diverter", "provider", "soname")
                if key in evidence
            )
            context = " ".join((f"line={line}", *verified))
            failures.add((str(error), verified), f"{error} ({context}).")
    failures.fail_if_present()
    if explicit_providers is not None:
        explicit_providers.update(pending_providers)
    return proved


def _debian_dependencies(app_root: Path, workspace: Path) -> str:
    control_dir = workspace / "debian"
    control_dir.mkdir()
    source_control = (
        "Source: shadowplayer\n"
        "Section: games\n"
        "Priority: optional\n"
        "Maintainer: KingsleyHK0323 <kingsleygithub@outlook.com>\n"
        "Standards-Version: 4.6.2\n"
        "\n"
        "Package: shadowplayer\n"
        "Architecture: any\n"
        f"Description: {PRODUCT_VERSION_LABEL}\n"
        " Noncommercial desktop game-learning application.\n"
    )
    _write_exclusive(control_dir / "control", source_control.encode("utf-8"))
    elf_files, sonames = _elf_inventory(app_root)
    library_dirs = sorted({str(path.parent) for path in elf_files})
    if sonames:
        local_keys = {}
        for soname in sonames:
            key = _shlibs_local_key(soname)
            previous = local_keys.get(key)
            if previous is not None and previous != soname:
                raise LinuxBuildError("Bundled ELF SONAMEs collide in the Debian shlibs table.")
            local_keys[key] = soname
        local_shlibs = "".join(
            f"{library} {version} shadowplayer\n"
            for library, version in sorted(local_keys)
        )
        _write_exclusive(control_dir / "shlibs.local", local_shlibs.encode("utf-8"))
    # One verbose level forces dpkg to report each missing symbol on stderr.
    # The accompanying debug output on stdout is never forwarded.
    command = ["dpkg-shlibdeps", "-v", "-O", "-xshadowplayer"]
    command.extend(f"-e{path}" for path in elf_files)
    command.extend(f"-l{directory}" for directory in library_dirs)
    # Keep setup-python and the host loader environment out of dpkg's library search.
    environment = {name: value for name, value in os.environ.items() if not name.startswith("LD_")}
    environment["LC_ALL"] = "C"
    try:
        result = subprocess.run(command, cwd=workspace, env=environment,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                errors="replace", check=False)
    except OSError:
        raise LinuxBuildError("The ELF dependency resolver could not be started.") from None
    # The verbose tool output is captured and only examined within these byte limits.
    for stream, limit in ((result.stdout, MAX_ELF_RESOLVER_STDOUT),
                          (result.stderr, MAX_ELF_RESOLVER_STDERR)):
        if len(stream) > limit or len(stream.encode("utf-8", errors="replace")) > limit:
            raise LinuxBuildError("The ELF resolver diagnostic output exceeds its limit.")
    stderr_records = tuple(line for line in result.stderr.splitlines() if line.strip())
    if (len(stderr_records) > MAX_ELF_DIAGNOSTIC_LINES
            or any(len(line) > MAX_ELF_DIAGNOSTIC_LINE for line in stderr_records)):
        raise LinuxBuildError("The ELF resolver diagnostic structure exceeds its limit.")
    stderr_lines = tuple(line.strip() for line in stderr_records)
    fatal_diagnostics = (
        ("missing-library", ("cannot find library", "can't find library", "couldn't find library",
                             "unknown library")),
        ("missing-dependency-info", ("no dependency information found",)),
        ("missing-symbol-information", ("cannot extract symbols", "could not extract symbols",
                                        "unresolved")),
    )
    failures = _DpkgFailures()
    preflight_errors = set()
    for line_number, line in enumerate(stderr_lines, start=1):
        skipped = _DPKG_SUPPRESSED_WARNINGS.fullmatch(line)
        if skipped is not None:
            count = int(skipped.group("count"))
            reported_count = count if count <= MAX_ELF_DIAGNOSTIC_LINES else "above-limit"
            failures.add(
                "skipped-warnings",
                "The ELF dependency resolver suppressed symbol warnings "
                f"(kind=skipped-warnings line={line_number} count={reported_count}).",
            )
            preflight_errors.add(line_number)
            continue
        folded = line.casefold()
        for reason, fragments in fatal_diagnostics:
            if any(fragment in folded for fragment in fragments):
                _kind, _code, detail = _dpkg_public_diagnostic(line, sonames)
                failures.add(
                    ("dependency-failure", reason, detail),
                    "The ELF dependency resolver did not produce a clean result "
                    f"(kind=dependency-failure line={line_number} reason={reason}). {detail}",
                )
                preflight_errors.add(line_number)
    if result.returncode != 0:
        failures.add(
            "tool-exit",
            "The ELF dependency resolver did not produce a clean result "
            f"(kind=tool-exit code={result.returncode} stderr-lines={len(stderr_lines)}).",
        )
    if failures.messages:
        for line_number, line in enumerate(stderr_lines, start=1):
            if (line_number not in preflight_errors
                    and _DPKG_REDUNDANT_DEPENDENCY.fullmatch(line) is None
                    and _DPKG_UNVERSIONED_SONAME.fullmatch(line) is None
                    and not any(pattern.fullmatch(line) for _kind, pattern in _DPKG_SYMBOL_WARNINGS)):
                failures.add_unclassified(line, line_number, sonames)
        failures.fail_if_present()

    diversion_pairs, diversion_lines = _dpkg_diversion_blocks(stderr_records)
    if len(diversion_pairs) > MAX_DPKG_DIVERSION_PAIRS:
        raise _diversion_failed("record-limit")
    readelf = shutil.which("readelf")
    if readelf is None:
        raise LinuxBuildError("The Ubuntu runner is missing readelf.")
    canonical_root = app_root.resolve(strict=True)
    elf_paths = frozenset(path.resolve(strict=True) for path in elf_files)
    python_exports = None
    runtime_table_failed = False
    symbol_tables = {}
    accepted_python_api_warnings = {"public": 0, "plugin": 0}
    unversioned_soname_advisories = 0
    redundant_dependency_advisories = 0
    for line_number, line in enumerate(stderr_lines, start=1):
        if line_number in diversion_lines:
            continue
        if _DPKG_REDUNDANT_DEPENDENCY.fullmatch(line) is not None:
            redundant_dependency_advisories += 1
            continue
        unversioned_warning = _DPKG_UNVERSIONED_SONAME.fullmatch(line)
        if unversioned_warning is not None:
            soname = unversioned_warning.group("soname")
            # dpkg also recognizes <name>-<version>.so as a versioned SONAME.
            if soname not in sonames or _SHLIBS_HYPHEN_SONAME.fullmatch(soname) is not None:
                _kind, _code, detail = _dpkg_public_diagnostic(line, sonames)
                failures.add(
                    ("soname", detail),
                    "The ELF resolver reported an unverified SONAME advisory "
                    f"(kind=soname line={line_number} reason=unproven-unversioned-soname). {detail}",
                )
            else:
                unversioned_soname_advisories += 1
            continue
        for kind, pattern in _DPKG_SYMBOL_WARNINGS:
            match = pattern.fullmatch(line)
            if match is not None:
                break
        else:
            failures.add_unclassified(line, line_number, sonames)
            continue

        path = Path(match.group("path"))
        if not path.is_absolute():
            path = workspace / path
        if not path.is_relative_to(canonical_root) or path not in elf_paths or path.suffix != ".so":
            reason = "unverified-extension-path"
            failures.add((kind, reason), _unproven_symbol(kind, line_number, reason))
            continue

        symbol = match.group("symbol")
        verified_symbol = None
        if not symbol.startswith(("Py", "_Py")):
            reason = "not-cpython-api"
        else:
            if python_exports is None and not runtime_table_failed:
                try:
                    python_exports = _bundled_python_api_exports(elf_paths, readelf)
                except LinuxBuildError:
                    runtime_table_failed = True
            if runtime_table_failed:
                reason = "runtime-symbol-table"
            elif symbol not in python_exports:
                reason = "no-runtime-export"
            else:
                verified_symbol = symbol
                if path not in symbol_tables:
                    try:
                        symbol_tables[path] = _readelf_dynamic_symbols(path, readelf)
                    except LinuxBuildError:
                        symbol_tables[path] = None
                tables = symbol_tables[path]
                if tables is None:
                    reason = "extension-symbol-table"
                else:
                    defined, undefined = tables
                    if not any(re.fullmatch(r"PyInit_[A-Za-z0-9_]+", name) for name in defined):
                        reason = "no-extension-entry-point"
                    elif symbol not in undefined:
                        reason = "no-undefined-reference"
                    else:
                        accepted_python_api_warnings[kind] += 1
                        continue
        failures.add(
            (kind, reason),
            _unproven_symbol(kind, line_number, reason, verified_component=True,
                             verified_symbol=verified_symbol),
        )
    failures.fail_if_present()
    fields = [line[len("shlibs:Depends="):] for line in result.stdout.splitlines()
              if line.startswith("shlibs:Depends=")]
    if len(fields) != 1 or not fields[0].strip():
        raise LinuxBuildError("The ELF runtime dependencies could not be resolved.")
    dependencies = fields[0].strip()
    parts = [part.strip() for part in dependencies.split(",")]
    package_name = r"[a-z0-9][a-z0-9+.-]*"
    relation = r"(?: \((?:>=|<=|=|>>|<<) [A-Za-z0-9.+:~ -]+\))?"
    if any(re.fullmatch(package_name + relation, part) is None for part in parts):
        raise LinuxBuildError("The ELF dependency resolver returned an invalid Debian field.")
    included_names = {part.split(" ", maxsplit=1)[0] for part in parts}
    diversion_providers = set()
    if diversion_pairs:
        proved = _verify_dpkg_diversions(
            diversion_pairs, result.stdout, included_names, app_root=canonical_root,
            elf_paths=elf_paths, bundled_sonames=sonames, explicit_providers=diversion_providers,
        )
        names = ", ".join(f"{package}/{soname}" for package, soname in sorted(proved)[:MAX_ELF_REPORTED_REASONS])
        sys.stderr.write(f"dpkg-shlibdeps verified system library diversions: {len(proved)} ({names}).\n")
    explicit = []
    for package in dict.fromkeys((*EXPLICIT_RUNTIME_DEPENDENCIES, *sorted(diversion_providers))):
        if re.fullmatch(package_name, package) is None:
            raise LinuxBuildError("An explicit Linux runtime dependency is invalid.")
        if package not in included_names:
            explicit.append(package)
    if redundant_dependency_advisories:
        sys.stderr.write(
            f"dpkg-shlibdeps redundant-dependency advisories: {redundant_dependency_advisories}.\n"
        )
    if any(accepted_python_api_warnings.values()):
        sys.stderr.write(
            "dpkg-shlibdeps verified bundled CPython API advisories "
            f"(public={accepted_python_api_warnings['public']} "
            f"plugin={accepted_python_api_warnings['plugin']} "
            f"extensions={len(symbol_tables)}).\n"
        )
    if unversioned_soname_advisories:
        sys.stderr.write(
            f"dpkg-shlibdeps verified unversioned bundled SONAME advisories: "
            f"{unversioned_soname_advisories}.\n"
        )
    return ", ".join(parts + explicit)


def _desktop_entry() -> bytes:
    value = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=ShadowPlayer\n"
        f"Comment={PRODUCT_VERSION_LABEL}\n"
        "Exec=/usr/bin/shadowplayer\n"
        "Icon=/opt/shadowplayer/_internal/shadowplayer_worker/assets/shadowplayer-app-icon.png\n"
        "Terminal=false\n"
        "Categories=Game;Utility;\n"
        "StartupNotify=true\n"
    )
    return value.encode("utf-8")


def _previous_deb_manifest():
    """Read only the pinned original package supplied by the hosted build."""
    try:
        path = upgrade_guard.pinned_file(Path(os.environ["SHADOWPLAYER_PREVIOUS_DEB"]), "deb")
        entries = upgrade_guard.read_deb_manifest(path)
        upgrade_guard.pinned_file(path, "deb")
        return entries
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        raise LinuxBuildError("The pinned previous Debian package could not be verified.") from None


def _upgrade_guard_source() -> bytes:
    return _read_regular(Path(__file__).with_name("upgrade_guard.py"), limit=128 * 1024)


def _debian_package(app_root: Path, output_path: Path, work_root: Path, previous_manifest=None) -> None:
    if not previous_manifest:
        raise LinuxBuildError("A verified previous Debian package manifest is required.")
    package_root = work_root / "package-root"
    installed_root = package_root / "opt" / "shadowplayer"
    try:
        shutil.copytree(app_root, installed_root, symlinks=True, copy_function=shutil.copy2)
    except OSError:
        raise LinuxBuildError("The Debian runtime payload could not be staged.") from None
    debian_control = package_root / "DEBIAN" / "control"
    debian_control.parent.mkdir()
    guard_source = _upgrade_guard_source().decode("utf-8")
    preinst = (
        "#!/usr/bin/python3\n" + guard_source
        + "\nimport sys\ntry:\n    deb_preinst(sys.argv[1:], " + repr(previous_manifest)
        + ")\nexcept Exception:\n    print('ShadowPlayer installation stopped; "
          "the existing installation was not approved for replacement.', file=sys.stderr)"
          "\n    raise SystemExit(1)\n"
    )
    _write_exclusive(debian_control.parent / "preinst", preinst.encode("utf-8"), mode=0o755)
    dependency_workspace = work_root / "dependency-scan"
    dependency_workspace.mkdir()
    dependencies = _debian_dependencies(installed_root, dependency_workspace)
    license_data = _read_regular(installed_root / "LICENSE", limit=2 * 1024 * 1024)
    docs = package_root / "usr" / "share" / "doc" / "shadowplayer"
    docs.mkdir(parents=True)
    _write_exclusive(docs / "copyright", license_data)
    launcher = package_root / "usr" / "bin" / "shadowplayer"
    launcher.parent.mkdir(parents=True)
    launcher.symlink_to("/opt/shadowplayer/ShadowPlayer")
    desktop = package_root / "usr" / "share" / "applications" / "shadowplayer.desktop"
    desktop.parent.mkdir(parents=True)
    _write_exclusive(desktop, _desktop_entry())
    installed_size = sum(path.stat().st_size for path in installed_root.rglob("*")
                         if path.is_file() and not path.is_symlink())
    control = (
        "Package: shadowplayer\n"
        f"Version: {VERSION}\n"
        f"Architecture: {ARCHITECTURE}\n"
        "Pre-Depends: python3\n"
        "Maintainer: KingsleyHK0323 <kingsleygithub@outlook.com>\n"
        "Section: games\n"
        "Priority: optional\n"
        f"Installed-Size: {(installed_size + 1023) // 1024}\n"
        f"Depends: {dependencies}\n"
        f"Description: {PRODUCT_VERSION_LABEL}\n"
        " Noncommercial desktop game-learning application.\n"
    )
    _write_exclusive(debian_control, control.encode("utf-8"))
    environment = dict(os.environ)
    environment["SOURCE_DATE_EPOCH"] = "0"
    try:
        result = subprocess.run(
            ["dpkg-deb", "--build", "--root-owner-group", str(package_root), str(output_path)],
            cwd=work_root, env=environment, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", check=False,
        )
    except OSError:
        raise LinuxBuildError("The Debian archive could not be built.") from None
    if result.returncode != 0 or result.stderr.strip() or not _regular_file(output_path):
        raise LinuxBuildError("The Debian archive did not build cleanly.")
    try:
        identity = subprocess.run(
            ["dpkg-deb", "--field", str(output_path), "Package", "Version", "Architecture", "Depends"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", check=False,
        )
        contents = subprocess.run(
            ["dpkg-deb", "--contents", str(output_path)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", check=False,
        )
    except OSError:
        raise LinuxBuildError("The Debian archive could not be inspected.") from None
    if (identity.returncode != 0 or identity.stderr.strip()
            or identity.stdout.splitlines() != [
                "Package: shadowplayer", f"Version: {VERSION}",
                f"Architecture: {ARCHITECTURE}", f"Depends: {dependencies}",
            ]
            or contents.returncode != 0 or contents.stderr.strip()):
        raise LinuxBuildError("The Debian archive identity or contents are invalid.")
    required_members = (
        "./opt/shadowplayer/ShadowPlayer",
        "./opt/shadowplayer/ShadowPlayerEngine",
        "./opt/shadowplayer/ShadowPlayerPractice",
        "./opt/shadowplayer/_internal/",
        "./usr/bin/shadowplayer -> /opt/shadowplayer/ShadowPlayer",
        "./usr/share/applications/shadowplayer.desktop",
    )
    if any(member not in contents.stdout for member in required_members):
        raise LinuxBuildError("The Debian archive is missing its required installed paths.")


def _safe_archive_name(name: str) -> bool:
    pure = PurePosixPath(name)
    return (
        bool(name)
        and "\\" not in name
        and ":" not in name
        and not pure.is_absolute()
        and pure.as_posix() == name
        and all(part not in ("", ".", "..") for part in pure.parts)
        and pure.parts[0] == "ShadowPlayer"
    )


def _write_tarball(app_root: Path, output_path: Path) -> None:
    entries = _tree_entries(app_root)
    try:
        with output_path.open("xb") as raw_stream:
            with gzip.GzipFile(fileobj=raw_stream, mode="wb", filename="", mtime=0) as gzip_stream:
                with tarfile.open(fileobj=gzip_stream, mode="w", format=tarfile.PAX_FORMAT) as archive:
                    directory_info = tarfile.TarInfo("ShadowPlayer")
                    directory_info.type = tarfile.DIRTYPE
                    directory_info.mode = 0o755
                    directory_info.uid = 0
                    directory_info.gid = 0
                    directory_info.uname = "root"
                    directory_info.gname = "root"
                    directory_info.mtime = 0
                    archive.addfile(directory_info)
                    helper = _upgrade_guard_source() + (
                        b'\nif __name__ == "__main__":\n    raise SystemExit(main_tar())\n'
                    )
                    helper_info = tarfile.TarInfo("ShadowPlayer/upgrade.py")
                    helper_info.mode = 0o644
                    helper_info.uid = helper_info.gid = 0
                    helper_info.uname = helper_info.gname = "root"
                    helper_info.mtime = 0
                    helper_info.size = len(helper)
                    archive.addfile(helper_info, io.BytesIO(helper))
                    for relative, path, kind, _size in entries:
                        member_name = "ShadowPlayer/" + relative
                        if not _safe_archive_name(member_name):
                            raise LinuxBuildError("The Linux archive contains an unsafe member path.")
                        info = archive.gettarinfo(str(path), arcname=member_name)
                        info.uid = 0
                        info.gid = 0
                        info.uname = "root"
                        info.gname = "root"
                        info.mtime = 0
                        if kind == "directory":
                            info.mode = 0o755
                            archive.addfile(info)
                        elif kind == "symlink":
                            target = os.readlink(path)
                            if Path(target).is_absolute():
                                raise LinuxBuildError("The Linux archive contains an absolute symlink.")
                            info.mode = 0o777
                            archive.addfile(info)
                        elif kind == "file":
                            info.mode = 0o755 if relative in (
                                "ShadowPlayer", "ShadowPlayerEngine", "ShadowPlayerPractice",
                                "VideoTools/ffmpeg", "VideoTools/ffprobe",
                            ) else 0o644
                            with path.open("rb") as source:
                                archive.addfile(info, source)
                        else:
                            raise LinuxBuildError("The Linux archive contains an unsupported file type.")
            raw_stream.flush()
            os.fsync(raw_stream.fileno())
    except FileExistsError:
        raise LinuxBuildError("The Linux archive output already exists.") from None
    except LinuxBuildError:
        raise
    except (OSError, tarfile.TarError):
        raise LinuxBuildError("The Linux archive could not be written.") from None
    if not _regular_file(output_path):
        raise LinuxBuildError("The Linux archive output is unavailable.")
    try:
        with tarfile.open(output_path, mode="r:gz") as archive:
            members = archive.getmembers()
    except (OSError, tarfile.TarError):
        raise LinuxBuildError("The Linux archive could not be read back.") from None
    if not members or any(not _safe_archive_name(item.name) for item in members):
        raise LinuxBuildError("The Linux archive failed path validation.")
    if any(item.islnk() for item in members):
        raise LinuxBuildError("The Linux archive contains a hard link.")
    for item in members:
        if item.issym():
            target = PurePosixPath(item.linkname)
            if target.is_absolute() or ".." in target.parts:
                raise LinuxBuildError("The Linux archive contains an unsafe link target.")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            while True:
                block = stream.read(1024 * 1024)
                if not block:
                    break
                digest.update(block)
    except OSError:
        raise LinuxBuildError("A final Linux package could not be hashed.") from None
    return digest.hexdigest()


def _run_packager(source_root: Path, spec_dir: Path, commit: str,
                  runner_temp: Path, output_dir: Path) -> None:
    _require_build_tools()
    required = _required_inputs(source_root, spec_dir)
    _verify_pinned_distributions()
    previous_manifest = _previous_deb_manifest()
    output_dir.mkdir(mode=0o755)
    with tempfile.TemporaryDirectory(prefix="shadowplayer-linux-build-", dir=runner_temp) as raw_work:
        work_root = Path(raw_work)
        marker = work_root / "build-commit.txt"
        _write_exclusive(marker, commit.encode("ascii") + b"\n")
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        environment.pop("PYTHONHOME", None)
        environment["PYTHONNOUSERSITE"] = "1"
        environment["PYINSTALLER_CONFIG_DIR"] = str(work_root / "pyinstaller-config")
        environment["SHADOWPLAYER_BUILD_COMMIT"] = commit
        environment["SHADOWPLAYER_BUILD_COMMIT_FILE"] = str(marker)
        try:
            result = subprocess.run(
                [
                    sys.executable, "-m", "PyInstaller", "--noconfirm",
                    "--distpath", str(work_root / "dist"),
                    "--workpath", str(work_root / "pyinstaller-work"),
                    str(required["spec"]),
                ],
                cwd=source_root, env=environment, stdin=subprocess.DEVNULL, check=False,
            )
        except OSError:
            raise LinuxBuildError("PyInstaller could not be started.") from None
        if result.returncode != 0:
            raise LinuxBuildError("PyInstaller failed to create the Linux one-folder payload.")
        app_root = work_root / "dist" / "ShadowPlayer"
        if not app_root.is_dir() or _is_reparse(app_root):
            raise LinuxBuildError("The PyInstaller one-folder output is unavailable.")
        license_data = _read_regular(required["license"], limit=2 * 1024 * 1024)
        _write_exclusive(app_root / "LICENSE", license_data)
        _prepare_notices(app_root / "ThirdPartyNotices")
        _stage_native_desktop(app_root, runner_temp)
        _stage_video_tools(app_root, runner_temp)
        _validate_payload(app_root, commit)
        _debian_package(app_root, output_dir / DEB_FILENAME, work_root, previous_manifest)
        _write_tarball(app_root, output_dir / TAR_FILENAME)
    package_files = (output_dir / DEB_FILENAME, output_dir / TAR_FILENAME)
    lines = [f"{_sha256(path)}  {path.name}" for path in package_files]
    _write_exclusive(output_dir / CHECKSUM_FILENAME, ("\n".join(lines) + "\n").encode("ascii"))
    actual_names = {path.name for path in output_dir.iterdir()}
    if actual_names != {DEB_FILENAME, TAR_FILENAME, CHECKSUM_FILENAME}:
        raise LinuxBuildError("The Linux distribution directory contains unexpected files.")


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if (len(arguments) != 4 or arguments[0] != "--commit" or arguments[2] != "--output"
            or re.fullmatch(r"[0-9a-f]{40}", arguments[1]) is None):
        sys.stderr.write(
            "Usage: python packaging/linux/build.py --commit <40-lowercase-sha> "
            "--output <new-dist-dir>\n"
        )
        return 2
    commit = arguments[1]
    try:
        runner_temp = _runner_identity()
        expected_commit = os.environ.get("GITHUB_SHA")
        if expected_commit != commit:
            raise LinuxBuildError("The requested commit differs from the GitHub runner revision.")
        output_dir = _output_path(arguments[3], runner_temp)
        source_root = Path(__file__).resolve().parents[2]
        spec_dir = Path(__file__).resolve().parent
        if _is_reparse(source_root) or _is_reparse(spec_dir):
            raise LinuxBuildError("The checked-out source or Linux packaging path is unsafe.")
        _run_packager(source_root, spec_dir, commit, runner_temp, output_dir)
    except LinuxBuildError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    sys.stdout.write(
        f"Created {DEB_FILENAME}, {TAR_FILENAME}, and {CHECKSUM_FILENAME} "
        "for the verified GitHub source revision.\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_linux_packaging
# OpenAI-Codex_LinuxPack
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_DualFix07_SC04
# Signature: OpenAI-Codex_Snapshot102_SC04
# Signature: OpenAI-Codex_SourceCode04_Snap110Linux01

# Signature: OpenAI-Codex_LinuxPack
# OpenAI-Codex_VideoPackLinux
