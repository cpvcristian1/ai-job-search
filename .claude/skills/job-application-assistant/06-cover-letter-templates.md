---
framework_version: 1.1.0
---

# Cover Letter Templates and Tailoring Guide

## Template: Typst (single page)

Cover letters are written in [Typst](https://typst.app), the same toolchain as
the CV: one binary, no TeX distribution, no engine choice.

**Output file:** `cover_letters/cover_<company>_<role>.typ`
**Compile with:** `typst` (from the repository root)
**Fonts:** Lato (body) and Raleway (name) - bundled in `fonts/`, loaded with
`--font-path fonts`

### Compile command

```bash
typst compile --font-path fonts cover_letters/cover_<company>_<role>.typ cover_letters/cover_<company>_<role>.pdf
```

Run it from the repository root: the font path and the output path are both
relative to it. Typst writes the PDF next to the source and leaves no build
artifacts.

The cover letter is **1 page maximum**. Any other page count is a failure that
must be fixed before presenting the document.

## Compile-and-Inspect Loop (MANDATORY)

After writing the cover letter and before presenting it, always compile and
visually inspect the PDF. Iterate until the layout is clean:

1. Run `typst compile --font-path fonts cover_letters/cover_<company>_<role>.typ cover_letters/cover_<company>_<role>.pdf`
2. Confirm the page count is exactly 1 and the compile succeeded
3. Read the PDF via the Read tool and visually check: signature fits at the
   bottom, no text cut off, bullet font matches body

## Document Structure

Start from `cover_letters/cover_example.typ` and keep its preamble verbatim.

```typst
#set page(paper: "a4", margin: (top: 1.6cm, bottom: 1.4cm, left: 1.8cm, right: 1.8cm))
#let accent = rgb("#1f4e79")
#let muted = rgb("#3c3c3c")
#set text(font: "Lato", size: 10.5pt, lang: "en", fill: black)
#set par(justify: true, leading: 0.66em, spacing: 0.6em)
#set list(indent: 0.45cm, body-indent: 0.2cm, spacing: 0.2em)
#set smartquote(enabled: false)

#text(font: "Raleway", size: 20pt, weight: "bold", fill: accent)[\[YOUR NAME\]]
#v(-0.3em)
#text(size: 9.5pt, fill: muted)[
  \[your.email\@example.com\] · \[+XX XXXXXXXXXX\] ·
  \[https://linkedin.com/in/your-profile\] · \[Your Address, City, Country\]
]
#line(length: 100%, stroke: (paint: accent, thickness: 1pt))

#align(right, text(size: 9.5pt, fill: muted)[#datetime.today().display("[day] [month repr:long] [year]")])

Dear \[Hiring Manager / Team\],

\[Opening paragraph - role, connection to background, 2-3 sentences\]

\[Body paragraph - most relevant experience, introducing the bullet list\]

- *\[Concrete achievement/skill 1\]*
- *\[Concrete achievement/skill 2\]*
- *\[Concrete achievement/skill 3\]*

\[Connection to company - why this role, why this company specifically\]

\[Personal fit paragraph - behavioral strengths, team contribution, 2-3 sentences\]

I look forward to hearing from you.

#align(right)[
  Kind regards,
  #linebreak()
  #v(0.6em)
  *\[YOUR NAME\]*
]
```

## Typst Special Characters

Postings and profile data arrive as plain text; the cover letter is Typst
markup. Escape the characters that start a mode: `#` becomes `\#`, `$` becomes
`\$`, `*` becomes `\*`, and `@` becomes `\@` (an email address otherwise fails
the compile). `&` and `%` need no escaping here.

**Brackets are literal in prose**: `[Remote]` renders as `[Remote]`, and
`array[0]` renders as `array[0]`. Escaping them (`\[`, `\]`) renders the same
and is safe inside a function call's content block, which is where the
template's header and salutation live.

Strong is a single star (`*bold*`), and the date range in a signature or
opening line uses a single hyphen (`2016-2024`).

## Tailoring Guidelines

### Salutation

- If you know the hiring manager's name: "Dear [First Last],"
- If you know the team: "Dear [Company] hiring team,"
- Generic: "Dear [Company]," (avoid "To whom it may concern")

### Length

- Follow the length rule in `03-writing-style.md`: the cover letter is **1 page
  maximum**. This section only gives the word budget that fits it.
- **Word budget: 250-300 words** of body text. This is the safe maximum. 350
  words will overflow.
- **Always count**: opening paragraph + bullet list paragraph + closing
  paragraph = 3 blocks. Add a 4th only if the others are short.
- When adding company-specific content, trim other content to compensate
  rather than adding net length

### Line Spacing

- If the letter is long and needs to fit on one page, reduce `#set par(leading:
  0.66em)` to `0.6em` before cutting content - but never below 0.55em, or the
  letter stops reading as a letter.

### Bullet Lists

- 3-5 bullets is ideal
- Start each bullet with a bold label or an action verb
- Use `*Label:*` for category-style bullets
- A bullet whose text begins with a literal `[` must escape it: `*\[Label\]:*`

### Non-English Cover Letters

- Same template structure, just write content in the posting's language
- Adjust date format to local convention
- Adjust closing to local convention (e.g. "Mit freundlichen Grüßen" for German)

## Checklist Before Finalizing

- [ ] No em-dashes (use commas or periods instead)
- [ ] No cliches or empty filler
- [ ] Every claim backed by specific example
- [ ] Forward-looking framing: focuses on tasks you'll solve, not just past duties
- [ ] Motivation section references this specific company's mission/values
- [ ] Company name and role are correct throughout
- [ ] Date is current
- [ ] Fits on one page
- [ ] Language matches the job posting language
- [ ] Salutation is appropriate (named person if possible)
- [ ] Headline is engaging and specific, not generic
- [ ] No unescaped `#`, `$`, `*` or `@` in the text (they start a Typst mode)

## Submission Guidelines (Best Practice)

- Submit only the documents the employer requests
- Export as PDF to preserve formatting
- Name files clearly: "[Your Name] CV" and "[Your Name] Cover Letter"
- Follow all employer instructions regarding anonymity or specific materials
