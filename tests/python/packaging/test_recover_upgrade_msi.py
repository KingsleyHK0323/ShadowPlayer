# OpenAI-Codex_SourceCode01, OpenAI-Codex_snapshot111_qa
"""Offline contracts for pinned Windows upgrade recovery."""

import datetime as dt
import hashlib
import importlib.util
import os
import re
from pathlib import Path
import tempfile
import unittest

HELPER = (Path(__file__).resolve().parents[3] / "packaging" / "windows" / "beta" /
          "installer" / "recover_upgrade_msi.py")
SPEC = importlib.util.spec_from_file_location("recover_upgrade_msi", HELPER)
recovery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(recovery)

NOW = dt.datetime(2026, 12, 28, 12, tzinfo=dt.timezone.utc)
CREATED = "2026-12-28T10:30:00Z"
EXPIRES = "2026-12-29T10:30:00Z"
SHA = "a" * 40


def artifact(run_id=900, artifact_id=901, seed=False):
    return {
        "id": recovery.SEED_ARTIFACT if seed else artifact_id,
        "name": recovery.SEED_NAME if seed else recovery.ARCHIVE_NAME,
        "expired": False,
        "created_at": CREATED,
        "expires_at": EXPIRES,
        "size_in_bytes": recovery.SEED_SIZE if seed else 1000,
        "digest": recovery.SEED_DIGEST if seed else "sha256:" + "b" * 64,
        "workflow_run": {
            "id": recovery.SEED_RUN if seed else run_id,
            "repository_id": recovery.REPOSITORY_ID,
            "head_repository_id": recovery.REPOSITORY_ID,
            "head_branch": "Source_Code",
            "head_sha": recovery.SEED_SHA if seed else SHA,
        },
    }


def run_record(run_id, seed=False):
    repo = {"id": recovery.REPOSITORY_ID, "full_name": recovery.REPOSITORY}
    return {
        "id": run_id, "workflow_id": recovery.WORKFLOW_ID, "path": recovery.WORKFLOW_PATH,
        "event": "push", "head_branch": "Source_Code",
        "head_sha": recovery.SEED_SHA if seed else SHA, "status": "completed",
        "conclusion": "success" if seed else "failure", "run_attempt": 1 if seed else 2,
        "repository": dict(repo), "head_repository": dict(repo),
    }


def job_record(run_id, seed=False):
    return {
        "id": 100, "name": recovery.BUILD_JOB, "run_id": run_id,
        "run_attempt": 1 if seed else 2, "head_sha": recovery.SEED_SHA if seed else SHA,
        "status": "completed", "conclusion": "success", "labels": ["windows-2025"],
        "runner_group_name": "GitHub Actions", "runner_id": 42,
        "runner_name": "GitHub Actions 42", "started_at": "2026-12-28T10:00:00Z",
        "completed_at": "2026-12-28T11:00:00Z",
        "steps": [{"name": recovery.SEED_UPLOAD_STEP if seed else recovery.ARCHIVE_UPLOAD_STEP,
                   "status": "completed", "conclusion": "success",
                   "started_at": "2026-12-28T10:20:00Z",
                   "completed_at": "2026-12-28T10:40:00Z"}],
    }


class FakeAPI:
    def __init__(self, archives=()):
        self.archives = list(archives)
        self.seed = artifact(seed=True)
        self.runs = {900: run_record(900), recovery.SEED_RUN: run_record(recovery.SEED_RUN, True)}
        self.jobs = {900: job_record(900), recovery.SEED_RUN: job_record(recovery.SEED_RUN, True)}
        self.calls = []
        self.attempt_runs = {}
        self.attempt_jobs = {}

    def get(self, path):
        self.calls.append(path)
        base = path.split("?")[0]
        if base == recovery.REPO_API + "/actions/artifacts":
            return {"total_count": len(self.archives), "artifacts": self.archives}
        if base == recovery.REPO_API + "/actions/artifacts/" + str(recovery.SEED_ARTIFACT):
            return self.seed
        prefix = recovery.REPO_API + "/actions/runs/"
        if not base.startswith(prefix):
            raise AssertionError("unexpected endpoint")
        parts = base[len(prefix):].split("/")
        run_id = int(parts[0])
        if parts[-1] == "jobs":
            attempt = int(parts[2])
            job = self.attempt_jobs.get((run_id, attempt), self.jobs[run_id])
            return {"total_count": 1, "jobs": [job]}
        if len(parts) == 3 and parts[1] == "attempts":
            return self.attempt_runs.get((run_id, int(parts[2])), self.runs[run_id])
        return self.runs[run_id]


