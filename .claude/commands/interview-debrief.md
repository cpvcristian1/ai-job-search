# /interview debrief - Close the gaps, and guess the next round

After an interview the notes are the only thing left of it. This turns them into two things: what to fix, and what is likely coming next.

**Argument:** `<company>`.

---

## Step 0: Collect Before Advising

1. Load the archive (`job_posting.md`, the submitted `cv_draft.tex` / `cover_letter.tex`, `outcome.md`) following `/interview` Steps 0 and 1.
2. Ask what happened, and ask for it **verbatim where the user remembers it**. Exact wording of their own answer to a question is the highest-value input, and paraphrase loses the part that was wrong.
3. Collect: questions asked, which stage it was, who interviewed, what the user answered, what was said about the role or the team, and any explicit feedback.

Then tick the stage checkbox in `outcome.md` for the stage that just happened, and log the date. `/outcome` owns the tracker status change - **do not set `status` here**. This command prepares; `/outcome` records.

## Step 1: Two Questions With Answers

**What to fix.** Ground the feedback in the record, not in reassurance. For each weak answer, quote what was said and name the structural problem: no Result, blame outside the narrator, a claim the CV does not support, or a 90-second answer to a 30-second question.

**Any unsupported claim is the priority.** The interviewer had the CV in front of them. Where the answer went beyond the document, that is the one thing to repair, and the repair is in the document or the profile - not in the user's delivery. Offer to fix the CV or `01-candidate-profile.md` and note that a fact recorded in the profile is grounded on the next `/apply`, per that command's standing rule.

## Step 2: Guess the Next Round

Reason from the posting and from what actually happened, and label every guess as a guess:

- **What typically follows.** From `job_posting.md`'s process description if it has one.
- **What this interview revealed.** A question about ownership, scale or ambiguity suggests the next round tests exactly that. Say which question produced which inference.
- **What to prepare that is specific to it.** Named, not generic.

Never present a guess as knowledge of their process. "Postings from this company list a case round, and the interviewer asked you about ambiguity" is a reasonable inference. "Their process is" is not, and it is the kind of sentence that produces a user who walks into a round unprepared because the agent sounded certain.

## Step 3: Deliver and Log

Write `interview_debrief_<date>.md` into the archive folder. Safe by the same convention as the prep files.

Log `interview debriefed YYYY-MM-DD` in `notes`. No commas, quotes or line breaks; never restructure the CSV.

Then offer `/outcome <company>` if the tracker status or the stage checkboxes need updating, and stop there.

**Never** tell the user the interview went well or badly. You do not know, and a confident read of someone else's hiring decision is worth nothing to them.