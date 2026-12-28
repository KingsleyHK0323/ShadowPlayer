"""Consent-based release checks and installer verification. OpenAI-Codex_SourceCode02."""
# Signature: OpenAI-Codex_SourceCode03
# Signature: OpenAI-Codex_SC03b
# Signature: OpenAI-Codex_SC03c

from __future__ import annotations

import hashlib
import json
import os
import platform as system_platform
import re
import stat
import subprocess
import tempfile
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from http.client import HTTPResponse
from pathlib import Path
from socket import gaierror
from ssl import SSLError
from threading import Event, Lock
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

from ..privacy.linux_storage import require_local_path

REPOSITORY = "KingsleyHK0323/ShadowPlayer"
RELEASES_API = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=100"
DOWNLOAD_ROOT = f"https://github.com/{REPOSITORY}/releases/download"
METADATA_LIMIT = 4 * 1024 * 1024
SUMS_LIMIT = 64 * 1024
INSTALLER_LIMIT = 1024 * 1024 * 1024
TIMEOUT = 15
_LINUX_DEB_OPENER = Path("/usr/bin/xdg-open")
VERSION = re.compile(r"(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,3})")
SHA = re.compile(r"[0-9a-f]{64}")
_REQUEST_CANCELLATION = ContextVar("shadowplayer_update_request_cancellation", default=None)
_CONNECTION_ERRORS = (TimeoutError, gaierror, ConnectionError)


class UpdateError(ValueError):
    """A fixed, non-sensitive update failure."""


class UpdateConnectionError(UpdateError):
    """A confirmed connection failure at an update transport boundary."""

    def __init__(self):
        super().__init__("The update connection failed or timed out.")


class UpdateCancellation:
    """Thread-safe cancellation for one update operation or dialog."""

    def __init__(self):
        self._event = Event()
        self._lock = Lock()

    def __call__(self):
        return self._event.is_set()

    def is_set(self):
        return self._event.is_set()

    def set(self):
        # OpenAI-Codex_SourceCode02: the UI must not wait on a worker transaction.
        self._event.set()

    def perform(self, action):
        """Serialize worker actions. Slow actions must recheck before dispatch."""
        with self._lock:
            _require_active(self)
            return action()


def _require_active(cancel):
    if cancel():
        raise UpdateError("Update cancelled.")


def _while_active(cancel, action):
    if isinstance(cancel, UpdateCancellation):
        return cancel.perform(action)
    _require_active(cancel)
    return action()


def _fail():
    raise UpdateError("Update could not be verified.")


def _consent(value):
    if value is not True:
        raise UpdateError("Explicit consent is required.")


def _version(value):
    match = VERSION.fullmatch(value) if type(value) is str else None
    if not match:
        _fail()
    return tuple(map(int, match.groups()))


def _installed_version(value, channel):
    """Accept a numeric version or its exact, matching release tag."""
    if channel not in ("release", "snapshot") or type(value) is not str:
        _fail()
    if value.startswith("Snapshot-v"):
        if channel != "snapshot":
            _fail()
        value = value[len("Snapshot-v"):]
    elif value.startswith("v"):
        if channel != "release":
            _fail()
        value = value[1:]
    return _version(value)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _fail()
        result[key] = value
    return result


def _json(data):
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique,
                          parse_constant=lambda _: _fail())
    except (UnicodeError, ValueError, TypeError):
        _fail()


def _safe_redirect(url):
    try:
        if type(url) is not str or any(ord(c) <= 32 or c == "\\" for c in url):
            return False
        p = urlsplit(url)
        return (p.scheme == "https" and p.username is None and p.password is None
                and p.port is None and not p.fragment
                and p.hostname in {"release-assets.githubusercontent.com",
                                   "github-releases.githubusercontent.com",
                                   "objects.githubusercontent.com"})
    except ValueError:
        return False


