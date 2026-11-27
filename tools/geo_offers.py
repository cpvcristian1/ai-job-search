#!/usr/bin/env python3
"""100% offline geographic geocoder, remote hiring jurisdiction resolver,
direct ATS detector, and map cluster aggregator for AutoJob (stdlib only).

Clean-room implementation of the high-signal UX patterns identified in
`map.rezi.ai`:
  1. Explicit Remote Hiring Jurisdiction: even when a role is 100% remote,
     always disclose the payroll/tax/contracting jurisdiction (e.g.
     "Remoto · España (Madrid)", "Remoto · España", "Remoto · Europa / EMEA",
     "Remoto · Global / Worldwide") so candidates never apply blind to US-only or
     country-locked remote roles.
  2. Direct ATS Detection: classify posting URLs by ATS engine (`greenhouse`,
     `ashby`, `lever`, `workday`, `smartrecruiters`, `workable`, `teamtailor`,
     `recruitee`, `bamboohr`, `personio`, `icims`, `successfactors`, `taleo`,
     `factorial`, `direct_careers`, or aggregator) and flag `is_direct_ats`.
  3. Multi-Hub Geographic Clustering & Concentric Point Scaling: resolve offers
     to city/hub coordinates across Spain (all 19 CCAA), Portugal, Europe,
     Americas, and Global/EMEA remote hubs, and aggregate cluster metrics
     (`count`, `avg_match_pct`, `top_companies`, `top_skills`, `workplace`
     breakdown) with `best_match` vs `newest_first` sorting.
"""

from __future__ import annotations

import re
import sys
import urllib.parse
from collections import Counter
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import offer_classify as oc

