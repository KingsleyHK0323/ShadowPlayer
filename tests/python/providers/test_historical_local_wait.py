"""Offline checks for one-request local historical wait choices. OpenAI-Codex."""
# Signature: OpenAI-Codex_SourceCode02

import hashlib
from http.client import HTTPMessage
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.providers.ai_assist import (
    HISTORICAL_REVIEW_PURPOSE, HistoricalReviewFailure,
    HistoricalReviewFailureCode, MAX_RESPONSE_BYTES, MAX_TIMEOUT_SECONDS, MultimodalClient,
    ProviderConfig, provider_defaults,
)
from shadowplayer_worker.providers.ai_request_preview import (
    _show_review, build_request_review,
)
from shadowplayer_worker.providers.historical_review import (
    HISTORICAL_WAIT_DEFAULT_APP_SECONDS,
    HISTORICAL_WAIT_DEFAULT_TRANSPORT_SECONDS,
    HISTORICAL_WAIT_EXTENDED_APP_SECONDS,
    HISTORICAL_WAIT_EXTENDED_TRANSPORT_SECONDS,
    HistoricalRequestPermit, HistoricalRequestSnapshot,
    HistoricalWaitSelection, historical_wait_app_limit,
)
from shadowplayer_worker.learning.learning_review import ReviewedExample
from shadowplayer_worker.app.learning_comparison_ui import build_comparison_dataset
from shadowplayer_worker.providers.historical_review import prepare_historical_review
from shadowplayer_worker.providers.ollama_local import (
    LocalModelIdentity, OllamaLocalClient, VerifiedLocalModel,
)
from shadowplayer_worker.app.scope_preview import (
    AIRequestMailbox, OneShotSendGate, historical_request_wait_remaining,
)


class _Response:
    def __init__(self, data, *, include_content_type=True):
        # OpenAI-Codex_SourceCode03: model the default Ollama HTTP response.
        self.data = data
        self.status = 200
        self.headers = HTTPMessage()
        if include_content_type:
            self.headers.add_header("Content-Type", "application/json; charset=utf-8")
        self.headers.add_header("Content-Length", str(len(data)))
        self.closed = False
        self.read_limits = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.closed = True
        return False

    def read(self, limit):
        self.read_limits.append(limit)
        return self.data[:limit]


class _Verifier:
    def __init__(self, proof):
        self.proof = proof
        self.calls = []

    def verify_model(self, endpoint, model, modality, *, expected_identity=None, is_current=None):
        self.calls.append((endpoint, model, modality))
        if (endpoint != self.proof.endpoint or model != self.proof.identity.name
                or modality != "text" or expected_identity is not self.proof.identity
                or is_current is None or is_current() is not True):
            raise AssertionError("The synthetic local model proof was not current")
        return self.proof


def _state(transport=None, *, proof_capabilities=("completion",)):
    examples = tuple(
        ReviewedExample(
            f"sample-{index + 1:04d}",
            (float(index * 100), float(12 + index * 9), float(20 + index % 4),
             -1 if index % 2 == 0 else 1),
            "manual_keyboard", round_completed=True,
        )
        for index in range(16)
    )
    dataset = build_comparison_dataset(examples, ("sample-0016",))[0]
    plan = prepare_historical_review(dataset, examples, "sample-0002")
    mode, endpoint = provider_defaults("ollama_local")
    config = ProviderConfig(
        mode, endpoint, "synthetic-local-model",
        provider="ollama_local", modality="text",
    )
    identity = LocalModelIdentity(config.model, "a" * 64, 1024)
    proof = VerifiedLocalModel(identity, tuple(proof_capabilities), "text", endpoint)
    verifier = _Verifier(proof)
    client = MultimodalClient(
        config, transport=transport, local_verifier=verifier,
    )
    context = plan.context()
    prepared = client.prepare_request(
        None, context, purpose=HISTORICAL_REVIEW_PURPOSE,
    )
    review = build_request_review(
        prepared, None, config=config, context=context,
        purpose=HISTORICAL_REVIEW_PURPOSE,
    )
    epoch = __import__("shadowplayer_worker.providers.ai_request_preview", fromlist=["ReviewEpoch"]).ReviewEpoch()
    epoch_token = epoch.begin()
    snapshot = HistoricalRequestSnapshot(
        1, 17, epoch_token, plan, config, proof,
        prepared.context_json, prepared.body_sha256,
    )
    permit = HistoricalRequestPermit(snapshot)
    return {
        "examples": examples, "plan": plan, "config": config, "proof": proof,
        "verifier": verifier, "client": client, "context": context,
        "prepared": prepared, "review": review, "epoch": epoch,
        "snapshot": snapshot, "permit": permit,
    }


