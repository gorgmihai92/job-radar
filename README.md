# Job Radar

[![Checks](https://github.com/gorgmihai92/job-radar/actions/workflows/checks.yml/badge.svg)](https://github.com/gorgmihai92/job-radar/actions/workflows/checks.yml) [![Release](https://img.shields.io/github/v/release/gorgmihai92/job-radar)](https://github.com/gorgmihai92/job-radar/releases/latest) [![Cognitive Centered Design Oath: signed](https://raw.githubusercontent.com/gorgmihai92/ccd-oath/main/badges/ccd-oath-signed.svg)](https://github.com/gorgmihai92/ccd-oath/blob/main/SIGNATORIES.md)

Job Radar finds jobs that fit you, every day, on your own Mac. For a job you pick, it writes a one-page résumé and
a cover letter from your own CV, and never invents anything. It never applies for you: you decide and you apply.

You set it up by talking to Claude. No programming needed.

## What you need

- **A Mac.** Job Radar runs on your own computer, not in the cloud.
- **The Claude desktop app** with a paid plan (Pro or higher), from [claude.ai/download](https://claude.ai/download).
- **An Anthropic account with $5 of credit**, at [console.anthropic.com](https://console.anthropic.com) (Billing).
  It pays for Job Radar's daily work: a few cents a day.
- **Python**, from [python.org/downloads](https://www.python.org/downloads/): press the big yellow button and install it.
- **Google Chrome**, to make the PDFs.
- **Your CV** (PDF is best) and the link to your LinkedIn profile.
- Optional: a [Treg](https://treg.to) account, to also search company career pages and LinkedIn (about $0.02 a day).

## Set it up (about 30 minutes)

1. **Make a folder.** In Finder, open your home folder (**Go → Home**) and make a folder named **Developer**.
   Not in Documents, Desktop, Downloads or iCloud: macOS blocks the daily search there.
2. **Open Claude on your Mac.** In the Claude app, open the **Code** tab, start a new session and choose the
   **Developer** folder. Choose the folder on your Mac, **not a cloud environment** (see
   [Your Mac, not the cloud](#your-mac-not-the-cloud)).
3. **Get Job Radar.** Write: *clone https://github.com/gorgmihai92/job-radar here*. Allow the commands Claude asks
   to run. If macOS offers to install "developer tools", press **Install** and wait.
4. **Install it.** Start a new Code session, this time in the **job-radar** folder, and write:
   *install Job Radar and set up my profile*. Give Claude your CV and LinkedIn link, and answer its questions
   (where you live, what work you want, and so on). Claude opens your Job Radar page at the end.
5. **Add your keys.** On [console.anthropic.com](https://console.anthropic.com), open **API keys → Create Key** and
   copy it. On your Job Radar page, open **Settings → Keys**, paste it (and your Treg token, if you have one) and
   press **Save keys**. Put keys only there, never in a chat.
6. **Choose when it searches.** On the **Search** tab, under **How often and how many**, tick the daily search, pick
   a time when your Mac is usually on, and save. Then press **Search now** on the **Radar** tab.

That is all. New roles appear on the Radar every day, and Job Radar keeps itself up to date.

### Your Mac, not the cloud

The Code tab can also run Claude in the cloud (as on claude.ai/code in a browser). **Job Radar does not work
there:** its page cannot be opened from your browser, the daily search cannot run, and the cloud session is erased
after a while, with your profile in it.

If Claude talks about a container, Linux or folders like `/home/user`, you are in the cloud. Close that session
and start a new one on your Mac.

## Every day

The page has five tabs:

- **Radar**: new roles that fit you, best first. **Save** the ones you like.
- **To apply**: your saved roles. Build the résumé and letter, apply on the employer's site, press **I applied**.
- **Applied**: where you applied, and when to follow up.
- **Profile**: the facts about you that résumés use, and your answers for application forms.
- **Search**: what it looks for, and when.

## Ask Claude

Open the Claude app, **Code** tab, in the **job-radar** folder, and write in your own words:

| You write | Claude |
|---|---|
| *open my Job Radar* | opens your page |
| *search now* | runs a search |
| *update my profile with my new CV* | adds what is new to your facts |
| *add my profile from this zip* | brings in your profile from another Mac (see below) |
| *update Job Radar* | updates it now (it also updates itself) |
| *go back to the previous version* | if something new does not work for you |
| *stop Job Radar* | stops the page |

## Updates

Job Radar updates itself, about once a day, when a new version comes out. Only finished, checked versions are
installed, and your profile is never changed. The page tells you when it updated, with a link to what changed.

To turn it off: **Settings → Updates**. Copies downloaded as a zip cannot update themselves: the page tells you when
a new version is out, and you ask Claude *update Job Radar*.

## Moving to another Mac

Your whole profile is one folder: `job-radar/profiles/<your name>/`.

1. On the old Mac: untick the daily search, ask Claude *stop Job Radar*, then in Finder right-click your profile
   folder and choose **Compress**.
2. Move the zip only by AirDrop or a USB stick: it holds your CV and maybe your keys. Never by email.
3. On the new Mac: do setup steps 1 to 3, then in the job-radar folder write *install Job Radar and add my profile
   from this zip*, and give Claude the zip.
4. Add your keys again if the page asks, set the daily search time again, and delete the zip.

## If something goes wrong

- **The page does not open:** ask Claude *open my Job Radar*.
- **The daily search did not run:** your Mac was off at that time. Press **Search now**.
- **"developer tools" errors:** install them when macOS offers, then ask Claude again.
- **No PDFs:** install Google Chrome.
- **Anything else:** tell Claude what you see, in your own words.

## What it costs

You pay Anthropic and Treg directly. Nobody else sees your bill.

| What | Cost |
|---|---|
| Building your profile | included in your Claude plan |
| Free job boards | free |
| Search with Treg (optional) | about $0.02 a day, never more than $0.10 a search |
| Sorting new roles (Claude Haiku) | about $0.0025 per 10 roles |
| A résumé and letter (Claude Sonnet) | about $0.02 each |

## Your privacy

- Your CV, facts, keys and saved roles stay on your Mac, in `job-radar/profiles/<your name>/`.
- Anthropic receives your documents and facts, to score roles and write résumés. Treg and the job boards receive
  only what to search for, never your name or contact details.
- To check for updates, Job Radar asks GitHub which version is the newest. It sends nothing about you.
- A built-in guard stops your data from ever being published to this repository.

Everything Job Radar sends, and to whom: [Privacy, in detail](docs/DETAILS.md#privacy-in-detail).

## Remove it

On the page: **Settings → This computer → Delete my profile**. Then move the **job-radar** folder to the Trash.

---

**More:** [how it works, other ways to install, settings, several people on one Mac](docs/DETAILS.md) ·
[contributing](CONTRIBUTING.md) · Licence: MIT ([LICENSE](LICENSE)). Job Radar follows
[The Cognitive Centered Design Oath](https://github.com/gorgmihai92/ccd-oath).
