"""Local web page for the radar: Radar, Rush, Packet, Questions, Lanes, Report.
Listens on 127.0.0.1 only."""
import datetime as dt
import html
import json
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import db, facts, packet, pipeline, profile, settings, setup, sources

LOCK = threading.Lock()
STATE = {"running": False, "log": [], "jobs": {}}
e = html.escape

CSS = """
:root{color-scheme:light dark;--field:#8c8a84;--shade:rgba(0,0,0,.12);--w:948px;--bg:#f7f6f3;--card:#fff;--ink:#1b1b1a;--mute:#6b6a66;--line:#e3e1dc;--acc:#2f5bd3;--on-acc:#fff;--good:#1f7a4d;--warn:#a35a00;--bad:#b3261e;--chip:#eeede9}
@media (prefers-color-scheme:dark){:root{--field:#77756f;--shade:rgba(0,0,0,.6);--bg:#161615;--card:#201f1e;--ink:#ecebe8;--mute:#a19f9a;--line:#33322f;--acc:#7c9cff;--on-acc:#10131f;--good:#5cc28f;--warn:#e0a050;--bad:#ff8a80;--chip:#2b2a28}}
a{color:var(--acc)}section[id],[id=job]{scroll-margin-top:72px}summary{cursor:pointer}details>summary{margin-bottom:8px}
.card>h2:first-child,section.card>h2{margin-top:0}input[type=file]{max-width:100%}pre,dd,td,.t{overflow-wrap:anywhere}
.tw{overflow-x:auto}.tw td button{white-space:nowrap}.flash{border-color:var(--good)}.flash button{margin-left:8px}
a.btn{display:inline-block;background:var(--chip);border:1px solid var(--line);border-radius:8px;padding:6px 12px;color:var(--ink);text-decoration:none}
a.btn.p{background:var(--acc);border-color:var(--acc);color:var(--on-acc)}button.chip{border:1px solid var(--line);color:var(--ink);cursor:copy}
button.chip::after{content:" ⧉";color:var(--mute)}.t:hover{text-decoration:underline}button.d{color:var(--bad);border-color:var(--bad)}
.pill{display:inline-block;padding:6px 12px;border-radius:8px;background:var(--chip);color:var(--ink);text-decoration:none;font-size:14px}
.chip.st{background:none;border:1px solid var(--line)}.chip.new{background:var(--acc);color:var(--on-acc)}
[hidden]{display:none!important}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,system-ui,'Segoe UI',sans-serif}
nav{padding:10px 16px;border-bottom:1px solid var(--line);background:var(--card);position:sticky;top:0;z-index:5}
nav .in{max-width:var(--w);margin:0 auto;display:flex;gap:4px;align-items:center;flex-wrap:wrap}
a:has(>button){text-decoration:none}.card .card{border:0;border-top:1px solid var(--line);border-radius:0;padding:14px 0 0;margin:14px 0 0;background:none}
code{overflow-wrap:anywhere}
.job .track{height:6px;background:var(--chip);border-radius:3px;margin:10px 0 6px;overflow:hidden}.job .track div{height:6px;background:var(--acc);transition:width 1s linear}
.job ol{list-style:none;padding:0;margin:6px 0 0}.job li{padding:2px 0;color:var(--mute)}.job li.now{color:var(--ink);font-weight:600}.job li.done{color:var(--good)}
nav b{margin-right:12px}nav a{color:var(--mute);text-decoration:none;padding:6px 10px;border-radius:8px}nav a.on,nav a:hover{color:var(--ink);background:var(--chip)}
nav .sp{flex:1}main{max-width:calc(var(--w) + 32px);margin:0 auto;padding:20px 16px 60px}h1{font-size:22px;margin:4px 0 16px}h2{font-size:16px;margin:24px 0 8px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:0 0 12px}
.row{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap}.t{font-weight:600;font-size:16px;color:var(--ink);text-decoration:none}.m{color:var(--mute);font-size:13px}
.fit{margin-left:auto;font-weight:700;font-variant-numeric:tabular-nums}.chip{display:inline-block;background:var(--chip);border-radius:99px;padding:1px 9px;font-size:12px;color:var(--mute)}
dl{display:grid;grid-template-columns:110px 1fr;gap:4px 12px;margin:10px 0 0}dt{color:var(--mute);font-size:13px}dd{margin:0}
button,select,input,textarea{font:inherit;color:inherit}button{background:var(--chip);border:1px solid var(--line);border-radius:8px;padding:6px 12px;cursor:pointer}
button.p{background:var(--acc);border-color:var(--acc);color:var(--on-acc)}button:disabled{opacity:.5;cursor:not-allowed}.acts{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap;align-items:center}
select,input,textarea{background:var(--bg);border:1px solid var(--field);border-radius:8px;padding:6px 8px}select{max-width:100%}textarea{width:100%;min-height:60px;field-sizing:content;max-height:40vh}:focus-visible{outline:2px solid var(--acc);outline-offset:2px}h3{font-size:14px;font-weight:600;margin:18px 0 6px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}th{color:var(--mute);font-weight:500;vertical-align:bottom}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;overflow-wrap:normal}td.nw,th.nw{white-space:nowrap;overflow-wrap:normal}.pill.on{background:var(--acc);color:var(--on-acc)}.bar{height:8px;background:var(--acc);border-radius:4px}.empty{color:var(--mute);padding:30px 0;text-align:center}
.note{display:flex;gap:10px;align-items:baseline;background:var(--card);border:1px solid var(--line);border-left:3px solid var(--acc);border-radius:8px;padding:10px 14px;margin:0 0 12px}.note.good{border-left-color:var(--good)}.note.warn{border-left-color:var(--warn)}.note.bad{border-left-color:var(--bad)}.note>span{flex:1}.note button.x{padding:0 8px;line-height:1.4}.note.float{position:fixed;top:max(64px,env(safe-area-inset-top));left:50%;transform:translateX(-50%);z-index:9;width:max-content;max-width:min(640px,92vw);box-shadow:0 8px 24px var(--shade)}.flag{border-left:3px solid var(--bad);padding-left:10px}.gap{border-left:3px solid var(--warn);padding-left:10px}.ok{border-left:3px solid var(--good);padding-left:10px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}.stat b{display:block;font-size:22px}pre{white-space:pre-wrap;font-size:13px;color:var(--mute)}
.ph{margin:0 0 14px}.ph .row{flex-wrap:nowrap;align-items:baseline}.ph h1{margin:4px 0 0;min-width:0}.ph p{margin:4px 0 0}.fit{white-space:nowrap}.step h2{display:flex;gap:10px;align-items:center;margin:0 0 10px;scroll-margin-top:72px}.step .n{display:inline-grid;place-items:center;flex:none;width:24px;height:24px;border-radius:99px;background:var(--chip);color:var(--ink);font-size:13px;font-weight:600}.step.now .n{background:var(--acc);color:var(--on-acc)}.step.done .n{background:none;border:1px solid var(--good);color:var(--good)}.step.later>h2{color:var(--mute)}.gaps{margin:0;padding-left:18px}details.card>pre{font:inherit;font-size:14px;color:var(--ink);max-width:72ch}
.rush .sub{margin-top:16px}.rush details{margin-top:12px}.rush h3{margin:0 0 6px}.rush .docs>div{display:grid;grid-template-columns:110px 1fr auto;gap:2px 12px;align-items:baseline;padding:6px 0;border-bottom:1px solid var(--line)}.rush .answers>div{display:grid;grid-template-columns:1fr auto;gap:2px 12px;align-items:start;margin:10px 0}.rush .answers button{margin:0}
textarea.letter{min-height:260px;max-width:72ch;display:block;margin-top:6px}.rush label.m{display:block}.rush .acts label.m{display:inline}
.rush-bar{position:sticky;bottom:0;z-index:3;display:flex;flex-wrap:wrap;gap:8px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 16px;margin-top:12px;bottom:8px;box-shadow:0 -8px 24px var(--shade)}
.rush-bar .sp{flex:1}kbd{font:11px ui-monospace,Menlo,monospace;color:inherit;margin-left:8px;border:1px solid currentColor;border-bottom-width:2px;border-radius:4px;padding:0 4px;opacity:.75}
html:has(.rush-bar){scroll-padding-bottom:84px}
@media (max-width:900px){nav{position:static}nav .in{flex-wrap:wrap}nav .tabs{order:3;flex:0 0 100%;display:flex;overflow-x:auto;margin-top:6px}nav a,nav b,nav span{white-space:nowrap}.bar-sticky{top:0!important}}
@media (max-width:900px){.note.float{top:auto;bottom:96px}}@media (max-width:520px){dl{grid-template-columns:1fr}dt{margin-top:6px}.rush-bar .say,.rush-bar>.m:first-child,kbd{display:none}input,select,textarea{font-size:16px}.rush .docs>div{grid-template-columns:1fr auto}.rush .docs>div .m{grid-column:1/-1}.stats{grid-template-columns:1fr 1fr}}
"""

