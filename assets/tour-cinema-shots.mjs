// Original ShadowPlayer film artwork © Kingsley.
// Content CC BY-NC-SA 4.0. Code PolyForm Noncommercial. OpenAI-Codex_VS-Designer.

const NS = "http://www.w3.org/2000/svg";
let instance = 0;
const clamp = n => Math.max(0, Math.min(1, n));
const ease = n => { const t = clamp(n); return t * t * (3 - 2 * t); };
const ramp = (t, a, b) => ease((t - a) / (b - a));
const lerp = (a, b, t) => a + (b - a) * t;
const fmt = n => Number(n.toFixed(3));
const attr = (node, values) => {
  for (const [key, value] of Object.entries(values)) node.setAttribute(key, String(value));
  return node;
};

// The two excerpts use the original clock. The first four seconds of each
// major demonstration contain a complete miniature explanation.
function sceneAt(position) {
  const time = Math.max(0, Math.min(347999, Number.isFinite(position) ? position : 0));
  return { index: Math.floor(time / 12000), local: time % 12000 };
}

function quadratic(a, b, c, t) {
  const u = 1 - t;
  return { x: u*u*a.x + 2*u*t*b.x + t*t*c.x, y: u*u*a.y + 2*u*t*b.y + t*t*c.y };
}
function trace(a, b, c, t) {
  const p = quadratic(a, b, c, t);
  return `M${fmt(a.x)} ${fmt(a.y)} Q${fmt(lerp(a.x,b.x,t))} ${fmt(lerp(a.y,b.y,t))} ${fmt(p.x)} ${fmt(p.y)}`;
}
function place(node, x, y, scale = 1) {
  attr(node, { transform: `translate(${fmt(x)} ${fmt(y)}) scale(${fmt(scale)})` });
}
function visible(node, on) {
  const display = on ? "inline" : "none";
  if (node.getAttribute("display") === display) return;
  node.setAttribute("display", display);
  // Presentation attributes lose to site rules such as svg { display: block }.
  const style = (node.getAttribute("style") || "").split(";")
    .filter(part => part && !/^\s*display\s*:/i.test(part)).join(";");
  node.setAttribute("style", `${style ? style + ";" : ""}display:${display}!important`);
}

