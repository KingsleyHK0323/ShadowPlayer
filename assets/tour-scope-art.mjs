// Original visual design © Kingsley · CC BY-NC-SA 4.0
// Code: PolyForm Noncommercial License · OpenAI-Codex_VS_Designer

const ns = 'http://www.w3.org/2000/svg';
const instances = new WeakMap();
const clamp = n => Math.max(0, Math.min(1, n));
const ease = n => { const u = clamp(n); return u*u*(3-2*u); };
const mix = (a,b,t) => a+(b-a)*t;
const fmt = n => Number(n.toFixed(4));
const move = (el,x,y,s=1) => el.setAttribute('transform',
  'translate('+fmt(x)+' '+fmt(y)+') scale('+fmt(s)+')');
const opacity = (el,n) => el.setAttribute('opacity',String(fmt(clamp(n))));
const show = (el,on) => el.setAttribute('display',on?'inline':'none');

function node(doc,parent,tag,attrs) {
  const el=doc.createElementNS(ns,tag);
  for(const [key,value] of Object.entries(attrs)) el.setAttribute(key,String(value));
  parent.appendChild(el);
  return el;
}
function group(doc,parent,attrs={}) { return node(doc,parent,'g',attrs); }
function shapes(doc,parent,items) {
  for(const [tag,attrs] of items) node(doc,parent,tag,attrs);
}
const path = (d,fill,extra={}) => ['path',{d,fill,...extra}];
const line = (d,stroke,width,alpha=1) => path(d,'none',{
  stroke,'stroke-width':width,'stroke-opacity':alpha,'stroke-linecap':'round','stroke-linejoin':'round'
});
const rect = (x,y,width,height,fill,extra={}) => ['rect',{x,y,width,height,fill,...extra}];
const ellipse = (cx,cy,rx,ry,fill,alpha=1) => ['ellipse',{cx,cy,rx,ry,fill,opacity:alpha}];
const dot = (cx,cy,r,fill,alpha=1) => ['circle',{cx,cy,r,fill,opacity:alpha}];

// The same small landscape is used in the full view and its window previews.
function landscape(doc,parent) {
  const g=group(doc,parent);
  shapes(doc,g,[
    rect(0,0,480,170,'#07141d'),
    path('M0 32Q121 5 255 27T480 19V67Q362 47 241 56T0 64Z','#0d202b'),
    ellipse(241,47,186,18,'#1d4854',.24),
    ellipse(247,46,131,11,'#326978',.17),
    ellipse(257,45,78,6,'#4a8992',.13),
    dot(45,18,1,'#b3d6df',.55),dot(82,29,.8,'#b3d6df',.45),
    dot(152,14,1.1,'#b3d6df',.45),dot(225,22,.8,'#b3d6df',.52),
    dot(308,12,1,'#b3d6df',.48),dot(382,26,.9,'#b3d6df',.5),
    dot(441,15,1.2,'#b3d6df',.45),
    path('M0 69L34 58 63 62 97 47 128 58 163 48 197 59 230 49 264 57 300 45 335 56 369 43 402 54 438 42 480 51V92H0Z','#142a35'),
    path('M0 78L37 69 68 72 105 58 142 69 180 60 217 71 255 61 290 68 325 55 359 66 397 53 432 62 480 53V95H0Z','#10232e'),
    line('M0 78L37 69 68 72 105 58 142 69 180 60 217 71M290 68L325 55 359 66 397 53 432 62 480 53','#345362',1,.5),
    path('M0 82Q123 78 239 83T480 80V170H0Z','#0b1d28'),
    path('M0 103Q118 92 236 99T480 96V170H0Z','#0b1923'),
    ellipse(241,108,105,12,'#17404d',.32),
    ellipse(249,130,81,15,'#12303d',.28),
    line('M160 88H211M226 90H288M174 96H232M252 101H305M196 111H244M258 118H299M163 129H213M230 137H281M184 149H246M258 157H294','#39606d',1,.55),
    path('M0 108L140 108 163 101 153 118 136 124 120 143 95 170H0Z','#0a1620'),
    path('M0 118L135 116 153 111 136 124 120 143 95 170H0Z','#122833'),
    path('M0 105H137Q148 105 163 101L147 112Q143 115 133 115H0Z','#23505c'),
    line('M0 114H132Q143 114 149 109L161 103','#73dfe6',2),
    line('M0 131L97 128 134 124M0 150L80 145 116 141','#29414d',1,.7),
    path('M316 91L337 94H480V170H385L368 145 352 128 343 112Z','#0a1620'),
    path('M337 102H480V124L404 120 352 128Z','#142b35'),
    path('M316 91L337 88H480V100H347Q338 100 333 97Z','#26535f'),
    line('M319 92L337 99H480','#75dfe5',2),
    line('M352 125L404 118 480 123M370 146L418 139 480 144','#29414d',1,.7),
    line('M100 104Q240 -20 382 90','#507e91',1,.48),
    ellipse(382,91,24,6,'#a9793e',.2),
    ellipse(382,90,17,4,'#2c2921'),
    ['ellipse',{cx:382,cy:89,rx:13,ry:3,fill:'none',stroke:'#e7bb70','stroke-width':2}],
    ellipse(100,105,17,4,'#63dce6',.28),
    path('M89 84C89 76 94 71 100 71S111 76 111 84V98Q111 104 100 104T89 98Z','#79c8d5'),
    path('M92 83Q92 74 100 74T108 83V97Q108 101 100 101T92 97Z','#e7ffff'),
    line('M94 84Q94 77 98 76','#ffffff',1.5,.9)
  ]);
  return g;
}

