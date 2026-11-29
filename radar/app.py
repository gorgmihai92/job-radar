"""Local web page for the radar: Radar, Rush, Packet, Questions, Lanes, Report.
Listens on 127.0.0.1 only."""
import datetime as dt
import html
import json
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
:root{color-scheme:light dark;--w:948px;--bg:#f7f6f3;--card:#fff;--ink:#1b1b1a;--mute:#6b6a66;--line:#e3e1dc;--acc:#2f5bd3;--on-acc:#fff;--good:#1f7a4d;--warn:#a35a00;--bad:#b3261e;--chip:#eeede9}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#201f1e;--ink:#ecebe8;--mute:#a19f9a;--line:#33322f;--acc:#7c9cff;--on-acc:#10131f;--good:#5cc28f;--warn:#e0a050;--bad:#ff8a80;--chip:#2b2a28}}
a{color:var(--acc)}section[id],[id=job]{scroll-margin-top:72px}summary{cursor:pointer}details>summary{margin-bottom:8px}
.card>h2:first-child,section.card>h2{margin-top:0}input[type=file]{max-width:100%}pre,dd,td,.t{overflow-wrap:anywhere}
.tw{overflow-x:auto}.tw td button{white-space:nowrap}.flash{border-color:var(--good)}.flash button{margin-left:8px}
a.btn{display:inline-block;background:var(--chip);border:1px solid var(--line);border-radius:8px;padding:6px 12px;color:var(--ink);text-decoration:none}
a.btn.p{background:var(--acc);border-color:var(--acc);color:var(--on-acc)}button.chip{border:1px solid var(--line);color:var(--ink);cursor:copy}
button.chip::after{content:" ⧉";color:var(--mute)}.t:hover{text-decoration:underline}button.d{color:var(--bad);border-color:var(--bad)}
.pill{display:inline-block;padding:6px 12px;border-radius:8px;background:var(--chip);color:var(--ink);text-decoration:none;font-size:14px}
.chip.st{background:none;border:1px solid var(--line)}.chip.new{background:var(--acc);color:var(--on-acc)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,system-ui,'Segoe UI',sans-serif}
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
button.p{background:var(--acc);border-color:var(--acc);color:var(--on-acc)}button:disabled{opacity:.5;cursor:not-allowed}.acts{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap}
select,input,textarea{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:6px 8px}textarea{width:100%;min-height:60px}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line)}th{color:var(--mute);font-weight:500;vertical-align:bottom}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;overflow-wrap:normal}td.nw,th.nw{white-space:nowrap;overflow-wrap:normal}.pill.on{background:var(--acc);color:var(--on-acc)}.bar{height:8px;background:var(--acc);border-radius:4px}.empty{color:var(--mute);padding:30px 0;text-align:center}
.flag{border-left:3px solid var(--bad);padding-left:10px}.gap{border-left:3px solid var(--warn);padding-left:10px}.ok{border-left:3px solid var(--good);padding-left:10px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}.stat b{display:block;font-size:22px}pre{white-space:pre-wrap;font-size:13px;color:var(--mute)}
@media (max-width:900px){nav{position:static}nav .in{flex-wrap:nowrap;overflow-x:auto}nav a,nav b,nav span{white-space:nowrap}.bar-sticky{top:0!important}}
@media (max-width:520px){dl{grid-template-columns:1fr}dt{margin-top:6px}}
"""

JS = """
async function post(u,b){let r;try{r=await fetch(u,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b||{})})}
 catch(_){alert('Job Radar is not running. Double-click setup.command in the Job Radar folder to open it again.');return null}
 if(!r.ok){const t=await r.text();let m=t;try{m=JSON.parse(t).error||t}catch(_){}alert(m);return null}return r.json()}
function flash(text,undo){try{sessionStorage.setItem('flash',JSON.stringify({text,undo}))}catch(_){}}
const UNDO={save:'unsave',dismiss:'restore',applied:'unapply',unapply:'applied',unsave:'save'};
const DONE={save:'Saved: it is on the Saved tab and in Rush apply.',dismiss:'Marked not interested: it is listed on the Report tab.',
 applied:'Marked as applied: follow-up in 10 days, on the Saved tab.',unapply:'Back on Saved, not applied.',restore:'Brought back.',unsave:'Back on the Radar.'};
async function fb(id,action,el){let reason='',avoid=false;
 if(action==='dismiss'){const s=el.parentNode.querySelector('select');reason=s.value;if(!reason){s.focus();return}
  const a=el.parentNode.querySelector('[name=avoid]');avoid=!!(a&&a.checked&&reason==='company')}
 el.disabled=true;if(await post('/api/feedback',{id,action,reason,avoid})){const c=el.closest('[data-title]');
  flash((c?c.dataset.title+': ':'')+DONE[action],UNDO[action]&&!avoid?{id,action:UNDO[action]}:null);location.reload()}else el.disabled=false}
function reason(s){const c=s.parentNode;c.querySelector('.av').hidden=s.value!=='company';c.querySelector('.dis').disabled=!s.value}
function showFlash(){let f=null;try{f=JSON.parse(sessionStorage.getItem('flash')||'null');sessionStorage.removeItem('flash')}catch(_){}
 if(!f)return;const d=document.createElement('div');d.className='card flash';d.setAttribute('role','status');d.append(f.text+' ');
 if(f.undo){const b=document.createElement('button');b.textContent='Undo';b.onclick=async()=>{b.disabled=true;if(await post('/api/feedback',f.undo))location.reload()};d.append(b)}
 const m=document.querySelector('main');m.insertBefore(d,document.getElementById('job').nextSibling)}
async function cp(el){const t=el.dataset.c;try{await navigator.clipboard.writeText(t)}catch(_){const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove()}
 const o=el.textContent;el.textContent='Copied';setTimeout(()=>el.textContent=o,1200)}