# ---------------------------------------------------------------------------
# Coordinate catalogue: Spain (all 19 CCAA + key tech hubs), Portugal, Europe,
# Americas, and virtual Remote Hubs for offers without a physical city.
# Each entry: (id, city_label, country_label, region_code, lat, lon, aliases)
# ---------------------------------------------------------------------------
GEO_HUBS: tuple[tuple[str, str, str, str, float, float, tuple[str, ...]], ...] = (
    # --- Spain (ES) ---
    ("es-madrid", "Madrid", "España", "MD", 40.4168, -3.7038, (
        "madrid", "alcobendas", "las rozas", "pozuelo", "getafe", "tres cantos",
        "boadilla", "leganes", "alcorcon", "mostoles", "torrejon", "majadahonda",
    )),
    ("es-barcelona", "Barcelona", "España", "CT", 41.3874, 2.1686, (
        "barcelona", "sant cugat", "sabadell", "terrassa", "hospitalet",
        "badalona", "cornella", "mataro", "esplugues",
    )),
    ("es-girona", "Girona", "España", "CT", 41.9794, 2.8214, ("girona", "gerona")),
    ("es-tarragona", "Tarragona", "España", "CT", 41.1189, 1.2445, ("tarragona", "reus")),
    ("es-lleida", "Lleida", "España", "CT", 41.6176, 0.6200, ("lleida", "lerida")),
    ("es-vigo", "Vigo", "España", "GA", 42.2406, -8.7207, ("vigo", "porrino", "redondela")),
    ("es-coruna", "A Coruña", "España", "GA", 43.3623, -8.4115, (
        "a coruna", "la coruna", "coruna", "arteixo", "oleiros", "ferrol",
    )),
    ("es-santiago", "Santiago de Compostela", "España", "GA", 42.8782, -8.5448, (
        "santiago de compostela", "compostela",
    )),
    ("es-pontevedra", "Pontevedra", "España", "GA", 42.4310, -8.6444, ("pontevedra",)),
    ("es-ourense", "Ourense", "España", "GA", 42.3358, -7.8639, ("ourense", "orense")),
    ("es-lugo", "Lugo", "España", "GA", 43.0097, -7.5568, ("lugo",)),
    ("es-malaga", "Málaga", "España", "AN", 36.7213, -4.4214, ("malaga", "marbella")),
    ("es-sevilla", "Sevilla", "España", "AN", 37.3891, -5.9845, ("sevilla", "seville")),
    ("es-granada", "Granada", "España", "AN", 37.1773, -3.5986, ("granada",)),
    ("es-cordoba", "Córdoba", "España", "AN", 37.8882, -4.7794, ("cordoba",)),
    ("es-cadiz", "Cádiz", "España", "AN", 36.5271, -6.2886, ("cadiz", "jerez")),
    ("es-almeria", "Almería", "España", "AN", 36.8340, -2.4637, ("almeria",)),
    ("es-huelva", "Huelva", "España", "AN", 37.2614, -6.9447, ("huelva",)),
    ("es-jaen", "Jaén", "España", "AN", 37.7796, -3.7849, ("jaen",)),
    ("es-valencia", "Valencia", "España", "VC", 39.4699, -0.3763, (
        "valencia", "paterna",
    )),
    ("es-alicante", "Alicante", "España", "VC", 38.3452, -0.4810, ("alicante", "alacant", "elche", "elx")),
    ("es-castellon", "Castellón", "España", "VC", 39.9864, -0.0513, ("castellon", "castello")),
    ("es-bilbao", "Bilbao", "España", "PV", 43.2630, -2.9350, (
        "bilbao", "bizkaia", "vizcaya", "zamudio", "derio", "getxo", "barakaldo",
    )),
    ("es-donostia", "Donostia / San Sebastián", "España", "PV", 43.3183, -1.9812, (
        "san sebastian", "donostia", "gipuzkoa", "guipuzcoa", "arrasate", "mondragon",
    )),
    ("es-vitoria", "Vitoria-Gasteiz", "España", "PV", 42.8467, -2.6716, ("vitoria", "gasteiz", "alava", "araba")),
    ("es-zaragoza", "Zaragoza", "España", "AR", 41.6488, -0.8891, ("zaragoza", "huesca", "teruel")),
    ("es-oviedo", "Oviedo", "España", "AS", 43.3619, -5.8494, ("oviedo",)),
    ("es-gijon", "Gijón", "España", "AS", 43.5322, -5.6611, ("gijon", "aviles")),
    ("es-santander", "Santander", "España", "CB", 43.4623, -3.8099, ("santander",)),
    ("es-valladolid", "Valladolid", "España", "CL", 41.6523, -4.7245, ("valladolid",)),
    ("es-leon", "León", "España", "CL", 42.5987, -5.5671, ("leon", "ponferrada")),
    ("es-salamanca", "Salamanca", "España", "CL", 40.9701, -5.6635, ("salamanca",)),
    ("es-burgos", "Burgos", "España", "CL", 42.3440, -3.6969, ("burgos", "segovia", "avila", "palencia", "zamora", "soria")),
    ("es-toledo", "Toledo", "España", "CM", 39.8628, -4.0273, (
        "toledo", "albacete", "ciudad real", "guadalajara", "cuenca",
    )),
    ("es-murcia", "Murcia", "España", "MU", 37.9922, -1.1307, ("murcia", "cartagena")),
    ("es-palma", "Palma de Mallorca", "España", "IB", 39.5696, 2.6502, (
        "palma", "mallorca", "majorca", "ibiza", "menorca",
    )),
    ("es-las-palmas", "Las Palmas", "España", "CN", 28.1235, -15.4363, ("las palmas", "gran canaria")),
    ("es-tenerife", "Santa Cruz de Tenerife", "España", "CN", 28.4636, -16.2518, ("tenerife", "santa cruz de tenerife")),
    ("es-pamplona", "Pamplona", "España", "NC", 42.8125, -1.6458, ("pamplona", "iruna")),
    ("es-logrono", "Logroño", "España", "RI", 42.4627, -2.4450, ("logrono",)),
    ("es-badajoz", "Badajoz", "España", "EX", 38.8794, -6.9707, ("badajoz", "caceres", "merida")),
    ("es-ceuta", "Ceuta", "España", "CE", 35.8894, -5.3213, ("ceuta",)),
    ("es-melilla", "Melilla", "España", "ML", 35.2923, -2.9381, ("melilla",)),

    # --- Portugal & Europe ---
    ("pt-lisbon", "Lisboa", "Portugal", "PT", 38.7223, -9.1393, ("lisbon", "lisboa", "oeiras", "cascais")),
    ("pt-porto", "Porto", "Portugal", "PT", 41.1579, -8.6291, ("porto", "oporto", "braga", "coimbra", "aveiro")),
    ("uk-london", "Londres", "Reino Unido", "UK", 51.5072, -0.1276, ("london", "londres", "cambridge", "manchester", "edinburgh", "uk", "united kingdom")),
    ("de-berlin", "Berlín", "Alemania", "DE", 52.5200, 13.4050, ("berlin", "hamburg", "cologne", "koln")),
    ("de-munich", "Múnich", "Alemania", "DE", 48.1351, 11.5820, ("munich", "munchen", "frankfurt", "stuttgart")),
    ("nl-amsterdam", "Ámsterdam", "Países Bajos", "NL", 52.3676, 4.9041, ("amsterdam", "rotterdam", "eindhoven", "utrecht", "netherlands", "holland")),
    ("fr-paris", "París", "Francia", "FR", 48.8566, 2.3522, ("paris", "lyon", "toulouse", "nantes", "france", "francia")),
    ("ie-dublin", "Dublín", "Irlanda", "IE", 53.3498, -6.2603, ("dublin", "cork", "ireland", "irlanda")),
    ("ch-zurich", "Zúrich", "Suiza", "CH", 47.3769, 8.5417, ("zurich", "geneva", "lausanne", "basel", "bern", "switzerland", "suiza", "swisscom")),
    ("it-milan", "Milán", "Italia", "IT", 45.4642, 9.1900, ("milan", "milano", "bergamo", "rome", "roma", "turin", "italy", "italia")),
    ("pl-warsaw", "Varsovia", "Polonia", "PL", 52.2297, 21.0122, ("warsaw", "krakow", "wroclaw", "poland", "polonia")),
    ("se-stockholm", "Estocolmo", "Suecia", "SE", 59.3293, 18.0686, ("stockholm", "gothenburg", "malmo", "sweden", "suecia")),
    ("dk-copenhagen", "Copenhague", "Dinamarca", "DK", 55.6761, 12.5683, ("copenhagen", "aarhus", "odense", "aalborg", "denmark", "dinamarca")),
    ("be-brussels", "Bruselas", "Bélgica", "BE", 50.8503, 4.3517, ("brussels", "antwerp", "ghent", "belgium", "belgica", "luxembourg")),
    ("at-vienna", "Viena", "Austria", "AT", 48.2082, 16.3738, ("vienna", "wien", "austria")),
    ("ee-tallinn", "Tallin", "Estonia", "EE", 59.4370, 24.7536, ("tallinn", "tartu", "estonia")),
    ("fi-helsinki", "Helsinki", "Finlandia", "FI", 60.1699, 24.9384, ("helsinki", "finland", "norway", "oslo")),

    # --- Americas & Rest of World ---
    ("us-sf", "San Francisco / US West", "EE. UU.", "US", 37.7749, -122.4194, ("san francisco", "silicon valley", "palo alto", "mountain view", "seattle", "california")),
    ("us-ny", "Nueva York / US East", "EE. UU.", "US", 40.7128, -74.0060, ("new york", "nyc", "boston", "austin", "chicago", "miami")),
    ("ca-toronto", "Toronto / Canadá", "Canadá", "CA", 43.6532, -79.3832, ("toronto", "vancouver", "montreal", "canada")),
    ("latam-hub", "LATAM Hub", "LATAM", "LATAM", -23.5505, -46.6333, ("mexico", "chile", "colombia", "argentina", "brazil", "brasil", "peru", "uruguay", "latam")),
)

