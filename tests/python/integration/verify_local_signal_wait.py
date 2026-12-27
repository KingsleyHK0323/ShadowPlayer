"""Hosted Tk checks for opt-in local Signal Catch wait. OpenAI-Codex_SourceCode05."""

# OpenAI-Codex_SourceCode02

from hashlib import sha256
from time import monotonic
import tkinter as tk


class LocalSignalWaitCheckFailure(RuntimeError):
    """Carry a fixed hosted verifier code only."""


def _require(condition, code):
    if not condition:
        raise LocalSignalWaitCheckFailure(code)


def _widgets(parent):
    for child in parent.winfo_children():
        yield child
        yield from _widgets(child)


def _visible(widget, container, *, inset=0):
    if not widget.winfo_viewable() or not container.winfo_viewable():
        return False
    x, y = widget.winfo_rootx() - container.winfo_rootx(), widget.winfo_rooty() - container.winfo_rooty()
    width, height = widget.winfo_width(), widget.winfo_height()
    return (width > 1 and height > 1 and inset <= x <= container.winfo_width() - width - inset
            and inset <= y <= container.winfo_height() - height - inset)


def _run_case(root, review, review_ai_request, case, deadline):
    existing = set(root.winfo_children())
    previous_grab = root.grab_current()
    current = True
    choices = []
    timer = None
    failure = None
    decision_sent = False
    waiting_for_choice_focus = False
    checkpoint = "LOCAL_SIGNAL_WAIT_NOT_MAPPED"

    def dialogs():
        return [
            child for child in root.winfo_children()
            if child not in existing and isinstance(child, tk.Toplevel)
        ]

    def fail(code):
        nonlocal failure
        if failure is None:
            failure = code
        for dialog in dialogs():
            dialog.destroy()

    def select(request):
        choices.append((request, current))
        return request is review and current is True

    def drive():
        nonlocal timer, checkpoint, decision_sent, current, waiting_for_choice_focus
        timer = None
        if failure is not None or decision_sent:
            return
        if monotonic() >= deadline:
            fail(checkpoint)
            return
        try:
            opened = dialogs()
            _require(len(opened) <= 1, "LOCAL_SIGNAL_WAIT_DIALOG_COUNT")
            if not opened or not opened[0].winfo_viewable():
                timer = root.after(15, drive)
                return
            dialog = opened[0]
            _require(dialog.title() == "Review one request before sending", "LOCAL_SIGNAL_WAIT_DIALOG_TITLE")
            widgets = tuple(_widgets(dialog))
            checks = [item for item in widgets if item.winfo_name() == "extend_local_signal_wait"]
            _require(len(checks) == 1, "LOCAL_SIGNAL_WAIT_OPTION_COUNT")
            checkbox = checks[0]
            _require(isinstance(checkbox, tk.Checkbutton) and checkbox.winfo_class() == "Checkbutton",
                     "LOCAL_SIGNAL_WAIT_OPTION_CLASS")

            def footer(caption):
                matches = [item for item in widgets
                           if item.winfo_class() == "TButton" and item.cget("text") == caption]
                _require(len(matches) == 1, "LOCAL_SIGNAL_WAIT_FOOTER")
                return matches[0]

            cancel = footer("Cancel")
            send = footer("Send this request once")
            focus = root.focus_get()
            if not waiting_for_choice_focus:
                checkpoint = "LOCAL_SIGNAL_WAIT_INITIAL_FOCUS"
                if focus is None or focus is dialog or focus.winfo_toplevel() is not dialog:
                    timer = root.after(15, drive)
                    return
                _require(focus is cancel, checkpoint)
                checkbox.focus_set()
                waiting_for_choice_focus = True
                timer = root.after(15, drive)
                return
            checkpoint = "LOCAL_SIGNAL_WAIT_OPTION_FOCUS"
            if focus is not checkbox:
                timer = root.after(15, drive)
                return

            _require(all(_visible(control, dialog) and control.instate(("!disabled",))
                         for control in (cancel, send)), "LOCAL_SIGNAL_WAIT_FOOTER")
            container = checkbox.master
            while container is not None and container is not dialog and not isinstance(container, tk.Canvas):
                container = container.master
            _require(isinstance(container, tk.Canvas), "LOCAL_SIGNAL_WAIT_OPTION_VISIBLE")
            inset = sum(container.winfo_pixels(container.cget(option))
                        for option in ("borderwidth", "highlightthickness"))
            _require(_visible(checkbox, container, inset=inset) and _visible(checkbox, dialog)
                     and bool(str(checkbox.cget("text")).strip()), "LOCAL_SIGNAL_WAIT_OPTION_VISIBLE")
            _require(str(checkbox.cget("state")) == "normal"
                     and root.tk.getboolean(checkbox.cget("takefocus")) is True,
                     "LOCAL_SIGNAL_WAIT_OPTION_STATE")
            variable = str(checkbox.cget("variable"))
            off_value = checkbox.cget("offvalue")
            on_value = checkbox.cget("onvalue")
            _require(bool(variable) and str(off_value) == "0" and str(on_value) == "1"
                     and not str(checkbox.cget("command")), "LOCAL_SIGNAL_WAIT_OPTION_VALUES")

            def is_selected():
                _require(str(checkbox.cget("variable")) == variable, "LOCAL_SIGNAL_WAIT_OPTION_VALUES")
                value = root.getvar(variable)
                if type(value) is bool:
                    return value
                _require(str(value) in (str(off_value), str(on_value)), "LOCAL_SIGNAL_WAIT_OPTION_VALUES")
                return str(value) == str(on_value)

            _require(is_selected() is False and not choices, "LOCAL_SIGNAL_WAIT_DEFAULT")
            if case != "ordinary":
                checkbox.invoke()
                _require(is_selected() is True and not choices, "LOCAL_SIGNAL_WAIT_BEFORE_SEND")
            if case == "revoke":
                current = False
            decision_sent = True
            (cancel if case == "cancel" else send).invoke()
        except LocalSignalWaitCheckFailure as error:
            fail(error.args[0])
        except (tk.TclError, KeyError, TypeError, ValueError):
            fail(checkpoint + "_TK_ERROR")

    remaining = int((deadline - monotonic()) * 1000)
    _require(remaining > 0, "LOCAL_SIGNAL_WAIT_DEADLINE")
    watchdog = None
    try:
        timer = root.after_idle(drive)
        watchdog = root.after(remaining, lambda: fail(checkpoint))
        try:
            result = review_ai_request(root, review, is_current=lambda: current,
                                       on_extend_local_signal=select)
        except TypeError:
            raise LocalSignalWaitCheckFailure("LOCAL_SIGNAL_WAIT_API") from None
        _require(failure is None, failure)
        _require(decision_sent and not dialogs() and root.grab_current() is previous_grab,
                 "LOCAL_SIGNAL_WAIT_CLEANUP")
        _require(result is (case in ("extend", "ordinary")), "LOCAL_SIGNAL_WAIT_DECISION")
        if case == "extend":
            _require(len(choices) == 1 and choices[0][0] is review and choices[0][1] is True,
                     "LOCAL_SIGNAL_WAIT_CALLBACK")
        else:
            _require(not choices, "LOCAL_SIGNAL_WAIT_UNEXPECTED_CALLBACK")
    finally:
        if timer is not None:
            root.after_cancel(timer)
        if watchdog is not None:
            root.after_cancel(watchdog)
        for dialog in dialogs():
            dialog.destroy()