export function createTourCinema(stage) {
  const doc = stage.ownerDocument;
  const prefix = `sp38-cinema-${++instance}-`;
  const make = (tag, values = {}, parent = null) => {
    const el = attr(doc.createElementNS(NS, tag), values);
    if (parent) parent.appendChild(el);
    return el;
  };
  const root = make("svg", {
    "aria-hidden": "true", focusable: "false",
    style: "position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:hidden"
  });
  const defs = make("defs", {}, root);
  const gradient = (name, stops, radial = false) => {
    const g = make(radial ? "radialGradient" : "linearGradient",
      radial ? { id: prefix + name } : { id: prefix + name, x2: ".85", y2: "1" }, defs);
    for (const [offset, color, opacity = 1] of stops)
      make("stop", { offset, "stop-color": color, "stop-opacity": opacity }, g);
  };
  gradient("night", [[0,"#152e3b"],[.48,"#091821"],[1,"#050b12"]]);
  gradient("water", [[0,"#174654"],[.32,"#0e2936"],[1,"#050c14"]]);
  gradient("stone", [[0,"#367486"],[.18,"#173b4b"],[.7,"#102535"],[1,"#07121c"]]);
  gradient("rim", [[0,"#83e8ef"],[.4,"#267989"],[1,"#123344"]]);
  gradient("pearl", [[0,"#ffffff"],[.53,"#e6ffff"],[1,"#78c8d6"]]);
  gradient("glass", [[0,"#93f1f7",.85],[.5,"#3b9eb5",.68],[1,"#174259",.5]]);
  gradient("gold", [[0,"#ffe4a3"],[.5,"#d4a256"],[1,"#77512c"]]);
  gradient("halo", [[0,"#8af4f5",.34],[.55,"#299bb7",.13],[1,"#299bb7",0]], true);
  const paint = name => `url(#${prefix}${name})`;
  const path = (parent, d, fill, extra = {}) => make("path", { d, fill, ...extra }, parent);
  const ellipse = (parent, x, y, rx, ry, fill, extra = {}) =>
    make("ellipse", { cx:x, cy:y, rx, ry, fill, ...extra }, parent);
  const group = parent => make("g", {}, parent);
  const heroScene = group(root);
  const backdrop = make("rect", { fill: paint("night") }, heroScene);
  const hero = make("svg", { preserveAspectRatio:"xMidYMid meet", overflow:"hidden" }, heroScene);
  const landscape = group(hero);
  // Landscape is layered independently from the actor geometry.
  const terrain = group(landscape);
  make("rect", { width:1000, height:500, fill:paint("night") }, terrain);
  ellipse(terrain, 520, 198, 490, 145, paint("halo"));
  path(terrain, "M0 228 L72 188 122 208 206 148 275 206 347 172 421 218 513 161 600 204 680 159 748 207 836 164 916 204 1000 176 V280 H0Z", "#17313e");
  path(terrain, "M0 251 L92 219 153 234 250 197 317 225 407 194 496 237 581 207 662 229 743 194 832 230 911 200 1000 225 V285 H0Z", "#112b37");
  make("rect", { x:0,y:246,width:1000,height:254,fill:paint("water") }, terrain);
  path(terrain, "M0 246H1000", "none", { stroke:"#69aab5","stroke-opacity":.45,"stroke-width":1.5 });
  for (let i=0;i<19;i++) {
    const x = (i*173+47)%950, y = 19+(i*43)%154;
    ellipse(terrain,x,y,i%4===0?2.2:1.2,i%4===0?2.2:1.2,"#b1e3eb",{opacity:.34+(i%3)*.16});
  }
  for (let i=0;i<12;i++) {
    const x=(i*137+31)%930, y=267+i*18;
    path(terrain,`M${x} ${y}h${25+(i%4)*13}`,"none",
      {stroke:"#6cb4c3","stroke-opacity":.14,"stroke-width":1.4,"stroke-linecap":"round"});
  }
  const platform = parent => {
    const g=group(parent);
    path(g,"M-132 0L-116 18 -98 105 105 105 128 12 138 0Z",paint("stone"));
    path(g,"M-132 0Q-118-10-102-10H106Q126-10 138 0L112 9H-112Z",paint("rim"));
    path(g,"M-122 2H121","none",{stroke:"#8ce9ef","stroke-opacity":.65,"stroke-width":2});
    path(g,"M-98 20L-81 82M106 22L91 81","none",{stroke:"#2b5767","stroke-width":2});
    return g;
  };
  const left = platform(landscape), right = platform(landscape);
  const contact = ellipse(landscape,0,0,30,6,paint("halo"));
  const heroLine = path(landscape,"","none",{stroke:"#74e9ed","stroke-width":3,"stroke-linecap":"round","stroke-dasharray":"6 7"});
  const heroShadow = group(landscape), heroPlayer = group(landscape);
  function capsule(parent, shadow=false) {
    ellipse(parent,0,0,23,5,paint("halo"));
    path(parent,"M-15-44C-15-66-9-73 0-73S15-66 15-44V-17Q15-3 0-3T-15-17Z",
      paint(shadow?"glass":"pearl"),{stroke:shadow?"#60b7ca":"#a3f6f7","stroke-width":2});
    path(parent,"M-10-46Q-10-63-4-66M-10-19V-13","none",
      {stroke:shadow?"#96dce5":"#ffffff","stroke-width":2,"stroke-linecap":"round",opacity:.75});
  }
  capsule(heroShadow,true); capsule(heroPlayer);
  const brand = group(hero);
  path(brand,"M5 18C26-2 65-2 89 2L72 14C53 11 31 17 24 24C16 34 61 32 69 44C77 59 44 73 3 66L19 54C41 58 57 52 57 47C56 40 13 41 5 31Q0 25 5 18Z",paint("rim"));
  const word = make("text",{x:106,y:47,fill:"#ffffff","font-family":"system-ui,sans-serif","font-weight":720,"font-size":39,"letter-spacing":".2"},brand);
  word.textContent = "ShadowPlayer";

  const inset = make("svg",{viewBox:"0 0 600 300",preserveAspectRatio:"xMidYMid meet",overflow:"hidden"},root);
  const aura = ellipse(inset,300,150,294,146,paint("halo"));
  const demo = group(inset);
  const stageFloor = path(demo,"M40 238L153 228H460L558 238 527 257H73Z",paint("stone"));
  path(demo,"M45 237L153 228H460L555 237","none",{stroke:"#72d9e4","stroke-width":2.5,opacity:.75});
  const a = {x:95,y:226}, b = {x:294,y:4}, c = {x:505,y:226};
  const guide = path(demo,trace(a,b,c,1),"none",{stroke:"#376578","stroke-width":3,"stroke-dasharray":"5 7","stroke-linecap":"round"});
  const playerTrace = path(demo,"","none",{stroke:"#93f1f7","stroke-width":5,"stroke-linecap":"round"});
  const modelTrace = path(demo,"","none",{stroke:"#e7bb72","stroke-width":4,"stroke-linecap":"round"});
  const markers = [0,.55,1].map(t => {
    const p=quadratic(a,b,c,t), g=group(demo);
    place(g,p.x,p.y);
    ellipse(g,0,0,9,9,paint("stone"),{stroke:"#93f1f7","stroke-width":2});
    ellipse(g,0,0,3,3,"#d6ffff");
    return g;
  });
  const actor = group(demo), echo = group(demo);
  capsule(actor); capsule(echo,true);
  const diamond = make("path",{d:"M0-9L9 0 0 9-9 0Z",fill:paint("gold"),stroke:"#ffe3a1","stroke-width":1.5},demo);
  const gap = path(demo,"","none",{stroke:"#f6d28c","stroke-width":2,"stroke-dasharray":"3 4"});
  const symbols = group(inset);
  const focus = group(symbols);
  path(focus,"M-78-40V-61H-52M52-61H78V-40M-78 40V61H-52M52 61H78V40","none",
    {stroke:"#93f1f7","stroke-width":4,"stroke-linecap":"round"});
  const screen = group(symbols);
  path(screen,"M-65-43H65Q74-43 74-34V36Q74 43 65 43H-65Q-74 43-74 34V-34Q-74-43-65-43Z",paint("stone"),{stroke:"#6fb8c9","stroke-width":2});
  path(screen,"M-58 24L-29 4-8 13 15-10 41 4 58-8V28H-58Z",paint("glass"));
  const label = group(symbols);
  path(label,"M-53-32H28L54-8 28 32H-53Z",paint("glass"),{stroke:"#8de1e9","stroke-width":2});
  ellipse(label,23,-12,7,7,paint("gold"));
  const gate = group(symbols);
  path(gate,"M-9-52H9V52H-9Z",paint("stone"),{stroke:"#e0b56e","stroke-width":3});
  const folder = group(symbols);
  path(folder,"M-66-31H-19L-8-17H66V41H-66Z",paint("stone"),{stroke:"#75d5df","stroke-width":2});
  path(folder,"M-66-12H68L56 41H-66Z",paint("glass"),{stroke:"#87e0e5","stroke-width":2});
  const sheet = group(symbols);
  path(sheet,"M-34-49H16L38-27V48H-34Z",paint("stone"),{stroke:"#8ad9e2","stroke-width":2});
  path(sheet,"M16-49V-27H38M-21-13H23M-21 0H19M-21 13H12","none",
    {stroke:"#8ad9e2","stroke-width":2.5,"stroke-linecap":"round"});
  const box = group(symbols);
  path(box,"M-58-19L0-42 58-19 0 5Z",paint("rim"),{stroke:"#85dce4","stroke-width":2});
  path(box,"M-58-19V24L0 48 58 24V-19L0 5Z",paint("stone"),{stroke:"#518c9a","stroke-width":2});
  path(box,"M0 5V48M-10-37L46-15V17","none",{stroke:"#e1ba79","stroke-width":4});
  const ring = group(symbols);
  ellipse(ring,0,0,37,12,"none",{stroke:"#e8bd73","stroke-width":4});
  ellipse(ring,0,0,22,7,paint("gold"));
  const log = group(symbols);
  path(log,"M-34-49H16L38-27V48H-34Z",paint("stone"),{stroke:"#8ad9e2","stroke-width":2});
  path(log,"M16-49V-27H38M-20-15H22M-20-3H11M-20 10H3","none",
    {stroke:"#8ad9e2","stroke-width":2.5,"stroke-linecap":"round"});
  ellipse(log,17,24,13,13,paint("gold"),{stroke:"#ffe3a1","stroke-width":2});
  path(log,"M17 15V24L23 28","none",{stroke:"#24333a","stroke-width":2.5,"stroke-linecap":"round"});

  stage.appendChild(root);
  let destroyed=false;
  function render({position, reducedMotion=false, language="en", short=false}={}) {
    if (destroyed) return;
    const w=stage.clientWidth, h=stage.clientHeight;
    if (!(w>0 && h>0 && Number.isFinite(w) && Number.isFinite(h))) { visible(root,false); return; }
    visible(root,true);
    const {index,local}=sceneAt(position);
    attr(root,{viewBox:`0 0 ${w} ${h}`});
    attr(backdrop,{width:w,height:h});
    const opening=index===0, ending=index===28 && local>=7000;
    const heroOn=opening || ending;
    visible(heroScene,heroOn); visible(inset,false);
    if (heroOn) {
      const portrait=w/h<1.18, W=portrait?620:1000, H=portrait?740:500;
      attr(hero,{x:0,y:0,width:w,height:h,viewBox:`0 0 ${W} ${H}`});
      attr(terrain,{transform:`scale(${W/1000} ${H/500})`});
      const start=portrait?{x:115,y:520}:{x:179,y:354};
      const finish=portrait?{x:505,y:385}:{x:821,y:314};
      const apex=portrait?{x:310,y:125}:{x:500,y:-46};
      const ps=portrait ? .75 : 1;
      place(left,start.x,start.y,ps); place(right,finish.x,finish.y,ps);
      const p=ending || reducedMotion ? 1 : ramp(local,850,4800);
      const s=ending || reducedMotion ? 1 : ramp(local,2400,8400);
      const pp=quadratic(start,apex,finish,p), sp=quadratic(start,apex,finish,s);
      attr(heroLine,{d:trace(start,apex,finish,Math.max(p,s))});
      // Keep the landed echo visible beside the player, including in still mode.
      const separation=37*ps*ramp(s,.85,1);
      place(heroPlayer,pp.x,pp.y,ps); place(heroShadow,sp.x-separation,sp.y,ps);
      attr(heroShadow,{opacity:reducedMotion||ending?1:ramp(local,1900,2240)});
      const contactTime=ending||reducedMotion?1:ramp(local,8400,8800);
      attr(contact,{cx:finish.x,cy:finish.y,rx:30+18*contactTime,ry:6+3*contactTime,opacity:contactTime});
      place(brand,portrait?38:50,portrait?53:42,portrait ? .9 : 1);
      // Fade the entire scene together. An opaque backing must never cover
      // the previous frame while the foreground is still transparent.
      attr(heroScene,{opacity:ending && !reducedMotion?ramp(local,7000,7600):1});
      return;
    }
    const type = index===2?"monitor":index>=9&&index<=12?"teach":
      index>=13&&index<=16?"imitate":index>=17&&index<=19?"ai":
      index>=20&&index<=23?"data":index===25?"docs":index===28?"choices":null;
    if (!type) return;
    // Document and policy artwork is opt-in. Website must reserve the named
    // band outside the source viewport before setting this attribute.
    const portrait=w/h<1.18;
    const documentArt=type==="docs" || type==="choices";
    const band=stage.getAttribute("data-document-art-reserved");
    if (documentArt && band!=="bottom" && band!=="right") return;
    const rail=w<600?64:112;
    const region=documentArt
      ? band==="bottom"
        ? {x:w*.04,y:Math.max(52,h*.64),w:w-rail-w*.04,h:Math.max(0,h*.9-Math.max(52,h*.64))}
        : {x:w*.62,y:Math.max(52,h*.13),w:w*.38-rail,h:Math.max(0,h*.79-Math.max(52,h*.13))}
      : portrait?{x:w*.04,y:h*.59,w:w*.86,h:h*.27}:
        {x:w*.58,y:h*.13,w:w*.37,h:h*.66};
    const size=Math.min(region.w,region.h*2);
    if (documentArt && size<120) return;
    attr(inset,{x:region.x+(region.w-size)/2,y:region.y+(region.h-size/2)/2,width:size,height:size/2});
    visible(inset,true);
    attr(inset,{opacity:reducedMotion?1:Math.min(ramp(local,0,350),1-ramp(local,11500,12000))});
    visible(demo,type==="teach"||type==="imitate");
    visible(symbols,!(type==="teach"||type==="imitate"));
    for (const node of [focus,screen,label,gate,folder,sheet,box,ring,log]) visible(node,false);
    const show=(node,x,y,s=1)=>{visible(node,true);place(node,x,y,s);};
    if (type==="teach"||type==="imitate") {
      // Compress the introductory demonstration into the first four seconds
      // so both short edits retain its result. Later pages vary the emphasis.
      let p, q=0;
      if(type==="teach") {
        if(index===9) p=.55*ramp(local,150,1050)+.45*ramp(local,1200,2600);
        else p=lerp(index===10 ? .15 : .55,1,ramp(local,200,3000));
      } else {
        p=ramp(local,150,1800);
        q=ramp(local,700,3000)*(.72+ .28*ramp(local,3000,6000));
      }
      if(reducedMotion) {
        const step=local<1200?0:local<2700?1:2;
        p=type==="teach"?[.55,.8,1][step]:[.35,.75,1][step];
        if(type==="imitate") q=[.25,.55,.8][step];
      }
      const pp=quadratic(a,b,c,p);
      attr(playerTrace,{d:trace(a,b,c,p)}); place(actor,pp.x,pp.y,.78);
      visible(echo,type==="imitate"); visible(modelTrace,type==="imitate");
      visible(diamond,type==="imitate"); visible(gap,type==="imitate");
      if(type==="imitate") {
        const alt={x:294,y:89}, mp=quadratic(a,alt,c,q);
        attr(modelTrace,{d:trace(a,alt,c,q)}); place(echo,mp.x,mp.y,.72);
        attr(diamond,{transform:`translate(${fmt(mp.x)} ${fmt(mp.y+13)})`});
        const gp=quadratic(a,b,c,q);
        attr(gap,{d:`M${fmt(gp.x)} ${fmt(gp.y)}L${fmt(mp.x)} ${fmt(mp.y)}`,opacity:q>.2?1:0});
      }
      markers.forEach((node,i)=>visible(node,type==="teach" && p>=[0,.55,1][i]));
    } else if(type==="monitor") {
      const t=reducedMotion?1:ramp(local,200,2200);
      show(screen,300,150,1.65); show(focus,300,150,lerp(1.95,1.65,t));
    } else if(type==="ai") {
      const t=reducedMotion?1:ramp(local,150,2500);
      show(screen,122,150,.85); show(label,lerp(220,338,t),138,.82);
      show(gate,418,150,.95); show(ring,418,225,.7);
    } else if(type==="data") {
      const t=reducedMotion?1:ramp(local,150,2600);
      const step=local<4000?0:local<8000?1:2;
      if(index===22 || index===23) {
        if(step===0) { show(folder,190,177,.95); show(sheet,lerp(262,330,t),120,.83); }
        else if(step===1) show(box,300,155,1.45);
        else if(index===23) show(log,300,150,1.45);
        else { show(sheet,290,150,1.35); show(ring,355,195,.75); }
      } else {
        show(folder,150,177,.95); show(sheet,lerp(235,292,t),120,.83);
        if(index===21) show(box,437,165,.95);
      }
    } else if(type==="choices") {
      show(screen,164,150,1.05); show(focus,164,150,1.05);
      show(gate,332,150,.95); show(ring,422,200,.75);
    } else {
      show(sheet,190,150,1.25); show(focus,190,150,1.13);
      show(box,410,155,.75);
    }
    // Locale and short mode do not alter the original-time geometry.
    void language; void short; void aura; void stageFloor;
  }
  return {render,destroy() { if(!destroyed) { root.remove(); destroyed=true; } }};
}
