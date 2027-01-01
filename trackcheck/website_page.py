"""What the site looks like: site.css and site.js, put into every page. Each page is one file that holds its own data; the sounds are
files beside it."""

import json
import math
from html import escape
from pathlib import Path

PRIVATE = '<meta name="robots" content="noindex, nofollow"><meta name="referrer" content="no-referrer">'
CSS, JS = ((Path(__file__).parent / f).read_text(encoding="utf-8") for f in ("site.css", "site.js"))

# the password page: the key is made from the password and kept on this device, never sent anywhere
UNLOCK = """
const L=JSON.parse($('#l').textContent),un=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0)),SAVE='key '+location.pathname;
const keep={get:()=>{try{return localStorage.getItem(SAVE)}catch(e){return null}},set:v=>{try{v?localStorage.setItem(SAVE,v):localStorage.removeItem(SAVE)}catch(e){}}};
async function open_(raw){const k=await crypto.subtle.importKey('raw',raw,'AES-GCM',false,['decrypt']);
 const t=await crypto.subtle.decrypt({name:'AES-GCM',iv:un(L.iv)},k,un(L.text));
 const D=JSON.parse(new TextDecoder().decode(t));$('#door').hidden=true;$('#in').hidden=false;show(D);
 document.addEventListener('click',e=>{if(e.target.closest('#out')){keep.set(null);location.href=location.pathname}})}
if(!globalThis.crypto||!crypto.subtle)$('#err').textContent='This page needs an address that starts with https.';
else{const k=keep.get();if(k)open_(un(k)).catch(()=>keep.set(null));
$('form').onsubmit=async e=>{e.preventDefault();const b=$('form button');b.disabled=true;b.textContent='Opening';$('#err').textContent='';
 try{const p=await crypto.subtle.importKey('raw',new TextEncoder().encode($('#pw').value.trim()),'PBKDF2',false,['deriveBits']);
  const raw=new Uint8Array(await crypto.subtle.deriveBits({name:'PBKDF2',hash:'SHA-256',salt:un(L.salt),iterations:L.rounds},p,256));
  await open_(raw);keep.set(btoa(String.fromCharCode(...raw)))}
 catch(x){$('#err').textContent='That password is not right. Try again.'}
 b.disabled=false;b.textContent='Open'}}
"""

def russian():
    """the script for the head of a page that lets people read it in Russian"""
    here = Path(__file__).parent
    js = (here / "russian.js").read_text(encoding="utf-8")
    return "<script>" + js.replace("LIST.trim()", json.dumps((here / "russian.txt").read_text(encoding="utf-8").strip(), ensure_ascii=False).replace("<", "\\u003c"), 1) + "</script>"


SHOW = "show(JSON.parse($('#d').textContent));"


def _json(d):
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _page(title, body, data, run, more):
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">{PRIVATE}<title>{escape(title)}</title>'
        f'<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><style>{CSS}</style>{more}</head>{body}'
        f"{data}<script>{JS}{run}</script></body></html>"
    )


def _inside(title, lead):
    nav = '<nav aria-label="Main"><a href="#" data-k="s">Services</a><a href="#people" data-k="p">People</a></nav>' if lead else ""
    return (
        f'<header><div><a class="brand" href="#">{escape(title)}</a>{nav}</div></header><div class="app"></div><div id="bar" hidden><div>'
        '<button id="pp" data-pp aria-label="Play"></button><a id="now" href="#"><b></b><span></span></a><span id="bt"></span></div></div>'
    )


def open_page(d, more=""):
    """one person's page, or the leader's page on their own computer. more: what else goes into the head, such as russian()"""
    data = f'<script type="application/json" id="d">{_json(d)}</script>'
    return _page(d["title"], f'<body class="{"lead" if d["lead"] else ""}">{_inside(d["title"], d["lead"])}', data, SHOW, more)


def _wave():
    h = [6 + 34 * abs(math.sin(i * 0.9) * math.sin(i * 0.31) + 0.35 * math.sin(i * 2.3)) for i in range(58)]
    bars = "".join(f"M{i * 8} {45 - v:.0f}h4v{2 * v:.0f}h-4z" for i, v in enumerate(h))
    return f'<svg viewBox="0 0 460 90" preserveAspectRatio="none" aria-hidden="true"><path d="{bars}"/></svg>'


def locked(title, box, more=""):
    body = f"""<body class="lead"><main class="gate" id="door">{_wave()}<h1>{escape(title)}</h1><form><label for="pw">Leader's password</label>
<input id="pw" type="password" autocomplete="current-password" required><p class="err" id="err" role="alert"></p><button>Open</button></form>
<p class="soft">Singing or playing? Open the link you were sent. It shows your own recordings.</p></main>
<div id="in" hidden>{_inside(title, True)}</div>"""
    return _page(title, body, f'<script type="application/json" id="l">{_json(box)}</script>', UNLOCK, more)
