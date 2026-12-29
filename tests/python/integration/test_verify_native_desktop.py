"""Synthetic verifier checks without launching applications. OpenAI-Codex_native111_packcheck, OpenAI-Codex_native111_packed_sync."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import stat
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.python.integration import verify_native_desktop as qa


def hosted(system):
    windows = system == "win32"
    return {
        "GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_ARCH": "X64", "RUNNER_OS": "Windows" if windows else "Linux",
        "ImageOS": "win25" if windows else "ubuntu24",
        "GITHUB_REPOSITORY": qa.REPOSITORY, "GITHUB_REF": "refs/heads/Source_Code",
        "GITHUB_EVENT_NAME": "push", "GITHUB_SHA": "a" * 40,
        "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1",
    }


class NativeDesktopVerifierTests(unittest.TestCase):
    def test_environment_is_narrow(self):
        for system in ("win32", "linux"):
            self.assertEqual(qa.approved_environment(hosted(system), system, "AMD64"), "a" * 40)
            for key, value in (
                ("GITHUB_ACTIONS", "false"), ("RUNNER_ENVIRONMENT", "self-hosted"),
                ("RUNNER_ARCH", "ARM64"), ("ImageOS", "other"),
                ("GITHUB_REPOSITORY", "other/repo"), ("GITHUB_REF", "refs/heads/main"),
                ("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_SHA", "A" * 40),
                ("RUNNER_OS", "Other"),
            ):
                with self.subTest(system=system, key=key), self.assertRaises(qa.Failure):
                    qa.approved_environment(dict(hosted(system), **{key: value}), system, "AMD64")
        with self.assertRaises(qa.Failure):
            qa.approved_environment(hosted("linux"), "linux", "aarch64")

    def test_exact_hosted_image_labels_are_accepted(self):
        for system, image in (("win32", "win25"), ("win32", "win25-vs2026"),
                              ("linux", "ubuntu24")):
            with self.subTest(system=system, image=image):
                env = dict(hosted(system), ImageOS=image)
                self.assertEqual(qa.approved_environment(env, system, "AMD64"), "a" * 40)

    def test_nearby_and_cross_platform_image_labels_are_rejected(self):
        for system, images in (
            ("win32", ("win25-vs2025", "win25-vs2026-extra", "WIN25", "win25 ",
                       "ubuntu24", "")),
            ("linux", ("ubuntu24-extra", "Ubuntu24", "win25", "win25-vs2026", "")),
        ):
            for image in images:
                with self.subTest(system=system, image=image), self.assertRaises(qa.Failure):
                    qa.approved_environment(dict(hosted(system), ImageOS=image), system, "AMD64")
    def test_json_rejects_duplicate_and_nonfinite_values(self):
        for raw in (b'{"a":1,"a":2}', b'{"x":NaN}', b'{"x":1e999}', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises(qa.Failure):
                qa.decode(raw)
        self.assertEqual(qa.decode(b'{"x":0.5}'), {"x": 0.5})

    def test_only_fixed_install_paths_and_public_event(self):
        base = Path(tempfile.gettempdir()).absolute()
        temp = base / "_temp"
        env = hosted(sys.platform)
        env.update(RUNNER_TEMP=str(temp), GITHUB_EVENT_PATH=str(temp / "event.json"),
                   LOCALAPPDATA=str(base / "local"))
        if sys.platform == "win32":
            target = base / "local" / "Programs" / "ShadowPlayer" / "ShadowPlayer.exe"
        else:
            target = temp / "shadowplayer-linux-tar-install-123-1" / "ShadowPlayer" / "ShadowPlayer"
        public = json.dumps({"repository": {"full_name": qa.REPOSITORY, "private": False}}).encode()
        with patch.object(qa, "regular_path", side_effect=lambda path, **_: path), \
                patch.object(qa, "read_small", return_value=public):
            self.assertEqual(qa.approved_install(target, env, sys.platform), temp)
            with self.assertRaises(qa.Failure):
                qa.approved_install(target.parent / "other", env, sys.platform)
        private = json.dumps({"repository": {"full_name": qa.REPOSITORY, "private": True}}).encode()
        with patch.object(qa, "regular_path", side_effect=lambda path, **_: path), \
                patch.object(qa, "read_small", return_value=private), self.assertRaises(qa.Failure):
            qa.approved_install(target, env, sys.platform)

    def test_linked_components_are_rejected(self):
        target = Path(tempfile.gettempdir()).absolute() / "synthetic"
        fake = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)
        with patch.object(Path, "lstat", return_value=fake), self.assertRaises(qa.Failure):
            qa.regular_path(target)

    def test_engine_requires_matching_id_and_exact_errors(self):
        engine = qa.Engine.__new__(qa.Engine)
        engine.identifier = 0
        engine.child = Mock()
        engine.child.line.return_value = b'{"id":1,"ok":true,"result":{"version":"1.1.1"}}\n'
        self.assertEqual(engine.call("ping", {}), {"version": "1.1.1"})
        engine.child.line.return_value = b'{"id":3,"ok":true,"result":{}}\n'
        with self.assertRaises(qa.Failure):
            engine.call("ping", {})
        engine.child.line.return_value = b'{"id":3,"ok":false,"error":"io_error"}\n'
        self.assertIsNone(engine.call("export_zip", {}, error="io_error"))
        self.assertEqual(engine.child.send.call_count, 3)

    def test_database_fixture_has_expected_schema_and_no_overwrite(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).absolute() / "synthetic.sqlite3"
            qa.create_database(path)
            original = path.read_bytes()
            with self.assertRaises(FileExistsError):
                qa.create_database(path)
            self.assertEqual(path.read_bytes(), original)
            connection = sqlite3.connect(":memory:")
            try:
                connection.deserialize(original)
                self.assertEqual(connection.execute("PRAGMA application_id").fetchone()[0], 0x53505753)
                self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
                self.assertEqual(connection.execute("SELECT key, value FROM metadata").fetchall(),
                                 [("next_id", 1)])
                self.assertEqual(connection.execute("SELECT * FROM records").fetchall(), [])
            finally:
                connection.close()

    def test_exact_protocol_values_reject_numeric_type_substitution(self):
        qa.require_same({"rows": [[0.0, -1, 0.25]]}, {"rows": [[0.0, -1, 0.25]]}, "mismatch")
        for actual, expected in ((True, 1), (1, 1.0), (False, 0),
                                 ({"rows": [[-1.0]]}, {"rows": [[-1]]}),
                                 ({"rows": []}, {"rows": [], "extra": False})):
            with self.subTest(actual=actual), self.assertRaises(qa.Failure):
                qa.require_same(actual, expected, "mismatch")


    # OpenAI-Codex_RootCheckAE: Categories never include values or unexpected keys.
    def test_root_open_diagnostics_preserve_exact_contract(self):
        with patch.object(qa, "expected_root_token", return_value="a" * 64):
            expected = qa.workspace_state(Path("synthetic").absolute(), changed=True)
        qa.require_root_open_same(dict(expected), expected)
        cases = (
            (None, "workspace_root_shape"),
            ({key: value for key, value in expected.items() if key != "root_token"},
             "workspace_root_shape"),
            (dict(expected, private_key="private-value"), "workspace_root_shape"),
            (dict(expected, root_token="private-value"), "workspace_root_identity"),
            (dict(expected, workspace_path="private-value"), "workspace_root_identity"),
            (dict(expected, warning="private-value"), "workspace_root_scan"),
            (dict(expected, files=["private-value"]), "workspace_root_listing"),
            (dict(expected, folders=["private-value"]), "workspace_root_listing"),
            (dict(expected, root_index=False), "workspace_root_selection"),
            (dict(expected, changed=1), "workspace_root_other"),
            (dict(expected, dirty=0), "workspace_root_other"),
        )
        for actual, code in cases:
            with self.subTest(code=code), self.assertRaises(qa.Failure) as caught:
                qa.require_root_open_same(actual, expected)
            self.assertEqual(str(caught.exception), code)
            self.assertEqual(caught.exception.code, code)
            self.assertNotIn("private", str(caught.exception))

    # OpenAI-Codex_RecordProbeAI: Exercise the verifier's disk checks against the real workspace.
    def test_record_save_requires_confirmation_and_preserves_backups_on_noop(self):
        source = str(Path(__file__).resolve().parents[3] / "src" / "python")
        with patch.object(sys, "path", [source, *sys.path]):
            from shadowplayer_worker.app.native_workspace import NativeWorkspace

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "workspace"
            root.mkdir()
            database = root / "records.sqlite3"
            backups = root / ".shadowplayer-backups"
            qa.create_database(database)
            workspace = NativeWorkspace()
            try:
                def call(action, value="", confirmed=False):
                    return workspace.handle("workspace_" + action, {
                        "value": value, "confirmed": confirmed,
                    })

                fields = {"label": "sample", "kind": "event", "payload": {"count": 1}}
                initial = json.dumps(fields, ensure_ascii=False, allow_nan=False, indent=2)
                call("root_open", str(root))
                call("file_open", "0")
                created = call("record_create", json.dumps(fields), True)
                steps = ["1: database_row_insert | records.sqlite3 | saved"]
                changes = [{"number": 1, "kind": "sqlite_row", "before": [False, 0, None, None],
                            "after": [True, 1, None, None], "fields": [], "limited": True}]
                expected = dict(files=[database.name], file_index=0, file_name=database.name, document=initial,
                                records=["1: sample (event)"], record_index=0,
                                steps=steps, step_changes=changes)
                qa.require_same(created, qa.workspace_state(root, **expected, changed=True), "create")
                before = qa.record_disk_state(database, backups)
                fields["payload"]["count"] = 2
                denied = call("record_save", json.dumps(fields))
                qa.require_same(denied, qa.workspace_state(root, **expected,
                                                          warning="confirmation_required"), "denied")
                qa.require_record_unchanged(before, database, backups, "unconfirmed")
                saved = call("record_save", json.dumps(fields), True)
                after = qa.require_record_publication(before, database, backups)
                qa.require_record_row(database, fields)
                expected.update(document=json.dumps(fields, ensure_ascii=False, allow_nan=False, indent=2),
                                steps=steps + ["2: database_row_update | records.sqlite3 | saved"],
                                step_changes=changes + [
                                    {"number": 2, "kind": "sqlite_row", "before": [True, 1, None, None],
                                     "after": [True, 1, None, None],
                                     "fields": [["$.payload.count", 1, 2]], "limited": False}])
                qa.require_same(saved, qa.workspace_state(root, **expected, changed=True), "saved")
                qa.require_same(call("record_save", json.dumps(fields), True),
                                qa.workspace_state(root, **expected), "noop")
                qa.require_record_unchanged(after, database, backups, "noop")
                qa.require_same(call("file_open", "0"), qa.workspace_state(root, **expected), "reopen")
            finally:
                workspace.close()

    def test_record_publication_rejects_changed_or_extra_backup_inventory(self):
        before = ("old", {"first.bak": "original"})
        for after in (("old", {"first.bak": "original", "new.bak": "old"}),
                      ("new", {"first.bak": "changed", "new.bak": "old"}),
                      ("new", {"first.bak": "original", "new.bak": "wrong"}),
                      ("new", {"first.bak": "original", "new.bak": "old", "extra.bak": "old"})):
            with self.subTest(after=after), patch.object(qa, "record_disk_state", return_value=after), \
                    self.assertRaises(qa.Failure):
                qa.require_record_publication(before, Path("synthetic"), Path("backups"))

    def test_workspace_snapshot_preserves_confirmation_and_noop_contract(self):
        root = Path("synthetic").absolute()
        with patch.object(qa, "expected_root_token", return_value="a" * 64):
            state = qa.workspace_state(root, file_index=0, file_name="data.json",
                                       document='{"count":', steps=["1: edit_draft | data.json | draft"],
                                       step_changes=[{"number": 1, "kind": "json_text",
                                                      "before": [True, 1, 13, 1],
                                                      "after": [True, 1, 13, 1],
                                                      "fields": [["$.count", 1, 2]], "limited": False}],
                                       dirty=True, warning="invalid_document")
        self.assertEqual(state, {
            "roots": [str(root)], "root_index": 0,
            "files": ["data.json", "lines.jsonl", "records.sqlite3"],
            "file_index": 0, "file_name": "data.json", "document": '{"count":',
            "steps": ["1: edit_draft | data.json | draft"], "folders": [],
          "step_changes": [{"number": 1, "kind": "json_text", "before": [True, 1, 13, 1],
                            "after": [True, 1, 13, 1], "fields": [["$.count", 1, 2]],
                            "limited": False}], "records": [], "record_index": -1,
            "record_page": 0, "more_records": False, "can_save": True, "dirty": True,
            "workspace_path": str(root), "root_token": "a" * 64,
            "changed": False, "warning": "invalid_document",
        })

    # OpenAI-Codex_NativeContractQ3: Compare real synthetic workspace responses with independent fixtures.
    def test_real_workspace_snapshot_matches_full_contract(self):
        source = str(Path(__file__).resolve().parents[3] / "src" / "python")
        with patch.object(sys, "path", [source, *sys.path]):
            from shadowplayer_worker.app.native_workspace import NativeWorkspace

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve() / "workspace"
            root.mkdir()
            document = root / "data.json"
            initial, edited = b'{"count": 1}\n', b'{"count": 2}\n'
            document.write_bytes(initial)
            workspace = NativeWorkspace()
            try:
                def call(action, value="", confirmed=False):
                    return workspace.handle("workspace_" + action, {"value": value, "confirmed": confirmed})

                def expected(**kwargs):
                    return qa.workspace_state(root, files=["data.json"], **kwargs)

                qa.require_same(call("root_open", str(root)), expected(changed=True), "root")
                qa.require_same(call("file_open", "0"),
                                expected(file_index=0, file_name="data.json",
                                         document=initial.decode(), changed=True), "open")
                steps = ["1: edit_draft | data.json | draft"]
                changes = [qa.fixture_text_change(1, "json_text", initial, edited)]
                actual = call("edit", edited.decode())
                expected_edit = expected(file_index=0, file_name="data.json", document=edited.decode(),
                                         steps=steps, step_changes=changes, dirty=True, changed=True)
                qa.require_same(actual, expected_edit, "edit")
                self.assertEqual(document.read_bytes(), initial)
                for key in ("folders", "step_changes", "root_token"):
                    broken = dict(actual)
                    del broken[key]
                    with self.subTest(missing=key), self.assertRaises(qa.Failure):
                        qa.require_same(broken, expected_edit, "missing")
                with self.assertRaises(qa.Failure):
                    qa.require_same(dict(actual, extra=False), expected_edit, "extra")
                for key, value in (("limited", 0), ("number", True), ("fields", [])):
                    broken = dict(actual, step_changes=[dict(actual["step_changes"][0], **{key: value})])
                    with self.subTest(field=key), self.assertRaises(qa.Failure):
                        qa.require_same(broken, expected_edit, "nested")
                qa.require_same(call("discard", confirmed=True),
                                expected(file_index=0, file_name="data.json", document=initial.decode(),
                                         steps=steps, step_changes=changes, changed=True), "discard")
                self.assertEqual(document.read_bytes(), initial)
                trashed = call("trash", confirmed=True)
                trash_steps = steps + ["2: move_to_recovery | data.json | saved"]
                trash_changes = changes + [{"number": 2, "kind": "paths", "before": [True, 1, None, None],
                                            "after": [False, 0, None, None], "fields": [], "limited": True}]
                trash_expected = qa.workspace_state(root, files=[], steps=trash_steps,
                                                    step_changes=trash_changes, changed=True)
                trash_expected["restore_target"] = "data.json"
                qa.require_same(trashed, trash_expected, "trash")
                self.assertFalse(document.exists())
                restore_steps = trash_steps + ["3: restore_recovery_item | data.json | saved"]
                restore_changes = trash_changes + [
                    {"number": 3, "kind": "paths", "before": [False, 0, None, None],
                     "after": [True, 1, None, None], "fields": [], "limited": True}]
                qa.require_same(call("restore", confirmed=True),
                                expected(steps=restore_steps, step_changes=restore_changes, changed=True), "restore")
                self.assertEqual(document.read_bytes(), initial)
            finally:
                workspace.close()

    def test_root_token_uses_directory_identity_and_rejects_unidentified_roots(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            info = root.stat(follow_symlinks=False)
            expected = hashlib.sha256(
                f"shadowplayer-native-root/1|{info.st_dev}|{info.st_ino}".encode("ascii")
            ).hexdigest()
            self.assertEqual(qa.expected_root_token(root), expected)
            with patch.object(qa, "regular_path", return_value=root), \
                    patch.object(Path, "stat", return_value=SimpleNamespace(st_dev=1, st_ino=0)), \
                    self.assertRaises(qa.Failure):
                qa.expected_root_token(root)

    def test_workspace_record_document_is_separate_from_summary(self):
        root = Path("synthetic").absolute()
        document = '{"label":"sample","kind":"event","payload":{"count":2}}'
        with patch.object(qa, "expected_root_token", return_value="b" * 64):
            state = qa.workspace_state(root, file_index=2, file_name="records.sqlite3",
                                       document=document, records=["1: sample (event)"], record_index=0)
        self.assertEqual(state["document"], document)
        self.assertEqual(state["records"], ["1: sample (event)"])
        self.assertNotEqual(state["document"], state["records"][0])
        qa.require_same(state, dict(state), "workspace_record")
        with self.assertRaises(qa.Failure):
            qa.require_same(state, dict(state, document=state["records"][0]), "workspace_record")

    def test_completed_review_fixture_has_exact_v8_metadata(self):
        from hashlib import sha256
        from zipfile import ZipFile

        data = qa.reviewed_archive(qa.synthetic_rows())
        with ZipFile(io.BytesIO(data)) as archive:
            self.assertEqual(archive.namelist(), ["manifest.json", "samples.json"])
            manifest = json.loads(archive.read("manifest.json"))
        self.assertEqual(manifest["version"], 8)
        self.assertEqual(manifest["base_manifest"]["version"], 5)
        self.assertEqual(manifest["review_rows"], [[True, None]] * len(qa.synthetic_rows()))
        self.assertEqual(sha256(data).hexdigest(), sha256(qa.reviewed_archive(qa.synthetic_rows())).hexdigest())
    def test_cli_errors_do_not_echo_arguments_or_exceptions(self):
        output = io.StringIO()
        with contextlib.redirect_stderr(output), patch.object(qa, "verify") as verify:
            self.assertEqual(qa.main(["--other", "private-value"]), 1)
            verify.assert_not_called()
        self.assertEqual(output.getvalue(), "NATIVE_DESKTOP_FAIL:usage\n")
        output = io.StringIO()
        with contextlib.redirect_stderr(output), patch.object(qa, "verify",
                                                               side_effect=OSError("private-value")):
            self.assertEqual(qa.main(["--executable", "private-value"]), 1)
        self.assertEqual(output.getvalue(), "NATIVE_DESKTOP_FAIL:verification_error\n")


# OpenAI-Codex_native111_packcheck, OpenAI-Codex_native111_packed_sync
# OpenAI-Codex_RootSession
# OpenAI-Codex_NativeContractQ3