JS = """
function say(text,tone,undo){const d=document.createElement('div');d.className='note float '+(tone||'good');d.setAttribute('role',tone==='bad'?'alert':'status');
 const s=document.createElement('span');s.textContent=text;d.append(s);if(undo)d.append(undo);
 const x=document.createElement('button');x.className='x';x.setAttribute('aria-label','Close');x.textContent='×';x.onclick=()=>d.remove();d.append(x);
 document.querySelectorAll('.note.float').forEach(o=>o.remove());document.body.append(d);if(tone!=='bad')setTimeout(()=>d.remove(),6000);return d}
function said(el,text){let t=el.parentNode.querySelector('.said');if(!t){t=document.createElement('span');t.className='m said';t.setAttribute('role','status');el.after(t)}
 t.textContent=text;clearTimeout(t._t);t._t=setTimeout(()=>t.textContent='',5000)}
async function post(u,b){let r;try{r=await fetch(u,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b||{})})}
 catch(_){say('Job Radar is not running. Double-click setup.command in the Job Radar folder to open it again.','bad');return null}
 if(!r.ok){const t=await r.text();let m=t;try{m=JSON.parse(t).error||t}catch(_){}say(m,'bad');return null}return r.json()}
function flash(text,undo){try{sessionStorage.setItem('flash',JSON.stringify({text,undo}))}catch(_){}}
const UNDO={save:'unsave',dismiss:'restore',applied:'unapply',unapply:'applied',unsave:'save'};
const DONE={save:'Saved: it is on the Saved tab and in Rush apply.',dismiss:'Marked not interested: it is listed on the Report tab, under Not interested.',
 applied:'Marked as applied: follow-up in 10 days, on the Saved tab.',unapply:'Back on Saved, not applied.',restore:'Back on the Radar.',unsave:'Removed from Saved. It is back on the Radar.'};
function unsaved(){return [...document.querySelectorAll('main textarea')].some(x=>x.value.trim()!==x.defaultValue.trim())}
async function fb(id,action,el){let reason='',avoid=false;
 if(action==='restore'&&location.pathname==='/report'){el.disabled=true;if(await post('/api/feedback',{id,action})){const r=el.closest('.drop');r.classList.add('ok');
  el.replaceWith(Object.assign(document.createElement('span'),{className:'m',textContent:'Back on the Radar'}))}else el.disabled=false;return}
 if((action==='applied'||action==='dismiss')&&unsaved()&&!confirm('You have text that is not saved (the letter or the pasted questions). Leave it?'))return;
 if(action==='dismiss'){const s=el.parentNode.querySelector('select');reason=s.value;if(!reason){s.focus();return}
  const a=el.parentNode.querySelector('[name=avoid]');avoid=!!(a&&a.checked&&reason==='company')}
 el.disabled=true;const r=await post('/api/feedback',{id,action,reason,avoid});if(r){const c=el.closest('[data-title]');
  const av=avoid?' '+(c&&c.dataset.company||'The company')+' is now on your avoid list'+(r.avoided?', and its '+r.avoided+' other open card'+(r.avoided===1?' was':'s were')+' set aside':'')+'. Remove it in Settings to undo.':'';
  flash((c?c.dataset.title+': ':'')+DONE[action]+av,UNDO[action]&&!avoid?{id,action:UNDO[action]}:null);if(location.pathname==='/rush')scrollTo(0,0);location.reload()}else el.disabled=false}
if(location.pathname==='/rush'&&'scrollRestoration' in history)history.scrollRestoration='manual';
document.addEventListener('click',ev=>{const a=ev.target.closest('a[data-key=s]');if(a&&unsaved()&&!confirm('You have text that is not saved (the letter or the pasted questions). Leave it?'))ev.preventDefault()});
function reason(s){const c=s.parentNode;c.querySelector('.av').hidden=s.value!=='company';c.querySelector('.dis').disabled=!s.value}
function showFlash(){let f=null;try{f=JSON.parse(sessionStorage.getItem('flash')||'null');sessionStorage.removeItem('flash')}catch(_){}
 if(!f)return;const d=document.createElement('div');d.className='note good';d.setAttribute('role','status');const s=document.createElement('span');s.textContent=f.text+' ';d.append(s);
 if(f.undo){const b=document.createElement('button');b.textContent='Undo';b.onclick=async()=>{b.disabled=true;if(await post('/api/feedback',f.undo))location.reload()};s.append(b)}
 const x=document.createElement('button');x.className='x';x.setAttribute('aria-label','Close');x.textContent='×';x.onclick=()=>d.remove();d.append(x);
 const m=document.querySelector('main');m.insertBefore(d,document.getElementById('job').nextSibling)}
addEventListener('DOMContentLoaded',()=>{const a=document.querySelector('nav a.on');if(a)a.scrollIntoView({inline:'center',block:'nearest'});
 let g=null;try{g=sessionStorage.getItem('goto');sessionStorage.removeItem('goto')}catch(_){}
 const t=document.getElementById(g||decodeURIComponent(location.hash.slice(1)));if(t){if(t.tagName==='DETAILS')t.open=true;if(g)t.scrollIntoView()}});
addEventListener('hashchange',()=>{const t=document.getElementById(decodeURIComponent(location.hash.slice(1)));if(t&&t.tagName==='DETAILS')t.open=true});
async function cp(el){const t=el.dataset.c;try{await navigator.clipboard.writeText(t)}catch(_){const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove()}
 const w=el.querySelector('[data-label]')||el,o=w.textContent;el.style.minWidth=el.offsetWidth+'px';w.textContent='✓ Copied';setTimeout(()=>w.textContent=o,2000)}
async function track(id,el){const c=el.closest('[data-job]');const n=c.querySelector('[name=notes]'),f=c.querySelector('[name=fu]'),b={id,notes:n.value};
 if(f)b.follow_up_on=f.value;if(await post('/api/track',b)){n.defaultValue=n.value;if(f){f.defaultValue=f.value;const h=c.querySelector('.fu-txt');
 if(h)h.textContent=f.value?' · follow up '+new Date(f.value+'T09:00').toLocaleDateString('en-GB',{day:'2-digit',month:'short'}):' · no follow-up set'}said(el,'Saved')}}
async function fu(id,days,el){el.disabled=true;if(await post('/api/track',{id,follow_up_days:days}))location.reload();else el.disabled=false}
const ENDED=['offer','rejected','no reply','withdrew'];
async function stage(id,s,el){const keep=()=>[...el.options].forEach(o=>o.defaultSelected=o.selected);const c=el.closest('[data-job]');const n=c&&c.querySelector('[name=notes]');const b={id,stage:s};if(n)b.notes=n.value;
 const moves=ENDED.includes(s)!==!!el.closest('#finished');
 if(moves&&[...document.querySelectorAll('[data-job] textarea')].some(x=>x!==n&&x.value!==x.defaultValue)&&!confirm('Notes on another application are not saved yet. Move this one anyway?')){[...el.options].forEach(o=>o.selected=o.defaultSelected);return}
 el.disabled=true;if(await post('/api/track',b)){keep();if(n)n.defaultValue=n.value;if(moves){flash((c?c.dataset.title+': ':'')+(ENDED.includes(s)?'moved to Finished ('+s+').':'back with the open applications ('+s+').'));location.reload()}else{el.disabled=false;said(el,'Saved')}}else el.disabled=false}
async function rebuild(id,el){const t=el.closest('details').querySelector('textarea').value;if(!t.trim()){el.closest('details').querySelector('textarea').focus();return}
 const o=el.innerHTML;el.disabled=true;el.textContent='Building…';setTimeout(watch,300);if(await post('/api/packet',{id,pasted:t}))location.reload();else{el.disabled=false;el.innerHTML=o}}
document.addEventListener('keydown',ev=>{if(ev.repeat||ev.target.closest('input,textarea,select')||ev.metaKey||ev.ctrlKey||ev.altKey)return;
 const el=document.querySelector('[data-key="'+ev.key+'"]');if(el&&!el.disabled){ev.preventDefault();el.click()}})
let watching=false,lastKind='';const TITLE=document.title;
function dirty(){return [...document.querySelectorAll('main input,main textarea,main select')].some(x=>x.type==='checkbox'||x.type==='radio'?x.checked!==x.defaultChecked:
 x.tagName==='SELECT'?(()=>{const d=[...x.options].findIndex(o=>o.defaultSelected);return x.selectedIndex!==(d<0?0:d)})():x.value!==x.defaultValue)}
async function watch(){if(watching)return;watching=true;
 const tick=async()=>{let s=null;try{s=await (await fetch('/api/status',{cache:'no-store'})).json()}catch(_){setTimeout(tick,3000);return}
  const box=document.getElementById('job'),pill=document.getElementById('runstate');
  if(s&&s.html){lastKind=s.kind;box.innerHTML=s.html;if(pill)pill.innerHTML=s.pill;document.title=s.short+' · Job Radar';setTimeout(tick,1000);return}
  watching=false;document.title=TITLE;if(pill&&s)pill.innerHTML=s.button||'';box.innerHTML=s&&s.done||'';
  if(lastKind==='search'&&location.pathname==='/'&&!dirty())location.reload()};
 tick()}
async function build(id,el){const o=el.innerHTML;el.disabled=true;el.textContent='Building…';setTimeout(watch,300);const r=await post('/api/packet',{id});
 if(!r){el.disabled=false;el.innerHTML=o;return}if(r.closed)flash('The posting is closed, so no packet was built. It is under Closed on the Saved tab.');
 if(r.closed)location.reload();else if(location.pathname==='/rush'){try{sessionStorage.setItem('goto','step-2')}catch(_){}location.reload()}else location.href='/job/'+id}
async function letter(id,el){const box=el.closest('details').querySelector('textarea');const o=el.innerHTML;el.disabled=true;el.textContent='Updating PDF…';
 if(await post('/api/letter',{id,text:box.value})){flash('Letter saved and its PDF updated.');location.reload()}else{el.disabled=false;el.innerHTML=o}}
async function ans(id,el,preset){const c=el.closest('.q-item,td');const box=c.querySelector('textarea');const text=preset||(box&&box.value.trim());
 if(!text){if(box){box.focus();said(el,'Write an answer first.')}return}
 el.disabled=true;if(await post('/api/answer',{id,text})){if(c.classList.contains('q-item')){c.innerHTML='';const p=document.createElement('p');p.className='m';p.setAttribute('role','status');
  p.textContent='Saved: “'+text.slice(0,80)+'” is in your packets now.';c.append(p);const k=document.getElementById('qcount');if(k)k.textContent=Math.max(0,+k.textContent-1);
  const sec=c.closest('section'),ch=sec&&sec.querySelector('h2 .chip');if(ch){const left=sec.querySelectorAll('.q-item textarea').length;ch.textContent=left?left+' open':'all answered'}}
  else{if(box)box.defaultValue=box.value;const v=c.querySelector('.ans-v');if(v)v.textContent=text;el.disabled=false;said(el,'Saved')}}else el.disabled=false}
async function runNow(el){el.disabled=true;el.textContent='Starting…';lastKind='search';if(await post('/api/run'))setTimeout(watch,300);else{el.disabled=false;el.textContent='Run search now'}}
async function newLane(el){const c=el.closest('details');el.disabled=true;if(await post('/api/lane/new',{name:c.querySelector('[name=n]').value,description:c.querySelector('[name=d]').value,
 weight:+c.querySelector('[name=w]').value,active:true,phrases:c.querySelector('[name=p]').value.split(',').map(s=>s.trim()).filter(Boolean)})){flash('Lane added.');location.reload()}else el.disabled=false}
async function keepFact(id,el){el.disabled=true;const r=await post('/api/answer/fact',{id});el.textContent=r?'Kept as a fact':'Keep as a fact';if(!r)el.disabled=false}
async function lane(id,el){const c=el.closest('.card');el.disabled=true;if(await post('/api/lane',{id,weight:+c.querySelector('[name=w]').value,
 active:c.querySelector('[name=a]').checked,description:c.querySelector('[name=d]').value,phrases:c.querySelector('[name=p]').value.split(',').map(s=>s.trim()).filter(Boolean)}))
 {c.querySelectorAll('input,textarea').forEach(x=>{x.defaultValue=x.value;x.defaultChecked=x.checked});el.disabled=false;said(el,'Saved; its cards are re-ranked.');
  const w=+c.querySelector('[name=w]').value,a=c.querySelector('[name=a]').checked,g=c.querySelector('.grp');if(g)g.textContent=!a?'Off':w>=7?'In every search':w>=5?'In the smaller extra search':'Not searched: weight under 5'}
 else el.disabled=false}
addEventListener('beforeunload',ev=>{if(['/saved','/lanes','/questions'].includes(location.pathname)&&dirty())ev.preventDefault()});
"""


def page(title, body, on="", ready=True):
    """Every tab, the same app. ready=False: no profile yet (Settings is where to start)."""
    links = [("/", "Radar"), ("/rush", "Rush apply"), ("/saved", "Saved"), ("/questions", "Questions"), ("/lanes", "Lanes"),
             ("/report", "Report"), ("/settings", "Settings")]
    nav = "<span class=tabs>" + "".join(f'<a href="{u}"' + (' class=on aria-current=page' if u == on else '') + f'>{t}</a>' for u, t in links) + "</span>"
    run = "<span class=sp></span>" + (f"<span id=runstate>{run_state()}</span>" if ready else "")
    who = profile._active.name if ready and profile._active is not None else "new"
    note = PREVIEW_NOTE if setup.PREVIEW else (banner(on) if ready else "")
    body = body.replace("<table", "<div class=tw><table").replace("</table>", "</table></div>")   # wide tables scroll, not the page
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)} · Job Radar</title><style>{CSS}{setup.SETUP_CSS}</style></head>"
            f"<body><nav><div class=in><b>Job Radar</b><span class=m style='margin-right:10px'>{e(who)}</span>{nav}{run}</div></nav>"
            f"<main><div id=job>{job_html() or done_html()}</div>{note}{body}</main>"
            f"<script>{JS}</script><script>showFlash();if(document.querySelector('#job .job'))watch()</script></body></html>")


def run_state():
    """The header's right end: the Run button, or what is running and how long is left (always visible)."""
    j = job_status()
    if not j:
        return "<button onclick='runNow(this)'>Run search now</button>"
    el, est = int(j["elapsed"]), max(5, int(j["est"]))
    keys = [s["key"] for s in j["steps"]]
    at = (f" · step {keys.index(j['at']) + 1} of {len(keys)}" if j.get("at") in keys else "")
    verb = {"search": "Searching", "packet": "Building packet", "facts": "Building your profile"}.get(j["kind"], "Working")
    return f"<a class=pill href='#job'>{verb}{at} · {time_left(el, est)}</a>"


def time_left(el, est):
    left = est - el
    if left > 90:
        return f"about {round(left / 60)} min left"
    if left > 10:
        return f"about {left} s left"
    return "almost done" if el < est * 1.5 else "taking longer than usual"


def done_html():
    """For two minutes after a search or a packet build: how it ended."""
    d = STATE.get("last")
    if not d or time.time() - d["at"] > 120:
        return ""
    return (f"<div class='note {'bad' if d.get('bad') else 'good'}' role=status><span>{d['html']}</span>"
            "<button class=x onclick=\"this.closest('.note').remove()\" aria-label='Close'>×</button></div>")


def job_start(kind, title, steps, est, note=""):
    STATE.setdefault("jobs", {})[kind] = {"kind": kind, "title": title, "steps": [{"key": k, "name": n} for k, n in steps], "at": steps[0][0],
                    "detail": "", "started": time.time(), "est": float(est), "note": note}


def job_step(key, detail="", kind="search"):
    j = STATE.get("jobs", {}).get(kind)
    if j is not None:
        j["at"], j["detail"] = key, str(detail)[:160]


def job_status():
    """The most important job running now (for the header)."""
    jobs = jobs_running()
    return jobs[0] if jobs else None


def jobs_running():
    """Everything running now, for the progress panel: searches and packet builds in this page, a profile build,
    and a search another process started (the daily schedule, or the first search after setup)."""
    now = time.time()
    out = [{**j, "elapsed": now - j["started"]} for j in list(STATE.get("jobs", {}).values())]
    if not any(j["kind"] == "search" for j in out):
        ext = external_search()
        if ext:
            out.append(ext)
    fj = facts_job()
    if fj:
        out.append(fj)
    return sorted(out, key=lambda j: ["search", "packet", "facts"].index(j["kind"]) if j["kind"] in ("search", "packet", "facts") else 9)


def facts_job():
    if setup.JOB.get("running") and setup.JOB.get("started"):
        text = " ".join(setup.JOB.get("lines") or [])
        at = "lanes" if "Proposing lanes" in text else "check" if "Checking each one" in text else "draft"
        return {"kind": "facts", "title": "Rebuilding your facts" if setup.JOB.get("rebuild") else "Building your profile",
                "steps": [{"key": "draft", "name": "Reading your documents (Sonnet)"}, {"key": "check", "name": "Checking every line against them (Opus)"},
                          {"key": "lanes", "name": "Choosing your lanes"}], "at": at, "detail": "", "started": setup.JOB["started"],
                "elapsed": time.time() - setup.JOB["started"], "est": 120.0, "note": "Follow it in Settings. The other tabs work meanwhile."}
    return None