async function track(id,el){const c=el.closest('[data-job]');const b={id,notes:c.querySelector('[name=notes]').value};
 const f=c.querySelector('[name=fu]');if(f&&f.value!=='')b.follow_up_days=+f.value;el.disabled=true;if(await post('/api/track',b)){flash('Saved.');location.reload()}else el.disabled=false}
async function fu(id,days,el){el.disabled=true;if(await post('/api/track',{id,follow_up_days:days}))location.reload();else el.disabled=false}
async function stage(id,s,el){el.disabled=true;if(await post('/api/track',{id,stage:s})){flash('Stage saved: '+s+'.');location.reload()}else el.disabled=false}
async function rebuild(id,el){const t=el.closest('details').querySelector('textarea').value;if(!t.trim()){el.closest('details').querySelector('textarea').focus();return}
 el.disabled=true;el.textContent='Building…';setTimeout(watch,300);if(await post('/api/packet',{id,pasted:t}))location.reload();else{el.disabled=false;el.textContent='Build again with these'}}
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
async function build(id,el){el.disabled=true;el.textContent='Building…';setTimeout(watch,300);const r=await post('/api/packet',{id});
 if(!r){el.disabled=false;el.textContent='Build packet';return}if(r.closed)flash('The posting is closed, so no packet was built. It is under Closed on the Saved tab.');
 if(location.pathname==='/rush'||r.closed)location.reload();else location.href='/job/'+id}
async function letter(id,el){const box=el.closest('details').querySelector('textarea');el.disabled=true;el.textContent='Updating PDF…';
 if(await post('/api/letter',{id,text:box.value})){flash('Letter saved and its PDF updated.');location.reload()}else{el.disabled=false;el.textContent='Save and update PDF'}}
async function ans(id,el){const box=el.closest('.card,td').querySelector('textarea');if(!box.value.trim()){box.focus();return}
 el.disabled=true;if(await post('/api/answer',{id,text:box.value})){flash('Answer saved and added to your packets.');location.reload()}else el.disabled=false}
async function runNow(el){el.disabled=true;el.textContent='Starting…';lastKind='search';if(await post('/api/run'))setTimeout(watch,300);else{el.disabled=false;el.textContent='Run search now'}}
async function newLane(el){const c=el.closest('details');el.disabled=true;if(await post('/api/lane/new',{name:c.querySelector('[name=n]').value,description:c.querySelector('[name=d]').value,
 weight:+c.querySelector('[name=w]').value,active:true,phrases:c.querySelector('[name=p]').value.split(',').map(s=>s.trim()).filter(Boolean)})){flash('Lane added.');location.reload()}else el.disabled=false}
async function keepFact(id,el){el.disabled=true;const r=await post('/api/answer/fact',{id});el.textContent=r?'Kept as a fact':'Keep as a fact';if(!r)el.disabled=false}
async function lane(id,el){const c=el.closest('.card');el.disabled=true;if(await post('/api/lane',{id,weight:+c.querySelector('[name=w]').value,
 active:c.querySelector('[name=a]').checked,description:c.querySelector('[name=d]').value,phrases:c.querySelector('[name=p]').value.split(',').map(s=>s.trim()).filter(Boolean)}))
 {flash('Lane saved; its cards are re-ranked.');location.reload()}else el.disabled=false}
