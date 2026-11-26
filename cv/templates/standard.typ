// AutoJob ATS Template: Standard (Classic 1-Column Corporate ATS)
// Compatible with Workday, iCIMS, Oracle HCM, Greenhouse, Lever.
// Fonts: Lato (bundled in fonts/)

#set page(
  paper: "a4",
  margin: (top: 1.35cm, bottom: 1.25cm, left: 1.65cm, right: 1.65cm),
)

#let accent = rgb("#111827")
#let muted = rgb("#374151")

#set text(font: "Lato", size: 10pt, lang: "es", fill: black)
#set smartquote(enabled: false)
#set par(justify: true, leading: 0.6em, spacing: 0.48em)
#set list(indent: 0.4cm, body-indent: 0.2cm, spacing: 0.2em)

#let render_header(name, contact_line) = block(breakable: false, below: 0.55em)[
  #text(font: "Raleway", size: 18pt, weight: "bold", fill: accent)[#name]
  #v(-0.35em)
  #text(size: 9.5pt, fill: muted)[#contact_line]
  #v(0.15em)
  #line(length: 100%, stroke: (paint: accent, thickness: 0.9pt))
]

#let section(title) = block(
  breakable: false,
  above: 0.75em,
  below: 0.32em,
)[
  #text(font: "Raleway", weight: "bold", size: 10.5pt, fill: accent)[#upper(title)]
  #v(-0.22em)
  #line(length: 100%, stroke: (paint: accent, thickness: 0.5pt))
]

#let entry(date, role, org, place) = block(
  breakable: false,
  above: 0.5em,
  below: 0.12em,
)[
  #grid(
    columns: (1fr, auto),
    column-gutter: 0.4cm,
    align: (left + top, right + top),
    [
      #text(weight: "bold", size: 10pt)[#role]#if org != "" [ · #text(weight: "bold", fill: muted)[#org]]
    ],
    text(size: 9.3pt, fill: muted)[#date#if place != "" [ | #place]],
  )
]
