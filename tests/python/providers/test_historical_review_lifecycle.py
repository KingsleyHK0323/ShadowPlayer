"""Synthetic historical review timeout and reentry. OpenAI-Codex_SourceCode04, OpenAI-Codex_SourceCode02."""

import ast
import json
from pathlib import Path
from queue import Empty, Queue
from threading import BoundedSemaphore, Event, Lock, Thread
import unittest
from unittest.mock import Mock, patch

from tests.python.providers import test_historical_review as fixtures

from shadowplayer_worker.app import scope_preview as scope
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.providers import ai_assist
from shadowplayer_worker.providers.historical_review import (
    HISTORICAL_WAIT_DEFAULT_APP_SECONDS,
    HistoricalReviewPlan,
    HistoricalWaitSelection,
)


def _historical_callbacks(state):
    names = {
        "historical_binding_is_current", "historical_local_configuration_is_current",
        "update_historical_controls", "_selected_historical_row_is_current",
        "_finish_historical_request", "schedule_historical_request_poll",
        "poll_historical_request", "request_historical_review",
    }
    # Use the same callback extraction as the existing headless app tests.
    path = Path(scope.__file__)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
    functions = [node for node in main.body if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in functions} != names:
        raise AssertionError("A production historical review callback is missing")
    for function in functions:
        shared_names = {
            name for node in function.body if isinstance(node, ast.Nonlocal)
            for name in node.names
        }
        # Nested callbacks must use the same globals as their extracted parent.
        # Keep nonlocals that still bind to a local variable in that parent.
        for callback in (node for node in ast.walk(function) if isinstance(node, ast.FunctionDef)):
            for index, node in enumerate(callback.body):
                if not isinstance(node, ast.Nonlocal) or not shared_names.intersection(node.names):
                    continue
                if not shared_names.issuperset(node.names):
                    raise AssertionError("A callback mixes local and shared nonlocal bindings")
                callback.body[index] = ast.copy_location(ast.Global(names=node.names), node)
    namespace = {**vars(scope), **state}
    program = ast.Module(body=functions, type_ignores=[])
    exec(compile(ast.fix_missing_locations(program), str(path), "exec"), namespace)
    return namespace


class _Timer:
    def __init__(self):
        self.now = 100.0
        self.callbacks = {}
        self._next_id = 0

    def monotonic(self):
        return self.now

    def after(self, _delay, callback):
        self._next_id += 1
        self.callbacks[self._next_id] = callback
        return self._next_id

    def after_cancel(self, callback_id):
        self.callbacks.pop(callback_id, None)

    def deliver(self):
        (callback_id,) = self.callbacks
        callback = self.callbacks.pop(callback_id)
        callback()
        return callback


