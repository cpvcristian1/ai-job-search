# /calibrate - Do the scores predict anything?

`/rank` scores every posting it sees. This asks the one question that matters about those scores: when it scored something highly, did that turn out to matter?

**Argument:** none. Everything is read from files this repo already maintains.

**This command reports. It never writes, and it never changes scoring weights.** Fitting weights to the handful of applications in one search is overfitting, and the overfit is invisible. That is the failure this command exists to expose, not to commit.

---

## Step 0: Run the Tool

```
python3 tools/calibrate_scores.py
```

It joins `job_scraper/seen_jobs.json` (`rank_score`) against `job_search_tracker.csv` (what happened), matching on company + role with the same fuzzy, folded, punctuation-stripped match `/html-report` uses. Postings were ranked but never applied to are expected and counted separately: `/rank` ranks far more than it applies to.

Present its output. Do not recompute the correlation yourself and do not add a statistic it does not print — a hand-computed version drops the `drafted` exclusion and the minimum-role-length rule, so it will not agree with the tool.

## Step 1: The Refusal Is the Answer Most of the Time

Below 15 scored applications the tool withholds every statistic and says why. **When that happens, do not supply a statistic of your own to fill the gap.** Report what it did print:

- How many scored applications joined to an outcome.
- How many had no stored score (counted, never guessed).
- The descriptive counts per `rank_verdict` — explicitly labelled as counts, not a verdict.

Then say plainly that the sample cannot support a conclusion about the scoring yet, and stop. The user asked a question about their search history; the honest answer is that there is not enough of it.

## Step 2: Reading a Real Result

With enough data the tool prints a correlation, a top-third band and a bottom-third band.

- **Top band converting worse than the bottom band** means the scoring is not tracking reality. That is a fact about the scoring, not about the user. The useful next step is checking whether scores are being assigned consistently at all — reread a few `/rank` outputs and see whether two postings given different scores deserve different scores. Changing weights is the wrong first move.
- **Top band converting better** is direction, not proof, and the tool says so at that sample size. Do not upgrade it into a recommendation.

## Step 3: What Not To Do

- **Never** recommend the user stop applying to the roles the framework rates highly. The sample is one search, in one market, at one point in a career.
- **Never** treat a low advance rate as evidence the user should change sectors. `/patterns` shows rejection clusters by company and sector; that is the place to read the market's answer, and even there the low-sample warning applies.
- **Never** rewrite scoring weights, thresholds, or the `04-job-evaluation.md` framework as an output of this command. If the user wants the scoring changed, that is a deliberate edit to the framework, made with them, not a side effect of reading a report.

The output is a diagnostic on the scoring. If it disagrees with the scoring, the scoring is what gets examined — not the user, and not the market.