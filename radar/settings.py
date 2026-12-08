"""The Settings tab: where a new person starts, and where anyone changes anything later.

Sections: keys and this computer on Settings; your facts, held facts and documents on Profile; where and level, title
words, and how often and how many on Search.
Settings write ONLY what the person changed, into the profile's own files (config.toml, facts.toml, .env),
with small in-memory text edits that are validated before one write, so comments and hand-made values stay.
"""
import html
import json
import re
import shutil
import subprocess
import sys
import time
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


BACKUPS = []          # the copies of facts.toml made by writes; the caller clears it before a change and reads it after (for Undo)


def backup_facts(path):
    """A dated copy of facts.toml in the profile's data folder, made before every write; the newest 40 are kept."""
    import datetime as dt
    d = path.parent / "data"
    d.mkdir(parents=True, exist_ok=True)
    b = d / f"facts.before-edit-{dt.datetime.now():%Y%m%d-%H%M%S-%f}.toml"
    shutil.copy2(path, b)
    for old in sorted(d.glob("facts.before-edit-*.toml"))[:-40]:
        old.unlink(missing_ok=True)
    BACKUPS.append(b)
    return b


def facts_sha(path):
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_checked(path, text):
    """Never write a file that does not parse; write through a temp file. facts.toml: a dated copy first."""
    tomllib.loads(text)
    if path.name == "facts.toml" and path.exists():
        backup_facts(path)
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


FIXED = re.compile(r";?\s*[^;]*, corrected in Job Radar on [^;]*$")


def edit_fact(p, fact_id, fields):
    """Your correction of one fact, in your own words: its text, or a role's title, organisation and dates.
    Its source then says you corrected it, and when. A line waiting for your OK that you correct is confirmed.
    -> the fields written ({} when nothing changed)."""
    import datetime as dt
    fx = tomllib.loads(p.facts_path.read_text())
    f = next((x for x in fx.get("fact", []) if x.get("id") == fact_id), None)
    if f is None:
        raise KeyError(fact_id)
    new = {}
    for k in (("title", "org", "start", "end") if f.get("kind") == "role" else ("text",)):
        if k in fields:
            v = " ".join(str(fields[k] or "").split())
            if len(v) > 1200:
                raise ValueError("That is too long for one line: 1,200 characters at most.")
            if v != str(f.get(k, "")):
                new[k] = v
    if not new.get("text", "x") or not new.get("title", "x"):
        raise ValueError("A line cannot be empty. To take it out, remove it.")
    if new:
        first = (fx.get("person", {}).get("name") or "you").split()[0]
        src = FIXED.sub("", str(f.get("source", ""))).strip()
        new["source"] = (src + "; " if src else "") + f"{first}, corrected in Job Radar on {dt.date.today():%-d %b %Y}"
        set_fact_fields(p.facts_path, fact_id, new)
    if f.get("hold"):
        confirm_facts(p.facts_path, [fact_id])
    return new


def undo_facts(p, backup, sha):
    """Put facts.toml back as it was before one change, only if nothing changed it since. (The current file is copied first.)"""
    b = p.data / Path(str(backup)).name
    if not re.fullmatch(r"facts\.before-edit-[\d-]+\.toml", b.name) or not b.exists():
        raise ValueError("The copy to go back to is gone, so nothing was changed.")
    if facts_sha(p.facts_path) != sha:
        raise ValueError("Your facts changed again since then. Undo the later change first; nothing was changed.")
    write_checked(p.facts_path, b.read_text())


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
            saved["avoid"] = "; ".join(p.config()["rules"].get("avoid_companies", []))   # what the search really avoids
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
    out = {"ok": True, "changed": sorted(changed)}
    if "seniority" in changed:                     # levels move the "never" title words (junior, intern…): the page shows them again
        out["never"] = title_lists(p.config())[1]
    return 200, out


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


def _lower_sorted(words):
    return sorted(dict.fromkeys(words), key=str.lower)


def title_lists(cfg):
    """The two title lists the person sees: words to look for, and words never to show. Underneath, "never" is two
    lists: "-word" entries in the paid search's title filter (never returned, never billed) and the words that drop a
    role before scoring (every source). The person sees one list; the files keep both."""
    tf = [str(x).strip() for x in (cfg.get("treg") or {}).get("title_filter") or [] if str(x).strip()]
    include = [x for x in tf if not x.startswith("-")]
    never, seen = [], set()
    for w in [x.lstrip("-").strip() for x in tf if x.startswith("-")] + [str(x).strip() for x in (cfg.get("rules") or {}).get("exclude_title_words") or []]:
        if w and w.lower() not in seen:
            seen.add(w.lower())
            never.append(w)
    return _lower_sorted(include), _lower_sorted(never)


def save_titles(p, body):
    """Title words: look for (the title filter's own words) and never (minus words and dropped words). Only what the
    person changed is written: a word removed goes from every place it was in; a new "never" word drops roles before
    scoring; minus words they keep stay in the paid search's filter."""
    cfg = p.config()
    errors, clean = {}, {}
    for k in ("include", "never"):
        raw = body.get(k)
        if raw is None:
            return 400, {"errors": {"titles": "Nothing to save."}}
        words, seen = [], set()
        for w in (raw if isinstance(raw, list) else re.split(r"[,;\n]", str(raw))):
            w = " ".join(str(w).split()).lstrip("-").strip()
            if w and w.lower() not in seen:
                seen.add(w.lower())
                words.append(w)
        if any(len(w) > 60 for w in words):
            errors[f"title_{k}"] = "Keep each word or phrase under 60 letters."
        elif len(words) > 80:
            errors[f"title_{k}"] = f"80 at most; this list has {len(words)}."
        clean[k] = words
    both = sorted({w.lower() for w in clean.get("include", [])} & {w.lower() for w in clean.get("never", [])})
    if both:
        errors["title_never"] = "In both lists: " + ", ".join(f"“{w}”" for w in both) + ". Keep each in one."
    if errors:
        return 400, {"errors": errors}
    t, r = cfg["treg"], cfg["rules"]
    tf = [str(x).strip() for x in t.get("title_filter") or [] if str(x).strip()]
    ex = [str(x).strip() for x in r.get("exclude_title_words") or [] if str(x).strip()]
    inc = {w.lower(): w for w in clean["include"]}
    nev = {w.lower(): w for w in clean["never"]}
    old_inc = [x for x in tf if not x.startswith("-")]
    minus = [x for x in tf if x.startswith("-")]
    new_tf = ([x for x in old_inc if x.lower() in inc] + [w for k, w in inc.items() if k not in {x.lower() for x in old_inc}]
              + [x for x in minus if x[1:].strip().lower() in nev])
    known = {x[1:].strip().lower() for x in minus} | {x.lower() for x in ex}
    new_ex = [x for x in ex if x.lower() in nev] + [w for k, w in nev.items() if k not in known]
    changes = []
    if new_tf != tf:
        changes.append(("treg", "title_filter", new_tf))
    if new_ex != ex:
        changes.append(("rules", "exclude_title_words", new_ex))
    lists = {"include": _lower_sorted(clean["include"]), "never": _lower_sorted(clean["never"])}
    if not changes:
        return 200, {"ok": True, "note": "Nothing changed.", **lists}
    edit(p.config_path, changes)
    return 200, {"ok": True, "note": "Saved. The next search uses these words.", **lists}


