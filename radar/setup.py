"""The setup page: a new person builds their profile in the browser instead of the terminal.

/setup          the form: name, CV and LinkedIn upload, keys, the questions
/setup/progress drafting -> checking -> lanes, live; a failed build can be retried without paying twice
/setup/review   every fact with its source, the TO CONFIRM list, what the check changed, lines to remove,
                daily search and background options, or start over
Only while this install has no finished profile, or while the profile it just made waits for review.
"""
import base64
import html
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import tomllib
import unicodedata
from pathlib import Path

from . import facts as facts_mod, onboard, profile

e = html.escape
MAX_FILE = 15 * 1024 * 1024
MAX_TOTAL = 22 * 1024 * 1024        # the Claude API takes about 32 MB per request; the files go base64-encoded
PORT = None                          # set by setup mode: the new profile keeps this port
TOKEN = None                         # set by setup mode: the setup page's own key
PREVIEW = False                      # `radar preview-setup`: a throwaway folder, Claude stubbed, nothing scheduled
LOCK = threading.Lock()
JOB = {"running": False, "lines": [], "done": False, "error": None, "name": None, "retry": None}

SETUP_CSS = """
.q{margin:0 0 18px}.q label.t{display:block;font-weight:600;margin-bottom:4px}.q .m{display:block;margin-bottom:6px}
.q input[type=text],.q input[type=password],.q textarea{width:100%}.opts{display:flex;gap:14px;flex-wrap:wrap}
.opts label{display:flex;gap:6px;align-items:center;font-weight:400}.err{color:var(--bad);font-size:13px;display:block;margin-top:4px}
.steps{list-style:none;padding:0}.steps li{padding:4px 0}.fact{display:block;padding:8px 0;border-bottom:1px solid var(--line)}
.fact label{display:flex;gap:10px;align-items:baseline}.fact:has([name=remove]:checked) label span{text-decoration:line-through;color:var(--bad)}.fact .meta{margin:2px 0 0 26px;display:flex;gap:8px;flex-wrap:wrap;align-items:baseline}
.fact .chip{white-space:nowrap}.fact .src{overflow-wrap:anywhere}.role{font-weight:600;margin-top:10px}
.chip.warn{background:none;border:1px solid var(--warn);color:var(--warn)}.card>h3:first-child{margin-top:0}
.q .gl{display:block;font-weight:600;margin-bottom:4px}#held .opts{margin:6px 0 0}#held .fact:has([data-a=remove]:checked)>span{text-decoration:line-through;color:var(--bad)}
.rmbar{position:sticky;bottom:0;z-index:1;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px;
margin:12px 0 0;display:flex;gap:10px;align-items:center;flex-wrap:wrap}.rmbar .err{flex-basis:100%;margin:0}.rmbar .err:empty{display:none}
"""

FORM_JS = """
const toB64 = f => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.split(',')[1]); r.onerror = no; r.readAsDataURL(f); });
function showErrors(errs) {
  for (const [k, v] of Object.entries(errs)) { (document.getElementById('err-' + k) || document.getElementById('err-_')).textContent = v; }
  const first = [...document.querySelectorAll('.err')].find(x => x.textContent); if (first) first.scrollIntoView({block: 'center'});
}
async function submitSetup(btn) {
  if (btn.disabled) return;
  btn.disabled = true; btn.textContent = 'Uploading…';
  const reset = () => { btn.disabled = false; btn.textContent = 'Build my profile'; };
  const f = document.getElementById('setup'); document.querySelectorAll('.err').forEach(x => x.textContent = '');
  const picked = [...f.elements.cv.files].slice(0, 1).map(x => ['cv', x]).concat([...f.elements.linkedin.files].map(x => ['linkedin', x]));
  const total = picked.reduce((s, [, x]) => s + x.size, 0);
  if (total > MAX_TOTAL) { showErrors({linkedin: 'Your documents are too large together (22 MB at most). Use fewer or smaller files.'}); reset(); return; }
  const files = [];
  try { for (const [field, file] of picked) files.push({field, name: file.name, size: file.size, data: await toB64(file)}); }
  catch (_) { showErrors({cv: 'Could not read the file. Try again.'}); reset(); return; }
  const levels = [...f.querySelectorAll('[name=seniority]:checked')].map(x => x.value).join(', ');
  const body = {first_name: f.first_name.value, files, shared_computer: f.shared_computer.checked,
    keys: {ANTHROPIC_API_KEY: f.anthropic.value.trim(), TREG_TOKEN: f.treg.value.trim()},
    answers: {based_in: f.based_in.value, remote: (f.querySelector('[name=remote]:checked') || {}).value || '',
      relocate_to: f.relocate_to.value, work_rights: f.work_rights.value, languages: f.languages.value,
      seniority: levels, interests: f.interests.value, avoid: f.avoid.value}};
  let r, out;
  try { r = await fetch('/api/setup/start', {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)}); }
  catch (_) { showErrors({_: 'Job Radar is not running. Double-click setup.command again, then press Build.'}); reset(); return; }
  out = await r.json().catch(() => ({errors: {_: 'Something went wrong in Job Radar (see its terminal window).'}}));
  if (r.ok) { location.href = '/settings'; return; }
  showErrors(out.errors || {_: 'Something went wrong.'}); reset();
}
"""

