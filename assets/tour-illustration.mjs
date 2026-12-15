// Original illustrations and motion design © Kingsley
// Content: CC BY-NC-SA 4.0. Code: PolyForm Noncommercial License.
// OpenAI-Codex

const instances = new WeakMap();
let nextId = 0;
const limit = n => Math.max(0, Math.min(1, n));
const ease = n => { const x = limit(n); return x*x*(3-2*x); };
const beat = (t, a, b) => ease((t-a)/(b-a));
const mix = (a, b, t) => a+(b-a)*t;
const fmt = n => Number(n.toFixed(4));

// The fragments use only local vector geometry and instance-local paint servers.
const art = {
  player: `<ellipse cy="1" rx="30" ry="7" fill="url(#__P__glow)"/>
    <path d="M-19-55C-19-74-11-84 0-84S19-74 19-55V-20C19-8 11-2 0-2S-19-8-19-20Z" fill="url(#__P__white)" stroke="#9deff4" stroke-width="2"/>
    <path d="M-12-53Q-12-76 0-77Q12-74 12-54V-23Q12-9 0-8Q-12-10-12-23Z" fill="#fff" opacity=".48"/>
    <path d="M-13-52Q-13-68-6-74M-13-25V-18" fill="none" stroke="#fff" stroke-width="2.5" stroke-linecap="round"/>`,
  ghost: `<ellipse cy="1" rx="29" ry="6" fill="url(#__P__glow)" opacity=".6"/>
    <path d="M-21-55C-21-73-12-83 0-83S21-73 21-55V-20C21-7 12-1 0-1S-21-7-21-20Z" fill="url(#__P__glass)" stroke="#65c2d4" stroke-width="2"/>
    <path d="M-13-52Q-13-71-4-76M-13-24V-17" fill="none" stroke="#a8e7ee" stroke-width="2" stroke-linecap="round"/>`,
  tool: `<path d="M-55-14L-43 24Q-40 30-29 31L23 36Q33 35 41 26L55-5Z" fill="url(#__P__side)" stroke="#346573" stroke-width="2"/>
    <path d="M-55-14Q-54-22-41-25L8-36Q18-38 28-31L51-17Q60-10 51-5L6 9Q-2 12-13 7L-49-7Z" fill="url(#__P__top)" stroke="#79dfe6" stroke-width="2"/>
    <path d="M-38-15L9-27 35-14 1-3Q-4-2-10-5Z" fill="#16414d" stroke="#55a4b1" stroke-width="2"/>
    <path d="M-16-15L3-20 16-13-1-8Z" fill="url(#__P__gold)"/>`,
  focus: `<path d="M-65-45V-69Q-65-77-56-77H-32M32-77H56Q65-77 65-69V-45M-65 45V69Q-65 77-56 77H-32M32 77H56Q65 77 65 69V45" fill="none" stroke="#91edf2" stroke-width="4" stroke-linecap="round"/>
    <path d="M-61-59V59M61-59V59" stroke="#498999" stroke-width="1.5" opacity=".6"/>`,
  target: `<ellipse cy="5" rx="47" ry="13" fill="url(#__P__warmGlow)"/>
    <ellipse rx="35" ry="9" fill="#302b23" stroke="#a88044" stroke-width="2"/>
    <ellipse cy="-2" rx="25" ry="6" fill="none" stroke="#f1c77d" stroke-width="3"/>
    <ellipse cy="-3" rx="7" ry="2.5" fill="#ffe1a1"/>`,
  key: `<path d="M-42-14L-32 15Q-29 21-21 22L20 26Q28 26 33 20L43-5Z" fill="url(#__P__side)" stroke="#38616c" stroke-width="2"/>
    <path d="M-42-14Q-41-21-31-24L8-31Q16-32 23-26L40-15Q46-10 41-5L5 7Q-1 9-9 5L-37-7Z" fill="url(#__P__top)" stroke="#79dce4" stroke-width="2"/>
    <path d="M-29-15L8-24 28-13 0-4Z" fill="#163b47" stroke="#4797a6" stroke-width="1.5"/>`,
  sample: `<circle r="18" fill="url(#__P__glow)"/><circle r="8" fill="#163b48" stroke="#93f1f7" stroke-width="3"/><circle r="3" fill="#e6ffff"/>`,
  label: `<path d="M-48-12L-27-26 32-22 48-7 42 13-23 19-48 3Z" fill="url(#__P__side)" stroke="#457583" stroke-width="2"/>
    <path d="M-48-12L-27-26 32-22 48-7-23 3Z" fill="url(#__P__top)" stroke="#75d7df" stroke-width="2"/>
    <path d="M-26-12L-9-17 4-10-13-6Z" fill="url(#__P__gold)"/><path d="M9-16L23-18 34-10 20-8Z" fill="#79dce6"/>`,
  gate: `<path d="M-11-72L12-81 12 66-11 76Z" fill="url(#__P__side)" stroke="#457481" stroke-width="2"/>
    <path d="M-11-72L-23-78-23 69-11 76Z" fill="url(#__P__top)" stroke="#68bfca" stroke-width="2"/>
    <path d="M-31-68V61" stroke="#e6b769" stroke-width="3" stroke-linecap="round"/>`,
  model: `<path d="M-79 15L-36-8 64-5 80 12 45 35-55 35Z" fill="url(#__P__side)" stroke="#335b69" stroke-width="2"/>
    <path d="M-79 15L-36-8 64-5 80 12 44 23-54 23Z" fill="url(#__P__top)" stroke="#69c7d0" stroke-width="2"/>
    <path d="M-61-6L-20-27 59-23 68-11 27 8-50 8Z" fill="url(#__P__glass)" stroke="#6bc7d3" stroke-width="2"/>
    <path d="M-45-29L-11-49 48-46 57-33 23-15-37-15Z" fill="url(#__P__top)" stroke="#82e0e7" stroke-width="2"/>
    <path d="M-29-31L-7-43 32-41 12-28Z" fill="url(#__P__gold)" opacity=".8"/>`,
  game: `<path d="M-83-50L-70-60 70-60 83-49V49L71 58-71 58-83 48Z" fill="url(#__P__side)" stroke="#375c6b" stroke-width="2"/>
    <path d="M-72-48H72V46H-72Z" fill="#102731" stroke="#5a9ba9" stroke-width="2"/>
    <path d="M-63 26L-35 7-16 16 7-5 32 8 62-12V37H-63Z" fill="url(#__P__glass)"/>
    <path d="M-48-30H-36M-48-30V-19M45-30H34M45-30V-19" stroke="#78bec9" stroke-width="2" fill="none"/>
    <circle cx="0" cy="1" r="12" fill="#1b3039" stroke="#d2a65e" stroke-width="2" stroke-dasharray="3 4"/>`,
  licence: `<path d="M-43-70L30-70 48-51 48 64-43 70Z" fill="url(#__P__side)" stroke="#416774" stroke-width="2"/>
    <path d="M-49-74L23-74 42-54 42 60-49 65Z" fill="url(#__P__top)" stroke="#82ccd4" stroke-width="2"/>
    <path d="M23-74V-54H42" fill="#4b8994" stroke="#8cdce1" stroke-width="2"/>
    <path d="M-32-43H13M-32-31H25M-32-19H11" stroke="#8fc9d0" stroke-width="3" stroke-linecap="round"/>
    <circle cx="8" cy="27" r="16" fill="url(#__P__gold)" stroke="#f0c77c" stroke-width="2"/>
    <path d="M0 40L-4 55 8 48 19 54 17 39" fill="#b6874a"/>`,
  terminal: `<path d="M-92-50L-78-63 82-63 94-51V52L80 63-79 63-92 52Z" fill="url(#__P__side)" stroke="#3b6271" stroke-width="2"/>
    <path d="M-80-50H82V50H-80Z" fill="#0c202a" stroke="#6db2bd" stroke-width="2"/>
    <path d="M-66-28L-56-20-66-12M-49-10H-34" fill="none" stroke="#efc578" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>
    <path d="M-20-22H48M-65 6H29M-65 21H57M-65 35H-5" stroke="#57919f" stroke-width="3" stroke-linecap="round"/>`,
  worker: `<path d="M-66-25L-30-43 55-40 70-23 65 30 34 45-57 39-66 24Z" fill="url(#__P__side)" stroke="#365a68" stroke-width="2"/>
    <path d="M-66-25L-30-43 55-40 70-23 34-8-57-9Z" fill="url(#__P__top)" stroke="#73cbd4" stroke-width="2"/>
    <path d="M-30-24L-11-34 28-32 13-20Z" fill="url(#__P__glass)" stroke="#8edce2" stroke-width="2"/>
    <path d="M-48 7H-26M-17 7H5M15 7H32" stroke="#69a8b4" stroke-width="4" stroke-linecap="round"/>`,
  host: `<path d="M-70-29L-31-48 55-44 74-27 69 28 32 47-59 39-70 21Z" fill="url(#__P__side)" stroke="#355b69" stroke-width="2"/>
    <path d="M-70-29L-31-48 55-44 74-27 32-8-59-10Z" fill="url(#__P__top)" stroke="#80d8df" stroke-width="2"/>
    <path d="M-47-27L-26-38 38-35 17-24Z" fill="#17343f" stroke="#5bb1bd" stroke-width="2"/>`,
  plug: `<path d="M-66-23L-31-41 21-37 37-21 31 19-3 37-56 32-66 17Z" fill="url(#__P__side)" stroke="#3d6471" stroke-width="2"/>
    <path d="M-66-23L-31-41 21-37 37-21-3-4-56-7Z" fill="url(#__P__top)" stroke="#78cdd5" stroke-width="2"/>
    <path d="M28-15L51-23 58-15 36-6M29 0L52-8 59 0 36 9" fill="url(#__P__gold)" stroke="#d4aa64" stroke-width="1.5"/>`,
  socket: `<path d="M-51-26L-21-41 40-38 53-24 49 22 19 38-42 33-51 17Z" fill="url(#__P__side)" stroke="#365c69" stroke-width="2"/>
    <path d="M-51-26L-21-41 40-38 53-24 19-8-42-9Z" fill="url(#__P__top)" stroke="#70c3cd" stroke-width="2"/>
    <path d="M-33 2L-10 0V17L-33 18ZM-2 0L18-3V13L-2 16Z" fill="#081a23" stroke="#7197a0" stroke-width="2"/>`,
  pack: `<path d="M-79-3L-36-24 65-20 80-4 72 47-54 49-79 27Z" fill="url(#__P__side)" stroke="#3a6472" stroke-width="2"/>
    <path d="M-79-3L-36-24 65-20 80-4 43 12-54 11Z" fill="url(#__P__top)" stroke="#75c7d0" stroke-width="2"/>
    <path d="M-45-25L-12-42 57-38 66-27 31-10-37-11Z" fill="url(#__P__glass)" stroke="#82dce3" stroke-width="2"/>
    <path d="M-14-27L6-37 22-34 3-24Z" fill="url(#__P__gold)"/>`,
  shield: `<path d="M0-63L48-46 43 5Q38 35 0 60Q-38 35-43 5L-48-46Z" fill="url(#__P__side)" stroke="#47727f" stroke-width="2"/>
    <path d="M0-57L40-42 35 3Q31 29 0 49Q-31 29-35 3L-40-42Z" fill="url(#__P__glass)" stroke="#82d8df" stroke-width="2"/>
    <path d="M-14-7Q-14-22 0-22Q14-22 14-7V4H-14Z" fill="url(#__P__gold)"/>
    <path d="M-20 0H20V23H-20Z" fill="url(#__P__top)" stroke="#8ad6dd" stroke-width="2"/>`,
  aperture: `<ellipse rx="48" ry="44" fill="url(#__P__side)" stroke="#447483" stroke-width="2"/>
    <ellipse rx="38" ry="34" fill="url(#__P__top)" stroke="#83dae1" stroke-width="2"/>
    <path d="M0-24L22-12 25 10 5 25-20 17-26-7Z" fill="#0a202b" stroke="#6baebb" stroke-width="2"/>
    <path d="M0-24L-4-8 22-12M25 10L7 3 5 25M-20 17L-7 5-26-7" fill="none" stroke="#4f9eac" stroke-width="2"/>`,
  permit: `<path d="M-39-18L-11-34 31-31 42-17 37 18 9 34-30 29-39 14Z" fill="url(#__P__side)" stroke="#426877" stroke-width="2"/>
    <path d="M-39-18L-11-34 31-31 42-17 9-2-30-4Z" fill="url(#__P__top)" stroke="#73c6cf" stroke-width="2"/>
    <ellipse cx="1" cy="-18" rx="15" ry="8" fill="url(#__P__gold)" stroke="#f1ce8d" stroke-width="2"/>`,
};

