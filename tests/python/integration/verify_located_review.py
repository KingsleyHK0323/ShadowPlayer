"""Hosted Tk checks for the located-action panel and worker. OpenAI-Codex_SourceCode03."""

from __future__ import annotations

from contextlib import closing
from dataclasses import replace
from time import monotonic


_LANGUAGES = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
_SOURCES = ("keyboard", "mouse", "controller")
# Independent expectations for the labels and exact neutral-value presentation.
_CAPTIONS = {
    "en-US": ("Review taught actions", "Keyboard", "Mouse", "Controller",
              "Controller\nDemonstrated neutral value: 0\nSupporting examples: 2"),
    "en-GB": ("Review taught actions", "Keyboard", "Mouse", "Controller",
              "Controller\nDemonstrated neutral value: 0\nSupporting examples: 2"),
    "zh-HK": ("檢視已教動作", "鍵盤", "滑鼠", "控制器", "控制器\n示範的中立值：0\n支持此結果的示範數：2"),
    "zh-TW": ("檢視已教動作", "鍵盤", "滑鼠", "控制器", "控制器\n示範的中立值：0\n支持此結果的示範數：2"),
    "zh-CN": ("查看已教动作", "键盘", "鼠标", "控制器", "控制器\n示范的中立值：0\n支持此结果的示范数：2"),
}
_SIZE = (160, 96)
_ANCHOR = (8 / 160, 8 / 96, 40 / 160, 40 / 96)
_BOX = (88, 40, 120, 72)
_AREA = (80, 32, 136, 80)
_MASK = (56, 8, 72, 24)
_WAIT_SECONDS = 4.0


class _HostedReviewError(RuntimeError):
    """The shell driver can report a fixed failure code without raw exception data."""


def _require(condition, code):
    if not condition:
        raise _HostedReviewError(code)


def _models_and_frame():
    from PIL import Image, ImageDraw
    from shadowplayer_worker.teaching.visual_teaching import (
        VisualExample, VisualTeachingModel, extract_masked_region_feature,
    )

    with (closing(Image.new("RGB", (32, 32), (20, 20, 20))) as primary,
          closing(Image.new("RGB", (32, 32), (215, 225, 225))) as secondary):
        draw = ImageDraw.Draw(primary)
        draw.rectangle((13, 3, 18, 28), fill=(244, 150, 40))
        draw.rectangle((3, 13, 28, 18), fill=(244, 150, 40))
        ImageDraw.Draw(secondary).rectangle((0, 0, 15, 31), fill=(20, 50, 200))
        first = extract_masked_region_feature(primary, mask_applied=True)
        second = extract_masked_region_feature(secondary, mask_applied=True)
        rows = tuple(
            VisualExample(index + 1, first, 1, "synthetic mark", index * 20, 1, value, _ANCHOR, source)
            for index, (source, value) in enumerate(
                (("keyboard", -1.0), ("keyboard", -1.0), ("mouse", 0.25), ("mouse", 0.25),
                 ("controller", 0.0), ("controller", 0.0)),
            )
        ) + tuple(
            VisualExample(index + 7, second, 2, "synthetic stripe", index * 20, 2, None, _ANCHOR, "no_action")
            for index in range(2)
        )
        models = (
            VisualTeachingModel.fit(rows),
            VisualTeachingModel.fit((*rows[:4], *rows[6:])),
            VisualTeachingModel.fit((rows[0], replace(rows[1], action=1.0), *rows[2:])),
        )
        frame = Image.new("RGB", _SIZE, (40, 40, 40))
        try:
            frame.paste(primary, _BOX[:2])
            left, top, right, bottom = _MASK
            ImageDraw.Draw(frame).rectangle((left, top, right - 1, bottom - 1), fill=(0, 0, 0))
        except Exception:
            frame.close()
            raise
    return models, frame


def _descendant(widget, ancestor):
    while widget is not None:
        if widget is ancestor:
            return True
        widget = getattr(widget, "master", None)
    return False


