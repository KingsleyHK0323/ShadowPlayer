// Offline checks for the original ShadowPlayer film artwork.
// OpenAI-Codex_VS-Designer. Run directly with node.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { createTourCinema } from "../assets/tour-cinema-shots.mjs";

class Element {
  constructor(tag, doc) {
    this.tag=tag; this.ownerDocument=doc; this.attributes=new Map();
    this.children=[]; this.parent=null; this.textContent="";
  }
  setAttribute(key,value) { this.attributes.set(key,String(value)); }
  getAttribute(key) { return this.attributes.get(key) ?? null; }
  appendChild(child) {
    if(child.parent) child.remove();
    child.parent=this; this.children.push(child); return child;
  }
  remove() {
    if(!this.parent) return;
    const siblings=this.parent.children;
    siblings.splice(siblings.indexOf(this),1); this.parent=null;
  }
}
const doc={createElementNS(ns,tag) {
  assert.equal(ns,"http://www.w3.org/2000/svg"); return new Element(tag,doc);
}};
const stage=(width,height)=>Object.assign(new Element("stage",doc),{clientWidth:width,clientHeight:height});
const walk=(node)=>[node,...node.children.flatMap(walk)];
const visual=(node)=>node.getAttribute("display")==="none"?null:{
  tag:node.tag, attrs:[...node.attributes].sort(), text:node.textContent,
  children:node.children.map(visual).filter(Boolean)
};
const hash=node=>JSON.stringify(visual(node));
const teaser=[[0,12000],[108000,112000],[156000,160000],[240000,244000],[343000,348000]];
const trailer=[[0,12000],[24000,30000],[108000,120000],[156000,168000],
  [204000,216000],[240000,252000],[300000,306000],[336000,348000]];
const duration=ranges=>ranges.reduce((sum,[a,b])=>sum+b-a,0);
assert.equal(duration(teaser),29000);
assert.equal(duration(trailer),84000);

let frames=0;
for(const [width,height] of [[320,568],[390,844],[568,320],[1280,720],[1920,1080],[300,130]]) {
  const host=stage(width,height), cinema=createTourCinema(host), root=host.children[0];
  assert.equal(root.getAttribute("aria-hidden"),"true");
  assert.match(root.getAttribute("style"),/pointer-events:none/);
  const count=walk(root).length;
  const samples=[...teaser,...trailer].flatMap(([a,b])=>[a,a+Math.min(500,b-a-1),
    a+Math.floor((b-a)/2),b-1]);
  const snapshots=new Map();
  for(const reducedMotion of [false,true]) {
    for(const position of samples) {
      cinema.render({position,reducedMotion,language:"ar",short:true}); frames++;
      const state=hash(root);
      snapshots.set(`${position}:${reducedMotion}`,state);
      assert.equal(walk(root).length,count);
      for(const el of walk(root)) for(const value of el.attributes.values()) {
        assert.doesNotMatch(value,/NaN|Infinity|undefined/);
      }
    }
    for(const position of [...samples].reverse()) {
      cinema.render({position,reducedMotion,language:"zh-Hant",short:false}); frames++;
      assert.equal(hash(root),snapshots.get(`${position}:${reducedMotion}`));
    }
  }
  // Unreserved document shots keep the original source unobstructed.
  for(const [a,b] of [...teaser,...trailer]) {
    const position=a+Math.min(1000,Math.floor((b-a)/2));
    cinema.render({position});
    const [,heroScene,inset]=root.children;
    const documentShot=Math.floor(position/12000)===25 ||
      (Math.floor(position/12000)===28 && position<343000);
    const artVisible=heroScene.getAttribute("display")==="inline" || inset.getAttribute("display")==="inline";
    assert.equal(artVisible,!documentShot,`Unexpected artwork at ${position}`);
    assert.equal(root.getAttribute("viewBox"),`0 0 ${width} ${height}`);
    assert.match(inset.getAttribute("style"),/display:(inline|none)!important/);
  }
  host.clientWidth=0; cinema.render({position:0});
  assert.equal(root.getAttribute("display"),"none");
  host.clientWidth=width; cinema.render({position:108000});
  assert.equal(root.getAttribute("display"),"inline");
  cinema.destroy(); cinema.destroy();
  assert.equal(host.children.length,0);
  cinema.render({position:0});
  assert.equal(host.children.length,0);
}

