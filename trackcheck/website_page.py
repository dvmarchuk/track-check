"""What the site looks like. Each page is one file that holds its own data; the sounds are files beside it."""

import json
import math

PRIVATE = '<meta name="robots" content="noindex, nofollow"><meta name="referrer" content="no-referrer">'

CSS = """
:root{color-scheme:light dark;--bg:#fff;--ink:#111;--soft:#5b5a56;--line:#d9d8d3;--card:#f5f4f0;--wave:#b9b7af;--flat:#c93b2e;
--sharp:#2468c9;--hot:#0b7a55;--on:#fff}
@media(prefers-color-scheme:dark){:root{--bg:#0f0f0e;--ink:#f3f2ee;--soft:#aeaca4;--line:#34332f;--card:#1b1a18;--wave:#56544e;
--flat:#f0776b;--sharp:#74a9f7;--hot:#4fd6a0;--on:#06271b}}
*{box-sizing:border-box;min-width:0}html{-webkit-text-size-adjust:100%}[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Helvetica Neue",Arial,sans-serif}
main{max-width:980px;margin:auto;padding:28px max(4vw,16px) 150px}
h1{font-size:clamp(30px,5.4vw,48px);line-height:1.05;margin:0 0 10px;overflow-wrap:anywhere}h2{font-size:26px;line-height:1.15;margin:0 0 6px}
h3{font-size:18px;line-height:1.3;margin:0}p{margin:6px 0;max-width:65ch}.soft{color:var(--soft)}small{font-size:14px}
a{color:inherit;text-underline-offset:4px}button{font:inherit;color:inherit;background:none;border:0;cursor:pointer;touch-action:manipulation}
:focus-visible{outline:3px solid #257de0;outline-offset:2px}
nav{display:flex;gap:8px;flex-wrap:wrap;margin:18px 0 0}nav button{border:1px solid var(--line);border-radius:99px;padding:9px 18px;font-weight:600}
nav button[aria-pressed=true],.days button[aria-pressed=true]{background:var(--hot);color:var(--on);border-color:var(--hot)}
.days{display:flex;gap:8px;overflow-x:auto;padding:6px 3px 12px;margin:18px -3px 0;scrollbar-width:thin}
.days button{flex:none;border:1px solid var(--line);border-radius:10px;padding:10px 14px;font-weight:600}
.rep{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0 26px}.rep a{background:var(--card);border-radius:12px;padding:12px 16px;font-weight:600}
form{margin:24px 0;max-width:340px}label{display:block;font-weight:600;margin-bottom:6px}
form input{font:inherit;font-size:20px;width:100%;padding:12px 14px;border:1px solid var(--soft);border-radius:10px;background:var(--bg);
color:var(--ink)}form button{margin-top:12px;width:100%;background:var(--hot);color:var(--on);border-radius:10px;padding:13px;font-weight:700}
.err{color:var(--flat);font-weight:600}section{margin-top:40px}h2.k{font-size:20px;margin:34px 0 8px}
details{border-top:1px solid var(--line)}details:first-of-type{border-top:0}
summary{cursor:pointer;padding:14px 0;display:flex;justify-content:space-between;gap:12px;align-items:baseline;list-style:none}
summary::-webkit-details-marker{display:none}summary h3::before{content:"+";display:inline-block;width:22px;font-weight:500}
details[open] summary h3::before{content:"\\2013"}
.song{border-top:1px solid var(--line);padding:14px 0}.song:first-of-type{border-top:0}
.top{display:flex;justify-content:space-between;gap:12px;align-items:baseline;margin-bottom:8px}.top small,summary small{white-space:nowrap}
.t{display:grid;grid-template-columns:44px 180px 1fr 112px;gap:12px;align-items:center;padding:6px 8px;border-radius:10px;margin:0 -8px}
.t.on{background:var(--card)}.solo .t{grid-template-columns:44px 1fr 112px}.solo .n{display:none}
.pl{width:44px;height:44px;border-radius:50%;background:var(--card);display:grid;place-items:center;flex:none;padding:0}
.on .pl,#pp,.pl:hover{background:var(--hot);color:var(--on)}
.pl svg{width:18px;height:18px;fill:currentColor}
.n{font-weight:700;overflow-wrap:anywhere}.c{text-align:right;font-size:14px;color:var(--soft);font-variant-numeric:tabular-nums}
.w{position:relative;height:48px}.w svg{position:absolute;inset:0;width:100%;height:100%}.w .a{fill:var(--wave)}.w .b{fill:var(--hot)}
.w svg.p{clip-path:inset(0 calc(100% - var(--p,0%)) 0 0)}.w i{position:absolute;width:3px;height:9px;border-radius:2px;margin-left:-1px}
.w i.s{top:0;background:var(--sharp)}.w i.f{bottom:0;background:var(--flat)}
.w input{position:absolute;inset:0;width:100%;height:100%;opacity:0;margin:0;cursor:pointer}
.w:focus-within{outline:3px solid #257de0;outline-offset:2px;border-radius:4px}.w input:focus{outline:0}
.m{display:flex;flex-wrap:wrap;gap:6px;padding:4px 0 12px 56px}
.m button{border:1px solid var(--line);border-radius:8px;padding:10px;font-size:14px;font-variant-numeric:tabular-nums}
.m b.s{color:var(--sharp)}.m b.f{color:var(--flat)}
.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{text-align:left;padding:11px 14px 11px 0;border-top:1px solid var(--line);white-space:nowrap}
thead th{border-top:0;font-size:14px;color:var(--soft);font-weight:600}
.ov{display:grid;grid-template-columns:1fr 1fr;gap:12px 44px;margin:22px 0 8px}.ov h2.k{margin:0 0 6px}
.pr{display:grid;grid-template-columns:104px 1fr 92px;gap:12px;align-items:center;padding:7px 0;min-height:44px;text-decoration:none}
.pr b{text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:4px;overflow-wrap:anywhere}
.pr small{text-align:right;color:var(--soft);font-variant-numeric:tabular-nums}
.br{display:flex;gap:2px;height:14px}.br i{display:block;height:100%;border-radius:2px}.br .f{background:var(--flat)}.br .s{background:var(--sharp)}
.kx{display:flex;gap:16px;font-size:14px;color:var(--soft);margin:0 0 6px}
.kx span::before{content:"";display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;background:var(--c)}
.sp button{display:grid;grid-template-columns:44px 1fr;gap:12px;align-items:center;width:100%;text-align:left;padding:5px 0}
.sp small{display:block;color:var(--soft)}td b{display:block;font-size:17px}td small{color:var(--soft)}td .br{width:76px;height:6px;margin-top:5px}
.ds{display:flex;flex-wrap:wrap;gap:10px 34px;margin:20px 0 0}.ds b{display:block;font-size:30px;line-height:1.1}
.gate{min-height:80vh;display:grid;align-content:center;max-width:460px}.gate form{max-width:none}.gate>svg{width:100%;height:90px;margin-bottom:26px;fill:var(--hot)}
.lk{display:flex;justify-content:space-between;gap:12px;align-items:center;border-top:1px solid var(--line);padding:8px 0}
.lk button,.out{border:1px solid var(--ink);border-radius:8px;padding:9px 16px;font-weight:600;min-width:112px}
#bar{position:fixed;left:0;right:0;bottom:0;background:var(--bg);border-top:1px solid var(--line);
padding:10px max(4vw,16px) calc(10px + env(safe-area-inset-bottom))}#bar>div{max-width:980px;margin:auto;display:flex;gap:10px;align-items:center}
#now{flex:1;overflow:hidden}#now b,#now span{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#now span{font-size:14px;color:var(--soft)}.sk{border:1px solid var(--line);border-radius:10px;height:44px;padding:0 12px;font-size:14px}
@media(min-width:900px){.days{flex-wrap:wrap}}
@media(max-width:760px){.ov{grid-template-columns:1fr;gap:30px}}
@media(max-width:640px){summary{display:block}summary small{display:block;padding-left:22px;margin-top:2px}
.t{grid-template-columns:44px 1fr auto;gap:4px 12px}.t .w{grid-column:1/-1;grid-row:2;height:40px}.t .c{grid-column:3;grid-row:1}
.solo .t{grid-template-columns:44px 1fr}.solo .t .w{grid-column:2;grid-row:1}.solo .t .c{grid-column:2;grid-row:2;text-align:left}
.m{padding-left:0}}
"""

