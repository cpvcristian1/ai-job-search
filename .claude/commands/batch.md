# /batch - Score many postings, resumable

`/rank` handles a handful in one conversation. This handles a queue, and survives being interrupted.

**Argument:** optional limit or focus (`/batch 20`, `/batch data engineering`).

**Concurrency default: 4.** Run up to 4 items in parallel unless the user asks for fewer, and never more than 4. Each item is a full `opencode run` with its own context window, and the cap exists because more workers means more rate-limit failures, not more throughput.

---

## Step 0: Build the Queue

```
python3 tools/batch_state.py init --limit 20
python3 tools/batch_state.py status
```

The queue lives in `job_scraper/batch_state.tsv` and keys every item by its `seen_jobs.json` key, so nothing has to be re-derived later. Re-running `init` extends the queue and **never** rebuilds it: finished items stay finished.

**Tell the user the queue length before starting.** A 40-item batch is hours of API quota, and finding that out afterwards is the bad way round.

---

## Step 1: The Loop

**Profile Gate first:** apply the **Profile Gate** in Step 0 of `.claude/skills/job-application-assistant/SKILL.md` before any profile-dependent output - if it fails, stop and send the user to `/setup`.

One item per turn, and the sequence is fixed:

```
python3 tools/batch_state.py next          # claim
... score the posting, write the result ...
python3 tools/batch_state.py finish <key> --outcome scored|skipped|failed --note "<reason>"
```

`next` returns the claimed item's `key`, `title`, `company` and `url`. **Score exactly that item.** Scoring a different posting and marking this one done is the failure mode that quietly corrupts a batch.

Outcomes:

- `scored` - a score and verdict were written to `seen_jobs.json`.
- `skipped` - deliberately not scored: already known, outside focus, deadline passed. Put the reason in `--note`, since it is the only record.
- `failed` - the attempt failed: fetch error, model timeout, parse failure. Record it and move on. **Never mark something `scored` that was not scored.**

A claim older than 30 minutes is treated as interrupted and handed out again on the next `next`. That is deliberate: a crash mid-item must not wedge the queue.

## Step 2: Write Scores in Batches, Not Per Item

Buffer the scores and apply them with the existing writer rather than re-emitting the whole state file each time:

```
python3 tools/rank_state.py apply --results results.json
```

`/rank`'s Step 4 rule still governs: never re-emit the entire `seen_jobs.json` per item. That is the token cost this command exists to avoid, and per-item rewrites reintroduce it.

## Step 3: Report and Stop Conditions

Report after every ten items, not every item: how many scored, how many skipped with reasons, how many failed.

Stop the whole run when:

- `next` returns nothing, or
- more than a third of the attempted items failed, or
- the same item fails twice.

On a stop, say which condition fired and what `status` shows. **Do not retry a failing item in a loop** — a parse error or a dead URL will fail identically next time, and a loop over it burns quota to produce the same line.

## Rules

- **Concurrency defaults to 4, and 4 is the cap.** Above that, failures dominate.
- **Never fabricate a score** for an item whose posting could not be fetched. That is `failed`, not `skipped`.
- **Never** edit `batch_state.tsv` by hand to mark something done. The file is the record; a hand edit is indistinguishable from a real completion.
- The `note` field is prose and must never contain a tab or a newline: it is a TSV column.
- Present the ranked shortlist at the end through `/rank`'s own reporting rules, so `/batch` and `/rank` cannot describe the same numbers differently.