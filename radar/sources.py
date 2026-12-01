"""Job sources. Each returns normalized dicts:
{source, company, title, location, remote, url, description, posted, salary}
Free: Greenhouse, Lever, Ashby public boards. Paid: Treg (broad discovery)."""
import datetime as dt
import html
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

UA = {"User-Agent": "job-radar/0.1 (personal job search)"}


def http_json(url, headers=None, timeout=30):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def strip_html(s):
    s = html.unescape(s or "")
    s = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "- ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()


def _iso(v):
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):  # epoch ms (Lever)
        return dt.datetime.fromtimestamp(v / 1000, dt.timezone.utc).isoformat()
    return str(v)


def is_remote_text(*parts):
    t = " ".join(p for p in parts if p).lower()
    return any(w in t for w in ("remote", "anywhere", "work from home", "distributed"))


def greenhouse(slug):
    d = http_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    out = []
    for j in d.get("jobs", []):
        loc = (j.get("location") or {}).get("name", "")
        out.append(dict(
            source=f"greenhouse:{slug}", company=j.get("company_name") or slug, title=j.get("title", ""),
            location=loc, remote=is_remote_text(loc), url=j.get("absolute_url"),
            description=strip_html(j.get("content")), posted=_iso(j.get("first_published") or j.get("updated_at")),
            salary=None, ext={"board": slug, "id": j.get("id")},
        ))
    return out


def lever(slug):
    d = http_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    out = []
    for j in d:
        cat = j.get("categories") or {}
        loc = cat.get("location", "")
        desc = j.get("descriptionPlain") or strip_html(j.get("description"))
        for lst in j.get("lists") or []:
            desc += f"\n\n{lst.get('text', '')}\n" + strip_html(lst.get("content"))
        sr = j.get("salaryRange") or {}
        out.append(dict(
            source=f"lever:{slug}", company=slug, title=j.get("text", ""), location=loc,
            remote=j.get("workplaceType") == "remote" or is_remote_text(loc), url=j.get("hostedUrl"),
            description=desc, posted=_iso(j.get("createdAt")),
            salary=f"{sr.get('min')}-{sr.get('max')} {sr.get('currency', '')}".strip() if sr else None,
            ext={"apply": j.get("applyUrl")},
        ))
    return out


def ashby(slug):
    d = http_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    out = []
    for j in d.get("jobs", []):
        loc = j.get("location", "")
        comp = (j.get("compensation") or {}).get("compensationTierSummary")
        out.append(dict(
            source=f"ashby:{slug}", company=slug, title=j.get("title", ""), location=loc,
            remote=bool(j.get("isRemote")) or is_remote_text(loc, j.get("workplaceType")),
            url=j.get("jobUrl"), description=j.get("descriptionPlain") or strip_html(j.get("descriptionHtml")),
            posted=_iso(j.get("publishedAt")), salary=comp, ext={"apply": j.get("applyUrl")},
        ))
    return out


# ---- free boards (no key; their terms ask for a visible credit and their own job links, which the cards keep) ----
# Researched 28 Nov 2026: Himalayas (personal use allowed, credit and applicationLink), Jobicy (credit, Jobicy URL),
# Remote OK (credit, link back), JobTech / Arbetsförmedlingen (ads are CC0). Remotive and Arbeitnow ignore their own
# filters and had no design roles; Working Nomads only has an internal API.
# We Work Remotely, read 1 Dec 2026 in a browser: its terms grant a personal right to access and use what it makes
# available and say nothing against feeds or automated reading; robots.txt allows the category RSS feeds, which the
# site lists in its footer. Read once a day, each job keeps its WWR link.

SOURCE_NAMES = {"himalayas": "Himalayas", "jobicy": "Jobicy", "remoteok": "Remote OK", "jobtech": "Arbetsförmedlingen", "wwr": "We Work Remotely",
                "greenhouse": "the company's careers page", "lever": "the company's careers page", "ashby": "the company's careers page",
                "treg": "Hirebase"}


