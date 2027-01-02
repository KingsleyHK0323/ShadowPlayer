/* OpenAI-Codex_Website01
 * In-memory component and automation examples for the design preview.
 */
(() => {
  "use strict";

  const sp = window.SP;
  const s = sp.state;
  const esc = sp.esc;
  const contexts = new Map();
  // Installation metadata is shared; user data remains scoped to each instance and source.
  const installations = {installed:{channel:"Stable",kind:"installed",version:"基準版",previous:null,closed:false}};
  let activeInstance = "installed";
  let activePanel = "";

  // Every instance receives independent settings and example records.
  function instance(metadata) {
    const data = {
      limit: "不限速", parallel: "2", jobs: [
        {name:"元件套件", progress:0, resume:true, status:"待處理"},
        {name:"模型套件", progress:0, resume:false, status:"待處理"},
        {name:"主程式套件", progress:0, resume:true, status:"待處理"},
        {name:"選配元件套件", progress:0, resume:true, status:"待處理"}
      ],
      modules: {automation:false, widgets:false, developer:false},
      parts: {runtime:true, model:true}, catalogue:{filter:"全部", search:"全部工具", saved:[]}, flowHistory:[],
      extensions: {
        sample: {version:"基準版", enabled:false, grants:[], installed:true},
        community: {version:"基準版", enabled:false, grants:[], installed:false},
        verified: {version:"基準版", enabled:false, grants:[], installed:false},
        local: {version:"基準版", enabled:false, grants:[], installed:false}
      },
      automation: {trigger:"手動", condition:"來源已確認", step:0, running:false,
        enabled:false, conflict:"略過", retry:"0", editor:"表單", revision:1,
        template:"空白流程", report:"尚無報告", triggerCount:0, retries:0, queued:0, conditionResult:"成立"},
      widgetMode:"簡易", widgetPlace:"首頁", widgetDraft:"進度", widgetSaved:"進度", widgetSavedPlace:"首頁", widgetLayouts:{"首頁":"進度"}, developerMode:false, devCase:"相容套件", devReport:"尚未檢查"
    };
    for(const key of ["channel","kind","version","previous","closed"]) {
      Object.defineProperty(data,key,{get:()=>metadata[key],set:value=>{metadata[key]=value;}});
    }
    return data;
  }

  // Fictional reservations are isolated from the task workspace and real devices.
  function resourceLab() {
    return {capacity:"2", queue:[], draft:null, slots:{
      A:{mode:"共用鍵鼠", held:null}, B:{mode:"獨立控制器", held:null}
    }};
  }
  function context() {
    const key = JSON.stringify([sp.gameKey(), sp.sourceKey?.() || null]);
    if (!contexts.has(key)) contexts.set(key, {
      active:activeInstance, offline:false, safe:false, proposedChannel:null, versionMode:"replace", verification:"通過",
      resources:resourceLab(), instances: {}
    });
    const c=contexts.get(key);
    for(const [id,metadata] of Object.entries(installations)) {
      if(!c.instances[id]) c.instances[id]=instance(metadata);
    }
    c.active=activeInstance;
    return c;
  }
  const current = () => {
    const c = context();
    return c.instances[c.active];
  };
  const offline = () => context().offline || Boolean(s.prefs.offline || s.prefs.noSend);
  const blocked = () => ["emergency","taken"].includes(s.phase);
  const sourceReady = () => Boolean(sp.isSourceReady?.() && sp.sourceKey?.());
  const channels = ["Stable","Beta","Snapshot","Developer"];
  const panels = {install:"安裝與版本", downloads:"下載管理", extensions:"Extension Centre · 擴充功能中心",
    widgets:"Widget Studio · 小工具設計工作室", developer:"Developer Centre · 開發者中心",
    automation:"Automation Centre · 自動化中心"};

  function button(label, action, kind = "secondary", disabled = false) {
    return '<button type="button" class="'+kind+'" data-opt="'+esc(action)+
      '" data-focus="opt-'+esc(action)+'"'+(disabled?' disabled':'')+'>'+esc(label)+'</button>';
  }
  function select(label, field, values, value, disabled = false) {
    return '<label class="stack">'+esc(label)+'<select data-opt-field="'+esc(field)+
      '" data-focus="opt-field-'+esc(field)+'"'+(disabled?' disabled':'')+'>'+
      values.map(v=>'<option value="'+esc(v)+'"'+(v===value?' selected':'')+'>'+esc(v)+'</option>').join("")+
      '</select></label>';
  }
  function actions(...items) {return '<div class="actions">'+items.join("")+'</div>';}
  function note(text) {return '<p class="muted">'+esc(text)+'</p>';}
  function section(title, body) {
    return '<div class="card stack"><strong>'+esc(title)+'</strong>'+body+'</div>';
  }
  function status(text) {return '<p role="status">'+esc(text)+'</p>';}
  function widgetPreview(kind) {
    const previews = {
      "文字":'<p>示例任務 · 已準備</p>',
      "進度":'<label>示例進度 <progress max="100" value="65">65%</progress> 65%</label>',
      "圖表":'<p>示例趨勢 · 低 2 / 中 5 / 高 3</p><meter min="0" max="10" value="5">5</meter>',
      "容器":'<div class="stack"><span>示例容器</span><span>文字與進度元件</span></div>'
    };
    return '<div class="card stack" aria-label="小工具示例預覽">'+(previews[kind]||"")+'</div>';
  }
  function resourceAllowed(mode) {
    return sourceReady() && !blocked() && s.scope.includes("遊戲畫面") &&
      (mode!=="共用鍵鼠" || (s.scope.includes("鍵盤操作")&&s.scope.includes("滑鼠視角")));
  }
  function resourceReason(lab,id) {
    const slot=lab.slots[id], holders=Object.values(lab.slots).filter(x=>x.held);
    if(!resourceAllowed(slot.mode)) return "請先確認來源及對應操作範圍";
    if(slot.held) return "已保留示例資源";
    if(holders.length>=Number(lab.capacity)) return "已達示例容量上限";
    if(slot.mode==="共用鍵鼠"&&holders.some(x=>x.held==="共用鍵鼠")) return "共用鍵鼠使用中";
    const pos=lab.queue.indexOf(id);
    if(pos>0 || (pos<0&&lab.queue.length)) return "等待前一項重新確認";
    return "";
  }
  function resourcePanel() {
    const lab=context().resources;
    let body=note("任務頁內建的資源示例，無須安裝自動化中心。只使用虛構資源，不操作鍵鼠、控制器或硬件。");
    body+=section("示例容量與佇列",select("同時保留上限","resource-capacity",["1","2"],lab.capacity,blocked())+
      status("已保留 · "+Object.values(lab.slots).filter(x=>x.held).length+" / "+lab.capacity)+
      status("等待順序 · "+(lab.queue.join(" → ")||"無"))+
      note("A、B 代表不同的虛構遊戲目標。共用鍵鼠互斥，獨立控制器各自隔離。釋放後須再次確認。"));
    for(const id of ["A","B"]) {
      const slot=lab.slots[id], reason=resourceReason(lab,id);
      body+=section("實例 "+id,status(slot.held?"已保留 · "+slot.held:
        lab.queue.includes(id)?"等待重新確認 · "+reason:reason||"可申請")+
        select("資源類型","resource-mode-"+id,["共用鍵鼠","獨立控制器"],slot.mode,blocked()||Boolean(slot.held)||lab.queue.includes(id))+
        note(slot.mode==="獨立控制器"?"獨立控制器 "+id+" 僅屬此示例實例。":"鍵盤與滑鼠作為一組共用資源。")+
        actions(button(lab.queue.includes(id)?"重新確認":"申請示例資源","resource-request-"+id,"primary",blocked()||Boolean(slot.held)||!resourceAllowed(slot.mode)),
          button(slot.held?"釋放":"取消排隊","resource-release-"+id,"secondary",!slot.held&&!lab.queue.includes(id))));
    }
    if(!resourceAllowed("共用鍵鼠")) body+=note("共用鍵鼠示例需先在學習中心確認遊戲畫面、鍵盤操作及滑鼠視角範圍。")+'<button type="button" class="secondary" data-go="learn">檢視操作範圍</button>';
    body+=actions(button("撤銷全部示例資源","resource-clear"),button("緊急停止","emergency"),
      '<button type="button" class="secondary" data-sp="close">關閉</button>');
    sp.dialog("任務資源分配示例",'<div class="stack">'+body+'</div>');
  }
  function clearResources(c) {
    const lab=c.resources;
    lab.queue=[];lab.draft=null;
    Object.values(lab.slots).forEach(x=>{x.held=null;});
  }
  function open(panel) {
    activePanel = panel;
    if(panel==="resources") {resourcePanel();return;}
    const c = context(), i = current();
    let body = note("設計示例 · 所有版本、容量、權限與操作均為虛構。各實例及遊戲來源分開保存於本次記憶體。");
    if (blocked()) body += status("目前已急停或由玩家接管。請先手動解除或交還控制。");
    if (panel === "install") {
      body += section("實例與位置",
        select("目前實例","instance",Object.keys(c.instances),c.active)+
        note("同一電腦只保留一個正式安裝版。免安裝版可有多份，設定及學習資料預設各自獨立。")+
        status(i.closed?"此實例已關閉":"此實例已開啟")+
        note(i.kind==="installed"?"啟動位置 · 系統應用程式位置。資料位置 · 目前使用者的應用程式資料位置。":
          "啟動位置 · 此份免安裝程式資料夾。資料位置 · 此份免安裝版的專用資料位置。")+
        note("以上為位置示意。實際封裝與路徑尚待核定；切換前關閉目前實例。")+
        status((i.kind==="installed"?"正式安裝版":"免安裝版")+" · "+c.active+"　渠道 · "+i.channel+"　版本 · "+i.version)+
        actions(button("新增免安裝示例","portable","primary",blocked()||Object.keys(c.instances).length>=3),
          button(i.closed?"重新開啟示例":"模擬關閉實例",i.closed?"reopen-instance":"close-instance","secondary",blocked())));
      body += section("渠道與回退",
        select("選擇渠道","channel",channels,c.proposedChannel||i.channel,blocked()||i.closed)+
        note("切換渠道須手動確認。安裝版只替換原版本，復原副本不能另行啟動。")+
        actions(button("預覽版本替換","plan-version","primary",blocked()||i.closed),
          button("回退至上一版本","rollback","secondary",blocked()||i.closed||!i.previous),
          button("離線更新示例","offline-update","secondary",blocked()||i.closed),
          button("修復示例","repair-main","secondary",blocked()||i.closed)));
      body += section("獨立元件",
        note("主程式版本不會隨獨立元件更新而替換。共用執行環境由模型元件使用。")+
        [["runtime","共用執行環境","120 MB"],["model","模型元件","480 MB"]].map(([key,name,size])=>
          '<div class="stack"><strong>'+esc(name)+'</strong>'+status(size+" · "+(i.parts[key]?"已安裝":"未安裝")+
            " · "+(key==="runtime"?"共用依賴":"依賴執行環境"))+
          actions(button(i.parts[key]?"更新":"安裝","part-update-"+key,"secondary",blocked()||i.closed),
            button("修復／重裝","part-repair-"+key,"secondary",blocked()||i.closed||!i.parts[key]),
            button("移除","part-remove-"+key,"secondary",blocked()||i.closed||!i.parts[key]))+'</div>').join(""));
    } else if (panel === "downloads") {
      body += section("下載條件",
        select("網絡狀態","network",["依全域設定","模擬離線"],c.offline?"模擬離線":"依全域設定")+
        select("限速","limit",["不限速","低","中","高"],i.limit)+
        select("並行數量","parallel",["1","2","3"],i.parallel)+
        status(offline()?"網絡下載已禁止。":"網絡下載僅作模擬。"));
      i.jobs.forEach((j,n)=>{
        body += section(j.name, status(j.status+" · "+j.progress+"%")+
          note(j.resume?"此示例支援續傳。":"此示例不支援續傳，重新開始會清除進度。")+
          actions(button("開始／續傳","job-start-"+n,"primary",blocked()||offline()||j.status==="完成"),
            button("前進一步","job-step-"+n,"secondary",blocked()||offline()||j.status!=="進行中"),
            button("取消","job-cancel-"+n,"secondary",j.status!=="進行中")));
      });
    } else if (panel === "automation") {
      body += section("獨立元件",status(i.modules.automation?"已安裝 · 示例":"未安裝 · 任務管理器仍可使用")+
        actions(button(i.modules.automation?"移除中心":"安裝中心","module-automation","secondary",blocked())));
      if (i.modules.automation) {
        const a=i.automation;
        body += section("流程設定",
          select("範本","template",["空白流程","每日檢查","任務完成通知","來源核對","模型檢查","資源整理","回放整理","評估提醒","元件巡查"],a.template,blocked()||a.running)+
          select("示例觸發","trigger",["手動","定時","任務完成"],a.trigger,blocked()||a.running)+
          select("條件","condition",["來源已確認","任務已完成"],a.condition,blocked()||a.running)+
          select("模擬條件結果","conditionResult",["成立","不成立"],a.conditionResult,blocked()||a.running)+
          select("重複衝突","conflict",["略過","排隊","合併"],a.conflict,blocked()||a.running)+
          select("有限重試","retry",["0","1","2"],a.retry,blocked()||a.running)+
          select("編輯方式","editor",["表單","節點"],a.editor)+
          note("流程 · 檢查條件 → 示範步驟 → 產生示例報告。兩種編輯方式共用同一設定。新流程預設停用。")+
          status("版本 "+a.revision+" · "+(a.enabled?"已啟用示例":"已停用")+" · "+(a.running?"步驟 "+a.step+" / 3":"未執行"))+
          status("執行報告 · "+a.report)+
          note("流程 · 條件 → 示例處理 → 報告。表單與節點共用設定。")+
          actions(button("儲存示例版本","save-flow","secondary",blocked()||a.running),
            button("復原上一版本","restore-flow","secondary",blocked()||a.running||!i.flowHistory.length),
            button(a.enabled?"停用流程":"確認啟用示例","enable-flow","secondary",blocked()||!sourceReady()||context().safe),
            button("模擬觸發","start-flow","primary",blocked()||!sourceReady()||!a.enabled||a.running||context().safe||(offline()&&a.trigger!=="手動")),
            button("下一步","step-flow","secondary",!a.running||blocked()||!sourceReady()),
            button("重複觸發","duplicate-flow","secondary",!a.running||blocked()),
            button("模擬步驟失敗","fail-flow","secondary",!a.running||blocked()),
            button("停止示例","stop-flow","secondary",!a.running)));
        body += note("定時只由手動模擬觸發。錯過排程預設略過。停止、接管或來源變更後不會自啟。");
      }
    } else if (panel === "extensions") {
      body += section("目錄與安全模式",
        status(c.safe?"安全模式示例已開啟":"一般模式示例")+
        note("此處為虛構目錄。官網正式目錄的發布、版本及相容性須另行核對。")+
        actions(button("檢視正式目錄狀態","catalogue-status"))+
        select("來源篩選","filter",["全部","官方","已驗證","社群","本機","收藏"],i.catalogue.filter)+
        select("目錄查找","search",["全部工具","示例工具","本機工具"],i.catalogue.search)+
        actions(button(c.safe?"離開安全模式":"進入安全模式","safe-mode","secondary",blocked())));
      [["sample","官方示例工具","官方"],["verified","已驗證示例工具","已驗證"],["community","社群示例工具","社群"],["local","本機工具","本機"]].forEach(([id,name,origin])=>{
        const x=i.extensions[id];
        if((!["全部","收藏"].includes(i.catalogue.filter)&&i.catalogue.filter!==origin)||
          (i.catalogue.filter==="收藏"&&!i.catalogue.saved.includes(id))||
          (i.catalogue.search==="本機工具"&&id!=="local")||
          (i.catalogue.search==="示例工具"&&id==="local")) return;
        body += section(name,status((x.installed?"已安裝":"未安裝")+" · "+x.version+" · "+(x.enabled?"已啟用":"已停用"))+
          note("來源 · "+origin+" · 作者、授權與相容性均為示例。"+(id==="verified"?"驗證範圍：基準版介面。":"")+" 權限分開授予，禁止讀取金鑰。版本增加權限時須重新確認。")+
          actions(button(i.catalogue.saved.includes(id)?"取消收藏":"收藏","favorite-"+id))+
          actions(button(x.installed?"管理權限":"安裝示例","ext-"+id,"secondary",blocked()||c.safe),
            button("檢查更新","update-"+id,"secondary",blocked()||!x.installed||offline()||c.safe||x.version==="候選版"),
            button("修復","repair-"+id,"secondary",blocked()||!x.installed),
            button("回退","rollback-ext-"+id,"secondary",blocked()||!x.installed||!x.previous),
            button("移除","remove-"+id,"secondary",blocked()||!x.installed)));
      });
    } else if (panel === "permission") {
      const id=activeExtension, x=i.extensions[id];
      body += section("獨立權限 · "+id,
        status("已授權 · "+(x.grants.join("、")||"無"))+
        note("每次確認只授予所選項目。撤銷後不會自行恢復。")+
        actions(...["私人資料","網絡","遊戲控制"].map((p,n)=>button("確認 "+p,"grant-"+n,"secondary",x.grants.includes(p)||blocked()||context().safe||(n===1&&offline())||(n===2&&(!sourceReady()||!s.authorized)))))+
        actions(button("撤銷全部","revoke","secondary"),button(x.enabled?"停用":"啟用示例","toggle-ext","primary",blocked()||context().safe||(x.version==="候選版"&&!x.grants.includes("網絡"))))+
        note("啟用只改變示例狀態，不執行擴充。"));
    } else if (panel === "update") {
      const x=i.extensions[activeExtension];
      body += section("版本及權限差異",note("候選版新增網絡權限。確認更新不會自動授予權限，更新後保持停用。")+
        status(x.version+" → 候選版")+
        actions(button("確認版本替換","confirm-update","primary",blocked()||offline()||c.safe),
          button("取消","extensions","secondary")));
    } else if (panel === "remove") {
      body += section("移除範圍",note("僅移除示例程式。設定及自建資料保留，共用依賴不移除。")+
        actions(button("確認移除","confirm-remove","primary",blocked()),button("取消","extensions")));
    } else if (panel === "version") {
      body += section("確認版本操作",status(i.channel+" · "+i.version+" → "+
        (c.versionMode==="rollback"?(i.previous?.channel||"")+" · "+(i.previous?.version||""):
          (c.proposedChannel||i.channel)+" · 候選版"))+
        note("先核對相容性並關閉相關示例。保留一份不能啟動的回退資料。")+
        select("模擬驗證結果","verification",["通過","相容性不符","套件損壞"],c.verification)+
        actions(button("確認版本操作","confirm-version","primary",blocked()),button("取消","cancel-version")));
    } else if (panel === "widgets") {
      body += section("設計工具",
        status(i.modules.widgets?"設計器已安裝":"設計器未安裝 · 已完成小工具仍可使用")+
        actions(button(i.modules.widgets?"移除設計器":"安裝設計器示例","module-widgets","secondary",blocked())));
      body += section("已完成小工具",
        status(Object.entries(i.widgetLayouts).map(([place,kind])=>place+" · "+kind).join("／")||"沒有已儲存的佈局")+
        widgetPreview(i.widgetSaved)+
        note("移除設計器後仍可查看已完成的小工具。各顯示位置互不刪除。"));
      if(i.modules.widgets) body += section("小工具示例",
        select("模式","widgetMode",["簡易","視覺化","開發者"],i.widgetMode,blocked())+
        select("顯示位置","widgetPlace",["首頁","遊戲詳情","監控","精簡視窗","Overlay","回放工作室","自動化中心","桌面"],i.widgetPlace,blocked())+
        select("內容","widgetDraft",["文字","進度","圖表","容器"],i.widgetDraft,blocked())+
        status(i.widgetDraft+" · "+i.widgetPlace+" · 預覽")+
        widgetPreview(i.widgetDraft)+
        actions(button("儲存示例佈局","save-widget","primary",blocked()),button("移除此位置佈局","remove-widget","secondary",blocked()),button("還原小工具示例","reset-widget","secondary",blocked())));
    } else if (panel === "developer") {
      body += section("開發工具",
        status(i.modules.developer?"開發者中心已安裝":"開發者中心未安裝")+
        actions(button(i.modules.developer?"移除開發者中心":"安裝開發者中心示例","module-developer","secondary",blocked())));
      if(i.modules.developer) body += section("沙盒示例",
        status(i.developerMode?"開發者模式開啟":"開發者模式關閉")+
        note("封裝檢查使用固定的示例欄位。檢查結果不代表實際可發佈。")+
        select("封裝情境","devCase",["相容套件","權限增加","版本不相容"],i.devCase,blocked()||!i.developerMode)+
        status(i.devReport)+
        actions(button(i.developerMode?"關閉模式":"確認開啟模式","dev-mode","secondary",blocked()),
          button("檢查封裝示例","dev-review","primary",blocked()||!i.developerMode||c.safe))+
        note("僅顯示固定的版本、授權、權限及相容性欄位。無程式執行、上傳或提交。"));
    }
    if (["permission","update","remove"].includes(panel)) {
      body += actions(button("返回擴充中心","extensions"));
    }
    body += actions(button("緊急停止","emergency","secondary"),'<button type="button" class="secondary" data-sp="close">關閉</button>');
    sp.dialog(panels[panel]||({permission:"擴充權限",update:"更新預覽",remove:"移除預覽",version:"版本替換預覽"}[panel])||"示例",'<div class="stack">'+body+'</div>');
  }
  let activeExtension = "sample";
  function stopInstance(i) {
      if(i.automation.running) i.automation.report="已停止，需手動重新啟用";
      i.automation.running=false; i.automation.enabled=false; i.automation.step=0; i.automation.queued=0;
      Object.values(i.extensions).forEach(x=>{x.enabled=false; x.grants=[];});
      i.developerMode=false;
      i.jobs.forEach(j=>{if(j.status==="進行中") j.status="已暫停";});
  }
  function stopContext(c) {clearResources(c);Object.values(c.instances).forEach(stopInstance);}
  function halt() {contexts.forEach(stopContext);}
  function entry(page) {
    // Rendering also observes takeover and global offline changes.
    if(blocked()) halt();
    else if(offline()) {
      const i=current();
      i.jobs.forEach(j=>{if(j.status==="進行中") j.status="已暫停";});
      Object.values(i.extensions).forEach(x=>{
        if(x.grants.includes("網絡")) {
          x.grants=x.grants.filter(p=>p!=="網絡");
          if(x.version==="候選版") x.enabled=false;
        }
      });
      if(i.automation.trigger!=="手動"&&i.automation.running) {
        i.automation.running=false;i.automation.enabled=false;i.automation.report="離線已停止";
      }
    }
    if(page!=="components" && page!=="tasks") return "";
    const list=page==="tasks"?["resources","automation"]:["install","downloads","automation","extensions","widgets","developer"];
    return '<div class="card stack"><strong>選配與管理示例</strong>'+
      note("各工具按需使用。操作僅變更本次虛構狀態。")+
      actions(...list.map(p=>button(p==="resources"?"資源分配示例":panels[p],"open-"+p)))+'</div>';
  }

  function handle(action) {
    const c=context(), i=current(), a=i.automation;
    if(action.startsWith("open-")) {open(i.closed&&!["open-install","open-resources"].includes(action)?"install":action.slice(5));return;}
    if(action==="emergency") {halt();sp.control("emergency");return;}
    if(action==="catalogue-status") {
      sp.dialog("正式目錄狀態",'<div class="stack">'+status("設計示例尚未發布")+
        note("此預覽不連線至正式目錄。未核對發布物與相容性前，不提供真實安裝或下載入口。")+
        actions(button("返回擴充中心","extensions"))+'</div>');return;
    }
    if(action==="resource-clear") {clearResources(c);resourcePanel();return;}
    if(action==="resource-cancel") {c.resources.draft=null;resourcePanel();return;}
    if(action==="resource-confirm") {
      const lab=c.resources, d=lab.draft;
      if(!d||!lab.slots[d.id]||lab.slots[d.id].mode!==d.mode||!resourceAllowed(d.mode)) {
        lab.draft=null;sp.toast("來源或權限已變更，請重新確認。");return;
      }
      if(resourceReason(lab,d.id)) {lab.draft=null;resourcePanel();return;}
      lab.slots[d.id].held=d.mode;
      lab.queue=lab.queue.filter(id=>id!==d.id);lab.draft=null;resourcePanel();return;
    }
    const resourceAction=action.match(/^resource-(request|release)-([AB])$/);
    if(resourceAction) {
      const lab=c.resources, id=resourceAction[2], slot=lab.slots[id];
      if(resourceAction[1]==="release") {
        slot.held=null;lab.queue=lab.queue.filter(x=>x!==id);lab.draft=null;resourcePanel();return;
      }
      if(!resourceAllowed(slot.mode)||slot.held) return;
      if(resourceReason(lab,id)) {
        if(!lab.queue.includes(id)) lab.queue.push(id);
        lab.draft=null;resourcePanel();return;
      }
      lab.draft={id,mode:slot.mode};
      sp.dialog("確認示例資源",'<div class="stack">'+note("僅保留虛構資源 · 實例 "+id+" · "+slot.mode)+
        note("確認不會操作真實裝置。取消不會授權。")+
        actions(button("確認本次保留","resource-confirm","primary"),button("取消","resource-cancel"))+'</div>');return;
    }
    if(action==="cancel-version") {c.proposedChannel=null;c.versionMode="replace";open("install");return;}
    if(action==="cancel-part") {c.partDraft=null;open("install");return;}
    if(Object.prototype.hasOwnProperty.call(panels,action)) {open(i.closed&&action!=="install"?"install":action);return;}
    if(blocked()) {sp.toast("已急停或接管，請先手動處理。");return;}
    if(i.closed&&action!=="reopen-instance") {sp.toast("實例已關閉，請先重新開啟。");return;}
    if(action==="portable") {
      if(Object.keys(c.instances).length>=3) return;
      const id=c.instances.portable1?"portable2":"portable1";
      clearResources(c);stopInstance(i);i.closed=true;
      installations[id]={channel:"Beta",kind:"portable",version:"基準版",previous:null,closed:false};
      c.instances[id]=instance(installations[id]); c.active=activeInstance=id; open("install");return;
    }
    if(action==="close-instance") {clearResources(c);stopInstance(i);i.closed=true;c.proposedChannel=null;open("install");return;}
    if(action==="reopen-instance") {i.closed=false;open("install");return;}
    if(action==="plan-version"||action==="offline-update"||action==="rollback") {
      if(action==="rollback"&&!i.previous) return;
      c.versionMode=action==="rollback"?"rollback":action==="offline-update"?"offline":"replace";
      if(c.versionMode!=="replace") c.proposedChannel=null;
      c.verification="通過";open("version");return;
    }
    if(action==="confirm-version") {
      if(c.versionMode==="rollback"&&!i.previous) return;
      if(c.verification!=="通過") {
        sp.toast("示例驗證失敗，原版本與資料保留。");return;
      }
      clearResources(c);stopInstance(i);i.closed=true;
      const previous={version:i.version,channel:i.channel};
      if(c.versionMode==="rollback") {i.version=i.previous.version;i.channel=i.previous.channel;i.previous=previous;}
      else {i.version="候選版";i.channel=c.proposedChannel||i.channel;i.previous=previous;}
      i.closed=false;c.proposedChannel=null;c.versionMode="replace";open("install");return;
    }
    if(action==="repair-main") {stopInstance(i);sp.toast("示例修復完成，資料保留。");open("install");return;}
    const part=action.match(/^part-(update|repair|remove)-(runtime|model)$/);
    if(part) {
      c.partDraft={op:part[1],key:part[2]};
      if(part[1]==="remove"&&part[2]==="runtime"&&i.parts.model) {
        sp.toast("模型元件仍依賴此共用環境，請先移除模型元件。");return;
      }
      if(part[1]==="update"&&!i.parts[part[2]]&&part[2]==="model"&&!i.parts.runtime) {
        sp.toast("請先安裝共用執行環境。");return;
      }
      sp.dialog("確認獨立元件操作",'<div class="stack">'+note("示例 · "+c.partDraft.key+" · "+c.partDraft.op)+
        note("共用依賴與個人資料會保留。確認後只變更此元件。")+
        actions(button("確認操作","confirm-part","primary"),button("取消","cancel-part"))+'</div>');return;
    }
    if(action==="confirm-part") {
      const q=c.partDraft;
      if(!q) return;
      if(q.op==="remove"&&q.key==="runtime"&&i.parts.model) return;
      if(q.op==="update"&&q.key==="model"&&!i.parts.runtime) return;
      i.parts[q.key]=q.op!=="remove";c.partDraft=null;
      sp.toast("獨立元件示例已更新，主程式版本不變。");open("install");return;
    }
    const job=action.match(/^job-(start|step|cancel)-([0-3])$/);
    if(job) {
      const j=i.jobs[Number(job[2])];
      if(job[1]!=="cancel"&&offline()) {sp.toast("離線模式禁止網絡下載。");return;}
      if(job[1]==="start") {
        if(i.jobs.filter(x=>x.status==="進行中").length>=Number(i.parallel)) {sp.toast("已達並行上限。");return;}
        if(!j.resume&&j.status==="已暫停") j.progress=0;
        j.status="進行中";
      } else if(job[1]==="step"&&j.status==="進行中") {
        j.progress=Math.min(100,j.progress+(i.limit==="低"?10:i.limit==="中"?20:25));
        if(j.progress===100) j.status="完成";
      } else if(job[1]==="cancel") j.status="已暫停";
      open("downloads");return;
    }
    if(action==="module-automation"||action==="module-widgets"||action==="module-developer") {
      const key=action.slice(7);
      if(key==="automation") {a.running=false;a.enabled=false;a.step=0;}
      i.modules[key]=!i.modules[key];
      if(key==="developer") i.developerMode=false;
      open(key);return;
    }
    if(action==="save-flow") {i.flowHistory.push({...a,running:false,enabled:false,step:0});a.revision++;a.enabled=false;open("automation");return;}
    if(action==="restore-flow"&&i.flowHistory.length) {Object.assign(a,i.flowHistory.pop(),{running:false,enabled:false,step:0});open("automation");return;}
    if(action==="enable-flow") {
      if(!sourceReady()||c.safe) {sp.toast("請先確認來源並離開安全模式。");return;}
      a.enabled=!a.enabled;a.running=false;a.step=0;open("automation");return;
    }
    if(action==="start-flow") {
      if(!sourceReady()||!a.enabled||c.safe) {sp.toast("來源或權限未確認。");return;}
      if(offline()&&a.trigger!=="手動") {sp.toast("離線時不處理排程或事件觸發。");return;}
      if(a.conditionResult!=="成立") {a.report="條件未成立，已略過";open("automation");return;}
      a.running=true;a.step=0;a.retries=0;a.queued=0;a.triggerCount++;a.report="示例進行中";open("automation");return;
    }
    if(action==="step-flow") {
      if(!sourceReady()||!a.running||c.safe) {a.running=false;sp.toast("來源已變更，示例停止。");return;}
      a.step++;if(a.step>=3) {
        a.running=false;a.report="示例完成 · 3 步";
        if(a.queued) {a.report+=" · 已排隊 "+a.queued+" 次，須手動觸發";a.queued=0;}
        sp.toast("示例流程完成。");
      }
      open("automation");return;
    }
    if(action==="duplicate-flow"&&a.running) {
      if(a.conflict==="排隊") {a.queued++;a.report="重複觸發已排隊";}
      else if(a.conflict==="合併") a.report="重複觸發已合併至目前示例";
      else a.report="重複觸發已略過";
      open("automation");return;
    }
    if(action==="fail-flow"&&a.running) {
      if(a.retries<Number(a.retry)) {a.retries++;a.report="示例重試 "+a.retries+" / "+a.retry;}
      else {a.running=false;a.enabled=false;a.report="重試上限已達，示例停止";}
      open("automation");return;
    }
    if(action==="stop-flow") {a.running=false;a.enabled=false;a.step=0;a.report="已手動停止";open("automation");return;}
    if(action==="safe-mode") {c.safe=!c.safe;stopContext(c);open("extensions");return;}
    const fav=action.match(/^favorite-(sample|community|verified|local)$/);
    if(fav) {
      const saved=i.catalogue.saved, n=saved.indexOf(fav[1]);
      if(n<0) saved.push(fav[1]); else saved.splice(n,1);
      open("extensions");return;
    }
    const ext=action.match(/^(ext|update|repair|remove|rollback-ext)-(sample|community|verified|local)$/);
    if(ext) {
      activeExtension=ext[2];const x=i.extensions[activeExtension];
      if(ext[1]==="ext") {
        if(!x.installed) {
          sp.dialog("安裝擴展示例",'<div class="stack">'+note("只安裝虛構記錄。設定及個人資料保留。")+
            actions(button("確認安裝","confirm-ext-install","primary"),button("取消","extensions"))+'</div>');return;
        }
        open("permission");
      } else if(ext[1]==="update") {
        if(offline()) {sp.toast("離線模式禁止網絡檢查。");return;}
        open("update");
      } else if(ext[1]==="rollback-ext") {
        if(!x.previous) return;
        sp.dialog("回退擴展示例",'<div class="stack">'+note("回退後停用擴充並清除授權，設定保留。")+
          actions(button("確認回退","confirm-ext-rollback","primary"),button("取消","extensions"))+'</div>');return;
      } else if(ext[1]==="repair") {x.enabled=false;x.grants=[];sp.toast("示例修復完成，需重新確認權限。");open("extensions");}
      else open("remove");
      return;
    }
    const perms=["私人資料","網絡","遊戲控制"], grant=action.match(/^grant-([012])$/);
    const x=i.extensions[activeExtension];
    if(grant) {
      const p=perms[Number(grant[1])];
      if((p==="網絡"&&offline())||(p==="遊戲控制"&&(!sourceReady()||!s.authorized))||c.safe) {sp.toast("目前狀態不允許授權。");return;}
      sp.dialog("確認單項權限",'<div class="stack">'+note("此項只記錄模擬授權 · "+p)+
        actions(button("確認授權","allow-"+grant[1],"primary"),button("取消","permission"))+'</div>');return;
    }
    const allow=action.match(/^allow-([012])$/);
    if(allow) {
      const p=perms[Number(allow[1])];
      if((p==="網絡"&&offline())||(p==="遊戲控制"&&(!sourceReady()||!s.authorized))||c.safe) {sp.toast("權限條件已變更。");return;}
      if(!x.grants.includes(p)) x.grants.push(p);
      open("permission");return;
    }
    if(action==="permission") {open("permission");return;}
    if(action==="revoke") {x.grants=[];x.enabled=false;open("permission");return;}
    if(action==="toggle-ext") {
      if(!x.enabled&&(c.safe||(x.version==="候選版"&&!x.grants.includes("網絡")))) {sp.toast("請先確認新增的網絡權限。");return;}
      x.enabled=!x.enabled;open("permission");return;
    }
    if(action==="confirm-ext-install") {
      if(c.safe) return;
      x.installed=true;x.enabled=false;x.grants=[];open("permission");return;
    }
    if(action==="confirm-ext-rollback") {
      if(!x.previous) return;
      x.version=x.previous;x.previous=null;x.enabled=false;x.grants=[];open("permission");return;
    }
    if(action==="confirm-update") {
      if(offline()||c.safe) return;
      x.previous=x.version;x.version="候選版";x.enabled=false;x.grants=[];open("permission");return;
    }
    if(action==="confirm-remove") {x.installed=false;x.enabled=false;x.grants=[];x.version="基準版";x.previous=null;open("extensions");return;}
    if(action==="save-widget") {i.widgetSaved=i.widgetDraft;i.widgetSavedPlace=i.widgetPlace;i.widgetLayouts[i.widgetPlace]=i.widgetDraft;open("widgets");return;}
    if(action==="remove-widget") {delete i.widgetLayouts[i.widgetPlace];open("widgets");return;}
    if(action==="reset-widget") {i.widgetMode="簡易";i.widgetPlace="首頁";i.widgetDraft="進度";open("widgets");return;}
    if(action==="dev-mode") {
      if(i.developerMode) {i.developerMode=false;open("developer");return;}
      sp.dialog("確認開發者模式",'<div class="stack">'+note("僅開啟本次示例的開發工具。")+
        actions(button("確認開啟","confirm-dev-mode","primary"),button("取消","developer"))+'</div>');return;
    }
    if(action==="confirm-dev-mode") {if(!i.modules.developer||c.safe) return;i.developerMode=true;open("developer");return;}
    if(action==="dev-review") {
      if(!i.developerMode||!i.modules.developer||c.safe) return;
      i.devReport=i.devCase==="相容套件"?"檢查示例通過 · 版本、授權、權限與相容性":
        i.devCase==="權限增加"?"檢查示例未通過 · 新增權限須重新確認":"檢查示例未通過 · 版本不相容";
      sp.dialog("封裝檢查示例",'<div class="stack">'+status(i.devReport)+
        note("未執行程式或提交任何資料。")+actions(button("返回","developer"))+'</div>');return;
    }
    if(Object.prototype.hasOwnProperty.call(panels,action)) open(action);
  }

  document.addEventListener("click",event=>{
    const el=event.target instanceof Element && event.target.closest("[data-opt]");
    if(el && !el.disabled) {event.preventDefault();handle(el.dataset.opt);}
  });
  document.addEventListener("change",event=>{
    const el=event.target;
    if(!(el instanceof HTMLSelectElement)||!el.hasAttribute("data-opt-field")) return;
    const c=context(), i=current(), a=i.automation, f=el.dataset.optField, v=el.value;
    if(blocked()) {sp.toast("目前操作已停止。");open(activePanel);return;}
    if(f==="resource-capacity") {
      const lab=c.resources, count=Object.values(lab.slots).filter(x=>x.held).length;
      if(Number(v)<count) sp.toast("請先釋放資源，才能降低上限。"); else lab.capacity=v;
      resourcePanel();return;
    }
    if(f==="resource-mode-A"||f==="resource-mode-B") {
      const lab=c.resources, id=f.slice(-1), slot=lab.slots[id];
      if(!slot.held&&!lab.queue.includes(id)) slot.mode=v;
      lab.draft=null;resourcePanel();return;
    }
    if(f==="instance"&&Object.prototype.hasOwnProperty.call(c.instances,v)) {clearResources(c);stopInstance(i);i.closed=true;c.active=activeInstance=v;c.proposedChannel=null;c.partDraft=null;}
    else if(f==="channel"&&channels.includes(v)) {c.proposedChannel=v;open("install");return;}
    else if(f==="verification") c.verification=v;
    else if(f==="network") {c.offline=v==="模擬離線";if(offline()) stopContext(c);}
    else if(f==="filter") i.catalogue.filter=v;
    else if(f==="search") i.catalogue.search=v;
    else if(f==="limit") i.limit=v;
    else if(f==="parallel") i.parallel=v;
    else if(["trigger","condition","conditionResult","conflict","retry","editor","template"].includes(f)&&!a.running) {
      a[f]=v;if(f!=="editor") a.enabled=false;
      if(f==="template") {
        a.trigger=v==="每日檢查"?"定時":v==="任務完成通知"?"任務完成":"手動";
        a.condition=v==="任務完成通知"?"任務已完成":"來源已確認";
        a.conflict="略過";a.retry="0";
      }
    } else if(f==="devCase") {i.devCase=v;i.devReport="尚未檢查";}
    else if(["widgetMode","widgetPlace","widgetDraft"].includes(f)) i[f]=v;
    open(activePanel);
  });

  sp.supplements = sp.supplements || {};
  sp.supplements.options = {entry, halt};
})();
