"""Atomically rename local learning data without replacing a destination.

OpenAI-Codex_SourceCode04
"""

import errno
import os
from pathlib import Path
import sys


_AT_FDCWD = -100
_RENAME_NOREPLACE = 1


def rename_no_replace(source: Path, destination: Path) -> None:
    """Rename atomically only when the destination is absent."""
    source_name = os.fspath(source)
    destination_name = os.fspath(destination)
    if "\x00" in source_name or "\x00" in destination_name:
        raise OSError(errno.EINVAL, "Rename paths cannot contain NUL", source_name, None, destination_name)

    if sys.platform == "win32":
        os.rename(source, destination)
        return
    if sys.platform != "linux":
        raise OSError(errno.ENOSYS, "Exclusive rename is unavailable", source_name, None, destination_name)

    source_bytes = os.fsencode(source_name)
    destination_bytes = os.fsencode(destination_name)

    import ctypes

    libc = ctypes.CDLL(None, use_errno=True)
    try:
        renameat2 = libc.renameat2
    except AttributeError:
        raise OSError(errno.ENOSYS, "renameat2 is unavailable", source_name, None, destination_name) from None
    renameat2.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    renameat2.restype = ctypes.c_int

    ctypes.set_errno(0)
    if renameat2(_AT_FDCWD, source_bytes, _AT_FDCWD, destination_bytes, _RENAME_NOREPLACE) != 0:
        error = ctypes.get_errno() or errno.EIO
        raise OSError(error, os.strerror(error), source_name, None, destination_name)
