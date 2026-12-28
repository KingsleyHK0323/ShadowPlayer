"""Consent-based update dialog. OpenAI-Codex_SourceCode02."""

from __future__ import annotations

from queue import Empty, Queue
from subprocess import TimeoutExpired
from threading import Event, Lock, Thread

from . import display_language
from .update_service import UpdateCancellation, UpdateCheckResult, UpdateConnectionError, UpdateService

_NATIVE_CHECK = UpdateService.check
_NATIVE_CHECK_RESULT = UpdateService.check_result

# Serialize startup checks and manual transfers across update dialogs. OpenAI-Codex_SourceCode02
class _UpdateNetworkBusy(RuntimeError):
    """Another update check or download is still running."""


_UPDATE_NETWORK_LOCK = Lock()


def _run_update_network(cancelled, operation):
    if not _UPDATE_NETWORK_LOCK.acquire(blocking=False):
        raise _UpdateNetworkBusy()
    try:
        if cancelled.is_set():
            raise RuntimeError("The update operation was canceled.")
        return operation()
    finally:
        _UPDATE_NETWORK_LOCK.release()


# Only the service's transport classification selects these messages. OpenAI-Codex_SourceCode02
_UPDATE_NETWORK_BUSY = (
    "Another update operation is running. Wait for it to finish, then select Check selected package."
)
_CHECK_CONNECTION_FAILED = (
    "A connection problem prevented the update check. Check your connection, then select Check selected package again."
)
_DOWNLOAD_CONNECTION_FAILED = (
    "A connection problem interrupted the download. Check your connection, then check the selected package again."
)

_MSI_MISSING_SOURCE = (
    "If Windows asks for a missing installer from an earlier version, cancel the installation. "
    "Keep your learning files and other user data.")
_MSI_SELECT_SETUP = (
    "Select Windows setup (EXE) and check it separately. "
    "Use it only if it is verified and matches this MSI's version.")
_MSI_REOPEN_FOR_SETUP = (
    "Close this window and reopen the manual update check to select Windows setup (EXE). "
    "Use it only if it is verified and matches this MSI's version.")
_MSI_ORIGINAL_SOURCE = (
    "If that Setup is unavailable or the upgrade still fails, follow the Windows prompt and provide "
    "the official MSI for the installed version. Do not rename an MSI from another version. "
    "This may not resolve the issue.")

_OFFER_DETAILS = (
    "Source: {0}\nVersion: {1}\nPublisher: KingsleyHK0323 (unsigned)\n"
    "File: {2}\nSize: {3} bytes\nSHA-256: {4}"
)


# OpenAI-Codex_SourceCode02: warn before the 1.1.1 installer is opened.
_UPGRADE_111_WARNING = (
    "This upgrade replaces the verified older ShadowPlayer program. After a successful upgrade, confirm on first start whether to remove verified old ShadowPlayer data "
    "for this account. Back up your learning data and settings before installing. No backup is created automatically."
)


