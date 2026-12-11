#!/usr/bin/env python3
"""Export AutoJob candidate profile to Rubenpombo/job-autofill (MIT) JSON schema."""
from __future__ import annotations

import re

_PLACEHOLDER_RE = re.compile(r"\[YOUR_[A-Z_]+\]")

_SURNAME_PARTICLES = {
    "de", "del", "la", "las", "los", "el", "san", "santa",
    "da", "do", "dos", "das", "van", "von", "mc", "mac", "y",
}

_PHONE_COUNTRIES = {
    "+34": ("Spain", "España"),
    "+1": ("United States", "Estados Unidos"),
    "+44": ("United Kingdom", "Reino Unido"),
    "+49": ("Germany", "Alemania"),
    "+33": ("France", "Francia"),
    "+351": ("Portugal", "Portugal"),
    "+31": ("Netherlands", "Países Bajos"),
    "+41": ("Switzerland", "Suiza"),
    "+353": ("Ireland", "Irlanda"),
}

_SPAIN_CITY_MAP = {
    "madrid": ("Comunidad de Madrid", "Madrid"),
    "barcelona": ("Cataluña", "Barcelona"),
    "valencia": ("Comunitat Valenciana", "Valencia"),
    "sevilla": ("Andalucía", "Sevilla"),
    "seville": ("Andalucía", "Sevilla"),
    "malaga": ("Andalucía", "Málaga"),
    "málaga": ("Andalucía", "Málaga"),
    "bilbao": ("País Vasco", "Bizkaia"),
    "zaragoza": ("Aragón", "Zaragoza"),
    "alicante": ("Comunitat Valenciana", "Alicante"),
    "murcia": ("Región de Murcia", "Murcia"),
    "palma": ("Illes Balears", "Illes Balears"),
    "granada": ("Andalucía", "Granada"),
    "a coruña": ("Galicia", "A Coruña"),
    "vigo": ("Galicia", "Pontevedra"),
    "oviedo": ("Principado de Asturias", "Asturias"),
    "santander": ("Cantabria", "Cantabria"),
    "valladolid": ("Castilla y León", "Valladolid"),
    "donostia": ("País Vasco", "Gipuzkoa"),
    "san sebastian": ("País Vasco", "Gipuzkoa"),
}


def _clean_text(val: object) -> str:
    txt = str(val or "").strip()
    if not txt or _PLACEHOLDER_RE.search(txt):
        return ""
    return txt


def _clean_url(val: object, prefix: str = "") -> str:
    txt = _clean_text(val)
    if not txt:
        return ""
    if txt.startswith(("http://", "https://")):
        return txt
    if prefix and not txt.startswith("/"):
        return prefix + txt.lstrip("@")
    return "https://" + txt


def split_spanish_name(full_name: str) -> tuple[str, str, str]:
    """Split a full name into (first_name, first_surname, second_surname)."""
    clean = _clean_text(full_name)
    if not clean:
        return "", "", ""
    tokens = clean.split()
    if len(tokens) == 1:
        return tokens[0], "", ""
    if len(tokens) == 2:
        return tokens[0], tokens[1], ""

    # Group compound surname particles from the right (e.g. "de la Cruz")
    units: list[str] = []
    i = 0
    while i < len(tokens):
        if i > 0 and tokens[i].lower() in _SURNAME_PARTICLES:
            chunk = [tokens[i]]
            i += 1
            while i < len(tokens) and tokens[i].lower() in _SURNAME_PARTICLES:
                chunk.append(tokens[i])
                i += 1
            if i < len(tokens):
                chunk.append(tokens[i])
                i += 1
            units.append(" ".join(chunk))
        else:
            units.append(tokens[i])
            i += 1

    if len(units) == 2:
        return units[0], units[1], ""
    if len(units) == 3:
        return units[0], units[1], units[2]
    return " ".join(units[:-2]), units[-2], units[-1]


def parse_phone(raw_phone: str) -> tuple[str, str]:
    """Extract (country_code, local_number) from a raw phone string."""
    txt = _clean_text(raw_phone)
    if not txt:
        return "", ""
    compact = re.sub(r"[^\d+]", "", txt)
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    if compact.startswith("+"):
        for code in sorted(_PHONE_COUNTRIES.keys(), key=len, reverse=True):
            if compact.startswith(code):
                return code, compact[len(code):]
        m = re.match(r"^(\+\d{1,3})(\d{6,})$", compact)
        if m:
            return m.group(1), m.group(2)
    digits = re.sub(r"\D", "", compact)
    if len(digits) == 9 and digits[0] in ("6", "7", "8", "9"):
        return "+34", digits
    return "", digits


def _detect_lang_level(languages: list[dict], keywords: tuple[str, ...]) -> str:
    for item in languages or []:
        lang = str(item.get("language") or "").lower()
        if any(k in lang for k in keywords):
            return _clean_text(item.get("level") or "")
    return ""


def _infer_work_mode(profile: dict, dealbreakers: dict | None = None) -> str:
    if isinstance(dealbreakers, dict) and dealbreakers.get("no_onsite"):
        return "remote"
    blob = " ".join([
        _clean_text(profile.get("constraints")),
        _clean_text(profile.get("location")),
        " ".join(str(x) for x in (profile.get("deal_breakers") or [])),
    ]).lower()
    if "remote" in blob or "remoto" in blob:
        return "remote"
    if "hybrid" in blob or "híbrido" in blob or "hibrido" in blob:
        return "hybrid"
    return ""


