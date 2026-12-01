"""The Settings tab: where a new person starts, and where anyone changes anything later.

Sections: your profile and documents, your facts, where and what you want, keys, search, this computer.
Settings write ONLY what the person changed, into the profile's own files (config.toml, facts.toml, .env),
with small in-memory text edits that are validated before one write, so comments and hand-made values stay.
"""
import html
import json
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from . import facts as facts_mod, onboard, profile, setup, tomlw

e = html.escape
LEVEL_BACK = {"Entry-Level": "entry", "Junior / Associate": "junior", "Mid-Level": "mid", "Senior": "senior",
              "Principal / Staff / Lead": "lead", "Executive": "executive"}
# which settings each answer decides (only these are touched when that answer changes)
DECIDES = {
    "places": ("based_in", "remote", "relocate_to", "work_rights"),
    "levels": ("seniority",),
    "avoid": ("avoid",),
}
KEYS_FOR = {
    "places": [("rules", "allow_locations"), ("rules", "remote_ok"), ("rules", "remote_blocked_if_only"), ("rules", "remote_only_in"),
               ("rules", "exclude_location_words"), ("treg", "remote"), ("treg", "remote_geo"), ("treg", "onsite_places")],
    "levels": [("treg", "experience_levels"), ("rules", "exclude_title_words")],
    "avoid": [("rules", "avoid_companies")],
}


# ---- text edits of TOML files ---------------------------------------------------------------------

def _header(table):
    return re.compile(rf"^\s*\[\s*{re.escape(table)}\s*\]\s*(#.*)?$")


def _value_end(lines, i):
    """`key = value` starting on line i may span lines (a long list). -> index after its last line."""
    buf = lines[i].partition("=")[2]
    j = i + 1
    while True:
        try:
            tomllib.loads("x =" + buf)
            return j
        except tomllib.TOMLDecodeError:
            if j >= len(lines):
                return i + 1
            buf += "\n" + lines[j]
            j += 1


def _set_in_range(lines, start, end, key, value):
    """Set key = value between lines[start] (a header) and lines[end]; -> new lines."""
    line = f"{tomlw.key(key)} = {tomlw.value(value)}"
    pat = re.compile(rf"^\s*{re.escape(tomlw.key(key))}\s*=")
    at = next((i for i in range(start + 1, end) if pat.match(lines[i])), None)
    if at is None:
        ins = end
        while ins > start + 1 and (not lines[ins - 1].strip() or lines[ins - 1].lstrip().startswith("#")):
            ins -= 1
        return lines[:ins] + [line] + lines[ins:]
    return lines[:at] + [line] + lines[_value_end(lines, at):]


