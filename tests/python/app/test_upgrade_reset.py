"""Synthetic checks for the bounded 1.1.1 reset contract. OpenAI-Codex_SourceCode05."""

import ctypes
import hashlib
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest import mock
import uuid

from shadowplayer_worker.app import upgrade_reset as reset


class UpgradeResetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self._win = reset._Windows() if os.name == "nt" else None
        if self._win is not None:
            # OpenAI-Codex_ResetFix: elevated Windows may default to the
            # Administrators group. Own only synthetic files as the token user.
            self._own_fixture(self.root)
            self._install_owned_creation()
        self.directory = self.root / "ShadowPlayer"
        self.directory.mkdir(mode=0o700)
        self.preferences = (
            b'{"schema":"shadowplayer-app-preferences/1","storage_consent":true,'
            b'"sidebar_mode":"quick_links","recent_projects":[],"display_language":"en-US"}'
        )
        self.notice = b'{"version":"2026-12-16-r1"}'
        self.prefs_path = self.directory / "app-preferences.json"
        self.notice_path = self.directory / "notice-acceptance.json"
        self.receipt = self.directory / "upgrade-reset-1.1.1.json"
        self.journal = self.directory / "upgrade-reset-1.1.1.pending.json"

    def _fixture_path(self, path):
        try:
            Path(os.fsdecode(path)).absolute().relative_to(self.root.absolute())
            return True
        except (TypeError, ValueError):
            return False

    def _own_fixture(self, path):
        """Set only the owner of a newly created, ordinary test fixture."""
        if self._win is None:
            return
        path = Path(path).absolute()
        path.resolve(strict=True).relative_to(self.root.resolve(strict=True))
        info = path.lstat()
        if getattr(info, "st_file_attributes", 0) & 0x400 or stat.S_ISLNK(info.st_mode):
            raise AssertionError("A fixture must not be a reparse point.")
        directory = stat.S_ISDIR(info.st_mode)
        if not directory and not stat.S_ISREG(info.st_mode):
            raise AssertionError("A fixture must be an ordinary file or directory.")
        win = self._win
        def open_fixture(access):
            handle = win.open(str(path), access, 7, None, 3, 0x02200000, None)
            if handle == ctypes.c_void_p(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            return handle

        handle = open_fixture(0x00020000 | 0x80)
        try:
            owner, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
            result = win.security(handle, 1, 1, ctypes.byref(owner), None, None, None,
                                  ctypes.byref(descriptor))
            if result:
                raise ctypes.WinError(result)
            try:
                already_owned = bool(owner.value and win.equal_sid(owner, win.sid))
            finally:
                win.local_free(descriptor)
            if not already_owned:
                win.close(handle)
                handle = None
                handle = open_fixture(0x00080000 | 0x00020000 | 0x80)
                set_owner = win.a.SetSecurityInfo
                set_owner.argtypes = [win.w.HANDLE, win.w.DWORD, win.w.DWORD,
                                      ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
                set_owner.restype = win.w.DWORD
                result = set_owner(handle, 1, 1, win.sid, None, None, None)
                if result:
                    raise ctypes.WinError(result)
            win.details(handle, directory, True)
        finally:
            if handle is not None:
                win.close(handle)

    def _install_owned_creation(self):
        original_open, original_mkdir = os.open, os.mkdir

        def owned_open(path, flags, *args, **kwargs):
            fd = original_open(path, flags, *args, **kwargs)
            if flags & os.O_CREAT and flags & os.O_EXCL and self._fixture_path(path):
                try:
                    self._own_fixture(path)
                except BaseException:
                    os.close(fd)
                    raise
            return fd

        def owned_mkdir(path, *args, **kwargs):
            result = original_mkdir(path, *args, **kwargs)
            if self._fixture_path(path):
                self._own_fixture(path)
            return result

        for name, replacement in (("open", owned_open), ("mkdir", owned_mkdir)):
            patcher = mock.patch.object(os, name, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def write_fixture(self, path, data):
        path.write_bytes(data)
        self._own_fixture(path)

    def write_state(self):
        self.write_fixture(self.prefs_path, self.preferences)
        self.write_fixture(self.notice_path, self.notice)

    def test_cancel_and_changed_files_preserve_originals(self):
        self.write_state()
        plan = reset._prepare_directory(self.directory)
        self.assertEqual(plan.categories, reset._LABELS)
        self.assertFalse(reset._complete_directory(plan, False))
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        self.assertEqual(self.notice_path.read_bytes(), self.notice)
        self.assertFalse(self.receipt.exists())
        self.write_fixture(self.notice_path, b'{"version":"2026-12-15-r1"}')
        with self.assertRaises(reset.ResetError):
            reset._complete_directory(plan, True)
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        self.assertEqual(self.notice_path.read_bytes(), b'{"version":"2026-12-15-r1"}')
        self.assertFalse(self.receipt.exists())

    def test_confirm_only_known_files_and_never_repeat(self):
        self.write_state()
        other = self.directory / "user-notes.txt"
        workspace = self.root / "workspace"
        workspace.mkdir()
        (workspace / ".shadowplayer-backups").mkdir()
        (workspace / ".shadowplayer-trash").mkdir()
        export = workspace / "learning.zip"
        self.write_fixture(other, b"unrelated")
        self.write_fixture(export, b"private learning data")
        digest = hashlib.sha256(export.read_bytes()).digest()
        plan = reset._prepare_directory(self.directory)
        self.assertTrue(reset._complete_directory(plan, True))
        self.assertFalse(self.prefs_path.exists())
        self.assertFalse(self.notice_path.exists())
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.receipt.read_bytes(), reset._RECEIPT_BYTES)
        self.assertEqual(other.read_bytes(), b"unrelated")
        self.assertEqual(hashlib.sha256(export.read_bytes()).digest(), digest)
        self.write_fixture(self.prefs_path, self.preferences)
        self.write_fixture(self.notice_path, self.notice)
        current = reset._prepare_directory(self.directory)
        self.assertTrue(current.completed)
        self.assertEqual(current.categories, ())
        self.assertTrue(reset._complete_directory(current, False))
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        self.assertEqual(self.notice_path.read_bytes(), self.notice)

    def test_empty_profile_receipt_is_only_written_on_explicit_request(self):
        missing = self.root / "new-profile" / "ShadowPlayer"
        missing.parent.mkdir(mode=0o700)
        plan = reset._prepare_directory(missing)
        self.assertIsNone(plan.directory_identity)
        self.assertEqual(plan.categories, ())
        self.assertFalse(missing.exists())
        self.assertTrue(reset._complete_directory(plan, False))
        self.assertEqual((missing / reset._RECEIPT).read_bytes(), reset._RECEIPT_BYTES)

    def test_unknown_files_and_receipts_stop_without_changes(self):
        for name, data in (
            ("app-preferences.json", b'{"schema":"unknown"}'),
            ("notice-acceptance.json", b'{"version":"bad","extra":true}'),
            ("upgrade-reset-1.1.1.json", b'{"version":"1.1.2"}'),
        ):
            with self.subTest(name=name):
                path = self.directory / name
                self.write_fixture(path, data)
                with self.assertRaises(reset.ResetError):
                    reset._prepare_directory(self.directory)
                self.assertEqual(path.read_bytes(), data)
                path.unlink()

    def test_failure_before_commit_restores_both_originals(self):
        self.write_state()
        plan = reset._prepare_directory(self.directory)
        original_move = reset._Store.move
        failed = False

        def fail_once(store, source, destination, item):
            nonlocal failed
            if source == reset._NAMES[1] and not failed:
                failed = True
                raise OSError("synthetic failure")
            return original_move(store, source, destination, item)

        with mock.patch.object(reset._Store, "move", fail_once):
            with self.assertRaises(OSError):
                reset._complete_directory(plan, True)
        self.assertTrue(failed)
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        self.assertEqual(self.notice_path.read_bytes(), self.notice)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.journal.exists())

    def test_cleanup_failure_restores_original_bytes(self):
        self.write_state()
        plan = reset._prepare_directory(self.directory)
        original_remove = reset._Store.remove
        failed = False

        def fail_once(store, name, item):
            nonlocal failed
            if name.startswith("stage-") and name.endswith("-1") and not failed:
                failed = True
                raise OSError("synthetic cleanup failure")
            return original_remove(store, name, item)

        with mock.patch.object(reset._Store, "remove", fail_once):
            with self.assertRaises(OSError):
                reset._complete_directory(plan, True)
        self.assertTrue(failed)
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        self.assertEqual(self.notice_path.read_bytes(), self.notice)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.journal.exists())

    def test_interrupted_uncommitted_transaction_is_restored(self):
        self.write_state()
        plan = reset._prepare_directory(self.directory)
        transaction = uuid.uuid4().hex
        journal = {
            "schema": "shadowplayer-upgrade-reset-journal/1", "transaction": transaction,
            "items": [{"name": item.name, "identity": list(item.identity), "sha256": item.digest}
                      for item in plan.items],
        }
        with reset._Store(self.directory) as store:
            store.create_file(reset._JOURNAL, reset._encode(journal))
            store.move(plan.items[0].name, reset._stage(transaction, 0), plan.items[0])
        pending = reset._prepare_directory(self.directory)
        self.assertEqual(pending.items, plan.items)
        self.assertIsNotNone(pending.journal)
        self.assertTrue(self.journal.exists())
        self.assertFalse(self.prefs_path.exists())
        self.assertEqual(self.notice_path.read_bytes(), self.notice)
        self.assertFalse(reset._complete_directory(pending, False))
        self.assertTrue(self.journal.exists())
        self.assertFalse(self.prefs_path.exists())
        self.assertTrue(reset._complete_directory(pending, True))
        self.assertFalse(self.prefs_path.exists())
        self.assertFalse(self.notice_path.exists())
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.receipt.read_bytes(), reset._RECEIPT_BYTES)

    def test_read_only_inspection_never_writes_or_uses_network_consent(self):
        plan, preferences = reset._read_only_state(self.directory)
        self.assertTrue(plan.read_only)
        self.assertFalse(plan.completed)
        self.assertFalse(preferences["storage_consent"])
        self.assertFalse(preferences["notice_current"])
        self.assertFalse(self.receipt.exists())
        with self.assertRaises(reset.ResetError):
            reset._complete_directory(plan, True)

        self.write_state()
        with self.assertRaises(reset.ResetError):
            reset._read_only_state(self.directory)
        self.assertFalse(self.receipt.exists())
        self.write_fixture(self.receipt, reset._RECEIPT_BYTES)
        self.write_fixture(self.notice_path, b'{"version":"2026-12-15-r1"}')
        with self.assertRaises(reset.ResetError):
            reset._read_only_state(self.directory)  # Old notice version remains untrusted here.
        from shadowplayer_worker.privacy.privacy_notice import NOTICE_VERSION

        self.write_fixture(self.notice_path, reset._encode({"version": NOTICE_VERSION}))
        plan, preferences = reset._read_only_state(self.directory)
        self.assertTrue(plan.completed)
        self.assertEqual(preferences["display_language"], "en-US")
        self.assertEqual(preferences["recent_projects"], [])
        self.assertFalse(preferences["storage_consent"])
        self.assertTrue(preferences["notice_current"])
        self.notice_path.unlink()
        _, no_notice = reset._read_only_state(self.directory)
        self.assertFalse(no_notice["notice_current"])
        self.assertFalse(self.notice_path.exists())
        self.write_fixture(self.notice_path, reset._encode({"version": NOTICE_VERSION}))
        value = reset._json(self.preferences)
        value["update_check_permission"] = True
        self.write_fixture(self.prefs_path, reset._encode(value))
        with self.assertRaises(reset.ResetError):
            reset._read_only_state(self.directory)
        self.assertEqual(self.prefs_path.read_bytes(), reset._encode(value))
        self.assertEqual(self.receipt.read_bytes(), reset._RECEIPT_BYTES)

    def test_linked_state_is_never_followed_or_removed(self):
        target = self.root / "external.json"
        self.write_fixture(target, self.preferences)
        try:
            os.link(target, self.prefs_path)
        except OSError:
            self.skipTest("Hard links are unavailable on this filesystem.")
        with self.assertRaises((reset.ResetError, OSError)):
            reset._prepare_directory(self.directory)
        self.assertEqual(target.read_bytes(), self.preferences)
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)

    def test_symbolic_state_is_never_followed_or_removed(self):
        target = self.root / "external.json"
        self.write_fixture(target, self.notice)
        try:
            self.notice_path.symlink_to(target)
        except OSError:
            self.skipTest("Symbolic links are unavailable on this account.")
        with self.assertRaises((reset.ResetError, OSError)):
            reset._prepare_directory(self.directory)
        self.assertEqual(target.read_bytes(), self.notice)
        self.assertTrue(self.notice_path.is_symlink())

    @unittest.skipIf(os.name == "nt", "Windows pins the directory against renames.")
    def test_directory_swap_stops_without_touching_either_directory(self):
        self.write_state()
        moved = self.root / "moved"
        with reset._Store(self.directory) as store:
            self.directory.rename(moved)
            self.directory.mkdir(mode=0o700)
            replacement = self.directory / "app-preferences.json"
            self.write_fixture(replacement, b"replacement")
            with self.assertRaises(reset.ResetError):
                store.read("app-preferences.json")
        self.assertEqual((moved / "app-preferences.json").read_bytes(), self.preferences)
        self.assertEqual(replacement.read_bytes(), b"replacement")

    def test_source_and_practice_do_not_enter_reset(self):
        with mock.patch.object(reset.sys, "frozen", False, create=True), \
                mock.patch.object(reset, "prepare_upgrade_reset") as prepare:
            self.assertTrue(reset.run_upgrade_reset())
            prepare.assert_not_called()
        with mock.patch.object(reset.sys, "frozen", True, create=True), \
                mock.patch.object(reset.sys, "executable", str(self.root / "ShadowPlayerPractice")), \
                mock.patch.object(reset, "prepare_upgrade_reset") as prepare:
            self.assertTrue(reset.run_upgrade_reset())
            prepare.assert_not_called()


if __name__ == "__main__":
    unittest.main()
