"""Scope isolation and selection tests. OpenAI-Codex_scope_preview."""

from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.scope_preview import Target, selection, snapshot


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.target = Target(100, 101, 102, "Fixture", "TestWindow", (800, 450))
        self.api = Mock()
        self.api.identify.return_value = self.target
        self.api.render.return_value.size = self.target.size

    def test_reverse_drag_rounds_inward(self):
        self.assertEqual(selection((99, 99), (1, 1), (100, 100), (250, 150)), (3, 2, 247, 148))

    def test_drag_clamped_to_source(self):
        self.assertEqual(selection((-1, -2), (300, 300), (200, 100), (400, 200)), (0, 0, 400, 200))

    def test_empty_and_invalid_regions_rejected(self):
        for end in ((0, 10), (10, 0), (-2, 2)):
            with self.assertRaises(ValueError):
                selection((0, 0), end, (100, 100), (800, 450))

    def test_no_implicit_selection(self):
        for target in (None, replace(self.target, handle=0)):
            with self.assertRaises(ValueError):
                snapshot(self.api, target)
        self.api.render.assert_not_called()

    def test_closed_minimized_or_replaced_window(self):
        for changed in (None, replace(self.target, pid=222), replace(self.target, thread=12),
                        replace(self.target, title="Different"), replace(self.target, size=(400, 230))):
            self.api.identify.return_value = changed
            with self.assertRaises(ValueError):
                snapshot(self.api, self.target)
        self.api.render.assert_not_called()

    def test_check_after_capture(self):
        self.api.identify.side_effect = [self.target, None]
        with self.assertRaises(ValueError):
            snapshot(self.api, self.target)
        self.api.render.return_value.close.assert_called_once()

    def test_unexpected_frame_size(self):
        self.api.render.return_value.size = (900, 450)
        with self.assertRaises(ValueError):
            snapshot(self.api, self.target)
        self.api.render.return_value.close.assert_called_once()

    def test_single_capture_and_no_fallback(self):
        self.assertIs(snapshot(self.api, self.target), self.api.render.return_value)
        self.api.render.assert_called_once_with(100, (800, 450))
        self.api.render.side_effect = OSError("unsupported")
        with self.assertRaises(OSError):
            snapshot(self.api, self.target)
        self.assertEqual(self.api.render.call_count, 2)


if __name__ == "__main__":
    unittest.main()
