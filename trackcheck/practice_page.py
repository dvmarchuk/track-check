"""
A page to practice one song with, for one singer: line by line, listen to yourself in tune, sing it alone into the phone, and see your
own dots on the same chart. Nothing leaves the phone. The singer's own notes and words only; nobody else is named.

The order (listen first, then sing alone) is on purpose: people who miss notes get worse, not better, when they sing along with the right
tune (Pfordresher and Brown 2007). No grades and no comparing with others, only which notes landed (Kluger and DeNisi 1996).
"""

import json
import re
from html import escape

import numpy as np

from . import audio, intune, words
from .check import HELD, OFF, R24

ROOM = 0.4  # seconds kept before and after a line


def _wrong(u):
    return u["state"] == 1 if "state" in u else abs(u["off"]) >= OFF


def _in(u, line):
    return line[0] - 0.3 <= (u["a"] + u["b"]) / 2 <= line[1] + 0.3


def _reach(notes, line):
    """from where to where the notes of a line sound: the speech model often ends a long word before the singer does"""
    N = [u for u in notes if _in(u, line)]
    return min([line[0]] + [u["a"] for u in N]), max([line[1]] + [u["b"] for u in N])


def find_lines(notes, heard=None, longest=12.0):
    """
    [start, end, text] of every line this singer sang. Without words the lines are the phrases between two breaths. What isn't on the song
    sheet, or wasn't understood, gets such lines too, without a text.
    """
    if heard:
        out = [l for l in words.lines(heard) if sum(_in(u, l) for u in notes) >= 2]
        rest = [u for u in notes if not any(_in(u, l) for l in out)]
        out += [l for l in find_lines(rest) if sum(_in(u, l) for u in rest) >= 2]
        for u in rest:
            if any(_in(u, l) for l in out):
                continue
            # a note alone, such as a long last one, belongs to the line beside it
            far = [max(a - u["b"], u["a"] - b) for a, b in (_reach(notes, l) for l in out)]
            if far and min(far) <= 1.0:
                near = out[far.index(min(far))]
                near[:2] = min(near[0], u["a"]), max(near[1], u["b"])
        return sorted(out, key=lambda l: l[0])
    out = []
    for u in sorted(notes, key=lambda u: u["a"]):
        if not out or u["a"] - out[-1][1] > 1.0 or u["b"] - out[-1][0] > longest:
            out.append([u["a"], u["b"], ""])
        out[-1][1] = u["b"]
    return [l for l in out if l[1] - l[0] > 1.0]


def song(title, who, voice, start, notes, tuning=0.0, heard=None, others=None, zero=None):
    """
    voice: the cleaned voice of this singer, from `start` seconds on, at 24 kHz. notes: all voice notes of the song. heard: the song's
    words (words.fit or words.agree), or None. others: a mix without this singer (practice.mix), same start, or None: then the page holds
    nothing but the singer's own voice. zero: where the song starts in the recording, if that isn't `start`.
    """
    zero = start if zero is None else zero
    # the second look reads only held notes again, so nobody knows if a shorter one was really off
    mine = [dict(u, state=2) if u["len"] < HELD and _wrong(u) else dict(u) for u in notes if u["who"] == who]
    if heard:
        words.on_notes(heard, mine)
    out = []
    for a, b, text in find_lines(mine, heard):
        N = [u for u in mine if _in(u, (a, b))]
        a, b = _reach(mine, (a, b))
        a, b = a - ROOM, b + ROOM
        i, j = max(0, int((a - start) * R24)), int((b - start) * R24)
        x = np.asarray(voice[i:j], np.float32)
        if len(x) < R24 or len(N) < 2:
            continue
        off = [u for u in N if _wrong(u) and abs(u["off"]) <= intune.MOST]
        line = dict(text=text, at=round(min(u["a"] for u in N) - zero, 2), begin=round(a, 2), len=round(b - a, 2), mine=audio.clip(x, R24),
                    notes=[[round(u["a"] - a, 2), round(u["b"] - a, 2), int(u["target"]), round(u["off"]), 2 if u.get("state") == 2 else int(_wrong(u)), u.get("word", "")] for u in N])
        if off:
            line["good"] = audio.clip(intune.phrase(x, R24, a, off, tuning), R24)
        if others is not None:
            line["others"] = audio.clip(others[i:j], R24)
        out.append(line)
    return dict(title=title, who=who, tuning=round(float(tuning), 1), lines=out)


