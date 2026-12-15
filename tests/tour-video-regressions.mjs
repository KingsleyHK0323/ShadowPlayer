// Offline video edits, local narration and player contracts. OpenAI-Codex.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { tourFormats, editDuration, editToSource, sourceToEdit, editChapters, editSteps,
  advanceEdit, captionCues, webVtt, tourMomentUrl, readTourMoment, tourPositionKey,
  readSavedTour, writeSavedTour, clearSavedTour } from '../assets/tour-edits.mjs';
import { filmAt } from '../assets/tour-film.mjs';
import { localTourVoice, createTourNarration } from '../assets/tour-narration.mjs';
import { createTourScore } from '../assets/tour-score.mjs';
import { createTourMusic } from '../assets/tour-music.mjs';

const copy = JSON.parse(readFileSync(new URL('../assets/tour-film-copy.json', import.meta.url), 'utf8')).messages;
const strings = JSON.parse(readFileSync(new URL('../assets/tour-strings.json', import.meta.url), 'utf8')).messages;
const source = readFileSync(new URL('../assets/tour.js', import.meta.url), 'utf8');
const css = readFileSync(new URL('../assets/tour.css', import.meta.url), 'utf8');
const boundaries = {
  full: [[0, 348000]],
  teaser: [[0,12000],[108000,112000],[156000,160000],[240000,244000],[343000,348000]],
  trailer: [[0,12000],[24000,30000],[108000,120000],[156000,168000],[204000,216000],
    [240000,252000],[300000,306000],[336000,348000]]
};
assert.deepEqual(tourFormats.map(editDuration), [348000,29000,84000]);
let cueCount = 0;
for (const format of tourFormats) {
  let elapsed = 0;
  for (const [a,b] of boundaries[format]) {
    assert.equal(editToSource(elapsed, format), a);
    assert.equal(sourceToEdit(a, format), elapsed);
    for (let t = a; t < b; t += 137) {
      assert.equal(editToSource(sourceToEdit(t, format), format), t);
      assert.equal(filmAt(t).index, Math.min(28, Math.floor(t / 12000)));
    }
    elapsed += b-a;
    assert.equal(sourceToEdit(b, format), elapsed);
  }
  assert.equal(editToSource(elapsed, format), 348000);
  assert.equal(editToSource(-1, format), 0);
  assert.equal(editToSource(Infinity, format), 0);
  assert.equal(editToSource(elapsed + 999, format), 348000);
  const chapters = editChapters(format), steps = editSteps(format);
  assert.equal(new Set(chapters.map(c => c.chapter)).size, chapters.length);
  assert.ok(chapters.every(c => editToSource(c.time, format) === c.source));
  assert.ok(steps.every((v,i) => !i || v > steps[i-1]));
  assert.equal(advanceEdit(0, 100000, format), 200);
  for (const [locale, words] of Object.entries(copy)) {
    const cues = captionCues(format, words);
    assert.ok(cues.length >= 10, locale + '/' + format);
    assert.equal(cues[0].start, 0);
    assert.equal(cues.at(-1).end, elapsed);
    assert.ok(cues.every((c,i) => c.text && c.end > c.start && (!i || c.start === cues[i-1].end)));
    for (const cue of cues) {
      const state = filmAt(editToSource((cue.start + cue.end) / 2, format));
      assert.equal(cue.text, words[state.key], locale + "/" + format + "/" + state.key);
    }
    const vtt = webVtt(cues);
    assert.ok(vtt.startsWith('WEBVTT\n\n') && vtt.includes('-->'));
    cueCount += cues.length;
  }
}
assert.equal(Object.keys(copy).length, 18);
assert.equal(Object.keys(strings).length, 18);
assert.ok(Object.values(strings).every(s => typeof s.rememberPosition === 'string' && s.rememberPosition));
assert.ok(webVtt([{start:0,end:1,text:'<x> &\n'}]).includes('&lt;x&gt; &amp;'));
assert.equal(new URL(tourMomentUrl("https://example.test/ShadowPlayer/", "full", 0, "en")).searchParams.get("lang"), "en");
const shared = tourMomentUrl('https://example.test/ShadowPlayer/', 'teaser', 13000, 'zh-Hant');
assert.equal(new URL(shared).pathname, '/ShadowPlayer/index.html');
assert.deepEqual(readTourMoment(new URL(shared).search), {format:'teaser', source:109000});
assert.equal(readTourMoment('?tour=other&t=50'), null);
assert.deepEqual(readTourMoment('?tour=trailer&t=evil'), {format:'trailer',source:0});
assert.deepEqual(readTourMoment('?tour=teaser&t=999999999'), {format:'teaser',source:348000});
assert.equal(new URL(tourMomentUrl('https://example.test/ShadowPlayer/', 'full', 10, 'evil&x=1')).searchParams.has('lang'), false);
const store = new Map(), storage = { getItem:k=>store.get(k) ?? null, setItem:(k,v)=>store.set(k,v), removeItem:k=>store.delete(k) };
assert.equal(readSavedTour(storage), null);
assert.equal(writeSavedTour(storage,'teaser',999999), true);
assert.deepEqual(JSON.parse(store.get(tourPositionKey)), {format:'teaser',time:29000});
assert.deepEqual(readSavedTour(storage), {format:'teaser',time:29000});
assert.equal(writeSavedTour(storage,'bad',0), false);
store.set(tourPositionKey, '{"format":"full","time":-1}');
assert.equal(readSavedTour(storage), null);
assert.equal(clearSavedTour(storage), true); assert.equal(store.size, 0);
const denied = new Proxy({}, {get(){throw Error('denied');}});
assert.equal(readSavedTour(denied), null); assert.equal(writeSavedTour(denied,'full',0), false);
assert.equal(clearSavedTour(denied), false);

