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
        from playwright.sync_api import Browser, Page, sync_playwright
        _PLAYWRIGHT_AVAILABLE = True
except Exception:
    _PLAYWRIGHT_AVAILABLE = False

try:
    from tools.form_inspector import classify_question as _classify_question
except ImportError:
    try:
        from form_inspector import classify_question as _classify_question
    except ImportError:
        _classify_question = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# A bare <input> is a text field per the HTML spec; these are the types that
# carry user-typed text and therefore get a generated response.
_TEXT_LIKE_INPUT_TYPES = {
    "text", "email", "number", "search", "password", "tel", "url",
    "date", "month", "week", "time",
}


def _escape_attr_value(value: str) -> str:
    """Escape a string for use inside a CSS attribute-selector value.

    Literal newlines are legal in an HTML id/name but invalid inside a CSS
    string, so they are escaped too.
    """
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
    )


def _attr_selector(tag: str, attr: str, value: str) -> str:
    """Attribute selector that no id/name can break (dots, colons, quotes...)."""
    return '%s[%s="%s"]' % (tag, attr, _escape_attr_value(value))


def _count_with_attr(tag: str, attr: str, value: str, all_of_tag: list) -> int:
    """How many <tag> elements carry attr="value", across the COMPLETE list.

    Must include non-extracted elements (input[type=hidden], disabled...):
    a selector that matches two of them makes Playwright raise a strict-mode
    violation, which aborts the whole autofill run.
    """
    return sum(1 for el in all_of_tag if (el.get_attribute(attr) or "") == value)


def _selector_for(tag: str, el, index: int, all_of_tag: list) -> str:
    """Report selector for `el`, the `index`-th <tag> in the page.

    Prefers id, then name, but only when that attribute value is unique across
    EVERY <tag> on the page. Otherwise falls back to DOM position. Used only
    for the report and the responses-dict keys; filling goes through the
    ElementHandle, so a duplicated id/name can never abort the run.
    """
    _id = el.get_attribute("id") or ""
    if _id and _count_with_attr(tag, "id", _id, all_of_tag) == 1:
        return _attr_selector(tag, "id", _id)
    _name = el.get_attribute("name") or ""
    if _name and _count_with_attr(tag, "name", _name, all_of_tag) == 1:
        return _attr_selector(tag, "name", _name)
    return "%s >> nth=%d" % (tag, index)


def _extract_fields(page: Page) -> list[dict]:
    """Return every interactive field on the page with its selector and type.

    Each field also carries its ElementHandle: filling uses the handle, never
    the text selector, so duplicate ids/names and a DOM that mutates between
    extraction and fill cannot make us touch the wrong element (or raise a
    strict-mode violation). Playwright handles exist for input, textarea and
    select, so no type needs the selector path.
    """
    fields: list[dict] = []

    # One full query per tag: uniqueness must count every element of that tag,
    # including the ones filtered out below (hidden/disabled/readonly).
    inputs = page.query_selector_all("input")
    for index, input_el in enumerate(inputs):
        field_type = (input_el.get_attribute("type") or "text").strip().lower()
        if field_type not in _TEXT_LIKE_INPUT_TYPES:
            continue
        if input_el.get_attribute("disabled") is not None:
            continue
        # A valueless boolean attr (readonly, disabled) returns "" from
        # get_attribute, so test for presence, not truthiness.
        if input_el.get_attribute("readonly") is not None:
            # fill() on a readonly input times out and aborts the whole run.
            continue

        selector = _selector_for("input", input_el, index, inputs)
        fields.append(
            {
                "selector": selector,
                "handle": input_el,
                "type": f"input[{field_type}]",
                "name": input_el.get_attribute("name") or "",
                "placeholder": input_el.get_attribute("placeholder") or "",
                "value": input_el.get_attribute("value") or "",
            }
        )

    # Textareas
    textareas = page.query_selector_all("textarea")
    for index, textarea_el in enumerate(textareas):
        if textarea_el.get_attribute("disabled") is not None:
            continue
        if textarea_el.get_attribute("readonly") is not None:
            continue

        selector = _selector_for("textarea", textarea_el, index, textareas)
        fields.append(
            {
                "selector": selector,
                "handle": textarea_el,
                "type": "textarea",
                "name": textarea_el.get_attribute("name") or "",
                "placeholder": textarea_el.get_attribute("placeholder") or "",
                "value": textarea_el.get_attribute("value") or "",
            }
        )

    # Selects/requires
    selects = page.query_selector_all("select")
    for index, select_el in enumerate(selects):
        if select_el.get_attribute("disabled") is not None:
            continue

        selector = _selector_for("select", select_el, index, selects)
        options: list[str] = []
        option_value_by_label: dict[str, str | None] = {}
        for opt in select_el.query_selector_all("option"):
            opt_label = (opt.text_content() or "").strip()
            if not opt_label:
                # No visible text: select_option(label=...) can never match it.
                continue
            attr_value = opt.get_attribute("value")
            if attr_value is not None and not attr_value.strip():
                # The placeholder option ("-- Select --"), never a real answer.
                continue
            # The DOM collapses internal whitespace runs in a label; the value
            # attribute does not, so prefer it whenever the option has one.
            options.append(opt_label)
            # setdefault, not assignment: with a duplicated label the FIRST
            # <option> wins, which is what select_option(label=...) selects in
            # the browser. Last-wins would pick a different option than the one
            # the fallback selects.
            option_value_by_label.setdefault(opt_label, attr_value)

        fields.append(
            {
                "selector": selector,
                "handle": select_el,
                "type": "select",
                "name": select_el.get_attribute("name") or "",
                "options": options,
                "option_value_by_label": option_value_by_label,
            }
        )

    return fields