class _Probe:
    def __init__(self, parent, image):
        from _tkinter import ALL_EVENTS, DONT_WAIT
        import tkinter as tk
        from tkinter import ttk
        from shadowplayer_worker.app import monitor_ui
        from shadowplayer_worker.app.located_action_panel import LocatedActionPanel
        from shadowplayer_worker.app.located_action_review import LocatedActionReview
        from shadowplayer_worker.app.visual_frame_search_ui import FrameSearchOutcome, make_frame_search_snapshot

        self.parent = parent
        self.root = parent.winfo_toplevel()
        self.tk = tk
        self.ttk = ttk
        self.bind_reveal = monitor_ui.bind_reveal
        self.bind_scrollregion = monitor_ui.bind_review_scrollregion
        self.make_snapshot = make_frame_search_snapshot
        self.outcome = FrameSearchOutcome("supported", "Synthetic location", _BOX, 2, 0.0, 0.1, 10, 7, 7)
        self.active = False
        self.panel_type = LocatedActionPanel
        self.review = LocatedActionReview()
        self.image = image
        self.all_events = ALL_EVENTS
        self.ready_events = ALL_EVENTS | DONT_WAIT
        self.overlay = None
        self.panel = None
        self.bound = set()
        self.started = []
        self.cancel_count = 0
        self.callback_failed = False
        self.deadline = monotonic() + _WAIT_SECONDS
        self.saved_focus = self.root.focus_displayof()
        self.ticket = None
        self.selection = object()

    def mount(self):
        _require(self.parent.winfo_viewable() and self.parent.winfo_width() >= 300
                 and self.parent.winfo_height() >= 180, "LOCATED_HOST_SIZE")
        _require(self.root.grab_current() is None, "LOCATED_HOST_GRAB")
        self.overlay = self.ttk.Frame(self.parent)
        self.overlay.place(x=0, y=0, width=min(320, self.parent.winfo_width()),
                           height=min(216, self.parent.winfo_height()))
        self.canvas = self.tk.Canvas(self.overlay, borderwidth=0, highlightthickness=0,
                                     xscrollincrement=1, yscrollincrement=1)
        self.canvas.pack(fill="both", expand=True)
        self.body = self.ttk.Frame(self.canvas)
        self.body.columnconfigure(0, weight=1)
        item = self.canvas.create_window(0, 0, window=self.body, anchor="nw")

        def resize(event):
            self.canvas.itemconfigure(item, width=event.width)

        self.bind_scrollregion(self.canvas, self.body, item)

        self.canvas.bind("<Configure>", resize, add="+")
        self.origin = self.ttk.Button(self.body, text="Focus start", takefocus=True)
        self.origin.grid(row=0, column=0, sticky="w")
        self.ttk.Frame(self.body, height=204).grid(row=1, column=0)
        self.settle()

    def fail_callback(self, *_error):
        self.callback_failed = True

    def check_budget(self):
        _require(not self.callback_failed, "LOCATED_TK_CALLBACK")
        _require(monotonic() < self.deadline, "LOCATED_HOST_TIMEOUT")

    def settle(self):
        self.check_budget()
        while self.root.tk.dooneevent(self.ready_events):
            self.check_budget()
        self.check_budget()

    def wait(self, ready, code):
        self.check_budget()
        while not ready():
            _require(monotonic() < self.deadline, code)
            if not self.root.tk.dooneevent(self.ready_events):
                wake = self.overlay.after(5, lambda: None)
                try:
                    self.root.tk.dooneevent(self.all_events)
                finally:
                    self.overlay.after_cancel(wake)
            _require(not self.callback_failed, "LOCATED_TK_CALLBACK")
        self.check_budget()

    def reveal(self, widget):
        self.bound.add(widget)
        self.bind_reveal(widget, self.canvas)

    def install(self, locale, model):
        if self.panel is not None:
            self.review.cancel()
            self.panel.frame.destroy()
        self.bound.clear()
        self.ticket = None
        self.source = None
        self.model = model
        self.snapshot = self.make_snapshot(
            source_generation=1, source=self, scope_revision=1, page_revision=1, frame_id=1,
            captured_at_ms=0, masked_frame=self.image, masks=(_MASK,), project_slot=1,
            project=self.body, model=model, label_id=1, search_region=_AREA, selection_identity=id(self.selection),
        )
        self.panel = self.panel_type(
            self.body, locale=lambda: locale, on_review=self.start, on_cancel=self.cancel,
            on_reveal=self.reveal,
        )
        self.panel.frame.grid(row=6, column=0, sticky="ew")
        self.active = True
        self.panel.set_available(True)
        self.canvas.yview_moveto(0)
        self.settle()

    def start(self, source):
        if not self.active or source not in _SOURCES or self.ticket is not None or self.review.busy:
            return False
        with closing(self.image.copy()) as masked:
            self.ticket = self.review.start(self.snapshot, self.outcome, masked, self.model, source)
        self.source = source
        self.started.append(source)
        return True

    def cancel(self):
        self.review.cancel()
        self.ticket = None
        self.cancel_count += 1

    def inside(self, widget):
        x, y = widget.winfo_rootx(), widget.winfo_rooty()
        left, top = self.canvas.winfo_rootx(), self.canvas.winfo_rooty()
        return (widget.winfo_viewable() == 1 and left <= x and top <= y
                and x + widget.winfo_width() <= left + self.canvas.winfo_width()
                and y + widget.winfo_height() <= top + self.canvas.winfo_height())

    def body_extent_is_current(self):
        bounds = self.canvas.tk.splitlist(self.canvas.cget("scrollregion"))
        return (self.body.winfo_viewable() == 1 and len(bounds) == 4
                and int(bounds[3]) == self.body.winfo_reqheight())

    def tab_to(self, widget):
        self.canvas.yview_moveto(0)
        self.origin.focus_set()
        self.settle()
        _require(self.root.focus_displayof() is self.origin, "LOCATED_FOCUS_START")
        for _ in range(8):
            before = self.root.focus_displayof()
            _require(_descendant(before, self.body), "LOCATED_FOCUS_LEFT")
            if before is widget:
                style = self.ttk.Style(widget)
                spec = style.lookup(str(widget.cget("style")) or widget.winfo_class(), "font") or "TkDefaultFont"
                text_width = max(int(widget.tk.call("font", "measure", spec, line))
                                 for line in str(widget.cget("text")).split("\n"))
                _require(widget in self.bound and self.inside(widget) and text_width <= widget.winfo_width(),
                         "LOCATED_FOCUS_CLIPPED")
                return
            before.event_generate("<KeyPress-Tab>", when="tail")
            self.wait(lambda: self.root.focus_displayof() is not before, "LOCATED_TAB_TIMEOUT")
            self.settle()
        raise _HostedReviewError("LOCATED_TAB_TARGET")

    def open_panel(self):
        initial_starts = len(self.started)
        self.tab_to(self.panel.toggle)
        self.panel.toggle.invoke()
        self.settle()
        _require(len(self.started) == initial_starts and self.ticket is None, "LOCATED_AUTO_START")
        _require(set(self.panel.source_buttons) == set(_SOURCES), "LOCATED_SOURCE_SET")
        _require(all(widget.winfo_viewable() == 1 for widget in self.panel.source_buttons.values()),
                 "LOCATED_SOURCE_VISIBILITY")

    def activate(self, source):
        button = self.panel.source_buttons[source]
        self.tab_to(button)
        previous_detail = str(self.panel.detail.cget("text"))
        before = len(self.started)
        button.invoke()
        self.settle()
        _require(self.ticket is not None and self.started[before:] == [source], "LOCATED_REVIEW_NOT_STARTED")
        cancel = _cancel_control(self.panel)
        _require(self.root.focus_displayof() is cancel and cancel in self.bound and self.inside(cancel),
                 "LOCATED_CANCEL_FOCUS")
        _require(not previous_detail or str(self.panel.detail.cget("text")) != previous_detail,
                 "LOCATED_OLD_RESULT_VISIBLE")
        return self.ticket

    def finish(self):
        token, result = self.ticket, None

        def ready():
            nonlocal result
            result = self.review.poll(token, self.snapshot, self.outcome, self.source)
            return result is not None

        self.wait(ready, "LOCATED_REVIEW_TIMEOUT")
        self.ticket = None
        _require(self.active, "LOCATED_PRESENT_REVOKED")
        self.panel.finish(result)
        self.settle()
        _require(self.root.focus_displayof() is self.panel.source_buttons[result.source],
                 "LOCATED_FINISH_FOCUS")
        self.canvas.yview_moveto(1)
        self.settle()
        _require(self.inside(self.panel.detail), "LOCATED_DETAIL_CLIPPED")
        # The result can arrive before the worker exits. OpenAI-Codex_SourceCode03
        self.wait(lambda: not self.review.busy, "LOCATED_FINISH_WORKER")
        return result, str(self.panel.detail.cget("text"))

    def destroy(self):
        self.review.cancel()
        if self.overlay is None:
            return
        try:
            if (self.saved_focus is not None and self.saved_focus.winfo_viewable()
                    and _descendant(self.root.focus_displayof(), self.overlay)):
                self.saved_focus.focus_set()
        finally:
            self.overlay.destroy()


