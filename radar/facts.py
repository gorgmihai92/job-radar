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


def select(fx, variant, chosen_ids=None, max_bullets=9):
    """Fact ids for a résumé: Claude's picks (only real ids), else the variant default."""
    v = fx["variants"].get(variant) or fx["variants"].get("full") or {"tags": ["*"]}
    ids = list(dict.fromkeys(i for i in (chosen_ids or []) if i in fx["by_id"]))   # each fact once
    if not ids:
        ids = [f["id"] for f in fx["fact"] if _in_variant(f, v)]
    # education, languages and the current job are always on the résumé (a résumé ending months ago raises questions)
    ids += [f["id"] for f in fx["fact"] if f.get("kind") in ("education", "language") and _in_variant(f, v) and f["id"] not in ids]
    ids += [f["id"] for f in fx["fact"] if f.get("kind") == "role" and not is_section(f) and f["id"] not in ids
            and str(f.get("end", "")).strip().lower() in ("present", "now", "current", "ongoing")]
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


# Swiss grid CV (chosen 1 Dec 2026 by two independent judges out of three directions, with their grafts):
# a label column and a content column, one family, one accent, a rectangle photo, labelled links that look like links.
BASE_CSS = """:root{--ink:#111;--mute:#555;--rule:#111;--acc:#b42318;--label:34mm;--gut:6mm}
*{box-sizing:border-box;margin:0;padding:0}html{background:#fff;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;font-size:9.2pt;line-height:1.36;color:var(--ink);background:#fff;font-kerning:normal}
a{color:inherit;text-decoration:none}ul{list-style:none}p,li{text-wrap:pretty}
.mast{display:grid;grid-template-columns:1fr 30mm;column-gap:var(--gut);align-items:start}
.name{font-size:27pt;font-weight:500;line-height:1;letter-spacing:-.022em}
.head{margin-top:2.4mm;font-size:12.5pt;line-height:1.25}.head b{font-weight:500}.head .sep{color:var(--mute)}
.loc{margin-top:.8mm;color:var(--mute)}
.contact{margin-top:4.2mm;display:grid;grid-template-columns:repeat(2,max-content);column-gap:10mm;row-gap:1.3mm}
.contact li{white-space:nowrap}.contact .k{display:inline-block;width:15mm;font-size:8pt;color:var(--mute)}
.contact a{color:var(--acc);border-bottom:.6pt solid var(--acc)}
.photo{width:30mm;aspect-ratio:3/4;object-fit:cover;object-position:50% 30%;display:block}"""

CV_CSS = """@page{size:A4;margin:13mm 15mm 11mm 15mm}
.sec{display:grid;grid-template-columns:var(--label) 1fr;column-gap:var(--gut);border-top:.75pt solid var(--rule);padding-top:2.2mm;margin-top:4.6mm;break-inside:avoid}
.mast+.sec{margin-top:5.5mm;border-top-width:1.5pt}
.sec h2{font-size:9.2pt;font-weight:700;line-height:1.36;color:var(--acc)}
.lede{font-size:10.2pt;line-height:1.4;max-width:132mm}.lede span{display:block}.lede span+span{margin-top:.8mm}
.entry+.entry{margin-top:2.8mm}.row{display:flex;align-items:baseline;gap:5mm}
.row h3{flex:1 1 auto;font-size:9.4pt;font-weight:400;line-height:1.36}.row h3 b{font-weight:700}.row .at{color:var(--mute)}
.dates{flex:0 0 auto;white-space:nowrap;font-size:8.6pt;color:var(--mute)}
.bullets{margin-top:.6mm;max-width:132mm}.bullets li{padding-left:3.4mm;background:linear-gradient(var(--acc),var(--acc)) 0 .58em/1.3mm 1.3mm no-repeat}
.bullets li+li{margin-top:.7mm}.bullets b{font-weight:700}
.inst{margin-top:.2mm}.note{font-size:8.2pt;color:var(--mute);margin-top:.3mm;max-width:132mm}
.kv p+p{margin-top:.8mm}.kv b{font-weight:700}"""


def _link_label(x, p):
    """'georgemihai.com' -> Portfolio, '/blog' -> Writing, LinkedIn, GitHub; else Website."""
    low = str(x).lower()
    if "linkedin." in low:
        return "LinkedIn"
    if "github." in low:
        return "GitHub"
    if re.search(r"/(blog|writing|essays|journal)\b", low) or "substack." in low or "medium.com" in low:
        return "Writing"
    if "behance." in low or "dribbble." in low:
        return "Work"
    return "Portfolio"