def _table_range(lines, table):
    start = next((i for i, l in enumerate(lines) if _header(table).match(l)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
    return start, end


def set_in_text(text, table, key, value):
    lines = text.split("\n")
    rng = _table_range(lines, table)
    if rng is None:
        if table in tomllib.loads(text or ""):
            raise ValueError(f"[{table}] is written in a form Settings cannot edit; change {key} in the file itself")
        return text.rstrip("\n") + f"\n\n[{table}]\n{tomlw.key(key)} = {tomlw.value(value)}\n"
    return "\n".join(_set_in_range(lines, *rng, key, value))


def write_checked(path, text):
    """Never write a file that does not parse; write through a temp file."""
    tomllib.loads(text)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def edit(path, changes):
    """Apply [(table, key, value)] to a TOML file in one validated write."""
    if not changes:
        return
    text = path.read_text() if path.exists() else ""
    for table, key, value in changes:
        text = set_in_text(text, table, key, value)
    write_checked(path, text)


def set_value(path, table, key, value):
    edit(path, [(table, key, value)])


FACT_HEAD = re.compile(r"^\s*\[\[\s*fact\s*\]\]\s*(#.*)?$")


def fact_blocks(text):
    """-> [(start, end, fact dict)] for each [[fact]] block. A block ends before the next table header,
    leaving the comment and blank lines directly above that header to the next section."""
    lines = text.split("\n")
    out = []
    i = 0
    while i < len(lines):
        if FACT_HEAD.match(lines[i]):
            end = next((j for j in range(i + 1, len(lines)) if lines[j].lstrip().startswith("[")), len(lines))
            if end < len(lines):
                while end > i + 1 and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
                    end -= 1
            try:
                fact = tomllib.loads("\n".join(lines[i:end]))["fact"][0]
            except (tomllib.TOMLDecodeError, KeyError, IndexError):
                fact = {}
            out.append((i, end, fact))
            i = end
        else:
            i += 1
    return out


def remove_facts(path, ids):
    """Remove facts by id and every line under them; -> (removed count, ids not found)."""
    text = path.read_text()
    blocks = fact_blocks(text)
    all_ids = {f.get("id") for _, _, f in blocks}
    ids = {i for i in ids}
    missing = sorted(ids - all_ids)
    while True:
        more = {f.get("id") for _, _, f in blocks if f.get("parent") in ids} - ids
        if not more:
            break
        ids |= more
    lines = text.split("\n")
    drop = [(s, e_) for s, e_, f in blocks if f.get("id") in ids]
    for s, e_ in sorted(drop, reverse=True):
        del lines[s:e_]
    if drop:
        write_checked(path, "\n".join(lines))
    return len(drop), missing


def set_fact_fields(path, fact_id, fields, new_kind=None):
    """Set fields of one fact (or add it, with new_kind) by editing only its block."""
    text = path.read_text()
    lines = text.split("\n")
    for s, e_, f in fact_blocks(text):
        if f.get("id") == fact_id:
            for k, v in fields.items():
                lines = _set_in_range(lines, s, e_, k, v)
                e_ = next((j for j in range(s + 1, len(lines)) if lines[j].lstrip().startswith("[")), len(lines))
            write_checked(path, "\n".join(lines))
            return
    block = ["", "[[fact]]", f"id = {tomlw.value(fact_id)}", f"kind = {tomlw.value(new_kind or 'language')}"]
    block += [f"{tomlw.key(k)} = {tomlw.value(v)}" for k, v in fields.items()] + ['tags = ["core"]']
    write_checked(path, text.rstrip("\n") + "\n" + "\n".join(block) + "\n")


def confirm_facts(path, ids):
    """The person confirmed these lines: drop their `hold` line, touching nothing else. -> (count, ids not found)."""
    text = path.read_text()
    lines = text.split("\n")
    ids = set(ids)
    found, done = set(), 0
    for s, e_, f in sorted(fact_blocks(text), key=lambda b: -b[0]):
        if f.get("id") in ids:
            found.add(f["id"])
            keep = [x for x in lines[s:e_] if not re.match(r"^\s*hold\s*=", x)]
            done += len(keep) != e_ - s
            lines[s:e_] = keep
    if done:
        write_checked(path, "\n".join(lines))
    return done, sorted(ids - found)


# ---- where and what you want -----------------------------------------------------------------

def load_answers(p):
    """The answers behind this profile: saved at setup or in Settings, or read back from its settings."""
    fx = tomllib.loads(p.facts_path.read_text())
    langs = "; ".join(f["text"] for f in fx.get("fact", []) if f.get("kind") == "language" and not facts_mod.held_reason(f))
    a = p.data / "answers.json"
    if a.exists():
        try:
            saved = {k: str(v) for k, v in json.loads(a.read_text()).items()}
            saved["languages"] = langs                 # what the résumé really uses
            return saved
        except ValueError:
            pass
    cfg = p.config()
    per, t, r = fx.get("person", {}), cfg["treg"], cfg["rules"]
    geo = t.get("remote_geo") or []
    remote = ("no" if not r.get("remote_ok", True) else "europe" if {"city": "Europe"} in geo
              else "my-country" if geo else "worldwide")
    places = t.get("onsite_places") or []
    fmt = lambda pl: ", ".join(x for x in (pl.get("city"), pl.get("country")) if x)
    return {"based_in": per.get("location", ""), "remote": remote, "relocate_to": "; ".join(fmt(pl) for pl in places[1:]),
            "work_rights": per.get("work_rights", ""), "languages": langs,
            "seniority": ", ".join(dict.fromkeys(LEVEL_BACK[x] for x in t.get("experience_levels", []) if x in LEVEL_BACK)),
            "interests": "", "avoid": "; ".join(r.get("avoid_companies", []))}


def _norm(k, s):
    if k == "seniority":                       # a set of levels: order does not matter
        return sorted(x.strip().lower() for x in re.split(r"[,;]", str(s or "")) if x.strip())
    if k in ("relocate_to", "avoid", "languages", "work_rights"):
        return sorted(_norm("", x) for x in re.split(r"[;]", str(s or "")) if x.strip())
    return " ".join(str(s or "").lower().split())


def save_preferences(p, raw):
    """Write only what the changed answers decide. Lists get exactly the additions and removals the change implies
    (entries added or removed by hand stay as they are); a single value is written only when the change moves it.
    Everything is checked first and written at the end."""
    old = load_answers(p)
    raw = {**old, **{k: v for k, v in raw.items() if k in old}}
    ans, errors = onboard.validate(raw)
    if errors:
        return 400, {"errors": {k: ("Please fill this in." if v == "needed" else v) for k, v in errors.items()}}
    if not ans.get("languages"):                    # emptying the field does not remove a language (do that under Your facts)
        ans["languages"] = old.get("languages", "")
    changed = {k for k in old if k != "interests" and _norm(k, old.get(k)) != _norm(k, ans.get(k))}
    if not changed:
        return 200, {"ok": True, "note": "Nothing changed."}
    facts_text = p.facts_path.read_text()
    langs = [f for f in tomllib.loads(facts_text).get("fact", []) if f.get("kind") == "language"]
    if "languages" in changed and ans["languages"] and len(langs) > 1:
        return 400, {"errors": {"languages": "You have several language lines; remove them under Your facts first, then save one here."}}
    cfg = p.config()
    with open(profile.DEFAULTS, "rb") as f:
        dcfg = tomllib.load(f)
    target = {"lanes": [], "title_filter": cfg["treg"].get("title_filter", []),
              "exclude_title_words": cfg["rules"].get("exclude_title_words", [])}
    new_gen = onboard.config_from_answers(ans, target, cfg["server"]["port"], dcfg)
    filled = {k for k in onboard.REQUIRED if not str(old.get(k) or "").strip()}   # answers the profile did not have before
    old_ans, old_err = onboard.validate({**old, **{k: ans[k] for k in filled}})
    old_gen = None if old_err else onboard.config_from_answers(old_ans, target, cfg["server"]["port"], dcfg)
    direct = {("treg", "experience_levels"), ("rules", "allow_locations"), ("treg", "onsite_places"), ("rules", "avoid_companies")}
    changes = []
    for group, fields in DECIDES.items():
        if not changed & set(fields):
            continue
        for table, key in KEYS_FOR[group]:
            nv, cur = new_gen[table][key], cfg[table].get(key)
            ov = old_gen[table][key] if old_gen is not None else None
            if isinstance(nv, list) and isinstance(cur, list):
                if ov is not None:
                    gone = [x for x in ov if x not in nv]
                    added = [x for x in nv if x not in ov and x not in cur]
                    if changed & set(fields) & filled and (table, key) in direct:
                        added += [x for x in nv if x not in cur and x not in added]   # a newly given answer: add what it names
                elif (table, key) in direct:       # the old answers cannot be read back: only add what was typed
                    gone, added = [], [x for x in nv if x not in cur]
                else:
                    continue
                value = [x for x in cur if x not in gone] + added
            elif ov is None or ov == nv:
                continue                           # this change does not move this single value (or it cannot be told)
            else:
                value = nv
            if value != cur:
                changes.append((table, key, value))
    config_text = p.config_path.read_text()
    for t, k, v in changes:
        config_text = set_in_text(config_text, t, k, v)
    if "based_in" in changed:
        facts_text = set_in_text(facts_text, "person", "location", ans["based_in"])
    if changed & {"based_in", "remote", "relocate_to"}:
        facts_text = set_in_text(facts_text, "person", "work_preference", onboard.work_preference(ans))
    if "work_rights" in changed:
        facts_text = set_in_text(facts_text, "person", "work_rights", ans["work_rights"])
    tomllib.loads(config_text)                     # both files are checked before either is written
    tomllib.loads(facts_text)
    write_checked(p.config_path, config_text)
    write_checked(p.facts_path, facts_text)
    if "languages" in changed and ans["languages"]:
        me = f"{p.name}, {__import__('datetime').date.today().isoformat()} (Settings)"
        lid = langs[0]["id"] if langs else "lang"
        set_fact_fields(p.facts_path, lid, {"text": ans["languages"], "source": me}, "language")
        confirm_facts(p.facts_path, [lid])          # the person just stated it: no longer held
    p.data.mkdir(parents=True, exist_ok=True)
    store = {k: v for k, v in ans.items() if k != "use_shell_keys"}
    if "languages" not in changed:
        prev = p.data / "answers.json"
        try:
            store["languages"] = json.loads(prev.read_text()).get("languages", "") if prev.exists() else ""
        except ValueError:
            store["languages"] = ""
    (p.data / "answers.json").write_text(json.dumps(store, ensure_ascii=False))
    return 200, {"ok": True, "changed": sorted(changed)}


# ---- keys --------------------------------------------------------------------------------------

def save_keys(p, body):
    updates = {}
    for k in ("ANTHROPIC_API_KEY", "TREG_TOKEN"):
        v = (body.get(k) or "").strip()
        if body.get(f"clear_{k}"):
            updates[k] = None
        elif v:
            if not onboard.llm.fake():
                err = onboard.llm.check_key(v) if k == "ANTHROPIC_API_KEY" else setup._check_treg(v)
                if err:
                    return 400, {"errors": {k: err}}
            updates[k] = v
    if not updates:
        return 400, {"errors": {"keys": "Paste a key to replace it first."}}
    p.update_env(updates)
    p.load_env()
    env = p.read_env()                             # what Keys and Search show now: the last 4 letters, or "" when not set
    return 200, {"ok": True, "keys": {k: (env.get(k) or "")[-4:] for k in ("ANTHROPIC_API_KEY", "TREG_TOKEN")}}


# ---- search, background page ---------------------------------------------------------------------

def _plists(p):
    from . import __main__ as cli
    la = Path.home() / "Library/LaunchAgents"
    return la / f"{cli._label(p, '')}.plist", la / f"{cli._label(p, 'serve')}.plist"


def search_state(p):
    import plistlib
    daily, serve = _plists(p)
    time_, weekdays = "08:00", False
    if daily.exists():
        try:
            cal = plistlib.loads(daily.read_bytes()).get("StartCalendarInterval") or [{}]
            cal = cal if isinstance(cal, list) else [cal]
            time_ = f"{cal[0].get('Hour', 8):02d}:{cal[0].get('Minute', 0):02d}"
            weekdays = any("Weekday" in c for c in cal)
        except Exception:
            pass
    return {"daily": daily.exists(), "time": time_, "weekdays": weekdays, "background": serve.exists()}


def can_schedule():
    return sys.platform == "darwin" and not setup.PREVIEW


def save_search(p, body):
    """Daily search, background page, Treg, jobs per search, fit bar. Only values that differ are written."""
    from . import __main__ as cli
    cfg = p.config()
    t, r = cfg["treg"], cfg["rules"]
    errors, changes = {}, []
    want_on = str(body.get("treg", "on")) != "off"
    is_on = t.get("enabled", "auto") not in (False, "false", "off")
    if want_on != is_on:
        changes.append(("treg", "enabled", "auto" if want_on else False))
    for table, key, lo, hi, cur in (("treg", "per_query_limit", 3, 50, t.get("per_query_limit")),
                                    ("rules", "fit_threshold", 1, 10, r.get("fit_threshold"))):
        raw = body.get(key)
        if raw in (None, ""):
            continue
        try:
            v = float(raw)
        except (TypeError, ValueError):
            errors[key] = "Please write a number."
            continue
        if cur is not None and float(cur) == v:
            continue                               # untouched: keep it as it is, even outside the form's range
        if not lo <= v <= hi:
            errors[key] = f"Use a number from {lo} to {hi}."
            continue
        changes.append((table, key, int(v) if v == int(v) else v))
    for table, key, cur in (("treg", "title_filter", t.get("title_filter") or []),
                            ("rules", "exclude_title_words", r.get("exclude_title_words") or [])):
        raw = body.get(key)
        if raw is None:
            continue
        words = list(dict.fromkeys(w.strip() for w in re.split(r"[,;\n]", str(raw)) if w.strip()))
        if any(len(w) > 60 for w in words) or len(words) > 80:
            errors[key] = "Keep each word or phrase short (under 60 letters), at most 80 of them."
        elif sorted(w.lower() for w in words) != sorted(str(w).lower() for w in cur):
            changes.append((table, key, words))
    tm = str(body.get("time") or "08:00")
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", tm)
    if body.get("daily") and not (m and int(m.group(1)) < 24 and int(m.group(2)) < 60):
        errors["search"] = "Use a time like 08:00."
    if errors:
        return 400, {"errors": errors}
    edit(p.config_path, changes)
    warnings, restarting, stop_background = [], False, False
    where = profile.shielded() if can_schedule() else ""
    if where and (body.get("daily") or body.get("background")):
        warnings.append(profile.shielded_message(where))
    if can_schedule() and not where:
        state = search_state(p)
        daily, serve = _plists(p)
        weekdays = bool(body.get("weekdays"))
        if body.get("daily"):
            if not state["daily"] or tm != state["time"] or weekdays != state["weekdays"]:
                subprocess.run(["launchctl", "unload", str(daily)], capture_output=True)
                cli.schedule(p, ["schedule", tm] + (["--weekdays"] if weekdays else []))
                if subprocess.run(["launchctl", "load", str(daily)], capture_output=True).returncode:
                    daily.unlink(missing_ok=True)
                    warnings.append("The daily search could not be turned on.")
        elif state["daily"]:
            subprocess.run(["launchctl", "unload", str(daily)], capture_output=True)
            daily.unlink(missing_ok=True)
        if bool(body.get("background")) != state["background"]:
            if body.get("background"):
                try:
                    cli.service(p, p.config(), "on")
                    restarting = True              # the background page takes over this page's port
                except (Exception, SystemExit) as ex:
                    warnings.append(f"The page could not move to the background ({ex}).")
            else:
                restarting = stop_background = True   # turning it off stops the page that is answering now
    return 200, {"ok": True, "warnings": warnings, "restarting": restarting, "stop_background": stop_background}


def avoid_company(p, con, job_id):
    """Dismissed for 'company' with 'also avoid': add it to the avoid list and take its other open cards off the radar."""
    from . import pipeline
    row = con.execute("SELECT company FROM jobs WHERE id=?", (job_id,)).fetchone()
    name = " ".join(str(row["company"] if row else "").split())
    if not name:
        return 0
    cur = p.config()["rules"].get("avoid_companies", [])
    key = pipeline.company_key(name)
    if key not in {pipeline.company_key(c) for c in cur}:
        mine = tomllib.loads(p.config_path.read_text()).get("rules", {}).get("avoid_companies") if p.config_path.exists() else None
        edit(p.config_path, [("rules", "avoid_companies", list(mine if mine is not None else cur) + [name])])
    n = 0
    for r in con.execute("SELECT id, company FROM jobs WHERE status IN ('scored','new')").fetchall():
        if pipeline.company_key(r["company"]) == key:
            con.execute("UPDATE jobs SET status='filtered', filter_reason='avoid-list company' WHERE id=?", (r["id"],))
            n += 1
    con.commit()
    return n


def answer_to_fact(p, con, qid):
    """An answer the person gave becomes a fact (kind "answer", never printed on the résumé), with them as its source."""
    import datetime as dt
    q = con.execute("SELECT field, answer, answered FROM questions WHERE id=?", (qid,)).fetchone()
    if not q or not q["answer"]:
        raise KeyError(qid)
    fid = f"answer-{qid}"
    name = tomllib.loads(p.facts_path.read_text()).get("person", {}).get("name", "") or "the candidate"
    when = dt.datetime.fromtimestamp(q["answered"] or 0).strftime("%d %b %Y")
    set_fact_fields(p.facts_path, fid, {"text": f"{' '.join(q['field'].split())}: {' '.join(q['answer'].split())}",
                                        "source": f"{name}, answer given in Job Radar on {when}"}, "answer")
    return fid


def save_standing(p, body):
    """Answers that are the same in every application. Only changed ones are written."""
    from . import packet
    cur = p.config().get("standing", {})
    changes = []
    for k, _ in packet.STANDING:
        if k in body:
            v = " ".join(str(body[k] or "").split())[:300]
            if v != str(cur.get(k, "")):
                changes.append(("standing", k, v))
    if not changes:
        return 200, {"ok": True, "note": "Nothing changed."}
    edit(p.config_path, changes)
    return 200, {"ok": True}


def save_computer(p, shared):
    """Shared computer: the page opens only through a private link."""
    cur = bool(p.config()["server"].get("require_key", True))
    if cur != bool(shared):
        set_value(p.config_path, "server", "require_key", bool(shared))
    return 200, {"ok": True}


def stop_agent(label, plist):
    """Remove a launch agent. The file goes first and the job last, because stopping the job may stop this process."""
    plist.unlink(missing_ok=True)
    subprocess.run(["launchctl", "remove", label], capture_output=True)


def delete_profile(p):
    """Delete this profile and its background jobs. The job that may be this very process is stopped last."""
    from . import __main__ as cli
    daily, serve = _plists(p)
    if sys.platform == "darwin":
        stop_agent(cli._label(p, ""), daily)
        serve.unlink(missing_ok=True)
    shutil.rmtree(p.root)
    profile._active = None
    setup.JOB.update(running=False, lines=[], done=False, error=None, name=None, retry=None)
    if sys.platform == "darwin":
        subprocess.run(["launchctl", "remove", cli._label(p, "serve")], capture_output=True)
    return 200, {"ok": True}


# ---- the page ------------------------------------------------------------------------------

SETTINGS_JS = """
const S = (id) => document.getElementById(id);
let leaving = false;                     // set when this page reloads or moves on purpose, after asking
function stChanged(box) {                // fields in this section that differ from what was last saved
  return [...box.querySelectorAll('input,textarea,select')].some(x =>
    x.tagName === 'SELECT' ? [...x.options].some(o => o.selected !== o.defaultSelected)
      : (x.type === 'checkbox' || x.type === 'radio') ? x.checked !== x.defaultChecked : x.value !== x.defaultValue);
}
function stKeep(box) {                   // what is on screen is now what is saved
  box.querySelectorAll('input,textarea,select').forEach(x => {
    if (x.tagName === 'SELECT') [...x.options].forEach(o => o.defaultSelected = o.selected);
    else if (x.type === 'checkbox' || x.type === 'radio') x.defaultChecked = x.checked;
    else if (x.type !== 'file' && x.type !== 'password') x.defaultValue = x.value;
  });
}
function stNote(btn, text) { const s = btn.parentNode.querySelector('.saved'); if (s) s.textContent = text; }
function stGuard(box, what) {            // before a reload: other sections' unsaved edits would be lost
  const others = [...document.querySelectorAll('section.card')].filter(s => s !== box && stChanged(s))
    .map(s => '“' + s.querySelector('h2').textContent + '”');
  return !others.length || confirm(what + ' reloads this page, and your unsaved changes in ' + others.join(', ') +
    ' would be lost. Go on without them?');
}
addEventListener('input', ev => { const s = ev.target.closest && ev.target.closest('section'); if (s) s.querySelectorAll('.saved').forEach(x => x.textContent = ''); });
addEventListener('beforeunload', ev => { if (!leaving && [...document.querySelectorAll('section.card')].some(stChanged)) { ev.preventDefault(); ev.returnValue = ''; } });
async function call(url, body, btn, section) {
  const box = btn.closest('section') || document, label = btn.textContent;
  btn.disabled = true; btn.textContent = 'Saving…'; stNote(btn, '');
  box.querySelectorAll('.err').forEach(x => x.textContent = '');
  const fail = (msg) => { const el = S('err-' + section); if (el) { el.textContent = msg; el.scrollIntoView({block: 'center'}); } else if (typeof say === 'function') say(msg, 'bad'); };
  let r;
  try { r = await fetch(url, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)}); }
  catch (_) { fail('Job Radar is not running. Double-click setup.command again.'); btn.disabled = false; btn.textContent = label; return null; }
  const out = await r.json().catch(() => ({error: 'Something went wrong (see the terminal window).'}));
  btn.disabled = false; btn.textContent = label;
  if (!r.ok) {
    const errs = out.errors || {_: out.error || 'Could not save'};
    let shown = false;
    for (const [k, v] of Object.entries(errs)) { const el = S('err-' + k); if (el) { el.textContent = v; shown = shown || el; } }
    if (!shown) fail(Object.values(errs).join(' ')); else shown.scrollIntoView({block: 'center'});
    return null;
  }
  if (out.warnings && out.warnings.length) fail(out.warnings.join(' '));
  stKeep(box); stNote(btn, out.note || 'Saved');
  return out;
}
function prefs() {
  const f = S('prefs');
  return {based_in: f.based_in.value, remote: (f.querySelector('[name=remote]:checked') || {}).value || '',
          relocate_to: f.relocate_to.value, work_rights: f.work_rights.value, languages: f.languages.value,
          seniority: [...f.querySelectorAll('[name=seniority]:checked')].map(x => x.value).join(', '), avoid: f.avoid.value};
}
async function savePrefs(btn) { await call('/api/settings/preferences', prefs(), btn, 'where'); }
async function saveStanding(btn) {
  const body = {};
  document.querySelectorAll('[id^=st_]').forEach(x => body[x.id.slice(3)] = x.value);
  await call('/api/settings/standing', body, btn, 'standing');
}
async function saveKeys(btn) {
  const a = S('k_anthropic'), t = S('k_treg');
  const out = await call('/api/settings/keys', {ANTHROPIC_API_KEY: a.value.trim(), TREG_TOKEN: t.value.trim()}, btn, 'keys');
  if (!out) return;
  a.value = t.value = '';
  for (const [k, end] of Object.entries(out.keys || {})) { const c = S('kstate-' + k); if (c) c.textContent = end ? 'set, ends …' + end : 'not set'; }
  if (out.keys && S('s_treg_note')) S('s_treg_note').textContent = out.keys.TREG_TOKEN ? 'Your Treg token is set under Keys.' : 'Needs a Treg token under Keys.';
}
async function saveSearch(btn) {
  const bg = S('s_bg');
  if (bg && bg.checked !== bg.defaultChecked && !stGuard(btn.closest('section'), 'Moving the page ' + (bg.checked ? 'to' : 'out of') + ' the background')) return;
  const body = {daily: S('s_daily') ? S('s_daily').checked : false, time: S('s_time') ? S('s_time').value : '08:00',
                weekdays: S('s_weekdays') ? S('s_weekdays').checked : false,
                background: bg ? bg.checked : false, treg: S('s_treg').value,
                per_query_limit: S('s_limit').value, fit_threshold: S('s_fit').value,
                title_filter: S('s_titles').value, exclude_title_words: S('s_exclude').value};
  const out = await call('/api/settings/search', body, btn, 'search');
  if (!out || !out.restarting) return;
  leaving = true;
  document.querySelector('main').innerHTML = out.stop_background
    ? '<h1>Background page stopped</h1><p>Double-click setup.command to open Job Radar again.</p>'
    : '<h1>Moving to the background…</h1><p>This page comes back in a few seconds. Keep the terminal window open until it says you can close it.</p>';
  if (!out.stop_background) { const until = Date.now() + 45000; const w = async () => { try { if ((await fetch('/settings', {cache: 'no-store'})).ok) { location.reload(); return; } } catch (_) {} if (Date.now() < until) setTimeout(w, 2000); else document.querySelector('main').innerHTML = '<h1>The page did not come back</h1><p>Double-click setup.command in the Job Radar folder to open it.</p>'; }; setTimeout(w, 4000); }
}
async function saveComputer(btn) {
  const c = S('c_shared'), moved = c.checked !== c.defaultChecked;
  if (moved && !stGuard(btn.closest('section'), 'Saving this setting')) return;
  const out = await call('/api/settings/computer', {shared: c.checked}, btn, 'computer');
  if (out && moved) { leaving = true; location.href = out.url || '/settings'; }   // the page's private link changes
}
async function rebuildDocs(btn) {
  const f = S('docs');
  S('err-documents').textContent = '';
  const picked = [...f.elements.cv.files].slice(0, 1).map(x => ['cv', x]).concat([...f.elements.linkedin.files].map(x => ['linkedin', x]));
  if (!picked.length) { S('err-documents').textContent = 'Choose a new CV, or LinkedIn files to add.'; return; }
  if (!stGuard(btn.closest('section'), 'Rebuilding')) return;
  const what = f.elements.cv.files.length ? 'Replace your documents with these and rebuild your facts?' : 'Add these files to your documents and rebuild your facts?';
  if (!confirm(what + ' Your current facts are replaced; a dated copy is kept in your profile folder. About $0.25.')) return;
  const toB64 = x => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result.split(',')[1]); r.onerror = no; r.readAsDataURL(x); });
  const files = [];
  try { for (const [field, x] of picked) files.push({field, name: x.name, size: x.size, data: await toB64(x)}); }
  catch (_) { S('err-documents').textContent = 'Could not read the file. Try again.'; return; }
  if (await call('/api/settings/rebuild', {files}, btn, 'documents')) { leaving = true; location.reload(); }
}
async function deleteProfile(btn) {
  if (prompt('This deletes your profile: facts, documents, keys, saved jobs and packets. Type DELETE to confirm.') !== 'DELETE') return;
  const out = await call('/api/settings/delete', {}, btn, 'computer');
  if (out) { leaving = true; document.querySelector('main').innerHTML = '<h1>Profile deleted</h1><p>Double-click setup.command to start again.</p>'; }
}
"""


def _opts(name, choices, current, kind="radio"):
    cur = {x.strip() for x in re.split(r"[,;]", current)} if kind == "checkbox" else {current}
    return "<div class=opts>" + "".join(
        f"<label><input type={kind} name={name} value={v} {'checked' if v in cur else ''}> {t}</label>" for v, t in choices) + "</div>"


def _err(section):
    return f"<span class=err id=err-{section} role=alert></span>"


def _save(label, fn, cls=""):
    """A section's save button, named for what it saves, with the place its "Saved" appears."""
    return (f"<div class=acts><button{f' class={cls}' if cls else ''} onclick='{fn}(this)'>{label}</button>"
            "<span class='m saved' role=status></span></div>")


def preferences_section(ans):
    q = setup._q
    remote = _opts("remote", (("europe", "Yes, in Europe"), ("worldwide", "Yes, anywhere"), ("my-country", "Only in my country"), ("no", "No")),
                   ans.get("remote", "europe"))
    levels = _opts("seniority", (("entry", "Entry"), ("junior", "Junior"), ("mid", "Mid"), ("senior", "Senior"),
                                 ("lead", "Lead / staff / principal"), ("executive", "Executive")), ans.get("seniority", ""), "checkbox")
    v = lambda k: e(ans.get(k, ""), quote=True)
    return ("<section class=card id=where><h2>Where and what you want</h2>"
            "<p class=m>Decides which places and levels the search uses and which jobs are dropped before scoring. "
            "Only what you change is written. The kinds of work you look for are on the <a href='/lanes'>Lanes</a> tab.</p>"
            "<form id=prefs onsubmit='return false'>"
            + q("based_in", "Where are you based?", "City, country.", f"<input type=text id=based_in name=based_in value='{v('based_in')}'>")
            + q("remote", "Remote work?", "", remote)
            + q("relocate_to", "Places you would move to", "Separate with ;", f"<input type=text id=relocate_to name=relocate_to value='{v('relocate_to')}'>")
            + q("work_rights", "Where do you have the right to work?", "e.g. EU; or UK; or US", f"<input type=text id=work_rights name=work_rights value='{v('work_rights')}'>")
            + q("languages", "Languages and levels", "The language line on your résumé. To remove a language, remove its line under Your facts.",
                f"<input type=text id=languages name=languages value='{v('languages')}'>")
            + q("seniority", "Levels to search", "", levels)
            + q("avoid", "Companies to avoid", "Separate with ;", f"<input type=text id=avoid name=avoid value='{v('avoid')}'>")
            + _err("where") + _save("Save where and what", "savePrefs") + "</form></section>")


def keys_section(p):
    env = p.read_env()

    def show(k):
        val = env.get(k)
        return f"<span class=chip id=kstate-{k}>{f'set, ends …{e(val[-4:])}' if val else 'not set'}</span>"
    q = setup._q
    return ("<section class=card id=keys><h2>Keys</h2><p class=m>Stored only on this computer, in your profile folder. "
            "Paste a new one to replace it; each is checked before it is saved.</p>"
            + q("ANTHROPIC_API_KEY", f"Anthropic API key {show('ANTHROPIC_API_KEY')}",
                "From <a href='https://console.anthropic.com/settings/keys' target=_blank rel=noopener>console.anthropic.com</a>.",
                "<input type=password id=k_anthropic autocomplete=off placeholder='paste to replace'>", "k_anthropic")
            + q("TREG_TOKEN", f"Treg token {show('TREG_TOKEN')}",
                "Finds jobs every day across career pages and LinkedIn (about $0.045 a day). "
                "<a href='https://treg.to/jobs-api' target=_blank rel=noopener>treg.to</a>",
                "<input type=password id=k_treg autocomplete=off placeholder='paste to replace'>", "k_treg")
            + _err("keys") + _save("Save keys", "saveKeys") + "</section>")


def search_section(p, cfg):
    t = cfg["treg"]
    on = t.get("enabled", "auto") not in (False, "false", "off")
    q = setup._q
    if setup.PREVIEW:
        sched = "<p class=m>Preview: here they choose a daily search time and whether the page keeps running in the background.</p>"
    elif sys.platform == "darwin" and profile.shielded():
        sched = f"<div class='note warn'><span><b>The daily search cannot run from this folder</b><p>{e(profile.shielded_message(profile.shielded()))}</p></span></div>"
    elif sys.platform == "darwin":
        st = search_state(p)
        sched = ("<div class=q role=group aria-labelledby=s_sched><span class=gl id=s_sched>Daily search</span><div class=opts>"
                 f"<label><input type=checkbox id=s_daily {'checked' if st['daily'] else ''}> Search for new jobs every day at "
                 f"<input type=time id=s_time value='{e(st['time'])}' aria-label='Time of the daily search'></label>"
                 f"<label><input type=checkbox id=s_weekdays {'checked' if st['weekdays'] else ''}> Monday to Friday only</label></div></div>"
                 f"<div class=q><div class=opts><label><input type=checkbox id=s_bg {'checked' if st['background'] else ''}> "
                 "Keep this page running in the background (it starts when you log in)</label></div></div>")
    else:
        sched = "<p class=m>Daily search: run <code>radar schedule 08:00</code>, which prints the cron line to add.</p>"
    fit = cfg["rules"].get("fit_threshold", 6)
    token = p.read_env().get("TREG_TOKEN")              # the profile's own .env, as Keys shows it
    return ("<section class=card id=search><h2>Search</h2>" + sched
            + q("treg", "Job search through Treg",
                f"<span id=s_treg_note>{'Your Treg token is set under Keys.' if token else 'Needs a Treg token under Keys.'}</span>",
                f"<select id=s_treg><option value=on {'selected' if on else ''}>On</option>"
                f"<option value=off {'selected' if not on else ''}>Off</option></select>", "s_treg")
            + q("per_query_limit", "Jobs per search", "Each run makes about 4 searches; every job returned costs $0.0015. From 3 to 50.",
                f"<input type=number id=s_limit min=3 max=50 value='{e(str(t.get('per_query_limit', 10)))}' style='width:100px'>", "s_limit")
            + q("fit_threshold", "Lowest score to keep", "Out of 10, from the next search on. A lower number keeps more borderline roles.",
                f"<input type=number id=s_fit min=1 max=10 step=0.5 value='{e(str(fit))}' style='width:100px'>", "s_fit")
            + q("title_filter", "Title words to search for", "The search only asks for titles with one of these words (empty: any title). "
                "A word with a minus in front, like -intern, keeps it out. Separate with commas.",
                f"<textarea id=s_titles>{e(', '.join(t.get('title_filter') or []))}</textarea>", "s_titles")
            + q("exclude_title_words", "Title words that drop a job", "Titles with any of these words are dropped before scoring. "
                "Separate with commas.",
                f"<textarea id=s_exclude>{e(', '.join(cfg['rules'].get('exclude_title_words') or []))}</textarea>", "s_exclude")
            + _err("search") + _save("Save search settings", "saveSearch") + "</section>")


def standing_section(cfg):
    from . import packet
    st = cfg.get("standing", {})
    hints = {"notice": "e.g. 1 month", "start": "e.g. Immediately, or 1 March 2027", "salary": "e.g. €60,000–70,000 a year, or Open",
             "heard": "e.g. Company careers page", "sponsorship": "e.g. No"}
    q = setup._q
    return ("<section class=card id=standing><h2>Standing answers</h2><p class=m>Answers that are the same in every application. "
            "Packets use them word for word and Rush apply shows them with a copy button. Leave one empty to be asked each time.</p>"
            + "".join(q(f"st_{k}", label, "", f"<input type=text id=st_{k} value='{e(str(st.get(k, '')), quote=True)}' placeholder='{e(hints[k])}'>")
                      for k, label in packet.STANDING)
            + _err("standing") + _save("Save standing answers", "saveStanding") + "</section>")


def computer_section(p, cfg):
    shared = bool(cfg["server"].get("require_key", True))
    return ("<section class=card id=computer><h2>This computer</h2>"
            f"<div class=opts><label><input type=checkbox id=c_shared {'checked' if shared else ''}> Other people log in to this computer "
            "(the page opens only through your private link; setup.command opens it for you)</label></div>"
            + _save("Save this setting", "saveComputer") +
            f"<h3>Delete my profile</h3><p class=m>Deletes your facts, documents, keys, saved jobs and packets from this computer; "
            f"it cannot be undone. Your profile lives in <code>{e(str(p.root))}</code>.</p>"
            + _err("computer") + "<div class=acts><button class=d onclick='deleteProfile(this)'>Delete my profile</button></div></section>")


CLAUDE_HOW = ("Open the Job Radar folder in Claude (Claude Code, or the Code tab of the Claude desktop app) and ask: "
              "<b>“update my Job Radar profile”</b>. Claude reads your CV, your LinkedIn profile (in your own signed-in browser) "
              "and your portfolio, a second Claude checks every line, and it asks you about anything your documents disagree on. "
              "It runs on your Claude plan, not on your API key.")


def documents_section(p, notice=""):
    files = sorted(x.name for x in p.sources.iterdir()) if p.sources.exists() else []
    q = setup._q
    try:
        fx = tomllib.loads(p.facts_path.read_text())
        n = len(fx.get("fact", []))
        made = next((l[2:].strip() for l in p.facts_path.read_text().splitlines()[:1] if l.startswith("#")), "")
    except (OSError, ValueError):
        n, made = 0, ""
    return ("<section class=card id=documents><h2>Your profile</h2>" + notice
            + f"<p><span class=nfacts>{n}</span> facts. <span class=m>{e(made)}</span></p>"
            + "<p class=m>From these documents:</p><div class=acts style='margin:0 0 10px'>"
            + ("".join(f"<span class=chip>{e(x)}</span>" for x in files) or "<span class=m>none</span>") + "</div>"
            + f"<h3>Update it with Claude</h3><p>{CLAUDE_HOW}</p><p class=m>The folder: <code>{e(str(profile.REPO))}</code></p>"
            "<details><summary class=m>No Claude Code? Rebuild here instead (uses your API key, about $0.25)</summary><form id=docs onsubmit='return false'>"
            + q("cv", "A new CV (replaces your documents)", "PDF works best. Leave empty to only add LinkedIn files.",
                "<input type=file id=cv name=cv accept='.pdf,.png,.jpg,.jpeg,.webp,.txt,.md'>")
            + q("linkedin", "LinkedIn files to add", "More &rarr; Save to PDF on your profile, or screenshots.",
                "<input type=file id=linkedin name=linkedin multiple accept='.pdf,.png,.jpg,.jpeg,.webp'>")
            + _err("documents") + "<div class=acts><button onclick='rebuildDocs(this)'>Rebuild my facts</button></div></form></details></section>")


def start_page():
    """No profile yet: the profile is built in Claude; the built-in setup stays for people without Claude Code."""
    return ("<h1>Set up Job Radar</h1><p>Job Radar finds jobs that fit the work you have done, scores them, and builds a résumé "
            "and cover letter for the ones you pick, using only facts from your own documents. It runs on this computer.</p>"
            "<div class=card><h2>1. Build your profile with Claude</h2>"
            f"<p>Open the Job Radar folder in Claude (Claude Code, or the Code tab of the Claude desktop app) and ask: "
            "<b>“set up my Job Radar profile”</b>. Have your CV ready, and your LinkedIn and portfolio links if you have them. "
            "Claude reads them, a second Claude checks every line, and it asks you about anything your documents disagree on. "
            "Takes about 10 minutes, on your Claude plan.</p>"
            f"<p class=m>The folder: <code>{e(str(profile.REPO))}</code></p></div>"
            "<div class=card><h2>2. Open your radar</h2><p>When Claude says your profile is ready, double-click <code>setup.command</code> "
            "again (or run the command Claude gives you). Add your Anthropic API key and Treg token there, in Settings, Keys: "
            "never paste keys into a chat.</p></div>"
            "<details class=card><summary>No Claude Code? Set up here instead (uses your API key, about $0.25)</summary>"
            + setup.form_page() + "</details>")


def page_body(ctx, q):
    """The Settings tab for the current state: fresh install, build in progress, first review, or a profile."""
    act = profile._active if profile._active is not None and profile._active.exists() else None
    review = setup.reviewing()
    job = setup.JOB
    if q.get("form") and job["error"]:                    # leaving a failed build: back to the form or the settings
        job.update(error=None, retry=None)
    if job["running"] or (job["error"] and act is None):
        return "<h1>Settings</h1>" + setup.progress_page()
    if review is not None:
        return setup.review_page(review)
    if act is None:
        return start_page() if not q.get("form") else setup.form_page()
    notice = ""
    if job["error"]:
        notice = (f"<div class='note warn'><span><b>The last rebuild stopped</b><p>{e(job['error'])}</p><p class=m>Your facts and documents "
                  "are as they were. Fix the cause (for example the key under Keys), then rebuild again.</p></span></div>")
    cfg = act.config()
    return ("<h1>Settings</h1><p class=m><a href='#documents'>Profile</a> · <a href='#facts'>Facts</a> · <a href='#where'>Where and what</a> · "
            "<a href='#standing'>Standing answers</a> · <a href='#keys'>Keys</a> · <a href='#search'>Search</a> · <a href='#computer'>This computer</a></p>"
            + documents_section(act, notice)
            + f"<section class=card id=facts>{setup.review_page(act, manage=True)}</section>"
            + preferences_section(load_answers(act)) + standing_section(cfg)
            + keys_section(act) + search_section(act, cfg) + computer_section(act, cfg)
            + f"<script>{SETTINGS_JS}</script>")
