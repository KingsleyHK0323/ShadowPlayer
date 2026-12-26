"""Fail-closed Linux path and private-state helpers. OpenAI-Codex_LinuxData."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import sys
from typing import Mapping


_LOCAL_FILESYSTEMS = frozenset({
    "btrfs", "exfat", "ext2", "ext3", "ext4", "f2fs", "ntfs", "ntfs3",
    "overlay", "ramfs", "rootfs", "tmpfs", "vfat", "xfs",
})
_DEVICE_FILESYSTEMS = frozenset({
    "btrfs", "exfat", "ext2", "ext3", "ext4", "f2fs", "ntfs", "ntfs3",
    "vfat", "xfs",
})
_MEMORY_FILESYSTEM_SOURCES = {
    "overlay": frozenset({"overlay"}),
    "ramfs": frozenset({"ramfs"}),
    "rootfs": frozenset({"rootfs"}),
    "tmpfs": frozenset({"tmpfs"}),
}
_MOUNT_ESCAPE = re.compile(r"\\([0-7]{3})")


@dataclass(frozen=True, slots=True)
class _Mount:
    mount_point: Path
    device: str
    filesystem: str
    source: str


def _require_linux() -> None:
    if not sys.platform.startswith("linux"):
        raise ValueError("Linux local-path verification is unavailable on this platform")


def _normal_absolute_path(path: str | os.PathLike[str]) -> Path:
    try:
        raw = os.fspath(path)
    except (TypeError, ValueError, OSError) as error:
        raise ValueError("An absolute local Linux path is required") from error
    if (type(raw) is not str or not raw or "\x00" in raw or not raw.startswith("/")
            or raw.startswith("//") or any(part == ".." for part in raw.split("/"))):
        raise ValueError("An absolute local Linux path without traversal is required")
    try:
        candidate = Path(os.path.normpath(raw))
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        raise ValueError("The local Linux path is invalid") from error
    if not candidate.is_absolute() or candidate.parts[0] != "/":
        raise ValueError("An absolute local Linux path is required")
    return candidate


def _decode_mount_field(value: str) -> str:
    return _MOUNT_ESCAPE.sub(lambda match: chr(int(match.group(1), 8)), value)


def _parse_mountinfo(lines) -> tuple[_Mount, ...]:
    if type(lines) not in (tuple, list) or not lines:
        raise ValueError("Linux mount information is unavailable")
    mounts = []
    try:
        for line in lines:
            if type(line) is not str:
                raise ValueError
            before, separator, after = line.partition(" - ")
            left = before.split()
            right = after.split()
            if not separator or len(left) < 6 or len(right) < 3:
                raise ValueError
            mount_point = Path(_decode_mount_field(left[4]))
            device = left[2]
            filesystem = right[0].casefold()
            source = _decode_mount_field(right[1])
            if (not mount_point.is_absolute() or ".." in mount_point.parts
                    or not re.fullmatch(r"[0-9]+:[0-9]+", device)
                    or not filesystem or not source):
                raise ValueError
            mounts.append(_Mount(mount_point, device, filesystem, source))
    except (IndexError, TypeError, ValueError) as error:
        raise ValueError("Linux mount information is invalid") from error
    return tuple(mounts)


def _mount_for(path: Path, mounts: tuple[_Mount, ...]) -> _Mount:
    matches = []
    for mount in mounts:
        try:
            common = os.path.commonpath((str(mount.mount_point), str(path)))
        except ValueError:
            continue
        if common == str(mount.mount_point):
            matches.append(mount)
    if not matches:
        raise ValueError("The path is outside the verified Linux mount table")
    return max(matches, key=lambda mount: len(mount.mount_point.parts))


def _require_trusted_mount(mount: _Mount, device_number: int) -> None:
    if mount.filesystem not in _LOCAL_FILESYSTEMS:
        raise ValueError("The path is on an unsupported or non-local filesystem")
    if mount.filesystem in _DEVICE_FILESYSTEMS and not mount.source.startswith("/dev/"):
        raise ValueError("The local block-device mount could not be verified")
    memory_sources = _MEMORY_FILESYSTEM_SOURCES.get(mount.filesystem)
    if memory_sources is not None and mount.source.casefold() not in memory_sources:
        raise ValueError("The local memory-backed mount could not be verified")
    expected_device = f"{os.major(device_number)}:{os.minor(device_number)}"
    if mount.device != expected_device:
        raise ValueError("The path's Linux mount identity changed")


def _read_mountinfo() -> tuple[str, ...]:
    try:
        return tuple(Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines())
    except (OSError, UnicodeError, ValueError) as error:
        raise ValueError("Linux mount information is unavailable") from error


def require_local_path(path: str | os.PathLike[str]) -> None:
    """Reject traversal, symbolic links, special files and untrusted Linux mounts."""
    _require_linux()
    candidate = _normal_absolute_path(path)
    current = Path("/")
    nearest_existing = os.lstat(current)
    parts = candidate.parts[1:]
    for index, part in enumerate(parts):
        current = current / part
        try:
            details = os.lstat(current)
        except FileNotFoundError:
            break
        except (OSError, ValueError) as error:
            raise ValueError("The Linux path could not be verified") from error
        if stat.S_ISLNK(details.st_mode) or getattr(details, "st_file_attributes", 0) & 0x400:
            raise ValueError("Symbolic links and reparse paths are not accepted")
        is_final = index == len(parts) - 1
        if is_final:
            if not (stat.S_ISREG(details.st_mode) or stat.S_ISDIR(details.st_mode)):
                raise ValueError("Only ordinary Linux files and directories are accepted")
            if stat.S_ISREG(details.st_mode) and details.st_nlink != 1:
                raise ValueError("Hard-linked Linux files are not accepted")
        elif not stat.S_ISDIR(details.st_mode):
            raise ValueError("A Linux path component is not a directory")
        nearest_existing = details

    mount = _mount_for(candidate, _parse_mountinfo(_read_mountinfo()))
    _require_trusted_mount(mount, nearest_existing.st_dev)


def linux_config_base(*, environ: Mapping[str, str] | None = None,
                      home: str | os.PathLike[str] | None = None) -> Path:
    """Return the XDG configuration base without creating any directory."""
    _require_linux()
    values = os.environ if environ is None else environ
    if not isinstance(values, Mapping):
        raise ValueError("Linux configuration environment is invalid")
    raw = values.get("XDG_CONFIG_HOME")
    if raw is not None and raw != "":
        if type(raw) is not str:
            raise ValueError("XDG_CONFIG_HOME must be an absolute local path")
        base = _normal_absolute_path(raw)
    else:
        try:
            home_path = Path.home() if home is None else _normal_absolute_path(home)
            if not home_path.is_absolute():
                raise ValueError
            base = home_path / ".config"
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            raise ValueError("A local Linux home directory could not be verified") from error
    require_local_path(base)
    return base


def linux_state_directory(*, environ: Mapping[str, str] | None = None,
                          home: str | os.PathLike[str] | None = None) -> Path:
    """Return the per-user ShadowPlayer state directory without creating it."""
    state = linux_config_base(environ=environ, home=home) / "ShadowPlayer"
    require_local_path(state)
    return state


def ensure_private_directory(path: str | os.PathLike[str]) -> None:
    """Create or make an owned application directory private to this user."""
    _require_linux()
    candidate = _normal_absolute_path(path)
    require_local_path(candidate)
    parts = candidate.parts[1:]
    if not parts:
        raise ValueError("The Linux state directory cannot be the filesystem root")

    flags = (os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0))
    current_fd = None
    try:
        current_fd = os.open("/", flags)
        for index, part in enumerate(parts):
            is_final = index == len(parts) - 1
            created = False
            try:
                child_fd = os.open(part, flags, dir_fd=current_fd)
            except FileNotFoundError:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=current_fd)
                    created = True
                except FileExistsError:
                    pass
                child_fd = os.open(part, flags, dir_fd=current_fd)
            try:
                details = os.fstat(child_fd)
                if not stat.S_ISDIR(details.st_mode):
                    raise ValueError("The Linux state path contains a non-directory")
                if created or is_final:
                    if details.st_uid != os.geteuid():
                        raise ValueError("The Linux state directory is not private to this user")
                    if is_final and stat.S_IMODE(details.st_mode) != 0o700:
                        os.fchmod(child_fd, 0o700)
                        details = os.fstat(child_fd)
                    if stat.S_IMODE(details.st_mode) & 0o077:
                        raise ValueError("The Linux state directory is not private to this user")
            except BaseException:
                os.close(child_fd)
                raise
            os.close(current_fd)
            current_fd = child_fd
    except (OSError, TypeError, ValueError) as error:
        raise ValueError("The Linux state directory could not be safely prepared") from error
    finally:
        if current_fd is not None:
            os.close(current_fd)
    require_local_path(candidate)
# Signature: OpenAI-Codex_LinuxCore