# the player and the views; show(D) draws the page from its data
JS = """
const $=s=>document.querySelector(s),el=h=>{const t=document.createElement('template');t.innerHTML=h.trim();return t.content.firstChild};
const PL='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4v16l13-8z"/></svg>';
const PA='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 4h4v16H6zM14 4h4v16h-4z"/></svg>';
const ck=s=>{s=Math.max(0,Math.floor(s));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};
const E=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const ME=['everyone','stream'],NAME={everyone:'Everyone, rough mix',stream:'The finished mix'};
const KEY='<p class="soft"><small>Off means a note held half a second or longer that was 35 cents or more from the right pitch. A cent is one '
 +'hundredth of the step from one piano key to the next. Blue marks are sharp, red marks are flat. A computer picked them, so trust your ear.</small></p>';
function show(D){
const A=new Audio(),V=$('#v'),name=w=>NAME[w]||w;let cur=null,want=null,tried=0;const rows=new Map();A.preload='metadata';
const bars=w=>{let d='';for(let i=0;i<w.length;i++){const h=Math.max(1,parseInt(w[i],36)/35*30);
 d+='M'+i*4+' '+(24-h/2).toFixed(1)+'h2.6v'+h.toFixed(1)+'h-2.6z'}return d};
function row(g,t){
 const p=bars(t.wave),n=name(t.who),M=t.marks||[],cls=m=>m[1]>0?'s':'f',pic=(a,b)=>'<svg'+a+' viewBox="0 0 960 48" '
  +'preserveAspectRatio="none" aria-hidden="true"><path class="'+b+'" d="'+p+'"/></svg>';
 const r=el('<div><div class="t"><button class="pl" aria-label="Play '+E(n)+', '+E(g.title)+'">'+PL+'</button><span class="n">'+E(n)
  +'</span><div class="w">'+pic('','a')+pic(' class="p"','b')
  +M.map(m=>'<i class="'+cls(m)+'" style="left:'+(m[0]/t.sec*100).toFixed(2)+'%"></i>').join('')
  +'<input type="range" min="0" max="'+t.sec+'" step="0.1" value="0" aria-label="Place in '+E(g.title)+', '+E(n)+'"></div><span class="c">'
  +(t.marks?M.length+' of '+t.held+' off':'')+'</span></div><div class="m" hidden></div></div>');
 const o={g,t,r,n,b:r.querySelector('.pl'),w:r.querySelector('.w'),i:r.querySelector('input'),m:r.querySelector('.m')};
 rows.set(t.file,o);
 o.b.onclick=()=>cur===o?(A.paused?A.play():A.pause()):start(o,cur&&cur.g===g?A.currentTime:0);
 o.i.oninput=()=>{const v=+o.i.value;cur===o?(A.currentTime=v):start(o,v)};
 M.forEach(m=>{const b=el('<button>'+ck(m[0])+' '+E(m[2])+' <b class="'+cls(m)+'">'+Math.abs(m[1])+' '+(m[1]>0?'sharp':'flat')+'</b></button>');
  b.onclick=()=>{const v=Math.max(0,m[0]-1.5);if(cur===o){A.currentTime=v;A.play()}else start(o,v)};o.m.append(b)});
 if(!D.lead&&M.length)o.m.hidden=false;
 return r}
function start(o,at){if(cur){cur.r.firstChild.classList.remove('on');cur.b.innerHTML=PL;if(D.lead)cur.m.hidden=true}
 cur=o;want=at||0;o.r.firstChild.classList.add('on');if(o.t.marks&&o.t.marks.length)o.m.hidden=false;
 A.src=D.base+o.t.file;A.play().catch(()=>{});$('#bar').hidden=false;$('#now b').textContent=o.g.title;$('#now span').textContent=o.n}
A.onloadedmetadata=()=>{if(want)A.currentTime=want;want=null};
A.onerror=()=>{if(!cur||!A.src)return;if(tried<2){tried++;start(cur,want??A.currentTime)}
 else $('#now span').textContent='Could not play this. Check your connection and tap play again.'};
A.onplaying=()=>{tried=0};
A.onplay=A.onpause=A.onended=()=>{if(!cur)return;const i=A.paused?PL:PA;cur.b.innerHTML=i;$('#pp').innerHTML=i;
 $('#pp').setAttribute('aria-label',A.paused?'Play':'Pause')};
A.ontimeupdate=A.onseeked=()=>{if(cur&&want===null){const s=A.currentTime;cur.w.style.setProperty('--p',(s/cur.t.sec*100)+'%');
 if(document.activeElement!==cur.i||!A.paused)cur.i.value=s;$('#tm').textContent=ck(s)+' / '+ck(cur.t.sec)}};
$('#pp').onclick=()=>cur&&(A.paused?A.play():A.pause());$('#bk').onclick=()=>{A.currentTime=Math.max(0,A.currentTime-10)};
$('#fw').onclick=()=>{A.currentTime=Math.min(A.duration||0,A.currentTime+10)};
const stop=()=>{A.pause();cur=null;want=null;rows.clear();$('#bar').hidden=true};
const tot=(S,id)=>{let h=0,f=0,s=0,on=false;
 S.songs.forEach(g=>g.tracks.forEach(t=>{if(t.who===id){on=true;if(t.marks){h+=t.held;t.marks.forEach(m=>m[1]>0?s++:f++)}}}));
 return on?{h,f,s,k:f+s,p:h?(f+s)/h*100:null}:null};
const pc=x=>x.p>0&&x.p<1?'under 1%':Math.round(x.p)+'%';
const br=(x,max)=>'<span class="br" aria-hidden="true">'+[['f',x.f],['s',x.s]].filter(y=>y[1]).map(y=>
 '<i class="'+y[0]+'" style="width:'+(y[1]/x.h*100/max*100).toFixed(1)+'%"></i>').join('')+'</span>';
const KX='<p class="kx"><span style="--c:var(--flat)">Flat</span><span style="--c:var(--sharp)">Sharp</span></p>';
if(!D.lead){V.className='solo';if(D.data.some(s=>s.songs.some(g=>g.tracks.some(t=>t.marks))))V.innerHTML=KEY;
 D.data.forEach(S=>{const x=tot(S,D.me),s=el('<section><h2>'+E(S.label)+'</h2>'+(x&&x.h?'<p class="soft">'+x.k+' of '+x.h+' held notes off ('+pc(x)+').</p>':'')+'</section>');
  S.songs.forEach(g=>{const d=el('<div class="song"><div class="top"><h3>'+E(g.title)+'</h3><small class="soft">'+ck(g.dur)+'</small></div></div>');
   g.tracks.forEach(t=>d.append(row(g,t)));s.append(d)});V.append(s)});return}
function over(S){const R=D.people.map(i=>[i,tot(S,i)]).filter(r=>r[1]&&r[1].h).sort((a,b)=>b[1].p-a[1].p);if(!R.length)return '';
 const mx=Math.max(...R.map(r=>r[1].p),1),o=el('<div class="ov"><div><h2 class="k">How often each person was off</h2>'+KX+R.map(([i,x])=>
  '<a class="pr" href="'+D.base+D.pages[i]+'" aria-label="'+E(i)+', '+x.k+' of '+x.h+' notes off"><b>'+E(i)+'</b>'+br(x,mx)+'<small>'+x.k+' of '+x.h
  +'</small></a>').join('')+'</div><div class="sp"><h2 class="k">Hear these first</h2></div></div>');
 const L=[],seen=new Set();S.songs.forEach(g=>g.tracks.forEach(t=>(t.marks||[]).forEach(m=>{
  if(m[3]>=.8&&Math.abs(m[1])<=100)L.push([Math.abs(m[1])*Math.min(m[3],2),g,t,m])})));L.sort((a,b)=>b[0]-a[0]);
 const T=L.filter(x=>!seen.has(x[2].who)&&seen.add(x[2].who)).slice(0,7);if(!T.length)o.lastChild.remove();
 T.forEach(([z,g,t,m])=>{const b=el('<button><span class="pl" aria-hidden="true">'+PL+'</span><span><b>'+E(t.who)+'</b>, '+Math.abs(m[1])+' cents '
  +(m[1]>0?'sharp':'flat')+'<small>'+E(g.title)+', '+ck(m[0])+'</small></span></button>');
  b.onclick=()=>{const r=rows.get(t.file);r.r.closest('details').open=true;start(r,Math.max(0,m[0]-1.5))};o.lastChild.append(b)});
 return o}
let day=D.data.find(s=>s.id===location.hash.slice(1))||D.data[0];
function songs(){V.innerHTML='<div class="days" role="group" aria-label="Services">'+D.data.map(s=>'<button data-d="'+s.id+'" aria-pressed="'
  +(s===day)+'">'+E(s.label)+'</button>').join('')+'</div>';
 V.querySelectorAll('[data-d]').forEach(b=>b.onclick=()=>{stop();day=D.data.find(s=>s.id===b.dataset.d);
  history.replaceState(null,'','#'+day.id);const x=V.firstChild.scrollLeft;songs();V.firstChild.scrollLeft=x});
 const s=el('<section style="margin-top:22px"><h2>'+E(day.label)+'</h2></section>');s.append(over(day));
 if(day.reports.length)s.append(el('<div><h2 class="k">Reports</h2><div class="rep">'+day.reports.map(r=>'<a href="'+D.base+r.file+'">'+E(r.title)
  +'</a>').join('')+'</div></div>'));
 s.append(el('<div><h2 class="k">Songs</h2><p class="soft">Each singer and player was recorded on their own microphone. Tap another name while a '
  +'song plays to hear that person at the same place.</p></div>'));
 day.songs.forEach((g,i)=>{const d=el('<details'+(i?'':' open')+'><summary><h3>'+E(g.title)+'</h3><small class="soft">'+ck(g.dur)
  +'</small></summary></details>');g.tracks.forEach(t=>d.append(row(g,t)));s.append(d)});V.append(s);V.insertAdjacentHTML('beforeend',KEY)}
function people(){V.innerHTML='<section><h2>Everyone</h2><p class="soft">Tap a name to see exactly what that person sees. Only singers and '
  +'instruments that play one note at a time have their notes counted. Parts are not equally hard, '
  +'so compare people with their own last service.</p>'+KX+'<div class="tw"><table><thead><tr><th>Name</th>'
  +D.data.map(s=>'<th>'+E(s.label)+'</th>').join('')+'</tr></thead><tbody>'+D.people.map(i=>'<tr><th><a href="'+D.base+D.pages[i]+'">'+E(i)
  +'</a></th>'+D.data.map(s=>{const x=tot(s,i);return '<td>'+(!x?'':x.h?'<b>'+pc(x)+'</b><small>'+x.k+' of '+x.h+' off</small>'
  +br(x,30):'<small>Recorded</small>')+'</td>'}).join('')+'</tr>').join('')+'</tbody></table></div></section>'}
function links(){V.innerHTML='<section><h2>Links to share</h2>'+(D.here?'<p>Put the site online first. The links to send are then here, on the '
  +'online page.</p>':'<p>Send each person their own link. It opens only their own recordings, with no password. Anyone who has the link can '
  +'open it, so send it to that person only.</p>')+'</section>';
 if(!D.here)D.people.forEach(i=>{const u=new URL(D.pages[i].replace('index.html',''),location.href.split('#')[0]).href,
  r=el('<div class="lk"><b>'+E(i)+'</b><button>Copy link</button></div>'),b=r.lastChild;b.setAttribute('aria-label','Copy link for '+i);
  b.onclick=async()=>{try{await navigator.clipboard.writeText(u);b.textContent='Copied'}catch(e){prompt('Copy this link',u)}
   setTimeout(()=>b.textContent='Copy link',1800)};V.append(r)})}
const N=$('nav');Object.entries({Services:songs,People:people,'Links to share':links}).forEach(([n,f],k)=>{
 const b=el('<button aria-pressed="'+!k+'">'+n+'</button>');
 b.onclick=()=>{N.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b));stop();f()};N.append(b)});songs()}
"""

