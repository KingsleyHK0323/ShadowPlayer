/* OpenAI-Codex_VS_Designer_02 | OpenAI-Codex_Website03 */
/* OpenAI-Codex_Website02. Invalidate data permissions on emergency stop. */
/* OpenAI-Codex_main_preview_qa. Keep game permissions scoped and clear revoked grants. */
(() => {
  "use strict";
  const sp=window.SP, s=sp.state, esc=sp.esc;
  // Each row defines a preview control, its initial value and its impact.
  const groups=[
    ["一般",[["startPage","啟動頁面","首頁",["首頁","上次工作區"],"決定下次開啟時的工作區。"],["rememberWindow","記住視窗大小與位置",true,null,"示例下次開啟時沿用視窗配置。"],["tray","常駐系統匣",false,null,"關閉視窗後保留示例工作階段。"],["startup","開機啟動",false,null,"只預覽啟動偏好，不變更系統設定。"]]],
    ["外觀與個人化",[["theme","主題","system",["system","light","dark"],"切換所有頁面的深淺色。"],["glass","玻璃效果",false,null,"增加工具列的透明效果。"],["motion","介面動效",true,null,"控制介面過場與互動動畫。"],["hero","大型遊戲背景",true,null,"在首頁顯示遊戲風景。"]]],
    ["語言與地區",[["locale","介面語言","zh-HK",["en-US","en-GB","zh-HK","zh-TW","zh-CN","ja-JP","ko-KR"],"僅預覽語言偏好，設計稿維持繁體中文。"]]],
    ["無障礙",[["reduced","減少動態效果","system",["system","on","off"],"減少動畫與過場。"],["textScale","文字比例",100,[80,140,5],"調整預覽文字大小。"]]],
    ["遊戲管理",[["discover","自動識別遊戲",false,null,"開啟後可在新增遊戲時顯示識別建議。"],["gameShare","跨遊戲共享學習成果",false,null,"允許選取可共享的成果。"]]],
    ["機器學習",[["backgroundLearn","遊玩時收集樣本",false,null,"允許正常遊玩時收集新樣本。"],["learnMethod","學習方式","示範",["示範","模仿","強化","AI 輔助","持續學習"],"設定預設學習方式。"]]],
    ["AI 模型",[["ai","啟用模型選配",false,null,"核心機器學習可獨立使用。"],["fallback","自動備援",false,null,"模型失敗時可使用已授權備援。"],["cloud","雲端資料傳輸",false,null,"雲端傳輸仍須逐項授權。"]]],
    ["畫面擷取",[["captureMode","擷取範圍","視窗",["自動","視窗","螢幕","區域","多區域"],"決定預覽的擷取範圍。"],["keyHz","關鍵區域頻率",60,[30,360,1],"完整畫面頻率不可高於關鍵區域。"],["fullHz","完整畫面頻率",30,[30,360,1],"完整畫面頻率須小於或等於關鍵區域。"]]],
    ["操作控制",[["inputPause","玩家輸入時自動暫停",false,null,"鍵盤或滑鼠輸入可觸發交還控制。"]]],
    ["懸浮控制面板",[["overlay","顯示懸浮面板",false,null,"關閉面板不會停止任務。"],["overlayMode","面板模式","Standard",["Mini","Standard","Advanced"],"調整懸浮面板的資訊密度。"],["perGameLayout","每遊戲獨立佈局",false,null,"開啟後各遊戲分別保存精簡視窗及懸浮面板佈局。"]]],
    ["快捷鍵",[["keys","啟用快捷鍵",true,null,"停用後仍可使用畫面上的緊急停止。快捷鍵僅在預覽頁聚焦時生效。"],
      ...[["shortcutOverlay","切換懸浮面板"],["shortcutPause","暫停／恢復"],["shortcutTakeover","手動接管"],["shortcutStop","停止任務"],["shortcutEmergency","緊急停止"]]
        .map(([k,n])=>[k,n,"未設定",["未設定",...["O","P","T","S","E"].map(c=>"Alt+Shift+"+c)],"同一組合不可分配給多個動作。"])]],
    ["語音控制",[["voice","啟用語音控制",false,null,"語音僅在自行開啟後使用。"],["voiceMode","辨識模式","按住說話",["按住說話","喚醒詞","持續辨識"],"首次啟用採按住說話。"]]],
    ["硬件與效能",[["perfProfile","效能配置","平衡",["節能","平衡","高效能","自訂"],"調整模擬資源配置。"],["adaptive","自適應效能",false,null,"允許按負載調整配置。"]]],
    ["資料與儲存",[["storageLocation","示例儲存位置","虛擬磁碟 A",["虛擬磁碟 A","虛擬磁碟 B"],"決定新建示例的目的地，不移動既有資料。"],["storageLimit","啟用容量上限",false,null,"限制模擬資料容量。"],["limitMB","容量上限（MB）",2048,[512,8192,512],"容量上限以 MB 計算。"],["gameStorageLimit","啟用此遊戲容量上限",false,null,"只限制目前遊戲的示例資料。"],["gameLimitMB","此遊戲上限（MB）",1024,[512,8192,512],"逐遊戲上限與全域上限同時生效。"],["spaceGuard","最低剩餘空間保護",false,null,"低於門檻時暫停示例寫入；容量耗盡時一律保留原件。"],["spaceMB","最低剩餘空間（MB）",512,[128,8192,128],"只在空間保護開啟時套用。"],["autoBackup","自動備份",false,null,"允許模擬自動備份。"],["autoClean","自動清理暫存",false,null,"僅清理可重建暫存，保留學習資料及原件。"],["periodicCheck","定期資料檢查",false,null,"只檢查示例完整性，不修改原件。"],["backgroundAnalysis","背景資料分析",false,null,"只分析已存在的示例資料。"],["encryptionMode","額外加密範圍","none",["none","sensitive","all","custom"],"只模擬加密選擇；憑證不納入封裝。"]]],
    ["網絡與同步",[["sync","自動同步",false,null,"同步衝突時每次由使用者選擇。"]]],
    ["私隱與安全",[["profile","私隱配置","standard",["standard","privacy","offline"],"切換配置不會提升既有權限。"],["offline","完全離線",false,null,"禁止模擬對外傳輸及更新檢查。"],["noSend","禁止對外傳輸",false,null,"獨立限制對外資料傳輸。"],["mask","遮罩敏感資料",true,null,"在預覽中隱藏敏感資訊。"],["optionalCollection","非必要紀錄及收集",false,null,"關閉時停止背景收集，保留必要安全狀態。"]]],
    ["通知",[["notify","桌面通知",false,null,"通知預設關閉。"],["taskNotice","任務完成通知",false,null,"選擇是否顯示任務完成通知。"],["errorNotice","錯誤通知",false,null,"必要安全狀態仍保持可見。"]]],
    ["更新",[["updates","自動檢查更新",true,null,"標準配置最多每 24 小時檢查一次。"],["channel","更新通道","Stable",["Stable","Beta","Snapshot","Developer"],"只切換預覽通道。"],["downloadUpdates","自動下載更新",false,null,"下載與安裝各自授權。"]]],
    ["進階設定",[["advanced","進階工作區",false,null,"顯示進階工作區入口。"],["pro","專業數據",false,null,"顯示可編排的專業指標。"]]],
    ["關於 ShadowPlayer",[["aboutInfo","顯示版本資訊",true,null,"V3.3 為設計審閱稿代號。"]]]
  ];
  // Shared shell defaults take precedence over module defaults.
  const rows=groups.flatMap(([group,items])=>items.map(([key,name,initial,options,impact])=>({group,key,name,initial,options,impact})));
  const extra={favorites:[],gamePrefs:{},permissionRules:{},gameAIConfigs:{},presetSlots:{},encryptedFormats:[],
    syncRoutes:{local:false,lan:false,cloud:false},syncDirections:{}};
  rows.forEach(r=>{if(!(r.key in sp.defaults))sp.defaults[r.key]=r.initial});
  Object.entries(extra).forEach(([k,v])=>{if(!(k in sp.defaults))sp.defaults[k]=v});
  Object.entries(sp.defaults).forEach(([k,v])=>{if(!(k in s.prefs))s.prefs[k]=v});
  let group="一般", search="", scope="global", modified=false, detail="startPage", batch=0, currentBatch=0;
  const style=document.createElement("style");
  style.textContent=`
    .set3-layout{display:grid;grid-template-columns:minmax(170px, .7fr) minmax(280px, 1.8fr) minmax(190px,.85fr);gap:14px;align-items:start}
    .set3-nav,.set3-main,.set3-info{min-width:0;display:grid;gap:10px}
    .set3-nav button{text-align:left;padding:7px 10px;border:1px solid transparent;background:transparent}
    .set3-nav button[aria-current=true]{color:var(--accent);background:var(--raised);border-color:var(--line)}
    .set3-field{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:13px 0;border-bottom:1px solid var(--line);flex-wrap:wrap}
    .set3-field:last-child{border-bottom:0}.set3-field strong{display:block}
    .set3-controls,.set3-actions{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
    .set3-input{width:100%;min-width:0;padding:9px;border:1px solid var(--line);border-radius:8px;background:var(--raised);color:var(--text);font:inherit}
    .set3-select{max-width:100%;padding:7px;border:1px solid var(--line);border-radius:8px;background:var(--raised);color:var(--text);font:inherit}
    .set3-switch[aria-checked=true]{background:var(--accent);color:var(--ink);border-color:var(--accent)}
    .set3-note{border-left:2px solid var(--accent);padding-left:10px}
    .set3-history{font-size:12px;color:var(--muted);padding:6px 0;border-bottom:1px solid var(--line)}
    .set3-group-select{display:none}
    @media(max-width:1100px){.set3-layout{grid-template-columns:minmax(0,1fr) minmax(0,2fr)}
      .set3-nav{grid-column:1;grid-row:1 / span 2;align-content:start}
      .set3-main{grid-column:2;grid-row:1}.set3-info{grid-column:2;grid-row:2}}
    @media(max-width:1100px), (max-height:850px){
      .set3-nav{display:grid;grid-column:1;grid-row:1;overflow:visible;max-height:none}
      .set3-nav>button{display:none}.set3-group-select{display:grid;gap:5px;min-width:0}
      .set3-layout{grid-template-columns:minmax(0,1fr)}
      .set3-main{grid-column:1;grid-row:2}.set3-info{grid-column:1;grid-row:3;gap:5px}
      .set3-field{align-items:flex-start}}
    @media(min-width:701px) and (max-width:1100px), (min-width:701px) and (max-height:850px){.set3-layout{grid-template-columns:minmax(0,2fr) minmax(170px,.8fr)}.set3-nav{grid-column:1 / -1;grid-row:1;grid-template-columns:repeat(2,minmax(0,1fr))}.set3-main{grid-column:1;grid-row:2}.set3-info{grid-column:2;grid-row:2}}
  `;
  document.head.appendChild(style);
  const names={system:"跟隨系統",light:"淺色",dark:"深色",on:"開啟",off:"關閉",standard:"標準",privacy:"高私隱",offline:"完全離線",
    none:"不啟用",sensitive:"敏感類型",all:"全部",custom:"自訂"};
  const label=v=>typeof v==="boolean"?(v?"開啟":"關閉"):(names[v]??String(v));
  // Stable identifiers keep identically named games separate.
  const gameKey=()=>sp.gameKey();
  const override=()=>Boolean(s.prefs.gamePrefs?.[gameKey()]?.enabled);
  const value=r=>scope==="game"&&override()&&s.prefs.gamePrefs[gameKey()].values?.[r.key]!==undefined?s.prefs.gamePrefs[gameKey()].values[r.key]:s.prefs[r.key];
  const button=(t,a,k="",cls="secondary")=>`<button class="${cls}" data-pref-action="${a}" data-pref-key="${esc(k)}" data-focus="pref-${esc(a+"-"+k)}">${esc(t)}</button>`;
  function write(k,v){
    const n=s.history.length;sp.set(k,v);
    if(s.history.length>n)s.history.at(-1).batch=currentBatch||++batch;
    document.documentElement.style.setProperty("--set3-scale",Number(s.prefs.textScale||100)/100);
  }
  function writeGame(k,v){
    const n=s.history.length;write(k,v);
    if(s.history.length>n)s.history.at(-1).gameId=gameKey();
  }
  function transaction(fn){const prev=currentBatch;currentBatch=++batch;try{fn()}finally{currentBatch=prev}}
  const gameKeys=new Set(["learnMethod","backgroundLearn","captureMode","keyHz","fullHz","inputPause","overlay","overlayMode","storageLocation","gameStorageLimit","gameLimitMB"]);
  // Effective values follow an enabled game override before the global preference.
  sp.getGamePref=k=>{
    const g=s.prefs.gamePrefs?.[gameKey()];
    return gameKeys.has(k)&&g?.enabled&&g.values?.[k]!==undefined?g.values[k]:s.prefs[k];
  };
  sp.setGamePref=(k,v)=>{
    if(!gameKeys.has(k))return;
    const previous=scope;
    scope=override()?"game":"global";
    try{transaction(()=>change(k,v))}finally{scope=previous}
  };
  // Reuse the global profile confirmation and its grouped undo from onboarding.
  sp.previewProfile=v=>{
    if(!["standard","privacy","offline"].includes(v))return;
    const previous=scope;scope="global";
    try{transaction(()=>change("profile",v))}finally{scope=previous}
  };
  function assign(k,v){
    if(scope==="game"){
      if(!gameKeys.has(k)){sp.toast("此項目僅適用全域設定");return}
      if(!override()){sp.toast("請先啟用此遊戲覆寫");return}
      const all={...s.prefs.gamePrefs}, g={...all[gameKey()]};
      const pair=["keyHz","fullHz"].includes(k)?{keyHz:g.values?.keyHz??s.prefs.keyHz,fullHz:g.values?.fullHz??s.prefs.fullHz}:{};
      g.values={...g.values,...pair,[k]:v};all[gameKey()]=g;writeGame("gamePrefs",all);
    }else{
      write(k,v);
      if(["ai","cloud"].includes(k)&&v===false)revokeGameCloud();
    }
  }
  // Apply a valid pair in an order that keeps every intermediate state valid.
  function frequencyPair(keyHz,fullHz){
    if(fullHz>keyHz)return;
    if(scope==="game"){
      if(!override()){sp.toast("請先啟用此遊戲覆寫");return}
      const all={...s.prefs.gamePrefs}, g={...all[gameKey()]};
      g.values={...g.values,keyHz,fullHz};all[gameKey()]=g;writeGame("gamePrefs",all);
    }else if(fullHz>s.prefs.keyHz){
      write("keyHz",keyHz);write("fullHz",fullHz);
    }else{
      write("fullHz",fullHz);write("keyHz",keyHz);
    }
  }
  function validFrequencies(p){
    if(p.fullHz>p.keyHz)return false;
    return Object.values(p.gamePrefs||{}).every(g=>{
      const v=g.values||{};
      return (v.fullHz??p.fullHz)<=(v.keyHz??p.keyHz);
    });
  }
  function conflict(k,v){
    if(k==="backgroundLearn"&&v&&!s.prefs.optionalCollection)return "請先明確開啟非必要收集。";
    if(k==="fullHz"&&v>value(rows.find(r=>r.key==="keyHz")))return "完整畫面頻率不可高於關鍵區域。";
    if(k==="keyHz"&&v<value(rows.find(r=>r.key==="fullHz")))return "關鍵區域頻率不可低於完整畫面。";
    if(["sync","cloud","updates","downloadUpdates"].includes(k)&&v&&(s.prefs.offline||s.prefs.noSend))return "離線或禁止外傳時無法啟用此項目。";
    if(k==="cloud"&&v&&sp.permissionDecision?.("cloud")==="deny")return "目前的權限規則禁止雲端傳輸。";
    if(k==="ai"&&v&&s.prefs.modelSource==="雲端"&&(s.prefs.offline||s.prefs.noSend||!s.prefs.cloud))return "雲端模型需要獨立傳輸授權。";
    if(k.startsWith("shortcut")&&v!=="未設定"){
      const used=rows.find(r=>r.key!==k&&r.key.startsWith("shortcut")&&s.prefs[r.key]===v);
      if(used)return v+" 已指派給「"+used.name+"」。請先解除該指派。";
    }
    return "";
  }
  // A denial at any scope wins. Grants below are single-use, in-memory previews.
  const permissionLabels={cloud:"雲端模型傳輸",sync:"同步",updates:"更新檢查",downloadUpdates:"更新下載"};
  const permissionScopes={global:"全域",game:"目前遊戲",feature:"功能",extension:"擴充元件"};
  let policyAction="cloud", policyScope="game", pendingPermission=null;
  const policyKey=(level,action)=>JSON.stringify([level,level==="game"?gameKey():level==="feature"?action:level==="extension"?"model-preview":"all",action]);
  sp.permissionDecision=action=>{
    if(!permissionLabels[action])return "deny";
    if(s.prefs.offline||s.prefs.noSend)return "deny";
    const rules=s.prefs.permissionRules||{};
    return Object.keys(permissionScopes).some(level=>rules[policyKey(level,action)]==="deny")?"deny":"ask";
  };
  // Per-game AI configurations are opt-in and keyed by the stable game identity.
  const aiDefaults={enabled:false,model:"本機示例 A",temperature:50,mix:50};
  const aiConfig=id=>({...aiDefaults,...s.prefs.gameAIConfigs?.[id]});
  sp.getGameAIConfig=(id=gameKey())=>aiConfig(id);
  function cloudConfigAllowed(){
    return Boolean(s.prefs.cloud&&!s.prefs.offline&&!s.prefs.noSend&&sp.permissionDecision("cloud")!=="deny");
  }
  function saveAIConfig(next){
    if(next.enabled&&next.model==="雲端示例"&&!cloudConfigAllowed()){sp.toast("雲端設定需要全域及此遊戲的傳輸許可");return}
    writeGame("gameAIConfigs",{...s.prefs.gameAIConfigs,[gameKey()]:next});
  }
  function invalidateCloudPermission(){
    if(pendingPermission?.action==="cloud")pendingPermission=null;
    sp.revokeCloudExample?.();
  }
  function revokeGameCloud(onlyGame=null){
    if(onlyGame===null||onlyGame===gameKey())invalidateCloudPermission();
    const configs={...s.prefs.gameAIConfigs};let changed=false;
    Object.keys(configs).forEach(id=>{
      if(onlyGame!==null&&id!==onlyGame)return;
      if(configs[id].enabled&&configs[id].model==="雲端示例"){configs[id]={...configs[id],enabled:false};changed=true;}
    });
    if(changed)(onlyGame===null?write:writeGame)("gameAIConfigs",configs);
  }
  function revokeSyncRoutes(){
    if(Object.values(s.prefs.syncRoutes||{}).some(Boolean))write("syncRoutes",{local:false,lan:false,cloud:false});
  }
  function stopOptional(){
    if(s.prefs.backgroundLearn)write("backgroundLearn",false);
    if(s.prefs.backgroundAnalysis)write("backgroundAnalysis",false);
    const all={...s.prefs.gamePrefs};let changed=false;
    Object.keys(all).forEach(id=>{
      if(all[id].values?.backgroundLearn){all[id]={...all[id],values:{...all[id].values,backgroundLearn:false}};changed=true}
    });
    if(changed)write("gamePrefs",all);
  }
  // Presets contain presentation and rate preferences only, never permissions.
  const presetKeys=["theme","glass","motion","reduced","hero","textScale","locale","keyHz","fullHz","overlayMode"];
  let presetSlot="1", presetPending=null;
  const presetScope=()=>JSON.stringify([scope,scope==="game"?gameKey():"global"]);
  const presetFields=()=>presetKeys.filter(k=>scope==="global"||gameKeys.has(k));
  function presetValues(slot){
    const saved=s.prefs.presetSlots?.[presetScope()]?.[slot];
    const seed=slot==="2"?{theme:"dark",motion:false,keyHz:90,fullHz:45}:
      slot==="3"?{theme:"light",reduced:"on",keyHz:60,fullHz:30}:{};
    return Object.fromEntries(presetFields().map(k=>[k,saved?.[k]??seed[k]??sp.defaults[k]]));
  }
  function presetsPanel(){
    return '<details class="set3-note"><summary>快速切換配置</summary><p class="muted">配置僅包含介面及速率，不會授予權限。全域與每遊戲分開保存。</p>'+
      '<label>配置 <select class="set3-select" data-pref-preset data-focus="preset-slot">'+
      ["1","2","3"].map(x=>'<option value="'+x+'" '+(x===presetSlot?"selected":"")+'>配置 '+x+'</option>').join("")+
      '</select></label><div class="set3-actions">'+button("預覽切換","presetPreview")+button("保存目前設定至此配置","presetSave")+
      button("重設此配置","presetReset")+'</div></details>';
  }
  function encryptionPanel(){
    return '<section class="set3-note"><h3>封裝加密示例</h3><p class="muted">選取格式只改變模擬封裝標記，不收集密碼。</p>'+
      (s.prefs.encryptionMode==="custom"?[".spmodel",".spdata",".spconfig",".spbackup",".spproject"].map(k=>
        button((s.prefs.encryptedFormats.includes(k)?"取消 ":"選取 ")+k,"encryptFormat",k)).join(""):"")+
      '<button class="secondary" data-go="data">前往封裝與分享示例</button></section>';
  }
  sp.revokeGameCloud=revokeGameCloud;
  sp.gameAIActive=()=>{
    const c=aiConfig(gameKey());
    return Boolean(c.enabled&&s.prefs.ai&&(c.model!=="雲端示例"||cloudConfigAllowed()));
  };
  function gameAIPanel(){
    const c=aiConfig(gameKey());
    return '<section class="set3-note"><h3>逐遊戲 AI 配置</h3><p>'+esc(s.game)+' · '+(c.enabled?"已選配":"預設關閉")+'</p>'+
      '<p class="muted">各遊戲獨立保存示例配置。啟用全域 AI 及逐項授權後才可模擬使用。</p>'+
      '<button class="secondary set3-switch" role="switch" aria-label="此遊戲 AI 選配" aria-checked="'+c.enabled+'" data-pref-action="gameAIToggle" data-focus="game-ai-toggle">'+label(c.enabled)+'</button>'+
      '<label> 模型 <select class="set3-select" data-game-ai="model" data-focus="game-ai-model">'+
      ["本機示例 A","本機示例 B","雲端示例"].map(x=>'<option '+(x===c.model?"selected":"")+'>'+esc(x)+'</option>').join("")+'</select></label>'+
      ["temperature","mix"].map((k,i)=>'<label> '+(i?"混合比例":"溫度（示例比例）")+' <input class="set3-select" type="number" min="0" max="100" step="1" value="'+c[k]+'" data-game-ai="'+k+'" data-focus="game-ai-'+k+'"></label>').join("")+
      button("重設此遊戲 AI 配置","gameAIReset")+'</section>';
  }
  sp.requestPermission=(action,complete)=>{
    if(s.phase==="emergency") {sp.toast("緊急停止中，無法提出新的模擬授權。");return;}
    if(sp.permissionDecision(action)==="deny"){sp.toast("目前的私隱或範圍限制禁止此操作");return}
    pendingPermission={action,complete,game:gameKey()};
    sp.dialog("確認單次模擬授權",'<div class="set3-main"><p>操作 · '+esc(permissionLabels[action])+'</p><p>遊戲 · '+esc(s.game)+'</p><p class="muted">僅預覽操作類型及遊戲名稱，不會傳送資料。取消後下次仍須確認。</p>'+
      button("取消","permissionCancel")+button("只允許本次","permissionAllow")+'</div>');
  };
  function permissionPanel(){
    const rules=s.prefs.permissionRules||{};
    const denied=Object.entries(rules).filter(([,v])=>v==="deny").length;
    return '<section class="set3-note"><h3>分層權限</h3><p class="muted">全域、遊戲、功能及擴充元件的拒絕均優先。單次授權不會保存。</p>'+
      '<div class="set3-actions"><label>操作 <select class="set3-select" data-policy="action" data-focus="policy-action">'+
      Object.entries(permissionLabels).map(([k,v])=>'<option value="'+k+'" '+(k===policyAction?"selected":"")+'>'+esc(v)+'</option>').join("")+'</select></label>'+
      '<label>範圍 <select class="set3-select" data-policy="scope" data-focus="policy-scope">'+
      Object.entries(permissionScopes).map(([k,v])=>'<option value="'+k+'" '+(k===policyScope?"selected":"")+'>'+esc(v)+'</option>').join("")+'</select></label></div>'+
      '<p>此範圍 · '+(rules[policyKey(policyScope,policyAction)]==="deny"?"拒絕":"每次詢問／繼承")+'；有效限制 · '+(sp.permissionDecision(policyAction)==="deny"?"禁止":"每次詢問")+'</p>'+
      button("拒絕此範圍","policyDeny")+button("改為詢問","policyAsk")+button("重設範圍規則","policyReset")+
      '<p class="muted">已設定拒絕規則 '+denied+' 項。放寬規則不會自動授權。</p></section>';
  }
  function change(k,v){
    const r=rows.find(r=>r.key===k);if(!r)return;
    if(scope==="game"&&!gameKeys.has(k)){sp.toast("此項目僅適用全域設定");return}
    const err=conflict(k,v);
    if(err){sp.dialog("設定衝突",`<p>${esc(err)}</p><div class="set3-actions">${button("取消","dismiss")}${["fullHz","keyHz"].includes(k)?button("採用安全值","fix",k):""}</div>`);return}
    if(k==="profile"){
      // Restrictive profiles never grant permissions or start tasks.
      const changes={profile:v,...(v==="standard"?{}:{mask:true,sync:false,cloud:false,updates:false,downloadUpdates:false,
        optionalCollection:false,backgroundLearn:false,backgroundAnalysis:false}),
        ...(v!=="standard"&&s.prefs.modelSource==="雲端"?{ai:false}:{}),...(v==="offline"?{offline:true,noSend:true}:{})};
      const keyNames={profile:"配置",mask:"遮罩",sync:"同步",cloud:"雲端傳輸",ai:"AI 選配",updates:"更新檢查",downloadUpdates:"更新下載",offline:"完全離線",noSend:"禁止對外傳輸",optionalCollection:"非必要收集",backgroundLearn:"遊玩時收集樣本",backgroundAnalysis:"背景分析"};
      sp.dialog("切換配置 · 差異預覽",`<p>配置 · ${esc(label(v))}</p><div>${Object.entries(changes).filter(([key,val])=>s.prefs[key]!==val).map(([key,val])=>`<p>${esc(keyNames[key])} · ${esc(label(s.prefs[key]))} → ${esc(label(val))}</p>`).join("")||"<p>沒有其他變更。</p>"}</div>
      <p class="muted">${v!=="standard"?"亦會關閉逐遊戲背景收集、雲端模型及自動同步途徑。":""}回到標準配置不會恢復敏感授權。</p>
      ${button("取消","dismiss")}${button("確認切換","profileConfirm",v)}`);
      return;
    }
    if((k==="offline"||k==="noSend")&&v){
      assign(k,v);["sync","cloud","updates","downloadUpdates"].forEach(x=>write(x,false));
      revokeGameCloud();revokeSyncRoutes();
      if(s.prefs.modelSource==="雲端")write("ai",false);
      return;
    }
    if(k==="optionalCollection"&&!v)stopOptional();
    if(k==="sync"&&!v)revokeSyncRoutes();
    if(k==="cloud"&&!v){if(s.prefs.modelSource==="雲端")write("ai",false);revokeGameCloud();}
    assign(k,v);
  }
  sp.undoPreference=()=>{
    const last=s.history.at(-1);
    if(!last){sp.toast("尚無可復原的變更");return}
    if(last.gameId&&last.gameId!==gameKey()){sp.toast("請先切換至此變更所屬遊戲");return}
    const entries=[];while(s.history.length&&(s.history.at(-1)===last||last.batch&&s.history.at(-1).batch===last.batch))entries.push(s.history.pop());
    const candidate={...s.prefs};entries.forEach(h=>{
      if(["cloud","sync","updates","downloadUpdates","ai","optionalCollection","backgroundLearn","backgroundAnalysis"].includes(h.key)&&h.before===true&&!s.prefs[h.key])return;
      if(h.key==="syncRoutes")return;
      candidate[h.key]=h.before;
    });
    if(!validFrequencies(candidate)||(candidate.offline||candidate.noSend)&&["sync","cloud","updates","downloadUpdates"].some(x=>candidate[x])||
      candidate.ai&&candidate.modelSource==="雲端"&&!candidate.cloud){
      entries.reverse().forEach(h=>s.history.push(h));sp.toast("目前限制不允許復原此設定");return;
    }
    let restrictedChange=false;
    entries.forEach(h=>{
      // Undoing a restriction must never silently regrant sensitive permissions.
      if(["cloud","sync","updates","downloadUpdates","ai","optionalCollection","backgroundLearn","backgroundAnalysis"].includes(h.key)&&h.before===true&&!s.prefs[h.key]){
        restrictedChange=true;return;
      }
      if(h.key==="syncRoutes"){restrictedChange=true;return}
      if(h.key==="gameAIConfigs"){
        const configs={...h.before};
        Object.keys(configs).forEach(id=>{
          if(configs[id].enabled&&configs[id].model==="雲端示例"&&!s.prefs.gameAIConfigs?.[id]?.enabled){
            configs[id]={...configs[id],enabled:false};restrictedChange=true;
          }
        });
        s.prefs[h.key]=configs;return;
      }
      s.prefs[h.key]=h.before;
    });
    if(!cloudConfigAllowed())invalidateCloudPermission();
    document.documentElement.style.setProperty("--set3-scale",Number(s.prefs.textScale||100)/100);
    sp.apply();sp.render();sp.toast(restrictedChange?"已復原配置；敏感授權須重新開啟":"已復原上一組變更");
  };
  sp.openSettingsGroup=g=>{
    if(!groups.some(x=>x[0]===g))return;
    group=g;search="";scope="global";modified=false;detail=rows.find(r=>r.group===g)?.key||detail;sp.go("settings");
  };
  const localeExamples={
    "en-US":["Game library","Choose a game to view its details.","Select example","Clear selection","No example selected","Example selected"],
    "en-GB":["Game library","Choose a game to view its details.","Select example","Clear selection","No example selected","Example selected"],
    "zh-HK":["遊戲庫","選擇遊戲以查看詳情。","選取示例","清除選取","尚未選取示例","已選取示例"],
    "zh-TW":["遊戲庫","選擇遊戲以查看詳細資料。","選取範例","清除選取","尚未選取範例","已選取範例"],
    "zh-CN":["游戏库","选择游戏以查看详情。","选择示例","清除选择","尚未选择示例","已选择示例"],
    "ja-JP":["ゲームライブラリ","ゲームを選択して詳細を表示します。","サンプルを選択","選択を解除","未選択","サンプルを選択済み"],
    "ko-KR":["게임 라이브러리","게임을 선택하여 상세 정보를 확인하세요.","예시 선택","선택 해제","선택된 예시 없음","예시 선택됨"]
  };
  let localeSelected=false;
  function localePanel(){
    const lang=Object.hasOwn(localeExamples,s.prefs.locale)?s.prefs.locale:"zh-HK", t=localeExamples[lang];
    return '<section class="set3-note"><h3>語言即時示例</h3><p class="muted">僅此區提供七語示例；整體設計稿維持繁體中文。</p>'+
      '<div lang="'+esc(lang)+'" style="line-height:1.6;overflow-wrap:anywhere"><h3>'+esc(t[0])+'</h3><p>'+esc(t[1])+'</p>'+
      button(t[localeSelected?3:2],"localeSelect")+'<p role="status">'+esc(t[localeSelected?5:4])+'</p></div></section>';
  }
  // The optional tools register separately and must never replace this stop hook.
  if(sp.supplements)sp.supplements.settingsGuard={
    entry:page=>!sp.supplements.options&&page==="settings"?'<section class="card set3-note"><h2>目前外觀摘要</h2><p>主題 · '+esc(label(s.prefs.theme))+
      ' · 文字 '+esc(s.prefs.textScale)+'% · 減少動態 '+esc(label(s.prefs.reduced))+'</p>'+
      button("復原上次設定","undo")+'</section>':"",
    halt:()=>{pendingPermission=null;presetPending=null;}
  };
  function field(r){
    const v=value(r), key=esc(r.key), focus=esc("pref-control-"+scope+"-"+r.key);
    let control;
    if(typeof r.initial==="boolean")control=`<button class="secondary set3-switch" role="switch" aria-label="${esc(r.name)}" aria-checked="${Boolean(v)}" data-pref-action="toggle" data-pref-key="${key}" data-focus="${focus}">${v?"開啟":"關閉"}</button>`;
    else if(typeof r.initial==="number")control=`<input class="set3-select" type="number" aria-label="${esc(r.name)}" min="${r.options[0]}" max="${r.options[1]}" step="${r.options[2]}" value="${esc(v)}" data-pref-value="${key}" data-focus="${focus}" style="width:88px">`;
    else control=`<select class="set3-select" aria-label="${esc(r.name)}" data-pref-value="${key}" data-focus="${focus}">${r.options.map(o=>`<option value="${esc(o)}" ${o===v?"selected":""}>${esc(label(o))}</option>`).join("")}</select>`;
    return `<div class="set3-field"><div>${button(r.name,"detail",r.key)}<div class="muted small">${esc(r.impact)}</div></div><div class="set3-controls">${control}${button(s.prefs.favorites.includes(r.key)?"取消收藏":"收藏","favorite",r.key)}</div></div>`;
  }
  sp.views.settings=()=>{
    let list=rows.filter(r=>(scope==="global"||gameKeys.has(r.key))&&(search?(r.group+" "+r.name).toLowerCase().includes(search.toLowerCase()):group==="常用項目"?s.prefs.favorites.includes(r.key):r.group===group)&&(!modified||JSON.stringify(value(r))!==JSON.stringify(sp.defaults[r.key])));
    if(list.length&&!list.some(r=>r.key===detail))detail=list[0].key;
    const r=rows.find(r=>r.key===detail)||list[0];
    return `<div class="eyebrow">偏好與個人化</div><h1>設定中心</h1><div class="set3-layout">
      <aside class="card set3-nav"><label>搜尋設定<input class="set3-input" data-pref-search value="${esc(search)}" placeholder="分類或名稱"></label>
      <label class="set3-group-select">設定分類<select class="set3-select" data-pref-group data-focus="pref-group-select">${["常用項目",...groups.map(g=>g[0])].map(g=>`<option value="${esc(g)}" ${group===g?"selected":""}>${esc(g)}</option>`).join("")}</select></label>
      ${["常用項目",...groups.map(g=>g[0])].map(g=>`<button aria-current="${group===g}" data-pref-action="group" data-pref-key="${esc(g)}" data-focus="pref-group-${esc(g)}">${esc(g)}</button>`).join("")}</aside>
      <section class="card set3-main"><div class="set3-actions">${button(scope==="global"?"全域設定":"遊戲覆寫","scope")}${button(modified?"顯示全部":"僅顯示已修改","modified")}</div>
      ${scope==="game"?`<p class="muted">${esc(s.game)} · 覆寫 ${override()?"已開啟":"已關閉"}</p>${button(override()?"停用覆寫":"啟用覆寫","override")}`:""}
      ${presetsPanel()}
      <h2>${esc(search?"搜尋結果":group)}</h2>${list.length?list.map(field).join(""):"<p class='muted'>沒有符合的設定。</p>"+button("清除篩選","clearFilters")}
      ${group==="關於 ShadowPlayer"?`<p>ShadowPlayer · PolyForm Noncommercial License · 網站內容 CC BY-NC-SA</p>${s.prefs.aboutInfo?"<p class='muted'>V3.3 設計審閱稿</p>":""}`:""}
      ${group==="一般"?`<div class="set3-note"><strong>啟動示例</strong><p>頁面 · ${esc(s.prefs.startPage)} · 記住視窗 ${label(s.prefs.rememberWindow)} · 系統匣 ${label(s.prefs.tray)} · 開機啟動 ${label(s.prefs.startup)}</p></div>`:""}
      ${group==="私隱與安全"||group==="網絡與同步"?permissionPanel():""}
      ${group==="AI 模型"&&!search?gameAIPanel():""}
      ${group==="語言與地區"&&!search?localePanel():""}
      ${group==="更新"?'<section class="set3-note"><h3>更新流程示例</h3><p class="muted">檢查及下載分開授權；安裝不會執行。</p>'+button("模擬檢查更新","checkUpdate")+button("模擬下載更新","downloadUpdate")+'</section>':""}
      ${group==="資料與儲存"?'<p><button class="secondary" data-go="data">開啟資料中心</button></p>':""}
      ${group==="資料與儲存"?encryptionPanel():""}
      <div class="set3-actions">${button("重設分類","resetGroup")}${button("重設全部","resetAll")}${button("復原上次變更","undo")}</div>
      <details><summary>變更歷史（${s.history.length}）</summary>${s.history.slice(-8).reverse().map(h=>`<div class="set3-history">${esc(h.key)} · ${esc(JSON.stringify(h.before))} → ${esc(JSON.stringify(h.after))}</div>`).join("")||"<p>尚無變更。</p>"}</details></section>
      <aside class="card set3-info"><div class="eyebrow">設定說明</div><h2>${esc(r.name)}</h2><p>${esc(r.impact)}</p>
      <div class="set3-note"><p>預設值 · ${esc(label(sp.defaults[r.key]))}</p><p class="muted">變更僅套用至本次設計預覽。</p></div>
      ${button("重設此項","reset",r.key)}<button class="secondary" data-go="data">前往資料中心</button></aside></div>`;
  };
  // Refresh only the result panels while search or the native category select has focus.
  function refreshSettingsPanels(){
    const layout=document.querySelector(".set3-layout");if(!layout)return;
    const template=document.createElement("template");template.innerHTML=sp.views.settings();
    for(const selector of [".set3-main",".set3-info"]){
      const current=layout.querySelector(selector), next=template.content.querySelector(selector);
      if(current&&next)current.replaceWith(next);
    }
    layout.querySelectorAll('[data-pref-action="group"]').forEach(b=>b.setAttribute("aria-current",String(b.dataset.prefKey===group)));
  }
  document.addEventListener("input",e=>{
    if(!e.target.hasAttribute("data-pref-search"))return;
    search=e.target.value;refreshSettingsPanels();
  });
  document.addEventListener("change",e=>{
    if(e.target.hasAttribute("data-pref-group")){
      group=e.target.value;search="";detail=rows.find(r=>r.group===group)?.key||detail;
      const input=document.querySelector("[data-pref-search]");if(input)input.value="";
      refreshSettingsPanels();return;
    }
    if(e.target.hasAttribute("data-pref-preset")){presetSlot=e.target.value;return}
    if(e.target.dataset.gameAi){
      const k=e.target.dataset.gameAi,c=aiConfig(gameKey());let v=e.target.value;
      if(k==="model"){
        if(!["本機示例 A","本機示例 B","雲端示例"].includes(v))return;
        if(v==="雲端示例"&&!cloudConfigAllowed()){sp.toast("雲端配置受私隱或權限限制");sp.render();return}
      }else if(["temperature","mix"].includes(k)){
        v=Number(v);if(!Number.isInteger(v)||v<0||v>100){sp.toast("請輸入 0 至 100 的整數");sp.render();return}
      }else return;
      transaction(()=>saveAIConfig({...c,[k]:v}));return;
    }
    if(e.target.dataset.policy){
      if(e.target.dataset.policy==="action")policyAction=e.target.value;
      else policyScope=e.target.value;
      sp.render();return;
    }
    const k=e.target.dataset.prefValue;if(!k)return;
    const r=rows.find(r=>r.key===k);let v=e.target.value;
    if(typeof r.initial==="number"){
      v=Number(v);const [min,max,step]=r.options;
      if(e.target.value===""||!Number.isInteger(v)||v<min||v>max||(v-min)%step){
        e.target.value=value(r);sp.toast("請輸入範圍內的整數");return;
      }
      // A change can fire between pointer down and click or during Tab navigation.
      // Commit numeric values without replacing the focused control or the next target.
      const err=conflict(k,v);
      if(err){
        e.target.value=value(r);
        sp.dialog("設定衝突",`<p>${esc(err)}</p><div class="set3-actions">${button("取消","dismiss")}${["fullHz","keyHz"].includes(k)?button("採用安全值","fix",k):""}</div>`);
        return;
      }
      detail=k;
      if(scope==="game"&&gameKeys.has(k)&&override()){
        const before=s.prefs.gamePrefs, all={...before}, g={...all[gameKey()]};
        const pair=["keyHz","fullHz"].includes(k)?{keyHz:g.values?.keyHz??s.prefs.keyHz,fullHz:g.values?.fullHz??s.prefs.fullHz}:{};
        g.values={...g.values,...pair,[k]:v};all[gameKey()]=g;
        s.history.push({key:"gamePrefs",before,after:all,gameId:gameKey(),batch:++batch});s.prefs.gamePrefs=all;
      }else if(scope==="global"&&!Object.is(s.prefs[k],v)){
        s.history.push({key:k,before:s.prefs[k],after:v,batch:++batch});s.prefs[k]=v;
      }
      sp.apply();return;
    }
    detail=k;transaction(()=>change(k,v));sp.render();
  });
  document.addEventListener("focusin",e=>{
    const b=e.target.closest("[data-pref-key],[data-pref-value]");
    const k=b?.dataset.prefKey||b?.dataset.prefValue;
    if(!k||!rows.some(r=>r.key===k)||k===detail||b.closest(".set3-info"))return;
    detail=k;
    const r=rows.find(x=>x.key===k), info=document.querySelector(".set3-info");
    if(info){
      info.querySelector("h2").textContent=r.name;
      info.querySelector("h2").nextElementSibling.textContent=r.impact;
      info.querySelector(".set3-note p").textContent="預設值 · "+label(sp.defaults[k]);
      const reset=info.querySelector('[data-pref-action="reset"]');if(reset)reset.dataset.prefKey=k;
    }
  });
  document.addEventListener("click",e=>{
    const b=e.target.closest("[data-pref-action]");if(!b)return;
    const a=b.dataset.prefAction,k=b.dataset.prefKey;
    transaction(()=>{
    if(a==="localeSelect"){localeSelected=!localeSelected;return}
    if(a==="encryptFormat"){
      const list=s.prefs.encryptedFormats;write("encryptedFormats",list.includes(k)?list.filter(x=>x!==k):[...list,k]);return;
    }
    if(a==="presetSave"||a==="presetReset"){
      if(scope==="game"&&!override()){sp.toast("請先啟用此遊戲覆寫");return}
      const all={...s.prefs.presetSlots}, key=presetScope(), slots={...all[key]};
      if(a==="presetSave")slots[presetSlot]=Object.fromEntries(presetFields().map(k=>[k,value(rows.find(r=>r.key===k))]));
      else delete slots[presetSlot];
      all[key]=slots;if(scope==="game")writeGame("presetSlots",all);else write("presetSlots",all);
      sp.toast(a==="presetSave"?"已保存此配置":"已重設此配置");return;
    }
    if(a==="presetPreview"){
      if(scope==="game"&&!override()){sp.toast("請先啟用此遊戲覆寫");return}
      const values=presetValues(presetSlot);presetPending={scope,id:gameKey(),values};
      const diff=Object.entries(values).filter(([k,v])=>value(rows.find(r=>r.key===k))!==v);
      sp.dialog("配置差異預覽",'<p>配置 '+esc(presetSlot)+' · '+(scope==="game"?esc(s.game):"全域")+'</p>'+
        (diff.map(([k,v])=>'<p>'+esc(rows.find(r=>r.key===k).name)+' · '+esc(label(value(rows.find(r=>r.key===k))))+' → '+esc(label(v))+'</p>').join("")||'<p>沒有差異。</p>')+
        button("取消","dismiss")+button("確認套用","presetConfirm"));return;
    }
    if(a==="presetConfirm"){
      const p=presetPending;presetPending=null;sp.close();
      if(!p||p.scope!==scope||p.id!==gameKey()||scope==="game"&&!override()||p.values.fullHz>p.values.keyHz){sp.toast("配置範圍已變更");return}
      frequencyPair(p.values.keyHz,p.values.fullHz);
      Object.entries(p.values).filter(([key])=>!["keyHz","fullHz"].includes(key)).forEach(([key,v])=>assign(key,v));
      sp.toast("配置已套用，可復原");return;
    }
    if(a==="permissionCancel"){pendingPermission=null;sp.close();return}
    if(a==="permissionAllow"){
      const p=pendingPermission;pendingPermission=null;sp.close();
      if(s.phase==="emergency") {sp.toast("緊急停止中，請解除後重新授權。");return}
      if(!p||p.game!==gameKey()||sp.permissionDecision(p.action)==="deny"){sp.toast("授權範圍已變更，請重新確認");return}
      p.complete();return;
    }
    if(a==="policyDeny"||a==="policyAsk"||a==="policyReset"){
      const rules={...s.prefs.permissionRules}, key=policyKey(policyScope,policyAction);
      if(a==="policyDeny")rules[key]="deny";
      else if(a==="policyAsk")delete rules[key];
      else {
        const actions=policyScope==="feature"?[policyAction]:Object.keys(permissionLabels);
        actions.forEach(action=>delete rules[policyKey(policyScope,action)]);
      }
      const perGame=policyScope==="game";
      (perGame?writeGame:write)("permissionRules",rules);
      if(a==="policyDeny"){
        if(pendingPermission?.action===policyAction)pendingPermission=null;
        if(policyAction==="cloud")revokeGameCloud(perGame?gameKey():null);
      }
      sp.toast("已更新模擬權限規則");return;
    }
    if(a==="checkUpdate"||a==="downloadUpdate"){
      const action=a==="checkUpdate"?"updates":"downloadUpdates";
      sp.requestPermission(action,()=>sp.toast(a==="checkUpdate"?"示例檢查完成 · 已是最新版本":"示例下載完成 · 未安裝"));return;
    }
    if(a==="gameAIToggle"){const c=aiConfig(gameKey());saveAIConfig({...c,enabled:!c.enabled});return}
    if(a==="gameAIReset"){
      const configs={...s.prefs.gameAIConfigs};delete configs[gameKey()];writeGame("gameAIConfigs",configs);sp.toast("已重設此遊戲 AI 配置");return;
    }
    if(a==="group"){group=k;search="";detail=rows.find(r=>r.group===k)?.key||detail}
    else if(a==="detail")detail=k;
    else if(a==="toggle"){detail=k;change(k,!value(rows.find(r=>r.key===k)))}
    else if(a==="favorite"){const f=s.prefs.favorites;write("favorites",f.includes(k)?f.filter(x=>x!==k):[...f,k])}
    else if(a==="clearFilters"){search="";modified=false}
    else if(a==="scope"){
      scope=scope==="global"?"game":"global";
      if(scope==="game"&&!rows.some(r=>r.group===group&&gameKeys.has(r.key))){group="畫面擷取";detail="captureMode";search=""}
    }
    else if(a==="modified")modified=!modified;
    else if(a==="override"){const all={...s.prefs.gamePrefs};all[gameKey()]={...all[gameKey()],enabled:!override()};writeGame("gamePrefs",all)}
    else if(a==="reset"){
      if(k==="profile"){change(k,sp.defaults[k]);return}
      if(["keyHz","fullHz"].includes(k)&&conflict(k,sp.defaults[k])){
        frequencyPair(sp.defaults.keyHz,sp.defaults.fullHz);sp.toast("已成對重設擷取頻率");
      }
      else if(!conflict(k,sp.defaults[k]))assign(k,sp.defaults[k]);
      else sp.toast("目前限制不允許重設為此預設值");
    }
    else if(a==="resetGroup"||a==="resetAll"){sp.dialog("確認重設",`<p>重設${a==="resetAll"?"全部":"目前分類"}的預覽偏好。</p>${button("取消","dismiss")}${button("確認重設",a==="resetAll"?"confirmAll":"confirmGroup")}`);return}
    else if(a==="confirmAll"||a==="confirmGroup"){
      const targetGroup=search?rows.find(r=>r.key===detail)?.group:group;
      const targets=rows.filter(r=>(a==="confirmAll"||r.group===targetGroup)&&(scope==="global"||gameKeys.has(r.key)));
      if(targets.some(r=>r.key==="keyHz")&&targets.some(r=>r.key==="fullHz"))frequencyPair(sp.defaults.keyHz,sp.defaults.fullHz);
      targets.filter(r=>!["keyHz","fullHz"].includes(r.key)).forEach(r=>{
        if((s.prefs.offline||s.prefs.noSend)&&["offline","noSend","profile"].includes(r.key))return;
        if(!conflict(r.key,sp.defaults[r.key]))assign(r.key,sp.defaults[r.key]);
      });sp.close();
    }
    else if(a==="undo"){
      if(scope==="game"&&s.history.length&&!s.history.at(-1).gameId){sp.toast("此變更屬於全域，請切換至全域設定復原");return}
      sp.undoPreference();
    }
    else if(a==="profileConfirm"){
      if(!["standard","privacy","offline"].includes(k)){sp.close();return}
      write("profile",k);
      if(k!=="standard"){
        write("mask",true);["sync","cloud","updates","downloadUpdates"].forEach(x=>write(x,false));
        revokeGameCloud();revokeSyncRoutes();write("optionalCollection",false);stopOptional();
        if(s.prefs.modelSource==="雲端")write("ai",false);
        if(k==="offline"){write("offline",true);write("noSend",true)}
      }
      sp.close();sp.toast("配置已切換，敏感授權維持關閉");
    }
    else if(a==="fix"){
      if(k==="fullHz")assign(k,value(rows.find(r=>r.key==="keyHz")));
      if(k==="keyHz")assign(k,value(rows.find(r=>r.key==="fullHz")));
      sp.close()
    }
    else if(a==="dismiss"){sp.close();return}
    else return;
    });sp.render();
    if(a==="group"){
      document.querySelector('.set3-nav [aria-current="true"]')?.scrollIntoView({block:"nearest",inline:"nearest"});
    }
  });
})();
