#!/usr/bin/env python3
"""Hybrid Unified LLM Gateway for AutoJob (100% Local + Optional BYOK API).

Supports:
  - Tier 1: Local Vector Engine (tools.vector_engine)
  - Tier 2 (Local): llama.cpp (`llama-server` on http://127.0.0.1:8080) with GBNF, and Ollama (http://127.0.0.1:11434)
  - Tier 2 (BYOK Cloud API, optional opt-in): NVIDIA NIM by default (`https://integrate.api.nvidia.com/v1`),
    plus OpenRouter, Groq, Google Gemini, OpenAI, or any OpenAI-compatible `/v1/chat/completions` endpoint.

API keys are read strictly from environment variables or `.env` (never stored in tracked JSON configs).
Zero external pip dependencies (stdlib `urllib` only).
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

# Local provider defaults
DEFAULT_LLAMACPP_HOST = os.environ.get("LLAMACPP_HOST", "http://127.0.0.1:8080")
DEFAULT_OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
DEFAULT_OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:3b")

DEFAULT_CLOUD_PROVIDER = "nvidia_nim"
VALID_AI_MODES = ("local_only", "api_first", "local_first", "api_only")

CLOUD_PROVIDERS: dict[str, dict[str, Any]] = {
    "nvidia_nim": {
        "name": "NVIDIA NIM (Por defecto)",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "env_key": "NVIDIA_API_KEY",
        "alt_env_keys": ("NVIDIA_NIM_API_KEY", "NIM_API_KEY"),
        "default_model": "nvidia/nemotron-3.5-lightning-30b-a3b",
        "suggested_models": [
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "nvidia/nemotron-3-ultra-550b-a55b",
            "mistralai/mistral-large-4-1t-a52b",
        ],
    },
    "openrouter": {
        "name": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "env_key": "OPENROUTER_API_KEY",
        "alt_env_keys": (),
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
        "suggested_models": [
            "meta-llama/llama-3.3-70b-instruct:free",
            "google/gemini-2.5-flash",
            "anthropic/claude-3.5-haiku",
        ],
    },
    "groq": {
        "name": "Groq Cloud",
        "base_url": "https://api.groq.com/openai/v1",
        "env_key": "GROQ_API_KEY",
        "alt_env_keys": (),
        "default_model": "llama-3.3-70b-versatile",
        "suggested_models": [
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ],
    },
    "gemini": {
        "name": "Google Gemini (OpenAI API)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "env_key": "GEMINI_API_KEY",
        "alt_env_keys": ("GOOGLE_API_KEY",),
        "default_model": "gemini-2.5-flash",
        "suggested_models": [
            "gemini-2.5-flash",
            "gemini-2.5-pro",
        ],
    },
    "openai": {
        "name": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "env_key": "OPENAI_API_KEY",
        "alt_env_keys": (),
        "default_model": "gpt-4o-mini",
        "suggested_models": [
            "gpt-4o-mini",
            "gpt-4o",
        ],
    },
    "custom_openai": {
        "name": "Personalizado (OpenAI-compatible)",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "env_key": "CUSTOM_AI_API_KEY",
        "alt_env_keys": (),
        "default_model": "meta/llama-3.3-70b-instruct",
        "suggested_models": [],
    },
}


def load_dotenv_map(root: Path | None = None) -> dict[str, str]:
    """Read key=value pairs from ROOT/.env without mutating os.environ."""
    env_path = (Path(root) if root else ROOT) / ".env"
    result: dict[str, str] = {}
    if not env_path.is_file():
        return result
    try:
        for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            if line.startswith("export "):
                line = line[len("export "):].strip()
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if (len(val) >= 2) and ((val[0] == val[-1]) and val[0] in ('"', "'")):
                val = val[1:-1]
            if key:
                result[key] = val
    except OSError:
        return {}
    return result


def upsert_dotenv_keys(root: Path | None, updates: dict[str, str | None]) -> Path:
    """Atomically insert, update, or delete keys inside ROOT/.env."""
    base_root = Path(root) if root else ROOT
    env_path = base_root / ".env"
    existing_lines: list[str] = []
    if env_path.is_file():
        existing_lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines()

    remaining = dict(updates)
    new_lines: list[str] = []
    for raw_line in existing_lines:
        stripped = raw_line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            cand = stripped[len("export "):].strip() if stripped.startswith("export ") else stripped
            k = cand.split("=", 1)[0].strip()
            if k in remaining:
                val = remaining.pop(k)
                if val is not None and str(val).strip() != "":
                    clean = str(val).replace("\r", "").replace("\n", "").strip()
                    new_lines.append(f"{k}={clean}")
                # None or empty deletes the key
                continue
        new_lines.append(raw_line)

    for k, val in remaining.items():
        if val is not None and str(val).strip() != "":
            clean = str(val).replace("\r", "").replace("\n", "").strip()
            new_lines.append(f"{k}={clean}")

    content = ("\n".join(new_lines).rstrip("\n") + "\n") if new_lines else ""
    env_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=str(env_path.parent), prefix=".env.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp_path, str(env_path))
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    return env_path


def mask_api_key(key: str) -> str:
    """Mask an API key for safe display in UI and /api/ai/status."""
    s = str(key or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "****"
    prefix = s[:6] if s.startswith("nvapi-") else s[:4]
    return f"{prefix}****{s[-4:]}"


def is_local_or_private_url(url: str) -> bool:
    """Ensure local AI endpoints only target loopback, private LAN, or Tailscale (.ts.net)."""
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False
    if host in ("localhost", "127.0.0.1", "::1") or host.endswith(".ts.net") or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False


def is_safe_cloud_url(url: str) -> bool:
    """Require HTTPS for external BYOK AI endpoints (allow http only for loopback testing)."""
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme == "https" and bool(parsed.hostname):
        return True
    if parsed.scheme == "http" and (parsed.hostname or "").lower() in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


def find_llamacpp_binary() -> str | None:
    """Return path to local llama.cpp binary (`llama-server` or `llama-cli`), if installed."""
    return shutil.which("llama-server") or shutil.which("llama-cli")


def find_ollama_binary() -> str | None:
    """Return path to local `ollama` binary, if installed."""
    found = shutil.which("ollama")
    if found:
        return found
    if os.name == "nt":
        cand = Path.home() / "AppData" / "Local" / "Programs" / "Ollama" / "ollama.exe"
        if cand.is_file():
            return str(cand)
    return None


def build_install_guide(
    llamacpp_bin: str | None,
    ollama_bin: str | None,
    llamacpp_ok: bool,
    ollama_ok: bool,
) -> dict[str, Any]:
    """Return installation/startup instructions in Spanish when local AI is missing or stopped."""
    required = not (llamacpp_ok or ollama_ok)
    if not required:
        reason = "ready"
        message = "IA local activa y lista para inferencia."
    elif not llamacpp_bin and not ollama_bin:
        reason = "not_installed"
        message = (
            "No se encontró Ollama ni llama.cpp instalados en tu equipo. "
            "Para usar IA 100 % local (reescribir CVs y extraer datos avanzados), "
            "instala Ollama o llama.cpp y descarga un modelo local."
        )
    else:
        reason = "installed_not_running"
        message = (
            "Se detectó un motor local instalado, pero no está en ejecución. "
            "Inicia `ollama serve` o `llama-server` para habilitar la IA local."
        )

    return {
        "required": required,
        "reason": reason,
        "message": message,
        "options": [
            {
                "name": "Ollama",
                "installed": bool(ollama_bin),
                "download_url": "https://ollama.com/download",
                "install_cmd_win": "winget install Ollama.Ollama",
                "start_cmd": "ollama pull llama3.2:3b && ollama serve",
            },
            {
                "name": "llama.cpp",
                "installed": bool(llamacpp_bin),
                "download_url": "https://github.com/ggml-org/llama.cpp/releases",
                "install_cmd_win": "winget install ggml.llamacpp",
                "start_cmd": "llama-server -m <modelo.gguf> --port 8080",
            },
        ],
    }


def resolve_cloud_api_key(
    provider: str = DEFAULT_CLOUD_PROVIDER,
    root: Path | None = None,
) -> str:
    """Resolve API key from environment or .env for `provider` (NVIDIA NIM by default)."""
    dotenv = load_dotenv_map(root)
    prov = CLOUD_PROVIDERS.get(provider) or CLOUD_PROVIDERS[DEFAULT_CLOUD_PROVIDER]
    keys_to_try = [prov["env_key"], *prov.get("alt_env_keys", ())]
    for env_name in keys_to_try:
        val = (os.environ.get(env_name) or dotenv.get(env_name) or "").strip()
        if val:
            return val
    return ""


class GatewayConfig:
    """Loads local + optional BYOK cloud AI configuration from environment, .env, or settings.json."""

    @classmethod
    def load(cls, root: Path | None = None) -> dict[str, Any]:
        base_root = Path(root) if root else ROOT
        settings_path = base_root / ".claude" / "settings.json"
        dash_settings = base_root / ".opencode" / "dashboard" / "settings.json"
        config: dict[str, Any] = {
            "tier2_provider": os.environ.get("AI_LOCAL_PROVIDER", "llamacpp"),
            "llamacpp_host": DEFAULT_LLAMACPP_HOST,
            "ollama_host": DEFAULT_OLLAMA_HOST,
            "ollama_model": DEFAULT_OLLAMA_MODEL,
            "cloud_provider": os.environ.get("AI_CLOUD_PROVIDER", DEFAULT_CLOUD_PROVIDER),
            "cloud_base_url": "",
            "cloud_model": "",
            "ai_mode": os.environ.get("AI_MODE", ""),
        }
        for path, nested_key in ((settings_path, "ai"), (dash_settings, None)):
            if not path.is_file():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                src = data.get(nested_key) if nested_key else data
                if isinstance(src, dict):
                    for k in (
                        "tier2_provider",
                        "llamacpp_host",
                        "ollama_host",
                        "ollama_model",
                        "cloud_provider",
                        "cloud_base_url",
                        "cloud_model",
                        "ai_mode",
                    ):
                        if k in src and src[k]:
                            config[k] = src[k]
            except Exception:
                pass

        prov_id = str(config.get("cloud_provider") or DEFAULT_CLOUD_PROVIDER).strip().lower()
        if prov_id not in CLOUD_PROVIDERS:
            prov_id = DEFAULT_CLOUD_PROVIDER
        prov_meta = CLOUD_PROVIDERS[prov_id]
        config["cloud_provider"] = prov_id
        if not config.get("cloud_base_url"):
            config["cloud_base_url"] = os.environ.get("AI_CLOUD_BASE_URL") or prov_meta["base_url"]
        if not config.get("cloud_model"):
            config["cloud_model"] = os.environ.get("AI_CLOUD_MODEL") or prov_meta["default_model"]

        api_key = resolve_cloud_api_key(prov_id, root=base_root)
        config["cloud_api_key"] = api_key

        explicit_mode = str(config.get("ai_mode") or "").strip().lower()
        if explicit_mode in VALID_AI_MODES:
            config["ai_mode"] = explicit_mode
        else:
            config["ai_mode"] = "api_first" if api_key else "local_only"
        return config


class LLMGateway:
    """Hybrid local + optional BYOK OpenAI-compatible (NVIDIA NIM default) routing gateway."""

    def __init__(self, config: dict[str, Any] | None = None, root: Path | None = None):
        self.root = Path(root) if root else ROOT
        self.config = dict(config) if config is not None else GatewayConfig.load(self.root)
        self.llamacpp_host = str(self.config.get("llamacpp_host", DEFAULT_LLAMACPP_HOST)).rstrip("/")
        self.ollama_host = str(self.config.get("ollama_host", DEFAULT_OLLAMA_HOST)).rstrip("/")
        self.ollama_model = str(self.config.get("ollama_model", DEFAULT_OLLAMA_MODEL))

        if not is_local_or_private_url(self.llamacpp_host):
            raise ValueError(f"Refusing non-local llama.cpp host: {self.llamacpp_host}")
        if not is_local_or_private_url(self.ollama_host):
            raise ValueError(f"Refusing non-local Ollama host: {self.ollama_host}")
        self._breaker_until: dict[str, float] = {}
        self.breaker_cooldown_sec: float = float(self.config.get("breaker_cooldown_sec", 60.0))

        prov_id = str(self.config.get("cloud_provider") or DEFAULT_CLOUD_PROVIDER).strip().lower()
        if prov_id not in CLOUD_PROVIDERS:
            prov_id = DEFAULT_CLOUD_PROVIDER
        prov_meta = CLOUD_PROVIDERS[prov_id]
        self.cloud_provider = prov_id
        self.cloud_base_url = str(self.config.get("cloud_base_url") or prov_meta["base_url"]).rstrip("/")
        self.cloud_model = str(self.config.get("cloud_model") or prov_meta["default_model"]).strip()
        self.cloud_api_key = str(
            self.config.get("cloud_api_key") or resolve_cloud_api_key(prov_id, root=self.root)
        ).strip()

        raw_mode = str(self.config.get("ai_mode") or "").strip().lower()
        if raw_mode in VALID_AI_MODES:
            self.ai_mode = raw_mode
        else:
            self.ai_mode = "api_first" if self.cloud_api_key else "local_only"

        if self.cloud_base_url and not is_safe_cloud_url(self.cloud_base_url):
            raise ValueError(f"Refusing insecure external cloud AI URL (require https): {self.cloud_base_url}")

    def is_provider_open(self, provider_id: str, now: float | None = None) -> bool:
        import time as _t
        until = self._breaker_until.get(provider_id, 0.0)
        return (_t.monotonic() if now is None else now) < until

    def trip_provider(self, provider_id: str, now: float | None = None) -> None:
        import time as _t
        t_now = _t.monotonic() if now is None else now
        self._breaker_until[provider_id] = t_now + max(1.0, self.breaker_cooldown_sec)

    # ---------------------------------------------------------------------------
    # Health and Status
    # ---------------------------------------------------------------------------
    def has_cloud_api_key(self) -> bool:
        """True when an API key is configured for the active cloud provider."""
        return bool(self.cloud_api_key)

    def is_cloud_active(self) -> bool:
        """True when BYOK cloud API routing is configured and enabled by ai_mode."""
        return self.has_cloud_api_key() and self.ai_mode != "local_only"

    def is_any_backend_alive(self) -> bool:
        """True when either an enabled BYOK cloud API key or a local runtime is ready."""
        return self.is_cloud_active() or self.is_llamacpp_alive() or self.is_ollama_alive()

    def is_llamacpp_alive(self, timeout_sec: float = 1.0) -> bool:
        """Check if local llama.cpp server (`llama-server`) is reachable."""
        try:
            req = urllib.request.Request(f"{self.llamacpp_host}/health", method="GET")
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                return resp.status == 200
        except Exception:
            return False

    def is_ollama_alive(self, timeout_sec: float = 1.0) -> bool:
        """Check if local Ollama daemon is reachable."""
        try:
            req = urllib.request.Request(f"{self.ollama_host}/api/version", method="GET")
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                return resp.status == 200
        except Exception:
            return False

    def list_ollama_models(self, timeout_sec: float = 1.5) -> list[str]:
        """List locally available models in Ollama."""
        try:
            req = urllib.request.Request(f"{self.ollama_host}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = data.get("models", [])
                return [m.get("name") for m in models if m.get("name")]
        except Exception:
            return []

    def list_cloud_models(self, timeout_sec: float = 10.0) -> list[str]:
        """List available models from OpenAI-compatible `/models` endpoint (NVIDIA NIM, etc.)."""
        if not self.cloud_api_key:
            return list(CLOUD_PROVIDERS.get(self.cloud_provider, {}).get("suggested_models") or [])
        req = urllib.request.Request(
            f"{self.cloud_base_url}/models",
            headers={
                "Authorization": f"Bearer {self.cloud_api_key}",
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            items = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            ids = [str(m.get("id") or "").strip() for m in items if isinstance(m, dict) and m.get("id")]
            return sorted(set(ids))[:120]
        except Exception:
            return list(CLOUD_PROVIDERS.get(self.cloud_provider, {}).get("suggested_models") or [])

    def get_status(self) -> dict[str, Any]:
        """Return diagnostic status of local and optional BYOK cloud AI tiers."""
        llamacpp_bin = find_llamacpp_binary()
        ollama_bin = find_ollama_binary()
        llamacpp_ok = self.is_llamacpp_alive()
        ollama_ok = self.is_ollama_alive()
        models = self.list_ollama_models() if ollama_ok else []
        guide = build_install_guide(llamacpp_bin, ollama_bin, llamacpp_ok, ollama_ok)
        cloud_ready = self.is_cloud_active()
        effective_mode = self.ai_mode if cloud_ready else "local_only"

        catalog = [
            {
                "id": pid,
                "name": meta["name"],
                "base_url": meta["base_url"],
                "env_key": meta["env_key"],
                "default_model": meta["default_model"],
                "suggested_models": list(meta["suggested_models"]),
            }
            for pid, meta in CLOUD_PROVIDERS.items()
        ]

        return {
            "mode": effective_mode,
            "setup_required": False if cloud_ready else guide["required"],
            "install_guide": guide,
            "tier1_vector_engine": "active (pure Python stdlib + local embeddings)",
            "cloud_api": {
                "provider": self.cloud_provider,
                "provider_name": CLOUD_PROVIDERS.get(self.cloud_provider, {}).get("name", self.cloud_provider),
                "default_provider": DEFAULT_CLOUD_PROVIDER,
                "ai_mode": self.ai_mode,
                "base_url": self.cloud_base_url,
                "model": self.cloud_model,
                "env_key": CLOUD_PROVIDERS.get(self.cloud_provider, {}).get("env_key", "NVIDIA_API_KEY"),
                "configured": self.has_cloud_api_key(),
                "active": cloud_ready,
                "masked_key": mask_api_key(self.cloud_api_key),
                "providers_catalog": catalog,
            },
            "tier2_local_slm": {
                "preferred_provider": self.config.get("tier2_provider", "llamacpp"),
                "llamacpp": {
                    "host": self.llamacpp_host,
                    "installed": bool(llamacpp_bin),
                    "binary": llamacpp_bin,
                    "reachable": llamacpp_ok,
                    "gbnf_supported": True,
                },
                "ollama": {
                    "host": self.ollama_host,
                    "target_model": self.ollama_model,
                    "installed": bool(ollama_bin),
                    "binary": ollama_bin,
                    "reachable": ollama_ok,
                    "installed_models": models,
                },
                "reachable": llamacpp_ok or ollama_ok or cloud_ready,
            },
        }

    # ---------------------------------------------------------------------------
    # Tier 2 (BYOK): OpenAI-compatible Cloud API (NVIDIA NIM default)
    # ---------------------------------------------------------------------------
    def generate_cloud(
        self,
        prompt: str,
        system_prompt: str = "",
        model: str | None = None,
        temperature: float = 0.2,
        format_json: bool = False,
        max_tokens: int = 4096,
        timeout_sec: float = 60.0,
    ) -> str:
        """Call OpenAI-compatible `/chat/completions` (NVIDIA NIM, OpenRouter, Groq, etc.)."""
        if not self.cloud_api_key:
            env_name = CLOUD_PROVIDERS.get(self.cloud_provider, {}).get("env_key", "NVIDIA_API_KEY")
            raise ConnectionError(f"Falta clave API para {self.cloud_provider} ({env_name}).")

        messages: list[dict[str, str]] = []
        sys_txt = system_prompt.strip()
        if format_json and "json" not in sys_txt.lower():
            sys_txt = (sys_txt + "\n\nRespond ONLY with a valid JSON object or array.").strip()
        if sys_txt:
            messages.append({"role": "system", "content": sys_txt})
        messages.append({"role": "user", "content": prompt})

        def _post(use_json_format: bool) -> str:
            payload_dict: dict[str, Any] = {
                "model": model or self.cloud_model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": False,
            }
            if use_json_format:
                payload_dict["response_format"] = {"type": "json_object"}
            payload = json.dumps(payload_dict).encode("utf-8")
            req = urllib.request.Request(
                f"{self.cloud_base_url}/chat/completions",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Authorization": f"Bearer {self.cloud_api_key}",
                    "User-Agent": "AutoJob/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            if not choices:
                raise ConnectionError(f"Respuesta vacía desde {self.cloud_provider}: {data}")
            msg = choices[0].get("message") or {}
            content = msg.get("content")
            if isinstance(content, list):
                content = "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
            if not content and msg.get("reasoning_content"):
                content = msg.get("reasoning_content")
            return str(content or "")

        try:
            return _post(bool(format_json))
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            if exc.code == 400 and format_json:
                # Some NIM/OpenAI-compatible models reject response_format=json_object
                try:
                    return _post(False)
                except urllib.error.URLError as exc2:
                    raise ConnectionError(f"Error HTTP {self.cloud_provider}: {exc2}") from exc2
            raise ConnectionError(f"Error HTTP {exc.code} desde {self.cloud_provider}: {err_body or exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise ConnectionError(f"No se pudo conectar con {self.cloud_provider} ({self.cloud_base_url}): {exc}") from exc

    def test_cloud_connection(self, timeout_sec: float = 20.0) -> dict[str, Any]:
        """Validate BYOK cloud API connectivity with a minimal inference ping."""
        t0 = time.monotonic()
        try:
            reply = self.generate_cloud(
                "Reply with the single word OK.",
                system_prompt="Output only OK.",
                temperature=0.0,
                max_tokens=128,
                timeout_sec=timeout_sec,
            )
            return {
                "ok": True,
                "provider": self.cloud_provider,
                "model": self.cloud_model,
                "base_url": self.cloud_base_url,
                "latency_ms": round((time.monotonic() - t0) * 1000, 1),
                "reply_preview": (reply or "").strip()[:120] or "(respuesta vacía OK)",
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": self.cloud_provider,
                "model": self.cloud_model,
                "base_url": self.cloud_base_url,
                "latency_ms": round((time.monotonic() - t0) * 1000, 1),
                "error": str(exc),
            }

    # ---------------------------------------------------------------------------
    # Tier 2a: llama.cpp (llama-server) with GBNF grammar support
    # ---------------------------------------------------------------------------
    def generate_llamacpp(
        self,
        prompt: str,
        system_prompt: str = "",
        grammar: str = "",
        temperature: float = 0.2,
        n_predict: int = 1024,
        timeout_sec: float = 60.0,
    ) -> str:
        """Call local llama.cpp server (`/completion`) via standard library HTTP."""
        full_prompt = f"{system_prompt.strip()}\n\n{prompt.strip()}" if system_prompt else prompt
        payload_dict: dict[str, Any] = {
            "prompt": full_prompt,
            "temperature": temperature,
            "n_predict": n_predict,
            "stream": False,
        }
        if grammar:
            payload_dict["grammar"] = grammar

        payload = json.dumps(payload_dict).encode("utf-8")
        req = urllib.request.Request(
            f"{self.llamacpp_host}/completion",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return str(data.get("content", ""))
        except urllib.error.URLError as exc:
            raise ConnectionError(
                f"Cannot connect to local llama.cpp server at {self.llamacpp_host}: {exc}. "
                "Start `llama-server -m <model.gguf> --port 8080`."
            ) from exc

    # ---------------------------------------------------------------------------
    # Tier 2b: Local SLM (Ollama)
    # ---------------------------------------------------------------------------
    def generate_local(
        self,
        prompt: str,
        system_prompt: str = "",
        model: str | None = None,
        temperature: float = 0.2,
        format_json: bool = False,
        timeout_sec: float = 120.0,
    ) -> str:
        """Call local Ollama SLM via standard library HTTP."""
        target_model = model or self.ollama_model
        if model is None:
            installed = self.list_ollama_models()
            if installed and target_model not in installed:
                chat_models = [m for m in installed if "embed" not in m.lower()]
                if chat_models:
                    target_model = chat_models[0]
        payload_dict: dict[str, Any] = {
            "model": target_model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if system_prompt:
            payload_dict["system"] = system_prompt
        if format_json:
            payload_dict["format"] = "json"

        payload = json.dumps(payload_dict).encode("utf-8")
        req = urllib.request.Request(
            f"{self.ollama_host}/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return str(data.get("response", ""))
        except urllib.error.URLError as exc:
            raise ConnectionError(
                f"Cannot connect to local Ollama at {self.ollama_host}: {exc}. "
                "Ensure Ollama is running (`ollama serve`)."
            ) from exc

    # ---------------------------------------------------------------------------
    # General Routing (Local + Optional BYOK Cloud)
    # ---------------------------------------------------------------------------
    def _generate_local_tier2(
        self,
        prompt: str,
        system_prompt: str = "",
        format_json: bool = False,
        grammar: str = "",
    ) -> str | None:
        preferred = self.config.get("tier2_provider", "llamacpp")
        if preferred == "llamacpp":
            if self.is_llamacpp_alive():
                return self.generate_llamacpp(prompt, system_prompt=system_prompt, grammar=grammar)
            if self.is_ollama_alive():
                return self.generate_local(prompt, system_prompt=system_prompt, format_json=format_json)
        else:
            if self.is_ollama_alive():
                return self.generate_local(prompt, system_prompt=system_prompt, format_json=format_json)
            if self.is_llamacpp_alive():
                return self.generate_llamacpp(prompt, system_prompt=system_prompt, grammar=grammar)
        return None

    def generate(
        self,
        prompt: str,
        system_prompt: str = "",
        tier: int = 2,
        format_json: bool = False,
        grammar: str = "",
    ) -> str:
        """Route generation request across local SLMs and optional BYOK cloud API (NVIDIA NIM default)."""
        if tier != 2:
            raise ValueError(
                f"Unsupported tier {tier}. AutoJob supports tier=2 inference (local or BYOK)."
            )

        want_json = bool(format_json or grammar)
        last_cloud_err: Exception | None = None

        if self.ai_mode in ("api_first", "api_only") and self.has_cloud_api_key() and not self.is_provider_open(self.cloud_provider):
            try:
                return self.generate_cloud(
                    prompt, system_prompt=system_prompt, format_json=want_json
                )
            except Exception as exc:
                self.trip_provider(self.cloud_provider)
                last_cloud_err = exc
                if self.ai_mode == "api_only":
                    raise ConnectionError(str(exc)) from exc

        local_out = self._generate_local_tier2(
            prompt, system_prompt=system_prompt, format_json=format_json, grammar=grammar
        )
        if local_out is not None:
            return local_out

        if self.ai_mode == "local_first" and self.has_cloud_api_key():
            try:
                return self.generate_cloud(
                    prompt, system_prompt=system_prompt, format_json=want_json
                )
            except Exception as exc:
                last_cloud_err = exc

        if last_cloud_err is not None:
            raise ConnectionError(
                f"Error en API externa ({self.cloud_provider}): {last_cloud_err}. "
                "Tampoco hay motor local Ollama o llama.cpp en ejecución."
            ) from last_cloud_err

        guide = build_install_guide(
            find_llamacpp_binary(), find_ollama_binary(), False, False
        )
        raise ConnectionError(
            f"{guide['message']} Configura una API Key de NVIDIA NIM en Ajustes o inicia Ollama / llama.cpp."
        )

    # ---------------------------------------------------------------------------
    # Domain-Specific AI Helpers
    # ---------------------------------------------------------------------------
    def generate_form_answers(
        self,
        fields: list[dict[str, Any]],
        candidate_profile: dict[str, Any] | None = None,
    ) -> dict[str, str]:
        """Generate smart responses for application form fields."""
        answers: dict[str, str] = {}
        identity = (candidate_profile or {}).get("identity", {})
        open_ended_queries: list[dict[str, Any]] = []

        for f in fields:
            selector = f.get("selector", "")
            name = (f.get("name") or "").lower()
            placeholder = (f.get("placeholder") or "").lower()
            label = (f.get("label") or "").lower()
            field_type = f.get("type", "input[text]")
            combined = f"{name} {placeholder} {label} {selector}".lower().replace("_", " ").replace("-", " ")

            if any(k in combined for k in ("first name", "firstname", "primer nombre")):
                answers[selector] = identity.get("first_name", identity.get("name", "Candidate"))
            elif any(k in combined for k in ("last name", "lastname", "apellido")):
                answers[selector] = identity.get("last_name", "")
            elif any(k in combined for k in ("full name", "fullname", "your name", "nombre", "name")):
                answers[selector] = identity.get("name", "Candidate")
            elif any(k in combined for k in ("email", "correo")):
                answers[selector] = identity.get("email", "candidate@example.com")
            elif any(k in combined for k in ("phone", "teléfono", "telefono", "mobile", "celular")):
                answers[selector] = identity.get("phone", "+1 555-0100")
            elif "linkedin" in combined:
                answers[selector] = identity.get("linkedin", "https://linkedin.com")
            elif "github" in combined:
                answers[selector] = identity.get("github", "https://github.com")
            elif any(k in combined for k in ("portfolio", "website", "sitio web")):
                answers[selector] = identity.get("portfolio", "https://example.com")
            elif any(k in combined for k in ("cv", "resume", "curriculum")):
                answers[selector] = "cv.pdf"
            elif any(k in combined for k in ("cover", "letter", "carta")):
                answers[selector] = "cover-letter.pdf"
            elif field_type == "select":
                opts = f.get("options", [])
                answers[selector] = opts[1] if len(opts) > 1 else (opts[0] if opts else "")
            elif field_type in ("textarea", "input[text]"):
                open_ended_queries.append({"selector": selector, "question": f.get("label") or f.get("placeholder") or name})
            else:
                answers[selector] = ""

        if open_ended_queries:
            can_use_slm = self.is_any_backend_alive()
            for item in open_ended_queries:
                q = item["question"]
                if can_use_slm:
                    try:
                        prompt = (
                            f"Generate a professional, concise, direct response (1-3 sentences) "
                            f"for a job application field asking: '{q}'. "
                            f"Answer in first person without clichés."
                        )
                        ans = self.generate(prompt, tier=2).strip().strip('"')
                        answers[item["selector"]] = ans
                        continue
                    except Exception:
                        pass
                answers[item["selector"]] = "Available on request."

        return answers


def gateway_is_alive(gw: Any) -> bool:
    """Backward-compatible liveness check across LLMGateway and test fake gateways."""
    if gw is None:
        return False
    if hasattr(gw, "is_any_backend_alive"):
        return bool(gw.is_any_backend_alive())
    llamacpp_fn = getattr(gw, "is_llamacpp_alive", None)
    ollama_fn = getattr(gw, "is_ollama_alive", None)
    return bool((callable(llamacpp_fn) and llamacpp_fn()) or (callable(ollama_fn) and ollama_fn()))


def main() -> None:
    parser = argparse.ArgumentParser(description="AutoJob 100% Local AI Gateway (llama.cpp & Ollama)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("status", help="Check local AI runtimes (llama.cpp / Ollama)")

    p_gen = subparsers.add_parser("generate", help="Generate text via local AI")
    p_gen.add_argument("--prompt", required=True, help="Input prompt")
    p_gen.add_argument("--system", default="", help="Optional system prompt")
    p_gen.add_argument("--tier", type=int, default=2, choices=[2], help="Model tier (2=Local)")
    p_gen.add_argument("--json", action="store_true", help="Output as JSON")

    args = parser.parse_args()
    gateway = LLMGateway()

    if args.command == "status":
        print(json.dumps(gateway.get_status(), indent=2))
    elif args.command == "generate":
        try:
            res = gateway.generate(args.prompt, system_prompt=args.system, tier=args.tier)
            if args.json:
                print(json.dumps({"response": res, "tier": args.tier}))
            else:
                print(res)
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