def avoid_company(p, con, job_id, out=None):
    """Dismissed for 'company' with 'also avoid': add it to the avoid list and take its other open cards off the radar.
    out (a dict), when given, is filled for an Undo: the name, whether it was added, and the cards' statuses before."""
    from . import pipeline
    row = con.execute("SELECT company FROM jobs WHERE id=?", (job_id,)).fetchone()
    name = " ".join(str(row["company"] if row else "").split())
    if not name:
        return 0
    cur = p.config()["rules"].get("avoid_companies", [])
    key = pipeline.company_key(name)
    added = key not in {pipeline.company_key(c) for c in cur}
    if added:
        mine = tomllib.loads(p.config_path.read_text()).get("rules", {}).get("avoid_companies") if p.config_path.exists() else None
        edit(p.config_path, [("rules", "avoid_companies", list(mine if mine is not None else cur) + [name])])
    was = {}
    for r in con.execute("SELECT id, company, status FROM jobs WHERE status IN ('scored','new')").fetchall():
        if pipeline.company_key(r["company"]) == key:
            con.execute("UPDATE jobs SET status='filtered', filter_reason='avoid-list company' WHERE id=?", (r["id"],))
            was[r["id"]] = r["status"]
    con.commit()
    if out is not None:
        out.update(name=name, added=added, was=was)
    return len(was)


def unavoid_company(p, con, name, added, was):
    """Undo of avoid_company: the name off the avoid list (only if that action put it there), its roles back as they were."""
    from . import pipeline
    if added:
        key = pipeline.company_key(name)
        mine = tomllib.loads(p.config_path.read_text()).get("rules", {}).get("avoid_companies") if p.config_path.exists() else None
        cur = list(mine if mine is not None else p.config()["rules"].get("avoid_companies", []))
        keep = [c for c in cur if pipeline.company_key(c) != key]
        if keep != cur:
            edit(p.config_path, [("rules", "avoid_companies", keep)])
    for jid, st in (was or {}).items():
        con.execute("UPDATE jobs SET status=?, filter_reason=NULL WHERE id=? AND status='filtered' AND filter_reason='avoid-list company'",
                    (st if st in ("scored", "new") else "scored", jid))
    con.commit()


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
  return [...box.querySelectorAll('input:not([type=search]):not([data-free]),textarea,select')].some(x =>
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
function stMark(box) {                   // a form with changes not saved yet: its Save turns primary and says so
  const b = box.querySelector('[data-save]'); if (!b) return;
  const ch = stChanged(box); b.classList.toggle('p', ch);
  box.querySelectorAll('.saved').forEach(x => x.textContent = ch ? 'Not saved yet' : '');
}
['input', 'change'].forEach(t => addEventListener(t, ev => { const x = ev.target, s = x.closest && x.closest('section[data-form]'); if (!s) return; stMark(s);
  const er = x.dataset && x.dataset.err; if (er && x.value.trim() && x.checkValidity()) { x.removeAttribute('aria-invalid'); S('err-' + er).textContent = ''; } }));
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
  stKeep(box); btn.classList.remove('p'); stNote(btn, out.note || 'Saved.');
  return out;
}
function prefs() {
  const f = S('prefs');
  return {based_in: f.based_in.value, remote: (f.querySelector('[name=remote]:checked') || {}).value || '',
          relocate_to: f.relocate_to.value, work_rights: f.work_rights.value, languages: f.languages.value,
          seniority: [...f.querySelectorAll('[name=seniority]:checked')].map(x => x.value).join(', '), avoid: f.avoid.value};
}
async function savePrefs(btn) {
  const out = await call('/api/settings/preferences', prefs(), btn, 'where');
  const t = S('titles');                 // new levels move the "never" title words: show them, unless that list has unsaved edits
  if (out && out.never && t && !stChanged(t)) { tagPaint('never', out.never, true); stKeep(t); }
}
function tagVals(k) { try { return JSON.parse(S('tl-' + k).value || '[]'); } catch (_) { return []; } }
const tagSort = (a, b) => { a = a.toLowerCase(); b = b.toLowerCase(); return a < b ? -1 : a > b ? 1 : 0; };
function tagPaint(k, vals, quiet) {      // the chips are the list; a hidden field keeps it for Save and for "not saved yet"
  const seen = new Set(); vals = vals.filter(v => !seen.has(v.toLowerCase()) && seen.add(v.toLowerCase())).sort(tagSort);
  const t = S('tl-' + k); t.value = JSON.stringify(vals);
  const ul = document.querySelector('[data-list=' + k + ']'); ul.textContent = '';
  vals.forEach(v => { const li = document.createElement('li'); li.dataset.w = v; const s = document.createElement('span'); s.textContent = v;
    const x = document.createElement('button'); x.type = 'button'; x.className = 'x'; x.textContent = '×'; x.setAttribute('aria-label', 'Remove ' + v);
    x.onclick = () => tagDel(x); li.append(s, x); ul.append(li); });
  const n = S('tl-n-' + k); if (n) n.textContent = vals.length;
  if (!quiet) t.dispatchEvent(new Event('input', {bubbles: true}));
}
function tagSay(k, text, undo) { const s = S('tl-said-' + k); s.textContent = text + ' ';
  if (undo) { const b = document.createElement('button'); b.className = 'quiet'; b.type = 'button'; b.textContent = 'Undo'; b.setAttribute('aria-label', 'Undo: ' + text);
    b.onclick = () => { undo(); s.textContent = 'Undone.'; }; s.append(b); } }
