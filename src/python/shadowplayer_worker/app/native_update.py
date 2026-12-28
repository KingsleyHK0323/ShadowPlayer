"""Local, consent-bound update session for the native desktop engine.

OpenAI-Codex_Update
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import platform as system_platform
import stat
import sys
import tempfile
from threading import Lock
from time import monotonic
import uuid

from .native_engine import VERSION as ENGINE_VERSION
from .update_service import (
    Offer, UpdateCancellation, UpdateCheckResult, UpdateService, Verified,
    _linux_deb_opener_available, _regular_path, _version,
)

# OpenAI-Codex_UpdateBackend: the engine owns the installed version.
INSTALLED_TAG = "Snapshot-v" + ENGINE_VERSION
_ERROR_CODES = frozenset({
    "invalid_request", "consent_required", "unsupported_platform", "busy", "closed",
    "no_offer", "no_download", "unsupported", "storage_unavailable",
    "check_failed", "download_failed", "install_failed",
})


class NativeUpdateError(ValueError):
    """A bounded IPC error without paths, URLs or exception details."""

    def __init__(self, code):
        self.code = code if code in _ERROR_CODES else "invalid_request"
        super().__init__(self.code)


def _fail(code):
    raise NativeUpdateError(code) from None


def _platform():
    if system_platform.machine().casefold() not in ("amd64", "x86_64"):
        _fail("unsupported_platform")
    if sys.platform == "win32":
        return "windows"
    if sys.platform == "linux":
        return "linux"
    _fail("unsupported_platform")


def _windows_local_appdata():
    """Resolve the current account's LocalAppData through the Windows known-folder API."""
    import ctypes
    import uuid

    shell = ctypes.WinDLL("shell32", winmode=0x00000800)
    ole = ctypes.WinDLL("ole32", winmode=0x00000800)
    get_folder = shell.SHGetKnownFolderPath
    get_folder.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                           ctypes.POINTER(ctypes.c_void_p))
    get_folder.restype = ctypes.c_long
    free = ole.CoTaskMemFree
    free.argtypes = (ctypes.c_void_p,)
    free.restype = None
    folder_id = (ctypes.c_ubyte * 16).from_buffer_copy(
        uuid.UUID("f1b32785-6fba-4fcf-9d55-7b8e7f157091").bytes_le
    )
    result = ctypes.c_void_p()
    if get_folder(ctypes.byref(folder_id), 0, None, ctypes.byref(result)) != 0 or not result.value:
        _fail("storage_unavailable")
    try:
        return Path(ctypes.wstring_at(result.value))
    finally:
        free(result)