PROGRESS_JS = """
let misses = 0;
const esc = s => String(s).replace(/[<>&]/g, c => ({'<': '&lt;', '>': '&gt;', '&': '&amp;'}[c]));
async function retry(btn) {
  btn.disabled = true;
  let r;
  try { r = await fetch('/api/setup/retry', {method: 'POST', headers: {'content-type': 'application/json'}, body: '{}'}); }
  catch (_) { document.getElementById('state').textContent = 'Job Radar is not running. Double-click setup.command again.'; return; }
  if (r.ok) { document.getElementById('state').textContent = 'Working…'; setTimeout(poll, 800); return; }
  const out = await r.json().catch(() => ({}));
  document.getElementById('state').innerHTML = esc(out.error || 'Could not retry.') + ' <a href="/settings?form=1">Back to the form</a>';
}
async function poll() {
  let s;
  try { s = await (await fetch('/api/setup/status', {cache: 'no-store'})).json(); misses = 0; }
  catch (_) { if (++misses > 3) document.getElementById('state').textContent = 'Job Radar is not answering. If you closed its window, double-click setup.command again.'; setTimeout(poll, 3000); return; }
  document.getElementById('log').innerHTML = s.lines.map(l => '<li>' + esc(l) + '</li>').join('');
  if (s.done) { location.href = '/settings'; return; }
  if (s.error) {
    document.getElementById('state').innerHTML = '<span class=err>' + esc(s.error) + '</span>' +
      (s.can_retry ? ' <button class=p onclick="retry(this)">Try again</button> <span class=m>(what was already paid for is reused)</span>' : '') +
      ' <a href="/settings?form=1">Back to the form</a>';
    return;
  }
  if (!s.running) { location.href = '/settings'; return; }
  setTimeout(poll, 1500);
}
poll();
"""