def _check_result(probe, source, status, count, value, expected_detail):
    probe.activate(source)
    result, detail = probe.finish()
    _require((result.status, result.source, result.support_count, result.value) == (status, source, count, value),
             "LOCATED_RESULT_VALUE")
    _require((value is None or type(result.value) is float) and detail == expected_detail,
             "LOCATED_RESULT_TEXT")
    return result


def _caption(widget):
    # Tk may wrap visible button text without changing its words.
    return "".join(str(widget.cget("text")).split())


def _check_locales(probe, model):
    for locale in _LANGUAGES:
        toggle, *sources, neutral = _CAPTIONS[locale]
        probe.install(locale, model)
        _require(_caption(probe.panel.toggle) == "".join(toggle.split()), "LOCATED_TOGGLE_CAPTION")
        probe.open_panel()
        for source, caption in zip(_SOURCES, sources, strict=True):
            _require(_caption(probe.panel.source_buttons[source]) == "".join(caption.split()),
                     "LOCATED_SOURCE_CAPTION")
        if locale == "en-US":
            _check_result(probe, "keyboard", "supported", 2, -1.0,
                          "Keyboard\nDemonstrated value: -1.0\nSupporting examples: 2")
            _check_result(probe, "mouse", "supported", 2, 0.25,
                          "Mouse\nDemonstrated value: 0.25\nSupporting examples: 2")
        _check_result(probe, "controller", "supported", 2, 0.0, neutral)
        probe.panel.set_available(True)
        _require(str(probe.panel.detail.cget("text")) == neutral, "LOCATED_AVAILABILITY_RESET")


