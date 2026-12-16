"""Local, one-request review data and dialog. OpenAI-Codex."""

from dataclasses import dataclass, field
import hashlib
from io import BytesIO
import json
import math
from threading import Lock
import unicodedata


REVIEW_ERROR = "The request could not be reviewed safely. No request was sent."
_CONTEXT_BOUNDS = {
    "dx": (-480, 480), "dy": (0, 300),
    "signal_velocity_x": (-100000, 100000),
    "signal_velocity_y": (-100000, 100000),
    "paddle_velocity_x": (-100000, 100000),
    "relative_velocity_x": (-200000, 200000),
}
_EVENTS = frozenset(("tracking-started", "catch-estimated", "miss-estimated",
                     "signal-reset", "signal-falling", "paddle-moving", "tracking"))
_dialog_lock = Lock()


class RequestReviewError(ValueError):
    """A fixed, non-sensitive review failure."""


class ReviewEpoch:
    """An owner can invalidate an open review even if settings later revert."""

    def __init__(self):
        self._lock = Lock()
        self._serial = 0
        self._active = None

    def begin(self):
        with self._lock:
            if self._active is not None:
                return None
            self._serial += 1
            self._active = self._serial
            return self._active

    def current(self, token):
        with self._lock:
            return token is not None and self._active == token

    def invalidate(self):
        with self._lock:
            self._serial += 1
            self._active = None

    def finish(self, token):
        with self._lock:
            if token is None or self._active != token:
                return False
            self._active = None
            return True


@dataclass(frozen=True)
class RequestReview:
    recipient: str
    mode: str
    model: str
    endpoint: str
    endpoint_description: str
    protocol: str
    modality: str
    purpose: str
    context_json: str
    body_bytes: int
    body_sha256: str
    image_size: str | None
    image_bytes: int
    image_sha256: str | None
    source_size: tuple | None
    source_rect: tuple | None
    source_label: str | None = field(repr=False)
    mask_count: int
    image_png: bytes | None = field(repr=False)


def _context_json(context, modality, purpose):
    if (type(context) is not dict
            or purpose == "scope_reading" and context
            or purpose == "historical_review" and (
                modality != "text" or set(context) != {"dx", "dy"})):
        raise ValueError
    result = {}
    for key, value in context.items():
        if key == "event":
            if modality != "vision" or purpose != "signal_review" or value not in _EVENTS:
                raise ValueError
            result[key] = value
        else:
            if key not in _CONTEXT_BOUNDS or type(value) not in (int, float):
                raise ValueError
            low, high = _CONTEXT_BOUNDS[key]
            if not low <= value <= high or not math.isfinite(value):
                raise ValueError
            result[key] = float(value)
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _png_size(data):
    # Pillow is loaded only when an actual review is requested.
    from PIL import Image

    if type(data) is not bytes or not 0 < len(data) <= 2 * 1024 * 1024:
        raise ValueError
    with Image.open(BytesIO(data)) as image:
        width, height = image.size
        if (image.format != "PNG" or not 0 < width <= 8192 or not 0 < height <= 8192
                or width * height > 16000000):
            raise ValueError
        image.verify()
    with Image.open(BytesIO(data)) as image:
        image.load()
    return f"{width}x{height}"


