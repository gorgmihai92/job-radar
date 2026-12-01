"""Offline checks: no network, no Claude calls (RADAR_FAKE_LLM=1), no real profile touched.
Run:  .venv/bin/python -m pytest      (or without pytest: .venv/bin/python tests/test_offline.py)"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["RADAR_FAKE_LLM"] = "1"
HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures"
sys.path.insert(0, str(HERE.parent))
HOME = Path(tempfile.mkdtemp())
os.environ["RADAR_HOME"] = str(HOME)
os.environ.pop("RADAR_PROFILE", None)
os.environ.pop("RADAR_DB", None)
shutil.copytree(FIX / "tester", HOME / "tester")

from radar import app, db, facts, packet, pipeline, profile, sources, tomlw  # noqa: E402

P = profile.activate(profile.Profile("tester"))


def sample_jobs():
    """The sample jobs with posting dates relative to today, so the tests do not expire."""
    import datetime as d
    jobs = json.load(open(FIX / "sample_jobs.json"))
    now = d.datetime.now(d.timezone.utc)
    for j in jobs:
        j["posted"] = (now - d.timedelta(days=60 if j["title"] == "AI Solutions Designer" else 2)).isoformat()
    out = HOME / "sample_jobs.json"
    out.write_text(json.dumps(jobs))
    return str(out)


def fresh_con():
    """A clean database for one test, inside the tester profile."""
    if P.db_path.exists():
        P.db_path.unlink()
    for p in (P.treg_state,):
        if p.exists():
            p.unlink()
    con = db.connect()
    db.seed_lanes(con, P.config()["lanes"])
    return con


def test_profiles():
    import datetime as d
    assert profile.names() == ["tester"] and profile.resolve().name == "tester"
    cfg = P.config()
    assert cfg["models"]["score"] and cfg["server"]["port"] == 8799            # defaults merged under the profile
    assert cfg["treg"]["per_query_limit"] == 10 and "-engineer" in cfg["treg"]["title_filter"]
    (HOME / "tester" / ".env").write_text("export TREG_TOKEN=abc\nANTHROPIC_API_KEY=\n")
    os.environ["TREG_TOKEN"] = "other-person"
    os.environ["ANTHROPIC_API_KEY"] = "other-person"
    P.load_env()
    assert os.environ["TREG_TOKEN"] == "abc"                                    # the profile's key wins
    assert "ANTHROPIC_API_KEY" not in os.environ                                # and the shell's is never borrowed
    (HOME / "tester" / ".env").unlink()
    P.load_env()
    assert "TREG_TOKEN" not in os.environ
    from radar import llm
    os.environ.pop("RADAR_FAKE_LLM")
    try:
        llm._client()
        raise AssertionError("a profile without a key must not call Claude")
    except RuntimeError:
        pass
    finally:
        os.environ["RADAR_FAKE_LLM"] = "1"
    s = facts.search_summary(facts.load())
    assert "Test Person" not in s and "Bucharest" not in s and s, s             # the job search never gets personal details
    assert facts.bad_dates(facts.load()) == []
    assert facts._month("International", today=d.date(2026, 1, 1)) is None
    tot = facts.experience_totals(facts.load(), today=d.date(2026, 11, 26))
    assert tot == "about 5 years in design roles, about 3 years in business analysis roles, about 8 years of work in total", tot
    txt = facts.profile_text(facts.load())
    assert "Where they can work" in txt and "Work rights: EU" in txt and "Languages: Romanian" in txt
    print("profile checks passed")


def test_pipeline():
    cfg = P.config()
    con = fresh_con()
    fx = facts.load()
    assert facts.check(fx) == [], facts.check(fx)
    pipeline.run(con, cfg, fixture=sample_jobs(), log=lambda *_: None)
    st = {r["title"]: (r["status"], r["filter_reason"]) for r in con.execute("SELECT title,status,filter_reason FROM jobs")}
    assert st["Marketing Intern"] == ("filtered", "excluded title word"), st
    assert st["International Partnerships Manager"][1] != "excluded title word", st   # 'intern' is a whole word only
    assert st["Community Lead"] == ("filtered", "location"), st                      # 'eu' must not match 'Seoul'
    assert st["AI Solutions Designer"] == ("filtered", "too old"), st
    assert st["Senior Product Designer"][0] == "scored", st
    pipeline.run(con, cfg, fixture=sample_jobs(), log=lambda *_: None)
    r = con.execute("SELECT * FROM runs ORDER BY id DESC").fetchone()
    assert r["after_rules"] == 0 and r["scored"] == 0, dict(r)                       # nothing new, nothing rescored
    j = con.execute("SELECT id, lane FROM jobs WHERE title='Senior Product Designer'").fetchone()
    w0 = con.execute("SELECT weight FROM lanes WHERE id=?", (j["lane"],)).fetchone()[0]
    pipeline.feedback(con, j["id"], "save")
    assert con.execute("SELECT weight FROM lanes WHERE id=?", (j["lane"],)).fetchone()[0] == w0 + 0.25
    packet.build(con, cfg, j["id"], log=lambda *_: None)                              # fixture job has no URL: no network
    p = con.execute("SELECT * FROM packets WHERE job_id=?", (j["id"],)).fetchone()
    assert p["status"] == "draft" and Path(p["resume_path"]).exists() and Path(p["letter_path"]).exists()
    assert str(P.documents) in p["resume_path"]                                       # documents land in the profile
    ids = facts.select(fx, "product", ["acme-ds", "made-up-id"])
    assert "made-up-id" not in ids and "role-acme" in ids
    t = sources.normalize_hirebase({"job_title": "X", "company_name": "Y", "location_type": "Remote", "application_link": "u",
                                    "locations": [{"country": "Germany"}], "salary_range": {"min": 1, "max": 2, "currency": "EUR"}})
    assert (t["title"], t["company"], t["remote"], t["url"], t["ext"]["countries"]) == ("X", "Y", True, "u", ["Germany"]), t
    for v in (app.v_radar, app.v_saved, app.v_rush, app.v_questions, app.v_lanes, app.v_report):
        assert "<main>" in v(con, {})
    for per in ("day", "week", "month", "all", "bogus"):                           # Report funnel by period
        assert "Funnel" in app.v_report(con, {"p": [per]})
    noon = app.dt.datetime(2026, 11, 29, 12, 30)
    assert app.period_start("day", noon) == app.dt.datetime(2026, 11, 29).timestamp()
    assert app.period_start("week", noon) == app.dt.datetime(2026, 11, 22, 12, 30).timestamp() and app.period_start("all", noon) == 0
    con.execute("UPDATE jobs SET first_seen=? WHERE id=?", (noon.timestamp() - 40 * 86400, j["id"]))
    assert "<td class=n>0</td><td class='n m'></td></tr>" in app.v_report(con, {"p": ["month"]}).split("id=funnel")[1].split("</table>")[0]   # old job out of 30 days
    assert app.v_job(con, j["id"]) and "tester" in app.v_radar(con, {})
    fp = packet.FormParser()
    fp.feed('<label for=a>Why us? *</label><input id=a name=q1><label>Salary</label><input name=s>')
    assert [f["label"] for f in fp.fields] == ["Why us?", "Salary"] and fp.fields[0]["required"]
    print("pipeline checks passed")


def test_treg():
    """Treg/Hirebase path with the network mocked: query shape, cap, state, mapping, remote rule."""
    cfg = P.config()
    cfg["treg"]["enabled"] = True
    fresh_con()
    lanes = [{"id": "a", "name": "A", "description": "d", "phrases": ["x"], "weight": 9},
             {"id": "c", "name": "C", "description": "d", "phrases": ["z"], "weight": 6},
             {"id": "b", "name": "B", "description": "d", "phrases": ["y"], "weight": 2}]
    qs = list(pipeline.treg_queries(cfg, lanes, "summary", None))
    assert [(q[0], q[3]) for q in qs] == [("main/remote", 10), ("main/on-site", 10), ("extra/remote", 5), ("extra/on-site", 5)], qs
    assert "A (x):" in qs[0][2]["vector"]["query"] and "C (z):" not in qs[0][2]["vector"]["query"] and "C (z):" in qs[2][2]["vector"]["query"]
    assert "-engineer" in qs[0][2]["lexical"]["job_titles"]
    assert qs[0][2]["lexical"]["days_ago"] == 14 and qs[0][2]["lexical"]["location_types"] == ["Remote"]
    assert qs[0][2]["lexical"]["geo_locations"] == [{"city": "Europe"}]
    assert {"city": "Bucharest", "country": "Romania"} in qs[1][2]["lexical"]["geo_locations"]
    assert "ingested_after" in list(pipeline.treg_queries(cfg, lanes, "s", "2026-11-26T08:00:00+00:00"))[0][2]["lexical"]
    example = json.load(open(FIX / "hirebase_match_example.json"))
    calls = []

    def fake_call(tool, body):
        calls.append(tool)
        return example, 0.0015 * len(example["jobs"])

    real, sources.treg_call = sources.treg_call, fake_call
    os.environ["TREG_TOKEN"] = "test-token"                                     # the call itself is mocked
    try:
        errors = []
        found, cost = pipeline.gather(cfg, lanes, errors, summary="s", log=lambda *_: None)
        assert calls == ["hirebase.jobs.match"] * 4 and len(found) == 4 * len(example["jobs"]) and not errors, errors
        assert P.treg_state.exists()
        j = found[0]
        assert j["title"] and j["company"] and j["url"] and "<" not in j["description"][:200], j
        lanes_low = [{**l, "weight": 3} for l in lanes]                               # no lane searchable: state untouched
        P.treg_state.unlink()
        calls.clear()
        errs = []
        pipeline.gather(cfg, lanes_low, errs, summary="s", log=lambda *_: None)
        assert calls == [] and not P.treg_state.exists() and any("no lane" in e for e in errs), errs
        cfg["treg"]["max_cost_per_run"] = 0.0                                          # cap: nothing called, state untouched
        calls.clear()
        pipeline.gather(cfg, lanes, errors, summary="s", log=lambda *_: None)
        assert calls == [] and any("cap" in e for e in errors) and not P.treg_state.exists()
    finally:
        sources.treg_call = real
        os.environ.pop("TREG_TOKEN", None)
    remote_us = {"title": "Senior Product Designer", "company": "x", "location": "Remote", "remote": True, "ext": {"countries": ["United States"]}}
    remote_eu = {**remote_us, "ext": {"countries": ["United States", "Germany"]}}
    assert pipeline.rule_check(cfg, remote_us) == "location" and pipeline.rule_check(cfg, remote_eu) is None
    uk_text = {"title": "Product Designer", "company": "x", "location": "United Kingdom (Remote)", "remote": True}
    eu_text = {**uk_text, "location": "Remote, Europe or United Kingdom"}
    assert pipeline.rule_check(cfg, uk_text) == "location" and pipeline.rule_check(cfg, eu_text) is None
    print("treg checks passed")


def test_flood():
    cfg = P.config()
    con = fresh_con()
    jobs = [{"source": "t", "company": "Agency X", "title": f"Product Designer, {c}", "location": "Remote, Europe",
             "remote": True, "url": f"u{c}", "description": "d", "posted": None, "salary": None}
            for c in ["Spain", "Italy", "Malta", "Greece", "Cyprus"]]
    p = HOME / "flood.json"
    p.write_text(json.dumps(jobs))
    pipeline.run(con, cfg, fixture=str(p), log=lambda *_: None)
    n = con.execute("SELECT COUNT(*) FROM jobs WHERE filter_reason='company flood'").fetchone()[0]
    assert n == 2, n
    print("flood check passed")


def test_letter_edit():
    con = fresh_con()
    con.execute("INSERT INTO jobs(id,company,title,status) VALUES('j1','Acme','Product Designer','saved')")
    con.execute("INSERT INTO packets(job_id,cover_letter,status,created,live_note) VALUES('j1',?, 'draft', 1795670000, 'open')",
                (json.dumps([{"text": "Keep me.", "fact_ids": ["acme-ds"]}, {"text": "Change me.", "fact_ids": ["edu-ba"]}]),))
    con.commit()
    path = packet.update_letter(con, "j1", "Keep me.\n\nChanged by the candidate.")
    cl = json.loads(con.execute("SELECT cover_letter FROM packets").fetchone()[0])
    assert cl[0] == {"text": "Keep me.", "fact_ids": ["acme-ds"], "pdf": True, "kept": True} and cl[1]["edited"] and Path(path).exists(), cl
    page = app.v_job(con, "j1")
    assert "Save and update the PDF" in page and "your own words" in page
    card = app.card(con.execute("SELECT * FROM jobs").fetchone(), {})
    assert "don&#x27;t like the project" in card or "don't like the project" in card
    print("letter edit check passed")


def test_tomlw():
    import tomllib
    doc = {"title": "x é \"q\"\nline", "person": {"name": "A", "links": ["a"]}, "variants": {"full": {"label": "F", "tags": ["*"]}},
           "treg": {"on": True, "places": [{"city": "Oslo"}], "n": 10, "c": 0.0015}, "fact": [{"id": "f1", "tags": ["core"]}]}
    assert tomllib.loads(tomlw.dumps(doc, table_arrays=("fact",))) == doc
    print("toml writer check passed")


def test_init():
    import datetime as d
    """radar init end to end with the Claude calls stubbed: files written, check applied, answers used."""
    from radar import onboard
    cv = HOME / "cv.txt"
    cv.write_text("Designer, Org A, 2020-present. Did a thing.")
    answers = HOME / "answers.toml"
    answers.write_text('based_in = "Lisbon, Portugal"\nremote = "EU"\nrelocate_to = ["Copenhagen, Denmark", "Sweden"]\n'
                       'work_rights = "EU; UK"\nlanguages = "Portuguese (native), English (C1)"\nseniority = "junior, mid"\n'
                       'avoid = "Bad Co; Other Co"\ninterests = ""\n')
    keep = profile.active()
    os.environ["ANTHROPIC_API_KEY"] = "shell-key-of-someone-else"
    try:
        assert onboard.init("newbie", str(cv), [], str(answers)) == 0
        n = profile.Profile("newbie")
        assert "someone-else" not in n.env_path.read_text()                     # shell keys are not copied without consent
        assert oct(n.env_path.stat().st_mode)[-3:] == "600" and oct(n.root.stat().st_mode)[-3:] == "700"
        fx = facts.load(n.facts_path)
        ids = [f["id"] for f in fx["fact"]]
        assert "a-2" not in ids and "a-1" in ids and "lang" in ids, ids         # the check removed the unsupported line
        assert fx["person"]["location"] == "Lisbon, Portugal" and "Copenhagen" in fx["person"]["work_preference"]
        assert fx["variants"]["main"]["tags"] == ["core", "main"] and fx["variants"]["full"]["tags"] == ["*"]
        assert facts.check(fx) == []
        cfg = n.config()
        r, t = cfg["rules"], cfg["treg"]
        assert {"lisbon", "portugal", "copenhagen", "denmark", "sweden"} <= set(r["allow_locations"])
        assert r["avoid_companies"] == ["Bad Co", "Other Co"] and t["remote_geo"] == [{"city": "Europe"}]
        assert "United Kingdom" not in r["remote_blocked_if_only"] and "India" in r["remote_blocked_if_only"]  # UK rights kept
        assert "junior" not in r["exclude_title_words"] and "intern" in r["exclude_title_words"]           # juniors may see junior jobs
        assert t["experience_levels"] == ["Junior / Associate", "Mid-Level"]
        assert {"country": "Sweden"} in t["onsite_places"] and {"city": "Copenhagen", "country": "Denmark"} in t["onsite_places"]
        assert cfg["lanes"][0]["weight"] >= cfg["treg"]["main_lane_weight"]     # the strongest lane reaches the search
        assert cfg["server"]["port"] != 8799 and (n.sources / "cv.txt").exists()
        assert "TO CONFIRM" in n.facts_path.read_text()                          # the two-line conflict became one comment line
        assert (n.data / "onboard-draft.json").exists()
        try:
            onboard.init("newbie", str(cv), [], str(answers))
            raise AssertionError("init must not overwrite a profile")
        except SystemExit:
            pass
        bad = HOME / "cv.docx"
        bad.write_bytes(b"PK\x03\x04")
        for args in ((str(bad), answers), (str(cv), None)):                    # wrong file type; no answers off a terminal
            try:
                onboard.init("other", args[0], [], args[1] and str(args[1]))
                raise AssertionError("init must refuse " + repr(args))
            except SystemExit:
                pass
        assert not profile.Profile("other").exists()
        shutil.rmtree(n.root)
        cfg2 = onboard.config_from_answers(
            {"based_in": "Austin, USA", "remote": "my-country", "relocate_to": "", "work_rights": "US", "seniority": "senior",
             "avoid": ""}, {"lanes": [], "title_filter": [], "exclude_title_words": []}, 8800,
            P.config())
        job = {"title": "Product Designer", "company": "x", "remote": True}
        assert pipeline.rule_check(cfg2, {**job, "location": "Remote (US only)"}) is None                   # a US person keeps US-only jobs
        assert pipeline.rule_check(cfg2, {**job, "location": "Remote, India"}) == "location"                # remote only in their country
        # re-check follow-ups: associate keeps junior titles; any "city, country" works for my-country
        base = {"based_in": "Nairobi, Kenya", "remote": "my-country", "relocate_to": "", "work_rights": "Kenya",
                "seniority": "associate, mid", "avoid": ""}
        cfg3 = onboard.config_from_answers(base, {"lanes": [], "title_filter": [], "exclude_title_words": []}, 8801, P.config())
        assert pipeline.rule_check(cfg3, {**job, "title": "Junior Product Designer", "location": "Remote, Kenya"}) is None
        assert onboard._one_line("a\x7fb\x01c\nd") == "abc d"
        (HOME / "Copy of x").mkdir()
        (HOME / "Copy of x" / "facts.toml").write_text("")
        assert "Copy of x" not in profile.names()                                  # odd folders never break listing
        fx = facts.load(P.facts_path)
        fx["fact"].append({"id": "projects", "kind": "role", "title": "Projects", "org": "", "start": "", "end": "", "source": "t"})
        assert facts.bad_dates(fx) == [] and "Projects" in facts._role_line(fx["fact"][-1])
        fx["fact"].append({"id": "blog", "kind": "role", "title": "Personal blog", "org": "", "start": "2010", "end": "present",
                           "family": "section", "source": "t"})
        assert "8 years of work" in facts.experience_totals(fx, today=d.date(2026, 11, 26))           # sections are not work
        no_remote = onboard.config_from_answers(
            {"based_in": "London, UK", "remote": "no", "relocate_to": "US", "work_rights": "UK; US", "seniority": "mid",
             "avoid": ""}, {"lanes": [], "title_filter": [], "exclude_title_words": []}, 8802, P.config())
        assert pipeline.rule_check(no_remote, {**job, "remote": False, "location": "Manchester, UK"}) is None
        assert pipeline.rule_check(no_remote, {**job, "location": "Remote, United Kingdom"}) == "location"
    finally:
        os.environ.pop("ANTHROPIC_API_KEY", None)
        profile.activate(keep)
    print("init check passed")




def test_setup_page():
    """The setup page end to end with Claude stubbed: form -> build (fail, retry) -> review -> confirm -> radar."""
    import base64
    import time as _t
    from radar import onboard, setup
    keep_home, keep = os.environ["RADAR_HOME"], profile.active()
    fresh = Path(tempfile.mkdtemp())
    os.environ["RADAR_HOME"] = str(fresh)
    profile._active = None

    def wait():
        for _ in range(200):
            if not setup.JOB["running"]:
                return
            _t.sleep(0.05)

    try:
        form = app.bare("Set up", setup.form_page())
        for q in ("first_name", "based_in", "remote", "relocate_to", "work_rights", "languages", "seniority", "interests", "avoid", "anthropic", "treg", "cv", "linkedin"):
            assert f"name={q}" in form, q
        bad = setup.start({"first_name": "", "answers": {}, "files": []})
        assert bad[0] == 400 and {"first_name", "cv", "based_in", "remote", "work_rights", "seniority"} <= set(bad[1]["errors"]), bad
        assert not setup.JOB["running"]                                                # a refused form frees the slot
        wrong = setup.start({"first_name": "x", "answers": {}, "files": [{"field": "linkedin", "name": "notes.docx", "data": ""}]})
        assert "notes.docx" in wrong[1]["errors"]["linkedin"]                           # errors name the person's own file, under its field
        cv = base64.b64encode(b"Designer, Org A, 2020-present. Did a thing.").decode()
        body = {"first_name": "Ána Maria", "shared_computer": True, "files": [{"field": "cv", "name": "cv.txt", "size": 40, "data": cv}],
                "keys": {}, "answers": {"based_in": "Lisbon, Portugal", "remote": "europe", "relocate_to": "", "work_rights": "EU",
                                        "languages": "Portuguese (native)", "seniority": "mid, senior", "interests": "", "avoid": ""}}
        setup.TOKEN = "setup-key"
        real_build, calls = onboard.build, []

        def flaky(*a, **k):                                                           # the first build fails half way
            calls.append(1)
            if len(calls) == 1:
                real_build(*a, **k)
                profile.Profile(a[0]).facts_path.unlink()
                raise RuntimeError("no credit")
            return real_build(*a, **k)

        onboard.build = flaky
        try:
            assert setup.start(body)[0] == 200
            assert setup.start(body)[0] == 409                                         # a second click while it runs
            wait()
            assert setup.JOB["error"] and setup.status()["can_retry"], setup.status()
            assert setup.retry()[0] == 200
            wait()
        finally:
            onboard.build = real_build
        assert setup.JOB["done"] and not setup.JOB["error"], setup.status()
        assert sorted(x.name for x in fresh.iterdir() if x.is_dir()) == ["ana-maria"]   # the retry reused the same folder
        assert any("reusing the saved draft" in l for l in setup.JOB["lines"])           # and the paid step
        p = setup.reviewing()
        assert p and p.name == "ana-maria" and p.config()["server"].get("require_key", True) is True
        assert (p.data / "serve_token").read_text() == "setup-key"                       # shared computer: the setup key carries over
        page_html = setup.review_page(p)
        assert "a-1" not in page_html.split("<script>")[0].replace("value='a-1'", "") and "Did a thing." in page_html
        assert "Changed or removed by the check" in page_html and "Claimed too much." in page_html   # ids shown as their words
        assert setup.start(body)[0] == 409                                              # one profile per install
        ctx = {"con": None, "cfg": {}, "token": None, "port": 8799, "srv": None}
        code, out = app.confirm_setup(ctx, {"remove": ["role-a"], "daily": "", "background": False})
        assert code == 200 and out["removed"] == 2 and ctx["con"] is not None and ctx["token"] == "setup-key", out
        assert setup.reviewing() is None and "role-a" not in facts.load(p.facts_path)["by_id"]
        assert "<main>" in app.v_radar(ctx["con"], {})
        ctx["con"].execute("INSERT INTO runs(started) VALUES(?)", (_t.time(),))
        ctx["con"].commit()
        assert "A search is running" in app.v_radar(ctx["con"], {})                 # a first search in progress shows
        # start over: a second install's pending review can be discarded
        shutil.rmtree(p.root)
        profile._active = None
        setup.JOB.update(done=False, error=None, retry=None)
        body["shared_computer"] = False
        assert setup.start(body)[0] == 200
        wait()
        q = setup.reviewing()
        assert q and q.config()["server"]["require_key"] is False
        import subprocess as sp
        started, real_popen = [], sp.Popen
        sp.Popen = lambda args, **kw: started.append(args)
        os.environ["TREG_TOKEN"] = "x"
        (q.root / ".env").write_text("TREG_TOKEN=x\n")
        try:
            setup.PREVIEW = True                                                       # a preview never searches or schedules
            assert "Preview" in app.bare("x", "") and "id=daily" not in setup.review_page(q)
            setup.PREVIEW = False
            assert "id=daily" in setup.review_page(q) or sys.platform != "darwin"
        finally:
            sp.Popen = real_popen
            os.environ.pop("TREG_TOKEN", None)
        assert setup.discard()[0] == 200 and not q.root.exists() and setup.reviewing() is None
    finally:
        setup.TOKEN = None
        os.environ["RADAR_HOME"] = keep_home
        profile.activate(keep)
    print("setup page check passed")




def test_settings():
    """The Settings tab on a profile: edits keep comments, preferences keep lanes, keys masked, start-over."""
    from radar import settings, setup
    import tomllib as _tl
    keep_home, keep = os.environ["RADAR_HOME"], profile.active()
    fresh = Path(tempfile.mkdtemp())
    os.environ["RADAR_HOME"] = str(fresh)
    shutil.copytree(FIX / "tester", fresh / "tester")
    p = profile.activate(profile.Profile("tester"))
    cfgp = p.config_path
    cfgp.write_text("# my notes\n[rules]\nallow_locations = [\n  \"remote\",   # keep me\n  \"bucharest\",\n]\nfit_threshold = 6  # bar\n\n"
                    + cfgp.read_text().split("[rules]", 1)[1].split("\n", 1)[1].replace("allow_locations = ", "old_allow = ", 1))
    try:
        settings.set_value(cfgp, "rules", "fit_threshold", 5)
        settings.set_value(cfgp, "rules", "allow_locations", ["remote", "lisbon"])
        txt = cfgp.read_text()
        assert "# my notes" in txt and "fit_threshold = 5" in txt and '"lisbon"' in txt and "keep me" not in txt
        assert _tl.loads(txt)["rules"]["allow_locations"] == ["remote", "lisbon"]
        settings.set_value(cfgp, "brand_new", "x", 1)
        assert p.config()["brand_new"]["x"] == 1
        ans = settings.load_answers(p)
        assert ans["based_in"] == "Bucharest, Romania" and ans["remote"] == "europe" and "Denmark" in ans["relocate_to"]
        lanes_before = p.config()["lanes"]
        code, out = settings.save_preferences(p, {**ans, "based_in": "Porto, Portugal", "relocate_to": "Oslo, Norway", "avoid": "Bad Co"})
        assert code == 200, out
        cfg = p.config()
        assert "porto" in cfg["rules"]["allow_locations"] and cfg["rules"]["avoid_companies"] == ["Bad Co"]
        assert cfg["lanes"] == lanes_before and "-engineer" in cfg["treg"]["title_filter"]          # lanes and filter untouched
        assert facts.load(p.facts_path)["person"]["location"] == "Porto, Portugal"
        assert settings.load_answers(p)["based_in"] == "Porto, Portugal"                            # saved answers are read back
        # a hand-made config saved without changes stays byte for byte; a header with a comment is found
        cfgp.write_text("[rules]   # hard rules\nallow_locations = [\n  \"remote\",   # keep me\n  \"bucurești\",\n]\nfit_threshold = 6.5  # bar\n"
                        "avoid_companies = []\n\n[treg]\nonsite_places = [{ city = \"Bucharest\", country = \"Romania\" }, { country = \"Denmark\" }]\n"
                        "remote_geo = [{ city = \"Europe\" }]\nexperience_levels = [\"Senior\"]\ntitle_filter = [\"designer\"]\n\n[server]\nport = 8799\n\n"
                        + "[[lanes]]" + cfgp.read_text().split("[[lanes]]", 1)[1])
        (p.data / "answers.json").unlink(missing_ok=True)
        before = cfgp.read_text()
        assert settings.save_preferences(p, settings.load_answers(p))[1].get("note") == "Nothing changed."
        assert cfgp.read_text() == before
        code, out = settings.save_preferences(p, {**settings.load_answers(p), "avoid": "Bad Co; Other"})
        after = cfgp.read_text()
        assert code == 200 and "keep me" in after and "bucurești" in after and "6.5  # bar" in after, after   # only avoid changed
        assert p.config()["rules"]["avoid_companies"] == ["Bad Co", "Other"]
        bad = settings.save_preferences(p, {**ans, "remote": "maybe"})
        assert bad[0] == 400 and "remote" in bad[1]["errors"]
        p.env_path.write_text("# mine\nANTHROPIC_BASE_URL=https://proxy.example\nTREG_TOKEN=old\n")
        assert settings.save_keys(p, {})[0] == 400                                                  # nothing pasted: nothing written
        assert settings.save_keys(p, {"ANTHROPIC_API_KEY": "sk-test-1234"})[0] == 200
        envtxt = p.env_path.read_text()
        assert "# mine" in envtxt and "ANTHROPIC_BASE_URL=https://proxy.example" in envtxt and "TREG_TOKEN=old" in envtxt
        assert "ends …1234" in settings.keys_section(p) and "sk-test-1234" not in settings.keys_section(p)
        real = settings.sys.platform
        settings.sys.platform = "linux"                                                              # never touch launchd in tests
        try:
            assert settings.save_search(p, {"treg": "off", "per_query_limit": 99, "fit_threshold": 2})[0] == 400   # out of range: refused
            assert settings.save_search(p, {"treg": "off", "per_query_limit": 30, "fit_threshold": 6.5})[0] == 200
        finally:
            settings.sys.platform = real
        cfg = p.config()
        assert cfg["treg"]["enabled"] is False and cfg["treg"]["per_query_limit"] == 30 and cfg["rules"]["fit_threshold"] == 6.5
        assert "6.5  # bar" in cfgp.read_text()                                                     # unchanged value not rewritten
        settings.save_computer(p, True)
        assert p.config()["server"]["require_key"] is True
        con = db.connect()
        db.seed_lanes(con, p.config()["lanes"])
        ctx = {"con": con, "cfg": p.config(), "token": None, "port": 8799, "srv": None}
        body = settings.page_body(ctx, {})
        for part in ("id=documents", "id=facts", "id=where", "id=keys", "id=search", "id=computer", "Remove ticked lines"):
            assert part in body, part
        assert setup.remove_facts(p, ["role-acme"]) == 2
        p.facts_path.write_text(p.facts_path.read_text() + "\n# résumé variants\n[variants.extra]\nlabel = \"X\"\ntags = [\"*\"]\n")
        last = [f["id"] for f in facts.load(p.facts_path)["fact"]][-1]
        assert setup.remove_facts(p, [last]) == 1
        assert "extra" in facts.load(p.facts_path)["variants"] and "# résumé variants" in p.facts_path.read_text()
        assert settings.remove_facts(p.facts_path, {"no-such-id"}) == (0, ["no-such-id"])
        # a rebuild that fails keeps the documents and facts as they were
        p.sources.mkdir(exist_ok=True)
        (p.sources / "cv.txt").write_text("old cv")
        facts_before = p.facts_path.read_text()
        from radar import onboard as ob
        real_s = ob.llm.structured
        os.environ.pop("RADAR_FAKE_LLM")
        os.environ["ANTHROPIC_API_KEY"] = "x"
        ob.llm.structured = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no credit"))
        try:
            new_cv = HOME / "new.txt"
            new_cv.write_text("new cv")
            try:
                ob.build("tester", [new_cv], settings.load_answers(p) | {"use_shell_keys": False}, {}, log=lambda *_: None, keep_config=True)
                raise AssertionError("expected the stubbed failure")
            except RuntimeError:
                pass
        finally:
            ob.llm.structured = real_s
            os.environ["RADAR_FAKE_LLM"] = "1"
            os.environ.pop("ANTHROPIC_API_KEY", None)
        assert (p.sources / "cv.txt").read_text() == "old cv" and p.facts_path.read_text() == facts_before
        settings.sys.platform = "linux"
        try:
            assert settings.delete_profile(p)[0] == 200 and not p.root.exists()
        finally:
            settings.sys.platform = real
        html_new = app.page("Radar", app.start_here(), "/", False)
        assert "Open Settings" in html_new and "runNow(this)\">Run search now" not in html_new and ">Settings<" in html_new
    finally:
        os.environ["RADAR_HOME"] = keep_home
        profile.activate(keep)
    print("settings check passed")




def test_settings_lists():
    """Settings list edits add and remove only what the change implies; hand edits survive."""
    from radar import settings
    keep_home, keep = os.environ["RADAR_HOME"], profile.active()
    fresh = Path(tempfile.mkdtemp())
    os.environ["RADAR_HOME"] = str(fresh)
    shutil.copytree(FIX / "tester", fresh / "tester")
    p = profile.activate(profile.Profile("tester"))
    try:
        cfg = p.config()
        settings.edit(p.config_path, [("rules", "remote_blocked_if_only", ["India"]),                 # hand-pruned
                                      ("rules", "exclude_title_words", ["intern", "print"]),         # hand-made
                                      ("treg", "remote", False)])                                    # hand-set
        ans = settings.load_answers(p)
        reordered = ", ".join(reversed([x.strip() for x in ans["seniority"].split(",")]))
        assert settings.save_preferences(p, {**ans, "seniority": reordered})[1].get("note") == "Nothing changed."   # order only
        code, out = settings.save_preferences(p, {**ans, "relocate_to": ans["relocate_to"] + "; Oslo, Norway"})
        cfg = p.config()
        assert code == 200 and cfg["rules"]["remote_blocked_if_only"] == ["India"], cfg["rules"]["remote_blocked_if_only"]
        assert "oslo" in cfg["rules"]["allow_locations"] and cfg["treg"]["remote"] is False      # scalar not moved by this change
        code, out = settings.save_preferences(p, {**settings.load_answers(p), "seniority": "mid, senior"})
        assert code == 200 and p.config()["rules"]["exclude_title_words"] == ["intern", "print"]  # removed defaults stay removed
        settings.edit(p.config_path, [("rules", "fit_threshold", 0.5)])
        real = settings.sys.platform
        settings.sys.platform = "linux"
        try:
            assert settings.save_search(p, {"treg": "off", "per_query_limit": 10, "fit_threshold": 0.5})[0] == 200   # untouched value kept
        finally:
            settings.sys.platform = real
        p.facts_path.write_text(p.facts_path.read_text() + '\n[[fact]]\nid = "lang-2"\nkind = "language"\ntext = "German"\nsource = "t"\ntags = ["core"]\n')
        before = (p.config_path.read_text(), p.facts_path.read_text())
        code, out = settings.save_preferences(p, {**settings.load_answers(p), "based_in": "Porto, Portugal", "languages": "Only English"})
        assert code == 400 and (p.config_path.read_text(), p.facts_path.read_text()) == before          # refused before any write
    finally:
        os.environ["RADAR_HOME"] = keep_home
        profile.activate(keep)
    print("settings list check passed")




def test_settings_gaps():
    """A hand-made profile missing answers: filling one in adds only what it names."""
    from radar import settings
    keep_home, keep = os.environ["RADAR_HOME"], profile.active()
    fresh = Path(tempfile.mkdtemp())
    os.environ["RADAR_HOME"] = str(fresh)
    shutil.copytree(FIX / "tester", fresh / "tester")
    p = profile.activate(profile.Profile("tester"))
    try:
        p.facts_path.write_text(p.facts_path.read_text().replace('work_rights = "EU"\n', ""))
        settings.edit(p.config_path, [("rules", "remote_blocked_if_only", ["India"]), ("treg", "remote", False),
                                      ("treg", "experience_levels", ["Manager"]), ("rules", "exclude_title_words", ["intern", "print"])])
        ans = settings.load_answers(p)
        assert ans["work_rights"] == "" and ans["seniority"] == ""
        code, out = settings.save_preferences(p, {**ans, "work_rights": "EU", "seniority": "senior"})
        cfg = p.config()
        assert code == 200, out
        assert cfg["rules"]["remote_blocked_if_only"] == ["India"] and cfg["treg"]["remote"] is False      # nothing pruned comes back
        assert cfg["treg"]["experience_levels"] == ["Manager", "Senior"] and cfg["rules"]["exclude_title_words"] == ["intern", "print"]
        assert facts.load(p.facts_path)["person"]["work_rights"] == "EU"
        lang_before = [f for f in facts.load(p.facts_path)["fact"] if f["kind"] == "language"]
        assert settings.save_preferences(p, {**settings.load_answers(p), "languages": ""})[1].get("note") == "Nothing changed."
        assert [f for f in facts.load(p.facts_path)["fact"] if f["kind"] == "language"] == lang_before
        assert json.loads((p.data / "answers.json").read_text())["languages"] == ""                       # read back, not answered
    finally:
        os.environ["RADAR_HOME"] = keep_home
        profile.activate(keep)
    print("settings gap check passed")




def test_fact_gate():
    """Lines to confirm, without a source or with a placeholder never reach a résumé, letter or the scorer."""
    import tomllib
    from radar import onboard, settings
    fx = {"fact": [{"id": "r1", "kind": "role", "title": "Designer", "source": "CV", "hold": True},
                   {"id": "b1", "kind": "bullet", "parent": "r1", "text": "Did a thing", "source": "CV"},
                   {"id": "s1", "kind": "skill", "text": "Figma [TODO: check]", "source": "CV"},
                   {"id": "s2", "kind": "skill", "text": "Sketch", "source": ""},
                   {"id": "s3", "kind": "skill", "text": "Research", "source": "CV p.1"}]}
    g = facts.gated(fx)
    assert [f["id"] for f in g["fact"]] == ["s3"] and dict(g["held"])["b1"] == "the line above it is held", g["held"]
    fs = [{"id": "role-a", "kind": "role"}, {"id": "role-ab", "kind": "role"}]
    assert onboard.mark_held(fs, ["NOT CHECKED: role-a (no verdict)"]) == 1 and fs[0].get("hold") and not fs[1].get("hold")
    fs = [{"id": "role-acme", "kind": "role"}, {"id": "design", "kind": "skill"}, {"id": "linkedin", "kind": "skill"}]
    assert onboard.mark_held(fs, ["[role-acme] CV says Mar 2021, LinkedIn says Jan 2021",
                                  "[] the design lead title differs", "links taken from the CV (check): linkedin.com/in/x"]) == 1
    assert fs[0].get("hold") and not fs[1].get("hold") and not fs[2].get("hold")
    d = Path(tempfile.mkdtemp()) / "facts.toml"
    d.write_text('[person]\nname = "A"\n\n[[fact]]\nid = "x"\nkind = "skill"\ntext = "T"\nhold = true\nsource = "CV"\n\n'
                 '[[fact]]\nid = "y"\nkind = "skill"\ntext = "U"\nsource = "CV"\n')
    assert settings.confirm_facts(d, {"x", "zz"}) == (1, ["zz"])
    t = tomllib.loads(d.read_text())
    assert "hold" not in t["fact"][0] and t["fact"][1]["text"] == "U"
    print("fact gate check passed")


def test_apply_tracker():
    """Applied sets follow-up and stage; restore undoes a dismissal; the avoid list ignores legal endings;
    standing answers reach the packet; an answer can become a fact; old cards and gone board jobs leave."""
    import time as _t
    from radar import settings
    keep_home, keep = os.environ["RADAR_HOME"], profile.active()
    fresh = Path(tempfile.mkdtemp())
    os.environ["RADAR_HOME"] = str(fresh)
    shutil.copytree(FIX / "tester", fresh / "tester")
    p = profile.activate(profile.Profile("tester"))
    try:
        con = db.connect()
        now = _t.time()
        for i, (st, co, src) in enumerate([("saved", "Acme GmbH", ""), ("scored", "ACME", ""), ("scored", "Gone", "greenhouse:gone"),
                                           ("scored", "Old", ""), ("dismissed", "Delta", "")]):
            con.execute("INSERT INTO jobs(id,company,title,status,fit,rank,source,first_seen,lane) VALUES(?,?,?,?,?,?,?,?,?)",
                        (f"j{i}", co, f"T{i}", st, 7, 7, src, now - (40 * 86400 if co == "Old" else 0), "x"))
        con.execute("INSERT INTO feedback(job_id,action,reason,lane,delta,at) VALUES('j4','dismiss','wrong kind of work','x',-0.5,?)", (now,))
        con.commit()
        pipeline.feedback(con, "j0", "applied")
        r = con.execute("SELECT stage, follow_up_at, applied_at FROM jobs WHERE id='j0'").fetchone()
        assert r["stage"] == "applied" and 9 < (r["follow_up_at"] - r["applied_at"]) / 86400 < 11
        pipeline.track(con, "j0", "rejected", "no luck")
        assert con.execute("SELECT follow_up_at FROM jobs WHERE id='j0'").fetchone()[0] is None
        pipeline.feedback(con, "j4", "restore")
        assert con.execute("SELECT status FROM jobs WHERE id='j4'").fetchone()[0] == "scored"
        assert settings.avoid_company(p, con, "j0") == 1                      # 'ACME' leaves the radar with 'Acme GmbH'
        assert pipeline.rule_check({**p.config(), "rules": {**p.config()["rules"]}}, {"company": "acme ltd", "title": "Designer",
                                    "location": "Remote", "remote": True, "description": ""}) == "avoid-list company"
        cfg = p.config()
        cfg["watchlist"] = {"greenhouse": ["gone"]}
        pipeline.freshness(con, cfg, [], [], log=lambda *_: None)
        st = dict(con.execute("SELECT id, status FROM jobs").fetchall())
        assert st["j2"] == "closed" and st["j3"] == "filtered", st
        settings.save_standing(p, {"notice": "1 month"})
        assert packet.known_answers(con, "j0", p.config(), facts.load())["Notice period"] == "1 month"
        con.execute("INSERT INTO questions(id,job_id,field,question,answer,answered) VALUES(5,'j0','Team size led','?','Three designers',?)", (now,))
        con.commit()
        fid = settings.answer_to_fact(p, con, 5)
        f = facts.load()["by_id"][fid]
        assert f["kind"] == "answer" and "Three designers" in f["text"] and f["source"]
        assert "Three designers" not in facts.render_html(facts.load(), [fid])       # never printed on the résumé
    finally:
        os.environ["RADAR_HOME"] = keep_home
        profile.activate(keep)
    print("apply tracker check passed")


def test_review_fixes():
    """Second-round fixes: drafts never copied, edited letters kept on a rebuild, closed saved roles come back as saved,
    restore survives the old-card sweep, follow-up days bounded, undo applied, unsafe links dropped, lane named none."""
    import time as _t
    keep_home, keep = os.environ["RADAR_HOME"], profile.active()
    fresh = Path(tempfile.mkdtemp())
    os.environ["RADAR_HOME"] = str(fresh)
    shutil.copytree(FIX / "tester", fresh / "tester")
    p = profile.activate(profile.Profile("tester"))
    try:
        con = db.connect()
        now = _t.time()
        con.execute("INSERT INTO jobs(id,company,title,status,fit,rank,source,first_seen,lane,url) VALUES('a','Acme','T','saved',7,7,'',?,'x','javascript:alert(1)')", (now,))
        con.execute("INSERT INTO jobs(id,company,title,status,fit,rank,source,first_seen,lane) VALUES('b','B','T2','dismissed',7,7,'',?,'x')", (now - 60 * 86400,))
        con.commit()
        assert "javascript:" not in app.card(con.execute("SELECT * FROM jobs WHERE id='a'").fetchone(), {})
        packet.build(con, p.config(), "a", log=lambda *_: None)
        pk = con.execute("SELECT * FROM packets WHERE job_id='a'").fetchone()
        ans = json.loads(pk["answers"])
        assert all(not a["answer"] for a in ans if a["status"] == "gap")
        packet.update_letter(con, "a", "My own letter.")
        packet.build(con, p.config(), "a", log=lambda *_: None, pasted="Why us?")
        assert json.loads(con.execute("SELECT cover_letter FROM packets WHERE job_id='a'").fetchone()[0])[0]["text"] == "My own letter."
        con.execute("UPDATE jobs SET source='greenhouse:acme' WHERE id='a'")   # only now: the packet build stays offline
        cfg = p.config()
        cfg["watchlist"] = {"greenhouse": ["acme"]}
        pipeline.freshness(con, cfg, [], [], log=lambda *_: None, live_check=False)
        assert con.execute("SELECT status FROM jobs WHERE id='a'").fetchone()[0] == "closed"
        assert "Closed since you saved them" in app.v_saved(con, {})
        pipeline.feedback(con, "a", "restore")
        assert con.execute("SELECT status FROM jobs WHERE id='a'").fetchone()[0] == "saved"
        pipeline.feedback(con, "b", "restore")
        pipeline.freshness(con, p.config(), [], [], log=lambda *_: None, live_check=False)
        assert con.execute("SELECT status FROM jobs WHERE id='b'").fetchone()[0] == "scored"
        pipeline.feedback(con, "a", "applied")
        pipeline.track(con, "a", follow_up_days=9999999)
        app.v_saved(con, {})
        pipeline.feedback(con, "a", "unapply")
        r = con.execute("SELECT status, applied_at FROM jobs WHERE id='a'").fetchone()
        assert r["status"] == "saved" and r["applied_at"] is not None     # kept, so an Undo restores the application
        assert pipeline.save_lane(con, {"name": "None", "description": "d"}, new=True) == "lane-none"
        assert pipeline.safe_url("file:///etc/passwd") == "" and pipeline.safe_url("https://x.io/j") == "https://x.io/j"
    finally:
        os.environ["RADAR_HOME"] = keep_home
        profile.activate(keep)
    print("review fixes check passed")


def test_recheck_fixes():
    """Third round: tolerant to-confirm ids, gap answers with text, kept letters, restore twice, unapply twice, taste."""
    import time as _t
    from radar import onboard, setup
    fs = [{"id": "role-acme", "kind": "role"}, {"id": "b-acme-2", "kind": "bullet", "parent": "role-acme"}, {"id": "a-1", "kind": "skill"}]
    assert onboard.mark_held(fs, ['- ["role-acme"; b-acme-2] x', "[a-1] [zz] y"]) == 3
    assert setup._with_texts(["[] free text", "[role-acme] dates differ"], {"fact": [{"id": "role-acme", "kind": "role", "title": "Lead", "org": "Acme"}]}, []) \
        == ["free text", "“Lead, Acme”: dates differ"]
    keep_home, keep = os.environ["RADAR_HOME"], profile.active()
    fresh = Path(tempfile.mkdtemp())
    os.environ["RADAR_HOME"] = str(fresh)
    shutil.copytree(FIX / "tester", fresh / "tester")
    p = profile.activate(profile.Profile("tester"))
    try:
        con = db.connect()
        now = _t.time()
        con.execute("INSERT INTO jobs(id,company,title,status,fit,rank,source,first_seen,lane) VALUES('a','Acme','T','saved',7,7,'',?,'x')", (now,))
        con.execute("INSERT INTO lanes(id,name,description,phrases,weight) VALUES('x','X','d','[]',8)")
        con.commit()
        real = packet.llm.build_packet
        packet.llm.build_packet = lambda *a, **k: ({"variant": "full", "resume_fact_ids": [], "ai_policy": "", "aimed_at_ai": "", "red_flags": [],
            "cover_letter": [{"text": "One.\n\nStill one.", "fact_ids": ["acme-ds"]}, {"text": "Two.", "fact_ids": ["acme-ds"]}],
            "answers": [{"field": "Years", "answer": "12 years", "fact_ids": [], "status": "gap", "question_for_candidate": "?"}]}, 0.0)
        try:
            packet.build(con, p.config(), "a", log=lambda *_: None)
            pk = con.execute("SELECT * FROM packets WHERE job_id='a'").fetchone()
            assert json.loads(pk["answers"])[0]["answer"] == "" and json.loads(pk["answers"])[0]["draft"] == "12 years"
            assert json.loads(pk["cover_letter"])[0]["text"] == "One. Still one."
            packet.update_letter(con, "a", "Two.")                      # only removed a paragraph: still the person's letter
            packet.build(con, p.config(), "a", log=lambda *_: None)
            assert [c["text"] for c in json.loads(con.execute("SELECT cover_letter FROM packets").fetchone()[0])] == ["Two."]
        finally:
            packet.llm.build_packet = real
        assert pipeline.feedback(con, "a", "restore") == 0.0 and con.execute("SELECT status FROM jobs").fetchone()[0] == "saved"
        pipeline.feedback(con, "a", "applied")
        w = con.execute("SELECT weight FROM lanes").fetchone()[0]
        pipeline.feedback(con, "a", "unapply")
        assert pipeline.feedback(con, "a", "unapply") == 0.0
        assert abs(con.execute("SELECT weight FROM lanes").fetchone()[0] - (w - 0.5)) < 1e-9
        pipeline.feedback(con, "a", "dismiss", "wrong kind of work")
        pipeline.feedback(con, "a", "restore")
        pipeline.feedback(con, "a", "dismiss", "pay")
        assert "Not interested" not in pipeline.taste_text(con)
    finally:
        os.environ["RADAR_HOME"] = keep_home
        profile.activate(keep)
    print("recheck fixes check passed")


def test_write_profile():
    """The job-radar-profile skill's output becomes a profile with the same rules as radar init."""
    from radar import onboard
    keep_home, keep = os.environ["RADAR_HOME"], profile.active()
    fresh = Path(tempfile.mkdtemp())
    os.environ["RADAR_HOME"] = str(fresh)
    data = {"legend": "\"CV p.N\" = sources/cv.pdf; \"LinkedIn: …\" = sources/linkedin.txt",
            "draft": {"person": {"name": "Ana Test", "headline": "Designer", "email": "a@x.io", "phone": "", "links": [], "source": "CV p.1"},
                      "facts": [{"id": "role-a", "kind": "role", "title": "Designer", "org": "Acme", "start": "2021", "end": "present",
                                 "family": "design", "source": "CV p.1", "tags": ["core"]},
                                {"id": "b-a-1", "kind": "bullet", "parent": "role-a", "text": "Designed billing.", "source": "CV p.1", "tags": ["core"]},
                                {"id": "role-b", "kind": "role", "title": "Designer", "org": "Old", "start": "2018", "end": "2021",
                                 "family": "design", "source": "LinkedIn: Experience", "tags": ["core"]},
                                {"id": "gone", "kind": "skill", "text": "Invented skill", "source": "CV p.1", "tags": ["core"]}],
                      "variants": [{"id": "product", "label": "Product"}], "conflicts": ["[role-b] CV says 2018, LinkedIn says 2019"]},
            "check": {"verdicts": [{"id": "role-a", "verdict": "supported", "issue": ""}, {"id": "b-a-1", "verdict": "supported", "issue": ""},
                                   {"id": "role-b", "verdict": "supported", "issue": ""}, {"id": "gone", "verdict": "remove", "issue": "not in CV"}],
                      "person": [], "conflicts": []},
            "answers": {"based_in": "Lisbon, Portugal", "remote": "europe", "relocate_to": "", "work_rights": "EU",
                        "languages": "Portuguese (native)", "seniority": "mid, senior", "interests": "", "avoid": ""},
            "target": {"lanes": [{"id": "pd", "name": "Product design", "description": "d", "phrases": ["product designer"], "weight": 5}],
                       "title_filter": ["designer"], "exclude_title_words": []}}
    try:
        out = onboard.write_profile("ana", json.loads(json.dumps(data)), log=lambda *_: None)
        p = profile.Profile("ana")
        fx = facts.load(p.facts_path)
        assert out["waiting_for_ok"] == 1 and fx["by_id"]["role-b"].get("hold") and "gone" not in fx["by_id"]
        assert "sources/linkedin.txt" in p.facts_path.read_text() and p.config()["lanes"][0]["weight"] >= 7    # lifted to the main search
        assert oct(p.env_path.stat().st_mode)[-3:] == "600" and not p.read_env()
        try:
            onboard.write_profile("ana", json.loads(json.dumps(data)), log=lambda *_: None)
            raise AssertionError("an existing profile must not be overwritten without --update")
        except SystemExit:
            pass
        cfg_before = p.config_path.read_text()
        from radar import settings as st
        con = db.connect()
        con.execute("INSERT INTO questions(id,job_id,field,question,answer,answered) VALUES(3,'j','Team size','?','Five',1)")
        con.commit()
        st.answer_to_fact(p, con, 3)                                            # the person's own answer, kept as a fact
        upd = json.loads(json.dumps(data))
        upd["draft"]["facts"][3] = {"id": "skill-x", "kind": "skill", "text": "Figma", "source": "CV p.2", "tags": ["core"]}
        upd["check"]["verdicts"][3] = {"id": "skill-x", "verdict": "supported", "issue": ""}
        onboard.write_profile("ana", upd, update=True, log=lambda *_: None)
        after = facts.load(p.facts_path)
        assert "skill-x" in after["by_id"] and p.config_path.read_text() == cfg_before
        assert after["by_id"]["role-b"].get("hold") and "answer-3" in after["by_id"]          # still held; the answer carried over
        assert after["person"]["location"] == "Lisbon, Portugal"
        settle = json.loads(json.dumps(upd))
        settle["draft"]["conflicts"] = []
        settle["settled"] = ["role-b"]
        onboard.write_profile("ana", settle, update=True, log=lambda *_: None)
        assert not facts.load(p.facts_path)["by_id"]["role-b"].get("hold")                    # settled in the conversation
        for bad_in, word in ((dict(settle, draft={**settle["draft"], "conflicts": ["no brackets here"]}), "brackets"),
                             (dict(settle, draft={**settle["draft"], "conflicts": ["[nope] x"]}), "nope"),
                             (dict(settle, draft={**settle["draft"], "facts": [{**settle["draft"]["facts"][0], "id": "c++ skills"}]}), "c++"),
                             (dict(settle, draft={**settle["draft"], "facts": [{**settle["draft"]["facts"][0], "source": ""}]}), "no source")):
            try:
                onboard.write_profile("ana", json.loads(json.dumps(bad_in)), update=True, log=lambda *_: None)
                raise AssertionError(f"should refuse: {word}")
            except SystemExit as ex:
                assert word in str(ex), ex
        assert list(p.data.glob("facts.before-update-*.toml"))
        bad = json.loads(json.dumps(upd))
        bad["draft"]["facts"][1]["parent"] = "nope"
        onboard.write_profile("ana", bad, update=True, log=lambda *_: None)          # a bullet without its role is dropped, with a note
        assert "b-a-1" not in facts.load(p.facts_path)["by_id"] and "dropped b-a-1" in p.facts_path.read_text()
        bad["draft"]["facts"][1] = {"id": "x", "kind": "hobby", "text": "t", "source": "CV"}
        try:
            onboard.write_profile("ana", bad, update=True, log=lambda *_: None)
            raise AssertionError("an unknown kind must be refused")
        except SystemExit as ex:
            assert "hobby" in str(ex)
    finally:
        os.environ["RADAR_HOME"] = keep_home
        profile.activate(keep)
    print("write-profile check passed")


