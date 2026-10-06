"""Tests for .opencode/dashboard/upload_cv.py - CV upload validator (wizard Fase 1).

The dashboard runs on stdlib only, so uploads arrive as base64 JSON
(no multipart). These pin: real-PDF validation by %PDF header (not just
extension), the 10 MB cap, filename sanitization (no path traversal), and
no silent overwrites.
"""
import base64
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / ".opencode" / "dashboard"))

from upload_cv import save_cv, validate_cv_upload
from server import write_profile_updates


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


PDF = b"%PDF-1.4\n1 0 obj\n<<>>\n"


class ValidateCase(unittest.TestCase):
    def test_accepts_real_pdf(self):
        name, data = validate_cv_upload("Mi CV.pdf", b64(PDF + b"contenido"))
        self.assertTrue(name.endswith(".pdf"))
        self.assertEqual(data, PDF + b"contenido")

    def test_rejects_non_pdf_with_pdf_extension(self):
        with self.assertRaises(ValueError):
            validate_cv_upload("cv.pdf", b64(b"hola mundo, no soy un pdf"))

    def test_rejects_over_limit(self):
        big = PDF + b"x" * (10 * 1024 * 1024 + 1)
        with self.assertRaises(ValueError):
            validate_cv_upload("cv.pdf", b64(big))

    def test_sanitizes_traversal(self):
        name, _ = validate_cv_upload("../../evil.pdf", b64(PDF))
        self.assertNotIn("..", name)
        self.assertNotIn("/", name)
        self.assertNotIn("\\", name)
        self.assertTrue(name.endswith(".pdf"))

    def test_rejects_invalid_base64(self):
        with self.assertRaises(ValueError):
            validate_cv_upload("cv.pdf", "!!!no-es-base64!!!")


class SaveCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_saves_and_returns_path(self):
        saved = save_cv("cv.pdf", PDF, str(self.tmp))
        self.assertEqual(Path(saved).read_bytes(), PDF)

    def test_no_silent_overwrite(self):
        (self.tmp / "cv.pdf").write_bytes(b"original")
        with self.assertRaises(FileExistsError):
            save_cv("cv.pdf", PDF, str(self.tmp))
        self.assertEqual((self.tmp / "cv.pdf").read_bytes(), b"original")

    def test_overwrite_when_allowed(self):
        (self.tmp / "cv.pdf").write_bytes(b"original")
        saved = save_cv("cv.pdf", PDF, str(self.tmp), overwrite=True)
        self.assertEqual(Path(saved).read_bytes(), PDF)


class ProfileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _langs(self):
        return [
            {"lang": "Español", "level": "Nativo"},
            {"lang": "Inglés", "level": "B2"},
        ]

    def test_upload_endpoint_writes_languages(self):
        write_profile_updates(
            str(self.tmp), self._langs(), "remoto", "",
            "quiero reorientarme a datos")
        text = (self.tmp / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("Español", text)
        self.assertIn("B2", text)

    def test_profile_updates_are_idempotent(self):
        write_profile_updates(
            str(self.tmp), self._langs(), "remoto", "",
            "quiero reorientarme a datos")
        first = (self.tmp / "CLAUDE.md").read_text(encoding="utf-8")
        write_profile_updates(
            str(self.tmp), self._langs(), "remoto", "",
            "quiero reorientarme a datos")
        second = (self.tmp / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertEqual(first, second)
        self.assertEqual(first.count("<!-- DASHBOARD-LANGUAGES -->"), 1)

    def test_rejects_unknown_level(self):
        with self.assertRaises(ValueError):
            write_profile_updates(
                str(self.tmp),
                [{"lang": "Inglés", "level": "Fluido-mas-o-menos"}],
                "remoto", "", "")


class HandleUploadCase(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _body(self, **over):
        body = {"filename": "cv.pdf",
                "data_b64": b64(PDF),
                "languages": [{"lang": "Español", "level": "Nativo"}],
                "workMode": "remoto", "location": "", "notes": ""}
        body.update(over)
        return body

    def test_validates_profile_before_saving(self):
        import server
        body = self._body(
            languages=[{"lang": "Inglés", "level": "Fluido-mas-o-menos"}])
        with self.assertRaises(ValueError):
            server.handle_upload(body, str(self.tmp))
        self.assertFalse((self.tmp / "documents" / "cv" / "cv.pdf").exists())

    def test_returns_saved_and_job(self):
        import server
        real_launch = server.launch_job
        server.launch_job = lambda command, args: {"id": "abc",
                                                   "command": command}
        try:
            res = server.handle_upload(self._body(), str(self.tmp))
        finally:
            server.launch_job = real_launch
        self.assertTrue(res["saved"].endswith("cv.pdf"))
        self.assertEqual(res["job"]["id"], "abc")
        self.assertTrue((self.tmp / "documents" / "cv" / "cv.pdf").exists())


if __name__ == "__main__":
    unittest.main()
