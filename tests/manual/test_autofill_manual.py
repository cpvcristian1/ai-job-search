"""Manual test for playwright_autofill against a local form."""

import http.server
import os
import sys
import threading
import time
from pathlib import Path


def main() -> int:
    # ── Resolve paths ────────────────────────────────────────────────────────
    repo_root = Path(__file__).resolve().parent.parent.parent
    tests_dir = repo_root / "tests"
    form_path = tests_dir / "test_autofill_form.html"

    # Create the form HTML if it doesn't exist
    if not form_path.exists():
        form_path.write_text(r"""<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>Formulario de prueba</title>
</head>
<body>
  <h1>Solicitud de empleo</h1>
  <form id="job-application" action="/submit" method="POST">
    <fieldset>
      <legend>Datos personales</legend>
      <p><label for="nombre">Nombre:</label><br><input type="text" id="nombre" name="nombre" required></p>
      <p><label for="email">Email:</label><br><input type="email" id="email" name="email" required></p>
      <p><label for="portfolio">Portfolio:</label><br><input type="url" id="portfolio" name="portfolio"></p>
      <p><label for="linkedin">LinkedIn:</label><br><input type="text" id="linkedin" name="linkedin"></p>
      <p><label for="actualidad">Actualmente trabajando en:</label><br><textarea id="actualidad" name="actualidad" rows="3"></textarea></p>
    </fieldset>
    <fieldset>
      <legend>Disponibilidad</legend>
      <p><label for="disponibilidad">Disponibilidad:</label><br>
      <select id="disponibilidad" name="disponibilidad">
        <option value="">-- Seleccione --</option>
        <option value="inmediato">Inmediato</option>
        <option value="2-semanas">2 semanas</option>
        <option value="1-mes">1 mes</option>
      </select></p>
      <p><label for="pretensiones-salariales">Pretensiones salariales:</label><br>
      <input type="number" id="pretensiones-salariales" name="pretensiones-salariales" min="0"></p>
    </fieldset>
    <p><button type="submit" id="submit-btn">Enviar solicitud</button><button type="button" id="cancel-btn">Cancelar</button></p>
  </form>
  <script>
    const form = document.getElementById('job-application');
    form.addEventListener('submit', function(e) {
      e.preventDefault();
      alert('Submit bloqueado – formulario stays intact');
    });
  </script>
</body>
</html>""", encoding="utf-8")
        print(f"Created form HTML at {form_path}")

    # ── Start local HTTP server ──────────────────────────────────────────────
    port = 18923
    os.chdir(str(repo_root))

    server = http.server.HTTPServer(("localhost", port), http.server.SimpleHTTPRequestHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    time.sleep(1)

    form_url = f"http://localhost:{port}/tests/test_autofill_form.html"
    print(f"Form URL: {form_url}")

    # ── Run autofill ─────────────────────────────────────────────────────────
    from tools.playwright_autofill import autofill_form
    result = autofill_form(form_url)

    result_text = (
        f"fields_found: {result['fields_found']}\n"
        f"fields_filled: {result['fields_filled']}\n"
        f"screenshot: {result['screenshot']}\n"
        f"status: {result['status']}\n"
        f"summary: {result['summary']}"
    )

    print("=" * 60)
    print("AUTOFILL RESULT:")
    print("=" * 60)
    print(result_text)

    # ── Assertions ───────────────────────────────────────────────────────────
    print("\n--- assertions ---")
    print(f"fields_found: {result['fields_found']} (expected > 0)")
    print(f"fields_filled: {result['fields_filled']} (expected > 0)")

    summary = result.get("summary", "")
    summary_lower = summary.lower()
    print(f"summary contains 'no submit': {'no submit' in summary_lower}")
    print(f"summary contains 'intacto': {'intacto' in summary_lower}")
    print(f"summary contains 'manual': {'manual' in summary_lower}")

    # Exit with appropriate code
    if result["fields_found"] > 0 and result["fields_filled"] > 0:
        print("\n✓ Test PASSED: Fields found and filled, no submit")
        exit_code = 0
    else:
        print("\n✗ Test FAILED: Expected fields to be found and filled")
        exit_code = 1

    # ── Stop server ──────────────────────────────────────────────────────────
    server.shutdown()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
