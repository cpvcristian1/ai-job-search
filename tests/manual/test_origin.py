#!/usr/bin/env python3
"""Test Origin validation on dashboard server.

Manual script, not part of the test suite: it starts a real server on a
fixed port. Run it with `python tests/manual/test_origin.py`.
"""
import urllib.request
import urllib.error
import threading
import time
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / ".opencode" / "dashboard"))
from server import Handler, ThreadingHTTPServer

port = 18923
server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
t = threading.Thread(target=server.serve_forever, daemon=True)
t.start()
time.sleep(0.5)

# Test 1: Origin http://evil.example
try:
    req = urllib.request.Request(
        f'http://127.0.0.1:{port}/api/settings',
        method='POST',
        data=b'{"model":"test"}',
        headers={'Origin': 'http://evil.example', 'Content-Type': 'application/json'}
    )
    resp = urllib.request.urlopen(req)
    code1 = resp.status
except urllib.error.HTTPError as e:
    code1 = e.code
except Exception as e:
    code1 = f'ERROR: {e}'

# Test 2: Origin http://127.0.0.1:<port>
try:
    req2 = urllib.request.Request(
        f'http://127.0.0.1:{port}/api/settings',
        method='POST',
        data=b'{"model":"test"}',
        headers={'Origin': f'http://127.0.0.1:{port}', 'Content-Type': 'application/json'}
    )
    resp2 = urllib.request.urlopen(req2)
    code2 = resp2.status
except urllib.error.HTTPError as e:
    code2 = e.code
except Exception as e:
    code2 = f'ERROR: {e}'

server.shutdown()

print(f'Origin http://evil.example -> status: {code1}')
print(f'Origin http://127.0.0.1:{port} -> status: {code2}')