class _Redirect(HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 1

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.full_url == RELEASES_API or not _safe_redirect(newurl):
            _fail()
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _start_request(cancel, start, request):
    """Serialize request admission without keeping the lock across the transport call."""
    authorized_start = _while_active(cancel, lambda: start)
    _require_active(cancel)  # The admitted dispatch can finish after cancellation.
    return authorized_start(request)


class _UpdateHTTPSHandler(HTTPSHandler):
    """Apply the cancellation boundary to each HTTPS dispatch, including redirects."""

    def __init__(self, cancel):
        super().__init__()
        self._cancel = cancel

    def https_open(self, request):
        return _start_request(self._cancel, super().https_open, request)


class HttpTransport:
    """No authentication headers, environment proxy credentials or automatic retries."""

    def open(self, url):
        request = Request(url, headers={"User-Agent": "ShadowPlayer-Updater",
                                        "Accept": "application/vnd.github+json"
                                        if url == RELEASES_API else "application/octet-stream"})
        handlers = [ProxyHandler({}), _Redirect()]
        cancel = _REQUEST_CANCELLATION.get()
        if cancel is not None:
            handlers.append(_UpdateHTTPSHandler(cancel))
        return build_opener(*handlers).open(request, timeout=TIMEOUT)


# OpenAI-Codex_SourceCode04: classify actual network calls, leaving local I/O and verification separate.
def _network_call(cancel, operation, argument):
    try:
        return operation(argument)
    except (TimeoutError, gaierror, ConnectionError, URLError) as error:
        reason = error
        if isinstance(error, URLError) and not isinstance(error, HTTPError):
            reason = error.reason
        if isinstance(reason, HTTPError):
            # OpenAI-Codex_SourceCode04: open may fail before a response context can close it.
            try:
                reason.close()
            except Exception:
                # A cleanup failure must not replace the HTTP rejection.
                pass
            if cancel():
                raise UpdateError("Update cancelled.") from None
            raise
        if isinstance(reason, SSLError) or not isinstance(reason, _CONNECTION_ERRORS):
            raise
    # A connection may fail while the user cancels. Preserve the cancellation outcome.
    _require_active(cancel)
    raise UpdateConnectionError() from None


def _open_request(transport, url, cancel):
    # Keep open(url) for injected transports. The native opener also checks each HTTPS hop.
    open_stream = transport.open
    binding = _REQUEST_CANCELLATION.set(cancel)
    try:
        return _start_request(cancel, lambda request: _network_call(cancel, open_stream, request), url)
    finally:
        _REQUEST_CANCELLATION.reset(binding)


# OpenAI-Codex_SourceCode02: only native HTTPS responses may bypass a filling read().
def _response_reader(transport, stream, url):
    if type(transport) is HttpTransport and type(stream) is HTTPResponse and urlsplit(url).scheme == "https":
        read1 = getattr(stream, "read1", None)
        if callable(read1):
            return read1
    return stream.read


def _read_chunk(reader, size, cancel):
    _require_active(cancel)
    chunk = _network_call(cancel, reader, size)
    _require_active(cancel)
    return chunk


def _read(transport, url, limit, cancel):
    chunks = []
    total = 0
    if cancel():
        raise UpdateError("Update cancelled.")
    with _open_request(transport, url, cancel) as stream:
        reader = _response_reader(transport, stream, url)
        while True:
            chunk = _read_chunk(reader, min(65536, limit + 1 - total), cancel)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                _fail()
            chunks.append(chunk)
    if cancel():
        raise UpdateError("Update cancelled.")
    return b"".join(chunks)


# OpenAI-Codex_SourceCode02: identify the published fresh-only Windows payloads.
_FRESH_WINDOWS_DIGESTS = frozenset({
    "36d4ef2cc40eefc25857ba4d3e9e766bce9d10028e237127c135195718f9439a",
    "a35265928fadafe6c6faaa51b659f4f818dc26e9578479bb89fd9562e38638a9",
    "90bbec8edd220fe650d137b0faac8214bd05f6bbfe762596670dc1e4a5e5a17c",
})


def _blocked_windows_snapshot(tag, platform, *, release_id=None, assets=(), sha256=None):
    if platform != "windows":
        return False
    # OpenAI-Codex_SourceCode02: reject known payloads even if relabelled under another tag.
    # OpenAI-Codex_SourceCode02: the published Windows snapshot is always fresh-only.
    if tag == "Snapshot-v1.1.0":
        return True
    if isinstance(sha256, str) and sha256.lower() in _FRESH_WINDOWS_DIGESTS:
        return True
    return any(
        isinstance(asset, dict) and isinstance(asset.get("digest"), str)
        and asset["digest"].startswith("sha256:")
        and asset["digest"][7:].lower() in _FRESH_WINDOWS_DIGESTS
        for asset in assets
    )


def _names(version, platform, kind):
    if platform == "windows" and kind in ("setup", "msi"):
        return (f"ShadowPlayer_{version}_x64-setup.exe" if kind == "setup"
                else f"ShadowPlayer_{version}_x64_en-US.msi", "SHA256SUMS.txt")
    if platform == "linux" and kind in ("deb", "tar"):
        return (f"ShadowPlayer_{version}_amd64.deb" if kind == "deb"
                else f"ShadowPlayer_{version}_linux-x86_64.tar.gz",
                "SHA256SUMS-linux-x86_64.txt")
    _fail()


def _url(tag, name):
    return f"{DOWNLOAD_ROOT}/{quote(tag, safe='')}/{quote(name, safe='')}"


def _asset(raw, tag, name):
    if not isinstance(raw, dict) or raw.get("name") != name:
        _fail()
    size = raw.get("size")
    digest = raw.get("digest")
    if (type(size) is not int or not 0 < size <= INSTALLER_LIMIT
            or not isinstance(digest, str) or not digest.startswith("sha256:")
            or re.fullmatch(r"[0-9a-fA-F]{64}", digest[7:]) is None
            or raw.get("browser_download_url") != _url(tag, name)):
        _fail()
    return size, digest[7:].lower()


def _sum_rows(data, names):
    try:
        lines = data.decode("ascii").splitlines()
    except UnicodeError:
        _fail()
    result = {}
    for line in lines:
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](.+)", line)
        if not match or match[2] not in names or match[2] in result:
            _fail()
        result[match[2]] = match[1].lower()
    if set(result) != set(names):
        _fail()
    return result


