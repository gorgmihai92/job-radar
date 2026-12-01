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


def is_section(f):
    """A role-like entry that groups lines which are not a job: research, tools, projects, essays."""
    return f.get("kind") == "role" and f.get("family") == "section"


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
    titles = [f.get("title", "") for f in fx["fact"] if f.get("kind") == "role" and f.get("start") and not is_section(f)][:4]
    return ". ".join(x for x in [p.get("headline", "")] + titles if x)[:limit]  # job titles only: no employers


def profile_text(fx):
    """Compact profile for the scorer: kept small and stable so it caches."""
    p = fx.get("person", {})
    lines = [f"{p.get('name', '')}: {p.get('headline', '')}." + (f" Based in {p['location']}." if p.get("location") else "")]
    if p.get("pronouns"):
        lines.append("Pronouns: " + p["pronouns"])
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
            lines.append(("Section: " if is_section(f) else "Role: ") + _role_line(f))
        elif k in ("summary", "bullet", "education", "course", "mentoring", "skill", "language", "award", "answer"):
            lines.append(f"{k.capitalize()}: {f['text']}")
    return "\n".join(lines)


def facts_text(fx):
    """Full fact list with ids, for the packet writer to cite."""
    p = fx.get("person", {})
    out = [f"[person] {p.get('name', '')}, {p.get('headline', '')}, {p.get('location', '')}"]
    if p.get("pronouns"):
        out.append(f"[person] Pronouns: {p['pronouns']}")
    totals = p.get("experience_totals") or experience_totals(fx)
    if totals:
        out.append(f"[person] Experience totals: {totals}")
    out.append("Variants: " + ", ".join(f"{k} ({v.get('label', k)})" for k, v in fx["variants"].items()))
    for f in fx["fact"]:
        if is_section(f):   # not a job: its lines get their own heading on the résumé
            where = "an extra section at the end of the résumé" if f.get("extra") else "its own section after Experience"
            out.append(f"[{f['id']}] section (not a job, {where}): {_role_line(f)}")
        elif f.get("kind") == "role":
            ctx = f" Company context: {f['context']}" if f.get("context") else ""
            out.append(f"[{f['id']}] role: {_role_line(f)}.{ctx}")
        else:
            par = f" (under {f['parent']})" if f.get("parent") else ""
            out.append(f"[{f['id']}] {f.get('kind')}{par}: {f['text']}")
    return "\n".join(out)


def select(fx, variant, chosen_ids=None, max_bullets=11):
    """Fact ids for a résumé: Claude's picks (only real ids), else the variant default."""
    v = fx["variants"].get(variant) or fx["variants"].get("full") or {"tags": ["*"]}
    ids = list(dict.fromkeys(i for i in (chosen_ids or []) if i in fx["by_id"]))   # each fact once
    if not ids:
        ids = [f["id"] for f in fx["fact"] if _in_variant(f, v)]
    # education and languages are always on the résumé (the variant's own), whatever was picked
    ids += [f["id"] for f in fx["fact"] if f.get("kind") in ("education", "language") and _in_variant(f, v) and f["id"] not in ids]
    # parents of chosen bullets are always shown (a parent id that is not a fact is left out, not looked up)
    for i in list(ids):
        par = fx["by_id"][i].get("parent")
        if par and par in fx["by_id"] and par not in ids:
            ids.append(par)
    if "*" in v.get("tags", []):
        max_bullets = 99  # the full CV may run to two pages
    bullets = [i for i in ids if fx["by_id"][i].get("kind") == "bullet"]
    drop = set(bullets[max_bullets:])
    return [i for i in ids if i not in drop]


YEARS = re.compile(r"(?:\b(?:[A-Z][a-z]{2,8}\s)?\d{4}\s*[–-]\s*(?:(?:[A-Z][a-z]{2,8}\s)?\d{4}|present)\b|\b\d{4}\b)")


def _entry(text):
    """'MA in X (Mind the Brain, 2024–2026), School. Thesis: …' -> ('MA in X (Mind the Brain)', '2024–2026', 'School. Thesis: …').
    The words stay the fact's own; only the years move to the right. None when the text has no years in brackets."""
    m = re.search(r"\(([^()]*\d{4}[^()]*)\)", text)
    if not m:
        return None
    years = YEARS.search(m.group(1))
    if not years:
        return None
    rest_in = re.sub(r"^[,;\s]+|[,;\s]+$", "", m.group(1).replace(years.group(0), "")).strip()
    head = text[:m.start()].rstrip(" ,")
    head = f"{head} ({rest_in})" if rest_in else head
    tail = re.sub(r"^[\s,:;.]+", "", text[m.end():]).strip()
    return head, years.group(0), tail


def _lead(text, e):
    """Bold the name a section line starts with ('Texere: …', 'An essay (2026) …'), so the list scans."""
    cut = [i for i in (text.find(": "), text.find(" ("), text.find(". ")) if 0 < i <= 90]
    if not cut:
        return e(text)
    i = min(cut)
    return f"<b>{e(text[:i])}</b>{e(text[i:])}"


