"""Local-first disclosure and versioned notice decisions for the Windows prototype.

OpenAI-Codex
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid

from shadowplayer_worker.privacy.verified_storage import write_verified_exclusive


NOTICE_VERSION = "2026-12-16-r1"
NOTICE_LAST_UPDATED = "2026-12-16"
# OpenAI-Codex_SourceCode01, OpenAI-Codex_SourceCode03, OpenAI-Codex_SourceCode05
PRODUCT_VERSION_LABEL = "ShadowPlayer Snapshot v1.1.1"
DEVELOPMENT_BUILD_LABEL = "Development build from source checkout"
ACCEPTANCE_BUILD_LABEL = "Acceptance build"
BUILD_SOURCE_UNVERIFIED_LABEL = "Build source not verified"
BUILD_COMMIT_RELATIVE_PATH = Path("assets") / "build-commit.txt"
BUILD_COMMIT_MAX_READ = 42
NOTICE_ACCEPTANCE_RELATIVE_PATH = Path("ShadowPlayer") / "notice-acceptance.json"
NOTICE_ACCEPTANCE_MAX_BYTES = 256
_NOTICE_VERSION_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}(?:-r[1-9]\d*)?\Z")
_BUILD_COMMIT_PATTERN = re.compile(rb"[0-9a-f]{40}\n\Z")
_DEFAULT_LSTAT = os.lstat


def read_packaged_build_commit() -> str | None:
    """Read only the fixed, bounded build marker from a frozen application."""
    if not getattr(sys, "frozen", False):
        return None
    try:
        package_dir = Path(__file__).resolve().parents[1]
        asset_dir = package_dir / BUILD_COMMIT_RELATIVE_PATH.parent
        marker = package_dir / BUILD_COMMIT_RELATIVE_PATH
        asset_info = asset_dir.lstat()
        marker_info = marker.lstat()
        reparse_flag = 0x400
        if (not stat.S_ISDIR(asset_info.st_mode)
                or getattr(asset_info, "st_file_attributes", 0) & reparse_flag
                or not stat.S_ISREG(marker_info.st_mode)
                or getattr(marker_info, "st_file_attributes", 0) & reparse_flag):
            return None
        with marker.open("rb") as stream:
            payload = stream.read(BUILD_COMMIT_MAX_READ)
    except (OSError, RuntimeError, ValueError):
        return None
    if not _BUILD_COMMIT_PATTERN.fullmatch(payload):
        return None
    return payload[:-1].decode("ascii")


def build_identity_label() -> str:
    """Return a conservative build label without consulting external state."""
    if not getattr(sys, "frozen", False):
        return f"{DEVELOPMENT_BUILD_LABEL} · {BUILD_SOURCE_UNVERIFIED_LABEL}"
    commit = read_packaged_build_commit()
    if commit is None:
        return f"{ACCEPTANCE_BUILD_LABEL} · {BUILD_SOURCE_UNVERIFIED_LABEL}"
    return f"{ACCEPTANCE_BUILD_LABEL} · source commit {commit}"

LEGAL_LINKS = (
    ("Terms of use", "https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-terms"),
    ("Privacy", "https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-privacy"),
    ("Copyright and IP", "https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-ip"),
    ("Accessibility", "https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-accessibility"),
)

DEPENDENCY_LINKS = (
    ("Python standard-library license", "https://docs.python.org/3/license.html"),
    ("Tcl/Tk license", "https://www.tcl-lang.org/software/tcltk/license.html"),
    ("Pillow license information", "https://pillow.readthedocs.io/en/stable/about.html"),
    ("PolyForm Noncommercial License 1.0.0", "https://polyformproject.org/licenses/noncommercial/1.0.0"),
)

NOTICE_BODY = """{PRODUCT_VERSION_LABEL}
Notice version: {NOTICE_VERSION} · Last updated: {NOTICE_LAST_UPDATED}
Build: {BUILD_IDENTITY_LABEL}

By checking “I have read and agree to the linked terms and privacy notice”, you may continue. The box starts unchecked. Continue stays disabled until checked. Cancel, Escape, or closing this window exits without opening the six-page app. The optional “Remember this decision on this device” box is separate and starts unchecked.