const voice = (lang, localService = true) => ({lang, localService});
for (const tag of ['zh-Hant','zh-Hant-TW','zh-Hant-HK','zh-TW','zh-HK']) {
  assert.equal(localTourVoice([voice(tag)],'zh-Hant')?.lang, tag);
  assert.equal(localTourVoice([voice(tag)],'zh-Hans'), null);
}
for (const tag of ['zh-Hans','zh-Hans-CN','zh-CN','zh-SG']) {
  assert.equal(localTourVoice([voice(tag)],'zh-Hans')?.lang, tag);
  assert.equal(localTourVoice([voice(tag)],'zh-Hant'), null);
}
assert.equal(localTourVoice([voice('zh'),voice('zh-TW',false)],'zh-Hant'), null);
assert.equal(localTourVoice([voice('en-US',false)],'en'), null);
for (const locale of Object.keys(copy)) {
  assert.equal(localTourVoice([voice(locale)], locale)?.lang, locale);
  assert.equal(localTourVoice([voice(locale, false)], locale), null);
}
class Utterance { constructor(text) { this.text = text; } }
const changes = [], spoken = []; let cancels = 0;
const synthesis = {getVoices:()=>[voice('en-US'),voice('zh-Hant-HK')], speak:u=>spoken.push(u), cancel:()=>cancels++};
const narration = createTourNarration({synthesis,Utterance,onChange:(...args)=>changes.push(args)});
const say = (key, flags={}) => narration.sync({text:key,key,locale:'en',playing:true,...flags});
say('first'); assert.equal(spoken.length,0);
assert.equal(narration.enable('en'),true); assert.equal(cancels,0);
say('first'); spoken[0].onstart(); assert.deepEqual(changes.at(-1),[true,false,true]);
say('first'); assert.equal(spoken.length,1);
narration.setVolume(0); assert.equal(cancels,1);
spoken[0].onerror(); assert.equal(narration.enabled,true);
say('muted'); assert.equal(spoken.length,1);
narration.setVolume(.5); say('second'); assert.equal(spoken.at(-1).volume,.5);
say('third',{seeking:true}); assert.equal(cancels,2);
say('third',{visible:false}); assert.equal(cancels,2);
say('fourth'); const last = spoken.at(-1); last.onend();
last.onerror(); assert.equal(narration.enabled,true);
narration.disable(); assert.equal(cancels,2);
assert.equal(narration.enable('fr'),false); assert.equal(narration.enabled,false);
assert.equal(narration.enable('zh-Hant'),true);
narration.sync({text:'測試',key:'zh',locale:'zh-Hant',playing:true});
assert.equal(spoken.at(-1).lang,'zh-Hant-HK'); narration.disable();