def photo_uri(fx):
    """The person's photo as a data URI (person.photo, default photo.jpg beside facts.toml); '' when there is none."""
    import base64
    name = fx.get("person", {}).get("photo", "photo.jpg")
    if not name:
        return ""
    try:
        path = Path(name) if Path(name).is_absolute() else profile.active().root / name
        data = path.read_bytes()
    except (OSError, SystemExit):
        return ""
    kind = "png" if path.suffix.lower() == ".png" else "jpeg"
    return f"data:image/{kind};base64," + base64.b64encode(data).decode()


BASE_CSS = """:root{--ink:#17191e;--mute:#5a606a;--acc:#1f4d6b;--line:#d3d8de}
body{font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;color:var(--ink);margin:0;-webkit-print-color-adjust:exact;print-color-adjust:exact}
a{color:inherit;text-decoration:none}p{margin:0}
header{display:flex;gap:14px;align-items:center;padding-bottom:9px;border-bottom:1.5px solid var(--acc)}
header img{width:24mm;height:24mm;border-radius:50%;object-fit:cover;flex:none}
h1{font-size:21pt;line-height:1.1;margin:0;letter-spacing:-.01em}
.h{margin:3px 0 4px;font-size:11.5pt;line-height:1.25;color:var(--acc);font-weight:600}
.c{margin:0;color:var(--mute);font-size:8.8pt;line-height:1.45}"""


def _header(fx, headline=None, photo=False):
    p, e = fx.get("person", {}), html.escape
    def link(x):
        x = str(x)
        if "@" in x and " " not in x:
            return f"<a href='mailto:{e(x)}'>{e(x)}</a>"
        if re.match(r"^(https?://)?[\w.-]+\.[a-z]{2,}(/\S*)?$", x):
            return f"<a href='{e(x if x.startswith('http') else 'https://' + x)}'>{e(x)}</a>"
        return e(x)
    first = [x for x in (p.get("location", ""), p.get("email", ""), p.get("phone", "")) if x]
    links = [x for x in p.get("links", []) if x]
    contact = " · ".join(link(x) for x in first) + ("<br>" + " · ".join(link(x) for x in links) if links else "")
    img = photo_uri(fx) if photo else ""
    pic = f"<img src='{img}' alt=''>" if img else ""
    return (f"<header>{pic}<div><h1>{e(p.get('name', ''))}</h1><p class=h>{e(headline or p.get('headline', ''))}</p>"
            f"<p class=c>{contact}</p></div></header>")


def tailored_ok(t, valid):
    """A headline or summary written for one role: kept only with real fact ids behind it."""
    return bool(t and str(t.get("text", "")).strip() and t.get("fact_ids") and all(i in valid for i in t["fact_ids"]))


