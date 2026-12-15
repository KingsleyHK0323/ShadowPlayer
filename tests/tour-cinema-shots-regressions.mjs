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
  // Every excerpt contains a visible art layer at a representative moment.
  for(const [a,b] of [...teaser,...trailer]) {
    const position=a+Math.min(1000,Math.floor((b-a)/2));
    cinema.render({position});
    const [,backdrop,hero,inset]=root.children;
    assert.ok(hero.getAttribute("display")==="inline" || inset.getAttribute("display")==="inline",
      `No artwork at ${position}`);
    assert.equal(root.getAttribute("viewBox"),`0 0 ${width} ${height}`);
    assert.ok(backdrop.getAttribute("display")!==null);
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
const source=await readFile(new URL("../assets/tour-cinema-shots.mjs",import.meta.url),"utf8");
assert.doesNotMatch(source,/\b(fetch|XMLHttpRequest|setInterval|setTimeout|requestAnimationFrame|Math\.random|Date\.now)\s*\(/);
assert.doesNotMatch(source,/https?:\/\/(?!www\.w3\.org\/2000\/svg)/);
console.log(`Film artwork: ${frames} deterministic frame checks, 6 sizes, 29s/84s excerpts passed.`);