def source_name(source):
    return SOURCE_NAMES.get(str(source or "").split(":")[0], "")


REGIONS = {"europe", "emea", "anywhere", "worldwide", "global", "eu", "eea", "latam", "apac", "americas", "north america", "asia"}


def _txt(v):
    """Remote OK sends UTF-8 read as Latin-1 ("â€”" for a dash): repair it, else keep the text."""
    s = html.unescape(str(v or ""))
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def _epoch_iso(v):
    try:
        return dt.datetime.fromtimestamp(float(v), dt.timezone.utc).isoformat() if v not in (None, "") else None
    except (TypeError, ValueError, OSError):
        return None


def himalayas(queries, pages=1):
    """Remote jobs: one search per query, newest first. locationRestrictions lists the countries allowed (empty: anywhere)."""
    out, seen, last_err, asked = [], set(), None, 0
    for q in queries:
        asked += 1
        for page in range(1, pages + 1):
            try:
                d = http_json(f"https://himalayas.app/jobs/api/search?q={urllib.parse.quote(q)}&sort=recent&page={page}")
            except Exception as e:       # keep what the other queries found
                last_err = e
                break
            for j in d.get("jobs") or []:
                key = j.get("guid") or j.get("applicationLink")
                if not key or key in seen:
                    continue
                seen.add(key)
                countries = [str(c) for c in j.get("locationRestrictions") or []]
                sen = [str(x) for x in j.get("seniority") or []]
                out.append(dict(
                    source="himalayas", company=str(j.get("companyName") or ""), title=str(j.get("title") or ""),
                    location=((", ".join(countries[:4]) + (f" +{len(countries) - 4} more" if len(countries) > 4 else "") + " (Remote)")
                              if countries else "Anywhere (Remote)"), remote=True,
                    url=j.get("applicationLink") or key, description=strip_html(j.get("description") or j.get("excerpt")),
                    posted=_epoch_iso(j.get("pubDate")), salary=None,
                    ext={"countries": countries, "level": sen[0] if len(sen) == 1 else "", "must_live_in": True},
                ))
    if last_err and not out:
        raise last_err
    return out


def jobicy(geo="europe", industry=""):
    """Remote jobs from the last 7 days. jobGeo says where the person must live."""
    q = urllib.parse.urlencode({k: v for k, v in (("count", 100), ("geo", geo), ("industry", industry)) if v})
    d = http_json(f"https://jobicy.com/api/v2/remote-jobs?{q}")
    out = []
    for j in d.get("jobs") or []:
        g = j.get("jobGeo")
        geo_text = ", ".join(map(str, g)) if isinstance(g, list) else str(g or "")
        parts = [c.strip() for c in geo_text.split(",") if c.strip()]
        countries = [] if any(p.lower() in REGIONS for p in parts) else parts   # "EMEA, USA" is open to Europe
        out.append(dict(
            source="jobicy", company=str(j.get("companyName") or ""), title=html.unescape(str(j.get("jobTitle") or "")),
            location=f"{geo_text} (Remote)" if geo_text else "Remote", remote=True, url=str(j.get("url") or "") or None,
            description=strip_html(j.get("jobDescription") or j.get("jobExcerpt")), posted=str(j.get("pubDate") or "") or None, salary=None,
            ext={"countries": countries, "level": str(j.get("jobLevel") or ""), "must_live_in": True},
        ))
    return out


