"""Synthetic native visual teaching journey. OpenAI-Codex_native111_visual_e2e."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image, ImageDraw

from shadowplayer_worker.app import native_engine, native_monitor
from shadowplayer_worker.app.scope_preview import Target
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry


_SIZE = (96, 80)
_TITLE = "Private Synthetic Window"
_BOUNDS = [8, 8, 72, 72]
_MASKS = [[80, 0, 16, 16]]


def _target():
    bounds = (0, 0, 1024, 768)
    geometry = make_window_geometry(
        client_size=_SIZE, client_origin=(10, 10), client_end=(106, 90),
        dpi=96, monitor_handle=1, monitor_bounds=bounds,
        topology=(MonitorGeometry(1, bounds, True),),
    )
    return Target(1, 10, 11, _TITLE, "Synthetic", _SIZE, geometry)


class _WindowBackend:
    """The only capture substitute: render a fresh synthetic PIL client image."""

    def __init__(self, scene):
        self.scene = scene

    def targets(self):
        return [self.scene["target"]]

    def identify(self, handle):
        target = self.scene["target"]
        return target if handle == target.handle else None

    def foreground_target(self):
        return self.scene["target"]

    def scope_uncovered(self, target, rect, masks):
        return target == self.scene["target"]

    def render(self, handle, size):
        if self.identify(handle) is None or size != _SIZE:
            raise ValueError("Unexpected synthetic target")
        self.scene["captures"] += 1
        index = self.scene["captures"]
        image = Image.new("RGB", size, (35, 35, 35))
        draw = ImageDraw.Draw(image)
        light = 224 - index
        dark = 30 + index
        draw.rectangle((8, 8, 71, 71), fill=(dark, dark, dark))
        if self.scene["pattern"] == "Vertical":
            draw.rectangle((8, 8, 39, 71), fill=(light, light, light))
        elif self.scene["pattern"] == "Horizontal":
            draw.rectangle((8, 8, 71, 39), fill=(light, light, light))
        elif self.scene["pattern"] == "Reverse":
            draw.rectangle((40, 8, 71, 71), fill=(light, light, light))
        else:
            image.close()
            raise ValueError("Unknown synthetic pattern")
        return image

    def close(self):
        pass


class _Session:
    """Exercise the real engine dispatcher with JSON-compatible values."""

    def __init__(self):
        self.engine = native_engine._Engine()

    def call(self, op, **params):
        request = json.loads(json.dumps({"op": op, "params": params}, allow_nan=False))
        result = self.engine.handle(request["op"], request["params"])
        return json.loads(json.dumps(result, allow_nan=False))

    def close(self):
        return self.engine.close()


class NativeVisualJourneyTests(unittest.TestCase):
    def test_confirmed_stills_export_and_restart(self):
        scene = {"target": _target(), "pattern": "Vertical", "captures": 0}
        with (TemporaryDirectory() as folder,
              patch.object(native_monitor, "_new_backend", side_effect=lambda: _WindowBackend(scene))):
            path = Path(folder).resolve() / "visual.zip"
            session = _Session()
            self.addCleanup(session.close)
            self.assertEqual(session.call("monitor_sources"), {"sources": [_TITLE]})
            self.assertEqual(session.call(
                "monitor_authorize", index=0, region=None, masks=_MASKS, confirmed=True,
            ), {"name": _TITLE, "width": 96, "height": 80})
            self.assertEqual(scene["captures"], 0)

            def feature(pattern):
                scene["pattern"] = pattern
                still = session.call("monitor_still")
                self.assertEqual(set(still), {"frame", "width", "height", "rgb"})
                self.assertEqual((still["width"], still["height"]), _SIZE)
                pixels = bytes.fromhex(still["rgb"])
                self.assertEqual(len(pixels), 96 * 80 * 3)
                offset = (4 * 96 + 84) * 3
                self.assertEqual(pixels[offset:offset + 3], bytes(3))
                result = session.call(
                    "monitor_visual_feature", frame=still["frame"], width=96, height=80,
                    bounds=_BOUNDS, confirmed=True,
                )
                self.assertEqual(set(result), {"frame", "feature", "region"})
                self.assertEqual(result["frame"], still["frame"])
                self.assertEqual(result["region"], [0.083333, 0.1, 0.75, 0.9])
                self.assertNotIn(_TITLE, json.dumps(result))
                self.assertNotIn(still["rgb"], json.dumps(result))
                return result, still["rgb"]

            examples = []
            frame_ids = []
            for label in ("Vertical", "Vertical", "Horizontal", "Horizontal"):
                with self.subTest(label=label, capture=scene["captures"] + 1):
                    observed, _ = feature(label)
                    frame_ids.append(observed["frame"])
                    added = session.call(
                        "visual_add", examples=examples, feature=observed["feature"],
                        region=observed["region"], label=label, confirmed=True,
                    )
                    self.assertEqual(added["count"], len(examples) + 1)
                    self.assertEqual(added["labels"], len(set(
                        row["confirmed_label"] for row in added["examples"]
                    )))
                    self.assertTrue(all(row["input_source"] == "no_action"
                                        and row["action"] is None for row in added["examples"]))
                    self.assertNotIn(_TITLE, json.dumps(added))
                    examples = added["examples"]
            self.assertEqual(frame_ids, [1, 2, 3, 4])
            self.assertTrue(added["ready"])
            self.assertEqual(added["labels"], 2)

            # A fifth, independent still is held out of the confirmed examples.
            query, raw_query = feature("Horizontal")
            self.assertEqual(query["frame"], 5)
            recognize = dict(examples=examples, feature=query["feature"],
                             region=query["region"], confirmed=True)
            with self.assertRaises(native_engine.EngineError) as rejected:
                session.call("visual_add", examples=examples, feature=query["feature"],
                             region=query["region"], label="Unconfirmed", confirmed=False)
            self.assertEqual(rejected.exception.code, "invalid_request")
            before = session.call("visual_recognize", **recognize)
            self.assertEqual(before, {"status": "supported", "label": "Horizontal", "support": 2})
            exported = session.call("visual_export", path=str(path), examples=examples, confirmed=True)
            original = path.read_bytes()
            self.assertEqual(exported, {"bytes": len(original), "sha256": sha256(original).hexdigest()})
            with ZipFile(path) as archive:
                self.assertEqual(set(archive.namelist()), {"manifest.json", "samples.json"})
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(manifest["version"], 6)
                self.assertEqual(manifest["counts"]["visual"], 4)
                for name in archive.namelist():
                    content = archive.read(name).decode("utf-8")
                    self.assertNotIn(_TITLE, content)
                    self.assertNotIn(str(path), content)
                    self.assertNotIn(raw_query, content)
                    self.assertNotIn('"rgb"', content)
            with self.assertRaises(native_engine.EngineError) as rejected:
                session.call("visual_export", path=str(path), examples=examples, confirmed=True)
            self.assertEqual(rejected.exception.code, "io_error")
            self.assertEqual(path.read_bytes(), original)

            # A consumed still cannot be turned into another feature.
            with self.assertRaises(native_engine.EngineError):
                session.call("monitor_visual_feature", frame=query["frame"], width=96,
                             height=80, bounds=_BOUNDS, confirmed=True)
            self.assertEqual(scene["captures"], 5)
            self.assertTrue(session.close())

            # Restarting restores only data. It does not restore capture permission.
            restarted = _Session()
            self.addCleanup(restarted.close)
            opened = restarted.call("visual_open", path=str(path), confirmed=True)
            self.assertEqual(opened, {"examples": examples, "count": 4, "labels": 2, "ready": True})
            self.assertEqual(restarted.call("visual_recognize", **dict(recognize, examples=opened["examples"])),
                             before)
            with self.assertRaises(native_engine.EngineError):
                restarted.call("monitor_still")
            self.assertEqual(scene["captures"], 5)

            # Explicitly authorize again and reject a selection crossing the mask.
            self.assertEqual(restarted.call("monitor_sources"), {"sources": [_TITLE]})
            restarted.call("monitor_authorize", index=0, region=None, masks=_MASKS, confirmed=True)
            masked = restarted.call("monitor_still")
            with self.assertRaises(native_engine.EngineError):
                restarted.call("monitor_visual_feature", frame=masked["frame"], width=96,
                               height=80, bounds=[64, 8, 92, 40], confirmed=True)
            with self.assertRaises(native_engine.EngineError):
                restarted.call("monitor_still")
            self.assertEqual(scene["captures"], 6)
            self.assertEqual(path.read_bytes(), original)
            self.assertTrue(restarted.close())




class NativeKeyboardVisualJourneyTests(unittest.TestCase):
    """Run the native dispatcher with synthetic stills and no keyboard backend."""

    def test_keyboard_labels_directions_and_v6_roundtrip(self):
        scene = {"target": _target(), "pattern": "Vertical", "captures": 0}
        with (TemporaryDirectory() as folder,
              patch.object(native_monitor, "_new_backend", side_effect=lambda: _WindowBackend(scene))):
            path = Path(folder).resolve() / "keyboard-visual.zip"
            session = _Session()
            self.addCleanup(session.close)
            session.call("monitor_sources")
            session.call("monitor_authorize", index=0, region=None, masks=_MASKS, confirmed=True)
            raw_frames = []

            def feature(pattern):
                scene["pattern"] = pattern
                still = session.call("monitor_still")
                raw_frames.append(still["rgb"])
                offset = (4 * 96 + 84) * 3
                self.assertEqual(bytes.fromhex(still["rgb"])[offset:offset + 3], bytes(3))
                result = session.call("monitor_visual_feature", frame=still["frame"],
                                      width=96, height=80, bounds=_BOUNDS, confirmed=True)
                self.assertEqual(result["frame"], still["frame"])
                self.assertEqual(result["region"], [0.083333, 0.1, 0.75, 0.9])
                self.assertEqual(set(result), {"frame", "feature", "region"})
                return result

            rows = []
            for pattern, direction in (("Vertical", -1), ("Vertical", -1),
                                       ("Horizontal", 1), ("Horizontal", 1)):
                observation = feature(pattern)
                added = session.call(
                    "visual_add", examples=rows, feature=observation["feature"],
                    region=observation["region"], label=pattern, confirmed=True,
                    input_source="keyboard", action=direction,
                )
                self.assertEqual(added["count"], len(rows) + 1)
                rows = added["examples"]
                self.assertEqual(rows[-1]["input_source"], "keyboard")
                self.assertEqual(rows[-1]["action"], direction)
            self.assertTrue(added["ready"])
            self.assertEqual(added["labels"], 2)
            self.assertEqual(scene["captures"], 4)

            # The query is a new authorized still and is never added to training.
            query = feature("Horizontal")
            self.assertEqual(query["frame"], 5)
            args = dict(examples=rows, feature=query["feature"], region=query["region"],
                        confirmed=True)
            legacy = session.call("visual_recognize", **args)
            self.assertEqual(legacy, {"status": "supported", "label": "Horizontal", "support": 2})
            before = session.call("visual_recognize", **args, action_source="keyboard")
            self.assertEqual(before, dict(legacy, direction=1, direction_support=2))
            self.assertIs(type(before["direction"]), int)
            self.assertIs(type(before["direction_support"]), int)

            # The label can be supported while the keyboard direction conflicts.
            conflicting = json.loads(json.dumps(rows))
            conflicting[2]["action"] = -1.0
            no_direction = session.call("visual_recognize", **dict(args, examples=conflicting),
                                        action_source="keyboard")
            self.assertEqual(no_direction, dict(legacy, direction=None, direction_support=0))

            # One keyboard example cannot support a direction, even with a valid label.
            sparse = json.loads(json.dumps(rows))
            sparse[2]["input_source"] = "no_action"
            sparse[2]["action"] = None
            self.assertEqual(session.call("visual_recognize", **dict(args, examples=sparse),
                                          action_source="keyboard"),
                             dict(legacy, direction=None, direction_support=0))

            insufficient = session.call("visual_recognize", **dict(args, examples=rows[:3]),
                                        action_source="keyboard")
            self.assertEqual(insufficient, {"status": "insufficient", "label": "", "support": 0,
                                            "direction": None, "direction_support": 0})

            # Invalid new payloads must not add a row or coerce booleans/floats.
            for source, action in (("keyboard", True), ("keyboard", 1.0),
                                   ("keyboard", 0), ("keyboard", None), ("mouse", 1),
                                   ("no_action", 1)):
                with self.subTest(source=source, action=action):
                    with self.assertRaises(native_engine.EngineError):
                        session.call("visual_add", examples=rows, feature=query["feature"],
                                     region=query["region"], label="Horizontal", confirmed=True,
                                     input_source=source, action=action)

            # The older no-action request remains accepted without new fields.
            no_action = session.call("visual_add", examples=rows, feature=query["feature"],
                                     region=query["region"], label="Horizontal", confirmed=True)
            self.assertEqual(no_action["examples"][-1]["input_source"], "no_action")
            self.assertIsNone(no_action["examples"][-1]["action"])

            # Explicit no_action is invalid in a new request, even though it is
            # valid in a persisted row created by the legacy request above.
            with self.assertRaises(native_engine.EngineError) as rejected:
                session.call("visual_add", examples=rows, feature=query["feature"],
                             region=query["region"], label="Horizontal", confirmed=True,
                             input_source="no_action", action=None)
            self.assertEqual(rejected.exception.code, "invalid_request")

            # Historical no_action rows may be mixed with keyboard rows. They
            # support the label but must not supply a keyboard direction.
            mixed = no_action["examples"]
            self.assertEqual(mixed[:-1], rows)
            self.assertEqual(no_action["count"], 5)
            self.assertEqual(mixed[-1]["input_source"], "no_action")
            self.assertIsNone(mixed[-1]["action"])
            mixed_legacy = dict(legacy, support=3)
            mixed_keyed = dict(mixed_legacy, direction=1, direction_support=2)
            self.assertEqual(session.call("visual_recognize", **dict(args, examples=mixed)),
                             mixed_legacy)
            self.assertEqual(session.call("visual_recognize", **dict(args, examples=mixed),
                                          action_source="keyboard"), mixed_keyed)

            exported = session.call("visual_export", path=str(path), examples=rows, confirmed=True)
            original = path.read_bytes()
            self.assertEqual(exported, {"bytes": len(original), "sha256": sha256(original).hexdigest()})
            with ZipFile(path) as archive:
                self.assertEqual(set(archive.namelist()), {"manifest.json", "samples.json"})
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(manifest["version"], 6)
                self.assertEqual(manifest["counts"]["visual"], 4)
                for name in archive.namelist():
                    content = archive.read(name).decode("utf-8")
                    self.assertNotIn(_TITLE, content)
                    self.assertNotIn(str(path), content)
                    self.assertNotIn(path.name, content)
                    self.assertNotIn('"rgb"', content)
                    for raw in raw_frames:
                        self.assertNotIn(raw, content)
            with self.assertRaises(native_engine.EngineError) as rejected:
                session.call("visual_export", path=str(path), examples=rows, confirmed=True)
            self.assertEqual(rejected.exception.code, "io_error")
            self.assertEqual(path.read_bytes(), original)
            self.assertTrue(session.close())

            restarted = _Session()
            self.addCleanup(restarted.close)
            opened = restarted.call("visual_open", path=str(path), confirmed=True)
            self.assertEqual(opened, {"examples": rows, "count": 4, "labels": 2, "ready": True})
            self.assertEqual(restarted.call("visual_recognize", **dict(args, examples=opened["examples"]),
                                            action_source="keyboard"), before)
            self.assertEqual(restarted.call("visual_recognize", **dict(args, examples=opened["examples"])),
                             legacy)

            # Export and reload the mixed historical rows without changing the
            # original keyboard-only package or granting capture permission.
            mixed_path = Path(folder).resolve() / "mixed-visual.zip"
            mixed_export = restarted.call("visual_export", path=str(mixed_path),
                                          examples=mixed, confirmed=True)
            mixed_bytes = mixed_path.read_bytes()
            self.assertEqual(mixed_export, {"bytes": len(mixed_bytes),
                                            "sha256": sha256(mixed_bytes).hexdigest()})
            with ZipFile(mixed_path) as archive:
                self.assertEqual(set(archive.namelist()), {"manifest.json", "samples.json"})
                mixed_manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(mixed_manifest["version"], 6)
                self.assertEqual(mixed_manifest["counts"]["visual"], 5)
            mixed_opened = restarted.call("visual_open", path=str(mixed_path), confirmed=True)
            self.assertEqual(mixed_opened, no_action)
            self.assertEqual(restarted.call("visual_recognize", **dict(args, examples=mixed_opened["examples"]),
                                            action_source="keyboard"), mixed_keyed)
            with self.assertRaises(native_engine.EngineError):
                restarted.call("monitor_still")
            self.assertEqual(scene["captures"], 5)
            self.assertEqual(path.read_bytes(), original)
            self.assertTrue(restarted.close())

    def test_unknown_conflict_and_revocation_never_suggest_direction(self):
        scene = {"target": _target(), "pattern": "Vertical", "captures": 0}
        with patch.object(native_monitor, "_new_backend", side_effect=lambda: _WindowBackend(scene)):
            session = _Session()
            self.addCleanup(session.close)
            session.call("monitor_sources")
            session.call("monitor_authorize", index=0, region=None, masks=_MASKS, confirmed=True)

            def feature(pattern):
                scene["pattern"] = pattern
                still = session.call("monitor_still")
                return session.call("monitor_visual_feature", frame=still["frame"],
                                    width=96, height=80, bounds=_BOUNDS, confirmed=True)

            def add(rows, observation, label, direction):
                return session.call("visual_add", examples=rows, feature=observation["feature"],
                                    region=observation["region"], label=label, confirmed=True,
                                    input_source="keyboard", action=direction)["examples"]

            rows = []
            for label, direction in (("A", -1), ("A", -1), ("B", 1), ("B", 1)):
                rows = add(rows, feature("Vertical"), label, direction)
            query = feature("Vertical")
            conflict = session.call("visual_recognize", examples=rows, feature=query["feature"],
                                    region=query["region"], confirmed=True, action_source="keyboard")
            self.assertEqual(conflict["status"], "conflict")
            self.assertEqual(conflict["label"], "")
            self.assertEqual(conflict["support"], 0)
            self.assertIsNone(conflict["direction"])
            self.assertEqual(conflict["direction_support"], 0)

            separated = []
            for pattern, direction in (("Vertical", -1), ("Vertical", -1),
                                       ("Horizontal", 1), ("Horizontal", 1)):
                separated = add(separated, feature(pattern), pattern, direction)
            query = feature("Reverse")
            unknown = session.call("visual_recognize", examples=separated, feature=query["feature"],
                                   region=query["region"], confirmed=True, action_source="keyboard")
            self.assertEqual(unknown["status"], "unknown")
            self.assertEqual(unknown["label"], "")
            self.assertEqual(unknown["support"], 0)
            self.assertIsNone(unknown["direction"])
            self.assertEqual(unknown["direction_support"], 0)

            scene["pattern"] = "Vertical"
            still = session.call("monitor_still")
            session.call("monitor_revoke")
            with self.assertRaises(native_engine.EngineError):
                session.call("monitor_visual_feature", frame=still["frame"], width=96,
                             height=80, bounds=_BOUNDS, confirmed=True)
            with self.assertRaises(native_engine.EngineError):
                session.call("monitor_still")
            self.assertTrue(session.close())

# Signature: OpenAI-Codex_native111_visual_e2e
# Signature: OpenAI-Codex_native111_visual_key_qa
# Signature: OpenAI-Codex_native111_visual_qa_k