const defs = `<defs>
  <linearGradient id="__P__side" x2=".2" y2="1"><stop stop-color="#254955"/><stop offset=".4" stop-color="#112a35"/><stop offset="1" stop-color="#07121a"/></linearGradient>
  <linearGradient id="__P__top" x2=".85" y2="1"><stop stop-color="#1b4552"/><stop offset=".48" stop-color="#327383"/><stop offset="1" stop-color="#15323e"/></linearGradient>
  <linearGradient id="__P__glass" x2="1" y2="1"><stop stop-color="#a6eaf0" stop-opacity=".75"/><stop offset=".5" stop-color="#4093ae" stop-opacity=".7"/><stop offset="1" stop-color="#244c69" stop-opacity=".43"/></linearGradient>
  <linearGradient id="__P__white" x2=".85" y2="1"><stop stop-color="#fff"/><stop offset=".45" stop-color="#edffff"/><stop offset=".8" stop-color="#a5e4eb"/><stop offset="1" stop-color="#4d9db1"/></linearGradient>
  <linearGradient id="__P__gold" x2=".8" y2="1"><stop stop-color="#ffe3a6"/><stop offset=".48" stop-color="#d9a65e"/><stop offset="1" stop-color="#79552e"/></linearGradient>
  <radialGradient id="__P__glow"><stop stop-color="#b7ffff" stop-opacity=".85"/><stop offset=".4" stop-color="#57d9e5" stop-opacity=".4"/><stop offset="1" stop-color="#36b9cf" stop-opacity="0"/></radialGradient>
  <radialGradient id="__P__warmGlow"><stop stop-color="#ffe2a1" stop-opacity=".8"/><stop offset=".4" stop-color="#d8a14c" stop-opacity=".3"/><stop offset="1" stop-color="#c38d40" stop-opacity="0"/></radialGradient>
  ${Object.entries(art).map(([name, markup]) => `<g id="__P__${name}">${markup}</g>`).join('')}
</defs>`;