function tagAdd(k) {
  const f = S('add-' + k), err = S('err-title_' + k), other = k === 'include' ? 'never' : 'include';
  err.textContent = '';
  const typed = f.value.split(/[,;\\n]/).map(w => w.trim()).filter(Boolean);
  if (!typed.length) { f.focus(); err.textContent = 'Type a word or phrase first.'; return; }
  const minus = typed.filter(w => /^-/.test(w)).map(w => w.replace(/^-+/, '').trim()).filter(Boolean);   // "-word": the old way to say "never"
  const words = typed.filter(w => !/^-/.test(w));
  if (minus.length && k === 'include') {
    const nh = tagVals('never').map(x => x.toLowerCase()), add = minus.filter(w => !nh.includes(w.toLowerCase()) && !tagVals('include').map(x => x.toLowerCase()).includes(w.toLowerCase()));
    if (add.length) { tagPaint('never', tagVals('never').concat(add)); tagSay('never', 'Added ' + add.map(w => '“' + w + '”').join(', ') + ': a minus means never show.'); }
    tagSay('include', (add.length ? add : minus).map(w => '“' + w + '”').join(', ') + (add.length ? ' went to “Never show titles with”, as the minus asks.' : ' is already in a list.'));
  } else words.push(...minus);
  if (!words.length) { f.value = ''; f.focus(); return; }
  const low = a => a.map(x => x.toLowerCase()), have = low(tagVals(k)), there = low(tagVals(other));
  const ok = [], bad = [];
  words.forEach(w => { const l = w.toLowerCase();
    if (w.length > 60) bad.push('“' + w.slice(0, 30) + '…” is too long (60 letters at most).');
    else if (have.includes(l) || low(ok).includes(l)) bad.push('“' + w + '” is already in this list.');
    else if (there.includes(l)) bad.push('“' + w + '” is in the other list; remove it there first.');
    else ok.push(w); });
  if (ok.length) { tagPaint(k, tagVals(k).concat(ok)); tagSay(k, 'Added ' + ok.map(w => '“' + w + '”').join(', ') + '.'); }
  err.textContent = bad.join(' ');
  f.value = bad.length && !ok.length ? f.value : ''; f.focus(); if (f.value) f.select();   // a refused word is selected: typing replaces it
}
function tagDel(b) {
  const li = b.closest('li'), ul = li.closest('[data-list]'), k = ul.dataset.list, w = li.dataset.w;
  const next = li.nextElementSibling || li.previousElementSibling, nw = next && next.dataset.w;
  tagPaint(k, tagVals(k).filter(x => x !== w));
  const to = nw && ul.querySelector('li[data-w="' + CSS.escape(nw) + '"] button'); (to || S('add-' + k)).focus();
  tagSay(k, 'Removed “' + w + '”.', () => { tagPaint(k, tagVals(k).concat([w])); });
}
addEventListener('keydown', ev => { const f = ev.target; if (ev.key === 'Enter' && f.dataset && f.dataset.tag) { ev.preventDefault(); tagAdd(f.dataset.tag); } });
async function saveTitles(btn) {
  const pend = ['include', 'never'].filter(k => S('add-' + k).value.trim());
  pend.forEach(tagAdd);                    // a word typed but not added yet is added first
  const out = await call('/api/settings/titles', {include: tagVals('include'), never: tagVals('never')}, btn, 'titles');
  if (!out) return;
  const box = btn.closest('section'); tagPaint('include', out.include, true); tagPaint('never', out.never, true); stKeep(box);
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
                background: bg ? bg.checked : false, treg: S('s_treg').checked ? 'on' : 'off',
                per_query_limit: S('s_limit').value, fit_threshold: S('s_fit').value};
  for (const [id, lo, hi, what] of [['s_limit', 3, 50, 'Paid postings per query'], ['s_fit', 1, 10, 'Lowest score']]) {
    const f = S(id), v = f.value.trim();
    if (v === '' || !f.checkValidity()) { f.setAttribute('aria-invalid', 'true'); S('err-' + f.dataset.err).textContent = what + ' is a number from ' + lo + ' to ' + hi + '.'; f.focus(); return; }
    f.removeAttribute('aria-invalid');
  }
  const out = await call('/api/settings/search', body, btn, 'search');
  if (!out || !out.restarting) return;
  leaving = true;
  document.querySelector('main').innerHTML = out.stop_background
    ? '<h1>Background page stopped</h1><p>Double-click setup.command to open Job Radar again.</p>'
    : '<h1>Moving to the background…</h1><p>This page comes back in a few seconds. Keep the terminal window open until it says you can close it.</p>';
  if (!out.stop_background) { const until = Date.now() + 45000; const w = async () => { try { if ((await fetch('/settings', {cache: 'no-store'})).ok) { location.reload(); return; } } catch (_) {} if (Date.now() < until) setTimeout(w, 2000); else document.querySelector('main').innerHTML = '<h1>The page did not come back</h1><p>Double-click setup.command in the Job Radar folder to open it.</p>'; }; setTimeout(w, 4000); }
}
async function tickSave(x, url, body) {   // a single box that saves as you tick it, and says so
  const s = x.closest('section').querySelector('.saved'); if (s) s.textContent = 'Saving…';
  x.disabled = true; const r = await post(url, body); x.disabled = false;
  if (!r) { x.checked = x.defaultChecked; if (s) s.textContent = ''; return null; }
  x.defaultChecked = x.checked; if (s) s.textContent = 'Saved.'; return r;
}
async function saveUpdates(x) {
  await tickSave(x, '/api/settings/updates', {auto: x.checked});
}
async function saveComputer(x) {
  if (!stGuard(x.closest('section'), 'Saving this setting')) { x.checked = x.defaultChecked; return; }
  const out = await tickSave(x, '/api/settings/computer', {shared: x.checked});
  if (out) { leaving = true; location.href = out.url || '/settings'; }   // the page's private link changes
}
function paidHint() {                    // what the paid search can cost at this many jobs per query, from the lanes as they are now
  const box = S('s_cost'); if (!box) return; const d = box.dataset, n = Math.round(+S('s_limit').value || 0);
  if (!S('s_treg').checked) { box.textContent = 'The paid search is off: only the free job boards are searched, at no cost.'; return; }
  const states = [...document.querySelectorAll('#lanes select[data-state]')].map(x => x.value);
  const main = states.includes('every') ? +d.places * n : 0, extra = states.includes('extra') ? +d.places * +d.extra : 0, jobs = main + extra;
  if (!(n >= 3 && n <= 50)) { box.textContent = 'Write a number from 3 to 50 to see what it costs.'; return; }
  if (!jobs) { box.textContent = 'No kind of work is in the search, so the paid search asks for nothing.'; return; }
  const cost = Math.min(jobs * +d.cpj, +d.cap), every = +d.every || 1, month = cost * 30 / every;
  const usd = x => '$' + x.toFixed(2);
  box.textContent = 'Up to ' + jobs + ' paid postings a search (' + (main ? d.places + ' place group' + (+d.places === 1 ? '' : 's') + ' × ' + n : '')
    + (main && extra ? ', plus ' : '') + (extra ? extra + ' for the extra search' : '') + '): the paid part costs at most ' + usd(cost)
    + (jobs * +d.cpj > +d.cap ? ' (your cap)' : '') + ', at most ' + usd(month) + ' a month' + (every > 1 ? ' at one search every ' + every + ' days' : '') + '.'
    + (d.about ? ' A whole search costs ' + d.about + ' lately.' : '') + (d.week ? ' Paid search in the last 7 days: ' + d.week + '.' : '');
}
addEventListener('DOMContentLoaded', () => { if (S('s_cost')) { paidHint(); ['s_limit', 's_treg'].forEach(id => S(id).addEventListener('input', paidHint)); S('s_treg').addEventListener('change', paidHint); } });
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
  if (prompt('This deletes your profile: facts, documents, keys, saved roles and packets. Type DELETE to confirm.') !== 'DELETE') return;
  const out = await call('/api/settings/delete', {}, btn, 'delete');
  if (out) { leaving = true; document.querySelector('main').innerHTML = '<h1>Profile deleted</h1><p>Double-click setup.command to start again.</p>'; }
}
"""


FACTS_JS = """
function factOf(el) { return el.closest('.fact'); }
function factSay(row, text, undo) {        // the line says what happened, with Undo; it stays until the next change
  const s = row.querySelector(':scope > .said'); if (!s) return; s.textContent = text + ' ';
  if (undo) { const b = document.createElement('button'); b.className = 'quiet'; b.textContent = 'Undo'; b.setAttribute('aria-label', 'Undo: ' + text);
    b.onclick = async () => { b.disabled = true; if (await undo()) s.textContent = 'Undone.'; else b.disabled = false; }; s.append(b); }
}
async function factUndo(u) { return u ? await post('/api/settings/facts/undo', u) : null; }
function factWords(f) { return 'title' in f ? [f.title, f.org].filter(Boolean).join(', ') : f.text; }
function factEdit(b) {
  const row = factOf(b); if (row.querySelector('.fedit')) { row.querySelector('.fedit input,.fedit textarea').focus(); return; }
  const f = JSON.parse(row.dataset.f || '{}'), ed = document.createElement('div'), id = 'fe-' + row.dataset.id.replace(/\\W/g, '_');
  ed.className = 'fedit';
  const fields = 'title' in f ? [['title', 'Title'], ['org', 'Organisation'], ['start', 'From'], ['end', 'To']] : [['text', 'Your words']];
  fields.forEach(([k, l]) => { const lab = document.createElement('label'); lab.className = 'm'; lab.htmlFor = id + k; lab.textContent = l;
    const x = document.createElement(k === 'text' ? 'textarea' : 'input'); x.id = id + k; x.name = k; x.defaultValue = f[k] || '';
    if (k === 'start' || k === 'end') x.className = 'short';
    x.addEventListener('keydown', ev => { if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) factSave(ed.querySelector('[data-fsave]')); if (ev.key === 'Escape') factClose(row, true); });
    ed.append(lab, x); });
  if (row.dataset.what) { const h = document.createElement('p'); h.className = 'm'; h.textContent = 'Add what changed because of it: a result, a number, or who gained.'; ed.append(h); }
  const a = document.createElement('div'); a.className = 'acts';
  const sv = document.createElement('button'); sv.dataset.fsave = ''; sv.textContent = row.dataset.held ? 'Save and use it' : 'Save'; sv.onclick = () => factSave(sv);
  ed.addEventListener('input', () => sv.classList.toggle('p', [...ed.querySelectorAll('input,textarea')].some(x => x.value !== x.defaultValue)));   // Save fills once changed
  const cn = document.createElement('button'); cn.className = 'quiet'; cn.textContent = 'Cancel'; cn.onclick = () => factClose(row, true);
  a.append(sv, cn); ed.append(a);
  row.querySelectorAll(':scope > .ft, :scope > [data-res]').forEach(x => x.hidden = true);
  row.querySelector(':scope > .ft').after(ed); const x = ed.querySelector('input,textarea'); x.focus(); x.setSelectionRange(x.value.length, x.value.length);
}
function factClose(row, back) { const ed = row.querySelector('.fedit'); if (ed) ed.remove();
  row.querySelectorAll(':scope > .ft, :scope > [data-res]').forEach(x => x.hidden = false);
  if (back) { const b = row.querySelector('.fa button, [data-res] button'); if (b) b.focus(); } }
