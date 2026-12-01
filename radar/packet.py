"""One packet per role: is it still open, what does the form ask, a résumé from
the fact file, a cover letter and answers with every claim tied to a fact id.
Unsourced answers become questions for the candidate. Nothing is ever submitted."""
import json
import re
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from . import db, facts, llm
from .sources import UA, http_json, strip_html

CLOSED = re.compile(r"no longer (accepting|available|open)|position has been filled|job (not found|has expired|is closed)|"
                    r"this job is no longer|posting has closed", re.I)
SKIP_FIELDS = re.compile(r"^(first name|last name|full name|name|email|phone|resume|cv|resume/cv|cover letter)\b", re.I)


class FormParser(HTMLParser):
    """Collects labelled inputs from a plain HTML application form."""

    def __init__(self):
        super().__init__()
        self.fields, self._label, self._in_label, self._labels_for = [], "", False, {}
        self._last_label = ""

    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "label":
            self._in_label, self._label, self._for = True, "", a.get("for")
        elif tag in ("input", "textarea", "select") and a.get("type") not in ("hidden", "submit", "button"):
            label = self._labels_for.get(a.get("id")) or self._last_label or a.get("aria-label") or a.get("placeholder") or a.get("name") or ""
            if label:
                self.fields.append({"label": label.strip(" *"), "type": a.get("type", tag), "required": "required" in a or label.strip().endswith("*")})
                self._last_label = ""

    def handle_endtag(self, tag):
        if tag == "label" and self._in_label:
            self._in_label = False
            txt = " ".join(self._label.split())
            if self._for:
                self._labels_for[self._for] = txt
            self._last_label = txt

    def handle_data(self, d):
        if self._in_label:
            self._label += d