@dataclass(frozen=True)
class Offer:
    tag: str
    version: str
    channel: str
    platform: str
    kind: str
    name: str
    size: int
    sha256: str
    url: str


@dataclass(frozen=True)
class UpdateCheckResult:
    """The offer or the absence reason for a single completed release check."""

    offer: Offer | None
    newer_packages_unavailable: bool = False


@dataclass(frozen=True)
class Verified:
    offer: Offer
    path: Path
    manual_install_only: bool = False


def _regular_path(path):
    """Reject links and reparse points in every existing component."""
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts:
        _fail()
    for component in reversed((path, *path.parents)):
        info = component.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            _fail()
    return path


def _verify_file(path, offer, cancel):
    if cancel():
        raise UpdateError("Update cancelled.")
    path = _regular_path(path)
    if not path.is_file() or path.stat().st_size != offer.size:
        _fail()
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(65536):
            if cancel():
                raise UpdateError("Update cancelled.")
            digest.update(chunk)
    if cancel():
        raise UpdateError("Update cancelled.")
    if digest.hexdigest() != offer.sha256:
        _fail()


def _unsafe_handoff():
    raise UpdateError("The installer could not be handed off safely. Open the verified download manually.")


def _identity(info):
    if not info.st_ino:
        _unsafe_handoff()
    return info.st_dev, info.st_ino


def _file_stamp(info, *, windows_views=False):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        _unsafe_handoff()
    shared = (*_identity(info), info.st_nlink, info.st_size, info.st_mtime_ns)
    if windows_views:
        birthtime = getattr(info, "st_birthtime_ns", None)
        if type(birthtime) is not int:
            _unsafe_handoff()
        shared += (birthtime,)
    return (*shared, info.st_ctime_ns)