// Each cue has its own composition. The unused shots are intentionally absent.
const cues = [
  [1,0,'jump',['player','target']], [1,1,'tools',['player','tool']], [1,2,'focus',['player','focus']],
  [9,0,'jump',['player','target']], [9,2,'steps',['key','key','key','sample','sample','sample']],
  [17,0,'opinion',['model','label']], [17,1,'suggest',['model','label','gate']], [17,2,'review',['label','gate','permit']],
  [24,0,'model',['model','sample']], [24,1,'unknown',['game','target']], [24,2,'licence',['licence','focus']],
  [25,0,'commands',['terminal','key']], [25,1,'interface',['host','worker']], [25,2,'compare',['player','ghost','target']],
  [26,2,'adapter',['plug','socket']],
  [27,0,'commands',['terminal','worker']], [27,1,'export',['model','pack']], [27,2,'adapter',['plug','socket']],
  [28,0,'choices',['player','permit','permit']], [28,1,'privacy',['shield','aperture','key']]
];
const lookup = new Map(cues.map(([index, shot], i) => [index+':'+shot, i]));

export function createIllustration(doc) {
  const layer = doc.createElement('div');
  layer.className = 'tour-illustration';
  layer.setAttribute('aria-hidden', 'true');
  layer.setAttribute('style', 'width:100%;height:100%');
  const prefix = 'sp-ill-'+(++nextId)+'-';
  layer.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" focusable="false" viewBox="0 0 480 300" preserveAspectRatio="xMidYMid meet" style="display:block;width:100%;height:100%">
    ${defs}
    ${cues.map(([, , , names], i) => `<g data-cue="${i}" display="none">
      <path data-route="" fill="none" stroke="#345f70" stroke-width="3" stroke-linecap="round"/>
      <path data-trace="" fill="none" stroke="#93f1f7" stroke-width="3" stroke-linecap="round" pathLength="1" stroke-dasharray="1"/>
      <ellipse data-ripple="" fill="none" stroke="#f2c77c" stroke-width="2"/>
      ${names.map((name, j) => `<g data-object="${j}"><use href="#${prefix}${name}"/></g>`).join('')}
    </g>`).join('')}
  </svg>`.replaceAll('__P__', prefix);
  const svg = layer.querySelector('svg');
  const groups = [...svg.querySelectorAll('[data-cue]')].map(el => ({
    el, route: el.querySelector('[data-route]'), trace: el.querySelector('[data-trace]'),
    ripple: el.querySelector('[data-ripple]'), objects: [...el.querySelectorAll('[data-object]')]
  }));
  instances.set(layer, { svg, groups, active: -1 });
  return layer;
}

// Poses are in stage coordinates. The same fraction always yields the same frame.
function choreography(mode, t, w, h, k, names) {
  const tall = h > w*.95;
  const p = (x,y,s=1) => ({ x:x*w, y:y*h, s:k*s });
  const lerp = (a,b,u) => ({x:mix(a.x,b.x,u), y:mix(a.y,b.y,u), s:mix(a.s,b.s,u)});
  const jump = (a,b,u,lift) => { const v=lerp(a,b,u); v.y-=4*lift*u*(1-u); return v; };
  const arc = (a,b,lift) => 'M'+fmt(a.x)+' '+fmt(a.y)+'Q'+fmt((a.x+b.x)/2)+' '+fmt((a.y+b.y)/2-2*lift)+' '+fmt(b.x)+' '+fmt(b.y);
  const line = (a,b) => 'M'+fmt(a.x)+' '+fmt(a.y)+'L'+fmt(b.x)+' '+fmt(b.y);
  const u = beat(t,.02,.82);
  const left=p(.24,.66), right=p(.76,.64);
  let objects=[], route='', progress=u, ripple=null;
  const ring = (a, amount, radius=30) => ({x:a.x,y:a.y,rx:k*(radius+12*amount),ry:k*(6+3*amount),opacity:.15+.7*amount});
  if (mode==='jump') {
    const lift=h*.31, actor=jump(left,right,u,lift);
    objects=[actor,right]; route=arc(left,right,lift); ripple=ring(right,beat(t,.65,.82));
  } else if (mode==='tools') {
    const a=p(.25,.72), b=tall?p(.65,.37):p(.72,.51);
    objects=[lerp(a,p(.38,.72),u),b]; route=arc(a,b,h*.13); ripple=ring(b,beat(t,.48,.82),22);
  } else if (mode==='focus') {
    const c=p(.5,.55);
    objects=[{...c,y:c.y+27*k}, {...c,s:k*mix(1.35,.88,u)}];
    route=''; ripple=ring({...c,y:c.y+28*k},u,24);
  } else if (mode==='steps') {
    const points=[p(.19,.55),p(.5,.32),p(.81,.52)];
    const keys=points.map((a,i)=>({...a,y:a.y+30*k+9*k*Math.sin(Math.PI*beat(t,i*.22,i*.22+.24)),s:k*.65}));
    objects=[...keys,...points.map((a,i)=>({...a,s:k*(.62+.25*beat(t,i*.22+.05,i*.22+.19))}))];
    route=arc(points[0],points[2],h*.23); progress=beat(t,.02,.75);
  } else if (mode==='opinion'||mode==='suggest'||mode==='review') {
    const source=tall?p(.5,.72):p(.25,.62), gate=tall?p(.5,.24):p(.79,.43);
    const start={...source,y:source.y-20*k,s:k*.8};
    const end=tall?{...gate,y:gate.y+42*k,s:k*.8}:{...gate,x:gate.x-42*k,s:k*.8};
    const a=mode==='opinion'?u*.35:u;
    const tile=jump(start,end,a,h*.08);
    if(mode==='opinion') objects=[source,tile];
    if(mode==='suggest') objects=[source,tile,gate];
    if(mode==='review') objects=[tile,gate,{...end,y:end.y+30*k,s:k*.55}];
    route=arc(start,end,h*.08); progress=a; ripple=ring(end,beat(t,.6,.82),16);
  } else if(mode==='model') {
    const a=p(.47,.58), b=p(.74,.33);
    objects=[{...a,s:k*(.9+.08*u)}, {...b,s:k*.7}]; route=arc(a,b,h*.09); ripple=ring(b,u,14);
  } else if(mode==='unknown') {
    const a=p(.4,.53), b=p(.79,.73);
    objects=[a,{...b,s:k*.65}]; route='';
  } else if(mode==='licence') {
    const a=p(.5,.52);
    objects=[a,{...a,s:k*mix(1.2,.91,u)}]; route='';
  } else if(mode==='commands') {
    const a=p(.36,.53), b=p(.77,.64);
    objects=[a,{...b,s:k*.75}]; route=arc(a,b,h*.11); ripple=ring(b,u,15);
  } else if(mode==='interface'||mode==='outbound'||mode==='inbound') {
    const a=tall?p(.5,.29):p(.24,.52), b=tall?p(.5,.74):p(.76,.52);
    objects=[a,b]; route=arc(a,b,h*.12); progress=mode==='inbound'?1-u:u;
    if(mode==='inbound') route=arc(b,a,h*.12);
    ripple=ring(mode==='inbound'?a:b,u,19);
  } else if(mode==='compare') {
    const a=p(.19,.66), b=p(.79,.55), split=beat(t,.24,.8);
    objects=[jump(a,b,u,h*.24),jump(a,{...b,y:b.y+25*k},u,h*(.24-.12*split)),{...b,s:k*.7}];
    route=arc(a,b,h*.24)+' '+arc(a,{...b,y:b.y+25*k},h*(.24-.12*split)); ripple=ring(b,split,20);
  } else if(mode==='adapter') {
    const a=p(.26,.53), b=p(.76,.53);
    objects=[lerp(a,p(.39,.53),u),b]; route=line(a,b); ripple=ring(b,u*.55,16);
  } else if(mode==='export') {
    const a=p(.27,.37), b=p(.67,.68);
    objects=[jump(a,b,u,h*.06),b]; route=arc(a,b,h*.06); ripple=ring(b,u,22);
  } else if(mode==='choices') {
    const a=p(.22,.68), b=p(.58,.35), c=p(.79,.67);
    objects=[a,{...b,s:k*.76},{...c,s:k*.76}]; route=arc(a,b,h*.08)+' '+arc(a,c,h*.08); progress=u*.75;
  } else if(mode==='privacy') {
    const a=p(.26,.46), b=p(.74,.46), key=p(.5,.78,.56);
    const press=Math.sin(Math.PI*beat(t,.25,.68));
    objects=[a,b,{...key,y:key.y+7*k*press}]; route='';
  } else if(mode==='permissions') {
    const a=p(.19,.63), b=p(.53,.43), c=p(.79,.66);
    objects=[{...a,y:a.y+7*k*u},b,c]; route=arc(a,b,h*.09)+' '+arc(a,c,h*.09); progress=u*.78;
  }
  // Keep each object's painted extent inside the transparent stage.
  const ext={player:[28,88,28,10],ghost:[28,88,28,10],focus:[70,82,70,82],target:[50,14,50,20],
    key:[47,35,47,30],sample:[19,19,19,19],tool:[59,42,59,41],label:[52,31,52,24],
    gate:[36,85,18,80],model:[83,53,83,40],game:[87,64,87,63],licence:[53,78,47,74],
    terminal:[98,67,98,67],worker:[74,47,74,50],host:[78,52,78,51],plug:[70,45,63,41],
    socket:[55,45,57,43],pack:[84,46,85,54],shield:[52,67,52,65],aperture:[51,47,51,47],permit:[46,38,46,39]};
  objects=objects.map((o,i)=>{
    const e=ext[names[i]], s=Math.min(o.s,(w-12)/(e[0]+e[2]),(h-12)/(e[1]+e[3]));
    return {x:Math.max(6+e[0]*s,Math.min(w-6-e[2]*s,o.x)),y:Math.max(6+e[1]*s,Math.min(h-6-e[3]*s,o.y)),s};
  });
  return {objects,route,progress,ripple};
}

export function paintIllustration(layer, state) {
  const instance=instances.get(layer);
  if(!instance) return;
  const {svg,groups}=instance;
  const index=lookup.get(state.index+':'+state.shot) ?? -1;
  if(index!==instance.active) {
    if(instance.active>=0) groups[instance.active].el.setAttribute('display','none');
    if(index>=0) groups[index].el.setAttribute('display','inline');
    instance.active=index;
  }
  if(index<0) return;
  const width=Number.isFinite(state.width)&&state.width>0?state.width:480;
  const height=Number.isFinite(state.height)&&state.height>0?state.height:300;
  const ratio=Math.max(.35,Math.min(4,width/height));
  const w=ratio<1.2?360:Math.min(1000,300*ratio), h=ratio<1.2?Math.min(700,360/ratio):300;
  const k=Math.min(w/470,h/270,1.3);
  const t=state.still ? .72 : limit(Number.isFinite(state.fraction)?state.fraction:0);
  const [, , mode,names]=cues[index];
  const frame=choreography(mode,t,w,h,k,names), group=groups[index];
  svg.setAttribute('viewBox','0 0 '+fmt(w)+' '+fmt(h));
  const exit=state.index===28 && Number.isFinite(state.time) ? (state.still ? Number(state.time>=7000) : beat(state.time,7000,7600)) : 0;
  svg.setAttribute('opacity',String(fmt(1-exit)));
  group.route.setAttribute('d',frame.route);
  group.route.setAttribute('opacity',frame.route?'.65':'0');
  group.trace.setAttribute('d',frame.route);
  group.trace.setAttribute('stroke-dashoffset',String(fmt(1-frame.progress)));
  group.trace.setAttribute('opacity',frame.route?'.95':'0');
  for(let i=0;i<group.objects.length;i++){
    const o=frame.objects[i];
    group.objects[i].setAttribute('transform','translate('+fmt(o.x)+' '+fmt(o.y)+') scale('+fmt(o.s)+')');
  }
  const r=frame.ripple;
  group.ripple.setAttribute('opacity',r?String(fmt(r.opacity)):'0');
  if(r) for(const key of ['x','y','rx','ry']) group.ripple.setAttribute(key==='x'?'cx':key==='y'?'cy':key,String(fmt(r[key])));
}