def name(song, who):
    """the file name of a page: the number of the song and of the singer, so that any title or name will do"""
    return f"{song + 1}-{who + 1}.html"


def page(s):
    """the finished page, one file with its sounds inside. BACK: where website.py puts the way back to the singer's own page"""
    return HTML.replace("__TITLE__", escape(s["title"])).replace("__WHO__", escape(s["who"])).replace("__DATA__", _json(s))


def _json(s):
    return json.dumps(s, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", " ").replace("\u2029", " ")


def take_away(file, times):
    """Marks that the leader took away are unclear notes on the page too. times: where they are in the recording. "away" in a line keeps which
    ones, so that a mark can be put back. Pages from before don't know where their lines begin, so they stay as they are"""
    html = file.read_text(encoding="utf-8")
    m = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    s = json.loads(m[1])
    for l in (l for l in s["lines"] if "begin" in l):
        for i in l.pop("away", []):
            l["notes"][i][4] = 1
        if gone := [i for i, n in enumerate(l["notes"]) if n[4] == 1 and any(abs(l["begin"] + n[0] - t) < 0.07 for t in times)]:
            l["away"] = gone
        for i in gone:
            l["notes"][i][4] = 2
    new = html[: m.start(1)] + _json(s) + html[m.end(1) :]
    if new != html:
        file.write_text(new, encoding="utf-8")


HTML = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>__TITLE__, practice</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex"><style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#14181a);--ink:light-dark(#15191b,#f0f3f3);--soft:light-dark(#586064,#a5afb2);
--line:light-dark(#dce1e2,#30373a);--zone:light-dark(#d5dcdd,#3a4448);--up:light-dark(#2263c4,#82b1f8);--down:light-dark(#c2372b,#f2877b);
--hot:light-dark(#0b7a55,#4fd6a0);--on:light-dark(#fff,#06271b)}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.5 Archivo,"Helvetica Neue",Arial,sans-serif;overflow-x:clip}
main{max-width:720px;margin:auto;padding:28px max(4vw,16px) 80px}
h1{font-size:clamp(28px,7vw,38px);line-height:1.1;font-weight:800;margin:0 0 8px;text-wrap:balance}.back{display:inline-block;padding:10px 0;margin-bottom:6px;color:var(--soft);font-weight:600;text-decoration:none}
h2{font-size:22px;line-height:1.2;margin:44px 0 10px}p{margin:6px 0;max-width:60ch}.soft{color:var(--soft);font-size:15px}
article{border-top:1px solid var(--line);padding:18px 0 20px}h3{font-size:19px;line-height:1.35;font-weight:600;margin:0 0 2px;text-wrap:pretty}
svg{display:block;width:100%;height:150px;margin:8px 0 2px;overflow:visible;touch-action:manipulation}
.bar{fill:var(--zone)}.dot{fill:var(--soft)}.dot.up{fill:var(--up)}.dot.down{fill:var(--down)}.dot.none{fill:none;stroke:var(--soft);stroke-width:2}
.w{fill:var(--soft);font:13px Archivo,"Helvetica Neue",Arial,sans-serif}.now{stroke:var(--ink);stroke-width:2;visibility:hidden}.now.on{visibility:visible}.live{fill:none;stroke:var(--ink);stroke-width:3;stroke-linecap:round;stroke-linejoin:round;opacity:.75}
button{font:600 16px/1.2 Archivo,"Helvetica Neue",Arial,sans-serif;min-height:48px;padding:10px 18px;margin:10px 8px 0 0;background:transparent;
color:var(--ink);border:1px solid var(--line);border-radius:12px;cursor:pointer}button.go{background:var(--hot);border-color:var(--hot);color:var(--on)}
button[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:var(--bg)}button:disabled{opacity:.35;cursor:default}
button:focus-visible,a:focus-visible{outline:3px solid var(--up);outline-offset:2px}
.said{font-size:18px;margin:12px 0 0;min-height:1.5em}.tries{font-variant-numeric:tabular-nums}
.key{display:flex;flex-wrap:wrap;gap:4px 20px;margin:14px 0 0;font-size:15px;color:var(--soft)}.key i{display:inline-block;width:12px;height:12px;border-radius:6px;margin-right:7px;background:var(--soft)}
.key i.up{background:var(--up)}.key i.down{background:var(--down)}.key i.o{background:none;border:2px solid var(--soft)}.key i.b{border-radius:0;background:var(--zone);width:22px}
@media(prefers-reduced-motion:no-preference){.dot{transition:cy .25s ease-out}}
</style></head><body><main>
<!--BACK--><h1 translate="no">__TITLE__</h1><p>__WHO__, one line at a time. Listen first, then sing it alone, without the music.</p>
<p class="soft">Your singing stays on this phone. Nothing is sent or saved.</p>
<div class="key"><span><i class="b"></i>where the note is</span><span><i></i>you, on the note</span><span><i class="up"></i>high</span><span><i class="down"></i>low</span><span><i class="o"></i>not clear</span></div>
<div id="list"></div></main>
<script id="data" type="application/json">__DATA__</script><script>
'use strict';
const S=JSON.parse(document.getElementById('data').textContent),list=document.getElementById('list');
const OK=35,NS='http://www.w3.org/2000/svg';
const el=(t,a={},x)=>{const e=t[0]==='*'?document.createElementNS(NS,t.slice(1)):document.createElement(t);
  for(const k in a)e.setAttribute(k,a[k]);if(x!=null)e.textContent=x;return e};
const session=t=>{try{if(navigator.audioSession)navigator.audioSession.type=t}catch(e){}};

/* ---- hearing: how high is this piece of sound? McLeod and Wyvill 2005, the same way track-check reads a voice ---- */
function pitchAt(x,at,rate){
  const n=Math.round(rate*.06),lo=Math.floor(rate/1000),hi=Math.ceil(rate/75),i=Math.round(at*rate-n/2);
  if(i<0||i+n>x.length)return null;
  let mean=0;for(let k=0;k<n;k++)mean+=x[i+k];mean/=n;
  const y=new Float32Array(n),c=new Float64Array(n+1);for(let k=0;k<n;k++){y[k]=x[i+k]-mean;c[k+1]=c[k]+y[k]*y[k]}
  const level=10*Math.log10(c[n]/n+1e-12);if(level<-70)return{level};
  const q=new Float32Array(hi+2);let top=-1;
  for(let l=lo-1;l<hi+2;l++){let r=0;for(let k=0;k+l<n;k++)r+=y[k]*y[k+l];q[l]=2*r/(c[n-l]+c[n]-c[l]+1e-12)}
  const peaks=[];for(let l=lo;l<=hi;l++)if(q[l]>q[l-1]&&q[l]>=q[l+1]){peaks.push(l);top=Math.max(top,q[l])}
  const l=peaks.find(l=>q[l]>.9*top);if(!l)return{level};
  const a=q[l-1],b=q[l],d=q[l+1],s=Math.max(-1,Math.min(1,.5*(a-d)/(a-2*b+d-1e-12)));
  return{level,clear:b,midi:69+12*Math.log2(rate/(l+s)/440)-S.tuning/100}}
function half(x){const h=[-.032,0,.282,.5,.282,0,-.032],y=new Float32Array(x.length>>1); // lets the lower half through, then keeps every second value
  for(let i=0;i<y.length;i++){let s=0;for(let k=0;k<7;k++)s+=h[k]*(x[2*i+k-3]||0);y[i]=s}return y}
function curve(x,rate){while(rate>32000){x=half(x);rate/=2}
  const out=[],hop=.02;let loud=-99;for(let t=.05;t<x.length/rate-.05;t+=hop){const p=pitchAt(x,t,rate)||{level:-99};loud=Math.max(loud,p.level);out.push({t,...p})}
  return out.filter(p=>p.clear>.75&&p.level>loud-30)}

/* ---- comparing: the singer starts when they like and may be a little faster or slower ---- */
const median=v=>{v=v.slice().sort((a,b)=>a-b);return v.length?v[v.length>>1]:null};
function compare(notes,P){
  const index=[];for(const p of P)index[Math.round(p.t*50)]=p;
  const inside=(n,lag,st,cut)=>{const d=(n[1]-n[0])*st,a=n[0]*st+lag+cut*d,b=n[1]*st+lag-cut*d,o=[];
    for(let k=Math.ceil(a*50);k<=b*50;k++)if(index[k])o.push(index[k].midi);return{o,want:Math.max(1,Math.floor((b-a)*50))}};
  const fit=move=>{let best={score:-9};
    for(const st of [.84,.88,.92,.96,1,1.04,1.08,1.12,1.16])for(let lag=-1.2;lag<=2;lag+=.04){let s=0,w=0;
      for(const n of notes){const g=Math.min(1,n[1]-n[0]),r=inside(n,lag,st,.15);w+=g;
        s+=g*r.o.filter(m=>Math.abs(m-move-n[2])<.9).length/r.want}
      const score=s/w-.01*Math.abs(lag)-.15*Math.abs(st-1);if(score>best.score)best={score,lag,st,move}}
    return best};
  if(P.length<10)return{heard:false};
  const whole=[-12,0,12].map(fit).sort((a,b)=>b.score-a.score);let m=whole[0];
  if(m.score<.75){const other=[];for(let k=-19;k<=19;k++)if(k%12)other.push(fit(k));other.sort((a,b)=>b.score-a.score);
    const o=other[0];if(o.score>.65&&o.score>m.score+.2){const k=Math.abs(o.move)>9?o.move-12*Math.sign(o.move):o.move; // from 10 on: another octave, which is fine, and a little off
      return{heard:true,wrongKey:k}}
    if(m.score<.25)return{heard:true,lost:true}}
  const off=notes.map(n=>{let best=null; // every note may come a little early or late by itself
    for(let d=-.16;d<=.161;d+=.04){const r=inside(n,m.lag+d,m.st,.15);if(r.o.length<.4*r.want)continue;
      const c=median(r.o.map(v=>(v-m.move-n[2])*100)),hold=r.o.filter(v=>Math.abs((v-m.move-n[2])*100-c)<50).length/r.want-.3*Math.abs(d);
      if(!best||hold>best.hold+.02)best={c,hold}}
    return best&&Math.abs(best.c)<350?Math.round(best.c):null});
  return{heard:true,off,lag:m.lag,st:m.st,move:m.move}}

/* ---- the chart of a line ---- */
function chart(line){
  const svg=el('*svg',{viewBox:'0 0 1000 150',preserveAspectRatio:'none',role:'img'}),N=line.notes,ms=N.map(n=>n[2]);
  const lo=Math.min(...ms)-1.4,hi=Math.max(...ms)+1.4,box=svg,x=t=>t/line.len*1000,y=m=>8+(hi-m)/(hi-lo)*112;
  const draw=()=>{const W=svg.clientWidth||340;svg.setAttribute('viewBox','0 0 '+W+' 150');svg.textContent='';const X=t=>x(t)/1000*W;let last='',edge=-9;
    N.forEach((n,i)=>{const h=Math.max(8,Math.abs(y(.35)-y(-.35)));svg.append(el('*rect',{class:'bar',x:X(n[0]),width:Math.max(6,X(n[1])-X(n[0])),y:y(n[2])-h/2,height:h}));
      if(n[5]&&n[5]!==last&&X(n[0])>edge){const t=el('*text',{class:'w',x:X(n[0]),y:146},n[5]);svg.append(t);edge=X(n[0])+n[5].length*7.2+6}last=n[5]});
    svg._dots=N.map(n=>{const c=el('*circle',{r:7,cx:(X(n[0])+X(n[1]))/2,cy:y(n[2])});svg.append(c);return c});
    svg._live=el('*path',{class:'live',d:''});svg._now=el('*line',{class:'now',x1:0,x2:0,y1:0,y2:128});svg.append(svg._live,svg._now);if(svg._off)show(svg._off,svg._fine)};
  const show=(off,fine)=>{svg._off=off;svg._fine=fine;off.forEach((c,i)=>{const d=svg._dots[i];if(!d)return;
    d.setAttribute('class','dot'+(c==null||fine&&fine[i]===2?' none':(fine?!fine[i]:Math.abs(c)<OK)?'':c>0?' up':' down'));d.setAttribute('cy',y(N[i][2]+Math.max(-130,Math.min(130,c||0))/100))})};
  svg._x=t=>x(t)/1000*(svg.clientWidth||340);svg._at=t=>{const n=svg._now;n.classList.toggle('on',t!=null);if(t!=null){const p=svg._x(t);n.setAttribute('x1',p);n.setAttribute('x2',p)}};svg._y=y;svg._draw=draw;svg._show=show;return svg}

/* ---- sound out ---- */
let player=null,pressed=null;
const quiet=()=>{if(player){player.pause();player=null}if(pressed){pressed.setAttribute('aria-pressed','false');pressed=null}};
function play(src,b,line,svg,done){quiet();session('playback');const a=player=new Audio(src);a.preservesPitch=true;a.playbackRate=slow.on?.75:1;
  if(b){pressed=b;b.setAttribute('aria-pressed','true')}
  const move=()=>{if(player!==a){if(!player)svg._at(null);return}svg._at(a.currentTime);requestAnimationFrame(move)};
  a.onended=()=>{quiet();if(done)done()};a.play().then(move).catch(quiet)}
const slow={on:false};

/* ---- sound in ---- */
const WORK='registerProcessor("tap",class extends AudioWorkletProcessor{process(i){if(i[0][0])this.port.postMessage(i[0][0].slice());return true}})';
async function listen(seconds,tick){
  session('play-and-record');
  const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:false,noiseSuppression:false,autoGainControl:false}});
  const ctx=new (window.AudioContext||window.webkitAudioContext)();await ctx.resume();
  const src=ctx.createMediaStreamSource(stream),got=[];let n=0,stop;
  const ended=new Promise(r=>stop=r),take=b=>{got.push(b);n+=b.length;tick(n/ctx.sampleRate,got,ctx.sampleRate);if(n/ctx.sampleRate>=seconds)stop()};
  let node;
  try{const u=URL.createObjectURL(new Blob([WORK],{type:'text/javascript'}));await ctx.audioWorklet.addModule(u);URL.revokeObjectURL(u);
    node=new AudioWorkletNode(ctx,'tap');node.port.onmessage=e=>take(e.data)}
  catch(e){node=ctx.createScriptProcessor(2048,1,1);node.onaudioprocess=e=>take(e.inputBuffer.getChannelData(0).slice())}
  const mute=ctx.createGain();mute.gain.value=0;src.connect(node);node.connect(mute);mute.connect(ctx.destination);
  return{stop,result:ended.then(()=>{stream.getTracks().forEach(t=>t.stop());const rate=ctx.sampleRate;ctx.close();session('playback');
    const x=new Float32Array(n);let i=0;for(const b of got){x.set(b,i);i+=b.length}return{x,rate}})}}
