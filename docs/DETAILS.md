# Job Radar in detail

For the curious, and for anyone who installs Job Radar without Claude. The [README](../README.md) is all most people
need.

## How it works

- **A page on your Mac.** Job Radar is a small Python program. It serves a web page at http://127.0.0.1:8787/
  (the next profile gets the next free port) that only your Mac can open, through a private link that carries
  your page's key. It runs in the background as a login item (macOS may list it as Python).
- **The daily search.** macOS starts it at your time (a launchd job in `~/Library/LaunchAgents`). It reads free job
  boards (Himalayas, Jobicy, Remote OK, We Work Remotely; Sweden's Platsbanken if you turn it on), the public
  boards of companies you list, and, with a Treg token, Treg (career pages and LinkedIn, through Hirebase). Rules
  in code drop what cannot fit: place, level, language, kind of work, age, companies you avoid. Claude Haiku
  scores the rest against your facts. If your Mac was asleep at that time, macOS runs it when it wakes.
- **Packets.** Claude Sonnet writes a one-page résumé (with your photo if you put `photo.jpg` in your profile
  folder) and a cover letter in your own writing voice, only from your fact file. Google Chrome makes the PDFs. A
  letter paragraph with no fact behind it is shown struck through and left out. Without Chrome you get HTML pages
  to print yourself.
- **Facts.** `facts.toml` lists facts about you, each with the document it came from. A fact your documents
  disagree on is held until you confirm it.
- **Claude's instructions.** What Claude does in the Code tab is written in two skills in `.claude/skills/`:
  `job-radar` (install, open, search, packet, update, go back, stop, bring in a profile) and `job-radar-profile`
  (build and update your facts).

## Updates and releases

People run published releases (`v0.4.0`…), never the work in progress on `main`. Only the maintainer makes a
release, after its checks pass ([CONTRIBUTING.md](../CONTRIBUTING.md)).

**Automatic updates** (`radar/update.py`, since v0.4.0). About once a day, the background page (or the daily search,
for someone who uses only that) asks GitHub for the latest release. When it is newer, it:

1. checks that this copy can be updated: it is a git clone of this repository, on a release (not on a branch),
   with no code changed by hand, and no profile in the folder turned updates off;
2. waits while a search runs in any profile of the folder;
3. moves to the release tag (`git checkout --detach vX.Y.Z`), reinstalls (`pip install -e .`), and checks that the
   new code starts; if it does not, it goes back to the version that worked and the page says so;
4. restarts the background pages on the new code, and the page shows "Job Radar updated itself to version …".

It only ever moves forward. Going back is your choice: ask Claude *go back to the previous version* (and turn
updates off in **Settings → Updates** if you want to stay there). `radar update` does the same at once;
`radar update --check` only says what it would do.

Installs from before v0.4.0 do not have it yet: ask Claude *update Job Radar* once.

The database only ever gains tables and columns, so an older release still reads it.

## Several people on one Mac

Each person can have their own profile in the same job-radar folder, with their own page, keys and saved roles.
The next person opens the folder in the Claude app, says that they share this Mac, and asks *set up my Job Radar
profile*. Keep **Settings → This computer → Other people log in to this computer** ticked (it is on from the
start), so each page opens only through its owner's private link.

This works when you share one macOS user account. If each person has their own macOS account, each one sets up
their own copy. With several profiles in one folder, the folder updates itself only while every profile allows it.

## Other ways to install

### Without Claude Code

1. Download the zip of the [latest release](https://github.com/gorgmihai92/job-radar/releases/latest), unzip it
   and move the folder to `~/Developer/job-radar` (not Documents, Desktop, Downloads or iCloud Drive).
2. Double-click **`setup.command`**. The first time it installs itself (about a minute) and opens Job Radar in your
   browser. If macOS says it cannot verify the file: press Done, open System Settings → Privacy & Security, scroll
   to Security, press **Open Anyway** next to setup.command, then double-click it again. If it asks for Python,
   install it from python.org and double-click again.
3. The page offers the built-in setup: upload your CV and answer the same questions (about $0.25 of your
   Anthropic credit, once).
4. Close the first `setup.command` window when your profile is built. Then double-click `setup.command` any time
   to open your radar.

A zip copy cannot update itself: the page says when a new version is out, and Claude moves your `profiles/` folder
into a fresh clone.

### With a terminal

```bash
git clone https://github.com/gorgmihai92/job-radar ~/Developer/job-radar && cd ~/Developer/job-radar
git checkout --detach "$(git tag -l 'v[0-9]*' --sort=-v:refname | head -1)"   # the latest release
python3 -m venv .venv && .venv/bin/pip install -e .
git config core.hooksPath .githooks                  # the privacy guard
.venv/bin/radar init ana --cv ~/Documents/cv.pdf --extra ~/Downloads/linkedin.pdf   # asks the same questions
.venv/bin/radar --profile ana check      # facts, keys, settings, nothing spent
.venv/bin/radar --profile ana service on # the page in the background (macOS; starts at login)
.venv/bin/radar --profile ana open       # open it in the browser
.venv/bin/radar --profile ana schedule 08:00    # macOS: writes the daily job and prints the launchctl line that
                                                # turns it on (the Search tab does both); Linux: prints a cron line
.venv/bin/radar --profile ana run        # search now (refused while another search runs)
.venv/bin/radar --profile ana packet JOB_ID     # a packet for a saved role
.venv/bin/radar update                   # move to the newest release now
```

`.venv/bin/radar` with no command lists them all. In a script, give the answers to `init` in a TOML file:

```toml
# answers.toml
based_in = "Lisbon, Portugal"
remote = "europe"                      # europe | worldwide | my-country | no
relocate_to = "Copenhagen, Denmark; Sweden"
work_rights = "EU"
languages = "Portuguese (native), English (C1)"
seniority = "mid, senior"              # entry, junior, mid, senior, lead, executive
interests = "design systems, research"
avoid = "Some Company; Another"
use_shell_keys = true                  # use ANTHROPIC_API_KEY / TREG_TOKEN from the environment
```

```bash
.venv/bin/radar init ana --cv cv.pdf --answers answers.toml
```

## Privacy, in detail

Everything stays in your profile folder except what each step sends:

- **Anthropic** (with your API key, or your Claude plan when Claude builds your profile): your CV and documents
  (when your profile is built); your fact file (including your name, where you are based, work rights and
  languages), work preferences, your recent saves and "not interested" reasons, and job texts (scoring); for a
  packet also your writing voice and standing answers, and answers you type.
- **Treg/Hirebase**: the search query: your kinds of work and their descriptions, one summary line from your fact
  file, or without one your headline and job titles (never your name, contact details, location, work rights or
  languages), your title words, the places you search, the levels and the date window.
- **Free job boards** (Himalayas, Jobicy, Remote OK, We Work Remotely, Platsbanken if on) and the boards of
  companies you list: only search words and region, no profile data.
- **Employer sites**: the packet opens the job posting to check it is open and read its form; every 7 days the
  daily search also opens up to 25 saved roles' postings to see which have closed.
- **Key checks**: a key you add is checked with its own service (Anthropic, Treg) before it is saved.
- **Updates**: about once a day, GitHub (api.github.com and github.com) is asked for the latest release and its
  code is downloaded; Python packages come from PyPI. Nothing about you is sent.
- **Install**: Python packages come from PyPI.

Outside the folder, Job Radar writes only its macOS jobs (`~/Library/LaunchAgents/local.job-radar.*`) and one
line in `~/.gitconfig` (`jobradar.profiles`, the path of your profiles, for the privacy guard; remove it with
`git config --global --unset-all jobradar.profiles` if you delete Job Radar).

Keys live in `profiles/<name>/.env` (readable only by you) and are sent only to their own service. Profiles are
never committed: git ignores `profiles/`, and the privacy guard in `.githooks/` (turned on by `setup.command`, by
Claude and by every update) refuses any commit, merge or push that carries a profile's files, or a line with the
name, email, phone, links or keys of any profile on that Mac. GitHub checks every change again for private files
and keys.

## Files

- `profiles/<name>/facts.toml`: the fact file. `config.toml`: places, kinds of work, title words, avoid list, the
  page's port. `.env`: keys. `sources/`: your documents. `data/`: the database, packets, PDFs and the run log.
- `profiles/.update.json`: when the folder last checked for updates, and what it did.
- `profiles/example/`: a made-up profile showing the format.
- `radar/defaults.toml`: shared defaults (models, prices, rules, search sizes). A profile's `config.toml` overrides them.
- `radar/`: `__main__.py` (the `radar` command), `onboard.py` (profile setup and checks), `pipeline.py` (the
  search, rules, feedback), `sources.py` (job sources), `llm.py` (Claude calls), `packet.py` (packets, questions),
  `facts.py` (fact file, résumé and letter PDFs), `app.py`, `settings.py` and `setup.py` (the page), `db.py` (the
  database), `profile.py` (profiles), `update.py` (automatic updates), `uicheck.py` (UI rules), `guard.py` (the
  privacy guard), `tomlw.py` (writes TOML).
- `setup.command`: the double-click installer. `.githooks/`: the privacy guard's git hooks. `.github/`: the checks
  on GitHub and the repository rules. `tests/`: offline tests and the search reference.
- `.claude/skills/`: what Claude follows to install, run and update Job Radar and to build profiles.

Profiles live in `profiles/` of this folder (or `RADAR_HOME`; outside a checkout, `~/.job-radar/profiles`).

## Settings worth knowing

In `profiles/<name>/config.toml` (most are on the Search and Settings tabs too):

- `[rules] fit_threshold` (default 6): lower it to see more borderline roles.
- `[rules] allow_locations`, `remote_any_country`, `remote_where_allowed`: which places and which remote roles
  pass. `junior_ok_for` / `junior_lanes`: where junior roles are welcome. A posting that needs a language you do
  not list in your facts is dropped.
- `[treg] per_query_limit` / `extra_query_limit`: more jobs per search costs more. `every_days` (2 halves the
  paid search's cost; the free boards still run daily), `max_cost_per_run`, `title_filter` (the job titles the
  search returns; `-word` excludes). Treg turns on by itself when `.env` has `TREG_TOKEN`.
- `[sources]`: the free job boards, each on or off, and their options. `[watchlist]`: the public boards
  (Greenhouse, Lever, Ashby) of companies you name, by the slug in their board URL.
- `[writing] voice` and `letter_words`: your own writing voice and the letter's length (default "180 to 260").
- `[standing]`: notice, start, salary, heard, sponsorship: answers used word for word.
- `[rules] card_days` / `liveness_days`: when unsaved cards leave (21 days), and how often saved roles are checked
  for a closed posting.
- `[notify] enabled` / `min_fit`: Mac notifications when a search fails or finds a 9/10 role.
- `[update] auto` (default true): automatic updates (Settings → Updates).
- In `facts.toml`, `hold = true` keeps a line out of résumés, letters and scoring until you confirm it.
- `[server] port` and `require_key`: each profile's page has its own port, and with `require_key` it opens only
  through its private link.

## Limits

- Application forms built with script (Ashby and others) cannot be read from the page; the packet says so.
- The cards' one-line "why you fit" comes from a fast, cheap model and can overstate; packets check every claim
  against your facts.
- The daily search runs only while your Mac is on and awake at that time; otherwise the page says so.
- Made for macOS. On Linux, `radar schedule` prints the cron line to add, the rest runs from the terminal, and
  updates are by hand (`radar update`). Windows is not supported.
- Not for cloud sessions (Claude Code on the web, or a cloud environment in the Code tab): their page cannot be
  opened from your browser and they are erased after a while.

## Contributing

Improvements are welcome. Read [CONTRIBUTING.md](../CONTRIBUTING.md) first.

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
git config core.hooksPath .githooks
.venv/bin/python -m pytest
```

The tests run offline: Claude is replaced by a stand-in (`RADAR_FAKE_LLM=1`) and no network call is made.
