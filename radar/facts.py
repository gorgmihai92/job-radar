"""The sourced fact file and the one-page résumé renderer."""
import html
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from . import profile
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def load(path=None):
    with open(path or profile.active().facts_path, "rb") as f:
        d = tomllib.load(f)
    d.setdefault("fact", [])
    d.setdefault("variants", {"full": {"label": "Full CV", "tags": ["*"]}})
    d["by_id"] = {f["id"]: f for f in d["fact"]}
    return d


PLACEHOLDER = re.compile(r"\[(?:todo|fill|tbd|check|confirm|source)\b[^\]]*\]|\b(?:TODO|TBD|FIXME|XXX)\b|\?\?\?", re.I)


def held_reason(f):
    """Why a fact may not reach a résumé, letter or the scorer yet ('' when it may)."""
    if f.get("hold"):
        return "marked to confirm"
    if not str(f.get("source", "")).strip():
        return "no source"
    if any(PLACEHOLDER.search(str(f.get(k, ""))) for k in ("text", "title", "org", "start", "end", "source")):
        return "has a placeholder"
    return ""


def gated(fx):
    """The fact file as applications may use it: held lines left out, and lines under a held role with them.
    -> a copy with d["held"] = [(id, reason)]."""
    held = {f["id"]: held_reason(f) for f in fx["fact"] if held_reason(f)}
    changed = True
    while changed:
        changed = False
        for f in fx["fact"]:
            if f["id"] not in held and f.get("parent") in held:
                held[f["id"]] = "the line above it is held"
                changed = True
    d = dict(fx)
    d["fact"] = [f for f in fx["fact"] if f["id"] not in held]
    d["by_id"] = {f["id"]: f for f in d["fact"]}
    d["held"] = list(held.items())
    return d


def check(fx):
    """Problems that would let unsourced text into an application."""
    probs, seen = [], set()
    for f in fx["fact"]:
        if f["id"] in seen:
            probs.append(f"duplicate id {f['id']}")
        seen.add(f["id"])
        if not str(f.get("source", "")).strip():
            probs.append(f"{f['id']}: no source")
        if f.get("kind") == "bullet" and f.get("parent") not in fx["by_id"]:
            probs.append(f"{f['id']}: parent {f.get('parent')!r} is not a fact id")
    probs += [f"{i}: start or end date not understood (use e.g. Mar 2023, 2023, 03/2023 or present)" for i in bad_dates(fx)]
    return probs


def _in_variant(f, v):
    tags = v.get("tags", ["*"])
    return "*" in tags or bool(set(f.get("tags", [])) & set(tags))


def _dates(f):
    return "–".join(str(x) for x in (f.get("start"), f.get("end")) if x)


def _role_line(f):
    head = ", ".join(x for x in (f.get("title", ""), f.get("org", "")) if x)
    return head + (f" ({_dates(f)})" if _dates(f) else "")


MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _month(v, end=False, today=None):
    """'Mar 2023' / '2023' / '03/2023' / '2023-03' / '1 Mar 2020' / 'present' -> months since year 0, or None."""
    import datetime as dt
    import re as _re
    t = today or dt.date.today()
    s = str(v or "").strip().lower()
    if s in ("present", "now", "current", "ongoing", "today", "to date", "to present"):
        return t.year * 12 + t.month
    m = _re.fullmatch(r"(\d{1,2})[/.](\d{4})", s) or None
    if m:
        month, year = int(m.group(1)), int(m.group(2))
    elif (m := _re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", s)):
        year, month = int(m.group(1)), int(m.group(2))
    else:
        parts = s.replace(",", " ").split()
        if not parts or not _re.fullmatch(r"\d{4}", parts[-1]):
            return None
        year = int(parts[-1])
        names = [MONTHS.get(x[:3]) for x in parts[:-1] if x[:3] in MONTHS]
        month = names[0] if names else (12 if end else 1)
    if not (1950 <= year <= t.year + 1 and 1 <= month <= 12):
        return None
    return year * 12 + month


def bad_dates(fx):
    """Roles whose dates cannot be read. A section entry (projects, volunteering) with no dates at all is fine."""
    def bad(f):
        if f.get("family") == "section" and f.get("start") and not f.get("end"):   # a project in one year: "2019"
            return _month(f.get("start")) is None
        return _month(f.get("start")) is None or _month(f.get("end"), end=True) is None
    return [f["id"] for f in fx["fact"] if f.get("kind") == "role" and (f.get("start") or f.get("end")) and bad(f)]


def experience_totals(fx, today=None):
    """Years per role family, from role dates (overlaps counted once; internships left out).
    A role's `family` field (e.g. "design", "business analysis") groups it; default "work"."""
    fams = {}
    for f in fx["fact"]:
        if f.get("kind") != "role" or f.get("family") == "section" or re.search(r"\b(intern|internship|trainee|praktikant)\b", str(f.get("title", "")), re.I):
            continue
        a, b = _month(f.get("start"), today=today), _month(f.get("end"), end=True, today=today)
        if a and b and b >= a:
            fams.setdefault(f.get("family") or "work", []).append((a, b))
    parts = []
    for fam, spans in sorted(fams.items(), key=lambda kv: -sum(b - a for a, b in kv[1])):
        spans.sort()
        total, cur = 0, None
        for a, b in spans:
            if cur and a <= cur[1]:
                cur = (cur[0], max(cur[1], b))
            else:
                if cur:
                    total += cur[1] - cur[0] + 1
                cur = (a, b)
        total += cur[1] - cur[0] + 1
        parts.append(f"{_span(total)} in {fam} roles")
    if len(parts) > 1:
        all_spans = sorted(s for v in fams.values() for s in v)
        total, cur = 0, None
        for a, b in all_spans:
            if cur and a <= cur[1]:
                cur = (cur[0], max(cur[1], b))
            else:
                if cur:
                    total += cur[1] - cur[0] + 1
                cur = (a, b)
        total += cur[1] - cur[0] + 1
        parts.append(f"{_span(total)} of work in total")
    return ", ".join(parts)


def _span(months):
    years = int(months / 12 + 0.5)
    if years >= 1:
        return f"about {years} year{'s' if years != 1 else ''}"
    return f"about {months} month{'s' if months != 1 else ''}"


def search_summary(fx, limit=600):
    """What the job search is told about the person: their work, never their name, contact details,
    location, work rights or languages (this text goes to Treg/Hirebase)."""
    summ = [f for f in fx["fact"] if f.get("kind") == "summary"]
    full = [f for f in summ if "full" in f.get("tags", [])]
    if summ:
        return (full or summ)[0]["text"][:limit]
    p = fx.get("person", {})
    titles = [f.get("title", "") for f in fx["fact"] if f.get("kind") == "role" and f.get("start")][:4]
    return ". ".join(x for x in [p.get("headline", "")] + titles if x)[:limit]  # job titles only: no employers


def profile_text(fx):
    """Compact profile for the scorer: kept small and stable so it caches."""
    p = fx.get("person", {})
    lines = [f"{p.get('name', '')}: {p.get('headline', '')}." + (f" Based in {p['location']}." if p.get("location") else "")]
    if p.get("work_preference"):
        lines.append("Where they can work: " + p["work_preference"])
    if p.get("work_rights"):
        lines.append("Work rights: " + p["work_rights"])
    if p.get("direction"):
        lines.append("Direction they are moving in (their own words): " + p["direction"])
    langs = [f["text"] for f in fx["fact"] if f.get("kind") == "language"]
    if langs:
        lines.append("Languages: " + "; ".join(langs))
    totals = p.get("experience_totals") or experience_totals(fx)
    if totals:
        lines.append("Experience totals: " + totals)
    for f in fx["fact"]:
        k = f.get("kind")
        if k == "role":
            lines.append("Role: " + _role_line(f))
        elif k in ("summary", "bullet", "education", "course", "mentoring", "skill", "language", "award", "answer"):
            lines.append(f"{k.capitalize()}: {f['text']}")
    return "\n".join(lines)


def facts_text(fx):
    """Full fact list with ids, for the packet writer to cite."""
    p = fx.get("person", {})
    out = [f"[person] {p.get('name', '')}, {p.get('headline', '')}, {p.get('location', '')}"]
    totals = p.get("experience_totals") or experience_totals(fx)
    if totals:
        out.append(f"[person] Experience totals: {totals}")
    out.append("Variants: " + ", ".join(f"{k} ({v.get('label', k)})" for k, v in fx["variants"].items()))
    for f in fx["fact"]:
        if f.get("kind") == "role":
            ctx = f" Company context: {f['context']}" if f.get("context") else ""
            out.append(f"[{f['id']}] role: {_role_line(f)}.{ctx}")
        else:
            par = f" (under {f['parent']})" if f.get("parent") else ""
            out.append(f"[{f['id']}] {f.get('kind')}{par}: {f['text']}")
    return "\n".join(out)


def select(fx, variant, chosen_ids=None, max_bullets=11):
    """Fact ids for a résumé: Claude's picks (only real ids), else the variant default."""
    v = fx["variants"].get(variant) or fx["variants"].get("full") or {"tags": ["*"]}
    ids = [i for i in (chosen_ids or []) if i in fx["by_id"]]
    if not ids:
        ids = [f["id"] for f in fx["fact"] if _in_variant(f, v)]
    # parents of chosen bullets are always shown
    for i in list(ids):
        par = fx["by_id"][i].get("parent")
        if par and par not in ids:
            ids.append(par)
    if "*" in v.get("tags", []):
        max_bullets = 99  # the full CV may run to two pages
    bullets = [i for i in ids if fx["by_id"][i].get("kind") == "bullet"]
    drop = set(bullets[max_bullets:])
    return [i for i in ids if i not in drop]


def render_html(fx, ids, title_hint=""):
    p = fx.get("person", {})
    e = html.escape
    chosen = [fx["by_id"][i] for i in ids]
    order = [f["id"] for f in fx["fact"]]  # keep fact-file order
    chosen.sort(key=lambda f: order.index(f["id"]))
    sec = lambda kind: [f for f in chosen if f.get("kind") == kind]
    parts = [_header(fx)]
    for f in sec("summary")[:1]:
        parts.append(f"<p class=sum>{e(f['text'])}</p>")
    roles = sec("role")
    if roles:
        parts.append("<h2>Experience</h2>")
        for r in roles:
            bl = [b for b in sec("bullet") if b.get("parent") == r["id"]]
            org = f", {e(r['org'])}" if r.get("org") else ""
            parts.append(f"<div class=role><div class=rt><div><b>{e(r.get('title', ''))}</b>{org}</div>"
                         f"<span>{e(_dates(r))}</span></div>"
                         + ("<ul>" + "".join(f"<li>{e(b['text'])}</li>" for b in bl) + "</ul>" if bl else "") + "</div>")
    for kind, label in (("education", "Education"), ("course", "Courses"), ("mentoring", "Mentoring"), ("award", "Awards"), ("skill", "Skills"), ("language", "Languages")):
        fs = sec(kind)
        if fs:
            parts.append(f"<h2>{label}</h2><p>" + "<br>".join(e(f["text"]) for f in fs) + "</p>")
    css = """@page{size:A4;margin:12mm 15mm}body{font:10.5pt/1.32 Helvetica,'Helvetica Neue',Arial,sans-serif;color:#111;margin:0}
h1{font-size:20pt;margin:0}h2{font-size:10pt;text-transform:uppercase;letter-spacing:.08em;border-bottom:1px solid #999;margin:12px 0 5px;padding-bottom:2px}
.h{margin:2px 0;font-weight:600}.c{margin:0;color:#444;font-size:9.5pt}.sum{margin:10px 0 0}.role{margin:0 0 6px}
.rt{display:flex;justify-content:space-between}.rt span{color:#444}ul{margin:3px 0 0 16px;padding:0}li{margin:1px 0}p{margin:0}"""
    return f"<!doctype html><html><head><meta charset=utf-8><title>{e(p.get('name', ''))} {e(title_hint)}</title><style>{css}</style></head><body>{''.join(parts)}</body></html>"


def _header(fx):
    p, e = fx.get("person", {}), html.escape
    contact = [p.get("location", ""), p.get("email", ""), p.get("phone", "")] + p.get("links", [])
    return (f"<header><h1>{e(p.get('name', ''))}</h1><p class=h>{e(p.get('headline', ''))}</p>"
            f"<p class=c>{' · '.join(e(x) for x in contact if x)}</p></header>")


def render_letter_html(fx, paragraphs, company, title, date=None):
    """Cover letter in the résumé's style. Paragraph text is the packet's, verbatim."""
    import datetime as dt
    e = html.escape
    name = fx.get("person", {}).get("name", "")
    d = date or dt.date.today()
    body = "".join(f"<p>{e(t)}</p>" for t in paragraphs)
    css = """@page{size:A4;margin:16mm 20mm}body{font:11pt/1.5 Helvetica,'Helvetica Neue',Arial,sans-serif;color:#111;margin:0}
h1{font-size:20pt;margin:0}.h{margin:2px 0;font-weight:600}.c{margin:0;color:#444;font-size:9.5pt}
header{border-bottom:1px solid #999;padding-bottom:8px;margin-bottom:22px}.meta{color:#444;margin:0 0 4px}
.re{font-weight:600;margin:14px 0 16px}p{margin:0 0 11px}.sign{margin-top:20px}"""
    return (f"<!doctype html><html><head><meta charset=utf-8><title>{e(name)} – cover letter, {e(title)}, {e(company)}</title>"
            f"<style>{css}</style></head><body>{_header(fx)}"
            f"<p class=meta>{d.day} {d:%B %Y}</p><p class=meta>{e(company)}</p>"
            f"<p class=re>Application: {e(title)}</p><p>Dear {e(company)} team,</p>{body}"
            f"<p class=sign>Kind regards,<br>{e(name)}</p></body></html>")


def render_letter(fx, paragraphs, company, title, name):
    return _write(render_letter_html(fx, paragraphs, company, title), name)


def pages(pdf):
    """Page count of a PDF written by Chrome (0 when it cannot tell)."""
    try:
        data = Path(pdf).read_bytes()
    except OSError:
        return 0
    return len(re.findall(rb"/Type\s*/Page(?![s\w])", data))


def render(fx, ids, name, title_hint=""):
    """Write HTML and, when Chrome is present, a PDF. Returns the path to show."""
    return _write(render_html(fx, ids, title_hint), name)


def _write(page, name):
    out = profile.active().documents
    out.mkdir(parents=True, exist_ok=True)
    h = out / f"{name}.html"
    h.write_text(page, encoding="utf-8")
    chrome = CHROME if Path(CHROME).exists() else shutil.which("chromium") or shutil.which("google-chrome")
    if chrome:
        pdf = out / f"{name}.pdf"
        try:
            subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                            f"--print-to-pdf={pdf}", h.as_uri()], check=True, capture_output=True, timeout=60)
            return pdf
        except (subprocess.SubprocessError, OSError):
            pass
    return h
