"""Offline workspace ZIP review coverage. OpenAI-Codex_SourceCode04."""

import ast
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile


sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import display_language, learning_close, learning_read_ui, scope_preview
from shadowplayer_worker.app.learning_workspace_ui import LearningWorkspacePanel
from shadowplayer_worker.app.visual_close import VisualSaveHistory
from shadowplayer_worker.learning import learning_package as package
from shadowplayer_worker.learning.learning_review import examples_from_rows
from shadowplayer_worker.teaching.visual_teaching import VisualExample, VisualFeature
from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingProject
from shadowplayer_worker.teaching.visual_teaching_session import group_visual_examples


def _visual_example(label, region):
    feature = VisualFeature((100,) * 384, (60, 60) * 24, 1000, 100, 20)
    return VisualExample(1, feature, 1, label, 0, 1, None, region, "no_action")


class WorkspaceZipVersionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Execute the production callbacks without starting the native desktop app.
        source = Path(scope_preview.__file__)
        main = next(node for node in ast.parse(source.read_text(encoding="utf-8")).body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        functions = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        names = (
            "guard_learning_change", "guard_learning_zip_load", "read_selected_learning_zip",
            "prepare_learning_file_dialog", "_prepare_visual_import",
            "_prepare_visual_project_import", "review_examples_for_candidate",
            "current_learning_fingerprint", "remember_installed_visual_projects",
            "replace_learning_model", "apply_learning_candidate", "load_model",
        )
        cls.callbacks = compile(ast.Module(body=[functions[name] for name in names], type_ignores=[]),
                                str(source), "exec")
        panel = next(node.value for node in main.body if isinstance(node, ast.Assign)
                     and isinstance(node.value, ast.Call)
                     and isinstance(node.value.func, ast.Name)
                     and node.value.func.id == "LearningWorkspacePanel")
        cls.workspace_loader = compile(ast.Expression(panel.args[6]), str(source), "eval")

    def _write_fixtures(self, root):
        discrete, continuous = package.PlayStyle(), package.PlayStyle()
        for index in range(12):
            direction = -1 if index < 6 else 1
            discrete.record(index / 16, 50 * direction, 5, direction)
            continuous.record(index / 16, 50 * direction, 5, 0.5 * direction)
        self.assertTrue(discrete.train())
        self.assertTrue(continuous.train())
        quality = {
            "schema": "shadowplayer-teach-quality/1",
            "observations": 12,
            "direction_labels": 12,
            "merged_short_press_intervals": 0,
            "merged_short_press_extra_taps": 0,
            "ambiguous_skipped_intervals": 0,
        }
        paths = {version: root / f"workspace-v{version}.zip" for version in range(1, 9)}
        package.save_package(discrete, paths[1])
        package.save_package(discrete, paths[2], quality)
        package.save_package(continuous, paths[3])

        menu = (_visual_example("Menu", (0.1, 0.2, 0.3, 0.4)),)
        track = (_visual_example("Track", (0.6, 0.2, 0.8, 0.4)),)
        sources = ("manual_keyboard",) * 12
        scope = dict(source_category="manual_keyboard", consent_scope="this_local_export_only")
        v7 = package.prepare_multi_visual_bundle_preview(
            discrete, **scope, sample_sources=sources, visual_projects=(menu, track),
        )
        review_rows = examples_from_rows(discrete.trained_samples(), sources)
        review_rows = (replace(review_rows[0], round_completed=True), *review_rows[1:])
        plans = (
            package.prepare_package_preview(discrete, **scope),
            package.prepare_package_preview(discrete, **scope, sample_sources=sources),
            package.prepare_learning_bundle_preview(discrete, **scope, sample_sources=sources, visual_examples=menu),
            v7,
            package.prepare_review_provenance_preview(v7, review_rows),
        )
        for version, plan in enumerate(plans, start=4):
            package.save_package_preview(plan, paths[version])
        return paths, discrete.trained_samples(), continuous.trained_samples()

    def test_open_selected_reviews_the_exact_v1_to_v8_archive_before_installing(self):
        with TemporaryDirectory() as directory, patch.object(display_language, "current", return_value="en-US"):
            root = Path(directory).resolve()
            paths, discrete_rows, continuous_rows = self._write_fixtures(root)
            for version, path in paths.items():
                with self.subTest(version=version):
                    self._check_workspace_open(root, path, version,
                                               continuous_rows if version == 3 else discrete_rows)

    def test_rejected_and_failed_workspace_zip_loads_keep_the_old_export_baseline(self):
        with TemporaryDirectory() as directory, patch.object(display_language, "current", return_value="en-US"):
            root = Path(directory).resolve()
            paths, discrete_rows, _continuous_rows = self._write_fixtures(root)
            for failure in ("stale", "install"):
                with self.subTest(failure=failure):
                    self._check_workspace_open(root, paths[8], 8, discrete_rows, failure=failure)

    def _check_workspace_open(self, root, path, version, expected_rows, *, failure=None):
        original = path.read_bytes()
        digest = sha256(original).hexdigest()
        with ZipFile(BytesIO(original)) as archive:
            members = {item.filename: archive.read(item) for item in archive.infolist()}
        initial_learning_state = (object(), (object(),))
        learning_state = initial_learning_state
        previous_model = package.PlayStyle()
        for timestamp, dx, dy, action in expected_rows:
            previous_model.record(timestamp, dx, dy + 1, action)
        self.assertTrue(previous_model.train())
        saved_examples = examples_from_rows(previous_model.recorded_samples(), "manual_pointer")
        current_examples = (replace(saved_examples[0], round_completed=True), *saved_examples[1:])
        previous_saved = learning_close.learning_fingerprint(
            previous_model, saved_examples, None,
            snapshot_rows=scope_preview.learning_model_row_snapshot, digest=scope_preview.typed_export_state_digest,
        )
        history = learning_close.LearningSaveHistory()
        history.observe_load(previous_saved)
        visual_history = VisualSaveHistory()
        saved_visual = VisualTeachingProject()
        unsaved_visual = VisualTeachingProject()
        # Both existing projects match the Menu dataset in the imported visual ZIPs.
        menu_rows = (_visual_example("Menu", (0.1, 0.2, 0.3, 0.4)),)
        saved_visual.replace_examples(menu_rows)
        unsaved_visual.replace_examples(menu_rows)
        visual_projects = {"Visual project 1": saved_visual, "Visual project 2": unsaved_visual}
        old_visual_entries = tuple(visual_projects.items())
        old_visual_projects = tuple(visual_projects.values())
        self.assertTrue(visual_history.remember((saved_visual,), (saved_visual.examples,)))
        old_visual_state = visual_history.snapshot(old_visual_projects)
        self.assertEqual((old_visual_state.unsaved_projects, old_visual_state.unsaved_examples), (1, 1))
        reviewed_visual_groups = None
        strategy = Mock()
        strategy.get.return_value = "PlayStyle"
        consent = Mock()
        consent.get.return_value = True
        recorder = SimpleNamespace(state="recording")
        root_widget = Mock()
        root_widget.winfo_exists.return_value = True
        root_widget.focus_displayof.return_value.winfo_toplevel.return_value = root_widget
        root_widget.grab_current.return_value = None
        env = dict(vars(scope_preview), root=root_widget, tk=object(), ttk=object(),
                   status=SimpleNamespace(set=Mock()), imitation_strategy=strategy,
                   visual_project=SimpleNamespace(recorder=recorder), visual_teach_consent=consent,
                   visual_projects=visual_projects, visual_save_history=visual_history,
                   comparison_busy=False, ai_review_busy=False, teach_round_busy=False,
                   preview_running=True, learning_change_busy=[False], learning_zip_load_active=[False],
                   stop_active_teach_supplement=Mock(return_value=True), invalidate_comparison_view=Mock(),
                   learning_replacement_snapshot=lambda: learning_state, current_configured_secrets=lambda: (),
                   model=previous_model, review_examples=current_examples, temporal_policy=None,
                   learning_fingerprint=learning_close.learning_fingerprint, learning_save_history=history,
                   unverifiable_learning_fingerprint=object(), refresh_committed_learning_state=Mock(return_value=True),
                   record_recent_project=Mock(), update_ai_buttons=Mock(),
                   SOURCE_CATEGORIES=package.SOURCE_CATEGORIES, examples_from_rows=examples_from_rows,
                   group_visual_examples=group_visual_examples, VisualTeachingProject=VisualTeachingProject,
                   filedialog=SimpleNamespace(askopenfilename=Mock(side_effect=AssertionError("Unexpected chooser"))),
                   start_monitoring=Mock(side_effect=AssertionError("Unexpected capture")))
        decisions = iter((False, True))

        def assert_old_visual_baseline():
            self.assertIs(env["visual_projects"], visual_projects)
            self.assertEqual(tuple(visual_projects.items()), old_visual_entries)
            self.assertEqual(visual_history.snapshot(old_visual_projects), old_visual_state)

        def install_learning_state(_base, *, replacement_model, replacement_temporal, replacement_examples,
                                   source, category, projects, clear_scope):
            assert_old_visual_baseline()
            self.assertEqual(tuple(project.examples for project in projects), reviewed_visual_groups)
            if failure == "install":
                raise OSError("Synthetic controller rejected replacement")
            env.update(model=replacement_model, temporal_policy=replacement_temporal,
                       review_examples=replacement_examples, model_source=source, model_source_category=category)
            for project in projects:
                visual_projects[f"Visual project {len(visual_projects) + 1}"] = project
            before_acknowledgement = visual_history.snapshot(projects)
            self.assertEqual(before_acknowledgement.unsaved_projects, len(projects))
            self.assertEqual(before_acknowledgement.unsaved_examples,
                             sum(len(rows) for rows in reviewed_visual_groups))

        def assert_old_baseline():
            assert_old_visual_baseline()
            self.assertIs(env["model"], previous_model)
            self.assertEqual(env["review_examples"], current_examples)
            self.assertIsNone(env["temporal_policy"])
            strategy.set.assert_not_called()
            self.assertEqual(history.missing(env["current_learning_fingerprint"]()), ("review",))
            self.assertEqual(history.missing(previous_saved), ())

        def review(tk, ttk, parent, title, summary, *, hash_details, current=None):
            nonlocal learning_state

            self.assertEqual((tk, ttk, parent), (env["tk"], env["ttk"], env["root"]))
            self.assertIsNotNone(current)
            parent.grab_current.return_value = object()
            try:
                self.assertIs(current(), True)
            finally:
                parent.grab_current.return_value = None
            self.assertTrue(env["learning_zip_load_active"][0])
            self.assertFalse(env["preview_running"])
            self.assertFalse(consent.get())
            env["install_prepared_learning_state"].assert_not_called()
            env["record_recent_project"].assert_not_called()
            assert_old_baseline()
            self.assertIn(path.name, summary)
            self.assertIn(f"ZIP format: v{version} · {len(original):,} bytes", summary)
            self.assertIn("will not switch it", summary)
            self.assertIn("Loading does not restore capture, input or AI permission", summary)
            self.assertNotIn(digest, summary)
            if version < 6:
                self.assertEqual(title, "Replace local learning data")
                self.assertIn("PlayStyle: 12 sample(s).", summary)
            else:
                self.assertEqual(title, f"Review validated v{version} learning bundle")
                self.assertIn("PlayStyle: 12 row(s).", summary)
                visual_summary = ("Visual teaching: 1 reviewed example(s) across 1 region group(s)."
                                  if version == 6 else "Visual projects: 2 independent project(s) · 2 reviewed row(s).")
                self.assertIn(visual_summary, summary)
            if version == 8:
                self.assertIn("Review validated v8 from v7. 1 completed, 0 interrupted", summary)
            hashes = hash_details.splitlines()
            self.assertEqual(hashes[0], f"Archive: {len(original):,} bytes · SHA-256 {digest}")
            self.assertCountEqual(hashes[1:], [
                f"{name}: {len(data):,} bytes · SHA-256 {sha256(data).hexdigest()}"
                for name, data in members.items()
            ])
            decision = next(decisions)
            if decision and failure == "stale":
                # The preview remains eligible while the visual project state changes.
                self.assertIs(current(), True)
                learning_state = (initial_learning_state[0], (object(),))
            return decision

        def stop_teaching(_message):
            consent.get.return_value = False
            recorder.state = "stopped"

        def read_responsively(parent, reader, *paths, current):
            nonlocal reviewed_visual_groups

            self.assertIs(parent, env["root"])
            self.assertIs(reader, env["_load_local_learning_review"])
            self.assertEqual(paths, (path,))
            self.assertIs(current(), True)
            assert_old_visual_baseline()
            result = reader(*paths)
            reviewed_visual_groups = scope_preview.visual_bundle_project_groups(result.project)
            self.assertIs(current(), True)
            assert_old_visual_baseline()
            return result

        env.update(install_prepared_learning_state=Mock(side_effect=install_learning_state),
                   confirm_scrolled_preview=Mock(side_effect=review),
                   learning_zip_context_guard=Mock(return_value=lambda: env["learning_zip_load_active"][0]),
                   read_zip_responsively=Mock(side_effect=read_responsively),
                   ZipReadBusy=learning_read_ui.ZipReadBusy,
                   ZipReadCancelled=learning_read_ui.ZipReadCancelled,
                   ZipReadFailed=learning_read_ui.ZipReadFailed,
                   stop_visual_teaching=Mock(side_effect=stop_teaching),
                   pause_monitoring=Mock(side_effect=lambda: env.update(preview_running=False)),
                   _load_local_learning_review=Mock(wraps=scope_preview._load_local_learning_review))
        exec(self.callbacks, env)
        panel = object.__new__(LearningWorkspacePanel)
        panel.selection_mode_var = Mock()
        panel.selection_mode_var.get.return_value = False
        panel.tree = SimpleNamespace(selection=lambda: ("archive",))
        panel.path_by_iid = {"archive": (root, path, False)}
        panel.on_load_package = eval(self.workspace_loader, env)
        panel._set_status = Mock()

        panel.open_selected()
        env["confirm_scrolled_preview"].assert_called_once()
        env["read_zip_responsively"].assert_called_once()
        env["_load_local_learning_review"].assert_called_once_with(path)
        self.assertFalse(env["learning_zip_load_active"][0])
        env["status"].set.assert_called_with("Learning ZIP load cancelled. The current learning data was kept.")
        env["install_prepared_learning_state"].assert_not_called()
        env["record_recent_project"].assert_not_called()
        assert_old_baseline()
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest)

        panel.open_selected()
        self.assertEqual(env["confirm_scrolled_preview"].call_count, 2)
        self.assertEqual(env["read_zip_responsively"].call_count, 2)
        self.assertEqual(env["_load_local_learning_review"].call_count, 2)
        self.assertFalse(env["learning_zip_load_active"][0])
        if failure is not None:
            if failure == "stale":
                env["install_prepared_learning_state"].assert_not_called()
                env["status"].set.assert_called_with("The learning data changed during review. Open the ZIP again.")
            else:
                env["install_prepared_learning_state"].assert_called_once()
                env["status"].set.assert_called_with(
                    "The learning package was not installed. Synthetic controller rejected replacement"
                )
            env["refresh_committed_learning_state"].assert_not_called()
            env["record_recent_project"].assert_not_called()
            env["start_monitoring"].assert_not_called()
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest)
            assert_old_baseline()
            return
        env["install_prepared_learning_state"].assert_called_once()
        base, = env["install_prepared_learning_state"].call_args.args
        self.assertIs(base, initial_learning_state)
        installed = env["install_prepared_learning_state"].call_args.kwargs
        self.assertEqual(installed["replacement_model"].trained_samples(), expected_rows)
        self.assertIs(installed["clear_scope"], True)
        projects = installed["projects"]
        self.assertEqual(tuple(project.examples[0].confirmed_label for project in projects),
                         () if version < 6 else ("Menu",) if version == 6 else ("Menu", "Track"))
        self.assertTrue(all(project.region_selection is None for project in projects))
        self.assertEqual(tuple(project.examples for project in projects), reviewed_visual_groups)
        self.assertEqual(tuple(visual_projects.values()), old_visual_projects + projects)
        self.assertEqual(visual_history.snapshot(old_visual_projects), old_visual_state)
        imported_visual_state = visual_history.snapshot(projects)
        self.assertEqual((imported_visual_state.unsaved_projects, imported_visual_state.unsaved_examples), (0, 0))
        full_visual_state = visual_history.snapshot(tuple(visual_projects.values()))
        self.assertEqual((full_visual_state.unsaved_projects, full_visual_state.unsaved_examples), (1, 1))
        if version == 8:
            self.assertIs(installed["replacement_examples"][0].round_completed, True)
        self.assertIs(env["model"], installed["replacement_model"])
        active_fingerprint = env["current_learning_fingerprint"]()
        self.assertIsInstance(active_fingerprint, learning_close.LearningFingerprint)
        self.assertEqual(active_fingerprint.count, len(expected_rows))
        self.assertIs(active_fingerprint.ready, True)
        self.assertEqual(active_fingerprint.review is not None, version == 8)
        self.assertEqual(history.missing(active_fingerprint), ())
        self.assertEqual(history.missing(previous_saved), ("samples",))
        env["record_recent_project"].assert_called_once_with(path, 12, reviewed_import=True)
        strategy.set.assert_not_called()
        env["start_monitoring"].assert_not_called()
        env["pause_monitoring"].assert_called_once_with()
        env["stop_visual_teaching"].assert_called_once()
        panel._set_status.assert_not_called()
        self.assertFalse(env["learning_change_busy"][0])
        self.assertEqual(sha256(path.read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
