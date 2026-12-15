"""Synthetic numeric selection and export callback tests. OpenAI-Codex."""

import ast
from dataclasses import replace
from pathlib import Path
import sys
import textwrap
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src" / "python"))

from shadowplayer_worker.learning_package import (
    load_learning_project_bytes, prepare_package_preview, save_package_preview,
)
from shadowplayer_worker.learning_review import examples_from_rows
from shadowplayer_worker.numeric_selection import (
    comparison_holdout_for_selection, format_numeric_selection_preview,
    make_comparison_holdout, numeric_comparison_identity, prepare_numeric_selection,
)
from shadowplayer_worker.learning_comparison_ui import build_comparison_dataset
from shadowplayer_worker.play_style import PlayStyle


def fixture(count=30):
    policy = PlayStyle()
    sources = ("manual_keyboard", "manual_pointer", "reviewed_ai_annotation")
    rows = tuple((i * 0.125, float(i % 7), float(i % 5),
                  (-1, 0.0, 1)[i % 3]) for i in range(count))
    for row in rows:
        policy.record(*row)
    policy.train()
    examples = examples_from_rows(policy.recorded_samples(),
                                  tuple(sources[i % 3] for i in range(count)))
    return policy, examples


def compare_callback(examples, selected):
    """Run the real comparison entry with synthetic widgets and a fake worker."""
    source = (ROOT / "src/python/shadowplayer_worker/scope_preview.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(node for node in ast.walk(tree)
                    if isinstance(node, ast.FunctionDef) and node.name == "compare_selected_examples")
    wrapper = ("def make_callback():\n"
               "    comparison_holdout_snapshot = None\n"
               + textwrap.indent(ast.unparse(function), "    ")
               + "\n    return compare_selected_examples, lambda: comparison_holdout_snapshot\n")
    namespace = dict(
        active_page="learning_data", learning_tabs=SimpleNamespace(select=lambda: "tab"),
        learning_content="tab", comparison_busy=False, export_operation_active=[False],
        prepare_learning_file_dialog=lambda: True,
        review_tree=SimpleNamespace(selection=lambda: selected), review_examples=examples,
        build_comparison_dataset=build_comparison_dataset,
        make_comparison_holdout=make_comparison_holdout,
        comparison_status_hint=Mock(), comparison_selection_hint=Mock(),
        start_comparison_worker=Mock(return_value=True), numeric_selection_epoch=[0],
    )
    exec(compile(wrapper, "<synthetic comparison>", "exec"), namespace)
    return namespace["make_callback"]()