function frame(doc,parent) {
  const g=group(doc,parent);
  shapes(doc,g,[
    path('M2 2H478V168H2Z','none',{stroke:'#85e5ed','stroke-width':1.5,'stroke-opacity':.55,'vector-effect':'non-scaling-stroke'}),
    line('M2 25V3H31M449 3H478V25M2 145V167H31M449 167H478V145','#a8f5f5',3),
    rect(0,76,5,18,'#92eff4'),rect(475,76,5,18,'#92eff4')
  ]);
  return g;
}
function backdrop(doc,parent) {
  shapes(doc,parent,[
    rect(0,0,480,170,'#06111a'),
    path('M0 103Q124 82 245 98T480 91V170H0Z','#0b1c27'),
    ellipse(240,105,180,16,'#1a3947',.28),
    line('M12 145H76M397 151H466M25 157H52M415 162H452','#294453',1,.4)
  ]);
}
function utility(doc,parent,variant) {
  const g=group(doc,parent);
  shapes(doc,g,[
    rect(0,0,142,78,'#091720',{rx:3,stroke:'#385969','stroke-width':1.5}),
    path('M3 1H139Q141 1 141 4V15H1V4Q1 1 3 1Z','#183340'),
    line('M1 15H141','#406474',1),
    dot(8,8,2,'#668d99'),dot(15,8,2,'#446875'),dot(22,8,2,'#446875')
  ]);
  if(variant===0) shapes(doc,g,[
    rect(8,23,37,46,'#112833'),line('M54 29H126M54 38H111M54 47H130M54 56H96','#527584',2,.65),
    line('M14 30H37M14 38H32M14 46H36','#3c5c6b',2)
  ]);
  else shapes(doc,g,[
    rect(9,23,124,45,'#102530'),
    path('M15 58L37 45 52 51 74 33 91 45 111 35 128 42V62H15Z','#254451'),
    line('M15 58L37 45 52 51 74 33 91 45 111 35 128 42','#5e8793',1.5,.7)
  ]);
  return g;
}
function occluder(doc,parent) {
  const g=group(doc,parent);
  shapes(doc,g,[
    rect(3,4,139,76,'#030b12',{rx:3,opacity:.55}),
    rect(0,0,142,78,'#10232f',{rx:3,stroke:'#55707d','stroke-width':1.5}),
    path('M3 1H139Q141 1 141 4V15H1V4Q1 1 3 1Z','#26414e'),
    dot(8,8,2,'#7c9aa5'),dot(15,8,2,'#52717e'),
    rect(8,23,31,46,'#1a3441'),
    line('M48 29H126M48 39H111M48 49H127M48 59H95','#537381',2,.75)
  ]);
  return g;
}
function mask(doc,parent) {
  const g=group(doc,parent);
  shapes(doc,g,[
    rect(0,0,142,78,'#102732',{stroke:'#7bcbd5','stroke-width':1.5}),
    rect(2,2,138,74,'#23434f',{opacity:.85}),
    line('M4 20L22 3M4 35L37 3M4 50L52 3M4 65L67 3M9 75L82 3M24 75L97 3M39 75L112 3M54 75L127 3M69 75L138 8M84 75L138 23M99 75L138 38M114 75L138 53M129 75L138 68','#70b3c0',2,.65)
  ]);
  return g;
}

