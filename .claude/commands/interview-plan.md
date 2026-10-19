# /interview plan - Time-boxed prep before a dated interview

The other `/interview` modes produce material. This one produces a schedule.

**Argument:** `<company>` optionally followed by a date (`/interview plan Acme 2026-03-14`).

Without a date, ask for one before producing a plan. A plan without a deadline is a list, not a plan.

---

## Step 0: Load the Same Context `/interview` Uses

Follow `/interview` Steps 0 and 1 unchanged: match the tracker row, load the archive (`job_posting.md`, the submitted `cv_draft.typ` / `cover_letter.typ`, `outcome.md`), establish which stage this is, and read the frameworks once.

Everything prepared here must stay consistent with what the interviewer has already read. A talking point that contradicts the submitted CV is worse than no talking point.

## Step 1: Budget the Time That Actually Exists

Compute the days until the interview. Then budget against those days, not against an ideal:

| Time left | What the plan can honestly contain |
|---|---|
| **1 day** | Two or three questions rehearsed until they are fluent. Nothing else fits. |
| **2-3 days** | Rehearsed answers for the top five, plus the two toughest questions. |
| **A week or more** | Full prep pack, mock interview, and company research. |

Say which budget applies and why. "You have two days, so here are two days of preparation" is more useful than a comprehensive plan the user abandons on day one.

## Step 2: The Plan

One block per day, time-boxed to what a person will actually do. Each block states:

- **The goal** - what must be true by the end of the block.
- **The material** - which prep-pack section or archived document it draws from.
- **The check** - how the user knows the block is done. For a rehearsed answer, that is saying it out loud without notes. "Can you say the bridge sentence for your strongest project without looking?" is a check; "review your answers" is not.

Order the work so the hardest block is not on the last night. Rehearsal consolidates overnight; reading does not.

## Step 3: Logistics, Which Is Most of What Goes Wrong

From the posting and the tracker, state:

- Format and link or address, and who is interviewing by name and title.
- Who will be in the room, and therefore what to research about them.
- What the process usually looks like after this stage, if the posting says.
- Anything to prepare physically: the posting re-read, a copy of the submitted CV, questions written down rather than remembered.

If the archive has `outcome.md` feedback from an earlier stage, that comes first in the plan. It is the highest-value input available and it is the one most often skipped.

## Step 4: Save It

Write the plan to `interview_plan.md` in the application's archive folder (`documents/applications/<company>_<role>/`). Safe by the same convention that covers the prep files: `/setup` reads only the four named archive files and ignores extras.

Log `interview plan prepared YYYY-MM-DD for <date>` in the tracker's `notes`. No commas, no quotes, no line breaks, and never restructure the CSV.

Then stop. Do not run the prep pack in the same turn; the plan is what the user works from.

**Never** fill time with company research the user has not asked for. A plan full of things to read is a plan that gets abandoned.