class Param {
  events=[];
  setValueAtTime(v,t){this.events.push(['set',v,t]);}
  linearRampToValueAtTime(v,t){this.events.push(['linear',v,t]);}
  exponentialRampToValueAtTime(v,t){this.events.push(['exp',v,t]);}
  cancelScheduledValues(t){this.events.push(['cancel',t]);}
  setTargetAtTime(v,t,c){this.events.push(['target',v,t,c]);}
}
class Node {
  gain=new Param(); frequency=new Param();
  connect(n){this.target=n;} disconnect(){this.disconnected=true;}
  start(t){this.started=t;} stop(t){this.stopped=t ?? 0;}
}
class Audio {
  state='suspended'; currentTime=0; destination={}; oscillators=[]; gains=[];
  async resume(){this.state='running';} async close(){this.state='closed';}
  createGain(){const n=new Node();this.gains.push(n);return n;}
  createOscillator(){const n=new Node();this.oscillators.push(n);return n;}
}
for (const rate of [1,2]) {
  const ctx = new Audio(); let creates=0;
  const score=createTourScore({createContext:()=>{creates++;return ctx;}});
  score.sync({position:800,playing:true,rate}); assert.equal(creates,0);
  assert.equal(await score.enable(),true);
  score.sync({position:800,playing:true,rate});
  score.sync({position:800+80*rate,playing:true,rate});
  assert.equal(ctx.oscillators.length,2);
  score.silence(); const before=ctx.oscillators.length;
  score.sync({position:4000,playing:true,rate}); score.sync({position:5000,playing:true,rate});
  assert.equal(ctx.oscillators.length,before); // No catch-up on a jump.
  score.setVolume(0); score.sync({position:8300,playing:true,rate}); score.sync({position:8500,playing:true,rate});
  assert.equal(ctx.oscillators.length,before); score.disable();
}
const musicContext=new Audio(); const music=createTourMusic({createContext:()=>musicContext});
assert.equal(await music.enable(),true);
music.sync({position:0,playing:true,rate:2}); music.setMix(.5,true);
assert.ok(musicContext.gains.some(n=>n.gain.events.some(e=>e[0]==='target')));
music.sync({position:0,playing:false}); music.disable();
assert.ok(source.includes('const chapterArt = ['));
assert.ok(source.includes('chapterArt[item.chapter - 1]'));
assert.ok(source.includes('summary, textarea, [contenteditable]'));
assert.ok(source.includes('momentUrl(cut, elapsed, captionLocale)'));
assert.ok(source.includes('momentLink.addEventListener("auxclick", refreshMomentLink)'));
assert.match(source,/createTourNarration/); assert.match(source,/requestFullscreen/);
assert.match(source,/readSavedTour\(window\.localStorage\)/);
assert.match(source,/rememberPosition = Boolean\(saved\)/);
assert.match(source,/webVtt\(captionCues\(cut, copy\)\)/);
assert.match(source,/narration\?\.silence\(\)/);
assert.match(css,/\.tour-settings-panel/); assert.match(css,/min-block-size: 44px/);
console.log(`Tour video regressions passed: 3 edits, 18 locales, ${cueCount} caption cues, local voice and synthetic audio.`);