REVIEW_JS = """
const rvEsc = s => String(s).replace(/[<>&"]/g, c => ({'<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;'}[c]));
const byVal = (sel, id) => [...document.querySelectorAll(sel)].filter(x => x.value === id);
function rvNote(btn, text) { const s = btn.parentNode.querySelector('.saved'); if (s) s.textContent = text; }
function heldChoices() {
  const out = {ok: [], remove: []};
  document.querySelectorAll('#held input[data-a]:checked').forEach(x => out[x.dataset.a].push(x.value));
  return out;
}
async function rvPost(url, body, err) {
  let r;
  try { r = await fetch(url, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)}); }
  catch (_) { err.textContent = 'Job Radar is not running. Double-click setup.command again.'; return null; }
  const out = await r.json().catch(() => ({error: 'Something went wrong in Job Radar (see its terminal window).'}));
  if (!r.ok) { err.textContent = out.error || Object.values(out.errors || {}).join(' ') || 'Could not save.'; return null; }
  return out;
}
async function confirmSetup(btn) {
  const err = document.getElementById('err-setup'), label = btn.textContent; err.textContent = '';
  const ch = heldChoices();
  const remove = [...document.querySelectorAll('[name=remove]:checked')].map(x => x.value).concat(ch.remove), ok = ch.ok;
  if (remove.length && !confirm('Remove the ' + remove.length + ' line(s) you marked from your facts? Lines under a removed role go too.')) return;
  const daily = document.getElementById('daily') && document.getElementById('daily').checked ? (document.getElementById('time').value || '08:00') : '';
  const background = !!(document.getElementById('bg') && document.getElementById('bg').checked);
  btn.disabled = true; btn.textContent = 'Saving…';
  const out = await rvPost('/api/setup/confirm', {remove, ok, daily, background}, err);
  if (!out) { btn.disabled = false; btn.textContent = label; return; }
  const warn = out.warnings && out.warnings.length ? '<p class="card gap">' + rvEsc(out.warnings.join(' ')) + '</p>' : '';
  if (out.restarting) {
    document.querySelector('main').innerHTML = '<h1>Moving to the background…</h1>' + warn + '<p>Your radar opens here in a few seconds. Keep the terminal window open until it says you can close it.</p>';
    const until = Date.now() + 45000;
    const wait = async () => {
      try { const x = await fetch(out.url || '/', {cache: 'no-store'}); if (x.ok) { if (!warn) location.href = out.url || '/'; else document.querySelector('main').insertAdjacentHTML('beforeend', '<p><a href="' + rvEsc(out.url || '/') + '">Open my radar</a></p>'); return; } } catch (_) {}
      if (Date.now() > until) { document.querySelector('main').innerHTML = '<h1>Your radar did not start</h1><p>Double-click setup.command in the Job Radar folder to open it.</p>'; return; }
      setTimeout(wait, 2000);
    };
    setTimeout(wait, 4000); return;
  }
  if (warn) { document.querySelector('main').innerHTML = '<h1>Your radar is ready</h1>' + warn + '<p><a href="' + rvEsc(out.url || '/') + '">Open my radar</a></p>'; return; }
  location.href = out.url || '/';
}
async function startOver(btn) {
  if (!confirm('Delete this profile (your uploaded files, keys and the drafted facts) and start the setup again?')) return;
  const err = document.getElementById('err-setup'); err.textContent = '';
  btn.disabled = true;
  const out = await rvPost('/api/setup/discard', {}, err);
  if (!out) { btn.disabled = false; return; }
  if (out.restarting) { document.querySelector('main').innerHTML = '<h1>Profile deleted</h1><p>Double-click setup.command to start the setup again.</p>'; return; }
  location.href = '/settings';
}
function ticked() {
  const n = document.querySelectorAll('[name=remove]:checked').length, b = document.getElementById('rmbtn'), c = document.getElementById('rmcount');
  if (b) b.disabled = !n;
  if (c) c.textContent = n ? n + (n === 1 ? ' line ticked' : ' lines ticked') : 'No lines ticked';
}
function confirmed(id) {                 // the line is used now: its row and its waiting badges go
  byVal('#held input[data-a]', id).forEach(x => x.closest('.fact').remove());
  byVal('input[name=remove]', id).forEach(x => x.closest('.fact').querySelectorAll('.chip.warn').forEach(c => c.remove()));
  (KIDS[id] || []).forEach(k => byVal('input[name=remove]', k).forEach(x =>
    x.closest('.fact').querySelectorAll('.chip.warn').forEach(c => { if (c.textContent.includes('the line above it is held')) c.remove(); })));
}
function dropFact(id) {                  // the line and every line under it are gone from the file
  byVal('#held input[data-a]', id).forEach(x => x.closest('.fact').remove());
  byVal('input[name=remove]', id).forEach(x => (x.closest('.role') || x.closest('.fact')).remove());
  (KIDS[id] || []).forEach(dropFact);
}
function refreshFacts() {
  const n = document.querySelectorAll('input[name=remove]').length, h = document.querySelectorAll('#held input[data-a=ok]').length;
  document.querySelectorAll('.nfacts').forEach(x => x.textContent = n);
  const words = h + (h === 1 ? ' fact waits' : ' facts wait') + ' for your OK';
  const t = document.getElementById('held-n');
  if (t) t.textContent = h ? words : 'No facts wait for your OK';
  if (!h) ['held-why', 'held-btn'].forEach(i => { const x = document.getElementById(i); if (x) x.hidden = true; });
  document.querySelectorAll('a[href="/settings#facts"]').forEach(a => {      // the notice under the navigation
    if (a.closest('section')) return;
    if (h) { a.textContent = words; return; }
    const nx = a.nextSibling; if (nx && nx.nodeType === 3) nx.remove(); a.remove();
  });
  ticked();
}
async function answerHeld(btn) {
  const err = document.getElementById('err-held'); err.textContent = ''; rvNote(btn, '');
  const {ok, remove} = heldChoices();
  if (!ok.length && !remove.length) { err.textContent = 'Choose “Right: use it” or “Wrong: remove it” on a line first.'; return; }
  btn.disabled = true;
  const done = [];
  if (ok.length) {
    if (!await rvPost('/api/settings/facts/confirm', {ok}, err)) { btn.disabled = false; return; }
    ok.forEach(confirmed); done.push(ok.length + ' now used');
  }
  if (remove.length) {
    const out = await rvPost('/api/settings/facts/remove', {remove}, err);
    if (!out) { btn.disabled = false; refreshFacts(); return; }
    remove.forEach(dropFact); done.push(out.removed + ' removed');
  }
  btn.disabled = false; refreshFacts(); rvNote(btn, 'Saved: ' + done.join(', ') + '.');
}
async function removeLines(btn) {
  const err = document.getElementById('err-remove'); err.textContent = ''; rvNote(btn, '');
  const remove = [...document.querySelectorAll('[name=remove]:checked')].map(x => x.value);
  if (!remove.length) { err.textContent = 'Tick the lines to remove first.'; return; }
  if (!confirm('Remove ' + remove.length + ' line(s) from your facts? Lines under them go too.')) return;
  btn.disabled = true;
  const out = await rvPost('/api/settings/facts/remove', {remove}, err);
  if (!out) { ticked(); return; }
  remove.forEach(dropFact); refreshFacts();
  rvNote(btn, 'Removed ' + out.removed + (out.removed === 1 ? ' line.' : ' lines.'));
}
"""

INTRO = """<h1>Set up your Job Radar</h1>
<p>Job Radar searches every day for jobs that fit the kinds of work you do, scores them, and builds a résumé and cover
letter for the ones you pick, using only facts from your CV. It runs on this computer; your CV and keys stay here,
except what is sent to Claude (Anthropic) to read your CV and score jobs, and to Treg for the job search.</p>
<p class=m>Setting up takes 2-3 minutes of your time, about 1-2 minutes of waiting, and about $0.25 of your Anthropic credit (once).</p>"""


def _q(name, label, hint="", field="", target=None):
    return (f"<div class=q><label class=t for={target or name}>{label}</label>{f'<span class=m>{hint}</span>' if hint else ''}"
            f"{field}<span class=err id=err-{name} role=alert></span></div>")


