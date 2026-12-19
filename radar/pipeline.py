"""Daily run: fetch -> hard rules in code -> batched fit scoring -> radar cards.
Plus feedback that moves lane weights."""
import datetime as dt
import hashlib
import json
import os
import re
import time
import tomllib
import traceback

from . import db, facts, llm, profile, sources


def load_env():
    profile.active().load_env()


def load_config():
    return profile.active().config()


def job_id(j):
    key = j.get("url") or f"{j['company']}|{j['title']}|{j['location']}"
    return hashlib.sha1(key.lower().encode()).hexdigest()[:16]


def _word(w, text):
    return re.search(r"(?<!\w)" + re.escape(w.lower()) + r"(?!\w)", text) is not None


CO_SUFFIX = re.compile(r"\b(inc|incorporated|ltd|limited|llc|llp|plc|gmbh|ag|sa|sas|sarl|srl|s\.r\.l|bv|b\.v|nv|ab|as|aps|oy|oyj|"
                       r"spa|s\.p\.a|kg|co|corp|corporation|company|group|holding|holdings|technologies|technology|labs)\b\.?", re.I)


def company_key(name):
    """'Acme Labs GmbH' and 'acme' match: case, punctuation and legal endings ignored."""
    s = re.sub(r"[^\w\s]", " ", str(name or "").lower().replace("&", " and "))
    words = s.split()
    k = len(words)
    while k > 1 and len(words[k - 1]) == 1:      # S.R.L. / B.V. -> srl / bv
        k -= 1
    if k < len(words) - 1:
        words = words[:k] + ["".join(words[k:])]
    while len(words) > 1 and CO_SUFFIX.fullmatch(words[-1]):
        words.pop()
    return " ".join(words)


# Places written as a country code ("Solna, SE") or in the country's own language ("Västerås, Sverige") also get the
# English name, so the location rules can match them (30 Nov 2026: Swedish jobs were dropped as "location").
# Left out: codes that are also US states ("CA", "DE", "IN"), and "IT", "HR", "SK" (IT and HR teams, Saskatchewan).
COUNTRY_CODES = {"SE": ["sweden"], "DK": ["denmark"], "NO": ["norway"], "FI": ["finland"], "IS": ["iceland"],
                 "RO": ["romania"], "NL": ["netherlands"], "BE": ["belgium"], "AT": ["austria"], "CH": ["switzerland"],
                 "PL": ["poland"], "PT": ["portugal"], "ES": ["spain"], "FR": ["france"], "IE": ["ireland"], "EE": ["estonia"],
                 "LV": ["latvia"], "LT": ["lithuania"], "CZ": ["czechia", "czech republic"], "GR": ["greece"],
                 "SI": ["slovenia"], "BG": ["bulgaria"], "HU": ["hungary"], "LU": ["luxembourg"],
                 "UK": ["united kingdom"], "GB": ["united kingdom"]}
LOCAL_NAMES = {"sverige": "sweden", "danmark": "denmark", "norge": "norway", "noreg": "norway", "suomi": "finland",
               "ísland": "iceland", "românia": "romania", "deutschland": "germany", "österreich": "austria",
               "schweiz": "switzerland", "nederland": "netherlands", "belgië": "belgium", "belgique": "belgium",
               "españa": "spain", "italia": "italy", "polska": "poland", "česko": ["czechia", "czech republic"],
               "česká republika": ["czechia", "czech republic"],
               "magyarország": "hungary", "eesti": "estonia", "lietuva": "lithuania", "latvija": "latvia",
               "hrvatska": "croatia", "slovensko": "slovakia", "slovenija": "slovenia", "éire": "ireland"}
WORK_MODES = {"remote", "hybrid", "in-person", "in person", "onsite", "on-site", "on site", "office", "fully remote"}
_country_names = None


def _countries():
    """Lower-case country names and short forms: a place that names one does not also get a country from its code."""
    global _country_names
    if _country_names is None:
        from . import onboard
        _country_names = ({c.lower() for c in onboard.COUNTRIES} | {c.lower() for c in onboard.NON_EUROPE}
                          | {"us", "usa", "uk", "u.s", "u.s.a", "united states of america"}
                          | {n for v in COUNTRY_CODES.values() for n in v}
                          | set(LOCAL_NAMES))
    return _country_names


def _is_code(t):
    return re.fullmatch(r"[A-Z]{2}", t) is not None


def _names_country(t):
    low = t.lower()
    return any(_word(c, low) for c in _countries())


def place_text(location):
    """The location in lower case, plus the English names of the countries it gives as a code or in their own language.
    A code counts only as the last (or first) part of its place ("Solna, SE - Hybrid", "SE - Solna"), and not when the
    place already names a country ("Canada, NL", "Berlin, BE, Germany"). "(PT)" is read as a time zone, not Portugal."""
    loc = location or ""
    extra = []
    text = re.sub(r"\(\s*[A-Z]{2}\s*\)", " ", loc)
    for place in re.split(r"[;|/\n]|\s+(?:and|or)\s+", text):
        place = re.sub(r"\+\s*\d+\s*more\b", "", place, flags=re.I)
        parts = []
        for t in re.split(r"[,()\[\]•·+]|\s+[-–—]\s+", place):
            t = t.strip().strip(".").strip()
            if not t or any(_word(w, t.lower()) for w in WORK_MODES):    # "Hybrid", "Remote OK", "Hybrid work"
                continue
            m = re.fullmatch(r"(.*\d)\s+([A-Z]{2})", t)                    # "Solna 171 54 SE": the code after a postcode
            parts += [m.group(1), m.group(2)] if m else [t]
        if not parts:
            continue
        if all(_is_code(t) for t in parts):                                 # "SE, DK, NO": each code is a place
            groups = [[t] for t in parts]
        elif len(parts) >= 4 and len(parts) % 2 == 0 and all(_is_code(parts[i]) != (i % 2 == 0) for i in range(len(parts))):
            groups = [parts[i:i + 2] for i in range(0, len(parts), 2)]      # "Aarhus, DK, Berlin, DE": city, code pairs
        else:
            groups = [parts]
        for g in groups:
            code = g[-1] if _is_code(g[-1]) else (g[0] if len(g) > 1 and _is_code(g[0]) else None)
            if code in COUNTRY_CODES and not any(_names_country(t) for t in g if t != code):
                extra += COUNTRY_CODES[code]
    for local, en in LOCAL_NAMES.items():
        if _word(local, loc.lower()):
            extra += en if isinstance(en, list) else [en]
    return loc.lower() + ("".join(f" | {x}" for x in dict.fromkeys(extra)) if extra else "")


REGION_WORDS = ("europe", "emea", "worldwide", "anywhere", "global", "eu", "european union", "european", "eea")
JUNIOR_WORDS = {"junior", "jr", "graduate", "trainee", "apprentice", "entry level", "entry-level", "associate"}
JUNIOR_LEVELS = {"junior / associate", "entry-level", "entry level", "junior", "associate"}


