# Job Radar

A personal job radar that runs on your own computer. Every day it searches for jobs that fit the kinds of work
you do, drops the clear misfits with rules in code, has Claude score the rest, and shows you a short list of
cards. When you pick a role it builds a packet: a one-page résumé and a cover letter, both made only from a
fact file where every line has a source, plus answers to the application form. Anything it cannot back up
becomes a question for you. It never applies, emails or creates accounts for you.

Each person has their own **profile**: their facts, settings, keys and data, in `profiles/<name>/` (readable
only by their computer account). Each profile uses only its own keys, its own database and its own web page,
which opens only with that profile's key. Profiles are never committed to git.

## What you need

- macOS or Linux, Python 3.11+, Google Chrome (for PDFs; without it you get HTML files to print).
- An **Anthropic API key** (console.anthropic.com). You pay Anthropic directly.
- **Claude Code** (or the Code tab of the Claude desktop app) to build your profile with the `job-radar-profile` skill;
  without it, the built-in setup does the same with your API key (about $0.25).
- Optional: a **Treg token** (treg.to) for the daily job search across employer career pages and LinkedIn.
  Without it, the radar only reads the free public job boards of companies you list.

## Set up (no terminal needed)

1. Get the Job Radar folder (download or `git clone`) and put it in a folder of your own **outside** Documents,
   Desktop, Downloads and iCloud Drive, for example `~/Developer/job-radar`. macOS does not let background jobs open
   those folders, so the daily search could not run from there.
2. Double-click **`setup.command`** in the folder. The first time it installs itself (about a minute) and opens
   Job Radar in your browser. If macOS says it cannot verify the file: press Done, open System Settings &rarr;
   Privacy &amp; Security, scroll down to Security, press **Open Anyway** next to setup.command, then double-click it
   again. (On macOS 14 and earlier: right-click it, choose Open, then Open.) If it asks for Python, install it
   from python.org and double-click again; if macOS offers "developer tools", press Cancel.
3. **Build your profile with Claude.** Open the Job Radar folder in Claude (Claude Code, or the Code tab of the
   Claude desktop app) and ask: *"set up my Job Radar profile"*. Have your CV ready, and your LinkedIn and portfolio
   links if you have them. Claude (the `job-radar-profile` skill in `.claude/skills/`):
   - reads your CV, your own LinkedIn profile (in your signed-in browser, read only; or LinkedIn's "Save to PDF"
     export) and your portfolio site, and keeps a dated copy of each in your profile's `sources/` folder;
   - drafts your fact file, and a second Claude with a fresh context checks every line against those sources;
   - asks you about anything your documents disagree on (a line you cannot settle is held: résumés, letters and
     scoring leave it out until you confirm it);
   - asks where you are based, remote work, places you would move to, work rights, languages, levels, the kinds of
     work you want and companies to avoid, and proposes your lanes (kinds of work);
   - writes the files with `radar write-profile`. It runs on your Claude plan, not on your API key.
4. Double-click `setup.command` again: your radar opens. In **Settings**, add your **Anthropic API key**
   (console.anthropic.com &rarr; API keys, with a few dollars of credit) and a **Treg token** (treg.to) for the daily
   search, set your standing answers and the daily search time, then press **Run search now**. Never paste keys into
   a chat.

No Claude Code? The first page of Settings keeps the built-in setup (CV upload and the same questions; about $0.25
of your Anthropic credit, once).

From then on everything is in the app: **Radar**, **Rush apply**, **Saved**, **Questions**, **Lanes**, **Report**
and **Settings**. Settings changes anything later, and writes only what you change:
- **Your profile**: what your facts come from. To update them (a new CV, LinkedIn, your portfolio), ask Claude:
  *"update my Job Radar profile"*; a dated copy of the old facts is kept. The built-in rebuild is there too.
- **Your facts**: lines waiting for your OK at the top; every line with its source, folded below; remove lines.
- **Standing answers**: notice period, start date, salary and the like, used word for word.
- **Where and what you want**: places, remote, work rights, languages, levels, companies to avoid.
- **Keys**: replace your Anthropic key or Treg token (checked before saving).
- **Search**: daily search time (or Monday to Friday), background page, Treg on/off, jobs per search, fit bar.
- **This computer**: private link for shared computers; delete your profile and start over.

