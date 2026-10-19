// Example CV - [YOUR_NAME]
// Comprehensive overview of all competencies, experience, and achievements.
// Use as a master reference when tailoring role-specific CVs.
//
// SETUP: Run /setup to populate this with your actual information.
// Compile with: typst compile --font-path ../fonts main_example.typ
//
// Typst notes for the drafter:
//   - Escape literal brackets as \[ and \] (a bare [ starts a group and its
//     content is silently swallowed: "array[0]" renders as "array0").
//   - Escape #, $, * and _ as \#, \$, \* and \_ (they start code, math, bold
//     and subscript mode).
//   - Escape @ as \@ inside an email address (it starts a reference).
//   - Strong is a single star: *bold*. Two stars only produce a warning.
//   - Write date ranges with a single hyphen: 2016-2024. A double hyphen
//     renders as an en dash, which some ATS importers drop.
//   - Contact details are plain text, never link-only: an ATS reads the
//     text layer, not the visual page.

#set page(
  paper: "a4",
  margin: (top: 1.4cm, bottom: 1.3cm, left: 1.7cm, right: 1.7cm),
)

#let accent = rgb("#1f4e79")
#let muted = rgb("#3c3c3c")

#set text(font: "Lato", size: 10pt, lang: "en", fill: black)
#set smartquote(enabled: false)
#set par(justify: true, leading: 0.62em, spacing: 0.5em)
#set list(indent: 0.45cm, body-indent: 0.2cm, spacing: 0.18em)

// Section heading: label plus a rule, kept together with what follows.
#let section(title) = block(
  breakable: false,
  above: 0.7em,
  below: 0.3em,
)[
  #text(weight: "bold", size: 10.5pt, fill: accent)[#title]
  #v(-0.2em)
  #line(length: 100%, stroke: (paint: accent, thickness: 0.6pt))
]

// One role or degree: date on the left, role and organization on the right.
#let entry(date, role, org, place) = block(
  breakable: false,
  above: 0.55em,
  below: 0.05em,
)[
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

// ============================================================
//     PROFILE STATEMENT
// ============================================================

#v(0.35em)
#text(size: 10pt)[
  \[Write a 3-5 line profile statement tailored to the role you're applying
  for. Focus on what makes you uniquely qualified. Example: "Data scientist
  with a PhD in \[field\] and X years of industry experience. Combines deep
  domain expertise in \[domain\] with strong applied machine learning and
  Python development skills. Experienced in developing end-to-end ML
  pipelines, from data ingestion to stakeholder-facing dashboards."\]
]

// ============================================================
//     CORE COMPETENCIES
// ============================================================

#section("Core Competencies")

- *\[Skill Category 1\]*: \[Specific skills, frameworks, tools. Be concrete.\]
- *\[Skill Category 2\]*: \[Specific skills, frameworks, tools.\]
- *\[Skill Category 3\]*: \[Specific skills, frameworks, tools.\]
- *\[Skill Category 4\]*: \[Domain expertise, methods, approaches.\]
- *\[Skill Category 5\]*: \[Tools, platforms, software.\]

// ============================================================
//     PROFESSIONAL EXPERIENCE
// ============================================================

#section("Professional Experience")

#entry("[YYYY-Present]", "[Job Title]", "[Company]", "[City, Country]")

- \[Achievement or responsibility 1 - be specific, use numbers where possible\]
- \[Achievement or responsibility 2\]
- \[Achievement or responsibility 3\]
- \[Achievement or responsibility 4\]

#entry("[YYYY-YYYY]", "[Job Title]", "[Company]", "[City, Country]")

- \[Achievement or responsibility 1\]
- \[Achievement or responsibility 2\]
- \[Achievement or responsibility 3\]

#entry("[YYYY-YYYY]", "[Job Title]", "[Company]", "[City, Country]")

- \[Achievement or responsibility 1\]
- \[Achievement or responsibility 2\]

// ============================================================
//     EDUCATION
// ============================================================

#section("Education")

#entry("[YYYY-YYYY]", "[Degree] in [Field]", "[Institution]", "[City, Country]")

Thesis: "\[Thesis Title\]." \[Brief description of research focus.\]

#entry("[YYYY-YYYY]", "[Degree] in [Field]", "[Institution]", "[City, Country]")

\[Brief description or key topics.\]

// ============================================================
//     LANGUAGES
// ============================================================

#section("Languages")

- \[Language 1\] (native), \[Language 2\] (fluent), \[Language 3\] (intermediate).

// ============================================================
//     PUBLICATIONS (optional)
// ============================================================

#section("Publications")

- \[Author(s)\] (\[Year\]). \[Title\]. \[Journal/Conference\]. \[DOI link\]

// ============================================================
//     HONORS AND AWARDS (optional)
// ============================================================

#section("Honors and Awards")

- *\[Award Name\]* - \[Event/Organization\] (\[Year\]).

// ============================================================
//     REFERENCES
// ============================================================

#section("References")

- Available upon request.