# A posting that requires a language the person does not speak, or is written in one, is dropped before scoring (free).
# Names are matched in English and in the language itself; stop words tell which language an ad is written in.
LANGS = {
    "swedish": (("swedish", "svenska"), {"och", "att", "för", "med", "som", "är", "på", "till", "har", "vi", "du", "erfarenhet", "arbeta", "inom"}),
    "norwegian": (("norwegian", "norsk"), {"og", "å", "for", "med", "som", "er", "på", "til", "har", "vi", "du", "erfaring", "jobbe", "innen", "ikke"}),
    "danish": (("danish", "dansk"), {"og", "at", "for", "med", "som", "er", "på", "til", "har", "vi", "du", "erfaring", "arbejde", "ikke"}),
    "finnish": (("finnish", "suomi", "suomen"), {"ja", "on", "että", "kanssa", "meillä", "sinulla", "kokemusta", "työ"}),
    "german": (("german", "deutsch", "deutschkenntnisse"), {"und", "der", "die", "das", "mit", "für", "wir", "sie", "du", "ist", "erfahrung", "bei"}),
    "french": (("french", "français", "francais"), {"et", "le", "la", "les", "des", "pour", "avec", "nous", "vous", "est", "une", "expérience"}),
    "dutch": (("dutch", "nederlands"), {"en", "de", "het", "van", "met", "voor", "wij", "je", "jij", "is", "ervaring", "bij"}),
    "spanish": (("spanish", "español", "castellano", "castilian"), {"y", "el", "la", "los", "las", "para", "con", "nosotros", "experiencia", "es", "una"}),
    "italian": (("italian", "italiano"), {"e", "il", "la", "per", "con", "che", "sono", "esperienza", "una", "nostro"}),
    "polish": (("polish", "polski", "polskiego"), {"i", "w", "z", "na", "do", "się", "jest", "oraz", "doświadczenie"}),
}
NEED = r"(?:fluen\w*|proficien\w*|business[- ]level|professional[- ]level|good command of|full professional|mother tongue|c1|c2|b2)"
LOOSE = r"(?:native|excellent|strong|very good|good)"   # need-words that also describe other things ("strong position in the Swedish market")
BRIDGE = r"(?:written|spoken|verbal|oral|and|in|of|command|knowledge|skills|communication|language|speaker|level|proficiency)"
MUST = r"(?:required|requirement|essential|a must|mandatory|necessary|needed|krävs|kreves|påkrævet|erforderlich|vorausgesetzt|obligatoire|exigé|indispensable|imprescindible)"
OPTIONAL = re.compile(r"\b(?:not|isn't|isnt|without|plus|bonus|merit|meriterande|welcome|nice[- ]to[- ]have|preferred|preferably|advantage|"
                      r"advantageous|optional|helpful|beneficial|asset|ej|inte|fördel|ikke|nicht|kein\w*)\b")
WORK_LANG = r"(?:(?:working|corporate|company|official|business|office)\s+language|arbetsspråk\w*|koncernspråk\w*|arbeidsspråk\w*|arbejdssprog\w*)"
ENGLISH_AT_WORK = re.compile(rf"\b(?:english|engelska|engelsk|englisch)\b[^.;:!?\n]{{0,60}}?{WORK_LANG}|{WORK_LANG}[^.;:!?\n]{{0,40}}?\b(?:english|engelska|engelsk)\b")
OTHER_LANG = re.compile(r"\b(?:not|inte|ikke|nicht|svenska|swedish|norsk|norwegian|dansk|danish|suomi|finnish|deutsch|german|french|français|spanish|italian|dutch|polish)\b")


def language_gate(j, speaks):
    """-> the name of a language the posting needs and the person does not list, or ''. speaks: their languages, lower case.
    Read part by part (a sentence split at commas and "but"): "Swedish is a plus", "Swedish is not required" and
    "our Swedish customers" are not a need; an ad written in another language passes when it says English is the
    working language (audit and review, 1 Dec 2026)."""
    text = f"{j.get('title') or ''}\n{j.get('description') or ''}"
    low = text.lower()
    words = re.findall(r"[a-zåäöæøéèêüßñçàìòùąćęłńóśźż]+", low)
    parts = [p for c in re.split(r"[.;:!?\n•]+", low) for p in re.split(r",|\bbut\b|\bmen\b", c) if p.strip()]
    english_at_work = any(not OTHER_LANG.search(m.group(0)) for m in ENGLISH_AT_WORK.finditer(low))
    for lang, (names, stops) in LANGS.items():
        if lang in speaks or any(n in speaks for n in names):
            continue
        alt = "|".join(re.escape(n) for n in names)
        for c in parts:
            if not re.search(rf"\b(?:{alt})\b", c):
                continue
            if OPTIONAL.search(c) or re.search(rf"\bno\s+(?:{alt})\b", c):
                continue                                   # "Swedish is a plus", "No Swedish needed"
            if re.search(rf"\b(?:english\s+(?:and/or|or)\s+(?:{alt})|(?:{alt})\s+(?:and/or|or)\s+english)\b", c):
                continue                                   # either language will do
            if re.search(rf"{NEED}\W+(?:\w+\W+){{0,4}}?(?:{alt})\b", c) \
                    or re.search(rf"\b{LOOSE}\W+(?:{BRIDGE}\W+){{0,4}}(?:{alt})\b", c) \
                    or re.search(rf"\b(?:{alt})\b\W+(?:\w+\W+){{0,4}}?{MUST}", c) \
                    or re.search(rf"\b(?:flytande|god|goda|mycket goda)\s+(?:kunskaper\s+i\s+)?(?:{alt})\b", c):
                return lang.capitalize()
        if not english_at_work and len(words) >= 40 and sum(w in stops for w in words) / len(words) >= 0.12:
            return lang.capitalize()                   # the ad itself is written in that language
    return ""


def is_junior(j):
    """A junior or entry role, from the board's level (stored or fresh) or a junior word in the title."""
    level = str(j.get("level") or (j.get("ext") or {}).get("level") or "").lower()
    if any(w in level for w in ("junior", "entry", "associate")):
        return True
    title = str(j.get("title") or "").lower()
    return any(_word(w, title) for w in JUNIOR_WORDS - {"associate"})


def _has(phrase, t):
    return all(_word(w, t) for w in phrase.split())


def wanted_phrases(cfg, title):
    """The title filter's phrases of two or more words that this title matches, e.g. "design engineer"."""
    t = str(title or "").lower()
    terms = (cfg.get("treg") or {}).get("title_filter") or []
    return [x.strip().lower() for x in terms if not x.strip().startswith("-") and len(x.split()) > 1 and _has(x.strip().lower(), t)]