def _windows_private_acl(path, *, protected):
    """Require the account to own the directory and exclude other writers."""
    import ctypes
    from ctypes import wintypes as w

    advapi = ctypes.WinDLL("advapi32", use_last_error=True, winmode=0x00000800)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x00000800)
    ptr = ctypes.c_void_p

    def bind(library, name, args, result):
        function = getattr(library, name)
        function.argtypes, function.restype = args, result
        return function

    process = bind(kernel, "GetCurrentProcess", (), w.HANDLE)
    open_token = bind(advapi, "OpenProcessToken", (w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)), w.BOOL)
    token_info = bind(advapi, "GetTokenInformation",
                      (w.HANDLE, ctypes.c_int, ptr, w.DWORD, ctypes.POINTER(w.DWORD)), w.BOOL)
    close = bind(kernel, "CloseHandle", (w.HANDLE,), w.BOOL)
    local_free = bind(kernel, "LocalFree", (ptr,), ptr)
    get_security = bind(advapi, "GetNamedSecurityInfoW",
                        (w.LPWSTR, ctypes.c_int, w.DWORD, ctypes.POINTER(ptr), ptr,
                         ctypes.POINTER(ptr), ptr, ctypes.POINTER(ptr)), w.DWORD)
    equal_sid = bind(advapi, "EqualSid", (ptr, ptr), w.BOOL)
    sid_string = bind(advapi, "ConvertSidToStringSidW", (ptr, ctypes.POINTER(ptr)), w.BOOL)
    control = bind(advapi, "GetSecurityDescriptorControl",
                   (ptr, ctypes.POINTER(w.WORD), ctypes.POINTER(w.DWORD)), w.BOOL)
    get_ace = bind(advapi, "GetAce", (ptr, w.DWORD, ctypes.POINTER(ptr)), w.BOOL)
    token, descriptor, owner, acl = w.HANDLE(), ptr(), ptr(), ptr()
    if not open_token(process(), 0x0008, ctypes.byref(token)):
        _fail("storage_unavailable")
    try:
        size = w.DWORD()
        token_info(token, 1, None, 0, ctypes.byref(size))  # TokenUser
        if not 0 < size.value <= 65536:
            _fail("storage_unavailable")
        buffer = ctypes.create_string_buffer(size.value)
        if not token_info(token, 1, buffer, size, ctypes.byref(size)):
            _fail("storage_unavailable")
        user_sid = ctypes.cast(buffer, ctypes.POINTER(ptr))[0]
        if get_security(str(path), 1, 0x00000005, ctypes.byref(owner), None,
                        ctypes.byref(acl), None, ctypes.byref(descriptor)) != 0:
            _fail("storage_unavailable")
        flags, revision = w.WORD(), w.DWORD()
        if (not owner.value or not acl.value or not descriptor.value or not equal_sid(owner, user_sid)
                or not control(descriptor, ctypes.byref(flags), ctypes.byref(revision))
                or protected and not flags.value & 0x1000):
            _fail("storage_unavailable")
        count = ctypes.c_ushort.from_address(acl.value + 4).value
        if not 0 < count <= 32:
            _fail("storage_unavailable")
        trusted = {"S-1-5-18", "S-1-5-32-544", "S-1-3-4"}  # SYSTEM, administrators, owner
        write_mask = 0x500D0156  # generic write/all, delete, ACL/owner and file write rights
        for index in range(count):
            ace = ptr()
            if not get_ace(acl, index, ctypes.byref(ace)) or not ace.value:
                _fail("storage_unavailable")
            kind = ctypes.c_ubyte.from_address(ace.value).value
            if kind == 1:  # Deny ACEs cannot grant access.
                continue
            if kind != 0:
                _fail("storage_unavailable")
            ace_flags = ctypes.c_ubyte.from_address(ace.value + 1).value
            mask = ctypes.c_uint32.from_address(ace.value + 4).value
            if not protected and ace_flags & 0x08:  # Inherit-only ACE on the base.
                continue
            sid = ptr(ace.value + 8)
            if equal_sid(sid, user_sid):
                continue
            value = ptr()
            if not sid_string(sid, ctypes.byref(value)):
                _fail("storage_unavailable")
            try:
                name = ctypes.wstring_at(value.value)
            finally:
                local_free(value)
            if name not in trusted and (protected or mask & write_mask):
                _fail("storage_unavailable")
    finally:
        if descriptor.value:
            local_free(descriptor)
        close(token)


def _windows_directory():
    import ctypes
    from ctypes import wintypes as w

    base = _regular_path(_windows_local_appdata())
    kernel = ctypes.WinDLL("kernel32", winmode=0x00000800)
    drive_type = kernel.GetDriveTypeW
    drive_type.argtypes, drive_type.restype = (w.LPCWSTR,), w.UINT
    if len(base.drive) != 2 or base.drive[1] != ":" or drive_type(base.anchor) != 3 or not base.is_dir():
        _fail("storage_unavailable")
    _windows_private_acl(base, protected=False)
    identity = base.lstat()
    # Python 3.14 creates mode 0700 directories with a restricted Windows DACL.
    directory = Path(tempfile.mkdtemp(prefix=".shadowplayer-native-update-", dir=base))
    _regular_path(directory)
    _windows_private_acl(directory, protected=True)
    current = base.lstat()
    if not identity.st_ino or (identity.st_dev, identity.st_ino) != (current.st_dev, current.st_ino):
        _fail("storage_unavailable")
    return directory


