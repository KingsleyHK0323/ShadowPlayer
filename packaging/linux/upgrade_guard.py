"""Validate a pinned ShadowPlayer installation before an explicit Linux upgrade."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import tarfile

VERSION = "1.1.1"
PREVIOUS = "1.1.0"
PINS = {
    "deb": ("ShadowPlayer_1.1.0_amd64.deb", 36046960,
            "1becf4544aba940db3121bd5b06af3cb2db58a14a868d13f4d12795ceb215faf"),
    "tar": ("ShadowPlayer_1.1.0_linux-x86_64.tar.gz", 49760598,
            "a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f"),
}
DEB_ROOT = "opt/shadowplayer"
DEB_EXTRA = frozenset(("usr/bin/shadowplayer", "usr/share/applications/shadowplayer.desktop",
                       "usr/share/doc/shadowplayer/copyright"))
MAX_BYTES = 2 * 1024 ** 3
MAX_ENTRIES = 100000


class UpgradeError(ValueError):
    """A fixed, non-sensitive upgrade refusal."""


def require(condition, code):
    if not condition:
        raise UpgradeError(code)


def real_path(path):
    path = Path(path)
    require(path.is_absolute() and ".." not in path.parts, "unsafe_path")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        require(not stat.S_ISLNK(current.lstat().st_mode), "linked_path")
    return path


def digest(stream, limit):
    result = hashlib.sha256()
    size = 0
    while chunk := stream.read(1024 * 1024):
        size += len(chunk)
        require(size <= limit, "size_limit")
        result.update(chunk)
    return size, result.hexdigest()


def pinned_file(path, kind):
    path = real_path(path)
    name, size, expected = PINS[kind]
    info = path.lstat()
    require(path.name == name and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_size == size, "previous_identity")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino) == (info.st_dev, info.st_ino), "file_changed")
        require(digest(stream, size) == (size, expected), "previous_identity")
        final = os.fstat(stream.fileno())
        require((final.st_size, final.st_mtime_ns) == (size, info.st_mtime_ns), "file_changed")
    return path


def archive_manifest(archive, kind):
    root = DEB_ROOT if kind == "deb" else "ShadowPlayer"
    ancestors = {"."}
    for name in (root, *DEB_EXTRA) if kind == "deb" else (root,):
        parts = name.split("/")
        ancestors.update("/".join(parts[:i]) for i in range(1, len(parts)))
    entries, seen, total = {}, set(), 0
    for member in archive:
        name = member.name.removeprefix("./").rstrip("/") or "."
        require(name not in seen and len(seen) < MAX_ENTRIES * 2, "archive_duplicate")
        seen.add(name)
        if name == "." and member.isdir():
            continue
        require(not name.startswith("/") and "\\" not in name
                and all(part not in ("", ".", "..") for part in name.split("/"))
                and all(ord(c) >= 32 and ord(c) != 127 for c in name), "archive_path")
        inside = name == root or name.startswith(root + "/")
        if member.isdir():
            require(inside or name in ancestors, "archive_path")
            if inside:
                entries[name] = ("dir", member.mode & 0o777)
            continue
        require(inside or (kind == "deb" and name in DEB_EXTRA), "archive_path")
        require(len(entries) < MAX_ENTRIES, "entry_limit")
        if member.issym():
            target = member.linkname
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
            require((kind == "deb" and name == "usr/bin/shadowplayer"
                     and target == "/opt/shadowplayer/ShadowPlayer")
                    or (inside and target and not target.startswith("/") and "\\" not in target
                        and resolved.startswith(root + "/")), "archive_link")
            entries[name] = ("link", target)
        else:
            require(member.isfile() and 0 <= member.size <= MAX_BYTES, "archive_type")
            total += member.size
            require(total <= MAX_BYTES, "size_limit")
            stream = archive.extractfile(member)
            require(stream is not None, "archive_file")
            with stream:
                size, sha = digest(stream, member.size)
            require(size == member.size, "archive_size")
            entries[name] = ("file", member.mode & 0o777, size, sha)
    require(entries.get(root, (None,))[0] == "dir"
            and entries.get(root + "/ShadowPlayer", (None,))[0] == "file"
            and entries.get(root + "/ShadowPlayerPractice", (None,))[0] == "file",
            "archive_required")
    if kind == "deb":
        require(DEB_EXTRA <= entries.keys(), "archive_required")
    for name in entries:
        parent = posixpath.dirname(name)
        while parent and parent != ".":
            if parent in entries:
                require(entries[parent][0] == "dir", "archive_parent")
            parent = posixpath.dirname(parent)
    return entries


def subtree(entries, root):
    return {("" if name == root else name[len(root) + 1:]): entry
            for name, entry in entries.items() if name == root or name.startswith(root + "/")}


def check_entry(path, expected, owner):
    info = path.lstat()
    require(info.st_uid == owner, "entry_owner")
    kind = expected[0]
    if kind == "dir":
        require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == expected[1],
                "entry_directory")
    elif kind == "link":
        require(stat.S_ISLNK(info.st_mode) and os.readlink(path) == expected[1], "entry_link")
    else:
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and stat.S_IMODE(info.st_mode) == expected[1] and info.st_size == expected[2],
                "entry_file")
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            require((opened.st_dev, opened.st_ino) == (info.st_dev, info.st_ino), "entry_changed")
            require(digest(stream, expected[2]) == (expected[2], expected[3]), "entry_hash")
            final = os.fstat(stream.fileno())
            require((final.st_size, final.st_mtime_ns) == (info.st_size, info.st_mtime_ns),
                    "entry_changed")


def verify_tree(root, expected, owner):
    real_path(root)
    require("" in expected, "tree_root")
    seen = set()

    def visit(path, relative):
        require(relative in expected and relative not in seen, "tree_extra")
        seen.add(relative)
        check_entry(path, expected[relative], owner)
        if expected[relative][0] == "dir":
            with os.scandir(path) as children:
                for child in children:
                    visit(Path(child.path), relative + "/" + child.name if relative else child.name)

    visit(root, "")
    require(seen == expected.keys(), "tree_missing")


def read_deb_manifest(path):
    import subprocess

    process = subprocess.Popen(
        ["/usr/bin/dpkg-deb", "--fsys-tarfile", str(path)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    try:
        with process.stdout as stream:
            with tarfile.open(fileobj=stream, mode="r|") as archive:
                entries = archive_manifest(archive, "deb")
            require(len(stream.read(1024 * 1024 + 1)) <= 1024 * 1024, "deb_read")
        require(process.wait(timeout=30) == 0, "deb_read")
        return entries
    except BaseException:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=30)
        raise


def verify_deb(entries):
    verify_tree(Path("/") / DEB_ROOT, subtree(entries, DEB_ROOT), 0)
    for name in DEB_EXTRA:
        path = Path("/") / name
        real_path(path.parent)
        check_entry(path, entries[name], 0)


def confirm_upgrade():
    warning = ("ShadowPlayer 1.1.1 will replace the verified installation. "
               "Back up your learning data first. Continue? [yes/NO] ")
    # Hosted acceptance explicitly supplies a decision for this invocation only.
    if (os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("GITHUB_REPOSITORY") == "KingsleyHK0323/ShadowPlayer"
            and os.environ.get("SHADOWPLAYER_UPGRADE_CONSENT") in ("yes", "no")):
        import sys
        print(warning, file=sys.stderr)
        return os.environ["SHADOWPLAYER_UPGRADE_CONSENT"] == "yes"
    try:
        with open("/dev/tty", "w", encoding="utf-8") as output:
            output.write(warning)
            output.flush()
        with open("/dev/tty", "r", encoding="utf-8") as terminal:
            return terminal.readline(16).strip() == "yes"
    except OSError:
        return False


def deb_preinst(arguments, entries):
    import subprocess

    require(os.geteuid() == 0 and arguments, "package_context")
    action = arguments[0]
    if action == "install":
        require(len(arguments) == 1, "package_version")
        require(not any(os.path.lexists(Path("/") / name) for name in (DEB_ROOT, *DEB_EXTRA)),
                "existing_installation")
        return
    require(action == "upgrade" and len(arguments) in (2, 3) and arguments[1] == PREVIOUS
            and (len(arguments) == 2 or arguments[2] == VERSION), "package_version")
    result = subprocess.run(
        ["/usr/bin/dpkg-query", "-W", "-f=${Version}\n${Status}", "shadowplayer"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=10, check=False,
    )
    # OpenAI-Codex_DebPreinstAW: dpkg marks the old package half-installed before preinst.
    in_progress = (
        len(arguments) == 3 and arguments[1:] == [PREVIOUS, VERSION]
        and os.environ.get("DPKG_MAINTSCRIPT_PACKAGE") == "shadowplayer"
        and os.environ.get("DPKG_MAINTSCRIPT_ARCH") == "amd64"
        and os.environ.get("DPKG_MAINTSCRIPT_NAME") == "preinst"
        and result.stdout == b"1.1.0\ninstall reinstreq half-installed"
    )
    require(result.returncode == 0 and (in_progress or result.stdout in (
        b"1.1.0\ninstall ok installed", b"1.1.0\ninstall ok half-configured",
    )), "package_identity")
    verify_deb(entries)
    require(confirm_upgrade(), "cancelled")
    verify_deb(entries)


# OpenAI-Codex_LinuxTreeGuard: operate relative to verified directory descriptors.
def entry_identity(info):
    base = (info.st_dev, info.st_ino, info.st_uid, info.st_mode)
    if stat.S_ISDIR(info.st_mode):
        return base
    return base + (info.st_nlink, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def check_entry_at(parent_fd, name, expected, owner):
    info = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    require(info.st_uid == owner, "entry_owner")
    kind = expected[0]
    if kind == "dir":
        require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == expected[1],
                "entry_directory")
    elif kind == "link":
        require(stat.S_ISLNK(info.st_mode) and info.st_nlink == 1
                and os.readlink(name, dir_fd=parent_fd) == expected[1], "entry_link")
    else:
        require(kind == "file" and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and stat.S_IMODE(info.st_mode) == expected[1] and info.st_size == expected[2],
                "entry_file")
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_fd)
        with os.fdopen(fd, "rb") as stream:
            require(entry_identity(os.fstat(stream.fileno())) == entry_identity(info), "entry_changed")
            require(digest(stream, expected[2]) == (expected[2], expected[3]), "entry_hash")
            require(entry_identity(os.fstat(stream.fileno())) == entry_identity(info), "entry_changed")
    final = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
    require(entry_identity(final) == entry_identity(info), "entry_changed")
    return entry_identity(info)


def open_checked_dir(parent_fd, name, expected, owner, identity):
    require(check_entry_at(parent_fd, name, expected, owner) == identity, "entry_changed")
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
    try:
        require(entry_identity(os.fstat(fd)) == identity, "entry_changed")
        return fd
    except BaseException:
        os.close(fd)
        raise


def snapshot_tree_at(parent_fd, root_name, expected, owner):
    require(expected.get("", (None,))[0] == "dir", "tree_root")
    identities = {}

    def visit(directory_fd, name, relative, depth):
        require(depth <= 128 and relative in expected and relative not in identities, "tree_extra")
        entry = expected[relative]
        identity = check_entry_at(directory_fd, name, entry, owner)
        identities[relative] = identity
        if entry[0] == "dir":
            fd = open_checked_dir(directory_fd, name, entry, owner, identity)
            try:
                with os.scandir(fd) as children:
                    for child in children:
                        child_relative = relative + "/" + child.name if relative else child.name
                        visit(fd, child.name, child_relative, depth + 1)
                require(check_entry_at(directory_fd, name, entry, owner) == identity, "entry_changed")
            finally:
                os.close(fd)

    visit(parent_fd, root_name, "", 0)
    require(identities.keys() == expected.keys(), "tree_missing")
    return identities


def rename_at(source_fd, source, destination_fd, destination, flags):
    # Resolve lazily so importing the verifier on other platforms remains safe.
    operation = _rename_operation()
    require(operation(source_fd, os.fsencode(source), destination_fd,
                      os.fsencode(destination), flags) == 0, "atomic_rename")


def _rename_operation():
    import ctypes
    if not hasattr(_rename_operation, "operation"):
        library = ctypes.CDLL(None, use_errno=True)
        operation = library.renameat2
        operation.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        operation.restype = ctypes.c_int
        _rename_operation.operation = operation
    return _rename_operation.operation


def remove_verified_tree_at(parent_fd, root_name, expected, owner, identities, quarantine_parent_fd):
    import secrets

    require(snapshot_tree_at(parent_fd, root_name, expected, owner) == identities, "tree_changed")
    quarantine_name = ".cleanup-" + secrets.token_hex(16)
    os.mkdir(quarantine_name, mode=0o700, dir_fd=quarantine_parent_fd)
    quarantine_fd = os.open(quarantine_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                            dir_fd=quarantine_parent_fd)
    try:
        quarantine_identity = entry_identity(os.fstat(quarantine_fd))
        require(os.fstat(quarantine_fd).st_uid == owner
                and stat.S_IMODE(os.fstat(quarantine_fd).st_mode) == 0o700
                and entry_identity(os.stat(quarantine_name, dir_fd=quarantine_parent_fd,
                                           follow_symlinks=False)) == quarantine_identity, "entry_changed")
    except BaseException:
        os.close(quarantine_fd)
        raise
    children = {}
    for relative in expected:
        if relative:
            parent, _, name = relative.rpartition("/")
            children.setdefault(parent, []).append((name, relative))

    def require_attached(ancestors):
        for directory_fd, name, identity in ancestors:
            require(entry_identity(os.stat(name, dir_fd=directory_fd, follow_symlinks=False))
                    == identity, "entry_changed")

    def remove(directory_fd, name, relative, ancestors):
        require_attached(ancestors)
        entry = expected[relative]
        identity = identities[relative]
        require(check_entry_at(directory_fd, name, entry, owner) == identity, "entry_changed")
        if entry[0] == "dir":
            fd = open_checked_dir(directory_fd, name, entry, owner, identity)
            try:
                for child_name, child_relative in children.get(relative, ()):
                    remove(fd, child_name, child_relative,
                           ancestors + ((directory_fd, name, identity),))
            finally:
                os.close(fd)
            require(check_entry_at(directory_fd, name, entry, owner) == identity, "entry_changed")
        # Move without replacement, then verify the moved object before removing it.
        # A same-user process can still race the final check and unlink.
        require_attached(ancestors)
        token = secrets.token_hex(16)
        require(entry_identity(os.stat(quarantine_name, dir_fd=quarantine_parent_fd,
                                       follow_symlinks=False)) == quarantine_identity, "entry_changed")
        rename_at(directory_fd, name, quarantine_fd, token, 1)  # RENAME_NOREPLACE
        try:
            moved = check_entry_at(quarantine_fd, token, entry, owner)
            require((moved if entry[0] == "dir" else moved[:-1])
                    == (identity if entry[0] == "dir" else identity[:-1]), "entry_changed")
            require(check_entry_at(quarantine_fd, token, entry, owner) == moved, "entry_changed")
            if entry[0] == "dir":
                os.rmdir(token, dir_fd=quarantine_fd)  # Never removes nonempty directories.
            else:
                os.unlink(token, dir_fd=quarantine_fd)
        except (OSError, UpgradeError):
            try:
                rename_at(quarantine_fd, token, directory_fd, name, 1)
            except (OSError, UpgradeError):
                raise UpgradeError("cleanup_preserved") from None
            raise UpgradeError("cleanup_preserved") from None

    try:
        remove(parent_fd, root_name, "", ())
        require(entry_identity(os.stat(quarantine_name, dir_fd=quarantine_parent_fd, follow_symlinks=False))
                == entry_identity(os.fstat(quarantine_fd)), "entry_changed")
        os.rmdir(quarantine_name, dir_fd=quarantine_parent_fd)
    finally:
        os.close(quarantine_fd)


def read_tar_manifest(path, sha):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "archive_identity")
        require(digest(stream, MAX_BYTES)[1] == sha, "archive_identity")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as archive:
            entries = subtree(archive_manifest(archive, "tar"), "ShadowPlayer")
        require(entry_identity(os.fstat(stream.fileno())) == entry_identity(info), "file_changed")
        return entries


def extract_tar(path, stage_fd, expected, sha):
    """Extract only manifest entries under a newly created, descriptor-bound root."""
    owner = os.getuid()
    require(expected.get("", (None,))[0] == "dir", "tree_root")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "candidate_identity")
        require(digest(stream, MAX_BYTES)[1] == sha, "candidate_identity")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as archive:
            os.mkdir("ShadowPlayer", mode=0o700, dir_fd=stage_fd)
            root_fd = os.open("ShadowPlayer", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                              dir_fd=stage_fd)
            try:
                created = {}

                def directory_key(info):
                    require(stat.S_ISDIR(info.st_mode) and info.st_uid == owner, "entry_directory")
                    return info.st_dev, info.st_ino, info.st_uid

                created[""] = directory_key(os.fstat(root_fd))

                def open_created(relative):
                    current = os.dup(root_fd)
                    prefix = ""
                    try:
                        require(directory_key(os.fstat(current)) == created[""], "entry_changed")
                        for part in relative.split("/") if relative else ():
                            require(part not in ("", ".", ".."), "archive_path")
                            prefix = prefix + "/" + part if prefix else part
                            require(prefix in created, "archive_parent")
                            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                            dir_fd=current)
                            os.close(current)
                            current = child
                            require(directory_key(os.fstat(current)) == created[prefix], "entry_changed")
                        return current
                    except BaseException:
                        os.close(current)
                        raise

                directories = sorted((name for name, entry in expected.items()
                                      if name and entry[0] == "dir"),
                                     key=lambda name: (name.count("/"), name))
                for relative in directories:
                    parent, _, name = relative.rpartition("/")
                    parent_fd = open_created(parent)
                    try:
                        os.mkdir(name, mode=0o700, dir_fd=parent_fd)
                        child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                        dir_fd=parent_fd)
                        try:
                            created[relative] = directory_key(os.fstat(child))
                        finally:
                            os.close(child)
                    finally:
                        os.close(parent_fd)

                seen = set()
                for member in archive:
                    name = member.name.removeprefix("./").rstrip("/") or "."
                    require(name == "ShadowPlayer" or name.startswith("ShadowPlayer/"), "archive_path")
                    relative = "" if name == "ShadowPlayer" else name[len("ShadowPlayer/"):]
                    require(relative in expected and relative not in seen, "archive_path")
                    seen.add(relative)
                    entry = expected[relative]
                    kind = "dir" if member.isdir() else "link" if member.issym() else "file"
                    require(entry[0] == kind, "archive_type")
                    if kind == "dir":
                        require(member.mode & 0o777 == entry[1], "archive_type")
                        continue
                    parent, _, leaf = relative.rpartition("/")
                    require(leaf not in ("", ".", ".."), "archive_path")
                    parent_fd = open_created(parent)
                    try:
                        if kind == "link":
                            require(member.linkname == entry[1], "archive_link")
                            os.symlink(entry[1], leaf, dir_fd=parent_fd)
                        else:
                            require(member.isfile() and member.size == entry[2]
                                    and member.mode & 0o777 == entry[1], "archive_type")
                            source = archive.extractfile(member)
                            require(source is not None, "archive_file")
                            output_fd = os.open(leaf, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                                0o600, dir_fd=parent_fd)
                            with source, os.fdopen(output_fd, "wb") as output:
                                size, checksum = 0, hashlib.sha256()
                                while chunk := source.read(1024 * 1024):
                                    size += len(chunk)
                                    require(size <= entry[2], "archive_size")
                                    checksum.update(chunk)
                                    output.write(chunk)
                                output.flush()
                                require((size, checksum.hexdigest()) == (entry[2], entry[3]),
                                        "archive_size")
                                os.fchmod(output.fileno(), entry[1])
                    finally:
                        os.close(parent_fd)
                require(seen == expected.keys(), "archive_required")
                for relative in sorted(created, key=lambda name: (name.count("/"), bool(name)), reverse=True):
                    current = open_created(relative)
                    try:
                        os.fchmod(current, expected[relative][1])
                    finally:
                        os.close(current)
            finally:
                os.close(root_fd)


def main_tar(argv=None):
    import argparse
    import secrets
    import sys
    import fcntl

    parser = argparse.ArgumentParser(description="Replace one verified ShadowPlayer directory.")
    parser.add_argument("--target", required=True, type=Path)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args(argv)
    parent_fd = stage_fd = None
    stage_name = None
    exchanged = installed = False
    try:
        require(os.geteuid() != 0, "user_required")
        target = real_path(args.target)
        target_info = target.lstat()
        require(target.name == "ShadowPlayer" and target.parent != target
                and target_info.st_uid == os.getuid(), "target_identity")
        require(re.fullmatch(r"[0-9a-f]{64}", args.sha256) is not None, "candidate_identity")
        previous = pinned_file(args.previous, "tar")
        old = read_tar_manifest(previous, PINS["tar"][2])
        candidate = real_path(args.candidate)
        require(candidate.name == "ShadowPlayer_1.1.1_linux-x86_64.tar.gz"
                and candidate.lstat().st_nlink == 1, "candidate_identity")
        new = read_tar_manifest(candidate, args.sha256)
        require(new.get("upgrade.py", (None,))[0] == "file", "candidate_identity")
        owner = os.getuid()
        parent_fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        fcntl.flock(parent_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        old_ids = snapshot_tree_at(parent_fd, target.name, old, owner)
        require(old_ids[""] == entry_identity(target_info), "target_identity")
        require(confirm_upgrade(), "cancelled")
        name = ".shadowplayer-upgrade-" + secrets.token_hex(16)
        os.mkdir(name, mode=0o700, dir_fd=parent_fd)
        stage_name = name
        stage_fd = os.open(stage_name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
        stage_identity = entry_identity(os.fstat(stage_fd))
        require(os.fstat(stage_fd).st_uid == owner and stat.S_IMODE(os.fstat(stage_fd).st_mode) == 0o700
                and entry_identity(os.stat(stage_name, dir_fd=parent_fd, follow_symlinks=False))
                == stage_identity, "stage_identity")
        extract_tar(candidate, stage_fd, new, args.sha256)
        new_ids = snapshot_tree_at(stage_fd, "ShadowPlayer", new, owner)
        require(snapshot_tree_at(parent_fd, target.name, old, owner) == old_ids, "tree_changed")
        require(entry_identity(os.stat(stage_name, dir_fd=parent_fd, follow_symlinks=False))
                == stage_identity, "stage_identity")
        rename_at(parent_fd, target.name, stage_fd, "ShadowPlayer", 2)  # RENAME_EXCHANGE
        exchanged = True
        try:
            require(snapshot_tree_at(parent_fd, target.name, new, owner) == new_ids, "tree_changed")
            require(snapshot_tree_at(stage_fd, "ShadowPlayer", old, owner) == old_ids, "tree_changed")
        except (OSError, ValueError):
            # Roll back only while both complete trees still match their original identities.
            require(snapshot_tree_at(parent_fd, target.name, new, owner) == new_ids, "tree_changed")
            require(snapshot_tree_at(stage_fd, "ShadowPlayer", old, owner) == old_ids, "tree_changed")
            rename_at(parent_fd, target.name, stage_fd, "ShadowPlayer", 2)
            exchanged = False
            require(snapshot_tree_at(parent_fd, target.name, old, owner) == old_ids, "tree_changed")
            require(snapshot_tree_at(stage_fd, "ShadowPlayer", new, owner) == new_ids, "tree_changed")
            raise
        installed = True
        # From this point the old tree may be partly removed. Never exchange it back.
        remove_verified_tree_at(stage_fd, "ShadowPlayer", old, owner, old_ids, stage_fd)
        require(entry_identity(os.stat(stage_name, dir_fd=parent_fd, follow_symlinks=False))
                == stage_identity, "stage_identity")
        os.rmdir(stage_name, dir_fd=parent_fd)
        stage_name = None
        print("ShadowPlayer upgrade completed.")
        return 0
    except (OSError, ValueError, KeyError, AttributeError, tarfile.TarError):
        if installed:
            message = "ShadowPlayer was upgraded. Remaining staging files were retained for inspection."
        elif exchanged:
            message = "Upgrade state needs inspection. Files were retained; no further changes were made."
        elif stage_name is not None:
            message = "ShadowPlayer upgrade stopped. The staging directory was retained for inspection."
        else:
            message = "ShadowPlayer upgrade stopped. Check the installation before retrying."
        print(message, file=sys.stderr)
        return 1
    finally:
        if stage_fd is not None:
            os.close(stage_fd)
        if parent_fd is not None:
            os.close(parent_fd)


# OpenAI-Codex_SourceCode04