def form_page():
    levels = "".join(f"<label><input type=checkbox name=seniority value={v} {'checked' if v in ('mid', 'senior') else ''}> {t}</label>"
                     for v, t in (("entry", "Entry"), ("junior", "Junior"), ("mid", "Mid"), ("senior", "Senior"),
                                  ("lead", "Lead / staff / principal"), ("executive", "Executive")))
    remote = "".join(f"<label><input type=radio name=remote value={v} {'checked' if v == 'europe' else ''}> {t}</label>"
                     for v, t in (("europe", "Yes, in Europe"), ("worldwide", "Yes, anywhere"), ("my-country", "Only in my country"), ("no", "No")))
    body = [INTRO, "<form id=setup class=card onsubmit='return false'>", "<h2>You and your documents</h2>",
            _q("first_name", "Your first name", "Names your profile folder.", "<input type=text id=first_name name=first_name autocomplete=given-name>"),
            _q("cv", "Your CV", "PDF works best. Also PNG, JPG, TXT. Word files: save as PDF first.",
               "<input type=file id=cv name=cv accept='.pdf,.png,.jpg,.jpeg,.webp,.txt,.md'>"),
            _q("linkedin", "Your LinkedIn (optional)",
               "On your LinkedIn profile: More &rarr; Save to PDF. Or screenshots of your experience. It adds dates and roles your CV may not have.",
               "<input type=file id=linkedin name=linkedin multiple accept='.pdf,.png,.jpg,.jpeg,.webp'>"),
            "<h2>Your keys</h2><p class=m>Stored only on this computer, in your profile folder. You pay each service directly.</p>",
            _q("ANTHROPIC_API_KEY", "Anthropic API key",
               "From <a href='https://console.anthropic.com/settings/keys' target=_blank rel=noopener>console.anthropic.com</a> &rarr; API keys. Add a few dollars of credit.",
               "<input type=password id=anthropic name=anthropic autocomplete=off>"),
            _q("TREG_TOKEN", "Treg token (recommended)",
               "This is what finds jobs every day, across employers' career pages and LinkedIn (about $0.045 a day). "
               "Without it, nothing is searched until companies are added to your settings by hand. "
               "Get one at <a href='https://treg.to/jobs-api' target=_blank rel=noopener>treg.to</a>.",
               "<input type=password id=treg name=treg autocomplete=off>"),
            "<h2>Where and what you want</h2>",
            _q("based_in", "Where are you based?", "City, country.", "<input type=text id=based_in name=based_in placeholder='Lisbon, Portugal'>"),
            _q("remote", "Remote work?", "", f"<div class=opts>{remote}</div>"),
            _q("relocate_to", "Places you would move to (optional)", "Separate places with ; e.g. Copenhagen, Denmark; Sweden",
               "<input type=text id=relocate_to name=relocate_to>"),
            _q("work_rights", "Where do you have the right to work?", "e.g. EU; or UK; or US. Used to drop jobs limited to residents elsewhere.",
               "<input type=text id=work_rights name=work_rights placeholder='EU'>"),
            _q("languages", "Languages and levels", "e.g. Portuguese (native), English (C1)", "<input type=text id=languages name=languages>"),
            _q("seniority", "Levels to search", "", f"<div class=opts>{levels}</div>"),
            _q("interests", "Kinds of work you want next (optional)", "In your own words. Helps choose your lanes.",
               "<textarea id=interests name=interests></textarea>"),
            _q("avoid", "Companies to avoid (optional)", "Separate with ;", "<input type=text id=avoid name=avoid>"),
            _q("shared_computer", "Other people log in to this computer",
               "Tick it, and your page will open only through your private link (setup.command opens it for you).",
               "<label><input type=checkbox id=shared_computer name=shared_computer> Yes, it is shared</label>"),
            "<span class=err id=err-_ role=alert></span>",
            "<div class=acts><button class=p onclick='submitSetup(this)'>Build my profile</button></div></form>",
            f"<script>const MAX_TOTAL = {MAX_TOTAL};{FORM_JS}</script>"]
    return "".join(body)


def progress_page():
    return ("<h1>Building your profile</h1><p class=m>Reading your CV, checking every line against it, and choosing your lanes. "
            "This takes about 1-2 minutes; you can leave this page open.</p>"
            "<div class=card><ul class=steps id=log></ul><p id=state class=m>Working…</p></div>"
            f"<script>{PROGRESS_JS}</script>")


def _header_lists(text):
    """-> (to_confirm, changed) from the comment block at the top of facts.toml."""
    out, cur = {"confirm": [], "changed": []}, None
    for line in text.splitlines():
        if not line.startswith("#"):
            break
        if line.startswith("# TO CONFIRM"):
            cur = "confirm"
        elif line.startswith("# The independent check changed"):
            cur = "changed"
        elif cur and line.startswith("#   - "):
            out[cur].append(line[6:])
        elif not line.startswith("#   "):
            cur = None
    return out["confirm"], out["changed"]


NOTE_IDS = [r"^(?:removed|fixed|dropped) ([\w.-]+)", r"^NOT CHECKED: ([\w.-]+)", r"^([\w.-]+): the check flagged",
            r"its role '([\w.-]+)'", r"unknown fact '([\w.-]+)'"]