# the password page: the key is made from the password and kept on this device, never sent anywhere
UNLOCK = """
const L=JSON.parse($('#l').textContent),un=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0)),SAVE='key '+location.pathname;
const keep={get:()=>{try{return localStorage.getItem(SAVE)}catch(e){return null}},set:v=>{try{v?localStorage.setItem(SAVE,v):localStorage.removeItem(SAVE)}catch(e){}}};
async function open_(raw){const k=await crypto.subtle.importKey('raw',raw,'AES-GCM',false,['decrypt']);
 const t=await crypto.subtle.decrypt({name:'AES-GCM',iv:un(L.iv)},k,un(L.text));
 const D=JSON.parse(new TextDecoder().decode(t));$('#door').hidden=true;$('#in').hidden=false;show(D);
 $('#out').onclick=()=>{keep.set(null);location.href=location.pathname}}
if(!globalThis.crypto||!crypto.subtle)$('#err').textContent='This page needs an address that starts with https.';
else{const k=keep.get();if(k)open_(un(k)).catch(()=>keep.set(null));
$('form').onsubmit=async e=>{e.preventDefault();const b=$('form button');b.disabled=true;b.textContent='Opening';$('#err').textContent='';
 try{const p=await crypto.subtle.importKey('raw',new TextEncoder().encode($('#pw').value.trim()),'PBKDF2',false,['deriveBits']);
  const raw=new Uint8Array(await crypto.subtle.deriveBits({name:'PBKDF2',hash:'SHA-256',salt:un(L.salt),iterations:L.rounds},p,256));
  await open_(raw);keep.set(btoa(String.fromCharCode(...raw)))}
 catch(x){$('#err').textContent='That password is not right. Try again.'}
 b.disabled=false;b.textContent='Open'}}
"""