def _selection(state, *, extended, started_at=100.0):
    pending = state["permit"].select_wait(
        state["snapshot"], state["review"], state["epoch"],
        state["config"], state["proof"], extended=extended,
    )
    if pending is None:
        return None, None
    active = state["permit"].activate_wait(
        pending, state["snapshot"], state["review"], state["epoch"],
        state["config"], state["proof"], started_at,
    )
    return pending, active


class _FakeVar:
    def __init__(self, value=False):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class _Widget:
    def __init__(self, toolkit, kind, *args, **kwargs):
        self.toolkit = toolkit
        self.kind = kind
        self.options = kwargs
        self.master = args[0] if args else None
        self.bindings = {}
        self.protocols = {}
        self.destroyed = False
        self.grid_visible = False
        self.height = 200
        self.rooty = 0
        toolkit.widgets.append(self)

    def grid(self, **_kwargs): self.grid_visible = True
    def grid_remove(self): self.grid_visible = False
    def columnconfigure(self, *_args, **_kwargs): pass
    def rowconfigure(self, *_args, **_kwargs): pass
    def withdraw(self): pass
    def deiconify(self): pass
    def title(self, *_args): pass
    def transient(self, *_args): pass
    def geometry(self, *_args): pass
    def minsize(self, *_args): pass
    def winfo_screenwidth(self): return 500
    def winfo_screenheight(self): return 400
    def winfo_width(self): return 300
    def winfo_height(self): return self.height
    def winfo_rooty(self): return self.rooty

    def winfo_toplevel(self):
        widget = self
        while widget.master is not None and widget.kind != "Toplevel":
            widget = widget.master
        return widget

    def canvasy(self, _value): return 0
    def yview_moveto(self, *_args): pass
    def yview_scroll(self, *_args): pass
    def xview_scroll(self, *_args): pass
    def create_window(self, *_args, **_kwargs): return 1
    def create_image(self, *_args, **_kwargs): return 2
    def itemconfigure(self, *_args, **_kwargs): pass
    def bbox(self, *_args): return (0, 0, 300, 600)
    def xview(self, *_args): pass
    def yview(self, *_args): pass
    def set(self, *_args): pass
    def focus_set(self): self.toolkit.focus = self

    def focus_get(self):
        return self.toolkit.focus

    def insert(self, _position, text):
        self.options["inserted_text"] = text

    def configure(self, **kwargs):
        self.options.update(kwargs)

    def bind(self, key, callback):
        self.bindings[key] = callback

    def protocol(self, key, callback):
        self.protocols[key] = callback

    def after(self, _delay, callback):
        self.toolkit.timer = callback
        return "timer"

    def after_cancel(self, _timer):
        self.toolkit.timer = None

    def destroy(self):
        self.destroyed = True

    def wait_window(self):
        self.toolkit.drive(self)