def _with_texts(items, fx, draft):
    """Show a line's own words instead of its id, only where the note names an id."""
    by = {f["id"]: f for f in draft}
    by.update({f["id"]: f for f in fx.get("fact", [])})

    def words(f):
        if f.get("kind") == "role":
            return ", ".join(x for x in (f.get("title"), f.get("org")) if x)
        return f.get("text", "")

    out = []
    for t in items:
        m = re.match(r"^\W*?((?:\[[^\]]*\]\s*)+)", t)       # "[role-acme, b-2] …" (as onboard.mark_held reads it)
        if m:
            ids = [x.strip(" '\"`") for g in re.findall(r"\[([^\]]*)\]", m.group(1)) for x in re.split(r"[,;]", g) if x.strip(" '\"`")]
            low = {k.lower(): k for k in by}
            if all(i.lower() in low for i in ids):            # only fact ids: "[CV p.2] and …" is left as written
                named = [f"“{words(by[low[i.lower()]])}”" if words(by[low[i.lower()]]) else i for i in ids]
                t = (", ".join(named) + ": " if named else "") + t[m.end():]
        for pat in NOTE_IDS:
            for m in reversed(list(re.finditer(pat, t))):
                i = m.group(1)
                if i in by and words(by[i]):
                    t = t[:m.start(1)] + f"“{words(by[i])}”" + t[m.end(1):]
        out.append(t)
    return out


