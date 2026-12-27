"""Bind a synthetic updater handoff to the exact hosted installation artifacts.

OpenAI-Codex_GitHubREPOManager02
OpenAI-Codex_SourceCode03
OpenAI-Codex_SourceCode02
"""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch


REPOSITORY = "KingsleyHK0323/ShadowPlayer"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=100"
DOWNLOAD_ROOT = f"https://github.com/{REPOSITORY}/releases/download"
CURRENT_TAG = "Snapshot-v1.0.1"
CANDIDATE_TAG = "Snapshot-v1.0.2"
CANDIDATE_VERSION = "1.0.2"
PACKAGE_LIMIT = 1024 * 1024 * 1024
SHA256 = re.compile(r"[0-9a-f]{64}")
REPARSE_POINT = 0x400


class ProofError(RuntimeError):
    """The hosted handoff could not be proven."""


class UnprotectedRunnerTemp(ProofError):
    """The Linux runner cannot host a protected native handoff."""


@dataclass(frozen=True)
class PackageSet:
    platform: str
    job: str
    directory_prefix: str
    primary: str
    secondary: str
    sums: str
    kinds: tuple[str, ...]


WINDOWS = PackageSet(
    "windows", "build", "shadowplayer-installers", "ShadowPlayer_1.0.2_x64_en-US.msi",
    "ShadowPlayer_1.0.2_x64-setup.exe", "SHA256SUMS.txt", ("setup",),
)
LINUX = PackageSet(
    "linux", "linux-exchange-package", "shadowplayer-linux-dist", "ShadowPlayer_1.0.2_amd64.deb",
    "ShadowPlayer_1.0.2_linux-x86_64.tar.gz", "SHA256SUMS-linux-x86_64.txt", ("deb", "tar"),
)


@dataclass(frozen=True)
class Asset:
    name: str
    size: int
    sha256: str

    @property
    def url(self):
        return f"{DOWNLOAD_ROOT}/{CANDIDATE_TAG}/{self.name}"

    def metadata(self):
        return {
            "name": self.name, "size": self.size, "digest": "sha256:" + self.sha256,
            "browser_download_url": self.url,
        }


def _require(condition):
    if not condition:
        raise ProofError("The candidate handoff could not be verified.")


def _plain_directory(path):
    _require(path.is_absolute() and not path.drive.startswith("\\\\") and ".." not in path.parts)
    for component in reversed((path, *path.parents)):
        info = component.lstat()
        _require(stat.S_ISDIR(info.st_mode)
                 and not getattr(info, "st_file_attributes", 0) & REPARSE_POINT)


def _identity(info):
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
             and not getattr(info, "st_file_attributes", 0) & REPARSE_POINT)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _open_regular(path, limit):
    _plain_directory(path.parent)
    identity = _identity(path.lstat())
    _require(0 < identity[2] <= limit)
    stream = path.open("rb")
    try:
        _require(_identity(os.fstat(stream.fileno())) == identity
                 and _identity(path.lstat()) == identity)
    except (OSError, ProofError):
        stream.close()
        raise
    return stream, identity


def _measure(path):
    stream, identity = _open_regular(path, PACKAGE_LIMIT)
    with stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        _require(_identity(os.fstat(stream.fileno())) == identity
                 and _identity(path.lstat()) == identity)
    return Asset(path.name, identity[2], digest)


def _read_artifacts(root, config, expected_hashes):
    _plain_directory(root)
    _require({entry.name for entry in root.iterdir()} ==
             {config.primary, config.secondary, config.sums})
    packages = {name: _measure(root / name) for name in (config.primary, config.secondary)}
    _require(tuple(asset.sha256 for asset in packages.values()) == expected_hashes)
    expected_sums = "".join(f"{asset.sha256}  {asset.name}\n" for asset in packages.values())
    sum_path = root / config.sums
    stream, identity = _open_regular(sum_path, len(expected_sums))
    with stream:
        sums = stream.read(len(expected_sums) + 1)
        _require(_identity(os.fstat(stream.fileno())) == identity and _identity(sum_path.lstat()) == identity)
    _require(sums == expected_sums.encode("ascii"))
    checksum = Asset(config.sums, len(sums), hashlib.sha256(sums).hexdigest())
    return packages, checksum, sums


