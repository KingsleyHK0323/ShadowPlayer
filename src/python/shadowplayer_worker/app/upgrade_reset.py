"""Bounded, consented reset of current-account application state. OpenAI-Codex_SourceCode05, OpenAI-Codex_ResetPOSIX, OpenAI-Codex_WinStoreLock."""

from __future__ import annotations

import base64
import ctypes
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid


_RECEIPT = "upgrade-reset-1.1.1.json"
_JOURNAL = "upgrade-reset-1.1.1.pending.json"
_NAMES = ("app-preferences.json", "notice-acceptance.json")
_LABELS = ("App preferences and recent-project references", "Remembered startup notice decision")
_RECEIPT_BYTES = b'{"schema":"shadowplayer-upgrade-reset/1","version":"1.1.1"}'
_LIMIT = 16 * 1024
# OpenAI-Codex_KnownState: allow ten maximally escaped paths, names and timestamps.
_PREFERENCES_LIMIT = 320 * 1024
# POSIX journals retain bounded recovery bytes until the transaction finishes.
_JOURNAL_LIMIT = 512 * 1024
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_NOTICE_VERSIONS = frozenset(("2026-12-13", "2026-12-13-r1", "2026-12-16-r1"))
_LANGUAGES = {"en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN"}


class ResetError(Exception):
    """The reset cannot be completed without risking unrelated data."""


@dataclass(frozen=True)
class _File:
    identity: tuple[int, ...]
    data: bytes

    def item(self, name):
        return _Item(name, self.identity, hashlib.sha256(self.data).hexdigest())


@dataclass(frozen=True)
class _Item:
    name: str
    identity: tuple[int, ...]
    digest: str


@dataclass(frozen=True)
class ResetPlan:
    """Opaque plan; show only categories, never paths or preference values."""

    directory: Path
    directory_identity: tuple[int, ...] | None
    items: tuple[_Item, ...]
    completed: bool
    journal: _Item | None = None
    read_only: bool = False
    journal_isolated: bool = False

    @property
    def categories(self):
        return tuple(_LABELS[_NAMES.index(item.name)] for item in self.items)


def _json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ResetError("Duplicate state fields.")
            result[key] = value
        return result

    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=lambda _: (_ for _ in ()).throw(ResetError("Invalid number.")))
    except (UnicodeError, ValueError, RecursionError) as error:
        raise ResetError("Unrecognized state format.") from error


def _encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _file_limit(name):
    # Staged files and exclusive temporary copies may contain a full preference file.
    if (name == _NAMES[0] or re.fullmatch(r"stage-[0-9a-f]{32}-[01]", name)
            or re.fullmatch(r"reset-[0-9a-f]{32}\.tmp", name)):
        return _PREFERENCES_LIMIT
    return _LIMIT


def _temp_name(name):
    if name not in (*_NAMES, _RECEIPT, _JOURNAL):
        raise ResetError("Invalid temporary state target.")
    return "reset-" + hashlib.sha256(name.encode("ascii")).hexdigest()[:32] + ".tmp"


def _retired(name):
    if (name not in (*_NAMES, _RECEIPT, _JOURNAL)
            and not re.fullmatch(r"stage-[0-9a-f]{32}-[01]|reset-[0-9a-f]{32}\.tmp", name)):
        raise ResetError("Invalid isolated state target.")
    return "retired-" + name


def _valid_state(name, data):
    if len(data) > (_PREFERENCES_LIMIT if name == _NAMES[0] else _LIMIT):
        return False
    value = _json(data)
    if type(value) is not dict:
        return False
    if name == _NAMES[1]:
        # A revoked notice is a valid legacy state, but never an accepted notice.
        if value == {"version": None}:
            return True
        if set(value) != {"version"} or type(value["version"]) is not str:
            return False
        return value["version"] in _NOTICE_VERSIONS
    if name != _NAMES[0] or value.get("schema") != "shadowplayer-app-preferences/1":
        return False
    allowed = {"schema", "storage_consent", "update_check_permission", "sidebar_mode",
               "recent_projects", "display_language"}
    if not set(value) <= allowed or type(value.get("storage_consent")) is not bool:
        return False
    if "update_check_permission" in value and type(value["update_check_permission"]) is not bool:
        return False
    if not value["storage_consent"]:
        return not (set(value) & {"sidebar_mode", "recent_projects", "display_language"})
    if value.get("sidebar_mode") not in ("quick_links", "recent_projects"):
        return False
    if "display_language" in value and (type(value["display_language"]) is not str or value["display_language"] not in _LANGUAGES):
        return False
    rows = value.get("recent_projects")
    if type(rows) is not list or len(rows) > 10:
        return False
    for row in rows:
        if (type(row) is not dict or set(row) != {"path", "name", "sample_count", "updated_at"}
                or type(row["path"]) is not str or not 0 < len(row["path"]) <= 2048
                or row["path"].startswith(("\\", "//")) or not Path(row["path"]).is_absolute()
                or Path(row["path"]).suffix.lower() != ".zip"
                or type(row["name"]) is not str or row["name"] != Path(row["path"]).name[:128]
                or type(row["sample_count"]) is not int or not 0 <= row["sample_count"] <= 2048
                or type(row["updated_at"]) is not str or len(row["updated_at"]) > 64):
            return False
    return True


def _profile_directory():
    if sys.platform == "linux":
        from shadowplayer_worker.privacy.linux_storage import linux_state_directory

        return linux_state_directory()
    if sys.platform == "win32":
        win = _Windows()
        base = win.local_app_data()
        configured = os.environ.get("LOCALAPPDATA")
        if not configured or os.path.normcase(os.path.normpath(configured)) != os.path.normcase(str(base)):
            raise ResetError("The local application data path is inconsistent.")
        return base / "ShadowPlayer"
    raise ResetError("Unsupported desktop platform.")


