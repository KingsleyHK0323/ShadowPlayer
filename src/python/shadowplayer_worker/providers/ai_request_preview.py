"""Local, one-request review data and dialog. OpenAI-Codex_SourceCode02."""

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

# Review-only copy. Values are en-US, en-GB, zh-HK, zh-TW and zh-CN.
# Request values, identifiers and user-supplied text are never translated.
_REVIEW_COPY = {
    "title": ("Review one request before sending", "Review one request before sending",
              "傳送前覆核單次請求", "傳送前審核單次請求", "发送前审核单次请求"),
    "recipient": ("Recipient", "Recipient", "接收方", "接收方", "接收方"),
    "mode": ("Connection mode", "Connection mode", "連線模式", "連線模式", "连接模式"),
    "provider": ("Provider", "Provider", "供應商", "供應商", "供应商"),
    "model": ("Model", "Model", "模型", "模型", "模型"),
    "endpoint": ("Endpoint", "Endpoint", "端點", "端點", "端点"),
    "protocol": ("Protocol", "Protocol", "通訊協定", "通訊協定", "通信协议"),
    "local": ("Local", "Local", "本機", "本機", "本地"),
    "cloud": ("Cloud", "Cloud", "雲端", "雲端", "云端"),
    "configured": ("This endpoint was configured by the user. Provider ownership is unverified.",
                   "This endpoint was configured by the user. Provider ownership is unverified.",
                   "此端點由用戶設定，供應商擁有權未經核實。",
                   "此端點由使用者設定，供應商所有權未經核實。",
                   "此端点由用户设置，供应商所有权未经核实。"),
    "default": ("This is the provider's default endpoint.", "This is the provider's default endpoint.",
                "這是供應商的預設端點。", "這是供應商的預設端點。", "这是供应商的默认端点。"),
    "purpose": ("Purpose", "Purpose", "用途", "用途", "用途"),
    "historical": ("Historical Teach review", "Historical Teach review", "歷史示範教學覆核",
                   "歷史示範教學審核", "历史示范教学审核"),
    "scope": ("Read-only image reading", "Read-only image reading", "唯讀影像讀取",
              "唯讀影像讀取", "只读图像读取"),
    "signal": ("Signal Catch review", "Signal Catch review", "Signal Catch 覆核",
               "Signal Catch 審核", "Signal Catch 审核"),
    "volume": ("Request size: {0} bytes · Image: {1} bytes",
               "Request size: {0} bytes · Image: {1} bytes",
               "請求大小：{0} 位元組 · 影像：{1} 位元組",
               "請求大小：{0} 位元組 · 影像：{1} 位元組",
               "请求大小：{0} 字节 · 图像：{1} 字节"),
    "charges": ("Cloud requests may incur charges. Check the provider's pricing before sending.",
                "Cloud requests may incur charges. Check the provider's pricing before sending.",
                "雲端請求可能收費。傳送前請查閱供應商定價。",
                "雲端請求可能收費。傳送前請確認供應商定價。",
                "云端请求可能收费。发送前请查看供应商定价。"),
    "forward": ("The local service may forward data. The app cannot verify its forwarding settings.",
                "The local service may forward data. The app cannot verify its forwarding settings.",
                "本機服務可能轉送資料。應用程式無法核實其轉送設定。",
                "本機服務可能轉送資料。應用程式無法驗證其轉送設定。",
                "本地服务可能转发数据。应用无法验证其转发设置。"),
    "ollama": ("Check the cloud setting in Ollama. The app does not change that setting.",
               "Check the cloud setting in Ollama. The app does not change that setting.",
               "請檢查 Ollama 的雲端設定。應用程式不會更改該設定。",
               "請檢查 Ollama 的雲端設定。應用程式不會變更該設定。",
               "请检查 Ollama 的云端设置。应用不会更改该设置。"),
    "sent": ("What will be sent", "What will be sent", "將傳送的內容", "將傳送的內容", "将发送的内容"),
    "history_boundary": (
        "Historical Teach review · suggestion only\nThe request contains only dx and dy from one selected completed Teach row. It does not include the original action, row ID, time, source, image, or history. The local model can suggest a direction or unknown. It cannot control the game. Adoption requires a separate review and reason, and changes only an isolated comparison copy.",
        "Historical Teach review · suggestion only\nThe request contains only dx and dy from one selected completed Teach row. It does not include the original action, row ID, time, source, image, or history. The local model can suggest a direction or unknown. It cannot control the game. Adoption requires a separate review and reason, and changes only an isolated comparison copy.",
        "歷史示範教學覆核 · 僅供建議\n請求只包含一列已選取且完成的示範之 dx 和 dy，不包括原動作、列 ID、時間、來源、影像或歷史。模型只可建議方向或未知，不能控制遊戲。採納須另行覆核及填寫原因，只會更改獨立比較副本。",
        "歷史示範教學審核 · 僅供建議\n請求只包含一列已選取且完成的示範之 dx 和 dy，不含原動作、列 ID、時間、來源、影像或歷史。模型只能建議方向或未知，無法控制遊戲。採納須另行審核並填寫原因，只會變更獨立比較副本。",
        "历史示范教学审核 · 仅供建议\n请求只包含一行已选且完成的示范的 dx 和 dy，不含原动作、行 ID、时间、来源、图像或历史。模型只能建议方向或未知，不能控制游戏。采纳须单独审核并填写原因，只更改独立比较副本。"),
    "scope_boundary": (
        "Read-only image reading · no action suggestion\nThe request includes one authorized masked image and the request instructions. Earlier images and comparison summaries stay on this device. The service may miss or misread details. This request cannot suggest an action.",
        "Read-only image reading · no action suggestion\nThe request includes one authorised masked image and the request instructions. Earlier images and comparison summaries stay on this device. The service may miss or misread details. This request cannot suggest an action.",
        "唯讀影像讀取 · 不建議動作\n請求包括一張已授權的遮罩影像及指示。較早影像和比較摘要留在此裝置。服務可能遺漏或誤讀細節。此請求不能建議動作。",
        "唯讀影像讀取 · 不建議動作\n請求包含一張已授權的遮罩影像及指示。先前影像和比較摘要留在此裝置。服務可能遺漏或誤讀細節。此請求不能建議動作。",
        "只读图像读取 · 不建议动作\n请求包含一张已授权的遮罩图像和指示。之前的图像和比较摘要留在此设备。服务可能遗漏或误读细节。此请求不能建议动作。"),
    "vision_boundary": (
        "Signal Catch sends the prepared image and current numeric offsets with the request instructions. OCR text and input history are not included. Suggestions cannot control the game.",
        "Signal Catch sends the prepared image and current numeric offsets with the request instructions. OCR text and input history are not included. Suggestions cannot control the game.",
        "Signal Catch 會傳送已準備的影像、目前數值偏移及請求指示。不包括 OCR 文字和輸入歷史。建議不能控制遊戲。",
        "Signal Catch 會傳送已準備的影像、目前數值偏移及請求指示。不含 OCR 文字和輸入歷史。建議無法控制遊戲。",
        "Signal Catch 会发送准备好的图像、当前数值偏移和请求指示。不含 OCR 文字和输入历史。建议不能控制游戏。"),
    "text_boundary": (
        "Text mode sends the current numeric offsets with the request instructions. No image, OCR text or input history is included. Suggestions cannot control the game.",
        "Text mode sends the current numeric offsets with the request instructions. No image, OCR text or input history is included. Suggestions cannot control the game.",
        "文字模式會傳送目前數值偏移及請求指示。不包括影像、OCR 文字或輸入歷史。建議不能控制遊戲。",
        "文字模式會傳送目前數值偏移及請求指示。不含影像、OCR 文字或輸入歷史。建議無法控制遊戲。",
        "文字模式会发送当前数值偏移和请求指示。不含图像、OCR 文字或输入历史。建议不能控制游戏。"),
    "wait": (
        "The default is a 20-second transport timeout and a 30-second app wait. The option below changes this request to 60 seconds for transport and 70 seconds for the app. A timed-out request may already have reached the local service. The app will not retry.",
        "The default is a 20-second transport timeout and a 30-second app wait. The option below changes this request to 60 seconds for transport and 70 seconds for the app. A timed-out request may already have reached the local service. The app will not retry.",
        "預設傳輸逾時為 20 秒，應用程式等待 30 秒。下方選項只將本次傳輸改為 60 秒、應用程式等待改為 70 秒。逾時請求可能已到達本機服務。應用程式不會重試。",
        "預設傳輸逾時為 20 秒，應用程式等待 30 秒。下方選項只將本次傳輸改為 60 秒、應用程式等待改為 70 秒。逾時請求可能已到達本機服務。應用程式不會重試。",
        "默认传输超时为 20 秒，应用等待 30 秒。下方选项仅将本次传输改为 60 秒、应用等待改为 70 秒。超时请求可能已到达本地服务。应用不会重试。"),
    "more_time": ("Allow more time for this local request only", "Allow more time for this local request only",
                  "只允許本次本機請求等待更久", "僅允許本次本機請求等待更久", "仅允许本次本地请求等待更久"),
    "auth": ("Authentication, when required, is sent in a header. The app does not save API keys in exports, files or logs. It does not switch providers automatically.",
             "Authentication, when required, is sent in a header. The app does not save API keys in exports, files or logs. It does not switch providers automatically.",
             "如需驗證，資料會透過標頭傳送。應用程式不會在匯出、檔案或記錄中儲存 API 金鑰，亦不會自動切換供應商。",
             "需要驗證時會透過標頭傳送。應用程式不會在匯出、檔案或紀錄中儲存 API 金鑰，也不會自動切換供應商。",
             "需要验证时会通过标头发送。应用不会在导出、文件或记录中保存 API 密钥，也不会自动切换供应商。"),
    "details": ("Show technical details", "Show technical details", "顯示技術明細", "顯示技術明細", "显示技术详情"),
    "hide": ("Hide technical details", "Hide technical details", "隱藏技術明細", "隱藏技術明細", "隐藏技术详情"),
    "body": ("Request body SHA-256", "Request body SHA-256", "請求內容 SHA-256", "請求內容 SHA-256", "请求内容 SHA-256"),
    "context": ("Exact request context", "Exact request context", "完整請求上下文", "完整請求情境", "完整请求上下文"),
    "no_image": ("No image will be sent.", "No image will be sent.", "不會傳送影像。", "不會傳送影像。", "不会发送图像。"),
    "image": ("Final masked PNG · {0}", "Final masked PNG · {0}", "最終遮罩 PNG · {0}",
              "最終遮罩 PNG · {0}", "最终遮罩 PNG · {0}"),
    "geometry": ("Source image {0} × {1}\nSource rectangle {2}\nExclusion masks {3}\nSource location, mask counts, earlier references and comparison summaries stay local.",
                 "Source image {0} × {1}\nSource rectangle {2}\nExclusion masks {3}\nSource location, mask counts, earlier references and comparison summaries stay local.",
                 "來源影像 {0} × {1}\n來源矩形 {2}\n排除遮罩 {3}\n來源位置、遮罩數量、較早參考及比較摘要只留在本機。",
                 "來源影像 {0} × {1}\n來源矩形 {2}\n排除遮罩 {3}\n來源位置、遮罩數量、先前參考及比較摘要只留在本機。",
                 "来源图像 {0} × {1}\n来源矩形 {2}\n排除遮罩 {3}\n来源位置、遮罩数量、之前的参考及比较摘要仅保留在本地。"),
    "source": ("Local source", "Local source", "本機來源", "本機來源", "本地来源"),
    "zoom": ("View at 1:1", "View at 1:1", "以 1:1 檢視", "以 1:1 檢視", "以 1:1 查看"),
    "fit": ("Fit image", "Fit image", "縮放以符合視窗", "縮放以符合視窗", "缩放以适合窗口"),
    "cancel": ("Cancel", "Cancel", "取消", "取消", "取消"),
    "send": ("Send this request once", "Send this request once", "只傳送本次請求一次",
             "僅傳送本次請求一次", "仅发送本次请求一次"),
}


