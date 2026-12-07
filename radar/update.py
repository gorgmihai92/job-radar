"""Automatic updates: move this copy of Job Radar to the newest published release, by itself.

Once a day the background page (and the daily search, for people who use only that) asks GitHub for the latest
release. When it is newer than what runs here, and it is safe, it does what the job-radar skill does by hand:
git checkout of the release tag, pip install, a quick check that the new code starts, and a roll-back if it does
not. The pages then restart on the new code by themselves. People's data in profiles/ is never touched.

It never moves:
  - a copy without .git (a zip): it only says on the page that a new version is out;
  - a copy on a branch (a contributor's working copy), or with changed code files;
  - backwards, or to anything that is not a published release tag vX.Y.Z of this repository;
  - while a search runs in any profile of this folder;
  - when a profile here turned it off (Settings, Updates: [update] auto = false).

`radar update` does the same at once (the skill uses it); `radar update --check` only says what it would do.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import __version__, profile

REPO_SLUG = "gorgmihai92/job-radar"
REMOTES = {f"https://github.com/{REPO_SLUG}", f"https://github.com/{REPO_SLUG}.git"}
LATEST_API = f"https://api.github.com/repos/{REPO_SLUG}/releases/latest"
NOTES_URL = f"https://github.com/{REPO_SLUG}/releases/tag/"
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
EVERY = 20 * 3600            # at most one check per folder about every day
SHOW_DAYS = 14               # the page mentions an update for this long


def state_path():
    return profile.home() / ".update.json"


def read_state():
    try:
        return json.loads(state_path().read_text())
    except (OSError, ValueError):
        return {}


def write_state(st):
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    tmp.replace(path)


def version_on_disk():
    """The version of the code in this folder now (it differs from __version__ once an update moved the folder)."""
    try:
        m = re.search(r'__version__\s*=\s*"([^"]+)"', (profile.REPO / "radar" / "__init__.py").read_text())
        return m.group(1) if m else __version__
    except OSError:
        return __version__


def newer(tag, version):
    """True when release tag vX.Y.Z is newer than version X.Y.Z."""
    a, b = TAG_RE.match(tag or ""), TAG_RE.match("v" + (version or ""))
    return bool(a and b) and tuple(map(int, a.groups())) > tuple(map(int, b.groups()))


def allowed():
    """Every profile in this folder allows updates (they share the code); the example does not count."""
    for n in profile.names():
        if n == profile.EXAMPLE:
            continue
        try:
            if profile.Profile(n).config().get("update", {}).get("auto", True) is False:
                return False
        except Exception:
            continue
    return True


def searching():
    """A search started in the last 30 minutes and not finished, in any profile of this folder."""
    import sqlite3
    for n in profile.names():
        db = profile.Profile(n).db_path
        if not db.exists():
            continue
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
            try:
                if con.execute("SELECT 1 FROM runs WHERE finished IS NULL AND started > ?", (time.time() - 1800,)).fetchone():
                    return True
            finally:
                con.close()
        except sqlite3.Error:
            continue
    return False


def _git_ok():
    """git can run without a dialog: on a Mac without developer tools, /usr/bin/git opens an install dialog."""
    if sys.platform == "darwin":
        return subprocess.run(["xcode-select", "-p"], capture_output=True).returncode == 0
    return True


def git(*args, timeout=120):
    r = subprocess.run(["git", *args], cwd=profile.REPO, capture_output=True, text=True, timeout=timeout,
                       env=os.environ | {"GIT_TERMINAL_PROMPT": "0"})
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def latest_release():
    """The tag of the newest published release (not a draft or pre-release), or "" when it cannot be known."""
    import urllib.request
    try:
        req = urllib.request.Request(LATEST_API, headers={"Accept": "application/vnd.github+json",
                                                          "User-Agent": f"job-radar/{__version__}"})
        with urllib.request.urlopen(req, timeout=20) as r:
            tag = json.load(r).get("tag_name", "")
    except Exception:
        tag = ""
        if (profile.REPO / ".git").exists() and _git_ok():   # rate limit or API down: a release's tag exists only once it is published
            code, out, _ = git("ls-remote", "--tags", "--refs", f"https://github.com/{REPO_SLUG}", "v*", timeout=60)
            tags = [line.rsplit("/", 1)[-1] for line in out.splitlines()] if code == 0 else []
            tags = [t for t in tags if TAG_RE.match(t)]
            tag = max(tags, key=lambda t: tuple(map(int, TAG_RE.match(t).groups())), default="")
    return tag if TAG_RE.match(tag or "") else ""


def blocker():
    """-> (why this copy cannot update itself, in plain words, or "";
           whether the page should tell the person to ask Claude, which is not so for a contributor's copy)."""
    if not (profile.REPO / ".git").exists():
        return "This copy was downloaded as a zip, so it cannot update itself.", True
    if not _git_ok():
        return "The command line developer tools are missing, so Job Radar cannot download its updates.", True
    code, url, _ = git("remote", "get-url", "origin")
    if code or url.rstrip("/") not in REMOTES:
        return "This copy does not come from Job Radar's own repository.", False
    if git("symbolic-ref", "-q", "HEAD")[0] == 0:
        return "This copy is on a branch (a working copy for changing Job Radar), so it is updated by hand.", False
    code, out, _ = git("status", "--porcelain", "--untracked-files=no")
    if code or out:
        return "Code files in this folder were changed by hand, so it is not updated by itself.", False
    return "", False


def _pip_install():
    r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-e", str(profile.REPO)], cwd=profile.REPO,
                       capture_output=True, text=True, timeout=900)
    return r.returncode == 0, (r.stderr or r.stdout or "").strip()[-400:]


