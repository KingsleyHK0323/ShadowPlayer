"""Record package-owned Linux files during hosted installation checks.

OpenAI-Codex_LinuxPack
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import stat
import subprocess
import sys
import tarfile


AUTHOR = "OpenAI-Codex_LinuxPack"
REPOSITORY = "KingsleyHK0323/ShadowPlayer"
VERSION = "1.1.1"
ARTIFACTS = {
    "deb": f"ShadowPlayer_{VERSION}_amd64.deb",
    "tar": f"ShadowPlayer_{VERSION}_linux-x86_64.tar.gz",
}
SUMS = "SHA256SUMS-linux-x86_64.txt"
STAGES = ("before", "installed", "launched", "removed")
MAX_DOCUMENT = 4 * 1024 * 1024
MAX_FILES = 18000
MAX_PAYLOAD = 2 * 1024 * 1024 * 1024
SHA = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")
DEB_ROOT = "opt/shadowplayer"
TAR_ROOT = "ShadowPlayer"
DEB_EXTRA = {
    "usr/bin/shadowplayer",
    "usr/share/applications/shadowplayer.desktop",
    "usr/share/doc/shadowplayer/copyright",
}
REQUIRED = (
    "ShadowPlayer", "ShadowPlayerEngine", "ShadowPlayerPractice", "LICENSE",
    "ThirdPartyNotices/README.txt",
    "ThirdPartyNotices/shadowplayer-native-notices.txt",
    "_internal/shadowplayer_worker/assets/build-commit.txt",
    "_internal/shadowplayer_worker/assets/shadowplayer-app-icon.png",
    "_internal/Xlib/__init__.py",
)


class InventoryError(Exception):
    """A fixed, non-sensitive inventory failure."""


def require(condition, code):
    if not condition:
        raise InventoryError(code)


def safe_path(name):
    return (
        type(name) is str and 0 < len(name) <= 512
        and not name.startswith("/") and "\\" not in name
        and not any(ord(char) < 32 or ord(char) == 127 for char in name)
        and all(part not in ("", ".", "..") for part in name.split("/"))
    )


def allowed_path(kind, name):
    root = DEB_ROOT if kind == "deb" else TAR_ROOT
    return safe_path(name) and (
        name.startswith(root + "/") or (kind == "deb" and name in DEB_EXTRA)
    )


def safe_link(kind, name, target):
    if type(target) is not str or not target or len(target) > 512:
        return False
    if kind == "deb" and name == "usr/bin/shadowplayer":
        return target == "/opt/shadowplayer/ShadowPlayer"
    if target.startswith("/") or "\\" in target or any(ord(c) < 32 for c in target):
        return False
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
    root = DEB_ROOT if kind == "deb" else TAR_ROOT
    return safe_path(resolved) and resolved.startswith(root + "/")


def no_links(path):
    require(path.is_absolute() and ".." not in path.parts, "unsafe_path")
    current = Path(path.anchor)  # OpenAI-Codex_SourceCode05
    for part in path.parts[1:]:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            raise InventoryError("missing_path") from None
        require(not stat.S_ISLNK(info.st_mode), "linked_path")
    return path


def regular(path, limit):
    no_links(path)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and 0 <= info.st_size <= limit, "invalid_file")
    return info


def digest_stream(stream, limit):
    digest = hashlib.sha256()
    size = 0
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        size += len(chunk)
        require(size <= limit, "size_limit")
        digest.update(chunk)
    return size, digest.hexdigest()


def digest_file(path, limit):
    initial = regular(path, limit)
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino) == (initial.st_dev, initial.st_ino),
                "file_changed")
        result = digest_stream(stream, limit)
        final = os.fstat(stream.fileno())
    require((final.st_size, final.st_mtime_ns) == (initial.st_size, initial.st_mtime_ns)
            and result[0] == initial.st_size, "file_changed")
    return result


def hosted_paths(dist_arg, work_arg):
    env = os.environ
    require(sys.platform == "linux" and env.get("GITHUB_ACTIONS") == "true"
            and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and env.get("RUNNER_OS") == "Linux"
            and env.get("RUNNER_ARCH") == "X64"
            and env.get("GITHUB_REPOSITORY") == REPOSITORY, "host_required")
    run, attempt, commit = (env.get("GITHUB_RUN_ID", ""),
                            env.get("GITHUB_RUN_ATTEMPT", ""),
                            env.get("GITHUB_SHA", ""))
    require(re.fullmatch(r"[1-9][0-9]{0,19}", run) is not None
            and re.fullmatch(r"[1-9][0-9]{0,5}", attempt) is not None
            and COMMIT.fullmatch(commit) is not None, "host_identity")
    temp = Path(env.get("RUNNER_TEMP", ""))
    no_links(temp)
    suffix = run + "-" + attempt
    dist = temp / ("shadowplayer-linux-dist-" + suffix)
    work = temp / ("shadowplayer-linux-inventory-" + suffix)
    extract = temp / ("shadowplayer-linux-tar-install-" + suffix)
    require(Path(dist_arg) == dist and Path(work_arg) == work, "host_paths")
    no_links(dist)
    require(dist.is_dir(), "dist_missing")
    return dist, work, extract, commit


def artifact_hashes(dist):
    require({p.name for p in dist.iterdir()} == set(ARTIFACTS.values()) | {SUMS},
            "artifact_names")
    regular(dist / SUMS, 1024)
    lines = (dist / SUMS).read_text(encoding="ascii").splitlines()
    require(len(lines) == 2, "checksum_format")
    hashes = {}
    for line, name in zip(lines, ARTIFACTS.values()):
        match = re.fullmatch(r"([0-9a-f]{64})  " + re.escape(name), line)
        require(match is not None, "checksum_format")
        _, actual = digest_file(dist / name, MAX_PAYLOAD)
        require(actual == match.group(1), "checksum_mismatch")
        hashes[name] = actual
    return hashes


def archive_entries(archive, kind):
    entries = {}
    seen = set()
    total = 0
    root = DEB_ROOT if kind == "deb" else TAR_ROOT
    ancestors = {"."}
    parts = root.split("/")
    ancestors.update("/".join(parts[:i]) for i in range(1, len(parts) + 1))
    if kind == "deb":
        for extra in DEB_EXTRA:
            parts = extra.split("/")
            ancestors.update("/".join(parts[:i]) for i in range(1, len(parts)))
    for member in archive:
        name = member.name
        if kind == "deb" and name.startswith("./"):
            name = name[2:]
        if name in ("", ".") and member.isdir():
            name = "."
        require(name not in seen and len(seen) < MAX_FILES * 2, "archive_duplicate")
        seen.add(name)
        if member.isdir():
            require(name in ancestors or allowed_path(kind, name), "archive_path")
            continue
        require(allowed_path(kind, name) and len(entries) < MAX_FILES, "archive_path")
        root = DEB_ROOT if kind == "deb" else TAR_ROOT
        if name in {root + "/" + exe for exe in ("ShadowPlayer", "ShadowPlayerEngine", "ShadowPlayerPractice")}:
            require(member.isfile() and member.mode & 0o777 == 0o755, "archive_mode")
        if member.issym():
            require(safe_link(kind, name, member.linkname), "archive_link")
            entries[name] = {"path": name, "kind": "symlink", "target": member.linkname}
        else:
            require(member.isfile() and 0 <= member.size <= MAX_PAYLOAD, "archive_type")
            total += member.size
            require(total <= MAX_PAYLOAD, "size_limit")
            stream = archive.extractfile(member)
            require(stream is not None, "archive_file")
            with stream:
                size, digest = digest_stream(stream, member.size)
            require(size == member.size, "archive_size")
            entries[name] = {"path": name, "kind": "file", "size": size, "sha256": digest}
    required = {root + "/" + name for name in REQUIRED}
    if kind == "deb":
        required |= DEB_EXTRA
    require(required <= entries.keys(), "archive_required")
    return [entries[name] for name in sorted(entries)]


def read_archive(dist, kind):
    path = dist / ARTIFACTS[kind]
    regular(path, MAX_PAYLOAD)
    if kind == "tar":
        with tarfile.open(path, "r:gz") as archive:
            return archive_entries(archive, kind)
    process = subprocess.Popen(
        ["/usr/bin/dpkg-deb", "--fsys-tarfile", str(path)],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    try:
        with process.stdout as stream:
            with tarfile.open(fileobj=stream, mode="r|") as archive:
                entries = archive_entries(archive, kind)
            require(len(stream.read(1024 * 1024 + 1)) <= 1024 * 1024, "deb_read")
        require(process.wait(timeout=30) == 0, "deb_read")
        return entries
    except BaseException:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=30)
        raise


def package_installed():
    result = subprocess.run(
        ["/usr/bin/dpkg-query", "-W", "-f=\u0024{Status}", "shadowplayer"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=10, check=False,
    )
    if result.returncode == 1 and not result.stdout:
        return False
    require(result.returncode == 0 and result.stdout in (
        b"install ok installed", b"deinstall ok config-files", b"purge ok not-installed",
    ), "package_status")
    return result.stdout == b"install ok installed"


def absent(kind, extract):
    if kind == "deb":
        require(not package_installed(), "package_present")
        paths = [Path("/opt/shadowplayer")] + [Path("/") / p for p in DEB_EXTRA]
    else:
        paths = [extract]
    require(all(not os.path.lexists(path) for path in paths), "package_files_remain")


def installed_entries(kind, expected, extract):
    if kind == "deb":
        require(package_installed(), "package_missing")
    result = []
    for entry in expected:
        name = entry["path"]
        require(allowed_path(kind, name), "entry_path")
        path = Path("/") / name if kind == "deb" else extract / name
        no_links(path.parent)
        info = path.lstat()
        if entry["kind"] == "symlink":
            require(stat.S_ISLNK(info.st_mode) and os.readlink(path) == entry["target"],
                    "installed_link")
            result.append(entry)
        else:
            require(stat.S_ISREG(info.st_mode), "installed_type")
            size, digest = digest_file(path, MAX_PAYLOAD)
            require(size == entry["size"] and digest == entry["sha256"], "installed_hash")
            result.append(entry)
    return result


def write_document(path, document):
    data = (json.dumps(document, ensure_ascii=True, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("ascii")
    require(len(data) <= MAX_DOCUMENT, "document_size")
    no_links(path.parent)
    with path.open("xb") as stream:
        stream.write(data)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "document_duplicate_key")
        result[key] = value
    return result


def reject_constant(_value):
    raise InventoryError("document_constant")


def read_document(path):
    regular(path, MAX_DOCUMENT)
    with path.open("r", encoding="ascii") as stream:
        return json.load(stream, object_pairs_hook=unique_object, parse_constant=reject_constant)


def validate_entries(kind, entries):
    require(type(entries) is list and 0 < len(entries) <= MAX_FILES, "entry_count")
    names = []
    total = 0
    for entry in entries:
        require(type(entry) is dict and allowed_path(kind, entry.get("path")), "entry_path")
        name = entry["path"]
        names.append(name)
        if entry.get("kind") == "file":
            require(set(entry) == {"path", "kind", "size", "sha256"}
                    and type(entry["size"]) is int and 0 <= entry["size"] <= MAX_PAYLOAD
                    and type(entry["sha256"]) is str
                    and SHA.fullmatch(entry["sha256"]) is not None, "entry_file")
            total += entry["size"]
            require(total <= MAX_PAYLOAD, "size_limit")
        else:
            require(set(entry) == {"path", "kind", "target"} and entry["kind"] == "symlink"
                    and safe_link(kind, name, entry["target"]), "entry_link")
    require(names == sorted(set(names)), "entry_order")
    root = DEB_ROOT if kind == "deb" else TAR_ROOT
    required = {root + "/" + name for name in REQUIRED}
    if kind == "deb":
        required |= DEB_EXTRA
    require(required <= set(names), "entry_required")
    return entries


def read_record(work, kind, stage, hashes, commit):
    doc = read_document(work / (kind + "-" + stage + ".json"))
    require(type(doc) is dict
            and set(doc) == {"schemaVersion", "modifiedBy", "commit", "kind",
                             "stage", "artifacts", "entries"}
            and type(doc["schemaVersion"]) is int and doc["schemaVersion"] == 1
            and doc["modifiedBy"] == AUTHOR and doc["commit"] == commit
            and doc["kind"] == kind and doc["stage"] == stage
            and doc["artifacts"] == hashes, "record_identity")
    if stage == "removed":
        require(doc["entries"] == [], "stage_mismatch")
    else:
        validate_entries(kind, doc["entries"])
    return doc["entries"]


def record(args, dist, work, extract, commit):
    kind, stage = args.kind, args.stage
    require((args.extract_root is not None) == (kind == "tar" and stage == "removed"),
            "extract_argument")
    if args.extract_root is not None:
        require(Path(args.extract_root) == extract, "extract_path")
    hashes = artifact_hashes(dist)
    if kind == "deb" and stage == "before":
        require(not os.path.lexists(work), "work_exists")
        work.mkdir(mode=0o700)
    no_links(work)
    path = work / (kind + "-" + stage + ".json")
    require(not os.path.lexists(path), "record_exists")
    if stage == "before":
        absent(kind, extract)
        entries = validate_entries(kind, read_archive(dist, kind))
    else:
        expected = read_record(work, kind, "before", hashes, commit)
        if stage == "removed":
            for prior in ("installed", "launched"):
                require(read_record(work, kind, prior, hashes, commit) == expected,
                        "stage_mismatch")
            absent(kind, extract)
            entries = []
        else:
            if stage == "launched":
                require(read_record(work, kind, "installed", hashes, commit) == expected,
                        "stage_mismatch")
            entries = installed_entries(kind, expected, extract)
    write_document(path, {
        "schemaVersion": 1, "modifiedBy": AUTHOR, "commit": commit,
        "kind": kind, "stage": stage, "artifacts": hashes, "entries": entries,
    })


def assemble(args, dist, work, commit):
    require(Path(args.output) == work / "installed-linux.json", "output_path")
    no_links(work)
    hashes = artifact_hashes(dist)
    packages = []
    for kind in ARTIFACTS:
        records = {stage: read_record(work, kind, stage, hashes, commit) for stage in STAGES}
        expected = validate_entries(kind, read_archive(dist, kind))
        require(records["before"] == expected and records["installed"] == expected
                and records["launched"] == expected and records["removed"] == [],
                "stage_mismatch")
        packages.append({"kind": kind, "artifact": ARTIFACTS[kind],
                         "sha256": hashes[ARTIFACTS[kind]], "files": expected,
                         "verifiedStages": list(STAGES)})
    write_document(work / "installed-linux.json", {
        "schemaVersion": 1, "modifiedBy": AUTHOR, "commit": commit,
        "version": VERSION, "architecture": "x86_64", "packages": packages,
    })


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise InventoryError("arguments")


def main(argv=None):
    try:
        parser = Parser()
        commands = parser.add_subparsers(dest="command", required=True)
        rec = commands.add_parser("record")
        rec.add_argument("--kind", required=True, choices=tuple(ARTIFACTS))
        rec.add_argument("--stage", required=True, choices=STAGES)
        rec.add_argument("--extract-root")
        asm = commands.add_parser("assemble")
        asm.add_argument("--output", required=True)
        for command in (rec, asm):
            command.add_argument("--dist", required=True)
            command.add_argument("--work", required=True)
        args = parser.parse_args(argv)
        dist, work, extract, commit = hosted_paths(args.dist, args.work)
        if args.command == "record":
            record(args, dist, work, extract, commit)
        else:
            assemble(args, dist, work, commit)
    except InventoryError as error:
        print("Linux inventory failed: " + str(error), file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, TypeError, tarfile.TarError,
            subprocess.SubprocessError, UnicodeError):
        print("Linux inventory failed: invalid_input_or_io", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# Signature: OpenAI-Codex_Snapshot102_SC04
# Signature: OpenAI-Codex_SourceCode04_Snap110Linux01

# Signature: OpenAI-Codex_LinuxPack