function factPaint(row, f, source, held) {   // the line as the file now has it, in every place it is shown
  document.querySelectorAll('.fact[data-id="' + CSS.escape(row.dataset.id) + '"]').forEach(r => {
    r.dataset.f = JSON.stringify(f); const fx = r.querySelector('.fx');
    if (fx && !r.classList.contains('head')) fx.textContent = factWords(f);
    else if (fx && 'title' in f) fx.textContent = factWords(f) + ((f.start || f.end) ? ' (' + [f.start, f.end].filter(Boolean).join('–') + ')' : '');
    const s = r.querySelector('.src'); if (s) s.textContent = 'Source: ' + (source || 'none');
    if (!held) { r.querySelectorAll('.chip.warn').forEach(c => { if (/OK/.test(c.textContent)) c.remove(); }); delete r.dataset.held; }
  });
}
async function factSave(b) {
  const row = factOf(b), ed = row.querySelector('.fedit'), body = {id: row.dataset.id};
  ed.querySelectorAll('input,textarea').forEach(x => body[x.name] = x.value);
  const was = {f: JSON.parse(row.dataset.f || '{}'), src: (row.querySelector('.src') || {}).textContent || '', held: !!row.dataset.held, html: row.innerHTML};
  b.disabled = true; const r = await post('/api/settings/facts/edit', body); b.disabled = false; if (!r) return;
  factClose(row, !row.closest('#held'));   // focus back on the line's Edit
  if (!r.changed && !was.held) { factSay(row, 'Nothing changed.'); return; }
  factPaint(row, r.f, r.source, r.held);
  if (!r.what) row.querySelectorAll('.chip').forEach(c => { if (/^says what/.test(c.textContent)) c.remove(); });
  const u = r.undo, back = async () => { const x = await factUndo(u); if (x) factPaint(row, was.f, was.src.replace(/^Source: /, ''), true); return x; };
  if (row.closest('#held')) { result(row, 'Saved in your words and used from the next packet on.', u ? back : null); return; }
  factSay(row, 'Saved. The next packet uses your words.', u ? back : null);
}
async function heldOk(b) {
  const row = factOf(b); b.disabled = true;
  const r = await post('/api/settings/facts/confirm', {ok: [row.dataset.id]}); if (!r) { b.disabled = false; return; }
  const list = [...document.querySelectorAll('#facts .fact[data-id="' + CSS.escape(row.dataset.id) + '"]')].map(x => [x, x.innerHTML]);
  factPaint(row, JSON.parse(row.dataset.f || '{}'), (row.querySelector('.src') || {}).textContent.replace(/^Source: /, ''), false);
  bump('held', -1);
  result(row, 'Used in résumés, letters and scoring from now on.', r.undo ? async () => { const x = await factUndo(r.undo);
    if (x) { list.forEach(([el, h]) => { el.innerHTML = h; el.dataset.held = 1; }); bump('held', 1); } return x; } : null);
}
async function factRemove(b) {
  const row = factOf(b), f = JSON.parse(row.dataset.f || '{}'), n = +row.dataset.under || 0, w = factWords(f);
  const name = '“' + (w.length > 70 ? w.slice(0, 70) + '…' : w) + '”' + (n ? ' and the ' + n + ' line' + (n === 1 ? '' : 's') + ' under it' : '');
  if (n && !confirm('Remove ' + name + ' from your facts? Résumés and letters stop using them. A copy of your facts is kept, and you can undo this.')) return;   // one line: Undo is enough
  b.disabled = true; const r = await post('/api/settings/facts/remove', {remove: [row.dataset.id]}); if (!r) { b.disabled = false; return; }
  const box = row.classList.contains('head') ? row.closest('.fgroup') : row;
  const also = [...document.querySelectorAll('.fact[data-id="' + CSS.escape(row.dataset.id) + '"]')].map(x => x.classList.contains('head') ? x.closest('.fgroup') : x).filter(x => x !== box && !x.contains(box));
  also.forEach(x => x.hidden = true); factCount(-(1 + n));
  result(box, 'Removed ' + name + '.', r.undo ? async () => { const x = await factUndo(r.undo); if (x) { also.forEach(y => y.hidden = false); factCount(1 + n); } return x; } : null);
}
function factCount(d) { const c = document.querySelector('#facts [data-f=all] .n'); if (c) c.textContent = Math.max(0, +c.textContent + d); }
function factFold(b) { const k = document.getElementById(b.getAttribute('aria-controls')), open = k.hidden; k.hidden = !open; b.setAttribute('aria-expanded', open);
  b.textContent = (open ? 'Hide' : 'Show') + ' its ' + b.dataset.n + ' line' + (b.dataset.n === '1' ? '' : 's'); }