def fetch_text(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read().decode("utf-8", "replace")


def inspect_posting(job):
    """-> (live: bool|None, note, fields, posting_text)."""
    src, url = job["source"] or "", job["url"]
    text = f"{job['title']} at {job['company']} ({job['location']})\n\n{job['description'] or ''}"
    if src.startswith("greenhouse:") and url:
        slug, jid = src.split(":", 1)[1], url.rstrip("/").split("/")[-1]
        try:
            d = http_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{jid}?questions=true")
        except urllib.error.HTTPError as e:
            return (False, f"board API returned {e.code}: posting is closed", [], text) if e.code in (404, 410) else (None, f"board API error {e.code}", [], text)
        fields = []
        for q in d.get("questions", []):
            f0 = (q.get("fields") or [{}])[0]
            fields.append({"label": q.get("label", ""), "type": f0.get("type", ""), "required": bool(q.get("required")),
                           "options": [v.get("label") for v in f0.get("values", [])][:20]})
        return True, "open (Greenhouse API)", fields, f"{d.get('title')}\n\n{strip_html(d.get('content'))}"
    if not url or not re.match(r"(?i)https?://", url):
        return None, "no web link", [], text
    try:
        status, page = fetch_text(url)
    except urllib.error.HTTPError as e:
        return (False if e.code in (404, 410) else None), f"HTTP {e.code}", [], text
    except Exception as e:
        return None, f"could not open: {e}", [], text
    if CLOSED.search(strip_html(page)[:20000]):
        return False, "page says the posting is closed", [], text
    if src.split(":")[0] in ("himalayas", "jobicy", "remoteok", "jobtech"):   # a board's listing page, not the employer's form
        from .sources import source_name
        return True, f"listed on {source_name(src)}; the application form is on the employer's site: paste its questions", [], text
    fields = []
    for form_url in ([url.rstrip("/") + "/apply"] if src.startswith("lever:") else []) + [url]:
        try:
            p = FormParser()
            p.feed(fetch_text(form_url)[1] if form_url != url else page)
            if p.fields:
                fields = p.fields
                break
        except Exception:
            continue
    note = "open" + ("" if fields else "; form not readable from the page (often built with script): check it in the browser")
    return True, note, fields, text


STANDING = [("notice", "Notice period"), ("start", "Earliest start date"), ("salary", "Salary expectation"),
            ("heard", "How did you hear about this job"), ("sponsorship", "Do you need visa sponsorship")]


def standing(cfg, fx=None):
    """Answers set once in Settings, the same in every application: [(label, answer)], set ones only."""
    st = cfg.get("standing", {})
    out = [(label, str(st[k]).strip()) for k, label in STANDING if str(st.get(k, "")).strip()]
    per = (fx or {}).get("person", {})
    if per.get("work_rights"):
        out.append(("Right to work", per["work_rights"]))
    for link in per.get("links", []):
        low = link.lower()
        if "linkedin." in low:
            out.append(("LinkedIn", link))
        elif not any(x in low for x in ("github.", "gitlab.", "/blog")) and not any(k == "Website" for k, _ in out):
            out.append(("Website", link))
    return out


def known_answers(con, job_id, cfg=None, fx=None):
    rows = con.execute("SELECT field, answer FROM questions WHERE answer IS NOT NULL AND answer != '' AND (job_id=? OR reusable=1) "
                       "ORDER BY answered",
                       (job_id,)).fetchall()
    out = dict(standing(cfg or {}, fx))
    out.update({r["field"]: r["answer"] for r in rows})
    return out


ATS = [("greenhouse", "Greenhouse"), ("lever.co", "Lever"), ("ashbyhq", "Ashby"), ("workable", "Workable"),
       ("smartrecruiters", "SmartRecruiters"), ("myworkdayjobs", "Workday"), ("teamtailor", "Teamtailor"),
       ("personio", "Personio"), ("recruitee", "Recruitee"), ("bamboohr", "BambooHR"), ("jobvite", "Jobvite"),
       ("icims", "iCIMS"), ("successfactors", "SuccessFactors"), ("join.com", "JOIN"), ("breezy", "Breezy"),
       ("linkedin.com", "LinkedIn Easy Apply"), ("taleo", "Taleo")]


def ats_of(url, source=""):
    """Which application system a posting uses, from its address (free; tells you what the form will be like)."""
    hay = f"{source or ''} {url or ''}".lower()
    return next((name for key, name in ATS if key in hay), "")


def pasted_fields(text):
    """Form questions the person pasted (one per line; a trailing * means required)."""
    out = []
    for line in str(text or "").splitlines()[:60]:
        t = " ".join(line.split()).strip("-•· ")
        if len(t) > 1:
            out.append({"label": t.rstrip(" *")[:300], "type": "text", "required": t.endswith("*")})
    return out


PACKET_STEPS = [("posting", "Checking the posting"), ("write", "Writing with Claude"), ("pdf", "Making the PDFs"), ("save", "Saving")]


def build(con, cfg, job_id, log=print, pasted=None, step=lambda *a, **k: None):
    """step(key, detail): progress for the page, one of PACKET_STEPS."""
    job = con.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not job:
        raise KeyError(job_id)
    fx = facts.gated(facts.load())     # held lines (to confirm, unsourced, [TODO]) never reach an application
    step("posting", "is it still open, and what does the form ask")
    live, note, fields, posting = inspect_posting(job)
    if pasted and pasted_fields(pasted):
        fields, note = pasted_fields(pasted), note.split(";")[0] + "; form questions pasted by you"
    ats = ats_of(job["url"], job["source"])
    if ats:
        note += f"; applies through {ats}"
    log(f"posting: {note}; {len(fields)} form fields")
    soft_closed = live is False and note.startswith("page says")   # words on a page are not proof: build, and flag it
    if live is False and not soft_closed:
        con.execute("UPDATE jobs SET closed_from=CASE WHEN status='closed' THEN closed_from ELSE status END, status='closed', "
                    "closed_at=? WHERE id=?", (time.time(), job_id))
        if con.execute("SELECT 1 FROM packets WHERE job_id=?", (job_id,)).fetchone():   # keep the letter and answers already made
            con.execute("UPDATE packets SET live=0, live_note=?, status='closed' WHERE job_id=?", (note, job_id))
        else:
            con.execute("INSERT INTO packets(job_id,created,live,live_note,status) VALUES(?,?,?,?,?)",
                        (job_id, time.time(), 0, note, "closed"))
        con.commit()
        log("the posting is closed: no packet built")
        return None
    ask = [f for f in fields if not SKIP_FIELDS.match(f["label"])]
    known = known_answers(con, job_id, cfg, fx)
    step("write", "choosing résumé lines, drafting the letter and answers (Sonnet)")
    out, cost = llm.build_packet(cfg, con, facts.facts_text(fx), posting, ask, known)

    valid = set(fx["by_id"])
    for para in out["cover_letter"]:
        para["text"] = " ".join(para["text"].split())          # one paragraph is one line: the editor splits on blank lines
        para["unsourced"] = not para["fact_ids"] or any(i not in valid for i in para["fact_ids"])
        para["pdf"] = not para["unsourced"]
    given = {" ".join(str(v).lower().split()) for v in known.values()}
    for a in out["answers"]:
        a["answer"] = str(a.get("answer") or "").strip()
        unbacked = not a["fact_ids"] or any(i not in valid for i in a["fact_ids"])
        bad = (a["status"] == "sourced" and unbacked) or \
              (a["status"] == "from you" and " ".join(a["answer"].lower().split()) not in given) or \
              (a["status"] == "gap" and a["answer"].strip() and unbacked)
        if bad:                       # the unbacked text is kept aside as a draft: never copied, never in "copy all"
            a["draft"], a["answer"], a["status"] = a["answer"], "", "gap"
            a["question_for_candidate"] = a["question_for_candidate"] or f"Please confirm or write the answer for: {a['field']}"
    step("pdf", "résumé and cover letter")
    tailored = tailor(out, valid, fx["by_id"])
    if tailored.get("kept_as_fact"):
        log(f"résumé: {tailored['kept_as_fact']} written line(s) did not match their fact's numbers; the fact's own words are used")
    ids = facts.select(fx, out["variant"], out["resume_fact_ids"])
    if tailored.get("summary"):        # the summary written for this role replaces the stock one
        ids = [i for i in ids if fx["by_id"][i].get("kind") != "summary"]
    base = file_base(fx, job, job_id)
    pdf, ids, trimmed = fit_one_page(fx, ids, f"{base}-CV", f"– {job['title']}, {job['company']}", out["variant"] != "full", tailored=shown(tailored))
    pages = facts.pages(pdf) if pdf.suffix == ".pdf" else 0
    if trimmed:
        log(f"résumé trimmed: {trimmed} bullet(s) left out" + (", still more than one page" if pages > 1 else " to fit one page"))
    old = con.execute("SELECT cover_letter, letter_path FROM packets WHERE job_id=?", (job_id,)).fetchone()
    old_cl = json.loads(old["cover_letter"] or "[]") if old else []
    if any(c.get("edited") or c.get("kept") for c in old_cl):   # the person saved their own letter: building again keeps it
        for c in old_cl:                                        # but its cited facts are checked again
            if not c.get("edited"):
                c["unsourced"] = not c.get("fact_ids") or any(i not in valid for i in c["fact_ids"])
                c["pdf"] = not c["unsourced"]
        out["cover_letter"] = old_cl
        kept = [c["text"] for c in old_cl if c.get("pdf", True)]
        letter = facts.render_letter(fx, kept, job["company"], job["title"], f"{base}-Cover-letter", **letter_extras(tailored)) if kept else None
        log("kept your edited cover letter")
    else:
        kept = [c["text"] for c in out["cover_letter"] if c["pdf"]]
        letter = facts.render_letter(fx, kept, job["company"], job["title"], f"{base}-Cover-letter", **letter_extras(tailored)) if kept else None
    if soft_closed:
        out["red_flags"].insert(0, {"requirement": "The posting may be closed",
                                    "why": "Its page has words like “no longer accepting applications”. Check it in the browser before you apply."})

    step("save", "")
    once = {field_key(r["field"]): r for r in con.execute("SELECT field, answer, skipped FROM questions WHERE reusable=1 "
                                                          "AND answer IS NOT NULL ORDER BY answered")}
    st = (cfg or {}).get("standing", {})
    for a in out["answers"]:              # a field you answered once, or set as a standing answer, is never asked again
        k, sk = field_key(a["field"]), standing_key(a["field"])
        if a["status"] == "gap" and k in once:
            a.update(answer=once[k]["answer"], status="skipped" if once[k]["skipped"] else "from you")
            a.pop("draft", None)
        elif a["status"] == "gap" and sk and str(st.get(sk, "")).strip():
            a.update(answer=str(st[sk]).strip(), status="from you")
            a.pop("draft", None)
    for a in out["answers"]:
        if a["status"] == "gap" and a["question_for_candidate"] and not not_a_question(a["field"]):
            exists = con.execute("SELECT 1 FROM questions WHERE job_id=? AND field=?", (job_id, a["field"])).fetchone()
            if not exists:
                con.execute("INSERT INTO questions(job_id,field,question,reusable,created) VALUES(?,?,?,?,?)",
                            (job_id, a["field"], a["question_for_candidate"], int(_reusable(a["field"])), time.time()))
    checks = [{"requirement": "This posting limits AI-written applications", "why": out["ai_policy"].strip()[:300]}] if out.get("ai_policy", "").strip() else []
    if out.get("aimed_at_ai", "").strip():
        checks.append({"requirement": "The posting has text aimed at AI tools", "why": out["aimed_at_ai"].strip()[:300]
                       + " (ignored; read it yourself and decide)"})
    out["red_flags"] = checks + out["red_flags"]
    con.execute(
        "INSERT OR REPLACE INTO packets(job_id,created,live,live_note,fields,resume_variant,resume_facts,resume_path,cover_letter,answers,red_flags,cost,status,letter_path,resume_pages,tailored)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (job_id, time.time(), None if live is None else int(live), note, json.dumps(fields), out["variant"], json.dumps(ids),
         str(pdf), json.dumps(out["cover_letter"]), json.dumps(out["answers"]), json.dumps(out["red_flags"]), cost, "draft",
         str(letter) if letter else None, pages, json.dumps(tailored)))
    con.execute("UPDATE jobs SET status='saved' WHERE id=? AND status IN ('scored','new')", (job_id,))   # not over a button pressed meanwhile
    con.commit()
    log(f"packet ready: résumé {pdf.name}, {sum(a['status'] == 'gap' for a in out['answers'])} gaps, {len(out['red_flags'])} red flags, ${cost:.4f}")
    return out


