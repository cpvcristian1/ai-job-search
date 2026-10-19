# Search Queries for Job Scraper

<!-- SETUP: Customize these queries based on your skills, target roles, and the
     regions you can legally work in. -->

## Installed portal CLIs (primary for `/scrape`)

`/scrape` discovers every portal skill under `.agents/skills/*/SKILL.md` and
runs its CLI first. Two country-agnostic CLIs ship with the repo:

- **`linkedin-search`** - LinkedIn's public job listings. Takes the location
  as an explicit flag, so `-l "Remote"` covers remote postings worldwide.
- **`freehire-search`** - the freehire.me aggregator's public REST API.
  Tech-focused (software, data, engineering, DevOps) and multi-market via
  facet flags (`--remote`, `--region`, `--country`). Results come back
  structured, with skills, seniority, and category per posting.

Both take `--format json` and need no API key. Any skill you add with
`/add-portal` is discovered the same way - you do **not** need a matching
`site:` line below for a CLI to run.

**ATS boards (`/scan`)** are the third source: companies that hire
internationally publish on Greenhouse, Lever, Ashby, Workday, SmartRecruiters,
or Workable, and `/scan` reads their public feeds. Configure the boards in
`ats_portals.json`; the scanner writes postings with the same schema as the
portal CLIs, so `/rank` and the dashboard consume them unchanged.

The `site:` query templates in this file are the **WebSearch fallback** - for
job boards with no CLI, for company career pages, and when a CLI fails.

## Language scope

Write every query category in every language listed in your CLAUDE.md
Languages table (typically 1-2, sometimes more). Whether an offer can be
worked at all is decided by the language the ad itself is written in: a
posting written in a language **not** on your table is **discarded**, even
when the role never demands that language on the job - the one exception is
an explicit `CV language:` line in CLAUDE.md, which overrides the table.
`04-job-evaluation.md`'s Language Gate is the single source of truth for this
rule (its primary check is the ad's own language; its secondary check is
languages required by the role). Translate each category's keywords rather
than machine-translating word-for-word (e.g. "Frontend Developer" ->
"Desarrollador Frontend", not a literal word-for-word translation) if you work
in more than one language.

## Search sites

- **linkedin.com/jobs** - also covered by the `linkedin-search` CLI
- **freehire.me** - also covered by the `freehire-search` CLI
- **Company career pages** - the employer's own ATS posting is the best
  source: aggregators drop the requisition ID and the seniority level
- **[YOUR_JOB_BOARD]** - a board specific to your market (add it with
  `/add-portal`)

## Query Categories

Queries are grouped by priority. Write **each category in every language from
your Languages table** (see Language scope above).

**Organize by function, not job title.** The same underlying work carries
different titles across companies and markets (a "Data Scientist" role at one
employer may be posted as "Insights Analyst" or "Data Consultant" at another).
Name each priority category after the function it covers, and list several
plausible job titles as query variants within that category rather than
betting an entire priority tier on one exact title string.

### Priority 1: [YOUR_PRIMARY_ROLE_TYPE]

These match your strongest and most desired career direction.

```
site:linkedin.com/jobs "[YOUR_PRIMARY_JOB_TITLE_1]" remote
site:linkedin.com/jobs "[YOUR_PRIMARY_JOB_TITLE_2]" remote
site:linkedin.com/jobs "[YOUR_KEY_SKILL]" remote
```

### Priority 2: [YOUR_DOMAIN_EXPERTISE]

These match your domain expertise.

```
site:linkedin.com/jobs "[YOUR_DOMAIN_KEYWORD_1]" remote
site:linkedin.com/jobs "[YOUR_DOMAIN_KEYWORD_2]" remote
```

### Priority 3: [YOUR_ADJACENT_ROLE_TYPE]

Adjacent roles you could pivot into.

```
site:linkedin.com/jobs "[YOUR_ADJACENT_TITLE_1]" remote
site:linkedin.com/jobs "[YOUR_ADJACENT_TITLE_2]" remote
```

### Priority 4: Broader Technical / Consulting

Wider net for general technical roles.

```
site:linkedin.com/jobs "[YOUR_KEY_SKILL]" developer remote
site:linkedin.com/jobs "technical consultant" "[YOUR_DOMAIN]" remote
```

## Remote filter

The target is **remote work, worldwide**. Two rules:

1. **A posting is remote when the ad says so** - in the location field
   ("Remote", "Remote - Worldwide", "Anywhere", "Remote, Europe") or in the
   body ("fully remote", "work from anywhere", "distributed team"). A role
   that lists a single office city and no remote wording is **not** remote,
   however attractive it is.
2. **A remote posting may still be geo-restricted** - "Remote (US only)",
   "Remote - EMEA", "Remote, must be in Germany". Record the restriction in
   the offer's location and filter it out when it excludes you. Do not treat
   "Remote" as "Remote, anywhere on Earth".

When the CLI supports it, ask for remote postings directly
(`linkedin-search -l "Remote"`, `freehire-search --remote`); the client-side
check above is what catches the ones the portal mislabels.

## Language Filter

Your working languages and levels are in CLAUDE.md's Languages table. When
filtering scraped results, apply `04-job-evaluation.md`'s Language Gate. Its
**primary** check is the language the ad is written in: a posting written in
a language not on your table is `FAIL - discarded, no scoring and no
drafting`, whether or not the role requires that language, unless an explicit
`CV language:` line in CLAUDE.md overrides the table; a posting written in a
language on your table is a PASS, and the CV and cover letter are written in
that language. Its **secondary** check covers languages the role demands as a
job condition: one you haven't declared at all is still excluded; a *higher
level* than you declared in a language you *do* work in is not excluded - flag
it clearly instead (see `job-scraper/SKILL.md`'s Step 3 "Quick Fit Assessment"
for how the flag surfaces in `/scrape` output).

## Date Filter

Only include jobs posted within the last 14 days, or with an application
deadline that has not yet passed. If a posting date cannot be determined,
include it but flag as "date unknown".

## Adapting Queries

If the user specifies a focus area, select queries from the matching category
and also generate 2-3 custom queries for that focus. For example:

- "/scrape [focus_area]" -> relevant category queries + custom focus-specific queries