class _Toolkit:
    def __init__(self, drive):
        self.drive = drive
        self.widgets = []
        self.focus = None
        self.timer = None
        for kind in (
                "Toplevel", "Canvas", "Text", "Frame", "Label", "Scrollbar",
                "Button", "Checkbutton"):
            setattr(self, kind, self._factory(kind))

    def _factory(self, kind):
        return lambda *args, **kwargs: _Widget(self, kind, *args, **kwargs)

    def BooleanVar(self, *, master=None, value=False):
        return _FakeVar(value)

    def button(self, label):
        return next(
            widget for widget in self.widgets
            if widget.kind == "Button" and widget.options.get("text") == label
        )

    def checkbutton(self, label):
        return next(
            widget for widget in self.widgets
            if widget.kind == "Checkbutton" and widget.options.get("text") == label
        )


class HistoricalLocalWaitTests(unittest.TestCase):
    def test_fixed_budgets_are_bound_to_the_post_confirmation_monotonic_start(self):
        self.assertEqual(MAX_TIMEOUT_SECONDS, 20)
        for extended, transport_limit, app_limit in (
                (False, 20, 30.0), (True, 60, 70.0)):
            state = _state()
            pending, active = _selection(state, extended=extended)
            with self.subTest(extended=extended):
                self.assertIs(type(pending), HistoricalWaitSelection)
                self.assertIs(type(active), HistoricalWaitSelection)
                self.assertEqual(active.transport_timeout_seconds, transport_limit)
                self.assertEqual(active.app_wait_limit_seconds, app_limit)
                self.assertEqual(active.started_at, 100.0)
                self.assertEqual(historical_wait_app_limit(active), app_limit)
                self.assertEqual(historical_request_wait_remaining(100.0, 100.0, active), app_limit)
                self.assertEqual(
                    historical_request_wait_remaining(100.0, 100.0 + app_limit - 0.25, active),
                    0.25,
                )
                self.assertEqual(historical_request_wait_remaining(100.0, 100.0 + app_limit, active), 0.0)
                self.assertEqual(historical_request_wait_remaining(100.0, 99.0, active), 0.0)
                self.assertEqual(historical_request_wait_remaining(101.0, 101.0, active), 0.0)
                self.assertEqual(historical_request_wait_remaining(100.0, 100.0, pending), 0.0)
        state = _state()
        for invalid in (1, 0, None):
            self.assertIsNone(state["permit"].select_wait(
                state["snapshot"], state["review"], state["epoch"],
                state["config"], state["proof"], extended=invalid,
            ))
        with self.assertRaises(ValueError):
            HistoricalWaitSelection(object(), None, None, None, None, 60, 70.0, 100.0)

    def test_request_preview_creates_only_the_clicked_local_wait_choice(self):
        outputs = []
        payloads = []
        disclosures = []
        for extended, action in ((False, "send"), (True, "send"), (True, "cancel"), (True, "stale")):
            state = _state()
            payloads.append(state["prepared"].body)
            current = [True]
            created = []

            def make_choice(review, selected_extension):
                created.append((review, selected_extension))
                return state["permit"].select_wait(
                    state["snapshot"], review, state["epoch"],
                    state["config"], state["proof"], extended=selected_extension,
                )

            def drive(_window):
                labels = "\n".join(
                    widget.options.get("text", "")
                    for widget in toolkit.widgets if widget.kind == "Label"
                )
                disclosures.append(labels)
                check = toolkit.checkbutton(
                    "Allow more time for this local request only",
                )
                self.assertFalse(check.options["variable"].get())
                self.assertTrue(check.grid_visible)
                self.assertEqual(check.master.kind, "Frame")
                self.assertEqual(check.master.master.kind, "Canvas")
                self.assertTrue(any(widget.kind == "Frame" and widget.master is check.master
                                    and not widget.grid_visible for widget in toolkit.widgets))
                if action == "cancel":
                    check.options["variable"].set(True)
                    toolkit.button("Cancel").options["command"]()
                else:
                    check.options["variable"].set(extended)
                    if action == "stale":
                        current[0] = False
                    send = toolkit.button("Send this request once")
                    send.options["command"]()
                    send.options["command"]()

            toolkit = _Toolkit(drive)
            with patch("shadowplayer_worker.app.display_language.current", return_value="en-US"):
                output = _show_review(
                    None, state["review"], lambda: current[0], toolkit, toolkit,
                    make_historical_wait_selection=make_choice,
                )
            outputs.append(output)
            if action == "send":
                self.assertIs(type(output), HistoricalWaitSelection)
                self.assertEqual(output.transport_timeout_seconds, 60 if extended else 20)
                self.assertEqual(output.app_wait_limit_seconds, 70.0 if extended else 30.0)
                self.assertEqual(created, [(state["review"], extended)])
            else:
                self.assertFalse(output)
                self.assertEqual(created, [])
        self.assertEqual(outputs[0].started_at, None)
        self.assertEqual(payloads[0], payloads[1])
        self.assertEqual(
            hashlib.sha256(payloads[0]).hexdigest(),
            hashlib.sha256(payloads[1]).hexdigest(),
        )
        for labels in disclosures:
            self.assertIn("20-second transport timeout", labels)
            self.assertIn("30-second app wait", labels)
            self.assertIn("60 seconds for transport", labels)
            self.assertIn("70 seconds for the app", labels)
            self.assertIn("may already have reached the local service", labels)
            self.assertIn("will not retry", labels)

    def test_client_uses_choice_only_for_the_bound_historical_transport(self):
        sent = []

        def transport(request, *, timeout):
            sent.append((request.data, timeout))
            content = json.dumps({
                "suggestion": {"action": "left", "reason": "Synthetic reason.", "confidence": 0.9},
            })
            envelope = {
                "model": "synthetic-local-model",
                "message": {"role": "assistant", "content": content},
                "done": True,
            }
            return _Response(json.dumps(envelope).encode("utf-8"))

        body_hashes = []
        metadata_counts = []
        for extended in (False, True):
            state = _state(transport)
            _pending, active = _selection(state, extended=extended, started_at=200.0)
            mailbox = AIRequestMailbox(state["snapshot"].request_token)
            gate = OneShotSendGate()
            self.assertTrue(mailbox.claim_worker())
            gate.arm(state["snapshot"].request_token)

            def current():
                return (
                    state["permit"].current(
                        state["snapshot"], state["epoch"], state["config"],
                        state["proof"], wait_selection=active,
                    )
                    and state["permit"].wait_selection_current(
                        active, state["snapshot"], state["review"], state["epoch"],
                        state["config"], state["proof"],
                    )
                    and historical_request_wait_remaining(200.0, 200.0, active) > 0
                )

            def authorize():
                return mailbox.authorize_send(lambda: state["permit"].authorize_once(
                    state["snapshot"], state["epoch"], state["config"], state["proof"],
                    gate, wait_selection=active,
                ))

            result = state["client"].inspect(
                None, state["context"], confirmed=True,
                purpose=HISTORICAL_REVIEW_PURPOSE,
                prepared_request=state["prepared"],
                preflight_is_current=current,
                local_expected_identity=state["proof"].identity,
                local_expected_endpoint=state["proof"].endpoint,
                authorize_send=authorize,
                historical_wait_selection=active,
            )
            self.assertIsNotNone(result.suggestion)
            self.assertTrue(mailbox.send_authorized)
            self.assertFalse(state["permit"].authorize_once(
                state["snapshot"], state["epoch"], state["config"], state["proof"],
                gate, wait_selection=active,
            ))
            body_hashes.append(hashlib.sha256(sent[-1][0]).hexdigest())
            metadata_counts.append(len(state["verifier"].calls))
            self.assertEqual(state["verifier"].calls[0], (
                state["config"].endpoint, state["config"].model, "text",
            ))
        self.assertEqual([timeout for _body, timeout in sent], [20, 60])
        self.assertEqual(body_hashes[0], body_hashes[1])
        self.assertEqual(metadata_counts, [1, 1])
        self.assertEqual(MAX_TIMEOUT_SECONDS, 20)
        from shadowplayer_worker.providers import ollama_local
        self.assertEqual(ollama_local.MAX_TIMEOUT_SECONDS, 3.0)
        for body, _timeout in sent:
            payload = json.loads(body)
            self.assertNotIn("timeout", payload)
            self.assertNotIn("wait", payload)

    def test_real_ollama_verifier_accepts_multiple_capabilities_with_extended_wait(self):
        cases = (
            (("completion", "tools"), None, None),
            (
                ("completion", "tools"),
                HistoricalReviewFailureCode.RESPONSE_UNVERIFIED,
                "A local reply arrived, but its identity or format could not be verified.",
            ),
            (
                ("tools",),
                HistoricalReviewFailureCode.PRE_SEND_MODEL_REQUIRED_CAPABILITY_MISSING,
                "The selected local model does not support a required capability for this request. "
                "No chat request was sent.",
            ),
            (
                ("completion", "tools", "tools"),
                HistoricalReviewFailureCode.PRE_SEND_MODEL_METADATA_INVALID,
                "The local endpoint returned invalid or unsupported model metadata, or exceeded a response limit. "
                "No chat request was sent.",
            ),
        )
        private_detail = "synthetic-private-show-detail"
        for capabilities, expected_error, expected_message in cases:
            missing_content_type = expected_error is HistoricalReviewFailureCode.RESPONSE_UNVERIFIED
            send_expected = expected_error is None or missing_content_type
            proof_capabilities = capabilities if send_expected else ("completion",)
            state = _state(proof_capabilities=proof_capabilities)
            metadata_calls = []
            sent = []
            responses = []
            identity = state["proof"].identity

            def metadata_transport(url, body, timeout, response_limit):
                if url.endswith("/api/tags"):
                    metadata_calls.append(("tags", timeout))
                    self.assertIsNone(body)
                    payload = {"models": [{
                        "name": identity.name,
                        "model": identity.name,
                        "digest": identity.digest,
                        "size": identity.size,
                        "details": {},
                    }]}
                    return json.dumps(payload, separators=(",", ":")).encode("utf-8")
                if url.endswith("/api/show"):
                    metadata_calls.append(("show", timeout))
                    self.assertEqual(
                        json.loads(body.decode("utf-8")),
                        {"model": identity.name},
                    )
                    payload = {"capabilities": list(capabilities)}
                    if expected_error is not None:
                        payload["ignored_info"] = private_detail
                    return json.dumps(payload, separators=(",", ":")).encode("utf-8")
                raise AssertionError("Unexpected metadata route")

            state["client"]._local_verifier = OllamaLocalClient(
                transport=metadata_transport,
            )

            def chat_transport(request, *, timeout):
                sent.append((request.data, timeout))
                self.assertEqual(request.full_url, state["config"].endpoint)
                self.assertEqual(request.data, state["prepared"].body)
                content = json.dumps({
                    "suggestion": {
                        "action": "left",
                        "reason": "Synthetic reason.",
                        "confidence": 0.9,
                    },
                })
                envelope = {
                    "model": state["config"].model,
                    "message": {"role": "assistant", "content": content},
                    "done": True,
                }
                response = _Response(
                    json.dumps(envelope).encode("utf-8"), include_content_type=not missing_content_type,
                )
                responses.append(response)
                return response

            state["client"]._transport = chat_transport
            _pending, active = _selection(state, extended=True, started_at=200.0)
            self.assertIs(type(active), HistoricalWaitSelection)
            self.assertEqual(active.transport_timeout_seconds, 60)
            self.assertEqual(active.app_wait_limit_seconds, 70.0)
            self.assertEqual(historical_wait_app_limit(active), 70.0)
            self.assertEqual(
                historical_request_wait_remaining(200.0, 200.0, active),
                70.0,
            )

            mailbox = AIRequestMailbox(state["snapshot"].request_token)
            gate = OneShotSendGate()
            self.assertTrue(mailbox.claim_worker())
            gate.arm(state["snapshot"].request_token)

            def current():
                return (
                    state["permit"].current(
                        state["snapshot"], state["epoch"], state["config"],
                        state["proof"], wait_selection=active,
                    )
                    and state["permit"].wait_selection_current(
                        active, state["snapshot"], state["review"],
                        state["epoch"], state["config"], state["proof"],
                    )
                    and historical_request_wait_remaining(
                        200.0, 200.0, active,
                    ) > 0
                )

            def authorize():
                return mailbox.authorize_send(lambda: (
                    current()
                    and state["permit"].authorize_once(
                        state["snapshot"], state["epoch"], state["config"],
                        state["proof"], gate, wait_selection=active,
                    )
                ))

            authorizer = Mock(side_effect=authorize)

            # OpenAI-Codex_SourceCode02: Only this synthetic inspection enables the provider.
            @patch("shadowplayer_worker.providers.AI_ASSIST_AVAILABLE", True)
            def inspect_once():
                return state["client"].inspect(
                    None, state["context"], confirmed=True,
                    purpose=HISTORICAL_REVIEW_PURPOSE,
                    prepared_request=state["prepared"],
                    preflight_is_current=current,
                    local_expected_identity=identity,
                    local_expected_endpoint=state["proof"].endpoint,
                    authorize_send=authorizer,
                    historical_wait_selection=active,
                )

            with self.subTest(capabilities=capabilities, missing_content_type=missing_content_type):
                if expected_error is None:
                    result = inspect_once()
                    self.assertEqual(result.suggestion.action, "left")
                else:
                    with self.assertRaises(HistoricalReviewFailure) as raised:
                        inspect_once()
                    self.assertIs(raised.exception.code, expected_error)
                    message = str(raised.exception)
                    self.assertEqual(message, expected_message)
                    self.assertTrue(raised.exception.__suppress_context__)
                    for private in (private_detail, identity.name, identity.digest, state["proof"].endpoint):
                        self.assertNotIn(private, message)

                if send_expected:
                    authorizer.assert_called_once_with()
                    self.assertTrue(mailbox.send_authorized)
                    self.assertFalse(state["permit"].authorize_once(
                        state["snapshot"], state["epoch"], state["config"],
                        state["proof"], gate, wait_selection=active,
                    ))
                    self.assertEqual(len(sent), 1)
                    self.assertEqual(sent[0][1], 60)
                    self.assertEqual(
                        hashlib.sha256(sent[0][0]).hexdigest(),
                        state["prepared"].body_sha256,
                    )
                    self.assertEqual(len(responses), 1)
                    self.assertTrue(responses[0].closed)
                    expected_reads = [] if missing_content_type else [MAX_RESPONSE_BYTES + 1]
                    self.assertEqual(responses[0].read_limits, expected_reads)
                else:
                    authorizer.assert_not_called()
                    self.assertFalse(mailbox.send_authorized)
                    self.assertEqual(sent, [])
                self.assertEqual(
                    metadata_calls,
                    [("tags", 3.0), ("show", 3.0)],
                )

    def test_wrong_type_changed_preview_and_revocation_fail_before_transport(self):
        calls = []
        state = _state(lambda *_args, **_kwargs: calls.append(True))
        _pending, active = _selection(state, extended=True, started_at=300.0)
        for raw in (True, 60, 70.0):
            with self.subTest(raw=raw), self.assertRaises(HistoricalReviewFailure) as error:
                state["client"].inspect(
                    None, state["context"], confirmed=True,
                    purpose=HISTORICAL_REVIEW_PURPOSE,
                    prepared_request=state["prepared"],
                    preflight_is_current=lambda: True,
                    local_expected_identity=state["proof"].identity,
                    local_expected_endpoint=state["proof"].endpoint,
                    authorize_send=lambda: True,
                    historical_wait_selection=raw,
                )
            self.assertIs(error.exception.code, HistoricalReviewFailureCode.PRE_SEND_INVALID)
        changed_context = dict(state["context"])
        changed_context["dx"] += 1
        changed = state["client"].prepare_request(
            None, changed_context, purpose=HISTORICAL_REVIEW_PURPOSE,
        )
        with self.assertRaises(HistoricalReviewFailure) as error:
            state["client"].inspect(
                None, changed_context, confirmed=True,
                purpose=HISTORICAL_REVIEW_PURPOSE,
                prepared_request=changed,
                preflight_is_current=lambda: True,
                local_expected_identity=state["proof"].identity,
                local_expected_endpoint=state["proof"].endpoint,
                authorize_send=lambda: True,
                historical_wait_selection=active,
            )
        self.assertIs(error.exception.code, HistoricalReviewFailureCode.PRE_SEND_INVALID)
        state["permit"].revoke()
        with self.assertRaises(HistoricalReviewFailure) as error:
            state["client"].inspect(
                None, state["context"], confirmed=True,
                purpose=HISTORICAL_REVIEW_PURPOSE,
                prepared_request=state["prepared"],
                preflight_is_current=lambda: True,
                local_expected_identity=state["proof"].identity,
                local_expected_endpoint=state["proof"].endpoint,
                authorize_send=lambda: True,
                historical_wait_selection=active,
            )
        self.assertIs(error.exception.code, HistoricalReviewFailureCode.PRE_SEND_INVALID)
        self.assertEqual(calls, [])

    def test_scope_wires_the_same_token_through_preview_worker_send_and_poll(self):
        source_path = Path(__file__).resolve().parents[3] / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py"
        tree = __import__("ast").parse(source_path.read_text(encoding="utf-8"))
        main = next(node for node in tree.body
                    if isinstance(node, __import__("ast").FunctionDef)
                    and node.name == "main")
        request = next(node for node in __import__("ast").walk(main)
                       if isinstance(node, __import__("ast").FunctionDef)
                       and node.name == "request_historical_review")
        nested = {node.name: node for node in __import__("ast").walk(request)
                  if isinstance(node, __import__("ast").FunctionDef)}
        self.assertIn("make_historical_wait_selection", ast_source(nested["make_historical_wait_selection"]))
        worker = ast_source(nested["worker_request_is_current"])
        self.assertIn("wait_selection", worker)
        self.assertIn("historical_request_wait_remaining", worker)
        self.assertNotIn("review_tree", worker)
        self.assertNotIn("root.", worker)
        once = ast_source(nested["request_once"])
        self.assertIn("historical_wait_selection=wait_selection", once)
        self.assertIn("wait_selection=wait_selection", once)
        self.assertIn("historical_request_wait_remaining", once)
        scope_nested = {
            node.name: node for node in __import__("ast").walk(main)
            if isinstance(node, __import__("ast").FunctionDef)
        }
        poll_source = ast_source(scope_nested["poll_historical_request"])
        self.assertIn("wait_selection", poll_source)
        deadline_call = next(
            node for node in __import__("ast").walk(scope_nested["poll_historical_request"])
            if isinstance(node, __import__("ast").Call)
            and isinstance(node.func, __import__("ast").Name)
            and node.func.id == "historical_request_wait_remaining"
        )
        self.assertIsInstance(deadline_call.args[2], __import__("ast").Name)
        self.assertEqual(deadline_call.args[2].id, "wait_selection")
        take_line = next(
            node.lineno for node in __import__("ast").walk(scope_nested["poll_historical_request"])
            if isinstance(node, __import__("ast").Call)
            and isinstance(node.func, __import__("ast").Attribute)
            and node.func.attr == "take"
        )
        self.assertLess(deadline_call.lineno, take_line)
        schedule_source = ast_source(scope_nested["schedule_historical_request_poll"])
        self.assertIn("wait_selection", schedule_source)


def ast_source(node):
    import ast
    return ast.unparse(node)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_SourceCode03