ABOUT, LICENSE, AND CONTACT
© 2026 Kingsley. All rights reserved. Source code is available under the PolyForm Noncommercial License 1.0.0. This Windows development prototype has no account registration, subscription, or in-app purchase. It does not select a governing law or court. There is no ShadowPlayer account profile, and the app does not request location or collect device identifiers. Window titles and process IDs are read only after you choose to open Game Monitor or refresh its target list, and that list remains in memory. A one-time selected-window direction prompt may show a printable, whitespace-trimmed title shortened to 80 characters. Window identity and the requested direction are used only in memory to validate the action. The confirmation prompt is not included in learning examples or learning ZIPs. No company or Data Protection Officer is represented. Contact Kingsley at kingsleygithub@outlook.com; GitHub: KingsleyHK0323. For accessibility feedback, include “Accessibility” in the subject. For copyright or infringement reports, email the same address with the work, the material and location at issue, your contact details, and the requested action; reports are reviewed by the maintainer. Do not send passwords, API keys, identity documents, or unrelated personal data.

LOCAL CAPTURE AND LEARNING
The app does not enumerate windows until you open Game Monitor or choose Refresh. It lists visible window titles and process IDs in memory. If you explicitly allow a window, the app captures only that window’s client area with PrintWindow, at up to four frames per second when you start preview; it does not fall back to desktop capture. The current frame and crop remain in memory while needed for preview or a one-shot AI review, and are cleared when you choose Stop and revoke, change source/scope, lose app focus, leave the monitor/AI pages, or close the app. On supported display configurations, you can instead explicitly select one screen rectangle; anything visible inside it, including overlapping windows, may be included. The selected image is retained in memory for that session and is not automatically saved.

You can draw black exclusion masks over the selected preview. Mask pixels replace the retained image itself; the unmasked image is closed and cannot be restored. Continuous preview applies its fixed selection and masks before each image enters the UI queue. A masked image cannot be cropped again. Removing masks requires stopping and re-selecting the source, which clears the old image first. Read-only comparisons may keep one previous masked image in memory as a local baseline. This baseline is not sent to a provider and is cleared when you stop and revoke or change the selected scope, lose focus, leave the monitor/AI pages, or close the app.

Signal Catch Teach records elapsed time, relative game positions, the label you confirm, and any action value and input source you explicitly provide. Visual examples store bounded luminance and chroma grids, aspect ratio, mean luminance, contrast, example and label IDs, confirmed labels, relative time, segment, normalized region, input source, and optional action. They do not store source-frame pixels. Numeric examples store sample IDs, dx/dy observations, action values, source categories, and available relative order and segment. A missing action remains unknown and distinct from an observed 0.0 action. A learning ZIP is written only when you choose an export location. Optional v8 review fields add only the original round-completion state (complete, incomplete, or unknown) and reviewed AI mode (local, cloud, or unknown) for selected rows. Those review fields do not add provider names, review reasons, raw events, images, file paths, or permissions. The fixed on-screen Imitate pane presents each bounded direction as one attempt. Before a user-started session, the app explicitly hands foreground focus to its own canvas. A direction attempt does not prove that a game received or followed it. Selected keyboard, pointer, touch, pen, and WinMM inputs are processed locally for the in-app canvas only; no global input listener is installed. Input mappings remain in memory for the app session. Stopping Teach or losing canvas focus releases active inputs and clears transient readings.

Selected-window action is separate from Signal Catch and screen-rectangle review. With a currently selected, authorized window and a current paused window frame, you can choose one of the four visible directions or review a keyboard suggestion backed by at least two supported demonstrations. Each action requires a separate confirmation. The app then revokes existing capture and AI access, asks Windows to give foreground focus to the selected window, checks the same window and its uncovered area again, and tries one fixed key-down/key-up pair. This path is unavailable for a selected screen rectangle and requires an authorized target window. Windows or the game may ignore the messages. The app cannot confirm that a game acted on them, does not retry, and does not restart capture or AI access.

