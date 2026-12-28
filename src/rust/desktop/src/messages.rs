//! Five display languages for the native desktop. OpenAI-Codex_Prefs.
//! OpenAI-Codex_native111_disclosure.
//! OpenAI-Codex_ProfileLocale.
//! OpenAI-Codex_UpdateSuccess.
//! OpenAI-Codex_LiveStatus

use slint::{ComponentHandle, ModelRc, SharedString, VecModel};

// Render immediately without retaining the closure or its inputs.
fn status_variants(render: impl Fn(i32) -> SharedString) -> Vec<SharedString> {
    (0..5).map(render).collect()
}

pub fn publish_status(ui: &crate::DeskWindow, render: impl Fn(i32) -> SharedString) {
    let variants = status_variants(render);
    ui.global::<crate::Desk>().set_status_variants(ModelRc::new(VecModel::from(variants)));
}

pub fn tr(lang: i32, us: &str, gb: &str, hk: &str, tw: &str, cn: &str) -> SharedString {
    match lang {
        1 => gb,
        2 => hk,
        3 => tw,
        4 => cn,
        _ => us,
    }
    .into()
}

// OpenAI-Codex_ProfileLocale: retain message identity until the current language is rendered.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ProfileMessage { Manual, Unverified, Checking, NoUpdates, Expired, Cancelled, InstallStarted }

pub fn profile_status(lang: i32, message: ProfileMessage) -> SharedString {
    match message {
        ProfileMessage::Manual => tr(lang, "Download this update manually from the official Releases page and verify the checksum.",
            "Download this update manually from the official Releases page and verify the checksum.",
            "請從官方發行頁手動下載此更新並核對校驗碼。", "請從官方發行頁手動下載此更新並核對校驗碼。",
            "请从官方发布页面手动下载此更新并核对校验和。"),
        ProfileMessage::Unverified => tr(lang, "The operation could not be verified. Review the current state before trying again.",
            "The operation could not be verified. Review the current state before trying again.",
            "無法核實操作。請先檢查目前狀態再重試。", "無法核實操作。請先檢查目前狀態再重試。",
            "无法核实操作。请先检查当前状态再重试。"),
        ProfileMessage::Checking => tr(lang, "Checking the local profile. Select the action again when ready.",
                    "Checking the local profile. Select the action again when ready.",
                    "正在核對本機設定。就緒後請重新選擇操作。", "正在核對本機設定。就緒後請重新選擇操作。",
                    "正在核对本地设置。就绪后请重新选择操作。"),
        ProfileMessage::NoUpdates => tr(lang, "No updates are available.", "No updates are available.",
                                "目前沒有可用更新。", "目前沒有可用更新。", "目前没有可用更新。"),
        ProfileMessage::Expired => tr(lang,
                    "The pending confirmation or update session expired. Review and start the action again.",
                    "The pending confirmation or update session expired. Review and start the action again.",
                    "待確認操作或更新工作階段已逾時。請重新檢查並開始操作。",
                    "待確認操作或更新工作階段已逾時。請重新檢查並開始操作。",
                    "待确认操作或更新会话已超时。请重新检查并开始操作。"),
        ProfileMessage::InstallStarted => tr(lang,
                    "The system installer has started. Follow the system prompts to finish. Installation has not been confirmed.",
                    "The system installer has started. Follow the system prompts to finish. Installation has not been confirmed.",
                    "已啟動系統安裝程式。請按系統提示完成。尚未確認安裝成功。",
                    "已啟動系統安裝程式。請依照系統提示完成。尚未確認安裝成功。",
                    "已启动系统安装程序。请按系统提示完成。尚未确认安装成功。"),
        ProfileMessage::Cancelled => tr(lang, "The pending action was canceled after leaving the page.",
                    "The pending action was canceled after leaving the page.",
                    "已離開頁面，待處理操作已取消。", "已離開頁面，待處理操作已取消。",
                    "已离开页面，待处理操作已取消。"),
    }
}

