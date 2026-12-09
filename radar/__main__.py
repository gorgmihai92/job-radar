"""radar [--profile NAME] <command>

  init NAME --cv FILE [--extra FILE ...] [--answers FILE]
                         create a profile from a CV: sourced fact file (checked), lanes, rules, keys
  write-profile NAME --input FILE.json [--update]
                         write a profile drafted and checked in Claude (the job-radar-profile skill)
  profiles               list profiles
  check                  check the profile's facts, keys and settings without spending anything
  run [--fixture FILE]   fetch, apply hard rules, score, update the radar (refused while another search runs;
                         --force runs it anyway)
  score                  score jobs an earlier run left unscored (no fetching)
  status                 whether a search is running now (exit 3 if so)
  serve                  the local web page (port from the profile's config); with no profile yet, the setup page
  open                   start the page if needed and open it in the browser (setup page on a new install)
  preview-setup          try the setup page as a new person sees it: a throwaway folder, Claude stubbed, nothing paid
  packet JOB_ID          build an application packet for one saved role
  schedule [HH:MM] [--weekdays]   write a macOS launchd job that runs `run` every day (or Mon-Fri)
  service on|off         keep the web page running in the background (starts at login, restarts if it stops)
  update [--check]       move to the newest published release now (it also happens by itself about once a day);
                         --check only says what it would do

With one profile, --profile can be left out. RADAR_PROFILE also picks one. With several, `open` (and so
setup.command) asks whose radar to open.
"""
import json
import os
import sys
import time
from pathlib import Path

from . import profile


