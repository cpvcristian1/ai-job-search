# /scan - Scan public ATS boards for remote-international roles

The portal CLIs cover the aggregators. This covers companies that hire internationally and publish on an ATS with a public feed - the other half of a remote-worldwide search.

**Argument:** optional company filter (`/scan acme`).

---

## Step 0: Check the Config Exists

`ats_portals.json` must exist. If it does not, copy `ats_portals.json.example` and tell the user to fill in real Greenhouse board tokens. A token is found in the embed URL: `https://boards.greenhouse.io/embed/job_board?for=<token>`.

**Never run with an empty or example config and present the output as results.** An example token that happens to resolve is not the user's target list.

## Step 1: Run the Scanner

```
python3 tools/ats_scan.py
```

Present its output. Do not recompute, reformat into different numbers, or add a statistic it does not print. The output schema (`title`, `company`, `url`, `date`, `location`) matches the portal CLIs exactly, so `/rank` consumes it unchanged.

## Step 2: Read the Failures

A board that failed is reported per board. **A 404 means the token is wrong or the board is private** - a configuration error, not a network one. Say which boards failed and why, and offer to fix the config. Do not retry a 404 in a loop; the token will not change between attempts.

## Step 3: What To Do With the Results

Offer `/rank` on the new postings. The scanner writes nothing to `seen_jobs.json` - that file is `/scrape`'s, and mixing two writers into one append-only state file is how dedup breaks.

**Never** present a Greenhouse posting as an aggregator result, or vice versa. The user's target is both, and the channel column is what keeps them apart.

## Rules

- **Rate limiting is the scanner's job, not yours.** One request per board per run. Do not add a second pass.
- **Never** infer a `date`. The tool reports `null` when the ATS provides none; say "no date" rather than substituting a fetch timestamp.
- **Never** mark a posting as live or dead. That is `tools/check_posting_live.py`'s job, and only for a URL the user is about to apply to.
