"""Fetch and install the fixed Linux build wheels from verified PyPI metadata."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    ProxyHandler,
    Request,
    build_opener,
)


PYTHON_VERSION = (3, 14, 11)
MAX_METADATA_BYTES = 8 * 1024 * 1024
MAX_WHEEL_BYTES = 256 * 1024 * 1024
MAX_TOTAL_WHEEL_BYTES = 512 * 1024 * 1024
USER_AGENT = "ShadowPlayer-Linux-Packaging/1.1.1"

PINNED_WHEELS = (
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


class DependencyError(RuntimeError):
    """A fixed build-dependency validation failure."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def _github_runner_root() -> Path:
    if (os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.environ.get("RUNNER_OS") != "Linux"
            or os.environ.get("RUNNER_ARCH") != "X64"):
        raise DependencyError("A GitHub-hosted Linux x86-64 runner is required.")
    if sys.platform != "linux" or platform.machine().casefold() not in ("x86_64", "amd64"):
        raise DependencyError("The build host must be Linux x86-64.")
    if tuple(sys.version_info[:3]) != PYTHON_VERSION or sys.maxsize <= 2**32:
        raise DependencyError("The build requires 64-bit CPython 3.14.11.")
    if sys.prefix == sys.base_prefix:
        raise DependencyError("The pinned wheels require a fresh isolated Python environment.")
    if not hasattr(platform, "freedesktop_os_release"):
        raise DependencyError("The Ubuntu runner identity is unavailable.")
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        raise DependencyError("The Ubuntu runner identity is unavailable.") from None
    if release.get("ID") != "ubuntu" or release.get("VERSION_ID") != "24.04":
        raise DependencyError("The build target is Ubuntu 24.04 x86-64.")
    runner_temp_value = os.environ.get("RUNNER_TEMP")
    if not runner_temp_value:
        raise DependencyError("The GitHub runner temporary directory is unavailable.")
    runner_temp = Path(runner_temp_value)
    try:
        info = runner_temp.lstat()
        if (runner_temp.is_symlink()
                or bool(getattr(info, "st_file_attributes", 0) & 0x400)
                or not runner_temp.is_dir()):
            raise DependencyError("The GitHub runner temporary directory is unsafe.")
        return runner_temp.resolve(strict=True)
    except OSError:
        raise DependencyError("The GitHub runner temporary directory is unavailable.") from None


def _validate_url(url: str, expected_host: str) -> None:
    if not isinstance(url, str) or len(url) > 4096:
        raise DependencyError("PyPI returned an invalid artifact URL.")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        raise DependencyError("PyPI returned an invalid artifact URL.") from None
    if (parsed.scheme != "https" or parsed.hostname != expected_host
            or parsed.username is not None or parsed.password is not None
            or port is not None or parsed.query or parsed.fragment
            or not parsed.path.startswith("/")):
        raise DependencyError("PyPI returned an untrusted artifact URL.")


def _read_https(url: str, expected_host: str, limit: int) -> bytes:
    _validate_url(url, expected_host)
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with opener.open(request, timeout=30) as response:
            if response.geturl() != url or response.status != 200:
                raise DependencyError("The official PyPI response was redirected or invalid.")
            content_length = response.headers.get("Content-Length")
            if content_length is not None:
                if not content_length.isdecimal() or int(content_length) > limit:
                    raise DependencyError("The official PyPI response exceeded its size limit.")
            data = response.read(limit + 1)
    except DependencyError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError):
        raise DependencyError("The official PyPI resource could not be retrieved.") from None
    if not 0 < len(data) <= limit:
        raise DependencyError("The official PyPI response had an invalid size.")
    return data


def _reject_duplicate_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DependencyError("The PyPI metadata contains duplicate JSON keys.")
        result[key] = value
    return result


def _wheel_api():
    try:
        from pip._vendor.packaging.tags import sys_tags
        from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename
    except ImportError:
        raise DependencyError("The isolated pip wheel-tag API is unavailable.") from None
    return tuple(sys_tags()), canonicalize_name, parse_wheel_filename