def external_search():
    if profile._active is None or not profile._active.db_path.exists():
        return None
    con = db.reader()
    try:
        r = con.execute("SELECT started FROM runs WHERE finished IS NULL AND started > ? ORDER BY id DESC LIMIT 1",
                        (time.time() - 1800,)).fetchone()
        if r:
            return {"kind": "search", "title": "A search is running", "steps": [{"key": k, "name": n} for k, n in pipeline.RUN_STEPS],
                    "at": None, "detail": "", "started": r["started"], "elapsed": time.time() - r["started"], "est": search_estimate(con),
                    "note": "Started outside this page (the daily search, or the first one after setup). Its cards appear on the Radar when it is done."}
    except Exception:
        return None
    finally:
        con.close()
    return None


def search_estimate(con):
    """How long a search takes here: the longest of the last five that fetched jobs (3 min before there are any)."""
    try:
        ds = [r[0] for r in con.execute("SELECT finished-started FROM runs WHERE finished IS NOT NULL AND fetched>0 ORDER BY id DESC LIMIT 5")]
    except Exception:
        ds = []
    return max(30.0, max(ds)) if ds else 180.0


def job_html():
    return "".join(job_card(j) for j in jobs_running())


def job_card(j):
    el, est = int(j["elapsed"]), max(5, int(j["est"]))
    keys = [s["key"] for s in j["steps"]]
    at = keys.index(j["at"]) if j.get("at") in keys else -1
    items = "".join(f"<li class={'done' if i < at else 'now' if i == at else ''}>{'✓' if i < at else '●' if i == at else '○'} {e(s['name'])}"
                    + (f" <span class=m>· {e(j['detail'])}</span>" if i == at and j["detail"] else "") + "</li>" for i, s in enumerate(j["steps"]))
    steps = f"<ol>{items}</ol>" if at >= 0 else ""          # unknown step (another process): no list pretending nothing happened
    return (f"<div class='card job' data-kind='{e(j['kind'])}'><div class=row><b>{e(j['title'])}</b><span class=sp style='flex:1'></span>"
            f"<span class=m>{el // 60}:{el % 60:02d} elapsed · {time_left(el, est)}</span></div>"
            f"<div class=track><div style='width:{min(95, 100 * el / est):.0f}%'></div></div>{steps}"
            + (f"<p class=m style='margin:6px 0 0'>{e(j['note'])}</p>" if j.get("note") else "") + "</div>")


def status_json():
    jobs = jobs_running()
    if jobs:
        j = jobs[0]
        verb = {"search": "Searching", "packet": "Building", "facts": "Building profile"}.get(j["kind"], "Working")
        kind = "search" if any(x["kind"] == "search" for x in jobs) else j["kind"]
        return {"kind": kind, "html": "".join(job_card(x) for x in jobs), "pill": run_state(),
                "short": f"{verb} {int(j['elapsed']) // 60}:{int(j['elapsed']) % 60:02d}"}
    return {"button": run_state(), "done": done_html()}


def finish(kind, html, bad=False):
    STATE["last"] = {"kind": kind, "html": html, "bad": bad, "at": time.time()}


def not_found():
    return page("Not found", "<h1>Not found</h1><p class=empty>This page does not exist, or the role was removed. <a href='/'>Back to the Radar</a></p>")


def banner(on=""):
    """What needs you, on every tab: a failed or missing search, follow-ups due, facts waiting for your OK."""
    if (STATE.get("ctx") or {}).get("con") is None or not profile.active().db_path.exists():
        return ""
    con = db.reader()
    try:
        return _banner(con, on)
    finally:
        con.close()


def missed_daily(con, now):
    """The daily search was due (over 90 minutes ago) and no search started since: say so on every tab."""
    import sys
    if sys.platform != "darwin" or setup.PREVIEW:
        return ""
    st = settings.search_state(profile.active())
    if not st["daily"]:
        return ""
    hh, mm = (int(x) for x in st["time"].split(":"))
    t = dt.datetime.fromtimestamp(now)
    due = t.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if due > t:
        due -= dt.timedelta(days=1)
    while st["weekdays"] and due.weekday() > 4:
        due -= dt.timedelta(days=1)
    if (t - due).total_seconds() < 90 * 60:
        return ""
    ran = con.execute("SELECT 1 FROM runs WHERE started >= ?", (due.timestamp() - 300,)).fetchone()
    if ran:
        return ""
    where = profile.shielded()
    why = (profile.shielded_message(where) if where else
           "The computer may have been off at that time (if it was asleep, macOS runs it when it wakes).")
    return (f"The daily search due {due:%a %d %b %H:%M} did not run. {e(why)} Press “Run search now”, "
            "or change the time in <a href='/settings#search'>Settings</a>.")


