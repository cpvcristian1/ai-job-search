#!/usr/bin/env python3
"""100% Local Hidden Market / Spontaneous Outreach Engine for AutoJob (stdlib only).

Clean-room implementation of the high-leverage strategies identified in
`app.jobzen.com` (Candiboost), backed by the local Spain Top Tech directory
(`job_scraper/spain_salaries_cache.json`, 747+ companies) and `geo_offers.py`:
  1. Geographic targeting by Spanish/European hub + Haversine distance radius (km)
  2. Job title alias expansion (deterministic bilingual map + optional local AI)
  3. Automatic company sector classification (`sector_breakdown`)
  4. 4-layer safety exclusion model:
     - `cv_employers`: past/current employers from `profile/master_resume.json`
     - `already_contacted`: companies in `job_search_tracker.csv` & prior campaigns
     - `excluded_sectors`: user-toggled sector exclusions
     - `manual_excluded` / `manual_included`: per-company override & reintegration
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    import geo_offers
    import llm_gateway as lg
    import offer_classify as oc
    import resume_schema
    import spain_salary_sync as sss
except ImportError:  # pragma: no cover
    from tools import geo_offers, llm_gateway as lg, offer_classify as oc, resume_schema, spain_salary_sync as sss

# Sector keyword rules ordered by specificity
SECTOR_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Defensa & Aeroespacial", (
        "defensa", "defense", "aerospace", "aeroespacial", "avionics", "radar",
        "vigilancia aerea", "surveillance", "military", "militar", "satellite", "satelite",
        "nato", "otan", "atm ", "air traffic", "navegacion aerea", "security systems",
    )),
    ("IA & Datos", (
        "artificial intelligence", "inteligencia artificial", "machine learning",
        "aprendizaje automatico", "deep learning", "llm", "nlp", "computer vision",
        "vision artificial", "data science", "ciencia de datos", "data platform",
        "analytics", "big data", "generative ai", "ia generativa",
    )),
    ("Fintech & Banca", (
        "fintech", "banking", "banca", "banco", "payments", "pagos", "insurance",
        "seguros", "insurtech", "trading", "crypto", "blockchain", "neobank",
        "neobanco", "credit", "credito", "finance", "financiera", "investing",
    )),
    ("Salud & Biotech", (
        "healthtech", "health", "salud", "medical", "medico", "medica", "biotech",
        "pharma", "farmaceutica", "clinical", "clinico", "telemedicine", "telemedicina",
        "genomic", "hospital", "healthcare",
    )),
    ("Industria & IoT", (
        "embedded", "embebido", "iot", "hardware", "robotics", "robotica", "automotive",
        "automocion", "mobility", "movilidad", "energy", "energia", "renewables",
        "renovable", "manufacturing", "industrial", "semiconductor", "drone",
    )),
    ("E-commerce & Marketplace", (
        "ecommerce", "e commerce", "marketplace", "retail", "delivery", "reparto",
        "logistics", "logistica", "travel", "viajes", "booking", "fashion", "moda",
        "foodtech", "real estate", "inmobiliaria", "proptech", "ticketing",
    )),
    ("Telecom & Media", (
        "telecom", "telecomunicaciones", "5g", "streaming", "gaming", "videojuegos",
        "video", "audio", "broadcast", "media", "publishing", "editorial", "sports",
    )),
    ("Consultoría & Ingeniería", (
        "consultoria", "consulting", "consultora", "outsourcing", "services",
        "servicios tecnologicos", "system integrator", "integrador", "agency", "agencia",
    )),
    ("SaaS & Cloud", (
        "saas", "cloud", "software", "platform", "plataforma", "b2b", "developer",
        "devtools", "cybersecurity", "ciberseguridad", "api", "erp", "crm", "hrtech",
    )),
)

ROLE_ALIAS_FAMILIES: dict[str, list[str]] = {
    "ai_engineer": [
        "AI Engineer",
        "Machine Learning Engineer",
        "Applied AI / LLM Engineer",
        "Ingeniero de Inteligencia Artificial",
        "On-Device / Edge AI Engineer",
        "MLOps / Inference Engineer",
    ],
    "embedded": [
        "Embedded Software Engineer",
        "Real-Time C++ Engineer",
        "Firmware / RTOS Engineer",
        "Ingeniero de Sistemas Embebidos",
        "Systems Software Engineer (C/C++)",
        "Avionics / Defense Software Engineer",
    ],
    "backend": [
        "Backend Software Engineer",
        "Senior Python Engineer",
        "Distributed Systems Engineer",
        "Platform / API Engineer",
        "Ingeniero Backend / Cloud",
        "Full-Stack Software Engineer",
    ],
    "frontend": [
        "Frontend Software Engineer",
        "Senior TypeScript / React Engineer",
        "UI / Product Engineer",
        "Full-Stack TypeScript Engineer",
        "Ingeniero Frontend Web",
    ],
    "data": [
        "Data Engineer",
        "Analytics Engineer",
        "Data & AI Platform Engineer",
        "Big Data / ETL Developer",
        "Ingeniero de Datos",
    ],
    "devops": [
        "DevOps / SRE Engineer",
        "Platform Infrastructure Engineer",
        "Cloud & Kubernetes Engineer",
        "Site Reliability Engineer",
        "Ingeniero Cloud / Infraestructura",
    ],
    "generic": [
        "Software Engineer",
        "Software Developer",
        "Ingeniero de Software",
        "Product Engineer",
        "Systems Engineer",
    ],
}

_EU_COUNTRIES = {
    "España", "Portugal", "Reino Unido", "Alemania", "Países Bajos", "Francia",
    "Irlanda", "Suiza", "Italia", "Polonia", "Suecia", "Dinamarca", "Bélgica",
    "Austria", "Estonia", "Finlandia",
}

# Curated remote-friendly open-source companies extracted from timqian/open-source-jobs
OPEN_SOURCE_REMOTE_COMPANIES: tuple[dict[str, Any], ...] = (
    {"name": "Activepieces", "repo": "activepieces/activepieces", "sector": "IA & Datos", "web": "https://www.activepieces.com/careers", "about_es": "Plataforma open-source de automatización con IA."},
    {"name": "Airbyte", "repo": "airbytehq/airbyte", "sector": "IA & Datos", "web": "https://airbyte.com/company/careers", "about_es": "Plataforma open-source de integración de datos y ETL."},
    {"name": "ClickHouse", "repo": "ClickHouse/ClickHouse", "sector": "IA & Datos", "web": "https://clickhouse.com/company/careers", "about_es": "Base de datos analítica OLAP open-source de alto rendimiento."},
    {"name": "Cockroach Labs", "repo": "cockroachdb/cockroach", "sector": "SaaS & Cloud", "web": "https://www.cockroachlabs.com/careers/", "about_es": "Base de datos SQL distribuida cloud-native."},
    {"name": "Dify", "repo": "langgenius/dify", "sector": "IA & Datos", "web": "https://dify.ai/careers", "about_es": "Plataforma open-source para desarrollo de apps y agentes LLM."},
    {"name": "Docker", "repo": "docker/cli", "sector": "SaaS & Cloud", "web": "https://www.docker.com/careers/", "about_es": "Herramientas y plataforma de contenedores para desarrollo."},
    {"name": "Elastic", "repo": "elastic/elasticsearch", "sector": "SaaS & Cloud", "web": "https://www.elastic.co/about/careers/", "about_es": "Motor de búsqueda, observabilidad y seguridad distribuida."},
    {"name": "Grafana Labs", "repo": "grafana/grafana", "sector": "SaaS & Cloud", "web": "https://grafana.com/about/hiring", "about_es": "Observabilidad open-source y analítica de métricas."},
    {"name": "Hugging Face", "repo": "huggingface/transformers", "sector": "IA & Datos", "web": "https://huggingface.co/jobs", "about_es": "Ecosistema open-source líder en modelos de IA."},
    {"name": "LangChain", "repo": "langchain-ai/langchain", "sector": "IA & Datos", "web": "https://www.langchain.com/careers", "about_es": "Framework y plataforma de orquestación para agentes IA."},
    {"name": "Meilisearch", "repo": "meilisearch/meilisearch", "sector": "SaaS & Cloud", "web": "https://www.meilisearch.com/careers", "about_es": "Motor de búsqueda instantánea en Rust."},
    {"name": "MongoDB", "repo": "mongodb/mongo", "sector": "SaaS & Cloud", "web": "https://www.mongodb.com/careers", "about_es": "Base de datos documental líder mundial."},
    {"name": "n8n", "repo": "n8n-io/n8n", "sector": "IA & Datos", "web": "https://n8n.io/careers", "about_es": "Automatización de flujos y agentes en Europa (remoto)."},
    {"name": "Odoo", "repo": "odoo/odoo", "sector": "SaaS & Cloud", "web": "https://www.odoo.com/jobs", "about_es": "Suite ERP empresarial open-source en Python."},
    {"name": "PostHog", "repo": "PostHog/posthog", "sector": "SaaS & Cloud", "web": "https://posthog.com/careers", "about_es": "Analítica de producto open-source all-remote."},
    {"name": "Qdrant", "repo": "qdrant/qdrant", "sector": "IA & Datos", "web": "https://qdrant.tech/careers/", "about_es": "Base de datos vectorial open-source en Rust."},
    {"name": "Raycast", "repo": "raycast/extensions", "sector": "SaaS & Cloud", "web": "https://www.raycast.com/jobs", "about_es": "Productividad y launcher extensible para desarrolladores."},
    {"name": "Sentry", "repo": "getsentry/sentry", "sector": "SaaS & Cloud", "web": "https://sentry.io/careers/", "about_es": "Monitorización de errores y rendimiento de software."},
    {"name": "Supabase", "repo": "supabase/supabase", "sector": "SaaS & Cloud", "web": "https://supabase.com/careers", "about_es": "Plataforma Postgres open-source alternativa a Firebase."},
    {"name": "Tailscale", "repo": "tailscale/tailscale", "sector": "SaaS & Cloud", "web": "https://tailscale.com/careers", "about_es": "Redes privadas WireGuard zero-config."},
    {"name": "Temporal", "repo": "temporalio/temporal", "sector": "SaaS & Cloud", "web": "https://temporal.io/careers", "about_es": "Ejecución durable de workflows distribuidos."},
    {"name": "Vercel", "repo": "vercel/next.js", "sector": "SaaS & Cloud", "web": "https://vercel.com/careers", "about_es": "Infraestructura frontend y cloud IA."},
)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 coordinates."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return round(2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a))), 1)


def resolve_city_coords(city_query: str) -> dict[str, Any] | None:
    """Resolve a city or Spanish region string to coordinates via `geo_offers.GEO_HUBS`."""
    q = (city_query or "").strip()
    if not q:
        return None
    norm = f" {oc.normalize_words(q)} "
    for entry in geo_offers.GEO_HUBS:
        hub_id, city, country, reg, lat, lon, aliases = entry
        if any(f" {al} " in norm for al in aliases) or f" {oc.normalize_words(city)} " in norm:
            return {
                "hub_id": hub_id,
                "city": city,
                "country": country,
                "region_code": reg,
                "lat": lat,
                "lon": lon,
            }
    # Check CCAA regions fallback
    regs = oc.extract_regions(q)
    if regs:
        hid = geo_offers.REGION_CODE_DEFAULT_HUB.get(regs[0])
        if hid:
            for entry in geo_offers.GEO_HUBS:
                if entry[0] == hid:
                    return {
                        "hub_id": entry[0],
                        "city": entry[1],
                        "country": entry[2],
                        "region_code": entry[3],
                        "lat": entry[4],
                        "lon": entry[5],
                    }
    return None


def classify_company_sector(company_obj: dict[str, Any]) -> str:
    """Classify a company dictionary into a normalized Spanish industry sector (0 LLM tokens)."""
    about = company_obj.get("about") if isinstance(company_obj.get("about"), dict) else {}
    raw = " ".join([
        str(company_obj.get("sector") or ""),
        str(company_obj.get("name") or ""),
        str(about.get("es") or company_obj.get("about_es") or ""),
        str(about.get("en") or company_obj.get("about_en") or ""),
    ])
    norm = f" {oc.normalize_words(raw)} "
    if not norm.strip():
        return "Otros"
    for sector_name, signals in SECTOR_RULES:
        for sig in signals:
            if sig in norm:
                return sector_name
    return "SaaS & Cloud" if "tech" in norm or "digital" in norm else "Otros"


def expand_job_title_aliases(
    role_title: str,
    *,
    language: str = "es",
    use_ai: bool = False,
    gateway: lg.LLMGateway | None = None,
) -> list[str]:
    """Return 5-8 market job title equivalents for outreach targeting."""
    base = (role_title or "").strip()
    low = base.lower()
    if any(k in low for k in ("ai", "ml", "machine learning", "llm", "nlp", "inteligencia artificial")):
        family = "ai_engineer"
    elif any(k in low for k in ("embedded", "embebido", "firmware", "rtos", "c++", "radar", "stm32")):
        family = "embedded"
    elif any(k in low for k in ("data", "analytics", "etl", "datos")):
        family = "data"
    elif any(k in low for k in ("devops", "sre", "platform", "cloud", "kubernetes")):
        family = "devops"
    elif any(k in low for k in ("frontend", "front-end", "react", "vue", "angular")):
        family = "frontend"
    elif any(k in low for k in ("backend", "software", "developer", "engineer", "ingeniero", "python", "java")):
        family = "backend"
    else:
        family = "generic"

    pool = list(ROLE_ALIAS_FAMILIES[family])
    if base and all(base.lower() != x.lower() for x in pool):
        pool.insert(0, base)

    if use_ai and base:
        gw = gateway or lg.LLMGateway()
        if lg.gateway_is_alive(gw):
            lang_lbl = "Spanish and English" if (language or "es").lower().startswith("es") else "English"
            prompt = (
                f"List 6 realistic equivalent job titles ({lang_lbl}) used in European tech recruiting "
                f"for '{base}'. Reply ONLY as JSON array of strings."
            )
            try:
                raw = gw.generate(prompt, system_prompt="JSON array of strings only.", tier=2).strip()
                s, e = raw.find("["), raw.rfind("]")
                if s != -1 and e > s:
                    arr = json.loads(raw[s : e + 1])
                    if isinstance(arr, list):
                        for item in arr:
                            txt = str(item).strip()
                            if 3 <= len(txt) <= 60 and all(txt.lower() != x.lower() for x in pool):
                                pool.append(txt)
            except Exception:
                pass

    return pool[:8]


def detect_cv_employers(root: Path | None = None) -> list[dict[str, str]]:
    """Extract normalized past/current employers from `profile/master_resume.json`."""
    base_root = Path(root) if root else ROOT
    try:
        master = resume_schema.load_or_build_master_resume(base_root, persist=False)
    except Exception:
        return []
    out: list[dict[str, str]] = []
    seen_norm: set[str] = set()
    for exp in master.get("experience") or []:
        if not isinstance(exp, dict):
            continue
        raw_comp = str(exp.get("company") or "").strip()
        if not raw_comp:
            continue
        # Handle annotated titles like "Empresa X (Sector Defensa)"
        clean_comp = re.sub(r"\s*\([^)]*\)", "", raw_comp).strip()
        norm = sss.normalize_company_name(clean_comp)
        if norm and norm not in seen_norm:
            seen_norm.add(norm)
            out.append({"name": clean_comp, "raw": raw_comp, "norm": norm})
    return out


def detect_contacted_companies(root: Path | None = None) -> list[dict[str, str]]:
    """Collect companies already contacted via tracker CSV or prior outreach campaigns."""
    base_root = Path(root) if root else ROOT
    found: dict[str, dict[str, str]] = {}

    def _add(comp_name: str, source: str) -> None:
        clean = str(comp_name or "").strip()
        norm = sss.normalize_company_name(clean)
        if norm and norm not in found:
            found[norm] = {"name": clean, "norm": norm, "source": source}

    tracker = base_root / "job_search_tracker.csv"
    if tracker.is_file():
        try:
            with open(tracker, encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f):
                    status = str(row.get("status") or "").strip().lower()
                    if status in ("drafted", "withdrawn", "rejected"):
                        continue
                    _add(row.get("company") or "", "tracker")
        except OSError:
            pass

    camp_dir = base_root / "documents" / "applications" / "campaigns"
    if camp_dir.is_dir():
        for fp in camp_dir.glob("*.json"):
            try:
                cdata = json.loads(fp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for item in cdata.get("items") or []:
                if isinstance(item, dict) and item.get("status") in ("sent_manual", "replied", "interview", "ready"):
                    _add(item.get("company") or "", f"campaign:{fp.stem}")

    return list(found.values())


def _company_matches_norm_set(comp_norm: str, target_norms: set[str]) -> bool:
    if not comp_norm or not target_norms:
        return False
    if comp_norm in target_norms:
        return True
    for tn in target_norms:
        if len(tn) >= 4 and len(comp_norm) >= 4 and (tn in comp_norm or comp_norm in tn):
            return True
    return False


def _company_id(comp: dict[str, Any]) -> str:
    return sss.normalize_company_name(comp.get("name") or "") or re.sub(
        r"[^a-z0-9]+", "", str(comp.get("name") or "").lower()
    )


def _min_distance_km_to_center(comp_cities: list[str], center: dict[str, Any]) -> float | None:
    best: float | None = None
    for c_str in comp_cities or []:
        c_coords = resolve_city_coords(c_str)
        if not c_coords:
            continue
        dist = haversine_km(center["lat"], center["lon"], c_coords["lat"], c_coords["lon"])
        if best is None or dist < best:
            best = dist
    return best


def _extract_company_salary(company_idx: int, data: dict[str, Any], role_slug: str = "software-engineer") -> dict[str, Any] | None:
    company_cells = data.get("company_cells") or {}
    for key in (f"{role_slug}||", "software-engineer||", "||"):
        entries = company_cells.get(key)
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict) and entry.get("c") == company_idx:
                    return sss._format_cell(entry)
    return None


def _role_to_salary_slug(role_title: str) -> str:
    low = (role_title or "").lower()
    if any(k in low for k in ("data", "analytics", "bi")):
        return "data-scientist" if "scien" in low or "ai" in low or "ml" in low else "data-engineer"
    if any(k in low for k in ("devops", "sre", "cloud", "platform")):
        return "devops"
    if any(k in low for k in ("product", "pm")):
        return "product-manager"
    return "software-engineer"


def target_companies(
    *,
    city: str = "",
    radius_km: float = 50.0,
    role_title: str = "",
    sectors_excluded: list[str] | None = None,
    manual_excluded: list[str] | None = None,
    manual_included: list[str] | None = None,
    min_employees: int = 0,
    language: str = "es",
    use_ai_aliases: bool = False,
    include_open_source: bool = False,
    include_yc: bool = False,
    root: Path | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Filter local Spain tech directory by radius + 4 safety exclusion layers."""
    base_root = Path(root) if root else ROOT
    dataset = data if isinstance(data, dict) else sss.load_spain_data(
        cache_path=base_root / "job_scraper" / "spain_salaries_cache.json"
    )
    if not isinstance(dataset, dict):
        return {
            "ok": False,
            "error": "No se pudo cargar spain_salaries_cache.json",
            "companies": [],
            "excluded_companies": [],
            "sector_breakdown": [],
        }

    center = resolve_city_coords(city) if (city or "").strip() else None
    rad = float(radius_km or 0.0)

    cv_employers = detect_cv_employers(base_root)
    cv_norms = {e["norm"] for e in cv_employers if e.get("norm")}

    contacted = detect_contacted_companies(base_root)
    contacted_norms = {e["norm"] for e in contacted if e.get("norm")}

    sec_excl = {str(s).strip() for s in (sectors_excluded or []) if str(s).strip()}
    man_excl = {sss.normalize_company_name(str(x)) or str(x).strip().lower() for x in (manual_excluded or []) if str(x).strip()}
    man_incl = {sss.normalize_company_name(str(x)) or str(x).strip().lower() for x in (manual_included or []) if str(x).strip()}

    role_slug = _role_to_salary_slug(role_title)
    aliases = expand_job_title_aliases(role_title, language=language, use_ai=use_ai_aliases)

    raw_companies = list(dataset.get("companies") or [])
    existing_ids = {_company_id(c) for c in raw_companies if isinstance(c, dict) and c.get("name")}
    city_low = str(city or "").lower()
    if include_open_source or "remoto" in city_low or "remote" in city_low:
        for os_comp in OPEN_SOURCE_REMOTE_COMPANIES:
            os_id = _company_id(os_comp)
            if os_id and os_id not in existing_ids:
                existing_ids.add(os_id)
                raw_companies.append({
                    "name": os_comp["name"],
                    "cities": ["Remoto"],
                    "sector": os_comp["sector"],
                    "web": os_comp["web"],
                    "repo": os_comp["repo"],
                    "about": {"es": os_comp["about_es"], "en": os_comp["about_es"]},
                    "size": "Open Source",
                    "n": 1,
                })
    if include_yc:
        try:
            import yc_directory_sync as _yc_sync
            yc_cached = _yc_sync.load_yc_companies(root=base_root, auto_sync=False)
            for ycc in yc_cached.get("companies") or []:
                if not isinstance(ycc, dict) or not ycc.get("is_hiring"):
                    continue
                yid = _company_id(ycc)
                if not yid or yid in existing_ids:
                    continue
                existing_ids.add(yid)
                yc_cities = ["Remoto"] if ycc.get("is_remote") else [c.strip() for c in str(ycc.get("all_locations") or "").split(",") if c.strip()][:2]
                raw_companies.append({
                    "name": ycc["name"],
                    "cities": yc_cities or ["Global"],
                    "sector": ycc.get("industry") or "Tech",
                    "web": ycc.get("website") or "",
                    "about": {"es": ycc.get("one_liner") or "", "en": ycc.get("one_liner") or ""},
                    "size": f"YC {ycc.get('batch') or ''}".strip(),
                    "employees": ycc.get("team_size") or None,
                    "n": 1,
                })
        except Exception:
            pass
    sector_counter: Counter[str] = Counter()
    sector_excluded_counter: Counter[str] = Counter()
    eligible: list[dict[str, Any]] = []
    excluded_list: list[dict[str, Any]] = []
    ex_counts = {"cv_employer": 0, "already_contacted": 0, "sector": 0, "manual": 0}
    medians: list[float] = []

    for idx, comp in enumerate(raw_companies):
        if not isinstance(comp, dict):
            continue
        name = str(comp.get("name") or "").strip()
        if not name:
            continue
        cid = _company_id(comp)
        comp_cities = [str(c).strip() for c in (comp.get("cities") or []) if str(c).strip()]

        emp_count = comp.get("employees")
        if min_employees > 0 and isinstance(emp_count, (int, float)) and emp_count < min_employees:
            continue

        dist_km: float | None = None
        if center and rad > 0:
            dist_km = _min_distance_km_to_center(comp_cities, center)
            if dist_km is None or dist_km > rad:
                continue

        sector = classify_company_sector(comp)
        sector_counter[sector] += 1

        about = comp.get("about") if isinstance(comp.get("about"), dict) else {}
        about_es = str(about.get("es") or "").strip()
        about_en = str(about.get("en") or "").strip()
        salary = _extract_company_salary(idx, dataset, role_slug=role_slug)

        item = {
            "id": cid,
            "name": name,
            "cities": comp_cities,
            "distance_km": dist_km,
            "sector": sector,
            "size": comp.get("size") or "",
            "employees": emp_count,
            "web": comp.get("web") or comp.get("url") or "",
            "linkedin": comp.get("linkedin") or "",
            "about_es": about_es,
            "about_en": about_en,
            "salary": salary,
            "submissions": comp.get("n") or 0,
        }

        # Check 4 safety exclusion layers (unless explicitly reintegrated via manual_included)
        excl_reason: str | None = None
        excl_detail = ""
        if cid not in man_incl:
            if _company_matches_norm_set(cid, cv_norms):
                excl_reason = "cv_employer"
                excl_detail = "Empleador detectado en tu CV"
            elif _company_matches_norm_set(cid, contacted_norms):
                excl_reason = "already_contacted"
                excl_detail = "Ya contactada o en Postulaciones"
            elif cid in man_excl:
                excl_reason = "manual"
                excl_detail = "Excluida manualmente"
            elif sector in sec_excl:
                excl_reason = "sector"
                excl_detail = f"Sector excluido ({sector})"

        if excl_reason:
            ex_counts[excl_reason] += 1
            if excl_reason == "sector":
                sector_excluded_counter[sector] += 1
            item["exclusion_reason"] = excl_reason
            item["exclusion_detail"] = excl_detail
            excluded_list.append(item)
            continue

        if salary and isinstance(salary.get("median_eur"), (int, float)):
            medians.append(float(salary["median_eur"]))
        eligible.append(item)

    # Rank eligible companies: closer distance first, then has salary/submissions, then name
    eligible.sort(key=lambda c: (
        c["distance_km"] if c["distance_km"] is not None else 9999.0,
        -int(bool(c.get("salary"))),
        -(int(c.get("submissions") or 0)),
        c["name"].lower(),
    ))

    sector_breakdown = [
        {
            "sector": sec,
            "total": cnt,
            "active": max(0, cnt - sector_excluded_counter.get(sec, 0) - sum(1 for e in excluded_list if e["sector"] == sec and e["exclusion_reason"] != "sector")),
            "excluded": sec in sec_excl,
        }
        for sec, cnt in sector_counter.most_common()
    ]

    median_market = round(sum(medians) / len(medians)) if medians else None

    return {
        "ok": True,
        "query": {
            "city": center["city"] if center else (city or "Toda España"),
            "radius_km": rad if center and rad > 0 else None,
            "role_title": role_title,
        },
        "aliases": aliases,
        "market_highlights": {
            "total_in_area": len(eligible) + len(excluded_list),
            "eligible_count": len(eligible),
            "excluded_count": len(excluded_list),
            "avg_median_eur": median_market,
            "top_cities": [ct for ct, _ in Counter(c for co in eligible for c in co["cities"]).most_common(6)],
        },
        "exclusions_summary": {
            "cv_employers_detected": [e["name"] for e in cv_employers],
            "contacted_detected": [e["name"] for e in contacted],
            "counts": ex_counts,
        },
        "sector_breakdown": sector_breakdown,
        "companies": eligible,
        "excluded_companies": excluded_list,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AutoJob Hidden Market / Spontaneous Company Targeting.")
    parser.add_argument("--city", default="", help="Center city (e.g. Madrid, Vigo, Barcelona)")
    parser.add_argument("--radius", type=float, default=50.0, help="Radius in km (0 for all Spain)")
    parser.add_argument("--role", default="AI Engineer", help="Target role title")
    args = parser.parse_args(argv)
    res = target_companies(city=args.city, radius_km=args.radius, role_title=args.role)
    summary = {k: v for k, v in res.items() if k not in ("companies", "excluded_companies")}
    summary["sample_companies"] = [c["name"] for c in res.get("companies", [])[:15]]
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
