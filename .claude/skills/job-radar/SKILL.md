---
name: job-radar
description: Run Job Radar for the person from Claude on their own Mac - install or repair it, start its page on its port and open it, search for roles now, set the daily search, build an application packet, update Job Radar to the latest release (or back to the previous one), stop it, or say where their data is. Use when the person asks to install, open, start, show, update, repair or stop Job Radar, to search for jobs now, or to make a résumé and letter for a role. Building or updating their profile (facts from CV, LinkedIn, portfolio) is the job-radar-profile skill.
---

# Job Radar, run from Claude

Job Radar runs on the person's own Mac: its page lives on a port of their computer (http://127.0.0.1:8787/ for
the first person) and their data stays in this folder's `profiles/<name>/`, which git never tracks. You do the
technical steps for them; they read and decide on the page. Explain in their language, in plain words, one step at a
time. Commands run from the Job Radar folder (the one with `radar/` and `pyproject.toml`) with `.venv/bin/radar`.

## Rules that always hold

- Their data is theirs: only open the profile they name as their own (`.venv/bin/radar profiles` lists them), or one
  they are building for someone else with that person's agreement (the job-radar-profile skill says how). Never
  read another person's folder; never commit, push, upload or paste anything from `profiles/`, never
  `git add -f` an ignored file, and never skip the privacy guard (`--no-verify`).
- Keys (Anthropic API key, Treg token) are never asked for, typed or read in this chat: they add them on the page,
  Settings → Keys. If they paste one here anyway, tell them to replace it there and not to reuse the pasted one.
- Never apply, send a message, create an account or submit a form for them. The page gives them the packet; they apply.
- Anything that costs money (a search with Treg, scoring, packets) runs only when they ask; say roughly what it
  costs first, from the README's "What it costs" table.

## 0. Where you run: their Mac, not the cloud

Before anything else, `uname -s` must say `Darwin`. If it does not (a cloud session: Claude Code on the web, a
cloud environment in the Code tab, a container, paths such as `/home/user` or `/workspace`), Job Radar cannot
serve them from here: the page would answer only inside this machine, so their browser cannot open it; `service`
and the daily search need macOS; and a cloud session is erased with everything in it. Then:

- tell them so in plain words, and that they should start a new session in the Claude desktop app's Code tab on
  their Mac, in the job-radar folder (README, "Your Mac, not the cloud");
