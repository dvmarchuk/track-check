// The pages of the private site. Everything a person may see is in D; this draws it.
// Addresses after the #: a service, a service with song and voice, people, or person/ID/SERVICE. So the browser's Back button works.
const $=(s,r)=>(r||document).querySelector(s),$$=(s,r)=>[...(r||document).querySelectorAll(s)];
function show(D){
D.data.forEach(S=>S.songs=S.songs.filter(g=>g.tracks.length)); // no microphone played in it. The ids of the others hold their number
const A=new Audio(),L=D.lead;A.preload='metadata';
if(L&&!D.here)D.links=Object.fromEntries(Object.keys(D.pages).map(i=>[i,new URL(D.pages[i].replace('index.html',''),location.href.split('#')[0]).href]));
const svg=p=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+p+'"/></svg>',PL=svg('M7 4v16l13-8z'),PA=svg('M6 4h4v16H6zM14 4h4v16h-4z'),GO='<svg class="go" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 4l8 8-8 8-1.6-1.6L12.800 12 6.400 5.600z"/></svg>',UP=svg('M16 4l-8 8 8 8 1.600-1.600L11.200 12l6.400-6.400z');
const ck=s=>{s=Math.max(0,Math.floor(s));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')},E=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])),pl=(n,w)=>n+' '+w+(n===1?'':'s');
const NM=i=>i==='everyone'?'Everyone':i==='stream'?'The stream':D.names[i],SB={everyone:'Rough mix',stream:'The finished mix'};
const when=S=>{const m=S.label.match(/^(\w+), (\w+ \d+)(?:, (\d{4}))?$/);return m?{day:m[1],md:m[2],y:m[3]||'',sh:m[2].replace(/^(\w{3})\w*/,'$1')}
 :{day:'',md:S.label,y:'',sh:S.label.length>14?S.label.slice(0,13)+'\u2026':S.label}};
const full=S=>{const d=when(S);return E(d.day?d.day+', '+d.md:d.md)},md=S=>E(when(S).md),sh=S=>E(when(S).sh);
const T={};D.data.forEach(S=>S.songs.forEach(g=>g.tracks.forEach(t=>T[t.id]={S,g,t})));
const voices=S=>S.songs.some(g=>g.tracks.length>1);
// counting
const tot=(songs,id)=>{let h=0,f=0,s=0,u=0,on=false;songs.forEach(g=>g.tracks.forEach(t=>{if(t.who===id){on=true;if(t.marks){h+=t.held;u+=t.dots.length-t.held;t.marks.forEach(m=>m[1]>0?s++:f++)}}}));return on?{h,f,s,u,k:f+s}:null};
const lean=x=>x.k<3?'':x.f>=2*x.s?', mostly flat':x.s>=2*x.f?', mostly sharp':', some flat and some sharp';
const todo=k=>k?k+' to check':'All in tune';
const say=m=>{const a=Math.abs(m[1]),w=m[1]>0?'sharp':'flat';return a<50?'a little '+w:a<65?w:'very '+w};
const notes=songs=>songs.flatMap(g=>g.tracks.flatMap(t=>(t.marks||[]).map(m=>({g,t,m,z:Math.min(Math.abs(m[1]),100)*Math.min(m[3],2)}))));
const clear=(a,n)=>[...a].sort((x,y)=>y.z-x.z).slice(0,n);
// sound
let cur=null,want=null,tried=0,busy=false,view=null;
function play(o,at){
 if(cur===o){if(at!=null){if(want!==null)want=at;else A.currentTime=at}A.play().catch(()=>{});return paint()}
 cur=o;want=at||0;busy=true;A.src=D.base+o.t.file;A.play().catch(()=>{});
 if('mediaSession'in navigator)navigator.mediaSession.metadata=new MediaMetadata({title:o.g.title,artist:NM(o.t.who),album:when(o.S).md});
 paint()}
A.onloadedmetadata=()=>{if(want)A.currentTime=want;want=null};
A.onerror=()=>{if(!cur||!A.src)return;const at=want??A.currentTime,o=cur;if(tried++<2){cur=null;play(o,at)}else{busy=false;cur=null;paint();say2('Could not play this. Check your connection and try again.')}};
const say2=x=>{$('#bar').hidden=false;$('#now b').translate=true;$('#now b').textContent=x;$('#now span').textContent=''};
A.onplaying=()=>{tried=0;busy=false;paint()};A.onwaiting=()=>{busy=true;paint()};A.onplay=A.onpause=A.onended=A.ontimeupdate=A.onseeked=()=>paint();
const jump=s=>{if(cur&&want===null)A.currentTime=Math.max(0,Math.min(A.duration||0,A.currentTime+s))};
if('mediaSession'in navigator)[['seekbackward',()=>jump(-10)],['seekforward',()=>jump(10)]].forEach(([k,f])=>{try{navigator.mediaSession.setActionHandler(k,f)}catch(e){}});
// everything that changes while sound plays
let seen=true;const IO=new IntersectionObserver(e=>{seen=e[e.length-1].isIntersecting;paint()});
function paint(){
 const on=!!cur&&!A.paused,s=cur?want??A.currentTime:0,ic=on?PA:PL,nm=on?'Pause':'Play';
 const set=(b,i)=>{if(b.dataset.i!==i){b.innerHTML=i===PA?PA:PL;b.dataset.i=i}b.setAttribute('aria-label',nm)};
 const here=view&&cur&&view.t===cur.t;
 if(view){const b=$('.big'),w=$('.w'),r=$('.w input');if(b){const i=here?ic:PL;if(b.dataset.i!==i){b.innerHTML=i;b.dataset.i=i}b.setAttribute('aria-label',here&&on?'Pause':'Play');b.classList.toggle('load',!!here&&busy&&on);
  const q=here?s:0;w.style.setProperty('--p',Math.min(100,q/view.t.sec*100)+'%');const hp=$('.player .hd2');if(hp)hp.parentNode.style.setProperty('--p',Math.min(100,q/view.g.dur*100)+'%');if(document.activeElement!==r||on)r.value=q;r.setAttribute('aria-valuetext',ck(q));$('#t0').textContent=ck(q);
  $$('.nt[data-at]').forEach(n=>n.classList.toggle('at',!!here&&n.dataset.n===view.t.id&&q>=+n.dataset.at-.4&&q<+n.dataset.at+1.6))}}
 $$('.ch').forEach(c=>{const p=cur&&CH[c.dataset.c].find(p=>!p.note&&p.t===cur.t&&s>=p.m[0]-.15&&s<p.m[0]+p.m[3]);ring(c,p||(c._p&&cur&&c._p.t===cur.t&&on&&s<c._p.m[0]?c._p:null))});
 $$('.row[data-t]').forEach(r=>{const x=!!cur&&T[r.dataset.t].g===cur.g;r.classList.toggle('on',x);const i=$('.ic',r),h=x&&on?PA:PL;if(i&&i.dataset.i!==h){i.innerHTML=h;i.dataset.i=h}});
 const bar=$('#bar');if(!cur){if(!busy&&!$('#now b').textContent.startsWith('Could'))bar.hidden=true;return}
 $$('[data-clip]').forEach(b=>b.classList.toggle('on',on&&b.dataset.clip===cur.t.file));if(cur.t.clip){bar.hidden=true;return}
 bar.hidden=!!(view&&view.g===cur.g&&seen);set($('#pp'),ic);$('#pp').classList.toggle('load',busy&&on);$('#now b').translate=false;$('#now b').textContent=cur.g.title;$('#now span').textContent=NM(cur.t.who)+', '+when(cur.S).md;$('#now').href='#'+cur.g.id+'/'+cur.t.who;$('#bt').textContent=ck(s)}
// parts
const bars=w=>{let d='';for(let i=0;i<w.length;i+=2){const h=Math.max(1.500,Math.max(parseInt(w[i],36),parseInt(w[i+1]||'0',36))/35*60);d+='M'+i*4+' '+(46-h/2).toFixed(1)+'h5v'+h.toFixed(1)+'h-5z'}return d};
const songRow=(g,who)=>{const t=g.tracks.find(t=>t.who===who)||g.tracks[0],k=who?(t.marks?t.marks.length:null):g.tracks.some(t=>t.marks)?notes([g]).length:null;
 return '<a class="row" data-t="'+E(t.id)+'" href="#'+g.id+'/'+t.who+'"><span class="ic" style="flex:none" aria-hidden="true">'+PL+'</span><span><b translate="no">'+E(g.title)+'</b><small>'+E(g.clock)+', '+ck(g.dur)+' long</small></span>'+(k===null?'':'<em>'+todo(k)+'</em>')+'</a>'};
const noteRow=(n,name,song,link)=>{const m=n.m,c=m[1]>0?'s':'f',a='data-n="'+E(n.t.id)+'" data-at="'+m[0]+'"',i='<time>'+ck(m[0])+'</time><span>'+(name?'<b>'+E(NM(n.t.who))+'</b> ':'')+'<u class="'+c+'">'+(name?say(m):say(m).replace(/^./,x=>x.toUpperCase()))+'</u>'+(song?'<small translate="no">'+E(n.g.title)+'</small>':'')+'</span><small>'+E(m[2])+', '+Math.abs(m[1])+' cents</small>';
 return link?'<a class="nt" '+a+' href="#'+n.g.id+'/'+n.t.who+'">'+i+'</a>':'<button class="nt" '+a+'>'+i+'</button>'};
const HOW='<details><summary>How are notes checked?</summary><p>A computer measured the pitch of each clear note held for half a second or longer. Shorter notes were not checked, so some of those can be off. A note is off when it is 35 cents or more from the right pitch. 100 cents is the step from one piano key to the next. A note is marked only when three more readings, made in other ways, agree that it was off all the way through. Hollow dots did not pass that, so they are not counted. Nobody has listened to the notes, so trust your ear.</p></details>';
const up=(h,t)=>'<a class="up" href="#'+h+'">'+UP+E(t)+'</a>';
const foot=L&&!D.here?'<footer><button id="out" class="more">Sign out on this device</button></footer>':'';
const dates=now=>{let y='';return D.data.map(S=>{const d=when(S),h=d.y!==y?'<h2>'+E(y=d.y)+'</h2>':'';return h+'<a class="li" href="#'+S.id+'"'+(S.id===now?' aria-current="page"':'')+'><b>'+E(d.md)+'</b><small>'+(d.day?E(d.day)+', ':'')+pl(S.songs.length,'song')+'</small></a>'}).join('')};
// the chart: one dot for every held note, sharp above, flat below
let CH={},cn=0;const Y=o=>50-Math.max(-78,Math.min(78,o))/78*46;
// one off note as it was sung, and the same in tune: two short files of their own, only on the page of the person who sang
const wr=d=>D.write&&D.names[d.t.who]?'<button class="wt" data-wt="'+E(d.t.id)+'" data-at="'+d.m[0]+'">Write a note</button>':'';
const two=d=>{const c=d.m[4]===1&&(d.t.tune||{})[d.t.dots.indexOf(d.m)];return c?'<span class="pair" data-g="'+E(d.t.id)+'">'+['What you sang','In tune, your own voice'].map((w,i)=>'<button data-clip="'+c[i]+'">'+PL+w+'</button>').join('')+'</span>':''};
const at2=d=>{const m=d.m;if(d.note)return '<b>'+(L?'Your note'+(d.multi?' for '+E(NM(d.t.who)):''):'From your leader')+': \u201c'+E(d.note.text)+'\u201d</b> '+(d.solo?'':E(d.g.title)+', ')+ck(d.note.t);return '<b>'+(d.multi?E(NM(d.t.who))+', ':'')+E(m[2])+(m[4]===1?', '+say(m):m[4]===2?', too unclear to call':', in tune')+'</b>, '+(m[4]===2?'':Math.abs(m[1])+' cents'+(m[4]===1?'':m[1]<0?' flat':' sharp')+', ')+m[3]+' seconds. '+(d.solo?'':E(d.g.title)+', ')+ck(m[0])+(d.solo?'':' <a data-stop href="#'+d.g.id+'/'+d.t.who+'">Open song</a>')+wr(d)+wrongBtn(d)+two(d)};
function chart(gs,who,solo){const id='c'+cn++,sum=gs.reduce((a,g)=>a+g.dur,0),gap=gs.length>1?10:0,W=1000-gap*(gs.length-1),P=[];let x=0,bg='',nm='';
 gs.forEach(g=>{const w=g.dur/sum*W;bg+='<rect class="bd" x="'+x.toFixed(1)+'" width="'+w.toFixed(1)+'" y="'+Y(35).toFixed(1)+'" height="'+(Y(-35)-Y(35)).toFixed(1)+'"/><line class="ml" x1="'+x.toFixed(1)+'" x2="'+(x+w).toFixed(1)+'" y1="50" y2="50"/>';
  nm+='<span translate="no" style="width:'+((w+gap)/10).toFixed(2)+'%">'+E(g.title)+'</span>';
  g.tracks.forEach(t=>{if(t.dots&&(!who||t.who===who))t.dots.forEach(m=>P.push({g,t,m,solo,multi:!who,x:x+Math.min(1,(m[0]+m[3]/2)/g.dur)*w,y:Y(m[1])}))});x+=w+gap});
 const NP=[];x=0;gs.forEach(g=>{const w=g.dur/sum*W;NT.forEach(n=>{const o=T[n.track];if(o.g===g&&(!who||o.t.who===who))NP.push({g,t:o.t,note:n,solo,multi:!who,m:[n.t,0,'',0,9],x:x+Math.min(1,n.t/g.dur)*w,y:-7})});x+=w+gap});
 CH[id]=P.concat(NP);const d=f=>P.filter(f).map(p=>'M'+p.x.toFixed(1)+' '+p.y.toFixed(1)+'h.01').join(''),pa=(c,f)=>{const q=d(f);return q?'<path class="'+c+'" d="'+q+'"/>':''};
 const un=pa('u',p=>p.m[4]===2),k=P.filter(p=>p.m[4]===1).length;
 return '<div class="ch'+(NP.length?' hn':'')+'" data-c="'+id+'" role="img" aria-label="'+pl(P.length,'held note')+', '+k+' to check"><svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">'+bg+pa('k',p=>p.m[4]===0)+un+un.replace('"u"','"v"')+'<path class="r1" d=""/><path class="r2" d=""/>'+pa('x',p=>p.m[4]===1&&p.m[1]>0)+pa('y',p=>p.m[4]===1&&p.m[1]<0)+(NP.length?'<path class="q" d="'+NP.map(p=>'M'+p.x.toFixed(1)+' '+p.y+'h.01').join('')+'"/>':'')+'</svg>'+(solo?'<small>Sharp</small><small>Flat</small><span class="hd2"></span>':'')+'</div>'+(gs.length>1?'<div class="ns" aria-hidden="true">'+nm+'</div>':'')+'<p class="tip" aria-live="polite">'+(id==='c0'?'Tap a dot to hear that note.':'')+'</p>'}
const KEY=()=>'<p class="key"><span><i></i>In tune</span><span class="s"><i></i>Sharp</span><span class="f"><i></i>Flat</span><span><i class="o"></i>Too unclear to call</span>'+(NT.length?'<span><i class="sq"></i>'+(L?'Your note':'Note from your leader')+'</span>':'')+'</p>';
const near=(c,e)=>{const r=c.getBoundingClientRect(),X=e.clientX-r.left,Z=e.clientY-r.top;let b=null,bd=30;CH[c.dataset.c].forEach(p=>{const d=Math.hypot(p.x/1000*r.width-X,p.y/100*r.height-Z)*(p.m[4]===1||p.note?.65:1);if(d<bd){bd=d;b=p}});return{b,f:X/r.width}};
const ring=(c,p)=>{const d=p?'M'+p.x.toFixed(1)+' '+p.y.toFixed(1)+'h.01':'';if(c.dataset.r!==d){c.dataset.r=d;$('.r1',c).setAttribute('d',d);$('.r2',c).setAttribute('d',d)}};
const tipOf=c=>{let n=c.nextElementSibling;while(n&&!n.classList.contains('tip'))n=n.nextElementSibling;return n};
// notes from the leader: a line of words pinned to a moment, from notes.txt. Written only on the leader's own computer (make_site.py --notes)
let NT=D.data.flatMap(S=>S.songs.flatMap(g=>g.tracks.flatMap(t=>(t.notes||[]).map(n=>({...n,track:t.id})))));
const card=(n,song)=>{const o=T[n.track];return '<div class="ln"><p>'+E(n.text)+'</p><small>'+(L&&view?E(NM(o.t.who))+', ':'')+(song?E(o.g.title)+', ':'')+'at '+ck(n.t)+'</small><div class="fx"><button class="btn" data-ln="'+E(n.track)+'" data-at="'+n.t+'">Play it</button>'+(D.write?'<button class="btn" data-del="'+n.id+'">Delete</button>':'')+'</div></div>'};
const written=(a,song,head)=>a.length?'<section class="lns"><h2>'+head+'</h2>'+[...a].sort((p,q)=>p.t-q.t).map(n=>card(n,song)).join('')+'</section>':'';
const mine1=()=>{const{g,t}=view;return written(NT.filter(n=>n.track===t.id||(L&&t.who==='everyone'&&T[n.track].g===g)),false,L?'Your notes here':'From your leader')};
const post=async q=>{let r,b;try{r=await fetch('/notes',{method:'POST',headers:{'content-type':'application/json','x-key':D.write},body:JSON.stringify({...q,made:D.made})});b=await r.json()}catch(e){throw Error('This did not go through. Is make_site.py still running?')}if(!r.ok)throw Object.assign(Error(b.error),{saved:b.saved});NT=b.notes;if(view)redo();else{moved='stay';draw()}return b};
function write(after,id,at){const old=$('.wf');if(old)old.remove();A.pause();const o=T[id],f=document.createElement('form');f.className='wf';f.innerHTML='<label for="wx">Note for '+E(NM(o.t.who))+', at '+ck(at)+'</label><textarea id="wx" maxlength="500" required placeholder="Breathe before this line"></textarea><p class="err" role="alert"></p><div><button class="btn yes">Save</button><button type="button" class="btn no">Cancel</button></div><p class="soft">Only '+E(NM(o.t.who))+' and you can see it, once the site is online again.</p>';
 after.after(f);const x=$('textarea',f),b=$('button',f);x.focus();f.scrollIntoView({block:'nearest'});$('.no',f).onclick=()=>f.remove();
 f.onsubmit=async e=>{e.preventDefault();if(b.disabled)return;b.disabled=true;b.textContent='Saving';try{await post({do:'add',track:id,t:at,text:x.value})}catch(q){$('.err',f).textContent=q.message;if(q.saved)b.textContent='Saved';else{b.disabled=false;b.textContent='Save'}}}}
// what people send back. There is no server to take an answer, so the page keeps it on this phone and writes a short text to send to the leader
const KEEP='answers '+location.pathname,SAID=(()=>{try{return JSON.parse(localStorage.getItem(KEEP))||{}}catch(e){return{}}})();SAID.heard=SAID.heard||{};
// a mark is kept by service and song, without the person at the end of a track's id: that part was another one after every new service once
const bare=s=>s.replace(/-p\w+(?= |$)/,'');SAID.wrong=(SAID.wrong||[]).map(w=>[bare(w[0]),w[1]]).filter((w,i,a)=>i===a.findIndex(v=>v.join()===w.join()));SAID.sent=(SAID.sent||[]).map(bare);
const HEARD={yes:'Yes',some:'A little',no:'No'},HL={yes:'could hear themselves',some:'could hear themselves only a little',no:'could not hear themselves'},bar1=s=>s.replace(/\|/g,'/').trim(),day1=s=>bar1(s).replace(/^[# ]+/,'');let ch9=null;
const own2=t=>t.who!=='everyone'&&t.who!=='stream',wrongAt=(t,s)=>(t.wrong||[]).find(w=>Math.abs(w.t-s)<.06),mineAt=(t,s)=>SAID.wrong.some(w=>w[0]===bare(t.id)&&w[1]===s);
const lines=()=>L?[]:D.data.flatMap(S=>[...(SAID.heard[S.id]&&SAID.heard[S.id]!==(S.heard||{})[D.me]?[[S.id+' '+SAID.heard[S.id],day1(S.label)+' | '+bar1(NM(D.me))+' | could hear themselves: '+HEARD[SAID.heard[S.id]].toLowerCase()]]:[]),
 ...S.songs.flatMap(g=>g.tracks.flatMap(t=>SAID.wrong.filter(w=>w[0]===bare(t.id)&&!wrongAt(t,w[1])&&t.dots.some(d=>d[0]===w[1]&&d[4]===1)).map(w=>[w.join(' '),[day1(S.label),bar1(NM(D.me)),g.id.split('/')[1]+' '+bar1(g.title),ck(w[1])+'.'+Math.round(w[1]*10)%10,'this mark is wrong'].join(' | ')])))]);
const keep1=()=>{try{localStorage.setItem(KEEP,JSON.stringify(SAID))}catch(e){}$$('.out').forEach(x=>x.innerHTML=out1())};
const out1=()=>{const a=lines(),n=a.filter(q=>!SAID.sent.includes(q[0])).length;return !a.length?'':'<div class="ask"><b>'+(n?pl(n,'answer')+' not sent yet':'Sent to your leader')+'</b><p class="soft">'+(n?'This page can’t send it by itself. Send the text to your leader like any message.':'It shows here once your leader has put it on the site.')+'</p><div class="fx"><button class="btn" data-out>'+(n?'Send to your leader':'Send again')+'</button></div></div>'};
const sendOut=()=>{const q=lines(),text=q.map(x=>x[1]).join('\n'),done=()=>{SAID.sent=q.map(x=>x[0]);keep1()};
 if(navigator.share)navigator.share({text}).then(done,()=>{});else(navigator.clipboard?navigator.clipboard.writeText(text):Promise.reject()).then(()=>{done();const b=$('.out b');if(b)b.textContent='Copied. Paste it into a message to your leader.'},()=>{prompt('Copy this text and send it to your leader',text);done()})};
function heardAsk(id,S){const last=D.data.find(s=>s.songs.some(g=>g.tracks.some(t=>t.who===id))),v=L?(S.heard||{})[id]:SAID.heard[S.id]||(S.heard||{})[id];
 if(L)return v?'<p class="fact">'+E(NM(id))+' '+HL[v]+'.</p>':'';if(!v&&S!==last)return '';
 if(v&&ch9!==S.id)return '<div class="ask"><b>Could you hear yourself?</b> '+HEARD[v]+'.<div class="fx"><button class="btn" data-hc="'+S.id+'">Change</button></div></div>';
 return '<div class="ask"><b>Could you hear yourself this time?</b><p class="soft">If you could not, that is for the sound desk to fix, not for you to practice.</p><div class="fx">'+Object.keys(HEARD).map(k=>'<button class="btn" data-hv="'+k+'" data-hs="'+S.id+'">'+HEARD[k]+'</button>').join('')+'</div></div>'}
const heardLine=(id,S)=>{const v=(S.heard||{})[id];return L&&v&&v!=='yes'?'<p class="sub">'+E(NM(id))+' '+HL[v]+'.</p>':''};
const wrongBtn=d=>{if(d.note||!own2(d.t))return '';const w=wrongAt(d.t,d.m[0]);
 if(w)return ' <span class="soft">'+(w.state==='agree'?(L?'You took this mark away.':'Your leader took this mark away.'):w.state==='keep'?(L?'You kept this mark.':'Your leader listened and kept this mark.'):L?E(NM(d.t.who))+' says this mark is wrong.':'You said this mark is wrong. Your leader will decide.')+'</span>';
 return d.m[4]!==1||L?'':mineAt(d.t,d.m[0])?' <button class="wt" data-wm="'+E(d.t.id)+'" data-at="'+d.m[0]+'">You said this mark is wrong. Undo</button>':' <button class="wt" data-wm="'+E(d.t.id)+'" data-at="'+d.m[0]+'">This mark is wrong</button>'};
function wrongList(){const W=Object.values(T).flatMap(o=>(o.t.wrong||[]).map(w=>({o,w}))),O=W.filter(x=>x.w.state==='open'),G=W.filter(x=>x.w.state==='agree');
 const row=({o,w})=>{const m=o.t.dots.find(m=>Math.abs(m[0]-w.t)<.06),b=(k,t)=>'<button class="btn" data-ws="'+w.id+'"'+(k?' data-keep="1"':'')+'>'+t+'</button>';return '<a class="nt" data-n="'+E(o.t.id)+'" data-at="'+w.t+'" href="#'+o.g.id+'/'+o.t.who+'"><time>'+ck(w.t)+'</time><span><b>'+E(NM(o.t.who))+'</b><small><span translate="no">'+E(o.g.title)+'</span>, '+sh(o.S)+'</small></span><small>'+E(m[2])+', '+Math.abs(m[1])+' cents</small></a>'+(!D.write?'':'<div class="fx">'+(w.state==='open'?b(0,'Take the mark away')+b(1,'Keep it'):b(1,'Put it back'))+'</div>')};
 return (O.length?'<section><div class="hd"><h2>Is this mark wrong?</h2><small class="soft">Tap to hear</small></div><p class="soft" style="margin-bottom:8px">The singer says so. You decide'+(D.write?'':', on the computer that makes the site: make_site.py with --notes')+'. A mark you take away is no longer counted.</p>'+O.map(row).join('')+'</section>':'')+(G.length?'<section><details><summary>Marks you took away, '+G.length+'</summary>'+G.map(row).join('')+'</details></section>':'')
 +(D.write?'<section><div class="hd"><h2>What people sent you</h2></div><form class="wf" id="pa"><label for="px">Paste a message with answers</label><textarea id="px" required></textarea><p class="err" role="alert"></p><div><button class="btn yes">Add</button></div></form></section>':'')}
// the same song at another service. t.then: [{id, map: [[here, there], ...], same: [notes alike, notes compared], again: [[here, cents, there, cents], ...]}]
const over=(m,x)=>{if(x<=m[0][0])return m[0][1];for(let i=1;i<m.length;i++)if(x<=m[i][0]){const[a,b]=m[i-1],[c,d]=m[i];return c===a?d:b+(d-b)*(x-a)/(c-a)}return m[m.length-1][1]};
function thenNow(){const{S,g,t}=view,A1=(t.then||[]).map(x=>({x,o:T[x.id]})).filter(y=>y.o);if(!A1.length)return '';
 return '<section class="th">'+A1.map(({x,o})=>{const k=u=>u.marks.length+' of '+u.held,far=x.same&&x.same[1]>=8&&x.same[0]/x.same[1]<.6,m=x.map.map(([a,b])=>[b,a]),old=D.data.indexOf(o.S)>D.data.indexOf(S),two=old?[[o.S,o.t],[S,t]]:[[S,t],[o.S,o.t]],ag=(x.again||[]).filter(a=>t.marks&&t.marks.some(q=>Math.abs(q[0]-a[0])<.06));
  const fit=o.t.dots&&!far?o.t.dots.filter(q=>q[0]>=m[0][0]-1&&q[0]<=m[m.length-1][0]+1):[];
  return '<div class="hd"><h2>The same song on '+md(o.S)+'</h2></div>'+(t.marks&&o.t.marks?'<p class="soft">'+(far?E(L?NM(t.who):'You')+' sang another part that day, so the notes can’t be compared. You can still listen.':'Notes to check. '+two.map(([a,u])=>md(a)+': '+k(u)+'.').join(' ')+(ag.length?'':' No note was off both times.'))+'</p>':'')
  +'<div class="fx"><button class="btn" data-tn="'+E(x.id)+'">Hear both days</button><a class="btn" href="#'+o.g.id+'/'+o.t.who+'">Open <span>'+sh(o.S)+'</span></a></div>'+(fit.length?thenChart(fit,o,g,m):'')
  +(ag.length?'<p class="fact">Off to the same side both times. These are worth practicing.</p>'+ag.map(a=>noteRow({g,t,m:t.marks.find(q=>Math.abs(q[0]-a[0])<.06)},false,false)).join(''):'')}).join('')+'</section>'}
// the other time's dots, each where the same moment is in this recording. A tap plays the other time
function thenChart(fit,o,g,m){const id='c'+cn,keep=NT;NT=[];const h=chart([{...g,tracks:[{...o.t,dots:fit.map(q=>[over(m,q[0]),...q.slice(1)])}]}],o.t.who,true);NT=keep;CH[id].forEach((p,i)=>{p.m=fit[i];p.t=o.t;p.g=o.g;p.solo=false});return h}
// one line from both, the older first. Playing anything else stops it
let DU=null;function duo(id){const{g,t}=view,x=t.then.find(x=>x.id===id),o=T[id],s=cur&&cur.t===t?want??A.currentTime:0,M=t.dots||[],end=x.map[x.map.length-1][0];
 let a=Math.max(x.map[0][0],s-1);if(!s){const f=M.find(m=>m[4]===1&&m[0]>x.map[0][0])||M[0];if(f)a=Math.max(0,f[0]-3)}
 a=Math.max(0,Math.min(a,end-8));const p=[[o,over(x.map,a),over(x.map,a+8)],[T[t.id],a,a+8]];if(p[0][2]-p[0][1]<4)p[0][2]=p[0][1]+8;
 if(D.data.indexOf(o.S)<D.data.indexOf(view.S))p.reverse();play(p[0][0],p[0][1]);DU={p,i:0}}
A.addEventListener('timeupdate',()=>{if(!DU||want!==null||A.paused)return;const[o,a,b]=DU.p[DU.i],s=A.currentTime;if(!cur||cur.t!==o.t||s<a-1.5||s>b+2)DU=null;else if(s>=b)turn()});A.addEventListener('ended',()=>{if(DU)turn()});
const turn=()=>{if(DU.i){DU=null;A.pause()}else{const q=DU.p[1];play(q[0],q[1]);DU.i=1}};
// for the leader: who sang together, and where singers of one part had two notes at once
const sang=(g,t)=>!L||t.who!=='everyone'?'':(g.split&&g.split.length?'<section><div class="hd"><h2>Two notes at once</h2><small class="soft">Tap to hear</small></div><p class="soft" style="margin-bottom:8px">These singers had the same notes before and after, but not here. It can be meant, so listen first.</p>'+g.split.map(([s,a,x,b,y])=>'<button class="nt" data-n="'+E(t.id)+'" data-at="'+s+'"><time>'+ck(s)+'</time><span>'+E(names(a.map(NM)))+': '+x+'. '+E(names(b.map(NM)))+': '+y+'</span></button>').join('')+'</section>':'')
 +(g.parts?'<section><div class="hd"><h2>Who sang together</h2></div>'+g.parts.map(p=>'<p class="fact">'+(p.length>1?'The same notes: ':'A part alone: ')+E(names(p.map(NM)))+'</p>').join('')+'</section>':'');
// how long a service stays, if the leader wants it deleted after some time
const until=S=>{if(!S.until)return '';const d=new Date(S.until+'T00:00:00'),n=Math.ceil((d-new Date())/864e5),w=d.toLocaleDateString('en-US',{month:'long',day:'numeric',year:'numeric'});
 return L?n>14?'':'<p class="fact">'+(n>0?'These recordings are due to be deleted on '+w+'.':'These recordings were due to be deleted on '+w+'.')+' Run make_site.py: it asks before it deletes, then put the site online again.</p>':n<1?'':'<p class="sub">These recordings stay here until '+w+'.</p>'};
// screens
const names=a=>a.length<2?a.join(''):a.slice(0,-1).join(', ')+' and '+a[a.length-1];
// what may fairly be said about people side by side: fair.py decides, this only words it
function compare(S,R){const F=S.fair;if(!F)return '';const P=R.filter(r=>F.people[r[0]].sings),en=P.filter(r=>r[1].h>=50);if(P.length<2)return '';
 const m=Object.keys(F.apart).filter(w=>F.apart[w]==='more').map(NM),l=Object.keys(F.apart).filter(w=>F.apart[w]==='less').map(NM);
 const say=en.length<2?'Too few notes to compare people':!m.length&&!l.length?'No real difference between the singers this time':(m.length?names(m)+' had more notes to check than the others. ':'')+(l.length?names(l)+' had fewer. ':'')+(en.length-m.length-l.length>1?'The rest were about the same.':'');
 return (en.length<2?'<p class="fact">'+say+'.</p>':'<details class="cmp"><summary>'+say+'</summary><p>The dark line is this service. The light band is where the true share most likely lies. When two bands overlap, the difference can be luck.</p>'+en.map(([i,x])=>{const f=F.people[i],c=v=>Math.min(100,v/30*100);return '<div class="rg"><b>'+E(NM(i))+'</b><span><i style="left:'+c(f.lo)+'%;width:'+(c(f.hi)-c(f.lo))+'%"></i><u style="left:'+c(f.k/f.n*100)+'%"></u></span><small>'+x.k+' of '+x.h+'</small></div>'}).join('')+'</details>')}
// a place in a song that went wrong the same way every time: spots.py finds them
const TIMES=['','','twice','three times','four times','five times','six times','seven times','eight times','nine times'];
function again(own,id){const B=own.flatMap(g=>g.tracks.filter(t=>t.who===id&&t.again).flatMap(t=>t.again.map(a=>({g,t,N:a.map(s=>t.dots.find(d=>Math.abs(d[0]-s)<.06)).filter(Boolean)}))));
 return B.length?'<section><div class="hd"><h2>Off every time</h2></div>'+B.map(b=>'<p class="fact">In '+E(b.g.title)+', this '+E(b.N[0][2])+' leaned '+(b.N[0][1]<0?'flat':'sharp')+' all '+(TIMES[b.N.length]||b.N.length+' times')+'. It is the best place to start.</p>'+b.N.map(m=>noteRow({g:b.g,t:b.t,m},false,false,true)).join('')).join('')+'</section>':''}
let tb='n';
function service(S){const v=voices(S),R=Object.keys(D.names).map(i=>[i,tot(S.songs,i)]).filter(r=>r[1]&&r[1].h);
 return up('','All services').replace('class="up"','class="up ph"')+'<h1 tabindex="-1">'+full(S)+'</h1><p class="sub">'+(v?'Tap any dot to hear that note, or open a song to hear one voice at a time.':'Only the stream was recorded, so the voices cannot be heard one by one.')+'</p>'+until(S)+(R.length?'<div class="sg" role="group" aria-label="Show"><button data-tab="n" aria-pressed="'+(tb==='n')+'">Notes</button><button data-tab="s" aria-pressed="'+(tb==='s')+'">Songs</button></div>':'')+'<div class="cols'+(R.length?' two" data-tab="'+tb:'')+'">'
 +(R.length?'<section class="notes"><div class="hd"><h2>Every held note</h2></div>'+KEY()+compare(S,R)+R.map(([i,x])=>'<div class="pc"><div class="hd"><h3><a href="#person/'+i+'/'+S.id+'">'+E(NM(i))+'</a></h3><span><b>'+x.k+'</b> to check, of '+x.h+(x.u?', '+x.u+' unclear':'')+'</span></div>'+heardLine(i,S)+chart(S.songs.filter(g=>g.tracks.some(t=>t.who===i&&t.dots)),i)+'</div>').join('')+HOW+'</section>':'')
 +'<div class="cols songs" style="margin:0;align-content:start"><section><div class="hd"><h2>Songs</h2></div>'+S.songs.map(g=>songRow(g)).join('')+'</section>'
 +(S.reports&&S.reports.length?'<section><div class="hd"><h2>Reports</h2></div>'+S.reports.map(r=>'<a class="row" href="'+D.base+r.file+'"><span><b>'+E(r.title)+'</b><small>'+E(r.note)+'</small></span>'+GO+'</a>').join('')+'</section>':'')+'</div></div>'}
// a change since the service before, said only when it is too big for luck (fair.changes)
const than=(S,id)=>{const c=((S.fair||{people:{}}).people[id]||{}).than;return c?' Clearly '+(c==='more'?'more':'fewer')+' than the service before.':''};
// the range the true share lies in, the notes nobody can call, and who looked at them
const sure=(S,id,x)=>{const f=S.fair.people[id];return '<p class="sub">'+(x.h>=50&&f?'That is '+Math.round(f.k/f.n*100)+' percent. Luck alone could move it anywhere from '+Math.floor(f.lo)+' to '+Math.ceil(f.hi)+'. ':'')
 +(x.u?x.u+' more '+(x.u===1?'note was':'notes were')+' too unclear to call. ':'')+'A computer checked the notes and nobody has listened to them, so trust your ear.</p>'};
// pages from make_practice.py, if the leader made them
const practice=(own,id)=>{const P=own.flatMap(g=>g.tracks.filter(t=>t.who===id&&t.practice).map(t=>({g,t})));
 return P.length?'<section><div class="hd"><h2>Practice</h2></div><p class="soft" style="margin-bottom:12px">Line by line: hear yourself in tune, then sing it into your phone and see where it landed. What you sing stays on your phone.</p>'+P.map(p=>'<a class="row" href="'+p.t.practice+'"><span><b translate="no">'+E(p.g.title)+'</b></span>'+GO+'</a>').join('')+'</section>':''};
function person(id,S){const all=D.data.filter(s=>tot(s.songs,id));if(!all.length)return '<h1 tabindex="-1">'+E(NM(id))+'</h1><p class="sub">There are no recordings yet.</p>';
 S=all.includes(S)?S:all[0];const x=tot(S.songs,id),own=S.songs.filter(g=>g.tracks.some(t=>t.who===id)),N=notes(own).filter(n=>n.t.who===id),b=L?'person/'+id+'/':'';
 return (L?up('people','People'):'')+'<div class="hd" style="align-items:center;flex-wrap:wrap"><h1 tabindex="-1">'+E(NM(id))+'</h1>'+(L&&!D.here?'<button class="btn" data-copy="'+id+'">Copy '+E(NM(id))+'’s link</button>':'')+'</div><p class="sub">'+(L?E(NM(id))+' sees only this, on their own link.':'Your own recordings, from your own microphone. Anyone who has your link can open them, so keep it to yourself.')+'</p>'
 +'<div class="st" role="group" aria-label="Services">'+all.map(s=>{const y=tot(s.songs,id);return '<a href="#'+b+s.id+'" data-stay'+(s===S?' aria-current="true"':'')+'>'+(y.h?'<b>'+sh(s)+'</b><small>'+y.k+' to check</small>':'<b>'+sh(s)+'</b><small>'+pl(s.songs.filter(g=>g.tracks.some(t=>t.who===id)).length,'song')+'</small>')+'</a>'}).join('')+'</div>'
 +until(S)+heardAsk(id,S)+(L?'':'<div class="out">'+out1()+'</div>')+(x.h?'<p class="big2">'+(x.k?pl(x.k,'note')+' to check out of '+x.h+lean(x)+'.':'All '+x.h+' notes of half a second or longer were in tune.')+than(S,id)+'</p>'+sure(S,id,x):'')
 +written(NT.filter(n=>T[n.track].t.who===id&&T[n.track].S===S),true,L?'Your notes':'From your leader')+'<div class="cols">'+again(own,id)+(x.h?'<section><div class="hd"><h2>Every held note</h2></div>'+KEY()+chart(own.filter(g=>g.tracks.some(t=>t.who===id&&t.dots)),id)+'</section>':'')+(N.length?'<section><div class="hd"><h2>'+(N.length>3?'Start with these three':'Listen to these')+'</h2></div>'+clear(N,3).map(n=>noteRow(n,false,true,true)).join('')+'</section>':'')+'<section><div class="hd"><h2>Songs</h2></div>'+own.map(g=>songRow(g,id)).join('')+'</section>'+practice(own,id)+(x.h?HOW:'')+'</div>'}
function people(){const P=Object.keys(D.names).filter(i=>i!=='everyone'&&i!=='stream'),C=P.filter(i=>{const x=tot(D.data.flatMap(s=>s.songs),i);return x&&x.h}),Q=D.data.filter(s=>C.some(i=>{const x=tot(s.songs,i);return x&&x.h})),O=P.filter(i=>!C.includes(i)&&tot(D.data.flatMap(s=>s.songs),i));
 return '<h1 tabindex="-1">People</h1><p class="sub">Notes to check, out of all held notes. Small differences are usually luck.</p>'+(x=>{if(!x)return '';const y=Math.max(x,1/x),a=x>1?'Low':'High',b=x>1?'high':'low';return '<p class="fact">'+a+' notes are off '+(y<1.25?'a little more often than ':(y<1.75?'about one and a half times':y<2.5?'about twice':y<3.5?'about three times':'many times')+' as often as ')+b+' ones, over all services together.</p>'})(D.low)
 +D.data.flatMap(s=>C.filter(i=>than(s,i)).map(i=>'<p class="fact">'+E(NM(i))+', '+sh(s)+': '+than(s,i).slice(1).toLowerCase()+'</p>')).join('')+'<table><thead><tr><th>Name</th>'+Q.map(s=>'<th>'+sh(s)+'</th>').join('')+'</tr></thead><tbody>'+C.map(i=>'<tr><th><a href="#person/'+i+'">'+E(NM(i))+'</a></th>'+Q.map(s=>{const x=tot(s.songs,i);return '<td>'+(x&&x.h?'<a href="#person/'+i+'/'+s.id+'" aria-label="'+E(NM(i))+', '+md(s)+', '+x.k+' of '+x.h+' to check">'+x.k+'<small> of '+x.h+'</small></a>':'')+'</td>'}).join('')+'</tr>').join('')+'</tbody></table>'
 +'<div class="cols">'+wrongList()+(O.length?'<section><div class="hd"><h2>Recorded, but not counted</h2></div>'+O.map(i=>'<a class="row" href="#person/'+i+'"><span><b>'+E(NM(i))+'</b></span>'+GO+'</a>').join('')+'</section>':'')
 +'<section><div class="hd"><h2>Send people their links</h2></div><p class="soft" style="margin-bottom:12px">'+(D.here?'Put the site online first. The links to send are then here, on the online page.':'Each link opens only that person’s recordings, with no password. Anyone who has it can open it, so send it only to them.')+'</p>'+(D.here?[]:P).map(i=>'<div class="lk"><b>'+E(NM(i))+'</b><button class="btn" data-copy="'+i+'" aria-label="Copy the link for '+E(NM(i))+'">Copy link</button></div>').join('')+'</section></div>'}
let all=false;
function deck(){const{g,t}=view,k=t.marks?t.marks.length:null,d=bars(t.wave);
 return '<div class="hd"><h2>'+E(NM(t.who))+'</h2><small class="soft">'+(k===null?SB[t.who]||'':todo(k))+'</small></div>'+(g.tracks.some(x=>x.dots)&&(t.dots||t.who==='everyone')?chart([g],t.who==='everyone'?null:t.who,true):'')+'<div class="w"><svg viewBox="0 0 960 92" preserveAspectRatio="none" aria-hidden="true"><path class="a" d="'+d+'"/></svg><svg class="p" viewBox="0 0 960 92" preserveAspectRatio="none" aria-hidden="true"><path class="b" d="'+d+'"/></svg>'+(t.marks||[]).map(m=>'<i class="'+(m[1]>0?'s':'f')+'" style="left:'+(m[0]/t.sec*100).toFixed(2)+'%"></i>').join('')+'<input type="range" min="0" max="'+t.sec+'" step="0.1" value="0" aria-label="Place in the song"></div><div class="tm"><span id="t0">0:00</span><span>'+ck(t.sec)+'</span></div><div class="ct"><button data-j="-10" aria-label="Back 10 seconds">-10</button><button class="big" data-pp></button><button data-j="10" aria-label="Forward 10 seconds">+10</button></div>'+(D.write&&D.names[t.who]?'<button class="btn wb" data-wb>Write a note here</button>':'')}
function list(){const{g,t}=view,ev=!t.marks&&g.tracks.some(x=>x.marks),N=ev?(t.who==='everyone'?notes([g]):[]):notes([g]).filter(n=>n.t===t);if(!N.length)return t.marks?'<h2>All in tune</h2>'+HOW:'';
 const c=all||N.length<=8?N:clear(N,8);return '<div class="hd"><h2>Notes to check</h2><small class="soft">'+(c.length<N.length?'The 8 clearest':'Tap to hear')+'</small></div>'+[...c].sort((a,b)=>a.m[0]-b.m[0]).map(n=>noteRow(n,ev)).join('')+(c.length<N.length?'<button class="more" data-all>Show all '+N.length+'</button>':'')+HOW}
function song(back){const{S,g,t}=view,sibs=S.songs.filter(x=>x.tracks.length),i=sibs.indexOf(g),sib=(x,w)=>{if(!x)return '';const y=x.tracks.find(q=>q.who===t.who)||x.tracks[0];return '<a href="#'+x.id+'/'+y.who+'" data-t="'+E(y.id)+'"><small>'+w+'</small><b translate="no">'+E(x.title)+'</b></a>'};
 return up(back[0],back[1])+'<h1 tabindex="-1" translate="no">'+E(g.title)+'</h1><p class="sub">'+md(S)+', '+E(g.clock)+'</p><section class="player" aria-label="Player">'+deck()+'</section><div id="ln">'+mine1()+'</div>'+(L?'':'<div class="out">'+out1()+'</div>')+'<div class="cols'+(g.tracks.length>1?' two':'')+'">'
 +(g.tracks.length>1?'<section><div class="hd" style="margin:0"><h2>Who do you want to hear?</h2></div><div class="vs">'+g.tracks.map(x=>'<button class="vo" data-v="'+E(x.id)+'" aria-pressed="'+(x===t)+'"><b>'+E(NM(x.who))+'</b><small>'+(x.marks?todo(x.marks.length):SB[x.who]||'Listen only')+'</small></button>').join('')+'</div></section>':'')
 +'<section id="nl">'+list()+'</section><div id="tn" style="display:contents">'+thenNow()+sang(g,t)+'</div></div><div class="pn">'+sib(sibs[i-1],'Song before')+sib(sibs[i+1],'Next song')+'</div>'}
const redo=()=>{cn=0;$('.player').innerHTML=deck();$('#nl').innerHTML=list();$('#ln').innerHTML=mine1();$('#tn').innerHTML=thenNow()+sang(view.g,view.t);$$('.vo').forEach(b=>b.setAttribute('aria-pressed',b.dataset.v===view.t.id));paint()};
function pick(o,at){all=false;view=o;history.replaceState(null,'','#'+o.g.id+'/'+o.t.who);here=location.hash;play(o,at);redo()}
// moving around
let here=null,from='',moved=false,next=null;const pos={};history.scrollRestoration='manual';
const mark=at=>{const c=$('.player .ch'),p=c&&CH[c.dataset.c].find(q=>!q.note&&q.t===view.t&&q.m[0]===at);if(p){c._p=p;c._k=true;tipOf(c).innerHTML=at2(p)}};
const hit=(c,p)=>{c._p=p;c._k=true;const o=T[p.t.id],at=Math.max(0,p.m[0]-(p.note?2:1.2));if(view&&c.closest('.player')&&view.t!==p.t){pick(o,at);const n=$('.player .ch');if(n){n._k=true;n._p=CH[n.dataset.c].find(q=>p.note?q.note===p.note:q.m===p.m);tipOf(n).innerHTML=at2(n._p||p)}}else{tipOf(c).innerHTML=at2(p);play(o,at)}};
addEventListener('scroll',()=>{if(here!==null)pos[here]=scrollY},{passive:true});
function draw(){
 const q=location.hash.slice(1).split('/'),S=D.data.find(s=>s.id===q[0]),app=$('.app');let g=S&&q[1]&&S.songs.find(x=>x.id===q[0]+'/'+q[1]),h,side='',tab='s',title,home=false;
 const first=here===null,stay=moved==='stay';here=null;view=null;all=false;CH={};cn=0;IO.disconnect();
 if(g){const who=q[2]||(cur&&cur.g===g?cur.t.who:''),t=g.tracks.find(t=>t.who===who)||g.tracks[0];view={S,g,t};
  const f=from.split('/'),p=L&&f[0]==='person'&&f[2]===S.id;h=song(p?[from,NM(f[1])]:[S.id,L?when(S).md:'All my songs']);tab=p?'p':'s';title=g.title;
  side='<h2>'+md(S)+'</h2>'+S.songs.map(x=>{const y=x.tracks.find(z=>z.who===t.who)||x.tracks[0];return '<a class="li" data-t="'+E(y.id)+'" href="#'+x.id+'/'+y.who+'"'+(x===g?' aria-current="page"':'')+'><b translate="no">'+E(x.title)+'</b></a>'}).join('');view=T[t.id]}
 else if(!L){h=person(D.me,S);title=NM(D.me);from=q[0]}
 else if(q[0]==='people'){h=people();tab='p';title='People';from='people'}
 else if(q[0]==='person'&&D.names[q[1]]){const s=D.data.find(s=>s.id===q[2])||D.data.find(s=>tot(s.songs,q[1]));h=person(q[1],s);tab='p';title=NM(q[1]);from='person/'+q[1]+'/'+(s?s.id:'')}
 else{const s=S||D.data[0];home=!S;h=service(s);side='<h2 hidden></h2>'+dates(home&&innerWidth<821?'':s.id);title=S?when(s).md:'Services';from=s.id}
 app.className='app'+(side?'':' one')+(home?' home':'');app.innerHTML=(side?'<aside>'+side+'</aside>':'')+'<main>'+h+foot+'</main>';
 if(home)$('aside').insertAdjacentHTML('beforeend',foot);
 $$('nav a').forEach(a=>{const on=a.dataset.k===tab;on?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current')});
 document.title=title+' | '+D.title;const y=scrollY;here=location.hash;scrollTo(0,stay?y:moved||first?0:pos[here]||0);moved=false;
 if(!first&&!stay){const e=$('main h1');if(e)e.focus({preventScroll:true})}
 seen=true;const P=$('.player');if(P){IO.observe(P);if(next!==null)mark(next)}next=null;paint()}
addEventListener('hashchange',draw);
document.addEventListener('submit',e=>{if(e.target.id!=='pa')return;e.preventDefault();const f=e.target;post({do:'answers',text:$('textarea',f).value}).then(b=>{if(!b.left.length)return location.reload();
 const g=$('#pa');$('textarea',g).value=b.left.map(x=>x[0]).join('\n');$('.err',g).textContent='The other answers are saved. Load this page again to see them. '+[...new Set(b.left.map(x=>'Not understood: '+x[1]+'.'))].join(' ')},q=>{$('.err',f).textContent=q.message})});
document.addEventListener('mousemove',e=>{const c=e.target.closest&&e.target.closest('.ch');if(!c){$$('.ch').forEach(x=>x._k=false);return}if(c._k)return;const{b}=near(c,e);if(b&&c._h!==b){c._h=b;tipOf(c).innerHTML=at2(b)}});
document.addEventListener('click',e=>{const c=e.target.closest('.ch');if(c){const{b,f}=near(c,e);if(b)hit(c,b);else if(view&&c.closest('.player'))play(T[view.t.id],f*view.g.dur);return}
 const a=e.target.closest('a,button');if(!a)return;const d=a.dataset;
 if(a.tagName==='A'){if(e.metaKey||e.ctrlKey||e.shiftKey||!(a.getAttribute('href')||'').startsWith('#'))return;moved=d.stay===undefined?true:'stay';
  const id=d.t||d.n;if(id){const o=T[id],at=d.at!=null?Math.max(0,d.at-1.5):undefined;if(cur&&cur.t===o.t&&at===undefined&&!A.paused);else play(o,at)}
  next=d.n?+d.at:null;if(a.getAttribute('href')===(location.hash||'#')){e.preventDefault();moved=false;scrollTo(0,0)}return}
 if(d.pp!==undefined){const o=view&&a.closest('.player')?T[view.t.id]:cur;if(!o)return;if(cur===o&&!A.paused)A.pause();else play(o)}
 else if(d.j)jump(+d.j);
 else if(d.tab){tb=d.tab;$$('.sg button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.tab===tb));$('.cols.two').dataset.tab=tb}
 else if(d.v)pick(T[d.v],cur&&cur.g===view.g?want??A.currentTime:0);
 else if(d.n){const o=T[d.n],at=Math.max(0,d.at-1.5);o.t===view.t?play(o,at):pick(o,at);mark(+d.at)}
 else if(d.wt)write(a.closest('.tip'),d.wt,+d.at);
 else if(d.wb!==undefined)write(a,view.t.id,Math.round((cur&&cur.t===view.t?want??A.currentTime:0)*10)/10);
 else if(d.ln){const o=T[d.ln],at=Math.max(0,d.at-2);view&&view.g===o.g&&view.t!==o.t?pick(o,at):play(o,at)}
 else if(d.hc){ch9=d.hc;moved='stay';draw()}
 else if(d.hv){SAID.heard[d.hs]=d.hv;ch9=null;keep1();moved='stay';draw()}
 else if(d.wm){const i=SAID.wrong.findIndex(w=>w[0]===bare(d.wm)&&w[1]===+d.at);i<0?SAID.wrong.push([bare(d.wm),+d.at]):SAID.wrong.splice(i,1);keep1();a.outerHTML=i<0?' <span class="soft">Noted. Send it to your leader below.</span>':''}
 else if(d.out!==undefined)sendOut();
 else if(d.ws){a.disabled=true;post({do:'settle',id:d.ws,keep:!!d.keep}).then(()=>location.reload(),q=>{a.disabled=false;a.textContent=q.message})}
 else if(d.tn)duo(d.tn);
 else if(d.del){if(!a.dataset.sure){a.dataset.sure=1;a.textContent='Tap again to delete';return}a.disabled=true;post({do:'delete',id:d.del}).catch(q=>{a.disabled=false;a.textContent=q.message})}
 else if(d.clip){const o=T[a.parentNode.dataset.g];cur=null;play({S:o.S,g:o.g,t:{who:o.t.who,file:d.clip,clip:true}},0)}
 else if(d.all!==undefined){all=true;$('#nl').innerHTML=list();const n=$('#nl .nt');if(n)n.focus({preventScroll:true});paint()}
 else if(d.copy){const u=D.links[d.copy],t=a.textContent;(navigator.clipboard?navigator.clipboard.writeText(u):Promise.reject()).then(()=>{a.textContent='Copied';setTimeout(()=>a.textContent=t,1800)},()=>prompt('Copy this link',u))}});
document.addEventListener('input',e=>{if(!e.target.closest('.w'))return;const v=+e.target.value,o=T[view.t.id];if(cur===o){if(want!==null)want=v;else A.currentTime=v;paint()}else play(o,v)});
document.addEventListener('keydown',e=>{if(e.key===' '&&cur&&!e.target.closest('a,button,input,textarea,summary')){e.preventDefault();A.paused?A.play():A.pause()}});
draw();
}