def _linux_directory():
    import pwd
    from ..privacy.linux_storage import require_local_path

    uid = os.geteuid()
    home = Path(pwd.getpwuid(uid).pw_dir)
    if not home.is_absolute() or home == Path("/") or ".." in home.parts:
        _fail("storage_unavailable")
    directory = home / ".local" / "state" / "ShadowPlayer" / "updates"
    require_local_path(directory)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
    fd = os.open("/", flags)
    try:
        for part in directory.parts[1:]:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                os.mkdir(part, mode=0o700, dir_fd=fd)
                child = os.open(part, flags, dir_fd=fd)
            try:
                info = os.fstat(child)
                if not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, uid) or info.st_mode & 0o022:
                    _fail("storage_unavailable")
            except BaseException:
                os.close(child)
                raise
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        if info.st_uid != uid or stat.S_IMODE(info.st_mode) != 0o700:
            _fail("storage_unavailable")
    finally:
        os.close(fd)
    require_local_path(directory)
    return directory


def _private_directory(platform):
    if platform == "windows":
        return _windows_directory()
    base = _linux_directory()
    before = _stage_identity(base, directory=True)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(base, flags)
    try:
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino, 0) != before:
            _fail("storage_unavailable")
        name = ".shadowplayer-native-update-" + uuid.uuid4().hex
        os.mkdir(name, mode=0o700, dir_fd=fd)
        child = os.open(name, flags, dir_fd=fd)
        try:
            info = os.fstat(child)
            identity = (info.st_dev, info.st_ino, 0)
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                _fail("storage_unavailable")
        finally:
            os.close(child)
    finally:
        os.close(fd)
    stage = base / name
    if _stage_identity(base, directory=True) != before or _stage_identity(stage, directory=True) != identity:
        _fail("storage_unavailable")
    return stage


# OpenAI-Codex_UpdateRecheck: only exact, owned, unhanded files may be removed.
def _stage_identity(path, *, directory=False):
    _regular_path(path)
    info = path.lstat()
    if (not info.st_ino or getattr(info, "st_file_attributes", 0) & 0x400
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            or (not directory and info.st_nlink != 1)):
        _fail("storage_unavailable")
    return info.st_dev, info.st_ino, info.st_size if not directory else 0


def _delete_windows_file(path, identity, digest):
    import ctypes
    import msvcrt
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x00000800)
    create = kernel.CreateFileW
    create.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p,
                       w.DWORD, w.DWORD, w.HANDLE)
    create.restype = w.HANDLE
    dispose = kernel.SetFileInformationByHandle
    dispose.argtypes = (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
    dispose.restype = w.BOOL
    close = kernel.CloseHandle
    close.argtypes, close.restype = (w.HANDLE,), w.BOOL
    handle = create(str(path), 0x80010000, 1, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        return False
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except OSError:
        close(handle)
        return False
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or (info.st_dev, info.st_ino, info.st_size) != identity
                or getattr(info, "st_file_attributes", 0) & 0x400
                or hashlib.file_digest(stream, "sha256").hexdigest() != digest):
            return False
        delete = ctypes.c_ubyte(1)  # FILE_DISPOSITION_INFO
        return bool(dispose(msvcrt.get_osfhandle(stream.fileno()), 4,
                            ctypes.byref(delete), ctypes.sizeof(delete)))


def _cleanup_stage(stage, record):
    """Never enumerate, replace, or remove an unverified path."""
    if stage is None:
        return
    root, root_identity = stage
    try:
        if _stage_identity(root, directory=True) != root_identity:
            return
        if record is not None:
            path, parent_identity, identity, digest = record
            parent = path.parent
            if (parent != root and (parent.parent != root or
                                    not parent.name.startswith(".shadowplayer-update-"))):
                return
            if (_stage_identity(parent, directory=True) != parent_identity
                    or _stage_identity(path) != identity):
                return
            if os.name == "nt":
                if not _delete_windows_file(path, identity, digest):
                    return
            else:
                flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                parent_fd = os.open(parent, flags)
                try:
                    info = os.fstat(parent_fd)
                    if (info.st_dev, info.st_ino, 0) != parent_identity:
                        return
                    fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=parent_fd)
                    with os.fdopen(fd, "rb") as stream:
                        info = os.fstat(stream.fileno())
                        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                                or (info.st_dev, info.st_ino, info.st_size) != identity
                                or hashlib.file_digest(stream, "sha256").hexdigest() != digest):
                            return
                        current = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
                        if (current.st_dev, current.st_ino, current.st_size) != identity:
                            return
                        os.unlink(path.name, dir_fd=parent_fd)
                finally:
                    os.close(parent_fd)
            if parent != root and _stage_identity(parent, directory=True) == parent_identity:
                parent.rmdir()
        if _stage_identity(root, directory=True) == root_identity:
            root.rmdir()
    except (OSError, ValueError, NativeUpdateError):
        # Uncertain identity or an installer-held file is retained.
        return