def _select_pypi_wheel(project, version, filename, expected_digest, tag_api):
    tags, canonicalize_name, parse_wheel_filename = tag_api
    url = f"https://pypi.org/pypi/{quote(project, safe='')}/{quote(version, safe='')}/json"
    raw = _read_https(url, "pypi.org", MAX_METADATA_BYTES)
    try:
        document = json.loads(raw.decode("utf-8", errors="strict"),
                              object_pairs_hook=_reject_duplicate_pairs)
    except DependencyError:
        raise
    except (UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        raise DependencyError("The official PyPI metadata is invalid.") from None
    info = document.get("info") if isinstance(document, dict) else None
    if not isinstance(info, dict) or info.get("version") != version:
        raise DependencyError("The official PyPI version metadata does not match the pin.")
    files = document.get("urls")
    if not isinstance(files, list):
        raise DependencyError("The official PyPI wheel list is unavailable.")
    matches = [item for item in files if isinstance(item, dict) and item.get("filename") == filename]
    if len(matches) != 1:
        raise DependencyError("The exact pinned wheel is unavailable from official PyPI.")
    item = matches[0]
    if item.get("packagetype") != "bdist_wheel" or type(item.get("yanked")) is not bool or item["yanked"]:
        raise DependencyError("The pinned PyPI artifact is not an eligible wheel.")
    digest_record = item.get("digests")
    if not isinstance(digest_record, dict):
        raise DependencyError("The pinned PyPI wheel has no digest metadata.")
    metadata_digest = digest_record.get("sha256")
    if (not isinstance(metadata_digest, str)
            or re.fullmatch(r"[0-9a-f]{64}", metadata_digest) is None
            or metadata_digest != expected_digest):
        raise DependencyError("The official PyPI wheel digest differs from the fixed pin.")
    size = item.get("size")
    if type(size) is not int or not 0 < size <= MAX_WHEEL_BYTES:
        raise DependencyError("The official PyPI wheel size is invalid.")
    wheel_url = item.get("url")
    _validate_url(wheel_url, "files.pythonhosted.org")
    try:
        wheel_name, wheel_version, _build, wheel_tags = parse_wheel_filename(filename)
    except (TypeError, ValueError):
        raise DependencyError("The pinned wheel filename is invalid.") from None
    if (canonicalize_name(str(wheel_name)) != canonicalize_name(project)
            or str(wheel_version) != version or not wheel_tags.intersection(tags)):
        raise DependencyError("The pinned wheel is not compatible with Ubuntu 24.04 x86-64.")
    return wheel_url, size, metadata_digest


def _download_verified_wheel(project, filename, url, expected_size, expected_digest, wheelhouse):
    target = wheelhouse / filename
    digest = hashlib.sha256()
    written = 0
    try:
        with target.open("xb") as stream:
            opener = build_opener(ProxyHandler({}), _NoRedirect())
            request = Request(url, headers={"User-Agent": USER_AGENT,
                                            "Accept": "application/octet-stream"})
            with opener.open(request, timeout=60) as response:
                if response.geturl() != url or response.status != 200:
                    raise DependencyError("The PyPI wheel download was redirected or invalid.")
                content_length = response.headers.get("Content-Length")
                if (content_length is not None
                        and (not content_length.isdecimal()
                             or int(content_length) != expected_size)):
                    raise DependencyError("The PyPI wheel size changed during download.")
                while True:
                    block = response.read(1024 * 1024)
                    if not block:
                        break
                    written += len(block)
                    if written > expected_size or written > MAX_WHEEL_BYTES:
                        raise DependencyError("The PyPI wheel exceeded its verified size.")
                    digest.update(block)
                    stream.write(block)
            stream.flush()
            os.fsync(stream.fileno())
    except DependencyError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError):
        raise DependencyError("The official PyPI wheel could not be downloaded.") from None
    if written != expected_size or digest.hexdigest() != expected_digest:
        raise DependencyError("The downloaded PyPI wheel failed its size or SHA-256 check.")
    return target


def install_fixed_wheels(runner_temp: Path) -> None:
    tag_api = _wheel_api()
    staged = []
    total_bytes = 0
    with tempfile.TemporaryDirectory(prefix="shadowplayer-linux-wheels-", dir=runner_temp) as raw_dir:
        wheelhouse = Path(raw_dir)
        for project, distribution_name, version, filename, expected_digest in PINNED_WHEELS:
            url, size, metadata_digest = _select_pypi_wheel(
                project, version, filename, expected_digest, tag_api,
            )
            total_bytes += size
            if total_bytes > MAX_TOTAL_WHEEL_BYTES:
                raise DependencyError("The pinned wheel set exceeds its size limit.")
            target = _download_verified_wheel(
                project, filename, url, size, metadata_digest, wheelhouse,
            )
            staged.append((target, distribution_name, version))
        command = [
            sys.executable, "-m", "pip", "--isolated", "install",
            "--disable-pip-version-check", "--no-deps", "--no-index",
            "--only-binary=:all:", *(str(target) for target, _name, _version in staged),
        ]
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, check=False)
        except OSError:
            raise DependencyError("The verified local wheels could not be installed.") from None
        if result.returncode != 0:
            raise DependencyError("The verified local wheels could not be installed.")
        for _target, distribution_name, version in staged:
            try:
                installed = importlib.metadata.version(distribution_name)
            except importlib.metadata.PackageNotFoundError:
                raise DependencyError("A pinned build wheel was not installed.") from None
            if installed != version:
                raise DependencyError("An installed build wheel does not match its version pin.")


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments:
        sys.stderr.write("Usage: python packaging/linux/dependencies.py\n")
        return 2
    try:
        runner_temp = _github_runner_root()
        install_fixed_wheels(runner_temp)
    except DependencyError as error:
        sys.stderr.write(f"{error}\n")
        return 2
    sys.stdout.write("Verified pinned Linux build wheels from official PyPI metadata.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_linux_packaging
# Signature: OpenAI-Codex_Snapshot102_SC04
# Signature: OpenAI-Codex_SourceCode04_Snap110Linux01