def _verify_open_installer(stream, path, offer, cancel, *, windows_views=False):
    before = os.fstat(stream.fileno())
    handle_stamp = _file_stamp(before, windows_views=windows_views)

    def path_stamp():
        return _file_stamp(_regular_path(path).lstat(), windows_views=windows_views)

    expected_path_stamp = handle_stamp
    if windows_views:
        # OpenAI-Codex_SourceCode02: Windows fstat and lstat can report different
        # ctime values for the same file. Compare identity and shared metadata
        # across views, and recheck each complete stamp on its own.
        expected_path_stamp = path_stamp()
        if handle_stamp[:-1] != expected_path_stamp[:-1]:
            _unsafe_handoff()
    if before.st_size != offer.size:
        _fail()
    digest = hashlib.sha256()
    size = 0
    while True:
        if cancel():
            raise UpdateError("Update cancelled.")
        chunk = stream.read(65536)
        if not chunk:
            break
        size += len(chunk)
        if size > offer.size:
            _fail()
        digest.update(chunk)
    if size != offer.size or digest.hexdigest() != offer.sha256:
        _fail()

    def recheck():
        if (_file_stamp(os.fstat(stream.fileno()), windows_views=windows_views) != handle_stamp
                or path_stamp() != expected_path_stamp):
            _unsafe_handoff()

    recheck()
    return recheck


def _trusted_linux_directory(info, uid):
    return (stat.S_ISDIR(info.st_mode) and info.st_uid in (0, uid)
            and not info.st_mode & 0o022)


def _linux_deb_opener_available() -> bool:
    """Check the fixed system opener without launching it. OpenAI-Codex_SourceCode02."""
    path = _LINUX_DEB_OPENER
    try:
        require_local_path(path)
        if not all(_trusted_linux_directory(parent.lstat(), 0) for parent in path.parents):
            return False
        info = path.lstat()
        return (
            stat.S_ISREG(info.st_mode)
            and info.st_nlink == 1
            and info.st_uid == 0
            and bool(info.st_mode & 0o111)
            and not info.st_mode & (0o022 | stat.S_ISUID | stat.S_ISGID)
            and os.access(path, os.X_OK, effective_ids=True)
        )
    except (NotImplementedError, OSError, ValueError):
        return False


def _linux_download_identity(path):
    """Classify a verified DEB for display and remember its identity without opening it."""
    # OpenAI-Codex_SourceCode02
    if (system_platform.system() != "Linux" or path.anchor != "/"
            or not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY")):
        return None
    try:
        uid = os.geteuid()
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or info.st_uid != uid or stat.S_IMODE(info.st_mode) != 0o600):
            return None
        directories = tuple(parent.lstat() for parent in path.parents)
        parent = directories[0]
        if (parent.st_uid != uid or stat.S_IMODE(parent.st_mode) != 0o700
                or not all(_trusted_linux_directory(directory, uid) for directory in directories)):
            return None
        return (_identity(info), info.st_size, info.st_mtime_ns,
                tuple(_identity(directory) for directory in directories))
    except (OSError, UpdateError):
        return None