class _AuthorizedCancellation(UpdateCancellation):
    def __init__(self, authorize):
        super().__init__()
        self.authorize = authorize
        self.next_check = 0.0

    def verify(self, *, force=False):
        if super().__call__():
            return False
        now = monotonic()
        if force or now >= self.next_check:
            if not self.authorize():
                self.set()
                return False
            self.next_check = now + 1.0
        return True

    def __call__(self):
        return not self.verify()

    def perform(self, action):
        if not self.verify(force=True):
            _fail("consent_required")
        return super().perform(action)


def _profile_authorized(automatic):
    from .native_profile import require_update_authority

    try:
        return require_update_authority(automatic=automatic)
    except Exception:
        return False


class NativeUpdate:
    """One local engine session. Paths and offers never come from IPC."""

    def __init__(self, *, service=None, platform=None, directory_factory=None, authorize=None):
        self._platform = _platform() if platform is None else platform
        if self._platform not in ("windows", "linux"):
            _fail("unsupported_platform")
        self._service = UpdateService() if service is None else service
        self._directory_factory = _private_directory if directory_factory is None else directory_factory
        self._authorize = _profile_authorized if authorize is None else authorize
        self._automatic = False
        self._grant = None
        self._cancel = _AuthorizedCancellation(
            lambda: bool(self._grant) and self._authorize(self._automatic) == self._grant
        )
        self._operation = Lock()
        self._state = Lock()
        self._closed = False
        self._offer = None
        self._verified = None
        self._manual_only = False
        self._directory = None
        self._stage = self._record = None
        self._handed = False

    def _discard_stage(self):
        if not self._handed:
            _cleanup_stage(self._stage, self._record)
        self._stage = self._record = None

    def _active(self):
        if self._closed or self._cancel.is_set():
            _fail("closed")
        if not self._cancel.verify(force=True):
            _fail("consent_required")

    def _validate(self, service, offer):
        if (type(offer) is not Offer or offer.platform != self._platform
                or offer.channel not in ("snapshot", "release")):
            _fail("check_failed")
        service._validate_offer(offer)
        kind = "setup" if self._platform == "windows" else "deb"
        version = _version(offer.version)
        current = _version(ENGINE_VERSION)
        tag = ("Snapshot-v" if offer.channel == "snapshot" else "v") + offer.version
        # Only a stable promotion may share the installed snapshot version.
        if (offer.kind != kind or offer.tag != tag or version < current
                or (version == current and offer.channel != "release")):
            _fail("unsupported")
        return offer

    def handle(self, op: str, params: dict) -> dict:
        """Handle one strictly validated operation. All consent is per operation."""
        if type(op) is not str or op not in ("update_check", "update_check_auto", "update_download", "update_install"):
            _fail("invalid_request")
        if type(params) is not dict or set(params) != {"consent"}:
            _fail("invalid_request")
        if params["consent"] is not True:
            _fail("consent_required")
        if not self._operation.acquire(blocking=False):
            _fail("busy")
        try:
            with self._state:
                if op in ("update_check", "update_check_auto") and not self._closed and not self._cancel.is_set():
                    # Keep the original authority mode through download and install.
                    self._automatic = op == "update_check_auto"
                    self._grant = self._authorize(self._automatic)
                self._active()
                service, offer, verified, directory = self._service, self._offer, self._verified, self._directory
                if op in ("update_check", "update_check_auto"):
                    self._discard_stage()
                    self._directory = None
                    self._handed = False
                    self._offer = self._verified = None
                    self._manual_only = False
                elif op == "update_install":
                    # A failed or uncertain launch cannot be replayed.
                    self._offer = self._verified = None
            if op in ("update_check", "update_check_auto"):
                try:
                    result = service.check_result(
                        INSTALLED_TAG, platform=self._platform, channel="snapshot", consent=True,
                        kind="setup" if self._platform == "windows" else "deb", cancel=self._cancel,
                    )
                    if type(result) is not UpdateCheckResult or result.newer_packages_unavailable:
                        _fail("check_failed")
                    offer = None if result.offer is None else self._validate(service, result.offer)
                    manual_only = (offer is not None and self._platform == "linux"
                                   and not _linux_deb_opener_available())
                except NativeUpdateError:
                    raise
                except Exception:
                    _fail("check_failed")
                with self._state:
                    self._active()
                    self._offer = offer
                    self._manual_only = manual_only
                if offer is None:
                    return {"available": False, "version": "", "url": "", "sha256": "", "bytes": 0}
                response = {"available": True, "version": offer.version, "url": offer.url,
                            "sha256": offer.sha256, "bytes": offer.size}
                if manual_only:
                    response["manual_only"] = True
                return response
            if op == "update_download":
                if offer is None or verified is not None:
                    _fail("no_offer")
                if self._manual_only:
                    _fail("unsupported")
                if self._platform == "linux" and not _linux_deb_opener_available():
                    with self._state:
                        self._active()
                        self._manual_only = True
                    _fail("unsupported")
                try:
                    self._validate(service, offer)
                    if directory is None:
                        try:
                            directory = self._directory_factory(self._platform)
                            if not isinstance(directory, Path) or not directory.is_dir():
                                _fail("storage_unavailable")
                            _regular_path(directory)
                        except Exception:
                            _fail("storage_unavailable")
                    with self._state:
                        if self._directory_factory is _private_directory:
                            self._stage = (directory, _stage_identity(directory, directory=True))
                        self._active()
                        self._directory = directory
                    downloaded = service.download(offer, directory, consent=True, cancel=self._cancel)
                    if (type(downloaded) is not Verified or downloaded.offer is not offer
                            or type(downloaded.manual_install_only) is not bool):
                        _fail("download_failed")
                    path = _regular_path(downloaded.path)
                    parent = path.parent
                    if (path.name != offer.name or not (parent == directory or
                            parent.parent == directory and parent.name.startswith(".shadowplayer-update-"))):
                        _fail("download_failed")
                except NativeUpdateError:
                    with self._state:
                        self._discard_stage()
                        self._directory = None
                    raise
                except Exception:
                    with self._state:
                        self._discard_stage()
                        self._directory = None
                    _fail("download_failed")
                with self._state:
                    if self._stage is not None:
                        self._record = (path, _stage_identity(parent, directory=True),
                                        _stage_identity(path), offer.sha256)
                    try:
                        self._active()
                    except NativeUpdateError:
                        self._discard_stage()
                        raise
                    manual_only = (downloaded.manual_install_only or
                                   self._platform == "linux" and not _linux_deb_opener_available())
                    if manual_only:
                        # Remove only the verified file in our own private staging directory.
                        self._discard_stage()
                        self._directory = None
                        if self._platform != "linux":
                            self._offer = None
                            _fail("unsupported")
                        self._manual_only = True
                        return {"downloaded": False, "sha256": offer.sha256, "manual_only": True}
                    self._verified = downloaded
                return {"downloaded": True, "sha256": offer.sha256}
            if verified is None or offer is None or verified.offer is not offer:
                _fail("no_download")
            if verified.manual_install_only or offer.kind not in ("setup", "deb"):
                _fail("unsupported")
            if self._platform == "linux" and not _linux_deb_opener_available():
                with self._state:
                    self._active()
                    self._discard_stage()
                    self._verified = self._directory = None
                    self._manual_only = True
                _fail("unsupported")
            try:
                self._validate(service, offer)
                with self._state:
                    self._active()
                    self._handed = True  # Never remove a file after a possible OS handoff.
                process = service.install(verified, consent=True, cancel=self._cancel)
                if not callable(getattr(process, "wait", None)):
                    _fail("install_failed")
            except NativeUpdateError:
                raise
            except Exception:
                _fail("install_failed")
            return {"started": True}
        finally:
            with self._state:
                if self._closed:
                    self._discard_stage()
            self._operation.release()

    def close(self) -> None:
        """Revoke in-flight work without waiting for a blocked transport or installer."""
        self._cancel.set()
        with self._state:
            self._closed = True
            if not self._operation.locked():
                self._discard_stage()
            self._offer = self._verified = self._directory = self._service = None