function build(svg) {
  const doc=svg.ownerDocument;
  const root=group(doc,svg,{'data-scope-art':'','aria-hidden':'true','pointer-events':'none',transform:'translate(0 40)'});
  backdrop(doc,root);
  const world=group(doc,root);
  landscape(doc,world);
  const selection=frame(doc,world);
  const preview=group(doc,root);
  const crop=node(doc,preview,'svg',{x:0,y:0,width:480,height:170,
    viewBox:'64 18 352 128',preserveAspectRatio:'xMidYMid meet',overflow:'hidden'});
  landscape(doc,crop);
  frame(doc,preview);
  const altA=utility(doc,root,0),altB=utility(doc,root,1);
  const altFrame=frame(doc,altA);
  const blocked=occluder(doc,world);
  const redacted=mask(doc,world);
  const retained=group(doc,world);
  shapes(doc,retained,[
    path('M64 18H416V146H64Z M246 42H388V120H246Z','#62d5de',{
      'fill-rule':'evenodd','fill-opacity':.07
    }),
    line('M64 18H416V146H64Z M246 42H388V120H246Z','#a4f1f1',2,.85)
  ]);
  const confirm=group(doc,root);
  shapes(doc,confirm,[
    ellipse(0,1,13,5,'#9d6e32',.25),
    ['ellipse',{cx:0,cy:0,rx:9,ry:3,fill:'none',stroke:'#f2c679','stroke-width':2}],
    dot(0,0,2,'#ffe0a0')
  ]);
  return {root,world,selection,preview,altA,altB,altFrame,blocked,redacted,retained,confirm};
}
function selectRect(el,x,y,w,h) {
  el.setAttribute('transform','translate('+fmt(x)+' '+fmt(y)+') scale('+fmt(w/480)+' '+fmt(h/170)+')');
}
function worldPose(el,x,y,s) { move(el,x,y,s); }
function thumb(el,x,y,s) { move(el,x,y,s); }

export function paintScopeArt(svg,state) {
  if(!svg || !svg.ownerDocument) return;
  let art=instances.get(svg);
  if(!art) { art=build(svg); instances.set(svg,art); }
  const {root,world,selection,preview,altA,altB,altFrame,blocked,redacted,retained,confirm}=art;
  const page=state.index, shot=Math.min(2,Math.max(0,Math.floor(state.shot||0)));
  if(![3,4,5].includes(page)) { show(root,false); return; }
  show(root,true);
  // The fourth beat holds the completed third composition.
  const t=state.still ? 1 : state.shot>2 ? 1 : ease(Number.isFinite(state.fraction)?state.fraction:0);
  for(const el of [selection,preview,altA,altB,altFrame,blocked,redacted,retained,confirm]) show(el,false);
  if(page===3) {
    if(shot===0) {
      worldPose(world,mix(14,10,t),mix(6,4,t),mix(.94,.96,t));
    } else if(shot===1) {
      const split=ease((t-.55)/.45);
      worldPose(world,mix(10,7,split),mix(4,28,split),mix(.96,.66,split));
      show(selection,true);
      selectRect(selection,mix(10,64,t),mix(8,18,t),mix(460,352,t),mix(154,128,t));
    } else {
      worldPose(world,7,28,.66);
      show(selection,true);
      selectRect(selection,64,18,352,128);
      show(preview,true);
      const reveal=ease(t/.35);
      thumb(preview,334,mix(65,60,reveal),mix(.27,.30,reveal));
      opacity(preview,reveal);
    }
  } else if(page===4) {
    let s,x,y,tx,ts;
    if(shot===0) {
      s=mix(.66,.68,t); x=8; y=28;
      tx=337; ts=.285;
    } else if(shot===1) {
      s=mix(.68,.76,t); x=mix(8,7,t); y=mix(28,22,t);
      tx=mix(337,379,t); ts=mix(.285,.20,t);
    } else {
      s=mix(.76,.82,t); x=mix(7,8,t); y=mix(22,16,t);
      tx=mix(379,409,t); ts=mix(.20,.14,t);
    }
    worldPose(world,x,y,s);
    show(selection,true);
    if(shot===0) selectRect(selection,5,5,470,160);
    else selectRect(selection,64,18,352,128);
    show(altA,true); show(altB,true);
    thumb(altA,tx,shot===2?mix(34,40,t):mix(22,34,shot===1?t:0),ts);
    thumb(altB,tx,shot===2?mix(92,88,t):mix(83,92,shot===1?t:0),ts);
    if(shot===0) {
      show(altFrame,true);
      selectRect(altFrame,2,2,138,74);
    }
    if(shot===2) {
      show(confirm,true);
      move(confirm,x+416*s,y+146*s,mix(.65,1,t));
      opacity(confirm,mix(.35,.9,t));
    }
  } else {
    worldPose(world,10,4,.96);
    show(selection,true);
    if(shot===0) {
      selectRect(selection,mix(10,64,t),mix(8,18,t),mix(460,352,t),mix(154,128,t));
    } else if(shot===1) {
      selectRect(selection,64,18,352,128);
      const enter=ease(t/.68);
      show(blocked,true);
      move(blocked,mix(320,246,enter),mix(24,42,enter));
      opacity(blocked,1);
    } else {
      selectRect(selection,64,18,352,128);
      // Keep the obstructing window opaque until the mask fully covers it.
      const cover=ease(t/.52), retire=ease((t-.52)/.28);
      show(blocked,retire<1);
      move(blocked,246,42);
      opacity(blocked,1-retire);
      show(redacted,true); move(redacted,246,42);
      opacity(redacted,cover);
      show(retained,true);
      opacity(retained,ease((t-.52)/.35));
    }
  }
}
