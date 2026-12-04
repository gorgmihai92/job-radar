"""Privacy guard for git: nothing from anyone's profile is ever committed or pushed.

Run by the hooks in .githooks/ (turned on with `git config core.hooksPath .githooks`; setup.command and the
job-radar skill do it). It refuses a commit, a merge or a push that:
  - adds a file from a real profile (profiles/<name>/, except the made-up profiles/example/), a key file (.env),
    a database, a document (PDF, Word, Pages, RTF, ODT), an archive, a picture (outside docs/images/), any other
    binary file (outside tests/fixtures/ and docs/images/), or, outside the example and the test fixtures, a fact,
    answers, résumé, letter or dossier file or a profile's sources/ or data/ folder;
  - adds a line that contains the name, email, phone or links of any profile on this computer, one of its keys,
    or anything shaped like an Anthropic key. "This computer" is the profiles/ folder of this checkout, of its main
    worktree, of every install recorded in git's global setting jobradar.profiles (setup.command and the job-radar
    skill record it, so a second clone used for contributing knows them too), and of RADAR_HOME.

Standard library only, and no import of the rest of the app, so it runs with any python3 the hook finds.
Usage:  python3 radar/guard.py commit     (staged changes; also run before a merge commit)
        python3 radar/guard.py push       (the commits being pushed; git gives them on stdin)
        python3 radar/guard.py tree       (every tracked file; the check on GitHub, where no profile exists, so
                                           there it can only judge files and key shapes, not names or emails)
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZERO = re.compile(r"^0+$")
ALLOWED_DIRS = ("profiles/example/", "tests/fixtures/")   # made-up data: facts, answers, résumés, sources, data
ENV_TEMPLATES = (".env.example", ".env.sample", ".env.template")
BLOCKED = [   # (rule, why, allowed in ALLOWED_DIRS)
    (re.compile(r"^profiles/(?!example/)", re.I), "a real person's profile folder", False),   # the Mac's disk ignores case
    (re.compile(r"\.(db|sqlite3?)(-journal|-wal|-shm)?$", re.I), "a database", False),
    (re.compile(r"\.(pdf|docx?|odt|pages|rtf|key|numbers|xlsx?)$", re.I),
     "a document (CVs, letters and dossiers stay out of git)", False),
    (re.compile(r"\.(zip|tar|t?gz|bz2|xz|7z|rar|dmg)$", re.I), "an archive", False),
    (re.compile(r"^(?!docs/images/).*\.(jpe?g|png|webp|heic|heif|gif|tiff?|bmp)$", re.I),
     "a photo or picture (screenshots of the made-up example profile go in docs/images/)", False),
    (re.compile(r"(^|/)(serve_token|treg_state\.json|claude-(draft|check|profile)\.json|run\.log)$"),
     "a profile's private file", False),
    (re.compile(r"(^|/)[^/]*(resume|résumé|curriculum|cover[-_ ]?letter|dossier)[^/]*\.(html?|txt|md|json)$", re.I),
     "a résumé, letter or dossier", True),
    (re.compile(r"(^|/)(facts|answers)[^/]*\.(toml|json)$"), "a fact or answers file", True),
    (re.compile(r"^(?!tests/|docs/)(.*/)?(sources|data)/"), "a profile's sources/ or data/ folder", True),
]
PERSON_FIELDS = ("name", "email", "phone")
KEY_NAMES = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "TREG_TOKEN")
KEY_RX = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")
NAME_OK_FILES = re.compile(r"^(LICENSE|AUTHORS|NOTICE|COPYING)(\.[a-z]+)?$")   # the maintainer's own name, on purpose
DIFF = ("--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/",
        "--diff-filter=ACMT")


def path_problem(path):
    """-> why this path must not be committed, or ''."""
    name = path.rsplit("/", 1)[-1]
    if name not in ENV_TEMPLATES and (name == ".env" or name.startswith(".env.") or name.endswith(".env")):
        return "a key file (.env)"
    allowed = path.startswith(ALLOWED_DIRS)
    for rx, why, ok_in_allowed in BLOCKED:
        if rx.search(path) and not (allowed and ok_in_allowed):
            return why
    return ""


def _git(*args, inp=b"", check=True):
    """git's output as text; bytes are decoded here so no line ending is changed (the line counts must hold)."""
    r = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=ROOT, capture_output=True, input=inp,
                       check=check)
    return r.stdout.decode("utf-8", "replace") if check else r.returncode