@contextmanager
def _private_linux_installer(path, offer, cancel):
    """Keep descriptor-backed identity for an owner-only package and output directory."""
    if path.anchor != "/" or not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        _unsafe_handoff()
    uid = os.geteuid()
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    file_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    directory_ids = []
    with ExitStack() as leases:
        current = Path("/")
        parent = None
        for name in ("/", *path.parts[1:-1]):
            current = current / name
            parent = os.open(name, directory_flags, dir_fd=parent)
            leases.callback(os.close, parent)
            info = os.fstat(parent)
            if not _trusted_linux_directory(info, uid):
                _unsafe_handoff()
            directory_ids.append((current, _identity(info)))
        parent_info = os.fstat(parent)
        if parent_info.st_uid != uid or stat.S_IMODE(parent_info.st_mode) != 0o700:
            _unsafe_handoff()
        fd = os.open(path.name, file_flags, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if info.st_uid != uid or stat.S_IMODE(info.st_mode) != 0o600:
                _unsafe_handoff()
            check_file = _verify_open_installer(stream, path, offer, cancel)

            def recheck():
                for directory, expected in directory_ids:
                    info = directory.lstat()
                    if not _trusted_linux_directory(info, uid) or _identity(info) != expected:
                        _unsafe_handoff()
                info = path.parent.lstat()
                if info.st_uid != uid or stat.S_IMODE(info.st_mode) != 0o700:
                    _unsafe_handoff()
                check_file()

            recheck()
            yield path, recheck


def _windows_path_locker():
    """Return Win32 primitives to pin local directory names and deny writes to the executable."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x00000800)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    final_name = kernel.GetFinalPathNameByHandleW
    final_name.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    final_name.restype = wintypes.DWORD
    close = kernel.CloseHandle
    close.argtypes = (wintypes.HANDLE,)
    close.restype = wintypes.BOOL
    drive_type = kernel.GetDriveTypeW
    drive_type.argtypes = (wintypes.LPCWSTR,)
    drive_type.restype = wintypes.UINT

    def pin(path, leases, *, directory):
        if (not re.fullmatch(r"[A-Za-z]:\\", path.anchor)
                or any(":" in part for part in path.parts[1:]) or drive_type(path.anchor) != 3):
            _unsafe_handoff()
        # OPEN_EXISTING, OPEN_REPARSE_POINT, and BACKUP_SEMANTICS for directories.
        # Include FILE_LIST_DIRECTORY so the directory handle participates in sharing checks.
        access = 0x0081 if directory else 0x80000000
        share = 0x0003 if directory else 0x0001  # Never share deletion or executable writes.
        flags = 0x00200000 | (0x02000000 if directory else 0)
        handle = create(str(path), access, share, None, 3, flags, None)
        if handle in (None, ctypes.c_void_p(-1).value):
            _unsafe_handoff()
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            length = final_name(handle, buffer, len(buffer), 0)
            prefix = "\\\\?\\"
            if (not 0 < length < len(buffer) or not buffer.value.startswith(prefix)
                    or Path(buffer.value[len(prefix):]) != path):
                _unsafe_handoff()
            info = _regular_path(path).lstat()
            if directory:
                if not stat.S_ISDIR(info.st_mode):
                    _unsafe_handoff()
                leases.callback(close, handle)
                handle = None
                return None
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
            handle = None  # The descriptor now owns the Win32 handle.
            try:
                stream = os.fdopen(fd, "rb")
            except BaseException:
                os.close(fd)
                raise
            return leases.enter_context(stream)
        finally:
            if handle is not None:
                close(handle)

    return pin


def _directory_identity(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        _unsafe_handoff()
    return _identity(info)


@contextmanager
def _private_windows_installer(path, offer, cancel, private_directory):
    """Hold the single private download under a deny-write lease through CreateProcess."""
    if (private_directory is None or private_directory[0] != path.parent
            or _directory_identity(path.parent) != private_directory[1]):
        _unsafe_handoff()
    pin = _windows_path_locker()
    with ExitStack() as leases:
        for directory in reversed(path.parents):
            pin(directory, leases, directory=True)
        stream = pin(path, leases, directory=False)
        check_file = _verify_open_installer(stream, path, offer, cancel, windows_views=True)

        def recheck():
            if _directory_identity(path.parent) != private_directory[1]:
                _unsafe_handoff()
            check_file()

        yield path, recheck


def _new_private_download_directory(directory, offer, native_launcher):
    if not native_launcher:
        return None
    if offer.platform == "windows" and os.name == "nt" and offer.kind == "setup":
        # CPython's 0700 mkdtemp directory has a protected, inheritable Windows DACL.
        return Path(tempfile.mkdtemp(prefix=".shadowplayer-update-", dir=directory))
    if offer.platform != "linux" or os.name != "posix" or offer.kind != "deb":
        return None
    uid = os.geteuid()
    info = directory.lstat()
    if info.st_uid != uid or stat.S_IMODE(info.st_mode) == 0o700:
        return None
    for ancestor in (directory, *directory.parents):
        info = ancestor.lstat()
        if not _trusted_linux_directory(info, uid):
            return None
    return Path(tempfile.mkdtemp(prefix=".shadowplayer-update-", dir=directory))


def _launch_verified_installer(path, offer, cancel, consume, *, private_directory=None):
    path = _regular_path(path)
    if path.name != offer.name:
        _fail()
    if offer.platform == "windows" and os.name == "nt" and offer.kind == "setup":
        protected = _private_windows_installer(path, offer, cancel, private_directory)
        opener = None
    elif offer.platform == "linux" and system_platform.system() == "Linux" and offer.kind == "deb":
        protected = _private_linux_installer(path, offer, cancel)
        opener = _LINUX_DEB_OPENER
    else:
        _verify_file(path, offer, cancel)
        if offer.platform == "linux" and offer.kind == "tar":
            return _while_active(cancel, consume)  # The verified archive is unpacked manually.
        # msiexec accepts a pathname and has no documented contract to retain and
        # use a passed file handle. Waiting for it could block the app from closing.
        _unsafe_handoff()
    with protected as (safe_path, recheck):
        argv = [str(safe_path)] if opener is None else [str(opener), str(safe_path)]
        start = subprocess.Popen

        def handoff():
            if opener is not None and not _linux_deb_opener_available():
                _unsafe_handoff()
            recheck()
            consume()
            # Keep the file leases through the admitted native call.
            _require_active(cancel)
            return start(argv, shell=False, close_fds=True)
        return _while_active(cancel, handoff)


def launch_installer(path, offer):
    """Delegate a reverified, protected package to the OS without a shell or elevation."""
    return _launch_verified_installer(path, offer, lambda: False, lambda: None)


class UpdateService:
    def __init__(self, transport=None, launcher=None):
        self.transport = transport if transport is not None else HttpTransport()
        self.launcher = launcher if launcher is not None else launch_installer
        self._install_claim_lock = Lock()
        self._offer = None
        self._verified = None
        self._private_directory = None
        self._linux_download_identity = None

    def check(self, current_version, *, platform, channel, consent, kind=None,
              cancel=lambda: False):
        return self.check_result(
            current_version, platform=platform, channel=channel, consent=consent, kind=kind, cancel=cancel,
        ).offer

    def check_result(self, current_version, *, platform, channel, consent, kind=None,
                     cancel=lambda: False) -> UpdateCheckResult:
        """Verify a release and report whether a newer release lacked this platform's assets."""
        _consent(consent)
        def clear_previous():
            self._offer = None
            self._verified = None
            self._private_directory = None
            self._linux_download_identity = None
        _while_active(cancel, clear_previous)
        current = _installed_version(current_version, channel)
        if kind is None:
            kind = {"windows": "setup", "linux": "deb"}.get(platform)
        _names(".".join(map(str, current)), platform, kind)
        try:
            releases = _json(_read(self.transport, RELEASES_API, METADATA_LIMIT, cancel))
            if not isinstance(releases, list) or len(releases) > 100:
                _fail()
            candidates = []
            for release in releases:
                if not isinstance(release, dict):
                    _fail()
                if release.get("draft") is not False or release.get("prerelease") is not False:
                    continue
                tag = release.get("tag_name")
                if not isinstance(tag, str):
                    continue
                snapshot = tag.startswith("Snapshot-")
                version = tag.removeprefix("Snapshot-").removeprefix("v")
                if tag != ("Snapshot-" if snapshot else "") + "v" + version:
                    continue
                try:
                    parsed = _version(version)
                except UpdateError:
                    continue
                title = (f"Snapshot v{version}" if snapshot else
                         "ShadowPlayer 1.0.0 testing Version" if version == "1.0.0"
                         else f"ShadowPlayer {version}")
                titles = (title, "Snapshot Version 1.1.0") if tag == "Snapshot-v1.1.0" else (title,)
                if tag == "Snapshot-v1.1.1":
                    # OpenAI-Codex_SourceCode02: accept the exact Snapshot release titles.
                    titles = (title, "Snapshot Version 1.1.1", "ShadowPlayer Snapshot v1.1.1")
                promotion = parsed == current and channel == "snapshot" and not snapshot
                if (release.get("name") not in titles or parsed < current
                        or parsed == current and not promotion
                        or (snapshot and channel != "snapshot")):
                    continue
                candidates.append((parsed, not snapshot, tag, version, release))
            newer_packages_unavailable = False
            for _, stable, tag, version, release in sorted(
                candidates, reverse=True, key=lambda item: (item[0], item[1]),
            ):
                name, sums_name = _names(version, platform, kind)
                kinds = ("setup", "msi") if platform == "windows" else ("deb", "tar")
                names = tuple(_names(version, platform, k)[0] for k in kinds)
                # Reject the published fresh-only tag before inspecting or fetching any assets.
                if _blocked_windows_snapshot(tag, platform):
                    return _while_active(cancel, lambda: UpdateCheckResult(None, True))
                assets = release.get("assets")
                if not isinstance(assets, list) or len(assets) > 50:
                    _fail()
                found = {}
                for asset in assets:
                    if not isinstance(asset, dict):
                        _fail()
                    n = asset.get("name")
                    if n in (*names, sums_name):
                        if n in found:
                            _fail()
                        found[n] = _asset(asset, tag, n)
                # Do not fall back to an older release after the published fresh-only snapshot.
                if _blocked_windows_snapshot(tag, platform, release_id=release.get("id"), assets=assets):
                    return _while_active(cancel, lambda: UpdateCheckResult(None, True))
                if len(found) != 3:
                    # OpenAI-Codex_SourceCode02: eligible candidates include Snapshot promotions.
                    newer_packages_unavailable = True
                    continue
                sums_size, sums_sha = found[sums_name]
                if sums_size > SUMS_LIMIT:
                    _fail()
                data = _read(self.transport, _url(tag, sums_name), SUMS_LIMIT, cancel)
                if len(data) != sums_size or hashlib.sha256(data).hexdigest() != sums_sha:
                    _fail()
                rows = _sum_rows(data, names)
                size, digest = found[name]
                if any(rows[n] != found[n][1] for n in names) or cancel():
                    _fail()
                offer = Offer(tag, version, "release" if stable else "snapshot",
                              platform, kind, name, size, digest, _url(tag, name))
                def publish_offer():
                    self._offer = offer
                    return UpdateCheckResult(offer)
                return _while_active(cancel, publish_offer)
            return _while_active(cancel, lambda: UpdateCheckResult(None, newer_packages_unavailable))
        except UpdateError:
            raise
        except (OSError, ValueError, TypeError, KeyError):
            raise UpdateError("Update could not be verified.") from None

    def _validate_offer(self, offer):
        if type(offer) is not Offer:
            _fail()
        if _blocked_windows_snapshot(offer.tag, offer.platform, sha256=offer.sha256):
            _fail()
        _version(offer.version)
        name, _ = _names(offer.version, offer.platform, offer.kind)
        prefix = {"release": "", "snapshot": "Snapshot-"}.get(offer.channel)
        if (prefix is None or offer.tag != f"{prefix}v{offer.version}" or offer.name != name
                or offer.url != _url(offer.tag, name) or type(offer.size) is not int
                or not 0 < offer.size <= INSTALLER_LIMIT or not isinstance(offer.sha256, str)
                or not SHA.fullmatch(offer.sha256)):
            _fail()

    def download(self, offer, directory, *, consent, cancel=lambda: False):
        _consent(consent)
        self._validate_offer(offer)
        if offer is not self._offer:
            _fail()
        if cancel():
            raise UpdateError("Update cancelled.")
        temporary = None
        temporary_identity = None
        private = None
        output_identity = None
        published = False
        try:
            directory = _regular_path(directory)
            selected_identity = _directory_identity(directory)
            selected_destination = directory / offer.name
            if os.path.lexists(selected_destination):
                raise UpdateError("The destination already exists.")
            private = _new_private_download_directory(directory, offer, self.launcher is launch_installer)
            output_directory = private if private is not None else directory
            output_identity = _directory_identity(output_directory)
            if _directory_identity(directory) != selected_identity:
                _unsafe_handoff()
            destination = output_directory / offer.name
            fd, temporary = tempfile.mkstemp(prefix=".shadowplayer-", suffix=".part", dir=output_directory)
            digest = hashlib.sha256()
            size = 0
            with os.fdopen(fd, "wb") as output:
                temporary_identity = _identity(os.fstat(output.fileno()))
                if cancel():
                    raise UpdateError("Update cancelled.")
                with _open_request(self.transport, offer.url, cancel) as source:
                    reader = _response_reader(self.transport, source, offer.url)
                    while True:
                        chunk = _read_chunk(reader, 65536, cancel)
                        if not chunk:
                            break
                        size += len(chunk)
                        if size > offer.size:
                            _fail()
                        digest.update(chunk)
                        _require_active(cancel)
                        output.write(chunk)
            if size != offer.size or digest.hexdigest() != offer.sha256:
                _fail()
            _verify_file(Path(temporary), offer, cancel)
            if cancel():
                raise UpdateError("Update cancelled.")
            _regular_path(output_directory)
            native_deb = (self.launcher is launch_installer
                          and (offer.platform, offer.kind) == ("linux", "deb"))
            linux_identity = _linux_download_identity(Path(temporary)) if native_deb else None
            manual_only = native_deb and (linux_identity is None or not _linux_deb_opener_available())

            def publish_file():
                nonlocal published, temporary
                if (_directory_identity(directory) != selected_identity
                        or _directory_identity(output_directory) != output_identity
                        or _identity(Path(temporary).lstat()) != temporary_identity):
                    _unsafe_handoff()
                if os.path.lexists(selected_destination):
                    raise UpdateError("The destination already exists.")
                windows_rename = private is not None and os.name == "nt"
                # Both publication methods refuse to overwrite an existing destination.
                publish = os.rename if windows_rename else os.link
                _require_active(cancel)
                publish(temporary, destination)
                if windows_rename:
                    temporary = None
                published = True
                self._private_directory = (private, output_identity) if private is not None else None
                self._linux_download_identity = linux_identity
                self._verified = Verified(
                    offer, destination, manual_install_only=manual_only,
                )
                return self._verified
            return _while_active(cancel, publish_file)
        except UpdateError:
            raise
        except (OSError, ValueError, TypeError):
            raise UpdateError("Download could not be verified.") from None
        finally:
            if temporary is not None:
                try:
                    if (_directory_identity(output_directory) == output_identity
                            and _identity(Path(temporary).lstat()) == temporary_identity):
                        os.unlink(temporary)
                except (OSError, UpdateError):
                    pass
            if private is not None and not published:
                try:
                    if _directory_identity(private) == output_identity:
                        private.rmdir()
                except (OSError, UpdateError):
                    pass

    def install(self, verified, *, consent, cancel=lambda: False):
        _consent(consent)
        if type(verified) is not Verified or verified is not self._verified:
            _fail()
        self._validate_offer(verified.offer)
        try:
            if verified.path.name != verified.offer.name:
                _fail()
            if verified.manual_install_only:
                _unsafe_handoff()

            def consume():
                linux_identity = self._linux_download_identity
                if linux_identity is not None and _linux_download_identity(verified.path) != linux_identity:
                    _unsafe_handoff()
                # The same verified object may be presented by concurrent callers.
                with self._install_claim_lock:
                    if verified is not self._verified:
                        _fail()
                    _require_active(cancel)
                    self._verified = None
                    self._private_directory = None
                    self._linux_download_identity = None

            if self.launcher is launch_installer:
                return _launch_verified_installer(
                    verified.path, verified.offer, cancel, consume,
                    private_directory=self._private_directory,
                )
            _verify_file(verified.path, verified.offer, cancel)
            _require_active(cancel)
            launcher = self.launcher

            def launch():
                consume()
                _require_active(cancel)
                return launcher(verified.path, verified.offer)
            return _while_active(cancel, launch)
        except UpdateError:
            raise
        except (OSError, ValueError, KeyError):
            raise UpdateError("Installer could not be started.") from None