def _pop_flag(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 >= len(argv):
            raise SystemExit(f"{flag} needs a value")
        val = argv[i + 1]
        del argv[i:i + 2]
        return val
    return None


def main(argv):
    try:  # use the system's certificates for HTTPS (Python from python.org does not, until a manual step)
        import truststore
        truststore.inject_into_ssl()
    except Exception:
        pass
    argv = list(argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    name = _pop_flag(argv, "--profile")
    cmd = argv[0]

    if cmd == "preview-setup":
        return preview_setup()
    if cmd == "profiles":
        for n in profile.names():
            p = profile.Profile(n)
            print(f"{n:20} {p.root}{'  (example)' if n == profile.EXAMPLE else ''}")
        return 0
    if cmd == "init":
        from . import onboard
        if len(argv) < 2:
            raise SystemExit("usage: radar init NAME --cv FILE [--extra FILE ...] [--answers FILE]")
        cv = _pop_flag(argv, "--cv")
        answers = _pop_flag(argv, "--answers")
        extras = []
        while "--extra" in argv:
            extras.append(_pop_flag(argv, "--extra"))
        return onboard.init(argv[1], cv, extras, answers)

    if cmd == "write-profile":            # used by the job-radar-profile skill in Claude
        from . import onboard
        src = _pop_flag(argv, "--input")
        update = "--update" in argv
        argv = [a for a in argv if a != "--update"]
        if len(argv) < 2 or not src:
            raise SystemExit("usage: radar write-profile NAME --input FILE.json [--update]")
        try:
            data = json.loads(Path(src).expanduser().read_text())
        except (OSError, ValueError) as ex:
            raise SystemExit(f"Could not read {src}: {ex}")
        onboard.write_profile(argv[1], data, update=update)
        return 0

    if cmd == "update":                   # the whole folder, not one profile
        from . import update
        out = update.maybe(force=True, check_only="--check" in argv)
        if out == "updated":
            update.restart_pages()
        elif out == "blocked":
            print(update.read_state().get("blocked", ""))
        return {"updated": 0, "latest": 0, "later": 0, "off": 0, "blocked": 4, "failed": 1}[out]

    if cmd in ("serve", "open") and not name and not os.environ.get("RADAR_PROFILE") \
            and not [n for n in profile.names() if n != profile.EXAMPLE]:
        return setup_mode(cmd == "open")
    if cmd == "open" and not name and not os.environ.get("RADAR_PROFILE"):
        real = [n for n in profile.names() if n != profile.EXAMPLE]
        if len(real) > 1:                 # several people on one computer: setup.command asks whose radar to open
            name = choose_profile(real)
    p = profile.activate(profile.resolve(name))
    if not p.exists():
        raise SystemExit(f"Profile {p.name!r} has no facts.toml at {p.root}. Create it with: radar init {p.name} --cv FILE")
    from . import app, db, facts, packet, pipeline
    p.load_env()
    cfg = p.config()
    con = db.connect()
    db.seed_lanes(con, cfg.get("lanes", []))

    busy = con.execute("SELECT started FROM runs WHERE finished IS NULL AND started > ?", (time.time() - 1800,)).fetchone()
    since = time.strftime('%H:%M', time.localtime(busy[0])) if busy else ""
    if cmd == "status":                 # before restarting the page (an update): a search in progress would be cut short
        print(f"A search is running (started at {since})." if busy else "No search is running.")
        return 3 if busy else 0
    if cmd == "run":
        fx = _pop_flag(argv, "--fixture")
        if busy and not fx and "--force" not in argv:     # the page, the daily job or Claude: one paid search at a time
            print(f"A search is already running (started at {since}). Its roles appear on the Radar when it is done.")
            return 3
        from . import update, wake
        if not fx and update.launched_by("daily") and not wake.ready(wait=600):
            print(time.strftime("%d %b %H:%M"), "The Mac is asleep or offline: the daily search waits until it is awake "
                  "(the background page starts it then).", flush=True)
            return 0
        if not fx and update.launched_by("daily") and update.maybe(log=lambda m: print("update:", m)) == "updated":
            update.restart_pages()                        # then this search runs on the new code
            con.close()
            os.execv(sys.executable, [sys.executable, "-m", "radar", "--profile", p.name, "run"])
        return 0 if pipeline.safe_run(con, cfg, fixture=fx) else 1      # a crash closes its run, so the page does not wait on it
    if cmd == "score":
        return 0 if pipeline.safe_run(con, cfg, fetch=False) else 1
    if cmd == "serve":
        app.serve(con, cfg)
        return 0
    if cmd == "open":
        return open_page(p, cfg, con)
    if cmd == "packet":
        packet.build(con, cfg, argv[1])
        return 0
    if cmd == "uicheck":                # every screen against the UI and UX rules (radar/uicheck.py); exit 1 on problems
        from . import uicheck
        found = uicheck.run(db.reader(), browser="--no-browser" not in argv)
        return 1 if any(found.values()) else 0
    if cmd == "check":
        fx = facts.load()
        probs = facts.check(fx)
        print(f"profile {p.name}: {p.root}")
        print(f"facts.toml: {len(fx['fact'])} facts, variants: {', '.join(fx['variants'])}")
        print("\n".join("  problem: " + x for x in probs) or "  every fact has a source")
        lines, todo, inside = p.facts_path.read_text().splitlines(), 0, False
        for line in lines:
            if "TO CONFIRM" in line:
                inside = line.startswith("# TO CONFIRM")
                todo += 0 if inside else 1
            elif inside and line.startswith("#   - "):
                todo += 1
            elif inside and not line.startswith("#   "):
                inside = False
        if todo:
            print(f"  {todo} line(s) marked TO CONFIRM in facts.toml")
        print("experience:", fx.get("person", {}).get("experience_totals") or facts.experience_totals(fx) or "no dated roles")
        print("ANTHROPIC_API_KEY:", "set" if os.environ.get("ANTHROPIC_API_KEY") else "missing (add it on the page: Settings, Keys)")
        tok = bool(os.environ.get("TREG_TOKEN"))
        en = cfg["treg"]["enabled"]
        state = (tok if en == "auto" else bool(en) and tok)
        print("Treg:", "on" if state else "off", "| token", "set" if tok else "missing",
              "" if state or not tok else "| set [treg] enabled = \"auto\" in config.toml to use it")
        for path in (p.root, p.env_path):
            if path.exists() and path.stat().st_mode & 0o077:
                print(f"  warning: {path} can be read by other accounts on this computer (chmod {'700' if path.is_dir() else '600'} it)")
        print("lanes:", len(cfg.get("lanes", [])), "| watchlist boards:", sum(len(v) for v in cfg.get("watchlist", {}).values()),
              "| port:", cfg["server"]["port"])
        return 1 if probs else 0
    if cmd == "schedule":
        return schedule(p, argv)
    if cmd == "service":
        return service(p, cfg, argv[1] if len(argv) > 1 else "")
    print(__doc__)
    return 2


def choose_profile(real, ask=input):
    """Whose radar to open, asked in the window setup.command runs in. Each profile keeps its own page and port."""
    print("\nSeveral people use Job Radar on this computer. Whose radar should open?")
    for i, n in enumerate(real, 1):
        print(f"  {i}. {n}")
    for _ in range(5):
        try:
            a = ask(f"Type a number from 1 to {len(real)} and press Enter: ").strip().lower()
        except EOFError:
            break
        if a.isdigit() and 1 <= int(a) <= len(real):
            return real[int(a) - 1]
        if a in real:
            return a
        print(f"{a!r} is not one of the numbers above.")
    raise SystemExit("No profile chosen. Run it again, or open one with: radar --profile <name> open")


def schedule(p, argv):
    import hashlib
    import plistlib
    hh, mm = (int(x) for x in next((a for a in argv[1:] if ":" in a), "08:00").split(":"))
    weekdays = "--weekdays" in argv
    py = Path(sys.executable)
    p.data.mkdir(parents=True, exist_ok=True)
    if sys.platform != "darwin":
        print("Add this line with `crontab -e`:")
        print(f"{mm} {hh} * * {'1-5' if weekdays else '*'} cd {profile.REPO} && RADAR_HOME={profile.home()} {py} -m radar "
              f"--profile {p.name} run >> {p.log_path} 2>&1")
        return 0
    if profile.shielded():
        raise SystemExit(profile.shielded_message(profile.shielded()))
    # the label carries a short hash of the profiles folder, so two copies of the app never replace each other's job
    label = f"local.job-radar.{p.name}.{hashlib.sha1(str(profile.home()).encode()).hexdigest()[:6]}"
    plist = Path.home() / f"Library/LaunchAgents/{label}.plist"
    plist.parent.mkdir(parents=True, exist_ok=True)
    when = [{"Hour": hh, "Minute": mm} | ({"Weekday": d} if weekdays else {}) for d in (range(1, 6) if weekdays else [0])]
    plist.write_bytes(plistlib.dumps({
        "Label": label,
        "ProgramArguments": [str(py), "-m", "radar", "--profile", p.name, "run"],
        "WorkingDirectory": str(profile.REPO),
        "EnvironmentVariables": {"RADAR_HOME": str(profile.home()), "RADAR_LAUNCHD": "daily"},
        "StartCalendarInterval": when,
        "StandardOutPath": str(p.log_path), "StandardErrorPath": str(p.log_path)}))
    print(f"wrote {plist}\nturn it on with:  launchctl load {plist}\nturn it off with: launchctl unload {plist}")
    return 0


def preview_setup():
    """The setup page as a new person sees it, in a throwaway folder, with Claude stubbed and nothing scheduled."""
    import shutil
    import tempfile
    from . import setup
    tmp = tempfile.mkdtemp(prefix="radar-preview-")
    os.environ.update(RADAR_HOME=tmp, RADAR_FAKE_LLM="1", RADAR_PORT=os.environ.get("RADAR_PORT", "8790"))
    for k in profile.OWNED_KEYS:          # no real key is ever used or copied in a preview
        os.environ.pop(k, None)
    setup.PREVIEW = True
    print("Setup preview: nothing is paid or saved; close this window (or press Ctrl+C) to end it.")
    try:
        return setup_mode(open_browser=True)
    except KeyboardInterrupt:
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def setup_mode(open_browser):
    """No profile yet: serve the setup page; after setup it becomes the person's radar.
    A second double-click while a setup page runs opens that page instead of starting another."""
    import json
    import secrets
    import socket
    import tomllib
    import urllib.request
    import webbrowser
    from . import app, setup
    lock = profile.home() / ".setup.json"
    if lock.exists():
        try:
            info = json.loads(lock.read_text())
            url = f"http://127.0.0.1:{info['port']}/settings?t={info['token']}"
            with urllib.request.urlopen(f"http://127.0.0.1:{info['port']}/api/setup/status?t={info['token']}", timeout=2):
                pass
            if open_browser:
                webbrowser.open(url)
            print(f"The setup page is already open: {url}")
            return 0
        except (OSError, ValueError, KeyError):
            pass
    with open(profile.DEFAULTS, "rb") as f:
        cfg = tomllib.load(f)
    start = int(os.environ.get("RADAR_PORT") or cfg["server"]["port"])
    for port in range(start, max(start + 1, 8900)):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                break
    else:
        raise SystemExit(f"No free port from {start} to 8899. Close other Job Radar windows and try again.")
    token = secrets.token_urlsafe(24)
    cfg["server"]["port"] = setup.PORT = port       # the new profile keeps the port its setup page used
    setup.TOKEN = token
    profile.home().mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"port": port, "token": token}, f)
    try:
        app.serve(None, cfg, open_browser=open_browser, token=token)
    finally:
        lock.unlink(missing_ok=True)
    return 0