def test_undo_returns():
    """Undo puts a role back where it was: a dismissed saved role is saved again; unsave takes back the save nudge."""
    con = fresh_con()
    con.execute("INSERT INTO lanes(id,name,description,phrases,weight) VALUES('x','X','d','[]',8)")
    con.execute("INSERT INTO jobs(id,company,title,status,fit,rank,lane) VALUES('a','A','T','scored',7,7,'x')")
    con.commit()
    pipeline.feedback(con, "a", "save")
    pipeline.feedback(con, "a", "dismiss", "pay")
    pipeline.feedback(con, "a", "restore")
    assert con.execute("SELECT status FROM jobs").fetchone()[0] == "saved"
    pipeline.feedback(con, "a", "unsave")
    assert con.execute("SELECT status FROM jobs").fetchone()[0] == "scored"
    assert abs(con.execute("SELECT weight FROM lanes WHERE id='x'").fetchone()[0] - 8) < 1e-9
    print("undo check passed")


def test_update_keeps_person_lines():
    """An update keeps the language line from the setup answer when the draft has none, and a hold whose id only
    prefixes a new conflict's id."""
    from radar import onboard
    keep_home, keep = os.environ["RADAR_HOME"], profile.active()
    fresh = Path(tempfile.mkdtemp())
    os.environ["RADAR_HOME"] = str(fresh)
    f = lambda i, **k: {"id": i, "kind": "role", "title": "D", "org": i, "start": "2020", "end": "2021", "family": "design", "source": "CV p.1", "tags": ["core"], **k}
    data = {"draft": {"person": {"name": "Bo Test", "headline": "D", "email": "", "phone": "", "links": [], "source": "CV p.1"},
                      "facts": [f("role-b"), f("role-b-1")], "variants": [], "conflicts": ["[role-b] dates differ"]},
            "check": {"verdicts": [{"id": "role-b", "verdict": "supported"}, {"id": "role-b-1", "verdict": "supported"}]},
            "answers": {"based_in": "Oslo, Norway", "remote": "europe", "relocate_to": "", "work_rights": "EU", "languages": "Norwegian (native)",
                        "seniority": "senior", "interests": "", "avoid": ""},
            "target": {"lanes": [{"id": "d", "name": "D", "description": "d", "phrases": ["designer"], "weight": 8}]}}
    try:
        onboard.write_profile("bo", json.loads(json.dumps(data)), log=lambda *_: None)
        upd = json.loads(json.dumps(data))
        upd["draft"]["conflicts"] = ["[role-b-1] title differs"]
        onboard.write_profile("bo", upd, update=True, log=lambda *_: None)
        fx = facts.load(profile.Profile("bo").facts_path)
        assert fx["by_id"]["role-b"].get("hold") and fx["by_id"]["role-b-1"].get("hold")
        assert any(x["kind"] == "language" and "Norwegian" in x["text"] for x in fx["fact"])
        try:
            onboard.write_profile("bo", dict(upd, draft={**upd["draft"], "facts": [f("role-b", tags=[["x"]])]}), update=True, log=lambda *_: None)
            raise AssertionError("nested tags must be refused")
        except SystemExit as ex:
            assert "tags" in str(ex)
    finally:
        os.environ["RADAR_HOME"] = keep_home
        profile.activate(keep)
    print("update person-lines check passed")


