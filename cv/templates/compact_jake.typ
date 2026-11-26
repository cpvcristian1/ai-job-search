// AutoJob ATS Template: Compact / Jake's Resume (High-Density 1-Page Tech Format)
// Optimized for software & AI engineers to fit high signal onto a single A4 page.
// Font size 9.3pt stays strictly within the 8.5pt-11pt ATS readability window.

#set page(
  paper: "a4",
  margin: (top: 0.95cm, bottom: 0.95cm, left: 1.2cm, right: 1.2cm),
)

#let accent = rgb("#0f172a")
#let muted = rgb("#334155")

#set text(font: "Lato", size: 9.3pt, lang: "es", fill: black)
#set smartquote(enabled: false)
#set par(justify: true, leading: 0.52em, spacing: 0.36em)
#set list(indent: 0.32cm, body-indent: 0.16cm, spacing: 0.14em)

#let render_header(name, contact_line) = block(breakable: false, below: 0.35em)[
  #align(center)[
    #text(font: "Raleway", size: 16.5pt, weight: "bold", fill: accent)[#name]
    #v(-0.4em)
    #text(size: 8.9pt, fill: muted)[#contact_line]
  ]
  #v(-0.1em)
  #line(length: 100%, stroke: (paint: accent, thickness: 0.7pt))
]

#let section(title) = block(
  breakable: false,
  above: 0.52em,
  below: 0.22em,
)[
  #text(font: "Raleway", weight: "bold", size: 9.8pt, fill: accent)[#upper(title)]
  #v(-0.26em)
  #line(length: 100%, stroke: (paint: accent, thickness: 0.5pt))
]

#let entry(date, role, org, place) = block(
  breakable: false,
  above: 0.38em,
  below: 0.06em,
)[
  #grid(
    columns: (1fr, auto),
    column-gutter: 0.3cm,
    align: (left + top, right + top),
    [
      #text(weight: "bold")[#role]#if org != "" [ — #text(style: "italic", fill: muted)[#org]]
    ],
    text(size: 8.9pt, fill: muted)[#date#if place != "" [ · #place]],
  )
]
