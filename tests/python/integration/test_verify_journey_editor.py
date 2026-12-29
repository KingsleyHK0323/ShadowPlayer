"""Synthetic checks for the hosted editor fixture verifier.

OpenAI-Codex_editor_fixture_v
"""

import hashlib
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from . import verify_journey_editor as editor
from . import verify_native_desktop as qa


def within_budget(deadline):
    qa.require(time.monotonic() < deadline, "journey_timeout")


JOURNEY = SimpleNamespace(qa=qa, within_budget=within_budget)


class JourneyEditorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve() / "home"
        self.home.mkdir()
        self.deadline = time.monotonic() + 30
        self.approval = patch.object(editor, "_approved_home", side_effect=lambda home, journey:
                                     journey.qa.regular_path(home, directory=True))
        self.approval.start()
        self.addCleanup(self.approval.stop)

    def prepare(self):
        return editor.prepare_editor(self.home, self.deadline, JOURNEY)

    def save(self):
        root = self.home / "editor"
        target = root / editor.TARGET
        backups = root / editor.BACKUPS
        backups.mkdir()
        (backups / ("123-" + "a" * 32 + "-" + editor.TARGET + ".bak")).write_bytes(target.read_bytes())
        staged = root / ".synthetic-stage"
        staged.write_bytes(editor._target_bytes(True))
        os.replace(staged, target)
        return root

    def test_exact_fixture_and_replacement(self):
        evidence = self.prepare()
        original = (self.home / "editor" / editor.TARGET).read_bytes()
        self.assertTrue(original.startswith(b"\xef\xbb\xbf"))
        lines = original[3:].decode("utf-8").splitlines(keepends=True)
        self.assertEqual(len(lines), 121)
        for index, line in enumerate(lines):
            self.assertTrue(line.endswith(("\r\n", "\n", "\r")[index % 3]))
            self.assertEqual(line.rstrip("\r\n"), f'{{"i":{index},"v":"繁中{index:03}"}}')
        self.assertEqual(evidence.target[1], hashlib.sha256(original).hexdigest())
        root = self.save()
        editor.verify_editor(self.home, evidence, self.deadline, JOURNEY)
        self.assertEqual((root / editor.UNTOUCHED).read_bytes(), '{"v":"保留"}\n'.encode("utf-8"))

    def test_existing_fixture_is_not_overwritten(self):
        evidence = self.prepare()
        with self.assertRaises(qa.Failure) as caught:
            self.prepare()
        self.assertEqual(caught.exception.code, "editor_exists")
        self.assertEqual((self.home / "editor" / editor.TARGET).read_bytes(), editor._target_bytes(False))
        self.assertIsNotNone(evidence)

    def test_modified_bytes_and_extra_entries_are_rejected(self):
        evidence = self.prepare()
        root = self.save()
        target = root / editor.TARGET
        good = target.read_bytes()
        target.write_bytes(good.replace(b"\r\n", b"\n", 1))
        with self.assertRaises(qa.Failure):
            editor.verify_editor(self.home, evidence, self.deadline, JOURNEY)
        target.write_bytes(good)
        (root / ".unexpected.tmp").write_bytes(b"x")
        with self.assertRaises(qa.Failure):
            editor.verify_editor(self.home, evidence, self.deadline, JOURNEY)

    def test_backup_must_be_unique_and_original(self):
        evidence = self.prepare()
        root = self.save()
        backup = next((root / editor.BACKUPS).iterdir())
        backup.write_bytes(editor._target_bytes(True))
        with self.assertRaises(qa.Failure):
            editor.verify_editor(self.home, evidence, self.deadline, JOURNEY)
        backup.write_bytes(editor._target_bytes(False))
        (root / editor.BACKUPS / ("124-" + "b" * 32 + "-" + editor.TARGET + ".bak")).write_bytes(
            editor._target_bytes(False))
        with self.assertRaises(qa.Failure):
            editor.verify_editor(self.home, evidence, self.deadline, JOURNEY)

    def test_untouched_replacement_and_in_place_save_are_rejected(self):
        evidence = self.prepare()
        root = self.save()
        other = root / editor.UNTOUCHED
        staged = root / ".synthetic-stage"
        staged.write_bytes(editor.OTHER_BYTES)
        os.replace(staged, other)
        with self.assertRaises(qa.Failure) as caught:
            editor.verify_editor(self.home, evidence, self.deadline, JOURNEY)
        self.assertEqual(caught.exception.code, "editor_changed")

    def test_in_place_target_save_is_rejected(self):
        evidence = self.prepare()
        root = self.home / "editor"
        target = root / editor.TARGET
        backups = root / editor.BACKUPS
        backups.mkdir()
        (backups / ("123-" + "a" * 32 + "-" + editor.TARGET + ".bak")).write_bytes(target.read_bytes())
        target.write_bytes(editor._target_bytes(True))
        with self.assertRaises(qa.Failure) as caught:
            editor.verify_editor(self.home, evidence, self.deadline, JOURNEY)
        self.assertEqual(caught.exception.code, "editor_replace")

    def test_parent_replacement_and_expired_deadline_are_rejected(self):
        evidence = self.prepare()
        self.save()
        other_home = self.home.parent / "other"
        other_home.mkdir()
        with self.assertRaises(qa.Failure):
            editor.verify_editor(other_home, evidence, self.deadline, JOURNEY)
        with self.assertRaises(qa.Failure) as caught:
            editor.verify_editor(self.home, evidence, time.monotonic() - 1, JOURNEY)
        self.assertEqual(caught.exception.code, "journey_timeout")

    def test_hard_link_is_rejected_when_supported(self):
        evidence = self.prepare()
        root = self.save()
        other = root / editor.UNTOUCHED
        alias = self.home / "alias"
        try:
            os.link(other, alias)
        except OSError:
            self.skipTest("Hard links unavailable")
        with self.assertRaises(qa.Failure):
            editor.verify_editor(self.home, evidence, self.deadline, JOURNEY)

    def test_approval_rejects_unhosted_environment(self):
        self.approval.stop()
        with patch.dict(os.environ, {"GITHUB_ACTIONS": "false"}, clear=True):
            with self.assertRaises(qa.Failure):
                editor.prepare_editor(self.home, self.deadline, JOURNEY)
        self.assertFalse((self.home / "editor").exists())


# OpenAI-Codex_editor_fixture_v