function wav(x,rate){const b=new ArrayBuffer(44+x.length*2),v=new DataView(b),s=(o,t)=>[...t].forEach((c,i)=>v.setUint8(o+i,c.charCodeAt(0)));
  let top=.01;for(const q of x)top=Math.max(top,Math.abs(q));
  s(0,'RIFF');v.setUint32(4,36+x.length*2,true);s(8,'WAVEfmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true);
  v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);s(36,'data');v.setUint32(40,x.length*2,true);
  for(let i=0;i<x.length;i++)v.setInt16(44+i*2,x[i]/top*29000,true);return URL.createObjectURL(new Blob([b],{type:'audio/wav'}))}

/* ---- saying it ---- */
const far=c=>{c=Math.abs(c);return c<60?'about a quarter step':c<85?'more than a quarter step':c<130?'about a half step':'more than a half step'};
const nth=i=>['first','second','third','fourth','fifth','sixth','seventh','eighth','ninth','tenth'][i]||'number '+(i+1);
const clock=s=>{s=Math.max(0,Math.floor(s));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')}; // as the player on the site shows it
function say(line,r){
  if(!r.heard)return'I heard nothing. Hold the phone a hand away from your mouth and try again.';
  if(r.wrongKey){const k=Math.abs(r.wrongKey);return'That was the right tune, but it started '+(k===1?'a half step':k===2?'a whole step':k+' half steps')+' too '+(r.wrongKey>0?'high':'low')+'. Listen once more and catch the first note.'}
  if(r.lost)return'I could not follow that one. Listen once more, then sing it at the same speed.';
  const got=r.off.map((c,i)=>[c,i]).filter(q=>q[0]!=null),good=got.filter(q=>Math.abs(q[0])<OK).length,bad=got.filter(q=>Math.abs(q[0])>=OK).sort((a,b)=>Math.abs(b[0])-Math.abs(a[0]));
  const miss=r.off.length-got.length,mid=median(got.map(q=>q[0]));
  if(got.length>2&&Math.abs(mid)>=OK&&got.every(q=>q[0]*mid>0))return'The tune was right, but all of it was '+far(mid)+(mid>0?' high.':' low.')+' Listen to the first note again and start there.';
  let t=good+' of '+got.length+' notes landed.';
  if(!bad.length)t+=' Right on.';else{const[c,i]=bad[0],w=line.notes[i][5];t+=(w?' On “'+w+'”':' On the '+nth(i)+' note')+' you were '+far(c)+(c>0?' high.':' low.')}
  if(miss)t+=' '+(miss===1?'One note':miss+' notes')+' I could not hear well enough.';return t}

/* ---- the page ---- */
const all=[];let busy=null;
function add(line,into){
  const box=el('article'),svg=chart(line),said=el('p',{class:'said','aria-live':'polite'}),tries=el('p',{class:'soft tries'});
  const B=(t,c)=>{const b=el('button',{type:'button','aria-pressed':'false'},t);if(c)b.className=c;return b};
  const hear=B(line.good?'Listen: you, in tune':'Listen: you that day','go'),sing=B('Sing it alone'),day=line.good?B('You that day'):null,others=line.others?B('The rest, without you'):null,mine=B('Your last try');
  const src=k=>'data:audio/mpeg;base64,'+line[k];let last=null,n=[];mine.hidden=true;
  box.append(el('h3',{},line.text||'At '+clock(line.at)+' in the song'),svg,hear,sing);if(day)box.append(day);if(others)box.append(others);box.append(mine,said,tries);into.append(box);
  svg._off=line.notes.map(q=>q[3]);svg._fine=line.notes.map(q=>q[4]);svg._draw();
  const tog=(b,f)=>b.addEventListener('click',()=>{if(busy)return;if(pressed===b)return quiet();f()});
  tog(hear,()=>{svg._show(line.notes.map(()=>0));play(src(line.good?'good':'mine'),hear,line,svg)});
  if(day)tog(day,()=>{svg._show(line.notes.map(q=>q[3]),line.notes.map(q=>q[4]));play(src('mine'),day,line,svg)});
  if(others)tog(others,()=>play(src('others'),others,line,svg));
  tog(mine,()=>{if(last){svg._show(last.off);play(last.url,mine,line,svg)}});
  const finish=(x,rate)=>{const r=compare(line.notes,curve(x,rate));said.textContent=say(line,r);
    if(r.off){if(last)URL.revokeObjectURL(last.url);const from=Math.max(0,Math.round((r.lag)*rate));last={off:r.off,url:wav(x.subarray(from),rate)};mine.hidden=false;svg._show(r.off);
      const h=r.off.filter(c=>c!=null);n.push(h.filter(c=>Math.abs(c)<OK).length+' of '+h.length);if(n.length>1)tries.textContent='Your tries: '+n.slice(-6).join(', ')}
    return r};
  sing.addEventListener('click',async()=>{if(busy){if(busy.line===line&&busy.rec)busy.rec.stop();return}
    quiet();busy={line};said.textContent='Wait for the line to move, then sing with it.';svg._show(line.notes.map(()=>null));let d='',at=0;
    try{const rec=await listen(line.len+1.3,(t,got,rate)=>{const p=svg._x(Math.min(line.len,t));svg._at(Math.min(line.len,t));
        if(t-at<.05)return;at=t;let m=0,k=got.length;while(k>0&&m<rate*.08)m+=got[--k].length;const x=new Float32Array(m);let i=0;for(;k<got.length;k++){x.set(got[k],i);i+=got[k].length}
        const q=pitchAt(x,x.length/rate/2,rate);if(q&&q.clear>.85&&q.level>-50){const mid=line.notes.reduce((b,z)=>Math.abs((z[0]+z[1])/2-t)<Math.abs((b[0]+b[1])/2-t)?z:b)[2];
          const v=q.midi-12*Math.round((q.midi-mid)/12),Y=Math.max(4,Math.min(126,svg._y(v)));d+=(d&&!d.endsWith('|')?'L':'M')+p.toFixed(1)+' '+Y.toFixed(1);svg._live.setAttribute('d',d.replace(/\|/g,''))}else if(d&&!d.endsWith('|'))d+='|'});
      busy.rec=rec;sing.textContent='Stop';said.textContent='Sing.';const{x,rate}=await rec.result;said.textContent='Listening back…';await new Promise(r=>setTimeout(r,30));window.lastResult=finish(x,rate)}
    catch(e){session('playback');said.textContent=e&&e.name==='NotAllowedError'?'The page may not use the microphone. Allow it in the browser settings for this page, then try again.':
      !navigator.mediaDevices?'The microphone only works when this page is opened from a web address that starts with https.':'The microphone did not start. Close other apps that use it and try again.'}
    sing.textContent='Sing it again';svg._live.setAttribute('d','');svg._at(null);busy=null});
  all.push({line,svg,finish,sing})}
const wrong=l=>l.notes.filter(n=>n[4]===1).length,L=S.lines,work=L.filter(wrong).sort((a,b)=>wrong(b)-wrong(a)).slice(0,3);
const calm=L.filter(l=>l.notes.every(n=>!n[4])&&l.notes.length>=5).sort((a,b)=>median(a.notes.map(n=>Math.abs(n[3])))-median(b.notes.map(n=>Math.abs(n[3]))))[0];
if(work.length){list.append(el('h2',{},'Start here'));work.forEach(l=>add(l,list))}
if(calm){list.append(el('h2',{},'This one was right on'),el('p',{class:'soft'},'All '+calm.notes.length+' held notes landed. This is how it feels when it works.'));add(calm,list)}
const rest=L.filter(l=>!work.includes(l)&&l!==calm);
if(rest.length){const d=el('details'),s=el('summary',{},'The rest of the song, '+rest.length+(rest.length===1?' line':' lines'));s.style.cssText='font-size:22px;font-weight:700;margin-top:44px;cursor:pointer;min-height:44px';d.append(s);list.append(d);
  d.addEventListener('toggle',()=>{if(d.open&&d.children.length===1)rest.forEach(l=>add(l,d))})}
const sp=el('button',{type:'button','aria-pressed':'false'},'Play everything slower');sp.addEventListener('click',()=>{slow.on=!slow.on;sp.setAttribute('aria-pressed',slow.on);sp.textContent=slow.on?'Slower: on':'Play everything slower'});
document.querySelector('.key').after(sp);
let wide=innerWidth;addEventListener('resize',()=>{if(innerWidth!==wide){wide=innerWidth;all.forEach(a=>a.svg._draw())}});
</script></body></html>"""