"""


def page(title, body, on="", ready=True):
    """Every tab, the same app. ready=False: no profile yet (Settings is where to start)."""
    links = [("/", "Radar"), ("/rush", "Rush apply"), ("/saved", "Saved"), ("/questions", "Questions"), ("/lanes", "Lanes"),
             ("/report", "Report"), ("/settings", "Settings")]
    nav = "".join(f'<a href="{u}" class="{"on" if u == on else ""}">{t}</a>' for u, t in links)
    run = "<span class=sp></span>" + (f"<span id=runstate>{run_state()}</span>" if ready else "")
    who = profile._active.name if ready and profile._active is not None else "new"
    note = PREVIEW_NOTE if setup.PREVIEW else (banner() if ready else "")
    body = body.replace("<table", "<div class=tw><table").replace("</table>", "</table></div>")   # wide tables scroll, not the page
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{e(title)} · Job Radar</title><style>{CSS}{setup.SETUP_CSS}</style></head>"
            f"<body><nav><div class=in><b>Job Radar</b><span class=m style='margin-right:10px'>{e(who)}</span>{nav}{run}</div></nav>"
            f"<main><div id=job role=status>{job_html() or done_html()}</div>{note}{body}</main>"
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
    return (f"<div class='card {'flag' if d.get('bad') else 'flash'}'><div class=row><span>{d['html']}</span><span class=sp style='flex:1'></span>"
            "<button onclick=\"this.closest('.card').remove()\" aria-label='Close'>×</button></div></div>")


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


def banner():
    """What needs you, on every tab: a failed or missing search, follow-ups due, facts waiting for your OK."""
    if (STATE.get("ctx") or {}).get("con") is None or not profile.active().db_path.exists():
        return ""
    con = db.reader()
    try:
        return _banner(con)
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


def _banner(con):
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
        if held:
            items.append(f"<a href='/settings#facts'>{held} fact{'s' if held != 1 else ''} wait{'' if held != 1 else 's'} for your OK</a> "
                         "(left out of résumés until then)")
    except Exception:
        return ""
    return f"<div class='card gap'>{' · '.join(items)}</div>" if items else ""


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


def card(j, lanes, full=False, queue=False, has_packet=False, here=False, new=False):
    ln = lanes.get(j["lane"], {}).get("name", j["lane"] or "")
    gaps = jl(j["gaps"], [])
    reasons = "".join(f"<option>{e(r)}</option>" for r in pipeline.DISMISS_REASONS)
    st = j["status"]
    acts = []
    jid = e(j["id"])
    if st in ("scored", "new"):
        acts.append(f"<button class=p onclick=\"fb('{jid}','save',this)\">Save</button>")
    if st == "saved" and not queue:
        if not (here and has_packet):
            acts.append(f"<a class=btn href='/job/{jid}'>Open packet</a>" if has_packet else
                        f"<button class=p onclick=\"build('{jid}',this)\">Build packet</button>")
        acts.append(f"<button onclick=\"fb('{jid}','applied',this)\">I applied</button>"
                    f"<button onclick=\"fb('{jid}','unsave',this)\" title='Not saved any more; back with the open cards'>Back to the Radar</button>")
    if st in ("scored", "new", "saved"):
        acts.append(f"<select onchange='reason(this)' aria-label='Why not interested'><option value=''>Not interested because…</option>{reasons}</select>"
                    f"<label class='av m' hidden><input type=checkbox name=avoid> also avoid {e(j['company'] or 'this company')} from now on</label>"
                    f"<button class=dis disabled onclick=\"fb('{jid}','dismiss',this)\">Not interested</button>")
    if st in ("dismissed", "filtered", "closed"):
        acts.append(f"<button onclick=\"fb('{jid}','restore',this)\">Bring back</button>")
    if pipeline.safe_url(j["url"]) and not queue:
        acts.append(f"<a class=m href='{e(pipeline.safe_url(j['url']))}' target=_blank rel=noopener>Open posting ↗</a>")
    why = j["dismiss_reason"] or j["filter_reason"] or ""
    chip = (f" <span class='chip st'>{e(STATUS_WORDS[st])}{': ' + e(why) if why and st in ('dismissed', 'filtered') else ''}</span>"
            if st in STATUS_WORDS and not queue else "")
    via = sources.source_name(j["source"] if "source" in j.keys() else "")
    where = " · ".join(e(x) for x in (j["company"], j["location"], "remote" if j["remote"] and "remote" not in str(j["location"] or "").lower() else "",
                                       j["salary"], f"via {via}" if via else "") if x)
    kind = " ".join(x for x in ((f"<span class=chip>{e(ln)}</span>" if ln else ""),
                                 (f"<span class=m>résumé: {e(j['variant'])}</span>" if j["variant"] else "")) if x)
    fit = f"<span class=fit>{j['fit']:.0f}/10</span>" if j["fit"] is not None else "<span class='fit m'>not scored yet</span>"
    newchip = " <span class='chip new'>new</span>" if new else ""
    lane_row = f"<dt>Lane</dt><dd>{kind}</dd>" if kind else ""
    missing = "<span class=m>not scored yet</span>"
    return (f"<div class=card data-title='{e(j['title'] or '')}'><div class=row><a class=t href='/job/{jid}'>{e(j['title'])}</a>"
            f"{newchip}{chip}{fit}</div>"
            f"<div class=m>{where}</div>"
            f"<dl>{lane_row}"
            f"<dt>Why it exists</dt><dd>{e(j['why_exists'] or '') or missing}</dd>"
            f"<dt>Why you fit</dt><dd>{e(j['why_fit'] or '') or missing}</dd>"
            f"<dt>Gaps</dt><dd>{e('; '.join(gaps)) or '<span class=m>none named</span>'}</dd></dl>"
            f"<p class=m style='margin:8px 0 0'>Quick read by the scorer, which can overstate. A packet checks every claim against your facts.</p>"
            f"<div class=acts>{''.join(acts)}</div></div>")


def lanes_map(con):
    return {l["id"]: l for l in db.lanes(con, active_only=False)}


def v_radar(con, q):
    lanes = lanes_map(con)
    lane = q.get("lane", [""])[0]
    rows = con.execute("SELECT * FROM jobs WHERE status='scored'" + (" AND lane=?" if lane else "") + " ORDER BY rank DESC LIMIT 100",
                       ((lane,) if lane else ())).fetchall()
    total = con.execute("SELECT COUNT(*) FROM jobs WHERE status='scored'" + (" AND lane=?" if lane else ""), ((lane,) if lane else ())).fetchone()[0]
    opts = "".join(f"<option value='{e(k)}' {'selected' if k == lane else ''}>{e(v['name'])}</option>" for k, v in lanes.items())
    shown = f"{total} open cards, best first" + (f" (the best 100 shown)" if total > len(rows) else "")
    head = (f"<div class=row style='margin-bottom:12px'><h1 style='margin:4px 0'>Radar</h1><span class=m>{shown}</span><span class=sp style='flex:1'></span>"
            f"<select onchange=\"location.href='/?lane='+this.value\" aria-label='Lane'><option value=''>All lanes</option>{opts}</select></div>")
    last = con.execute("SELECT id, started, fetched, kept, errors FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    errs = jl(last["errors"], []) if last else []
    if last:
        head += (f"<p class=m style='margin:-6px 0 12px'>Last search {dt.datetime.fromtimestamp(last['started']):%d %b %H:%M}: "
                 f"{last['fetched']} found, {last['kept']} new on the radar" + (", with a problem (see Report)" if errs else "") + ".</p>")
    busy = con.execute("SELECT 1 FROM runs WHERE finished IS NULL AND started > ?", (time.time() - 1800,)).fetchone() or STATE["running"]
    if lane and not rows:
        empty = "<p class=empty>No open cards in this lane. <a href='/'>Show all lanes</a></p>"
    elif busy:
        empty = "<p class=empty>A search is running (see the top of the page). New cards appear here when it is done.</p>"
    elif errs:
        empty = "<div class='card gap'><b>The last search had problems</b><ul>" + "".join(f"<li>{e(x)}</li>" for x in errs[:6]) + "</ul></div>"
    else:
        empty = ("<p class=empty>No open cards. Everything found so far is saved, applied to or set aside "
                 "(see <a href='/saved'>Saved</a> and <a href='/report'>Report</a>). Press “Run search now”, or wait for the daily search.</p>")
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
    out = ["<h1>Saved and applied</h1>"]
    if due:
        out.append(f"<div class='card gap'><b>Follow-ups due ({len(due)})</b><p class=m>A short, polite note to the recruiter or hiring manager. "
                   "Nothing is sent for you.</p>" + "".join(
                       f"<div class=row style='margin:8px 0'><a href='/job/{e(r['id'])}'>{e(r['title'])}</a><span class=m>{e(r['company'] or '')} · "
                       f"applied {day(r['applied_at'])}</span><span class=sp style='flex:1'></span>"
                       f"<button onclick=\"fu('{e(r['id'])}',7,this)\">Followed up: remind me in 7 days</button>"
                       f"<button onclick=\"stage('{e(r['id'])}','no reply',this)\">No reply: close it</button></div>" for r in due) + "</div>")
    out.append(f"<h2>Saved ({len(saved)})</h2>" + ("<p class=m>Work through them on <a href='/rush'>Rush apply</a>.</p>" if saved else "")
               + ("".join(card(r, lanes, has_packet=r["id"] in with_packet) for r in saved) or "<p class=empty>Nothing saved yet.</p>"))
    if closed:
        out.append(f"<h2>Closed since you saved them ({len(closed)})</h2><p class=m>The posting is gone from its board or its page "
                   "answers “not found”. If it is still open, bring it back.</p>" + "".join(
                       f"<div class=row style='margin:6px 0' data-title='{e(r['title'] or '')}'><a href='/job/{e(r['id'])}'>{e(r['title'])}</a><span class=m>{e(r['company'] or '')}"
                       f"{' · closed ' + day(r['closed_at']) if r['closed_at'] else ''}</span><button onclick=\"fb('{e(r['id'])}','restore',this)\">Bring back</button></div>" for r in closed))
    ended = [r for r in applied if (r["stage"] or "applied") in ("offer", "rejected", "no reply", "withdrew")]
    active = [r for r in applied if r not in ended]

    def tracker(r):
        st = r["stage"] or "applied"
        jid = e(r["id"])
        opts = "".join(f"<option {'selected' if x == st else ''}>{x}</option>" for x in pipeline.STAGES)
        days = max(0, round((r["follow_up_at"] - now) / 86400)) if r["follow_up_at"] and r["follow_up_at"] < 4e9 else ""
        nxt = f"follow-up {day(r['follow_up_at'])}" if r["follow_up_at"] else "no follow-up set"
        return (f"<div class=card data-job='{jid}' data-title='{e(r['title'] or '')}'><div class=row><a class=t href='/job/{jid}'>{e(r['title'])}</a>"
                f"<span class=m>{e(r['company'] or '')} · applied {day(r['applied_at']) or '(date not kept)'} · {nxt}</span></div>"
                f"<div class=acts><label>Stage <select name=stage onchange=\"stage('{jid}',this.value,this)\">{opts}</select></label>"
                f"<label>Follow up in <input name=fu type=number min=0 max=365 value='{days}' style='width:72px'> days</label>"
                "<span class=m>0 = no follow-up</span></div>"
                f"<textarea name=notes aria-label='Notes' placeholder='Notes: who you spoke to, what comes next'>{e(r['notes'] or '')}</textarea>"
                f"<div class=acts><button class=p onclick=\"track('{jid}',this)\">Save notes and follow-up</button>"
                f"<button onclick=\"fb('{jid}','unapply',this)\" title='Back to Saved'>I did not apply</button></div></div>")
    out.append(f"<h2>Applied ({len(active)})</h2><p class=m>Changing the stage saves at once.</p>" + "".join(tracker(r) for r in active))
    if not active:
        out.append("<p class=empty>No open applications.</p>")
    if ended:
        out.append(f"<details class=card><summary>Finished applications ({len(ended)}): offer, rejected, no reply, withdrew</summary>"
                   + "".join(tracker(r) for r in ended) + "</details>")
    return page("Saved", "".join(out), "/saved")


def standing_html():
    try:
        items = packet.standing(profile.active().config(), facts.load())
    except (OSError, ValueError, KeyError):
        items = []
    if not items:
        return ("<div class=card><b>Standing answers</b> <span class=m>Notice period, start date, salary and the like, set once: "
                "<a href='/settings#standing'>add them in Settings</a>.</span></div>")
    allt = "\n".join(f"{k}: {v}" for k, v in items)
    return ("<div class=card><div class=row><b>Standing answers</b><span class=m>click one to copy it</span><span class=sp style='flex:1'></span>"
            f"<button data-c='{e(allt)}' onclick='cp(this)'>Copy all</button><a class=m href='/settings#standing'>edit</a></div><div class=acts>"
            + "".join(f"<button class=chip data-c='{e(v)}' onclick='cp(this)' title='Copy'>{e(k)}: {e(v)}</button>" for k, v in items) + "</div></div>")


def v_rush(con, q):
    lanes = lanes_map(con)
    skip = [x for x in q.get("skip", [""])[0].split(",") if x][:300]
    rows = con.execute("SELECT * FROM jobs WHERE status='saved' ORDER BY rank DESC").fetchall()
    todo = [r for r in rows if r["id"] not in skip]
    if not rows:
        return page("Rush apply", "<h1>Rush apply</h1><p class=empty>No saved roles. Save some on the <a href='/'>Radar</a>.</p>", "/rush")
    if not todo:
        n = len(rows)
        return page("Rush apply", f"<h1>Rush apply</h1><p class=empty>You skipped {'the' if n == 1 else 'all'} {n} saved role{'s' if n != 1 else ''}. "
                    "<a href='/rush'>Start again</a>.</p>", "/rush")
    j = todo[0]
    p = con.execute("SELECT * FROM packets WHERE job_id=?", (j["id"],)).fetchone()
    jid = e(j["id"])
    nxt = urllib.parse.quote(",".join(skip + [j["id"]]))
    bar = [f"<div class='card row bar-sticky' style='position:sticky;top:58px;z-index:2' data-title='{e(j['title'] or '')}'>"]
    if p and p["status"] == "closed":
        p = None                                    # a closed packet: the role was brought back, so build it afresh
    if not p:
        bar.append(f"<button class=p data-key=b onclick=\"build('{jid}',this)\">Build packet (b)</button>")
    if pipeline.safe_url(j["url"]):
        bar.append(f"<a class=btn data-key=o href='{e(pipeline.safe_url(j['url']))}' target=_blank rel=noopener>Open posting (o) ↗</a>")
    bar.append(f"<button{' class=p' if p else ''} data-key=a onclick=\"fb('{jid}','applied',this)\">I applied → next (a)</button>"
               f"<a class=btn data-key=s href='/rush?skip={nxt}'>Skip for now (s)</a>"
               f"<span class=m>{len(todo)} to go{f', {len(skip)} skipped' if skip else ''}</span></div>")
    body = [f"<div class=row><h1>Rush apply</h1><span class=m>your saved roles one by one, best fit first. Nothing is submitted for you; "
            "“I applied” can be undone.</span></div>",
            "".join(bar), card(j, lanes, True, queue=True), standing_html()]
    body.append(packet_html(con, j, p) if p else
                "<p class=m>Build the packet to get the résumé, cover letter and form answers for this role (about $0.02).</p>")
    return page("Rush apply", "".join(body), "/rush")


ANSWER_WORDS = {"sourced": "from your facts", "from you": "your answer", "gap": "needs your answer"}


def packet_html(con, j, p):
    jid = e(j["id"])
    cost = f", cost ${p['cost']:.3f}" if p["cost"] else ""
    out = [f"<h2>Packet</h2><p class=m>Posting check: {e(p['live_note'] or '')}. Built {dt.datetime.fromtimestamp(p['created']):%d %b %H:%M}{cost}.</p>"]
    if p["status"] == "closed":
        return "".join(out)
    flags = jl(p["red_flags"], [])
    if flags:
        out.append("<div class=card><b>Red flags</b>" + "".join(f"<p class=flag><b>{e(f['requirement'])}</b>: {e(f['why'])}</p>" for f in flags) + "</div>")
    rp = Path(p["resume_path"] or "")
    try:
        usable = set(facts.gated(facts.load())["by_id"])
    except (OSError, ValueError, KeyError):
        usable = None
    used = jl(p["resume_facts"], [])
    cited = used + [i for c in jl(p["cover_letter"], []) if c.get("pdf", True) and not c.get("edited") for i in c.get("fact_ids", [])]
    if usable is not None and any(i not in usable for i in cited):
        out.append("<div class='card gap'><b>Your facts changed since this packet was built.</b> It uses lines that are now removed or "
                   "held. Build it again before you send it: “Build again” below (about $0.02).</div>")
    pg = p["resume_pages"] if "resume_pages" in p.keys() else None
    fit = ("fits one page" if pg == 1 else f"{pg} pages" + (" (the full CV may run longer)" if p["resume_variant"] == "full" else
           ": still too long after trimming, so check it") if pg else "page count not checked")
    out.append(f"<div class=card><b>Résumé</b> <span class=chip>{e(p['resume_variant'] or '')}</span> "
               f"<a href='/files/{e(rp.name)}' target=_blank>open {e(rp.suffix[1:].upper())} ↗</a>"
               f"<p class=m>Made word for word from {len(used)} of your facts; {fit}.</p></div>")
    cl = jl(p["cover_letter"], [])
    lp = Path(p["letter_path"]) if "letter_path" in p.keys() and p["letter_path"] else None
    link = f" <a href='/files/{e(lp.name)}' target=_blank>open {e(lp.suffix[1:].upper())} ↗</a>" if lp else ""
    inpdf = [c for c in cl if c.get("pdf", True)]          # packets built before 26 Nov 2026 put every paragraph in the PDF
    out_ = [c for c in cl if not c.get("pdf", True)]
    try:
        texts = {k: (f.get("text") or ", ".join(x for x in (f.get("title"), f.get("org")) if x)) for k, f in facts.load()["by_id"].items()}
    except (OSError, ValueError, KeyError):
        texts = {}
    n = lambda c: len(c.get("fact_ids", []))
    src = lambda c: "your words" if c.get("edited") else f"from {n(c)} fact{'s' if n(c) != 1 else ''}"
    tip = lambda c: " | ".join(texts.get(i, i) for i in c.get("fact_ids", []))
    out.append(f"<div class=card><b>Cover letter</b>{link}<p class=m>Each paragraph with the facts behind it; the PDF has the same text.</p>"
               + "".join(f"<p class={'gap' if c.get('edited') or c.get('unsourced') or not c.get('fact_ids') else 'ok'}>{e(c['text'])} <span class=m title='{e(tip(c))}'>"
                         f"[{e(src(c)) if c.get('edited') or not (c.get('unsourced') or not c.get('fact_ids')) else 'no fact behind it; it is in this older PDF'}]</span></p>"
                         for c in inpdf)
               + ("<p class=m>No paragraph had a fact behind it, so there is no PDF yet. Write the letter below.</p>" if not inpdf else "")
               + "".join(f"<p class=gap><s>{e(c['text'])}</s> <span class=m>[left out of the PDF: no fact behind it. "
                         "If it is true, copy it into the letter below.]</span></p>" for c in out_)
               + "<details><summary>Edit the letter</summary><p class=m>Leave a blank line between paragraphs. What you save is the letter; "
               "changed paragraphs count as your own words, so check them yourself.</p>"
               f"<textarea style='min-height:260px'>{e(chr(10).join(c['text'] + chr(10) for c in inpdf).strip())}</textarea>"
               f"<div class=acts><button class=p onclick=\"letter('{jid}',this)\">Save and update PDF</button></div></details></div>")
    ans = jl(p["answers"], [])
    if ans:
        allt = "\n\n".join(f"{a['field']}\n{a['answer']}" for a in ans if a.get("answer"))
        out.append("<div class=card><div class=row><b>Form answers</b><span class=sp style='flex:1'></span>"
                   + (f"<button data-c='{e(allt)}' onclick='cp(this)'>Copy all</button>" if allt else "") + "</div>" + "".join(
            f"<div class={'gap' if a['status'] == 'gap' else 'ok'} style='margin:10px 0'><b>{e(a['field'])}</b> <span class=chip>{e(ANSWER_WORDS.get(a['status'], a['status']))}</span>"
            + (f" <button data-c='{e(a['answer'])}' onclick='cp(this)'>Copy</button>" if a.get("answer") else "") + "<br>"
            + (e(a['answer']) or "<span class=m>waiting for your answer on the <a href='/questions'>Questions</a> page</span>")
            + (f"<br><span class=m>Draft with nothing behind it, not used: <s>{e(a['draft'])}</s></span>" if a.get("draft") else "")
            + "</div>" for a in ans) + "</div>")
    fields = jl(p["fields"], [])
    if fields:
        out.append("<details class=card><summary>All form fields recorded (" + str(len(fields)) + ")</summary><ul>" + "".join(
            f"<li>{e(f['label'])}{' *' if f.get('required') else ''} <span class=m>{e(f.get('type', ''))}</span></li>" for f in fields) + "</ul></details>")
    out.append(f"<div class=acts><button onclick=\"if(confirm('Build this packet again? About $0.02. An edited letter is kept.'))build('{jid}',this)\">Build again</button></div>")
    out.append(("<details class=card" + (" open" if not fields else "") + "><summary>" + ("The form could not be read: paste its questions"
                if not fields else "Paste the form's questions instead") + "</summary><p class=m>Copy the questions from the application form, "
                "one per line (a * at the end means required). The packet is built again with them, about $0.02.</p>"
                f"<textarea name=pasted style='min-height:120px'></textarea><div class=acts><button onclick=\"rebuild('{jid}',this)\">Build again with these</button></div></details>"))
    out.append("<p class=m>Nothing is submitted for you. Open the posting, paste what you want, and press “I applied”.</p>")
    return "".join(out)


def v_job(con, jid):
    j = con.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    if not j:
        return None
    p = con.execute("SELECT * FROM packets WHERE job_id=?", (jid,)).fetchone()
    live_packet = bool(p) and p["status"] != "closed"
    st = j["status"]
    tab, back = (("/saved", "Saved") if st in ("saved", "applied", "closed") else ("/report", "Report") if st in ("dismissed", "filtered")
                 else ("/", "Radar"))
    out = [f"<p class=m style='margin:0 0 10px'><a href='{tab}'>← {back}</a></p>"]
    if st == "applied":
        def day(t):
            try:
                return f"{dt.datetime.fromtimestamp(t):%d %b}" if t else ""
            except (ValueError, OverflowError, OSError, TypeError):
                return ""
        out.append(f"<div class='card ok'>Applied {day(j['applied_at']) or ''} · {e(j['stage'] or 'applied')}"
                   + (f" · follow-up {day(j['follow_up_at'])}" if j["follow_up_at"] else "")
                   + (f"<br><span class=m>{e(j['notes'])}</span>" if j["notes"] else "") + " · <a href='/saved'>change it on Saved</a></div>")
    out.append(card(j, lanes_map(con), True, has_packet=live_packet, here=True))
    if p:
        out.append(packet_html(con, j, p))
    if not live_packet and j["status"] == "scored":            # a saved card already offers "Build packet"
        out.append(f"<button class=p onclick=\"build('{e(jid)}',this)\">Build packet</button>")
    if j["description"]:
        out.append(f"<details class=card><summary>Posting text</summary><pre>{e(j['description'][:12000])}</pre></details>")
    return page(j["title"], "".join(out), tab)


def v_questions(con, q):
    rows = con.execute("SELECT q.*, j.title, j.company FROM questions q LEFT JOIN jobs j ON j.id=q.job_id ORDER BY q.answer IS NOT NULL, q.created").fetchall()
    open_ = [r for r in rows if r["answer"] is None]
    done = [r for r in rows if r["answer"] is not None]
    body = [f"<h1>Questions</h1><p class=m>{len(open_)} open. Answers go straight into the packets; ones marked “asked once” fill every packet.</p>"]
    for r in open_:
        body.append(f"<div class=card><div class=m>{e(r['company'] or '')} · {e(r['title'] or '')}{' · asked once' if r['reusable'] else ''}</div>"
                    f"<p><b>{e(r['field'])}</b>: {e(r['question'])}</p><textarea aria-label='Your answer'></textarea>"
                    f"<div class=acts><button class=p onclick='ans({r['id']},this)'>Save answer</button></div></div>")
    if not open_:
        body.append("<p class=empty>No open questions.</p>")
    if done:
        try:
            kept = set(facts.load()["by_id"])
        except (OSError, ValueError, KeyError):
            kept = set()
        keep = lambda r: ("<span class=m>kept as a fact</span>" if f"answer-{r['id']}" in kept else
                          f"<button onclick=\"keepFact({r['id']},this)\" title='Add it to your facts, so packets can use it for other roles too'>Keep as a fact</button>")
        body.append("<h2>Answered</h2><table><tr><th>Field</th><th>Answer</th><th>Role</th><th></th></tr>" + "".join(
            f"<tr><td>{e(r['field'])}</td><td>{e(r['answer'])}<details><summary class=m>Edit</summary><textarea aria-label='New answer'>{e(r['answer'])}</textarea>"
            f"<button class=p onclick='ans({r['id']},this)'>Save</button></details></td><td class=m>{e(r['company'] or '')}</td><td>{keep(r)}</td></tr>"
            for r in done[-50:]) + "</table><p class=m>“Keep as a fact” adds the answer to your facts with you as its source: "
            "packets can then cite it for any role. It is not printed on your résumé. A changed answer reaches the open packets that ask the same.</p>")
    return page("Questions", "".join(body), "/questions")


def v_lanes(con, q):
    body = ["<h1>Lanes</h1><p class=m>Kinds of work, not titles. Each search describes your strong lanes (weight 7 and up) and, "
            "in a smaller extra search, the middle ones (5 to 7), with their search phrases. Weights (0–10) also rank the cards, at once when you save, "
            "and move with your feedback: save +0.25, applied +0.5, “wrong kind of work” −0.5. An inactive lane is not searched and its cards sink.</p>"]
    for l in db.lanes(con, active_only=False):
        n = con.execute("SELECT COUNT(*) FROM feedback WHERE lane=?", (l["id"],)).fetchone()[0]
        body.append(f"<div class=card><div class=row><b>{e(l['name'])}</b><span class=m>{n} choice{'s' if n != 1 else ''} from you</span>"
                    f"<label class=fit>weight <input name=w type=number min=0 max=10 step=0.25 value='{l['weight']:.2f}' style='width:80px'></label>"
                    f"<label><input name=a type=checkbox {'checked' if l['active'] else ''}> active</label></div>"
                    f"<p class=m>Description</p><textarea name=d>{e(l['description'])}</textarea>"
                    f"<p class=m>Search phrases (comma separated)</p><input name=p style='width:100%' value='{e(', '.join(l['phrases']))}'>"
                    f"<div class=acts><button onclick=\"lane('{l['id']}',this)\">Save lane</button></div></div>")
    body.append("<details class=card><summary>Add a lane</summary><p class=m>A kind of work you want the search to find too. "
                "Describe the work, not a title; the scorer reads this description.</p>"
                "<p class=m>Name</p><input name=n style='width:100%' placeholder='e.g. Design systems for complex products'>"
                "<p class=m>Description</p><textarea name=d placeholder='What the work is, for whom, and which of your experience shows it'></textarea>"
                "<p class=m>Search phrases (comma separated)</p><input name=p style='width:100%' placeholder='design systems designer, ui platform designer'>"
                "<label class=fit>weight <input name=w type=number min=0 max=10 step=0.25 value=6 style='width:80px'></label>"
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


def v_report(con, q):
    runs = con.execute("SELECT * FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 14").fetchall()
    month = dt.datetime.now().replace(day=1, hour=0, minute=0, second=0).timestamp()
    spend = con.execute("SELECT purpose, COUNT(*) n, SUM(cost) c FROM usage WHERE at>=? GROUP BY purpose", (month,)).fetchall()
    treg = con.execute("SELECT COALESCE(SUM(cost_treg),0) FROM runs WHERE started>=?", (month,)).fetchone()[0]
    period = q.get("p", ["all"])[0]
    period = period if period in PERIODS else "all"
    since = period_start(period)
    cnt = lambda s: con.execute(f"SELECT COUNT(*) FROM jobs WHERE ({s}) AND COALESCE(first_seen, 0)>=?", (since,)).fetchone()[0]
    funnel = [("Seen", cnt("1")), ("Passed rules", cnt(PASSED)), ("On the radar", cnt(ON_RADAR)), ("Saved", cnt(SAVED)),
              ("Packets", con.execute("SELECT COUNT(*) FROM packets p JOIN jobs j ON j.id=p.job_id WHERE p.status='draft' AND COALESCE(j.first_seen, 0)>=?",
                                      (since,)).fetchone()[0]), ("Applied", cnt("status='applied'"))]
    top = max(1, funnel[0][1])
    total = sum(r["c"] or 0 for r in spend) + treg
    last_run = f"{dt.datetime.fromtimestamp(runs[0]['started']):%d %b %H:%M}" if runs else "none yet"
    b = [f"<h1>Report</h1><div class=stats>"
         f"<div class='card stat'><span class=m>Spent this month</span><b>${total:.3f}</b></div>"
         f"<div class='card stat'><span class=m>Open questions</span><b>{con.execute('SELECT COUNT(*) FROM questions WHERE answer IS NULL').fetchone()[0]}</b></div>"
         f"<div class='card stat'><span class=m>Last search</span><b>{last_run}</b></div>"]
    pick = "".join(f"<a class='pill{' on' if k == period else ''}' href='/report?p={k}'{' aria-current=true' if k == period else ''}>{v[0]}</a>"
                   for k, v in PERIODS.items())
    b.append(f"</div><div class=row style='margin-top:28px'><h2 style='margin:0'>Funnel</h2><span class=sp style='flex:1'></span>"
             f"<span class=row style='gap:6px'>{pick}</span></div>"
             f"<p class=m>Jobs first found {PERIODS[period][1]}, and how far they got.</p><table>" + "".join(
        f"<tr><td style='width:140px'>{k}</td><td>{f"<div class=bar style='width:{max(1, 100 * v / top):.1f}%'></div>" if v else ''}</td><td class=n style='width:60px'>{v}</td></tr>" for k, v in funnel) + "</table>")
    if period in ("week", "month"):
        days = con.execute(f"SELECT date(first_seen,'unixepoch','localtime') d, COUNT(*) seen, SUM({PASSED}) passed, SUM({ON_RADAR}) radar, "
                           f"SUM({SAVED}) saved, SUM(status='applied') applied FROM jobs WHERE first_seen>=? GROUP BY d ORDER BY d DESC", (since,)).fetchall()
        b.append("<h3 class=m style='margin:18px 0 4px;font-weight:500'>By day</h3><div class=tw><table><tr><th class=nw>Day</th><th class=n>Seen</th><th class=n>Passed rules</th><th class=n>On the radar</th><th class=n>Saved</th><th class=n>Applied</th></tr>"
                 + "".join(f"<tr><td class=nw>{dt.date.fromisoformat(r['d']):%a %d %b}</td><td class=n>{r['seen']}</td><td class=n>{r['passed'] or 0}</td>"
                           f"<td class=n>{r['radar'] or 0}</td><td class=n>{r['saved'] or 0}</td><td class=n>{r['applied'] or 0}</td></tr>" for r in days)
                 + "</table></div>" + ("" if days else "<p class=m>No jobs found in this period.</p>"))
    b.append("<h2>Spend this month</h2><table><tr><th>What</th><th class=n>Calls</th><th class=n>USD</th></tr>" + "".join(
        f"<tr><td>Claude: {e(r['purpose'])}</td><td class=n>{r['n']}</td><td class=n>{(r['c'] or 0):.4f}</td></tr>" for r in spend)
        + f"<tr><td>Treg job results</td><td class=n></td><td class=n>{treg:.4f}</td></tr></table>")
    b.append("<h2>Searches</h2><div class=tw><table><tr><th class=nw>Started</th><th class=n>Fetched</th><th class=n>New</th><th class=n>Passed<br>rules</th><th class=n>Scored</th><th class=n>Kept</th><th class=n>USD</th><th>Dropped</th></tr>" + "".join(
        f"<tr><td class=nw>{dt.datetime.fromtimestamp(r['started']):%a %d %b %H:%M}</td><td class=n>{r['fetched']}</td><td class=n>{r['new']}</td><td class=n>{r['after_rules']}</td>"
        f"<td class=n>{r['scored']}</td><td class=n>{r['kept']}</td><td class=n>{(r['cost_llm'] or 0) + (r['cost_treg'] or 0):.4f}</td>"
        f"<td class=m style='min-width:240px'>{e(', '.join(f'{k} {v}' for k, v in jl(r['dropped'], {}).items()))}{' · errors: ' + e('; '.join(jl(r['errors'], []))) if jl(r['errors'], []) else ''}</td></tr>" for r in runs) + "</table></div>"
        + ("" if runs else "<p class=m>No search has finished yet.</p>"))
    by_lane = {}
    for r in con.execute("SELECT lane, status, COUNT(*) n FROM jobs WHERE lane IS NOT NULL GROUP BY lane, status"):
        by_lane.setdefault(r["lane"], {})[r["status"]] = r["n"]
    b.append("<h2>Lanes</h2><div class=tw><table><tr><th>Lane</th><th class=n>Weight</th><th class=n>On radar</th><th class=n>Saved</th><th class=n>Dismissed</th></tr>" + "".join(
        f"<tr><td style='min-width:180px;overflow-wrap:normal'>{e(l['name'])}</td><td class=n>{l['weight']:.2f}</td><td class=n>{by_lane.get(l['id'], {}).get('scored', 0)}</td>"
        f"<td class=n>{by_lane.get(l['id'], {}).get('saved', 0) + by_lane.get(l['id'], {}).get('applied', 0)}</td>"
        f"<td class=n>{by_lane.get(l['id'], {}).get('dismissed', 0)}</td></tr>" for l in db.lanes(con, active_only=False)) + "</table></div>")
    recent = time.time() - 14 * 86400
    dropped = con.execute("SELECT * FROM jobs WHERE status='filtered' AND first_seen>=? AND filter_reason NOT IN ('old card','title filter') "
                          "ORDER BY COALESCE(fit, 0) DESC, first_seen DESC LIMIT 80", (recent,)).fetchall()
    by_title = con.execute("SELECT COUNT(*) FROM jobs WHERE status='filtered' AND filter_reason='title filter' AND first_seen>=?", (recent,)).fetchone()[0]
    dropped += con.execute("SELECT * FROM jobs WHERE status='filtered' AND filter_reason='old card' "
                           "ORDER BY COALESCE(fit, 0) DESC, first_seen DESC LIMIT 40").fetchall()
    dismissed = con.execute("SELECT j.* FROM jobs j WHERE status='dismissed' ORDER BY (SELECT MAX(at) FROM feedback f WHERE f.job_id=j.id) DESC LIMIT 40").fetchall()

    def rows(rs, why):
        fit = lambda r: "" if r["fit"] is None else f"{r['fit']:.0f}"
        return "".join(f"<tr><td style='min-width:180px;overflow-wrap:normal'><a href='/job/{e(r['id'])}'>{e(r['title'])}</a></td><td style='min-width:110px'>{e(r['company'] or '')}</td>"
                       f"<td class=n>{fit(r)}</td><td class=m style='min-width:160px'>{e(why(r) or '')}</td>"
                       f"<td><button onclick=\"fb('{e(r['id'])}','restore',this)\">Bring back</button></td></tr>" for r in rs)
    head = "<div class=tw><table><tr><th>Role</th><th>Company</th><th class=n>Fit</th><th>Why</th><th></th></tr>"
    b.append(f"<h2>Dropped ({len(dropped)})</h2><p class=m>In the last 14 days, and cards that left the radar after 21 days."
             + (f" Not listed: {by_title} jobs from the free boards whose titles are not yours (title filter)." if by_title else "") + "</p><p class=m>By the rules or the scorer, best fit first. "
             "“Bring back” puts it on the radar (one the scorer never saw is scored in the next search). Check these now and then: "
             "a rule that drops good roles should change.</p>"
             + (head + rows(dropped, lambda r: r["filter_reason"]) + "</table></div>" if dropped else "<p class=m>None.</p>"))
    b.append(f"<h2>Not interested ({len(dismissed)})</h2>"
             + (head + rows(dismissed, lambda r: r["dismiss_reason"]) + "</table></div>" if dismissed else "<p class=m>None.</p>"))
    if STATE["log"]:
        b.append("<h2>Last log</h2><pre>" + e("\n".join(STATE["log"][-40:])) + "</pre>")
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
                        if b.get("avoid") and b.get("reason") == "company":
                            settings.avoid_company(profile.active(), con, b["id"])
                            ctx["cfg"] = profile.active().config()
                        return self._send(200, json.dumps({"delta": d}), "application/json")
                    if self.path == "/api/track":
                        pipeline.track(con, b["id"], b.get("stage"), b.get("notes"), b.get("follow_up_days"))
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
