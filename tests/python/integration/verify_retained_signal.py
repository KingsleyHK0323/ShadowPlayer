"""Exercise retained Signal Catch analysis in the hosted shell with synthetic pixels only."""

from contextlib import ExitStack
import os
from threading import Event, get_ident
import time
from unittest.mock import patch

from verify_shell_common import ShellCheckFailure, _caption_matches, _shell_tree, displayed_text, widgets


# OpenAI-Codex_SourceCode03: the backend never delegates an identity or capture request.
def check_retained_signal(root, backend_type, *, check_budget):
    import tkinter as tk
    from PIL import Image, ImageDraw
    from shadowplayer_worker.app import monitor_ui, scope_preview
    from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry

    ui_thread = get_ident()
    entered, release, finished = Event(), Event(), Event()
    identities, analyses, masks, workers, confirmations = [], [], [], [], []
    bounds = (0, 0, 640, 400)
    geometry = make_window_geometry((640, 400), (0, 0), (640, 400), 96, 1, bounds,
                                    (MonitorGeometry(1, bounds, True),))
    target = scope_preview.Target(100, 101, 102, "Synthetic fixture", "TestWindow", (640, 400), geometry)

    def require(condition, code):
        if not condition:
            raise ShellCheckFailure("MONITOR", code, root, target="RETAINED_SIGNAL")

    class SyntheticBackend:
        def targets(self):
            return (target,)

        def identify(self, handle):
            if type(handle) is not int or handle != target.handle:
                raise ValueError("RETAINED_IDENTITY_DENIED")
            identities.append(get_ident())
            return target

        def foreground_pid(self):
            return os.getpid()

        def render(self, handle, size):
            if handle != target.handle or size != target.size:
                raise ValueError("RETAINED_CAPTURE_DENIED")
            image = Image.new("RGB", size, (12, 16, 20))
            draw = ImageDraw.Draw(image)
            draw.ellipse((110, 95, 127, 112), fill=(255, 183, 86))
            draw.rectangle((208, 240, 271, 250), fill=(135, 244, 239))
            return image

        def close(self):
            pass

    backend = SyntheticBackend()
    original_analyze = scope_preview.analyze_retained_scope
    original_mask = scope_preview._masked_signal_analysis_frame
    original_run = scope_preview._run_signal_analysis

    def identify(_self, handle):
        return backend.identify(handle)

    def render(_self, handle, size):
        return backend.render(handle, size)

    def confirm(_messagebox, _parent, title, pid, _code):
        require(title == target.title and pid == target.pid, "RETAINED_CONFIRMATION_SCOPE")
        confirmations.append(True)
        return True

    def mask_frame(frame, exclusions):
        masks.append((get_ident(), frame.size, exclusions))
        return original_mask(frame, exclusions)

    def slow_analysis(frame, api, *args, **kwargs):
        if get_ident() == ui_thread or type(api) is not SyntheticBackend or frame.size != (480, 300):
            raise ValueError("RETAINED_WORKER_SCOPE")
        workers.append(get_ident())
        entered.set()
        if not release.wait(2.0):
            raise ValueError("RETAINED_WORKER_RELEASE_TIMEOUT")
        result = original_analyze(frame, api, *args, **kwargs)
        analyses.append(result)
        return result

    def track_run(*args, **kwargs):
        try:
            return original_run(*args, **kwargs)
        finally:
            finished.set()

    def wait_for(predicate, code):
        # The Tk event loop stays active; break callback and variable cycles on this thread.
        done = tk.BooleanVar(master=root, value=False)
        deadline = time.monotonic() + 2.5
        timer = None
        failure = None

        def poll():
            nonlocal timer, failure
            timer = None
            try:
                check_budget()
                if predicate():
                    done.set(True)
                elif time.monotonic() >= deadline:
                    failure = code
                    done.set(True)
                else:
                    timer = root.after(10, poll)
            except Exception as error:
                failure = error
                done.set(True)

        timer = root.after(0, poll)
        try:
            root.wait_variable(done)
        finally:
            try:
                if timer is not None:
                    root.after_cancel(timer)
            finally:
                poll = None
                done = None
        if isinstance(failure, Exception):
            raise failure
        require(failure is None, code)

    controls = tuple(widget for widget, _kind in _shell_tree(root, "buttons"))

    def control(caption, optional=False):
        matches = [widget for widget in controls if _caption_matches(displayed_text(widget), caption)]
        if optional and not matches:
            return None
        require(len(matches) == 1, "RETAINED_CONTROL_NOT_UNIQUE")
        return matches[0]

    refresh = control("Refresh list")
    allow = control("Allow selected window")
    analyze = control("Analyze Signal Catch")
    stop = control("Stop and revoke")
    crop = control("Select 480x300 crop")
    apply_crop = control("Apply x/y crop")
    show_tools = control("Show advanced crop and masks", optional=True)
    hide_tools = control("Hide advanced crop and masks", optional=True)
    require((show_tools is None) != (hide_tools is None), "RETAINED_TOOLS_STATE")
    picker_matches = [child for child in allow.master.master.winfo_children()
                      if child.winfo_class() == "TCombobox"]
    require(len(picker_matches) == 1, "RETAINED_PICKER_NOT_UNIQUE")
    picker = picker_matches[0]

    def authorize():
        refresh.invoke()
        require(len(root.tk.splitlist(picker.cget("values"))) == 1, "RETAINED_TARGET_NOT_UNIQUE")
        picker.current(0)
        picker.event_generate("<<ComboboxSelected>>")
        allow.invoke()
        root.update_idletasks()

    def narrow():
        crop.invoke()
        apply_crop.invoke()
        root.update_idletasks()

    requested = False
    opened_tools = show_tools is not None
    with ExitStack() as stack:
        for name, replacement in (
            ("targets", lambda _self: (target,)),
            ("identify", identify),
            ("render", render),
            ("foreground_pid", lambda _self: os.getpid()),
        ):
            stack.enter_context(patch.object(backend_type, name, replacement, create=True))
        stack.enter_context(patch.object(monitor_ui, "confirm_window", confirm))
        stack.enter_context(patch.object(scope_preview, "_new_signal_analysis_api", lambda: SyntheticBackend()))
        stack.enter_context(patch.object(scope_preview, "_masked_signal_analysis_frame", mask_frame))
        stack.enter_context(patch.object(scope_preview, "analyze_retained_scope", slow_analysis))
        stack.enter_context(patch.object(scope_preview, "_run_signal_analysis", track_run))
        try:
            require(root.focus_displayof() is not None, "RETAINED_FOCUS_MISSING")
            if opened_tools:
                show_tools.invoke()
            authorize()
            # The full 640x400 frame must be rejected before masking or starting a worker.
            analyze.invoke()
            require(not masks and not workers and not finished.is_set(), "RETAINED_LARGE_FRAME_ACCEPTED")
            narrow()
            requested = True
            analyze.invoke()
            wait_for(entered.is_set, "RETAINED_WORKER_NOT_STARTED")
            heartbeat = Event()
            root.after(0, heartbeat.set)
            wait_for(heartbeat.is_set, "RETAINED_TK_HEARTBEAT_MISSING")
            require(len(masks) == 1 and masks[0][0] == ui_thread and masks[0][1] == (480, 300)
                    and len(workers) == 1 and workers[0] != ui_thread and not analyses,
                    "RETAINED_WORKER_NOT_ISOLATED")
            analyze.invoke()
            require(len(masks) == 1 and len(workers) == 1, "RETAINED_WORKER_REENTERED")
            release.set()
            wait_for(finished.is_set, "RETAINED_WORKER_NOT_FINISHED")
            requested = False
            require(len(analyses) == 1, "RETAINED_ANALYSIS_MISSING")
            expected = scope_preview.format_analysis(analyses[0])
            displayed = Event()
            display_timer = root.after(60, displayed.set)
            try:
                wait_for(displayed.is_set, "RETAINED_RESULT_NOT_DISPLAYED")
            finally:
                root.after_cancel(display_timer)
            labels = [widget for widget in widgets(root) if widget.winfo_class() == "TLabel"
                      and displayed_text(widget) == expected]
            require(len(labels) == 1, "RETAINED_RESULT_NOT_UNIQUE")
            result_variable = str(labels[0].cget("textvariable"))
            require(bool(result_variable), "RETAINED_RESULT_BINDING_MISSING")
            require(analyses[0].dx == -121.0 and analyses[0].dy == 141.5 and analyses[0].visual_action == -1
                    and analyses[0].source_rect == (0, 0, 480, 300)
                    and analyses[0].source_size == target.size, "RETAINED_RESULT_SCOPE_MISMATCH")

            entered.clear()
            release.clear()
            finished.clear()
            requested = True
            analyze.invoke()
            wait_for(entered.is_set, "RETAINED_CANCEL_WORKER_NOT_STARTED")
            stop.invoke()
            require(str(root.getvar(result_variable)) == "", "RETAINED_CANCEL_DID_NOT_CLEAR")
            authorize()
            narrow()
            release.set()
            wait_for(finished.is_set, "RETAINED_CANCEL_WORKER_NOT_FINISHED")
            requested = False
            # Allow the Tk poll cadence to pass after the old worker has finished.
            settled = Event()
            timer = root.after(60, settled.set)
            try:
                wait_for(settled.is_set, "RETAINED_LATE_POLL_TIMEOUT")
            finally:
                root.after_cancel(timer)
            require(len(analyses) == 2 and len(workers) == 2 and len(confirmations) == 2
                    and str(root.getvar(result_variable)) == "" and ui_thread in identities
                    and any(thread != ui_thread for thread in identities),
                    "RETAINED_LATE_RESULT_RESTORED")
        finally:
            release.set()
            try:
                if requested and not finished.is_set():
                    wait_for(finished.is_set, "RETAINED_CLEANUP_TIMEOUT")
            finally:
                stop.invoke()
                if opened_tools:
                    control("Hide advanced crop and masks").invoke()
