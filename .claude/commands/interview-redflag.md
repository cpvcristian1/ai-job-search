# /interview redflag - Employer warning signs, before you accept

Evaluations score how well you fit a role. This scores the other side: what it would be like to work there. It runs **before** an offer is accepted, never after.

**Argument:** `<company>`.

---

## Step 0: Same Context, Different Question

Load the archive following `/interview` Steps 0 and 1: the posting, the submitted documents, `outcome.md`, and `company_research/<company>.json` if `/apply` cached it. Respect its 30-day TTL — refresh if stale, using the same public-sources-only rules.

Then read the interview record: every stage ticked in `outcome.md`, every date. **The record of how the process was run is the evidence here.** Not the company's website, which is marketing.

## Step 1: What to Look For

Grouped by how much weight each carries. **Present every category, including "nothing found"** — silence reads as skipped.

**The process itself, from the record:**
- Rejections with no explanation across several stages, or a process that ended without telling the user anything.
- Interviews rescheduled repeatedly, or a stage promised and then never scheduled.
- The interviewer's title not matching the role being filled.
- Contact who could not answer a basic question about the team or the role.

**From what was said in the interviews:**
- Requirements that grew between stages - a role that gained a second stack halfway through.
- Vague ownership: nobody could say who the user would report to.
- Pay or scope mentioned only after the final round.
- "We are like a family here" said as a substitute for an answer about workload or on-call.

**From the written record:**
- The posting asks for a skill the team demonstrably does not use, or lists a stack that has changed in the last year of their public posts.
- `#` in the job title three levels deep - a signal that levels are contested internally.
- A posting that has been re-listed repeatedly. `python3 tools/detect_reposts.py` reports re-listings, and a role re-listed several times often means it is hard to fill, not that it is urgent.

**What is not evidence:** glassdoor reviews, blind posts, competitor gossip, or anything the user cannot trace to a source. Name the uncertainty instead of citing a forum.

## Step 2: Weigh, and Say What Is Missing

Conclude with the strongest signal, if there is one, and the strongest counter-argument to it.

Then name **what was not available.** No redflag found is not a clean bill: it usually means the process was short, the record is thin, or the user was early in it. Say which, because "nothing found" and "nothing there" are very different things to act on.

## Step 3: What To Do With It

Offer the honest options and none of the reassurance:

- If the concerns are about the process, that is a communication problem, and it is worth the user's judgement whether to proceed.
- If they are about the role's substance - unstable scope, mismatched stack, contested ownership - those usually do not improve after joining.
- If the evidence is thin, say the useful next step is one more stage of process, not a decision now.

**Never** tell the user to accept or decline, and never present a redflag as decisive when the record is one interview long. The point is to make the decision informed, not to make it.

Do not log anything to the tracker. This is a read-only assessment.