"""Synthetic checks for the bounded 1.1.1 reset contract. OpenAI-Codex_SourceCode05, OpenAI-Codex_ResetPOSIX, OpenAI-Codex_WinStoreLock."""

import base64
import ctypes
import hashlib
import os
from pathlib import Path
import stat
import sys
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
            win.details(handle, directory, True, reset._file_limit(path.name))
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
        self.write_fixture(self.notice_path, b'{"version":"2026-12-13-r1"}')
        with self.assertRaises(reset.ResetError):
            reset._complete_directory(plan, True)
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        self.assertEqual(self.notice_path.read_bytes(), b'{"version":"2026-12-13-r1"}')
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

    # OpenAI-Codex_KnownState: verify the native rename layout without opening a file.
    def test_rename_buffer_has_aligned_terminated_utf16_filename(self):
        destination = self.root / "\U0001f600" / "state.json"
        buffer, size = reset._rename_buffer(destination)
        info = reset._RenameInfo.from_buffer(buffer)
        offset = reset._RenameInfo.name.offset
        raw = str(destination).encode("utf-16-le")
        self.assertEqual(ctypes.addressof(buffer) % ctypes.alignment(reset._RenameInfo), 0)
        self.assertEqual(info.flags, 0)
        self.assertIsNone(info.root)
        self.assertEqual(info.length, len(raw))
        self.assertGreaterEqual(size, offset + len(raw) + 2)
        self.assertEqual(ctypes.string_at(ctypes.addressof(buffer) + offset, len(raw) + 2),
                         raw + b"\x00\x00")
        for invalid in (Path("relative.json"), self.root / ".." / "state.json",
                        self.root / "bad name.json", self.root / "con.json", self.root / "state."):
            with self.subTest(invalid=invalid), self.assertRaises(reset.ResetError):
                reset._rename_buffer(invalid)

    def test_only_published_notice_versions_can_be_reset(self):
        for version in ("2026-12-13", "2026-12-13-r1", "2026-12-16-r1", None):
            with self.subTest(version=version):
                data = reset._encode({"version": version})
                self.write_fixture(self.notice_path, data)
                plan = reset._prepare_directory(self.directory)
                self.assertEqual(tuple(item.name for item in plan.items), (reset._NAMES[1],))
                self.assertFalse(reset._complete_directory(plan, False))
                self.assertEqual(self.notice_path.read_bytes(), data)
                self.assertFalse(self.journal.exists())
                self.assertFalse(self.receipt.exists())
        for data in (b'{"version":"2099-01-01-r1"}', b'{"version":"2026-12-13-r2"}',
                     b'{"version":"2026-12-16"}', b'{"version":"2026-12-16-r2"}',
                     b'{"version":"2026-12-16-r1","extra":true}', b'{"version":'):
            with self.subTest(data=data):
                self.write_fixture(self.notice_path, data)
                with self.assertRaises(reset.ResetError):
                    reset._prepare_directory(self.directory)
                self.assertEqual(self.notice_path.read_bytes(), data)
                self.assertFalse(self.journal.exists())
                self.assertFalse(self.receipt.exists())

    def test_maximum_preferences_are_restored_without_loss(self):
        prefix = str(self.root) + os.sep
        path = prefix + "\U0001f600" * (2048 - len(prefix) - 4) + ".zip"
        row = {"path": path, "name": Path(path).name[:128], "sample_count": 2048,
               "updated_at": "\U0001f600" * 64}
        value = reset._json(self.preferences)
        value["recent_projects"] = [row.copy() for _ in range(10)]
        data = reset._encode(value)
        self.assertEqual(len(path), 2048)
        self.assertGreater(len(data), reset._LIMIT)
        self.assertLessEqual(len(data), reset._PREFERENCES_LIMIT)
        self.write_fixture(self.prefs_path, data)
        self.write_fixture(self.notice_path, self.notice)
        plan = reset._prepare_directory(self.directory)
        original_move = reset._Store.move

        def fail_notice(store, source, destination, item):
            if source == reset._NAMES[1]:
                raise OSError("synthetic failure")
            return original_move(store, source, destination, item)

        with mock.patch.object(reset._Store, "move", fail_notice):
            with self.assertRaises(OSError):
                reset._complete_directory(plan, True)
        self.assertEqual(self.prefs_path.read_bytes(), data)
        self.assertEqual(self.notice_path.read_bytes(), self.notice)
        self.assertFalse(self.journal.exists())
        self.assertFalse(self.receipt.exists())
        self.assertTrue(reset._complete_directory(reset._prepare_directory(self.directory), True))
        self.assertEqual(self.receipt.read_bytes(), reset._RECEIPT_BYTES)

    @unittest.skipUnless(sys.platform == "linux", "XDG applies to Linux.")
    def test_missing_xdg_parents_are_created_only_for_explicit_write(self):
        base = self.root / "new" / "nested" / "config"
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(base)}):
            plan = reset.prepare_upgrade_reset()
            self.assertFalse(base.exists())
            self.assertIsNone(plan.directory_identity)
            self.assertTrue(reset.ensure_upgrade_receipt())
            self.assertEqual((base / "ShadowPlayer" / reset._RECEIPT).read_bytes(),
                             reset._RECEIPT_BYTES)
            for directory in (base.parent.parent, base.parent, base, base / "ShadowPlayer"):
                self.assertEqual(directory.stat().st_uid, os.geteuid())
                self.assertEqual(stat.S_IMODE(directory.stat().st_mode) & 0o077, 0)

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
        self.write_fixture(self.notice_path, b'{"version":"2026-12-13-r1"}')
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

    def _posix_journal(self, store, plan):
        transaction = uuid.uuid4().hex
        entries = []
        for item in plan.items:
            file = store._verify(item.name, item)
            entries.append({"name": item.name, "identity": list(item.identity),
                            "sha256": item.digest, "data": base64.b64encode(file.data).decode("ascii")})
        data = reset._encode({"schema": "shadowplayer-upgrade-reset-journal/2",
                              "transaction": transaction, "items": entries})
        store.create_file(reset._JOURNAL, data)
        return transaction, data

    @unittest.skipIf(os.name == "nt", "POSIX isolation uses directory descriptors.")
    def test_replacement_after_verification_is_restored_not_deleted(self):
        self.write_state()
        saved = self.directory / "saved-original.json"
        replacement = b"unrelated replacement"
        with reset._Store(self.directory) as store:
            item = store.read(reset._NAMES[0]).item(reset._NAMES[0])
            rename = store._posix_rename
            swapped = False

            def swap_before_isolation(source, destination):
                nonlocal swapped
                if source == item.name and not swapped:
                    swapped = True
                    self.prefs_path.rename(saved)
                    self.write_fixture(self.prefs_path, replacement)
                return rename(source, destination)

            with mock.patch.object(store, "_posix_rename", swap_before_isolation):
                with self.assertRaises(reset.ResetError):
                    store.remove(item.name, item)
        self.assertTrue(swapped)
        self.assertEqual(saved.read_bytes(), self.preferences)
        self.assertEqual(self.prefs_path.read_bytes(), replacement)
        self.assertFalse((self.directory / reset._retired(item.name)).exists())

    @unittest.skipIf(os.name == "nt", "POSIX isolation uses directory descriptors.")
    def test_replaced_isolated_link_is_never_unlinked(self):
        self.write_state()
        external = self.root / "external.json"
        saved = self.directory / "saved-original.json"
        self.write_fixture(external, b"external data")
        with reset._Store(self.directory) as store:
            item = store.read(reset._NAMES[0]).item(reset._NAMES[0])
            unlink = store._unlink_isolated

            def replace_isolated(name, expected):
                isolated = self.directory / name
                isolated.rename(saved)
                os.link(external, isolated)
                return unlink(name, expected)

            try:
                with mock.patch.object(store, "_unlink_isolated", replace_isolated):
                    with self.assertRaises((reset.ResetError, OSError)):
                        store.remove(item.name, item)
            except OSError as error:
                if not saved.exists():
                    raise
                raise AssertionError("Unexpected isolation failure") from error
        self.assertEqual(saved.read_bytes(), self.preferences)
        self.assertEqual(external.read_bytes(), b"external data")
        self.assertEqual(self.prefs_path.read_bytes(), b"external data")
        self.assertEqual(external.stat().st_nlink, 2)

    @unittest.skipIf(os.name == "nt", "POSIX journals contain bounded recovery bytes.")
    def test_restart_during_rollback_restores_already_removed_state(self):
        self.write_state()
        plan = reset._prepare_directory(self.directory)
        with reset._Store(self.directory) as store:
            transaction, _ = self._posix_journal(store, plan)
            for index, item in enumerate(plan.items):
                store.move(item.name, reset._stage(transaction, index), item)
            store.create_file(reset._RECEIPT, reset._RECEIPT_BYTES)
            store.remove(reset._stage(transaction, 0), plan.items[0])
            receipt = store.read(reset._RECEIPT).item(reset._RECEIPT)
            store.move(reset._RECEIPT, reset._retired(reset._RECEIPT), receipt)
        pending = reset._prepare_directory(self.directory)
        self.assertIsNotNone(pending.journal)
        self.assertFalse(reset._complete_directory(pending, False))
        with reset._Store(self.directory) as store:
            reset._recover(store)
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        self.assertEqual(self.notice_path.read_bytes(), self.notice)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.journal.exists())
        self.assertFalse((self.directory / reset._retired(reset._RECEIPT)).exists())

    @unittest.skipIf(os.name == "nt", "POSIX journal isolation is not used on Windows.")
    def test_isolated_journal_is_recognized_without_writing_until_confirmed(self):
        self.write_state()
        plan = reset._prepare_directory(self.directory)
        with reset._Store(self.directory) as store:
            transaction, data = self._posix_journal(store, plan)
            store.move(plan.items[0].name, reset._stage(transaction, 0), plan.items[0])
            journal = store.read(reset._JOURNAL).item(reset._JOURNAL)
            store.move(reset._JOURNAL, reset._retired(reset._JOURNAL), journal)
        isolated = self.directory / reset._retired(reset._JOURNAL)
        pending = reset._prepare_directory(self.directory)
        self.assertTrue(pending.journal_isolated)
        self.assertFalse(reset._complete_directory(pending, False))
        self.assertEqual(isolated.read_bytes(), data)
        self.assertFalse(self.journal.exists())
        self.assertTrue(reset._complete_directory(pending, True))
        self.assertFalse(isolated.exists())
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.receipt.read_bytes(), reset._RECEIPT_BYTES)

    @unittest.skipIf(os.name == "nt", "POSIX uses deterministic exclusive temporary names.")
    def test_unverified_temporary_and_corrupt_journal_are_preserved(self):
        self.write_state()
        temporary = self.directory / reset._temp_name(reset._JOURNAL)
        self.write_fixture(temporary, b"partial or unrelated")
        with self.assertRaises(reset.ResetError):
            reset._prepare_directory(self.directory)
        self.assertEqual(temporary.read_bytes(), b"partial or unrelated")
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        temporary.unlink()
        plan = reset._prepare_directory(self.directory)
        with reset._Store(self.directory) as store:
            _, data = self._posix_journal(store, plan)
        damaged = data.replace(b'"data":"', b'"data":"!', 1)
        self.write_fixture(self.journal, damaged)
        with self.assertRaises(reset.ResetError):
            reset._prepare_directory(self.directory)
        self.assertEqual(self.journal.read_bytes(), damaged)
        self.assertEqual(self.notice_path.read_bytes(), self.notice)

    @unittest.skipIf(os.name == "nt", "POSIX receipt publication uses a directory sync.")
    def test_receipt_publication_failure_restores_originals(self):
        self.write_state()
        plan = reset._prepare_directory(self.directory)
        create = reset._Store.create_file

        def fail_after_receipt(store, name, data):
            result = create(store, name, data)
            if name == reset._RECEIPT:
                raise OSError("synthetic receipt sync failure")
            return result

        with mock.patch.object(reset._Store, "create_file", fail_after_receipt):
            with self.assertRaises(OSError):
                reset._complete_directory(plan, True)
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        self.assertEqual(self.notice_path.read_bytes(), self.notice)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.journal.exists())
        self.assertFalse((self.directory / reset._retired(reset._RECEIPT)).exists())

    @unittest.skipIf(os.name == "nt", "POSIX journal removal uses a directory sync.")
    def test_final_journal_sync_failure_restores_originals(self):
        self.write_state()
        plan = reset._prepare_directory(self.directory)
        remove = reset._Store.remove
        failed = False

        def fail_after_journal(store, name, item):
            nonlocal failed
            result = remove(store, name, item)
            if name == reset._JOURNAL and not failed:
                failed = True
                raise OSError("synthetic journal sync failure")
            return result

        with mock.patch.object(reset._Store, "remove", fail_after_journal):
            with self.assertRaises(OSError):
                reset._complete_directory(plan, True)
        self.assertTrue(failed)
        self.assertEqual(self.prefs_path.read_bytes(), self.preferences)
        self.assertEqual(self.notice_path.read_bytes(), self.notice)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.journal.exists())
        self.assertFalse((self.directory / reset._retired(reset._RECEIPT)).exists())

    @unittest.skipUnless(os.name == "nt", "Windows uses a directory identity mutex.")
    def test_windows_store_excludes_other_store_until_released(self):
        # OpenAI-Codex_WinProfileGuard
        with reset._Store(self.directory):
            with self.assertRaises(OSError) as error:
                with reset._Store(self.directory):
                    self.fail("A second store acquired the exclusive directory.")
            self.assertEqual(error.exception.winerror, 32)
        # An ancestor lock must not prevent writing or renaming a direct child.
        with reset._Store(self.root):
            with reset._Store(self.directory) as store:
                store.create_file(reset._RECEIPT, reset._RECEIPT_BYTES)
                receipt = store.read(reset._RECEIPT)
                self.assertEqual(receipt.data, reset._RECEIPT_BYTES)
                store.move(reset._RECEIPT, reset._JOURNAL, receipt.item(reset._RECEIPT))
                moved = store.read(reset._JOURNAL)
                self.assertEqual(moved.data, reset._RECEIPT_BYTES)
                store.move(reset._JOURNAL, reset._RECEIPT, moved.item(reset._JOURNAL))
        with reset._Store(self.directory) as reopened:
            self.assertEqual(reopened.read(reset._RECEIPT).data, reset._RECEIPT_BYTES)

    @unittest.skipUnless(os.name == "nt", "Windows uses a directory identity mutex.")
    def test_windows_mutex_failure_and_reacquisition(self):
        # OpenAI-Codex_WinStoreLock: a failed acquisition must close pinned handles.
        with mock.patch.object(reset._Windows, "lock_directory", side_effect=OSError(5, "synthetic")) as lock:
            with self.assertRaises(OSError):
                with reset._Store(self.directory):
                    self.fail("A failed mutex must not open the store.")
            lock.assert_called_once()
        with reset._Store(self.directory):
            pass
        with reset._Store(self.directory):
            pass

    @unittest.skipUnless(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
                         and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
                         "Independent mutex process check requires a hosted Windows runner.")
    def test_windows_mutex_excludes_independent_process(self):
        import subprocess

        # The child opens only this synthetic fixture through the same store helper.
        child = (
            "import sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from shadowplayer_worker.app import upgrade_reset as reset\n"
            "try:\n"
            "    with reset._Store(sys.argv[2]):\n"
            "        pass\n"
            "except OSError as error:\n"
            "    sys.exit(0 if sys.argv[3] == 'locked' and error.winerror == 32 else 2)\n"
            "except Exception:\n"
            "    sys.exit(3)\n"
            "sys.exit(0 if sys.argv[3] == 'open' else 4)\n"
        )
        def check(state):
            result = subprocess.run(
                [sys.executable, "-B", "-I", "-c", child,
                 str(Path(reset.__file__).parents[2]), str(self.directory), state],
                capture_output=True, timeout=20, check=False,
            )
            self.assertEqual(result.returncode, 0)

        with reset._Store(self.directory):
            check("locked")
        check("open")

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