def render_html(fx, ids, title_hint="", tailored=None):
    """tailored: {"headline": str, "summary": str} written for this role from cited facts (already checked)."""
    p = fx.get("person", {})
    e = html.escape
    tailored = tailored or {}
    chosen = [fx["by_id"][i] for i in dict.fromkeys(ids)]
    order = [f["id"] for f in fx["fact"]]  # keep fact-file order
    chosen.sort(key=lambda f: order.index(f["id"]))
    sec = lambda kind: [f for f in chosen if f.get("kind") == kind]
    parts = [_header(fx, tailored.get("headline"), photo=True)]
    summary = tailored.get("summary") or next((f["text"] for f in sec("summary")), "")
    if summary:
        parts.append(f"<p class=sum>{e(summary)}</p>")
    under = lambda r: [b for b in sec("bullet") if b.get("parent") == r["id"]]
    ul = lambda bl, lead=False: "<ul>" + "".join(f"<li>{_lead(b['text'], e) if lead else e(b['text'])}</li>" for b in bl) + "</ul>" if bl else ""
    roles = [r for r in sec("role") if not is_section(r)]
    if roles:
        parts.append("<h2>Experience</h2>")
        for r in roles:
            org = f"<span class=o> · {e(r['org'])}</span>" if r.get("org") else ""
            parts.append(f"<div class=e><div class=et><span><b>{e(r.get('title', ''))}</b>{org}</span>"
                         f"<span class=d>{e(_dates(r))}</span></div>" + ul(under(r)) + "</div>")

    def section(r):   # research, tools, projects, essays: a heading of their own, shown only with lines under it
        bl = under(r)
        if bl:
            head = r.get("title") or r.get("org") or ""
            info = [x for x in ((r.get("org") if r.get("title") else ""), _dates(r)) if x]   # org · dates, under the heading
            sub = f"<p class=s>{e(' · '.join(info))}</p>" if info else ""
            parts.append((f"<h2>{e(head)}</h2>" if head else "") + sub + ul(bl, lead=True))   # no empty heading

    def entries(fs, strong):
        rows = []
        for f in fs:
            got = _entry(f["text"].rstrip("."))
            if not got:
                rows.append(f"<div class=e><p>{e(f['text'])}</p></div>")
                continue
            head, years, tail = got
            name = f"<b>{e(head)}</b>" if strong else e(head)
            rows.append(f"<div class=e><div class=et><span>{name}</span><span class=d>{e(years)}</span></div>"
                        + (f"<p class=s>{e(tail)}.</p>" if tail else "") + "</div>")
        return "".join(rows)
    sections = [r for r in sec("role") if is_section(r)]
    for r in sections:
        if not r.get("extra"):
            section(r)
    for kind, label in (("education", "Education"), ("course", "Courses"), ("mentoring", "Mentoring"), ("award", "Awards")):
        fs = sec(kind)
        if fs:
            parts.append(f"<h2>{label}</h2>" + entries(fs, kind == "education"))
    kv = [(label, "; ".join(f["text"].rstrip(".") for f in sec(kind))) for kind, label in (("skill", "Skills"), ("language", "Languages")) if sec(kind)]
    if len(kv) == 1:
        parts.append(f"<h2>{kv[0][0]}</h2><p>{e(kv[0][1])}</p>")
    elif kv:
        parts.append("<h2>" + " and ".join(k for k, _ in kv) + "</h2><div class=kv>"
                     + "".join(f"<span class=k>{e(k)}</span><span>{e(v)}</span>" for k, v in kv) + "</div>")
    for r in sections:
        if r.get("extra"):
            section(r)
    css = BASE_CSS + """
@page{size:A4;margin:11mm 14mm}body{font-size:9.8pt;line-height:1.38}
.sum{margin:9px 0 0;font-size:10.2pt;line-height:1.42}
h2{font-size:8.6pt;text-transform:uppercase;letter-spacing:.12em;color:var(--acc);margin:12px 0 5px;padding-bottom:2px;border-bottom:1px solid var(--line);break-after:avoid}
.e{margin:0 0 6px;break-inside:avoid}.et{display:flex;justify-content:space-between;gap:12px;align-items:baseline}
.et b{font-size:10.2pt}.d{color:var(--mute);font-size:8.8pt;white-space:nowrap}.s{color:var(--mute);font-size:9pt;margin:1px 0 0}
h2+.s{margin:-2px 0 3px}ul{margin:3px 0 0 14px;padding:0}li{margin:0 0 2px}li::marker{color:var(--acc)}
.kv{display:grid;grid-template-columns:24mm 1fr;gap:3px 10px}.k{color:var(--mute)}"""
    return f"<!doctype html><html><head><meta charset=utf-8><title>{e(p.get('name', ''))} {e(title_hint)}</title><style>{css}</style></head><body>{''.join(parts)}</body></html>"


def render_letter_html(fx, paragraphs, company, title, date=None, salutation=None, headline=None):
    """Cover letter in the résumé's style. Paragraph text is the packet's, verbatim."""
    import datetime as dt
    e = html.escape
    p = fx.get("person", {})
    name = p.get("name", "")
    d = date or dt.date.today()
    greet = salutation if salutation and re.fullmatch(r"Dear [^<>\n]{2,60},?", salutation) else f"Dear {company} team"
    greet = greet.rstrip(",") + ","
    body = "".join(f"<p>{e(t)}</p>" for t in paragraphs)
    reach = " · ".join(e(x) for x in (p.get("email", ""), p.get("phone", ""), (p.get("links") or [""])[0]) if x)
    css = BASE_CSS + """
@page{size:A4;margin:18mm 24mm 18mm}body{font-size:10.8pt;line-height:1.55}
.to{display:flex;justify-content:space-between;align-items:flex-end;margin:20px 0 16px;color:var(--mute);font-size:9.6pt;line-height:1.45}
.to b{color:var(--ink)}.re{font-weight:700;font-size:11.5pt;margin:0 0 14px}.body p{margin:0 0 10px}
.sign{margin-top:18px}.sign b{display:block;margin-top:2px}.sign .c{margin-top:2px}"""
    return (f"<!doctype html><html><head><meta charset=utf-8><title>{e(name)} – cover letter, {e(title)}, {e(company)}</title>"
            f"<style>{css}</style></head><body>{_header(fx, headline)}"
            f"<div class=to><div><b>{e(company)}</b><br>Hiring team</div><div>{d.day} {d:%B %Y}</div></div>"
            f"<p class=re>Application for {e(title)}</p><div class=body><p>{e(greet)}</p>{body}</div>"
            f"<div class=sign>Kind regards,<b>{e(name)}</b><p class=c>{reach}</p></div></body></html>")


def render_letter(fx, paragraphs, company, title, name, salutation=None, headline=None):
    return _write(render_letter_html(fx, paragraphs, company, title, salutation=salutation, headline=headline), name)


def pages(pdf):
    """Page count of a PDF written by Chrome (0 when it cannot tell)."""
    try:
        data = Path(pdf).read_bytes()
    except OSError:
        return 0
    return len(re.findall(rb"/Type\s*/Page(?![s\w])", data))


def render(fx, ids, name, title_hint="", tailored=None):
    """Write HTML and, when Chrome is present, a PDF. Returns the path to show."""
    return _write(render_html(fx, ids, title_hint, tailored), name)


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
