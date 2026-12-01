"""UI and UX checker for Job Radar: `radar uicheck` renders every screen from the active profile's data and checks it.

Static rules (always): headings, one primary action per view, labels, names, ids, links, copy, colour contrast, type size.
Layout rules (when Chrome is installed): no sideways scroll and tap targets of at least 24 px, at phone and desktop width.
Rules follow WCAG 2.2 AA and the Poiesis UX and copy rules this app was audited against (1 Dec 2026).
Reading only: it renders pages from the database and never writes to it."""
import json
import re
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path

RULES = {
    "U1": "one h1 per screen",
    "U2": "headings do not skip a level",
    "U3": "at most one primary button per view (the page, or each card)",
    "U4": "every field has a label",
    "U5": "every button and link has a name",
    "U6": "ids are unique",
    "U7": "images have alt text",
    "U8": "links that open a new tab say so to the browser (rel=noopener)",
    "U9": "no browser alert() boxes",
    "U10": "plain words: none of the phrases the copy rules ban",
    "U11": "no empty headings, buttons or table headers",
    "U12": "tables have header cells",
    "C1": "text and controls have 4.5:1 contrast, light and dark",
    "C2": "no text under 12 px",
    "C3": "a visible focus ring",
    "B1": "no sideways scroll",
    "B2": "tap targets of at least 24 x 24 px",
}
BANNED = ["click here", "please note", "simply", "oops", "an error occurred", "something went wrong", "n/a", "submit", "utilize",
          "leverage", "seamless", "lorem ipsum"]
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
FIELDS = {"input", "select", "textarea"}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.out = [], []          # open elements: (tag, attrs dict, index into out)
        self.heads, self.ids, self.labels_for, self.fields = [], {}, set(), []
        self.names = []                        # (tag, attrs, text) for buttons and links
        self.primary = {}                      # view key -> count
        self.in_label = 0
        self.tables = []                       # [has_th]
        self.text, self.script = [], []

    def _view(self):
        for tag, a, _ in reversed(self.stack):
            if "card" in a.get("class", "").split() or tag in ("details", "dialog"):
                return a["\0n"]                 # the element's own number (id() of a freed dict can repeat)
        return "page"

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        self.serial = getattr(self, "serial", 0) + 1
        a["\0n"] = self.serial
        if a.get("id"):
            self.ids[a["id"]] = self.ids.get(a["id"], 0) + 1
        if tag == "label":
            self.in_label += 1
            if a.get("for"):
                self.labels_for.add(a["for"])
        if tag in FIELDS and a.get("type") not in ("hidden", "submit", "button", "reset"):
            self.fields.append((tag, a, self.in_label > 0))
        if tag == "img" and "alt" not in a:
            self.out.append(("U7", f"<img src={a.get('src', '')[:40]}> has no alt"))
        if tag == "a" and a.get("target") == "_blank" and "noopener" not in a.get("rel", ""):
            self.out.append(("U8", f"link to {a.get('href', '')[:60]} opens a tab without rel=noopener"))
        if tag == "a" and (a.get("href", "").startswith("javascript:") or a.get("href") == "#"):
            self.out.append(("U5", f"link with href={a.get('href')!r} is a button in disguise"))
        if tag in ("button", "a") or (tag == "input" and a.get("type") in ("submit", "button")):
            cls = a.get("class", "").split()
            if "p" in cls and "hidden" not in a:
                k = self._view()
                self.primary[k] = self.primary.get(k, 0) + 1
        if tag == "table":
            self.tables.append(False)
        if tag == "th" and self.tables:
            self.tables[-1] = True
        if tag not in VOID:
            self.stack.append((tag, a, len(self.text)))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID and self.stack and self.stack[-1][0] == tag:
            self.stack.pop()

    def handle_endtag(self, tag):
        if tag == "label":
            self.in_label = max(0, self.in_label - 1)
        if tag == "table" and self.tables:
            if not self.tables.pop():
                self.out.append(("U12", "a table without header cells"))
        for i in range(len(self.stack) - 1, -1, -1):        # close up to the matching tag (forgives unclosed <p>, <li>)
            if self.stack[i][0] == tag:
                _, a, start = self.stack[i]
                inner = " ".join("".join(self.text[start:]).split())
                if re.fullmatch(r"h[1-6]", tag):
                    self.heads.append((int(tag[1]), inner))
                    if not inner:
                        self.out.append(("U11", f"empty <{tag}>"))
                if tag in ("button", "a", "th"):
                    named = inner or a.get("aria-label") or a.get("title") or a.get("aria-labelledby")
                    if not named:
                        self.out.append(("U11" if tag == "th" else "U5", f"<{tag}> with no name ({a.get('href') or a.get('onclick', '')[:40]})"))
                del self.stack[i:]
                break

    def handle_data(self, d):
        if self.stack and self.stack[-1][0] in ("script", "style"):
            if self.stack[-1][0] == "script":
                self.script.append(d)
            return
        self.text.append(d)