class SelectionTests(unittest.TestCase):
    def test_archive_precedes_seed_and_failed_downstream_is_allowed(self):
        api = FakeAPI([artifact()])
        self.assertEqual(recovery.select_source(api.get, 800, NOW), ("archive", 900, 901))
        self.assertFalse(any(str(recovery.SEED_ARTIFACT) in call for call in api.calls))

    def test_expired_archives_use_pinned_seed(self):
        expired = artifact(700, 701)
        expired["expired"] = True
        api = FakeAPI([expired])
        self.assertEqual(recovery.select_source(api.get, 800, NOW),
                         ("seed", recovery.SEED_RUN, recovery.SEED_ARTIFACT))

    def test_current_run_archive_rejected_even_when_not_newest(self):
        api = FakeAPI([artifact(900, 901), artifact(800, 801)])
        with self.assertRaises(recovery.RecoveryError):
            recovery.select_source(api.get, 800, NOW)

    def test_dispatch_and_original_upload_attempt(self):
        api = FakeAPI([artifact()])
        api.runs[900]["event"] = "workflow_dispatch"
        api.runs[900]["run_attempt"] = 3
        prior = run_record(900)
        prior["event"] = "workflow_dispatch"
        api.attempt_runs[(900, 2)] = prior
        api.attempt_jobs[(900, 3)] = dict(job_record(900), run_attempt=3,
            started_at="2026-12-28T11:10:00Z", completed_at="2026-12-28T11:30:00Z")
        self.assertEqual(recovery.select_source(api.get, 800, NOW), ("archive", 900, 901))
        seed_api = FakeAPI()
        seed_api.runs[recovery.SEED_RUN]["event"] = "workflow_dispatch"
        with self.assertRaises(recovery.RecoveryError):
            recovery.select_source(seed_api.get, 800, NOW)

    def test_upload_step_must_succeed_and_own_artifact(self):
        for change in ({"conclusion": "failure"}, {"name": "other"},
                       {"completed_at": "2026-12-28T10:25:00Z"}):
            with self.subTest(change=change):
                api = FakeAPI([artifact()])
                api.jobs[900]["steps"][0].update(change)
                with self.assertRaises(recovery.RecoveryError):
                    recovery.select_source(api.get, 800, NOW)

    def test_newest_id_is_selected_and_bad_identity_never_falls_back(self):
        bad = artifact(900, 999)
        bad["workflow_run"]["head_repository_id"] = 123
        api = FakeAPI([artifact(), bad])
        with self.assertRaises(recovery.RecoveryError):
            recovery.select_source(api.get, 800, NOW)
        self.assertFalse(any(str(recovery.SEED_ARTIFACT) in call for call in api.calls))

    def test_wrong_or_expired_archive_metadata_fails_closed(self):
        for field, value in (("name", "other"), ("digest", "sha256:bad"),
                             ("size_in_bytes", 0), ("expires_at", CREATED),
                             ("created_at", "invalid"), ("expired", None)):
            with self.subTest(field=field):
                item = artifact()
                item[field] = value
                with self.assertRaises(recovery.RecoveryError):
                    recovery.select_source(FakeAPI([item]).get, 800, NOW)

    def test_producer_identity_and_runner_are_verified(self):
        cases = (
            ("run", "event", "pull_request"), ("run", "status", "in_progress"),
            ("run", "workflow_id", 123), ("run", "path", "other.yml"),
            ("run", "head_branch", "other"), ("run", "head_sha", "c" * 40),
            ("run", "head_repository", {"id": 123, "full_name": "fork/repo"}),
            ("job", "labels", ["windows-2025", "self-hosted"]),
            ("job", "runner_group_name", "other"), ("job", "runner_id", 0),
            ("job", "runner_name", "self-hosted"), ("job", "run_attempt", 1),
            ("job", "conclusion", "failure"), ("job", "completed_at", CREATED.replace("10:30", "10:15")),
        )
        for target, field, value in cases:
            with self.subTest(target=target, field=field):
                api = FakeAPI([artifact()])
                (api.runs[900] if target == "run" else api.jobs[900])[field] = value
                with self.assertRaises(recovery.RecoveryError):
                    recovery.select_source(api.get, 800, NOW)

    def test_seed_pin_and_attempt_are_required(self):
        for field, value in (("id", 12), ("size_in_bytes", 1), ("digest", "sha256:" + "f" * 64),
                             ("name", "other")):
            with self.subTest(field=field):
                api = FakeAPI()
                api.seed[field] = value
                with self.assertRaises(recovery.RecoveryError):
                    recovery.select_source(api.get, 800, NOW)
        api = FakeAPI()
        api.runs[recovery.SEED_RUN]["run_attempt"] = 2
        with self.assertRaises(recovery.RecoveryError):
            recovery.select_source(api.get, 800, NOW)
        with self.assertRaises(recovery.RecoveryError):
            recovery.select_source(FakeAPI().get, recovery.SEED_RUN, NOW)

    def test_listing_rejects_duplicates_and_incomplete_pages(self):
        for data in ({"total_count": 2, "artifacts": [{"id": 1}, {"id": 1}]},
                     {"total_count": 2, "artifacts": [{"id": 1}]},
                     {"total_count": 2001, "artifacts": []}):
            with self.subTest(data=data):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.pages(lambda _: data, "/fixed", "artifacts")

    def test_host_contract_rejects_non_hosted_and_wrong_workflow(self):
        env = {
            "GITHUB_ACTIONS": "true", "RUNNER_OS": "Windows", "RUNNER_ARCH": "X64",
            "RUNNER_ENVIRONMENT": "github-hosted", "GITHUB_REPOSITORY": recovery.REPOSITORY,
            "GITHUB_REPOSITORY_ID": str(recovery.REPOSITORY_ID), "GITHUB_EVENT_NAME": "push",
            "GITHUB_REF": "refs/heads/Source_Code",
            "GITHUB_WORKFLOW_REF": recovery.REPOSITORY + "/" + recovery.WORKFLOW_PATH + "@refs/heads/Source_Code",
            "GITHUB_API_URL": recovery.API_ROOT, "GITHUB_SERVER_URL": "https://github.com",
            "GITHUB_SHA": SHA, "GITHUB_RUN_ATTEMPT": "1", "GITHUB_RUN_ID": "900",
        }
        self.assertEqual(recovery.check_host(env), 900)
        self.assertEqual(recovery.check_host(dict(env, GITHUB_EVENT_NAME="workflow_dispatch")), 900)
        for key, value in (("RUNNER_ENVIRONMENT", "self-hosted"), ("RUNNER_ARCH", "ARM64"),
                           ("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_REPOSITORY_ID", "1"),
                           ("GITHUB_WORKFLOW_REF", "other"), ("GITHUB_RUN_ID", "0")):
            with self.subTest(key=key):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.check_host(dict(env, **{key: value}))


