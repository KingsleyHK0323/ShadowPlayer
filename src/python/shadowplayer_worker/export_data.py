"""Local backup and archive checks. OpenAI-Codex.

General backups include ordinary files in the selected folder. They are not
encrypted or checked for secrets. Learning ZIPs have a separate validator.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import zipfile
import zlib

if __package__:
    from .verified_storage import write_verified_stream_exclusive
else:
    from verified_storage import write_verified_stream_exclusive


_CHUNK = 1024 * 1024
_REPARSE = 0x400
_REDACTED = "[redacted]"


def _ordinary(details, *, directory=False):
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    return (kind(details.st_mode) and bool(details.st_ino)
            and (directory or details.st_nlink == 1)
            and not getattr(details, "st_file_attributes", 0) & _REPARSE)


def _identity(details):
    # Windows may report different creation-time precision for path and handle
    # queries. Its file ID, type, length and modification time remain comparable.
    return (details.st_dev, details.st_ino, stat.S_IFMT(details.st_mode),
            details.st_size, details.st_mtime_ns,
            None if os.name == "nt" else details.st_ctime_ns)


def _local_path(value):
    raw = os.fspath(value)
    if os.name == "nt" and raw.replace("/", "\\").startswith("\\\\"):
        raise OSError("A local path is required")
    path = Path(os.path.abspath(raw))
    if os.name == "nt":
        import ctypes

        # Reject network, unavailable and non-local drives before accessing files.
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3, 6):
            raise OSError("A local drive is required")
    return path


def _check_ancestors(path):
    for part in reversed(path.parents):
        try:
            details = os.lstat(part)
        except FileNotFoundError:
            continue
        if not _ordinary(details, directory=True):
            raise OSError("A directory is not an ordinary directory")


def _require_new(path):
    try:
        os.lstat(path)
    except FileNotFoundError:
        return
    raise FileExistsError("The destination already exists")


def _scan_source(root):
    """Scan explicitly so directory errors and links cannot be silently skipped."""
    found = {}
    pending = [(root, "")]
    while pending:
        directory, relative = pending.pop()
        before = os.lstat(directory)
        if not _ordinary(before, directory=True):
            raise OSError("The source is not an ordinary directory")
        found[relative] = (True, _identity(before))
        with os.scandir(directory) as entries:
            children = sorted(entries, key=lambda entry: entry.name)
        for entry in children:
            if entry.name in (".", "..") or "\\" in entry.name:
                raise OSError("An unsupported source name was found")
            name = relative + "/" + entry.name if relative else entry.name
            # DirEntry.stat may return cached zero identity fields on Windows.
            details = os.lstat(entry.path)
            if _ordinary(details, directory=True):
                pending.append((Path(entry.path), name))
            elif _ordinary(details):
                found[name] = (False, _identity(details))
            else:
                raise OSError("The source contains a link or unsupported file")
        if _identity(os.lstat(directory)) != _identity(before):
            raise OSError("The source directory changed")
    return found


def _open_checked(path, expected):
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        details = os.fstat(fd)
        if not _ordinary(details) or _identity(details) != expected:
            raise OSError("The source file changed")
        stream = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    return stream


def export_data(output_zip: Path, source_dir: Path) -> dict:
    """Create a new, verified general backup. No file contents are filtered."""
    source = _local_path(source_dir)
    target = _local_path(output_zip)
    _check_ancestors(source)
    _check_ancestors(target)
    if not _ordinary(os.lstat(source), directory=True):
        raise OSError("The source is not an ordinary directory")
    _require_new(target)
    real_source = Path(os.path.realpath(source))
    real_target = Path(os.path.realpath(target))
    if real_target == real_source or real_source in real_target.parents:
        raise OSError("The destination must be outside the source")
    snapshot = _scan_source(source)
    # Validate the source before creating any destination directories.
    target.parent.mkdir(parents=True, exist_ok=True)
    _check_ancestors(target)
    _require_new(target)
    members = {}
    total_files = 0
    total_bytes = 0

    def write_stage(stream):
        nonlocal total_files, total_bytes
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, (is_dir, identity) in sorted(snapshot.items()):
                if not name:
                    continue
                if is_dir:
                    archive.writestr(name + "/", b"")
                    members[name + "/"] = (0, hashlib.sha256(b"").digest())
                    continue
                path = source.joinpath(*name.split("/"))
                digest = hashlib.sha256()
                length = 0
                with _open_checked(path, identity) as incoming:
                    with archive.open(name, "w", force_zip64=True) as outgoing:
                        while chunk := incoming.read(_CHUNK):
                            if outgoing.write(chunk) != len(chunk):
                                raise OSError("The archive write was incomplete")
                            digest.update(chunk)
                            length += len(chunk)
                    if _identity(os.fstat(incoming.fileno())) != identity:
                        raise OSError("The source file changed")
                if _identity(os.lstat(path)) != identity or length != identity[3]:
                    raise OSError("The source file changed")
                members[name] = (length, digest.digest())
                total_files += 1
                total_bytes += length

    def verify_stage(stage):
        with zipfile.ZipFile(stage, "r") as archive:
            entries = archive.infolist()
            if len(entries) != len(members) or {e.filename for e in entries} != set(members):
                return False
            for entry in entries:
                length, expected_hash = members[entry.filename]
                if entry.file_size != length:
                    return False
                digest = hashlib.sha256()
                count = 0
                with archive.open(entry) as stream:
                    while chunk := stream.read(_CHUNK):
                        digest.update(chunk)
                        count += len(chunk)
                if count != length or digest.digest() != expected_hash:
                    return False
        _check_ancestors(source)
        _check_ancestors(target)
        return _scan_source(source) == snapshot

    write_verified_stream_exclusive(target, write_stage, verify_stage)
    return {"exported_to": _REDACTED, "source_directory": _REDACTED,
            "total_files": total_files, "total_bytes": total_bytes, "verified": True}


def verify_archive(zip_path: Path) -> bool:
    """Check ordinary ZIP member readability and CRC without extracting it."""
    try:
        path = _local_path(zip_path)
        _check_ancestors(path)
        before = os.lstat(path)
        if not _ordinary(before):
            return False
        identity = _identity(before)
        with _open_checked(path, identity) as stream:
            with zipfile.ZipFile(stream, "r") as archive:
                valid = archive.testzip() is None
            if _identity(os.fstat(stream.fileno())) != identity:
                return False
        return valid and _identity(os.lstat(path)) == identity
    except (OSError, ValueError, RuntimeError, EOFError, NotImplementedError,
            zipfile.BadZipFile, zlib.error):
        return False


def verify_learning_zip(path, expected_sha256=None):
    """Validate one bounded local snapshot using the official learning loader."""
    if __package__:
        from .learning_package import LEARNING_BUNDLE_LIMIT, load_learning_project_bytes
    else:
        from learning_package import LEARNING_BUNDLE_LIMIT, load_learning_project_bytes

    if expected_sha256 is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
        raise ValueError("A complete SHA-256 is required")
    path = _local_path(path)
    _check_ancestors(path)
    before = os.lstat(path)
    if not _ordinary(before):
        raise OSError("An ordinary local file is required")
    identity = _identity(before)
    with _open_checked(path, identity) as stream:
        data = stream.read(LEARNING_BUNDLE_LIMIT + 1)
        if _identity(os.fstat(stream.fileno())) != identity:
            raise OSError("The learning archive changed")
    if (_identity(os.lstat(path)) != identity or len(data) != before.st_size
            or len(data) > LEARNING_BUNDLE_LIMIT):
        raise OSError("The learning archive changed or exceeds the size limit")
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256.lower():
        raise ValueError("The learning archive hash does not match")
    project = load_learning_project_bytes(data)
    # The loader has validated this same snapshot. Read only its bounded manifest.
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        with archive.open("manifest.json") as manifest:
            metadata = json.loads(manifest.read(LEARNING_BUNDLE_LIMIT + 1))
    groups = getattr(project, "visual_projects", ())
    if not groups:
        examples = getattr(project, "visual_examples", ())
        groups = (examples,) if examples else ()
    temporal = (getattr(project, "temporal_model", None) is not None
                or getattr(project, "temporal_policy", None) is not None)
    return {"valid": True, "version": metadata["version"],
            "demonstration_count": project.sample_count,
            "example_count": sum(len(group) for group in groups),
            "visual_dataset_count": len(groups), "temporal": temporal,
            "size_bytes": len(data), "sha256": digest}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError("Invalid command usage")


def main(argv=None):
    parser = _Parser(prog="export_data.py", allow_abbrev=False,
                     description="Create a local backup or verify an archive.")
    parser.add_argument("--export", action="store_true", help="Create a new general backup.")
    parser.add_argument("--verify", action="store_true", help="Check ordinary ZIP member CRCs.")
    parser.add_argument("--verify-learning-zip", action="store_true", help="Validate a learning ZIP.")
    parser.add_argument("--sha256", help="Expected full learning ZIP SHA-256.")
    parser.add_argument("paths", nargs="*")
    try:
        args = parser.parse_args(argv)
        if (sum((args.export, args.verify, args.verify_learning_zip)) != 1
                or args.sha256 is not None and not args.verify_learning_zip
                or len(args.paths) != (2 if args.export else 1)
                or args.sha256 is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", args.sha256)):
            raise ValueError("Invalid command usage")
    except ValueError:
        parser.print_usage(sys.stderr)
        return 2

    try:
        if args.export:
            result = export_data(Path(args.paths[0]), Path(args.paths[1]))
        elif args.verify:
            result = {"archive": _REDACTED, "valid": verify_archive(Path(args.paths[0]))}
        else:
            result = verify_learning_zip(Path(args.paths[0]), args.sha256)
    except (Exception, KeyboardInterrupt):
        if args.verify_learning_zip:
            print('{"valid":false}', file=sys.stdout)
        else:
            print('{"error":"The operation could not be completed safely."}', file=sys.stderr)
        return 1
    print(json.dumps(result, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())


# Signature: OpenAI-Codex
