"""Exercise source imitation through the current app callbacks. OpenAI-Codex."""
# OpenAI-Codex_SourceCode02

from __future__ import annotations

import ast
import hashlib
import json
import math
import sys
import tkinter as tk
import threading
import time
import unittest
from dataclasses import fields, is_dataclass
from pathlib import Path
from queue import Empty, Queue
from textwrap import indent
from types import SimpleNamespace
from unittest.mock import Mock, call, patch


SOURCE_ROOT = Path(__file__).resolve().parents[3]
PYTHON_ROOT = SOURCE_ROOT / "src" / "python"
sys.path.insert(0, str(PYTHON_ROOT))

from shadowplayer_worker.app.desktop_shell import DesktopShell  # noqa: E402
from shadowplayer_worker.app.scope_preview import AnalysisSession  # noqa: E402
from shadowplayer_worker.app.learning_comparison_ui import (  # noqa: E402
    HUMAN_SOURCE_CATEGORIES,
    build_comparison_dataset,
    format_comparison_report,
)
from shadowplayer_worker.app.source_imitation_ui import (  # noqa: E402
    SOURCE_LABELS,
    SourceImitationSession,
    format_source_policy_preview,
    make_source_policy_binding,
    prepare_source_policy_preview,
    source_policy_status_text,
)
from shadowplayer_worker.learning.learning_review import ReviewedExample  # noqa: E402
from shadowplayer_worker.learning.learning_comparison import compare_learning_data  # noqa: E402
from shadowplayer_worker.learning.play_style import PlayStyle  # noqa: E402
from shadowplayer_worker.learning.source_imitation import SourceImitationPolicy  # noqa: E402
from shadowplayer_worker.learning.temporal_imitation import TemporalImitation  # noqa: E402
from shadowplayer_worker.practice.visual_play import (  # noqa: E402
    EmbeddedPlayController,
    embedded_learning_links,
    imitation_policy_description,
)
from shadowplayer_worker.perception.numeric_selection import (  # noqa: E402
    comparison_holdout_for_selection,
    make_comparison_holdout_from_dataset,
)


_CALLBACKS = (
    "compare_selected_examples",
    "start_comparison_with_holdout",
    "start_comparison_worker",
    "poll_comparison_result",
    "selected_imitation_policy",
    "set_source_policy_report",
    "source_policy_binding_is_current",
    "update_source_policy_controls",
    "source_policy_category_value",
    "retire_source_policy_request",
    "schedule_source_policy_poll",
    "poll_source_policy_result",
    "start_source_policy_preview",
    "cancel_source_policy_preview",
    "clear_source_policy",
    "source_policy_round_stopped",
    "activate_source_policy",
    "source_policy_category_changed",
    # OpenAI-Codex_SourceCode05: preserve Monitor exit cancellation.
    "cancel_signal_analysis",
    "show_page",
    "open_learning_workspace_from",
    "navigate_from_training_guide",
    # OpenAI-Codex_SourceCode04: exercise the effective guide callback.
    "follow_training_guide",
)


def _read_scope_callbacks(namespace):
    source = PYTHON_ROOT / "shadowplayer_worker" / "app" / "scope_preview.py"
    parsed = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    main = next(node for node in parsed.body
                if isinstance(node, ast.FunctionDef) and node.name == "main")
    definitions = {
        node.name: node for node in ast.walk(main)
        if isinstance(node, ast.FunctionDef)
    }
    nodes = [definitions[name] for name in _CALLBACKS]
    cells = sorted({name for node in nodes for child in ast.walk(node)
                    if isinstance(child, ast.Nonlocal) for name in child.names})
    lines = ["def _make_callbacks(state):"]
    lines.extend(f"    {name} = state.get({name!r})" for name in cells)
    for node in nodes:
        lines.extend(indent(ast.unparse(node), "    ").splitlines())
    lines.append("    def _snapshot():")
    lines.append("        return {name: value for name, value in ((")
    lines.extend(f"            ({name!r}, {name})," for name in cells)
    lines.append("        ))}")
    lines.append("    def _set_cells(updates):")
    if cells:
        lines.append("        nonlocal " + ", ".join(cells))
    for name in cells:
        lines.append(f"        if {name!r} in updates:")
        lines.append(f"            {name} = updates[{name!r}]")
    lines.append("    return {name: locals()[name] for name in ()}, _snapshot, _set_cells")
    # Function locals are not available through locals() in a returned mapping.
    lines[-1] = "    return {" + ", ".join(
        f"{name!r}: {name}" for name in _CALLBACKS
    ) + "}, _snapshot, _set_cells"
    exec(compile("\n".join(lines), str(source), "exec"), namespace)
    return namespace["_make_callbacks"]


def _scope_helpers(namespace):
    source = PYTHON_ROOT / "shadowplayer_worker" / "app" / "scope_preview.py"
    parsed = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    names = {
        "learning_model_row_snapshot",
        "typed_export_state_digest",
        "learning_export_rows_align",
        "ControllerPolicyRollbackError",
        "disable_inconsistent_controller",
        "restore_controller_policy",
        "restore_controller_policies_individually",
        "rollback_owned_controller_policies",
        "controller_policy_matches",
        "replace_controller_policies_transactionally",
    }
    selected = [node for node in parsed.body
                if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name in names]
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(source), "exec"), namespace)


def _make_visual_play_host(policy, mode, quality_changed):
    source = PYTHON_ROOT / "shadowplayer_worker" / "practice" / "visual_play.py"
    parsed = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    main = next(node for node in parsed.body
                if isinstance(node, ast.FunctionDef) and node.name == "main")
    definitions = {
        node.name: node for node in ast.walk(main)
        if isinstance(node, ast.FunctionDef)
    }
    nested = [definitions["publish_quality"], definitions["replace_policy"]]
    lines = [
        "def _make_visual_play_host(policy, embedded_mode, quality_changed):",
        "    supplement_round = None",
        "    quality_status = _Value(None)",
        "    scores = []",
        "    results = _Value(\"old result\")",
        "    stop_calls = []",
        "    refresh_calls = []",
        "    def stop(reason):",
        "        stop_calls.append(reason)",
        "        return True",
        "    def refresh_embedded_start_button():",
        "        refresh_calls.append(True)",
    ]
    for node in nested:
        lines.extend(indent(ast.unparse(node), "    ").splitlines())
    lines.extend((
        "    def get_policy():",
        "        return policy",
        "    return {",
        "        'replace_policy': replace_policy,",
        "        'publish_quality': publish_quality,",
        "        'get_policy': get_policy,",
        "        'quality_status': quality_status,",
        "        'stop_calls': stop_calls,",
        "        'refresh_calls': refresh_calls,",
        "        'results': results,",
        "    }",
    ))
    namespace = {
        "_Value": _Value,
        "format_teach_sampling_status": lambda *values: f"sampling: {values}",
        "format_quality_summary": lambda value: f"quality: {value}",
    }
    exec(compile("\n".join(lines), str(source), "exec"), namespace)
    return namespace["_make_visual_play_host"](policy, mode, quality_changed)


class _Value:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _Button:
    def __init__(self):
        self.options = {}

    def configure(self, **options):
        self.options.update(options)


class _Text:
    def __init__(self):
        self.value = ""
        self.options = {}
        self.fail_insert = False

    def configure(self, **options):
        self.options.update(options)

    def delete(self, *_args):
        self.value = ""

    def insert(self, _index, value):
        if self.fail_insert:
            raise RuntimeError("synthetic report display failure")
        self.value += value


# OpenAI-Codex_SourceCode03
class _NavigationButton:
    def __init__(self, *, selected):
        self._style = "SelectedNav.TButton" if selected else "TButton"
        self.configure = Mock(side_effect=self._configure)
        self.focus_set = Mock()

    def cget(self, option):
        if option != "style":
            raise KeyError(option)
        return self._style

    def _configure(self, *, style):
        self._style = style


class _Root:
    def __init__(self):
        self.callbacks = []
        self.serial = 0
        self.fail_next_after = False

    def after(self, _delay, callback):
        if self.fail_next_after:
            self.fail_next_after = False
            raise RuntimeError("synthetic scheduler failure")
        self.serial += 1
        callback_id = f"after-{self.serial}"
        self.callbacks.append((callback_id, callback))
        return callback_id

    def after_cancel(self, callback_id):
        self.callbacks = [(token, callback) for token, callback in self.callbacks
                          if token != callback_id]


