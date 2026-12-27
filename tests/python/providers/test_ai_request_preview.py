"""Synthetic request review and dialog lifecycle tests. OpenAI-Codex_SourceCode02."""

import base64
from dataclasses import replace
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.providers.ai_assist import MultimodalClient, ProviderConfig, provider_defaults
from shadowplayer_worker.providers.ai_request_preview import (
    REVIEW_ERROR, RequestReviewError, ReviewEpoch, _REVIEW_COPY, _review_text,
    _show_review, build_request_review, review_ai_request,
)
from shadowplayer_worker.providers.ollama_local import LocalModelIdentity, VerifiedLocalModel

try:
    from PIL import Image
except ImportError:
    Image = None


def png(size=(480, 300), color=(30, 70, 90, 255)):
    with Image.new("RGBA", size, color) as image:
        output = BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()


def config(provider="custom", modality="vision", endpoint=None):
    mode, default = provider_defaults(provider)
    return ProviderConfig(mode=mode, endpoint=endpoint or default, model="sample-model",
                          api_key="synthetic-key-917" if mode == "cloud" else "",
                          provider=provider, modality=modality)


def review_for(client, image, context, purpose="signal_review", **kwargs):
    prepared = client.prepare_request(image, context, purpose=purpose)
    source = ({"source_size": (480, 300), "source_rect": (2, 3, 482, 303),
               "mask_count": 2} if image is not None else {})
    source.update(kwargs)
    return prepared, build_request_review(prepared, image, config=client.config,
                                         context=context, purpose=purpose, **source)


class FakeLocalModelVerifier:
    def __init__(self):
        self.identity = LocalModelIdentity("sample-model", "a" * 64, 1024)
        self.calls = []

    def verify_model(self, endpoint, model, modality, *, expected_identity=None, is_current=None):
        self.calls.append((endpoint, model, modality, expected_identity))
        if (endpoint != provider_defaults("ollama_local")[1] or model != self.identity.name
                or expected_identity != self.identity or is_current is None
                or is_current() is not True):
            raise AssertionError("The synthetic local model preflight was not bound to its request")
        return VerifiedLocalModel(
            self.identity, ("completion", "vision"), modality, endpoint,
        )


def client_for(cfg, transport):
    verifier = FakeLocalModelVerifier() if cfg.provider == "ollama_local" else None
    return MultimodalClient(cfg, transport=transport, local_verifier=verifier), verifier


def inspection_kwargs(client, verifier, authorize_send):
    values = {"authorize_send": authorize_send}
    if client.config.provider == "ollama_local":
        values.update(
            preflight_is_current=lambda: True,
            local_expected_identity=verifier.identity,
            local_expected_endpoint=client.config.endpoint,
        )
    return values


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, limit):
        return self.data[:limit]


class Widget:
    def __init__(self, toolkit, kind, *args, **kwargs):
        self.toolkit, self.kind, self.options = toolkit, kind, kwargs
        self.master = args[0] if args else None
        self.bindings = {}
        self.protocols = {}
        self.destroyed = False
        self.scrolls = []
        self.rooty = 0
        self.height = 200
        self.visible = False
        toolkit.widgets.append(self)

    def grid(self, **_kwargs): self.visible = True
    def grid_remove(self): self.visible = False
    def columnconfigure(self, *_args, **_kwargs): pass
    def rowconfigure(self, *_args, **_kwargs): pass
    def withdraw(self): pass
    def deiconify(self): self.toolkit.shown += 1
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
    def focus_get(self): return self.toolkit.focus
    def canvasy(self, _value): return 0
    def yview_moveto(self, fraction): self.scrolls.append(("move", fraction))
    def yview_scroll(self, amount, unit): self.scrolls.append(("y", amount, unit))
    def xview_scroll(self, amount, unit): self.scrolls.append(("x", amount, unit))
    def create_window(self, *_args, **_kwargs): return 1
    def create_image(self, *_args, **_kwargs): return 2
    def itemconfigure(self, *_args, **_kwargs): pass
    def bbox(self, *_args): return (0, 0, 300, 600)
    def xview(self, *_args): pass
    def yview(self, *_args): pass
    def set(self, *_args): pass
    def focus_set(self): self.toolkit.focus = self
    def insert(self, _pos, text): self.options["text"] = text
    def configure(self, **kwargs): self.options.update(kwargs)
    def bind(self, key, callback): self.bindings[key] = callback
    def protocol(self, key, callback): self.protocols[key] = callback
    def after(self, _delay, callback):
        self.toolkit.timer = callback
        return "timer"
    def after_cancel(self, _timer):
        if self.toolkit.fail_cleanup:
            raise RuntimeError("synthetic cleanup failure")
        self.toolkit.timer = None
    def destroy(self): self.destroyed = True
    def wait_window(self): self.toolkit.drive(self)