const first=stage(800,450), second=stage(800,450);
const c1=createTourCinema(first), c2=createTourCinema(second);
const ids=host=>walk(host).map(n=>n.getAttribute("id")).filter(Boolean);
assert.equal(new Set([...ids(first),...ids(second)]).size,ids(first).length+ids(second).length);
c1.destroy(); c2.destroy();

// Inline important wins over a global author rule such as
// svg { display: block !important }, including nested SVGs.
const host=stage(374,503), cinema=createTourCinema(host), root=host.children[0];
const [,heroScene,inset]=root.children;
for(const position of [12000,162000,300500,338900,342800]) {
  cinema.render({position});
  for(const node of [heroScene,inset]) {
    const display=node.getAttribute("display");
    assert.match(node.getAttribute("style"),new RegExp(`display:${display}!important`));
  }
}
for(const position of [300500,338900,342800]) {
  for(const band of ["bottom","right"]) {
    host.setAttribute("data-document-art-reserved",band);
    cinema.render({position});
    const w=Number(inset.getAttribute("width"));
    if(w>=120 && inset.getAttribute("display")==="inline") {
      const x=Number(inset.getAttribute("x")), y=Number(inset.getAttribute("y"));
      const h=Number(inset.getAttribute("height"));
      assert.ok(x>=0 && x+w<=374-64 && y>=52 && y+h<=503);
      if(band==="bottom") assert.ok(y>=503*.64);
      else assert.ok(x>=374*.62);
    }
  }
}
host.setAttribute("data-document-art-reserved","bottom");
cinema.render({position:300500});
assert.equal(inset.getAttribute("display"),"inline");
host.clientHeight=68; cinema.render({position:300500});
assert.equal(inset.getAttribute("display"),"none");
host.clientHeight=503;
for(const [position,opacity] of [[343000,0],[343300,.5],[343600,1]]) {
  cinema.render({position});
  assert.equal(Number(heroScene.getAttribute("opacity")),opacity);
  assert.equal(heroScene.getAttribute("display"),"inline");
  assert.equal(inset.getAttribute("display"),"none");
}
cinema.render({position:162000});
assert.match(heroScene.getAttribute("style"),/display:none!important/);
assert.match(inset.getAttribute("style"),/display:inline!important/);
cinema.render({position:343000,reducedMotion:true});
assert.equal(Number(heroScene.getAttribute("opacity")),1);
cinema.destroy();

// The reserved bands must be disjoint from the source and watermark rail.
for(const [width,height] of [[374,503],[304,340],[1000,450],[540,180],[300,130]]) {
  const host=stage(width,height), film=createTourCinema(host);
  const inset=host.children[0].children[2];
  for(const band of ["bottom","right"]) {
    host.setAttribute("data-document-art-reserved",band);
    for(const position of [300500,338900,342800]) {
      film.render({position});
      const rail=width<600?64:112;
      const availableWidth=band==="bottom"?width-rail-width*.04:width*.38-rail;
      const availableHeight=band==="bottom"?height*.9-Math.max(52,height*.64):
        height*.79-Math.max(52,height*.13);
      assert.equal(inset.getAttribute("display")==="inline",
        Math.min(availableWidth,availableHeight*2)>=120);
      if(inset.getAttribute("display")!=="inline") continue;
      const x=Number(inset.getAttribute("x")), y=Number(inset.getAttribute("y"));
      const w=Number(inset.getAttribute("width")), h=Number(inset.getAttribute("height"));
      assert.ok(x>=0 && y>=52 && x+w<=width-rail+1e-8 && y+h<=height);
      assert.ok(band==="bottom" ? y>=height*.64 : x>=width*.62);
    }
  }
  film.destroy();
}
const source=await readFile(new URL("../assets/tour-cinema-shots.mjs",import.meta.url),"utf8");
assert.doesNotMatch(source,/\b(fetch|XMLHttpRequest|setInterval|setTimeout|requestAnimationFrame|Math\.random|Date\.now)\s*\(/);
assert.doesNotMatch(source,/https?:\/\/(?!www\.w3\.org\/2000\/svg)/);
console.log(`Film artwork: ${frames} deterministic frame checks, 6 sizes, 29s/84s excerpts passed.`);
