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
CANDIDATE_TAG = "Snapshot-v1.1.1"
CANDIDATE_VERSION = "1.1.1"
PACKAGE_LIMIT = 1024 * 1024 * 1024
SHA256 = re.compile(r"[0-9a-f]{64}")
REPARSE_POINT = 0x400
PREPARE_WINDOWS_SETUP = "--prepare-windows-setup"
CHECK_WINDOWS_SETUP = "--check-windows-setup"
# OpenAI-Codex_SourceCode02: only these hosted upgrade artifacts are accepted.
WINDOWS_SETUP_ARTIFACTS = "candidate-exe-v110-setup-upgrade"
WINDOWS_SNAPSHOT_SETUP_ARTIFACTS = "candidate-exe-snapshot-setup-upgrade"
WINDOWS_SETUP_DIRECTORY = "shadowplayer-windows-update"
WINDOWS_PRIVATE_PREFIX = ".shadowplayer-update-"
WINDOWS_PRIVATE_SUFFIX = re.compile(r"[a-z0-9_]{8}")
WINDOWS_RECEIPT_LIMIT = 512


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
    "windows", "build", "shadowplayer-installers", "ShadowPlayer_1.1.1_x64_en-US.msi",
    "ShadowPlayer_1.1.1_x64-setup.exe", "SHA256SUMS.txt", ("setup",),
)
LINUX = PackageSet(
    "linux", "linux-exchange-package", "shadowplayer-linux-dist", "ShadowPlayer_1.1.1_amd64.deb",
    "ShadowPlayer_1.1.1_linux-x86_64.tar.gz", "SHA256SUMS-linux-x86_64.txt", ("deb", "tar"),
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


def _measure_identity(path):
    stream, identity = _open_regular(path, PACKAGE_LIMIT)
    with stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        _require(_identity(os.fstat(stream.fileno())) == identity
                 and _identity(path.lstat()) == identity)
    return Asset(path.name, identity[2], digest), identity


def _measure(path):
    return _measure_identity(path)[0]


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
            "tag_name": CANDIDATE_TAG, "name": "Snapshot Version 1.1.1",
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


def _check_offer(updates, service, config, kind, transport, expected, handoff_started, *, current_tag=CURRENT_TAG):
    def check(consent):
        return service.check(current_tag, platform=config.platform, channel="snapshot",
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


def _prove_native(updates, runner_temp, config, kind, transport, expected, *,
                  linux_run=None, windows_run=None):
    windows = (config.platform, kind, sys.platform, os.name) == ("windows", "setup", "win32", "nt")
    linux = (config.platform, kind, sys.platform, os.name) == ("linux", "deb", "linux", "posix")
    _require(windows or linux)
    _require(windows_run is None or (windows and linux_run is None))
    if linux:
        uid = os.geteuid()
        _require_linux_temp(runner_temp, uid)

    if linux_run is None and windows_run is None:
        scratch_directory = TemporaryDirectory(prefix="shadowplayer-native-handoff-", dir=runner_temp)
    else:
        if windows_run is not None:
            _plain_directory(runner_temp)
            destination = _windows_setup_destination(runner_temp, windows_run)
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
        if windows_run is not None:
            _plain_directory(destination)
            retained_directory_identity = _directory_identity(destination)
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
                if windows_run is not None:
                    _require(WINDOWS_PRIVATE_SUFFIX.fullmatch(path.parent.name.removeprefix(WINDOWS_PRIVATE_PREFIX)))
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
            if windows_run is not None:
                _plain_directory(destination)
                _require(_directory_identity(destination) == retained_directory_identity)
                suffix = path.parent.name.removeprefix(WINDOWS_PRIVATE_PREFIX)
                _require(WINDOWS_PRIVATE_SUFFIX.fullmatch(suffix)
                         and path.parent.name == WINDOWS_PRIVATE_PREFIX + suffix
                         and list(destination.iterdir()) == [path.parent])
                return path, file_identity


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
    return config, *_run_inputs(environment)


def _run_inputs(environment):
    source_sha = environment.get("GITHUB_SHA", "")
    run_id = environment.get("GITHUB_RUN_ID", "")
    attempt = environment.get("GITHUB_RUN_ATTEMPT", "")
    hashes = tuple(environment.get(key, "") for key in ("CANDIDATE_PRIMARY_SHA256", "CANDIDATE_SECONDARY_SHA256"))
    _require(re.fullmatch(r"[0-9a-f]{40}", source_sha) and environment.get("CANDIDATE_SOURCE_SHA") == source_sha
             and re.fullmatch(r"[1-9][0-9]{0,19}", run_id) and re.fullmatch(r"[1-9][0-9]{0,7}", attempt)
             and all(SHA256.fullmatch(digest) for digest in hashes))
    runner_temp = Path(environment["RUNNER_TEMP"])
    _plain_directory(runner_temp)
    return runner_temp, (source_sha, run_id, attempt), hashes


def _verify(updates, config, runner_temp, run, hashes, *, retain_linux_deb=False):
    _require(updates.RELEASES_API == RELEASES_API and updates.DOWNLOAD_ROOT == DOWNLOAD_ROOT)
    source_sha, run_id, attempt = run
    root = runner_temp / f"{config.directory_prefix}-{run_id}-{attempt}"
    packages, checksum, sums = _read_artifacts(root, config, hashes)
    receipts = []
    for kind in config.kinds:
        asset = packages[config.primary if kind == "deb" else config.secondary]
        # OpenAI-Codex_SourceCode02: prove the 1.1.0 upgrade boundary independently.
        previous_transport = LocalTransport(root, packages, checksum, sums, asset)
        previous_service = updates.UpdateService(transport=previous_transport)
        _check_offer(updates, previous_service, config, kind, previous_transport, asset, lambda: False,
                     current_tag="Snapshot-v1.1.0")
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


# OpenAI-Codex_SourceCode03: the installed-candidate job can retain one native Setup download.
def _directory_identity(path):
    info = path.lstat()
    _require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & REPARSE_POINT)
    return info.st_dev, info.st_ino


def _windows_setup_destination(runner_temp, run_identity):
    run_id, attempt = run_identity
    _require(re.fullmatch(r"[1-9][0-9]{0,19}", run_id)
             and re.fullmatch(r"[1-9][0-9]{0,7}", attempt))
    return runner_temp / f"{WINDOWS_SETUP_DIRECTORY}-{run_id}-{attempt}"


def _exact_windows_path(value, path):
    return os.fspath(value).replace("/", "\\").casefold() == str(path).casefold()


def _canonical_windows_directory(value):
    path = Path(value)
    _require(_exact_windows_path(value, path) and re.fullmatch(r"[A-Za-z]:\\", path.anchor)
             and all(":" not in part and not part.endswith((" ", ".")) for part in path.parts[1:]))
    _plain_directory(path)
    _require(path.resolve(strict=True) == path)
    return path


def _windows_setup_toolchain(environment, runner_temp, executable, script, argv_script, version):
    _require(version == (3, 14, 11))
    _require(_canonical_windows_directory(environment["RUNNER_TEMP"]) == runner_temp)
    workspace = _canonical_windows_directory(environment["GITHUB_WORKSPACE"])
    script_path = workspace / "tests" / "python" / "integration" / "verify_candidate_handoff.py"
    _require(_exact_windows_path(script, script_path) and _exact_windows_path(argv_script, script_path))
    _plain_directory(script_path.parent)
    _identity(script_path.lstat())
    _require(script_path.resolve(strict=True) == script_path)

    tool_cache = _canonical_windows_directory(environment["RUNNER_TOOL_CACHE"])
    python_path = tool_cache / "Python" / "3.14.11" / "x64" / "python.exe"
    _require(_exact_windows_path(executable, python_path)
             and _exact_windows_path(environment["SHADOWPLAYER_UPDATE_TEST_PYTHON"], python_path))
    _plain_directory(python_path.parent)
    _identity(python_path.lstat())
    _require(python_path.resolve(strict=True) == python_path)
    return workspace


def _windows_setup_artifacts(scenario):
    _require(type(scenario) is str)
    artifacts = {
        "snapshot-setup-upgrade": WINDOWS_SNAPSHOT_SETUP_ARTIFACTS,
        "v110-setup-upgrade": WINDOWS_SETUP_ARTIFACTS,
    }
    _require(scenario in artifacts)
    return artifacts[scenario]


def _windows_setup_inputs(environment, *, platform, os_name, isolated, no_bytecode, argv,
                          executable, script, version):
    _require(platform == "win32" and os_name == "nt" and isolated and no_bytecode and len(argv) == 2)
    mode = argv[1]
    _require(mode in (PREPARE_WINDOWS_SETUP, CHECK_WINDOWS_SETUP))
    expected = {
        "GITHUB_ACTIONS": "true", "GITHUB_REPOSITORY": REPOSITORY, "GITHUB_EVENT_NAME": "push",
        "GITHUB_REF": "refs/heads/Source_Code", "GITHUB_JOB": "installed-candidate",
        "RUNNER_ENVIRONMENT": "github-hosted", "RUNNER_ARCH": "X64", "RUNNER_OS": "Windows",
        "CANDIDATE_KIND": "exe",
    }
    _require(all(environment.get(name) == value for name, value in expected.items()))
    _windows_setup_artifacts(environment.get("CANDIDATE_SCENARIO"))
    receipt = environment.get("CANDIDATE_SETUP_FILE_RECEIPT")
    _require((receipt is None) if mode == PREPARE_WINDOWS_SETUP else bool(receipt))
    runner_temp, run, hashes = _run_inputs(environment)
    if mode == CHECK_WINDOWS_SETUP:
        _windows_setup_receipt_suffix(receipt, run, hashes[1])
    workspace = _windows_setup_toolchain(environment, runner_temp, executable, script, argv[0], version)
    return workspace, runner_temp, run, hashes, receipt


def _bounded_decimal(text, minimum, maximum):
    _require(re.fullmatch(r"0|[1-9][0-9]*", text) and len(text) <= len(str(maximum)))
    return minimum <= int(text) <= maximum


def _windows_setup_receipt_suffix(receipt, run, setup_hash):
    _require(type(receipt) is str and 0 < len(receipt) <= WINDOWS_RECEIPT_LIMIT and receipt.isascii())
    fields = receipt.split("|")
    _require(len(fields) == 10)
    source_sha, run_id, attempt, name, size, digest, suffix, device, inode, mtime = fields
    _require((source_sha, run_id, attempt) == run and name == WINDOWS.secondary
             and digest == setup_hash and SHA256.fullmatch(digest)
             and WINDOWS_PRIVATE_SUFFIX.fullmatch(suffix)
             and _bounded_decimal(size, 1, PACKAGE_LIMIT)
             and _bounded_decimal(device, 0, 2**64 - 1)
             and _bounded_decimal(inode, 1, 2**128 - 1)
             and _bounded_decimal(mtime, 1, 2**63 - 1))
    return suffix


def _windows_setup_receipt(run, asset, suffix, identity):
    device, inode, size, mtime = identity
    _require(size == asset.size)
    receipt = "|".join((*run, asset.name, str(size), asset.sha256, suffix,
                        str(device), str(inode), str(mtime)))
    _windows_setup_receipt_suffix(receipt, run, asset.sha256)
    return receipt


def _retained_windows_setup(runner_temp, run, suffix):
    _require(WINDOWS_PRIVATE_SUFFIX.fullmatch(suffix))
    destination = _windows_setup_destination(runner_temp, run[1:])
    private = destination / (WINDOWS_PRIVATE_PREFIX + suffix)
    path = private / WINDOWS.secondary
    _plain_directory(private)
    _require([entry.name for entry in destination.iterdir()] == [private.name]
             and [entry.name for entry in private.iterdir()] == [path.name])
    return path


def _prepare_windows_setup(updates, runner_temp, run, hashes, *, scenario):
    _require(updates.RELEASES_API == RELEASES_API and updates.DOWNLOAD_ROOT == DOWNLOAD_ROOT)
    root = runner_temp / _windows_setup_artifacts(scenario)
    packages, checksum, sums = _read_artifacts(root, WINDOWS, hashes)
    asset = packages[WINDOWS.secondary]
    transport = LocalTransport(root, packages, checksum, sums, asset)
    path, identity = _prove_native(
        updates, runner_temp, WINDOWS, "setup", transport, asset, windows_run=run[1:],
    )
    suffix = path.parent.name.removeprefix(WINDOWS_PRIVATE_PREFIX)
    _require(transport.requests == 3 and path == _retained_windows_setup(runner_temp, run, suffix)
             and _measure_identity(path) == (asset, identity))
    return _windows_setup_receipt(run, asset, suffix, identity)


def _check_windows_setup(runner_temp, run, hashes, receipt, *, scenario):
    suffix = _windows_setup_receipt_suffix(receipt, run, hashes[1])
    packages, _, _ = _read_artifacts(runner_temp / _windows_setup_artifacts(scenario), WINDOWS, hashes)
    path = _retained_windows_setup(runner_temp, run, suffix)
    asset, identity = _measure_identity(path)
    _require(asset == packages[WINDOWS.secondary]
             and _windows_setup_receipt(run, asset, suffix, identity) == receipt
             and _windows_write_open_error(path) == 32)  # The caller still holds its read lease.
    return "CANDIDATE_SETUP_IDENTITY_OK"


def _import_updates(source, *, installed_setup=False):
    _plain_directory(source)
    if installed_setup:
        app = source / "shadowplayer_worker" / "app"
        _plain_directory(app)
        module = app / "update_service.py"
        _identity(module.lstat())
        _require(module.resolve(strict=True) == module)
    sys.path.insert(0, str(source))
    from shadowplayer_worker.app import update_service
    if installed_setup:
        _require(_exact_windows_path(update_service.__file__, module))
    return update_service


def main():
    try:
        mode = sys.argv[1] if len(sys.argv) == 2 else None
        if mode in (PREPARE_WINDOWS_SETUP, CHECK_WINDOWS_SETUP):
            workspace, runner_temp, run, hashes, receipt = _windows_setup_inputs(
                os.environ, platform=sys.platform, os_name=os.name, isolated=sys.flags.isolated,
                no_bytecode=sys.flags.dont_write_bytecode, argv=sys.argv, executable=sys.executable,
                script=__file__, version=sys.version_info[:3],
            )
            if mode == PREPARE_WINDOWS_SETUP:
                updates = _import_updates(workspace / "src" / "python", installed_setup=True)
                receipts = [_prepare_windows_setup(updates, runner_temp, run, hashes, scenario=os.environ["CANDIDATE_SCENARIO"])]
            else:
                receipts = [_check_windows_setup(runner_temp, run, hashes, receipt, scenario=os.environ["CANDIDATE_SCENARIO"])]
        else:
            inputs = _host_inputs(os.environ, sys.platform, sys.flags.isolated, sys.flags.dont_write_bytecode, sys.argv)
            source = Path(__file__).absolute().parents[3] / "src" / "python"
            receipts = _verify(_import_updates(source), *inputs, retain_linux_deb=inputs[0] is LINUX)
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
