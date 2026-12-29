"""Synthetic checks for the hosted journey verifier. OpenAI-Codex_JourneyHost, OpenAI-Codex_JourneyStat, OpenAI-Codex_InstalledFlow. OpenAI-Codex_JourneyReceiptAG."""
# OpenAI-Codex_windows_journey_audit
# OpenAI-Codex_studio_journey_qa
# OpenAI-Codex_journey_wire_u
# OpenAI-Codex_journey_verifier_r
# OpenAI-Codex_editor_wire_v
# OpenAI-Codex_JourneySignalAK

from contextlib import ExitStack, contextmanager, nullcontext, redirect_stderr
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace
import hashlib
import io

# OpenAI-Codex_JourneyDiagnosis
import os
import sys
import json
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch
import zipfile

if __package__:
    from . import verify_native_journey as journey
else:
    import verify_native_journey as journey


def hosted(system):
    return {
        "GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_ARCH": "X64", "RUNNER_OS": "Windows" if system == "win32" else "Linux",
        "ImageOS": "win25" if system == "win32" else "ubuntu24",
        "GITHUB_REPOSITORY": journey.qa.REPOSITORY, "GITHUB_REF": "refs/heads/Source_Code",
        "GITHUB_EVENT_NAME": "push", "GITHUB_SHA": "a" * 40,
    }


class FakeChild:
    def __init__(self, lines, *, exit_ok=True):
        self.lines = iter(lines)
        self.exit_ok = exit_ok
        self.finished = False
        self.closed = False
        self.deadline = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.closed = True

    def line(self):
        return next(self.lines)

    def finish(self):
        journey.qa.require(self.exit_ok, "process_exit")
        self.finished = True


class FakeEngine(FakeChild):
    def __init__(self, lines, *, stderr_seen=False):
        super().__init__(lines)
        self.requests = []
        self.stderr_seen = stderr_seen

    def send(self, data):
        self.requests.append(json.loads(data))


def profile_response(**changes):
    result = {"reset": False, "accepted": False, "updates": False,
              "lang": 0, "remember": False, "stamp": "a" * 64}
    result.update(changes)
    return json.dumps({"id": 1, "ok": True, "result": result}).encode() + b"\n"


def write_archive(path, version=4, value=1):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("manifest.json", json.dumps({"version": version}))
        archive.writestr("samples.json", json.dumps([value]))


# OpenAI-Codex_JourneyBusTestsAU: Model filesystem and process evidence without a bus.
@contextmanager
def fake_private_bus(*, socket_mode=0o140700):
    class BusPath(PurePosixPath):
        def lstat(self):
            if self == BusPath("/usr/bin/dbus-daemon"):
                return SimpleNamespace(st_uid=0, st_mode=0o100755)
            if self.name == "bus":
                return SimpleNamespace(st_uid=1000, st_mode=socket_mode)
            return SimpleNamespace(st_uid=1000, st_mode=0o40700)

    process = MagicMock()
    process.poll.return_value = None
    process.wait.return_value = 0
    stream = MagicMock()
    with ExitStack() as stack:
        stack.enter_context(patch.object(journey.qa, "regular_path", side_effect=lambda path, **_:
            BusPath("/usr/bin/dbus-daemon") if path == Path("/usr/bin/dbus-daemon") else path))
        stack.enter_context(patch.object(journey, "owned_directory"))
        stack.enter_context(patch.object(journey.os, "getuid", return_value=1000, create=True))
        stack.enter_context(patch.object(journey.os, "O_NOFOLLOW", 0x100, create=True))
        stack.enter_context(patch.object(journey.os.path, "lexists", return_value=False))
        opened = stack.enter_context(patch.object(journey.os, "open", return_value=42))
        stack.enter_context(patch.object(journey.os, "fdopen", return_value=stream))
        start = stack.enter_context(patch.object(journey.subprocess, "Popen", return_value=process))
        yield SimpleNamespace(work=BusPath("/synthetic/work"), process=process,
                              start=start, opened=opened, stream=stream)


