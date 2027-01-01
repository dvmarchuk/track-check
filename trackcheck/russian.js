// The pages in Russian. This runs in the head of a page, reads what the page writes in English and puts the Russian in its place, so nothing
// else has to know about it. The sentences are in russian.txt. A text that isn't there stays in English, and ruMissing in the
// browser's console names it.
//
// In russian.txt, English = Russian, one sentence on a line. What changes from page to page is written like this:
//   # a number    @t a time, 1:07    @c a clock, 10:05 AM    @d a date, December 20    @w a day of the week    @n names    * anything
//   {0} {1}  pieces of the page inside the sentence (a bold number, a button), which may change places
// and in the Russian: $1 $2 ... in the order they stand in the English, [$1|нота|ноты|нот] for 1, 2 and 5 of something.
// Keep the words around a * special: "Open *" would also change a song called "Open the Gates". The title of a song is never changed:
// what holds one is marked translate="no".
// Names are never bent ("у Анны"), because they are written as the group writes them. A word for "they" is left out, so it fits everyone.
(()=>{let now;try{now=localStorage.getItem('language')}catch(e){}now=now||(/^ru/i.test(navigator.language||'')?'ru':'en');
const R=document.documentElement,css='.lg{font:600 15px/1.2 inherit;font-family:inherit;color:var(--soft);background:none;border:0;border-radius:0;padding:12px 0;margin:0 0 0 auto;min-height:44px;cursor:pointer;text-decoration:underline;text-underline-offset:4px}.lg.top{position:absolute;top:8px;right:max(20px,env(safe-area-inset-right))}';
const ready=()=>{const s=document.createElement('style');s.textContent=css;document.head.append(s);const add=(to,top)=>{const b=document.createElement('button');b.type='button';b.className='lg';b.lang=now==='ru'?'en':'ru';b.textContent=now==='ru'?'English':'Русский';
 if(top)b.classList.add('top');to[top?'prepend':'append'](b);
 b.onclick=()=>{try{localStorage.setItem('language',now==='ru'?'en':'ru')}catch(e){}location.reload()}};
 const h=document.querySelector('header>div'),d=document.querySelector('#door');if(h)add(h);if(d||!h)add(d||document.body,true)};
document.readyState==='loading'?document.addEventListener('DOMContentLoaded',ready):ready();
if(now!=='ru')return;R.lang='ru';
const M='January February March April May June July August September October November December'.split(' '),MR='января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split(' '),MS='янв фев мар апр мая июн июл авг сен окт ноя дек'.split(' ');
const W={Sunday:'Воскресенье',Monday:'Понедельник',Tuesday:'Вторник',Wednesday:'Среда',Thursday:'Четверг',Friday:'Пятница',Saturday:'Суббота'};
const PL={bass:'бас',drums:'барабаны',piano:'пианино',keyboard:'клавиши',keyboards:'клавиши',keys:'клавиши',violin:'скрипка',guitar:'гитара','acoustic guitar':'акустическая гитара','electric guitar':'электрогитара',cello:'виолончель',flute:'флейта',saxophone:'саксофон',trumpet:'труба',voice:'голос','group leader':'руководитель'};
const up=s=>s.replace(/^./,x=>x.toUpperCase()),pw=s=>{const a=s.toLowerCase().split(/ and |, | & /).map(x=>PL[x]);return a.every(Boolean)?a.join(' и '):null};
const MO='(?:'+M.join('|')+'|'+M.map(m=>m.slice(0,3)).join('|')+')',date=s=>s.replace(new RegExp('\\b('+MO+') (\\d{1,2})\\b','g'),(z,m,d)=>{const i=M.findIndex(x=>x.startsWith(m.slice(0,3)));return d+' '+(m.length>3||m==='May'?MR:MS)[i]});
const clock=s=>{const m=s.match(/^(\d+)(:\d+) ?([AP]M)$/i);return m?(+m[1]%12+(/P/i.test(m[3])?12:0))+m[2]:s},names=s=>s==='Everyone'?'Все вместе':s==='The stream'?'Трансляция':PL[s.toLowerCase()]?up(PL[s.toLowerCase()]):s.replace(/ and /g,' и '),num=s=>s.replace('.',',');
const count=(n,a)=>{const q=Math.abs(+n)%100,d=q%10;return n+' '+(q>10&&q<20?a[2]:d===1?a[0]:d>1&&d<5?a[1]:a[2])};
const SAY={flat:'низко',sharp:'высоко','a little flat':'немного низко','a little sharp':'немного высоко','very flat':'очень низко','very sharp':'очень высоко','in tune':'чисто','too unclear to call':'неясно'},SP='((?:a little |very )?(?:flat|sharp)|in tune|too unclear to call)';
const TY={'#':['(\\d+(?:\\.\\d+)?)',num],'@t':['(\\d+:\\d\\d(?::\\d\\d)?)',x=>x],'@c':['(\\d+:\\d\\d(?: ?[AP]M)?)',clock],'@d':['('+MO+' \\d{1,2})',date],'@w':['('+Object.keys(W).join('|')+')',x=>W[x]],'@n':['((?:(?!\\. ).)+?)',names],'*':['(.+)',x=>x]};
const same=new Map(),rules=[];
LIST.trim().split('\n').forEach(l=>{const i=l.indexOf(' = '),a=l.slice(0,i),b=l.slice(i+3);if(!/[#*]|@[tcdwn]/.test(a))return same.set(a,b);
 const ty=[],q=a.replace(/[.?+^$()|[\]\\{}]/g,'\\$&').replace(/#|\*|@[tcdwn]/g,t=>{ty.push(TY[t][1]);return TY[t][0]});
 rules.push([new RegExp('^'+q+'$'),m=>b.replace(/\[\$(\d)\|(.*?)\]/g,(z,k,f)=>count(m[+k],f.split('|'))).replace(/\$(\d)/g,(z,k)=>ty[k-1](m[+k]))])});
// what the page puts together from many small pieces
const on=w=>w?' на слове «'+w+'»':'',cents=(n,s)=>count(n,['цент','цента','центов'])+(s?s===' flat'?' ниже':' выше':''),N='([A-G][#♯b♭]?)';
const FAR={'about a quarter step':'примерно на четверть тона','more than a quarter step':'больше чем на четверть тона','about a half step':'примерно на полтона','more than a half step':'больше чем на полтона','a half step':'на полтона','a whole step':'на целый тон'};
const HI=x=>x==='high'?' выше':' ниже',TI={'twice':'оба раза','three times':'все три раза','four times':'все четыре раза'},NTH='first second third fourth fifth sixth seventh eighth ninth tenth'.split(' '),nth=x=>{const i=NTH.indexOf(x);return i<0?x.replace('number ',''):i+1};
const add=(r,f)=>rules.push([new RegExp('^'+r+'$'),f]);
add(SP,m=>SAY[m[1]]);add('(A little flat|A little sharp|Very flat|Very sharp)',m=>up(SAY[m[1].toLowerCase()]));add('on “(.*)”',m=>on(m[1]).trim());add('on “(.*)”(\\{0\\})',m=>on(m[1]).trim()+m[2]);
add(N+', (\\d+) cents',m=>m[1]+', '+cents(m[2]));add('(?:(.+), )?'+N+', '+SP+'(?: on “(.*)”)?',m=>(m[1]?names(m[1])+', ':'')+m[2]+', '+SAY[m[3]]+on(m[4]));
add('(\\{0\\}), (?:(\\d+) cents( flat| sharp)?, )?([\\d.]+) seconds\\. (.*)',m=>m[1]+', '+(m[2]?cents(m[2],m[3])+', ':'')+num(m[4])+' с. '+m[5]);
add('Your note(?: for (.+))?: “([^]*)”',m=>'Ваша заметка'+(m[1]?', '+m[1]:'')+': «'+m[2]+'»');add('From your leader: “([^]*)”',m=>'От руководителя: «'+m[1]+'»');
add('(.*?)at (\\d+:\\d\\d)(?:\\. (.+) worked on it)?',m=>date(m[1])+m[2]+(m[3]?'. Отработано':''));
add('In (.+), this '+N+' leaned (flat|sharp) all ([a-z0-9 ]+)\\.',m=>'«'+m[1]+'»: нота '+m[2]+' '+(TI[m[4]]||'каждый раз')+' уходила '+(m[3]==='flat'?'вниз':'вверх')+'.');
add('(.+): '+N+'\\. (.+): '+N,m=>names(m[1])+': '+m[2]+'. '+names(m[3])+': '+m[4]);add(N+', the others '+N,m=>m[1]+', у других '+m[2]);
add('(.+) \\| (.+)',m=>{const h=document.querySelector('h1[translate=no]');return(h&&h.textContent===m[1]?m[1]:words(m[1])||m[1])+' | '+(words(m[2])||m[2])});add('([A-Za-z ,&]+)',m=>{const p=pw(m[1]);return p&&(/^[A-Z]/.test(m[1])?up(p):p)});
add('([A-Za-z ]+), (?:(\\d+) to check|all in tune)',m=>{const p=pw(m[1]);return p&&up(p)+', '+(m[2]?'проверить: '+m[2]:'всё чисто')});add('(.+), ([a-z ,&]+)',m=>{const p=pw(m[2]);return p&&m[1]+', '+p});
add('(.+), (@d|'+MO+' \\d{1,2})',m=>(m[1].includes(' and ')?m[1]:names(m[1]))+', '+date(m[2]));add(MO+' \\d{1,2}',m=>date(m[0]));
add('That was the right tune, but it started (.+) too (high|low)\\.',m=>'Мелодия верная, но начало '+(FAR[m[1]]||'на '+count(parseInt(m[1]),['полутон','полутона','полутонов']))+HI(m[2])+'.');
add('The tune was right, but all of it was (.+) (high|low)\\.',m=>'Мелодия верная, но вся она '+FAR[m[1]]+HI(m[2])+'.');
add('On (?:“(.+)”|the (.+) note) you were (.+) (high|low)\\.',m=>(m[1]?'На слове «'+m[1]+'»':'Нота '+nth(m[2]))+(m[1]?' было ':': ')+FAR[m[3]]+HI(m[4])+'.');
add('Your tries: (.*)',m=>'Ваши попытки: '+m[1].replace(/ of /g,' из '));
const known=new Map(),missing=window.ruMissing=new Set();
const one=s=>{if(same.has(s))return same.get(s);for(const[r,f]of rules){const m=r.exec(s);if(m){const x=f(m);if(x)return x}}return null};
function words(s){if(known.has(s))return known.get(s);let r=one(s);if(r===null){const a=s.split(/(?<=[.?!]) (?=[A-ZА-ЯЁ“{\d])/);if(a.length>1){const b=a.map(one);if(b.some(x=>x!==null))r=b.map((x,i)=>x===null?a[i]:x).join(' ')}}
 if(known.size>4000)known.clear();known.set(s,r);return r}
const SKIP='script,style,svg,textarea,.ln p,.lg,[translate=no]',A=['aria-label','placeholder','title','aria-valuetext'],put=s=>{const m=/^(\s*)([^]*?)(\s*)$/.exec(s),r=m[2]&&/[A-Za-z]/.test(m[2])?words(m[2]):null;if(r===null&&/[a-z]{2}/.test(s)&&!/[А-Яа-я]/.test(s))missing.add(m[2]);return r===null?null:m[1]+r+m[3]};
function look(e){if(e.nodeType!==1||e.matches(SKIP))return;
 for(const a of A){const v=e.getAttribute(a),r=v&&put(v);if(r&&r!==v)e.setAttribute(a,r)}
 const k=[...e.childNodes],t=k.filter(n=>n.nodeType===3&&/[A-Za-z]/.test(n.data));if(!t.length)return;
 const el=k.filter(n=>n.nodeType===1);if(el.length){let i=0;const s=k.map(n=>n.nodeType===1?'{'+i+++'}':n.nodeType===3?n.data:'').join(''),m=/^(\s*)([^]*?)(\s*)$/.exec(s),r=words(m[2]);
  if(r!==null){const p=(m[1]+r+m[3]).split(/\{(\d+)\}/);if(p.filter((x,i)=>i%2).length===el.length){k.forEach(n=>n.nodeType===3&&n.remove());p.forEach((x,i)=>i%2?e.append(el[x]):x&&e.append(x));return}}}
 t.forEach(n=>{const r=put(n.data);if(r!==null&&r!==n.data)n.data=r})}
const walk=e=>{if(e.nodeType!==1||e.closest(SKIP))return;look(e);e.querySelectorAll('*').forEach(x=>x.closest(SKIP)||look(x))};
const eye=new MutationObserver(l=>{const s=new Set();for(const m of l){if(m.type==='childList'){m.addedNodes.forEach(n=>n.nodeType===1?walk(n):0);s.add(m.target)}else s.add(m.type==='characterData'?m.target.parentNode:m.target)}
 s.forEach(e=>e&&e.nodeType===1&&!e.closest(SKIP)&&look(e));eye.takeRecords()});
eye.observe(R,{childList:true,characterData:true,subtree:true,attributes:true,attributeFilter:A});walk(R);
const ask=window.prompt;window.prompt=(m,x)=>ask.call(window,words(m)||m,x)})();
