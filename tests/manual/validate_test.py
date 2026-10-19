#!/usr/bin/env python3
"""Test the 5 new validation functions."""

import sys
sys.path.insert(0, r'tools')

from scheduled_scrape import sanitize_query, MAX_QUERY_LEN
from playwright_autofill import _validate_url_scheme
from ats_scan import _validate_greenhouse_token
from robots_check import _reject_reserved_host
from telegram_notify import _validate_api_base

results = []

# 1. sanitize_query - control chars become spaces
q1 = sanitize_query("hello\nworld")
r1 = "PASS" if "\n" not in q1 and " " in q1 else "FAIL"
results.append(f"1. sanitize_query(control chars): {r1} (got: {q1!r})")

# 2. sanitize_query - length cap
q2 = sanitize_query("A" * 300)
r2 = "PASS" if len(q2) <= 200 else "FAIL"
results.append(f"2. sanitize_query(max len): {r2} (len={len(q2)})")

# 3. _validate_url_scheme - allowed
try:
    _validate_url_scheme("http://example.com")
    r3 = "PASS"
except:
    r3 = "FAIL"
results.append(f"3. _validate_url_scheme(http): {r3}")

# 4. _validate_url_scheme - rejected
try:
    _validate_url_scheme("javascript:alert(1)")
    r4 = "FAIL"
except ValueError:
    r4 = "PASS"
results.append(f"4. _validate_url_scheme(javascript): {r4}")

# 5. _validate_greenhouse_token - valid
try:
    _validate_greenhouse_token("abc123-def")
    r5 = "PASS"
except:
    r5 = "FAIL"
results.append(f"5. _validate_greenhouse_token(valid): {r5}")

# 6. _validate_greenhouse_token - invalid chars
try:
    _validate_greenhouse_token("token med spaces")
    r6 = "FAIL"
except ValueError:
    r6 = "PASS"
results.append(f"6. _validate_greenhouse_token(invalid): {r6}")

# 7. _validate_api-base - valid exact
try:
    _validate_api_base("https://api.telegram.org")
    r7 = "PASS"
except:
    r7 = "FAIL"
results.append(f"7. _validate_api_base(exact): {r7}")

# 8. _validate_api_base - invalid
try:
    _validate_api_base("http://api.telegram.org")
    r8 = "FAIL"
except ValueError:
    r8 = "PASS"
results.append(f"8. _validate_api_base(wrong scheme): {r8}")

# 9. _reject_reserved_host - loopback
try:
    _reject_reserved_host("http://127.0.0.1/test")
    r9 = "FAIL"
except ValueError:
    r9 = "PASS"
results.append(f"9. _reject_reserved_host(loopback): {r9}")

# 10. _reject_reserved_host - RFC1918
try:
    _reject_reserved_host("http://10.0.0.1/test")
    r10 = "FAIL"
except ValueError:
    r10 = "PASS"
results.append(f"10. _reject_reserved_host(RFC1918): {r10}")

for r in results:
    print(r)