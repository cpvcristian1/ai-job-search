#!/usr/bin/env python3
"""2-Tier Keyword Scanner & Gap Analyzer for AutoJob (0 LLM tokens, stdlib only).

Extracts High-Priority vs. Secondary keywords from job descriptions and
compares them against a candidate's resume text using strict boundary matching
(safe for C, C++, C#, .NET, Go, R, Node.js, CI/CD, and bilingual ES/EN terms).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    import offer_classify
except ImportError:  # pragma: no cover
    from tools import offer_classify

# Canonical display label -> aliases (lowercase except case-sensitive short tokens flagged below)
_RAW_TAXONOMY: dict[str, tuple[str, ...]] = {
    # Languages
    "Python": ("python", "python3"),
    "C++": ("c++", "cpp"),
    "C#": ("c#", "csharp"),
    ".NET": (".net", "dotnet", "asp.net", ".net core", ".net 8"),
    "C": ("C",),
    "TypeScript": ("typescript",),
    "JavaScript": ("javascript", "es6"),
    "Java": ("java",),
    "Go": ("Go", "golang"),
    "Rust": ("rust",),
    "SQL": ("sql",),
    "NoSQL": ("nosql",),
    "Kotlin": ("kotlin",),
    "Swift": ("swift",),
    "Scala": ("scala",),
    "Dart": ("dart", "flutter"),
    "MATLAB": ("matlab", "simulink"),
    "Bash": ("bash", "shell scripting"),
    # AI / ML / Data
    "AI Engineering": ("ai engineer", "ai engineering", "ingeniería de ia", "applied ai", "generative ai", "genai", "ia generativa"),
    "LLMs": ("llm", "llms", "slm", "slms", "large language models", "language models", "modelos de lenguaje"),
    "RAG": ("rag", "retrieval augmented generation", "retrieval-augmented generation"),
    "On-Device AI": ("on-device ai", "on-device", "edge ai", "local-first", "inferencia local", "edge inference"),
    "llama.cpp": ("llama.cpp", "llamacpp", "gguf"),
    "whisper.cpp": ("whisper.cpp", "whisper"),
    "Ollama": ("ollama",),
    "vLLM": ("vllm",),
    "TFLite": ("tflite", "tensorflow lite", "litert"),
    "ONNX": ("onnx", "onnx runtime"),
    "TensorRT": ("tensorrt",),
    "Quantization": ("quantization", "cuantización", "cuantizacion", "awq", "gptq", "int4", "int8"),
    "KV Cache": ("kv cache", "kv-cache"),
    "Embeddings": ("embeddings", "vector embeddings"),
    "Vector DB": ("vector database", "vector db", "pgvector", "qdrant", "milvus", "pinecone", "chromadb", "faiss"),
    "PyTorch": ("pytorch",),
    "TensorFlow": ("tensorflow",),
    "scikit-learn": ("scikit-learn", "sklearn"),
    "JAX": ("jax",),
    "Hugging Face": ("hugging face", "huggingface", "transformers"),
    "LangChain": ("langchain",),
    "LangGraph": ("langgraph",),
    "MCP": ("mcp", "model context protocol"),
    "AI Agents": ("ai agents", "agentic", "agentes ia", "tool calling"),
    "Prompt Engineering": ("prompt engineering", "structured outputs"),
    "Evals": ("evals", "evaluation pipelines", "evaluación objetiva", "evaluacion objetiva", "benchmarks"),
    "NLP": ("nlp", "natural language processing", "procesamiento de lenguaje natural"),
    "Computer Vision": ("computer vision", "visión artificial", "opencv", "vision por computador"),
    "Machine Learning": ("machine learning",),
    "Deep Learning": ("deep learning",),
    "MLOps": ("mlops", "llmops"),
    "Pandas": ("pandas",),
    "NumPy": ("numpy",),
    "Polars": ("polars",),
    "Spark": ("spark", "pyspark"),
    "Airflow": ("airflow",),
    "Kafka": ("kafka",),
    "dbt": ("dbt",),
    "Snowflake": ("snowflake",),
    "Databricks": ("databricks",),
    "BigQuery": ("bigquery",),
    "MLflow": ("mlflow",),
    # Backend / Frontend / APIs
    "FastAPI": ("fastapi",),
    "Django": ("django",),
    "Flask": ("flask",),
    "Node.js": ("node.js", "nodejs"),
    "NestJS": ("nestjs",),
    "Next.js": ("next.js", "nextjs"),
    "React": ("react", "reactjs", "react.js"),
    "Angular": ("angular",),
    "Vue": ("vue", "vue.js", "vuejs"),
    "Spring Boot": ("spring boot", "spring"),
    "REST": ("rest", "rest api", "restful"),
    "GraphQL": ("graphql",),
    "gRPC": ("grpc",),
    "WebSockets": ("websockets", "websocket"),
    "Microservices": ("microservices", "microservicios"),
    # Databases
    "PostgreSQL": ("postgresql", "postgres"),
    "MySQL": ("mysql",),
    "SQLite": ("sqlite",),
    "Redis": ("redis",),
    "MongoDB": ("mongodb",),
    "Elasticsearch": ("elasticsearch", "opensearch"),
    # Cloud / DevOps / Systems
    "Docker": ("docker", "containers", "contenedores"),
    "Kubernetes": ("kubernetes", "k8s"),
    "AWS": ("aws", "amazon web services"),
    "GCP": ("gcp", "google cloud"),
    "Azure": ("azure",),
    "Terraform": ("terraform", "iac"),
    "Linux": ("linux", "unix"),
    "CI/CD": ("ci/cd", "cicd", "github actions", "gitlab ci", "jenkins"),
    "Prometheus": ("prometheus",),
    "Grafana": ("grafana",),
    "OpenTelemetry": ("opentelemetry", "otel"),
    # Embedded / Multimedia / Realtime
    "Embedded Systems": ("embedded", "sistemas embebidos", "software embebido", "firmware"),
    "Real-Time": ("real-time", "real time", "tiempo real"),
    "STM32": ("stm32", "stm32f4", "arm cortex", "microcontroladores"),
    "RTOS": ("rtos", "freertos", "zephyr"),
    "SPI/I2C/UART": ("spi", "i2c", "uart", "can bus"),
    "CUDA": ("cuda",),
    "Metal": ("metal",),
    "JNI": ("jni",),
    "FFmpeg": ("ffmpeg", "webrtc"),
    "ASTERIX": ("asterix",),
    "IBM DOORS": ("ibm doors", "doors"),
    "V-Model": ("v-model", "ciclo en v"),
    # Testing / Methodology
    "TDD / Unit Testing": ("tdd", "unit testing", "pruebas unitarias", "tests unitarios"),
    "Pytest": ("pytest",),
    "Playwright": ("playwright",),
    "Git": ("git",),
    "SVN": ("svn", "subversion"),
    "Scrum / Agile": ("scrum", "agile", "ágil", "jira"),
    "System Design": ("system design", "diseño de sistemas", "architecture", "arquitectura"),
}

_CASE_SENSITIVE_ALIASES = {"C", "Go", "R"}

_REQ_HEADING_RE = re.compile(
    r"(?im)^(?:#+\s*)?(?:requirements?|must[- ]have|qualifications?|what you['’]ll bring|"
    r"skills?\s+required|requisitos(?:\s+m[ií]nimos)?|imprescindible|lo que buscamos|perfil requerido)\b[:\s]*"
)
_BONUS_HEADING_RE = re.compile(
    r"(?im)^(?:#+\s*)?(?:nice to have|bonus|preferred|plus|good to have|"
    r"valorable|deseable|se valorará|puntos extra)\b[:\s]*"
)
_NOISE_EXPLICIT = {
    "remoto", "remote", "hybrid", "hibrido", "híbrido", "onsite", "presencial",
    "full-time", "full time", "part-time", "spain", "españa", "english", "spanish",
    "b2", "c1", "nativo", "junior", "mid", "senior", "lead", "staff",
}


def _compile_alias_regex(alias: str) -> tuple[re.Pattern[str], bool]:
    case_sensitive = alias in _CASE_SENSITIVE_ALIASES
    flags = 0 if case_sensitive else re.IGNORECASE
    escaped = re.escape(alias)
    if alias == "C":
        pat = r"(?<![A-Za-z0-9_])C(?![A-Za-z0-9_+#])"
    elif alias == "Go":
        pat = r"(?<![A-Za-z0-9_])Go(?![A-Za-z0-9_])"
    elif alias == "R":
        pat = r"(?<![A-Za-z0-9_])R(?![A-Za-z0-9_])"
    else:
        pat = rf"(?<![A-Za-z0-9_+#.]){escaped}(?![A-Za-z0-9_+#])"
    return re.compile(pat, flags), case_sensitive


_COMPILED_TAXONOMY: list[tuple[str, list[re.Pattern[str]]]] = [
    (label, [_compile_alias_regex(alias)[0] for alias in aliases])
    for label, aliases in _RAW_TAXONOMY.items()
]
_LABEL_LOOKUP: dict[str, str] = {label.lower(): label for label in _RAW_TAXONOMY}
for _label, _aliases in _RAW_TAXONOMY.items():
    for _al in _aliases:
        _LABEL_LOOKUP.setdefault(_al.lower(), _label)


def canonicalize_skill(token: str) -> str:
    """Map an arbitrary skill token to its canonical taxonomy label if known."""
    cleaned = re.sub(r"\s+", " ", (token or "").strip(" ,.;:()[]{}-•*"))
    if not cleaned:
        return ""
    low = cleaned.lower()
    if low in _LABEL_LOOKUP:
        return _LABEL_LOOKUP[low]
    return cleaned


def _split_jd_zones(job_description: str) -> tuple[str, str]:
    """Return (required_zone_text, bonus_zone_text) heuristically extracted from JD."""
    text = job_description or ""
    lines = text.splitlines()
    req_lines: list[str] = []
    bonus_lines: list[str] = []
    zone = "neutral"
    for ln in lines:
        s = ln.strip()
        if not s:
            continue
        if _BONUS_HEADING_RE.match(s):
            zone = "bonus"
            continue
        if _REQ_HEADING_RE.match(s):
            zone = "req"
            continue
        if zone == "req":
            req_lines.append(s)
        elif zone == "bonus":
            bonus_lines.append(s)
    return "\n".join(req_lines), "\n".join(bonus_lines)


def _count_matches(text: str, patterns: list[re.Pattern[str]]) -> int:
    if not text:
        return 0
    total = 0
    for pat in patterns:
        total += len(pat.findall(text))
    return total


_RESUME_CACHE: dict[str, set[str]] = {}


def _get_resume_taxonomy_hits(resume_text: str) -> set[str]:
    """Return all canonical taxonomy labels present in `resume_text`, memoized per text."""
    key = f"{len(resume_text)}:{hash(resume_text)}"
    cached = _RESUME_CACHE.get(key)
    if cached is not None:
        return cached
    hits = {
        label
        for label, patterns in _COMPILED_TAXONOMY
        if any(p.search(resume_text) for p in patterns)
    }
    if len(_RESUME_CACHE) > 32:
        _RESUME_CACHE.clear()
    _RESUME_CACHE[key] = hits
    return hits


def _clean_exact_title(job_title: str) -> str:
    # Strip only gender/remote tags in parentheses, keep technical qualifiers like (C++) or (Tiempo Real)
    title = re.sub(
        r"\s*\(\s*(?:m/f/d|h/m/x|f/m/d|all genders|remote|remoto|hybrid|h[ií]brido|onsite|presencial)\s*\)",
        "",
        (job_title or "").strip(),
        flags=re.IGNORECASE,
    )
    title = re.sub(r"\s+", " ", title).strip(" -|/,")
    return title


def extract_job_keywords(
    job_title: str = "",
    job_description: str = "",
    explicit_skills: list[str] | None = None,
) -> dict[str, Any]:
    """Extract 2-tier keywords (high_priority vs remaining) from a job posting."""
    title_clean = _clean_exact_title(job_title)
    desc = job_description or ""
    req_zone, bonus_zone = _split_jd_zones(desc)

    scores: dict[str, float] = {}
    in_title: set[str] = set()
    in_req: set[str] = set()
    explicit_set: set[str] = set()

    # 1. Explicit skills from structured portal feeds (Spanish Top Tech / ATS)
    for raw_sk in explicit_skills or []:
        if not isinstance(raw_sk, str):
            continue
        cleaned_raw = re.sub(r"^(?:como|such as|e\.g\.|por ejemplo|con|de)\s+", "", raw_sk.strip(), flags=re.IGNORECASE)
        cleaned_raw = re.sub(r"\s+(?:u otras similares|entre otros|y similares|or similar|and more).*$", "", cleaned_raw, flags=re.IGNORECASE)
        cand = canonicalize_skill(cleaned_raw)
        if not cand or len(cand) > 40 or cand.lower() in _NOISE_EXPLICIT:
            continue
        if cand.lower() == "ai":
            cand = "AI Engineering"
        # Drop multi-sentence HTML prose tokens
        if len(cand.split()) > 4:
            continue
        explicit_set.add(cand)
        scores[cand] = max(scores.get(cand, 0.0), 3.0)

    # 2. Match curated taxonomy across title, requirements, bonus, full desc
    has_desc = bool(desc)
    has_req = bool(req_zone)
    has_bonus = bool(bonus_zone)
    for label, patterns in _COMPILED_TAXONOMY:
        t_hits = _count_matches(title_clean, patterns) if title_clean else 0
        d_hits = _count_matches(desc, patterns) if has_desc else 0
        if not (t_hits or d_hits or label in scores):
            continue
        r_hits = _count_matches(req_zone, patterns) if (has_req and d_hits) else 0
        b_hits = _count_matches(bonus_zone, patterns) if (has_bonus and d_hits) else 0
        if t_hits > 0:
            in_title.add(label)
        if r_hits > 0:
            in_req.add(label)
        # Penalize terms appearing solely in nice-to-have section unless repeated
        weight = (t_hits * 4.0) + (r_hits * 2.0) + max(0, d_hits - b_hits) * 1.2 + (b_hits * 0.5)
        scores[label] = max(scores.get(label, 0.0), round(weight, 2))

    # Classify into High Priority vs Remaining
    high_priority: list[str] = []
    remaining: list[str] = []
    ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    for label, w in ordered:
        if label in in_title or label in explicit_set or label in in_req or w >= 2.4:
            if len(high_priority) < 15:
                high_priority.append(label)
            elif len(remaining) < 15:
                remaining.append(label)
        else:
            if len(remaining) < 15:
                remaining.append(label)

    # Ensure if nothing landed in high_priority while remaining exists, promote top items
    if not high_priority and remaining:
        promote = remaining[:5]
        high_priority.extend(promote)
        remaining = remaining[5:]

    return {
        "exact_title": title_clean,
        "high_priority": high_priority,
        "remaining": remaining,
    }


def _resume_has_keyword(resume_text: str, keyword: str, taxonomy_hits: set[str] | None = None) -> bool:
    canon = canonicalize_skill(keyword)
    if taxonomy_hits is not None and canon in _RAW_TAXONOMY:
        return canon in taxonomy_hits
    patterns = next((p for lbl, p in _COMPILED_TAXONOMY if lbl == canon), None)
    if patterns:
        return any(p.search(resume_text) for p in patterns)
    pat, _ = _compile_alias_regex(keyword)
    return bool(pat.search(resume_text))


def _check_exact_title_present(resume_text: str, exact_title: str) -> bool:
    if not exact_title or not resume_text:
        return False
    head = offer_classify.normalize_words(resume_text[:700])
    target = offer_classify.normalize_words(exact_title)
    if not target:
        return False
    if target in head:
        return True
    # Also check core title without seniority prefix ("Senior AI Engineer" -> "ai engineer")
    stripped = re.sub(r"^(?:senior|sr|junior|jr|lead|staff|principal|mid)\s+", "", target).strip()
    if stripped and len(stripped.split()) >= 2 and stripped in head:
        return True
    return False


def _suggest_section(keyword: str) -> str:
    low = keyword.lower()
    if any(t in low for t in ("design", "architecture", "agile", "scrum", "evals", "agents", "systems")):
        return "Experiencia Profesional / Proyectos"
    return "Competencias Técnicas y Experiencia"


def scan_resume_against_job(
    resume_text: str,
    *,
    job_title: str = "",
    job_description: str = "",
    explicit_skills: list[str] | None = None,
) -> dict[str, Any]:
    """Compare resume text against 2-tier job keywords and compute transparent match gaps."""
    extracted = extract_job_keywords(
        job_title=job_title,
        job_description=job_description,
        explicit_skills=explicit_skills,
    )
    high = extracted["high_priority"]
    rem = extracted["remaining"]
    exact_title = extracted["exact_title"]
    taxonomy_hits = _get_resume_taxonomy_hits(resume_text)

    matched_high = [k for k in high if _resume_has_keyword(resume_text, k, taxonomy_hits)]
    missing_high = [k for k in high if k not in matched_high]
    matched_secondary = [k for k in rem if _resume_has_keyword(resume_text, k, taxonomy_hits)]
    missing_secondary = [k for k in rem if k not in matched_secondary]

    exact_title_present = _check_exact_title_present(resume_text, exact_title)

    total_weight = (len(high) * 2.0) + (len(rem) * 1.0)
    matched_weight = (len(matched_high) * 2.0) + (len(matched_secondary) * 1.0)
    if total_weight > 0:
        coverage_pct = round((matched_weight / total_weight) * 100.0, 1)
    else:
        # Title fallback word overlap when JD lacks extractable tech tokens
        t_words = [w for w in offer_classify.normalize_words(exact_title).split() if len(w) > 2]
        r_norm = offer_classify.normalize_words(resume_text)
        hits = sum(1 for w in t_words if w in r_norm)
        coverage_pct = round((hits / len(t_words)) * 100.0, 1) if t_words else 0.0

    if coverage_pct >= 75.0:
        match_tier = "strong"
    elif coverage_pct >= 55.0:
        match_tier = "good"
    elif coverage_pct >= 35.0:
        match_tier = "okay"
    else:
        match_tier = "stretch"

    matched_skills = matched_high + [k for k in matched_secondary if k not in matched_high]
    gap_skills = missing_high + [k for k in missing_secondary if k not in missing_high]

    suggestions = [
        {
            "keyword": kw,
            "priority": "high" if kw in missing_high else "secondary",
            "suggested_section": _suggest_section(kw),
        }
        for kw in gap_skills[:12]
    ]

    return {
        "exact_title": exact_title,
        "exact_title_present": exact_title_present,
        "high_priority": high,
        "remaining": rem,
        "matched_high": matched_high,
        "missing_high": missing_high,
        "matched_secondary": matched_secondary,
        "missing_secondary": missing_secondary,
        "matched_skills": matched_skills,
        "gap_skills": gap_skills,
        "coverage_pct": coverage_pct,
        "match_tier": match_tier,
        "suggestions": suggestions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AutoJob 2-Tier Keyword Scanner")
    parser.add_argument("--title", default="", help="Target job title")
    parser.add_argument("--desc", default="", help="Target job description")
    parser.add_argument("--skills", default="", help="Comma-separated explicit job skills")
    parser.add_argument("--resume", type=Path, help="Plaintext resume file (defaults to master resume)")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args(argv)

    if args.resume and args.resume.is_file():
        resume_text = args.resume.read_text(encoding="utf-8", errors="replace")
    else:
        import resume_schema

        resume_text = resume_schema.render_ats_plaintext(resume_schema.load_or_build_master_resume(ROOT))

    explicit = [s.strip() for s in args.skills.split(",") if s.strip()] if args.skills else None
    result = scan_resume_against_job(
        resume_text,
        job_title=args.title,
        job_description=args.desc,
        explicit_skills=explicit,
    )
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"Coverage: {result['coverage_pct']}% ({result['match_tier']})")
        print(f"Matched:  {', '.join(result['matched_skills'])}")
        print(f"Missing:  {', '.join(result['gap_skills'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