class _Controller:
    def __init__(self, policy):
        self.policy = policy
        self.host_policy = policy
        self.round_stopped = None
        self.start_calls = 0
        self.stop_calls = 0
        self._policy_transaction_failed = False
        self.reject_next_replacement = False

    def _get_policy(self):
        return self.host_policy

    def stop(self, reason):
        self.stop_calls += 1
        if callable(self.round_stopped):
            self.round_stopped(reason)
        return True

    def replace_policy_transactionally(self, candidate):
        self.policy = candidate
        self.host_policy = candidate
        if self.reject_next_replacement:
            self.reject_next_replacement = False
            return False
        return True


def _examples_and_model():
    examples = []
    model = PlayStyle()
    sequence = []
    for source, count in (("manual_keyboard", 14), ("manual_pointer", 14)):
        for index in range(count):
            timestamp = len(sequence) / 10
            dx = -220.0 + len(sequence) * 12.0
            dy = 20.0 + (len(sequence) % 6) * 11.0
            action = (-1 if index % 2 == 0 else 1) if source == "manual_keyboard" else (
                0.0 if index == 0 else -0.5 if index % 2 == 0 else 0.5
            )
            row = (timestamp, dx, dy, action)
            example_id = f"sample-{len(sequence) + 1:04d}"
            examples.append(ReviewedExample(
                example_id, row, source, round_completed=True,
            ))
            model.record(*row)
            sequence.append(row)
    if not model.train():
        raise AssertionError("Synthetic PlayStyle fixture did not train")
    return tuple(examples), model


def _make_context(*, selected_ids=("sample-0001",), current_page="learning_data",
                  page_names=("home", "imitate", "learning_data")):
    examples, model = _examples_and_model()
    root = _Root()
    results = Queue(maxsize=1)
    source_results = Queue(maxsize=1)
    session = SourceImitationSession()
    messages = []
    reports = _Text()
    status = _Value("")
    selection_hint = _Value("")
    buttons = [_Button() for _ in range(4)]
    category = _Value(SOURCE_LABELS["manual_keyboard"])
    tree = SimpleNamespace(selection=lambda: selected_ids)
    baseline = model
    controller = _Controller(baseline)
    one_direction_panel = SimpleNamespace(
        state=lambda: SimpleNamespace(pending=False), invalidate=Mock(),
    )
    clear_scene_history = Mock()
    cancel_visual_mouse_click = Mock()
    mapped_pages = {current_page}

    def make_page_host(page):
        host = Mock(spec_set=["grid", "grid_remove", "winfo_ismapped"])
        host.grid.side_effect = lambda **_layout: mapped_pages.add(page)
        host.grid_remove.side_effect = lambda: mapped_pages.discard(page)
        host.winfo_ismapped.side_effect = lambda: page in mapped_pages
        return host

    desktop_shell = object.__new__(DesktopShell)
    desktop_shell._hosts = {page: make_page_host(page) for page in page_names}
    desktop_shell.page_frames = {page: object() for page in page_names}
    desktop_shell.nav_buttons = {
        page: _NavigationButton(selected=page == current_page) for page in page_names
    }
    desktop_shell._active = current_page
    desktop_shell._nav_visible = True
    # OpenAI-Codex_SourceCode05: real page switches refresh the unregistered Skip button.
    desktop_shell._content_skip = Mock(spec_set=["state"])
    desktop_shell._content_targets = {}
    desktop_shell._content_skip_allowed = None
    # OpenAI-Codex_SourceCode01: page switches reflow the visible navigation before focusing it.
    desktop_shell._nav_canvas = Mock(spec_set=["winfo_viewable", "winfo_width"])
    desktop_shell._nav_canvas.winfo_viewable.return_value = 1
    desktop_shell._nav_canvas.winfo_width.return_value = 160
    desktop_shell._nav_content = object()
    desktop_shell._reflow_children = Mock(spec_set=desktop_shell._reflow_children)
    namespace = {
        "Empty": Empty,
        "Queue": Queue,
        "Thread": threading.Thread,
        "hashlib": hashlib,
        "json": json,
        "fields": fields,
        "is_dataclass": is_dataclass,
        "isfinite": math.isfinite,
        "PlayStyle": PlayStyle,
        "HUMAN_SOURCE_CATEGORIES": HUMAN_SOURCE_CATEGORIES,
        "build_comparison_dataset": build_comparison_dataset,
        "format_comparison_report": format_comparison_report,
        "make_comparison_holdout_from_dataset": make_comparison_holdout_from_dataset,
        "invalidate_comparison_view": lambda: None,
        "make_source_policy_binding": make_source_policy_binding,
        "prepare_source_policy_preview": prepare_source_policy_preview,
        "format_source_policy_preview": format_source_policy_preview,
        "source_policy_status_text": source_policy_status_text,
        "SOURCE_LABELS": SOURCE_LABELS,
        "source_imitation_session": session,
        "session": AnalysisSession(), "analysis_text": _Value(""), "status": status, "tk": tk,
        "source_policy_results": source_results,
        "source_policy_worker_lock": threading.Lock(),
        "source_policy_worker_running": [False],
        "source_policy_worker_active": False,
        "source_policy_worker_token": None,
        "source_policy_results": source_results,
        "source_policy_poll_after": None,
        "source_policy_transition_in_progress": [False],
        "source_policy_choice": category,
        "source_policy_category": SimpleNamespace(configure=lambda **_options: None),
        "source_policy_preview_button": buttons[0],
        "source_policy_use_button": buttons[1],
        "source_policy_stop_button": buttons[2],
        "source_policy_cancel_button": buttons[3],
        "source_policy_status": status,
        "source_policy_report": reports,
        "source_policy_report_frame": SimpleNamespace(),
        "source_policy_results": source_results,
        "root": root,
        "comparison_results": results,
        "comparison_busy": False,
        "comparison_poll_after": None,
        "comparison_generation": 41,
        "comparison_holdout_snapshot": None,
        "numeric_selection_epoch": [0],
        "export_operation_active": [False],
        "active_page": current_page,
        "learning_tabs": SimpleNamespace(select=lambda: "learning-content"),
        "learning_content": "learning-content",
        "one_direction_action_panel": one_direction_panel,
        "review_examples": examples,
        "review_tree": tree,
        "model": model,
        "imitation_strategy": _Value("PlayStyle"),
        "temporal_runtime_policy": None,
        "temporal_policy": None,
        "imitate_controller": controller,
        "comparison_status_hint": SimpleNamespace(set=messages.append),
        "comparison_selection_hint": selection_hint,
        "prepare_learning_file_dialog": lambda: True,
        "capture_export_context": lambda **_options: object(),
        "export_context_is_current": lambda *_args: True,
        "messagebox": SimpleNamespace(askokcancel=lambda *_args, **_kwargs: True),
        "update_review_selection_controls": lambda **_options: None,
        "update_historical_controls": lambda: None,
        "clear_historical_candidate": lambda *_args, **_kwargs: None,
        "clear_historical_session": lambda *_args, **_kwargs: None,
        "show_learning_comparison": lambda *_args, **_kwargs: None,
        "comparison_generation": 41,
        "comparison_holdout_snapshot": None,
        "comparison_inputs": [],
        "desktop_shell": desktop_shell,
        "page_frames": desktop_shell.page_frames,
        # OpenAI-Codex_SourceCode03: show_page mutates the Monitor's shared recovery slot.
        "monitor_capture_recovery": [None],
        "clear_frame_search": lambda *_args, **_kwargs: None,
        "export_review_provenance": _Value(False),
        "export_review_epoch": [0],
        "clear_location_preview": lambda: None,
        "clear_scene_history": clear_scene_history,
        "cancel_visual_mouse_click": cancel_visual_mouse_click,
        "clear_numeric_reading": lambda: None,
        "ai_review_epoch": SimpleNamespace(invalidate=lambda: None),
        "page_transition_actions": lambda *_args: (),
        "update_teach_supplement_controls": lambda: None,
        "scope_check_loop": SimpleNamespace(start=lambda: None, stop=lambda: None),
        "show_home_panel": Mock(),
    }
    _scope_helpers(namespace)

    def compare_and_record(dataset):
        namespace["comparison_inputs"].append(dataset)
        return compare_learning_data(dataset)

    namespace["compare_learning_data"] = compare_and_record
    values = {
        "signal_analysis_job": None,
        "comparison_generation": 41,
        "comparison_busy": False,
        "comparison_poll_after": None,
        "comparison_holdout_snapshot": None,
        "historical_comparison_dataset": None,
        "historical_comparison_examples": None,
        "historical_comparison_examples_digest": None,
        "historical_comparison_model": None,
        "historical_comparison_model_digest": None,
        "historical_comparison_holdout": None,
        "source_policy_worker_active": False,
        "source_policy_worker_token": None,
        "source_policy_poll_after": None,
        "active_page": current_page,
        "ai_signal_binding": None,
        "frame_search_page_revision": 0,
    }
    callbacks, snapshot, set_cells = _read_scope_callbacks(namespace)(values)
    controller.round_stopped = callbacks["source_policy_round_stopped"]
    return SimpleNamespace(
        callbacks=callbacks,
        snapshot=snapshot,
        set_cells=set_cells,
        namespace=namespace,
        state=values,
        examples=examples,
        model=model,
        controller=controller,
        root=root,
        results=results,
        source_results=source_results,
        session=session,
        status=status,
        reports=reports,
        messages=messages,
        selected_ids=selected_ids,
    )