# Virtual hubs when only country/macro-region is known
VIRTUAL_HUBS: dict[str, dict[str, Any]] = {
    "es-remote": {
        "id": "es-remote",
        "city": "España (Remoto Nacional)",
        "country": "España",
        "region_code": "ES",
        "lat": 40.0000,
        "lon": -4.0000,
        "is_virtual_hub": True,
    },
    "pt-remote": {
        "id": "pt-remote",
        "city": "Portugal (Hub)",
        "country": "Portugal",
        "region_code": "PT",
        "lat": 39.5000,
        "lon": -8.2000,
        "is_virtual_hub": True,
    },
    "de-remote": {
        "id": "de-remote",
        "city": "Alemania (Hub)",
        "country": "Alemania",
        "region_code": "DE",
        "lat": 51.1657,
        "lon": 10.4515,
        "is_virtual_hub": True,
    },
    "eu-emea": {
        "id": "eu-emea",
        "city": "Europa / EMEA (Remoto)",
        "country": "Europa / EMEA",
        "region_code": "EU",
        "lat": 46.8000,
        "lon": 4.2000,
        "is_virtual_hub": True,
    },
    "us-remote": {
        "id": "us-remote",
        "city": "EE. UU. (Solo US)",
        "country": "EE. UU.",
        "region_code": "US",
        "lat": 38.9072,
        "lon": -77.0369,
        "is_virtual_hub": True,
    },
    "global-remote": {
        "id": "global-remote",
        "city": "Global / Worldwide (Remoto)",
        "country": "Global",
        "region_code": "GLOBAL",
        "lat": 35.8000,
        "lon": -11.5000,
        "is_virtual_hub": True,
    },
}