pub fn notice_text(lang: i32) -> SharedString {
    let body = tr(
        lang,
        "ShadowPlayer Snapshot 1.1.1\n\n\
ShadowPlayer helps you record and review demonstrations, train local numerical models, and practice in its own interface. You choose when to authorize a visible source. Only the selected scope is captured. A selected screen area can include overlapping windows. Masks exclude selected pixels before the retained preview is used. Stop and revoke to clear the active capture scope. Selected-window action requires an authorized window and an unused paused frame no more than ten seconds old. Manually choose one of four directions and confirm each action. Screen rectangles cannot be used. The app revokes capture and AI access, asks Windows to focus the window, rechecks it and its uncovered area, then attempts one fixed key-down/key-up pair. Windows or the game may reject or ignore it. The app can report only that messages were queued, cannot confirm game action, and does not retry or automatically resume capture or AI access.\n\n\
Local data and workspaces\nYou choose learning folders, files, and export destinations, including locations outside the app folder. Workspace backups and recoverable trash remain in the selected workspace. Exported ZIPs and logs remain at the locations you choose. Inspect them before sharing. Confirmed visual labels in learning ZIPs contain numerical descriptors and explicitly confirmed labels, without source images. Optional preferences, recent-project references, and a remembered notice decision are stored in your account's ShadowPlayer settings folder. The notice and preference choices are separate.\n\n\
Updates and AI\nAutomatic update checks are optional. A check contacts the project's GitHub release service. Downloading and installing an update require separate confirmation. AI assist is coming soon. This build does not send local or cloud model requests. Teach, Imitate, and Learning data do not require an AI model.\n\n\
Rights and contact\nCopyright © 2026 Kingsley. All rights reserved. Source code is available under the PolyForm Noncommercial License 1.0.0. No account registration or payment is required. Review the linked terms and privacy notice before agreeing. Contact kingsleygithub@outlook.com or GitHub: KingsleyHK0323.",
        "ShadowPlayer Snapshot 1.1.1\n\n\
ShadowPlayer helps you record and review demonstrations, train local numerical models, and practise in its own interface. You choose when to authorise a visible source. Only the selected scope is captured. A selected screen area can include overlapping windows. Masks exclude selected pixels before the retained preview is used. Stop and revoke to clear the active capture scope. Selected-window action requires an authorized window and an unused paused frame no more than ten seconds old. Manually choose one of four directions and confirm each action. Screen rectangles cannot be used. The app revokes capture and AI access, asks Windows to focus the window, rechecks it and its uncovered area, then attempts one fixed key-down/key-up pair. Windows or the game may reject or ignore it. The app can report only that messages were queued, cannot confirm game action, and does not retry or automatically resume capture or AI access.\n\n\
Local data and workspaces\nYou choose learning folders, files, and export destinations, including locations outside the app folder. Workspace backups and recoverable trash remain in the selected workspace. Exported ZIPs and logs remain at the locations you choose. Inspect them before sharing. Confirmed visual labels in learning ZIPs contain numerical descriptors and explicitly confirmed labels, without source images. Optional preferences, recent-project references, and a remembered notice decision are stored in your account's ShadowPlayer settings folder. The notice and preference choices are separate.\n\n\
Updates and AI\nAutomatic update checks are optional. A check contacts the project's GitHub release service. Downloading and installing an update require separate confirmation. AI assist is coming soon. This build does not send local or cloud model requests. Teach, Imitate, and Learning data do not require an AI model.\n\n\
Rights and contact\nCopyright © 2026 Kingsley. All rights reserved. Source code is available under the PolyForm Noncommercial License 1.0.0. No account registration or payment is required. Review the linked terms and privacy notice before agreeing. Contact kingsleygithub@outlook.com or GitHub: KingsleyHK0323.",
        "ShadowPlayer Snapshot 1.1.1\n\n\
ShadowPlayer 協助你記錄及覆核示範、在本機訓練數值模型，並在程式介面內練習。你決定何時授權可見來源。程式只擷取所選範圍。所選螢幕區域可能包含重疊視窗。遮罩會在使用保留的預覽前排除指定像素。停止並撤銷授權可清除目前擷取範圍。所選視窗操作須使用已授權視窗及十秒內未使用的暫停影格。手動選擇四個方向之一，每次操作均須確認。螢幕矩形無法用於此操作。程式會撤銷擷取與 AI 存取權、要求 Windows 將焦點移至該視窗，重新核對視窗及未遮蔽範圍，再嘗試一組固定的按下與放開訊息。Windows 或遊戲可能拒絕或忽略訊息。程式只能回報訊息已排隊，無法確認遊戲已動作，也不會重試或自動恢復擷取與 AI 存取權。\n\n\
本機資料與工作區\n你可選擇學習資料夾、檔案及匯出位置，包括程式資料夾以外的位置。工作區備份及可還原的垃圾桶保留在所選工作區。匯出的 ZIP 和日誌會留在你選擇的位置。分享前請先檢查。學習 ZIP 中經確認的視覺標籤只含數值描述及明示標籤，不含原始影像。選用的偏好設定、最近專案參照及記住的告知決定存於目前帳戶的 ShadowPlayer 設定資料夾。告知與偏好儲存分開選擇。\n\n\
更新與 AI\n自動檢查更新屬選用。檢查會連接專案的 GitHub 發行服務。下載及安裝更新須分別確認。AI 輔助即將推出。此版本不會傳送本機或雲端模型請求。示範教學、模仿和學習資料不需要 AI 模型。\n\n\
權利與聯絡\n版權 © 2026 Kingsley。保留所有權利。原始碼以 PolyForm Noncommercial License 1.0.0 提供。無須註冊帳戶或付款。同意前請閱讀連結的條款及私隱告知。聯絡 kingsleygithub@outlook.com 或 GitHub：KingsleyHK0323。",
        "ShadowPlayer Snapshot 1.1.1\n\n\
ShadowPlayer 協助你記錄與覆核示範、在本機訓練數值模型，並在程式介面內練習。你決定何時授權可見來源。程式只擷取所選範圍。所選螢幕區域可能包含重疊視窗。遮罩會在使用保留的預覽前排除指定像素。停止並撤銷授權可清除目前擷取範圍。所選視窗操作須使用已授權視窗及十秒內未使用的暫停影格。手動選擇四個方向之一，每次操作均須確認。螢幕矩形無法用於此操作。程式會撤銷擷取與 AI 存取權、要求 Windows 將焦點移至該視窗，重新核對視窗及未遮蔽範圍，再嘗試一組固定的按下與放開訊息。Windows 或遊戲可能拒絕或忽略訊息。程式只能回報訊息已排隊，無法確認遊戲已動作，也不會重試或自動恢復擷取與 AI 存取權。\n\n\
本機資料與工作區\n你可選擇學習資料夾、檔案及匯出位置，包括程式資料夾以外的位置。工作區備份及可還原的垃圾桶保留在所選工作區。匯出的 ZIP 和日誌會留在你選擇的位置。分享前請先檢查。學習 ZIP 中經確認的視覺標籤只含數值描述及明示標籤，不含原始影像。選用的偏好設定、最近專案參照及記住的告知決定存於目前帳戶的 ShadowPlayer 設定資料夾。告知與偏好儲存分開選擇。\n\n\
更新與 AI\n自動檢查更新為選用。檢查會連線至專案的 GitHub 發行服務。下載及安裝更新須分別確認。AI 輔助即將推出。此版本不會傳送本機或雲端模型請求。示範教學、模仿和學習資料不需要 AI 模型。\n\n\
權利與聯絡\n版權 © 2026 Kingsley。保留所有權利。原始碼以 PolyForm Noncommercial License 1.0.0 提供。無須註冊帳戶或付款。同意前請閱讀連結的條款及隱私告知。聯絡 kingsleygithub@outlook.com 或 GitHub：KingsleyHK0323。",
        "ShadowPlayer Snapshot 1.1.1\n\n\
ShadowPlayer 帮助你记录和复核示范、在本机训练数值模型，并在程序界面内练习。你决定何时授权可见来源。程序只捕获所选范围。所选屏幕区域可能包含重叠窗口。遮罩会在使用保留的预览前排除指定像素。停止并撤销授权可清除当前捕获范围。所选窗口操作需要已授权窗口和十秒内未使用的暂停帧。手动选择四个方向之一，每次操作均须确认。屏幕矩形无法用于此操作。程序会撤销捕获与 AI 访问权限、请求 Windows 将焦点移至该窗口，重新核对窗口和未遮蔽区域，再尝试一组固定的按下与释放消息。Windows 或游戏可能拒绝或忽略消息。程序只能报告消息已排队，无法确认游戏已动作，也不会重试或自动恢复捕获与 AI 访问权限。\n\n\
本地数据与工作区\n你可以选择学习文件夹、文件和导出位置，包括程序文件夹以外的位置。工作区备份和可还原的回收站保留在所选工作区。导出的 ZIP 和日志会留在你选择的位置。分享前请先检查。学习 ZIP 中经确认的视觉标签只含数值描述及明确确认的标签，不含原始图像。可选的偏好设置、最近项目引用和记住的告知决定保存在当前帐户的 ShadowPlayer 设置文件夹。告知和偏好存储分别选择。\n\n\
更新与 AI\n自动检查更新为可选。检查会连接项目的 GitHub 发布服务。下载和安装更新需要分别确认。AI 辅助即将推出。此版本不会发送本地或云端模型请求。示范教学、模仿和学习数据不需要 AI 模型。\n\n\
权利与联系\n版权所有 © 2026 Kingsley。保留所有权利。源代码采用 PolyForm Noncommercial License 1.0.0 提供。无需注册帐户或付款。同意前请阅读链接的条款和隐私告知。联系 kingsleygithub@outlook.com 或 GitHub：KingsleyHK0323。",
    );
    let links = tr(
        lang,
        "Terms of use | Privacy | Copyright and IP | Accessibility",
        "Terms of use | Privacy | Copyright and IP | Accessibility",
        "使用條款 | 私隱 | 版權與知識產權 | 無障礙",
        "使用條款 | 隱私 | 版權與智慧財產 | 無障礙",
        "使用条款 | 隐私 | 版权与知识产权 | 无障碍",
    );
    format!(
        "{}\n\n{}\nhttps://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-terms\n\
https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-privacy\n\
https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-ip\n\
https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#app-accessibility\n\
https://polyformproject.org/licenses/noncommercial/1.0.0",
        body, links
    )
    .into()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn status_variants_render_each_language_once_in_order() {
        let calls = std::cell::RefCell::new(Vec::new());
        let variants = status_variants(|lang| {
            calls.borrow_mut().push(lang);
            format!("status-{lang}").into()
        });
        assert_eq!(*calls.borrow(), vec![0, 1, 2, 3, 4]);
        assert_eq!(variants.iter().map(|s| s.as_str()).collect::<Vec<_>>(),
            vec!["status-0", "status-1", "status-2", "status-3", "status-4"]);
    }

    #[test]
    fn profile_messages_and_notice_use_current_language() {
        let messages = [ProfileMessage::Manual, ProfileMessage::Unverified, ProfileMessage::Checking,
            ProfileMessage::NoUpdates, ProfileMessage::Expired, ProfileMessage::Cancelled, ProfileMessage::InstallStarted];
        for message in messages {
            for lang in 0..=4 {
                assert!(!profile_status(lang, message).is_empty());
            }
            assert_ne!(profile_status(0, message), profile_status(3, message));
            assert_ne!(profile_status(3, message), profile_status(4, message));
        }
        for (lang, labels) in [
            (0, ["Teach", "Imitate", "Learning data", "AI assist"]),
            (1, ["Teach", "Imitate", "Learning data", "AI assist"]),
            (2, ["示範教學", "模仿", "學習資料", "AI 輔助"]),
            (3, ["示範教學", "模仿", "學習資料", "AI 輔助"]),
            (4, ["示范教学", "模仿", "学习数据", "AI 辅助"]),
        ] {
            let notice = notice_text(lang).to_string();
            for label in labels { assert!(notice.contains(label)); }
            assert!(notice.contains("https://polyformproject.org/licenses/noncommercial/1.0.0"));
        }
    }
}