def test_shielded_folder():
    """A Job Radar folder inside Documents (or Desktop, Downloads, iCloud) is named, so the daily search is not set up
    where macOS would block it; elsewhere nothing is said."""
    keep = profile.REPO
    try:
        profile.REPO = Path.home() / "Documents" / "Code" / "job-radar"
        assert profile.shielded().endswith("Documents") if sys.platform == "darwin" else profile.shielded() == ""
        profile.REPO = Path(tempfile.mkdtemp())
        assert profile.shielded() == "" or "Documents" not in profile.shielded()
    finally:
        profile.REPO = keep
    print("shielded folder check passed")


def test_cost_and_title_rules():
    """Free sources are title-filtered before scoring; a hard misfit must name a failed must-have; the paid search
    can run every N days."""
    import datetime as d
    cfg = {"treg": {"title_filter": ["designer", "UX", "user experience", "-engineer", "-graphic"]}}
    assert pipeline.title_ok(cfg, "Senior Product Designer") and pipeline.title_ok(cfg, "UX/UI Lead")
    assert pipeline.title_ok(cfg, "Head of User Experience")
    assert not pipeline.title_ok(cfg, "Design Engineer") and not pipeline.title_ok(cfg, "Graphic Designer")
    assert not pipeline.title_ok(cfg, "Account Executive") and pipeline.title_ok({"treg": {}}, "Anything")
    cfg = {"treg": {"title_filter": ["designer", "design engineer", "creative director", "-engineer", "-mechanical"]},
           "rules": {**P.config()["rules"], "exclude_title_words": ["engineer", "mechanical"], "avoid_companies": []}}
    assert pipeline.title_ok(cfg, "Staff Design Engineer") and pipeline.title_ok(cfg, "Associate Creative Director")
    assert not pipeline.title_ok(cfg, "Mechanical Design Engineer") and not pipeline.title_ok(cfg, "Software Engineer")
    job = lambda t: {"title": t, "location": "Remote", "company": "x", "posted": None}
    assert pipeline.rule_check(cfg, job("Design Engineer")) != "excluded title word"      # the asked-for phrase wins
    assert pipeline.rule_check(cfg, job("Mechanical Design Engineer")) == "excluded title word"
    assert pipeline.rule_check(cfg, job("Software Engineer")) == "excluded title word"
    con = fresh_con()
    cfg = P.config()
    cfg["treg"].update(enabled=True, every_days=2)
    os.environ["TREG_TOKEN"] = "test-token"
    P.treg_state.write_text(json.dumps({"last_ok": (d.datetime.now(d.timezone.utc) - d.timedelta(hours=20)).isoformat()}))
    called = []
    real = sources.treg_call
    sources.treg_call = lambda *a, **k: called.append(a) or ({"jobs": []}, 0.0)
    try:
        lanes = [{"id": "a", "name": "A", "description": "d", "phrases": ["x"], "weight": 9}]
        pipeline.gather(cfg, lanes, [], summary="s", log=lambda *_: None)
        assert not called                                                   # yesterday's paid search still counts
        P.treg_state.write_text(json.dumps({"last_ok": (d.datetime.now(d.timezone.utc) - d.timedelta(days=2)).isoformat()}))
        pipeline.gather(cfg, lanes, [], summary="s", log=lambda *_: None)
        assert called
    finally:
        sources.treg_call = real
        os.environ.pop("TREG_TOKEN", None)
        P.treg_state.unlink(missing_ok=True)
    print("cost and title rules check passed")