class PublishedPinTests(unittest.TestCase):
    def test_workflow_and_installed_candidate_match_both_legacy_pins(self):
        root = Path(__file__).resolve().parents[3]
        workflow = (root / ".github" / "workflows" / "windows-beta.yml").read_text(encoding="utf-8")
        installed = (root / "packaging" / "windows" / "beta" / "installer" /
                     "Test-InstalledCandidate.ps1").read_text(encoding="utf-8")
        for number, version in (("100", "1.0.0"), ("101", "1.0.1")):
            with self.subTest(version=version):
                size = re.search(r"(?m)^\s*LEGACY_" + number + r"_MSI_BYTES: '(\d+)'\s*$", workflow)
                sha = re.search(r"(?m)^\s*LEGACY_" + number + r"_MSI_SHA256: '([0-9a-f]{64})'\s*$", workflow)
                block = re.search(r"(?ms)^\s*'" + re.escape(version) +
                                  r"' = @\{(.*?)^\s*\}", installed)
                self.assertIsNotNone(size)
                self.assertIsNotNone(sha)
                self.assertIsNotNone(block)
                fields = block.group(1)
                length = re.search(r"(?m)^\s*MsiLength = (\d+)\s*$", fields)
                digest = re.search(r"(?m)^\s*MsiSha256 = '([0-9a-f]{64})'\s*$", fields)
                name = "ShadowPlayer_" + version + "_x64_en-US.msi"
                self.assertIn("MsiName = '" + name + "'", fields)
                self.assertIsNotNone(length)
                self.assertIsNotNone(digest)
                expected = (int(size.group(1)), sha.group(1))
                self.assertEqual(expected, (int(length.group(1)), digest.group(1)))
                self.assertEqual(recovery.LEGACY[name], expected)


    def test_published_110_is_pinned_without_extending_the_recovery_archive(self):
        root = Path(__file__).resolve().parents[3]
        workflow = (root / ".github" / "workflows" / "windows-beta.yml").read_text(encoding="utf-8")
        installer = root / "packaging" / "windows" / "beta" / "installer"
        installed = (installer / "Test-InstalledCandidate.ps1").read_text(encoding="utf-8")
        pins = (installer / "WindowsCandidate.MsiTools.psm1").read_text(encoding="utf-8")
        self.assertEqual(set(recovery.LEGACY), {
            "ShadowPlayer_1.0.0_x64_en-US.msi", "ShadowPlayer_1.0.1_x64_en-US.msi",
        })
        start = installed.index("'1.1.0' = @{")
        baseline = installed[start:installed.index("\n    }", start)]
        pin_start = pins.index("Version = '1.1.0'")
        pin_110 = pins[pin_start:pins.index("\n    }", pin_start)]
        for value in (
            "{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}",
            "ShadowPlayer_1.1.0_x64_en-US.msi", "28753920",
            "a35265928fadafe6c6faaa51b659f4f818dc26e9578479bb89fd9562e38638a9",
        ):
            self.assertIn(value, baseline)
            self.assertIn(value, pin_110)
        self.assertIn("ShadowPlayer.Legacy110.msi", pin_110)
        for kind, size, digest in (
            ("MSI", 28753920, "a35265928fadafe6c6faaa51b659f4f818dc26e9578479bb89fd9562e38638a9"),
            ("SETUP", 28777528, "36d4ef2cc40eefc25857ba4d3e9e766bce9d10028e237127c135195718f9439a"),
        ):
            with self.subTest(kind=kind):
                self.assertIn(str(size), baseline)
                self.assertIn(digest, baseline)
                self.assertIn(f"LEGACY_110_{kind}_BYTES: '{size}'", workflow)
                self.assertIn(f"LEGACY_110_{kind}_SHA256: '{digest}'", workflow)
        self.assertIn("ShadowPlayer_1.1.0_x64-setup.exe", baseline)
        self.assertIn("https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.0/", workflow)
        self.assertIn("959411565", workflow)
        self.assertIn("959411573", workflow)