- do not put a real profile (theirs or anyone's: a zip, a CV, facts) on this machine, and do not start its page here;
- if they insist on trying it here anyway, say once more that it is erased and cannot be opened from their browser;
  run the page only with `serve` in the background, never `service` or `schedule`, and never ask for keys.

A contributor working on the code (CONTRIBUTING.md) can work anywhere: this is only about running it for a person.

## 1. Install or repair (first time, after a move, or when a command fails to start)

1. The folder must not be inside Documents, Desktop, Downloads or iCloud Drive (`pwd`): macOS keeps background jobs
   out of those, so the daily search could not run. If it is, ask them to move it (for example to
   `~/Developer/job-radar`) and to open the moved folder in Claude.
2. Python 3.11 or newer: try `python3.14`, `python3.13`, `python3.12`, `python3.11`, then `python3` (`<cmd> --version`). Do not run
   `/usr/bin/python3` when `xcode-select -p` fails: on a Mac without developer tools it opens an install dialog.
   With none, ask them to install Python from python.org (the big yellow button) and to tell you when it is done.
3. Check the install belongs to this folder (as `setup.command` does):
   `.venv/bin/python -P -c 'import os, sys, anthropic, truststore, radar; sys.exit(0 if os.path.dirname(os.path.dirname(os.path.abspath(radar.__file__))) == os.getcwd() else 1)'`.
   If that fails (first time, or the folder was moved or renamed): `rm -rf .venv && "$PY" -m venv .venv && .venv/bin/pip install -q -e .`
   (a moved `.venv` cannot be repaired in place: its scripts point at the old folder).
4. The privacy guard: `git config core.hooksPath .githooks`, and record this install's profiles for every other
   clone on this Mac: `git config --global --get-all jobradar.profiles | grep -qxF "$PWD/profiles" || git config
   --global --add jobradar.profiles "$PWD/profiles"` (git then refuses any commit or push that holds data
   from a profile on this computer; `radar/guard.py` says what and why). Never get around it (`--no-verify`).
   Do the second part in a zip copy too. Tell them once that this writes one line to `~/.gitconfig`, outside the
   Job Radar folder; it holds only a folder path and stays harmless after a profile or the folder is deleted.
5. Google Chrome makes the PDFs (`ls "/Applications/Google Chrome.app"`); without it they get pages to print.
6. Right after a fresh clone: move to the latest release (section 4, Fresh clone), then do step 3 here again, so
   they start on a released version rather than on `main`.
7. No profile of theirs yet (`.venv/bin/radar profiles`): use the job-radar-profile skill now, then come back here.

## 2. Start the page and open it

- `.venv/bin/radar --profile <name> service on`: the page runs in the background on its port, starts again when they
  log in, and restarts if it stops. The first time, tell them once that it adds a login item for Job Radar's page (macOS may list it as Python) and
  that `service off` removes it. If `service on` fails, stop and tell them why: do not run `open` then, because
  without the background page `open` serves the page in the foreground and never returns.
- Then `.venv/bin/radar --profile <name> open`: it opens their browser on the page with their private link (the page
  answers only to this computer, and with a key when `require_key` is on).
- To show it in Claude's browser pane as well, read the port from `profiles/<name>/config.toml` (`[server] port`) and
  the key from `profiles/<name>/data/serve_token` (when it exists) and open `http://127.0.0.1:<port>/?t=<key>`. Never
  print the key in the chat.
- First time on the page: Settings → Keys (Anthropic API key with a few dollars of credit; Treg token for the daily
  search across career pages and LinkedIn), Profile → Your answers, Search → How often and how many (the daily time). They do these themselves.
- `.venv/bin/radar --profile <name> check` says what is missing without spending anything.

## 3. What they can ask you for, and what to run

| They ask | You run |
|---|---|
| search now | Best: they press "Search now" on the Radar (it shows progress). From here: `.venv/bin/radar --profile <name> run >> profiles/<name>/data/run.log 2>&1` in the background (a few minutes); it is refused while another search runs (the page's, or the daily one), so a search is never paid twice: exit code 3 means it was refused, and the last line of run.log says why. Then they reload the Radar. |
| a résumé and letter for a role | Easiest on the page: save the role, then "Build packet". From here: `.venv/bin/radar --profile <name> packet <JOB_ID>` (the id is in the role's link on the page). |
| the daily search at a time | On the page: Search → How often and how many (it sets up the macOS job). |
| what happened in the last search | On the page: Search → Search history (the last 14 searches, whoever started them). `profiles/<name>/data/run.log` has only the daily ones and those you started from here. |
| stop the page | `.venv/bin/radar --profile <name> service off` |
| update their facts (new CV, LinkedIn) | the job-radar-profile skill, update mode |
| update Job Radar now | section 4 (`.venv/bin/radar update`) |
| stop automatic updates | On the page: Settings → Updates. Going back to an older release: section 4, and turn updates off there, or the next one comes back. |
| add a profile from a zip, or move to another Mac | section 6 |

## 4. Update Job Radar to the latest release

Since v0.4.0 Job Radar updates itself about once a day (the background page runs `radar/update.py`; Settings →
Updates turns it off). When they ask to update now, run `.venv/bin/radar update` from the Job Radar folder: it does
the checks below itself and says what it did (exit 0: done or already the latest; 4: this copy cannot update
itself, and it prints why; 1: the new release did not start, so it went back). Then step 9. Use the steps below
when that command does not exist yet (an install older than v0.4.0) or when it says this copy cannot update itself.

People run **published releases** (`v0.3.0`, `v0.4.0`…), never the work in progress on `main`: a release is made
only by the maintainer, after its checks pass (CONTRIBUTING.md). Their data in `profiles/` is ignored by git and is
never touched by an update or a roll-back.

**Which release is the latest:** `curl -fsS https://api.github.com/repos/gorgmihai92/job-radar/releases/latest`
gives it as `tag_name` (published, not a draft or pre-release). If that fails (a private repository, offline, a
rate limit), ask the repository itself, with the person's own git access:
`git ls-remote --tags --refs origin 'v*' | sed 's#.*refs/tags/##' | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1`
(a release's tag exists only once it is published). Call it LATEST. Use it
only if it has the form `v1.2.3` (`echo "$LATEST" | grep -qE '^v[0-9]+\.[0-9]+\.[0-9]+$'`); anything else is not a
release of Job Radar: stop and tell them to ask whoever shared Job Radar with them. No release yet: they stay as
they are; say so.

**Fresh clone** (install step 6): `git fetch --tags --force origin`, then `git checkout --detach "$LATEST"`.

**Update:**
1. No folder `.git` (they downloaded a zip): this copy cannot update itself. Offer to clone the repository into a
   new folder next to it, stop each profile's page there (`service off`), move `profiles/` across, install it
   (section 1) and start the pages again from the new folder; the old folder is deleted only when they say so.
2. `git status --porcelain --untracked-files=no`: if code files changed locally, show which and ask before going on
   (never discard them).
3. `BEFORE=$(git rev-parse HEAD)`, then `git fetch --tags --force origin`. If git asks for a password or says the
   repository is not found, check `git remote get-url origin` (it must be https://github.com/gorgmihai92/job-radar,
   a public repository that needs no sign-in); show them what it is and stop there.
4. If `git rev-parse "$LATEST^{commit}"` is `$BEFORE`: they have the latest release; say so and stop.
5. If `git symbolic-ref -q HEAD` succeeds, this copy is on a branch (installed before the first release, or a
   contributor's working copy): ask whether to move it to the release; a contributor says no. If
   `git rev-list HEAD --not --remotes --tags` lists commits, they are local work: do not move it; say so and stop.
   If this copy is not on a branch (it runs a release), an update only moves forward:
   `git merge-base --is-ancestor HEAD "$LATEST"` must succeed. If it fails, LATEST is not newer than what they
   run (a release was withdrawn, or something is wrong upstream): do not move it; say so and stop. Going back is
   only ever the roll-back below, when they ask for it.
6. `.venv/bin/radar --profile <name> status` for every profile in `.venv/bin/radar profiles`: if a search is
   running, wait until it is done (restarting the page would cut it short).
7. `git checkout --detach "$LATEST"`, then `.venv/bin/pip install -q -e .`, then section 1 step 4 (the privacy
   guard and the record of their profiles, which older installs lack).
8. Restart every profile's background page in this folder, so none keeps the old code: for each profile with a file
   `~/Library/LaunchAgents/local.job-radar.<name>.*.serve.plist`, run `.venv/bin/radar --profile <name> service on`.
   Then `.venv/bin/radar --profile <name> check`.
9. Tell them what changed in plain words, from the release notes at
   https://github.com/gorgmihai92/job-radar/releases and `git log --oneline $BEFORE..HEAD`.

**Back to the previous release** (when something new does not work for them): step 2 first. The current release is
`git describe --tags --exact-match` (none: they are not on a release, so go to LATEST). The previous one is the next
older tag in `git tag -l 'v[0-9]*' --sort=-v:refname | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$'`. Then steps 6 to 8 with
that tag. Their data stays as it is; an older release reads a newer database (CONTRIBUTING.md promises it).
Automatic updates would bring the newer release back within a day: tell them, and ask them to untick
Settings → Updates on the page until a fixed release is out (then they tick it again).

## 5. Where their data is

`.venv/bin/radar profiles` shows the folder: `facts.toml` (their facts, each with its source), `config.toml`
(places, kinds of work, search), `.env` (their keys, readable only by them), `sources/` (their documents),
`data/` (saved roles, packets, PDFs, the run log). To start over or delete everything: the page, Settings → This
computer → Delete my profile.

## 6. Bring in a profile from a zip (another Mac, or built for them)

Only their own profile, or someone else's with that person's agreement (the rules at the top). Section 0 first:
never on a cloud machine. Install first (section 1, without step 7).

1. List the zip without extracting it: `python3 -I -c 'import zipfile, sys; [print(oct(i.external_attr >> 16), i.file_size, i.filename) for i in zipfile.ZipFile(sys.argv[1]).infolist()]' "$ZIP"`.
   Go on only if every entry is a plain file or folder (mode `0o10…`, `0o4…` or `0o0` when none was recorded; no
   links `0o12…`) under one top folder `<name>/`, with no `..` and no path starting with `/`, and the folder holds
   `facts.toml` and `config.toml` (it may also hold `.env`, `sources/`, `data/`, `photo.jpg`). Finder's Compress
   adds a `__MACOSX/` folder and `.DS_Store` files: ignore them, and do not move them into `profiles/`. Anything else (code, an app, other
   folders): stop and show them what it holds. Do not open the files inside to check them; the profile's own
   commands do that.
2. `profiles/<name>` must not exist yet. If it does, ask them: keep the one here, or replace it (the old folder is
   moved aside as `profiles/<name>.old-<date>`, never deleted without their word).
3. Extract into a new empty folder outside `profiles/` (for example `mktemp -d`), with
   `python3 -I -c 'import zipfile, sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$ZIP" "$TMP"`,
   then `mv "$TMP/<name>" profiles/<name>` and `chmod -R go-rwx profiles/<name>` (only they can read it; `check`
   warns when it is not so).
4. `.venv/bin/radar profiles` lists it; `.venv/bin/radar --profile <name> check` says what is missing. If its
   `[server] port` is the port of another profile here, set it to the next free one in its `config.toml`.
5. Section 2: start the page and open it. Keys missing: they add them on the page (Settings → Keys). The daily
   search belongs to each Mac: they set its time again on the Search tab.
6. Tell them to delete the zip when it works (it holds their CV and facts, and maybe their keys), and, if the
   profile came from another Mac, to untick the daily search there and stop its page, so no search is paid twice.
