/* OpenAI-Codex_Website02. Offline Snapshot 1.1.1 illustration.
   Windows 480c014071d300a2af8c08b9b39ba3de62262803
   Linux 7c5903dc9f9cbd2a765df3c583ec6f365c2d99bd
   Both src/rust/desktop/ui trees: 60964eccace39ac3e82e4f08da874b97b4981f93
   main.slint:33-66,226-256,455,550-554,581-605
   consent.slint:121-145,152-166,211-245
   home.slint:153-188,189-249,250-283
   practice.slint:753-775,781-803,815-875,1088-1098
   monitor.slint:294-352,374-385,483-513,531-577
   settings.slint:190-221,233-333,335-356,358-451
   studio_panel.slint:262-278,356; workspace.slint:714-759
   All values and operations are synthetic. No native code, files, devices,
   network, persistence, actual training, installation or game input.
   Platform choice identifies source evidence only. Browser rendering is not
   equivalent to native Windows or Linux acceptance. */
function initializeRelease() {
  "use strict";
  var names = ["首頁","遊戲監察","示範教學","模仿","AI 輔助","學習資料","設定","關於"];
  var nav = document.getElementById("nav");
  var content = document.getElementById("content");
  var status = document.getElementById("status");
  var shell = document.querySelector(".app-shell");
  var stopButton = document.getElementById("stop");
  var themeButton = document.getElementById("theme");
  var generation = 0;
  var pendingTimer = null;
  var icons = [
    "M3 10 10 4l7 6v7h-5v-5H8v5H3z",
    "M2 10s3-6 8-6 8 6 8 6-3 6-8 6-8-6-8-6z M8 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
    "M4 4h12v12H4z M7 8h6 M7 12h4",
    "M3 6h8l-2-2 M11 6 9 8 M17 14H9l2-2 M9 14l2 2",
    "M10 2 12 8l6 2-6 2-2 6-2-6-6-2 6-2z",
    "M3 6h6l2 2h6v9H3z",
    "M10 3v3 M10 14v3 M3 10h3 M14 10h3 M5 5l2 2 M13 13l2 2 M15 5l-2 2 M7 13l-2 2 M7 10a3 3 0 1 0 6 0 3 3 0 1 0-6 0",
    "M10 3a7 7 0 1 0 0 14 7 7 0 1 0 0-14 M10 9v5 M10 6v1"
  ];
  function fresh() {
    return { gate:"notice", consent:false, checked:false, remember:false, noticeOpen:false,
      page:0, theme:"dark", platform:"windows", run:"", paused:false, pending:false,
      samples:0, left:false, right:false, changed:false, trained:false, hits:0, rounds:0,
      sourceList:false, source:false, permission:false, capture:"", sourceCase:"normal",
      sourceLoad:"idle", review:"", packageCase:"valid", packageState:"idle",
      loaded:false, exportReady:false, rememberPrefs:false, updates:false, checkCase:"none",
      updateState:"idle", key:60, full:30, custom:false, draftKey:"60", draftFull:"30",
      language:"繁體中文（香港）", details:false };
  }
  var s = fresh();
  function announce(message) { status.textContent = message; }
  function btn(action, label, primary, disabled, pressed) {
    return '<button type="button" data-action="' + action + '"' +
      (primary ? ' class="primary"' : '') + (disabled ? ' disabled' : '') +
      (pressed === undefined ? '' : ' aria-pressed="' + pressed + '"') + '>' + label + '</button>';
  }
  function card(title, html) {
    return '<section class="card"><h2>' + title + '</h2>' + html + '</section>';
  }
  function row(html) { return '<div class="actions">' + html + '</div>'; }
  function p(text, cls) { return '<p' + (cls ? ' class="' + cls + '"' : '') + '>' + text + '</p>'; }
  function choice(id, label, values, selected) {
    return '<label for="' + id + '">' + label + ' <select id="' + id + '">' +
      values.map(function (v) {
        return '<option value="' + v[0] + '"' + (v[0] === selected ? ' selected' : '') + '>' + v[1] + '</option>';
      }).join("") + '</select></label>' +
      (["sourceCase","packageCase","checkCase"].indexOf(id) >= 0 ?
        p("更改情境僅影響下一次操作。","small") : "");
  }
  function ready() { return s.changed && s.samples >= 12 && s.left && s.right && !s.run; }
  function running() { return Boolean(s.run); }
  function gateView() {
    if (s.gate === "closed") {
      return '<div class="view"><h1>尚未進入工作區</h1>' +
        card("示例告示", p("你已取消或撤銷示例同意。工作區保持關閉。") +
          row(btn("notice","重新檢閱告示",true))) + '</div>';
    }
    return '<div class="view"><p class="eyebrow">Snapshot 1.1.1 · 首次使用</p><h1>使用 ShadowPlayer 前</h1>' +
      card("條款及私隱告示",
        p("這是互動示例。選擇同意不會訂立法律協議或保存任何資料。","warning") +
        p("原生程式僅會擷取你授權的來源，並使用你明確啟用的輸入。網絡及更新需要另外同意。") +
        row(btn("notice-details",s.noticeOpen ? "收合完整告示" : "展開告示摘要",false)) +
        (s.noticeOpen ? p("工作區及匯出檔由使用者管理。偏好設定、告示同意及網絡權限分開處理。此頁僅展示選項。","muted") : "") +
        '<label><input id="accept" type="checkbox"' + (s.checked ? ' checked' : '') + '> 我已閱讀並同意示例告示</label>' +
        '<label><input id="remember" type="checkbox"' + (s.remember ? ' checked' : '') + '> 記住這次同意（僅示例）</label>' +
        row(btn("continue","繼續",true,!s.checked) + btn("cancel-notice","取消",false))) + '</div>';
  }
  function board() {
    var x = s.right && !s.left ? 300 : s.left && !s.right ? 110 : 205;
    return '<div class="board"><svg viewBox="0 0 420 150" role="img" aria-label="Signal Catch 虛構遊戲畫面">' +
      '<path d="M0 115H420 M0 30H420 M105 0V150 M210 0V150 M315 0V150" stroke="#26394b" fill="none"/>' +
      '<circle cx="' + x + '" cy="46" r="8" fill="#ffce8d"/><path d="M' + (x-30) + ' 46h18" stroke="#ffce8d" stroke-width="3"/>' +
      '<rect x="' + (x-32) + '" y="119" width="64" height="9" rx="4" fill="#93f1f7"/></svg></div>';
  }
  function home() {
    var next = s.paused ? "已暫停 · 請在目前頁面繼續或停止。" :
      running() ? (s.pending ? "等待首次輸入 · 暫時保留上輪樣本。" : "進行中 · 可隨時停止。") :
      s.trained && ready() ? "開啟模仿使用模型，或檢視樣本後再訓練。" :
      s.trained && !s.changed ? "模型已就緒 · 開啟模仿後按開始模仿。" :
      ready() ? "樣本已就緒 · 在示範頁按訓練。" :
      "樣本：" + s.samples + " · 至少收集 12 筆並使用左右兩種輸入。";
    var useModel = s.trained && (ready() || !s.changed);
    return '<div class="view"><p class="eyebrow">Signal Catch · 快速體驗</p><h1>快速體驗 · 約五分鐘</h1>' +
      p("Signal Catch 在本機學習你的操作。此頁僅模擬發行版流程。","muted") +
      card("1 · 示範教學",p("在示範頁開始，輪流使用左右輸入，再停止。") + row(btn("go-2","開啟示範教學",true,running()))) +
      card("2 · 訓練與模仿",p(next,"muted") + row(btn(useModel ? "go-3" : "go-2",
        useModel ? "開啟模仿" : ready() ? "開啟示範以訓練" : "檢視樣本",true,running()) +
        (s.trained && s.changed ? btn(ready() ? "go-2" : "go-3",ready() ? "檢視樣本" : "使用現有模型",false,running()) : ""))) +
      card("3 · 訓練後匯出 ZIP",p("學習資料 → 檔案 → 匯出 ZIP。") + row(btn("go-5","開啟學習資料",false,running()))) +
      p("如需其他視窗，請在遊戲監察檢閱擷取權限。開啟頁面不會授權。","muted") +
      row(btn("go-1","開啟遊戲監察",false,running()) + btn("details",s.details ? "收起詳情" : "顯示詳情",false)) +
      (s.details ? p("此示例不連接遊戲、裝置或實際模型。","muted") : "") + '</div>';
  }
  function practice(teaching) {
    var controls = "";
    var text = teaching ? (s.pending ? "等待首次輸入" : "樣本 " + s.samples + " / 至少 12 筆") :
      "命中 " + s.hits + " · 回合 " + s.rounds;
    if (teaching && s.run === "teach") {
      controls = row(btn("left","點擊向左 · 加入一筆",false,s.paused) + btn("right","點擊向右 · 加入一筆",false,s.paused)) +
        row(btn("sample-batch","加入左右各 6 筆（示例捷徑）",false,s.paused));
    } else if (teaching && !running()) {
      controls = row(btn("teach","開始示範",!ready()) + btn("train","訓練",ready(),!ready()) +
        (s.trained ? btn("go-3","開啟模仿",false) : ""));
    } else if (!teaching && !running()) {
      controls = s.trained ? row(btn("imitate","開始模仿",true) + btn("go-2","開啟示範",false)) :
        row(btn("go-2","開啟示範",true));
    } else if (!teaching && s.run === "imitate") {
      controls = row(btn("imitate-step","下一步示例",true,s.paused));
    }
    return '<div class="view"><p class="eyebrow">Signal Catch · ' + (teaching ? "示範" : "模仿") + '</p>' +
      '<h1>' + (teaching ? "示範教學" : "模仿") + '</h1>' +
      card((teaching ? "示範" : "模仿") + " · Signal Catch",p(text,"muted") + board() +
        p(s.paused ? "已暫停" : running() ? "進行中 · 可隨時停止" : teaching ? "停止後檢查訓練條件。" :
          s.trained ? "開始模仿會使用現有模型。" : "請先到示範頁訓練模型。","muted") + controls +
        (running() ? row(btn("halt","停止",false) + (s.paused ? btn("resume","繼續",true) : btn("pause","暫停",false))) : "") +
        p(teaching ? "每次點擊加入一筆虛構樣本。原生介面支援按住輸入。" : "模仿結果由固定示例提供，沒有執行模型。","warning")) +
      (teaching ? card("訓練條件",p(running() ? "請先停止示範。" : ready() ? "樣本已就緒，請按訓練。" :
        s.trained && !s.changed ? "模型已就緒，可開啟模仿。" :
        s.samples >= 12 && !(s.left && s.right) ? "需要兩種不同輸入。" : "停止後至少需要 12 筆及左右兩種輸入。") +
        p("新一輪首次有效輸入才取代上輪樣本。再次訓練前仍保留現有模型。","muted")) :
        card("模仿狀態",p(s.trained ? "使用現有示例模型。" : "尚無模型。請先到示範頁訓練。","muted"))) + '</div>';
  }
  function monitor() {
    var sourceText = s.sourceLoad === "loading" ? "正在列出虛構來源…" :
      s.sourceLoad === "empty" ? "找不到來源。請重新列出。" :
      s.sourceLoad === "failed" ? "列出來源失敗。請重試。" : s.source ? "已選：虛構遊戲視窗" :
      s.sourceList ? "可選來源：虛構遊戲視窗" : "請先列出來源並選擇視窗。";
    return '<div class="view"><p class="eyebrow">來源與授權</p><h1>遊戲監察</h1>' +
      p("1 · 列出來源　2 · 檢閱授權　3 · 擷取單張／連續預覽","muted") +
      card("列出來源",choice("sourceCase","示例情境",[["normal","正常"],["empty","無來源"],["failed","讀取失敗"]],s.sourceCase) +
        p(sourceText,s.sourceLoad === "failed" ? "error" : "muted") +
        row(btn("sources","列出來源",true,s.permission || s.sourceLoad === "loading") +
          (s.sourceList ? btn("source","選擇虛構遊戲視窗",false,s.permission) : ""))) +
      card("檢閱授權",p(s.permission ? "已授權示例來源。" : "尚未授權擷取。") +
        row(btn("review-source","檢閱授權",true,!s.source || s.permission) + btn("deny","撤銷授權",false,!s.permission)) +
        (s.review === "source" ? '<div class="review">' + p("示例範圍僅為虛構遊戲視窗。原生擷取會先讀取完整所選視窗，再裁切或遮罩。","warning") +
          row(btn("allow","授予示例權限",true) + btn("cancel","取消",false)) + '</div>' : "")) +
      card("預覽",p(s.capture === "live" ? "連續預覽示例已開啟。" : s.capture === "frame" ? "單張示例已顯示。" : "未擷取。未經授權不會顯示畫面。","muted") +
        row(btn("frame","擷取單張",false,!s.permission) + btn("live","連續預覽",false,!s.permission) + btn("halt","停止",false,!s.capture)) +
        (s.capture ? board() : "") + p("不列出真實視窗，不擷取任何畫面。","small")) + '</div>';
  }
  function data() {
    var review = "";
    if (s.packageState === "loading") review = p("正在驗證虛構套件…","muted") + row(btn("cancel","取消載入",false));
    else if (s.packageState === "failed") review = p("示例套件格式無效，原有示例保持不變。","error") +
      row(btn("recover-package","改用有效示例重試",true) + btn("cancel","關閉",false));
    else if (s.review === "load") review = '<div class="review">' + p("示例摘要：manifest.json、samples.json、基礎模型。確認後僅替換本頁示例。") +
      row(btn("confirm-load","確認載入示例",true) + btn("cancel","取消",false)) + '</div>';
    else if (s.review === "export") review = '<div class="review">' + p("示例匯出摘要：學習樣本與已訓練模型。此操作不會建立 ZIP。") +
      row(btn("confirm-export","確認匯出示例",true) + btn("cancel","取消",false)) + '</div>';
    return '<div class="view"><p class="eyebrow">學習資料 · 檔案</p><h1>學習資料</h1>' +
      card("檔案",p(s.loaded ? "已載入示例 ZIP。" : "尚未載入示例 ZIP。","muted") +
        choice("packageCase","套件示例",[["valid","有效範例"],["invalid","損壞範例"]],s.packageCase) +
        row(btn("load","檢閱載入 ZIP",true,Boolean(s.review) || s.packageState === "loading") +
          btn("export","檢閱匯出 ZIP",false,!s.trained || Boolean(s.review) || s.packageState === "loading")) +
        (!s.trained ? p("尚無可匯出的訓練模型。請先在示範頁訓練。","muted") + row(btn("go-2","開啟示範",false)) : "") +
        (review ? '<div class="review">' + review + '</div>' : "") +
        p("只使用內建虛構套件，不開啟或寫入檔案。","small")) + '</div>';
  }
  function settings() {
    var rates = [[30,30],[60,30],[90,45],[120,60],[144,72],[240,120],[360,180]];
    return '<div class="view"><h1>設定</h1>' +
      card("語言",choice("language","示例語言",[["繁體中文（香港）","繁體中文（香港）"],["繁體中文（台灣）","繁體中文（台灣）"],
        ["English (US)","English (US)"],["English (UK)","English (UK)"],["简体中文","简体中文"]],s.language) +
        p("只記錄本頁選擇，示例介面維持繁體中文。","small")) +
      card("偏好設定儲存",p("偏好設定與告示同意及網絡權限分開。","muted") +
        p("偏好儲存：" + (s.rememberPrefs ? "示例已啟用" : "未啟用")) +
        row(btn("prefs-on","記住偏好設定",false,s.rememberPrefs) + btn("prefs-off","停止記住偏好設定",false,!s.rememberPrefs))) +
      card("分析速率",p("目標關鍵分析：" + s.key + " Hz · 完整影格：" + s.full + " Hz") +
        p("沒有近期量測。目標值僅用於本次示例。","muted") +
        '<div class="actions">' + rates.map(function (r) {
          var key = r[0] + " / " + r[1];
          return '<button class="choice" type="button" data-action="rate-' + r[0] + '-' + r[1] +
            '" aria-pressed="' + (!s.custom && s.key === r[0] && s.full === r[1]) + '">' + key + ' Hz</button>';
        }).join("") + '<button class="choice" type="button" data-action="custom" aria-pressed="' + s.custom + '">自訂速率</button></div>' +
        (s.custom ? '<label>關鍵分析（Hz） <input id="keyRate" type="number" min="30" max="360" step="1"></label>' +
          '<label>完整影格（Hz） <input id="fullRate" type="number" min="30" max="360" step="1"></label>' +
          p("輸入 30 至 360 的整數，完整影格不得高於關鍵分析。","small") +
          (s.rateError ? p("請檢查兩項速率，完整影格不得高於關鍵分析。","error") : "") +
          row(btn("apply-rate","套用自訂速率",true) + btn("restore-rate","還原目前值",false)) : "")) +
      card("更新",p("自動檢查：" + (s.updates ? "已同意" : "未同意")) +
        row(btn("updates-on","允許自動檢查",false,s.updates) + btn("updates-off","不允許自動檢查",false,!s.updates)) +
        choice("checkCase","檢查示例情境",[["none","沒有更新"],["failed","檢查失敗"]],s.checkCase) +
        row(btn("check","立即檢查更新",true,s.updateState === "loading")) +
        p(s.updateState === "loading" ? "正在檢查示例…" : s.updateState === "failed" ? "示例檢查失敗，請重試。" :
          s.updateState === "none" ? "示例檢查完成 · 沒有更新。" : "尚未檢查。","muted") +
        p("下載及安裝需要分別確認。本頁不連線。","small")) +
      card("私隱與同意",row(btn("revoke","撤銷告示同意",false)) +
        p("撤銷後關閉工作區並清除權限。示例樣本與模型保留至重設。","muted")) +
      card("AI 輔助",p("即將推出","muted")) + '</div>';
  }
  function about() {
    return '<div class="view"><h1>關於</h1>' + card("ShadowPlayer · Snapshot 1.1.1",
      choice("platform","來源證據",[["windows","Windows x64"],["linux","Linux x86-64"]],s.platform) +
      p("指定來源提交","muted") + '<code>' + (s.platform === "windows" ?
        "480c014071d300a2af8c08b9b39ba3de62262803" : "7c5903dc9f9cbd2a765df3c583ec6f365c2d99bd") + '</code>' +
      p("兩個提交的原生介面子樹相同。選擇平台只切換來源說明，未偵測裝置。","muted") +
      p("本頁不代表 Windows 或 Linux 實機驗收。","small")) + '</div>';
  }
  function render() {
    var gated = !s.consent;
    shell.classList.toggle("gated",gated);
    nav.hidden = gated;
    nav.innerHTML = gated ? "" : names.map(function (name, i) {
      return '<button type="button" data-action="go-' + i + '"' + (s.page === i ? ' aria-current="page"' : '') +
        '><svg viewBox="0 0 20 20" aria-hidden="true"><path d="' + icons[i] + '"/></svg>' + name + '</button>';
    }).join("");
    stopButton.disabled = gated || !(running() || s.capture || s.sourceLoad === "loading" || s.packageState === "loading" || s.updateState === "loading");
    themeButton.textContent = s.theme === "dark" ? "淺色模式" : "深色模式";
    themeButton.setAttribute("aria-pressed",String(s.theme === "light"));
    document.documentElement.dataset.theme = s.theme;
    if (gated) content.innerHTML = gateView();
    else content.innerHTML = [home,monitor,function(){return practice(true);},function(){return practice(false);},
      function(){return '<div class="view"><h1>AI 輔助</h1>' + card("即將推出",p("Snapshot 1.1.1 此頁僅顯示即將推出。","muted")) + '</div>';},
      data,settings,about][s.page]();
    var k = document.getElementById("keyRate"), f = document.getElementById("fullRate");
    if (k) k.value = s.draftKey;
    if (f) f.value = s.draftFull;
  }
  function cancelPending() {
    generation++;
    if (pendingTimer !== null) {
      window.clearTimeout(pendingTimer);
      pendingTimer = null;
    }
  }
  function halt() {
    cancelPending();
    s.run = ""; s.paused = false; s.pending = false; s.capture = ""; s.review = "";
    if (s.sourceLoad === "loading") s.sourceLoad = "idle";
    if (s.packageState === "loading" || s.packageState === "ready") s.packageState = "idle";
    if (s.updateState === "loading") s.updateState = "idle";
  }
  function later(callback) {
    cancelPending();
    var token = generation;
    pendingTimer = window.setTimeout(function () {
      pendingTimer = null;
      if (token !== generation || !s.consent) return;
      callback(); render(); content.focus();
    },650);
  }
  function addSamples(side, count) {
    if (s.run !== "teach" || s.paused) return;
    if (s.pending) { s.samples = 0; s.left = false; s.right = false; s.pending = false; }
    s.samples += count;
    if (side === "both") { s.left = true; s.right = true; }
    else if (side === "left") s.left = true;
    else s.right = true;
    s.changed = true;
    announce("已加入 " + count + " 筆虛構樣本。");
  }
  function act(action) {
    if (!s.consent && ["notice","continue","cancel-notice","notice-details"].indexOf(action) < 0) return;
    if (action.indexOf("go-") === 0) {
      if (running()) { announce("請先停止目前示例操作。"); return; }
      var page = Number(action.slice(3));
      if (!Number.isInteger(page) || page < 0 || page >= names.length) return;
      halt(); s.page = page; s.source = false; s.sourceList = false; s.permission = false; s.sourceLoad = "idle";
      s.packageState = "idle"; s.updateState = "idle";
      announce("已開啟" + names[page] + "示例。");
    } else if (action === "notice") { s.gate = "notice"; s.checked = false; s.remember = false; announce("請重新檢閱示例告示。"); }
    else if (action === "notice-details") s.noticeOpen = !s.noticeOpen;
    else if (action === "continue" && s.checked && s.gate === "notice") {
      s.consent = true; s.page = 0; announce("已同意示例告示。");
    } else if (action === "cancel-notice") { s.gate = "closed"; s.checked = false; s.remember = false; s.noticeOpen = false; announce("已取消，工作區尚未開啟。"); }
    else if (action === "halt") { halt(); announce("已停止示例操作。"); }
    else if (action === "teach" && !running()) { s.run = "teach"; s.pending = true; announce("等待首次輸入。"); }
    else if (action === "left" || action === "right") addSamples(action,1);
    else if (action === "sample-batch") addSamples("both",12);
    else if (action === "train" && ready()) { s.trained = true; s.changed = false; announce("示例模型已就緒。"); }
    else if (action === "imitate" && s.trained && !running()) { s.run = "imitate"; announce("示例模仿已開始。"); }
    else if (action === "imitate-step" && s.run === "imitate" && !s.paused) {
      s.rounds++; if (s.rounds % 4 !== 0) s.hits++; announce("已顯示下一步示例。");
    } else if (action === "pause" && running()) { s.paused = true; announce("已暫停。"); }
    else if (action === "resume" && running()) { s.paused = false; announce("已繼續。"); }
    else if (action === "sources" && !s.permission) {
      s.source = false; s.sourceList = false; s.review = ""; s.sourceLoad = "loading"; announce("正在列出虛構來源。");
      var sourceCase = s.sourceCase;
      later(function () {
        s.sourceLoad = sourceCase; s.sourceList = sourceCase === "normal";
        announce(s.sourceList ? "已列出示例來源。" : sourceCase === "empty" ? "找不到來源。" : "列出來源失敗。");
      });
    } else if (action === "source" && s.sourceList && !s.permission) { s.source = true; announce("已選來源，請檢閱授權。"); }
    else if (action === "review-source" && s.source && !s.permission) { s.review = "source"; announce("請檢閱示例範圍。"); }
    else if (action === "allow" && s.source && s.review === "source") { s.permission = true; s.review = ""; announce("已授權示例來源。"); }
    else if (action === "deny") { s.permission = false; s.source = false; s.sourceList = false; s.sourceLoad = "idle"; s.capture = ""; s.review = ""; announce("已撤銷示例權限。"); }
    else if ((action === "frame" || action === "live") && s.permission) { s.capture = action; announce("已顯示虛構畫面。"); }
    else if (action === "load") {
      s.packageState = "loading"; s.review = ""; announce("正在驗證虛構套件。");
      var packageCase = s.packageCase;
      later(function () { s.packageState = packageCase === "invalid" ? "failed" : "ready";
        s.review = s.packageState === "ready" ? "load" : "";
        announce(s.review ? "示例套件已驗證，請確認。" : "示例套件驗證失敗。"); });
    } else if (action === "recover-package") { s.packageCase = "valid"; s.packageState = "idle"; announce("已選有效示例，請重新檢閱載入。"); }
    else if (action === "export" && s.trained) { s.review = "export"; announce("請檢閱示例匯出摘要。"); }
    else if (action === "confirm-load" && s.review === "load") {
      s.loaded = true; s.review = ""; s.packageState = "idle"; announce("示例套件已載入，未讀寫檔案。");
    } else if (action === "confirm-export" && s.review === "export") { s.review = ""; announce("示例匯出完成，未建立檔案。"); }
    else if (action === "cancel") { cancelPending(); s.review = ""; s.packageState = "idle"; announce("已取消，原有示例保持不變。"); }
    else if (action === "custom") { s.custom = true; s.draftKey = String(s.key); s.draftFull = String(s.full); s.rateError = false; announce("已開啟自訂速率。"); }
    else if (action.indexOf("rate-") === 0) {
      var pair = action.split("-").slice(1).map(Number);
      if (pair.length === 2 && pair[0] >= 30 && pair[0] <= 360 && pair[1] >= 30 && pair[1] <= pair[0]) {
        s.key = pair[0]; s.full = pair[1]; s.custom = false; s.rateError = false; announce("已套用示例目標速率。");
      }
    } else if (action === "restore-rate") { s.draftKey = String(s.key); s.draftFull = String(s.full); s.rateError = false; announce("已還原目前值。"); }
    else if (action === "apply-rate") {
      var k = Number(s.draftKey), f = Number(s.draftFull);
      s.rateError = !Number.isInteger(k) || !Number.isInteger(f) || k < 30 || k > 360 || f < 30 || f > k ||
        String(k) !== s.draftKey || String(f) !== s.draftFull;
      if (!s.rateError) { s.key = k; s.full = f; }
      announce(s.rateError ? "請檢查兩項速率。" : "已套用自訂示例速率。");
    } else if (action === "prefs-on" || action === "prefs-off") { s.rememberPrefs = action === "prefs-on"; announce("已更新示例偏好儲存選擇。"); }
    else if (action === "updates-on" || action === "updates-off") { s.updates = action === "updates-on"; announce("已更新示例檢查權限。"); }
    else if (action === "check") {
      s.updateState = "loading"; announce("正在檢查示例。");
      var checkCase = s.checkCase;
      later(function () { s.updateState = checkCase; announce(s.updateState === "failed" ? "示例檢查失敗。" : "示例檢查完成。"); });
    } else if (action === "revoke") {
      halt(); s.consent = false; s.checked = false; s.remember = false; s.gate = "notice";
      s.permission = false; s.source = false; s.sourceList = false;
      s.sourceLoad = "idle"; s.packageState = "idle"; s.updateState = "idle";
      s.updates = false; s.details = false; s.noticeOpen = false;
      announce("已撤銷示例同意。");
    } else if (action === "details") { s.details = !s.details; announce("已切換詳情。"); }
  }
  function focusAction(action) {
    var buttons = document.querySelectorAll("button[data-action]");
    for (var i = 0; i < buttons.length; i++) {
      if (buttons[i].dataset.action === action && !buttons[i].disabled) { buttons[i].focus(); return; }
    }
    content.focus();
  }
  document.addEventListener("click",function (event) {
    var target = event.target.closest("button[data-action]");
    if (!target || target.disabled) return;
    var action = target.dataset.action;
    act(action); render();
    if (action.indexOf("go-") === 0 || ["continue","cancel-notice","notice","revoke"].indexOf(action) >= 0) content.focus();
    else focusAction(action);
  });
  document.addEventListener("change",function (event) {
    var el = event.target;
    if (el.id === "accept") { s.checked = el.checked; var next = content.querySelector('[data-action="continue"]'); if (next) next.disabled = !s.checked; }
    else if (el.id === "remember") s.remember = el.checked;
    else if (["sourceCase","packageCase","checkCase","platform","language"].indexOf(el.id) >= 0) {
      s[el.id] = el.value; announce("已更新示例選擇。");
    }
  });
  document.addEventListener("input",function (event) {
    if (event.target.id === "keyRate") s.draftKey = event.target.value;
    if (event.target.id === "fullRate") s.draftFull = event.target.value;
  });
  stopButton.addEventListener("click",function () {
    if (!s.consent) return;
    halt(); announce("已停止示例操作。"); render(); stopButton.disabled ? content.focus() : stopButton.focus();
  });
  document.addEventListener("keydown",function (event) {
    if (event.key === "Escape" && s.consent && (running() || s.capture || s.review || s.packageState === "loading" || s.sourceLoad === "loading" || s.updateState === "loading")) {
      halt(); announce("已停止或取消示例操作。"); render(); content.focus();
    }
  });
  themeButton.addEventListener("click",function () {
    s.theme = s.theme === "dark" ? "light" : "dark"; render(); themeButton.focus();
    announce("已切換示例外觀。");
  });
  document.getElementById("reset").addEventListener("click",function () {
    cancelPending(); s = fresh(); announce("示例已重設，請重新檢閱告示。"); render(); content.focus();
  });
  render();
  // A sandboxed frame has an opaque origin. Send only the fixed readiness
  // literal to its direct parent after the initial view and handlers exist.
  if (content.querySelector("h1") && content.querySelector("#accept") &&
      content.querySelector('[data-action="continue"]') && nav && status && stopButton && themeButton) {
    if (window.parent !== window) window.parent.postMessage("sp-preview:ready:release", "*");
  }
}
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", initializeRelease, { once: true });
} else {
  initializeRelease();
}