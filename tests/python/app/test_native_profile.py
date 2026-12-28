"""Synthetic native-profile contracts. OpenAI-Codex_Prefs."""

import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from shadowplayer_worker.app import native_profile as native
from shadowplayer_worker.app import upgrade_reset as reset


def plan(*, items=(), completed=True, read_only=False):
    return SimpleNamespace(items=items, completed=completed, read_only=read_only)


class NativeProfileTests(unittest.TestCase):
    def setUp(self):
        self.profile = native.NativeProfile()
        self.addCleanup(self.profile.close)
        self.state = (plan(), {}, None)

        def snapshot():
            return self.state

        self.real_snapshot = native._snapshot
        self.snapshot = self.enterContext(mock.patch.object(native, "_snapshot", side_effect=snapshot))
        self.writable = self.enterContext(mock.patch.object(
            native, "_writable_snapshot", side_effect=lambda: self.state[1:],
        ))

    def test_check_does_not_write_or_accept(self):
        with mock.patch.object(native, "_save_preferences") as save, \
                mock.patch.object(native.notice, "complete_notice_decision") as accept:
            result = self.profile.handle("profile_check", {})
        self.assertEqual(result, {
            "reset": False, "accepted": False, "updates": False, "lang": 0, "remember": False,
        })
        self.writable.assert_not_called()
        save.assert_not_called()
        accept.assert_not_called()

    def test_reset_requires_the_same_pending_plan_and_explicit_confirmation(self):
        pending = plan(items=("preferences",), completed=False)
        self.state = (pending, {}, None)
        with mock.patch.object(reset, "complete_upgrade_reset", return_value=True) as complete:
            self.assertTrue(self.profile.handle("profile_check", {})["reset"])
            with self.assertRaises(native.ProfileError) as error:
                self.profile.handle("profile_reset", {"confirmed": False})
            self.assertEqual(error.exception.code, "confirmation_required")
            complete.assert_not_called()
            self.state = (plan(), {}, None)
            self.assertFalse(self.profile.handle("profile_reset", {"confirmed": True})["reset"])
            complete.assert_called_once_with(pending, confirmed=True)
            with self.assertRaises(native.ProfileError):
                self.profile.handle("profile_reset", {"confirmed": True})

    def test_legacy_state_blocks_accept_and_all_writes(self):
        self.state = (plan(items=("preferences",), completed=False), {}, None)
        self.profile.handle("profile_check", {})
        for op, params in (
            ("profile_accept", {"remember": True, "lang": 0}),
            ("profile_preferences", {"remember": True, "lang": 2}),
            ("profile_updates", {"enabled": True}),
            ("profile_forget", {"confirmed": True}),
        ):
            with self.subTest(op=op), self.assertRaises(native.ProfileError) as error:
                self.profile.handle(op, params)
            self.assertEqual(error.exception.code, "reset_required")
        self.writable.assert_not_called()

    def test_notice_and_preferences_are_independent(self):
        with mock.patch.object(native.notice, "complete_notice_decision") as accept, \
                mock.patch.object(native, "_save_preferences") as save:
            accept.return_value = SimpleNamespace(persistence_succeeded=True)
            result = self.profile.handle("profile_accept", {"remember": False, "lang": 2})
            self.assertTrue(result["accepted"])
            self.assertEqual(result["lang"], 2)
            self.assertFalse(result["remember"])
            accept.assert_not_called()
            save.assert_not_called()
            result = self.profile.handle("profile_preferences", {"remember": True, "lang": 3})
            self.writable.assert_called_once()
            save.assert_called_once_with({}, remember=True, language=3, updates=None)
            accept.assert_not_called()
            self.assertEqual(result["lang"], 3)

    def test_receipt_is_required_before_first_persistent_notice(self):
        self.state = (plan(completed=False), {}, None)
        with mock.patch.object(native, "_writable_snapshot", side_effect=native.ProfileError(
                "storage_unavailable")) as writable, \
                mock.patch.object(native.notice, "complete_notice_decision") as accept:
            with self.assertRaises(native.ProfileError):
                self.profile.handle("profile_accept", {"remember": True, "lang": 0})
            writable.assert_called_once()
            accept.assert_not_called()
            self.assertFalse(self.profile.handle("profile_check", {})["accepted"])

    def test_restricted_profile_allows_only_session_notice_consent(self):
        self.state = (plan(read_only=True), {"display_language": "zh-HK"}, None)
        with mock.patch.object(native, "_save_preferences") as save, \
                mock.patch.object(native.notice, "complete_notice_decision") as accept:
            result = self.profile.handle("profile_check", {})
            self.assertFalse(result["accepted"])
            self.assertFalse(result["updates"])
            result = self.profile.handle("profile_accept", {"remember": False, "lang": 2})
            self.assertTrue(result["accepted"])
            self.assertFalse(result["remember"])
            for op, params in (
                ("profile_accept", {"remember": True, "lang": 2}),
                ("profile_preferences", {"remember": True, "lang": 2}),
                ("profile_updates", {"enabled": True}),
                ("profile_updates", {"enabled": False}),
            ):
                with self.subTest(op=op), self.assertRaises(native.ProfileError) as error:
                    self.profile.handle(op, params)
                self.assertEqual(error.exception.code, "read_only")
            self.assertFalse(self.profile.handle("profile_forget", {"confirmed": True})["accepted"])
            save.assert_not_called()
            accept.assert_not_called()
        self.writable.assert_not_called()

    def test_restricted_current_notice_is_display_only(self):
        self.state = (plan(read_only=True), {"display_language": "zh-TW"},
                      {"version": native.notice.NOTICE_VERSION})
        result = self.profile.handle("profile_check", {})
        self.assertTrue(result["accepted"])
        self.assertFalse(result["updates"])
        self.assertFalse(result["remember"])
        self.assertEqual(result["lang"], 3)
        with mock.patch.object(native.notice, "invalidate_notice_decision") as forget:
            with self.assertRaises(native.ProfileError) as error:
                self.profile.handle("profile_forget", {"confirmed": True})
            self.assertEqual(error.exception.code, "read_only")
            forget.assert_not_called()
        self.writable.assert_not_called()

    def test_updates_and_forget_require_consent(self):
        with self.assertRaises(native.ProfileError) as error:
            self.profile.handle("profile_updates", {"enabled": True})
        self.assertEqual(error.exception.code, "consent_required")
        self.profile.handle("profile_accept", {"remember": False, "lang": 0})
        with mock.patch.object(native, "_save_preferences") as save:
            self.profile.handle("profile_updates", {"enabled": True})
            save.assert_called_once_with({}, remember=False, language=0, updates=True)
        with self.assertRaises(native.ProfileError):
            self.profile.handle("profile_forget", {"confirmed": False})
        self.assertFalse(self.profile.handle("profile_forget", {"confirmed": True})["accepted"])

    def test_remembered_notice_is_revoked_without_changing_preferences(self):
        prefs = {"storage_consent": True, "display_language": "zh-TW",
                 "update_check_permission": True}
        self.state = (plan(), prefs, {"version": native.notice.NOTICE_VERSION})
        result = self.profile.handle("profile_check", {})
        self.assertEqual(result, {
            "reset": False, "accepted": True, "updates": True, "lang": 3, "remember": True,
        })
        with mock.patch.object(native.notice, "invalidate_notice_decision", return_value=True) as forget, \
                mock.patch.object(native, "_save_preferences") as save:
            self.profile.handle("profile_forget", {"confirmed": True})
            forget.assert_called_once()
            save.assert_not_called()

    def test_exact_params_types_and_closed_session(self):
        for op, params in (
            ("profile_accept", {"remember": 1, "lang": 0}),
            ("profile_accept", {"remember": True, "lang": False}),
            ("profile_preferences", {"remember": True, "lang": 5}),
            ("profile_updates", {"enabled": 1}),
            ("profile_check", {"extra": True}),
            ("unknown", {}),
        ):
            with self.subTest(op=op, params=params), self.assertRaises(native.ProfileError):
                self.profile.handle(op, params)
        self.profile.close()
        with self.assertRaises(native.ProfileError):
            self.profile.handle("profile_check", {})

    def test_snapshot_never_recovers_a_pending_journal(self):
        with mock.patch.object(reset, "_require_standard_user"), \
                mock.patch.object(reset, "_profile_directory", return_value="synthetic"), \
                mock.patch.object(reset, "_Store") as store_type, \
                mock.patch.object(reset, "_inspect") as inspect:
            store = store_type.return_value.__enter__.return_value
            store.read.return_value = object()
            with self.assertRaises(native.ProfileError):
                self.real_snapshot()
            inspect.assert_not_called()


