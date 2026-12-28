"""Synthetic native-profile contracts. OpenAI-Codex_ProfileAtomic."""

from contextlib import contextmanager
from dataclasses import replace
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

        @contextmanager
        def transaction(_plan, preferences, decision, *, create=False, grant_updates=False):
            if create:
                native._writable_snapshot()
            yield preferences, decision

        self.enterContext(mock.patch.object(native, "_profile_transaction", transaction))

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
        # OpenAI-Codex_ProfileFix: exercise the same reset module and its real
        # journal validation without touching a filesystem or recovering state.
        directory = Path("synthetic") / "ShadowPlayer"
        preferences = reset._File((1, 2), (
            b'{"schema":"shadowplayer-app-preferences/1","storage_consent":true,'
            b'"sidebar_mode":"quick_links","recent_projects":[],"display_language":"en-US"}'
        ))
        notice = reset._File((1, 3), b'{"version":"2026-12-16-r1"}')
        originals = (preferences, notice)
        items = tuple(file.item(name) for name, file in zip(reset._NAMES, originals))
        transaction = "a" * 32
        journal = reset._File((1, 4), reset._encode({
            "schema": "shadowplayer-upgrade-reset-journal/1",
            "transaction": transaction,
            "items": [{"name": item.name, "identity": list(item.identity), "sha256": item.digest}
                      for item in items],
        }))
        files = {
            reset._JOURNAL: journal,
            reset._stage(transaction, 0): preferences,
            reset._NAMES[1]: notice,
        }
        before = files.copy()
        store = mock.MagicMock()
        store.__enter__.return_value = store
        store.__exit__.return_value = False
        store.directory = directory
        store.identity = (1, 1)
        store.read.side_effect = files.get
        with mock.patch.object(reset, "_startup_profile_directory", return_value=(directory, True)) as startup, \
                mock.patch.object(reset, "_require_standard_user"), \
                mock.patch.object(reset, "_Store", return_value=store), \
                mock.patch.object(reset, "_recover") as recover, \
                mock.patch.object(native, "_snapshot", self.real_snapshot):
            # A restricted launch cannot recover or authorize a pending reset.
            with self.assertRaises(reset.ResetError) as error:
                self.real_snapshot()
            self.assertEqual(str(error.exception), "Existing state requires a normal, verified reset.")
            with self.assertRaises(native.ProfileError) as error:
                self.profile.handle("profile_check", {})
            self.assertEqual(error.exception.code, "storage_unavailable")

            # A normal launch reports the pending plan without modifying it.
            startup.return_value = (directory, False)
            result = self.profile.handle("profile_check", {})
            self.assertTrue(result["reset"])
            self.assertFalse(result["accepted"])
            self.assertEqual(self.profile._plan.items, items)
            recover.assert_not_called()
            store.create_file.assert_not_called()
            store.move.assert_not_called()
            store.remove.assert_not_called()
        self.assertEqual(files, before)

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


