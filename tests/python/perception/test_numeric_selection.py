"""Synthetic numeric selection and export callback tests. OpenAI-Codex."""

import ast
from dataclasses import replace
from pathlib import Path
import sys
import textwrap
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src" / "python"))

from shadowplayer_worker.app.scope_preview import learning_zip_preview_details
from shadowplayer_worker.learning.learning_package import (
    load_learning_project_bytes, prepare_package_preview, save_package_preview,
)
from shadowplayer_worker.learning.learning_review import examples_from_rows
from shadowplayer_worker.perception.numeric_selection import (
    comparison_holdout_for_selection, format_numeric_selection_preview,
    make_comparison_holdout, make_comparison_holdout_from_dataset,
    numeric_comparison_identity, prepare_numeric_selection,
)
from shadowplayer_worker.app.learning_comparison_ui import (
    build_comparison_dataset, summarize_comparison_dataset,
)
from shadowplayer_worker.learning.learning_comparison_package import (
    load_comparison_bytes, prepare_comparison_preview,
)
from shadowplayer_worker.learning.play_style import PlayStyle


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


def compare_callback(examples, selected, *, confirmed=True, started=True, current=True):
    """Run the real comparison entry with synthetic widgets and a fake worker."""
    source = (ROOT / "src/python/shadowplayer_worker/app/scope_preview.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    functions = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    body = "\n".join(textwrap.indent(ast.unparse(functions[name]), "    ")
                     for name in ("start_comparison_with_holdout", "compare_selected_examples"))
    wrapper = ("def make_callback():\n"
               "    comparison_holdout_snapshot = None\n"
               + body + "\n    return compare_selected_examples, lambda: comparison_holdout_snapshot\n")
    namespace = dict(
        active_page="learning_data", learning_tabs=SimpleNamespace(select=lambda: "tab"),
        learning_content="tab", comparison_busy=False, export_operation_active=[False],
        prepare_learning_file_dialog=lambda: True,
        review_tree=SimpleNamespace(selection=lambda: selected), review_examples=examples,
        build_comparison_dataset=build_comparison_dataset,
        make_comparison_holdout_from_dataset=make_comparison_holdout_from_dataset,
        comparison_status_hint=Mock(), comparison_selection_hint=Mock(),
        capture_export_context=lambda **_kw: object(),
        export_context_is_current=lambda *_args: current,
        messagebox=SimpleNamespace(askokcancel=lambda *_args, **_kw: confirmed), root=None,
        start_comparison_worker=Mock(return_value=started), numeric_selection_epoch=[0],
    )
    exec(compile(wrapper, "<synthetic comparison>", "exec"), namespace)
    return namespace["make_callback"]()


def comparison_load_callback(data, *, confirmed=True, started=True, previous=None):
    """Run the real load callback with an in-memory comparison and fake UI."""
    source = (ROOT / "src/python/shadowplayer_worker/app/scope_preview.py").read_text(encoding="utf-8")
    functions = {node.name: node for node in ast.walk(ast.parse(source))
                 if isinstance(node, ast.FunctionDef)}
    names = ["start_comparison_with_holdout", "load_comparison_set"]
    body = "\n".join(textwrap.indent(ast.unparse(functions[name]), "    ") for name in names)
    wrapper = ("def make_callbacks():\n"
               "    comparison_holdout_snapshot = previous\n"
               + body + "\n    return load_comparison_set, lambda: comparison_holdout_snapshot\n")
    worker = Mock(return_value=started)
    prompt = Mock(return_value=confirmed)
    status = Mock()
    epoch = [0]
    env = dict(previous=previous, numeric_selection_epoch=epoch,
               active_page="learning_data", learning_content="tab", export_operation_active=[False],
               learning_tabs=SimpleNamespace(select=lambda: "tab"), comparison_busy=False,
               comparison_status_hint=status, prepare_learning_file_dialog=lambda: True,
               filedialog=SimpleNamespace(askopenfilename=lambda **_kw: "synthetic.spcompare.json"),
               messagebox=SimpleNamespace(askokcancel=prompt), root=None, Path=Path,
               load_comparison=lambda _path: load_comparison_bytes(data),
               prepare_comparison_preview=prepare_comparison_preview,
               summarize_comparison_dataset=summarize_comparison_dataset,
               format_comparison_package_preview=lambda *_args: "synthetic preview",
               start_comparison_worker=worker,
               make_comparison_holdout_from_dataset=make_comparison_holdout_from_dataset)
    exec(compile(wrapper, "<synthetic comparison load>", "exec"), env)
    callback, snapshot = env["make_callbacks"]()
    callback()
    return snapshot(), epoch[0], worker, prompt, status