class PersistenceAdapterTests(unittest.TestCase):
    def test_existing_preference_serializer_preserves_separate_fields(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "ShadowPlayer"
            document = {"sidebar_mode": "recent_projects", "recent_projects": [{
                "path": str(Path(temporary) / "example.zip"), "name": "example.zip",
                "sample_count": 2, "updated_at": "2026-12-26",
            }]}
            with mock.patch.object(reset, "_profile_directory", return_value=directory):
                native._save_preferences(document, remember=True, language=4, updates=False)
            saved = json.loads((directory / "app-preferences.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["schema"], "shadowplayer-app-preferences/1")
            self.assertEqual(saved["recent_projects"], document["recent_projects"])
            self.assertEqual(saved["sidebar_mode"], "recent_projects")
            self.assertEqual(saved["display_language"], "zh-CN")
            self.assertIs(saved["update_check_permission"], False)
            self.assertFalse((directory / "notice-acceptance.json").exists())


class NativeProtocolTests(unittest.TestCase):
    def test_json_lines_stop_and_bounded_errors(self):
        incoming = io.BytesIO(
            b'{"id":1,"op":"profile_check","params":{"extra":true}}\n'
            b'{"id":2,"op":"stop","params":{}}\n'
            b'{"id":3,"op":"profile_check","params":{}}\n'
        )
        outgoing = io.BytesIO()
        native.serve_native_profile(incoming, outgoing)
        self.assertEqual([json.loads(line) for line in outgoing.getvalue().splitlines()], [
            {"id": 1, "ok": False, "error": "invalid_params"},
            {"id": 2, "ok": True, "result": {}},
        ])

    def test_malformed_duplicate_nonfinite_and_oversized_input_end_session(self):
        for payload in (
            b'{"id":1,"id":2,"op":"stop","params":{}}\n',
            b'{"id":1,"op":"stop","params":{"n":NaN}}\n',
            b'{"id":true,"op":"stop","params":{}}\n',
            b"x" * (native._REQUEST_LIMIT + 1) + b"\n",
            b"\xff\n",
        ):
            with self.subTest(size=len(payload)):
                outgoing = io.BytesIO()
                native.serve_native_profile(io.BytesIO(payload), outgoing)
                self.assertEqual(outgoing.getvalue(), b"")


if __name__ == "__main__":
    unittest.main()
