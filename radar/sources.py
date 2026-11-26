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