LOCAL FILES AND RETENTION
Learning Data can read or edit local folders and files you select, including folders outside the app directory. Export destinations are local paths you choose and may also be outside the workspace. Recoverable edit backups and trash are kept inside the selected workspace under .shadowplayer-backups and .shadowplayer-trash. Delete moves items to recoverable trash; it does not permanently delete them. Use the visible restore controls or manage your own files. Exported ZIPs and JSON logs remain at the paths you choose until you remove them. A monitor/review log can include local timestamps, status text, selected-scope coordinates, provider/model names, and user- or AI-authored review reasons. Inspect an export before sharing it. The app does not claim a fixed retention period for user-created files. Recent learning-project metadata (up to ten local ZIP paths, file names, sample counts, and update dates) is saved at {APP_PREFERENCES_PATH} only when the separate preference-storage setting is enabled. Without that preference, recent metadata is session-only. The startup notice decision is separate and stores only its version at {NOTICE_ACCEPTANCE_PATH} when you separately opt in to remembering it. The Settings page can clear that decision without deleting your projects or changing app preferences.

OPTIONAL AI AND DATA SHARING
AI is offline and unconfigured by default, and every request requires its own on-screen confirmation. You may configure local Ollama or a cloud provider: DeepSeek, Anthropic, OpenAI, OpenRouter, Kimi (Moonshot), or Ollama Cloud. A custom OpenAI-compatible endpoint is also available and may be remote. A text request sends the displayed numeric dx/dy observation and request instructions only; it does not send an image, OCR text, UI events, or input history. Historical review is limited to an explicitly selected local Ollama text model. It receives the selected row's dx/dy values and review instructions, not the recorded action, sample ID, timestamp, file path, or adoption reason. Its response is a suggestion for manual review and does not operate a game. Signal Catch vision mode sends one selected 480×300 image after applying black masks, plus numeric dx/dy. The separate read-only selected-region mode sends one prepared masked image (up to 8,192 pixels per side, 16 million pixels and 2 MiB PNG) with reading instructions; it does not send Signal Catch offsets, filenames, window titles, app events, or input history, and it requests no action suggestion. The model may miss or misread visible content; this is not a guarantee of complete OCR or interface understanding. A fresh image-review checkbox and explicit confirmation are required for each vision request. Local masked-frame comparisons are not included in the request. A cloud API key is held in memory for the session and sent in the provider’s authentication header only for the request; it is not written to preferences, logs, or learning ZIPs. Changing providers clears the previous key and result. The app does not automatically switch providers or models. Cloud providers and any remote custom endpoint receive the data you confirm, apply their own retention and processing terms, and may process it outside your country. Check their policies and pricing before sending. Local Ollama uses a loopback endpoint; Ollama Cloud is a cloud service.

THIRD-PARTY SOFTWARE AND RIGHTS
The six-page interface uses the Python standard library, Tcl/Tk, and Pillow for image operations. Optional Playwright is used by separate worker/adapter commands and is not loaded by this six-page app. No analytics, advertising, payment, or push-notification SDK is integrated into this app. Use the dependency/license links below for current license information. You can inspect, edit, export, move to recoverable trash, and restore local learning data in Learning Data. Send requests to access, correct, export, or delete information you have provided to Kingsley at kingsleygithub@outlook.com; local files and exports can also be managed directly from their saved locations. Select a link to view the Windows app terms, privacy practices, copyright, or accessibility information in your browser.

