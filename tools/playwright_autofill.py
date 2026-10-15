#!/usr/bin/env python3
"""Auto-fill job application forms with Playwright.

Flow:
  1. Open the form URL
  2. Extract all input/textarea/selection fields
  3. Generate responses using the model (or static data)
  4. Fill each field (but STOP before the submit button)
  5. Capture screenshot and summary
  6. NEVER press POST/submit

Critical: if any selector fails, the form must remain intact so the user can
fill it manually. No partial submits.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

_PLAYWRIGHT_AVAILABLE = False
try:
    if importlib.util.find_spec("playwright") is not None:
        from playwright.sync_api import Browser, Page, Playwright, sync_playwright
        _PLAYWRIGHT_AVAILABLE = True
except Exception:
    _PLAYWRIGHT_AVAILABLE = False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_fields(page: Page) -> list[dict]:
    """Return every interactive field on the page with its selector and type."""
    fields: list[dict] = []

    # Inputs (text, email, number, search, password, tel, url, date, month, week, time, month)
    for input_el in page.query_selector_all(
        'input[type="text"], input[type="email"], input[type="number"], '
        'input[type="search"], input[type="password"], input[type="tel"], '
        'input[type="url"], input[type="date"], input[type="month"], '
        'input[type="week"], input[type="time"]'
    ):
        tag_name = input_el.get_attribute("tag_name") or "input"
        field_type = input_el.get_attribute("type") or "text"
        name = input_el.get_attribute("name") or ""
        placeholder = input_el.get_attribute("placeholder") or ""
        value = input_el.get_attribute("value") or ""
        readonly = input_el.get_attribute("readonly")
        disabled = input_el.get_attribute("disabled")

        if disabled:
            continue

        _id = input_el.get_attribute("id") or ""
        _name = input_el.get_attribute("name") or ""
        if _id:
            selector = "#" + _id
        elif _name:
            selector = 'input[name="%s"]' % _name
        else:
            selector = "input"
        fields.append(
            {
                "selector": selector,
                "type": f"input[{field_type}]",
                "name": name,
                "placeholder": placeholder,
                "value": value,
                "readonly": readonly,
            }
        )

    # Textareas
    for textarea_el in page.query_selector_all("textarea"):
        _id = textarea_el.get_attribute("id") or ""
        _name = textarea_el.get_attribute("name") or ""
        if _id:
            selector = "#" + _id
        elif _name:
            selector = 'textarea[name="%s"]' % _name
        else:
            selector = "textarea"
        name = textarea_el.get_attribute("name") or ""
        placeholder = textarea_el.get_attribute("placeholder") or ""
        value = textarea_el.get_attribute("value") or ""
        disabled = textarea_el.get_attribute("disabled")

        if disabled:
            continue

        fields.append(
            {
                "selector": selector,
                "type": "textarea",
                "name": name,
                "placeholder": placeholder,
                "value": value,
                "readonly": None,
            }
        )

    # Selects/requires
    for select_el in page.query_selector_all("select"):
        _id = select_el.get_attribute("id") or ""
        _name = select_el.get_attribute("name") or ""
        if _id:
            selector = "#" + _id
        elif _name:
            selector = 'select[name="%s"]' % _name
        else:
            selector = "select"
        name = select_el.get_attribute("name") or ""
        options: list[str] = []
        for opt in select_el.query_selector_all("option"):
            attr_value = opt.get_attribute("value")
            if attr_value is None:
                attr_value = ""
            if not attr_value.strip():
                continue
            opt_label = (opt.text_content() or attr_value or "").strip()
            if not opt_label:
                continue
            options.append(opt_label)
        disabled = select_el.get_attribute("disabled")

        if disabled:
            continue

        fields.append(
            {
                "selector": selector,
                "type": "select",
                "name": name,
                "options": options,
            }
        )

    return fields


def _generate_responses(fields: list[dict], context: dict | None = None) -> dict:
    """Generate a value for each field based on available context.

    In a real deployment this would call an LLM. For the test we use static
    data derived from the field name/placeholder.
    """
    responses: dict[str, str] = {}

    for f in fields:
        selector = f["selector"]
        field_type = f["type"]

        # Use existing value if already filled
        if f.get("value") and f["value"].strip():
            responses[selector] = f["value"]
            continue

        # Simple heuristic: build a reasonable default from placeholder or name
        placeholder = (f.get("placeholder") or "").lower()
        name = (f.get("name") or "").lower()

        if field_type in ("input[text]", "input[email]", "input[url]", "input[tel]", "textarea"):
            if "nombre" in placeholder or "nombre" in name:
                responses[selector] = "Juan Pérez"
            elif "email" in placeholder or "email" in name:
                responses[selector] = "juan.perez@example.com"
            elif "portfolio" in placeholder or "portfolio" in name:
                responses[selector] = "https://example.com"
            elif "linkedin" in placeholder or "linkedin" in name:
                responses[selector] = "https://linkedin.com/in/juan-perez"
            elif "cv" in placeholder or "cv" in name:
                responses[selector] = "cv.pdf"
            elif "cover" in placeholder or "cover" in name:
                responses[selector] = "cover-letter.pdf"
            elif "url" in placeholder or "url" in name:
                responses[selector] = "https://example.com"
            else:
                responses[selector] = "Respuesta automática"

        elif field_type == "select":
            # Pick the second option (usually "Other" or a middle option)
            if f.get("options") and len(f["options"]) > 1:
                responses[selector] = f["options"][1]
            else:
                responses[selector] = f["options"][0] if f.get("options") else ""

        else:
            # number, date, etc. – leave empty or set a default
            responses[selector] = ""

    return responses


def _fill_field(field: dict, response: str, page: Page) -> None:
    """Fill a single field by its selector with the given response text."""
    selector = field["selector"]
    field_type = field["type"]

    if not response or not response.strip():
        # Skip empty responses – leave the field blank (visible intent)
        return

    if "select" in field_type:
        # Click the select to open, then select by visible text
        page.click(selector)
        page.wait_for_timeout(100)  # small delay for dropdown to open
        # Select the matching option
        if response.strip():
            page.select_option(selector, label=response.strip())
        return

    # For input/textarea: fill the value
    page.fill(selector, response)


# ---------------------------------------------------------------------------
# Main autofill function
# ---------------------------------------------------------------------------

def _validate_url_scheme(url: str) -> None:
    """Reject non-HTTP schemes before navigation."""
    prohibited = ("file:", "javascript:", "data:")
    for scheme in prohibited:
        if url.startswith(scheme):
            raise ValueError("URL scheme %s is not allowed; use http:// or https://" % scheme)


def autofill_form(url: str, model_callable=None, output_dir: Path | None = None) -> dict:
    """Run the full auto-fill flow for a given form URL.

    Returns a dict with:
      - "url": the form URL
      - "fields_found": count of interactive fields
      - "fields_filled": count of fields actually filled
      - "screenshot": path to the PNG captured
      - "summary": human-readable summary of what was filled
      - "status": "ok" | "error"

    Never presses submit. The form is left ready for manual review/submit.
    """
    _validate_url_scheme(url)
    assert not url.startswith("about:"), "URL must be a real form URL"

    if not _PLAYWRIGHT_AVAILABLE:
        return {
            "url": url,
            "fields_found": 0,
            "fields_filled": 0,
            "screenshot": "",
            "summary": "Error during auto-fill: playwright not installed",
            "status": "error",
            "filled_details": [],
        }

    with sync_playwright() as p:
        browser: Browser = p.chromium.launch(headless=True)
        page: Page = browser.new_page()

        try:
            page.goto(url, wait_until="domcontentloaded")

            # 1. Extract all interactive fields
            fields = _extract_fields(page)
            fields_filled = 0
            filled_details: list[dict] = []

            # 2. Generate responses
            responses = _generate_responses(fields, context={})

            # 3. Fill each field (stop before submit)
            for field in fields:
                selector = field["selector"]
                field_type = field["type"]

                # Skip if this is a submit button or we shouldn't fill it
                if field_type == "input[type=submit]" or field_type == "button[type=submit]":
                    # Do NOT fill or click submit – this is the stop point
                    break

                response = responses.get(selector, "")
                _fill_field(field, response, page)

                if response and response.strip():
                    fields_filled += 1
                    filled_details.append(
                        {
                            "selector": selector,
                            "type": field_type,
                            "response": response.strip()[:80],  # truncate for summary
                        }
                    )

            # 4. Capture screenshot
            screenshot_path: str = ""
            if output_dir:
                output_dir.mkdir(parents=True, exist_ok=True)
                screenshot_path = str(
                    output_dir / f"autofill_{url.split('/')[-1] or 'form'}.png"
                )
                page.screenshot(path=screenshot_path, full_page=True)

            # 5. Build summary
            summary_parts = [
                f"URL: {url}",
                f"Fields found: {len(fields)}",
                f"Fields filled: {fields_filled}",
            ]
            if filled_details:
                summary_parts.append(
                    "Filled fields: " + "; ".join(
                        f"{d['type']} → {d['response']}" for d in filled_details
                    )
                )
            else:
                summary_parts.append("No fields were filled (all responses were empty or skipped).")

            summary_parts.append(
                "NOTE: Form is left intact – no submit was pressed. "
                "Manual review and submit required."
            )

            result: dict = {
                "url": url,
                "fields_found": len(fields),
                "fields_filled": fields_filled,
                "screenshot": screenshot_path,
                "summary": "\n".join(summary_parts),
                "status": "ok",
                "filled_details": filled_details,
            }

            return result

        except Exception as exc:
            # On error, still return what we can – form should be intact
            return {
                "url": url,
                "fields_found": 0,
                "fields_filled": 0,
                "screenshot": "",
                "summary": f"Error during auto-fill: {exc}",
                "status": "error",
                "filled_details": [],
            }
        finally:
            browser.close()


# ---------------------------------------------------------------------------
# CLI entry point (optional – useful for manual testing)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(
            "Usage: python tools/playwright_autofill.py <form-url> [output-dir]\n"
            "  - Form URL must be a local HTTP server serving an HTML form"
        )
        sys.exit(1)

    url = sys.argv[1]
    output_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else None

    result = autofill_form(url, output_dir=output_dir)
    print(result["summary"])
    if result["screenshot"]:
        print(f"Screenshot saved to: {result['screenshot']}")