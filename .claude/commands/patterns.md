# /patterns - Why the funnel looks the way it does

Analyse `job_search_tracker.csv` and the per-application `outcome.md` archives to answer three questions the tracker alone cannot:

1. **Which channel actually converts.** Advance rate and rejection rate per channel.
2. **Where the rejections concentrate.** By company, by sector, by month.
3. **What the real funnel was.** Not from the status column alone.

**Run the arithmetic in code. Do not compute any of these numbers yourself.** Two tools already do it correctly, and both encode rules that are easy to get wrong by hand:

```
python3 tools/analyze_patterns.py
python3 tools/detect_reposts.py
```

Present their output. Do not recompute, adjust, round differently, or add a statistic neither tool computes. If you want a number neither reports, say so rather than deriving it in conversation — a hand-computed figure carries none of the exclusions below and will be wrong.

## Step 0: Read the Output Critically

Both tools refuse to guess, and their warnings are part of the answer, not noise:

- **`skipped_unknown_status`** - rows whose status value is not in `/outcome`'s **Tracker status vocabulary**. They appear in no statistic. Say how many there are. Do not classify them yourself.
- **`rows_without_date`** - they land in month `unknown`. Do not assign them a month.
- **`low_sample`** - below the threshold, the percentages describe a handful of rows. When it fires, say plainly that the numbers do not support changing where the user applies. Do not recommend retargeting from them.

## Step 1: The Three Rules That Shape Every Number

These come from `/html-report` Step 2 and `/outcome`, and they are the reason the tools exist. Do not "fix" a number that looks odd in light of them.

- **`drafted` rows are excluded from every statistic** except the status breakdown. Nothing was sent, so a draft cannot be evidence about how a channel performs. The tool reports `drafted_excluded`; pass that number on.
- **A stage counts as reached when the current status implies it *or* an archive `outcome.md` checkbox is ticked.** Reading the status column alone structurally undercounts earlier stages: an application that interviewed and was later rejected reads as though nobody ever interviewed. That is why the funnel can look better than the tracker appears to say.
- **The rejection rate is not the Rejected/Closed bucket.** `offer_declined` is a success and `withdrawn` is the user's own decision; neither is a rejection. Interview and Offer rows are unresolved, so they are excluded from the denominator too.

## Step 2: Present

Lead with the three answers, in prose, before any table. The user is looking for a direction, not a spreadsheet.

Then:

**Channel table** — one row per channel: sent, interview rate, rejection rate. Name the best-performing channel *and* the worst, and state plainly when a channel has too few applications for its rate to mean anything.

**Rejection clusters** — the tool only lists companies with 3+ applications and more rejections than hires. Do not extend that list to companies below the threshold; one rejection is not a pattern.

**Reposts and ghosts** — from `detect_reposts.py`. A repost is not a new opportunity; say which entries are the same role coming back and how far apart. A `[same requisition id]` marker means the employer re-listed the same vacancy, which is weaker evidence of a genuinely new opening than a new id. Offer `/rank --all` only if the user wants the re-ranked version.

## Step 3: What to Conclude, and What Not To

Offer at most **two** observations, each tied to a number the tools printed. Then stop.

- **Never** recommend changing the user's target roles, or narrowing the search, on a sample this size. Say what would need to be true for that recommendation to be justified, and what evidence would settle it.
- **Never** treat a rejection as a judgement of the user's worth or of the fit framework. A rejection is one employer's decision.
- **Do** offer `/rank --all` after a profile change, and `/outcome` if rows have gone unresolved too long, because those are mechanical next steps rather than conclusions.

The point of this command is to show the user their own history. It is not a place to editorialise about their career.