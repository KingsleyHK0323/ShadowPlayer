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
    require(result.returncode == 0 and result.stdout in (
        b"1.1.0\ninstall ok installed", b"1.1.0\ninstall ok half-configured",
    ), "package_identity")
    verify_deb(entries)
    require(confirm_upgrade(), "cancelled")
    verify_deb(entries)


def extract_tar(path, staged, expected, sha):
    """Extract a previously checked archive into a new private directory."""
    import shutil

    require(not os.path.lexists(staged), "stage_exists")
    with path.open("rb") as stream:
        require(digest(stream, MAX_BYTES)[1] == sha, "candidate_identity")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as archive:
            members = archive.getmembers()
            for member in members:
                name = member.name.rstrip("/")
                require(name == "ShadowPlayer" or name.startswith("ShadowPlayer/"), "archive_path")
                relative = "" if name == "ShadowPlayer" else name[len("ShadowPlayer/"):]
                require(relative in expected, "archive_path")
                kind = "dir" if member.isdir() else "link" if member.issym() else "file"
                require(expected[relative][0] == kind, "archive_type")
                if member.issym():
                    require(member.linkname == expected[relative][1], "archive_link")
                    continue
                destination = staged / relative
                if member.isdir():
                    destination.mkdir(mode=0o755, parents=True, exist_ok=True)
                else:
                    require(member.isfile(), "archive_type")
                    destination.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                    source = archive.extractfile(member)
                    require(source is not None, "archive_file")
                    with source, destination.open("xb") as output:
                        shutil.copyfileobj(source, output, 1024 * 1024)
                    destination.chmod(expected[relative][1])
            for member in members:
                if member.issym():
                    relative = member.name[len("ShadowPlayer/"):]
                    destination = staged / relative
                    destination.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                    destination.symlink_to(expected[relative][1])
    for name, entry in sorted(expected.items(), key=lambda pair: pair[0].count("/"), reverse=True):
        if entry[0] == "dir":
            (staged / name).chmod(entry[1])


def main_tar(argv=None):
    import argparse
    import ctypes
    import fcntl
    import shutil
    import sys
    import tempfile

    parser = argparse.ArgumentParser(description="Replace one verified ShadowPlayer directory.")
    parser.add_argument("--target", required=True, type=Path)
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args(argv)
    stage = None
    parent_fd = None
    exchanged = False
    try:
        require(os.geteuid() != 0, "user_required")
        target = real_path(args.target)
        require(target.name == "ShadowPlayer" and target.parent != target
                and target.lstat().st_uid == os.getuid(), "target_identity")
        require(re.fullmatch(r"[0-9a-f]{64}", args.sha256) is not None, "candidate_identity")
        previous = pinned_file(args.previous, "tar")
        with tarfile.open(previous, "r:gz") as archive:
            old = subtree(archive_manifest(archive, "tar"), "ShadowPlayer")
        candidate = real_path(args.candidate)
        require(candidate.name == "ShadowPlayer_1.1.1_linux-x86_64.tar.gz"
                and candidate.lstat().st_nlink == 1, "candidate_identity")
        with candidate.open("rb") as stream:
            require(digest(stream, MAX_BYTES)[1] == args.sha256, "candidate_identity")
            stream.seek(0)
            with tarfile.open(fileobj=stream, mode="r:gz") as archive:
                new = subtree(archive_manifest(archive, "tar"), "ShadowPlayer")
        require(new.get("upgrade.py", (None,))[0] == "file", "candidate_identity")
        parent_fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        fcntl.flock(parent_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        verify_tree(target, old, os.getuid())
        require(confirm_upgrade(), "cancelled")
        stage = Path(tempfile.mkdtemp(prefix=".shadowplayer-upgrade-", dir=target.parent))
        staged = stage / "ShadowPlayer"
        extract_tar(candidate, staged, new, args.sha256)
        verify_tree(staged, new, os.getuid())
        verify_tree(target, old, os.getuid())
        libc = ctypes.CDLL(None, use_errno=True)
        exchange = libc.renameat2
        exchange.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        exchange.restype = ctypes.c_int

        def swap():
            require(exchange(-100, os.fsencode(target), -100, os.fsencode(staged), 2) == 0,
                    "atomic_exchange")

        swap()
        exchanged = True
        try:
            verify_tree(target, new, os.getuid())
            verify_tree(staged, old, os.getuid())
        except (OSError, UpgradeError):
            swap()
            exchanged = False
            raise
        # Only remove the verified old application tree, never a user-selected data directory.
        shutil.rmtree(staged)
        exchanged = False
        stage.rmdir()
        stage = None
        print("ShadowPlayer upgrade completed.")
        return 0
    except (OSError, ValueError, KeyError, AttributeError, tarfile.TarError):
        print("ShadowPlayer upgrade stopped. Check the installation before retrying.", file=sys.stderr)
        return 1
    finally:
        if stage is not None and not exchanged:
            # A private staging directory may contain only the validated candidate.
            shutil.rmtree(stage, ignore_errors=True)
        if parent_fd is not None:
            os.close(parent_fd)


# OpenAI-Codex_SourceCode04
