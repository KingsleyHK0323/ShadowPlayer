"""Synthetic native-profile contracts. OpenAI-Codex_ProfileAtomic."""

from contextlib import contextmanager
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from shadowplayer_worker.app import native_profile as native
from shadowplayer_worker.app import upgrade_reset as reset


def plan(*, items=(), completed=True, read_only=False):
    return SimpleNamespace(directory=Path("synthetic"), directory_identity=(1, 2),
                           items=items, completed=completed, read_only=read_only, journal=None)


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
        def transaction(_plan, preferences, decision, *, create=False, grant_updates=False, expected_stamp=None):
            if create:
                native._writable_snapshot()
            if expected_stamp is not None and native._state_stamp(_plan, preferences, decision) != expected_stamp:
                raise native.ProfileError("consent_changed")
            yield preferences, decision

        self.enterContext(mock.patch.object(native, "_profile_transaction", transaction))
        self.profile.handle("profile_check", {})

    def test_check_does_not_write_or_accept(self):
        with mock.patch.object(native, "_save_preferences") as save, \
                mock.patch.object(native.notice, "complete_notice_decision") as accept:
            result = self.profile.handle("profile_check", {})
        stamp = result.pop("stamp")
        self.assertRegex(stamp, r"^[0-9a-f]{64}$")
        self.assertEqual(result, {
            "reset": False, "accepted": False, "updates": False, "lang": 0, "remember": False,
        })
        self.writable.assert_not_called()
        save.assert_not_called()
        accept.assert_not_called()

    # OpenAI-Codex_ConsentLanguageAI: Notice success does not bless a replaced preference file.
    def test_accept_does_not_authorize_language_save_after_preference_replacement(self):
        before = native._Preferences({"storage_consent": True, "display_language": "en-US"})
        after = native._Preferences({"storage_consent": True, "display_language": "en-US"})
        before.preference_item, after.preference_item = "old", "replacement"
        before.notice_item = after.notice_item = None
        self.state = (plan(), before, None)
        self.profile.handle("profile_check", {})
        with mock.patch.object(native, "_snapshot", side_effect=[self.state, (plan(), after, None)]):
            accepted = self.profile.handle("profile_accept", {"remember": False, "lang": 3})
        self.assertTrue(accepted["accepted"])
        self.assertTrue(accepted["remember"])
        self.state = (plan(), after, None)
        with mock.patch.object(native, "_save_preferences") as save:
            with self.assertRaises(native.ProfileError) as error:
                self.profile.handle("profile_preferences", {"remember": True, "lang": 3, "language_only": True})
            self.assertEqual(error.exception.code, "consent_changed")
            save.assert_not_called()

    def test_reset_requires_the_same_pending_plan_and_explicit_confirmation(self):
        pending = plan(items=("preferences",), completed=False)
        self.state = (pending, {}, None)
        with mock.patch.object(reset, "complete_upgrade_reset", return_value=True) as complete:
            self.assertTrue(self.profile.handle("profile_check", {})["reset"])
            with self.assertRaises(native.ProfileError) as error:
                self.profile.handle("profile_reset", {"confirmed": False})
            self.assertEqual(error.exception.code, "confirmation_required")
            complete.assert_not_called()
            # OpenAI-Codex_ResetOnceAS: Cancellation invalidates the original plan.
            with self.assertRaises(native.ProfileError) as error:
                self.profile.handle("profile_reset", {"confirmed": True})
            self.assertEqual(error.exception.code, "no_pending_reset")
            complete.assert_not_called()
            replacement = plan(items=("notice",), completed=False)
            self.state = (replacement, {}, None)
            self.assertTrue(self.profile.handle("profile_check", {})["reset"])
            self.state = (plan(), {}, None)
            self.assertFalse(self.profile.handle("profile_reset", {"confirmed": True})["reset"])
            complete.assert_called_once_with(replacement, confirmed=True)
            with self.assertRaises(native.ProfileError) as error:
                self.profile.handle("profile_reset", {"confirmed": True})
            self.assertEqual(error.exception.code, "no_pending_reset")
            complete.assert_called_once()

    # OpenAI-Codex_ResetOnceAS: Malformed reset requests also consume the plan.
    def test_invalid_reset_consumes_pending_plan(self):
        self.state = (plan(items=("preferences",), completed=False), {}, None)
        for params in ({}, {"confirmed": 1}, {"confirmed": True, "extra": True}):
            with self.subTest(params=params), mock.patch.object(reset, "complete_upgrade_reset") as complete:
                self.assertTrue(self.profile.handle("profile_check", {})["reset"])
                with self.assertRaises(native.ProfileError) as error:
                    self.profile.handle("profile_reset", params)
                self.assertEqual(error.exception.code, "invalid_params")
                with self.assertRaises(native.ProfileError) as error:
                    self.profile.handle("profile_reset", {"confirmed": True})
                self.assertEqual(error.exception.code, "no_pending_reset")
                complete.assert_not_called()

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
        self.profile.handle("profile_check", {})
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
        stamp = result.pop("stamp")
        self.assertRegex(stamp, r"^[0-9a-f]{64}$")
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