def test_free_boards():
    """The free boards' answers become jobs: remote flag, countries, level, the board's own link, a readable place."""
    answers = {
        "himalayas": {"jobs": [{"guid": "https://himalayas.app/c/x/jobs/ux", "applicationLink": "https://himalayas.app/c/x/jobs/ux?utm_source=api",
                                "title": "Junior UX Researcher", "companyName": "X", "locationRestrictions": ["Romania", "Germany"],
                                "seniority": ["Entry-level"], "pubDate": 1795844418, "description": "<p>Run interviews</p>"}]},
        "jobicy": {"jobs": [{"jobTitle": "Senior Product Designer &amp; UX", "companyName": "Y", "jobGeo": "Europe", "jobLevel": "Senior",
                             "url": "https://jobicy.com/jobs/1", "pubDate": "2026-11-26T04:20:55+00:00", "jobDescription": "<b>Design</b>"}]},
        "remoteok": [{"legal": "credit us"}, {"position": "Product Designer", "company": "Z", "location": "Europe",
                                              "url": "https://remoteOK.com/remote-jobs/1", "date": "2026-11-27T00:00:03+00:00"}],
        "jobtech": {"hits": [{"id": "1", "headline": "UX Designer", "employer": {"name": "Framna"}, "publication_date": "2026-11-20T10:00:00",
                              "workplace_address": {"municipality": "Kalmar", "country": "Sverige"}, "webpage_url": "https://arbetsformedlingen.se/platsbanken/annonser/1",
                              "description": {"text": "Svenska krävs"}, "workplace_model": {"label": "Hybridarbete"}}]},
    }
    real = sources.http_json
    sources.http_json = lambda url, *a, **k: answers["himalayas" if "himalayas" in url else "jobicy" if "jobicy" in url
                                                     else "remoteok" if "remoteok" in url else "jobtech"]
    try:
        h = sources.himalayas(["ux researcher", "ux researcher"])
        assert len(h) == 1 and h[0]["remote"] and h[0]["ext"]["countries"] == ["Romania", "Germany"] and h[0]["ext"]["level"] == "Entry-level"
        assert h[0]["url"].startswith("https://himalayas.app/") and h[0]["posted"].startswith("2026")
        j = sources.jobicy()
        assert j[0]["title"] == "Senior Product Designer & UX" and j[0]["ext"]["countries"] == [] and j[0]["description"] == "Design"
        r = sources.remoteok()
        assert len(r) == 1 and r[0]["location"] == "Europe (Remote)"
        t = sources.jobtech_se(["ux"])
        assert t[0]["location"] == "Kalmar, Sweden (Hybridarbete)" and not t[0]["remote"]
        cfg = {"sources": {"himalayas": True, "jobicy": True, "remoteok": True, "jobtech_se": True}, "treg": {"title_filter": ["ux", "-engineer"]}}
        errs = []
        got = pipeline.free_boards(cfg, errs, log=lambda *_: None)
        assert len(got) == 4 and not errs and pipeline.board_queries(cfg) == ["ux"]
        assert sources.source_name("himalayas") == "Himalayas" and sources.source_name("greenhouse:x") == "the company's careers page"
    finally:
        sources.http_json = real
    print("free boards check passed")


