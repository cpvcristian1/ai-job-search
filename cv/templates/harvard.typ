// AutoJob ATS Template: Harvard (Education-First Academic & Executive Format)
// Classic centered header, education prioritized above experience, single-column ATS-safe.

#set page(
  paper: "a4",
  margin: (top: 1.3cm, bottom: 1.25cm, left: 1.6cm, right: 1.6cm),
)

#let accent = rgb("#1c1917")
#let muted = rgb("#44403c")

#set text(font: "Lato", size: 10pt, lang: "es", fill: black)
#set smartquote(enabled: false)
#set par(justify: true, leading: 0.58em, spacing: 0.45em)
#set list(indent: 0.4cm, body-indent: 0.2cm, spacing: 0.18em)

#let render_header(name, contact_line) = block(breakable: false, below: 0.5em)[
  #align(center)[
    #text(font: "Raleway", size: 18pt, weight: "bold", fill: accent)[#upper(name)]
    #v(-0.35em)
    #text(size: 9.3pt, fill: muted)[#contact_line]
  ]
  #v(0.05em)
  #line(length: 100%, stroke: (paint: accent, thickness: 0.8pt))
]

#let section(title) = block(
  breakable: false,
  above: 0.72em,
  below: 0.28em,
)[
  #align(center)[
    #text(font: "Raleway", weight: "bold", size: 10.2pt, fill: accent)[#upper(title)]
  ]
  #v(-0.25em)
  #line(length: 100%, stroke: (paint: accent, thickness: 0.5pt))
]

#let entry(date, role, org, place) = block(
  breakable: false,
  above: 0.48em,
  below: 0.1em,
)[
  #grid(
    columns: (1fr, auto),
    column-gutter: 0.35cm,
    align: (left + top, right + top),
    [
      #text(weight: "bold")[#if org != "" [#org] else [#role]]
      #if org != "" [ — #text(style: "italic")[#role]]
    ],
    text(size: 9.3pt, fill: muted)[#if place != "" [#place · ]#date],
  )
]
