// Example cover letter - [Company], [Role]
//
// Structural reference for /apply (see 06-cover-letter-templates.md) and the
// CI smoke test: it must always compile to exactly 1 page.
//
// Compile with: typst compile --font-path ../fonts cover_example.typ
//
// Typst notes for the drafter:
//   - Escape literal brackets as \[ and \] (a bare [ starts a group and its
//     content is silently swallowed).
//   - Escape #, $, * and _ as \#, \$, \* and \_; escape @ as \@.
//   - Strong is a single star: *bold*.
//   - Write date ranges with a single hyphen: 2016-2024.

#set page(
  paper: "a4",
  margin: (top: 1.6cm, bottom: 1.4cm, left: 1.8cm, right: 1.8cm),
)

#let accent = rgb("#1f4e79")
#let muted = rgb("#3c3c3c")

#set text(font: "Lato", size: 10.5pt, lang: "en", fill: black)
#set par(justify: true, leading: 0.66em, spacing: 0.6em)
#set list(indent: 0.45cm, body-indent: 0.2cm, spacing: 0.2em)
#set smartquote(enabled: false)

#text(font: "Raleway", size: 20pt, weight: "bold", fill: accent)[
  \[YOUR NAME\]
]
#v(-0.3em)
#text(size: 9.5pt, fill: muted)[
  \[your.email\@example.com\] · \[+XX XXXXXXXXXX\] ·
  \[https://linkedin.com/in/your-profile\] · \[Your Address, City, Country\]
]
#v(0.2em)

#line(length: 100%, stroke: (paint: accent, thickness: 1pt))

#v(0.6em)

#align(right, text(size: 9.5pt, fill: muted)[#datetime.today().display("[day] [month repr:long] [year]")])

#v(0.4em)

Dear \[Hiring Manager / Team\],

#v(0.35em)

\[Opening paragraph: name the role and where you found it, state your strongest
connection to it in one sentence, and preview why you are a fit. Keep it to 2-3
sentences.\]

#v(0.35em)

\[Body paragraph: your most relevant experience, framed toward the tasks in the
posting. Follow with 3-5 concrete bullets:\]

- *\[Achievement 1\]:* \[concrete result with a number where possible\]
- *\[Achievement 2\]:* \[skill or project mapped to a posting requirement\]
- *\[Achievement 3\]:* \[evidence for a nice-to-have requirement\]

#v(0.35em)

\[Connection paragraph: why this company specifically. Reference a verified
specific: a product, a stated priority, a team. Never generic.\]

#v(0.35em)

\[Personal fit paragraph: behavioral strengths and what you bring to the team,
2-3 sentences.\]

#v(0.35em)

I look forward to hearing from you.

#v(0.5em)

#align(right)[
  Kind regards,
  #linebreak()
  #v(0.6em)
  *\[YOUR NAME\]*
]
