"""Profiles: one folder per person with their facts, settings, keys and data.

profiles/<name>/
  facts.toml     sourced fact file (résumé lines, summaries, variants)
  config.toml    their places, lanes, title filter, avoid list; overrides radar/defaults.toml
  .env           their keys: ANTHROPIC_API_KEY, TREG_TOKEN (never shared)
  sources/       the CV and other documents the facts cite
  data/          radar.db, résumés and letters, run log, Treg state

RADAR_HOME moves the profiles folder; RADAR_PROFILE or --profile picks one.
"""
import os
import sys
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULTS = Path(__file__).resolve().parent / "defaults.toml"
EXAMPLE = "example"
OWNED_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "TREG_TOKEN")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


def home():
    """RADAR_HOME if set; else profiles/ in the source checkout; else ~/.job-radar/profiles
    (an install outside a checkout must not keep people's data inside site-packages)."""
    if os.environ.get("RADAR_HOME"):
        return Path(os.environ["RADAR_HOME"]).expanduser().resolve()
    if (REPO / "pyproject.toml").exists():
        return REPO / "profiles"
    return Path.home() / ".job-radar" / "profiles"


def names():
    h = home()
    return sorted(p.name for p in h.iterdir()
                  if p.is_dir() and NAME_RE.fullmatch(p.name) and (p / "facts.toml").exists()) if h.exists() else []


def merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


class Profile:
    def __init__(self, name):
        if not NAME_RE.fullmatch(name or ""):
            raise SystemExit(f"Profile names use lowercase letters, digits, - and _ (got {name!r}).")
        self.name = name
        self.root = home() / name
        self.facts_path = self.root / "facts.toml"
        self.config_path = self.root / "config.toml"
        self.env_path = self.root / ".env"
        self.sources = self.root / "sources"
        self.data = self.root / "data"
        self.db_path = self.data / "radar.db"
        self.documents = self.data / "resumes"
        self.treg_state = self.data / "treg_state.json"
        self.log_path = self.data / "run.log"

    def exists(self):
        return self.facts_path.exists()

    def config(self):
        with open(DEFAULTS, "rb") as f:
            cfg = tomllib.load(f)
        if self.config_path.exists():
            with open(self.config_path, "rb") as f:
                cfg = merge(cfg, tomllib.load(f))
        return cfg

    def load_env(self):
        """The keys come only from the profile's .env: the shell's are removed first, so one
        person's key is never used for another, even when the profile has none."""
        for k in OWNED_KEYS:
            os.environ.pop(k, None)
        for k, v in self.read_env().items():
            os.environ[k] = v

    def read_env(self):
        out = {}
        if self.env_path.exists():
            for line in self.env_path.read_text().splitlines():
                line = line.strip()
                if line.startswith("export "):
                    line = line[7:].strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    v = v.strip().strip('"').strip("'")
                    if v:
                        out[k.strip()] = v
        return out

    def write_env(self, keys):
        """Write .env readable only by its owner (created 0600, never world-readable in between)."""
        self.root.mkdir(parents=True, exist_ok=True)
        text = "".join(f"{k}={keys.get(k, '')}\n" for k in ("ANTHROPIC_API_KEY", "TREG_TOKEN"))
        fd = os.open(self.env_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(text)
        self.env_path.chmod(0o600)

    def update_env(self, updates):
        """Replace, add or remove (value None) only the given keys in .env; every other line stays."""
        lines = self.env_path.read_text().splitlines() if self.env_path.exists() else []
        out, done = [], set()
        for line in lines:
            m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
            if m and m.group(1) in updates:
                k = m.group(1)
                if k not in done and updates[k] is not None:
                    out.append(f"{k}={updates[k]}")
                done.add(k)
                continue
            out.append(line)
        out += [f"{k}={v}" for k, v in updates.items() if k not in done and v is not None]
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.env_path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(out) + "\n")
        tmp.replace(self.env_path)
        self.env_path.chmod(0o600)

    def __repr__(self):
        return f"Profile({self.name!r})"


_active = None


def resolve(name=None):
    """--profile, then RADAR_PROFILE, then the only profile there is (the example does not count)."""
    name = name or os.environ.get("RADAR_PROFILE")
    if not name:
        real = [n for n in names() if n != EXAMPLE]
        if len(real) == 1:
            name = real[0]
        elif not real:
            raise SystemExit("No profile yet. Create one with:  radar init <name> --cv path/to/cv.pdf")
        else:
            raise SystemExit(f"Several profiles ({', '.join(real)}). Pick one with --profile <name>.")
    return Profile(name)


def activate(p):
    global _active
    _active = p
    return p


def active():
    if _active is None:
        raise RuntimeError("no active profile")
    return _active


SHIELDED = ("Documents", "Desktop", "Downloads", "Library/Mobile Documents", "Library/CloudStorage")


def shielded():
    """macOS keeps background jobs (the daily search, the background page) out of these folders unless the person
    grants access. -> the shielded folder this app or its profiles sit in, or ''."""
    if sys.platform != "darwin":
        return ""
    for path in (REPO, home()):
        for name in SHIELDED:
            base = Path.home() / name
            try:
                path.resolve().relative_to(base.resolve())
                return str(base)
            except (ValueError, OSError):
                continue
    return ""


def shielded_message(where):
    return (f"macOS does not let background jobs open {where}, where Job Radar is, so the daily search and the background "
            "page cannot start from there. Move the Job Radar folder out of it (for example to ~/Developer/job-radar), "
            "then double-click setup.command.")