def file_base(fx, job, job_id):
    """Readable file names an employer sees, e.g. Ana-Pop-Acme-1a2b3c-CV: name and company, ASCII only."""
    import unicodedata
    def part(x, n):
        x = unicodedata.normalize("NFKD", str(x or "")).encode("ascii", "ignore").decode()
        return "-".join(re.findall(r"[A-Za-z0-9]+", x))[:n].strip("-")
    words = str(fx.get("person", {}).get("name", "")).split()
    name = "-".join(x for x in (part(w, 20) for w in dict.fromkeys(words[:1] + words[-1:])) if x) or "Resume"
    return f"{name}-{part(job['company'], 30) or 'Company'}-{str(job_id)[:6]}"


def tailor(out, valid, fx_by_id=None):
    """The headline, summary and salutation written for this role. A headline or summary is kept only
    with real fact ids behind it and within its length; else the résumé uses the stock lines."""
    t = {}
    for key, most in (("headline", 90), ("summary", 330)):
        x = out.get(key) or {}
        text = " ".join(str(x.get("text", "")).split())
        if facts.tailored_ok({**x, "text": text}, valid) and len(text) <= most:
            t[key] = {"text": text, "fact_ids": list(x["fact_ids"])}
    lines, kept_as_fact = {}, 0
    for b in out.get("bullets") or []:
        fid, text = str(b.get("fact_id", "")), " ".join(str(b.get("text", "")).split())
        if bullet_ok(fid, text, fx_by_id):
            lines[fid] = text
        else:
            kept_as_fact += 1
    if kept_as_fact:
        t["kept_as_fact"] = kept_as_fact      # written lines that failed the check: the fact's own words are used
    if lines:
        t["bullets"] = lines
    sal = " ".join(str(out.get("salutation", "")).split())
    if re.fullmatch(r"Dear [^<>\n]{2,60},?", sal):
        t["salutation"] = sal
    return t