def review_page(p, manage=False):
    """The facts with their sources. First setup: plus the finish options. manage=True: the Settings section."""
    text = p.facts_path.read_text()
    fx = tomllib.loads(text)
    cfg = p.config()
    draft = []
    d = p.data / "onboard-draft.json"
    if d.exists():
        try:
            draft = json.loads(d.read_text())["result"]["facts"]
        except (ValueError, KeyError, TypeError):
            pass
    per = fx.get("person", {})
    facts = fx.get("fact", [])
    children = {}
    for f in facts:
        if f.get("parent"):
            children.setdefault(f["parent"], []).append(f)
    shown = set()

    held = dict(facts_mod.gated({"fact": [x for x in facts if x.get("id")]})["held"])

    def line(f, label=None):
        shown.add(f["id"])
        why = held.get(f["id"], "")
        badge = ""
        if why == "marked to confirm":
            badge = "<span class='chip warn'>waits for your OK (at the top)</span>"
        elif why:
            badge = f"<span class='chip warn'>not used: {e(why)}</span>"
        return (f"<div class=fact><label title='Tick to remove this line'><input type=checkbox name=remove value='{e(f['id'])}' onchange='ticked()'>"
                f"<span>{e(label or f.get('text', ''))}</span></label>"
                f"<div class=meta>{badge}<span class='m src'>Source: {e(f.get('source', '') or 'none')}</span></div></div>")

    def with_children(f, label=None):
        return line(f, label) + "".join(line(c) for c in children.get(f["id"], []))

    out = [("<h2>Your facts</h2>" if manage else "<h1>Check your profile</h1>") +
           "<p>Every line below comes from your documents, with where it was found. Résumés and letters use only these.</p>"
           f"<details><summary class=m>Edit the file yourself</summary><p class=m>It is <code>{e(str(p.facts_path))}</code>. "
           "Add a line only with a source you could show an employer.</p></details>"]
    by_id = {f["id"]: f for f in facts if f.get("id")}

    def words(f):
        return ", ".join(x for x in (f.get("title"), f.get("org")) if x) if f.get("kind") == "role" else f.get("text", "")
    if held:
        rows = [(i, by_id[i]) for i, w in held.items() if w == "marked to confirm" and i in by_id]
        waiting = "".join(
            f"<div class=fact role=radiogroup aria-labelledby=hl{n}><span id=hl{n}>{e(words(f))} <span class=m>· {e(f.get('source', ''))}</span></span>"
            f"<div class=opts><label><input type=radio name=h{n} value='{e(i)}' data-a=ok> Right: use it</label>"
            f"<label><input type=radio name=h{n} value='{e(i)}' data-a=remove> Wrong: remove it</label></div></div>"
            for n, (i, f) in enumerate(rows))
        others = len(held) - len(rows)
        box = []
        if rows:
            box.append(f"<h3 id=held-n>{len(rows)} fact{'s wait' if len(rows) != 1 else ' waits'} for your OK</h3>"
                       f"<p class=m id=held-why>Your documents disagree on {'these' if len(rows) != 1 else 'this'}, so résumés, letters and "
                       f"scoring leave {'them' if len(rows) != 1 else 'it'} out until you answer. Removing a line also removes the lines under it."
                       + ("" if manage else " Your answers are saved with the button at the bottom of the page.") + "</p>" + waiting)
            if manage:
                box.append("<div class=acts><button class=p id=held-btn onclick='answerHeld(this)'>Save my answers</button>"
                           "<span class='m saved' role=status></span></div><span class=err id=err-held role=alert></span>")
        if others:
            why = ("lines with no source, with [TODO], or under a held line stay out until the file gives them a source. "
                   "The full list shows why for each.")
            box.append(f"<p class=m>{others} other line{'s are' if others != 1 else ' is'} not used yet: {why}</p>" if rows else
                       f"<h3>{others} line{'s' if others != 1 else ''} not used yet</h3><p class=m>{why[0].upper() + why[1:]}</p>")
        out.append("<div class='card gap' id=held>" + "".join(box) + "</div>")
    fold = len(out)                    # Settings: the full list is folded under the lines that need you
    out.append("<p class=m>Tick any line that is wrong to remove it. Ticked lines are struck through.</p>")
    todo, changed = _header_lists(text)
    if todo:
        out.append("<div class='card gap'><h3>To confirm</h3><p class=m>Your documents disagree here, or something could not be checked. "
                   "The file uses one value; read these against your CV.</p><ul>"
                   + "".join(f"<li>{e(t)}</li>" for t in _with_texts(todo, fx, draft)) + "</ul></div>")
    if changed:
        out.append("<div class=card><h3>Changed or removed by the check</h3><p class=m>The independent check compared every line with your "
                   "documents and changed these. Compare them with your CV.</p><ul>"
                   + "".join(f"<li>{e(t)}</li>" for t in _with_texts(changed, fx, draft)) + "</ul></div>")
    contact = " · ".join(e(x) for x in [per.get("email", ""), per.get("phone", "")] + per.get("links", []) if x)
    out.append(f"<div class=card><b>{e(per.get('name', ''))}</b> <span class=m>{e(per.get('headline', ''))}</span>"
               f"<p class=m>{contact}<br>{e(per.get('work_preference', ''))} Work rights: {e(per.get('work_rights', ''))}</p></div>")
    def role_block(r):
        dates = "–".join(x for x in (r.get("start", ""), r.get("end", "")) if x)
        head = ", ".join(x for x in (r.get("title", ""), r.get("org", "")) if x) + (f" ({dates})" if dates else "")
        if facts_mod.is_section(r) and r.get("extra"):
            head += " (extra, at the end of the résumé)"
        out.append(f"<div class=role>{line(r, head)}</div>" + "".join(line(c) for c in children.get(r["id"], [])))
    for title, rs in (("Experience", [f for f in facts if f.get("kind") == "role" and not facts_mod.is_section(f)]),
                      ("Sections (research, tools, projects…)", [f for f in facts if facts_mod.is_section(f)])):
        if rs:          # sections are not jobs: their own card, as on the résumé
            out.append(f"<div class=card><h3>{title}</h3>")
            for r in rs:
                role_block(r)
            out.append("<p class=m>Removing a line also removes the lines under it.</p></div>")
    for title, kind in (("Summaries", "summary"), ("Education", "education"), ("Courses", "course"), ("Mentoring", "mentoring"),
                        ("Skills", "skill"), ("Languages", "language"), ("Awards", "award"), ("Your answers (not printed on the résumé)", "answer")):
        fs = [f for f in facts if f.get("kind") == kind and not f.get("parent")]
        if fs:
            out.append(f"<div class=card><h3>{title}</h3>" + "".join(with_children(f) for f in fs) + "</div>")
    rest = [f for f in facts if f["id"] not in shown]
    if rest:
        out.append("<div class=card><h3>Other lines</h3>" + "".join(line(f) for f in rest) + "</div>")
    kids = json.dumps({k: [c["id"] for c in v] for k, v in children.items()}).replace("</", "<\\/")
    script = f"<script>const KIDS = {kids};{REVIEW_JS}</script>"
    if manage:
        out.append("<div class=rmbar><span id=rmcount class=m aria-live=polite>No lines ticked</span>"
                   "<button class=d id=rmbtn onclick='removeLines(this)' disabled>Remove ticked lines</button>"
                   "<span class='m saved' role=status></span><span class=err id=err-remove role=alert></span></div>")
        out = (out[:fold] + [f"<details><summary>All <span class=nfacts>{len(facts)}</span> facts, with where each was found</summary>"]
               + out[fold:] + ["</details><p class=m>To add or correct facts from new documents, ask Claude (see Your profile above).</p>",
                               script])
        return "".join(out)
    lanes = cfg.get("lanes", [])
    out.append("<div class=card><h3>Your lanes</h3><p class=m>The kinds of work the search looks for, with how strong your evidence is (0-10). "
               "Adjust them any time on the Lanes page; saving and dismissing jobs also moves them.</p><ul>"
               + "".join(f"<li>{e(l['name'])} <span class=chip>{l['weight']:g}</span> <span class=m>{e(l['description'])}</span></li>" for l in lanes)
               + "</ul></div>")
    opts = ""
    if PREVIEW:
        opts = ("<div class=card><h3>Keep it running</h3><p class=m>Preview: in a real setup, here they choose a daily search time "
                "and whether the page keeps running in the background. After confirming, their first search starts at once.</p></div>")
    elif sys.platform == "darwin":
        opts = ("<div class=card><h3>Keep it running</h3>"
                "<p><label><input type=checkbox id=daily checked> Search for new jobs every day at "
                "<input type=time id=time value='08:00'></label></p>"
                "<p><label><input type=checkbox id=bg checked> Keep this page running in the background (it starts when you log in)</label></p></div>")
    out.append(opts + "<span class=err id=err-setup role=alert></span>"
               "<div class=acts><button class=p onclick='confirmSetup(this)'>Looks right: open my radar</button>"
               "<button onclick='startOver(this)'>Start over</button></div>" + script)
    return "".join(out)


# ---- actions ---------------------------------------------------------------------------------