def _href(x):
    x = str(x)
    if "@" in x and " " not in x:
        return "mailto:" + x
    if re.fullmatch(r"\+?[\d\s().-]{6,}", x):
        return "tel:" + re.sub(r"[^\d+]", "", x)
    return x if x.startswith("http") else "https://" + x


def _header(fx, headline=None, photo=False):
    """Name, headline (role · focus), place, then labelled links: work links first (Portfolio, Writing, LinkedIn, GitHub),
    then Email and Phone. Each label and its value sit on one line, so read-out text pairs them."""
    p, e = fx.get("person", {}), html.escape
    head = str(headline or p.get("headline", ""))
    role, sep, focus = head.partition(" · ")
    head_html = f"<b>{e(role)}</b>" + (f"<span class=sep> · </span>{e(focus)}" if sep else "")
    links, seen = [], set()
    for x in [l for l in p.get("links", []) if l]:
        k = _link_label(x, p)
        if k == "Portfolio" and k in seen:
            k = "Website"
        seen.add(k)
        links.append((k, x))
    order = {"Portfolio": 0, "Work": 1, "Writing": 2, "LinkedIn": 3, "GitHub": 4, "Website": 5}
    links.sort(key=lambda kv: order.get(kv[0], 9))
    reach = [(k, v) for k, v in (("Email", p.get("email", "")), ("Phone", p.get("phone", ""))) if v]
    items = "".join(f"<li><span class=k>{e(k)}</span> <a href='{e(_href(v))}'>{e(v)}</a></li>" for k, v in links + reach)
    img = photo_uri(fx) if photo else ""
    pic = f"<img class=photo src='{img}' alt='Portrait of {e(p.get('name', ''))}'>" if img else "<span></span>"
    loc = f"<p class=loc>{e(p['location'])}</p>" if p.get("location") else ""
    return (f"<header class=mast><div><h1 class=name>{e(p.get('name', ''))}</h1><p class=head>{head_html}</p>{loc}"
            f"<ul class=contact>{items}</ul></div>{pic}</header>")


def tailored_ok(t, valid):
    """A headline or summary written for one role: kept only with real fact ids behind it."""
    return bool(t and str(t.get("text", "")).strip() and t.get("fact_ids") and all(i in valid for i in t["fact_ids"]))


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9$])", str(text or "").strip()) if s.strip()]


def _thesis(tail):
    """'Faculty X, University Y. Thesis: Title; research on …' -> ('Faculty X, University Y', 'Thesis: Title'):
    the thesis by its title only, cut where its explanation starts (the words stay the fact's own)."""
    inst, _, th = str(tail).partition(". Thesis: ")
    if not th:
        return tail, ""
    title = re.split(r";|, which\b| \(advisor", th)[0].strip().rstrip(".")
    return inst, "Thesis: " + title


