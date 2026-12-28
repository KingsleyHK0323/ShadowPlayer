"""GitHub-hosted Linux upgrade acceptance using isolated synthetic profiles."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packaging" / "linux"))
import upgrade_guard as guard

REPOSITORY = "KingsleyHK0323/ShadowPlayer"
NAMES = {"deb": "ShadowPlayer_1.1.1_amd64.deb",
         "tar": "ShadowPlayer_1.1.1_linux-x86_64.tar.gz"}


def require_hosted():
    guard.require(os.environ.get("GITHUB_ACTIONS") == "true"
                  and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
                  and os.environ.get("RUNNER_OS") == "Linux"
                  and os.environ.get("GITHUB_REPOSITORY") == REPOSITORY
                  and sys.platform == "linux" and os.getuid() != 0, "hosted_required")
    return guard.real_path(Path(os.environ["RUNNER_TEMP"]))


def hosted_file(path, root):
    path = guard.real_path(path)
    guard.require(path.is_relative_to(root) and path != root and path.is_file(), "hosted_path")
    return path


def candidate_sha(path, kind):
    guard.require(path.name == NAMES[kind], "candidate_name")
    sums = guard.real_path(path.parent / "SHA256SUMS-linux-x86_64.txt")
    guard.require(sums.stat().st_size <= 1024, "checksum_format")
    lines = sums.read_text(encoding="ascii").splitlines()
    names = list(NAMES.values())
    guard.require(len(lines) == len(names), "checksum_format")
    hashes = {}
    for name, line in zip(names, lines):
        match = re.fullmatch(r"([0-9a-f]{64})  " + re.escape(name), line)
        guard.require(match is not None, "checksum_format")
        hashes[name] = match.group(1)
    with path.open("rb") as stream:
        guard.require(guard.digest(stream, guard.MAX_BYTES)[1] == hashes[path.name], "candidate_hash")
    return hashes[path.name]


def dpkg(arguments, environment, *, expect_warning=False):
    # Only dpkg is elevated. All verification and synthetic files remain unprivileged.
    names = "GITHUB_ACTIONS,RUNNER_ENVIRONMENT,GITHUB_REPOSITORY,SHADOWPLAYER_UPGRADE_CONSENT"
    result = subprocess.run(
        ["/usr/bin/sudo", "-n", "--preserve-env=" + names, "/usr/bin/dpkg", *arguments],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        env=environment, timeout=180, check=False,
    )
    if expect_warning:
        guard.require(b"Back up your learning data first." in result.stderr, "backup_warning")
    return result.returncode


def installed_version():
    result = subprocess.run(
        ["/usr/bin/dpkg-query", "-W", "-f=${Version}\\n${Status}", "shadowplayer"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=10, check=False,
    )
    if result.returncode == 1 and not result.stdout:
        return None
    guard.require(result.returncode == 0, "package_status")
    return result.stdout.decode("ascii")


def check_deb(previous, candidate, scenario, work, environment):
    old = guard.read_deb_manifest(previous)
    new = guard.read_deb_manifest(candidate)
    guard.require(installed_version() is None and not any(
        os.path.lexists(Path("/") / name) for name in (guard.DEB_ROOT, *guard.DEB_EXTRA)
    ), "initial_installation")
    owned = False
    try:
        guard.require(dpkg(["--install", str(previous)], environment) == 0, "previous_install")
        owned = True
        guard.require(installed_version() == "1.1.0\ninstall ok installed", "package_identity")
        guard.verify_deb(old)
        install = candidate
        if scenario == "failure":
            install = work / "invalid.deb"
            with candidate.open("rb") as source, install.open("xb") as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
            # Keep the control archive intact and truncate the data archive to exercise dpkg rollback.
            with install.open("r+b") as damaged:
                damaged.truncate(install.stat().st_size - 4096)
        result = dpkg(["--install", str(install)], environment,
                      expect_warning=True)
        if scenario == "upgrade":
            guard.require(result == 0 and installed_version() == "1.1.1\ninstall ok installed",
                          "upgrade_failed")
            guard.verify_deb(new)
        else:
            guard.require(result != 0 and installed_version() == "1.1.0\ninstall ok installed",
                          "refusal_failed")
            guard.verify_deb(old)
    finally:
        if owned:
            version = installed_version()
            guard.require(version in ("1.1.0\ninstall ok installed", "1.1.1\ninstall ok installed"),
                          "cleanup_identity")
            guard.verify_deb(old if version.startswith("1.1.0") else new)
            guard.require(dpkg(["--remove", "shadowplayer"], environment) == 0, "remove_failed")
            guard.require(not any(os.path.lexists(Path("/") / name)
                                  for name in (guard.DEB_ROOT, *guard.DEB_EXTRA)), "remove_failed")


def check_tar(previous, candidate, sha, scenario, work, environment):
    with tarfile.open(previous, "r:gz") as archive:
        old = guard.subtree(guard.archive_manifest(archive, "tar"), "ShadowPlayer")
    with tarfile.open(candidate, "r:gz") as archive:
        new = guard.subtree(guard.archive_manifest(archive, "tar"), "ShadowPlayer")
        member = archive.getmember("ShadowPlayer/upgrade.py")
        source = archive.extractfile(member)
        guard.require(source is not None and member.size <= 128 * 1024, "helper_identity")
        helper = work / "upgrade.py"
        with source, helper.open("xb") as output:
            shutil.copyfileobj(source, output)
    target = work / "ShadowPlayer"
    guard.extract_tar(previous, target, old, guard.PINS["tar"][2])
    guard.verify_tree(target, old, os.getuid())
    supplied_sha = "0" * 64 if scenario == "failure" else sha
    result = subprocess.run(
        [sys.executable, "-B", str(helper), "--target", str(target), "--previous", str(previous),
         "--candidate", str(candidate), "--sha256", supplied_sha],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        env=environment, timeout=180, check=False,
    )
    if scenario != "failure":
        guard.require(b"Back up your learning data first." in result.stderr, "backup_warning")
    guard.require((result.returncode == 0) == (scenario == "upgrade"), "tar_result")
    guard.verify_tree(target, new if scenario == "upgrade" else old, os.getuid())
    guard.require({p.name for p in work.iterdir()} <= {"ShadowPlayer", "upgrade.py", "home"},
                  "staging_remains")


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", required=True, choices=("deb", "tar"))
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--scenario", required=True, choices=("upgrade", "cancel", "failure"))
    args = parser.parse_args(argv)
    try:
        runner = require_hosted()
        previous = guard.pinned_file(hosted_file(args.previous, runner), args.kind)
        candidate = hosted_file(args.candidate, runner)
        sha = candidate_sha(candidate, args.kind)
        with tempfile.TemporaryDirectory(prefix="shadowplayer-upgrade-qa-", dir=runner) as raw:
            work = Path(raw)
            home = work / "home"
            home.mkdir(mode=0o700)
            environment = dict(os.environ)
            environment.update({"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
                                "XDG_DATA_HOME": str(home / ".local" / "share"),
                                "XDG_CACHE_HOME": str(home / ".cache"),
                                "SHADOWPLAYER_UPGRADE_CONSENT":
                                    "no" if args.scenario == "cancel" else "yes"})
            if args.kind == "deb":
                check_deb(previous, candidate, args.scenario, work, environment)
            else:
                check_tar(previous, candidate, sha, args.scenario, work, environment)
            guard.require(not any(home.iterdir()), "profile_changed")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, tarfile.TarError):
        print("LINUX_UPGRADE_QA_FAIL", file=sys.stderr)
        return 1
    print(f"LINUX_UPGRADE_QA_OK kind={args.kind} scenario={args.scenario}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# OpenAI-Codex_SourceCode04