NUM = re.compile(r"(?<![\w.,])(\d[\d,]*(?:\.\d+)?)(?:\s*(%|million\b|billion\b|thousand\b)|(k|m|bn?)\b)?(?![\w])", re.I)   # not Web3, B2B, 3D
SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}


def numbers(text):
    """Every number in a text as a value: "2M", "2 million" and "2,000,000" are one number; "55%" stays a share."""
    out = set()
    for n, unit, short in NUM.findall(str(text or "")):
        try:
            v = float(n.replace(",", ""))
        except ValueError:
            continue
        u = (unit or short or "").lower()
        out.add(("%", v) if u == "%" else ("", v * SCALE.get(u, 1)))
    return out


def bullet_ok(fid, text, by_id):
    """A résumé line written for one role is used only when it rewrites a real bullet, stays short,
    and every number in it is a number its fact (or the fact's role) gives."""
    f = (by_id or {}).get(fid)
    if not f or f.get("kind") != "bullet" or not text or len(text) > 260:
        return False
    role = by_id.get(f.get("parent")) or {}
    years = " ".join(re.findall(r"\b(?:19|20)\d\d\b", f"{role.get('start', '')} {role.get('end', '')}"))   # the role's years only
    src = " ".join([f.get("text", ""), str(role.get("title", "")), str(role.get("org", "")), str(role.get("context", "")), years])
    if re.search(r"\b(?:doubled|tripled|halved|quadrupled)\b", text, re.I) and not re.search(r"\b(?:doubled|tripled|halved|quadrupled)\b", src, re.I):
        return False                          # a change in words is a number too
    return numbers(text) <= numbers(src)


