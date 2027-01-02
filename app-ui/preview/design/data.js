/* OpenAI-Codex_VS_Designer_02 */
/* OpenAI-Codex_Website02. Invalidate data permissions on emergency stop. */
(() => {
  "use strict";
  const sp=window.SP, s=sp.state, esc=sp.esc;
  const areas=["總覽","遊戲資料","學習資料","AI 模型","配置檔","備份與還原","同步管理","暫存資料","回收站"];
  // All entries represent in-memory examples, not filesystem paths.
  const files=[
    {id:1,name:"暮嶺遊戲配置",area:"遊戲資料",game:"暮嶺遠征",ext:".spproject",size:124},
    {id:2,name:"山脊巡行路線",area:"學習資料",game:"暮嶺遠征",ext:".spdata",size:286,depends:[1]},
    {id:3,name:"山脊學習成果",area:"學習資料",game:"暮嶺遠征",ext:".spmodel",size:98,depends:[2]},
    {id:4,name:"操作偏好",area:"配置檔",game:"暮嶺遠征",ext:".spconfig",size:2,depends:[1]},
    {id:5,name:"航線示範",area:"學習資料",game:"星港航線",ext:".spdata",size:164},
    {id:6,name:"本機模型示例",area:"AI 模型",game:"共用",ext:".spmodel",size:410},
    {id:7,name:"暮嶺完整備份",area:"備份與還原",game:"暮嶺遠征",ext:".spbackup",size:238},
    {id:8,name:"同步配置",area:"同步管理",game:"暮嶺遠征",ext:".spconfig",size:3,conflict:true},
    {id:9,name:"畫面快取",area:"暫存資料",game:"暮嶺遠征",ext:".cache",size:52},
    {id:10,name:"舊版示範",area:"學習資料",game:"星港航線",ext:".spdata",size:36,trash:true},
    {id:11,name:"待修復樣本",area:"學習資料",game:"暮嶺遠征",ext:".spdata",size:21,damaged:true}
  ];
  // Example identities are independent of the visible game names.
  const initialGameIds={1:"game-1",2:"game-1",3:"game-1",4:"game-1",5:"game-2",6:"shared",7:"game-1",8:"game-1",9:"game-1",10:"game-2",11:"game-1"};
  files.forEach(f=>{f.gameId=initialGameIds[f.id];f.disk=f.gameId==="game-2"?"虛擬磁碟 B":"虛擬磁碟 A"});
  const backupContents=new Map();
  // Package envelopes contain only fictional metadata and never read or write files.
  const packageFormats={".spmodel":"學習成果",".spdata":"訓練資料",".spconfig":"遊戲操作配置",".spbackup":"完整備份",".spproject":"完整遊戲工作空間"};
  const envelopes=new Map();
  let packageFormat=".spmodel", packageEncrypted=false, packageScenario="success", shareNotes=false, syncRoute="local";
  const routes={local:"本機／外置儲存／USB",lan:"區域網絡／NAS",cloud:"第三方雲端"};
  const stopNotice="緊急停止中，資料操作與同步已停用。請先手動解除急停，再重新授權。";
  const dataStopped=()=>s.phase==="emergency";
  const routeAllowed=route=>Object.hasOwn(routes,route)&&!dataStopped()&&
    (route==="local"||(!s.prefs.offline&&!s.prefs.noSend&&sp.permissionDecision?.("sync")!=="deny"));
  const readActions=new Set(["area","select","clear","menu","details","packageDetail","duplicates","packages",
    "syncRoutes","clean","folder","dupReview","check","repair","conflict","backupRestore","export",
    "storage","backgroundReport","close"]);
  let dataEpoch=0, pendingConflict=null;
  // Invalidate pending data decisions when the workspace stops or changes context.
  sp.supplements.dataGuard={entry:()=>"",halt:()=>{dataEpoch++;pendingConflict=null;}};
  function packageLab(){
    const f=files.find(x=>!x.trash&&!x.damaged&&x.ext===packageFormat&&x.gameId===sp.gameKey())||
      files.find(x=>!x.trash&&!x.damaged&&x.ext===packageFormat&&x.gameId==="shared");
    const env=envelopes.get(packageFormat);
    sp.dialog("封裝與分享 · 模擬",'<div class="dc3-main"><p class="muted">五種封裝僅以記憶體示例往返，不讀取或下載檔案。</p>'+
      '<label>格式 <select class="dc3-input" data-file-package="format" data-focus="package-format">'+
      Object.entries(packageFormats).map(([ext,n])=>'<option value="'+ext+'" '+(ext===packageFormat?"selected":"")+'>'+ext+' · '+n+'</option>').join("")+'</select></label>'+
      '<p>來源 · '+(f?esc(f.name):"目前遊戲沒有相容示例")+'</p>'+
      '<label><input type="checkbox" data-file-package="encrypted" data-focus="package-encrypted" '+(packageEncrypted?"checked":"")+'> 模擬加密封裝</label>'+
      '<label><input type="checkbox" data-file-package="notes" data-focus="package-notes" '+(shareNotes?"checked":"")+'> 分享時包含示例註解</label>'+
      '<label>匯入結果 <select class="dc3-input" data-file-package="scenario" data-focus="package-scenario">'+
      [["success","相容"],["legacy","舊版可遷移"],["fail","完整性失敗"],["unknown","未知版本"]].map(([k,n])=>'<option value="'+k+'" '+(k===packageScenario?"selected":"")+'>'+n+'</option>').join("")+'</select></label>'+
      '<p class="muted">'+(env?"已有記憶體封裝 · "+(env.encrypted?"加密示例":"未加密示例"):"尚未建立封裝")+'</p>'+
      '<div class="dc3-actions">'+(f?btn("建立封裝示例","packageMake",f.id):"")+
      (env?btn("預覽匯入","packageImport")+btn("預覽分享","packageShare"):"")+btn("關閉","close")+'</div></div>');
  }
  function syncLab(){
    const enabled=s.prefs.syncRoutes||{};
    sp.dialog("同步途徑 · 模擬",'<div class="dc3-main"><p class="muted">僅處理虛構版本。網絡途徑每次授權，憑證永不納入。</p>'+
      '<label>途徑 <select class="dc3-input" data-file-package="route" data-focus="sync-route">'+
      Object.entries(routes).map(([k,n])=>'<option value="'+k+'" '+(k===syncRoute?"selected":"")+'>'+n+'</option>').join("")+'</select></label>'+
      '<p>'+routes[syncRoute]+' · '+(dataStopped()?stopNotice:routeAllowed(syncRoute)?"可模擬":"受私隱限制")+'</p>'+
      '<label><input type="checkbox" data-file-package="auto" data-focus="sync-auto" '+(enabled[syncRoute]?"checked":"")+
        (routeAllowed(syncRoute)&&s.prefs.sync?"":" disabled")+'> 啟用此途徑自動同步示例</label>'+
      '<p class="muted">自動同步須先開啟設定中的總開關，再逐途徑選取。</p>'+
      '<label>方向 <select class="dc3-input" data-file-package="direction" data-focus="sync-direction">'+
      ["單向上傳","單向下載","雙向"].map(x=>'<option '+(x===(s.prefs.syncDirections?.[syncRoute]||"雙向")?"selected":"")+'>'+x+'</option>').join("")+'</select></label>'+
      (routeAllowed(syncRoute)?btn("模擬一次同步","syncRun"):"")+btn("關閉","close")+'</div>');
  }
  const snapshot=gameId=>files.filter(f=>!f.trash&&!f.damaged&&f.area!=="備份與還原"&&f.area!=="暫存資料"&&
    (f.gameId===gameId||f.gameId==="shared")).map(f=>({...f,depends:[...(f.depends||[])]}));
  backupContents.set(7,snapshot("game-1"));
  let area=0, query="", game="全部", order="名稱", selected=new Set(), focusId=0, menuId=0, serial=12;
  const log=[];
  const areaOf=f=>f.trash?"回收站":f.area;
  const btn=(t,a,id="",cls="secondary")=>{
    const disabled=dataStopped()&&!readActions.has(a);
    return '<button class="'+esc(cls)+'" data-file="'+esc(a)+'" data-file-id="'+esc(id)+
      '" data-focus="file-'+esc(a)+'-'+esc(id)+'" '+(disabled?'disabled title="'+stopNotice+'"':"")+'>'+esc(t)+'</button>';
  };
  const item=id=>files.find(f=>f.id===Number(id));
  // Bind each decision to the current dialog and stop epoch.
  function showConflict(f,route) {
    if(!f||!f.conflict) return;
    pendingConflict=null;
    sp.dialog("同步衝突 · 每次選擇",'<p>本機及遠端版本不同。取消會保留雙方，下次仍須選擇。</p>'+
      '<p>'+esc(routes[route])+' · '+esc(s.prefs.syncDirections?.[route]||"雙向")+'</p>'+
      (dataStopped()?'<p role="status">'+stopNotice+'</p>':"")+
      btn("保留本機","local",f.id)+btn("保留遠端","remote",f.id)+btn("保留雙方","both",f.id)+btn("取消","close"));
    if(!dataStopped()) pendingConflict={id:f.id,game:sp.gameKey(),route,epoch:dataEpoch,
      anchor:document.querySelector('#dialogBody [data-file="both"]')};
  }
  function requestConflict(f) {
    if(!f||!f.conflict) return;
    const route=f.conflictRoute||"local", gameId=sp.gameKey(), epoch=dataEpoch, id=f.id;
    if(dataStopped()) {showConflict(f,route);return;}
    const run=()=>{
      const current=item(id);
      if(dataStopped()||epoch!==dataEpoch||gameId!==sp.gameKey()||!routeAllowed(route)||
        !current?.conflict||(current.conflictRoute||"local")!==route) {
        sp.toast("同步範圍已變更，請重新授權");return;
      }
      showConflict(current,route);
    };
    if(!routeAllowed(route)) {sp.toast("私隱限制禁止此途徑");return;}
    if(route==="local") run();else sp.requestPermission("sync",run);
  }
  // The demo importer assigns a stable identifier to identical example content.
  const fingerprint=f=>f.contentId||"DEMO-ITEM-"+String(f.id).padStart(3,"0");
  function duplicateGroups(){
    const grouped=new Map();
    files.filter(f=>!f.trash).forEach(f=>{
      const key=fingerprint(f);if(!grouped.has(key))grouped.set(key,[]);grouped.get(key).push(f);
    });
    return [...grouped.values()].filter(g=>g.length>1).map(g=>g.sort((a,b)=>a.id-b.id));
  }
  function duplicates(){
    const groups=duplicateGroups();
    sp.dialog("尋找重複項目 · 模擬",`<div class="dc3-main"><p class="muted">示例以內容識別碼比較封裝。相同識別碼代表相同虛構內容，實際檔案未經掃描。</p>
      ${groups.length?groups.map(g=>`<section class="dc3-drop"><strong>${esc(g[0].name)}</strong><p>${esc(fingerprint(g[0]))} · ${g.length} 份</p>
        <p>保留原件 · ${esc(g[0].name)} #${g[0].id}</p>
        ${g.slice(1).map(f=>btn("逐筆審閱 #"+f.id,"dupReview",f.id)).join("")}</section>`).join(""):
        `<p>目前沒有重複項目。可連續兩次匯入同一示例封裝，再重新尋找。</p>${btn("模擬匯入同一封裝","import")}`}
      <div class="dc3-actions">${btn("重新尋找","duplicates")}${btn("關閉","close")}</div></div>`);
  }
  function duplicateCandidate(id){
    const f=item(id);if(!f||f.trash)return null;
    const group=duplicateGroups().find(g=>g.some(x=>x.id===f.id));
    return group&&group[0].id!==f.id?f:null;
  }
  function folder(id){
    const f=item(id), name=f?areaOf(f):areas[area];
    const list=files.filter(x=>name==="總覽"?!x.trash:areaOf(x)===name);
    sp.dialog("所在資料夾 · 模擬",`<p class="muted">預覽資料庫 / ${esc(name)} · 不會開啟系統資料夾。</p>
      <div class="dc3-main">${list.map(x=>btn(x.name,"details",x.id)).join("")||"<p>資料夾沒有示例項目。</p>"}</div>${btn("關閉","close")}`);
  }
  const selectedFiles=()=>files.filter(f=>selected.has(f.id));
  const record=t=>{log.unshift(t);if(log.length>12)log.pop()};
  const visible=()=>files.filter(f=>(area===0?!f.trash:areaOf(f)===areas[area])&&
    (game==="全部"||f.gameId===game)&&[f.name,f.game,f.ext].join(" ").toLowerCase().includes(query.toLowerCase()))
    .sort((a,b)=>order==="容量"?b.size-a.size:order==="類型"?a.area.localeCompare(b.area):a.name.localeCompare(b.name,"zh-Hant-HK"));
  const size=()=>files.filter(f=>!f.trash).reduce((n,f)=>n+f.size,0);
  const status=f=>f.trash?"回收站":f.damaged?"需要修復":f.conflict?"同步衝突":"完整";
  const deps=f=>(f.depends||[]).map(item).filter(Boolean);
  const dependents=f=>files.filter(x=>!x.trash&&(x.depends||[]).includes(f.id));
  const stored=()=>files.reduce((n,f)=>n+f.size,0);
  function gamePref(id,k){
    const g=s.prefs.gamePrefs?.[id];return g?.enabled&&g.values?.[k]!==undefined?g.values[k]:s.prefs[k];
  }
  const destination=id=>gamePref(id,"storageLocation")==="虛擬磁碟 B"?"虛擬磁碟 B":"虛擬磁碟 A";
  const diskSize=disk=>files.filter(f=>f.disk===disk).reduce((n,f)=>n+f.size,0);
  function capacity(extra,gameId){
    const p=s.prefs, gameLimit=gamePref(gameId,"gameLimitMB"), gameGuard=gamePref(gameId,"gameStorageLimit");
    const gameUsed=files.filter(f=>f.gameId===gameId).reduce((n,f)=>n+f.size,0);
    const disk=destination(gameId), remaining=(disk==="虛擬磁碟 B"?4096:8192)-diskSize(disk)-extra;
    if(remaining<0)return "示例磁碟已滿，原有資料保持不變。";
    if(p.spaceGuard&&remaining<p.spaceMB)return "剩餘空間低於保護門檻，已暫停寫入。";
    if(p.storageLimit&&stored()+extra>p.limitMB)return "已超出全域容量上限。";
    if(gameGuard&&gameUsed+extra>gameLimit)return "已超出此遊戲容量上限。";
    return "";
  }
  function canMove(f){
    if(!f||f.trash)return false;
    if(dependents(f).length)return false;
    if(f.id===1||f.id===5)return false;
    if([...repaired.values()].includes(f.id))return false;
    const duplicates=duplicateGroups().find(g=>g.some(x=>x.id===f.id));
    if(duplicates?.[0].id===f.id)return false;
    return true;
  }
  let cleanSelection=new Set(), cleanScope="game";
  let scenario="success";
  const scenarioPicker=()=>'<label>模擬結果 <select class="dc3-input" data-file-scenario data-focus="file-scenario"><option value="success">成功</option><option value="fail">失敗／保留原件</option></select></label>';
  function simulatedFailure(){
    if(scenario!=="fail")return false;
    scenario="success";record("模擬操作失敗 · 原件保持不變");sp.close();sp.render();sp.toast("模擬操作失敗，原件已保留");return true;
  }
  const repaired=new Map();
  function repairCopy(f){
    if(dataStopped()) {sp.toast(stopNotice);return false;}
    if(!f||!f.damaged||f.trash)return false;
    const err=capacity(f.size,f.gameId);
    if(err){sp.toast(err);return false}
    const copy={...f,id:serial++,disk:destination(f.gameId),name:f.name+" · 修復副本",damaged:false,contentId:fingerprint(f)+"-REPAIRED"};
    files.push(copy);repaired.set(f.id,copy.id);record(f.name+" · 已建立修復副本");focusId=copy.id;return true;
  }
  // Recovery views may repair a copy without changing task or control state.
  const repairTarget=()=>files.find(f=>f.gameId===sp.gameKey()&&f.damaged&&!f.trash&&!repaired.has(f.id));
  sp.hasRepairExample=()=>Boolean(repairTarget());
  sp.repairExample=()=>repairCopy(repairTarget());
  // Studio outputs are fictional records; no file handles or device APIs are used.
  sp.addStudioExample=(kind,description)=>{
    if(!["截圖","錄影","回放"].includes(kind)||s.phase==="emergency")return false;
    const bytes=kind==="截圖"?4:kind==="錄影"?24:12, id=sp.gameKey(), err=capacity(bytes,id);
    if(err){sp.toast(err);return false}
    files.push({id:serial++,name:s.target+" · "+kind+"示例",area:kind==="截圖"?"暫存資料":"學習資料",
      game:s.game,gameId:id,disk:destination(id),ext:kind==="回放"?".spreplay":kind==="截圖"?".cache":".spdata",
      size:bytes,contentId:"SP-DEMO-STUDIO-"+serial,description:String(description||"")});
    record(kind+"示例已加入資料中心");return true;
  };
  const cleanable=()=>files.filter(f=>!f.trash&&f.area==="暫存資料"&&!f.damaged&&canMove(f)&&
    (cleanScope==="all"||f.gameId===sp.gameKey()));
  function cleanup(){
    const list=cleanable();
    cleanSelection=new Set([...cleanSelection].filter(id=>list.some(f=>f.id===id)));
    const total=list.filter(f=>cleanSelection.has(f.id)).reduce((n,f)=>n+f.size,0);
    sp.dialog("選擇性清理 · 模擬",'<div class="dc3-main"><p class="muted">只將可重建暫存移入回收站。學習成果、錄影、設定及原件均保留。</p>'+
      '<label>清理範圍 <select class="dc3-input" data-file-clean-scope data-focus="file-clean-scope"><option value="game" '+(cleanScope==="game"?"selected":"")+'>目前遊戲</option><option value="all" '+(cleanScope==="all"?"selected":"")+'>全部遊戲</option></select></label>'+
      (list.length?list.map(f=>'<label><input type="checkbox" data-file-clean="'+f.id+'" data-focus="file-clean-'+f.id+'" '+(cleanSelection.has(f.id)?"checked":"")+'> '+esc(f.name)+' · '+f.size+' MB</label>').join(""):'<p>此範圍沒有可清理暫存。</p>')+
      '<p>已選 '+total+' MB · 移入回收站後仍可還原，容量暫不釋放。</p>'+
      '<button class="secondary" data-file="cleanConfirm" '+(total?"":"disabled")+'>確認移入回收站</button>'+btn("取消","close")+'</div>');
  }
  const names=arr=>arr.length?arr.map(f=>esc(f.name)).join("、"):"無";
  const style=document.createElement("style");
  style.textContent=`
    .dc3-layout{display:grid;grid-template-columns:170px minmax(0,1fr) 225px;gap:14px;align-items:start}
    .dc3-nav,.dc3-main,.dc3-detail{display:grid;gap:10px;min-width:0}
    .dc3-nav button{text-align:left;background:transparent;border:1px solid transparent;padding:8px 10px}
    .dc3-nav button[aria-current=true]{background:var(--raised);border-color:var(--line);color:var(--accent)}
    .dc3-actions{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
    .dc3-input{font:inherit;color:var(--text);background:var(--raised);border:1px solid var(--line);border-radius:8px;padding:8px;max-width:100%;min-width:0}
    .dc3-table{width:100%;border-collapse:collapse;font-size:13px;text-align:left}
    .dc3-table th,.dc3-table td{padding:10px 6px;border-bottom:1px solid var(--line);vertical-align:middle}
    .dc3-table th{color:var(--muted);font-weight:600}
    .dc3-table tr[aria-selected=true]{background:var(--raised)}
    .dc3-scroll{overflow:auto}
    .dc3-name{background:transparent;border:0;color:var(--text);text-align:left;padding:4px;text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px}
    .dc3-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
    .dc3-stat{display:grid;gap:3px;background:var(--raised);border:1px solid var(--line);border-radius:9px;padding:12px}
    .dc3-stat strong{font-size:clamp(19px,2.2vw,30px);font-variant-numeric:tabular-nums}
    .dc3-chart{width:100%;height:auto;display:block}
    .dc3-detail dl{display:grid;gap:9px;margin:0}.dc3-detail dt{font-size:12px;color:var(--muted)}.dc3-detail dd{margin:0;overflow-wrap:anywhere}
    .dc3-drop{padding:8px;border:1px dashed var(--line);border-radius:8px;color:var(--muted);font-size:12px}
    @media(max-width:1100px){.dc3-layout{grid-template-columns:150px minmax(0,1fr)}.dc3-detail{grid-column:2}}
    @media(max-width:700px){.dc3-layout{grid-template-columns:minmax(0,1fr)}.dc3-nav{display:flex;overflow:auto;max-height:80px}.dc3-nav button{white-space:nowrap}.dc3-detail{grid-column:auto}.dc3-stats{grid-template-columns:1fr}}
  `;
  document.head.appendChild(style);
  let trendDisk="虛擬磁碟 A";
  function trend(){
    const values=[...(trendDisk==="虛擬磁碟 A"?[920,960,1020,1032,1090,1170]:[110,120,130,145,160,180]),diskSize(trendDisk)];
    const max=Math.max(1,...values)*1.1, points=values.map((v,i)=>(30+i*62)+" "+(115-v/max*88));
    return `<svg class="dc3-chart" viewBox="0 0 420 145" role="img" aria-label="模擬七日儲存用量趨勢">
      ${[25,55,85,115].map(y=>`<path d="M30 ${y}H405" stroke="var(--line)"/>`).join("")}
      <path d="M${points.join(" ")} V115H30Z" fill="var(--accent)" opacity=".12"/>
      <path d="M${points.join(" ")}" stroke="var(--accent)" stroke-width="2.5" fill="none"/>
      <text x="30" y="137" font-size="11" fill="var(--muted)">六日前</text><text x="405" y="137" text-anchor="end" font-size="11" fill="var(--muted)">今天 · ${values[6]} MB</text></svg>`;
  }
  function details(f){
    if(!f)return `<aside class="card dc3-detail"><h2>檔案詳情</h2><p class="muted">選取項目以檢視詳情。</p></aside>`;
    const meta=[["封裝",f.ext],["內容識別碼",fingerprint(f)],["遊戲",f.game],["類型",f.area],["容量",f.size+" MB"],["位置",f.disk||destination(f.gameId)],["資料區",areaOf(f)],["來源","本機示例"],["建立／修改","2027-01-02（示例）"],["相依項目",names(deps(f))],["受影響項目",names(dependents(f))],["完整性",repaired.has(f.id)?"原件保留，已有修復副本":status(f)],["加密",f.encrypted?"已標記加密示例":"未啟用額外加密"],["備份","本機示例"],["同步",f.conflict?"等待選擇":"未同步"],...(f.description?[["示例註解",f.description]]:[])];
    return `<aside class="card dc3-detail"><h2>檔案詳情</h2><strong>${esc(f.name)}</strong>
      <dl>${meta.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${["相依項目","受影響項目"].includes(k)?v:esc(v)}</dd></div>`).join("")}</dl>
      ${btn("預覽封裝","packageDetail",f.id)}${btn("模擬所在資料夾","folder",f.id)}${f.damaged?btn("模擬修復","repair",f.id):""}
      ${f.conflict?btn("處理同步衝突","conflict",f.id):""}
      ${btn(f.trash?"還原項目":"移至回收站",f.trash?"restore":"trash",f.id)}</aside>`;
  }
  function listing(list){
    return `<div class="dc3-scroll"><table class="dc3-table"><thead><tr><th><input type="checkbox" aria-label="選取全部顯示項目" data-file-select-all ${list.length&&list.every(f=>selected.has(f.id))?"checked":""}></th><th>名稱</th><th>容量</th><th>狀態</th><th>操作</th></tr></thead><tbody>
      ${list.map(f=>`<tr aria-selected="${selected.has(f.id)}" draggable="true" data-file-drag="${f.id}">
      <td><input type="checkbox" aria-label="選取 ${esc(f.name)}" data-file-check="${f.id}" ${selected.has(f.id)?"checked":""}></td>
      <td><button class="dc3-name" data-file="select" data-file-id="${f.id}">${esc(f.name)}</button><div class="muted small">${esc(f.ext)} · ${esc(f.game)}</div></td>
      <td>${f.size} MB</td><td>${esc(status(f))}</td><td>${btn("選單","menu",f.id)}</td></tr>`).join("")}
      </tbody></table>${list.length?"":"<p class='muted'>沒有符合條件的檔案。</p>"}</div>`;
  }
  sp.views.data=()=>{
    const list=visible(), f=item(focusId);
    return `<div class="eyebrow">工具 / 資料</div><h1>資料中心</h1><p class="muted">本機檔案管理示例 · 所有操作僅影響預覽。</p>${dataStopped()?`<p role="status">${stopNotice}</p>`:""}
      <div class="dc3-layout"><aside class="card dc3-nav" aria-label="資料區域">
      ${areas.map((a,i)=>`<button aria-current="${i===area}" data-file="area" data-file-id="${i}">${a}</button>`).join("")}</aside>
      <section class="card dc3-main"><h2>${areas[area]}</h2>
      ${area===0?`<div class="dc3-stats"><div class="dc3-stat"><span class="muted">資料用量</span><strong>${size()} MB</strong></div><div class="dc3-stat"><span class="muted">檔案</span><strong>${files.filter(f=>!f.trash).length}</strong></div><div class="dc3-stat"><span class="muted">回收站</span><strong>${files.filter(f=>f.trash).length}</strong></div></div>
      <div class="dc3-actions"><span class="chip">磁碟 A · ${diskSize("虛擬磁碟 A")} / 8192 MB</span><span class="chip">磁碟 B · ${diskSize("虛擬磁碟 B")} / 4096 MB</span></div>
      <h3>七日用量趨勢 · 示例</h3><label>磁碟 <select class="dc3-input" data-file-package="trend" data-focus="disk-trend">${["虛擬磁碟 A","虛擬磁碟 B"].map(d=>`<option ${d===trendDisk?"selected":""}>${d}</option>`).join("")}</select></label>${trend()}`:""}
      <div class="dc3-actions"><label>搜尋 <input class="dc3-input" data-file-search value="${esc(query)}" placeholder="名稱、遊戲或封裝"></label>
      <label>遊戲 <select class="dc3-input" data-file-filter="game" data-focus="file-game">${[["全部","全部"],...[...new Map(files.map(f=>[f.gameId,f.game]))]].map(([id,n])=>`<option value="${esc(id)}" ${id===game?"selected":""}>${esc(n)}</option>`).join("")}</select></label>
      <label>排序 <select class="dc3-input" data-file-filter="order" data-focus="file-order">${["名稱","容量","類型"].map(o=>`<option ${o===order?"selected":""}>${o}</option>`).join("")}</select></label></div>
      <div class="dc3-actions"><span class="chip">已選 ${selected.size} 項</span>${btn("清除選取","clear")}${area===8?btn("確認批次還原","batchRestore"):btn("批次移至回收站","batch")}${btn("檢查完整性","check")}</div>
      ${listing(list)}
      ${area===8?"":'<div class="dc3-drop" data-file-drop="trash">將示例項目拖到此處移至回收站，或使用批次操作。</div>'}
      <div class="dc3-actions">${btn("模擬建立備份","backup")}${btn("模擬匯入","import")}${btn("尋找重複項目","duplicates")}${btn("選擇性清理暫存","clean")}${btn("模擬所在資料夾","folder",focusId)}${btn("開啟儲存設定","storage")}<button class="secondary" data-studio="replay" data-focus="data-replay">開啟 Replay Studio</button></div>
      <div class="dc3-actions">${btn("封裝與分享示例","packages")}${btn("同步途徑示例","syncRoutes")}</div>
      ${s.prefs.autoBackup||s.prefs.autoClean?'<div class="dc3-actions"><span class="chip">排程示例</span>'+
        (s.prefs.autoBackup?btn("觸發自動備份示例","scheduledBackup"):"")+
        (s.prefs.autoClean?btn("觸發暫存清理示例","scheduledClean"):"")+'</div>':""}
      ${s.prefs.periodicCheck||s.prefs.backgroundAnalysis?'<div class="dc3-actions"><span class="chip">背景示例</span>'+
        (s.prefs.periodicCheck?btn("觸發定期檢查示例","check"):"")+
        (s.prefs.backgroundAnalysis?btn("預覽背景分析","backgroundReport"):"")+'</div>':""}
      ${area===0?'<div class="dc3-actions"><span class="chip">非必要收集 · '+(s.prefs.optionalCollection&&sp.getGamePref("backgroundLearn")?"已開啟":"已停止")+'</span>'+
        btn("模擬背景事件","backgroundEvent")+btn("設定收集偏好","backgroundSettings")+'</div>':""}
      ${area===6?`<p class="muted">同步衝突每次均需選擇。取消會保留雙方版本。</p>${files.filter(f=>f.conflict&&!f.trash).map(f=>btn("處理 "+f.name,"conflict",f.id)).join("")}`:""}
      ${area===5?`<p class="muted">備份與還原僅模擬封裝狀態。還原不會啟動任務。</p>${files.filter(f=>f.area==="備份與還原"&&!f.trash).map(f=>btn("還原 "+f.name,"backupRestore",f.id)).join("")}`:""}
      ${log.length?`<details><summary>本次操作紀錄</summary>${log.map(t=>`<p class="muted small">${esc(t)}</p>`).join("")}</details>`:""}</section>
      ${details(f&&!f.trash||f&&area===8?f:null)}</div>`;
  };
  function confirmMove(arr,restore=false){
    if(!arr.length){sp.toast("請先選取檔案");return}
    if(!restore&&arr.some(f=>!canMove(f))){
      sp.dialog("項目受到保護",'<p>原始示例或仍有相依項目的資料不可移走。請先處理相依項目。</p>'+btn("關閉","close"));return;
    }
    if(restore&&arr.some(f=>(f.depends||[]).some(id=>!arr.some(x=>x.id===id)&&(!item(id)||item(id).trash)))){
      sp.dialog("無法還原",'<p>相依項目仍在回收站或不存在。請先還原相依項目。</p>'+btn("關閉","close"));return;
    }
    const affected=arr.flatMap(dependents).filter(f=>!arr.includes(f));
    sp.dialog(restore?"確認還原":"確認移至回收站",`<p>${names(arr)}</p><p class="muted">相依影響：${names(affected)}。原始內容會保留於示例中。</p>
      <div class="dc3-actions">${btn("取消","close")}${btn("確認",restore?"confirmRestore":"confirmTrash",arr.map(f=>f.id).join(","))}</div>`);
  }
  function context(f){
    if(!f)return;
    sp.dialog("檔案操作",`<p>${esc(f.name)}</p><div class="dc3-actions">${btn("檢視詳情","details",f.id)}
      ${btn(f.trash?"還原":"移至回收站",f.trash?"restore":"trash",f.id)}
      ${btn("模擬匯出","export",f.id)}${f.damaged?btn("修復","repair",f.id):""}${f.conflict?btn("同步衝突","conflict",f.id):""}${btn("關閉","close")}</div>`);
  }
  document.addEventListener("input",e=>{
    if(!e.target.hasAttribute("data-file-search"))return;
    const pos=e.target.selectionStart;query=e.target.value;selected.clear();focusId=0;sp.render();
    const el=document.querySelector("[data-file-search]");el?.focus();el?.setSelectionRange(pos,pos);
  });
  document.addEventListener("change",e=>{
    const t=e.target;
    const p=t.dataset.filePackage;
    if(p){
      if(dataStopped()&&["auto","direction"].includes(p)) {sp.toast(stopNotice);syncLab();return;}
      if(p==="trend"){trendDisk=t.value;sp.render();return}
      if(p==="format"){
        if(!Object.hasOwn(packageFormats,t.value))return;
        packageFormat=t.value;
        const mode=s.prefs.encryptionMode||"none";
        packageEncrypted=mode==="all"||mode==="sensitive"&&[".spmodel",".spdata"].includes(packageFormat)||
          mode==="custom"&&(s.prefs.encryptedFormats||[]).includes(packageFormat);
      }else if(p==="encrypted")packageEncrypted=t.checked;
      else if(p==="notes")shareNotes=t.checked;
      else if(p==="scenario")packageScenario=t.value;
      else if(p==="route"){if(!Object.hasOwn(routes,t.value))return;syncRoute=t.value;syncLab();return}
      else if(p==="auto"){
        if(!routeAllowed(syncRoute)||!s.prefs.sync)return;
        sp.set("syncRoutes",{...s.prefs.syncRoutes,[syncRoute]:t.checked});
      }else if(p==="direction")sp.set("syncDirections",{...s.prefs.syncDirections,[syncRoute]:t.value});
      if(p==="auto"||p==="direction")syncLab();else packageLab();
      return;
    }
    if(t.hasAttribute("data-file-scenario")){scenario=t.value;return}
    if(t.hasAttribute("data-file-clean-scope")){cleanScope=t.value;cleanSelection.clear();cleanup();return}
    if(t.dataset.fileClean){const id=Number(t.dataset.fileClean);t.checked?cleanSelection.add(id):cleanSelection.delete(id);cleanup();return}
    if(t.dataset.fileFilter){if(t.dataset.fileFilter==="game")game=t.value;else order=t.value;selected.clear();focusId=0}
    else if(t.hasAttribute("data-file-select-all")){selected=t.checked?new Set(visible().map(f=>f.id)):new Set();focusId=[...selected][0]||0}
    else if(t.dataset.fileCheck){const id=Number(t.dataset.fileCheck);t.checked?selected.add(id):selected.delete(id);focusId=id}
    else return;
    sp.render();
  });
  document.addEventListener("contextmenu",e=>{
    const row=e.target.closest("[data-file-drag]");if(!row)return;
    e.preventDefault();context(item(row.dataset.fileDrag));
  });
  let draggedFile=null;
  // Ignore external files and links. Only a row created by this view can be moved.
  document.addEventListener("dragover",e=>{
    if([...e.dataTransfer?.types||[]].some(t=>["Files","text/uri-list"].includes(t)))e.preventDefault();
  },true);
  document.addEventListener("drop",e=>{
    if([...e.dataTransfer?.types||[]].some(t=>["Files","text/uri-list"].includes(t)))e.preventDefault();
  },true);
  document.getElementById("dialog").addEventListener("cancel",()=>{pendingConflict=null;});
  document.getElementById("dialog").addEventListener("close",e=>{if(!e.target.open) pendingConflict=null;});
  document.addEventListener("dragstart",e=>{
    const row=e.target.closest("[data-file-drag]");if(!row)return;
    if(dataStopped()) {e.preventDefault();sp.toast(stopNotice);return;}
    draggedFile={row,id:Number(row.dataset.fileDrag),game:sp.gameKey()};
    if(e.dataTransfer){e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("application/x-shadowplayer-example","row")}
  });
  document.addEventListener("dragover",e=>{if(draggedFile?.row.isConnected&&e.target.closest("[data-file-drop]"))e.preventDefault()});
  document.addEventListener("drop",e=>{
    if(!e.target.closest("[data-file-drop]"))return;
    e.preventDefault();const pending=draggedFile;draggedFile=null;
    if(dataStopped()) {sp.toast(stopNotice);return;}
    if(pending?.row.isConnected&&pending.game===sp.gameKey()){
      const f=item(pending.id);if(f&&!f.trash)confirmMove([f]);
    }
  });
  document.addEventListener("dragend",()=>{draggedFile=null});
  document.addEventListener("click",e=>{
    const b=e.target.closest("[data-file]");if(!b)return;
    const a=b.dataset.file, id=b.dataset.fileId, f=item(id);
    if(dataStopped()&&!readActions.has(a)) {sp.toast(stopNotice);return;}
    if(a==="area"){area=Number(id);query="";game="全部";selected.clear();focusId=0}
    else if(a==="select"){
      focusId=Number(id);selected=new Set([focusId]);
      if(f&&window.matchMedia("(max-width: 1100px)").matches)sp.dialog("檔案詳情 · 示例",details(f)+btn("關閉","close"));
    }
    else if(a==="clear"){selected.clear();focusId=0}
    else if(a==="menu"){context(f);return}
    else if(a==="details"){
      if(f&&!visible().some(x=>x.id===f.id)){area=areas.indexOf(areaOf(f));if(area<0)area=0;query="";game="全部";selected.clear()}
      focusId=Number(id);sp.close()
    }
    else if(a==="packageDetail"){
      if(!f)return;
      sp.dialog("封裝詳情 · 示例",'<p>'+esc(f.name)+' · '+esc(f.ext)+'</p><p>內容識別碼 · '+esc(fingerprint(f))+'</p>'+
        '<p>遊戲 · '+esc(f.game)+' · '+f.size+' MB · '+esc(status(f))+'</p>'+
        '<p class="muted">只顯示虛構封裝資訊，不讀取或輸出檔案。</p>'+btn("關閉","close"));return;
    }
    else if(a==="duplicates"){duplicates();return}
    else if(a==="packages"){
      const mode=s.prefs.encryptionMode||"none";
      packageEncrypted=mode==="all"||mode==="sensitive"&&[".spmodel",".spdata"].includes(packageFormat)||
        mode==="custom"&&(s.prefs.encryptedFormats||[]).includes(packageFormat);
      packageLab();return;
    }
    else if(a==="packageMake"){
      if(!f||f.trash||f.damaged||f.ext!==packageFormat||![sp.gameKey(),"shared"].includes(f.gameId))return;
      envelopes.set(packageFormat,{record:{...f},encrypted:packageEncrypted,notes:shareNotes,
        backup:backupContents.get(f.id)||null});
      record(packageFormat+" · 已建立記憶體封裝");sp.render();sp.toast("已建立封裝示例");packageLab();return;
    }
    else if(a==="packageImport"){
      if(!envelopes.has(packageFormat))return;
      const env=envelopes.get(packageFormat);
      sp.dialog("預覽封裝匯入",'<p>'+esc(packageFormat)+' · '+esc(packageFormats[packageFormat])+'</p>'+
        '<p>來源 · '+esc(env.record.game)+' → 目前遊戲 · '+esc(s.game)+'</p>'+
        '<p class="muted">將建立獨立副本；加密封裝以虛構解鎖確認，不收集密碼。失敗與未知版本保留原件。</p>'+
        btn("確認模擬匯入","packageImportConfirm")+btn("取消","packages"));return;
    }
    else if(a==="packageImportConfirm"){
      const env=envelopes.get(packageFormat);
      if(!env||["fail","unknown"].includes(packageScenario)){
        sp.toast("封裝不相容或完整性失敗，原件已保留");packageLab();return;
      }
      if(![sp.gameKey(),"shared"].includes(env.record.gameId)){
        sp.toast("請先切換至封裝所屬遊戲，避免跨遊戲套用");packageLab();return;
      }
      const id=sp.gameKey(), err=capacity(env.record.size,id);
      if(err){sp.toast(err);packageLab();return}
      const newId=serial++;
      files.push({...env.record,id:newId,game:s.game,gameId:id,disk:destination(id),trash:false,damaged:false,
        contentId:fingerprint(env.record),encrypted:env.encrypted,
        name:env.record.name+(packageScenario==="legacy"?" · 遷移副本":" · 匯入副本"),depends:[]});
      if(env.backup)backupContents.set(newId,env.backup.map(x=>({...x})));
      record(packageFormat+" · 已匯入示例副本");sp.render();sp.toast("匯入示例完成，原件保留");packageLab();return;
    }
    else if(a==="packageShare"){
      const env=envelopes.get(packageFormat);if(!env)return;
      sp.dialog("分享內容預覽 · 模擬",'<p>'+esc(packageFormat)+' · '+esc(packageFormats[packageFormat])+'</p>'+
        '<p>註解 · '+(env.notes?"已選取示例註解":"已排除")+' · '+(env.encrypted?"加密示例":"未加密")+'</p>'+
        '<p class="muted">憑證、路徑及個人識別資料不納入。此處不會對外傳送。</p>'+
        btn("確認分享示例","packageShareConfirm")+btn("取消","packages"));return;
    }
    else if(a==="packageShareConfirm"){
      if(envelopes.has(packageFormat)){record(packageFormat+" · 分享示例已預覽");sp.render();sp.toast("分享示例已完成，沒有外傳")}
      packageLab();return;
    }
    else if(a==="syncRoutes"){syncLab();return}
    else if(a==="syncRun"){
      const route=syncRoute, id=sp.gameKey(), epoch=dataEpoch;
      const run=()=>{
        if(dataStopped()||epoch!==dataEpoch||id!==sp.gameKey()||route!==syncRoute||!routeAllowed(route)){sp.toast("同步已停止或範圍已變更，請重新授權");return}
        let x=files.find(y=>y.gameId===id&&y.area==="同步管理"&&!y.trash);
        if(x?.conflict&&x.conflictRoute&&x.conflictRoute!==route) {
          sp.toast("請先處理原同步途徑的衝突，避免混用授權");return;
        }
        if(!x){
          const err=capacity(3,id);if(err){sp.toast(err);return}
          x={id:serial++,name:"同步配置示例",area:"同步管理",game:s.game,gameId:id,disk:destination(id),ext:".spconfig",size:3};files.push(x);
        }
        x.conflict=true;x.conflictRoute=route;record("同步衝突待處理 · "+routes[route]);sp.render();
        showConflict(x,route);
      };
      if(!routeAllowed(route)){sp.toast("私隱限制禁止此途徑");return}
      if(route==="local")run();else sp.requestPermission("sync",run);
      return;
    }
    else if(a==="clean"){cleanSelection.clear();cleanup();return}
    else if(a==="cleanConfirm"){
      const list=cleanable().filter(x=>cleanSelection.has(x.id));
      if(!list.length||list.length!==cleanSelection.size){sp.toast("範圍已變更，請重新選取");cleanup();return}
      list.forEach(x=>{x.trash=true;record(x.name+" · 暫存移至回收站")});
      cleanSelection.clear();sp.close();sp.toast("已移入回收站，資料可還原");
    }
    else if(a==="folder"){folder(id);return}
    else if(a==="dupReview"){
      const x=duplicateCandidate(id);if(!x){duplicates();return}
      sp.dialog("確認移入回收站",`<p>${esc(x.name)} #${x.id} · ${esc(fingerprint(x))}</p>
        <p class="muted">至少保留一份相同內容。此份可在回收站還原。</p>
        ${btn("確認移入回收站","dupConfirm",x.id)}${btn("返回","duplicates")}`);return
    }
    else if(a==="dupConfirm"){
      const x=duplicateCandidate(id);
      if(x){x.trash=true;record(x.name+" · 重複項目移至回收站");selected.delete(x.id);if(focusId===x.id)focusId=0;sp.toast("已移至回收站，可還原")}
      else sp.toast("此項已無法移除，請保留至少一份");
      sp.render();duplicates();return
    }
    else if(a==="trash"||a==="restore"){if(f)confirmMove([f],a==="restore");return}
    else if(a==="batch"){confirmMove(selectedFiles());return}
    else if(a==="batchRestore"){confirmMove(selectedFiles().filter(x=>x.trash),true);return}
    else if(a==="confirmTrash"||a==="confirmRestore"){
      const list=id.split(",").map(item).filter(Boolean), restore=a==="confirmRestore";
      if(!list.length||(!restore&&list.some(x=>!canMove(x)))||
        (restore&&list.some(x=>!x.trash||(x.depends||[]).some(d=>!list.some(y=>y.id===d)&&(!item(d)||item(d).trash))))){
        sp.close();sp.toast("相依或保護狀態已變更，請重新審閱");return;
      }
      list.forEach(x=>{x.trash=!restore;record(x.name+" · "+(x.trash?"移至回收站":"已還原"))});
      selected.clear();focusId=0;sp.close();sp.toast("已更新示例檔案");
    }
    else if(a==="check"){const bad=files.filter(f=>!f.trash&&f.damaged&&!repaired.has(f.id));sp.dialog("完整性檢查 · 模擬",`<p>發現 ${bad.length} 個需要修復的示例。已修復者保留原件及副本。</p>${bad.map(f=>btn("修復 "+f.name,"repair",f.id)).join("")}${btn("完成","close")}`);return}
    else if(a==="repair"){
      if(!f||!f.damaged||f.trash)return;
      scenario="success";
      sp.dialog("修復示例副本",'<p>'+esc(f.name)+' 的原件保持不變。修復會建立獨立副本。</p>'+scenarioPicker()+
        btn("確認修復","confirmRepair",f.id)+btn("取消","close"));return;
    }
    else if(a==="confirmRepair"){
      if(simulatedFailure())return;
      if(repairCopy(f)){sp.close();sp.toast("已建立修復副本，原件已保留")}
      else {sp.close();sp.toast("無法建立副本，原件已保留")}
    }
    else if(a==="conflict"){requestConflict(f);return}
    else if(["local","remote","both"].includes(a)){
      const decision=pendingConflict;
      if(!decision||dataStopped()||decision.epoch!==dataEpoch||decision.game!==sp.gameKey()||
        decision.id!==Number(id)||!decision.anchor?.isConnected||!document.getElementById("dialog").open||
        !document.getElementById("dialogBody").contains(b)||!routeAllowed(decision.route)||
        (f?.conflictRoute||"local")!==decision.route) {
        pendingConflict=null;sp.close();sp.toast("同步授權已失效，請重新選擇途徑並授權");return;
      }
      if(f?.conflict){
        if(a==="both"){
          const err=capacity(f.size,f.gameId);if(err){sp.toast(err);return}
          files.push({...f,id:serial++,disk:destination(f.gameId),name:f.name+" · 遠端副本",conflict:false,revision:"遠端版本 3"});
        }
        f.conflict=false;delete f.conflictRoute;f.revision=a==="remote"?"遠端版本 3":"本機版本 2";record("已模擬處理同步衝突");
      }pendingConflict=null;sp.close();sp.toast("已更新示例同步狀態");
    }
    else if(a==="scheduledBackup"){
      if(!s.prefs.autoBackup)return;
      const content=snapshot(sp.gameKey()), bytes=content.reduce((n,x)=>n+x.size,0), err=capacity(bytes,sp.gameKey());
      if(err){sp.toast(err);return}
      const id=serial++;files.push({id,name:"排程備份示例",area:"備份與還原",game:s.game,gameId:sp.gameKey(),disk:destination(sp.gameKey()),ext:".spbackup",size:bytes});
      backupContents.set(id,content);record("已觸發自動備份示例");sp.toast("示例備份已建立");
    }
    else if(a==="scheduledClean"){
      if(!s.prefs.autoClean)return;
      cleanScope="game";const list=cleanable();list.forEach(x=>x.trash=true);
      record("排程清理示例 · "+list.length+" 項");sp.toast("已將 "+list.length+" 項安全暫存移入回收站");
    }
    else if(a==="backgroundSettings"){sp.openSettingsGroup("私隱與安全");return}
    else if(a==="backgroundEvent"){
      if(!s.prefs.optionalCollection||!sp.getGamePref("backgroundLearn")){
        sp.toast("非必要收集已停止，未新增資料");return;
      }
      if(s.phase!=="running"||!s.authorized||!sp.isSourceReady?.()||!sp.validResult?.()||!s.scope.includes("遊戲畫面")){
        sp.toast("任務或來源未獲有效授權，未新增資料");return;
      }
      const id=sp.gameKey(), err=capacity(1,id);if(err){sp.toast(err);return}
      files.push({id:serial++,name:"背景事件示例",area:"學習資料",game:s.game,gameId:id,disk:destination(id),ext:".spdata",size:1});
      record("已新增背景事件示例");sp.toast("已新增記憶體示例");
    }
    else if(a==="backgroundReport"){
      if(!s.prefs.backgroundAnalysis)return;
      const list=files.filter(x=>!x.trash&&x.gameId===sp.gameKey());
      sp.dialog("背景分析摘要 · 模擬",'<p>目前遊戲 · '+esc(s.game)+'</p>'+
        areas.slice(1,8).map(n=>'<p>'+esc(n)+' · '+list.filter(x=>x.area===n).reduce((v,x)=>v+x.size,0)+' MB</p>').join("")+
        '<p class="muted">只統計現有示例，不收集新資料。</p>'+btn("關閉","close"));return;
    }
    else if(a==="backup"||a==="import"){
      scenario="success";
      sp.dialog("確認模擬操作",'<p>'+(a==="backup"?"建立目前遊戲與共用資料的備份":"匯入固定的虛構暮嶺配置封裝")+'。不會存取檔案。</p>'+
        scenarioPicker()+btn("確認",a==="backup"?"makeBackup":"makeImport")+btn("取消","close"));return;
    }
    else if(a==="makeBackup"||a==="makeImport"){
      if(simulatedFailure())return;
      const backup=a==="makeBackup", content=backup?snapshot(sp.gameKey()):[], gameId=backup?sp.gameKey():"game-1";
      const bytes=backup?content.reduce((n,f)=>n+f.size,0):2, err=capacity(bytes,gameId);
      if(err){sp.close();sp.toast(err);return}
      const id=serial++;
      files.push({id,name:backup?"新建示例備份":"匯入示例配置",area:backup?"備份與還原":"配置檔",game:backup?s.game:"暮嶺遠征",gameId,disk:destination(gameId),ext:backup?".spbackup":".spconfig",size:bytes,...(backup?{}:{contentId:"SP-DEMO-CONFIG-001"})});
      if(backup)backupContents.set(id,content);
      record(backup?"已建立模擬備份":"已匯入示例");sp.close();sp.toast("示例操作完成");
    }
    else if(a==="backupRestore"){
      const content=backupContents.get(f?.id);
      if(!f||f.trash||!content){sp.toast("備份內容不可用");return}
      scenario="success";
      sp.dialog("還原備份副本",'<p>'+esc(f.name)+' · '+content.length+' 個示例項目。</p><p class="muted">建立新副本，保留現有資料。任務不會自動恢復。</p>'+
        scenarioPicker()+btn("確認還原","restoreBackup",id)+btn("取消","close"));return;
    }
    else if(a==="restoreBackup"){
      const content=backupContents.get(f?.id);
      if(!f||f.trash||!content){sp.close();sp.toast("備份已不可用");return}
      if(simulatedFailure())return;
      const err=capacity(content.reduce((n,x)=>n+x.size,0),f.gameId);
      if(err){sp.close();sp.toast(err);return}
      const ids=new Map(content.map(x=>[x.id,serial++]));
      content.forEach(x=>files.push({...x,id:ids.get(x.id),disk:destination(f.gameId),name:x.name+" · 還原副本",depends:(x.depends||[]).map(d=>ids.get(d)).filter(Boolean)}));
      record("已建立備份還原副本，任務未啟動");sp.close();sp.toast("備份示例已還原為副本");
    }
    else if(a==="export"){sp.dialog("模擬匯出",`<p>${esc(f?.name||"")} · ${esc(f?.ext||"")} 已準備示例封裝。</p>${btn("完成","close")}`);return}
    else if(a==="storage"){if(sp.openSettingsGroup)sp.openSettingsGroup("資料與儲存");else sp.go("settings");return}
    else if(a==="close"){pendingConflict=null;sp.close();return}
    else return;
    sp.render();
  });
})();
