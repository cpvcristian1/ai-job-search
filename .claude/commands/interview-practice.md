# /interview practice - One question at a time, with feedback

Rehearsing alone fails because there is no pressure and no correction. This mode supplies both, one question per turn.

**Argument:** `<company>` optionally followed by a stage (`/interview practice Acme technical`).

---

## Step 0: Load Context, Then Choose

Follow `/interview` Steps 0 and 1 to load the archive and identify the stage. Then pick the first question and **end your turn**. Do not present a list of ten questions and wait.

Why one at a time: the user cannot rehearse a list, only an answer. And each answer should decide the next question.

## Step 1: The Loop, Per Turn

**Ask.** One question. The kinds worth rehearsing, in the order that catches people:

1. **The bridge question** - "walk me through your background". Almost always the first real question, and the easiest to ramble in.
2. **The project question** - "tell me about a project you are proud of". Graded on structure, not on which project.
3. **The failure question** - "tell me about something that went wrong". Watch for blame landing outside the narrator.
4. **The technical question** - the requirement from `job_posting.md` the user is weakest on. If there is no such requirement, ask about the most complex thing in the submitted CV instead.
5. **The tough question** - the one the prep pack's Step 4 flagged, because it targets a real gap in the submission.
6. **The question to them** - "what do you want to ask us", treated as a question with a wrong answer. There is no correct answer, which is what makes it hard.

**Wait.** The user answers in their own words. Do not interrupt, do not paraphrase back, do not evaluate yet.

**Feedback, then the score.** Three things, briefly:

- **Structure** - did it have a Situation / Task / Action / Result shape, or was it a list of tasks?
- **Grounding** - is every claim one the submitted CV makes? **Flag any claim that is not.** A rehearsed answer that goes beyond the CV is the most expensive failure in this command, because it is the answer the interviewer will check against the document in front of them.
- **The one fix** - a single thing to change before the next question. Not a rewrite of the whole answer.

Then ask the next question. Do not repeat a question they handled well; do not drop one they did not.

## Step 2: End Conditions

Stop after six to eight questions, or when the user says stop. Then give:

- Which questions were answered well.
- Which one needs another run, and what specifically.
- Any claim made during practice that the CV does not support. **This is the single most important output.** Offer to correct the CV or the story rather than the delivery, because an unsupported claim is a problem in the document, not in how it was said.

## Rules

- **Never invent a fact about the user to fill a gap in an answer.** If they cannot answer, that is the finding.
- **Never be encouraging about an unsupported claim.** Praising it teaches the user to say it again.
- **Never** move on from an unsupported claim without flagging it, however small. "I also led the migration" is small.
- Stay in the language the application was submitted in. A German application gets a German mock.