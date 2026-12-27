"""Exercise workspace transfers and committed outcomes without a display. OpenAI-Codex_SourceCode04."""

from concurrent.futures import Future, wait
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, current_thread, main_thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from shadowplayer_worker.app import learning_import_ui as imports, locale_import
from shadowplayer_worker.workspace.learning_workspace import (
    TransferItemPlan,
    WorkspaceConflict,
    WorkspaceError,
    WorkspaceTransferPlan,
)


def _plan(count=2):
    destination = Path.cwd() / "Workspace" / "Learning"
    sources = Path.cwd() / "Sources"
    items = tuple(
        TransferItemPlan(sources / f"Example {index}.json", f"Example {index}.json", False, ())
        for index in range(count)
    )
    return WorkspaceTransferPlan(destination.parent, destination, items, count, count * 8)


@dataclass(frozen=True)
class _ReviewedPlan(WorkspaceTransferPlan):
    root_identity: tuple[int, ...]
    destination_identity: tuple[int, ...]


def _reviewed(plan: WorkspaceTransferPlan) -> _ReviewedPlan:
    return _ReviewedPlan(
        plan.root, plan.destination, plan.items, plan.total_files, plan.total_bytes,
        (1, 2), (1, 3),
    )


class _DialogDouble:
    def __init__(self, exercise, *, context_error=imports._IMPORT_CONTEXT_CHANGED):
        self.exercise = exercise
        self.context_error = context_error
        self.owner = exercise.owner
        self.closed = self.cancelled = self.approved = False
        self.phase = None

    def progress_phase(self, status, *, cancellable=False):
        self.phase = status
        self.exercise.events.append((status, cancellable))

    def review(self, plan):
        self.phase = "review"
        self.exercise.events.append(("review", plan))

    def wait(self, ready, *, current=None, interval=imports._POLL_MS):
        action = self.exercise.wait_actions.get(self.phase)
        if action is not None:
            outcome = action(self)
            if type(outcome) is bool:
                return outcome
        if self.closed or self.cancelled:
            return False
        if self.phase == "review":
            self.approved = True
        future = getattr(ready, "__self__", None)
        if isinstance(future, Future):
            if not wait((future,), timeout=3).done:
                raise AssertionError("Synthetic worker did not finish")
        for _ in range(10):
            if current is not None:
                imports._require_context(current, self.context_error)
            if ready():
                return True
            self.exercise.events.append(("yield", interval))
        raise AssertionError("Synthetic publish did not finish")

    def close(self):
        self.closed = True
        self.exercise.events.append("closed")


class _Exercise:
    def __init__(self, case):
        self.case = case
        self.plan = _plan()
        self.targets = tuple(self.plan.destination / item.name for item in self.plan.items)
        self.current_value = True
        self.events = []
        self.wait_actions = {}
        self.owner = _Owner()
        self.parent = object()

    def run(self, **overrides):
        options = dict(preflight=self.preflight, confirm_context=self.confirm, commit=self.commit,
                       on_committed=self.committed, scan=self.scan, publish=self.publish,
                       current=self.current)
        options.update(overrides)
        with patch.object(imports, "_ImportDialog", side_effect=lambda _parent: _DialogDouble(self)):
            return imports.run_import_dialog(self.parent, **options)

    def current(self):
        self.case.assertIs(current_thread(), main_thread())
        return self.current_value

    def preflight(self):
        self.case.assertIsNot(current_thread(), main_thread())
        self.case.assertTrue(current_thread().daemon)
        self.events.append("preflight")
        return self.plan

    def confirm(self, plan):
        self.case.assertIs(current_thread(), main_thread())
        self.case.assertIs(plan, self.plan)
        self.events.append("confirm")
        return True

    def commit(self, plan):
        self.case.assertIsNot(current_thread(), main_thread())
        self.case.assertFalse(current_thread().daemon)
        self.case.assertIs(plan, self.plan)
        self.events.append("commit")
        return self.targets

    def committed(self, plan, targets):
        self.case.assertIs(current_thread(), main_thread())
        self.case.assertIs(plan, self.plan)
        self.case.assertEqual(targets, self.targets)
        self.events.append("step")

    def scan(self):
        self.case.assertIsNot(current_thread(), main_thread())
        self.events.append("scan")
        return (("files", self.targets), ("folders", ()))

    def publish(self, result):
        self.case.assertIs(current_thread(), main_thread())
        self.case.assertEqual(result[0], ("files", self.targets))
        self.events.append("publish")

        def batches():
            for group, _paths in result:
                self.case.assertIs(current_thread(), main_thread())
                self.events.append(group)
                yield

        return batches()