def _profile_dirs():
    homes = [ROOT / "profiles"]
    try:                                 # in a linked worktree the profiles live beside the main checkout
        common = (ROOT / _git("rev-parse", "--git-common-dir").strip()).resolve()
        homes.append(common.parent / "profiles")
    except (OSError, subprocess.CalledProcessError):
        pass
    try:                                 # the profiles of every Job Radar install on this computer (setup records them)
        homes += [Path(p).expanduser() for p in _git("config", "--get-all", "jobradar.profiles").splitlines() if p]
    except (OSError, subprocess.CalledProcessError):
        pass
    if os.environ.get("RADAR_HOME"):
        homes.append(Path(os.environ["RADAR_HOME"]).expanduser())
    seen = set()
    for h in homes:
        if h.is_dir() and h.resolve() not in seen:
            seen.add(h.resolve())
            for d in sorted(h.iterdir()):
                if d.is_dir() and d.name != "example" and not d.name.startswith("."):
                    yield d


def _repo_address():
    """'github.com/owner/repo' of this repository's origin, or ''."""
    try:
        url = _git("remote", "get-url", "origin").strip()
    except (OSError, subprocess.CalledProcessError):
        return ""
    m = re.search(r"github\.com[:/]+([^/\s]+/[^/\s]+?)(?:\.git)?$", url)
    return f"github.com/{m.group(1)}" if m else ""


def _digits(s):
    return re.sub(r"\D", "", s)


def secrets():
    """What must never appear in a committed line: [(kind, value, match)] where match is 'text', 'name' or 'digits'."""
    out = []
    repo = _repo_address()
    for d in _profile_dirs():
        who = d.name
        try:
            text = (d / "facts.toml").read_text(errors="replace")
        except OSError:
            text = ""
        person = re.search(r"(?ms)^\[person\]\s*$(.*?)(?=^\[)", text + "\n[end]")
        block = person.group(1) if person else ""
        for field in PERSON_FIELDS:
            m = re.search(rf'(?m)^{field}\s*=\s*"((?:[^"\\]|\\.)*)"', block)
            v = (m.group(1).strip() if m else "")
            if field == "phone" and len(_digits(v)) >= 8:
                out.append((f"the phone number of profile '{who}'", _digits(v)[-9:], "digits"))   # +40 711… and 0711… alike
            elif field == "name" and len(v.split()) >= 2:
                out.append((f"the name of profile '{who}'", v, "name"))
            elif field == "email" and "@" in v:
                out.append((f"the email of profile '{who}'", v, "text"))
        links = re.search(r'(?m)^links\s*=\s*\[(.*?)\]', block)
        for link in re.findall(r'"([^"]+)"', links.group(1) if links else ""):
            core = re.sub(r"^https?://(www\.)?", "", link).rstrip("/")
            if repo and repo.lower().startswith(core.lower()):
                continue                                  # the repository's own public address (its owner's GitHub)
            if len(core) >= 12 and "/" in core:          # a personal page (linkedin.com/in/…), not a bare domain
                out.append((f"a link of profile '{who}'", core, "text"))
        try:
            env = (d / ".env").read_text(errors="replace")
        except OSError:
            env = ""
        for line in env.splitlines():
            k, _, v = line.replace("export ", "", 1).partition("=")
            v = v.strip().strip('"').strip("'")
            if k.strip() in KEY_NAMES and len(v) >= 12:
                out.append((f"the {k.strip()} of profile '{who}'", v, "text"))
    return out


