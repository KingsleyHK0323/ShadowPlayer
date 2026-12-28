"""Synthetic checks for local visual data. OpenAI-Codex_VisualNumbers, OpenAI-Codex_VisualKeyData."""

from dataclasses import replace
import hashlib
from pathlib import Path
import tempfile
import unittest
import zipfile

from PIL import Image

from shadowplayer_worker.app.native_visual import MAX_ROWS, NativeVisual, VisualError
from shadowplayer_worker.learning.learning_package import (
    prepare_learning_bundle_preview, prepare_package_preview, save_package_preview,
)
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.teaching.visual_teaching import (
    VisualExample, extract_masked_region_feature,
)


REGION = [0.1, 0.1, 0.9, 0.9]


def feature(pattern):
    """Make independent synthetic images, never read a screen or a user file."""
    image = Image.new("L", (48, 32))
    image.putdata([
        220 if (x < 24 if pattern == "vertical" else
                y < 16 if pattern == "horizontal" else x >= 24) else 30
        for y in range(32) for x in range(48)
    ])
    try:
        return extract_masked_region_feature(image, mask_applied=True).to_dict()
    finally:
        image.close()


class NativeVisualTests(unittest.TestCase):
    def setUp(self):
        self.visual = NativeVisual()
        self.vertical = feature("vertical")
        self.horizontal = feature("horizontal")
        self.other = feature("other")

    def tearDown(self):
        self.visual.close()

    def call(self, op, **params):
        return self.visual.handle(op, dict(params, confirmed=True))

    def add(self, rows, descriptor, label):
        return self.call("visual_add", examples=rows, feature=descriptor,
                         region=REGION, label=label)

    def recognize(self, rows, descriptor):
        return self.call("visual_recognize", examples=rows, feature=descriptor,
                         region=REGION)

    def trained(self):
        rows = []
        for descriptor, label in (
            (self.vertical, "Vertical"), (self.vertical, "Vertical"),
            (self.horizontal, "Horizontal"), (self.horizontal, "Horizontal"),
        ):
            rows = self.add(rows, descriptor, label)["examples"]
        return rows

    def test_independent_examples_and_label_identity(self):
        first = self.add([], self.vertical, "Vertical")
        second = self.add(first["examples"], self.vertical, "Vertical")
        self.assertEqual((second["count"], second["labels"], second["ready"]), (2, 1, False))
        a, b = second["examples"]
        self.assertEqual((a["example_id"], b["example_id"]), (1, 2))
        self.assertEqual((a["segment_id"], b["segment_id"]), (1, 2))
        self.assertEqual(a["label_id"], b["label_id"])
        for row in (a, b):
            self.assertEqual(row["relative_time_ms"], 0)
            self.assertEqual(row["input_source"], "no_action")
            self.assertIsNone(row["action"])
        self.assertEqual(first["count"], 1)

    def test_readiness_recognition_and_conflict(self):
        rows = self.trained()
        self.assertTrue(self.add(rows, self.vertical, "Vertical")["ready"])
        self.assertEqual(self.recognize(rows[:3], self.vertical),
                         {"status": "insufficient", "label": "", "support": 0})
        self.assertEqual(self.recognize(rows, self.vertical),
                         {"status": "supported", "label": "Vertical", "support": 2})
        unknown = self.recognize(rows, self.other)
        self.assertEqual(unknown, {"status": "unknown", "label": "", "support": 0})
        conflict = self.add([], self.vertical, "A")["examples"]
        conflict = self.add(conflict, self.vertical, "A")["examples"]
        conflict = self.add(conflict, self.vertical, "B")["examples"]
        conflict = self.add(conflict, self.vertical, "B")["examples"]
        self.assertEqual(self.recognize(conflict, self.vertical),
                         {"status": "conflict", "label": "", "support": 0})

    def add_key(self, rows, descriptor, label, direction):
        return self.call("visual_add", examples=rows, feature=descriptor, region=REGION,
                         label=label, input_source="keyboard", action=direction)

    def recognize_key(self, rows, descriptor):
        return self.call("visual_recognize", examples=rows, feature=descriptor, region=REGION,
                         action_source="keyboard")

    def test_keyboard_pairs_and_exact_integer_actions(self):
        params = {"examples": [], "feature": self.vertical, "region": REGION,
                  "label": "Vertical", "confirmed": True}
        for extra in ({"input_source": "keyboard"}, {"action": -1},
                      {"input_source": "mouse", "action": -1},
                      {"input_source": "no_action", "action": None},
                      *({"input_source": "keyboard", "action": value}
                        for value in (True, False, -1.0, 1.0, 0, None, "1", 2))):
            with self.subTest(extra=extra), self.assertRaises(VisualError):
                self.visual.handle("visual_add", {**params, **extra})
        for direction in (-1, 1):
            row = self.add_key([], self.vertical, "Vertical", direction)["examples"][0]
            self.assertEqual(row["input_source"], "keyboard")
            self.assertIs(type(row["action"]), float)
            self.assertEqual(row["action"], float(direction))
        for source, action in (("keyboard", 0), ("keyboard", True), ("keyboard", None),
                               ("mouse", 1), ("unknown", None), ("no_action", 0)):
            row = dict(self.add([], self.vertical, "Vertical")["examples"][0],
                       input_source=source, action=action)
            with self.subTest(source=source, action=action), self.assertRaises(VisualError):
                self.recognize([row], self.vertical)
        for source in (None, True, "mouse", "no_action", ""):
            with self.subTest(source=source), self.assertRaises(VisualError):
                self.call("visual_recognize", examples=[], feature=self.vertical,
                          region=REGION, action_source=source)

    def test_keyboard_support_is_separate_and_conflicts_abstain(self):
        rows = []
        for descriptor, label, direction in ((self.vertical, "Vertical", -1),
                                             (self.vertical, "Vertical", -1),
                                             (self.horizontal, "Horizontal", 1),
                                             (self.horizontal, "Horizontal", 1)):
            rows = self.add_key(rows, descriptor, label, direction)["examples"]
        self.assertEqual(self.recognize_key(rows, self.vertical),
                         {"status": "supported", "label": "Vertical", "support": 2,
                          "direction": -1, "direction_support": 2})
        self.assertEqual(self.recognize_key(rows, self.horizontal),
                         {"status": "supported", "label": "Horizontal", "support": 2,
                          "direction": 1, "direction_support": 2})
        self.assertEqual(self.recognize(rows, self.vertical),
                         {"status": "supported", "label": "Vertical", "support": 2})
        rows = self.add(rows, self.vertical, "Vertical")["examples"]
        self.assertEqual(self.recognize_key(rows, self.vertical)["direction_support"], 2)
        rows = self.add_key(rows, self.vertical, "Vertical", 1)["examples"]
        result = self.recognize_key(rows, self.vertical)
        self.assertEqual((result["status"], result["label"], result["support"]),
                         ("supported", "Vertical", 4))
        self.assertEqual((result["direction"], result["direction_support"]), (None, 0))
        self.assertIsNone(self.recognize_key(rows, self.other)["direction"])
        self.assertEqual(self.recognize_key(rows[:3], self.vertical),
                         {"status": "insufficient", "label": "", "support": 0,
                          "direction": None, "direction_support": 0})

    def test_keyboard_insufficient_and_label_conflict_do_not_infer_direction(self):
        rows = self.add_key([], self.vertical, "A", -1)["examples"]
        rows = self.add(rows, self.vertical, "A")["examples"]
        rows = self.add(rows, self.horizontal, "B")["examples"]
        rows = self.add(rows, self.horizontal, "B")["examples"]
        self.assertEqual(self.recognize_key(rows, self.vertical),
                         {"status": "supported", "label": "A", "support": 2,
                          "direction": None, "direction_support": 0})
        rows = self.add_key(rows, self.vertical, "C", 1)["examples"]
        rows = self.add_key(rows, self.vertical, "C", 1)["examples"]
        self.assertEqual(self.recognize_key(rows, self.vertical),
                         {"status": "conflict", "label": "", "support": 0,
                          "direction": None, "direction_support": 0})

    def test_keyboard_visual_v6_round_trip_preserves_mixed_rows(self):
        rows = self.add_key([], self.vertical, "Vertical", -1)["examples"]
        rows = self.add_key(rows, self.vertical, "Vertical", -1)["examples"]
        rows = self.add(rows, self.horizontal, "Horizontal")["examples"]
        rows = self.add_key(rows, self.horizontal, "Horizontal", 1)["examples"]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).absolute() / "keyboard.zip"
            self.call("visual_export", path=str(path), examples=rows)
            original = path.read_bytes()
            loaded = self.call("visual_open", path=str(path))["examples"]
            self.assertEqual(loaded, rows)
            self.assertEqual([row["input_source"] for row in loaded],
                             ["keyboard", "keyboard", "no_action", "keyboard"])
            self.assertEqual([row["action"] for row in loaded], [-1.0, -1.0, None, 1.0])
            self.assertEqual(self.recognize_key(loaded, self.vertical)["direction"], -1)
            with self.assertRaises(VisualError):
                self.call("visual_export", path=str(path), examples=loaded)
            self.assertEqual(path.read_bytes(), original)

    def test_remove_exact_id_and_revalidate(self):
        rows = self.trained()
        result = self.call("visual_remove", examples=rows, example_id=2)
        self.assertEqual([row["example_id"] for row in result["examples"]], [1, 3, 4])
        self.assertFalse(result["ready"])
        self.assertEqual(len(rows), 4)
        for identifier in (True, 0, 999, "2"):
            with self.subTest(identifier=identifier), self.assertRaises(VisualError):
                self.call("visual_remove", examples=rows, example_id=identifier)

    def test_reject_unconfirmed_malformed_and_inconsistent_data(self):
        rows = self.trained()
        for params in (
            {"examples": rows, "feature": self.vertical, "region": REGION, "confirmed": 1},
            {"examples": rows, "feature": self.vertical, "region": [0, 0, 0.1, 0.1],
             "confirmed": True},
            {"examples": rows, "feature": self.vertical, "region": REGION,
             "confirmed": True, "extra": None},
        ):
            with self.subTest(params=list(params)), self.assertRaises(VisualError):
                self.visual.handle("visual_recognize", params)
        for change in ({"example_id": True}, {"action": 0.0},
                       {"input_source": "keyboard"}, {"label_id": 99}):
            damaged = [dict(row) for row in rows]
            damaged[0].update(change)
            with self.subTest(change=change), self.assertRaises(VisualError):
                self.recognize(damaged, self.vertical)
        for label in ("", " leading", "a" * 33, None):
            with self.subTest(label=label), self.assertRaises(VisualError):
                self.add(rows, self.vertical, label)
        with self.assertRaises(VisualError):
            self.call("visual_open", path="../private.zip")
        with self.assertRaises(VisualError) as error:
            self.visual.handle("not_an_operation", {})
        self.assertEqual(str(error.exception), "unknown_op")

    def test_row_and_byte_limits(self):
        rows = []
        for index in range(MAX_ROWS):
            # Build valid independent segments without repeatedly fitting a model.
            row = VisualExample.from_dict(self.add([], self.vertical, "A")["examples"][0])
            rows.append(replace(row, example_id=index + 1, segment_id=index + 1).to_dict())
        with self.assertRaises(VisualError):
            self.add(rows, self.vertical, "A")
        with self.assertRaises(VisualError):
            self.recognize(rows + [rows[-1]], self.vertical)
        with self.assertRaises(VisualError):
            self.recognize([{"oversize": "x" * (768 * 1024)}], self.vertical)

    def test_v6_export_open_and_no_overwrite(self):
        rows = self.trained()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).absolute() / "visual.zip"
            result = self.call("visual_export", path=str(path), examples=rows)
            original = path.read_bytes()
            self.assertEqual(result, {"bytes": len(original),
                                      "sha256": hashlib.sha256(original).hexdigest()})
            self.assertEqual(self.call("visual_open", path=str(path))["examples"], rows)
            with self.assertRaises(VisualError):
                self.call("visual_export", path=str(path), examples=rows)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(self.recognize(rows, self.horizontal)["label"], "Horizontal")

    def test_mixed_and_hostile_archives_are_unchanged(self):
        row = VisualExample.from_dict(self.add([], self.vertical, "A")["examples"][0])
        mixed = replace(row, action=0.0, input_source="keyboard")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).absolute()
            path = root / "mixed.zip"
            preview = prepare_learning_bundle_preview(
                None, source_category="unknown", consent_scope="this_local_export_only",
                sample_sources=(), visual_examples=(mixed,),
            )
            save_package_preview(preview, path)
            original = path.read_bytes()
            with self.assertRaises(VisualError):
                self.call("visual_open", path=str(path))
            self.assertEqual(path.read_bytes(), original)
            nested = root / "nested"
            nested.mkdir()
            hostile = nested / "hostile.zip"
            with zipfile.ZipFile(hostile, "w") as archive:
                archive.writestr("../outside.txt", "synthetic")
            hostile_bytes = hostile.read_bytes()
            with self.assertRaises(VisualError):
                self.call("visual_open", path=str(hostile))
            self.assertEqual(hostile.read_bytes(), hostile_bytes)
            self.assertFalse((root.parent / "outside.txt").exists())

    def test_older_valid_packages_are_rejected(self):
        policy = PlayStyle()
        for index in range(12):
            policy.record(float(index), float(index % 2), 2.0, -1 if index % 2 else 1)
        self.assertTrue(policy.train())
        with tempfile.TemporaryDirectory() as folder:
            for version, extra in ((4, {}), (5, {"sample_sources": ["unknown"] * 12})):
                path = Path(folder).absolute() / ("v%d.zip" % version)
                preview = prepare_package_preview(
                    policy, source_category="unknown", consent_scope="this_local_export_only",
                    **extra,
                )
                save_package_preview(preview, path)
                original = path.read_bytes()
                with self.subTest(version=version), self.assertRaises(VisualError):
                    self.call("visual_open", path=str(path))
                self.assertEqual(path.read_bytes(), original)

    def test_hard_link_is_not_opened(self):
        import os

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).absolute()
            path = root / "original.zip"
            rows = self.add([], self.vertical, "A")["examples"]
            self.call("visual_export", path=str(path), examples=rows)
            link = root / "linked.zip"
            try:
                os.link(path, link)
            except OSError:
                self.skipTest("Hard links are unavailable on this host")
            original = path.read_bytes()
            with self.assertRaises(VisualError):
                self.call("visual_open", path=str(link))
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(link.read_bytes(), original)

    def test_link_paths_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).absolute()
            path = root / "original.zip"
            rows = self.add([], self.vertical, "A")["examples"]
            self.call("visual_export", path=str(path), examples=rows)
            link = root / "link.zip"
            try:
                link.symlink_to(path)
            except OSError:
                self.skipTest("Symbolic links are unavailable on this host")
            original = path.read_bytes()
            with self.assertRaises(VisualError):
                self.call("visual_open", path=str(link))
            with self.assertRaises(VisualError):
                self.call("visual_export", path=str(link), examples=rows)
            self.assertTrue(link.is_symlink())
            self.assertEqual(path.read_bytes(), original)


# Signature: OpenAI-Codex_VisualNumbers