REGION_CODE_DEFAULT_HUB: dict[str, str] = {
    "MD": "es-madrid",
    "CT": "es-barcelona",
    "GA": "es-vigo",
    "AN": "es-malaga",
    "VC": "es-valencia",
    "PV": "es-bilbao",
    "AR": "es-zaragoza",
    "AS": "es-oviedo",
    "CB": "es-santander",
    "CL": "es-valladolid",
    "CM": "es-toledo",
    "CN": "es-las-palmas",
    "IB": "es-palma",
    "MU": "es-murcia",
    "NC": "es-pamplona",
    "RI": "es-logrono",
    "EX": "es-badajoz",
    "CE": "es-ceuta",
    "ML": "es-melilla",
}

# Known ATS host patterns for direct-ATS transparency
_ATS_HOST_PATTERNS: tuple[tuple[str, str, bool], ...] = (
    ("greenhouse.io", "greenhouse", True),
    ("ashbyhq.com", "ashby", True),
    ("lever.co", "lever", True),
    ("myworkdayjobs.com", "workday", True),
    ("myworkdaysite.com", "workday", True),
    ("smartrecruiters.com", "smartrecruiters", True),
    ("workable.com", "workable", True),
    ("teamtailor.com", "teamtailor", True),
    ("recruitee.com", "recruitee", True),
    ("bamboohr.com", "bamboohr", True),
    ("personio.de", "personio", True),
    ("personio.com", "personio", True),
    ("icims.com", "icims", True),
    ("successfactors.com", "successfactors", True),
    ("successfactors.eu", "successfactors", True),
    ("taleo.net", "taleo", True),
    ("factorialhr.com", "factorial", True),
    ("pinpointhq.com", "pinpoint", True),
    ("hibob.com", "hibob", True),
    ("jobvite.com", "jobvite", True),
    ("breezy.hr", "breezy", True),
    ("join.com", "join", True),
)

_AGGREGATOR_HOSTS: tuple[tuple[str, str], ...] = (
    ("linkedin.com", "linkedin"),
    ("remoteok.com", "remoteok"),
    ("remotive.com", "remotive"),
    ("workingnomads.com", "workingnomads"),
    ("himalayas.app", "himalayas"),
    ("jobicy.com", "jobicy"),
    ("getonbrd.com", "getonboard"),
    ("landing.jobs", "landingjobs"),
    ("infojobs.net", "infojobs"),
    ("indeed.com", "indeed"),
)


def detect_ats_provider(url: str, portal: str = "") -> dict[str, Any]:
    """Classify an offer URL into its underlying ATS provider and direct-ATS flag."""
    raw_url = str(url or "").strip()
    portal_low = str(portal or "").strip().lower()
    host = ""
    if raw_url:
        try:
            host = (urllib.parse.urlparse(raw_url).hostname or "").lower()
        except ValueError:
            host = ""

    for domain_suffix, provider, is_direct in _ATS_HOST_PATTERNS:
        if host == domain_suffix or host.endswith("." + domain_suffix):
            return {
                "ats_provider": provider,
                "ats_label": provider.capitalize(),
                "is_direct_ats": is_direct,
            }

    for domain_suffix, agg_name in _AGGREGATOR_HOSTS:
        if host == domain_suffix or host.endswith("." + domain_suffix):
            return {
                "ats_provider": agg_name,
                "ats_label": agg_name.capitalize(),
                "is_direct_ats": False,
            }

    if host.startswith(("careers.", "jobs.", "empleo.", "talent.", "join.")):
        return {
            "ats_provider": "direct_careers",
            "ats_label": "Portal Corporativo",
            "is_direct_ats": True,
        }

    if portal_low == "spanish-top-tech":
        return {
            "ats_provider": "direct_careers",
            "ats_label": "ATS Directo",
            "is_direct_ats": True,
        }

    return {
        "ats_provider": portal_low or "portal",
        "ats_label": (portal_low or "Portal").capitalize(),
        "is_direct_ats": False,
    }