def test_residence_and_junior():
    """Remote jobs limited to countries the person cannot live in are dropped; junior roles are kept unless the profile
    named the lanes that welcome them."""
    cfg = P.config()
    cfg = {**cfg, "rules": {**cfg["rules"], "allow_locations": ["remote", "europe", "romania", "sweden"], "remote_ok": True,
                            "remote_blocked_if_only": [], "remote_only_in": [], "exclude_location_words": []}}
    job = lambda **k: {"title": "Product Designer", "company": "X", "location": "", "remote": True, "source": "himalayas", "posted": None, **k}
    assert pipeline.rule_check(cfg, job(ext={"countries": ["Germany"], "must_live_in": True})) == "location"
    assert pipeline.rule_check(cfg, job(ext={"countries": ["Germany", "Romania"], "must_live_in": True})) is None
    assert pipeline.rule_check(cfg, job(ext={"countries": [], "must_live_in": True})) is None
    assert pipeline.rule_check(cfg, job(source="remoteok", ext={"place_is_residence": True, "place": "San Francisco Bay Area"})) == "location"
    assert pipeline.rule_check(cfg, job(source="remoteok", ext={"place_is_residence": True, "place": "Europe"})) is None
    assert pipeline.is_junior({"title": "UX Researcher", "level": "Entry-Level, Junior"}) and pipeline.is_junior({"title": "Junior Designer"})
    assert not pipeline.is_junior({"title": "Senior Product Designer", "ext": {"level": "Senior"}})
    print("residence and junior check passed")


