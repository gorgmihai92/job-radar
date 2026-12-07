# Contributing to Job Radar

Thank you for helping. Job Radar is used every day by real people looking for work, so the bar is simple: **a change
may add or improve, but it must not break what people rely on.** Everything below serves that.

## How a change gets in

Only the maintainer publishes to `main` directly. Everyone else, for any change (interface, behaviour, search
rules, skills, documentation), works like this:

1. Make your own branch (on this repository if you were given write access, or on your fork) and commit there.
   Never push to `main`: GitHub refuses it.
2. Push your branch and open a pull request into `main`. Fill in its checklist. Small pull requests, one subject
   each, are reviewed fastest.
3. The checks run by themselves (GitHub Actions, offline, free): the tests, the **search reference** and the
   **UI rules**, on macOS and Linux, and the **privacy check** of every file. A red check blocks the merge.
4. The maintainer reviews it. Nothing is merged without the maintainer's approval (`.github/CODEOWNERS`); a new
   push after the approval needs a new approval.
5. People get the change only when the maintainer makes a **release** (a tag such as `v0.3.0`; only the maintainer
   can create one). Merging to `main` alone reaches nobody. A published release reaches everyone's Mac **by itself
   within about a day** (automatic updates, `radar/update.py`), and anyone can go back to the previous release.

## Privacy first: nothing from anyone's profile goes into git

Many people run Job Radar from their own copy of this repository, with their CV, facts, keys and saved roles in
`profiles/<name>/`. None of it may ever reach git, whoever's it is.

- **Turn on the guard before your first commit:** `git config core.hooksPath .githooks` (`setup.command` and the
  `job-radar` skill do it). Git then refuses any commit, merge or push that adds a file from a real profile, a key
  file, a database, a document (PDF, Word…), an archive, a picture or any other binary file, a fact or answers
  file, or a line that contains the name, email, phone, links or keys of any profile on your computer.
  `radar/guard.py` lists exactly what. If you contribute from a different clone than the one you run Job Radar
  from, run `setup.command` in the one you run first (it records where your profiles are, so the guard of every
  clone on your Mac knows them), or `git config --global --add jobradar.profiles <that folder>/profiles`.
- Pictures go only in `docs/images/`, and show only the made-up example profile. Made-up résumés, letters and
  facts for tests go in `tests/fixtures/`. Anywhere else, the guard refuses them.
- Never get around it: no `git commit --no-verify`, no `git push --no-verify`, no `git add -f` of an ignored file.
  Only your own computer knows the names, emails and phones in its profiles, so only the guard there can catch
  them. GitHub checks every pull request again, but only for the kinds of files and for key shapes: by then it
  is public.
- Test data is made up (`profiles/example/`, `tests/fixtures/`): never copy a real profile, CV or posting someone
  saved into the repository, not even to reproduce a bug. Describe it, or make up a similar case.
- If personal data did reach a commit, do not push. If it was pushed, tell the maintainer at once: removing it from
  the history and asking the person to replace any key is the maintainer's job.

## What must stay true

These are the promises Job Radar makes to the people who use it. A pull request that changes one of them is a
discussion first (open an issue), not a code change.

- **Only sourced facts.** Résumés, letters, answers and fit scores use only lines from the person's fact file, each
  with a source. Nothing is invented; a line on hold (`hold = true`) stays out until the person confirms it.