def _hub_dict(entry: tuple[str, str, str, str, float, float, tuple[str, ...]]) -> dict[str, Any]:
    hub_id, city, country, reg, lat, lon, _ = entry
    return {
        "id": hub_id,
        "city": city,
        "country": country,
        "region_code": reg,
        "lat": lat,
        "lon": lon,
        "is_virtual_hub": False,
    }


def _match_hubs_in_text(text: str) -> list[dict[str, Any]]:
    """Find all matching geographic hubs in `text`, prioritizing Spanish hubs."""
    norm = f" {oc.normalize_words(text)} "
    if not norm.strip():
        return []
    matches: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for entry in GEO_HUBS:
        hub_id, _, _, _, _, _, aliases = entry
        if hub_id in seen_ids:
            continue
        for alias in aliases:
            if f" {alias} " in norm:
                matches.append(_hub_dict(entry))
                seen_ids.add(hub_id)
                break
    # Prioritize Spanish & Portuguese hubs when multi-location strings include Spain + abroad
    matches.sort(key=lambda h: (0 if h["id"].startswith("es-") else (1 if h["id"].startswith("pt-") else 2)))
    return matches


def geolocate_offer(offer: dict[str, Any], company_cities: list[str] | None = None) -> dict[str, Any]:
    """Resolve an offer's geographic hub, coordinates, remote hiring jurisdiction, and ATS provider.

    Follows the Rezi Map rule: even when `workplace == "remote"`, always compute
    `hiring_jurisdiction` so the candidate sees where the company legally hires from.
    """
    loc_raw = str(offer.get("location") or "").strip()
    title_raw = str(offer.get("title") or "").strip()
    portal_raw = str(offer.get("portal") or "").strip()
    url_raw = str(offer.get("url") or "").strip()
    regions = offer.get("regions") if isinstance(offer.get("regions"), list) else oc.extract_regions(loc_raw)
    workplace = str(offer.get("workplace") or "").lower()
    if not workplace or workplace == "unknown":
        workplace = "remote" if offer.get("remote") is True else oc.extract_workplace(title_raw, loc_raw, "")
    is_remote = bool(offer.get("remote")) or workplace == "remote"

    # 1. Try direct city/hub match in location, regions, company headquarters, then title
    hubs = _match_hubs_in_text(loc_raw)
    if not hubs and regions:
        for reg in regions:
            hid = REGION_CODE_DEFAULT_HUB.get(reg)
            if hid:
                for entry in GEO_HUBS:
                    if entry[0] == hid:
                        hubs.append(_hub_dict(entry))
                        break
    if not hubs and company_cities:
        hubs = _match_hubs_in_text(" ".join(company_cities))
    if not hubs:
        hubs = _match_hubs_in_text(title_raw)

    norm_loc = f" {oc.normalize_words(loc_raw)} "

    # 2. Macro-region fallback when no specific city matched (explicit location text wins over portal)
    loc_stripped = norm_loc.strip()
    primary_hub: dict[str, Any]
    if hubs:
        primary_hub = hubs[0]
    elif any(k in norm_loc for k in (" spain ", " espana ")) or loc_stripped == "es":
        primary_hub = dict(VIRTUAL_HUBS["es-remote"])
    elif any(k in norm_loc for k in (" us only ", " usa ", " united states ", " north america ")) or loc_stripped == "us":
        primary_hub = dict(VIRTUAL_HUBS["us-remote"])
    elif any(k in norm_loc for k in (" europe ", " europa ", " emea ", " cet ", " cest ")) or loc_stripped == "eu":
        primary_hub = dict(VIRTUAL_HUBS["eu-emea"])
    elif any(k in norm_loc for k in (" portugal ",)) or loc_stripped == "pt":
        primary_hub = dict(VIRTUAL_HUBS["pt-remote"])
    elif any(k in norm_loc for k in (" germany ", " alemania ", " deutschland ")) or loc_stripped == "de":
        primary_hub = dict(VIRTUAL_HUBS["de-remote"])
    elif portal_raw == "spanish-top-tech":
        primary_hub = dict(VIRTUAL_HUBS["es-remote"])
    elif portal_raw == "landingjobs":
        primary_hub = dict(VIRTUAL_HUBS["pt-remote"])
    else:
        primary_hub = dict(VIRTUAL_HUBS["global-remote"])

    # 3. Build transparent Hiring Jurisdiction label (Rezi Map pattern)
    city = primary_hub["city"]
    country = primary_hub["country"]
    all_cities = [h["city"] for h in hubs[:3]]

    if is_remote:
        if primary_hub["id"].startswith("es-") and not primary_hub.get("is_virtual_hub"):
            city_list = ", ".join(all_cities)
            jurisdiction = f"Remoto · España ({city_list})"
            jurisdiction_scope = "ES"
        elif primary_hub["id"] == "es-remote":
            jurisdiction = "Remoto · España"
            jurisdiction_scope = "ES"
        elif primary_hub["id"].startswith("pt-"):
            jurisdiction = f"Remoto · Portugal ({city})" if not primary_hub.get("is_virtual_hub") else "Remoto · Portugal"
            jurisdiction_scope = "EU"
        elif primary_hub["id"] == "eu-emea" or any(k in norm_loc for k in (" emea ", " europe ", " europa ", " eu ")):
            jurisdiction = "Remoto · Europa / EMEA"
            jurisdiction_scope = "EU"
        elif primary_hub["id"] == "us-remote" or " us only " in norm_loc:
            jurisdiction = "Remoto · EE. UU. (US Only)"
            jurisdiction_scope = "US"
        elif primary_hub["id"] == "latam-hub" or portal_raw == "getonboard":
            jurisdiction = f"Remoto · LATAM ({loc_raw or 'Regional'})" if loc_raw and loc_raw.lower() != "remote" else "Remoto · LATAM / Global"
            jurisdiction_scope = "LATAM"
        elif not primary_hub.get("is_virtual_hub"):
            jurisdiction = f"Remoto · {country} ({city})"
            jurisdiction_scope = "EU" if primary_hub["region_code"] not in ("US", "CA", "LATAM") else primary_hub["region_code"]
        else:
            jurisdiction = "Remoto · Global / Worldwide"
            jurisdiction_scope = "GLOBAL"
    elif workplace == "hybrid":
        city_list = ", ".join(all_cities) if all_cities else city
        jurisdiction = f"Híbrido · {city_list} ({country})"
        jurisdiction_scope = "ES" if country == "España" else primary_hub["region_code"]
    else:
        city_list = ", ".join(all_cities) if all_cities else city
        jurisdiction = f"Presencial · {city_list} ({country})"
        jurisdiction_scope = "ES" if country == "España" else primary_hub["region_code"]

    ats_info = detect_ats_provider(url_raw, portal_raw)

    return {
        "hub_id": primary_hub["id"],
        "city": city,
        "all_cities": all_cities or [city],
        "country": country,
        "region_code": primary_hub["region_code"],
        "lat": primary_hub["lat"],
        "lon": primary_hub["lon"],
        "is_virtual_hub": bool(primary_hub.get("is_virtual_hub")),
        "hiring_jurisdiction": jurisdiction,
        "jurisdiction_scope": jurisdiction_scope,
        "ats_provider": ats_info["ats_provider"],
        "ats_label": ats_info["ats_label"],
        "is_direct_ats": ats_info["is_direct_ats"],
    }


