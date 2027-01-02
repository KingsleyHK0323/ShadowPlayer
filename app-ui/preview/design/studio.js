/* OpenAI-Codex_VS_Designer_02 */
/* OpenAI-Codex_Website02. Sandbox-compatible preview confirmation. */
/* OpenAI-Codex_main_preview_qa. Keep model preferences separate from permission to run. */
(() => {
  "use strict";
  const sp=window.SP, s=sp.state, esc=sp.esc;
  const modules=[
    ["basic","基本資訊"],["control","操作控制"],["mode","控制模式"],["screen","遊戲畫面"],
    ["input","輸入裝置"],["learn","機器學習"],["ai","AI 模型"],["hardware","硬件監控"],
    ["fps","遊戲效能"],["data","資料管理"],["network","網絡"],["activity","活動紀錄"],
    ["privacy","私隱與安全"],["voice","語音控制"],["custom","自訂模組"],["stop","緊急停止"]
  ];
  const base={compact:["basic","control","learn","privacy","stop"],compact2:["basic","activity","privacy","stop"],overlay:["basic","control","privacy","stop"],
    advanced:["learn","hardware","fps","control","privacy","stop"]};
  const defaults={studioLayouts:base,studioGameLayouts:{},studioWindowPlacement:{},studioGamePlacement:{},perGameLayout:false,overlayMode:"Standard",
    studioOpacity:90,studioVertical:false,studioPinned:false,studioSnap:false,studioAutoHide:false,
    studioBorderless:false,studioGlass:false,multiCompact:false,perfMonitor:false,modelSource:"本機",
    advancedDock:"右側",advancedSplit:"60%",liveMode:false,liveHideSensitive:true,liveHidePanels:true,liveCompatible:true};
  Object.entries(defaults).forEach(([k,v])=>{if(!(k in sp.defaults))sp.defaults[k]=v;if(!(k in s.prefs))s.prefs[k]=v});
  let frame=0, zoom=100, preview=true, pausedPreview=false, layers=new Set(["分析區"]),
    period="最近 1 分鐘", captures=0, recording=false, recordContext="", perfTab="總覽",
    aiChoice="略過", recoveryTab="總覽", perfNotice="", inputMode="觀察";
  const overlayOn=()=>Boolean(sp.getGamePref("overlay"));
  const overlayMode=()=>sp.getGamePref("overlayMode");
  const cloudBlocked=()=>s.prefs.offline||s.prefs.noSend||!s.prefs.cloud||sp.permissionDecision?.("cloud")==="deny";
  const aiConfigured=()=>Boolean(s.prefs.ai&&["本機","雲端"].includes(s.prefs.modelSource)&&!(s.prefs.modelSource==="雲端"&&cloudBlocked()));
  const aiAvailable=()=>s.phase!=="emergency"&&aiConfigured();
  const aiPause=()=>s.phase==="emergency"?" · 急停中，推理已暫停":"";
  // The shell invokes this synchronously on global emergency stop.
  sp.onEmergency=()=>{
    recording=false;captures=0;frame=0;preview=false;pausedPreview=true;replayPending=null;
    s.prefs.liveMode=false;compareReplay=false;aiNotice="";clearDrag();
    invalidateLocalContext();
  };
  const label=k=>modules.find(m=>m[0]===k)?.[1]||k;
  const btn=(t,a,kind="secondary",key="",disabled=false)=>`<button class="${kind}" data-studio="${esc(a)}" data-studio-key="${esc(key)}" data-focus="studio-${esc(a+"-"+key)}" ${disabled?"disabled":""}>${esc(t)}</button>`;
  const go=(t,route)=>`<button class="secondary" data-go="${esc(route)}">${esc(t)}</button>`;
  const title=(k,t,d)=>`<div class="st3-heading"><div class="eyebrow">${esc(k)}</div><h1>${esc(t)}</h1><p class="muted">${esc(d)}</p></div>`;
  const card=(t,b)=>`<section class="card st3-card"><h2>${esc(t)}</h2>${b}</section>`;
  const chip=t=>`<span class="chip">${esc(t)}</span>`;
  const actions=b=>`<div class="st3-actions">${b}</div>`;
  const phase={ready:"示範待續",recording:"示範錄製中",training:"訓練中",trained:"訓練完成",tested:"測試完成",
    running:"控制執行中",paused:"已暫停",taken:"玩家已接管",stopped:"已停止",emergency:"緊急停止"};
  const status=()=>phase[s.phase]||s.phase;
  const sourceReady=()=>Boolean(sp.isSourceReady?.()&&sp.sourceKey?.());
  const screenAllowed=()=>sourceReady()&&s.scope.includes("遊戲畫面")&&!["emergency","paused","taken"].includes(s.phase)&&
    (s.phase!=="running"||(s.authorized&&sp.validResult?.()));
  const layerAllowed=k=>screenAllowed()&&(k==="鍵盤"?s.scope.includes("鍵盤操作"):k==="滑鼠軌跡"?s.scope.includes("滑鼠視角"):k==="分析區");
  const canResume=()=>s.phase==="paused"&&(
    (["recording","training"].includes(s.pausedFrom)&&!s.trainingFailed&&sourceReady()&&s.scope.includes("遊戲畫面")&&
      (!recording||recordContext===captureContext()))||
    (s.authorized&&sourceReady()&&sp.validResult?.()));
  const progress=()=>`<div class="st3-line"><span class="muted">示範樣本</span><strong>${s.samples} / 50</strong></div><div class="st3-track" role="progressbar" aria-label="示範樣本" aria-valuemin="0" aria-valuemax="50" aria-valuenow="${s.samples}"><i style="width:${Math.min(100,s.samples*2)}%"></i></div>`;
  const control=()=>actions(
    btn("暫停","pause","secondary","",!["running","recording","training"].includes(s.phase))+
    btn("恢復","resume","primary","",!canResume())+
    btn(s.phase==="taken"?"交還控制":"手動接管",s.phase==="taken"?"return":"takeover","secondary","",!["running","taken"].includes(s.phase))+
    btn("停止任務","stop","secondary","",!["running","recording","training","paused","tested"].includes(s.phase))+
    btn("緊急停止","emergency","danger"));
  const css=`
    .st3-heading{display:grid;gap:4px;margin-bottom:16px}
    .st3-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
    .st3-two{display:grid;grid-template-columns:minmax(0,1.65fr) minmax(220px,.85fr);gap:12px;align-items:start}
    .st3-stack,.st3-card{display:grid;gap:12px;min-width:0}
    .st3-card h2{font-size:19px}.st3-actions,.st3-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
    .st3-line{justify-content:space-between}.st3-track{height:7px;border-radius:8px;background:var(--line);overflow:hidden}
    .st3-track i{display:block;height:100%;background:var(--accent);border-radius:8px}
    .st3-scene{position:relative;isolation:isolate;overflow:hidden;min-height:245px;border:1px solid var(--line);border-radius:12px;background:#233849}
    .st3-scene .landscape{position:absolute;inset:0;width:100%;height:100%;z-index:-1}
    .st3-scene-label,.st3-vision{position:absolute;background:#14232fe8;color:#edf4fa;border-radius:6px;padding:5px 9px;font-size:12px}
    .st3-scene-label{top:10px;left:10px}.st3-vision{bottom:10px;left:10px}
    .st3-box{position:absolute;border:2px solid #79e1e4;background:#79e1e414;left:69%;top:35%;width:13%;height:30%}
    .st3-box span{position:absolute;bottom:100%;left:-2px;white-space:nowrap;background:#16353e;color:#c5ffff;padding:3px 6px;font-size:11px}
    .st3-trace{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
    .st3-stat{padding:14px;border:1px solid var(--line);border-radius:10px;background:var(--raised);display:grid;gap:4px}
    .st3-stat strong{font-size:clamp(23px,2.8vw,36px);line-height:1.2;font-variant-numeric:tabular-nums}
    .st3-chart{width:100%;display:block;background:var(--raised);border:1px solid var(--line);border-radius:9px}
    .st3-row{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:8px 0;border-bottom:1px solid var(--line)}
    .st3-select{font:inherit;color:var(--text);background:var(--raised);border:1px solid var(--line);border-radius:8px;padding:7px;max-width:100%}
    .st3-module{border:1px solid var(--line);border-radius:9px;background:var(--raised);padding:12px;display:grid;gap:8px;min-width:0}
    .st3-mini{max-width:520px;margin:auto;border:1px solid var(--line);border-radius:12px;overflow:hidden;box-shadow:var(--shadow)}
    .st3-bar{background:var(--raised);padding:10px 14px;display:flex;justify-content:space-between;align-items:center;gap:8px}
    .st3-overlay{background:#14232fed;color:#eaf2f8;border:1px solid #74cbd0;border-radius:10px;padding:12px;display:grid;gap:8px;max-width:360px}
    .st3-overlay .st3-module{background:#223441;border-color:#405766;color:#eaf2f8}
    .st3-overlay .muted{color:#a9becb}.st3-overlay .st3-track{background:#405766}
    .st3-overlay{max-height:90%;overflow:auto;max-width:min(360px,90%)}
    .st3-overlay[data-density=Mini] .st3-module{padding:6px;gap:4px}
    .st3-overlay[data-density=Advanced] .st3-module{padding:14px;gap:10px}
    .st3-overlay[data-glass=true]{background:#14232fbb;backdrop-filter:blur(10px)}
    .st3-overlay[data-snap=true]{right:auto!important;left:10px}
    .st3-workspace{display:grid;gap:12px;align-items:start}
    .st3-workspace[data-dock=浮動]>.card:last-child{border:1px solid var(--accent);box-shadow:var(--shadow)}
    @media(min-width:1051px){
      .st3-workspace[data-split="40%"]{grid-template-columns:minmax(0,2fr) minmax(0,3fr)}
      .st3-workspace[data-split="50%"]{grid-template-columns:repeat(2,minmax(0,1fr))}
      .st3-workspace[data-split="60%"]{grid-template-columns:minmax(0,3fr) minmax(0,2fr)}
      .st3-workspace[data-split="70%"]{grid-template-columns:minmax(0,7fr) minmax(0,3fr)}
      .st3-workspace[data-dock=左側]>.card:last-child{order:-1}
    }
    .st3-scene .landscape{transform:scale(var(--st3-zoom,1));transform-origin:75% 50%}
    .st3-editor{display:grid;gap:7px}.st3-editor button{font-size:12px}
    .st3-editor [draggable=true]{cursor:grab}.st3-editor [draggable=true]:active{cursor:grabbing}
    .st3-editor [data-drop-target=true]{outline:2px solid var(--accent);outline-offset:2px}
    .st3-live-pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr));gap:8px}
    .st3-live-pair .st3-scene{min-height:130px}
    .st3-track-grid{display:grid;gap:5px;overflow:auto}
    .st3-track-line{display:flex;align-items:center;gap:8px;min-width:max-content;padding:5px;background:var(--raised);border-radius:6px}
    .st3-track-line span:first-child{min-width:78px}.st3-track-line button{min-width:25px;padding:3px}
    .st3-compact-body{display:grid;gap:10px;padding:12px}
    .st3-mini[data-width="窄"]{max-width:330px}.st3-mini[data-width="寬"]{max-width:720px}
    .st3-mini[data-borderless=true]{border-color:transparent}
    .st3-window-map{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px;padding:8px;border:1px solid var(--line);border-radius:8px}
    .st3-window-map>div{min-height:44px;background:var(--raised);padding:5px;border-radius:5px;display:flex;gap:4px;align-items:center;flex-wrap:wrap}
    .st3-mini .st3-compact-body{grid-template-columns:repeat(2,minmax(0,1fr))}
    .st3-mini[data-vertical=true] .st3-compact-body{grid-template-columns:1fr}
    .st3-replay-timeline{display:flex;gap:4px;align-items:end;min-height:50px;padding:8px;background:var(--raised);border:1px solid var(--line);border-radius:8px;overflow:auto}
    .st3-replay-timeline[data-zoom="150%"] button{min-width:45px}
    .st3-replay-timeline[data-zoom="200%"] button{min-width:65px}
    .st3-replay-timeline button{flex:1;min-width:12px;padding:0;height:25px;border-radius:4px;background:var(--line)}
    .st3-replay-timeline button[aria-current=true]{background:var(--accent);color:var(--ink)}
    .st3-replay-form{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
    .st3-replay-tracks{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:6px}
    .st3-replay-tracks label{display:flex;gap:6px;align-items:center;padding:6px;background:var(--raised);border-radius:6px}
    @media(max-width:1050px){.st3-two{grid-template-columns:minmax(0,1fr)}}
    @media(max-width:700px){.st3-grid,.st3-mini .st3-compact-body{grid-template-columns:1fr}.st3-scene{min-height:160px}.st3-card{padding:12px}.st3-heading{margin-bottom:8px}}
  `;
  const style=document.createElement("style");style.textContent=css;document.head.appendChild(style);
  function chart(){
    const pts=[[35,131],[75,118],[115,108],[155,91],[195,98],[235,73],[275,64],[315,57],[355,48],[395,39]];
    return `<svg class="st3-chart" viewBox="0 0 420 170" role="img" aria-label="示例學習成功率由 20% 上升至 84%">
      ${[20,55,90,125].map((y,i)=>`<path d="M35 ${y}H400" stroke="var(--line)"/><text x="29" y="${y+4}" font-size="10" text-anchor="end" fill="var(--muted)">${100-i*25}</text>`).join("")}
      <polygon points="35,145 ${pts.map(p=>p.join(",")).join(" ")} 395,145" fill="var(--accent)" opacity=".14"/>
      <polyline points="${pts.map(p=>p.join(",")).join(" ")}" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-linejoin="round"/>
      <text x="35" y="160" font-size="10" fill="var(--muted)">第 1 輪</text><text x="398" y="160" text-anchor="end" font-size="10" fill="var(--muted)">第 13 輪</text></svg>`;
  }
  function layout(kind){
    const per=s.prefs.studioGameLayouts?.[sp.gameKey()]?.[kind];
    return s.prefs.perGameLayout&&per?per:(s.prefs.studioLayouts?.[kind]||base[kind]);
  }
  function saveLayout(kind,arr){
    if(s.prefs.perGameLayout){
      const id=sp.gameKey(), all={...s.prefs.studioGameLayouts}, game={...all[id]};game[kind]=arr;all[id]=game;setGameLayout("studioGameLayouts",all);
    }else sp.set("studioLayouts",{...s.prefs.studioLayouts,[kind]:arr});
  }
  function setGameLayout(key,value){
    const n=s.history.length;sp.set(key,value);if(s.history.length>n)s.history.at(-1).gameId=sp.gameKey();
  }
  const placementDefaults=kind=>({position:kind==="compact"?"左上":"右下",width:"標準",vertical:false,pinned:false,borderless:false});
  function placement(kind){
    const saved=s.prefs.perGameLayout?s.prefs.studioGamePlacement?.[sp.gameKey()]?.[kind]:null;
    return {...placementDefaults(kind),...(saved||s.prefs.studioWindowPlacement?.[kind]||{})};
  }
  function savePlacement(kind,patch){
    const value={...placement(kind),...patch};
    if(s.prefs.perGameLayout){
      const id=sp.gameKey(), all={...s.prefs.studioGamePlacement};
      all[id]={...all[id],[kind]:value};setGameLayout("studioGamePlacement",all);
    }else sp.set("studioWindowPlacement",{...s.prefs.studioWindowPlacement,[kind]:value});
  }
  let activeCompact="compact";
  function windowMap(){
    return '<div class="st3-window-map" aria-label="精簡視窗位置示意">'+["左上","右上","左下","右下"].map(pos=>
      '<div><span class="muted small">'+pos+'</span>'+["compact","compact2"].filter(k=>(k==="compact"||s.prefs.multiCompact)&&placement(k).position===pos)
        .map(k=>chip(k==="compact"?"視窗 1":"視窗 2")).join("")+'</div>').join("")+'</div>';
  }
  function compactWindow(kind){
    const p=placement(kind), n=kind==="compact"?"精簡視窗 1":"精簡視窗 2";
    return '<section class="st3-mini" data-width="'+esc(p.width)+'" data-vertical="'+p.vertical+'" data-borderless="'+p.borderless+'">'+
      '<div class="st3-bar"><strong>'+n+'</strong>'+chip(p.position+' · '+(p.pinned?"置頂 · ":"")+status())+'</div>'+
      '<div class="st3-compact-body">'+previewMods(kind)+'</div></section>';
  }
  function placementEditor(kind){
    const p=placement(kind);
    const select=(key,label,opts)=>'<label>'+label+' <select class="st3-select" data-studio-select="placement" data-window-kind="'+kind+'" data-placement-key="'+key+'" data-focus="studio-'+kind+'-'+key+'">'+
      opts.map(x=>'<option '+(p[key]===x?"selected":"")+'>'+x+'</option>').join("")+'</select></label>';
    return card("視窗位置與外觀",'<p class="muted">兩個精簡視窗各自配置，與懸浮面板獨立。</p>'+
      select("position","位置",["左上","右上","左下","右下"])+select("width","寬度",["窄","標準","寬"])+
      actions(btn(p.vertical?"改為橫向":"改為直向","windowVertical","secondary",kind)+
        btn(p.pinned?"取消置頂":"置頂示意","windowPin","secondary",kind)+
        btn(p.borderless?"顯示邊框":"無邊框示意","windowBorder","secondary",kind)+btn("重設此視窗位置","windowReset","secondary",kind)));
  }
  function mod(k){
    let body="";
    if(k==="basic")body=`<strong>${esc(s.game)}</strong><span class="muted">${esc(s.target)} · ${esc(status())}</span>`;
    else if(k==="control")body=control();
    else if(k==="stop")body=btn("緊急停止","emergency","danger");
    else if(k==="learn")body=progress();
    else if(k==="hardware")body=`<span class="muted">CPU 18% · 記憶體 1.2 GB · 示例</span>`;
    else if(k==="fps")body=`<strong>60 FPS</strong><span class="muted">畫格時間 16.7 ms · 示例</span>`;
    else if(k==="ai")body=aiConfigured()?`<span>選配已開啟 · ${esc(s.prefs.modelSource)}${aiPause()}</span>`:`<span class="muted">AI 選配關閉或受私隱限制</span>${go("查看選配","ai")}`;
    else if(k==="privacy")body=`<span>${s.prefs.mask?"敏感資料已遮罩":"遮罩已關閉"}</span><span class="muted">${s.prefs.offline||s.prefs.noSend?"禁止對外傳輸":"傳輸須個別授權"}</span>`;
    else if(k==="data")body=go("開啟資料中心","data");
    else if(k==="mode")body=`<span>${esc(inputMode)}</span>${go("監控控制","monitor")}`;
    else if(k==="screen")body=go("檢視遊戲畫面","monitor");
    else if(k==="voice")body=`<span>${s.prefs.voice?"語音偏好開啟":"語音控制關閉"}</span>${go("語音設定","settings")}`;
    else if(k==="network")body=`<span>${s.prefs.offline||s.prefs.noSend?"對外傳輸已禁止":"未連線 · 模擬"}</span>`;
    else if(k==="input")body=`<span>鍵盤：W · 滑鼠：視角 · 控制器：未連接</span>`;
    else if(k==="activity")body=`<span class="muted">目前狀態 · ${esc(status())}</span>`;
    else if(k==="custom")body=`<span class="muted">自訂示例 · 山脊路線進度</span>${progress()}`;
    return `<section class="st3-module"><strong>${esc(label(k))}</strong>${body}</section>`;
  }
  function previewMods(kind){return `<div class="st3-stack">${layout(kind).map(mod).join("")}</div>`}
  function editor(kind){
    const arr=layout(kind);
    return card("編排功能模組",`<p class="muted">各視窗獨立排列。緊急停止及必要私隱狀態持續保留。</p>
      <div class="st3-editor">${arr.map((k,i)=>`<div class="st3-row" draggable="true" data-studio-drag="${esc(kind+":"+k)}"><strong>${esc(label(k))}</strong>${actions(
        btn("上移","up","secondary",kind+":"+k,i===0)+btn("下移","down","secondary",kind+":"+k,i===arr.length-1)+
        btn("移除","remove","secondary",kind+":"+k,["stop","privacy"].includes(k)))}</div>`).join("")}</div>
      ${actions(modules.filter(([k])=>!arr.includes(k)).map(([k,n])=>btn("加入 "+n,"add","secondary",kind+":"+k)).join("")+btn("重設佈局","reset","secondary",kind))}
      <p class="muted small">拖曳同一佈局內的模組以排序。鍵盤可使用上移及下移按鈕。</p>`);
  }
  // Only internal module identifiers may be moved within the same layout.
  let draggedModule=null;
  function clearDrag(){
    draggedModule=null;document.querySelectorAll("[data-drop-target]").forEach(el=>el.removeAttribute("data-drop-target"));
  }
  document.addEventListener("dragstart",e=>{
    const row=e.target.closest("[data-studio-drag]");if(!row)return;
    const [kind,key]=row.dataset.studioDrag.split(":");
    if(!Object.hasOwn(base,kind)||!layout(kind).includes(key)){e.preventDefault();return}
    draggedModule={kind,key};if(e.dataTransfer){e.dataTransfer.effectAllowed="move";e.dataTransfer.setData("text/plain",key)}
  });
  document.addEventListener("dragover",e=>{
    const row=e.target.closest("[data-studio-drag]");if(!row||!draggedModule)return;
    const [kind,key]=row.dataset.studioDrag.split(":");if(kind!==draggedModule.kind||!layout(kind).includes(key))return;
    e.preventDefault();document.querySelectorAll("[data-drop-target]").forEach(el=>el.removeAttribute("data-drop-target"));
    row.dataset.dropTarget="true";if(e.dataTransfer)e.dataTransfer.dropEffect="move";
  });
  document.addEventListener("drop",e=>{
    const row=e.target.closest("[data-studio-drag]");if(!row||!draggedModule)return;
    const [kind,key]=row.dataset.studioDrag.split(":");
    if(kind!==draggedModule.kind){clearDrag();return}
    const arr=[...layout(kind)],from=arr.indexOf(draggedModule.key),to=arr.indexOf(key);
    e.preventDefault();clearDrag();if(from<0||to<0||from===to)return;
    arr.splice(to,0,arr.splice(from,1)[0]);saveLayout(kind,arr);sp.toast("已調整模組順序");
  });
  document.addEventListener("dragend",clearDrag);
  // Illustrations are local vectors; the selected game identity chooses the scene.
  function sceneArt(id){
    const game=sp.gameKey(), name=String(id).replace(/[^a-zA-Z0-9]/g,"");
    if(game!=="game-2"&&game!=="game-3")return sp.land(name);
    const sky=name+"Sky", glow=name+"Glow", space=game==="game-2";
    let art='<svg class="landscape" viewBox="0 0 1200 430" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><defs>'+
      '<linearGradient id="'+sky+'" x2="0" y2="1"><stop stop-color="'+(space?"#101b36":"#396575")+'"/>'+
      '<stop offset=".62" stop-color="'+(space?"#475b8a":"#a5b99c")+'"/><stop offset="1" stop-color="#304c60"/></linearGradient>'+
      '<linearGradient id="'+glow+'" x2="1" y2="1"><stop stop-color="#a6e4e3"/><stop offset="1" stop-color="#52738a"/></linearGradient></defs>'+
      '<rect width="1200" height="430" fill="url(#'+sky+')"/>';
    if(space){
      for(let i=0;i<110;i++)art+='<circle cx="'+((i*137+47)%1200)+'" cy="'+((i*71+11)%248)+'" r="'+(i%5===0?2:1)+'" fill="#dce9f8" opacity=".72"/>';
      art+='<circle cx="887" cy="118" r="68" fill="#698ca7"/><path d="M800 132 Q884 89 972 108 Q1000 122 940 140 Q854 162 801 142Z" fill="#9aabc4" opacity=".75"/>'+
        '<path d="M0 324 174 272 327 300 478 251 637 279 776 225 1000 272 1200 234V430H0Z" fill="#273d59"/>'+
        '<g stroke="#293e55" stroke-width="5"><path d="m649 291 155-47 220 16 118 48-146 36-237-9Z" fill="#50667b"/>'+
        '<path d="m723 276 64-39 207 11 72 38-117 21-175-9Z" fill="url(#'+glow+')"/>'+
        '<path d="m821 245 18-52 87-8 46 61-89 16Z" fill="#728da1"/>'+
        '<path d="m846 212 75-9 22 29-85 10Z" fill="#a9e2e5"/>'+
        '<path d="m694 309 109 31 194 9 142-36-12 24-132 42-211-17-90-32Z" fill="#354b64"/></g>'+
        '<path d="m790 337 197 15 105-24" stroke="#8edfe6" stroke-width="4" fill="none"/><path d="M0 393 233 368 439 385 596 353 811 389 1200 363V430H0Z" fill="#1b3047"/>';
    }else{
      art+='<circle cx="930" cy="99" r="35" fill="#f8d6a1"/><path d="M0 229 122 183 245 215 377 166 491 195 637 153 793 201 927 162 1087 194 1200 164V430H0Z" fill="#718b79"/>'+
        '<path d="M0 270 139 236 257 252 379 217 513 237 662 207 832 231 980 204 1200 231V430H0Z" fill="#496e63"/>'+
        '<g stroke="#375e5b" stroke-width="5"><path d="M603 318 671 230 885 211 1049 260 1090 326 837 360Z" fill="#81aaa0" fill-opacity=".76"/>'+
        '<path d="m671 230 166 93 212-63M837 323v37M603 318l234 42 253-34M720 257l-20 73m79-43-4 56m104-42 11 50m52-68 21 57" fill="none"/>'+
        '<path d="M671 230q34-65 95-21l73 45q41-67 100-21l110 27" fill="none"/></g>'+
        '<path d="M0 333 136 294 287 317 430 288 603 336 748 358 910 345 1087 318 1200 301V430H0Z" fill="#355d51"/>'+
        '<path d="M362 430q95-61 242-70t240-8l-66 35q-169 7-245 43Z" fill="#8db4b2"/>';
      for(let i=0;i<65;i++){const x=(i*97+13)%1200,y=365+(i*43)%66,h=9+i%15;
        art+='<path d="M'+x+' '+y+'q-8 -'+h+' 0 -'+(h+5)+'q9 8 5 '+(h+5)+'Z" fill="'+(i%3?"#527e62":"#b1a57a")+'"/>';}
    }
    return art+'</svg>';
  }
  function scene(id){
    return `<div class="st3-scene" style="--st3-zoom:${zoom/100}">${sceneArt(id)}<span class="st3-scene-label">${esc(s.game)} · 畫面示例</span>
      ${layers.has("分析區")&&layerAllowed("分析區")?`<div class="st3-box"><span>示例辨識區 · 94%</span></div>`:""}
      ${layers.has("滑鼠軌跡")&&layerAllowed("滑鼠軌跡")?`<svg class="st3-trace" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><path d="M20 80 32 65 48 69 63 48 75 42" fill="none" stroke="#79e1e4" stroke-width="1" stroke-dasharray="2 1"/></svg>`:""}
      ${layers.has("鍵盤")&&layerAllowed("鍵盤")?`<span class="st3-scene-label" style="top:10px;left:auto;right:10px">W · Shift · 示例</span>`:""}
      <span class="st3-vision">${pausedPreview?"畫面已暫停":"模擬畫格"} · ${frame+1} · ${zoom}% ${s.prefs.mask?"· 已遮罩":""}</span></div>`;
  }
  function livePreview(){
    const on=s.prefs.liveMode, compatible=s.prefs.liveCompatible;
    const pane=(after)=>'<div><strong>'+(after?"直播輸出後 · 示例":"直播處理前 · 示例")+'</strong>'+
      '<div class="st3-scene">'+sceneArt(after?"studioLiveAfter":"studioLiveBefore")+
      '<span class="st3-scene-label">'+(after&&s.prefs.liveHideSensitive?"帳戶 · 已遮罩":"虛構帳戶 A-17")+'</span>'+
      (!(after&&s.prefs.liveHidePanels)?'<span class="st3-vision">控制面板 · '+esc(status())+'</span>':"")+'</div></div>';
    return card("直播隱藏示意",'<p class="muted">只比較虛構畫面，不會直播或擷取。隱藏面板不影響緊急停止。</p>'+
      actions(btn(on?"關閉直播示意":"開啟直播示意","liveToggle"))+
      (on?'<label><input type="checkbox" data-studio-select="liveHideSensitive" data-focus="studio-live-sensitive" '+(s.prefs.liveHideSensitive?"checked":"")+'> 隱藏敏感標籤</label>'+
      '<label><input type="checkbox" data-studio-select="liveHidePanels" data-focus="studio-live-panels" '+(s.prefs.liveHidePanels?"checked":"")+'> 隱藏控制面板</label>'+
      '<label>模擬相容性 <select class="st3-select" data-studio-select="liveCompatible" data-focus="studio-live-compatible"><option value="yes" '+(compatible?"selected":"")+'>支援遮罩</option><option value="no" '+(!compatible?"selected":"")+'>不支援遮罩</option></select></label>'+
      (!screenAllowed()?'<p class="muted">請先確認畫面來源及範圍。</p>'+go("確認範圍","learn"):
      '<div class="st3-live-pair">'+pane(false)+(compatible?pane(true):'<div role="status"><strong>相容性不足</strong><p>無法保證輸出遮罩。請停用直播示意或改用支援的來源。</p></div>')+'</div>'):""));
  }
  const modal=(t,body)=>sp.dialog(t,`<div class="st3-stack">${body}${actions(btn("緊急停止","emergency","danger")+`<button class="secondary" data-sp="close">關閉</button>`)}</div>`);
  // Replay projects and their edit history stay in memory and never acquire devices.
  const replayProjects=new Map();
  const replayTracks=["遊戲畫面","鍵盤操作","滑鼠視角","控制權","辨識結果","獎勵","AI 推理","效能","音訊","麥克風"];
  let replayMode="手動", replayTracksSelected=new Set(["遊戲畫面"]), replaySpeed="1×", replayZoom="100%", replayPending=null, replayLoop=false, slowTick=false;
  let replayTrack="遊戲畫面", replayMarkType="人工標註", replayPlayback="視覺回放", compareReplay=false, replayStepPending=null;
  const markTypes=["實錄","人工標註","模型推測","未知"];
  const playbackModes=["視覺回放","練習模擬","操作回放"];
  let oldReadKeys=[], oldReadPending=null;
  const generations=new Map();
  function invalidateLocalContext(){
    const id=sp.gameKey();generations.set(id,(generations.get(id)||0)+1);
    recording=false;replayPending=null;replayStepPending=null;versionPending=null;
  }
  // Preserve the workspace owner's stop handler and cancel this view's pending work too.
  const haltWorkspace=sp.haltWorkspace;
  sp.haltWorkspace=()=>{
    try{haltWorkspace?.()}finally{
      clearPendingStudio();invalidateLocalContext();preview=false;pausedPreview=true;
      s.prefs.liveMode=false;clearDrag();
    }
  };
  const replayKey=()=>JSON.stringify([sp.gameKey(),s.target,[...s.scope].sort(),generations.get(sp.gameKey())||0,sp.sourceKey?.()||""]);
  const captureContext=()=>JSON.stringify([replayKey(),sp.sourceKey?.()||s.result?.sourceKey||"confirmed"]);
  const clone=x=>JSON.parse(JSON.stringify(x));
  function project(){
    const key=replayKey();
    if(!replayProjects.has(key))replayProjects.set(key,{doc:{frames:[],cursor:0,start:0,end:0,notes:[],weight:1,offsets:{}},undo:[],redo:[],versions:[]});
    return replayProjects.get(key);
  }
  function editReplay(fn){
    const p=project();p.undo.push(clone(p.doc));p.redo=[];fn(p.doc);
  }
  function replayAllowed(){
    return Boolean(s.components?.replay&&screenAllowed()&&!["paused","taken","emergency","recording","training"].includes(s.phase)&&
      !s.pausedFrom&&(s.phase!=="running"||(s.authorized&&sp.validResult?.())));
  }
  function tracksAllowed(){
    return [...replayTracksSelected].every(t=>(!["遊戲畫面","鍵盤操作","滑鼠視角"].includes(t)||s.scope.includes(t))&&
      !(t==="AI 推理"&&(s.prefs.offline||s.prefs.noSend)));
  }
  const replayTracksIn=d=>[...new Set(d.frames.flat())];
  const operationReplayAllowed=d=>s.phase==="running"&&s.authorized&&screenAllowed()&&sp.validResult?.()&&
    replayTracksIn(d).some(t=>["鍵盤操作","滑鼠視角"].includes(t))&&
    replayTracksIn(d).every(t=>t==="鍵盤操作"?s.scope.includes("鍵盤操作"):t==="滑鼠視角"?s.scope.includes("滑鼠視角"):true);
  function replayTrackView(d){
    const tracks=replayTracksIn(d);if(!tracks.includes(replayTrack)&&replayTrack!=="所有軌道")replayTrack=tracks[0]||"遊戲畫面";
    return '<h3>跨軌標記與偏移</h3><div class="st3-track-grid">'+tracks.map((t,j)=>
      '<div class="st3-track-line"><span>'+esc(t)+'</span>'+d.frames.map((f,i)=>{
        const sourceFrame=i-(d.offsets?.[t]||0), marks=d.notes.filter(n=>n.frame===sourceFrame&&(!n.track||n.track===t||n.track==="所有軌道"));
        const present=sourceFrame>=0&&sourceFrame<d.frames.length&&d.frames[sourceFrame].includes(t);
        return '<button class="secondary" data-studio="replayJump" data-studio-key="'+i+'" data-focus="replay-track-'+j+'-'+i+'" aria-label="'+esc(t)+' 畫格 '+(i+1)+(marks.length?' 有標記':'')+'">'+(marks.length?'●':present?sourceFrame+1:'·')+'</button>';
      }).join("")+'</div>').join("")+'</div>'+
      '<label>編輯軌道 <select class="st3-select" data-replay="editTrack" data-focus="replay-edit-track">'+[...tracks,"所有軌道"].map(t=>'<option '+(t===replayTrack?"selected":"")+'>'+esc(t)+'</option>').join("")+'</select></label>'+
      '<label>標記來源 <select class="st3-select" data-replay="markType" data-focus="replay-mark-type">'+markTypes.map(t=>'<option '+(t===replayMarkType?"selected":"")+'>'+t+'</option>').join("")+'</select></label>'+
      '<label>軌道偏移 <select class="st3-select" data-replay="offset" data-focus="replay-offset" '+(replayTrack==="所有軌道"?"disabled":"")+'>'+[-3,-2,-1,0,1,2,3].map(n=>'<option '+((d.offsets?.[replayTrack]||0)===n?"selected":"")+'>'+n+'</option>').join("")+'</select></label>'+
      '<p class="muted">偏移以畫格為單位，原始畫格保留。模型推測為人工選擇的示例標記。</p>';
  }
  function replayView(){
    if(!s.components?.replay){
      modal("Replay Studio · 回放工作室",'<p>此元件為選配。安裝後不會自動錄影或授權任何軌道。</p>'+go("前往元件管理","components"));return;
    }
    const p=project(), d=p.doc, n=d.frames.length;
    modal("Replay Studio · 回放工作室",
      '<p class="muted">非破壞式記憶體示例 · '+esc(s.game)+' / '+esc(s.target)+' · 不存取裝置。</p>'+
      '<div class="st3-replay-form"><label>錄影方式 <select class="st3-select" data-replay="mode" data-focus="replay-mode">'+
      ["手動","自動事件","循環","只記操作"].map(x=>'<option '+(x===replayMode?"selected":"")+'>'+x+'</option>').join("")+'</select></label></div>'+
      '<div class="st3-replay-tracks">'+replayTracks.map((t,i)=>'<label><input type="checkbox" data-replay="track" data-track="'+i+'" data-focus="replay-track-'+i+'" '+
        (replayTracksSelected.has(t)?"checked":"")+'> '+esc(t)+'</label>').join("")+'</div>'+
      '<p class="muted">每條軌道均需本次確認。鍵盤與滑鼠另須在遊戲範圍授權。暫停、接管及急停時不可錄製。</p>'+
      actions(btn("模擬新增片段","replayCapture","primary","",!replayAllowed())+btn("載入固定示例","replayLoad","secondary","",s.phase==="emergency")+
        btn("讀取同遊戲舊回放","replayOld","secondary","",s.phase==="emergency"))+
      '<h3>多軌時間線</h3>'+(n?
        '<div class="st3-replay-timeline" data-zoom="'+esc(replayZoom)+'" aria-label="示例畫格">'+d.frames.map((_,i)=>'<button aria-label="畫格 '+(i+1)+'" aria-current="'+(i===d.cursor)+'" data-studio="replayFrame" data-studio-key="'+i+'" data-focus="replay-frame-'+i+'">'+(i+1)+'</button>').join("")+'</div>'+
        '<p>畫格 '+(d.cursor+1)+' / '+n+' · 範圍 '+(d.start+1)+'–'+(d.end+1)+' · '+esc(d.frames[d.cursor]?.join("、")||"")+'</p>'+
        '<div class="st3-replay-form"><label>速度 <select class="st3-select" data-replay="speed" data-focus="replay-speed">'+
          ["0.5×","1×","2×"].map(x=>'<option '+(x===replaySpeed?"selected":"")+'>'+x+'</option>').join("")+'</select></label>'+
        '<label>縮放 <select class="st3-select" data-replay="zoom" data-focus="replay-zoom">'+
          ["100%","150%","200%"].map(x=>'<option '+(x===replayZoom?"selected":"")+'>'+x+'</option>').join("")+'</select></label></div>'+
        actions(btn("上一幀","replayPrev","secondary","",d.cursor<=d.start&&!replayLoop)+btn("下一幀","replayNext","secondary","",d.cursor>=d.end&&!replayLoop)+btn(replayLoop?"關閉循環":"循環預覽","replayLoop")+
          btn("起點設為此幀","replayStart","secondary","",d.cursor>d.end)+btn("終點設為此幀","replayEnd","secondary","",d.cursor<d.start))+
        '<p class="muted">縮放 '+esc(replayZoom)+' · 速度 '+esc(replaySpeed)+' · 原始畫格保留</p>'+
        '<label>回放模式 <select class="st3-select" data-replay="playback" data-focus="replay-playback">'+playbackModes.map(x=>'<option '+(x===replayPlayback?"selected":"")+'>'+x+'</option>').join("")+'</select></label>'+
        '<p class="muted">'+(replayPlayback==="操作回放"?"操作回放需當前目標的有效測試及控制授權，並手動執行示例一步。":replayPlayback==="練習模擬"?"僅在示例中預演，不會向遊戲輸入。":"只檢視畫格，不會向遊戲輸入。")+'</p>'+
        btn("執行示例一步","replayStep","secondary","",replayPlayback==="操作回放"&&!operationReplayAllowed(d))+
        replayTrackView(d)+
        '<label>此幀註解 <input class="st3-select" maxlength="80" data-replay="note" data-focus="replay-note" placeholder="輸入註解"></label>'+
        actions(btn("加入註解","replayNote")+btn("加入書籤","replayBookmark")+btn("剪取並附加範圍","replayMerge","secondary","",d.frames.length>=24))+
        '<label>片段權重 <select class="st3-select" data-replay="weight" data-focus="replay-weight">'+
          [1,2,3].map(x=>'<option '+(d.weight===x?"selected":"")+'>'+x+'</option>').join("")+'</select></label>'+
        '<p>註解 '+d.notes.length+' 筆 · 版本 '+p.versions.length+'</p>'+
        d.notes.map((n,i)=>'<div class="st3-row"><span class="muted">畫格 '+(n.frame+1)+' · '+esc(n.track||"所有軌道")+' · '+esc(n.type||"人工標註")+' · '+esc(n.text)+'</span>'+btn("套用所有軌","replaySpread","secondary",String(i))+'</div>').join("")+
        actions(btn(compareReplay?"關閉版本並排":"並排比較版本","replayCompare","secondary","",!p.versions.length))+
        (compareReplay&&p.versions.length?'<div class="st3-grid"><div>目前 · '+n+' 幀 / '+d.notes.length+' 標記</div><div>最近版本 · '+p.versions.at(-1).frames.length+' 幀 / '+p.versions.at(-1).notes.length+' 標記</div></div>':""):
        '<p class="muted">尚無片段。可載入固定示例以預覽非破壞編輯。</p>')+
      actions(btn("復原","replayUndo","secondary","",!p.undo.length)+btn("重做","replayRedo","secondary","",!p.redo.length)+
        btn("保存版本","replaySave","secondary","",!n)+btn("還原最近版本","replayVersion","secondary","",!p.versions.length)+
        btn("建立資料中心副本","replayExport","secondary","",!n)));
  }
  sp.openReplay=replayView;
  // The learning view remains owned by the player module; append its optional entry.
  const learningTools=()=>card("回放及版本管理",'<p class="muted">核心學習可獨立使用。回放工作室及候選版本均為選配示例。</p>'+actions(btn("開啟 Replay Studio","replay")+btn("管理學習版本","learnVersions")));
  const clearPendingStudio=()=>{replayPending=null;replayStepPending=null;versionPending=null;oldReadPending=null;};
  // The player owns the learning view; later lesson supplements register separately.
  const learningView=sp.views.learn;
  if(learningView)sp.views.learn=()=>learningView()+learningTools();
  if(sp.supplements&&!sp.supplements.safety)sp.supplements.safety={
    entry:page=>["monitor","advanced","compact","overlay","ai","recovery"].includes(page)?
      card("安全狀態",'<p class="muted">'+esc(status())+' · '+(sourceReady()?"來源已確認":"來源待確認")+
        ' · '+(s.authorized?"本次控制已授權":"控制未授權")+'</p>'+btn("緊急停止","emergency","danger")):"",
    halt:()=>{clearPendingStudio();invalidateLocalContext();}
  };
  // Candidate versions are isolated by game and target. Adoption never grants control.
  const learningVersions=new Map();
  function versionStore(){
    const key=replayKey();
    if(!learningVersions.has(key))learningVersions.set(key,{active:"基準版本",candidate:null,previous:null});
    return learningVersions.get(key);
  }
  const versionAllowed=()=>sourceReady()&&!s.trainingFailed&&s.scope.includes("遊戲畫面")&&s.samples>=50&&
    !["running","recording","training","paused","taken","emergency"].includes(s.phase)&&!s.pausedFrom;
  function versionView(){
    const v=versionStore(), c=v.candidate;
    modal("學習版本 · 模擬",'<p>遊戲 · '+esc(s.game)+' / '+esc(s.target)+' · 樣本 '+s.samples+' / 50</p>'+
      '<p>現用 · '+esc(v.active)+' · '+(v.previous?"可回退":"無上一版本")+'</p>'+
      '<p>候選 · '+(c?esc(c.name+" · "+c.status):"尚未建立")+'</p>'+
      '<p class="muted">以相同目標及範圍比較示例結果。採用或回退後須重新測試及授權控制。</p>'+
      actions(btn("建立候選","versionCreate","secondary","",!versionAllowed()||Boolean(c))+
        btn("比較示例","versionCompare","secondary","",!versionAllowed()||!c||c.status!=="待比較")+
        btn("模擬退化","versionFail","secondary","",!versionAllowed()||!c||c.status!=="待比較")+
        btn("採用候選","versionAdopt","primary","",!versionAllowed()||c?.status!=="比較通過")+
        btn("捨棄候選","versionDiscard","secondary","",!c)+
        btn("回退版本","versionRollback","secondary","",!versionAllowed()||!v.previous)));
  }
  let versionPending=null;
  function replayAction(a,k){
    const p=project(), d=p.doc;
    if(a==="replayCapture"){
      if(!replayAllowed()||!tracksAllowed()||!replayTracksSelected.size||
        (replayMode==="只記操作"&&![...replayTracksSelected].some(t=>["鍵盤操作","滑鼠視角"].includes(t)))){
        sp.toast("請確認來源、範圍及所選軌道");return;
      }
      replayPending={context:captureContext(),tracks:[...replayTracksSelected],mode:replayMode};
      modal("確認單次片段示例",'<p>'+esc(s.game)+' / '+esc(s.target)+'</p><p>'+esc(replayMode)+' · '+esc([...replayTracksSelected].join("、"))+'</p>'+
        '<p class="muted">只建立虛構畫格，不啟動錄製或存取裝置。每次均須確認。</p>'+btn("確認建立片段","replayCaptureConfirm"));return;
    }
    if(a==="replayCaptureConfirm"){
      const pending=replayPending;replayPending=null;
      if(!pending||pending.context!==captureContext()||!replayAllowed()||!tracksAllowed()||
        JSON.stringify(pending.tracks)!==JSON.stringify([...replayTracksSelected])||pending.mode!==replayMode){
        sp.close();sp.toast("來源或授權已變更，片段未建立");return;
      }
      if(d.frames.length>=24){sp.close();sp.toast("示例時間線已滿");return}
      editReplay(x=>{
        const count=pending.mode==="自動事件"?2:pending.mode==="循環"?6:4;
        x.frames.push(...Array.from({length:Math.min(count,24-x.frames.length)},()=>pending.tracks.slice()));
        if(pending.mode==="循環"&&x.frames.length>8){x.frames=x.frames.slice(-8);x.notes=[];x.start=0;}
        x.end=x.frames.length-1;x.cursor=x.end;});
      sp.toast("已建立虛構片段");
    }else if(a==="replayOld"){
      oldReadKeys=[...replayProjects.entries()].filter(([key,p])=>JSON.parse(key)[0]===sp.gameKey()&&key!==replayKey()&&p.doc.frames.length).map(([key])=>key);
      modal("讀取同遊戲舊回放",'<p class="muted">舊回放只會複製至草稿，不會繼承來源授權或控制權。</p>'+
        (oldReadKeys.length?oldReadKeys.map((key,i)=>{const p=replayProjects.get(key), info=JSON.parse(key);
          return btn("讀取 "+info[1]+" · "+p.doc.frames.length+" 幀","replayRead","secondary",String(i));}).join(""):
          '<p>沒有其他同遊戲回放。</p>'));return;
    }else if(a==="replayRead"){
      const key=oldReadKeys[Number(k)];
      if(!key||JSON.parse(key)[0]!==sp.gameKey()||!replayProjects.has(key)||s.phase==="emergency")return;
      oldReadPending={key,context:replayKey()};
      modal("確認讀取舊回放",'<p>建立獨立草稿，保留舊回放。擷取須重新取得本次範圍授權。</p>'+btn("確認複製","replayReadConfirm"));return;
    }else if(a==="replayReadConfirm"){
      const pending=oldReadPending;oldReadPending=null;
      if(!pending||pending.context!==replayKey()||JSON.parse(pending.key)[0]!==sp.gameKey()||!replayProjects.has(pending.key)||s.phase==="emergency"){
        sp.close();sp.toast("範圍已變更，未讀取舊回放");return;
      }
      const old=replayProjects.get(pending.key).doc;editReplay(x=>Object.assign(x,clone(old)));
      sp.toast("已複製舊回放，授權未繼承");
    }else if(a==="replayLoad"){
      if(s.phase==="emergency")return;
      editReplay(x=>{x.frames=Array.from({length:6},()=>["固定示例畫面","示例辨識"]);x.start=0;x.end=5;x.cursor=0;x.notes=[];});
    }else if(a==="replayFrame"){
      const n=Number(k);if(Number.isInteger(n)&&n>=d.start&&n<=d.end)d.cursor=n;
    }else if(a==="replayPrev"||a==="replayNext"){
      const step=replaySpeed==="2×"?2:1, direction=a==="replayNext"?1:-1;
      if(replaySpeed==="0.5×"&&(slowTick=!slowTick))return;
      const n=d.cursor+direction*step;
      d.cursor=n>d.end?(replayLoop?d.start:d.end):n<d.start?(replayLoop?d.end:d.start):n;
    }else if(a==="replayLoop")replayLoop=!replayLoop;
    else if(a==="replayCompare")compareReplay=!compareReplay;
    else if(a==="replayJump"){
      const n=Number(k);if(Number.isInteger(n)&&n>=d.start&&n<=d.end)d.cursor=n;
    }else if(a==="replayStep"){
      if(replayPlayback==="操作回放"){
        if(!operationReplayAllowed(d))return;
        replayStepPending={context:captureContext(),doc:d,cursor:d.cursor};
        modal("確認操作回放示例",'<p>將以目前授權範圍示意一步操作。此稿不會向遊戲傳送輸入。</p>'+btn("確認示例一步","replayStepConfirm","primary"));return;
      }
      d.cursor=d.cursor>=d.end?(replayLoop?d.start:d.end):d.cursor+1;
      sp.toast(replayPlayback==="練習模擬"?"已預演示例一步":"已檢視下一畫格");
    }else if(a==="replayStepConfirm"){
      const pending=replayStepPending;replayStepPending=null;
      if(!pending||pending.context!==captureContext()||pending.doc!==d||pending.cursor!==d.cursor||replayPlayback!=="操作回放"||!operationReplayAllowed(d)){sp.close();sp.toast("控制權或來源已失效");return}
      d.cursor=d.cursor>=d.end?(replayLoop?d.start:d.end):d.cursor+1;sp.toast("已模擬授權操作一步");
    }else if(a==="replayBookmark"){
      editReplay(x=>x.notes.push({frame:x.cursor,track:replayTrack,type:replayMarkType,text:"書籤"}));
    }else if(a==="replaySpread"){
      const i=Number(k);if(!Number.isInteger(i)||!d.notes[i])return;
      editReplay(x=>x.notes[i].track="所有軌道");
    }else if(a==="replayMerge"){
      if(d.frames.length>=24||d.end<d.start)return;
      editReplay(x=>{
        const base=x.frames.length, segment=x.frames.slice(x.start,x.end+1).slice(0,24-base).map(f=>f.slice());
        const marks=x.notes.filter(n=>n.frame>=x.start&&n.frame<x.start+segment.length).map(n=>({...n,frame:base+n.frame-x.start}));
        x.frames.push(...segment);x.notes.push(...marks);x.start=base;x.end=x.frames.length-1;x.cursor=base;
      });sp.toast("已附加範圍副本，原畫格保留");
    }
    else if(a==="replayNote"){
      const text=document.querySelector('[data-replay="note"]')?.value.trim();
      if(!text){sp.toast("請輸入註解");return}
      editReplay(x=>x.notes.push({frame:x.cursor,text,track:replayTrack,type:replayMarkType}));
    }
    else if(a==="replayStart"&&d.cursor<=d.end)editReplay(x=>x.start=x.cursor);
    else if(a==="replayEnd"&&d.cursor>=d.start)editReplay(x=>x.end=x.cursor);
    else if(a==="replayUndo"&&p.undo.length){p.redo.push(clone(d));p.doc=p.undo.pop();}
    else if(a==="replayRedo"&&p.redo.length){p.undo.push(clone(d));p.doc=p.redo.pop();}
    else if(a==="replaySave"&&d.frames.length){p.versions.push(clone(d));sp.toast("已保存記憶體版本")}
    else if(a==="replayVersion"&&p.versions.length){p.undo.push(clone(d));p.redo=[];p.doc=clone(p.versions.at(-1));}
    else if(a==="replayExport"&&d.frames.length){
      if(sp.addStudioExample?.("回放",d.notes.map(n=>n.text).join("、"))){sp.toast("已建立資料中心示例副本");}
      return;
    }else return;
    replayView();
  }
  function versionAction(a){
    if(a==="learnVersions"){versionView();return}
    const v=versionStore(), c=v.candidate;
    if(a==="versionCreate"&&versionAllowed()&&!c)v.candidate={name:"候選版本",status:"待比較"};
    else if(a==="versionCompare"&&versionAllowed()&&c?.status==="待比較")c.status="比較通過";
    else if(a==="versionFail"&&versionAllowed()&&c?.status==="待比較")c.status="比較退化";
    else if(a==="versionDiscard"&&c)v.candidate=null;
    else if((a==="versionAdopt"&&c?.status==="比較通過"||a==="versionRollback"&&v.previous)&&versionAllowed()){
      versionPending={key:replayKey(),action:a};
      modal("確認版本變更",'<p>切換至 '+esc(a==="versionAdopt"?c.name:v.previous)+'。現有控制授權及測試將撤銷。</p>'+
        btn("確認變更","versionConfirm","primary"));return;
    }else if(a==="versionConfirm"){
      const pending=versionPending;versionPending=null;
      if(!pending||pending.key!==replayKey()||!versionAllowed()||
        (pending.action==="versionAdopt"&&c?.status!=="比較通過")||(pending.action==="versionRollback"&&!v.previous)){
        sp.close();sp.toast("來源或範圍已變更，未切換版本");return;
      }
      const prior=v.active;v.active=pending.action==="versionAdopt"?c.name:v.previous;v.previous=prior;v.candidate=null;
      s.authorized=false;s.result=null;s.pausedFrom="";s.phase="trained";
      sp.toast("版本已切換，請重新測試及授權");
    }else return;
    versionView();
  }
  // Scope changes invalidate pending work even when the old scope is later selected again.
  document.addEventListener("preview-confirm",e=>{
    if(e.target.dataset.playerForm==="scope"||e.target.dataset.playerForm==="source")invalidateLocalContext();
  },true);
  document.addEventListener("change",e=>{
    if(e.target.dataset.playerInput==="target")invalidateLocalContext();
  },true);
  sp.views.monitor=()=>{
    if(!["recording","paused"].includes(s.phase)||s.phase==="paused"&&s.pausedFrom!=="recording"||recordContext!==captureContext()||!sourceReady())recording=false;
    const ready=sourceReady(), locked=s.phase==="emergency", visible=screenAllowed();
    return title("工具 / 遊戲","遊戲監控","離線示例畫面 · 不擷取遊戲或輸入。")+
    `<div class="st3-two"><div class="st3-stack">${card("遊戲畫面",!ready?"<p class='muted'>遊戲來源尚未確認，請先選擇來源。</p>"+go("選擇遊戲來源","library"):locked?"<p class='muted'>緊急停止中，請手動解除後重新授權。</p>":!visible?"<p class='muted'>範圍未授權或任務已暫停。</p>"+go("確認擷取範圍","learn"):preview?scene("studioMonitor"):"<p class='muted'>畫面預覽已關閉。</p>")}
      ${card("預覽控制",actions(btn(pausedPreview?"繼續預覽":"暫停預覽","previewPause","secondary","",!visible||!preview)+btn("逐幀","frame","secondary","",!visible||!preview||!pausedPreview)+
        btn("縮小","zoomOut","secondary","",zoom<=75||!visible||!preview)+btn("放大","zoomIn","secondary","",zoom>=150||!visible||!preview)+btn("全螢幕示意","full","secondary","",!visible||!preview)+
        btn(preview?"關閉預覽":"顯示預覽","preview","secondary","",!visible))+
        `<div class="st3-actions">${["分析區","滑鼠軌跡","鍵盤","控制器"].map(k=>`<button class="secondary" aria-pressed="${layers.has(k)&&layerAllowed(k)}" data-studio="layer" data-studio-key="${k}" data-focus="studio-layer-${k}" ${layerAllowed(k)&&preview?"":"disabled"}>${k}</button>`).join("")}</div>
        <p class="muted">鍵盤 · ${layers.has("鍵盤")&&layerAllowed("鍵盤")?"W / Shift（示例）":"未顯示"} · 控制器需要獨立範圍，目前不支援。</p>`)}
      ${card("錄製示意",actions(btn("模擬截圖","shot","secondary","",!visible)+btn(recording?"停止錄影示意":"開始錄影示意","record","secondary","",recording?!(sourceReady()&&s.scope.includes("遊戲畫面")&&["recording","paused"].includes(s.phase)):!visible||!["ready","stopped","trained","tested"].includes(s.phase)||Boolean(s.pausedFrom))+btn("開啟 Replay Studio","replay"))+`<p class="muted">截圖示例 ${captures} 次 · 錄影 ${recording?(s.phase==="paused"?"已暫停":"示意中"):"關閉"}。擷取須先確認來源及範圍。</p>`)}
      ${livePreview()}</div>
      <div class="st3-stack">${card("控制狀態",chip(status())+`<p>${esc(s.game)} · ${esc(s.target)}</p>`+progress()+control()+
        `<label>控制模式 <select class="st3-select" data-studio-select="mode">${["觀察","輔助","協作","自主"].map(x=>`<option ${x===inputMode?"selected":""}>${x}</option>`).join("")}</select></label><p class="muted">模式選擇不會授權控制。</p>`)}
      ${card("視窗",actions(btn(overlayOn()?"關閉懸浮面板":"開啟懸浮面板","overlayToggle")+btn("復原上次設定","undoPref")+go("懸浮面板","overlay")+go("精簡視窗","compact"))+
        `<p class="muted">關閉面板不會停止任務。</p>`)}</div></div>`;
  };
  let overlayIdle=false;
  sp.views.advanced=()=>title("工作區 / 進階","進階工作區","共用任務狀態 · 模組數據均為示例。")+
    (!s.prefs.advanced?`<div class="card">${btn("開啟進階工作區","advancedOn","primary")}</div>`:
      `<div class="st3-workspace" data-dock="${esc(s.prefs.advancedDock)}" data-split="${esc(s.prefs.advancedSplit)}">${card("學習工作區",chart()+progress()+control())}
      ${card("專業數據",s.prefs.pro?previewMods("advanced")+btn("關閉專業數據","proOff"):btn("開啟專業數據","proOn","primary"))}</div>
      ${card("工作區配置",`<p class="muted">停靠與浮動以工作區示意，不建立系統視窗。</p>
        <label>停靠 <select class="st3-select" data-studio-select="dock" data-focus="studio-dock">${["左側","右側","浮動"].map(x=>`<option ${s.prefs.advancedDock===x?"selected":""}>${x}</option>`).join("")}</select></label>
        <label>主面板寬度 <select class="st3-select" data-studio-select="split" data-focus="studio-split">${["40%","50%","60%","70%"].map(x=>`<option ${s.prefs.advancedSplit===x?"selected":""}>${x}</option>`).join("")}</select></label>`)}
      ${s.prefs.pro?editor("advanced"):""}`);
  sp.views.compact=()=>title("工作區 / 精簡","精簡視窗","兩個獨立視窗示意，共用任務與緊急停止。")+
    `<div class="st3-two"><div class="st3-stack">${compactWindow("compact")}${s.prefs.multiCompact?compactWindow("compact2"):""}</div>
      <div class="st3-stack">${card("視窗配置",actions(btn(s.prefs.multiCompact?"關閉第二視窗示例":"開啟第二視窗示例","multi"))+
        `<p class="muted">關閉視窗不停止任務。位置以預覽標記顯示。</p>`+windowMap()+
        actions(btn("視窗 1","compactTab",activeCompact==="compact"?"primary":"secondary","compact")+
          btn("視窗 2","compactTab",activeCompact==="compact2"?"primary":"secondary","compact2",!s.prefs.multiCompact)))}
        ${placementEditor(activeCompact)}${editor(activeCompact)}${actions(btn("復原上次設定","undoPref")+go("獨立懸浮面板","overlay")+go("返回主程式","home"))}</div></div>`;
  sp.views.overlay=()=>title("工具 / 懸浮","懸浮控制面板","獨立佈局示例 · 預設關閉。")+
    `<div class="st3-two"><div class="st3-stack">${card("面板佈局背景示意",`<div class="st3-scene">${sceneArt("studioOverlay")}${overlayOn()?`<div class="st3-overlay" data-density="${esc(overlayMode())}" data-glass="${Boolean(s.prefs.studioGlass)}" data-snap="${Boolean(s.prefs.studioSnap)}" style="position:absolute;right:10px;bottom:10px;opacity:${Number(s.prefs.studioOpacity)/100}"><strong>${esc(overlayMode())}</strong>${s.prefs.studioAutoHide&&overlayIdle?chip("閒置收合 · "+status()):previewMods("overlay")}</div>`:""}</div>`+
      actions(btn(overlayOn()?"關閉面板":"開啟面板","overlayToggle","primary")+btn("復原上次設定","undoPref"))+
      `<label>面板模式 <select class="st3-select" data-studio-select="overlayMode" data-focus="studio-overlay-mode">${["Mini","Standard","Advanced"].map(x=>`<option ${overlayMode()===x?"selected":""}>${x}</option>`).join("")}</select></label>
      <label>透明度 <input type="range" min="40" max="100" step="5" value="${Number(s.prefs.studioOpacity)}" data-studio-select="opacity"> ${Number(s.prefs.studioOpacity)}%</label>`)}</div>
      <div class="st3-stack">${editor("overlay")}${card("顯示偏好",actions(btn(s.prefs.studioGlass?"關閉玻璃示意":"玻璃示意","glass")+btn(s.prefs.studioSnap?"取消吸邊":"吸邊示意","snap")+btn(s.prefs.studioAutoHide?"取消閒置收合":"閒置收合示意","hide")+
        btn(overlayIdle?"模擬活動":"模擬閒置","overlayIdle","secondary","",!overlayOn()||!s.prefs.studioAutoHide))+go("遊戲監控","monitor"))}</div></div>`;
  const perfTabs=["總覽","硬件","資源監控","遊戲效能","資源分配","GPU 管理","效能配置","效能測試","電源管理","報告"];
  const perfExamples={
    "總覽":[["CPU","18%"],["GPU","42%"],["記憶體","1.2 GB"]],
    "硬件":[["CPU 頻率","3.2 GHz"],["GPU 溫度","不支援"],["記憶體","16 GB"]],
    "資源監控":[["CPU","18%"],["GPU","42%"],["記憶體","1.2 GB"]],
    "遊戲效能":[["畫格率","60 FPS"],["畫格時間","16.7 ms"],["影響","示例"]],
    "資源分配":[["遊戲","優先"],["背景訓練","按需"],["分析","關鍵區域"]],
    "GPU 管理":[["運算","自動"],["顯示","自動"],["溫度","無法取得"]],
    "效能配置":[["目前配置","平衡"],["節能","可選"],["高效能","可選"]],
    "效能測試":[["基本測試","未執行"],["進階測試","選配"],["測試範圍","示例"]],
    "電源管理":[["電源","示例電源"],["電池","無法取得"],["策略","平衡"]],
    "報告":[["範圍","本次示例"],["結果","未建立"],["資料","記憶體"]]
  };
  function perfContent(){
    const rows=perfTab==="效能配置"?[["目前配置",s.prefs.perfProfile||"平衡"],["節能","可選"],["高效能","可選"]]:(perfExamples[perfTab]||perfExamples["總覽"]);
    return `<h3>${esc(perfTab)} · ${esc(period)}</h3><div class="st3-grid">${rows.map(([k,v])=>`<div class="st3-stat"><span class="muted">${esc(k)} · 示例</span><strong>${esc(v)}</strong></div>`).join("")}</div>
      ${["總覽","資源監控","遊戲效能"].includes(perfTab)?chart():""}
      ${actions(btn("查看示例說明","perfAdvice")+btn("建立模擬報告","perfReport"))}
      ${perfNotice?`<p class="muted">${esc(perfNotice)}</p>`:""}`;
  }
  sp.views.performance=()=>title("工具 / 效能","效能中心","數值為固定示例，無硬件讀取。")+
    `<div class="st3-stack">${card("監控偏好",actions(btn(s.prefs.perfMonitor?"關閉監控示例":"啟用監控示例","perfToggle","primary"))+
      `<label>圖表範圍 <select class="st3-select" data-studio-select="period">${["最近 30 秒","最近 1 分鐘","最近 5 分鐘","最近 15 分鐘","最近 1 小時","本次執行"].map(x=>`<option ${period===x?"selected":""}>${x}</option>`).join("")}</select></label>`)}
      ${s.prefs.perfMonitor?card("效能分類",actions(perfTabs.map(x=>btn(x,"perfTab",perfTab===x?"primary":"secondary",x)).join(""))+
        perfContent()):"<p class='muted'>監控尚未啟用。無法取得的數據顯示為不支援。</p>"}</div>`;
  const recoveryTabs=["總覽","目前問題","任務復原","資料復原","診斷工具","修復工具","安全模式","錯誤歷史","支援"];
  sp.views.recovery=()=>title("工具 / 復原","復原中心","保護示例資料與控制權。復原不會自動恢復操作。")+
    `<div class="st3-stack">${actions(recoveryTabs.map(x=>btn(x,"recoveryTab",recoveryTab===x?"primary":"secondary",x)).join(""))}
      <div class="st3-two">${card(recoveryTab,chip(sp.hasRepairExample?.()?"L3 · 示例錯誤":"沒有待修復項目")+`<p>${esc({
        "總覽":"示例樣本完整性異常，受影響功能暫停。原始資料保留。",
        "目前問題":"樣本索引與示例內容不一致。可先檢查再修復。",
        "任務復原":"復原任務狀態後仍需手動授權控制。",
        "資料復原":"保留原始樣本，從資料中心檢視備份。",
        "診斷工具":"執行記憶體內的完整性檢查示意。",
        "修復工具":"修復示例索引，保留原始內容。",
        "安全模式":"預覽停用非必要模組的安全配置。",
        "錯誤歷史":sp.hasRepairExample?.()?"L3 · 樣本索引異常":"原件保留，沒有待修復項目",
        "支援":"可檢視示例診斷摘要，資料不會傳送。"
      }[recoveryTab])}</p>`+
      (recoveryTab==="診斷工具"?btn("建立診斷預覽","diagOpen","primary"):
        ["總覽","目前問題","修復工具"].includes(recoveryTab)?btn("模擬修復","repair","primary","",!sp.hasRepairExample?.()):
        recoveryTab==="資料復原"?go("前往資料中心","data"):recoveryTab==="任務復原"?go("檢視任務","tasks"):
        btn("檢視示例摘要","recoverySummary")))}${card("安全狀態",`<p class="muted">目前 · ${esc(status())}。復原不會自動恢復操作。</p>`+btn("緊急停止","emergency","danger"))}</div></div>`;
  sp.views.ai=()=>title("工具 / 選配","AI 模型選配","核心機器學習可獨立使用。所有選項均為本機示意。")+
    `<div class="st3-grid">${["略過","本機","雲端"].map(x=>card(x,`<p class="muted">${x==="略過"?"不使用額外模型":x==="本機"?"本機模型配置示例":"需個別授權資料傳輸"}</p>`+
      btn(aiChoice===x?"已選取":"選擇此項","aiChoice",aiChoice===x?"primary":"secondary",x,x==="雲端"&&(s.prefs.offline||s.prefs.noSend)))).join("")}</div>
      ${card("模型狀態",`<p>選項 · ${esc(aiChoice)} · ${aiConfigured()?"已啟用偏好"+aiPause():s.prefs.modelSource==="雲端"&&cloudBlocked()?"雲端已停用，需獨立傳輸授權":"未啟用"}</p>`+
        actions(btn(s.prefs.ai?"停用模型選配":"啟用模型選配","aiToggle","secondary","",aiChoice==="略過"&&!s.prefs.ai)+
          btn("模擬一次推理","aiRun","secondary","",!aiAvailable())+go("私隱設定","settings"))+
        (aiNotice?'<p class="muted">'+esc(aiNotice)+'</p>':""))}
      ${card("逐遊戲模型配置",`<p>${esc(s.game)} · ${esc(sp.getGameAIConfig?.().model||"本機示例 A")}</p>
        <p class="muted">配置 ${sp.getGameAIConfig?.().enabled?"已選配":"已關閉"} · ${sp.gameAIActive?.()?(s.phase==="emergency"?"急停中，推理已暫停":screenAllowed()?"可模擬":"請先確認畫面來源及範圍"):"尚未啟用全域 AI 或受權限限制"}</p>`+
        actions(btn("模擬此遊戲推理","gameAIRun","secondary","",!sp.gameAIActive?.()||!screenAllowed())+btn("編輯逐遊戲配置","aiSettings")))}`;
  let aiNotice="";
  let diagnosticFields=new Set(["狀態","來源","資料"]), diagnosticNotice="";
  function diagnosticView(){
    const fields={"狀態":status(),"來源":sourceReady()?"已確認":"待確認","資料":sp.hasRepairExample?.()?"有待修復示例":"沒有待修復項目",
      "遊戲":s.prefs.mask?"已遮罩":s.game,"權限":s.authorized?"本次已授權":"未授權"};
    modal("診斷報告預覽 · 模擬",'<p class="muted">逐項選擇報告內容。只在記憶體顯示，不包含憑證或外傳資料。</p>'+
      Object.entries(fields).map(([k,v])=>'<label class="st3-row"><span><input type="checkbox" data-replay="diagnostic" data-diag-field="'+esc(k)+'" data-focus="diag-'+esc(k)+'" '+
        (diagnosticFields.has(k)?"checked":"")+'> '+esc(k)+'</span><span>'+esc(v)+'</span></label>').join("")+
      actions(btn("建立示例摘要","diagCreate","primary")+btn("模擬檢查失敗","diagFail"))+
      (diagnosticNotice?'<p class="muted">'+esc(diagnosticNotice)+'</p>':""));
  }
  document.addEventListener("change",e=>{
    const r=e.target.dataset.replay;
    if(r){
      if(r==="diagnostic"){
        const k=e.target.dataset.diagField;e.target.checked?diagnosticFields.add(k):diagnosticFields.delete(k);
        diagnosticNotice="";return;
      }
      if(r==="track"){
        const t=replayTracks[Number(e.target.dataset.track)];
        if(t)e.target.checked?replayTracksSelected.add(t):replayTracksSelected.delete(t);
      }else if(r==="mode")replayMode=e.target.value;
      else if(r==="editTrack")replayTrack=e.target.value;
      else if(r==="markType"&&markTypes.includes(e.target.value))replayMarkType=e.target.value;
      else if(r==="playback"&&playbackModes.includes(e.target.value))replayPlayback=e.target.value;
      else if(r==="offset"){
        const n=Number(e.target.value), d=project().doc;
        if(replayTracksIn(d).includes(replayTrack)&&Number.isInteger(n)&&n>=-3&&n<=3)editReplay(x=>{x.offsets={...x.offsets,[replayTrack]:n}});
      }
      else if(r==="speed")replaySpeed=e.target.value;
      else if(r==="zoom")replayZoom=e.target.value;
      else if(r==="weight"){const n=Number(e.target.value);if([1,2,3].includes(n))editReplay(x=>x.weight=n);}
      if(r!=="note")replayView();
      return;
    }
    const k=e.target.dataset.studioSelect;if(!k)return;
    if(k==="placement"){
      const kind=e.target.dataset.windowKind, key=e.target.dataset.placementKey;
      if(["compact","compact2"].includes(kind)&&["position","width"].includes(key))savePlacement(kind,{[key]:e.target.value});
      return;
    }
    if(k==="dock"&&["左側","右側","浮動"].includes(e.target.value)){sp.set("advancedDock",e.target.value);return}
    if(k==="split"&&["40%","50%","60%","70%"].includes(e.target.value)){sp.set("advancedSplit",e.target.value);return}
    if(["liveHideSensitive","liveHidePanels"].includes(k)){sp.set(k,e.target.checked);return}
    if(k==="liveCompatible"){sp.set(k,e.target.value==="yes");return}
    if(k==="mode"){inputMode=e.target.value;sp.toast("控制模式示例已更新")}
    else if(k==="overlayMode")sp.setGamePref(k,e.target.value);
    else if(k==="opacity")sp.set("studioOpacity",Number(e.target.value));
    else if(k==="period"){period=e.target.value;sp.render()}
  });
  document.addEventListener("click",e=>{
    const b=e.target.closest("[data-studio]");if(!b)return;
    const a=b.dataset.studio,k=b.dataset.studioKey;
    if(a==="replay"){replayView();return}
    if(a==="diagOpen"){diagnosticNotice="";diagnosticView();return}
    if(a==="diagCreate"||a==="diagFail"){
      diagnosticNotice=a==="diagFail"?"模擬檢查失敗，原件及任務保持不變。":
        diagnosticFields.size?"已建立 "+diagnosticFields.size+" 項示例摘要，未傳送。":"請至少選擇一項。";
      diagnosticView();return;
    }
    if(a.startsWith("replay")){replayAction(a,k);return}
    if(a.startsWith("version")||a==="learnVersions"){versionAction(a);return}
    if(["pause","resume","takeover","return","stop","emergency"].includes(a)){
      if(a==="resume"&&!canResume()||a==="takeover"&&s.phase!=="running"||a==="return"&&s.phase!=="taken")return;
      if(a==="stop")recording=false;
      sp.control(a);return;
    }
    if(a==="previewPause"){if(!screenAllowed()||!preview)return;pausedPreview=!pausedPreview}
    else if(a==="frame"){if(!screenAllowed()||!preview||!pausedPreview)return;frame++}
    else if(a==="zoomIn"){if(!screenAllowed()||!preview)return;zoom=Math.min(150,zoom+25)}
    else if(a==="zoomOut"){if(!screenAllowed()||!preview)return;zoom=Math.max(75,zoom-25)}
    else if(a==="preview"){if(!screenAllowed())return;preview=!preview}
    else if(a==="layer"){if(!preview||!layerAllowed(k))return;layers.has(k)?layers.delete(k):layers.add(k)}
    else if(a==="full"){if(!screenAllowed()||!preview)return;modal("全螢幕畫面示意",scene("studioFull")+actions(btn("逐幀","frameFull")));return}
    else if(a==="frameFull"){if(!screenAllowed()||!preview){sp.close();return}frame++;modal("全螢幕畫面示意",scene("studioFull")+actions(btn("逐幀","frameFull")));return}
    else if(a==="shot"){
      if(!screenAllowed())return;
      if(sp.addStudioExample?.("截圖","已授權的示例畫面")){captures++;sp.toast("已建立模擬截圖記錄")}
    }
    else if(a==="record"){
      if(recording){
        if(!sourceReady()||!s.scope.includes("遊戲畫面")||recordContext!==captureContext()||!["recording","paused"].includes(s.phase)){
          recording=false;sp.toast("錄製範圍已失效");return;
        }
        recording=false;sp.control("stop");
        if(sp.addStudioExample?.("錄影","手動停止後保存的示例片段"))sp.toast("已停止並保存示例片段");
      }else{
        if(!screenAllowed()||!["ready","stopped","trained","tested"].includes(s.phase)||s.pausedFrom)return;
        recordContext=captureContext();recording=true;s.authorized=false;s.result=null;s.phase="recording";s.pausedFrom="";
        sp.toast("錄影示意開始，控制授權已撤銷");
      }
    }
    else if(a==="liveToggle")sp.set("liveMode",!s.prefs.liveMode);
    else if(a==="overlayToggle")sp.setGamePref("overlay",!overlayOn());
    else if(a==="undoPref"){sp.undoPreference();return}
    else if(a==="advancedOn")sp.set("advanced",true);
    else if(a==="proOn")sp.set("pro",true);
    else if(a==="proOff")sp.set("pro",false);
    else if(a==="perfToggle")sp.set("perfMonitor",!s.prefs.perfMonitor);
    else if(a==="perfTab")perfTab=k;
    else if(a==="perfAdvice"){
      if(!s.prefs.perfMonitor)return;
      modal("效能建議 · 手動預覽",'<p>目前配置 · '+esc(s.prefs.perfProfile||"平衡")+'</p>'+
        '<p>建議配置 · 節能。示例降低背景分析負載，可能增加分析延遲。</p>'+
        '<p class="muted">GPU 溫度及電池感測器無法取得。沒有同場基準，無法推算實際畫格率變化。私隱及授權維持原值。</p>'+
        btn("確認套用節能示例","perfApply","primary","",s.prefs.perfProfile==="節能"));return;
    }
    else if(a==="perfApply"){
      if(!s.prefs.perfMonitor||s.prefs.perfProfile==="節能"){sp.close();return}
      sp.set("perfProfile","節能");perfNotice="已手動套用節能配置示例，可在設定歷史復原。";sp.close();sp.toast("已套用示例配置");
    }
    else if(a==="perfReport"){
      modal("效能報告預覽 · 示例",'<p>'+esc(perfTab)+' · '+esc(period)+'</p>'+
        (perfExamples[perfTab]||[]).map(([n,v])=>'<p class="st3-row"><strong>'+esc(n)+'</strong><span>'+esc(v)+'</span></p>').join("")+
        '<p class="muted">只建立記憶體摘要，不讀取裝置。</p>'+btn("確認建立摘要","perfReportConfirm","primary"));return;
    }
    else if(a==="perfReportConfirm"){
      perfNotice="已在記憶體建立 "+perfTab+" 模擬報告";sp.close();sp.toast("已建立示例報告");
    }
    else if(a==="recoveryTab")recoveryTab=k;
    else if(a==="recoverySummary"){diagnosticNotice="";diagnosticView();return}
    else if(a==="repair"){
      modal("確認修復示例",'<p>先建立修復副本，保留原件及目前任務狀態。</p>'+btn("確認建立副本","repairConfirm","primary")+btn("模擬修復失敗","repairFail"));return;
    }
    else if(a==="repairFail"){sp.close();sp.toast("模擬修復失敗，原件及任務保持不變")}
    else if(a==="repairConfirm"){
      if(sp.repairExample?.()){sp.close();sp.toast("已建立修復副本，任務未恢復")}
      else{sp.close();sp.toast("沒有可修復項目或容量不足，原件已保留")}
    }
    else if(a==="aiChoice"){
      aiChoice=k;
      aiNotice="";
      if(s.prefs.ai&&(k==="略過"||k!==s.prefs.modelSource))sp.set("ai",false);
      if(k!=="略過")sp.set("modelSource",k);
    }
    else if(a==="aiToggle"){
      if(!s.prefs.ai&&s.prefs.modelSource==="雲端"&&cloudBlocked()){sp.toast("雲端模型需要獨立傳輸授權，請至私隱設定");return}
      if(!s.prefs.ai&&aiChoice==="略過")return;
      const next=!s.prefs.ai;sp.set("ai",next);if(!next)sp.revokeGameCloud?.();
    }
    else if(a==="aiSettings"){sp.openSettingsGroup("AI 模型");return}
    else if(a==="gameAIRun"){
      if(!sp.gameAIActive?.()||!screenAllowed())return;
      const context=captureContext(), config=sp.getGameAIConfig(), signature=JSON.stringify(config);
      const complete=()=>{
        if(context!==captureContext()||signature!==JSON.stringify(sp.getGameAIConfig())||!sp.gameAIActive()||!screenAllowed()){
          sp.toast("遊戲來源或權限已變更");return;
        }
        aiNotice="已完成逐遊戲模型示例 · "+config.model+" · 溫度 "+config.temperature+" · 混合 "+config.mix;
        sp.render();sp.toast("逐遊戲推理示例完成");
      };
      if(config.model==="雲端示例")sp.requestPermission?.("cloud",complete);else complete();
      return;
    }
    else if(a==="aiRun"){
      if(!aiAvailable())return;
      const context=captureContext(), model=s.prefs.modelSource;
      const complete=()=>{
        if(context!==captureContext()||model!==s.prefs.modelSource||!aiAvailable()){sp.toast("模型或私隱狀態已變更");return}
        aiNotice="已完成 "+model+" 模擬推理。結果僅供預覽，未操作遊戲。";sp.render();sp.toast("模擬推理完成");
      };
      if(model==="雲端")sp.requestPermission?.("cloud",complete);else complete();
      return;
    }
    else if(a==="multi"){if(s.prefs.multiCompact)activeCompact="compact";sp.set("multiCompact",!s.prefs.multiCompact)}
    else if(a==="compactTab"){if(k==="compact"||k==="compact2"&&s.prefs.multiCompact)activeCompact=k}
    else if(["windowVertical","windowPin","windowBorder","windowReset"].includes(a)){
      if(!["compact","compact2"].includes(k))return;
      const p=placement(k);
      savePlacement(k,a==="windowVertical"?{vertical:!p.vertical}:a==="windowPin"?{pinned:!p.pinned}:
        a==="windowBorder"?{borderless:!p.borderless}:placementDefaults(k));
    }
    else if(a==="vertical")sp.set("studioVertical",!s.prefs.studioVertical);
    else if(a==="pin")sp.set("studioPinned",!s.prefs.studioPinned);
    else if(a==="border")sp.set("studioBorderless",!s.prefs.studioBorderless);
    else if(a==="glass")sp.set("studioGlass",!s.prefs.studioGlass);
    else if(a==="snap")sp.set("studioSnap",!s.prefs.studioSnap);
    else if(a==="hide")sp.set("studioAutoHide",!s.prefs.studioAutoHide);
    else if(a==="overlayIdle"){if(overlayOn()&&s.prefs.studioAutoHide)overlayIdle=!overlayIdle}
    else if(["up","down","remove","add","reset"].includes(a)){
      const [kind,key]=k.split(":");if(!base[kind])return;
      const arr=layout(kind).slice(),i=arr.indexOf(key);
      if(a==="reset")saveLayout(kind,base[kind].slice());
      else {
        if(a==="add"&&modules.some(([m])=>m===key)&&i<0)arr.push(key);
        if(a==="remove"&&i>=0&&!["stop","privacy"].includes(key))arr.splice(i,1);
        if(a==="up"&&i>0)[arr[i-1],arr[i]]=[arr[i],arr[i-1]];
        if(a==="down"&&i>=0&&i<arr.length-1)[arr[i+1],arr[i]]=[arr[i],arr[i+1]];
        saveLayout(kind,arr);
      }
    } else return;
    sp.render();
  });
})();