let factMode = 'all';
function factShow(b) { if (!b) return; factMode = b.dataset.f;
  document.querySelectorAll('#facts [data-f].pill').forEach(x => { x.classList.toggle('on', x === b); x.setAttribute('aria-pressed', x === b); });
  const h = document.getElementById('fwhat'); if (h) h.hidden = factMode !== 'what'; factFilter(); }
function factFilter() {
  const q = (document.getElementById('ffind').value || '').trim().toLowerCase(), sec = document.getElementById('facts');
  const said = r => ((r.querySelector('.fx') || {}).textContent + ' ' + (r.querySelector('.src') || {}).textContent).toLowerCase();
  const ok = r => (factMode === 'all' || (factMode === 'held' && r.dataset.held) || (factMode === 'what' && r.dataset.what))
    && (!q || said(r).includes(q));
  let any = false;
  sec.querySelectorAll('.fgroup').forEach(g => { const rows = [...g.querySelectorAll('.fact')], hit = rows.map(ok), some = hit.some(Boolean);
    const whole = factMode === 'all' && q && hit[0];        // a role that matches shows all its lines
    rows.forEach((r, i) => r.hidden = !(whole || hit[i] || (i === 0 && some))); g.hidden = !some; });   // a matching line keeps its role above it
  const all = factMode === 'all' && !q;           // a find or a filter opens every role; the plain list keeps them folded as you left them
  sec.querySelectorAll('.fkids').forEach(k => { const b = sec.querySelector('[aria-controls="' + k.id + '"]'); k.hidden = all && b && b.getAttribute('aria-expanded') !== 'true'; if (b) b.hidden = !all; });
  sec.querySelectorAll('.fcard').forEach(c => { const v = [...c.querySelectorAll('.fgroup')].some(g => !g.hidden); c.hidden = !v; any = any || v; });
  document.getElementById('fnone').hidden = any;
}
"""


def _opts(name, choices, current, kind="radio"):
    cur = {x.strip() for x in re.split(r"[,;]", current)} if kind == "checkbox" else {current}
    return "<div class=opts>" + "".join(
        f"<label><input type={kind} name={name} value={v} {'checked' if v in cur else ''}> {t}</label>" for v, t in choices) + "</div>"


def _err(section):
    return f"<span class=err id=err-{section} role=alert></span>"


def _save(label, fn, cls=""):
    """A form's one Save, named for what it saves. It turns primary, with "Not saved yet" beside it, while the form
    holds changes that are not saved."""
    return (f"<div class=acts><button data-save{f' class={cls}' if cls else ''} onclick='{fn}(this)'>{label}</button>"
            "<span class='m saved' role=status></span></div>")


def preferences_section(ans):
    """Where and level: places, remote, work rights, languages, levels, companies to avoid."""
    q = setup._q
    remote = _opts("remote", (("europe", "Yes, in Europe"), ("worldwide", "Yes, anywhere"), ("my-country", "Only in my country"), ("no", "No")),
                   ans.get("remote", "europe"))
    levels = _opts("seniority", (("entry", "Entry"), ("junior", "Junior"), ("mid", "Mid"), ("senior", "Senior"),
                                 ("lead", "Lead / staff / principal"), ("executive", "Executive")), ans.get("seniority", ""), "checkbox")
    v = lambda k: e(ans.get(k, ""), quote=True)
    group = lambda name, label, hint, body: (f"<div class=q role=group aria-labelledby=gl-{name} id={name}><span class=gl id=gl-{name}>{label}</span>"
                                             + (f"<span class=m>{hint}</span>" if hint else "") + f"{body}<span class=err id=err-{name} role=alert></span></div>")
    return ("<section class=card id=where data-form><h2>Where and level</h2>"
            "<p class=m>Roles outside these are dropped before scoring, so they cost nothing.</p>"
            "<form id=prefs onsubmit='return false'>"
            + q("based_in", "Where are you based?", "City and country, for example Bucharest, Romania.",
                f"<input type=text id=based_in name=based_in value='{v('based_in')}' class=mid>")
            + group("remote", "Remote work?", "", remote)
            + q("relocate_to", "Places you would move to", "Separate places with a semicolon, for example Lisbon, Portugal; Berlin, Germany.",
                f"<input type=text id=relocate_to name=relocate_to value='{v('relocate_to')}'>")
            + q("work_rights", "Where do you have the right to work?", "For example EU, or UK, or US.",
                f"<input type=text id=work_rights name=work_rights value='{v('work_rights')}' class=short>")
            + q("languages", "Languages and levels", "The language line on your résumé. To remove a language, remove its line in your facts on Profile.",
                f"<input type=text id=languages name=languages value='{v('languages')}' class=mid>")
            + group("seniority", "Levels to search", "", levels)
            + q("avoid", "Companies to avoid", "Separate names with a semicolon. Their roles never reach your Radar.",
                f"<input type=text id=avoid name=avoid value='{v('avoid')}'>")
            + _err("where") + _save("Save where and level", "savePrefs") + "</form></section>")


def _tags(k, words, label, hint, add_label):
    chips = "".join(f"<li data-w='{e(w, quote=True)}'><span>{e(w)}</span><button type=button class=x aria-label='Remove {e(w, quote=True)}' "
                    "onclick='tagDel(this)'>×</button></li>" for w in words)
    return (f"<div class=q role=group aria-labelledby=gl-{k} id=titles-{k}><span class=gl id=gl-{k}>{label} "
            f"<span class=chip><span id=tl-n-{k}>{len(words)}</span></span></span><span class=m>{hint}</span>"
            f"<ul class=tags data-list={k}>{chips}</ul>"
            f"<div class=tagadd><input type=text id=add-{k} data-free data-tag={k} aria-label='{add_label}' aria-describedby=err-title_{k} "
            f"autocomplete=off maxlength=300 placeholder='Add a word or phrase'><button type=button onclick=\"tagAdd('{k}')\">Add</button></div>"
            f"<span class=err id=err-title_{k} role=alert></span><span class=m id=tl-said-{k} role=status></span>"
            f"<textarea hidden id=tl-{k} aria-label='{label}, as a list'>{e(json.dumps(words, ensure_ascii=False))}</textarea></div>")


def titles_section(cfg):
    """Title words: one list to look for, one never to show. The minus syntax stays in the file, not on screen."""
    inc, nev = title_lists(cfg)
    return ("<section class=card id=titles data-form><h2>Title words</h2>"
            "<p class=m>The first check every role meets, before it is scored or paid for.</p>"
            + _tags("include", inc, "Look for titles with", "A role is kept only when its title has one of these. Empty: any title.",
                    "Add a title word to look for")
            + f"<details class=never><summary>Never show titles with ({len(nev)})</summary>"
            + _tags("never", nev, "Never show titles with", "Dropped, unless a longer phrase you look for holds the word: "
                    "“design engineer” beats “engineer”.", "Add a title word never to show") + "</details>"
            + _err("titles") + _save("Save title words", "saveTitles") + "</section>")


def keys_section(p):
    env = p.read_env()

    def show(k):
        val = env.get(k)
        return f"<span class=chip id=kstate-{k}>{f'set, ends …{e(val[-4:])}' if val else 'not set'}</span>"
    q = setup._q
    return ("<section class=card id=keys data-form><h2>Keys</h2><p class=m>Stored only on this computer. Paste a new one to replace it.</p>"
            + q("ANTHROPIC_API_KEY", f"Anthropic API key {show('ANTHROPIC_API_KEY')}",
                "Claude scores roles and writes your packets with it. From "
                "<a href='https://console.anthropic.com/settings/keys' target=_blank rel=noopener>console.anthropic.com</a>.",
                "<input type=password id=k_anthropic autocomplete=off placeholder='Paste a key to replace it' class=mid>", "k_anthropic")
            + q("TREG_TOKEN", f"Treg token {show('TREG_TOKEN')}",
                "The paid search of career pages and LinkedIn. What it costs, and how many postings it asks for, is under "
                "<a href='/search#search'>Search, How often and how many</a>. "
                "<a href='https://treg.to/jobs-api' target=_blank rel=noopener>treg.to</a>",
                "<input type=password id=k_treg autocomplete=off placeholder='Paste a token to replace it' class=mid>", "k_treg")
            + _err("keys") + _save("Save keys", "saveKeys") + "</section>")


def search_section(p, cfg, plan=None):
    """How often and how many: the daily search, the background page, the paid search and what it costs, the lowest score."""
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
                 f"<label><input type=checkbox id=s_daily {'checked' if st['daily'] else ''}> Search for new roles every day at "
                 f"<input type=time id=s_time value='{e(st['time'])}' aria-label='Time of the daily search'></label>"
                 f"<label><input type=checkbox id=s_weekdays {'checked' if st['weekdays'] else ''}> Monday to Friday only</label></div></div>"
                 f"<div class=q><div class=opts><label><input type=checkbox id=s_bg {'checked' if st['background'] else ''}> "
                 "Keep this page running in the background (it starts when you log in)</label></div></div>")
    else:
        sched = "<p class=m>Daily search: run <code>radar schedule 08:00</code>, which prints the cron line to add.</p>"
    fit = cfg["rules"].get("fit_threshold", 6)
    token = p.read_env().get("TREG_TOKEN")              # the profile's own .env, as Keys shows it
    plan = plan or {}
    data = " ".join(f"data-{k}='{e(str(v), quote=True)}'" for k, v in plan.items())
    return ("<section class=card id=search data-form><h2>How often and how many</h2>"
            "<p class=m>More paid postings find more roles and cost more.</p>" + sched
            + "<div class=q><div class=opts><label><input type=checkbox id=s_treg " + ("checked" if on else "")
            + "> Search career pages and LinkedIn through Treg (paid)</label></div>"
            f"<span class=m id=s_treg_note>{'Your Treg token is set' if token else 'Needs a Treg token'} under <a href='/settings#keys'>Settings, Keys</a>. "
            "The free job boards are searched either way.</span></div>"
            + q("per_query_limit", "Paid postings per query", f"<span id=s_cost {data}>Every posting returned costs ${t.get('cost_per_job', 0.0015):g}.</span> From 3 to 50.",
                f"<input type=number id=s_limit data-err=per_query_limit min=3 max=50 step=1 required value='{e(str(t.get('per_query_limit', 10)))}' class=num>", "s_limit")
            + q("fit_threshold", "Lowest score to keep", "Out of 10, from the next search on. A lower number keeps more borderline roles.",
                f"<input type=number id=s_fit data-err=fit_threshold min=1 max=10 step=0.5 required value='{e(f'{float(fit):g}')}' class=num>", "s_fit")
            + _err("search") + _save("Save how often and how many", "saveSearch") + "</section>")


def updates_section(p, cfg):
    """Automatic updates (radar/update.py): on unless the person turns them off. The box saves as you tick it."""
    from . import update
    auto = cfg.get("update", {}).get("auto", True) is not False
    st = update.read_state()
    ver = update.version_on_disk()
    latest = st.get("latest", "")
    state = (f"{e(latest.lstrip('v'))} is available" if update.newer(latest, ver) else f"{e(ver)}, the latest" if latest else e(ver))
    checked = (f" Last checked {time.strftime('%d %b %H:%M', time.localtime(st['checked']))}." if st.get("checked") else "")
    notes = f"<a href='{update.NOTES_URL}v{e(ver)}' target=_blank rel=noopener>What is in {e(ver)}</a>"
    news = update.notice()
    return ("<section class=card id=updates><h2>Updates</h2>"
            f"<p>Version {state}.<span class=m>{checked} {notes}.</span></p>"
            + (f"<p class=m>{news}</p>" if news else "")
            + f"<div class=opts><label><input type=checkbox id=u_auto {'checked' if auto else ''} onchange='saveUpdates(this)'> Update Job Radar by itself "
            "when a new version comes out (about once a day; your profile is never changed)</label></div>"
            + _err("updates") + "<span class='m saved' role=status></span></section>")


def save_updates(p, auto):
    cur = p.config().get("update", {}).get("auto", True) is not False
    if cur != bool(auto):
        set_value(p.config_path, "update", "auto", bool(auto))
    return 200, {"ok": True}


def computer_section(p, cfg):
    """Who can open this page: saves as you tick it (the page's private link then changes)."""
    shared = bool(cfg["server"].get("require_key", True))
    return ("<section class=card id=computer><h2>Who can open this page</h2>"
            f"<div class=opts><label><input type=checkbox id=c_shared {'checked' if shared else ''} onchange='saveComputer(this)'> Other people log in "
            "to this computer (the page opens only through your private link; setup.command opens it for you)</label></div>"
            + _err("computer") + "<span class='m saved' role=status></span></section>")


def delete_section(p):
    return ("<section class=card id=delete><h2>Delete my profile</h2><p class=m>Deletes your facts, documents, keys, saved roles and packets "
            f"from this computer; it cannot be undone. Your profile lives in <code>{e(str(p.root))}</code>.</p>"
            + _err("delete") + "<div class=acts><button class=d onclick='deleteProfile(this)'>Delete my profile</button></div></section>")


def _facts_file(p):
    """(the fact file, its facts, held lines {id: why}, lines under each line {id: [facts]})."""
    text = p.facts_path.read_text()
    fx = tomllib.loads(text)
    fs = [f for f in fx.get("fact", []) if f.get("id")]
    held = dict(facts_mod.gated({"fact": fs})["held"])
    kids = {}
    for f in fs:
        if f.get("parent"):
            kids.setdefault(f["parent"], []).append(f)
    return text, fx, fs, held, kids


def _words(f):
    return ", ".join(x for x in (f.get("title"), f.get("org")) if x) if f.get("kind") == "role" else f.get("text", "")


def _under(fid, kids):
    """How many lines sit under a line (all levels)."""
    return sum(1 + _under(c["id"], kids) for c in kids.get(fid, []))


def _fact_attrs(f, kids, what=False, why=""):
    keys = ("title", "org", "start", "end") if f.get("kind") == "role" else ("text",)
    data = json.dumps({k: str(f.get(k, "")) for k in keys})
    return (f"data-id='{e(f['id'], quote=True)}' data-f='{e(data, quote=True)}' data-under={_under(f['id'], kids)}"
            + (" data-what=1" if what else "") + (" data-held=1" if why else ""))


def _fact_line(f, kids, why, label=None, head=False):
    """One fact: its words, where it was found, Edit and Remove."""
    from .app import says_what
    words = label or _words(f)
    what = f.get("kind") == "bullet" and says_what(f.get("text", ""))
    short = e(_words(f)[:60], quote=True)
    badge = ("<span class='chip warn'>waits for your OK (at the top)</span>" if why == "marked to confirm" else
             f"<span class='chip warn'>not used yet: {e(why)}</span>" if why else "")
    if what:
        badge += "<span class=chip>says what, not what changed</span>"
    return (f"<div class='fact{' head' if head else ''}' {_fact_attrs(f, kids, what, why)}>"
            f"<div class=ft><span class=fx>{e(words)}</span><span class=fa>"
            f"<button class=quiet onclick='factEdit(this)' aria-label='Edit: {short}'>Edit</button>"
            f"<button class='quiet d' onclick='factRemove(this)' aria-label='Remove: {short}'>Remove</button></span></div>"
            f"<div class=meta>{badge}<span class='m src'>Source: {e(f.get('source', '') or 'none')}</span></div>"
            "<span class='m said' role=status></span></div>")


def held_section(p):
    """Facts waiting for your OK, first on Profile, and only when there are some: Right, Wrong, or Edit."""
    try:
        _, fx, fs, held, kids = _facts_file(p)
    except (OSError, ValueError):
        return ""
    rows = [f for f in fs if held.get(f["id"]) == "marked to confirm"]
    if not rows:
        return ""
    n, others = len(rows), sum(1 for w in held.values() if w != "marked to confirm")
    items = "".join(
        f"<div class='card fact' {_fact_attrs(f, kids, why='marked to confirm')}><div class=ft><span class=fx>{e(_words(f))}</span></div>"
        f"<div class=meta><span class='m src'>Source: {e(f.get('source', '') or 'none')}</span></div>"
        f"<div class=acts data-res><button onclick='heldOk(this)' aria-label='Right, use it: {e(_words(f)[:60], quote=True)}'>Right: use it</button>"
        f"<button class=quiet onclick='factEdit(this)' aria-label='Edit, then use it: {e(_words(f)[:60], quote=True)}'>Edit, then use it</button>"
        f"<button class='quiet d' onclick='factRemove(this)' aria-label='Wrong, remove it: {e(_words(f)[:60], quote=True)}'>Wrong: remove it</button></div>"
        "<span class='m said' role=status></span></div>" for f in rows)
    return (f"<section class='card gap' id=held><h2>{n} fact{'s wait' if n != 1 else ' waits'} for your OK</h2>"
            f"<p class=m>Your documents disagree here; résumés and letters leave {'them' if n != 1 else 'it'} out until you say which is right.</p>"
            + items + (f"<p class=m>{others} other line{'s are' if others != 1 else ' is'} not used yet (no source, or a [TODO]). "
                       "<button class=quiet onclick=\"factShow(document.querySelector('[data-f=held]'));location.hash='facts'\">Show "
                       f"{'them' if others != 1 else 'it'}</button></p>" if others else "") + "</section>")


def facts_section(p):
    """All facts, open, with a filter: each line editable in place and removable, with Undo."""
    try:
        text, fx, fs, held, kids = _facts_file(p)
    except (OSError, ValueError):
        return "<section class=card id=facts><h2>All facts</h2><p class=m>Your fact file could not be read.</p></section>"
    shown, out = set(), []

    def group(f, label=None, head=False):
        shown.add(f["id"])
        under = []
        for c in kids.get(f["id"], []):
            shown.add(c["id"])
            under.append(_fact_line(c, kids, held.get(c["id"], "")))
        top = _fact_line(f, kids, held.get(f["id"], ""), label, head)
        if head and under:                   # a role's lines fold under it, with their count: the list stays short
            fk = "fk-" + re.sub(r"[^\w-]", "_", f["id"])
            n = len(under)
            return (f"<div class=fgroup>{top}<button class='quiet fold' aria-expanded=false aria-controls='{fk}' data-n={n} onclick='factFold(this)'>"
                    f"Show its {n} line{'s' if n != 1 else ''}</button><div class=fkids id='{fk}' hidden>{''.join(under)}</div></div>")
        return "<div class=fgroup>" + top + "".join(under) + "</div>"

    def role_label(r):
        dates = "–".join(x for x in (r.get("start", ""), r.get("end", "")) if x)
        head = _words(r) + (f" ({dates})" if dates else "")
        return head + (" (extra, at the end of the résumé)" if facts_mod.is_section(r) and r.get("extra") else "")

    for title, rs in (("Experience", [f for f in fs if f.get("kind") == "role" and not facts_mod.is_section(f)]),
                      ("Sections: research, tools, projects", [f for f in fs if facts_mod.is_section(f)])):
        if rs:
            out.append(f"<div class='card fcard'><h3>{title}</h3>" + "".join(group(r, role_label(r), True) for r in rs) + "</div>")
    for title, kind in (("Summaries", "summary"), ("Education", "education"), ("Courses", "course"), ("Mentoring", "mentoring"),
                        ("Skills", "skill"), ("Languages", "language"), ("Awards", "award"),
                        ("Answers kept as facts (letters may cite them; never printed on the résumé)", "answer")):
        top = [f for f in fs if f.get("kind") == kind and not f.get("parent")]
        if top:
            out.append(f"<div class='card fcard'><h3>{title}</h3>" + "".join(group(f) for f in top) + "</div>")
    rest = [f for f in fs if f["id"] not in shown]
    if rest:
        out.append("<div class='card fcard'><h3>Other lines</h3>" + "".join(group(f) for f in rest) + "</div>")
    nheld = sum(1 for f in fs if f["id"] in held)
    from .app import says_what
    nwhat = sum(1 for f in fs if f.get("kind") == "bullet" and says_what(f.get("text", "")))
    pill = lambda key, label, n, on=False: (f"<button class='pill{' on' if on else ''}' data-f={key} aria-pressed={'true' if on else 'false'} "
                                            f"onclick='factShow(this)'>{label} <span class=n>{n}</span></button>")
    return ("<section class=card id=facts><h2>All facts</h2>"
            "<p class=m>Résumés and letters are built only from these lines. Edit one and the next packet uses your words.</p>"
            "<div class=fbar><label class=m for=ffind>Find a fact</label><input type=search id=ffind oninput='factFilter()' autocomplete=off>"
            "<span class=views role=group aria-label='Which facts'>"
            + pill("all", "All", len(fs), True) + (pill("held", "Not used yet", nheld) if nheld else "")
            + (pill("what", "No result stated", nwhat) if nwhat else "") + "</span></div>"
            "<p class=m id=fwhat hidden>These lines say what you did, not what changed because of it. Add the result, a number, "
            "or who gained, and résumés and letters can say it too.</p>"
            + "".join(out) + "<p class=empty id=fnone hidden>No fact matches.</p></section>")


YOU = [(r"\b(he|she) (was|is|has|does|wasn't|isn't|hasn't|doesn't)\b", lambda m: "you " + {"was": "were", "is": "are", "has": "have", "does": "do",
        "wasn't": "weren't", "isn't": "aren't", "hasn't": "haven't", "doesn't": "don't"}[m.group(2).lower()]),
       (r"\b(he|she)'s\b", lambda m: "you're"), (r"\b(him|her)self\b", lambda m: "yourself"), (r"\b(he|she)\b", lambda m: "you"),
       (r"\bhim\b", lambda m: "you"), (r"\b(his|hers)\b", lambda m: "your" if m.group(1).lower() == "his" else "yours")]


def to_you(t, fx=None):
    """The check's notes speak of the person in the third person ("says he led"); on screen they speak to you."""
    out = str(t or "")
    for pat, rep in YOU:
        out = re.sub(pat, lambda m: (lambda r: r[:1].upper() + r[1:] if m.group(0)[:1].isupper() else r)(rep(m)), out, flags=re.I)
    if "she" in str(((fx or {}).get("person") or {}).get("pronouns", "")).lower():
        out = re.sub(r"\bher\b", "your", out)
    return out


CLAUDE_ASK = "update my Job Radar profile"


def _built(p, text=None):
    """'81 facts from 15 documents · last built 3 Dec 2026'."""
    import datetime as dt
    files = sorted(x.name for x in p.sources.iterdir()) if p.sources.exists() else []
    try:
        text = text if text is not None else p.facts_path.read_text()
        fs = [f for f in tomllib.loads(text).get("fact", []) if f.get("id")]
        m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text.splitlines()[0] if text else "")
        built = dt.date.fromisoformat(m.group(1)) if m else dt.date.fromtimestamp(p.facts_path.stat().st_mtime)
        when = f" · last built {built:%-d %b %Y}"
    except (OSError, ValueError):
        fs, when = [], ""
    return f"{len(fs)} facts from {len(files)} document{'s' if len(files) != 1 else ''}{when}"


