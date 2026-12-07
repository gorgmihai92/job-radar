# Job Radar

[![Checks](https://github.com/gorgmihai92/job-radar/actions/workflows/checks.yml/badge.svg)](https://github.com/gorgmihai92/job-radar/actions/workflows/checks.yml) [![Release](https://img.shields.io/github/v/release/gorgmihai92/job-radar)](https://github.com/gorgmihai92/job-radar/releases/latest) [![Cognitive Centered Design Oath: signed](https://raw.githubusercontent.com/gorgmihai92/ccd-oath/main/badges/ccd-oath-signed.svg)](https://github.com/gorgmihai92/ccd-oath/blob/main/SIGNATORIES.md)

Job Radar looks for jobs for you every day, on your own Mac. It shows you a short list of roles that fit the
work you do, and for each role you pick it writes a one-page résumé and a cover letter from your own documents.
It never invents anything about you, and it never applies, sends emails or creates accounts for you: you decide
and you apply.

You set it up by talking to Claude, in plain words. No programming needed.

- **It searches** free job boards every day, and with a Treg token also company career pages and LinkedIn.
- **It sorts**: it drops the roles that cannot fit (wrong place, level, language or kind of work), and Claude
  scores the rest against your experience.
- **It writes**: for a role you save, a résumé and a letter built only from facts in your CV, LinkedIn and
  portfolio, each fact with its source, plus answers for the application form.
- **It keeps track**: what you saved, where you applied, and when to follow up.
- **It stays yours**: your documents, facts and keys stay on your Mac.

## Before you start

You need about 30 minutes, and:

1. **A Mac.**
2. **The Claude desktop app**, with a paid Claude plan (Pro or higher), from [claude.ai/download](https://claude.ai/download).
   You will use its **Code** tab, where Claude can work on your computer. It must be a session **on your Mac**,
   not in the cloud: see [Your Mac, not the cloud](#your-mac-not-the-cloud).
3. **An Anthropic account with credit**, so Job Radar can use Claude every day (a few cents a day, paid by you to
   Anthropic). Go to [console.anthropic.com](https://console.anthropic.com), create an account (it is separate
   from your Claude plan) and, in **Billing**, add credit: $5 lasts weeks. You make the key itself in setup step 5.
4. **Python 3.11 or newer.** Macs do not come with it. Go to [python.org/downloads](https://www.python.org/downloads/),
   press the big yellow **Download Python** button, open the file you downloaded and follow the installer
   (Continue, Agree, Install). If you skip this, Claude asks you to do it in setup step 3.
5. **Google Chrome**, which turns your résumé and letter into PDFs ([google.com/chrome](https://www.google.com/chrome/)).
6. **Your documents**: your CV (PDF is best; save a Word or Pages file as PDF), the link to your LinkedIn
   profile, your portfolio or website if you have one, and any other document about your work.
7. Optional, for a wider search: a **Treg** account at [treg.to](https://treg.to), with a little credit, and its
   token (on your Treg account page). Treg searches company career pages and LinkedIn, for about $0.02 a day.
   Without it, Job Radar searches only the free job boards, which list mostly remote roles.

## Set it up, step by step

### Step 1. Make a folder for Job Radar

In Finder, open your home folder (Finder menu **Go → Home**) and make a new folder named **Developer**
(**File → New Folder**).

Do not use Documents, Desktop, Downloads or iCloud Drive: macOS does not let the daily search run there.

### Step 2. Get Job Radar

1. Open the Claude desktop app and choose the **Code** tab.
2. Start a new session. When the Code tab asks which folder to work in, choose **Developer** (in your home
   folder). Everything Claude does in this session happens in that folder.
3. Write to Claude: *clone https://github.com/gorgmihai92/job-radar here*

Claude asks your permission before it runs a command: read what it says and allow it.

#### Your Mac, not the cloud

The Code tab can also run Claude in the cloud (a computer of Anthropic's, which you also reach from
claude.ai/code in a browser or from the Claude app on a phone). **Job Radar does not work there**, so when you start
a session, choose a folder on your Mac and do not choose a cloud environment:

- its page runs on the computer where Claude works, and only that computer can open it: a page started in the
  cloud cannot be opened in your browser;
- a cloud session is erased after a while, together with everything in it, your profile included;
- the daily search and the background page need macOS, so they cannot start there.

You can tell you are in the cloud when Claude mentions a container, folders that start with `/home/user` or
`/workspace`, or Linux. Then stop, close that session, and start a new one on your Mac. Claude's Job Radar
instructions also check this and tell you.

If macOS asks to install the **command line developer tools**, press **Install**, wait until it finishes (a few
minutes), then ask Claude again. Job Radar needs them to download and update itself.

When it is done, there is a **job-radar** folder inside Developer.

### Step 3. Install it and build your profile

1. Start a **new** Code session, and this time choose the **job-radar** folder (inside Developer) as its folder.
   Claude knows how to install and run Job Radar only in that folder.
2. Write: *install Job Radar and set up my profile*
3. Claude:
   - checks that Python is installed. If it is not, it asks you to install it from python.org (the big yellow
     button) and to tell it when you are done;
   - installs Job Radar on your Mac;
   - asks for your CV, LinkedIn and portfolio. Give it the file and the links. For LinkedIn, Claude opens it in
     its own browser panel, where you sign in yourself; it only reads your profile. You can also give it
     LinkedIn's PDF (on your profile: **More → Save to PDF**);
   - turns them into a list of facts about you, each with the document it came from, and has a second Claude
     check every fact;
   - asks you about anything your documents disagree on, and asks where you live, whether you want remote work,
     where you would move, your work rights, languages, the levels you want (junior, mid, senior…), the kinds of
     work you are looking for and companies to avoid;
   - shows you the kinds of work it will search for and asks for your OK; if you gave it something you wrote
     yourself (a letter, an essay, your website), also a short description of how you write, so your letters
     sound like you.

Answer in your own words. This takes 10 to 20 minutes.

### Step 4. Your Job Radar page opens

At the end, Claude starts your Job Radar page and opens it in your browser. Bookmark it: it opens again in this
browser. (Another browser asks for your private link: ask Claude *open my Job Radar*.)

The page runs in the background on your Mac. macOS shows a notice about a new login item (it may be called
Python): that is Job Radar's page, which starts again when you log in.

### Step 5. Add your keys

1. Make your Anthropic key: on [console.anthropic.com](https://console.anthropic.com), open **API keys**, press
   **Create Key**, name it "Job Radar" and copy it (it is shown only once).
2. On your Job Radar page, open **Settings** (top right), then **Keys**.
3. Paste the Anthropic key, and your Treg token if you have one, and press **Save keys**. Job Radar checks each
   key before it keeps it.

Put keys only on this page, never in a chat with Claude.

### Step 6. Choose when it searches, and search

1. Open the **Search** tab, then **How often and how many**: tick **Search for new roles every day at**, choose a
   time when your Mac is usually on (for example 08:00), and press **Save how often and how many**.
2. Open the **Profile** tab and go to **Your answers**. Under **For every application** (notice period, start
   date, salary expectations and the like), press **Add** next to each, write your answer and save it. Job Radar
   uses them word for word in application forms.
3. Go back to the **Radar** tab and press **Search now**. The first search takes a few minutes.

You are set up. From now on the search runs every day at your time, and new roles appear on the Radar.

## Using it every day

The page has five tabs:

| Tab | What you do there |
|---|---|
| **Radar** | The roles found for you, best fit first, each with why you fit and what you lack. **Save** the ones you want; **Not interested** (with a reason) teaches it what to show less. |
| **To apply** | Your saved roles. Open one and build its **packet**: the résumé and letter PDFs and answers for the form. Read and edit them, apply on the employer's site, then press **I applied**. |
| **Applied** | Where you applied, the stage (interviewing, offer, rejected…), your notes, and a reminder to follow up after 10 days. |
| **Profile** | Your facts and where each one came from, facts waiting for your OK, and your answers for forms. |
| **Search** | What it looks for, where, at what level, when it runs, and what each search found and dropped. |

**Report** (top right) shows what you spent and how many roles you saved and applied to. **Settings** holds your
keys and "Delete my profile".

A résumé or letter uses only facts from your documents. If a role asks for something your documents do not show,
the packet asks you, and leaves it out until you answer.

## Ask Claude

Open the Claude app, Code tab, in the **job-radar** folder, and ask in your own words, for example:

| You write | Claude |
|---|---|
| *open my Job Radar* | opens your page |
| *search now* | runs a search and tells you when the roles are on the Radar |
| *make a résumé and letter for* and the role's link from your page | builds the packet for that saved role |
| *update my profile with my new CV* | adds what is new to your facts |
| *update Job Radar* | moves Job Radar to the newest version and tells you what changed |
| *go back to the previous version* | if something new does not work for you |
| *stop Job Radar* | stops the page and its login item (untick the daily search first if you want it stopped too) |
| *why did the search not run?* | looks at what happened and tells you |
| *add my profile from this zip*, and the zip | brings in a profile from another Mac (see [Moving to another Mac](#moving-to-another-mac)) |

Claude runs a step that costs money only when you ask, and says roughly what it costs first.

## If something goes wrong

- **The page does not open:** ask Claude *open my Job Radar*.
- **The daily search did not run:** your Mac was off at that time (if it was asleep, macOS runs it when it
  wakes). The page says so; press **Search now**.
- **"git" or "developer tools" errors:** install the command line developer tools when macOS offers them, then
  ask Claude again.
- **Claude says Python is missing:** install Python from [python.org](https://www.python.org/downloads/), then tell
  Claude.
- **No PDFs, only pages to print:** install Google Chrome.
- **Claude talks about a container, Linux or `/home/user`, or the link to your page does not open:** that session
  runs in the cloud, not on your Mac. Start a new session in the Code tab on your Mac (see
  [Your Mac, not the cloud](#your-mac-not-the-cloud)). Whatever you set up in the cloud stays there; your zip or
  documents are still on your Mac.
- **Anything else:** tell Claude what you see, in your own words.

## What it costs

Each person pays their own costs, directly to Anthropic and Treg:

| What | Cost |
|---|---|
| Building your profile with Claude | included in your Claude plan |
| Free job boards | free |
| Search with Treg (optional) | $0.0015 per job found: about $0.02 a day for remote work, $0.05 with on-site places too; never more than $0.10 a search |
| Sorting the roles (Claude Haiku) | about $0.0025 per 10 new roles |
| A résumé and letter (Claude Sonnet) | about $0.02 per role |

The Search tab shows what a search costs before you press it, and Report shows what was spent.

## Your privacy

- Your documents, facts, keys and saved roles stay in your own folder on your Mac
  (`job-radar/profiles/<your name>/`). Nobody else sees them, including whoever told you about Job Radar.
- What leaves your Mac:
  - **Anthropic** gets your documents (when your profile is built), your facts, preferences and the job texts (to
    score roles and write packets), and the answers you type for a packet;
  - **Treg** (if you use it) gets only what to search for: kinds of work, job titles, places and levels; never
    your name, contact details, location, work rights or languages;
  - **job boards** get only the search words and region;
  - **employer sites** are opened to check that a posting is still open and to read its form.
- Your page opens only on your own Mac, through your private link.
- Job Radar cannot publish your data: its privacy guard stops any attempt to put a profile's files, name, email,
  phone, links or keys into this public repository.

The full list is in [Privacy, in detail](#privacy-in-detail).

## Updating, stopping, removing

- **Update:** ask Claude *update Job Radar*. You always get a finished, checked version (a release), never work in
  progress. Your profile is not touched.
- **Go back:** ask *go back to the previous version*. Your profile stays as it is.
- **Stop:** first untick the daily search on the Search tab (it runs on its own, even without the page), then
  ask *stop Job Radar* to stop the page.
- **Remove everything:** on the page, **Settings → This computer → Delete my profile** (your facts, documents,
  keys, saved roles and the background jobs), then move the **job-radar** folder to the Trash.

## Moving to another Mac

Your whole profile is one folder: `job-radar/profiles/<your name>/`. To take it to another Mac, or to bring in a
profile that was built for you:

1. **On the old Mac**, untick the daily search (Search tab), ask Claude *stop Job Radar*, then in Finder
   right-click your folder in `job-radar/profiles/` and choose **Compress**. Move the zip only through something
   that stays yours (AirDrop, a USB stick): it holds your CV, facts, saved roles and, if you added them, your keys.
   Never email it or put it on a shared drive.
2. **On the new Mac**, set up Job Radar with steps 1 and 2, then start a Code session in the job-radar folder.
3. Write *install Job Radar and add my profile from this zip*, and give Claude the zip. Claude installs Job Radar,
   checks the zip (only profile files, nothing else), puts it in `profiles/`, makes it readable only by you,
   checks it, and opens your page. You do not have to run any commands yourself.
4. If the page says a key is missing, add it again in **Settings → Keys**, and choose the time of the daily search
   again on the Search tab: it belongs to each Mac.
5. When everything works, delete the zip (and empty the Trash).

## Several people on one Mac

Each person can have their own profile in the same job-radar folder, with their own page, keys and saved roles.
The next person opens the folder in the Claude app, says that they share this Mac, and asks *set up my Job Radar
profile*. Keep **Settings → This
computer → Other people log in to this computer** ticked (it is on from the start), so each page opens only
through its owner's private link.

This works when you share one macOS user account. If each person has their own macOS account, each one sets up
their own copy, from step 1.

---

# For the curious

## How it works

- **A page on your Mac.** Job Radar is a small Python program. It serves a web page at http://127.0.0.1:8787/
  (the next profile gets the next free port) that only your Mac can open, through a private link that carries
  your page's key. It runs in the background as a login item.
- **The daily search.** macOS starts it at your time (a launchd job in `~/Library/LaunchAgents`). It reads free job
  boards (Himalayas, Jobicy, Remote OK, We Work Remotely; Sweden's Platsbanken if you turn it on), the public
  boards of companies you list, and, with a Treg token, Treg (career pages and LinkedIn, through Hirebase). Rules
  in code drop what cannot fit: place, level, language, kind of work, age, companies you avoid. Claude Haiku
  scores the rest against your facts.
- **Packets.** Claude Sonnet writes a one-page résumé (with your photo if you put `photo.jpg` in your profile
  folder, a headline and summary written for the role, your experience, sections such as Research, Tools or
  Projects, and essays at the end when there is room) and a cover letter in your own writing voice, only from
  your fact file. Google Chrome makes the PDFs. A letter paragraph with no fact behind it is shown struck through
  and left out.
- **Facts.** `facts.toml` lists facts about you, each with the document it came from. A fact your documents
  disagree on is held until you confirm it.
- **Claude's instructions.** What Claude does in the Code tab is written in two skills in `.claude/skills/`:
  `job-radar` (install, open, search, packet, update, go back, stop) and `job-radar-profile` (build and update
  your facts).
- **Releases.** People run published releases (`v0.3.0`…). Updating moves only forward, to the newest release;
  going back moves to the release before. The database only ever gains tables and columns, so an older release
  still reads it.

## Other ways to install

### Without Claude Code

1. Download the zip of the [latest release](https://github.com/gorgmihai92/job-radar/releases/latest), unzip it
   and move the folder to `~/Developer/job-radar` (not Documents, Desktop, Downloads or iCloud Drive).
2. Double-click **`setup.command`**. The first time it installs itself (about a minute) and opens Job Radar in your
   browser. If macOS says it cannot verify the file: press Done, open System Settings → Privacy & Security, scroll
   to Security, press **Open Anyway** next to setup.command, then double-click it again. (On macOS 14 and earlier:
   right-click it, choose Open, then Open.) If it asks for Python, install it from python.org and double-click
   again.
3. The page offers the built-in setup: upload your CV and answer the same questions (about $0.25 of your
   Anthropic credit, once).
4. Close the first `setup.command` window when your profile is built (while it is open, a double-click shows the
   setup page again). Then double-click `setup.command` any time to open your radar.

A zip copy cannot update itself: to update, Claude clones the repository next to it and moves your `profiles/`
folder across.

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
.venv/bin/radar --profile ana run        # search now (refused while another search runs; `status` says if one does)
.venv/bin/radar --profile ana packet JOB_ID     # a packet for a saved role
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
use_shell_keys = true                  # use ANTHROPIC_API_KEY / TREG_TOKEN from the environment (needed in a
                                       # script; in a terminal, false asks for them instead)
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
- **Install**: Python packages come from PyPI.

Outside the folder, Job Radar writes only its macOS jobs (`~/Library/LaunchAgents/local.job-radar.*`) and one
line in `~/.gitconfig` (`jobradar.profiles`, the path of your profiles, for the privacy guard; remove it with
`git config --global --unset-all jobradar.profiles` if you delete Job Radar).

Keys live in `profiles/<name>/.env` (readable only by you) and are sent only to their own service. Profiles are
never committed: git ignores `profiles/`, and the privacy guard in `.githooks/` (turned on by `setup.command` and
by Claude) refuses any commit, merge or push that carries a profile's files, or a line with the name, email,
phone, links or keys of any profile on that Mac. GitHub checks every change again for private files and keys.

## Files

- `profiles/<name>/facts.toml`: the fact file. `config.toml`: places, kinds of work, title words, avoid list, the
  page's port. `.env`: keys. `sources/`: your documents. `data/`: the database, packets, PDFs and the run log.
- `profiles/example/`: a made-up profile showing the format.
- `radar/defaults.toml`: shared defaults (models, prices, rules, search sizes). A profile's `config.toml` overrides them.
- `radar/`: `__main__.py` (the `radar` command), `onboard.py` (profile setup and checks), `pipeline.py` (the
  search, rules, feedback), `sources.py` (job sources), `llm.py` (Claude calls), `packet.py` (packets, questions),
  `facts.py` (fact file, résumé and letter PDFs), `app.py`, `settings.py` and `setup.py` (the page), `db.py` (the
  database), `profile.py` (profiles), `uicheck.py` (UI rules), `guard.py` (the privacy guard), `tomlw.py`
  (writes TOML).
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
- `[writing] voice` and `letter_words`: your own writing voice (a style guide made from your own writing) and the
  letter's length (default "180 to 260").
- `[standing]`: notice, start, salary, heard, sponsorship: answers used word for word.
- `[rules] card_days` / `liveness_days`: when unsaved cards leave (21 days), and how often saved roles are checked
  for a closed posting.
- `[notify] enabled` / `min_fit`: Mac notifications when a search fails or finds a 9/10 role.
- In `facts.toml`, `hold = true` keeps a line out of résumés, letters and scoring until you confirm it.
- `[server] port` and `require_key`: each profile's page has its own port, and with `require_key` it opens only
  through its private link.

## Limits

- Application forms built with script (Ashby and others) cannot be read from the page; the packet says so.
- The cards' one-line "why you fit" comes from a fast, cheap model and can overstate; packets check every claim
  against your facts.
- The daily search runs only while your Mac is on and awake at that time; otherwise the page says so.
- Made for macOS. On Linux, `radar schedule` prints the cron line to add and the rest runs from the terminal.
  Windows is not supported.
- Not for cloud sessions (Claude Code on the web, or a cloud environment in the Code tab): their page cannot be
  opened from your browser and they are erased after a while. Install it on your own Mac.
- PDFs are made with Google Chrome (headless); without it you get HTML files to print yourself.

## Contributing

Improvements are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first: you work on your own branch or fork and
open a pull request; the maintainer reviews and merges it, and people get it in the next release. Automatic
checks make sure a change does not break the search, the interface or anyone's privacy.

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
git config core.hooksPath .githooks
.venv/bin/python -m pytest
```

The tests run offline: Claude is replaced by a stand-in (`RADAR_FAKE_LLM=1`) and no network call is made.

## Licence

MIT: see [LICENSE](LICENSE). Job Radar follows [The Cognitive Centered Design Oath](https://github.com/gorgmihai92/ccd-oath).