def build_request_review(prepared, image_png, *, config, context, purpose,
                         source_size=None, source_rect=None, source_label=None, mask_count=0,
                         configured_secrets=()):
    """Check the issued preview against the exact prepared image and current facts.

    The client still owns and validates the prepared request at send time.
    No request body, credentials or source frame are exposed by the review.
    """
    try:
        config.validate()
        p = prepared.preview()
        if any(p[key] != getattr(prepared, key) for key in (
                "provider", "mode", "endpoint", "model", "modality", "purpose", "protocol",
                "context_json", "image_size", "image_bytes", "image_sha256", "body_sha256")):
            raise ValueError
        if purpose not in ("signal_review", "scope_reading", "historical_review"):
            raise ValueError
        if purpose == "scope_reading" and config.modality != "vision":
            raise ValueError
        if (purpose == "historical_review"
                and (config.provider != "ollama_local" or config.mode != "local"
                     or config.modality != "text" or config.api_key
                     or image_png is not None)):
            raise ValueError
        if (p["provider"] != config.provider or p["mode"] != config.mode
                or p["endpoint"] != config.endpoint or p["model"] != config.model
                or p["modality"] != config.modality or p["purpose"] != purpose
                or p["context_json"] != _context_json(context, config.modality, purpose)
                or type(prepared.body) is not bytes
                or type(p["body_bytes"]) is not int or not 0 < p["body_bytes"] <= 3000000
                or p["body_bytes"] != len(prepared.body)
                or p["body_sha256"] != hashlib.sha256(prepared.body).hexdigest()):
            raise ValueError
        vision = config.modality == "vision"
        if p["image_sent"] is not vision:
            raise ValueError
        if vision:
            size = _png_size(image_png)
            if (purpose == "signal_review" and size != "480x300"
                    or p["image_size"] != size or type(p["image_bytes"]) is not int
                    or p["image_bytes"] != len(image_png)
                    or p["image_sha256"] != hashlib.sha256(image_png).hexdigest()):
                raise ValueError
            if (type(source_size) is not tuple or len(source_size) != 2
                    or any(type(n) is not int or not 0 < n <= 1000000 for n in source_size)
                    or type(source_rect) is not tuple or len(source_rect) != 4
                    or any(type(n) is not int or abs(n) > 1000000 for n in source_rect)
                    or source_rect[2] <= source_rect[0] or source_rect[3] <= source_rect[1]
                    or type(mask_count) is not int or not 0 <= mask_count <= 64):
                raise ValueError
            if (source_label is not None and (type(source_label) is not str
                    or not 0 < len(source_label) <= 512
                    or any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp")
                           for c in source_label))):
                raise ValueError
        elif (image_png is not None or p["image_size"] is not None
              or type(p["image_bytes"]) is not int or p["image_bytes"] != 0
              or p["image_sha256"] is not None):
            raise ValueError
        strings = [p[key] for key in ("provider_label", "mode", "endpoint", "endpoint_description",
                   "model", "protocol", "modality", "purpose", "context_json", "body_sha256")]
        descriptions = {
            "User-configured endpoint; provider ownership is not verified":
                "This endpoint was configured by the user. Provider ownership is unverified.",
            "Provider default endpoint": "This is the provider's default endpoint.",
        }
        if p["endpoint_description"] not in descriptions:
            raise ValueError
        if vision:
            strings.extend((str(source_size), str(source_rect), str(mask_count), p["image_sha256"]))
            if source_label is not None:
                strings.append(source_label)
        if any(type(s) is not str or not s or len(s) > 2048
               or any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in s)
               for s in strings):
            raise ValueError
        secrets = (configured_secrets,) if isinstance(configured_secrets, str) else tuple(configured_secrets)
        secrets += (config.api_key,) if config.api_key else ()
        if any(type(secret) is not str for secret in secrets):
            raise ValueError
        if any(secret and any(secret in s for s in strings) for secret in secrets):
            raise ValueError
        return RequestReview(p["provider_label"], p["mode"], p["model"], p["endpoint"],
                             descriptions[p["endpoint_description"]], p["protocol"], p["modality"], purpose,
                             p["context_json"], p["body_bytes"], p["body_sha256"],
                             p["image_size"], p["image_bytes"], p["image_sha256"],
                             source_size if vision else None, source_rect if vision else None,
                             source_label if vision else None,
                             mask_count if vision else 0, image_png)
    except Exception:
        pass
    raise RequestReviewError(REVIEW_ERROR) from None


def review_ai_request(parent, review, *, is_current,
                      make_historical_wait_selection=None):
    """Review one request and return its explicit approval result.

    A normal request returns True only after its send click. Historical review
    returns the one-shot wait selection created by its send click. Declined,
    stale, or invalid reviews return False.

    Call on the UI thread. The caller must recheck its own authorization after
    this returns and before arming its existing one-shot send gate.
    """
    try:
        if (not isinstance(review, RequestReview)
                or review.purpose == "historical_review"
                and not callable(make_historical_wait_selection)
                or review.purpose != "historical_review"
                and make_historical_wait_selection is not None):
            return False
        import tkinter as tk
        from tkinter import ttk
        return _show_review(
            parent, review, is_current, tk, ttk,
            make_historical_wait_selection=make_historical_wait_selection,
        )
    except Exception:
        return False


