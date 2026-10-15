# /titles - Job titles you are not searching for yet

Most searches plateau because the query strings stop moving, not because the candidate ran out of relevant work. A Data Analyst who has shipped pipeline tooling is also a BI Developer, an Analytics Engineer and a Data Platform Analyst, and three of those four searches were never opened.

**Argument:** optional. A focus area (`/titles data`) narrows to titles containing that word.

**This differs from `/expand`, which finds competencies.** `/expand` adds skills to `01-candidate-profile.md`. This command proposes **search terms** and changes no files.

---

## Step 0: Read the Sources of Truth

- `CLAUDE.md` and the CV in `cv/` — what the user has actually done.
- `01-candidate-profile.md` — the canonical fact list.
- `job_search_tracker.csv` — the `role` column, to see which titles have already been tried.
- `job_scraper/seen_jobs.json` — the `title` field, to see which titles have already been seen.

Never propose a title that requires a capability absent from those files. "Machine Learning Engineer" is not adjacent to a profile with no model training in it, however adjacent the wording sounds.

## Step 1: Propose, Grouped by Proximity

Four groups, in this order. Keep them separate, because the distance from the user's actual experience is the whole point of the grouping.

**Already tried, same title** — roles in the tracker that match the profile. Usually few. Say so plainly; it is useful information that the obvious title is the one already exhausted.

**One step out** — same job family, one level up or sideways. "Analytics Engineer" next to "Data Analyst". These usually need no new evidence.

**Two steps out** — adjacent domain, a genuine stretch. Name what would have to be true for the user to be credible in it, drawn from the profile, or say that nothing in the profile supports it yet. A two-steps-out title with no supporting evidence is a title to try once, carefully, not a career pivot to plan.

**Titles to drop** — searches the profile does not support, named so the user stops opening them. Two or three at most, and only ones they are likely to be running.

## Step 2: For Each Title, the Query That Would Find It

A title is not useful until it maps to something a portal can be asked for. For each of the top suggestions, give:

- the title as a portal filter value,
- one or two query strings for `search-queries.md` style keyword searches, following the vocabulary the portal skills already use,
- and the single strongest line from the CV that makes that title plausible.

Do not invent portal flags. The portal skills document their own interfaces in `.agents/skills/*/SKILL.md`; a flag that is not documented there does not exist.

## Step 3: Present, and Stop

A table: title, group, why it fits, query string. Then offer the concrete next step: add the queries to `search-queries.md` and re-run `/scrape`.

**Change nothing else.** Do not edit `search-queries.md` without being asked, do not edit the profile, do not touch the tracker. This command proposes; the user decides.

**Do not inflate the list.** Twelve titles where two are real is worse than two titles that are. If the profile genuinely only supports the obvious ones, say that is the finding.