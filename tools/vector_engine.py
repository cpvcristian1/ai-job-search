#!/usr/bin/env python3
"""Local Vector Engine for AutoJob (Nivel 1 - Zero Extra Pip Dependencies).

Computes vector embeddings and cosine similarity between candidate profile
and job postings using:
  1. Ollama local embeddings API (http://localhost:11434) when available.
  2. Pure Python TF sublinear sparse-vector fallback when Ollama is offline.

No PyTorch, no HuggingFace, no heavy external dependencies required.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

try:
    import keyword_scanner
    import resume_schema
except ImportError:  # pragma: no cover
    from tools import keyword_scanner, resume_schema

DEFAULT_OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_EMBED_MODEL = os.environ.get("OLLAMA_EMBED_MODEL", "nomic-embed-text")
CACHE_FILE = ROOT / "job_scraper" / ".vector_cache.json"

STOPWORDS = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "cannot", "could", "did", "do",
    "does", "doing", "don't", "down", "during", "each", "few", "for", "from",
    "further", "had", "has", "have", "having", "he", "her", "here", "hers", "herself",
    "him", "himself", "his", "how", "i", "if", "in", "into", "is", "isn't", "it",
    "its", "itself", "let's", "me", "more", "most", "my", "myself", "no", "nor",
    "not", "of", "off", "on", "once", "only", "or", "other", "ought", "our", "ours",
    "ourselves", "out", "over", "own", "same", "she", "should", "so", "some", "such",
    "than", "that", "the", "their", "theirs", "them", "themselves", "then", "there",
    "these", "they", "this", "those", "through", "to", "too", "under", "until", "up",
    "very", "was", "wasn't", "we", "were", "what", "when", "where", "which", "while",
    "who", "whom", "why", "with", "would", "you", "your", "yours", "yourself",
}


def tokenize(text: str) -> list[str]:
    """Tokenize and filter plain words from text."""
    words = re.findall(r"[a-zA-Z0-9_\+#\.\-]+", text.lower())
    return [w for w in words if len(w) > 1 and w not in STOPWORDS]


def sparse_tf_vector(text: str) -> dict[str, float]:
    """Compute normalized sublinear term-frequency vector in pure Python."""
    tokens = tokenize(text)
    if not tokens:
        return {}
    counts: dict[str, int] = {}
    for t in tokens:
        counts[t] = counts.get(t, 0) + 1
    
    vec: dict[str, float] = {}
    norm_sq = 0.0
    for term, cnt in counts.items():
        weight = 1.0 + math.log(cnt)
        vec[term] = weight
        norm_sq += weight * weight

    if norm_sq > 0.0:
        norm = math.sqrt(norm_sq)
        for term in vec:
            vec[term] /= norm
    return vec


def dense_cosine_similarity(v1: list[float], v2: list[float]) -> float:
    """Cosine similarity between two dense float vectors."""
    if not v1 or not v2 or len(v1) != len(v2):
        return 0.0
    dot = 0.0
    norm1 = 0.0
    norm2 = 0.0
    for a, b in zip(v1, v2):
        dot += a * b
        norm1 += a * a
        norm2 += b * b
    if norm1 <= 0.0 or norm2 <= 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (math.sqrt(norm1) * math.sqrt(norm2))))


def sparse_cosine_similarity(v1: dict[str, float], v2: dict[str, float]) -> float:
    """Cosine similarity between two normalized sparse term vectors."""
    if not v1 or not v2:
        return 0.0
    # Vectors are already L2 normalized by sparse_tf_vector
    smaller, larger = (v1, v2) if len(v1) < len(v2) else (v2, v1)
    dot = sum(val * larger[term] for term, val in smaller.items() if term in larger)
    return max(0.0, min(1.0, dot))


class OllamaClient:
    """Lightweight HTTP client for Ollama without third-party dependencies."""

    def __init__(self, host: str = DEFAULT_OLLAMA_HOST, embed_model: str = DEFAULT_EMBED_MODEL):
        self.host = host.rstrip("/")
        self.embed_model = embed_model

    def is_alive(self, timeout_sec: float = 1.0) -> bool:
        """Check if local Ollama daemon is reachable."""
        try:
            req = urllib.request.Request(f"{self.host}/api/version", method="GET")
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                return resp.status == 200
        except Exception:
            return False

    def get_embedding(self, text: str, timeout_sec: float = 2.0) -> list[float] | None:
        """Retrieve embedding from Ollama /api/embeddings or modern /api/embed."""
        if not text.strip():
            return None
        # Try /api/embeddings first
        payload = json.dumps({"model": self.embed_model, "prompt": text}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.host}/api/embeddings",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                emb = data.get("embedding")
                if isinstance(emb, list) and emb:
                    return [float(x) for x in emb]
        except Exception as exc:
            if isinstance(exc, TimeoutError) or (
                isinstance(exc, urllib.error.URLError)
                and isinstance(getattr(exc, "reason", None), TimeoutError)
            ):
                return None

        # Try fallback to /api/embed
        payload2 = json.dumps({"model": self.embed_model, "input": text}).encode("utf-8")
        req2 = urllib.request.Request(
            f"{self.host}/api/embed",
            data=payload2,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req2, timeout=timeout_sec) as resp:
                data2 = json.loads(resp.read().decode("utf-8"))
                embeddings = data2.get("embeddings")
                if isinstance(embeddings, list) and embeddings and isinstance(embeddings[0], list):
                    return [float(x) for x in embeddings[0]]
        except Exception:
            pass

        return None


def extract_candidate_profile_text(root: Path = ROOT) -> str:
    """Extract a rich text summary from candidate profile markdown files."""
    candidate_file = root / ".claude" / "skills" / "job-application-assistant" / "01-candidate-profile.md"
    claude_md = root / "CLAUDE.md"

    text_parts: list[str] = []

    if candidate_file.is_file():
        content = candidate_file.read_text(encoding="utf-8")
        # Extract skills, experience, projects
        text_parts.append(content)

    if claude_md.is_file():
        ccontent = claude_md.read_text(encoding="utf-8")
        # Extract candidate profile section from CLAUDE.md if present
        m = re.search(r"## Candidate Profile(.*?)(?:## Repo Structure|\Z)", ccontent, re.DOTALL)
        if m:
            text_parts.append(m.group(1))

    full_text = "\n".join(text_parts)
    # Strip placeholder lines like [YOUR_NAME] if they dominate
    cleaned_lines = [
        line for line in full_text.splitlines()
        if not re.match(r"^\s*<!--.*-->\s*$", line) and not line.strip().startswith("---")
    ]
    return "\n".join(cleaned_lines).strip()


class LocalVectorEngine:
    """Manages profile embedding cache and semantic scoring."""

    def __init__(self, root: Path = ROOT, ollama_host: str = DEFAULT_OLLAMA_HOST):
        self.root = root
        self.ollama = OllamaClient(host=ollama_host)
        self.cache_file = self.root / "job_scraper" / ".vector_cache.json"

    def _read_cache(self) -> dict[str, Any]:
        if not self.cache_file.is_file():
            return {}
        try:
            return json.loads(self.cache_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _write_cache(self, data: dict[str, Any]) -> None:
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            self.cache_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def get_profile_representation(self) -> dict[str, Any]:
        """Return cached or freshly computed candidate vector and raw text."""
        raw_text = extract_candidate_profile_text(self.root)
        digest = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()

        cache = self._read_cache()
        profile_cache = cache.get("profile", {})

        if profile_cache.get("digest") == digest:
            return profile_cache

        # Recompute
        use_ollama = self.ollama.is_alive()
        dense_vec = self.ollama.get_embedding(raw_text) if use_ollama else None
        sparse_vec = sparse_tf_vector(raw_text)

        entry = {
            "digest": digest,
            "mode": "dense" if dense_vec else "sparse",
            "dense_vector": dense_vec,
            "sparse_vector": sparse_vec,
            "summary_length": len(raw_text),
        }
        cache["profile"] = entry
        self._write_cache(cache)
        return entry

    def calculate_similarity(self, job_text: str) -> float:
        """Calculate match score between job text and candidate profile (0.0 to 1.0)."""
        if not job_text.strip():
            return 0.0

        profile = self.get_profile_representation()
        mode = profile.get("mode")

        if mode == "dense" and profile.get("dense_vector"):
            # Compute dense embedding for job posting if Ollama is still online
            job_emb = self.ollama.get_embedding(job_text)
            if job_emb:
                return dense_cosine_similarity(profile["dense_vector"], job_emb)

        # Fallback to sparse cosine similarity
        profile_sparse = profile.get("sparse_vector") or sparse_tf_vector(extract_candidate_profile_text(self.root))
        job_sparse = sparse_tf_vector(job_text)
        return sparse_cosine_similarity(profile_sparse, job_sparse)

    def rank_jobs(self, jobs: list[dict[str, Any]], min_score: float = 0.0) -> list[dict[str, Any]]:
        """Rank and enrich job entries with similarity scores and transparent keyword match."""
        profile_scan_text = extract_candidate_profile_text(self.root)
        try:
            master = resume_schema.load_or_build_master_resume(self.root, persist=False)
            ats_txt = resume_schema.render_ats_plaintext(master)
            if ats_txt:
                profile_scan_text = f"{ats_txt}\n{profile_scan_text}"
        except Exception:
            pass

        scored: list[dict[str, Any]] = []
        for j in jobs:
            title = j.get("title", "")
            company = j.get("company", "")
            desc = j.get("description") or j.get("text") or j.get("snippet") or ""
            combined_text = f"{title} at {company}. {desc}"

            sim = self.calculate_similarity(combined_text)
            if sim >= min_score:
                item = dict(j)
                item["vector_similarity"] = round(sim, 4)
                item["vector_match_pct"] = round(sim * 100, 1)
                explicit = [s for s in (j.get("skills") or []) if isinstance(s, str)]
                kw = keyword_scanner.scan_resume_against_job(
                    profile_scan_text,
                    job_title=str(title or ""),
                    job_description=str(desc or ""),
                    explicit_skills=explicit or None,
                )
                item["matched_skills"] = kw["matched_skills"][:6]
                item["gap_skills"] = kw["gap_skills"][:6]
                item["keyword_coverage_pct"] = kw["coverage_pct"]
                item["match_tier"] = kw["match_tier"]
                item["exact_title_present"] = kw["exact_title_present"]
                scored.append(item)

        scored.sort(key=lambda x: x.get("vector_similarity", 0.0), reverse=True)
        return scored


def main() -> None:
    parser = argparse.ArgumentParser(description="AutoJob Local Vector Engine (Nivel 1)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Subcommand: profile
    p_prof = subparsers.add_parser("profile", help="Show profile text and embedding status")
    p_prof.add_argument("--json", action="store_true", help="Output as JSON")

    # Subcommand: score
    p_score = subparsers.add_parser("score", help="Score a single job description against profile")
    p_score.add_argument("--title", default="", help="Job title")
    p_score.add_argument("--company", default="", help="Company name")
    p_score.add_argument("--desc", default="", help="Job description text")
    p_score.add_argument("--json", action="store_true", help="Output as JSON")

    # Subcommand: rank
    p_rank = subparsers.add_parser("rank", help="Rank jobs from seen_jobs.json")
    p_rank.add_argument("--input", default=str(ROOT / "job_scraper" / "seen_jobs.json"), help="Path to seen_jobs.json")
    p_rank.add_argument("--min-score", type=float, default=0.0, help="Minimum similarity threshold")
    p_rank.add_argument("--limit", type=int, default=10, help="Maximum jobs to output")
    p_rank.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()
    engine = LocalVectorEngine()

    if args.command == "profile":
        rep = engine.get_profile_representation()
        out = {
            "mode": rep.get("mode"),
            "digest": rep.get("digest"),
            "summary_length": rep.get("summary_length"),
            "has_dense_vector": bool(rep.get("dense_vector")),
            "sparse_terms_count": len(rep.get("sparse_vector", {})),
            "ollama_alive": engine.ollama.is_alive(),
        }
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(f"Profile Vector Status:")
            print(f"  Mode: {out['mode']}")
            print(f"  Digest: {out['digest'][:12]}...")
            print(f"  Dense Vector Active: {out['has_dense_vector']}")
            print(f"  Sparse Terms: {out['sparse_terms_count']}")
            print(f"  Ollama Reachable: {out['ollama_alive']}")

    elif args.command == "score":
        text = f"{args.title} at {args.company}. {args.desc}".strip()
        sim = engine.calculate_similarity(text)
        out = {
            "title": args.title,
            "company": args.company,
            "similarity": round(sim, 4),
            "match_pct": round(sim * 100, 1),
        }
        if args.json:
            print(json.dumps(out, indent=2))
        else:
            print(f"Match: {out['match_pct']}% (similarity: {out['similarity']})")

    elif args.command == "rank":
        input_path = Path(args.input)
        if not input_path.is_file():
            sys.exit(f"Error: input file {input_path} not found")
        try:
            doc = json.loads(input_path.read_text(encoding="utf-8"))
        except Exception as exc:
            sys.exit(f"Error reading JSON: {exc}")

        seen = doc.get("seen") if isinstance(doc, dict) and "seen" in doc else doc
        job_list = list(seen.values()) if isinstance(seen, dict) else (seen if isinstance(seen, list) else [])

        ranked = engine.rank_jobs(job_list, min_score=args.min_score)
        if args.limit > 0:
            ranked = ranked[:args.limit]

        if args.json:
            print(json.dumps(ranked, indent=2))
        else:
            print(f"Ranked {len(ranked)} jobs:")
            for j in ranked:
                print(f"  [{j.get('vector_match_pct')}%] {j.get('title')} @ {j.get('company')} ({j.get('url', 'no-url')})")


if __name__ == "__main__":
    main()