def shown(tailored):
    """{"headline": text, "summary": text, "bullets": {id: text}} for the renderer."""
    t = tailored or {}
    out = {k: v["text"] for k, v in t.items() if isinstance(v, dict) and "text" in v and k in ("headline", "summary")}
    if t.get("bullets"):
        out["bullets"] = dict(t["bullets"])
    return out


def letter_extras(tailored):
    t = tailored or {}
    return {"salutation": t.get("salutation"), "headline": (t.get("headline") or {}).get("text")}


def fit_one_page(fx, ids, name, hint, one_page=True, tries=8, tailored=None):
    """Render the résumé; when it runs past one page, leave out the last chosen bullets until it fits.
    -> (path, ids used, bullets left out)."""
    path = facts.render(fx, ids, name, hint, tailored)
    trimmed = 0
    while one_page and path.suffix == ".pdf" and facts.pages(path) > 1 and trimmed < tries:
        bullets = [i for i in ids if fx["by_id"][i].get("kind") == "bullet"]
        if not bullets:
            break
        extra = [i for i in bullets if fx["by_id"].get(fx["by_id"][i].get("parent"), {}).get("extra")]
        ids = [i for i in ids if i != (extra or bullets)[-1]]   # extra sections (essays) go first
        trimmed += 1
        path = facts.render(fx, ids, name, hint, tailored)
    return path, ids, trimmed


NOT_A_QUESTION = re.compile(r"passw|clear text|search field|resumator|captcha|honeypot|xml|-value$", re.I)


def not_a_question(field):
    """Form fields the person should never be asked about: passwords, search boxes and hidden parser fields
    (a name with no space, like "resumator-resumetext-value"). Passwords are set by the person on the form itself."""
    f = str(field or "").strip()
    return bool(NOT_A_QUESTION.search(f) or re.fullmatch(r"[a-z0-9_\-\[\]\.]+", f) and ("-" in f or "_" in f))


def _reusable(field):
    """Fields about you, the same in every application: asked once, and the answer fills every packet."""
    return bool(re.search(r"salary|compensation|notice|start date|visa|sponsor|relocat|work authori|pronoun|linkedin|website|portfolio"
                          r"|address|city|state|province|postal|zip|country|phone|hear about|how did you (hear|find)", field, re.I))


def field_key(field):
    """One form field however a form writes it: "City *", "city (text)" and "City" are one question."""
    f = re.sub(r"\s*\((text|select|textarea)\)\s*$", "", str(field or "")).strip().rstrip("*:").strip()
    return " ".join(f.lower().split())


STANDING_FOR = [("notice", r"notice"), ("start", r"start date|earliest start|available to start|availability"),
                ("salary", r"salary|compensation|pay expectation"), ("heard", r"hear about|how did you (hear|find)"),
                ("sponsorship", r"sponsor|visa")]


def standing_key(field):
    """The standing answer a form field asks for ("Salary expectations" -> "salary"), or ''."""
    return next((k for k, pat in STANDING_FOR if re.search(pat, str(field or ""), re.I)), "")


def reflag(con):
    """Open questions about you asked before a field joined the asked-once list: asked once from now on.
    And "Leave blank", once saved as an answer's text, becomes what it meant: skipped."""
    ids = [r["id"] for r in con.execute("SELECT id, field FROM questions WHERE answer IS NULL AND reusable=0") if _reusable(r["field"])]
    if ids:
        con.execute(f"UPDATE questions SET reusable=1 WHERE id IN ({','.join('?' * len(ids))})", ids)
    blank = con.execute("SELECT id, job_id, field FROM questions WHERE answer='Leave blank'").fetchall()
    for r in blank:
        con.execute("UPDATE questions SET answer='', skipped=1 WHERE id=?", (r["id"],))
        _fill_packets(con, [r["job_id"]], field_key(r["field"]), "", "skipped")
    if ids or blank:
        con.commit()
    return len(ids)


SENT = ("applied", "dismissed", "closed", "filtered")     # roles past applying: their open questions are not asked


def open_questions(con):
    """The questions still worth asking: unanswered, not a password or search box, and for a role you may still apply to."""
    rows = con.execute("SELECT q.*, j.title, j.company, j.status AS job_status FROM questions q LEFT JOIN jobs j ON j.id=q.job_id "
                       "WHERE q.answer IS NULL ORDER BY q.created, q.id").fetchall()
    return [r for r in rows if not not_a_question(r["field"]) and (r["job_status"] or "") not in SENT]


