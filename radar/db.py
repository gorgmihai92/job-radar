"""SQLite store: jobs, lanes, feedback, packets, questions, runs, usage."""
import json
import os
import sqlite3
import time
from pathlib import Path

from . import profile

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, source TEXT, company TEXT, title TEXT, location TEXT,
  remote INTEGER DEFAULT 0, url TEXT, description TEXT, posted TEXT, salary TEXT,
  first_seen REAL, last_seen REAL,
  status TEXT DEFAULT 'new',            -- new|filtered|scored|saved|applied|dismissed|closed
  filter_reason TEXT, lane TEXT, fit REAL, rank REAL,
  why_exists TEXT, why_fit TEXT, gaps TEXT, variant TEXT, dismiss_reason TEXT, run_id INTEGER
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, rank DESC);
CREATE TABLE IF NOT EXISTS lanes (
  id TEXT PRIMARY KEY, name TEXT, description TEXT, phrases TEXT, weight REAL, active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS feedback (
  id INTEGER PRIMARY KEY, job_id TEXT, action TEXT, reason TEXT, lane TEXT, delta REAL, at REAL
);
CREATE TABLE IF NOT EXISTS packets (
  job_id TEXT PRIMARY KEY, created REAL, live INTEGER, live_note TEXT, fields TEXT,
  resume_variant TEXT, resume_facts TEXT, resume_path TEXT, cover_letter TEXT,
  answers TEXT, red_flags TEXT, cost REAL, status TEXT
);
CREATE TABLE IF NOT EXISTS questions (
  id INTEGER PRIMARY KEY, job_id TEXT, field TEXT, question TEXT, answer TEXT,
  reusable INTEGER DEFAULT 0, created REAL, answered REAL
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY, started REAL, finished REAL, fetched INTEGER, new INTEGER,
  after_rules INTEGER, scored INTEGER, kept INTEGER, cost_llm REAL, cost_treg REAL,
  dropped TEXT, errors TEXT
);
CREATE TABLE IF NOT EXISTS usage (
  id INTEGER PRIMARY KEY, at REAL, purpose TEXT, model TEXT, in_tok INTEGER,
  out_tok INTEGER, cache_read INTEGER, cost REAL
);
"""


def connect(path=None):
    path = Path(path or profile.active().db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, check_same_thread=False, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")      # pages read while a search or a packet build writes
    con.executescript(SCHEMA)
    added = {"packets": [("letter_path", "TEXT"), ("resume_pages", "INTEGER"),   # 26 Nov 2026
                         ("tailored", "TEXT")],                                # headline, summary, salutation: 1 Dec 2026
             "jobs": [("applied_at", "REAL"), ("follow_up_at", "REAL"),     # the apply tracker, 26 Nov 2026
                      ("stage", "TEXT"), ("notes", "TEXT"), ("closed_at", "REAL"),
                      ("closed_from", "TEXT"), ("prev_status", "TEXT"), ("level", "TEXT")],
             "questions": [("skipped", "INTEGER DEFAULT 0")]}                  # "Skip this field": blank on purpose, 1 Dec 2026
    for table, new in added.items():
        cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        for name, kind in new:
            if name not in cols:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    con.commit()
    from . import packet                      # fields that joined the asked-once list since a question was asked
    packet.reflag(con)
    return con


def reader(path=None):
    """A short-lived connection for one page view: no schema work, closed by the caller."""
    con = sqlite3.connect(Path(path or profile.active().db_path), check_same_thread=False, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def seed_lanes(con, lanes):
    """Insert lanes from config once; later edits live in the DB (the UI owns them)."""
    for ln in lanes:
        if ln["id"] == "none":            # "none" is the scorer's "fits no lane"
            ln = {**ln, "id": "lane-none"}
        con.execute(
            "INSERT OR IGNORE INTO lanes(id,name,description,phrases,weight) VALUES(?,?,?,?,?)",
            (ln["id"], ln["name"], ln["description"], json.dumps(ln["phrases"]), float(ln["weight"])),
        )
    con.commit()


def lanes(con, active_only=True):
    q = "SELECT * FROM lanes" + (" WHERE active=1" if active_only else "") + " ORDER BY weight DESC"
    out = []
    for r in con.execute(q):
        d = dict(r)
        d["phrases"] = json.loads(d["phrases"] or "[]")
        out.append(d)
    return out


def log_usage(con, purpose, model, in_tok, out_tok, cache_read, cost):
    con.execute(
        "INSERT INTO usage(at,purpose,model,in_tok,out_tok,cache_read,cost) VALUES(?,?,?,?,?,?,?)",
        (time.time(), purpose, model, in_tok, out_tok, cache_read, cost),
    )
    con.commit()


def jget(row, key, default=None):
    v = row[key] if row is not None else None
    if v in (None, ""):
        return default
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return v