BAR = """<div id="bar" hidden><div><button class="pl" id="pp" aria-label="Play"></button><div id="now"><b></b><span></span></div>
<small id="tm" class="soft"></small><button class="sk" id="bk" aria-label="Back 10 seconds">-10</button>
<button class="sk" id="fw" aria-label="Forward 10 seconds">+10</button></div></div>"""


def _json(d):
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _page(title, body, data, run):
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">{PRIVATE}<title>{title}</title>'
        f'<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><style>{CSS}</style></head><body>{body}'
        f"{data}<script>{JS}{run}</script></body></html>"
    )


def _data(d):
    return f'<script type="application/json" id="d">{_json(d)}</script>'


SHOW = "show(JSON.parse($('#d').textContent));"


def member(name, d):
    body = f'<main><h1>{name}</h1><p>Your own recordings, from your own microphone. It also picks up people who stand nearby. '
    body += f'Tap a marked note to hear it.</p><div id="v"></div></main>{BAR}'
    return _page(name, body, _data(d), SHOW)


def _wave():
    h = [6 + 34 * abs(math.sin(i * 0.9) * math.sin(i * 0.31) + 0.35 * math.sin(i * 2.3)) for i in range(58)]
    bars = "".join(f"M{i * 8} {45 - v:.0f}h4v{2 * v:.0f}h-4z" for i, v in enumerate(h))
    return f'<svg viewBox="0 0 460 90" preserveAspectRatio="none" aria-hidden="true"><path d="{bars}"/></svg>'


def _inside(title, out=""):
    return f'<h1>{title}</h1><p>Every service on this site, with its songs and reports.</p><nav aria-label="Views"></nav><div id="v"></div>{out}'


def leader(title, d):
    return _page(title, f"<main>{_inside(title)}</main>{BAR}", _data(d), SHOW)


def locked(title, box):
    out = '<p style="margin-top:44px"><button class="out" id="out">Sign out on this device</button></p>'
    body = f"""<main><div id="door" class="gate">{_wave()}<h1>{title}</h1><form><label for="pw">Leader's password</label>
<input id="pw" type="password" autocomplete="current-password" required><p class="err" id="err" role="alert"></p><button>Open</button></form>
<p class="soft">Singing or playing? Open the link you were sent. It shows your own recordings.</p></div>
<div id="in" hidden>{_inside(title, out)}</div></main>{BAR}"""
    return _page(title, body, f'<script type="application/json" id="l">{_json(box)}</script>', UNLOCK)