def _human_questions_for(fields: list[dict]) -> list[dict]:
    """Identify extracted fields that require human review/input."""
    if _classify_question is None:
        return []
    pending = []
    for f in fields:
        label = f.get("placeholder") or f.get("name") or f.get("selector") or ""
        cls = _classify_question(label, f.get("options"))
        if cls["owner"] == "person":
            pending.append({
                "selector": f.get("selector"),
                "label": label,
                "category": cls["category"],
                "type": f.get("type"),
            })
    return pending


def _is_sensitive_or_noise_field(field: dict) -> bool:
    """Never auto-fill passwords, CAPTCHAs, or newsletter/marketing opt-ins."""
    ftype = str(field.get("type") or "").lower()
    if ftype == "input[password]":
        return True
    blob = " ".join(
        str(field.get(k) or "").lower()
        for k in ("name", "placeholder", "selector")
    )
    return any(
        tok in blob
        for tok in (
            "password", "passwd", "passcode", "captcha", "recaptcha",
            "hcaptcha", "turnstile", "newsletter", "marketing", "promotional",
            "subscribe", "boletin", "boletín",
        )
    )


def _generate_responses(fields: list[dict], context: dict | None = None) -> dict:
    """Generate a value for each field based on available context.

    In a real deployment this would call an LLM. For the test we use static
    data derived from the field name/placeholder.
    """
    from autofill_profile_exporter import split_spanish_name

    responses: dict[str, str] = {}
    ctx = context if isinstance(context, dict) else {}
    full_name = str(ctx.get("name") or "Juan Pérez").strip()
    first_name, first_surname, second_surname = split_spanish_name(full_name)

    for f in fields:
        selector = f["selector"]
        field_type = f["type"]

        if _is_sensitive_or_noise_field(f):
            responses[selector] = ""
            continue

        # Never auto-fill consent/GDPR or diversity/EEO fields without human review
        if _classify_question is not None:
            cls = _classify_question(f.get("placeholder") or f.get("name") or "", f.get("options"))
            if cls["category"] in ("consent", "diversity_eeo"):
                responses[selector] = ""
                continue
            if cls["category"] in ("work_auth", "salary_expectation", "open_opinion") and field_type != "select":
                responses[selector] = ""
                continue

        # Use existing value if already filled
        if f.get("value") and f["value"].strip():
            responses[selector] = f["value"]
            continue

        # Simple heuristic: build a reasonable default from placeholder or name
        placeholder = (f.get("placeholder") or "").lower()
        name = (f.get("name") or "").lower()
        hint = f"{placeholder} {name}"

        if field_type in ("input[text]", "input[email]", "input[url]", "input[tel]",
                          "input[search]", "textarea"):
            if any(k in hint for k in ("segundo apellido", "second_surname", "second surname", "apellido2", "surname2")):
                responses[selector] = second_surname
            elif any(k in hint for k in ("primer apellido", "first_surname", "first surname", "apellido1", "surname1")):
                responses[selector] = first_surname
            elif any(k in hint for k in ("apellidos", "last_name", "lastname", "last name", "surname")):
                responses[selector] = " ".join(p for p in (first_surname, second_surname) if p)
            elif any(k in hint for k in ("first_name", "firstname", "first name", "given_name")):
                responses[selector] = first_name
            elif "nombre" in placeholder or "nombre" in name:
                responses[selector] = full_name
            elif "email" in placeholder or "email" in name:
                responses[selector] = str(ctx.get("email") or "juan.perez@example.com")
            elif "portfolio" in placeholder or "portfolio" in name:
                responses[selector] = str(ctx.get("portfolio") or "https://example.com")
            elif "linkedin" in placeholder or "linkedin" in name:
                responses[selector] = str(ctx.get("linkedin") or "https://linkedin.com/in/juan-perez")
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
            # number and friends stay blank on purpose: pre-existing behaviour.
            # ponytail: add real numeric/date synthesis when a form needs it.
            responses[selector] = ""

    return responses


# ElementHandle predicates are used when the installed Playwright has them;
# the attribute check is the fallback because it exists in every version.
# Playwright 1.63 ships is_disabled() but has no is_readonly().
_GUARD_PREDICATES = (("disabled", "is_disabled"), ("readonly", "is_readonly"))