def _require_standard_user():
    if sys.platform == "win32":
        if _Windows().elevated:
            raise ResetError("Close ShadowPlayer and start it without administrator privileges.")
    elif sys.platform == "linux":
        if (os.getuid() == 0 or os.geteuid() != os.getuid()
                or os.getegid() != os.getgid()):
            raise ResetError("Start ShadowPlayer as your normal desktop user.")
        try:
            with open("/proc/self/status", encoding="ascii") as stream:
                caps = [line.split(":", 1)[1].strip() for line in stream
                        if line.startswith(("CapEff:", "CapPrm:", "CapAmb:"))]
            if len(caps) != 3 or any(int(value, 16) for value in caps):
                raise ResetError("Privileged launches cannot reset application data.")
        except (OSError, ValueError) as error:
            raise ResetError("The current privilege level could not be verified.") from error
    else:
        raise ResetError("Unsupported desktop platform.")

class _RenameInfo(ctypes.Structure):
    # FILE_RENAME_INFO uses native pointer alignment and a UTF-16 filename.
    _fields_ = [("flags", ctypes.c_uint32), ("root", ctypes.c_void_p),
                ("length", ctypes.c_uint32), ("name", ctypes.c_uint16 * 1)]


def _rename_buffer(destination):
    # OpenAI-Codex_KnownState: include a terminating WCHAR outside FileNameLength.
    destination = Path(destination)
    if (not destination.is_absolute() or ".." in destination.parts or "\0" in str(destination)
            or not re.fullmatch(r"[a-z0-9.-]{1,110}", destination.name)
            or destination.name.endswith(".")
            or re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", destination.name)):
        raise ResetError("An absolute state destination is required.")
    raw = str(destination).encode("utf-16-le")
    if len(raw) > 65534:
        raise ResetError("The state destination is too long.")
    size = max(ctypes.sizeof(_RenameInfo), _RenameInfo.name.offset + len(raw) + 2)
    alignment = ctypes.sizeof(ctypes.c_size_t)
    buffer = (ctypes.c_size_t * ((size + alignment - 1) // alignment))()
    info = _RenameInfo.from_buffer(buffer)
    info.flags = 0  # Never replace an existing destination.
    info.root = None
    info.length = len(raw)
    ctypes.memmove(ctypes.addressof(buffer) + _RenameInfo.name.offset, raw, len(raw))
    return buffer, size


class _Windows:
    """Pin directory ancestors and operate on verified Windows file handles."""

    def __init__(self):
        from ctypes import wintypes as w

        self.w = w
        self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.a = ctypes.WinDLL("advapi32", use_last_error=True)
        self.s = ctypes.WinDLL("shell32", use_last_error=True)
        p = ctypes.c_void_p
        d = w.DWORD
        h = w.HANDLE

        def bind(lib, name, args, result):
            function = getattr(lib, name)
            function.argtypes = args
            function.restype = result
            return function

        self.open = bind(self.k, "CreateFileW", [w.LPCWSTR, d, d, p, d, d, h], h)
        self.close = bind(self.k, "CloseHandle", [h], w.BOOL)
        self.create_mutex = bind(self.k, "CreateMutexW", [p, w.BOOL, w.LPCWSTR], h)
        self.info = bind(self.k, "GetFileInformationByHandle", [h, p], w.BOOL)
        self.read_file = bind(self.k, "ReadFile", [h, p, d, p, p], w.BOOL)
        self.set_info = bind(self.k, "SetFileInformationByHandle", [h, ctypes.c_int, p, d], w.BOOL)
        self.drive_type = bind(self.k, "GetDriveTypeW", [w.LPCWSTR], w.UINT)
        self.security = bind(self.a, "GetSecurityInfo", [h, ctypes.c_int, d, p, p, p, p, p], d)
        self.local_free = bind(self.k, "LocalFree", [p], p)
        self.equal_sid = bind(self.a, "EqualSid", [p, p], w.BOOL)
        well_known = bind(self.a, "IsWellKnownSid", [p, ctypes.c_int], w.BOOL)
        self.folder = bind(self.s, "SHGetFolderPathW", [h, ctypes.c_int, h, d, w.LPWSTR], ctypes.c_long)
        current = bind(self.k, "GetCurrentProcess", [], h)()
        token = h()
        open_token = bind(self.a, "OpenProcessToken", [h, d, p], w.BOOL)
        token_info = bind(self.a, "GetTokenInformation", [h, ctypes.c_int, p, d, p], w.BOOL)
        if not open_token(current, 0x0008, ctypes.byref(token)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            elevation = d()
            length = d()
            if not token_info(token, 20, ctypes.byref(elevation), ctypes.sizeof(elevation), ctypes.byref(length)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.elevated = bool(elevation.value)
            token_info(token, 1, None, 0, ctypes.byref(length))
            if not length.value or length.value > 65536:
                raise ResetError("The current account identity could not be verified.")
            self.sid_buffer = ctypes.create_string_buffer(length.value)
            if not token_info(token, 1, self.sid_buffer, length, ctypes.byref(length)):
                raise ctypes.WinError(ctypes.get_last_error())
            self.sid = ctypes.cast(self.sid_buffer, ctypes.POINTER(p))[0]
            self.elevated = self.elevated or any(well_known(self.sid, kind) for kind in (22, 23, 24))
        finally:
            self.close(token)

        class Info(ctypes.Structure):
            _fields_ = [("attributes", d), ("created", w.FILETIME), ("accessed", w.FILETIME),
                        ("written", w.FILETIME), ("volume", d), ("size_high", d),
                        ("size_low", d), ("links", d), ("index_high", d), ("index_low", d)]

        self.Info = Info

    def lock_directory(self, identity):
        # Existence only. Never acquire or release mutex ownership.
        if (type(identity) is not tuple or len(identity) != 3
                or any(type(part) is not int or not 0 <= part <= 0xFFFFFFFF for part in identity)
                or not (identity[1] or identity[2])):
            raise ResetError("A verified directory identity is required.")
        volume, high, low = identity
        name = f"Global\\KingsleyHK0323.ShadowPlayer.NativeStore.v1.{volume:08x}.{high:08x}.{low:08x}"
        ctypes.set_last_error(0)
        handle = self.create_mutex(None, False, name)
        error = ctypes.get_last_error()
        if not handle:
            raise ctypes.WinError(error)
        if error:
            self.close(handle)
            raise ctypes.WinError(32 if error == 183 else error)
        return handle

    def local_app_data(self):
        buffer = ctypes.create_unicode_buffer(32768)
        if self.folder(None, 0x1C, None, 0, buffer) != 0:
            raise ResetError("The local application data folder is unavailable.")
        path = Path(buffer.value)
        if not path.is_absolute() or len(path.anchor) != 3 or self.drive_type(path.anchor) != 3:
            raise ResetError("A fixed local application data folder is required.")
        return path

    def open_handle(self, path, directory, *, write=True):
        # Pin directories against deletion without blocking child renames.
        # OpenAI-Codex_WinStoreLock
        access = (0x80 if directory else 0x80000000 | (0x00010000 if write else 0)) | 0x00020000
        share = 3 if directory else 1
        flags = 0x00200000 | (0x02000000 if directory else 0)
        handle = self.open(str(path), access, share, None, 3, flags, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def details(self, handle, directory, owned, limit=_LIMIT):
        info = self.Info()
        if not self.info(handle, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        if (info.attributes & 0x400 or bool(info.attributes & 0x10) != directory
                or not (info.index_high or info.index_low)
                or (not directory and (info.links != 1 or info.size_high or info.size_low > limit))):
            raise ResetError("A state path is linked, unsupported, or too large.")
        if owned:
            owner, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
            result = self.security(handle, 1, 1, ctypes.byref(owner), None, None, None, ctypes.byref(descriptor))
            if result:
                raise OSError(result, "Cannot verify state ownership.")
            try:
                if not owner.value or not self.equal_sid(owner, self.sid):
                    raise ResetError("State is not owned by the current account.")
            finally:
                self.local_free(descriptor)
        return (int(info.volume), int(info.index_high), int(info.index_low))

    def read_handle(self, handle, limit=_LIMIT):
        identity = self.details(handle, False, True, limit)
        info = self.Info()
        if not self.info(handle, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        remaining = int(info.size_low)
        chunks = []
        while remaining:
            buffer = ctypes.create_string_buffer(min(remaining, 4096))
            count = self.w.DWORD()
            if not self.read_file(handle, buffer, len(buffer), ctypes.byref(count), None) or not count.value:
                raise ResetError("State could not be read completely.")
            chunks.append(buffer.raw[:count.value])
            remaining -= count.value
        if self.details(handle, False, True, limit) != identity:
            raise ResetError("State identity changed.")
        return _File(identity, b"".join(chunks))

    def rename(self, handle, destination):
        destination = Path(destination)
        if (not destination.is_absolute() or len(destination.anchor) != 3
                or self.drive_type(destination.anchor) != 3):
            raise ResetError("A fixed local state destination is required.")
        buffer, size = _rename_buffer(destination)
        if not self.set_info(handle, 3, buffer, size):
            raise ctypes.WinError(ctypes.get_last_error())

    def delete(self, handle):
        flag = ctypes.c_ubyte(1)
        if not self.set_info(handle, 4, ctypes.byref(flag), ctypes.sizeof(flag)):
            raise ctypes.WinError(ctypes.get_last_error())

class _Store:
    """Operate only on direct children of a pinned, current-account directory."""

    def __init__(self, directory, create=False):
        self.directory = Path(directory)
        if not self.directory.is_absolute() or ".." in self.directory.parts:
            raise ResetError("An absolute state directory is required.")
        self.win = _Windows() if os.name == "nt" else None
        self.handles = []
        self.mutex = None
        self.fd = None
        self.identity = None
        self.create = create
        self.created = False

    def __enter__(self):
        try:
            if self.win:
                self._open_windows()
            else:
                self._open_posix()
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        if self.win:
            try:
                for handle in reversed(self.handles):
                    self.win.close(handle)
                self.handles.clear()
            finally:
                if self.mutex is not None:
                    self.win.close(self.mutex)
                    self.mutex = None
        elif self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def _open_windows(self):
        current = Path(self.directory.anchor)
        parts = self.directory.parts[1:]
        for index in range(len(parts) + 1):
            if index:
                current /= parts[index - 1]
            try:
                handle = self.win.open_handle(current, True)
            except FileNotFoundError:
                if index != len(parts):
                    raise
                if not self.create:
                    return
                os.mkdir(current)
                self.created = True
                handle = self.win.open_handle(current, True)
            self.handles.append(handle)
            identity = self.win.details(handle, True, index == len(parts))
        # Only the final, owner-verified identity names the mutex.
        self.mutex = self.win.lock_directory(identity)
        self.identity = identity

    def _open_posix(self):
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        fd = os.open("/", flags)
        try:
            parts = self.directory.parts[1:]
            for index, part in enumerate(parts):
                try:
                    child = os.open(part, flags, dir_fd=fd)
                except FileNotFoundError:
                    final = index == len(parts) - 1
                    if not self.create:
                        return
                    default_config = (part == ".config" and
                                      self.directory.parent == Path.home() / ".config" and
                                      index == len(parts) - 2)
                    configured = os.environ.get("XDG_CONFIG_HOME")
                    xdg_base = Path(configured) if configured else None
                    xdg_target = (xdg_base is not None and xdg_base.is_absolute()
                                  and ".." not in xdg_base.parts
                                  and self.directory == xdg_base / "ShadowPlayer")
                    if not final and not default_config and not xdg_target:
                        raise
                    parent = os.fstat(fd)
                    if parent.st_uid != os.geteuid() or stat.S_IMODE(parent.st_mode) & 0o022:
                        raise ResetError("The new state directory parent is not controlled by this account.")
                    os.mkdir(part, 0o700, dir_fd=fd)
                    if final:
                        self.created = True
                    child = os.open(part, flags, dir_fd=fd)
                    try:
                        from shadowplayer_worker.privacy.linux_storage import require_local_path

                        created_path = Path(*self.directory.parts[:index + 2])
                        require_local_path(created_path)
                        named, opened = os.stat(created_path, follow_symlinks=False), os.fstat(child)
                        if ((named.st_dev, named.st_ino) != (opened.st_dev, opened.st_ino)
                                or opened.st_uid != os.geteuid() or stat.S_IMODE(opened.st_mode) & 0o077):
                            raise ResetError("The new state directory changed or is not private.")
                    except BaseException:
                        os.close(child)
                        raise
                os.close(fd)
                fd = child
            info = os.fstat(fd)
            if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o022:
                raise ResetError("The state directory is not controlled by the current account.")
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.identity = (info.st_dev, info.st_ino)
            self.fd, fd = fd, None
        finally:
            if fd is not None:
                os.close(fd)

    def _check_directory(self):
        if self.win or self.identity is None:
            return
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
        fd = os.open("/", flags)
        try:
            for part in self.directory.parts[1:]:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) != self.identity:
                raise ResetError("The state directory changed after review.")
        finally:
            os.close(fd)

    def _path(self, name):
        if (type(name) is not str or not re.fullmatch(r"[a-z0-9.-]{1,110}", name)
                or name in (".", "..")):
            raise ResetError("Invalid state filename.")
        return self.directory / name

    def _limit(self, name):
        base = name.removeprefix("retired-")
        if not self.win and base in (_JOURNAL, _temp_name(_JOURNAL)):
            return _JOURNAL_LIMIT
        return _file_limit(base)

    def read(self, name):
        path = self._path(name)
        if self.identity is None:
            return None
        self._check_directory()
        if self.win:
            try:
                handle = self.win.open_handle(path, False, write=False)
            except FileNotFoundError:
                return None
            try:
                return self.win.read_handle(handle, _file_limit(name))
            finally:
                self.win.close(handle)
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.fd)
        except FileNotFoundError:
            return None
        try:
            before = os.fstat(fd)
            if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                    or before.st_uid != os.geteuid() or stat.S_IMODE(before.st_mode) & 0o022
                    or not 0 <= before.st_size <= self._limit(name)):
                raise ResetError("A state file is linked, unsupported, or not privately controlled.")
            chunks = []
            remaining = before.st_size
            while remaining:
                chunk = os.read(fd, min(remaining, 4096))
                if not chunk:
                    raise ResetError("State could not be read completely.")
                chunks.append(chunk)
                remaining -= len(chunk)
            after = os.fstat(fd)
            if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                raise ResetError("State changed while it was being read.")
            return _File((before.st_dev, before.st_ino), b"".join(chunks))
        finally:
            os.close(fd)

    def _verify(self, name, item):
        file = self.read(name)
        if file is None or file.item(item.name) != item:
            raise ResetError("A state file changed after review.")
        return file

    def _posix_rename(self, source, destination):
        self._check_directory()
        libc = ctypes.CDLL(None, use_errno=True)
        try:
            rename = libc.renameat2
        except AttributeError as error:
            raise ResetError("Atomic no-replace rename is unavailable.") from error
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        if rename(self.fd, os.fsencode(source), self.fd, os.fsencode(destination), 1):
            number = ctypes.get_errno()
            raise OSError(number, os.strerror(number))
        os.fsync(self.fd)
        self._check_directory()

    def move(self, source, destination, item):
        source_path, destination_path = self._path(source), self._path(destination)
        if self.win:
            handle = self.win.open_handle(source_path, False)
            try:
                if self.win.read_handle(handle, _file_limit(source)).item(item.name) != item:
                    raise ResetError("A state file changed before moving.")
                self.win.rename(handle, destination_path)
            finally:
                self.win.close(handle)
        else:
            self._verify(source, item)
            self._posix_rename(source, destination)
            try:
                self._verify(destination, item)
            except (OSError, ResetError):
                # Never remove an unexpected file; restore its original name without replacement.
                self._posix_rename(destination, source)
                raise

    def remove(self, name, item):
        path = self._path(name)
        if self.win:
            handle = self.win.open_handle(path, False)
            try:
                if self.win.read_handle(handle, _file_limit(name)).item(item.name) != item:
                    raise ResetError("A state file changed before removal.")
                self.win.delete(handle)
            finally:
                self.win.close(handle)
        else:
            # A name can be replaced after verification. Isolate without
            # replacement, verify again, and unlink only the isolated entry.
            isolated = _retired(name)
            self._verify(name, item)
            self._posix_rename(name, isolated)
            try:
                self._unlink_isolated(isolated, item)
            except (OSError, ResetError):
                # Restore without overwriting a replacement. If that cannot
                # be done, leave the isolated entry for journal recovery.
                try:
                    self._posix_rename(isolated, name)
                except (OSError, ResetError):
                    pass
                raise

    def _unlink_isolated(self, name, item):
        self._check_directory()
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.fd)
        try:
            before = os.fstat(fd)
            if ((before.st_dev, before.st_ino) != item.identity or before.st_nlink != 1
                    or not stat.S_ISREG(before.st_mode) or before.st_uid != os.geteuid()
                    or stat.S_IMODE(before.st_mode) & 0o022):
                raise ResetError("The isolated state changed.")
            self._verify(name, item)
            after = os.fstat(fd)
            named = os.stat(name, dir_fd=self.fd, follow_symlinks=False)
            identity = lambda info: (info.st_dev, info.st_ino, info.st_nlink, info.st_size,
                                     info.st_mtime_ns, info.st_ctime_ns)
            if identity(before) != identity(after) or identity(after) != identity(named):
                raise ResetError("The isolated state changed.")
            # POSIX has no unlink-by-fd. A malicious same-account process can
            # still race the final name operation; never claim otherwise.
            os.unlink(name, dir_fd=self.fd)
            os.fsync(self.fd)
            self._check_directory()
        finally:
            os.close(fd)

    def create_file(self, name, data):
        self._check_directory()
        self._path(name)
        if len(data) > self._limit(name):
            raise ResetError("State metadata is too large.")
        temporary = ("reset-" + uuid.uuid4().hex + ".tmp" if self.win else _temp_name(name))
        path = self._path(temporary)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        if self.win:
            fd = os.open(path, flags, 0o600)
        else:
            fd = os.open(temporary, flags | os.O_NOFOLLOW, 0o600, dir_fd=self.fd)
        with os.fdopen(fd, "wb") as stream:
            created = os.fstat(stream.fileno()) if not self.win else None
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        file = self.read(temporary)
        if (file is None or file.data != data or (not self.win
                and file.identity != (created.st_dev, created.st_ino))):
            raise ResetError("New state metadata could not be verified.")
        item = file.item(temporary)
        try:
            self.move(temporary, name, item)
        finally:
            remaining = self.read(temporary)
            if remaining is not None and remaining.item(temporary) == item:
                self.remove(temporary, item)

def _stage(transaction, index):
    return "stage-" + transaction + "-" + str(index)


def _journal_items(data):
    document = _json(data)
    if (type(document) is not dict or set(document) != {"schema", "transaction", "items"}
            or document["schema"] != "shadowplayer-upgrade-reset-journal/1"
            or type(document["transaction"]) is not str
            or not re.fullmatch(r"[0-9a-f]{32}", document["transaction"])
            or type(document["items"]) is not list or not 1 <= len(document["items"]) <= len(_NAMES)):
        raise ResetError("An unrecognized reset journal requires review.")
    items = []
    for row in document["items"]:
        if (type(row) is not dict or set(row) != {"name", "identity", "sha256"}
                or row["name"] not in _NAMES or type(row["identity"]) is not list
                or len(row["identity"]) not in (2, 3)
                or any(type(number) is not int or number < 0 for number in row["identity"])
                or type(row["sha256"]) is not str or not _HEX.fullmatch(row["sha256"])):
            raise ResetError("An unrecognized reset journal requires review.")
        items.append(_Item(row["name"], tuple(row["identity"]), row["sha256"]))
    if tuple(item.name for item in items) != tuple(name for name in _NAMES if any(
            item.name == name for item in items)):
        raise ResetError("The reset journal contains duplicate or unordered entries.")
    return document["transaction"], tuple(items)


def _posix_journal_details(data):
    document = _json(data)
    if type(document) is not dict or document.get("schema") != "shadowplayer-upgrade-reset-journal/2":
        transaction, items = _journal_items(data)
        return transaction, items, None
    if (set(document) != {"schema", "transaction", "items"}
            or type(document["items"]) is not list):
        raise ResetError("An unrecognized reset journal requires review.")
    rows, originals = [], {}
    for row in document["items"]:
        if type(row) is not dict or set(row) != {"name", "identity", "sha256", "data"}:
            raise ResetError("An unrecognized reset journal requires review.")
        rows.append({key: row[key] for key in ("name", "identity", "sha256")})
    legacy = _encode({"schema": "shadowplayer-upgrade-reset-journal/1",
                      "transaction": document["transaction"], "items": rows})
    transaction, items = _journal_items(legacy)
    for row, item in zip(document["items"], items, strict=True):
        try:
            if type(row["data"]) is not str:
                raise ValueError
            data = base64.b64decode(row["data"], validate=True)
        except (ValueError, TypeError) as error:
            raise ResetError("Invalid reset recovery data.") from error
        if (base64.b64encode(data).decode("ascii") != row["data"]
                or hashlib.sha256(data).hexdigest() != item.digest
                or not _valid_state(item.name, data)):
            raise ResetError("Invalid reset recovery data.")
        originals[item.name] = data
    return transaction, items, originals


def _stage_file(store, transaction, index, item, *, restore=False):
    name = _stage(transaction, index)
    staged = store.read(name)
    isolated = None if store.win else store.read(_retired(name))
    if staged is not None and isolated is not None:
        raise ResetError("Conflicting staged state requires review.")
    file = staged if staged is not None else isolated
    if file is not None and (file.item(item.name) != item or not _valid_state(item.name, file.data)):
        raise ResetError("A staged state file changed. Preserve it for review.")
    if isolated is not None and restore:
        store.move(_retired(name), name, item)
    return file


def _posix_aux(store):
    # An interrupted exclusive write has no recorded inode. Do not delete
    # or adopt its temporary file merely because the name looks familiar.
    for name in (*_NAMES, _RECEIPT, _JOURNAL):
        temporary = _temp_name(name)
        if store.read(temporary) is not None or store.read(_retired(temporary)) is not None:
            raise ResetError("Unverified reset temporary state requires review.")


def _posix_receipt_isolated(store):
    file = store.read(_retired(_RECEIPT))
    if file is not None and file.data != _RECEIPT_BYTES:
        raise ResetError("An unrecognized isolated receipt requires review.")
    return file


def _recover_posix(store):
    journal = store.read(_JOURNAL)
    if journal is None:
        return
    transaction, items, originals = _posix_journal_details(journal.data)
    _posix_aux(store)
    receipt = _receipt(store)
    isolated_receipt = _posix_receipt_isolated(store)
    if receipt is not None and isolated_receipt is not None:
        raise ResetError("Conflicting reset receipts require review.")
    for index, item in enumerate(items):
        name = _stage(transaction, index)
        staged = _stage_file(store, transaction, index, item, restore=True)
        if receipt is not None:
            if staged is not None:
                store.remove(name, item)
            continue
        original = store.read(item.name)
        if staged is not None:
            if original is not None:
                raise ResetError("A replacement state file prevents safe restoration.")
            store.move(name, item.name, item)
        elif original is not None:
            if original.item(item.name).digest != item.digest or not _valid_state(item.name, original.data):
                raise ResetError("The original state could not be verified.")
        elif originals is not None:
            store.create_file(item.name, originals[item.name])
        else:
            raise ResetError("The original state could not be restored safely.")
    if isolated_receipt is not None:
        # Keep the receipt isolated until rollback finishes. Restoring its
        # public name would falsely mark an interrupted rollback committed.
        store._unlink_isolated(_retired(_RECEIPT), isolated_receipt.item(_RECEIPT))
    store.remove(_JOURNAL, journal.item(_JOURNAL))


def _receipt(store):
    file = store.read(_RECEIPT)
    if file is not None and file.data != _RECEIPT_BYTES:
        raise ResetError("An unrecognized completion receipt requires review.")
    return file


def _recover(store):
    if not store.win:
        return _recover_posix(store)
    journal = store.read(_JOURNAL)
    if journal is None:
        return
    transaction, items = _journal_items(journal.data)
    committed = _receipt(store) is not None
    for index, item in enumerate(items):
        staged_name = _stage(transaction, index)
        staged = store.read(staged_name)
        if staged is not None and (staged.item(item.name) != item or not _valid_state(item.name, staged.data)):
            raise ResetError("A staged state file changed. Preserve it for review.")
        if committed:
            if staged is not None:
                store.remove(staged_name, item)
        else:
            original = store.read(item.name)
            if staged is None:
                if original is None or original.item(item.name).digest != item.digest:
                    raise ResetError("The original state could not be restored safely.")
            elif original is not None:
                raise ResetError("A replacement state file prevents safe restoration.")
            else:
                store.move(staged_name, item.name, item)
    store.remove(_JOURNAL, journal.item(_JOURNAL))


def _rollback_committed(store, transaction, items, originals, journal_data):
    if not store.win:
        journal = store.read(_JOURNAL)
        isolated = store.read(_retired(_JOURNAL))
        if journal is not None and isolated is not None:
            raise ResetError("Conflicting reset journals require review.")
        if journal is None and isolated is not None:
            if isolated.data != journal_data:
                raise ResetError("The reset journal changed during recovery.")
            store.move(_retired(_JOURNAL), _JOURNAL, isolated.item(_JOURNAL))
            journal = isolated
        if journal is None:
            # The final journal unlink may have succeeded before its sync
            # failed. Recreate it exclusively from the verified transaction.
            store.create_file(_JOURNAL, journal_data)
            journal = store.read(_JOURNAL)
        if journal is None or journal.data != journal_data:
            raise ResetError("The reset journal changed during recovery.")
        receipt = _receipt(store)
        if receipt is not None:
            # This no-replace move is the durable rollback decision.
            store.move(_RECEIPT, _retired(_RECEIPT), receipt.item(_RECEIPT))
        return _recover_posix(store)
    # Keep the journal until every original is back. Never replace a new file.
    journal = store.read(_JOURNAL)
    if journal is None:
        store.create_file(_JOURNAL, journal_data)
    elif journal.data != journal_data:
        raise ResetError("The reset journal changed during recovery.")
    receipt = _receipt(store)
    if receipt is not None:
        store.remove(_RECEIPT, receipt.item(_RECEIPT))
    for index, item in enumerate(items):
        staged_name = _stage(transaction, index)
        staged = store.read(staged_name)
        original = store.read(item.name)
        if staged is not None:
            if staged.item(item.name) != item or original is not None:
                raise ResetError("A changed state file prevents safe restoration.")
            store.move(staged_name, item.name, item)
        elif original is None:
            store.create_file(item.name, originals[index].data)
        elif original.item(item.name).digest != item.digest:
            raise ResetError("A changed state file prevents safe restoration.")
    journal = store.read(_JOURNAL)
    if journal is None or journal.data != journal_data:
        raise ResetError("The reset journal changed during recovery.")
    store.remove(_JOURNAL, journal.item(_JOURNAL))


def _pending_plan(store, journal, *, isolated=False):
    """Inspect an interrupted transaction without changing any file."""
    if store.win:
        transaction, items = _journal_items(journal.data)
        originals = None
    else:
        transaction, items, originals = _posix_journal_details(journal.data)
        _posix_aux(store)
        if _posix_receipt_isolated(store) is not None and _receipt(store) is not None:
            raise ResetError("Conflicting reset receipts require review.")
    committed = _receipt(store) is not None
    for index, item in enumerate(items):
        staged = _stage_file(store, transaction, index, item)
        if not committed:
            original = store.read(item.name)
            if staged is not None and original is not None:
                raise ResetError("A replacement state file prevents safe recovery.")
            if staged is None and original is None and originals is not None:
                continue
            if staged is None and (
                original is None or original.item(item.name).digest != item.digest
                or not _valid_state(item.name, original.data)
            ):
                raise ResetError("The original state could not be verified.")
    for name in _NAMES:
        if all(item.name != name for item in items) and store.read(name) is not None:
            raise ResetError("Additional state prevents safe recovery.")
    return ResetPlan(store.directory, store.identity, items, False, journal.item(_JOURNAL),
                     journal_isolated=isolated)


def _inspect(store):
    if store.identity is None:
        return ResetPlan(store.directory, None, (), False)
    journal = store.read(_JOURNAL)
    isolated = None if store.win else store.read(_retired(_JOURNAL))
    if journal is not None and isolated is not None:
        raise ResetError("Conflicting reset journals require review.")
    if journal is not None or isolated is not None:
        return _pending_plan(store, journal if journal is not None else isolated,
                             isolated=isolated is not None)
    if not store.win:
        _posix_aux(store)
        if _posix_receipt_isolated(store) is not None:
            raise ResetError("An isolated receipt requires its reset journal.")
    if _receipt(store) is not None:
        return ResetPlan(store.directory, store.identity, (), True)
    items = []
    for name in _NAMES:
        file = store.read(name)
        if file is not None:
            try:
                valid = _valid_state(name, file.data)
            except (TypeError, ValueError, OverflowError) as error:
                raise ResetError("An unrecognized state file requires review.") from error
            if not valid:
                raise ResetError("An unrecognized state file requires review.")
            items.append(file.item(name))
    return ResetPlan(store.directory, store.identity, tuple(items), False)


def _prepare_directory(directory):
    with _Store(directory) as store:
        return _inspect(store)


def _complete_directory(plan, confirmed):
    if not isinstance(plan, ResetPlan) or type(confirmed) is not bool or plan.read_only:
        raise ResetError("An explicit writable reset decision is required.")
    if plan.items and not confirmed:
        return False
    with _Store(plan.directory, create=True) as store:
        actual = _inspect(store)
        # An absent directory may have been created by this operation only.
        if plan.directory_identity is None:
            if not store.created or actual.items or actual.completed:
                raise ResetError("The state directory changed after review.")
        elif actual != plan:
            raise ResetError("The state changed after review.")
        if plan.journal is not None:
            if not confirmed:
                return False
            if plan.journal_isolated:
                store._verify(_retired(_JOURNAL), plan.journal)
                store.move(_retired(_JOURNAL), _JOURNAL, plan.journal)
            store._verify(_JOURNAL, plan.journal)
            _recover(store)
            actual = _inspect(store)
            if actual.completed:
                return True
            if tuple((item.name, item.digest) for item in actual.items) != tuple(
                (item.name, item.digest) for item in plan.items
            ):
                raise ResetError("The recovered state changed after review.")
        if actual.completed:
            return True
        if not actual.items:
            store.create_file(_RECEIPT, _RECEIPT_BYTES)
            if _receipt(store) is None:
                raise ResetError("The completion receipt could not be verified.")
            return True
        if not confirmed:
            return False

        transaction = uuid.uuid4().hex
        originals = tuple(store._verify(item.name, item) for item in actual.items)
        journal = {
            "schema": "shadowplayer-upgrade-reset-journal/1", "transaction": transaction,
            "items": [{"name": item.name, "identity": list(item.identity), "sha256": item.digest}
                      for item in actual.items],
        }
        if not store.win:
            # The journal is private and bounded. Keep recovery bytes until
            # cleanup succeeds, including across a crash during rollback.
            journal["schema"] = "shadowplayer-upgrade-reset-journal/2"
            for row, original in zip(journal["items"], originals, strict=True):
                row["data"] = base64.b64encode(original.data).decode("ascii")
        journal_data = _encode(journal)
        store.create_file(_JOURNAL, journal_data)
        try:
            for index, item in enumerate(actual.items):
                store.move(item.name, _stage(transaction, index), item)
            for index, item in enumerate(actual.items):
                store._verify(_stage(transaction, index), item)
                if store.read(item.name) is not None:
                    raise ResetError("A state file was recreated during reset.")
            store.create_file(_RECEIPT, _RECEIPT_BYTES)
            if _receipt(store) is None:
                raise ResetError("The completion receipt could not be verified.")
        except BaseException:
            # Receipt publication may have succeeded before its final sync failed.
            # Roll back rather than treating that failure as a completed reset.
            if not store.win and _receipt(store) is not None:
                _rollback_committed(store, transaction, actual.items, originals, journal_data)
            else:
                # The journal remains if recovery cannot prove every identity.
                _recover(store)
            raise
        try:
            _recover(store)
        except BaseException:
            _rollback_committed(store, transaction, actual.items, originals, journal_data)
            raise
        return True


def _startup_profile_directory():
    """Resolve a normal write target or a separately restricted Windows read target."""
    if sys.platform != "win32":
        _require_standard_user()
        return _profile_directory(), False
    win = _Windows()
    known = win.local_app_data()
    configured = os.environ.get("LOCALAPPDATA")
    if not configured or configured.startswith(("\\", "//")):
        raise ResetError("The local application data path is unavailable.")
    base = Path(configured)
    if (not base.is_absolute() or ".." in base.parts or len(base.anchor) != 3
            or win.drive_type(base.anchor) != 3):
        raise ResetError("A fixed local application data path is required.")
    same = os.path.normcase(os.path.normpath(configured)) == os.path.normcase(str(known))
    return base / "ShadowPlayer", win.elevated or not same


def _read_only_state(directory):
    # The environment base must itself be owned by the current account.
    with _Store(directory.parent) as base:
        if base.identity is None:
            raise ResetError("The local application data folder could not be verified.")
    with _Store(directory) as store:
        plan = _inspect(store)
        if plan.items or plan.journal is not None:
            raise ResetError("Existing state requires a normal, verified reset.")
        preferences = {"storage_consent": False, "sidebar_mode": "quick_links",
                       "recent_projects": [], "display_language": None, "notice_current": False}
        if plan.completed:
            for name in _NAMES:
                file = store.read(name)
                if file is None:
                    continue
                if not _valid_state(name, file.data):
                    raise ResetError("Unrecognized read-only state.")
                value = _json(file.data)
                if name == _NAMES[0]:
                    if value.get("update_check_permission") is True:
                        raise ResetError("Network-enabled state cannot be used in read-only mode.")
                    preferences = {
                        "storage_consent": False,
                        "sidebar_mode": value.get("sidebar_mode", "quick_links"),
                        "recent_projects": [],
                        "display_language": value.get("display_language"),
                        "notice_current": False,
                    }
                else:
                    from shadowplayer_worker.privacy.privacy_notice import NOTICE_VERSION

                    if value["version"] != NOTICE_VERSION:
                        raise ResetError("An unrecognized notice requires a normal account.")
                    preferences["notice_current"] = True
        else:
            # A receipt is required before any existing state can be used here.
            if any(store.read(name) is not None for name in _NAMES):
                raise ResetError("Unreceipted state requires a normal account.")
        return ResetPlan(directory, store.identity, (), plan.completed, read_only=True), preferences


def read_only_preferences(plan):
    """Return only non-network display choices, never project paths or consent."""
    directory, restricted = _startup_profile_directory()
    if not restricted or not isinstance(plan, ResetPlan) or not plan.read_only or plan.directory != directory:
        raise ResetError("The read-only profile does not match this account.")
    actual, preferences = _read_only_state(directory)
    if actual != plan:
        raise ResetError("The read-only profile changed.")
    return preferences


def prepare_upgrade_reset():
    """Inspect without creating a receipt or recovering a journal."""
    directory, restricted = _startup_profile_directory()
    if restricted:
        return _read_only_state(directory)[0]
    _require_standard_user()
    return _prepare_directory(directory)


def ensure_upgrade_receipt():
    """Create the receipt only immediately before an explicitly requested write."""
    _require_standard_user()
    plan = prepare_upgrade_reset()
    if plan.read_only or plan.items:
        raise ResetError("A normal, completed reset is required before writing.")
    return complete_upgrade_reset(plan, confirmed=False)


def complete_upgrade_reset(plan, *, confirmed=False):
    """Apply only a still-current plan; cancellation never removes state."""
    _require_standard_user()
    if not isinstance(plan, ResetPlan) or plan.read_only or plan.directory != _profile_directory():
        raise ResetError("The reset plan does not match the current account.")
    return _complete_directory(plan, confirmed)


def _prompt_reset(plan):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.withdraw()
    accepted = False
    try:
        dialog = tk.Toplevel(root)
        dialog.title("ShadowPlayer 1.1.1 - Clear local settings")
        body = ttk.Frame(dialog, padding=16)
        body.pack(fill="both", expand=True)
        items = "\n".join("- " + label for label in plan.categories)
        message = (
            "ShadowPlayer 1.1.1 cannot determine the version that wrote these files.\n"
            "The following current-account data will be cleared:\n\n" + items +
            "\n\nBack up any data you need before continuing. Workspace files, exports, "
            "installer caches and other accounts are kept."
        )
        ttk.Label(body, text=message, justify="left", wraplength=460).pack(fill="x")
        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(16, 0))

        def cancel(_event=None):
            dialog.destroy()

        def clear():
            nonlocal accepted
            accepted = True
            dialog.destroy()

        cancel_button = ttk.Button(buttons, text="Cancel", command=cancel, default="active")
        cancel_button.pack(side="right")
        ttk.Button(buttons, text="Clear and continue", command=clear).pack(side="right", padx=(0, 8))
        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.bind("<Escape>", cancel)
        dialog.bind("<Return>", cancel)
        dialog.wait_visibility()
        dialog.grab_set()
        cancel_button.focus_set()
        root.wait_window(dialog)
        return accepted is True
    finally:
        root.destroy()


def _show_reset_error():
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    try:
        messagebox.showerror(
            "ShadowPlayer 1.1.1 - Local settings",
            "Local settings could not be safely verified or reset. No further startup "
            "steps will run. Keep your files and review the ShadowPlayer settings "
            "directory before trying again.", parent=root,
        )
    finally:
        root.destroy()


def run_upgrade_reset():
    """Frozen desktop adapter. Source, practice and self-check entry points do not call it."""
    if (getattr(sys, "frozen", False) is not True
            or Path(sys.executable).name.casefold() not in ("shadowplayer.exe", "shadowplayer")):
        return True
    try:
        plan = prepare_upgrade_reset()
        if plan.items and not _prompt_reset(plan):
            return False
        if plan.read_only or not plan.items:
            return True
        return complete_upgrade_reset(plan, confirmed=True)
    except Exception:
        try:
            _show_reset_error()
        except Exception:
            pass  # A missing desktop must not admit startup.
        return False
