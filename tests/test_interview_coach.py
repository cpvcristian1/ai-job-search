#!/usr/bin/env python3
"""Tests for Phase 5: tools/interview_coach.py and /api/interview/* endpoints."""
from __future__ import annotations

import json
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

import interview_coach as ic


class _FakeAliveGateway:
    def is_llamacpp_alive(self):
        return False

    def is_ollama_alive(self):
        return True

    def generate(self, prompt, system_prompt="", tier=2):
        if "Coach this interview answer" in prompt:
            return json.dumps({
                "strengths": ["Buen contexto STAR y decisión de C++"],
                "improvements": ["Cuantifica la reducción de memoria con [X%]"],
                "star_outline": "S: Audio en C++ · T: Bajar latencia · A: Ring buffer lock-free · R: -75% latencia",
            })
        return json.dumps({
            "questions": [
                {"id": f"q{i+1}", "question": f"Pregunta personalizada #{i+1} sobre C++ y llama.cpp para el puesto?", "star_hint": "STAR con métrica real", "target_keywords": ["C++", "llama.cpp"]}
                for i in range(6)
            ]
        })


class TestInterviewCoach(unittest.TestCase):
    def test_generate_questions_deterministic_fallback_and_ai(self):
        job = {
            "company": "Indra",
            "title": "Senior C++ AI Engineer",
            "description": "Buscamos C++, Python, llama.cpp, Docker y Kubernetes.",
            "skills": ["C++", "Python", "Docker", "Kubernetes"],
        }
        det = ic.generate_interview_questions(job, root=REPO, use_ai=False)
        self.assertTrue(det["ok"])
        self.assertFalse(det["from_ai"])
        self.assertEqual(len(det["questions"]), 6)
        cats = [q["category"] for q in det["questions"]]
        self.assertEqual(cats, ["technical_core", "architecture_system", "project_deep_dive", "behavioral_star", "gap_mitigation", "role_motivation"])

        ai = ic.generate_interview_questions(job, root=REPO, gateway=_FakeAliveGateway(), use_ai=True)
        self.assertTrue(ai["from_ai"])
        self.assertEqual(len(ai["questions"]), 6)
        self.assertIn("llama.cpp", ai["questions"][0]["question"])

    def test_evaluate_answer_strong_star_vs_weak_with_fillers(self):
        q = {
            "id": "q1",
            "question": "Cuéntame cómo optimizaste latencia en tiempo real.",
            "target_keywords": ["C++", "llama.cpp", "Docker"],
        }
        strong_ans = (
            "En ese proyecto de voz en tiempo real teníamos el problema de que la inferencia tardaba demasiado. "
            "Mi objetivo era reducir la latencia por debajo de 300 ms en local sin salir a la nube. "
            "Para ello diseñé e implementé un servicio en C++ con llama.cpp y Docker eliminando copias de buffer. "
            "Como resultado logré reducir la latencia un 75% pasando de 900 ms a 220 ms en producción."
        )
        ev = ic.evaluate_answer(q, strong_ans, duration_seconds=26.0, language="es", use_ai=True, gateway=_FakeAliveGateway())
        self.assertGreaterEqual(ev["total_score"], 85)
        self.assertTrue(ev["has_metric"])
        self.assertEqual(ev["star"]["score"], 100)
        self.assertEqual(ev["keywords"]["covered"], ["C++", "llama.cpp", "Docker"])
        self.assertEqual(ev["fillers"]["count"], 0)
        self.assertEqual(ev["pace"]["pace_verdict"], "ideal")
        self.assertIsNotNone(ev["ai_feedback"])

        weak_ans = "Eh bueno pues nada o sea en plan literalmente hice cosas ahí y básicamente ayudé."
        ev_weak = ic.evaluate_answer(q, weak_ans, duration_seconds=2.0, language="es", use_ai=False)
        self.assertLess(ev_weak["total_score"], 45)
        self.assertGreaterEqual(ev_weak["fillers"]["count"], 3)
        self.assertFalse(ev_weak["has_metric"])
        self.assertGreater(len(ev_weak["tips"]), 0)

    def test_persistence_save_load_and_list(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            slug = ic.slugify_session("Glovo España", "Senior AI Engineer")
            self.assertEqual(slug, "glovo_espana_senior_ai_engineer")
            path = ic.save_interview_session(slug, {
                "company": "Glovo España",
                "role": "Senior AI Engineer",
                "language": "es",
                "questions": [{"id": "q1", "question": "Test?"}],
                "attempts": [{"question_id": "q1", "total_score": 88}],
            }, root=root)
            self.assertTrue(path.is_file())
            loaded = ic.load_interview_session(slug, root=root)
            self.assertEqual(loaded["attempts"][0]["total_score"], 88)
            listing = ic.list_interview_sessions(root=root)
            self.assertEqual(len(listing), 1)
            self.assertEqual(listing[0]["avg_score"], 88.0)


class TestInterviewHttpEndpoints(unittest.TestCase):
    def setUp(self):
        import server
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

        # Copy master_resume context fallback via mock ROOT having profile dir missing/graceful
        self.patch_root = mock.patch.object(server, "ROOT", str(self.tmp))
        self.patch_root.start()
        self.addCleanup(self.patch_root.stop)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def _post(self, path: str, body: dict):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def _get(self, path: str):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def test_start_evaluate_and_history_flow(self):
        st, started = self._post("/api/interview/start", {
            "company": "Indra",
            "role": "Embedded C++ Engineer",
            "description": "C++, RTOS, Linux, STM32",
            "language": "es",
            "use_ai": False,
        })
        self.assertEqual(st, 200)
        self.assertTrue(started["ok"])
        slug = started["slug"]
        self.assertEqual(len(started["session"]["questions"]), 6)

        st_ev, evaluated = self._post("/api/interview/evaluate", {
            "slug": slug,
            "question_id": "q1",
            "answer": "En ese proyecto el reto era procesar tramas en C++ y Linux. Implementé un pipeline lock-free reduciendo la latencia un 40% en pruebas.",
            "duration_seconds": 14.0,
            "use_ai": False,
        })
        self.assertEqual(st_ev, 200)
        self.assertTrue(evaluated["ok"])
        self.assertGreater(evaluated["evaluation"]["total_score"], 60)
        self.assertEqual(len(evaluated["session"]["attempts"]), 1)
        self.assertIsNone(evaluated["evaluation"]["redo_gain"])

        # Redo same question q1 with weak answer then check negative redo_gain, or start weak and improve!
        # Let's test q2 weak -> q2 strong redo_gain (+pts UP) and summary best/worst/hire_signal:
        _, ev_q2_weak = self._post("/api/interview/evaluate", {
            "slug": slug,
            "question_id": "q2",
            "answer": "Eh pues hice pruebas con Linux básicamente.",
            "use_ai": False,
        })
        first_q2 = ev_q2_weak["evaluation"]["total_score"]
        _, ev_q2_strong = self._post("/api/interview/evaluate", {
            "slug": slug,
            "question_id": "q2",
            "answer": "Durante el desarrollo en tiempo real mi objetivo era bajar el jitter de RTOS en Linux. Diseñé colas en C++ logrando mejorar un 65% el determinismo.",
            "duration_seconds": 15.0,
            "use_ai": False,
        })
        gain = ev_q2_strong["evaluation"]["redo_gain"]
        self.assertIsNotNone(gain)
        self.assertEqual(gain["before"], first_q2)
        self.assertGreater(gain["delta"], 0)
        self.assertEqual(gain["direction"], "up")
        self.assertIsNotNone(ev_q2_strong["summary"])
        self.assertEqual(ev_q2_strong["summary"]["answered_count"], 2)
        self.assertTrue(ev_q2_strong["summary"]["interlude_ready"])
        self.assertIn(ev_q2_strong["summary"]["hire_signal"], ("yes", "maybe", "no"))

        st_h, hist = self._get("/api/interview/history")
        self.assertEqual(st_h, 200)
        self.assertEqual(len(hist["sessions"]), 1)
        self.assertEqual(hist["sessions"][0]["slug"], slug)

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/interview/history?slug=nonexistent_slug")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