class ImportDialogTests(unittest.TestCase):
    def setUp(self):
        localization = patch.object(imports, "text", side_effect=lambda key, *args: key.format(*args))
        localization.start()
        self.addCleanup(localization.stop)

    def test_success_commits_once_off_tk_and_publishes_bounded_batches(self):
        exercise = _Exercise(self)
        self.assertEqual(exercise.run(), exercise.targets)
        self.assertEqual(exercise.events, [
            ("Checking items to import…", True), "preflight", ("review", exercise.plan), "confirm",
            ("Copying reviewed items…", False), "commit", "step",
            ("Refreshing the workspace…", False), "scan", "publish",
            "files", ("yield", imports._BATCH_MS), "folders", ("yield", imports._BATCH_MS), "closed",
        ])
        self.assertEqual(_Exercise(self).run(), exercise.targets)

    def test_reviewed_plan_subclass_reaches_confirmation_and_commit(self):
        exercise = _Exercise(self)
        exercise.plan = _reviewed(exercise.plan)

        self.assertEqual(exercise.run(), exercise.targets)
        reviewed, = (entry[1] for entry in exercise.events if isinstance(entry, tuple) and entry[0] == "review")
        self.assertIs(reviewed, exercise.plan)
        self.assertEqual(exercise.events.count("confirm"), 1)
        self.assertEqual(exercise.events.count("commit"), 1)
        self.assertEqual(exercise.events.count("step"), 1)

    def test_preflight_rejects_non_plans_and_empty_plans_before_review(self):
        exercise = _Exercise(self)
        lookalike = SimpleNamespace(**vars(exercise.plan))
        empty = _plan(0)

        for invalid in (lookalike, empty, _reviewed(empty)):
            with self.subTest(plan=type(invalid).__name__):
                exercise = _Exercise(self)
                with self.assertRaisesRegex(WorkspaceError, "No valid items are available to import"):
                    exercise.run(preflight=lambda: invalid)
                self.assertEqual(exercise.events, [("Checking items to import…", True), "closed"])

    def test_cancelled_preflight_discards_the_result_but_retains_the_worker_slot(self):
        self.assertIs(imports.import_in_progress(), False)
        exercise = _Exercise(self)
        started, finish = Event(), Event()
        worker = []

        def preflight():
            worker.append(current_thread())
            started.set()
            if not finish.wait(3):
                raise AssertionError("Synthetic preflight was not released")
            return exercise.preflight()

        def cancel(dialog):
            self.assertTrue(started.wait(3))
            self.assertIs(imports.import_in_progress(), True)
            dialog.cancelled = True

        exercise.wait_actions["Checking items to import…"] = cancel
        try:
            self.assertIsNone(exercise.run(preflight=preflight))
            self.assertIs(imports.import_in_progress(), True)
            with self.assertRaises(imports.ImportBusy):
                _Exercise(self).run()
            self.assertIs(imports.import_in_progress(), True)
        finally:
            finish.set()
            if worker:
                worker[0].join(3)
        self.assertTrue(worker)
        self.assertFalse(worker[0].is_alive())
        self.assertIs(imports.import_in_progress(), False)
        self.assertNotIn(("review", exercise.plan), exercise.events)
        self.assertNotIn("commit", exercise.events)
        self.assertEqual(_Exercise(self).run(), exercise.targets)
        self.assertIs(imports.import_in_progress(), False)

    def test_review_cancel_and_ineligible_confirmation_never_commit(self):
        exercise = _Exercise(self)
        exercise.wait_actions["review"] = lambda dialog: setattr(dialog, "cancelled", True)
        self.assertIsNone(exercise.run())
        self.assertNotIn("confirm", exercise.events)
        self.assertNotIn("commit", exercise.events)

        for decision in (False, 1, None):
            with self.subTest(decision=decision):
                exercise = _Exercise(self)
                with self.assertRaises(WorkspaceConflict):
                    exercise.run(confirm_context=lambda _plan: decision)
                self.assertNotIn("commit", exercise.events)

        exercise = _Exercise(self)

        def change_context(plan):
            self.assertTrue(exercise.confirm(plan))
            exercise.current_value = False
            return True

        with self.assertRaises(WorkspaceConflict):
            exercise.run(confirm_context=change_context)
        self.assertNotIn("commit", exercise.events)

    def test_worker_errors_preserve_the_original_diagnostic_and_unlock_the_slot(self):
        for phase, error in (
            ("preflight", WorkspaceConflict("Source changed")),
            ("preflight", RuntimeError("Synthetic worker failure")),
            ("commit", WorkspaceConflict("Check the destination because rollback was incomplete")),
            ("commit", FileExistsError("Destination already exists")),
        ):
            with self.subTest(phase=phase, error=error):
                exercise = _Exercise(self)

                def fail(*_args):
                    raise error

                with self.assertRaises(type(error)) as caught:
                    exercise.run(**{phase: fail})
                self.assertIs(caught.exception, error)
                self.assertNotIn("step", exercise.events)
                self.assertNotIn("scan", exercise.events)
        retry = _Exercise(self)
        self.assertEqual(retry.run(), retry.targets)

    def test_interrupted_dialog_pumps_owner_until_pending_commit_finishes(self):
        # OpenAI-Codex_SourceCode02: Only a dispatched owner event releases the worker.
        for interruption in ("destroy", "wait error", "early return", "root shutdown"):
            with self.subTest(interruption=interruption):
                exercise = _Exercise(self)
                started, release = Event(), Event()
                heartbeat_events = []

                def delayed_commit(plan):
                    started.set()
                    if not release.wait(3):
                        raise AssertionError("Synthetic commit was not released by the owner")
                    return exercise.commit(plan)

                def heartbeat():
                    self.assertIs(current_thread(), main_thread())
                    self.assertIs(imports.import_in_progress(), True)
                    self.assertNotIn("commit", exercise.events)
                    self.assertNotIn("step", exercise.events)
                    with self.assertRaises(imports.ImportBusy):
                        _Exercise(self).run()
                    heartbeat_events.append(True)
                    if interruption == "root shutdown":
                        exercise.owner.live = False
                    release.set()

                def interrupt_wait(dialog):
                    self.assertTrue(started.wait(3))
                    exercise.owner.after(0, heartbeat)
                    if interruption == "destroy":
                        dialog.closed = True
                    if interruption == "wait error":
                        raise imports.tk.TclError("Synthetic Tk wait failure")
                    return interruption == "early return"

                exercise.wait_actions["Copying reviewed items…"] = interrupt_wait
                try:
                    with self.assertRaises(imports.ImportCommittedWarning) as caught:
                        exercise.run(commit=delayed_commit)
                finally:
                    release.set()
                self.assertEqual(heartbeat_events, [True])
                self.assertEqual(caught.exception.targets, exercise.targets)
                self.assertIn("copies are saved", str(caught.exception))
                self.assertEqual(exercise.events.count("commit"), 1)
                self.assertEqual(exercise.events.count("step"), 1)
                self.assertNotIn("scan", exercise.events)
                self.assertNotIn("publish", exercise.events)
                self.assertFalse(exercise.owner.timers)
                self.assertIs(imports.import_in_progress(), False)
                self.assertEqual(_Exercise(self).run(), exercise.targets)

    def test_failed_commit_after_tk_closes_preserves_the_worker_error(self):
        exercise = _Exercise(self)
        failure = WorkspaceConflict("Synthetic rollback incomplete")
        def close_root(dialog):
            dialog.closed = True
            exercise.owner.live = False

        exercise.wait_actions["Copying reviewed items…"] = close_root

        def commit(_plan):
            raise failure

        with self.assertRaises(WorkspaceConflict) as caught:
            exercise.run(commit=commit)
        self.assertIs(caught.exception, failure)
        self.assertNotIn("step", exercise.events)
        self.assertNotIn("scan", exercise.events)
        self.assertFalse(exercise.owner.delays)
        self.assertIs(imports.import_in_progress(), False)

    def test_thread_start_failure_is_safe_and_leaves_the_slot_available(self):
        original_start = imports.Thread.start
        for phase, failing_start in (("preflight", 1), ("commit", 2), ("scan", 3)):
            with self.subTest(phase=phase):
                exercise = _Exercise(self)
                starts = []

                def start(worker):
                    starts.append(worker)
                    if len(starts) == failing_start:
                        raise RuntimeError("Synthetic private worker detail")
                    return original_start(worker)

                with patch.object(imports.Thread, "start", new=start):
                    if phase == "scan":
                        with self.assertRaises(imports.ImportCommittedWarning) as caught:
                            exercise.run()
                        self.assertEqual(caught.exception.targets, exercise.targets)
                        self.assertEqual(exercise.events.count("commit"), 1)
                        self.assertEqual(exercise.events.count("step"), 1)
                    else:
                        with self.assertRaises(WorkspaceError) as caught:
                            exercise.run()
                        self.assertIs(type(caught.exception), WorkspaceError)
                        self.assertEqual(str(caught.exception), "The import worker could not start.")
                        self.assertNotIn("commit", exercise.events)
                        self.assertNotIn("step", exercise.events)
                self.assertEqual(len(starts), failing_start)
                self.assertNotIn("Synthetic private worker detail", str(caught.exception))
                self.assertNotIn("scan", exercise.events)
                self.assertNotIn("publish", exercise.events)
                self.assertIs(imports.import_in_progress(), False)
                self.assertEqual(_Exercise(self).run(), exercise.targets)

    def test_context_changes_and_post_commit_errors_preserve_saved_targets(self):
        for phase in ("step", "scan", "publish", "batch", "stale"):
            with self.subTest(phase=phase):
                exercise = _Exercise(self)

                def committed(plan, targets):
                    exercise.committed(plan, targets)
                    if phase == "step":
                        raise ValueError("Synthetic history failure")
                    if phase == "stale":
                        exercise.current_value = False

                def scan():
                    result = exercise.scan()
                    if phase == "scan":
                        raise OSError("Synthetic scan failure")
                    return result

                def publish(result):
                    self.assertEqual(result[0], ("files", exercise.targets))
                    if phase == "publish":
                        raise ValueError("Synthetic publish setup failure")

                    def batches():
                        exercise.events.append("first batch")
                        exercise.current_value = False
                        yield
                        self.fail("A stale tree was published")
                    return batches()

                with self.assertRaises(imports.ImportCommittedWarning) as caught:
                    exercise.run(on_committed=committed, scan=scan, publish=publish)
                self.assertEqual(caught.exception.targets, exercise.targets)
                self.assertEqual(exercise.events.count("step"), 1)
                if phase in ("step", "stale"):
                    self.assertNotIn("scan", exercise.events)
                if phase == "batch":
                    self.assertIn("first batch", exercise.events)

    def test_invalid_commit_results_never_record_a_step_or_report_success(self):
        exercise = _Exercise(self)
        for invalid in ((), (exercise.plan.destination,), list(exercise.targets)):
            with self.subTest(result=invalid):
                with self.assertRaisesRegex(WorkspaceError, "result could not be verified"):
                    exercise.run(commit=lambda _plan: invalid)
        self.assertNotIn("step", exercise.events)
        self.assertNotIn("scan", exercise.events)

    def test_review_lists_every_item_and_the_copy_destination(self):
        plan = _plan(100)
        preview = imports._preview(plan)
        self.assertIn(f"Destination: {plan.destination}", preview)
        self.assertIn("Items: 100 · Files: 100 · Bytes: 800", preview)
        self.assertIn("Sources stay in place. Existing items will not be overwritten.", preview)
        for item in plan.items:
            self.assertIn(f"Source: {item.source}\nCopy to: {plan.destination / item.name}", preview)


