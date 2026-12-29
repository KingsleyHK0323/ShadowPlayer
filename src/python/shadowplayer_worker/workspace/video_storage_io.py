"""Local-only video storage with durable, explicitly reviewed removal intents.

The host must provide an exclusive registry lease and durable intent writes.
Recovery never deletes or retries a removal. Linux physical removal requires
a private, caller-provisioned source directory and a cooperative writer lock.
"""

# OpenAI-Codex_SourceCode01
# OpenAI-Codex_WinStorageU
# OpenAI-Codex_VideoResultBounded58
# OpenAI-Codex_ReceiptGuardAI

from contextlib import contextmanager, nullcontext
import ctypes
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import ntpath
import os
from pathlib import Path, PureWindowsPath
import re
import secrets
import stat
import sys
import threading
import time
from typing import Callable, ContextManager, Protocol

from .video_storage import (
    Approval, FileEvidence, RemovalPlan, ResultReceipt, VideoReference,
    _identity, _path_key, confirmations_valid, plan_removal, result_available, space_usage,
)


class StorageError(Exception):
    """A bounded error code; recovery_name identifies a retained staging file."""

    def __init__(self, code: str, recovery_name: str | None = None, *,
                 phase: str | None = None, cause_phase: str | None = None):
        super().__init__(code)
        self.code = code
        self.recovery_name = recovery_name
        # Fixed internal phase codes contain no OS messages or paths.
        self.phase = phase
        self.cause_phase = cause_phase


@dataclass(frozen=True)
class Registration:
    reference: VideoReference
    cache_owned: bool
    result: FileEvidence | None
    # Only a verified video-result/2 bundle may share this identifier.
    result_group: str | None = None


@dataclass(frozen=True)
class RegistrySnapshot:
    revision: str
    entries: tuple[Registration, ...]


@dataclass(frozen=True)
class RemovalIntent:
    intent_id: str
    revision: str
    reference_id: str
    action: str
    plan_id: str
    approvals: tuple[Approval, ...]
    target: FileEvidence
    result: ResultReceipt | None
    staging_path: str


class RegistryTransaction(Protocol):
    """An exclusive registry lease, not an uncommitted database transaction.

    Each mutating method must be durable before it returns. commit atomically
    updates the reference and the intent state to committed. A raised error may
    follow a durable commit, so callers must read the intent state back.
    """

    def hold_target(self, target: FileEvidence, check: Callable[[], None]) -> ContextManager[None]: ...

    def snapshot(self) -> RegistrySnapshot: ...

    def verify_result(self, reference_id: str) -> ResultReceipt | None:
        """Reopen the independent SQLite result, export and run supported prediction.

        Bind the receipt to the registered source digest and reference. Do not
        require the source file to exist or accept UI-provided evidence.
        """
        ...

    def persist_intent(self, intent: RemovalIntent) -> None:
        """Insert a unique prepared intent durably, without changing references."""
        ...

    def get_intent(self, intent_id: str) -> tuple[RemovalIntent, str] | None: ...

    def pending_intents(self) -> tuple[tuple[RemovalIntent, str], ...]: ...

    def set_intent_state(self, intent_id: str, expected: str, state: str) -> None:
        """Durable compare-and-set. Never execute filesystem operations here."""
        ...

    def commit(self, revision: str, reference_id: str, action: str,
               *, intent_id: str | None = None) -> None:
        """Durably update only this reference and, if given, its staged intent."""
        ...


class Registry(Protocol):
    def transaction(self) -> ContextManager[RegistryTransaction]: ...


@dataclass(frozen=True)
class Challenge:
    token: str
    stage: str
    target_path: str | None
    plan: RemovalPlan
    expires_in: float


@dataclass(frozen=True)
class _Pending:
    reference_id: str
    action: str
    stage: str
    fingerprint: str
    plan: RemovalPlan
    deadline: float


def _key(file: FileEvidence) -> tuple[str, int, int]:
    return file.platform, file.device, file.inode


def _same_stat(info, file: FileEvidence) -> bool:
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not (getattr(info, "st_file_attributes", 0) & 0x400)
            and (info.st_dev, info.st_ino, info.st_size, info.st_nlink)
            == (file.device, file.inode, file.size, file.links))


def _verify_fd(fd: int, file: FileEvidence) -> None:
    before = os.fstat(fd)
    if not _same_stat(before, file):
        raise StorageError("file_identity")
    os.lseek(fd, 0, os.SEEK_SET)
    digest = sha256()
    remaining = file.size
    while remaining:
        chunk = os.read(fd, min(1024 * 1024, remaining))
        if not chunk:
            raise StorageError("file_identity")
        digest.update(chunk)
        remaining -= len(chunk)
    extra = os.read(fd, 1)
    after = os.fstat(fd)
    if (extra or digest.hexdigest() != file.digest or not _same_stat(after, file)
            or (before.st_mtime_ns, before.st_ctime_ns) != (after.st_mtime_ns, after.st_ctime_ns)):
        raise StorageError("file_identity")
    os.lseek(fd, 0, os.SEEK_SET)