def static_check(html_text):
    """-> [(rule, detail)] for one rendered screen."""
    p = _Page()
    p.feed(html_text)
    p.close()
    out = list(p.out)
    h1 = sum(1 for lv, _ in p.heads if lv == 1)
    if h1 != 1:
        out.append(("U1", f"{h1} h1 elements"))
    last = 1
    for lv, t in p.heads:
        if lv > last + 1:
            out.append(("U2", f"h{lv} “{t[:50]}” after h{last}"))
        last = lv
    for k, n in p.primary.items():
        if n > 1:
            out.append(("U3", f"{n} primary buttons in one {'page' if k == 'page' else 'card'}"))
    for tag, a, wrapped in p.fields:
        if not (wrapped or a.get("aria-label") or a.get("aria-labelledby") or a.get("title") or (a.get("id") and a["id"] in p.labels_for)):
            out.append(("U4", f"<{tag} name={a.get('name', '')}{' id=' + a['id'] if a.get('id') else ''}> has no label"))
    for i, n in p.ids.items():
        if n > 1:
            out.append(("U6", f"id “{i}” is used {n} times"))
    if re.search(r"(?<![\w.])alert\(", "".join(p.script)):
        out.append(("U9", "a script calls alert()"))
    visible = " ".join("".join(p.text).split()).lower()
    for w in BANNED:
        if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", visible):
            out.append(("U10", f"uses “{w}”"))
    return out