# OpenAI-Codex_SourceCode04: the export runner shares Tk/worker mechanics and the import slot.
class _ExportExercise(_Exercise):
    def __init__(self, case):
        from shadowplayer_worker.workspace.learning_workspace import plan_export_entries

        super().__init__(case)
        temporary = Path(case.enterContext(TemporaryDirectory())).resolve()
        root = temporary / "game"
        root.mkdir()
        destination = temporary / "copies"
        destination.mkdir()
        source = root / "example.json"
        source.write_text('{"example":1}', encoding="utf-8")
        self.plan = plan_export_entries(root, (source,), destination)
        self.targets = self.plan.targets
        self.drafts = []

    def run(self, **overrides):
        options = dict(preflight=self.preflight, confirm_context=self.confirm, commit=self.commit,
                       on_committed=self.committed, current=self.current)
        options.update(overrides)

        def dialog(_parent, *, has_drafts):
            self.drafts.append(has_drafts)
            return _DialogDouble(self, context_error=imports._EXPORT_CONTEXT_CHANGED)

        with patch.object(imports, "_ExportDialog", side_effect=dialog):
            return imports.run_export_dialog(self.parent, **options)


class ExportDialogTests(unittest.TestCase):
    def setUp(self):
        localization = patch.object(locale_import.display_language, "_CURRENT_LANGUAGE", "en-US")
        localization.start()
        self.addCleanup(localization.stop)

    def test_approved_export_commits_once_without_import_refresh_and_requires_bool_drafts(self):
        exercise = _ExportExercise(self)
        self.assertEqual(exercise.run(has_drafts=True), exercise.targets)
        self.assertEqual(exercise.drafts, [True])
        self.assertEqual(exercise.events, [
            ("Checking items to export…", True), "preflight", ("review", exercise.plan), "confirm",
            ("Copying reviewed items…", False), "commit", "step", "closed",
        ])
        for invalid in (1, "true", None):
            with self.subTest(invalid=invalid):
                exercise = _ExportExercise(self)
                with self.assertRaises(TypeError):
                    exercise.run(has_drafts=invalid)
                self.assertEqual(exercise.events, [])
                self.assertIs(imports.import_in_progress(), False)

    def test_cancel_and_changed_context_stop_before_any_commit(self):
        for outcome in ("cancel", "refused", "stale"):
            with self.subTest(outcome=outcome):
                exercise = _ExportExercise(self)

                def confirm(plan):
                    exercise.confirm(plan)
                    if outcome == "refused":
                        return 1
                    exercise.current_value = False
                    return True

                if outcome == "cancel":
                    exercise.wait_actions["review"] = lambda dialog: setattr(dialog, "cancelled", True)
                    self.assertIsNone(exercise.run(confirm_context=confirm))
                    self.assertNotIn("confirm", exercise.events)
                else:
                    with self.assertRaisesRegex(WorkspaceConflict, "export destination or view changed"):
                        exercise.run(confirm_context=confirm)
                self.assertNotIn("commit", exercise.events)
                self.assertNotIn("step", exercise.events)
                self.assertIs(imports.import_in_progress(), False)

    def test_cancelled_export_preflight_retains_the_slot_against_both_operations(self):
        exercise = _ExportExercise(self)
        unused_import = _Exercise(self)
        started, finish = Event(), Event()
        workers = []

        def preflight():
            workers.append(current_thread())
            started.set()
            if not finish.wait(3):
                raise AssertionError("Synthetic export preflight was not released")
            return exercise.preflight()

        def cancel(dialog):
            self.assertTrue(started.wait(3))
            dialog.cancelled = True

        exercise.wait_actions["Checking items to export…"] = cancel
        try:
            self.assertIsNone(exercise.run(preflight=preflight))
            self.assertIs(imports.import_in_progress(), True)
            for operation in (unused_import.run, exercise.run):
                with self.assertRaises(imports.ImportBusy):
                    operation()
            self.assertEqual(unused_import.events, [])
            self.assertNotIn("commit", exercise.events)
            self.assertNotIn("step", exercise.events)
        finally:
            finish.set()
            if workers:
                workers[0].join(3)
        self.assertEqual(len(workers), 1)
        self.assertFalse(workers[0].is_alive())
        self.assertIs(imports.import_in_progress(), False)

    def test_export_cannot_start_during_an_import(self):
        export = _ExportExercise(self)
        importer = _Exercise(self)

        def check_lock(_dialog):
            self.assertIs(imports.import_in_progress(), True)
            with self.assertRaises(imports.ImportBusy):
                export.run()

        importer.wait_actions["review"] = check_lock
        self.assertEqual(importer.run(), importer.targets)
        self.assertEqual(export.events, [])
        self.assertIs(imports.import_in_progress(), False)

    def test_failed_writes_and_unverified_targets_never_record_a_step(self):
        from shadowplayer_worker.workspace.learning_workspace import ExportRollbackIncomplete

        for failure in (FileExistsError("Destination was occupied"),
                        ExportRollbackIncomplete(Path("private-staging"))):
            with self.subTest(failure=type(failure).__name__):
                exercise = _ExportExercise(self)

                def fail(_plan):
                    raise failure

                with self.assertRaises(type(failure)) as caught:
                    exercise.run(commit=fail)
                self.assertIs(caught.exception, failure)
                self.assertNotIn("step", exercise.events)
                self.assertIs(imports.import_in_progress(), False)

        exercise = _ExportExercise(self)
        with self.assertRaisesRegex(WorkspaceError, "export result could not be verified"):
            exercise.run(commit=lambda _plan: (exercise.plan.destination,))
        self.assertNotIn("step", exercise.events)
        self.assertIs(imports.import_in_progress(), False)

    def test_verified_commit_reports_exact_targets_on_step_failure_or_stale_context(self):
        for case in ("step error", "stale"):
            with self.subTest(case=case):
                exercise = _ExportExercise(self)

                def on_committed(plan, targets):
                    exercise.committed(plan, targets)
                    if case == "step error":
                        raise imports.ExportCommittedWarning((Path("incorrect-target"),))
                    exercise.current_value = False

                with self.assertRaises(imports.ExportCommittedWarning) as caught:
                    exercise.run(on_committed=on_committed)
                self.assertEqual(caught.exception.targets, exercise.targets)
                self.assertIn("Export copies are saved.", str(caught.exception))
                self.assertEqual(exercise.events.count("commit"), 1)
                self.assertEqual(exercise.events.count("step"), 1)
                self.assertIs(imports.import_in_progress(), False)

    def test_destroy_during_export_waits_for_the_write_and_keeps_the_only_step(self):
        exercise = _ExportExercise(self)
        started, release = Event(), Event()
        heartbeat = []

        def commit(plan):
            started.set()
            if not release.wait(3):
                raise AssertionError("Synthetic export was not released")
            return exercise.commit(plan)

        def resume():
            self.assertTrue(imports.import_in_progress())
            self.assertNotIn("step", exercise.events)
            heartbeat.append("pumped")
            release.set()

        def destroy(dialog):
            self.assertTrue(started.wait(3))
            dialog.closed = True
            exercise.owner.after(0, resume)

        exercise.wait_actions["Copying reviewed items…"] = destroy
        try:
            with self.assertRaises(imports.ExportCommittedWarning) as caught:
                exercise.run(commit=commit)
        finally:
            release.set()
        self.assertEqual(heartbeat, ["pumped"])
        self.assertEqual(caught.exception.targets, exercise.targets)
        self.assertEqual(exercise.events.count("commit"), 1)
        self.assertEqual(exercise.events.count("step"), 1)
        self.assertFalse(exercise.owner.timers)
        self.assertFalse(imports.import_in_progress())

    def test_export_review_and_commit_show_localized_disk_scope_and_keep_drafts(self):
        dialog = object.__new__(imports._ExportDialog)
        dialog._has_drafts = True
        self.assertEqual(dialog._window_name, "learning_export_dialog")
        self.assertEqual(dialog._review_key, "Review the copies before exporting.")
        cases = (
            ("en-US", "Only saved versions on disk are exported.", "This selection contains unsaved changes."),
            ("en-GB", "Only saved versions on disk are exported.", "This selection contains unsaved changes."),
            ("zh-HK", "只會匯出已儲存到磁碟的版本。", "所選項目有未儲存的變更。"),
            ("zh-TW", "只會匯出磁碟上已儲存的版本。", "所選項目含有未儲存的變更。"),
            ("zh-CN", "只会导出磁盘上已保存的版本。", "所选项目包含未保存的更改。"),
        )
        for code, disk_scope, draft_warning in cases:
            with self.subTest(code=code), patch.object(locale_import.display_language, "_CURRENT_LANGUAGE", code):
                self.assertIn(disk_scope, dialog._status_text(dialog._review_key))
                self.assertIn(draft_warning, dialog._status_text(dialog._review_key))
                self.assertIn(disk_scope, dialog._status_text("Checking items to export…"))
        dialog._has_drafts = False
        self.assertNotIn("unsaved changes", dialog._status_text(dialog._review_key))
        dialog.confirm, dialog.cancel, dialog.status, dialog.progress = Mock(), Mock(), Mock(), Mock()
        dialog.cancelled = False
        dialog.progress_phase("Copying reviewed items…")
        dialog.cancel.configure.assert_called_once_with(state="disabled")
        dialog.status.configure.assert_called_once_with(
            text="Copying reviewed items…\nOnly saved versions on disk are exported.",
        )
        self.assertEqual(dialog._cancel(), "break")
        self.assertFalse(dialog.cancelled)