def verify_local_signal_wait(root, *, deadline):
    """Exercise the actual dialog without creating a client, credential, or transport."""
    from shadowplayer_worker.app import display_language
    from shadowplayer_worker.providers.ai_request_preview import RequestReview, review_ai_request

    deadline = min(deadline, monotonic() + 2.0)
    language = display_language.current()
    _require(language in ("en-US", "en-GB"), "LOCAL_SIGNAL_WAIT_LANGUAGE")
    review = RequestReview(
        recipient="Ollama local", mode="local", model="hosted-synthetic:latest",
        endpoint="http://127.0.0.1:11434/api/chat",
        endpoint_description="This is the provider's default endpoint.",
        protocol="ollama-chat", modality="text", purpose="signal_review", context_json="{}",
        body_bytes=2, body_sha256=sha256(b"{}").hexdigest(), image_size=None,
        image_bytes=0, image_sha256=None, source_size=None, source_rect=None,
        source_label=None, mask_count=0, image_png=None,
    )
    for case in ("extend", "ordinary", "cancel", "revoke"):
        _run_case(root, review, review_ai_request, case, deadline)
    _require(monotonic() <= deadline, "LOCAL_SIGNAL_WAIT_DEADLINE")
    _require(display_language.current() == language, "LOCAL_SIGNAL_WAIT_LANGUAGE")
    print("LOCAL_SIGNAL_WAIT_UI_OK synthetic=1", flush=True)