def pin(data):
    return len(data), hashlib.sha256(data).hexdigest()


def resource(data):
    return len(data).to_bytes(4, "little") + data


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).absolute()
        self.source = self.root / "input"
        self.source.mkdir()
        self.output = self.root / "output"
        self.payloads = {
            "ShadowPlayer_1.0.0_x64_en-US.msi": recovery.OLE_MAGIC + b"first",
            "ShadowPlayer_1.0.1_x64_en-US.msi": recovery.OLE_MAGIC + b"second",
        }
        self.legacy = {name: pin(data) for name, data in self.payloads.items()}
        self.setup = b"not an executable" + b"".join(resource(data) for data in self.payloads.values())
        self.seed_msi = b"synthetic current MSI"
        self.seed_files = {recovery.SETUP_NAME: pin(self.setup), recovery.MSI_NAME: pin(self.seed_msi)}

    def prepare(self, kind):
        return recovery.prepare_source(kind, self.source, self.output, self.root,
                                       self.legacy, self.seed_files)

    def seed_files_on_disk(self):
        (self.source / recovery.SETUP_NAME).write_bytes(self.setup)
        (self.source / recovery.MSI_NAME).write_bytes(self.seed_msi)
        (self.source / "SHA256SUMS.txt").write_bytes(recovery.sums_bytes(self.seed_files))

    def test_archive_exact_members_and_bytes(self):
        for name, data in self.payloads.items():
            (self.source / name).write_bytes(data)
        paths = self.prepare("archive")
        self.assertEqual(paths, tuple(self.output / name for name in self.payloads))
        for path, data in zip(paths, self.payloads.values()):
            self.assertEqual(path.read_bytes(), data)

    def test_seed_uses_pinned_setup_and_exact_sums(self):
        self.seed_files_on_disk()
        paths = self.prepare("seed")
        self.assertEqual([path.read_bytes() for path in paths], list(self.payloads.values()))
        sums = recovery.sums_bytes(self.seed_files).decode("ascii").splitlines()
        self.assertEqual(sums[0], self.seed_files[recovery.MSI_NAME][1] + "  " + recovery.MSI_NAME)
        self.assertEqual(sums[1], self.seed_files[recovery.SETUP_NAME][1] + "  " + recovery.SETUP_NAME)

    def test_extra_member_bad_digest_and_bad_sums_are_rejected_before_output(self):
        self.seed_files_on_disk()
        extra = self.source / "extra"
        extra.write_bytes(b"x")
        with self.assertRaises(recovery.RecoveryError):
            self.prepare("seed")
        extra.unlink()
        sums = self.source / "SHA256SUMS.txt"
        sums.write_bytes(b"invalid")
        with self.assertRaises(recovery.RecoveryError):
            self.prepare("seed")
        sums.write_bytes(recovery.sums_bytes(self.seed_files))
        (self.source / recovery.SETUP_NAME).write_bytes(self.setup[:-1] + b"x")
        with self.assertRaises(recovery.RecoveryError):
            self.prepare("seed")
        self.assertFalse(self.output.exists())

    def test_missing_duplicate_truncated_and_overlapping_resources_fail(self):
        first, second = self.payloads.values()
        invalid = (
            resource(first),
            resource(first) + resource(first) + resource(second),
            resource(first) + resource(second)[:-1],
        )
        for data in invalid:
            with self.subTest(data=data):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.extract_legacy(data, self.legacy)
        inner = recovery.OLE_MAGIC + b"inner"
        outer = recovery.OLE_MAGIC + b"outer" + resource(inner)
        pins = {"outer": pin(outer), "inner": pin(inner)}
        with self.assertRaises(recovery.RecoveryError):
            recovery.extract_legacy(resource(outer), pins)
        wrong = dict(self.legacy)
        name = next(iter(wrong))
        wrong[name] = (wrong[name][0], "0" * 64)
        with self.assertRaises(recovery.RecoveryError):
            recovery.extract_legacy(self.setup, wrong)

    def test_paths_cannot_escape_or_overwrite(self):
        self.seed_files_on_disk()
        for path in (self.source, self.root / ".." / "escape", self.source / "nested"):
            with self.subTest(path=path):
                with self.assertRaises(recovery.RecoveryError):
                    recovery.prepare_source("seed", self.source, path, self.root,
                                            self.legacy, self.seed_files)
        self.output.mkdir()
        with self.assertRaises(recovery.RecoveryError):
            self.prepare("seed")
        with self.assertRaises(recovery.RecoveryError):
            self.prepare("other")

    def test_linked_input_is_rejected(self):
        self.seed_files_on_disk()
        link = self.root / "linked"
        try:
            os.symlink(self.source, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("directory symlink creation unavailable")
        with self.assertRaises(recovery.RecoveryError):
            recovery.prepare_source("seed", link, self.output, self.root, self.legacy, self.seed_files)

    def test_output_values_use_native_absolute_paths(self):
        output_file = self.root / "output-command"
        output_file.write_bytes(b"")
        env = {"RUNNER_TEMP": str(self.root), "GITHUB_OUTPUT": str(output_file)}
        path = self.output / "example.msi"
        recovery.write_outputs(env, {"previous_msi_path": path})
        self.assertEqual(output_file.read_bytes(), ("previous_msi_path=" + str(path) + "\n").encode("utf-8"))
        with self.assertRaises(recovery.RecoveryError):
            recovery.write_outputs(env, {"source_kind": "seed\nforged=value"})


if __name__ == "__main__":
    unittest.main()