def title_ok(cfg, title):
    """The Treg title filter, applied here to sources that cannot filter titles themselves (free boards, watchlist):
    an entry matches when all its words are in the title; "-word" keeps a title out, unless a longer phrase you asked
    for holds that word ("design engineer" passes "-engineer"; "mechanical engineer" does not). No filter: all pass."""
    terms = (cfg.get("treg") or {}).get("title_filter") or []
    t = str(title or "").lower()
    plus = [x.strip().lower() for x in terms if x.strip() and not x.strip().startswith("-")]
    minus = [x.strip()[1:].lower() for x in terms if x.strip().startswith("-") and len(x.strip()) > 1]
    keep = wanted_phrases(cfg, title)
    if any(_has(m, t) and not any(_word(m, k) for k in keep) for m in minus):
        return False
    return not plus or any(_has(p, t) for p in plus)


# Sources whose list holds only open jobs: a role still on a company's own board (or on Platsbanken) is open,
# however long ago it was first published, so the age rule does not apply to them (audit, 1 Dec 2026).
LISTED_IS_OPEN = {"greenhouse", "lever", "ashby", "jobtech"}   # read from the employer's own open list (Treg's Hirebase also finds old postings again)
ONLY_PLACE = re.compile(r"(?:^|[(\[,|–-]\s*|\s)([A-Za-z][A-Za-z .]{1,30}?)\s+only\b", re.I)    # "Pakistan only", "US Only"
RECHECK = ("location", "too old", "title filter", "excluded title word", "language")   # not company flood: the cap must hold
BLOCKING = "status != 'filtered' OR filter_reason NOT IN ('location','too old','title filter','excluded title word','company flood','language')"


def too_old(r, j, now=None):
    """Posted more than max_age_days ago (by the date the posting gives), unless read from the employer's open list."""
    if not j.get("posted") or not r.get("max_age_days") or str(j.get("source") or "").split(":")[0] in LISTED_IS_OPEN:
        return False
    try:
        p = dt.datetime.fromisoformat(str(j["posted"]).replace("Z", "+00:00"))
    except ValueError:
        return False
    if p.tzinfo is None:
        p = p.replace(tzinfo=dt.timezone.utc)
    return (now or dt.datetime.now(dt.timezone.utc)) - p > dt.timedelta(days=r["max_age_days"])


def rule_check(cfg, j, now=None):
    """Return a reason string if the job breaks a hard rule, else None."""
    r = cfg["rules"]
    title = (j["title"] or "").lower()
    loc = place_text(j["location"])
    hit = [w for w in r["exclude_title_words"] if _word(w, title)]
    if hit and r.get("junior_ok_for") and any(_word(w, title) for w in r["junior_ok_for"]):
        hit = [w for w in hit if w.lower() not in JUNIOR_WORDS]       # "Junior UX Researcher" passes; "Junior Designer" does not
    keep = wanted_phrases(cfg, title) if hit else []
    hit = [w for w in hit if not any(_word(w, k) for k in keep)]       # a phrase you asked for ("design engineer") beats "engineer"
    if hit:
        return "excluded title word"
    if company_key(j["company"]) in {company_key(c) for c in r["avoid_companies"]} - {""}:
        return "avoid-list company"
    anywhere = bool(j.get("remote") and r.get("remote_any_country"))   # remote from any country: where it asks you to live is shown, not a rule
    if not anywhere and any(_word(w, loc) for w in r.get("exclude_location_words", [])):
        return "location"
    if j.get("remote") and not r.get("remote_ok", True):  # not looking for remote work
        return "location"
    if j.get("remote") and r.get("remote_only_in"):  # remote, but only within the person's own country
        only = {c.lower() for c in r["remote_only_in"]}
        cs = {c.lower() for c in (j.get("ext") or {}).get("countries", [])}
        if (cs and not cs & only) or (not cs and not any(_word(c, loc) for c in only)):
            return "location"
    if j.get("remote") and not anywhere:
        blocked = {c.lower() for c in r.get("remote_blocked_if_only", [])}
        countries = {c.lower() for c in (j.get("ext") or {}).get("countries", [])}
        text_ok = any(_word(a, loc) for a in r["allow_locations"] if a != "remote")
        if countries:     # a country tag drops it only when the text names no allowed place ("Remote - EMEA" + [US] stays)
            allowed = any(any(_word(a, c) for a in r["allow_locations"] if a != "remote") for c in countries)
            if not text_ok and (countries <= blocked or (r.get("remote_where_allowed") and not allowed)):
                return "location"     # remote_where_allowed: a remote role tied to a country you cannot work from is out
        else:  # no country list (stored jobs, other sources): read the location text
            named = [c for c in blocked if _word(c, loc)]
            others = [a for a in r["allow_locations"] if a != "remote" and _word(a, loc)]
            if named and not others:
                return "location"
        if r.get("remote_where_allowed"):     # "Pakistan only", "(US Only)" in the location or the title
            for m in ONLY_PLACE.finditer(f"{j.get('location') or ''} | {j.get('title') or ''}"):
                place = m.group(1).strip().lower()
                if place not in WORK_MODES and place not in ("remote", "fully remote", "100% remote") \
                        and not any(_word(a, place_text(place)) for a in r["allow_locations"] if a != "remote") \
                        and not any(_word(w, place) for w in REGION_WORDS):
                    return "location"
    ext = j.get("ext") or {}
    allow = {a.lower() for a in r["allow_locations"]}
    if j.get("remote") and not anywhere and ext.get("must_live_in") and ext.get("countries"):
        cs = [str(c).lower() for c in ext["countries"]]          # the countries the person must live in
        if not any(c in allow or any(_word(a, c) for a in allow if a != "remote") for c in cs):
            return "location"
    if j.get("remote") and not anywhere and ext.get("place_is_residence") and str(ext.get("place") or "").strip():
        place = place_text(str(ext["place"]))
        rest = place
        for w in sorted(WORK_MODES, key=len, reverse=True):
            rest = re.sub(rf"\b{re.escape(w)}\b", " ", rest)
        if re.sub(r"[\W_]+", "", rest) and not (any(_word(w, place) for w in REGION_WORDS)
                                               or any(_word(a, place) for a in allow if a != "remote")):
            return "location"           # "Remote" or "Fully Remote" alone limits nothing
    src_countries = [str(c).lower() for c in ext.get("countries") or []]     # "Drammen" with [Norway] from the source
    if not ((r["remote_ok"] and j.get("remote")) or any(_word(a, loc) for a in r["allow_locations"])
            or any(_word(a, c) for c in src_countries for a in allow if a != "remote")):
        return "location"
    if not str(j.get("source") or "").startswith("treg:") and not title_ok(cfg, j["title"]):
        return "title filter"          # free sources send every kind of job: only your titles are scored
    if too_old(r, j, now):
        return "too old"
    return None


def rank_of(fit, weight):
    return round(fit * (0.6 + 0.04 * max(0.0, min(10.0, weight))), 3)


def _lane_text(lanes):
    return " ".join(f"{l['name']}" + (f" ({', '.join(l['phrases'][:6])})" if l.get("phrases") else "") + f": {l['description']}"
                    for l in lanes)


