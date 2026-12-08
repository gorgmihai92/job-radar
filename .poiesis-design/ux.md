# UX

The main tasks of Job Radar, walked by `poiesis-ux:ux-tester`. Rules: the `ux` skill's `rules.md`; decisions here
override them.

## Run
The app runs already as a macOS service: open http://localhost:8787 (Python stdlib server, `radar/app.py`; pages
are HTML built as strings in `radar/app.py`, `radar/settings.py`, `radar/setup.py`). Restart after a code change:
`launchctl kickstart -k gui/$(id -u)/local.job-radar.george.d59e21.serve`.

The profile is real (one person, George). A tester must not: press "Search now" (it spends money on Treg and
Claude), build a packet (it calls Claude), mark a role applied or not interested, save keys, delete anything, or
submit any form that changes data. Read the screens, open menus, folds and links, and use the keyboard. Where a
step would change data, judge it from the code instead.

Screens: Radar `/`, To apply `/rush`, a role `/job/<id>` (a saved one: `/job/091ac716e6d16793`; an applied one:
`/job/fd3b3f0ae7da8da4`), Applied `/applied`, Profile `/profile`, Search `/search`, Report `/report`,
Settings `/settings`.

## Tasks

1. **See what is new today.** Start: Radar, the morning after the daily search. Steps: read what the last search
   found and whether it worked. Outcome: within a glance, how many new roles, the best fits first, and any problem
   that needs action, said once, in plain words.
2. **Judge a role and keep or drop it.** Start: Radar with open roles. Steps: read a role's fit and why; save it,
   or mark it not interested; undo. Outcome: one obvious next action per role; the row leaves the list in place
   with one undo, not a stack of notices.
3. **Search now.** Start: any screen. Steps: find where a search starts, what it costs and how long it takes,
   start it, follow it. Outcome: the control is easy to find, its cost is honest, progress shows without a refresh,
   and old problems leave when a new search starts.
4. **Apply to a saved role.** Start: To apply. Steps: open the first saved role, build its packet (résumé and
   letter), check its lines, open the posting, mark it applied. Outcome: one clear path, one primary action per
   step, the documents easy to find and download.
5. **Follow up.** Start: Applied, with follow-ups due. Steps: find the ones due, record a reply or a stage.
   Outcome: due ones first; recording a stage is one step with undo.
6. **Check and fix my facts.** Start: Profile. Steps: find a fact used in résumés, edit it, confirm a held fact,
   answer a standing question. Outcome: the facts that matter are easy to find; edits save in place.
7. **Change what to look for.** Start: Search. Steps: change a kind of work, the places, the daily time.
   Outcome: each setting says what it changes and from when.
8. **See how the search is doing.** Start: Report. Steps: read fit over time, sources, costs. Outcome: the
   numbers that matter first, each with what it means.
9. **Keys and updates.** Start: Settings. Steps: see whether keys are set, replace one, see the version.
   Outcome: the state of each key and update in one line each.

## Decisions
None yet.