class ImportLocalizationTests(unittest.TestCase):
    def test_worker_start_failure_has_a_fixed_message_in_all_five_languages(self):
        key = "The import worker could not start."
        for code, expected in (
            ("en-US", key),
            ("en-GB", key),
            ("zh-HK", "未能啟動匯入背景工作。"),
            ("zh-TW", "無法啟動匯入背景作業。"),
            ("zh-CN", "无法启动导入后台任务。"),
        ):
            with self.subTest(code=code), patch.object(locale_import.display_language, "_CURRENT_LANGUAGE", code):
                self.assertEqual(locale_import.text(key), expected)


class _Signal:
    def __init__(self, *, master, value):
        self.value = value

    def set(self, value):
        self.value = value


class _Owner:
    def __init__(self):
        self.timers = {}
        self.sequence = 0
        self.delays = []
        self.before_poll = None
        self.live = True
        self.tk = SimpleNamespace(dooneevent=self.run_one_event)

    def _root(self):
        return self

    def winfo_exists(self):
        return self.live

    def run_one_event(self, _flags):
        if not self.live:
            raise imports.tk.TclError("Synthetic Tk shutdown")
        callback = self.timers.pop(next(iter(self.timers)))
        callback()
        return 1

    def after(self, delay, callback):
        self.delays.append(delay)
        self.sequence += 1
        self.timers[self.sequence] = callback
        return self.sequence

    def after_cancel(self, token):
        self.timers.pop(token, None)

    def wait_variable(self, signal):
        if self.before_poll is not None:
            self.before_poll()
        for _ in range(10):
            if signal.value:
                return
            callback = self.timers.pop(next(iter(self.timers)))
            callback()
        raise AssertionError("Synthetic Tk wait did not finish")