def save_lane(con, b, new=False):
    """Edit a lane (or add one) and re-rank its cards at once; an inactive lane's cards sink to half rank."""
    name = " ".join(str(b.get("name") or "").split())[:80]
    desc = " ".join(str(b.get("description") or "").split())[:600]
    phrases = [" ".join(str(x).split())[:80] for x in (b.get("phrases") or []) if str(x).strip()]
    if len(phrases) > 12:                 # never cut silently: the page says how many to remove
        raise ValueError(f"12 search phrases at most; this has {len(phrases)}. Remove {len(phrases) - 12}.")
    raw = b.get("weight", 5)
    try:
        weight = float(raw)
    except (TypeError, ValueError):
        weight = -1.0
    if str(raw).strip() == "" or not 0 <= weight <= 10:   # an empty or out-of-range weight is refused, never saved as something else
        raise ValueError("The weight is a number from 0 to 10.")
    active = int(bool(b.get("active", True)))
    if new:
        if not name or not desc:
            raise ValueError("Give the lane a name and a description of the work.")
        lid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "lane"
        if lid == "none":                 # "none" is the scorer's "fits no lane"
            lid = "lane-none"
        base, k = lid, 2
        while con.execute("SELECT 1 FROM lanes WHERE id=?", (lid,)).fetchone():
            lid, k = f"{base}-{k}", k + 1
        con.execute("INSERT INTO lanes(id,name,description,phrases,weight,active) VALUES(?,?,?,?,?,?)",
                    (lid, name, desc, json.dumps(phrases), weight, active))
    else:
        lid = str(b["id"])
        old = con.execute("SELECT name, description, phrases FROM lanes WHERE id=?", (lid,)).fetchone()
        if not old:
            raise KeyError(lid)
        if "description" in b and not desc:
            raise ValueError("Describe the work in a sentence or two; Claude reads it when it scores.")
        con.execute("UPDATE lanes SET name=?, weight=?, active=?, description=?, phrases=? WHERE id=?",   # the id stays the key
                    (name or old["name"], weight, active, desc or old["description"],
                     json.dumps(phrases) if "phrases" in b else old["phrases"], lid))   # a field not sent stays as it is
        for r in con.execute("SELECT id, fit FROM jobs WHERE lane=? AND fit IS NOT NULL", (lid,)).fetchall():
            con.execute("UPDATE jobs SET rank=? WHERE id=?", (rank_of(r["fit"], weight) * (1 if active else 0.5), r["id"]))
    con.commit()
    return lid


TASTE_REASONS = ("wrong kind of work", "don't like the project", "too senior", "too junior")


def taste_text(con, n=12):
    """The candidate's latest choices, for the scorer: a hint about taste, never a fact about them."""
    rows = con.execute("SELECT j.title, j.company, f.action, f.reason FROM feedback f JOIN jobs j ON j.id=f.job_id "
                       "WHERE (f.action IN ('save','applied') AND j.status IN ('saved','applied')) "
                       "OR (f.action='dismiss' AND f.reason IN (?,?,?,?) AND j.status='dismissed' AND f.reason=j.dismiss_reason) "
                       "GROUP BY f.job_id ORDER BY MAX(f.id) DESC LIMIT ?", (*TASTE_REASONS, n)).fetchall()
    one = lambda x: " ".join(re.sub(r"[<>]", " ", str(x or "")).split())[:120]   # employer text: one line, no tags
    lines = [("Saved: " if r["action"] != "dismiss" else f"Not interested ({r['reason']}): ") + f"{one(r['title'])} at {one(r['company'])}"
             for r in rows]
    return "\n".join(lines)


def treg_queries(cfg, lanes, summary, since):
    """Few searches, so overlapping lanes are not billed twice: one main search per place group
    built from the strong lanes, and a small extra one for mid-weight lanes.
    Yields (label, tool, body, max_jobs)."""
    t = cfg["treg"]
    base = {"ingested_after": since} if since else {"days_ago": int(t["first_run_days"])}
    if cfg["rules"].get("max_age_days"):     # Hirebase finds old postings again: ask only for recent ones (and pay for those)
        base["days_ago"] = min(int(base.get("days_ago") or 10 ** 6), int(cfg["rules"]["max_age_days"]))
    if t.get("experience_levels"):
        base["experience_levels"] = t["experience_levels"]
    if t.get("exclude_job_board"):
        base["exclude_job_board"] = t["exclude_job_board"]
    if t.get("title_filter"):  # only these kinds of titles are returned (and billed)
        base["job_titles"] = t["title_filter"]
    places = []
    if t.get("remote", True):
        remote = {"location_types": ["Remote"]}
        if t.get("remote_geo"):  # e.g. [{city = "Europe"}]: remote jobs listed in Europe only
            remote["geo_locations"] = t["remote_geo"]
        places.append(("remote", remote))
    if t.get("onsite_places"):
        places.append(("on-site", {"location_types": ["Hybrid", "In-Person"], "geo_locations": t["onsite_places"]}))
    main = [l for l in lanes if l["weight"] >= t["main_lane_weight"]]
    extra = [l for l in lanes if t["extra_lane_weight"] <= l["weight"] < t["main_lane_weight"]]
    searches = []
    if main:
        searches.append(("main", main, int(t["per_query_limit"])))
    if extra and int(t.get("extra_query_limit", 0)) > 0:
        searches.append(("extra", extra, int(t["extra_query_limit"])))
    for name, group, n in searches:
        for place, filt in places:
            body = {"vector": {"query": f"Kinds of work: {_lane_text(group)} Candidate: {summary}"},
                    "lexical": {**base, **filt}, "limit": n}
            yield f"{name}/{place}", "hirebase.jobs.match", body, n


def board_queries(cfg):
    """What to search the free boards for: the profile's own list (at most 20), else its title filter's words (at most 8)."""
    q = [x for x in (cfg.get("sources") or {}).get("queries") or [] if str(x).strip()]
    if q:                       # the person's own list is searched whole
        return list(dict.fromkeys(str(x).strip() for x in q))[:20]
    q = [x for x in (cfg.get("treg") or {}).get("title_filter") or [] if str(x).strip() and not str(x).startswith("-")]
    return list(dict.fromkeys(str(x).strip() for x in q))[:8]


def free_boards(cfg, errors, log=print, step=lambda *a, **k: None):
    """The free sources this profile turned on. A board that fails is reported and skipped."""
    s = cfg.get("sources") or {}
    q = board_queries(cfg)
    calls = [("Himalayas", s.get("himalayas") and q, lambda: sources.himalayas(q, pages=2)),
             ("Jobicy", s.get("jobicy") and q, lambda: sources.jobicy(geo=s.get("jobicy_geo", "europe") or "", industry=s.get("jobicy_industry") or "")),
             ("Remote OK", s.get("remoteok") and q, lambda: sources.remoteok(s.get("remoteok_tag") or "")),
             ("Sweden (Platsbanken)", s.get("jobtech_se") and q, lambda: sources.jobtech_se(q)),
             ("We Work Remotely", s.get("wwr") and q, lambda: sources.wwr(s.get("wwr_categories") or ("remote-design-jobs",)))]
    out, failed, tried = [], [], 0
    if not q and any(s.get(k) for k in ("himalayas", "jobicy", "remoteok", "jobtech_se", "wwr")):
        log("free boards skipped: add title words to look for (Search, Title words) so they know what to look for")
    for name, on, call in calls:
        if not on:
            continue
        tried += 1
        step("search", f"Free board: {name}")
        try:
            got = call()
            out += got
            log(f"{name}: {len(got)} jobs")
        except Exception as e:  # one board down must not stop the run
            failed.append(f"{name}: {e}")
            log(f"free board {name} did not answer: {e}")
    if tried and len(failed) == tried:
        errors.extend(failed)           # only when every free board failed is it a problem of the search
    return out