def open_page(p, cfg, con):
    """Open the page; start it here only if it is not already running (e.g. as a background service)."""
    import socket
    import webbrowser
    from . import app
    port = cfg["server"]["port"]
    refresh_agents(p, cfg)
    background = sys.platform == "darwin" and (Path.home() / f"Library/LaunchAgents/{_label(p, 'serve')}.plist").exists()
    with socket.socket() as s:
        running = s.connect_ex(("127.0.0.1", port)) == 0
    if not running and background:   # the background page is (re)starting: wait for it rather than take its port
        from .app import _answers
        running = _answers(port, 20)
    if running:
        tok = p.data / "serve_token"
        key = f"?t={tok.read_text().strip()}" if cfg["server"].get("require_key", True) and tok.exists() else ""
        webbrowser.open(f"http://127.0.0.1:{port}/{key}")
        print(f"Opened http://127.0.0.1:{port}/ (already running)")
        return 0
    app.serve(con, cfg, open_browser=True)
    return 0


def refresh_agents(p, cfg):
    """After the folder was moved or Python changed, this profile's launch agents still point at the old place
    (and carry the old folder's label): replace them with agents for this place, keeping their times."""
    import glob
    import plistlib
    import subprocess
    if sys.platform != "darwin":
        return
    for path in glob.glob(str(Path.home() / f"Library/LaunchAgents/local.job-radar.{p.name}.*.plist")):
        plist = Path(path)
        try:
            d = plistlib.loads(plist.read_bytes())
        except Exception:
            continue
        kind = "serve" if d.get("Label", "").endswith(".serve") else ""
        env_home = d.get("EnvironmentVariables", {}).get("RADAR_HOME") or ""
        current = d.get("Label") == _label(p, kind)
        same = (Path(d.get("ProgramArguments", [""])[0]).parent == Path(sys.executable).parent   # same environment (python or python3.x)
                and d.get("WorkingDirectory") == str(profile.REPO)
                and env_home == str(profile.home()))
        if current and same:
            continue
        if not current and env_home and env_home != str(profile.home()) and Path(env_home, p.name, "facts.toml").exists():
            continue                                   # another copy of the app that still exists: not ours to change
        subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
        plist.unlink(missing_ok=True)
        if kind == "serve":
            try:
                service(p, cfg, "on")
            except (Exception, SystemExit) as ex:
                print(f"Could not restart the background page ({ex}); it runs in this window instead.")
                continue
        else:
            cal = d.get("StartCalendarInterval") or [{"Hour": 8, "Minute": 0}]
            cal = cal if isinstance(cal, list) else [cal]
            argv = ["schedule", f"{cal[0].get('Hour', 8)}:{cal[0].get('Minute', 0):02d}"] + (["--weekdays"] if any("Weekday" in c for c in cal) else [])
            schedule(p, argv)
            if subprocess.run(["launchctl", "load", str(Path.home() / f"Library/LaunchAgents/{_label(p, '')}.plist")],
                              capture_output=True).returncode:
                print("Could not restart the daily search; press “Search now” on the Radar until it is set up again.")
                continue
        print(f"Updated the {'background page' if kind else 'daily search'} for this folder.")