def person_head(p):
    """Who the profile is, first on Profile: name, headline, how to reach you, and what the facts were built from."""
    try:
        per = tomllib.loads(p.facts_path.read_text()).get("person", {})
    except (OSError, ValueError):
        return ""
    contact = " · ".join(e(x) for x in [per.get("email", ""), per.get("phone", "")] + list(per.get("links", [])) if x)
    rights = f" Work rights: {e(per.get('work_rights', ''))}." if per.get("work_rights") else ""
    return (f"<div class=person><p class=pname><b>{e(per.get('name', ''))}</b> <span class=m>{e(per.get('headline', ''))}</span></p>"
            f"<p class=m>{contact}</p><p class=m>{e(per.get('work_preference', ''))}{rights} <a href='/search#where'>Change where you can work</a></p>"
            f"<p class=m>{_built(p)}</p></div>")


def documents_section(p, notice=""):
    """Where these came from: the documents, what the last check changed, and how to update them (with Claude, or here)."""
    files = sorted(x.name for x in p.sources.iterdir()) if p.sources.exists() else []
    q = setup._q
    try:
        text, fx, fs, held, kids = _facts_file(p)
        todo, changed = setup._header_lists(text)
        draft = []
        d = p.data / "onboard-draft.json"
        if d.exists():
            try:
                draft = json.loads(d.read_text())["result"]["facts"]
            except (ValueError, KeyError, TypeError):
                pass
        todo, changed = setup._with_texts(todo, fx, draft), setup._with_texts(changed, fx, draft)
        todo, changed = [to_you(t, fx) for t in todo], [to_you(t, fx) for t in changed]
    except (OSError, ValueError):
        todo, changed = [], []
    chip = lambda label, t, name: (f"<button data-c='{e(t, quote=True)}' aria-label='{e(name, quote=True)}' onclick='cp(this)'>"
                                   f"<span data-label>{e(label)}</span></button>")
    notes = ""
    if todo or changed:
        notes = (f"<details><summary>What the last check changed or could not confirm ({len(todo) + len(changed)})</summary>"
                 + (f"<p class=m>Your documents disagree here, or something could not be checked; the file uses one value. "
                    "Read these against your CV.</p><ul>" + "".join(f"<li>{e(t)}</li>" for t in todo) + "</ul>" if todo else "")
                 + (f"<p class=m>The independent check compared every line with your documents and changed these.</p><ul>"
                    + "".join(f"<li>{e(t)}</li>" for t in changed) + "</ul>" if changed else "") + "</details>")
    return ("<section class=card id=documents><h2>Where these came from</h2>" + notice
            + (f"<details><summary>Show the {len(files)} documents</summary><ul>" + "".join(f"<li>{e(x)}</li>" for x in files) + "</ul></details>"
               if files else "") + notes
            + "<h3>Update with Claude</h3><p>New work or a new CV: open the Job Radar folder in Claude Code (or the Code tab of the Claude app) and ask <b>“"
            f"{CLAUDE_ASK}”</b>. It runs on your Claude plan, and a second Claude checks every line.</p>"
            "<div class=acts>" + chip("Copy the request", CLAUDE_ASK, "Copy the request: " + CLAUDE_ASK)
            + chip("Copy the folder", str(profile.REPO), "Copy the folder: " + str(profile.REPO)) + "</div>"
            f"<p class=m>The folder: <code>{e(str(profile.REPO))}</code></p>"
            "<details><summary class=m>No Claude Code? Rebuild here instead (uses your API key, about $0.25)</summary><form id=docs onsubmit='return false'>"
            + q("cv", "A new CV (replaces your documents)", "PDF works best. Leave empty to only add LinkedIn files.",
                "<input type=file id=cv name=cv accept='.pdf,.png,.jpg,.jpeg,.webp,.txt,.md'>")
            + q("linkedin", "LinkedIn files to add", "More &rarr; Save to PDF on your profile, or screenshots.",
                "<input type=file id=linkedin name=linkedin multiple accept='.pdf,.png,.jpg,.jpeg,.webp'>")
            + _err("documents") + "<div class=acts><button onclick='rebuildDocs(this)'>Rebuild my facts</button></div></form></details>"
            f"<details><summary class=m>Edit the file yourself</summary><p class=m>It is <code>{e(str(p.facts_path))}</code>. "
            "Add a line only with a source you could show an employer. A dated copy is kept in the data folder before every change "
            "made on this page.</p></details></section>")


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
    cfg = act.config()
    return ("<header class=ph><h1>Settings</h1><p class=m>Your keys, updates and who can open this page.</p></header>"
            + keys_section(act) + updates_section(act, cfg) + computer_section(act, cfg) + delete_section(act)
            + f"<script>{SETTINGS_JS}</script>"
            "<script>(function(){const to={documents:'/profile#documents',facts:'/profile#facts',standing:'/profile#standing',"
            "where:'/search#where',search:'/search#search',lanes:'/search#lanes'}[location.hash.slice(1)];if(to)location.replace(to)})()</script>")


def _rebuild_notice():
    job = setup.JOB
    if not job["error"]:
        return ""
    return (f"<div class='note warn'><span><b>The last rebuild stopped</b><p>{e(job['error'])}</p><p class=m>Your facts and documents "
            "are as they were. Fix the cause (for example the key under Settings, Keys), then rebuild again.</p></span></div>")


def profile_sections(act):
    """Profile's facts parts: waiting for your OK, all facts, where they came from."""
    return (held_section(act) + facts_section(act) + documents_section(act, _rebuild_notice())
            + f"<script>{SETTINGS_JS}{FACTS_JS}</script>")


def search_sections(act, plan=None):
    """The Search tab's forms: where and level, title words, how often and how many (plan: what the paid search asks for)."""
    cfg = act.config()
    return (preferences_section(load_answers(act)) + titles_section(cfg) + search_section(act, cfg, plan)
            + f"<script>{SETTINGS_JS}</script>")