def update_letter(con, job_id, text):
    """Save the candidate's edited cover letter and re-render its PDF. Paragraphs are separated by blank lines.
    A paragraph left unchanged keeps its fact ids; a changed one is marked as edited."""
    row = con.execute("SELECT p.cover_letter, p.tailored, j.title, j.company FROM packets p JOIN jobs j ON j.id=p.job_id WHERE p.job_id=?",
                      (job_id,)).fetchone()
    if not row:
        raise KeyError(job_id)
    old = {" ".join(c["text"].split()): c for c in json.loads(row["cover_letter"] or "[]")}
    paras = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    if not paras:
        raise ValueError("the letter is empty")
    # what the person saves is theirs: an unsourced paragraph they put back counts as their own words
    new = [{**old[p], "pdf": True, "kept": True} if p in old and not old[p].get("unsourced")
           else {"text": p, "fact_ids": [], "edited": True, "pdf": True, "kept": True} for p in paras]   # "kept": the letter is theirs now
    fx = facts.load()
    job = {"company": row["company"]}
    path = facts.render_letter(fx, paras, row["company"], row["title"], f"{file_base(fx, job, job_id)}-Cover-letter",
                               **letter_extras(json.loads(row["tailored"] or "{}")))
    con.execute("UPDATE packets SET cover_letter=?, letter_path=? WHERE job_id=?", (json.dumps(new), str(path), job_id))
    con.commit()
    return path


def _fill_packets(con, job_ids, key, text, status):
    """Write an answer into the packets of these roles wherever their form asks the same field."""
    for jid in job_ids:
        p = con.execute("SELECT answers FROM packets WHERE job_id=?", (jid,)).fetchone()
        if not p or not p["answers"]:
            continue
        ans = json.loads(p["answers"])
        hit = False
        for a in ans:
            if field_key(a.get("field")) == key:
                a.update(answer=text, status=status)
                a.pop("draft", None)
                hit = True
        if hit:
            con.execute("UPDATE packets SET answers=? WHERE job_id=?", (json.dumps(ans), jid))


def answer(con, qid, text, skip=False, every=None):
    """Your answer to a form question. skip: the field stays blank on purpose (no text is stored).
    every: use it for every application (None keeps the question's own setting). An answer for every application
    closes the same open question on every other form and fills every packet still to send.
    -> how many other forms it filled."""
    q = con.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
    if not q:
        raise KeyError(qid)
    text = "" if skip else str(text or "").strip()
    if not skip and not text:
        raise ValueError("Write an answer first, or skip the field.")
    reusable = int(bool(q["reusable"] if every is None else every))
    now, key = time.time(), field_key(q["field"])
    con.execute("UPDATE questions SET answer=?, answered=?, skipped=?, reusable=? WHERE id=?", (text, now, int(skip), reusable, qid))
    status = "skipped" if skip else "from you"
    jobs, others = [q["job_id"]], 0
    if reusable:
        for r in con.execute("SELECT q.id, q.job_id, q.field, q.answer, q.reusable FROM questions q LEFT JOIN jobs j ON j.id=q.job_id "
                             "WHERE q.id != ? AND COALESCE(j.status,'') NOT IN ('applied','dismissed','closed','filtered')", (qid,)).fetchall():
            if field_key(r["field"]) == key and (r["answer"] is None or r["reusable"]):
                con.execute("UPDATE questions SET answer=?, answered=?, skipped=?, reusable=1 WHERE id=?", (text, now, int(skip), r["id"]))
                others += r["answer"] is None
        jobs = [r[0] for r in con.execute("SELECT job_id FROM packets p JOIN jobs j ON j.id=p.job_id WHERE p.status='draft' "
                                          "AND j.status NOT IN ('applied','dismissed','closed','filtered')")] + [q["job_id"]]
    _fill_packets(con, dict.fromkeys(jobs), key, text, status)
    con.commit()
    return others


def reopen(con, qid):
    """Undo of a skip: the question is open again and the packet asks for it again."""
    q = con.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
    if not q:
        raise KeyError(qid)
    con.execute("UPDATE questions SET answer=NULL, answered=NULL, skipped=0 WHERE id=?", (qid,))
    _fill_packets(con, [q["job_id"]], field_key(q["field"]), "", "gap")
    con.commit()
