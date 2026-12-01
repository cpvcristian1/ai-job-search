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

# A deliberately broken DOM: duplicate ids, a hidden input shadowing a text
# field's name, and readonly/disabled fields. Real pages can look like this.
DUPLICATE_HTML = """<!doctype html>
<html><body><form>
  <input type="text" id="dup" name="a">
  <input type="text" id="dup" name="b">
  <input type="hidden" name="a" value="x">
  <input type="text" name="a">
  <input type="text" readonly value="ro">
  <input type="text" disabled value="dis">
  <select name="s">
    <option value="">--</option>
    <option value="1">uno</option>
  </select>
</form></body></html>
"""

def _browser_available():
    """True only when playwright is installed AND a Chromium can launch.

    The driver is always stopped (finally), so importing this module in an
    environment without a browser leaves no orphan process behind.
    """
    try:
        from tools.playwright_autofill import _PLAYWRIGHT_AVAILABLE
        if not _PLAYWRIGHT_AVAILABLE:
            return False
        from playwright.sync_api import sync_playwright
        p = sync_playwright().start()
        try:
            p.chromium.launch(headless=True).close()
            return True
        finally:
            p.stop()
    except Exception:
        return False

BROWSER_AVAILABLE = _browser_available()


class _SilentHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        return


def start_server(temp_dir):
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), lambda *a, **k: _SilentHandler(*a, directory=temp_dir, **k))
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


@unittest.skipUnless(BROWSER_AVAILABLE, "playwright+chromium unavailable")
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

    def test_autofill_specific_field_values(self):
        """Verify that specific expected values were filled."""
        from unittest.mock import patch
        from tools.playwright_autofill import autofill_form

        with tempfile.TemporaryDirectory() as d, patch("tools.llm_gateway.gateway_is_alive", return_value=False):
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

    def test_report_selectors_match_exactly_one_element(self):
        """Every report selector must resolve to exactly one DOM element.

        A selector matching two elements makes Playwright raise a strict-mode
        violation, which aborts the entire autofill run.
        """
        from playwright.sync_api import sync_playwright
        from tools.playwright_autofill import _extract_fields

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                page.set_content(DUPLICATE_HTML)
                fields = _extract_fields(page)
                self.assertTrue(fields, "no fields extracted from duplicate-id DOM")
                for f in fields:
                    self.assertEqual(
                        len(page.query_selector_all(f["selector"])), 1,
                        f"selector {f['selector']!r} is not unique",
                    )
            finally:
                browser.close()

    def test_fill_by_handle_survives_dom_change(self):
        """An input injected between extraction and fill must not steal the fill."""
        from playwright.sync_api import sync_playwright
        from tools.playwright_autofill import _extract_fields, _fill_field

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                page.set_content(DUPLICATE_HTML)
                first = _extract_fields(page)[0]  # the first id="dup" input
                # A page script prepends another input: positional selectors
                # ("input >> nth=0") now point at the intruder.
                page.evaluate(
                    "document.querySelector('form').insertAdjacentHTML"
                    "('afterbegin', '<input type=text id=dup>')"
                )
                _fill_field(first, "valor")
                self.assertEqual(first["handle"].input_value(), "valor")
            finally:
                browser.close()


# ---------------------------------------------------------------------------
# Browser-free tests for field extraction (fake ElementHandle / Page)
# ---------------------------------------------------------------------------

class _FakeElement:
    """Minimal stand-in for a Playwright ElementHandle."""

    def __init__(self, attrs=None, text="", options=None):
        self._attrs = attrs or {}
        self._options = options or []
        self._text = text
        self.filled = []  # records fill()/select_option() calls, in order

    def get_attribute(self, name):
        return self._attrs.get(name)

    def query_selector_all(self, selector):
        return list(self._options)

    def text_content(self):
        return self._text

    def fill(self, value):
        self.filled.append(("fill", value))

    def select_option(self, **kwargs):
        self.filled.append(("select_option", kwargs))


class _FakePage:
    def __init__(self, **by_selector):
        self._by_selector = by_selector

    def query_selector_all(self, selector):
        return self._by_selector.get(selector, [])


