"""Local, consent-bound update session for the native desktop engine.

OpenAI-Codex_Update
"""

from __future__ import annotations

import os
from pathlib import Path
import platform as system_platform
import stat
import sys
import tempfile
from threading import Lock

from .update_service import (
    Offer, UpdateCancellation, UpdateCheckResult, UpdateService, Verified, _regular_path,
)

INSTALLED_TAG = "Snapshot-v1.1.1"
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
    return _windows_directory() if platform == "windows" else _linux_directory()


class NativeUpdate:
    """One local engine session. Paths and offers never come from IPC."""

    def __init__(self, *, service=None, platform=None, directory_factory=None):
        self._platform = _platform() if platform is None else platform
        if self._platform not in ("windows", "linux"):
            _fail("unsupported_platform")
        self._service = UpdateService() if service is None else service
        self._directory_factory = _private_directory if directory_factory is None else directory_factory
        self._cancel = UpdateCancellation()
        self._operation = Lock()
        self._state = Lock()
        self._closed = False
        self._offer = None
        self._verified = None
        self._directory = None

    def _active(self):
        if self._closed or self._cancel.is_set():
            _fail("closed")

    def _validate(self, service, offer):
        if (type(offer) is not Offer or offer.platform != self._platform
                or offer.channel not in ("snapshot", "release")):
            _fail("check_failed")
        service._validate_offer(offer)
        kind = "setup" if self._platform == "windows" else "deb"
        version = tuple(map(int, offer.version.split(".")))
        tag = ("Snapshot-v" if offer.channel == "snapshot" else "v") + offer.version
        # OpenAI-Codex_UpdateIntent: only a stable promotion may share this version.
        if (offer.kind != kind or offer.tag != tag or version < (1, 1, 1)
                or (version == (1, 1, 1) and offer.channel != "release")):
            _fail("unsupported")
        return offer

    def handle(self, op: str, params: dict) -> dict:
        """Handle one strictly validated operation. All consent is per operation."""
        if type(op) is not str or op not in ("update_check", "update_download", "update_install"):
            _fail("invalid_request")
        if type(params) is not dict or set(params) != {"consent"}:
            _fail("invalid_request")
        if params["consent"] is not True:
            _fail("consent_required")
        if not self._operation.acquire(blocking=False):
            _fail("busy")
        try:
            with self._state:
                self._active()
                service, offer, verified, directory = self._service, self._offer, self._verified, self._directory
                if op == "update_check":
                    self._offer = self._verified = None
                elif op == "update_install":
                    # A failed or uncertain launch cannot be replayed.
                    self._offer = self._verified = None
            if op == "update_check":
                try:
                    result = service.check_result(
                        INSTALLED_TAG, platform=self._platform, channel="snapshot", consent=True,
                        kind="setup" if self._platform == "windows" else "deb", cancel=self._cancel,
                    )
                    if type(result) is not UpdateCheckResult or result.newer_packages_unavailable:
                        _fail("check_failed")
                    offer = None if result.offer is None else self._validate(service, result.offer)
                except NativeUpdateError:
                    raise
                except Exception:
                    _fail("check_failed")
                with self._state:
                    self._active()
                    self._offer = offer
                if offer is None:
                    return {"available": False, "version": "", "url": "", "sha256": "", "bytes": 0}
                return {"available": True, "version": offer.version, "url": offer.url,
                        "sha256": offer.sha256, "bytes": offer.size}
            if op == "update_download":
                if offer is None or verified is not None:
                    _fail("no_offer")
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
                        self._active()
                        self._directory = directory
                    downloaded = service.download(offer, directory, consent=True, cancel=self._cancel)
                    if type(downloaded) is not Verified or downloaded.offer is not offer:
                        _fail("download_failed")
                    path = _regular_path(downloaded.path)
                    parent = path.parent
                    if (path.name != offer.name or not (parent == directory or
                            parent.parent == directory and parent.name.startswith(".shadowplayer-update-"))):
                        _fail("download_failed")
                except NativeUpdateError:
                    raise
                except Exception:
                    _fail("download_failed")
                with self._state:
                    self._active()
                    self._verified = downloaded
                return {"downloaded": True, "sha256": offer.sha256}
            if verified is None or offer is None or verified.offer is not offer:
                _fail("no_download")
            if verified.manual_install_only or offer.kind not in ("setup", "deb"):
                _fail("unsupported")
            try:
                self._validate(service, offer)
                process = service.install(verified, consent=True, cancel=self._cancel)
                if not callable(getattr(process, "wait", None)):
                    _fail("install_failed")
            except NativeUpdateError:
                raise
            except Exception:
                _fail("install_failed")
            return {"started": True}
        finally:
            self._operation.release()

    def close(self) -> None:
        """Revoke in-flight work without waiting for a blocked transport or installer."""
        self._cancel.set()
        with self._state:
            self._closed = True
            self._offer = self._verified = self._directory = self._service = None
