// AutoJob ATS Template: Modern (Tech & Engineering Single-Column)
// Clean sidebar date alignment with subtle navy accents, 100% ATS linear text order.
// Fonts: Lato & Raleway (bundled in fonts/)

#set page(
  paper: "a4",
  margin: (top: 1.35cm, bottom: 1.25cm, left: 1.65cm, right: 1.65cm),
)

#let accent = rgb("#1f4e79")
#let muted = rgb("#3c3c3c")

#set text(font: "Lato", size: 10pt, lang: "es", fill: black)
#set smartquote(enabled: false)
#set par(justify: true, leading: 0.6em, spacing: 0.48em)
#set list(indent: 0.45cm, body-indent: 0.2cm, spacing: 0.18em)

#let render_header(name, contact_line) = block(breakable: false, below: 0.5em)[
  #text(font: "Raleway", size: 19pt, weight: "bold", fill: accent)[#name]
  #v(-0.35em)
  #text(size: 9.5pt, fill: muted)[#contact_line]
  #v(0.1em)
  #line(length: 100%, stroke: (paint: accent, thickness: 1pt))
]

#let section(title) = block(
  breakable: false,
  above: 0.7em,
  below: 0.3em,
)[
  #text(font: "Raleway", weight: "bold", size: 10.5pt, fill: accent)[#title]
  #v(-0.2em)
  #line(length: 100%, stroke: (paint: accent, thickness: 0.6pt))
]

#let entry(date, role, org, place) = block(
  breakable: false,
  above: 0.52em,
  below: 0.08em,
)[
  #grid(
    columns: (3.2cm, 1fr),
    column-gutter: 0.3cm,
    align: (left + top, left + top),
    text(size: 9.3pt, fill: muted)[#date],
    [
      #text(weight: "bold")[#role]
      #if org != "" or place != "" [
        #linebreak()
        #text(size: 9.3pt, fill: muted)[#org#if (org != "" and place != "") [, ]#place]
      ]
    ],
  )
]