def remoteok(tag="design"):
    """Remote jobs tagged with `tag` (loose tags: the title filter does the real work)."""
    d = http_json("https://remoteok.com/api" + (f"?tag={urllib.parse.quote(tag)}" if tag else ""))
    out = []
    for j in d[1:] if isinstance(d, list) else []:
        if not isinstance(j, dict) or not j.get("position"):
            continue
        loc = _txt(j.get("location"))
        out.append(dict(
            source="remoteok", company=_txt(j.get("company")), title=_txt(j.get("position")),
            location=f"{loc} (Remote)" if loc else "Remote", remote=True, url=str(j.get("url") or j.get("apply_url") or "") or None,
            description=strip_html(_txt(j.get("description"))), posted=str(j.get("date") or "") or None, salary=None,
            ext={"place_is_residence": True, "place": loc},
        ))
    return out


def http_text(url, headers=None, timeout=30):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def wwr(categories=("remote-design-jobs", "remote-product-jobs")):
    """We Work Remotely: remote jobs from its category RSS feeds. <region> says where the person must live
    ("Anywhere in the World", "Europe Only", "USA Only"); titles read "Company: Title"."""
    import email.utils
    import xml.etree.ElementTree as ET
    out, seen, last_err = [], set(), None
    for cat in categories:
        try:
            root = ET.fromstring(http_text(f"https://weworkremotely.com/categories/{urllib.parse.quote(cat)}.rss"))
        except Exception as e:           # keep what the other feeds found
            last_err = e
            continue
        for it in root.iter("item"):
            link = (it.findtext("link") or it.findtext("guid") or "").strip()
            if not link or link in seen:
                continue
            seen.add(link)
            head = html.unescape(it.findtext("title") or "")
            company, _, title = head.partition(": ")
            if not title:
                company, title = "", head
            region = (it.findtext("region") or "").strip()
            place = re.sub(r"\s+only$", "", region, flags=re.I).replace("Anywhere in the World", "Anywhere")
            countries = [re.sub(r"^[^\w]+", "", c).strip() for c in re.split(r"\s+and\s+|,", it.findtext("country") or "")]
            countries = [c for c in countries if c]
            if countries and place in ("", "Anywhere"):     # "Anywhere in the World" is WWR's default: a country tag is the real limit
                place = ", ".join(countries)
            try:
                posted = email.utils.parsedate_to_datetime(it.findtext("pubDate") or "").isoformat()
            except (TypeError, ValueError):
                posted = None
            out.append(dict(
                source="wwr", company=company.strip(), title=title.strip(), location=f"{place or 'Remote'} (Remote)",
                remote=True, url=link, description=strip_html(it.findtext("description") or ""), posted=posted, salary=None,
                ext={"place_is_residence": True, "place": place, **({"countries": countries, "must_live_in": True} if countries else {})},
            ))
    if last_err and not out:
        raise last_err
    return out


def jobtech_se(queries, limit=50):
    """Sweden's public employment service (Platsbanken). Ads are CC0. On-site and hybrid jobs in Sweden."""
    out, seen, last_err = [], set(), None
    for q in queries:
        try:
            d = http_json(f"https://jobsearch.api.jobtechdev.se/search?q={urllib.parse.quote(q)}&limit={limit}")
        except Exception as e:           # keep what the other queries found
            last_err = e
            continue
        for j in d.get("hits") or []:
            if j.get("id") in seen or j.get("removed"):
                continue
            seen.add(j.get("id"))
            a = j.get("workplace_address") or {}
            place = a.get("municipality") or a.get("city") or a.get("region") or ""
            country = "Sweden" if str(a.get("country") or "Sverige") in ("Sverige", "Sweden") else str(a.get("country"))
            model = str((j.get("workplace_model") or {}).get("label") or "") if isinstance(j.get("workplace_model"), dict) else ""
            out.append(dict(
                source="jobtech", company=str((j.get("employer") or {}).get("name") or ""), title=str(j.get("headline") or ""),
                location=", ".join(x for x in (place, country) if x) + (f" ({model})" if model else ""),
                remote="distans" in model.lower() or "remote" in model.lower(),
                url=str(j.get("webpage_url") or (j.get("application_details") or {}).get("url") or "") or None,
                description=str((j.get("description") or {}).get("text") or ""), posted=str(j.get("publication_date") or "") or None, salary=None,
                ext={"countries": ["Sweden"]},
            ))
    if last_err and not out:
        raise last_err
    return out