def _buttons(widget):
    for child in widget.winfo_children():
        if child.winfo_class() == "TButton" and child.winfo_viewable() == 1:
            yield child
        yield from _buttons(child)


def _cancel_control(panel):
    controls = [widget for widget in _buttons(panel.frame) if widget.winfo_name() == "cancel"]
    _require(len(controls) == 1 and controls[0].instate(("!disabled",)), "LOCATED_CANCEL_CONTROL")
    return controls[0]


def _check_cleanup(probe, model):
    probe.install("en-US", model)
    probe.open_panel()
    ticket = probe.activate("keyboard")
    original_requests = tuple(probe.started)
    _require(all(button.instate(("disabled",)) for button in probe.panel.source_buttons.values()),
             "LOCATED_BUSY_CONTROLS")
    probe.panel.source_buttons["mouse"].invoke()
    _require(tuple(probe.started) == original_requests and probe.ticket == ticket, "LOCATED_REENTERED")

    cancel = _cancel_control(probe.panel)
    _require(_caption(cancel) == "Cancelreview", "LOCATED_CANCEL_TEXT")
    cancel_count = probe.cancel_count
    cancel.invoke()
    probe.settle()
    _require(probe.cancel_count == cancel_count + 1 and probe.ticket is None, "LOCATED_CANCEL_CALLBACK")
    _require(probe.root.focus_displayof() is probe.panel.source_buttons["keyboard"]
             and str(probe.panel.detail.cget("text")) == "Keyboard\nReview canceled.", "LOCATED_CANCEL_DISPLAY")
    probe.wait(lambda: not probe.review.busy, "LOCATED_CANCEL_WORKER")
    _require(probe.review.poll(ticket, probe.snapshot, probe.outcome, "keyboard") is None,
             "LOCATED_CANCELLED_RESULT")

    probe.install("en-US", model)
    probe.open_panel()
    ticket = probe.activate("mouse")
    probe.snapshot = replace(probe.snapshot, frame_id=2)
    stale = probe.review.poll(ticket, probe.snapshot, probe.outcome, "mouse")
    _require(stale is not None and stale.status == "stale" and stale.value is None, "LOCATED_STALE_RESULT")
    probe.ticket = None
    probe.panel.reset()
    probe.wait(lambda: not probe.review.busy, "LOCATED_STALE_WORKER")
    _require(probe.review.poll(ticket, probe.snapshot, probe.outcome, "mouse") is None,
             "LOCATED_STALE_REPLAY")
    _require(not probe.panel.detail.winfo_viewable(), "LOCATED_STALE_DETAIL")

    probe.open_panel()
    previous = _check_result(probe, "controller", "supported", 2, 0.0, _CAPTIONS["en-US"][-1])
    probe.active = False
    previous_starts = len(probe.started)
    probe.tab_to(probe.panel.source_buttons["controller"])
    probe.panel.source_buttons["controller"].invoke()
    probe.settle()
    refused = "Controller\nCould not start the review. Check the current search result."
    _require(len(probe.started) == previous_starts and probe.ticket is None
             and str(probe.panel.detail.cget("text")) == refused, "LOCATED_DENIED_START")

    # Revoke while viewing the trailing content, as when the result was just read.
    probe.canvas.yview_moveto(1.0)
    probe.settle()
    _require(probe.canvas.yview()[0] > 0.0, "LOCATED_REMAP_SCROLL_SETUP")
    expanded_height = probe.body.winfo_reqheight()
    probe.review.cancel()
    cancel_count = probe.cancel_count
    probe.panel.set_available(False)
    probe.panel.finish(previous)
    probe.settle()
    _require(probe.cancel_count == cancel_count, "LOCATED_REVOKE_CALLBACK")
    _require(str(probe.panel.frame.winfo_manager()) == "grid"
             and not probe.panel.toggle.winfo_viewable() and not probe.panel.detail.winfo_viewable()
             and not str(probe.panel.detail.cget("text")).strip(), "LOCATED_REVOKED_DETAIL")
    probe.wait(lambda: probe.body_extent_is_current() and probe.body.winfo_reqheight() < expanded_height,
               "LOCATED_REMAP_CONTAINER")
    probe.panel.set_available(True)
    probe.settle()
    # OpenAI-Codex_SourceCode05: allow the existing Tk deadline to deliver the map event.
    # The retained result must stay hidden both before and after the toggle reappears.
    _require(not probe.panel.detail.winfo_viewable()
             and not str(probe.panel.detail.cget("text")).strip(), "LOCATED_REOPENED_DETAIL")
    probe.wait(lambda: probe.body_extent_is_current()
               and probe.panel.frame.winfo_viewable() == 1, "LOCATED_REMAP_CONTAINER")
    probe.wait(lambda: probe.inside(probe.panel.toggle), "LOCATED_REMAP_TOOLBAR")
    probe.panel.finish(previous)
    probe.settle()
    _require(str(probe.panel.frame.winfo_manager()) == "grid"
             and probe.inside(probe.panel.toggle) and not probe.panel.detail.winfo_viewable()
             and not str(probe.panel.detail.cget("text")).strip(), "LOCATED_REMAP_REPLAY")
    _require(probe.cancel_count == cancel_count and len(probe.started) == previous_starts,
             "LOCATED_REVOKE_CALLBACK")