def _banner(con, on=""):
    now, items = time.time(), []
    try:
        last = con.execute("SELECT started, finished, errors FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
        busy = STATE["running"] or con.execute("SELECT 1 FROM runs WHERE finished IS NULL AND started > ?", (now - 1800,)).fetchone()
        errs = jl(last["errors"], []) if last else []
        if busy:
            pass
        elif errs:
            items.append(f"The last search ({dt.datetime.fromtimestamp(last['started']):%d %b %H:%M}) had a problem: "
                         f"{e(errs[0][:160])}. <a href='/report'>Report</a>")
        elif not last:
            items.append("No search has run yet: press “Run search now”.")
        elif missed_daily(con, now):
            items.append(missed_daily(con, now))
        elif last["finished"] < now - 2 * 86400:
            items.append(f"No search has finished since {dt.datetime.fromtimestamp(last['finished']):%d %b}. "
                         "Press “Run search now”, or check the daily search in <a href='/settings#search'>Settings</a>.")
        due = con.execute("SELECT COUNT(*) FROM jobs WHERE status='applied' AND follow_up_at IS NOT NULL AND follow_up_at <= ?", (now,)).fetchone()[0]
        if due:
            items.append(f"<a href='/saved'>{due} follow-up{'s' if due != 1 else ''} due</a>")
        held = sum(1 for _, why in facts.gated(facts.load())["held"] if why == "marked to confirm")
        if held and on != "/settings":          # Settings shows them itself
            items.append(f"<a href='/settings#facts'>{held} fact{'s' if held != 1 else ''} wait{'' if held != 1 else 's'} for your OK</a> "
                         "(left out of résumés until then)")
    except Exception:
        return ""
    return f"<div class='note warn'><span>{' · '.join(items)}</span></div>" if items else ""


def start_here():
    """What a tab shows before the profile is ready, true to the moment."""
    if setup.JOB["running"]:
        msg = "Your profile is being built. Follow the progress in Settings."
    elif setup.reviewing() is not None:
        msg = "One step left: check your profile in Settings and confirm it."
    elif setup.JOB["error"]:
        msg = "Building your profile stopped. See what happened in Settings."
    else:
        msg = ("Your profile is built with Claude from your CV, LinkedIn and portfolio. Settings shows how, and where your keys go. "
               "Job Radar then starts finding jobs that fit you.")
    return f"<div class=card><h2>Start in Settings</h2><p>{msg}</p><div class=acts><a class='btn p' href='/settings'>Open Settings</a></div></div>"


def jl(v, d=None):
    try:
        return json.loads(v) if v else d
    except ValueError:
        return d


STATUS_WORDS = {"saved": "saved", "applied": "applied", "dismissed": "not interested", "filtered": "dropped", "closed": "closed"}


READ_NOTE = "A first read by Claude, which can overstate. The packet checks every claim against your facts."


def card(j, lanes, full=False, queue=False, has_packet=False, here=False, new=False, compact=False):
    """One role. here: on the role's own page (its title is the page's h1 above). compact: the read folds away (Saved)."""
    st = j["status"]
    acts = []
    jid = e(j["id"])
    url = pipeline.safe_url(j["url"])
    if st in ("scored", "new"):
        acts.append(btn("Save", True, onclick=f"fb('{jid}','save',this)"))
    if st == "saved" and not queue:
        if not (here and has_packet):
            acts.append(btn("Open packet", href=f"/job/{jid}") if has_packet else
                        btn("Build packet", onclick=f"build('{jid}',this)") + "<span class=m>about $0.02, under a minute</span>")
        acts.append(btn("I applied", onclick=f"fb('{jid}','applied',this)") + btn("Remove from Saved", onclick=f"fb('{jid}','unsave',this)"))
    if url and not queue:
        acts.append(btn("Open posting ↗", href=url, attrs="target=_blank rel=noopener"))
    if st in ("dismissed", "filtered", "closed"):
        acts.append(btn("Bring back", onclick=f"fb('{jid}','restore',this)"))
    why = j["dismiss_reason"] or j["filter_reason"] or ""
    chip = (f" <span class='chip st'>{e(STATUS_WORDS[st])}{': ' + e(why) if why and st in ('dismissed', 'filtered') else ''}</span>"
            if st in STATUS_WORDS and not queue and not compact and not here else "")
    via = sources.source_name(j["source"] if "source" in j.keys() else "")
    where = " · ".join(e(x) for x in (j["company"], j["location"], "remote" if j["remote"] and "remote" not in str(j["location"] or "").lower() else "",
                                       j["salary"], f"via {via}" if via else "") if x)
    fit = f"<span class=fit>Fit {j['fit']:.0f}/10</span>" if j["fit"] is not None else "<span class='fit m'>not scored yet</span>"
    newchip = " <span class='chip new'>new</span>" if new else ""
    read = role_read(j, lanes, note=not compact)
    if compact:
        read = f"<details><summary>Why it fits, and the gaps</summary>{read}</details>"
    head = "" if here else (f"<div class=row><a class=t href='/job/{jid}'>{e(j['title'])}</a>{newchip}{chip}{fit}</div><div class=m>{where}</div>")
    dismiss = dismiss_part(j) if st in ("scored", "new", "saved") else ""
    return (f"<div class=card data-title='{e(j['title'] or '')}' data-company='{e(j['company'] or '')}'>{head}{read}"
            f"<div class=acts>{''.join(acts)}</div>{dismiss}</div>")


def lanes_map(con):
    return {l["id"]: l for l in db.lanes(con, active_only=False)}


def v_radar(con, q):
    lanes = lanes_map(con)
    lane = q.get("lane", [""])[0]
    rows = con.execute("SELECT * FROM jobs WHERE status='scored'" + (" AND lane=?" if lane else "") + " ORDER BY rank DESC LIMIT 100",
                       ((lane,) if lane else ())).fetchall()
    total = con.execute("SELECT COUNT(*) FROM jobs WHERE status='scored'" + (" AND lane=?" if lane else ""), ((lane,) if lane else ())).fetchone()[0]
    opts = "".join(f"<option value='{e(k)}' {'selected' if k == lane else ''}>{e(v['name'])}</option>" for k, v in lanes.items())
    shown = (f"{total} open card{'s' if total != 1 else ''}, best first" + (" (the best 100 shown)" if total > len(rows) else "")) if total else ""
    head = (f"<div class=row style='margin-bottom:12px'><h1 style='margin:4px 0'>Radar</h1><span class=m>{shown}</span><span class=sp style='flex:1'></span>"
            f"<select style='flex:1 1 200px;min-width:0;max-width:320px' onchange=\"location.href='/?lane='+this.value\" aria-label='Lane'><option value=''>All lanes</option>{opts}</select></div>")
    last = con.execute("SELECT id, started, fetched, kept, errors FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    errs = jl(last["errors"], []) if last else []
    if last:
        head += (f"<p class=m style='margin:-6px 0 12px'>Last search {dt.datetime.fromtimestamp(last['started']):%d %b %H:%M}: "
                 f"{last['fetched']:,} postings read, {last['kept']} new on the Radar" + (", with a problem" if errs else "")
                 + ". <a href='/report#dropped'>Why the others were dropped</a></p>")
    busy = con.execute("SELECT 1 FROM runs WHERE finished IS NULL AND started > ?", (time.time() - 1800,)).fetchone() or STATE["running"]
    if lane and not rows:
        empty = "<p class=empty>No open cards in this lane. <a href='/'>Show all lanes</a></p>"
    elif busy:
        empty = "<p class=empty>A search is running (see the top of the page). New cards appear here when it is done.</p>"
    elif errs:
        empty = "<div class='note warn'><span><b>The last search had problems</b><ul>" + "".join(f"<li>{e(x)}</li>" for x in errs[:6]) + "</ul></span></div>"
    else:
        empty = ("<div class=empty><p>No open cards. Everything found so far is saved, applied to or set aside "
                 "(see <a href='/saved'>Saved</a> and <a href='/report'>Report</a>).</p>"
                 "<div class=acts style='justify-content:center'><button class=p onclick='runNow(this)'>Run search now</button>"
                 "<span class=m>or wait for the daily search</span></div></div>")
    newest = last["id"] if last else None
    body = "".join(card(r, lanes, new=newest is not None and r["run_id"] == newest) for r in rows) or empty
    return page("Radar", head + body, "/")


def v_saved(con, q):
    lanes = lanes_map(con)
    now = time.time()
    saved = con.execute("SELECT * FROM jobs WHERE status='saved' ORDER BY rank DESC").fetchall()
    with_packet = {r[0] for r in con.execute("SELECT job_id FROM packets WHERE status='draft'")}
    closed = con.execute("SELECT * FROM jobs j WHERE status='closed' AND (closed_from IN ('saved','applied') OR (closed_from IS NULL AND EXISTS "
                         "(SELECT 1 FROM feedback f WHERE f.job_id=j.id AND f.action IN ('save','applied')))) "
                         "ORDER BY COALESCE(closed_at, last_seen) DESC LIMIT 30").fetchall()
    applied = con.execute("SELECT * FROM jobs WHERE status='applied' ORDER BY COALESCE(applied_at, first_seen) DESC").fetchall()
    due = [r for r in applied if r["follow_up_at"] and r["follow_up_at"] <= now]
    def day(t):
        try:
            return f"{dt.datetime.fromtimestamp(t):%d %b}" if t else ""
        except (ValueError, OverflowError, OSError, TypeError):
            return ""
    ended = [r for r in applied if (r["stage"] or "applied") in ("offer", "rejected", "no reply", "withdrew")]
    active = [r for r in applied if r not in ended]
    go = btn(f"Apply to the {len(saved)} saved role{'s' if len(saved) != 1 else ''}", True, href="/rush") if saved else ""
    jumps = " ".join(f"<a class=pill href='#{k}'>{t} {n}</a>" for k, t, n in
                     (("to-apply", "To apply", len(saved)), ("applied", "Applied", len(active)), ("finished", "Finished", len(ended))) if n)
    out = [f"<header class=ph><div class=row><h1>Saved</h1><span class=sp style='flex:1'></span>{go}</div>"
           f"<p class=m>Roles you saved, then the ones you applied to.</p></header>" + (f"<p>{jumps}</p>" if jumps else "")]
    if due:
        out.append(f"<div class='note warn'><span><b>Follow-ups due ({len(due)})</b> A short, polite note to the recruiter or hiring manager. "
                   "Nothing is sent for you." + "".join(
                       f"<span class=row style='margin:8px 0'><a href='/job/{e(r['id'])}'>{e(r['title'])}</a><span class=m>{e(r['company'] or '')} · "
                       f"applied {day(r['applied_at']) or 'on a date not kept'}</span><span class=sp style='flex:1'></span>"
                       f"<button onclick=\"fu('{e(r['id'])}',7,this)\">Followed up: remind me in 7 days</button>"
                       f"<span data-job='{e(r['id'])}'><button onclick=\"stage('{e(r['id'])}','no reply',this)\">No reply: close it</button></span></span>" for r in due)
                   + "</span></div>")
    out.append(f"<h2 id=to-apply>To apply ({len(saved)})</h2>" + (f"<p class=m>{READ_NOTE}</p>" if saved else "")
               + ("".join(card(r, lanes, has_packet=r["id"] in with_packet, compact=True) for r in saved)
                  or "<p class=empty>Nothing saved yet. Press Save on a card on the <a href='/'>Radar</a>.</p>"))
    if closed:
        out.append(f"<h2>Closed since you saved them ({len(closed)})</h2><p class=m>The posting is gone from its board or its page "
                   "answers “not found”. If it is still open, bring it back.</p>" + "".join(
                       f"<div class=row style='margin:6px 0' data-title='{e(r['title'] or '')}'><a href='/job/{e(r['id'])}'>{e(r['title'])}</a><span class=m>{e(r['company'] or '')}"
                       f"{' · closed ' + day(r['closed_at']) if r['closed_at'] else ''}</span><button onclick=\"fb('{e(r['id'])}','restore',this)\">Bring back</button></div>" for r in closed))

    def tracker(r):
        st = r["stage"] or "applied"
        jid = e(r["id"])
        opts = "".join(f"<option {'selected' if x == st else ''}>{x}</option>" for x in pipeline.STAGES)
        on = (dt.datetime.fromtimestamp(r["follow_up_at"]).strftime("%Y-%m-%d") if r["follow_up_at"] and r["follow_up_at"] < 4e9 else "")
        done = st in ("offer", "rejected", "no reply", "withdrew")
        nxt = "" if done else (f" · follow up {day(r['follow_up_at'])}" if r["follow_up_at"] else " · no follow-up set")
        follow = ("" if done else
                  f"<dt><label for='fu-{jid}'>Follow up on</label></dt><dd><input id='fu-{jid}' name=fu type=date value='{on}' "
                  f"onchange=\"track('{jid}',this)\"> <span class=m>empty: no reminder</span></dd>")
        return (f"<div class=card data-job='{jid}' data-title='{e(r['title'] or '')}'><div class=row><a class=t href='/job/{jid}'>{e(r['title'])}</a>"
                f"<span class=m>{e(r['company'] or '')} · applied {day(r['applied_at']) or 'on a date not kept'}<span class=fu-txt>{nxt}</span></span></div>"
                f"<dl><dt><label for='st-{jid}'>Stage</label></dt><dd><select id='st-{jid}' name=stage onchange=\"stage('{jid}',this.value,this)\">{opts}</select></dd>"
                f"{follow}<dt><label for='n-{jid}'>Notes</label></dt><dd><textarea id='n-{jid}' name=notes placeholder='Who you spoke to, what comes next' "
                f"onchange=\"track('{jid}',this)\">{e(r['notes'] or '')}</textarea></dd></dl>"
                f"<div class=acts><span class=m>Each field saves when you leave it.</span><span class=sp style='flex:1'></span>"
                f"<button onclick=\"fb('{jid}','unapply',this)\">I did not apply</button></div></div>")
    out.append(f"<h2 id=applied>Applied ({len(active)})</h2>" + ("".join(tracker(r) for r in active) if active else
               "<p class=empty>No open applications. Mark a role “I applied” in <a href='/rush'>Rush apply</a> and it is tracked here.</p>"))
    if ended:
        out.append(f"<details class=card id=finished><summary>Finished applications ({len(ended)}): offer, rejected, no reply, withdrew</summary>"
                   + "".join(tracker(r) for r in ended) + "</details>")
    return page("Saved", "".join(out), "/saved")


def btn(label, primary=False, key="", href="", onclick="", attrs=""):
    """A button in the app's own style (or a link that looks like one). key: the keyboard shortcut, shown as a hint."""
    kb = f"<kbd>{e(key)}</kbd>" if key else ""
    ka = (f" data-key={e(key)} aria-keyshortcuts={e(key)}" if key else "") + (f" {attrs}" if attrs else "")
    if href:
        return f"<a class='btn{' p' if primary else ''}'{ka} href='{e(href)}'><span data-label>{label}</span>{kb}</a>"
    return f"<button{' class=p' if primary else ''}{ka} onclick=\"{onclick}\"><span data-label>{label}</span>{kb}</button>"


def copy_btn(label, text, cls="chip"):
    return f"<button{(' class=' + cls) if cls else ''} data-c='{e(text)}' onclick='cp(this)'><span data-label>{e(label)}</span></button>"


def standing_part():
    """Answers that are the same in every application, as buttons that copy them."""
    try:
        items = packet.standing(profile.active().config(), facts.load())
    except (OSError, ValueError, KeyError):
        items = []
    if not items:
        return ("<p class=m>Notice period, start date, salary and the like: set them once in "
                "<a href='/settings#standing'>Settings</a> and they show here to copy.</p>")
    allt = "\n".join(f"{k}: {v}" for k, v in items)
    return ("<div class=sub><h3>Standing answers</h3><p class=m>The same in every application. Press one to copy it.</p>"
            "<div class=acts>" + "".join(copy_btn(f"{k}: {v}", v) for k, v in items)
            + copy_btn("Copy all", allt, "") + "<a href='/settings#standing'>Edit them</a></div></div>")


def flags_part(p):
    """The packet's red flags: what in the posting your record does not meet. First, because it can end the role here."""
    flags = jl(p["red_flags"], []) if p else []
    if not flags:
        return ""
    return ("<div class=sub><h3>Check these first</h3>" + "".join(f"<p class=flag><b>{e(f['requirement'])}</b> {e(f['why'])}</p>" for f in flags) + "</div>")


def dismiss_part(j):
    jid = e(j["id"])
    reasons = "".join(f"<option>{e(r)}</option>" for r in pipeline.DISMISS_REASONS)
    return (f"<div class=acts><label class=m for='why-{jid}'>Not for you?</label>"
            f"<select id='why-{jid}' onchange='reason(this)'><option value=''>Choose why…</option>{reasons}</select>"
            f"<button class=dis disabled onclick=\"fb('{jid}','dismiss',this)\">Not interested</button>"
            f"<label class='av m' hidden><input type=checkbox name=avoid> also avoid {e(j['company'] or 'this company')} from now on</label></div>")


def role_read(j, lanes, note=True):
    """What Claude read in the posting: why the role exists, why you fit, the gaps."""
    gaps = [str(g) for g in jl(j["gaps"], [])]
    real = [g for g in gaps if not g.lower().startswith("to confirm:")]
    check = [g.split(":", 1)[1].strip() for g in gaps if g.lower().startswith("to confirm:")]
    gl = (("<ul class=gaps>" + "".join(f"<li>{e(g)}</li>" for g in real) + "</ul>" if real else "")
          + (("<span class=m>To confirm</span><ul class=gaps>" + "".join(f"<li>{e(g)}</li>" for g in check) + "</ul>") if check else ""))
    ln = lanes.get(j["lane"], {}).get("name", j["lane"] or "")
    rows = [("Why it exists", e(j["why_exists"] or "") or "<span class=m>not scored yet</span>"),
            ("Why you fit", e(j["why_fit"] or "") or "<span class=m>not scored yet</span>"),
            ("Gaps", gl or "<span class=m>none named</span>")]
    if ln:
        rows.append(("Lane", f"<span class=chip>{e(ln)}</span>" + (f" <span class=m>résumé version: {e(j['variant'])}</span>" if j["variant"] else "")))
    return ("<dl>" + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows) + "</dl>"
            + (f"<p class=m>{READ_NOTE}</p>" if note else ""))


def role_head(j, crumb=""):
    """The role at the top of its page (Rush apply and the role page): the title as the page's h1, the fit, where."""
    via = sources.source_name(j["source"] if "source" in j.keys() else "")
    where = " · ".join(e(x) for x in (j["company"], j["location"], "remote" if j["remote"] and "remote" not in str(j["location"] or "").lower() else "",
                                       j["salary"], f"via {via}" if via else "") if x)
    fit = f"<span class=fit>Fit {j['fit']:.0f}/10</span>" if j["fit"] is not None else "<span class='fit m'>not scored yet</span>"
    return (f"<header class=ph>{crumb}<div class=row><h1>{e(j['title'])}</h1><span class=sp style='flex:1'></span>{fit}</div>"
            f"<p class=m>{where}</p></header>")


def packet_parts(con, j, p, sent=False):
    """The packet in two parts: what to check (résumé, letter) and what to paste while applying (form answers).
    sent: the role is applied, so the packet is a record of what was sent: no warnings, rebuilds or pasting."""
    jid = e(j["id"])
    cost = f" · cost ${p['cost']:.2f}" if p["cost"] else ""
    built = f"Built {dt.datetime.fromtimestamp(p['created']):%d %b %H:%M}{cost}"
    rebuild_btn = lambda label="Build again": btn(label, onclick=f"if(confirm('Build this packet again? About $0.02. An edited letter is kept.'))build('{jid}',this)")
    check = []
    try:
        fx = facts.load()
        usable = set(facts.gated(fx)["by_id"])
        texts = {k: (f.get("text") or ", ".join(x for x in (f.get("title"), f.get("org")) if x)) for k, f in fx["by_id"].items()}
    except (OSError, ValueError, KeyError):
        usable, texts = None, {}
    used = jl(p["resume_facts"], [])
    cl = jl(p["cover_letter"], [])
    tl = jl(p["tailored"], {}) if "tailored" in p.keys() else {}
    tops = [(k, tl[k]) for k in ("headline", "summary") if isinstance(tl.get(k), dict)]
    cited = used + [i for c in cl if c.get("pdf", True) and not c.get("edited") for i in c.get("fact_ids", [])] \
        + [i for _, t in tops for i in t.get("fact_ids", [])]
    stale = not sent and usable is not None and any(i not in usable for i in cited)
    if stale:
        check.append("<div class='note warn'><span><b>Your facts changed since this packet was built.</b> It uses lines that are now removed "
                     f"or held. Build it again before you send it (about $0.02).</span>{rebuild_btn()}</div>")
    rp = Path(p["resume_path"] or "")
    pg = p["resume_pages"] if "resume_pages" in p.keys() else None
    fit = ("fits one page" if pg == 1 else f"{pg} pages" + (" (the full CV may run longer)" if p["resume_variant"] == "full" else
           ", still too long after trimming: check it") if pg else "page count not checked")
    lp = Path(p["letter_path"]) if "letter_path" in p.keys() and p["letter_path"] else None
    inpdf = [c for c in cl if c.get("pdf", True)]
    left = [c for c in cl if not c.get("pdf", True)]
    from_facts = "built from facts that have changed" if stale else ("headline and summary written for this role, the rest word for word from" if tops else "word for word from")
    docs = [("Résumé", f"version {e(p['resume_variant'] or '')}, {from_facts} {len(used)} of your facts · {fit}" if not stale else
             f"version {e(p['resume_variant'] or '')}, built from facts that have changed · {fit}", f"/files/{rp.name}" if p["resume_path"] else "", "résumé"),
            ("Cover letter", (f"{len(inpdf)} paragraph{'s' if len(inpdf) != 1 else ''}, each from your facts" if inpdf else "no PDF yet: write it below")
             if not stale else "built from facts that have changed", f"/files/{lp.name}" if lp else "", "letter")]
    check.append("<div class=docs>" + "".join(
        f"<div><b>{name}</b><span class=m>{detail}</span>"
        + (btn(f"Open the {what} PDF ↗", href=href, attrs="target=_blank rel=noopener") if href else "<span></span>") + "</div>"
        for name, detail, href, what in docs) + "</div>")
    n = lambda c: len(c.get("fact_ids", []))
    if tops:     # the two résumé lines Claude wrote for this role: read them like the letter
        check.append("<details><summary>Read the résumé's headline and summary</summary>" + "".join(
            f"<p class=ok><span class=m>{'Headline' if k == 'headline' else 'Summary'}:</span> {e(t['text'])} "
            f"<span class=m>[from {n(t)} fact{'s' if n(t) != 1 else ''}]</span></p>" for k, t in tops)
            + "<p class=m>Written for this role from your facts. The rest of the résumé is your facts word for word.</p></details>")
    paras, srcs = [], []
    for c in inpdf:
        weak = c.get("edited") or c.get("unsourced") or not c.get("fact_ids")
        src = ("your own words: check them yourself" if c.get("edited") else
               "no fact behind it; it is in this older PDF" if weak else f"from {n(c)} fact{'s' if n(c) != 1 else ''}")
        paras.append(f"<p class={'gap' if weak else 'ok'}>{e(c['text'])} <span class=m>[{e(src)}]</span></p>")
        if c.get("fact_ids") and not c.get("edited"):
            srcs.append(f"<li><span class=m>{e(c['text'][:60])}…</span><ul>"
                        + "".join(f"<li>{e(texts.get(i) or 'a fact you have since removed or put on hold')}</li>" for i in c["fact_ids"]) + "</ul></li>")
    paras += [f"<p class=gap><s>{e(c['text'])}</s> <span class=m>[left out of the PDF: no fact behind it. "
              "If it is true, put it back in the letter below.]</span></p>" for c in left]
    if srcs:
        paras.append(f"<details><summary>The facts behind each paragraph</summary><ol class=m>{''.join(srcs)}</ol></details>")
    draft = e(chr(10).join(c['text'] + chr(10) for c in inpdf).strip())
    opened = not sent and (not inpdf or left or any(c.get("edited") or not c.get("fact_ids") for c in inpdf))
    edit = ("" if sent else "<details><summary>Edit the letter</summary>"
            f"<label class=m for='letter-{jid}'>A blank line between paragraphs. What you save is the letter; changed paragraphs count "
            "as your own words, so check them yourself.</label>"
            f"<textarea id='letter-{jid}' class=letter>{draft}</textarea>"
            f"<div class=acts>{btn('Save and update the PDF', True, onclick=f'letter({chr(39)}{jid}{chr(39)},this)')}</div></details>")
    check.append(f"<details{' open' if opened else ''}><summary>Read the letter</summary>{''.join(paras)}{edit}</details>")
    live = str(p["live_note"] or "").strip()
    check.append(f"<div class=acts><span class=m>{e(built)}." + (f" When it was built: {e(live)}." if live else "") + "</span>"
                 + ("" if sent or stale else "<span class=sp style='flex:1'></span>" + rebuild_btn()) + "</div>")
    apply = []
    ans = []
    seen = set()
    for a in jl(p["answers"], []):                     # one row per question: no hidden parser fields, no repeats of one label
        label = re.sub(r"\s*\((text|select|textarea)\)\s*$", "", str(a.get("field", ""))).strip()
        if packet.not_a_question(label) or label.lower() in seen:
            continue
        seen.add(label.lower())
        ans.append({**a, "field": label})
    if ans:
        allt = "\n\n".join(f"{a['field']}\n{a['answer']}" for a in ans if a.get("answer"))
        ready = [a for a in ans if a.get("answer")]
        todo = [a for a in ans if not a.get("answer")]
        items = [f"<div class=ok><span><b>{e(a['field'])}</b><br>{e(a['answer'])}</span>{copy_btn('Copy', a['answer'], '')}</div>" for a in ready]
        if todo:
            items.append(f"<div class=gap><span><b>{len(todo)} " + ("left for you to fill in on the form:" if sent else f"need{'s' if len(todo) == 1 else ''} your answer:") + "</b> "
                         + ", ".join(e(a["field"]) for a in todo) + "</span>"
                         + (btn("Answer on Questions", href="/questions") if not sent else "<span></span>") + "</div>")
        apply.append(f"<div class=sub><h3>Form answers</h3><div class=row><span class=m>{len(ready)} of {len(ans)} questions answered. "
                     "Name, email, phone and the files you fill in yourself.</span>"
                     + (copy_btn("Copy all", allt, "") if allt else "") + f"</div><div class=answers>{''.join(items)}</div></div>")
    fields = jl(p["fields"], [])
    shown = []
    for f in fields:
        lab = str(f.get("label") or "").strip()
        if lab and not packet.not_a_question(lab) and lab.lower() not in [x[0].lower() for x in shown]:
            shown.append((lab, f.get("required")))
    if shown:
        apply.append(f"<details><summary>Every field on the form ({len(shown)}, * required)</summary><ul>"
                     + "".join(f"<li>{e(l)}{' *' if r else ''}</li>" for l, r in shown) + "</ul></details>")
    if not sent:
        apply.append(f"<details{' open' if not fields and not ans else ''}><summary>"
                     + ("The form could not be read: paste its questions" if not fields else "Paste the form's questions instead")
                     + f"</summary><label class=m for='pasted-{jid}'>Copy the questions from the application form, one per line (a * at the end "
                     "means required). The packet is built again with them, about $0.02.</label>"
                     f"<textarea id='pasted-{jid}' name=pasted style='min-height:120px'></textarea>"
                     f"<div class=acts>{btn('Build again with these', onclick=f'rebuild({chr(39)}{jid}{chr(39)},this)')}</div></details>")
    return {"check": "".join(check), "apply": "".join(apply), "stale": stale}


def step(n, title, body, state=""):
    """One numbered step. state: now (the one to do), done, later (comes after the one to do), or nothing."""
    return (f"<section class='card step{(' ' + state) if state else ''}' aria-labelledby=step-{n}><h2 id=step-{n}>"
            f"<span class=n aria-hidden=true>{'✓' if state == 'done' else n}</span>{title}"
            + (" <span class=m style='font-weight:400'>(done)</span>" if state == "done" else "") + f"</h2>{body}</section>")


def v_rush(con, q):
    lanes = lanes_map(con)
    skip = [x for x in q.get("skip", [""])[0].split(",") if x][:300]
    rows = con.execute("SELECT * FROM jobs WHERE status='saved' ORDER BY rank DESC").fetchall()
    todo = [r for r in rows if r["id"] not in skip]
    shell = lambda inner, attrs="": page("Rush apply", f"<div class=rush{attrs}>{inner}</div>", "/rush")
    if not rows:
        return shell("<header class=ph><h1>Rush apply</h1></header><p class=empty>No saved roles. Save the roles you want on the "
                     "<a href='/'>Radar</a>, then apply to them here one by one.</p>")
    if not todo:
        n = len(rows)
        return shell(f"<header class=ph><h1>Rush apply</h1></header><p class=empty>You skipped {'the' if n == 1 else 'all'} {n} saved "
                     f"role{'s' if n != 1 else ''}; they are still saved. <a href='/rush'>Start again</a>.</p>")
    j = todo[0]
    p = con.execute("SELECT * FROM packets WHERE job_id=?", (j["id"],)).fetchone()
    if p and p["status"] == "closed":
        p = None                                    # a closed packet: the role was brought back, so build it afresh
    jid = e(j["id"])
    nxt = urllib.parse.quote(",".join(skip + [j["id"]]))
    crumb = (f"<p class=m>Rush apply · {len(todo)} saved role{'s' if len(todo) != 1 else ''} to go, best fit first"
             f"{f' · {len(skip)} skipped' if skip else ''}</p>")
    s1 = flags_part(p) + role_read(j, lanes) + dismiss_part(j)
    url = pipeline.safe_url(j["url"])
    posting = btn("Open the posting ↗", key="o", href=url, attrs="target=_blank rel=noopener") if url else "<span class=m>This role has no posting link.</span>"
    if p:
        parts = packet_parts(con, j, p)
        s2 = step(2, "Check your packet", parts["check"], "now" if parts["stale"] else "done")
        s3 = step(3, "Apply on their site", "<p>Open the posting and fill in the form on their site: attach the résumé and the letter, "
                  f"and paste the answers below. Nothing is sent for you.</p><div class=acts>{posting}</div>" + parts["apply"] + standing_part(),
                  "later" if parts["stale"] else "now")
    else:
        s2 = step(2, "Build your packet", "<p>The résumé, the cover letter and the answers to the form, made from your facts for this role "
                  "(about $0.02, under a minute).</p><div class=acts>" + btn("Build the packet", True, key="b", onclick=f"build('{jid}',this)") + "</div>", "now")
        s3 = step(3, "Apply on their site", f"<p class=m>Comes after the packet. Or apply with your own résumé:</p><div class=acts>{posting}</div>"
                  + standing_part(), "later")
    bar = ("<div class=rush-bar><span class=m>This role:</span>"
           + btn("I applied → next", bool(p), key="a", onclick=f"fb('{jid}','applied',this)")
           + btn("Skip for now", key="s", href=f"/rush?skip={nxt}")
           + "<span class=sp></span><span class='m say'>Keys: A applied · S skip · O posting" + ("" if p else " · B build")
           + ". “I applied” can be undone; nothing is sent for you.</span></div>")
    return shell(role_head(j, crumb) + step(1, "Is it for you?", s1) + s2 + s3 + bar,
                 f" data-title='{e(j['title'] or '')}' data-company='{e(j['company'] or '')}'")


def packet_html(con, j, p):
    """The packet on a role's own page. A role you applied to shows what you sent, not a to-do list."""
    if p["status"] == "closed":
        return f"<p class=m>The posting closed: {e(p['live_note'] or '')}.</p>"
    sent = j["status"] == "applied"
    parts = packet_parts(con, j, p, sent=sent)
    url = pipeline.safe_url(j["url"])
    posting = f"<div class=acts>{btn('Open the posting ↗', href=url, attrs='target=_blank rel=noopener')}</div>" if url and not sent else ""
    if sent:
        return f"<div class=rush><section class='card step'><h2>What you sent</h2>{parts['check']}{parts['apply']}</section></div>"
    return (f"<div class=rush>" + step(1, "Check your packet", flags_part(p) + parts["check"], "now" if parts["stale"] else "done")
            + step(2, "Apply on their site", posting + parts["apply"] + standing_part(), "later" if parts["stale"] else "now") + "</div>")


ANSWER_WORDS = {"sourced": "from your facts", "from you": "your answer", "gap": "needs your answer"}


def v_job(con, jid):
    j = con.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not j:
        return None
    p = con.execute("SELECT * FROM packets WHERE job_id=?", (jid,)).fetchone()
    live_packet = bool(p) and p["status"] != "closed"
    st = j["status"]
    tab, back = (("/saved", "Saved") if st in ("saved", "applied", "closed") else ("/report", "Report") if st in ("dismissed", "filtered")
                 else ("/", "Radar"))
    status = ("" if st in ("scored", "new") else f" · <span class='chip st'>{e(STATUS_WORDS.get(st, st))}</span>")
    out = [role_head(j, f"<p class=m><a href='{tab}'>← {back}</a>{status}</p>")]
    if st == "applied":
        def day(t):
            try:
                return f"{dt.datetime.fromtimestamp(t):%d %b}" if t else ""
            except (ValueError, OverflowError, OSError, TypeError):
                return ""
        stage_ = j["stage"] if j["stage"] and j["stage"] != "applied" else ""
        out.append(f"<div class='note good'><span>Applied {day(j['applied_at']) or 'on a date not kept'}"
                   + (f" · stage: {e(stage_)}" if stage_ else "") + (f" · follow up {day(j['follow_up_at'])}" if j["follow_up_at"] else "")
                   + (f"<br><span class=m>{e(j['notes'])}</span>" if j["notes"] else "") + " · <a href='/saved#applied'>change it on Saved</a></span></div>")
    out.append(card(j, lanes_map(con), True, has_packet=live_packet, here=True))
    if p:
        out.append(packet_html(con, j, p))
    if not live_packet and j["status"] == "scored":            # a saved card already offers "Build packet"
        out.append("<div class=acts>" + btn("Build packet", onclick=f"build('{e(jid)}',this)") + "<span class=m>about $0.02, under a minute</span></div>")
    if j["description"]:
        out.append(f"<details class=card><summary>Posting text</summary><pre>{e(j['description'][:12000])}</pre></details>")
    return page(j["title"], "".join(out), tab)


def v_questions(con, q):
    rows = con.execute("SELECT q.*, j.title, j.company FROM questions q LEFT JOIN jobs j ON j.id=q.job_id ORDER BY q.answer IS NOT NULL, q.created").fetchall()
    hidden = [r for r in rows if r["answer"] is None and packet.not_a_question(r["field"])]
    open_ = [r for r in rows if r["answer"] is None and r not in hidden]
    done = [r for r in rows if r["answer"] is not None]
    body = [f"<header class=ph><div class=row><h1>Questions</h1><span class=chip><span id=qcount>{len(open_)}</span> open</span></div>"
            "<p>Fields from application forms that your facts could not answer. Each answer goes into that role's packet; "
            "answers marked “asked once” fill every packet.</p></header>"]
    if hidden:
        body.append(f"<p class=m>{len(hidden)} form field{'s' if len(hidden) != 1 else ''} need nothing from you here (passwords, search boxes "
                    "and hidden fields): set a password yourself on the employer's form. Job Radar does not store passwords.</p>")
    groups = {}
    for r in open_:
        groups.setdefault((r["job_id"], r["company"], r["title"]), []).append(r)
    for (jid, company, title), rs in groups.items():
        head = " · ".join(e(x) for x in (company, title) if x) or "Asked once, for every role"
        link = f"<a class=t href='/job/{e(jid)}'>{head}</a>" if jid else f"<span class=t>{head}</span>"
        body.append(f"<section class=card><h2 style='margin:0 0 6px'>{link} <span class=chip>{len(rs)} open</span></h2>" + "".join(
            f"<div class=q-item style='padding:10px 0;border-top:1px solid var(--line)'>"
            f"<label class=t for='q-{r['id']}'>{e(r['field'])}{' <span class=chip>asked once</span>' if r['reusable'] else ''}</label>"
            f"<p class=m style='margin:2px 0 6px'>{e(r['question'])}</p><textarea id='q-{r['id']}'></textarea>"
            f"<div class=acts><button onclick='ans({r['id']},this)'>Save answer</button>"
            f"<button onclick=\"ans({r['id']},this,'Leave blank')\">Leave it blank</button></div></div>" for r in rs) + "</section>")
    if not open_:
        body.append("<p class=empty>No open questions. When a packet meets a form field your facts cannot answer, it is asked here.</p>")
    if done:
        try:
            kept = set(facts.load()["by_id"])
        except (OSError, ValueError, KeyError):
            kept = set()
        keep = lambda r: ("<span class=m>Kept as a fact</span>" if f"answer-{r['id']}" in kept else
                          f"<button onclick=\"keepFact({r['id']},this)\">Keep as a fact</button>")
        latest = list(reversed(done))[:50]
        body.append(f"<h2>Answered ({len(done)})</h2><p class=m>“Keep as a fact” adds the answer to your facts with you as its source: packets can "
                    "then cite it for any role. It is not printed on your résumé. A changed answer reaches the open packets that ask the same."
                    + (f" Showing the latest 50 of {len(done)}." if len(done) > 50 else "") + "</p>"
                    "<table><tr><th>Field</th><th>Answer</th><th>Company</th><th>Use again</th></tr>" + "".join(
            f"<tr><td>{e(r['field'])}</td><td><span class=ans-v>{e(r['answer'])}</span><details><summary class=m>Edit</summary><textarea aria-label='New answer for {e(r['field'])}'>{e(r['answer'])}</textarea>"
            f"<button onclick='ans({r['id']},this)'>Save</button></details></td><td class=m>{e(r['company'] or '')}</td><td>{keep(r)}</td></tr>"
            for r in latest) + "</table>")
    return page("Questions", "".join(body), "/questions")


def lane_group(l):
    w, on = float(l["weight"]), l["active"]
    return "Off" if not on else "In every search" if w >= 7 else "In the smaller extra search" if w >= 5 else "Not searched: weight under 5"


def v_lanes(con, q):
    body = ["<header class=ph><div class=row><h1>Lanes</h1><span class=sp style='flex:1'></span><a class=btn href='#add'>Add a lane</a></div>"
            "<p>Lanes are kinds of work, not job titles. The weight (0 to 10) decides what gets searched and how cards are ranked.</p></header>"
            "<details class=card><summary>How weights work</summary><ul>"
            "<li>7 and up: in every search.</li><li>5 to 6.75: in a smaller extra search.</li>"
            "<li>Under 5, or switched off: not searched; its cards drop down the Radar.</li>"
            "<li>What you do moves the weight: Save +0.25, I applied +0.5, “wrong kind of work” −0.5. A saved change re-ranks the cards at once.</li>"
            "<li>A lane cannot be deleted; untick “Search this lane” to switch it off.</li></ul></details>"]
    for l in db.lanes(con, active_only=False):
        n = con.execute("SELECT COUNT(*) FROM feedback WHERE lane=?", (l["id"],)).fetchone()[0]
        i = e(l["id"])
        body.append(f"<div class=card><h2 style='margin:0 0 4px'>{e(l['name'])} <span class='chip grp'>{lane_group(l)}</span></h2>"
                    f"<p class=m style='margin:0 0 8px'>" + (f"Weight moved by {n} of your saves, applications and dismissals." if n else "No feedback yet.") + "</p>"
                    f"<div class=row><label>Weight <input name=w type=number min=0 max=10 step=0.25 value='{l['weight']:.2f}' style='width:84px'></label>"
                    f"<label><input name=a type=checkbox {'checked' if l['active'] else ''}> Search this lane</label></div>"
                    f"<div class=q><label class=t for='d-{i}'>Description</label><span class=m>What the work is; Claude reads this when it scores.</span>"
                    f"<textarea id='d-{i}' name=d maxlength=600>{e(l['description'])}</textarea></div>"
                    f"<div class=q><label class=t for='p-{i}'>Search phrases</label><span class=m>What gets typed into the job search, separated by commas (up to 12).</span>"
                    f"<textarea id='p-{i}' name=p rows=2>{e(', '.join(l['phrases']))}</textarea></div>"
                    f"<div class=acts><button onclick=\"lane('{l['id']}',this)\">Save lane</button></div></div>")
    body.append("<details class=card id=add><summary>Add a lane</summary><p class=m>A kind of work you want the search to find too. "
                "Describe the work, not a title.</p>"
                "<div class=q><label class=t for=nn>Name (required)</label><input id=nn name=n maxlength=80 style='width:100%'></div>"
                "<div class=q><label class=t for=nd>Description (required)</label><span class=m>What the work is, for whom, and which of your experience shows it.</span>"
                "<textarea id=nd name=d maxlength=600></textarea></div>"
                "<div class=q><label class=t for=np>Search phrases</label><span class=m>Separated by commas, up to 12; for example: design systems designer, ui platform designer.</span>"
                "<textarea id=np name=p rows=2></textarea></div>"
                "<div class=q><label class=t for=nw>Weight</label><span class=m>6 puts it in the smaller extra search; 7 and up in every search.</span>"
                "<input id=nw name=w type=number min=0 max=10 step=0.25 value=6 style='width:84px'></div>"
                "<div class=acts><button class=p onclick='newLane(this)'>Add lane</button></div></details>")
    return page("Lanes", "".join(body), "/lanes")


PASSED = "filter_reason IS NULL OR filter_reason IN ('low fit','no lane','hard requirement','too junior')"
ON_RADAR = "fit IS NOT NULL AND filter_reason IS NULL"
SAVED = "status IN ('saved','applied')"
PERIODS = {"day": ("Today", "today"), "week": ("7 days", "in the last 7 days"), "month": ("30 days", "in the last 30 days"),
           "all": ("All", "since the start")}


def period_start(period, now=None):
    """Start of a Report period as a timestamp: today from midnight, 7 or 30 days back, or 0 for all."""
    now = now or dt.datetime.now()
    if period == "day":
        return now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return (now - dt.timedelta(days={"week": 7, "month": 30}[period])).timestamp() if period in ("week", "month") else 0.0


REASON_WORDS = {"no lane": "fits none of your lanes", "low fit": "scored under your lowest score",
                "hard requirement": "asks for something your facts do not show", "duplicate": "the same role from another source",
                "language": "needs a language you do not list", "old card": "on the Radar 21 days with nothing done",
                "title filter": "title not one of yours", "location": "outside the places you can work", "too old": "posted over 30 days ago",
                "excluded title word": "title has a word you excluded", "too junior": "too junior", "too senior": "too senior",
                "avoid-list company": "a company you avoid", "closed": "the posting closed",
                "company flood": "more than a few from one company in a search"}


def money(x):
    x = float(x or 0)
    return "$0.00" if x == 0 else "<$0.01" if x < 0.005 else f"${x:,.2f}"


def v_report(con, q):
    runs = con.execute("SELECT * FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 14").fetchall()
    month = dt.datetime.now().replace(day=1, hour=0, minute=0, second=0).timestamp()
    spend = con.execute("SELECT purpose, COUNT(*) n, SUM(cost) c FROM usage WHERE at>=? GROUP BY purpose", (month,)).fetchall()
    treg = con.execute("SELECT COALESCE(SUM(cost_treg),0) FROM runs WHERE started>=?", (month,)).fetchone()[0]
    period = q.get("p", ["all"])[0]
    period = period if period in PERIODS else "all"
    since = period_start(period)
    cnt = lambda s: con.execute(f"SELECT COUNT(*) FROM jobs WHERE ({s}) AND COALESCE(first_seen, 0)>=?", (since,)).fetchone()[0]
    try:
        th = profile.active().config()["rules"].get("fit_threshold", 6)
    except Exception:
        th = 6
    funnel = [("Found", "every job the search read", cnt("1")),
              ("Passed your rules", "right place, level, language and title", cnt(PASSED)),
              ("Reached the Radar", f"scored {th}/10 or more", cnt(ON_RADAR)),
              ("Saved", "by you", cnt(SAVED)),
              ("Packet built", "résumé and letter made", con.execute("SELECT COUNT(*) FROM packets p JOIN jobs j ON j.id=p.job_id WHERE p.status='draft' "
                                                                     "AND COALESCE(j.first_seen, 0)>=?", (since,)).fetchone()[0]),
              ("Applied", "marked “I applied”", cnt("status='applied'"))]
    total = sum(r["c"] or 0 for r in spend) + treg
    last_run = f"{dt.datetime.fromtimestamp(runs[0]['started']):%d %b %H:%M}" if runs else "none yet"
    openq = sum(1 for r in con.execute("SELECT field FROM questions WHERE answer IS NULL") if not packet.not_a_question(r[0]))
    jumps = " · ".join(f"<a href='#{k}'>{t}</a>" for k, t in (("funnel", "Funnel"), ("spend", "Spend"), ("searches", "Searches"),
                                                            ("lanes", "Lanes"), ("dropped", "Dropped"), ("not-interested", "Not interested")))
    b = [f"<header class=ph><h1>Report</h1><p class=m>{jumps}</p></header><div class=stats>"
         f"<a class='card stat' href='#spend' style='text-decoration:none;color:inherit'><span class=m>Spent this month</span><b>{money(total)}</b></a>"
         f"<a class='card stat' href='/questions' style='text-decoration:none;color:inherit'><span class=m>Open questions</span><b>{openq}</b></a>"
         f"<a class='card stat' href='#searches' style='text-decoration:none;color:inherit'><span class=m>Last search</span><b>{last_run}</b></a></div>"]
    pick = "".join(f"<a class='pill{' on' if k == period else ''}' href='/report?p={k}#funnel'{' aria-current=true' if k == period else ''}>{v[0]}</a>"
                   for k, v in PERIODS.items())
    rows_ = []
    for i, (k, what, v) in enumerate(funnel):
        prev = funnel[i - 1][2] if i else 0
        share = "" if not i else (f"{100 * v / prev:.0f}% of the step before" if prev else "")
        rows_.append(f"<tr><th scope=row style='font-weight:600;color:var(--ink)'>{k}<span class=m style='display:block;font-weight:400'>{what}</span></th>"
                     f"<td class=n>{v:,}</td><td class='n m'>{share}</td></tr>")
    b.append(f"<section class=card id=funnel><div class=row><h2 style='margin:0'>Funnel</h2><span class=sp style='flex:1'></span>"
             f"<span class=row style='gap:6px'>{pick}</span></div>"
             f"<p class=m>Jobs first found {PERIODS[period][1]}, and how far they got.</p><table>{''.join(rows_)}</table>")
    if period in ("week", "month"):
        days = con.execute(f"SELECT date(first_seen,'unixepoch','localtime') d, COUNT(*) seen, SUM({PASSED}) passed, SUM({ON_RADAR}) radar, "
                           f"SUM({SAVED}) saved, SUM(status='applied') applied FROM jobs WHERE first_seen>=? GROUP BY d ORDER BY d DESC", (since,)).fetchall()
        b.append("<h3>By day</h3><table><tr><th class=nw>Day</th><th class=n>Found</th><th class=n>Passed your rules</th><th class=n>Reached the Radar</th>"
                 "<th class=n>Saved</th><th class=n>Applied</th></tr>"
                 + "".join(f"<tr><td class=nw>{dt.date.fromisoformat(r['d']):%a %d %b}</td><td class=n>{r['seen']}</td><td class=n>{r['passed'] or 0}</td>"
                           f"<td class=n>{r['radar'] or 0}</td><td class=n>{r['saved'] or 0}</td><td class=n>{r['applied'] or 0}</td></tr>" for r in days)
                 + "</table>" + ("" if days else "<p class=m>No jobs found in this period.</p>"))
    b.append("</section>")
    names = {"packet": "Building packets (Claude)", "score": "Scoring jobs (Claude)", "facts": "Building your facts (Claude)"}
    b.append("<section class=card id=spend><h2>Spend this month</h2><table><tr><th>What</th><th class=n>Calls</th><th class=n>Cost</th></tr>" + "".join(
        f"<tr><td>{e(names.get(r['purpose'], 'Claude: ' + str(r['purpose'])))}</td><td class=n>{r['n']}</td><td class=n>{money(r['c'])}</td></tr>" for r in spend)
        + f"<tr><td>Finding jobs (Treg)</td><td class='n m'>per job</td><td class=n>{money(treg)}</td></tr>"
        f"<tr><th>Total</th><td></td><th class=n>{money(total)}</th></tr></table></section>")
    busy = [r for r in runs if r["fetched"] or r["kept"] or jl(r["errors"], [])]
    idle = len(runs) - len(busy)
    srows = []
    for r in busy:
        errs = jl(r["errors"], [])
        drop = ", ".join(f"{REASON_WORDS.get(k, k)} {v}" for k, v in jl(r["dropped"], {}).items())
        srows.append(f"<tr><td class=nw>{dt.datetime.fromtimestamp(r['started']):%a %d %b %H:%M}</td><td class=n>{r['fetched']:,}</td><td class=n>{r['new']}</td>"
                     f"<td class=n>{r['after_rules']}</td><td class=n>{r['scored']}</td><td class=n>{r['kept']}</td>"
                     f"<td class=n>{money((r['cost_llm'] or 0) + (r['cost_treg'] or 0))}</td><td class=m style='min-width:240px'>{e(drop)}</td></tr>"
                     + (f"<tr><td colspan=8 class=flag>This search stopped early: {e('; '.join(errs))[:300]}. The jobs it did not score are scored in "
                        "the next search.</td></tr>" if errs else ""))
    b.append("<section class=card id=searches><h2>Searches</h2><p class=m>Found: every job read. Not seen before: new to Job Radar. "
             "Passed your rules, then scored by Claude; the ones that fit reached the Radar.</p>"
             "<table class=searches><tr><th class=nw>Started</th><th class=n>Found</th><th class=n>Not seen<br>before</th><th class=n>Passed<br>your rules</th>"
             "<th class=n>Scored</th><th class=n>Reached<br>the Radar</th><th class=n>Cost</th><th>Why the others were dropped</th></tr>" + "".join(srows) + "</table>"
             + (f"<p class=m>{idle} more search{'es' if idle != 1 else ''} found nothing new.</p>" if idle else "")
             + ("" if runs else "<p class=m>No search has finished yet.</p>") + "</section>")
    by_lane = {}
    for r in con.execute("SELECT lane, status, COUNT(*) n FROM jobs WHERE lane IS NOT NULL GROUP BY lane, status"):
        by_lane.setdefault(r["lane"], {})[r["status"]] = r["n"]
    b.append("<section class=card id=lanes><h2>Lanes</h2><p class=m>All time. Change them on the <a href='/lanes'>Lanes</a> tab.</p>"
             "<table><tr><th>Lane</th><th class=n>Weight</th><th class=n>Open on<br>the Radar</th><th class=n>Saved or<br>applied</th><th class=n>Not<br>interested</th></tr>" + "".join(
        f"<tr><td style='min-width:180px;overflow-wrap:normal'>{e(l['name'])}</td><td class=n>{l['weight']:.2f}</td><td class=n>{by_lane.get(l['id'], {}).get('scored', 0)}</td>"
        f"<td class=n>{by_lane.get(l['id'], {}).get('saved', 0) + by_lane.get(l['id'], {}).get('applied', 0)}</td>"
        f"<td class=n>{by_lane.get(l['id'], {}).get('dismissed', 0)}</td></tr>" for l in db.lanes(con, active_only=False)) + "</table></section>")
    recent = time.time() - 14 * 86400
    where_drop = "status='filtered' AND first_seen>=? AND filter_reason NOT IN ('old card','title filter')"
    n_drop = con.execute(f"SELECT COUNT(*) FROM jobs WHERE {where_drop}", (recent,)).fetchone()[0]
    dropped = con.execute(f"SELECT * FROM jobs WHERE {where_drop} ORDER BY COALESCE(fit, 0) DESC, first_seen DESC LIMIT 80", (recent,)).fetchall()
    by_title = con.execute("SELECT COUNT(*) FROM jobs WHERE status='filtered' AND filter_reason='title filter' AND first_seen>=?", (recent,)).fetchone()[0]
    old = con.execute("SELECT * FROM jobs WHERE status='filtered' AND filter_reason='old card' ORDER BY COALESCE(fit, 0) DESC, first_seen DESC LIMIT 40").fetchall()
    n_dis = con.execute("SELECT COUNT(*) FROM jobs WHERE status='dismissed'").fetchone()[0]
    dismissed = con.execute("SELECT j.* FROM jobs j WHERE status='dismissed' ORDER BY (SELECT MAX(at) FROM feedback f WHERE f.job_id=j.id) DESC LIMIT 40").fetchall()

    def lst(rs, why):
        one = lambda r: (f"<div class='row drop' style='padding:8px 0;border-bottom:1px solid var(--line);flex-wrap:nowrap'>"
                         f"<span style='flex:1;min-width:0'><a href='/job/{e(r['id'])}'>{e(r['title'])}</a><br><span class=m>"
                         + " · ".join(e(x) for x in (r["company"], f"fit {r['fit']:.0f}" if r["fit"] is not None else "", why(r)) if x)
                         + f"</span></span><button onclick=\"fb('{e(r['id'])}','restore',this)\">Bring back</button></div>")
        first, rest = rs[:10], rs[10:]
        return "".join(one(r) for r in first) + (f"<details><summary>Show {len(rest)} more</summary>{''.join(one(r) for r in rest)}</details>" if rest else "")
    reason = lambda k: REASON_WORDS.get(k or "", k or "")
    allrs = dropped + old
    b.append(f"<section class=card id=dropped><h2>Dropped ({len(allrs)} shown of {n_drop + len(old):,})</h2>"
             "<p class=m>In the last 14 days by your rules or the score, best fit first, and cards that left the Radar after 21 days."
             + (f" Not listed: {by_title} jobs from the free boards whose titles are not yours." if by_title else "")
             + " “Bring back” puts one on the Radar (one never scored is scored in the next search). A rule that drops good roles should change: "
             "see <a href='/settings#search'>Settings</a>.</p>"
             + (lst(allrs, lambda r: reason(r["filter_reason"])) if allrs else "<p class=empty>Nothing dropped in the last 14 days.</p>") + "</section>")
    b.append(f"<section class=card id=not-interested><h2>Not interested ({len(dismissed)} shown of {n_dis:,})</h2>"
             + (lst(dismissed, lambda r: r["dismiss_reason"] or "") if dismissed else
                "<p class=empty>Nothing yet. Roles you mark “Not interested” are listed here, and can be brought back.</p>") + "</section>")
    if STATE["log"]:
        b.append("<details class=card><summary>Last log</summary><pre>" + e("\n".join(STATE["log"][-40:])) + "</pre></details>")
    return page("Report", "".join(b), "/report")


def make_handler(ctx):
    STATE["ctx"] = ctx
    """ctx: con, cfg, token, port, srv. con is None while the install has no profile (setup mode)."""
    port = ctx["port"]
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    def bg_run():
        STATE["running"], STATE["log"] = True, []
        con = db.connect()                       # its own connection: the pages and buttons do not wait for it
        try:
            job_start("search", "Searching for new jobs", pipeline.RUN_STEPS, search_estimate(con),
                      "You can keep using the other tabs. New cards appear on the Radar when it is done.")
            rid = pipeline.safe_run(con, ctx["cfg"], log=STATE["log"].append, live_check=False, step=job_step)   # step kind: search
            r = con.execute("SELECT fetched, kept, errors FROM runs ORDER BY id DESC LIMIT 1").fetchone()
            errs = jl(r["errors"], []) if r else ["the search did not start"]
            if rid is None or errs:
                finish("search", f"<b>The search had a problem:</b> {e((errs or ['see the terminal window'])[0][:200])}. <a href='/report'>Report</a>", True)
            else:
                finish("search", f"<b>Search finished:</b> {r['fetched']} jobs found, {r['kept']} new on the radar. <a href='/'>Open the Radar</a>")
        finally:
            STATE["running"] = False
            STATE.get("jobs", {}).pop("search", None)
            con.close()

    class H(BaseHTTPRequestHandler):
        def _send(self, code, body, ctype="text/html; charset=utf-8", headers=()):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("content-type", ctype)
            self.send_header("content-length", str(len(data)))
            for k, v in headers:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def _json(self, code, obj):
            return self._send(code, json.dumps(obj), "application/json")

        def _redirect(self, where):
            return self._send(303, "", "text/plain", [("location", where)])

        def log_message(self, *a):
            pass

        def _allowed(self, q=None):
            """Only this computer's browser, on this page's own address, holding this profile's key (if it has one).
            The Host check stops DNS rebinding; the key stops other accounts and pages on the machine."""
            if self.headers.get("host") not in hosts:
                return False
            token = ctx.get("token")
            if token is None:
                return True
            cookie = self.headers.get("cookie") or ""
            have = dict(c.strip().split("=", 1) for c in cookie.split(";") if "=" in c).get(f"radar_{port}")
            return have == token or (q is not None and (q.get("t") or [""])[0] == token)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            if not self._allowed(q):
                return self._send(403, "This page needs your private link. Double-click setup.command in the Job Radar folder "
                                       "to open it (or run: radar open).", "text/plain")
            token = ctx.get("token")
            if token and (q.get("t") or [""])[0] == token and not u.path.startswith("/api/"):  # first visit with the key: remember it
                return self._send(303, "", "text/plain", [("set-cookie", f"radar_{port}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000"),
                                                          ("location", u.path or "/")])
            try:
                if u.path == "/api/setup/status":
                    return self._json(200, setup.status())
                if u.path == "/api/status":
                    return self._json(200, status_json() if ctx["con"] is not None else {})
                ready = ctx["con"] is not None and setup.reviewing() is None
                if u.path.startswith("/setup"):
                    return self._redirect("/settings")
                if u.path == "/settings":
                    with LOCK:
                        return self._send(200, page("Settings", settings.page_body(ctx, q), "/settings", ready))
                titles = {"/": "Radar", "/rush": "Rush apply", "/saved": "Saved", "/questions": "Questions", "/lanes": "Lanes", "/report": "Report"}
                if not ready:   # no profile yet: every tab points to Settings
                    if u.path in titles:
                        return self._send(200, page(titles[u.path], start_here(), u.path, False))
                    return self._redirect("/settings")
                routes = {"/": v_radar, "/rush": v_rush, "/saved": v_saved, "/questions": v_questions, "/lanes": v_lanes, "/report": v_report}
                if u.path in routes or u.path.startswith("/job/"):
                    con = db.reader()                     # pages never wait for a search or a packet build
                    try:
                        b = routes[u.path](con, q) if u.path in routes else v_job(con, u.path[5:])
                    finally:
                        con.close()
                    return self._send(200, b) if b else self._send(404, not_found(), )
                if u.path.startswith("/files/"):
                    f = profile.active().documents / Path(u.path[7:]).name
                    if f.exists():
                        return self._send(200, f.read_bytes(), "application/pdf" if f.suffix == ".pdf" else "text/html; charset=utf-8")
                return self._send(404, not_found())
            except Exception as ex:
                return self._send(500, page("Something went wrong", f"<h1>Something went wrong</h1><p>{e(type(ex).__name__)}: {e(str(ex))}</p>"
                                            "<p><a href='/'>Back to the Radar</a></p>"))

        def do_POST(self):
            if self.headers.get("origin") not in {f"http://{h}" for h in hosts} or not self._allowed():
                return self._send(403, "forbidden", "text/plain")
            n = int(self.headers.get("content-length") or 0)
            if n > 60 * 1024 * 1024:
                return self._json(413, {"errors": {"_": "The upload is too large (60 MB at most)."}})
            try:
                b = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._json(400, {"errors": {"_": "bad request"}})
            try:
                if self.path == "/api/setup/start":
                    code, out = setup.start(b)
                    return self._json(code, out)
                if self.path == "/api/setup/confirm":
                    return self._json(*confirm_setup(ctx, b))
                if self.path == "/api/setup/retry":
                    return self._json(*setup.retry())
                if self.path == "/api/setup/discard":
                    code, out = setup.discard()
                    if code == 200 and ctx["con"] is not None:      # this server was serving that profile: stop it
                        out["restarting"] = True
                        threading.Timer(1.0, ctx["srv"].shutdown).start()
                    return self._json(code, out)
                if ctx["con"] is None:
                    return self._json(409, {"error": "Set up your profile in Settings first."})
                if self.path.startswith("/api/settings/"):
                    return self._json(*settings_post(ctx, self.path[len("/api/settings/"):], b))
                con, cfg = ctx["con"], ctx["cfg"]
                if self.path == "/api/run":
                    if any(j["kind"] == "search" for j in jobs_running()):
                        return self._json(409, {"error": "A search is already running. Its progress is at the top of the page."})
                    if not STATE["running"]:
                        threading.Thread(target=bg_run, daemon=True).start()
                    return self._send(200, "{}", "application/json")
                if self.path == "/api/packet":          # its own connection, outside the lock: the other tabs keep working
                    if STATE.get("jobs", {}).get("packet"):
                        return self._json(409, {"error": "Another packet is being built (see the top of the page). Try again when it is done."})
                    pc = db.connect()
                    log = []
                    try:
                        row = pc.execute("SELECT title, company FROM jobs WHERE id=?", (b["id"],)).fetchone()
                        name = f"{row['title']}, {row['company']}" if row else "this role"
                        job_start("packet", f"Building the packet: {name}", packet.PACKET_STEPS, 60,
                                  "Usually 30-60 seconds. The other tabs work meanwhile.")
                        try:
                            out = packet.build(pc, cfg, b["id"], log=log.append, pasted=b.get("pasted"),
                                               step=lambda k, d="": job_step(k, d, kind="packet"))
                        except Exception as ex:
                            finish("packet", f"<b>The packet for {e(name)} was not built:</b> {e(str(ex)[:200])}", True)
                            raise
                        finish("packet", (f"<b>Packet ready:</b> <a href='/job/{e(b['id'])}'>{e(name)}</a>" if out else
                                          f"<b>The posting for {e(name)} is closed</b>, so no packet was built. It is under Closed on the Saved tab."))
                    finally:
                        STATE.get("jobs", {}).pop("packet", None)
                        pc.close()
                    return self._send(200, json.dumps({"log": log, "closed": out is None}), "application/json")
                with LOCK:
                    if self.path == "/api/feedback":
                        d = pipeline.feedback(con, b["id"], b["action"], b.get("reason", ""))
                        hidden = None
                        if b.get("avoid") and b.get("reason") == "company":
                            hidden = settings.avoid_company(profile.active(), con, b["id"])
                            ctx["cfg"] = profile.active().config()
                        return self._send(200, json.dumps({"delta": d, "avoided": hidden}), "application/json")
                    if self.path == "/api/track":
                        pipeline.track(con, b["id"], b.get("stage"), b.get("notes"), b.get("follow_up_days"), b.get("follow_up_on"))
                        return self._send(200, "{}", "application/json")
                    if self.path == "/api/letter":
                        packet.update_letter(con, b["id"], b["text"])
                        return self._send(200, "{}", "application/json")
                    if self.path == "/api/answer/fact":
                        return self._json(200, {"id": settings.answer_to_fact(profile.active(), con, int(b["id"]))})
                    if self.path == "/api/answer":
                        packet.answer(con, int(b["id"]), b["text"])
                        return self._send(200, "{}", "application/json")
                    if self.path == "/api/lane":
                        old = con.execute("SELECT name FROM lanes WHERE id=?", (b.get("id"),)).fetchone()
                        pipeline.save_lane(con, {**b, "name": old["name"] if old else ""})
                        return self._send(200, "{}", "application/json")
                    if self.path == "/api/lane/new":
                        return self._json(200, {"id": pipeline.save_lane(con, b, new=True)})
                return self._send(404, "not found", "text/plain")
            except Exception as ex:
                msg = (str(ex) if isinstance(ex, ValueError) else "That item no longer exists. Reload the page." if isinstance(ex, KeyError)
                       else f"{type(ex).__name__}: {ex}")
                return self._json(500, {"error": msg, "errors": {"_": f"Something went wrong: {msg}"}})

    return H


PREVIEW_NOTE = ("<div class='card gap'><b>Preview</b> <span class=m>This is what a new person sees. Nothing here is real: Claude is "
                "replaced by a stand-in (the facts shown are examples, not read from your file), nothing is paid, nothing is scheduled, "
                "and everything is deleted when you close the preview's terminal window.</span></div>")


def settings_post(ctx, what, b):
    """Settings actions on the served profile."""
    p = profile.active()
    with LOCK:
        if what == "preferences":
            code, out = settings.save_preferences(p, b)
        elif what == "keys":
            code, out = settings.save_keys(p, b)
        elif what == "standing":
            code, out = settings.save_standing(p, b)
        elif what == "facts/remove":
            n, missing = settings.remove_facts(p.facts_path, {str(x) for x in b.get("remove") or []})
            code, out = (200, {"ok": True, "removed": n}) if not missing else \
                (400, {"error": f"Could not find {', '.join(missing)} in facts.toml; nothing else was changed." if not n else
                       f"Removed {n}; could not find {', '.join(missing)}."})
        elif what == "facts/confirm":
            n, missing = settings.confirm_facts(p.facts_path, {str(x) for x in b.get("ok") or []})
            code, out = (200, {"ok": True, "confirmed": n}) if not missing else \
                (400, {"error": f"Could not find {', '.join(missing)} in facts.toml." + (f" Confirmed {n}." if n else "")})
        elif what == "rebuild":
            code, out = setup.rebuild(b)
        elif what == "computer":
            code, out = settings.save_computer(p, b.get("shared"))
            ctx["cfg"] = p.config()
            ctx["token"] = _token(p, ctx["cfg"])
            out["url"] = f"/settings?t={ctx['token']}" if ctx["token"] else "/settings"
        elif what == "search":
            code, out = settings.save_search(p, b)
            ctx["cfg"] = p.config()
            if out.get("restarting"):
                if out.get("stop_background"):   # this page is the background one: stop it after answering
                    from . import __main__ as cli
                    threading.Timer(1.0, cli.service, [p, ctx["cfg"], "off"]).start()
                elif ctx.get("srv") is not None:
                    ctx["handover"] = {"con": ctx["con"], "cfg": ctx["cfg"], "token": ctx["token"], "profile": p}
                    threading.Timer(1.0, ctx["srv"].shutdown).start()
        elif what == "delete":
            def gone():          # answer first; then delete, and end this page (it may itself be the background page)
                try:
                    settings.delete_profile(p)
                finally:
                    if ctx.get("srv") is not None:
                        ctx["srv"].shutdown()
            ctx.update(con=None, token=None)
            threading.Timer(1.0, gone).start()
            return 200, {"ok": True}
        else:
            return 404, {"error": "unknown setting"}
    if what in ("preferences", "keys", "standing", "rebuild", "facts/remove", "facts/confirm"):
        ctx["cfg"] = p.config()
    return code, out


def bare(title, body):
    """A page without the radar's navigation (setup)."""
    note = PREVIEW_NOTE if setup.PREVIEW else ""
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)} · Job Radar</title><style>{CSS}{setup.SETUP_CSS}</style></head>"
            f"<body><nav><b>Job Radar</b></nav><main>{note}{body}</main></body></html>")