class HistoricalReviewLifecycleTests(unittest.TestCase):
    def test_timeout_discards_late_reply_and_retry_requires_fresh_confirmation(self):
        fixture = fixtures.HistoricalReviewTests()
        examples = fixture._examples()
        dataset = fixture._dataset(examples)
        model = PlayStyle()
        for example in examples:
            model.record(*example.row)
        self.assertTrue(model.train())
        model_rows = scope.learning_model_row_snapshot(model)
        self.assertTrue(scope.learning_export_rows_align(model_rows[1], model_rows[2], examples))
        ledger = ai_assist.ReviewLedger()
        mode, endpoint = ai_assist.provider_defaults("ollama_local")
        config = ai_assist.ProviderConfig(
            mode, endpoint, "synthetic-local-model", provider="ollama_local", modality="text",
        )
        identity = fixtures.LocalModelIdentity(config.model, "a" * 64, 1234)
        verifier = fixtures._LocalVerifier(identity)
        proof = fixtures.VerifiedLocalModel(identity, ("completion",), "text", endpoint)
        timer = _Timer()
        entered_transport = Event()
        release_transport = Event()
        transport_calls = []
        completed_replies = []
        workers = []

        def as_thread(*, target, daemon):
            worker = Thread(target=target, daemon=daemon)
            workers.append(worker)
            return worker

        def join_worker(worker):
            worker.join(timeout=5)
            self.assertFalse(worker.is_alive(), "The synthetic transport worker did not finish")

        def release_and_join():
            release_transport.set()
            for worker in workers:
                if worker.ident is not None:
                    join_worker(worker)

        self.addCleanup(release_and_join)

        def transport(request, *, timeout):
            transport_calls.append((request.full_url, timeout))
            first = len(transport_calls) == 1
            if first:
                entered_transport.set()
                if not release_transport.wait(timeout=10):
                    raise TimeoutError("The synthetic transport was not released")
            action = "left" if first else "right"
            reply = {
                "model": config.model, "done": True,
                "message": {"role": "assistant", "content": json.dumps({
                    "suggestion": {"action": action, "reason": "Synthetic direction.", "confidence": .9},
                })},
            }
            completed_replies.append(action)
            return fixtures._Response(json.dumps(reply).encode("utf-8"))

        choices = iter(("confirm", "cancel", "replay", "confirm"))
        previews = []
        selections = []

        def review_request(parent, review, *, is_current, make_historical_wait_selection):
            self.assertIs(parent, timer)
            self.assertTrue(is_current())
            self.assertIsNone(review.image_png)
            previews.append(review)
            choice = next(choices)
            if choice == "cancel":
                return False
            if choice == "replay":
                return selections[0]
            selection = make_historical_wait_selection(review, False)
            self.assertIs(type(selection), HistoricalWaitSelection)
            selections.append(selection)
            return selection

        holdout = object()
        scope_content = ".learning_content"
        state = _historical_callbacks(dict(
            AI_ASSIST_AVAILABLE=True,  # OpenAI-Codex_SourceCode02: Isolated synthetic callback only.
            root=timer, monotonic=timer.monotonic, Thread=as_thread,
            Queue=Queue, Empty=Empty,
            MultimodalClient=lambda config: ai_assist.MultimodalClient(
                config, transport=transport, local_verifier=verifier,
            ),
            ProviderConfig=ai_assist.ProviderConfig, VerifiedLocalModel=fixtures.VerifiedLocalModel,
            HistoricalRequestPermit=fixtures.HistoricalRequestPermit,
            HistoricalRequestSnapshot=fixtures.HistoricalRequestSnapshot,
            HistoricalReviewPlan=HistoricalReviewPlan, HistoricalWaitSelection=HistoricalWaitSelection,
            HistoricalReviewFailure=ai_assist.HistoricalReviewFailure,
            HistoricalReviewFailureCode=ai_assist.HistoricalReviewFailureCode,
            historical_review_failure_message=ai_assist.historical_review_failure_message,
            HISTORICAL_REVIEW_PURPOSE=ai_assist.HISTORICAL_REVIEW_PURPOSE,
            prepare_historical_review=fixtures.prepare_historical_review,
            validate_historical_suggestion=fixtures.validate_historical_suggestion,
            build_request_review=fixtures.build_request_review, review_ai_request=review_request,
            current_configured_secrets=lambda: (),
            model=model, ai_reviews=ledger, review_examples=examples,
            learning_tabs=Mock(**{"select.return_value": scope_content}),
            learning_content=scope_content, active_page="learning_data",
            review_tree=Mock(**{"selection.return_value": ("sample-0002",)}),
            historical_comparison_dataset=dataset, historical_comparison_examples=examples,
            historical_comparison_examples_digest=scope.typed_export_state_digest(examples),
            historical_comparison_model=model,
            historical_comparison_model_digest=scope.typed_export_state_digest(model_rows),
            historical_comparison_holdout=holdout, comparison_holdout_snapshot=holdout,
            ai_config=config, ai_local_model_proof=proof, ai_request_serial=0,
            ai_send_gate=scope.OneShotSendGate(), ai_transport_slots=BoundedSemaphore(1),
            ai_review_endpoint_lock=Lock(), ai_review_endpoints=set(),
            historical_review_epoch=fixtures.ReviewEpoch(), historical_review_generation=0,
            historical_review_busy=False, historical_review_busy_kind=None,
            historical_review_mailbox=None, historical_request_permit=None,
            historical_review_plan=None, historical_review_suggestion=None,
            historical_suggestion_adopted=False, historical_comparison_result=None,
            historical_review_after=None, historical_review_status=Mock(), historical_suggestion_text=Mock(),
            historical_request_button=Mock(), historical_adopt_button=Mock(),
            historical_reject_button=Mock(), historical_export_button=Mock(),
            update_ai_buttons=Mock(),
            comparison_busy=False, export_operation_active=[False], teach_round_busy=False,
            teach_round_active=False, learning_change_busy=[False], ai_worker_busy=False,
            ai_review_busy=False,
        ))
        request = state["request_historical_review"]
        self.assertTrue(state["historical_binding_is_current"]())

        with patch.object(ai_assist, "build_opener", side_effect=AssertionError("Real network is forbidden")):
            request()
            self.assertTrue(entered_transport.wait(timeout=5))
            mailbox = state["historical_review_mailbox"]
            self.assertTrue(mailbox.send_authorized)
            self.assertEqual(len(previews), 1)
            self.assertEqual(len(workers), 1)
            endpoint_key = scope._ai_review_endpoint_key(endpoint)
            self.assertEqual(state["ai_review_endpoints"], {endpoint_key})

            timer.now += HISTORICAL_WAIT_DEFAULT_APP_SECONDS - .1
            timer.deliver()
            self.assertTrue(state["historical_review_busy"])
            timer.now = 100.0 + HISTORICAL_WAIT_DEFAULT_APP_SECONDS
            stale_poll = timer.deliver()
            state["historical_review_status"].set.assert_called_with(
                ai_assist.historical_review_failure_message(ai_assist.HistoricalReviewFailureCode.WAIT_LIMIT)
                + " No result will be used.",
            )
            self.assertFalse(state["historical_review_busy"])
            self.assertIsNone(state["historical_review_mailbox"])
            self.assertIsNone(state["historical_request_permit"])
            self.assertEqual(state["ai_review_endpoints"], {endpoint_key})

            request()
            state["historical_review_status"].set.assert_called_with(
                ai_assist.historical_review_failure_message(
                    ai_assist.HistoricalReviewFailureCode.CANCELLED_OR_BUSY,
                ),
            )
            self.assertEqual(len(previews), 1)
            self.assertEqual(len(workers), 1)
            self.assertEqual(len(transport_calls), 1)

            release_transport.set()
            join_worker(workers[0])
            self.assertEqual(completed_replies, ["left"])
            self.assertEqual(state["ai_review_endpoints"], set())
            with self.assertRaises(Empty):
                mailbox.take()
            self.assertIsNone(state["historical_review_suggestion"])
            self.assertFalse(timer.callbacks)

            # Declining a new review or returning the old genuine selection cannot send.
            for preview_count in (2, 3):
                request()
                self.assertEqual(len(previews), preview_count)
                self.assertEqual(len(workers), 1)
                self.assertEqual(len(transport_calls), 1)
                self.assertFalse(state["historical_review_busy"])
                self.assertFalse(timer.callbacks)

            request()
            self.assertEqual(len(previews), 4)
            self.assertIsNot(previews[-1], previews[0])
            self.assertIsNot(selections[-1], selections[0])
            self.assertEqual(len(workers), 2)
            self.assertNotEqual(state["historical_review_mailbox"].request_token, mailbox.request_token)
            join_worker(workers[1])
            active_poll = state["historical_review_after"]
            stale_poll()
            self.assertEqual(state["historical_review_after"], active_poll)
            self.assertIsNone(state["historical_review_suggestion"])
            timer.deliver()

        self.assertEqual(completed_replies, ["left", "right"])
        self.assertEqual(transport_calls, [(endpoint, 20), (endpoint, 20)])
        self.assertEqual(len(verifier.calls), 2)
        self.assertEqual(state["historical_review_suggestion"].action, "right")
        self.assertFalse(state["historical_review_busy"])
        self.assertIsNone(state["historical_review_mailbox"])
        self.assertFalse(state["ai_review_endpoints"])
        self.assertFalse(timer.callbacks)
        self.assertIsNone(state["historical_comparison_result"])
        self.assertFalse(state["historical_suggestion_adopted"])
        self.assertIs(state["model"], model)
        self.assertEqual(scope.learning_model_row_snapshot(model), model_rows)
        self.assertIs(state["review_examples"], examples)
        self.assertIs(state["ai_reviews"], ledger)
        self.assertFalse(ledger.records)