def gather(cfg, lanes, errors, fixture=None, summary="", log=print, step=lambda *a, **k: None):
    if fixture:
        return sources.load_fixture(fixture), 0.0
    found, treg_cost = [], 0.0
    wl = cfg.get("watchlist", {})
    for kind in ("greenhouse", "lever", "ashby"):
        for slug in wl.get(kind, []):
            try:
                found += getattr(sources, kind)(slug)
            except Exception as e:  # one bad board must not stop the run
                errors.append(f"{kind}:{slug}: {e}")
    t = cfg["treg"]
    enabled = t["enabled"]
    if enabled == "auto":  # on when this profile has a token
        enabled = bool(os.environ.get("TREG_TOKEN"))
    if enabled and not os.environ.get("TREG_TOKEN"):
        errors.append("Treg is enabled but this profile's .env has no TREG_TOKEN")
        enabled = False
    if enabled and not list(treg_queries(cfg, lanes, summary, None)):
        errors.append(f"Treg: no lane reaches weight {t['extra_lane_weight']}, so nothing was searched (put a kind of work in the search under Search, Kinds of work)")
        enabled = False  # and the 'since last run' marker stays where it was, so no days are skipped
    state_path = profile.active().treg_state
    try:
        state = json.loads(state_path.read_text()) if state_path.exists() else {}
        state = state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        state = {}
    try:
        every = max(1, int(float(t.get("every_days", 1) or 1)))
    except (TypeError, ValueError):
        every = 1
    if enabled and every > 1 and state.get("last_ok"):
        try:
            last = dt.datetime.fromisoformat(str(state["last_ok"]))
            last = last if last.tzinfo else last.replace(tzinfo=dt.timezone.utc)
            days = (dt.datetime.now().astimezone().date() - last.astimezone().date()).days      # calendar days, not hours
            if days < every:
                log(f"treg: the paid search runs every {every} days; next one on "
                    f"{(last.astimezone().date() + dt.timedelta(days=every)):%a %d %b}")
                enabled = False
        except (TypeError, ValueError):
            pass
    if enabled:
        started = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
        ok = True
        plan = list(treg_queries(cfg, lanes, summary, state.get("last_ok")))
        for k, (label, tool, body, n) in enumerate(plan, 1):
            step("search", f"Search {k} of {len(plan)}: {label}")
            if treg_cost + n * t["cost_per_job"] > t["max_cost_per_run"]:
                errors.append(f"treg {label}: skipped, run would pass the ${t['max_cost_per_run']} cap")
                ok = False
                continue
            try:
                data, cost = sources.treg_call(tool, body)
                got = sources.hirebase_jobs(data)
                treg_cost += cost or len(data.get("jobs") or []) * t["cost_per_job"]
                found += got
                log(f"treg {label}: {len(got)} jobs")
            except Exception as e:
                errors.append(f"treg {label}: {e}")
                ok = False
        if ok:  # next run asks only for jobs Hirebase saw after this one started
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps({"last_ok": started}))
    found += free_boards(cfg, errors, log, step)   # last: the employer's own or the paid copy of a role wins
    return found, treg_cost


def _same_role(j):
    return (company_key(j.get("company")), title_key(j.get("title")))


def title_key(t):
    """'Lead UX-Designer' and 'Lead UX Designer' match: case and punctuation ignored."""
    return " ".join(re.findall(r"\w+", str(t or "").lower()))


def _shingles(text, n=5):
    w = re.findall(r"\w+", str(text or "").lower())[:1500]
    return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


def _same_company(a, b):
    """'Saxo' and 'Saxo Bank', 'Klaravik' and 'Klaravik Sverige': one name is the start of the other."""
    if not a or not b:
        return False
    a, b = sorted((a.split(), b.split()), key=len)
    return b[:len(a)] == a


class Roles:
    """The roles Job Radar already knows. A posting is a copy of one when it has the same title at the same company
    (or a name that starts the same), or the same title and much the same text under another name: a recruiter,
    a job site or a parent company posting the employer's role."""
    SAME_TEXT = 0.3          # share of 5-word runs two texts have in common; boilerplate alone stays far below

    def __init__(self):
        self.by_title = {}

    def add(self, j, jid=None):
        self.by_title.setdefault(title_key(j.get("title")), []).append(
            {"id": jid, "co": company_key(j.get("company")), "desc": j.get("description"), "sh": None})

    def copy_of(self, j, jid=None):
        """The id of the role this posting copies ('' when that role has no id yet), or None."""
        same = self.by_title.get(title_key(j.get("title"))) or []
        co, mine = company_key(j.get("company")), None
        for r in same:
            if r["id"] is not None and r["id"] == jid:
                continue
            if _same_company(co, r["co"]):
                return r["id"] or ""
        for r in same:
            if r["id"] is not None and r["id"] == jid:
                continue
            if mine is None:
                mine = _shingles(j.get("description"))
                if len(mine) < 30:
                    return None
            if r["sh"] is None:
                r["sh"] = _shingles(r["desc"])
            if len(r["sh"]) >= 30 and len(mine & r["sh"]) / len(mine | r["sh"]) >= self.SAME_TEXT:
                return r["id"] or ""
        return None


def safe_url(u):
    """Only web links are kept: a javascript: or file: link from a listing is dropped."""
    u = str(u or "").strip()
    return u if re.match(r"(?i)https?://", u) else ""


RUN_STEPS = [("search", "Searching for new jobs"), ("rules", "Checking your rules"), ("score", "Scoring with Claude"),
             ("tidy", "Tidying the radar")]


