"""Region boundaries and early rejection. OpenAI-Codex."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src" / "python"))
from shadowplayer_worker.region_preview import bounds, capture


class RegionTests(unittest.TestCase):
    def test_reverse_and_forward(self):
        for a, b in [((2, 3), (10, 9)), ((10, 9), (2, 3))]:
            self.assertEqual(bounds(a, b, (10, 9)), (2, 3, 10, 9))

    def test_reject_before_read(self):
        for area in [(-1, 0, 3, 4), (2, 2, 2, 4), (1, 0, 3, 11), (0, 0, 11, 4)]:
            with self.assertRaises(ValueError):
                capture(area, (10, 10), None)

    def test_pixel_limit(self):
        with self.assertRaises(ValueError):
            bounds((0, 0), (6000, 6000), (6000, 6000))