def _review_text(key, code):
    """Translate fixed review copy without interpreting request values."""
    index = {"en-US": 0, "en-GB": 1, "zh-HK": 2, "zh-TW": 3, "zh-CN": 4}.get(code, 0)
    return _REVIEW_COPY[key][index]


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


# OpenAI-Codex_SourceCode02: only the owner can opt in for a local text review.
def _local_signal_wait_options(review, callback):
    if (isinstance(review, RequestReview) and callable(callback)
            and (review.recipient, review.mode, review.purpose, review.modality)
            == ("Ollama local", "local", "signal_review", "text")
            and review.image_png is None and review.image_size is None
            and type(review.image_bytes) is int and review.image_bytes == 0
            and review.image_sha256 is None):
        return {"on_extend_local_signal": callback}
    return {}


def review_ai_request(parent, review, *, is_current,
                      make_historical_wait_selection=None, on_extend_local_signal=None):
    """Review one request and return its explicit approval result.

    A normal request returns True only after its send click. Historical review
    returns the one-shot wait selection created by its send click. If a local
    Signal Catch review opts in, its owner must approve the extension by returning
    True from on_extend_local_signal. Declined, stale, or invalid reviews return False.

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
            **_local_signal_wait_options(review, on_extend_local_signal),
        )
    except Exception:
        return False


def _show_review(parent, review, is_current, tk, ttk, image_tools=None, *,
                 make_historical_wait_selection=None, on_extend_local_signal=None):
    """The toolkit arguments allow lifecycle tests without a Tk window."""
    if not _dialog_lock.acquire(blocking=False):
        return False
    try:
        return _run_review(
            parent, review, is_current, tk, ttk, image_tools,
            make_historical_wait_selection=make_historical_wait_selection,
            **_local_signal_wait_options(review, on_extend_local_signal),
        )
    finally:
        _dialog_lock.release()


def _review_font(window, language, font_family_for_locale, size):
    """Use the shared locale font, with Tk's default as the safe fallback."""
    try:
        family = font_family_for_locale(window, language)
        if family and size:
            return (family, size)
    except Exception:
        pass  # A missing font service must leave the native Tk font usable.
    return "TkDefaultFont"