def test_language_gate():
    """A posting that needs, or is written in, a language the person does not list is dropped before scoring."""
    sp = "romanian, english (c1) english"
    g = lambda t: pipeline.language_gate({"title": "UX Designer", "description": t}, sp)
    assert g("As Swedish is essential for this role, fluency in both spoken and written Swedish is required") == "Swedish"
    assert g("Fließende Deutschkenntnisse sind erforderlich") == "German"
    assert g("Good communication in English and/or Swedish.") == ""
    assert g("We help large Swedish and international organisations.") == ""
    assert g("Vi söker en designer som har erfarenhet av att arbeta med användare och som är nyfiken på att utveckla tjänster " * 3) == "Swedish"
    assert pipeline.language_gate({"title": "x", "description": "Fluent Swedish is required"}, "swedish (c1), english") == ""
    print("language gate check passed")


def test_worldwide_remote():
    """'Remote: anywhere' searches every region but still keeps out remote jobs open only where the person cannot work."""
    import tomllib
    from radar import onboard
    dcfg = tomllib.loads(open(profile.DEFAULTS).read())
    ans = {"based_in": "Bucharest, Romania", "remote": "worldwide", "relocate_to": "Sweden; Denmark", "work_rights": "EU",
           "languages": "", "seniority": "senior", "interests": "", "avoid": ""}
    target = {"lanes": [{"id": "a", "name": "A", "description": "d", "phrases": ["x"], "weight": 8}], "title_filter": [], "exclude_title_words": []}
    w = onboard.config_from_answers(ans, target, 8790, dcfg)
    e = onboard.config_from_answers({**ans, "remote": "europe"}, target, 8790, dcfg)
    assert w["treg"]["remote_geo"] == [] and e["treg"]["remote_geo"] == [{"city": "Europe"}]
    assert "United States" in w["rules"]["remote_blocked_if_only"] and w["rules"]["remote_blocked_if_only"] == e["rules"]["remote_blocked_if_only"]
    assert "worldwide" in w["rules"]["allow_locations"] and "sweden" in w["rules"]["allow_locations"]
    print("worldwide remote check passed")