def _label(p, kind):
    import hashlib
    return f"local.job-radar.{p.name}.{hashlib.sha1(str(profile.home()).encode()).hexdigest()[:6]}" + (f".{kind}" if kind else "")


def service(p, cfg, state):
    import plistlib
    import subprocess
    if state not in ("on", "off"):
        raise SystemExit("usage: radar [--profile NAME] service on|off")
    if sys.platform != "darwin":
        raise SystemExit("radar service uses macOS launchd; on Linux run `radar serve` under systemd or tmux instead.")
    label = _label(p, "serve")
    plist = Path.home() / f"Library/LaunchAgents/{label}.plist"
    if state == "on" and profile.shielded():
        raise SystemExit(profile.shielded_message(profile.shielded()))
    if state == "off":   # file first, job last: the job may be this very process
        from .settings import stop_agent
        print("The page is stopped and will not start at login.")
        stop_agent(label, plist)
        return 0
    subprocess.run(["launchctl", "unload", str(plist)], capture_output=True)
    plist.parent.mkdir(parents=True, exist_ok=True)
    p.data.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps({
        "Label": label,
        "ProgramArguments": [str(Path(sys.executable)), "-m", "radar", "--profile", p.name, "serve"],
        "WorkingDirectory": str(profile.REPO),
        "EnvironmentVariables": {"RADAR_HOME": str(profile.home()), "RADAR_LAUNCHD": "serve"},
        "RunAtLoad": True, "KeepAlive": True,
        "StandardOutPath": str(p.data / "serve.log"), "StandardErrorPath": str(p.data / "serve.log")}))
    if subprocess.run(["launchctl", "load", str(plist)], capture_output=True).returncode:
        plist.unlink(missing_ok=True)
        raise RuntimeError("launchctl refused the background page")
    port = cfg["server"]["port"]
    tok = p.data / "serve_token"
    key = f"?t={tok.read_text().strip()}" if cfg["server"].get("require_key", True) and tok.exists() else ""
    print(f"The page runs in the background: http://127.0.0.1:{port}/{key}\nStop it with: radar --profile {p.name} service off")
    return 0


def cli():
    sys.exit(main(sys.argv[1:]))


if __name__ == "__main__":
    cli()