def _run_review(parent, review, is_current, tk, ttk, image_tools, *,
                make_historical_wait_selection=None, on_extend_local_signal=None):
    from ..app import display_language
    from ..app.desktop_theme import COLORS, FONT_POINTS, font_family_for_locale

    language = display_language.current()
    tr = lambda key: _review_text(key, language)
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
    local_signal_wait = local_signal_choice = None
    local_signal_confirming = False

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
        window.title(tr("title"))
        window.transient(parent)
        width = min(720, max(320, window.winfo_screenwidth() - 60))
        height = min(600, max(260, window.winfo_screenheight() - 80))
        window.geometry(f"{width}x{height}")
        window.minsize(300, 240)
        review_font = _review_font(window, language, font_family_for_locale, FONT_POINTS["body"])
        window.columnconfigure(0, weight=1)
        window.rowconfigure(0, weight=1)

        outer = ttk.Frame(window)
        outer.grid(row=0, column=0, sticky="nsew")
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(0, weight=1)
        focus_inset = 1
        viewport = tk.Canvas(
            outer, background=COLORS["background"], borderwidth=0, takefocus=True,
            highlightbackground=COLORS["border"], highlightcolor=COLORS["focus"],
            highlightthickness=focus_inset,
        )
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
                visible_top = viewport.canvasy(focus_inset)
                visible_height = max(1, viewport.winfo_height() - 2 * focus_inset)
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
            widget = ttk.Label(content, text=text, justify="left", wraplength=width - 55,
                               font=review_font)
            widget.grid(row=row, column=0, sticky="ew", pady=3)
            labels.append(widget)
            return widget

        label(tr("recipient"), 0)
        mode = tr(review.mode) if review.mode in ("local", "cloud") else review.mode
        label(f"{tr('provider')}  {review.recipient}\n{tr('endpoint')}  {review.endpoint}\n"
              f"{tr('model')}  {review.model}\n{tr('mode')}  {mode}", 1)
        endpoint_key = ("default" if review.endpoint_description == "This is the provider's default endpoint."
                        else "configured")
        label(tr(endpoint_key), 2)
        purpose_key = {"historical_review": "historical", "scope_reading": "scope",
                       "signal_review": "signal"}[review.purpose]
        label(f"{tr('purpose')}  {tr(purpose_key)}", 3)
        boundary = ("history_boundary" if review.purpose == "historical_review" else
                    "scope_boundary" if review.purpose == "scope_reading" else
                    "vision_boundary" if review.modality == "vision" else "text_boundary")
        label(tr(boundary), 4)
        label(tr("volume").format(review.body_bytes, review.image_bytes), 5)
        if review.mode == "cloud":
            label(tr("charges"), 6)
        else:
            label(tr("forward"), 6)
            if review.recipient == "Ollama local":
                label(tr("ollama"), 7)
        label(tr("auth"), 8)
        if review.purpose == "historical_review":
            label(tr("wait"), 9)
            historical_wait = tk.BooleanVar(master=window, value=False)
            wait_choice = ttk.Checkbutton(
                content,
                text=tr("more_time"),
                variable=historical_wait,
                takefocus=True,
            )
            wait_choice.grid(row=10, column=0, sticky="w", pady=3)
        elif on_extend_local_signal is not None:
            label(tr("wait"), 9)
            local_signal_wait = tk.BooleanVar(master=window, value=False)
            local_signal_choice = tk.Checkbutton(
                content, name="extend_local_signal_wait", text=tr("more_time"),
                variable=local_signal_wait, takefocus=True, font=review_font, justify="left", anchor="w",
                wraplength=max(1, width - 72), background=COLORS["background"],
                foreground=COLORS["text"], activebackground=COLORS["background"],
                activeforeground=COLORS["text"], selectcolor=COLORS["panel"],
                highlightthickness=1, highlightbackground=COLORS["background"],
                highlightcolor=COLORS["focus"],
            )
            local_signal_choice.grid(row=10, column=0, sticky="ew", pady=3)
        if review.image_png is None:
            label(tr("no_image"), 11)
        else:
            label(tr("image").format(review.image_size), 11)
            if review.source_label is not None:
                label(f"{tr('source')}  {review.source_label}", 13)
            if image_tools is None:
                from PIL import Image, ImageTk
            else:
                Image, ImageTk = image_tools

            with Image.open(BytesIO(review.image_png)) as original:
                image = original.convert("RGBA")
            zoom = False
            image_area = ttk.Frame(content)
            image_area.grid(row=12, column=0, sticky="ew", pady=4)
            image_area.columnconfigure(0, weight=1)
            picture = tk.Canvas(image_area, height=260, background=COLORS["background"],
                                highlightbackground=COLORS["border"], highlightcolor=COLORS["focus"],
                                highlightthickness=1, takefocus=True)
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
                    zoom_button.configure(text=tr("fit") if zoom else tr("zoom"))
                    render()
                except Exception:
                    failed = True
                    close()

            zoom_button = ttk.Button(image_area, text=tr("zoom"), command=toggle, takefocus=True)
            zoom_button.grid(row=2, column=0, sticky="w")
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

        details = ttk.Frame(content, padding=8)
        details.grid(row=15, column=0, sticky="ew")
        details.columnconfigure(0, weight=1)
        expanded = False

        def toggle_details():
            nonlocal expanded, failed
            if closed:
                return
            try:
                expanded = not expanded
                if expanded:
                    details.grid()
                else:
                    details.grid_remove()
                    details_button.focus_set()
                details_button.configure(text=tr("hide") if expanded else tr("details"))
            except Exception:
                failed = True
                close()

        details_button = ttk.Button(content, text=tr("details"), command=toggle_details, takefocus=True)
        details_button.grid(row=14, column=0, sticky="w", pady=3)
        details_button.bind("<Return>", lambda _event: (toggle_details(), "break")[1])
        detail_lines = [f"{tr('protocol')}  {review.protocol}",
                        f"{tr('body')}  {review.body_sha256}"]
        if review.image_png is not None:
            detail_lines.append(f"PNG SHA-256  {review.image_sha256}")
            detail_lines.append(tr("geometry").format(*review.source_size, review.source_rect,
                                                     review.mask_count))
        detail_label = ttk.Label(details, text="\n".join(detail_lines), justify="left",
                                 wraplength=width - 70, font=review_font)
        detail_label.grid(row=0, column=0, sticky="ew", pady=3)
        labels.append(detail_label)
        context_label = ttk.Label(details, text=tr("context"))
        context_label.grid(row=1, column=0, sticky="w")
        context = tk.Text(details, height=5, width=30, wrap="word", takefocus=True,
                          font=review_font)
        context.grid(row=2, column=0, sticky="ew")
        context.insert("1.0", review.context_json)
        context.configure(state="disabled")
        details.grid_remove()

        def resize_content(event):
            nonlocal failed
            if closed:
                return
            try:
                interior_width = max(1, event.width - 2 * focus_inset)
                viewport.itemconfigure(content_id, width=interior_width)
                for widget in labels:
                    widget.configure(wraplength=max(100, interior_width - 30))
                if local_signal_choice is not None:
                    local_signal_choice.configure(wraplength=max(1, interior_width - 72))
            except Exception:
                failed = True
                close()

        viewport.bind("<Configure>", resize_content)
        footer = ttk.Frame(window, padding=8)
        footer.grid(row=1, column=0, sticky="ew")
        footer.columnconfigure(0, weight=1)
        cancel = ttk.Button(footer, text=tr("cancel"), command=close, default="active", takefocus=True)
        cancel.grid(row=0, column=0, sticky="ew", pady=2)
        def confirm_send():
            nonlocal local_signal_confirming
            if closed or local_signal_confirming:
                return
            local_signal_confirming = local_signal_wait is not None
            if not image_ready or not current() or closed:
                close()
                return
            if review.purpose != "historical_review":
                try:
                    if local_signal_wait is not None:
                        extended = local_signal_wait.get()
                        if type(extended) is not bool or (
                            extended and (not current() or closed or on_extend_local_signal(review) is not True)
                        ):
                            close()
                            return
                except Exception:
                    close()
                    return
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

        send = ttk.Button(footer, text=tr("send"), command=confirm_send, takefocus=True)
        send.grid(row=1, column=0, sticky="ew", pady=2)
        window.protocol("WM_DELETE_WINDOW", close)
        window.bind("<FocusIn>", reveal_focus)
        window.bind("<Prior>", lambda event: page(event, -1))
        window.bind("<Next>", lambda event: page(event, 1))
        window.bind("<MouseWheel>", wheel)
        window.bind("<Button-4>", wheel)
        window.bind("<Button-5>", wheel)
        window.bind("<Escape>", lambda _e: close())

        def action_key(event, widget, action):
            # Only the focused action may consume Enter. Never bind it to the window.
            try:
                if event.widget is widget and window.focus_get() is widget:
                    action()
            except Exception:
                close()
            return "break"

        for sequence in ("<Return>", "<KP_Enter>"):
            cancel.bind(sequence, lambda event: action_key(event, cancel, close))
            send.bind(sequence, lambda event: action_key(event, send, confirm_send))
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