def run(con, cfg, fixture=None, log=print, fetch=True, live_check=True, step=lambda *a, **k: None):
    """step(key, detail): progress for the page, one of RUN_STEPS."""
    """fetch=False only scores jobs left unscored by an earlier run (no Treg spend)."""
    load_env()
    lanes = db.lanes(con)
    fx = facts.gated(facts.load())    # held lines (to confirm, unsourced, [TODO]) do not count towards fit
    t0 = time.time()
    cur = con.execute("INSERT INTO runs(started) VALUES(?)", (t0,))
    run_id = cur.lastrowid
    con.commit()          # never hold the write lock while fetching: pages, buttons and packet builds write meanwhile
    errors, dropped = [], {}
    summary = facts.search_summary(fx)
    step("search", "Treg and your watchlist" if fetch else "skipped: scoring what is left")
    found, treg_cost = gather(cfg, lanes, errors, fixture, summary=summary, log=log, step=step) if fetch else ([], 0.0)
    step("rules", f"{len(found)} jobs found")

    fresh, dupes, per_company, rescued = [], 0, {}, 0
    speaks = " ".join(f["text"] for f in fx["fact"] if f.get("kind") == "language").lower() + " english"
    known = Roles()               # the roles already seen (and this batch's): a copy of one is not a new card
    for r in con.execute(f"SELECT id, company, title, description FROM jobs WHERE {BLOCKING}"):
        known.add(dict(r), r["id"])
    for j in found:
        if not j.get("title"):
            continue
        jid = job_id(j)
        row = con.execute("SELECT status, filter_reason FROM jobs WHERE id=?", (jid,)).fetchone()
        if row:
            con.execute("UPDATE jobs SET last_seen=? WHERE id=?", (t0, jid))
            con.execute("UPDATE jobs SET status=COALESCE(closed_from, CASE WHEN fit IS NULL THEN 'new' ELSE 'scored' END), "
                        "closed_at=NULL, closed_from=NULL WHERE id=? AND status='closed' AND closed_at IS NOT NULL", (jid,))  # back on its board
            if row[0] == "filtered" and row[1] in RECHECK:     # dropped by a rule: the rules may have changed since
                role = _same_role(j)
                reason = rule_check(cfg, j) or (language_gate(j, speaks) and "language")
                if not reason and known.copy_of(j, jid) is not None:
                    continue                                   # another copy of this role is already on the Radar
                if not reason:
                    per_company[role[0]] = per_company.get(role[0], 0) + 1
                    if per_company[role[0]] > cfg["rules"].get("max_per_company", 99):
                        reason = "company flood"
                if reason:
                    if reason != row[1]:
                        con.execute("UPDATE jobs SET filter_reason=? WHERE id=?", (reason, jid))
                    continue
                known.add(j, jid)
                con.execute("UPDATE jobs SET status='new', filter_reason=NULL, fit=NULL, run_id=?, first_seen=? WHERE id=?",
                            (run_id, t0, jid))          # new to the Radar today: its card's days start now
                rescued += 1
                fresh.append({"id": jid, **j})
            continue
        role = _same_role(j)  # one role posted for several cities or boards is one card
        if known.copy_of(j) is not None:
            dupes += 1
            continue
        reason = rule_check(cfg, j)
        if not reason and (need := language_gate(j, speaks)):
            reason = "language"     # the posting needs a language the person does not list (free check, before scoring)
        if not reason:              # a copy a rule drops (e.g. "US only" on one board) never hides a good copy elsewhere
            known.add(j, jid)
        if not reason:
            per_company[role[0]] = per_company.get(role[0], 0) + 1
            if per_company[role[0]] > cfg["rules"].get("max_per_company", 99):
                reason = "company flood"
        con.execute(
            "INSERT INTO jobs(id,source,company,title,location,remote,url,description,posted,salary,first_seen,last_seen,status,filter_reason,run_id,level)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (jid, j["source"], j["company"], j["title"], j["location"], int(bool(j.get("remote"))), safe_url(j.get("url")),
             j.get("description"), j.get("posted"), j.get("salary"), t0, t0,
             "filtered" if reason else "new", reason, run_id, str((j.get("ext") or {}).get("level") or "") or None))
        if reason:
            dropped[reason] = dropped.get(reason, 0) + 1
        else:
            fresh.append({"id": jid, **j})
    con.commit()
    n_new = len(fresh) - rescued            # new to Job Radar (rescued rows were seen before)
    log(f"fetched {len(found)}, repeats of a known role {dupes}, new {n_new + sum(dropped.values())}, "
        f"passed rules {len(fresh)}" + (f" ({rescued} dropped earlier, passing today's rules)" if rescued else ""))
    # jobs an earlier run stored but could not score (e.g. a failed request) get scored now
    known = {j["id"] for j in fresh}
    for r in con.execute("SELECT * FROM jobs WHERE status='new' AND fit IS NULL AND filter_reason IS NULL").fetchall():
        if r["id"] not in known:
            fresh.append(dict(r))

    weights = {l["id"]: l["weight"] for l in lanes}
    n = cfg["models"]["jobs_per_score_call"]
    llm_cost, kept, scored = 0.0, 0, 0
    profile = facts.profile_text(fx)
    taste = taste_text(con)
    step("score", f"{len(fresh)} jobs to score" if fresh else "nothing new to score")
    for i in range(0, len(fresh), n):
        step("score", f"{min(i + n, len(fresh))} of {len(fresh)} jobs")
        chunk = fresh[i:i + n]
        try:
            res, c = llm.score_jobs(cfg, con, profile, lanes, list(fx["variants"]), chunk, taste=taste)
        except Exception as e:
            errors.append(f"scoring chunk {i // n}: {e}")
            continue
        llm_cost += c
        for j in chunk:
            r = res.get(j["id"])
            if not r:
                continue
            scored += 1
            if r["hard_misfit"] and r["gaps"] and all(str(g).strip().lower().startswith("to confirm") for g in r["gaps"]):
                r["hard_misfit"] = False    # a hard misfit names a must-have they fail; "to confirm" items never are one
            low = r["hard_misfit"] or r["fit"] < cfg["rules"]["fit_threshold"] or r["lane"] == "none"
            reason = "hard requirement" if r["hard_misfit"] else ("no lane" if r["lane"] == "none" else ("low fit" if low else None))
            jl = cfg["rules"].get("junior_lanes") or []
            if not reason and jl and is_junior(j) and r["lane"] not in jl:
                reason = "too junior"       # junior roles only where the person said they are welcome
            if reason:
                dropped[reason] = dropped.get(reason, 0) + 1
            else:
                kept += 1
            con.execute(
                "UPDATE jobs SET status=?, filter_reason=?, lane=?, fit=?, rank=?, why_exists=?, why_fit=?, gaps=?, variant=? WHERE id=?",
                ("filtered" if reason else "scored", reason, r["lane"], r["fit"], rank_of(r["fit"], weights.get(r["lane"], 5)),
                 r["why_exists"], r["why_fit"], json.dumps(r["gaps"]), r["variant"], j["id"]))
        con.commit()

    step("tidy", "closed postings and old cards")
    if fetch and not fixture:
        freshness(con, cfg, found, errors, log, live_check)
    con.execute(
        "UPDATE runs SET finished=?, fetched=?, new=?, after_rules=?, scored=?, kept=?, cost_llm=?, cost_treg=?, dropped=?, errors=? WHERE id=?",
        (time.time(), len(found), n_new + sum(v for k, v in dropped.items() if k in RULE_REASONS), len(fresh), scored, kept,
         round(llm_cost, 5), round(treg_cost, 5), json.dumps(dropped), json.dumps(errors), run_id))
    con.commit()
    log(f"scored {scored}, kept {kept}, cost: Claude ${llm_cost:.4f}, Treg ${treg_cost:.4f}")
    for e in errors:
        log("error: " + e)
    if not fixture:
        notify(con, cfg, run_id, errors)
    return run_id


