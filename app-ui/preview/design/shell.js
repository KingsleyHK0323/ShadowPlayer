/* OpenAI-Codex_VS_Designer_01 */
/* OpenAI-Codex_Website02. Sandbox-compatible preview confirmation. */
/* OpenAI-Codex_main_preview_qa. Preserve locked shortcuts and user-directed focus. */
(() => {
  "use strict";
  // The preview owns one in-memory state object for all views.
  const defaults = {theme:"system",glass:false,motion:true,reduced:"system",hero:true,
    advanced:false,pro:false,offline:false,noSend:false,mask:true,overlay:false,
    notify:false,ai:false,voice:false,updates:true,keys:true,profile:"standard",textScale:100,
    shortcutOverlay:"未設定",shortcutPause:"未設定",shortcutTakeover:"未設定",
    shortcutStop:"未設定",shortcutEmergency:"未設定"};
  const s = {page:"home",game:"暮嶺遠征",gameId:"game-1",samples:34,phase:"ready",authorized:false,
    prefs:{...defaults},history:[],target:"山脊巡行路線",scope:[],pausedFrom:"",result:null,trainingFailed:false};
  const routes = [
    ["home","首頁","home"],["library","遊戲庫","library"],["learn","學習中心","learn"],
    ["monitor","遊戲監控","monitor"],["tasks","任務","tasks"],["components","元件","box"],
    ["advanced","進階工作區","panel"],["compact","精簡視窗","window"],["overlay","懸浮面板","layers"],
    ["performance","效能","perf"],["data","資料中心","data"],["recovery","復原","restore"],
    ["ai","AI 選配","ai"],["guide","教學","guide"],["first","首次使用","play"],["settings","設定","settings"]
  ];
  const paths = {
    back:'<path d="m15 5-7 7 7 7M8 12h13"/>' ,
    home:'<path d="m3 10 9-7 9 7v10H5V10m4 10v-7h6v7"/>',
    library:'<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M7 12h5m-2.5-2.5v5m6-2.5h.1m2-2h.1"/>',
    learn:'<path d="m3 8 9-5 9 5-9 5-9-5Zm4 3v5c3 3 7 3 10 0v-5m4-3v7"/>',
    monitor:'<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4M6 11h3l2-3 3 5 2-3h2"/>',
    tasks:'<rect x="5" y="4" width="14" height="17" rx="2"/><path d="m8 10 2 2 5-5m-7 9h8"/>',
    box:'<path d="m3 8 9-5 9 5v9l-9 5-9-5Zm0 0 9 5 9-5m-9 5v9"/>',
    panel:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m0-8h12"/>',
    window:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
    layers:'<path d="m3 8 9-5 9 5-9 5-9-5Zm0 5 9 5 9-5m-18 5 9 5 9-5"/>',
    perf:'<path d="M4 18a9 9 0 1 1 16 0H4Zm8-5 4-5"/><circle cx="12" cy="13" r="1"/>',
    data:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
    restore:'<path d="M3 11a9 9 0 1 1 3 8M3 4v7h7m2-5v6l4 3"/>',
    ai:'<rect x="6" y="6" width="12" height="12" rx="3"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4M9 12h6"/>',
    guide:'<path d="M3 5c4-1 7 0 9 2 2-2 5-3 9-2v14c-4-1-7 0-9 2-2-2-5-3-9-2Zm9 2v14"/>',
    settings:'<path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="3"/><circle cx="15" cy="17" r="3"/>',
    search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2"/>',
    moon:'<path d="M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z"/>',
    lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 4v3"/>',
    play:'<path d="m8 5 12 7-12 7Z"/>',pause:'<path d="M8 5v14m8-14v14"/>',
    stop:'<path d="m8 3 8 0 5 5v8l-5 5H8l-5-5V8Z"/><path d="M9 9h6v6H9z"/>',
    plus:'<path d="M12 4v16M4 12h16"/>',check:'<path d="m4 12 5 5 11-11"/>',
    clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l5 3"/>',
    star:'<path d="m12 3 3 6 7 1-5 5 1 7-6-3-6 3 1-7-5-5 7-1Z"/>',
    close:'<path d="m6 6 12 12M18 6 6 18"/>',edit:'<path d="m4 16 12-12 4 4L8 20H4Zm10-10 4 4"/>',
    grid:'<rect x="3" y="3" width="8" height="8" rx="1"/><rect x="13" y="3" width="8" height="8" rx="1"/><rect x="3" y="13" width="8" height="8" rx="1"/><rect x="13" y="13" width="8" height="8" rx="1"/>',
    list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h1m-1 6h1m-1 6h1"/>',
    download:'<path d="M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4"/>',
    shield:'<path d="m12 3 8 3v6c0 5-4 8-8 10-4-2-8-5-8-10V6Z"/><path d="m8 12 3 3 5-6"/>'
  };
  const esc = x => String(x ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const icon = n => '<svg class="ico" viewBox="0 0 24 24" aria-hidden="true">'+(paths[n]||paths.panel)+'</svg>';
  const byId = id => document.getElementById(id);
  let toastTimer, returnFocus, returnRef, returnPage, expanded = window.matchMedia("(min-width: 950px)").matches;
  let pendingDialogCloses=0;
  let lastPage = "";
  const sessions = new Map(), trail=[];
  // Workspace tabs and docking are local presentation state only.
  const workspaceTabs=[{id:"home",pinned:true}], closedTabs=[];
  const dock={side:"none",route:"learn"};
  const previewContexts=new WeakMap(), confirming=new WeakSet();
  let checkpoint=null,faultNotice="",faultKind="異常退出";
  const focusAttrs=["data-focus","data-go","data-sp","data-pref-action","data-file","data-studio","data-player-input","data-file-filter","data-studio-select","data-pref-search","data-file-search","data-gs-field"];
  const gameKey=()=>s.gameId;
  const contextKey=()=>JSON.stringify([gameKey(),s.target,[...s.scope].sort()]);
  const phaseLabels = {ready:"示範待續",recording:"示範錄製中",training:"訓練中",trained:"訓練完成",
    tested:"測試完成",running:"控制執行中",paused:"已暫停",taken:"玩家已接管",stopped:"已停止",emergency:"緊急停止"};
  function apply() {
    const p=s.prefs, dark=window.matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme=p.theme==="system"?(dark?"dark":"light"):p.theme;
    document.documentElement.classList.toggle("glass-on",Boolean(p.glass));
    document.documentElement.classList.toggle("motion-off",!p.motion||p.reduced==="on");
    document.documentElement.style.setProperty("--text-scale",Math.min(200,Math.max(75,Number(p.textScale)||100))/100);
  }
  function toast(message) {
    const el=byId("toast");el.textContent=message;el.hidden=false;
    clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.hidden=true,3000);
  }
  // Preserve the exact logical control, including repeated links to the same route.
  function focusRef(el) {
    if(!(el instanceof Element)) return null;
    const attr=focusAttrs.find(k=>el.hasAttribute(k));
    if(!attr&&!el.id) return null;
    const zone=byId("content").contains(el)?"content":byId("dialog").contains(el)?"dialog":"document";
    const root=zone==="content"?byId("content"):zone==="dialog"?byId("dialog"):document;
    const extra=["data-pref-key","data-file-id","data-studio-key","data-player-input","data-gs-field"]
      .filter(k=>el.hasAttribute(k)).map(k=>[k,el.getAttribute(k)]);
    const value=attr?el.getAttribute(attr):null;
    const matches=attr?Array.from(root.querySelectorAll("["+attr+"]")).filter(node=>
      node.getAttribute(attr)===value&&extra.every(([k,v])=>node.getAttribute(k)===v)):[];
    return {attr,value,id:el.id,zone,extra,ordinal:Math.max(0,matches.indexOf(el))};
  }
  function restoreRef(ref) {
    if(!ref) return null;
    const root=ref.zone==="content"?byId("content"):ref.zone==="dialog"?byId("dialog"):document;
    const candidates=ref.attr?Array.from(root.querySelectorAll("["+ref.attr+"]")).filter(el=>
      el.getAttribute(ref.attr)===ref.value&&ref.extra.every(([k,v])=>el.getAttribute(k)===v)):
      [byId(ref.id)].filter(el=>el&&root.contains(el));
    const next=candidates[ref.ordinal||0]&&!candidates[ref.ordinal||0].disabled?candidates[ref.ordinal||0]:
      candidates.find(el=>!el.disabled);
    next?.focus({preventScroll:true});return next||null;
  }
  // Bind each dialog form to the context in which it was opened.
  function previewContext() {
    return JSON.stringify([gameKey(),s.target,s.phase,s.authorized,s.sourceStatus,
      [...s.scope].sort(),window.SP?.sourceKey?.()||""]);
  }
  function close() {if(byId("dialog").open) byId("dialog").close();}
  function dialog(title,body) {
    const prior=document.activeElement, bodyEl=byId("dialogBody");
    const ref=bodyEl.contains(prior)?focusRef(prior):null;
    const dlg=byId("dialog"), heading=byId("dialogTitle");
    heading.textContent=title;bodyEl.innerHTML=body;
    bodyEl.querySelectorAll("form[data-shell-form],form[data-player-form]").forEach(form=>previewContexts.set(form,previewContext()));
    if(!dlg.open) {
      returnFocus=prior;returnRef=focusRef(prior);returnPage=s.page;
      dlg.showModal();pendingDialogCloses++;heading.focus({preventScroll:true});
    } else if(!restoreRef(ref)) heading.focus({preventScroll:true});
  }
  function set(key,value) {
    const before=s.prefs[key];
    if(Object.is(before,value)) return;
    s.history.push({key,before,after:value});s.prefs[key]=value;apply();render();
  }
  function nav() {
    const navButton=([id,label,glyph])=>'<button data-go="'+id+'" aria-label="'+label+'" title="'+label+'" '+(s.page===id?'aria-current="page"':'')+'>'+icon(glyph)+'<span class="nav-text">'+label+'</span></button>';
    byId("mainNav").innerHTML=routes.slice(0,6).map(navButton).join("");
    byId("toolNav").innerHTML=routes.slice(6).filter(r=>r[0]!=="advanced"||s.prefs.advanced).map(navButton).join("")+
      '<button data-sp="ws-open" aria-label="工作區分頁與停靠" title="工作區分頁與停靠">'+icon("panel")+'<span class="nav-text">分頁與停靠</span></button>';
    byId("app").classList.toggle("rail-collapsed",!expanded);
    byId("app").classList.toggle("rail-expanded",expanded);
    byId("railToggle").setAttribute("aria-expanded",String(expanded));
    byId("railToggle").innerHTML=icon("panel")+'<span>'+(expanded?"收合側欄":"展開側欄")+'</span>';
  }
  const routeLabel=id=>routes.find(r=>r[0]===id)?.[1]||"";
  function rememberTab(id) {
    if(!routes.some(r=>r[0]===id)) return;
    if(!workspaceTabs.some(t=>t.id===id)) workspaceTabs.push({id,pinned:false});
    const i=closedTabs.indexOf(id);if(i>=0) closedTabs.splice(i,1);
  }
  function dockPanel() {
    return '<aside class="sp-dock-panel" aria-label="停靠示例"><div class="eyebrow">停靠示例</div><h2>'+esc(routeLabel(dock.route))+
      '</h2><p class="muted">'+esc(s.game)+' · '+esc(phaseLabels[s.phase]||s.phase)+'</p>'+
      '<div class="actions"><button class="secondary" data-go="'+dock.route+'">切換至分頁</button>'+
      '<button class="secondary" data-sp="ws-open">管理停靠</button></div></aside>';
  }
  function workspaceDialog() {
    const b=(text,act,disabled=false)=>'<button class="secondary" data-sp="ws-'+act+'" data-focus="ws-'+act+'" '+(disabled?"disabled":"")+'>'+esc(text)+'</button>';
    const rows=workspaceTabs.map((t,i)=>'<div class="sp-tab-row"><strong>'+esc(routeLabel(t.id))+(t.id===s.page?" · 目前":"")+
      (t.pinned?" · 已釘選":"")+'</strong><div class="actions">'+b("切換","go-"+t.id)+b(t.pinned?"取消釘選":"釘選","pin-"+t.id,t.id==="home")+
      b("向上","up-"+t.id,i===0)+b("向下","down-"+t.id,i===workspaceTabs.length-1)+b("關閉","close-"+t.id,t.pinned||workspaceTabs.length===1)+'</div></div>').join("");
    dialog("工作區分頁與停靠",'<div class="stack"><p class="muted">分頁只保留本次預覽的導覽位置。停靠不會建立系統視窗或恢復控制。</p>'+
      rows+(closedTabs.length?'<h3>已關閉</h3><div class="actions">'+closedTabs.map(id=>b("重新加入 "+routeLabel(id),"reopen-"+id)).join("")+'</div>':"")+
      '<h3>停靠位置</h3><div class="actions">'+[["none","不顯示"],["left","左側"],["right","右側"],["bottom","底部"]].map(([v,t])=>
      b((dock.side===v?"✓ ":"")+t,"dock-"+v)).join("")+'</div>'+
      '<label>停靠內容<select data-ws-route data-focus="ws-dock-route">'+routes.map(([id,label])=>'<option value="'+id+'" '+(dock.route===id?"selected":"")+'>'+esc(label)+'</option>').join("")+'</select></label>'+
      b("還原停靠","dock-reset")+'<button class="secondary" data-sp="close">完成</button></div>');
  }
  function workspaceAction(a) {
    if(a==="ws-open") {workspaceDialog();return;}
    const v=a.slice(3),parts=v.split("-"),op=parts.shift(),id=parts.join("-");
    if(op==="go"&&routes.some(r=>r[0]===id)) {go(id);return;}
    if(op==="dock"&&["none","left","right","bottom","reset"].includes(id)) {
      dock.side=id==="reset"?"none":id;if(id==="reset") dock.route="learn";
    } else if(op==="reopen"&&closedTabs.includes(id)) rememberTab(id);
    else {
      const i=workspaceTabs.findIndex(t=>t.id===id),t=workspaceTabs[i];if(!t) return;
      if(op==="pin"&&id!=="home") t.pinned=!t.pinned;
      else if(op==="up"&&i>0) [workspaceTabs[i-1],workspaceTabs[i]]=[t,workspaceTabs[i-1]];
      else if(op==="down"&&i<workspaceTabs.length-1) [workspaceTabs[i+1],workspaceTabs[i]]=[t,workspaceTabs[i+1]];
      else if(op==="close"&&!t.pinned&&workspaceTabs.length>1) {
        workspaceTabs.splice(i,1);closedTabs.unshift(id);
        if(s.page===id) {go(workspaceTabs[Math.max(0,i-1)].id);return;}
      }
    }
    render();workspaceDialog();
  }
  // Fault examples stop all activity. Checkpoint restoration never restores authority.
  function recoveryExample() {
    return '<section class="card stack sp-recovery"><h2>故障與檢查點示例</h2><p class="muted">'+
      (faultNotice?esc(faultNotice):"尚未模擬故障。檢查點只保存本次樣本數與目標識別。")+'</p>'+
      '<p class="chip">'+(checkpoint?"已有記憶體檢查點":"尚無檢查點")+'</p><div class="actions">'+
      '<button class="secondary" data-sp="rc-save" '+(!window.SP.checkpointExample?.()?"disabled":"")+'>建立檢查點</button>'+
      '<button class="secondary" data-sp="rc-fault" '+(s.phase==="emergency"?"disabled":"")+'>模擬故障</button>'+
      '<button class="secondary" data-sp="rc-restore" '+(!checkpoint?"disabled":"")+'>檢視復原</button>'+
      '<button class="secondary" data-sp="rc-diagnostic">診斷摘要</button></div></section>';
  }
  function recoveryAction(a) {
    if(a==="rc-save") {
      const next=window.SP.checkpointExample?.();if(!next) return;
      dialog("確認建立檢查點",'<form class="stack" data-shell-form="checkpoint-save"><p>只保留目前樣本數與目標識別。'+
        (checkpoint?"將取代本次舊檢查點。":"")+'</p><label><input type="checkbox" required> 我確認建立示例檢查點</label>'+
        '<button class="primary" type="button" data-preview-confirm>確認建立</button></form>');return;
    }
    if(a==="rc-fault") {
      dialog("模擬故障",'<div class="stack"><p>此示例會急停並撤銷擷取與控制。解除後須重新確認目標。</p>'+
        '<label>故障情境<select data-shell-fault data-focus="rc-fault-kind">'+["異常退出","失焦","無回應","鎖定"].map(x=>
        '<option '+(faultKind===x?"selected":"")+'>'+esc(x)+'</option>').join("")+'</select></label>'+
        '<button class="danger" data-sp="rc-fault-confirm">確認模擬故障</button><button class="secondary" data-sp="close">取消</button></div>');return;
    }
    if(a==="rc-fault-confirm") {
      if(s.phase==="emergency") return;
      faultNotice="已模擬"+faultKind+"，所有操作已停止。請手動解除急停並重新確認目標。";
      control("emergency");return;
    }
    if(a==="rc-restore") {
      const ready=window.SP.canRestoreCheckpoint?.(checkpoint);
      dialog("檢視檢查點復原",'<form class="stack" data-shell-form="checkpoint-restore"><p>'+
        (ready?"復原 "+checkpoint.samples+" 筆示例樣本。":"目前目標或狀態不符。請先解除急停、重新確認相同遊戲及來源。")+
        '</p><p class="muted">復原將撤銷舊測試、擷取與控制授權，不會自動繼續。</p>'+
        (ready?'<label><input type="checkbox" required> 我確認復原此示例</label><button class="primary" type="button" data-preview-confirm>確認復原</button>':
        '<button type="button" class="secondary" data-go="learn">前往重新確認</button>')+
        '<button type="button" class="secondary" data-sp="close">取消</button></form>');return;
    }
    if(a==="rc-diagnostic") {
      dialog("診斷摘要預覽",'<div class="stack"><p>只顯示固定示例欄位，不會傳送或匯出。</p>'+
        '<p>狀態 · '+esc(phaseLabels[s.phase]||s.phase)+'</p><p>來源 · '+(window.SP.isSourceReady?.()?"已確認":"待確認")+
        '</p><p>檢查點 · '+(checkpoint?"存在":"不存在")+'</p><p>'+esc(faultNotice||"尚無故障示例")+
        '</p><button class="secondary" data-sp="close">取消／關閉</button></div>');return;
    }
  }
  document.addEventListener("change",e=>{
    if(e.target.matches("[data-ws-route]")&&routes.some(r=>r[0]===e.target.value)) {dock.route=e.target.value;render();}
    if(e.target.matches("[data-shell-fault]")&&["異常退出","失焦","無回應","鎖定"].includes(e.target.value)) faultKind=e.target.value;
  });
  // The sandbox blocks native form submission. Confirm only the currently open
  // preview form, using an in-memory event after validation.
  const shellForms=new Set(["checkpoint-save","checkpoint-restore"]);
  const playerForms=new Set(["source","cover","organize","create","scope","observe","task-start","authorize","hardware"]);
  function currentPreviewForm(form) {
    return form instanceof HTMLFormElement && form.isConnected && byId("dialog").open &&
      byId("dialogBody").contains(form) &&
      (shellForms.has(form.dataset.shellForm)||playerForms.has(form.dataset.playerForm));
  }
  function confirmationError(button,message,kind) {
    const form=button.form;
    if(!form) return;
    let error=form.querySelector("[data-preview-validation]");
    if(!error) {
      error=document.createElement("p");error.dataset.previewValidation="";
      error.className="muted";error.setAttribute("role","alert");button.before(error);
    }
    error.dataset.previewValidation=kind;error.textContent=message;
  }
  // Clear only the required-field notice once the current form is valid.
  function clearRequiredNotice(e) {
    const field=e.target;
    if(!(field instanceof Element)) return;
    const form=field.closest("form");
    if(!currentPreviewForm(form)||form.querySelector(":invalid")) return;
    form.querySelector('[data-preview-validation="required"]')?.remove();
  }
  document.addEventListener("input",clearRequiredNotice);
  document.addEventListener("change",clearRequiredNotice);
  function confirmPreview(button) {
    const form=button.form;
    if(button.disabled||!currentPreviewForm(form)||confirming.has(form)) return;
    if(!previewContexts.has(form)||previewContexts.get(form)!==previewContext()) {
      confirmationError(button,"來源、範圍或狀態已變更，請取消並重新確認。","stale");return;
    }
    if(!form.reportValidity()) {
      confirmationError(button,"請完成必填欄位及確認項目。","required");return;
    }
    form.querySelector("[data-preview-validation]")?.remove();
    if(!currentPreviewForm(form)||previewContexts.get(form)!==previewContext()) return;
    confirming.add(form);
    try {form.dispatchEvent(new CustomEvent("preview-confirm",{bubbles:true,cancelable:true}));}
    finally {confirming.delete(form);}
  }
  document.addEventListener("click",e=>{
    const button=e.target instanceof Element?e.target.closest("button[data-preview-confirm]"):null;
    if(!button||e.defaultPrevented) return;
    e.preventDefault();if(e.detail>1) return;confirmPreview(button);
  });
  document.addEventListener("keydown",e=>{
    const input=e.target;
    if(e.key!=="Enter"||e.defaultPrevented||e.repeat||e.isComposing||e.keyCode===229||
      e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||!(input instanceof HTMLInputElement)||
      !["text","search","url","email","tel","password","number"].includes(input.type)||
      !currentPreviewForm(input.form)) return;
    const button=input.form.querySelector("button[data-preview-confirm]");
    if(!button||button.disabled) return;
    e.preventDefault();confirmPreview(button);
  });
  // Prevent accidental native navigation without invoking preview actions.
  document.addEventListener("submit",e=>{
    if(e.target instanceof HTMLFormElement&&e.target.matches("[data-shell-form],[data-player-form]")) e.preventDefault();
  });
  document.addEventListener("preview-confirm",e=>{
    const form=e.target.closest("[data-shell-form]");if(!form) return;
    e.preventDefault();
    if(form.dataset.shellForm==="checkpoint-save") {
      const next=window.SP.checkpointExample?.();
      if(!next) {toast("目前狀態不可建立檢查點");return;}
      checkpoint=next;close();render();toast("已建立記憶體檢查點");
    } else if(form.dataset.shellForm==="checkpoint-restore") {
      if(!window.SP.restoreCheckpointExample?.(checkpoint)) {toast("目標或狀態已變更，請重新確認");return;}
      faultNotice="已復原樣本。請重新確認範圍、測試及控制授權。";close();render();toast("檢查點已模擬復原");
    }
  });
  const views = {}, supplements = {};
  // Stop every registered example synchronously, even if one module fails.
  function haltSupplements() {
    try {window.SP.haltWorkspace?.();} catch (_) { /* Continue stopping other modules. */ }
    Object.values(supplements).forEach(module=>{
      try {module.halt?.();} catch (_) { /* Continue stopping other modules. */ }
    });
  }
  function render() {
    const active=document.activeElement, ref=focusRef(active);
    const selection=active && typeof active.selectionStart==="number"?[active.selectionStart,active.selectionEnd]:null;
    apply();nav();
    const pageTitle=routes.find(r=>r[0]===s.page)?.[1]||"首頁";
    byId("crumb").textContent=pageTitle;
    document.title=pageTitle+" · ShadowPlayer V3.3 · 設計互動示例";
    const back=byId("backRoute");back.hidden=!trail.length&&s.page==="home";back.innerHTML=icon("back");
    byId("themeButton").innerHTML=icon(document.documentElement.dataset.theme==="dark"?"sun":"moon");
    byId("privacyButton").innerHTML=icon("shield");
    byId("privacyButton").title=s.prefs.noSend||s.prefs.offline?"禁止對外傳輸":"私隱狀態";
    byId("privacyButton").setAttribute("aria-label",byId("privacyButton").title);
    byId("downloadButton").innerHTML=icon("download");
    byId("notifyButton").innerHTML=icon("tasks");
    byId("notifyButton").title=s.prefs.notify?"通知已開啟":"通知已關閉";
    byId("notifyButton").setAttribute("aria-label",byId("notifyButton").title);
    byId("stopButton").textContent=s.phase==="emergency"?"解除急停":"緊急停止";
    byId("stopButton").dataset.sp=s.phase==="emergency"?"unlock":"emergency";
    byId("stopButton").classList.toggle("emergency-active",s.phase==="emergency");
    document.querySelector(".dialog-safety button").textContent=s.phase==="emergency"?"解除急停":"緊急停止";
    document.querySelector(".dialog-safety button").dataset.sp=s.phase==="emergency"?"unlock":"emergency";
    byId("phaseStatus").innerHTML='<i class="dot"></i>'+esc(phaseLabels[s.phase]||s.phase);
    byId("gameStatus").textContent=(window.SP.gameLabel?.()||s.game)+" · "+s.samples+" / 50";
    byId("privacyStatus").textContent="私隱 · "+(s.prefs.offline||s.prefs.noSend?"禁止對外傳輸":"未授權對外傳輸");
    const hint=document.querySelector(".search-button kbd");
    if(hint) hint.hidden=!s.prefs.keys;
    document.querySelector(".search-button").title="搜尋工作區";
    const content=byId("content");

    const main=views[s.page]?.()||'<div class="view"><h1>頁面準備中</h1><button data-go="home">返回首頁</button></div>';
    const tabStrip=s.page!=="home"&&workspaceTabs.length>1?'<nav class="sp-tab-strip" aria-label="工作區分頁">'+workspaceTabs.map(t=>
      '<button class="secondary" data-go="'+t.id+'" data-focus="tab-'+t.id+'" '+(t.id===s.page?'aria-current="page"':"")+'>'+
      (t.pinned?"釘選 · ":"")+esc(routeLabel(t.id))+'</button>').join("")+'</nav>':"";
    const extras=Object.values(supplements).map(m=>m.entry(s.page)||"").join("")+(s.page==="recovery"?recoveryExample(): "");
    content.innerHTML=tabStrip+(dock.side==="none"?main+extras:
      '<div class="sp-dock-layout" data-side="'+dock.side+'"><div class="sp-dock-main">'+main+extras+'</div>'+dockPanel()+'</div>');
    if(active&&!active.isConnected&&!byId("dialog").open) {
      const next=restoreRef(ref);
      if(next&&selection&&typeof next.setSelectionRange==="function") {
        try {next.setSelectionRange(...selection);} catch (_) { /* Some input types have no text selection. */ }
      }
      if(!next&&ref?.zone==="content") content.focus({preventScroll:true});
    }
  }
  function go(route,returning=false) {
    if(!returning&&route!==s.page&&routes.some(r=>r[0]===route)) {
      const ref=byId("dialog").open?returnRef:focusRef(document.activeElement);
      trail.push({page:s.page,focus:ref?.zone==="content"?ref:null,scroll:byId("content").scrollTop});
      if(trail.length>50) trail.shift();
    }
    if(!routes.some(r=>r[0]===route)) return;
    returnPage=null;
    close();rememberTab(route);if(expanded&&window.matchMedia("(max-width: 600px)").matches) expanded=false;s.page=route;lastPage=route;
    // Sandboxed srcdoc previews keep navigation in memory.
    if(!location.href.startsWith("about:srcdoc") && location.hash.slice(1)!==route) {
      try {location.hash=route;} catch (_) { /* Navigation remains available in memory. */ }
    }
    render();byId("content").scrollTop=0;byId("content").focus({preventScroll:true});
  }
  function backRoute() {
    const prior=trail.pop();
    go(prior?.page||"home",true);
    if(prior) {
      byId("content").scrollTop=prior.scroll;
      if(!restoreRef(prior.focus)) byId("content").focus({preventScroll:true});
    }
  }
  function control(action) {
    if(action==="emergency") {
      if(s.phase==="emergency") return false;
      s.phase="emergency";s.authorized=false;s.pausedFrom="";s.scope=[];
      sessions.forEach(v=>{v.authorized=false;v.phase="stopped";v.pausedFrom="";v.scope=[];});
      window.SP.onEmergency?.();
      window.SP.revokeSourceOnEmergency?.();
      haltSupplements();
    } else if(action==="unlock") {
      if(s.phase!=="emergency") return false;
      s.phase="stopped";s.authorized=false;s.pausedFrom="";s.scope=[];
      if(faultNotice) faultNotice="已解除急停。請重新確認目標、範圍及控制授權。";
    } else {
      if(s.phase==="emergency") {toast("請先手動解除緊急停止");return false;}
      if(action==="pause" && ["running","recording","training"].includes(s.phase)) {
        s.pausedFrom=s.phase;s.phase="paused";
      } else if(action==="resume") {
        const conflict=s.authorized?window.SP.workspaceConflict?.(s.scope):"";
        if(conflict) {toast(conflict);return false;}
        if(window.SP.isSourceReady?.()===false) {toast("請先確認遊戲目標");return false;}
        if(s.phase==="paused" && !s.trainingFailed && ["training","recording"].includes(s.pausedFrom)) {s.phase=s.pausedFrom;s.pausedFrom="";}
        else if(s.authorized && window.SP.validResult?.() && s.result && s.result.contextKey===contextKey() && s.scope.includes("遊戲畫面") && s.scope.length>=2 && ["tested","paused"].includes(s.phase)) {s.phase="running";s.pausedFrom="";}
        else {toast("請先完成測試並明確授權控制");return false;}
      } else if(action==="takeover" && s.phase==="running") {s.phase="taken";s.authorized=false;s.pausedFrom="";}
      else if(action==="return" && s.phase==="taken") {s.phase="paused";s.authorized=false;s.pausedFrom="";}
      else if(action==="stop" && s.phase!=="taken") {haltSupplements();window.SP.onEmergency?.();s.phase="stopped";s.authorized=false;s.pausedFrom="";s.scope=[];}
      else return false;
    }
    close();render();toast(phaseLabels[s.phase]);return true;
  }
  function selectGame(name,target,id) {
    if(["running","recording","training","taken","emergency"].includes(s.phase) || (s.phase==="paused" && s.pausedFrom)) {
      toast("請先停止目前任務並交還控制");return false;
    }
    const nextId=id||(name===s.game?gameKey():"legacy:"+name);
    if(nextId===gameKey()) return true;
    haltSupplements();
    sessions.set(gameKey(),{samples:s.samples,phase:s.phase,authorized:false,target:s.target,scope:[...s.scope],result:s.result,trainingFailed:s.trainingFailed});
    const prior=sessions.get(nextId)||{samples:0,phase:"ready",authorized:false,target:target||"新示範路線",scope:[],result:null,trainingFailed:false};
    Object.assign(s,prior,{game:name,gameId:nextId,authorized:false,pausedFrom:""});render();return true;
  }
  function search() {
    dialog("搜尋工作區",'<label class="stack">頁面或指令<input id="spQuery" placeholder="輸入名稱" autocomplete="off"></label><div id="spResults" class="stack"></div>');
    const q=byId("spQuery"), results=byId("spResults");
    const draw=()=>{const matches=routes.filter(r=>(r[1]+" "+r[0]).toLowerCase().includes(q.value.trim().toLowerCase()));
      const commands=[[s.phase==="emergency"?"解除急停":"緊急停止",s.phase==="emergency"?"unlock":"emergency","stop"],["切換主題","search-theme","sun"],["快捷鍵狀態","shortcut-status","settings"]];
      commands.push(["重設示例","player-reset-preview","restore"],["工作區分頁與停靠","ws-open","panel"]);
      const actions=commands.filter(r=>r[0].includes(q.value.trim()));
      const items=q.value.trim()?(window.SP.searchItems?.(q.value.trim())||[]):[];
      results.innerHTML=matches.map(r=>'<button data-go="'+r[0]+'">'+icon(r[2])+r[1]+'</button>').join("")+
        items.map(r=>'<button data-sp="'+esc(r.action)+'">'+icon("library")+esc(r.label)+'</button>').join("")+
        actions.map(([label,a,i])=>'<button data-sp="'+a+'">'+icon(i)+label+'</button>').join("")||'<p class="muted">沒有符合的頁面。</p>';};
    q.addEventListener("input",draw);draw();q.focus();
  }
  function privacy() {
    dialog("私隱狀態",'<div class="stack"><p>本原型不擷取畫面、不收集輸入，也不連線。</p><p class="muted">遮罩偏好 · '+(s.prefs.mask?"開啟":"關閉")+' · '+(s.prefs.offline||s.prefs.noSend?"對外傳輸已禁止":"對外傳輸仍需個別授權")+'</p><button data-go="settings">開啟設定</button></div>');
  }
  // Original vector landscape, shared by the home and monitor views.
  function land(uniqueId) {
    const id="sp"+String(uniqueId).replace(/[^a-zA-Z0-9]/g,""), fill=n=>'url(#'+id+n+')';
    let seed=9127;const rnd=()=>{seed=(seed*1664525+1013904223)>>>0;return seed/4294967296;};
    let out='<svg class="landscape" viewBox="0 0 1200 430" preserveAspectRatio="xMaxYMid slice" aria-hidden="true"><defs>';
    const grad=(n,colors)=>'<linearGradient id="'+id+n+'" x2="0" y2="1">'+colors.map(([o,c])=>'<stop offset="'+o+'" stop-color="'+c+'"/>').join("")+'</linearGradient>';
    out+=grad("sky",[[0,"#263d59"],[.38,"#667f98"],[.65,"#e0a994"],[.79,"#f3c19e"],[1,"#67849a"]]);
    out+=grad("far",[[0,"#73849c"],[1,"#d4ad9e"]])+grad("mid",[[0,"#536d88"],[1,"#a4b2bc"]]);
    out+=grad("near",[[0,"#3e596f"],[1,"#66869b"]])+grad("forest",[[0,"#365a69"],[1,"#142f3c"]]);
    out+='</defs><rect width="1200" height="430" fill="'+fill("sky")+'"/><circle cx="905" cy="122" r="26" fill="#ffe0b0"/>';
    for(let i=0;i<25;i++){let x=rnd()*1200,y=25+rnd()*135,w=40+rnd()*150;out+='<path d="M'+x+' '+y+' q'+w*.4+' -4 '+w+' -2 q-'+w*.5+' 5 -'+w+' 2Z" fill="#f4c4aa" opacity=".15"/>';}
    const ridge=(points,n)=>'<path d="M'+points+' L1200 430 L0 430Z" fill="'+fill(n)+'"/>';
    out+=ridge("0 170 L65 151 114 168 179 132 270 105 306 137 355 150 410 121 506 100 548 130 598 144 648 125 732 111 766 133 811 145 861 133 912 149 956 130 1000 143 1055 119 1100 131 1158 105 1200 123","far");
    out+='<path d="m179 132 91-27-16 26-11-4-30 24Zm231-11 96-21-24 28-12-4-38 12Zm277 18 45-28 34 22-27-9-23 9Z" fill="#cbd1d2" opacity=".65"/>';
    out+=ridge("0 205 L68 182 112 193 167 170 213 179 255 158 307 174 351 167 394 191 453 164 509 157 562 184 609 170 659 189 713 166 766 174 818 161 852 170 892 163 935 184 983 160 1032 171 1092 144 1130 157 1170 147 1200 157","mid");
    out+=ridge("0 176 L40 173 89 196 137 202 184 219 235 202 274 211 322 229 368 222 420 247 472 243 517 255 567 241 612 236 671 224 714 235 770 219 810 205 856 212 906 191 952 202 1003 180 1040 190 1087 176 1130 186 1170 168 1200 177","near");
    out+=ridge("0 218 L41 222 84 239 126 241 168 258 214 254 261 267 308 268 348 280 402 284 455 298 510 300 559 309 614 303 658 302 698 292 734 287 772 273 818 272 858 254 895 248 934 235 973 236 1016 217 1054 224 1100 212 1152 214 1200 198","forest");
    for(let i=0;i<200;i++){let x=rnd()*1200,y=(x<550?235+x*.14:315-(x-550)*.15)+rnd()*25,h=9+rnd()*24,w=h*.3;
      out+='<path d="M'+x+' '+(y-h)+' l'+w+' '+h+' h-'+(w*2)+'Z" fill="'+(i%2?"#244552":"#345561")+'" opacity=".8"/>';}
    out+='<path d="M757 430 795 393 820 378 844 350 861 347 880 322 907 311 925 283 948 277 966 285 983 279 1003 294 1018 329 1040 337 1065 364 1093 374 1145 430Z" fill="#344e5d" stroke="#627b88"/>';
    out+='<path d="m795 393 49-43 17-3-21 39-29 22Zm66-46 19-25 27-11-19 40-35 37Zm46-36 18-28 23-6-8 41-38 48Z" fill="#617785"/>';
    out+='<g stroke="#263844" stroke-width="3" stroke-linejoin="round"><path d="m918 281 30-8 37 9-31 14-36-10Z" fill="#788a94"/><path d="m933 279 9-57m25 57-8-57m-22 38 27-25m-23 0 23 25" fill="none"/><path d="m939 202 8 5 22-5v17l-22 5-8-5Z" fill="#465862"/><path d="m944 207 4 2v10l-4-2Zm8 1 12-4v10l-12 4Z" fill="#e4b78c"/><path d="m933 201 19-13 22 12-27 7Z" fill="#344854"/></g>';
    for(let i=0;i<80;i++){let x=rnd()*1200,y=400+rnd()*42,h=25+rnd()*60;if(x>780&&x<1080)continue;out+='<path d="M'+x+' '+(y-h)+' l'+h*.29+' '+h+' h-'+h*.58+'Z" fill="#17323d"/>';}
    return out+'</svg>';
  }
  window.SP={state:s,defaults,views,supplements,haltSupplements,esc,icon,land,go,render,toast,dialog,close,set,apply,control,selectGame,gameKey};
  document.addEventListener("click",e=>{
    if(e.target.closest(".skip-link")) {e.preventDefault();byId("content").focus();return;}
    const link=e.target.closest("[data-go]");
    if(link) {go(link.dataset.go);return;}
    const b=e.target.closest("[data-sp]");if(!b) return;
    const a=b.dataset.sp;
    if(a==="back-route") backRoute();
    else if(a==="search") search();
    else if(a==="close") close();
    else if(a==="privacy") privacy();
    else if(a==="rail") {expanded=!expanded;nav();}
    else if(a==="theme") set("theme",document.documentElement.dataset.theme==="dark"?"light":"dark");
    else if(a==="search-theme") {close();set("theme",document.documentElement.dataset.theme==="dark"?"light":"dark");}
    else if(a==="emergency") control("emergency");
    else if(a==="unlock") control("unlock");
    else if(a==="reload-preview") location.reload();
    else if(a==="downloads") go("components");
    else if(a==="notifications") notifications();
    else if(a==="shortcut-status") shortcutStatus();
    else if(a.startsWith("ws-")) workspaceAction(a);
    else if(a.startsWith("rc-")) recoveryAction(a);
    else if(a==="toggle-notify") {set("notify",!s.prefs.notify);notifications();}
  });
  function notifications() {
    dialog("通知",'<div class="stack"><p>桌面通知 · '+(s.prefs.notify?"開啟":"關閉")+'</p><p class="muted">僅模擬通知偏好，不會發送系統通知。</p>'+
      '<button data-sp="toggle-notify">'+(s.prefs.notify?"關閉通知":"開啟通知")+'</button></div>');
  }
  // Page-local shortcuts are opt-in. No device hooks or synthetic input are used.
  const shortcutRows=[
    ["shortcutOverlay","懸浮面板"],["shortcutPause","暫停／恢復"],
    ["shortcutTakeover","玩家接管"],["shortcutStop","停止任務"],["shortcutEmergency","緊急停止"]
  ];
  function shortcutStatus() {
    const rows=shortcutRows.map(([k,label])=>'<p>'+label+' · '+esc(s.prefs[k]||"未設定")+'</p>').join("");
    dialog("快捷鍵狀態",'<div class="stack"><p>頁面快捷鍵 · '+(s.prefs.keys?"已啟用":"已停用")+'</p>'+
      rows+'<p class="muted">僅在預覽頁面聚焦時處理已指派按鍵。輸入與編輯時不處理控制快捷鍵。重複指派不會執行。</p>'+
      '<button data-go="settings">開啟設定</button></div>');
  }
  function shortcutAction(key) {
    if(key==="shortcutEmergency") {control("emergency");return;}
    if(s.phase==="emergency") return;
    if(key==="shortcutOverlay") {
      if(!window.SP.getGamePref||!window.SP.setGamePref) return;
      window.SP.setGamePref("overlay",!window.SP.getGamePref("overlay"));return;
    }
    if(key==="shortcutPause") {
      if(["running","recording","training"].includes(s.phase)) control("pause");
      else if(s.phase==="paused" && !s.trainingFailed &&
        (["recording","training"].includes(s.pausedFrom) ||
         (s.authorized && s.result && s.result.contextKey===contextKey()))) control("resume");
      return;
    }
    if(key==="shortcutTakeover" && s.phase==="running") {control("takeover");return;}
    if(key==="shortcutStop" && ["running","recording","training","paused"].includes(s.phase)) control("stop");
  }
  function shortcutForEvent(e,reportConflict=false) {
    if(!s.prefs.keys || e.defaultPrevented || e.repeat || e.isComposing || e.keyCode===229) return;
    const target=e.target;
    const editing=target instanceof Element && Boolean(target.closest(
      'input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="combobox"]'));
    if(editing) return;
    // Leave browser and operating-system shortcuts untouched.
    if(e.ctrlKey||e.metaKey||!e.altKey||!e.shiftKey) return;
    const letter=String(e.key).toUpperCase();
    if(!/^[OPTSE]$/.test(letter)) return;
    const value="Alt+Shift+"+letter;
    const matches=shortcutRows.filter(([k])=>s.prefs[k]===value);
    if(matches.length!==1) {
      if(reportConflict&&matches.length>1) toast("快捷鍵重複指派，請在設定中調整");
      return;
    }
    return matches[0][0];
  }
  window.SP.isEmergencyShortcut=e=>shortcutForEvent(e)==="shortcutEmergency";
  document.addEventListener("keydown",e=>{
    const key=shortcutForEvent(e,true);
    if(!key) return;
    if(byId("dialog").open && key!=="shortcutEmergency") return;
    e.preventDefault();shortcutAction(key);
  });
  document.addEventListener("DOMContentLoaded",()=>{
    document.querySelector(".search-button").innerHTML=icon("search")+'<span>搜尋</span>';
    const dlg=byId("dialog");
    dlg.addEventListener("close",()=>{
      // Native close events are queued. Only the last opening can need a fallback.
      if(!pendingDialogCloses) return;
      pendingDialogCloses--;
      if(pendingDialogCloses||dlg.open||s.page!==returnPage) return;
      const usable=el=>el?.isConnected&&el!==document.body&&el!==document.documentElement&&
        !dlg.contains(el)&&!el.disabled&&!el.hidden;
      if(usable(document.activeElement)) return;
      if(usable(returnFocus)) returnFocus.focus({preventScroll:true});
      if(!usable(document.activeElement)) restoreRef(returnRef);
      if(!usable(document.activeElement)) byId("content").focus({preventScroll:true});
    });
    window.addEventListener("hashchange",()=>{
      const route=location.hash.slice(1);
      if(route!==lastPage && routes.some(r=>r[0]===route)) {
        const index=trail.map(entry=>entry.page).lastIndexOf(route);
        if(index>=0) {
          const prior=trail[index];trail.splice(index);go(route,true);
          byId("content").scrollTop=prior.scroll;
          if(!restoreRef(prior.focus)) byId("content").focus({preventScroll:true});
        } else go(route);
      }
    });
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change",apply);
    const route=location.hash.slice(1);
    s.page=routes.some(r=>r[0]===route)?route:"home";lastPage=s.page;rememberTab(s.page);
    const content=byId("content");
    const fail=()=>{content.innerHTML='<div class="view"><h1>設計預覽未能載入</h1><p role="alert">部分介面未完成初始化，請重新載入。</p><button data-sp="reload-preview">重新載入</button></div>';};
    // Report readiness only after every required view has registered and the first view has rendered.
    if(!routes.every(r=>typeof views[r[0]]==="function")||!["lessons","options","safety"].every(k=>typeof supplements[k]?.entry==="function"&&typeof supplements[k]?.halt==="function")) {fail();return;}
    try {
      render();
      if(!content.querySelector("h1")) {fail();return;}
      if(window.parent!==window) window.parent.postMessage("sp-preview:ready:design","*");
    } catch (_) {fail();}
  });
})();