class NumericSelectionTests(unittest.TestCase):
    def test_loaded_comparison_protects_positions_after_numeric_zip_reload(self):
        policy = PlayStyle()
        for i in range(24):
            policy.record(i / 8, float(i), 1.0, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        examples = tuple(replace(item, round_completed=True) for item in
                         examples_from_rows(policy.recorded_samples(), "manual_keyboard"))
        holdout = tuple(item.example_id for item in examples[12:])
        dataset, _ = build_comparison_dataset(examples, holdout)
        data = prepare_comparison_preview(dataset).data
        snapshot, epoch, worker, prompt, _ = comparison_load_callback(data)
        prompt.assert_called_once()
        worker.assert_called_once()
        self.assertIsNotNone(snapshot)
        self.assertEqual(epoch, 1)

        preview = prepare_package_preview(
            policy, source_category="manual_keyboard", consent_scope="this_local_export_only",
            sample_sources=("manual_keyboard",) * 24,
        )
        restored = load_learning_project_bytes(preview.data)
        reloaded = examples_from_rows(restored.trained_samples(), restored.sample_sources)
        self.assertTrue(all(item.round_completed is None for item in reloaded))
        excluded = comparison_holdout_for_selection(reloaded, snapshot)
        self.assertEqual(excluded, holdout)
        with self.assertRaisesRegex(ValueError, "holdout"):
            prepare_numeric_selection(restored.model, reloaded,
                                      tuple(item.example_id for item in reloaded), excluded_ids=excluded)
        allowed = tuple(item.example_id for item in reloaded[:12])
        result = prepare_numeric_selection(restored.model, reloaded, allowed, excluded_ids=excluded)
        self.assertEqual(load_learning_project_bytes(result.package.data).trained_samples(),
                         restored.trained_samples()[:12])
    def test_loaded_holdout_matches_all_positions_after_reorder_and_id_reuse(self):
        policy = PlayStyle()
        for i in range(24):
            policy.record(i / 8, float(i), 1.0, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        examples = tuple(replace(item, round_completed=True) for item in
                         examples_from_rows(policy.recorded_samples(), "manual_keyboard"))
        dataset, _ = build_comparison_dataset(examples, (examples[0].example_id,))
        snapshot, epoch, worker, prompt, _ = comparison_load_callback(
            prepare_comparison_preview(dataset).data,
        )
        self.assertEqual(epoch, 1)
        worker.assert_called_once()
        self.assertIn("exclude its human holdout positions", prompt.call_args.args[1])

        # The same position occurs twice after reordering and uses signed zero.
        copy = PlayStyle()
        rows = list(policy.recorded_samples()[1:])
        rows.extend(((0, -0.0, 1, -1), (0, 0, 1.0, 1)))
        for index, (_time, dx, dy, action) in enumerate(rows):
            copy.record(index / 8, dx, dy, action)
        self.assertTrue(copy.train())
        current = examples_from_rows(copy.recorded_samples(), "manual_keyboard")
        excluded = comparison_holdout_for_selection(current, snapshot)
        self.assertEqual(excluded, tuple(item.example_id for item in current[-2:]))
        with self.assertRaisesRegex(ValueError, "holdout"):
            prepare_numeric_selection(copy, current,
                                      tuple(item.example_id for item in current[:12]) + excluded,
                                      excluded_ids=excluded)
        allowed = tuple(item.example_id for item in current[:12])
        self.assertEqual(prepare_numeric_selection(copy, current, allowed,
                                                   excluded_ids=excluded).selected_count, 12)

    def test_comparison_load_failure_or_cancel_keeps_previous_protection(self):
        _policy, examples = fixture()
        examples = tuple(replace(item, source_category="manual_keyboard", ai_mode=None,
                                 round_completed=True) for item in examples)
        dataset, _ = build_comparison_dataset(examples, (examples[-1].example_id,))
        data = prepare_comparison_preview(dataset).data
        previous = make_comparison_holdout(examples, (examples[-2].example_id,))
        for payload, confirmed, started, worker_calls in (
                (data, False, True, 0), (b"invalid", True, True, 0), (data, True, False, 1)):
            with self.subTest(confirmed=confirmed, started=started, valid=payload == data):
                snapshot, epoch, worker, _prompt, _status = comparison_load_callback(
                    payload, confirmed=confirmed, started=started, previous=previous,
                )
                self.assertIs(snapshot, previous)
                self.assertEqual(epoch, 0)
                self.assertEqual(worker.call_count, worker_calls)

    def test_current_comparison_requires_confirmation_current_context_and_start(self):
        policy = PlayStyle()
        for i in range(24):
            policy.record(i / 8, float(i), 1.0, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        examples = tuple(replace(item, round_completed=True) for item in
                         examples_from_rows(policy.recorded_samples(), "manual_keyboard"))
        selected = (examples[-1].example_id,)
        for options in (dict(confirmed=False), dict(current=False), dict(started=False)):
            with self.subTest(options=options):
                compare, snapshot = compare_callback(examples, selected, **options)
                compare()
                self.assertIsNone(snapshot())

    def test_same_dataset_excludes_every_duplicate_position(self):
        policy = PlayStyle()
        for i in range(24):
            policy.record(i / 8, -0.0 if i in (0, 23) else float(i), 1.0,
                          -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        examples = tuple(replace(item, round_completed=True) for item in
                         examples_from_rows(policy.recorded_samples(), "manual_keyboard"))
        selected = (examples[0].example_id,)
        snapshot = make_comparison_holdout(examples, selected)
        self.assertEqual(comparison_holdout_for_selection(examples, snapshot),
                         (examples[0].example_id, examples[-1].example_id))

    def test_supplement_rounds_preserve_holdout_and_selected_reload(self):
        from shadowplayer_worker.teaching.teach_rounds import (
            RoundState, TeachRoundOutcome, commit_round_append, prepare_round_append,
            undo_round_append,
        )
        policy = PlayStyle()
        for i in range(24):
            policy.record(i / 8, float(i), 10, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        examples = tuple(replace(item, round_completed=True) for item in
                         examples_from_rows(policy.recorded_samples(), "manual_keyboard"))
        state = RoundState(0, policy, None, examples)
        dataset, _ = build_comparison_dataset(examples, tuple(x.example_id for x in examples[12:]))
        snapshot = make_comparison_holdout_from_dataset(dataset)
        original = policy.trained_samples()
        for round_id in (1, 2):
            rows = tuple((i / 8, float(100 * round_id + i), 10.0,
                          -1 if i % 2 else 1) for i in range(12))
            outcome = TeachRoundOutcome(round_id, state.revision, rows,
                                        ("manual_pointer",) * 12, True, "complete")
            committed = commit_round_append(state, prepare_round_append(state, outcome, False))
            state = committed.state
        self.assertEqual(len(state.examples), 48)
        excluded = comparison_holdout_for_selection(state.examples, snapshot)
        self.assertEqual(excluded, tuple(x.example_id for x in examples[12:]))
        selected = tuple(x.example_id for x in state.examples[36:48][::-1])
        result = prepare_numeric_selection(state.play_style, state.examples, selected,
                                           excluded_ids=excluded)
        loaded = load_learning_project_bytes(result.package.data)
        self.assertEqual(loaded.sample_sources, ("manual_pointer",) * 12)
        self.assertEqual(tuple(row[1:] for row in loaded.trained_samples()),
                         tuple(x.row[1:] for x in state.examples[36:48]))
        with self.assertRaisesRegex(ValueError, "holdout"):
            prepare_numeric_selection(state.play_style, state.examples, excluded,
                                      excluded_ids=excluded)
        base = prepare_package_preview(
            state.play_style, source_category="mixed", consent_scope="this_local_export_only",
            sample_sources=tuple(x.source_category for x in state.examples),
        )
        from shadowplayer_worker.learning.learning_package import prepare_review_provenance_preview
        loaded = load_learning_project_bytes(
            prepare_review_provenance_preview(base, state.examples).data)
        restored = tuple(replace(item, round_completed=field[0], ai_mode=field[1])
                         for item, field in zip(
                             examples_from_rows(loaded.trained_samples(), loaded.sample_sources),
                             loaded.review_provenance))
        self.assertEqual(len(comparison_holdout_for_selection(restored, snapshot)), 12)
        self.assertEqual(len(build_comparison_dataset(restored, tuple(
            x.example_id for x in restored[12:24]))[0].training_rows), 36)
        previous = undo_round_append(state, committed.undo_token)
        self.assertEqual(len(previous.examples), 36)
        self.assertEqual(comparison_holdout_for_selection(previous.examples, snapshot), excluded)
        self.assertEqual(policy.trained_samples(), original)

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

    # OpenAI-Codex_SourceCode02: exercise the exact English and translated ZIP previews.
    def test_numeric_zip_preview_translates_templates_and_preserves_package_facts(self):
        from shadowplayer_worker.app import display_language as language

        entry = SimpleNamespace(name="colour {0} 示例.json", size_bytes=24, sha256="a" * 64)
        package = SimpleNamespace(manifest={"version": 8}, size_bytes=2048,
                                  sha256="b" * 64, entries=(entry,))
        selection = SimpleNamespace(
            package=package, source_counts=(("manual_keyboard", 3), ("reviewed_ai_annotation", 3)),
            selected_count=6, total_count=9, reloaded_prediction=(0.0, "colour {1}"),
            review_fields=((True, None), (False, None), (None, None),
                           (None, "local"), (None, "cloud"), (None, "unknown")),
            duration_seconds=2.5,
        )
        expected_summary = (
            "Export 6 of 9 numeric examples as a separate PlayStyle copy.\n"
            "Sources manual keyboard 3, reviewed ai annotation 3.\n"
            "The active model and strategy stay unchanged. No Temporal model, visual projects, "
            "logs or unselected rows are included.\n"
            "Status describes the original round, which may be only partly selected.\n"
            "Non-AI round status among 6 selected rows: completed 1, interrupted 1, not recorded 1.\n"
            "Reviewed AI among 6 selected rows: local 1, cloud 1, not recorded 1.\n"
            "Relative time runs from 0 to 2.5 seconds. This does not establish a complete selected round.\n"
            "First selected position prediction after reload float 0.0 (colour {1}). "
            "The copy matched before saving.\n"
            "ZIP v8 · 2048 bytes"
        )
        expected = (
            f"{expected_summary} · SHA-256 {package.sha256}\nZIP entries\n"
            f"{entry.name} · 24 bytes · SHA-256 {entry.sha256}"
        )
        self.assertEqual(format_numeric_selection_preview(selection), expected)
        self.assertEqual(
            format_numeric_selection_preview(selection, include_integrity_details=False), expected_summary,
        )
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(code=code):
                def translate(template):
                    for fact in (entry.name, package.sha256, entry.sha256, "colour {1}"):
                        self.assertNotIn(fact, template)
                    return language.text(template, code)

                preview = format_numeric_selection_preview(selection, translate=translate)
                summary = format_numeric_selection_preview(
                    selection, translate=translate, include_integrity_details=False,
                )
                for fact in (entry.name, package.sha256, entry.sha256):
                    self.assertIn(fact, preview)
                    self.assertNotIn(fact, summary)
                self.assertIn("colour {1}", preview)
                self.assertIn("manual keyboard 3, reviewed ai annotation 3", preview)
                if code.startswith("en-"):
                    self.assertEqual(preview, expected)
                    self.assertEqual(summary, expected_summary)
                else:
                    self.assertNotIn("Status describes the original round", preview)
                    self.assertIn("原始回合" if code == "zh-CN" else "原本的回合", preview)
                    self.assertIn("ZIP 压缩包条目" if code == "zh-CN" else "ZIP 封存項目", preview)
                    self.assertIn("ZIP v8 · 2048 字节" if code == "zh-CN" else "ZIP v8 · 2048 位元組", summary)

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
        self.assertEqual(snapshot.selected_ids, ())
        self.assertEqual(comparison_holdout_for_selection(examples, snapshot), holdout)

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
        with patch("shadowplayer_worker.learning.learning_package.write_verified_exclusive") as write:
            save_package_preview(result.package, Path("synthetic-only.zip"))
            write.assert_called_once_with(Path("synthetic-only.zip"), result.package.data)
            with self.assertRaises(ValueError):
                save_package_preview(replace(result.package, sha256="0" * 64), Path("synthetic-only.zip"))
            self.assertEqual(write.call_count, 1)


class ExportCallbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse((ROOT / "src/python/shadowplayer_worker/app/scope_preview.py").read_text(encoding="utf-8"))
        function = next(node for node in ast.walk(tree)
                        if isinstance(node, ast.FunctionDef) and node.name == "export_numeric_selection")
        function.decorator_list = []
        cls.code = compile(ast.Module(body=[function], type_ignores=[]), "<synthetic callback>", "exec")
        policy, examples = fixture()
        cls.synthetic_selection = prepare_numeric_selection(
            policy, examples, tuple(item.example_id for item in examples[:15]),
        )

    def setup_callback(self, *, change_at=None, confirmed=True, exists=False, readback="verified",
                       selected=("sample-0001", "sample-0002"), examples=(), snapshot=None, policy=None):
        state = {"generation": 0}
        selection = self.synthetic_selection
        status = Mock()
        def change(stage):
            if change_at == stage:
                state["generation"] += 1
        def capture(**kwargs):
            return state["generation"] - kwargs.get("numeric_epoch_offset", 0)
        def preflight(*, on_preview_paused=None):
            if change_at == "pause":
                state["generation"] += 1
                on_preview_paused()
            if change_at == "pause_and_change":
                state["generation"] += 2
                on_preview_paused()
            change("preflight")
            return True
        def choose(**_kwargs):
            change("path")
            return "synthetic.zip"
        def confirm(_tk, _ttk, _parent, _title, _summary, *, hash_details):
            self.assertTrue(hash_details)
            change("confirm")
            return confirmed
        def save(*_args):
            change("write")
        class FakePath:
            def __init__(self, path):
                self.name = Path(path).name
            def exists(self):
                return exists
        writer = Mock(side_effect=save)
        prepare = Mock(return_value=selection)
        ns = dict(active_page="learning_data", learning_tabs=SimpleNamespace(select=lambda: "tab"),
                  learning_content="tab", comparison_busy=False, teach_round_busy=False, teach_round_active=False,
                  learning_change_busy=[False], review_tree=SimpleNamespace(selection=lambda: selected),
                  capture_export_context=capture,
                  export_context_is_current=lambda watch, value: capture(**watch) == value,
                  prepare_learning_file_dialog=preflight, model=policy, review_examples=examples,
                  comparison_holdout_snapshot=snapshot, teach_round_revision=0, status=status,
                  comparison_holdout_for_selection=comparison_holdout_for_selection,
                  prepare_numeric_selection=prepare, format_numeric_selection_preview=format_numeric_selection_preview,
                  learning_zip_preview_details=learning_zip_preview_details,
                  zip_preview_translator=lambda: lambda template: template,
                  numeric_selection_review_choice=SimpleNamespace(get=lambda: False),
                  filedialog=SimpleNamespace(asksaveasfilename=choose), Path=FakePath,
                  confirm_scrolled_preview=confirm, tk=None, ttk=None, root=None,
                  save_package_preview=writer, verify_exported_bytes=Mock(return_value=readback))
        exec(self.code, ns)
        return ns["export_numeric_selection"], writer, prepare, status

    def test_opt_in_callback_and_stale_confirmation(self):
        policy, examples = fixture()
        examples = tuple(replace(item, round_completed=True) if item.source_category != "reviewed_ai_annotation"
                         else replace(item, ai_mode="local") for item in examples)
        selected = tuple(item.example_id for item in examples[:18])
        callback, writer, prepare, _ = self.setup_callback(selected=selected, examples=examples, policy=policy)
        choice = [True]
        callback.__globals__["numeric_selection_review_choice"] = SimpleNamespace(get=lambda: choice[0])
        prepare.side_effect = prepare_numeric_selection
        callback()
        self.assertTrue(prepare.call_args.kwargs["include_review"])
        self.assertEqual(writer.call_args.args[0].manifest["version"], 8)
        callback, writer, prepare, _ = self.setup_callback(selected=selected, examples=examples, policy=policy)
        namespace = callback.__globals__
        namespace["numeric_selection_review_choice"] = SimpleNamespace(get=lambda: choice[0])
        namespace["capture_export_context"] = lambda **_kw: choice[0]
        namespace["export_context_is_current"] = lambda _watch, value: value == choice[0]
        def revoke(_tk, _ttk, _parent, _title, _summary, *, hash_details):
            self.assertTrue(hash_details)
            choice[0] = False
            return True
        namespace["confirm_scrolled_preview"] = revoke
        callback()
        writer.assert_not_called()

    def test_success_and_no_model_publication(self):
        callback, writer, prepare, status = self.setup_callback()
        callback()
        writer.assert_called_once()
        prepare.assert_called_once()
        self.assertIn("unchanged", status.set.call_args.args[0])

    def test_only_the_requested_preview_pause_is_allowed(self):
        callback, writer, _, _ = self.setup_callback(change_at="pause")
        callback()
        writer.assert_called_once()
        callback, writer, _, _ = self.setup_callback(change_at="pause_and_change")
        callback()
        writer.assert_not_called()

    def test_stale_at_each_gate_and_cancel(self):
        for stage in ("preflight", "path", "confirm"):
            callback, writer, _, status = self.setup_callback(change_at=stage)
            callback()
            writer.assert_not_called()
            self.assertIn("No copy", status.set.call_args.args[0])
        callback, writer, _, _ = self.setup_callback(confirmed=False)
        callback()
        writer.assert_not_called()

    def test_confirmed_export_writes_exact_reviewed_bytes_without_holdout(self):
        policy = PlayStyle()
        for i in range(24):
            policy.record(i / 8, float(i), 1.0, -1 if i % 2 else 1)
        self.assertTrue(policy.train())
        examples = tuple(replace(item, round_completed=True) for item in
                         examples_from_rows(policy.recorded_samples(), "manual_keyboard"))
        dataset, _ = build_comparison_dataset(examples, tuple(x.example_id for x in examples[12:]))
        snapshot, _, _, _, _ = comparison_load_callback(prepare_comparison_preview(dataset).data)
        before = policy.recorded_samples(), policy.trained_samples(), examples
        selected = tuple(x.example_id for x in examples[:12])
        callback, writer, prepare, _ = self.setup_callback(
            selected=selected, examples=examples, snapshot=snapshot, policy=policy,
        )
        prepare.side_effect = prepare_numeric_selection
        confirm = Mock(return_value=True)
        callback.__globals__["confirm_scrolled_preview"] = confirm
        callback()
        writer.assert_called_once()
        confirm.assert_called_once()
        package, destination = writer.call_args.args
        self.assertEqual(confirm.call_args.args[-2], "Review selected numeric examples")
        summary = confirm.call_args.args[-1]
        details = confirm.call_args.kwargs["hash_details"]
        self.assertTrue(summary.startswith(f"Destination {destination.name}\n\n"))
        self.assertIn("Export 12 of 24 numeric examples as a separate PlayStyle copy.", summary)
        self.assertIn(f"ZIP v{package.manifest['version']} · {package.size_bytes} bytes", summary)
        self.assertNotIn(package.sha256, summary)
        self.assertIn(f"Archive: {package.size_bytes:,} bytes · SHA-256 {package.sha256}", details)
        for entry in package.entries:
            self.assertNotIn(entry.sha256, summary)
            self.assertIn(f"{entry.name}: {entry.size_bytes:,} bytes · SHA-256 {entry.sha256}", details)
        callback.__globals__["verify_exported_bytes"].assert_called_once_with(destination, package.data)
        restored = load_learning_project_bytes(package.data)
        self.assertEqual(restored.trained_samples(), policy.trained_samples()[:12])
        self.assertEqual((policy.recorded_samples(), policy.trained_samples(), examples), before)

    # OpenAI-Codex_SourceCode02: a bad archive or entry cannot reach confirmation or writing.
    def test_unverified_preview_refuses_confirmation_and_write(self):
        selection = self.synthetic_selection
        package = selection.package
        first_entry, *remaining = package.entries
        damaged_entry = replace(first_entry, sha256="0" * 64)
        for damaged in (
            replace(package, sha256="0" * 64),
            replace(package, entries=(damaged_entry, *remaining)),
        ):
            with self.subTest(archive_matches=damaged.sha256 == package.sha256):
                callback, writer, prepare, status = self.setup_callback()
                prepare.return_value = replace(selection, package=damaged)
                confirm = Mock(return_value=True)
                callback.__globals__["confirm_scrolled_preview"] = confirm
                callback()
                confirm.assert_not_called()
                writer.assert_not_called()
                callback.__globals__["verify_exported_bytes"].assert_not_called()
                self.assertIn("The copy could not be confirmed as saved", status.set.call_args.args[0])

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


class SelectedReviewRoundtripTests(unittest.TestCase):
    def test_opt_in_selected_provenance_in_isolated_process(self):
        import json
        import subprocess
        import zipfile
        from io import BytesIO

        policy = PlayStyle()
        actions = (-1, 0.0, 0.75, 1.0)
        sources = ("manual_keyboard", "manual_pointer", "reviewed_ai_annotation")
        for i in range(42):
            policy.record(i / 8, float(i + 1), 2.0, actions[i % 4])
        self.assertTrue(policy.train())
        examples = examples_from_rows(policy.recorded_samples(), tuple(sources[i % 3] for i in range(42)))
        examples = tuple(replace(item, example_id=f"teach-round-987-sample-{i + 1:04d}",
                                 round_completed=(True, False, None)[(i // 3) % 3] if i % 3 != 2 else None,
                                 ai_mode=("local", "cloud", "unknown")[(i // 3) % 3] if i % 3 == 2 else None)
                         for i, item in enumerate(examples))
        chosen = tuple(item for i, item in enumerate(examples) if i % 2 == 0)
        ids = tuple(item.example_id for item in reversed(chosen))
        before = policy.recorded_samples(), policy.trained_samples(), examples
        ordinary = prepare_numeric_selection(policy, examples, ids)
        self.assertEqual(ordinary.package.data, prepare_numeric_selection(policy, examples, ids, include_review=False).package.data)
        self.assertEqual(ordinary.package.manifest["version"], 5)
        reviewed = prepare_numeric_selection(policy, examples, ids, include_review=True)
        self.assertEqual(reviewed.package.manifest["version"], 8)
        self.assertEqual(reviewed.review_fields, tuple((item.round_completed, item.ai_mode) for item in chosen))
        self.assertIn("Relative time", format_numeric_selection_preview(reviewed))
        with zipfile.ZipFile(BytesIO(reviewed.package.data)) as archive:
            self.assertEqual(set(archive.namelist()), {"manifest.json", "samples.json"})
            self.assertNotIn(b"teach-round-987", b"".join(archive.read(name) for name in archive.namelist()))
        child = '''
import json, sys
sys.path.insert(0, sys.argv[1])
from shadowplayer_worker.learning.learning_package import load_learning_project_bytes
p = load_learning_project_bytes(sys.stdin.buffer.read())
rows = p.trained_samples()
print(json.dumps(dict(version=p.package_version, rows=rows, types=[type(r[3]).__name__ for r in rows],
                      sources=p.sample_sources, review=p.review_provenance,
                      prediction=p.model.predict_supported_with_reason(rows[0][1], rows[0][2]))))
'''
        for selection in (ordinary, reviewed):
            result = subprocess.run([sys.executable, "-I", "-B", "-c", child, str(ROOT / "src" / "python")],
                                    input=selection.package.data, capture_output=True, check=True)
            restored = json.loads(result.stdout)
            self.assertEqual(restored["version"], selection.package.manifest["version"])
            origin = chosen[0].row[0]
            expected = [(r[0] - origin, *r[1:]) for r in (item.row for item in chosen)]
            self.assertEqual(restored["rows"], [list(row) for row in expected])
            self.assertEqual(restored["types"], [type(row[3]).__name__ for row in expected])
            self.assertEqual(restored["sources"], [item.source_category for item in chosen])
            self.assertEqual(restored["review"], None if selection.review_fields is None else
                             [list(field) for field in selection.review_fields])
            self.assertEqual(restored["prediction"], list(selection.reloaded_prediction))
        self.assertEqual((policy.recorded_samples(), policy.trained_samples(), examples), before)

    def test_reviewed_package_families_in_isolated_reader(self):
        import json
        import subprocess
        from shadowplayer_worker.learning import learning_package as package
        from shadowplayer_worker.teaching import visual_teaching as visual

        policy, examples = fixture()
        examples = tuple(replace(item, round_completed=True) if item.source_category != "reviewed_ai_annotation"
                         else replace(item, ai_mode="cloud") for item in examples)
        sources = tuple(item.source_category for item in examples)
        options = dict(source_category="mixed", consent_scope="this_local_export_only", sample_sources=sources)
        feature = visual.VisualFeature(luma_grid=(128,) * visual.LUMA_VALUE_COUNT,
                                       chroma_grid=(85,) * visual.CHROMA_VALUE_COUNT,
                                       aspect_ratio_milli=1000, mean_luminance_q255=128, contrast_q255=32,
                                       pillow_version=None)
        example = visual.VisualExample(example_id=1, feature=feature, label_id=1, confirmed_label="synthetic",
                                       relative_time_ms=0, segment_id=1, action=None,
                                       normalized_region=(0.1, 0.1, 0.9, 0.9), input_source="no_action")
        single = package.prepare_learning_bundle_preview(policy, **options, visual_examples=(example,))
        keyboard = replace(example, action=-0.5, input_source="keyboard")
        other = replace(keyboard, action=0.5, feature=replace(feature, pillow_version="12.0.0"))
        projects = (visual.visual_examples_to_dict((keyboard,)), visual.visual_examples_to_dict((other,)))
        multi = package.prepare_multi_visual_bundle_preview(policy, **options, visual_projects=projects)
        numeric = package.prepare_package_preview(policy, **options)
        child = '''
import json, sys
sys.path.insert(0, sys.argv[1])
from shadowplayer_worker.learning.learning_package import load_learning_project_bytes
p = load_learning_project_bytes(sys.stdin.buffer.read())
model = getattr(p, "model", None) or p.play_style
print(json.dumps(dict(base=p.review_base_version, review=p.review_provenance, sources=p.sample_sources,
                      rows=model.trained_samples(), visual=len(getattr(p, "visual_examples", ())),
                      projects=len(getattr(p, "visual_projects", ())))))
'''
        for base, version, visual_count, project_count in ((numeric, 5, 0, 0), (single, 6, 1, 0), (multi, 7, 0, 2)):
            with self.subTest(base=version):
                plan = package.prepare_review_provenance_preview(base, examples)
                result = subprocess.run([sys.executable, "-I", "-B", "-c", child, str(ROOT / "src" / "python")],
                                        input=plan.data, capture_output=True, check=True)
                decoded = json.loads(result.stdout)
                self.assertEqual(decoded["base"], version)
                self.assertEqual(decoded["review"], [[item.round_completed, item.ai_mode] for item in examples])
                self.assertEqual(decoded["sources"], list(sources))
                self.assertEqual(decoded["rows"], [list(row) for row in policy.trained_samples()])
                self.assertEqual((decoded["visual"], decoded["projects"]), (visual_count, project_count))

    def test_opt_in_rejects_missing_or_invalid_provenance(self):
        policy, examples = fixture()
        ids = tuple(item.example_id for item in examples[:18])
        with self.assertRaises(ValueError):
            prepare_numeric_selection(policy, examples, ids, include_review=True)
        with self.assertRaises(ValueError):
            prepare_numeric_selection(policy, examples, ids, include_review=1)
        broken = (replace(examples[0], round_completed=1),) + examples[1:]
        with self.assertRaises(ValueError):
            prepare_numeric_selection(policy, broken, ids, include_review=True)
        broken = (replace(examples[0], row=(*examples[0].row[:3], 1.0)),) + examples[1:]
        with self.assertRaises(ValueError):
            prepare_numeric_selection(policy, broken, ids, include_review=True)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