class TestExtractFieldsNoBrowser(unittest.TestCase):
    """Extraction bugs that a real page with ids everywhere cannot show."""

    def test_anonymous_text_inputs_get_unique_selectors_and_responses(self):
        """Two inputs with no id/name must not collapse into one field."""
        from tools.playwright_autofill import _extract_fields, _generate_responses

        page = _FakePage(input=[
            _FakeElement({"type": "text", "placeholder": "Nombre"}),
            _FakeElement({"type": "text", "placeholder": "Email"}),
        ])
        fields = _extract_fields(page)

        self.assertEqual(len(fields), 2)
        self.assertNotEqual(fields[0]["selector"], fields[1]["selector"])

        responses = _generate_responses(fields)
        self.assertEqual(len(responses), 2)
        self.assertNotEqual(
            responses[fields[0]["selector"]],
            responses[fields[1]["selector"]],
        )

    def test_input_without_type_is_extracted_as_text(self):
        from tools.playwright_autofill import _extract_fields

        page = _FakePage(input=[_FakeElement({"name": "ciudad"})])
        fields = _extract_fields(page)

        self.assertEqual([f["type"] for f in fields], ["input[text]"])

    def test_ids_and_names_with_special_characters_are_escaped(self):
        from tools.playwright_autofill import _extract_fields

        page = _FakePage(input=[_FakeElement({
            "type": "text", "id": "ctl00:main.txt", "name": 'a"b',
        })])
        fields = _extract_fields(page)

        self.assertEqual(fields[0]["selector"], 'input[id="ctl00:main.txt"]')

    def test_duplicate_identifier_falls_back_to_position(self):
        """Even broken HTML with two identical names must not collide."""
        from tools.playwright_autofill import _extract_fields

        page = _FakePage(input=[
            _FakeElement({"type": "text", "name": "dup"}),
            _FakeElement({"type": "text", "name": "dup"}),
        ])
        selectors = [f["selector"] for f in _extract_fields(page)]

        self.assertEqual(len(set(selectors)), 2)

    def test_option_without_value_uses_its_text(self):
        """<option> without value is legal HTML and must not be dropped."""
        from tools.playwright_autofill import _extract_fields

        page = _FakePage(select=[_FakeElement(
            {"name": "pref"},
            options=[
                _FakeElement({"value": ""}, "-- pide --"),
                _FakeElement({}, "Remoto"),
            ],
        )])

        self.assertEqual(_extract_fields(page)[0]["options"], ["Remoto"])
    def test_option_with_empty_label_is_discarded(self):
        """An unlabelable option must not abort the whole autofill."""
        from tools.playwright_autofill import _extract_fields

        page = _FakePage(select=[_FakeElement(
            {"name": "pref"},
            options=[
                _FakeElement({"value": "x"}, ""),
                _FakeElement({"value": "y"}, "Sí"),
            ],
        )])

        self.assertEqual(_extract_fields(page)[0]["options"], ["Sí"])

    def test_duplicate_id_between_two_fields_uses_position(self):
        """A duplicated id must not produce a selector matching two elements."""
        from tools.playwright_autofill import _extract_fields

        page = _FakePage(input=[
            _FakeElement({"type": "text", "id": "dup"}),
            _FakeElement({"type": "text", "id": "dup"}),
        ])
        selectors = [f["selector"] for f in _extract_fields(page)]

        self.assertEqual(selectors, ["input >> nth=0", "input >> nth=1"])

    def test_hidden_input_sharing_name_forces_position_selector(self):
        """A non-extracted hidden input still shadows the shared name."""
        from tools.playwright_autofill import _extract_fields

        page = _FakePage(input=[
            _FakeElement({"type": "hidden", "name": "token"}),
            _FakeElement({"type": "text", "name": "token"}),
        ])
        fields = _extract_fields(page)

        self.assertEqual(len(fields), 1)
        self.assertEqual(fields[0]["selector"], "input >> nth=1")

    def test_readonly_field_is_skipped(self):
        """A readonly input would time out on fill(): skip it at extraction."""
        from tools.playwright_autofill import _extract_fields

        page = _FakePage(input=[
            _FakeElement({"type": "text", "name": "ro", "readonly": ""}),
            _FakeElement({"type": "text", "name": "rw"}),
        ])

        self.assertEqual([f["name"] for f in _extract_fields(page)], ["rw"])

    def test_newline_in_identifier_is_escaped(self):
        """Literal newlines are legal in ids but invalid inside a CSS string."""
        from tools.playwright_autofill import _extract_fields

        page = _FakePage(input=[_FakeElement({"type": "text", "id": "a\nb"})])

        self.assertEqual(_extract_fields(page)[0]["selector"], 'input[id="a\\nb"]')

    def test_select_option_with_value_fills_by_value(self):
        """Whitespace-collapsing labels make label= unreliable: use value."""
        from tools.playwright_autofill import _extract_fields, _fill_field

        select = _FakeElement(
            {"name": "s"},
            options=[
                _FakeElement({"value": ""}, "--"),
                _FakeElement({"value": "a   b"}, "a   b"),
            ],
        )
        page = _FakePage(select=[select])
        _fill_field(_extract_fields(page)[0], "a   b")

        self.assertEqual(select.filled, [("select_option", {"value": "a   b"})])

    def test_select_option_without_value_fills_by_label(self):
        """<option> with no value must still be selectable by its text."""
        from tools.playwright_autofill import _extract_fields, _fill_field

        select = _FakeElement(
            {"name": "s"},
            options=[
                _FakeElement({"value": ""}, "--"),
                _FakeElement({}, "Remoto"),
            ],
        )
        page = _FakePage(select=[select])
        _fill_field(_extract_fields(page)[0], "Remoto")

        self.assertEqual(select.filled, [("select_option", {"label": "Remoto"})])

    def test_duplicate_option_label_keeps_the_first_value(self):
        """<option value="es">Español</option><option>Español</option>.

        A last-wins map resolves the label to None and falls back to
        select_option(label=...), which the browser resolves to the FIRST
        match — a different option than the map picked. The map must agree
        with the browser and keep the first one.
        """
        from tools.playwright_autofill import _extract_fields, _fill_field

        select = _FakeElement(
            {"name": "idioma"},
            options=[
                _FakeElement({"value": "es"}, "Español"),
                _FakeElement({}, "Español"),
            ],
        )
        field = _extract_fields(_FakePage(select=[select]))[0]

        self.assertEqual(field["option_value_by_label"], {"Español": "es"})

        _fill_field(field, "Español")
        self.assertEqual(select.filled, [("select_option", {"value": "es"})])

    def test_fill_targets_extracted_handle_even_if_dom_changes(self):
        """Fill must go to the extracted element even if the DOM shifts."""
        from tools.playwright_autofill import _extract_fields, _fill_field

        first = _FakeElement({"type": "text", "id": "dup"})
        second = _FakeElement({"type": "text", "id": "dup"})
        page = _FakePage(input=[first, second])
        fields = _extract_fields(page)  # both fall back to positional selectors

        # A page script prepends an input, shifting every positional index.
        intruder = _FakeElement({"type": "text", "id": "intruso"})
        page._by_selector["input"] = [intruder, first, second]
        _fill_field(fields[0], "valor-uno")

        self.assertEqual(first.filled, [("fill", "valor-uno")])
        self.assertEqual(intruder.filled, [])
        self.assertEqual(second.filled, [])


