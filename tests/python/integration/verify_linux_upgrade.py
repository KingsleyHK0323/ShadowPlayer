"""GitHub-hosted Linux upgrade acceptance using isolated synthetic profiles."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import select
import stat
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "packaging" / "linux"))
import upgrade_guard as guard

REPOSITORY = "KingsleyHK0323/ShadowPlayer"
NAMES = {"deb": "ShadowPlayer_1.1.1_amd64.deb",
         "tar": "ShadowPlayer_1.1.1_linux-x86_64.tar.gz"}


# OpenAI-Codex_UpgradeLinuxAQ: keep all profile checks inside a new hosted fixture.
_RECEIPT = b'{"schema":"shadowplayer-upgrade-reset/1","version":"1.1.1"}'
_PROFILE = "home/.config/ShadowPlayer/"
_LIMIT = 64 * 1024

# OpenAI-Codex_LinuxCheckAW: Only these labels can leave the hosted verifier.
_STAGES = frozenset("""
arguments hosted previous_pin candidate_path candidate_hash temporary work_identity fixture
initial_installation previous_manifest candidate_manifest previous_install previous_verify
candidate_copy candidate_install backup_warning candidate_verify refusal_verify
profile_open profile_ipc profile_reply profile_unplanned profile_check profile_cancel
profile_reopen profile_confirm profile_files profile_empty profile_stop profile_cleanup
fixture_check helper_extract helper_verify previous_extract tar_install tar_verify
staging_check cleanup_identity cleanup_verify package_remove remove_verify temporary_cleanup
""".split())
_REASONS = frozenset("""
arguments unsafe_path linked_path size_limit previous_identity file_changed deb_read tree_missing
profile_protocol profile_view profile_timeout profile_stop fixture_identity profile_changed
empty_home_changed unplanned_reset unplanned_reset_changed reset_notice reset_cancel
reset_reopen reset_result reset_files unknown_profile empty_profile hosted_required
hosted_path candidate_name checksum_format candidate_hash backup_warning package_status
initial_installation previous_install package_identity upgrade_failed refusal_failed
cleanup_identity remove_failed work_identity helper_identity tar_result staging_remains
entry_owner entry_directory entry_link entry_file entry_changed entry_hash archive_identity
archive_duplicate archive_path entry_limit archive_link archive_type archive_file archive_size
archive_required archive_parent tree_root tree_extra candidate_identity package_context package_version
existing_installation package_identity cancelled atomic_rename operation tree_changed cleanup_preserved
user_required target_identity stage_identity
""".split())


def failure_reason(error):
    # Never format an exception or accept its text unless it is an exact known guard code.
    if (type(error) is guard.UpgradeError and len(error.args) == 1
            and type(error.args[0]) is str and error.args[0] in _REASONS):
        return error.args[0]
    if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):
        return "timeout"
    if isinstance(error, OSError):
        return "io"
    if isinstance(error, (ValueError, tarfile.TarError)):
        return "invalid"
    return "unexpected"


class CheckTrace:
    def __init__(self, kind, scenario):
        self.kind = kind if kind in ("deb", "tar") else "unknown"
        self.scenario = scenario if scenario in ("upgrade", "cancel", "failure") else "unknown"
        self.stage = "hosted"
        self.primary = None
        self.cleanup = None

    def mark(self, stage):
        if stage not in _STAGES:
            raise ValueError("invalid_stage")
        self.stage = stage

    def fail(self, error):
        if self.primary is None:
            self.primary = (self.stage, failure_reason(error))

    def cleanup_failed(self, error):
        if self.cleanup is None:
            self.cleanup = (self.stage, failure_reason(error))

    def detail(self):
        stage, reason = self.primary or ("hosted", "unexpected")
        cleanup_stage, cleanup_reason = self.cleanup or ("none", "none")
        return (f"LINUX_UPGRADE_QA_DETAIL kind={self.kind} scenario={self.scenario} "
                f"stage={stage} reason={reason} cleanup_stage={cleanup_stage} "
                f"cleanup_reason={cleanup_reason}")


def mark(trace, stage):
    if trace is not None:
        trace.mark(stage)


@contextmanager
def cleanup_guard(trace, stage):
    previous = trace.stage if trace is not None else None
    mark(trace, stage)
    try:
        yield
    except Exception as error:
        if trace is None:
            raise
        trace.cleanup_failed(error)
        if trace.primary is None:
            trace.fail(error)
            raise
    finally:
        if trace is not None and trace.cleanup is None:
            trace.stage = previous


def _unique(pairs):
    result = {}
    for key, value in pairs:
        guard.require(key not in result, "profile_protocol")
        result[key] = value
    return result


def profile_reply(line, identifier):
    guard.require(type(line) is bytes and 0 < len(line) <= _LIMIT
                  and line.endswith(b"\n") and b"\n" not in line[:-1], "profile_protocol")
    value = json.loads(line.decode("utf-8"), object_pairs_hook=_unique,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError("profile_protocol")))
    guard.require(type(value) is dict and type(value.get("id")) is int
                  and value["id"] == identifier and type(value.get("ok")) is bool, "profile_protocol")
    if value["ok"]:
        guard.require(set(value) == {"id", "ok", "result"} and type(value["result"]) is dict,
                      "profile_protocol")
        return value["result"]
    guard.require(set(value) == {"id", "ok", "error"} and value["error"] == "delegate_error",
                  "profile_protocol")
    return None


def profile_view(value):
    guard.require(type(value) is dict and set(value) == {"reset", "accepted", "updates", "lang",
                                                       "remember", "stamp"}, "profile_view")
    guard.require(all(type(value[key]) is bool for key in ("reset", "accepted", "updates", "remember"))
                  and type(value["lang"]) is int and 0 <= value["lang"] <= 4
                  and type(value["stamp"]) is str and re.fullmatch(r"[0-9a-f]{64}", value["stamp"]),
                  "profile_view")
    return value


def profile_environment(home):
    # No inherited credentials, proxies, display or user configuration.
    return {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(home / ".local/share"),
            "XDG_CACHE_HOME": str(home / ".cache")}


class ProfileProbe:
    """One bounded JSONL session with the verified, installed engine."""

    def __init__(self, engine, entry, owner, home):
        require_hosted()
        guard.check_entry(engine, entry, owner)
        self.child = subprocess.Popen([str(engine), "--native-engine"], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      env=profile_environment(home), bufsize=0)
        os.set_blocking(self.child.stdin.fileno(), False)
        os.set_blocking(self.child.stdout.fileno(), False)
        self.identifier = 0

    def __enter__(self):
        return self

    def request(self, op, params):
        guard.require(op in ("profile_check", "profile_reset", "stop"), "profile_protocol")
        self.identifier += 1
        data = (json.dumps({"id": self.identifier, "op": op, "params": params},
                           separators=(",", ":")) + "\n").encode("ascii")
        deadline = time.monotonic() + 20
        writer, reader = self.child.stdin.fileno(), self.child.stdout.fileno()
        while data:
            remaining = deadline - time.monotonic()
            guard.require(remaining > 0 and select.select([], [writer], [], remaining)[1], "profile_timeout")
            count = os.write(writer, data)
            guard.require(count > 0, "profile_protocol")
            data = data[count:]
        line = bytearray()
        while not line.endswith(b"\n"):
            remaining = deadline - time.monotonic()
            guard.require(remaining > 0 and select.select([reader], [], [], remaining)[0], "profile_timeout")
            part = os.read(reader, min(4096, _LIMIT + 1 - len(line)))
            guard.require(part and len(line) + len(part) <= _LIMIT, "profile_protocol")
            line.extend(part)
        return profile_reply(bytes(line), self.identifier)

    def stop(self):
        guard.require(self.request("stop", {}) == {}, "profile_stop")
        self.child.stdin.close()
        guard.require(self.child.wait(timeout=20) == 0, "profile_stop")
        guard.require(self.child.stdout.read(1) == b"", "profile_protocol")

    def __exit__(self, exc_type, error, traceback):
        # Never replay a request after a timeout or a malformed response.
        trace = getattr(self, "trace", None)
        if exc_type is not None and trace is not None:
            trace.fail(error)
        with cleanup_guard(trace, "profile_cleanup"):
            if self.child.poll() is None:
                self.child.kill()
                self.child.wait(timeout=20)
            self.child.stdin.close()
            self.child.stdout.close()


def fixture_snapshot(root):
    """Read only the newly created fixture, retaining bytes privately for comparison."""
    guard.real_path(root)
    entries = {}

    def visit(directory):
        for path in directory.iterdir():
            info = path.lstat()
            key = path.relative_to(root).as_posix()
            guard.require(len(entries) < 64 and info.st_uid == os.getuid(), "fixture_identity")
            if stat.S_ISDIR(info.st_mode):
                entries[key] = None
                visit(path)
            else:
                guard.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                              and info.st_size <= 1024 * 1024, "fixture_identity")
                entries[key] = path.read_bytes()
    visit(root)
    return entries


class ProfileFixture:
    """Synthetic current-account state and independent workspace/export canaries."""

    def __init__(self, work):
        self.root = work / "profile-fixtures"
        self.root.mkdir(mode=0o700)
        self.home = self.root / "home"
        self.empty = self.root / "empty-home"
        self.bad_receipt = self.root / "bad-receipt-home"
        self.bad_state = self.root / "bad-state-home"
        self.canaries = self.root / "canaries"
        for path in (self.home, self.empty, self.bad_receipt, self.bad_state, self.canaries):
            path.mkdir(mode=0o700)
        workspace = self.canaries / "workspace.zip"
        workspace.write_bytes(b"synthetic workspace canary")
        (self.canaries / "export.spvideo").write_bytes(b"synthetic export canary")
        preferences = {"schema": "shadowplayer-app-preferences/1", "storage_consent": True,
                       "update_check_permission": False, "sidebar_mode": "recent_projects",
                       "display_language": "zh-TW",
                       "recent_projects": [{"path": str(workspace), "name": workspace.name,
                                            "sample_count": 1, "updated_at": "2026-12-01"}]}
        for home in (self.home, self.bad_receipt, self.bad_state):
            directory = home / ".config" / "ShadowPlayer"
            directory.mkdir(parents=True, mode=0o700)
            (directory / "app-preferences.json").write_text(json.dumps(preferences), encoding="utf-8")
            (directory / "notice-acceptance.json").write_bytes(b'{"version":"2026-12-13-r1"}')
            (directory / "unrelated.bin").write_bytes(b"synthetic unrelated state")
        (self.bad_receipt / ".config/ShadowPlayer/upgrade-reset-1.1.1.json").write_bytes(b"unknown receipt")
        (self.bad_state / ".config/ShadowPlayer/app-preferences.json").write_bytes(b"unknown state")
        self.expected = fixture_snapshot(self.root)

    def unchanged(self):
        guard.require(fixture_snapshot(self.root) == self.expected, "profile_changed")
        guard.require(not any(self.empty.iterdir()), "empty_home_changed")

    def reject_unplanned_reset(self, probe):
        # The protocol deliberately hides the error reason. Establish the no-plan
        # state by session order and independently compare every fixture byte.
        before = fixture_snapshot(self.root)
        guard.require(probe.request("profile_reset", {"confirmed": True}) is None, "unplanned_reset")
        guard.require(fixture_snapshot(self.root) == before, "unplanned_reset_changed")

    def exercise(self, engine, entry, owner, trace=None):
        mark(trace, "fixture_check")
        self.unchanged()
        mark(trace, "profile_open")
        with ProfileProbe(engine, entry, owner, self.home) as probe:
            probe.trace = trace
            # No check has issued a reset plan in this new session.
            mark(trace, "profile_unplanned")
            self.reject_unplanned_reset(probe)
            mark(trace, "profile_check")
            first = profile_view(probe.request("profile_check", {}))
            guard.require(first["reset"] and not first["accepted"] and not first["updates"]
                          and not first["remember"] and first["lang"] == 0, "reset_notice")
            mark(trace, "profile_cancel")
            guard.require(probe.request("profile_reset", {"confirmed": False}) is None, "reset_cancel")
            # OpenAI-Codex_ResetReplayAS: Cancellation must revoke this session's plan.
            mark(trace, "profile_unplanned")
            self.reject_unplanned_reset(probe)
            mark(trace, "fixture_check")
            self.unchanged()
            mark(trace, "profile_stop")
            probe.stop()
        mark(trace, "fixture_check")
        self.unchanged()
        # A new engine must still require the notice after cancellation and exit.
        mark(trace, "profile_open")
        with ProfileProbe(engine, entry, owner, self.home) as probe:
            probe.trace = trace
            mark(trace, "profile_reopen")
            reopened = profile_view(probe.request("profile_check", {}))
            guard.require(reopened == first, "reset_reopen")
            mark(trace, "profile_stop")
            probe.stop()
        mark(trace, "fixture_check")
        self.unchanged()
        mark(trace, "profile_open")
        with ProfileProbe(engine, entry, owner, self.home) as probe:
            probe.trace = trace
            mark(trace, "profile_reopen")
            guard.require(profile_view(probe.request("profile_check", {})) == first, "reset_reopen")
            mark(trace, "profile_confirm")
            cleared = profile_view(probe.request("profile_reset", {"confirmed": True}))
            guard.require(not any(cleared[key] for key in ("reset", "accepted", "updates", "remember"))
                          and cleared["lang"] == 0, "reset_result")
            # A consumed plan cannot authorize a second reset.
            mark(trace, "profile_unplanned")
            self.reject_unplanned_reset(probe)
            guard.require(profile_view(probe.request("profile_check", {})) == cleared, "reset_reopen")
            mark(trace, "profile_stop")
            probe.stop()
        mark(trace, "profile_files")
        expected = self.expected.copy()
        del expected[_PROFILE + "app-preferences.json"]
        del expected[_PROFILE + "notice-acceptance.json"]
        expected[_PROFILE + "upgrade-reset-1.1.1.json"] = _RECEIPT
        guard.require(fixture_snapshot(self.root) == expected, "reset_files")
        self.expected = expected
        mark(trace, "profile_open")
        with ProfileProbe(engine, entry, owner, self.home) as probe:
            probe.trace = trace
            mark(trace, "profile_reopen")
            after = profile_view(probe.request("profile_check", {}))
            guard.require(not any(after[key] for key in ("reset", "accepted", "updates", "remember"))
                          and after["lang"] == 0, "reset_reopen")
            mark(trace, "profile_stop")
            probe.stop()
        for home, invalid in ((self.empty, False), (self.bad_receipt, True), (self.bad_state, True)):
            mark(trace, "profile_open")
            with ProfileProbe(engine, entry, owner, home) as probe:
                probe.trace = trace
                mark(trace, "profile_empty")
                result = probe.request("profile_check", {})
                if invalid:
                    guard.require(result is None, "unknown_profile")
                else:
                    view = profile_view(result)
                    guard.require(not any(view[key] for key in ("reset", "accepted", "updates", "remember"))
                                  and view["lang"] == 0, "empty_profile")
                mark(trace, "profile_stop")
                probe.stop()
        mark(trace, "fixture_check")
        self.unchanged()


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


def dpkg(arguments, environment, *, expect_warning=False, trace=None):
    # Only dpkg is elevated. All verification and synthetic files remain unprivileged.
    names = ("GITHUB_ACTIONS,RUNNER_ENVIRONMENT,GITHUB_REPOSITORY,SHADOWPLAYER_UPGRADE_CONSENT,"
             "HOME,XDG_CONFIG_HOME,XDG_DATA_HOME,XDG_CACHE_HOME")
    result = subprocess.run(
        ["/usr/bin/sudo", "-n", "--preserve-env=" + names, "/usr/bin/dpkg", *arguments],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        env=environment, timeout=180, check=False,
    )
    if expect_warning:
        mark(trace, "backup_warning")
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


def check_deb(previous, candidate, scenario, work, environment, fixture, trace=None):
    mark(trace, "previous_manifest")
    old = guard.read_deb_manifest(previous)
    mark(trace, "candidate_manifest")
    new = guard.read_deb_manifest(candidate)
    mark(trace, "initial_installation")
    guard.require(installed_version() is None and not any(
        os.path.lexists(Path("/") / name) for name in (guard.DEB_ROOT, *guard.DEB_EXTRA)
    ), "initial_installation")
    owned = False
    try:
        mark(trace, "previous_install")
        guard.require(dpkg(["--install", str(previous)], environment) == 0, "previous_install")
        owned = True
        mark(trace, "previous_verify")
        guard.require(installed_version() == "1.1.0\ninstall ok installed", "package_identity")
        guard.verify_deb(old)
        fixture.unchanged()
        install = candidate
        if scenario == "failure":
            mark(trace, "candidate_copy")
            install = work / "invalid.deb"
            with candidate.open("rb") as source, install.open("xb") as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
            # Keep the control archive intact and truncate the data archive to exercise dpkg rollback.
            with install.open("r+b") as damaged:
                damaged.truncate(install.stat().st_size - 4096)
        mark(trace, "candidate_install")
        result = dpkg(["--install", str(install)], environment, expect_warning=True, trace=trace)
        if scenario == "upgrade":
            mark(trace, "candidate_verify")
            guard.require(result == 0 and installed_version() == "1.1.1\ninstall ok installed",
                          "upgrade_failed")
            guard.verify_deb(new)
            fixture.unchanged()
            fixture.exercise(Path("/") / guard.DEB_ROOT / "ShadowPlayerEngine",
                             guard.subtree(new, guard.DEB_ROOT)["ShadowPlayerEngine"], 0, trace)
            mark(trace, "candidate_verify")
            guard.verify_deb(new)
        else:
            mark(trace, "refusal_verify")
            guard.require(result != 0 and installed_version() == "1.1.0\ninstall ok installed",
                          "refusal_failed")
            guard.verify_deb(old)
            fixture.unchanged()
    except Exception as error:
        if trace is not None:
            trace.fail(error)
        raise
    finally:
        if owned:
            # Preserve the original failure if verification or removal also fails.
            with cleanup_guard(trace, "cleanup_identity"):
                version = installed_version()
                guard.require(version in ("1.1.0\ninstall ok installed", "1.1.1\ninstall ok installed"),
                              "cleanup_identity")
                mark(trace, "cleanup_verify")
                guard.verify_deb(old if version.startswith("1.1.0") else new)
                mark(trace, "package_remove")
                guard.require(dpkg(["--remove", "shadowplayer"], environment) == 0, "remove_failed")
                mark(trace, "remove_verify")
                fixture.unchanged()
                guard.require(not any(os.path.lexists(Path("/") / name)
                                      for name in (guard.DEB_ROOT, *guard.DEB_EXTRA)), "remove_failed")

# OpenAI-Codex_UpgradeTarAR: bind extraction to this invocation's private directory.
def directory_identity(info):
    return (info.st_dev, info.st_ino, info.st_uid, stat.S_IFMT(info.st_mode),
            stat.S_IMODE(info.st_mode))


def verify_work(work, runner, identity):
    guard.require(guard.real_path(work).parent == guard.real_path(runner)
                  and work.name.startswith("shadowplayer-upgrade-qa-")
                  and identity[2:] == (os.getuid(), stat.S_IFDIR, 0o700)
                  and directory_identity(work.lstat()) == identity, "work_identity")


def extract_previous(previous, work, runner, identity, expected, sha):
    verify_work(work, runner, identity)
    fd = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        guard.require(directory_identity(os.fstat(fd)) == identity, "work_identity")
        verify_work(work, runner, identity)
        guard.extract_tar(previous, fd, expected, sha)
        guard.require(directory_identity(os.fstat(fd)) == identity, "work_identity")
        verify_work(work, runner, identity)
    finally:
        os.close(fd)


def check_tar(previous, candidate, sha, scenario, work, environment, fixture, runner, identity, trace=None):
    mark(trace, "work_identity")
    verify_work(work, runner, identity)
    mark(trace, "previous_manifest")
    with tarfile.open(previous, "r:gz") as archive:
        old = guard.subtree(guard.archive_manifest(archive, "tar"), "ShadowPlayer")
    mark(trace, "candidate_manifest")
    new = guard.read_tar_manifest(candidate, sha)
    mark(trace, "helper_extract")
    guard.require(new.get("upgrade.py", (None,))[0] == "file", "helper_identity")
    with tarfile.open(candidate, "r:gz") as archive:
        member = archive.getmember("ShadowPlayer/upgrade.py")
        guard.require(member.isfile() and member.size == new["upgrade.py"][2]
                      and member.size <= 128 * 1024, "helper_identity")
        source = archive.extractfile(member)
        guard.require(source is not None, "helper_identity")
        helper = work / "upgrade.py"
        with source, helper.open("xb") as output:
            shutil.copyfileobj(source, output)
    mark(trace, "helper_verify")
    with helper.open("rb") as stream:
        guard.require(guard.digest(stream, 128 * 1024) == new["upgrade.py"][2:], "helper_identity")
    target = work / "ShadowPlayer"
    mark(trace, "previous_extract")
    extract_previous(previous, work, runner, identity, old, guard.PINS["tar"][2])
    guard.verify_tree(target, old, os.getuid())
    supplied_sha = "0" * 64 if scenario == "failure" else sha
    mark(trace, "tar_install")
    result = subprocess.run(
        [sys.executable, "-B", str(helper), "--target", str(target), "--previous", str(previous),
         "--candidate", str(candidate), "--sha256", supplied_sha],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        env=environment, timeout=180, check=False,
    )
    if scenario != "failure":
        mark(trace, "backup_warning")
        guard.require(b"Back up your learning data first." in result.stderr, "backup_warning")
    mark(trace, "tar_verify")
    guard.require((result.returncode == 0) == (scenario == "upgrade"), "tar_result")
    guard.verify_tree(target, new if scenario == "upgrade" else old, os.getuid())
    fixture.unchanged()
    if scenario == "upgrade":
        fixture.exercise(target / "ShadowPlayerEngine", new["ShadowPlayerEngine"], os.getuid(), trace)
        mark(trace, "tar_verify")
        guard.verify_tree(target, new, os.getuid())
    mark(trace, "staging_check")
    guard.require({p.name for p in work.iterdir()} <= {"ShadowPlayer", "upgrade.py", "profile-fixtures"},
                  "staging_remains")


class CheckParser(argparse.ArgumentParser):
    def error(self, message):
        # ArgumentParser normally includes the supplied text in its error.
        raise guard.UpgradeError("arguments")


def main(argv=None):
    parser = CheckParser()
    parser.add_argument("--kind", required=True, choices=("deb", "tar"))
    parser.add_argument("--previous", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--scenario", required=True, choices=("upgrade", "cancel", "failure"))
    trace = CheckTrace(None, None)
    try:
        trace.mark("arguments")
        args = parser.parse_args(argv)
        trace = CheckTrace(args.kind, args.scenario)
        trace.mark("hosted")
        runner = require_hosted()
        trace.mark("previous_pin")
        previous = guard.pinned_file(hosted_file(args.previous, runner), args.kind)
        trace.mark("candidate_path")
        candidate = hosted_file(args.candidate, runner)
        trace.mark("candidate_hash")
        sha = candidate_sha(candidate, args.kind)
        trace.mark("temporary")
        temporary = tempfile.TemporaryDirectory(prefix="shadowplayer-upgrade-qa-", dir=runner)
        try:
            work = Path(temporary.name)
            trace.mark("work_identity")
            identity = directory_identity(work.lstat())
            trace.mark("fixture")
            fixture = ProfileFixture(work)
            environment = profile_environment(fixture.home)
            environment.update({key: os.environ[key] for key in
                                ("GITHUB_ACTIONS", "RUNNER_ENVIRONMENT", "GITHUB_REPOSITORY")})
            environment["SHADOWPLAYER_UPGRADE_CONSENT"] = "no" if args.scenario == "cancel" else "yes"
            if args.kind == "deb":
                check_deb(previous, candidate, args.scenario, work, environment, fixture, trace)
            else:
                check_tar(previous, candidate, sha, args.scenario, work, environment, fixture,
                          runner, identity, trace)
            trace.mark("fixture_check")
            fixture.unchanged()
        except Exception as error:
            trace.fail(error)
            raise
        finally:
            with cleanup_guard(trace, "temporary_cleanup"):
                temporary.cleanup()
    except Exception as error:
        trace.fail(error)
        print("LINUX_UPGRADE_QA_FAIL", file=sys.stderr)
        print(trace.detail(), file=sys.stderr)
        return 1
    print(f"LINUX_UPGRADE_QA_OK kind={args.kind} scenario={args.scenario}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

# OpenAI-Codex_UpgradeLinuxAQ
# OpenAI-Codex_UpgradeTarAR
# OpenAI-Codex_ResetReplayAS
# OpenAI-Codex_LinuxCheckAW
