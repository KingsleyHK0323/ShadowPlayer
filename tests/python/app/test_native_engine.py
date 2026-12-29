"""Synthetic local protocol tests. OpenAI-Codex_Engine, OpenAI-Codex_SourceExport, OpenAI-Codex_FrameEmitter, OpenAI-Codex_ZipDataAI."""

import hashlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from shadowplayer_worker.app import native_engine as engine


def request(identifier, op, **params):
    return (json.dumps({"id": identifier, "op": op, "params": params},
                       ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n")


def exchange(data):
    output = io.BytesIO()
    status = engine.run_engine(io.BytesIO(data), output)
    return status, [json.loads(line) for line in output.getvalue().splitlines()]


def rows():
    return [[float(i), float(i), 10.0, (-1, 0.25, 1)[i % 3]] for i in range(12)]


class NativeEngineTests(unittest.TestCase):
    def test_rgb_frame_wire_bytes_and_following_json(self):
        pixels = bytes((10, 0, 255, 13, 10, 0))
        result = {"frame": (1 << 53) - 1, "width": 2, "height": 1, "rgb": pixels}
        output = io.BytesIO()
        with patch.object(engine._Engine, "handle", return_value=result) as handle:
            status = engine.run_engine(io.BytesIO(request((1 << 64) - 1, "monitor_frame_rgb")
                                                 + request(2, "stop")), output)
        self.assertEqual(status, 0)
        handle.assert_called_once_with("monitor_frame_rgb", {})
        output.seek(0)
        self.assertEqual(output.readline(),
                         b"!sp-rgb-v1 18446744073709551615 9007199254740991 2 1 6\n")
        self.assertEqual(output.read(6), pixels)
        self.assertEqual(output.read(1), b"\n")
        self.assertEqual(json.loads(output.readline()), {"id": 2, "ok": True, "result": {}})
        self.assertEqual(output.read(), b"")

    def test_rgb_invalid_results_never_fall_back_to_json_success(self):
        valid = {"frame": 1, "width": 1, "height": 1, "rgb": bytes(3)}
        invalid = (None, {}, {**valid, "extra": 0}, {**valid, "frame": True},
                   {**valid, "frame": 1 << 53}, {**valid, "width": 961},
                   {**valid, "height": 541}, {**valid, "rgb": "000000"},
                   {**valid, "rgb": bytes(2)})
        for result in invalid:
            with self.subTest(result=result), patch.object(engine._Engine, "handle", return_value=result):
                status, replies = exchange(request(1, "monitor_frame_rgb") + request(2, "stop"))
                self.assertEqual(status, 0)
                self.assertEqual(replies[0], {"id": 1, "ok": False, "error": "internal_error"})
                self.assertTrue(replies[1]["ok"])
        with patch.object(engine._Engine, "handle") as handle:
            status, replies = exchange(request(1 << 64, "monitor_frame_rgb") + request(2, "stop"))
        self.assertEqual(replies[0], {"id": 0, "ok": False, "error": "bad_request"})
        handle.assert_not_called()

    def test_rgb_partial_write_terminates_without_appending_an_error(self):
        class BrokenOutput(io.BytesIO):
            def write(self, data):
                if self.tell():
                    raise OSError("private detail")
                return super().write(data[:12])

        output = BrokenOutput()
        result = {"frame": 1, "width": 1, "height": 1, "rgb": bytes((10, 0, 255))}
        with patch.object(engine._Engine, "handle", return_value=result) as handle:
            status = engine.run_engine(io.BytesIO(request(1, "monitor_frame_rgb")
                                                 + request(2, "ping")), output)
        self.assertEqual(status, 1)
        self.assertEqual(output.getvalue(), b"!sp-rgb-v1 1")
        handle.assert_called_once_with("monitor_frame_rgb", {})

    def test_ping_and_stop(self):
        status, replies = exchange(request(1, "ping") + request(2, "stop")
                                   + request(3, "ping"))
        self.assertEqual(status, 0)
        self.assertEqual(replies, [
            {"id": 1, "ok": True, "result": {"version": "1.1.1"}},
            {"id": 2, "ok": True, "result": {}},
        ])

    def test_training_preserves_control_types_and_relative_time(self):
        samples = rows()
        for row in samples:
            row[0] += 30
        status, replies = exchange(request(1, "train", rows=samples))
        self.assertEqual(status, 0)
        trained = replies[0]["result"]["rows"]
        self.assertEqual(trained, rows())
        self.assertIs(type(trained[0][3]), int)
        self.assertIs(type(trained[1][3]), float)

    def test_training_rejects_invalid_and_unready_rows(self):
        invalid = [
            ([[0, 1, -1, 0]], "bad_params"),
            ([[0, 1, 1, True]], "bad_params"),
            ([[0, 1, 1, 2]], "bad_params"),
            ([[1, 1, 1, 0], [0, 1, 1, 1]], "bad_params"),
            ([[0, 1, 1, 0]] * 2049, "bad_params"),
            ([], "training_not_ready"),
            ([[float(i), 1, 1, 0] for i in range(12)], "training_not_ready"),
        ]
        for samples, error in invalid:
            with self.subTest(error=error, count=len(samples)):
                status, replies = exchange(request(1, "train", rows=samples))
                self.assertEqual(status, 0)
                self.assertEqual(replies[0], {"id": 1, "ok": False, "error": error})

    def test_invalid_messages_do_not_dispatch_and_stream_recovers(self):
        data = (b'{"id":1,"id":2,"op":"profile_get","params":{}}\n'
                b'{"id":3,"op":"devices_list","params":{"x":NaN}}\n'
                b'{"id":4,"op":"monitor_get","params":{"x":1e999}}\n'
                b'{"id":5,"op":"workspace_open","params":{"x":1,"x":2}}\n'
                b'{"id":true,"op":"update_check","params":{}}\n'
                b'{"id":6,"op":"profile_get","params":[]}\n'
                b'\xff\n' + request(7, "ping"))
        with patch.object(engine.importlib, "import_module") as imported:
            status, replies = exchange(data)
        imported.assert_not_called()
        self.assertEqual(status, 0)
        self.assertEqual([reply["error"] for reply in replies[:-1]], ["bad_request"] * 7)
        self.assertEqual(replies[-1]["id"], 7)
        self.assertTrue(replies[-1]["ok"])

    def test_oversized_request_is_drained(self):
        with patch.object(engine, "MAX_REQUEST_BYTES", 64):
            status, replies = exchange(b"x" * 300 + b"\n" + request(2, "ping"))
        self.assertEqual(status, 0)
        self.assertEqual(replies[0], {"id": 0, "ok": False, "error": "request_too_large"})
        self.assertTrue(replies[1]["ok"])

    def test_delegates_are_lazy_reused_and_closed_on_stop(self):
        calls = []
        closed = []

        class Delegate:
            def handle(self, op, params):
                calls.append((op, params))
                return {"accepted": True}

            def close(self):
                closed.append(True)

        operations = [
            ("workspace_list", "native_workspace", "NativeWorkspace"),
            ("monitor_status", "native_monitor", "NativeMonitor"),
            ("update_status", "native_update", "NativeUpdate"),
            ("profile_list", "native_profile", "NativeProfile"),
            ("devices_list", "native_devices", "NativeDevices"),
            ("visual_add", "native_visual", "NativeVisual"),
        ]
        data = b"".join(request(i + 1, op) for i, (op, _, _) in enumerate(operations))
        data += request(len(operations) + 1, "profile_get") + request(len(operations) + 2, "stop")

        def load(name, package):
            self.assertEqual(package, engine.__package__)
            for _, module, class_name in operations:
                if name == "." + module:
                    return SimpleNamespace(**{class_name: Delegate})
            self.fail("Unexpected module")

        with patch.object(engine.importlib, "import_module", side_effect=load) as imported:
            status, replies = exchange(data)
        self.assertEqual(status, 0)
        self.assertTrue(all(reply["ok"] for reply in replies))
        self.assertEqual(imported.call_count, len(operations))
        self.assertEqual([op for op, _ in calls], [op for op, _, _ in operations] + ["profile_get"])
        self.assertEqual(len(closed), len(operations))

    def test_visual_dispatch_is_explicit_and_errors_are_bounded(self):
        # OpenAI-Codex_VisualRoute: no exception text or unknown operation crosses IPC.
        calls, closed = [], []

        class VisualError(Exception):
            def __init__(self, code):
                super().__init__("private detail")
                self.code = code

        class Visual:
            def handle(self, op, params):
                calls.append(op)
                if params.get("case") == "known":
                    raise VisualError("not_authorized")
                if params.get("case") == "unknown":
                    raise VisualError("private detail")
                if params.get("case") == "invalid":
                    raise VisualError([])
                if params.get("case") == "unexpected":
                    raise ValueError("private detail")
                return {"operation": op}

            def close(self):
                closed.append(True)

        names = ("visual_add", "visual_remove", "visual_open", "visual_export", "visual_recognize")
        data = b"".join(request(i + 1, name) for i, name in enumerate(names))
        data += request(6, "visual_unknown") + request(7, "visual_add_extra")
        for i, case in enumerate(("known", "unknown", "invalid", "unexpected"), 8):
            data += request(i, "visual_open", case=case)
        data += request(12, "stop")
        module = SimpleNamespace(NativeVisual=Visual, VisualError=VisualError)
        with patch.object(engine.importlib, "import_module", return_value=module) as imported:
            status, replies = exchange(data)
        self.assertEqual(status, 0)
        self.assertEqual([r["result"]["operation"] for r in replies[:5]], list(names))
        self.assertEqual([r["error"] for r in replies[5:11]],
                         ["invalid_request", "invalid_request", "not_authorized",
                          "invalid_request", "invalid_request", "invalid_request"])
        self.assertEqual(calls, list(names) + ["visual_open"] * 4)
        self.assertEqual(closed, [True])
        imported.assert_called_once_with(".native_visual", engine.__package__)
        self.assertNotIn("private detail", json.dumps(replies))

    def test_monitor_visual_operations_keep_the_monitor_delegate(self):
        calls = []

        class Monitor:
            def handle(self, op, params):
                calls.append(op)
                return {}

            def close(self):
                pass

        with patch.object(engine.importlib, "import_module",
                          return_value=SimpleNamespace(NativeMonitor=Monitor)) as imported:
            status, replies = exchange(request(1, "monitor_still") +
                                       request(2, "monitor_visual_feature") + request(3, "stop"))
        self.assertEqual(status, 0)
        self.assertTrue(all(reply["ok"] for reply in replies))
        self.assertEqual(calls, ["monitor_still", "monitor_visual_feature"])
        imported.assert_called_once_with(".native_monitor", engine.__package__)

    def test_visual_requests_keep_the_ordinary_size_limit(self):
        with patch.object(engine, "MAX_REQUEST_BYTES", 64), patch.object(engine.importlib, "import_module") as imported:
            status, replies = exchange(request(1, "visual_add", value="x" * 100) + request(2, "stop"))
        self.assertEqual(status, 0)
        self.assertEqual(replies[0], {"id": 1, "ok": False, "error": "request_too_large"})
        self.assertTrue(replies[1]["ok"])
        imported.assert_not_called()

    def test_eof_and_delegate_failure_do_not_expose_details(self):
        closed = []

        class Delegate:
            def handle(self, op, params):
                raise ValueError("private detail")

            def close(self):
                closed.append(True)

        with patch.object(engine.importlib, "import_module",
                          return_value=SimpleNamespace(NativeDevices=Delegate)):
            status, replies = exchange(request(1, "devices_list"))
        self.assertEqual(status, 0)
        self.assertEqual(replies, [{"id": 1, "ok": False, "error": "delegate_error"}])
        self.assertEqual(closed, [True])

    def test_close_failure_and_response_limit(self):
        class Delegate:
            def handle(self, op, params):
                return {"value": "x" * 1024}

            def close(self):
                raise ValueError("private detail")

        with patch.object(engine, "MAX_RESPONSE_BYTES", 256), patch.object(
                engine.importlib, "import_module",
                return_value=SimpleNamespace(NativeProfile=Delegate)):
            status, replies = exchange(request(1, "profile_get") + request(2, "stop"))
        self.assertEqual(status, 1)
        self.assertEqual(replies, [
            {"id": 1, "ok": False, "error": "response_too_large"},
            {"id": 2, "ok": False, "error": "close_failed"},
        ])

    def test_zip_preview_all_versions_and_confirmed_adoption(self):
        from shadowplayer_worker.learning import learning_package as package
        from shadowplayer_worker.learning.learning_review import examples_from_rows
        from shadowplayer_worker.learning.temporal_imitation import TemporalImitation
        from shadowplayer_worker.teaching import visual_teaching as visual

        discrete = [[i / 32, -80 if i < 10 else 80, 5, -1 if i < 10 else 1]
                    for i in range(20)]
        policy = engine._policy(discrete)
        quality = {"schema": "shadowplayer-teach-quality/1", "observations": 20,
                   "direction_labels": 20, "merged_short_press_intervals": 0,
                   "merged_short_press_extra_taps": 0, "ambiguous_skipped_intervals": 0}
        continuous = engine._policy([[t, x, y, float(a) * 0.75] for t, x, y, a in discrete])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(strict=True)
            files = []
            for version, model, q in ((1, policy, None), (2, policy, quality), (3, continuous, None)):
                path = root / f"v{version}.zip"
                package.save_package(model, path, q)
                files.append((version, path.read_bytes(), False, 0, 0, 0, False, version == 2))
            policy.teach_quality = None
            options = dict(source_category="manual_keyboard", consent_scope="this_local_export_only")
            v4 = package.prepare_package_preview(policy, **options)
            files.append((4, v4.data, False, 0, 0, 0, False, False))
            samples, segments = [], []
            for i in range(8):
                t = i / 10
                samples.extend(((t, 10, 50, 0), (t + 0.05, 0, 50, -1),
                                (t + 0.06, 0, 50, 0), (t + 0.08, 10, 50, 1)))
                segments.extend((i * 2, i * 2, i * 2 + 1, i * 2 + 1))
            model = engine._policy([list(row) for row in samples])
            sources = ("manual_keyboard",) * len(samples)
            temporal = TemporalImitation.fit(samples, segments)
            temporal_args = dict(temporal_policy=temporal, temporal_indices=tuple(range(len(samples))))
            v5 = package.prepare_package_preview(model, **options, sample_sources=sources, **temporal_args)
            feature = visual.VisualFeature(luma_grid=(128,) * visual.LUMA_VALUE_COUNT,
                                           chroma_grid=(85,) * visual.CHROMA_VALUE_COUNT,
                                           aspect_ratio_milli=1000, mean_luminance_q255=128,
                                           contrast_q255=32, pillow_version=None)
            example = visual.VisualExample(example_id=1, feature=feature, label_id=1,
                                           confirmed_label="Target", relative_time_ms=0, segment_id=1,
                                           action=None, normalized_region=(0.1, 0.1, 0.9, 0.9),
                                           input_source="no_action")
            v6 = package.prepare_learning_bundle_preview(
                model, **options, sample_sources=sources, visual_examples=(example,), **temporal_args)
            v7 = package.prepare_multi_visual_bundle_preview(
                model, **options, sample_sources=sources, visual_projects=((example,), (example,)),
                **temporal_args)
            reviewed = examples_from_rows(samples, sources, tuple(range(len(samples))), tuple(segments),
                                          round_completed=True)
            v8 = package.prepare_review_provenance_preview(v5, reviewed)
            files.extend((v, p.data, True, len(samples), projects, examples, review, False)
                         for v, p, projects, examples, review in (
                             (5, v5, 0, 0, False), (6, v6, 1, 1, False),
                             (7, v7, 2, 2, False), (8, v8, 0, 0, True)))
            session = engine._Engine()
            self.addCleanup(session.close)
            for version, data, has_temporal, temporal_rows, projects, examples, review, has_quality in files:
                with self.subTest(version=version):
                    path = root / f"input-{version}.zip"
                    path.write_bytes(data)
                    old = session._loaded
                    preview = session.handle("load_zip", {"path": str(path), "preview": True})
                    self.assertIs(session._loaded, old)
                    self.assertEqual(set(preview), {"version", "sha256", "bytes", "extra", "base_rows",
                                                    "temporal", "temporal_rows", "visual_projects",
                                                    "visual_examples", "review", "quality"})
                    self.assertEqual(preview["version"], version)
                    self.assertEqual(preview["sha256"], hashlib.sha256(data).hexdigest())
                    self.assertEqual(preview["bytes"], len(data))
                    self.assertEqual(preview["base_rows"], 20 if version <= 4 else len(samples))
                    self.assertIs(preview["extra"], version not in (1, 3))
                    self.assertEqual((preview["temporal"], preview["temporal_rows"],
                                      preview["visual_projects"], preview["visual_examples"],
                                      preview["review"], preview["quality"]),
                                     (has_temporal, temporal_rows, projects, examples, review, has_quality))
                    loaded = session.handle("load_zip", {"path": str(path),
                                                        "expected_sha256": preview["sha256"]})
                    self.assertIs(session._loaded, old)
                    self.assertEqual(set(loaded), {"rows", "version", "sha256", "bytes", "extra"})
                    self.assertEqual(len(loaded["rows"]), preview["base_rows"])
                    for key in ("version", "sha256", "bytes", "extra"):
                        self.assertEqual(loaded[key], preview[key])
                    target = root / f"copy-{version}.zip"
                    session.handle("export_zip", {"rows": loaded["rows"], "path": str(target),
                                                 "original_path": str(path), "original_sha256": loaded["sha256"]})
                    self.assertEqual(target.read_bytes(), data)
                    self.assertEqual(path.read_bytes(), data)

    def test_zip_preview_wire_and_malformed_request_revoke_pending(self):
        from shadowplayer_worker.learning.learning_package import prepare_package_preview

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).resolve(strict=True) / "local.zip"
            plan = prepare_package_preview(engine._policy(rows()), source_category="unknown",
                                           consent_scope="unknown")
            path.write_bytes(plan.data)
            digest = hashlib.sha256(plan.data).hexdigest()
            status, replies = exchange(
                request(1, "load_zip", path=str(path), preview=True)
                + b'{"id":2,"op":"load_zip","params":'
                + b'\n'
                + request(3, "load_zip", path=str(path), expected_sha256=digest)
                + request(4, "stop"))
            self.assertEqual(status, 0)
            self.assertTrue(replies[0]["ok"])
            self.assertNotIn("rows", replies[0]["result"])
            self.assertNotIn(str(path), json.dumps(replies[0]["result"]))
            self.assertEqual(replies[1]["error"], "bad_request")
            self.assertEqual(replies[2]["error"], "original_mismatch")
            self.assertTrue(replies[3]["ok"])
            self.assertEqual(path.read_bytes(), plan.data)
            _, replies = exchange(request(5, "load_zip", path=str(path), preview=True)
                                  + request(6, "load_zip", path=str(path), expected_sha256=digest))
            self.assertTrue(replies[0]["ok"] and replies[1]["ok"])
            self.assertEqual(len(replies[1]["result"]["rows"]), 12)

    def test_uninstalled_candidate_preserves_legacy_original(self):
        from shadowplayer_worker.learning.learning_package import prepare_package_preview

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(strict=True)
            a, b = root / "a.zip", root / "b.zip"
            first = prepare_package_preview(engine._policy(rows()), source_category="unknown",
                                            consent_scope="unknown")
            second = prepare_package_preview(engine._policy(rows()), source_category="manual_pointer",
                                             consent_scope="this_local_export_only")
            self.assertNotEqual(first.data, second.data)
            a.write_bytes(first.data)
            b.write_bytes(second.data)
            session = engine._Engine()
            self.addCleanup(session.close)
            adopted = session.handle("load_zip", {"path": str(a)})
            original = session._loaded
            preview = session.handle("load_zip", {"path": str(b), "preview": True})
            candidate = session.handle("load_zip", {"path": str(b), "expected_sha256": preview["sha256"]})
            self.assertIs(session._loaded, original)
            self.assertEqual(candidate["rows"], adopted["rows"])
            # A discarded candidate cannot replace the legacy original.
            copy_a, copy_b = root / "copy-a.zip", root / "copy-b.zip"
            session.handle("export_zip", {"rows": adopted["rows"], "path": str(copy_a),
                                          "original_sha256": adopted["sha256"]})
            self.assertEqual(copy_a.read_bytes(), first.data)
            with self.assertRaises(engine.EngineError):
                session.handle("export_zip", {"rows": candidate["rows"], "path": str(copy_b),
                                              "original_sha256": candidate["sha256"]})
            self.assertFalse(copy_b.exists())
            # An installed candidate uses the explicit source and digest contract.
            session.handle("export_zip", {"rows": candidate["rows"], "path": str(copy_b),
                                          "original_path": str(b), "original_sha256": candidate["sha256"]})
            self.assertEqual(copy_b.read_bytes(), second.data)
            self.assertEqual(a.read_bytes(), first.data)
            self.assertEqual(b.read_bytes(), second.data)
            self.assertIs(session._loaded, original)
            with self.assertRaises(engine.EngineError):
                session.handle("load_zip", {"path": str(b), "expected_sha256": preview["sha256"]})

    def test_zip_preview_failure_and_cancel_preserve_adopted_original(self):
        from shadowplayer_worker.learning.learning_package import prepare_package_preview

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve(strict=True)
            source, other, bad = (root / name for name in ("source.zip", "other.zip", "bad.zip"))
            first = prepare_package_preview(engine._policy(rows()), source_category="unknown",
                                            consent_scope="unknown")
            second = prepare_package_preview(engine._policy(rows()), source_category="manual_pointer",
                                             consent_scope="this_local_export_only")
            source.write_bytes(first.data)
            other.write_bytes(second.data)
            bad.write_bytes(b"invalid archive")
            session = engine._Engine()
            self.addCleanup(session.close)
            adopted = session.handle("load_zip", {"path": str(source)})
            original = session._loaded
            for failure in ("changed", "corrupt", "oversize", "digest", "path", "cancel", "extra", "false"):
                with self.subTest(failure=failure):
                    other.write_bytes(second.data)
                    preview = session.handle("load_zip", {"path": str(other), "preview": True})
                    params = {"path": str(other), "expected_sha256": preview["sha256"]}
                    if failure == "changed":
                        other.write_bytes(first.data)
                    elif failure == "corrupt":
                        other.write_bytes(b"broken")
                    elif failure == "oversize":
                        other.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
                    elif failure == "digest":
                        params["expected_sha256"] = "0" * 64
                    elif failure == "path":
                        params["path"] = str(source)
                    elif failure == "cancel":
                        session.handle("ping", {})
                    elif failure == "extra":
                        params["extra"] = True
                    else:
                        params = {"path": str(other), "preview": False}
                    with self.assertRaises(engine.EngineError):
                        session.handle("load_zip", params)
                    self.assertIs(session._loaded, original)
                    with self.assertRaises(engine.EngineError):
                        session.handle("load_zip", {"path": str(other), "expected_sha256": preview["sha256"]})
            with self.assertRaises(engine.EngineError):
                session.handle("load_zip", {"path": str(bad), "preview": True})
            self.assertIs(session._loaded, original)
            target = root / "original-copy.zip"
            session.handle("export_zip", {"rows": adopted["rows"], "path": str(target),
                                          "original_sha256": adopted["sha256"]})
            self.assertEqual(target.read_bytes(), first.data)
            self.assertEqual(source.read_bytes(), first.data)
            self.assertFalse((root / "unexpected.zip").exists())

    def test_visual_only_preview_never_adopts_or_exports_as_base(self):
        from shadowplayer_worker.learning.learning_package import prepare_learning_bundle_preview
        from shadowplayer_worker.teaching import visual_teaching as visual

        feature = visual.VisualFeature(luma_grid=(128,) * visual.LUMA_VALUE_COUNT,
                                       chroma_grid=(85,) * visual.CHROMA_VALUE_COUNT,
                                       aspect_ratio_milli=1000, mean_luminance_q255=128,
                                       contrast_q255=32, pillow_version=None)
        example = visual.VisualExample(example_id=1, feature=feature, label_id=1,
                                       confirmed_label="Target", relative_time_ms=0, segment_id=1,
                                       action=None, normalized_region=(0.1, 0.1, 0.9, 0.9),
                                       input_source="no_action")
        plan = prepare_learning_bundle_preview(None, source_category="unknown", consent_scope="unknown",
                                               sample_sources=(), visual_examples=(example,))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).absolute()
            base, only = root / "base.zip", root / "visual.zip"
            package_data = engine._policy(rows())
            from shadowplayer_worker.learning.learning_package import prepare_package_preview
            base.write_bytes(prepare_package_preview(package_data, source_category="unknown",
                                                      consent_scope="unknown").data)
            only.write_bytes(plan.data)
            session = engine._Engine()
            self.addCleanup(session.close)
            loaded = session.handle("load_zip", {"path": str(base)})
            original = session._loaded
            preview = session.handle("load_zip", {"path": str(only), "preview": True})
            self.assertEqual((preview["base_rows"], preview["visual_projects"], preview["visual_examples"]),
                             (0, 1, 1))
            with self.assertRaises(engine.EngineError):
                session.handle("load_zip", {"path": str(only), "expected_sha256": preview["sha256"]})
            self.assertIs(session._loaded, original)
            legacy = session.handle("load_zip", {"path": str(only)})
            self.assertEqual(legacy["rows"], [])
            self.assertIs(session._loaded, original)
            copy = root / "base-copy.zip"
            session.handle("export_zip", {"rows": loaded["rows"], "path": str(copy),
                                          "original_sha256": loaded["sha256"]})
            self.assertEqual(copy.read_bytes(), base.read_bytes())

    def test_zip_round_trip_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).absolute() / "synthetic.zip"
            status, replies = exchange(request(1, "export_zip", rows=rows(), path=str(path)))
            self.assertEqual(status, 0)
            self.assertTrue(replies[0]["ok"])
            original = path.read_bytes()
            self.assertEqual(replies[0]["result"], {
                "bytes": len(original), "sha256": hashlib.sha256(original).hexdigest(),
            })
            _, replies = exchange(request(2, "load_zip", path=str(path))
                                  + request(3, "export_zip", rows=rows(), path=str(path)))
            self.assertEqual(replies[0]["result"]["rows"], rows())
            self.assertEqual(replies[1]["error"], "io_error")
            self.assertEqual(path.read_bytes(), original)

    def test_explicit_sources_survive_training_export_and_reload(self):
        from shadowplayer_worker.learning.learning_package import load_learning_project_bytes

        actions = [0, 0, 0.0, 0.25, -1, 1, -0.5, 0, 0.5, -1, 1, 1.0]
        samples = [[50.0 + i // 2, float(i // 2), 10.0, action]
                   for i, action in enumerate(actions)]
        known = ["manual_keyboard", "manual_pointer", "manual_game_controller",
                 "manual_game_controller", "manual_keyboard", "manual_pointer",
                 "manual_game_controller", "manual_keyboard", "manual_game_controller",
                 "manual_keyboard", "manual_pointer", "manual_game_controller"]
        uncertain = list(known)
        uncertain[3], uncertain[7] = "unknown", "unknown"
        _, trained = exchange(request(1, "train", rows=samples))
        self.assertTrue(trained[0]["ok"])
        frozen = trained[0]["result"]["rows"]
        self.assertEqual([type(row[3]) for row in frozen], [type(a) for a in actions])
        self.assertEqual(frozen[0], frozen[1])  # Equal values can have distinct sources.

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).absolute()
            for label, sources, category in (("known", known, "mixed"),
                                             ("uncertain", uncertain, "unknown")):
                with self.subTest(label=label):
                    path, copy = root / (label + ".zip"), root / (label + "-copy.zip")
                    _, exported = exchange(request(2, "export_zip", rows=frozen,
                                                   path=str(path), sample_sources=sources))
                    self.assertTrue(exported[0]["ok"])
                    data = path.read_bytes()
                    digest = hashlib.sha256(data).hexdigest()
                    self.assertEqual(exported[0]["result"], {"bytes": len(data), "sha256": digest})
                    project = load_learning_project_bytes(data)
                    self.assertEqual(project.package_version, 5)
                    self.assertEqual(project.source_category, category)
                    self.assertEqual(project.sample_sources, tuple(sources))
                    self.assertEqual(project.trained_samples(), tuple(map(tuple, frozen)))
                    self.assertEqual([type(row[3]) for row in project.trained_samples()],
                                     [type(a) for a in actions])
                    _, replies = exchange(
                        request(3, "load_zip", path=str(path))
                        + request(4, "export_zip", rows=frozen, path=str(copy),
                                  original_sha256=digest)
                        + request(5, "export_zip", rows=frozen, path=str(root / "bad.zip"),
                                  original_sha256=digest, sample_sources=sources)
                    )
                    self.assertEqual(replies[0]["result"]["version"], 5)
                    self.assertEqual(replies[0]["result"]["rows"], frozen)
                    self.assertEqual(replies[1]["result"], {"bytes": len(data), "sha256": digest})
                    self.assertEqual(replies[2]["error"], "bad_params")
                    self.assertEqual(copy.read_bytes(), data)
                    self.assertEqual(path.read_bytes(), data)
                    self.assertFalse((root / "bad.zip").exists())

    def test_legacy_export_without_sources_stays_v4_unknown(self):
        from shadowplayer_worker.learning.learning_package import load_learning_project_bytes

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).absolute() / "legacy.zip"
            _, replies = exchange(request(1, "export_zip", rows=rows(), path=str(path))
                                  + request(2, "load_zip", path=str(path)))
            self.assertTrue(replies[0]["ok"])
            self.assertEqual(replies[1]["result"]["version"], 4)
            project = load_learning_project_bytes(path.read_bytes())
            self.assertEqual(project.package_version, 4)
            self.assertEqual(project.source_category, "unknown")

    def test_export_sources_reject_invalid_values_and_never_overwrite(self):
        samples = [[float(i), float(i), 10.0, (-1, 0, 1)[i % 3]] for i in range(12)]
        sources = ["manual_keyboard"] * len(samples)
        cases = [(samples, None), (samples, sources[:-1])]
        for invalid in (True, None, "mixed", "built_in_practice", "reviewed_ai_annotation"):
            cases.append((samples, [invalid, *sources[1:]]))
        cases.append((samples, ["manual_game_controller", *sources[1:]]))
        for source, action in (("manual_keyboard", 0.0), ("manual_pointer", 0.0),
                               ("manual_game_controller", 0), ("unknown", True),
                               ("unknown", 2), ("manual_game_controller", 1.5)):
            changed = [row[:] for row in samples]
            changed[0][3] = action
            cases.append((changed, [source, *sources[1:]]))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).absolute() / "existing.zip"
            path.write_bytes(b"existing")
            missing = Path(directory).absolute() / "missing.zip"
            for values, labels in cases:
                with self.subTest(labels=labels, action=values[0][3]):
                    _, replies = exchange(request(1, "export_zip", rows=values,
                                                  path=str(missing), sample_sources=labels))
                    self.assertEqual(replies[0]["error"], "bad_params")
                    self.assertFalse(missing.exists())
            _, replies = exchange(request(2, "export_zip", rows=samples, path=str(path),
                                          sample_sources=sources)
                                  + request(3, "train", rows=samples, sample_sources=sources))
            self.assertEqual([reply["error"] for reply in replies], ["io_error", "bad_params"])
            self.assertEqual(path.read_bytes(), b"existing")

    def test_invalid_zip_and_relative_path_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).absolute() / "invalid.zip"
            path.write_bytes(b"not an archive")
            _, replies = exchange(request(1, "load_zip", path=str(path))
                                  + request(2, "load_zip", path="relative.zip"))
            self.assertEqual(replies[0]["error"], "invalid_zip")
            self.assertEqual(replies[1]["error"], "bad_params")


    def test_historical_zip_preserves_exact_bytes_and_rejects_changed_rows(self):
        from shadowplayer_worker.learning.learning_package import prepare_package_preview

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).absolute()
            original = root / "original.zip"
            copy = root / "copy.zip"
            preview = prepare_package_preview(
                engine._policy(rows()), source_category="manual_keyboard",
                consent_scope="this_local_export_only",
            )
            original.write_bytes(preview.data)
            digest = hashlib.sha256(preview.data).hexdigest()
            altered = rows()
            altered[0][3] = -1.0
            data = (request(1, "load_zip", path=str(original))
                    + request(2, "export_zip", rows=altered, path=str(root / "bad.zip"),
                              original_sha256=digest)
                    + request(3, "export_zip", rows=rows(), path=str(copy), original_sha256=digest)
                    + request(4, "export_zip", rows=rows(), path=str(copy), original_sha256=digest))
            status, replies = exchange(data)
            self.assertEqual(status, 0)
            self.assertEqual(replies[0]["result"]["version"], 4)
            self.assertEqual(replies[0]["result"]["sha256"], digest)
            self.assertEqual(replies[0]["result"]["bytes"], len(preview.data))
            self.assertTrue(replies[0]["result"]["extra"])
            self.assertEqual(replies[1]["error"], "original_mismatch")
            self.assertTrue(replies[2]["ok"])
            self.assertEqual(replies[3]["error"], "io_error")
            self.assertEqual(copy.read_bytes(), preview.data)
            self.assertEqual(original.read_bytes(), preview.data)
            self.assertFalse((root / "bad.zip").exists())

    def test_failed_or_non_base_load_keeps_adopted_original(self):
        from shadowplayer_worker.learning.learning_package import prepare_package_preview

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).absolute()
            source, bad, extra = root / "source.zip", root / "bad.zip", root / "extra.zip"
            preview = prepare_package_preview(
                engine._policy(rows()), source_category="manual_pointer",
                consent_scope="this_local_export_only",
            )
            source.write_bytes(preview.data)
            bad.write_bytes(b"not a zip")
            extra.write_bytes(preview.data)
            session = engine._Engine()
            self.addCleanup(session.close)
            loaded = session.handle("load_zip", {"path": str(source)})
            params = {"rows": loaded["rows"], "path": str(root / "copy.zip"),
                      "original_sha256": loaded["sha256"]}
            with self.assertRaises(engine.EngineError):
                session.handle("load_zip", {"path": str(bad)})
            # Isolate a validated archive whose summary contains no base model.
            with patch.object(engine, "_base_summary", return_value=([], True)):
                summary = session.handle("load_zip", {"path": str(extra)})
            self.assertEqual(summary["rows"], [])
            self.assertTrue(summary["extra"])
            source.write_bytes(b"changed")
            with self.assertRaises(engine.EngineError):
                session.handle("export_zip", params)
            self.assertFalse((root / "copy.zip").exists())
            source.write_bytes(preview.data)
            exported = session.handle("export_zip", params)
            self.assertEqual(exported, {"bytes": len(preview.data), "sha256": loaded["sha256"]})
            self.assertEqual((root / "copy.zip").read_bytes(), preview.data)

    def test_explicit_original_is_revalidated_without_a_session_cache(self):
        from shadowplayer_worker.learning.learning_package import prepare_package_preview

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).absolute()
            source, destination = root / "source.zip", root / "copy.zip"
            preview = prepare_package_preview(
                engine._policy(rows()), source_category="manual_keyboard",
                consent_scope="this_local_export_only",
            )
            source.write_bytes(preview.data)
            digest = hashlib.sha256(preview.data).hexdigest()
            params = {"rows": rows(), "path": str(destination), "original_path": str(source),
                      "original_sha256": digest}
            session = engine._Engine()
            self.addCleanup(session.close)
            for update in ({"original_sha256": "0" * 64}, {"path": str(source)},
                           {"rows": rows()[:-1]}, {"original_path": "relative.zip"}):
                with self.subTest(update=tuple(update)), self.assertRaises(engine.EngineError):
                    session.handle("export_zip", dict(params, **update))
                self.assertFalse(destination.exists())
                self.assertEqual(source.read_bytes(), preview.data)
            source.write_bytes(b"changed")
            with self.assertRaises(engine.EngineError):
                session.handle("export_zip", params)
            self.assertFalse(destination.exists())
            source.write_bytes(preview.data)
            result = session.handle("export_zip", params)
            self.assertEqual(result, {"bytes": len(preview.data), "sha256": digest})
            self.assertEqual(destination.read_bytes(), preview.data)
            self.assertIsNone(session._loaded)
            with self.assertRaises(engine.EngineError):
                session.handle("export_zip", params)
            self.assertEqual(destination.read_bytes(), preview.data)

    def test_workspace_limits_allow_utf8_and_escaped_documents_only_in_workspace(self):
        class Echo:
            def handle(self, op, params):
                return {"value": params["value"]}

            def close(self):
                pass

        values = (" " * (4 * 1024 * 1024), '"' * (4 * 1024 * 1024),
                  "漢" * (4 * 1024 * 1024 // 3))
        with patch.object(engine.importlib, "import_module",
                          return_value=SimpleNamespace(NativeWorkspace=Echo)):
            for value in values:
                with self.subTest(kind=value[0]):
                    status, replies = exchange(request(1, "workspace_save", value=value))
                    self.assertEqual(status, 0)
                    self.assertEqual(replies[0], {"id": 1, "ok": True, "result": {"value": value}})
                    _, rejected = exchange(request(2, "ping", value=value) + request(3, "ping"))
                    self.assertEqual(rejected[0]["error"], "request_too_large")
                    self.assertTrue(rejected[1]["ok"])
        with patch.object(engine, "MAX_WORKSPACE_REQUEST_BYTES", 128):
            _, replies = exchange(b"x" * 300 + b"\n" + request(4, "ping"))
        self.assertEqual(replies[0]["error"], "request_too_large")
        self.assertTrue(replies[1]["ok"])

    def test_workspace_response_limit_is_separate_and_utf8(self):
        value = "漢" * 100
        with patch.object(engine, "MAX_RESPONSE_BYTES", 128):
            ordinary = engine._encode_response(1, result={"value": value})
            workspace = engine._encode_response(1, result={"value": value}, workspace=True)
        self.assertEqual(json.loads(ordinary)["error"], "response_too_large")
        self.assertIn(value.encode("utf-8"), workspace)
        self.assertEqual(json.loads(workspace)["result"]["value"], value)

    def test_visual_only_summary_has_no_numeric_base(self):
        from shadowplayer_worker.learning.learning_package import BundleProvenance, LearningBundle

        provenance = BundleProvenance("unknown", "unknown", "3.14", (), ())
        project = LearningBundle(None, None, (), (), (object(),), provenance)
        self.assertEqual(engine._base_summary(project), ([], True))
        with self.assertRaises(engine.EngineError) as rejected:
            engine._export_original({"rows": [], "path": "unused.zip",
                                     "original_sha256": "0" * 64},
                                    engine._LoadedZip(Path("unused.zip"), b"", "0" * 64, "[]"))
        self.assertEqual(rejected.exception.code, "unsupported_content")


# OpenAI-Codex_Engine