# OpenAI-Codex_UpdateRecheck: assign only newly created synthetic objects to the
# token user. Elevated Windows runners may otherwise default to Administrators.
def _windows_owned_fixture(directory):
    import ctypes
    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    pointer = ctypes.c_void_p

    def bind(library, name, args, result):
        function = getattr(library, name)
        function.argtypes, function.restype = args, result
        return function

    process = bind(kernel, "GetCurrentProcess", (), w.HANDLE)
    close = bind(kernel, "CloseHandle", (w.HANDLE,), w.BOOL)
    free = bind(kernel, "LocalFree", (pointer,), pointer)
    token_open = bind(advapi, "OpenProcessToken", (w.HANDLE, w.DWORD, pointer), w.BOOL)
    token_info = bind(advapi, "GetTokenInformation",
                      (w.HANDLE, ctypes.c_int, pointer, w.DWORD, pointer), w.BOOL)
    equal = bind(advapi, "EqualSid", (pointer, pointer), w.BOOL)
    get = bind(advapi, "GetNamedSecurityInfoW",
               (w.LPCWSTR, ctypes.c_int, w.DWORD, pointer, pointer, pointer, pointer, pointer),
               w.DWORD)
    set_owner = bind(advapi, "SetNamedSecurityInfoW",
                     (w.LPWSTR, ctypes.c_int, w.DWORD, pointer, pointer, pointer, pointer),
                     w.DWORD)
    token, size = w.HANDLE(), w.DWORD()
    if not token_open(process(), 8, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        token_info(token, 1, None, 0, ctypes.byref(size))
        if not 0 < size.value <= 65536:
            raise OSError("Invalid synthetic fixture token size")
        buffer = ctypes.create_string_buffer(size.value)
        if not token_info(token, 1, buffer, size, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = ctypes.cast(buffer, ctypes.POINTER(pointer))[0]
    finally:
        close(token)

    def owned(path):
        path = Path(path)
        if path != directory and path.parent != directory:
            raise AssertionError("Ownership changes are limited to the synthetic profile")
        info = path.lstat()
        if (getattr(info, "st_file_attributes", 0) & 0x400
                or (path != directory and (not path.is_file() or info.st_nlink != 1))):
            raise AssertionError("Unexpected synthetic fixture object")

        def matches():
            owner, descriptor = pointer(), pointer()
            error = get(str(path), 1, 1, ctypes.byref(owner), None, None, None,
                        ctypes.byref(descriptor))
            if error:
                raise OSError(error, "Cannot read synthetic fixture owner")
            try:
                return bool(owner.value and equal(owner, sid))
            finally:
                free(descriptor)

        if not matches():
            error = set_owner(str(path), 1, 1, sid, None, None, None)
            if error or not matches():
                raise OSError(error, "Cannot set synthetic fixture owner")

    # Keep the token buffer alive with the SID throughout the fixture.
    owned._token_buffer = buffer
    return owned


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
        if os.name == "nt":
            # Keep the real store's ownership, link and lock checks. Only objects
            # created inside this temporary fixture are assigned the token user.
            own = _windows_owned_fixture(self.directory)
            real_store = reset._Store

            class OwnedFixtureStore(real_store):
                def __enter__(store):
                    created = False
                    if store.create and not store.directory.exists():
                        store.directory.mkdir()
                        own(store.directory)
                        created = True
                    result = super().__enter__()
                    store.created = created
                    return result

                def create_file(store, name, data):
                    store._check_directory()
                    path = store._path(name)
                    with path.open("xb") as stream:
                        stream.write(data)
                    own(path)
                    file = store.read(name)
                    if file is None or file.data != data:
                        raise reset.ResetError("Synthetic fixture write failed.")

            self.enterContext(mock.patch.object(reset, "_Store", OwnedFixtureStore))
            save = native._save_preferences
            accept = native.notice.complete_notice_decision
            forget = native.notice.invalidate_notice_decision

            def save_owned(*args, **kwargs):
                result = save(*args, **kwargs)
                own(self.directory / "app-preferences.json")
                return result

            def accept_owned(path, *args, **kwargs):
                result = accept(path, *args, **kwargs)
                if result.persistence_succeeded:
                    own(path)
                return result

            def forget_owned(path):
                result = forget(path)
                if result and path.exists():
                    own(path)
                return result

            self.enterContext(mock.patch.object(native, "_save_preferences", save_owned))
            self.enterContext(mock.patch.object(native.notice, "complete_notice_decision", accept_owned))
            self.enterContext(mock.patch.object(native.notice, "invalidate_notice_decision", forget_owned))
        self.first, self.second = native.NativeProfile(), native.NativeProfile()
        self.addCleanup(self.first.close)
        self.addCleanup(self.second.close)
        for profile in (self.first, self.second):
            profile.handle("profile_check", {})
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
    def test_cancelled_reset_requires_fresh_review_and_preserves_unrelated_file(self):
        # OpenAI-Codex_ResetOnceAS: Only the synthetic legacy notice may be reset.
        with reset._Store(self.directory, create=True) as store:
            store.create_file("notice-acceptance.json", b'{"version":"2026-12-13-r1"}')
        unrelated = self.directory / "unrelated.txt"
        unrelated.write_bytes(b"synthetic unrelated fixture")
        notice = self.directory / "notice-acceptance.json"
        before = notice.read_bytes()
        self.assertTrue(self.first.handle("profile_check", {})["reset"])
        with self.assertRaises(native.ProfileError) as error:
            self.first.handle("profile_reset", {"confirmed": False})
        self.assertEqual(error.exception.code, "confirmation_required")
        with self.assertRaises(native.ProfileError) as error:
            self.first.handle("profile_reset", {"confirmed": True})
        self.assertEqual(error.exception.code, "no_pending_reset")
        self.assertEqual(notice.read_bytes(), before)
        self.assertEqual(unrelated.read_bytes(), b"synthetic unrelated fixture")
        self.assertTrue(self.first.handle("profile_check", {})["reset"])
        self.assertFalse(self.first.handle("profile_reset", {"confirmed": True})["reset"])
        self.assertFalse(notice.exists())
        self.assertEqual(unrelated.read_bytes(), b"synthetic unrelated fixture")
        with self.assertRaises(native.ProfileError) as error:
            self.first.handle("profile_reset", {"confirmed": True})
        self.assertEqual(error.exception.code, "no_pending_reset")

    def test_language_only_requires_existing_current_preference_consent(self):
        self.first.handle("profile_preferences", {"remember": True, "lang": 0})
        self.first.handle("profile_updates", {"enabled": False})
        result = self.first.handle("profile_preferences", {"remember": True, "lang": 3, "language_only": True})
        self.assertTrue(result["remember"])
        self.assertEqual(self.saved()["display_language"], "zh-TW")
        self.assertIs(self.saved()["update_check_permission"], False)
        self.second.handle("profile_check", {})
        self.second.handle("profile_preferences", {"remember": False, "lang": 0})
        before = self.saved()
        with mock.patch.object(native, "_save_preferences", wraps=native._save_preferences) as save:
            with self.assertRaises(native.ProfileError):
                self.first.handle("profile_preferences", {"remember": True, "lang": 4, "language_only": True})
            self.first.handle("profile_check", {})
            self.first.handle("profile_accept", {"remember": False, "lang": 0})
            with self.assertRaises(native.ProfileError):
                self.first.handle("profile_preferences", {"remember": True, "lang": 4, "language_only": True})
            save.assert_not_called()
        self.assertEqual(self.saved(), before)
        # OpenAI-Codex_ProfileConsentAJ: A rejected authority also requires a fresh notice decision.
        with mock.patch.object(native, "_save_preferences", wraps=native._save_preferences) as save:
            with self.assertRaises(native.ProfileError) as rejected:
                self.first.handle("profile_preferences", {"remember": True, "lang": 4})
            self.assertEqual(rejected.exception.code, "consent_required")
            save.assert_not_called()
        self.assertFalse(self.first.handle("profile_check", {})["accepted"])
        accepted = self.first.handle("profile_accept", {"remember": False, "lang": 4})
        self.assertTrue(accepted["accepted"])
        self.assertFalse(accepted["remember"])
        self.assertEqual(self.saved(), before)
        # Explicitly enabling preferences remains a separate, ordinary action.
        self.first.handle("profile_preferences", {"remember": True, "lang": 4})
        self.assertIs(self.saved()["storage_consent"], True)
        self.assertEqual(self.saved()["display_language"], "zh-CN")
        self.assertIs(self.saved()["update_check_permission"], False)

    def test_language_only_rechecks_exact_authority_inside_transaction(self):
        self.first.handle("profile_preferences", {"remember": True, "lang": 0})
        self.second.handle("profile_check", {})
        with mock.patch.object(native, "_save_preferences", wraps=native._save_preferences) as save:
            with self.assertRaises(native.ProfileError):
                self.interleave(
                    lambda: self.first.handle("profile_preferences",
                        {"remember": True, "lang": 3, "language_only": True}),
                    lambda: self.second.handle("profile_preferences", {"remember": False, "lang": 0}),
                )
            self.assertEqual(save.call_count, 1)
        self.assertIs(self.saved()["storage_consent"], False)
        self.assertNotEqual(self.saved().get("display_language"), "zh-TW")

    def test_consent_accept_and_language_save_are_separate(self):
        self.first.handle("profile_preferences", {"remember": True, "lang": 0})
        self.first.handle("profile_forget", {"confirmed": True})
        with mock.patch.object(native, "_save_preferences", wraps=native._save_preferences) as save:
            accepted = self.first.handle("profile_accept", {"remember": True, "lang": 3})
            self.assertTrue(accepted["accepted"])
            save.assert_not_called()
        with mock.patch.object(native, "_save_preferences", side_effect=native.ProfileError("storage_unavailable")):
            with self.assertRaises(native.ProfileError):
                self.first.handle("profile_preferences", {"remember": True, "lang": 3, "language_only": True})
        refreshed = self.first.handle("profile_check", {})
        self.assertTrue(refreshed["accepted"])  # The successful remembered notice remains valid.
        self.assertTrue(refreshed["remember"])
        self.assertEqual(self.saved()["display_language"], "en-US")

    def test_session_notice_can_save_only_an_existing_language_preference(self):
        self.first.handle("profile_preferences", {"remember": True, "lang": 0})
        self.first.handle("profile_forget", {"confirmed": True})
        result = self.first.handle("profile_accept", {"remember": False, "lang": 2})
        self.assertTrue(result["accepted"])
        self.assertFalse((self.directory / "notice-acceptance.json").exists())
        self.first.handle("profile_preferences", {"remember": True, "lang": 2, "language_only": True})
        self.assertEqual(self.saved()["display_language"], "zh-HK")
        self.assertFalse((self.directory / "notice-acceptance.json").exists())
        self.assertIsNot(self.saved().get("update_check_permission"), True)

    def test_language_only_rejects_malformed_and_session_without_preferences(self):
        for params in (
            {"remember": True, "lang": 2, "language_only": False},
            {"remember": False, "lang": 2, "language_only": True},
            {"remember": True, "lang": 2, "language_only": 1},
            {"remember": True, "lang": 2, "language_only": True, "extra": True},
        ):
            with self.subTest(params=params), self.assertRaises(native.ProfileError) as error:
                self.first.handle("profile_preferences", params)
            self.assertEqual(error.exception.code, "invalid_params")
        with mock.patch.object(native, "_save_preferences", wraps=native._save_preferences) as save:
            with self.assertRaises(native.ProfileError):
                self.first.handle("profile_preferences", {"remember": True, "lang": 2, "language_only": True})
            save.assert_not_called()
        self.assertFalse((self.directory / "app-preferences.json").exists())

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

    def test_update_authority_rejects_replaced_files_and_repeated_withdrawal(self):
        # OpenAI-Codex_UpdateRecheck: an old confirmation cannot revive a withdrawn grant.
        self.first.handle("profile_updates", {"enabled": True})
        self.first.authorize_update(automatic=True)
        self.second.handle("profile_updates", {"enabled": False})
        with self.assertRaises(native.ProfileError) as error:
            self.first.authorize_update(automatic=True)
        self.assertEqual(error.exception.code, "consent_changed")
        with self.assertRaises(native.ProfileError):
            self.first.handle("profile_updates", {"enabled": True})
        self.assertIs(self.saved()["update_check_permission"], False)
        self.first.handle("profile_check", {})
        self.first.handle("profile_accept", {"remember": False, "lang": 0})
        self.second.handle("profile_updates", {"enabled": False})
        with self.assertRaises(native.ProfileError):
            self.first.handle("profile_updates", {"enabled": True})

    def test_session_only_authority_and_notice_withdrawal(self):
        result = self.first.handle("profile_check", {})
        self.assertTrue(result["accepted"])
        self.assertTrue(self.first.authorize_update())
        with self.assertRaises(native.ProfileError):
            self.first.authorize_update(automatic=True)
        self.first.handle("profile_accept", {"remember": True, "lang": 0})
        self.second.handle("profile_forget", {"confirmed": True})
        with self.assertRaises(native.ProfileError):
            self.first.authorize_update()

    def test_replaced_preferences_invalidate_pending_notice_confirmation(self):
        self.first.handle("profile_preferences", {"remember": True, "lang": 0})
        self.first.handle("profile_check", {})
        self.second.handle("profile_check", {})
        before = self.saved()
        self.second.handle("profile_preferences", {"remember": True, "lang": 0})
        self.assertEqual(self.saved(), before)
        with self.assertRaises(native.ProfileError) as error:
            self.first.handle("profile_accept", {"remember": True, "lang": 0})
        self.assertEqual(error.exception.code, "consent_changed")
        self.assertFalse((self.directory / "notice-acceptance.json").exists())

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
        self.first.handle("profile_check", {})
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