# ---- Treg / Hirebase ------------------------------------------------------------
# Treg relays a catalog tool: POST https://treg.to/call/<tool-id> with X-Treg-Token and a JSON body.
# We call Hirebase directly (hirebase.jobs.match = semantic search against a profile text,
# hirebase.jobs.search = title search). Both bill $0.0015 per job returned; an empty page is free.
# Parameters: https://treg.to/catalog/endpoints/hirebase.jobs.match (read 26 Nov 2026).

def treg_call(tool, body, timeout=60):
    """-> (json, cost_usd). Cost comes from Treg's X-Treg-Cost-Micro header."""
    token = os.environ.get("TREG_TOKEN")
    if not token:
        raise RuntimeError("TREG_TOKEN is not set (.env)")
    import time
    import uuid
    key = str(uuid.uuid4())          # the same key on the retry, so a call that went through is not billed twice
    req = urllib.request.Request(
        f"https://treg.to/call/{tool}", data=json.dumps(body).encode(), method="POST",
        headers={**UA, "X-Treg-Token": token, "content-type": "application/json", "Idempotency-Key": key})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                cost = int(r.headers.get("X-Treg-Cost-Micro") or 0) / 1e6
                return json.loads(r.read().decode("utf-8")), cost
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if (e.code >= 500 or e.code == 409) and attempt == 1:   # 409: the first call with this key is still running
                try:
                    w = float(e.headers.get("Retry-After") or 3)
                    wait = 3.0 if w != w else max(0.0, min(15.0, w))     # nan -> 3 s
                except (TypeError, ValueError):
                    wait = 3.0
                time.sleep(wait)
                continue
            raise RuntimeError(f"Treg {tool} HTTP {e.code}: {detail}") from None
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, ValueError) as e:   # a reset or cut answer
            if attempt == 1:
                time.sleep(3)
                continue
            r = getattr(e, "reason", None) or e
            raise RuntimeError(f"Treg {tool}: {str(r) or type(r).__name__}") from None


def normalize_hirebase(j):
    locs = j.get("locations") or []
    countries = sorted({(l.get("country") or "").strip() for l in locs if isinstance(l, dict) and l.get("country")})
    loc = j.get("location_raw") or ", ".join(
        ", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in locs if isinstance(l, dict))
    lt = (j.get("location_type") or "").lower()
    sal = j.get("salary_range")
    if isinstance(sal, dict) and (sal.get("min") or sal.get("max")):
        sal = f"{sal.get('min') or '?'}–{sal.get('max') or '?'} {sal.get('currency') or ''} {sal.get('period') or ''}".strip()
    else:
        sal = None
    desc = strip_html(j.get("description") or "")
    if j.get("requirements_summary"):
        desc = f"Requirements summary: {j['requirements_summary']}\n\n{desc}"
    return dict(
        source="treg:hirebase:" + str(j.get("job_board") or "jobs"),
        company=str(j.get("company_name") or ""), title=str(j.get("job_title") or ""),
        location=(f"{loc} ({j.get('location_type')})" if j.get("location_type") else loc) or "",
        remote=lt == "remote" or is_remote_text(loc), url=j.get("application_link") or j.get("job_board_link"),
        description=desc, posted=_iso(j.get("date_posted")), salary=sal,
        ext={"countries": countries, "level": j.get("experience_level"), "visa": j.get("visa_sponsored"),
             "expired": j.get("expired"), "hirebase_id": j.get("_id")},
    )


def hirebase_jobs(data):
    return [normalize_hirebase(j) for j in (data.get("jobs") or []) if isinstance(j, dict) and not j.get("expired")]


def load_fixture(path):
    with open(path) as f:
        return json.load(f)