def close_job(con, jid, now=None):
    """Closed, remembering what it was (saved, scored…) so it can come back as that."""
    con.execute("UPDATE jobs SET closed_from=CASE WHEN status='closed' THEN closed_from ELSE status END, status='closed', closed_at=? "
                "WHERE id=?", (now or time.time(), jid))


def freshness(con, cfg, found, errors, log=print, live_check=True):
    """Close watchlist jobs gone from their board; check saved roles for a closed posting now and then;
    take open cards nobody saved off the radar after card_days. No model and no Treg cost."""
    now, r = time.time(), cfg["rules"]
    seen = {job_id(j) for j in found}
    wl = cfg.get("watchlist", {})
    failed = {x.split(": ", 1)[0] for x in errors}
    boards = {f"{k}:{slug}" for k in ("greenhouse", "lever", "ashby") for slug in wl.get(k, [])} - failed
    closed = 0
    for row in con.execute("SELECT id, source FROM jobs WHERE status IN ('new','scored','saved')").fetchall():
        if row["source"] in boards and row["id"] not in seen:
            if con.execute("SELECT 1 FROM feedback WHERE job_id=? AND action='restore' LIMIT 1", (row["id"],)).fetchone():
                continue                  # brought back by hand once: the person knows better than the board (a 404 still closes it)
            close_job(con, row["id"], now)
            closed += 1
    old_cards, copies = tidy_cards(con, cfg)
    con.commit()          # no web request inside a write transaction
    state_path = profile.active().data / "liveness.json"
    try:
        state = json.loads(state_path.read_text())
    except (OSError, ValueError):
        state = {}
    last, cards = state.get("last", 0), state.get("cards", {})
    if live_check:                                        # the daily search only, not the page: web requests take time
        from . import packet
        due_saved = now - last >= float(r.get("liveness_days", 7)) * 86400
        rows = con.execute("SELECT * FROM jobs WHERE status IN ('scored', 'saved') AND url IS NOT NULL AND url != '' "
                           "ORDER BY first_seen").fetchall()
        for job in rows:
            saved = job["status"] == "saved"
            if (saved and not due_saved) or (not saved and now - cards.get(job["id"], 0) < 2 * 86400):
                continue                                  # open cards every 2 days, saved roles every liveness_days
            try:
                live, note = packet.inspect_posting(job)[:2]
            except Exception:
                live, note = None, ""
            if not saved:
                cards[job["id"]] = now
            # a saved role closes only on a 404/410 or the board's API; a card also when its page says it is closed
            if live is False and (not saved or not note.startswith("page says")):
                close_job(con, job["id"], now)
                con.commit()
                closed += 1
            time.sleep(0.5)                               # one site at a time, gently (LinkedIn refuses a burst)
        open_ids = {x[0] for x in con.execute("SELECT id FROM jobs WHERE status='scored'")}
        state = {"last": now if due_saved else last, "cards": {k: v for k, v in cards.items() if k in open_ids}}
        state_path.write_text(json.dumps(state))
    old = con.execute("UPDATE jobs SET status='filtered', filter_reason='old card' WHERE status='scored' AND first_seen < ?",
                      (now - float(r.get("card_days", 21)) * 86400,)).rowcount
    con.commit()
    if closed or old or old_cards or copies:
        log(f"freshness: {closed} closed postings, {old} old cards, {old_cards} old postings and {copies} copies off the radar")


def tidy_cards(con, cfg):
    """Open cards that should not be on the Radar: posted too long ago (by the posting's own date), or a copy of a
    role already there, saved, applied to or turned down. -> (too old, copies). No web request."""
    r, old, copies = cfg["rules"], 0, 0
    for row in con.execute("SELECT id, source, posted FROM jobs WHERE status IN ('new', 'scored')").fetchall():
        if too_old(r, dict(row)):
            old += con.execute("UPDATE jobs SET status='filtered', filter_reason='too old' WHERE id=?", (row["id"],)).rowcount
    known = Roles()
    for row in con.execute("SELECT id, company, title, description FROM jobs WHERE status IN ('saved', 'applied', 'dismissed')"):
        known.add(dict(row), row["id"])
    for row in con.execute("SELECT id, company, title, description FROM jobs WHERE status IN ('new', 'scored') "
                           "ORDER BY first_seen, id").fetchall():
        if known.copy_of(dict(row), row["id"]) is not None:     # the earliest card stays; later copies leave
            copies += con.execute("UPDATE jobs SET status='filtered', filter_reason='duplicate' WHERE id=?",
                                  (row["id"],)).rowcount
        else:
            known.add(dict(row), row["id"])
    return old, copies


