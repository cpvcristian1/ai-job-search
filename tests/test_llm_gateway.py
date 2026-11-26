#!/usr/bin/env python3
"""Unit tests for tools/llm_gateway.py (Unified AI Gateway)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO = Path(__file__).resolve().parent.parent
TOOL = REPO / "tools" / "llm_gateway.py"

sys.path.insert(0, str(REPO / "tools"))
import llm_gateway as lg

_CLEAN_CLOUD_ENV = {
    "NVIDIA_API_KEY": "",
    "NVIDIA_NIM_API_KEY": "",
    "NIM_API_KEY": "",
    "OPENROUTER_API_KEY": "",
    "GROQ_API_KEY": "",
    "GEMINI_API_KEY": "",
    "OPENAI_API_KEY": "",
}


class TestLLMGatewayConfig(unittest.TestCase):
    def test_default_config(self):
        cfg = lg.GatewayConfig.load()
        self.assertIn("tier2_provider", cfg)
        self.assertIn("llamacpp_host", cfg)
        self.assertIn("ollama_host", cfg)
        self.assertEqual(cfg.get("cloud_provider"), "nvidia_nim")

    def test_get_status_structure(self):
        with patch.dict(os.environ, _CLEAN_CLOUD_ENV, clear=False), \
             patch("llm_gateway.load_dotenv_map", return_value={}):
            gateway = lg.LLMGateway()
            status = gateway.get_status()
            self.assertEqual(status.get("mode"), "local_only")
            self.assertIn("setup_required", status)
            self.assertIn("install_guide", status)
            self.assertIn("options", status["install_guide"])
            self.assertIn("tier1_vector_engine", status)
            self.assertIn("tier2_local_slm", status)
            self.assertIn("llamacpp", status["tier2_local_slm"])
            self.assertIn("installed", status["tier2_local_slm"]["llamacpp"])
            self.assertIn("binary", status["tier2_local_slm"]["llamacpp"])
            self.assertIn("ollama", status["tier2_local_slm"])
            self.assertIn("installed", status["tier2_local_slm"]["ollama"])
            self.assertIn("binary", status["tier2_local_slm"]["ollama"])
            self.assertIn("reachable", status["tier2_local_slm"])


class TestFormAnswersGeneration(unittest.TestCase):
    def setUp(self):
        self.gateway = lg.LLMGateway()
        self.candidate = {
            "identity": {
                "name": "Jane Doe",
                "email": "jane@example.com",
                "phone": "+1 555-1234",
                "linkedin": "https://linkedin.com/in/janedoe",
                "github": "https://github.com/janedoe",
            }
        }

    def test_deterministic_field_matching(self):
        fields = [
            {"selector": "#name", "name": "full_name", "type": "input[text]"},
            {"selector": "#email", "name": "email_address", "type": "input[email]"},
            {"selector": "#phone", "name": "mobile_phone", "type": "input[tel]"},
            {"selector": "#cv", "name": "resume", "type": "input[file]"},
            {"selector": "#cover", "name": "cover_letter", "type": "input[file]"},
        ]
        answers = self.gateway.generate_form_answers(fields, candidate_profile=self.candidate)
        self.assertEqual(answers["#name"], "Jane Doe")
        self.assertEqual(answers["#email"], "jane@example.com")
        self.assertEqual(answers["#phone"], "+1 555-1234")
        self.assertEqual(answers["#cv"], "cv.pdf")
        self.assertEqual(answers["#cover"], "cover-letter.pdf")

    def test_open_ended_questions_safe_fallback(self):
        fields = [
            {"selector": "#motivation", "name": "why_work_here", "label": "Why do you want to work here?", "type": "textarea"}
        ]
        # In testing without Ollama running, it gracefully produces a fallback
        answers = self.gateway.generate_form_answers(fields, candidate_profile=self.candidate)
        self.assertIn("#motivation", answers)
        self.assertTrue(len(answers["#motivation"]) > 0)


class TestRoutingGuards(unittest.TestCase):
    def setUp(self):
        self.gateway = lg.LLMGateway()

    def test_invalid_tier_raises(self):
        with self.assertRaises(ValueError):
            self.gateway.generate("hello", tier=3)

    def test_rejects_external_cloud_host(self):
        with self.assertRaises(ValueError):
            lg.LLMGateway(config={"llamacpp_host": "https://api.openai.com", "ollama_host": "http://127.0.0.1:11434"})
        with self.assertRaises(ValueError):
            lg.LLMGateway(config={"llamacpp_host": "http://127.0.0.1:8080", "ollama_host": "https://api.anthropic.com"})

    def test_llamacpp_completion_passes_gbnf_grammar(self):
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({"content": '{"ok": true}'}).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            out = self.gateway.generate_llamacpp("hi", grammar="root ::= \"ok\"")
            self.assertEqual(out, '{"ok": true}')
            req = mock_open.call_args[0][0]
            body = json.loads(req.data.decode("utf-8"))
            self.assertEqual(body["grammar"], 'root ::= "ok"')

    def test_offline_error_includes_install_instructions(self):
        gw = lg.LLMGateway(config={"ai_mode": "local_only"})
        with patch.object(gw, "is_llamacpp_alive", return_value=False), \
             patch.object(gw, "is_ollama_alive", return_value=False), \
             patch("llm_gateway.find_llamacpp_binary", return_value=None), \
             patch("llm_gateway.find_ollama_binary", return_value=None):
            with self.assertRaises(ConnectionError) as ctx:
                gw.generate("hello", tier=2)
            msg = str(ctx.exception)
            self.assertIn("Ollama", msg)
            self.assertIn("llama.cpp", msg)


class TestLLMGatewayCLI(unittest.TestCase):
    def test_cli_status(self):
        clean_env = dict(os.environ)
        clean_env.update(_CLEAN_CLOUD_ENV)
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run(
                [sys.executable, str(TOOL), "status"],
                capture_output=True,
                text=True,
                cwd=tmp,
                env=clean_env,
                check=True,
            )
            data = json.loads(res.stdout)
            self.assertIn(data.get("mode"), ("local_only", "api_first"))
            self.assertIn("tier1_vector_engine", data)
            self.assertIn("tier2_local_slm", data)
            self.assertIn("cloud_api", data)
            self.assertEqual(data["cloud_api"].get("default_provider"), "nvidia_nim")


class TestCloudBYOKGateway(unittest.TestCase):
    def test_nvidia_nim_default_when_api_key_present_in_dotenv(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lg.upsert_dotenv_keys(root, {"NVIDIA_API_KEY": "nvapi-secret-test-123456"})
            # Ensure TELEGRAM or other keys stay intact across upserts
            lg.upsert_dotenv_keys(root, {"TELEGRAM_BOT_TOKEN": "tg-ok"})
            env_map = lg.load_dotenv_map(root)
            self.assertEqual(env_map["NVIDIA_API_KEY"], "nvapi-secret-test-123456")
            self.assertEqual(env_map["TELEGRAM_BOT_TOKEN"], "tg-ok")

            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("NVIDIA_API_KEY", None)
                os.environ.pop("NVIDIA_NIM_API_KEY", None)
                cfg = lg.GatewayConfig.load(root=root)
                self.assertEqual(cfg["cloud_provider"], "nvidia_nim")
                self.assertEqual(cfg["ai_mode"], "api_first")
                gw = lg.LLMGateway(config=cfg, root=root)
                self.assertTrue(gw.is_cloud_active())
                st = gw.get_status()
                self.assertEqual(st["mode"], "api_first")
                self.assertFalse(st["setup_required"])
                self.assertNotIn("nvapi-secret-test-123456", json.dumps(st))
                self.assertEqual(st["cloud_api"]["masked_key"], "nvapi-****3456")

    def test_api_first_uses_cloud_and_falls_back_to_local(self):
        gw = lg.LLMGateway(config={
            "cloud_provider": "nvidia_nim",
            "cloud_base_url": "https://integrate.api.nvidia.com/v1",
            "cloud_model": "meta/llama-3.3-70b-instruct",
            "cloud_api_key": "nvapi-test-key-9999",
            "ai_mode": "api_first",
        })
        mock_resp = MagicMock()
        mock_resp.read.return_value = json.dumps({
            "choices": [{"message": {"content": "Respuesta NVIDIA NIM"}}]
        }).encode("utf-8")
        mock_resp.__enter__.return_value = mock_resp
        with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
            out = gw.generate("Hola", system_prompt="Sé breve", tier=2)
            self.assertEqual(out, "Respuesta NVIDIA NIM")
            req = mock_open.call_args[0][0]
            self.assertEqual(req.headers.get("Authorization"), "Bearer nvapi-test-key-9999")

        # Fallback to local when cloud raises and Ollama is alive
        with patch.object(gw, "generate_cloud", side_effect=ConnectionError("rate limit")), \
             patch.object(gw, "is_llamacpp_alive", return_value=False), \
             patch.object(gw, "is_ollama_alive", return_value=True), \
             patch.object(gw, "generate_local", return_value="Fallback local OK"):
            self.assertEqual(gw.generate("Hola", tier=2), "Fallback local OK")

    def test_rejects_plain_http_for_remote_cloud_url(self):
        with self.assertRaises(ValueError):
            lg.LLMGateway(config={
                "cloud_provider": "nvidia_nim",
                "cloud_base_url": "http://integrate.api.nvidia.com/v1",
                "cloud_api_key": "nvapi-1234",
            })


if __name__ == "__main__":
    import tempfile
    unittest.main()
