/* OpenAI-Codex_Website02
   Design Preview V3.3. Synthetic learning workspaces only.
   Catalogue F040-F044, F047-F055, F069-F071; decisions #66 L353-373,
   L437-470 and L725. This module never changes the player's result or scope.
   No file access, training, device access, network or persistence is performed. */
(() => {
  "use strict";
  const sp = window.SP, s = sp.state, esc = sp.esc;
  const workspaces = new Map();
  let openedKey = "", panel = "", notice = "";
  let backgroundTimer = null, backgroundKey = "", backgroundEpoch = 0;
  const methods = ["示範", "模仿", "強化", "AI 輔助", "持續學習"];
  const sources = ["觀察玩家", "自行嘗試", "遊戲教程", "遊戲影片"];
  const configs = ["簡易", "標準", "進階"];
  const phrases = [
    ["沿山脊到達觀測站", "到達觀測站", "山脊路線", "抵達觀測站"],
    ["沿航線抵達補給點", "抵達補給點", "航線區域", "抵達補給點"],
    ["在安全區域辨識路標", "辨識路標", "安全區域", "路標已辨識"]
  ];
  const outcomes = ["自主成功", "自主失敗", "未知", "人工協助", "中斷", "無效"];
  const provenance = ["實錄", "人工標註", "模型推測", "未知"];
  const groups = ["訓練集", "驗證集", "測試集"];
  const kinds = ["矩形", "多邊形", "自由框選"];
  const countSeed = () => [86, 4, 6, 4, 0, 0];
  const clone = x => JSON.parse(JSON.stringify(x));
  const context = () => {
    if (!sp.gameKey || !sp.sourceKey || !sp.isSourceReady?.()) return "";
    const source = sp.sourceKey();
    return source ? JSON.stringify([sp.gameKey(), source, s.target]) : "";
  };
  const blocked = () => {
    if (["emergency", "taken", "running", "recording", "training", "paused"].includes(s.phase) || s.pausedFrom)
      return "請先停止目前操作並解除急停或交還控制。";
    if (!context()) return "請先確認遊戲來源。";
    if (!s.scope.includes("遊戲畫面") || s.scope.length < 2)
      return "請在學習中心先確認遊戲畫面及至少一項操作範圍。";
    return "";
  };
  const aiAvailable = () => Boolean(s.prefs.ai &&
    !(s.prefs.modelSource === "雲端" && (s.prefs.offline || s.prefs.noSend || !s.prefs.cloud ||
      sp.permissionDecision?.("cloud") === "deny")));
  function newTask(name, total) {
    return {name, total, phase: "未排程", done: 0, collecting: false, collected: 0, consentPending: false};
  }
  // This isolated example never uses or changes the main task queue or player state.
  function backgroundBlock() {
    if (["emergency", "taken"].includes(s.phase)) return "請先解除急停或交還控制，再重新排程示例。";
    if (!context()) return "請先確認遊戲來源。";
    if (!s.scope.includes("遊戲畫面") || s.scope.length < 2)
      return "請在學習中心確認遊戲畫面及操作範圍。";
    return "";
  }
  function clearBackgroundTimer() {
    backgroundEpoch++;
    if (backgroundTimer !== null) window.clearInterval(backgroundTimer);
    backgroundTimer = null; backgroundKey = "";
  }
  function stopTasks(w) {
    w.background.forEach(task => {
      if (["已排程", "訓練中", "已暫停"].includes(task.phase)) task.phase = "已停止";
      task.collecting = false; task.consentPending = false;
    });
  }
  function backgroundSummary(key) {
    const tasks = workspaces.get(key)?.background;
    return tasks ? tasks.map((t, i) => "任務 " + (i + 1) + " · " + t.phase).join("　") : "尚未排程背景示例";
  }
  function updateSummary() {
    const summary = document.querySelector("[data-ls-summary]");
    if (summary) summary.textContent = backgroundSummary(context());
  }
  function refreshBackground(key, completed) {
    updateSummary();
    if (panel !== "background" || openedKey !== key ||
        !document.querySelector("#dialog[open] #dialogBody [data-ls-panel]")) return;
    if (completed) { notice = "示例任務已完成，資料收集已停止。"; draw(); return; }
    const tasks = workspaces.get(key)?.background || [];
    tasks.forEach((task, i) => {
      const bar = document.querySelector('[data-ls-progress="' + i + '"]');
      const count = document.querySelector('[data-ls-collected="' + i + '"]');
      const units = document.querySelector('[data-ls-units="' + i + '"]');
      if (bar) {
        bar.setAttribute("aria-valuenow", String(task.done));
        const fill = bar.querySelector("i");
        if (fill) fill.style.width = (100 * task.done / task.total) + "%";
      }
      if (count) count.textContent = "已收集虛構樣本 · " + task.collected;
      if (units) units.textContent = "示例進度 · " + task.done + " / " + task.total;
    });
  }
  function startBackgroundTimer(key) {
    if (backgroundTimer !== null && backgroundKey === key) return;
    if (backgroundTimer !== null) {
      const old = workspaces.get(backgroundKey);
      if (old) stopTasks(old);
      clearBackgroundTimer();
    }
    backgroundKey = key;
    const epoch = ++backgroundEpoch;
    backgroundTimer = window.setInterval(() => {
      if (epoch !== backgroundEpoch) return;
      const w = workspaces.get(key);
      if (!w || key !== context() || backgroundBlock()) {
        if (w) stopTasks(w);
        clearBackgroundTimer(); refreshBackground(key, true); return;
      }
      let completed = false;
      w.background.forEach(task => {
        if (task.phase !== "訓練中") return;
        task.done = Math.min(task.total, task.done + 1);
        if (task.collecting) task.collected++;
        if (task.done === task.total) {
          task.phase = "已完成"; task.collecting = false; task.consentPending = false; completed = true;
        }
      });
      if (!w.background.some(task => task.phase === "訓練中")) clearBackgroundTimer();
      refreshBackground(key, completed);
    }, 900);
  }
  function backgroundView(w) {
    const queueable = task => ["未排程", "已停止", "已完成"].includes(task.phase);
    return card("隔離的雙任務背景訓練", '<p class="muted">僅以固定節拍更新虛構進度，不使用主佇列。訓練只讀取既有示例；新資料收集須逐項另行同意。</p>' +
      actions(button("排入兩項示例", "bg-queue-all", "", true, !w.background.every(queueable))) +
      w.background.map((task, i) => {
        const value = String(i);
        return '<section class="card stack"><h3>' + esc("任務 " + (i + 1) + " · " + task.name) +
          '</h3><p>狀態 · ' + esc(task.phase) + '</p><div class="progress" role="progressbar" aria-label="' +
          esc(task.name + " 示例進度") + '" data-ls-progress="' + value + '" aria-valuemin="0" aria-valuemax="' +
          task.total + '" aria-valuenow="' + task.done + '"><i style="width:' + (100 * task.done / task.total) +
          '%"></i></div><p class="muted" data-ls-units="' + value + '">示例進度 · ' + task.done + " / " + task.total +
          '</p><p class="muted" data-ls-collected="' + value + '">已收集虛構樣本 · ' + task.collected +
          '</p><p>資料收集 · ' + (task.collecting ? "示例已開啟" : "已關閉") + '</p>' +
          actions(button("排程", "bg-queue", value, false, !queueable(task)) +
            button(task.phase === "已暫停" ? "繼續訓練" : "開始訓練", "bg-start", value, true,
              !["已排程", "已暫停"].includes(task.phase)) +
            button("暫停訓練", "bg-pause", value, false, task.phase !== "訓練中") +
            button("停止任務", "bg-stop", value, false, !["已排程", "訓練中", "已暫停"].includes(task.phase))) +
          actions(button("檢閱收集同意", "bg-consent", value, false, task.phase !== "訓練中" || task.collecting) +
            button("停止資料收集", "bg-collect-stop", value, false, !task.collecting && !task.consentPending)) +
          (task.consentPending ? '<div class="stack"><p class="warning">只為此任務模擬新增樣本。關閉視窗後可繼續，停止或急停會撤銷同意。</p>' +
            actions(button("同意示例收集", "bg-allow", value, true) + button("取消", "bg-collect-stop", value)) + '</div>' : "") +
          '</section>';
      }).join("") + '<p class="muted">停止資料收集不取消已排程任務，也不停止訓練。關閉對話框後已開始的示例可繼續。暫停或停止後不會自動恢復，收集須重新同意。</p>');
  }
  function backgroundAction(name, value) {
    const w = workspaces.get(openedKey);
    if (!w || openedKey !== context() || backgroundBlock()) { draw(); return; }
    const tasks = w.background, task = tasks[Number(value)];
    const queue = item => {
      if (!["未排程", "已停止", "已完成"].includes(item.phase)) return;
      item.phase = "已排程"; item.done = 0; item.collected = 0;
      item.collecting = false; item.consentPending = false;
    };
    notice = "";
    if (name === "bg-queue-all") { tasks.forEach(queue); notice = "兩項示例已排程，請分別開始。"; }
    else if (!task) return;
    else if (name === "bg-queue") queue(task);
    else if (name === "bg-start" && ["已排程", "已暫停"].includes(task.phase)) {
      task.phase = "訓練中"; task.collecting = false; task.consentPending = false;
      startBackgroundTimer(openedKey);
    } else if (name === "bg-pause" && task.phase === "訓練中") {
      task.phase = "已暫停"; task.collecting = false; task.consentPending = false;
    } else if (name === "bg-stop" && ["已排程", "訓練中", "已暫停"].includes(task.phase)) {
      task.phase = "已停止"; task.collecting = false; task.consentPending = false;
    } else if (name === "bg-consent" && task.phase === "訓練中" && !task.collecting) task.consentPending = true;
    else if (name === "bg-allow" && task.phase === "訓練中" && task.consentPending) {
      task.collecting = true; task.consentPending = false;
    } else if (name === "bg-collect-stop") {
      task.collecting = false; task.consentPending = false;
      notice = "已停止示例收集。任務排程及訓練狀態保持不變。";
    }
    if (!tasks.some(item => item.phase === "訓練中") && backgroundKey === openedKey) clearBackgroundTimer();
    draw();
  }
  function newWizard() {
    return {step: 0, config: "標準", phrase: 0, sources: ["觀察玩家"], methods: ["示範", "模仿"],
      mark: "實錄", reviewed: false, operation: "遊戲畫面", limit: "50", duration: "10", stop: "達標或到上限",
      hardware: "純 CPU 示例", confirm: false, created: false};
  }
  const wizardSteps = ["遊戲與配置", "學習目標", "資料來源與標記", "學習方式", "限制與訓練條件", "硬件資源", "確認開始"];
  function wizardValid(q, step) {
    if (step === 2) return q.sources.length > 0 && q.mark !== "未知" && (q.mark !== "模型推測" || q.reviewed);
    if (step === 3) return q.methods.length > 0 && (!q.methods.includes("AI 輔助") || aiAvailable());
    if (step === 4) return s.scope.includes(q.operation);
    return true;
  }
  function wizardView(w) {
    const q = w.wizard, p = phrases[q.phrase];
    let body = "";
    if (q.step === 0) body = '<p>目前遊戲 · ' + esc(sp.gameLabel?.() || s.game) + ' · ' + esc(s.target) +
      '</p>' + select("預填配置", "w-config", configs, q.config) +
      actions(button("前往遊戲庫選擇", "w-game")) +
      '<p class="muted">遊戲由現有學習中心選擇。配置只預填示例選項。</p>';
    if (q.step === 1) body = select("示例語句", "w-phrase", phrases.map((x, i) => [String(i), x[0]]), q.phrase) +
      '<p>目標 · ' + esc(p[1]) + '</p><p>範圍 · ' + esc(p[2]) + '</p><p>成功條件 · ' + esc(p[3]) + '</p>';
    if (q.step === 2) body = sources.map((v, i) => check(v, "w-source-" + i, q.sources.includes(v))).join("") +
      select("資料標記", "w-mark", provenance, q.mark) +
      (q.mark === "模型推測" ? check("已人工檢閱推測", "w-reviewed", q.reviewed) : "") +
      '<p class="muted">實錄、人工標註、模型推測與未知分開標示。未知不作有效訓練資料。</p>';
    if (q.step === 3) body = methods.map((v, i) => check(v, "w-method-" + i, q.methods.includes(v))).join("") +
      '<p class="muted">AI 輔助為選配。沒有 AI 仍可使用核心方法。</p>';
    if (q.step === 4) body = select("操作限制", "w-operation", s.scope.filter(v =>
      ["遊戲畫面", "鍵盤操作", "滑鼠視角"].includes(v)), q.operation) +
      select("有效樣本上限", "w-limit", ["20", "50", "100"], q.limit) +
      select("時間上限（分鐘）", "w-duration", ["5", "10", "20"], q.duration) +
      select("停止條件", "w-stop", ["達標或到上限", "到達樣本上限", "到達時間上限"], q.stop) +
      '<p class="muted">僅使用已確認範圍，不擴張操作權限。未知不計獎懲。</p>';
    if (q.step === 5) body = select("資源示例", "w-hardware", ["純 CPU 示例", "自動配置示例"], q.hardware) +
      '<p class="muted">不偵測或分配硬件，不產生費用。</p>';
    if (q.step === 6) body = '<p>目標 · ' + esc(p[1] + " · " + p[2]) + '</p><p>來源 · ' +
      esc(q.sources.join("、") + " · " + q.mark) + '</p><p>方式 · ' + esc(q.methods.join("、")) +
      '</p><p>限制 · ' + esc(q.operation + " · " + q.limit + " 筆 / " + q.duration + " 分鐘 · " + q.stop) +
      '</p><p>資源 · ' + esc(q.hardware) + '</p>' +
      check("確認建立虛構任務示例", "w-confirm", q.confirm);
    const valid = wizardSteps.every((_, i) => wizardValid(q, i));
    return card("建立學習任務示例", '<p>步驟 ' + (q.step + 1) + " / 7 · " + esc(wizardSteps[q.step]) + '</p>' +
      '<div class="progress" role="progressbar" aria-label="建立任務步驟" aria-valuemin="0" aria-valuemax="7" aria-valuenow="' +
      (q.step + 1) + '"><i style="width:' + (100 * (q.step + 1) / 7) + '%"></i></div>' + body +
      (!wizardValid(q, q.step) || (q.step === 6 && !valid) ?
        '<p class="warning">請補齊有效來源、人工檢閱或可用的學習方式。</p>' : "") +
      actions(button("上一步", "w-back", "", false, q.step === 0) +
        (q.step < 6 ? button("下一步", "w-next", "", true, !wizardValid(q, q.step)) :
          button("確認建立示例", "w-create", "", true, !q.confirm || !valid || q.created || w.plans.length >= 5)) +
        button("取消並重設草稿", "w-reset")) +
      (q.created ? '<p role="status">已建立示例。沒有啟動訓練或遊戲控制。</p>' : "") +
      '<p class="muted">此七步建立任務與影片匯入分開。只在本頁記憶體內預覽。</p><p class="muted">背景持續學習、自動搜尋、自動探索、自動採用、跨遊戲共用及額外 AI 預設關閉。建立示例不授權這些功能。</p>') +
      (w.plans.length ? card("已建立的示例", w.plans.map((plan, i) =>
        '<p>' + esc(plan.name + " · " + plan.methods.join("、")) + '</p>' +
        actions(button("撤銷此示例", "w-remove", String(i)))).join("")) : "");
  }
  function wizardAction(w, name, value) {
    const q = w.wizard;
    if (name === "w-back" && q.step > 0) { q.step--; q.confirm = false; }
    else if (name === "w-next" && q.step < 6 && wizardValid(q, q.step)) { q.step++; q.confirm = false; }
    else if (name === "w-reset") w.wizard = newWizard();
    else if (name === "w-create" && q.step === 6 && q.confirm && !q.created &&
      wizardSteps.every((_, i) => wizardValid(q, i)) && w.plans.length < 5) {
      w.plans.push({name: phrases[q.phrase][1], methods: [...q.methods], settings: clone(q)});
      q.created = true; q.confirm = false; notice = "已建立虛構示例，未執行訓練。";
    } else if (name === "w-remove" && /^[0-4]$/.test(value) && w.plans[Number(value)]) {
      w.plans.splice(Number(value), 1); notice = "已撤銷該示例。";
    }
  }
  function wizardChange(q, field, value, checked) {
    if (field === "w-config" && configs.includes(value)) {
      q.config = value; q.methods = value === "簡易" ? ["示範"] : value === "標準" ? ["示範", "模仿"] : ["示範", "模仿", "強化"];
    } else if (field === "w-phrase" && phrases[Number(value)]) q.phrase = Number(value);
    else if (/^w-source-[0-3]$/.test(field) || /^w-method-[0-4]$/.test(field)) {
      const source = field.startsWith("w-source-"), list = source ? q.sources : q.methods;
      const item = source ? sources[Number(field.slice(9))] : methods[Number(field.slice(9))];
      if (checked && item === "AI 輔助" && !aiAvailable()) notice = "AI 來源未獲允許。";
      else if (checked && !list.includes(item)) list.push(item);
      else if (!checked && list.includes(item)) list.splice(list.indexOf(item), 1);
    } else if (field === "w-mark" && provenance.includes(value)) { q.mark = value; q.reviewed = false; }
    else if (field === "w-reviewed") q.reviewed = checked;
    else if (field === "w-operation" && s.scope.includes(value)) q.operation = value;
    else if (field === "w-limit" && ["20", "50", "100"].includes(value)) q.limit = value;
    else if (field === "w-duration" && ["5", "10", "20"].includes(value)) q.duration = value;
    else if (field === "w-stop" && ["達標或到上限", "到達樣本上限", "到達時間上限"].includes(value)) q.stop = value;
    else if (field === "w-hardware" && ["純 CPU 示例", "自動配置示例"].includes(value)) q.hardware = value;
    if (field === "w-confirm") q.confirm = checked;
    else { q.confirm = false; q.created = false; }
  }
  function fresh() {
    return {
      config: "標準", methods: ["示範", "模仿"], sources: ["觀察玩家", "遊戲影片"],
      phrase: 0, reward: 10, penalty: -5, unknownReward: 0,
      video: {step: 0, scenario: "有效", origin: "實錄", label: "待標註", confidence: "中",
        range: "完整片段", split: "訓練集", overlap: false, committed: false},
      regions: [{shape: "矩形", category: "路標", range: "中央", unit: "像素", frequency: "每秒 2 次",
        threshold: "80", mode: "辨識"}], selectedRegion: 0, geometry: "",
      counts: countSeed(), candidateCounts: [84, 6, 6, 4, 0, 0], countSet: "base",
      same: true, locked: true, limits: true, rollback: true, subjective: false, weight: "20",
      segments: [], regionScope: "本次", regionSaved: {}, regionPrevious: null,
      background: [newTask("路線示範", 12), newTask("路標辨識", 20)], wizard: newWizard(), plans: [],
      evaluation: {rounds: "1", round: "1", same: true, overlap: false, minimum: 20,
        thresholds: [95, 85, 75, 60, 40], subjectiveScore: 80,
        base2: [82, 8, 6, 4, 0, 0], candidate2: [84, 6, 6, 4, 0, 0]},
      version: {active: {name: "基準版本", counts: countSeed(), round2: [82, 8, 6, 4, 0, 0]}, previous: null, candidate: null, comparison: "", confirm: ""}
    };
  }
  function workspace(key) {
    if (!workspaces.has(key)) workspaces.set(key, fresh());
    return workspaces.get(key);
  }
  const button = (label, action, value = "", primary = false, disabled = false) =>
    '<button type="button" class="' + (primary ? "primary" : "secondary") + '" data-ls-action="' + esc(action) +
    '" data-ls-value="' + esc(value) + '" data-focus="ls-' + esc(action + "-" + value) + '"' +
    (disabled ? " disabled" : "") + ">" + esc(label) + "</button>";
  const actions = html => '<div class="actions">' + html + "</div>";
  const card = (title, html) => '<section class="card stack"><h3>' + esc(title) + "</h3>" + html + "</section>";
  const select = (label, field, values, selected, disabled = false) =>
    '<label class="stack">' + esc(label) + '<select data-ls-field="' + esc(field) + '" data-focus="ls-field-' +
    esc(field) + '"' + (disabled ? " disabled" : "") + ">" + values.map(v => {
      const pair = Array.isArray(v) ? v : [v, v];
      return '<option value="' + esc(pair[0]) + '"' + (String(selected) === String(pair[0]) ? " selected" : "") +
        ">" + esc(pair[1]) + "</option>";
    }).join("") + "</select></label>";
  const check = (label, field, on) => '<label><input type="checkbox" data-ls-field="' + esc(field) +
    '" data-focus="ls-field-' + esc(field) + '"' + (on ? " checked" : "") + "> " + esc(label) + "</label>";
  const number = (label, field, value, min, max) => '<label class="stack">' + esc(label) +
    '<input type="number" min="' + min + '" max="' + max + '" step="1" value="' + value +
    '" data-ls-field="' + esc(field) + '" data-focus="ls-field-' + esc(field) + '"></label>';
  const tabs = [["方法與目標", "methods"], ["資料與標註", "video"], ["辨識範圍", "regions"],
    ["評估與版本", "evaluation"], ["背景訓練", "background"], ["建立學習任務", "wizard"]];
  function entry(page) {
    if (page !== "learn") return "";
    return '<section class="card stack"><h2>進階學習示例</h2><p class="muted">以虛構資料探索學習配置、標註與評估。所有操作僅限本次預覽。</p>' +
      '<p class="muted" data-ls-summary>' + esc(backgroundSummary(context())) + '</p>' +
      actions(tabs.map(([label, key]) => button(label, "open", key)).join("")) + "</section>";
  }
  function methodsView(w) {
    const phrase = phrases[w.phrase];
    return card("配置與方式", select("配置", "config", configs, w.config) +
      '<p class="muted">配置提供預填值，仍可選擇相容的學習方式。持續學習不會自動收集。</p>' +
      methods.map((m, i) => check(m + (m === "AI 輔助" && !aiAvailable() ? " · 需先啟用相容 AI" : ""),
        "method-" + i, w.methods.includes(m))).join("") +
      '<p class="muted">AI 為選配，核心方法可在離線模式使用。</p>') +
      card("示例語句轉目標", select("選擇示例語句", "phrase", phrases.map((p, i) => [String(i), p[0]]), w.phrase) +
        '<p>目標 · ' + esc(phrase[1]) + '</p><p>範圍 · ' + esc(phrase[2]) +
        '</p><p>成功條件 · ' + esc(phrase[3]) + '</p><p class="muted">無法辨識時標為未知，不發放獎懲。</p>') +
      card("學習來源順序", sources.map((source, i) => {
        const pos = w.sources.indexOf(source);
        return '<div class="stack">' + check(source, "source-" + i, pos >= 0) +
          (pos >= 0 ? actions(button("提前", "source-up", String(i), false, pos === 0) +
            button("延後", "source-down", String(i), false, pos === w.sources.length - 1)) : "") + "</div>";
      }).join("") + '<p class="muted">可組合、排序或略過來源。未選來源不會加入示例。</p>') +
      card("強化獎懲", number("成功獎勵", "reward", w.reward, 0, 100) +
        number("失敗懲罰", "penalty", w.penalty, -100, 0) +
        '<p class="muted">未知：0 · 人工協助不計自主成功。數值只用於示例。</p>');
  }
  const videoSteps = ["選擇示例影片", "驗證來源", "檢閱資料來源", "補充標註", "修正片段範圍", "分配資料集", "確認加入"];
  const interval = range => range === "起點至中段" ? [0, 1] : range === "中段至終點" ? [1, 2] : [0, 2];
  function crossGroupOverlap(w, v) {
    const a = interval(v.range);
    return w.segments.some(seg => {
      const b = interval(seg.range);
      return seg.split !== v.split && Math.max(a[0], b[0]) < Math.min(a[1], b[1]);
    });
  }
  function videoView(w) {
    const v = w.video;
    let body = "";
    if (v.step === 0) body = select("內建虛構影片", "videoCase", ["有效", "損壞", "空白"], v.scenario);
    if (v.step === 1) body = '<p>' + (v.scenario === "有效" ? "格式及來源示例有效。" :
      v.scenario === "損壞" ? "示例格式損壞。請返回選擇有效影片。" : "沒有可用片段。請返回選擇有效影片。") + "</p>";
    if (v.step === 2) body = select("片段來源標示", "origin", provenance, v.origin) +
      '<p class="muted">實錄、人工標註、模型推測及未知各自保留來源。推測不等於實際按鍵。</p>';
    if (v.step === 3) body = select("人工補標", "label", ["待標註", "向左", "向右", "停止", "未知"], v.label) +
      select("推測可信度", "confidence", ["高", "中", "低", "未知"], v.confidence) +
      '<p class="muted">沒有操作紀錄時只顯示推測，可拒絕並改為人工標註或未知。</p>';
    if (v.step === 4) body = select("修正範圍", "range", ["完整片段", "起點至中段", "中段至終點"], v.range);
    if (v.step === 5) body = select("分配至", "split", groups, v.split) +
      check("與其他組有近似片段", "overlap", v.overlap) +
      (crossGroupOverlap(w, v) ? '<p class="warning">已加入的片段與此範圍跨組重疊。請改用原組或調整範圍。</p>' : "") +
      (v.overlap ? '<p class="warning">重疊警告。請取消重疊示例或將近似片段放在同一組。</p>' :
        '<p class="muted">未標記跨組重疊。測試集預設鎖定。</p>');
    if (v.step === 6) body = '<p>' + esc(v.origin + " · " + v.label + " · " + v.range + " · " + v.split) +
      '</p><p class="muted">僅加入本次預覽的示例資料。原始影片與現用模型不變。</p>';
    const valid = v.scenario === "有效" && (v.step !== 3 || v.label !== "待標註") &&
      (v.step !== 5 || (!v.overlap && !crossGroupOverlap(w, v)));
    return card("七步示例影片匯入", '<p>步驟 ' + (v.step + 1) + " / 7 · " + esc(videoSteps[v.step]) + "</p>" + body +
      actions(button("上一步", "video-back", "", false, v.step === 0) +
        (v.step < 6 ? button("下一步", "video-next", "", true, (v.step === 1 || v.step === 3 || v.step === 5) && !valid) :
          button("確認加入示例", "video-commit", "", true, !valid || v.committed))) +
      (v.committed ? '<p role="status">已加入虛構片段。可重新開始。</p>' : "") +
      (w.segments.length ? '<p class="muted">已加入 ' + w.segments.length + ' 個示例片段</p>' +
        w.segments.map((seg, i) => '<p>片段 ' + (i + 1) + ' · ' + esc(seg.origin + " · " + seg.label + " · " + seg.split) + '</p>').join("") : "") +
      actions(button("重新開始", "video-reset")));
  }
  function regionView(w) {
    const r = w.regions[w.selectedRegion];
    const regionOptions = w.regions.map((_, i) => [String(i), "範圍 " + (i + 1)]);
    return card("示例辨識範圍", select("選擇範圍", "regionIndex", regionOptions, w.selectedRegion) +
      '<svg viewBox="0 0 240 110" role="img" aria-label="虛構辨識範圍示意" style="width:100%;max-width:340px">' +
      '<rect width="240" height="110" rx="8" fill="#263b4c"/><path d="M0 90 55 54 95 70 148 25 240 70V110H0Z" fill="#426578"/>' +
      (r.shape === "多邊形" ? '<path d="M72 29 139 20 169 59 128 83 65 65Z" transform="translate(' +
        (r.range === "左側" ? -52 : r.range === "右側" ? 52 : 0) + ')"' :
        '<rect x="' + (r.range === "左側" ? 12 : r.range === "右側" ? 154 : 72) + '" y="26" width="70" height="48" rx="' +
        (r.shape === "自由框選" ? 20 : 0) + '"') +
      ' fill="none" stroke="#93f1f7" stroke-width="3"/></svg>' +
      select("形狀", "shape", kinds, r.shape) + select("位置", "regionRange", ["左側", "中央", "右側"], r.range) +
      select("分類", "category", ["路標", "物件", "數值", "事件", "遮罩"], r.category) +
      select("單位", "unit", ["像素", "百分比"], r.unit) +
      select("頻率", "frequency", ["每秒 1 次", "每秒 2 次", "每秒 5 次"], r.frequency) +
      select("門檻（%）", "threshold", ["50", "70", "80", "90"], r.threshold) +
      select("處理", "mode", ["辨識", "忽略", "遮罩", "追蹤"], r.mode) +
      select("修正套用範圍", "regionScope", ["本次", "遊戲配置", "待審樣本"], w.regionScope) +
      '<p class="muted">已套用範圍 · ' + esc(Object.keys(w.regionSaved).join("、") || "尚未套用") + '</p>' +
      actions(button("新增範圍", "region-add", "", false, w.regions.length >= 4) +
        button("移除此範圍", "region-remove", "", false, w.regions.length <= 1) +
        button("模擬範圍失效", "region-invalid") +
        button("重新確認範圍", "region-confirm", "", true, !w.geometry) +
        button("套用示例修正", "region-save", "", false, Boolean(w.geometry)) +
        button("復原修正", "region-undo", "", false, !w.regionPrevious)) +
      '<p class="muted">' + (w.geometry ? "範圍待核對，請重新確認。" :
        "變更解析度、語言、視窗或縮放時需重新核對。範圍修正不覆寫模型。") + "</p>");
  }
  function rates(counts) {
    const decided = counts[0] + counts[1], total = counts.reduce((a, b) => a + b, 0);
    const ratio = n => n ? (100 * counts[0] / n).toFixed(1) + "%" : "無資料";
    return {decided, total, autonomy: ratio(decided), all: ratio(total)};
  }
  function validGrading(e) {
    return Number.isInteger(e.minimum) && e.minimum >= 1 && e.minimum <= 1000 &&
      e.thresholds.every((n, i) => Number.isInteger(n) && n >= 0 && n <= 100 && (!i || n < e.thresholds[i - 1]));
  }
  function comparableCounts(a, b) {
    const x = rates(a), y = rates(b);
    return x.total === y.total && x.decided === y.decided && a.slice(2).every((n, i) => n === b[i + 2]);
  }
  function evaluationComparable(w) {
    const e = w.evaluation;
    return e.same && !e.overlap && w.same && comparableCounts(w.counts, w.candidateCounts) &&
      (e.rounds !== "2" || comparableCounts(e.base2, e.candidate2));
  }
  function gradeResult(counts, w) {
    const e = w.evaluation, r = rates(counts);
    if (!validGrading(e) || !evaluationComparable(w) || !w.locked || !w.limits ||
      w.geometry || r.decided < e.minimum) return "尚未評級";
    const objective = 100 * counts[0] / r.decided;
    const score = w.subjective ? objective * (1 - Number(w.weight) / 100) +
      e.subjectiveScore * Number(w.weight) / 100 : objective;
    const i = e.thresholds.findIndex(n => score >= n);
    return i < 0 ? "E" : ["S", "A", "B", "C", "D"][i];
  }
  function evaluationCounts(w) {
    return w.evaluation.round === "2" ? w.evaluation[w.countSet + "2"] :
      w.countSet === "base" ? w.counts : w.candidateCounts;
  }
  function roundEvidence(w) {
    const e = w.evaluation, pairs = [[w.counts, w.candidateCounts]];
    if (e.rounds === "2") pairs.push([e.base2, e.candidate2]);
    return pairs.map(([a, b], i) => {
      const x = rates(a), y = rates(b);
      const state = !e.same || !w.same || e.overlap || !comparableCounts(a, b) ? "條件不可比" :
        x.decided < e.minimum || y.decided < e.minimum ? "低樣本" :
        b[0] < a[0] ? "候選退化" : "可比較";
      return '<p>第 ' + (i + 1) + ' 輪 · 現版 ' + esc(x.autonomy) + " / " + esc(x.all) +
        ' · 候選 ' + esc(y.autonomy) + " / " + esc(y.all) + ' · ' + esc(state) + '</p>';
    }).join("");
  }
  function evaluateView(w) {
    const e = w.evaluation, counts = evaluationCounts(w), r = rates(counts), v = w.version;
    return card("六類結果與比率", select("比較輪數", "ev-rounds", ["1", "2"], e.rounds) +
      select("檢視輪次", "ev-round", e.rounds === "2" ? ["1", "2"] : ["1"], e.round) +
      select("計數組別", "countSet", [["base", "現版示例"], ["candidate", "候選示例"]], w.countSet) +
      outcomes.map((o, i) => number(o, "ev-count-" + i, counts[i], 0, 10000)).join("") +
      '<p>可判定自主成功率 · ' + esc(r.autonomy) + '（' + counts[0] + ' / ' + r.decided + '）</p>' +
      '<p>全部測試自主完成比例 · ' + esc(r.all) + '（' + counts[0] + ' / ' + r.total + '）</p>' +
      '<p class="muted">有效判定 · ' + r.decided + ' / ' + e.minimum +
      (r.decided < e.minimum ? ' · 低樣本' : '') +
      '。未知與中斷不計失敗，人工協助不計自主成功，無效不納入有效判定。</p>' +
      check("各輪測試條件可比", "ev-same", e.same) + check("存在跨組重疊", "ev-overlap", e.overlap) +
      (!evaluationComparable(w) ? '<p class="warning">條件、有效判定或未判定類別不一致，或資料重疊。不可直接比較，保留原版。</p>' : "") +
      '<p>示例分級 · ' + esc(gradeResult(counts, w)) + '</p>' +
      '<p class="muted">比較採保守條件，總數、有效判定數及未知、人工協助、中斷、無效數須一致。</p>' +
      number("最低有效樣本", "ev-minimum", e.minimum, 1, 1000) +
      e.thresholds.map((n, i) => number(["S", "A", "B", "C", "D"][i] + " 級門檻（%）", "ev-threshold-" + i, n, 0, 100)).join("") +
      (!validGrading(e) ? '<p class="warning">門檻須由高至低且不可相同。</p>' : "") +
      check("納入主觀評分", "subjective", w.subjective) +
      (w.subjective ? select("主觀權重（%）", "weight", ["10", "20", "30", "50"], w.weight) +
        number("主觀評分（0–100）", "ev-subjective", e.subjectiveScore, 0, 100) : "") +
      '<p class="muted">分級採可判定自主成功率，啟用時另按權重合成主觀分數。客觀比率保持獨立。</p>') +
      card("版本比較與回退", '<p>現用 · ' + esc(v.active.name) + '</p><p>候選 · ' +
        esc(v.candidate?.name || "尚未建立") + '</p>' +
        check("測試條件相同", "same", w.same) + check("鎖定技能符合容限", "locked", w.locked) +
        check("必要限制均通過", "limits", w.limits) + check("具備回退版本", "rollback", w.rollback) +
        roundEvidence(w) + '<p class="muted">各輪依序顯示可判定自主成功率及全部測試自主完成比例。</p>' +
        '<p role="status">' + esc(v.comparison || "尚未比較。") + '</p>' +
        actions(button("建立候選", "version-create", "", false, Boolean(v.candidate)) +
          button("比較版本", "version-compare", "", true, !v.candidate) +
          button("確認採用", "version-adopt", "", false, v.comparison !== "比較通過") +
          button("回退現版", "version-rollback", "", false, !v.previous || !w.rollback) +
          button("捨棄候選", "version-discard", "", false, !v.candidate)) +
        (v.confirm ? '<p class="warning">' + (v.confirm === "adopt" ? "採用候選將替換預覽現版，保留舊版。" :
          "回退將恢復上一個示例版本。") + '</p>' +
          actions(button("確認執行", "version-confirm", "", true) + button("取消", "version-cancel")) : "") +
        '<p class="muted">逐輪核對，任一輪退化或不可比較均保留現版。採用不授權遊戲控制。</p>');
  }
  function evaluationChange(w, field, value, checked) {
    const e = w.evaluation, n = Number(value);
    if (field === "ev-rounds" && ["1", "2"].includes(value)) {
      e.rounds = value; if (value === "1") e.round = "1";
    } else if (field === "ev-round" && (value === "1" || (value === "2" && e.rounds === "2"))) e.round = value;
    else if (field === "ev-same") e.same = checked;
    else if (field === "ev-overlap") e.overlap = checked;
    else if (/^ev-count-[0-5]$/.test(field) && value !== "" && Number.isInteger(n) && n >= 0 && n <= 10000) {
      evaluationCounts(w)[Number(field.slice(9))] = n;
    } else if (field === "ev-minimum" && value !== "" && Number.isInteger(n) && n >= 1 && n <= 1000) e.minimum = n;
    else if (field === "ev-subjective" && value !== "" && Number.isInteger(n) && n >= 0 && n <= 100) e.subjectiveScore = n;
    else if (/^ev-threshold-[0-4]$/.test(field) && value !== "" && Number.isInteger(n) && n >= 0 && n <= 100)
      e.thresholds[Number(field.slice(13))] = n;
    else notice = "請檢查數值範圍。";
    w.version.active.counts = [...w.counts]; w.version.active.round2 = [...e.base2];
    clearComparison(w);
  }
  function draw() {
    updateSummary();
    if (!panel) return;
    const reason = (panel === "background" ? backgroundBlock() : blocked()) ||
      (openedKey !== context() ? "遊戲或來源已變更，請重新開啟示例。" : "");
    let body = '<div class="stack" data-ls-panel="true"><p class="muted">設計互動示例 · ' +
      esc(sp.gameLabel?.() || s.game) + ' · ' + esc(s.target) + '</p>';
    if (openedKey && openedKey === context() && !["emergency", "taken"].includes(s.phase))
      body += actions(tabs.map(([label, key]) => button(label, "tab", key, panel === key)).join(""));
    if (reason) body += '<p role="status" class="warning">' + esc(reason) + "</p>";
    else {
      const w = workspace(openedKey);
      body += panel === "methods" ? methodsView(w) : panel === "video" ? videoView(w) :
        panel === "regions" ? regionView(w) : panel === "background" ? backgroundView(w) :
        panel === "wizard" ? wizardView(w) : evaluateView(w);
      if (notice) body += '<p role="status" class="muted">' + esc(notice) + "</p>";
    }
    body += "</div>";
    sp.dialog("進階學習 · " + (tabs.find(t => t[1] === panel)?.[0] || "示例"), body);
  }
  function clearComparison(w) {
    w.version.comparison = ""; w.version.confirm = "";
    if (w.version.candidate) {
      w.version.candidate.counts = [...w.candidateCounts];
      w.version.candidate.round2 = [...w.evaluation.candidate2];
    }
  }
  function comparison(w) {
    const v = w.version, e = w.evaluation;
    if (!v.candidate) return "尚未建立候選。";
    if (!evaluationComparable(w)) return "條件不同、資料重疊或樣本類別不一致，不能直接比較。";
    if (!validGrading(e) || !w.locked || !w.limits || !w.rollback || w.geometry)
      return "分級、技能、限制、範圍或回退條件未通過，保留現版。";
    const rounds = [[v.active.counts, v.candidate.counts]];
    if (e.rounds === "2") rounds.push([v.active.round2, v.candidate.round2]);
    for (let i = 0; i < rounds.length; i++) {
      const [left, right] = rounds[i], a = rates(left), b = rates(right), label = "第 " + (i + 1) + " 輪 · ";
      if (!comparableCounts(left, right)) return label + "條件或樣本類別不一致，不能比較。";
      if (a.decided < e.minimum || b.decided < e.minimum) return label + "有效樣本不足，保留現版。";
      if (right[0] * a.decided < left[0] * b.decided || right[0] < left[0])
        return label + "候選表現退化，保留現版。";
    }
    return "比較通過";
  }
  function action(name, value) {
    if (name === "open" && tabs.some(t => t[1] === value)) {
      openedKey = context(); panel = value; notice = ""; draw(); return;
    }
    if (name === "tab" && tabs.some(t => t[1] === value) && openedKey === context()) {
      panel = value; notice = ""; draw(); return;
    }
    if (panel === "background" && name.startsWith("bg-")) { backgroundAction(name, value); return; }
    if (!panel || blocked() || !openedKey || openedKey !== context()) { draw(); return; }
    const w = workspace(openedKey), v = w.video, version = w.version;
    notice = "";
    if (panel === "wizard" && name === "w-game") { sp.close(); sp.go("library"); return; }
    if (panel === "wizard" && name.startsWith("w-")) { wizardAction(w, name, value); draw(); return; }
    if (name === "tab" && tabs.some(t => t[1] === value)) panel = value;
    else if (name === "video-back" && v.step > 0) { v.step--; v.committed = false; }
    else if (name === "video-next" && v.step < 6 &&
      (v.step !== 1 || v.scenario === "有效") && (v.step !== 3 || v.label !== "待標註") &&
      (v.step !== 5 || (!v.overlap && !crossGroupOverlap(w, v)))) v.step++;
    else if (name === "video-commit" && v.step === 6 && v.scenario === "有效" && v.label !== "待標註" && !v.overlap) {
      const duplicate = w.segments.find(seg => seg.range === v.range) ||
        (crossGroupOverlap(w, v) ? {split: ""} : null);
      if (duplicate) {
        notice = duplicate.split === v.split ? "此示例片段已在同一組。" : "此片段已在其他組。請改回原組，避免跨組重疊。";
      } else {
        w.segments.push({origin: v.origin, label: v.label, confidence: v.confidence, range: v.range, split: v.split});
        v.committed = true; notice = "已加入示例，沒有匯入真實檔案。";
      }
    } else if (name === "video-reset") {
      w.video = fresh().video; notice = "已重設匯入草稿。";
    } else if (name === "source-up" || name === "source-down") {
      const item = sources[Number(value)], i = w.sources.indexOf(item), j = i + (name === "source-up" ? -1 : 1);
      if (i >= 0 && j >= 0 && j < w.sources.length) [w.sources[i], w.sources[j]] = [w.sources[j], w.sources[i]];
    } else if (name === "region-add" && w.regions.length < 4) {
      w.regions.push({...w.regions[w.selectedRegion]}); w.selectedRegion = w.regions.length - 1;
      w.geometry = "待確認"; clearComparison(w);
    } else if (name === "region-remove" && w.regions.length > 1) {
      w.regions.splice(w.selectedRegion, 1); w.selectedRegion = Math.min(w.selectedRegion, w.regions.length - 1);
      w.geometry = "待確認"; clearComparison(w);
    } else if (name === "region-invalid") { w.geometry = "失效"; clearComparison(w); }
    else if (name === "region-confirm") { w.geometry = ""; clearComparison(w); notice = "已重新確認示例範圍。"; }
    else if (name === "region-save" && !w.geometry) {
      w.regionPrevious = {scope: w.regionScope, value: w.regionSaved[w.regionScope] ? clone(w.regionSaved[w.regionScope]) : null};
      w.regionSaved[w.regionScope] = clone(w.regions);
      clearComparison(w); notice = "已套用至示例的「" + w.regionScope + "」；現用模型不變。";
    } else if (name === "region-undo" && w.regionPrevious) {
      const prior = w.regionPrevious;
      if (prior.value) w.regionSaved[prior.scope] = clone(prior.value);
      else delete w.regionSaved[prior.scope];
      w.regions = prior.value ? clone(prior.value) : fresh().regions; w.regionScope = prior.scope;
      w.regionPrevious = null; w.selectedRegion = 0; w.geometry = ""; clearComparison(w);
      notice = "已復原上一份示例範圍。";
    }
    else if (name === "version-create" && !version.candidate) {
      version.candidate = {name: "候選版本", counts: [...w.candidateCounts], round2: [...w.evaluation.candidate2]};
      version.comparison = ""; version.confirm = "";
    } else if (name === "version-compare") { version.comparison = comparison(w); version.confirm = ""; }
    else if (name === "version-adopt" && version.comparison === "比較通過" && comparison(w) === "比較通過")
      version.confirm = "adopt";
    else if (name === "version-rollback" && version.previous && w.rollback) version.confirm = "rollback";
    else if (name === "version-cancel") version.confirm = "";
    else if (name === "version-discard") { version.candidate = null; version.comparison = ""; version.confirm = ""; }
    else if (name === "version-confirm") {
      if (version.confirm === "adopt" && version.comparison === "比較通過" && comparison(w) === "比較通過") {
        version.previous = clone(version.active); version.active = clone(version.candidate);
        w.counts = [...version.active.counts]; w.evaluation.base2 = [...version.active.round2];
        version.candidate = null; notice = "已採用示例候選。";
      } else if (version.confirm === "rollback" && version.previous && w.rollback) {
        version.active = clone(version.previous); w.counts = [...version.active.counts];
        w.evaluation.base2 = [...version.active.round2];
        version.previous = null; notice = "已回退至上一示例版本。";
      }
      version.confirm = ""; version.comparison = "";
    }
    draw();
  }
  function change(field, value, checked) {
    if (!panel || blocked() || !openedKey || openedKey !== context()) { draw(); return; }
    const w = workspace(openedKey), v = w.video, r = w.regions[w.selectedRegion];
    notice = "";
    if (field.startsWith("w-")) { wizardChange(w.wizard, field, value, checked); draw(); return; }
    if (field.startsWith("ev-")) { evaluationChange(w, field, value, checked); draw(); return; }
    if (field === "config" && configs.includes(value)) {
      w.config = value; w.methods = value === "簡易" ? ["示範"] : value === "標準" ? ["示範", "模仿"] : ["示範", "模仿", "強化"];
    } else if (/^method-[0-4]$/.test(field)) {
      const method = methods[Number(field.slice(7))];
      if (checked && method === "AI 輔助" && !aiAvailable()) notice = "AI 未啟用或目前私隱設定禁止該來源。";
      else if (checked && !w.methods.includes(method)) w.methods.push(method);
      else if (!checked) w.methods = w.methods.filter(m => m !== method);
    } else if (/^source-[0-3]$/.test(field)) {
      const source = sources[Number(field.slice(7))];
      if (checked && !w.sources.includes(source)) w.sources.push(source);
      else if (!checked) w.sources = w.sources.filter(t => t !== source);
    } else if (field === "phrase" && phrases[Number(value)]) w.phrase = Number(value);
    else if (field === "reward" || field === "penalty") {
      const n = Number(value), min = field === "reward" ? 0 : -100, max = field === "reward" ? 100 : 0;
      if (value !== "" && Number.isInteger(n) && n >= min && n <= max) w[field] = n;
      else notice = "請輸入範圍內的整數。";
    } else if (field === "videoCase" && ["有效", "損壞", "空白"].includes(value)) { v.scenario = value; v.committed = false; }
    else if (field === "origin" && provenance.includes(value)) { v.origin = value; v.committed = false; }
    else if (field === "label" && ["待標註", "向左", "向右", "停止", "未知"].includes(value)) { v.label = value; v.committed = false; }
    else if (field === "confidence" && ["高", "中", "低", "未知"].includes(value)) { v.confidence = value; v.committed = false; }
    else if (field === "range" && ["完整片段", "起點至中段", "中段至終點"].includes(value)) { v.range = value; v.committed = false; }
    else if (field === "split" && groups.includes(value)) { v.split = value; v.committed = false; }
    else if (field === "overlap") { v.overlap = checked; v.committed = false; }
    else if (field === "regionIndex" && w.regions[Number(value)]) w.selectedRegion = Number(value);
    else if (field === "regionScope" && ["本次", "遊戲配置", "待審樣本"].includes(value)) w.regionScope = value;
    else if (field === "shape" && kinds.includes(value)) { r.shape = value; w.geometry = "待確認"; clearComparison(w); }
    else if (field === "regionRange" && ["左側", "中央", "右側"].includes(value)) { r.range = value; w.geometry = "待確認"; clearComparison(w); }
    else if (field === "category" && ["路標", "物件", "數值", "事件", "遮罩"].includes(value)) { r.category = value; w.geometry = "待確認"; clearComparison(w); }
    else if (field === "unit" && ["像素", "百分比"].includes(value)) { r.unit = value; w.geometry = "待確認"; clearComparison(w); }
    else if (field === "frequency" && ["每秒 1 次", "每秒 2 次", "每秒 5 次"].includes(value)) { r.frequency = value; w.geometry = "待確認"; clearComparison(w); }
    else if (field === "threshold" && ["50", "70", "80", "90"].includes(value)) { r.threshold = value; w.geometry = "待確認"; clearComparison(w); }
    else if (field === "mode" && ["辨識", "忽略", "遮罩", "追蹤"].includes(value)) { r.mode = value; w.geometry = "待確認"; clearComparison(w); }
    else if (field === "countSet" && ["base", "candidate"].includes(value)) w.countSet = value;
    else if (/^count-[0-5]$/.test(field)) {
      const n = Number(value);
      if (value !== "" && Number.isInteger(n) && n >= 0 && n <= 10000) {
        const counts = w.countSet === "base" ? w.counts : w.candidateCounts;
        counts[Number(field.slice(6))] = n;
        if (w.countSet === "base") w.version.active.counts = [...w.counts];
        clearComparison(w);
      } else notice = "計數須為 0 至 10000 的整數。";
    } else if (["same", "locked", "limits", "rollback"].includes(field)) { w[field] = checked; clearComparison(w); }
    else if (field === "subjective") { w.subjective = checked; clearComparison(w); }
    else if (field === "weight" && ["10", "20", "30", "50"].includes(value)) w.weight = value;
    draw();
  }
  document.addEventListener("click", e => {
    const b = e.target.closest("[data-ls-action]");
    if (!b || b.disabled) return;
    action(b.dataset.lsAction, b.dataset.lsValue || "");
  });
  document.addEventListener("change", e => {
    const el = e.target;
    if (!el.matches("[data-ls-field]")) return;
    change(el.dataset.lsField, el.value, el.checked);
  });
  document.getElementById("dialog").addEventListener("close", () => {
    if (document.getElementById("dialog").open || !openedKey) return;
    const w = workspaces.get(openedKey);
    if (w) {
      w.version.confirm = ""; w.wizard.confirm = false;
      w.background.forEach(task => { task.consentPending = false; });
    }
    openedKey = ""; panel = ""; notice = "";
  });
  function halt() {
    // Invalidate callbacks before clearing all example authorizations.
    clearBackgroundTimer();
    workspaces.forEach(w => { w.version.confirm = ""; w.wizard.confirm = false; stopTasks(w); });
    openedKey = ""; panel = ""; notice = "";
    if (document.querySelector("#dialogBody [data-ls-panel]")) sp.close();
  }
  sp.supplements = sp.supplements || {};
  sp.supplements.lessons = {entry, halt};
})();
