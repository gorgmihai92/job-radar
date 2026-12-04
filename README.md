# Job Radar

A personal job radar that runs on your own computer. Every day it searches for jobs that fit the kinds of work
you do, drops the clear misfits with rules in code, has Claude score the rest, and shows you a short list of
cards. When you pick a role it builds a packet: a one-page résumé and a cover letter, both made only from a
fact file where every line has a source, plus answers to the application form. Anything it cannot back up
becomes a question for you. It never applies, emails or creates accounts for you.

Each person has their own **profile**: their facts, settings, keys and data, in `profiles/<name>/` (readable
only by their computer account). Each profile uses only its own keys, its own database and its own web page,
which can open only through that profile's private link (always on for profiles Claude builds). Profiles are never committed to git.

## How it works

- **A page on your own computer.** Job Radar is a small Python program. It serves a web page on your Mac only
  (http://127.0.0.1:8787/ for the first person; the next profile gets the next free port), opened through a
  private link that carries your page's key. It runs in the background as a login item, so the page is there
  whenever your Mac is on.
- **A search every day at the time you choose** (or only when you press "Search now", until you set a time).
  macOS starts it (a launchd job in `~/Library/LaunchAgents`). It reads free job boards (Himalayas, Jobicy,
  Remote OK, We Work Remotely; Sweden's Platsbanken if you turn it on) and the public boards of companies you list,
  and, with a Treg token, asks Treg for postings on career pages and LinkedIn that match your kinds of work,
  places and levels. Rules in code drop what cannot fit (wrong place, level, language or kind of work, too old, a
  company you avoid). Claude Haiku scores the rest against your facts. If your Mac was off at that time, every tab
  says the search did not run, and "Search now" runs it.
- **Cards, then packets.** You save the roles you want. For a saved role, Claude Sonnet writes a one-page résumé
  (with your photo, if you add `photo.jpg` to your profile folder, a headline and summary written for the role,
  your experience, sections such as Research, Tools or Projects after it, and essays at the end when room is left)
  and a cover letter in your own writing voice, only from your fact file. Google Chrome turns them into PDFs. You
  apply on the employer's site yourself.
- **Your facts.** `facts.toml` is a list of lines about you, each with the document it came from. Claude builds it
  from your CV, LinkedIn, portfolio and any other document, and a second Claude checks every line against them.
  A line your documents disagree on is held until you confirm it.
- **Claude in the Code tab does the technical steps.** It installs Job Radar, builds your profile, starts the
  page, runs a search or a packet when you ask, and moves you to a new release. The instructions it follows are
  the two skills in `.claude/skills/` (`job-radar` and `job-radar-profile`), part of this repository.
- **Releases.** You run a published release (`v0.3.0`…), never unfinished work. When you ask Claude to update,
  it moves you to the newest release; if something new does not work for you, it moves you back. Your profile is
  never touched by either.

## What you need

- A **Mac** (Linux works from the terminal; Windows is not supported).
- The **Claude desktop app** with a paid Claude plan, for its **Code** tab (claude.ai/download). Building your
  profile runs on your Claude plan.
- An **Anthropic API key** with a few dollars of credit (console.anthropic.com → API keys). Job Radar itself uses
  it for scoring and packets; you pay Anthropic directly, a few cents a day (see Costs).
- **Google Chrome**, to make the PDFs (without it you get pages to print).
- Optional: a **Treg token** (treg.to) for the daily search across career pages and LinkedIn. Without it, the
  radar reads only the free job boards (mostly remote roles) and the boards of companies you list.
- Python 3.11 or newer (Claude checks it and tells you what to install) and git, which comes with Apple's command
  line developer tools (macOS offers to install them the first time git is used).

## Install on a new Mac, with Claude (recommended)

You talk to Claude; it does the rest, on your own Mac. Keep your CV at hand (PDF is best: export a Word or Pages
file to PDF), your LinkedIn and portfolio links, and any other document about your work. Claude asks your
permission before it runs a command or opens a page: allow what it explains.

1. **Access.** Ask the person who shared Job Radar with you for the link. Once the repository is public, the link
   is enough: go to step 2. While it is private:
   - they invite your GitHub account; accept the invitation (in the email from GitHub);
   - make a token for git: github.com → Settings → Developer settings → Personal access tokens → Tokens
     (classic) → Generate new token (classic), with the "repo" box ticked (a fine-grained token cannot reach a
     repository you were invited to);
   - open the Terminal app and run `mkdir -p ~/Developer && git clone https://github.com/gorgmihai92/job-radar ~/Developer/job-radar`.
     If macOS offers to install the command line developer tools, accept, wait until they are installed and run
     the command again. When git asks, give your GitHub user name, and the token as the password. The Mac's
     keychain keeps it, so Claude can update Job Radar later. Then skip to step 3.
2. **Get it.** In the Claude desktop app, open the **Code** tab and choose a folder of your own outside
   Documents, Desktop, Downloads and iCloud Drive (macOS keeps background jobs out of those, so the daily search
   could not run). For example, make a folder `Developer` in your home folder and open it. Ask:
   *"clone https://github.com/gorgmihai92/job-radar here"*. If macOS offers to install the command line developer
   tools, accept, wait until they are installed, and ask Claude again.
3. **Install and build your profile.** Start a new Code session **in the new `job-radar` folder** (Claude reads
   Job Radar's instructions only there) and ask: *"install Job Radar and set up my profile"*. Claude:
   - checks Python (if it is missing, it asks you to install it from python.org and to tell it when it is done),
     installs Job Radar in the folder, turns on the privacy guard, and moves the copy to the latest release;
   - reads your CV, your LinkedIn (in Claude's own browser pane, where you sign in yourself and it only reads; or
     LinkedIn's "Save to PDF") and your portfolio, and keeps a copy of each in your profile's `sources/` folder;
   - drafts your facts and has a second Claude check every line; asks you what your documents disagree on;
   - asks where you are based, remote work, places you would move to, work rights, languages, levels, the kinds of
     work you want and companies to avoid, and writes your profile;
   - starts your page in the background and opens it in your browser through your private link (keep that tab or
     bookmark it). macOS shows a new login item for it (it may be listed as Python).
4. **On the page, yourself:** Settings → **Keys**: your Anthropic API key and Treg token (never paste keys into a
   chat). Search → **How often and how many**: the daily search time. Profile → **Your answers**: notice period,
   start date, salary and the like. Then press **Search now** on the Radar.
5. **Later**, ask *"open my Job Radar"* to open the page again. If a `setup.command` window is still open from an
   earlier try, close it first.

From then on, ask Claude for anything: *"search now"*, *"make a résumé and letter for this role"*,
*"update Job Radar"*, *"go back to the previous version"*, *"update my profile with my new CV"*,
*"stop Job Radar"*. Or use the page: it does everything except building your profile.

## Install without Claude Code

1. Get the folder (`git clone`, or the zip of the latest release from the Releases page) and put it outside
   Documents, Desktop, Downloads and iCloud Drive, for example `~/Developer/job-radar`.
2. Double-click **`setup.command`**. The first time it installs itself (about a minute) and opens Job Radar in your
   browser. If macOS says it cannot verify the file: press Done, open System Settings → Privacy & Security, scroll
   to Security, press **Open Anyway** next to setup.command, then double-click it again. (On macOS 14 and earlier:
   right-click it, choose Open, then Open.) If it asks for Python, install it from python.org and double-click
   again.
3. Settings shows two ways to build your profile: with Claude (above), or the built-in setup (upload your CV and
   answer the same questions; about $0.25 of your Anthropic credit, once).
4. Close the first `setup.command` window when your profile is built (while it is open, a double-click shows
   the setup page again). Then double-click `setup.command` any time to open your radar (also after moving the
   folder: it repairs itself).

A zip copy cannot update itself: to update, Claude clones the repository next to it and moves your `profiles/`
folder across.

### With a terminal instead

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
git config core.hooksPath .githooks                  # the privacy guard
.venv/bin/radar init ana --cv ~/Documents/cv.pdf --extra ~/Downloads/linkedin.pdf   # asks the same questions
.venv/bin/radar --profile ana check      # facts, keys, settings, nothing spent
.venv/bin/radar --profile ana service on # the page in the background (macOS; starts at login)
.venv/bin/radar --profile ana open       # open it in the browser
.venv/bin/radar --profile ana schedule 08:00    # macOS: writes the daily job and prints the launchctl line that
                                                # turns it on (the Search tab does both); Linux: prints a cron line
.venv/bin/radar --profile ana run        # search now (refused while another search runs; `status` says if one does)
.venv/bin/radar --profile ana packet JOB_ID     # a packet for a saved role
```

`.venv/bin/radar` with no command lists them all. Without a terminal session (a script), give the answers to
`init` in a TOML file:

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
use_shell_keys = true                  # use ANTHROPIC_API_KEY / TREG_TOKEN from the environment (needed in a
                                       # script; in a terminal, false asks for them instead)
```

```bash
.venv/bin/radar init ana --cv cv.pdf --answers answers.toml
```

## Several people on one Mac

Each person gets their own profile in the same folder, with their own page port, keys and database. The next
person opens the folder in Claude and asks *"set up my Job Radar profile"*. `setup.command` then asks whose radar
to open. Keep "Other people log in to this computer" ticked (Settings → This computer; it is on for profiles
Claude builds) so each page opens only through its owner's private link. All of this works within one macOS
account; people with their own macOS accounts each clone their own copy.

## Using it

Five tabs, and two quiet links at the top (Report, Settings):

- **Radar**: cards best first, each with why the role exists, why you fit, gaps, and which résumé variant to use.
  Save, or "Not interested" with a reason ("company" can also put the company on your avoid list). "Wrong kind of
  work" lowers that kind of work's weight; saving and applying raise it. Cards nobody saved leave after 21 days.
  The roles the rules dropped, and the ones you turned down, are one link away, each with "Bring back".
- **To apply**: your saved roles: packets waiting for your answer first, then ready ones, then ones to rebuild,
  then the rest, best fit first in each. Open one to build its packet: it checks the
  posting is still open and which application system it uses, reads the form fields (or takes the questions you
  paste), makes the one-page résumé and the cover letter PDFs, drafts the form answers with copy buttons, and
  lists red flags (requirements you do not meet, a posting that limits AI-written applications, text in it aimed
  at AI tools). Only lines backed by your facts reach the PDFs; a letter paragraph with no fact behind it is shown
  struck through and left out. You can edit the letter. Then "I applied".
- **Applied**: the roles you applied to, with their stage (interviewing, offer, rejected…), your notes and a
  follow-up date (10 days after applying). Follow-ups due show at the top.
- **Profile**: lines waiting for your OK, your standing answers (used word for word in forms), all your facts with
  their sources, and the documents they came from, with how to update them.
- **Search**: kinds of work and their weights, where and level, title words, how often and how many (daily time,
  Treg on or off, postings per search, lowest score to keep), and the history of the last 14 searches with why roles were
  dropped.
- **Report**: the funnel (today, 7 days, 30 days, all) and what was spent. **Settings**: your keys, who can open
  the page, and "Delete my profile".
- A Mac notification tells you when a search fails or finds a 9/10 role; a banner on every tab says when a search
  failed or has not run.

## Updating, going back, removing

- **Update:** ask Claude *"update Job Radar"*. It finds the newest published release, waits if a search is
  running, moves the folder to it, reinstalls, restarts every page in the folder and tells you what changed.
- **Go back:** *"go back to the previous version of Job Radar"*. Your data stays as it is.
- **Stop:** *"stop Job Radar"* (or `.venv/bin/radar --profile <name> service off`) removes the login item; the
  daily search is turned off on the Search tab.
- **Remove everything:** Settings → This computer → **Delete my profile** (facts, documents, keys, saved roles,
  packets, and the background jobs), then delete the folder. Setup also wrote one line to `~/.gitconfig`
  (`jobradar.profiles`, the folder's path, for the privacy guard): harmless after that, or remove it with
  `git config --global --unset-all jobradar.profiles`.

## Costs (each person pays their own)

| What | Cost |
|---|---|
| Profile with Claude in the Code tab | your Claude plan |
| Built-in setup, `radar init` (once) | about $0.25 (Sonnet drafts the fact file and your kinds of work, Opus checks every line) |
| Free job boards | free |
| Paid search (Treg/Hirebase) | $0.0015 per job returned, empty results free. With the defaults at most 15 jobs ($0.0225) a run for remote work, 30 ($0.045) when you also search on-site places; never more than $0.10 a run (`max_cost_per_run`) |
| Fit scoring (Claude Haiku) | about $0.0025 per 10 new jobs that pass the rules (at most 3 per company a run) |
| Packet (Claude Sonnet) | about $0.02 per role (more for a long posting or a rebuild) |

The figures are estimates from the prices in `radar/defaults.toml`. The Search tab shows what a search costs
before you press it, and the Report page what was actually spent. Claude runs a paid step only when you ask.

## Privacy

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
- **Install**: Python packages come from PyPI.

Outside the folder, Job Radar writes only its macOS jobs (`~/Library/LaunchAgents/local.job-radar.*`) and one
line in `~/.gitconfig` for the privacy guard. The page answers only to your own computer.

Keys live in `profiles/<name>/.env` (readable only by you) and are sent only to their own service.
Profiles are never committed: git ignores `profiles/`, and the privacy guard in `.githooks/` (turned on by
`setup.command` and by Claude) refuses any commit, merge or push that carries a profile's files, or a line with
the name, email, phone, links or keys of any profile on that Mac. The person who shared Job Radar with you never
sees your profile.

## Files

- `radar/defaults.toml`: shared defaults (models, prices, rules, search sizes). A profile's `config.toml` overrides them.
- `profiles/<name>/facts.toml`: the fact file. `profiles/<name>/config.toml`: places, kinds of work, title words,
  avoid list, the page's port. `profiles/<name>/.env`: keys. `profiles/<name>/sources/`: your documents.
  `profiles/<name>/data/`: the database, packets, PDFs and the run log.
- `profiles/example/`: a made-up profile showing the format.
- `radar/`: `__main__.py` (the `radar` command), `onboard.py` (profile setup and checks), `pipeline.py` (the
  search, rules, feedback), `sources.py` (job sources), `llm.py` (Claude calls), `packet.py` (packets, questions),
  `facts.py` (fact file, résumé and letter PDFs), `app.py`, `settings.py` and `setup.py` (the page), `db.py` (the
  database; changes only add), `profile.py` (profiles), `uicheck.py` (UI rules), `guard.py` (the privacy guard),
  `tomlw.py` (writes TOML).
- `setup.command`: the double-click installer. `.githooks/`: the privacy guard's git hooks. `.github/`: the checks
  on GitHub and the repository rules. `tests/`: offline tests and the search reference.
- `.claude/skills/`: what Claude follows to install, run and update Job Radar and to build profiles.

Profiles live in `profiles/` of this folder (or `RADAR_HOME`; outside a checkout, `~/.job-radar/profiles`).
Treg turns on by itself when your `.env` has `TREG_TOKEN` (turn it off on the Search tab). For on-site roles in
a city without Treg, list companies under `[watchlist]`.

## Settings worth knowing

In `profiles/<name>/config.toml` (most are on the Search and Settings tabs too):
- `[rules] fit_threshold` (default 6): lower it to see more borderline roles.
- `[rules] allow_locations`, `remote_any_country`, `remote_where_allowed`: which places and which remote roles
  pass. `junior_ok_for` / `junior_lanes`: where junior roles are welcome. A posting that needs a language you do
  not list in your facts is dropped.
- `[treg] per_query_limit` / `extra_query_limit`: more jobs per search costs more. `every_days` (2 halves the
  paid search's cost; the free boards still run daily), `max_cost_per_run`.
- `[sources]`: the free job boards, each on or off, and their options.
- `[writing] voice` and `letter_words`: your own writing voice (a style guide made from your own writing) and the
  letter's length (default "180 to 260").
- `[treg] title_filter`: the job titles the search returns; `-word` excludes.
- `[standing]`: notice, start, salary, heard, sponsorship: answers used word for word.
- `[rules] card_days` / `liveness_days`: when unsaved cards leave, and how often saved roles are checked for a closed posting.
- `[notify] enabled` / `min_fit`: Mac notifications.
- In `facts.toml`, `hold = true` keeps a line out of résumés, letters and scoring until you confirm it.
- `[watchlist]`: free public boards (Greenhouse, Lever, Ashby) of companies you name, by the slug in their board URL.
- `[server] port` and `require_key`: each profile's page has its own port, and with `require_key` it opens only
  through its private link.

## Limits

- Application forms built with script (Ashby and others) cannot be read from the page; the packet says so.
- The cards' one-line "why you fit" comes from a fast, cheap model and can overstate; packets check every claim
  against your facts.
- The daily search runs only while your Mac is on and awake at that time; otherwise the page says so.
- Made for macOS: `setup.command`, the daily search and the background page use macOS tools. On Linux,
  `radar schedule` prints the cron line to add and the rest runs from the terminal.
- PDFs are made with Google Chrome (headless); without it you get HTML files to print yourself.

## Development

To change Job Radar, read [CONTRIBUTING.md](CONTRIBUTING.md) first: how changes get in (a branch and a pull
request; only the maintainer merges and releases), what must stay true, and how the search reference, the UI rules
and the privacy guard keep changes from breaking the search, the interface or anyone's privacy.

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
git config core.hooksPath .githooks
.venv/bin/python -m pytest
```

The tests run offline: Claude is replaced by a stand-in (`RADAR_FAKE_LLM=1`) and no network call is made.
Without pytest: `.venv/bin/python tests/test_offline.py`.

## Licence

MIT: see [LICENSE](LICENSE).
