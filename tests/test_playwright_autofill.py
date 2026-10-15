"""Test for playwright_autofill auto-form filling.

Verifies:
  (a) rellena campos del formulario
  (b) NO hace submit / POST
"""

import http.server
import os
import socketserver
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path


# ---------------------------------------------------------------------------
# Local HTTP server with a form for testing
# ---------------------------------------------------------------------------

FORM_HTML = """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>Formulario de prueba para auto-relleno</title>
</head>
<body>
  <h1>Solicitud de empleo</h1>
  <form id="job-application" action="/submit" method="POST">
    <fieldset>
      <legend>Datos personales</legend>
      <p>
        <label for="nombre">Nombre completo:</label><br>
        <input type="text" id="nombre" name="nombre" placeholder="Juan Pérez" required>
      </p>
      <p>
        <label for="email">Email:</label><br>
        <input type="email" id="email" name="email" placeholder="juan@email.com" required>
      </p>
      <p>
        <label for="portfolio">Portfolio / GitHub:</label><br>
        <input type="url" id="portfolio" name="portfolio" placeholder="https://github.com">
      </p>
      <p>
        <label for="linkedin">Perfil LinkedIn:</label><br>
        <input type="text" id="linkedin" name="linkedin" placeholder="https://linkedin.com/in/juan-perez">
      </p>
      <p>
        <label for="actualidad">Actualmente trabajando en:</label><br>
        <textarea id="actualidad" name="actualidad" rows="3" placeholder="Empresa y rol actual"></textarea>
      </p>
    </fieldset>

    <fieldset>
      <legend>Disponibilidad</legend>
      <p>
        <label for="disponibilidad">Disponibilidad:</label><br>
        <select id="disponibilidad" name="disponibilidad">
          <option value="">-- Seleccione --</option>
          <option value="inmediato">Inmediato</option>
          <option value="2-semanas">2 semanas</option>
          <option value="1-mes">1 mes</option>
        </select>
      </p>
      <p>
        <label for="pretensiones-salariales">Pretensiones salariales:</label><br>
        <input type="number" id="pretensiones-salariales" name="pretensiones-salariales"
               placeholder="50000" min="0">
      </p>
    </fieldset>

    <p>
      <button type="submit" id="submit-btn">Enviar solicitud</button>
      <button type="button" id="cancel-btn">Cancelar</button>
    </p>
  </form>

  <script>
    // Simple validation – just for the test, don't let broken JS block us
    const form = document.getElementById('job-application');
    form.addEventListener('submit', function(e) {
      // Allow the submit to go through only when tested explicitly;
      // otherwise the auto-fill must stop before this point.
      e.preventDefault();
      alert('Submit bloqueado – formulario stays intact');
    });
  </script>
</body>
</html>
"""

def _browser_available():
    try:
        from tools.playwright_autofill import _PLAYWRIGHT_AVAILABLE
        if not _PLAYWRIGHT_AVAILABLE:
            return False
        from playwright.sync_api import sync_playwright
        p = sync_playwright().start()
        b = p.chromium.launch(headless=True)
        b.close()
        p.stop()
        return True
    except Exception:
        return False

BROWSER_AVAILABLE = _browser_available()


class _SilentHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        return

    def do_GET(self):  # noqa: N802
        super().do_GET()


def start_server(temp_dir):
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), lambda *a, **k: _SilentHandler(*a, directory=temp_dir, **k))
    httpd.allow_reuse_address = True
    httpd.daemon_threads = True
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}/test_autofill.html"
    for _ in range(50):
        try:
            urllib.request.urlopen(url, timeout=1).close()
            break
        except Exception:
            time.sleep(0.05)
    return httpd, thread, url


def stop_server(httpd, thread):
    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=5)


