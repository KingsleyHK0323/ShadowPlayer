// OpenAI-Codex_Website03
// OpenAI-Codex_main_preview_qa. Respect stop, lock and revocation across the examples.
// Offline examples. All values are fictional and remain in this page's memory.
(() => {
  "use strict";
  const sp=window.SP, s=sp.state;
  const modes=["自動","視窗","螢幕","區域","多區域"];
  const voices=["關閉","按住說話","喚醒詞","持續辨識"];
  const devices=["鍵盤","滑鼠","遊戲控制器","觸控螢幕","觸控板","手寫筆","方向盤","油門","煞車","離合器","排檔桿","飛行搖桿","油門桿","方向舵踏板","街機搖桿"];
  const models=[
    {id:"compact",name:"輕量示例",reason:"資源需求較低，適合先驗證流程。"},
    {id:"vision",name:"視覺示例",reason:"示例著重畫面辨識，資源需求較高。"},
    {id:"remote",name:"雲端示例",reason:"可示意遠端推論，須獨立授權及限額。"}
  ];
  const roleNames=["畫面辨識","任務建議"];
  const featureNames=["失焦或最小化續行","指定 GPU 分工","溫度監控與過熱暫停","多遊戲視窗監控","背景獨立訓練","FPS／CPU／GPU 影響分析"];
  const permissionNames=["畫面","鍵盤","雲端"];
  const defaultRules=()=>({畫面:"詢問",鍵盤:"拒絕",雲端:"拒絕"});
  const defaultRoles=()=>[
    {model:"vision",temperature:30,mix:50,result:"尚未模擬"},
    {model:"compact",temperature:60,mix:50,result:"尚未模擬"}
  ];
  let privacyPage=0, monitorPage=0, aiPage=0, controlMode="觀察", lastKey="", captureRegion="中央";
  let features=featureNames.map(()=>false), featureResult="尚未檢查", assistConfirmed=false, turn="玩家";
  let roles=defaultRoles(), budgetEnabled=false, scenarioOffline=false, disconnected=false, fallbackModel="compact";
  let demoRules=defaultRules(), demoGrant=null, grantChoice="畫面", pendingRules=null, grantIntent=null, permissionNotice="尚未操作";
  let locked=false, epoch=0, activeContext="", region="中央", masked=false;
  let voiceOutcome="成功", voiceResult="尚未測試", voiceActive=false, voiceArmed=false;
  let controlNotice="尚未模擬事件", selectedModel="compact", budget=10, spent=0;
  let modelResult="尚未評估", activity=[], inventory=new Set(), scope="遊戲";
  const esc=sp.esc;
  const context=()=>JSON.stringify([sp.gameKey(),sp.sourceKey?.()||""]);
  function syncContext() {
    const next=context();
    if(next!==activeContext) {
      epoch++;activeContext=next;voiceActive=false;voiceArmed=false;voiceResult="尚未測試";
      controlNotice="目標已變更，請重新確認";masked=false;modelResult="尚未評估";
      activity=[];scope="遊戲";demoGrant=null;pendingRules=null;grantIntent=null;permissionNotice="尚未操作";demoRules=defaultRules();roles=defaultRoles();controlMode="觀察";lastKey="";captureRegion="中央";assistConfirmed=false;turn="玩家";features=featureNames.map(()=>false);featureResult="尚未檢查";
    }
  }
  function halt() {
    epoch++;voiceActive=false;voiceArmed=false;voiceResult="已停止，需手動重新測試";
    controlNotice="已停止，解除後不會自動恢復";masked=false;modelResult="已停止";
    activity=[];activeContext="";demoGrant=null;pendingRules=null;grantIntent=null;permissionNotice="尚未操作";demoRules=defaultRules();roles=defaultRoles();controlMode="觀察";lastKey="";captureRegion="中央";assistConfirmed=false;turn="玩家";features=featureNames.map(()=>false);featureResult="尚未檢查";
  }
  function log(text) {activity.unshift(text);activity=activity.slice(0,8);}
  function button(action,label,selected=false,disabled=false,pressed=null) {
    return '<button class="'+(selected?"primary":"secondary")+'" data-safety="'+action+'" data-focus="safety-'+action+'"'+
      (disabled?' disabled':'')+(pressed===null?'':' aria-pressed='+String(pressed))+'>'+esc(label)+'</button>';
  }
  function actions(html) {return '<div class="actions">'+html+'</div>';}
  function choices(prefix,values,current) {
    return actions(values.map((v,i)=>button(prefix+"-"+i,v,v===current,false,v===current)).join(""));
  }
  function section(title,body) {
    return '<section class="card stack"><h3>'+esc(title)+'</h3>'+body+'</section>';
  }
  function notice(text) {return '<p role="status" class="muted">'+esc(text)+'</p>';}
  function permissionStatus() {
    const levels={"全域":"global","遊戲":"game","功能":"feature","擴充":"extension"};
    const level=levels[scope], action="cloud";
    const id=level==="game"?sp.gameKey():level==="feature"?action:level==="extension"?"model-preview":"all";
    const rule=level?s.prefs.permissionRules?.[JSON.stringify([level,id,action])]:null;
    return scope+"規則 · "+(scope==="單次"?"不保存，須個別確認":rule==="deny"?"拒絕":"繼承／每次詢問")+
      "；雲端有效限制 · "+(sp.permissionDecision?.("cloud")==="deny"?"禁止":"每次詢問");
  }
  function regionArt() {
    const x={"左側":12,"中央":82,"右側":152}[region];
    return '<svg viewBox="0 0 240 100" width="240" height="100" aria-hidden="true">'+
      '<rect x="1" y="1" width="238" height="98" rx="5" fill="#56728c"/>'+
      '<path d="M8 78L62 31 112 66 161 26 232 78V92H8Z" fill="#86a894"/>'+
      '<rect x="'+x+'" y="22" width="64" height="54" rx="3" fill="'+(masked?"#17212b":"none")+
      '" stroke="#fff" stroke-width="2" stroke-dasharray="5 3"/></svg>';
  }
  function entry(page) {
    const items={
      settings:["私隱與安全示例","模擬鎖定、遮罩、權限及活動清除。"],
      monitor:["擷取與控制安全示例","檢視範圍、裝置未驗狀態及玩家接管。"],
      ai:["模型與語音安全示例","獨立體驗選配模型、限額備援及語音結果。"]
    };
    if(!items[page])return "";
    return '<section class="card stack"><h2>'+items[page][0]+'</h2><p class="muted">'+items[page][1]+
      '</p>'+actions(button("open-"+page,"開啟互動示例"))+'</section>';
  }
  function show(page) {
    syncContext();
    if(page==="settings")return privacy();
    if(page==="monitor")return monitor();
    if(page==="ai")return ai();
  }
  function pageNav(prefix,labels,current) {
    return '<div class="actions" aria-label="示例分頁">'+labels.map((label,i)=>
      button(prefix+"-"+i,label,i===current,false,i===current)).join("")+'</div>';
  }
  function privacy() {
    const p=s.prefs;
    let body="";
    if(privacyPage===0) body=
      section("自願 App 鎖",'<p>鎖定預覽操作後仍可緊急停止。此示例不設密碼，不提供系統安全保護。</p>'+
        actions(button("lock-confirm","檢視鎖定確認")))+
      section("私隱狀態",'<p>完全離線 · '+(p.offline?"開啟":"關閉")+'；禁止外傳 · '+(p.noSend?"開啟":"關閉")+
        '。示例不傳送資料。</p>'+actions('<button class="secondary" data-safety="privacy-page-1" data-focus="privacy-page-1">檢視權限</button>'));
    if(privacyPage===1) body=
      section("權限範圍",'<p>拒絕規則優先。全域、遊戲、功能及擴充範圍可於既有設定調整，單次授權不會永久保存。</p>'+
        choices("scope",["全域","遊戲","功能","擴充","單次"],scope)+notice(permissionStatus())+
        actions('<button class="secondary" data-safety="open-permissions">前往既有權限設定</button>'))+
      section("匯入與重設示例",'<p>只比較虛構規則，不讀取檔案或變更真實權限。匯入與重設會清除本示例的單次許可。</p>'+
        actions(button("import-strict","預覽較嚴格配置")+button("import-extra","預覽新增權限配置")+
          button("permission-reset","預覽重設"))+
        notice("示例規則 · "+Object.entries(demoRules).map(([k,v])=>k+" "+v).join("、"))+
        choices("grant-choice",permissionNames,grantChoice)+notice(demoGrant?"本次示例許可 · "+demoGrant.name:"沒有單次示例許可")+notice(permissionNotice)+
        actions(button("grant-review","檢視新增權限")+button("grant-use","使用一次示例許可",false,!demoGrant)));
    if(privacyPage===2) body=
      section("手動遮罩",'<p>自動遮罩偏好 · '+(p.mask?"開啟":"關閉")+'。以下只顯示虛構範圍。</p>'+
        regionArt()+choices("region",["中央","左側","右側"],region)+
        notice(masked?"已遮罩 · "+region:"尚未套用手動遮罩")+
        actions(button("mask-toggle",masked?"移除示例遮罩":"套用示例遮罩")))+
      section("活動", (activity.length?'<ul>'+activity.map(x=>'<li>'+esc(x)+'</li>').join("")+'</ul>':notice("活動清單為空"))+
        actions(button("clear-confirm","清除示例活動",false,!activity.length)));
    sp.dialog("私隱與安全示例",'<div class="stack">'+pageNav("privacy-page",["鎖定","權限","遮罩與活動"],privacyPage)+body+'</div>');
  }
  function captureMode() {return sp.getGamePref?.("captureMode")||s.prefs.captureMode||"視窗";}
  function captureArt() {
    const positions={"左側":20,"中央":84,"右側":148}, x=positions[captureRegion], mode=captureMode();
    const areas=mode==="螢幕"?'<rect x="3" y="3" width="234" height="94"/>':
      mode==="多區域"?'<rect x="20" y="24" width="54" height="48"/><rect x="148" y="24" width="54" height="48"/>':
      mode==="區域"?'<rect x="'+x+'" y="24" width="70" height="48"/>':
      '<rect x="28" y="15" width="184" height="70"/>';
    const label=mode==="自動"?"自動選擇示例視窗":mode==="視窗"?"單一示例視窗":
      mode==="螢幕"?"完整示例畫面":mode==="區域"?"單一示例區域":"兩個示例區域";
    return '<svg viewBox="0 0 240 100" width="240" height="100" aria-hidden="true">'+
      '<rect x="1" y="1" width="238" height="98" rx="5" fill="#56728c"/>'+
      '<path d="M8 78L62 31 112 66 161 26 232 78V92H8Z" fill="#86a894"/>'+
      '<g fill="#17212b" fill-opacity=".45" stroke="#fff" stroke-width="2">'+areas+'</g></svg>'+
      '<p class="muted">'+esc(label)+'</p>';
  }
  function keyBase(key) {
    return controlMode!=="觀察"&&s.phase==="running"&&s.authorized&&sp.validResult?.()&&
      s.scope.includes("鍵盤操作")&&!(captureRegion==="左側"&&key==="右")&&!(captureRegion==="右側"&&key==="左");
  }
  function keyAllowed(key) {
    return keyBase(key)&&(controlMode!=="輔助"||assistConfirmed)&&(controlMode!=="協作"||turn==="示例");
  }
  function monitor() {
    if(lastKey&&!keyBase(lastKey))lastKey="";
    const paused=sp.getGamePref?.("inputPause")??s.prefs.inputPause;
    let body="";
    if(monitorPage===0) body=
      section("擷取範圍",'<p>有效偏好 · '+esc(captureMode())+'。圖像為虛構示例。</p>'+
        choices("capture",modes,captureMode())+captureArt()+
        '<p>限制區域 · '+esc(captureRegion)+'</p>'+choices("capture-region",["中央","左側","右側"],captureRegion))+
      section("控制與按鍵",'<p>此處只示範模式，模式選擇不授予控制權。</p>'+choices("control-mode",["觀察","輔助","協作","自主"],controlMode)+
        '<p>按鍵高亮只在來源、範圍及控制權確認後顯示。</p>'+
        actions(["上","左","下","右"].map((k,i)=>button("key-demo-"+i,k,lastKey===k,!keyAllowed(k),lastKey===k)).join(""))+
        (controlMode==="輔助"?actions(button("assist-confirm",assistConfirmed?"建議已確認":"確認一次示例建議",false,assistConfirmed||!keyBase("上"))):"")+
        (controlMode==="協作"?actions(button("turn-toggle","示例交接 · 目前 "+turn,false,!keyBase("上"))):"")+
        notice(lastKey?"虛構按鍵高亮 · "+lastKey:"未高亮任何按鍵"));
    if(monitorPage===1) body=section("玩家操作與控制",'<p>玩家輸入暫停偏好 · '+(paused?"開啟":"關閉")+
      '。下列事件只模擬狀態，不讀取裝置。</p>'+
      actions(button("input-toggle",paused?"關閉玩家輸入暫停":"開啟玩家輸入暫停"))+
      notice(controlNotice)+actions(button("event-input","模擬玩家輸入")+button("event-focus","模擬失焦")+
        button("event-target","模擬目標變更")+button("event-timeout","模擬未回應"))+
      actions(button("event-focus-verified","模擬失焦且目標可辨識"))+
      actions(button("event-review","檢查恢復條件")));
    if(monitorPage===2) body=
      section("六項獨立選項",'<p>以下為獨立情境開關，預設關閉。開啟不會授權或啟動工作。</p>'+
        featureNames.map((name,i)=>'<p>'+esc(name)+' · '+(features[i]?"開啟":"關閉")+'</p>'+
          actions(button("feature-"+i,features[i]?"關閉":"開啟",false,false,features[i]))).join("")+
        actions(button("feature-check","檢查情境"))+notice(featureResult))+
      section("效能配置",'<p>共用配置 · '+esc(s.prefs.perfProfile||"平衡")+'；自適應 · '+(s.prefs.adaptive?"開啟":"關閉")+
        '。配置包含節能、平衡、高效能及自訂。多視窗不增加同一遊戲的控制權。</p>'+
        actions(button("open-performance","前往既有效能設定")));
    if(monitorPage===3) body=section("輸入裝置相容性",'<p>每類均未經實體測試。斷線暫停相依操作，重連後須重新確認。</p>'+
      '<ul>'+devices.map(d=>'<li>'+esc(d)+' · 未實測</li>').join("")+'</ul>');
    sp.dialog("擷取與控制安全示例",'<div class="stack">'+
      pageNav("monitor-page",["擷取","控制","效能","裝置"],monitorPage)+body+'</div>');
  }
  function ai() {
    const stopped=s.phase==="emergency";
    const v=s.prefs.voice?(s.prefs.voiceMode||"按住說話"):"關閉";
    const trigger=v==="按住說話"?(voiceArmed?"放開並辨識":"按下示例說話"):
      v==="喚醒詞"?(voiceArmed?"模擬喚醒":"啟用喚醒示例"):
      (voiceArmed?"模擬辨識一段":"開始持續示例");
    const backup=s.prefs.fallback?"本機":"無";
    const model=models.find(m=>m.id===selectedModel)||models[0];
    let body="";
    if(aiPage===0) body=
      section("模型選配",'<p>核心功能可獨立使用。共用偏好 · '+(s.prefs.ai?"已啟用":"未啟用")+
        '；來源 · '+esc(s.prefs.modelSource||"本機")+'。</p>'+
        choices("model",models.map(m=>m.name),model.name)+
        '<p>推薦理由 · '+esc(model.reason)+'</p><p>示例套件 · '+(inventory.has(model.id)?"已取得":"未取得")+'</p>'+
        actions(button("model-acquire","模擬下載",false,stopped||model.id==="remote"||inventory.has(model.id)||networkBlocked())+
          button("model-remove","移除示例套件",false,!inventory.has(model.id)))+
        actions(button("model-rank","比較同條件排行")+button("model-eval","模擬模型評估",false,stopped))+notice(modelResult));
    if(aiPage===1) body=
      section("兩模型分工",'<p>虛構角色配置只用於本頁示例，核心學習可獨立運作。</p>'+
        roles.map((r,i)=>section(roleNames[i],'<p>模型 · '+esc(models.find(m=>m.id===r.model).name)+'</p>'+
          choices("role-model-"+i,models.map(m=>m.name),models.find(m=>m.id===r.model).name)+
          '<p>推理參數 · 溫度 '+r.temperature+'／100，混合 '+r.mix+'／100</p>'+
          actions(button("role-temp-"+i,"調整溫度")+button("role-mix-"+i,"調整混合")+
            button("role-run-"+i,"模擬此角色"))+notice(r.result))).join(""))+
      section("逐遊戲設定",'<p>既有設定可獨立覆寫此遊戲的模型與參數。</p>'+
        actions(button("roles-reset","重設示例分工")+button("open-ai-settings","前往既有 AI 設定")));
    if(aiPage===2) body=
      section("雲端限制與備援",'<p>三項限制各自設定。示例不連線、不計費。</p>'+
        actions(button("backup-toggle","自動備援 · "+(s.prefs.fallback?"開":"關"),false,false,Boolean(s.prefs.fallback))+
          button("budget-toggle","預算停止 · "+(budgetEnabled?"開":"關"),false,false,budgetEnabled)+
          button("offline-toggle","示例完全離線 · "+(scenarioOffline?"開":"關"),false,false,scenarioOffline))+
        notice("共用離線 · "+(s.prefs.offline?"開":"關")+"；禁止外傳 · "+(s.prefs.noSend?"開":"關")+
          "；連線情境 · "+(disconnected?"已斷線":"可用示例"))+
        '<p>虛構用量 · '+spent+' 點；預算上限 · '+budget+' 點；備援 · '+esc(backup)+'。</p>'+
        choices("fallback-model",models.slice(0,2).map(m=>m.name),models.find(m=>m.id===fallbackModel).name)+actions(button("budget-low","上限 2 點")+button("budget-standard","上限 10 點")+
          button("connection-toggle",disconnected?"模擬重連":"模擬斷線")+
          button("cloud-test","模擬雲端請求"))+
        '<p>每次示例 2 點。超支時停止新請求，僅可使用已取得的本機備援。</p>'+notice(modelResult));
    if(aiPage===3) body=section("語音方式",'<p>目前偏好 · '+esc(v)+'。不會存取麥克風。</p>'+choices("voice",voices,v)+
      '<p>模擬辨識結果</p>'+choices("outcome",["成功","未知","無麥克風"],voiceOutcome)+
      notice(voiceResult)+actions(button("voice-test",trigger,false,v==="關閉")+
        button("voice-stop","停止語音示例"))+
      (voiceActive&&v!=="關閉"?actions(button("voice-pause","模擬暫停指令")+
        button("voice-takeover","模擬接管指令")+button("voice-emergency","模擬急停指令")):""));
    sp.dialog("模型與語音安全示例",'<div class="stack">'+
      pageNav("ai-page",["模型","分工","限制","語音"],aiPage)+body+'</div>');
  }
  function lockView() {
    sp.dialog("App 已鎖定",'<div class="stack"><p>預覽操作已鎖定。緊急停止仍可使用。</p>'+
      '<p class="muted">'+(s.phase==="emergency"?"緊急停止仍生效。解除 App 鎖不會解除急停。":
        "擷取與控制已停止。解除鎖定後須重新確認目標及權限。")+'</p>'+
      actions(button("unlock","手動解除鎖定"))+'</div>');
    const closeButton=document.querySelector('#dialog [data-sp="close"]');
    if(closeButton) {closeButton.hidden=true;closeButton.disabled=true;}
    document.querySelector('#dialogBody [data-safety="unlock"]')?.focus();
  }
  function unlockView() {
    const closeButton=document.querySelector('#dialog [data-sp="close"]');
    if(closeButton) {closeButton.hidden=false;closeButton.disabled=false;}
  }
  // Use the shared controller to stop capture, release input and cancel in-flight work.
  // Never turn an emergency state into a normal stopped state.
  function stopForSafety() {
    if(s.phase==="taken")sp.control("emergency");
    else if(s.phase!=="emergency") {
      sp.control("stop");
      // An unconfirmed source can still carry a deferred project load.
      sp.revokeSourceOnEmergency?.();
    }
    else halt();
    sp.render();
  }
  function eventControl(kind) {
    if(kind==="focus-verified") {
      if(features[0]&&s.phase==="running"&&s.authorized&&sp.validResult?.()) {
        controlNotice="失焦續行情境已確認，未新增控制權";return;
      }
      kind="focus";
    }
    if(kind==="input") {
      if(!sp.getGamePref?.("inputPause")) {controlNotice="玩家輸入暫停未啟用，請先調整設定";return;}
      if(s.phase!=="running"||!sp.isSourceReady?.()) {controlNotice="目前沒有已確認的執行中控制，未觸發接管";return;}
      if(sp.control("takeover")) {
        epoch++;assistConfirmed=false;turn="玩家";lastKey="";demoGrant=null;grantIntent=null;
        voiceActive=false;voiceArmed=false;voiceResult="玩家已接管，需手動重新測試";
        controlNotice="已模擬玩家接管；不會自動交還控制";
      }
    } else {
      stopForSafety();syncContext();
      voiceActive=false;voiceArmed=false;voiceResult="已停止，需手動重新測試";epoch++;
      controlNotice=({focus:"已模擬失焦",target:"已模擬目標變更",timeout:"已模擬未回應"})[kind]+
        "；請重新確認目標及權限，不會自動恢復";
    }
  }
  function networkBlocked() {
    return Boolean(s.prefs.offline||s.prefs.noSend||scenarioOffline||disconnected);
  }
  sp.revokeCloudExample=()=>{
    epoch++;
    if(demoGrant?.name==="雲端"||grantIntent?.name==="雲端") {
      demoGrant=null;grantIntent=null;permissionNotice="雲端許可已撤銷，請重新檢閱";
    }
  };
  function demoAllowed(name) {
    if(locked||s.phase==="emergency"||!sp.isSourceReady?.())return false;
    if(name==="畫面")return s.scope.includes("遊戲畫面");
    if(name==="鍵盤")return Boolean(s.authorized&&sp.validResult?.()&&s.scope.includes("鍵盤操作"));
    return name==="雲端"&&!networkBlocked()&&s.prefs.cloud&&sp.permissionDecision?.("cloud")==="ask";
  }
  function previewRules(kind) {
    const next=kind==="strict"?{畫面:"詢問",鍵盤:"拒絕",雲端:"拒絕"}:
      kind==="extra"?{畫面:"詢問",鍵盤:"詢問",雲端:"詢問"}:defaultRules();
    pendingRules={rules:next,key:context(),kind};
    const diff=permissionNames.filter(k=>demoRules[k]!==next[k]).map(k=>
      '<li>'+esc(k)+' · '+esc(demoRules[k])+' → '+esc(next[k])+'</li>').join("");
    sp.dialog("權限差異預覽",'<div class="stack"><p>僅套用虛構規則。新增詢問項目仍須逐次核准。</p>'+
      (diff?'<ul>'+diff+'</ul>':notice("規則沒有差異"))+
      actions(button("rules-apply","確認套用")+button("rules-cancel","取消"))+'</div>');
  }
  function cloudResult(text,roleIndex) {
    if(roleIndex===null)modelResult=text;
    else if(roles[roleIndex])roles[roleIndex].result=text;
    ai();
  }
  function runCloud(roleIndex=null) {
    const p=s.prefs, token=epoch, key=context();
    const signature=roleIndex===null?"":JSON.stringify(roles[roleIndex]);
    const same=()=>token===epoch&&key===context()&&
      (roleIndex===null||signature===JSON.stringify(roles[roleIndex]));
    const fallback=()=>p.fallback&&inventory.has(fallbackModel);
    const fallbackResult=reason=>cloudResult(reason+(fallback()?"；已模擬指定本機備援":"；沒有可用的已選備援"),roleIndex);
    if(locked||s.phase==="emergency"||!sp.isSourceReady?.()) {
      cloudResult("目標未確認或已急停，未提出請求",roleIndex);return;
    }
    if(networkBlocked()){fallbackResult("離線、禁止外傳或模擬斷線，未提出請求");return;}
    if(budgetEnabled&&spent+2>budget){fallbackResult("超出預算，未提出新請求");return;}
    const allowed=()=>!locked&&s.phase!=="emergency"&&sp.isSourceReady?.()&&
      !networkBlocked()&&p.cloud&&sp.permissionDecision?.("cloud")==="ask"&&(!budgetEnabled||spent+2<=budget);
    if(!allowed()){cloudResult("雲端未授權或私隱限制阻止請求",roleIndex);return;}
    sp.requestPermission("cloud",()=>{
      if(!same()||!allowed())return;
      spent+=2;log("完成雲端請求示例");cloudResult("單次雲端示例成功，未傳送資料",roleIndex);
    });
  }
  function handleScenario(a) {
    let m;
    if((m=/^(privacy|monitor|ai)-page-(\d)$/.exec(a))) {
      const i=Number(m[2]), kind=m[1];
      if(kind==="privacy"&&i<3){privacyPage=i;privacy();}
      else if(kind==="monitor"&&i<4){monitorPage=i;monitor();}
      else if(kind==="ai"&&i<4){aiPage=i;ai();}
      return true;
    }
    if(a==="open-permissions"){sp.openSettingsGroup?.("私隱與安全");return true;}
    if(a==="open-performance"){sp.openSettingsGroup?.("硬件與效能");return true;}
    if(a==="open-ai-settings"){sp.openSettingsGroup?.("AI 模型");return true;}
    if(a==="import-strict"||a==="import-extra"||a==="permission-reset") {
      previewRules(a==="import-strict"?"strict":a==="import-extra"?"extra":"reset");return true;
    }
    if(a==="rules-cancel"){pendingRules=null;privacy();return true;}
    if(a==="rules-apply") {
      if(pendingRules&&pendingRules.key===context()&&!locked) {
        demoRules={...pendingRules.rules};demoGrant=null;grantIntent=null;epoch++;
        permissionNotice="已套用示例規則，所有單次許可已清除";
      }
      pendingRules=null;privacy();return true;
    }
    if((m=/^grant-choice-(\d)$/.exec(a))) {
      grantChoice=permissionNames[Number(m[1])]||"畫面";demoGrant=null;grantIntent=null;
      permissionNotice="已切換示例權限";privacy();return true;
    }
    if(a==="grant-review") {
      if(demoRules[grantChoice]!=="詢問"||!demoAllowed(grantChoice)) {
        permissionNotice="目前規則、來源或權限阻止此示例";privacy();return true;
      }
      grantIntent={name:grantChoice,key:context()};
      sp.dialog("確認單次示例許可",'<div class="stack"><p>僅允許本次虛構操作 · '+esc(grantChoice)+'。不會授予實際權限。</p>'+
        actions(button("grant-confirm","只允許本次")+button("grant-cancel","取消"))+'</div>');
      return true;
    }
    if(a==="grant-cancel"){grantIntent=null;privacy();return true;}
    if(a==="grant-confirm") {
      if(grantIntent&&grantIntent.key===context()&&demoRules[grantIntent.name]==="詢問"&&demoAllowed(grantIntent.name)) {
        demoGrant={...grantIntent};permissionNotice="已核准一次示例許可";
      } else {demoGrant=null;permissionNotice="條件已變更，未核准";}
      grantIntent=null;privacy();return true;
    }
    if(a==="grant-use") {
      const g=demoGrant;demoGrant=null;
      permissionNotice=g&&g.key===context()&&demoRules[g.name]==="詢問"&&demoAllowed(g.name)?
        "已使用並撤銷單次示例許可":"許可已失效，未執行";
      privacy();return true;
    }
    if((m=/^capture-(\d)$/.exec(a))) {
      const mode=modes[Number(m[1])];
      if(mode){sp.setGamePref?.("captureMode",mode);lastKey="";}monitor();return true;
    }
    if((m=/^capture-region-(\d)$/.exec(a))) {
      captureRegion=["中央","左側","右側"][Number(m[1])]||"中央";lastKey="";monitor();return true;
    }
    if((m=/^control-mode-(\d)$/.exec(a))) {
      controlMode=["觀察","輔助","協作","自主"][Number(m[1])]||"觀察";lastKey="";assistConfirmed=false;turn="玩家";monitor();return true;
    }
    if((m=/^key-demo-(\d)$/.exec(a))) {
      const k=["上","左","下","右"][Number(m[1])];
      const focused=document.activeElement?.dataset.safety===a;
      lastKey=k&&keyAllowed(k)?k:"";if(lastKey&&controlMode==="輔助")assistConfirmed=false;
      monitor();if(focused&&controlMode==="輔助")document.querySelector('#dialogBody [data-safety="assist-confirm"]:not(:disabled)')?.focus();
      return true;
    }
    if(a==="assist-confirm"){
      const focused=document.activeElement?.dataset.safety==="assist-confirm";
      if(controlMode==="輔助"&&keyBase("上"))assistConfirmed=true;
      monitor();if(focused)document.querySelector('#dialogBody [data-safety="key-demo-0"]:not(:disabled)')?.focus();
      return true;
    }
    if(a==="turn-toggle"){if(keyBase("上"))turn=turn==="玩家"?"示例":"玩家";lastKey="";monitor();return true;}
    if((m=/^feature-(\d)$/.exec(a))) {
      const i=Number(m[1]);if(i<features.length)features[i]=!features[i];
      featureResult="示例開關已更新，未啟動任何工作";monitor();return true;
    }
    if(a==="feature-check") {
      featureResult=[
        features[0]&&sp.isSourceReady?.()&&s.authorized?"失焦續行仍須核對目標與權限":"失焦時暫停",
        features[1]?"指定 GPU 須另驗相容性":"GPU 自動分配",
        features[2]?"溫度不可取得，無法判定過熱":"溫度監控關閉",
        features[3]?"多視窗可觀察，同一遊戲仍僅一個控制權":"多視窗監控關閉",
        features[4]?"背景訓練只使用既有資料，不新增擷取":"背景獨立訓練關閉",
        features[5]?"影響分析須有同場基準，尚未量測":"影響分析關閉"
      ].join("。")+"。";
      monitor();return true;
    }
    if((m=/^role-model-(\d)-(\d)$/.exec(a))) {
      const r=roles[Number(m[1])], model=models[Number(m[2])];
      if(r&&model){r.model=model.id;r.result="配置已變更，需重新模擬";epoch++;}
      ai();return true;
    }
    if((m=/^role-(temp|mix|run)-(\d)$/.exec(a))) {
      const i=Number(m[2]),r=roles[i];if(!r)return true;
      if(m[1]==="run") {
        if(r.model==="remote")runCloud(i);
        else {
          r.result=s.phase==="emergency"?"急停中，未模擬":inventory.has(r.model)?
            "本機角色示例完成，未執行模型":"請先於模型分頁模擬取得套件";
          ai();
        }
      } else {
        const k=m[1]==="temp"?"temperature":"mix";
        r[k]=r[k]>=100?0:Math.min(100,r[k]+25);r.result="參數已變更，需重新模擬";epoch++;ai();
      }
      return true;
    }
    if((m=/^fallback-model-(\d)$/.exec(a))) {
      fallbackModel=models[Number(m[1])]?.id==="vision"?"vision":"compact";epoch++;ai();return true;
    }
    if(a==="roles-reset"){roles=defaultRoles();epoch++;ai();return true;}
    if(a==="backup-toggle"){sp.set("fallback",!s.prefs.fallback);epoch++;ai();return true;}
    if(a==="budget-toggle"||a==="offline-toggle"||a==="connection-toggle") {
      if(a==="budget-toggle")budgetEnabled=!budgetEnabled;
      if(a==="offline-toggle")scenarioOffline=!scenarioOffline;
      if(a==="connection-toggle")disconnected=!disconnected;
      epoch++;demoGrant=null;grantIntent=null;modelResult="限制已變更，請手動重新模擬";
      ai();return true;
    }
    return false;
  }
  document.addEventListener("click",e=>{
    const target=e.target instanceof Element?e.target:null;
    const b=target?.closest("[data-safety]");
    const emergency=target?.closest('[data-sp="emergency"]');
    if(locked&&!emergency&&(!b||b.dataset.safety!=="unlock")) {
      e.preventDefault();e.stopImmediatePropagation();lockView();return;
    }
    if(!b)return;
    e.preventDefault();e.stopImmediatePropagation();syncContext();
    const a=b.dataset.safety;
    if(handleScenario(a))return;
    if(a.startsWith("open-")) {show(a.slice(5));return;}
    if(a==="lock-confirm") {
      sp.dialog("確認自願鎖定",'<div class="stack"><p>鎖定會停止擷取及控制、撤銷授權並清除測試結果與範圍。鎖定後仍可緊急停止。</p>'+
        actions(button("lock","確認鎖定")+button("open-settings","取消"))+'</div>');return;
    }
    if(a==="lock") {stopForSafety();locked=true;lockView();return;}
    if(a==="unlock") {
      locked=false;unlockView();sp.close();
      sp.toast(s.phase==="emergency"?"已解除 App 鎖，緊急停止仍生效":"已解除鎖定，任務不會自動恢復");return;
    }
    if(a.startsWith("scope-")) {scope=["全域","遊戲","功能","擴充","單次"][Number(a.slice(6))]||"遊戲";privacy();return;}
    if(a.startsWith("region-")) {region=["中央","左側","右側"][Number(a.slice(7))]||"中央";masked=false;privacy();return;}
    if(a==="mask-toggle") {masked=!masked;log(masked?"套用手動遮罩示例":"移除手動遮罩示例");privacy();return;}
    if(a==="monitor-region") {region=({"中央":"左側","左側":"右側","右側":"中央"})[region];masked=false;monitor();return;}
    if(a==="input-toggle") {
      sp.setGamePref?.("inputPause",!sp.getGamePref?.("inputPause"));monitor();return;
    }
    if(a==="clear-confirm") {
      sp.dialog("確認清除活動",'<div class="stack"><p>只清除本頁的示例活動。</p>'+
        actions(button("clear","確認清除")+button("open-settings","取消"))+'</div>');return;
    }
    if(a==="clear") {activity=[];privacy();return;}
    if(a.startsWith("event-")) {
      if(a==="event-review") {
        controlNotice=sp.isSourceReady?.()&&s.authorized&&sp.validResult?.()&&s.phase!=="emergency"?
          "條件已確認，仍須手動恢復":"目標、結果或控制權未確認，請重新完成授權";
      } else eventControl(a.slice(6));
      monitor();
      // The stop controller closes the old dialog. Return keyboard focus to the event.
      if(document.activeElement===document.getElementById("dialogTitle"))
        document.querySelector('#dialogBody [data-safety="'+a+'"]')?.focus();
      return;
    }
    if(a.startsWith("voice-")&&/^voice-\d+$/.test(a)) {
      const v=voices[Number(a.slice(6))];if(!v)return;
      voiceActive=false;voiceArmed=false;voiceResult="偏好已變更，需手動測試";
      if(v==="關閉")sp.set("voice",false);
      else {sp.set("voiceMode",v);sp.set("voice",true);}
      ai();return;
    }
    if(a.startsWith("outcome-")) {
      voiceOutcome=["成功","未知","無麥克風"][Number(a.slice(8))]||"未知";
      voiceActive=false;voiceResult="結果條件已變更，請重新辨識";ai();return;
    }
    if(a==="voice-test") {
      if(!s.prefs.voice||s.phase==="emergency") {voiceResult="語音已關閉或已急停";ai();return;}
      if(!voiceArmed) {
        voiceArmed=true;voiceActive=false;
        voiceResult="示例已準備，請觸發下一步；未使用麥克風";ai();return;
      }
      if(s.prefs.voiceMode!=="持續辨識")voiceArmed=false;
      voiceActive=voiceOutcome==="成功";voiceResult=voiceActive?"示例辨識成功，沒有使用麥克風":
        voiceOutcome==="未知"?"無法辨識，未執行任何操作":"無麥克風示例，未執行任何操作";
      ai();return;
    }
    if(a==="voice-stop") {voiceActive=false;voiceArmed=false;voiceResult="已停止語音示例";ai();return;}
    if(["voice-pause","voice-takeover","voice-emergency"].includes(a)) {
      if(!voiceActive||!s.prefs.voice||s.phase==="emergency") {voiceResult="語音未啟用或已急停";ai();return;}
      const action=a==="voice-pause"?"pause":a==="voice-takeover"?"takeover":"emergency";
      if(action!=="emergency"&&(!sp.isSourceReady?.()||!s.authorized||!sp.validResult?.())) {
        voiceResult="目標或控制權未確認，未執行指令";ai();return;
      }
      voiceActive=false;voiceArmed=false;epoch++;
      const applied=sp.control(action);
      if(applied&&action==="emergency")return;
      voiceResult=applied?"示例指令已處理；恢復須手動確認":"目前狀態不允許此指令";ai();return;
    }
    if(a.startsWith("model-")&&/^model-\d+$/.test(a)) {
      selectedModel=models[Number(a.slice(6))]?.id||"compact";modelResult="尚未評估";ai();return;
    }
    const m=models.find(x=>x.id===selectedModel);
    if(s.phase==="emergency"&&(a==="model-acquire"||a==="model-eval")) {
      modelResult="急停中，未下載或評估模型";ai();return;
    }
    if(a==="model-acquire") {
      if(m&&m.id!=="remote"&&!networkBlocked()) {inventory.add(m.id);log("取得本機示例套件");modelResult="模擬下載完成，沒有寫入檔案";}
      else modelResult="離線或來源限制，無法取得示例套件";
      ai();return;
    }
    if(a==="model-remove") {inventory.delete(selectedModel);modelResult="已移除示例套件";ai();return;}
    if(a==="model-rank") {modelResult="相同虛構任務及資源條件下，輕量示例優先；視覺示例次之。無實測分數。";ai();return;}
    if(a==="model-eval") {
      modelResult=selectedModel==="remote"?"請使用獨立授權的雲端示例":
        inventory.has(selectedModel)?"本機示例評估完成，沒有執行模型":"請先模擬取得本機套件";
      ai();return;
    }

    if(a==="budget-low"||a==="budget-standard") {budget=a==="budget-low"?2:10;epoch++;ai();return;}
    if(a==="cloud-test")runCloud();
  },true);
  // A locked example cannot be dismissed with Escape. Emergency remains available.
  document.addEventListener("keydown",e=>{
    if(!locked)return;
    const t=e.target instanceof Element?e.target:null;
    if(e.key==="Tab"||t?.closest('[data-safety="unlock"],[data-sp="emergency"]')&&
      (e.key==="Enter"||e.key===" "))return;
    if(sp.isEmergencyShortcut?.(e))return;
    e.preventDefault();e.stopImmediatePropagation();
  },true);
  document.getElementById("dialog")?.addEventListener("cancel",e=>{
    if(locked)e.preventDefault();
  });
  // The shell may close the dialog after an emergency. Keep the voluntary lock visible.
  document.addEventListener("click",()=>{
    if(locked&&!document.getElementById("dialog")?.open)lockView();
  });
  document.addEventListener("keydown",()=>{
    if(locked&&!document.getElementById("dialog")?.open)lockView();
  });
  sp.supplements.safety={entry,halt};
})();