class Toolkit:
    def __init__(self, drive, fail_cleanup=False):
        self.drive, self.fail_cleanup = drive, fail_cleanup
        self.widgets, self.shown, self.focus, self.timer = [], 0, None, None
        for kind in ("Toplevel", "Canvas", "Text", "Frame", "Label", "Scrollbar", "Button", "Checkbutton"):
            setattr(self, kind, self.factory(kind))

    @staticmethod
    def BooleanVar(*, master, value):
        return Mock(get=Mock(return_value=value))

    def factory(self, kind):
        return lambda *args, **kwargs: Widget(self, kind, *args, **kwargs)

    def button(self, label):
        return next(w for w in self.widgets if w.kind == "Button" and w.options.get("text") == label)


@unittest.skipIf(Image is None, "Pillow is required for synthetic PNG checks")
class RequestReviewTests(unittest.TestCase):
    def setUp(self):
        # Keep headless lifecycle tests independent of Tk while checking shared tokens.
        self.theme = SimpleNamespace(
            COLORS={"background": "#123456", "border": "#234567", "focus": "#345678",
                    "text": "#456789", "panel": "#56789A"},
            FONT_POINTS={"body": 11}, font_family_for_locale=Mock(return_value="Synthetic font"),
        )
        theme = patch.dict(sys.modules, {"shadowplayer_worker.app.desktop_theme": self.theme})
        theme.start()
        self.addCleanup(theme.stop)
        language = patch("shadowplayer_worker.app.display_language.current", return_value="en-US")
        language.start()
        self.addCleanup(language.stop)

    def test_three_protocols_send_exact_displayed_png(self):
        image = png()
        for provider in ("openai", "anthropic", "ollama_local"):
            for purpose, context in (("signal_review", {"dx": 2, "dy": 8}),
                                     ("scope_reading", {})):
                with self.subTest(provider=provider, purpose=purpose):
                    sent = []
                    payload = ({"text": [], "events": []} if purpose == "scope_reading"
                               else {"text": [], "events": [], "suggestion": None})
                    content = json.dumps(payload)
                    envelope = ({"content": [{"type": "text", "text": content}]}
                                if provider == "anthropic" else
                                {"message": {"content": content}} if provider == "ollama_local"
                                else {"choices": [{"message": {"content": content}}]})

                    def transport(request, **_kwargs):
                        sent.append(request.data)
                        return FakeResponse(json.dumps(envelope).encode())

                    client, verifier = client_for(config(provider), transport)
                    prepared, review = review_for(client, image, context, purpose)
                    client.inspect(image, context, confirmed=True, purpose=purpose,
                                   prepared_request=prepared,
                                   **inspection_kwargs(client, verifier, lambda: True))
                    if verifier is not None:
                        self.assertEqual(len(verifier.calls), 1)
                    self.assertEqual(sent, [prepared.body])
                    self.assertEqual(hashlib.sha256(sent[0]).hexdigest(), review.body_sha256)
                    body = json.loads(sent[0])
                    if provider == "anthropic":
                        encoded = body["messages"][0]["content"][1]["source"]["data"]
                    elif provider == "ollama_local":
                        encoded = body["messages"][1]["images"][0]
                    else:
                        encoded = body["messages"][1]["content"][1]["image_url"]["url"].split(",", 1)[1]
                    self.assertEqual(base64.b64decode(encoded), review.image_png)
                    self.assertEqual(hashlib.sha256(review.image_png).hexdigest(), review.image_sha256)

    def test_text_has_only_bounded_context(self):
        client = MultimodalClient(config("custom", "text"), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, None, {"dx": -2, "dy": 0})
        self.assertEqual(review.context_json, '{"dx":-2.0,"dy":0.0}')
        self.assertIsNone(review.image_png)
        self.assertIsNone(review.source_size)

    def test_text_transport_and_revoked_gate(self):
        for provider in ("openai", "anthropic", "ollama_local"):
            sent = []

            def transport(request, **_kwargs):
                sent.append(request.data)
                content = json.dumps({"suggestion": None})
                envelope = ({"content": [{"type": "text", "text": content}]}
                            if provider == "anthropic" else {"message": {"content": content}}
                            if provider == "ollama_local" else
                            {"choices": [{"message": {"content": content}}]})
                return FakeResponse(json.dumps(envelope).encode())

            with self.subTest(provider=provider):
                client, verifier = client_for(config(provider, "text"), transport)
                prepared, review = review_for(client, None, {"dx": 0})
                with self.assertRaises(PermissionError):
                    client.inspect(None, {"dx": 0}, confirmed=True, prepared_request=prepared,
                                   **inspection_kwargs(client, verifier, lambda: False))
                self.assertEqual(sent, [])
                prepared, review = review_for(client, None, {"dx": 0})
                client.inspect(None, {"dx": 0}, confirmed=True, prepared_request=prepared,
                               **inspection_kwargs(client, verifier, lambda: True))
                self.assertEqual(sent, [prepared.body])
                body = json.loads(sent[0])
                self.assertNotIn("images", body["messages"][-1])
                self.assertIn(review.context_json, body["messages"][-1]["content"])

    def test_invalid_or_changed_facts_fail_with_fixed_message(self):
        client = MultimodalClient(config(), transport=lambda *_a, **_k: self.fail())
        image = png()
        prepared, _ = review_for(client, image, {"dx": 1})
        args = dict(config=client.config, context={"dx": 1}, purpose="signal_review",
                    source_size=(480, 300), source_rect=(0, 0, 480, 300), mask_count=0)
        cases = [
            (replace(prepared, body_sha256="0" * 64), image, {}),
            (replace(prepared, image_sha256="0" * 64), image, {}),
            (prepared, png(color=(5, 6, 7, 255)), {}),
            (prepared, image[:-10], {}), (prepared, image, {"context": {"dx": 2}}),
            (prepared, image, {"context": {"dx": True}}),
            (prepared, image, {"context": {"dx": float("nan")}}),
            (prepared, image, {"purpose": "scope_reading"}),
            (prepared, image, {"mask_count": True}),
            (prepared, image, {"source_rect": (0, 0, 0, 10)}),
            (prepared, image, {"configured_secrets": ("sample-model",)}),
            (prepared, image, {"configured_secrets": ("127.0.0.1",)}),
        ]
        for request, pixels, changes in cases:
            with self.subTest(changes=changes), self.assertRaises(RequestReviewError) as error:
                build_request_review(request, pixels, **(args | changes))
            self.assertEqual(str(error.exception), REVIEW_ERROR)
            self.assertIsNone(error.exception.__cause__)

    def test_custom_endpoint_and_cloud_secret(self):
        cfg = config("custom", "text", "http://127.0.0.1:9000/v1/chat/completions")
        client = MultimodalClient(cfg, transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, None, {"dx": 1})
        self.assertIn("configured by the user", review.endpoint_description)
        cloud = MultimodalClient(config("openai", "text"), transport=lambda *_a, **_k: self.fail())
        prepared, cloud_review = review_for(cloud, None, {"dy": 1})
        self.assertNotIn(cloud.config.api_key, repr(cloud_review))
        with self.assertRaises(RequestReviewError) as error:
            build_request_review(prepared, None, config=cloud.config, context={"dy": 1},
                                 purpose="signal_review", configured_secrets=("sample-model",))
        self.assertNotIn(cloud.config.api_key, str(error.exception))

    def test_resized_masked_png_is_the_only_review_image(self):
        from shadowplayer_worker.perception.scope_reading import prepare_masked_png

        with Image.new("RGBA", (800, 100), (10, 60, 90, 255)) as source:
            with source.copy() as masked:
                masked.paste((0, 0, 0, 255), (0, 0, 200, 100))
                final = prepare_masked_png(masked, mask_applied=True, masks=((0, 0, 200, 100),),
                                           max_bytes=150)
            self.assertEqual(source.getpixel((0, 0)), (10, 60, 90, 255))
        client = MultimodalClient(config(), transport=lambda *_a, **_k: self.fail())
        prepared, review = review_for(client, final.png_bytes, {}, "scope_reading",
                                      source_size=(800, 100), source_rect=(0, 0, 800, 100))
        self.assertEqual(review.image_png, final.png_bytes)
        self.assertEqual(review.image_size, prepared.image_size)
        self.assertTrue(final.resized)

    def test_hidden_alpha_and_fully_masked_source(self):
        from shadowplayer_worker.perception.scope_reading import prepare_masked_png

        with Image.new("RGBA", (32, 16), (123, 45, 67, 0)) as source:
            source.putpixel((20, 4), (20, 30, 40, 255))
            final = prepare_masked_png(source, mask_applied=True, masks=((0, 0, 8, 16),))
            with Image.open(BytesIO(final.png_bytes)) as result:
                self.assertEqual(result.getpixel((0, 0)), (0, 0, 0, 255))
                self.assertEqual(result.getpixel((10, 0)), (0, 0, 0, 0))
            self.assertEqual(source.getpixel((10, 0)), (123, 45, 67, 0))
            with self.assertRaises(ValueError):
                prepare_masked_png(source, mask_applied=True, masks=((0, 0, 32, 16),))

    def test_epoch_reentry_and_reverted_settings(self):
        epoch = ReviewEpoch()
        first = epoch.begin()
        self.assertIsNone(epoch.begin())
        epoch.invalidate()
        second = epoch.begin()
        self.assertFalse(epoch.current(first))
        self.assertFalse(epoch.finish(first))
        self.assertTrue(epoch.current(second))
        self.assertTrue(epoch.finish(second))
        self.assertFalse(epoch.finish(second))

    def test_dialog_cancel_escape_close_send_and_stale(self):
        client = MultimodalClient(config("custom", "text"), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, None, {"dx": 1})
        for action, expected in (("cancel", False), ("escape", False), ("close", False),
                                 ("send", True), ("stale", False), ("cleanup", False)):
            state = [True]

            def drive(window):
                self.assertEqual(tk.focus.options["text"], "Cancel")
                if action == "cancel":
                    tk.button("Cancel").options["command"]()
                elif action == "escape":
                    window.bindings["<Escape>"](None)
                elif action == "close":
                    window.protocols["WM_DELETE_WINDOW"]()
                else:
                    if action == "stale":
                        state[0] = False
                    tk.button("Send this request once").options["command"]()
                    tk.button("Send this request once").options["command"]()

            tk = Toolkit(drive, fail_cleanup=action == "cleanup")
            with self.subTest(action=action):
                self.assertIs(_show_review(None, review, lambda: state[0], tk, tk), expected)

    # OpenAI-Codex_SourceCode02: verify the optional local choice on the real dialog path.
    def test_local_signal_wait_defaults_off_and_uses_the_existing_keyboard_send(self):
        client = MultimodalClient(config("ollama_local", "text"), transport=Mock())
        _, review = review_for(client, None, {"dx": 1})
        cases = (("en-US", False), ("en-US", True), ("en-GB", True),
                 ("zh-HK", True), ("zh-TW", True), ("zh-CN", True))
        for code, selected in cases:
            with self.subTest(code=code, selected=selected):
                approve = Mock(return_value=True)

                def drive(window):
                    choice = next(widget for widget in tk.widgets if widget.kind == "Checkbutton")
                    send = tk.button(_review_text("send", code))
                    cancel = tk.button(_review_text("cancel", code))
                    self.assertIs(tk.focus, cancel)
                    self.assertTrue(choice.visible)
                    self.assertIs(choice.options["takefocus"], True)
                    self.assertIs(choice.options["variable"].get(), False)
                    self.assertEqual(choice.options["text"], _review_text("more_time", code))
                    self.assertTrue(any(
                        widget.kind == "Label" and widget.options.get("text") == _review_text("wait", code)
                        for widget in tk.widgets
                    ))
                    self.assertIs(send.master, cancel.master)
                    self.assertIs(send.master.master, window)
                    viewport = next(widget for widget in tk.widgets if widget.kind == "Canvas")
                    viewport.bindings["<Configure>"](SimpleNamespace(width=300))
                    self.assertEqual(choice.options["wraplength"], 226)
                    self.assertTrue(send.visible and cancel.visible)
                    choice.focus_set()
                    self.assertNotIn("<Return>", window.bindings)
                    approve.assert_not_called()
                    choice.options["variable"].get.return_value = selected
                    send.focus_set()
                    self.assertEqual(send.bindings["<Return>"](SimpleNamespace(widget=send)), "break")

                tk = Toolkit(drive)
                with patch("shadowplayer_worker.app.display_language.current", return_value=code):
                    self.assertIs(_show_review(
                        None, review, lambda: True, tk, tk, on_extend_local_signal=approve,
                    ), True)
                if selected:
                    approve.assert_called_once_with(review)
                    self.assertIs(approve.call_args.args[0], review)
                else:
                    approve.assert_not_called()

    def test_local_signal_wait_rejects_stale_cancelled_or_unapproved_selection(self):
        client = MultimodalClient(config("ollama_local", "text"), transport=Mock())
        _, review = review_for(client, None, {"dx": 1})
        for case in (
            "false", "none", "truthy", "exception", "stale", "current exception",
            "revoked by callback", "cancel", "escape", "window close", "reentrant send",
        ):
            with self.subTest(case=case):
                current = Mock(return_value=True)

                def approve_callback(_review):
                    if case == "exception":
                        raise RuntimeError("Synthetic extension failure")
                    if case == "revoked by callback":
                        current.return_value = False
                    if case == "reentrant send" and approve.call_count == 1:
                        tk.button("Send this request once").options["command"]()
                    return {"false": False, "none": None, "truthy": 1}.get(case, True)

                approve = Mock(side_effect=approve_callback)

                def drive(window):
                    choice = next(widget for widget in tk.widgets if widget.kind == "Checkbutton")
                    choice.options["variable"].get.return_value = True
                    send = tk.button("Send this request once").options["command"]
                    if case == "stale":
                        current.return_value = False
                    elif case == "current exception":
                        current.side_effect = RuntimeError("Synthetic current check failure")
                    if case == "cancel":
                        tk.button("Cancel").options["command"]()
                    elif case == "escape":
                        window.bindings["<Escape>"](None)
                    elif case == "window close":
                        window.protocols["WM_DELETE_WINDOW"]()
                    send()
                    send()

                tk = Toolkit(drive)
                result = _show_review(None, review, current, tk, tk, on_extend_local_signal=approve)
                self.assertIs(result, case == "reentrant send")
                choice = next(widget for widget in tk.widgets if widget.kind == "Checkbutton")
                self.assertIs(choice.options["variable"].get(), True)
                self.assertTrue(next(widget for widget in tk.widgets if widget.kind == "Toplevel").destroyed)
                self.assertIsNone(tk.timer)
                if case in ("stale", "current exception", "cancel", "escape", "window close"):
                    approve.assert_not_called()
                else:
                    approve.assert_called_once_with(review)

    def test_local_signal_wait_callback_is_forwarded_only_for_eligible_reviews(self):
        client = MultimodalClient(config("ollama_local", "text"), transport=Mock())
        _, review = review_for(client, None, {"dx": 1})
        approve = Mock(return_value=True)
        current = Mock(return_value=True)
        for changed, callback in (
            (review, approve), (review, None), (review, True),
            (replace(review, recipient="Custom endpoint"), approve),
            (replace(review, mode="cloud"), approve),
            (replace(review, modality="vision"), approve),
            (replace(review, purpose="scope_reading"), approve),
            (replace(review, image_png=b"synthetic"), approve),
            (replace(review, image_bytes=1), approve),
        ):
            with self.subTest(purpose=changed.purpose, modality=changed.modality, mode=changed.mode), patch(
                "shadowplayer_worker.providers.ai_request_preview._show_review", return_value=False,
            ) as show:
                review_ai_request(None, changed, is_current=current, on_extend_local_signal=callback)
                show.assert_called_once()
                expected = (
                    {"on_extend_local_signal": approve} if changed is review and callback is approve else {}
                )
                self.assertEqual(show.call_args.kwargs, {"make_historical_wait_selection": None, **expected})

    def test_historical_review_keeps_its_own_wait_selection_when_local_extension_is_supplied(self):
        client = MultimodalClient(config("ollama_local", "text"), transport=Mock())
        _, review = review_for(client, None, {"dx": 1, "dy": 2}, purpose="historical_review")
        token = object()
        historical = Mock(return_value=token)
        local = Mock(return_value=True)

        def drive(_window):
            choice, = (widget for widget in tk.widgets if widget.kind == "Checkbutton")
            self.assertIs(choice.options["variable"].get(), False)
            choice.options["variable"].get.return_value = True
            tk.button("Send this request once").options["command"]()

        tk = Toolkit(drive)
        self.assertIs(_show_review(
            None, review, lambda: True, tk, tk, make_historical_wait_selection=historical,
            on_extend_local_signal=local,
        ), token)
        historical.assert_called_once_with(review, True)
        local.assert_not_called()

    def test_invalidated_review_never_opens(self):
        client = MultimodalClient(config("custom", "text"), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, None, {})
        tk = Toolkit(lambda _window: self.fail())
        self.assertFalse(_show_review(None, review, lambda: False, tk, tk))
        self.assertEqual(tk.shown, 0)
        self.assertEqual(tk.widgets, [])

    def test_image_fit_zoom_and_display_failure(self):
        client = MultimodalClient(config(), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, png(), {"dx": 1})
        for fail_display in (False, True):
            sizes = []

            class FakeImageTk:
                @staticmethod
                def PhotoImage(image, **_kwargs):
                    if fail_display:
                        raise RuntimeError("synthetic display failure")
                    sizes.append(image.size)
                    return object()

            def drive(window):
                picture = next(w for w in tk.widgets if w.kind == "Canvas"
                               and "<Configure>" in w.bindings
                               and "xscrollcommand" in w.options)
                picture.bindings["<Configure>"](None)
                if fail_display:
                    self.assertTrue(window.destroyed)
                    tk.button("Send this request once").options["command"]()
                    return
                tk.button("View at 1:1").options["command"]()
                tk.button("Fit image").options["command"]()
                tk.button("Send this request once").options["command"]()

            tk = Toolkit(drive)
            with self.subTest(fail_display=fail_display):
                result = _show_review(None, review, lambda: True, tk, tk, (Image, FakeImageTk))
                self.assertIs(result, not fail_display)
                if not fail_display:
                    self.assertLess(sizes[0][0], 480)
                    self.assertEqual(sizes[1], (480, 300))
                    self.assertEqual(sizes[0], sizes[2])

    def test_recipient_and_mode_disclosures_are_visible_without_secrets(self):
        image = png()
        cases = (("custom", "text", "signal_review"),
                 ("ollama_local", "vision", "signal_review"),
                 ("openai", "vision", "scope_reading"))
        for provider, modality, purpose in cases:
            with self.subTest(provider=provider, modality=modality, purpose=purpose):
                client = MultimodalClient(config(provider, modality), transport=lambda *_a, **_k: self.fail())
                pixels = image if modality == "vision" else None
                context = {} if purpose == "scope_reading" else {"dx": 1, "dy": 2}
                _, review = review_for(client, pixels, context, purpose)

                shown = []

                def drive(_window):
                    shown.append("\n".join(w.options.get("text", "") for w in tk.widgets if w.kind == "Label"))
                    tk.button("Cancel").options["command"]()

                tk = Toolkit(drive)
                tools = (Image, SimpleNamespace(PhotoImage=lambda *_a, **_k: object()))
                self.assertFalse(_show_review(None, review, lambda: True, tk, tk, tools))
                self.assertEqual(len(shown), 1)
                labels = shown[0]
                for phrase in ("Authentication, when required, is sent in a header",
                               "does not save API keys in exports, files or logs",
                               "does not switch providers automatically"):
                    self.assertIn(phrase, labels)
                if client.config.mode == "cloud":
                    self.assertIn("Cloud requests may incur charges", labels)
                else:
                    self.assertIn("local service may forward data", labels)
                    self.assertIn("cannot verify its forwarding settings", labels)
                if provider == "ollama_local":
                    self.assertIn("Check the cloud setting in Ollama", labels)
                    self.assertIn("does not change that setting", labels)
                if purpose == "scope_reading":
                    for phrase in ("one authorized masked image", "Earlier images and comparison summaries",
                                   "may miss or misread details", "cannot suggest an action"):
                        self.assertIn(phrase, labels)
                else:
                    self.assertIn("current numeric offsets", labels)
                    self.assertIn("OCR text or input history" if modality == "text" else
                                  "OCR text and input history", labels)
                if modality == "text":
                    self.assertIn("No image will be sent", labels)
                if client.config.api_key:
                    self.assertNotIn(client.config.api_key, labels)

    def test_dialog_poll_closes_on_revocation(self):
        client = MultimodalClient(config("custom", "text"), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, None, {"dx": 0})
        epoch = ReviewEpoch()
        token = epoch.begin()

        def drive(window):
            epoch.invalidate()
            epoch.begin()
            tk.timer()
            self.assertTrue(window.destroyed)
            tk.button("Send this request once").options["command"]()

        tk = Toolkit(drive)
        self.assertFalse(_show_review(None, review, lambda: epoch.current(token), tk, tk))

    def test_focused_actions_alone_handle_enter(self):
        # OpenAI-Codex_SourceCode02: Enter outside the action buttons must be inert.
        client = MultimodalClient(config("custom", "text"), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, None, {"dx": 1})
        for action, expected in (("send", True), ("cancel", False), ("escape", False)):
            def drive(window):
                cancel = tk.button("Cancel")
                send = tk.button("Send this request once")
                self.assertNotIn("<Return>", window.bindings)
                self.assertNotIn("<KP_Enter>", window.bindings)
                self.assertIs(tk.focus, cancel)
                self.assertEqual(send.bindings["<Return>"](SimpleNamespace(widget=send)), "break")
                self.assertFalse(window.destroyed)
                if action == "send":
                    send.focus_set()
                    send.bindings["<Return>"](SimpleNamespace(widget=send))
                elif action == "cancel":
                    cancel.bindings["<KP_Enter>"](SimpleNamespace(widget=cancel))
                else:
                    send.focus_set()
                    window.bindings["<Escape>"](SimpleNamespace(widget=send))

            tk = Toolkit(drive)
            with self.subTest(action=action):
                self.assertIs(_show_review(None, review, lambda: True, tk, tk), expected)

    def test_keyboard_navigation_and_focus_return(self):
        client = MultimodalClient(config(), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, png(), {"dx": 1})

        class FakeImageTk:
            @staticmethod
            def PhotoImage(_image, **_kwargs):
                return object()

        def drive(window):
            picture = next(w for w in tk.widgets if w.kind == "Canvas"
                           and "xscrollcommand" in w.options)
            self.assertEqual(picture.options["background"], self.theme.COLORS["background"])
            self.assertEqual(picture.options["highlightbackground"], self.theme.COLORS["border"])
            self.assertEqual(picture.options["highlightcolor"], self.theme.COLORS["focus"])
            self.assertEqual(picture.options["highlightthickness"], 1)
            self.assertTrue(picture.options["takefocus"])
            viewport = next(w for w in tk.widgets if w.kind == "Canvas" and w is not picture)
            self.assertEqual(viewport.options["background"], self.theme.COLORS["background"])
            self.assertEqual(viewport.options["highlightbackground"], self.theme.COLORS["border"])
            self.assertEqual(viewport.options["highlightcolor"], self.theme.COLORS["focus"])
            self.assertEqual(viewport.options["highlightthickness"], 1)
            self.assertTrue(viewport.options["takefocus"])
            viewport.itemconfigure = Mock()
            viewport.bindings["<Configure>"](SimpleNamespace(width=300))
            viewport.itemconfigure.assert_called_once_with(1, width=298)
            viewport.focus_set()
            self.assertIs(tk.focus, viewport)
            self.assertEqual(window.bindings["<Next>"](SimpleNamespace(widget=viewport)), "break")
            self.assertEqual(viewport.scrolls[-1], ("y", 1, "pages"))
            content = picture.master.master
            content.height = 800
            picture.rooty, picture.height = 400, 100
            window.bindings["<FocusIn>"](SimpleNamespace(widget=picture))
            self.assertEqual(viewport.scrolls[-1], ("move", .3775))
            self.assertEqual(window.bindings["<Next>"](SimpleNamespace(widget=picture)), "break")
            self.assertEqual(viewport.scrolls[-1], ("y", 1, "pages"))
            context = next(w for w in tk.widgets if w.kind == "Text")
            self.assertIsNone(window.bindings["<Prior>"](SimpleNamespace(widget=context)))
            self.assertIsNone(picture.bindings["<Right>"](None))
            tk.button("View at 1:1").options["command"]()
            self.assertEqual(picture.bindings["<Right>"](None), "break")
            self.assertEqual(picture.bindings["<Down>"](None), "break")
            self.assertEqual(picture.scrolls[-2:], [("x", 1, "units"), ("y", 1, "units")])
            window.bindings["<MouseWheel>"](SimpleNamespace(widget=picture, delta=120))
            self.assertEqual(viewport.scrolls[-1], ("y", -1, "units"))
            window.bindings["<Escape>"](None)
            before = list(picture.scrolls)
            picture.bindings["<Left>"](None)
            window.bindings["<FocusIn>"](SimpleNamespace(widget=picture))
            self.assertEqual(picture.scrolls, before)

        tk = Toolkit(drive)
        parent = Widget(tk, "Frame")
        prior = Widget(tk, "Button", parent)
        prior.focus_set()
        self.assertFalse(_show_review(parent, review, lambda: True, tk, tk, (Image, FakeImageTk)))
        self.assertIs(tk.focus, prior)

    def test_review_hierarchy_and_technical_details_toggle(self):
        client = MultimodalClient(config(), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, png(), {"dx": 1})

        class FakeImageTk:
            @staticmethod
            def PhotoImage(_image, **_kwargs):
                return object()

        def drive(window):
            detail_label = next(w for w in tk.widgets if w.kind == "Label"
                                and "Request body SHA-256" in w.options.get("text", ""))
            details = detail_label.master
            self.assertFalse(details.visible)
            visible_text = "\n".join(w.options.get("text", "") for w in tk.widgets
                                     if w.kind == "Label" and w.master is not details)
            for value in (review.recipient, review.endpoint, review.model, "Signal Catch review",
                          "Request size:", "Final masked PNG"):
                self.assertIn(value, visible_text)
            self.assertNotIn(review.body_sha256, visible_text)
            self.assertNotIn(review.image_sha256, visible_text)
            picture = next(w for w in tk.widgets if w.kind == "Canvas"
                           and "xscrollcommand" in w.options)
            picture.bindings["<Configure>"](None)
            tk.button("Show technical details").options["command"]()
            self.assertTrue(details.visible)
            tk.button("Hide technical details").options["command"]()
            self.assertFalse(details.visible)
            tk.button("Cancel").options["command"]()

        tk = Toolkit(drive)
        self.assertFalse(_show_review(None, review, lambda: True, tk, tk, (Image, FakeImageTk)))

    def test_review_uses_shared_locale_font_and_safe_fallback(self):
        client = MultimodalClient(config("custom", "text"), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, None, {"dx": 1})
        for unavailable in (False, True):
            self.theme.font_family_for_locale.reset_mock()
            self.theme.font_family_for_locale.side_effect = RuntimeError("synthetic font failure") if unavailable else None

            def drive(window):
                self.theme.font_family_for_locale.assert_called_once_with(window, "zh-TW")
                expected = "TkDefaultFont" if unavailable else ("Synthetic font", 11)
                labels = [w for w in tk.widgets if w.kind == "Label" and "font" in w.options]
                self.assertTrue(labels)
                self.assertTrue(all(w.options["font"] == expected for w in labels))
                tk.button(_review_text("cancel", "zh-TW")).options["command"]()

            tk = Toolkit(drive)
            with self.subTest(unavailable=unavailable), patch(
                    "shadowplayer_worker.app.display_language.current", return_value="zh-TW"):
                self.assertFalse(_show_review(None, review, lambda: True, tk, tk))

    def test_review_copy_has_all_languages_and_preserves_request_values(self):
        for key, values in _REVIEW_COPY.items():
            self.assertEqual(len(values), 5)
            for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
                self.assertTrue(_review_text(key, code))
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            volume = _review_text("volume", code).format(123, 456)
            self.assertIn("123", volume)
            self.assertIn("456", volume)

        client = MultimodalClient(config("custom", "text"), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, None, {"dx": 1})

        def drive(_window):
            labels = "\n".join(w.options.get("text", "") for w in tk.widgets if w.kind == "Label")
            self.assertIn(review.endpoint, labels)
            self.assertIn(review.model, labels)
            self.assertIn(_review_text("recipient", "zh-HK"), labels)
            tk.button(_review_text("cancel", "zh-HK")).options["command"]()

        tk = Toolkit(drive)
        with patch("shadowplayer_worker.app.display_language.current", return_value="zh-HK"):
            self.assertFalse(_show_review(None, review, lambda: True, tk, tk))

    def test_nested_wait_and_unexpected_close_cannot_send(self):
        client = MultimodalClient(config("custom", "text"), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, None, {})
        nested = Toolkit(lambda _window: self.fail())

        def drive(window):
            self.assertFalse(_show_review(None, review, lambda: True, nested, nested))
            self.assertEqual(nested.widgets, [])
            window.destroy()

        tk = Toolkit(drive)
        self.assertFalse(_show_review(None, review, lambda: True, tk, tk))
        tk.button("Send this request once").options["command"]()
        self.assertIsNone(tk.timer)
        fresh = Toolkit(lambda _window: fresh.button("Cancel").options["command"]())
        self.assertFalse(_show_review(None, review, lambda: True, fresh, fresh))

    def test_send_before_image_render_is_rejected(self):
        client = MultimodalClient(config(), transport=lambda *_a, **_k: self.fail())
        _, review = review_for(client, png(), {"dx": 1})
        tk = Toolkit(lambda _window: tk.button("Send this request once").options["command"]())
        self.assertFalse(_show_review(None, review, lambda: True, tk, tk, (Image, object())))


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