# Each row is en-US, en-GB, zh-HK, zh-TW, zh-CN.
MESSAGES = {
    # OpenAI-Codex_SourceCode02
    _UPGRADE_111_WARNING: (
        _UPGRADE_111_WARNING, _UPGRADE_111_WARNING,
        "此升級會取代已核實的舊 ShadowPlayer 程式。升級成功後，首次啟動時請確認是否移除本帳戶已核實的舊 ShadowPlayer 資料。安裝前請備份學習資料及設定。程式不會自動備份。",
        "此升級會取代已驗證的舊 ShadowPlayer 程式。升級成功後，首次啟動時請確認是否移除此帳戶已驗證的舊 ShadowPlayer 資料。安裝前請備份學習資料與設定。程式不會自動備份。",
        "此升级会替换已验证的旧 ShadowPlayer 程序。升级成功后，首次启动时请确认是否移除此账户已验证的旧 ShadowPlayer 数据。安装前请备份学习数据和设置。程序不会自动备份。"),
    _UPDATE_NETWORK_BUSY: (
        _UPDATE_NETWORK_BUSY,
        _UPDATE_NETWORK_BUSY,
        "另一項更新作業正在進行。請等候完成後選擇「檢查所選套件」。",
        "另一項更新作業正在執行。請等待完成後選擇「檢查所選套件」。",
        "另一项更新操作正在进行。请等待完成后选择“检查所选软件包”。"),
    "Software updates": ("Software updates", "Software updates", "軟件更新", "軟體更新", "软件更新"),
    "Update available. Choose the package format you use.": (
        "Update available. Choose the package format you use.",
        "Update available. Choose the package format you use.",
        "有可用更新。請選擇你使用的套件格式。",
        "有可用更新。請選擇你使用的套件格式。",
        "有可用更新。请选择你使用的软件包格式。"),
    "Available version: {0}": (
        "Available version: {0}", "Available version: {0}", "可用版本：{0}", "可用版本：{0}", "可用版本：{0}"),
    "Update check failed. Select Check selected package to try again.": (
        "Update check failed. Select Check selected package to try again.",
        "Update check failed. Select Check selected package to try again.",
        "更新檢查失敗。請選擇「檢查所選套件」重試。",
        "更新檢查失敗。請選擇「檢查所選套件」再試一次。",
        "更新检查失败。请选择“检查所选软件包”重试。"),
    _CHECK_CONNECTION_FAILED: (
        _CHECK_CONNECTION_FAILED,
        _CHECK_CONNECTION_FAILED,
        "連線問題令更新檢查無法完成。請檢查網絡連線，再選擇「檢查所選套件」。",
        "因連線問題無法完成更新檢查。請檢查網路連線，再選擇「檢查所選套件」。",
        "连接问题导致无法完成更新检查。请检查网络连接，再选择“检查所选软件包”。"),
    "The installer requested a restart. Restart Windows when you are ready.": (
        "The installer requested a restart. Restart Windows when you are ready.",
        "The installer requested a restart. Restart Windows when you are ready.",
        "安裝程式要求重新啟動。請在方便時重新啟動 Windows。",
        "安裝程式要求重新啟動。請在方便時重新啟動 Windows。",
        "安装程序要求重新启动。请在方便时重新启动 Windows。"),
    "Install the MSI manually in Windows File Explorer.": (
        "Install the MSI manually in Windows File Explorer.",
        "Install the MSI manually in Windows File Explorer.",
        "請在 Windows 檔案總管手動開啟 MSI 安裝。",
        "請在 Windows 檔案總管手動開啟 MSI 安裝。",
        "请在 Windows 文件资源管理器中手动打开 MSI 进行安装。"),
    "MSI verified. Open the file shown in Windows File Explorer to install it.": (
        "MSI verified. Open the file shown in Windows File Explorer to install it.",
        "MSI verified. Open the file shown in Windows File Explorer to install it.",
        "已核實 MSI。請在 Windows 檔案總管開啟所示檔案以安裝。",
        "已驗證 MSI。請在 Windows 檔案總管開啟所示檔案以安裝。",
        "已验证 MSI。请在 Windows 文件资源管理器中打开所示文件进行安装。"),
    _MSI_MISSING_SOURCE: (
        _MSI_MISSING_SOURCE, _MSI_MISSING_SOURCE,
        "如果 Windows 要求提供遺失的舊版安裝檔，請取消安裝。保留你的學習檔案及其他使用者資料。",
        "如果 Windows 要求提供遺失的舊版安裝檔，請取消安裝。保留學習檔案及其他使用者資料。",
        "如果 Windows 要求提供缺失的旧版安装文件，请取消安装。保留学习文件及其他用户数据。"),
    _MSI_SELECT_SETUP: (
        _MSI_SELECT_SETUP, _MSI_SELECT_SETUP,
        "請選擇「Windows 安裝程式 (EXE)」並另行檢查。只有在檔案已核實且與此 MSI 版本相同時，才可使用。",
        "請選擇「Windows 安裝程式 (EXE)」並另外檢查。只有在檔案已驗證且與此 MSI 版本相同時，才可使用。",
        "请选择“Windows 安装程序 (EXE)”并单独检查。仅在文件已验证且与此 MSI 版本相同时使用。"),
    _MSI_REOPEN_FOR_SETUP: (
        _MSI_REOPEN_FOR_SETUP, _MSI_REOPEN_FOR_SETUP,
        "請關閉此視窗，重新開啟手動更新檢查，再選擇「Windows 安裝程式 (EXE)」。"
        "只有在檔案已核實且與此 MSI 版本相同時，才可使用。",
        "請關閉此視窗，重新開啟手動更新檢查，再選擇「Windows 安裝程式 (EXE)」。"
        "只有在檔案已驗證且與此 MSI 版本相同時，才可使用。",
        "请关闭此窗口，重新打开手动更新检查，再选择“Windows 安装程序 (EXE)”。"
        "仅在文件已验证且与此 MSI 版本相同时使用。"),
    _MSI_ORIGINAL_SOURCE: (
        _MSI_ORIGINAL_SOURCE, _MSI_ORIGINAL_SOURCE,
        "如無法取得該安裝程式，或升級仍然失敗，請依照 Windows 提示，提供與目前已安裝版本相符的官方 MSI。"
        "切勿將其他版本的 MSI 改名代用。此方法未必能解決問題。",
        "若無法取得該安裝程式，或升級仍失敗，請依照 Windows 提示，提供與目前已安裝版本相符的官方 MSI。"
        "請勿將其他版本的 MSI 改名代用。此方法不一定能解決問題。",
        "如果无法获取该安装程序或升级仍然失败，请按照 Windows 提示，提供与当前已安装版本匹配的官方 MSI。"
        "请勿将其他版本的 MSI 改名代用。此方法不一定能解决问题。"),
    "Extract the tar.gz archive manually.": (
        "Extract the tar.gz archive manually.",
        "Extract the tar.gz archive manually.",
        "請手動解壓 tar.gz 封存檔。",
        "請手動解壓縮 tar.gz 壓縮檔。",
        "请手动解压 tar.gz 压缩包。"),
    "Download failed. Check the selected package again before choosing a download folder.": (
        "Download failed. Check the selected package again before choosing a download folder.",
        "Download failed. Check the selected package again before choosing a download folder.",
        "下載失敗。請先重新檢查所選套件，再選擇下載資料夾。",
        "下載失敗。請先重新檢查所選套件，再選擇下載資料夾。",
        "下载失败。请先重新检查所选软件包，再选择下载文件夹。"),
    _DOWNLOAD_CONNECTION_FAILED: (
        _DOWNLOAD_CONNECTION_FAILED,
        _DOWNLOAD_CONNECTION_FAILED,
        "下載因連線問題中斷。請檢查網絡連線，再重新檢查所選套件。",
        "下載因連線問題中斷。請檢查網路連線，再重新檢查所選套件。",
        "下载因连接问题中断。请检查网络连接，再重新检查所选软件包。"),
    "Choose a package type": ("Choose a package type", "Choose a package type", "選擇套件類型", "選擇套件類型", "选择软件包类型"),
    "Windows setup (EXE)": ("Windows setup (EXE)", "Windows setup (EXE)", "Windows 安裝程式 (EXE)", "Windows 安裝程式 (EXE)", "Windows 安装程序 (EXE)"),
    "Windows Installer (MSI)": ("Windows Installer (MSI)", "Windows Installer (MSI)", "Windows Installer (MSI)", "Windows Installer (MSI)", "Windows Installer (MSI)"),
    "Debian package (DEB)": ("Debian package (DEB)", "Debian package (DEB)", "Debian 套件 (DEB)", "Debian 套件 (DEB)", "Debian 软件包 (DEB)"),
    "Linux archive (tar.gz)": ("Linux archive (tar.gz)", "Linux archive (tar.gz)", "Linux 封存檔 (tar.gz)", "Linux 壓縮檔 (tar.gz)", "Linux 压缩包 (tar.gz)"),
    "Check selected package": ("Check selected package", "Check selected package", "檢查所選套件", "檢查所選套件", "检查所选软件包"),
    "DEB verified. Install it manually from the location shown.": (
        "DEB verified. Install it manually from the location shown.",
        "DEB verified. Install it manually from the location shown.",
        "DEB 已核實。請從顯示的位置手動安裝。",
        "DEB 已驗證。請從顯示的位置手動安裝。",
        "DEB 已验证。请从显示的位置手动安装。"),
    "Allow a GitHub release check?": ("Allow a GitHub release check?", "Allow a GitHub release check?", "允許檢查 GitHub 發行版本？", "允許檢查 GitHub 發行版本？", "允许检查 GitHub 发布版本？"),
    "Allow automatic GitHub release checks at startup? Change this in Settings.": (
        "Allow automatic GitHub release checks at startup? Change this in Settings.",
        "Allow automatic GitHub release checks at startup? Change this in Settings.",
        "允許啟動時自動檢查 GitHub 發行版本？你可在設定中更改。",
        "允許啟動時自動檢查 GitHub 發行版本？你可以在設定中變更。",
        "允许启动时自动检查 GitHub 发布版本？你可以在设置中更改。"),
    "GitHub will receive a request. No account token is sent.": ("GitHub will receive a request. No account token is sent.", "GitHub will receive a request. No account token is sent.", "GitHub 會收到請求。不會傳送帳戶權杖。", "GitHub 會收到請求。不會傳送帳號權杖。", "GitHub 会收到请求。不会发送账户令牌。"),
    "Checking for updates…": ("Checking for updates…", "Checking for updates…", "正在檢查更新…", "正在檢查更新…", "正在检查更新…"),
    "No newer verified release is available.": ("No newer verified release is available.", "No newer verified release is available.", "沒有較新的已核實發行版本。", "沒有較新的已核實發行版本。", "没有更新的已核实发布版本。"),
    "A newer release exists. Verifiable packages are not yet available for this platform.": (
        "A newer release exists. Verifiable packages are not yet available for this platform.",
        "A newer release exists. Verifiable packages are not yet available for this platform.",
        "有較新的發行版本。此平台暫未有可核實的套件。",
        "有較新的發行版本。此平台目前尚無可驗證的套件。",
        "有较新的发行版本。此平台暂未提供可验证的软件包。"),
    "Update verification failed or was cancelled.": ("Update verification failed or was cancelled.", "Update verification failed or was cancelled.", "更新核實失敗或已取消。", "更新核實失敗或已取消。", "更新核实失败或已取消。"),
    _OFFER_DETAILS: (
        "Source: {0}\nVersion: {1}\nPublisher: KingsleyHK0323 (unsigned)\nFile: {2}\nSize: {3} bytes\nSHA-256: {4}",
        "Source: {0}\nVersion: {1}\nPublisher: KingsleyHK0323 (unsigned)\nFile: {2}\nSize: {3} bytes\nSHA-256: {4}",
        "來源：{0}\n版本：{1}\n發行者：KingsleyHK0323（未簽署）\n檔案：{2}\n大小：{3} 位元組\nSHA-256：{4}",
        "來源：{0}\n版本：{1}\n發行者：KingsleyHK0323（未簽署）\n檔案：{2}\n大小：{3} 位元組\nSHA-256：{4}",
        "来源：{0}\n版本：{1}\n发布者：KingsleyHK0323（未签名）\n文件：{2}\n大小：{3} 字节\nSHA-256：{4}"),
    "Download": ("Download", "Download", "下載", "下載", "下载"),
    "Download this file to a folder you choose?": ("Download this file to a folder you choose?", "Download this file to a folder you choose?", "將此檔案下載至你選擇的資料夾？", "將此檔案下載至你選擇的資料夾？", "将此文件下载到你选择的文件夹？"),
    "Choose download folder": ("Choose download folder", "Choose download folder", "選擇下載資料夾", "選擇下載資料夾", "选择下载文件夹"),
    "Downloading and verifying…": ("Downloading and verifying…", "Downloading and verifying…", "正在下載及核實…", "正在下載並核實…", "正在下载并核实…"),
    "File verified. Confirm before opening the installer.": ("File verified. Confirm before opening the installer.", "File verified. Confirm before opening the installer.", "檔案已核實。開啟安裝程式前請確認。", "檔案已核實。開啟安裝程式前請確認。", "文件已核实。打开安装程序前请确认。"),
    "Open installer": ("Open installer", "Open installer", "開啟安裝程式", "開啟安裝程式", "打开安装程序"),
    "Open the verified installer now?": ("Open the verified installer now?", "Open the verified installer now?", "現在開啟已核實的安裝程式？", "現在開啟已核實的安裝程式？", "现在打开已核实的安装程序？"),
    "Installer opened. Follow the system prompts.": ("Installer opened. Follow the system prompts.", "Installer opened. Follow the system prompts.", "已開啟安裝程式。請依照系統提示操作。", "已開啟安裝程式。請依照系統提示操作。", "已打开安装程序。请按照系统提示操作。"),
    "Opening was requested. Follow the system prompts. Installation is not confirmed.": (
        "Opening was requested. Follow the system prompts. Installation is not confirmed.",
        "Opening was requested. Follow the system prompts. Installation is not confirmed.",
        "已要求開啟。請依照系統提示操作。尚未確認安裝。",
        "已要求開啟。請依照系統提示操作。尚未確認安裝。",
        "已请求打开。请按照系统提示操作。尚未确认安装。"),
    "Opening the installer could not be confirmed. Check the selected package again.": (
        "Opening the installer could not be confirmed. Check the selected package again.",
        "Opening the installer could not be confirmed. Check the selected package again.",
        "未能確認已開啟安裝程式。請重新檢查所選套件。",
        "無法確認安裝程式已開啟。請重新檢查所選套件。",
        "无法确认安装程序已打开。请重新检查所选软件包。"),
    "Opening was requested, but the installer result could not be confirmed. Check the selected package again.": (
        "Opening was requested, but the installer result could not be confirmed. Check the selected package again.",
        "Opening was requested, but the installer result could not be confirmed. Check the selected package again.",
        "已要求開啟，但未能確認安裝程式的結果。請重新檢查所選套件。",
        "已要求開啟，但無法確認安裝程式的結果。請重新檢查所選套件。",
        "已请求打开，但无法确认安装程序的结果。请重新检查所选软件包。"),
    "The installer or file handler exited with an error. Check the selected package again.": (
        "The installer or file handler exited with an error. Check the selected package again.",
        "The installer or file handler exited with an error. Check the selected package again.",
        "安裝程式或檔案處理程式以錯誤結束。請重新檢查所選套件。",
        "安裝程式或檔案處理程式以錯誤結束。請重新檢查所選套件。",
        "安装程序或文件处理程序以错误退出。请重新检查所选软件包。"),
    "Windows Setup was canceled.": (
        "Windows Setup was canceled.", "Windows Setup was cancelled.",
        "Windows 安裝已取消。", "Windows 安裝已取消。", "Windows 安装已取消。"),
    "Archive verified. Extract to a new folder and replace the installation manually after closing ShadowPlayer.": (
        "Archive verified. Extract to a new folder and replace the installation manually after closing ShadowPlayer.",
        "Archive verified. Extract to a new folder and replace the installation manually after closing ShadowPlayer.",
        "封存檔已核實。關閉 ShadowPlayer 後，解壓至新資料夾並手動替換安裝。",
        "封存檔已核實。關閉 ShadowPlayer 後，解壓縮至新資料夾並手動替換安裝。",
        "压缩包已核实。关闭 ShadowPlayer 后，解压到新文件夹并手动替换安装。"),
    "No": ("No", "No", "否", "否", "否"),
    "Cancel": ("Cancel", "Cancel", "取消", "取消", "取消"),
    "Close": ("Close", "Close", "關閉", "關閉", "关闭"),
}