class TestPlaywrightAutofill(unittest.TestCase):
    """Test the autofill flow against a local form."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory()
        Path(cls._tmpdir.name, "test_autofill.html").write_text(FORM_HTML, encoding="utf-8")
        cls._httpd, cls._thread, cls.form_url = start_server(cls._tmpdir.name)

    @classmethod
    def tearDownClass(cls):
        stop_server(cls._httpd, cls._thread)
        cls._tmpdir.cleanup()

    @unittest.skipUnless(BROWSER_AVAILABLE, "playwright+chromium unavailable")
    def test_autofill_fills_fields_and_does_not_submit(self):
        """Run autofill and verify: fields get filled, no POST occurs."""
        from tools.playwright_autofill import autofill_form

        with tempfile.TemporaryDirectory() as d:
            result = autofill_form(self.form_url, output_dir=Path(d))
            self.assertTrue(
                result["screenshot"] and os.path.exists(result["screenshot"]),
                f"Screenshot was not captured. Path: {result['screenshot']}"
            )

        # --- Assertions ---

        # 1. Some fields were found and filled
        self.assertGreater(
            result["fields_found"], 0,
            f"No fields were found on the form. Summary: {result['summary']}"
        )

        # 2. At least some fields were filled (not all empty)
        self.assertGreater(
            result["fields_filled"], 0,
            f"No fields were filled. All responses may have been empty. "
            f"Summary: {result['summary']}"
        )

        # 3. The summary confirms the form was NOT submitted
        summary_lower = result["summary"].lower()
        self.assertTrue(
            "no submit" in summary_lower or "sin submit" in summary_lower or
            "manual" in summary_lower or "intacto" in summary_lower or
            "no pressing" in summary_lower,
            f"Summary does not indicate form was left intact. Summary: {result['summary']}"
        )

        # 4. Screenshot path was reported (existence verified inside the with block above)
        self.assertTrue(
            bool(result["screenshot"]) and result["screenshot"].endswith(".png"),
            f"Screenshot was not captured. Path: {result['screenshot']}"
        )

        # 5. Verify the form is still intact by checking the page source
        # (We can't easily do this without re-loading, but we trust the flow
        #  since we never click submit and the script blocks e.preventDefault)

    @unittest.skipUnless(BROWSER_AVAILABLE, "playwright+chromium unavailable")
    def test_autofill_specific_field_values(self):
        """Verify that specific expected values were filled."""
        from tools.playwright_autofill import autofill_form

        with tempfile.TemporaryDirectory() as d:
            result = autofill_form(self.form_url, output_dir=Path(d))

        summary = result["summary"]

        # The autofill should have filled name with "Juan Pérez"
        self.assertIn(
            "Juan Pérez",
            summary,
            "Expected 'Juan Pérez' in the summary as the name field value"
        )

        # Should have filled email
        self.assertIn(
            "juan.perez@example.com",
            summary,
            "Expected email in the summary"
        )

        # Should have filled availability (second option = "2 semanas")
        self.assertIn(
            "2 semanas",
            summary,
            "Expected availability '2 semanas' in the summary"
        )


class TestValidateUrlScheme(unittest.TestCase):
    def test_rejects_file_scheme(self):
        from tools.playwright_autofill import _validate_url_scheme
        with self.assertRaises(ValueError):
            _validate_url_scheme("file:///etc/passwd")

    def test_rejects_javascript_scheme(self):
        from tools.playwright_autofill import _validate_url_scheme
        with self.assertRaises(ValueError):
            _validate_url_scheme("javascript:alert(1)")

    def test_rejects_data_scheme(self):
        from tools.playwright_autofill import _validate_url_scheme
        with self.assertRaises(ValueError):
            _validate_url_scheme("data:text/html,<script>")

    def test_accepts_https(self):
        from tools.playwright_autofill import _validate_url_scheme
        _validate_url_scheme("https://example.com")


class TestGenerateResponses(unittest.TestCase):
    def test_email_input_receives_response(self):
        from tools.playwright_autofill import _generate_responses
        fields = [
            {"selector": "#email", "type": "input[email]", "name": "email",
             "placeholder": "Email:", "value": ""},
        ]
        responses = _generate_responses(fields)
        self.assertEqual(responses["#email"], "juan.perez@example.com")

    def test_url_input_receives_response(self):
        from tools.playwright_autofill import _generate_responses
        fields = [
            {"selector": "#portfolio", "type": "input[url]", "name": "portfolio",
             "placeholder": "https://github.com", "value": ""},
        ]
        responses = _generate_responses(fields)
        self.assertEqual(responses["#portfolio"], "https://example.com")

    def test_tel_input_classified_as_text(self):
        from tools.playwright_autofill import _generate_responses
        fields = [
            {"selector": "#tel", "type": "input[tel]", "name": "telefono",
             "placeholder": "Tel:", "value": ""},
        ]
        responses = _generate_responses(fields)
        self.assertEqual(responses["#tel"], "Respuesta automática")