def test_places_and_sections():
    cfg = P.config()                                         # the tester allows Denmark, not the US
    job = {"title": "Product Designer", "company": "x", "remote": False}
    assert pipeline.place_text("Solna, SE (In-Person)").endswith("| sweden")
    assert pipeline.place_text("San Francisco, CA") == "san francisco, ca"          # CA is California, not Canada
    assert pipeline.rule_check(cfg, {**job, "location": "Aarhus, DK (In-Person)"}) is None
    assert pipeline.rule_check(cfg, {**job, "location": "Aarhus, Danmark"}) is None  # the country in its own language
    assert pipeline.rule_check(cfg, {**job, "location": "Austin, TX"}) == "location"
    fx = {"person": {"name": "T"}, "variants": {}, "fact": [
        {"id": "r", "kind": "role", "title": "Designer", "org": "A", "start": "2020", "end": "2021"},
        {"id": "b", "kind": "bullet", "parent": "r", "text": "Did a thing."},
        {"id": "s-res", "kind": "role", "family": "section", "title": "Research", "org": ""},
        {"id": "p1", "kind": "bullet", "parent": "s-res", "text": "A thesis."},
        {"id": "s-empty", "kind": "role", "family": "section", "title": "Projects", "org": ""},
        {"id": "s-ess", "kind": "role", "family": "section", "title": "Selected essays", "org": "A blog", "extra": True},
        {"id": "e1", "kind": "bullet", "parent": "s-ess", "text": "An essay."},
        {"id": "l", "kind": "language", "text": "English"}]}
    fx["by_id"] = {f["id"]: f for f in fx["fact"]}
    h = facts.render_html(fx, [f["id"] for f in fx["fact"]])
    assert h.index("<h2>Experience</h2>") < h.index("<h2>Research</h2>") < h.index("<h2>Languages</h2>") < h.index("<h2>Selected essays</h2>")
    assert "Projects" not in h and "<b>Research</b>" not in h                       # empty sections and no section as a job
    assert "(not a job" in facts.facts_text(fx) and "Section: Research" in facts.profile_text(fx)