class SourceImitationIntegrationTests(unittest.TestCase):
    def _run_current_comparison_callback(self, context):
        context.callbacks["compare_selected_examples"]()
        deadline = time.monotonic() + 5.0
        while not context.namespace["comparison_inputs"] and time.monotonic() < deadline:
            time.sleep(0.001)
        self.assertEqual(len(context.namespace["comparison_inputs"]), 1)
        dataset = context.namespace["comparison_inputs"][0]
        self.assertEqual(dataset.human_holdout_rows[0].row, next(
            item.row for item in context.examples if item.example_id == context.selected_ids[0]
        ))
        holdout = context.snapshot()["comparison_holdout_snapshot"]
        self.assertTrue(context.snapshot()["comparison_busy"])
        while context.results.empty() and time.monotonic() < deadline:
            time.sleep(0.001)
        self.assertFalse(context.results.empty(), "The bounded comparison worker did not publish a result")
        self.assertTrue(context.root.callbacks, "The real comparison callback was not scheduled")
        self.assertIs(context.snapshot()["comparison_holdout_snapshot"], holdout)
        _callback_id, callback = context.root.callbacks.pop(0)
        callback()
        self.assertIsNotNone(
            context.session.binding,
            f"Source comparison binding was refused. Status: {context.status.get()!r}",
        )
        self.assertEqual(context.session.binding.selected_ids, context.selected_ids)

    def _wait_for_source_preview(self, context):
        source_results = context.snapshot()["source_policy_results"]
        self.assertIsNotNone(source_results, "The current preview has no isolated result inbox")
        deadline = time.monotonic() + 2.0
        while source_results.empty() and time.monotonic() < deadline:
            time.sleep(0.001)
        self.assertFalse(source_results.empty(), "The bounded worker did not publish a result")
        _callback_id, callback = context.root.callbacks.pop(0)
        callback()

    def test_current_comparison_then_preview_explicit_use_and_stop(self):
        context = _make_context()
        original_rows = context.model.recorded_samples()
        self._run_current_comparison_callback(context)
        context.set_cells({"active_page": "imitate"})
        context.callbacks["source_policy_category_changed"]()
        self.assertTrue(context.callbacks["start_source_policy_preview"]())
        self.assertIs(context.controller.policy, context.model)
        self.assertEqual(context.controller.start_calls, 0)
        self._wait_for_source_preview(context)

        preview = context.session.preview
        self.assertIsNotNone(preview)
        self.assertEqual(preview.source_category, "manual_keyboard")
        self.assertTrue(preview.plan.ready)
        self.assertEqual(preview.plan.eligible_count, 13)
        self.assertEqual(context.controller.policy, context.model)
        self.assertEqual(context.model.recorded_samples(), original_rows)
        self.assertEqual(context.controller.start_calls, 0)
        self.assertEqual(context.namespace["source_policy_use_button"].options["state"], "normal")

        self.assertTrue(context.callbacks["activate_source_policy"]())
        self.assertIs(context.controller.policy, preview.plan.policy)
        self.assertIs(context.controller.host_policy, preview.plan.policy)
        self.assertEqual(context.controller.start_calls, 0)
        self.assertIs(context.session.active_policy, preview.plan.policy)

        unknown_action, unknown_reason = preview.plan.policy.predict_supported_with_reason(
            230.0, 290.0,
        )
        self.assertIsNone(unknown_action)
        self.assertTrue(unknown_reason)
        context.controller.stop(f"Unsupported observation. {unknown_reason}")
        self.assertIs(context.controller.policy, context.model)
        self.assertIs(context.controller.host_policy, context.model)
        self.assertIsNone(context.session.active_policy)
        self.assertIsNone(context.session.preview)
        self.assertIsNotNone(context.session.binding)
        self.assertEqual(context.model.recorded_samples(), original_rows)
        self.assertEqual(context.controller.start_calls, 0)

    def test_preview_training_inputs_exclude_every_scored_holdout_position(self):
        context = _make_context(selected_ids=("sample-0001", "sample-0029"))
        duplicate = ReviewedExample(
            "sample-0029",
            (2.8, context.examples[0].row[1], context.examples[0].row[2],
             context.examples[0].row[3]),
            "manual_keyboard",
            round_completed=True,
        )
        context.examples = (*context.examples, duplicate)
        context.namespace["review_examples"] = context.examples
        context.model.record(*duplicate.row)
        self.assertTrue(context.model.train())
        original_rows = context.model.recorded_samples()
        self._run_current_comparison_callback(context)
        binding = context.session.binding
        validation_model = binding.validation_play_style
        self.assertIs(binding.play_style, context.model)
        self.assertIsNot(validation_model, context.model)
        self.assertIsNot(validation_model._ticks, context.model._ticks)
        self.assertEqual(validation_model.recorded_samples(), original_rows)
        self.assertEqual(validation_model.trained_samples(), context.model.trained_samples())

        holdout_ids = set(comparison_holdout_for_selection(
            binding.examples, binding.source_holdout,
        ))
        self.assertEqual(len(holdout_ids), 2)
        heldout_positions = {
            tuple(float(value) for value in item.row[1:3])
            for item in binding.examples if item.example_id in holdout_ids
        }
        self.assertTrue(heldout_positions)
        train_calls = []
        original_train = PlayStyle.train

        def capture_training_rows(policy):
            rows = policy.recorded_samples()
            train_calls.append((policy, rows))
            return original_train(policy)

        context.set_cells({"active_page": "imitate"})
        context.callbacks["source_policy_category_changed"]()
        with patch.object(PlayStyle, "train", capture_training_rows):
            self.assertTrue(context.callbacks["start_source_policy_preview"]())
            self._wait_for_source_preview(context)

        self.assertEqual(len(train_calls), 2)
        for policy, rows in train_calls:
            self.assertIsNot(policy, context.model)
            self.assertIsNot(policy, validation_model)
            self.assertTrue(rows)
            self.assertTrue(all(
                tuple(float(value) for value in row[1:3]) not in heldout_positions
                for row in rows
            ))
        self.assertEqual(context.model.recorded_samples(), original_rows)
        self.assertEqual(validation_model.recorded_samples(), original_rows)
        self.assertEqual(validation_model.trained_samples(), context.model.trained_samples())

    def test_untrained_model_and_changed_live_data_cannot_start_preview(self):
        context = _make_context()
        self._run_current_comparison_callback(context)
        binding = context.session.binding
        untrained = PlayStyle()
        with self.assertRaisesRegex(ValueError, "not ready"):
            make_source_policy_binding(
                binding.examples,
                binding.selected_ids,
                binding.dataset,
                binding.export_holdout,
                untrained,
                base_strategy=binding.base_strategy,
                examples_digest=binding.examples_digest,
                model_digest=binding.model_digest,
            )

        validation_rows = binding.validation_play_style.recorded_samples()
        context.model.record(10.0, 0.0, 15.0, -1)
        self.assertEqual(binding.validation_play_style.recorded_samples(), validation_rows)
        context.set_cells({"active_page": "imitate"})
        context.callbacks["source_policy_category_changed"]()
        self.assertFalse(context.callbacks["source_policy_binding_is_current"]())
        self.assertFalse(context.callbacks["start_source_policy_preview"]())
        self.assertFalse(context.snapshot()["source_policy_worker_active"])
        self.assertTrue(context.source_results.empty())

    def test_changed_holdout_rows_clear_pending_preview_and_policy(self):
        context = _make_context()
        self._run_current_comparison_callback(context)
        context.set_cells({"active_page": "imitate"})
        context.callbacks["source_policy_category_changed"]()
        self.assertTrue(context.callbacks["start_source_policy_preview"]())
        self._wait_for_source_preview(context)
        self.assertIsNotNone(context.session.preview)

        context.namespace["review_examples"] = context.examples[:-1]
        context.callbacks["clear_source_policy"](
            "The learning rows changed.", clear_binding=True,
        )
        self.assertIsNone(context.session.binding)
        self.assertIsNone(context.session.preview)
        self.assertIsNone(context.session.active_policy)
        self.assertIs(context.controller.policy, context.model)

    def test_stale_worker_result_is_discarded_and_never_activates(self):
        context = _make_context()
        self._run_current_comparison_callback(context)
        context.set_cells({"active_page": "imitate"})
        context.callbacks["source_policy_category_changed"]()
        deferred = []

        class DeferredThread:
            def __init__(self, *, target, daemon):
                self.target = target
                self.daemon = daemon
                deferred.append(self)

            def start(self):
                return None

        context.namespace["Thread"] = DeferredThread
        self.assertTrue(context.callbacks["start_source_policy_preview"]())
        self.assertTrue(context.root.callbacks, "The preview poll was not scheduled")
        _callback_id, stale_callback = context.root.callbacks[0]
        worker_token = context.snapshot()["source_policy_worker_token"]
        generation = context.session.generation
        self.assertIsNotNone(worker_token)
        context.callbacks["cancel_source_policy_preview"]()
        self.assertIsNone(context.snapshot()["source_policy_worker_token"])
        self.assertEqual(context.session.generation, generation + 1)
        deferred[-1].target()
        stale_callback()
        self.assertIsNone(context.snapshot()["source_policy_worker_token"])
        self.assertIsNotNone(worker_token)
        self.assertIsNone(context.session.preview)
        self.assertIs(context.controller.policy, context.model)
        self.assertFalse(context.callbacks["activate_source_policy"]())

    def test_policy_replacement_failure_restores_selected_strategy(self):
        context = _make_context()
        self._run_current_comparison_callback(context)
        context.set_cells({"active_page": "imitate"})
        context.callbacks["source_policy_category_changed"]()
        self.assertTrue(context.callbacks["start_source_policy_preview"]())
        self._wait_for_source_preview(context)
        context.controller.reject_next_replacement = True

        self.assertFalse(context.callbacks["activate_source_policy"]())
        self.assertIs(context.controller.policy, context.model)
        self.assertIs(context.controller.host_policy, context.model)
        self.assertIsNone(context.session.active_policy)
        self.assertEqual(context.controller.start_calls, 0)

    def test_source_report_display_failure_clears_preview_and_disables_use(self):
        context = _make_context()
        self._run_current_comparison_callback(context)
        context.set_cells({"active_page": "imitate"})
        context.callbacks["source_policy_category_changed"]()

        deferred = []

        class DeferredThread:
            def __init__(self, *, target, daemon):
                self.target = target
                self.daemon = daemon
                deferred.append(self)

            def start(self):
                return None

        context.namespace["Thread"] = DeferredThread
        self.assertTrue(context.callbacks["start_source_policy_preview"]())
        context.reports.fail_insert = True
        deferred[-1].target()
        _callback_id, callback = context.root.callbacks.pop(0)
        callback()

        self.assertIsNone(context.session.preview)
        self.assertIsNone(context.session.active_policy)
        self.assertEqual(context.namespace["source_policy_use_button"].options["state"], "disabled")
        self.assertIn("could not be displayed and was cleared", context.status.get())
        self.assertEqual(context.reports.options.get("state"), "disabled")
        self.assertFalse(context.callbacks["activate_source_policy"]())

    def test_scheduler_failure_retires_ticket_and_late_worker_cannot_fill_retry_inbox(self):
        context = _make_context()
        self._run_current_comparison_callback(context)
        context.set_cells({"active_page": "imitate"})
        context.callbacks["source_policy_category_changed"]()

        deferred = []

        class DeferredThread:
            def __init__(self, *, target, daemon):
                self.target = target
                self.daemon = daemon
                deferred.append(self)

            def start(self):
                return None

        context.namespace["Thread"] = DeferredThread
        context.root.fail_next_after = True
        self.assertFalse(context.callbacks["start_source_policy_preview"]())
        self.assertFalse(context.snapshot()["source_policy_worker_active"])
        self.assertIsNone(context.snapshot()["source_policy_worker_token"])
        self.assertIsNone(context.snapshot()["source_policy_results"])
        self.assertIsNone(context.session.preview)
        self.assertEqual(context.namespace["source_policy_use_button"].options["state"], "disabled")
        self.assertFalse(context.callbacks["start_source_policy_preview"]())
        self.assertEqual(len(deferred), 1, "A running worker must prevent thread accumulation")

        deferred[0].target()
        self.assertFalse(context.namespace["source_policy_worker_running"][0])
        self.assertTrue(context.callbacks["start_source_policy_preview"]())
        retry_inbox = context.snapshot()["source_policy_results"]
        self.assertIsNotNone(retry_inbox)
        self.assertTrue(retry_inbox.empty(), "The late worker wrote into an earlier request inbox")
        self.assertEqual(len(deferred), 2)
        deferred[1].target()
        self.assertEqual(retry_inbox.qsize(), 1)
        _callback_id, callback = context.root.callbacks.pop(0)
        callback()
        self.assertIsNotNone(context.session.preview)
        self.assertEqual(context.namespace["source_policy_use_button"].options["state"], "normal")

    def test_repeated_preview_uses_distinct_ticket_inbox_at_same_generation(self):
        context = _make_context()
        self._run_current_comparison_callback(context)
        context.set_cells({"active_page": "imitate"})
        context.callbacks["source_policy_category_changed"]()

        deferred = []

        class DeferredThread:
            def __init__(self, *, target, daemon):
                self.target = target
                self.daemon = daemon
                deferred.append(self)

            def start(self):
                return None

        context.namespace["Thread"] = DeferredThread
        self.assertTrue(context.callbacks["start_source_policy_preview"]())
        first_generation = context.session.generation
        first_inbox = context.snapshot()["source_policy_results"]
        deferred[0].target()
        _old_id, old_callback = context.root.callbacks.pop(0)
        old_callback()
        self.assertIsNotNone(context.session.preview)

        self.assertTrue(context.callbacks["start_source_policy_preview"]())
        self.assertEqual(context.session.generation, first_generation)
        second_ticket = context.snapshot()["source_policy_worker_token"]
        second_inbox = context.snapshot()["source_policy_results"]
        self.assertIsNot(first_inbox, second_inbox)
        self.assertIsNotNone(second_ticket)
        self.assertTrue(second_inbox.empty())
        old_callback()
        self.assertIs(context.snapshot()["source_policy_worker_token"], second_ticket)
        self.assertTrue(context.snapshot()["source_policy_worker_active"])
        self.assertTrue(second_inbox.empty())

        deferred[1].target()
        _new_id, new_callback = context.root.callbacks.pop(0)
        new_callback()
        self.assertIsNotNone(context.session.preview)
        self.assertFalse(context.snapshot()["source_policy_worker_active"])

    def test_actual_page_switch_clears_source_policy_and_restores_selected_strategy(self):
        context = _make_context()
        self._run_current_comparison_callback(context)
        context.set_cells({"active_page": "imitate"})
        desktop_shell = context.namespace["desktop_shell"]
        desktop_shell.raise_page("imitate")
        desktop_shell._content_skip.state.assert_called_with(("disabled",))
        self.assertTrue(desktop_shell._hosts["imitate"].winfo_ismapped())
        context.callbacks["source_policy_category_changed"]()
        self.assertTrue(context.callbacks["start_source_policy_preview"]())
        self._wait_for_source_preview(context)
        self.assertTrue(context.callbacks["activate_source_policy"]())
        self.assertIsNot(context.controller.policy, context.model)

        clear_count = context.namespace["clear_scene_history"].call_count
        mouse_click_cancel_count = context.namespace["cancel_visual_mouse_click"].call_count
        recovery_slot = context.namespace["monitor_capture_recovery"]
        self.assertEqual(recovery_slot, [None])
        recovery_slot[0] = (0, object(), 4, context.snapshot()["frame_search_page_revision"])
        context.callbacks["show_page"]("home")
        self.assertEqual(recovery_slot, [None])
        self.assertGreater(context.namespace["clear_scene_history"].call_count, clear_count)
        self.assertEqual(
            context.namespace["cancel_visual_mouse_click"].call_count,
            mouse_click_cancel_count + 1,
        )

        self.assertEqual(context.snapshot()["active_page"], "home")
        self.assertEqual(desktop_shell._active, "home")
        desktop_shell._hosts["home"].grid.assert_called_once_with(row=0, column=0, sticky="nsew")
        desktop_shell._hosts["imitate"].grid_remove.assert_called_once_with()
        self.assertTrue(desktop_shell._hosts["home"].winfo_ismapped())
        desktop_shell.nav_buttons["home"].configure.assert_called_once_with(style="SelectedNav.TButton")
        self.assertEqual(desktop_shell.nav_buttons["home"].cget("style"), "SelectedNav.TButton")
        desktop_shell.nav_buttons["home"].focus_set.assert_called_once_with()
        for page in ("imitate", "learning_data"):
            self.assertFalse(desktop_shell._hosts[page].winfo_ismapped())
            self.assertEqual(desktop_shell.nav_buttons[page].cget("style"), "TButton")
        self.assertEqual(
            desktop_shell.nav_buttons["imitate"].configure.call_args_list,
            [call(style="SelectedNav.TButton"), call(style="TButton")],
        )
        desktop_shell.nav_buttons["learning_data"].configure.assert_called_once_with(style="TButton")
        desktop_shell.nav_buttons["imitate"].focus_set.assert_called_once_with()
        desktop_shell.nav_buttons["learning_data"].focus_set.assert_not_called()
        self.assertEqual(
            desktop_shell._reflow_children.call_args_list,
            [call(desktop_shell._nav_content, 160), call(desktop_shell._nav_content, 160)],
        )
        context.namespace["show_home_panel"].assert_called_once_with()
        self.assertIs(context.controller.policy, context.model)
        self.assertIs(context.controller.host_policy, context.model)
        self.assertIsNone(context.session.binding)
        self.assertIsNone(context.session.preview)
        self.assertIsNone(context.session.active_policy)

    def test_real_embedded_controller_rolls_back_host_callback_exception(self):
        temporal = TemporalImitation.fit(tuple(
            (index * 0.025, float((index - 5) * 10), 50.0,
             -1 if index < 6 else 1)
            for index in range(12)
        ))
        source_policy = SourceImitationPolicy(
            "manual_pointer",
            tuple((float(index * 8 - 40), 48.0, -0.5 if index < 6 else 0.5)
                  for index in range(12)),
        )
        host = _make_visual_play_host(temporal, "Imitation", lambda _summary: None)
        set_value = host["quality_status"].set
        calls = []

        def fail_once(value):
            calls.append(value)
            if len(calls) == 1:
                raise RuntimeError("synthetic host callback failure")
            set_value(value)

        host["quality_status"].set = fail_once
        controller = EmbeddedPlayController(
            SimpleNamespace(), "Imitation", temporal,
            start=lambda _mode: False,
            stop=lambda _reason: True,
            replace_policy=host["replace_policy"],
            refresh_policy_state=lambda: True,
            get_policy=host["get_policy"],
        )

        self.assertFalse(controller.replace_policy_transactionally(source_policy))
        self.assertIs(controller.policy, temporal)
        self.assertIs(host["get_policy"](), temporal)
        self.assertFalse(controller._policy_transaction_failed)
        self.assertFalse(hasattr(source_policy, "teach_quality"))
        self.assertEqual(len(calls), 2)

    def test_saved_comparison_result_cannot_authorize_source_preview(self):
        context = _make_context()
        dataset, summary = build_comparison_dataset(context.examples, context.selected_ids)
        holdout = make_comparison_holdout_from_dataset(dataset)
        context.set_cells({"comparison_holdout_snapshot": holdout})
        report = format_comparison_report(
            compare_learning_data(dataset), summary, dataset_label="saved comparison data",
        )
        context.results.put_nowait((41, report, None))
        context.callbacks["poll_comparison_result"](
            41, tuple(context.examples), None, summary, "saved comparison data", dataset, holdout,
        )
        self.assertIsNone(context.session.binding)
        self.assertIsNone(context.session.preview)
        self.assertIn(
            "cannot authorize", context.status.get().lower(),
            f"Saved comparison status was not published. generation={context.snapshot().get('comparison_generation')!r}, "
            f"holdout_matches={context.snapshot().get('comparison_holdout_snapshot') is holdout}, "
            f"active_page={context.snapshot()['active_page']!r}, "
            f"tab={context.namespace['learning_tabs'].select()!r}, "
            f"messages={context.messages!r}",
        )
        self.assertFalse(context.callbacks["start_source_policy_preview"]())

    def test_current_callback_uses_reviewed_selection_and_preserves_export_holdout(self):
        context = _make_context()
        self._run_current_comparison_callback(context)
        binding = context.session.binding
        self.assertEqual(binding.source_holdout.selected_ids, context.selected_ids)
        self.assertEqual(binding.export_holdout.selected_ids, ())
        self.assertRegex(binding.source_holdout.identity, r"^[0-9a-f]{64}$")
        protected_ids = set(comparison_holdout_for_selection(
            context.examples, binding.export_holdout,
        ))
        self.assertTrue(set(context.selected_ids) <= protected_ids)
        selected_positions = {
            tuple(0.0 if float(value) == 0.0 else float(value)
                  for value in item.row[1:3])
            for item in context.examples if item.example_id in context.selected_ids
        }
        protected_positions = {
            tuple(0.0 if float(value) == 0.0 else float(value)
                  for value in item.row[1:3])
            for item in context.examples if item.example_id in protected_ids
        }
        self.assertEqual(selected_positions, protected_positions)
        self.assertEqual(binding.export_holdout.selected_ids, ())
        self.assertIs(binding.play_style, context.model)

    def test_preview_report_keeps_source_counts_and_action_meaning(self):
        context = _make_context(selected_ids=("sample-0015",))
        self._run_current_comparison_callback(context)
        preview = prepare_source_policy_preview(context.session.binding, "manual_pointer")
        report = format_source_policy_preview(preview)
        self.assertIn("Pointer input", report)
        self.assertIn("observed 0.0", report)
        self.assertIn("Both continuous error measures use this shared subset.", report)
        self.assertIn("same selected holdout", report)
        self.assertNotIn("physical device", report.lower())

    def test_real_embedded_controller_swaps_frozen_source_policy_without_quality_write(self):
        temporal = TemporalImitation.fit(tuple(
            (index * 0.025, float((index - 5) * 10), 50.0,
             -1 if index < 6 else 1)
            for index in range(12)
        ))
        source_policy = SourceImitationPolicy(
            "manual_keyboard",
            tuple((float(index * 8 - 40), 48.0, -1 if index < 6 else 1)
                  for index in range(12)),
        )
        notifications = []
        host = _make_visual_play_host(temporal, "Imitation", notifications.append)
        starts = []
        controller = EmbeddedPlayController(
            SimpleNamespace(), "Imitation", temporal,
            start=lambda mode: starts.append(mode),
            stop=lambda reason: True,
            replace_policy=host["replace_policy"],
            refresh_policy_state=lambda: True,
            get_policy=host["get_policy"],
        )

        self.assertTrue(controller.replace_policy_transactionally(source_policy))
        self.assertIs(controller.policy, source_policy)
        self.assertIs(host["get_policy"](), source_policy)
        self.assertFalse(hasattr(source_policy, "teach_quality"))
        self.assertEqual(notifications, [])
        self.assertEqual(host["quality_status"].value, "quality: None")
        self.assertEqual(host["stop_calls"], ["Loaded learning data; no round is running."])
        self.assertEqual(starts, [])
        description = imitation_policy_description(source_policy)
        self.assertIn("Recorded keyboard source policy is ready", description)
        self.assertNotIn("PlayStyle nearest-neighbor", description)

        self.assertTrue(controller.replace_policy_transactionally(temporal))
        self.assertIs(controller.policy, temporal)
        self.assertIs(host["get_policy"](), temporal)
        self.assertFalse(hasattr(temporal, "teach_quality"))
        self.assertEqual(notifications, [])
        self.assertEqual(starts, [])

    def test_real_embedded_teach_quality_write_and_notification_remain_unchanged(self):
        original = PlayStyle()
        replacement = PlayStyle()
        replacement.teach_quality = "verified Teach summary"
        notifications = []
        host = _make_visual_play_host(original, "Teach", notifications.append)
        controller = EmbeddedPlayController(
            SimpleNamespace(), "Teach", original,
            start=lambda _mode: False,
            stop=lambda _reason: True,
            replace_policy=host["replace_policy"],
            refresh_policy_state=lambda: True,
            get_policy=host["get_policy"],
        )

        self.assertTrue(controller.replace_policy_transactionally(replacement))
        self.assertIs(controller.policy, replacement)
        self.assertEqual(replacement.teach_quality, "verified Teach summary")
        self.assertEqual(notifications, ["verified Teach summary"])
        self.assertEqual(host["quality_status"].value, "quality: verified Teach summary")
        self.assertEqual(len(host["refresh_calls"]), 1)

    def test_embedded_training_guides_route_only_from_their_active_page(self):
        source = PYTHON_ROOT / "shadowplayer_worker" / "app" / "scope_preview.py"
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        cases = (
            ("teach", "Teach", "teach_scroll_content", "imitate"),
            ("imitate", "Imitation", "imitate_game_host", "teach"),
        )
        for origin, mode, host, other_page in cases:
            with self.subTest(origin=origin):
                options_name = f"{origin}_options"
                options = [
                    node.value for node in main.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == options_name
                            for target in node.targets)
                ]
                self.assertEqual(len(options), 1)
                self.assertIsInstance(options[0], ast.Dict)
                navigation = [
                    value for key, value in zip(options[0].keys, options[0].values, strict=True)
                    if isinstance(key, ast.Constant) and key.value == "navigate_to_page"
                ]
                self.assertEqual(len(navigation), 1)
                # Imitation replaces its initial callback after the options are built.
                overrides = [
                    node for node in main.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Subscript)
                            and isinstance(target.value, ast.Name) and target.value.id == options_name
                            and isinstance(target.slice, ast.Constant) and target.slice.value == "navigate_to_page"
                            for target in node.targets)
                ]
                self.assertEqual(len(overrides), int(origin == "imitate"))
                initial_callback = "navigate_from_training_guide" if overrides else "follow_training_guide"
                expected_initial = ast.parse(
                    f"lambda page: {initial_callback}({origin!r}, page)", mode="eval",
                ).body
                self.assertEqual(ast.dump(navigation[0]), ast.dump(expected_initial))
                if overrides:
                    self.assertGreater(overrides[0].lineno, options[0].lineno)
                effective_navigation = overrides[0].value if overrides else navigation[0]
                expected = ast.parse(
                    f"lambda page: follow_training_guide({origin!r}, page)", mode="eval",
                ).body
                self.assertEqual(ast.dump(effective_navigation), ast.dump(expected))
                hosts = [
                    node for node in ast.walk(main) if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name) and node.func.id == "create_embedded_play"
                    and node.args and isinstance(node.args[0], ast.Name) and node.args[0].id == host
                ]
                self.assertEqual(len(hosts), 1)
                self.assertEqual(
                    [ast.dump(keyword.value) for keyword in hosts[0].keywords if keyword.arg is None],
                    [ast.dump(ast.Name(id=options_name, ctx=ast.Load()))],
                )
                self.assertEqual(tuple(page for _label, page in embedded_learning_links(mode)),
                                 (other_page, "learning_data"))

                context = _make_context(
                    current_page=origin, page_names=("home", "teach", "imitate", "learning_data"),
                )
                shell = context.namespace["desktop_shell"]
                workspace_tab = context.namespace["learning_content"]
                selected = ["visual-content"]

                def select_tab(*requested):
                    if requested:
                        self.assertEqual(requested, (workspace_tab,))
                        self.assertEqual(context.snapshot()["active_page"], "learning_data")
                        self.assertTrue(shell._hosts["learning_data"].winfo_ismapped())
                        selected[0] = requested[0]
                    return selected[0]

                select = Mock(side_effect=select_tab)
                confirm = Mock(return_value=False)
                # No owned focus is available in this headless routing check.
                context.root.winfo_viewable = Mock(return_value=False)
                context.namespace.update(
                    teach_round_active=False, teach_round_busy=False,
                    frame_search_shutdown=False,
                    learning_tabs=SimpleNamespace(select=select),
                    workspace_panel=SimpleNamespace(confirm_pending_changes=confirm),
                    close_teach_round_dialog=Mock(),
                    refresh_learning_summary=Mock(),
                    update_imitation_strategy_controls=Mock(),
                    clear_visual_evaluation=Mock(),
                )
                navigate = eval(compile(ast.Expression(effective_navigation), str(source), "eval"), {
                    "follow_training_guide": context.callbacks["follow_training_guide"],
                })
                cancel_pointer = context.namespace["cancel_visual_mouse_click"]
                navigate(other_page)
                self.assertEqual(context.snapshot()["active_page"], other_page)
                self.assertTrue(shell._hosts[other_page].winfo_ismapped())
                cancel_pointer.assert_called_once_with()
                select.assert_not_called()

                # A retained guide callback cannot navigate after its page has been left.
                navigate("learning_data")
                navigate("home")
                context.callbacks["open_learning_workspace_from"](origin)
                self.assertEqual(context.snapshot()["active_page"], other_page)
                cancel_pointer.assert_called_once_with()
                select.assert_not_called()

                context.callbacks["show_page"](origin)
                with patch.dict(context.namespace["page_frames"]):
                    del context.namespace["page_frames"]["learning_data"]
                    navigate("learning_data")
                self.assertEqual(context.snapshot()["active_page"], origin)
                select.assert_not_called()
                self.assertEqual(selected[0], "visual-content")

                navigate("learning_data")
                self.assertEqual(select.call_args_list, [call(), call(workspace_tab)])
                self.assertEqual(selected[0], workspace_tab)
                context.namespace["refresh_learning_summary"].assert_called_once_with()

                navigate(other_page)
                confirm.assert_not_called()
                self.assertEqual(context.snapshot()["active_page"], "learning_data")
                recovery_slot = context.namespace["monitor_capture_recovery"]
                recovery = (0, object(), 4, context.snapshot()["frame_search_page_revision"])
                recovery_slot[0] = recovery
                context.callbacks["show_page"](origin)
                confirm.assert_called_once_with()
                self.assertIs(recovery_slot[0], recovery)
                self.assertEqual(context.snapshot()["active_page"], "learning_data")
                self.assertTrue(shell._hosts["learning_data"].winfo_ismapped())

                confirm.return_value = True
                context.callbacks["show_page"](origin)
                self.assertEqual(recovery_slot, [None])
                select.reset_mock()
                navigate("learning_data")
                select.assert_called_once_with()
                self.assertEqual(context.snapshot()["active_page"], "learning_data")
                self.assertEqual(selected[0], workspace_tab)
                self.assertEqual(context.controller.start_calls, 0)
                self.assertIs(context.namespace["model"], context.model)

    def test_imitate_layout_keeps_fixed_game_and_scrollable_policy_controls(self):
        source = PYTHON_ROOT / "shadowplayer_worker" / "app" / "scope_preview.py"
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = [node for node in ast.walk(main) if isinstance(node, ast.Call)]

        # OpenAI-Codex_SourceCode03: exercise the responsive column callback.
        layout = Mock()
        game_host = Mock()
        game_host.winfo_reqwidth.return_value = 544
        policy_host = Mock()
        policy_host.winfo_reqwidth.return_value = 220
        namespace = {
            "imitate_layout": layout,
            "imitate_column_widths": [(0, 0)],
            "imitate_game_scroll_host": game_host,
            "imitate_game_vertical_scroll": Mock(winfo_reqwidth=Mock(return_value=16)),
            "source_policy_scroll_host": policy_host,
            "strategy_buttons": Mock(winfo_reqwidth=Mock(return_value=172)),
            "source_policy_actions": Mock(winfo_reqwidth=Mock(return_value=160)),
            "source_policy_scrollbar": Mock(winfo_reqwidth=Mock(return_value=16)),
        }
        definitions = {
            node.name: node for node in ast.walk(main) if isinstance(node, ast.FunctionDef)
        }
        focus_inset = next(
            node for node in main.body if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "scroll_focus_inset"
                    for target in node.targets)
        )
        reflow_module = ast.Module(
            body=[focus_inset, definitions["reflow_imitate_layout"]], type_ignores=[],
        )
        exec(compile(reflow_module, str(source), "exec"), namespace)
        reflow = namespace["reflow_imitate_layout"]

        reflow(SimpleNamespace(widget=layout, width=772))
        self.assertEqual(
            [entry.args for entry in layout.columnconfigure.call_args_list], [(0,), (1,)],
        )
        self.assertEqual([entry.kwargs for entry in layout.columnconfigure.call_args_list], [
            {"weight": 0, "minsize": 552}, {"weight": 1, "minsize": 220},
        ])
        game_host.grid_configure.assert_called_once_with(padx=(0, 8))
        policy_host.grid_configure.assert_called_once_with(row=0, column=1, pady=0)
        layout.columnconfigure.reset_mock()
        reflow(SimpleNamespace(widget=object(), width=540))
        reflow(SimpleNamespace(widget=layout, width=772))
        layout.columnconfigure.assert_not_called()

        reflow(SimpleNamespace(widget=layout, width=771))
        self.assertEqual(
            [entry.args for entry in layout.columnconfigure.call_args_list], [(0,), (1,)],
        )
        self.assertEqual([entry.kwargs for entry in layout.columnconfigure.call_args_list], [
            {"weight": 1, "minsize": 0}, {"weight": 0, "minsize": 0},
        ])
        game_host.grid_configure.assert_called_with(padx=0)
        policy_host.grid_configure.assert_called_with(row=1, column=0, pady=(8, 0))
        left_host = next(
            node for node in calls
            if isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "ttk" and node.func.attr == "Frame"
            and node.args and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "imitate_layout"
            and any(keyword.arg == "width" and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value == 544 for keyword in node.keywords)
        )
        self.assertTrue(left_host)
        self.assertTrue(any(
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "imitate_game_scroll_host"
            and node.func.attr == "grid_propagate"
            and node.args and isinstance(node.args[0], ast.Constant)
            and node.args[0].value is False
            for node in calls
        ))
        # OpenAI-Codex_SourceCode02: Resolve the mode through the actual options.
        controller_call = next(
            node for node in calls
            if isinstance(node.func, ast.Name) and node.func.id == "create_embedded_play"
            and node.args and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "imitate_game_host"
        )
        self.assertIsInstance(controller_call.args[0], ast.Name)
        self.assertEqual(controller_call.args[0].id, "imitate_game_host")
        self.assertEqual([keyword.value.id for keyword in controller_call.keywords
                          if keyword.arg is None and isinstance(keyword.value, ast.Name)],
                         ["imitate_options"])
        options = next(
            node.value for node in main.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "imitate_options"
                    for target in node.targets)
        )
        self.assertIsInstance(options, ast.Dict)
        values = {key.value: value for key, value in zip(options.keys, options.values)
                  if isinstance(key, ast.Constant)}
        self.assertIsInstance(values["embedded_mode"], ast.Constant)
        self.assertEqual(values["embedded_mode"].value, "Imitation")
        self.assertIsInstance(values["navigate_to_page"], ast.Lambda)
        game_canvas_call = next(
            node for node in calls
            if isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "tk" and node.func.attr == "Canvas"
            and node.args and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "imitate_game_scroll_host"
        )
        self.assertEqual(
            {keyword.arg: ast.literal_eval(keyword.value)
             for keyword in game_canvas_call.keywords
             if keyword.arg in {"width", "height", "takefocus"}},
            {"width": 520, "height": 460, "takefocus": True},
        )
        self.assertTrue(any(
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "imitate_game_canvas"
            and node.func.attr == "itemconfigure"
            for function in ast.walk(main)
            if isinstance(function, ast.FunctionDef)
            and function.name == "resize_imitate_game_viewport"
            for node in ast.walk(function)
            if isinstance(node, ast.Call)
        ))
        scroll_canvas_call = next(
            node for node in calls
            if isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "tk" and node.func.attr == "Canvas"
            and node.args and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "source_policy_scroll_host"
        )
        self.assertTrue(any(keyword.arg == "takefocus"
                            and isinstance(keyword.value, ast.Constant)
                            and keyword.value.value is True
                            for keyword in scroll_canvas_call.keywords))
        policy_panel_call = next(
            node for node in calls
            if isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "ttk" and node.func.attr == "Labelframe"
            and node.args and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "source_policy_scroll_content"
        )
        self.assertTrue(policy_panel_call)
        action_names = {
            "source_policy_preview_button", "source_policy_use_button",
            "source_policy_stop_button", "source_policy_cancel_button",
        }
        action_pack_calls = [
            node for node in calls
            if isinstance(node.func, ast.Attribute) and node.func.attr == "pack"
            and isinstance(node.func.value, ast.Name) and node.func.value.id in action_names
        ]
        self.assertEqual(len(action_pack_calls), len(action_names))
        self.assertTrue(all(any(keyword.arg == "fill"
                                and isinstance(keyword.value, ast.Constant)
                                and keyword.value.value == "x"
                                for keyword in node.keywords)
                            for node in action_pack_calls))
        self.assertTrue(any(
            isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "source_policy_scroll_canvas"
            and node.func.attr == "yview_moveto"
            for name in ("reveal_source_policy_focus",)
            for function in ast.walk(main)
            if isinstance(function, ast.FunctionDef) and function.name == name
            for node in ast.walk(function)
        ))
        report = next(
            node for node in calls
            if isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "tk" and node.func.attr == "Text"
            and any(keyword.arg == "width" and isinstance(keyword.value, ast.Constant)
                    and keyword.value.value == 1 for keyword in node.keywords)
            and node.args and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "source_policy_report_frame"
        )
        self.assertEqual(
            {keyword.arg: ast.literal_eval(keyword.value) for keyword in report.keywords},
            {"wrap": "word", "width": 1, "height": 8, "state": "disabled", "takefocus": True},
        )

        class FakeCanvas:
            def __init__(self, *, top, height):
                self.top = top
                self.height = height
                self.calls = []
                self.start = 0.2

            def bbox(self, _tag):
                return (0, 0, 700, 1000)

            def configure(self, **values):
                self.calls.append(("configure", values))

            def itemconfigure(self, item, **values):
                self.calls.append(("itemconfigure", item, values))

            def winfo_rooty(self):
                return self.top

            def winfo_height(self):
                return self.height

            def yview(self):
                return (self.start, min(1.0, self.start + self.height / 1000))

            def yview_moveto(self, value):
                self.start = value
                self.calls.append(("yview_moveto", value))

        class FakeLabel:
            def __init__(self):
                self.values = []

            def configure(self, **values):
                self.values.append(values)

        class FakeFocusWidget:
            def __init__(self, top, height):
                self.top = top
                self.height = height

            def winfo_rooty(self):
                return self.top

            def winfo_height(self):
                return self.height

        canvas = FakeCanvas(top=100, height=260)
        labels = (FakeLabel(), FakeLabel(), FakeLabel())
        namespace = {
            "source_policy_scroll_canvas": canvas,
            "source_policy_scroll_window": "source-policy-window",
            "imitation_strategy_status_label": labels[0],
            "source_policy_description_label": labels[1],
            "source_policy_status_label": labels[2],
        }
        helpers = ast.fix_missing_locations(ast.Module(
            body=[focus_inset] + [definitions[name] for name in (
                "scroll_viewport_extent",
                "update_source_policy_scroll_region",
                "resize_source_policy_viewport",
                "reveal_source_policy_focus",
            )],
            type_ignores=[],
        ))
        exec(compile(helpers, str(source), "exec"), namespace)
        for width, expected_width, expected_wrap in ((100, 96, 80), (300, 296, 272), (700, 696, 672)):
            namespace["resize_source_policy_viewport"](SimpleNamespace(width=width))
            self.assertEqual(canvas.calls[-1], ("itemconfigure", "source-policy-window",
                                                {"width": expected_width}))
            for label in labels:
                self.assertEqual(label.values[-1]["wraplength"], expected_wrap)
        namespace["update_source_policy_scroll_region"]()
        self.assertEqual(canvas.calls[-1], ("configure", {"scrollregion": (0, 0, 700, 1000)}))
        namespace["reveal_source_policy_focus"](SimpleNamespace(
            widget=FakeFocusWidget(top=410, height=40),
        ))
        self.assertAlmostEqual(canvas.start, 0.292)
        canvas.height = 600
        current_start = canvas.start
        namespace["reveal_source_policy_focus"](SimpleNamespace(
            widget=FakeFocusWidget(top=450, height=40),
        ))
        self.assertEqual(canvas.start, current_start)

        visual_source = PYTHON_ROOT / "shadowplayer_worker" / "practice" / "visual_play.py"
        visual_tree = ast.parse(visual_source.read_text(encoding="utf-8"), filename=str(visual_source))
        visual_main = next(node for node in visual_tree.body
                           if isinstance(node, ast.FunctionDef) and node.name == "main")
        visual_calls = [node for node in ast.walk(visual_main) if isinstance(node, ast.Call)]
        self.assertTrue(any(
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "tk"
            and node.func.attr == "Canvas"
            and any(keyword.arg == "width" and isinstance(keyword.value, ast.Name)
                    and keyword.value.id == "WIDTH" for keyword in node.keywords)
            and any(keyword.arg == "height" and isinstance(keyword.value, ast.Name)
                    and keyword.value.id == "HEIGHT" for keyword in node.keywords)
            for node in visual_calls
        ))
        embedded_buttons = [
            node for node in visual_calls
            if isinstance(node.func, ast.Name) and node.func.id == "page_button"
            and len(node.args) == 3 and ast.unparse(node.args[0]) == "controls"
        ]
        self.assertEqual(
            [ast.unparse(node.args[2]) for node in embedded_buttons
             if ast.unparse(node.args[1]) == "'Stop and clear session'"],
            ["lambda: controller.stop()"],
        )
        self.assertEqual(
            [ast.unparse(node.args[2]) for node in embedded_buttons
             if ast.unparse(node.args[1]) == "selected_label"],
            ["start_embedded_play"],
        )
        readme = (SOURCE_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("vertically scrollable right pane", readme)

    def test_imitate_game_column_wraps_and_scrolls_for_narrow_or_growing_content(self):
        source = PYTHON_ROOT / "shadowplayer_worker" / "app" / "scope_preview.py"
        tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
        main = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        definitions = {
            node.name: node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef)
        }

        class FakeWidget:
            def __init__(self, class_name, children=(), *, requested_width=0):
                self.class_name = class_name
                self.children = list(children)
                self.requested_width = requested_width
                self.values = []
                self.bindings = []

            def winfo_class(self):
                return self.class_name

            def winfo_children(self):
                return list(self.children)

            def configure(self, **values):
                self.values.append(values)

            def update_idletasks(self):
                return None

            def winfo_reqwidth(self):
                return self.requested_width

            def bind(self, sequence, callback, add=None):
                self.bindings.append((sequence, callback, add))

        class FakeCanvas:
            def __init__(self, *, width, height, content_width=520, content_height=1000):
                self.width = width
                self.height = height
                self.content_width = content_width
                self.content_height = content_height
                self.left = 50
                self.top = 100
                self.x_start = 0.1
                self.y_start = 0.2
                self.calls = []

            def bbox(self, _tag):
                return (0, 0, self.content_width, self.content_height)

            def configure(self, **values):
                self.calls.append(("configure", values))

            def itemconfigure(self, item, **values):
                self.content_width = values.get("width", self.content_width)
                self.calls.append(("itemconfigure", item, values))

            def winfo_width(self):
                return self.width

            def winfo_height(self):
                return self.height

            def winfo_rootx(self):
                return self.left

            def winfo_rooty(self):
                return self.top

            def xview(self):
                return (self.x_start, min(1.0, self.x_start + self.width / self.content_width))

            def yview(self):
                return (self.y_start, min(1.0, self.y_start + self.height / self.content_height))

            def xview_moveto(self, value):
                self.x_start = value
                self.calls.append(("xview_moveto", value))

            def yview_moveto(self, value):
                self.y_start = value
                self.calls.append(("yview_moveto", value))

        class FakeFocus:
            def __init__(self, left, top, width, height):
                self.left = left
                self.top = top
                self.width = width
                self.height = height

            def winfo_rootx(self):
                return self.left

            def winfo_rooty(self):
                return self.top

            def winfo_width(self):
                return self.width

            def winfo_height(self):
                return self.height

        label_a = FakeWidget("Label")
        label_b = FakeWidget("TLabel")
        large_control = FakeWidget("TButton")
        nested = FakeWidget("TFrame", (label_b, large_control))
        host = FakeWidget("Frame", (label_a, nested), requested_width=640)
        canvas = FakeCanvas(width=520, height=260)
        namespace = {
            "tk": SimpleNamespace(TclError=Exception),
            "imitate_game_host": host,
            "imitate_game_canvas": canvas,
            "imitate_game_window": "imitate-game-window",
        }
        focus_inset = next(
            node for node in main.body if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "scroll_focus_inset"
                    for target in node.targets)
        )
        helpers = ast.fix_missing_locations(ast.Module(
            body=[focus_inset] + [definitions[name] for name in (
                "scroll_viewport_extent",
                "update_imitate_game_scroll_region",
                "resize_imitate_game_viewport",
                "reveal_imitate_game_focus",
                "bind_imitate_game_focus_widgets",
            )],
            type_ignores=[],
        ))
        exec(compile(helpers, str(source), "exec"), namespace)

        for width, expected_wrap in ((520, 468), (360, 308), (208, 160)):
            canvas.width = width
            namespace["resize_imitate_game_viewport"](SimpleNamespace(width=width))
            self.assertEqual(label_a.values[-1]["wraplength"], expected_wrap)
            self.assertEqual(label_b.values[-1]["wraplength"], expected_wrap)
            self.assertEqual(canvas.content_width, 640)
            self.assertEqual(canvas.calls[-1], (
                "configure", {"scrollregion": (0, 0, 640, 1000)}
            ))

        canvas.width = 520
        namespace["reveal_imitate_game_focus"](SimpleNamespace(
            widget=FakeFocus(left=540, top=410, width=100, height=40),
        ))
        self.assertAlmostEqual(canvas.x_start, 0.1 + 72 / 640)
        self.assertAlmostEqual(canvas.y_start, 0.292)
        canvas.width = 760
        canvas.height = 600
        previous_view = (canvas.x_start, canvas.y_start)
        namespace["reveal_imitate_game_focus"](SimpleNamespace(
            widget=FakeFocus(left=80, top=180, width=80, height=40),
        ))
        self.assertEqual((canvas.x_start, canvas.y_start), previous_view)

        namespace["bind_imitate_game_focus_widgets"](host)
        self.assertTrue(label_a.bindings)
        self.assertTrue(label_b.bindings)
        self.assertTrue(large_control.bindings)


if __name__ == "__main__":
    unittest.main()


# OpenAI-Codex_SourceCode03

# Signature: OpenAI-Codex_SC01c

# Signature: OpenAI-Codex_SC01e