def _show_review(parent, review, is_current, tk, ttk, image_tools=None, *,
                 make_historical_wait_selection=None):
    """The toolkit arguments allow lifecycle tests without a Tk window."""
    if not _dialog_lock.acquire(blocking=False):
        return False
    try:
        return _run_review(
            parent, review, is_current, tk, ttk, image_tools,
            make_historical_wait_selection=make_historical_wait_selection,
        )
    finally:
        _dialog_lock.release()


def _run_review(parent, review, is_current, tk, ttk, image_tools, *,
                make_historical_wait_selection=None):
    window = None
    timer = None
    image = None
    photo = None
    canvas_image = None
    decision = False
    closed = False
    failed = False
    image_ready = False
    previous_focus = None
    restore_focus = False
    historical_wait = None

    def current():
        try:
            return is_current() is True
        except Exception:
            return False

    def close(send=False):
        nonlocal decision, closed, failed, timer, restore_focus
        if closed:
            return "break"
        if review.purpose == "historical_review":
            decision = (
                send if send is not None and send is not True and send is not False
                and image_ready and current() else False
            )
        else:
            decision = send is True and image_ready and current()
        closed = True
        try:
            focused = window.focus_get()
            restore_focus = focused is not None and focused.winfo_toplevel() is window
        except Exception:
            failed = True
        if timer is not None:
            try:
                window.after_cancel(timer)
                timer = None
            except Exception:
                failed = True
        try:
            window.destroy()
        except Exception:
            failed = True
        return "break"

    def check():
        nonlocal timer, failed
        timer = None
        if closed:
            return
        if not current():
            close()
            return
        try:
            timer = window.after(100, check)
        except Exception:
            failed = True
            close()

    try:
        if not isinstance(review, RequestReview) or not current():
            return False
        image_ready = review.image_png is None
        previous_focus = parent.focus_get() if parent is not None else None
        window = tk.Toplevel(parent)
        window.withdraw()
        window.title("Review one request before sending")
        window.transient(parent)
        width = min(720, max(320, window.winfo_screenwidth() - 60))
        height = min(600, max(260, window.winfo_screenheight() - 80))
        window.geometry(f"{width}x{height}")
        window.minsize(300, 240)
        window.columnconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)

        outer = ttk.Frame(window)
        outer.grid(row=0, column=0, sticky="nsew")
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(0, weight=1)
        viewport = tk.Canvas(outer, highlightthickness=0, takefocus=True)
        viewport.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(outer, orient="vertical", command=viewport.yview,
                               takefocus=True)
        scroll.grid(row=0, column=1, sticky="ns")
        viewport.configure(yscrollcommand=scroll.set)
        content = ttk.Frame(viewport, padding=12)
        content.columnconfigure(0, weight=1)
        content_id = viewport.create_window(0, 0, anchor="nw", window=content)

        def update_scroll(_event):
            nonlocal failed
            if closed:
                return
            try:
                viewport.configure(scrollregion=viewport.bbox("all"))
            except Exception:
                failed = True
                close()

        content.bind("<Configure>", update_scroll)

        def reveal_focus(event):
            nonlocal failed
            if closed:
                return
            try:
                widget = event.widget
                ancestor = widget
                while ancestor is not None and ancestor is not content:
                    ancestor = ancestor.master
                if ancestor is not content:
                    return
                top = widget.winfo_rooty() - content.winfo_rooty()
                bottom = top + widget.winfo_height()
                visible_top = viewport.canvasy(0)
                visible_height = viewport.winfo_height()
                total = max(1, content.winfo_height())
                if top < visible_top or bottom - top > visible_height:
                    viewport.yview_moveto(max(0, top) / total)
                elif bottom > visible_top + visible_height:
                    viewport.yview_moveto(max(0, bottom - visible_height) / total)
            except Exception:
                failed = True
                close()

        def page(event, direction):
            nonlocal failed
            if closed or event.widget is context:
                return None
            try:
                viewport.yview_scroll(direction, "pages")
            except Exception:
                failed = True
                close()
            return "break"

        def wheel(event):
            nonlocal failed
            if closed or event.widget is context:
                return None
            try:
                delta = getattr(event, "delta", 0)
                direction = (-1 if delta > 0 else 1) if delta else (
                    -1 if getattr(event, "num", 0) == 4 else 1)
                viewport.yview_scroll(direction, "units")
            except Exception:
                failed = True
                close()
            return "break"

        labels = []

        def label(text, row):
            widget = ttk.Label(content, text=text, justify="left", wraplength=width - 55)
            widget.grid(row=row, column=0, sticky="ew", pady=3)
            labels.append(widget)
            return widget

        label("Recipient", 0)
        label(f"Connection mode  {review.mode}\nProvider  {review.recipient}\n"
              f"Model  {review.model}\nEndpoint  {review.endpoint}\n"
              f"{review.endpoint_description}\nProtocol  {review.protocol}", 1)
        if review.mode == "cloud":
            label("Cloud requests may incur charges. Check the provider's pricing before sending.", 2)
        else:
            label("The local service may forward data. The app cannot verify its forwarding settings.", 2)
            if review.recipient == "Ollama local":
                label("Check the cloud setting in Ollama. The app does not change that setting.", 14)
        label("What will be sent", 3)
        if review.purpose == "historical_review":
            label("Historical Teach review · suggestion only\n"
                  "The request contains only dx and dy from one selected completed Teach row. "
                  "It does not include the original action, row ID, time, source, image, or history. "
                  "The local model can suggest a direction or unknown. It cannot control the game. "
                  "Adoption requires a separate review and reason, and changes only an isolated comparison copy.", 4)
        elif review.purpose == "scope_reading":
            label("Read-only image reading · no action suggestion\n"
                  "The request includes one authorized masked image and the request instructions. "
                  "Earlier images and comparison summaries stay on this device. "
                  "The service may miss or misread details. This request cannot suggest an action.", 4)
        elif review.modality == "vision":
            label("Signal Catch sends the prepared image and current numeric offsets with the request "
                  "instructions. OCR text and input history are not included. "
                  "Suggestions cannot control the game.", 4)
        else:
            label("Text mode sends the current numeric offsets with the request instructions. "
                  "No image, OCR text or input history is included. "
                  "Suggestions cannot control the game.", 4)
        if review.purpose == "historical_review":
            label(
                "The default is a 20-second transport timeout and a 30-second app wait. "
                "The option below changes this request to 60 seconds for transport and "
                "70 seconds for the app. A timed-out request may already have reached "
                "the local service. The app will not retry.",
                9,
            )
            historical_wait = tk.BooleanVar(master=window, value=False)
            wait_choice = ttk.Checkbutton(
                content,
                text="Allow more time for this local request only",
                variable=historical_wait,
                takefocus=True,
            )
            wait_choice.grid(row=10, column=0, sticky="w", pady=3)
        label("Authentication, when required, is sent in a header. "
              "The app does not save API keys in exports, files or logs. "
              "It does not switch providers automatically.", 13)
        label(f"Request body  {review.body_bytes} bytes\nSHA-256  {review.body_sha256}", 5)
        label("Exact request context", 6)
        context = tk.Text(content, height=5, width=30, wrap="word", takefocus=True)
        context.grid(row=7, column=0, sticky="ew")
        context.insert("1.0", review.context_json)
        context.configure(state="disabled")
        if review.image_png is None:
            label("No image will be sent.", 8)
        else:
            label(f"Final masked PNG  {review.image_size}\n{review.image_bytes} bytes\n"
                  f"SHA-256  {review.image_sha256}", 8)
            label(f"Source image  {review.source_size[0]} × {review.source_size[1]}\n"
                  f"Source rectangle  {review.source_rect}\nExclusion masks  {review.mask_count}\n"
                  "Source location, mask counts, earlier references and comparison summaries "
                  "stay local. Only the current prepared image is shown here.", 9)
            if review.source_label is not None:
                label(f"Local source  {review.source_label}", 12)
            if image_tools is None:
                from PIL import Image, ImageTk
            else:
                Image, ImageTk = image_tools

            with Image.open(BytesIO(review.image_png)) as original:
                image = original.convert("RGBA")
            zoom = False
            image_area = ttk.Frame(content)
            image_area.grid(row=11, column=0, sticky="ew", pady=4)
            image_area.columnconfigure(0, weight=1)
            picture = tk.Canvas(image_area, height=260, highlightthickness=1, takefocus=True)
            picture.grid(row=0, column=0, sticky="ew")
            xs = ttk.Scrollbar(image_area, orient="horizontal", command=picture.xview,
                               takefocus=True)
            ys = ttk.Scrollbar(image_area, orient="vertical", command=picture.yview,
                               takefocus=True)
            xs.grid(row=1, column=0, sticky="ew")
            ys.grid(row=0, column=1, sticky="ns")
            picture.configure(xscrollcommand=xs.set, yscrollcommand=ys.set)

            def render(event=None):
                nonlocal photo, canvas_image, failed, image_ready
                if closed or not current():
                    close()
                    return
                try:
                    available = max(1, picture.winfo_width() - 4)
                    scale = 1 if zoom else min(1, available / image.width, 256 / image.height)
                    size = (max(1, round(image.width * scale)), max(1, round(image.height * scale)))
                    with image.resize(size, Image.Resampling.LANCZOS) as resized:
                        new_photo = ImageTk.PhotoImage(resized, master=window)
                    if canvas_image is None:
                        canvas_image = picture.create_image(0, 0, anchor="nw", image=new_photo)
                    else:
                        picture.itemconfigure(canvas_image, image=new_photo)
                    photo = new_photo
                    picture.configure(scrollregion=(0, 0, *size))
                    image_ready = True
                except Exception:
                    failed = True
                    close()

            def toggle():
                nonlocal zoom, failed
                if closed:
                    return
                try:
                    zoom = not zoom
                    zoom_button.configure(text="Fit image" if zoom else "View at 1:1")
                    render()
                except Exception:
                    failed = True
                    close()

            zoom_button = ttk.Button(content, text="View at 1:1", command=toggle)
            zoom_button.grid(row=10, column=0, sticky="w")
            picture.bind("<Configure>", render)

            def pan(axis, direction):
                nonlocal failed
                if closed or not zoom:
                    return None
                try:
                    if not current():
                        close()
                    elif axis == "x":
                        picture.xview_scroll(direction, "units")
                    else:
                        picture.yview_scroll(direction, "units")
                except Exception:
                    failed = True
                    close()
                return "break"

            for key, axis, direction in (("<Left>", "x", -1), ("<Right>", "x", 1),
                                         ("<Up>", "y", -1), ("<Down>", "y", 1)):
                picture.bind(key, lambda _event, a=axis, d=direction: pan(a, d))
            zoom_button.bind("<Return>", lambda _event: (toggle(), "break")[1])

        def resize_content(event):
            nonlocal failed
            if closed:
                return
            try:
                viewport.itemconfigure(content_id, width=event.width)
                for widget in labels:
                    widget.configure(wraplength=max(100, event.width - 30))
            except Exception:
                failed = True
                close()

        viewport.bind("<Configure>", resize_content)
        footer = ttk.Frame(window, padding=8)
        footer.grid(row=1, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        cancel = ttk.Button(footer, text="Cancel", command=close, default="active")
        cancel.grid(row=0, column=0, sticky="ew", pady=2)
        def confirm_send():
            if closed or not image_ready or not current():
                close()
                return
            if review.purpose != "historical_review":
                close(True)
                return
            try:
                extended = historical_wait.get()
                if type(extended) is not bool:
                    close()
                    return
                selection = make_historical_wait_selection(review, extended)
            except Exception:
                close()
                return
            if selection is None or isinstance(selection, (bool, int, float, str, bytes)):
                close()
                return
            close(selection)

        send = ttk.Button(footer, text="Send this request once", command=confirm_send)
        send.grid(row=1, column=0, sticky="ew", pady=2)
        window.protocol("WM_DELETE_WINDOW", close)
        window.bind("<FocusIn>", reveal_focus)
        window.bind("<Prior>", lambda event: page(event, -1))
        window.bind("<Next>", lambda event: page(event, 1))
        window.bind("<MouseWheel>", wheel)
        window.bind("<Button-4>", wheel)
        window.bind("<Button-5>", wheel)
        window.bind("<Escape>", lambda _e: close())
        window.bind("<Return>", lambda _e: close())
        send.bind("<Return>", lambda _e: (confirm_send(), "break")[1])
        if not current():
            return False
        window.deiconify()
        cancel.focus_set()
        timer = window.after(100, check)
        window.wait_window()
    except Exception:
        failed = True
    finally:
        if decision and not current():
            decision = False
        if timer is not None and window is not None:
            try:
                window.after_cancel(timer)
            except Exception:
                failed = True
        if window is not None and not closed:
            closed = True
            try:
                window.destroy()
            except Exception:
                failed = True
        photo = None
        if image is not None:
            try:
                image.close()
            except Exception:
                failed = True
        if restore_focus and previous_focus is not None:
            try:
                previous_focus.focus_set()
            except Exception:
                failed = True
    if failed or not decision or not current():
        return False
    return decision