class LocalTransport:
    """Serve three fixed updater requests entirely from the verified artifact set."""

    def __init__(self, root, packages, checksum, sums, selected):
        self._selected_path = root / selected.name
        self._selected = selected
        self._routes = (RELEASES_API, checksum.url, selected.url)
        release = {
            "tag_name": CANDIDATE_TAG, "name": "Snapshot Version 1.0.2",
            "draft": False, "prerelease": False,
            "assets": [asset.metadata() for asset in (*packages.values(), checksum)],
        }
        self._metadata = json.dumps([release]).encode("ascii")
        self._sums = sums
        self.requests = 0

    def open(self, url):
        _require(self.requests < len(self._routes) and url == self._routes[self.requests])
        self.requests += 1
        if self.requests == 1:
            return io.BytesIO(self._metadata)
        if self.requests == 2:
            return io.BytesIO(self._sums)
        stream, identity = _open_regular(self._selected_path, self._selected.size)
        if identity[2] != self._selected.size:
            stream.close()
            raise ProofError("The selected artifact size changed.")
        return stream


def _expect_consent_denial(updates, operation):
    try:
        operation()
    except updates.UpdateError as error:
        _require(str(error) == "Explicit consent is required.")
        return
    raise ProofError("The updater accepted a refused operation.")


def _check_offer(updates, service, config, kind, transport, expected, handoff_started):
    def check(consent):
        return service.check(CURRENT_TAG, platform=config.platform, channel="snapshot",
                             kind=kind, consent=consent)

    _expect_consent_denial(updates, lambda: check(False))
    _require(transport.requests == 0 and not handoff_started())
    offer = check(True)
    expected_offer = updates.Offer(CANDIDATE_TAG, CANDIDATE_VERSION, "snapshot", config.platform, kind,
                                   expected.name, expected.size, expected.sha256, expected.url)
    _require(type(offer) is updates.Offer and offer == expected_offer and transport.requests == 2)
    return offer


def _prove(updates, runner_temp, config, kind, transport, expected):
    calls = []
    handoff = object()

    def spy(path, offer):
        _require(kind != "tar" and not calls)
        _require(_measure(path) == expected)
        calls.append((path, offer))
        return handoff

    service = updates.UpdateService(transport=transport, launcher=spy)

    offer = _check_offer(updates, service, config, kind, transport, expected, lambda: bool(calls))
    _require(not calls)

    with TemporaryDirectory(prefix="shadowplayer-candidate-handoff-", dir=runner_temp) as scratch:
        destination = Path(scratch)
        expected_path = destination / expected.name
        _expect_consent_denial(updates, lambda: service.download(offer, destination, consent=False))
        _require(transport.requests == 2 and not calls and not list(destination.iterdir()))
        verified = service.download(offer, destination, consent=True)
        _require(type(verified) is updates.Verified and verified.offer is offer and verified.path == expected_path
                 and transport.requests == 3 and list(destination.iterdir()) == [expected_path])
        _require(_measure(expected_path) == expected)
        if kind != "tar":
            _expect_consent_denial(updates, lambda: service.install(verified, consent=False))
            _require(not calls and transport.requests == 3 and list(destination.iterdir()) == [expected_path])
            _require(_measure(expected_path) == expected)
            _require(service.install(verified, consent=True) is handoff and calls == [(expected_path, offer)])
            try:
                service.install(verified, consent=True)
            except updates.UpdateError:
                pass
            else:
                raise ProofError("The updater reused a completed handoff.")
        _require(transport.requests == 3 and len(calls) == (0 if kind == "tar" else 1)
                 and list(destination.iterdir()) == [expected_path])
    return expected


def _require_linux_temp(runner_temp, uid):
    for directory in (runner_temp, *runner_temp.parents):
        info = directory.lstat()
        if (uid == 0 or not stat.S_ISDIR(info.st_mode)
                or info.st_uid not in (0, uid) or info.st_mode & 0o022):
            raise UnprotectedRunnerTemp("The Linux runner temporary directory is not protected.")