def slug(first_name):
    """A folder name from the first name. An unfinished folder of the same name (a failed build) is reused."""
    s = unicodedata.normalize("NFKD", first_name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:24] or "me"
    name, n = s, 2
    while profile.Profile(name).exists():
        name, n = f"{s}-{n}", n + 1
    return name


def _check_treg(token):
    import urllib.error
    import urllib.request
    from .sources import UA
    req = urllib.request.Request("https://treg.to/orgs", headers={**UA, "X-Treg-Token": token})
    try:
        with urllib.request.urlopen(req, timeout=20):
            return None
    except urllib.error.HTTPError as ex:
        if ex.code in (401, 403):
            return "Treg did not accept this token. Copy it again, or leave the field empty."
        return None   # Treg answered something else: do not block setup on it
    except OSError:
        return None


def decode_files(body):
    """-> ([(field, original name, bytes)], {field: error}) from the uploaded files."""
    errors = {}
    files = [f for f in body.get("files") or [] if isinstance(f, dict) and f.get("field") in ("cv", "linkedin")]
    files = [f for f in files if f["field"] == "cv"][:1] + [f for f in files if f["field"] == "linkedin"]
    if not any(f["field"] == "cv" for f in files):
        errors["cv"] = "Please add your CV."
    decoded = []
    for f in files:
        name = str(f.get("name", "file"))
        if Path(name).suffix.lower() not in onboard.DOC_TYPES:
            errors[f["field"]] = f"{name}: use PDF, PNG, JPG or TXT (save Word files as PDF first)."
            continue
        try:
            data = base64.b64decode(f.get("data") or "", validate=True)
        except ValueError:
            errors[f["field"]] = f"{name} could not be read. Try again."
            continue
        if len(data) > MAX_FILE:
            errors[f["field"]] = f"{name} is larger than 15 MB."
        decoded.append((f["field"], name, data))
    if sum(len(d) for _, _, d in decoded) > MAX_TOTAL:
        errors["linkedin"] = "Your documents are too large together (22 MB at most). Use fewer or smaller files."
    return decoded, errors


def start(body):
    """Validate the form, save the uploads, start the build in the background. -> (status, json)."""
    with LOCK:
        if JOB["running"]:
            return 409, {"errors": {"_": "Your profile is already being built. Open the progress page."}}
        if [n for n in profile.names() if n != profile.EXAMPLE]:
            return 409, {"errors": {"_": "This install already has a profile."}}
        JOB["running"] = True                          # reserved: a second click is refused until this one ends
    tmp, launched = None, False
    try:
        errors = {}
        if not (body.get("first_name") or "").strip():
            errors["first_name"] = "Please write your first name."
        ans, aerr = onboard.validate(body.get("answers") or {})
        errors.update({k: ("Please fill this in." if v == "needed" else v) for k, v in aerr.items()})
        keys = {k: v.strip() for k, v in (body.get("keys") or {}).items()
                if k in ("ANTHROPIC_API_KEY", "TREG_TOKEN") and isinstance(v, str) and v.strip()}
        if "ANTHROPIC_API_KEY" not in keys and not onboard.llm.fake():
            errors["ANTHROPIC_API_KEY"] = "Please paste your Anthropic API key."
        decoded, ferr = decode_files(body)
        errors.update(ferr)
        if errors:
            return 400, {"errors": errors}
        if not onboard.llm.fake():
            err = onboard.llm.check_key(keys["ANTHROPIC_API_KEY"])
            if err:
                return 400, {"errors": {"ANTHROPIC_API_KEY": err}}
            if keys.get("TREG_TOKEN"):
                err = _check_treg(keys["TREG_TOKEN"])
                if err:
                    return 400, {"errors": {"TREG_TOKEN": err}}
        tmp = Path(tempfile.mkdtemp(prefix="radar-setup-"))
        paths = []
        for i, (field, name, data) in enumerate(decoded):
            dest = tmp / f"{i}{Path(name).suffix.lower()}"
            dest.write_bytes(data)
            try:
                onboard._check_files([dest])
            except SystemExit as ex:
                return 400, {"errors": {field: str(ex).replace(dest.name, name)}}
            paths.append(dest)
        job = {"name": slug(body["first_name"]), "paths": paths, "ans": ans, "keys": keys,
               "shared": bool(body.get("shared_computer")), "tmp": tmp}
        _launch(job)
        launched, tmp = True, None                        # the job owns the files now
        return 200, {"ok": True}
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
        if not launched:
            with LOCK:
                JOB["running"] = False


