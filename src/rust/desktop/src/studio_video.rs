// OpenAI-Codex_AnnotationMsgAX
// OpenAI-Codex_RecheckHostAH
// OpenAI-Codex_AreaHostAI
// OpenAI-Codex_VideoLocaleAG
// OpenAI-Codex_MomentPreviewAF
// OpenAI-Codex_VideoLanguageAE
// OpenAI-Codex_SceneCueHostZ
// OpenAI-Codex_InventoryHostY
//! OpenAI-Codex_MomentHostX
//! Local video host. The shared engine owns evidence and persistence.
//! OpenAI-Codex_VideoHost52
//! OpenAI-Codex_BatchHost52
//! OpenAI-Codex_BatchPath
//! OpenAI-Codex_PlayerHostU
//! OpenAI-Codex_HostOnlyU
//! OpenAI-Codex_RecoveryHostV
//! OpenAI-Codex_EvidenceHostW
//!
//! Decoder frames are provisional until the source digest has been checked again.
//! Only a finished, bounded batch is handed to the evidence service.

#[path = "video_features.rs"]
mod video_features;
#[path = "video_decoder.rs"]
mod video_decoder;
#[path = "studio_video_view.rs"]
mod view;
#[path = "studio_video_reduce.rs"]
mod reduce;
#[path = "studio_video_batch.rs"]
mod batch;
#[path = "studio_video_player.rs"]
mod player;

use crate::{Desk, DeskWindow, Studio};
use crate::worker::Worker;
use serde::Deserialize;
use serde_json::{json, Value};
use slint::ComponentHandle;
use slint::winit_030::WinitWindowAccessor;
use std::path::{Path, PathBuf};
use video_features::{CenterTrace, FrameFeature, PatchCues, RegionCue, RegionScope};
use std::thread::{self, JoinHandle};
use std::collections::VecDeque;
use std::time::{Duration, Instant};
use video_decoder::{DecodeRequest, DecoderEvent, VerifiedTools, VideoDecoder, VideoDimensions, VideoProbe};
use video_features::{MaskedPreview, Rect};
use view::{Edits, View};

// These labels mirror the service's fixed vocabulary. User values are never translated.
fn video_word(lang: i32, key: &str) -> Option<&'static str> {
    let words = match key {
        "local_ref_clear" => ["References checked. Export under a new name before reviewing deletion if no independent result exists.", "References checked. Export under a new name before reviewing deletion if no independent result exists.", "引用已核對。如未有獨立成果，請先以新名稱匯出，再審查刪除。", "參照已核對。如尚無獨立成果，請先以新名稱匯出，再檢視刪除。", "引用已核对。如尚无独立成果，请先以新名称导出，再审查删除。"],
        "local_ref_shared" => ["File reference checked. More references remain.", "File reference checked. More references remain.", "檔案引用已核對，仍有其他引用。", "檔案參照已核對，仍有其他參照。", "文件引用已核对，仍有其他引用。"],
        "local_committed" => ["The change was saved but a staged file remains. Keep the original, staged file and workspace for manual inspection.", "The change was saved but a staged file remains. Keep the original, staged file and workspace for manual inspection.", "變更已儲存，但仍有暫存檔。請保留原檔、暫存檔及工作區以供人工檢查。", "變更已儲存，但仍有暫存檔。請保留原檔、暫存檔及工作區以供人工檢查。", "更改已保存，但仍有暂存文件。请保留原文件、暂存文件和工作区以供人工检查。"],
        "local_recovery" => ["Recovery could not be verified. Keep the original, staged file and workspace for manual inspection.", "Recovery could not be verified. Keep the original, staged file and workspace for manual inspection.", "無法核實復原。請保留原檔、暫存檔及工作區以供人工檢查。", "無法核實復原。請保留原檔、暫存檔及工作區以供人工檢查。", "无法核实恢复。请保留原文件、暂存文件和工作区以供人工检查。"],
        "local_unbound" => ["The change was saved but source binding was not verified. Check the workspace before any further action.", "The change was saved but source binding was not verified. Check the workspace before any further action.", "變更已儲存，但來源綁定未核實。進一步操作前請檢查工作區。", "變更已儲存，但來源綁定未核實。進一步操作前請檢查工作區。", "更改已保存，但来源绑定未核实。继续操作前请检查工作区。"],
        "local_export" => ["The export was saved but its registration was not verified. Check the destination before any further action.", "The export was saved but its registration was not verified. Check the destination before any further action.", "匯出已儲存，但登記未核實。進一步操作前請檢查目的檔案。", "匯出已儲存，但登記未核實。進一步操作前請檢查目的檔案。", "导出已保存，但登记未核实。继续操作前请检查目标文件。"],
        "limit_timeout" => ["Analysis stopped at the 300-second limit, including pauses. Shorten the clip and start a new authorized analysis. No partial samples were saved.", "Analysis stopped at the 300-second limit, including pauses. Shorten the clip and start a new authorised analysis. No partial samples were saved.", "分析已達 300 秒上限（包括暫停時間）並停止。請縮短片段並重新授權分析。未儲存部分樣本。", "分析已達 300 秒上限（包括暫停時間）並停止。請縮短片段並重新授權分析。未儲存部分樣本。", "分析已达到 300 秒上限（包括暂停时间）并停止。请缩短片段并重新授权分析。未保存部分样本。"],
        "limit_decode" => ["Analysis stopped at a decoding safety limit (at most 18000 frames or 300 seconds including pauses). Shorten the clip before starting a new authorized analysis. No partial samples were saved.", "Analysis stopped at a decoding safety limit (at most 18000 frames or 300 seconds including pauses). Shorten the clip before starting a new authorised analysis. No partial samples were saved.", "分析已因解碼安全上限停止（最多 18000 幀或 300 秒，包括暫停）。請縮短片段後重新授權分析。未儲存部分樣本。", "分析已因解碼安全上限停止（最多 18000 幀或 300 秒，包括暫停）。請縮短片段後重新授權分析。未儲存部分樣本。", "分析已因解码安全上限停止（最多 18000 帧或 300 秒，包括暂停）。请缩短片段后重新授权分析。未保存部分样本。"],
        "r_trust" => ["Trust the human reviews in this exact file only after checking its SHA-256. A checksum does not establish reviewer identity.", "Trust the human reviews in this exact file only after checking its SHA-256. A checksum does not establish reviewer identity.", "核對 SHA-256 後才明確信任此檔的人工審閱。校驗值無法證明審閱者身分。", "核對 SHA-256 後才明確信任此檔案的人工檢視。校驗值無法證明檢視者身分。", "核对 SHA-256 后才明确信任此文件的人工审阅。校验值无法证明审阅者身份。"],
        "r_game" => ["Game", "Game", "遊戲", "遊戲", "游戏"],
        "r_clip" => ["Clip", "Clip", "片段", "片段", "片段"],
        "r_source" => ["Source path", "Source path", "來源路徑", "來源路徑", "来源路径"],
        "r_file" => ["File path", "File path", "檔案路徑", "檔案路徑", "文件路径"],
        "r_start" => ["Start (ms)", "Start (ms)", "開始（毫秒）", "開始（毫秒）", "开始（毫秒）"],
        "r_end" => ["End (ms)", "End (ms)", "結束（毫秒）", "結束（毫秒）", "结束（毫秒）"],
        "r_region" => ["Region (left, top, right, bottom)", "Region (left, top, right, bottom)", "區域（左、上、右、下）", "區域（左、上、右、下）", "区域（左、上、右、下）"],
        "r_masks" => ["Masks (left, top, right, bottom)", "Masks (left, top, right, bottom)", "遮罩（左、上、右、下）", "遮罩（左、上、右、下）", "遮罩（左、上、右、下）"],
        "r_none" => ["None", "None", "無", "無", "无"],
        "r_operation" => ["Operation", "Operation", "操作", "操作", "操作"],
        "r_unlink" => ["Unlink reference", "Unlink reference", "解除參照", "解除參照", "解除引用"],
        "r_clear-cache" => ["Clear cache", "Clear cache", "清除快取", "清除快取", "清除缓存"],
        "s_delete_source" => ["Delete original", "Delete original", "刪除原片", "刪除原始影片", "删除原始视频"],
        "s_unlink_reference" => ["Unlink reference", "Unlink reference", "解除參照", "解除參照", "解除引用"],
        "s_clear_cache" => ["Clear in-memory cache", "Clear in-memory cache", "清除記憶體快取", "清除記憶體快取", "清除内存缓存"],
        "s_clear_cache_effect" => ["This only clears session memory. It does not free disk space or delete the original video.", "This only clears session memory. It does not free disk space or delete the original video.", "此操作只清除工作階段記憶體，不會釋放磁碟空間或刪除原片。", "此操作只清除工作階段記憶體，不會釋放磁碟空間或刪除原始影片。", "此操作只清除会话内存，不会释放磁盘空间或删除原始视频。"],
        "s_recovery" => ["Restore pending operation", "Restore pending operation", "還原未完成操作", "還原未完成操作", "恢复未完成操作"],
        "s_bytes" => ["Bytes", "Bytes", "位元組", "位元組", "字节"],
        "s_references" => ["References", "References", "參照數", "參照數", "引用数"],
        "s_unknown" => ["Unknown", "Unknown", "未知", "未知", "未知"],
        "s_stage" => ["Confirmation stage", "Confirmation stage", "確認階段", "確認階段", "确认阶段"],
        "s_staging" => ["Staging path", "Staging path", "暫存路徑", "暫存路徑", "暂存路径"],
        "s_prepared" => ["Prepared", "Prepared", "已準備", "已準備", "已准备"],
        "s_staged" => ["Staged", "Staged", "已暫存", "已暫存", "已暂存"],
        "s_recovery_effect" => ["This may cancel a prepared operation or restore a staged original. No file will be deleted.", "This may cancel a prepared operation or restore a staged original. No file will be deleted.", "這可能會取消已準備的操作或還原已暫存的原片，不會刪除檔案。", "這可能會取消已準備的操作或還原已暫存的原始影片，不會刪除檔案。", "这可能会取消已准备的操作或恢复已暂存的原始视频，不会删除文件。"],
        "s_manual" => ["Keep the original, staging file and workspace. Inspect them manually before any further action.", "Keep the original, staging file and workspace. Inspect them manually before any further action.", "請保留原片、暫存檔及工作區，進一步操作前請先手動核對。", "請保留原始影片、暫存檔案及工作區，進一步操作前請先手動核對。", "请保留原始视频、暂存文件和工作区，进一步操作前请先手动核对。"],
        "m_annotation_exists" => ["This annotation already exists. Select it to make a correction.", "This annotation already exists. Select it to make a correction.", "已有相同標註。請選取該筆標註再改正。", "已有相同標註。請選取該筆標註再更正。", "已有相同标注。请选择该条标注再更正。"],
        "m_ready" => ["Review local video evidence.", "Review local video evidence.", "檢視本機影片證據。", "檢視本機影片證據。", "查看本地视频证据。"],
        "m_mapping_read_only" => view::MAPPING_READ_ONLY_WORDS,
        "m_invalid" => ["The request or evidence could not be verified.", "The request or evidence could not be verified.", "無法核實要求或證據。", "無法核實要求或證據。", "无法核实请求或证据。"],
        "m_sync_expired" => ["The time mapping selection expired. No changes were saved. Select the mapping again and review it.", "The time mapping selection expired. No changes were saved. Select the mapping again and review it.", "時間對映的選取已逾時，未儲存變更。請重新選取並檢查。", "時間對映的選取已逾時，未儲存變更。請重新選取並檢查。", "时间映射的选择已超时，未保存更改。请重新选择并检查。"],
        "m_confirm" => ["Confirm the displayed operation before continuing.", "Confirm the displayed operation before continuing.", "繼續前請確認所顯示的操作。", "繼續前請確認顯示的操作。", "继续前请确认所显示的操作。"],
        "m_saved" => ["Changes saved.", "Changes saved.", "已儲存變更。", "已儲存變更。", "已保存更改。"],
        "m_cancelled" => ["Analysis cancelled. No partial samples were saved.", "Analysis cancelled. No partial samples were saved.", "已取消分析，未儲存部分樣本。", "已取消分析，未儲存部分樣本。", "已取消分析，未保存部分样本。"],
        "m_running" => ["Analysis is in progress.", "Analysis is in progress.", "正在分析。", "正在分析。", "正在分析。"],
        "m_paused" => ["Analysis is paused.", "Analysis is paused.", "分析已暫停。", "分析已暫停。", "分析已暂停。"],
        "m_expired" => ["Analysis expired. Start a new authorized analysis.", "Analysis expired. Start a new authorised analysis.", "分析已逾時，請重新授權分析。", "分析已逾時，請重新授權分析。", "分析已超时，请重新授权分析。"],
        "m_changed" => ["The workspace changed. Review the operation again.", "The workspace changed. Review the operation again.", "工作區已變更，請重新檢視操作。", "工作區已變更，請重新檢視操作。", "工作区已更改，请重新查看操作。"],
        "m_capacity" => ["Video review capacity is full (256 features). Existing reviews were kept.", "Video review capacity is full (256 features). Existing reviews were kept.", "影片審閱容量已滿（256 項特徵），現有審閱已保留。", "影片檢視容量已滿（256 項特徵），現有檢視已保留。", "视频审阅容量已满（256 项特征），现有审阅已保留。"],
        "m_analyzed" => ["Processed {processed} frames; retained {retained} representative frames.", "Processed {processed} frames; retained {retained} representative frames.", "已處理 {processed} 幀，保留 {retained} 個代表幀。", "已處理 {processed} 幀，保留 {retained} 個代表幀。", "已处理 {processed} 帧，保留 {retained} 个代表帧。"],
        "m_storage" => ["Storage management requires separate confirmation.", "Storage management requires separate confirmation.", "儲存管理需要另行確認。", "儲存管理需要另行確認。", "存储管理需要另行确认。"],
        "m_export_uncertain" => ["The export could not be verified. Check the destination before trying again.", "The export could not be verified. Check the destination before trying again.", "無法核實匯出結果。再次嘗試前請先檢查目的檔。", "無法核實匯出結果。再次嘗試前請先檢查目的檔案。", "无法核实导出结果。再次尝试前请先检查目标文件。"],
        "m_save_uncertain" => ["The write could not be verified. Keep the workspace and any original or staging files. Check them before trying again.", "The write could not be verified. Keep the workspace and any original or staging files. Check them before trying again.", "無法核實寫入結果。請保留工作區及原始或暫存檔案，檢查後再操作。", "無法核實寫入結果。請保留工作區及原始或暫存檔案，檢查後再操作。", "无法核实写入结果。请保留工作区及原始或临时文件，检查后再操作。"],
        "m_busy" => ["The decoder is still using this source. Wait for it to stop.", "The decoder is still using this source. Wait for it to stop.", "解碼器仍在使用此來源，請等候停止。", "解碼器仍在使用此來源，請等候停止。", "解码器仍在使用此来源，请等待停止。"],
        "m_source_required" => ["Relink the verified source or analyse it again before reviewing local evidence.", "Relink the verified source or analyse it again before reviewing local evidence.", "審閱本機證據前，請重新連結並核實來源，或重新分析。", "檢視本機證據前，請重新連結並核實來源，或重新分析。", "审阅本地证据前，请重新关联并核实来源，或重新分析。"],
        "m_reference_checked" => ["File reference checked. No source permission was granted.", "File reference checked. No source permission was granted.", "已核對檔案參照，未授予來源權限。", "已核對檔案參照，未授予來源權限。", "已核对文件引用，未授予来源权限。"],
        "m_inventory_export" => ["References are checked. Export under a new name, then review the independent result.", "References are checked. Export under a new name, then review the independent result.", "參照已核對。請以新名稱匯出，再審閱獨立成果。", "參照已核對。請以新名稱匯出，再檢視獨立成果。", "引用已核对。请以新名称导出，再审阅独立成果。"],
        "m_stopping" => ["Waiting for the decoder to stop.", "Waiting for the decoder to stop.", "正在等候解碼器停止。", "正在等候解碼器停止。", "正在等待解码器停止。"],
        "local_interval" => ["Use ASCII milliseconds or H:MM:SS with up to three decimal places. The interval must be at most 120 seconds and end by 3600000 ms.", "Use ASCII milliseconds or H:MM:SS with up to three decimal places. The interval must be at most 120 seconds and end by 3600000 ms.", "請用 ASCII 毫秒或 H:MM:SS（最多三位小數）。片段最長 120 秒，結束時間不可超過 3600000 毫秒。", "請使用 ASCII 毫秒或 H:MM:SS（最多三位小數）。片段最長 120 秒，結束時間不可超過 3600000 毫秒。", "请使用 ASCII 毫秒或 H:MM:SS（最多三位小数）。片段最长 120 秒，结束时间不得超过 3600000 毫秒。"],
        "m_export_portable" => ["Portable export saved and read back. No verifiable source binding is available. Reload this file to review it. This export grants no deletion permission.", "Portable export saved and read back. No verifiable source binding is available. Reload this file to review it. This export grants no deletion permission.", "可攜成果已匯出並讀回。沒有可核實的來源綁定。可重載此檔以審閱；本次匯出不授予刪除權限。", "可攜成果已匯出並讀回。沒有可核實的來源綁定。可重新載入此檔案以檢視；本次匯出不授予刪除權限。", "可携成果已导出并读回。没有可核实的来源绑定。可重新加载此文件以审阅；本次导出不授予删除权限。"],
        "m_export_unbound" => ["Export saved and read back. Independent source binding could not be verified. Keep the export and inspect the source before managing it.", "Export saved and read back. Independent source binding could not be verified. Keep the export and inspect the source before managing it.", "成果已匯出並讀回，但無法核實獨立來源綁定。請保留匯出檔，管理來源前先檢查來源。", "成果已匯出並讀回，但無法核實獨立來源綁定。請保留匯出檔案，管理來源前先檢查來源。", "成果已导出并读回，但无法核实独立来源绑定。请保留导出文件，管理来源前先检查来源。"],
        "m_unbound" => ["Changes were saved, but storage could not be verified. Relink the source before managing it.", "Changes were saved, but storage could not be verified. Relink the source before managing it.", "變更已儲存，但無法核實儲存來源。管理前請重新連結來源。", "變更已儲存，但無法核實儲存來源。管理前請重新連結來源。", "更改已保存，但无法核实存储来源。管理前请重新关联来源。"],
        "local_moment_selected" => ["Image frame selected. Enter the actual input time if known. Blank uses the frame time for a new annotation. Earlier input is negative and later input is positive.",
            "Image frame selected. Enter the actual input time if known. Blank uses the frame time for a new annotation. Earlier input is negative and later input is positive.",
            "已選取畫面影格。如知道實際輸入時間，請填寫。新增時留空會採用影格時間。輸入早於畫面為負偏移，晚於畫面為正偏移。",
            "已選取畫面影格。如知道實際輸入時間，請填寫。新增時留空會採用影格時間。輸入早於畫面為負偏移，晚於畫面為正偏移。",
            "已选择画面帧。如知道实际输入时间，请填写。新增时留空会采用帧时间。输入早于画面为负偏移，晚于画面为正偏移。"],
        "local_retained_moment" => ["The exact retained frame cannot be verified. Select a retained moment in the current authorized clip or analyze it again.",
            "The exact retained frame cannot be verified. Select a retained moment in the current authorised clip or analyse it again.",
            "無法核實所選的確切保留影格。請在目前已授權片段選取保留時刻，或重新分析。",
            "無法核實所選的確切保留影格。請在目前已授權片段選取保留時刻，或重新分析。",
            "无法核实所选的确切保留帧。请在当前已授权片段中选择保留时刻，或重新分析。"],
        "local_sync_correct" => ["The selected mapping cannot be corrected with these values. Check its original direction, both times and the current draft. No correction was submitted.",
            "The selected mapping cannot be corrected with these values. Check its original direction, both times and the current draft. No correction was submitted.",
            "無法用這些值更正所選對映。請核對原方向、兩個時間及目前草稿。尚未送出更正。",
            "無法用這些值更正所選對映。請核對原方向、兩個時間及目前草稿。尚未送出更正。",
            "无法用这些值更正所选映射。请核对原方向、两个时间及当前草稿。尚未提交更正。"],
        "local_annotation_draft" => ["Save or clear the manually edited annotation times before selecting another frame.", "Save or clear the manually edited annotation times before selecting another frame.", "選取其他影格前，請先儲存或清除手動編輯的標註時間。", "選取其他影格前，請先儲存或清除手動編輯的標註時間。", "选择其他帧前，请先保存或清除手动编辑的标注时间。"],
        "local_mask_pending" => ["Add the mask or clear its fields before reviewing, seeking, predicting or analyzing.", "Add the mask or clear its fields before reviewing, seeking, predicting or analysing.", "審閱、移動時間軸、預測或分析前，請先新增遮罩或清空遮罩欄。", "檢視、移動時間軸、預測或分析前，請先新增遮罩或清空遮罩欄。", "查看、移动时间轴、预测或分析前，请先添加遮罩或清空遮罩栏。"],
        "local_batch_count" => ["Enter 2 to 16 video paths, one per line.", "Enter 2 to 16 video paths, one per line.", "請輸入 2 至 16 個影片路徑，每行一個。", "請輸入 2 至 16 個影片路徑，每行一個。", "请输入 2 至 16 个视频路径，每行一个。"],
        "local_batch_path" => ["Use distinct local video file paths only. Check the path format and list length.", "Use distinct local video file paths only. Check the path format and list length.", "只可輸入不重複的本機影片檔案路徑。請檢查格式及清單長度。", "只可輸入不重複的本機影片檔案路徑。請檢查格式及清單長度。", "仅可输入不重复的本地视频文件路径。请检查格式和清单长度。"],
        "local_batch_capacity" => ["The batch would exceed the 256-clip limit.", "The batch would exceed the 256-clip limit.", "此批次會超過 256 個片段的上限。", "此批次會超過 256 個片段的上限。", "此批次会超过 256 个片段的上限。"],
        "local_batch_cancelled" => ["Batch validation cancelled. No files were added.", "Batch validation cancelled. No files were added.", "已取消批次驗證，未新增檔案。", "已取消批次驗證，未新增檔案。", "已取消批次验证，未添加文件。"],
        "local_batch_unverified" => ["The batch could not be verified. Check the local files before trying again.", "The batch could not be verified. Check the local files before trying again.", "無法驗證批次。重試前請檢查本機檔案。", "無法驗證批次。重試前請檢查本機檔案。", "无法验证批次。重试前请检查本地文件。"],
        "local_evidence" => ["This suggestion has no verifiable evidence in this session. Keep it for review or reject it.", "This suggestion has no verifiable evidence in this session. Keep it for review or reject it.", "本次工作階段無法核實此建議的證據。請保留供檢視或拒絕。", "本次工作階段無法核實此建議的證據。請保留供檢視或拒絕。", "本次会话无法核实此建议的证据。请保留供查看或拒绝。"],
        "local_source_review" => ["Select and reauthorize the matching video source and region before reviewing its evidence.", "Select and reauthorise the matching video source and region before reviewing its evidence.", "覆核證據前，請選取並重新授權相符的影片來源及範圍。", "覆核證據前，請選取並重新授權相符的影片來源及範圍。", "复核证据前，请选择并重新授权相符的视频来源和范围。"],
        "local_access_removed" => ["Video access was removed. Reopen the video page to select it again.", "Video access was removed. Reopen the video page to select it again.", "影片存取權已撤銷。請重新開啟影片頁再選取。", "影片存取權已撤銷。請重新開啟影片頁再選取。", "视频访问权限已撤销。请重新打开视频页再选择。"],
        "local_finish_draft" => ["Finish or discard the current video draft before changing clips.", "Finish or discard the current video draft before changing clips.", "切換片段前請先完成或捨棄目前影片草稿。", "切換片段前請先完成或捨棄目前影片草稿。", "切换片段前请先完成或丢弃当前视频草稿。"],
        "local_error" => ["The video operation could not be verified. Review the selection again.", "The video operation could not be verified. Review the selection again.", "無法核實影片操作，請重新檢視選取項目。", "無法核實影片操作，請重新檢視選取項目。", "无法核实视频操作，请重新查看所选项目。"],
        "local_add_unknown" => ["The save could not be verified. Check the workspace before adding files again.", "The save could not be verified. Check the workspace before adding files again.", "無法核實儲存結果。再次新增檔案前請先檢查工作區。", "無法核實儲存結果。再次新增檔案前請先檢查工作區。", "无法核实保存结果。再次添加文件前请先检查工作区。"],
        "local_export_unknown" => ["Export outcome is unknown. Check the destination before restarting the app.", "Export outcome is unknown. Check the destination before restarting the app.", "匯出結果不明。重新啟動程式前請先檢查目的檔案。", "匯出結果不明。重新啟動程式前請先檢查目的檔案。", "导出结果未知。重启程序前请先检查目标文件。"],
        "local_write_unknown" => ["The write outcome is unknown. Reopen the video page to check the saved state.", "The write outcome is unknown. Reopen the video page to check the saved state.", "寫入結果不明。請重新開啟影片頁以核對已儲存狀態。", "寫入結果不明。請重新開啟影片頁以核對已儲存狀態。", "写入结果未知。请重新打开视频页以核对已保存状态。"],
        _ => return None,
    };
    Some(words.get(usize::try_from(lang).unwrap_or(0)).copied().unwrap_or(words[0]))
}

// A duplicate reply may preserve the editor while the user explicitly selects a row.
fn annotation_exists_reply(p: &Pending, old: &View, fresh: &View, current: &Edits) -> bool {
    let selected = matches!(p.action.as_str(), "confirm-observation" | "correct-observation");
    let target_matches = if selected {
        p.observation.as_ref().is_some_and(|t| {
            p.value == t.index.to_string() && observation_target(old, t.index, true).is_some_and(|now|
                now.proposal == t.proposal && now.clip == t.clip && now.digest == t.digest
                    && now.receipt == t.receipt)
                && old.selected_evidence.as_ref().is_some_and(|e|
                    if p.action == "confirm-observation" { e.can_confirm } else { e.can_correct })
        })
    } else {
        p.action == "save-annotation" && p.value.is_empty() && p.observation.is_none()
    };
    target_matches && p.write && !p.release && (0..5).contains(&p.lang)
        && p.job.is_none() && p.fingerprint.is_none() && p.reference.is_none()
        && p.confirmation.is_none() && p.storage_review.is_none() && p.batch.is_none()
        && p.recheck.is_none() && p.ingest_wire.is_none() && p.visual_focus.is_none()
        && p.cue_scope.is_none() && p.sync_before.is_none() && p.ingest_first_ms.is_none()
        && p.ingest_times.is_empty() && p.ingest_metrics.is_empty() && p.ingest_cues.is_empty()
        && p.ingest_patches.is_empty() && p.ingest_traces.is_empty()
        && p.edits == *current && old.annotation_exists_same(fresh, selected)
        && StatusDisplay::from_view(fresh, p.lang, &p.action)
            .is_some_and(|d| d.key == "m_annotation_exists")
}

fn annotation_draft_matches(saved: &Option<(Context, u64, Edits)>, context: &Context,
                            epoch: u64, edits: &Edits) -> bool {
    saved.as_ref().is_some_and(|(c, e, draft)| c == context && *e == epoch && draft == edits)
}

// Retain a typed presentation only when its original rendering matches the reply.
struct StatusDisplay { key: &'static str, counts: Option<(u64, u64)>, shown: String }

impl StatusDisplay {
    fn still_shown(&self, current: &str) -> bool { self.shown == current }

    fn render(&self, lang: i32) -> Option<String> {
        let text = video_word(lang, self.key)?.to_owned();
        if self.key == "m_analyzed" {
            let (processed, retained) = self.counts?;
            Some(text.replace("{processed}", &processed.to_string()).replace("{retained}", &retained.to_string()))
        } else { Some(text) }
    }

    fn from_view(v: &View, lang: i32, action: &str) -> Option<Self> {
        use view::StatusCode::*;
        let key = match v.status_code {
            MappingReadOnly => {
                if !matches!(action, "refresh" | "leave" | "select-sync") { return None; }
                "m_mapping_read_only"
            }
            Ready => "m_ready", Invalid => "m_invalid", Confirm => "m_confirm", Saved => "m_saved",
            Cancelled => "m_cancelled", Running => "m_running", Paused => "m_paused",
            Expired => "m_expired", Changed => "m_changed", Capacity => "m_capacity",
            SyncExpired if action == "correct-sync" => "m_sync_expired",
            SyncExpired => return None,
            AnnotationExists if matches!(action, "save-annotation" | "confirm-observation" | "correct-observation") => "m_annotation_exists",
            AnnotationExists => return None,
            Analyzed => "m_analyzed", Unbound => "m_unbound", SourceRequired => "m_source_required",
            ExportUncertain => "m_export_uncertain", ExportUnbound => "m_export_unbound",
            Busy => "m_busy", SaveUncertain => "m_save_uncertain",
            CommittedStageRetained | RecoveryRequired => return None,
        };
        let counts = if key == "m_analyzed" {
            let obj = v.extra.get("analysis_counts")?.as_object()?;
            if obj.len() != 2 { return None; }
            let n = obj.get("processed")?.as_u64()?;
            let r = obj.get("retained")?.as_u64()?;
            if n == 0 || n > 18000 || r == 0 || r > 48 || r > n { return None; }
            Some((n, r))
        } else { None };
        // The service has a few action-specific messages sharing a status code.
        // Accept only an exact rendering of an allowed message for that action.
        let mut keys = vec![key];
        if v.status_code == Ready && action == "check-reference" { keys.push("m_reference_checked"); }
        if v.status_code == Ready && v.reference_pending == 0 { keys.push("m_inventory_export"); }
        if v.status_code == Saved && action == "export" { keys.push("m_export_portable"); }
        if matches!(v.status_code, Ready | Changed) && v.manual_recovery_required { keys.push("s_manual"); }
        keys.into_iter().map(|key| Self { key, counts, shown:v.status.clone() })
            .find(|d| d.render(lang).as_deref() == Some(v.status.as_str()))
    }

    fn progress(v: &View, lang: i32) -> Option<Self> {
        if !v.busy { return None; }
        let key = if !v.stop_jobs.is_empty() { "m_stopping" }
            else if v.paused { "m_paused" } else { "m_running" };
        let display = Self { key, counts:None, shown:v.progress_label.clone() };
        (display.render(lang).as_deref() == Some(v.progress_label.as_str())).then_some(display)
    }

    fn local(ui: &DeskWindow, key: &'static str) -> Self {
        let mut display = Self { key, counts:None, shown:String::new() };
        display.shown = display.render(ui.global::<Desk>().get_lang()).unwrap_or_default();
        ui.global::<Studio>().set_v_status(display.shown.as_str().into());
        display
    }

    fn limit(ui: &DeskWindow, timeout: bool) -> Self {
        let key = if timeout { "limit_timeout" } else { "limit_decode" };
        let mut display = Self { key, counts:None, shown:String::new() };
        display.shown = display.render(ui.global::<Desk>().get_lang()).unwrap_or_default();
        ui.global::<Studio>().set_v_status(display.shown.as_str().into());
        display
    }
}

// OpenAI-Codex_VideoLocaleAG: A code alone cannot establish the export outcome.
fn verified_export_unbound(v: &View, lang: i32, action: &str) -> bool {
    action == "export" && v.status_code == view::StatusCode::ExportUnbound
        && StatusDisplay::from_view(v, lang, action).is_some_and(|d| d.key == "m_export_unbound")
}

// OpenAI-Codex_RecoveryViewAS: Only a current storage confirmation may retain the recovery notice.
fn verified_storage_uncertain(p: &Pending, old: &View, fresh: &View, current: bool) -> bool {
    let Some(st) = p.storage_review.as_ref() else { return false; };
    let stage_ok = match st.kind.as_str() {
        "review-delete" => st.stage == 2,
        "review-unlink" | "review-clear-cache" | "review-recovery" => st.stage == 1,
        _ => false,
    };
    current && p.action == "confirm-review" && p.write && !p.release && stage_ok
        && p.confirmation.as_deref() == Some(st.kind.as_str()) && p.value == st.token
        && view::hex(&st.token, 32) && old.status_code == view::StatusCode::Confirm
        && VideoHost::storage_current(old, &p.context, st)
        && fresh.status_code == view::StatusCode::SaveUncertain && fresh.manual_recovery_required
        && usize::try_from(fresh.storage_index).ok() == Some(st.index)
        && fresh.storage_items.get(st.index).is_some_and(|row|
            row.title == st.clip && row.path == st.path && row.clip_sha256 == st.digest)
        && !fresh.region_authorized && !fresh.can_edit && !fresh.can_analyze && !fresh.can_pause
        && !fresh.can_resume && !fresh.can_cancel && !fresh.can_review && !fresh.can_configure
        && !fresh.can_transfer && !fresh.can_relink && !fresh.can_unlink && !fresh.can_clear_cache
        && !fresh.can_delete_original && fresh.selected_evidence.is_none() && fresh.moments.is_empty()
        && fresh.extra.get("review_stage").and_then(Value::as_u64) == Some(0)
        && ["review_kind", "review_token", "review_path", "review_detail"].iter()
            .all(|key| fresh.extra.get(*key).and_then(Value::as_str) == Some(""))
        && ["confirmation", "job", "job_control", "ingested", "storage_request", "preview_job",
            "preview_at_ms", "size_job", "prediction", "can_recheck", "review_only", "verified_proposals"]
            .iter().all(|key| !fresh.extra.contains_key(*key))
        && StatusDisplay::from_view(fresh, p.lang, &p.action).is_some_and(|d| d.key == "m_save_uncertain")
}

#[derive(Clone, PartialEq, Eq)]
struct Context { root: String, index: i32, game: String }

impl Context {
    fn read(ui: &DeskWindow) -> Option<Self> {
        let d = ui.global::<Desk>();
        let s = ui.global::<Studio>();
        let game = s.get_k_game_id().to_string();
        let root = d.get_workspace_path().to_string();
        let index = d.get_root_index();
        (d.get_page() == 5 && s.get_tab() == 2 && index >= 0 && !root.is_empty()
            && view::hex(&game, 32)).then_some(Self { root, index, game })
    }
}

#[derive(Clone, PartialEq, Eq)]
struct Grant { context: Context, clip: String, digest: String, path: String }

// This is evidence provenance, not a source grant. A new live grant is still required.
#[derive(Clone, PartialEq, Eq)]
struct ReviewEvidence {
    context: Context, proposal: String, clip: String, digest: String, path: String,
    interval: (u64, u64), rect: [u32; 4], masks: Vec<[u32; 4]>,
    scope_id: String, authorization_id: String, area_revision: i64, at_ms: u64,
}

impl ReviewEvidence {
    fn matches(&self, proposal: &str, grant: &Grant, edits: &Edits, view: &View) -> bool {
        let masks: Option<Vec<[u32; 4]>> = view.masks.iter().map(|m| {
            let parts: Vec<u32> = m.detail.split(',').map(|n| n.trim().parse().ok()).collect::<Option<_>>()?;
            parts.try_into().ok()
        }).collect();
        self.proposal == proposal && self.context == grant.context && self.clip == grant.clip
            && self.digest == grant.digest && self.path == grant.path && supported_interval(&edits.clip_start, &edits.clip_end) == Some(self.interval)
            && edges(&edits.region_left, &edits.region_top, &edits.region_right, &edits.region_bottom) == Some(self.rect)
            && masks.as_ref() == Some(&self.masks) && view.region_authorized
            && view::hex(&self.scope_id, 32) && view::hex(&self.authorization_id, 32)
            && scope_revision(view) == Some(self.area_revision)
            && self.at_ms >= self.interval.0 && self.at_ms < self.interval.1
    }
}

// Only retain provenance for rows still present under this live source binding.
fn retain_evidence(evidence: &mut Vec<ReviewEvidence>, context: &Context, grant: Option<&Grant>, view: &View) {
    let selected = view.selected();
    evidence.retain(|e| grant.zip(selected).is_some_and(|(g, (clip, row))|
        e.context == *context && g.context == *context && e.clip == g.clip
            && scope_revision(view) == Some(e.area_revision) && view.region_authorized
            && e.digest == g.digest && e.path == g.path && row.title == g.clip
            && row.clip_sha256 == g.digest && clip.path == g.path
            && view.observations.iter().any(|r| r.title == e.proposal)));
}

#[derive(Deserialize, Clone)]
#[serde(deny_unknown_fields)]
struct Job {
    job_id: String, game_id: String, clip_id: String, clip_sha256: String,
    scope_id: String, authorization_id: String, rect: [u32; 4], masks: Vec<[u32; 4]>,
    review_budget: usize,
}

impl Job {
    fn payload(&self) -> Value {
        json!({"job_id":self.job_id, "game_id":self.game_id, "clip_id":self.clip_id,
            "clip_sha256":self.clip_sha256, "scope_id":self.scope_id,
            "authorization_id":self.authorization_id, "rect":self.rect, "masks":self.masks,
            "review_budget":self.review_budget})
    }

    fn valid(&self, context: &Context, grant: &Grant, edits: &Edits, view: &View) -> bool {
        let rect = edges(&edits.region_left, &edits.region_top, &edits.region_right, &edits.region_bottom);
        let masks: Option<Vec<[u32; 4]>> = view.masks.iter().map(|m| {
            let values: Option<Vec<u32>> = m.detail.split(',').map(|v| v.trim().parse().ok()).collect();
            values?.try_into().ok()
        }).collect();
        self.game_id == context.game && grant.context == *context && self.clip_id == grant.clip
            && self.clip_sha256 == grant.digest && view::hex(&self.job_id, 32)
            && view::hex(&self.scope_id, 32) && view::hex(&self.authorization_id, 32)
            && view::hex(&self.clip_id, 32) && view::hex(&self.clip_sha256, 64)
            && (1..=48).contains(&self.review_budget) && rect == Some(self.rect)
            && masks.as_ref() == Some(&self.masks) && self.masks.len() <= 64
            && view.region_authorized
            && view.selected().is_some_and(|(c, r)| r.title == grant.clip
                && r.clip_sha256 == grant.digest && c.path == grant.path && c.start == edits.clip_start && c.end == edits.clip_end
                && c.path == edits.video_path)
    }
}

fn edges(left: &str, top: &str, right: &str, bottom: &str) -> Option<[u32; 4]> {
    fn number(s: &str) -> Option<u32> {
        (s.len() <= 5 && !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit()))
            .then(|| s.parse::<u32>().ok()).flatten().filter(|v| *v <= 65535)
    }
    let (x, y, r, b) = (number(left)?, number(top)?, number(right)?, number(bottom)?);
    let (w, h) = (r.checked_sub(x)?, b.checked_sub(y)?);
    (w > 0 && h > 0).then_some([x, y, w, h])
}

fn milliseconds(s: &str) -> Option<u64> {
    if s.is_empty() || s.len() > 32 { return None; }
    if s.bytes().all(|b| b.is_ascii_digit()) { return s.parse().ok(); }
    let mut parts = s.split(':');
    let hours: u64 = parts.next()?.parse().ok()?;
    let minutes: u64 = parts.next()?.parse().ok()?;
    let seconds = parts.next()?;
    if parts.next().is_some() || minutes >= 60 { return None; }
    let (sec, fraction) = seconds.split_once('.').unwrap_or((seconds, ""));
    let sec: u64 = sec.parse().ok()?;
    if sec >= 60 || fraction.len() > 3 || !fraction.bytes().all(|b| b.is_ascii_digit()) { return None; }
    let ms: u64 = format!("{fraction:0<3}").parse().ok()?;
    hours.checked_mul(60)?.checked_add(minutes)?.checked_mul(60)?.checked_add(sec)?
        .checked_mul(1000)?.checked_add(ms)
}

fn supported_interval(start: &str, end: &str) -> Option<(u64, u64)> {
    fn strict_ms(s: &str) -> Option<u64> {
        if s.is_empty() || s.len() > 32 || !s.is_ascii() { return None; }
        if s.bytes().all(|b| b.is_ascii_digit()) { return milliseconds(s); }
        let mut parts = s.split(':');
        let hours = parts.next()?;
        let minutes = parts.next()?;
        let seconds = parts.next()?;
        if parts.next().is_some() || hours.is_empty() || !hours.bytes().all(|b| b.is_ascii_digit())
            || minutes.len() != 2 || !minutes.bytes().all(|b| b.is_ascii_digit()) { return None; }
        let seconds = match seconds.split_once('.') {
            Some((sec, frac)) if (1..=3).contains(&frac.len())
                && frac.bytes().all(|b| b.is_ascii_digit()) => sec,
            Some(_) => return None,
            None => seconds,
        };
        if seconds.len() != 2 || !seconds.bytes().all(|b| b.is_ascii_digit()) { return None; }
        milliseconds(s)
    }
    let (start, end) = (strict_ms(start)?, strict_ms(end)?);
    (start < end && end <= 3_600_000 && end - start <= 120_000).then_some((start, end))
}

// Annotation times use the same bounded ASCII wire format as the service.
fn annotation_ms(s: &str) -> Option<u64> {
    if s.is_empty() || !s.is_ascii() { return None; }
    if s.bytes().all(|b| b.is_ascii_digit()) {
        return (s.len() <= 12).then(|| s.parse().ok()).flatten();
    }
    let mut parts = s.split(':');
    let (hours, minutes, seconds) = (parts.next()?, parts.next()?, parts.next()?);
    if parts.next().is_some() || !(1..=6).contains(&hours.len())
        || !hours.bytes().all(|b| b.is_ascii_digit()) || minutes.len() != 2
        || !minutes.bytes().all(|b| b.is_ascii_digit()) { return None; }
    let sec = match seconds.split_once('.') {
        Some((sec, frac)) if (1..=3).contains(&frac.len()) && frac.bytes().all(|b| b.is_ascii_digit()) => sec,
        Some(_) => return None,
        None => seconds,
    };
    if sec.len() != 2 || !sec.bytes().all(|b| b.is_ascii_digit()) { return None; }
    milliseconds(s)
}

fn input_in_window(text: &str, moment: &view::Moment) -> bool {
    text.is_empty() || annotation_ms(text).is_some_and(|t| moment.start_ms <= t && t < moment.end_ms)
}

fn moment_notice(ui: &DeskWindow) -> StatusDisplay {
    StatusDisplay::local(ui, "local_moment_selected")
}

fn retained_moment_notice(ui: &DeskWindow) -> StatusDisplay {
    StatusDisplay::local(ui, "local_retained_moment")
}

fn interval_error(ui: &DeskWindow) -> StatusDisplay {
    StatusDisplay::local(ui, "local_interval")
}

fn same_draft(base: &Edits, current: &Edits) -> bool {
    let mut comparable = current.clone();
    comparable.catalog_query.clone_from(&base.catalog_query);
    *base == comparable
}

// OpenAI-Codex_ReadOnlyMapAK: Only replace untouched annotation time fields.
fn annotation_time_replaceable(base: &Edits, current: &Edits) -> bool {
    (current.annotation_time.is_empty() || annotation_ms(&current.annotation_time)
        .is_some_and(|n| n.to_string() == current.annotation_time))
        && base.annotation_time == current.annotation_time && base.annotation_input_time.is_empty()
        && current.annotation_input_time.is_empty()
}

// Generated times are canonical milliseconds. Preserve any manual spelling or input time.
fn clear_generated_time(base: &mut Edits, current: &Edits, expected: &str) -> bool {
    if expected.is_empty() || !annotation_ms(expected).is_some_and(|n| n.to_string() == expected)
        || base.annotation_time != expected || current.annotation_time != expected
        || !base.annotation_input_time.is_empty() || !current.annotation_input_time.is_empty()
    { return false; }
    base.annotation_time.clear();
    true
}

fn mask_pending(e: &Edits) -> bool {
    [&e.mask_left, &e.mask_top, &e.mask_right, &e.mask_bottom].iter().any(|v| !v.is_empty())
}

fn mask_notice(ui: &DeskWindow) -> StatusDisplay {
    StatusDisplay::local(ui, "local_mask_pending")
}

fn batch_notice(ui: &DeskWindow, error: batch::BatchError) -> Option<StatusDisplay> {
    use batch::BatchError::*;
    let key = match error {
        Interval => return Some(interval_error(ui)),
        Count => "local_batch_count",
        Draft | Path | DuplicatePath => "local_batch_path",
        Capacity => "local_batch_capacity",
        Cancelled => "local_batch_cancelled",
        Timeout | Fingerprint | Unavailable => "local_batch_unverified",
    };
    Some(StatusDisplay::local(ui, key))
}

fn batch_draft(ui: &DeskWindow) -> String {
    ui.global::<Studio>().get_v_batch_paths().to_string()
}

fn batch_rows(v: &View) -> Vec<(String, String, String)> {
    v.storage_items.iter().map(|r| (r.title.clone(), r.path.clone(), r.clip_sha256.clone())).collect()
}

// Compare only path spelling as supplied by the local platform. The service
// verifies file identities and digests again while holding the files open.
fn same_batch_path(a: &str, b: &str) -> bool {
    #[cfg(windows)]
    { a.replace('\\', "/").to_lowercase() == b.replace('\\', "/").to_lowercase() }
    #[cfg(not(windows))]
    { a == b }
}

fn batch_output_matches(plan: &batch::BatchPlan, out: &batch::BatchOutput) -> bool {
    out.start_ms == plan.start_ms() && out.end_ms == plan.end_ms()
        && out.clips.len() == plan.paths().len()
        && out.clips.iter().zip(plan.paths()).all(|(c, p)|
            p.to_str().is_some_and(|path| same_batch_path(path, &c.path)) && view::hex(&c.clip_sha256, 64))
}

fn batch_ack(c: &BatchCommit, v: &View) -> bool {
    let n = c.prior.len();
    v.status_code == view::StatusCode::Saved && (2..=16).contains(&c.output.clips.len())
        && n.checked_add(c.output.clips.len()) == Some(v.storage_items.len())
        && batch_rows(v).get(..n) == Some(c.prior.as_slice())
        && c.output.clips.iter().enumerate().all(|(i, clip)| {
            let Some(row) = v.storage_items.get(n + i) else { return false; };
            let Some(item) = v.clips.get(n + i) else { return false; };
            same_batch_path(&row.path, &clip.path) && row.clip_sha256 == clip.clip_sha256
                && milliseconds(&item.start) == Some(c.output.start_ms)
                && milliseconds(&item.end) == Some(c.output.end_ms)
        })
}

// OpenAI-Codex_ReadOnlyMapAK: The service status and exact language must agree.
fn mapping_reply_allowed(v: &View, action: &str, value: &str, lang: i32) -> bool {
    v.mapping_read_only() && v.mapping_action(action, value)
        && (action != "select-sync" || value.parse::<i32>().ok() == Some(v.sync_index))
        && StatusDisplay::from_view(v, lang, action).is_some_and(|d| d.key == "m_mapping_read_only")
}

// A leave reply can arrive after the page context has been retired. Drain it
// without painting, restoring grants, or scheduling another request.
fn mapping_leave_ack(v: &View, release: bool, write: bool, action: &str, value: &str, lang: i32) -> bool {
    release && !write && action == "leave" && mapping_reply_allowed(v, action, value, lang)
}

fn revoked_status(code: view::StatusCode) -> bool {
    matches!(code, view::StatusCode::Invalid | view::StatusCode::Changed | view::StatusCode::Expired
        | view::StatusCode::Unbound | view::StatusCode::SourceRequired
        | view::StatusCode::ExportUncertain | view::StatusCode::ExportUnbound | view::StatusCode::SyncExpired)
}

// A portable export and a bound export both have verified saved text.
fn export_ack(v: &View, lang: i32) -> bool {
    v.status_code == view::StatusCode::Saved && v.verified && !v.busy && !v.paused && v.stop_jobs.is_empty()
        && v.extra.get("review_stage").and_then(Value::as_u64) == Some(0)
        && ["confirmation", "job", "job_control", "preview_job", "size_job", "storage_request"]
            .iter().all(|key| !v.extra.contains_key(*key))
        && ["review_kind", "review_token", "review_path", "review_detail"].iter()
            .all(|key| v.extra.get(*key).and_then(Value::as_str) == Some(""))
        && StatusDisplay::from_view(v, lang, "export")
            .is_some_and(|d| matches!(d.key, "m_saved" | "m_export_portable"))
}

// OpenAI-Codex_SyncViewAL: A correction changes exactly one existing mapping.
fn same_other_sync_draft(base: &Edits, current: &Edits) -> bool {
    let mut other = current.clone();
    other.sync_source_clip.clone_from(&base.sync_source_clip);
    other.sync_target_clip.clone_from(&base.sync_target_clip);
    other.sync_source_time.clone_from(&base.sync_source_time);
    other.sync_target_time.clone_from(&base.sync_target_time);
    same_draft(base, &other)
}

fn same_sync_fields(a: &Edits, b: &Edits) -> bool {
    a.sync_source_clip == b.sync_source_clip && a.sync_target_clip == b.sync_target_clip
        && a.sync_source_time == b.sync_source_time && a.sync_target_time == b.sync_target_time
}

fn sync_time_text(ms: u64) -> Option<String> {
    if ms <= 999_999_999_999 { return Some(ms.to_string()); }
    let hours = ms / 3_600_000;
    (hours <= 999_999).then(|| format!("{hours}:{:02}:{:02}.{:03}", ms / 60_000 % 60, ms / 1000 % 60, ms % 1000))
}

fn sync_correct_target<'a>(v: &'a View, base: &Edits, edits: &Edits, id: &str) -> Option<&'a view::SyncProjection> {
    if !view::sync_id(id) || !v.verified || v.mapping_read_only() || !v.can_configure
        || v.busy || v.paused || !v.stop_jobs.is_empty() || v.extra.contains_key("confirmation")
        || v.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
        || !matches!(v.status_code, view::StatusCode::Ready | view::StatusCode::Saved
            | view::StatusCode::Analyzed | view::StatusCode::Invalid)
        || !same_other_sync_draft(base, edits)
    { return None; }
    let i = usize::try_from(v.sync_index).ok()?;
    let rows = v.sync_projection.as_ref()?;
    let row = rows.get(i)?;
    if row.id != id || rows.iter().filter(|r| r.id == id).count() != 1
        || !matches!(row.kind, view::SyncKind::Estimate | view::SyncKind::Conflict)
        || edits.sync_source_clip != row.source || edits.sync_target_clip != row.target
    { return None; }
    let [old_a, old_b] = row.anchors?;
    let (a, b) = (annotation_ms(&edits.sync_source_time)?, annotation_ms(&edits.sync_target_time)?);
    let (src, dst) = (v.sync_clip_bounds(&row.source)?, v.sync_clip_bounds(&row.target)?);
    (src.0 <= a && a < src.1 && dst.0 <= b && b < dst.1 && (a, b) != (old_a, old_b)).then_some(row)
}

// OpenAI-Codex_SyncReplyAM: A verified pre-write expiry is not a save acknowledgement.
fn sync_expired_reply(p: &Pending, old: &View, fresh: &View, baseline: &Edits,
    current: &Edits, lang: i32) -> bool {
    p.write && p.action == "correct-sync" && !p.release && p.job.is_none()
        && p.recheck.is_none() && p.batch.is_none() && p.observation.is_none()
        && p.storage_review.is_none() && p.ingest_wire.is_none() && p.visual_focus.is_none()
        && p.confirmation.is_none() && p.fingerprint.is_none() && p.lang == lang
        && p.edits == *current && p.sync_before.as_ref() == old.sync_projection.as_ref()
        && p.sync_before.is_some()
        && sync_correct_target(old, baseline, &p.edits, &p.value).is_some()
        && old.sync_expired_same(fresh)
        && StatusDisplay::from_view(fresh, lang, "correct-sync")
            .is_some_and(|display| display.key == "m_sync_expired")
}

// OpenAI-Codex_SyncReplyAM: Sync acknowledgements carry no other operation or review.
fn sync_reply_quiet(v: &View, lang: i32, action: &str, code: view::StatusCode, key: &str) -> bool {
    let counts = v.extra.get("analysis_counts").is_some_and(view::valid_sync_counts);
    (action == "select-sync" || (v.observation_index == -1 && v.selected_evidence.is_none()
        && v.sync_projection.as_ref().is_some_and(|rows| rows.iter().all(|r| r.frame.is_none()))))
        && v.status_code == code && v.verified && v.can_configure && !v.busy && !v.paused && v.stop_jobs.is_empty()
        && counts && v.extra.get("review_stage").and_then(Value::as_u64) == Some(0)
        && ["review_kind", "review_token", "review_path", "review_detail"].iter()
            .all(|k| v.extra.get(*k).and_then(Value::as_str) == Some(""))
        && ["confirmation", "job", "job_control", "preview_job", "preview_at_ms", "size_job",
            "storage_request", "ingested", "prediction", "review_only", "verified_proposals"].iter()
            .all(|k| !v.extra.contains_key(*k))
        && v.extra.get("can_recheck").is_none_or(|x| action == "select-sync" && x.as_bool() == Some(true))
        && StatusDisplay::from_view(v, lang, action).is_some_and(|d| d.key == key)
}

fn sync_add_ack(p: &Pending, v: &View) -> bool {
    if !sync_reply_quiet(v, p.lang, "save-sync", view::StatusCode::Saved, "m_saved") { return false; }
    let (Some(old), Some(new)) = (&p.sync_before, &v.sync_projection) else { return false; };
    if new.len() != old.len() + 1 || !old.iter().zip(new).all(|(a,b)|
        a.id == b.id && a.source == b.source && a.target == b.target && a.anchors == b.anchors)
    { return false; }
    let Some(row) = new.last() else { return false; };
    view::hex(&row.id, 32) && new.iter().filter(|r| r.id == row.id).count() == 1
        && row.source == p.edits.sync_source_clip && row.target == p.edits.sync_target_clip
        && row.anchors == annotation_ms(&p.edits.sync_source_time).zip(annotation_ms(&p.edits.sync_target_time))
            .map(|(a,b)| [a,b])
        && row.anchors.is_some() && row.source != row.target && v.sync_projection_valid()
}


fn sync_correction_ack(p: &Pending, v: &View) -> bool {
    if !sync_reply_quiet(v, p.lang, "correct-sync", view::StatusCode::Saved, "m_saved") { return false; }
   if v.status_code != view::StatusCode::Saved || !v.verified || v.busy || v.paused || !v.stop_jobs.is_empty()
       || v.extra.contains_key("confirmation") || v.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
       || !StatusDisplay::from_view(v, p.lang, "correct-sync").is_some_and(|d| d.key == "m_saved")
   { return false; }
   let (Some(old), Some(new)) = (&p.sync_before, &v.sync_projection) else { return false; };
   let Some(i) = usize::try_from(v.sync_index).ok() else { return false; };
   let (Some(before), Some(after)) = (old.get(i), new.get(i)) else { return false; };
   let times = annotation_ms(&p.edits.sync_source_time).zip(annotation_ms(&p.edits.sync_target_time));
   if old.len() != new.len() || before.id != p.value || after.id != p.value
       || before.source != p.edits.sync_source_clip || before.target != p.edits.sync_target_clip
       || times.map(|(a,b)| [a,b]) != after.anchors || before.anchors == after.anchors
   { return false; }
   old.iter().zip(new).enumerate().all(|(j, (a,b))| {
       a.id == b.id && a.source == b.source && a.target == b.target
           && (j == i || (a.anchors == b.anchors
               && ((a.source == before.source && a.target == before.target)
                   || (a.source == before.target && a.target == before.source)
                   || (a.kind == b.kind && a.interval == b.interval))))
   })
}

fn same_export_draft(base: &Edits, current: &Edits) -> bool {
    let mut comparable = current.clone();
    comparable.transfer_path.clone_from(&base.transfer_path);
    same_draft(base, &comparable)
}

fn prediction_caption(lang: i32, supported: bool) -> slint::SharedString {
    if supported {
        crate::messages::tr(lang, "Local suggestion", "Local suggestion", "本機建議", "本機建議", "本地建议")
    } else {
        crate::messages::tr(lang, "No supported suggestion", "No supported suggestion", "沒有足夠支持的建議", "沒有足夠支持的建議", "没有足够支持的建议")
    }
}

fn valid_id(s: &str) -> bool {
    (1..=96).contains(&s.len()) && s.as_bytes()[0].is_ascii_alphanumeric()
        && s.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_' || c == b'-')
}
fn valid_link_id(kind: &str, id: &str) -> bool {
    match kind {
        "binding_id" => valid_id(id),
        "object_id" | "card_id" => valid_id(id) || ((1..=64).contains(&id.len())
            && id.as_bytes()[0].is_ascii_alphanumeric()
            && id.bytes().all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'.' | b'-'))),
        _ => false,
    }
}
fn digest(s: &str) -> Option<[u8; 32]> {
    if !view::hex(s, 64) { return None; }
    let mut out = [0; 32];
    for (i, byte) in out.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&s[i * 2..i * 2 + 2], 16).ok()?;
    }
    Some(out)
}
fn hex_digest(bytes: [u8; 32]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}
fn local_path(s: &str) -> Option<PathBuf> {
    let p = Path::new(s);
    if !p.is_absolute() || s.starts_with("\\\\") || s.contains("://")
        || s.contains('*') || s.contains('?') || s.contains('\0') { return None; }
    Some(p.to_path_buf())
}
// Video sources use the same lexical policy as batch inputs. Exports retain
// the separate general path validator and never pass through this function.
fn local_video_path(s: &str) -> Option<PathBuf> {
    crate::worker::batch_video_path_key(s)?;
    local_path(s)
}
// Validate spelling only. The storage service rechecks identity and ownership.
fn recovery_paths(source: &str, staging: &str) -> bool {
    fn checked(s: &str) -> Option<PathBuf> {
        if s.len() > 4096 || s.chars().any(char::is_control)
            || s.split(['/', '\\']).any(|part| part == "." || part == "..") { return None; }
        #[cfg(windows)]
        {
            let b = s.as_bytes();
            if b.len() < 3 || !b[0].is_ascii_alphabetic() || b[1] != b':' || s[2..].contains(':') {
                return None;
            }
        }
        #[cfg(not(windows))]
        if s.contains('\\') || s.contains(':') { return None; }
        local_path(s).filter(|p| p.file_name().is_some())
    }
    let (Some(a), Some(b)) = (checked(source), checked(staging)) else { return false; };
    let (Some(ap), Some(bp)) = (a.parent().and_then(Path::to_str), b.parent().and_then(Path::to_str))
        else { return false; };
    same_batch_path(ap, bp) && !same_batch_path(source, staging)
}

// OpenAI-Codex_SyncViewAL: Reject path spellings that could forge or redirect a review.
fn review_path_valid(path: &str) -> bool {
    local_path(path).is_some() && path.chars().count() <= 4096
        && !path.split(['/', '\\']).any(|part| part == "." || part == "..")
        && !path.chars().any(|c| c.is_control() || matches!(c,
            '\u{00ad}' | '\u{0600}'..='\u{0605}' | '\u{061c}' | '\u{06dd}' | '\u{070f}'
            | '\u{0890}'..='\u{0891}' | '\u{08e2}' | '\u{180e}' | '\u{200b}'..='\u{200f}'
            | '\u{2028}'..='\u{202e}' | '\u{2060}'..='\u{206f}' | '\u{feff}'
            | '\u{fff9}'..='\u{fffb}' | '\u{110bd}' | '\u{110cd}' | '\u{13430}'..='\u{1343f}'
            | '\u{1bca0}'..='\u{1bca3}' | '\u{1d173}'..='\u{1d17a}' | '\u{e0001}' | '\u{e0020}'..='\u{e007f}'))
        && {
            #[cfg(windows)]
            { let b = path.as_bytes(); b.len() >= 3 && b[0].is_ascii_alphabetic() && b[1] == b':' && !path[2..].contains(':') }
            #[cfg(not(windows))]
            { true }
        }
}

// Reconstruct only exact service renderings from already checked structured fields.
// A mismatch withdraws the review rather than displaying unverified text.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct AreaDisplay {
    game_id: String, clip_id: String, clip_sha256: String, path: String,
    start_ms: u64, end_ms: u64, rect: [u32; 4], masks: Vec<[u32; 4]>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ImportDisplay { game_id: String, sha256: String, path: String }

enum ReviewBody {
    Area(AreaDisplay),
    Import(ImportDisplay),
    Storage { key: &'static str, stage: u8, path: String, sha: String,
              bytes: Option<u64>, references: Option<u64>, recovery: Option<RecoveryProof> },
}
struct ReviewDisplay { body: ReviewBody, shown: String }

impl ReviewDisplay {
    fn wire(&self, lang: i32) -> Option<String> {
        if !(0..5).contains(&lang) { return None; }
        let word = |key: &str| video_word(lang, key);
        let line = |key: &str, value: String| Some(format!("{}: {}", word(key)?, value));
        let bounds = |r: [u32; 4]| format!("({}, {}, {}, {})", r[0], r[1],
            u64::from(r[0]) + u64::from(r[2]), u64::from(r[1]) + u64::from(r[3]));
        let lines = match &self.body {
            ReviewBody::Area(a) => {
                let mut lines = vec![line("r_game", a.game_id.clone())?, line("r_clip", a.clip_id.clone())?,
                    line("r_source", a.path.clone())?, format!("SHA-256: {}", a.clip_sha256),
                    line("r_start", a.start_ms.to_string())?, line("r_end", a.end_ms.to_string())?,
                    line("r_region", bounds(a.rect))?, line("r_masks", a.masks.len().to_string())?];
                if a.masks.is_empty() { lines.push(word("r_none")?.into()); }
                for (i, mask) in a.masks.iter().enumerate() { lines.push(format!("{}. {}", i + 1, bounds(*mask))); }
                lines
            }
            ReviewBody::Import(a) => vec![word("r_trust")?.into(), line("r_game", a.game_id.clone())?,
                line("r_file", a.path.clone())?, format!("SHA-256: {}", a.sha256)],
            ReviewBody::Storage { key, stage, path, sha, bytes, references, recovery } => {
                let number = |n: Option<u64>| -> Option<String> {
                    Some(match n { Some(n) => n.to_string(), None => word("s_unknown")?.into() })
                };
                let mut lines = vec![word(key)?.into(), line("s_stage", stage.to_string())?,
                    line("r_source", path.clone())?, format!("SHA-256: {sha}"),
                    line("s_bytes", number(*bytes)?)?, line("s_references", number(*references)?)?];
                if *key == "s_clear_cache" { lines.push(word("s_clear_cache_effect")?.into()); }
                if let Some(proof) = recovery {
                    lines.push(line("s_staging", proof.staging.clone())?);
                    lines.push(word(match proof.state {
                        view::RecoveryState::Prepared => "s_prepared",
                        view::RecoveryState::Staged => "s_staged",
                        view::RecoveryState::Unknown => return None,
                    })?.into());
                    lines.push(word("s_recovery_effect")?.into());
                }
                lines
            }
        };
        Some(lines.join("\n"))
    }

    fn from_view(v: &View, lang: i32, storage: Option<&StorageReview>) -> Option<Self> {
        if !(0..5).contains(&lang) || v.status_code != view::StatusCode::Confirm { return None; }
        let confirmation = v.extra.get("confirmation")?;
        let kind = confirmation.get("kind")?.as_str()?;
        let token = confirmation.get("token")?.as_str()?;
        let path = confirmation.get("details")?.get("path")?.as_str()?;
        // OpenAI-Codex_SyncViewAL: A receipt is displayed only with its exact challenge.
        if !view::hex(token, 32) || !review_path_valid(path)
            || v.extra.get("review_token").and_then(Value::as_str) != Some(token)
            || v.extra.get("review_path").and_then(Value::as_str) != Some(path)
        { return None; }
        let body = if let Some(st) = storage {
            let mapped = match st.kind.as_str() {
                "review-delete" => "delete_source", "review-unlink" => "unlink_reference",
                "review-clear-cache" => "clear_cache", "review-recovery" => "recovery", _ => return None,
            };
            if confirmation.as_object()?.len() != 3 || kind != st.kind || token != st.token || path != st.path
                || v.extra.get("review_kind").and_then(Value::as_str) != Some(mapped)
                || v.extra.get("review_stage").and_then(Value::as_u64) != Some(u64::from(st.stage))
            { return None; }
            let row = v.storage_items.get(st.index)?;
            let key = match st.kind.as_str() {
                "review-delete" => "s_delete_source", "review-unlink" => "s_unlink_reference",
                "review-clear-cache" => "s_clear_cache", "review-recovery" => "s_recovery", _ => return None,
            };
            // Counts are usable only if the complete rendering matches this challenge.
            let count = |s: &str| s.parse::<u64>().ok().filter(|n| n.to_string() == s);
            ReviewBody::Storage { key, stage:st.stage, path:st.path.clone(), sha:st.digest.clone(),
                bytes:count(&row.size), references:count(&row.references), recovery:st.recovery.clone() }
        } else {
            let mapped = match kind { "review-area" => "area", "reload" => "reload", "merge" => "merge", _ => return None };
            let fields = confirmation.as_object()?;
            let import = matches!(kind, "reload" | "merge");
            if v.extra.get("review_kind").and_then(Value::as_str) != Some(mapped)
                || v.extra.get("review_stage").and_then(Value::as_u64) != Some(1)
                || fields.len() != (if import { 5 } else { 3 })
                || (import && (confirmation.get("requires_trust_reviews").and_then(Value::as_bool) != Some(true)
                    || confirmation.get("trusted_sha256") != confirmation.get("details").and_then(|d| d.get("sha256"))))
            { return None; }
            let detail = confirmation.get("details")?.clone();
            match kind {
                "review-area" => {
                    let a: AreaDisplay = serde_json::from_value(detail).ok()?;
                    let valid_rect = |r: [u32;4]| r[2] > 0 && r[3] > 0
                        && r[0].checked_add(r[2]).is_some_and(|n| n <= 65535)
                        && r[1].checked_add(r[3]).is_some_and(|n| n <= 65535);
                    let [x,y,w,h] = a.rect;
                    if !view::hex(&a.game_id,32) || !view::hex(&a.clip_id,32) || !view::hex(&a.clip_sha256,64)
                        || !review_path_valid(&a.path) || a.start_ms >= a.end_ms || a.end_ms > i64::MAX as u64 || !valid_rect(a.rect)
                        || a.masks.len() > 64 || a.masks.iter().enumerate().any(|(i,r)|
                            !valid_rect(*r) || a.masks[..i].contains(r) || r[0] < x || r[1] < y
                                || u64::from(r[0])+u64::from(r[2]) > u64::from(x)+u64::from(w)
                                || u64::from(r[1])+u64::from(r[3]) > u64::from(y)+u64::from(h))
                    { return None; }
                    ReviewBody::Area(a)
                }
                "reload" | "merge" => {
                    let a: ImportDisplay = serde_json::from_value(detail).ok()?;
                    if !view::hex(&a.game_id,32) || !view::hex(&a.sha256,64) || !review_path_valid(&a.path)
                    { return None; }
                    ReviewBody::Import(a)
                }
                _ => return None,
            }
        };
        let raw = v.extra.get("review_detail")?.as_str()?;
        let display = Self { body, shown:raw.into() };
        (display.wire(lang).as_deref() == Some(raw)).then_some(display)
    }

    fn present(&self, ui: &DeskWindow, storage: Option<&StorageReview>) -> Option<String> {
        let mut text = self.wire(ui.global::<Desk>().get_lang())?;
        if let Some(st) = storage.filter(|st| st.recovery.is_some()) {
            text.push('\n'); text.push_str(&recovery_detail(ui, st)?);
        }
        Some(text)
    }
}

fn recovery_detail(ui: &DeskWindow, st: &StorageReview) -> Option<String> {
    let proof = st.recovery.as_ref()?;
    let lang = ui.global::<Desk>().get_lang();
    let explanation = match proof.state {
        view::RecoveryState::Prepared => crate::messages::tr(lang,
            "Cancel the prepared intent if it is still safe. No file movement is assumed.",
            "Cancel the prepared intent if it is still safe. No file movement is assumed.",
            "如仍可安全處理，將撤銷已準備的復原意圖。無法假定檔案已移動。",
            "如仍可安全處理，將撤銷已準備的復原意圖。無法假定檔案已移動。",
            "如仍可安全处理，将撤销已准备的恢复意图。无法假定文件已移动。"),
        view::RecoveryState::Staged => crate::messages::tr(lang,
            "Restore the staged file to its original location only if revalidation succeeds.",
            "Restore the staged file to its original location only if revalidation succeeds.",
            "只有重新驗證成功才會將暫存檔還原至原位置。", "只有重新驗證成功才會將暫存檔還原至原位置。",
            "仅在重新验证成功后才将暂存文件恢复到原位置。"),
        view::RecoveryState::Unknown => return None,
    };
    let source = crate::messages::tr(lang, "Original path", "Original path", "原路徑", "原路徑", "原路径");
    let staging = crate::messages::tr(lang, "Staging path", "Staging path", "暫存路徑", "暫存路徑", "暂存路径");
    Some(format!("{}: {}\n{}: {}\n{}", source, st.path, staging, proof.staging, explanation))
}

fn evidence_notice(ui: &DeskWindow) -> StatusDisplay {
    StatusDisplay::local(ui, "local_evidence")
}

fn source_review_notice(ui: &DeskWindow) -> StatusDisplay {
    StatusDisplay::local(ui, "local_source_review")
}

fn recovery_notice(ui: &DeskWindow, code: view::StatusCode) -> StatusDisplay {
    let key = match code {
        view::StatusCode::CommittedStageRetained => "local_committed",
        view::StatusCode::RecoveryRequired => "local_recovery",
        view::StatusCode::Unbound => "local_unbound",
        _ => "local_export",
    };
    StatusDisplay::local(ui, key)
}

fn video_tools_root(executable: &Path) -> Option<PathBuf> {
    if !executable.is_absolute() { return None; }
    Some(executable.parent()?.join("VideoTools"))
}

fn tools() -> Option<VerifiedTools> {
    let root = video_tools_root(&std::env::current_exe().ok()?)?;
    Some(VerifiedTools { install_root: root,
        ffmpeg_sha256: digest(option_env!("SHADOWPLAYER_FFMPEG_SHA256")?)?,
        ffprobe_sha256: digest(option_env!("SHADOWPLAYER_FFPROBE_SHA256")?)? })
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Purpose { Add, Relink }
struct Fingerprint {
    thread: JoinHandle<Result<[u8; 32], &'static str>>, context: Context, epoch: u64,
    edits: Edits, purpose: Purpose, path: String, clip: Option<(String, String)>,
}
struct BatchWork {
    job: batch::BatchJob, plan: batch::BatchPlan, context: Context, epoch: u64,
    edits: Edits, draft: String, prior: Vec<(String, String, String)>, cancelled: bool,
}
struct BatchCommit {
    draft: String, output: batch::BatchOutput, prior: Vec<(String, String, String)>,
}
// The selected registered clip is a context anchor, not the file being checked.
#[derive(Clone, PartialEq, Eq)]
struct ReferenceTarget {
    index: i32, clip: String, path: String, digest: String, pending: i32, revision: Option<i64>,
}

fn reference_target(v: &View) -> Option<ReferenceTarget> {
    if v.status_code != view::StatusCode::Ready || v.busy || v.paused || !v.stop_jobs.is_empty()
        || v.extra.contains_key("confirmation") || v.extra.get("review_stage").and_then(Value::as_i64) != Some(0)
        || v.manual_recovery_required || !v.storage_recoveries.is_empty() || v.reference_pending <= 0
    { return None; }
    let i = usize::try_from(v.storage_index).ok()?;
    let row = v.storage_items.get(i)?;
    if !view::storage_identity(row) || v.clips.get(i)?.path != row.path { return None; }
    Some(ReferenceTarget { index:v.storage_index, clip:row.title.clone(), path:row.path.clone(),
        digest:row.clip_sha256.clone(), pending:v.reference_pending, revision:scope_revision(v) })
}

fn reference_payload(edits: &Edits) -> Option<Value> {
    local_video_path(&edits.transfer_path)?;
    Some(json!({"path":edits.transfer_path}))
}

// A check can only reduce the outstanding count. It cannot replace a source,
// change selection, or introduce a confirmation or a write capability.
fn reference_reply(old: &View, fresh: &View, target: &ReferenceTarget) -> bool {
    reference_target(old).as_ref() == Some(target)
        && fresh.status_code == view::StatusCode::Ready && fresh.verified && !fresh.busy && !fresh.paused
        && fresh.stop_jobs.is_empty() && fresh.storage_recoveries.is_empty() && !fresh.manual_recovery_required
        && !fresh.extra.contains_key("confirmation")
        && fresh.extra.get("review_stage").and_then(Value::as_i64) == Some(0)
        && fresh.reference_pending == target.pending - 1
        && !fresh.can_pause && !fresh.can_resume && !fresh.can_cancel
        && !["job", "job_control", "preview_job", "size_job"].iter().any(|k| fresh.extra.contains_key(*k))
        && (!fresh.can_edit || old.can_edit) && (!fresh.can_analyze || old.can_analyze)
        && (!fresh.can_review || old.can_review) && (!fresh.can_configure || old.can_configure)
        && (!fresh.can_transfer || old.can_transfer) && (!fresh.can_relink || old.can_relink)
        && (!fresh.region_authorized || old.region_authorized)
        && (!fresh.can_delete_original || (fresh.reference_pending == 0
            && usize::try_from(fresh.storage_index).ok().and_then(|i| fresh.storage_items.get(i))
                .is_some_and(|r| view::storage_known(r) && r.references == "1")))
        && fresh.storage_index == target.index && fresh.clip_index == old.clip_index
        && fresh.mask_index == old.mask_index && fresh.observation_index == old.observation_index
        && fresh.configuration_index == old.configuration_index && fresh.catalog_index == old.catalog_index
        && fresh.sync_index == old.sync_index && fresh.selected_evidence == old.selected_evidence
        && fresh.moments == old.moments && fresh.region_authorized == old.region_authorized
        && scope_revision(fresh) == target.revision
        && fresh.storage_items.len() == old.storage_items.len()
        && old.storage_items.iter().zip(&fresh.storage_items).all(|(a,b)|
            a.title == b.title && a.path == b.path && a.clip_sha256 == b.clip_sha256)
        && old.clips.iter().zip(&fresh.clips).all(|(a,b)|
            a.path == b.path && a.start == b.start && a.end == b.end)
}

// OpenAI-Codex_RecheckHostAH: A visual reply belongs to the focus generation that requested it.
fn visual_generation_current(requested: Option<u64>, current: u64, focused: bool) -> bool {
    focused && requested == Some(current)
}

// OpenAI-Codex_TraceHostAZ: The anchor is local to the submitted analysis.
struct Pending {
    id: u64, context: Context, epoch: u64, action: String, value: String, edits: Edits,
    write: bool, fingerprint: Option<(Purpose, String, String, String)>, job: Option<Job>,
    reference: Option<ReferenceTarget>, cue_scope: Option<RegionScope>, ingest_cues: Vec<Option<RegionCue>>, ingest_patches: Vec<PatchCues>,
    ingest_traces: Vec<Option<CenterTrace>>,
    ingest_first_ms: Option<u64>,
    trace_anchor: u8,
    confirmation: Option<String>, storage_review: Option<StorageReview>, release: bool,
    batch: Option<BatchCommit>, observation: Option<ObservationTarget>, lang: i32, ingest_times: Vec<u64>, ingest_metrics: Vec<(u16, Option<i32>, Option<i32>)>,
    recheck: Option<u64>, ingest_wire: Option<(u64, Value)>, visual_focus: Option<u64>,
    sync_before: Option<Vec<view::SyncProjection>>,
}
// Only a successfully acknowledged ingest may publish these local frame times.
// No source pixels or user-entered values are retained here.
#[derive(Clone)]
struct DecodedEvidence {
    grant: Grant, epoch: u64, job: Job, interval: (u64, u64), area_revision: i64, at_ms: u64,
    metrics: (u16, Option<i32>, Option<i32>), cue: Option<(RegionScope, Option<RegionCue>, u64)>, patches: PatchCues,
    trace_anchor: u8,
    trace: Option<CenterTrace>,
}

// A local epoch is tied to one authorized analysis and is never reused by this host.
struct CueSession {
    scope: RegionScope, context: Context, epoch: u64, grant: Grant, job: Job, revision: i64, trace_anchor: u8,
}

fn cue_valid(cue: RegionCue, at: u64, interval: (u64, u64), rect: [u32; 4]) -> bool {
    let rect = Rect { x:rect[0], y:rect[1], w:rect[2], h:rect[3] };
    cue.valid_for(rect) && at < interval.1
        && at.checked_sub(cue.elapsed_ms).is_some_and(|start| start >= interval.0 && start < at)
}

fn scope_revision(v: &View) -> Option<i64> {
    v.extra.get("area_revision")?.as_i64().filter(|r| (0..=i64::from(i32::MAX)).contains(r))
}

impl DecodedEvidence {
    fn matches(&self, context: &Context, epoch: u64, grant: &Grant, edits: &Edits, v: &View, at: u64) -> bool {
        self.epoch == epoch && self.grant == *grant && grant.context == *context && self.at_ms == at
            && scope_revision(v) == Some(self.area_revision)
            && supported_interval(&edits.clip_start, &edits.clip_end) == Some(self.interval)
            && self.job.valid(context, grant, edits, v)
    }

    fn proposal(&self, proposal: String) -> ReviewEvidence {
        ReviewEvidence { context:self.grant.context.clone(), proposal, clip:self.grant.clip.clone(),
            digest:self.grant.digest.clone(), path:self.grant.path.clone(), interval:self.interval,
            rect:self.job.rect, masks:self.job.masks.clone(), scope_id:self.job.scope_id.clone(),
            authorization_id:self.job.authorization_id.clone(), area_revision:self.area_revision, at_ms:self.at_ms }
    }
}

fn row_time(row: &view::Entry) -> Option<u64> {
    let (time, rest) = row.detail.split_once(" ms · ")?;
    if time.is_empty() || time.len() > 12 || !time.bytes().all(|b| b.is_ascii_digit()) || rest.is_empty() { return None; }
    time.parse().ok()
}

// Local cues are not part of the ingest wire and must align with this decode only.
fn cue_batch_valid(scope: Option<RegionScope>, first: Option<u64>, times: &[u64],
                   cues: &[Option<RegionCue>], interval: (u64, u64), rect: [u32; 4]) -> bool {
    let Some(scope) = scope else { return first.is_none() && cues.is_empty(); };
    let Some(first) = first else { return false; };
    scope.session != 0 && scope.authorization != 0 && first >= interval.0 && first < interval.1
        && times.len() == cues.len() && times.iter().zip(cues).all(|(&at, cue)| {
            at >= first && at < interval.1 && cue.map_or(true, |c|
                cue_valid(c, at, interval, rect) && at.checked_sub(c.elapsed_ms).is_some_and(|t| t >= first))
        })
}

// Patches remain local to the sampled frame. The sampler checked the actual
// preceding decoded timestamp before selection, not the preceding retained row.
fn patch_at_valid(patches: PatchCues, at: u64, first: u64, interval: (u64, u64),
                  rect: [u32; 4], central: Option<RegionCue>) -> bool {
    patches.valid_for(Rect { x:rect[0], y:rect[1], w:rect[2], h:rect[3] })
        && at >= first && at < interval.1 && first >= interval.0
        && patches.0.iter().flatten().all(|p|
            central.map_or(true, |c| c.elapsed_ms == p.motion.elapsed_ms)
                && at.checked_sub(p.motion.elapsed_ms).is_some_and(|t| t >= first && t < at))
}

fn patch_batch_valid(p: &Pending, interval: (u64, u64), rect: [u32; 4]) -> bool {
    if p.cue_scope.is_none() { return p.ingest_patches.is_empty(); }
    let Some(first) = p.ingest_first_ms else { return false; };
    p.ingest_patches.len() == p.ingest_times.len() && p.ingest_cues.len() == p.ingest_times.len()
        && p.ingest_times.iter().zip(&p.ingest_cues).zip(&p.ingest_patches)
            .all(|((&at, &central), &patches)| patch_at_valid(patches, at, first, interval, rect, central))
}

// OpenAI-Codex_CenterWireAN: Local traces never enter the ingest wire. A bad
// trace drops the entire trace channel without rejecting the original features.
fn trace_anchor(value: &str) -> Option<u8> {
    match value.as_bytes() {
        b"" => Some(4),
        [b'0'..=b'3'] | [b'5'..=b'8'] => Some(value.as_bytes()[0] - b'0'),
        _ => None,
    }
}

fn checked_trace(trace: Option<CenterTrace>, rect: [u32; 4], at: u64, first: u64) -> Option<CenterTrace> {
    let rect = Rect { x:rect[0], y:rect[1], w:rect[2], h:rect[3] };
    if !rect.valid_for(u32::MAX, u32::MAX) { return None; }
    trace.filter(|t| t.valid_for(rect, at, first))
}

fn trace_channel(p: &Pending, interval: (u64, u64), rect: [u32; 4]) -> Vec<Option<CenterTrace>> {
    let empty = || vec![None; p.ingest_times.len()];
    let (Some(scope), Some(first)) = (p.cue_scope, p.ingest_first_ms) else { return empty(); };
    if p.trace_anchor > 8 || scope.session == 0 || scope.authorization == 0 || first < interval.0 || first >= interval.1
        || p.ingest_traces.len() != p.ingest_times.len() { return empty(); }
    let mut previous: Option<CenterTrace> = None;
    let mut stopped = false;
    for (i, (&at, &trace)) in p.ingest_times.iter().zip(&p.ingest_traces).enumerate() {
        if at < first || at >= interval.1 { return empty(); }
        let Some(t) = trace else {
            if previous.is_some() { stopped = true; }
            continue;
        };
        if stopped || t.anchor != p.trace_anchor || checked_trace(Some(t), rect, at, first).is_none()
            || (previous.is_none() && (i > 2 || u64::from(t.frames) <= i as u64)) { return empty(); }
        if let Some(prev) = previous {
            let Some(steps) = t.frames.checked_sub(prev.frames).filter(|n| *n > 0) else { return empty(); };
            let Some(elapsed) = t.at_ms.checked_sub(prev.at_ms) else { return empty(); };
            let steps = u64::from(steps);
            let dx = (i64::from(t.dx_px) - i64::from(prev.dx_px)).abs();
            let dy = (i64::from(t.dy_px) - i64::from(prev.dy_px)).abs();
            if elapsed < steps || elapsed > steps * 250
                || dx > i64::from(rect[2] / 16) * 2 * steps as i64
                || dy > i64::from(rect[3] / 16) * 2 * steps as i64 { return empty(); }
        }
        previous = Some(t);
    }
    p.ingest_traces.clone()
}

fn decoded_ingest(p: &Pending, old: &View, fresh: &View, grant: &Grant) -> Option<Vec<DecodedEvidence>> {
    let job = p.job.as_ref()?;
    let interval = supported_interval(&p.edits.clip_start, &p.edits.clip_end)?;
    let revision = scope_revision(old)?;
    let retained = fresh.extra.get("analysis_counts")?.get("retained")?.as_u64()?;
    if !cue_batch_valid(p.cue_scope, p.ingest_first_ms, &p.ingest_times, &p.ingest_cues, interval, job.rect)
        || !patch_batch_valid(p, interval, job.rect)
        || p.action != "ingest" || !p.write || fresh.status_code != view::StatusCode::Analyzed
        || scope_revision(fresh) != Some(revision) || retained != p.ingest_times.len() as u64
        || p.ingest_times.is_empty() || p.ingest_times.len() > job.review_budget
        || p.ingest_metrics.len() != p.ingest_times.len()
        || p.ingest_times.iter().any(|t| *t < interval.0 || *t >= interval.1)
        || p.ingest_times.windows(2).any(|w| w[0] >= w[1])
        || !job.valid(&p.context, grant, &p.edits, old) || !job.valid(&p.context, grant, &p.edits, fresh)
    { return None; }
    let traces = trace_channel(p, interval, job.rect);
    Some(p.ingest_times.iter().zip(&p.ingest_metrics).enumerate().map(|(i, (at_ms, metrics))| DecodedEvidence {
        grant:grant.clone(), epoch:p.epoch, job:job.clone(), interval, area_revision:revision, at_ms:*at_ms, metrics:*metrics,
        trace_anchor:p.trace_anchor,
        cue:p.cue_scope.and_then(|scope| p.ingest_first_ms.map(|first| (scope, p.ingest_cues[i], first))),
        patches:p.ingest_patches.get(i).copied().unwrap_or_default(), trace:traces[i],
    }).collect())
}

// OpenAI-Codex_RecheckHostAH: A saved numeric batch is a comparison basis only.
// It never recreates a source grant or carries an old visual receipt.
#[derive(Clone)]
struct RecheckBasis {
    context: Context, epoch: u64, grant: Grant, edits: Edits, job: Job, revision: i64,
    wire: (u64, Value), proposals: Vec<(String, u64)>,
}

fn same_recheck_job(old: &Job, new: &Job) -> bool {
    old.job_id != new.job_id && same_preview_scope(old, new) && old.review_budget == new.review_budget
}

fn saved_recheck_basis(p: &Pending, old: &View, fresh: &View, grant: &Grant) -> Option<RecheckBasis> {
    if p.recheck.is_some() || !fresh.can_recheck() || fresh.review_only() { return None; }
    let decoded = decoded_ingest(p, old, fresh, grant)?;
    let (processed, frames) = p.ingest_wire.as_ref()?;
    let counts = fresh.extra.get("analysis_counts")?.as_object()?;
    let added = fresh.extra.get("ingested")?.as_u64()?;
    if counts.len() != 2 || counts.get("processed")?.as_u64()? != *processed
        || counts.get("retained")?.as_u64()? != decoded.len() as u64
        || frames.as_array()?.len() != decoded.len() || added > decoded.len() as u64
        || fresh.observations.len() < old.observations.len()
        || !old.observations.iter().zip(&fresh.observations).all(|(a,b)| a.title == b.title)
    { return None; }
    let rows = &fresh.observations[old.observations.len()..];
    if rows.len() as u64 > added || rows.len() > 48 { return None; }
    let mut proposals = Vec::new();
    for row in rows {
        let at = row_time(row)?;
        if !view::hex(&row.title, 32) || decoded.iter().filter(|d| d.at_ms == at).count() != 1
            || proposals.iter().any(|(id, _): &(String, u64)| id == &row.title)
        { return None; }
        proposals.push((row.title.clone(), at));
    }
    Some(RecheckBasis { context:p.context.clone(), epoch:p.epoch, grant:grant.clone(),
        edits:p.edits.clone(), job:p.job.clone()?, revision:scope_revision(old)?,
        wire:(*processed, frames.clone()), proposals })
}

fn rechecked_evidence(p: &Pending, old: &View, fresh: &View, grant: &Grant, basis: &RecheckBasis)
    -> Option<(Vec<DecodedEvidence>, Vec<ReviewEvidence>)>
{
    let job = p.job.as_ref()?;
    let interval = supported_interval(&p.edits.clip_start, &p.edits.clip_end)?;
    let revision = scope_revision(old)?;
    let counts = fresh.extra.get("analysis_counts")?.as_object()?;
    let ids = fresh.extra.get("verified_proposals")?.as_array()?;
    let (processed, frames) = p.ingest_wire.as_ref()?;
    if p.recheck.is_none() || p.write || p.action != "ingest" || !fresh.review_only()
        || fresh.status_code != view::StatusCode::Analyzed || fresh.extra.get("ingested")?.as_u64()? != 0
        || counts.len() != 2 || counts.get("processed")?.as_u64()? != *processed
        || counts.get("retained")?.as_u64()? != p.ingest_times.len() as u64
        || p.ingest_wire.as_ref()? != &basis.wire || frames.as_array()?.len() != p.ingest_times.len()
        || p.ingest_times.is_empty() || p.ingest_times.len() > job.review_budget
        || p.ingest_metrics.len() != p.ingest_times.len()
        || p.ingest_times.iter().any(|t| *t < interval.0 || *t >= interval.1)
        || p.ingest_times.windows(2).any(|w| w[0] >= w[1])
        || !cue_batch_valid(p.cue_scope, p.ingest_first_ms, &p.ingest_times, &p.ingest_cues, interval, job.rect)
        || !patch_batch_valid(p, interval, job.rect)
        || p.trace_anchor != 4
        || p.context != basis.context || p.epoch != basis.epoch || *grant != basis.grant
        || !same_observation_scope(&p.edits, &basis.edits) || revision != basis.revision
        || scope_revision(fresh) != Some(revision) || !same_recheck_job(&basis.job, job)
        || !job.valid(&p.context, grant, &p.edits, old) || !job.valid(&p.context, grant, &p.edits, fresh)
        || old.observations.len() != fresh.observations.len()
        || !old.observations.iter().zip(&fresh.observations).all(|(a,b)| a.title == b.title)
    { return None; }
    let traces = trace_channel(p, interval, job.rect);
    let decoded: Vec<_> = p.ingest_times.iter().zip(&p.ingest_metrics).enumerate().map(|(i,(at,metrics))|
        DecodedEvidence { grant:grant.clone(), epoch:p.epoch, job:job.clone(), interval, area_revision:revision,
            trace_anchor:p.trace_anchor,
            at_ms:*at, metrics:*metrics, cue:p.cue_scope.and_then(|scope|
                p.ingest_first_ms.map(|first| (scope, p.ingest_cues[i], first))),
            patches:p.ingest_patches.get(i).copied().unwrap_or_default(), trace:traces[i] }).collect();
    let mut reviews = Vec::new();
    for id in ids {
        let id = id.as_str()?;
        let mut matching = basis.proposals.iter().filter(|(p,_)| p == id);
        let (_, at) = matching.next()?;
        if matching.next().is_some() || reviews.iter().any(|r: &ReviewEvidence| r.proposal == id)
            || !fresh.observations.iter().any(|r| r.title == id && row_time(r) == Some(*at))
        { return None; }
        let mut frames = decoded.iter().filter(|d| d.at_ms == *at);
        let frame = frames.next()?;
        if frames.next().is_some() { return None; }
        reviews.push(frame.proposal(id.to_owned()));
    }
    Some((decoded, reviews))
}

fn annotation_evidence(p: &Pending, old: &View, fresh: &View, grant: &Grant,
                       epoch: u64, decoded: &[DecodedEvidence]) -> Option<ReviewEvidence> {
    let at = milliseconds(&p.edits.annotation_time)?;
    if p.action != "save-annotation" || !p.write || p.epoch != epoch || p.context != grant.context
        || old.observation_index != -1 || fresh.status_code != view::StatusCode::Saved
        || fresh.observations.len() != old.observations.len().checked_add(1)?
        || !old.observations.iter().zip(&fresh.observations).all(|(a,b)| a.title == b.title)
    { return None; }
    let row = fresh.observations.last()?;
    if !view::hex(&row.title, 32) || row_time(row) != Some(at)
        || old.observations.iter().any(|r| r.title == row.title) { return None; }
    let mut candidates = decoded.iter().filter(|d| d.matches(&p.context, epoch, grant, &p.edits, old, at)
        && d.matches(&p.context, epoch, grant, &p.edits, fresh, at));
    let proof = candidates.next()?;
    if candidates.next().is_some() { return None; }
    Some(proof.proposal(row.title.clone()))
}

// A UI index is only a lookup into this exact, clip-scoped view.
#[derive(Clone, PartialEq, Eq)]
struct ObservationTarget {
    index: usize, proposal: String, clip: String, digest: String, receipt: Option<String>,
}

fn observation_target(v: &View, index: usize, selected: bool) -> Option<ObservationTarget> {
    let (_, clip) = v.selected()?;
    let row = v.observations.get(index)?;
    if !view::hex(&row.title, 32) || !view::hex(&clip.title, 32) || !view::hex(&clip.clip_sha256, 64) {
        return None;
    }
    let receipt = if selected {
        if usize::try_from(v.observation_index).ok() != Some(index) || !v.evidence_consistent() { return None; }
        Some(v.selected_evidence.as_ref()?.receipt.clone())
    } else { None };
    Some(ObservationTarget { index, proposal:row.title.clone(), clip:clip.title.clone(),
        digest:clip.clip_sha256.clone(), receipt })
}

// OpenAI-Codex_ReviewAuthorityAC: A visible row alone does not authorize review.
fn review_selection(v: &View, ui_index: i32, proposal: &str) -> bool {
    v.can_review && !v.busy && !v.paused && v.stop_jobs.is_empty()
        && ui_index == v.observation_index
        && usize::try_from(v.observation_index).ok()
            .and_then(|i| observation_target(v, i, true))
            .is_some_and(|target| target.proposal == proposal && target.receipt.is_some())
}

fn observation_reply(p: &Pending, v: &View) -> bool {
    let cleared = v.observation_index == -1 && v.selected_evidence.is_none();
    if p.action == "clear-observation" { return v.status_code == view::StatusCode::Ready && cleared; }
    let Some(t) = &p.observation else { return false; };
    let Some((_, clip)) = v.selected() else { return false; };
    if clip.title != t.clip || clip.clip_sha256 != t.digest
        || v.observations.get(t.index).map_or(true, |r| r.title != t.proposal) { return false; }
    if p.action == "select-observation" {
        v.status_code == view::StatusCode::Ready && observation_target(v, t.index, true)
            .is_some_and(|now| now.proposal == t.proposal && now.clip == t.clip && now.digest == t.digest)
    } else {
        matches!(p.action.as_str(), "confirm-observation" | "reject-observation" | "correct-observation")
            && t.receipt.as_ref().is_some_and(|r| view::hex(r, 64))
            && v.status_code == view::StatusCode::Saved && cleared
    }
}

// Link edits are intentionally excluded: they may be used only by an explicit correction.
fn same_observation_scope(a: &Edits, b: &Edits) -> bool {
    a.video_path == b.video_path && a.clip_start == b.clip_start && a.clip_end == b.clip_end
        && a.region_left == b.region_left && a.region_top == b.region_top
        && a.region_right == b.region_right && a.region_bottom == b.region_bottom
        && a.mask_left == b.mask_left && a.mask_top == b.mask_top
        && a.mask_right == b.mask_right && a.mask_bottom == b.mask_bottom
}

#[derive(Clone, PartialEq, Eq)]
struct RecoveryProof { id: String, state: view::RecoveryState, staging: String }
#[derive(Clone, PartialEq, Eq)]
struct StorageReview {
    kind: String, clip: String, path: String, digest: String, index: usize, stage: u8, token: String,
    recovery: Option<RecoveryProof>, area_revision: Option<i64>,
}
struct Release { context: Context, epoch: u64, edits: Edits, action: &'static str, value: String }
struct PreviewResult { context: Context, epoch: u64, edits: Edits, job: Job, feature: FrameFeature, image: MaskedPreview,
    moment: Option<MomentProof>, visual_focus: Option<u64> }
struct Review {
    token: String, kind: String, edits: Edits, context: Context, epoch: u64,
    trusted_sha: Option<String>, storage: Option<StorageReview>, display: Option<ReviewDisplay>,
}
impl Review {
    // OpenAI-Codex_SyncViewAL: The visible controls must still describe the bound receipt.
    fn controls_match(&self, ui: &DeskWindow) -> bool {
        let Some(display) = self.display.as_ref() else { return false; };
        let path = match &display.body {
            ReviewBody::Area(a) => a.path.as_str(), ReviewBody::Import(a) => a.path.as_str(),
            ReviewBody::Storage { path, .. } => path.as_str(),
        };
        let kind = match self.kind.as_str() {
            "review-area" => "area", "reload" => "reload", "merge" => "merge",
            "review-delete" => "delete_source", "review-unlink" => "unlink_reference",
            "review-clear-cache" => "clear_cache", "review-recovery" => "recovery", _ => return false,
        };
        let s = ui.global::<Studio>();
        !display.shown.is_empty() && s.get_v_review_detail().as_str() == display.shown
            && s.get_v_review_token().as_str() == self.token && s.get_v_review_kind().as_str() == kind
            && s.get_v_review_path().as_str() == path
            && s.get_v_review_stage() == self.storage.as_ref().map_or(1, |st| i32::from(st.stage))
    }
}
// OpenAI-Codex_ProgressHostAD: Position is derived only from accepted sampler frames.
struct AnalysisProgress {
    start: u64,
    end: u64,
    last: Option<u64>,
}

impl AnalysisProgress {
    fn new(start: u64, end: u64) -> Option<Self> {
        (start < end).then_some(Self { start, end, last: None })
    }

    fn observe(&mut self, at: u64, paused: bool) {
        if !paused && at >= self.start && at < self.end
            && self.last.map_or(true, |last| at > last) {
            self.last = Some(at);
        }
    }

    fn percent(&self) -> Option<u32> {
        let at = self.last?;
        let elapsed = at.checked_sub(self.start)?;
        let duration = self.end.checked_sub(self.start)?;
        if duration == 0 || at >= self.end { return None; }
        Some(((u128::from(elapsed) * 100) / u128::from(duration)) as u32)
    }
}

// Numeric progress is not a grant. Its immutable binding never restores cues or permissions.
struct ProgressBinding {
    grant: Grant, scope: RegionScope, revision: i64, deadline: Instant,
}

fn progress_binding_matches(binding: &ProgressBinding, grant: &Grant, scope: RegionScope,
                            revision: i64, now: Instant) -> bool {
    binding.scope.session != 0 && binding.scope.authorization != 0
        && binding.scope == scope && binding.grant == *grant
        && binding.revision == revision && now < binding.deadline
}

struct Decode {
    moment_preview: Option<MomentProof>,
    decoder: VideoDecoder, context: Context, epoch: u64, edits: Edits,
    job: Option<Job>, sampler: Option<reduce::ReviewSampler>, preview: Option<MaskedPreview>,
    feature: Option<FrameFeature>, cue_scope: Option<RegionScope>, first_frame_ms: Option<u64>, trace_anchor: u8,
    progress: Option<AnalysisProgress>, progress_binding: Option<ProgressBinding>, recheck: Option<u64>, visual_focus: Option<u64>,
}
struct Seek { position: f64, playback: bool, cancelled: bool, moment: Option<MomentProof> }

// A source and UI scope is never reconstructed from a late worker reply.
#[derive(Clone)]
struct MediaScope { grant: Grant, epoch: u64, edits: Edits }
struct SizeRun { probe: VideoProbe, scope: MediaScope, job_id: String }
struct SizeDisplay { scope: MediaScope, dimensions: VideoDimensions }
struct PlaybackDecode {
    decoder: VideoDecoder, buffer: player::PreviewBuffer, scope: MediaScope, job: Job,
}
struct Playback {
    player: player::PreviewPlayer, scope: MediaScope, job: Job, last_frame: Option<u64>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum LateReview { Cancel, Committed, Invalid }

fn review_request(p: &Pending) -> bool {
    !p.release && matches!(p.action.as_str(), "review-area" | "reload" | "merge" |
        "review-delete" | "review-unlink" | "review-clear-cache" | "review-recovery" | "confirm-review")
}

#[derive(Clone, PartialEq, Eq)]
struct MomentChoice { grant: Grant, epoch: u64, revision: i64, moment: view::Moment }

// OpenAI-Codex_MomentPreviewAF: bind a preview to the exact retained evidence.
#[derive(Clone)]
struct MomentProof {
    evidence: DecodedEvidence, moment: view::Moment, choice: Option<MomentChoice>,
}

// The existing seek protocol accepts a ratio. Only use a ratio that round-trips
// to the exact retained millisecond under the service's truncation rule.
fn moment_position(interval: (u64, u64), at: u64) -> Option<f64> {
    let (start, end) = interval;
    let duration = end.checked_sub(start)?;
    if duration == 0 || duration > 120_000 || at < start || at >= end { return None; }
    let offset = at - start;
    let mut ratio = offset as f64 / duration as f64;
    let decoded = |r: f64| (r * duration as f64) as u64;
    if decoded(ratio) < offset { ratio = f64::from_bits(ratio.to_bits().checked_add(1)?); }
    else if decoded(ratio) > offset { ratio = f64::from_bits(ratio.to_bits().checked_sub(1)?); }
    let wire = ratio.to_string().parse::<f64>().ok()?;
    (wire.is_finite() && (0.0..=1.0).contains(&wire) && decoded(wire) == offset).then_some(wire)
}

fn same_preview_scope(a: &Job, b: &Job) -> bool {
    a.game_id == b.game_id && a.clip_id == b.clip_id && a.clip_sha256 == b.clip_sha256
        && a.scope_id == b.scope_id && a.authorization_id == b.authorization_id
        && a.rect == b.rect && a.masks == b.masks
}

// A visible time is usable only while its native decode proof and live grant agree.
fn moment_proven(moment: &view::Moment, context: &Context, epoch: u64, grant: &Grant,
                 edits: &Edits, v: &View, decoded: &[DecodedEvidence]) -> bool {
    v.region_authorized && v.moments.contains(moment)
        && decoded.iter().filter(|d| d.matches(context, epoch, grant, edits, v, moment.frame_ms)).count() == 1
        && decoded.iter().any(|d| d.matches(context, epoch, grant, edits, v, moment.frame_ms)
            && d.metrics == (moment.change_milli, moment.dx, moment.dy))
}

#[derive(Default)]
pub(super) struct VideoHost {
    context: Option<Context>, epoch: u64, view: Option<View>, baseline: Option<Edits>, dirty: bool,
    grant: Option<Grant>, bound: Vec<Grant>, review: Option<Review>, pending: Option<Pending>,
    invalid_review_id: Option<u64>, invalid_prediction_id: Option<u64>, review_evidence: Vec<ReviewEvidence>, decoded_evidence: Vec<DecodedEvidence>,
    observation_scope: Option<Edits>, observation_clear_needed: bool, observation_lang: Option<i32>,
    annotation_exists_draft: Option<(Context, u64, Edits)>,
    locale_lang: Option<i32>, recheck_basis: Option<RecheckBasis>, recheck_serial: u64,
    sync_paint_key: Option<(i32, Option<u64>)>, published_sync_enabled: Option<bool>,
    shown_moment: Option<MomentProof>, moment_choice: Option<MomentChoice>, published_moments: Vec<(usize, view::Moment)>, moment_lang: Option<i32>,
    published_cues: Vec<view::LocalCue>, cue_serial: u64, cue_session: Option<CueSession>,
    fingerprint: Option<Fingerprint>, decode: Option<Decode>, retiring: Vec<VideoDecoder>,
    releases: VecDeque<Release>, preview_result: Option<PreviewResult>, revoke_needed: bool, export_uncertain: bool, faulted: bool, fault_write: bool,
    seek: Option<Seek>, paused: bool,
    last_frame: Option<(Job, FrameFeature, Edits)>, links: [Option<(String, String, usize)>; 3],
    needs_enter: bool, trust_path: Option<String>,
    progress_presented: bool, status_display: Option<StatusDisplay>, progress_display: Option<StatusDisplay>,
    prediction_supported: Option<bool>,
    batch: Option<BatchWork>, completed_batch: Option<(Context, String)>,
    probe: Option<SizeRun>, retiring_probes: Vec<VideoProbe>, size_display: Option<SizeDisplay>,
    size_state: i32, size_cancelled: bool,
    play_decode: Option<PlaybackDecode>, playback: Option<Playback>, play_state: i32, play_cancelled: bool,
    refresh_after_release: Option<(Context, u64)>, availability_refresh_id: Option<u64>,
}

impl VideoHost {
    // OpenAI-Codex_SyncViewAL: Direction labels are display only and never authorize a write.
    fn publish_sync_selection(&self, ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        let focused = ui.window().with_winit_window(|w| w.has_focus()).unwrap_or(false);
        let pair = if focused && !self.busy() && !self.paused && !self.faulted && !self.revoke_needed && self.review.is_none() {
            self.view.as_ref().and_then(View::selected_sync_pair)
        } else { None };
        let (source, target) = pair.unwrap_or(("", ""));
        if s.get_v_sync_selected_source().as_str() != source { s.set_v_sync_selected_source(source.into()); }
        if s.get_v_sync_selected_target().as_str() != target { s.set_v_sync_selected_target(target.into()); }
    }

    fn clear_sync_selection(ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        s.set_v_sync_selected_source("".into()); s.set_v_sync_selected_target("".into());
    }

    pub(super) fn busy(&self) -> bool {
        self.needs_enter || self.revoke_needed || !self.releases.is_empty() || self.pending.is_some()
            || self.fingerprint.is_some() || self.batch.is_some() || self.decode.is_some() || !self.retiring.is_empty()
            || self.probe.is_some() || !self.retiring_probes.is_empty() || self.play_decode.is_some() || self.playback.is_some()
            || self.refresh_after_release.is_some() || self.observation_clear_needed
    }
    pub(super) fn write_pending(&self) -> bool { self.pending.as_ref().is_some_and(|p| p.write) }
    pub(super) fn dirty(&self) -> bool { self.dirty }
    /// Close the old engine only after every local decoder has joined.
    pub(super) fn revoke_required(&self) -> bool {
        self.revoke_needed && self.decode.is_none() && self.retiring.is_empty()
            && self.probe.is_none() && self.retiring_probes.is_empty() && self.play_decode.is_none() && !self.write_pending()
    }
    /// Called by the shell after it has cancelled the old connection once.
    pub(super) fn engine_revoked(&mut self, ui: &DeskWindow) -> bool {
        if !self.revoke_required() { return false; }
        self.clear_cues(ui);
        self.clear_moment(ui); self.published_moments.clear(); self.moment_lang = None;
        View::paint_moments(ui, &[]); View::clear_reference(ui);
        self.pending = None; self.invalid_review_id = None; self.invalid_prediction_id = None; self.releases.clear(); self.revoke_needed = false;
        self.review_evidence.clear(); self.decoded_evidence.clear(); self.observation_scope = None;
        self.observation_clear_needed = false; self.observation_lang = None;
        self.preview_result = None; self.needs_enter = false;
        self.refresh_after_release = None; self.availability_refresh_id = None;
        self.faulted = true;
        true
    }

    // Only newly returned proposals from a verified ingest can be associated with
    // its exact source and mask scope. Older or imported rows have no such proof.
    fn remember_ingest(&mut self, ui: &DeskWindow, p: &Pending, fresh: &View) {
        let (Some(old), Some(grant)) = (self.view.as_ref(), self.grant.as_ref()) else { return; };
        if self.context.as_ref() != Some(&p.context) || self.epoch != p.epoch
            || !self.visual_current(ui, p.visual_focus) { return; }
        let Some(decoded) = decoded_ingest(p, old, fresh, grant) else { return; };
        let cue_current = self.cue_session_current(ui) && self.cue_session.as_ref().is_some_and(|s|
            Some(s.scope) == p.cue_scope && s.context == p.context && s.epoch == p.epoch
                && s.grant == *grant && p.job.as_ref().is_some_and(|j|
                    j.job_id == s.job.job_id && j.scope_id == s.job.scope_id
                        && j.authorization_id == s.job.authorization_id));
        // A completed background write remains saved, but a revoked visual session
        // cannot republish its old frames or establish a new review authority.
        if !cue_current { return; }
        retain_evidence(&mut self.review_evidence, &p.context, Some(grant), fresh);
        // Repeated ingests of the same frame do not create a second authority.
        for d in decoded {
            self.decoded_evidence.retain(|old| !(old.grant == d.grant && old.epoch == d.epoch
                && old.job.scope_id == d.job.scope_id && old.job.authorization_id == d.job.authorization_id
                && old.area_revision == d.area_revision && old.at_ms == d.at_ms));
            self.decoded_evidence.push(d);
        }
        if self.decoded_evidence.len() > 256 {
            let excess = self.decoded_evidence.len() - 256;
            self.decoded_evidence.drain(..excess);
        }
        if fresh.observations.len() < old.observations.len()
            || !old.observations.iter().zip(&fresh.observations).all(|(a,b)| a.title == b.title)
        { return; }
        let new = &fresh.observations[old.observations.len()..];
        let Some(added) = fresh.extra.get("ingested").and_then(Value::as_u64) else { return; };
        if new.len() as u64 > added || self.review_evidence.len().saturating_add(new.len()) > 256 { return; }
        for row in new {
            let Some(at) = row_time(row) else { continue; };
            let mut matches = self.decoded_evidence.iter().filter(|d|
                d.matches(&p.context, p.epoch, grant, &p.edits, fresh, at));
            if let Some(d) = matches.next() {
                if matches.next().is_none() && view::hex(&row.title, 32) {
                    self.review_evidence.push(d.proposal(row.title.clone()));
                }
            }
        }
    }

    fn remember_annotation(&mut self, p: &Pending, fresh: &View) {
        let (Some(old), Some(grant)) = (self.view.as_ref(), self.grant.as_ref()) else { return; };
        if self.context.as_ref() != Some(&p.context) { return; }
        let Some(proof) = annotation_evidence(p, old, fresh, grant, self.epoch, &self.decoded_evidence) else { return; };
        retain_evidence(&mut self.review_evidence, &p.context, Some(grant), fresh);
        if self.review_evidence.len() < 256 && !self.review_evidence.iter().any(|e| e.proposal == proof.proposal) {
            self.review_evidence.push(proof);
        }
    }

    fn invalidate_observation(&mut self, ui: &DeskWindow) {
        self.clear_sync_frame(ui);
        if self.observation_scope.is_some() {
            if let Some(expected) = self.baseline.as_ref().map(|b| b.annotation_time.clone()) {
                self.clear_annotation_projection(ui, &expected);
            }
        }
        if self.view.as_ref().is_some_and(|v| v.observation_index >= 0)
            || self.pending.as_ref().is_some_and(|p| p.action == "select-observation") {
            self.observation_clear_needed = true;
        }
        self.observation_scope = None; self.observation_lang = None;
        View::clear_evidence(ui);
    }

    fn sync_selection_matches(&self, ui: &DeskWindow, p: &Pending, fresh: &View) -> bool {
        let Some(old) = self.view.as_ref() else { return false; };
        let selected = p.value.parse::<i32>().ok().filter(|i| *i >= 0 && i.to_string() == p.value);
        if !fresh.mapping_read_only() && (!sync_reply_quiet(fresh, p.lang, "select-sync", view::StatusCode::Ready, "m_ready")
            || selected != Some(fresh.sync_index) || fresh.sync_projection.as_ref().and_then(|r| r.get(fresh.sync_index as usize)).is_none()) { return false; }
        if old.same_sync_content(fresh) { return true; }
        // Only an expired, locally bound receipt may disappear on a read-only selection.
        p.action == "select-sync" && p.edits == Edits::read(ui)
            && p.lang == ui.global::<Desk>().get_lang() && self.observation_lang == Some(p.lang)
            && self.observation_scope.as_ref().is_some_and(|e| same_observation_scope(e, &p.edits))
            && old.selected_evidence.as_ref().is_some_and(|e| self.observation_proven(ui, old, &e.proposal_id))
            && old.sync_evidence_dropped(fresh)
    }

    fn observation_proven(&self, ui: &DeskWindow, v: &View, proposal: &str) -> bool {
        let (Some(context), Some(grant), Some((clip, row))) =
            (self.context.as_ref(), self.grant.as_ref(), v.selected()) else { return false; };
        let edits = Edits::read(ui);
        Context::read(ui).as_ref() == Some(context) && grant.context == *context
            && row.title == grant.clip && row.clip_sha256 == grant.digest && clip.path == grant.path
            && edits.video_path == grant.path && !mask_pending(&edits)
            && milliseconds(&clip.start) == milliseconds(&edits.clip_start)
            && milliseconds(&clip.end) == milliseconds(&edits.clip_end)
            && supported_interval(&edits.clip_start, &edits.clip_end).is_some()
            && self.review_evidence.iter().any(|e| e.matches(proposal, grant, &edits, v))
    }

    fn review_current(&self, ui: &DeskWindow, v: &View, proposal: &str) -> bool {
        !self.faulted && !self.busy()
            && review_selection(v, ui.global::<Studio>().get_v_observation_index(), proposal)
            && !self.observation_clear_needed
            && self.observation_lang == Some(ui.global::<Desk>().get_lang())
            && self.observation_scope.as_ref().is_some_and(|old| same_observation_scope(old, &Edits::read(ui)))
            && self.observation_proven(ui, v, proposal)
    }

    fn clear_annotation_projection(&mut self, ui: &DeskWindow, expected: &str) {
        let current = Edits::read(ui);
        if self.baseline.as_mut().is_some_and(|base| clear_generated_time(base, &current, expected)) {
            ui.global::<Studio>().set_v_annotation_time("".into());
        }
    }

    // OpenAI-Codex_SyncViewAL: Restore the ordinary timeline label when a retained frame is cleared.
    fn clear_shown_moment(&mut self, ui: &DeskWindow) {
        if self.shown_moment.take().is_some() {
            self.last_frame = None;
            Self::clear_preview(ui);
            if self.playback.is_none() {
                if let Some(v) = self.view.as_ref() {
                    ui.global::<Studio>().set_v_time_label(v.time_label.as_str().into());
                }
            }
        }
    }

    fn clear_moment(&mut self, ui: &DeskWindow) {
        self.clear_shown_moment(ui);
        if let Some(choice) = self.moment_choice.take() {
            self.clear_annotation_projection(ui, &choice.moment.frame_ms.to_string());
        }
    }

    fn available_moments(&self, ui: &DeskWindow) -> Vec<(usize, view::Moment)> {
        if self.faulted || self.revoke_needed { return vec![]; }
        let (Some(scope), Some(v)) = (self.media_scope(ui), self.view.as_ref()) else { return vec![]; };
        v.moments.iter().enumerate().filter(|(_, m)|
            moment_proven(m, &scope.grant.context, self.epoch, &scope.grant, &scope.edits, v, &self.decoded_evidence))
            .map(|(i, m)| (i, m.clone())).collect()
    }

    fn invalidate_recheck_serial(&mut self) {
        if let Some(next) = self.recheck_serial.checked_add(1) { self.recheck_serial = next; }
        else { self.recheck_basis = None; self.revoke_needed = true; }
    }

    fn recheck_current(&self, ui: &DeskWindow) -> bool {
        let (Some(b), Some(media), Some(v)) =
            (self.recheck_basis.as_ref(), self.media_scope(ui), self.view.as_ref()) else { return false; };
        !self.faulted && !self.revoke_needed && b.epoch == self.epoch
            && self.context.as_ref() == Some(&b.context) && media.grant == b.grant
            && same_observation_scope(&b.edits, &media.edits) && scope_revision(v) == Some(b.revision)
            && b.job.valid(&b.context, &media.grant, &media.edits, v)
    }

    fn visual_current(&self, ui: &DeskWindow, serial: Option<u64>) -> bool {
        !self.faulted && !self.revoke_needed && visual_generation_current(serial, self.recheck_serial,
            ui.window().with_winit_window(|w| w.has_focus()).unwrap_or(false))
    }

    fn recheck_live(&self, ui: &DeskWindow, serial: u64) -> bool {
        self.recheck_serial == serial && self.recheck_current(ui)
            && ui.window().with_winit_window(|w| w.has_focus()).unwrap_or(false)
    }

    fn render_recheck(&mut self, ui: &DeskWindow, worker_busy: bool) {
        if self.recheck_basis.is_some() && !self.recheck_current(ui) { self.recheck_basis = None; }
        let allowed = !worker_busy && !self.busy() && self.review.is_none()
            && self.view.as_ref().is_some_and(|v| v.can_recheck() && v.observation_index == -1)
            && self.recheck_live(ui, self.recheck_serial) && self.available_moments(ui).is_empty();
        let s = ui.global::<Studio>();
        if s.get_v_can_recheck() != allowed { s.set_v_can_recheck(allowed); }
    }

    fn begin_recheck(&mut self, ui: &DeskWindow, worker: &mut Worker) {
        if self.busy() || worker.busy() || self.review.is_some()
            || !self.view.as_ref().is_some_and(|v| v.can_recheck() && v.observation_index == -1)
            || !self.recheck_live(ui, self.recheck_serial) || !self.available_moments(ui).is_empty()
        { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return; }
        if self.submit(ui, worker, "analyze", "", json!({"review_only":true}), false, None, None) {
            if let Some(p) = self.pending.as_mut() { p.recheck = Some(self.recheck_serial); }
            ui.global::<Studio>().set_v_can_recheck(false);
        }
    }

    fn recheck_reply(&mut self, ui: &DeskWindow, p: &Pending, fresh: Option<&View>, valid: bool) {
        if p.write || !p.value.is_empty() { self.revoke_needed = true; return; }
        let serial = p.recheck.unwrap_or(u64::MAX);
        let live = valid && self.recheck_live(ui, serial)
            && same_observation_scope(&p.edits, &Edits::read(ui));
        if p.action == "analyze" {
            let job = fresh.and_then(|v| v.extra.get("job")).cloned()
                .and_then(|j| serde_json::from_value::<Job>(j).ok());
            let bound = job.as_ref().is_some_and(|j| self.recheck_basis.as_ref().is_some_and(|b|
                same_recheck_job(&b.job, j)
                    && self.view.as_ref().is_some_and(|old| j.valid(&p.context, &b.grant, &p.edits, old))
                    && fresh.is_some_and(|v| j.valid(&p.context, &b.grant, &p.edits, v))));
            if live && bound && fresh.is_some_and(|v| v.review_only() && v.status_code == view::StatusCode::Running
                && !v.extra.contains_key("verified_proposals")) {
                if let Some(job) = job {
                    if self.start_decode(ui, job.clone(), None, false, Some(serial), 4) {
                        if let Some(d) = self.decode.as_mut() { d.recheck = Some(serial); }
                        return;
                    }
                    self.release(p.context.clone(), p.epoch, p.edits.clone(), "cancel-job", job.job_id);
                }
            } else if bound {
                if let Some(job) = job {
                    self.release(p.context.clone(), p.epoch, p.edits.clone(), "cancel-job", job.job_id);
                }
            } else { self.revoke_needed = true; }
        } else if p.action == "ingest" {
            let result = if live && self.cue_session_current(ui) {
                self.view.as_ref().zip(fresh).zip(self.grant.as_ref()).zip(self.recheck_basis.as_ref())
                    .and_then(|(((old, fresh), grant), basis)| rechecked_evidence(p, old, fresh, grant, basis))
            } else { None };
            if let (Some((decoded, reviews)), Some(v)) = (result, fresh) {
                self.decoded_evidence = decoded; self.review_evidence = reviews;
                self.view = Some(v.clone());
                self.sync_paint_key = None; self.published_sync_enabled = None;
                self.render_moments(ui);
                return;
            }
            if fresh.is_none() || fresh.is_some_and(|v| revoked_status(v.status_code)) { self.revoke_needed = true; }
        } else { self.revoke_needed = true; }
        if live { self.recheck_basis = None; }
        // A failed or interrupted reread cannot restore a preview or a receipt.
        if self.context.as_ref() == Some(&p.context) && self.epoch == p.epoch {
            self.clear_cues(ui); Self::clear_preview(ui);
            ui.global::<Studio>().set_v_can_recheck(false);
            if live { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
        }
    }

    fn cue_session_current(&self, ui: &DeskWindow) -> bool {
        let (Some(session), Some(media), Some(v)) =
            (self.cue_session.as_ref(), self.media_scope(ui), self.view.as_ref()) else { return false; };
        session.trace_anchor <= 8 && session.scope.session != 0 && session.scope.authorization != 0
            && session.context == media.grant.context && session.epoch == media.epoch
            && session.grant == media.grant && scope_revision(v) == Some(session.revision)
            && session.job.valid(&session.context, &session.grant, &media.edits, v)
    }

    fn clear_cues(&mut self, ui: &DeskWindow) {
        if let Some(d) = self.decode.as_mut() { d.progress_binding = None; }
        self.clear_visual_cues(ui);
    }

    fn clear_visual_cues(&mut self, ui: &DeskWindow) {
        self.clear_sync_frame(ui);
        self.cue_session = None;
        for d in &mut self.decoded_evidence { d.cue = None; d.patches = PatchCues::default(); d.trace = None; }
        self.published_cues.clear(); self.published_moments.clear(); self.moment_lang = None;
        View::paint_moments(ui, &[]);
    }

    fn local_cue(&self, ui: &DeskWindow, moment: &view::Moment) -> view::LocalCue {
        // No local proof means no extra text. A verified noninitial frame may lack a cue.
        let resolve = || -> Option<view::LocalCue> {
            if !self.cue_session_current(ui) { return None; }
            let session = self.cue_session.as_ref()?;
            let media = self.media_scope(ui)?;
            let v = self.view.as_ref()?;
            let mut matches = self.decoded_evidence.iter().filter(|d|
                d.matches(&session.context, session.epoch, &session.grant, &media.edits, v, moment.frame_ms)
                    && d.job.job_id == session.job.job_id && d.job.scope_id == session.job.scope_id
                    && d.job.authorization_id == session.job.authorization_id
                    && d.trace_anchor == session.trace_anchor && same_preview_scope(&d.job, &session.job));
            let d = matches.next()?;
            if matches.next().is_some() || d.metrics != (moment.change_milli, moment.dx, moment.dy) { return None; }
            let (scope, cue, first) = d.cue?;
            if scope != session.scope || moment.frame_ms < first { return None; }
            if moment.frame_ms == first {
                return (cue.is_none() && d.patches == PatchCues::default()).then_some(view::LocalCue::NoHistory);
            }
            if cue.is_some_and(|c| !cue_valid(c, moment.frame_ms, d.interval, d.job.rect)
                || !moment.frame_ms.checked_sub(c.elapsed_ms).is_some_and(|t| t >= first))
                || !patch_at_valid(d.patches, moment.frame_ms, first, d.interval, d.job.rect, cue)
            { return None; }
            if let Some(trace) = checked_trace(d.trace, d.job.rect, moment.frame_ms, first)
                .filter(|t| t.anchor == session.trace_anchor && t.first_ms >= d.interval.0 && t.at_ms < d.interval.1) {
                Some(view::LocalCue::Trace(cue, d.patches, trace))
            } else if d.patches != PatchCues::default() {
                Some(view::LocalCue::Patches(cue, d.patches))
            } else { Some(cue.map_or(view::LocalCue::Unknown, view::LocalCue::Estimate)) }
        };
        resolve().unwrap_or(view::LocalCue::NoHistory)
    }

    fn render_moments(&mut self, ui: &DeskWindow) {
        if self.cue_session.is_some() && !self.cue_session_current(ui) { self.clear_cues(ui); }
        let rows = self.available_moments(ui);
        let cues: Vec<_> = rows.iter().map(|(_, m)| self.local_cue(ui, m)).collect();
        let lang = ui.global::<Desk>().get_lang();
        let sync_enabled = !self.busy() && !self.paused && self.review.is_none()
            && self.view.as_ref().is_some_and(|v| !v.busy && !v.paused && !v.mapping_read_only())
            && self.baseline.as_ref().is_some_and(|base| same_sync_fields(base, &Edits::read(ui)));
        if self.published_moments != rows || self.published_cues != cues || self.moment_lang != Some(lang)
            || self.published_sync_enabled != Some(sync_enabled)
        {
            let details = if sync_enabled {
                self.view.as_ref().zip(self.grant.as_ref()).map(|(v,g)| rows.iter()
                    .map(|(_, m)| v.sync_estimate_lines(&g.clip, m.frame_ms, lang)).collect::<Vec<_>>()).unwrap_or_default()
            } else { Vec::new() };
            View::paint_moments_with_sync(ui, &rows.iter().map(|(_, m)| m.clone()).collect::<Vec<_>>(), &cues, &details);
            self.published_moments = rows; self.published_cues = cues; self.moment_lang = Some(lang);
            self.published_sync_enabled = Some(sync_enabled);
        }
        if self.moment_choice.as_ref().is_some_and(|c|
            self.grant.as_ref() != Some(&c.grant) || self.epoch != c.epoch
                || !self.view.as_ref().is_some_and(|v| scope_revision(v) == Some(c.revision))
                || !self.published_moments.iter().any(|(_, m)| *m == c.moment)
                || Edits::read(ui).annotation_time != c.moment.frame_ms.to_string()) {
            self.clear_moment(ui);
        }
    }

    // OpenAI-Codex_SyncViewAL: Remove frame estimates immediately when their proof is cleared.
    fn clear_sync_frame(&mut self, ui: &DeskWindow) {
        if self.sync_paint_key.is_some_and(|(_, at)| at.is_some()) {
            if let Some(v) = self.view.as_ref() { v.paint_sync(ui, None); }
        }
        self.sync_paint_key = None;
    }

    fn render_sync(&mut self, ui: &DeskWindow) {
        let Some(v) = self.view.as_ref() else { self.sync_paint_key = None; return; };
        let lang = ui.global::<Desk>().get_lang();
        let has_frame = v.sync_projection.as_ref().is_some_and(|rows| rows.iter().any(|r| r.frame.is_some()));
        let focused = ui.window().with_winit_window(|w| w.has_focus()).unwrap_or(false);
        let proof = v.selected_evidence.as_ref().filter(|_| has_frame && focused && !self.paused).and_then(|selected| {
            if !self.review_current(ui, v, &selected.proposal_id) { return None; }
            let grant = self.grant.as_ref()?;
            let edits = Edits::read(ui);
            self.review_evidence.iter().find(|e| e.matches(&selected.proposal_id, grant, &edits, v))
                .map(|e| (e.clip.as_str(), e.at_ms))
        });
        let key = (lang, proof.map(|(_, at)| at));
        if self.sync_paint_key != Some(key) {
            v.paint_sync(ui, proof);
            self.sync_paint_key = Some(key);
        }
    }

    fn moment_preview_current(&self, ui: &DeskWindow, proof: &MomentProof) -> bool {
        if self.faulted || self.revoke_needed || self.review.is_some()
            || !ui.window().with_winit_window(|w| w.has_focus()).unwrap_or(false)
            || self.moment_choice.as_ref() != proof.choice.as_ref() { return false; }
        let (Some(media), Some(v)) = (self.media_scope(ui), self.view.as_ref()) else { return false; };
        annotation_ms(&media.edits.annotation_time) == Some(proof.moment.frame_ms)
            && proof.evidence.matches(&media.grant.context, media.epoch, &media.grant, &media.edits, v, proof.moment.frame_ms)
            && moment_proven(&proof.moment, &media.grant.context, media.epoch, &media.grant,
                &media.edits, v, &self.decoded_evidence)
            && self.decoded_evidence.iter().any(|d| d.job.job_id == proof.evidence.job.job_id
                && same_preview_scope(&d.job, &proof.evidence.job)
                && d.matches(&media.grant.context, media.epoch, &media.grant, &media.edits, v, proof.moment.frame_ms))
    }

    fn retained_moment(&self, ui: &DeskWindow) -> Option<MomentProof> {
        let media = self.media_scope(ui)?;
        let v = self.view.as_ref()?;
        if self.review.is_some() || v.busy || v.paused || !v.stop_jobs.is_empty()
            || v.extra.contains_key("confirmation") { return None; }
        let at = annotation_ms(&media.edits.annotation_time)?;
        let mut rows = self.published_moments.iter().filter(|(_, m)| m.frame_ms == at);
        let moment = rows.next()?.1.clone();
        if rows.next().is_some() || self.moment_choice.as_ref().is_some_and(|c| c.moment != moment) { return None; }
        let evidence = self.decoded_evidence.iter().find(|d|
            d.matches(&media.grant.context, media.epoch, &media.grant, &media.edits, v, at))?.clone();
        let proof = MomentProof { evidence, moment, choice:self.moment_choice.clone() };
        self.moment_preview_current(ui, &proof).then_some(proof)
    }

    fn select_moment(&mut self, ui: &DeskWindow, value: &str) {
        let index = value.parse::<usize>().ok().filter(|i| i.to_string() == value);
        let rows = self.available_moments(ui);
        let selected = index.and_then(|i| self.published_moments.get(i))
            .filter(|r| rows.contains(r));
        let (Some((_, moment)), Some(grant), Some(v)) = (selected, self.grant.as_ref(), self.view.as_ref())
            else { self.status_display = Some(evidence_notice(ui)); return; };
        if self.busy() || self.review.is_some() || v.busy || v.paused || !v.stop_jobs.is_empty()
            || v.extra.contains_key("confirmation") || v.observation_index != -1
            || ui.global::<Studio>().get_v_observation_index() != -1 || self.observation_clear_needed
        { self.status_display = Some(evidence_notice(ui)); return; }
        let Some(revision) = scope_revision(v) else { self.status_display = Some(evidence_notice(ui)); return; };
        let current = Edits::read(ui);
        if !self.baseline.as_ref().is_some_and(|base| annotation_time_replaceable(base, &current)) {
            self.status_display = Some(StatusDisplay::local(ui, "local_annotation_draft"));
            return;
        }
        let moment = moment.clone();
        self.moment_choice = Some(MomentChoice { grant:grant.clone(), epoch:self.epoch, revision, moment:moment.clone() });
        let s = ui.global::<Studio>();
        let time = moment.frame_ms.to_string();
        s.set_v_annotation_time(time.as_str().into());
        if let Some(base) = self.baseline.as_mut() { base.annotation_time = time; }
        self.status_display = Some(moment_notice(ui));
    }

    fn annotation_allowed(&self, ui: &DeskWindow, correction: bool) -> bool {
        let edits = Edits::read(ui);
        let (Some(scope), Some(v)) = (self.media_scope(ui), self.view.as_ref()) else { return false; };
        let at = if correction {
            let Some(e) = v.selected_evidence.as_ref() else { return false; };
            let Some(proof) = self.review_evidence.iter().find(|p|
                p.matches(&e.proposal_id, &scope.grant, &edits, v)) else { return false; };
            proof.at_ms
        } else {
            if v.observation_index != -1 { return false; }
            let Some(at) = annotation_ms(&edits.annotation_time) else { return false; };
            at
        };
        self.available_moments(ui).iter().any(|(_, m)|
            m.frame_ms == at && input_in_window(&edits.annotation_input_time, m))
    }

    fn media_scope(&self, ui: &DeskWindow) -> Option<MediaScope> {
        let grant = self.grant.as_ref()?;
        let context = self.context.as_ref()?;
        let (clip, row) = self.view.as_ref()?.selected()?;
        let edits = Edits::read(ui);
        if Context::read(ui).as_ref() != Some(context) || grant.context != *context
            || row.title != grant.clip || row.clip_sha256 != grant.digest
            || clip.path != grant.path || edits.video_path != grant.path || mask_pending(&edits)
            || supported_interval(&edits.clip_start, &edits.clip_end).is_none()
            || milliseconds(&clip.start) != milliseconds(&edits.clip_start)
            || milliseconds(&clip.end) != milliseconds(&edits.clip_end)
        { return None; }
        Some(MediaScope { grant:grant.clone(), epoch:self.epoch, edits })
    }

    fn media_current(&self, ui: &DeskWindow, scope: &MediaScope) -> bool {
        self.media_scope(ui).is_some_and(|now|
            now.epoch == scope.epoch && now.grant == scope.grant && now.edits == scope.edits)
    }

    fn stop_size(&mut self) {
        if self.pending.as_ref().is_some_and(|p| p.action == "read-size") { self.size_cancelled = true; }
        if let Some(run) = self.probe.take() {
            run.probe.cancel();
            self.retiring_probes.push(run.probe);
            self.release(run.scope.grant.context, run.scope.epoch, run.scope.edits, "finish-preview", run.job_id);
        }
        self.size_display = None; self.size_state = 0;
    }

    fn stop_playback(&mut self, ui: &DeskWindow, state: i32) {
        if self.pending.as_ref().is_some_and(|p| p.action == "seek")
            && self.seek.as_ref().is_some_and(|s| s.playback) { self.play_cancelled = true; }
        if let Some(run) = self.play_decode.take() {
            run.decoder.cancel(); self.retiring.push(run.decoder);
            self.release(run.scope.grant.context, run.scope.epoch, run.scope.edits, "finish-preview", run.job.job_id);
        }
        if let Some(run) = self.playback.take() {
            self.release(run.scope.grant.context, run.scope.epoch, run.scope.edits, "finish-preview", run.job.job_id);
        }
        self.play_state = state; self.last_frame = None;
        Self::clear_preview(ui); ui.global::<Studio>().set_v_prediction_current(false);
    }

    fn start_size_reply(&mut self, ui: &DeskWindow, p: &Pending, v: &View) {
        let job = v.extra.get("size_job").cloned()
            .and_then(|raw| serde_json::from_value::<view::SizeJob>(raw).ok());
        let Some(job) = job else { self.revoke_needed = true; self.size_state = 3; return; };
        let scope = self.media_scope(ui).filter(|s| s.epoch == p.epoch
            && s.grant.context == p.context && s.edits == p.edits
            && v.status_code == view::StatusCode::Ready
            && job.game_id == p.context.game && job.clip_id == s.grant.clip
            && job.clip_sha256 == s.grant.digest);
        let Some(scope) = scope.filter(|_| !self.size_cancelled) else {
            self.release(p.context.clone(), p.epoch, p.edits.clone(), "finish-preview", job.job_id);
            self.size_state = if self.size_cancelled { 0 } else { 3 }; return;
        };
        let probe = tools().zip(local_video_path(&scope.grant.path)).zip(digest(&scope.grant.digest))
            .and_then(|((tools, path), hash)| VideoProbe::start(tools, path, hash, Duration::from_secs(300)).ok());
        if let Some(probe) = probe {
            self.probe = Some(SizeRun { probe, scope, job_id:job.job_id }); self.size_state = 1;
        } else {
            self.release(p.context.clone(), p.epoch, p.edits.clone(), "finish-preview", job.job_id); self.size_state = 3;
        }
    }

    fn start_playback_reply(&mut self, ui: &DeskWindow, p: &Pending, job: Job, at: Option<u64>) -> bool {
        let Some(scope) = self.media_scope(ui).filter(|s| s.epoch == p.epoch
            && s.grant.context == p.context && s.edits == p.edits) else { return false; };
        let Some(v) = self.view.as_ref() else { return false; };
        if job.review_budget != 1 || !job.valid(&p.context, &scope.grant, &scope.edits, v) { return false; }
        let Some((start, end)) = supported_interval(&scope.edits.clip_start, &scope.edits.clip_end) else { return false; };
        if at != Some(start) { return false; }
        let (Some(tools), Some(file), Some(hash), Some(buffer)) = (tools(),
            local_video_path(&scope.grant.path), digest(&scope.grant.digest), player::PreviewBuffer::new(start, end))
            else { return false; };
        let rect = |r: [u32; 4]| Rect { x:r[0], y:r[1], w:r[2], h:r[3] };
        let request = DecodeRequest { file, expected_sha256:hash, start_ms:start, end_ms:end,
            rect:rect(job.rect), masks:job.masks.iter().copied().map(rect).collect(),
            previews:true, timeout:Duration::from_secs(300) };
        let Ok(decoder) = VideoDecoder::start(tools, request) else { return false; };
        self.play_decode = Some(PlaybackDecode { decoder, buffer, scope, job });
        self.play_state = 1; Self::clear_preview(ui); true
    }

    fn paint_masked(ui: &DeskWindow, image: &MaskedPreview) -> bool {
        let size = (image.width as usize).checked_mul(image.height as usize).and_then(|n| n.checked_mul(3));
        if image.width == 0 || image.height == 0 || size != Some(image.rgb.len()) { return false; }
        let mut pixels = slint::SharedPixelBuffer::<slint::Rgb8Pixel>::new(image.width, image.height);
        pixels.make_mut_bytes().copy_from_slice(&image.rgb);
        let s = ui.global::<Studio>();
        s.set_v_preview(slint::Image::from_rgb8(pixels)); s.set_v_has_preview(true); true
    }

    fn poll_media(&mut self, ui: &DeskWindow) {
        // Keep the lease until the cancelled probe has joined.
        let mut i = 0;
        while i < self.retiring_probes.len() {
            if self.retiring_probes[i].poll().is_some() { self.retiring_probes.swap_remove(i); }
            else { i += 1; }
        }
        if self.size_display.as_ref().is_some_and(|d| !self.media_current(ui, &d.scope)) {
            self.size_display = None; self.size_state = 0;
        }
        if self.probe.as_ref().is_some_and(|r| !self.media_current(ui, &r.scope)) { self.stop_size(); }
        if let Some(result) = self.probe.as_mut().and_then(|r| r.probe.poll()) {
            let run = self.probe.take().unwrap();
            let current = self.media_current(ui, &run.scope);
            if let Ok(dimensions) = result {
                if current && dimensions.width > 0 && dimensions.height > 0
                    && u64::from(dimensions.width) * u64::from(dimensions.height) <= 8_294_400
                {
                    self.size_display = Some(SizeDisplay { scope:run.scope.clone(), dimensions });
                    self.size_state = 2;
                } else { self.size_state = 3; }
            } else { self.size_state = 3; }
            self.release(run.scope.grant.context, run.scope.epoch, run.scope.edits, "finish-preview", run.job_id);
        }
        let valid = |host: &Self, scope: &MediaScope, job: &Job| {
            host.media_current(ui, scope) && host.view.as_ref().is_some_and(|v|
                job.valid(&scope.grant.context, &scope.grant, &scope.edits, v))
        };
        if self.play_decode.as_ref().is_some_and(|r| !valid(self, &r.scope, &r.job))
            || self.playback.as_ref().is_some_and(|r| !valid(self, &r.scope, &r.job))
        { self.stop_playback(ui, 5); }
        // Bound channel work per tick, including high frame rate sources.
        for _ in 0..16 {
            let event = self.play_decode.as_mut().and_then(|r| r.decoder.poll());
            match event {
                Some(DecoderEvent::Frame(frame)) => {
                    let ok = self.play_decode.as_mut().is_some_and(|r|
                        frame.preview.is_some_and(|image| r.buffer.push(frame.feature.at_ms, image).is_ok()));
                    if !ok { self.stop_playback(ui, 5); break; }
                }
                Some(DecoderEvent::Finished) => {
                    let run = self.play_decode.take().unwrap();
                    match run.buffer.finish(Instant::now()) {
                        Ok(player) if self.media_current(ui, &run.scope) => {
                            self.playback = Some(Playback { player, scope:run.scope, job:run.job, last_frame:None });
                            self.play_state = 2;
                        }
                        _ => {
                            self.release(run.scope.grant.context, run.scope.epoch, run.scope.edits, "finish-preview", run.job.job_id);
                            self.play_state = 5; Self::clear_preview(ui);
                        }
                    }
                    break;
                }
                Some(DecoderEvent::Failed(_)) => {
                    // A terminal event has already joined the decoder. Do not
                    // put it in the retirement queue, where poll would stay empty.
                    if let Some(run) = self.play_decode.take() {
                        self.release(run.scope.grant.context, run.scope.epoch, run.scope.edits, "finish-preview", run.job.job_id);
                    }
                    self.play_state = 5; Self::clear_preview(ui); break;
                }
                None => break,
            }
        }
        let now = Instant::now();
        let mut finished = false;
        let mut bad_image = false;
        if let Some(run) = self.playback.as_mut() {
            let sample = run.player.sample(now);
            finished = sample.finished;
            let s = ui.global::<Studio>();
            s.set_v_position(sample.position);
            s.set_v_time_label(format!("{} ms", sample.at_ms).into());
            if run.last_frame != Some(sample.at_ms) {
                bad_image = !Self::paint_masked(ui, sample.image);
                if !bad_image { run.last_frame = Some(sample.at_ms); }
            }
        }
        if bad_image { self.stop_playback(ui, 5); }
        else if finished {
            self.stop_playback(ui, 4);
            ui.global::<Studio>().set_v_position(1.0);
        }
    }

    fn render_media(&self, ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        let current = self.media_scope(ui);
        let idle = !self.busy() && !self.faulted && !self.revoke_needed && self.review.is_none();
        let dimensions = self.size_display.as_ref().filter(|d| self.media_current(ui, &d.scope))
            .map(|d| (d.dimensions.width as i32, d.dimensions.height as i32)).unwrap_or((0, 0));
        s.set_v_frame_width(dimensions.0); s.set_v_frame_height(dimensions.1);
        s.set_v_size_state(self.size_state);
        s.set_v_can_read_size(idle && current.is_some() && tools().is_some());
        s.set_v_preview_state(self.play_state);
        let playable = current.as_ref().is_some_and(|scope| self.view.as_ref().is_some_and(|v| v.region_authorized)
            && supported_interval(&scope.edits.clip_start, &scope.edits.clip_end).is_some());
        s.set_v_can_play_preview(idle && playable && tools().is_some());
        s.set_v_can_pause_preview(self.play_state == 2 && self.playback.is_some());
        s.set_v_can_resume_preview(self.play_state == 3 && self.playback.is_some());
        s.set_v_can_stop_preview(matches!(self.play_state, 1..=3));
    }

    fn fail_closed(&mut self, ui: &DeskWindow) {
        Self::clear_sync_selection(ui);
        self.recheck_basis = None; ui.global::<Studio>().set_v_can_recheck(false);
        self.clear_cues(ui);
        self.clear_moment(ui); self.published_moments.clear(); self.moment_lang = None;
        View::paint_moments(ui, &[]);
        self.revoke_needed = true;
        self.stop_size(); self.stop_playback(ui, 0);
        self.cancel_batch();
        // A revoked service must not receive cancellation or cleanup retries.
        if let Some(d) = self.decode.take() {
            d.decoder.cancel();
            self.retiring.push(d.decoder);
        }
        self.paused = false; self.releases.clear(); self.review = None;
        self.grant = None; self.bound.clear(); self.view = None; self.last_frame = None;
        self.review_evidence.clear(); self.decoded_evidence.clear(); self.observation_scope = None;
        self.observation_clear_needed = false; self.observation_lang = None; View::clear_evidence(ui);
        self.preview_result = None; self.seek = None; self.needs_enter = false;
        self.faulted = true; self.revoke_needed = true; self.refresh_after_release = None;
        self.clear_analysis_progress(ui);
        View::clear_recovery(ui); View::clear_reference(ui);
        if let Some(base) = &self.baseline { self.dirty = !same_draft(base, &Edits::read(ui)); }
        self.clear_review(ui); Self::clear_preview(ui);
        let s = ui.global::<Studio>();
        s.set_v_verified(false); s.set_v_region_authorized(false); s.set_v_can_predict(false);
        s.set_v_prediction_current(false); s.set_v_can_edit(false); s.set_v_can_analyze(false);
        s.set_v_can_review(false); s.set_v_can_configure(false); s.set_v_can_transfer(false);
        s.set_v_can_relink(false); s.set_v_can_unlink(false); s.set_v_can_clear_cache(false);
        s.set_v_can_delete_original(false);
        if !self.fault_write {
            self.status_display = Some(StatusDisplay::local(ui, "local_access_removed"));
        }
    }

    fn cancel_batch(&mut self) {
        if let Some(work) = self.batch.as_mut() {
            work.cancelled = true;
            work.job.cancel();
        }
    }

    fn begin_batch(&mut self, ui: &DeskWindow) {
        let Some(context) = self.context.clone() else { return; };
        let Some(v) = self.view.as_ref().filter(|v| v.can_edit && !v.busy) else {
            self.status_display = Some(StatusDisplay::local(ui, "local_error")); return;
        };
        let edits = Edits::read(ui);
        let draft = batch_draft(ui);
        let existing: Vec<&str> = v.clips.iter().map(|c| c.path.as_str()).collect();
        let plan = match batch::validate_batch(&draft, &edits.clip_start, &edits.clip_end, &existing) {
            Ok(plan) => plan,
            Err(error) => { self.status_display = batch_notice(ui, error); return; }
        };
        let prior = batch_rows(v);
        let job = match batch::BatchJob::start(plan.clone()) {
            Ok(job) => job,
            Err(error) => { self.status_display = batch_notice(ui, error); return; }
        };
        self.batch = Some(BatchWork { job, plan, context, epoch: self.epoch, edits, draft, prior, cancelled: false });
    }

    fn poll_batch(&mut self, ui: &DeskWindow, worker: &mut Worker, active: Option<&Context>) {
        let result = self.batch.as_mut().and_then(|work| work.job.poll());
        let Some(result) = result else { return; };
        let work = self.batch.take().unwrap();
        let current = !work.cancelled && work.epoch == self.epoch
            && self.context.as_ref() == Some(&work.context) && active == Some(&work.context)
            && work.edits == Edits::read(ui) && work.draft == batch_draft(ui)
            && self.view.as_ref().is_some_and(|v| v.can_edit && !v.busy && batch_rows(v) == work.prior);
        if !current { return; }
        let output = match result {
            Ok(output) if batch_output_matches(&work.plan, &output) => output,
            Ok(_) => { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return; }
            Err(error) => { self.status_display = batch_notice(ui, error); return; }
        };
        if self.busy() || worker.busy() || self.review.is_some() || self.faulted {
            self.status_display = Some(StatusDisplay::local(ui, "local_error")); return;
        }
        let clips: Vec<Value> = output.clips.iter().map(|c|
            json!({"path":c.path, "clip_sha256":c.clip_sha256})).collect();
        if !self.submit(ui, worker, "add-clips", "", json!({"clips":clips}), true, None, None) {
            self.status_display = Some(StatusDisplay::local(ui, "local_error")); return;
        }
        // Submission is the write boundary. Never cancel or submit it again.
        if let Some(p) = self.pending.as_mut() {
            p.batch = Some(BatchCommit { draft: work.draft, output, prior: work.prior });
        }
        self.grant = None; self.bound.clear(); self.last_frame = None;
        Self::clear_preview(ui);
    }

    fn finish_batch(&mut self, ui: &DeskWindow, p: &Pending, v: &View) {
        let Some(commit) = p.batch.as_ref() else { return; };
        if batch_draft(ui) == commit.draft { ui.global::<Studio>().set_v_batch_paths("".into()); }
        // Bind only the exact newly selected rows, never previously stored paths.
        self.grant = None; self.bound.clear();
        let offset = commit.prior.len();
        for (i, clip) in commit.output.clips.iter().enumerate() {
            if let Some(row) = v.storage_items.get(offset + i) {
                self.bound.push(Grant { context: p.context.clone(), clip: row.title.clone(),
                    digest: clip.clip_sha256.clone(), path: row.path.clone() });
            }
        }
        if let Some((clip, row)) = v.selected() {
            if let Some(g) = self.bound.iter().find(|g| g.clip == row.title && g.path == clip.path) {
                let s = ui.global::<Studio>();
                if p.edits.video_path.is_empty() && Edits::read(ui).video_path.is_empty() {
                    s.set_v_video_path(clip.path.as_str().into());
                    if let Some(base) = self.baseline.as_mut().filter(|b| b.video_path.is_empty()) {
                        base.video_path.clone_from(&clip.path);
                    }
                }
                if Edits::read(ui).video_path == clip.path { self.grant = Some(g.clone()); }
            }
        }
    }

    fn render_batch(&self, ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        let draft = batch_draft(ui);
        let count = if draft.len() <= 65_536 && !draft.is_empty() {
            draft.split_terminator('\n').count()
        } else { 0 };
        let checking = self.batch.is_some() || self.pending.as_ref().is_some_and(|p| p.action == "add-clips");
        s.set_v_batch_count(i32::try_from(count).unwrap_or(0));
        s.set_v_batch_checking(checking);
        s.set_v_batch_can_cancel(self.batch.as_ref().is_some_and(|w| !w.cancelled));
        let summary = if count == 0 { "".into() } else {
            let label = crate::messages::tr(ui.global::<Desk>().get_lang(), "paths in the batch", "paths in the batch",
                "個批次路徑", "個批次路徑", "个批次路径");
            format!("{count} {label}").into()
        };
        s.set_v_batch_summary(summary);
    }

    fn uncertain_write(&mut self, ui: &DeskWindow, p: &Pending) {
        Self::clear_sync_selection(ui);
        self.recheck_basis = None; ui.global::<Studio>().set_v_can_recheck(false);
        self.clear_cues(ui);
        self.clear_moment(ui); self.published_moments.clear(); self.moment_lang = None;
        View::paint_moments(ui, &[]);
        self.retire();
        View::clear_reference(ui);
        self.view = None; self.grant = None; self.bound.clear(); self.last_frame = None;
        self.review_evidence.clear(); self.decoded_evidence.clear(); self.observation_scope = None;
        self.observation_clear_needed = false; self.observation_lang = None; View::clear_evidence(ui);
        self.clear_review(ui); Self::clear_preview(ui);
        let s = ui.global::<Studio>();
        self.fault_write = true;
        if p.action == "export" { self.export_uncertain = true; }
        s.set_v_verified(false); s.set_v_region_authorized(false);
        s.set_v_can_edit(false); s.set_v_can_analyze(false); s.set_v_can_review(false);
        s.set_v_can_configure(false); s.set_v_can_transfer(false); s.set_v_can_relink(false);
        let key = if matches!(p.action.as_str(), "add-clip" | "add-clips") { "local_add_unknown" }
            else if p.action == "export" { "local_export_unknown" } else { "local_write_unknown" };
        self.status_display = Some(StatusDisplay::local(ui, key));
    }
    fn storage_details(context: &Context, st: &StorageReview) -> Option<Value> {
        let mut details = json!({"game_id":context.game, "clip_id":st.clip, "path":st.path,
            "index":st.index, "stage":st.stage});
        if let Some(proof) = &st.recovery {
            let map = details.as_object_mut()?;
            map.insert("intent_id".into(), json!(proof.id));
            map.insert("staging_path".into(), json!(proof.staging));
            map.insert("intent_state".into(), json!(proof.state.wire()?));
        }
        Some(details)
    }

    fn storage_challenge(v: &View, context: &Context, action: &str, value: &str,
                         previous: Option<&StorageReview>) -> Option<StorageReview> {
        if v.status_code != view::StatusCode::Confirm { return None; }
        let c = v.extra.get("confirmation")?.as_object()?;
        if c.len() != 3 { return None; }
        let kind = c.get("kind")?.as_str()?;
        let mapped = match kind { "review-delete" => "delete_source", "review-unlink" => "unlink_reference",
            "review-clear-cache" => "clear_cache", "review-recovery" => "recovery", _ => return None };
        let token = c.get("token")?.as_str()?;
        let details = c.get("details")?.as_object()?;
        if !view::hex(token, 32) || details.get("game_id")?.as_str()? != context.game { return None; }
        let index = usize::try_from(details.get("index")?.as_u64()?).ok()?;
        let stage = u8::try_from(details.get("stage")?.as_u64()?).ok()?;
        let row = v.storage_items.get(index)?;
        if usize::try_from(v.storage_index).ok()? != index || !view::storage_identity(row)
            || details.get("clip_id")?.as_str()? != row.title || details.get("path")?.as_str()? != row.path
            || v.extra.get("review_stage")?.as_u64()? != u64::from(stage)
            || v.extra.get("review_kind")?.as_str()? != mapped
            || v.extra.get("review_token")?.as_str()? != token
            || v.extra.get("review_path")?.as_str()? != row.path { return None; }
        let recovery = if kind == "review-recovery" {
            if details.len() != 8 || action != kind || stage != 1 || previous.is_some() { return None; }
            let choice = v.recovery_choice()?;
            let staging = details.get("staging_path")?.as_str()?;
            if value != choice.id || details.get("intent_id")?.as_str()? != choice.id
                || details.get("intent_state")?.as_str()? != choice.state.wire()?
                || !recovery_paths(&row.path, staging) { return None; }
            Some(RecoveryProof { id:choice.id.clone(), state:choice.state, staging:staging.into() })
        } else {
            if details.len() != 5 || !view::storage_known(row) || !v.cleanup_allowed() { return None; }
            match previous {
                None if action == kind && stage == 1 && value == index.to_string() => {},
                Some(old) if action == "confirm-review" && old.kind == "review-delete" && kind == old.kind
                    && old.stage == 1 && stage == 2 && old.token == value && token != old.token
                    && old.index == index && old.clip == row.title && old.path == row.path
                    && old.digest == row.clip_sha256 => {},
                _ => return None,
            }
            None
        };
        let st = StorageReview { kind:kind.into(), clip:row.title.clone(), path:row.path.clone(),
            digest:row.clip_sha256.clone(), index, stage, token:token.into(), recovery,
            area_revision: if kind == "review-clear-cache" { Some(scope_revision(v)?) } else { None } };
        (Self::storage_details(context, &st).as_ref() == Some(&Value::Object(details.clone()))).then_some(st)
    }

    // OpenAI-Codex_CacheViewAO: The service binds the private storage revision to the ticket.
    // The view can additionally prove selection, visual epoch and absence of a new challenge.
    fn cache_ack(p: &Pending, old: &View, fresh: &View) -> bool {
        let Some(st) = p.storage_review.as_ref() else { return false; };
        if p.action != "confirm-review" || !p.write || p.release
            || p.confirmation.as_deref() != Some("review-clear-cache")
            || st.kind != "review-clear-cache" || st.stage != 1 || p.value != st.token
            || !view::hex(&st.token, 32) || old.status_code != view::StatusCode::Confirm
            || old.busy || old.paused || !old.can_clear_cache || !old.stop_jobs.is_empty()
            || !Self::storage_current(old, &p.context, st)
            || fresh.status_code != view::StatusCode::Saved || fresh.busy || fresh.paused
            || !fresh.stop_jobs.is_empty() || ["confirmation", "job", "job_control", "preview_job", "preview_at_ms",
                "size_job", "storage_request", "ingested"].iter().any(|key| fresh.extra.contains_key(*key))
            || fresh.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
            || ["review_kind", "review_token", "review_path", "review_detail"].iter()
                .any(|key| fresh.extra.get(*key).and_then(Value::as_str) != Some(""))
            || old.clip_index != fresh.clip_index || old.storage_index != fresh.storage_index
            || old.clips.len() != fresh.clips.len() || old.storage_items.len() != fresh.storage_items.len()
            || old.masks.len() != fresh.masks.len()
        { return false; }
        if !old.clips.iter().zip(&fresh.clips).all(|(a,b)| a.path == b.path && a.start == b.start && a.end == b.end)
            || !old.storage_items.iter().zip(&fresh.storage_items).all(|(a,b)|
                a.title == b.title && a.path == b.path && a.clip_sha256 == b.clip_sha256)
            || !old.masks.iter().zip(&fresh.masks).all(|(a,b)| a.detail == b.detail)
        { return false; }
        if usize::try_from(old.clip_index).ok() == Some(st.index) && !Self::cache_is_selected(old, st) { return false; }
        let Some(revision) = scope_revision(old) else { return false; };
        if Self::cache_is_selected(old, st) {
            let next = (revision + 1) % 2_147_483_647;
            !fresh.region_authorized && fresh.position == 0.0 && fresh.observation_index == -1 && fresh.selected_evidence.is_none()
                && fresh.moments.is_empty()
                && scope_revision(fresh) == Some(next)
        } else {
            old.region_authorized == fresh.region_authorized && scope_revision(fresh) == Some(revision)
                && old.position == fresh.position && old.region_summary == fresh.region_summary && old.moments == fresh.moments
                && old.observation_index == fresh.observation_index
                && old.selected_evidence.as_ref().map(|e| (&e.proposal_id, &e.clip_id, &e.receipt, e.can_confirm, e.can_correct))
                    == fresh.selected_evidence.as_ref().map(|e| (&e.proposal_id, &e.clip_id, &e.receipt, e.can_confirm, e.can_correct))
        }
    }

    fn cache_is_selected(v: &View, st: &StorageReview) -> bool {
        usize::try_from(v.clip_index).ok() == Some(st.index)
            && v.selected().is_some_and(|(clip, row)| clip.path == st.path && row.title == st.clip
                && row.path == st.path && row.clip_sha256 == st.digest)
    }

    fn cache_grant_matches(g: &Grant, ctx: &Context, st: &StorageReview) -> bool {
        g.context == *ctx && g.clip == st.clip && g.path == st.path && g.digest == st.digest
    }

    fn cache_job_matches(job: &Job, edits: &Edits, ctx: &Context, st: &StorageReview) -> bool {
        job.game_id == ctx.game && job.clip_id == st.clip && job.clip_sha256 == st.digest
            && edits.video_path == st.path
    }

    // Drop only session data owned by this exact source. Keep drafts and source bindings.
    fn forget_cache_records(&mut self, ctx: &Context, st: &StorageReview) {
        self.decoded_evidence.retain(|e| !Self::cache_grant_matches(&e.grant, ctx, st));
        self.review_evidence.retain(|e| !(e.context == *ctx && e.clip == st.clip
            && e.path == st.path && e.digest == st.digest));
        if self.recheck_basis.as_ref().is_some_and(|b| Self::cache_grant_matches(&b.grant, ctx, st)) {
            self.recheck_basis = None;
        }
        if self.cue_session.as_ref().is_some_and(|c| Self::cache_grant_matches(&c.grant, ctx, st)) {
            self.cue_session = None;
        }
        if self.moment_choice.as_ref().is_some_and(|c| Self::cache_grant_matches(&c.grant, ctx, st)) {
            self.moment_choice = None;
        }
        if self.shown_moment.as_ref().is_some_and(|m| Self::cache_grant_matches(&m.evidence.grant, ctx, st)) {
            self.shown_moment = None;
        }
        if self.preview_result.as_ref().is_some_and(|r| r.context == *ctx && Self::cache_job_matches(&r.job, &r.edits, ctx, st)) {
            self.preview_result = None;
        }
        if self.context.as_ref() == Some(ctx)
            && self.last_frame.as_ref().is_some_and(|(j, _, e)| Self::cache_job_matches(j, e, ctx, st)) {
            self.last_frame = None;
        }
        if self.size_display.as_ref().is_some_and(|s| Self::cache_grant_matches(&s.scope.grant, ctx, st)) {
            self.size_display = None; self.size_state = 0;
        }
    }

    fn clear_cache_session(&mut self, ui: &DeskWindow, p: &Pending, old: &View) {
        let Some(st) = p.storage_review.as_ref() else { return; };
        let selected = Self::cache_is_selected(old, st);
        self.forget_cache_records(&p.context, st);
        if !selected { return; }
        // Do not call clear_moment: its projection may be part of an unsaved editor.
        self.seek = None; self.play_state = 0; self.size_state = 0;
        self.published_cues.clear(); self.published_moments.clear(); self.moment_lang = None;
        self.clear_sync_frame(ui); View::paint_moments(ui, &[]); View::clear_evidence(ui);
        self.observation_scope = None; self.observation_lang = None; self.observation_clear_needed = false;
        self.prediction_supported = None; self.progress_display = None; self.progress_presented = false;
        let s = ui.global::<Studio>();
        s.set_v_can_recheck(false); s.set_v_prediction_current(false);
        s.set_v_prediction_status("".into()); s.set_v_prediction_label("".into()); s.set_v_prediction_support("".into());
        s.set_v_progress(0.0); s.set_v_progress_label("".into());
        Self::clear_preview(ui);
    }

    fn write_ack(p: &Pending, v: &View) -> bool {
        if p.action == "correct-sync" { return sync_correction_ack(p, v); }
        if p.action == "save-sync" { return sync_add_ack(p, v); }
        if matches!(p.action.as_str(), "confirm-observation" | "reject-observation" | "correct-observation") {
            return observation_reply(p, v);
        }
        if p.action == "add-clips" {
            return p.batch.as_ref().is_some_and(|c| batch_ack(c, v));
        }
        if let Some(old) = &p.storage_review {
            if old.kind == "review-recovery" {
                let row = v.storage_items.get(old.index);
                return old.stage == 1 && old.recovery.is_some() && v.status_code == view::StatusCode::Saved
                    && v.extra.get("confirmation").is_none()
                    && v.extra.get("review_stage").and_then(Value::as_u64) == Some(0)
                    && v.storage_index == i32::try_from(old.index).unwrap_or(-1)
                    && row.is_some_and(|r| r.title == old.clip && r.path == old.path && r.clip_sha256 == old.digest)
                    && v.cleanup_allowed();
            }
            if old.kind == "review-delete" && old.stage == 1 {
                return v.status_code == view::StatusCode::Confirm
                    && Self::storage_challenge(v, &p.context, &p.action, &p.value, Some(old)).is_some();
            }
            if v.extra.get("confirmation").is_some() || v.extra.get("review_stage").and_then(Value::as_u64) != Some(0) {
                return false;
            }
        }
        if p.action == "export" { return export_ack(v, p.lang); }
        if p.action == "ingest" {
            let Some(budget) = p.job.as_ref().map(|j| j.review_budget as u64) else { return false; };
            let counts = v.extra.get("analysis_counts");
            let processed = counts.and_then(|c| c.get("processed")).and_then(Value::as_u64);
            let retained = counts.and_then(|c| c.get("retained")).and_then(Value::as_u64);
            let added = v.extra.get("ingested").and_then(Value::as_u64);
            return v.status_code == view::StatusCode::Analyzed
                && counts.is_some_and(|c| c.as_object().is_some_and(|o| o.len() == 2))
                && processed.zip(retained).zip(added).is_some_and(|((n, k), a)|
                    n > 0 && n <= 18_000 && k == n.min(budget) && a <= k);
        }
        v.status_code == view::StatusCode::Saved
    }
    fn mark_committed(&mut self, p: &Pending) {
        if p.storage_review.is_some() { return; }
        let Some(base) = self.baseline.as_mut() else { return; };
        let e = &p.edits;
        match p.action.as_str() {
            "add-clips" => {
                base.clip_start.clone_from(&e.clip_start); base.clip_end.clone_from(&e.clip_end);
            }
            "add-clip" => {
                base.video_path.clone_from(&e.video_path);
                base.clip_start.clone_from(&e.clip_start); base.clip_end.clone_from(&e.clip_end);
            }
            "add-mask" => {
                base.mask_left.clear(); base.mask_top.clear(); base.mask_right.clear(); base.mask_bottom.clear();
            }
            "save-annotation" | "correct-observation" => {
                base.annotation_time.clone_from(&e.annotation_time);
                base.annotation_input_time.clone_from(&e.annotation_input_time);
                if p.action == "save-annotation" {
                    base.annotation_label.clone_from(&e.annotation_label);
                    base.annotation_value.clone_from(&e.annotation_value);
                }
            }
            "save-configuration" => {
                base.configuration_name.clone_from(&e.configuration_name);
                base.configuration_value.clone_from(&e.configuration_value);
            }
            "save-sync" | "correct-sync" => {
                base.sync_source_clip.clone_from(&e.sync_source_clip); base.sync_target_clip.clone_from(&e.sync_target_clip);
                base.sync_source_time.clone_from(&e.sync_source_time); base.sync_target_time.clone_from(&e.sync_target_time);
            }
            "relink" | "export" => base.transfer_path.clone_from(&e.transfer_path),
            "confirm-review" if p.confirmation.as_deref() == Some("review-area") => {
                base.video_path.clone_from(&e.video_path); base.clip_start.clone_from(&e.clip_start);
                base.clip_end.clone_from(&e.clip_end); base.region_left.clone_from(&e.region_left);
                base.region_top.clone_from(&e.region_top); base.region_right.clone_from(&e.region_right);
                base.region_bottom.clone_from(&e.region_bottom);
            }
            "confirm-review" => base.transfer_path.clone_from(&e.transfer_path),
            _ => {}
        }
    }
    // Apply only to a verified acknowledgement. Newer edits remain in the form.
    fn finish_annotation_reply(&mut self, ui: &DeskWindow, p: &Pending) {
        if matches!(p.action.as_str(), "save-annotation" | "correct-observation") {
            let current = Edits::read(ui);
            if current.annotation_time == p.edits.annotation_time
                && current.annotation_input_time == p.edits.annotation_input_time
            {
                self.moment_choice = None;
                let s = ui.global::<Studio>();
                s.set_v_annotation_time("".into()); s.set_v_annotation_input_time("".into());
                if let Some(base) = self.baseline.as_mut() {
                    base.annotation_time.clear(); base.annotation_input_time.clear();
                }
            }
        } else if matches!(p.action.as_str(), "confirm-observation" | "reject-observation") && p.observation.is_some() {
            self.clear_annotation_projection(ui, &p.edits.annotation_time);
        }
    }

    fn finish_mask(&mut self, ui: &DeskWindow, p: &Pending) {
        if p.action != "add-mask" { return; }
        let current = Edits::read(ui);
        let e = &p.edits;
        if current.mask_left == e.mask_left && current.mask_top == e.mask_top
            && current.mask_right == e.mask_right && current.mask_bottom == e.mask_bottom {
            let s = ui.global::<Studio>();
            s.set_v_mask_left("".into()); s.set_v_mask_top("".into());
            s.set_v_mask_right("".into()); s.set_v_mask_bottom("".into());
        }
    }

    fn release(&mut self, context: Context, epoch: u64, edits: Edits, action: &'static str, value: String) {
        if self.revoke_needed || self.faulted { return; }
        if matches!(action, "cancel-job" | "finish-preview") && !view::hex(&value, 32) {
            self.revoke_needed = true; return;
        }
        if self.releases.iter().any(|r| r.context == context && r.action == action && r.value == value) { return; }
        if self.releases.len() >= 4 { self.revoke_needed = true; return; }
        self.releases.push_back(Release { context, epoch, edits, action, value });
    }
    fn retire(&mut self) {
        if let Some(d) = self.decode.take() {
            d.decoder.cancel();
            let action = if d.sampler.is_some() { "cancel-job" } else { "finish-preview" };
            let value = d.job.as_ref().map(|j| j.job_id.clone()).unwrap_or_default();
            self.release(d.context, d.epoch, d.edits, action, value);
            // poll joins only after the decoder thread and its children have exited.
            self.retiring.push(d.decoder);
        }
        self.paused = false;
    }
    fn clear_preview(ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        s.set_v_has_preview(false);
        s.set_v_preview(slint::Image::default());
    }
    fn clear_review(&mut self, ui: &DeskWindow) {
        self.review = None;
        let s = ui.global::<Studio>();
        s.set_v_review_stage(0); s.set_v_review_kind("".into()); s.set_v_review_token("".into());
        s.set_v_review_path("".into()); s.set_v_review_detail("".into());
        s.set_v_review_response(s.get_v_review_response().wrapping_add(1));
    }
    fn invalidate_pending_review(&mut self) {
        if let Some(p) = self.pending.as_ref().filter(|p| review_request(p)) {
            self.invalid_review_id = Some(p.id);
        }
    }

    fn invalidate_pending_prediction(&mut self) {
        if let Some(p) = self.pending.as_ref().filter(|p| p.action == "predict" && !p.write) {
            self.invalid_prediction_id = Some(p.id);
        }
    }

    /// Drop only review authority. Submitted writes and active decoding continue.
    fn clear_analysis_progress(&mut self, ui: &DeskWindow) {
        if !self.progress_presented { return; }
        let s = ui.global::<Studio>();
        s.set_v_progress(0.0);
        let label = if self.context == Context::read(ui) {
            let lang = ui.global::<Desk>().get_lang();
            self.progress_display.as_mut().and_then(|d| {
                let text = d.render(lang)?;
                d.shown = text.clone();
                Some(text)
            }).unwrap_or_else(|| self.view.as_ref().map_or_else(String::new, |v| v.progress_label.clone()))
        } else { String::new() };
        s.set_v_progress_label(label.as_str().into());
        self.progress_presented = false;
    }

    fn progress_binding_current(&self, ui: &DeskWindow) -> bool {
        if self.faulted || self.revoke_needed { return false; }
        let check = || -> Option<()> {
            let d = self.decode.as_ref()?;
            let binding = d.progress_binding.as_ref()?;
            let media = self.media_scope(ui)?;
            let v = self.view.as_ref()?;
            let job = d.job.as_ref()?;
            let scope = d.cue_scope?;
            let revision = scope_revision(v)?;
            (d.sampler.is_some() && d.epoch == self.epoch && d.context == media.grant.context
                && d.edits == media.edits && progress_binding_matches(binding, &media.grant, scope, revision, Instant::now())
                && job.valid(&d.context, &media.grant, &d.edits, v)).then_some(())
        };
        check().is_some()
    }

    fn render_analysis_progress(&mut self, ui: &DeskWindow) {
        // A changed scope permanently discards this presentation binding.
        let current = self.progress_binding_current(ui);
        if !current { if let Some(d) = self.decode.as_mut() { d.progress_binding = None; } }
        // An unavailable native window backend fails closed.
        let focused = ui.window().with_winit_window(|w| w.has_focus()).unwrap_or(false);
        let progress = if current && focused { self.decode.as_ref().and_then(|d| d.progress.as_ref()) } else { None };
        let Some(progress) = progress else { self.clear_analysis_progress(ui); return; };
        let lang = ui.global::<Desk>().get_lang();
        let (fraction, label) = match progress.percent() {
            Some(percent) => {
                let caption = crate::messages::tr(lang, "Read position", "Read position",
                    "已讀取位置", "已讀取位置", "已读取位置");
                (percent as f32 / 100.0, format!("{caption} {percent}%"))
            }
            None => (0.0, crate::messages::tr(lang, "Waiting for validated frames",
                "Waiting for validated frames", "等待已驗證影格", "等待已驗證影格", "等待已验证帧").to_string()),
        };
        let s = ui.global::<Studio>();
        if s.get_v_progress() != fraction { s.set_v_progress(fraction); }
        if s.get_v_progress_label().to_string() != label { s.set_v_progress_label(label.into()); }
        self.progress_presented = true;
    }

    pub(super) fn focus_lost(&mut self, ui: &DeskWindow) {
        self.annotation_exists_draft = None;
        Self::clear_sync_selection(ui);
        // OpenAI-Codex_RecheckHostAH: Invalidate every in-flight reread on blur.
        self.invalidate_recheck_serial();
        ui.global::<Studio>().set_v_can_recheck(false);
        if self.decode.as_ref().is_some_and(|d| d.recheck.is_some()) { self.retire(); }
        // Keep only numeric progress on the live decoder. All visual authority is cleared below.
        self.clear_analysis_progress(ui);
        if !self.progress_binding_current(ui) {
            if let Some(d) = self.decode.as_mut() { d.progress_binding = None; }
        }
        self.clear_visual_cues(ui);
        self.decoded_evidence.clear(); self.review_evidence.clear();
        self.clear_shown_moment(ui);
        self.last_frame = None; self.preview_result = None;
        Self::clear_preview(ui);
        let s = ui.global::<Studio>();
        s.set_v_prediction_current(false); s.set_v_prediction_status("".into());
        s.set_v_prediction_label("".into()); s.set_v_prediction_support("".into());
        self.prediction_supported = None;
        self.invalidate_pending_prediction();
        if let Some(seek) = self.seek.as_mut() { seek.cancelled = true; }
        if self.decode.as_ref().is_some_and(|d| d.sampler.is_none()) { self.retire(); }
        self.clear_moment(ui);
        self.invalidate_observation(ui);
        self.cancel_batch();
        if self.pending.as_ref().is_some_and(|p| p.reference.is_some()) { self.revoke_needed = true; }
        if self.size_state == 1 { self.stop_size(); }
        if matches!(self.play_state, 1..=3) { self.stop_playback(ui, 0); }
        self.invalidate_pending_review();
        if let Some(r) = self.review.take() {
            self.release(r.context, r.epoch, r.edits, "cancel-review", r.token);
        }
        self.clear_review(ui);
    }

    fn late_review(p: &Pending, v: &View) -> LateReview {
        // OpenAI-Codex_CacheViewAO: A late cache receipt must never clear a newer session.
        if p.storage_review.as_ref().is_some_and(|r| r.kind == "review-clear-cache") { return LateReview::Invalid; }
        if p.write && !Self::write_ack(p, v) { return LateReview::Invalid; }
        if let Some(c) = v.extra.get("confirmation") {
            let expected = p.confirmation.as_deref().unwrap_or(p.action.as_str());
            if v.status_code == view::StatusCode::Confirm
                && c.get("kind").and_then(Value::as_str) == Some(expected)
                && c.get("token").and_then(Value::as_str).is_some_and(|t| view::hex(t, 32)) {
                return LateReview::Cancel;
            }
            return LateReview::Invalid;
        }
        if p.write && v.status_code == view::StatusCode::Saved { LateReview::Committed }
        else { LateReview::Invalid }
    }

    pub(super) fn reset(&mut self, ui: &DeskWindow) {
        Self::clear_sync_selection(ui);
        self.recheck_basis = None; ui.global::<Studio>().set_v_can_recheck(false);
        self.clear_cues(ui);
        self.clear_moment(ui); self.published_moments.clear(); self.moment_lang = None;
        View::paint_moments(ui, &[]);
        View::clear_recovery(ui); View::clear_reference(ui);
        self.epoch = self.epoch.wrapping_add(1);
        if self.pending.as_ref().is_some_and(|p| p.reference.is_some()) { self.revoke_needed = true; }
        self.refresh_after_release = None;
        self.stop_size(); self.stop_playback(ui, 0);
        if let Some(r) = self.review.take() { self.release(r.context, r.epoch, r.edits, "cancel-review", r.token); }
        self.cancel_batch();
        self.retire();
        if !self.faulted && !self.revoke_needed {
            if let Some(ctx) = self.context.clone() {
                self.release(ctx, self.epoch, Edits::read(ui), "leave", String::new());
            }
        }
        self.context = None; self.grant = None; self.bound.clear(); self.view = None; self.baseline = None;
        self.review_evidence.clear(); self.decoded_evidence.clear(); self.observation_scope = None;
        self.observation_clear_needed = false; self.observation_lang = None; View::clear_evidence(ui);
        self.seek = None; self.dirty = false; self.preview_result = None;
        self.last_frame = None; self.links = [None, None, None];
        self.status_display = None; self.progress_display = None; self.trust_path = None; self.needs_enter = false;
        self.clear_review(ui); Self::clear_preview(ui);
        let s = ui.global::<Studio>();
        s.set_v_batch_count(0); s.set_v_batch_summary("".into());
        s.set_v_batch_checking(false); s.set_v_batch_can_cancel(false);
        s.set_v_verified(false); s.set_v_game_selected(false); s.set_v_region_authorized(false);
        s.set_v_trust_import(false); s.set_v_can_predict(false); s.set_v_prediction_current(false);
        s.set_v_can_compose(false); s.set_v_binding_index(-1); s.set_v_object_index(-1); s.set_v_card_index(-1);
        s.set_v_binding_label("".into()); s.set_v_object_label("".into()); s.set_v_card_label("".into());
        s.set_v_can_analyze(false); s.set_v_can_pause(false); s.set_v_can_resume(false); s.set_v_can_cancel(false);
        s.set_v_can_edit(false); s.set_v_can_review(false); s.set_v_can_transfer(false);
        s.set_v_can_configure(false); s.set_v_can_relink(false);
        s.set_v_clips(slint::ModelRc::default()); s.set_v_masks(slint::ModelRc::default());
        s.set_v_observations(slint::ModelRc::default()); s.set_v_configurations(slint::ModelRc::default());
        s.set_v_catalog(slint::ModelRc::default()); s.set_v_sync_maps(slint::ModelRc::default());
        s.set_v_storage_items(slint::ModelRc::default());
        self.clear_analysis_progress(ui);
        Edits::clear(ui);
        self.render_media(ui);
        // An already submitted write remains pending until its reply is drained.
    }

    fn submit(&mut self, ui: &DeskWindow, worker: &mut Worker, action: &str, value: &str,
              payload: Value, write: bool, fingerprint: Option<(Purpose, String, String, String)>,
              job: Option<Job>) -> bool {
        let Some(context) = self.context.clone() else { return false; };
        if self.faulted || self.revoke_needed || Context::read(ui).as_ref() != Some(&context) || self.pending.is_some() || worker.busy() { return false; }
        if self.view.as_ref().is_some_and(|v| v.mapping_read_only() && !v.mapping_action(action, value)) { return false; }
        let anchor = if action == "analyze" {
            let Some(anchor) = trace_anchor(value) else { return false; };
            anchor
        } else { 4 };
        let edits = Edits::read(ui);
        let mut wire = edits.clone();
        if matches!(action, "save-annotation" | "save-configuration") {
            let links = self.link_values();
            let text = links.to_string();
            if action == "save-annotation" { wire.annotation_value = text; }
            else { wire.configuration_value = text; }
        }
        if matches!(action, "select-observation" | "clear-observation" | "confirm-observation" | "reject-observation" | "correct-observation") {
            // Confirmation and rejection never consume the annotation editor.
            wire.annotation_time.clear(); wire.annotation_label.clear(); wire.annotation_value.clear();
            if action != "correct-observation" { wire.annotation_input_time.clear(); }
            if action == "correct-observation" { wire.annotation_value = self.link_values().to_string(); }
        }
        let Ok(mut wire) = serde_json::to_value(wire) else { return false; };
        // Batch requests contain only explicitly selected paths in the payload.
        if action == "add-clips" {
            if let Some(fields) = wire.as_object_mut() { fields.remove("video_path"); }
        }
        let is_recheck = action == "analyze" && payload == json!({"review_only":true});
        // The trace anchor is consumed locally; the existing worker contract stays empty.
        let wire_value = if action == "analyze" { "" } else { value };
        let params = json!({"action":action, "value":wire_value, "edits":wire,
            "language":view::language(ui), "game_id":context.game, "payload":payload});
        let Ok(id) = worker.submit("workspace_video", params) else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return false; };
        if action != "select-observation" { self.annotation_exists_draft = None; }
        let cache_review = action == "confirm-review" && self.review.as_ref().is_some_and(|r| r.kind == "review-clear-cache");
        if !cache_review && ((write && action != "ingest") || matches!(action, "select-clip" | "review-area" | "leave" | "reload" | "merge")
            || (action == "analyze" && !is_recheck)) {
            self.recheck_basis = None; ui.global::<Studio>().set_v_can_recheck(false);
        }
        self.pending = Some(Pending { id, context, epoch:self.epoch, action:action.into(),
            value:value.into(), edits, write, fingerprint, job, confirmation:None, storage_review:None, release:false, batch:None, observation:None, lang:ui.global::<Desk>().get_lang(), ingest_times:vec![], ingest_metrics:vec![], reference:None, cue_scope:None, ingest_cues:vec![], ingest_patches:vec![], ingest_traces:vec![], ingest_first_ms:None, trace_anchor:4, recheck:None, ingest_wire:None, visual_focus:None,
            sync_before: if action == "save-sync" { self.view.as_ref().and_then(|v| v.sync_projection.clone().or_else(|| v.sync_maps.is_empty().then(Vec::new))) } else if action == "correct-sync" { self.view.as_ref().and_then(|v| v.sync_projection.clone()) } else { None } });
        if let Some(p) = self.pending.as_mut() { p.trace_anchor = anchor; }
        // Capture focus at submission, never at reply time.
        if matches!(action, "analyze" | "seek" | "select-clip")
            && self.visual_current(ui, Some(self.recheck_serial)) {
            if let Some(p) = self.pending.as_mut() { p.visual_focus = Some(self.recheck_serial); }
        }
        true
    }

    fn link_values(&self) -> Value {
        let id = |i: usize| self.links[i].as_ref().map(|(id, _, _)| id.as_str());
        json!({"binding_id":id(0), "object_id":id(1), "card_id":id(2)})
    }
    fn render_links(&self, ui: &DeskWindow) {
        let s = ui.global::<Studio>();
        for (i, link) in self.links.iter().enumerate() {
            let index = link.as_ref().and_then(|(_, _, n)| i32::try_from(*n).ok()).unwrap_or(-1);
            let label = link.as_ref().map_or("", |(_, label, _)| label.as_str());
            match i {
                0 => { s.set_v_binding_index(index); s.set_v_binding_label(label.into()); }
                1 => { s.set_v_object_index(index); s.set_v_object_label(label.into()); }
                _ => { s.set_v_card_index(index); s.set_v_card_label(label.into()); }
            }
        }
        s.set_v_can_compose(self.links.iter().any(Option::is_some));
    }
    fn select_link(&mut self, ui: &DeskWindow, action: &str, value: &str) {
        let (slot, kind) = match action {
            "select-binding" => (0, "binding_id"), "select-object" => (1, "object_id"), _ => (2, "card_id"),
        };
        let row = value.parse::<usize>().ok().and_then(|i| self.view.as_ref()?.catalog.get(i).map(|r| (i,r)));
        if let Some((i, row)) = row {
            if row.status == kind && valid_link_id(kind, &row.detail) {
                self.links[slot] = Some((row.detail.clone(), row.title.clone(), i));
                self.render_links(ui); return;
            }
        }
        self.status_display = Some(StatusDisplay::local(ui, "local_error"));
    }
    fn reconcile_links(&mut self, ui: &DeskWindow, v: &View) {
        // A search may hide a selected ID. Keep the explicit selection and its label.
        for (slot, link) in self.links.iter_mut().enumerate() {
            if let Some((id, label, index)) = link {
                let kind = ["binding_id", "object_id", "card_id"][slot];
                if let Some((i, row)) = v.catalog.iter().enumerate().find(|(_, r)| r.status == kind && r.detail == *id) {
                    *index = i; *label = row.title.clone();
                } else { *index = usize::MAX; }
            }
        }
        self.render_links(ui);
    }
    fn restore_links(&mut self, ui: &DeskWindow, v: &View) {
        // Match service-selected IDs to the current catalog, never to display text.
        let mut links = [None, None, None];
        for (slot, (key, kind)) in [("selected_binding_id","binding_id"),
            ("selected_object_id","object_id"), ("selected_card_id","card_id")].iter().enumerate() {
            let id = v.extra.get(*key).and_then(Value::as_str).unwrap_or("");
            if id.is_empty() { continue; }
            let Some((i, row)) = v.catalog.iter().enumerate().find(|(_,r)| r.status == *kind && r.detail == id) else {
                self.links = [None, None, None]; self.render_links(ui); self.status_display = Some(StatusDisplay::local(ui, "local_error")); return;
            };
            if !valid_link_id(kind, id) { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return; }
            links[slot] = Some((id.into(), row.title.clone(), i));
        }
        self.links = links;
        self.render_links(ui);
    }
    fn reference_current(&self, ui: &DeskWindow, target: &ReferenceTarget) -> bool {
        !self.faulted && !self.revoke_needed && self.review.is_none()
            && self.context.as_ref() == Context::read(ui).as_ref()
            && ui.global::<Studio>().get_v_storage_index() == target.index
            && self.view.as_ref().and_then(reference_target).as_ref() == Some(target)
            && self.bound.iter().any(|g| Some(&g.context) == self.context.as_ref()
                && g.clip == target.clip && g.path == target.path && g.digest == target.digest)
    }

    fn begin_reference(&mut self, ui: &DeskWindow, worker: &mut Worker) -> bool {
        let Some(target) = self.view.as_ref().and_then(reference_target)
            .filter(|t| self.reference_current(ui, t)) else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return false; };
        let edits = Edits::read(ui);
        // This is lexical validation only. The service resolves the registered
        // digest and verifies the file after checking the live metadata.
        let Some(payload) = reference_payload(&edits) else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return false; };
        if !self.submit(ui, worker, "check-reference", "", payload, false, None, None) { return false; }
        if let Some(p) = self.pending.as_mut() { p.reference = Some(target); }
        true
    }
    fn begin_fingerprint(&mut self, ui: &DeskWindow, purpose: Purpose) -> bool {
        let Some(context) = self.context.clone() else { return false; };
        let edits = Edits::read(ui);
        if purpose == Purpose::Add && supported_interval(&edits.clip_start, &edits.clip_end).is_none() {
            self.status_display = Some(interval_error(ui)); return false;
        }
        let (path, clip) = match purpose {
            Purpose::Add => (edits.video_path.clone(), None),
            Purpose::Relink => {
                let Some(v) = self.view.as_ref() else { return false; };
                let Some(i) = usize::try_from(v.storage_index).ok() else { return false; };
                let Some(row) = v.storage_items.get(i) else { return false; };
                (edits.transfer_path.clone(), Some((row.title.clone(), row.clip_sha256.clone())))
            }
        };
        let Some(file) = local_video_path(&path) else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return false; };
        let Ok(handle) = thread::Builder::new().name("video-fingerprint".into()).spawn(move ||
            video_decoder::fingerprint_source(&file, Duration::from_secs(20))) else {
                self.status_display = Some(StatusDisplay::local(ui, "local_error")); return false;
            };
        self.fingerprint = Some(Fingerprint { thread:handle, context, epoch:self.epoch, edits,
            purpose, path, clip });
        true
    }

    fn start_decode(&mut self, ui: &DeskWindow, job: Job, preview: Option<u64>, exact: bool, visual_focus: Option<u64>, trace_anchor: u8) -> bool {
        if trace_anchor > 8 || (preview.is_some() && trace_anchor != 4) { return false; }
        let visual_focus = visual_focus.filter(|_| self.visual_current(ui, visual_focus));
        if (exact && preview.is_none()) || (preview.is_some() && visual_focus.is_none()) { return false; }
        let Some(context) = self.context.clone() else { return false; };
        let (Some(grant), Some(v)) = (self.grant.as_ref(), self.view.as_ref()) else { return false; };
        let grant = (*grant).clone();
        let edits = Edits::read(ui);
        if !job.valid(&context, &grant, &edits, v) { return false; }
        let revision = scope_revision(v);
        let (Some(tools), Some(file), Some(expected)) =
            (tools(), local_video_path(&grant.path), digest(&grant.digest)) else { return false; };
        let Some((start, end)) = supported_interval(&edits.clip_start, &edits.clip_end) else { return false; };
        let (from, to) = if let Some(from) = preview {
            if from < start || from >= end { return false; }
            // Exact moment review ends immediately after the selected millisecond.
            (from, from.saturating_add(if exact { 1 } else { 1000 }).min(end))
        } else { (start, end) };
        let rect = |r: [u32; 4]| Rect { x:r[0], y:r[1], w:r[2], h:r[3] };
        let sampler = if preview.is_none() { reduce::ReviewSampler::new(from, to, job.review_budget) } else { None };
        if preview.is_none() && sampler.is_none() { return false; }
        let request = DecodeRequest { file, expected_sha256:expected, start_ms:from, end_ms:to,
            rect:rect(job.rect), masks:job.masks.iter().copied().map(rect).collect(),
            previews:preview.is_some(), timeout:Duration::from_secs(if preview.is_some() { 30 } else { 300 }) };
        let cue_scope = if preview.is_none() {
            let Some(_) = revision else { return false; };
            self.clear_cues(ui);
            let Some(serial) = self.cue_serial.checked_add(1) else { return false; };
            self.cue_serial = serial;
            // Both nonzero epochs are unique to this analysis and its verified grant.
            Some(RegionScope { session:serial, authorization:serial })
        } else { None };
        let progress_deadline = Instant::now() + Duration::from_secs(300);
        let decoder = match cue_scope {
            Some(scope) => VideoDecoder::start_scoped_at(tools, request, scope, trace_anchor),
            None => VideoDecoder::start_preview(tools, request, start),
        };
        let Ok(decoder) = decoder else { return false; };
        if let (Some(scope), Some(revision), Some(_)) = (cue_scope, revision, visual_focus) {
            self.cue_session = Some(CueSession { scope, context:context.clone(), epoch:self.epoch,
                grant:grant.clone(), job:job.clone(), revision, trace_anchor });
        }
        self.decode = Some(Decode { moment_preview:None, decoder, context, epoch:self.epoch, edits, job:Some(job),
            sampler, preview:None, feature:None, cue_scope, first_frame_ms:None, trace_anchor,
            progress: if preview.is_none() { AnalysisProgress::new(start, end) } else { None },
            progress_binding: cue_scope.zip(revision).filter(|_| visual_focus.is_some()).map(|(scope, revision)|
                ProgressBinding { grant, scope, revision, deadline:progress_deadline }), recheck:None, visual_focus });
        Self::clear_preview(ui);
        true
    }

    fn start_preview(&mut self, ui: &DeskWindow, job: Job, position: f64, at: Option<u64>, exact: bool, visual_focus: Option<u64>) -> bool {
        let (Some(start), Some(end), Some(at)) = (milliseconds(&Edits::read(ui).clip_start),
            milliseconds(&Edits::read(ui).clip_end), at) else { return false; };
        if start >= end || !position.is_finite() || !(0.0..=1.0).contains(&position) { return false; }
        let expected = start.saturating_add((position * (end - start) as f64) as u64).min(end - 1);
        job.review_budget == 1 && at == expected && self.start_decode(ui, job, Some(at), exact, visual_focus, 4)
    }

    fn send_release(&mut self, ui: &DeskWindow, worker: &mut Worker) {
        if self.revoke_needed || self.faulted || self.pending.is_some() || self.decode.is_some()
            || self.probe.is_some() || !self.retiring_probes.is_empty() || self.play_decode.is_some()
            || !self.retiring.is_empty() || worker.busy() { return; }
        let Some(r) = self.releases.front() else { return; };
        let d = ui.global::<Desk>();
        if d.get_workspace_path().to_string() != r.context.root || d.get_root_index() != r.context.index {
            // The old repository can no longer be addressed safely.
            self.revoke_needed = true; return;
        }
        let params = json!({"action":r.action, "value":r.value, "edits":r.edits,
            "language":view::language(ui), "game_id":r.context.game, "payload":{}});
        match worker.submit("workspace_video", params) {
            Ok(id) => {
                let r = self.releases.pop_front().unwrap();
                self.pending = Some(Pending { id, context:r.context, epoch:r.epoch, action:r.action.into(),
                    value:r.value, edits:r.edits, write:false, fingerprint:None, job:None,
                    confirmation:None, storage_review:None, release:true, batch:None, observation:None, lang:ui.global::<Desk>().get_lang(), ingest_times:vec![], ingest_metrics:vec![], reference:None, cue_scope:None, ingest_cues:vec![], ingest_patches:vec![], ingest_traces:vec![], ingest_first_ms:None, trace_anchor:4, recheck:None, ingest_wire:None, visual_focus:None, sync_before:None });
            }
            Err(_) => { self.revoke_needed = true; }
        }
    }

    fn release_ok(v: &View) -> bool {
        v.extra.get("confirmation").is_none() && v.stop_jobs.is_empty()
            && matches!(v.status_code, view::StatusCode::Ready | view::StatusCode::Cancelled)
    }

    fn stop_matches(job: &view::StopJob, id: &str, analysis: bool) -> bool {
        job.job_id == id && job.kind == if analysis { view::StopKind::Analysis } else { view::StopKind::Preview }
    }

    fn observe_stops(&mut self, v: &View) {
        // Only a locally owned job can be joined and acknowledged. Unknown jobs
        // require revocation of the engine; no new work is issued.
        for stop in &v.stop_jobs {
            let active = self.decode.as_ref().and_then(|d| d.job.as_ref().map(|j|
                Self::stop_matches(stop, &j.job_id, d.sampler.is_some()))).unwrap_or(false);
            let queued = self.releases.iter().any(|r|
                matches!(r.action, "cancel-job" | "finish-preview")
                    && Self::stop_matches(stop, &r.value, r.action == "cancel-job"));
            if active { self.retire(); }
            else if !queued { self.revoke_needed = true; }
        }
    }

    fn show_preview(&mut self, ui: &DeskWindow) {
        let Some(r) = self.preview_result.take() else { return; };
        if r.moment.as_ref().is_some_and(|p|
            r.feature.at_ms != p.moment.frame_ms || !self.moment_preview_current(ui, p)) {
            self.status_display = Some(retained_moment_notice(ui)); return;
        }
        if !self.visual_current(ui, r.visual_focus)
            || self.context.as_ref() != Some(&r.context) || Context::read(ui).as_ref() != Some(&r.context)
            || self.epoch != r.epoch || Edits::read(ui) != r.edits
            || !self.media_scope(ui).zip(self.view.as_ref()).is_some_and(|(m, v)|
                r.job.valid(&r.context, &m.grant, &r.edits, v)) { return; }
        let size = (r.image.width as usize).checked_mul(r.image.height as usize).and_then(|n| n.checked_mul(3));
        if size != Some(r.image.rgb.len()) || r.image.width == 0 || r.image.height == 0 { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return; }
        let mut pixels = slint::SharedPixelBuffer::<slint::Rgb8Pixel>::new(r.image.width, r.image.height);
        pixels.make_mut_bytes().copy_from_slice(&r.image.rgb);
        let s = ui.global::<Studio>();
        s.set_v_preview(slint::Image::from_rgb8(pixels)); s.set_v_has_preview(true);
        if r.moment.is_some() { s.set_v_time_label(format!("{} ms", r.feature.at_ms).into()); }
        self.shown_moment = r.moment;
        self.last_frame = Some((r.job, r.feature, r.edits));
    }

    pub(super) fn handle(&mut self, ui: &DeskWindow, worker: &mut Worker, op: &str, value: &str) -> bool {
        let Some(action) = op.strip_prefix("video-") else { return false; };
        let current = Context::read(ui);
        if action == "refresh" && current != self.context && !self.revoke_needed {
            self.reset(ui);
            self.faulted = false; self.fault_write = false;
            self.context = current;
            if self.context.is_some() {
                self.baseline = Some(Edits::read(ui));
                self.needs_enter = true;
            }
            return true;
        }
        if current.is_none() || current != self.context { return true; }
        if self.faulted || self.revoke_needed { return true; }
        // Read-only views expose only inspection. Keep the existing leave lifecycle.
        if self.view.as_ref().is_some_and(|v| v.mapping_read_only() && !v.mapping_action(action, value)) { return true; }
        // Stop and cancel remain available while a probe or decoder is busy.
        if action == "cancel-size" && value.is_empty() {
            if self.size_state == 1 { self.stop_size(); }
            return true;
        }
        if action == "preview-stop" && value.is_empty() {
            if matches!(self.play_state, 1..=3) { self.stop_playback(ui, 0); }
            return true;
        }
        if matches!(action, "preview-pause" | "preview-resume" | "preview-seek") {
            let valid = self.playback.as_ref().is_some_and(|r| self.media_current(ui, &r.scope)
                && self.view.as_ref().is_some_and(|v| r.job.valid(&r.scope.grant.context, &r.scope.grant, &r.scope.edits, v)));
            if !valid {
                if self.playback.is_some() { self.stop_playback(ui, 5); }
                return true;
            }
            if let Some(run) = self.playback.as_mut() {
                let now = Instant::now();
                match action {
                    "preview-pause" if value.is_empty() && self.play_state == 2 => {
                        run.player.pause(now); self.play_state = 3;
                    }
                    "preview-resume" if value.is_empty() && self.play_state == 3 => {
                        run.player.play(now); self.play_state = if run.player.paused() { 3 } else { 2 };
                    }
                    "preview-seek" if matches!(self.play_state, 2 | 3) => {
                        if let Some(ratio) = value.parse::<f64>().ok().filter(|r| r.is_finite() && (0.0..=1.0).contains(r)) {
                            if run.player.seek(ratio, now) { run.last_frame = None; }
                        }
                    }
                    _ => {}
                }
            }
            return true;
        }
        if action == "batch-cancel" && value.is_empty() {
            // Only the pre-submission fingerprint can be cancelled.
            self.cancel_batch();
            return true;
        }
        if action == "draft-changed" {
            if self.cue_session.is_some() && !self.cue_session_current(ui) { self.clear_cues(ui); }
            let edits = Edits::read(ui);
            if self.recheck_basis.as_ref().is_some_and(|b| !same_observation_scope(&b.edits, &edits)) {
                self.recheck_basis = None; ui.global::<Studio>().set_v_can_recheck(false);
            }
            if self.pending.as_ref().is_some_and(|p| p.reference.is_some() && p.edits != edits) {
                self.revoke_needed = true;
            }
            if let (Some(grant), Some(v)) = (self.grant.as_ref(), self.view.as_ref()) {
                let epoch = self.epoch;
                self.decoded_evidence.retain(|d| d.matches(&grant.context, epoch, grant, &edits, v, d.at_ms));
                self.review_evidence.retain(|r| r.matches(&r.proposal, grant, &edits, v));
            } else { self.decoded_evidence.clear(); self.review_evidence.clear(); }
            self.render_moments(ui);
            if self.observation_scope.as_ref().is_some_and(|old| !same_observation_scope(old, &edits))
                || self.pending.as_ref().is_some_and(|p| p.action == "select-observation" && !same_observation_scope(&p.edits, &edits)) {
                self.invalidate_observation(ui);
            }
            self.render_moments(ui);
            if self.probe.as_ref().is_some_and(|r| !self.media_current(ui, &r.scope)) { self.stop_size(); }
            if self.play_decode.as_ref().is_some_and(|r| !self.media_current(ui, &r.scope))
                || self.playback.as_ref().is_some_and(|r| !self.media_current(ui, &r.scope))
            { self.stop_playback(ui, 5); }
            if self.batch.as_ref().is_some_and(|w| w.edits != edits || w.draft != batch_draft(ui)) {
                self.cancel_batch();
            }
            if mask_pending(&edits) {
                self.last_frame = None; self.preview_result = None;
                Self::clear_preview(ui); ui.global::<Studio>().set_v_prediction_current(false);
            }
            self.render_batch(ui);
            return true;
        }
        if action == "cancel-review" {
            if !self.busy() && self.review.as_ref().is_some_and(|r| r.token == value) {
                self.clear_review(ui);
                if !self.submit(ui, worker, "cancel-review", value, json!({}), false, None, None) {
                    self.revoke_needed = true;
                }
            }
            return true;
        }
        if matches!(action, "pause" | "resume" | "cancel-job")
            && self.decode.as_ref().is_some_and(|d| d.sampler.is_some() || action == "cancel-job")
            && self.pending.is_none() {
            if action == "cancel-job" {
                // The lease remains held until the decoder has joined.
                self.retire();
                return true;
            }
            if action == "pause" { if let Some(d) = &self.decode { d.decoder.pause(); } }
            if !self.submit(ui, worker, action, "", json!({}), false, None, None) {
                self.retire(); self.status_display = Some(StatusDisplay::local(ui, "local_error"));
            }
            return true;
        }
        if self.busy() { return true; }
        if action == "recheck" {
            if value.is_empty() { self.begin_recheck(ui, worker); } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
            return true;
        }
        if action == "read-size" && value.is_empty() {
            if self.review.is_none() && self.media_scope(ui).is_some() && tools().is_some() {
                self.size_display = None; self.size_cancelled = false;
                if self.submit(ui, worker, "read-size", "", json!({}), false, None, None) {
                    self.size_state = 1;
                } else { self.size_state = 3; }
            } else { self.size_state = 3; self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
            return true;
        }
        if action == "preview-play" && value.is_empty() {
            let ready = self.review.is_none() && self.media_scope(ui).is_some_and(|scope|
                self.view.as_ref().is_some_and(|v| v.region_authorized)
                    && supported_interval(&scope.edits.clip_start, &scope.edits.clip_end).is_some())
                && tools().is_some();
            if ready {
                self.play_cancelled = false;
                if self.submit(ui, worker, "seek", "0", json!({}), false, None, None) {
                    self.seek = Some(Seek { position:0.0, playback:true, cancelled:false, moment:None }); self.play_state = 1;
                    self.last_frame = None; Self::clear_preview(ui);
                    ui.global::<Studio>().set_v_prediction_current(false);
                } else { self.play_state = 5; }
            } else { self.play_state = 5; self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
            return true;
        }
        if matches!(action, "review-area" | "seek" | "preview-moment" | "predict" | "analyze") && mask_pending(&Edits::read(ui)) {
            self.last_frame = None; Self::clear_preview(ui);
            ui.global::<Studio>().set_v_prediction_current(false); self.status_display = Some(mask_notice(ui)); return true;
        }
        if action == "discard-draft" {
            if self.dirty {
                if let Some(r) = self.review.take() { self.release(r.context, r.epoch, r.edits, "cancel-review", r.token); }
                self.grant = None; self.bound.clear(); self.last_frame = None; self.links = [None, None, None];
                self.review_evidence.clear(); self.decoded_evidence.clear(); self.observation_scope = None;
                self.observation_clear_needed = false; self.observation_lang = None; View::clear_evidence(ui);
                self.clear_review(ui); Self::clear_preview(ui); Edits::clear(ui);
                ui.global::<Studio>().set_v_batch_paths("".into());
                self.baseline = Some(Edits::read(ui)); self.dirty = false; self.needs_enter = true;
            }
            return true;
        }
        if action == "select-clip" && self.baseline.as_ref().is_some_and(|base| !same_draft(base, &Edits::read(ui))) {
            self.status_display = Some(StatusDisplay::local(ui, "local_finish_draft"));
            return true;
        }
        if action == "confirm-review" {
            let Some(r) = self.review.as_ref() else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; };
            if r.kind == "review-area" && mask_pending(&Edits::read(ui)) {
                let r = self.review.take().unwrap();
                self.release(r.context, r.epoch, r.edits, "cancel-review", r.token);
                self.clear_review(ui); self.status_display = Some(mask_notice(ui)); return true;
            }
            if r.kind == "review-area" && supported_interval(&r.edits.clip_start, &r.edits.clip_end).is_none() {
                let r = self.review.take().unwrap();
                self.release(r.context, r.epoch, r.edits, "cancel-review", r.token);
                self.clear_review(ui); self.status_display = Some(interval_error(ui)); return true;
            }
            // A changed language or altered detail cannot confirm an earlier rendering.
            let displayed = r.controls_match(ui) && r.display.as_ref().is_some_and(|d|
                d.present(ui, r.storage.as_ref()).as_deref() == Some(d.shown.as_str()));
            let valid = displayed && matches!(r.kind.as_str(), "review-area" | "reload" | "merge" |
                "review-delete" | "review-unlink" | "review-clear-cache" | "review-recovery")
                && r.token == value && r.epoch == self.epoch && self.context.as_ref() == Some(&r.context)
                && r.edits == Edits::read(ui)
                && (r.trusted_sha.is_none() || (ui.global::<Studio>().get_v_trust_import()
                    && self.trust_path.as_ref() == Some(&r.edits.transfer_path)))
                && r.storage.as_ref().map_or(!matches!(r.kind.as_str(), "review-delete" | "review-unlink" |
                    "review-clear-cache" | "review-recovery"), |st| self.view.as_ref()
                    .is_some_and(|v| Self::storage_current(v, &r.context, st)
                        && ui.global::<Studio>().get_v_storage_index() == v.storage_index
                        && st.recovery.as_ref().map_or(true, |proof| {
                            let s = ui.global::<Studio>();
                            !s.get_v_recovery_manual() && s.get_v_recovery_id().to_string() == proof.id
                                && s.get_v_recovery_state().to_string().as_str() == proof.state.wire().unwrap_or("")
                        })));
            if !valid {
                let r = self.review.take().unwrap();
                self.release(r.context, r.epoch, r.edits, "cancel-review", r.token);
                self.clear_review(ui); self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true;
            }
            let payload = r.trusted_sha.as_ref().map_or_else(|| json!({}), |sha| json!({"trusted_sha256":sha}));
            // Bind the submitted request before clearing the visible review.
            let submitted = self.submit(ui, worker, "confirm-review", value, payload, true, None, None);
            let r = self.review.take().unwrap();
            if submitted {
                if let Some(p) = self.pending.as_mut() {
                    p.confirmation = Some(r.kind); p.storage_review = r.storage;
                }
            } else {
                self.release(r.context, r.epoch, r.edits, "cancel-review", r.token);
                self.status_display = Some(StatusDisplay::local(ui, "local_error"));
            }
            self.clear_review(ui);
            return true;
        }
        if self.review.is_some() { return true; }
        match action {
            "select-moment" => { if !worker.busy() { self.select_moment(ui, value); } }
            "batch-add" if value.is_empty() => { self.begin_batch(ui); }
            "batch-clear" if value.is_empty() => { ui.global::<Studio>().set_v_batch_paths("".into()); }
            "add-clip" => { self.begin_fingerprint(ui, Purpose::Add); }
            "relink" => { self.begin_fingerprint(ui, Purpose::Relink); }
            "check-reference" if value.is_empty() && !worker.busy() => {
                self.begin_reference(ui, worker);
            }
            "export" => {
                if self.export_uncertain {
                    self.status_display = Some(StatusDisplay::local(ui, "local_export_unknown"));
                    return true;
                }
                // Export the complete game, never a selected storage row. The repository
                // verifies the new destination and publishes it exclusively.
                let edits = Edits::read(ui);
                let clean = self.baseline.as_ref().is_some_and(|base| same_export_draft(base, &edits));
                let allowed = clean && self.view.as_ref().is_some_and(|v| v.can_transfer)
                    && local_path(&edits.transfer_path).is_some_and(|p| p.file_name().is_some()
                        && !p.components().any(|c| matches!(c, std::path::Component::ParentDir | std::path::Component::CurDir)));
                if allowed {
                    let _ = self.submit(ui, worker, "export", "", json!({}), true, None, None);
                } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
            }
            "review-unlink" | "review-clear-cache" | "review-delete" => {
                let Some(v) = self.view.as_ref() else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; };
                let index = usize::try_from(v.storage_index).ok();
                let allowed = match action { "review-unlink" => v.can_unlink,
                    "review-clear-cache" => v.can_clear_cache, _ => v.can_delete_original };
                if !allowed || !v.cleanup_allowed()
                    || !index.is_some_and(|i| value == i.to_string()
                    && v.storage_items.get(i).is_some_and(view::storage_known))
                    || ui.global::<Studio>().get_v_storage_index() != v.storage_index {
                    self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true;
                }
                let _ = self.submit(ui, worker, action, value, json!({}), false, None, None);
            }
            "review-recovery" => {
                let Some(v) = self.view.as_ref() else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; };
                let Some(choice) = v.recovery_choice() else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; };
                let s = ui.global::<Studio>();
                if value != choice.id || s.get_v_recovery_id().to_string() != choice.id
                    || s.get_v_recovery_state().to_string().as_str() != choice.state.wire().unwrap_or("")
                    || s.get_v_recovery_manual() || s.get_v_storage_index() != v.storage_index
                { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; }
                let _ = self.submit(ui, worker, action, value, json!({}), false, None, None);
            }
            "preview-moment" => {
                if !value.is_empty() { self.status_display = Some(retained_moment_notice(ui)); return true; }
                let Some(proof) = self.retained_moment(ui) else { self.status_display = Some(retained_moment_notice(ui)); return true; };
                let Some(position) = moment_position(proof.evidence.interval, proof.moment.frame_ms)
                    else { self.status_display = Some(retained_moment_notice(ui)); return true; };
                if self.submit(ui, worker, "seek", &position.to_string(), json!({}), false, None, None) {
                    self.seek = Some(Seek { position, playback:false, cancelled:false, moment:Some(proof) });
                    self.clear_shown_moment(ui);
                    self.last_frame = None; Self::clear_preview(ui);
                    ui.global::<Studio>().set_v_prediction_current(false);
                } else { self.status_display = Some(retained_moment_notice(ui)); }
            }
            "seek" => {
                let Some(position) = value.parse::<f64>().ok().filter(|v| v.is_finite() && (0.0..=1.0).contains(v))
                    else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; };
                self.last_frame = None; Self::clear_preview(ui);
                ui.global::<Studio>().set_v_prediction_current(false);
                self.seek = Some(Seek { position, playback:false, cancelled:false, moment:None });
                let _ = self.submit(ui, worker, "seek", value, json!({}), false, None, None);
            }
            "refresh" => { let _ = self.submit(ui, worker, "refresh", "", json!({}), false, None, None); }
            "search-catalog" => {
                let _ = self.submit(ui, worker, "refresh", "", json!({}), false, None, None);
            }
            "select-binding" | "select-object" | "select-card" => { self.select_link(ui, action, value); }
            "clear-links" => { self.links = [None, None, None]; self.render_links(ui); }
            "use-configuration" | "select-configuration" => {
                // Resolve all saved IDs against the unfiltered, game-scoped catalog.
                ui.global::<Studio>().set_v_catalog_query("".into());
                let _ = self.submit(ui, worker, "select-configuration", value, json!({}), false, None, None);
            }
            "predict" => {
                let current = Edits::read(ui);
                if let Some((job, frame, edits)) = self.last_frame.as_ref() {
                    if *edits == current && self.grant.as_ref().is_some_and(|g|
                        self.context.as_ref().zip(self.view.as_ref()).is_some_and(|(c,v)| job.valid(c,g,&current,v))) {
                        let payload = json!({"clip_id":job.clip_id, "clip_sha256":job.clip_sha256,
                            "scope_id":job.scope_id, "authorization_id":job.authorization_id, "frame":frame});
                        let _ = self.submit(ui, worker, "predict", "", payload, false, None, None);
                    } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
            }
            "select-observation" => {
                let index = value.parse::<usize>().ok().filter(|i| i.to_string() == value);
                let target = index.and_then(|i| self.view.as_ref().and_then(|v| observation_target(v, i, false)));
                let Some(target) = target else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; };
                let current = Edits::read(ui);
                let preserve = self.context.as_ref().is_some_and(|c| annotation_draft_matches(&self.annotation_exists_draft, c, self.epoch, &current));
                if !preserve && !self.baseline.as_ref().is_some_and(|base| annotation_time_replaceable(base, &current)) {
                    self.status_display = Some(StatusDisplay::local(ui, "local_annotation_draft")); return true;
                }
                let payload = json!({"proposal_id":target.proposal});
                if !preserve {
                    self.clear_moment(ui);
                    self.clear_annotation_projection(ui, &current.annotation_time);
                }
                if self.submit(ui, worker, action, value, payload, false, None, None) {
                    if let Some(p) = self.pending.as_mut() { p.observation = Some(target); }
                    self.observation_scope = None; self.observation_lang = None;
                    View::clear_evidence(ui);
                }
            }
            "clear-observation" if value.is_empty() => {
                if self.view.as_ref().is_some_and(|v| v.observation_index >= 0) {
                    if self.submit(ui, worker, action, "", json!({}), false, None, None) {
                        self.observation_clear_needed = true;
                        self.observation_scope = None; self.observation_lang = None; View::clear_evidence(ui);
                    }
                }
            }
            "confirm-observation" | "reject-observation" | "correct-observation" => {
                let Some(v) = self.view.as_ref() else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; };
                let Some(index) = usize::try_from(v.observation_index).ok() else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; };
                let Some(target) = observation_target(v, index, true) else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; };
                let current = value == index.to_string() && self.review_current(ui, v, &target.proposal);
                let evidence = v.selected_evidence.as_ref();
                let allowed = match action {
                    "reject-observation" => evidence.is_some_and(|e| e.proposal_id == target.proposal),
                    "confirm-observation" => evidence.is_some_and(|e| e.can_confirm),
                    _ => evidence.is_some_and(|e| e.can_correct)
                        && self.links.iter().any(Option::is_some) && self.annotation_allowed(ui, true),
                };
                if !current || !allowed { self.status_display = Some(evidence_notice(ui)); return true; }
                let payload = json!({"proposal_id":target.proposal, "receipt":target.receipt});
                if self.submit(ui, worker, action, value, payload, true, None, None) {
                    if let Some(p) = self.pending.as_mut() { p.observation = Some(target); }
                }
            }
            "select-clip" | "select-mask" | "select-sync" | "select-storage" => {
                if action == "select-clip" {
                    self.clear_moment(ui);
                    self.invalidate_observation(ui);
                    self.last_frame = None;
                    ui.global::<Studio>().set_v_prediction_current(false); Self::clear_preview(ui);
                }
                let _ = self.submit(ui, worker, action, value, json!({}), false, None, None);
            }
            "review-area" => {
                let edits = Edits::read(ui);
                if supported_interval(&edits.clip_start, &edits.clip_end).is_none() {
                    self.status_display = Some(interval_error(ui)); return true;
                }
                if !self.grant.as_ref().is_some_and(|g| self.view.as_ref().and_then(View::selected)
                    .is_some_and(|(c,r)| c.path == g.path && r.title == g.clip && r.clip_sha256 == g.digest
                        && Edits::read(ui).video_path == g.path)) {
                    self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true;
                }
                // A new region review cannot retain the previous authorization's cues.
                self.clear_cues(ui);
                self.last_frame = None;
                ui.global::<Studio>().set_v_prediction_current(false); Self::clear_preview(ui);
                let _ = self.submit(ui, worker, action, "", json!({}), false, None, None);
            }
            "correct-sync" => {
                let edits = Edits::read(ui);
                let allowed = !self.busy() && self.review.is_none()
                    && self.view.as_ref().zip(self.baseline.as_ref())
                        .is_some_and(|(v, base)| sync_correct_target(v, base, &edits, value).is_some());
                if allowed {
                    let _ = self.submit(ui, worker, action, value, json!({}), true, None, None);
                } else { self.status_display = Some(StatusDisplay::local(ui, "local_sync_correct")); }
            }
            "reload" | "merge" | "analyze" | "add-mask" | "remove-mask" |
            "save-annotation" | "save-configuration" | "save-sync" => {
                if matches!(action, "reload" | "merge") && (!ui.global::<Studio>().get_v_trust_import()
                    || self.trust_path.as_ref() != Some(&Edits::read(ui).transfer_path)) {
                    self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true;
                }
                if matches!(action, "analyze" | "save-annotation" | "confirm-observation")
                    && !self.media_scope(ui).is_some_and(|_| self.view.as_ref().is_some_and(|v| v.region_authorized))
                { self.status_display = Some(source_review_notice(ui)); return true; }
                if action == "save-annotation" && !self.annotation_allowed(ui, false) {
                    self.status_display = Some(evidence_notice(ui)); return true;
                }
                if action == "analyze" {
            if trace_anchor(value).is_none() {
                self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true;
            }
                    let edits = Edits::read(ui);
                    if supported_interval(&edits.clip_start, &edits.clip_end).is_none() {
                        self.status_display = Some(interval_error(ui)); return true;
                    }
                    if self.grant.is_none() { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true; }
                    // Starting a new analysis invalidates the previous local cue history.
                    self.clear_cues(ui);
                }
                if matches!(action, "save-annotation" | "save-configuration") && !self.links.iter().any(Option::is_some) {
                    self.status_display = Some(StatusDisplay::local(ui, "local_error")); return true;
                }
                let write = matches!(action, "add-mask" | "remove-mask" | "save-annotation" |
                    "save-configuration" | "save-sync");
                if matches!(action, "add-mask" | "remove-mask" | "review-area") {
                    self.last_frame = None;
                    ui.global::<Studio>().set_v_prediction_current(false); Self::clear_preview(ui);
                }
                let _ = self.submit(ui, worker, action, value, json!({}), write, None, None);
            }
            _ => self.status_display = Some(StatusDisplay::local(ui, "local_error")),
        }
        true
    }

    fn storage_current(v: &View, ctx: &Context, st: &StorageReview) -> bool {
        let Some(row) = v.storage_items.get(st.index) else { return false; };
        let mapped = match st.kind.as_str() { "review-delete" => "delete_source",
            "review-unlink" => "unlink_reference", "review-clear-cache" => "clear_cache",
            "review-recovery" => "recovery", _ => return false };
        let eligible = if let Some(proof) = &st.recovery {
            st.kind == "review-recovery" && st.stage == 1 && recovery_paths(&st.path, &proof.staging)
                && v.recovery_choice().is_some_and(|r| r.id == proof.id && r.state == proof.state)
        } else { st.kind != "review-recovery" && v.cleanup_allowed() && view::storage_known(row) };
        eligible && (st.kind != "review-clear-cache" || st.area_revision.is_some_and(|r| scope_revision(v) == Some(r)))
            && view::storage_identity(row) && usize::try_from(v.storage_index).ok() == Some(st.index)
            && row.title == st.clip && row.path == st.path && row.clip_sha256 == st.digest
            && v.extra.get("confirmation").is_some_and(|c| {
                c.as_object().is_some_and(|o| o.len() == 3) && c.get("kind").and_then(Value::as_str) == Some(st.kind.as_str())
                    && c.get("token").and_then(Value::as_str) == Some(st.token.as_str())
                    && c.get("details").cloned() == Self::storage_details(ctx, st)
            })
            && v.extra.get("review_stage").and_then(Value::as_u64) == Some(u64::from(st.stage))
            && v.extra.get("review_kind").and_then(Value::as_str) == Some(mapped)
            && v.extra.get("review_token").and_then(Value::as_str) == Some(st.token.as_str())
            && v.extra.get("review_path").and_then(Value::as_str) == Some(st.path.as_str())
    }

    fn accept_view(&mut self, ui: &DeskWindow, v: &View, p: &Pending) {
        let s = ui.global::<Studio>();
        v.paint(ui);
        if let Some(proof) = self.shown_moment.as_ref() {
            let current = self.moment_preview_current(ui, proof)
                && self.media_scope(ui).is_some_and(|m|
                    proof.evidence.matches(&m.grant.context, m.epoch, &m.grant, &m.edits, v, proof.moment.frame_ms)
                        && moment_proven(&proof.moment, &m.grant.context, m.epoch, &m.grant, &m.edits, v, &self.decoded_evidence))
                && self.last_frame.as_ref().is_some_and(|(_, f, _)| f.at_ms == proof.moment.frame_ms);
            if current {
                s.set_v_time_label(format!("{} ms", proof.moment.frame_ms).into());
            } else {
                self.clear_shown_moment(ui);
                if self.playback.is_none() { s.set_v_time_label(v.time_label.as_str().into()); }
            }
        }
        if p.action == "select-sync" && self.view.as_ref().is_some_and(|old| old.sync_evidence_dropped(v)) {
            self.invalidate_observation(ui);
            self.observation_clear_needed = false;
            self.review_evidence.clear();
        }
        v.paint_sync(ui, None);
        self.sync_paint_key = None;
        self.published_sync_enabled = None;
        self.locale_lang = Some(ui.global::<Desk>().get_lang());
        self.status_display = StatusDisplay::from_view(v, p.lang, &p.action);
        self.progress_display = StatusDisplay::progress(v, p.lang);
        self.reconcile_links(ui, v);
        if v.mapping_read_only() { s.set_v_can_compose(false); }
        // Populate only an untouched sync editor after the selected row is acknowledged.
        if p.action == "select-sync" && !v.mapping_read_only() && Edits::read(ui) == p.edits
            && self.baseline.as_ref().is_some_and(|base| same_sync_fields(base, &p.edits))
            && p.value.parse::<i32>().ok() == Some(v.sync_index) && p.value == v.sync_index.to_string()
        {
            let row = usize::try_from(v.sync_index).ok().and_then(|i| v.sync_projection.as_ref()?.get(i));
            if let Some(row) = row.filter(|r| matches!(r.kind, view::SyncKind::Estimate | view::SyncKind::Conflict)) {
                if let Some((a,b)) = row.anchors.and_then(|[a,b]| sync_time_text(a).zip(sync_time_text(b))) {
                    s.set_v_sync_source_clip(row.source.as_str().into()); s.set_v_sync_target_clip(row.target.as_str().into());
                    s.set_v_sync_source_time(a.as_str().into()); s.set_v_sync_target_time(b.as_str().into());
                    if let Some(base) = self.baseline.as_mut() {
                        base.sync_source_clip.clone_from(&row.source); base.sync_target_clip.clone_from(&row.target);
                        base.sync_source_time = a; base.sync_target_time = b;
                    }
                }
            }
        }
        if !v.mapping_read_only() && matches!(p.action.as_str(), "leave" | "select-clip" | "add-clip")
            && Edits::read(ui) == p.edits {
            if let Some((clip, _)) = v.selected() {
                if matches!(p.action.as_str(), "leave" | "select-clip") {
                    let row_id = v.selected().map(|(_, row)| row.title.as_str());
                    self.grant = self.bound.iter().find(|g| Some(g.clip.as_str()) == row_id
                        && g.path == clip.path && v.selected().is_some_and(|(_, r)| r.clip_sha256 == g.digest)
                        && self.context.as_ref() == Some(&g.context)).cloned();
                    s.set_v_video_path(if self.grant.is_some() { clip.path.as_str().into() } else { "".into() });
                }
                s.set_v_clip_start(clip.start.as_str().into()); s.set_v_clip_end(clip.end.as_str().into());
                if let Some(rect) = v.region_summary.split(',').map(|n| n.trim().parse::<u32>().ok())
                    .collect::<Option<Vec<_>>>().filter(|r| r.len() == 4) {
                    if let (Some(right), Some(bottom)) = (rect[0].checked_add(rect[2]), rect[1].checked_add(rect[3])) {
                        s.set_v_region_left(rect[0].to_string().into()); s.set_v_region_top(rect[1].to_string().into());
                        s.set_v_region_right(right.to_string().into()); s.set_v_region_bottom(bottom.to_string().into());
                    }
                }
            }
        }
        s.set_v_can_pause(false); s.set_v_can_resume(false); s.set_v_can_cancel(false); s.set_v_busy(false);
        if let Some(c) = v.extra.get("confirmation") {
            let Some(ctx) = self.context.clone() else { self.reject_review(ui, p, v); return; };
            let kind = c.get("kind").and_then(Value::as_str).unwrap_or("");
            let token = c.get("token").and_then(Value::as_str).unwrap_or("");
            if matches!(kind, "review-delete" | "review-unlink" | "review-clear-cache" | "review-recovery") {
                if let Some(st) = Self::storage_challenge(v, &ctx, &p.action, &p.value, p.storage_review.as_ref()) {
                    let Some(mut display) = ReviewDisplay::from_view(v, p.lang, Some(&st)) else {
                        self.reject_review(ui, p, v); return;
                    };
                    let Some(detail) = display.present(ui, Some(&st)).filter(|s| !s.is_empty()) else {
                        self.reject_review(ui, p, v); return;
                    };
                    display.shown = detail.clone();
                    let mapped = match kind { "review-delete" => "delete_source", "review-unlink" => "unlink_reference",
                        "review-recovery" => "recovery", _ => "clear_cache" };
                    s.set_v_review_kind(mapped.into()); s.set_v_review_token(st.token.as_str().into());
                    s.set_v_review_path(st.path.as_str().into());
                    s.set_v_review_stage(i32::from(st.stage));
                    s.set_v_review_detail(detail.into());
                    s.set_v_review_response(s.get_v_review_response().wrapping_add(1));
                    self.review = Some(Review { token:st.token.clone(), kind:st.kind.clone(), edits:Edits::read(ui),
                        context:ctx, epoch:self.epoch, trusted_sha:None, storage:Some(st), display:Some(display) });
                } else { self.reject_review(ui, p, v); }
            } else {
                let mapped = match kind { "review-area" => "area", "reload" => "reload", "merge" => "merge", _ => "" };
                let trusted_sha = if matches!(kind, "reload" | "merge") {
                    c.get("trusted_sha256").and_then(Value::as_str).filter(|h| view::hex(h,64)).map(str::to_owned)
                } else { None };
                let edits = Edits::read(ui);
                let details = c.get("details");
                let bound = if kind == "review-area" {
                    self.grant.as_ref().zip(v.selected()).is_some_and(|(grant, (clip, row))| {
                        let rect = edges(&edits.region_left, &edits.region_top, &edits.region_right, &edits.region_bottom);
                        let masks: Option<Vec<[u32;4]>> = v.masks.iter().map(|m| {
                            let a: Vec<u32> = m.detail.split(',').map(|n| n.trim().parse().ok()).collect::<Option<_>>()?;
                            a.try_into().ok()
                        }).collect();
                        grant.context == ctx && grant.clip == row.title && grant.path == clip.path
                            && grant.digest == row.clip_sha256 && grant.path == edits.video_path && rect.is_some() && masks.is_some()
                            && details == Some(&json!({"game_id":ctx.game, "clip_id":grant.clip,
                                "clip_sha256":grant.digest, "path":grant.path,
                                "start_ms":milliseconds(&edits.clip_start), "end_ms":milliseconds(&edits.clip_end),
                                "rect":rect, "masks":masks}))
                    })
                } else {
                    trusted_sha.as_ref().is_some_and(|sha| ui.global::<Studio>().get_v_trust_import()
                        && self.trust_path.as_ref() == Some(&edits.transfer_path)
                        && details == Some(&json!({"game_id":ctx.game, "sha256":sha, "path":edits.transfer_path})))
                };
                if v.status_code == view::StatusCode::Confirm && view::hex(token,32) && !mapped.is_empty() && kind == p.action && bound
                    && (!matches!(kind, "reload" | "merge") || trusted_sha.is_some()) {
                    let Some(mut display) = ReviewDisplay::from_view(v, p.lang, None) else {
                        self.reject_review(ui, p, v); return;
                    };
                    let Some(detail) = display.present(ui, None).filter(|s| !s.is_empty()) else {
                        self.reject_review(ui, p, v); return;
                    };
                    display.shown = detail.clone();
                    s.set_v_review_detail(detail.into());
                    self.review = Some(Review { token:token.into(), kind:kind.into(), edits,
                        context:ctx, epoch:self.epoch, trusted_sha, storage:None, display:Some(display) });
                    s.set_v_review_kind(mapped.into()); s.set_v_review_token(token.into());
                    s.set_v_review_path(details.and_then(|d| d.get("path")).and_then(Value::as_str).unwrap_or("").into());

                    s.set_v_review_stage(1);
                    s.set_v_review_response(s.get_v_review_response().wrapping_add(1));
                } else { self.reject_review(ui, p, v); }
            }
        } else if v.status_code == view::StatusCode::Confirm
            || v.extra.get("review_stage").and_then(Value::as_u64) != Some(0)
            || ["review_kind", "review_token", "review_path", "review_detail"].iter()
                .any(|key| v.extra.get(*key).and_then(Value::as_str) != Some(""))
        {
            self.reject_review(ui, p, v);
            if !v.extra.contains_key("confirmation") { self.revoke_needed = true; }
            return;
        } else { self.clear_review(ui); }
        // A receipt is never carried through a different operation or source.
        // A language refresh may change its description and receipt, but not its identity.
        let prior_observation_time = self.observation_scope.as_ref()
            .and_then(|_| self.baseline.as_ref().map(|b| b.annotation_time.clone()));
        let same_selected = self.view.as_ref().and_then(|old| {
            let i = usize::try_from(old.observation_index).ok()?;
            observation_target(old, i, true)
        }).zip(usize::try_from(v.observation_index).ok().and_then(|i| observation_target(v, i, true)))
            .is_some_and(|(old, new)| old.index == new.index && old.proposal == new.proposal
                && old.clip == new.clip && old.digest == new.digest);
        if v.observation_index < 0 {
            self.observation_scope = None; self.observation_lang = None; self.observation_clear_needed = false;
        } else if !self.observation_clear_needed && (p.action == "select-observation"
            || (p.action == "refresh" && same_selected)) {
            if p.action == "select-observation" { self.observation_scope = Some(p.edits.clone()); }
            self.observation_lang = Some(p.lang);
        } else {
            self.observation_clear_needed = true; self.observation_scope = None; self.observation_lang = None;
        }
        if self.observation_clear_needed {
            View::clear_evidence(ui);
        } else if let Some(e) = v.selected_evidence.as_ref() {
            let current = self.observation_scope.as_ref().is_some_and(|old| same_observation_scope(old, &Edits::read(ui)))
                && self.observation_lang == Some(ui.global::<Desk>().get_lang());
            let proven = current && self.observation_proven(ui, v, &e.proposal_id);
            if !current {
                s.set_v_evidence_description("".into()); s.set_v_can_review(false); s.set_v_can_confirm(false); s.set_v_can_correct(false);
            } else {
                s.set_v_can_review(false); s.set_v_can_confirm(false); s.set_v_can_correct(false);
                if p.action == "select-observation" && !(p.edits == Edits::read(ui)
                    && annotation_draft_matches(&self.annotation_exists_draft, &p.context, p.epoch, &p.edits)) {
                    let edits = Edits::read(ui);
                    let at = self.review_evidence.iter().find(|r| self.grant.as_ref()
                        .is_some_and(|g| r.matches(&e.proposal_id, g, &edits, v))).map(|r| r.at_ms);
                    s.set_v_annotation_time(if proven { at.map(|t| t.to_string()).unwrap_or_default() } else { String::new() }.into());
                    s.set_v_annotation_input_time("".into());
                    if let Some(base) = self.baseline.as_mut() {
                        base.annotation_time = s.get_v_annotation_time().to_string();
                        base.annotation_input_time.clear();
                    }
                }
            }
        }
        if p.action == "select-observation" { self.annotation_exists_draft = None; }
        if p.action == "clear-observation" { self.clear_annotation_projection(ui, &p.edits.annotation_time); }
        let binding_changed = matches!(p.action.as_str(), "add-clip" | "add-clips" | "relink" | "select-clip" |
            "reload" | "merge" | "add-mask" | "remove-mask")
            || (p.action == "confirm-review" && p.confirmation.as_deref() == Some("review-area"));
        if binding_changed || p.action == "review-area" { self.clear_moment(ui); }
        if binding_changed {
            if let Some(expected) = prior_observation_time.as_deref() { self.clear_annotation_projection(ui, expected); }
        }
        if binding_changed {
            self.clear_cues(ui); self.review_evidence.clear(); self.decoded_evidence.clear();
        }
        if let Some(ctx) = self.context.as_ref() {
            retain_evidence(&mut self.review_evidence, ctx, self.grant.as_ref(), v);
            let grant = self.grant.as_ref();
            self.decoded_evidence.retain(|d| d.epoch == self.epoch && grant.is_some_and(|g|
                d.grant == *g && g.context == *ctx && v.region_authorized
                    && scope_revision(v) == Some(d.area_revision)
                    && v.selected().is_some_and(|(c,r)| c.path == g.path && r.title == g.clip && r.clip_sha256 == g.digest)));
        } else { self.review_evidence.clear(); self.decoded_evidence.clear(); }
        if self.baseline.is_none() || (!v.mapping_read_only() && matches!(p.action.as_str(), "leave" | "select-clip")) {
            self.baseline = Some(Edits::read(ui));
        }
        self.dirty = self.baseline.as_ref().is_some_and(|base| !same_draft(base, &Edits::read(ui)));
    }

    // OpenAI-Codex_SyncViewAL: Never publish a challenge whose complete display failed validation.
    fn reject_review(&mut self, ui: &DeskWindow, p: &Pending, v: &View) {
        self.clear_review(ui);
        self.abandon_reply(p, Some(v));
        self.status_display = Some(StatusDisplay::local(ui, "local_error"));
    }

    fn abandon_reply(&mut self, p: &Pending, v: Option<&View>) {
        if p.action == "analyze" {
            let id = v.and_then(|v| v.extra.get("job")).and_then(|j| j.get("job_id"))
                .and_then(Value::as_str).filter(|id| view::hex(id, 32));
            if let Some(id) = id { self.release(p.context.clone(), p.epoch, p.edits.clone(), "cancel-job", id.into()); }
            else { self.revoke_needed = true; }
        } else if p.action == "read-size" {
            self.size_state = if self.size_cancelled { 0 } else { 3 };
            let id = v.and_then(|v| v.extra.get("size_job")).and_then(|j| j.get("job_id"))
                .and_then(Value::as_str).filter(|id| view::hex(id, 32));
            if let Some(id) = id { self.release(p.context.clone(), p.epoch, p.edits.clone(), "finish-preview", id.into()); }
            else { self.revoke_needed = true; }
        } else if p.action == "seek" {
            if let Some(job) = v.and_then(|v| v.extra.get("preview_job")) {
                if let Some(id) = job.get("job_id").and_then(Value::as_str).filter(|id| view::hex(id,32)) {
                    self.release(p.context.clone(), p.epoch, p.edits.clone(), "finish-preview", id.into());
                } else { self.revoke_needed = true; }
            } else if v.is_none() { self.revoke_needed = true; }
        }
        if let Some(c) = v.and_then(|v| v.extra.get("confirmation")) {
            if let Some(token) = c.get("token").and_then(Value::as_str).filter(|t| view::hex(t,32)) {
                self.release(p.context.clone(), p.epoch, p.edits.clone(), "cancel-review", token.into());
            } else { self.revoke_needed = true; }
        }
    }

    fn finish_decoder(&mut self, d: Decode) {
        let action = if d.sampler.is_some() { "cancel-job" } else { "finish-preview" };
        let value = d.job.as_ref().map(|j| j.job_id.clone()).unwrap_or_default();
        self.release(d.context, d.epoch, d.edits, action, value);
    }

    pub(super) fn tick(&mut self, ui: &DeskWindow, worker: &mut Worker) {
        let active = Context::read(ui);
        if self.context.is_some() && self.context != active { self.reset(ui); }
        let edits = Edits::read(ui);
        if self.pending.as_ref().is_some_and(|p| p.reference.as_ref().is_some_and(|t|
            p.edits != edits || !self.reference_current(ui, t))) {
            self.revoke_needed = true;
        }
        if self.observation_scope.as_ref().is_some_and(|old| !same_observation_scope(old, &edits))
            || self.pending.as_ref().is_some_and(|p| p.action == "select-observation"
                && !same_observation_scope(&p.edits, &edits)) {
            self.invalidate_observation(ui);
        } else if self.observation_lang.is_some_and(|lang| lang != ui.global::<Desk>().get_lang()) {
            let s = ui.global::<Studio>();
            s.set_v_evidence_description("".into()); s.set_v_can_confirm(false); s.set_v_can_correct(false);
        }
        if self.batch.as_ref().is_some_and(|w| w.epoch != self.epoch
            || active.as_ref() != Some(&w.context) || w.edits != Edits::read(ui) || w.draft != batch_draft(ui)) {
            self.cancel_batch();
        }
        self.poll_batch(ui, worker, active.as_ref());
        if self.revoke_needed && !self.faulted { self.fail_closed(ui); }
        let mut i = 0;
        while i < self.retiring.len() {
            match self.retiring[i].poll() {
                Some(DecoderEvent::Finished) | Some(DecoderEvent::Failed(_)) => { self.retiring.swap_remove(i); }
                Some(DecoderEvent::Frame(_)) => { i += 1; }
                None => { i += 1; }
            }
        }
        if self.fingerprint.as_ref().is_some_and(|f| f.thread.is_finished()) {
            let f = self.fingerprint.take().unwrap();
            let result = f.thread.join().ok().and_then(Result::ok).map(hex_digest);
            if f.epoch == self.epoch && self.context.as_ref() == Some(&f.context) && active.as_ref() == Some(&f.context)
                && f.edits == Edits::read(ui) {
                if let Some(hash) = result {
                    if f.clip.as_ref().is_some_and(|(_, expected)| *expected != hash) { self.status_display = Some(StatusDisplay::local(ui, "local_error")); return; }
                    let clip = f.clip.map(|(id, _)| id).unwrap_or_default();
                    let (action, payload) = match f.purpose {
                        Purpose::Add => ("add-clip", json!({"clip_sha256":hash})),
                        Purpose::Relink => ("relink", json!({"clip_sha256":hash,"path":f.path})),
                    };
                    let _ = self.submit(ui, worker, action, "", payload, true,
                        Some((f.purpose, f.path, clip, hash)), None);
                } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
            }
        }
        if self.pending.is_some() {
            if let Some(reply) = worker.poll() {
                let p = self.pending.take().unwrap();
                let invalid_review = self.invalid_review_id == Some(p.id);
                if invalid_review { self.invalid_review_id = None; }
                let invalid_prediction = self.invalid_prediction_id == Some(p.id) && p.action == "predict" && !p.write;
                if invalid_prediction { self.invalid_prediction_id = None; }
                let raw = if reply.id == p.id { reply.result.ok() } else { None };
                let released = p.release && matches!(p.action.as_str(), "finish-preview" | "cancel-job")
                    && raw.as_ref().is_some_and(|r| r == &json!({"released":true}));
                let v = raw.and_then(View::parse);
                let valid = p.epoch == self.epoch && self.context.as_ref() == Some(&p.context)
                    && active.as_ref() == Some(&p.context);
                let availability_reply = self.availability_refresh_id == Some(p.id);
                if availability_reply { self.availability_refresh_id = None; }
                // A read-only projection cannot complete a write or inherit a live lease.
                let mapping_reply = v.as_ref().is_some_and(View::mapping_read_only);
                let was_mapping = self.view.as_ref().is_some_and(View::mapping_read_only);
                let mapping_leave = v.as_ref().is_some_and(|v|
                    mapping_leave_ack(v, p.release, p.write, &p.action, &p.value, p.lang));
                let mapping_rejected = mapping_reply && !mapping_leave && (!valid || p.write || p.release || p.recheck.is_some()
                    || p.edits != Edits::read(ui) || invalid_review || invalid_prediction || availability_reply || self.busy() || self.review.is_some() || self.faulted || self.revoke_needed
                    || !v.as_ref().is_some_and(|v| mapping_reply_allowed(v, &p.action, &p.value, p.lang))
                    || (p.action == "select-sync" && !self.view.as_ref().is_some_and(|old|
                        v.as_ref().is_some_and(|fresh| old.same_sync_content(fresh)))));
                let mapping_lost = was_mapping && !mapping_reply && !released;
                if mapping_reply && !mapping_leave && !mapping_rejected && !was_mapping {
                    self.recheck_basis = None; self.grant = None; self.bound.clear(); self.last_frame = None;
                    self.review_evidence.clear(); self.decoded_evidence.clear(); self.observation_scope = None;
                    self.preview_result = None; self.seek = None;
                    self.observation_lang = None; self.observation_clear_needed = false; self.trust_path = None;
                    self.clear_cues(ui); self.clear_moment(ui); Self::clear_preview(ui);
                    ui.global::<Studio>().set_v_trust_import(false);
                    ui.global::<Studio>().set_v_can_recheck(false);
                }
                if mapping_rejected || mapping_lost {
                    if p.write { self.uncertain_write(ui, &p); }
                    self.revoke_needed = true;
                    self.status_display = Some(StatusDisplay::local(ui, "local_error"));
                } else if mapping_leave {
                    // The validated read-only leave response grants nothing.
                } else if p.recheck.is_some() {
                    self.recheck_reply(ui, &p, v.as_ref(), valid);
                } else if v.as_ref().is_some_and(View::review_only) {
                    self.revoke_needed = true; self.status_display = Some(StatusDisplay::local(ui, "local_error"));
                } else if availability_reply {
                    // A refresh is read-only and scoped to the exact page generation.
                    // Never paint an old view or restore a discarded draft.
                    if valid && !self.faulted && !self.revoke_needed {
                        if p.edits != Edits::read(ui) {
                            self.refresh_after_release = Some((p.context.clone(), p.epoch));
                        } else {
                            let old_status = self.view.as_ref().map(|old| old.status.clone());
                            let updated = v.as_ref().is_some_and(|fresh|
                                self.view.as_mut().is_some_and(|old| old.update_availability(fresh)));
                            if !updated { self.revoke_needed = true; self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                            else if old_status.as_deref() == Some(ui.global::<Studio>().get_v_status().to_string().as_str()) {
                                if let Some(old) = self.view.as_ref() {
                                    ui.global::<Studio>().set_v_status(old.status.as_str().into());
                                }
                            }
                        }
                    }
                } else if v.as_ref().is_some_and(|v| v.status_code == view::StatusCode::AnnotationExists) {
                    // Preserve the editor only for a verified refusal in the current scope.
                    let refused = valid && !self.faulted && !self.revoke_needed && !invalid_review
                        && !invalid_prediction && !availability_reply && !self.busy() && self.review.is_none()
                        && match p.action.as_str() {
                            "save-annotation" => self.annotation_allowed(ui, false),
                            "confirm-observation" | "correct-observation" => self.view.as_ref()
                                .zip(p.observation.as_ref()).is_some_and(|(old, t)|
                                    self.review_current(ui, old, &t.proposal)
                                        && (p.action == "confirm-observation"
                                            || (self.links.iter().any(Option::is_some) && self.annotation_allowed(ui, true)))),
                            _ => false,
                        }
                        && self.view.as_ref().zip(v.as_ref()).is_some_and(|(old, fresh)|
                            annotation_exists_reply(&p, old, fresh, &Edits::read(ui)));
                    if refused {
                        if matches!(p.action.as_str(), "confirm-observation" | "correct-observation") {
                            // The service clears the selection on refusal. Do not restore its receipt.
                            if let Some(old) = self.view.as_mut() {
                                old.observation_index = -1;
                                old.selected_evidence = None;
                                if let Some(fresh) = v.as_ref() {
                                    old.sync_projection = fresh.sync_projection.clone();
                                    old.sync_maps = fresh.sync_maps.clone();
                                }
                                old.paint_sync(ui, None);
                            }
                            self.observation_scope = None;
                            self.observation_lang = None;
                            self.observation_clear_needed = false;
                            self.sync_paint_key = None;
                            View::clear_evidence(ui);
                        }
                        self.annotation_exists_draft = Some((p.context.clone(), p.epoch, p.edits.clone()));
                        self.status_display = Some(StatusDisplay::local(ui, "m_annotation_exists"));
                    } else {
                        self.annotation_exists_draft = None;
                        if p.write { self.uncertain_write(ui, &p); }
                        else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                        self.revoke_needed = true;
                    }
                } else if v.as_ref().is_some_and(|v| v.status_code == view::StatusCode::SaveUncertain) {
                    // OpenAI-Codex_RecoveryViewAS: Verify the notice before revoking the old view.
                    let storage_notice = valid && !self.faulted && !self.revoke_needed
                        && !invalid_review && !invalid_prediction && !availability_reply
                        && p.edits == Edits::read(ui)
                        && self.view.as_ref().zip(v.as_ref()).is_some_and(|(old, fresh)|
                            verified_storage_uncertain(&p, old, fresh, true));
                    // An unexpected write reply is also unsafe to retry.
                    if p.write {
                        self.uncertain_write(ui, &p);
                        if storage_notice {
                            self.status_display = Some(StatusDisplay::local(ui, "m_save_uncertain"));
                        } else if p.action != "export" && !v.as_ref().is_some_and(|v| v.status_code.uncertain_save_for(&p.action)) {
                            self.status_display = Some(StatusDisplay::local(ui, "local_write_unknown"));
                        }
                    } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                    self.revoke_needed = true;
                } else if let Some(code) = v.as_ref().map(|v| v.status_code).filter(|code|
                    matches!(code, view::StatusCode::CommittedStageRetained | view::StatusCode::RecoveryRequired |
                        view::StatusCode::Unbound | view::StatusCode::ExportUnbound)) {
                    // A committed change and an uncertain recovery require different notices.
                    // Neither permits an automatic retry or further cleanup.
                    if p.write { self.uncertain_write(ui, &p); }
                    self.fault_write = true;
                    self.revoke_needed = true;
                    if p.write || matches!(code, view::StatusCode::CommittedStageRetained | view::StatusCode::RecoveryRequired) {
                        // OpenAI-Codex_VideoLocaleAG: Preserve the verified export outcome across revocation.
                        let unbound = p.write && v.as_ref().is_some_and(|v| verified_export_unbound(v, p.lang, &p.action));
                        self.status_display = Some(if unbound {
                            StatusDisplay::local(ui, "m_export_unbound")
                        } else { recovery_notice(ui, code) });
                    } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                } else if valid && !self.revoke_needed && !invalid_review && !invalid_prediction
                    && !availability_reply && v.as_ref().is_some_and(|fresh| {
                        self.view.as_ref().zip(self.baseline.as_ref()).is_some_and(|(old, base)|
                            sync_expired_reply(&p, old, fresh, base, &Edits::read(ui), ui.global::<Desk>().get_lang()))
                    })
                {
                    // OpenAI-Codex_SyncReplyAM: Preserve the draft and consume local selection only.
                    let fresh = v.as_ref().unwrap();
                    ui.global::<Studio>().set_v_sync_index(-1);
                    Self::clear_sync_selection(ui);
                    ui.global::<Studio>().set_v_status(fresh.status.as_str().into());
                    self.status_display = StatusDisplay::from_view(fresh, p.lang, &p.action);
                    self.view = Some(fresh.clone());
                } else if self.revoke_needed && p.write {
                    self.uncertain_write(ui, &p);
                } else if v.as_ref().is_some_and(|v| (v.extra.contains_key("size_job") && p.action != "read-size")
                    || revoked_status(v.status_code)
                    || (v.status_code == view::StatusCode::Busy && v.stop_jobs.is_empty())) {
                    if p.write { self.uncertain_write(ui, &p); }
                    self.revoke_needed = true;
                } else if p.release {
                    if !released && !v.as_ref().is_some_and(Self::release_ok) { self.revoke_needed = true; }
                    else {
                        self.show_preview(ui);
                        if released && valid && !self.faulted && !self.revoke_needed {
                            // The service acknowledges the lease without returning a view.
                            // Refresh once, after all local work has joined and released.
                            self.refresh_after_release = Some((p.context.clone(), p.epoch));
                        }
                    }
                } else if v.as_ref().is_some_and(|v| !v.stop_jobs.is_empty()) {
                    if p.write { self.uncertain_write(ui, &p); self.revoke_needed = true; }
                    else if let Some(v) = v.as_ref() { self.observe_stops(v); }
                } else if !valid {
                    self.abandon_reply(&p, v.as_ref());
                    if let Some(c) = p.batch.as_ref().filter(|_| v.as_ref().is_some_and(|v| Self::write_ack(&p, v))) {
                        // The old page is gone. Remember only enough to clear the
                        // matching draft on return, without restoring any grant.
                        self.completed_batch = Some((p.context.clone(), c.draft.clone()));
                        self.revoke_needed = true;
                    } else if p.write { self.uncertain_write(ui, &p); self.revoke_needed = true; }
                } else if matches!(p.action.as_str(), "seek" | "select-clip") && !self.visual_current(ui, p.visual_focus) {
                    // A stale selection may have changed the service's selected clip.
                    // Revoke rather than bind its reply to a newly focused window.
                    self.abandon_reply(&p, v.as_ref());
                    if p.action == "select-clip" { self.revoke_needed = true; }
                    else {
                        let playback = self.seek.as_ref().is_some_and(|s| s.playback);
                        self.seek = None;
                        if playback { self.stop_playback(ui, 0); }
                        Self::clear_preview(ui);
                    }
                } else if invalid_prediction && v.is_some() {
                    // A late read must not restore visual suggestions after blur.
                    self.abandon_reply(&p, v.as_ref());
                } else if invalid_review {
                    match v.as_ref().map(|v| Self::late_review(&p, v)).unwrap_or(LateReview::Invalid) {
                        LateReview::Cancel => self.abandon_reply(&p, v.as_ref()),
                        LateReview::Committed => {
                            // A submitted write is acknowledged even after focus loss.
                            // Preserve edits made since submission and never resubmit.
                            let v = v.as_ref().unwrap();
                            self.mark_committed(&p);
                            self.accept_view(ui, v, &p);
                            self.finish_annotation_reply(ui, &p);
                            if p.storage_review.as_ref().is_some_and(|r|
                                matches!(r.kind.as_str(), "review-delete" | "review-unlink" | "review-recovery")) {
                                self.bound.clear(); self.grant = None; self.last_frame = None;
                                Self::clear_preview(ui);
                            }
                            self.view = Some(v.clone());
                        }
                        LateReview::Invalid => {
                            if p.write { self.uncertain_write(ui, &p); }
                            self.revoke_needed = true;
                        }
                    }
                } else if let Some(v) = v {
                    let edits_match = p.edits == Edits::read(ui);
                    if p.action == "check-reference" && (!edits_match
                        || !p.reference.as_ref().is_some_and(|t| self.reference_current(ui, t)
                            && self.view.as_ref().is_some_and(|old| reference_reply(old, &v, t)))) {
                        self.revoke_needed = true; self.status_display = Some(StatusDisplay::local(ui, "local_error"));
                    } else if p.action == "select-sync" && (!edits_match
                        || p.value != v.sync_index.to_string()
                        || !self.sync_selection_matches(ui, &p, &v)) {
                        self.revoke_needed = true; self.status_display = Some(StatusDisplay::local(ui, "local_error"));
                    } else if matches!(p.action.as_str(), "select-observation" | "clear-observation")
                        && !observation_reply(&p, &v) {
                        self.invalidate_observation(ui); self.revoke_needed = true; self.status_display = Some(StatusDisplay::local(ui, "local_error"));
                    } else if p.write && (!Self::write_ack(&p, &v) || (!edits_match && p.action != "add-clips")
                        || (p.storage_review.as_ref().is_some_and(|r| r.kind == "review-clear-cache")
                            && (self.busy() || self.review.is_some() || self.faulted || self.revoke_needed
                                || !self.view.as_ref().is_some_and(|old| Self::cache_ack(&p, old, &v))))) {
                        self.abandon_reply(&p, Some(&v)); self.uncertain_write(ui, &p); self.revoke_needed = true;
                    } else if !edits_match && !matches!(p.action.as_str(), "pause" | "resume" | "cancel-job" | "refresh" | "clear-observation") {
                        if p.action == "select-observation" { self.revoke_needed = true; }
                        self.abandon_reply(&p, Some(&v)); self.retire(); self.last_frame = None;
                        self.clear_review(ui); Self::clear_preview(ui); self.status_display = Some(StatusDisplay::local(ui, "local_error"));
                    } else if edits_match || p.action != "refresh" || !same_draft(&p.edits, &Edits::read(ui)) {
                        if p.write && !(p.storage_review.as_ref().is_some_and(|r| r.kind == "review-delete" && r.stage == 1)) {
                            self.mark_committed(&p);
                        }
                        if p.action == "ingest" {
                            self.recheck_basis = self.view.as_ref().zip(self.grant.as_ref())
                                .and_then(|(old, grant)| saved_recheck_basis(&p, old, &v, grant));
                            self.remember_ingest(ui, &p, &v);
                        }
                        if p.action == "save-annotation" { self.remember_annotation(&p, &v); }
                        if p.storage_review.as_ref().is_some_and(|r| r.kind == "review-clear-cache") {
                            if let Some(old) = self.view.clone() { self.clear_cache_session(ui, &p, &old); }
                        }
                        self.accept_view(ui, &v, &p);
                        if p.action == "check-reference" {
                            let key = if v.reference_pending == 0 { "local_ref_clear" } else { "local_ref_shared" };
                            self.status_display = Some(StatusDisplay::local(ui, key));
                        }
                        self.finish_annotation_reply(ui, &p);
                        if p.action == "add-clips" { self.finish_batch(ui, &p, &v); }
                        if p.action == "add-mask" { self.finish_mask(ui, &p); }
                        if p.storage_review.as_ref().is_some_and(|r|
                            matches!(r.kind.as_str(), "review-delete" | "review-unlink" | "review-recovery")
                            && !(r.kind == "review-delete" && r.stage == 1)) {
                            self.bound.clear(); self.grant = None; self.last_frame = None; Self::clear_preview(ui);
                        }
                        if p.action == "select-configuration" { self.restore_links(ui, &v); }
                        if p.action == "predict" {
                            let pred = v.extra.get("prediction");
                            let support = pred.and_then(|x| x.get("support")).and_then(Value::as_u64);
                            let label = pred.and_then(|x| x.get("label")).and_then(Value::as_array);
                            let status = pred.and_then(|x| x.get("status")).and_then(Value::as_str);
                            let s = ui.global::<Studio>();
                            if let (Some(count), Some(status)) = (support, status) {
                                let predicted = status == "predicted" && label.is_some_and(|a| a.len() == 3);
                                let names = label.map(|a| a.iter().filter_map(Value::as_str).filter_map(|id|
                                    v.catalog.iter().find(|r| r.detail == id).map(|r| r.title.as_str()))
                                    .collect::<Vec<_>>().join(" · ")).unwrap_or_default();
                                let lang = ui.global::<Desk>().get_lang();
                                self.prediction_supported = Some(predicted);
                                s.set_v_prediction_status(prediction_caption(lang, predicted));
                                s.set_v_prediction_label(if predicted { names.into() } else { "".into() });
                                s.set_v_prediction_support(count.to_string().into()); s.set_v_prediction_current(true);
                            } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                        }
                        if let Some((purpose, path, clip, hash)) = p.fingerprint.as_ref() {
                            let row = if *purpose == Purpose::Add { v.selected().map(|(_, r)| r) }
                                else { v.storage_items.iter().find(|r| r.title == *clip) };
                            if let Some(row) = row.filter(|r| r.path == *path && r.clip_sha256 == *hash && view::hex(&r.title,32))
                                .filter(|_| Self::write_ack(&p, &v)) {
                                let grant = Grant { context:p.context.clone(), clip:row.title.clone(),
                                    digest:hash.clone(), path:path.clone() };
                                self.bound.retain(|g| g.context != grant.context || g.clip != grant.clip);
                                if self.bound.len() < 256 { self.bound.push(grant.clone()); }
                                if v.selected().is_some_and(|(_, r)| r.title == grant.clip) {
                                    self.grant = Some(grant);
                                    ui.global::<Studio>().set_v_video_path(path.as_str().into());
                                }
                            } else { self.grant = None; self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                        }
                        self.view = Some(v.clone());
                        if p.action == "read-size" {
                            self.start_size_reply(ui, &p, &v);
                        } else if p.action == "analyze" {
                            let job = v.extra.get("job").cloned().and_then(|j| serde_json::from_value::<Job>(j).ok());
                            let id = job.as_ref().map(|j| j.job_id.clone()).filter(|id| view::hex(id, 32));
                            if !job.is_some_and(|j| self.start_decode(ui, j, None, false, p.visual_focus, p.trace_anchor)) {
                                if let Some(id) = id { self.release(p.context.clone(), p.epoch, p.edits.clone(), "cancel-job", id); }
                                else { self.revoke_needed = true; }
                                self.status_display = Some(StatusDisplay::local(ui, "local_error"));
                            }
                        } else if p.action == "seek" {
                            if let Some(seek) = self.seek.take() {
                                if let Some(raw) = v.extra.get("preview_job") {
                                    let job = serde_json::from_value::<Job>(raw.clone()).ok();
                                    let id = job.as_ref().map(|j| j.job_id.clone()).filter(|id| view::hex(id,32));
                                    let at = v.extra.get("preview_at_ms").and_then(Value::as_u64);
                                    let moment_request = seek.moment.is_some();
                                    let ok = if seek.cancelled { false } else if let Some(proof) = seek.moment.as_ref() {
                                        at == Some(proof.moment.frame_ms) && self.moment_preview_current(ui, proof)
                                            && job.is_some_and(|j| same_preview_scope(&j, &proof.evidence.job)
                                                && self.start_preview(ui, j, seek.position, at, true, p.visual_focus)
                                                && self.decode.as_mut().is_some_and(|d| {
                                                    d.moment_preview = Some(proof.clone()); true
                                                }))
                                    } else if seek.playback {
                                        !self.play_cancelled && job.is_some_and(|j| self.start_playback_reply(ui, &p, j, at))
                                    } else {
                                        job.is_some_and(|j| self.start_preview(ui, j, seek.position, at, false, p.visual_focus))
                                    };
                                    if !ok {
                                        if let Some(id) = id { self.release(p.context.clone(), p.epoch, p.edits.clone(), "finish-preview", id); }
                                        else { self.revoke_needed = true; }
                                        if seek.playback { self.play_state = if self.play_cancelled { 0 } else { 5 }; }
                                        if !seek.cancelled && moment_request { self.status_display = Some(retained_moment_notice(ui)); }
                                        else if !seek.cancelled && (!seek.playback || !self.play_cancelled) { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                                    }
                                } else {
                                    if seek.playback { self.play_state = 5; self.revoke_needed = true; }
                                    else if v.extra.contains_key("preview_at_ms") { self.revoke_needed = true; }
                                    if seek.moment.is_some() && !seek.cancelled { self.status_display = Some(retained_moment_notice(ui)); }
                                }
                            } else {
                                self.abandon_reply(&p, Some(&v));
                            }
                        } else if matches!(p.action.as_str(), "pause" | "resume") {
                            let expected = p.action == "pause";
                            let control = v.extra.get("job_control");
                            let matched = control.and_then(|c| c.get("paused")).and_then(Value::as_bool) == Some(expected)
                                && self.decode.as_ref().and_then(|d| d.job.as_ref()).is_some_and(|job|
                                    control.and_then(|c| c.get("job_id")).and_then(Value::as_str) == Some(job.job_id.as_str()));
                            if matched {
                                self.paused = expected;
                                if !expected { if let Some(d) = &self.decode { d.decoder.resume(); } }
                            } else { self.retire(); self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                        }
                    }
                } else {
                    self.abandon_reply(&p, None);
                    if p.write { self.uncertain_write(ui, &p); }
                    self.revoke_needed = true;
                }
            }
        }
        if self.revoke_needed && !self.faulted { self.fail_closed(ui); }
        self.poll_media(ui);
        if self.pending.is_none() && !self.revoke_needed && !self.faulted {
            // Bound UI work even when the decoder channel is full.
            for _ in 0..8 {
                let Some(d) = self.decode.as_ref() else { break; };
                if d.moment_preview.as_ref().is_some_and(|p| !self.moment_preview_current(ui, p)) {
                    self.retire(); self.last_frame = None; Self::clear_preview(ui);
                    self.status_display = Some(retained_moment_notice(ui)); break;
                }
                if d.epoch != self.epoch || active.as_ref() != Some(&d.context) || d.edits != Edits::read(ui) {
                    self.retire(); self.last_frame = None; Self::clear_preview(ui); self.status_display = Some(StatusDisplay::local(ui, "local_error")); break;
                }
                match self.decode.as_mut().and_then(|d| d.decoder.poll()) {
                    Some(DecoderEvent::Frame(frame)) => {
                        if self.decode.as_ref().is_some_and(|d| d.preview.is_none()
                            && d.moment_preview.as_ref().is_some_and(|p| frame.feature.at_ms != p.moment.frame_ms)) {
                            self.retire(); self.last_frame = None; Self::clear_preview(ui);
                            self.status_display = Some(retained_moment_notice(ui)); break;
                        }
                        let d = self.decode.as_mut().unwrap();
                        if let Some(sampler) = d.sampler.as_mut() {
                            if d.first_frame_ms.is_none() {
                                if frame.region_cue.is_some() || frame.patches != PatchCues::default() { self.retire(); self.status_display = Some(StatusDisplay::local(ui, "local_error")); break; }
                                d.first_frame_ms = Some(frame.feature.at_ms);
                            }
                            let at = frame.feature.at_ms;
                            let accepted = if let (Some(_), Some(job)) = (d.cue_scope, d.job.as_ref()) {
                                let rect = Rect { x:job.rect[0], y:job.rect[1], w:job.rect[2], h:job.rect[3] };
                                let trace = frame.center_trace.filter(|_| d.visual_focus.is_some());
                                sampler.push_with_trace(frame.feature, frame.region_cue, frame.patches, trace, rect)
                            } else {
                                sampler.push_with_patches(frame.feature, frame.region_cue, frame.patches)
                            };
                            if !accepted {
                                self.retire(); self.status_display = Some(StatusDisplay::local(ui, "local_error")); break;
                            }
                            if let Some(progress) = d.progress.as_mut() { progress.observe(at, self.paused); }
                        } else if d.preview.is_none() && frame.preview.is_some() {
                            d.feature = Some(frame.feature); d.preview = frame.preview;
                        }
                    }
                    Some(DecoderEvent::Finished) => {
                        let mut d = self.decode.take().unwrap();
                        if d.recheck.is_some_and(|serial| !self.recheck_live(ui, serial)) {
                            let id = d.job.as_ref().map(|j| j.job_id.clone()).unwrap_or_default();
                            self.release(d.context, d.epoch, d.edits, "cancel-job", id);
                            self.clear_cues(ui); Self::clear_preview(ui); break;
                        }
                        if let Some(sampler) = d.sampler.take() {
                            if let (Some(job), Some((processed, frames, cues, patches, traces))) = (d.job.as_ref(), sampler.finish_with_trace()) {
                                let mut payload = job.payload();
                                payload["complete"] = json!(true); payload["processed_frames"] = json!(processed);
                                payload["frames"] = json!(frames);
                                let wire_frames = payload["frames"].clone();
                                let times: Vec<u64> = frames.iter().map(|f| f.at_ms).collect();
                                let visual_current = self.visual_current(ui, d.visual_focus);
                                // Recheck the exact live analysis before retaining any local trace.
                                let trace_current = visual_current && self.cue_session_current(ui)
                                    && self.cue_session.as_ref().is_some_and(|s|
                                        Some(s.scope) == d.cue_scope && s.context == d.context && s.epoch == d.epoch
                                            && self.grant.as_ref() == Some(&s.grant)
                                            && s.job.job_id == job.job_id && s.trace_anchor == d.trace_anchor
                                            && same_preview_scope(&s.job, job));
                                if !self.submit(ui, worker, "ingest", "", payload, d.recheck.is_none(), None, Some(job.clone())) {
                                    self.release(d.context, d.epoch, d.edits, "cancel-job", job.job_id.clone()); self.status_display = Some(StatusDisplay::local(ui, "local_error"));
                                } else if let Some(p) = self.pending.as_mut() {
                                    p.recheck = d.recheck;
                                    p.visual_focus = d.visual_focus;
                                    p.ingest_wire = Some((processed, wire_frames));
                                    p.ingest_times = times;
                                    p.ingest_metrics = frames.iter().map(|f| (f.change_milli, f.dx, f.dy)).collect();
                                    p.cue_scope = d.cue_scope;
                                    p.ingest_first_ms = d.first_frame_ms;
                                    p.trace_anchor = d.trace_anchor;
                                    p.ingest_cues = if visual_current { cues } else { vec![None; p.ingest_times.len()] };
                                    p.ingest_patches = if visual_current { patches } else { vec![PatchCues::default(); p.ingest_times.len()] };
                                    p.ingest_traces = if trace_current { traces } else { vec![None; p.ingest_times.len()] };
                                }
                            } else {
                                let id = d.job.as_ref().map(|j| j.job_id.clone()).unwrap_or_default();
                                self.release(d.context, d.epoch, d.edits, "cancel-job", id); self.status_display = Some(StatusDisplay::local(ui, "local_error"));
                            }
                        } else {
                            let id = d.job.as_ref().map(|j| j.job_id.clone()).filter(|id| view::hex(id,32));
                            let moment_request = d.moment_preview.is_some();
                            let visual_current = self.visual_current(ui, d.visual_focus);
                            if !visual_current {
                                if let Some(id) = id { self.release(d.context, d.epoch, d.edits, "finish-preview", id); }
                                else { self.revoke_needed = true; }
                                Self::clear_preview(ui); break;
                            }
                            if let (Some(job), Some(feature), Some(image), Some(_)) =
                                (d.job.take(), d.feature.take(), d.preview.take(), id.as_ref()) {
                                self.preview_result = Some(PreviewResult { context:d.context.clone(), epoch:d.epoch,
                                    edits:d.edits.clone(), job, feature, image, moment:d.moment_preview.take(), visual_focus:d.visual_focus });
                            } else if moment_request { self.status_display = Some(retained_moment_notice(ui)); } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                            if let Some(id) = id { self.release(d.context, d.epoch, d.edits, "finish-preview", id); }
                            else { self.revoke_needed = true; }
                        }
                        break;
                    }
                    Some(DecoderEvent::Failed(reason)) => {
                        // A terminal event already joined the decoder and child processes.
                        let analysis = self.decode.as_ref().is_some_and(|d| d.sampler.is_some());
                        let moment_request = self.decode.as_ref().is_some_and(|d| d.moment_preview.is_some());
                        if let Some(d) = self.decode.take() { self.finish_decoder(d); }
                        self.last_frame = None; Self::clear_preview(ui);
                        if analysis && matches!(reason, "timeout" | "decode_limit") {
                            self.status_display = Some(StatusDisplay::limit(ui, reason == "timeout"));
                        } else if moment_request { self.status_display = Some(retained_moment_notice(ui)); } else { self.status_display = Some(StatusDisplay::local(ui, "local_error")); }
                        break;
                    }
                    None => break,
                }
            }
        }
        if self.revoke_needed && !self.faulted { self.fail_closed(ui); }
        // The shell owns the shared worker lifecycle. It cancels once after
        // revoke_required() and then calls engine_revoked(); other workers may
        // remain alive while this window continues.
        self.send_release(ui, worker);
        if let Some((ctx, epoch)) = self.refresh_after_release.as_ref() {
            if self.faulted || self.revoke_needed || *epoch != self.epoch
                || self.context.as_ref() != Some(ctx) || active.as_ref() != Some(ctx)
            {
                self.refresh_after_release = None;
            }
        }
        // Clearing a stale selection is read-only. Never interrupt a submitted write
        // or use an old receipt to authorize a new action.
        if self.observation_clear_needed && self.pending.is_none() && self.releases.is_empty()
            && self.decode.is_none() && self.retiring.is_empty() && self.probe.is_none()
            && self.retiring_probes.is_empty() && self.play_decode.is_none() && self.playback.is_none()
            && !self.faulted && !self.revoke_needed && !self.needs_enter && !worker.busy()
            && self.context.is_some() && self.context == active {
            if self.view.as_ref().is_some_and(|v| v.observation_index >= 0) {
                if !self.submit(ui, worker, "clear-observation", "", json!({}), false, None, None) {
                    self.revoke_needed = true;
                }
            } else { self.observation_clear_needed = false; }
        }
        if self.refresh_after_release.is_some() && self.pending.is_none() && self.releases.is_empty()
            && self.decode.is_none() && self.retiring.is_empty() && self.probe.is_none()
            && self.retiring_probes.is_empty() && self.play_decode.is_none() && self.playback.is_none()
            && self.review.is_none() && !self.needs_enter && !worker.busy()
        {
            self.refresh_after_release = None;
            if self.submit(ui, worker, "refresh", "", json!({}), false, None, None) {
                self.availability_refresh_id = self.pending.as_ref().map(|p| p.id);
            } else { self.revoke_needed = true; }
        }
        if !self.faulted && self.needs_enter && self.pending.is_none() && self.releases.is_empty() && self.retiring.is_empty()
            && !self.revoke_needed && !worker.busy() && self.context.is_some() {
            self.needs_enter = false;
            let _ = self.submit(ui, worker, "leave", "", json!({}), false, None, None);
        }
        self.render_analysis_progress(ui);
        if self.context.is_some() && self.context == active {
            let lang = ui.global::<Desk>().get_lang();
            if self.locale_lang != Some(lang) {
                if let Some(v) = self.view.as_ref() { v.paint_locale(ui); }
                self.locale_lang = Some(lang);
            }
            let s = ui.global::<Studio>();
            if s.get_v_prediction_current() {
                if let Some(supported) = self.prediction_supported {
                    let caption = prediction_caption(ui.global::<Desk>().get_lang(), supported);
                    if s.get_v_prediction_status() != caption { s.set_v_prediction_status(caption); }
                }
            } else { self.prediction_supported = None; }
            let s = ui.global::<Studio>();
            if let Some((ctx, draft)) = self.completed_batch.as_ref() {
                if self.context.as_ref() == Some(ctx) && batch_draft(ui) == *draft {
                    s.set_v_batch_paths("".into());
                    self.completed_batch = None;
                }
            }
            self.render_batch(ui);
            self.render_moments(ui);
            self.render_sync(ui);
            self.render_recheck(ui, worker.busy());
            if let Some(base) = &self.baseline {
                self.dirty = !same_draft(base, &Edits::read(ui)) || !batch_draft(ui).is_empty();
            }
            self.publish_sync_selection(ui);
            s.set_v_busy(self.busy()); s.set_v_paused(self.paused);
            s.set_v_can_pause(self.decode.as_ref().is_some_and(|d| d.sampler.is_some()) && !self.paused && self.pending.is_none());
            s.set_v_can_resume(self.decode.as_ref().is_some_and(|d| d.sampler.is_some()) && self.paused && self.pending.is_none());
            s.set_v_can_cancel(self.decode.is_some() && self.pending.is_none());
            let busy = self.busy();
            if let Some(v) = &self.view {
                let evidence = v.selected_evidence.as_ref();
                let proven = evidence.is_some_and(|e| self.review_current(ui, v, &e.proposal_id));
                s.set_v_can_review(proven);
                s.set_v_can_confirm(proven && evidence.is_some_and(|e| e.can_confirm));
                s.set_v_can_correct(proven && evidence.is_some_and(|e| e.can_correct));
                s.set_v_can_edit(v.can_edit && !busy);
                s.set_v_can_analyze(v.can_analyze && self.grant.is_some() && tools().is_some()
                    && !busy && !mask_pending(&Edits::read(ui)));
                s.set_v_can_configure(v.can_configure && !busy);
                s.set_v_can_transfer(v.can_transfer && !busy); s.set_v_can_relink(v.can_relink && !busy);
                let known = usize::try_from(v.storage_index).ok().and_then(|i| v.storage_items.get(i))
                    .is_some_and(view::storage_known);
                s.set_v_can_unlink(known && v.cleanup_allowed() && v.can_unlink && !busy);
                s.set_v_can_clear_cache(known && v.cleanup_allowed() && v.can_clear_cache && !busy);
                s.set_v_can_delete_original(known && v.cleanup_allowed() && v.can_delete_original && !busy);
            }
            let current = Edits::read(ui);
            if self.review.as_ref().is_some_and(|r| r.edits != current) {
                if let Some(r) = self.review.take() { self.release(r.context, r.epoch, r.edits, "cancel-review", r.token); }
                self.clear_review(ui);
            }
            if self.last_frame.is_none() || self.shown_moment.as_ref().is_some_and(|p| !self.moment_preview_current(ui, p)) {
                self.clear_shown_moment(ui);
                s.set_v_prediction_current(false);
            }
            if self.last_frame.as_ref().is_some_and(|(_,_,e)| *e != current) {
                self.last_frame = None; Self::clear_preview(ui); s.set_v_prediction_current(false);
            }
            s.set_v_can_compose(!busy && !self.view.as_ref().is_some_and(View::mapping_read_only)
                && self.links.iter().any(Option::is_some));
            s.set_v_can_predict(!busy && !mask_pending(&current) && self.last_frame.is_some() && self.grant.is_some());
            if !s.get_v_trust_import() { self.trust_path = None; }
            else if self.trust_path.as_ref().is_some_and(|p| *p != current.transfer_path) {
                s.set_v_trust_import(false); self.trust_path = None;
            } else if self.trust_path.is_none() { self.trust_path = Some(current.transfer_path.clone()); }
            let query_changed = self.view.as_ref().is_some_and(|v| !v.mapping_read_only() &&
                v.extra.get("catalog_query").and_then(Value::as_str) != Some(current.catalog_query.as_str()));
            if query_changed && !self.faulted && !busy && self.review.is_none() && !worker.busy() {
                let _ = self.submit(ui, worker, "refresh", "", json!({}), false, None, None);
            }
            self.render_media(ui);
            let lang = ui.global::<Desk>().get_lang();
            let review_render = self.review.as_ref().and_then(|r| {
                if r.epoch != self.epoch || self.context.as_ref() != Some(&r.context)
                    || Context::read(ui).as_ref() != Some(&r.context) || r.edits != current
                    || !r.controls_match(ui) { return None; }
                let d = r.display.as_ref()?;
                d.present(ui, r.storage.as_ref()).filter(|text| !text.is_empty())
            });
            if self.review.is_some() && review_render.is_none() {
                if let Some(r) = self.review.take() {
                    if view::hex(&r.token, 32) {
                        self.release(r.context, r.epoch, r.edits, "cancel-review", r.token);
                    } else { self.revoke_needed = true; }
                }
                self.clear_review(ui);
                self.status_display = Some(StatusDisplay::local(ui, "local_error"));
            } else if let Some(text) = review_render {
                if let Some(d) = self.review.as_mut().and_then(|r| r.display.as_mut()) {
                    if text != d.shown { s.set_v_review_detail(text.as_str().into()); d.shown = text; }
                }
            }
            if !self.progress_presented {
                if let Some(display) = self.progress_display.as_mut() {
                    if s.get_v_progress_label().as_str() == display.shown {
                        if let Some(text) = display.render(lang) {
                            if text != display.shown { s.set_v_progress_label(text.as_str().into()); display.shown = text; }
                        }
                    } else { self.progress_display = None; }
                }
            }
            if let Some(display) = self.status_display.as_mut() {
                if display.still_shown(s.get_v_status().as_str()) {
                    if let Some(text) = display.render(lang) {
                        if text != display.shown { s.set_v_status(text.as_str().into()); display.shown = text; }
                    }
                } else { self.status_display = None; }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    // OpenAI-Codex_RecoveryViewAS: Recovery may retain journal entries after revocation.
    #[test]
    fn recovery_uncertainty_does_not_authorize_another_operation() {
        let token = "c".repeat(32);
        let intent = "d".repeat(32);
        let value = recovery_fixture();
        let old = View::parse(value.clone()).unwrap();
        let mut p = pending_review("confirm-review", true);
        let st = VideoHost::storage_challenge(&old, &p.context, "review-recovery", &intent, None).unwrap();
        p.confirmation = Some("review-recovery".into());
        p.value = token;
        p.storage_review = Some(st);
        let mut reply = value;
        reply.as_object_mut().unwrap().remove("confirmation");
        reply["status_code"] = json!("save_uncertain");
        reply["status"] = json!(video_word(0, "m_save_uncertain").unwrap());
        reply["manual_recovery_required"] = json!(true);
        reply["review_stage"] = json!(0);
        for key in ["review_kind", "review_token", "review_path", "review_detail"] {
            reply[key] = json!("");
        }
        for key in ["can_edit", "can_analyze", "can_pause", "can_resume", "can_cancel",
            "can_review", "can_configure", "can_transfer", "can_relink", "can_unlink",
            "can_clear_cache", "can_delete_original", "region_authorized"] {
            reply[key] = json!(false);
        }
        let fresh = View::parse(reply.clone()).unwrap();
        assert!(verified_storage_uncertain(&p, &old, &fresh, true));
        assert!(fresh.recovery_choice().is_none());
        for code in ["recovery_required", "committed_stage_retained"] {
            reply["status_code"] = json!(code);
            let other = View::parse(reply.clone()).unwrap();
            assert!(!verified_storage_uncertain(&p, &old, &other, true));
            assert!(StatusDisplay::from_view(&other, 0, "confirm-review").is_none());
        }
    }

    // OpenAI-Codex_RecoveryViewAS: The warning survives revocation without restoring a ticket.
    #[test]
    fn storage_uncertainty_requires_current_bound_confirmation() {
        let token = "c".repeat(32);
        let mut p = pending_review("confirm-review", true);
        p.confirmation = Some("review-delete".into());
        p.value = token.clone();
        p.storage_review = Some(StorageReview {
            kind:"review-delete".into(), clip:"a".repeat(32), path:fixture_clip_path().into(), // OpenAI-Codex_StringAT
            digest:"e".repeat(64), index:0, stage:2, token:token.clone(),
            recovery:None, area_revision:None,
        });
        let old = View::parse(storage_value(2, &token)).unwrap();
        let mut reply = storage_value(2, &token);
        reply.as_object_mut().unwrap().remove("confirmation");
        reply["status_code"] = json!("save_uncertain");
        reply["manual_recovery_required"] = json!(true);
        reply["review_stage"] = json!(0);
        for key in ["review_kind", "review_token", "review_path", "review_detail"] {
            reply[key] = json!("");
        }
        for key in ["can_edit", "can_analyze", "can_pause", "can_resume", "can_cancel",
            "can_review", "can_configure", "can_transfer", "can_relink", "can_unlink",
            "can_clear_cache", "can_delete_original", "region_authorized"] {
            reply[key] = json!(false);
        }
        for lang in 0..5 {
            p.lang = lang;
            reply["status"] = json!(video_word(lang, "m_save_uncertain").unwrap());
            let fresh = View::parse(reply.clone()).unwrap();
            assert!(verified_storage_uncertain(&p, &old, &fresh, true));
            assert!(!verified_storage_uncertain(&p, &old, &fresh, false));
            let display = StatusDisplay::from_view(&fresh, lang, &p.action).unwrap();
            for next in 0..5 {
                assert_eq!(display.render(next).as_deref(), video_word(next, "m_save_uncertain"));
            }
            assert!(!display.still_shown("changed"));
        }
        let fresh = View::parse(reply.clone()).unwrap();
        p.value = "d".repeat(32);
        assert!(!verified_storage_uncertain(&p, &old, &fresh, true));
        p.value = token;
        p.action = "export".into();
        assert!(!verified_storage_uncertain(&p, &old, &fresh, true));
        p.action = "confirm-review".into();
        for (key, value) in [("can_edit", json!(true)), ("manual_recovery_required", json!(false)),
            ("review_stage", json!(1)), ("status", json!("unverified")),
            ("status_code", json!("recovery_required"))] {
            let mut altered = reply.clone();
            altered[key] = value;
            assert!(!View::parse(altered).is_some_and(|v| verified_storage_uncertain(&p, &old, &v, true)));
        }
        let mut altered = reply;
        altered["storage_items"][0]["clip_sha256"] = json!("f".repeat(64));
        assert!(!View::parse(altered).is_some_and(|v| verified_storage_uncertain(&p, &old, &v, true)));
    }

    #[test]
    fn recheck_uses_only_the_saved_numeric_batch_and_its_proposals() {
        let (mut p, old, mut saved, grant) = decoded_fixture();
        p.ingest_wire = Some((2, json!([{"at_ms":100},{"at_ms":200}])));
        saved.extra.insert("can_recheck".into(), json!(true));
        saved.extra.insert("ingested".into(), json!(1));
        saved.observations.push(view::Entry { title:"c".repeat(32), detail:"100 ms · object".into(), status:"Pending review".into() });
        let basis = saved_recheck_basis(&p, &old, &saved, &grant).unwrap();
        let mut wrong = saved.clone();
        wrong.extra.remove("can_recheck");
        assert!(saved_recheck_basis(&p, &old, &wrong, &grant).is_none());
        wrong = saved.clone(); wrong.observations[0].detail = "101 ms · object".into();
        assert!(saved_recheck_basis(&p, &old, &wrong, &grant).is_none());

        p.recheck = Some(0); p.write = false;
        p.job.as_mut().unwrap().job_id = "2".repeat(32);
        let mut checked = saved.clone();
        checked.extra.insert("review_only".into(), json!(true));
        checked.extra.insert("ingested".into(), json!(0));
        checked.extra.insert("verified_proposals".into(), json!(["c".repeat(32)]));
        let (decoded, reviews) = rechecked_evidence(&p, &saved, &checked, &grant, &basis).unwrap();
        assert_eq!(decoded.len(), 2); assert_eq!(reviews.len(), 1);
        assert_eq!(reviews[0].at_ms, 100);
        checked.extra.insert("verified_proposals".into(), json!([]));
        assert!(rechecked_evidence(&p, &saved, &checked, &grant, &basis).unwrap().1.is_empty());
        checked.extra.insert("verified_proposals".into(), json!(["d".repeat(32)]));
        assert!(rechecked_evidence(&p, &saved, &checked, &grant, &basis).is_none());
        checked.extra.insert("verified_proposals".into(), json!(["c".repeat(32)]));
        p.ingest_wire.as_mut().unwrap().1[0]["at_ms"] = json!(101);
        assert!(rechecked_evidence(&p, &saved, &checked, &grant, &basis).is_none());
        p.ingest_wire = Some(basis.wire.clone());
        p.job.as_mut().unwrap().authorization_id = "9".repeat(32);
        assert!(rechecked_evidence(&p, &saved, &checked, &grant, &basis).is_none());
        p.job.as_mut().unwrap().authorization_id = basis.job.authorization_id.clone();
        p.epoch += 1;
        assert!(rechecked_evidence(&p, &saved, &checked, &grant, &basis).is_none());
    }

    #[test]
    fn visual_replies_cannot_rebind_after_blur_or_refocus() {
        // Blur before the analyze reply, during decode, or before the ingest reply.
        for blur_phase in 0..3 {
            let mut host = VideoHost::default();
            let mut analyze = pending_review("analyze", false);
            analyze.visual_focus = Some(host.recheck_serial);
            assert!(visual_generation_current(analyze.visual_focus, host.recheck_serial, true));
            assert!(!visual_generation_current(analyze.visual_focus, host.recheck_serial, false));
            if blur_phase == 0 { host.invalidate_recheck_serial(); }
            let decode_focus = analyze.visual_focus;
            if blur_phase == 1 { host.invalidate_recheck_serial(); }
            let mut ingest = pending_review("ingest", true);
            ingest.visual_focus = decode_focus;
            if blur_phase == 2 {
                assert!(visual_generation_current(ingest.visual_focus, host.recheck_serial, true));
                host.invalidate_recheck_serial();
            }
            // Refocus cannot renew the original request, decoder or ingest.
            assert!(!visual_generation_current(analyze.visual_focus, host.recheck_serial, true));
            assert!(!visual_generation_current(decode_focus, host.recheck_serial, true));
            assert!(!visual_generation_current(ingest.visual_focus, host.recheck_serial, true));
            for action in ["seek", "select-clip"] {
                let mut late = pending_review(action, false);
                late.visual_focus = analyze.visual_focus;
                assert!(!visual_generation_current(late.visual_focus, host.recheck_serial, true));
            }
            assert!(!visual_generation_current(None, host.recheck_serial, true));
            let recheck = Some(host.recheck_serial);
            assert!(visual_generation_current(recheck, host.recheck_serial, true));
            host.invalidate_recheck_serial();
            assert!(!visual_generation_current(recheck, host.recheck_serial, true));
        }
    }

    #[test]
    fn repeated_blur_invalidates_each_recheck_generation() {
        let mut host = VideoHost::default();
        let first = host.recheck_serial;
        host.invalidate_recheck_serial();
        let second = host.recheck_serial;
        host.invalidate_recheck_serial();
        assert_ne!(first, host.recheck_serial); assert_ne!(second, host.recheck_serial);
        host.recheck_serial = u64::MAX;
        host.invalidate_recheck_serial();
        assert!(host.revoke_needed);
    }

    #[test]
    fn recheck_flags_require_exact_types_and_unique_ids() {
        let mut raw = storage_value(1, &"c".repeat(32));
        raw["status_code"] = json!("ready");
        raw.as_object_mut().unwrap().remove("confirmation");
        raw["can_recheck"] = json!(true);
        assert!(View::parse(raw.clone()).unwrap().can_recheck());
        for bad in [json!(false), json!(1), json!("true"), Value::Null] {
            let mut invalid = raw.clone(); invalid["can_recheck"] = bad;
            assert!(View::parse(invalid).is_none());
        }
        raw.as_object_mut().unwrap().remove("can_recheck");
        raw["status_code"] = json!("analyzed"); raw["review_only"] = json!(true);
        raw["ingested"] = json!(0); raw["verified_proposals"] = json!(["c".repeat(32)]);
        assert!(View::parse(raw.clone()).is_some());
        raw["verified_proposals"] = json!(["c".repeat(32), "c".repeat(32)]);
        assert!(View::parse(raw).is_none());
    }

    #[test]
    fn export_outcomes_and_interval_follow_verified_language() {
        let mut v = storage_fixture(1, &"c".repeat(32));
        for lang in 0..5 {
            v.status_code = view::StatusCode::ExportUnbound;
            v.status = video_word(lang, "m_export_unbound").unwrap().into();
            assert!(verified_export_unbound(&v, lang, "export"));
            assert!(!verified_export_unbound(&v, lang, "save"));
            v.status.push('!');
            assert!(!verified_export_unbound(&v, lang, "export"));
            v.status_code = view::StatusCode::Saved;
            v.status = video_word(lang, "m_export_portable").unwrap().into();
            assert_eq!(StatusDisplay::from_view(&v, lang, "export").unwrap().key, "m_export_portable");
            assert!(StatusDisplay::from_view(&v, lang, "save").is_none());
            assert!(!verified_export_unbound(&v, lang, "export"));
        }
        let display = StatusDisplay { key: "local_interval", counts: None, shown: String::new() };
        let initial_english = display.render(0).unwrap();
        assert!(initial_english.starts_with("Use ASCII milliseconds"));
        assert_eq!(display.render(1).as_deref(), Some(initial_english.as_str()));
        assert!(display.render(2).unwrap().contains("請用"));
        assert!(display.render(3).unwrap().contains("請使用"));
        let simplified = display.render(4).unwrap();
        assert!(simplified.starts_with("请使用"));
        assert_ne!(simplified, initial_english);
        assert_eq!(display.render(0).as_deref(), Some(initial_english.as_str()));
    }

    #[test]
    fn manual_link_ids_allow_dots_only_for_objects_and_cards() {
        for kind in ["binding_id", "object_id", "card_id"] {
            assert!(valid_link_id(kind, "A_1-2"));
            assert!(valid_link_id(kind, &"a".repeat(96)));
            for id in ["", ".name", "_name", "-name", "a/b", "a b", "a\nb", "é"] {
                assert!(!valid_link_id(kind, id));
            }
            assert!(!valid_link_id(kind, &"a".repeat(97)));
        }
        assert!(!valid_link_id("binding_id", "item.v1"));
        for kind in ["object_id", "card_id"] {
            assert!(valid_link_id(kind, "item.v1"));
            assert!(valid_link_id(kind, &format!("a.{}", "b".repeat(62))));
            assert!(!valid_link_id(kind, &format!("a.{}", "b".repeat(63))));
        }
        assert!(!valid_link_id("other", "item"));
    }
    #[test]
    fn progress_binding_cannot_cross_grants_scopes_revisions_or_deadlines() {
        let now = Instant::now();
        let context = Context { root:"root".into(), index:0, game:"a".repeat(32) };
        let grant = Grant { context, clip:"b".repeat(32), digest:"c".repeat(64), path:"source".into() };
        let scope = RegionScope { session:1, authorization:2 };
        let binding = ProgressBinding { grant:grant.clone(), scope, revision:3,
            deadline:now + Duration::from_secs(1) };
        assert!(progress_binding_matches(&binding, &grant, scope, 3, now));
        let mut other = grant.clone(); other.path.push('x');
        assert!(!progress_binding_matches(&binding, &other, scope, 3, now));
        assert!(!progress_binding_matches(&binding, &grant, RegionScope { session:2, ..scope }, 3, now));
        assert!(!progress_binding_matches(&binding, &grant, RegionScope { authorization:0, ..scope }, 3, now));
        assert!(!progress_binding_matches(&binding, &grant, scope, 4, now));
        assert!(!progress_binding_matches(&binding, &grant, scope, 3, binding.deadline));
    }

    #[test]
    fn select_sync_allows_only_loss_of_the_bound_frame() {
        let observed = View::parse(observation_fixture(0)).unwrap();
        let mut old = sync_fixture(0, false);
        old.observations = observed.observations;
        old.observation_index = 0; old.selected_evidence = observed.selected_evidence;
        old.sync_projection.as_mut().unwrap()[0].frame = Some(200);
        old.sync_maps = old.sync_rows(0, true);
        assert!(old.sync_projection_valid());
        let mut fresh = old.clone();
        fresh.observation_index = -1; fresh.selected_evidence = None;
        fresh.sync_projection.as_mut().unwrap()[0].frame = None;
        fresh.sync_maps = fresh.sync_rows(0, true);
        assert!(old.sync_evidence_dropped(&fresh));
        assert!(!old.same_sync_content(&fresh));
        let mut wrong = fresh.clone(); wrong.sync_projection.as_mut().unwrap()[0].frame = Some(201);
        assert!(!old.sync_evidence_dropped(&wrong));
        let mut wrong = fresh.clone(); wrong.sync_projection.as_mut().unwrap()[0].anchors = Some([201,300]);
        assert!(!old.sync_evidence_dropped(&wrong));
        let mut wrong = fresh.clone(); wrong.sync_projection.as_mut().unwrap()[0].source = "f".repeat(32);
        assert!(!old.sync_evidence_dropped(&wrong));
        let mut wrong = fresh; wrong.can_configure = false;
        assert!(!old.sync_evidence_dropped(&wrong));
    }

    // OpenAI-Codex_SyncViewAL: Duplicate legacy IDs remain inspectable only without capabilities.
    #[test]
    fn duplicate_sync_ids_are_read_only_and_never_estimated() {
        let mut v = sync_fixture(0, true);
        v.status_code = view::StatusCode::MappingReadOnly;
        v.status = view::MAPPING_READ_ONLY_WORDS[0].into();
        v.can_configure = false;
        for row in v.sync_projection.as_mut().unwrap() {
            row.id = "Legacy_Sync".into(); row.kind = view::SyncKind::ReadOnly;
            row.anchors = None; row.interval = None; row.frame = None;
        }
        v.sync_maps = v.sync_rows(0, true);
        assert!(v.sync_projection_valid());
        assert!(v.mapping_action("select-sync", "1"));
        assert!(!v.mapping_action("correct-sync", "Legacy_Sync"));
        let mut wrong = v.clone(); wrong.can_configure = true;
        assert!(!wrong.sync_projection_valid());
        let mut wrong = v.clone(); wrong.sync_projection.as_mut().unwrap()[1].anchors = Some([200,300]);
        assert!(!wrong.sync_projection_valid());
        let mut wrong = v; wrong.sync_projection.as_mut().unwrap()[1].source = "Clip-A".into();
        assert!(!wrong.sync_projection_valid());
    }

    #[test]
    fn area_review_rejects_changed_shape_and_preserves_localized_values() {
        let path = if cfg!(windows) { r"C:\local\clip.mp4" } else { "/local/clip.mp4" };
        let game = "b".repeat(32); let clip = "a".repeat(32); let sha = "e".repeat(64); let token = "c".repeat(32);
        let games = ["Game", "Game", "遊戲", "遊戲", "游戏"];
        let clips = ["Clip", "Clip", "片段", "片段", "片段"];
        let sources = ["Source path", "Source path", "來源路徑", "來源路徑", "来源路径"];
        let starts = ["Start (ms)", "Start (ms)", "開始（毫秒）", "開始（毫秒）", "开始（毫秒）"];
        let ends = ["End (ms)", "End (ms)", "結束（毫秒）", "結束（毫秒）", "结束（毫秒）"];
        let regions = ["Region (left, top, right, bottom)", "Region (left, top, right, bottom)",
            "區域（左、上、右、下）", "區域（左、上、右、下）", "区域（左、上、右、下）"];
        let masks = ["Masks (left, top, right, bottom)", "Masks (left, top, right, bottom)",
            "遮罩（左、上、右、下）", "遮罩（左、上、右、下）", "遮罩（左、上、右、下）"];
        for lang in 0..5 {
            let i = lang as usize;
            let mut v = storage_fixture(1, &token);
            v.extra.insert("confirmation".into(), json!({"kind":"review-area","token":token,
                "details":{"game_id":game,"clip_id":clip,"clip_sha256":sha,"path":path,
                    "start_ms":0,"end_ms":1000,"rect":[1,2,30,40],"masks":[[3,4,5,6]]}}));
            v.extra.insert("review_kind".into(), json!("area"));
            v.extra.insert("review_path".into(), json!(path));
            let raw = format!("{}: {game}\n{}: {clip}\n{}: {path}\nSHA-256: {sha}\n{}: 0\n{}: 1000\n{}: (1, 2, 31, 42)\n{}: 1\n1. (3, 4, 8, 10)",
                games[i], clips[i], sources[i], starts[i], ends[i], regions[i], masks[i]);
            v.extra.insert("review_detail".into(), json!(raw));
            let display = ReviewDisplay::from_view(&v, lang, None).unwrap();
            assert_eq!(display.wire(lang).as_deref(), Some(raw.as_str()));
            let mut wrong = v.clone();
            wrong.extra.get_mut("confirmation").unwrap()["details"]["masks"] = json!([[0,0,5,6]]);
            assert!(ReviewDisplay::from_view(&wrong, lang, None).is_none());
            let mut wrong = v; wrong.extra.insert("review_detail".into(), json!(format!("{raw}\nextra")));
            assert!(ReviewDisplay::from_view(&wrong, lang, None).is_none());
        }
    }

    // OpenAI-Codex_SyncViewAL: Check service wire text independently for all five locales.
    #[test]
    fn cache_review_requires_exact_localized_details_and_metadata() {
        let heads = ["Clear in-memory cache", "Clear in-memory cache", "清除記憶體快取", "清除記憶體快取", "清除内存缓存"];
        let stages = ["Confirmation stage", "Confirmation stage", "確認階段", "確認階段", "确认阶段"];
        let sources = ["Source path", "Source path", "來源路徑", "來源路徑", "来源路径"];
        let bytes = ["Bytes", "Bytes", "位元組", "位元組", "字节"];
        let refs = ["References", "References", "參照數", "參照數", "引用数"];
        let effects = [
            "This only clears session memory. It does not free disk space or delete the original video.",
            "This only clears session memory. It does not free disk space or delete the original video.",
            "此操作只清除工作階段記憶體，不會釋放磁碟空間或刪除原片。",
            "此操作只清除工作階段記憶體，不會釋放磁碟空間或刪除原始影片。",
            "此操作只清除会话内存，不会释放磁盘空间或删除原始视频。"];
        let token = "c".repeat(32);
        let st = StorageReview { kind:"review-clear-cache".into(), clip:"a".repeat(32),
            path:fixture_clip_path().into(), digest:"e".repeat(64), index:0, stage:1,
            token:token.clone(), recovery:None, area_revision:None };
        for lang in 0..5 {
            let i = lang as usize;
            let mut v = storage_fixture(1, &token);
            let confirmation = v.extra.get_mut("confirmation").unwrap();
            confirmation["kind"] = json!("review-clear-cache");
            v.extra.insert("review_kind".into(), json!("clear_cache"));
            let raw = format!("{}\n{}: 1\n{}: {}\nSHA-256: {}\n{}: 42\n{}: 1\n{}",
                heads[i], stages[i], sources[i], st.path, st.digest, bytes[i], refs[i], effects[i]);
            v.extra.insert("review_detail".into(), json!(raw));
            let display = ReviewDisplay::from_view(&v, lang, Some(&st)).unwrap();
            assert_eq!(display.wire(lang).as_deref(), Some(raw.as_str()));
            for key in ["review_detail", "review_token", "review_path", "review_kind", "review_stage"] {
                let mut missing = v.clone(); missing.extra.remove(key);
                assert!(ReviewDisplay::from_view(&missing, lang, Some(&st)).is_none(), "{key}");
                let mut changed = v.clone(); changed.extra.insert(key.into(), json!("tampered"));
                assert!(ReviewDisplay::from_view(&changed, lang, Some(&st)).is_none(), "{key}");
            }
            assert!(ReviewDisplay::from_view(&v, 5, Some(&st)).is_none());
            v.extra.insert("review_detail".into(), json!(""));
            assert!(ReviewDisplay::from_view(&v, lang, Some(&st)).is_none());
        }
    }

    #[test]
    fn recovery_review_preserves_stage_paths_and_unknown_counts_in_each_language() {
        let stages = ["Confirmation stage", "Confirmation stage", "確認階段", "確認階段", "确认阶段"];
        let sources = ["Source path", "Source path", "來源路徑", "來源路徑", "来源路径"];
        let bytes = ["Bytes", "Bytes", "位元組", "位元組", "字节"];
        let refs = ["References", "References", "參照數", "參照數", "引用数"];
        let unknown = ["Unknown", "Unknown", "未知", "未知", "未知"];
        let heads = ["Restore pending operation", "Restore pending operation", "還原未完成操作", "還原未完成操作", "恢复未完成操作"];
        let staging = ["Staging path", "Staging path", "暫存路徑", "暫存路徑", "暂存路径"];
        let prepared = ["Prepared", "Prepared", "已準備", "已準備", "已准备"];
        let staged = ["Staged", "Staged", "已暫存", "已暫存", "已暂存"];
        let effects = [
            "This may cancel a prepared operation or restore a staged original. No file will be deleted.",
            "This may cancel a prepared operation or restore a staged original. No file will be deleted.",
            "這可能會取消已準備的操作或還原已暫存的原片，不會刪除檔案。",
            "這可能會取消已準備的操作或還原已暫存的原始影片，不會刪除檔案。",
            "这可能会取消已准备的操作或恢复已暂存的原始视频，不会删除文件。"];
        for (state, proof_state) in [("prepared", view::RecoveryState::Prepared), ("staged", view::RecoveryState::Staged)] {
            for lang in 0..5 {
                let i = lang as usize;
                let mut raw = recovery_fixture();
                raw["storage_recoveries"][0]["state"] = json!(state);
                raw["confirmation"]["details"]["intent_state"] = json!(state);
                let path = raw["review_path"].as_str().unwrap().to_owned();
                let stage_path = raw["confirmation"]["details"]["staging_path"].as_str().unwrap().to_owned();
                let st = StorageReview { kind:"review-recovery".into(), clip:"a".repeat(32),
                    path:path.clone(), digest:"e".repeat(64), index:0, stage:1, token:"c".repeat(32),
                    recovery:Some(RecoveryProof { id:"d".repeat(32), state:proof_state, staging:stage_path.clone() }), area_revision:None };
                let label = if state == "prepared" { prepared[i] } else { staged[i] };
                let text = format!("{}\n{}: 1\n{}: {path}\nSHA-256: {}\n{}: {}\n{}: {}\n{}: {stage_path}\n{label}\n{}",
                    heads[i], stages[i], sources[i], st.digest, bytes[i], unknown[i], refs[i], unknown[i], staging[i], effects[i]);
                raw["review_detail"] = json!(text);
                let v = View::parse(raw).unwrap();
                assert_eq!(ReviewDisplay::from_view(&v, lang, Some(&st)).unwrap().wire(lang).as_deref(), Some(text.as_str()));
                let mut wrong = v; wrong.extra.insert("review_detail".into(), json!(format!("{text}\nextra")));
                assert!(ReviewDisplay::from_view(&wrong, lang, Some(&st)).is_none());
            }
        }
    }

    #[test]
    fn review_paths_reject_control_and_traversal() {
        assert!(review_path_valid(fixture_clip_path()));
        assert!(!review_path_valid("relative.mp4"));
        for suffix in ["\nforged", "\u{061c}hidden", "\u{202e}hidden", "/../other"] {
            assert!(!review_path_valid(&format!("{}{suffix}", fixture_clip_path())));
        }
    }

    #[test]
    fn import_review_rejects_missing_or_mismatched_trust_fields() {
        let path = if cfg!(windows) { r"C:\local\input.zip" } else { "/local/input.zip" };
        let token = "c".repeat(32); let sha = "e".repeat(64); let game = "b".repeat(32);
        let mut v = storage_fixture(1, &token);
        v.extra.insert("confirmation".into(), json!({"kind":"reload","token":token,
            "details":{"game_id":game,"sha256":sha,"path":path},
            "requires_trust_reviews":true,"trusted_sha256":sha}));
        v.extra.insert("review_kind".into(), json!("reload"));
        v.extra.insert("review_path".into(), json!(path));
        let raw = format!("Trust the human reviews in this exact file only after checking its SHA-256. A checksum does not establish reviewer identity.\nGame: {game}\nFile path: {path}\nSHA-256: {sha}");
        v.extra.insert("review_detail".into(), json!(raw));
        assert!(ReviewDisplay::from_view(&v, 0, None).is_some());
        for (key, bad) in [("trusted_sha256", json!("d".repeat(64))), ("requires_trust_reviews", json!(false)),
                           ("kind", json!("merge")), ("token", json!("d".repeat(32)))] {
            let mut wrong = v.clone();
            wrong.extra.get_mut("confirmation").unwrap()[key] = bad;
            assert!(ReviewDisplay::from_view(&wrong, 0, None).is_none(), "{key}");
        }
        let mut wrong = v.clone(); wrong.extra.insert("review_detail".into(), json!("unverified"));
        assert!(ReviewDisplay::from_view(&wrong, 0, None).is_none());
    }

    #[test]
    fn storage_review_translation_requires_the_complete_original_challenge() {
        let token = "c".repeat(32);
        for stage in [1, 2] {
            let mut v = storage_fixture(stage, &token);
            let st = StorageReview { kind:"review-delete".into(), clip:"a".repeat(32),
                path:fixture_clip_path().into(), digest:"e".repeat(64), index:0, stage,
                token:token.clone(), recovery:None, area_revision:None };
            let raw = format!("Delete original\nConfirmation stage: {stage}\nSource path: {}\nSHA-256: {}\nBytes: 42\nReferences: 1", st.path, st.digest);
            v.extra.insert("review_detail".into(), json!(raw));
            let display = ReviewDisplay::from_view(&v, 0, Some(&st)).unwrap();
            for lang in 0..5 {
                let text = display.wire(lang).unwrap();
                assert!(text.contains(&st.path) && text.contains(&st.digest));
                assert!(text.contains(&format!(": {stage}")) && text.contains(": 42") && text.contains(": 1"));
            }
            assert!(display.wire(2).unwrap().starts_with("刪除原片"));
            assert!(display.wire(3).unwrap().starts_with("刪除原始影片"));
            assert!(display.wire(4).unwrap().starts_with("删除原始视频"));
            v.storage_items[0].references = "2".into();
            assert!(ReviewDisplay::from_view(&v, 0, Some(&st)).is_none());
            v.storage_items[0].references = "1".into();
            v.extra.insert("review_detail".into(), json!(format!("{raw}\nextra")));
            assert!(ReviewDisplay::from_view(&v, 0, Some(&st)).is_none());
        }
    }

    // OpenAI-Codex_MomentPreviewAF: the service truncates the seek ratio to milliseconds.
    #[test]
    fn retained_seek_ratio_round_trips_only_exact_in_range_times() {
        for start in [0u64, 1234, 3_000_000] {
            for duration in [1u64, 3, 7, 1001, 120_000] {
                let end = start + duration;
                for offset in [0, duration / 3, duration / 2, duration - 1] {
                    let ratio = moment_position((start, end), start + offset).unwrap();
                    let wire = ratio.to_string().parse::<f64>().unwrap();
                    assert_eq!((wire * duration as f64) as u64, offset);
                }
                assert!(moment_position((start, end), end).is_none());
                if start != 0 { assert!(moment_position((start, end), start - 1).is_none()); }
            }
        }
        assert!(moment_position((5, 5), 5).is_none());
        assert!(moment_position((6, 5), 5).is_none());
        assert!(moment_position((0, 120_001), 0).is_none());
    }

    #[test]
    fn retained_preview_requires_the_same_source_and_authorization() {
        let original = Job { job_id:"a".repeat(32), game_id:"b".repeat(32),
            clip_id:"c".repeat(32), clip_sha256:"d".repeat(64), scope_id:"e".repeat(32),
            authorization_id:"f".repeat(32), rect:[1, 2, 30, 40], masks:vec![[3, 4, 5, 6]], review_budget:8 };
        let mut preview = original.clone(); preview.job_id = "1".repeat(32); preview.review_budget = 1;
        assert!(same_preview_scope(&original, &preview));
        for field in 0..7 {
            let mut wrong = preview.clone();
            match field {
                0 => wrong.game_id = "2".repeat(32),
                1 => wrong.clip_id = "2".repeat(32),
                2 => wrong.clip_sha256 = "2".repeat(64),
                3 => wrong.scope_id = "2".repeat(32),
                4 => wrong.authorization_id = "2".repeat(32),
                5 => wrong.rect[0] += 1,
                _ => wrong.masks.clear(),
            }
            assert!(!same_preview_scope(&original, &wrong));
        }
    }

    #[test]
    fn area_and_import_reviews_keep_exact_values_in_all_languages() {
        let area = ReviewDisplay { shown:String::new(), body:ReviewBody::Area(AreaDisplay {
            game_id:"game".into(), clip_id:"clip".into(), clip_sha256:"a".repeat(64),
            path:"/local/原片.mp4".into(), start_ms:10, end_ms:20,
            rect:[2, 3, 8, 9], masks:vec![[3, 4, 2, 3]],
        }) };
        let import = ReviewDisplay { shown:String::new(), body:ReviewBody::Import(ImportDisplay {
            game_id:"game".into(), sha256:"b".repeat(64), path:"/local/export.json".into(),
        }) };
        for lang in 0..5 {
            let a = area.wire(lang).unwrap();
            assert!(a.contains("/local/原片.mp4") && a.contains(&"a".repeat(64)));
            assert!(a.contains("(2, 3, 10, 12)") && a.contains("1. (3, 4, 5, 7)"));
            let i = import.wire(lang).unwrap();
            assert!(i.contains("/local/export.json") && i.contains(&format!("SHA-256: {}", "b".repeat(64))));
        }
        assert!(import.wire(0).unwrap().contains("does not establish reviewer identity"));
        assert!(import.wire(4).unwrap().contains("无法证明审阅者身份"));
    }

    // OpenAI-Codex_AnnotationMsgAX: A duplicate is a verified refusal, not a commit.
    #[test]
    fn annotation_exists_preserves_draft_and_rejects_changed_replies() {
        let mut raw = storage_value(1, &"c".repeat(32));
        raw.as_object_mut().unwrap().remove("confirmation");
        raw["status_code"] = json!("ready");
        raw["status"] = json!(video_word(0, "m_ready").unwrap());
        raw["region_authorized"] = json!(true);
        raw["review_stage"] = json!(0);
        for key in ["review_kind", "review_token", "review_path", "review_detail"] {
            raw[key] = json!("");
        }
        raw["analysis_counts"] = Value::Null;
        raw["can_recheck"] = json!(true);
        let old = View::parse(raw.clone()).unwrap();
        let words = [
            "This annotation already exists. Select it to make a correction.",
            "This annotation already exists. Select it to make a correction.",
            "已有相同標註。請選取該筆標註再改正。",
            "已有相同標註。請選取該筆標註再更正。",
            "已有相同标注。请选择该条标注再更正。",
        ];
        let mut p = pending_review("save-annotation", true);
        p.edits.annotation_time = "500".into();
        p.edits.annotation_input_time = "512".into();
        for lang in 0..5 {
            p.lang = lang;
            raw["status_code"] = json!("annotation_exists");
            raw["status"] = json!(words[lang as usize]);
            let fresh = View::parse(raw.clone()).unwrap();
            assert!(annotation_exists_reply(&p, &old, &fresh, &p.edits));
            let display = StatusDisplay::from_view(&fresh, lang, &p.action).unwrap();
            assert!(StatusDisplay::from_view(&fresh, lang, "refresh").is_none());
            for target in 0..5 {
                assert_eq!(display.render(target).as_deref(), Some(words[target as usize]));
            }
            assert!(!VideoHost::write_ack(&p, &fresh));
            let mut wrong = fresh.clone();
            wrong.status.push('!');
            assert!(!annotation_exists_reply(&p, &old, &wrong, &p.edits));
            let mut wrong = fresh.clone();
            wrong.region_authorized = false;
            assert!(!annotation_exists_reply(&p, &old, &wrong, &p.edits));
            let mut wrong = fresh.clone();
            wrong.extra.insert("confirmation".into(), json!({}));
            assert!(!annotation_exists_reply(&p, &old, &wrong, &p.edits));
            let mut changed = p.edits.clone();
            changed.annotation_input_time = "513".into();
            assert!(!annotation_exists_reply(&p, &old, &fresh, &changed));
            let mut read = pending_review("refresh", false);
            read.lang = lang;
            assert!(!annotation_exists_reply(&read, &old, &fresh, &read.edits));
        }
        let mut analyzed = old.clone();
        analyzed.status_code = view::StatusCode::Analyzed;
        analyzed.extra.insert("analysis_counts".into(), json!({"processed":4,"retained":2}));
        analyzed.extra.insert("ingested".into(), json!(1));
        let mut fresh = View::parse(raw).unwrap();
        fresh.extra.insert("analysis_counts".into(), json!({"processed":4,"retained":2}));
        assert!(annotation_exists_reply(&p, &analyzed, &fresh, &p.edits));
        analyzed.extra.insert("ingested".into(), json!(3));
        assert!(!annotation_exists_reply(&p, &analyzed, &fresh, &p.edits));
        let saved = Some((p.context.clone(), p.epoch, p.edits.clone()));
        assert!(annotation_draft_matches(&saved, &p.context, p.epoch, &p.edits));
        assert!(!annotation_draft_matches(&saved, &p.context, p.epoch + 1, &p.edits));
        let mut changed = p.edits.clone();
        changed.annotation_input_time.clear();
        assert!(!annotation_draft_matches(&saved, &p.context, p.epoch, &changed));
    }

    // OpenAI-Codex_AnnotationMsgAX: A rejected selection is cleared without losing the draft.
    #[test]
    fn annotation_exists_checks_selected_receipt_and_cleared_response() {
        let mut raw = observation_fixture(0);
        raw.as_object_mut().unwrap().remove("confirmation");
        raw["region_authorized"] = json!(true);
        raw["review_stage"] = json!(0);
        for key in ["review_kind", "review_token", "review_path", "review_detail"] {
            raw[key] = json!("");
        }
        raw["analysis_counts"] = Value::Null;
        let old = View::parse(raw.clone()).unwrap();
        raw["observation_index"] = json!(-1);
        raw["selected_evidence"] = Value::Null;
        raw["status_code"] = json!("annotation_exists");
        raw["status"] = json!(video_word(2, "m_annotation_exists").unwrap());
        let fresh = View::parse(raw).unwrap();
        for action in ["confirm-observation", "correct-observation"] {
            let mut p = pending_review(action, true);
            p.lang = 2;
            p.value = "0".into();
            p.observation = observation_target(&old, 0, true);
            assert!(annotation_exists_reply(&p, &old, &fresh, &p.edits));
            assert!(!VideoHost::write_ack(&p, &fresh));
            p.observation.as_mut().unwrap().receipt = Some("f".repeat(64));
            assert!(!annotation_exists_reply(&p, &old, &fresh, &p.edits));
            p.observation = observation_target(&old, 0, true);
            p.lang = 5;
            assert!(!annotation_exists_reply(&p, &old, &fresh, &p.edits));
            p.lang = 2;
            let mut wrong = fresh.clone();
            wrong.observation_index = 0;
            assert!(!annotation_exists_reply(&p, &old, &wrong, &p.edits));
            let mut wrong = fresh.clone();
            wrong.observations[0].detail.push('!');
            assert!(!annotation_exists_reply(&p, &old, &wrong, &p.edits));
            let mut wrong = old.clone();
            wrong.selected_evidence = None;
            assert!(!annotation_exists_reply(&p, &wrong, &fresh, &p.edits));
        }
        let mut rejected = pending_review("reject-observation", true);
        rejected.lang = 2;
        rejected.value = "0".into();
        rejected.observation = observation_target(&old, 0, true);
        assert!(!annotation_exists_reply(&rejected, &old, &fresh, &rejected.edits));
    }

    // OpenAI-Codex_VideoLanguageAE: match the service's source-required messages exactly.
    #[test]
    fn source_required_round_trips_each_service_language() {
        let service = [
            "Relink the verified source or analyse it again before reviewing local evidence.",
            "Relink the verified source or analyse it again before reviewing local evidence.",
            "審閱本機證據前，請重新連結並核實來源，或重新分析。",
            "檢視本機證據前，請重新連結並核實來源，或重新分析。",
            "审阅本地证据前，请重新关联并核实来源，或重新分析。",
        ];
        let mut v = storage_fixture(1, &"c".repeat(32));
        v.status_code = view::StatusCode::SourceRequired;
        for source_lang in 0..5 {
            v.status = service[source_lang as usize].into();
            let display = StatusDisplay::from_view(&v, source_lang, "refresh").unwrap();
            for target_lang in 0..5 {
                assert_eq!(display.render(target_lang).as_deref(), Some(service[target_lang as usize]));
            }
        }
        v.status = service[3].into();
        assert!(StatusDisplay::from_view(&v, 2, "refresh").is_none());
    }

    #[test]
    fn status_and_progress_do_not_translate_unverified_or_changed_text() {
        let mut v = storage_fixture(1, &"c".repeat(32));
        v.status_code = view::StatusCode::Analyzed;
        v.extra.insert("analysis_counts".into(), json!({"processed":100,"retained":3}));
        v.status = "Processed 100 frames; retained 3 representative frames.".into();
        let d = StatusDisplay::from_view(&v, 0, "ingest").unwrap();
        assert_eq!(d.render(2).as_deref(), Some("已處理 100 幀，保留 3 個代表幀。"));
        v.extra.insert("analysis_counts".into(), json!({"processed":100,"retained":49}));
        assert!(StatusDisplay::from_view(&v, 0, "ingest").is_none());
        v.status_code = view::StatusCode::Ready;
        v.status = "File reference checked. No source permission was granted.".into();
        assert!(StatusDisplay::from_view(&v, 0, "check-reference").is_some());
        assert!(StatusDisplay::from_view(&v, 0, "refresh").is_none());
        v.busy = true; v.progress_label = "Analysis is paused.".into(); v.paused = true;
        assert_eq!(StatusDisplay::progress(&v, 0).unwrap().render(4).as_deref(), Some("分析已暂停。"));
        v.progress_label.push('x');
        assert!(StatusDisplay::progress(&v, 0).is_none());
        let limit = StatusDisplay { key:"limit_timeout", counts:None, shown:String::new() };
        for lang in 0..5 { assert!(limit.render(lang).unwrap().contains("300")); }
    }

    #[test]
    fn analysis_progress_uses_only_accepted_half_open_positions() {
        assert!(AnalysisProgress::new(20, 20).is_none());
        assert!(AnalysisProgress::new(21, 20).is_none());
        let mut p = AnalysisProgress::new(100, 1100).unwrap();
        assert_eq!(p.percent(), None);
        p.observe(99, false);
        p.observe(1100, false);
        assert_eq!(p.percent(), None);
        p.observe(100, false);
        assert_eq!(p.percent(), Some(0));
        p.observe(450, false);
        assert_eq!(p.percent(), Some(35));
        p.observe(300, false);
        p.observe(900, true);
        assert_eq!(p.percent(), Some(35));
        p.observe(1099, false);
        assert_eq!(p.percent(), Some(99));
        p.observe(1100, false);
        assert_eq!(p.percent(), Some(99));
        let mut wide = AnalysisProgress::new(0, u64::MAX).unwrap();
        wide.observe(u64::MAX - 1, false);
        assert_eq!(wide.percent(), Some(99));
        assert_eq!(AnalysisProgress::new(100, 1100).unwrap().percent(), None);
    }


    #[test]
    fn patches_require_the_same_frame_scope_geometry_and_time() {
        use super::video_features::PatchCue;
        let rect = [0, 0, 160, 160];
        let motion = RegionCue { dx_px:10, dy_px:0, change_milli:125, elapsed_ms:40 };
        let first = PatchCue { grid_x:2, grid_y:2, motion };
        let second = PatchCue { grid_x:8, grid_y:8, motion };
        let pair = PatchCues([Some(first), Some(second)]);
        assert!(patch_at_valid(pair, 200, 100, (0, 1000), rect, Some(motion)));
        assert!(!patch_at_valid(pair, 100, 100, (0, 1000), rect, None));
        assert!(!patch_at_valid(pair, 200, 100, (0, 1000), [0, 0, 48, 48], None));
        assert!(!patch_at_valid(pair, 200, 100, (0, 1000), rect, Some(RegionCue { elapsed_ms:41, ..motion })));
        assert!(!patch_at_valid(PatchCues([None, Some(second)]), 200, 100, (0, 1000), rect, None));
        assert!(!patch_at_valid(PatchCues([Some(first), Some(first)]), 200, 100, (0, 1000), rect, None));
        let mut p = pending_review("ingest", true);
        p.ingest_times = vec![100, 200]; p.ingest_cues = vec![None, Some(motion)];
        p.ingest_first_ms = Some(100); p.cue_scope = Some(RegionScope { session:1, authorization:1 });
        p.ingest_patches = vec![PatchCues::default(), pair];
        assert!(patch_batch_valid(&p, (0, 1000), rect));
        p.ingest_patches.pop();
        assert!(!patch_batch_valid(&p, (0, 1000), rect));
        p.cue_scope = None;
        assert!(!patch_batch_valid(&p, (0, 1000), rect));
    }

    #[test]
    fn failure_and_unknown_statuses_only_repaint_while_current() {
        for key in ["local_error", "local_add_unknown", "local_export_unknown", "local_write_unknown"] {
            let mut d = StatusDisplay { key, counts:None, shown:String::new() };
            d.shown = d.render(0).unwrap();
            assert!(d.still_shown(&d.shown));
            let translated = d.render(4).unwrap();
            assert_ne!(translated, d.shown);
            d.shown = translated;
            assert!(d.still_shown(&d.shown));
            assert_eq!(d.render(0).as_deref(), video_word(0, key));
            assert!(!d.still_shown(""));
            assert!(!d.still_shown("a newer result"));
        }
    }

    #[test]
    fn local_cues_require_same_scope_geometry_and_time() {
        let scope = RegionScope { session:1, authorization:2 };
        let cue = RegionCue { dx_px:8, dy_px:-8, change_milli:125, elapsed_ms:40 };
        let interval = (0, 1000);
        let rect = [0, 0, 128, 128];
        let times = [0, 500];
        let cues = [None, Some(cue)];
        assert!(cue_batch_valid(Some(scope), Some(0), &times, &cues, interval, rect));
        assert!(cue_batch_valid(None, None, &times, &[], interval, rect));
        assert!(!cue_batch_valid(Some(RegionScope { session:0, ..scope }), Some(0), &times, &cues, interval, rect));
        assert!(!cue_batch_valid(Some(scope), None, &times, &cues, interval, rect));
        assert!(!cue_batch_valid(None, Some(0), &times, &cues, interval, rect));
        assert!(!cue_batch_valid(Some(scope), Some(0), &times, &cues[..1], interval, rect));
        assert!(!cue_batch_valid(Some(scope), Some(0), &times, &cues, interval, [0, 0, 64, 48]));
        for invalid in [
            RegionCue { elapsed_ms:0, ..cue }, RegionCue { elapsed_ms:251, ..cue },
            RegionCue { dx_px:9, ..cue }, RegionCue { change_milli:1001, ..cue },
            RegionCue { dx_px:0, dy_px:0, ..cue },
        ] {
            assert!(!cue_batch_valid(Some(scope), Some(0), &times, &[None, Some(invalid)], interval, rect));
        }
        assert!(!cue_batch_valid(Some(scope), Some(490), &times[1..], &[Some(cue)], interval, rect));
        assert!(!cue_batch_valid(Some(scope), Some(0), &times, &cues, (0, 500), rect));
    }

    #[test]
    #[cfg(any(windows, target_os = "linux"))]
    fn video_paths_share_batch_policy_without_restricting_exports() {
        let prefix = if cfg!(windows) { r"C:\clips\" } else { "/clips/" };
        assert!(local_video_path(&format!("{prefix}normal.mp4")).is_some());
        for name in ["secret.mp4", "auth.mp4", "a\u{200b}.mp4", "a\u{202e}.mp4"] {
            assert!(local_video_path(&format!("{prefix}{name}")).is_none());
        }
        assert!(local_video_path(&format!("{prefix}result.spvideo")).is_none());
        assert!(local_path(&format!("{prefix}result.spvideo")).is_some());
    }

    fn fixture_clip_path() -> &'static str {
        if cfg!(windows) { r"C:\local\clip.mp4" } else { "/local/clip.mp4" }
    }

    fn storage_value(stage: u8, token: &str) -> Value {
        let clip = "a".repeat(32);
        let game = "b".repeat(32);
        let path = fixture_clip_path();
        // Keep each json! invocation small enough for the default recursion limit.
        let mut value = json!({
            "clips":[{"title":"Clip 1","path":path,"start":"0","end":"1000","status":""}],
            "masks":[], "observations":[], "moments":[], "configurations":[], "catalog":[], "sync_maps":[],
            "storage_items":[{"title":clip,"path":path,"size":"42","references":"1","delete_token":"",
                "clip_sha256":"e".repeat(64)}]
        });
        value.as_object_mut().unwrap().extend(json!({
            "clip_index":0,"mask_index":-1,"observation_index":-1,"configuration_index":-1,
            "catalog_index":-1,"sync_index":-1,"storage_index":0,"position":0.0,"time_label":"",
            "region_summary":"","region_authorized":false,"status":"","status_code":"confirm","selected_evidence":null,
            "storage_recoveries":[],"manual_recovery_required":false,"stop_jobs":[],
            "reference_pending":0,"reference_suggestion":"",
            "progress_label":"","progress":0.0
        }).as_object().unwrap().clone());
        value.as_object_mut().unwrap().extend(json!({
            "verified":true,"busy":false,"paused":false,"can_edit":true,"can_analyze":false,
            "can_pause":false,"can_resume":false,"can_cancel":false,"can_review":false,
            "can_configure":false,"can_transfer":false,"can_relink":false,"can_unlink":true,
            "can_clear_cache":true,"can_delete_original":true
        }).as_object().unwrap().clone());
        value.as_object_mut().unwrap().extend(json!({
            "confirmation":{"kind":"review-delete","token":token,
                "details":{"game_id":game,"clip_id":clip,"path":path,"index":0,"stage":stage}},
            "review_stage":stage,"review_kind":"delete_source","review_token":token,"review_path":path,
            "review_detail":""
        }).as_object().unwrap().clone());
        value
    }
    // OpenAI-Codex_ReadOnlyMapAK: Exercise the exact service projection and fail-closed gates.
    fn mapping_fixture(lang: usize) -> Value {
        let mut value = storage_value(1, &"c".repeat(32));
        let obj = value.as_object_mut().unwrap();
        for key in ["confirmation", "review_kind", "review_token", "review_path", "review_detail"] {
            obj.remove(key);
        }
        for key in ["busy", "paused", "region_authorized", "can_edit", "can_analyze", "can_pause", "can_resume",
                    "can_cancel", "can_review", "can_configure", "can_transfer", "can_relink", "can_unlink",
                    "can_clear_cache", "can_delete_original"] {
            obj.insert(key.into(), json!(false));
        }
        for key in ["review_kind", "review_token", "review_path", "review_detail", "region_summary", "progress_label"] {
            obj.insert(key.into(), json!(""));
        }
        obj.insert("review_stage".into(), json!(0));
        obj.insert("analysis_counts".into(), Value::Null);
        obj.insert("status_code".into(), json!("mapping_read_only"));
        obj.insert("status".into(), json!(view::MAPPING_READ_ONLY_WORDS[lang]));
        obj.insert("sync_maps".into(), json!([{"title":"Source","detail":"opaque","status":""}]));
        value
    }

    #[test]
    fn mapping_read_only_requires_exact_projection_language_and_action() {
        for lang in 0..5 {
            let raw = mapping_fixture(lang);
            let v = View::parse(raw.clone()).unwrap();
            assert!(mapping_reply_allowed(&v, "refresh", "", lang as i32));
            assert!(mapping_reply_allowed(&v, "leave", "", lang as i32));
            assert!(mapping_leave_ack(&v, true, false, "leave", "", lang as i32));
            assert!(!mapping_leave_ack(&v, false, false, "leave", "", lang as i32));
            assert!(!mapping_leave_ack(&v, true, true, "leave", "", lang as i32));
            assert!(!mapping_leave_ack(&v, true, false, "refresh", "", lang as i32));
            for action in ["analyze", "seek", "review-area", "confirm-review", "save-sync", "export"] {
                assert!(!mapping_reply_allowed(&v, action, "", lang as i32));
            }
            assert!(!mapping_reply_allowed(&v, "refresh", "x", lang as i32));
            assert!(!mapping_reply_allowed(&v, "select-sync", "0", lang as i32)); // No matching selection yet.
            let mut selected = raw.clone(); selected["sync_index"] = json!(0);
            let selected = View::parse(selected).unwrap();
            assert!(mapping_reply_allowed(&selected, "select-sync", "0", lang as i32));
            assert!(!mapping_reply_allowed(&selected, "select-sync", "00", lang as i32));
            assert!(!mapping_reply_allowed(&selected, "select-sync", "1", lang as i32));
            let wrong_lang = if lang < 2 { 4 } else { 0 };
            assert!(!mapping_reply_allowed(&v, "refresh", "", wrong_lang));
        }
    }

    #[test]
    fn mapping_read_only_rejects_capabilities_tokens_work_and_unknown_status() {
        let raw = mapping_fixture(0);
        for key in ["busy", "paused", "region_authorized", "can_edit", "can_analyze", "can_pause", "can_resume",
                    "can_cancel", "can_review", "can_configure", "can_transfer", "can_relink", "can_unlink",
                    "can_clear_cache", "can_delete_original"] {
            let mut bad = raw.clone(); bad[key] = json!(true);
            assert!(View::parse(bad).is_none(), "{key}");
        }
        for (key, value) in [
            ("review_stage", json!(1)), ("review_token", json!("token")), ("review_kind", json!("area")),
            ("review_path", json!("path")), ("review_detail", json!("detail")), ("region_summary", json!("0, 0, 1, 1")),
            ("selected_evidence", json!({})), ("stop_jobs", json!([{"job_id":"a".repeat(32),"kind":"analysis"}])),
            ("job", json!({})), ("can_recheck", json!(true)), ("confirmation", json!({})),
            ("sync_maps", json!([])), ("status", json!("Read-only")), ("progress", json!(0.5)),
        ] {
            let mut bad = raw.clone(); bad[key] = value;
            assert!(View::parse(bad).is_none(), "{key}");
        }
        assert!(revoked_status(view::StatusCode::Invalid));
        assert!(revoked_status(view::StatusCode::Changed));
        assert!(!revoked_status(view::StatusCode::MappingReadOnly));
        let mut invalid = raw; invalid["status_code"] = json!("invalid");
        assert!(View::parse(invalid).is_some()); // Existing invalid status remains revoked by the host.
    }

    #[test]
    fn mapping_manual_notice_never_authorizes_recovery() {
        for manual in [false, true] {
            let mut raw = mapping_fixture(0);
            raw["manual_recovery_required"] = json!(manual);
            let v = View::parse(raw.clone()).unwrap();
            assert_eq!(v.manual_recovery_required, manual);
            assert!(mapping_reply_allowed(&v, "refresh", "", 0));
            assert!(v.recovery_choice().is_none() && !v.cleanup_allowed());
            for action in ["review-recovery", "confirm-review", "review-delete", "review-unlink",
                           "review-clear-cache", "save-sync", "analyze", "export"] {
                assert!(!mapping_reply_allowed(&v, action, "", 0));
            }
            // Even a structurally valid recovery ID cannot coexist with this projection.
            raw["storage_recoveries"] = json!([{"id":"a".repeat(32),"state":"prepared"}]);
            assert!(View::parse(raw).is_none());
        }
        for key in ["can_edit", "can_analyze", "can_pause", "can_resume", "can_cancel", "can_review",
                    "can_configure", "can_transfer", "can_relink", "can_unlink", "can_clear_cache",
                    "can_delete_original", "region_authorized", "busy", "paused"] {
            let mut raw = mapping_fixture(0);
            raw["manual_recovery_required"] = json!(true);
            raw[key] = json!(true);
            assert!(View::parse(raw).is_none(), "{key}");
        }
        for key in ["review_token", "review_kind", "review_path", "review_detail"] {
            let mut raw = mapping_fixture(0);
            raw["manual_recovery_required"] = json!(true);
            raw[key] = json!("unexpected");
            assert!(View::parse(raw).is_none(), "{key}");
        }
        let mut raw = mapping_fixture(0);
        raw["manual_recovery_required"] = json!(true);
        raw["storage_items"][0]["delete_token"] = json!("a".repeat(32));
        assert!(View::parse(raw).is_none());
    }

    // OpenAI-Codex_ReadOnlyMapAK: A projected time is not an unsaved editor change.
    #[test]
    fn export_commits_only_its_destination_and_preserves_manual_drafts() {
        let mut base = Edits::default();
        let mut current = base.clone();
        assert!(annotation_time_replaceable(&base, &current));
        base.annotation_time = "500".into();
        current.annotation_time = "500".into();
        current.transfer_path = "/local/new.json".into();
        assert!(same_export_draft(&base, &current));
        let mut pending = pending_review("export", true);
        pending.edits = current.clone();
        let mut host = VideoHost::default();
        host.baseline = Some(base.clone());
        for lang in 0..5 {
            pending.lang = lang as i32;
            for key in ["m_saved", "m_export_portable"] {
                let mut raw = mapping_fixture(lang);
                raw["status_code"] = json!("saved");
                raw["status"] = json!(video_word(lang as i32, key).unwrap());
                let v = View::parse(raw.clone()).unwrap();
                assert!(VideoHost::write_ack(&pending, &v));
                host.mark_committed(&pending);
                assert!(same_draft(host.baseline.as_ref().unwrap(), &current));
                raw["status"] = json!("unverified");
                assert!(!VideoHost::write_ack(&pending, &View::parse(raw).unwrap()));
            }
        }
        current.annotation_input_time = "490".into();
        assert!(!annotation_time_replaceable(&base, &current));
        assert!(!clear_generated_time(&mut base, &current, "500"));
        current.annotation_input_time.clear();
        current.annotation_time = "00:00:00.500".into();
        assert!(!annotation_time_replaceable(&base, &current));
        assert!(!clear_generated_time(&mut base, &current, "500"));
        current.annotation_time = "500".into();
        current.annotation_label = "manual".into();
        assert!(!same_export_draft(&base, &current));
        assert!(clear_generated_time(&mut base, &current, "500"));
        current.annotation_time.clear();
        assert!(!same_export_draft(&base, &current));
        current.annotation_label.clear();
        assert!(same_export_draft(&base, &current));
    }

    // OpenAI-Codex_SyncViewAL: Synthetic projections exercise both directions and conflicts.
    fn sync_fixture(lang: i32, conflict: bool) -> View {
        let mut raw = mapping_fixture(lang as usize);
        raw["status_code"] = json!("ready");
        raw["status"] = json!(video_word(lang, "m_ready").unwrap());
        raw["sync_maps"] = json!([]); raw["can_configure"] = json!(true);
        let mut clip = raw["clips"][0].clone();
        clip["title"] = json!("Clip 2"); clip["path"] = json!("/local/second.mp4");
        clip["start"] = json!("100"); clip["end"] = json!("1100");
        raw["clips"].as_array_mut().unwrap().push(clip);
        let mut storage = raw["storage_items"][0].clone();
        storage["title"] = json!("d".repeat(32)); storage["path"] = json!("/local/second.mp4");
        raw["storage_items"].as_array_mut().unwrap().push(storage);
        let mut v = View::parse(raw).unwrap();
        let a = v.storage_items[0].title.clone(); let b = v.storage_items[1].title.clone();
        let mut rows = vec![view::SyncProjection { id:"legacy_1".into(), source:a.clone(), target:b.clone(),
            kind:if conflict { view::SyncKind::Conflict } else { view::SyncKind::Estimate },
            anchors:Some([200,300]), interval:if conflict { None } else { Some([0,1000]) }, frame:None }];
        if conflict {
            rows.push(view::SyncProjection { id:"legacy_2".into(), source:b, target:a,
                kind:view::SyncKind::Conflict, anchors:Some([550,400]), interval:None, frame:None });
        }
        v.sync_projection = Some(rows); v.sync_maps = v.sync_rows(lang, true);
        v
    }

    #[test]
    fn selected_sync_direction_is_display_only_and_clears_when_unavailable() {
        let mut v = sync_fixture(0, true);
        assert!(v.selected_sync_pair().is_none());
        v.sync_index = 1;
        let row = &v.sync_projection.as_ref().unwrap()[1];
        assert_eq!(v.selected_sync_pair(), Some((row.source.as_str(), row.target.as_str())));
        let mut blocked = v.clone(); blocked.busy = true;
        assert!(blocked.selected_sync_pair().is_none());
        blocked = v.clone(); blocked.can_configure = false;
        assert!(blocked.selected_sync_pair().is_none());
        blocked = v.clone(); blocked.status_code = view::StatusCode::MappingReadOnly;
        assert!(blocked.selected_sync_pair().is_none());
        blocked = v.clone(); blocked.sync_projection = None;
        assert!(blocked.selected_sync_pair().is_none());
        v.sync_index = 2;
        assert!(v.selected_sync_pair().is_none());
    }

    #[test]
    fn sync_projection_checks_language_bounds_direction_and_conflict() {
        let first = sync_fixture(0, false);
        assert!(first.sync_projection_valid());
        let rows = first.sync_projection.as_ref().unwrap();
        let a = rows[0].source.as_str(); let b = rows[0].target.as_str();
        assert!(first.sync_estimate_lines(a, 0, 0).contains("100 ms"));
        assert!(first.sync_estimate_lines(b, 100, 0).contains("100 ms"));
        assert!(first.sync_estimate_lines(a, 1000, 0).is_empty());
        assert!(first.sync_estimate_lines(b, 99, 0).is_empty());
        assert!(first.sync_estimate_lines("other", 500, 0).is_empty());
        for lang in 0..5 {
            let v = sync_fixture(lang, false);
            assert!(v.sync_projection_valid());
            assert!(first.same_sync_content(&v));
            assert_eq!(v.sync_ui_rows(lang, None), v.sync_maps);
        }
        let mut bad = first.clone();
        bad.sync_projection.as_mut().unwrap()[0].interval = Some([0,999]);
        assert!(!bad.sync_projection_valid());
        let mut bad = first.clone();
        bad.sync_projection.as_mut().unwrap()[0].frame = Some(1000);
        assert!(!bad.sync_projection_valid());
        let conflict = sync_fixture(0, true);
        assert!(conflict.sync_projection_valid());
        assert!(conflict.sync_estimate_lines(a, 500, 0).is_empty());
        let mut bad = conflict.clone();
        bad.sync_projection.as_mut().unwrap()[0].kind = view::SyncKind::Estimate;
        assert!(!bad.sync_projection_valid());
        assert!(!first.same_sync_content(&conflict));
    }

    // OpenAI-Codex_SyncReplyAM: Expiry is accepted only for the exact pending correction.
    #[test]
    fn expired_sync_requires_unchanged_view_and_draft() {
        let mut old = sync_fixture(0, true);
        old.extra.insert("analysis_counts".into(), Value::Null);
        for key in ["review_kind", "review_token", "review_path", "review_detail"] {
            old.extra.insert(key.into(), json!(""));
        }
        old.sync_index = 1;
        let row = old.sync_projection.as_ref().unwrap()[1].clone();
        let mut base = Edits::default();
        base.sync_source_clip = row.source.clone(); base.sync_target_clip = row.target.clone();
        base.sync_source_time = "550".into(); base.sync_target_time = "400".into();
        let mut edits = base.clone();
        edits.sync_source_time = "600".into(); edits.sync_target_time = "500".into();
        let mut p = pending_review("correct-sync", true);
        p.value = row.id; p.edits = edits.clone(); p.lang = 0;
        p.sync_before = old.sync_projection.clone();
        let mut fresh = old.clone();
        fresh.sync_index = -1; fresh.status_code = view::StatusCode::SyncExpired;
        fresh.status = video_word(0, "m_sync_expired").unwrap().into();
        assert!(sync_expired_reply(&p, &old, &fresh, &base, &edits, 0));
        for counts in [json!({"processed":12,"retained":3}), json!({"processed":18000,"retained":48})] {
            let mut a = old.clone(); a.extra.insert("analysis_counts".into(), counts.clone());
            let mut b = fresh.clone(); b.extra.insert("analysis_counts".into(), counts);
            assert!(sync_expired_reply(&p, &a, &b, &base, &edits, 0));
            b.extra.insert("analysis_counts".into(), json!({"processed":13,"retained":3}));
            assert!(!sync_expired_reply(&p, &a, &b, &base, &edits, 0));
        }
        for bad in [json!(true), json!({}), json!({"processed":1,"retained":2}), json!({"processed":18001,"retained":1})] {
            let mut a = old.clone(); a.extra.insert("analysis_counts".into(), bad.clone());
            let mut b = fresh.clone(); b.extra.insert("analysis_counts".into(), bad);
            assert!(!sync_expired_reply(&p, &a, &b, &base, &edits, 0));
        }
        assert!(!sync_expired_reply(&p, &old, &fresh, &base, &edits, 4));
        let mut changed = edits.clone(); changed.annotation_label = "draft".into();
        assert!(!sync_expired_reply(&p, &old, &fresh, &base, &changed, 0));
        for code in [view::StatusCode::Changed, view::StatusCode::Invalid, view::StatusCode::SaveUncertain] {
            let mut bad = fresh.clone(); bad.status_code = code;
            assert!(!sync_expired_reply(&p, &old, &bad, &base, &edits, 0));
        }
        let mut bad = fresh.clone(); bad.sync_projection.as_mut().unwrap().reverse();
        assert!(!sync_expired_reply(&p, &old, &bad, &base, &edits, 0));
        bad = fresh.clone(); bad.extra.insert("confirmation".into(), json!("unexpected"));
        assert!(!sync_expired_reply(&p, &old, &bad, &base, &edits, 0));
        bad = fresh.clone(); bad.status = "unexpected".into();
        assert!(!sync_expired_reply(&p, &old, &bad, &base, &edits, 0));
        p.action = "save-sync".into();
        assert!(!sync_expired_reply(&p, &old, &fresh, &base, &edits, 0));
    }



    // OpenAI-Codex_SyncReplyAM: A saved status must acknowledge exactly one appended row.
    #[test]
    fn sync_add_requires_exact_append_and_no_other_operation() {
        let mut old = sync_fixture(0, false);
        old.extra.insert("analysis_counts".into(), Value::Null);
        for key in ["review_kind", "review_token", "review_path", "review_detail"] {
            old.extra.insert(key.into(), json!(""));
        }
        let row = old.sync_projection.as_ref().unwrap()[0].clone();
        let mut p = pending_review("save-sync", true);
        p.sync_before = old.sync_projection.clone();
        p.edits.sync_source_clip = row.source.clone(); p.edits.sync_target_clip = row.target.clone();
        p.edits.sync_source_time = "300".into(); p.edits.sync_target_time = "400".into();
        let mut saved = old.clone();
        saved.status_code = view::StatusCode::Saved; saved.status = video_word(0, "m_saved").unwrap().into();
        assert!(!sync_add_ack(&p, &saved));
        let mut added = row.clone(); added.id = "a".repeat(32); added.anchors = Some([300, 400]);
        saved.sync_projection.as_mut().unwrap().push(added);
        saved.sync_maps = saved.sync_rows(0, true);
        assert!(sync_add_ack(&p, &saved));
        // Open an empty mapping list before saving the first mapping.
        let mut first = saved.clone();
        first.sync_projection.as_mut().unwrap().remove(0);
        first.sync_maps = first.sync_rows(0, true);
        let mut first_request = pending_review("save-sync", true);
        let mut empty = old.clone();
        empty.sync_projection = None;
        empty.sync_maps.clear();
        first_request.sync_before = empty.sync_projection.clone()
            .or_else(|| empty.sync_maps.is_empty().then(Vec::new));
        first_request.edits = p.edits.clone();
        assert!(sync_add_ack(&first_request, &first));
        let mut selected = old.clone();
        selected.status_code = view::StatusCode::Ready;
        selected.status = video_word(0, "m_ready").unwrap().into();
        selected.extra.insert("can_recheck".into(), json!(true));
        assert!(sync_reply_quiet(&selected, 0, "select-sync", view::StatusCode::Ready, "m_ready"));
        let mut recheck_on_write = saved.clone();
        recheck_on_write.extra.insert("can_recheck".into(), json!(true));
        for action in ["save-sync", "correct-sync"] {
            assert!(!sync_reply_quiet(&recheck_on_write, 0, action, view::StatusCode::Saved, "m_saved"));
        }
        for counts in [json!(null), json!({"processed": 12, "retained": 4})] {
            let mut counted = saved.clone();
            counted.extra.insert("analysis_counts".into(), counts);
            assert!(sync_add_ack(&p, &counted));
        }
        for counts in [json!({}), json!({"processed": 1, "retained": 2}), json!(false)] {
            let mut counted = saved.clone();
            counted.extra.insert("analysis_counts".into(), counts);
            assert!(!sync_add_ack(&p, &counted));
        }
        for field in ["job", "preview_job", "prediction", "ingested", "confirmation"] {
            let mut bad = saved.clone(); bad.extra.insert(field.into(), Value::Null);
            assert!(!sync_add_ack(&p, &bad));
        }
        let mut bad = saved.clone(); bad.observation_index = 0;
        assert!(!sync_add_ack(&p, &bad));
        bad = saved.clone(); bad.sync_projection.as_mut().unwrap()[1].anchors = Some([301, 401]);
        assert!(!sync_add_ack(&p, &bad));
        bad = saved.clone(); bad.sync_projection.as_mut().unwrap()[1].source = row.target.clone(); // OpenAI-Codex_CacheViewAO
        assert!(!sync_add_ack(&p, &bad));
        bad = saved; bad.sync_projection.as_mut().unwrap().push(row);
        assert!(!sync_add_ack(&p, &bad));
    }


    #[test]
    fn correction_requires_the_selected_direction_and_exact_acknowledgement() {
        let mut before = sync_fixture(0, true);
        before.sync_index = 1;
        let row = before.sync_projection.as_ref().unwrap()[1].clone();
        let mut base = Edits::default();
        base.sync_source_clip = row.source.clone(); base.sync_target_clip = row.target.clone();
        base.sync_source_time = "550".into(); base.sync_target_time = "400".into();
        let mut edits = base.clone();
        assert!(sync_correct_target(&before, &base, &edits, &row.id).is_none());
        // OpenAI-Codex_SyncViewAL: Different spelling of the same times is still a no-op.
        edits.sync_source_time = "000550".into(); edits.sync_target_time = "000400".into();
        assert!(sync_correct_target(&before, &base, &edits, &row.id).is_none());
        edits.sync_source_time = "600".into(); edits.sync_target_time = "500".into();
        assert!(sync_correct_target(&before, &base, &edits, &row.id).is_some());
        let mut invalid = edits.clone(); invalid.sync_source_clip = row.target.clone();
        assert!(sync_correct_target(&before, &base, &invalid, &row.id).is_none());
        invalid = edits.clone(); invalid.sync_source_time = "1100".into();
        assert!(sync_correct_target(&before, &base, &invalid, &row.id).is_none());
        invalid = edits.clone(); invalid.annotation_label = "draft".into();
        assert!(sync_correct_target(&before, &base, &invalid, &row.id).is_none());
        let mut pending = pending_review("correct-sync", true);
        pending.value = row.id.clone(); pending.edits = edits;
        pending.sync_before = before.sync_projection.clone();
        let mut after = before.clone();
        for p in after.sync_projection.as_mut().unwrap() {
            p.kind = view::SyncKind::Estimate; p.interval = Some(if p.source == row.source { [100,1100] } else { [0,1000] });
        }
        after.sync_projection.as_mut().unwrap()[1].anchors = Some([600,500]);
        after.status_code = view::StatusCode::Saved; after.status = video_word(0, "m_saved").unwrap().into();
        after.sync_maps = after.sync_rows(0, true);
        assert!(after.sync_projection_valid());
        assert!(VideoHost::write_ack(&pending, &after));
        after.sync_projection.as_mut().unwrap()[0].anchors = Some([201,301]);
        assert!(!VideoHost::write_ack(&pending, &after));
        before.status_code = view::StatusCode::MappingReadOnly;
        assert!(sync_correct_target(&before, &base, &pending.edits, &row.id).is_none());
    }

    fn reference_fixture() -> Value {
        let mut value = storage_value(1, &"c".repeat(32));
        value.as_object_mut().unwrap().remove("confirmation");
        value["status_code"] = json!("ready");
        value["review_stage"] = json!(0);
        value["area_revision"] = json!(7);
        value["reference_pending"] = json!(2);
        value["reference_suggestion"] = json!("other.mp4");
        value["storage_items"][0]["references"] = json!("Unknown");
        value["can_delete_original"] = json!(false);
        value
    }

    #[test]
    fn reference_view_requires_typed_count_and_safe_basename() {
        let base = reference_fixture();
        let view = View::parse(base.clone()).unwrap();
        assert_eq!(view.reference_pending, 2);
        assert!(!view.cleanup_allowed());
        assert!(reference_target(&view).is_some());
        for count in [json!(-2), json!(true), json!("2"), json!(2147483648u64)] {
            let mut value = base.clone(); value["reference_pending"] = count;
            assert!(View::parse(value).is_none());
        }
        for name in ["../other.mp4", "/other.mp4", r"C:\other.mp4", "secret.mp4",
            "other\u{202e}.mp4", "*.mp4", ""] {
            let mut value = base.clone(); value["reference_suggestion"] = json!(name);
            if name.is_empty() { assert!(View::parse(value).is_some()); }
            else { assert!(View::parse(value).is_none()); }
        }
        let mut unknown = base.clone(); unknown["reference_pending"] = json!(-1);
        unknown["reference_suggestion"] = json!("");
        let unknown = View::parse(unknown).unwrap();
        assert!(!unknown.cleanup_allowed() && reference_target(&unknown).is_none());
        let mut unsafe_counts = base; unsafe_counts["storage_items"][0]["references"] = json!("1");
        assert!(View::parse(unsafe_counts).is_none());
    }

    #[test]
    fn reference_payload_is_lexical_and_contains_only_the_explicit_path() {
        let mut edits = Edits::default();
        let path = if cfg!(windows) { r"C:\clips\other.mp4" } else { "/clips/other.mp4" };
        edits.transfer_path = path.into();
        assert_eq!(reference_payload(&edits), Some(json!({"path":path})));
        for bad in ["relative.mp4", "https://example.invalid/video.mp4", "/clips/secret.mp4", ""] {
            edits.transfer_path = bad.into();
            assert!(reference_payload(&edits).is_none());
        }
    }

    #[test]
    fn reference_reply_is_bound_to_the_selected_unchanged_inventory() {
        let old = View::parse(reference_fixture()).unwrap();
        let target = reference_target(&old).unwrap();
        let mut fresh = old.clone();
        fresh.reference_pending = 1;
        fresh.reference_suggestion = "next.mp4".into();
        assert!(reference_reply(&old, &fresh, &target));
        let mut wrong = fresh.clone(); wrong.storage_index = -1;
        assert!(!reference_reply(&old, &wrong, &target));
        let mut wrong = fresh.clone(); wrong.storage_items[0].clip_sha256 = "d".repeat(64);
        assert!(!reference_reply(&old, &wrong, &target));
        let mut wrong = fresh.clone(); wrong.storage_items[0].path.push('x');
        assert!(!reference_reply(&old, &wrong, &target));
        let mut wrong = fresh.clone(); wrong.clips[0].end = "2000".into();
        assert!(!reference_reply(&old, &wrong, &target));
        let mut wrong = fresh.clone(); wrong.extra.insert("area_revision".into(), json!(8));
        assert!(!reference_reply(&old, &wrong, &target));
        let mut wrong = fresh.clone(); wrong.reference_pending = 0;
        assert!(!reference_reply(&old, &wrong, &target));
        let mut wrong = fresh.clone(); wrong.can_analyze = true;
        assert!(!reference_reply(&old, &wrong, &target));
        let mut wrong = fresh.clone(); wrong.extra.insert("job".into(), json!({}));
        assert!(!reference_reply(&old, &wrong, &target));
        let mut wrong = fresh; wrong.extra.insert("confirmation".into(), json!({}));
        assert!(!reference_reply(&old, &wrong, &target));
        let mut shared = old.clone(); shared.reference_pending = 1;
        let target = reference_target(&shared).unwrap();
        let mut checked = shared.clone(); checked.reference_pending = 0;
        checked.reference_suggestion.clear(); checked.storage_items[0].references = "2".into();
        checked.storage_items[0].size = "42".into(); checked.can_delete_original = true;
        assert!(!reference_reply(&shared, &checked, &target));
    }

    fn storage_fixture(stage: u8, token: &str) -> View {
        View::parse(storage_value(stage, token)).unwrap()
    }

    fn recovery_fixture() -> Value {
        let token = "c".repeat(32);
        let path = if cfg!(windows) { r"C:\local\clip.mp4" } else { "/local/clip.mp4" };
        let staging = if cfg!(windows) { r"C:\local\.stage.tmp" } else { "/local/.stage.tmp" };
        let mut value = storage_value(1, &token);
        value["clips"][0]["path"] = json!(path);
        value["storage_items"][0]["path"] = json!(path);
        value["storage_items"][0]["size"] = json!("Unknown");
        value["storage_items"][0]["references"] = json!("Unknown");
        value["storage_recoveries"] = json!([{"id":"d".repeat(32),"state":"staged"}]);
        value["review_kind"] = json!("recovery");
        value["review_path"] = json!(path);
        value["confirmation"] = json!({"kind":"review-recovery","token":token,"details":{
            "game_id":"b".repeat(32),"clip_id":"a".repeat(32),"path":path,"index":0,"stage":1,
            "intent_id":"d".repeat(32),"staging_path":staging,"intent_state":"staged"
        }});
        value
    }

    fn observation_fixture(index: i32) -> Value {
        let mut value = storage_value(1, &"c".repeat(32));
        value["status_code"] = json!("ready");
        value["observations"] = json!([
            {"title":"c".repeat(32),"detail":"100 ms","status":"suggested"},
            {"title":"d".repeat(32),"detail":"200 ms","status":"suggested"}
        ]);
        value["observation_index"] = json!(index);
        if index >= 0 {
            value["selected_evidence"] = json!({"proposal_id":if index == 0 { "c".repeat(32) } else { "d".repeat(32) },
                "clip_id":"a".repeat(32),"receipt":"e".repeat(64),"description":"Evidence at 100 ms",
                "can_confirm":true,"can_correct":true});
        }
        value
    }

    fn decoded_fixture() -> (Pending, View, View, Grant) {
        let mut value = storage_value(1, &"c".repeat(32));
        value["status_code"] = json!("ready"); value["region_authorized"] = json!(true);
        value["area_revision"] = json!(7);
        let old = View::parse(value).unwrap();
        let mut fresh = old.clone(); fresh.status_code = view::StatusCode::Analyzed;
        fresh.extra.insert("analysis_counts".into(), json!({"processed":2,"retained":2}));
        let mut p = pending_review("ingest", true);
        p.edits = Edits { video_path:fixture_clip_path().into(), clip_start:"0".into(), clip_end:"1000".into(),
            region_left:"0".into(), region_top:"0".into(), region_right:"10".into(), region_bottom:"10".into(),
            ..Edits::default() };
        p.job = Some(Job { job_id:"1".repeat(32), game_id:"b".repeat(32), clip_id:"a".repeat(32),
            clip_sha256:"e".repeat(64), scope_id:"d".repeat(32), authorization_id:"f".repeat(32),
            rect:[0,0,10,10], masks:vec![], review_budget:2 });
        p.ingest_times = vec![100, 200];
        p.ingest_metrics = vec![(5, None, None), (8, Some(1), Some(-1))];
        let grant = Grant { context:p.context.clone(), clip:"a".repeat(32), digest:"e".repeat(64),
            path:fixture_clip_path().into() };
        (p, old, fresh, grant)
    }

    // OpenAI-Codex_CenterWireAN: Local notices re-render only while still displayed.
    #[test]
    fn local_video_notices_follow_language_without_replacing_later_messages() {
        let cases = [
            ("local_mask_pending", ["Add the mask", "Add the mask", "審閱", "檢視", "查看"]),
            ("local_batch_count", ["Enter 2 to 16", "Enter 2 to 16", "請輸入", "請輸入", "请输入"]),
            ("local_batch_path", ["Use distinct", "Use distinct", "只可輸入", "只可輸入", "仅可输入"]),
            ("local_batch_capacity", ["256", "256", "256", "256", "256"]),
            ("local_batch_cancelled", ["No files were added", "No files were added", "未新增", "未新增", "未添加"]),
            ("local_batch_unverified", ["could not be verified", "could not be verified", "無法驗證", "無法驗證", "无法验证"]),
            ("local_evidence", ["no verifiable evidence", "no verifiable evidence", "無法核實", "無法核實", "无法核实"]),
            ("local_source_review", ["Select and reauthorize", "Select and reauthorise", "重新授權", "重新授權", "重新授权"]),
            ("local_access_removed", ["Video access was removed", "Video access was removed", "存取權已撤銷", "存取權已撤銷", "访问权限已撤销"]),
            ("local_finish_draft", ["Finish or discard", "Finish or discard", "完成或捨棄", "完成或捨棄", "完成或丢弃"]),
        ];
        for (key, fragments) in cases {
            let mut display = StatusDisplay { key, counts:None, shown:String::new() };
            for lang in 0..5 {
                let text = display.render(lang).unwrap();
                assert!(text.contains(fragments[lang as usize]), "{key} {lang}");
            }
            display.shown = display.render(0).unwrap();
            assert!(display.still_shown(&display.shown));
            assert!(!display.still_shown("a later response"));
            assert_eq!(display.render(0).as_deref(), Some(display.shown.as_str()));
        }
    }

    // OpenAI-Codex_CenterWireAN: Invalid local traces must not invalidate ordinary evidence.
    #[test]
    fn trace_anchor_is_strictly_local_and_bounded() {
        assert_eq!(trace_anchor(""), Some(4));
        for (value, expected) in [("0",0),("1",1),("2",2),("3",3),("5",5),("6",6),("7",7),("8",8)] {
            assert_eq!(trace_anchor(value), Some(expected));
        }
        for value in ["4", "9", "-1", "00", " 0", "0 ", "４", "18446744073709551616"] {
            assert_eq!(trace_anchor(value), None);
        }
    }

    #[test]
    fn center_traces_require_exact_scope_time_and_continuity() {
        let (mut p, old, mut fresh, grant) = decoded_fixture();
        p.edits.region_right = "160".into();
        p.edits.region_bottom = "160".into();
        let job = p.job.as_mut().unwrap();
        job.rect = [0, 0, 160, 160];
        job.review_budget = 5;
        p.cue_scope = Some(RegionScope { session:1, authorization:1 });
        p.ingest_first_ms = Some(100);
        p.ingest_times = vec![100, 110, 120, 130, 140];
        p.ingest_metrics = vec![(0, None, None); 5];
        p.ingest_cues = vec![None; 5];
        p.ingest_patches = vec![PatchCues::default(); 5];
        let third = CenterTrace { anchor:4, first_ms:100, at_ms:120, frames:3, dx_px:0, dy_px:0 };
        let fourth = CenterTrace { at_ms:130, frames:4, dx_px:10, ..third };
        p.ingest_traces = vec![None, None, Some(third), Some(fourth), None];
        fresh.extra.insert("analysis_counts".into(), json!({"processed":5,"retained":5}));
        let rect = [0, 0, 160, 160];
        let interval = (0, 1000);
        assert_eq!(trace_channel(&p, interval, rect), p.ingest_traces);
        p.trace_anchor = 0;
        p.ingest_traces = vec![None, None, Some(CenterTrace { anchor:0, ..third }),
            Some(CenterTrace { anchor:0, ..fourth }), None];
        assert_eq!(trace_channel(&p, interval, rect), p.ingest_traces);
        p.trace_anchor = 4;
        p.ingest_traces = vec![None, None, Some(third), Some(fourth), None];
        let decoded = decoded_ingest(&p, &old, &fresh, &grant).unwrap();
        assert_eq!(decoded[2].trace, Some(third));
        assert_eq!(decoded[3].trace, Some(fourth));
        assert!(checked_trace(Some(third), rect, 121, 100).is_none());
        assert!(checked_trace(Some(third), rect, 120, 101).is_none());
        assert!(checked_trace(Some(CenterTrace { dx_px:1, ..third }), rect, 120, 100).is_none());
        for bad in [
            vec![None, None, Some(third), Some(CenterTrace { dx_px:30, ..fourth }), None],
            vec![None, None, Some(third), Some(CenterTrace { frames:3, ..fourth }), None],
            vec![None, None, Some(third), None, Some(CenterTrace { at_ms:140, frames:5, ..fourth })],
            vec![None, None, Some(CenterTrace { first_ms:101, ..third }), Some(fourth), None],
            vec![None, None, Some(CenterTrace { anchor:0, ..third }), Some(fourth), None],
            vec![None, None, Some(CenterTrace { anchor:9, ..third }), Some(fourth), None],
        ] {
            p.ingest_traces = bad;
            assert_eq!(trace_channel(&p, interval, rect), vec![None; 5]);
            let decoded = decoded_ingest(&p, &old, &fresh, &grant).unwrap();
            assert_eq!(decoded.len(), 5);
            assert!(decoded.iter().all(|d| d.trace.is_none()));
        }
        p.ingest_traces = vec![None, None, Some(third), Some(fourth), None];
        p.cue_scope = None;
        assert_eq!(trace_channel(&p, interval, rect), vec![None; 5]);
        p.cue_scope = Some(RegionScope { session:0, authorization:1 });
        assert_eq!(trace_channel(&p, interval, rect), vec![None; 5]);
        p.cue_scope = Some(RegionScope { session:1, authorization:1 });
        assert_eq!(trace_channel(&p, (101, 1000), rect), vec![None; 5]);
        assert_eq!(trace_channel(&p, interval, [0, 0, 64, 64]), vec![None; 5]);
    }

    #[test]
    fn moments_require_exact_native_metrics_and_live_scope() {
        let (p, old, fresh, grant) = decoded_fixture();
        let decoded = decoded_ingest(&p, &old, &fresh, &grant).unwrap();
        let moment = view::Moment { frame_ms:100, start_ms:0, end_ms:1000, change_milli:5, dx:None, dy:None };
        let mut v = fresh.clone(); v.moments.push(moment.clone());
        assert!(moment_proven(&moment, &p.context, p.epoch, &grant, &p.edits, &v, &decoded));
        assert!(!moment_proven(&moment, &p.context, p.epoch + 1, &grant, &p.edits, &v, &decoded));
        let mut wrong = moment.clone(); wrong.change_milli = 6;
        v.moments[0] = wrong.clone();
        assert!(!moment_proven(&wrong, &p.context, p.epoch, &grant, &p.edits, &v, &decoded));
        v.moments[0] = moment.clone(); v.extra.insert("area_revision".into(), json!(8));
        assert!(!moment_proven(&moment, &p.context, p.epoch, &grant, &p.edits, &v, &decoded));
        assert!(input_in_window("0", &moment));
        assert!(input_in_window("", &moment));
        assert!(input_in_window("999", &moment));
        assert!(!input_in_window("1000", &moment));
        assert!(!input_in_window("-1", &moment));
        assert!(!input_in_window(" 100", &moment));
        assert!(!input_in_window("１００", &moment));
        assert_eq!(annotation_ms("01:02:03.4"), Some(3_723_400));
        assert_eq!(annotation_ms("0"), Some(0));
        for s in ["1:2:03", "1:60:00", "1:00:60", "+1", "1.0", "1:00:00.", "1:00:00.1234"] {
            assert!(annotation_ms(s).is_none());
        }
    }

    #[test]
    fn moment_wire_is_bounded_ordered_and_exact() {
        let mut base = storage_value(1, &"c".repeat(32));
        base["region_authorized"] = json!(true);
        base["moments"] = json!([{"frame_ms":100,"start_ms":0,"end_ms":1000,"change_milli":5,"dx":null,"dy":null}]);
        assert!(View::parse(base.clone()).is_some());
        for (key, value) in [("frame_ms",json!(1000)), ("start_ms",json!(101)),
            ("end_ms",json!(1001)), ("change_milli",json!(1001)), ("dx",json!(1)), ("dy",json!(true))] {
            let mut bad = base.clone(); bad["moments"][0][key] = value;
            assert!(View::parse(bad).is_none());
        }
        let mut missing = base.clone(); missing["moments"][0].as_object_mut().unwrap().remove("dx");
        assert!(View::parse(missing).is_none());
        let mut extra = base.clone(); extra["moments"][0]["label"] = json!("input");
        assert!(View::parse(extra).is_none());
        let mut duplicate = base.clone();
        let row = duplicate["moments"][0].clone(); duplicate["moments"].as_array_mut().unwrap().push(row);
        assert!(View::parse(duplicate).is_none());
        let mut unauthorized = base.clone(); unauthorized["region_authorized"] = json!(false);
        assert!(View::parse(unauthorized).is_none());
        base["moments"][0]["start_ms"] = json!(100); base["moments"][0]["end_ms"] = json!(101);
        assert!(View::parse(base).is_some());
    }

    #[test]
    fn decoded_proof_requires_the_acknowledged_exact_ingest_scope() {
        let (mut p, old, fresh, grant) = decoded_fixture();
        let decoded = decoded_ingest(&p, &old, &fresh, &grant).unwrap();
        assert_eq!(decoded.len(), 2);
        assert!(decoded[0].matches(&p.context, 0, &grant, &p.edits, &fresh, 100));
        assert!(!decoded[0].matches(&p.context, 1, &grant, &p.edits, &fresh, 100));
        assert!(!decoded[0].matches(&p.context, 0, &grant, &p.edits, &fresh, 101));
        let mut changed = fresh.clone(); changed.extra.insert("area_revision".into(), json!(8));
        assert!(decoded_ingest(&p, &old, &changed, &grant).is_none());
        assert!(!decoded[0].matches(&p.context, 0, &grant, &p.edits, &changed, 100));
        p.ingest_times = vec![200, 100];
        assert!(decoded_ingest(&p, &old, &fresh, &grant).is_none());
        p.ingest_times = vec![100, 100];
        assert!(decoded_ingest(&p, &old, &fresh, &grant).is_none());
        p.ingest_times = vec![100, 1000];
        assert!(decoded_ingest(&p, &old, &fresh, &grant).is_none());
    }

    #[test]
    fn manual_proof_requires_one_new_row_at_the_locally_decoded_time() {
        let (ingest, old, analyzed, grant) = decoded_fixture();
        let decoded = decoded_ingest(&ingest, &old, &analyzed, &grant).unwrap();
        let mut save = pending_review("save-annotation", true);
        save.edits = ingest.edits.clone(); save.edits.annotation_time = "100".into();
        let mut saved = analyzed.clone(); saved.status_code = view::StatusCode::Saved;
        saved.observations.push(view::Entry { title:"c".repeat(32), detail:"100 ms · binding".into(), status:"confirmed".into() });
        let proof = annotation_evidence(&save, &old, &saved, &grant, 0, &decoded).unwrap();
        assert_eq!(proof.proposal, "c".repeat(32)); assert_eq!(proof.at_ms, 100);
        assert_eq!(proof.scope_id, "d".repeat(32)); assert_eq!(proof.authorization_id, "f".repeat(32));
        assert!(annotation_evidence(&save, &old, &saved, &grant, 0, &[]).is_none());
        assert!(annotation_evidence(&save, &old, &saved, &grant, 1, &decoded).is_none());
        save.edits.annotation_time = "101".into();
        assert!(annotation_evidence(&save, &old, &saved, &grant, 0, &decoded).is_none());
        save.edits.annotation_time = "100".into();
        saved.observations[0].detail = "200 ms · binding".into();
        assert!(annotation_evidence(&save, &old, &saved, &grant, 0, &decoded).is_none());
        saved.observations[0].detail = "100 ms · binding".into();
        saved.observations.push(view::Entry { title:"d".repeat(32), detail:"100 ms · binding".into(), status:"confirmed".into() });
        assert!(annotation_evidence(&save, &old, &saved, &grant, 0, &decoded).is_none());
    }

    #[test]
    fn review_selection_requires_a_current_receipt_even_for_rejection() {
        let mut v = View::parse(observation_fixture(0)).unwrap();
        v.can_review = true;
        let proposal = "c".repeat(32);
        let evidence = v.selected_evidence.as_mut().unwrap();
        evidence.can_confirm = false;
        evidence.can_correct = false;
        // Rejecting a verified suggestion does not require a recognized label.
        assert!(review_selection(&v, 0, &proposal));
        assert!(!review_selection(&v, 1, &proposal));
        assert!(!review_selection(&v, 0, &"d".repeat(32)));
        v.can_review = false;
        assert!(!review_selection(&v, 0, &proposal));
        v.can_review = true; v.busy = true;
        assert!(!review_selection(&v, 0, &proposal));
        v.busy = false; v.paused = true;
        assert!(!review_selection(&v, 0, &proposal));
        v.paused = false;
        v.selected_evidence.as_mut().unwrap().receipt = "invalid".into();
        assert!(!review_selection(&v, 0, &proposal));
        assert!(!review_selection(&View::parse(observation_fixture(-1)).unwrap(), -1, &proposal));
    }

    #[test]
    fn observation_receipts_bind_the_visible_row_clip_and_write() {
        let selected = View::parse(observation_fixture(0)).unwrap();
        let mut select = pending_review("select-observation", false);
        select.observation = observation_target(&selected, 0, false);
        assert!(observation_reply(&select, &selected));
        let other = View::parse(observation_fixture(1)).unwrap();
        assert!(!observation_reply(&select, &other));
        let mut confirm = pending_review("confirm-observation", true);
        confirm.observation = observation_target(&selected, 0, true);
        assert!(!VideoHost::write_ack(&confirm, &selected));
        let mut saved = observation_fixture(-1);
        saved["status_code"] = json!("saved");
        let saved_view = View::parse(saved.clone()).unwrap();
        assert!(VideoHost::write_ack(&confirm, &saved_view));
        saved["observations"][0]["title"] = json!("d".repeat(32));
        saved["observations"][1]["title"] = json!("c".repeat(32));
        assert!(!VideoHost::write_ack(&confirm, &View::parse(saved).unwrap()));
        confirm.action = "correct-observation".into();
        confirm.observation.as_mut().unwrap().receipt = None;
        assert!(!VideoHost::write_ack(&confirm, &saved_view));
        let clear = pending_review("clear-observation", false);
        assert!(!observation_reply(&clear, &selected));
        assert!(observation_reply(&clear, &View::parse(observation_fixture(-1)).unwrap()));
    }

    #[test]
    fn provenance_is_pruned_on_source_or_context_change() {
        let mut v = View::parse(observation_fixture(0)).unwrap();
        v.region_authorized = true; v.extra.insert("area_revision".into(), json!(7));
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        let grant = Grant { context:ctx.clone(), clip:"a".repeat(32), digest:"e".repeat(64), path:fixture_clip_path().into() };
        let proof = ReviewEvidence { context:ctx.clone(), proposal:"c".repeat(32), clip:grant.clip.clone(),
            digest:grant.digest.clone(), path:grant.path.clone(), interval:(0,1000), rect:[0,0,10,10], masks:vec![],
            scope_id:"d".repeat(32), authorization_id:"f".repeat(32), area_revision:7, at_ms:100 };
        let mut proofs = vec![proof.clone(), ReviewEvidence { proposal:"f".repeat(32), ..proof.clone() }];
        retain_evidence(&mut proofs, &ctx, Some(&grant), &v);
        assert_eq!(proofs.len(), 1);
        let mut rebound = grant.clone(); rebound.path = "/local/other.mp4".into();
        retain_evidence(&mut proofs, &ctx, Some(&rebound), &v);
        assert!(proofs.is_empty());
        proofs.push(proof.clone());
        let mut other = ctx.clone(); other.game = "d".repeat(32);
        retain_evidence(&mut proofs, &other, Some(&grant), &v);
        assert!(proofs.is_empty());
        proofs.push(proof);
        retain_evidence(&mut proofs, &ctx, None, &v);
        assert!(proofs.is_empty());
    }

    #[test]
    fn review_evidence_requires_matching_source_scope_and_live_authority() {
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        let grant = Grant { context:ctx.clone(), clip:"a".repeat(32), digest:"e".repeat(64), path:fixture_clip_path().into() };
        let evidence = ReviewEvidence { context:ctx, proposal:"c".repeat(32), clip:grant.clip.clone(),
            digest:grant.digest.clone(), path:grant.path.clone(), interval:(0,1000), rect:[0,0,10,10], masks:vec![],
            scope_id:"d".repeat(32), authorization_id:"f".repeat(32), area_revision:7, at_ms:100 };
        let edits = Edits { clip_start:"0".into(), clip_end:"1000".into(), region_left:"0".into(),
            region_top:"0".into(), region_right:"10".into(), region_bottom:"10".into(), ..Edits::default() };
        let mut view = storage_fixture(1, &"c".repeat(32));
        view.region_authorized = true;
        view.extra.insert("area_revision".into(), json!(7));
        assert!(evidence.matches(&"c".repeat(32), &grant, &edits, &view));
        assert!(!evidence.matches(&"d".repeat(32), &grant, &edits, &view));
        let mut other = grant.clone(); other.clip = "d".repeat(32);
        assert!(!evidence.matches(&"c".repeat(32), &other, &edits, &view));
        other = grant.clone(); other.digest = "f".repeat(64);
        assert!(!evidence.matches(&"c".repeat(32), &other, &edits, &view));
        let mut changed = edits.clone(); changed.region_right = "9".into();
        assert!(!evidence.matches(&"c".repeat(32), &grant, &changed, &view));
        changed = edits.clone(); changed.clip_end = "999".into();
        assert!(!evidence.matches(&"c".repeat(32), &grant, &changed, &view));
        view.region_authorized = false;
        assert!(!evidence.matches(&"c".repeat(32), &grant, &edits, &view));
    }

    #[test]
    fn recovery_requires_exact_owned_selection_and_distinct_local_paths() {
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        let id = "d".repeat(32);
        let value = recovery_fixture();
        let v = View::parse(value.clone()).unwrap();
        // Unknown file size and references do not authorize cleanup, but can be reviewed.
        assert!(!view::storage_known(&v.storage_items[0]));
        assert!(!v.cleanup_allowed());
        assert_eq!(v.recovery_choice().map(|r| r.id.as_str()), Some(id.as_str()));
        let st = VideoHost::storage_challenge(&v, &ctx, "review-recovery", &id, None).unwrap();
        assert!(VideoHost::storage_current(&v, &ctx, &st));
        assert!(VideoHost::storage_challenge(&v, &ctx, "review-recovery", &"e".repeat(32), None).is_none());
        assert!(VideoHost::storage_challenge(&v, &ctx, "review-recovery", &id, Some(&st)).is_none());
        for (field, wrong) in [
            ("intent_id", json!("e".repeat(32))), ("intent_state", json!("committed")),
            ("staging_path", json!("relative.tmp")), ("stage", json!(2)),
            ("clip_id", json!("e".repeat(32))), ("index", json!(1)),
        ] {
            let mut bad = value.clone(); bad["confirmation"]["details"][field] = wrong;
            let bad = View::parse(bad).unwrap();
            assert!(VideoHost::storage_challenge(&bad, &ctx, "review-recovery", &id, None).is_none());
            assert!(!VideoHost::storage_current(&bad, &ctx, &st));
        }
        let mut same = value.clone();
        same["confirmation"]["details"]["staging_path"] = same["review_path"].clone();
        assert!(VideoHost::storage_challenge(&View::parse(same).unwrap(), &ctx, "review-recovery", &id, None).is_none());
        let mut extra = value.clone(); extra["confirmation"]["details"]["unexpected"] = json!(true);
        assert!(VideoHost::storage_challenge(&View::parse(extra).unwrap(), &ctx, "review-recovery", &id, None).is_none());
        let mut manual = value.clone(); manual["manual_recovery_required"] = json!(true);
        let manual = View::parse(manual).unwrap();
        assert!(manual.recovery_manual() && !manual.cleanup_allowed());
        assert!(VideoHost::storage_challenge(&manual, &ctx, "review-recovery", &id, None).is_none());
        let mut unknown = value; unknown["storage_recoveries"][0]["state"] = json!("committed");
        let unknown = View::parse(unknown).unwrap();
        assert!(unknown.recovery_manual() && unknown.recovery_choice().is_none());
        assert!(VideoHost::storage_challenge(&unknown, &ctx, "review-recovery", &id, None).is_none());
    }

    #[test]
    fn recovery_ack_requires_saved_and_no_remaining_intent() {
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        let id = "d".repeat(32);
        let value = recovery_fixture();
        let v = View::parse(value.clone()).unwrap();
        let st = VideoHost::storage_challenge(&v, &ctx, "review-recovery", &id, None).unwrap();
        let mut p = pending_review("confirm-review", true);
        p.storage_review = Some(st);
        assert!(!VideoHost::write_ack(&p, &v));
        let mut saved = value;
        saved.as_object_mut().unwrap().remove("confirmation");
        saved["status_code"] = json!("saved");
        saved["review_stage"] = json!(0);
        saved["review_kind"] = json!("");
        saved["review_token"] = json!("");
        saved["review_path"] = json!("");
        saved["storage_recoveries"] = json!([]);
        assert!(VideoHost::write_ack(&p, &View::parse(saved.clone()).unwrap()));
        saved["status_code"] = json!("committed_stage_retained");
        assert!(!VideoHost::write_ack(&p, &View::parse(saved.clone()).unwrap()));
        saved["status_code"] = json!("saved");
        saved["storage_recoveries"] = json!([{"id":id,"state":"staged"}]);
        assert!(!VideoHost::write_ack(&p, &View::parse(saved).unwrap()));
    }

    #[test]
    fn release_refresh_restores_capabilities_without_replacing_the_view() {
        let mut old = storage_fixture(1, &"c".repeat(32));
        old.busy = true; old.can_edit = false; old.can_analyze = false; old.can_transfer = false;
        let mut fresh = storage_fixture(1, &"c".repeat(32));
        fresh.status_code = view::StatusCode::Ready;
        fresh.extra.remove("confirmation");
        fresh.extra.insert("review_stage".into(), json!(0));
        fresh.can_edit = true; fresh.can_analyze = true; fresh.can_transfer = true;
        let original_token = old.extra.get("review_token").cloned();
        assert!(old.update_availability(&fresh));
        assert!(!old.busy && old.can_edit && old.can_analyze && old.can_transfer);
        assert_eq!(old.extra.get("review_token").cloned(), original_token);
        assert!(old.extra.contains_key("confirmation"));

        fresh.busy = true;
        assert!(!old.update_availability(&fresh));
        fresh.busy = false;
        fresh.storage_items[0].clip_sha256 = "f".repeat(64);
        assert!(!old.update_availability(&fresh));
        fresh.storage_items[0].clip_sha256 = old.storage_items[0].clip_sha256.clone();
        fresh.extra.insert("confirmation".into(), json!({}));
        assert!(!old.update_availability(&fresh));
    }

    #[test]
    fn release_keeps_the_original_page_generation() {
        let mut host = VideoHost::default();
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        host.epoch = 8;
        host.release(ctx, 7, Edits::default(), "finish-preview", "c".repeat(32));
        assert_eq!(host.releases.front().map(|r| r.epoch), Some(7));
        assert!(host.refresh_after_release.is_none());
    }

    #[test]
    fn size_reply_shape_is_exact() {
        let mut value = storage_value(1, &"c".repeat(32));
        value["size_job"] = json!({"job_id":"d".repeat(32), "game_id":"b".repeat(32),
            "clip_id":"a".repeat(32), "clip_sha256":"e".repeat(64)});
        assert!(View::parse(value.clone()).is_some());
        let mut wrong = value.clone(); wrong["size_job"]["extra"] = json!(true);
        assert!(View::parse(wrong).is_none());
        let mut wrong = value; wrong["size_job"]["clip_sha256"] = json!("not a digest");
        assert!(View::parse(wrong).is_none());
    }

    #[test]
    fn storage_reviews_require_exact_selection_and_distinct_second_token() {
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        let first = "c".repeat(32);
        let second = "d".repeat(32);
        let v = storage_fixture(1, &first);
        let st = VideoHost::storage_challenge(&v, &ctx, "review-delete", "0", None).unwrap();
        assert!(VideoHost::storage_current(&v, &ctx, &st));
        assert!(VideoHost::storage_challenge(&v, &ctx, "review-delete", "1", None).is_none());
        assert!(VideoHost::storage_challenge(&v, &ctx, "review-delete", "0", Some(&st)).is_none());
        let next = storage_fixture(2, &second);
        assert!(VideoHost::storage_challenge(&next, &ctx, "confirm-review", &first, Some(&st)).is_some());
        assert!(VideoHost::storage_challenge(&storage_fixture(2, &first), &ctx,
            "confirm-review", &first, Some(&st)).is_none());
        let mut wrong = next.clone();
        wrong.storage_items[0].references.clear();
        assert!(VideoHost::storage_challenge(&wrong, &ctx, "confirm-review", &first, Some(&st)).is_none());
        let mut wrong = next.clone();
        wrong.storage_items[0].clip_sha256 = "f".repeat(64);
        assert!(VideoHost::storage_challenge(&wrong, &ctx, "confirm-review", &first, Some(&st)).is_none());
        let mut wrong = next.clone();
        wrong.storage_items[0].path.push('x');
        assert!(VideoHost::storage_challenge(&wrong, &ctx, "confirm-review", &first, Some(&st)).is_none());
        let mut wrong = ctx.clone();
        wrong.game = "e".repeat(32);
        assert!(VideoHost::storage_challenge(&next, &wrong, "confirm-review", &first, Some(&st)).is_none());
        assert!(!VideoHost::storage_current(&next, &ctx, &st));
    }

    #[test]
    fn revoked_status_and_failed_cleanup_never_queue_another_request() {
        assert!(revoked_status(view::StatusCode::Invalid) && revoked_status(view::StatusCode::Changed));
        assert!(revoked_status(view::StatusCode::ExportUncertain));
        assert!(!revoked_status(view::StatusCode::Ready));
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        let mut host = VideoHost::default();
        host.revoke_needed = true;
        for _ in 0..100 { host.release(ctx.clone(), 0, Edits::default(), "cancel-job", String::new()); }
        assert!(host.releases.is_empty() && host.pending.is_none());
        host.revoke_needed = false; host.faulted = true;
        host.release(ctx, 0, Edits::default(), "finish-preview", "c".repeat(32));
        assert!(host.releases.is_empty() && host.pending.is_none());
    }

    fn pending_review(action: &str, write: bool) -> Pending {
        Pending {
            id:7, context:Context { root:"/local".into(), index:0, game:"b".repeat(32) },
            epoch:0, action:action.into(), value:String::new(), edits:Edits::default(),
            write, fingerprint:None, job:None, confirmation:None, storage_review:None, release:false, batch:None, observation:None, lang:0, ingest_times:vec![], ingest_metrics:vec![], reference:None, cue_scope:None, ingest_cues:vec![], ingest_patches:vec![], ingest_traces:vec![], ingest_first_ms:None, trace_anchor:4, recheck:None, ingest_wire:None, visual_focus:None, sync_before:None,
        }
    }

    #[test]
    fn focus_loss_discards_only_pending_prediction_reads() {
        let mut host = VideoHost::default();
        host.pending = Some(pending_review("predict", false));
        host.invalidate_pending_prediction();
        host.invalidate_pending_prediction();
        assert_eq!(host.invalid_prediction_id, Some(7));
        let mut host = VideoHost::default();
        for action in ["ingest", "confirm-review", "save-annotation"] {
            host.pending = Some(pending_review(action, true));
            host.invalidate_pending_prediction();
            assert!(host.invalid_prediction_id.is_none());
        }
    }
    #[test]
    fn focus_loss_invalidates_only_review_requests() {
        for action in ["review-area", "reload", "merge", "review-delete", "review-unlink",
            "review-clear-cache", "review-recovery", "confirm-review"] {
            assert!(review_request(&pending_review(action, false)));
            assert!(review_request(&pending_review(action, true)));
        }
        for action in ["ingest", "analyze", "seek", "pause", "resume", "export", "add-clip"] {
            let mut host = VideoHost::default();
            host.pending = Some(pending_review(action, true));
            host.invalidate_pending_review();
            assert!(host.invalid_review_id.is_none());
        }
        let mut host = VideoHost::default();
        host.pending = Some(pending_review("confirm-review", true));
        host.invalidate_pending_review();
        host.invalidate_pending_review();
        assert_eq!(host.invalid_review_id, Some(7));
        let mut release = pending_review("confirm-review", false);
        release.release = true;
        assert!(!review_request(&release));
    }

    #[test]
    // OpenAI-Codex_CacheViewAO: A cache acknowledgement cannot authorize a different source.
    fn cache_ack_requires_the_current_ticket_and_target() {
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        let token = "c".repeat(32);
        let mut raw = storage_value(1, &token);
        raw["confirmation"]["kind"] = json!("review-clear-cache");
        raw["review_kind"] = json!("clear_cache");
        raw["area_revision"] = json!(7);
        raw["region_authorized"] = json!(true);
        let old = View::parse(raw).unwrap();
        let st = VideoHost::storage_challenge(&old, &ctx, "review-clear-cache", "0", None).unwrap();
        let mut p = pending_review("confirm-review", true);
        p.value = token; p.confirmation = Some("review-clear-cache".into()); p.storage_review = Some(st);
        let mut saved = old.clone();
        saved.status_code = view::StatusCode::Saved; saved.region_authorized = false;
        saved.extra.remove("confirmation"); saved.extra.insert("area_revision".into(), json!(8));
        saved.extra.insert("review_stage".into(), json!(0));
        for key in ["review_kind", "review_token", "review_path", "review_detail"] {
            saved.extra.insert(key.into(), json!(""));
        }
        assert!(VideoHost::cache_ack(&p, &old, &saved));
        assert_eq!(VideoHost::late_review(&p, &saved), LateReview::Invalid);
        let mut wrong = p.storage_review.clone().unwrap();
        wrong.area_revision = Some(6); p.storage_review = Some(wrong);
        assert!(!VideoHost::cache_ack(&p, &old, &saved));
        p.storage_review = VideoHost::storage_challenge(&old, &ctx, "review-clear-cache", "0", None);
        for change in 0..8 {
            let mut bad = saved.clone();
            match change {
                0 => bad.region_authorized = true,
                1 => bad.busy = true,
                2 => bad.paused = true,
                3 => bad.position = 0.5,
                4 => bad.storage_items[0].clip_sha256 = "f".repeat(64),
                5 => { bad.extra.insert("area_revision".into(), json!(7)); },
                6 => { bad.extra.insert("confirmation".into(), json!({})); },
                _ => { bad.extra.insert("review_stage".into(), json!(true)); },
            }
            assert!(!VideoHost::cache_ack(&p, &old, &bad));
        }
        p.value = "d".repeat(32);
        assert!(!VideoHost::cache_ack(&p, &old, &saved));
        p.value = p.storage_review.as_ref().unwrap().token.clone();
        p.action = "cancel-review".into();
        assert!(!VideoHost::cache_ack(&p, &old, &saved));
    }

    #[test]
    fn cache_ack_for_another_clip_preserves_the_current_view() {
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        let token = "c".repeat(32);
        let mut raw = storage_value(1, &token);
        let clip = raw["clips"][0].clone();
        let mut clip2 = clip.clone(); clip2["path"] = json!(format!("{}2", fixture_clip_path()));
        let mut row = raw["storage_items"][0].clone();
        row["title"] = json!("d".repeat(32)); row["path"] = clip2["path"].clone();
        row["clip_sha256"] = json!("f".repeat(64));
        raw["clips"].as_array_mut().unwrap().push(clip2);
        raw["storage_items"].as_array_mut().unwrap().push(row.clone());
        raw["storage_index"] = json!(1); raw["region_authorized"] = json!(true);
        raw["area_revision"] = json!(7); raw["confirmation"]["kind"] = json!("review-clear-cache");
        raw["confirmation"]["details"]["index"] = json!(1);
        raw["confirmation"]["details"]["clip_id"] = row["title"].clone();
        raw["confirmation"]["details"]["path"] = row["path"].clone();
        raw["review_kind"] = json!("clear_cache"); raw["review_path"] = row["path"].clone();
        let old = View::parse(raw).unwrap();
        let mut p = pending_review("confirm-review", true);
        p.value = token; p.confirmation = Some("review-clear-cache".into());
        p.storage_review = VideoHost::storage_challenge(&old, &ctx, "review-clear-cache", "1", None);
        assert!(p.storage_review.is_some());
        let mut saved = old.clone(); saved.status_code = view::StatusCode::Saved;
        saved.extra.remove("confirmation"); saved.extra.insert("review_stage".into(), json!(0));
        for key in ["review_kind", "review_token", "review_path", "review_detail"] {
            saved.extra.insert(key.into(), json!(""));
        }
        assert!(VideoHost::cache_ack(&p, &old, &saved));
        saved.region_authorized = false;
        assert!(!VideoHost::cache_ack(&p, &old, &saved));
        saved.region_authorized = true; saved.extra.insert("area_revision".into(), json!(8));
        assert!(!VideoHost::cache_ack(&p, &old, &saved));
    }

    #[test]
    fn cache_eviction_keeps_other_sources_and_drafts() {
        let (p, old, fresh, grant) = decoded_fixture();
        let frames = decoded_ingest(&p, &old, &fresh, &grant).unwrap();
        let mut other = frames[0].clone();
        other.grant.clip = "d".repeat(32); other.grant.digest = "f".repeat(64);
        other.grant.path = format!("{}2", fixture_clip_path());
        let st = StorageReview { kind:"review-clear-cache".into(), clip:grant.clip.clone(),
            path:grant.path.clone(), digest:grant.digest.clone(), index:0, stage:1,
            token:"c".repeat(32), recovery:None, area_revision:Some(7) };
        let mut host = VideoHost::default();
        host.context = Some(p.context.clone()); host.bound.push(grant.clone());
        host.baseline = Some(p.edits.clone()); host.dirty = true;
        host.review_evidence = vec![frames[0].proposal("1".repeat(32)), other.proposal("2".repeat(32))];
        host.decoded_evidence = vec![frames[0].clone(), other.clone()];
        host.forget_cache_records(&p.context, &st);
        assert_eq!(host.decoded_evidence.len(), 1); assert!(host.decoded_evidence[0].grant == other.grant);
        assert_eq!(host.review_evidence.len(), 1); assert_eq!(host.review_evidence[0].clip, other.grant.clip);
        assert!(host.bound == vec![grant]); assert_eq!(host.baseline.as_ref(), Some(&p.edits));
        assert!(host.dirty);
    }

    #[test]
    fn late_review_cancels_new_ticket_but_accepts_a_verified_write() {
        let ctx = Context { root:"/local".into(), index:0, game:"b".repeat(32) };
        let first = "c".repeat(32);
        let second = "d".repeat(32);
        let initial = pending_review("review-delete", false);
        let v = storage_fixture(1, &first);
        assert_eq!(VideoHost::late_review(&initial, &v), LateReview::Cancel);
        let st = VideoHost::storage_challenge(&v, &ctx, "review-delete", "0", None).unwrap();
        let mut confirm = pending_review("confirm-review", true);
        confirm.value = first.clone(); confirm.confirmation = Some("review-delete".into());
        confirm.storage_review = Some(st.clone());
        let next = storage_fixture(2, &second);
        assert_eq!(VideoHost::late_review(&confirm, &next), LateReview::Cancel);
        assert_eq!(VideoHost::late_review(&confirm, &storage_fixture(2, &first)), LateReview::Invalid);
        let st2 = VideoHost::storage_challenge(&next, &ctx, "confirm-review", &first, Some(&st)).unwrap();
        confirm.storage_review = Some(st2); confirm.value = second;
        let mut saved = storage_value(2, &first);
        saved.as_object_mut().unwrap().remove("confirmation");
        saved["status_code"] = json!("saved"); saved["review_stage"] = json!(0);
        assert_eq!(VideoHost::late_review(&confirm, &View::parse(saved).unwrap()), LateReview::Committed);
    }

    #[test]
    fn revocation_waits_for_the_outstanding_write() {
        let mut host = VideoHost::default();
        host.revoke_needed = true;
        assert!(host.revoke_required());
        host.pending = Some(Pending {
            id:1, context:Context { root:"/local".into(), index:0, game:"b".repeat(32) },
            epoch:0, action:"export".into(), value:String::new(), edits:Edits::default(),
            write:true, fingerprint:None, job:None, confirmation:None, storage_review:None, release:false, batch:None, observation:None, lang:0, ingest_times:vec![], ingest_metrics:vec![], reference:None, cue_scope:None, ingest_cues:vec![], ingest_patches:vec![], ingest_traces:vec![], ingest_first_ms:None, trace_anchor:4, recheck:None, ingest_wire:None, visual_focus:None, sync_before:None,
        });
        assert!(!host.revoke_required());
        host.pending = None;
        assert!(host.revoke_required());
    }

    #[test]
    fn view_rejects_unknown_fields_and_invalid_control_evidence() {
        let token = "c".repeat(32);
        let base = storage_value(1, &token);
        let mut value = base.clone();
        value["job_control"] = json!({"job_id":"d".repeat(32),"paused":true});
        value["preview_at_ms"] = json!(125);
        value["storage_recoveries"] = json!([{"id":"a".repeat(32),"state":"prepared"}]);
        value["stop_jobs"] = json!([{"job_id":"d".repeat(32),"kind":"analysis"}]);
        let parsed = View::parse(value.clone()).unwrap();
        assert!(parsed.extra["job_control"]["paused"].as_bool().unwrap());
        assert!(VideoHost::stop_matches(&parsed.stop_jobs[0], &"d".repeat(32), true));
        assert!(!VideoHost::stop_matches(&parsed.stop_jobs[0], &"d".repeat(32), false));
        assert!(!VideoHost::stop_matches(&parsed.stop_jobs[0], &"e".repeat(32), true));
        let mut unknown = value.clone(); unknown["unexpected"] = json!({"nonempty":true});
        assert!(View::parse(unknown).is_none());
        let mut wrong = base.clone(); wrong["storage_items"][0]["clip_sha256"] = json!("A".repeat(64));
        assert!(View::parse(wrong).is_none());
        let mut wrong = base.clone(); wrong["storage_items"][0].as_object_mut().unwrap().remove("clip_sha256");
        assert!(View::parse(wrong).is_none());
        let mut wrong = base.clone(); wrong["status_code"] = json!("unrecognized");
        assert!(View::parse(wrong).is_none());
        let mut wrong = base.clone(); wrong["stop_jobs"] = json!([{"job_id":"d".repeat(32),"kind":"other"}]);
        assert!(View::parse(wrong).is_none());
        let mut wrong = base; wrong["storage_recoveries"] = json!([{"id":"a".repeat(32),"state":"staged","extra":true}]);
        assert!(View::parse(wrong).is_none());
    }

    #[test]
    fn export_destination_is_not_a_draft_but_other_edits_are() {
        let base = Edits::default();
        let mut current = base.clone();
        current.transfer_path = "/local/new.json".into();
        assert!(same_export_draft(&base, &current));
        current.annotation_label = "changed".into();
        assert!(!same_export_draft(&base, &current));
    }

    #[test]
    fn new_authorizations_use_decoder_interval_limits() {
        assert_eq!(supported_interval("0", "120000"), Some((0, 120000)));
        assert_eq!(supported_interval("0:58:00", "1:00:00"), Some((3480000, 3600000)));
        assert_eq!(supported_interval("00:00:01.2", "00:00:02.345"), Some((1200, 2345)));
        for (start, end) in [
            ("0", "120001"), ("3600000", "3600001"), ("1", "1"), ("2", "1"),
            ("0:0:01", "0:00:02"), ("0:00:1", "0:00:02"), ("0:60:00", "1:00:00"),
            ("0:00:60", "0:01:01"), ("+0", "1"), ("-1", "1"), ("０", "1"),
            ("0:00:01.", "0:00:02"), ("0:00:01.0001", "0:00:02"),
        ] { assert!(supported_interval(start, end).is_none()); }
    }

    #[test]
    fn video_tools_are_always_beside_the_executable() {
        #[cfg(windows)]
        let (exe, expected) = (Path::new(r"C:\Apps\ShadowPlayer\ShadowPlayer.exe"),
            Path::new(r"C:\Apps\ShadowPlayer\VideoTools"));
        #[cfg(not(windows))]
        let (exe, expected) = (Path::new("/opt/shadowplayer/ShadowPlayer"),
            Path::new("/opt/shadowplayer/VideoTools"));
        let root = video_tools_root(exe).unwrap();
        assert_eq!(root, expected);
        let suffix = if cfg!(windows) { ".exe" } else { "" };
        assert_eq!(root.join(format!("ffmpeg{suffix}")), expected.join(format!("ffmpeg{suffix}")));
        assert_eq!(root.join(format!("ffprobe{suffix}")), expected.join(format!("ffprobe{suffix}")));
        assert!(video_tools_root(Path::new("relative/ShadowPlayer")).is_none());
    }

    #[test]
    fn mask_drafts_are_detected_without_treating_whitespace_as_empty() {
        let empty = Edits::default();
        assert!(!mask_pending(&empty));
        for i in 0..4 {
            let mut e = empty.clone();
            match i {
                0 => e.mask_left = " ".into(),
                1 => e.mask_top = "1".into(),
                2 => e.mask_right = "2".into(),
                _ => e.mask_bottom = "3".into(),
            }
            assert!(mask_pending(&e));
        }
    }

    #[test]
    fn batch_ack_requires_exact_append_and_never_accepts_uncertain() {
        let mut base = storage_value(1, &"c".repeat(32));
        base.as_object_mut().unwrap().remove("confirmation");
        base["status_code"] = json!("saved");
        base["review_stage"] = json!(0);
        let prior = batch_rows(&View::parse(base.clone()).unwrap());
        let clip = json!({"title":"Clip 2","path":"/local/next.mp4","start":"0","end":"1000","status":""});
        let row = json!({"title":"d".repeat(32),"path":"/local/next.mp4","size":"42",
            "references":"1","delete_token":"","clip_sha256":"f".repeat(64)});
        let clip2 = json!({"title":"Clip 3","path":"/local/last.mp4","start":"0","end":"1000","status":""});
        let row2 = json!({"title":"e".repeat(32),"path":"/local/last.mp4","size":"10",
            "references":"1","delete_token":"","clip_sha256":"b".repeat(64)});
        let c = BatchCommit {
            draft: String::new(), prior,
            output: batch::BatchOutput {
                clips: vec![
                    batch::BatchClip { path:"/local/next.mp4".into(), clip_sha256:"f".repeat(64) },
                    batch::BatchClip { path:"/local/last.mp4".into(), clip_sha256:"b".repeat(64) },
                ],
                start_ms: 0, end_ms: 1000,
            },
        };
        base["clips"].as_array_mut().unwrap().push(clip);
        base["storage_items"].as_array_mut().unwrap().push(row);
        base["clips"].as_array_mut().unwrap().push(clip2);
        base["storage_items"].as_array_mut().unwrap().push(row2);
        let v = View::parse(base.clone()).unwrap();
        assert!(batch_ack(&c, &v));
        let mut wrong = v.clone(); wrong.storage_items[0].title = "e".repeat(32);
        assert!(!batch_ack(&c, &wrong));
        let mut wrong = v.clone(); wrong.storage_items[1].clip_sha256 = "a".repeat(64);
        assert!(!batch_ack(&c, &wrong));
        let mut wrong = v.clone(); wrong.clips[1].end = "1001".into();
        assert!(!batch_ack(&c, &wrong));
        let mut wrong = v.clone(); wrong.status_code = view::StatusCode::SaveUncertain;
        assert!(!batch_ack(&c, &wrong));
        let mut p = pending_review("add-clips", true);
        assert!(!VideoHost::write_ack(&p, &v));
        p.batch = Some(c);
        assert!(VideoHost::write_ack(&p, &v));
        p.action = "add-clip".into(); p.batch = None;
        assert!(!VideoHost::write_ack(&p, &wrong));
    }

    #[test]
    fn coordinates_times_and_digests_are_strict() {
        assert_eq!(edges("1", "2", "5", "8"), Some([1, 2, 4, 6]));
        assert_eq!(edges("5", "2", "1", "8"), None);
        assert_eq!(edges("-1", "2", "5", "8"), None);
        assert_eq!(milliseconds("01:02:03.4"), Some(3_723_400));
        assert_eq!(milliseconds("12000"), Some(12000));
        assert_eq!(milliseconds("00:60:00"), None);
        assert!(digest(&"a".repeat(64)).is_some());
        assert!(digest(&"A".repeat(64)).is_none());
        assert!(local_path("https://example.invalid/a.mp4").is_none());
    }
}