def _windows_write_open_error(path):
    """Query Windows sharing by requesting write access without changing the file."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x00000800)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL

    # GENERIC_WRITE, share read/write/delete, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL.
    handle = create(str(path), 0x40000000, 0x0007, None, 3, 0x0080, None)
    if handle == ctypes.c_void_p(-1).value:
        return ctypes.get_last_error()
    _require(handle and close(handle))
    return None


def _private_directory_identity(path, uid):
    info = path.lstat()
    _require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700
             and info.st_uid == uid)
    return info.st_dev, info.st_ino


def _prove_native(updates, runner_temp, config, kind, transport, expected, *, linux_run=None):
    windows = (config.platform, kind, sys.platform, os.name) == ("windows", "setup", "win32", "nt")
    linux = (config.platform, kind, sys.platform, os.name) == ("linux", "deb", "linux", "posix")
    _require(windows or linux)
    if linux:
        uid = os.geteuid()
        _require_linux_temp(runner_temp, uid)

    if linux_run is None:
        scratch_directory = TemporaryDirectory(prefix="shadowplayer-native-handoff-", dir=runner_temp)
    else:
        _require(linux)
        run_id, attempt = linux_run
        _require(re.fullmatch(r"[1-9][0-9]{0,19}", run_id)
                 and re.fullmatch(r"[1-9][0-9]{0,7}", attempt))
        destination = runner_temp / f"shadowplayer-linux-update-{run_id}-{attempt}"
        try:
            destination.mkdir(mode=0o700)
        except FileExistsError:
            raise ProofError("The candidate download directory already exists.") from None
        scratch_directory = nullcontext(destination)

    with scratch_directory as scratch:
        destination = Path(scratch)
        directory_identity = _private_directory_identity(destination, uid) if linux_run is not None else None
        handoff = object()
        handoff_allowed = False
        popen_calls = 0

        def observe(argv, *, shell, close_fds):
            nonlocal popen_calls
            popen_calls += 1
            _require(handoff_allowed and popen_calls == 1)
            _require(argv == expected_argv and shell is False and close_fds is True)
            _require(_identity(path.lstat()) == file_identity and _measure(path) == expected)
            if windows:
                _require(_windows_write_open_error(path) == 32)  # ERROR_SHARING_VIOLATION
            else:
                folder = path.parent.lstat()
                package = path.lstat()
                _require(folder.st_uid == package.st_uid == uid
                         and stat.S_IMODE(folder.st_mode) == 0o700
                         and stat.S_IMODE(package.st_mode) == 0o600)
            return handoff

        with patch.object(updates.subprocess, "Popen", observe):
            _require(updates.subprocess.Popen is observe)
            service = updates.UpdateService(transport=transport)
            _require(service.launcher is updates.launch_installer)
            offer = _check_offer(updates, service, config, kind, transport, expected, lambda: popen_calls > 0)
            _require(popen_calls == 0)
            _expect_consent_denial(updates, lambda: service.download(offer, destination, consent=False))
            _require(transport.requests == 2 and popen_calls == 0 and not list(destination.iterdir()))

            verified = service.download(offer, destination, consent=True)
            _require(type(verified) is updates.Verified and verified.offer is offer
                     and not verified.manual_install_only and transport.requests == 3)
            path = verified.path
            _require(path.name == expected.name)
            _plain_directory(path.parent)
            file_identity = _identity(path.lstat())
            if windows:
                _require(path.parent.parent == destination and path.parent.name.startswith(".shadowplayer-update-")
                         and list(destination.iterdir()) == [path.parent])
                expected_argv = [str(path)]
                _require(_windows_write_open_error(path) is None)
            else:
                # A private 0700 destination is used directly by the DEB download.
                _require(path.parent == destination)
                expected_argv = ["/usr/bin/xdg-open", str(path)]
            _require(list(path.parent.iterdir()) == [path])
            _expect_consent_denial(updates, lambda: service.install(verified, consent=False))
            _require(popen_calls == 0 and _identity(path.lstat()) == file_identity)

            handoff_allowed = True
            _require(service.install(verified, consent=True) is handoff)
            handoff_allowed = False
            try:
                service.install(verified, consent=True)
            except updates.UpdateError:
                pass
            else:
                raise ProofError("The updater reused the native handoff.")
            _require(popen_calls == 1 and transport.requests == 3
                     and _identity(path.lstat()) == file_identity and list(path.parent.iterdir()) == [path])
            if windows:
                _require(_windows_write_open_error(path) is None)
            if linux_run is not None:
                _plain_directory(destination)
                _require(_private_directory_identity(destination, uid) == directory_identity)


def _host_inputs(environment, platform, isolated, no_bytecode, argv):
    _require(platform in ("win32", "linux") and isolated and no_bytecode and len(argv) == 1)
    config = WINDOWS if platform == "win32" else LINUX
    expected = {
        "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": REPOSITORY, "GITHUB_EVENT_NAME": "push",
        "GITHUB_REF": "refs/heads/Source_Code", "GITHUB_JOB": config.job,
        "RUNNER_ENVIRONMENT": "github-hosted", "RUNNER_ARCH": "X64",
        "RUNNER_OS": "Windows" if config is WINDOWS else "Linux",
    }
    _require(all(environment.get(name) == value for name, value in expected.items()))
    source_sha = environment.get("GITHUB_SHA", "")
    run_id = environment.get("GITHUB_RUN_ID", "")
    attempt = environment.get("GITHUB_RUN_ATTEMPT", "")
    hashes = tuple(environment.get(key, "") for key in ("CANDIDATE_PRIMARY_SHA256", "CANDIDATE_SECONDARY_SHA256"))
    _require(re.fullmatch(r"[0-9a-f]{40}", source_sha) and environment.get("CANDIDATE_SOURCE_SHA") == source_sha
             and re.fullmatch(r"[1-9][0-9]{0,19}", run_id) and re.fullmatch(r"[1-9][0-9]{0,7}", attempt)
             and all(SHA256.fullmatch(digest) for digest in hashes))
    runner_temp = Path(environment["RUNNER_TEMP"])
    _plain_directory(runner_temp)
    return config, runner_temp, (source_sha, run_id, attempt), hashes


def _verify(updates, config, runner_temp, run, hashes, *, retain_linux_deb=False):
    _require(updates.RELEASES_API == RELEASES_API and updates.DOWNLOAD_ROOT == DOWNLOAD_ROOT)
    source_sha, run_id, attempt = run
    root = runner_temp / f"{config.directory_prefix}-{run_id}-{attempt}"
    packages, checksum, sums = _read_artifacts(root, config, hashes)
    receipts = []
    for kind in config.kinds:
        asset = packages[config.primary if kind == "deb" else config.secondary]
        transport = LocalTransport(root, packages, checksum, sums, asset)
        selected = _prove(updates, runner_temp, config, kind, transport, asset)
        if kind in ("setup", "deb"):
            native_transport = LocalTransport(root, packages, checksum, sums, asset)
            if kind == "deb" and retain_linux_deb:
                _prove_native(updates, runner_temp, config, kind, native_transport, asset,
                              linux_run=(run_id, attempt))
            else:
                _prove_native(updates, runner_temp, config, kind, native_transport, asset)
        receipts.append("|".join((source_sha, run_id, attempt, selected.name, str(selected.size), selected.sha256)))
    return receipts


def main():
    try:
        inputs = _host_inputs(os.environ, sys.platform, sys.flags.isolated, sys.flags.dont_write_bytecode, sys.argv)
        source = Path(__file__).absolute().parents[3] / "src" / "python"
        _plain_directory(source)
        sys.path.insert(0, str(source))
        from shadowplayer_worker.app import update_service

        receipts = _verify(update_service, *inputs, retain_linux_deb=inputs[0] is LINUX)
    except UnprotectedRunnerTemp:
        print("CANDIDATE_HANDOFF_FAILED_LINUX_TEMP_UNPROTECTED", file=sys.stderr)
        return 1
    except Exception:
        print("CANDIDATE_HANDOFF_FAILED", file=sys.stderr)
        return 1
    print("\n".join(receipts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