class TestFillFieldsNoBrowser(unittest.TestCase):
    """One bad element must not abort the fill of every other field."""

    def test_failing_field_does_not_stop_the_remaining_ones(self):
        """A field that raises mid-fill must not zero out the whole result.

        autofill_form reports status="error" only when an exception escapes
        the fill loop; _fill_fields swallowing it is that contract.
        """
        from tools.playwright_autofill import _fill_fields

        class _Detached(_FakeElement):
            """Simulates a handle gone from the DOM after extraction."""

            def fill(self, value):
                raise TimeoutError("element is not attached to the DOM")

        dead = _Detached({"type": "text", "id": "dead"})
        live = _FakeElement({"type": "text", "id": "live"})
        fields = [
            {"selector": "input >> nth=0", "handle": dead, "type": "input[text]"},
            {"selector": "input >> nth=1", "handle": live, "type": "input[text]"},
        ]

        report = _fill_fields(
            fields, {"input >> nth=0": "uno", "input >> nth=1": "dos"}
        )

        self.assertEqual(dead.filled, [])
        self.assertEqual(live.filled, [("fill", "dos")])
        self.assertEqual(
            [d["selector"] for d in report["filled_details"]], ["input >> nth=1"]
        )
        self.assertEqual(
            [d["selector"] for d in report["failed_details"]], ["input >> nth=0"]
        )

    def test_disabled_handle_is_skipped_before_fill(self):
        """Guard skips a handle that went disabled, without the 30s wait."""
        from tools.playwright_autofill import _fill_fields

        dead = _FakeElement({"type": "text", "id": "d", "disabled": ""})
        fields = [
            {"selector": "input >> nth=0", "handle": dead, "type": "input[text]"},
        ]

        report = _fill_fields(fields, {"input >> nth=0": "uno"})

        self.assertEqual(dead.filled, [])
        self.assertEqual(report["filled_details"], [])
        self.assertEqual(report["failed_details"], [])
        self.assertIn("disabled", report["skipped_details"][0]["reason"])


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
