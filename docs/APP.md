# The app (`.opencode/dashboard/`)

A local web panel for the job search. It runs on `127.0.0.1`, serves the
repository's own data, and drives the same command specs the CLI does.

## Run it

```bash
python .opencode/dashboard/server.py
```

It opens a browser at `http://127.0.0.1:8931`. Flags: `--port N` (default
8931) and `--no-browser`. The server binds `127.0.0.1` only and has no
authentication - do not expose it.

## Screens

| Screen | What it is |
|---|---|
| **Ofertas** | Every posting in `seen_jobs.json`, with the place and whether the ad says remote. Text filter, channel filter, remote-only toggle, and a per-offer **aplicar** button that starts `/apply` on that posting. |
| **Tracker** | The CSV of applications, one row per application, with links to the generated CV and cover letter. |
| **Perfil** | The candidate's data, editable in the app: identity, languages (with level - the table that decides which postings are discarded), skills, what excites you, target sectors, deal-breakers. Saving writes the blocks into `CLAUDE.md` and `01-candidate-profile.md`, and the panel shows whether the workflow's gate is open (no `[YOUR_...]` placeholders left in the identity block). |
| **Fuentes** | The portal catalogue (`portals.json`): every source the app can read, with a switch to turn it on or off, and a **probar** button that queries the enabled sources live and shows what each one returns - without paying for a full scrape. |
| **Informe** | The generated report (`reports/application-dashboard.html`). |
| **Chat** | A progress panel: the command runs, and the agent's output streams here. The chat is not the product - it is where a run is watched. |

## The portal catalogue

`portals.json` is the list of sources: how to read each one, and how its own
field names map onto the shared offer shape (`title`, `company`, `url`,
`location`, `posted_date`, `skills`). `tools/portal_fetch.py` reads it and
normalises the results, so a board that calls its field `position` and one
that calls it `title` end up as the same offer.

```bash
python tools/portal_fetch.py -q "radar engineer" --limit 5
```

A source that fails is reported and skipped - one dead board does not stop
the others. The catalogue covers the two CLI portals (`linkedin-search`,
`freehire-search`), the public APIs (RemoteOK, Remotive, Jobicy, Himalayas,
Arbeitnow), one RSS feed (We Work Remotely) and the ATS boards
(`tools/ats_scan.py`, which owns its own board list in `ats_portals.json`).
Recent additions: Working Nomads, Landing.jobs and Hacker News Jobs (hnrss).

Boards that publish a full feed take no query, so the query is applied to
their results here: without it, a search for "radar" returns a feed of sales
roles.

## Where the data comes from

- `seen_jobs.json` - what `/scrape` and `/scan` found. Each entry keeps
  `location` (the posting's own place string) and `remote` (whether the ad
  says the role is remote), so the offer list can be filtered on both.
- `job_search_tracker.csv` - what `/apply` recorded. The `cv_file` and
  `cover_letter_file` columns point at the documents.
- `01-candidate-profile.md` - the skills, for the matched/missing chips.

## The apply loop

1. Press **aplicar** on an offer (or run `/apply <url>` from the chat).
2. The panel runs the `apply` spec headless: fit evaluation, drafter, reviewer,
   compile (`typst compile --font-path fonts`), ATS checks on the text layer,
   tracker row, archive.
3. The run's output streams into the chat panel; the tracker picks up the new
   row and the document links.

## The document endpoint

`GET /api/document?path=cv/main_acme_engineer.pdf` serves a generated
document. Only files under `cv/`, `cover_letters/`, and
`documents/applications/` are served; anything else is a 400, and a path that
tries to traverse out of them is refused as well.