def _linux_local(fd: int, *, allow_overlay: bool = True) -> None:
    # Only known local filesystem types are accepted. Network filesystems fail closed.
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        call = libc.fstatfs
    except AttributeError:
        raise StorageError("local_filesystem") from None
    call.argtypes = [ctypes.c_int, ctypes.c_void_p]
    call.restype = ctypes.c_int
    buffer = (ctypes.c_long * 32)()
    local_types = (0xEF53, 0x58465342, 0x9123683E, 0x01021994)
    if allow_overlay:
        local_types += (0x794C7630,)
    if call(fd, ctypes.byref(buffer)) != 0 or buffer[0] not in local_types:
        raise StorageError("local_filesystem")


@contextmanager
def _linux_dir(path: str):
    # Walk only the explicitly registered path, never directory contents.
    if not path.startswith("/") or path.startswith("//") or ".." in Path(path).parts:
        raise StorageError("invalid_path")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open("/", flags)
    try:
        for part in Path(path).parts[1:]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        _linux_local(fd)
        yield fd
    finally:
        os.close(fd)



def _linux_reference_stat(file: FileEvidence):
    # Resolve from the local root without crossing mounts or following any link.
    # O_PATH obtains metadata only. Unsupported kernels fail closed.
    if (not sys.platform.startswith("linux") or ctypes.sizeof(ctypes.c_void_p) != 8
            or os.uname().machine not in ("x86_64", "aarch64") or not hasattr(os, "O_PATH")):
        raise StorageError("reference_identity")
    path = file.path
    if (not path.startswith("/") or path.startswith("//") or "\0" in path
            or str(Path(path)) != path or ".." in Path(path).parts or path == "/"):
        raise StorageError("reference_identity")

    class OpenHow(ctypes.Structure):
        _fields_ = [("flags", ctypes.c_uint64), ("mode", ctypes.c_uint64),
                    ("resolve", ctypes.c_uint64)]

    libc = ctypes.CDLL(None, use_errno=True)
    syscall = libc.syscall
    syscall.restype = ctypes.c_long
    root = os.open("/", os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    fd = -1
    try:
        _linux_local(root, allow_overlay=False)
        # RESOLVE_NO_XDEV | NO_MAGICLINKS | NO_SYMLINKS | BENEATH.
        how = OpenHow(os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, 0, 0x0F)
        fd = syscall(ctypes.c_long(437), ctypes.c_int(root), ctypes.c_char_p(os.fsencode(path[1:])),
                     ctypes.byref(how), ctypes.c_size_t(ctypes.sizeof(how)))
        if fd < 0:
            raise StorageError("reference_identity")
        _linux_local(fd, allow_overlay=False)
        return os.fstat(fd)
    finally:
        if fd >= 0:
            os.close(fd)
        os.close(root)


def _windows_reference_stat(file: FileEvidence):
    # Open each component relative to its held parent with reparse traversal
    # disabled. No FILE_READ_DATA access is requested for the final file.
    import msvcrt
    from ctypes import wintypes

    path = PureWindowsPath(file.path)
    if (not path.is_absolute() or len(path.drive) != 2 or not path.drive[0].isascii()
            or not path.drive[0].isalpha() or path.drive[1] != ":"
            or str(path) != file.path or len(path.parts) < 2):
        raise StorageError("reference_identity")
    parts = path.parts[1:]
    if any(not part or part in (".", "..") or part.endswith((" ", "."))
           or any(c in part for c in '\x00<>:"/\\|?*') for part in parts):
        raise StorageError("reference_identity")

    class UnicodeString(ctypes.Structure):
        _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT),
                    ("Buffer", wintypes.LPWSTR)]

    class ObjectAttributes(ctypes.Structure):
        _fields_ = [("Length", wintypes.ULONG), ("RootDirectory", wintypes.HANDLE),
                    ("ObjectName", ctypes.POINTER(UnicodeString)), ("Attributes", wintypes.ULONG),
                    ("SecurityDescriptor", ctypes.c_void_p), ("SecurityQualityOfService", ctypes.c_void_p)]

    class IoStatus(ctypes.Structure):
        _fields_ = [("Status", ctypes.c_void_p), ("Information", ctypes.c_size_t)]

    class AttributeTag(ctypes.Structure):
        _fields_ = [("Attributes", wintypes.DWORD), ("Tag", wintypes.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    nt = ctypes.WinDLL("ntdll")
    drive = kernel.GetDriveTypeW
    drive.argtypes, drive.restype = [wintypes.LPCWSTR], wintypes.UINT
    if drive(path.anchor) != 3:
        raise StorageError("reference_identity")
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = [wintypes.HANDLE], wintypes.BOOL
    attributes = kernel.GetFileInformationByHandleEx
    attributes.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    attributes.restype = wintypes.BOOL
    final_name = kernel.GetFinalPathNameByHandleW
    final_name.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    final_name.restype = wintypes.DWORD
    open_relative = nt.NtCreateFile
    open_relative.argtypes = [ctypes.POINTER(wintypes.HANDLE), wintypes.ULONG,
                              ctypes.POINTER(ObjectAttributes), ctypes.POINTER(IoStatus),
                              ctypes.c_void_p, wintypes.ULONG, wintypes.ULONG,
                              wintypes.ULONG, wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG]
    open_relative.restype = wintypes.LONG

    def check_handle(handle, directory):
        info = AttributeTag()
        if (not attributes(handle, 9, ctypes.byref(info), ctypes.sizeof(info))
                or info.Attributes & 0x400 or bool(info.Attributes & 0x10) != directory):
            raise StorageError("reference_identity")

    def check_name(handle, expected):
        buf = ctypes.create_unicode_buffer(32768)
        length = final_name(handle, buf, len(buf), 0)
        if (not 0 < length < len(buf) or not buf.value.startswith("\\\\?\\")
                or ntpath.normcase(buf.value[4:]) != ntpath.normcase(expected)):
            raise StorageError("reference_identity")

    handles = []
    try:
        # READ_ATTRIBUTES | SYNCHRONIZE, plus TRAVERSE for directories only.
        # No file data access, directory listing, or share-delete is requested.
        root = create(path.anchor, 0x1000A0, 3, None, 3, 0x02200000, None)
        if root == ctypes.c_void_p(-1).value or not root:
            raise StorageError("reference_identity")
        handles.append(root)
        check_handle(root, True)
        check_name(root, path.anchor)
        for index, part in enumerate(parts):
            encoded = part.encode("utf-16-le")
            if not encoded or len(encoded) > 65532:
                raise StorageError("reference_identity")
            buf = ctypes.create_unicode_buffer(part)
            name = UnicodeString(len(encoded), len(encoded) + 2, ctypes.cast(buf, wintypes.LPWSTR))
            # OBJ_CASE_INSENSITIVE | OBJ_DONT_REPARSE.
            obj = ObjectAttributes(ctypes.sizeof(ObjectAttributes), handles[-1],
                                   ctypes.pointer(name), 0x1040, None, None)
            result, status = wintypes.HANDLE(), IoStatus()
            directory = index < len(parts) - 1
            # FILE_OPEN_REPARSE_POINT | FILE_SYNCHRONOUS_IO_NONALERT and
            # FILE_DIRECTORY_FILE or FILE_NON_DIRECTORY_FILE.
            options = 0x00200020 | (1 if directory else 0x40)
            access = 0x1000A0 if directory else 0x100080
            code = open_relative(ctypes.byref(result), access, ctypes.byref(obj),
                                 ctypes.byref(status), None, 0, 3, 1, options, None, 0)
            if code != 0 or not result.value:
                raise StorageError("reference_identity")
            handles.append(result.value)
            check_handle(result.value, directory)
        check_name(handles[-1], file.path)
        fd = msvcrt.open_osfhandle(handles[-1], os.O_RDONLY | os.O_BINARY)
        handles.pop()  # The descriptor owns the final handle.
        try:
            return os.fstat(fd)
        finally:
            os.close(fd)
    finally:
        for handle in reversed(handles):
            close(handle)


def _verify_reference_metadata(file: FileEvidence) -> None:
    """Check previously authorized identity without reading any file content."""
    try:
        space_usage((VideoReference("check", file),))
        if file.links != 1:
            raise StorageError("reference_identity")
        if os.name == "nt" and file.platform == "windows":
            info = _windows_reference_stat(file)
        elif sys.platform.startswith("linux") and file.platform == "posix":
            info = _linux_reference_stat(file)
        else:
            raise StorageError("reference_identity")
        if not _same_stat(info, file):
            raise StorageError("reference_identity")
    except (OSError, ValueError, TypeError, AttributeError, OverflowError, ctypes.ArgumentError):
        raise StorageError("reference_identity") from None

def _windows_relative_name_matches(path: str, previous: str, name: str) -> bool:
    # Only same-directory renames on the originally verified volume are valid.
    current, old = PureWindowsPath(path), PureWindowsPath(previous)
    if (not current.is_absolute() or len(current.drive) != 2
            or str(current.parent) != str(old.parent) or current.drive != old.drive
            or not name.startswith("\\") or name.startswith("\\\\")
            or "/" in name or "\0" in name or any(p in (".", "..", "") for p in name[1:].split("\\"))):
        return False
    return ntpath.normcase(name) == ntpath.normcase(str(current)[len(current.drive):])


def _windows_handle_path(handle, file: FileEvidence, *, renamed_from: str | None = None) -> None:
    from ctypes import wintypes

    path = PureWindowsPath(file.path)
    if not path.is_absolute() or len(path.drive) != 2 or path.drive[1] != ":":
        raise StorageError("invalid_path")
    for part in reversed(path.parents):
        info = os.lstat(str(part))
        if getattr(info, "st_file_attributes", 0) & 0x400:
            raise StorageError("file_identity")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    class AttributeTagInfo(ctypes.Structure):
        _fields_ = [("FileAttributes", wintypes.DWORD), ("ReparseTag", wintypes.DWORD)]

    get_info = kernel.GetFileInformationByHandleEx
    get_info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    get_info.restype = wintypes.BOOL
    info = AttributeTagInfo()
    if not get_info(handle, 9, ctypes.byref(info), ctypes.sizeof(info)) or info.FileAttributes & 0x410:
        raise StorageError("file_identity", phase="windows_attributes")
    if renamed_from is not None:
        # FileNameInfo queries the held handle without reopening a DELETE-access
        # file. Initial open already verified the volume; only same-directory
        # renames are permitted. A stale or ambiguous name fails closed.
        buffer = ctypes.create_string_buffer(4 + 32768 * 2)
        if not get_info(handle, 2, buffer, len(buffer)):
            raise StorageError("file_identity", phase="windows_name")
        length = int.from_bytes(buffer.raw[:4], "little")
        if not 0 < length <= len(buffer) - 4 or length % 2:
            raise StorageError("file_identity", phase="windows_name")
        try:
            name = ctypes.string_at(ctypes.addressof(buffer) + 4, length).decode("utf-16-le")
        except UnicodeError:
            raise StorageError("file_identity", phase="windows_name") from None
        if not _windows_relative_name_matches(file.path, renamed_from, name):
            raise StorageError("file_identity", phase="windows_name")
        return
    final = kernel.GetFinalPathNameByHandleW
    final.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
    final.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(32768)
    length = final(handle, buffer, len(buffer), 0)
    if (not 0 < length < len(buffer) or not buffer.value.startswith("\\\\?\\")
            or ntpath.normcase(buffer.value[4:]) != ntpath.normcase(file.path)):
        raise StorageError("file_identity", phase="windows_path")

def _windows_open(file: FileEvidence, deleting: bool) -> int:
    import msvcrt
    from ctypes import wintypes

    path = PureWindowsPath(file.path)
    if not path.is_absolute() or len(path.drive) != 2 or path.drive[1] != ":":
        raise StorageError("invalid_path")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    drive_type = kernel.GetDriveTypeW
    drive_type.argtypes = [wintypes.LPCWSTR]
    drive_type.restype = wintypes.UINT
    if drive_type(path.anchor) != 3:
        raise StorageError("local_filesystem")
    for part in reversed(path.parents):
        info = os.lstat(str(part))
        if getattr(info, "st_file_attributes", 0) & 0x400:
            raise StorageError("file_identity")
    info = os.lstat(file.path)
    if getattr(info, "st_file_attributes", 0) & 0x400 or stat.S_ISLNK(info.st_mode):
        raise StorageError("file_identity")
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    handle = create(file.path, 0x80000000 | (0x10000 if deleting else 0),
                    1, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise StorageError("file_open")
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    try:
        _windows_handle_path(handle, file)
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        close(handle)
        raise
    return fd


@contextmanager
def _open_verified(file: FileEvidence, *, deleting: bool = False):
    # Validate the supplied path and evidence before opening anything.
    space_usage((VideoReference("check", file),))
    if file.links != 1:
        raise StorageError("additional_links")
    if os.name == "nt" and file.platform == "windows":
        fd = _windows_open(file, deleting)
        try:
            _verify_fd(fd, file)
            yield fd, None
        finally:
            os.close(fd)
    elif sys.platform.startswith("linux") and file.platform == "posix" and hasattr(os, "O_NOFOLLOW"):
        path = Path(file.path)
        with _linux_dir(str(path.parent)) as parent:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent)
            try:
                _linux_local(fd)
                _verify_fd(fd, file)
                yield fd, parent
            finally:
                os.close(fd)
    else:
        raise StorageError("unsupported_platform")


def _windows_remove(fd: int) -> None:
    import msvcrt
    from ctypes import wintypes

    class Disposition(ctypes.Structure):
        _fields_ = [("DeleteFile", ctypes.c_ubyte)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    set_info = kernel.SetFileInformationByHandle
    set_info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    set_info.restype = wintypes.BOOL
    info = Disposition(True)
    if not set_info(msvcrt.get_osfhandle(fd), 4, ctypes.byref(info), ctypes.sizeof(info)):
        raise StorageError("remove_refused")


def _rename_no_replace(source_fd: int, source: str, dest_fd: int, dest: str) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        rename = libc.renameat2
    except AttributeError:
        raise StorageError("staging_unavailable") from None
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(source_fd, os.fsencode(source), dest_fd, os.fsencode(dest), 1) != 0:
        raise StorageError("staging_move_failed")


def _windows_rename(fd: int, destination: str) -> None:
    # Rename the open handle without replacing an existing destination.
    import msvcrt
    from ctypes import wintypes

    class RenameInfo(ctypes.Structure):
        _fields_ = [("ReplaceIfExists", ctypes.c_ubyte), ("RootDirectory", wintypes.HANDLE),
                    ("FileNameLength", wintypes.DWORD), ("FileName", wintypes.WCHAR * 1)]

    path = PureWindowsPath(destination)
    if not path.is_absolute() or len(path.drive) != 2:
        raise StorageError("invalid_path")
    encoded = destination.encode("utf-16-le")
    offset = RenameInfo.FileName.offset
    # FileNameLength excludes the terminating WCHAR.
    buffer = ctypes.create_string_buffer(max(ctypes.sizeof(RenameInfo), offset + len(encoded) + 2))
    info = ctypes.cast(buffer, ctypes.POINTER(RenameInfo)).contents
    info.ReplaceIfExists = 0
    info.RootDirectory = None
    info.FileNameLength = len(encoded)
    ctypes.memmove(ctypes.addressof(buffer) + offset, encoded, len(encoded))
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    call = kernel.SetFileInformationByHandle
    call.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    call.restype = wintypes.BOOL
    if not call(msvcrt.get_osfhandle(fd), 3, buffer, len(buffer)):
        raise StorageError("staging_move_failed")


def _stage_path(file: FileEvidence, intent_id: str) -> str:
    if type(intent_id) is not str or re.fullmatch(r"[0-9a-f]{32}", intent_id) is None:
        raise StorageError("invalid_intent")
    return str(Path(file.path).with_name(".shadowplayer-stage-" + intent_id))


def _same_file(left: FileEvidence, right: FileEvidence) -> bool:
    return (_identity(left) == _identity(right)
            or (left.platform, _path_key(left)) == (right.platform, _path_key(right)))


def _check_open_path(fd: int, parent: int | None, file: FileEvidence, *,
                     renamed_from: str | None = None) -> None:
    _verify_fd(fd, file)
    if parent is None:
        # Recheck the held handle without reopening a DELETE-access file.
        import msvcrt
        _windows_handle_path(msvcrt.get_osfhandle(fd), file, renamed_from=renamed_from)
        return
    else:
        with _linux_dir(str(Path(file.path).parent)) as current:
            if (os.fstat(current).st_dev, os.fstat(current).st_ino) != (
                    os.fstat(parent).st_dev, os.fstat(parent).st_ino):
                raise StorageError("parent_changed")
        info = os.stat(Path(file.path).name, dir_fd=parent, follow_symlinks=False)
    if not _same_stat(info, file):
        raise StorageError("file_identity")


def _private_parent(parent: int, file: FileEvidence, staging: str | None) -> None:
    if not staging or Path(staging) != Path(file.path).parent:
        raise StorageError("staging_unavailable")
    info = os.fstat(parent)
    mode = stat.S_IMODE(info.st_mode)
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
            or mode & 0o077 or mode & 0o300 != 0o300):
        raise StorageError("staging_unavailable")
    try:
        writable = os.access(".", os.W_OK | os.X_OK, dir_fd=parent, effective_ids=True)
        readonly = os.fstatvfs(parent).f_flag & os.ST_RDONLY
    except (OSError, NotImplementedError, TypeError, AttributeError):
        raise StorageError("staging_unavailable") from None
    if not writable or readonly:
        raise StorageError("staging_unavailable")


def _check_removable(fd: int, parent: int | None, file: FileEvidence, staging: str | None) -> None:
    # Check the held identity and explicit read-only signals before recording an intent.
    _check_open_path(fd, parent, file)
    info = os.fstat(fd)
    if not info.st_mode & stat.S_IWUSR or getattr(info, "st_file_attributes", 0) & 0x1:
        raise StorageError("file_read_only")
    if parent is not None:
        _private_parent(parent, file, staging)
        if info.st_uid != os.geteuid():
            raise StorageError("file_owner")


@contextmanager
def _hold_result(receipt: ResultReceipt | None):
    if receipt is None:
        yield lambda: None
        return
    with _open_verified(receipt.file) as (fd, parent):
        if parent is not None:
            import fcntl
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                raise StorageError("result_busy") from None
        def recheck():
            _check_open_path(fd, parent, receipt.file)
            os.lseek(fd, 0, os.SEEK_SET)
            header = os.read(fd, 16)
            os.lseek(fd, 0, os.SEEK_SET)
            if header != b"SQLite format 3\x00":
                raise StorageError("independent_result_unverified")
            for suffix in ("-wal", "-shm", "-journal"):
                try:
                    if parent is None:
                        os.lstat(receipt.file.path + suffix)
                    else:
                        os.stat(Path(receipt.file.path).name + suffix, dir_fd=parent,
                                follow_symlinks=False)
                except FileNotFoundError:
                    continue
                raise StorageError("result_sidecar")
        recheck()
        yield recheck


class _StagedFile:
    def __init__(self, fd: int, parent: int | None, intent: RemovalIntent, staging: str | None):
        self.fd, self.parent, self.intent = fd, parent, intent
        self.staging = staging
        self.file = intent.target
        self.staged = replace(self.file, path=intent.staging_path)
        self.moved = False
        if intent.staging_path != _stage_path(self.file, intent.intent_id):
            raise StorageError("invalid_intent")
        if parent is not None:
            import fcntl
            _private_parent(parent, self.file, staging)
            try:
                fcntl.flock(parent, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise StorageError("staging_busy") from None

    def preflight(self):
        _check_removable(self.fd, self.parent, self.file, self.staging)
        try:
            if self.parent is None:
                os.lstat(self.staged.path)
            else:
                os.stat(Path(self.staged.path).name, dir_fd=self.parent, follow_symlinks=False)
        except FileNotFoundError:
            return
        raise StorageError("staging_exists")

    def move(self):
        self.preflight()
        if self.parent is None:
            _windows_rename(self.fd, self.staged.path)
        else:
            _rename_no_replace(self.parent, Path(self.file.path).name,
                               self.parent, Path(self.staged.path).name)
        self.moved = True
        self.verify()

    def check_current(self):
        _check_open_path(self.fd, self.parent, self.staged if self.moved else self.file,
                         renamed_from=self.file.path if self.moved else None)

    def verify(self):
        _check_open_path(self.fd, self.parent, self.staged, renamed_from=self.file.path)

    def restore(self):
        self.verify()
        if self.parent is None:
            _windows_rename(self.fd, self.file.path)
        else:
            _rename_no_replace(self.parent, Path(self.staged.path).name,
                               self.parent, Path(self.file.path).name)
        self.moved = False
        _check_open_path(self.fd, self.parent, self.file, renamed_from=self.staged.path)

    def finish(self):
        self.verify()
        if self.parent is None:
            _windows_remove(self.fd)
        else:
            # POSIX has no unlink-by-handle. Recheck the private directory,
            # held descriptor and name immediately before the cooperative unlink.
            _private_parent(self.parent, self.file, self.staging)
            before = os.fstat(self.fd)
            named = os.stat(Path(self.staged.path).name, dir_fd=self.parent, follow_symlinks=False)
            if not _same_stat(before, self.staged) or not _same_stat(named, self.staged):
                raise StorageError("file_identity")
            try:
                os.unlink(Path(self.staged.path).name, dir_fd=self.parent)
                after = os.fstat(self.fd)
            except OSError:
                raise StorageError("recovery_uncertain", self.staged.path, phase="final_remove") from None
            # A hostile same-account rename race cannot be prevented here.
            # Never finalize or retry if the held inode does not show an unlink.
            if ((after.st_dev, after.st_ino, after.st_size) !=
                    (before.st_dev, before.st_ino, before.st_size) or after.st_nlink != 0):
                raise StorageError("recovery_uncertain", self.staged.path, phase="final_remove")
        self.moved = False


@contextmanager
def _staged_file(intent: RemovalIntent, staging: str | None):
    with _open_verified(intent.target, deleting=True) as (fd, parent):
        staged = _StagedFile(fd, parent, intent, staging)
        staged.preflight()
        yield staged


def _intent_state(tx: RegistryTransaction, intent: RemovalIntent) -> str:
    record = tx.get_intent(intent.intent_id)
    if record is None or record[0] != intent or record[1] not in (
            "prepared", "staged", "committed", "restored", "aborted", "finalized"):
        raise StorageError("intent_state_unknown", intent.staging_path)
    return record[1]


def _transition(tx: RegistryTransaction, intent: RemovalIntent, before: str, after: str) -> None:
    tx.set_intent_state(intent.intent_id, before, after)
    if _intent_state(tx, intent) != after:
        raise StorageError("intent_state_unknown", intent.staging_path)


class VideoStorageService:
    """Operate on registered IDs only. Never retry a pending physical removal."""

    def __init__(self, registry: Registry, *, staging: str | None = None,
                 clock=time.monotonic, lifetime: float = 120.0):
        if not 0 < lifetime <= 300:
            raise ValueError("invalid_lifetime")
        self._registry = registry
        self._staging = staging
        self._clock = clock
        self._lifetime = lifetime
        self._pending: dict[str, _Pending] = {}
        self._lock = threading.Lock()

    def _delete_references(self, tx, reference_id):
        # The real registry supplies the complete authorized receipt set. The
        # standalone protocol remains usable without filesystem inventory.
        from .video_registry import VideoRegistry
        if not isinstance(self._registry, VideoRegistry):
            return ()
        files = tx.delete_reference_files(reference_id)
        for file in files:
            _verify_reference_metadata(file)
        return files

    def _prepare(self, tx: RegistryTransaction, reference_id: str, action: str):
        if action not in ("unlink_reference", "clear_cache", "delete_source"):
            raise StorageError("invalid_action")
        snapshot = tx.snapshot()
        if not snapshot.revision:
            raise StorageError("registry_changed")
        if any(intent.reference_id == reference_id and state not in (
                "restored", "aborted", "finalized") for intent, state in tx.pending_intents()):
            raise StorageError("recovery_required")
        refs = tuple(entry.reference for entry in snapshot.entries)
        space_usage(refs)
        selected = [entry for entry in snapshot.entries if entry.reference.reference_id == reference_id]
        if len(selected) != 1:
            raise StorageError("unknown_reference")
        entry = selected[0]
        target = (entry.reference.source if action == "delete_source" else
                  entry.reference.cache if action == "clear_cache" else None)
        if action == "clear_cache" and target is not None and entry.cache_owned is not True:
            raise StorageError("cache_not_owned")
        receipt = None
        if target is not None:
            for item in snapshot.entries:
                if item.result is not None:
                    _identity(item.result)
                    if _same_file(target, item.result):
                        raise StorageError("result_is_media")
            with _open_verified(target):
                pass
        if action == "delete_source":
            if entry.result is None:
                raise StorageError("independent_result_unverified")
            peers = [item for item in snapshot.entries
                     if item.result is not None and _same_file(item.result, entry.result)]
            if len(peers) > 1 and (type(entry.result_group) is not str
                    or re.fullmatch(r"[0-9a-f]{32}", entry.result_group) is None
                    or any(item.result != entry.result or item.result_group != entry.result_group
                           for item in peers)):
                raise StorageError("independent_result_unverified")
            receipt = tx.verify_result(reference_id)
            if (receipt is None or receipt.file != entry.result
                    or receipt.source_reference_id != reference_id
                    or receipt.source_digest != entry.reference.source.digest
                    or not result_available(receipt, entry.reference.source)
                    or (len(peers) > 1 and receipt.result_id != entry.result_group)):
                raise StorageError("independent_result_unverified")
            for peer in peers:
                if peer.reference.reference_id == reference_id:
                    continue
                verified = tx.verify_result(peer.reference.reference_id)
                if (verified is None or verified.file != receipt.file
                        or verified.result_id != receipt.result_id
                        or verified.source_reference_id != peer.reference.reference_id
                        or verified.source_digest != peer.reference.source.digest
                        or not result_available(verified, peer.reference.source)):
                    raise StorageError("independent_result_unverified")
            for ref in refs:
                if any(_same_file(receipt.file, file) for file in (ref.source, ref.cache)
                       if file is not None):
                    raise StorageError("result_is_media")
            with _hold_result(receipt) as recheck:
                recheck()
        plan = plan_removal(refs, reference_id, action, receipt)
        if plan.blockers:
            raise StorageError("plan_blocked")
        if action == "delete_source":
            self._delete_references(tx, reference_id)
        payload = (asdict(snapshot), asdict(receipt) if receipt else None, plan.plan_id)
        fingerprint = sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"),
                                        ensure_ascii=True).encode("ascii")).hexdigest()
        return plan, fingerprint, target, receipt, snapshot.revision

    def _challenge(self, ref, action, stage, plan, fingerprint, target):
        now = self._clock()
        self._pending = {key: value for key, value in self._pending.items() if value.deadline > now}
        if len(self._pending) >= 64:
            raise StorageError("too_many_requests")
        token = secrets.token_urlsafe(32)
        self._pending[token] = _Pending(ref, action, stage, fingerprint, plan, now + self._lifetime)
        return Challenge(token, stage, target.path if target is not None else None, plan, self._lifetime)

    def begin(self, reference_id: str, action: str) -> Challenge:
        with self._lock:
            try:
                with self._registry.transaction() as tx:
                    plan, fingerprint, target, _, _ = self._prepare(tx, reference_id, action)
                    return self._challenge(reference_id, action, "review", plan, fingerprint, target)
            except (OSError, ValueError):
                raise StorageError("verification_failed") from None

    def confirm(self, token: str, confirmed: bool) -> Challenge | None:
        if type(token) is not str:
            raise StorageError("invalid_token")
        with self._lock:
            pending = self._pending.pop(token, None)
            if pending is None:
                raise StorageError("invalid_token")
            if confirmed is not True:
                return None
            if self._clock() >= pending.deadline:
                raise StorageError("expired")
            try:
                with self._registry.transaction() as tx:
                    plan, fingerprint, target, receipt, revision = self._prepare(
                        tx, pending.reference_id, pending.action)
                    if fingerprint != pending.fingerprint or self._clock() >= pending.deadline:
                        raise StorageError("plan_changed")
                    if pending.action == "delete_source" and pending.stage == "review":
                        return self._challenge(pending.reference_id, pending.action, "delete_source",
                                               plan, fingerprint, target)
                    approvals = ((Approval(plan.plan_id, "review", True),
                                  Approval(plan.plan_id, "delete_source", True))
                                 if pending.stage == "delete_source"
                                 else (Approval(plan.plan_id, "confirm", True),))
                    if not confirmations_valid(plan, approvals):
                        raise StorageError("plan_blocked")
                    if target is None:
                        # Unlink and memory-only cache clearing never open a file.
                        tx.commit(revision, pending.reference_id, pending.action)
                    else:
                        self._execute(tx, revision, pending, plan, approvals, target, receipt)
                    return None
            except (OSError, ValueError):
                raise StorageError("verification_failed") from None

    def _execute(self, tx, revision, pending, plan, approvals, target, receipt):
        intent_id = secrets.token_hex(16)
        intent = RemovalIntent(intent_id, revision, pending.reference_id, pending.action,
                               plan.plan_id, approvals, target, receipt, _stage_path(target, intent_id))
        peers = self._delete_references(tx, pending.reference_id) if pending.action == "delete_source" else ()
        # Hold and verify both capabilities before creating a durable intent.
        # The move still occurs only after the intent has been read back.
        with _hold_result(receipt) as recheck_result:
            with _staged_file(intent, self._staging) as staged:
                with tx.hold_target(target, staged.check_current):
                    recheck_result()
                    if pending.action == "delete_source" and self._delete_references(tx, pending.reference_id) != peers:
                        raise StorageError("registry_changed")
                    if receipt is not None and tx.verify_result(intent.reference_id) != receipt:
                        raise StorageError("independent_result_unverified")
                    if self._clock() >= pending.deadline:
                        raise StorageError("expired")
                    try:
                        tx.persist_intent(intent)
                        if _intent_state(tx, intent) != "prepared":
                            raise StorageError("intent_not_durable", intent.staging_path)
                    except StorageError:
                        raise
                    except Exception:
                        raise StorageError("intent_state_unknown", intent.staging_path) from None
                    phase = "stage_move"
                    try:
                        if self._clock() >= pending.deadline:
                            raise StorageError("expired")
                        staged.move()
                        phase = "stage_record"
                        _transition(tx, intent, "prepared", "staged")
                        phase = "reference_check"
                        if pending.action == "delete_source":
                            staged.check_current()
                        if pending.action == "delete_source" and self._delete_references(tx, pending.reference_id) != peers:
                            raise StorageError("registry_changed")
                        phase = "result_check"
                        recheck_result()
                        if receipt is not None and tx.verify_result(intent.reference_id) != receipt:
                            raise StorageError("independent_result_unverified")
                        if self._clock() >= pending.deadline:
                            raise StorageError("expired")
                        phase = "commit"
                        tx.commit(revision, intent.reference_id, intent.action, intent_id=intent.intent_id)
                        if _intent_state(tx, intent) != "committed":
                            raise StorageError("intent_state_unknown", intent.staging_path)
                    except Exception as error:
                        if phase == "stage_move" and staged.moved:
                            phase = "stage_verify"
                        # A commit can raise after becoming durable. Never guess its outcome.
                        try:
                            state = _intent_state(tx, intent)
                        except Exception:
                            raise StorageError("intent_state_unknown", intent.staging_path) from None
                        if state in ("prepared", "staged"):
                            moved = staged.moved
                            if moved:
                                try:
                                    staged.restore()
                                except (OSError, StorageError):
                                    raise StorageError("recovery_required", intent.staging_path,
                                                       phase="restore", cause_phase=phase) from None
                            try:
                                _transition(tx, intent, state, "restored" if moved else "aborted")
                            except Exception:
                                raise StorageError("original_preserved_intent_pending", intent.staging_path) from None
                            if moved:
                                raise StorageError("original_restored", intent.staging_path,
                                                   phase=phase) from None
                            if isinstance(error, StorageError):
                                raise error
                            raise StorageError("operation_aborted") from None
                        raise StorageError("committed_stage_retained", intent.staging_path) from None
                    # After the durable commit, failures retain the staged original.
                    try:
                        # Commit may change the document revision. Recheck the
                        # frozen peer identities without reauthorizing old rows.
                        for file in peers:
                            _verify_reference_metadata(file)
                        recheck_result()
                        staged.finish()
                    except StorageError as error:
                        if error.code == "recovery_uncertain":
                            raise
                        raise StorageError("committed_stage_retained", intent.staging_path,
                                           phase="final_remove") from None
                    except OSError:
                        raise StorageError("committed_stage_retained", intent.staging_path,
                                           phase="final_remove") from None
            try:
                _transition(tx, intent, "committed", "finalized")
            except Exception:
                raise StorageError("removed_intent_pending", intent.staging_path) from None

    def recovery_items(self) -> tuple[tuple[RemovalIntent, str], ...]:
        """Return durable pending records for explicit review. Never retry them."""
        with self._registry.transaction() as tx:
            return tuple(tx.pending_intents())

    def restore_pending(self, intent_id: str, *, confirmed: bool = False) -> None:
        """Explicitly restore an uncommitted staged original without overwriting."""
        if confirmed is not True:
            raise StorageError("confirmation_required")
        with self._lock, self._registry.transaction() as tx:
            record = tx.get_intent(intent_id)
            if record is None:
                raise StorageError("invalid_intent")
            intent, state = record
            if state not in ("prepared", "staged") or intent.intent_id != intent_id:
                raise StorageError("manual_recovery_required", intent.staging_path)
            snapshot = tx.snapshot()
            entries = [item for item in snapshot.entries
                       if item.reference.reference_id == intent.reference_id]
            if snapshot.revision != intent.revision or len(entries) != 1:
                raise StorageError("registry_changed", intent.staging_path)
            entry = entries[0]
            target = (entry.reference.source if intent.action == "delete_source" else
                      entry.reference.cache if intent.action == "clear_cache" and entry.cache_owned else None)
            if (target != intent.target or intent.staging_path != _stage_path(intent.target, intent_id)
                    or intent.action not in ("delete_source", "clear_cache")):
                raise StorageError("invalid_intent")
            plan = plan_removal(tuple(item.reference for item in snapshot.entries),
                                intent.reference_id, intent.action, intent.result)
            if plan.plan_id != intent.plan_id or not confirmations_valid(plan, intent.approvals):
                raise StorageError("invalid_intent")
            staged = replace(intent.target, path=intent.staging_path)
            # A prepared intent may have failed before the move. Only mark it
            # aborted after positively verifying the original and absent stage.
            if state == "prepared" and not os.path.lexists(staged.path):
                with _open_verified(intent.target) as (fd, parent):
                    _check_open_path(fd, parent, intent.target)
                _transition(tx, intent, state, "aborted")
                return
            # No deletion is possible on the recovery path.
            with _open_verified(staged, deleting=True) as (fd, parent):
                holder = _StagedFile(fd, parent, intent, self._staging)
                holder.moved = True
                holder.restore()
            _transition(tx, intent, state, "restored")