def rebuild(body):
    """Settings: new or extra documents for an existing profile. Facts are rebuilt; settings, lanes and keys stay."""
    act = profile._active
    if act is None or not act.exists():
        return 409, {"errors": {"_": "There is no profile to rebuild."}}
    with LOCK:
        if JOB["running"]:
            return 409, {"errors": {"_": "Something is already being built."}}
        JOB["running"] = True
    tmp, launched = None, False
    try:
        has_cv = any(isinstance(f, dict) and f.get("field") == "cv" for f in body.get("files") or [])
        cvs = sorted((x for x in act.sources.glob("cv*") if x.is_file() and x.suffix.lower() in onboard.DOC_TYPES),
                     key=lambda x: x.stat().st_mtime) if act.sources.exists() else []
        old_cv = cvs[-1:]                    # the newest CV (cv.pdf, or cv-YYYY-MM-DD.pdf saved by Claude)
        if not has_cv and not old_cv:
            return 400, {"errors": {"documents": "Add a CV."}}
        decoded, errors = decode_files(body if has_cv else {**body, "files": [{"field": "cv", "name": old_cv[0].name, "data": base64.b64encode(old_cv[0].read_bytes()).decode()}] + list(body.get("files") or [])})
        if not has_cv:   # adding files: keep the CV and the files already there
            olds = sorted(x for x in act.sources.iterdir() if x.is_file() and x not in old_cv
                          and x.suffix.lower() in onboard.DOC_TYPES)        # older CVs, extra-*, linkedin-*/portfolio-* saved by Claude
            decoded = decoded[:1] + [("linkedin", x.name, x.read_bytes()) for x in olds] + decoded[1:]
        if errors:
            return 400, {"errors": {("documents" if k in ("cv", "linkedin", "_") else k): v for k, v in errors.items()}}
        if not os.environ.get("ANTHROPIC_API_KEY") and not onboard.llm.fake():
            return 400, {"errors": {"documents": "Add your Anthropic key under Keys first."}}
        from . import settings
        ans = settings.load_answers(act)
        if not (act.data / "answers.json").exists():
            ans["languages"] = ""                  # languages read back from the facts are the documents', not an answer
        tmp = Path(tempfile.mkdtemp(prefix="radar-rebuild-"))
        paths = []
        for i, (field, name, data) in enumerate(decoded):
            dest = tmp / f"{i}{Path(name).suffix.lower()}"
            dest.write_bytes(data)
            try:
                onboard._check_files([dest])
            except SystemExit as ex:
                return 400, {"errors": {field: str(ex).replace(dest.name, name)}}
            paths.append(dest)
        _launch({"name": act.name, "paths": paths, "ans": {**ans, "use_shell_keys": False}, "keys": {},
                 "shared": None, "tmp": tmp, "keep_config": True})
        launched, tmp = True, None
        return 200, {"ok": True}
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)
        if not launched:
            with LOCK:
                JOB["running"] = False


def _launch(job):
    JOB.update(running=True, lines=[], done=False, error=None, name=job["name"], retry=None, started=time.time(),
               rebuild=bool(job.get("keep_config")))

    def run():
        ok = False
        try:
            r = onboard.build(job["name"], job["paths"], job["ans"], job["keys"], log=JOB["lines"].append, port=PORT,
                              keep_config=job.get("keep_config", False))
            p = profile.Profile(job["name"])
            if job.get("keep_config"):
                JOB["done"] = ok = True
                return
            if job["shared"]:
                if TOKEN:                                   # the setup page's key becomes the profile's key
                    fd = os.open(p.data / "serve_token", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, "w") as f:
                        f.write(TOKEN)
            else:
                txt = p.config_path.read_text().replace(f"port = {r['port']}\n", f"port = {r['port']}\nrequire_key = false\n", 1)
                tomllib.loads(txt)
                p.config_path.write_text(txt)
            (p.data / "setup_review").write_text("pending")
            JOB["done"] = ok = True
        except BaseException as ex:  # SystemExit from checks, API errors, a full disk
            JOB["error"] = f"Setup stopped: {str(ex) or type(ex).__name__}"
            JOB["retry"] = job                            # keep the files and answers: Try again reuses them and the paid steps
        finally:
            JOB["running"] = False
            if ok:
                shutil.rmtree(job["tmp"], ignore_errors=True)

    threading.Thread(target=run, daemon=True).start()


def retry():
    with LOCK:
        if JOB["running"]:
            return 409, {"error": "It is already running."}
        job = JOB.get("retry")
        if not job or not all(Path(x).exists() for x in job["paths"]):
            return 400, {"error": "Please fill in the form again."}
        JOB["running"] = True
    _launch(job)
    return 200, {"ok": True}


def status():
    return {"lines": JOB["lines"][-30:], "done": JOB["done"], "error": JOB["error"], "running": JOB["running"],
            "can_retry": bool(JOB.get("retry"))}


def reviewing():
    """The profile waiting for review: the served profile's, or (in setup mode) the one just built."""
    act = profile._active
    if act is not None:
        return act if (act.data / "setup_review").exists() else None
    for n in profile.names():
        p = profile.Profile(n)
        if n != profile.EXAMPLE and (p.data / "setup_review").exists():
            return p
    return None


def discard():
    """Start over: delete the profile waiting for review (only that one)."""
    p = reviewing()
    if not p:
        return 409, {"error": "nothing to discard"}
    shutil.rmtree(p.root, ignore_errors=True)
    profile._active = None
    JOB.update(running=False, lines=[], done=False, error=None, name=None, retry=None)
    return 200, {"ok": True}


def confirm_facts(p, ids):
    from . import settings
    return settings.confirm_facts(p.facts_path, set(ids))[0]


def remove_facts(p, ids):
    """Remove facts by id (and every line under them). -> number of facts removed."""
    from . import settings
    return settings.remove_facts(p.facts_path, set(ids))[0]