# OpenAI-Codex_WindowsSeedAW: Exercise the real read-only Windows startup on owned fixtures.
@unittest.skipUnless(
    os.name == "nt" and sys.platform == "win32"
    and os.environ.get("GITHUB_ACTIONS") == "true"
    and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    and os.environ.get("RUNNER_OS") == "Windows",
    "The seeded Windows profile check requires a hosted Windows runner.",
)
class WindowsSeedTests(unittest.TestCase):
    # Reuse the existing current-token ownership checks for synthetic files only.
    _own_fixture = UpgradeResetTests._own_fixture

    def test_seeded_redirected_profile_is_read_only(self):
        from shadowplayer_worker.app import native_profile as native

        stage = "guard"
        try:
            temp = Path(os.environ["RUNNER_TEMP"])
            if not temp.is_absolute() or ".." in temp.parts or len(temp.anchor) != 3:
                raise ValueError("guard")
            for path in (*reversed(temp.parents), temp):
                info = path.lstat()
                if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                        or getattr(info, "st_file_attributes", 0) & 0x400):
                    raise ValueError("guard")
            self._win = reset._Windows()
            if self._win.drive_type(temp.anchor) != 3:
                raise ValueError("guard")

            stage = "fixture"
            with tempfile.TemporaryDirectory(prefix="shadowplayer-profile-seed-", dir=temp) as root:
                self.root = Path(root)
                self._own_fixture(self.root)
                self.directory = self.root / "ShadowPlayer"
                self.directory.mkdir()
                self._own_fixture(self.directory)
                fixtures = {
                    "notice-acceptance.json": b'{"version":"2026-12-16-r1"}',
                    "app-preferences.json": (
                        b'{"schema":"shadowplayer-app-preferences/1","storage_consent":false,'
                        b'"update_check_permission":false}'
                    ),
                    "upgrade-reset-1.1.1.json": b'{"schema":"shadowplayer-upgrade-reset/1","version":"1.1.1"}',
                }
                for name, data in fixtures.items():
                    path = self.directory / name
                    with path.open("xb") as stream:
                        stream.write(data)
                    self._own_fixture(path)

                def unchanged():
                    if {entry.name for entry in self.root.iterdir()} != {"ShadowPlayer"}:
                        return False
                    if {entry.name for entry in self.directory.iterdir()} != set(fixtures):
                        return False
                    for name, data in fixtures.items():
                        path = self.directory / name
                        info = path.lstat()
                        if (not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)
                                or getattr(info, "st_file_attributes", 0) & 0x400
                                or info.st_nlink != 1 or path.read_bytes() != data):
                            return False
                    return True

                # The redirected directory is new and never the account's real profile.
                with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.root)}):
                    stage = "startup"
                    directory, restricted = reset._startup_profile_directory()
                    self.assertTrue(directory == self.directory and restricted is True, "startup")
                    profile = native.NativeProfile()
                    try:
                        stage = "check"
                        first = profile.handle("profile_check", {})
                        self.assertTrue(type(first) is dict and set(first) == {
                            "reset", "accepted", "updates", "lang", "remember", "stamp"
                        }, "view")
                        self.assertTrue(first["reset"] is False and first["accepted"] is True
                                        and first["updates"] is False and first["remember"] is False
                                        and type(first["lang"]) is int and first["lang"] == 0, "view")
                        stamp = first["stamp"]
                        self.assertTrue(type(stamp) is str and len(stamp) == 64
                                        and all(c in "0123456789abcdef" for c in stamp), "stamp")
                        second = profile.handle("profile_check", {})
                        self.assertTrue(second == first and unchanged(), "repeat")

                        # Valid requests must still be refused without changing the fixture.
                        requests = (
                            ("profile_accept", {"remember": True, "lang": 0}, "read_only"),
                            ("profile_accept", {"remember": False, "lang": 0}, "forget_required"),
                            ("profile_preferences", {"remember": True, "lang": 0}, "read_only"),
                            ("profile_preferences", {"remember": False, "lang": 0}, "read_only"),
                            ("profile_updates", {"enabled": True}, "read_only"),
                            ("profile_updates", {"enabled": False}, "read_only"),
                            ("profile_forget", {"confirmed": True}, "read_only"),
                            ("profile_reset", {"confirmed": True}, "no_pending_reset"),
                            ("profile_reset", {"confirmed": False}, "confirmation_required"),
                        )
                        for index, (op, params, expected) in enumerate(requests):
                            stage = "refusal-" + str(index)
                            try:
                                profile.handle(op, params)
                            except native.ProfileError as error:
                                self.assertTrue(error.code == expected, "refusal")
                            else:
                                self.fail("refusal")
                            self.assertTrue(unchanged(), "fixture-changed")
                        stage = "recheck"
                        self.assertTrue(profile.handle("profile_check", {}) == first, "recheck")
                    finally:
                        profile.close()
                stage = "final-tree"
                self.assertTrue(unchanged(), "fixture-changed")
        except Exception:
            # Do not include paths, account identities, environment values or state bytes.
            raise AssertionError("Windows synthetic profile stage=" + stage) from None

    # OpenAI-Codex_ProfileRegressionAX: Exercise a fully redirected profile in
    # a fresh isolated interpreter so shell-folder discovery has no prior cache.
    def test_full_redirected_profile_in_fresh_interpreter(self):
        import subprocess
        import textwrap

        stage = "guard"
        try:
            temp = Path(os.environ["RUNNER_TEMP"])
            if not temp.is_absolute() or ".." in temp.parts or len(temp.anchor) != 3:
                raise ValueError()
            for path in (*reversed(temp.parents), temp):
                info = path.lstat()
                if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                        or getattr(info, "st_file_attributes", 0) & 0x400):
                    raise ValueError()
            self._win = reset._Windows()
            if self._win.drive_type(temp.anchor) != 3:
                raise ValueError()
            source = Path(__file__).absolute().parents[3] / "src" / "python"
            for path in (*reversed(source.parents), source):
                info = path.lstat()
                if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                        or getattr(info, "st_file_attributes", 0) & 0x400):
                    raise ValueError()
            system_root = os.environ["SystemRoot"]
            if not Path(system_root).is_absolute():
                raise ValueError()

            stage = "fixture"
            with tempfile.TemporaryDirectory(prefix="shadowplayer-full-profile-", dir=temp) as root:
                self.root = Path(root)
                self._own_fixture(self.root)
                profile_root = self.root / "profile"
                local = profile_root / "LocalAppData"
                roaming = profile_root / "RoamingAppData"
                temporary = profile_root / "Temp"
                appdata = profile_root / "AppData"
                state = local / "ShadowPlayer"
                directories = (profile_root, local, roaming, temporary, appdata,
                               appdata / "Local", appdata / "Roaming", state)
                for path in directories:
                    path.mkdir()
                    self._own_fixture(path)
                fixtures = {
                    "notice-acceptance.json": b'{"version":"2026-12-16-r1"}',
                    "app-preferences.json": (
                        b'{"schema":"shadowplayer-app-preferences/1","storage_consent":false,'
                        b'"update_check_permission":false}'
                    ),
                    "upgrade-reset-1.1.1.json": b'{"schema":"shadowplayer-upgrade-reset/1","version":"1.1.1"}',
                }
                for name, data in fixtures.items():
                    path = state / name
                    with path.open("xb") as stream:
                        stream.write(data)
                    self._own_fixture(path)

                def unchanged():
                    children = {
                        self.root: {"profile"},
                        profile_root: {"LocalAppData", "RoamingAppData", "Temp", "AppData"},
                        local: {"ShadowPlayer"}, roaming: set(), temporary: set(),
                        appdata: {"Local", "Roaming"}, appdata / "Local": set(),
                        appdata / "Roaming": set(), state: set(fixtures),
                    }
                    for path, expected in children.items():
                        info = path.lstat()
                        if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
                                or getattr(info, "st_file_attributes", 0) & 0x400
                                or {entry.name for entry in path.iterdir()} != expected):
                            return False
                    for name, data in fixtures.items():
                        path = state / name
                        info = path.lstat()
                        if (not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)
                                or getattr(info, "st_file_attributes", 0) & 0x400
                                or info.st_nlink != 1 or path.read_bytes() != data):
                            return False
                    return True

                def identities():
                    result = {}
                    for path in (self.root, *directories):
                        handle = self._win.open_handle(path, True, write=False)
                        try:
                            result[path] = self._win.details(handle, True, True)
                        finally:
                            self._win.close(handle)
                    for name in fixtures:
                        path = state / name
                        handle = self._win.open_handle(path, False, write=False)
                        try:
                            result[path] = self._win.details(handle, False, True, reset._file_limit(name))
                        finally:
                            self._win.close(handle)
                    return result

                original_ids = identities()
                # No inherited Python settings, credentials, or real profile paths.
                env = {"SystemRoot": system_root, "WINDIR": system_root,
                       "USERPROFILE": str(profile_root), "HOME": str(profile_root),
                       "LOCALAPPDATA": str(local), "APPDATA": str(roaming),
                       "TEMP": str(temporary), "TMP": str(temporary)}
                child = textwrap.dedent(r'''
                    import os
                    import sys
                    from pathlib import Path

                    stage = "import"
                    try:
                        sys.path.insert(0, sys.argv[1])
                        from shadowplayer_worker.app import native_profile as native
                        from shadowplayer_worker.app import upgrade_reset as reset

                        stage = "startup"
                        expected = Path(os.environ["LOCALAPPDATA"]) / "ShadowPlayer"
                        directory, restricted = reset._startup_profile_directory()
                        if directory != expected or restricted is not True:
                            raise ValueError()
                        stage = "check"
                        profile = native.NativeProfile()
                        try:
                            first = profile.handle("profile_check", {})
                            stage = "view"
                            if (type(first) is not dict or set(first) != {
                                    "reset", "accepted", "updates", "lang", "remember", "stamp"}
                                    or first["reset"] is not False or first["accepted"] is not True
                                    or first["updates"] is not False or first["remember"] is not False
                                    or type(first["lang"]) is not int or first["lang"] != 0
                                    or type(first["stamp"]) is not str or len(first["stamp"]) != 64
                                    or any(c not in "0123456789abcdef" for c in first["stamp"])):
                                raise ValueError()
                            stage = "repeat"
                            if profile.handle("profile_check", {}) != first:
                                raise ValueError()
                        finally:
                            profile.close()
                    except BaseException:
                        sys.stdout.buffer.write(("PROFILE_SEED_V1:" + stage + "\n").encode("ascii"))
                        sys.exit(1)
                    sys.stdout.buffer.write(b"PROFILE_SEED_V1:ok\n")
                ''')
                stage = "child"
                result = subprocess.run(
                    [sys.executable, "-I", "-B", "-c", child, str(source)],
                    cwd=profile_root, env=env, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False,
                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=45, check=False,
                )
                stage = "fixture-changed"
                if not unchanged() or identities() != original_ids:
                    raise ValueError()
                stage = "child-response"
                if result.stderr or len(result.stdout) > 64:
                    raise ValueError()
                allowed = ("import", "startup", "check", "view", "repeat")
                for code in allowed:
                    if result.returncode == 1 and result.stdout == ("PROFILE_SEED_V1:" + code + "\n").encode("ascii"):
                        stage = "child-" + code
                        raise ValueError()
                if result.returncode != 0 or result.stdout != b"PROFILE_SEED_V1:ok\n":
                    raise ValueError()
        except Exception:
            # Keep process output, paths, and account details out of test failures.
            raise AssertionError("Windows synthetic profile stage=" + stage) from None

if __name__ == "__main__":
    unittest.main()