def translate(key, language=None):
    code = display_language.current() if language is None else language
    index = {"en-US": 0, "en-GB": 1, "zh-HK": 2, "zh-TW": 3, "zh-CN": 4}.get(code, 0)
    return MESSAGES[key][index]


def _wait_for_exit(process, cancelled):
    """Observe the launcher off the UI thread without terminating it."""
    while not cancelled():
        try:
            code = process.wait(timeout=0.25)
            if type(code) is not int:
                raise ValueError("Invalid launcher status.")
            return code
        except TimeoutExpired:
            continue
    return None


def _ask_package_confirmation(parent, title, message, *, action_text, no_text):
    """Show the complete package review with a scrollable, read-only text area."""
    import tkinter as tk
    from tkinter import ttk

    # OpenAI-Codex_SourceCode01: keep both decisions outside the scrolling details.
    try:
        previous_focus = parent.focus_displayof()
        previous_grab = parent.grab_current()
        if previous_grab is not None and previous_grab.grab_status() != "local":
            return False
        dialog = tk.Toplevel(parent)
    except tk.TclError:
        return False
    accepted = False
    ready = False

    def decline(_event=None):
        dialog.destroy()
        return "break"

    def accept(_event=None):
        nonlocal accepted
        accepted = ready
        dialog.destroy()
        return "break"

    try:
        dialog.title(title)
        dialog.transient(parent)
        frame = ttk.Frame(dialog, padding=12)
        frame.pack(fill="both", expand=True)
        footer = ttk.Frame(frame)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        cancel = ttk.Button(footer, name="package_review_no", text=no_text,
                            command=decline, default="active")
        cancel.pack(fill="x", pady=(0, 4))
        proceed = ttk.Button(footer, name="package_review_accept", text=action_text, command=accept)
        proceed.pack(fill="x")

        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        summary = tk.Text(body, name="package_review_text", width=42, height=12,
                          wrap="char", padx=6, pady=6, takefocus=True)
        scrollbar = ttk.Scrollbar(body, orient="vertical", command=summary.yview)
        scrollbar.pack(side="right", fill="y")
        summary.pack(side="left", fill="both", expand=True)
        summary.configure(yscrollcommand=scrollbar.set)
        summary.insert("1.0", message)
        summary.configure(state="disabled")

        def scroll(distance, unit):
            summary.yview_scroll(distance, unit)
            return "break"

        def move_focus(backward=False):
            (summary.tk_focusPrev() if backward else summary.tk_focusNext()).focus_set()
            return "break"

        summary.bind("<Tab>", lambda _event: move_focus())
        summary.bind("<Shift-Tab>", lambda _event: move_focus(backward=True))
        summary.bind("<ISO_Left_Tab>", lambda _event: move_focus(backward=True))
        for key, distance, unit in (("<Prior>", -1, "pages"), ("<Next>", 1, "pages"),
                                    ("<Up>", -1, "units"), ("<Down>", 1, "units")):
            summary.bind(key, lambda _event, step=distance, count=unit: scroll(step, count))
        dialog.bind("<Escape>", decline)
        dialog.bind("<Return>", decline)
        proceed.bind("<Return>", accept)
        dialog.protocol("WM_DELETE_WINDOW", decline)

        dialog.update_idletasks()
        max_width, max_height = dialog.maxsize()
        dialog.minsize(min(max_width, footer.winfo_reqwidth() + 24),
                       min(max_height, footer.winfo_reqheight() + 104))
        if not dialog.winfo_viewable():
            dialog.wait_visibility()
        dialog.grab_set()
        cancel.focus_set()
        ready = True
        parent.wait_window(dialog)
    except tk.TclError:
        return False
    finally:
        try:
            if dialog.winfo_exists():
                dialog.destroy()
            if (previous_grab is not None and parent.winfo_exists() and previous_grab.winfo_viewable()
                    and parent.grab_current() is None):
                previous_grab.grab_set()
            if (parent.winfo_exists() and previous_focus is not None and previous_focus.winfo_viewable()
                    and previous_focus.winfo_toplevel() is parent
                    and parent.focus_displayof() in (None, parent)):
                previous_focus.focus_set()
        except (tk.TclError, KeyError):
            pass  # The owner may have closed while the confirmation was visible.
    return accepted and bool(parent.winfo_exists())