def _offer_match_score(offer: dict[str, Any]) -> float:
    """Compute unified 0..100 match metric for sorting and marker coloring."""
    rank = offer.get("rank_score")
    kw = offer.get("keyword_coverage_pct")
    has_rank = isinstance(rank, (int, float)) and rank >= 0
    has_kw = isinstance(kw, (int, float)) and kw >= 0
    calibrated_rank = has_rank and (bool(offer.get("rank_verdict")) or float(rank) >= 30.0)

    kw_eff: float | None = None
    if has_kw:
        kw_val = float(kw)
        matched = offer.get("matched_skills")
        if isinstance(matched, list) and kw_val > 0:
            # Penalize single-keyword 100% coincidences below multi-skill profile matches
            conf = 0.68 + 0.32 * min(1.0, len(matched) / 3.0)
            kw_eff = round(min(99.0, kw_val * conf), 1)
        else:
            kw_eff = round(kw_val, 1)

    if calibrated_rank and kw_eff is not None:
        return round(0.55 * float(rank) + 0.45 * kw_eff, 1)
    if kw_eff is not None and kw_eff > 0:
        if has_rank:
            return max(kw_eff, round(float(rank), 1))
        return kw_eff
    if has_rank:
        return round(float(rank), 1)
    if kw_eff is not None:
        return kw_eff
    fit_map = {"high": 82.0, "medium": 60.0, "low": 35.0}
    return fit_map.get(str(offer.get("fit") or "").lower(), 40.0)


