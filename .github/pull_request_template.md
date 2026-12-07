## What this changes, and why

<!-- In plain words: what someone using Job Radar will notice. -->

## Checklist

- [ ] The checks pass (tests, search reference, UI rules, no personal data).
- [ ] No personal data anywhere in it: no real profile, CV, posting someone saved, name, email, phone or key (the guard
      was on: `git config core.hooksPath .githooks`; nothing was committed with `--no-verify` or `git add -f`).
- [ ] **Search:** no change to how the search behaves, **or** `tests/fixtures/search_reference.json` is updated and
      the lines that changed are listed here with the reason.
- [ ] **Interface:** no screen changed, **or** before and after screenshots of each changed screen are below.
- [ ] It keeps the promises in CONTRIBUTING.md: only sourced facts, data stays with the person, nothing done on their
      behalf, no new cost without the README's Costs table, tests offline.
- [ ] If it sends anything new to anyone, "Privacy, in detail" in docs/DETAILS.md (and the README's privacy part) says so.
- [ ] If a label or command changed, the README and the skills in `.claude/skills/` say the same.

## Search reference changes (if any)

<!-- Paste the lines from the failing test or the file's diff, each with why it should change. -->

## Screenshots (if any)
