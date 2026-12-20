"""CVs by kind of work, made without a job: one for each version in facts.toml ([variants]), from the fact
file's own lines (held lines left out). Made on this computer by the résumé renderer: no Claude, no cost."""
import datetime as dt
import html
import re
import unicodedata
from pathlib import Path

from . import facts, profile

e = html.escape


def kinds(fx):
    """[(key, label)]: the general CV first, then the versions in the file's order."""
    vs = fx.get("variants") or {}
    order = sorted(vs, key=lambda k: "*" not in vs[k].get("tags", []))
    return [(k, label(fx, k)) for k in order]


def label(fx, key):
    v = (fx.get("variants") or {}).get(key) or {}
    if "*" in v.get("tags", []):
        return "General"                           # every line: the CV that is not aimed at one kind of work
    return re.sub(r"\s*\([^)]*\)", "", str(v.get("label") or key.replace("-", " "))).strip()


def _ascii(x, n):
    x = unicodedata.normalize("NFKD", str(x or "")).encode("ascii", "ignore").decode()
    return "-".join(re.findall(r"[A-Za-z0-9]+", x))[:n].strip("-")


def file_name(fx, key):
    """'George-Mihai-CV-Product-designer': the name an employer sees, ASCII only."""
    words = str(fx.get("person", {}).get("name", "")).split()
    name = "-".join(x for x in (_ascii(w, 20) for w in dict.fromkeys(words[:1] + words[-1:])) if x) or "Resume"
    return f"{name}-CV-{_ascii(label(fx, key), 40) or 'General'}"


def path_of(fx, key):
    """The CV made for this kind, PDF first (None when it was never made)."""
    docs = profile.active().documents
    for ext in (".pdf", ".html"):
        p = docs / (file_name(fx, key) + ext)
        if p.exists():
            return p
    return None


def make(key):
    """Render the CV for one kind of work. -> {"path", "pages", "trimmed"}. KeyError for an unknown kind."""
    fx = facts.gated(facts.load())                 # held lines (to confirm, unsourced, [TODO]) never reach a CV
    if key not in (fx.get("variants") or {}):
        raise KeyError(key)
    most = 1 if "*" not in fx["variants"][key].get("tags", []) else 2     # the general CV may run to two pages
    ids = facts.select(fx, key, max_bullets=99)       # every line of this kind; fit() leaves out evenly
    pdf, trimmed = fit(fx, ids, file_name(fx, key), f"– CV, {label(fx, key)}", most)
    return {"path": pdf, "pages": facts.pages(pdf) if pdf.suffix == ".pdf" else 0, "trimmed": trimmed}


def drop_order(fx, ids):
    """The order in which lines leave a CV that is too long: lines of the extra sections at the end (essays) first,
    then always the last line of whichever entry has the most lines left, so every role keeps its first lines.
    When each has one line left, a role's line goes before a section's (the role still shows; an empty section would not),
    the oldest role first."""
    by = fx["by_id"]
    bullets = [i for i in ids if by[i].get("kind") == "bullet"]
    extra = [i for i in bullets if by.get(by[i].get("parent"), {}).get("extra")]
    groups = {}
    for i in bullets:
        if i not in extra:
            groups.setdefault(by[i].get("parent"), []).append(i)
    order, place = list(reversed(extra)), {g: n for n, g in enumerate(groups)}
    while any(groups.values()):
        g = max((g for g in groups if groups[g]),
                key=lambda g: (len(groups[g]), len(groups[g]) == 1 and not facts.is_section(by.get(g, {})), place[g]))
        order.append(groups[g].pop())
    return order


def fit(fx, ids, name, hint, most):
    """Render, leaving out as few lines as it takes to fit `most` pages (found by halving: a few renders, not one per line).
    -> (path, lines left out)."""
    order = drop_order(fx, ids)
    render = lambda k: facts.render(fx, [i for i in ids if i not in set(order[:k])], name, hint)
    path, last = render(0), 0
    if path.suffix != ".pdf" or facts.pages(path) <= most:
        return path, 0
    lo, hi = 0, len(order)                         # lo is too long; hi is the fewest lines it can have
    while hi - lo > 1:
        last = (lo + hi) // 2
        path = render(last)
        if facts.pages(path) <= most:
            hi = last
        else:
            lo = last
    if last != hi:                                 # the file on disk is the last one rendered
        path = render(hi)
    return path, hi


def row(fx, key, facts_changed=None):
    """One kind of work: its name, when it was made, and Open, Download, Make again (or Make it)."""
    p = path_of(fx, key)
    name = label(fx, key)
    kind = "the general CV" if name == "General" else f"the {name.lower()} CV"
    btn = lambda text, cls="": (f"<button class='{cls}' data-kind='{e(key)}' onclick='makeCv(this)' "
                                f"aria-label='{e(text)}: {e(kind)}'>{e(text)}</button>")
    if not p:
        return (f"<div class='docrow cvrow' data-kind='{e(key)}'><b>{e(name)}</b>"
                f"<span class=m>Not made yet</span>{btn('Make it')}</div>")
    made = dt.datetime.fromtimestamp(p.stat().st_mtime)
    n = facts.pages(p) if p.suffix == ".pdf" else 0
    when = f"{n} page{'s' if n != 1 else ''} · made {made.day} {made:%b}" if n else f"made {made.day} {made:%b}"
    old = facts_changed if facts_changed is not None else _facts_newer(p)
    sep = "<span class=sep aria-hidden=true>·</span>"
    return (f"<div class='docrow cvrow' data-kind='{e(key)}'><b>{e(name)}</b><span class=m>{when}</span>"
            f"<a href='/files/{e(p.name)}' target=_blank rel=noopener aria-label='Open {e(kind)}'>Open ↗</a>{sep}"
            f"<a download href='/files/{e(p.name)}' aria-label='Download {e(kind)}'>Download</a>{sep}"
            + btn("Make again", "quiet")
            + ("<span class=old>Your facts changed since: make it again.</span>" if old else "") + "</div>")


def _facts_newer(p):
    try:
        return profile.active().facts_path.stat().st_mtime > Path(p).stat().st_mtime
    except OSError:
        return False


def section():
    """Profile: one CV for each kind of work, not tied to any job."""
    try:
        fx = facts.load()
    except (OSError, ValueError):
        return ""
    rows = "".join(row(fx, k) for k, _ in kinds(fx))
    return ("<section class=card id=cvs><h2>Your CVs</h2>"
            "<p class=m>One CV for each kind of work, for when you are not applying to a particular job. Each uses only your facts below "
            "(lines waiting for your OK are left out). Made on this computer in a few seconds, at no cost.</p>"
            f"<div class=docs>{rows}</div><p class=err id=err-cvs role=alert></p></section>")


JS = r"""
async function makeCv(btn) {
  const row = btn.closest('.cvrow'), label = btn.textContent, err = S('err-cvs');
  btn.disabled = true; btn.textContent = 'Making the PDF…'; err.textContent = '';
  try {
    const r = await fetch('/api/cv', {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify({kind: btn.dataset.kind})});
    const out = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(out.error || 'The CV was not made. Try again.');
    row.insertAdjacentHTML('afterend', out.row); row.remove();
    const done = document.querySelector(`.cvrow[data-kind="${btn.dataset.kind}"] a`);
    if (done) done.focus();
    if (typeof say === 'function') say(out.note);
  } catch (ex) {
    err.textContent = ex.message === 'Failed to fetch' ? 'Job Radar is not running. Double-click setup.command again.' : ex.message;
    btn.disabled = false; btn.textContent = label;
  }
}
"""