def _token(p, cfg):
    import os
    import secrets
    if not cfg["server"].get("require_key", True):
        return None
    p.data.mkdir(parents=True, exist_ok=True)
    tok_path = p.data / "serve_token"
    if tok_path.exists():
        return tok_path.read_text().strip()
    token = secrets.token_urlsafe(24)
    fd = os.open(tok_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)
    return token


def confirm_setup(ctx, b):
    """The person checked their profile: remove the lines they ticked, set up the daily search and the
    background page if asked, and switch this page over to their radar. The review marker goes last,
    so a failure on the way never leaves the page stuck between setup and radar."""
    import os
    import subprocess
    import sys
    from . import __main__ as cli
    p = setup.reviewing()
    if not p:
        return 409, {"error": "nothing to confirm"}
    removed = setup.remove_facts(p, [str(x) for x in b.get("remove") or []])
    setup.confirm_facts(p, [str(x) for x in b.get("ok") or []])
    profile.activate(p)
    p.load_env()
    cfg = p.config()
    con = db.connect()
    db.seed_lanes(con, cfg.get("lanes", []))
    token = _token(p, cfg)
    warnings = []
    if setup.PREVIEW:
        b = {**b, "daily": "", "background": False}
    elif os.environ.get("TREG_TOKEN") or any(cfg.get("watchlist", {}).values()):
        try:   # the first search starts at once, in its own process, so the radar is not empty for a day
            p.data.mkdir(parents=True, exist_ok=True)
            log = open(p.log_path, "a")
            subprocess.Popen([sys.executable, "-m", "radar", "--profile", p.name, "run"], cwd=str(profile.REPO),
                             env={**os.environ, "RADAR_HOME": str(profile.home())}, stdout=log, stderr=log,
                             stdin=subprocess.DEVNULL, start_new_session=True)
        except OSError as ex:
            warnings.append(f"The first search did not start ({ex}). Press 'Run search now' on your radar.")
    if b.get("daily") and sys.platform == "darwin":
        try:
            cli.schedule(p, ["schedule", str(b["daily"])])
            plist = Path.home() / f"Library/LaunchAgents/{cli._label(p, '')}.plist"
            subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
            if subprocess.run(["launchctl", "load", str(plist)], capture_output=True).returncode:
                raise RuntimeError("launchctl refused the daily search")
        except (Exception, SystemExit) as ex:
            warnings.append(f"The daily search could not be set up ({ex}). Use 'Run search now' for now.")
    background = False
    if b.get("background") and ctx.get("srv") is not None and sys.platform == "darwin":
        try:
            cli.service(p, cfg, "on")          # the background page takes this port once this one stops
            background = True
        except (Exception, SystemExit) as ex:
            warnings.append(f"The page could not move to the background ({ex}); it keeps running in this window.")
    (p.data / "setup_review").unlink(missing_ok=True)
    if background:
        ctx["handover"] = {"con": con, "cfg": cfg, "token": token, "profile": p}
        threading.Timer(1.0, ctx["srv"].shutdown).start()
        return 200, {"ok": True, "removed": removed, "restarting": True, "url": "/", "warnings": warnings}
    ctx.update(con=con, cfg=cfg, token=token)
    return 200, {"ok": True, "removed": removed, "url": "/", "warnings": warnings}