def verify_located_review(parent) -> None:
    """Check a temporary, synthetic panel before shell-level integration."""

    try:
        models, frame = _models_and_frame()
        with closing(frame):
            probe = _Probe(parent, frame)
            callback_owner = parent._root()
            missing = object()
            previous_handler = vars(callback_owner).get("report_callback_exception", missing)
            callback_owner.report_callback_exception = probe.fail_callback
            try:
                probe.mount()
                ready, insufficient, conflict = models
                before_bytes = frame.tobytes()
                before_models = tuple(model.to_dict() for model in models)
                _check_locales(probe, ready)
                probe.install("en-US", insufficient)
                probe.open_panel()
                _check_result(probe, "controller", "insufficient", 0, None,
                              "Controller\nNo matching demonstration for this source.\nSupporting examples: 0")
                probe.install("en-US", conflict)
                probe.open_panel()
                _check_result(probe, "keyboard", "conflict", 2, None,
                              "Keyboard\nMatching demonstrations include opposite directions.\nSupporting examples: 2")
                _check_cleanup(probe, ready)
                _require(frame.tobytes() == before_bytes
                         and tuple(model.to_dict() for model in models) == before_models
                         and all(model._last_timestamp_ms is None for model in models),
                         "LOCATED_FIXTURE_CHANGED")
            finally:
                try:
                    probe.destroy()
                finally:
                    if previous_handler is missing:
                        del callback_owner.report_callback_exception
                    else:
                        callback_owner.report_callback_exception = previous_handler
    except _HostedReviewError:
        raise
    except Exception:
        raise _HostedReviewError("LOCATED_HOST_INTERNAL") from None