ACCESSIBILITY
The notice and About text can be scrolled and enlarged with the visible A− / A+ controls. Buttons and checkboxes are keyboard focusable. This code-only review does not establish screen-reader or rendered-contrast conformance. Report accessibility barriers to kingsleygithub@outlook.com.
"""


@dataclass(frozen=True)
class NoticeDecision:
    accepted: bool
    remembered: bool
    persistence_succeeded: bool


def notice_acceptance_path(local_app_data: str | os.PathLike[str] | None = None) -> Path | None:
    """Return the independent per-user notice path without creating directories."""
    if sys.platform.startswith("linux"):
        try:
            from shadowplayer_worker.privacy.linux_storage import linux_config_base, require_local_path

            base = linux_config_base() if local_app_data is None else Path(local_app_data)
            target = base / NOTICE_ACCEPTANCE_RELATIVE_PATH
            require_local_path(target)
            return target
        except (OSError, TypeError, ValueError):
            return None
    base = local_app_data if local_app_data is not None else os.environ.get("LOCALAPPDATA")
    if not isinstance(base, (str, os.PathLike)) or not os.fspath(base).strip():
        return None
    candidate = Path(base)
    if not candidate.is_absolute() or str(candidate).startswith(("\\\\", "//")):
        return None
    return candidate / NOTICE_ACCEPTANCE_RELATIVE_PATH


def _valid_notice_version(version: object) -> bool:
    if not isinstance(version, str) or not _NOTICE_VERSION_PATTERN.fullmatch(version):
        return False
    try:
        date_part = version[:10]
        return date.fromisoformat(date_part).isoformat() == date_part
    except ValueError:
        return False


def _has_reparse_point(path: Path, file_info) -> bool:
    try:
        info = file_info(path)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    attributes = getattr(info, "st_file_attributes", 0)
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & reparse_flag)


def _safe_notice_target(target: Path, file_info=os.lstat) -> bool:
    """Reject a reparse point at the app folder or decision file before I/O."""
    if (_has_reparse_point(target.parent, file_info)
            or _has_reparse_point(target, file_info)):
        return False
    if sys.platform.startswith("linux") and file_info is _DEFAULT_LSTAT:
        try:
            from shadowplayer_worker.privacy.linux_storage import require_local_path

            require_local_path(target)
        except (OSError, TypeError, ValueError):
            return False
    return True


def read_notice_version(path: str | os.PathLike[str] | None, *,
                        file_info=os.lstat, open_binary=None) -> str | None:
    """Read a bounded, duplicate-free record; all failures fail closed."""
    if path is None:
        return None
    target = Path(path)
    if not _safe_notice_target(target, file_info):
        return None

    def reject_duplicate_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate notice record key")
            result[key] = value
        return result

    try:
        opener = open_binary or (lambda candidate: candidate.open("rb"))
        with opener(target) as stream:
            payload = stream.read(NOTICE_ACCEPTANCE_MAX_BYTES + 1)
        if len(payload) > NOTICE_ACCEPTANCE_MAX_BYTES:
            return None
        document = json.loads(
            payload.decode("utf-8"), object_pairs_hook=reject_duplicate_keys,
        )
    except (OSError, UnicodeError, ValueError, TypeError):
        return None
    if (not isinstance(document, dict) or set(document) != {"version"}
            or not _valid_notice_version(document.get("version"))):
        return None
    return document["version"]


def notice_is_current(path: str | os.PathLike[str] | None,
                      version: str = NOTICE_VERSION) -> bool:
    """Return true only when a valid local decision matches this notice version."""
    return _valid_notice_version(version) and read_notice_version(path) == version


def _atomic_write_notice_payload(target: Path, payload: bytes) -> bool:
    # OpenAI-Codex_beta_protocol
    stage = None
    stage_identity = None
    try:
        if type(payload) is not bytes:
            return False
        if not _safe_notice_target(target):
            return False
        if sys.platform.startswith("linux"):
            from shadowplayer_worker.privacy.linux_storage import ensure_private_directory

            ensure_private_directory(target.parent)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
        if not _safe_notice_target(target):
            return False
        stage = target.with_name(f".notice-acceptance-{uuid.uuid4().hex}.tmp")
        try:
            os.lstat(stage)
            return False
        except FileNotFoundError:
            pass

        def file_identity(path):
            try:
                info = os.lstat(path)
            except FileNotFoundError:
                return None
            if (_has_reparse_point(path, lambda _path: info)
                    or not stat.S_ISREG(info.st_mode)):
                return False
            return (
                info.st_dev, info.st_ino, info.st_size,
                info.st_mtime_ns, info.st_ctime_ns, info.st_mode,
            )

        target_identity = file_identity(target)
        if target_identity is False:
            return False
        if not _safe_notice_target(stage) or not _safe_notice_target(target):
            return False
        write_result = write_verified_exclusive(stage, payload)
        if write_result is not None:
            return False
        staged_identity = file_identity(stage)
        if isinstance(staged_identity, tuple):
            stage_identity = staged_identity
        if stage_identity is None:
            return False
        if stage_identity[2] != len(payload):
            return False
        if not _safe_notice_target(stage) or not _safe_notice_target(target):
            return False
        if file_identity(stage) != stage_identity:
            return False
        with stage.open("rb") as stream:
            staged_bytes = stream.read(len(payload) + 1)
        if staged_bytes != payload or file_identity(stage) != stage_identity:
            return False
        if not _safe_notice_target(target) or file_identity(target) != target_identity:
            return False
        if not _safe_notice_target(stage) or file_identity(stage) != stage_identity:
            return False

        if target_identity is None:
            if os.name == "nt":
                os.rename(stage, target)
            else:
                os.link(stage, target)
                stage.unlink()
        else:
            os.replace(stage, target)
        stage = None
        stage_identity = None
        return True
    except (OSError, TypeError, ValueError):
        return False
    finally:
        if stage is not None and isinstance(stage_identity, tuple):
            try:
                if file_identity(stage) == stage_identity:
                    stage.unlink(missing_ok=True)
            except OSError:
                pass


def _write_notice_version(path: str | os.PathLike[str] | None, version: str) -> bool:
    if path is None or not _valid_notice_version(version):
        return False
    target = Path(path)
    payload = json.dumps({"version": version}, ensure_ascii=True,
                         separators=(",", ":")).encode("utf-8")
    return _atomic_write_notice_payload(target, payload)


def complete_notice_decision(path: str | os.PathLike[str] | None,
                             accepted: bool, remember: bool,
                             version: str = NOTICE_VERSION) -> NoticeDecision:
    """Persist only a separately opted-in accepted notice version."""
    if type(accepted) is not bool or type(remember) is not bool:
        raise ValueError("Notice decisions must be explicit booleans")
    if not _valid_notice_version(version):
        raise ValueError("Invalid notice version")
    if not accepted:
        return NoticeDecision(False, False, False)
    if not remember:
        return NoticeDecision(True, False, False)
    saved = _write_notice_version(path, version)
    return NoticeDecision(True, saved, saved)


def invalidate_notice_decision(path: str | os.PathLike[str] | None) -> bool:
    """Invalidate a remembered decision without deleting user preferences or files."""
    if path is None:
        return True
    target = Path(path)
    try:
        parent_info = os.lstat(target.parent)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    if _has_reparse_point(target.parent, lambda _path: parent_info):
        return False
    try:
        target_info = os.lstat(target)
    except FileNotFoundError:
        return True
    except OSError:
        return False
    if _has_reparse_point(target, lambda _path: target_info):
        return False
    try:
        if not _safe_notice_target(target):
            return False
    except OSError:
        return False
    return _atomic_write_notice_payload(target, b'{"version":null}')


def scaled_font_size(base_size: int, scale_step: int) -> int:
    """Clamp the explicit accessibility text-size controls to a readable range."""
    if type(base_size) is not int or type(scale_step) is not int:
        raise ValueError("Font sizes must be integers")
    return max(9, min(26, base_size + scale_step * 2))


def notice_dialog_geometry(screen_width: int, screen_height: int) -> tuple[int, int, int, int]:
    """Fit the notice within the reported screen dimensions and center it."""
    if (type(screen_width) is not int or type(screen_height) is not int
            or screen_width < 320 or screen_height < 320):
        raise ValueError("Invalid screen dimensions")
    width = min(1024, max(320, screen_width - 40))
    height = min(820, max(320, screen_height - 60))
    return width, height, (screen_width - width) // 2, (screen_height - height) // 2


def build_disclosure_text(current_year: int) -> str:
    """Return the local disclosure with the current copyright year."""
    if type(current_year) is not int or not 2000 <= current_year <= 9999:
        raise ValueError("Invalid copyright year")
    return NOTICE_BODY.replace("{PRODUCT_VERSION_LABEL}", PRODUCT_VERSION_LABEL).replace(
        "{NOTICE_VERSION}", NOTICE_VERSION,
    ).replace("{NOTICE_LAST_UPDATED}", NOTICE_LAST_UPDATED).replace(
        "{BUILD_IDENTITY_LABEL}", build_identity_label(),
    ).replace("{APP_PREFERENCES_PATH}", _storage_path_disclosure("app-preferences.json")).replace(
        "{NOTICE_ACCEPTANCE_PATH}", _storage_path_disclosure("notice-acceptance.json"),
    ).replace("© 2026 Kingsley", f"© {current_year} Kingsley")


def _storage_path_disclosure(filename: str) -> str:
    """Describe only the platform path convention, not a user's expanded home path."""
    if sys.platform.startswith("linux"):
        return (
            f"$XDG_CONFIG_HOME/ShadowPlayer/{filename} "
            f"(or ~/.config/ShadowPlayer/{filename} when unset)"
        )
    return f"%LOCALAPPDATA%/ShadowPlayer/{filename}"


# Signature: OpenAI-Codex_LinuxData
# Signature: OpenAI-Codex_LinuxCore
# OpenAI-Codex_snapshot111_identity