def _answers(port, seconds):
    import socket
    import time as _t
    until = _t.time() + seconds
    while _t.time() < until:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        _t.sleep(1)
    return False


def serve(con, cfg, open_browser=False, token=None):
    """Serve the radar of the active profile, or the setup page when con is None (no profile yet;
    `token` is then the setup page's own key)."""
    import errno
    port = cfg["server"]["port"]
    if con is not None:
        token = _token(profile.active(), cfg)
    ctx = {"con": con, "cfg": cfg, "token": token, "port": port, "srv": None}
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(ctx))
    except OSError as ex:
        if ex.errno == errno.EADDRINUSE:
            where = profile.active().config_path if con is not None else "radar/defaults.toml"
            raise SystemExit(f"Port {port} is in use (another Job Radar page?). Change [server] port in {where}.")
        raise
    ctx["srv"] = srv
    url = f"http://127.0.0.1:{port}/" + ("" if con is not None else "settings") + (f"?t={token}" if token else "")
    print(f"Job Radar{' for ' + profile.active().name if con is not None else ' (new: start in Settings)'}: {url}")
    if token:
        print("(open this link once; the browser then remembers the key)")
    if open_browser:
        import webbrowser
        threading.Timer(0.5, webbrowser.open, [url]).start()
    srv.serve_forever()
    srv.server_close()
    h = ctx.get("handover")
    if h:   # moved to the background: make sure the background page really answers, else keep serving here
        if _answers(port, 30):
            print("Job Radar now runs in the background. You can close this window.")
            return
        from . import __main__ as cli
        try:
            cli.service(h["profile"], h["cfg"], "off")
        except (Exception, SystemExit):
            pass
        print("The background page did not start; Job Radar keeps running in this window. Keep it open.")
        ctx.update(con=h["con"], cfg=h["cfg"], token=h["token"], handover=None)
        srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(ctx))
        ctx["srv"] = srv
        srv.serve_forever()