def export_job_autofill_profile(
    profile: dict | None = None,
    master_resume: dict | None = None,
    dealbreakers: dict | None = None,
) -> dict:
    """Build exact `jobAutofillProfileV1` dict for Rubenpombo/job-autofill."""
    prof = profile if isinstance(profile, dict) else {}
    master = master_resume if isinstance(master_resume, dict) else {}
    basics = master.get("basics") if isinstance(master.get("basics"), dict) else {}
    db = dealbreakers if isinstance(dealbreakers, dict) else {}

    full_name = _clean_text(prof.get("name")) or _clean_text(basics.get("name"))
    first_name, first_surname, second_surname = split_spanish_name(full_name)

    raw_phone = _clean_text(prof.get("phone")) or _clean_text(basics.get("phone"))
    phone_cc, phone_num = parse_phone(raw_phone)
    cc_en, cc_es = _PHONE_COUNTRIES.get(phone_cc, ("", ""))

    city = _clean_text(prof.get("city")) or _clean_text(basics.get("location"))
    country_raw = _clean_text(prof.get("country"))
    is_spain = (
        country_raw.lower() in ("spain", "españa", "espana", "es")
        or city.lower() in _SPAIN_CITY_MAP
        or phone_cc == "+34"
    )
    if is_spain:
        country_en, country_es, country_iso = "Spain", "España", "ES"
        nat_en, nat_es = "Spanish", "Española"
        if not phone_cc:
            phone_cc, cc_en, cc_es = "+34", "Spain", "España"
    else:
        country_en, country_es, country_iso = country_raw, country_raw, ""
        nat_en, nat_es = "", ""

    aut_comm, province = _SPAIN_CITY_MAP.get(city.lower(), ("", ""))

    work_list = master.get("work") if isinstance(master.get("work"), list) else []
    latest_work = work_list[0] if work_list and isinstance(work_list[0], dict) else {}
    current_company = _clean_text(latest_work.get("company") or latest_work.get("name"))
    current_title = (
        _clean_text(latest_work.get("position"))
        or _clean_text(prof.get("linkedin_headline"))
        or _clean_text(basics.get("label"))
    )

    langs = prof.get("languages") if isinstance(prof.get("languages"), list) else []
    english_level = _detect_lang_level(langs, ("english", "inglés", "ingles"))
    spanish_level = _detect_lang_level(langs, ("spanish", "español", "espanol", "castellano"))
    if not spanish_level and is_spain:
        spanish_level = "Native"

    min_sal = int(db.get("min_salary_eur") or 0) if str(db.get("min_salary_eur") or "").isdigit() else 0
    salary_str = f"{min_sal} EUR" if min_sal > 0 else ""

    custom_rules: list[dict] = []
    if salary_str:
        custom_rules.append({
            "keywords": "salary|compensation|salario|banda salarial|remuneracion",
            "answer": salary_str,
        })
    work_mode = _infer_work_mode(prof, db)
    if work_mode == "remote":
        custom_rules.append({
            "keywords": "work mode|modalidad|remote|remoto|presencial",
            "answer": "Remote",
        })

    return {
        "schema": "jobAutofillProfileV1",
        "personal": {
            "firstName": first_name,
            "preferredName": first_name,
            "middleName": "",
            "firstSurname": first_surname,
            "secondSurname": second_surname,
            "useBothSurnamesInSingleField": True,
            "email": _clean_text(prof.get("email")) or _clean_text(basics.get("email")),
            "phoneCountryCode": phone_cc,
            "phoneCountryNameEn": cc_en,
            "phoneCountryNameEs": cc_es,
            "phoneNumber": phone_num,
            "phoneDefaultMode": "auto",
            "linkedin": _clean_url(prof.get("linkedin") or basics.get("linkedin"), "https://linkedin.com/in/"),
            "github": _clean_url(prof.get("github") or basics.get("github"), "https://github.com/"),
            "portfolio": _clean_url(prof.get("portfolio") or basics.get("url")),
            "pronouns": "prefer_not_to_say",
        },
        "location": {
            "countryEn": country_en,
            "countryEs": country_es,
            "countryIso": country_iso,
            "nationalityEn": nat_en,
            "nationalityEs": nat_es,
            "autonomousCommunity": aut_comm,
            "state": aut_comm,
            "province": province,
            "city": city,
            "postalCode": "",
            "address": "",
            "addressLine2": "",
        },
        "career": {
            "currentCompany": current_company,
            "currentTitle": current_title,
            "yearsOfExperience": _clean_text(prof.get("years_of_experience")),
            "highestDegree": "",
            "university": "",
            "fieldOfStudy": "",
            "graduationYear": "",
            "expectedDegree": "",
            "expectedUniversity": "",
            "expectedFieldOfStudy": "",
            "expectedGraduationYear": "",
            "gpa": "",
            "englishLevel": english_level,
            "spanishLevel": spanish_level,
        },
        "screening": {
            "gender": "prefer_not_to_say",
            "authorizedToWork": "yes" if is_spain else "",
            "requireSponsorship": "no" if is_spain else "",
            "willingToRelocate": "",
            "workMode": work_mode,
            "noticePeriod": "",
            "salaryExpectation": salary_str,
            "referralSource": "Company Website",
            "workedBefore": "no",
            "over18": "yes",
            "veteranStatus": "prefer_not_to_say",
            "disabilityStatus": "prefer_not_to_say",
            "ethnicity": "prefer_not_to_say",
            "drivingLicense": "",
            "nonCompeteAgreement": "no",
            "autoCheckPrivacyConsent": True,
        },
        "customRules": custom_rules,
    }