def open_update_dialog(parent, *, current_version, platform, channel, language=None,
                       service=None, kind=None, permission_current=None, _offer=None,
                       _cancellation=None):
    """Open a nonblocking dialog. Network and installer actions require separate consent."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    from .desktop_theme import COLORS

    service = service if service is not None else UpdateService()
    def locale_code():
        return display_language.current() if language is None else language

    rendered_code = locale_code()

    def tr(key):
        return translate(key, locale_code())

    parent_window = parent.winfo_toplevel()
    try:
        previous_focus = parent_window.focus_displayof()
        if (previous_focus is parent_window or previous_focus is not None
                and previous_focus.winfo_toplevel() is not parent_window):
            previous_focus = None
    except (tk.TclError, KeyError):
        previous_focus = None
    window = tk.Toplevel(parent)
    window.title(tr("Software updates"))
    window.transient(parent_window)
    initial_minimum_width, _ = window.minsize()
    frame_padding, footer_gap, progress_gap = 12, 8, 4
    frame = ttk.Frame(window, padding=frame_padding)
    frame.pack(fill="both", expand=True)
    footer = ttk.Frame(frame)
    footer.pack(side="bottom", fill="x", pady=(footer_gap, 0))
    progress_label = ttk.Label(
        footer, text="", takefocus=False, justify="left",
        wraplength=max(1, initial_minimum_width - 2 * frame_padding),
    )
    progress_key = None

    scroll_frame = ttk.Frame(frame)
    scroll_frame.pack(fill="both", expand=True)
    scroll_frame.columnconfigure(0, weight=1)
    scroll_frame.rowconfigure(0, weight=1)
    focus_inset = 1
    viewport = tk.Canvas(
        scroll_frame, width=420, height=270, borderwidth=0, takefocus=True,
        background=COLORS["background"], highlightbackground=COLORS["border"],
        highlightcolor=COLORS["focus"], highlightthickness=focus_inset,
    )
    viewport.grid(row=0, column=0, sticky="nsew")
    vertical = ttk.Scrollbar(scroll_frame, orient="vertical", command=viewport.yview)
    vertical.grid(row=0, column=1, sticky="ns")
    horizontal = ttk.Scrollbar(scroll_frame, orient="horizontal", command=viewport.xview)
    horizontal.grid(row=1, column=0, sticky="ew")
    viewport.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
    content = ttk.Frame(viewport, padding=(4, 0))
    content_item = viewport.create_window(0, 0, anchor="nw", window=content)
    actions = ttk.Frame(content)
    status = tk.StringVar(master=window, value="")
    details = tk.StringVar(master=window, value="")
    status_label = ttk.Label(content, textvariable=status, wraplength=360)
    detail_label = ttk.Label(content, textvariable=details, wraplength=360, justify="left")
    captions = []
    status_keys = ()
    detail_key, detail_args, detail_literal = None, (), ""

    def localized_widget(factory, parent, key, **options):
        widget = factory(parent, text=tr(key), **options)
        captions.append((widget, key))
        return widget

    def render_status(code):
        status.set("\n".join(translate(key, code) for key in status_keys))

    def render_progress(code):
        progress_label.configure(text="" if progress_key is None else translate(progress_key, code))

    def set_progress(key=None):
        nonlocal progress_key
        if key == progress_key:
            return
        was_visible = progress_key is not None
        progress_key = key
        render_progress(locale_code())
        if key is None:
            progress_label.pack_forget()
        elif not was_visible:
            progress_label.pack(fill="x", pady=(0, progress_gap))
        update_minimum_size()

    def render_details(code):
        details.set(detail_literal if detail_key is None
                    else translate(detail_key, code).format(*detail_args))

    def set_status(*keys):
        nonlocal status_keys
        status_keys = tuple(key for key in keys if key)
        render_status(locale_code())

    def set_details(key=None, *args, literal=""):
        nonlocal detail_key, detail_args, detail_literal
        detail_key, detail_args, detail_literal = key, args, literal
        render_details(locale_code())

    events = Queue()
    cancelled = _cancellation if _cancellation is not None else UpdateCancellation()
    packages = {
        "windows": (("setup", "Windows setup (EXE)"), ("msi", "Windows Installer (MSI)")),
        "linux": (("deb", "Debian package (DEB)"), ("tar", "Linux archive (tar.gz)")),
    }.get(platform, ()) if type(platform) is str else ()
    kinds = tuple(value for value, _label in packages)
    choose = _offer is None or kind is None
    initial = kind if kind is not None else (kinds[0] if _offer is None and kinds else "")
    selected_package = tk.StringVar(master=window, value=initial if initial in kinds else "")
    state = {
        "selection": selected_package.get(), "generation": 0, "notice": _offer if choose else None,
        "offer": None, "verified": None, "checked": False,
        "busy": False, "confirming": False, "closed": False,
    }
    package_buttons = []
    check_button = None
    if choose and packages:
        package_frame = ttk.Frame(content)
        package_frame.pack(fill="x", pady=(8, 0))
        localized_widget(ttk.Label, package_frame, "Choose a package type").pack(anchor="w")
        for value, label in packages:
            radio = localized_widget(ttk.Radiobutton, package_frame, label,
                                     variable=selected_package, value=value, takefocus=True)
            radio.pack(anchor="w")
            package_buttons.append(radio)

    def permitted():
        if cancelled.is_set():
            return False
        if permission_current is None:
            return True
        try:
            allowed = permission_current() is True
        except Exception:
            allowed = False
        if not allowed:
            cancelled.set()
        return allowed

    pending = set()

    def schedule(callback, *, delay=None):
        if state["closed"]:
            return

        def run():
            pending.discard(token)
            if not state["closed"]:
                callback()

        token = window.after_idle(run) if delay is None else window.after(delay, run)
        pending.add(token)

    def clear():
        state["closed"] = True
        cancelled.set()
        state["offer"] = state["verified"] = state["notice"] = None
        for token in tuple(pending):
            try:
                window.after_cancel(token)
            except tk.TclError:
                pass  # The parent may already be closing.
        pending.clear()

    def owns_focus():
        try:
            focused = window.focus_displayof()
            return focused is not None and focused.winfo_toplevel() is window
        except (tk.TclError, KeyError):
            return False

    def restore_focus():
        if previous_focus is None:
            return
        try:
            if not (parent_window.winfo_exists() and parent_window.winfo_viewable()
                    and previous_focus.winfo_exists() and previous_focus.winfo_viewable()):
                return
            focused = parent_window.focus_displayof()
            if focused is previous_focus:
                return
            if (focused is None or focused is parent_window
                    or focused.winfo_toplevel() is window):
                previous_focus.focus_set()
        except (tk.TclError, KeyError):
            pass  # Tk can invalidate either control during teardown.

    def destroyed(event):
        if event.widget is window and not state["closed"]:
            give_back = owns_focus()
            clear()
            if give_back:
                restore_focus()

    def close():
        if not state["closed"]:
            give_back = owns_focus()
            clear()
            try:
                window.destroy()
            finally:
                if give_back:
                    restore_focus()

    def current(generation):
        if state["closed"]:
            return False
        if not permitted():
            close()
            return False
        return generation == state["generation"]

    def unavailable():
        return state["busy"] or state["confirming"] or state["closed"]

    def can_open_verified(verified):
        return (verified is not None and verified.offer.kind == state["selection"]
                and (platform, verified.offer.kind) in (("windows", "setup"), ("linux", "deb"))
                and getattr(verified, "manual_install_only", False) is False)

    def msi_source_guidance():
        setup = _MSI_SELECT_SETUP if choose and "setup" in kinds else _MSI_REOPEN_FOR_SETUP
        return _MSI_MISSING_SOURCE, setup, _MSI_ORIGINAL_SOURCE

    def package_guidance(kind):
        if (platform, kind) == ("windows", "msi"):
            return ("Install the MSI manually in Windows File Explorer.", *msi_source_guidance())
        if kind == "tar":
            return ("Extract the tar.gz archive manually.",)
        return ()

    def refresh():
        blocked = unavailable()
        download_button.configure(state="normal" if state["offer"] and not blocked
                                  and not state["verified"] else "disabled")
        install_button.configure(
            state="normal" if can_open_verified(state["verified"]) and not blocked else "disabled",
        )
        if check_button is not None:
            ready = state["selection"] in kinds and not state["checked"] and not blocked
            check_button.configure(state="normal" if ready else "disabled")
        for radio in package_buttons:
            radio.configure(state="disabled" if blocked else "normal")

    def modal(callback):
        state["confirming"] = True
        refresh()
        try:
            return callback()
        finally:
            state["confirming"] = False
            if not state["closed"]:
                refresh()

    def confirm(message):
        return modal(lambda: messagebox.askyesno(
            tr("Software updates"), message, parent=window, default="no"))

    def offer_details(offer):
        return (f"https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/{offer.tag}",
                offer.version, offer.name, offer.size, offer.sha256)

    def confirm_offer(offer, question, action):
        code = locale_code()
        details = translate(_OFFER_DETAILS, code).format(*offer_details(offer))
        message = f"{details}\n\n{translate(question, code)}"
        if action in ("Download", "Open installer") and offer.tag == "Snapshot-v1.1.1":
            message = f"{details}\n\n{translate(_UPGRADE_111_WARNING, code)}\n\n{translate(question, code)}"
        return modal(lambda: _ask_package_confirmation(
            window, translate("Software updates", code), message,
            action_text=translate(action, code), no_text=translate("No", code),
        )) is True

    def submit(operation, function, *, progress=None):
        generation = state["generation"]
        if unavailable() or not current(generation):
            return
        state["busy"] = True
        if progress is not None:
            set_status()
            set_progress(progress)
        refresh()

        start_failed = Event()

        def work():
            if cancelled.is_set() or start_failed.is_set():
                return
            try:
                value = (_run_update_network(cancelled, function)
                         if operation in ("check", "download") else function())
            except _UpdateNetworkBusy:
                result = (operation, generation, False, "busy")
            except UpdateConnectionError:
                category = "connection" if operation in ("check", "download") else None
                result = (operation, generation, False, category)
            except Exception:
                result = (operation, generation, False, None)
            else:
                result = (operation, generation, True, value)
            if not cancelled.is_set() and not start_failed.is_set():
                events.put(result)

        try:
            Thread(target=work, daemon=True).start()
        except Exception:
            # Use the ordinary failure path for this generation. OpenAI-Codex_SourceCode02
            start_failed.set()
            if not cancelled.is_set():
                events.put((operation, generation, False, None))

    def download():
        generation = state["generation"]
        offer = state["offer"]
        if (not current(generation) or unavailable() or not offer or state["verified"]
                or offer.kind != state["selection"]):
            return
        approved = confirm_offer(offer, "Download this file to a folder you choose?", "Download")
        if not current(generation) or not approved or state["offer"] is not offer:
            return
        folder = modal(lambda: filedialog.askdirectory(
            parent=window, title=tr("Choose download folder"), mustexist=True))
        if not current(generation) or not folder or state["offer"] is not offer:
            return
        submit("download", lambda: service.download(offer, folder, consent=True, cancel=cancelled),
               progress="Downloading and verifying…")

    def install():
        generation = state["generation"]
        verified = state["verified"]
        if not current(generation) or unavailable() or not can_open_verified(verified):
            return
        offer = verified.offer
        if state["offer"] is not offer:
            return
        approved = confirm_offer(offer, "Open the verified installer now?", "Open installer")
        if (not current(generation) or not approved or state["verified"] is not verified
                or state["offer"] is not offer):
            return
        def open_verified():
            process = service.install(verified, consent=True, cancel=cancelled)
            if not callable(getattr(process, "wait", None)):
                raise TypeError("Invalid installer process.")
            return process

        submit("install", open_verified)

    def show_offer(value):
        set_status(*(package_guidance(value.kind) or ("Software updates",)))
        set_details(_OFFER_DETAILS, *offer_details(value))

    def selection_changed(*_args):
        chosen = selected_package.get()
        if state["closed"] or chosen == state["selection"]:
            return
        state["selection"] = chosen
        state["generation"] += 1
        state["offer"] = state["verified"] = None
        state["checked"] = False
        notice, state["notice"] = state["notice"], None
        set_progress()
        set_status(*package_guidance(chosen))
        set_details()
        # Only the initial selection can reuse the exact offer already verified at startup.
        if notice is not None and chosen in kinds and chosen == notice.kind:
            state["checked"] = True
            state["offer"] = notice
            show_offer(notice)
        refresh()

    # OpenAI-Codex_SourceCode02: an uncertain or interrupted handoff cannot reuse a download.
    def reset_for_recheck(message):
        state["offer"] = state["verified"] = state["notice"] = None
        state["checked"] = False
        set_details()
        set_status(message)

    def check_failed(*, connection=False):
        reset_for_recheck(
            _CHECK_CONNECTION_FAILED if connection
            else "Update check failed. Select Check selected package to try again."
        )

    def download_failed(*, connection=False):
        reset_for_recheck(
            _DOWNLOAD_CONNECTION_FAILED if connection
            else "Download failed. Check the selected package again before choosing a download folder."
        )

    def monitor_failed():
        reset_for_recheck(
            "Opening was requested, but the installer result could not be confirmed. Check the selected package again."
        )


    def poll():
        if not current(state["generation"]):
            return
        refresh_locale()
        try:
            operation, generation, ok, value = events.get_nowait()
        except Empty:
            pass
        else:
            state["busy"] = False
            set_progress()
            if generation != state["generation"]:
                refresh()
                schedule(poll, delay=100)
                return
            if not ok:
                if value == "busy" and operation in ("check", "download"):
                    reset_for_recheck(_UPDATE_NETWORK_BUSY)
                elif operation == "check":
                    check_failed(connection=value == "connection")
                elif operation == "download":
                    download_failed(connection=value == "connection")
                elif operation == "install":
                    reset_for_recheck("Opening the installer could not be confirmed. Check the selected package again.")
                else:
                    monitor_failed()
            elif operation == "check":
                if value.offer is None:
                    set_status(
                        "A newer release exists. Verifiable packages are not yet available for this platform."
                        if value.newer_packages_unavailable else "No newer verified release is available."
                    )
                elif getattr(value.offer, "kind", None) != state["selection"]:
                    check_failed()
                else:
                    state["offer"] = value.offer
                    show_offer(value.offer)
            elif operation == "download":
                offer = state["offer"]
                path = getattr(value, "path", None)
                if (offer is None or getattr(value, "offer", None) is not offer
                        or offer.kind != state["selection"] or path is None):
                    download_failed()
                else:
                    set_details(literal=str(path))
                    downloaded_kind = offer.kind
                    if can_open_verified(value):
                        state["verified"] = value
                        set_status("File verified. Confirm before opening the installer.")
                    else:
                        state["offer"] = state["verified"] = None
                        if downloaded_kind == "msi":
                            set_status(
                                "MSI verified. Open the file shown in Windows File Explorer to install it.",
                                *msi_source_guidance(),
                            )
                        elif downloaded_kind == "deb":
                            # Report manual handoff before asking to open anything. OpenAI-Codex_SourceCode02
                            set_status("DEB verified. Install it manually from the location shown.")
                        elif downloaded_kind == "tar":
                            set_status("Archive verified. Extract to a new folder and replace the installation manually after closing ShadowPlayer.")
            elif operation == "install":
                state["verified"] = state["offer"] = None
                set_status("Opening was requested. Follow the system prompts. Installation is not confirmed.")
                submit("monitor", lambda: _wait_for_exit(value, cancelled.is_set))
            elif operation == "monitor":
                windows_setup = (platform, state["selection"]) == ("windows", "setup")
                if value == 3010 and windows_setup:
                    set_status("The installer requested a restart. Restart Windows when you are ready.")
                elif value == 1602 and windows_setup:
                    reset_for_recheck("Windows Setup was canceled.")
                elif value is None:
                    monitor_failed()
                elif value != 0:
                    reset_for_recheck(
                        "The installer or file handler exited with an error. Check the selected package again."
                    )
                else:
                    set_status("Opening was requested. Follow the system prompts. Installation is not confirmed.")
            refresh()
        schedule(poll, delay=100)

    def check():
        generation = state["generation"]
        chosen = state["selection"]
        if not current(generation) or unavailable() or state["checked"] or chosen not in kinds:
            return
        approved = confirm(tr("Allow a GitHub release check?") + "\n" +
                           tr("GitHub will receive a request. No account token is sent."))
        if not current(generation):
            return
        if not approved:
            close()
            return
        state["checked"] = True
        state["offer"] = state["verified"] = state["notice"] = None
        set_details()

        def check_selected_package():
            options = dict(platform=platform, channel=channel, kind=chosen, consent=True, cancel=cancelled)
            detailed_check = getattr(type(service), "check_result", None)
            # A legacy override of check() must not be bypassed by an inherited method.
            legacy_override = (detailed_check is _NATIVE_CHECK_RESULT
                               and getattr(service.check, "__func__", None) is not _NATIVE_CHECK)
            if callable(detailed_check) and not legacy_override:
                result = service.check_result(current_version, **options)
                if not isinstance(result, UpdateCheckResult):
                    raise TypeError("Invalid update check result.")
                return result
            return UpdateCheckResult(service.check(current_version, **options))

        submit("check", check_selected_package, progress="Checking for updates…")

    action_buttons = []
    if choose or kinds:
        check_button = localized_widget(ttk.Button, actions, "Check selected package", command=check)
        action_buttons.append(check_button)
    download_button = localized_widget(ttk.Button, actions, "Download", command=download)
    install_button = localized_widget(ttk.Button, actions, "Open installer", command=install)
    action_buttons.extend((download_button, install_button))
    actions.pack(fill="x", pady=(8, 0))
    status_label.pack(anchor="w", pady=(8, 0))
    detail_label.pack(anchor="w", pady=(4, 0))
    cancel_button = localized_widget(ttk.Button, footer, "Cancel", command=close, default="active")
    # Allocate the Cancel button's space before the optional progress row.
    cancel_button.pack(side="bottom", fill="x")
    columns = 0
    layout_width = 420

    def layout_actions(width):
        nonlocal columns, layout_width
        layout_width = width
        cell_width = max(button.winfo_reqwidth() + 8 for button in action_buttons)
        minimum_content = max(widget.winfo_reqwidth() + 16
                              for widget in (*action_buttons, *package_buttons))
        interior_width = max(minimum_content, width - 2 * focus_inset)
        viewport.itemconfigure(content_item, width=interior_width)
        available = max(1, interior_width - 8)
        status_label.configure(wraplength=available)
        detail_label.configure(wraplength=available)
        count = max(1, min(len(action_buttons), available // cell_width))
        if count != columns:
            columns = count
            for index in range(len(action_buttons)):
                actions.columnconfigure(index, weight=int(index < columns))
            for index, button in enumerate(action_buttons):
                button.grid(row=index // columns, column=index % columns,
                            sticky="ew", padx=4, pady=2)

    def update_scroll_region(_event):
        bounds = viewport.bbox("all")
        if bounds is not None:
            viewport.configure(scrollregion=bounds)

    def reveal_focus(event):
        widget = event.widget
        ancestor = widget
        while ancestor is not None and ancestor is not content:
            ancestor = ancestor.master
        if state["closed"] or ancestor is not content:
            return
        bounds = viewport.bbox("all")
        if bounds is None:
            return
        for position, length, visible, extent, view, move in (
            (widget.winfo_rootx() - viewport.winfo_rootx(), widget.winfo_width(),
             viewport.winfo_width(), bounds[2] - bounds[0], viewport.xview, viewport.xview_moveto),
            (widget.winfo_rooty() - viewport.winfo_rooty(), widget.winfo_height(),
             viewport.winfo_height(), bounds[3] - bounds[1], viewport.yview, viewport.yview_moveto),
        ):
            edge = visible - focus_inset
            if position < focus_inset:
                offset = position - focus_inset
            else:
                offset = max(0, position + length - edge)
            if offset and extent > 0:
                move(min(1.0, max(0.0, view()[0] + offset / extent)))

    def scroll(view, distance, unit):
        if not state["closed"]:
            view(distance, unit)
        return "break"

    def update_minimum_size(_event=None):
        if state["closed"]:
            return
        # Leave several current text rows in the viewport below the title bar.
        control_height = cancel_button.winfo_reqheight()
        progress_height = progress_label.winfo_reqheight() + progress_gap if progress_key is not None else 0
        footer_height = max(footer.winfo_reqheight(), control_height + progress_height)
        viewport_height = max(72, 3 * control_height)
        required_height = (2 * frame_padding + footer_gap + footer_height
                           + horizontal.winfo_reqheight() + 2 * focus_inset + viewport_height)
        screen_height = window.winfo_screenheight()
        decoration_margin = min(64, screen_height // 8)
        minimum_height = min(required_height, max(1, screen_height - decoration_margin))

        # The fixed footer must accommodate Cancel at the current Tk font size.
        # OpenAI-Codex_SourceCode01
        required_width = cancel_button.winfo_reqwidth() + 2 * frame_padding
        screen_width = window.winfo_screenwidth()
        side_margin = min(32, screen_width // 8)
        width_limit = max(1, min(window.maxsize()[0], screen_width - side_margin))
        minimum_width = min(max(initial_minimum_width, required_width), width_limit)
        if (minimum_width, minimum_height) != window.minsize():
            window.minsize(minimum_width, minimum_height)

    def layout_footer(event):
        if state["closed"]:
            return
        if event is not None:
            progress_label.configure(wraplength=max(1, event.width))
        update_minimum_size()

    locale_refresh_pending = False

    def refresh_locale(*, reapply=False):
        nonlocal rendered_code
        code = locale_code()
        if code == rendered_code and not reapply:
            return
        rendered_code = code
        window.title(translate("Software updates", code))
        for widget, key in captions:
            widget.configure(text=translate(key, code))
        status_label.configure(textvariable=status)
        detail_label.configure(textvariable=details)
        render_status(code)
        render_details(code)
        render_progress(code)
        layout_actions(layout_width)
        update_minimum_size()

    def queue_locale_refresh(_code):
        nonlocal locale_refresh_pending
        if state["closed"] or locale_refresh_pending:
            return
        locale_refresh_pending = True

        def render():
            nonlocal locale_refresh_pending
            locale_refresh_pending = False
            # The root controller also refreshes ordinary labels and window titles.
            # Restore this dialog's own captions and variables after that pass.
            refresh_locale(reapply=True)

        schedule(render)

    for widget in (window, status_label, detail_label, progress_label, *(widget for widget, _key in captions)):
        widget._shadowplayer_refresh_choice_labels = queue_locale_refresh

    def focus_cancel():
        try:
            focused = window.focus_displayof()
            if focused in (window, parent_window) or (previous_focus is not None and focused is previous_focus):
                cancel_button.focus_set()
        except (tk.TclError, KeyError):
            pass

    def prepare_dialog():
        update_minimum_size()
        focus_cancel()

    viewport.bind("<Configure>", lambda event: layout_actions(event.width), add="+")
    content.bind("<Configure>", update_scroll_region, add="+")
    footer.bind("<Configure>", layout_footer, add="+")
    horizontal.bind("<Configure>", update_minimum_size, add="+")
    cancel_button.bind("<<ThemeChanged>>", lambda _event: schedule(update_minimum_size), add="+")
    window.bind("<FocusIn>", reveal_focus, add="+")
    for sequence, view, distance, unit in (
        ("<Prior>", viewport.yview_scroll, -1, "pages"),
        ("<Next>", viewport.yview_scroll, 1, "pages"),
        ("<Up>", viewport.yview_scroll, -1, "units"),
        ("<Down>", viewport.yview_scroll, 1, "units"),
        ("<Left>", viewport.xview_scroll, -1, "units"),
        ("<Right>", viewport.xview_scroll, 1, "units"),
    ):
        target = window if unit == "pages" else viewport
        target.bind(sequence, lambda _event, view=view, distance=distance, unit=unit:
                    scroll(view, distance, unit), add="+")
    layout_actions(420)
    window.bind("<Destroy>", destroyed, add="+")
    window.bind("<Escape>", lambda _event: (close(), "break")[1])
    window.protocol("WM_DELETE_WINDOW", close)
    selected_package.trace_add("write", selection_changed)
    if _offer is not None and choose:
        set_status("Update available. Choose the package format you use.")
        set_details("Available version: {0}", _offer.version)
    elif _offer is not None and state["selection"] and state["selection"] == _offer.kind:
        state["offer"] = _offer
        state["checked"] = True
        show_offer(_offer)
    refresh()
    schedule(prepare_dialog)
    schedule(poll, delay=100)
    return window


def check_on_startup(parent, *, current_version, platform, channel, permission,
                     on_permission, language=None, service=None, kind=None,
                     permission_current=None, can_present=None):
    """Schedule a quiet check and defer dialogs until the UI can present them.

    Settings owns persistence. Both callbacks that read UI state run on the UI thread.
    Call the returned cancellation callback on withdrawal or close.
    """
    service = service if service is not None else UpdateService()
    cancelled = UpdateCancellation()
    events = Queue()
    state = {"allowed": permission is True, "timer": None, "offer": None, "window": None}

    def allowed():
        if cancelled.is_set() or not state["allowed"]:
            return False
        if permission_current is None:
            return True
        try:
            return permission_current() is True
        except Exception:
            return False

    def cancel():
        """Cancel on the UI thread and discard any deferred offer."""
        cancelled.set()
        timer, state["timer"] = state["timer"], None
        state["offer"] = None
        if timer is not None:
            try:
                parent.after_cancel(timer)
            except Exception:
                pass  # The parent may already have been destroyed.
        window, state["window"] = state["window"], None
        if window is not None:
            try:
                window.destroy()
            except Exception:
                pass

    def schedule(callback, *, delay=None):
        if cancelled.is_set() or state["timer"] is not None:
            return

        def run():
            state["timer"] = None
            if not cancelled.is_set():
                callback()

        try:
            if delay is None:
                state["timer"] = parent.after_idle(run)
            else:
                state["timer"] = parent.after(delay, run)
        except Exception:
            cancel()

    def ready_to_present(resume):
        if can_present is None:
            return True
        try:
            ready = can_present()
        except Exception:
            cancel()
            return False
        if ready is False:
            schedule(resume, delay=250)
        elif ready is not True:
            cancel()
        return ready is True and not cancelled.is_set()

    def present_offer():
        if not allowed():
            cancel()
            return
        if not ready_to_present(present_offer):
            return
        if not allowed():
            cancel()
            return
        offer, state["offer"] = state["offer"], None
        try:
            window = open_update_dialog(
                parent, current_version=current_version, platform=platform,
                channel=channel, language=language, service=service, kind=kind,
                permission_current=allowed, _offer=offer, _cancellation=cancelled)
        except Exception:
            cancel()
            return
        state["window"] = window
        if not allowed():
            cancel()

    def poll():
        if not allowed():
            cancel()
            return
        try:
            offer = events.get_nowait()
        except Empty:
            schedule(poll, delay=100)
            return
        if offer is not None:
            state["offer"] = offer
            present_offer()

    def work():
        if cancelled.is_set():
            return
        try:
            offer = _run_update_network(
                cancelled, lambda: service.check(
                    current_version, platform=platform, channel=channel,
                    kind=kind, consent=True, cancel=cancelled),
            )
        except Exception:
            offer = None  # Startup failures remain quiet.
        if not cancelled.is_set():
            events.put(offer)

    def begin():
        if permission is None:
            if not ready_to_present(begin):
                return
            try:
                from tkinter import messagebox
                tr = lambda key: translate(key, language)
                choice = messagebox.askyesno(
                    tr("Software updates"),
                    tr("Allow automatic GitHub release checks at startup? Change this in Settings.") + "\n" +
                    tr("GitHub will receive a request. No account token is sent."),
                    parent=parent, default="no")
                if cancelled.is_set():
                    return
                on_permission(choice is True)
            except Exception:
                cancel()
                return
            state["allowed"] = choice is True
        if not allowed():
            cancel()
            return
        try:
            Thread(target=work, daemon=True).start()
        except Exception:
            cancel()
            return
        schedule(poll, delay=100)

    if permission is None or permission is True:
        schedule(begin)
    return cancel
