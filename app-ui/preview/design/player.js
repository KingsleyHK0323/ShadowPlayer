/* OpenAI-Codex_VS_Designer_01 */
/* OpenAI-Codex_Website02. Sandbox-compatible preview confirmation. */
/* OpenAI-Codex_main_preview_qa. Keep game, platform and confirmation state distinct. */
/* Offline Game Sources and player workspace. All records are in-memory examples. */
(() => {
  "use strict";
  const sp=window.SP, s=sp.state;
  const esc=sp.esc, icon=sp.icon;
  // The catalog, task queue and component examples exist only in this preview.
  const games=[
    {id:"game-1",name:"暮嶺遠征",type:"冒險探索",target:"山脊巡行路線",desc:"穿越暮色山脊，探索高地瞭望站。",art:0},
    {id:"game-2",name:"星港航線",type:"太空探索",target:"環港導航路線",desc:"沿著環形太空港航道探索。",art:1},
    {id:"game-3",name:"琉光庭園",type:"解謎探索",target:"溫室步道",desc:"在玻璃溫室與水道間探索。",art:2}
  ];
  let gameSerial=games.length;
  const gameById=id=>games.find(g=>g.id===id);
  const displayName=g=>g?(games.filter(x=>x.name===g.name).length>1?g.name+" · "+g.id:g.name):"未知遊戲";
  const gameName=id=>displayName(gameById(id));
  sp.gameLabel=()=>gameName(sp.gameKey());
  const organization=games.map(()=>({favorite:false,category:"",folder:""}));
  const categories=games.map(g=>g.type), folders=[];
  const widgetDefaults={order:["current","progress","games","downloads","activity"],visible:{current:true,progress:true,games:true,downloads:true,activity:true}};
  sp.defaults.homeWidgets=widgetDefaults;
  s.prefs.homeWidgets=JSON.parse(JSON.stringify(widgetDefaults));
  const widgetLabels={current:"接續示範",progress:"任務進度",games:"特色遊戲庫",downloads:"元件下載",activity:"最近活動",tasks:"任務佇列",shortcuts:"工作區捷徑"};
  const events=["已載入暮嶺遠征示例","已準備 34 筆示範樣本"];
  const components=[
    {id:"practice",name:"練習遊戲 A（示例）",desc:"獨立練習遊戲，可按款安裝與移除。"},
    {id:"practiceB",name:"練習遊戲 B（示例）",desc:"另一款獨立練習遊戲，與 A 分別管理。"},
    {id:"replay",name:"Replay Studio",desc:"回放、標註及整理示範資料的選配元件。"}
  ];
  s.components={practice:false,practiceB:false,replay:false};
  const queue=[];
  const priorities=["低","中","高","立即"];
  const lessons=[
    ["介面導覽","認識側欄、工具列、私隱狀態及緊急停止。","home"],
    ["選遊戲與擷取","選擇遊戲、目標及擷取範圍，逐項授權。","library"],
    ["示範操作","開始錄製示例，停止後檢視新增的樣本。","learn"],
    ["樣本管理","檢視樣本數量，按需要補錄。","data"],
    ["首次訓練","樣本足夠後開始訓練，可暫停並重試。","learn"],
    ["觀察成果","測試成果並分別查看可判定成功率與全部完成比例。","learn"],
    ["輔助協作","測試後明確授權控制，再前往遊戲監控。","monitor"],
    ["停止接管","玩家可接管、交還或緊急停止。解除後不會自動恢復。","monitor"],
    ["儲存載入","保留示例成果並重新載入。","recovery"],
    ["進階與選配 AI","核心機器學習可獨立使用，進階與 AI 皆可選配。","settings"]
  ];
  let detail="", layout="grid", query="", category="", folder="", favorites=false;
  let draftWidgets=null, wizard=0, lesson=0, pendingOrg=null, createKind="";
  let taskPriority="中", taskKind="foreground", taskKeys=false, taskMouse=false, taskSerial=0;
  const componentStages=new Map();
  const workspaces=new Map(), savedProjects=new Map();
  // Source records are fictional descriptions, never executable locations.
  const sourceKinds=[
    ["installed","已安裝遊戲","box"],["window","運行中視窗","window"],
    ["link","網址／啟動連結","layers"],["custom","自訂來源與範圍","panel"]
  ];
  const fixtures={
    installed:[
      {game:"暮嶺遠征",label:"暮嶺遠征 · 桌面版",platform:"示例平台",locator:"本機項目 A"},
      {game:"星港航線",label:"星港航線 · 桌面版",platform:"示例平台",locator:"本機項目 B"},
      {game:"未收錄遊戲",label:"未收錄遊戲 · 獨立版",platform:"未知平台",locator:"本機項目 C"}],
    window:[
      {game:"暮嶺遠征",label:"暮嶺遠征 · 視窗 W1",platform:"示例模擬器",locator:"W1",nested:"遊戲畫面"},
      {game:"星港航線",label:"星港航線 · 同一視窗 W1",platform:"示例模擬器",locator:"W1",nested:"遊戲畫面"},
      {game:"琉光庭園",label:"琉光庭園 · 模擬器內瀏覽器",platform:"示例模擬器",locator:"W2",nested:"瀏覽器／遊戲頁面"}],
    link:[
      {game:"暮嶺遠征",label:"暮嶺遠征 · 網頁入口",platform:"未知平台",locator:"https://play.example.invalid/dusk"},
      {game:"暮嶺遠征",label:"暮嶺遠征 · 啟動入口",platform:"示例平台",locator:"demo-game://dusk/start"}],
    custom:[{game:"琉光庭園",label:"琉光庭園 · 自訂畫面",platform:"自訂來源",locator:"自訂區域 R1",nested:"畫面區域"}]
  };
  // Fixture names are resolved once to IDs. User-created games never use names as keys.
  Object.values(fixtures).flat().forEach(f=>{f.gameId=games.find(g=>g.name===f.game)?.id||"";});
  const sources=new Map(), sourceList=name=>{
    if(!sources.has(name)) sources.set(name,[]);
    return sources.get(name);
  };
  let sourceSerial=0, sourceDraft=null, sourceAutoOpened=false, scenarioRows=[];
  function addSourceRecord(game,kind,f) {
    const list=sourceList(game);
    const platform=f.platform?.trim()||"自訂來源";
    const signature=JSON.stringify([kind,platform,f.locator,f.nested||"",f.region||""]);
    const old=list.find(x=>x.signature===signature);
    if(old) return {item:old,added:false};
    const item={id:++sourceSerial,kind,label:f.label||game,platform,
      locator:f.locator,nested:f.nested||"",region:f.region||"",signature};
    list.push(item);return {item,added:true};
  }
  games.forEach(g=>addSourceRecord(g.id,"installed",{label:g.name+" · 桌面示例",platform:"示例平台",locator:"示例項目 "+g.name}));
  const activeSources=new Map(games.map(g=>[g.id,sourceList(g.id)[0].id]));
  const activeSource=()=>sourceList(sp.gameKey()).find(x=>x.id===activeSources.get(sp.gameKey()));
  s.sourceStatus="confirmed";
  const sourceEpoch=new Map();
  // Epochs belong to individual source records, not to a game or display name.
  const bumpSource=item=>{if(item) sourceEpoch.set(item.id,(sourceEpoch.get(item.id)||0)+1);};
  const sourceKey=(scope=s.scope)=>{
    const item=activeSource();
    return s.sourceStatus==="confirmed"&&item?JSON.stringify([sp.gameKey(),item.id,sourceEpoch.get(item.id)||0,item.region||"",[...scope].sort()]):"";
  };
  const sourceReady=()=>s.sourceStatus==="confirmed"&&Boolean(activeSource());
  const validResult=()=>sourceReady()&&s.result&&s.result.sourceKey===sourceKey()&&s.result.contextKey===contextKey();
  sp.isSourceReady=sourceReady;sp.validResult=validResult;sp.sourceKey=sourceKey;
  // Checkpoints carry sample counts and identity only, without permissions or results.
  sp.checkpointExample=()=>{
    if(!sourceReady()||["emergency","taken","running","recording","training","paused"].includes(s.phase)) return null;
    return {gameId:sp.gameKey(),sourceId:activeSource().id,target:s.target,samples:s.samples};
  };
  sp.canRestoreCheckpoint=cp=>Boolean(cp&&sourceReady()&&cp.gameId===sp.gameKey()&&
    cp.sourceId===activeSource().id&&cp.target===s.target&&Number.isInteger(cp.samples)&&cp.samples>=0&&cp.samples<=50&&
    !["emergency","taken","running","recording","training","paused"].includes(s.phase));
  sp.restoreCheckpointExample=cp=>{
    if(!sp.canRestoreCheckpoint(cp)||!sp.control("stop")) return false;
    bumpSource(activeSource());s.samples=cp.samples;s.result=null;s.scope=[];s.authorized=false;
    s.trainingFailed=false;s.pausedFrom="";s.phase="stopped";sp.render();return true;
  };
  let artCount=0;
  const log=t=>{events.unshift(t);events.splice(8);};
  const projectKey=(game,target)=>JSON.stringify([game,target]);
  const contextKey=(scope=s.scope)=>JSON.stringify([sp.gameKey(),s.target,[...scope].sort()]);
  function snapshot() {
    return {game:s.game,gameId:sp.gameKey(),target:s.target,sourceId:activeSource()?.id||0,samples:s.samples,scope:[...s.scope],result:s.result?{...s.result}:null,trainingFailed:s.trainingFailed};
  }
  function restoreProject(p) {
    s.target=p.target;s.samples=p.samples;s.scope=[];
    // A saved result may only be used with the same source and target.
    s.result=p.result&&p.result.sourceKey===sourceKey(p.scope)&&
      p.result.contextKey===JSON.stringify([sp.gameKey(),p.target,[...p.scope].sort()])?{...p.result}:null;
    s.phase=s.result?"tested":"ready";s.authorized=false;s.pausedFrom="";s.trainingFailed=Boolean(p.trainingFailed);
  }
  const btn=(label,action,glyph="",kind="secondary",extra="")=>'<button type="button" class="'+kind+'" data-sp="player-'+action+'" data-focus="player-'+action+'" '+extra+'>'+(glyph?icon(glyph):"")+label+'</button>';
  const go=(label,route,glyph="",kind="secondary")=>'<button type="button" class="'+kind+'" data-go="'+route+'">'+(glyph?icon(glyph):"")+label+'</button>';
  const head=(k,t,d="")=>'<div class="view-head"><div><div class="eyebrow">'+k+'</div><h1>'+t+'</h1>'+(d?'<p class="muted">'+d+'</p>':"")+'</div></div>';
  const section=(t,extra="")=>'<div class="section-head"><h2>'+t+'</h2>'+extra+'</div>';
  const badge=t=>'<span class="chip"><i class="dot"></i>'+esc(t)+'</span>';
  const coverNames=["暮色山脊","環形星港","玻璃庭園"];
  const coverIndex=(g,i)=>g.coverMode==="custom"?g.art:i%3;
  const compatibility=g=>sourceList(g.id).some(x=>x.platform==="未知平台")?"未知平台 · 相容性未驗證":"相容性未驗證";
  const compatibilityNotice=item=>'<p class="player-compat-note"><strong>相容性提示 · '+(item?.platform==="未知平台"?"未知平台":"尚未驗證")+
    '</strong>。加入來源不代表擷取、學習或控制可用。以下操作僅為模擬授權。</p>';
  const phaseText=()=>({ready:"示範待續",recording:"錄製中",training:"訓練中",trained:"訓練完成",tested:"測試完成",running:"控制執行中",paused:"已暫停",taken:"玩家接管中",stopped:"已停止",emergency:"緊急停止"}[s.phase]||s.phase);
  const progress=()=>'<div class="progress" role="progressbar" aria-label="示範樣本" aria-valuemin="0" aria-valuemax="50" aria-valuenow="'+s.samples+'"><i style="width:'+Math.min(100,s.samples*2)+'%"></i></div><div class="row spread"><span class="muted small">示範樣本</span><strong>'+s.samples+' / 50</strong></div>';
  const blocked=()=>["emergency","taken"].includes(s.phase);
  function art(n,portrait=false) {
    const id="cover"+(++artCount);
    if(n%3===0) return '<div class="player-art dusk '+(portrait?"portrait":"")+'" role="img" aria-label="暮色山脊及瞭望站">'+sp.land(id)+'</div>';
    let art="";
    if(n%3===1) {
      let stars="";
      for(let i=0;i<70;i++) stars+='<circle cx="'+((i*137+23)%600)+'" cy="'+((i*i*19+17)%330)+'" r="'+(i%5===0?1.8:.8)+'" fill="#d9e6ff" opacity=".72"/>';
      art='<defs><linearGradient id="'+id+'" x2="1" y2="1"><stop stop-color="#111d39"/><stop offset=".55" stop-color="#414b83"/><stop offset="1" stop-color="#172439"/></linearGradient></defs><rect width="600" height="330" fill="url(#'+id+')"/>'+stars+'<circle cx="430" cy="105" r="72" fill="#8d98c5"/><path d="M359 107q63 26 140-26v47q-60 59-130 15Z" fill="#6a7eae"/><g transform="translate(289 204) rotate(-18)"><ellipse rx="170" ry="48" fill="none" stroke="#192c47" stroke-width="26"/><ellipse rx="170" ry="48" fill="none" stroke="#88d7e6" stroke-width="4"/><path d="M-140 0H140M0-44V44M-80-39 80 39M-80 39 80-39" stroke="#465d78" stroke-width="9"/><path d="M-24-17 22-17 37 0 20 18-23 18-36 0Z" fill="#91a9ba" stroke="#21364d" stroke-width="4"/><path d="M-14-8h27v9h-27z" fill="#79e1e4"/></g>';
    } else {
      art='<defs><linearGradient id="'+id+'" x2="0" y2="1"><stop stop-color="#355c65"/><stop offset="1" stop-color="#a0c7af"/></linearGradient></defs><rect width="600" height="330" fill="url(#'+id+')"/><path d="M0 181 75 123 137 161 224 105 302 155 379 111 468 150 530 109 600 141V330H0Z" fill="#547e71"/><path d="M0 250 190 202 374 202 600 242V330H0Z" fill="#315f53"/><path d="M214 330 281 203 337 203 405 330Z" fill="#94bbb2"/><path d="M255 330 294 209 324 209 361 330Z" fill="#c3d7bf"/><g stroke="#d0e5d2" stroke-width="4" fill="#88bcb1" fill-opacity=".52"><path d="M150 218V131l70-67h149l74 67v87Z"/><path d="M150 131h293L369 64H220Z"/><path d="M220 64v154m48-154v154m51-154v154m50-154v154M150 170h293"/></g>';
    }
    return '<div class="player-art '+(portrait?"portrait":"")+'" role="img" aria-label="原創遊戲封面"><svg viewBox="'+(portrait?'220 0 247 330':'0 0 600 330')+'" preserveAspectRatio="xMidYMid slice" aria-hidden="true">'+art+'</svg></div>';
  }
  function gameCards(indices,featured=false) {
    if(!indices.length) return '<section class="card"><h3>沒有符合的遊戲</h3><p class="muted">調整篩選條件後再試。</p>'+btn("清除篩選","clear")+'</section>';
    return '<div class="player-catalog '+(featured?"featured":layout)+'">'+indices.map(i=>{
      const g=games[i],o=organization[i],active=sp.gameKey()===g.id;
      return '<article class="card player-game">'+art(coverIndex(g,i),!featured&&layout!=="large")+
        '<div class="player-game-copy"><div class="eyebrow">'+esc(g.type)+'</div><h3>'+esc(displayName(g))+'</h3><p class="muted">'+esc(g.desc)+'</p>'+
        (active?badge("目前遊戲"):"")+'<p class="muted small">'+esc(compatibility(g))+'</p><div class="actions">'+btn("遊戲詳情","detail-"+i,"library")+
        (!featured?btn(o.favorite?"取消收藏":"收藏","favorite-"+i,"star","secondary",'aria-pressed="'+o.favorite+'"'):"")+'</div></div></article>';
    }).join("")+'</div>';
  }
  const allGames=()=>games.map((_,i)=>i);

  sp.searchItems=q=>games.filter(g=>displayName(g).toLowerCase().includes(q.toLowerCase()))
    .map(g=>({label:displayName(g),action:"player-detail-"+games.indexOf(g)}));
  function hero() {
    const g=gameById(sp.gameKey())||games[0];
    const cover=coverIndex(g,games.indexOf(g));
    return '<section class="player-hero '+(!s.prefs.hero?"no-art":"")+'">'+(s.prefs.hero?(cover===0?sp.land("homeHero"):art(cover)):"")+
      '<div class="player-hero-copy"><div class="eyebrow">最近使用 · 本機示例</div><h2>'+esc(g.name)+'</h2><p>'+esc(s.target)+' · '+esc(phaseText())+'</p>'+
      '<div class="actions">'+go("繼續核心體驗","learn","play","primary")+go("遊戲庫","library","library")+'</div></div>'+
      (s.prefs.hero&&cover===0?'<span class="player-credit">DUSK RIDGE · CONCEPT ART</span>':"")+'</section>';
  }
  sp.views.home=()=>{
    let out='<div class="view player-view"><div class="view-head"><h1>工作區總覽</h1><div class="actions">'+go("首次使用","first","play")+
      btn("重設示例","reset-preview","restore")+btn("編輯首頁 Widget","widgets","edit")+'</div></div>'+hero();
    const w=s.prefs.homeWidgets;
    for(const k of w.order) {
      if(!w.visible[k]) continue;
      if(k==="current") out+=section("接續示範",go("學習中心","learn","learn"))+'<section class="card row spread"><div><div class="eyebrow">目前目標</div><h3>'+esc(s.target)+'</h3><p class="muted">'+esc(s.game)+'</p></div>'+go("檢視流程","learn","play","primary")+'</section>';
      if(k==="progress") out+=section("任務進度")+'<section class="card stack">'+badge(phaseText())+progress()+'</section>';
      if(k==="games") out+=section("特色遊戲庫",go("開啟遊戲庫","library","library"))+gameCards(allGames().slice(0,3),true);
      if(k==="downloads") out+=section("元件下載")+'<section class="card row spread"><div><h3>按需元件</h3><p class="muted">'+Object.values(s.components).filter(Boolean).length+' 項已模擬安裝</p></div>'+go("管理元件","components","box")+'</section>';
      if(k==="tasks") out+=section("任務佇列",go("管理任務","tasks","tasks"))+'<section class="card"><p>'+queue.length+' 個示例任務</p></section>';
      if(k==="shortcuts") out+=section("工作區捷徑")+'<section class="card actions">'+go("學習中心","learn","learn")+go("遊戲監控","monitor","monitor")+go("設定","settings","settings")+'</section>';
      if(k==="activity") out+=section("最近活動")+'<section class="card stack">'+events.slice(0,4).map(t=>'<p>'+esc(t)+'</p>').join("")+'</section>';
    }
    return out+'</div>';
  };
  function options(items,current,empty) {
    return '<option value="">'+empty+'</option>'+items.map(x=>'<option value="'+esc(x)+'" '+(x===current?"selected":"")+'>'+esc(x)+'</option>').join("");
  }
  sp.views.library=()=>{
    if(detail) {
      const i=games.findIndex(g=>g.id===detail),g=games[i],o=organization[i];
      if(g) return '<div class="view player-view">'+btn("返回遊戲庫","back","library")+
        '<section class="card player-detail">'+art(coverIndex(g,i))+'<div class="stack"><div class="eyebrow">'+esc(g.type)+' · 虛構遊戲</div><h1>'+esc(displayName(g))+'</h1><p class="muted">'+esc(g.desc)+'</p></div></section>'+
        '<section class="card stack"><h2>示範路線</h2><p>'+esc(g.target)+'</p><div class="actions">'+btn(sp.gameKey()===g.id?"開啟學習中心":"選擇此遊戲","select-"+i,"play","primary")+
        btn(o.favorite?"取消收藏":"收藏","favorite-"+i,"star")+btn("分類與資料夾","organize-"+i,"edit")+btn("更換封面","cover-"+i,"layers")+'</div></section>'+
        '<section class="card stack"><h2>遊戲來源</h2><p class="muted">遊戲識別 · '+esc(g.id)+' · '+sourceList(g.id).length+
        ' 個已加入來源 · 加入不代表擷取、學習或控制已測試。</p><p class="chip">'+esc(compatibility(g))+'</p>'+btn("管理來源","source-manage-"+i,"layers")+btn("相容性表","compat-"+i,"list")+'</section></div>';
    }
    const ids=allGames().filter(i=>{const g=games[i],o=organization[i];return (!query||(g.name+" "+g.type).toLowerCase().includes(query.toLowerCase()))&&(!category||o.category===category)&&(!folder||o.folder===folder)&&(!favorites||o.favorite);});
    return '<div class="view player-view">'+head("工作區","遊戲庫","搜尋、整理及選擇本機示例遊戲。")+
      '<section class="card stack"><div class="actions">'+[["grid","網格","grid"],["list","列表","list"],["large","大型封面","layers"]].map(([v,t,i])=>btn(t,"layout-"+v,i,"secondary",'aria-pressed="'+(layout===v)+'"')).join("")+
      btn("新增遊戲","add","plus","primary")+'</div><div class="player-filters"><label>搜尋<input data-player-input="query" data-focus="player-query" value="'+esc(query)+'" placeholder="遊戲名稱或類型"></label>'+
      '<label>分類<select data-player-input="category" data-focus="player-category">'+options(categories,category,"全部分類")+'</select></label>'+
      '<label>資料夾<select data-player-input="folder" data-focus="player-folder">'+options(folders,folder,"全部資料夾")+'</select></label></div><div class="actions">'+
      btn("僅顯示收藏","favorites","star","secondary",'aria-pressed="'+favorites+'"')+btn("清除篩選","clear")+btn("新增分類","category","plus")+btn("新增資料夾","folder","plus")+'</div></section>'+
      section("遊戲項目",badge(ids.length+" / "+games.length))+gameCards(ids)+'</div>';
  };
  function showWidgets() {
    draftWidgets=JSON.parse(JSON.stringify(s.prefs.homeWidgets));drawWidgets();
  }
  function drawWidgets() {
    const available=Object.keys(widgetLabels).filter(k=>!draftWidgets.order.includes(k));
    sp.dialog("編輯首頁 Widget",'<div class="stack"><p class="muted">變更只在儲存後套用。還原 V3 不會刪除遊戲或成果。</p>'+
      draftWidgets.order.map((k,i)=>
      '<div class="row spread"><label><input type="checkbox" data-player-input="widget" data-focus="widget-visible-'+k+'" value="'+k+'" '+(draftWidgets.visible[k]?"checked":"")+'> '+widgetLabels[k]+'</label><div class="actions">'+
      btn("↑","up-"+k,"","secondary",'aria-label="'+widgetLabels[k]+' 向上" '+(i===0?"disabled":""))+
      btn("↓","down-"+k,"","secondary",'aria-label="'+widgetLabels[k]+' 向下" '+(i===draftWidgets.order.length-1?"disabled":""))+
      btn("移除","remove-widget-"+k,"close")+'</div></div>').join("")+
      (available.length?'<label>新增 Widget<select data-focus="widget-add-choice" id="widgetAddChoice">'+available.map(k=>'<option value="'+k+'">'+widgetLabels[k]+'</option>').join("")+'</select></label>'+
      btn("加入草稿","add-widget","plus"):"")+
      '<div class="actions">'+btn("還原 V3 預設","reset-widgets","restore")+
      '<button class="secondary" data-sp="close">取消</button>'+btn("儲存","save-widgets","check","primary")+'</div></div>');
  }
  const kindLabel=k=>sourceKinds.find(x=>x[0]===k)?.[1]||"自訂來源";
  // Parse locally without opening or logging a supplied link.
  function validDemoLink(value) {
    const raw=String(value).trim();
    const authority=/^[a-z][a-z0-9+.-]*:\/\/([^/?#]*)/i.exec(raw)?.[1];
    if(!authority||authority.includes("@")||/[\s?#]/.test(raw)) return false;
    try {
      const url=new URL(raw);
      if(url.username||url.password||url.search||url.hash||!url.hostname) return false;
      return (url.protocol==="https:"&&/\.(?:invalid|example)$/i.test(url.hostname))||
        /^demo(?:-[a-z0-9-]+)?:$/i.test(url.protocol);
    } catch (_) {return false;}
  }
  // A fixture supplies the source fields, never a replacement for a chosen game.
  const sourceGameAttr=id=>id?'data-source-game="'+esc(id)+'"':"";
  const draftDestination=()=>sourceDraft?.pinned?sourceDraft:null;
  function newDraft(kind="installed",index=null,destination=null) {
    if(index===null) index=destination?.existing?Math.max(0,fixtures[kind].findIndex(f=>f.gameId===destination.existing)):0;
    const f=fixtures[kind][index];
    const existing=destination?.existing??f.gameId??"";
    sourceDraft={kind,index,game:destination?.game??f.game,existing,pinned:Boolean(destination),
      locator:f.locator,platform:f.platform,nested:f.nested||"",region:"",range:"window",coverChoice:existing?"keep":"auto"};
  }
  // The same escaped summary identifies the target at every consent boundary.
  function sourceSummary(game,item) {
    if(!item) return '<div class="gs-preview"><strong>'+esc(game)+'</strong><span>來源尚未確認</span></div>';
    return '<div class="gs-preview gs-summary"><div class="gs-kicker">遊戲目標 · 模擬</div><strong>'+esc(game)+
      '</strong><span>'+esc(kindLabel(item.kind))+' · '+esc(item.platform)+'</span><code>'+esc(item.locator)+
      '</code><span>巢狀層級 · '+esc(item.nested||"直接來源")+'</span><span>區域 · '+
      esc(item.region||"完整目標視窗")+'</span></div>';
  }
  function sourcePreview() {
    const d=sourceDraft,existing=gameById(d.existing);
    const cover=["0","1","2"].includes(d.coverChoice)?Number(d.coverChoice):
      d.coverChoice==="keep"&&existing?coverIndex(existing,games.indexOf(existing)):games.length%3;
    return '<div class="gs-preview"><div class="gs-kicker">來源預覽 · 模擬</div>'+
      '<div class="player-cover-preview">'+art(cover)+'</div><strong>'+esc(existing?displayName(existing):d.game||"尚未命名")+
      '</strong><span>'+esc(kindLabel(d.kind))+' · '+esc(d.platform||"未指定平台")+'</span><code>'+esc(d.kind==="link"?(validDemoLink(d.locator)?d.locator.trim():"連結待驗證"):(d.locator||"尚未填寫來源"))+
      '</code><span>'+esc(d.nested||"直接來源")+' · '+esc(d.range==="region"?"指定區域 "+(d.region||"尚未填寫"):"完整目標視窗")+
      '</span><div class="gs-status">新增後仍須確認目標與逐項授權</div></div>';
  }
  function drawSources() {
    const d=sourceDraft;
    const sampleOptions=fixtures[d.kind].map((f,i)=>'<option value="'+i+'" '+(i===d.index?"selected":"")+'>'+esc(f.label)+'</option>').join("");
    const tabs=sourceKinds.map(([k,t,i])=>btn(t,"source-kind-"+k,i,"secondary",'aria-pressed="'+(k===d.kind)+'"')).join("");
    sp.dialog("新增遊戲來源",'<div class="gs-picker"><p class="muted">所有來源均為虛構資料，只在本次預覽使用。選擇入口後可修改示例並加入遊戲庫。</p>'+
      '<div class="gs-tabs" aria-label="來源入口">'+tabs+'</div>'+
      '<form class="gs-form" data-player-form="source"><div class="gs-fields">'+
      '<label>示例來源<select data-gs-field="index">'+sampleOptions+'</select></label>'+
      '<label>遊戲名稱<input data-gs-field="game" name="game" maxlength="40" required value="'+esc(d.game)+'"></label>'+
      '<label>加入方式<select data-gs-field="existing"><option value="">新增獨立遊戲</option>'+
      games.map(g=>'<option value="'+esc(g.id)+'" '+(d.existing===g.id?"selected":"")+'>'+esc("加入既有遊戲 · "+g.name+" · "+g.id)+'</option>').join("")+'</select></label>'+
      '<label>平台名稱<input data-gs-field="platform" maxlength="40" value="'+esc(d.platform)+'"></label>'+
      '<label>封面樣式<select data-gs-field="coverChoice">'+
      (d.existing?'<option value="keep" '+(d.coverChoice==="keep"?"selected":"")+'>保留現有封面</option>':"")+
      [["auto","示例自動封面"],...coverNames.map((n,i)=>[String(i),n])].map(([v,n])=>'<option value="'+v+'" '+(d.coverChoice===v?"selected":"")+'>'+esc(n)+'</option>').join("")+
      '</select></label>'+
      '<label class="gs-wide">'+(d.kind==="link"?"虛構網址或啟動連結":"示例來源識別")+
      '<input data-gs-field="locator" maxlength="160" required value="'+esc(d.locator)+'"></label>'+
      '<label>巢狀目標<select data-gs-field="nested">'+[["","無"],["遊戲畫面","遊戲畫面"],["瀏覽器／遊戲頁面","模擬器內瀏覽器／遊戲頁面"],["畫面區域","畫面區域"]].map(([v,t])=>'<option value="'+esc(v)+'" '+(d.nested===v?"selected":"")+'>'+esc(t)+'</option>').join("")+'</select></label>'+
      '<label>預定操作範圍<select data-gs-field="range"><option value="window" '+(d.range==="window"?"selected":"")+'>完整目標視窗</option><option value="region" '+(d.range==="region"?"selected":"")+'>指定區域</option></select></label>'+
      (d.range==="region"?'<label class="gs-wide">區域識別<input data-gs-field="region" maxlength="60" required value="'+esc(d.region)+'" placeholder="例如：區域 R1"></label>':"")+
      '</div><div id="gsPreview">'+sourcePreview()+'</div><p data-player-error role="status"></p>'+
      '<div class="actions"><button class="primary" type="button" data-preview-confirm>'+icon("plus")+'加入來源</button>'+
      btn("模擬辨識不到目標","source-unknown","stop","danger")+'</div></form>'+
      '<div class="gs-examples"><strong>操作示例</strong><div class="actions">'+
      btn("同平台多款遊戲","source-demo-platform","box")+btn("同款多入口","source-demo-multi","layers")+
      btn("同窗切換遊戲","source-demo-window","window")+btn("模擬器內瀏覽器","source-demo-nested","panel")+
      '</div></div></div>');
  }
  function addDialog(gameId="") {
    const game=gameById(gameId);
    if(gameId&&!game) {sp.toast("找不到所選遊戲，請重新選擇。");return;}
    newDraft("installed",null,game?{existing:game.id,game:game.name}:null);
    drawSources();
  }
  // The wrapper may request this once after its initial DOM load.
  sp.openSourcePicker=()=>{
    if(sourceAutoOpened) return;
    sourceAutoOpened=true;
    if(document.readyState==="loading") document.addEventListener("DOMContentLoaded",()=>addDialog(),{once:true});
    else addDialog();
  };
  function invalidateSource(revokeHistory=true) {
    if(s.phase==="emergency") {sp.toast("請先手動解除緊急停止");return false;}
    if(s.phase==="taken") {sp.toast("請先由玩家交還控制");return false;}
    // Clear the capture before any target is changed. No previous authority survives.
    sp.control("stop");
    if(revokeHistory) bumpSource(activeSource());
    s.phase="stopped";s.authorized=false;s.pausedFrom="";s.scope=[];s.result=null;
    s.sourceStatus="unconfirmed";s.trainingFailed=false;
    return true;
  }
  let pendingSource=null;
  // Revocation leaves samples and saved projects intact for manual revalidation.
  sp.revokeSourceOnEmergency=()=>{
    const current=s.sourceStatus==="confirmed"?activeSource():
      (pendingSource?.game===sp.gameKey()?pendingSource.item:null);
    bumpSource(current);
    s.result=null;s.sourceStatus="unconfirmed";
    // Reconfirming a target must not also apply a previously requested snapshot.
    pendingSource=current?{game:sp.gameKey(),item:current}:null;
  };
  function chooseSource(game,item) {
    const changed=game===sp.gameKey()&&item?.id!==activeSource()?.id;
    if(!item||!invalidateSource(changed)) return;
    if(game!==sp.gameKey()) {
      if(activeSources.get(game)!==item.id) bumpSource(sourceList(game).find(x=>x.id===activeSources.get(game)));
      const g=gameById(game);
      if(!g||!sp.selectGame(g.name,g.target,g.id)) return;
    }
    // selectGame may restore a session. Discard any restored permissions and results.
    s.phase="stopped";s.authorized=false;s.pausedFrom="";s.scope=[];s.result=null;s.trainingFailed=false;
    s.sourceStatus="unconfirmed";activeSources.set(game,item.id);pendingSource={game,item};
    sp.render();confirmSource();
  }
  function confirmSource(project=null) {
    if(!pendingSource) return;
    const {game,item}=pendingSource;
    // Only the original load dialog may offer to replace the working samples.
    pendingSource=project?{game,item,project}:{game,item};
    const replacement=project?'<p><strong>將載入 '+esc(project.samples)+' 筆示例，取代目前的 '+esc(s.samples)+' 筆示例。</strong></p>':"";
    sp.dialog(project?"確認遊戲目標並載入成果":"重新確認遊戲目標",'<div class="gs-picker">'+sourceSummary(gameName(game),item)+compatibilityNotice(item)+replacement+
      '<p>舊擷取、控制授權及測試已撤銷，錄製已清除。確認此目標後，請重新選擇擷取範圍並授權。</p>'+
      btn(project?"確認目標並載入 "+esc(project.samples)+" 筆示例":"確認此目標","source-confirm","check","primary")+'</div>');
  }
  function sourceManager(i) {
    const g=games[i];if(!g) return;
    const list=sourceList(g.id);
    sp.dialog("管理來源 · "+g.name,'<div class="gs-picker"><p class="muted">已加入只代表來源記錄存在。擷取、學習及控制須分別完成示例流程。</p>'+
      '<div class="gs-source-list">'+(list.length?list.map(item=>'<div class="gs-source-row"><div><strong>'+esc(item.label)+'</strong><span>'+
      esc(kindLabel(item.kind))+' · '+esc(item.platform)+'</span>'+sourceSummary(displayName(g),item)+
      (sp.gameKey()===g.id&&activeSources.get(g.id)===item.id?'<span class="gs-status">'+(sourceReady()?"目前來源":"待確認")+'</span>':"")+
      '</div>'+btn("切換至此來源","source-use-"+item.id,"check")+'</div>').join(""):'<p class="muted">尚未加入來源。</p>')+
      '</div>'+btn("新增來源","add","plus","primary",sourceGameAttr(g.id))+'</div>');
  }
  function sourceAction(a) {
    if(a.startsWith("source-manage-")) {sourceManager(Number(a.slice(14)));return;}
    if(a==="source-reconfirm") {if(pendingSource) confirmSource();else addDialog();return;}
    if(a.startsWith("source-kind-")) {
      const k=a.slice(12);if(fixtures[k]) {newDraft(k,null,draftDestination());drawSources();}return;
    }
    if(a==="source-unknown") {
      if(!invalidateSource()) return;
      pendingSource=null;sp.render();
      sp.dialog("無法辨識目標",'<div class="gs-picker"><div class="gs-warning">'+icon("stop")+
        '<strong>擷取及控制已停止</strong></div><p>已清除錄製並撤銷舊範圍與控制授權。請重新選擇並確認來源。</p>'+
        btn("重新選擇來源","add","window","primary")+'</div>');return;
    }
    if(a.startsWith("source-use-")) {
      const id=Number(a.slice(11));
      for(const [game,list] of sources) {const item=list.find(x=>x.id===id);if(item) {chooseSource(game,item);return;}}
      return;
    }
    if(a==="source-confirm") {
      if(!document.getElementById("dialog").open||!pendingSource||blocked()||sp.gameKey()!==pendingSource.game||activeSource()?.id!==pendingSource.item.id) return;
      const project=pendingSource.project;
      s.sourceStatus="confirmed";pendingSource=null;
      if(project) restoreProject(project);
      sp.close();sp.render();sp.toast("目標已確認，請重新確認擷取範圍");return;
    }
    if(a.startsWith("source-demo-use-")) {
      const row=scenarioRows[Number(a.slice(16))];if(!row) return;
      if(blocked()) {sp.toast("請先解除急停或交還控制");return;}
      const {item}=addSourceRecord(row.gameId,row.kind,row.fixture);
      chooseSource(row.gameId,item);return;
    }
    if(a.startsWith("source-demo-")) {
      const type=a.slice(12);
      const rows=type==="platform"?fixtures.installed.slice(0,2):
        type==="multi"?fixtures.link:type==="window"?fixtures.window.slice(0,2):fixtures.window.slice(2);
      const kind=type==="platform"?"installed":type==="multi"?"link":"window";
      // Browsing is read-only. Materialize only the explicitly selected row.
      scenarioRows=rows.map(f=>({game:f.game,gameId:f.gameId,kind,fixture:f}));
      sp.dialog("來源情境示例",'<div class="gs-picker"><p class="muted">選擇下列來源以模擬'+
        esc({platform:"同一平台的不同遊戲",multi:"同一遊戲的不同入口",window:"同一視窗切換遊戲",nested:"模擬器內瀏覽器目標"}[type])+
        '。選擇後須重新確認目標。</p><div class="gs-source-list">'+scenarioRows.map(({game,kind,fixture},i)=>
        '<div class="gs-source-row"><div><strong>'+esc(fixture.label)+'</strong>'+sourceSummary(game,{...fixture,kind})+
        '</div>'+btn("選擇此目標","source-demo-use-"+i,"check")+'</div>').join("")+
        '</div>'+btn("返回新增來源","add","restore","secondary",sourceGameAttr(draftDestination()?.existing))+'</div>');return;
    }
  }
  function coverDialog(i) {
    const g=games[i];if(!g) return;
    const value=g.coverMode==="custom"?String(g.art):"auto";
    sp.dialog("更換遊戲封面",'<form class="stack" data-player-form="cover">'+
      '<p class="muted">使用內建虛構插畫，不會讀取檔案或連結。</p><input type="hidden" name="game" value="'+i+'">'+
      '<label>封面樣式<select name="cover" data-player-input="cover" data-focus="cover-choice">'+
      [["auto","示例自動封面"],...coverNames.map((n,j)=>[String(j),n])].map(([v,n])=>'<option value="'+v+'" '+(v===value?"selected":"")+'>'+esc(n)+'</option>').join("")+
      '</select></label><div class="player-cover-preview" id="playerCoverPreview">'+art(coverIndex(g,i))+'</div>'+
      '<div class="actions"><button type="button" data-preview-confirm class="primary">儲存封面</button><button type="button" class="secondary" data-sp="close">取消</button></div></form>');
  }
  function organize(i) {
    pendingOrg={i,...organization[i]};
    sp.dialog("整理 "+games[i].name,'<form class="stack" data-player-form="organize"><label>分類<select name="category">'+options(categories,pendingOrg.category,"未指派")+'</select></label>'+
      '<label>資料夾<select name="folder">'+options(folders,pendingOrg.folder,"未指派")+'</select></label><button class="primary" type="button" data-preview-confirm>儲存指派</button></form>');
  }
  function create(kind) {
    createKind=kind;
    sp.dialog(kind==="category"?"新增分類":"新增資料夾",'<form class="stack" data-player-form="create"><label>名稱<input name="name" required maxlength="40"></label><p data-player-error role="status"></p><button class="primary" type="button" data-preview-confirm>建立</button></form>');
  }
  // Shared review copy remains informational and does not change authorization.
  function reviewRiskNotice() {
    return '<p class="player-compat-note"><strong>審閱草案 · 使用風險提示</strong><br>'+esc("使用 ShadowPlayer 前，請查閱遊戲及平台的服務條款與規則。部分遊戲禁止自動操作。技術相容不代表開發商或營運方允許使用。你可自行決定是否使用，並須遵守適用規則。違規可能導致帳戶受限、暫停或封禁。ShadowPlayer 無法保證帳戶不受影響，也不提供繞過反作弊或遊戲保護的功能。本提示不排除或限制依法不得排除或限制的責任。")+'</p>';
  }
  function compatibilityTable(i) {
    const g=games[i];if(!g) return;
    sp.dialog("遊戲相容性表",'<div class="stack"><h3>'+esc(displayName(g))+'</h3>'+
      '<p class="player-compat-note">相容性尚未實測。已加入來源不代表擷取、學習或控制已驗證。</p>'+reviewRiskNotice()+
      (sourceList(g.id).length?'<div class="player-table-scroll"><table class="player-compat-table"><thead><tr><th scope="col">來源</th><th scope="col">擷取</th><th scope="col">學習</th><th scope="col">控制</th></tr></thead><tbody>'+
      sourceList(g.id).map(item=>'<tr><th scope="row">'+esc(item.label)+'<br>'+esc(item.platform)+'<br>'+esc(item.locator)+
        '<br>'+esc(item.nested||"直接來源")+' · '+esc(item.region||"完整目標")+
        '</th><td>未測試</td><td>未測試</td><td>未測試</td></tr>').join("")+'</tbody></table></div>':'<p>尚未加入來源。</p>')+
      '<button type="button" class="secondary" data-sp="close">關閉</button></div>');
  }
  function scopeDialog(observe=false) {
    if(!sourceReady()) {sp.toast("請先重新確認遊戲來源");return;}
    if(blocked()||s.pausedFrom||["running","recording","training"].includes(s.phase)) {sp.toast("請先停止並交還控制");return;}
    const fields=observe?'<label><input type="checkbox" name="scope" value="遊戲畫面" required> 確認遊戲畫面唯讀預覽</label>':
      ["遊戲畫面","鍵盤操作","滑鼠視角"].map(t=>'<label><input type="checkbox" name="scope" value="'+t+'" '+(t==="遊戲畫面"?"required ":"")+(s.scope.includes(t)?"checked":"")+'> '+t+'</label>').join("");
    sp.dialog(observe?"確認唯讀畫面":"確認擷取與操作範圍",'<form class="stack gs-picker" data-player-form="'+(observe?"observe":"scope")+'">'+
      sourceSummary(gameName(sp.gameKey()),activeSource())+compatibilityNotice(activeSource())+
      '<p class="muted">畫面可單獨授權唯讀預覽。示範錄製另需至少一項操作範圍；控制須完成測試後再次明確授權。變更範圍會撤銷舊測試結果。</p>'+
      fields+'<p data-player-error role="status"></p><button class="primary" type="button" data-preview-confirm>'+(observe?"確認唯讀並前往監控":"確認示例範圍")+'</button></form>');
  }
  function canChange() {return sourceReady()&&!blocked()&&!["running","recording","training"].includes(s.phase)&&!s.pausedFrom;}
  function learnView() {
    const p=s.phase, active=["recording","training","running"].includes(p);
    let controls="";
    if(p==="emergency") controls=btn("手動解除緊急停止","unlock","restore","danger");
    else if(p==="taken") controls=btn("交還控制","return","check","primary");
    else if(!sourceReady()) controls=btn("重新選擇來源",pendingSource?"source-reconfirm":"add","layers","primary");
    else if(p==="recording") controls=btn("停止錄製並保留樣本","finish-record","stop","primary")+btn("暫停","pause","pause");
    else if(p==="training") controls=btn("完成模擬訓練","finish-train","check","primary")+btn("暫停訓練","pause","pause")+btn("模擬訓練失敗","fail","stop");
    else if(p==="running") controls=btn("前往監控","monitor","monitor","primary")+btn("暫停控制","pause","pause")+btn("玩家接管","takeover","shield");
    else if(s.trainingFailed&&["paused","stopped"].includes(p)) controls=btn("重試訓練","retry","restore","primary");
    else if(p==="paused"&&s.pausedFrom) controls=btn("繼續示例","resume","play","primary");
    else if((p==="paused"||p==="stopped")&&s.result) controls=btn("重新明確授權","authorize","shield","primary");
    else if(p==="trained") controls=btn("測試成果","test","check","primary");
    else if(p==="tested"&&validResult()) controls=btn("明確授權控制","authorize","shield","primary");
    else controls=btn(s.samples<50?"開始或補錄示範":"開始訓練",s.samples<50?"record":"train","play","primary");
    return '<div class="view player-view">'+head("核心體驗","學習中心","本機機器學習示例，無須額外 AI、金鑰或雲端帳戶。")+
      '<section class="card stack"><div class="row spread"><div><div class="eyebrow">目前遊戲</div><h2>'+esc(s.game)+'</h2></div>'+badge(phaseText())+'</div>'+
      '<div class="gs-source-summary"><div><strong>遊戲來源 · '+(sourceReady()?"已確認":"待確認")+'</strong><p class="muted">'+
      (sourceReady()?esc(activeSource().label):"舊來源不可沿用，請重新選擇目標。")+'</p></div><div class="actions">'+
      btn("選擇來源","add","layers")+(pendingSource&&!sourceReady()?btn("確認目標","source-reconfirm","check"):"")+'</div></div>'+
      '<label class="stack">示範目標<select data-player-input="target" data-focus="player-target" '+(!canChange()?"disabled":"")+'>'+[...new Set([s.target,...games.filter(g=>g.id===sp.gameKey()).map(g=>g.target),...(sp.gameKey()==="game-1"?["林間步道"]:[])])].map(t=>'<option '+(t===s.target?"selected":"")+'>'+esc(t)+'</option>').join("")+'</select></label>'+
      '<div class="actions">'+btn("確認擷取範圍","scope","shield","secondary",!canChange()?"disabled":"")+btn("觀察畫面（唯讀）","observe","monitor","secondary",!canChange()?"disabled":"")+'</div><p class="muted">擷取範圍 · '+(sourceReady()&&s.scope.length?esc(s.scope.join("、")):"待確認")+
      '</p><p class="muted">控制 · '+(sourceReady()&&s.authorized&&s.phase!=="emergency"?"已授權示例控制":"尚未授權")+'</p>'+progress()+'</section>'+
      section("核心流程")+'<div class="player-flow">'+["選擇目標與範圍","錄製及補錄","訓練","測試成果","授權控制","監控與接管"].map((t,i)=>'<div class="card"><span class="eyebrow">0'+(i+1)+'</span><h3>'+t+'</h3></div>').join("")+'</div>'+
      '<section class="card stack"><h2>目前操作</h2><p class="muted">'+(s.trainingFailed?"模擬訓練失敗，樣本仍保留。":"所有操作只改變本次預覽的記憶體狀態。")+'</p><div class="actions">'+controls+
      (active||p==="paused"?btn("停止任務","stop","stop","danger"):"")+
      (s.result?btn("檢視測試結果","results","check"):"")+'</div></section>'+
      '<section class="card stack"><h2>成果保存</h2><p class="muted">僅在本次預覽記憶體保存，依遊戲與目標區分。載入後須重新授權。</p><div class="actions">'+
      btn("保存成果","save-project","data","secondary",active||blocked()||s.pausedFrom?"disabled":"")+
      btn("重新載入","load-project","restore","secondary",active||blocked()||s.pausedFrom?"disabled":"")+'</div></section></div>';
  }
  sp.views.learn=learnView;
  const locales=[["zh-HK","繁體中文（香港）"],["zh-TW","繁體中文（台灣）"],["zh-CN","簡體中文（中國）"],
    ["en-US","English (US)"],["en-GB","English (UK)"],["ja-JP","日本語"],["ko-KR","한국어"]];
  sp.defaults.locale="zh-HK";if(!s.prefs.locale)s.prefs.locale="zh-HK";
  let hardwareExample="尚未檢查";
  const wizardSteps=["語言與地區","歡迎動畫","私隱配置","基本個人化","硬件檢查","加入示例遊戲","十關教學"];
  sp.views.first=()=>'<div class="view player-view">'+head("首次使用","設定工作區","步驟 "+(wizard+1)+" / "+wizardSteps.length+" · 可快速略過所有非必要步驟。")+
    '<section class="card stack"><div class="eyebrow">'+esc(wizardSteps[wizard])+'</div><h2>'+esc(wizardSteps[wizard])+'</h2>'+
    [
      '<p class="muted">選擇地區偏好。此設計預覽維持繁體中文。</p><label>語言與地區<select data-player-input="locale" data-focus="wizard-locale">'+
        locales.map(([v,n])=>'<option value="'+v+'" '+(s.prefs.locale===v?"selected":"")+'>'+esc(n)+'</option>').join("")+'</select></label>',
      '<p>歡迎使用 ShadowPlayer。可略過動畫，立即繼續。</p><div class="player-welcome">'+hero()+'</div>'+btn("略過動畫","wizard-next","play"),
      '<p>選擇私隱配置。敏感資訊遮罩預設開啟。</p><div class="actions">'+[["standard","標準"],["privacy","高私隱"],["offline","完全離線"]].map(([v,n])=>btn(n,"profile-"+v,"shield","secondary",'aria-pressed="'+(s.prefs.profile===v)+'"')).join("")+'</div>',
      '<p>選擇主題及首頁背景。</p><div class="actions">'+[["system","跟隨系統"],["light","淺色"],["dark","深色"]].map(([v,n])=>btn(n,"theme-"+v,"sun","secondary",'aria-pressed="'+(s.prefs.theme===v)+'"')).join("")+
        btn(s.prefs.hero?"關閉大型背景":"開啟大型背景","hero","layers")+'</div>',
      '<p>硬件檢查僅使用固定示例，不會讀取裝置。</p><p class="chip">結果 · '+esc(hardwareExample)+'</p>'+btn("選擇檢查示例","hardware","perf")+(hardwareExample!=="尚未檢查"?btn("檢視排解","hardware-help","restore"):""),
      '<p>可新增未知平台的虛構遊戲，或稍後在遊戲庫新增。</p>'+btn("新增遊戲示例","add","plus","primary"),
      '<p>十關教學可隨時重開。核心體驗不需帳戶或額外 AI。</p>'+btn("開啟十關教學","wizard-guide","guide","primary")
    ][wizard]+
    '<div class="actions">'+(wizard?btn("上一步","wizard-back"):"")+btn(wizard===wizardSteps.length-1?"完成":"下一步","wizard-next","play","primary")+
      btn("快速略過，返回首頁","wizard-skip")+'</div></section></div>';
  // Fixed lesson summaries are available as optional in-memory offline packs.
  const guidePacks=new Set();
  let guideOffline=false,guidePackChoice=0;
  const guideIsOffline=()=>guideOffline||s.prefs.offline||s.prefs.noSend;
  sp.views.guide=()=>'<div class="view player-view">'+head("教學中心","互動教學","十關示例可自由選擇。")+
    '<section class="card stack"><div class="eyebrow">第 '+(lesson+1)+' / 10 關</div><h2>'+lessons[lesson][0]+'</h2><p class="muted">'+lessons[lesson][1]+'</p>'+
    '<div class="actions">'+go("前往相關頁面",lessons[lesson][2],"play","primary")+(lesson?btn("上一關","lesson-prev"):"")+(lesson<9?btn("下一關","lesson-next"):"")+'</div>'+
    (guidePacks.has(lesson)?'<div class="player-guide-offline"><strong>離線圖文示例</strong>'+
      '<div class="player-guide-steps" aria-label="查看示例、操作、檢查結果">'+icon("guide")+'<span>查看示例</span><span aria-hidden="true">→</span>'+
      icon("play")+'<span>操作</span><span aria-hidden="true">→</span>'+icon("check")+'<span>檢查結果</span></div>'+
      '<p>'+esc(lessons[lesson][0])+' · '+esc(lessons[lesson][1])+'</p></div>':"")+
    '<p class="muted">基本十關文字始終可用。已下載的圖文示例可離線開啟。'+(guideIsOffline()?" 目前為離線示例。":"")+'</p>'+
    '<div class="actions">'+btn(guideOffline?"結束離線示例":"模擬離線","guide-offline")+
    btn("管理本關離線內容","guide-pack-"+lesson,"box")+'</div></section>'+
    section("關卡選擇")+'<div class="player-flow">'+lessons.map(([t],i)=>btn(String(i+1).padStart(2,"0")+" · "+t+(guidePacks.has(i)?" · 離線":""),"lesson-"+i,"","secondary",'aria-pressed="'+(lesson===i)+'"')).join("")+'</div></div>';
  function guidePackDialog(i) {
    if(!Number.isInteger(i)||i<0||i>=lessons.length) return;
    guidePackChoice=i;const installed=guidePacks.has(i);
    sp.dialog(installed?"移除離線示例":"下載離線示例",'<div class="stack"><h3>'+esc(lessons[i][0])+'</h3>'+
      '<p>'+(installed?"只移除本次圖文包，基本教學仍可使用。":"模擬下載本關圖文包，無網絡或檔案操作。")+'</p>'+
      '<p class="muted">'+(guideIsOffline()?"離線時已下載內容及基本文字仍可使用。":"下載後可切換離線示例查看適用範圍。")+'</p>'+
      btn(installed?"確認移除":"確認模擬下載","guide-pack-confirm-"+i,"check","primary",!installed&&(guideIsOffline()||s.phase==="emergency")?"disabled":"")+
      '<button class="secondary" data-sp="close">取消</button></div>');
  }
  // Queue entries reserve simulated resources only. Dispatch always requires an explicit action.
  const taskKinds={foreground:"前景收集",backgroundA:"背景示例 A",backgroundB:"背景示例 B"};
  let allowPreempt=false,taskInterruptible=false;
  const orderedTasks=()=>[...queue].sort((a,b)=>priorities.indexOf(b.priority)-priorities.indexOf(a.priority)||a.id-b.id);
  function taskBlock(q,ignored=new Set()) {
    if(s.phase==="emergency") return "緊急停止中，請手動解除";
    if(!sourceReady()) return "遊戲目標尚未確認";
    if(q.gameId!==sp.gameKey()||q.source!==sourceKey()||q.target!==s.target) return "遊戲、目標或範圍已變更，請重新加入";
    if(["taken","paused","recording","training"].includes(s.phase)) return "目前工作尚未結束或由玩家接管";
    if(q.kind==="foreground"&&!s.scope.includes("遊戲畫面")) return "請先確認遊戲畫面範圍";
    if(q.kind==="foreground"&&s.phase==="running") return "控制正在使用前景，請先停止";
    if(q.keys&&!s.scope.includes("鍵盤操作")) return "未確認鍵盤範圍";
    if(q.mouse&&!s.scope.includes("滑鼠視角")) return "未確認滑鼠範圍";
    const running=queue.filter(x=>x.status==="執行中"&&x.id!==q.id&&!ignored.has(x.id));
    if(q.kind==="foreground"&&running.some(x=>x.kind==="foreground")) return "前景收集資源使用中";
    if(q.kind!=="foreground"&&running.some(x=>x.kind===q.kind)) return "同一背景示例使用中";
    if(q.keys&&(running.some(x=>x.keys)||(s.phase==="running"&&s.scope.includes("鍵盤操作")))) return "鍵盤資源使用中";
    if(q.mouse&&(running.some(x=>x.mouse)||(s.phase==="running"&&s.scope.includes("滑鼠視角")))) return "滑鼠資源使用中";
    return "";
  }
  // Only explicitly interruptible lower-priority tasks may be suspended.
  function preemptCandidates(q) {
    if(!allowPreempt||s.phase==="emergency") return [];
    const victims=queue.filter(x=>x.status==="執行中"&&x.id!==q.id&&
      ((x.kind===q.kind)||(x.keys&&q.keys)||(x.mouse&&q.mouse)));
    if(!victims.length||victims.some(x=>!x.interruptible||priorities.indexOf(x.priority)>=priorities.indexOf(q.priority))) return [];
    return taskBlock(q,new Set(victims.map(x=>x.id)))?[]:victims;
  }
  sp.workspaceConflict=(scope=[],foreground=false)=>{
    const running=queue.filter(q=>q.status==="執行中");
    if(foreground&&running.some(q=>q.kind==="foreground")) return "前景收集資源使用中";
    if(scope.includes("鍵盤操作")&&running.some(q=>q.keys)) return "鍵盤資源使用中";
    if(scope.includes("滑鼠視角")&&running.some(q=>q.mouse)) return "滑鼠資源使用中";
    return "";
  };
  function nextTask() {
    const waiting=orderedTasks().filter(q=>q.status==="等待");
    return waiting.find(q=>!taskBlock(q)||preemptCandidates(q).length)||waiting[0];
  }
  function taskRow(q) {
    const reason=q.status==="等待"?taskBlock(q):"";
    return '<section class="card stack player-task"><div class="row spread"><div><div class="eyebrow">#'+q.id+' · '+esc(taskKinds[q.kind])+
      '</div><h3>'+esc(q.target)+'</h3><p class="muted">'+esc(q.game)+' · '+esc(q.priority)+'</p></div>'+badge(reason?"等待 · "+reason:q.status)+'</div>'+
      '<p class="muted small">資源 · '+esc([q.keys?"鍵盤":"",q.mouse?"滑鼠":""].filter(Boolean).join("、")||"無鍵鼠預留")+
      (q.interruptible?" · 可安全暫緩":" · 不可暫緩")+'</p>'+
      '<div class="actions">'+(q.status==="等待"?btn("取消排隊","task-cancel-"+q.id,"close"):"")+
      (q.status==="已暫緩"?btn("重新排隊","task-requeue-"+q.id,"restore"):"")+
      (q.status==="執行中"?btn("完成示例","task-finish-"+q.id,"check")+btn("停止示例","task-stop-"+q.id,"stop","danger"):"")+
      (q.status==="等待"?'<label>調整優先級<select data-player-input="task-priority" data-task-id="'+q.id+'" data-focus="task-priority-'+q.id+'">'+
        priorities.map(p=>'<option '+(p===q.priority?"selected":"")+'>'+p+'</option>').join("")+'</select></label>':"")+'</div></section>';
  }
  sp.views.tasks=()=>{
    const next=nextTask(),reason=next?taskBlock(next):"";
    return '<div class="view player-view">'+head("工作區","任務","依立即、高、中、低排序，同級依加入順序處理。所有資源均為示例。")+
      '<section class="card stack"><h2>新增示例任務</h2><div class="player-filters"><label>優先級<select data-player-input="priority" data-focus="task-new-priority">'+
      priorities.map(p=>'<option '+(p===taskPriority?"selected":"")+'>'+p+'</option>').join("")+'</select></label>'+
      '<label>任務類型<select data-player-input="task-kind" data-focus="task-new-kind">'+Object.entries(taskKinds).map(([k,v])=>
      '<option value="'+k+'" '+(k===taskKind?"selected":"")+'>'+v+'</option>').join("")+'</select></label></div>'+
      '<div class="actions">'+[["task-keys","鍵盤",taskKeys],["task-mouse","滑鼠",taskMouse],["task-interruptible","可安全暫緩",taskInterruptible]].map(([k,t,on])=>
      '<label><input type="checkbox" data-player-input="'+k+'" data-focus="'+k+'" '+(on?"checked":"")+'> '+t+'</label>').join("")+'</div>'+
      '<p class="muted">'+esc(gameName(sp.gameKey()))+' · '+esc(s.target)+'</p><div class="actions">'+
      btn("加入佇列","queue","plus","primary",!sourceReady()||blocked()?"disabled":"")+go("檢視範圍","learn","learn")+'</div></section>'+
      section("任務佇列")+'<section class="card stack"><label><input type="checkbox" data-player-input="allow-preempt" data-focus="task-allow-preempt" '+(allowPreempt?"checked":"")+' '+(s.phase==="emergency"?"disabled":"")+'> 允許安全暫緩可中斷的較低優先工作</label>'+
      '<p class="muted small">預設僅排隊。每次暫緩仍須確認，暫緩後需手動重新排隊。</p><p class="muted">'+
      (next?(reason?"下一項 · "+esc(reason):"下一項 · #"+next.id+" "+esc(taskKinds[next.kind])):"目前沒有等待中的任務。")+'</p>'+
      btn("處理下一項","task-dispatch","play","primary",!next||(reason&&!preemptCandidates(next).length)?"disabled":"")+
      '<p class="muted small">立即只提高排序。急停、範圍與控制授權仍然有效，玩家接管不會自動發生。</p></section>'+
      (queue.length?orderedTasks().map(taskRow).join(""):'<section class="card muted">目前沒有示例任務。</section>')+'</div>';
  };
  const downloadBlocked=()=>s.phase==="emergency"||s.prefs.offline||s.prefs.noSend;
  function componentStatus(id) {
    return s.components[id]?"已模擬安裝":({downloading:"模擬下載中",failed:"模擬下載失敗",stopped:"已停止下載"}[componentStages.get(id)]||"未下載");
  }
  sp.haltWorkspace=()=>{
    allowPreempt=false;taskInterruptible=false;
    queue.forEach(q=>{if(["等待","執行中","已暫緩"].includes(q.status)) q.status="已停止";});
    componentStages.forEach((stage,id)=>{if(stage==="downloading") componentStages.set(id,"stopped");});
  };
  sp.views.components=()=>'<div class="view player-view">'+head("工作區","元件管理","按需模擬下載與移除。核心學習可獨立使用。")+
    (downloadBlocked()?'<p class="chip">目前禁止模擬對外下載</p>':"")+
    '<div class="grid">'+components.map(c=>{
      const downloading=componentStages.get(c.id)==="downloading";
      return '<section class="card stack"><div class="eyebrow">選配元件</div><h2>'+esc(c.name)+'</h2><p class="muted">'+esc(c.desc)+'</p>'+
        badge(componentStatus(c.id))+'<div class="actions">'+(downloading?
        btn("完成示例","component-complete-"+c.id,"check","primary",downloadBlocked()?"disabled":"")+
        btn("模擬失敗","component-fail-"+c.id,"stop")+btn("停止下載","component-stop-"+c.id,"stop","danger"):
        btn(s.components[c.id]?"移除確認":"下載確認","component-"+c.id,"box","secondary",!s.components[c.id]&&downloadBlocked()?"disabled":""))+
        '</div></section>';
    }).join("")+'</div></div>';
  function component(id) {
    const c=components.find(x=>x.id===id);if(!c) return;
    const installed=s.components[id];
    sp.dialog(installed?"確認移除":"確認下載",'<div class="stack"><h3>'+esc(c.name)+'</h3><p>'+
      (installed?"只移除示例元件，保留進度、標註與學習成果。":"模擬按需下載，不會連線或變更檔案。")+'</p>'+
      (!installed&&downloadBlocked()?'<p class="muted">目前的急停或私隱配置禁止下載示例。</p>':"")+
      btn(installed?"確認模擬移除":"確認模擬下載","component-confirm-"+id,"check","primary",!installed&&downloadBlocked()?"disabled":"")+'</div>');
  }
  function dispatchDialog() {
    const q=nextTask();if(!q) return;
    const reason=taskBlock(q),victims=preemptCandidates(q);
    if(reason&&!victims.length) {sp.toast(reason);return;}
    sp.dialog("確認處理示例任務",'<form class="stack" data-player-form="task-start"><input type="hidden" name="id" value="'+q.id+'">'+
      '<p>#'+q.id+' · '+esc(taskKinds[q.kind])+' · '+esc(q.game)+' · '+esc(q.target)+'</p>'+
      compatibilityNotice(activeSource())+'<p class="muted">僅預留記憶體中的示例資源，不會擷取或送出鍵鼠操作。</p>'+
      (victims.length?'<input type="hidden" name="victims" value="'+victims.map(x=>x.id).sort((a,b)=>a-b).join(",")+'"><p>可暫緩較低優先任務 · '+esc(victims.map(x=>"#"+x.id).join("、"))+'</p>'+
        '<label><input type="checkbox" name="preempt" required> 我允許安全暫緩上述示例</label>':"")+
      '<label><input type="checkbox" name="consent" required> 我確認本次示例資源與範圍</label>'+
      '<button type="button" data-preview-confirm class="primary">開始示例</button></form>');
  }
  function resultDialog() {
    sp.dialog("模擬測試結果",'<div class="stack"><p>20 次測試中，16 次自主成功、2 次失敗、1 次未知、1 次人工接管。</p>'+
      '<div class="card"><strong>可判定自主成功率 · 16 / 18（88.9%）</strong></div><div class="card"><strong>全部測試自主完成比例 · 16 / 20（80%）</strong></div>'+
      '<p class="muted">未知及人工接管不計入可判定自主成功率。人工接管不算自主成功。</p></div>');
  }
  function authorize() {
    if(!sourceReady()||!["tested","paused","stopped"].includes(s.phase)||!s.result||s.pausedFrom) return;
    if(!s.scope.includes("遊戲畫面")||s.scope.length<2) {scopeDialog();return;}
    if(!validResult()) {
      s.result=null;s.authorized=false;s.phase=s.samples>=50?"trained":"ready";sp.render();sp.toast("範圍已變更，請重新測試");return;
    }
    sp.dialog("明確授權控制",'<form class="stack gs-picker" data-player-form="authorize">'+sourceSummary(gameName(sp.gameKey()),activeSource())+compatibilityNotice(activeSource())+
      '<p>確認 '+esc(s.target)+' 的示例控制範圍。</p>'+
      '<p class="muted">'+esc(s.scope.join("、"))+'</p>'+reviewRiskNotice()+'<label><input type="checkbox" name="consent" required> 我明確授權本次模擬控制</label>'+
      '<button type="button" data-preview-confirm class="primary">授權並前往監控</button></form>');
  }
  function action(a,sourceGame) {
    if(a.startsWith("source-")) {sourceAction(a);return;}
    if(a==="reset-preview") {
      if(location.href.startsWith("about:srcdoc")) {
        sp.dialog("重設示例",'<div class="stack"><p>請使用外層預覽的「重設」清除本次示例的記憶體狀態及設定。</p>'+
          '<button type="button" class="secondary" data-sp="close">關閉</button></div>');return;
      }
      sp.dialog("重設示例",'<div class="stack"><p>重設本次預覽的所有記憶體狀態及設定。</p>'+btn("確認重設","confirm-reset","restore","danger")+'</div>');return;
    }
    if(a==="confirm-reset") {location.reload();return;}
    if(a==="save-project") {
      if(!sourceReady()||blocked()||["running","recording","training"].includes(s.phase)||s.pausedFrom) return;
      savedProjects.set(projectKey(sp.gameKey(),s.target),snapshot());log("保存示例成果");sp.toast("成果已保存在本次預覽記憶體");sp.render();return;
    }
    if(a==="load-project") {
      if(blocked()||["running","recording","training"].includes(s.phase)||s.pausedFrom) return;
      const entries=[...savedProjects.values()];
      sp.dialog("重新載入成果",'<div class="stack">'+(entries.length?entries.map((p,i)=>
        btn(esc(displayName(gameById(p.gameId)) )+" · "+esc(p.target),"load-"+i,"restore")).join(""):'<p class="muted">尚未保存任何示例成果。</p>')+
        '<p class="muted">載入不會恢復控制權。</p></div>');return;
    }
    if(a.startsWith("load-")) {
      if(blocked()||["running","recording","training"].includes(s.phase)||s.pausedFrom) return;
      const p=[...savedProjects.values()][Number(a.slice(5))];if(!p) return;
      const changed=p.gameId!==sp.gameKey()||p.sourceId!==activeSource()?.id||!sourceReady();
      if(changed) {
        // The monitor may have its own recording preview even when the task is idle.
        // Clear it before selecting a game or presenting a confirmation dialog.
        sp.control("stop");
        if(!sp.selectGame(p.game,p.target,p.gameId)) return;
        const item=sourceList(p.gameId).find(x=>x.id===p.sourceId);
        if(item&&activeSources.get(p.gameId)!==item.id) {
          bumpSource(sourceList(p.gameId).find(x=>x.id===activeSources.get(p.gameId)));
          activeSources.set(p.gameId,item.id);
        }
        s.sourceStatus="unconfirmed";s.scope=[];s.result=null;s.authorized=false;s.pausedFrom="";s.phase="stopped";
        pendingSource=item?{game:p.gameId,item}:null;
        sp.close();sp.render();if(pendingSource) confirmSource(p);
        else sp.toast("無法確認已保存來源，請重新選擇目標");
      } else {
        restoreProject(p);sp.close();log("重新載入成果");sp.render();sp.toast("已載入成果，控制權尚未授權");
      }
      return;
    }
    if(a==="widgets") {showWidgets();return;}
    if(a.startsWith("up-")||a.startsWith("down-")) {
      const [dir,k]=a.split("-"),i=draftWidgets.order.indexOf(k),j=i+(dir==="up"?-1:1);
      if(i>=0&&j>=0&&j<draftWidgets.order.length) [draftWidgets.order[i],draftWidgets.order[j]]=[draftWidgets.order[j],draftWidgets.order[i]];
      drawWidgets();return;
    }
    if(a==="add-widget") {
      const k=document.getElementById("widgetAddChoice")?.value;
      if(k&&k in widgetLabels&&!draftWidgets.order.includes(k)) {draftWidgets.order.push(k);draftWidgets.visible[k]=true;drawWidgets();}
      return;
    }
    if(a.startsWith("remove-widget-")) {
      const k=a.slice(14);draftWidgets.order=draftWidgets.order.filter(x=>x!==k);delete draftWidgets.visible[k];drawWidgets();return;
    }
    if(a==="reset-widgets") {draftWidgets=JSON.parse(JSON.stringify(widgetDefaults));drawWidgets();return;}
    if(a==="save-widgets") {sp.close();sp.set("homeWidgets",draftWidgets);return;}
    if(a==="add") {addDialog(sourceGame);return;}
    if(a.startsWith("detail-")) {const g=games[Number(a.slice(7))];if(g) {detail=g.id;sp.go("library");}return;}
    if(a==="back") {detail="";sp.render();return;}
    if(a.startsWith("select-")) {
      const g=games[Number(a.slice(7))];
      if(!g) return;
      if(g.id===sp.gameKey()&&sourceReady()) {detail="";sp.go("learn");return;}
      const item=sourceList(g.id).find(x=>x.id===activeSources.get(g.id))||sourceList(g.id)[0];
      if(item) {chooseSource(g.id,item);return;}
      sourceManager(Number(a.slice(7)));return;
    }
    if(a.startsWith("layout-")) {layout=a.slice(7);sp.render();return;}
    if(a==="favorites") {favorites=!favorites;sp.render();return;}
    if(a==="clear") {query="";category="";folder="";favorites=false;sp.render();return;}
    if(a.startsWith("favorite-")) {const i=Number(a.slice(9));organization[i].favorite=!organization[i].favorite;sp.render();return;}
    if(a.startsWith("cover-")) {coverDialog(Number(a.slice(6)));return;}
    if(a.startsWith("organize-")) {organize(Number(a.slice(9)));return;}
    if(a==="category"||a==="folder") {create(a);return;}
    if(a.startsWith("profile-confirm-")) {
      const v=a.slice(16);sp.set("profile",v);
      if(v!=="standard") {
        sp.set("mask",true);
        ["sync","cloud","updates","downloadUpdates"].forEach(k=>sp.set(k,false));
        if(v==="offline") {sp.set("offline",true);sp.set("noSend",true);}
      }
      sp.close();sp.toast("配置已切換，敏感授權維持關閉");return;
    }
    if(a.startsWith("profile-")) {
      const v=a.slice(8);
      if(window.SP.previewProfile) {window.SP.previewProfile(v);return;}
      sp.dialog("切換私隱配置",'<div class="stack"><p>確認切換至 '+esc({standard:"標準",privacy:"高私隱",offline:"完全離線"}[v])+'？</p>'+
        '<p class="muted">高私隱及離線配置會關閉同步、雲端傳輸與更新。回到標準不會恢復已撤銷的權限。</p>'+
        btn("確認切換","profile-confirm-"+v,"shield","primary")+'</div>');return;
    }
    if(a.startsWith("theme-")) {sp.set("theme",a.slice(6));return;}
    if(a==="hero") {sp.set("hero",!s.prefs.hero);return;}
    if(a==="hardware") {
      sp.dialog("硬件檢查示例",'<form class="stack" data-player-form="hardware"><p>選擇要展示的結果，不會檢查實際裝置。</p>'+
        '<label>示例結果<select name="outcome" data-focus="hardware-outcome"><option>模擬通過</option><option>部分可用</option><option>模擬失敗</option></select></label>'+
        '<button class="primary" type="button" data-preview-confirm>顯示檢查結果</button></form>');return;
    }
    if(a==="hardware-help") {
      sp.dialog("硬件示例排解",'<div class="stack"><p>部分可用時可選純 CPU 示例或暫停進階功能。失敗時保留原設定，先檢視復原中心。</p>'+
        '<p class="muted">此處不會掃描硬件、讀取備份或改動裝置。</p>'+
        '<button class="secondary" data-go="recovery">前往復原中心</button><button class="secondary" data-sp="close">關閉</button></div>');return;
    }
    if(a==="wizard-guide") {lesson=0;sp.go("guide");return;}
    if(a==="wizard-skip") {wizard=0;sp.go("home");return;}
    if(a==="wizard-back"||a==="wizard-next") {
      if(a==="wizard-next"&&wizard===wizardSteps.length-1) {wizard=0;sp.go("home");return;}
      wizard=Math.max(0,Math.min(wizardSteps.length-1,wizard+(a==="wizard-next"?1:-1)));sp.render();return;
    }
    if(a==="guide-offline") {guideOffline=!guideOffline;sp.render();return;}
    if(a.startsWith("guide-pack-confirm-")) {
      const i=Number(a.slice("guide-pack-confirm-".length));if(i!==guidePackChoice||i<0||i>=lessons.length) return;
      if(guidePacks.has(i)) guidePacks.delete(i);
      else if(!guideIsOffline()&&s.phase!=="emergency") guidePacks.add(i);
      else {sp.toast("離線或急停時不可開始下載示例");return;}
      sp.close();sp.render();sp.toast("離線示例狀態已更新");return;
    }
    if(a.startsWith("guide-pack-")) {guidePackDialog(Number(a.slice("guide-pack-".length)));return;}
    if(a.startsWith("lesson-")) {
      const v=a.slice(7);lesson=v==="prev"?Math.max(0,lesson-1):v==="next"?Math.min(9,lesson+1):Number(v);sp.render();return;
    }
    if(a==="queue") {
      if(!sourceReady()||blocked()) {sp.toast("請先確認目標並解除停止狀態");return;}
      queue.push({id:++taskSerial,gameId:sp.gameKey(),game:gameName(sp.gameKey()),source:sourceKey(),target:s.target,
        priority:taskPriority,kind:taskKind,keys:taskKeys,mouse:taskMouse,interruptible:taskInterruptible,status:"等待"});
      log("已加入示例任務");sp.render();return;
    }
    if(a==="task-dispatch") {dispatchDialog();return;}
    if(a.startsWith("task-requeue-")) {
      const q=queue.find(x=>x.id===Number(a.slice("task-requeue-".length)));
      if(q?.status==="已暫緩"&&s.phase!=="emergency"&&sourceReady()&&q.source===sourceKey()&&q.gameId===sp.gameKey()&&q.target===s.target) {
        q.status="等待";sp.render();sp.toast("已重新排隊，需手動開始");
      } else sp.toast("來源或狀態已變更，請重新建立任務");
      return;
    }
    if(a.startsWith("task-cancel-")||a.startsWith("task-stop-")||a.startsWith("task-finish-")) {
      const id=Number(a.split("-").pop()),q=queue.find(x=>x.id===id);if(!q) return;
      if(a.startsWith("task-cancel-")&&q.status==="等待") q.status="已取消";
      else if(a.startsWith("task-stop-")&&q.status==="執行中") q.status="已停止";
      else if(a.startsWith("task-finish-")&&q.status==="執行中"&&!taskBlock(q)) q.status="已完成";
      sp.render();return;
    }
    if(a.startsWith("component-confirm-")) {
      const id=a.slice(18);if(!(id in s.components)) return;
      if(s.components[id]) {s.components[id]=false;componentStages.delete(id);sp.toast("已模擬移除，成果保留");}
      else {
        if(downloadBlocked()) {sp.toast("目前禁止下載示例");return;}
        componentStages.set(id,"downloading");sp.toast("模擬下載中");
      }
      sp.close();sp.render();return;
    }
    if(/^component-(complete|fail|stop)-/.test(a)) {
      const [,op,id]=a.split("-");if(componentStages.get(id)!=="downloading") return;
      if(op==="complete") {
        if(downloadBlocked()) {componentStages.set(id,"stopped");sp.toast("下載示例已停止");}
        else {s.components[id]=true;componentStages.delete(id);sp.toast("已模擬安裝");}
      } else {componentStages.set(id,op==="fail"?"failed":"stopped");sp.toast(op==="fail"?"模擬下載失敗，可重新確認":"下載示例已停止");}
      sp.render();return;
    }
    if(a.startsWith("component-")) {component(a.slice(10));return;}
    if(a.startsWith("compat-")) {compatibilityTable(Number(a.slice("compat-".length)));return;}
    if(a==="scope") {scopeDialog();return;}
    if(a==="observe") {scopeDialog(true);return;}
    if(a==="record") {
      if(blocked()||!sourceReady()||s.phase==="running"||s.phase==="training"||s.phase==="recording") return;
      if(!s.scope.includes("遊戲畫面")||s.scope.length<2) {scopeDialog();return;}
      const conflict=sp.workspaceConflict(s.scope,true);if(conflict) {sp.toast(conflict);return;}
      if(s.trainingFailed) return;
      s.authorized=false;s.result=null;s.phase="recording";log("開始示範錄製");sp.render();return;
    }
    if(a==="finish-record") {
      if(s.phase!=="recording") return;
      s.samples=Math.min(50,s.samples+8);s.phase="ready";log("保留錄製樣本");sp.render();return;
    }
    if(a==="train") {
      if(blocked()||!sourceReady()||!s.scope.includes("遊戲畫面")||s.scope.length<2||s.trainingFailed||s.samples<50||!["ready","stopped","trained","tested"].includes(s.phase)) return;
      s.phase="training";s.authorized=false;s.result=null;log("開始模擬訓練");sp.render();return;
    }
    if(a==="finish-train"&&s.phase==="training") {s.phase="trained";log("模擬訓練完成");sp.render();return;}
    if(a==="fail"&&s.phase==="training") {s.trainingFailed=true;sp.control("pause");return;}
    if(a==="retry"&&s.trainingFailed&&["paused","stopped"].includes(s.phase)) {
      s.trainingFailed=false;
      if(s.phase==="paused"&&s.pausedFrom==="training") sp.control("resume");
      else if(s.samples>=50) {s.phase="training";s.pausedFrom="";sp.render();}
      return;
    }
    if(a==="test"&&s.phase==="trained"&&sourceReady()&&s.scope.includes("遊戲畫面")&&s.scope.length>=2) {s.result={success:16,failed:2,unknown:1,takeover:1,contextKey:contextKey(),sourceKey:sourceKey()};s.phase="tested";log("完成模擬成果測試");sp.render();resultDialog();return;}
    if(a==="results") {resultDialog();return;}
    if(a==="authorize") {authorize();return;}
    if(a==="monitor") {sp.go("monitor");return;}
    const controls={pause:"pause",resume:"resume",takeover:"takeover",return:"return",stop:"stop",unlock:"unlock"};
    if(controls[a]) {sp.control(controls[a]);return;}
  }
  document.addEventListener("click",e=>{
    const studio=e.target.closest('[data-studio="record"],[data-studio="shot"],[data-studio="preview"],[data-studio="previewPause"],[data-studio="frame"],[data-studio="full"],[data-studio="frameFull"]');
    if(!studio) return;
    const stopping=studio.dataset.studio==="record"&&(s.phase==="recording"||(s.phase==="paused"&&s.pausedFrom==="recording"));
    if(stopping) return;
    if(!sourceReady()||s.phase==="emergency"||!s.scope.includes("遊戲畫面")) {
      e.preventDefault();e.stopImmediatePropagation();sp.toast("請先確認遊戲目標與畫面範圍並解除急停");return;
    }
    if(studio.dataset.studio==="record"&&sp.workspaceConflict(s.scope,true)) {
      e.preventDefault();e.stopImmediatePropagation();sp.toast(sp.workspaceConflict(s.scope,true));return;
    }
    if(studio.dataset.studio==="record"&&!s.scope.some(x=>["鍵盤操作","滑鼠視角"].includes(x))) {
      e.preventDefault();e.stopImmediatePropagation();sp.toast("唯讀預覽不可錄製示範，請先確認操作範圍");return;
    }
  },true);
  document.addEventListener("click",e=>{
    const b=e.target.closest('[data-sp^="player-"]');if(b&&!b.disabled) action(b.dataset.sp.slice(7),b.dataset.sourceGame);
  });
  document.addEventListener("input",e=>{
    const field=e.target.dataset.gsField;
    if(field&&sourceDraft) {
      if(["game","platform","locator","region"].includes(field)) {
        sourceDraft[field]=e.target.value;
        if(field==="game") sourceDraft.pinned=true;
        if(field==="game"&&sourceDraft.existing&&gameById(sourceDraft.existing)?.name!==sourceDraft.game) {
          sourceDraft.existing="";
          const select=document.querySelector('[data-gs-field="existing"]');if(select) select.value="";
        }
        const preview=document.getElementById("gsPreview");if(preview) preview.innerHTML=sourcePreview();
      }
      return;
    }
    if(e.target.dataset.playerInput==="query") {query=e.target.value;sp.render();}
  });
  document.addEventListener("change",e=>{
    const field=e.target.dataset.gsField;
    if(field&&sourceDraft) {
      const value=e.target.value;
      if(field==="index") newDraft(sourceDraft.kind,Number(value),draftDestination());
      else if(field==="existing") {sourceDraft.pinned=true;sourceDraft.existing=value;sourceDraft.coverChoice=value?"keep":"auto";if(value) sourceDraft.game=gameById(value)?.name||"";}
      else if(["nested","range","platform","locator","game","region","coverChoice"].includes(field)) sourceDraft[field]=value;
      if(["index","existing","range"].includes(field)) {
        drawSources();document.querySelector('[data-gs-field="'+field+'"]')?.focus({preventScroll:true});
      } else {
        const preview=document.getElementById("gsPreview");if(preview) preview.innerHTML=sourcePreview();
      }
      return;
    }
    const k=e.target.dataset.playerInput;if(!k||k==="query") return;
    if(k==="widget"&&draftWidgets) {draftWidgets.visible[e.target.value]=e.target.checked;return;}
    if(k==="cover") {
      const form=e.target.closest("form"),i=Number(form?.elements.game.value),g=games[i];
      const v=e.target.value,preview=document.getElementById("playerCoverPreview");
      if(g&&preview) preview.innerHTML=art(v==="auto"?i%3:Number(v));
      return;
    }
    if(k==="locale") {sp.set("locale",e.target.value);return;}
    if(k==="category") category=e.target.value;
    else if(k==="folder") folder=e.target.value;
    else if(k==="priority") taskPriority=e.target.value;
    else if(k==="task-kind") taskKind=e.target.value;
    else if(k==="task-keys") taskKeys=e.target.checked;
    else if(k==="task-mouse") taskMouse=e.target.checked;
    else if(k==="task-interruptible") taskInterruptible=e.target.checked;
    else if(k==="allow-preempt") allowPreempt=e.target.checked&&s.phase!=="emergency";
    else if(k==="task-priority") {
      const q=queue.find(x=>x.id===Number(e.target.dataset.taskId));
      if(q?.status==="等待"&&priorities.includes(e.target.value)) q.priority=e.target.value;
    }
    else if(k==="target") {
      if(!canChange()) return;
      if(s.target!==e.target.value) {
        sp.haltSupplements();const next=e.target.value;workspaces.set(projectKey(sp.gameKey(),s.target),snapshot());
        const prior=workspaces.get(projectKey(sp.gameKey(),next));
        if(prior) restoreProject(prior);
        else restoreProject({target:next,samples:0,scope:[],result:null});
        log("切換示範目標");
      }
    }
    sp.render();
  });
  document.addEventListener("preview-confirm",e=>{
    const form=e.target,k=form.dataset.playerForm;if(!k) return;
    e.preventDefault();const f=new FormData(form);
    if(k==="task-start") {
      const q=nextTask(),id=Number(f.get("id"));
      if(!q||q.id!==id||!f.get("consent")) return;
      const reason=taskBlock(q),victims=preemptCandidates(q);
      const victimIds=victims.map(x=>x.id).sort((a,b)=>a-b).join(",");
      if(reason&&(!victims.length||!f.get("preempt")||f.get("victims")!==victimIds)) {
        sp.close();sp.toast("資源或暫緩對象已變更，請重新確認");sp.render();return;
      }
      if(reason) victims.forEach(x=>{x.status="已暫緩";});
      q.status="執行中";sp.close();sp.render();sp.toast("已開始示例任務");return;
    }
    if(k==="cover") {
      const i=Number(f.get("game")),g=games[i],v=String(f.get("cover"));
      if(!g||!["auto","0","1","2"].includes(v)) return;
      g.coverMode=v==="auto"?"auto":"custom";if(v!=="auto") g.art=Number(v);
      sp.close();sp.render();sp.toast("封面已在本次示例更新");return;
    }
    if(k==="hardware") {
      const outcome=String(f.get("outcome")||"");
      if(["模擬通過","部分可用","模擬失敗"].includes(outcome)) {
        hardwareExample=outcome;sp.close();sp.render();sp.toast("硬件檢查示例已更新");
      }return;
    }
    if(k==="source"&&sourceDraft) {
      const d=sourceDraft, name=d.existing?gameById(d.existing)?.name:d.game.trim(), locator=d.locator.trim();
      const error=t=>{form.querySelector("[data-player-error]").textContent=t;};
      if(!name||!locator||(d.range==="region"&&!d.region.trim())) {error("請填寫遊戲名稱、來源及所選區域。");return;}
      if(d.kind==="link"&&!validDemoLink(locator)) {error("草稿已保留。請使用 .invalid、.example 或 demo-game 虛構連結，並移除使用者資訊、查詢及片段。");return;}
      if(d.existing&&!gameById(d.existing)) {error("找不到所選遊戲，請重新選擇。");return;}
      const id=d.existing||"game-"+(++gameSerial);
      if(!d.existing) {
        games.push({id,name,type:"自訂遊戲",target:"新示範路線",desc:"自訂虛構遊戲示例。",art:games.length%3});
        organization.push({favorite:false,category:"",folder:""});
      }
      const {item,added}=addSourceRecord(id,d.kind,{label:name+" · "+kindLabel(d.kind),platform:d.platform,
        locator,nested:d.nested,region:d.range==="region"?d.region.trim():""});
      const selectedGame=gameById(id);
      if(added&&selectedGame&&d.coverChoice!=="keep") {
        if(d.coverChoice==="auto") selectedGame.coverMode="auto";
        else if(["0","1","2"].includes(d.coverChoice)) {selectedGame.coverMode="custom";selectedGame.art=Number(d.coverChoice);}
      }
      if(added) {log("已加入來源 · "+name);sp.render();}
      sp.dialog(added?"來源已加入":"來源已存在",'<div class="gs-picker"><div class="gs-kicker">'+(added?"已加入":"已存在，未重複加入")+' · 模擬</div>'+sourceSummary(gameName(id),item)+
        '<p class="muted">擷取未測試 · 學習未測試 · 控制未測試</p><p>加入不會啟動遊戲或取得控制。可選擇此來源並重新確認目標。</p>'+
        '<div class="actions">'+btn("選擇此來源","source-use-"+item.id,"check","primary")+
        btn("繼續新增","add","plus","secondary",sourceGameAttr(d.pinned?id:""))+'</div></div>');return;
    }
    if(k==="create") {
      const name=String(f.get("name")||"").trim();
      const list=createKind==="category"?categories:folders;
      if(!name||list.some(n=>n.toLowerCase()===name.toLowerCase())) {form.querySelector("[data-player-error]").textContent="請輸入非空白且未使用的名稱。";return;}
      list.push(name);log("建立 "+name);sp.close();sp.render();sp.toast("已建立記憶體示例");return;
    }
    if(k==="organize"&&pendingOrg) {organization[pendingOrg.i].category=String(f.get("category"));organization[pendingOrg.i].folder=String(f.get("folder"));sp.close();sp.render();return;}
    if((k==="scope"||k==="observe")&&!blocked()&&sourceReady()&&!s.pausedFrom&&!["running","recording","training"].includes(s.phase)) {
      const scope=[...new Set(f.getAll("scope").map(String).filter(x=>["遊戲畫面","鍵盤操作","滑鼠視角"].includes(x)))];
      if(!scope.includes("遊戲畫面")) {form.querySelector("[data-player-error]").textContent="請確認遊戲畫面範圍。";return;}
      const changed=JSON.stringify([...s.scope].sort())!==JSON.stringify([...scope].sort());
      if(changed) {sp.haltSupplements();sp.onEmergency?.();}
      if(s.result && (s.result.contextKey!==contextKey(scope)||s.result.sourceKey!==sourceKey(scope))) {
        s.result=null;s.phase=s.samples>=50?"trained":"ready";
      }
      s.scope=scope;s.authorized=false;sp.close();sp.render();
      if(k==="observe") sp.go("monitor");
      sp.toast(scope.length===1?"已確認唯讀畫面，操作與控制未授權":"已確認示例範圍，控制仍須明確授權");return;
    }
    if(k==="authorize"&&["tested","paused","stopped"].includes(s.phase)&&validResult()&&!s.pausedFrom&&f.get("consent")) {
      s.authorized=true;s.phase="tested";
      if(sp.control("resume")) {log("明確授權示例控制");sp.go("monitor");}
      else {s.authorized=false;sp.render();}
    }
  });
})();