class NativeJourneyVerifierTests(unittest.TestCase):
    def test_private_bus_windows_does_not_start_or_mutate(self):
        original = {"SystemRoot": r"C:\Windows"}
        with patch.object(journey.subprocess, "Popen") as start:
            with journey.private_journey_bus(PureWindowsPath(r"C:\synthetic"), original,
                                             "win32", time.monotonic() + 30) as result:
                self.assertEqual(result, original)
                self.assertIsNot(result, original)
            start.assert_not_called()

    def test_private_bus_linux_is_scoped_and_does_not_inherit_host(self):
        original = {"DISPLAY": ":99", "HOME": "/synthetic/home"}
        with fake_private_bus() as fake:
            with journey.private_journey_bus(fake.work, original, "linux", time.monotonic() + 30) as result:
                self.assertEqual(result["DBUS_SESSION_BUS_ADDRESS"],
                                 "unix:path=/synthetic/work/journey-bus/bus")
                self.assertEqual({k: v for k, v in result.items() if k != "DBUS_SESSION_BUS_ADDRESS"}, original)
                self.assertNotIn("DBUS_SESSION_BUS_ADDRESS", original)
                args, kwargs = fake.start.call_args
                self.assertEqual(args[0], ["/usr/bin/dbus-daemon", "--nofork", "--nopidfile",
                    "--nosyslog", "--config-file=/synthetic/work/journey-bus/session.conf"])
                self.assertEqual(kwargs["env"], {"LANG": "C", "LC_ALL": "C"})
                self.assertFalse(kwargs["shell"])
                config = fake.stream.__enter__.return_value.write.call_args.args[0].decode("ascii")
                self.assertIn("<listen>unix:path=/synthetic/work/journey-bus/bus</listen>", config)
                for forbidden in ("<include", "<servicedir", "tcp:", "abstract:"):
                    self.assertNotIn(forbidden, config)
                self.assertTrue(fake.opened.call_args.args[1] & os.O_EXCL)
                self.assertTrue(fake.opened.call_args.args[1] & journey.os.O_NOFOLLOW)
            fake.process.terminate.assert_called_once()
            fake.process.wait.assert_called_once_with(timeout=2)

    def test_private_bus_rejects_host_address_and_unsafe_paths(self):
        with fake_private_bus() as fake:
            for work, env, system in (
                (fake.work, {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/host/bus"}, "linux"),
                (fake.work / "bad&path", {}, "linux"),
                (fake.work, {}, "other"),
            ):
                with self.subTest(system=system, work=work), self.assertRaises(journey.qa.Failure):
                    with journey.private_journey_bus(work, env, system, time.monotonic() + 30):
                        self.fail("An unapproved bus was accepted")
            fake.start.assert_not_called()

    def test_private_bus_start_failure_and_expiry(self):
        with fake_private_bus() as fake:
            fake.start.side_effect = OSError("synthetic")
            with self.assertRaises(journey.qa.Failure) as error:
                with journey.private_journey_bus(fake.work, {}, "linux", time.monotonic() + 30):
                    self.fail("A failed daemon was accepted")
            self.assertEqual(error.exception.code, "journey_bus_start")
        with fake_private_bus() as fake:
            with self.assertRaises(journey.qa.Failure):
                with journey.private_journey_bus(fake.work, {}, "linux", time.monotonic() - 1):
                    self.fail("An expired request was accepted")
            fake.start.assert_not_called()
        with fake_private_bus() as fake:
            with patch.object(journey.time, "monotonic", side_effect=[0, 0, 0, 6]):
                with self.assertRaises(journey.qa.Failure) as error:
                    with journey.private_journey_bus(fake.work, {}, "linux", 10):
                        self.fail("An expired startup was accepted")
            self.assertEqual(error.exception.code, "journey_bus_start")
            fake.process.terminate.assert_called_once()
            fake.process.wait.assert_called_once_with(timeout=2)

    def test_private_bus_invalid_socket_and_exception_reap_daemon(self):
        with fake_private_bus(socket_mode=0o100600) as fake:
            with self.assertRaises(journey.qa.Failure) as error:
                with journey.private_journey_bus(fake.work, {}, "linux", time.monotonic() + 30):
                    self.fail("A non-socket was accepted")
            self.assertEqual(error.exception.code, "journey_bus_socket")
            fake.process.terminate.assert_called_once()
            fake.process.wait.assert_called_once_with(timeout=2)
        with fake_private_bus() as fake:
            fake.process.wait.side_effect = [journey.subprocess.TimeoutExpired("synthetic", 2), 0]
            with self.assertRaisesRegex(RuntimeError, "synthetic"):
                with journey.private_journey_bus(fake.work, {}, "linux", time.monotonic() + 30):
                    raise RuntimeError("synthetic")
            fake.process.terminate.assert_called_once()
            fake.process.kill.assert_called_once()
            self.assertEqual(fake.process.wait.call_count, 2)

    def test_private_bus_never_makes_stderr_acceptable(self):
        for line in (b"Error watching for xdg desktop settings: synthetic\n",
                     b"dbus-daemon[123]: synthetic\n", b"unrecognized synthetic\n"):
            child = FakeEngine([journey.EVIDENCE["teach"] + b"\n", b""], stderr_seen=True)
            child.stderr_category = journey.output_category(line)
            with self.subTest(category=child.stderr_category), self.assertRaises(journey.qa.Failure) as error:
                journey.run_phase(None, "teach", {}, "linux", time.monotonic() + 30, lambda *_: child)
            self.assertEqual(error.exception.code, "journey_output_teach_stderr_" + child.stderr_category)

    def test_only_hosted_source_code_jobs_are_accepted(self):
        for system in ("win32", "linux"):
            self.assertEqual(journey.qa.approved_environment(hosted(system), system, "AMD64"), "a" * 40)
            for key, value in (("RUNNER_ENVIRONMENT", "self-hosted"),
                               ("GITHUB_REPOSITORY", "other/repo"),
                               ("GITHUB_REF", "refs/heads/main"),
                               ("GITHUB_SHA", "A" * 40), ("RUNNER_ARCH", "ARM64")):
                with self.subTest(system=system, key=key), self.assertRaises(journey.qa.Failure):
                    journey.qa.approved_environment(dict(hosted(system), **{key: value}), system, "AMD64")

    def test_installed_target_and_probe_are_exact(self):
        temp = Path(tempfile.gettempdir()).resolve()
        event = temp / "event.json"
        env = dict(hosted("win32"), RUNNER_TEMP=str(temp), GITHUB_EVENT_PATH=str(event), GITHUB_JOB="build")
        target = temp / "ShadowPlayerDist" / "ShadowPlayer_1.1.1_x64" / "ShadowPlayer.exe"
        public = json.dumps({"repository": {"full_name": journey.qa.REPOSITORY, "private": False}}).encode()
        with patch.object(journey.qa, "regular_path", side_effect=lambda path, **_: path), \
                patch.object(journey.qa, "read_small", return_value=public):
            self.assertEqual(journey.approved_target(target, env, "win32", "AMD64"), (temp, "a" * 40))
            for other in (target.parent / "other.exe", target.parent.parent / target.name):
                with self.subTest(other=other), self.assertRaises(journey.qa.Failure):
                    journey.approved_target(other, env, "win32", "AMD64")
            with self.assertRaises(journey.qa.Failure):
                journey.approved_target(target, dict(env, GITHUB_EVENT_PATH=str(temp.parent / "event.json")),
                                        "win32", "AMD64")
            private = json.dumps({"repository": {"full_name": journey.qa.REPOSITORY, "private": True}}).encode()
            with patch.object(journey.qa, "read_small", return_value=private), self.assertRaises(journey.qa.Failure):
                journey.approved_target(target, env, "win32", "AMD64")
            probe = temp / "shadowplayer-journey-probe" / "first_journey.exe"
            probe_env = {"SHADOWPLAYER_JOURNEY_PROBE": str(probe), "SHADOWPLAYER_JOURNEY_SHA256": "a" * 64}
            self.assertEqual(journey.approved_probe(temp, probe_env, "win32"), (probe, "a" * 64))
            for key, value in (("SHADOWPLAYER_JOURNEY_PROBE", str(probe.parent / "other.exe")),
                               ("SHADOWPLAYER_JOURNEY_SHA256", "A" * 64)):
                with self.subTest(key=key), self.assertRaises(journey.qa.Failure):
                    journey.approved_probe(temp, dict(probe_env, **{key: value}), "win32")

    def test_windows_installed_and_staged_jobs_are_separate(self):
        temp = Path(tempfile.gettempdir()).resolve()
        local = temp / "localappdata"
        staged = temp / "ShadowPlayerDist" / "ShadowPlayer_1.1.1_x64" / "ShadowPlayer.exe"
        installed = local / "Programs" / "ShadowPlayer" / "ShadowPlayer.exe"
        event = temp / "event.json"
        public = json.dumps({"repository": {"full_name": journey.qa.REPOSITORY, "private": False}}).encode()
        base = dict(hosted("win32"), RUNNER_TEMP=str(temp), GITHUB_EVENT_PATH=str(event),
                    LOCALAPPDATA=str(local))
        with patch.object(journey.qa, "regular_path", side_effect=lambda path, **_: path), \
                patch.object(journey.qa, "read_small", return_value=public):
            build = dict(base, GITHUB_JOB="build")
            self.assertEqual(journey.approved_target(staged, build, "win32", "AMD64"), (temp, "a" * 40))
            with self.assertRaises(journey.qa.Failure):
                journey.approved_target(installed, build, "win32", "AMD64")
            for kind in ("msi", "exe"):
                fresh = dict(base, GITHUB_JOB="installed-fresh", CANDIDATE_KIND=kind, CANDIDATE_SCENARIO="fresh")
                self.assertEqual(journey.approved_target(installed, fresh, "win32", "AMD64"), (temp, "a" * 40))
                for target in (staged, installed.parent / "other.exe", local / "ShadowPlayer.exe"):
                    with self.subTest(kind=kind, target=target), self.assertRaises(journey.qa.Failure):
                        journey.approved_target(target, fresh, "win32", "AMD64")
                for key, value in (("GITHUB_JOB", "installed-candidate"), ("CANDIDATE_KIND", "zip"),
                                   ("CANDIDATE_SCENARIO", "upgrade"), ("GITHUB_EVENT_NAME", "workflow_dispatch"),
                                   ("LOCALAPPDATA", "")):
                    with self.subTest(kind=kind, key=key), self.assertRaises(journey.qa.Failure):
                        journey.approved_target(installed, dict(fresh, **{key: value}), "win32", "AMD64")

    def test_journey_child_environment_excludes_hosted_and_upgrade_fields(self):
        env = {"SystemRoot": r"C:\Windows", "WINDIR": r"C:\Windows", "PATH": "untrusted",
               "GITHUB_JOB": "installed-fresh", "GITHUB_SHA": "a" * 40,
               "CANDIDATE_KIND": "exe", "UPGRADE_BASELINE_MODE": "archive",
               "SHADOWPLAYER_JOURNEY_PROBE": "hosted", "SHADOWPLAYER_JOURNEY_SHA256": "a" * 64}
        home = PureWindowsPath(r"C:\synthetic-home")
        with patch.object(journey, "owned_directory"):
            child = journey.child_environment(env, home, "win32")
        self.assertEqual(child["HOME"], str(home))
        self.assertEqual(child["LOCALAPPDATA"], str(home / "localappdata"))
        self.assertEqual(child["SystemRoot"], r"C:\Windows")
        self.assertEqual(child["PATH"], r"C:\Windows\System32;C:\Windows")
        self.assertEqual(child["HOMEDRIVE"], "C:")
        self.assertEqual(child["HOMEPATH"], r"\synthetic-home")
        for key in ("GITHUB_JOB", "GITHUB_SHA", "CANDIDATE_KIND", "UPGRADE_BASELINE_MODE",
                    "SHADOWPLAYER_JOURNEY_PROBE", "SHADOWPLAYER_JOURNEY_SHA256"):
            self.assertNotIn(key, child)

    # OpenAI-Codex_JourneyEnvAL: Only fixed phase and exception categories may escape.
    def test_unexpected_diagnostics_are_fixed_and_preserve_known_failures(self):
        cases = (
            (OSError("private"), "io"), (PermissionError("private"), "access"),
            (FileNotFoundError("private"), "missing"), (BlockingIOError("private"), "busy"),
            (TimeoutError("private"), "timeout"), (KeyError("private"), "lookup"),
            (IndexError("private"), "lookup"), (TypeError("private"), "type"),
            (ValueError("private"), "value"), (AttributeError("private"), "attribute"),
            (UnicodeError("private"), "encoding"), (NameError("private"), "name"),
            (UnboundLocalError("private"), "name"), (RuntimeError("private"), "other"),
        )
        for phase in journey.DIAGNOSTIC_PHASES:
            for error, category in cases:
                with self.subTest(phase=phase, category=category):
                    with self.assertRaises(journey.qa.Failure) as failure:
                        with journey.diagnostic_phase(phase):
                            raise error
                    self.assertEqual(failure.exception.code, f"verification_{phase}_{category}")
                    self.assertTrue(failure.exception.__suppress_context__)
                    self.assertNotIn("private", failure.exception.code)
        self.assertEqual(journey.unexpected_code("private", ValueError("private")),
                         "verification_unknown_value")
        known = journey.qa.Failure("journey_child_video_reload")
        with self.assertRaises(journey.qa.Failure) as failure:
            with journey.diagnostic_phase("video"):
                raise known
        self.assertIs(failure.exception, known)

    def test_unexpected_boundaries_and_main_do_not_disclose(self):
        for module, prepare, verify, entry, phases in (
            (journey.media, "prepare_media", "verify_media", journey.verify_hosted_media,
             ("video_prepare", "video", "video_verify")),
            (journey.editor, "prepare_editor", "verify_editor", journey.verify_hosted_editor,
             ("editor_prepare", "editor", "editor_verify")),
        ):
            for index, phase in enumerate(phases):
                with self.subTest(phase=phase):
                    error = ValueError("private-path")
                    with patch.object(module, prepare, return_value=object()) as prep, \
                         patch.object(journey, "run_phase") as run, \
                         patch.object(module, verify) as check:
                        (prep, run, check)[index].side_effect = error
                        args = (None, None, None, {}, {}, "linux", 0, None) if module is journey.media else (
                            None, {}, "linux", 0, None)
                        with self.assertRaises(journey.qa.Failure) as failure:
                            entry(*args)
                        self.assertEqual(failure.exception.code, f"verification_{phase}_value")
        for error, expected in ((ValueError("private"), "verification_unknown_value"),
                                (journey.qa.Failure("copy_mismatch"), "copy_mismatch")):
            output = io.StringIO()
            with patch.object(journey, "verify", side_effect=error), redirect_stderr(output):
                self.assertEqual(journey.main(["--executable", "private"]), 1)
            self.assertEqual(output.getvalue(), "NATIVE_JOURNEY_FAIL:" + expected + "\n")

    # OpenAI-Codex_JourneyEnvAL: Close failures never replace existing fixed failures.
    def test_journey_finish_close_errors_are_fixed(self):
        for error in (BrokenPipeError("private"), ValueError("private")):
            def close():
                raise error

            child = journey.JourneyChild.__new__(journey.JourneyChild)
            child.process = SimpleNamespace(stdin=SimpleNamespace(close=close))
            with self.assertRaises(journey.qa.Failure) as failure:
                child.finish()
            self.assertEqual(failure.exception.code, "process_io")
            self.assertTrue(failure.exception.__suppress_context__)
        known_close = journey.qa.Failure("process_output")

        def close_known():
            raise known_close

        child = journey.JourneyChild.__new__(journey.JourneyChild)
        child.process = SimpleNamespace(stdin=SimpleNamespace(close=close_known))
        with self.assertRaises(journey.qa.Failure) as failure:
            child.finish()
        self.assertIs(failure.exception, known_close)
        known = journey.qa.Failure("process_timeout_or_output")
        child = journey.JourneyChild.__new__(journey.JourneyChild)
        child.process = SimpleNamespace(stdin=SimpleNamespace(close=lambda: None), poll=lambda: None)

        def remaining():
            raise known

        child.remaining = remaining
        with self.assertRaises(journey.qa.Failure) as failure:
            child.finish()
        self.assertIs(failure.exception, known)

    def test_engine_profile_preflight_only_checks_and_stops(self):
        stop = b'{"id":2,"ok":true,"result":{}}\n'
        child = FakeEngine([profile_response(), stop, b""])
        journey.verify_engine_profile(None, {}, "win32", time.monotonic() + 30, lambda *_: child)
        self.assertEqual(child.requests, [
            {"id": 1, "op": "profile_check", "params": {}},
            {"id": 2, "op": "stop", "params": {}},
        ])
        self.assertTrue(child.finished)
        self.assertTrue(child.closed)

    def test_engine_profile_preflight_rejects_unverified_state(self):
        for line, code in (
            (profile_response(accepted=True), "profile_engine_state"),
            (profile_response(remember=True), "profile_engine_state"),
            (profile_response(lang=False), "profile_engine_state"),
            (profile_response(stamp="private"), "profile_engine_state"),
            (b'{"id":1,"ok":false,"error":"delegate_error"}\n', "profile_engine_delegate"),
            (b'{"id":1,"ok":true,"result":{},"result":{}}\n', "profile_engine_response"),
            (b"", "profile_engine_response"),
        ):
            child = FakeEngine([line])
            with self.subTest(code=code), self.assertRaises(journey.qa.Failure) as failure:
                journey.verify_engine_profile(None, {}, "win32", time.monotonic() + 30, lambda *_: child)
            self.assertEqual(failure.exception.code, code)
            self.assertEqual(len(child.requests), 1)
            self.assertTrue(child.closed)

    def test_engine_profile_preflight_rejects_extra_output(self):
        stop = b'{"id":2,"ok":true,"result":{}}\n'
        for lines, stderr in (([profile_response(), stop, b"extra\n"], False),
                              ([profile_response(), stop, b""], True)):
            child = FakeEngine(lines, stderr_seen=stderr)
            with self.assertRaises(journey.qa.Failure) as failure:
                journey.verify_engine_profile(None, {}, "win32", time.monotonic() + 30, lambda *_: child)
            self.assertEqual(failure.exception.code, "profile_engine_output")

    def test_linux_install_requires_exact_run_and_attempt(self):
        temp = Path(tempfile.gettempdir()).resolve()
        env = dict(hosted("linux"), RUNNER_TEMP=str(temp), GITHUB_EVENT_PATH=str(temp / "event.json"),
                   GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="2")
        public = json.dumps({"repository": {"full_name": journey.qa.REPOSITORY, "private": False}}).encode()
        installed = Path("/opt/shadowplayer/ShadowPlayer")
        staged = temp / "shadowplayer-linux-tar-install-123-2" / journey.qa.INSTALL_FOLDER / "ShadowPlayer"
        with patch.object(journey.qa, "regular_path", side_effect=lambda path, **_: path), \
                patch.object(journey.qa, "read_small", return_value=public):
            for target in (installed, staged):
                self.assertEqual(journey.approved_target(target, env, "linux", "x86_64"), (temp, "a" * 40))
            for target in (staged.parent.parent / "ShadowPlayer",
                           temp / "shadowplayer-linux-tar-install-123-1" / journey.qa.INSTALL_FOLDER / "ShadowPlayer",
                           temp / "other" / journey.qa.INSTALL_FOLDER / "ShadowPlayer"):
                with self.subTest(target=target), self.assertRaises(journey.qa.Failure):
                    journey.approved_target(target, env, "linux", "x86_64")
            for value in ("", "0", "01", "../123"):
                for key in ("GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT"):
                    with self.subTest(key=key, value=value), self.assertRaises(journey.qa.Failure):
                        journey.approved_target(installed, dict(env, **{key: value}), "linux", "x86_64")

    def test_probe_requires_single_link_and_matching_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory).resolve()
            folder = temp / "shadowplayer-journey-probe"
            folder.mkdir()
            probe = folder / "first_journey"
            probe.write_bytes(b"synthetic probe")
            digest = hashlib.sha256(probe.read_bytes()).hexdigest()
            env = {"SHADOWPLAYER_JOURNEY_PROBE": str(probe), "SHADOWPLAYER_JOURNEY_SHA256": digest}
            self.assertEqual(journey.approved_probe(temp, env, "linux"), (probe, digest))
            journey.verify_probe(probe, digest, time.monotonic() + 30)
            with self.assertRaises(journey.qa.Failure):
                journey.verify_probe(probe, "a" * 64, time.monotonic() + 30)
            os.link(probe, temp / "linked")
            with self.assertRaises(journey.qa.Failure):
                journey.approved_probe(temp, env, "linux")

    def test_real_project_loader_requires_observed_keyboard_rows(self):
        source = str(Path(journey.__file__).resolve().parents[3] / "src" / "python")
        with patch.object(sys, "path", [source, *sys.path]):
            from shadowplayer_worker.learning.learning_package import (
                aggregate_source_categories, prepare_package_preview,
            )
            from shadowplayer_worker.learning.play_style import PlayStyle

            def project_bytes(actions, sources):
                policy = PlayStyle()
                for index, action in enumerate(actions):
                    policy.record(index / 10, float(index - 6), float(index + 10), action)
                self.assertTrue(policy.train())
                return prepare_package_preview(
                    policy, source_category=aggregate_source_categories(sources),
                    consent_scope="this_local_export_only", sample_sources=sources,
                ).data

            sources = ["manual_keyboard"] * 12
            actions = [-1, 1] * 6
            journey.validate_project(project_bytes(actions, sources))
            for bad_actions, bad_sources in (
                ([0, 1] * 6, sources),
                ([-1.0, 1.0] * 6, sources),
                (actions, ["manual_pointer"] + sources[1:]),
                (actions, ["unknown"] + sources[1:]),
            ):
                with self.subTest(actions=bad_actions, sources=bad_sources), self.assertRaises(journey.qa.Failure):
                    journey.validate_project(project_bytes(bad_actions, bad_sources))
            with self.assertRaises(ValueError):
                journey.validate_project(b"not a ZIP")

    def test_phase_requires_exact_evidence_and_successful_exit(self):
        expected = journey.EVIDENCE["teach"]
        for lines, exit_ok, success in (
            ([expected + b"\n", b""], True, True),
            ([expected + b"\r\n", b""], True, True),
            ([b"wrong\n", b""], True, False),
            ([expected + b"\n", b"extra\n"], True, False),
            ([expected + b"\n", b""], False, False),
        ):
            child = FakeChild(lines, exit_ok=exit_ok)
            factory = lambda *_: child
            with self.subTest(lines=lines, exit_ok=exit_ok):
                if success:
                    journey.run_phase(None, "teach", {}, "linux", time.monotonic() + 30, factory)
                    self.assertTrue(child.finished)
                else:
                    with self.assertRaises(journey.qa.Failure):
                        journey.run_phase(None, "teach", {}, "linux", time.monotonic() + 30, factory)
                self.assertTrue(child.closed)

    def test_phase_diagnostics_are_bounded_and_distinct(self):
        expected = journey.EVIDENCE["teach"]
        for lines, code in (([b""], "journey_no_output"),
                            ([b"wrong\n"], "journey_wrong_line"),
                            ([expected + b"\n", b"extra\n"], "journey_output_teach_stdout_other")):
            child = FakeChild(lines)
            with self.subTest(code=code), self.assertRaises(journey.qa.Failure) as failure:
                journey.run_phase(None, "teach", {}, "linux", time.monotonic() + 30, lambda *_: child)
            self.assertEqual(failure.exception.code, code)
            self.assertTrue(child.closed)

        child = FakeChild([b""], exit_ok=False)
        child.failure_code = "readiness_single"
        with self.assertRaises(journey.qa.Failure) as failure:
            journey.run_phase(None, "teach", {}, "linux", time.monotonic() + 30, lambda *_: child)
        self.assertEqual(failure.exception.code, "journey_child_readiness_single")
        child = FakeChild([b""], exit_ok=False)
        child.failure_code = "private_path"
        with self.assertRaises(journey.qa.Failure) as failure:
            journey.run_phase(None, "teach", {}, "linux", time.monotonic() + 30, lambda *_: child)
        self.assertEqual(failure.exception.code, "journey_no_output")

    def test_output_diagnostics_are_fixed_and_never_accept_extra_streams(self):
        samples = (
            (b"Binding loop detected private-widget/private-path\n", "slint_binding"),
            (b"Fontconfig warning: private-path\n", "fontconfig"),
            (b"error: XDG_RUNTIME_DIR private-path\n", "xdg_runtime"),
            (b"X11 connection private-path\n", "x11"),
            (b"thread 'main' panicked at private-path\n", "panic"),
            (b"private-path Binding loop detected\n", "other"),
        )
        for line, category in samples:
            self.assertEqual(journey.output_category(line), category)
            details = journey.read_journey_stderr_detail(io.BytesIO(line))
            self.assertEqual(details, (None, True, False, category))
            self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(line + line)),
                             (None, True, False, category))
            for phase in journey.EVIDENCE:
                for stream in ("stdout", "stderr"):
                    failure = journey.output_failure(phase, stream, category)
                    self.assertEqual(failure.code, f"journey_output_{phase}_{stream}_{category}")
                    self.assertNotIn("private", failure.code)
                child = FakeChild([journey.EVIDENCE[phase] + b"\n", line])
                with self.assertRaises(journey.qa.Failure) as failure:
                    journey.run_phase(None, phase, {}, "linux", time.monotonic() + 30, lambda *_: child)
                self.assertEqual(failure.exception.code, f"journey_output_{phase}_stdout_{category}")
                child = FakeEngine([journey.EVIDENCE[phase] + b"\n", b""], stderr_seen=True)
                child.stderr_category = category
                with self.assertRaises(journey.qa.Failure) as failure:
                    journey.run_phase(None, phase, {}, "linux", time.monotonic() + 30, lambda *_: child)
                self.assertEqual(failure.exception.code, f"journey_output_{phase}_stderr_{category}")
        self.assertEqual(journey.output_failure("private", "stdout", "other").code, "journey_extra_output")
        self.assertEqual(journey.output_failure("teach", "private", "other").code, "journey_extra_output")
        self.assertEqual(journey.output_failure("teach", "stdout", "private").code, "journey_extra_output")
        self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(b"x" * 65537)),
                         (None, True, True, "other"))

    # OpenAI-Codex_JourneySignalAK: Classify only line prefixes, never stream content.
    def test_multiline_output_categories_remain_bounded_and_rejected(self):
        samples = (
            (b"Xlib: private\n", "x11"),
            (b"xkbcommon: private\n", "xkb"),
            (b"libEGL warning: private\n", "graphics"),
            (b"MESA: private\n", "graphics"),
            (b"libGL error: private\n", "graphics"),
            (b"Gtk-WARNING **: private\n", "gtk"),
            (b"Gtk-WARNING: private\n", "gtk"),
            (b"Fontconfig error: private\n", "fontconfig"),
            (b"Fontconfig warning: private\n", "fontconfig"),
            (b"thread 'main' panicked at private\n", "panic"),
        )
        for line, category in samples:
            with self.subTest(category=category):
                self.assertEqual(journey.output_category(line), category)
                for data in (line + line, b"unknown\n" + line + b"continuation\n",
                             line + b"continuation\n"):
                    self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(data)),
                                     (None, True, False, category))
                self.assertNotIn("private", journey.output_failure("teach", "stderr", category).code)
        for data in (b"Xlib: private\nxkbcommon: private\nXlib: private\n",
                     b"Fontconfig warning: private\nFontconfig error: private\nMESA: private\n"):
            self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(data)),
                             (None, True, False, "mixed"))
        for data in (b"private Xlib: text\n", b"Gtk-WARNINGfake\n", b"Fontconfig warning\n",
                     b"x" * 129 + b"Xlib: private\n", b"prefix MESA: private\n"):
            self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(data)),
                             (None, True, False, "other"))
        known = b"SHADOWPLAYER_JOURNEY_FAILED readiness_single\n"
        self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(known + samples[0][0])),
                         (None, True, False, "x11"))
        self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(samples[0][0] + b"x" * 65537)),
                         (None, True, True, "other"))
    # OpenAI-Codex_JourneyEnvAL: Native hints never make stderr acceptable.
    def test_native_diagnostics_are_bounded_and_do_not_authorize_output(self):
        samples = (
            (b"Slint winit backend: a window was hidden,", "slint_window"),
            (b"Slint: long callback/instantiation chain detected", "slint_callback"),
            (b"Error rendering SVG:", "slint_svg"),
            (b"Error adjusting the surface transparency:", "slint_surface"),
            (b"dbus-daemon[123]:", "dbus"),
            (b"dconf-WARNING **:", "dconf"),
            (b"(first_journey:123): dconf-WARNING **:", "dconf"),
            (b"Error watching for xdg desktop settings:", "slint_settings"),
            (b"slint winit: unrecognized renderer", "slint_renderer"),
            (b"Could not load rendering backend", "slint_renderer"),
            (b"Slint: Binding loop detected for property", "slint_binding"),
            (b"Failed to connect to bus:", "dbus"),
            (b"Error connecting to D-Bus:", "dbus"),
            (b"AT-SPI:", "accessibility"),
            (b"accesskit:", "accessibility"),
            (b"Warning: locale not supported by C library", "locale"),
            (b"XOpenIM() failed", "xim"),
            (b"Warning: X locale modifiers not supported", "xim"),
            (b"Xlib:", "x11"),
            (b"xkbcommon:", "xkb"),
            (b"libEGL error:", "graphics"),
            (b"MESA-LOADER:", "graphics"),
            (b"qt.qpa.xcb:", "qt"),
            (b"QXcbConnection:", "qt"),
            (b"first_journey: error while loading shared libraries:", "loader"),
            (b"(first_journey:123): Gtk-WARNING **:", "gtk"),
            (b"(first_journey:123): GLib-GIO-CRITICAL **:", "glib"),
        )
        for prefix, category in samples:
            with self.subTest(category=category):
                line = prefix + b" private-path secret\n"
                self.assertEqual(journey.output_category(line), category)
                self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(line + line)),
                                 (None, True, False, category))
                self.assertNotIn("private", journey.output_failure("teach", "stderr", category).code)
                child = FakeEngine([journey.EVIDENCE["teach"] + b"\n", b""], stderr_seen=True)
                child.stderr_category = category
                with self.assertRaises(journey.qa.Failure) as failure:
                    journey.run_phase(None, "teach", {}, "linux", time.monotonic() + 30, lambda *_: child)
                self.assertEqual(failure.exception.code, f"journey_output_teach_stderr_{category}")
                self.assertEqual(journey.output_category(b"unrecognized " + line), "other")
        for line in (b"dbus-daemon[private]: secret", b"dbus-daemon[12345678901]: secret",
                     b"(other:123): dconf-WARNING **: secret",
                     b"Slint: long callback/instantiation chain detectedX secret",
                     b"(first_journey:12345678901): Gtk-WARNING **: private",
                     b"(other:123): Gtk-WARNING **: private",
                     b"x" * 129 + b": error while loading shared libraries: private",
                     b"slint winit: unrecognized rendererX private"):
            self.assertEqual(journey.output_category(line), "other")
        self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(
            b"Slint winit backend: a window was hidden\nXOpenIM() failed\n")),
            (None, True, False, "mixed"))

    def test_output_prefixes_do_not_override_exact_evidence_or_failure_lines(self):
        known = b"SHADOWPLAYER_JOURNEY_FAILED readiness_single\n"
        self.assertEqual(journey.read_journey_stderr_detail(io.BytesIO(known)),
                         ("readiness_single", True, False, "other"))
        for data in (known + known, known + b"Fontconfig error: private\n",
                     b"private " + known, known[:-1], known[:-1] + b" private\n"):
            code, seen, overflow, _ = journey.read_journey_stderr_detail(io.BytesIO(data))
            self.assertIsNone(code)
            self.assertTrue(seen)
            self.assertFalse(overflow)
        for line in (b"Fontconfig warning: private\n", b"SHADOWPLAYER_JOURNEY_TEACH_OK private\n"):
            child = FakeChild([line])
            with self.assertRaises(journey.qa.Failure) as failure:
                journey.run_phase(None, "teach", {}, "linux", time.monotonic() + 30, lambda *_: child)
            self.assertEqual(failure.exception.code, "journey_wrong_line")

    # OpenAI-Codex_JourneyCodesAV: preserve exact bounded failure envelopes for both modes.
    def test_imitate_failure_codes_are_fixed_and_never_echo_extra_output(self):
        codes = (
            "imitation_feedback", "teach_pending",
            "imitate_paused", "imitate_stopped", "imitate_stopped_conflict",
            "imitate_stopped_insufficient", "imitate_stopped_supported",
            "replay_imitate_paused", "replay_imitate_stopped", "replay_imitate_stopped_conflict",
            "replay_imitate_stopped_insufficient", "replay_imitate_stopped_supported",
        )
        for code in codes:
            line = b"SHADOWPLAYER_JOURNEY_FAILED " + code.encode("ascii")
            for ending in (b"\n", b"\r\n"):
                with self.subTest(code=code, ending=ending):
                    parsed, seen, overflow = journey.read_journey_stderr(io.BytesIO(line + ending))
                    self.assertEqual((parsed, seen, overflow), (code, True, False))
                    child = FakeChild([b""], exit_ok=False)
                    child.failure_code = parsed
                    with self.assertRaises(journey.qa.Failure) as failure:
                        journey.run_phase(None, "replay", {}, "linux", time.monotonic() + 30, lambda *_: child)
                    self.assertEqual(failure.exception.code, "journey_child_" + code)
                    self.assertTrue(child.closed)
            for data in (line + b" private\n", line + b"\n" + line + b"\n",
                         b"prefix " + line + b"\n", line + b"_unknown\n"):
                with self.subTest(code=code, malformed=data):
                    self.assertEqual(journey.read_journey_stderr(io.BytesIO(data)), (None, True, False))
        for code in ("imitate_unknown", "replay_imitate_unknown", "private"):
            line = b"SHADOWPLAYER_JOURNEY_FAILED " + code.encode("ascii") + b"\n"
            parsed, seen, overflow = journey.read_journey_stderr(io.BytesIO(line))
            self.assertEqual((parsed, seen, overflow), (None, True, False))
            child = FakeChild([b""], exit_ok=False)
            child.failure_code = parsed
            with self.assertRaises(journey.qa.Failure) as failure:
                journey.run_phase(None, "replay", {}, "linux", time.monotonic() + 30, lambda *_: child)
            self.assertEqual(failure.exception.code, "journey_no_output")
            self.assertTrue(child.closed)


    def test_stderr_accepts_only_one_exact_fixed_code(self):
        known = b"SHADOWPLAYER_JOURNEY_FAILED readiness_single"
        self.assertEqual(journey.read_journey_stderr(io.BytesIO(known + b"\r\n")),
                         ("readiness_single", True, False))
        for data in (known + b" private\n", known + b"\n" + known + b"\n",
                     b"x" * 129 + known + b"\n", b"SHADOWPLAYER_JOURNEY_FAILED private\n"):
            self.assertEqual(journey.read_journey_stderr(io.BytesIO(data)), (None, True, False))
        self.assertEqual(journey.read_journey_stderr(io.BytesIO(b"x" * 65537)),
                         (None, True, True))

    def test_expired_budget_never_starts_a_child(self):
        def forbidden(*_):
            self.fail("child must not start")

        with self.assertRaises(journey.qa.Failure):
            journey.run_phase(None, "replay", {}, "linux", time.monotonic() - 1, forbidden)

        child = FakeChild([])
        def timeout():
            raise journey.qa.Failure("process_timeout_or_output")
        child.line = timeout
        with self.assertRaises(journey.qa.Failure):
            journey.run_phase(None, "replay", {}, "linux", time.monotonic() + 300, lambda *_: child)
        self.assertTrue(child.closed)
        self.assertFalse(child.finished)
        self.assertLessEqual(child.deadline, time.monotonic() + journey.PHASE_SECONDS)

    def test_links_must_resolve_inside_the_captured_tree(self):
        journey.validate_links({"dir": ("dir",), "dir/file": ("file", 1, "x"),
                                "link": ("link", "dir/file")})
        for entries in (
            {"link": ("link", "../outside")},
            {"link": ("link", "/outside")},
            {"link": ("link", "missing")},
            {"a": ("link", "b"), "b": ("link", "a")},
            {"file": ("file", 1, "x"), "link": ("link", "file/child")},
        ):
            with self.subTest(entries=entries), self.assertRaises(journey.qa.Failure):
                journey.validate_links(entries)

    def test_archive_must_be_valid_and_unchanged_after_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "journey.zip"
            write_archive(path)
            validator = lambda data: self.assertTrue(data.startswith(b"PK"))
            original = journey.archive_digest(path, validator)
            self.assertEqual(original, hashlib.sha256(path.read_bytes()).hexdigest())
            journey.require_archive_unchanged(path, original, validator)
            write_archive(path, value=2)
            with self.assertRaises(journey.qa.Failure):
                journey.require_archive_unchanged(path, original, validator)
            write_archive(path, version=9)
            with self.assertRaises(journey.qa.Failure):
                journey.archive_digest(path, validator)

    def test_tree_copy_is_exclusive_and_matches_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, copy = root / "internal", root / "copy"
            source.mkdir()
            (source / "sub").mkdir()
            (source / "sub" / "data").write_bytes(b"\x00\xffsynthetic")
            deadline = time.monotonic() + 30
            expected = journey.tree_manifest(source, deadline)
            self.assertEqual(journey.tree_manifest(source, deadline, copy), expected)
            self.assertEqual(journey.tree_manifest(copy, deadline), expected)
            with self.assertRaises(FileExistsError):
                journey.tree_manifest(source, deadline, copy)


    def test_tree_uses_path_stat_when_direntry_omits_link_count(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            file = root / "data"
            file.write_bytes(b"synthetic")
            calls = []

            class WindowsEntry:
                name = file.name
                path = str(file)

                def stat(self, *, follow_symlinks):
                    calls.append(follow_symlinks)
                    return SimpleNamespace(st_nlink=0)

            listing = nullcontext(iter([WindowsEntry()]))
            with patch.object(journey.os, "scandir", return_value=listing):
                result = journey.tree_manifest(root, time.monotonic() + 30)
            self.assertEqual(calls, [])
            self.assertEqual(result["data"], ("file", 9, hashlib.sha256(b"synthetic").hexdigest()))

    def test_tree_rejects_hard_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, link = root / "source", root / "link"
            source.write_bytes(b"synthetic")
            os.link(source, link)
            self.assertGreater(source.stat().st_nlink, 1)
            with self.assertRaises(journey.qa.Failure):
                journey.tree_manifest(root, time.monotonic() + 30)

    def test_tree_rejects_replacement_before_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            source, destination = root / "source", root / "copy"
            source.mkdir()
            file, replacement = source / "data", root / "replacement"
            file.write_bytes(b"original")
            replacement.write_bytes(b"replaced")
            copy_or_hash = journey.file_copy_or_hash

            def replace_before_copy(path, deadline, target=None, *, expected=None):
                replacement.replace(path)
                return copy_or_hash(path, deadline, target, expected=expected)

            with patch.object(journey, "file_copy_or_hash", side_effect=replace_before_copy), \
                    self.assertRaises(journey.qa.Failure):
                journey.tree_manifest(source, time.monotonic() + 30, destination)
            self.assertFalse((destination / "data").exists())

    def test_windows_profile_preflight_is_scoped_and_propagates_failure(self):
        env, home, deadline = {"HOME": "synthetic"}, Path("synthetic-home"), 123.0
        with patch.object(journey, "verify_windows_profile") as probe:
            journey.verify_hosted_windows_profile("linux", env, home, deadline)
            probe.assert_not_called()
            journey.verify_hosted_windows_profile("win32", env, home, deadline)
            probe.assert_called_once_with(env, home, deadline)
        with patch.object(journey, "verify_windows_profile", side_effect=journey.qa.Failure("windows_profile_test")):
            with self.assertRaises(journey.qa.Failure) as error:
                journey.verify_hosted_windows_profile("win32", env, home, deadline)
            self.assertEqual(error.exception.code, "windows_profile_test")

    def test_windows_profile_folders_are_owned_and_exclusive(self):
        home = PureWindowsPath(r"C:\synthetic-home")
        created = []

        def create(path, system):
            self.assertEqual(system, "win32")
            if path in created:
                raise journey.qa.Failure("sandbox_owner")
            created.append(path)

        with patch.object(journey, "owned_directory", side_effect=create):
            child = journey.child_environment({"SystemRoot": r"C:\Windows"}, home, "win32")
            self.assertEqual(child["LOCALAPPDATA"], str(home / "localappdata"))
            self.assertEqual(child["APPDATA"], str(home / "appdata"))
            self.assertIn(home / "appdata" / "Local", created)
            self.assertIn(home / "appdata" / "Roaming", created)
            with self.assertRaises(journey.qa.Failure):
                journey.child_environment({"SystemRoot": r"C:\Windows"}, home, "win32")

    # OpenAI-Codex_JourneyEnvAL: Only Linux receives the fixed UTF-8 locale.
    def test_child_locale_is_fixed_only_for_linux(self):
        home = Path("synthetic-home")
        env = {"DISPLAY": ":99", "LANG": "host", "LC_ALL": "host",
               "DBUS_SESSION_BUS_ADDRESS": "private", "QT_ACCESSIBILITY": "1",
               "XMODIFIERS": "private", "SystemRoot": r"C:\Windows"}
        with patch.object(journey, "owned_directory"):
            linux = journey.child_environment(env, home, "linux")
            windows = journey.child_environment(env, PureWindowsPath(r"C:\synthetic-home"), "win32")
        self.assertEqual((linux["LANG"], linux["LC_ALL"]), ("C.UTF-8", "C.UTF-8"))
        for key in ("LANG", "LC_ALL", "DBUS_SESSION_BUS_ADDRESS", "QT_ACCESSIBILITY", "XMODIFIERS"):
            self.assertNotIn(key, windows)
        for key in ("DBUS_SESSION_BUS_ADDRESS", "QT_ACCESSIBILITY", "XMODIFIERS"):
            self.assertNotIn(key, linux)

    def test_linux_profile_folders_are_unchanged(self):
        home = Path("synthetic-home")
        with patch.object(journey, "owned_directory") as create:
            child = journey.child_environment({"DISPLAY": ":99"}, home, "linux")
        self.assertEqual(child["LOCALAPPDATA"], str(home / "localappdata"))
        self.assertEqual([call.args[0] for call in create.call_args_list],
                         [home, *(home / name for name in
                                  ("tmp", "appdata", "localappdata", "config", "cache", "data", "state", "runtime"))])

    def test_owned_directory_refuses_existing_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory).resolve() / "synthetic"
            journey.owned_directory(target, "linux")
            with self.assertRaises(FileExistsError):
                journey.owned_directory(target, "linux")

    # OpenAI-Codex_JourneyOrderAI: Use genuine project bytes while replacing only the probe.
    def test_studio_order_preserves_the_replayed_archive(self):
        source = str(Path(journey.__file__).resolve().parents[3] / "src" / "python")
        with patch.object(sys, "path", [source, *sys.path]):
            from shadowplayer_worker.learning.learning_package import (
                aggregate_source_categories, prepare_package_preview,
            )
            from shadowplayer_worker.learning.play_style import PlayStyle

        def project(shift):
            policy = PlayStyle()
            for index in range(12):
                policy.record(index / 10, float(index - 6 + shift), float(index + 10),
                              (-1, 1)[index % 2])
            self.assertTrue(policy.train())
            sources = ["manual_keyboard"] * 12
            return prepare_package_preview(
                policy, source_category=aggregate_source_categories(sources),
                consent_scope="this_local_export_only", sample_sources=sources,
            ).data

        original, changed = project(0), project(1)
        self.assertNotEqual(original, changed)
        journey.validate_project(original)
        journey.validate_project(changed)
        child_env = {"HOME": "synthetic"}
        probe = Path("synthetic-probe")
        check_archive = journey.require_archive_unchanged

        for case in ("success", "missing_before", "changed_before", "studio_exists",
                     "missing_after", "changed_after", "probe_failed", "verify_failed"):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                home = Path(directory).resolve()
                archive = home / "journey.zip"
                archive.write_bytes(original)
                digest = journey.archive_digest(archive)
                if case == "missing_before":
                    archive.rename(home / "moved.zip")
                elif case == "changed_before":
                    archive.write_bytes(changed)
                elif case == "studio_exists":
                    (home / "studio").mkdir()
                events = []
                deadline = time.monotonic() + 30

                def check(path, expected):
                    events.append("archive")
                    self.assertEqual((path, expected), (archive, digest))
                    return check_archive(path, expected)

                def phase(actual_probe, name, env, system, limit):
                    events.append("probe")
                    self.assertEqual((actual_probe, name, env, system, limit),
                                     (probe, "studio", journey.studio_environment(child_env, "linux"),
                                      "linux", deadline))
                    self.assertFalse(os.path.lexists(home / "studio"))
                    if case == "probe_failed":
                        raise journey.qa.Failure("process_exit")
                    if case == "missing_after":
                        archive.rename(home / "moved.zip")
                    elif case == "changed_after":
                        archive.write_bytes(changed)
                    (home / "studio").mkdir()

                def verify(actual_home, limit):
                    events.append("studio")
                    self.assertEqual((actual_home, limit), (home, deadline))
                    self.assertTrue((home / "studio").is_dir())
                    if case == "verify_failed":
                        raise journey.qa.Failure("studio_authority")

                with patch.object(journey, "require_archive_unchanged", side_effect=check), \
                        patch.object(journey, "run_phase", side_effect=phase) as run, \
                        patch.object(journey, "verify_studio", side_effect=verify) as verify_studio:
                    if case == "success":
                        journey.verify_hosted_studio(home, child_env, "linux", deadline, probe, digest)
                        self.assertEqual(events, ["archive", "probe", "archive", "studio"])
                    else:
                        with self.assertRaises((journey.qa.Failure, OSError)):
                            journey.verify_hosted_studio(home, child_env, "linux", deadline, probe, digest)
                        expected = {
                            "missing_before": ["archive"], "changed_before": ["archive"],
                            "studio_exists": ["archive"], "missing_after": ["archive", "probe", "archive"],
                            "changed_after": ["archive", "probe", "archive"],
                            "probe_failed": ["archive", "probe"],
                            "verify_failed": ["archive", "probe", "archive", "studio"],
                        }
                        self.assertEqual(events, expected[case])
                    self.assertLessEqual(run.call_count, 1)
                    self.assertLessEqual(verify_studio.call_count, 1)

    def test_studio_phase_requires_exact_evidence_and_exit_without_retry(self):
        expected = b"SHADOWPLAYER_JOURNEY_STUDIO_OK"
        self.assertEqual(journey.EVIDENCE["studio"], expected)
        for lines, exit_ok, stderr_seen, success in (
            ([expected + b"\n", b""], True, False, True),
            ([expected + b"\r\n", b""], True, False, True),
            ([b""], True, False, False),
            ([b"SHADOWPLAYER_JOURNEY_REPLAY_OK\n"], True, False, False),
            ([expected + b"\n", b"extra\n"], True, False, False),
            ([expected + b"\n", b""], False, False, False),
            ([expected + b"\n", b""], True, True, False),
        ):
            child = FakeChild(lines, exit_ok=exit_ok)
            child.stderr_seen = stderr_seen
            calls = []

            def factory(*args):
                calls.append(args)
                return child

            with self.subTest(lines=lines, exit_ok=exit_ok, stderr_seen=stderr_seen):
                if success:
                    journey.run_phase(None, "studio", {}, "linux", time.monotonic() + 30, factory)
                    self.assertTrue(child.finished)
                else:
                    with self.assertRaises(journey.qa.Failure):
                        journey.run_phase(None, "studio", {}, "linux", time.monotonic() + 30, factory)
                self.assertTrue(child.closed)
                self.assertEqual(len(calls), 1)
        with self.assertRaises(journey.qa.Failure):
            journey.run_phase(None, "studio", {}, "linux", time.monotonic() - 1,
                              lambda *_: self.fail("expired probe must not start"))
        timed_out = FakeChild([])

        def timeout():
            raise journey.qa.Failure("process_timeout_or_output")

        timed_out.line = timeout
        with self.assertRaises(journey.qa.Failure):
            journey.run_phase(None, "studio", {}, "linux", time.monotonic() + 30, lambda *_: timed_out)
        self.assertTrue(timed_out.closed)
        self.assertFalse(timed_out.finished)

    def test_video_phase_requires_exact_evidence_and_exit(self):
        expected = b"SHADOWPLAYER_JOURNEY_VIDEO_OK"
        self.assertEqual(journey.EVIDENCE["video"], expected)
        for lines, exit_ok, stderr_seen, success in (
            ([expected + b"\n", b""], True, False, True),
            ([expected + b"\r\n", b""], True, False, True),
            ([b"SHADOWPLAYER_JOURNEY_STUDIO_OK\n"], True, False, False),
            ([expected + b"\n", b"extra\n"], True, False, False),
            ([expected + b"\n", b""], False, False, False),
            ([expected + b"\n", b""], True, True, False),
        ):
            child = FakeChild(lines, exit_ok=exit_ok)
            child.stderr_seen = stderr_seen
            calls = []

            def factory(*args):
                calls.append(args)
                return child

            with self.subTest(lines=lines, exit_ok=exit_ok, stderr_seen=stderr_seen):
                if success:
                    journey.run_phase(None, "video", {}, "linux", time.monotonic() + 30, factory)
                else:
                    with self.assertRaises(journey.qa.Failure):
                        journey.run_phase(None, "video", {}, "linux", time.monotonic() + 30, factory)
                self.assertTrue(child.closed)
                self.assertEqual(len(calls), 1)
        with self.assertRaises(journey.qa.Failure):
            journey.run_phase(None, "video", {}, "linux", time.monotonic() - 1,
                              lambda *_: self.fail("expired video must not start"))

    # OpenAI-Codex_CacheWireAP: Cache failures must remain exact, isolated lines.
    def test_video_cache_failure_codes_are_exact(self):
        codes = ("video_cache_preview", "video_cache_select", "video_cache_review",
                 "video_cache_cancel", "video_cache_reopen", "video_cache_confirmed")
        for code in codes:
            self.assertIn(code, journey.JOURNEY_FAILURES)
            for ending in (b"\n", b"\r\n"):
                line = b"SHADOWPLAYER_JOURNEY_FAILED " + code.encode("ascii") + ending
                with self.subTest(code=code, ending=ending):
                    self.assertEqual(journey.read_journey_stderr(io.BytesIO(line)), (code, True, False))
                    for invalid in (line + line, line + b"private\n",
                                    line.rstrip(b"\r\n") + b" private\n",
                                    b"prefix " + line, line.rstrip(b"\r\n")):
                        self.assertEqual(journey.read_journey_stderr(io.BytesIO(invalid)), (None, True, False))
        for invalid in (b"SHADOWPLAYER_JOURNEY_FAILED video_cache_unknown\n",
                        b"SHADOWPLAYER_JOURNEY_FAILED video_cache_preview_1\n"):
            self.assertEqual(journey.read_journey_stderr(io.BytesIO(invalid)), (None, True, False))
    # OpenAI-Codex_VideoJourneyAK: Keep each navigation failure distinct and exact.
    def test_video_reload_diagnostics_are_exact_and_bounded(self):
        codes = (
                 "video_reload_authorized", "video_reload_error", "video_reload_page",
                 "video_reload_preview", "video_reload_running", "video_reload_select_authorized",
                 "video_reload_select_error", "video_reload_select_page", "video_reload_select_preview",
                 "video_reload_select_running", "video_return_authorized", "video_return_error",
                 "video_return_page", "video_return_preview", "video_return_running",
                 "video_export_draft", "video_export_draft_timeout", "video_export_wait",
                 "video_export_wait_timeout", "video_reload_authority", "video_reload_busy_timeout",
                 "video_reload_clip", "video_reload_clips", "video_reload_fixture",
                 "video_reload_game", "video_reload_game_timeout", "video_reload_mask",
                 "video_reload_observations", "video_reload_select", "video_reload_select_authority",
                 "video_reload_select_busy_timeout", "video_reload_select_clip", "video_reload_select_game",
                 "video_reload_select_mask", "video_reload_select_observations", "video_reload_select_timeout",
                 "video_reload_tab_timeout", "video_reload_verify_timeout", "video_reload_wait",
                 "video_return", "video_return_authority", "video_return_dirty",
                 "video_return_game", "video_return_knowledge", "video_return_timeout",
        )
        for code in codes:
            self.assertIn(code, journey.JOURNEY_FAILURES)
            for ending in (b"\n", b"\r\n"):
                line = b"SHADOWPLAYER_JOURNEY_FAILED " + code.encode("ascii") + ending
                with self.subTest(code=code, ending=ending):
                    self.assertEqual(journey.read_journey_stderr(io.BytesIO(line)), (code, True, False))
                    for invalid in (line + line, line + b"private\n",
                                    line.rstrip(b"\r\n") + b" private\n"):
                        self.assertEqual(journey.read_journey_stderr(io.BytesIO(invalid)), (None, True, False))
    # OpenAI-Codex_JourneyDiagnosticsAG: include the export failure in the exact-line checks.
    def test_video_failure_codes_are_exact_and_warning_safe(self):
        codes = ("video_environment", "video_tools", "video_fixture", "video_profile", "video_root",
                 "video_game", "video_entry", "video_select", "video_clip", "video_mask",
                 "video_scope", "video_analyze", "video_export", "video_reload", "video_exit")
        for code in codes:
            for ending in (b"\n", b"\r\n"):
                line = b"SHADOWPLAYER_JOURNEY_FAILED " + code.encode("ascii") + ending
                with self.subTest(code=code, ending=ending):
                    self.assertEqual(journey.read_journey_stderr(io.BytesIO(line)), (code, True, False))
                    self.assertEqual(journey.read_journey_stderr(io.BytesIO(line + b"warning\n")),
                                     (None, True, False))
        unknown = b"SHADOWPLAYER_JOURNEY_FAILED video_unknown\n"
        self.assertEqual(journey.read_journey_stderr(io.BytesIO(unknown)), (None, True, False))

    def test_video_preparation_phase_and_verification_are_ordered(self):
        executable, bundle, home, probe = (Path("/synthetic") / name for name in
                                           ("app", "bundle", "home", "probe"))
        child_env, env = {"HOME": "synthetic", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/synthetic/bus"}, {"GITHUB_WORKSPACE": "synthetic"}
        deadline = time.monotonic() + 30
        evidence = object()
        calls = []

        def prepare(*args):
            calls.append("prepare")
            media_env = {"HOME": "synthetic"}
            self.assertEqual(args, (executable, bundle, home, media_env, env, "linux", deadline, journey))
            return evidence

        def phase(*args):
            calls.append("phase")
            self.assertEqual(args, (probe, "video", journey.studio_environment(child_env, "linux"),
                                    "linux", deadline))

        def verify(*args):
            calls.append("verify")
            self.assertEqual(args, (home, evidence, deadline, journey))

        with patch.object(journey.media, "prepare_media", side_effect=prepare), \
                patch.object(journey, "run_phase", side_effect=phase), \
                patch.object(journey.media, "verify_media", side_effect=verify):
            self.assertIs(journey.verify_hosted_media(executable, bundle, home, child_env, env, "linux", deadline, probe), evidence)
        self.assertEqual(child_env, {"HOME": "synthetic", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/synthetic/bus"})
        self.assertEqual(calls, ["prepare", "phase", "verify"])

        with patch.object(journey.media, "prepare_media", return_value=evidence), \
                patch.object(journey, "run_phase", side_effect=journey.qa.Failure("journey_timeout")), \
                patch.object(journey.media, "verify_media") as verify_media:
            with self.assertRaises(journey.qa.Failure):
                journey.verify_hosted_media(executable, bundle, home, child_env, env, "linux", deadline, probe)
            verify_media.assert_not_called()

    # OpenAI-Codex_ColdWireAN: Check the cold hook and its failure boundary.
    def test_hosted_cold_preserves_original_and_budget(self):
        bundle, home = Path("synthetic/bundle"), Path("synthetic/home")
        evidence, engine_hash = object(), (7, "b" * 64)
        environment = {"HOME": "synthetic"}
        deadline = time.monotonic() + 30
        original = {"game": "original"}
        with patch.object(journey, "tree_manifest", side_effect=[original, original]) as manifest, \
                patch.object(journey.cold, "verify_cold_video") as cold, \
                patch.object(journey.media, "verify_media") as media:
            journey.verify_hosted_cold(bundle, home, environment, "linux", deadline, evidence, engine_hash)
            self.assertEqual(manifest.call_count, 2)
            manifest.assert_called_with(home / "studio", deadline)
            cold.assert_called_once_with(bundle=bundle, home=home, environment=environment, system="linux",
                                         deadline=deadline, journey=journey, evidence=evidence,
                                         engine_hash=engine_hash)
            media.assert_called_once_with(home, evidence, deadline, journey)
        with patch.object(journey, "tree_manifest", side_effect=[original, {"game": "changed"}]), \
                patch.object(journey.cold, "verify_cold_video"), \
                patch.object(journey.media, "verify_media") as media:
            with self.assertRaisesRegex(journey.qa.Failure, "cold_video_original_changed"):
                journey.verify_hosted_cold(bundle, home, environment, "linux", deadline, evidence, engine_hash)
            media.assert_not_called()
        with patch.object(journey, "tree_manifest", return_value=original), \
                patch.object(journey.cold, "verify_cold_video", side_effect=journey.qa.Failure("cold_video_failure")), \
                patch.object(journey.media, "verify_media") as media:
            with self.assertRaisesRegex(journey.qa.Failure, "cold_video_failure"):
                journey.verify_hosted_cold(bundle, home, environment, "linux", deadline, evidence, engine_hash)
            media.assert_not_called()

    def test_hosted_cold_expiry_and_redaction(self):
        args = (Path("synthetic/bundle"), Path("synthetic/home"), {}, "linux")
        with patch.object(journey, "tree_manifest") as manifest, \
                patch.object(journey.cold, "verify_cold_video") as cold:
            with self.assertRaises(journey.qa.Failure) as failure:
                journey.verify_hosted_cold(*args, time.monotonic() - 1, object(), (1, "b" * 64))
            self.assertEqual(failure.exception.code, "journey_timeout")
            manifest.assert_not_called()
            cold.assert_not_called()
        with patch.object(journey, "tree_manifest", side_effect=OSError("private-path")):
            with self.assertRaises(journey.qa.Failure) as failure:
                with journey.diagnostic_phase("video_cold"):
                    journey.verify_hosted_cold(*args, time.monotonic() + 30, object(), (1, "b" * 64))
            self.assertEqual(failure.exception.code, "verification_video_cold_io")

    def test_hosted_cold_runs_between_verified_video_and_editor(self):
        events = []
        evidence = object()
        receipt = (7, "b" * 64)
        with ExitStack() as stack:
            def stub(obj, name, **kwargs):
                return stack.enter_context(patch.object(obj, name, **kwargs))

            stub(journey, "approved_target", return_value=(Path("synthetic"), "a" * 40))
            stub(journey.qa, "installation_files", return_value=Path("synthetic/engine"))
            stub(journey, "approved_probe", return_value=(Path("synthetic/probe"), "b" * 64))
            stub(journey, "verify_probe")
            stub(journey, "file_copy_or_hash", return_value=receipt)
            stub(journey.tempfile, "mkdtemp", return_value="synthetic/shadowplayer-journey-test")
            stub(journey, "owned_directory")
            stub(journey, "tree_manifest", return_value={})
            base_env = {"HOME": "synthetic"}
            gui_env = dict(base_env, DBUS_SESSION_BUS_ADDRESS="unix:path=/synthetic/bus")
            stub(journey, "child_environment", return_value=base_env)
            bus = stub(journey, "private_journey_bus", return_value=nullcontext(gui_env))
            stub(journey, "archive_digest", return_value="c" * 64)
            stub(journey, "require_archive_unchanged")
            stub(journey, "verify_hosted_windows_profile")
            stub(journey, "verify_engine_profile")
            stub(journey.os.path, "lexists", return_value=False)
            def phase(probe, name, child_env, *args):
                self.assertEqual(child_env, gui_env)
                events.append(name)

            stub(journey, "run_phase", side_effect=phase)
            def studio(home, child_env, *args):
                self.assertEqual(child_env, gui_env)
                events.append("studio")

            stub(journey, "verify_hosted_studio", side_effect=studio)

            def video(*args):
                self.assertEqual(args[3], gui_env)
                events.append("video")
                return evidence

            stub(journey, "verify_hosted_media", side_effect=video)
            cold = stub(journey, "verify_hosted_cold", side_effect=lambda *args: events.append("cold"))
            def edit(home, child_env, *args):
                self.assertEqual(child_env, gui_env)
                events.append("editor")

            editor = stub(journey, "verify_hosted_editor", side_effect=edit)
            journey.verify(Path("synthetic/app"))
            self.assertEqual(events, ["teach", "replay", "studio", "video", "cold", "editor"])
            bus.assert_called_once()
            self.assertEqual(bus.call_args.args[1], base_env)
            self.assertNotIn("DBUS_SESSION_BUS_ADDRESS", base_env)
            self.assertIs(cold.call_args.args[-2], evidence)
            self.assertEqual(cold.call_args.args[-1], receipt)
            events.clear()
            editor.reset_mock()
            cold.side_effect = journey.qa.Failure("cold_video_failure")
            with self.assertRaisesRegex(journey.qa.Failure, "cold_video_failure"):
                journey.verify(Path("synthetic/app"))
            self.assertEqual(events, ["teach", "replay", "studio", "video"])
            editor.assert_not_called()

    def test_studio_environment_is_scoped_to_the_probe(self):
        original = {"HOME": "synthetic", "SHADOWPLAYER_JOURNEY": "1"}
        for system, os_name in (("win32", "Windows"), ("linux", "Linux")):
            child = journey.studio_environment(original, system)
            self.assertEqual(child, dict(original, GITHUB_ACTIONS="true",
                                         RUNNER_ENVIRONMENT="github-hosted", RUNNER_OS=os_name))
            self.assertNotIn("GITHUB_ACTIONS", original)
            self.assertNotIn("GITHUB_TOKEN", child)
        with self.assertRaises(journey.qa.Failure):
            journey.studio_environment(original, "other")

    def test_studio_persisted_manual_data_and_rejects_extra_files(self):
        source = str(Path(journey.__file__).resolve().parents[3] / "src" / "python")
        with patch.object(sys, "path", [source, *sys.path]):
            from shadowplayer_worker.workspace.game_bindings import BindingLibrary, GameBindings
            from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
            from shadowplayer_worker.workspace.learning_store_v2 import LearningStore
            from shadowplayer_worker.workspace.studio_repository import StudioRepository

            with tempfile.TemporaryDirectory() as directory:
                home = Path(directory).resolve()
                root = home / "studio"
                deadline = time.monotonic() + 60
                with self.assertRaises((FileNotFoundError, journey.qa.Failure)):
                    journey.verify_studio(home, deadline)
                self.assertFalse(root.exists())
                root.mkdir()
                repository = StudioRepository(root, registered_roots=(root,))
                game_id = "123456781234423482341234567890ab"
                manual = GameKnowledge(game_id)
                empty = {
                    "schema": "shadowplayer-knowledge-domain/1", "game_id": game_id,
                    "manual": manual.to_dict(), "catalogue": GameKnowledge(game_id).to_dict(),
                    "bindings": json.loads(BindingLibrary((GameBindings(game_id),)).to_json()),
                    "steps": [{"number": 1, "action": "create-game", "section": 0, "subject": game_id}],
                }
                # Match the public journey: atomic creation at revision one, then one save.
                self.assertEqual(repository.create_game_with_knowledge("Journey synthetic game", game_id, empty),
                                 game_id)
                record_id = "b" * 32
                self.assertTrue(manual.create_record(record_id, {"name": "Journey manual entry"}, confirmed=True))
                full = dict(empty, manual=manual.to_dict(), steps=empty["steps"] + [
                    {"number": 2, "action": "save", "section": 0, "subject": record_id},
                ])
                self.assertEqual(repository.write(game_id, "knowledge", 1, full, "knowledge:save"), 2)
                before = journey.tree_manifest(root, deadline)
                journey.verify_studio(home, deadline)
                self.assertEqual(journey.tree_manifest(root, deadline), before)
                for revision, changed in (
                    (True, full), (1, full), (2, dict(full, game_id="c" * 32)),
                    (2, dict(full, steps=[full["steps"][0]])),
                    (2, dict(full, steps=[dict(full["steps"][0], number=True), full["steps"][1]])),
                    (2, dict(full, steps=list(reversed(full["steps"])))),
                    (2, dict(full, steps=[full["steps"][0], dict(full["steps"][1], subject="c" * 32)])),
                    (2, empty),
                ):
                    with self.subTest(revision=revision, changed=changed), self.assertRaises(journey.qa.Failure):
                        journey.validate_studio_domain(game_id, revision, changed, GameKnowledge)
                folder = root / ".shadowplayer-studio" / game_id
                primary = folder / "learning.spdb"
                primary_bytes = primary.read_bytes()
                receipt_path = folder / ".retention-v1.json"
                receipt_bytes = receipt_path.read_bytes()
                receipt = json.loads(receipt_bytes)

                def encode_receipt(value):
                    return (json.dumps(value, sort_keys=True, separators=(",", ":"),
                                       ensure_ascii=True) + "\n").encode("ascii")

                self.assertEqual(receipt_bytes, encode_receipt(receipt))
                self.assertEqual(receipt["state"], "committed")
                self.assertIsNone(receipt["retired"])
                self.assertIsNone(receipt["v2"])
                current_path = folder / receipt["current"]["name"]
                current_bytes = current_path.read_bytes()
                for changes in (
                    {"game_id": "c" * 32}, {"state": "prepared"}, {"published_sha256": "0" * 64},
                    {"retired": receipt["current"]}, {"v2": receipt["current"]}, {"current": None},
                    {"current": dict(receipt["current"], inode="1" if receipt["current"]["inode"] != "1" else "2")},
                ):
                    with self.subTest(changes=changes):
                        receipt_path.write_bytes(encode_receipt(dict(receipt, **changes)))
                        try:
                            with self.assertRaises(journey.qa.Failure):
                                journey.verify_studio(home, deadline)
                        finally:
                            receipt_path.write_bytes(receipt_bytes)

                current_path.write_bytes(b"corrupt")
                try:
                    with self.assertRaises(journey.qa.Failure):
                        journey.verify_studio(home, deadline)
                finally:
                    current_path.write_bytes(current_bytes)

                # A matching digest cannot authorize another game's recovery.
                other = LearningStore.create("c" * 32)
                try:
                    other.add("session", {"role": "studio-game", "name": "Journey synthetic game"})
                    other_bytes = other.to_bytes()
                finally:
                    other.close()
                current_path.write_bytes(other_bytes)
                changed = dict(receipt, current=dict(receipt["current"], sha256=hashlib.sha256(other_bytes).hexdigest()))
                receipt_path.write_bytes(encode_receipt(changed))
                try:
                    with self.assertRaises(journey.qa.Failure) as error:
                        journey.verify_studio(home, deadline)
                    self.assertEqual(error.exception.code, "studio_authority")
                finally:
                    current_path.write_bytes(current_bytes)
                    receipt_path.write_bytes(receipt_bytes)

                extra = folder / (".backup-" + "a" * 32 + ".spdb")
                extra.write_bytes(b"legacy")
                try:
                    with self.assertRaises(journey.qa.Failure) as error:
                        journey.verify_studio(home, deadline)
                    self.assertEqual(error.exception.code, "studio_tree")
                    self.assertEqual(extra.read_bytes(), b"legacy")
                finally:
                    extra.unlink()
                journey.verify_studio(home, deadline)

                # A valid store with unexpected video data must also be rejected.
                altered = LearningStore.from_bytes(primary_bytes, game_id)
                try:
                    self.assertEqual(altered.write_document("video", 0, {"synthetic": True}, "video:test"), 1)
                    altered_bytes = altered.to_bytes()
                finally:
                    altered.close()
                primary.write_bytes(altered_bytes)
                receipt_path.write_bytes(encode_receipt(dict(receipt, published_sha256=hashlib.sha256(altered_bytes).hexdigest())))
                try:
                    with self.assertRaises(journey.qa.Failure) as error:
                        journey.verify_studio(home, deadline)
                    self.assertEqual(error.exception.code, "studio_authority")
                finally:
                    primary.write_bytes(primary_bytes)
                    receipt_path.write_bytes(receipt_bytes)

                unexpected = root / "clip.mp4"
                unexpected.write_bytes(b"synthetic")
                try:
                    with self.assertRaises(journey.qa.Failure) as error:
                        journey.verify_studio(home, deadline)
                    self.assertEqual(error.exception.code, "studio_tree")
                    self.assertEqual(unexpected.read_bytes(), b"synthetic")
                finally:
                    unexpected.unlink()

                # A genuine third revision has two retained snapshots. It is
                # valid for the repository but is outside this exact journey.
                self.assertTrue(manual.edit_record(record_id, {"name": "Changed entry"},
                                                   expected_version=1, confirmed=True))
                third = dict(full, manual=manual.to_dict(), steps=full["steps"] + [
                    {"number": 3, "action": "save", "section": 0, "subject": record_id},
                ])
                self.assertEqual(repository.write(game_id, "knowledge", 2, third, "knowledge:save"), 3)
                newer = json.loads(receipt_path.read_bytes())
                self.assertEqual(newer["state"], "committed")
                self.assertIsNone(newer["v2"])
                self.assertEqual((folder / newer["current"]["name"]).read_bytes(), primary_bytes)
                self.assertEqual((folder / newer["retired"]["name"]).read_bytes(), current_bytes)
                for key in ("current", "retired"):
                    ref = newer[key]
                    path = folder / ref["name"]
                    info = path.stat()
                    self.assertEqual((str(info.st_dev), str(info.st_ino), hashlib.sha256(path.read_bytes()).hexdigest()),
                                     (ref["device"], ref["inode"], ref["sha256"]))
                with self.assertRaises(journey.qa.Failure) as error:
                    journey.verify_studio(home, deadline)
                self.assertEqual(error.exception.code, "studio_tree")

    def test_editor_phase_requires_exact_evidence_and_exit(self):
        expected = b"SHADOWPLAYER_JOURNEY_EDITOR_OK"
        self.assertEqual(journey.EVIDENCE["editor"], expected)
        for lines, exit_ok, stderr_seen, success in (
            ([expected + b"\n", b""], True, False, True),
            ([expected + b"\r\n", b""], True, False, True),
            ([b""], True, False, False),
            ([b"SHADOWPLAYER_JOURNEY_VIDEO_OK\n"], True, False, False),
            ([expected + b"\n", b"extra\n"], True, False, False),
            ([expected + b"\n", b""], False, False, False),
            ([expected + b"\n", b""], True, True, False),
        ):
            child = FakeChild(lines, exit_ok=exit_ok)
            child.stderr_seen = stderr_seen
            calls = []

            def factory(*args):
                calls.append(args)
                return child

            with self.subTest(lines=lines, exit_ok=exit_ok, stderr_seen=stderr_seen):
                if success:
                    journey.run_phase(None, "editor", {}, "linux", time.monotonic() + 30, factory)
                else:
                    with self.assertRaises(journey.qa.Failure):
                        journey.run_phase(None, "editor", {}, "linux", time.monotonic() + 30, factory)
                self.assertTrue(child.closed)
                self.assertEqual(len(calls), 1)
        with self.assertRaises(journey.qa.Failure):
            journey.run_phase(None, "editor", {}, "linux", time.monotonic() - 30,
                              lambda *_: self.fail("expired editor must not start"))

    def test_editor_failure_codes_are_exact(self):
        codes = ("editor_environment", "editor_exists", "editor_fixture", "editor_path",
                 "editor_bytes", "editor_changed", "editor_tree", "editor_backup",
                 "editor_replace", "editor_timeout", "editor_state", "editor_navigation",
                 "editor_cancel", "editor_save", "editor_reload")
        for code in codes:
            for ending in (b"\n", b"\r\n"):
                line = b"SHADOWPLAYER_JOURNEY_FAILED " + code.encode("ascii") + ending
                with self.subTest(code=code, ending=ending):
                    self.assertEqual(journey.read_journey_stderr(io.BytesIO(line)), (code, True, False))
                    self.assertEqual(journey.read_journey_stderr(io.BytesIO(line + b"warning\n")),
                                     (None, True, False))
        self.assertEqual(journey.read_journey_stderr(io.BytesIO(
            b"SHADOWPLAYER_JOURNEY_FAILED editor_unknown\n")), (None, True, False))

    def test_editor_fixture_preserves_bom_and_mixed_endings(self):
        original = journey.editor._target_bytes(False)
        edited = journey.editor._target_bytes(True)
        self.assertTrue(original.startswith(b"\xef\xbb\xbf"))
        lines = original[3:].splitlines(keepends=True)
        self.assertEqual(len(lines), 121)
        for i, line in enumerate(lines):
            ending = (b"\r\n", b"\n", b"\r")[i % 3]
            self.assertTrue(line.endswith(ending))
        self.assertEqual(original.count(b"\r\n"), 41)
        expected = original.replace("繁中000".encode(), "已改000".encode(), 1)
        expected = expected.replace("繁中080".encode(), "已改080".encode(), 1)
        self.assertEqual(edited, expected)

    def test_editor_preparation_phase_and_verification_are_ordered(self):
        home, probe = Path("/synthetic/home"), Path("/synthetic/probe")
        child_env = {"HOME": "synthetic"}
        deadline, evidence = time.monotonic() + 30, object()
        calls = []

        def prepare(*args):
            calls.append("prepare")
            self.assertEqual(args, (home, deadline, journey))
            return evidence

        def phase(*args):
            calls.append("phase")
            self.assertEqual(args, (probe, "editor", journey.studio_environment(child_env, "linux"),
                                    "linux", deadline))

        def verify(*args):
            calls.append("verify")
            self.assertEqual(args, (home, evidence, deadline, journey))

        with patch.object(journey.editor, "prepare_editor", side_effect=prepare), \
                patch.object(journey, "run_phase", side_effect=phase), \
                patch.object(journey.editor, "verify_editor", side_effect=verify):
            journey.verify_hosted_editor(home, child_env, "linux", deadline, probe)
        self.assertEqual(calls, ["prepare", "phase", "verify"])

        with patch.object(journey.editor, "prepare_editor", side_effect=journey.qa.Failure("editor_fixture")), \
                patch.object(journey, "run_phase") as phase, \
                patch.object(journey.editor, "verify_editor") as verify:
            with self.assertRaises(journey.qa.Failure):
                journey.verify_hosted_editor(home, child_env, "linux", deadline, probe)
            phase.assert_not_called()
            verify.assert_not_called()
        with patch.object(journey.editor, "prepare_editor", return_value=evidence), \
                patch.object(journey, "run_phase", side_effect=journey.qa.Failure("journey_timeout")), \
                patch.object(journey.editor, "verify_editor") as verify:
            with self.assertRaises(journey.qa.Failure):
                journey.verify_hosted_editor(home, child_env, "linux", deadline, probe)
            verify.assert_not_called()

if __name__ == "__main__":
    unittest.main()
