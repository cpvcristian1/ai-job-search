#!/usr/bin/env python3
"""1-click self-contained HTML5 portfolio generator from AutoJob profile/resume (stdlib only)."""

from __future__ import annotations

import html
from typing import Any


def build_portfolio_html(
    master_resume: dict[str, Any] | None,
    *,
    profile: dict[str, Any] | None = None,
) -> str:
    """Render a clean, responsive, zero-dependency static HTML5 portfolio page."""
    mr = master_resume or {}
    prof = profile or {}
    contact = mr.get("contact") if isinstance(mr.get("contact"), dict) else {}

    name = str(contact.get("name") or prof.get("name") or "Software & AI Engineer").strip()
    role = str(mr.get("headline") or prof.get("target_role") or "Software / AI Engineer").strip()
    summary = str(mr.get("summary") or prof.get("summary") or "Construyo software fiable, pipelines de IA aplicada y sistemas en producción.").strip()
    email = str(contact.get("email") or "").strip()
    github = str(contact.get("github") or prof.get("github") or "").strip()
    linkedin = str(contact.get("linkedin") or "").strip()

    skills: list[str] = []
    raw_sk = mr.get("skills") or prof.get("skills") or []
    if isinstance(raw_sk, dict):
        for v in raw_sk.values():
            if isinstance(v, list):
                skills.extend(str(x).strip() for x in v if str(x).strip())
    elif isinstance(raw_sk, list):
        skills.extend(str(x).strip() for x in raw_sk if str(x).strip())
    skills = list(dict.fromkeys(skills))[:18]

    projects = [p for p in (mr.get("projects") or []) if isinstance(p, dict) and p.get("enabled", True)][:6]
    exp = [e for e in (mr.get("experience") or []) if isinstance(e, dict) and e.get("enabled", True)][:5]

    esc = html.escape
    skill_pills = "".join(f'<span class="pill">{esc(s)}</span>' for s in skills)
    proj_cards = "".join(
        f'<article class="card"><h3>{esc(str(p.get("name") or "Proyecto"))}</h3>'
        f'<div class="meta">{esc(str(p.get("tech") or ""))}</div>'
        f'<p>{esc(str(p.get("summary") or p.get("description") or "")[:280])}</p></article>'
        for p in projects
    )
    exp_items = "".join(
        f'<div class="exp"><strong>{esc(str(e.get("role") or ""))}</strong> · {esc(str(e.get("company") or ""))}'
        f'<span class="meta"> ({esc(str(e.get("dates") or e.get("period") or ""))})</span></div>'
        for e in exp
    )
    links = []
    if email:
        links.append(f'<a class="btn" href="mailto:{esc(email)}">Email</a>')
    if github:
        gh_url = github if github.startswith("http") else f"https://github.com/{github.lstrip('@')}"
        links.append(f'<a class="btn" href="{esc(gh_url)}" target="_blank" rel="noopener">GitHub</a>')
    if linkedin:
        li_url = linkedin if linkedin.startswith("http") else f"https://www.linkedin.com/in/{linkedin.lstrip('@')}"
        links.append(f'<a class="btn" href="{esc(li_url)}" target="_blank" rel="noopener">LinkedIn</a>')

    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{esc(name)} — Portfolio</title>
<style>
  :root {{ --bg:#0b1020; --card:#131b31; --txt:#edf2ff; --muted:#9aa8c7; --acc:#5eead4; --bd:rgba(255,255,255,.1); }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:system-ui,-apple-system,sans-serif; background:var(--bg); color:var(--txt); line-height:1.55; padding:32px 18px; }}
  main {{ max-width:860px; margin:0 auto; display:flex; flex-direction:column; gap:24px; }}
  header, .card {{ background:var(--card); border:1px solid var(--bd); border-radius:16px; padding:22px; }}
  h1 {{ margin:0 0 6px; font-size:28px; }}
  h2 {{ margin:0 0 12px; font-size:16px; color:var(--acc); text-transform:uppercase; letter-spacing:.05em; }}
  h3 {{ margin:0 0 6px; font-size:18px; }}
  .role {{ color:var(--acc); font-weight:700; margin-bottom:10px; }}
  .meta {{ color:var(--muted); font-size:13px; margin-bottom:8px; }}
  .row {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:12px; }}
  .pill {{ padding:5px 11px; border-radius:999px; background:rgba(94,234,212,.12); border:1px solid rgba(94,234,212,.25); font-size:13px; }}
  .btn {{ display:inline-block; padding:8px 14px; border-radius:10px; background:var(--acc); color:#07111a; text-decoration:none; font-weight:700; font-size:14px; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(250px,1fr)); gap:14px; }}
  .exp {{ padding:8px 0; border-bottom:1px solid var(--bd); }}
</style>
</head>
<body>
<main>
  <header>
    <h1>{esc(name)}</h1>
    <div class="role">{esc(role)}</div>
    <p>{esc(summary)}</p>
    <div class="row">{''.join(links)}</div>
  </header>
  {f'<section class="card"><h2>Stack Técnico</h2><div class="row">{skill_pills}</div></section>' if skill_pills else ''}
  {f'<section><h2>Proyectos Destacados</h2><div class="grid">{proj_cards}</div></section>' if proj_cards else ''}
  {f'<section class="card"><h2>Experiencia</h2>{exp_items}</section>' if exp_items else ''}
</main>
</body>
</html>
"""