class NumericSelectionTests(unittest.TestCase):
    def test_noncontiguous_reverse_selection_preserves_order_types_and_sources(self):
        policy, examples = fixture()
        original = policy.recorded_samples(), policy.trained_samples(), examples
        indices = tuple(range(0, 30, 2)) + (1, 3)
        ids = tuple(examples[i].example_id for i in reversed(indices))
        result = prepare_numeric_selection(policy, examples, ids)
        loaded = load_learning_project_bytes(result.package.data)
        ordered = tuple(examples[i] for i in sorted(indices))
        origin = ordered[0].row[0]
        expected = tuple((row.row[0] - origin, *row.row[1:]) for row in ordered)
        self.assertEqual(loaded.trained_samples(), expected)
        self.assertEqual(tuple(type(row[3]) for row in loaded.trained_samples()),
                         tuple(type(row[3]) for row in expected))
        self.assertEqual(loaded.sample_sources, tuple(row.source_category for row in ordered))
        self.assertIsNone(loaded.temporal_model)
        self.assertEqual(result.prediction, result.reloaded_prediction)
        self.assertEqual(original, (policy.recorded_samples(), policy.trained_samples(), examples))
        self.assertEqual(result.selected_count, len(ordered))
        self.assertEqual(sum(n for _, n in result.source_counts), len(ordered))
        preview = format_numeric_selection_preview(result)
        for text in ("separate PlayStyle", "No Temporal", "part of a round",
                     "Round status and AI mode are not stored", result.package.sha256):
            self.assertIn(text, preview)
        for entry in result.package.entries:
            self.assertIn(entry.name, preview)

    def test_same_copy_predictions_and_source_counts(self):
        policy, examples = fixture()
        result = prepare_numeric_selection(policy, examples, tuple(x.example_id for x in examples[:15]))
        loaded = load_learning_project_bytes(result.package.data).model
        reference = PlayStyle()
        for row in policy.trained_samples()[:15]:
            reference.record(*row)
        self.assertTrue(reference.train())
        for _, dx, dy, _ in policy.trained_samples()[:15]:
            expected = reference.predict_supported_with_reason(dx, dy)
            actual = loaded.predict_supported_with_reason(dx, dy)
            self.assertEqual(actual, expected)
            self.assertIs(type(actual[0]), type(expected[0]))
        self.assertEqual(tuple(n for _, n in result.source_counts), (5, 5, 5))

    def test_unknown_mixed_and_old_ids_are_rejected(self):
        policy, examples = fixture()
        ids = tuple(x.example_id for x in examples[:15])
        for source in ("unknown", "mixed"):
            altered = (replace(examples[0], source_category=source), *examples[1:])
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "provenance"):
                prepare_numeric_selection(policy, altered, ids)
        for bad in (("legacy",), ("sample-0000",), ("sample-9999",), (True,), ids + (ids[0],),
                    ids + ("sample-2000",)):
            with self.subTest(ids=bad), self.assertRaises(ValueError):
                prepare_numeric_selection(policy, examples, bad)

    def test_comparison_holdout_and_invalid_exclusions_are_rejected(self):
        policy, examples = fixture()
        ids = tuple(x.example_id for x in examples[:15])
        with self.assertRaisesRegex(ValueError, "holdout"):
            prepare_numeric_selection(policy, examples, ids, excluded_ids=(ids[-1],))
        with self.assertRaises(ValueError):
            prepare_numeric_selection(policy, examples, ids, excluded_ids=("sample-2000",))

    def test_comparison_survives_unrelated_visual_and_quality_changes(self):
        policy = PlayStyle()
        for i in range(30):
            policy.record(i / 8, float(i), 5.0, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        examples = tuple(replace(x, round_completed=True)
                         for x in examples_from_rows(policy.recorded_samples(), "manual_keyboard"))
        holdout = (examples[-1].example_id,)
        dataset, _summary = build_comparison_dataset(examples, holdout)
        self.assertEqual(dataset.human_holdout_rows[0].sample_id, holdout[0])
        compare, get_snapshot = compare_callback(examples, holdout)
        compare()
        snapshot = get_snapshot()
        self.assertEqual(snapshot.identity, numeric_comparison_identity(examples))
        self.assertEqual(snapshot.selected_ids, holdout)

        # Visual projects and quality revisions do not change numeric comparison identity.
        policy.teach_quality = {"unrelated": "synthetic"}
        copied_policy = PlayStyle()
        for row in policy.recorded_samples():
            copied_policy.record(*row)
        self.assertTrue(copied_policy.train())
        revised = tuple(replace(x, temporal_order=i, temporal_segment=0)
                        for i, x in enumerate(examples))
        excluded = comparison_holdout_for_selection(revised, snapshot)
        self.assertEqual(excluded, holdout)
        with self.assertRaisesRegex(ValueError, "holdout"):
            prepare_numeric_selection(copied_policy, revised, holdout, excluded_ids=excluded)
        allowed = tuple(x.example_id for x in revised[:15])
        self.assertEqual(prepare_numeric_selection(copied_policy, revised, allowed,
                                                  excluded_ids=excluded).selected_count, 15)

    def test_changed_rows_with_reused_ids_check_positions_instead(self):
        policy = PlayStyle()
        for i in range(30):
            policy.record(i / 8, float(i), 0.0, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        examples = tuple(replace(x, round_completed=True)
                         for x in examples_from_rows(policy.recorded_samples(), "manual_keyboard"))
        holdout = (examples[0].example_id,)
        snapshot = make_comparison_holdout(examples, holdout)

        def reload_v5(rows):
            copy = PlayStyle()
            for row in rows:
                copy.record(*row)
            self.assertTrue(copy.train())
            preview = prepare_package_preview(copy, source_category="manual_keyboard",
                                              consent_scope="this_local_export_only",
                                              sample_sources=("manual_keyboard",) * len(rows))
            loaded = load_learning_project_bytes(preview.data)
            return loaded.model, examples_from_rows(loaded.trained_samples(), loaded.sample_sources)

        shifted = tuple((t, dx + 100, dy, action) for t, dx, dy, action in policy.trained_samples())
        new_policy, new_examples = reload_v5(shifted)
        self.assertIsNone(new_examples[0].round_completed)
        excluded = comparison_holdout_for_selection(new_examples, snapshot)
        self.assertEqual(excluded, ())
        ids = tuple(x.example_id for x in new_examples[:15])
        self.assertEqual(prepare_numeric_selection(new_policy, new_examples, ids,
                                                  excluded_ids=excluded).selected_count, 15)

        # The original holdout is now at a different ID, with signed zero.
        overlap = list(shifted)
        t, _dx, _dy, action = overlap[-1]
        overlap[-1] = (t, -0.0, 0, action)
        overlap_policy, overlap_examples = reload_v5(overlap)
        excluded = comparison_holdout_for_selection(overlap_examples, snapshot)
        self.assertIn(overlap_examples[-1].example_id, excluded)
        with self.assertRaisesRegex(ValueError, "holdout"):
            prepare_numeric_selection(overlap_policy, overlap_examples,
                                      (*ids[:14], overlap_examples[-1].example_id),
                                      excluded_ids=excluded)
        self.assertEqual(comparison_holdout_for_selection(examples, snapshot), holdout)

    def test_comparison_identity_tracks_typed_actions_order_and_provenance(self):
        _policy, examples = fixture()
        original = numeric_comparison_identity(examples)
        snapshot = make_comparison_holdout(examples, (examples[-1].example_id,))
        changed_type = (replace(examples[0], row=(*examples[0].row[:3], float(examples[0].row[3]))),
                        *examples[1:])
        changed_source = (replace(examples[0], source_category="manual_pointer"), *examples[1:])
        changed_completion = (replace(examples[0], round_completed=True), *examples[1:])
        for changed in (changed_type, changed_source, changed_completion, tuple(reversed(examples))):
            with self.subTest(changed=changed[0]):
                self.assertNotEqual(numeric_comparison_identity(changed), original)
                self.assertIn(examples[-1].example_id,
                              comparison_holdout_for_selection(changed, snapshot))

    def test_corrupted_holdout_snapshot_fails_closed(self):
        _policy, examples = fixture()
        snapshot = make_comparison_holdout(examples, (examples[-1].example_id,))
        for damaged in (replace(snapshot, key=b"x" * 32),
                        replace(snapshot, positions=frozenset((b"x" * 32,))),
                        replace(snapshot, selected_ids=(examples[0].example_id,)),
                        replace(snapshot, identity="0" * 64),
                        replace(snapshot, seal=b"x" * 32)):
            with self.subTest(damaged=damaged), self.assertRaisesRegex(ValueError, "Select current holdout"):
                comparison_holdout_for_selection(examples, damaged)

    def test_distinct_ids_at_a_holdout_position_are_rejected(self):
        policy, examples = fixture()
        rows = list(policy.recorded_samples())
        rows[-1] = (rows[-1][0], *rows[0][1:3], rows[-1][3])
        policy = PlayStyle()
        for row in rows:
            policy.record(*row)
        self.assertTrue(policy.train())
        examples = examples_from_rows(policy.recorded_samples(), "manual_keyboard")
        with self.assertRaisesRegex(ValueError, "position overlaps"):
            prepare_numeric_selection(policy, examples,
                                      tuple(x.example_id for x in examples[:15]),
                                      excluded_ids=(examples[-1].example_id,))

    def test_misaligned_or_untrained_rows_are_rejected(self):
        policy, examples = fixture()
        ids = tuple(x.example_id for x in examples[:15])
        for altered in (
                examples[1:],
                (replace(examples[0], row=(0.0, 999.0, 0.0, -1)), *examples[1:]),
                (replace(examples[0], row=(*examples[0].row[:3], -1.0)), *examples[1:]),
                (replace(examples[0], example_id=examples[1].example_id), *examples[1:]),
                (replace(examples[0], temporal_order=1, temporal_segment=0), *examples[1:])):
            with self.subTest(first=altered[0]), self.assertRaises(ValueError):
                prepare_numeric_selection(policy, altered, ids)
        policy.record(10.0, 2.0, 1.0, 0)
        with self.assertRaises(ValueError):
            prepare_numeric_selection(policy, examples, ids)
        with self.assertRaises(ValueError):
            prepare_numeric_selection(PlayStyle(), (), ())

    def test_minimum_and_single_action_are_not_promoted(self):
        policy, examples = fixture()
        with self.assertRaisesRegex(ValueError, "12"):
            prepare_numeric_selection(policy, examples, tuple(x.example_id for x in examples[:11]))
        policy, examples = fixture(39)
        same = tuple(x.example_id for i, x in enumerate(examples) if i % 3 == 0)
        with self.assertRaisesRegex(ValueError, "distinct actions"):
            prepare_numeric_selection(policy, examples, same)

    def test_capacity_and_temporal_metadata(self):
        policy, examples = fixture(2048)
        examples = tuple(replace(x, temporal_order=i, temporal_segment=0)
                         for i, x in enumerate(examples))
        result = prepare_numeric_selection(policy, examples, tuple(x.example_id for x in examples[:12]))
        self.assertEqual(result.total_count, 2048)
        self.assertIsNone(load_learning_project_bytes(result.package.data).temporal_model)
        with self.assertRaises(ValueError):
            prepare_numeric_selection(policy, examples + (examples[-1],), ("sample-0001",))

    def test_save_uses_reviewed_bytes_and_rejects_tampered_preview(self):
        policy, examples = fixture()
        result = prepare_numeric_selection(policy, examples, tuple(x.example_id for x in examples[:15]))
        with patch("shadowplayer_worker.learning_package.write_verified_exclusive") as write:
            save_package_preview(result.package, Path("synthetic-only.zip"))
            write.assert_called_once_with(Path("synthetic-only.zip"), result.package.data)
            with self.assertRaises(ValueError):
                save_package_preview(replace(result.package, sha256="0" * 64), Path("synthetic-only.zip"))
            self.assertEqual(write.call_count, 1)


class ExportCallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse((ROOT / "src/python/shadowplayer_worker/scope_preview.py").read_text(encoding="utf-8"))
        function = next(node for node in ast.walk(tree)
                        if isinstance(node, ast.FunctionDef) and node.name == "export_numeric_selection")
        function.decorator_list = []
        cls.code = compile(ast.Module(body=[function], type_ignores=[]), "<synthetic callback>", "exec")

    def setup_callback(self, *, change_at=None, confirmed=True, exists=False, readback="verified",
                       selected=("sample-0001", "sample-0002"), examples=(), snapshot=None, policy=None):
        state = {"generation": 0}
        plan = SimpleNamespace(data=b"synthetic")
        selection = SimpleNamespace(package=plan)
        status = Mock()
        def change(stage):
            if change_at == stage:
                state["generation"] += 1
        def capture(**_kwargs):
            return state["generation"]
        def preflight():
            change("preflight")
            return True
        def choose(**_kwargs):
            change("path")
            return "synthetic.zip"
        def confirm(*_args):
            change("confirm")
            return confirmed
        def save(*_args):
            change("write")
        class FakePath:
            name = "synthetic.zip"
            def __init__(self, _path):
                pass
            def exists(self):
                return exists
        writer = Mock(side_effect=save)
        prepare = Mock(return_value=selection)
        ns = dict(active_page="learning_data", learning_tabs=SimpleNamespace(select=lambda: "tab"),
                  learning_content="tab", comparison_busy=False, teach_round_busy=False, teach_round_active=False,
                  learning_change_busy=[False], review_tree=SimpleNamespace(selection=lambda: selected),
                  capture_export_context=capture,
                  export_context_is_current=lambda _watch, value: capture() == value,
                  prepare_learning_file_dialog=preflight, model=policy, review_examples=examples,
                  comparison_holdout_snapshot=snapshot, teach_round_revision=0, status=status,
                  comparison_holdout_for_selection=comparison_holdout_for_selection,
                  prepare_numeric_selection=prepare, format_numeric_selection_preview=lambda _s: "preview",
                  filedialog=SimpleNamespace(asksaveasfilename=choose), Path=FakePath,
                  confirm_scrolled_preview=confirm, tk=None, ttk=None, root=None,
                  save_package_preview=writer, verify_exported_bytes=lambda *_args: readback)
        exec(self.code, ns)
        return ns["export_numeric_selection"], writer, prepare, status

    def test_success_and_no_model_publication(self):
        callback, writer, prepare, status = self.setup_callback()
        callback()
        writer.assert_called_once()
        prepare.assert_called_once()
        self.assertIn("unchanged", status.set.call_args.args[0])

    def test_stale_at_each_gate_and_cancel(self):
        for stage in ("preflight", "path", "confirm"):
            callback, writer, _, status = self.setup_callback(change_at=stage)
            callback()
            writer.assert_not_called()
            self.assertIn("No copy", status.set.call_args.args[0])
        callback, writer, _, _ = self.setup_callback(confirmed=False)
        callback()
        writer.assert_not_called()

    def test_comparison_guard_in_export_callback_after_unrelated_changes(self):
        policy = PlayStyle()
        for i in range(30):
            policy.record(i / 8, float(i), 5.0, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        examples = tuple(replace(x, round_completed=True)
                         for x in examples_from_rows(policy.recorded_samples(), "manual_keyboard"))
        holdout = (examples[-1].example_id,)
        compare, get_snapshot = compare_callback(examples, holdout)
        compare()
        snapshot = get_snapshot()
        policy.teach_quality = {"unrelated": "synthetic"}
        callback, writer, prepare, status = self.setup_callback(
            selected=holdout, examples=examples, snapshot=snapshot, policy=policy)
        prepare.side_effect = prepare_numeric_selection
        callback()
        writer.assert_not_called()
        self.assertIn("holdout", status.set.call_args.args[0])

        changed = tuple(replace(x, row=(x.row[0], x.row[1] + 100, *x.row[2:]))
                        for x in examples)
        callback, writer, prepare, _status = self.setup_callback(
            selected=holdout, examples=changed, snapshot=snapshot, policy=policy)
        callback()
        writer.assert_called_once()
        self.assertEqual(prepare.call_args.kwargs["excluded_ids"], ())

        callback, writer, prepare, status = self.setup_callback(
            selected=holdout, examples=changed, snapshot=(), policy=policy)
        callback()
        writer.assert_not_called()
        prepare.assert_not_called()
        self.assertIn("Select current holdout", status.set.call_args.args[0])

    def test_existing_destination_and_unverified_output(self):
        callback, writer, _, _ = self.setup_callback(exists=True)
        callback()
        writer.assert_not_called()
        callback, writer, _, status = self.setup_callback(readback="mismatch")
        callback()
        writer.assert_called_once()
        self.assertIn("left untouched", status.set.call_args.args[0])

    def test_change_during_write_is_reported_without_publishing(self):
        callback, writer, _, status = self.setup_callback(change_at="write")
        callback()
        writer.assert_called_once()
        self.assertIn("was saved and verified", status.set.call_args.args[0])
        self.assertIn("changed", status.set.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