def test_place_codes_and_section_fixes():
    cases = {"Canada, NL (Remote)": [], "Remote, USA (PT)": [], "USA (PT) (Remote)": [], "Berlin, BE, Germany": [],
             "Vitória, ES, Brazil": [], "Solna, SE - Hybrid": ["sweden"], "Solna, SE • Hybrid": ["sweden"],
             "SE - Solna": ["sweden"], "Solna, SE.": ["sweden"], "Solna, SE +2 more": ["sweden"], " SE": ["sweden"],
             "Solna, SE and Oslo, NO": ["sweden", "norway"], "SE-123 45 Stockholm": [], "Remote - EU": [],
             "Remote (IS team)": [], "San Francisco, CA": [], "Toronto, ON, CA": [], "Remote, EU / IT": [],
             "HR, Remote": [], "Credit Suisse HQ": [], "București, România": ["romania"],
             "Praha, CZ": ["czechia", "czech republic"], "Stockholm, SE, Copenhagen, DK (Hybrid)": ["sweden", "denmark"],
             "SE, DK, NO": ["sweden", "denmark", "norway"], "Solna 171 54 SE (In-Person)": ["sweden"],
             "Solna,\tSE": ["sweden"], "Remote, U.S. (PT)": [], "Solna, SE (Remote OK)": ["sweden"],
             "Solna, SE +12 More": ["sweden"], "Oslo, Norway, NO": [], "Remote — NO relocation": []}
    for loc, want in cases.items():
        got = pipeline.place_text(loc)
        assert got.startswith(loc.lower()) and got[len(loc):].split(" | ")[1:] == want, (loc, got)
    assert pipeline.place_text("Solna, SE | Hybrid").endswith("hybrid | sweden")
    cfg = P.config()                                         # the tester allows Denmark
    job = {"title": "Product Designer", "company": "x", "location": "Remote", "remote": True,
           "ext": {"place_is_residence": True, "place": "Aarhus, DK"}}
    assert pipeline.rule_check(cfg, job) is None                                     # residence given as a code
    assert pipeline.rule_check(cfg, {**job, "ext": {"place_is_residence": True, "place": "Austin, TX"}}) == "location"
    fx = {"person": {"name": "T"}, "variants": {"full": {"tags": ["*"]}}, "fact": [
        {"id": "s-pr", "kind": "role", "family": "section", "title": "Projects", "org": "KTH", "start": "2019"},
        {"id": "p1", "kind": "bullet", "parent": "s-pr", "text": "Bike-share app."},
        {"id": "s-blog", "kind": "role", "family": "section", "title": "", "org": "A blog"},
        {"id": "b1", "kind": "bullet", "parent": "s-blog", "text": "An essay."},
        {"id": "orph", "kind": "bullet", "parent": "gone", "text": "Lost."}]}
    fx["by_id"] = {f["id"]: f for f in fx["fact"]}
    ids = facts.select(fx, "full", ["p1", "s-pr", "p1", "orph", "b1"])
    assert ids.count("p1") == 1 and "gone" not in ids                               # each fact once; no missing parent
    h = facts.render_html(fx, ids + ["p1"])
    assert h.count("<h2>Projects</h2>") == 1 and "KTH · 2019" in h                  # org · dates under the heading
    assert "<h2>A blog</h2>" in h and "<h2></h2>" not in h                          # a section with no title
    assert "Projects" not in facts.search_summary({**fx, "fact": fx["fact"]})
    bare = {**fx, "fact": [{"id": "s-x", "kind": "role", "family": "section", "title": "", "org": ""}, fx["fact"][1]]}
    bare["fact"][1] = {**fx["fact"][1], "parent": "s-x"}
    bare["by_id"] = {f["id"]: f for f in bare["fact"]}
    assert "<h2></h2>" not in facts.render_html(bare, ["s-x", "p1"])                # no title, no org: no empty heading


def test_questions_and_follow_up():
    assert packet.not_a_question("Password (4 instances, required)") and packet.not_a_question("resumator-resumetext-value")
    assert packet.not_a_question("Clear text (search field)") and not packet.not_a_question("Address") and not packet.not_a_question("Notice period")
    con = fresh_con()
    con.execute("INSERT INTO jobs(id,company,title,status,applied_at) VALUES('a1','Acme','Designer','applied',1795670000)")
    con.commit()
    pipeline.track(con, "a1", follow_up_on="2026-12-10")
    at = con.execute("SELECT follow_up_at FROM jobs WHERE id='a1'").fetchone()[0]
    assert app.dt.datetime.fromtimestamp(at).strftime("%Y-%m-%d %H") == "2026-12-10 09"
    pipeline.track(con, "a1", notes="spoke to Ana")                       # notes alone keep the date
    assert con.execute("SELECT follow_up_at FROM jobs WHERE id='a1'").fetchone()[0] == at
    pipeline.track(con, "a1", follow_up_on="")                            # empty: no reminder
    assert con.execute("SELECT follow_up_at FROM jobs WHERE id='a1'").fetchone()[0] is None
    page = app.v_saved(con, {})
    assert "type=date" in page and "Each field saves when you leave it" in page


def test_resume_layout_and_tailored_lines():
    assert facts._entry("MA in Cognitive Science (Mind the Brain, 2024–2026), Faculty of Philosophy. Thesis: X") == \
        ("MA in Cognitive Science (Mind the Brain)", "2024–2026", "Faculty of Philosophy. Thesis: X")
    assert facts._entry("PhD in Philosophy (in progress, 2026–2030), A school")[:2] == ("PhD in Philosophy (in progress)", "2026–2030")
    assert facts._entry("Romanian, English (C1)") is None                            # no years: shown as written
    fx = {"person": {"name": "T", "headline": "Stock line", "photo": ""}, "variants": {"v": {"tags": ["core"]}}, "fact": [
        {"id": "r", "kind": "role", "title": "Designer", "org": "A", "start": "2020", "end": "2021", "tags": ["core"]},
        {"id": "b", "kind": "bullet", "parent": "r", "text": "Did a thing.", "tags": ["core"]},
        {"id": "sum", "kind": "summary", "text": "Stock summary.", "tags": ["core"]},
        {"id": "edu", "kind": "education", "text": "BSc in X (2012–2017), A school.", "tags": ["core"]}]}
    fx["by_id"] = {f["id"]: f for f in fx["fact"]}
    assert "edu" in facts.select(fx, "v", ["b"])                                     # education stays, whatever Claude picked
    valid = set(fx["by_id"])
    t = packet.tailor({"headline": {"text": "Designer · systems", "fact_ids": ["r"]},
                       "summary": {"text": "Made up.", "fact_ids": ["nope"]}, "salutation": "Dear Ana Pop,"}, valid)
    assert t["headline"]["text"] == "Designer · systems" and "summary" not in t and t["salutation"] == "Dear Ana Pop,"
    assert packet.tailor({"salutation": "Hi <b>x</b>"}, valid) == {}                 # odd greetings fall back to the team
    h = facts.render_html(fx, ["r", "b", "sum", "edu"], tailored=packet.shown(t))
    assert "Designer · systems" in h and "Stock line" not in h and "Stock summary." in h and "<img" not in h
    assert "<b>BSc in X</b></span><span class=d>2012–2017</span>" in h
    letter = facts.render_letter_html(fx, ["Para."], "Acme", "Designer", **packet.letter_extras(t))
    assert "Dear Ana Pop," in letter and "Application for Designer" in letter
    assert "Dear Acme team," in facts.render_letter_html(fx, ["Para."], "Acme", "Designer")
    assert "Pronouns: he/him" in facts.profile_text({**fx, "person": {**fx["person"], "pronouns": "he/him"}})


if __name__ == "__main__":          # without pytest: every check, in file order
    names = [n for n in list(globals()) if n.startswith("test_")]
    for n in names:
        globals()[n]()
    print(f"all {len(names)} offline checks passed")