def _unfillable_reason(handle) -> tuple[str, str]:
    """Return ("disabled"|"readonly"|"", how) when the handle cannot be filled.

    Re-checked at fill time, not only at extraction: a field that was enabled
    when the page was scanned can turn disabled/readonly before we reach it,
    and fill() would then burn ~30s of actionability waiting before raising.
    """
    if handle is None:
        return "", ""
    for attr, predicate in _GUARD_PREDICATES:
        method = getattr(handle, predicate, None)
        if callable(method):
            if method():
                return attr, f"{predicate}()"
        elif handle.get_attribute(attr) is not None:
            return attr, f'get_attribute("{attr}")'
    return "", ""


def _fill_field(field: dict, response: str) -> None:
    """Fill a single field with the given response text.

    Always through the ElementHandle captured at extraction time: immune to
    duplicate ids/names and to the DOM mutating between extraction and fill.
    A handle detached from the DOM raises from fill(); callers isolate that.
    """
    field_type = field["type"]
    handle = field["handle"]
    text = response.strip()

    if not text:
        # Skip empty responses – leave the field blank (visible intent)
        return

    if "select" in field_type:
        # The value attribute survives whitespace; the label does not.
        value = (field.get("option_value_by_label") or {}).get(text)
        if value:
            handle.select_option(value=value)
        else:
            handle.select_option(label=text)
        return

    # For input/textarea: fill the value
    handle.fill(response)


def _fill_fields(fields: list[dict], responses: dict) -> dict:
    """Fill every field, isolating each failure. Never raises.

    One detached or newly readonly element must leave the remaining fields
    filled instead of aborting the whole run and reporting zero.
    """
    filled_details: list[dict] = []
    failed_details: list[dict] = []
    skipped_details: list[dict] = []

    for field in fields:
        selector = field["selector"]
        field_type = field["type"]
        response = responses.get(selector, "")

        reason, how = _unfillable_reason(field.get("handle"))
        if reason:
            skipped_details.append(
                {"selector": selector, "type": field_type, "reason": f"{reason} via {how}"}
            )
            continue

        try:
            _fill_field(field, response)
        except Exception as exc:
            failed_details.append(
                {"selector": selector, "type": field_type, "error": str(exc)}
            )
            continue

        if response and response.strip():
            filled_details.append(
                {
                    "selector": selector,
                    "type": field_type,
                    "response": response.strip()[:80],  # truncate for summary
                }
            )

    return {
        "filled_details": filled_details,
        "failed_details": failed_details,
        "skipped_details": skipped_details,
    }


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
      - "filled_details": list[dict] with "selector", "type", "response"
      - "failed_details": list[dict] with "selector", "type", "error"
      - "skipped_details": list[dict] with "selector", "type", "reason";
        a field that turns disabled/readonly between extraction and fill
        lands here with e.g. "disabled via is_disabled()" as reason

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
            "failed_details": [],
            "skipped_details": [],
        }

    with sync_playwright() as p:
        browser: Browser = p.chromium.launch(headless=True)
        page: Page = browser.new_page()

        try:
            page.goto(url, wait_until="domcontentloaded")

            # 1. Extract all interactive fields
            fields = _extract_fields(page)
            pending_human = _human_questions_for(fields)

            # 2. Generate responses
            if model_callable:
                responses = model_callable(fields)
            else:
                try:
                    from tools.llm_gateway import LLMGateway, gateway_is_alive
                    gw = LLMGateway()
                    if gateway_is_alive(gw):
                        responses = gw.generate_form_answers(fields)
                    else:
                        responses = _generate_responses(fields, context={})
                except Exception:
                    responses = _generate_responses(fields, context={})

            # Always block silent auto-filling of consent/diversity fields
            for pq in pending_human:
                if pq["category"] in ("consent", "diversity_eeo"):
                    responses[pq["selector"]] = ""

            # 3. Fill each extracted field. Nothing here can press submit:
            # buttons never enter _extract_fields (only text-ish inputs,
            # textareas and selects do), so that list is the real stop point.
            # A single bad element must not abort the run: _fill_fields
            # isolates per-field failures and never raises.
            report = _fill_fields(fields, responses)
            filled_details = report["filled_details"]
            fields_filled = len(filled_details)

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

            if report["skipped_details"]:
                summary_parts.append(
                    "Skipped (disabled/readonly at fill time): " + "; ".join(
                        f"{d['selector']} ({d['reason']})" for d in report["skipped_details"]
                    )
                )
            if report["failed_details"]:
                summary_parts.append(
                    "Failed to fill (run continued): " + "; ".join(
                        f"{d['selector']} → {d['error']}" for d in report["failed_details"]
                    )
                )
            if pending_human:
                summary_parts.append(
                    "Pending human review: " + "; ".join(
                        f"{q['label']} [{q['category']}]" for q in pending_human
                    )
                )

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
                "failed_details": report["failed_details"],
                "skipped_details": report["skipped_details"],
                "pending_human_questions": pending_human,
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
                "failed_details": [],
                "skipped_details": [],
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