def notify(con, cfg, run_id, errors):
    """A Mac notification for a failed search or a role at or above notify.min_fit (never in tests)."""
    import subprocess
    import sys
    n = cfg.get("notify", {})
    if sys.platform != "darwin" or not n.get("enabled", True) or llm.fake():
        return
    top = con.execute("SELECT title, company, fit FROM jobs WHERE run_id=? AND status='scored' AND fit>=? ORDER BY fit DESC",
                      (run_id, float(n.get("min_fit", 9)))).fetchall()
    if errors:
        msg = f"The search had a problem: {errors[0][:120]}. See Report."
    elif top:
        msg = f"{len(top)} strong fit{'s' if len(top) != 1 else ''}: {top[0]['title']} at {top[0]['company']} ({top[0]['fit']:.0f}/10)"
    else:
        return
    try:
        subprocess.run(["osascript", "-e", "on run argv", "-e", 'display notification (item 1 of argv) with title "Job Radar"',
                        "-e", "end run", msg], capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


RULE_REASONS = {"excluded title word", "avoid-list company", "location", "too old", "title filter", "language"}

# feedback -> lane weight nudges
NUDGE = {"save": 0.25, "applied": 0.5, "dismiss:wrong kind of work": -0.5}
DISMISS_REASONS = ["wrong kind of work", "don't like the project", "too senior", "too junior", "location or visa", "company", "pay", "already applied elsewhere"]


FOLLOW_UP_DAYS = 10
STAGES = ["applied", "interviewing", "offer", "rejected", "no reply", "withdrew"]


def track(con, job_id_, stage=None, notes=None, follow_up_days=None, follow_up_on=None):
    """After applying: the stage, your notes, and when to follow up (0 days = no follow-up; follow_up_on is a date,
    "YYYY-MM-DD", or "" for none)."""
    if not con.execute("SELECT 1 FROM jobs WHERE id=? AND status='applied'", (job_id_,)).fetchone():
        raise KeyError(job_id_)
    if stage is not None:
        if stage not in STAGES:
            raise ValueError(f"unknown stage {stage!r}")
        con.execute("UPDATE jobs SET stage=? WHERE id=?", (stage, job_id_))   # a finished stage keeps its date (for an Undo);
                                                                             # the reminders leave finished stages out
    if notes is not None:
        con.execute("UPDATE jobs SET notes=? WHERE id=?", (str(notes)[:5000], job_id_))
    if follow_up_days is not None:
        d = max(0.0, min(365.0, float(follow_up_days)))
        con.execute("UPDATE jobs SET follow_up_at=? WHERE id=?", (time.time() + d * 86400 if d > 0 else None, job_id_))
    if follow_up_on is not None:
        on = str(follow_up_on).strip()
        at = dt.datetime.strptime(on, "%Y-%m-%d").replace(hour=9).timestamp() if on else None   # 09:00 that day, local time
        con.execute("UPDATE jobs SET follow_up_at=? WHERE id=?", (at, job_id_))
    con.commit()


def feedback(con, job_id_, action, reason=""):
    row = con.execute("SELECT lane FROM jobs WHERE id=?", (job_id_,)).fetchone()
    if not row:
        raise KeyError(job_id_)
    key = f"{action}:{reason}" if action == "dismiss" else action
    delta = NUDGE.get(key, 0.0)
    if action == "restore":          # a dismissed card, or one the rules or the scorer dropped, back on the radar
        j = con.execute("SELECT status, fit, dismiss_reason, closed_from, prev_status FROM jobs WHERE id=?", (job_id_,)).fetchone()
        if j["status"] not in ("dismissed", "filtered", "closed"):
            return 0.0                   # already back (a second click from an old tab): nothing to undo
        undo = con.execute("SELECT delta FROM feedback WHERE job_id=? AND action='dismiss' ORDER BY id DESC LIMIT 1", (job_id_,)).fetchone()
        delta = -(undo["delta"] or 0.0) if undo and j["status"] == "dismissed" else 0.0
        was = j["closed_from"]
        if j["status"] == "closed" and was is None:  # closed before closed_from was kept: was it saved?
            was = "saved" if con.execute("SELECT 1 FROM feedback WHERE job_id=? AND action IN ('save','applied')",
                                         (job_id_,)).fetchone() else None
        back = (was if j["status"] == "closed" and was in ("saved", "applied") else
                "saved" if j["status"] == "dismissed" and j["prev_status"] == "saved" else ("scored" if j["fit"] is not None else "new"))
        con.execute("UPDATE packets SET status='draft' WHERE job_id=? AND status='closed' AND cover_letter IS NOT NULL", (job_id_,))
        con.execute("DELETE FROM packets WHERE job_id=? AND status='closed'", (job_id_,))   # so 'Build packet' shows again
        con.execute("UPDATE jobs SET status=?, dismiss_reason=NULL, filter_reason=NULL, closed_at=NULL, closed_from=NULL, "
                    "first_seen=? WHERE id=?", (back, time.time(), job_id_))   # a fresh 21 days before it counts as an old card
    elif action == "unapply":        # pressed by mistake: back to saved, the applied nudge taken back
        undo = con.execute("SELECT delta FROM feedback WHERE job_id=? AND action='applied' ORDER BY id DESC LIMIT 1", (job_id_,)).fetchone()
        cur = con.execute("UPDATE jobs SET status='saved' WHERE id=? AND status='applied'", (job_id_,))   # dates and stage kept for an Undo
        delta = -(undo["delta"] or 0.0) if undo and cur.rowcount == 1 else 0.0
    elif action == "applied":
        now = time.time()
        last = con.execute("SELECT action, at FROM feedback WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id_,)).fetchone()
        if not (last and last["action"] == "unapply" and now - last["at"] < 7 * 86400):   # an Undo keeps the old dates; a new apply starts fresh
            con.execute("UPDATE jobs SET applied_at=NULL, follow_up_at=NULL, stage=NULL WHERE id=?", (job_id_,))
        con.execute("UPDATE jobs SET status='applied', applied_at=COALESCE(applied_at, ?), follow_up_at=COALESCE(follow_up_at, ?), "
                    "stage=COALESCE(stage, 'applied') WHERE id=?", (now, now + FOLLOW_UP_DAYS * 86400, job_id_))
    else:
        j = con.execute("SELECT status, fit FROM jobs WHERE id=?", (job_id_,)).fetchone()
        if action == "unsave":
            if j["status"] != "saved":
                return 0.0
            undo = con.execute("SELECT action, delta FROM feedback WHERE job_id=? AND action IN ('save','unsave') ORDER BY id DESC LIMIT 1",
                               (job_id_,)).fetchone()
            delta = -(undo["delta"] or 0.0) if undo and undo["action"] == "save" else 0.0   # never take one save back twice
            status = "scored" if j["fit"] is not None else "new"
        else:
            status = {"save": "saved", "dismiss": "dismissed"}[action]
        prev = j["status"] if action == "dismiss" and j["status"] in ("saved", "scored", "new") else None
        con.execute("UPDATE jobs SET status=?, dismiss_reason=?, prev_status=COALESCE(?, prev_status) WHERE id=?",
                    (status, reason or None, prev, job_id_))
    if delta and row["lane"]:
        before = con.execute("SELECT weight FROM lanes WHERE id=?", (row["lane"],)).fetchone()
        con.execute("UPDATE lanes SET weight=MIN(10, MAX(0, weight+?)) WHERE id=?", (delta, row["lane"]))
        after = con.execute("SELECT weight FROM lanes WHERE id=?", (row["lane"],)).fetchone()
        if before and after:
            delta = after["weight"] - before["weight"]      # store the real change, so an undo returns to the same weight
        w = con.execute("SELECT weight, active FROM lanes WHERE id=?", (row["lane"],)).fetchone()
        if w:  # re-rank open cards in that lane (an inactive lane's cards stay at half rank)
            for r in con.execute("SELECT id, fit FROM jobs WHERE lane=? AND fit IS NOT NULL", (row["lane"],)).fetchall():
                con.execute("UPDATE jobs SET rank=? WHERE id=?", (rank_of(r["fit"], w["weight"]) * (1 if w["active"] else 0.5), r["id"]))
    con.execute("INSERT INTO feedback(job_id,action,reason,lane,delta,at) VALUES(?,?,?,?,?,?)",
                (job_id_, action, reason, row["lane"], delta, time.time()))
    con.commit()
    return delta


def safe_run(con, cfg, **kw):
    t0 = time.time()
    try:
        return run(con, cfg, **kw)
    except BaseException as ex:        # also Ctrl-C: the run is closed, then the interrupt goes on
        traceback.print_exc()
        try:      # close the run, so the page says it stopped instead of "still running"
            con.rollback()
            con.execute("UPDATE runs SET finished=?, errors=? WHERE finished IS NULL AND started>=?",
                        (time.time(), json.dumps([f"the search stopped: {type(ex).__name__}: {ex}"]), t0 - 1))
            con.commit()
        except Exception:
            pass
        if not isinstance(ex, Exception):
            raise
        return None