def render_html(fx, ids, title_hint="", tailored=None):
    """tailored: {"headline": str, "summary": str, "bullets": {id: str}} written for this role from cited facts (already checked)."""
    p = fx.get("person", {})
    e = html.escape
    tailored = tailored or {}
    chosen = [fx["by_id"][i] for i in dict.fromkeys(ids)]
    order = [f["id"] for f in fx["fact"]]  # keep fact-file order
    chosen.sort(key=lambda f: order.index(f["id"]))
    sec = lambda kind: [f for f in chosen if f.get("kind") == kind]
    parts = [_header(fx, tailored.get("headline"), photo=True)]
    box = lambda label, body, cls="": (f"<section class='sec {cls}'>" + (f"<h2>{e(label)}</h2>" if label else "<span></span>")
                                       + f"<div>{body}</div></section>")                     # no empty heading
    summary = tailored.get("summary") or next((f["text"] for f in sec("summary")), "")
    if summary:
        parts.append(box("Profile", "<p class=lede>" + " ".join(f"<span>{e(s)}</span>" for s in _sentences(summary)) + "</p>"))
    under = lambda r: [b for b in sec("bullet") if b.get("parent") == r["id"]]
    lines = tailored.get("bullets") or {}          # lines written for this role, checked against their facts
    say = lambda b: lines.get(b["id"]) or b["text"]
    ul = lambda bl, lead=False: "<ul class=bullets>" + "".join(        # a bold name only on the fact's own "Name: ..." lines
        f"<li>{_lead(b['text'], e) if lead and b['id'] not in lines else e(say(b))}</li>" for b in bl) + "</ul>" if bl else ""
    roles = [r for r in sec("role") if not is_section(r)]
    if roles:
        parts.append(box("Experience", "".join(
            f"<article class=entry><div class=row><h3><b>{e(r.get('title', ''))}</b>"
            + (f"<span class=at>, </span>{e(r['org'])}" if r.get("org") else "")
            + f"</h3><p class=dates>{e(_dates(r))}</p></div>{ul(under(r))}</article>" for r in roles)))

    def section(r):   # research, tools, projects, essays: a label of their own, shown only with lines under it
        bl = under(r)
        if bl:
            head = r.get("title") or r.get("org") or ""
            info = [x for x in ((r.get("org") if r.get("title") else ""), _dates(r)) if x]
            sub = f"<p class=note>{e(' · '.join(info))}</p>" if info else ""
            parts.append(box(head, sub + ul(bl, lead=True)))

    def entries(fs, strong):
        rows = []
        for f in fs:
            got = _entry(f["text"].rstrip("."))
            if not got:
                rows.append(f"<article class=entry><p>{e(f['text'])}</p></article>")
                continue
            head, years, tail = got
            inst, thesis = _thesis(tail) if strong else (tail, "")
            name = f"<b>{e(head)}</b>" if strong else e(head)
            rows.append(f"<article class=entry><div class=row><h3>{name}</h3><p class=dates>{e(years)}</p></div>"
                        + (f"<p class=inst>{e(inst.rstrip('.'))}</p>" if inst else "")
                        + (f"<p class=note>{e(thesis)}</p>" if thesis else "") + "</article>")
        return "".join(rows)
    sections = [r for r in sec("role") if is_section(r)]
    for r in sections:
        if not r.get("extra"):
            section(r)
    for kind, label in (("education", "Education"), ("course", "Courses"), ("mentoring", "Mentoring"), ("award", "Awards")):
        fs = sec(kind)
        if fs:
            parts.append(box(label, entries(fs, kind == "education")))
    kv = [(label, "; ".join(f["text"].rstrip(".") for f in sec(kind))) for kind, label in (("skill", "Skills"), ("language", "Languages")) if sec(kind)]
    if kv:
        parts.append(box(" and ".join(k for k, _ in kv) if len(kv) > 1 else kv[0][0],
                         "<div class=kv>" + "".join((f"<p><b>{e(k)}:</b> {e(v)}</p>" if len(kv) > 1 else f"<p>{e(v)}</p>") for k, v in kv) + "</div>"))
    for r in sections:
        if r.get("extra"):
            section(r)
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{e(p.get('name', ''))} {e(title_hint)}</title>"
            f"<style>{BASE_CSS}{CV_CSS}</style></head><body><main>{''.join(parts)}</main></body></html>")


def render_letter_html(fx, paragraphs, company, title, date=None, salutation=None, headline=None):
    """Cover letter in the résumé's style (same header, no photo). Paragraph text is the packet's, verbatim."""
    import datetime as dt
    e = html.escape
    p = fx.get("person", {})
    name = p.get("name", "")
    d = date or dt.date.today()
    greet = salutation if salutation and re.fullmatch(r"Dear [^<>\n]{2,60},?", salutation) else f"Dear {company} team"
    greet = greet.rstrip(",") + ","
    body = "".join(f"<p>{e(t)}</p>" for t in paragraphs)
    css = BASE_CSS + """
@page{size:A4;margin:16mm 22mm 16mm}body{font-size:10.6pt;line-height:1.55}.name{font-size:22pt}.head{font-size:11.5pt}
.mast{grid-template-columns:1fr;border-bottom:1.5pt solid var(--rule);padding-bottom:4mm}
.to{display:flex;justify-content:space-between;align-items:flex-end;margin:7mm 0 5mm;color:var(--mute);font-size:9.6pt;line-height:1.45}
.to b{color:var(--ink)}.re{font-weight:700;font-size:11.5pt;margin:0 0 4mm}.body{max-width:150mm}.body p{margin:0 0 3.2mm}
.sign{margin-top:6mm}.sign b{display:block;margin-top:1mm}"""
    return (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{e(name)} – cover letter, {e(title)}, {e(company)}</title>"
            f"<style>{css}</style></head><body>{_header(fx, headline)}"
            f"<div class=to><div><b>{e(company)}</b><br>Hiring team</div><div>{d.day} {d:%B %Y}</div></div>"
            f"<p class=re>Application for {e(title)}</p><div class=body><p>{e(greet)}</p>{body}</div>"
            f"<div class=sign>Kind regards,<b>{e(name)}</b></div></body></html>")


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
