---
framework_version: 1.5.0
---

# CV Templates and Tailoring Guide

<!-- SETUP: Profile statements and section ordering are personalized by running /setup -->

## Template: Typst (ATS-safe, single column)

CVs are written in [Typst](https://typst.app), a single-binary typesetting
tool. No TeX distribution, no package installs, no engine choice.

**Output file:** `cv/main_<company>_<role>.typ`
**Compile with:** `typst` (from the repository root)
**Fonts:** Lato (body) and Raleway (headings) - bundled in `fonts/`, loaded with
`--font-path fonts`
**Master reference:** `cv/main_example.typ` (comprehensive CV with all
competencies, experience, and achievements - use as source when building
targeted CVs)

### Compile command

```bash
typst compile --font-path fonts cv/main_<company>_<role>.typ cv/main_<company>_<role>.pdf
```

Run it from the repository root: the font path and the output path are both
relative to it. Typst writes the PDF next to the source and leaves no build
artifacts, so there is no cleanup step.

The page budget is defined once, in `03-writing-style.md` ("Scannable
Structure"): exactly 2 pages, hard rule. Any other page count is a failure that
must be fixed before presenting the document.

### Document structure

Start from `cv/main_example.typ` and keep its preamble verbatim - the helpers
`#let section(title)` and `#let entry(date, role, org, place)` are what keep a
heading with its content and a role title with its bullets.

```typst
#set page(paper: "a4", margin: (top: 1.4cm, bottom: 1.3cm, left: 1.7cm, right: 1.7cm))
#let accent = rgb("#1f4e79")
#let muted = rgb("#3c3c3c")
#set text(font: "Lato", size: 10pt, lang: "en", fill: black)
#set par(justify: true, leading: 0.62em, spacing: 0.5em)
#set list(indent: 0.45cm, body-indent: 0.2cm, spacing: 0.18em)
#set smartquote(enabled: false)

#let section(title) = block(breakable: false, above: 0.7em, below: 0.3em)[
  #text(weight: "bold", size: 10.5pt, fill: accent)[#title]
  #v(-0.2em)
  #line(length: 100%, stroke: (paint: accent, thickness: 0.6pt))
]

#let entry(date, role, org, place) = block(breakable: false, above: 0.55em, below: 0.05em)[
  #grid(
    columns: (3.2cm, 1fr),
    column-gutter: 0.3cm,
    align: (left + top, left + top),
    text(size: 9.5pt, fill: muted)[#date],
    [
      #text(weight: "bold")[#role]
      #linebreak()
      #text(size: 9.5pt, fill: muted)[#org#if place != "" [, #place]]
    ],
  )
]
// ============================================================
//     HEADER
// ============================================================

#text(size: 19pt, weight: "bold")[\[First\] \[Last\]]
#v(-0.35em)
#text(size: 9.5pt, fill: muted)[
  \[+XX XXXXXXXXXX\] · \[your.email\@example.com\] ·
  \[https://linkedin.com/in/your-profile\] ·
  \[https://github.com/your-username\] ·
  \[Your Address, City, Country\]
]
#v(0.1em)

#line(length: 100%, stroke: (paint: accent, thickness: 1pt))
```

The body that follows is plain markup: section headings via `#section("Core
Competencies")`, roles via `#entry("2021-2024", "Role", "Company", "City")`,
and bullets as list items.

### Why smart quotes are off

`#set smartquote(enabled: false)` keeps apostrophes and quotes as plain ASCII in
the PDF text layer. Typst's default would rewrite `you're` as `you’re` (U+2019),
and an ATS matching a typed keyword literally would miss it. Keep the line.

## Section-by-Section Tailoring

### Profile Statement / Elevator Pitch (Best Practice)

This is the most important section to customize. It appears right after the
header block.

Write 3-4 lines that function as an "elevator pitch": a concise, compelling
introduction explaining why you're qualified for *this specific role*. Focus on
what the employer gains from hiring you.

When the role sits outside your home domain, **lead with the domain-transfer
argument** - the one or two sentences connecting your background to their
problem (e.g. wave physics to radar signal processing) belong in the profile
statement's opening, not buried in the cover letter. It is the strongest card a
domain-changer holds; play it first.

**Create 2-3 profile statement templates for your main role types:**

<!-- SETUP: These are populated based on your background -->
**For [YOUR_PRIMARY_ROLE_TYPE] roles:**
> [YOUR_PROFILE_STATEMENT_TEMPLATE_1]

**For [YOUR_SECONDARY_ROLE_TYPE] roles:**
> [YOUR_PROFILE_STATEMENT_TEMPLATE_2]

Statements labeled *[Used for: <company>_<role>]* were extracted from archived
application drafts by `/setup` Path A. They are **phrasing references, never
fact sources**: when drafting from one, every factual claim still comes from
`01-candidate-profile.md` - a past tailored draft does not vouch for its own
accuracy.

### Core Competencies / Skills Section (Best Practice)

Reorder and emphasize based on the role. Use bold category labels.

List **5 key competencies** in bullet format, tailored to the specific job. For
each competency, briefly explain how it adds value to the position.

Use the posting's own core term in the matching bullet's bold label when it
truthfully applies - ATS and skim-reading hiring managers match literally, and
"MLOps" in a heading outperforms a paraphrase like "ML Deployment".

### Education

- Always include your highest degrees
- For senior roles, keep education brief (dates and titles only)
- Include thesis topics when relevant to the target role

#### In-progress qualifications must say so explicitly

**A bare year range is not enough.** An entry reading `2025-2026`, seen partway
through 2026, looks like a *finished* degree, because a reader skimming a CV
treats a closed range as closed. A profile statement that says "currently
completing…" does not fix it: the education entry is where a reader checks the
credential, so it has to stand on its own.

State completion inside the entry itself:

```typst
#entry("2025-2026", "MSc, Geophysics", "University of Example", "Copenhagen")

In progress, expected June 2026. \[Relevant topics\]
```

Any consistent form works: `In progress, expected <Month Year>.` /
`Expected completion <Month Year>.` / a date field of `2025-present`.

Claiming a credential not yet held is a factual misstatement, and it is the
kind discovered at transcript or reference check rather than at interview. It
costs nothing to prevent. The same applies to in-progress certifications and
courses.

**Check for agreement:** for a current student, the profile statement, the
education entry, and any availability or work-permit note must all give the
same completion date. Contradiction between them is worse than any single
version.

### Professional Experience

- Rewrite bullet points to emphasize aspects most relevant to the target role
- Use 4-5 bullets for most recent role, 2-3 for previous, 2 for older
- **Emphasize measurable results** where possible: "Reduced processing time by
  X%", "Model adopted by the team"
- **Every bullet carries a métrica (Rezi rule): verbo de acción + qué + con
  qué stack + número** (%, $, volumen, tiempo, latencia). Ej.: "Reduced API
  latency 35% (Go + Postgres, 500k req/día)" en vez de "Improved API
  performance".
- **Prohibido inventar métricas.** Si no hay número real, se pregunta al
  usuario o se redacta el bullet sin número - nunca con número inventado.

#### Check tenure against visible output

Before finalizing, look at each role the way a stranger will: date span versus
how much work is shown. A two-year role represented by a single project reads
as low output, whether or not that is fair. The reader cannot know what filled
the time, so they guess, and the guess is unflattering.

This bites hardest on **career changers** (part of the tenure went into
learning the new field), **long-cycle work** (industrial deployment, clinical
or regulatory projects, research - one delivery genuinely takes quarters), and
anyone whose employer kept them on a single account or product.

Three honest fixes, in order of preference:

1. **Surface more real work.** Ask what else the period contained. There are
   often other secondary projects, internal tooling, or support work that never
   reached the CV because it felt minor. Best fix when the material exists.
2. **Make the phases within the role explicit.** If the span genuinely had
   stages, say so - an initial period learning the domain or supporting the
   team, then ownership of the named work through to delivery. A phased arc
   reads as a growth curve; an undifferentiated multi-year block reads as
   stagnation.
3. **Name what made the cycle long.** Data collection from a live environment,
   validation with domain experts, deployment and iteration against real
   output. Reviewers who know the domain accept this immediately.

**Never** pad with invented projects, and **never** quietly shorten the
employment dates so the ratio looks better. Both are discoverable, and both are
worse than the perception problem being solved.

**Prepare the interview answer too.** If a long span against little visible
output survives these fixes, the question is coming. The candidate needs a
ready two-part answer - what actually filled the time, and what the outcome
was - recorded in their interview prep rather than improvised in the room.

### Handling Employment Gaps (Best Practice)

- If there is a gap in your employment history, explain it matter-of-factly
- Describe how professional development continued during the gap
- Frame as deliberate skill-building and career repositioning

### Publications

- Include Google Scholar link if applicable
- Select 2-3 most relevant publications (not always all of them)
- For non-academic roles, keep brief

### Evidence Links

Wherever the CV names a verifiable artifact - a public project, a hackathon
entry, a publication - carry its link so a reader can verify the claim in one
click. A CV whose strongest claims are checkable reads as more credible
everywhere else too.

### Honors and Awards

- Keep format brief, one line each

## Typst Special Characters (important)

Postings and profile data arrive as plain text; the CV is Typst markup. These
characters start a mode and must be escaped with a backslash:

| Character | Write | Typical trigger |
|---|---|---|
| `#` | `\#` | "C#", "issue #42" |
| `$` | `\$` | salary and cost figures |
| `*` | `\*` | "3 * 4", a literal asterisk |
| `@` | `\@` | email addresses (`your.email\@example.com`) |

**`&` and `%` need no escaping in Typst** (they did in LaTeX). Writing `\&`
here would print a literal backslash in the PDF, and writing `\%` would print a
literal `%` - check that the old LaTeX habit is not carried over.

**Brackets are literal in prose.** `[` and `]` are ordinary characters in
markup: `[remote]` renders as `[remote]`, and `array[0]` renders as
`array[0]`. Nothing is swallowed, and the brackets reach the ATS text layer.
Escaping them (`\[`, `\]`) renders the same and stays unambiguous when a
line is moved inside a content block, which is why the examples use the
escaped form.

Two bracket cases do change meaning:

- **After a function call**, `[...]` is a content block, not text:
  `#text(size: 9pt)[...]` is how the template passes body text to a
  function. An unbalanced `]` inside such a block ends it early and the
  compile fails.
- **A line that starts with `-` or `+`** becomes a list item, and a line
  that starts with `=` becomes a heading. If a bullet's text must start with
  one of those characters, nest it inside a function call's content block
  instead of starting the line with it.

### Other Typst rules that bite

- **Strong is one star**: `*bold*`. `**bold**` renders the same but emits a
  "no text within stars" warning.
- **Emphasis is `_italic_`**: a single underscore between words. Underscores
  *inside* a word are safe (`my_var_name` renders literally), but a lone
  `_word_` becomes italic - escape it as `\_word\_`.
- **`#` starts code mode**: a `#` followed by a letter is a function call, so
  "C#" must be written `C\#`.
- **`$` starts math mode**: escape it as `\$`.
- **`@` starts a reference**: an email address must be written
  `your.email\@example.com` or Typst tries to resolve it as a label and
  fails the compile.
- **`~` is a non-breaking space**: "1~2" renders as "1 2". Avoid it in prose.
- **`--` renders as an en dash** (U+2013), and an ATS that splits date
  ranges on U+002D drops the date. See "Date fields must be ASCII ranges"
  below.
- **No em-dashes in prose**: use a comma or a period. Typst's `--` produces an
  em dash that reads as a typo to a hiring manager and confuses keyword
  matching.

## Compile-and-Inspect Loop (MANDATORY)

After writing the CV and before presenting it to the user, always compile and
visually inspect the PDF. Iterate until the layout is clean:

1. Run `typst compile --font-path fonts cv/main_<company>_<role>.typ cv/main_<company>_<role>.pdf`
2. Check the page count: must be exactly 2
3. Read the PDF via the Read tool and visually inspect both pages
4. Check for **orphaned entries**: a role title must never sit alone at the
   bottom of a page with its bullets on the next page

### Fixing common page-break problems

**Problem: entry title on page 1, bullets orphaned to page 2**

The `#let entry(...)` helper already sets `breakable: false`, which keeps the
title with its first line. If a bullet still splits, shorten the entry that
follows rather than the geometry.

**Problem: a section heading lands alone at the top of page 2**

`#let section(...)` also sets `breakable: false`, so the heading keeps its
first line with it. If the heading is followed by a large gap, the content
before it is too long: cut a bullet.

**Problem: 3 pages with significant content on page 3**

Cut content - do not compress geometry, font size, or margins. See
"Relevance-weighted cutting" below for the rule.

**Problem: content finishes early on page 2 (feels thin)**

Restore the highest-relevance item that was previously cut - a CV that ends
mid-page 2 looks incomplete.

## ATS Parseability

Most employers run CVs through an ATS before a human sees them, and the ATS
reads the PDF's embedded **text layer**, not the rendered page. A CV can pass
visual inspection and still extract as garbage. After the layout passes the
compile-and-inspect loop, verify the text layer:

```bash
python tools/verify_pdf.py cv/main_<company>_<role>.pdf --dump-text cv/main_<company>_<role>.txt
```

Extraction tries **pypdf** first (`pip install pypdf`, BSD license), then
Poppler `pdftotext`. If a fallback still uses `pdftotext -layout`, it must also
pass `-enc UTF-8`: Xpdf-based builds default to Latin-1, which makes every
non-ASCII character in a perfectly good CV read back as a replacement
character. If neither extractor is available, skip the mechanical check with a
warning and rely on the visual PDF read for keyword coverage.

What to check in the extraction:

- **Contact details as literal text.** The failure mode is a contact detail
  carried *only* by an icon or a hyperlink target: invisible to an ATS. The
  email address must appear as printed text, which the stock template does.
- **No garbled output.** `(cid:NNN)` markers or `�` characters mean a font is
  embedded without a Unicode mapping - an ATS sees the same garbage.
- **Reading order.** The stock template is single-column, so extraction order
  matches visual order: header, contact line, profile statement, then each
  section with its entries (date, role, organization, then bullets).
- **Keyword coverage.** Match the posting's required/preferred terms against
  the extracted text, in the posting's language. Prefer the posting's exact
  term over a synonym when it is truthfully applicable - ATS matching is often
  literal. Never add a keyword the profile does not support.
- **Extractor spacing artifacts are not document defects.** pypdf sometimes
  renders "Team" as "T eam" when a glyph gap crosses its threshold.
  `verify_pdf.py --contains` retries with whitespace removed on both sides, so
  it does not report a correct document as broken. Do not "fix" the document
  for an artifact - fix the extractor.

### Date fields must be ASCII ranges (confirmed ATS import failure)

This one is worth knowing about because it fails **silently**. A CV that
passes every other check in this section - clean extraction, no `(cid:)`
markers, contact details intact, correct reading order - can still have its
dates dropped on import. In a real Workday resume import, a CV built from this
template lost the end date of a short contract role and failed to import **any**
education entry at all, forcing manual re-entry. Nothing about the PDF or its
text layer looked wrong.

Two independent causes, both easy to avoid:

1. **A double hyphen renders as an en-dash (U+2013), not a hyphen.** Typst
   applies the same ligature LaTeX does, so `2016--2024` reaches the PDF text
   layer as `2016<U+2013>2024`. Many parsers split date ranges only on an ASCII
   hyphen and see no range at all. Write the date with a **single hyphen**:

   ```typst
   #entry("2016-2024", "Role Title", "Organization", "Location")   # parses
   #entry("2016--2024", "Role Title", "Organization", "Location")  # en-dash, may not
   ```

   This applies to the **date argument only**. Keep `--` out of prose entirely
   (the style guide bans em-dashes anyway).

2. **A bare single year gives the parser no end date.** A short contract,
   mandate or internship written as `2016` imports as a start date with nothing
   to close it. Use an explicit range, with months where the role ran under a
   year:

   ```typst
   #entry("Mar 2016 - Jul 2016", "Contract Role", "Client", "Location")
   ```

   Where a genuine range exists, use it even when a single year would be
   factually accurate - a degree written `1995` is true but imports worse than
   `1992-1995`. Do not invent a start date you do not have; a lone graduation
   year is fine, just expect it to be typed in by hand.

Cause 1 is mechanical in Step 5d of the `/apply` command (ATS & keyword
verification (CV)): `python tools/verify_pdf.py cv/main_<company>_<role>.pdf
--ascii-dates` scans the raw text layer for a year joined to a Unicode dash
and exits 1 naming each hit with its code point. It deliberately reads the raw
layer: the fold that lets `--contains "2016-2024"` match what the template
renders maps that same en-dash back to `-`, so `--contains` can never see this.
A year on either side of the dash is enough, so `Mar 2016 – Jul 2016` and
`2016 – Present` are caught too. **Cause 2 stays a read-through check**: after
extracting the text layer, confirm every experience entry shows a start *and*
an end.

## Page Budget - Content Limits for the 2-Page Rule

The length rule (exactly 2 pages) is defined once in `03-writing-style.md`,
section "Scannable Structure", and is not restated here. This section only
gives the content budget that fits it:

| Section | Max budget |
|---------|-----------|
| Profile statement | 3-4 lines |
| Skills | 5 items, each 1-2 lines |
| Most recent role | 4-5 bullets |
| Previous role | 2-3 bullets |
| Older roles | 2 bullets (1 line each) |
| Education | 2-3 entries |
| Publications | 2-3 entries |
| Awards | 3 entries, single line each |

**If in doubt, cut rather than squeeze.** Reducing font size or margins to
force-fit content makes the CV look cramped.

## Relevance-weighted cutting (the right way to shrink a CV)

**Cut by signal, not by section.** Static priority lists ("remove oldest
education first, then shorten the earliest role...") are wrong when a relevant
"lower-priority" item is competing with an irrelevant "higher-priority" item.
An older-role bullet that speaks directly to the posting is worth more than a
recent-role bullet that does not.

For every candidate line, score three things:

1. **Relevance to THIS posting** - does the line hit a named tool, keyword, or
   stated responsibility in the job ad?
2. **Uniqueness** - is it the only place this claim appears, or is it
   duplicated elsewhere in the CV?
3. **Narrative load** - does the cover letter depend on it? If cutting the line
   would force you to rewrite a cover-letter paragraph, it is load-bearing.

Cut the lowest-total-score line first, regardless of which section it sits in.

### Practical order of cuts (easiest → last resort)

1. **Redundancy.** An achievement appears in both Core Competencies AND a role
   bullet - the Core Competencies version is usually the cleaner cut (the
   experience bullet is more concrete evidence).
2. **Profile-statement fluff.** A sentence that just restates what Publications
   or Skills will show.
3. **Low-relevance experience bullets.** A bullet about work that does not
   touch posting keywords, wherever it sits. This cuts across sections before
   touching the structural list.
4. **Low-relevance supporting content.** An older-role bullet that does not
   speak to the target role. A certification that does not touch the posting's
   stack. A language entry that can be condensed to one line.
5. **Low-relevance publications.** Keep the 1-2 publications that best match
   the posting (1-2 when space is tight). Cut the rest before touching
   experience bullets.
6. **Last-resort structural cuts.** Oldest education entry, tightening an older
   role to 2 bullets, collapsing Certifications into a single line. These only
   happen if the relevance-weighted cuts above have already been exhausted.

### Pitfalls to avoid

- Do not mechanically cut from the bottom of a static section list without
  checking relevance. "Cut the oldest role first" is wrong when that role is
  literally about the skill the posting asks for.
- Do not cut the one concrete example the cover letter leans on. Relevance is
  measured against the cover letter you wrote, not just the job posting -
  interviewers will have read both.
- Do not cut to fit if the fit is borderline (2.02 pages). Cut one low-relevance
  bullet; reserve bulk cuts for genuine overflow.

## Recommended Section Order

The section order varies by role type:

**For technical / data science / ML roles:**
1. Profile statement / elevator pitch
2. Core competencies / Skills
3. Professional Experience (reverse chronological)
4. Education (reverse chronological)
5. Languages
6. Publications & Awards

**For domain-specific / specialist roles:**
1. Profile statement / elevator pitch
2. Core competencies / Skills
3. Education (reverse chronological) - credentials are a key qualifier
4. Professional Experience (reverse chronological)
5. Publications & Awards

**Section headings must match the CV's language.** Headings such as "Core
Competencies", "Professional Experience", "Education", "Languages",
"Publications", "Honors and Awards" are literal text in the template - they do
not translate themselves. The CV language is decided by the `Languages` table in
`01-candidate-profile.md`: write the CV in the language of the job posting
whenever that language appears in the table, and the Language Gate in
`04-job-evaluation.md` rejects postings in any language the table does not
declare. Whenever the CV language is not English, translate every heading
too, whatever they are, not just the body prose - a CV with a fully localized
profile statement and bullets sitting under untouched English section headers
reads as sloppy and inconsistent. Worked example for Spanish: `Competencias
Clave`, `Experiencia Profesional`, `Educación`, `Idiomas`, `Publicaciones`,
`Distinciones y Premios`. Check this explicitly during the verification pass.
