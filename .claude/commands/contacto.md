# /contacto - Draft the message to the person who might hire you

Applications rarely die at the rejection stage. Most die in silence, because nobody read them. A short message from someone the hiring manager can place takes one out of the anonymous pile.

**Argument:** the company name, optionally followed by a role. `/contacto Acme` or `/contacto Acme Data Analyst`.

**This command never sends anything.** It produces text for you to paste into LinkedIn or email. There is no transport in this workflow, and there will not be one added.

---

## Step 0: Load What Is Already Known

Do not re-research what `/apply` already found.

1. Read `company_research/<normalized-company-name>.json` (lowercase, trim, spaces to hyphens; see `04-job-evaluation.md`'s **File:** rule). It holds `hiring_contact` with `name`, `role`, `email`, `source_url` and `fetched_date`.
2. Check the TTL: 30 days from `fetched_date`. An expired or missing cache means one research pass, following the same rules `/apply` Step 2 uses - public sources only, never a private or logged-in profile, and **never an email inferred from name-plus-domain**. If nothing public is listed, `hiring_contact` stays `null` and you say so. That is a normal outcome, not a failure to work around.
3. Also read `job_search_tracker.csv` for this company: the `contact_person` column, if populated, outranks the cache, because the user recorded it themselves.

**If there is no contact at all, stop here** and say what you looked at. Do not draft a message addressed to "Dear Hiring Manager" as if that were a workaround. Offer instead: apply normally and let `/outcome followup` handle the cadence, or ask the user if they know someone.

---

## Step 1: Decide Who You Are Talking To, and Say It

Classify from the recorded `role`, and state the classification before drafting, because the message changes with it:

| Type | Signal in the role | What the message is for |
|---|---|---|
| **Recruiter** | recruiting, talent, sourcer, "talent acquisition" | Routing. They want volume, not a pitch. |
| **Hiring manager** | the role you applied for, team lead, head of, director, manager | Judgement. They want to know why you are worth a conversation. |
| **Peer** | same job title as yours, "engineer", "analyst", "specialist" | Context. They can vouch for you or tell you who actually decides. |
| **Unknown** | no title, or the role is not a person | Ask who owns the decision. |

If the recorded title does not fit any row, say that rather than picking the closest. "Head of Data" is a hiring manager; "Data Headhunter" is a recruiter.

---

## Step 2: Draft

**Profile Gate first:** apply the **Profile Gate** in Step 0 of `.claude/skills/job-application-assistant/SKILL.md` before any profile-dependent output - if it fails, stop and send the user to `/setup`.

**Length cap: 300 characters, including spaces.** This is a LinkedIn connection note or a short email body. Count it and show the count. If a draft overruns, cut a sentence - never drop the specific detail that makes it worth reading.

**Tune the opening to the type.** Recruiter messages open by being easy to forward internally. Hiring-manager messages open with the specific thing you would do in their first ninety days. Peer messages open by asking one question you actually want answered.

**Grounding rule, and it is absolute.** Every claim comes from `01-candidate-profile.md` or the CV in `cv/`. The message may not introduce a skill, a metric, a project or an employer that is not in those files. A message that claims more than the CV does is the same fabrication the rest of this framework refuses, wearing a friendlier coat.

**One concrete hook.** One sentence naming something specific: the posting's actual hardest requirement, a tool the team names, a problem in their domain you have solved before. It must come from the posting or your own files, not from an assumption about the company.

**Ask one question.** A short one, answerable in a sentence. "Would you be open to a 20-minute conversation about the role?" is better than "I'd love to connect".

**No clichés.** Not "I came across your profile", not "I was impressed by", not "passionate about". The house style is in `03-writing-style.md`; follow it.

**Never state that you applied** unless the tracker shows `applied` or later for this company. Claiming an application that was never sent is a small lie with an obvious tell.

**Present it and wait.** Iterate until the user is happy with the text. This command produces a draft, not a send.

---

## Step 3: Close the Loop

After the user confirms the message is final:

1. **Log it.** Append `contacted <name> (<type>) YYYY-MM-DD` to the row's `notes` column. Step 4's rule in `/outcome` governs the write: no commas, no double quotes, no line breaks, and never restructure the CSV. An unlogged contact means the next `/patterns` run cannot see that this channel was tried.
2. **Save it** as `contact_message.md` in the application's archive folder (`documents/applications/<company>_<role>/`). Safe by the same convention that covers `/interview`'s prep files: `/setup` reads only the four named archive files and ignores extras.
3. **Do not change `status`.** Messaging someone is not an application and not a stage. The row stays exactly where it is.

If the user decides not to send it, log nothing.