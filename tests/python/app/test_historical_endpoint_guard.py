"""Offline contention checks for the real AI review workers. OpenAI-Codex_SourceCode03."""

import ast
from pathlib import Path
from queue import Empty
import sys
from threading import BoundedSemaphore, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import scope_preview as scope
from shadowplayer_worker.providers.ai_assist import HistoricalReviewFailure, HistoricalReviewFailureCode
from shadowplayer_worker.providers.ollama_local import VerifiedLocalModel


class HistoricalEndpointGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(scope.__file__)
        tree = ast.parse(source.read_text(encoding="utf-8"))
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        cls.worker_code = {}
        for kind, parent, names in (
            ("ordinary", "inspect_with_ai", ("report_review_transport_busy", "request_once")),
            ("historical", "request_historical_review", ("request_once",)),
        ):
            owner = next(node for node in ast.walk(main)
                         if isinstance(node, ast.FunctionDef) and node.name == parent)
            definitions = {node.name: node for node in owner.body if isinstance(node, ast.FunctionDef)}
            module = ast.Module(body=[definitions[name] for name in names], type_ignores=[])
            cls.worker_code[kind] = compile(module, str(source), "exec")

    def setUp(self):
        self.now = 10.0
        self.next_token = 0
        self.slots = BoundedSemaphore(3)
        self.endpoint_lock = Lock()
        self.endpoints = set()
        self.gate = scope.OneShotSendGate()
        self.local_key = scope._ai_review_endpoint_key("http://127.0.0.1:11434/api/chat")
        self.other_key = scope._ai_review_endpoint_key("https://fixtures.invalid/api/chat")

    def _worker(self, kind, key, during_transport=None):
        self.next_token += 1
        token = self.next_token
        self.gate.arm(token)
        mailbox = scope.AIRequestMailbox(token, clock=lambda: self.now)
        started_at = self.now
        if kind == "ordinary":
            mailbox.start_review_deadline()
        result = object()

        def inspect(*_args, **kwargs):
            # OpenAI-Codex_SourceCode01: the ordinary fixture uses the original provider arguments.
            if kind == "ordinary":
                self.assertNotIn("local_signal_wait_selection", kwargs)
            self.assertFalse(self.endpoint_lock.locked())
            self.assertIn(key, self.endpoints)
            self.assertIs(kwargs["preflight_is_current"](), True)
            self.assertIs(kwargs["authorize_send"](), True)
            if during_transport is not None:
                during_transport()
            return result

        transport = Mock(side_effect=inspect)
        authorize = Mock(side_effect=lambda *_args, **_kwargs: self.gate.authorize(token))
        client = SimpleNamespace(inspect=transport)
        environment = dict(
            mailbox=mailbox, request_token=token, endpoint_key=key,
            ai_review_endpoint_lock=self.endpoint_lock, ai_review_endpoints=self.endpoints,
            ai_send_gate=self.gate, ai_transport_slots=self.slots,
            request_reading_reference_is_current=lambda: True,
            wait_started_at=started_at, wait_selection=None, monotonic=lambda: self.now,
            historical_request_wait_remaining=scope.historical_request_wait_remaining,
            HistoricalReviewFailure=HistoricalReviewFailure,
            HistoricalReviewFailureCode=HistoricalReviewFailureCode,
            _AI_REVIEW_ENDPOINT_BUSY=scope._AI_REVIEW_ENDPOINT_BUSY,
            image_png=None, prepared_request=object(), prepared=object(), context={},
        )
        if kind == "historical":
            environment.update(
                client=client, worker_request_is_current=lambda: (
                    scope.historical_request_wait_remaining(started_at, self.now) > 0
                ),
                HISTORICAL_REVIEW_PURPOSE="historical_review",
                proof=SimpleNamespace(identity=object(), endpoint="http://127.0.0.1:11434/api/chat"),
                request_permit=SimpleNamespace(authorize_once=authorize), request_snapshot=object(),
                historical_review_epoch=object(), ai_config=object(), ai_local_model_proof=object(),
            )
        else:
            environment.update(
                request_client=client, send_scope_is_current=lambda: not mailbox.deadline_reached(),
                purpose="signal_review", request_local_model_proof=None, local_signal_wait_selection=None,
                VerifiedLocalModel=VerifiedLocalModel, authorize_ai_transport=authorize,
                api=object(), request_target=object(), request_source=object(),
                request_visual_source_is_current=lambda: True,
                ai_review_epoch=SimpleNamespace(current=lambda _ticket: True), review_ticket=object(),
                session=SimpleNamespace(accepts_result=lambda _generation: True),
                scope_generation=1, observation=None, request_config=SimpleNamespace(api_key=""),
                _safe_configured_text=scope._safe_configured_text,
            )
        exec(self.worker_code[kind], environment)
        return SimpleNamespace(
            run=environment["request_once"], mailbox=mailbox, inspect=transport,
            authorize=authorize, result=result, token=token,
        )

    def _assert_drained(self):
        self.assertEqual(self.endpoints, set())
        slots_acquired = [self.slots.acquire(blocking=False) for _ in range(3)]
        for acquired in slots_acquired:
            if acquired:
                self.slots.release()
        self.assertEqual(slots_acquired, [True, True, True])

    def test_timed_out_owner_blocks_same_endpoint_until_its_worker_returns(self):
        for first_kind, second_kind in (
            ("ordinary", "historical"), ("historical", "ordinary"), ("historical", "historical"),
        ):
            with self.subTest(first=first_kind, second=second_kind):
                contenders = []
                endpoints_after_refusal = []

                def while_first_transport_runs():
                    self.now += 31.0
                    self.assertTrue(first.mailbox.cancel())
                    self.gate.revoke(first.token)
                    contender = self._worker(second_kind, self.local_key)
                    contenders.append(contender)
                    contender.run()
                    contender.run()
                    endpoints_after_refusal.append(set(self.endpoints))

                first = self._worker(first_kind, self.local_key, during_transport=while_first_transport_runs)
                first.run()
                first.inspect.assert_called_once()
                first.authorize.assert_called_once()
                self.assertEqual(len(contenders), 1)
                self.assertEqual(endpoints_after_refusal, [{self.local_key}])
                blocked = contenders[0]
                busy_code = (
                    HistoricalReviewFailureCode.CANCELLED_OR_BUSY.value
                    if second_kind == "historical" else scope._AI_REVIEW_ENDPOINT_BUSY
                )
                self.assertEqual(blocked.mailbox.take(), (blocked.token, None, None, busy_code))
                with self.assertRaises(Empty):
                    blocked.mailbox.take()
                with self.assertRaises(Empty):
                    first.mailbox.take()
                self.assertFalse(blocked.mailbox.send_authorized)
                self.assertFalse(self.gate.authorize(blocked.token))
                blocked.inspect.assert_not_called()
                blocked.authorize.assert_not_called()
                self._assert_drained()

                later = self._worker(second_kind, self.local_key)
                later.run()
                self.assertIs(later.mailbox.take()[1], later.result)
                self._assert_drained()

    def test_independent_endpoint_can_finish_without_releasing_the_owner(self):
        completed = []

        def while_first_transport_runs():
            other = self._worker("ordinary", self.other_key)
            other.run()
            completed.append(other.mailbox.take()[1] is other.result)
            self.assertEqual(self.endpoints, {self.local_key})

        first = self._worker("historical", self.local_key, during_transport=while_first_transport_runs)
        first.run()
        self.assertIs(first.mailbox.take()[1], first.result)
        self.assertEqual(completed, [True])
        self._assert_drained()

    def test_missing_endpoint_and_expired_worker_never_begin_transport(self):
        for key, elapsed, expected in (
            (None, 0.0, HistoricalReviewFailureCode.CANCELLED_OR_BUSY),
            (self.local_key, 31.0, HistoricalReviewFailureCode.PRE_SEND_WAIT_LIMIT),
        ):
            with self.subTest(expected=expected):
                request = self._worker("historical", key)
                self.now += elapsed
                request.run()
                self.assertEqual(request.mailbox.take(), (request.token, None, None, expected.value))
                self.assertFalse(request.mailbox.send_authorized)
                request.inspect.assert_not_called()
                request.authorize.assert_not_called()
                self._assert_drained()

    def test_transport_exception_releases_the_endpoint_and_total_slot(self):
        def fail_transport():
            raise HistoricalReviewFailure(HistoricalReviewFailureCode.TRANSPORT_TIMEOUT)

        request = self._worker("historical", self.local_key, during_transport=fail_transport)
        request.run()
        self.assertEqual(request.mailbox.take(), (
            request.token, None, None, HistoricalReviewFailureCode.TRANSPORT_TIMEOUT.value,
        ))
        request.inspect.assert_called_once()
        request.authorize.assert_called_once()
        self._assert_drained()
        later = self._worker("ordinary", self.local_key)
        later.run()
        self.assertIs(later.mailbox.take()[1], later.result)
        self._assert_drained()


if __name__ == "__main__":
    unittest.main()