def line_problems(path, line, found):
    """-> the kinds of private data this added line contains."""
    low, digits = line.lower(), _digits(line)
    name_ok = bool(NAME_OK_FILES.match(path.rsplit("/", 1)[-1]))
    out = [kind for kind, v, how in found
           if (how == "digits" and v in digits) or (how == "text" and v.lower() in low)
           or (how == "name" and not name_ok and v.lower() in low)]
    if KEY_RX.search(line):
        out.append("something shaped like an Anthropic key")
    return out


HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")


def _added(diff):
    """(path, added line) pairs from a unified diff, counting each hunk's lines so no content is read as a header."""
    path, old, new = None, 0, 0
    for line in diff.split("\n"):
        if old > 0 or new > 0:                       # inside a hunk: every line is content
            if line.startswith("+"):
                new -= 1
                yield path or "?", line[1:]
            elif line.startswith("-"):
                old -= 1
            elif line.startswith("\\"):              # "\ No newline at end of file"
                pass
            else:                                    # a context line (" x", or "" with diff.suppressBlankEmpty)
                old, new = old - 1, new - 1
            continue
        if line.startswith("diff --git "):
            path = None
        elif line.startswith("+++ "):
            p = line[4:]
            if p.startswith('"') and p.endswith('"'):
                p = p[1:-1]
            path = p[2:] if p.startswith("b/") else None
        else:
            m = HUNK.match(line)
            if m:
                old = int(m.group(1)) if m.group(1) is not None else 1
                new = int(m.group(2)) if m.group(2) is not None else 1


def _diff(*spec):
    """(paths, binary paths, patch) of the files a diff adds or changes."""
    paths, binaries = [], []
    for item in _git("diff", "--numstat", "-z", *DIFF, *spec).split("\0"):
        parts = item.split("\t", 2)
        if len(parts) == 3:
            paths.append(parts[2])
            if parts[0] == "-":
                binaries.append(parts[2])
    return paths, binaries, _git("diff", "-U0", *DIFF, *spec)


def _empty_tree():
    return _git("hash-object", "-t", "tree", "--stdin").strip()


def check(paths, binaries, diff):
    """-> problems, as lines to show."""
    found = secrets()
    out = [f"  {p}: {why}" for p in paths for why in [path_problem(p)] if why]
    out += [f"  {p}: a binary file (only text belongs here; photos, documents and databases stay out)"
            for p in binaries if not p.startswith(("tests/fixtures/", "docs/images/"))]
    for p, line in _added(diff):
        for kind in line_problems(p, line, found):
            out.append(f"  {p}: a line contains {kind}")
    return list(dict.fromkeys(out))


def pushed(stdin_text):
    paths, binaries, diffs = [], [], []
    for line in stdin_text.splitlines():
        parts = line.split()
        if len(parts) != 4 or ZERO.match(parts[1]):     # a deleted branch or tag sends nothing
            continue
        local, remote = parts[1], parts[3]
        known = not ZERO.match(remote) and _git("cat-file", "-e", f"{remote}^{{commit}}", check=False) == 0
        rng = [f"{remote}..{local}"] if known else [local, "--not", "--remotes"]
        for c in _git("rev-list", *rng).split():
            parents = _git("rev-list", "--parents", "-n", "1", c).split()[1:]
            p, b, d = _diff(parents[0] if parents else _empty_tree(), c)   # a merge: what it adds to its first parent
            paths += p
            binaries += b
            diffs.append(d)
    return list(dict.fromkeys(paths)), list(dict.fromkeys(binaries)), "\n".join(diffs)


def main(argv):
    mode = argv[1] if len(argv) > 1 else "commit"
    if mode == "tree":                   # every tracked file, as if added to an empty repository
        problems = check(*_diff("--cached", _empty_tree()))
    elif mode == "push":
        problems = check(*pushed(sys.stdin.read()))
    else:
        problems = check(*_diff("--cached"))
    if problems:
        print(f"Job Radar privacy guard: this {mode} is refused. Nothing from anyone's profile goes into git.\n"
              + "\n".join(problems[:30])
              + "\nRemove these from the " + ("commits before pushing" if mode == "push"
                                               else "staged changes (git restore --staged <file>)")
              + ". Profiles stay in profiles/<name>/, which git ignores.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