- **Their data stays with them.** Profiles (`profiles/<name>/`) are never committed, uploaded or logged. Keys live
  only in the profile's `.env` and go only to their own service. What each step sends where is listed in the
  "Privacy, in detail" section of docs/DETAILS.md (and, in short, the README's privacy section); a change that sends
  anything new, or to anyone new, updates them in the same pull request.
- **It never acts for them.** No applying, sending messages, creating accounts or submitting forms.
- **No surprise costs.** No new paid call (Claude, Treg) without saying what it costs in the README's Costs table.
  One paid search at a time.
- **Going back is always possible.** Database changes only add (new tables, new columns with defaults); nothing is
  renamed or removed, so an older release still works with a newer database when someone rolls back.
- **The tests stay offline.** No network and no real Claude calls in tests (`RADAR_FAKE_LLM=1` stands in).

## Changing the search

The search is the hard rules in `radar/pipeline.py` (`rule_check`, titles, places, remote, age), the queries sent to
Treg and the free boards, the settings a new profile gets from its answers (`radar/onboard.py`,
`config_from_answers`), and the defaults in `radar/defaults.toml`.

`tests/fixtures/search_reference.json` records how all of that behaves today, on many kinds of posting. When you
change the search, `test_search_reference` fails and lists every difference, for example:

```
/rules/remote, tagged US only: "location" -> "kept"
```

- If a difference is **not** what you meant, your change broke something: fix the code.
- If it **is** what you meant, write the new reference and commit it with your change:
  `RADAR_UPDATE_REFERENCE=1 .venv/bin/python -m pytest tests`. In the pull request, say which lines changed and why.
  The reviewer reads that file's diff to see exactly what your change does to people's searches.
- A new kind of posting you want to protect: add a case to `RULE_CASES` in `tests/test_offline.py`.

## Changing the interface

- Every screen must pass the UI and UX rules in `radar/uicheck.py` (headings, one primary action per view, labels,
  names, contrast in light and dark, text size, plain words). `test_ui_rules` checks them without a browser; with
  Google Chrome installed, `.venv/bin/radar uicheck` also checks layout at phone and desktop width.
- Keep the five tabs and their names (Radar, To apply, Applied, Profile, Search) unless the change is about them.
- Put a before and after screenshot of every screen you changed in the pull request.
- Words on screen are plain and short; the skills and the README name buttons as the page does, so update them when
  a label changes.

## Run the checks yourself

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[test]"
git config core.hooksPath .githooks          # the privacy guard
.venv/bin/python -m pytest -q tests
```

Nothing here needs keys, costs money or touches a real profile. Do not run searches or packets on your own profile
to test a change unless you mean to (they are paid).

Using Claude Code to contribute is welcome: point it at this file. The skills in `.claude/skills/` are part of the
product (people's Claude follows them); change them with the same care as code.

## For the maintainer

**Release** (only from `main`, with green checks):

1. Set the new version in `pyproject.toml` and `radar/__init__.py` (`0.4.0`), and merge it.
2. `git tag -a v0.4.0 -m "v0.4.0" && git push origin v0.4.0`. The checks confirm the tag matches `pyproject.toml`.
3. `gh release create v0.4.0 --generate-notes`, and write in plain words what changes for people: the page links to
   these notes after it updates. Only a published release reaches people; a tag alone, a draft or a pre-release
   does not.

Once published, a release installs itself on every Mac that runs Job Radar (v0.4.0 or later) within about a day:
the background page checks GitHub, waits for running searches, installs the release, checks that it starts, rolls
back if not, and restarts. So **publish only what you would install on everyone's computer today**. If a release
turns out bad, publish a fixed one with a higher number (updates never go back by themselves); people can also ask
their Claude to go back to the release before.

**Protect `main` and the tags** (once, after the repository is public): `.github/rulesets/apply.sh`. It
sets two GitHub rulesets and turns on secret scanning with push protection:

- `main`: repository admins (the maintainer) push directly; everyone else needs a pull request with the code
  owner's approval and the checks "Tests (macos-latest, Python 3.13)", "Tests (ubuntu-latest, Python 3.11)" and
  "No personal data in the repository" green. No force pushes, no deletion.
- Tags: only admins create, move or delete them, so nobody else can make a new release.
- Pull requests merge as one squashed commit, and merged branches are deleted: a file added and removed inside a
  pull request never enters `main`'s history. (It stays in the contributor's branch or fork until they delete it.)

Give contributors the **Write** role (or let them work from forks), never **Admin**: admins skip these rules.