class ProfileTransactionTests(unittest.TestCase):
    """Exercise separate native sessions against one synthetic, private profile."""

    def setUp(self):
        temporary = self.enterContext(tempfile.TemporaryDirectory())
        self.directory = Path(temporary).absolute() / "ShadowPlayer"
        self.enterContext(mock.patch.object(reset, "_profile_directory", return_value=self.directory))
        self.enterContext(mock.patch.object(
            reset, "_startup_profile_directory", return_value=(self.directory, False)
        ))
        self.enterContext(mock.patch.object(reset, "_require_standard_user"))
        self.first, self.second = native.NativeProfile(), native.NativeProfile()
        self.addCleanup(self.first.close)
        self.addCleanup(self.second.close)
        for profile in (self.first, self.second):
            profile.handle("profile_accept", {"remember": False, "lang": 0})

    def interleave(self, operation, other):
        snapshot = native._snapshot
        fired = False

        def take_snapshot():
            nonlocal fired
            state = snapshot()
            if not fired:
                fired = True
                other()
            return state

        with mock.patch.object(native, "_snapshot", side_effect=take_snapshot):
            return operation()

    def saved(self):
        return json.loads((self.directory / "app-preferences.json").read_text(encoding="utf-8"))

    def test_language_merges_a_later_update_withdrawal(self):
        self.first.handle("profile_preferences", {"remember": True, "lang": 0})
        self.first.handle("profile_updates", {"enabled": True})
        result = self.interleave(
            lambda: self.first.handle("profile_preferences", {"remember": True, "lang": 3}),
            lambda: self.second.handle("profile_updates", {"enabled": False}),
        )
        saved = self.saved()
        self.assertEqual(saved["display_language"], "zh-TW")
        self.assertIs(saved["update_check_permission"], False)
        self.assertFalse(result["updates"])

    def test_pending_update_grant_cannot_override_even_repeated_withdrawal(self):
        self.first.handle("profile_updates", {"enabled": False})
        with mock.patch.object(native, "_save_preferences", wraps=native._save_preferences) as save:
            with self.assertRaises(native.ProfileError) as error:
                self.interleave(
                    lambda: self.first.handle("profile_updates", {"enabled": True}),
                    lambda: self.second.handle("profile_updates", {"enabled": False}),
                )
            self.assertEqual(error.exception.code, "preferences_changed")
            self.assertEqual(save.call_count, 1)  # Only the explicit withdrawal wrote.
        self.assertIs(self.saved()["update_check_permission"], False)

    def test_pending_grant_cannot_restore_a_withdrawn_permission(self):
        self.first.handle("profile_updates", {"enabled": True})
        with self.assertRaises(native.ProfileError) as error:
            self.interleave(
                lambda: self.first.handle("profile_updates", {"enabled": True}),
                lambda: self.second.handle("profile_updates", {"enabled": False}),
            )
        self.assertEqual(error.exception.code, "preferences_changed")
        self.assertIs(self.saved()["update_check_permission"], False)

    def test_notice_withdrawal_blocks_a_pending_language_write(self):
        self.first.handle("profile_accept", {"remember": True, "lang": 0})
        with mock.patch.object(native, "_save_preferences", wraps=native._save_preferences) as save:
            with self.assertRaises(native.ProfileError) as error:
                self.interleave(
                    lambda: self.first.handle("profile_preferences", {"remember": True, "lang": 4}),
                    lambda: self.second.handle("profile_forget", {"confirmed": True}),
                )
            self.assertEqual(error.exception.code, "consent_changed")
            save.assert_not_called()
        self.assertFalse(self.first.handle("profile_check", {})["accepted"])
        self.assertFalse((self.directory / "app-preferences.json").exists())

    def test_session_only_choices_do_not_create_storage(self):
        self.first.handle("profile_preferences", {"remember": False, "lang": 4})
        self.first.handle("profile_forget", {"confirmed": True})
        self.assertFalse(self.directory.exists())

    def test_changed_directory_cannot_receive_a_fresh_receipt(self):
        plan, preferences, decision = native._snapshot()
        changed = replace(plan, directory_identity=(-1,))
        with mock.patch.object(reset, "complete_upgrade_reset", wraps=reset.complete_upgrade_reset) as complete:
            with self.assertRaises(native.ProfileError) as error:
                native._writable_snapshot(changed, preferences, decision)
            self.assertEqual(error.exception.code, "storage_unavailable")
            complete.assert_not_called()
        self.assertFalse(self.directory.exists())

    def test_locked_or_replaced_directory_never_writes(self):
        self.first.handle("profile_preferences", {"remember": True, "lang": 0})
        path = self.directory / "app-preferences.json"
        original = path.read_bytes()
        with mock.patch.object(native, "_save_preferences", wraps=native._save_preferences) as save:
            with reset._Store(self.directory):
                with self.assertRaises(native.ProfileError) as error:
                    self.first.handle("profile_updates", {"enabled": True})
                self.assertEqual(error.exception.code, "storage_unavailable")
            save.assert_not_called()
        self.assertEqual(path.read_bytes(), original)
        # A storage failure revokes the local session; explicitly accept again.
        self.first.handle("profile_accept", {"remember": False, "lang": 0})

        snapshot = native._snapshot
        first_call = True

        def changed_identity():
            nonlocal first_call
            state = snapshot()
            if first_call:
                first_call = False
                return replace(state[0], directory_identity=(-1,)), state[1], state[2]
            return state

        with mock.patch.object(native, "_snapshot", side_effect=changed_identity), \
                mock.patch.object(native, "_save_preferences", wraps=native._save_preferences) as save:
            with self.assertRaises(native.ProfileError) as error:
                self.first.handle("profile_preferences", {"remember": True, "lang": 3})
            self.assertEqual(error.exception.code, "storage_unavailable")
            save.assert_not_called()
        self.assertEqual(path.read_bytes(), original)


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