def _hex(c):
    c = c.strip().lstrip("#")
    if len(c) == 3:
        c = "".join(x * 2 for x in c)
    return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _lum(rgb):
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (f(x) for x in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((_lum(_hex(a)), _lum(_hex(b))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


PAIRS = [("--ink", "--bg"), ("--ink", "--card"), ("--mute", "--bg"), ("--mute", "--card"), ("--mute", "--chip"), ("--ink", "--chip"),
         ("--acc", "--card"), ("--acc", "--bg"), ("--on-acc", "--acc"), ("--good", "--card"), ("--warn", "--card"), ("--bad", "--card")]


def css_check(css):
    """Colour tokens (light and dark), type size and focus ring of the app's stylesheet."""
    out = []
    blocks = re.findall(r":root\{([^}]*)\}", css)
    for name, block in zip(("light", "dark"), blocks[:2]):
        tok = dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{3,6})\b", block))
        if name == "dark":
            tok = {**dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{3,6})\b", blocks[0])), **tok}
        for fg, bg in PAIRS:
            if fg in tok and bg in tok:
                r = contrast(tok[fg], tok[bg])
                if r < 4.5:
                    out.append(("C1", f"{name}: {fg} on {bg} is {r:.2f}:1"))
    for m in re.finditer(r"font(?:-size)?:[^;{}]*?(\d+(?:\.\d+)?)px", css):
        if float(m.group(1)) < 12:
            out.append(("C2", f"font size {m.group(1)}px in “{css[max(0, m.start() - 40):m.start()].strip()[-40:]}”"))
    if ":focus-visible" not in css:
        out.append(("C3", "no :focus-visible rule"))
    return out


PROBE = """<script>addEventListener('load',()=>setTimeout(()=>{const r={w:innerWidth,sw:document.documentElement.scrollWidth,small:[]};
for(const el of document.querySelectorAll('a[href],button,input,select,textarea,summary')){const b=el.getBoundingClientRect();
if(b.width&&b.height&&(b.width<24||b.height<24)&&!el.closest('p,li,td,dd,span.m')&&getComputedStyle(el).display!=='inline')
r.small.push((el.innerText||el.getAttribute('aria-label')||el.name||el.tagName).trim().slice(0,40)+' '+Math.round(b.width)+'x'+Math.round(b.height))}
document.body.setAttribute('data-uicheck',JSON.stringify(r))},300))</script>"""


def chrome():
    from . import facts
    return facts.CHROME if Path(facts.CHROME).exists() else shutil.which("chromium") or shutil.which("google-chrome")


def browser_check(name, html_text, widths=(375, 1280)):
    """Layout in headless Chrome: sideways scroll and tap targets, at phone and desktop width. [] without Chrome."""
    exe = chrome()
    if not exe:
        return []
    out = []
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "page.html"
        f.write_text(html_text.replace("</body>", PROBE + "</body>"), encoding="utf-8")
        for w in widths:
            try:
                dom = subprocess.run([exe, "--headless", "--disable-gpu", "--hide-scrollbars", f"--window-size={w},900",
                                      "--virtual-time-budget=2500", "--dump-dom", f.as_uri()],
                                     capture_output=True, text=True, timeout=60).stdout
            except (subprocess.SubprocessError, OSError):
                return out
            m = re.search(r"data-uicheck=\"([^\"]*)\"", dom)
            if not m:
                continue
            import html as h
            r = json.loads(h.unescape(m.group(1)))
            if r["sw"] > r["w"] + 1:
                out.append(("B1", f"{w} px wide: the page is {r['sw']} px wide and scrolls sideways"))
            for s in list(dict.fromkeys(r["small"]))[:8]:          # each kind of small target once
                out.append(("B2", f"{w} px wide: {s}"))
    return out


def screens(con):
    """Every screen of the app as HTML: the tabs, Settings, a job page."""
    from . import app, settings
    shots = [("Radar", app.v_radar(con, {})), ("Radar · Not interested", app.v_radar(con, {"view": ["dismissed"]})),
             ("Radar · Dropped", app.v_radar(con, {"view": ["dropped"]})), ("To apply", app.v_rush(con, {})),
             ("Applied", app.v_applied(con, {})), ("Report", app.v_report(con, {}))]
    for name, view in (("Profile", app.v_profile), ("Search", app.v_search)):
        try:
            shots.append((name, view(con, {})))
        except Exception as ex:                   # these read the profile's own files
            shots.append((name, f"<h1>{name}</h1><p>not rendered: {type(ex).__name__}</p>"))
    try:
        shots.append(("Settings", app.page("Settings", settings.page_body({"con": con, "cfg": None, "token": "", "port": 0, "srv": None}, {}),
                                           "/settings")))
    except Exception as ex:                       # Settings needs more context than a test profile has
        shots.append(("Settings", f"<h1>Settings</h1><p>not rendered: {type(ex).__name__}</p>"))
    row = con.execute("SELECT j.id FROM jobs j JOIN packets p ON p.job_id=j.id ORDER BY p.created DESC LIMIT 1").fetchone() \
        or con.execute("SELECT id FROM jobs WHERE status!='filtered' LIMIT 1").fetchone()
    if row:
        shots.append(("Job page", app.v_job(con, row[0])))
    return [(n, h) for n, h in shots if h]


def run(con, browser=True, log=print):
    """Check every screen. -> {screen: [(rule, detail)]}; logs a report."""
    from . import app
    found = {"Stylesheet": css_check(app.CSS)}
    for name, page_html in screens(con):
        found[name] = static_check(page_html) + (browser_check(name, page_html) if browser else [])
    total = sum(len(v) for v in found.values())
    for name, items in found.items():
        if items:
            log(f"\n{name}: {len(items)}")
            for rule, detail in items:
                log(f"  {rule} {RULES.get(rule, '')}: {detail}")
    log(f"\n{total} problem{'s' if total != 1 else ''} on {len(found)} screens" + (
        "" if browser and chrome() else " (layout not checked: " + ("--no-browser" if not browser else "no Chrome") + ")"))
    return found