def sort_offers(offers: list[dict[str, Any]], sort_by: str = "best_match") -> list[dict[str, Any]]:
    """Sort offers by `best_match` (Rezi Map default) or `newest_first`."""
    mode = (sort_by or "best_match").strip().lower()
    if mode == "newest_first":
        return sorted(
            offers,
            key=lambda o: (
                str(o.get("first_seen") or o.get("date") or ""),
                _offer_match_score(o),
            ),
            reverse=True,
        )
    return sorted(
        offers,
        key=lambda o: (
            _offer_match_score(o),
            1 if (o.get("geo") or {}).get("jurisdiction_scope") == "ES" else 0,
            1 if o.get("is_direct_ats") else 0,
            str(o.get("first_seen") or ""),
        ),
        reverse=True,
    )


def build_offers_map_payload(
    offers: list[dict[str, Any]],
    *,
    query: str = "",
    workplace: str = "",
    seniority: str = "",
    skill: str = "",
    portal: str = "",
    ats_provider: str = "",
    hub_id: str = "",
    only_remote: bool = False,
    only_direct_ats: bool = False,
    sort_by: str = "best_match",
) -> dict[str, Any]:
    """Filter, sort, and aggregate offers into geographic clusters for the Interactive Job Map."""
    q_low = (query or "").strip().lower()
    wp_low = (workplace or "").strip().lower()
    sen_low = (seniority or "").strip().lower()
    sk_low = (skill or "").strip().lower()
    port_low = (portal or "").strip().lower()
    ats_low = (ats_provider or "").strip().lower()
    hub_low = (hub_id or "").strip().lower()

    enriched: list[dict[str, Any]] = []
    for raw in offers or []:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        geo = item.get("geo") if isinstance(item.get("geo"), dict) else geolocate_offer(item)
        item["geo"] = geo
        item["hiring_jurisdiction"] = geo["hiring_jurisdiction"]
        item["ats_provider"] = geo["ats_provider"]
        item["ats_label"] = geo["ats_label"]
        item["is_direct_ats"] = geo["is_direct_ats"]
        item["unified_match_pct"] = _offer_match_score(item)

        if only_remote and not (item.get("remote") or item.get("workplace") == "remote"):
            continue
        if only_direct_ats and not item["is_direct_ats"]:
            continue
        if wp_low and str(item.get("workplace") or "").lower() != wp_low:
            continue
        if sen_low and str(item.get("seniority") or "").lower() != sen_low:
            continue
        if port_low and str(item.get("portal") or "").lower() != port_low:
            continue
        if ats_low and str(item.get("ats_provider") or "").lower() != ats_low:
            continue
        if sk_low:
            all_sk = [str(s).lower() for s in (item.get("skills") or []) + (item.get("matched_skills") or []) + (item.get("gap_skills") or [])]
            if not any(sk_low == s or sk_low in s for s in all_sk):
                continue
        if q_low:
            hay = " ".join([
                str(item.get("title") or ""),
                str(item.get("company") or ""),
                str(item.get("location") or ""),
                str(item.get("hiring_jurisdiction") or ""),
                str(item.get("description") or "")[:400],
                str(item.get("ats_label") or ""),
                str(item.get("ats_provider") or ""),
                " ".join(str(s) for s in (item.get("skills") or [])),
                " ".join(str(s) for s in (item.get("matched_skills") or [])),
                " ".join(str(s) for s in (item.get("gap_skills") or [])),
            ]).lower()
            or_terms = [part.strip() for part in q_low.split("|") if part.strip()] if "|" in q_low else [q_low]
            if not any(term in hay for term in or_terms):
                continue

        enriched.append(item)

    sorted_all = sort_offers(enriched, sort_by=sort_by)

    clusters_by_id: dict[str, dict[str, Any]] = {}
    for item in sorted_all:
        geo = item["geo"]
        cid = geo["hub_id"]
        if cid not in clusters_by_id:
            clusters_by_id[cid] = {
                "id": cid,
                "city": geo["city"],
                "country": geo["country"],
                "region_code": geo["region_code"],
                "lat": geo["lat"],
                "lon": geo["lon"],
                "is_virtual_hub": geo["is_virtual_hub"],
                "count": 0,
                "remote_count": 0,
                "hybrid_count": 0,
                "onsite_count": 0,
                "direct_ats_count": 0,
                "_match_sum": 0.0,
                "_companies": Counter(),
                "_skills": Counter(),
                "offer_keys": [],
            }
        cl = clusters_by_id[cid]
        cl["count"] += 1
        wp = str(item.get("workplace") or "").lower()
        if item.get("remote") or wp == "remote":
            cl["remote_count"] += 1
        elif wp == "hybrid":
            cl["hybrid_count"] += 1
        else:
            cl["onsite_count"] += 1
        if item.get("is_direct_ats"):
            cl["direct_ats_count"] += 1
        cl["_match_sum"] += float(item.get("unified_match_pct") or 0.0)
        if item.get("company"):
            cl["_companies"][str(item["company"])] += 1
        for sk in (item.get("matched_skills") or item.get("skills") or [])[:5]:
            cl["_skills"][str(sk)] += 1
        if item.get("key"):
            cl["offer_keys"].append(item["key"])

    clusters: list[dict[str, Any]] = []
    for cl in clusters_by_id.values():
        cnt = max(1, cl["count"])
        avg_match = round(cl["_match_sum"] / cnt, 1)
        # Rezi Map 3-layer concentric radius formula (inner, mid, outer)
        base_r = min(22.0, 5.5 + (cnt ** 0.5) * 2.8)
        clusters.append({
            "id": cl["id"],
            "city": cl["city"],
            "country": cl["country"],
            "region_code": cl["region_code"],
            "lat": cl["lat"],
            "lon": cl["lon"],
            "is_virtual_hub": cl["is_virtual_hub"],
            "count": cl["count"],
            "remote_count": cl["remote_count"],
            "hybrid_count": cl["hybrid_count"],
            "onsite_count": cl["onsite_count"],
            "direct_ats_count": cl["direct_ats_count"],
            "avg_match_pct": avg_match,
            "radii": {
                "inner": round(base_r * 0.55, 1),
                "mid": round(base_r, 1),
                "outer": round(base_r * 1.65, 1),
            },
            "top_companies": [c for c, _ in cl["_companies"].most_common(5)],
            "top_skills": [s for s, _ in cl["_skills"].most_common(6)],
            "offer_keys": cl["offer_keys"],
        })

    clusters.sort(key=lambda c: (0 if c["country"] == "España" else 1, -c["count"], -c["avg_match_pct"]))

    hub_set = {h.strip().lower() for h in hub_low.split(",") if h.strip()} if hub_low else set()
    visible_offers = [o for o in sorted_all if not hub_set or o["geo"]["hub_id"].lower() in hub_set]

    return {
        "ok": True,
        "sort_by": sort_by if sort_by in ("best_match", "newest_first") else "best_match",
        "selected_hub_id": hub_id or None,
        "total_offers": len(sorted_all),
        "visible_offers_count": len(visible_offers),
        "total_clusters": len(clusters),
        "clusters": clusters,
        "offers": visible_offers,
    }