The page is at the address it shows (http://127.0.0.1:8787/ for the first person on a computer). Double-click
`setup.command` again any time to open it (also after moving the folder: it repairs itself).
To see the first-time experience without touching your profile: `.venv/bin/radar preview-setup`.

### With a terminal instead

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/radar init ana --cv ~/Documents/cv.pdf --extra ~/Downloads/linkedin.pdf   # asks the same questions
.venv/bin/radar --profile ana check      # facts, keys, settings, nothing spent
.venv/bin/radar --profile ana serve      # the web page
.venv/bin/radar --profile ana service on # keep the page running in the background (macOS)
.venv/bin/radar --profile ana schedule 08:00    # macOS: daily at 08:00 (--weekdays for Mon-Fri); Linux: prints a cron line
```

With only one profile, `--profile` can be left out. Several people can have profiles in one folder (each with
its own page port); the setup page is for the first profile of an install.

Without a terminal session (a script), give the answers in a TOML file:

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
use_shell_keys = false                 # true: use ANTHROPIC_API_KEY / TREG_TOKEN from the environment
```

```bash
.venv/bin/radar init ana --cv cv.pdf --answers answers.toml
```

## Using it

- **Radar**: cards best first, each with why the role exists, why you fit, gaps, and which résumé variant to use.
  Save, "I applied", or "Not interested" with a reason ("company" can also put the company on your avoid list).
  "Wrong kind of work" lowers that lane's weight; saving and applying raise it, and your latest choices are a hint
  to the scorer. Cards nobody saved leave after 21 days.
- **Rush apply**: an apply queue of your saved roles, best first: build the packet (b), open the posting (o),
  "I applied → next" (a) or skip (s). Your standing answers sit on top with copy buttons.
- **Build packet**: checks the posting is still open and which application system it uses, records the form
  fields (or takes the questions you paste), makes a one-page résumé PDF and the cover letter PDF, drafts the
  form answers with copy buttons, and lists red flags: requirements you do not meet, a posting that limits
  AI-written applications, or text in it aimed at AI tools. Only lines backed by your facts reach the PDFs; a
  letter paragraph with no fact behind it is shown struck through and left out. You can edit the letter.
- **Saved**: saved roles, and the ones you applied to with their stage (interviewing, offer, rejected…), your
  notes and a follow-up date (10 days after applying). Follow-ups due show on every tab.
- **Questions**: what the packet could not source. Answers go straight into your packets; answers that are the
  same for every application are asked once, and any answer can be kept as a fact.
- **Lanes**: edit kinds of work, their search phrases (used in the search) and weights, or add a lane.
- **Report**: spend, the funnel, each run, and the roles dropped or dismissed, each with "Bring back".
- A Mac notification tells you when a search fails or finds a 9/10 role; a banner on every tab says when a
  search failed or has not run.

## Costs (each person pays their own)

| What | Cost |
|---|---|
| `radar init` (once) | about $0.25 (Sonnet drafts the fact file, Opus checks every line) |
| Daily search (Treg/Hirebase) | $0.0015 per job returned, empty results free; at most 30 jobs ($0.045) a run with the defaults |
| Fit scoring (Claude Haiku) | about $0.002 per 10 jobs |
| Packet (Claude Sonnet) | about $0.02-0.05 per role |

The Report page shows what was actually spent.

## Privacy

Everything stays in your profile folder except what each step sends:
- **Anthropic**: your CV and documents (at `init`); your fact file, work preferences and job texts (scoring,
  packets); answers you type on the Questions page (they go into your packets).
- **Treg/Hirebase**: the search query: your lane names and descriptions, one summary line from your fact file,
  or without one your headline and job titles (never your name, contact details, location, work rights or languages), your title filter, the places you
  search, and the levels.
- Employer sites: the packet opens the job posting to check it is open and read its form.

Keys live in `profiles/<name>/.env` (readable only by you) and are sent only to their own service.

## Files

- `radar/defaults.toml`: shared defaults (models, prices, rules, search sizes). A profile's `config.toml` overrides them.
- `profiles/<name>/facts.toml`: the fact file. `profiles/<name>/config.toml`: places, lanes, title filter, avoid list.
- `profiles/example/`: a made-up profile showing the format.
- `radar/`: `onboard.py` (init), `pipeline.py` (daily run, rules, feedback), `llm.py` (Claude calls),
  `packet.py` (packets, questions), `facts.py` (fact file, résumé and letter PDFs), `app.py` (web page),
  `sources.py` (job sources), `profile.py` (profiles), `tomlw.py` (writes TOML).
- Offline tests (no network, no API calls): `.venv/bin/python tests/test_offline.py`.

Treg turns on by itself when your `.env` has `TREG_TOKEN` (set `[treg] enabled = false` in config.toml to
stop it). Without Treg, list companies under `[watchlist]` so the first run finds something.

## Settings worth knowing

In `profiles/<name>/config.toml`:
- `[rules] fit_threshold` (default 6): lower it to see more borderline roles.
- `[treg] per_query_limit` / `extra_query_limit`: more jobs per search costs more.
- `[treg] title_filter`: the job titles the search returns; `-word` excludes (also editable in Settings).
- `[standing]`: notice, start, salary, heard, sponsorship: answers used word for word (Settings, Standing answers).
- `[rules] card_days` / `liveness_days`: when unsaved cards leave, and how often saved roles are checked for a closed posting.
- `[notify] enabled` / `min_fit`: Mac notifications.
- In `facts.toml`, `hold = true` keeps a line out of résumés, letters and scoring until you confirm it.
- `[watchlist]`: free public boards (Greenhouse, Lever, Ashby) of companies you name, by the slug in their board URL.
- `[server] port`: each profile's web page has its own port and key, so several people can use one machine.

## Limits

- Application forms built with script (Ashby and others) cannot be read from the page; the packet says so.
- The cards' one-line "why you fit" comes from a fast, cheap model and can overstate; packets check every claim
  against your facts.
- Made for macOS: `setup.command`, the daily search and the background page use macOS tools. On Linux,
  `radar schedule` prints the cron line to add and the rest runs from the terminal; Windows is not supported.
- PDFs are made with Google Chrome (headless); without it you get HTML files to print yourself.
- Profiles live in `profiles/` of this folder (or `RADAR_HOME`). Install with `pip install -e .` from the clone.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
.venv/bin/python -m pytest
```

The tests run offline: Claude is replaced by a stand-in (`RADAR_FAKE_LLM=1`) and no network call is made.
Without pytest: `.venv/bin/python tests/test_offline.py`.

## Licence

MIT: see [LICENSE](LICENSE).