def _starts():
    """The new code starts: its modules import and its command answers."""
    r = subprocess.run([sys.executable, "-P", "-c", "import radar.app, radar.pipeline, radar.settings, radar.update"],
                       cwd=profile.REPO, capture_output=True, text=True, timeout=120)
    if r.returncode:
        return False
    return subprocess.run([sys.executable, "-m", "radar", "--help"], cwd=profile.REPO, capture_output=True,
                          timeout=120).returncode == 0


def _lock():
    """One update at a time per folder (several profiles' pages share it). -> an open file holding the lock, or None."""
    import fcntl
    path = profile.home() / ".update.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def maybe(force=False, check_only=False, log=print):
    """Check for a newer release and move to it when that is safe. Returns one of:
    "updated", "latest" (nothing newer), "later" (checked recently, or busy: try again later),
    "off" (turned off), "blocked" (this copy cannot update itself; why is in the state), "failed"."""
    if os.environ.get("RADAR_NO_UPDATE") or os.environ.get("RADAR_FAKE_LLM"):
        return "off"                                   # tests and previews never update anything
    if not allowed() and not force:
        return "off"
    st = read_state()
    if not force and time.time() - st.get("checked", 0) < EVERY:
        return "later"
    lock = _lock()
    if lock is None:
        return "later"
    try:
        return _maybe(st, check_only, log)
    finally:
        lock.close()


def _maybe(st, check_only, log):
    current = version_on_disk()
    tag = latest_release()
    st.update(checked=time.time(), latest=tag or st.get("latest", ""))
    st.pop("error", None)
    if not tag:
        write_state(st)
        log("Could not find out the latest release (offline?). Trying again later.")
        return "later"
    if not newer(tag, current):
        st.pop("blocked", None)
        write_state(st)
        log(f"Job Radar {current} is up to date (the latest release is {tag}).")
        return "latest"
    why, ask = blocker()
    if why:
        st.update(blocked=why, ask=ask)
        write_state(st)
        log(f"{tag} is out. {why}")
        return "blocked"
    st.pop("blocked", None)
    code, before, _ = git("rev-parse", "HEAD")
    if code or git("fetch", "--tags", "--force", "-q", "origin", timeout=300)[0]:
        write_state(st)
        log("Could not download the release (offline?). Trying again later.")
        return "later"
    code, target, _ = git("rev-parse", f"{tag}^{{commit}}")
    if code:
        write_state(st)
        return "later"
    if git("merge-base", "--is-ancestor", "HEAD", tag)[0]:      # only ever forward; going back is a person's choice
        st["ask"] = False
        st["blocked"] = f"{tag} does not follow the version here, so it is not installed by itself."
        write_state(st)
        log(st["blocked"])
        return "blocked"
    if check_only:
        write_state(st)
        log(f"{tag} is out and would be installed (now {current}).")
        return "later"
    if searching():
        st["checked"] = 0                              # try again at the next check, after the search
        write_state(st)
        log("A search is running; the update waits until it is done.")
        return "later"
    log(f"Updating Job Radar {current} → {tag}…")
    ok, err = False, ""
    if git("checkout", "-q", "--detach", tag)[0] == 0:
        ok, err = _pip_install()
        ok = ok and _starts()
    if not ok:                                         # back to what worked, exactly as it was
        git("checkout", "-q", "--detach", before)
        _pip_install()
        st["error"] = f"Installing {tag} did not work, so Job Radar stayed at {current}." + (f" ({err[-200:]})" if err else "")
        st["failed"] = tag
        write_state(st)
        log(st["error"])
        return "failed"
    git("config", "core.hooksPath", ".githooks")      # the privacy guard, which older installs may lack
    st.update(updated_at=time.time(), updated_from=current, updated_to=tag[1:], failed="")
    write_state(st)
    log(f"Job Radar is now {tag}. What changed: {NOTES_URL}{tag}")
    return "updated"


def restart_pages():
    """After an update: restart every background page of this folder now, so none keeps the old code
    (each page also notices by itself, within its next check)."""
    if sys.platform != "darwin":
        return
    from . import __main__ as cli
    for n in profile.names():
        p = profile.Profile(n)
        label = cli._label(p, "serve")
        if (Path.home() / f"Library/LaunchAgents/{label}.plist").exists():
            subprocess.run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{label}"], capture_output=True)


def launched_by(kind):
    """This process was started by launchd as this folder's background page ("serve") or daily search ("")."""
    if os.environ.get("RADAR_LAUNCHD"):                 # set in the jobs Job Radar writes
        return os.environ["RADAR_LAUNCHD"] == (kind or "daily")
    label = os.environ.get("XPC_SERVICE_NAME", "")      # launchd's own name for the job, in jobs written before that
    return label.startswith("local.job-radar.") and (label.endswith(".serve") == (kind == "serve"))


def notice():
    """One line for the page about updates, or "" (html-safe text with at most one link)."""
    from html import escape as e
    st = read_state()
    to = st.get("updated_to")
    if to and time.time() - st.get("updated_at", 0) < SHOW_DAYS * 86400 and to == version_on_disk():
        when = time.strftime("%d %b", time.localtime(st["updated_at"]))
        return (f"Job Radar updated itself to version {e(to)} on {when}. "
                f"<a href='{NOTES_URL}v{e(to)}' target=_blank rel=noopener>What changed</a>")
    if st.get("error") and st.get("failed") and newer(st["failed"], version_on_disk()):
        return f"{e(st['error'])} Ask Claude: <i>update Job Radar</i>."
    latest = st.get("latest", "")
    if st.get("blocked") and st.get("ask") and newer(latest, version_on_disk()):
        return f"A new version of Job Radar is out ({e(latest)}). {e(st['blocked'])} Ask Claude: <i>update Job Radar</i>."
    return ""