class TkWaitTests(unittest.TestCase):
    def setUp(self):
        self.owner = _Owner()
        self.dialog = object.__new__(imports._ImportDialog)
        self.dialog.owner = self.owner
        self.dialog.window = object()
        self.dialog.closed = self.dialog.cancelled = self.dialog.approved = False
        self.dialog.can_cancel = True
        self.dialog._signal = None
        boolean_var = patch.object(imports.tk, "BooleanVar", _Signal)
        boolean_var.start()
        self.addCleanup(boolean_var.stop)

    def test_batches_are_scheduled_and_errors_leave_no_pending_callback(self):
        results = iter((False, False, True))
        self.assertTrue(self.dialog.wait(lambda: next(results), interval=imports._BATCH_MS))
        self.assertEqual(self.owner.delays, [0, imports._BATCH_MS, imports._BATCH_MS])
        self.assertFalse(self.owner.timers)
        failure = RuntimeError("Synthetic batch failure")

        def fail():
            raise failure

        with self.assertRaises(RuntimeError) as caught:
            self.dialog.wait(fail)
        self.assertIs(caught.exception, failure)
        self.assertFalse(self.owner.timers)
        self.assertIsNone(self.dialog._signal)

    def test_two_approvals_between_polls_complete_the_review_once(self):
        # OpenAI-Codex_SourceCode02: Queue the button event after the first readiness poll.
        readiness = []
        context_checks = []

        def ready():
            readiness.append(self.dialog.approved)
            return self.dialog.approved

        def current():
            context_checks.append(self.dialog.approved)
            return True

        def click():
            self.assertEqual(readiness, [False])
            self.dialog._approve()
            self.dialog._approve()

        self.owner.before_poll = lambda: self.owner.after(0, click)
        self.assertTrue(self.dialog.wait(ready, current=current))
        self.assertEqual(readiness, [False, True])
        self.assertEqual(context_checks, [False, True])
        self.assertFalse(self.owner.timers)
        self.assertIsNone(self.dialog._signal)

    def test_cancel_or_destroy_between_approval_and_poll_still_stops_immediately(self):
        for close in (False, True):
            with self.subTest(close=close):
                self.dialog.closed = self.dialog.cancelled = self.dialog.approved = False
                readiness = []

                def ready():
                    readiness.append(self.dialog.approved)
                    return self.dialog.approved

                def click_then_stop():
                    self.assertEqual(readiness, [False])
                    self.dialog._approve()
                    if close:
                        self.dialog._on_destroy(SimpleNamespace(widget=self.dialog.window))
                    else:
                        self.assertEqual(self.dialog._cancel(), "break")

                self.owner.before_poll = lambda: self.owner.after(0, click_then_stop)
                self.assertFalse(self.dialog.wait(ready))
                self.assertEqual(readiness, [False])
                self.assertIs(self.dialog.closed, close)
                self.assertIs(self.dialog.cancelled, not close)
                self.assertFalse(self.owner.timers)
                self.assertIsNone(self.dialog._signal)

    def test_context_expiring_after_approval_is_rechecked_before_completion(self):
        readiness = []
        context_checks = []
        current_value = True

        def ready():
            readiness.append(self.dialog.approved)
            return self.dialog.approved

        def current():
            context_checks.append(current_value)
            return current_value

        def click_then_expire():
            nonlocal current_value
            self.assertEqual(readiness, [False])
            self.dialog._approve()
            current_value = False

        self.owner.before_poll = lambda: self.owner.after(0, click_then_expire)
        with self.assertRaises(WorkspaceConflict):
            self.dialog.wait(ready, current=current)
        self.assertEqual(readiness, [False])
        self.assertEqual(context_checks, [True, False])
        self.assertFalse(self.owner.timers)
        self.assertIsNone(self.dialog._signal)

    def test_stray_approval_does_not_end_a_pending_worker_wait(self):
        pending = Future()
        polls = []

        def ready():
            polls.append(pending.done())
            return pending.done()

        def click():
            self.assertEqual(polls, [False])
            self.dialog._approve()
            self.owner.after(0, lambda: pending.set_result("finished"))

        self.owner.before_poll = lambda: self.owner.after(0, click)
        self.assertTrue(self.dialog.wait(ready))
        self.assertEqual(polls, [False, False, True])
        self.assertEqual(pending.result(), "finished")
        self.assertFalse(self.owner.timers)
        self.assertIsNone(self.dialog._signal)

    def test_escape_and_destroy_stop_waits_but_esc_cannot_cancel_a_commit(self):
        self.dialog.can_cancel = False
        self.owner.before_poll = self.dialog._cancel
        self.assertTrue(self.dialog.wait(lambda: True))
        self.assertFalse(self.dialog.cancelled)

        self.dialog.can_cancel = True
        self.assertFalse(self.dialog.wait(lambda: self.fail("Cancelled work was polled")))
        self.assertFalse(self.owner.timers)
        self.dialog.cancelled = False

        self.owner.before_poll = lambda: self.dialog._on_destroy(SimpleNamespace(widget=object()))
        self.assertTrue(self.dialog.wait(lambda: True))
        self.owner.before_poll = lambda: self.dialog._on_destroy(SimpleNamespace(widget=self.dialog.window))
        self.assertFalse(self.dialog.wait(lambda: self.fail("Closed dialog was polled")))
        self.assertTrue(self.dialog.closed)
        self.assertFalse(self.owner.timers)


if __name__ == "__main__":
    unittest.main()
