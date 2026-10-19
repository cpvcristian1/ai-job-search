# Android + iOS Capacitor App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Package the existing dashboard as an Android/iOS Capacitor app that securely reaches the user's local AI Job Search server through Tailscale HTTPS.

**Architecture:** Keep the Python server on loopback and expose it to the private tailnet with Tailscale Serve. Bundle only the dashboard UI into Capacitor; configure a HTTPS server URL in the app and add exact-origin CORS support to the backend. Generate native project scaffolding and store-preparation docs, without submitting binaries to either store.

**Tech Stack:** Python 3.10+ stdlib, JavaScript, Node.js 22+, npm, Capacitor 8, Android Studio/SDK, Xcode 26+ on macOS for iOS build/signing.

**Spec:** `docs/superpowers/specs/2026-10-07-native-app-capacitor-design.md`

## Global Constraints

- Server default bind stays `127.0.0.1`; Tailscale Serve proxies that loopback service and publishes HTTPS only within the tailnet.
- Mobile app API URLs must use HTTPS; only loopback HTTP is permitted for development.
- Capacitor origins are pinned in config to Android `https://localhost` and iOS `capacitor://localhost`; CORS allowlist is exact for these origins plus explicit localhost development origins, never `Access-Control-Allow-Origin: *`.
- Capacitor `webDir` is `mobile/www` and contains only the UI files needed by the app — never `server.py`, dashboard job logs, settings, or profile data.
- Capacitor core, CLI, Android, and iOS packages use the same major version (8).
- No service worker or PWA manifest is required for Capacitor's bundled native web assets.
- App Store/Google Play submission is out of scope; the plan prepares build artifacts and review documentation only.
- iOS build/signing requires macOS + Xcode; this Windows environment cannot verify an iOS binary.

## Review Focus

- A malicious or unrelated `Origin` must receive no CORS permission; permitted mobile origins must pass preflight for the app's JSON POSTs (Task 1 tests).
- A remote plain-HTTP address must be rejected by mobile server configuration; HTTPS Tailscale URLs and loopback-only dev URLs behave as documented (Task 2 tests).
- A fresh install with no saved server URL must show connection setup rather than silently issue jobs against the app's local origin (Task 2 `shouldPromptForServer` test).
- The staged Capacitor bundle must not include Python server code or per-user dashboard state/logs (Task 3 test).
- Store-preparation docs must not promise approval or falsely claim no data processing; disclose the user's configured AI provider and Tailscale dependency (Task 4 content checks).

---

### Task 1: Health endpoint, bind option, and exact-origin CORS

**Files:**
- Modify: `.opencode/dashboard/server.py` (`main`, `Handler` GET/OPTIONS/POST responses)
- Create: `tests/test_dashboard_mobile_api.py`

**Interfaces:**
- Consumes: existing `Handler`, `ThreadingHTTPServer`, CLI args `--port` and `--no-browser`.
- Produces: `GET /api/health` → `{"ok": true, "version": <nonempty string>}`; `parse_args(argv: list[str]) -> argparse.Namespace` with `bind`, `port`, `no_browser` (bind defaults to `127.0.0.1`); CORS response headers for the explicit Capacitor and localhost development origin allowlist; `OPTIONS` preflight for GET/POST and `Content-Type`.

- [ ] **Step 1: Write failing handler tests**

Test `test_health_returns_ok_and_version`, `test_cors_allows_capacitor_origins` (`https://localhost`, `capacitor://localhost`), `test_cors_denies_unlisted_origin`, and `test_options_preflight_allows_json_post`. Run an ephemeral `ThreadingHTTPServer` on `127.0.0.1:0`, send real HTTP requests, and assert status/body/headers. Assert default CLI bind remains `127.0.0.1` and a supplied `--bind` is honored by the parsed settings.

- [ ] **Step 2: Run tests and observe expected failures**

Run: `python -m pytest tests/test_dashboard_mobile_api.py -v`
Expected: FAIL because health route, CORS behavior, and `--bind` parsing are absent.

- [ ] **Step 3: Implement backend behavior**

Add an explicit CORS allowlist for `https://localhost` (Android, configured `androidScheme: "https"`), `capacitor://localhost` (iOS, configured `iosScheme: "capacitor"`), and local development origin. Reflect the request origin only if it is allowlisted; add `Vary: Origin`. Handle preflight with only the required methods/headers. Keep localhost as the bind default and add `--bind` parsing without changing other CLI behavior. Return a nonempty development/app version from `/api/health`.

- [ ] **Step 4: Run tests and verify green**

Run: `python -m pytest tests/test_dashboard_mobile_api.py -v`
Expected: PASS, including a denied-origin response without `Access-Control-Allow-Origin`.

- [ ] **Step 5: Commit**

```bash
git add .opencode/dashboard/server.py tests/test_dashboard_mobile_api.py
git commit -m "feat(dashboard): add mobile health and CORS support"
```

### Task 2: Mobile server URL setup and responsive dashboard UI

**Files:**
- Create: `.opencode/dashboard/mobile-config.js`
- Create: `tests/mobile-config.test.cjs`
- Modify: `.opencode/dashboard/index.html`

**Interfaces:**
- Consumes: Task 1 `GET /api/health` and CORS contract.
- Produces: `MobileConfig.normalizeServerUrl(value) -> string`, `MobileConfig.apiUrl(baseUrl, path) -> string`, `MobileConfig.shouldPromptForServer(isNative, baseUrl) -> boolean`; a connection card persists `serverUrl` in localStorage and verifies it through `/api/health`. Empty base URL preserves same-origin desktop behavior.

- [ ] **Step 1: Write failing Node tests**

Add tests asserting `https://laptop.tailnet.ts.net/` normalizes to `https://laptop.tailnet.ts.net`, remote `http://laptop:8931` is rejected, `http://127.0.0.1:8931` is allowed for local development, `apiUrl("", "/api/jobs")` stays relative, a configured HTTPS base produces `https://laptop.tailnet.ts.net/api/jobs`, and `shouldPromptForServer(true, "")` is true while `shouldPromptForServer(false, "")` is false.

- [ ] **Step 2: Run tests and observe expected failures**

Run: `node --test tests/mobile-config.test.cjs`
Expected: FAIL because the mobile URL helper does not exist.

- [ ] **Step 3: Implement helper and connection UI**

Create the browser/CommonJS-compatible helper and update `api()` to use it. Add a "Conexión con tu servidor" panel with URL field, save/connect action, health status, and clear/edit action. On native app startup with no URL, show the setup prompt and skip dashboard polling; on desktop, keep same-origin calls. Add viewport metadata and a mobile breakpoint stacking the dashboard columns and making navigation/control targets usable on a phone.

- [ ] **Step 4: Run Node tests and validate desktop regression**

Run: `node --test tests/mobile-config.test.cjs` and `python -m pytest tests/test_dashboard_mobile_api.py tests/test_dashboard_upload.py tests/test_dashboard_offers.py -q`.
Expected: PASS; desktop relative API paths remain unchanged.

- [ ] **Step 5: Commit**

```bash
git add .opencode/dashboard/mobile-config.js .opencode/dashboard/index.html tests/mobile-config.test.cjs
git commit -m "feat(dashboard): configure mobile server connection"
```

### Task 3: Capacitor bundle and native project scaffolding

**Files:**
- Create: `package.json`, `package-lock.json`, `capacitor.config.ts`, `tools/build_mobile_web.py`, `mobile/resources/icon.png`
- Generate and track: native platform source under `android/` and `ios/`; generate `mobile/www/` locally and ignore it
- Modify: `.gitignore` (ignore generated `mobile/www/`, retain source icon)
- Test: `tests/test_mobile_bundle.py`

**Interfaces:**
- Consumes: Task 2 dashboard connection UI and helper.
- Produces: `build_mobile_web(source_dir: str, web_dir: str) -> None`; `npm run mobile:build` stages only the required web assets; Capacitor config uses `appId: "com.example.aijobsearch"`, `appName: "AI Job Search"`, and `webDir: "mobile/www"`; native projects are generated through Capacitor CLI.

- [ ] **Step 1: Write failing staging tests**

Test that the staging script copies `index.html` and `mobile-config.js` into a temporary webDir, and that staged output contains no `server.py`, `jobs/`, `settings.json`, or log files. Test that the configured Capacitor webDir and appName match the interface above.

- [ ] **Step 2: Run tests and observe expected failures**

Run: `python -m pytest tests/test_mobile_bundle.py -v`
Expected: FAIL because the staging script and Capacitor configuration do not exist.

- [ ] **Step 3: Add Capacitor config and staged bundle builder**

Add root npm scripts and install Capacitor 8 packages with core/CLI/platform packages on the same major, plus `@capacitor/assets` as a dev dependency. The Python staging script copies only the dashboard HTML, helper JS, and icon assets. Extract the first mascot GIF frame to a committed PNG icon source and use `@capacitor/assets` to generate native icon/splash resources; do not use a placeholder. Set `appId` as a development identifier only; document that a publisher-owned bundle ID must replace it before store submission.

- [ ] **Step 4: Run staging test and sync Android**

Run: `python -m pytest tests/test_mobile_bundle.py -v`, then `npm run mobile:build`, `npx cap add android`, `npx cap sync android`.
Expected: tests pass, Android project syncs, and `mobile/www/` contains only frontend assets. If Android SDK/Studio is installed, also run an emulator/debug build; otherwise record the missing local build prerequisite for the user's machine.

- [ ] **Step 5: Generate iOS project where supported and record Mac requirement**

Run `npx cap add ios` and `npx cap sync ios` if the CLI can generate/sync the project on Windows. Do not claim an iOS build passed: verify/document that building, simulator/device testing, signing, and archiving require macOS + Xcode 26+. Provide exact commands for a Mac to sync/open the project.

- [ ] **Step 6: Commit**

```bash
git add package.json package-lock.json capacitor.config.ts tools/build_mobile_web.py mobile/resources/icon.png android ios .gitignore tests/test_mobile_bundle.py
git commit -m "feat(mobile): scaffold Capacitor Android and iOS apps"
```

### Task 4: Tailscale runbook, store readiness, and privacy draft

**Files:**
- Create: `MOBILE.md`, `docs/mobile/privacy-policy-draft.md`
- Test: `tests/test_mobile_docs.py`

**Interfaces:**
- Consumes: Tasks 1-3 CLI/config contracts.
- Produces: user-facing steps to run the server on loopback, configure Tailscale Serve HTTPS, verify `/api/health`, enter the MagicDNS URL in the app, build Android/iOS, and assess store submission requirements.

- [ ] **Step 1: Write failing documentation checks**

Test that `MOBILE.md` documents `tailscale serve --bg 8931`, the tailnet-only HTTPS URL, server default bind `127.0.0.1`, health check, Android build, and iOS/macOS/Xcode requirements. Test that the privacy draft mentions CV/profile data and the configured AI provider and does not assert unqualified "no data is processed/collected".

- [ ] **Step 2: Run tests and observe expected failures**

Run: `python -m pytest tests/test_mobile_docs.py -v`
Expected: FAIL because the docs do not exist.

- [ ] **Step 3: Write setup and release-readiness documentation**

Document Tailscale Serve reverse-proxying the loopback server to a tailnet HTTPS hostname; do not instruct binding to `0.0.0.0` or using Funnel/public exposure. Include iOS store review caveats with Apple's current App Review Guidelines §4.2 and §4.2.3(i): a simple wrapper may be rejected and the required separate Tailscale client may undermine standalone functionality. Apple's §2.1 also expects review access to working backend services; a private tailnet-only PC server will not be reachable by App Review unless a separate reviewer-accessible demo environment is provided. Describe these as risks, not guaranteed rejection. Keep actual store submissions, account purchases, signing secrets, final bundle ID, screenshots, and approved privacy text as user-owned gates.

- [ ] **Step 4: Run documentation tests**

Run: `python -m pytest tests/test_mobile_docs.py -v`
Expected: PASS and privacy copy contains accurate provider/data-flow disclosures.

- [ ] **Step 5: Commit**

```bash
git add MOBILE.md docs/mobile/privacy-policy-draft.md tests/test_mobile_docs.py
git commit -m "docs(mobile): add Tailscale and store readiness guides"
```

### Task 5: End-to-end acceptance and full regression

**Files:**
- Test: `tests/test_dashboard_mobile_api.py`, `tests/mobile-config.test.cjs`, `tests/test_mobile_bundle.py`, `tests/test_mobile_docs.py`

**Interfaces:**
- Consumes: Tasks 1-4.
- Produces: verified Android-ready app bundle, generated iOS project (if CLI permits), and explicit platform limitations.

- [ ] **Step 1: Run all focused mobile tests**

Run: `python -m pytest tests/test_dashboard_mobile_api.py tests/test_mobile_bundle.py tests/test_mobile_docs.py -q` and `node --test tests/mobile-config.test.cjs`.
Expected: PASS.

- [ ] **Step 2: Run repository Python suite**

Run: `python -m pytest tests/ -q --tb=short -p no:cacheprovider`
Expected: PASS.

- [ ] **Step 3: Manual Android/Tailscale test if prerequisites exist**

Start the dashboard with default loopback bind, configure `tailscale serve --bg 8931`, open the returned HTTPS MagicDNS URL's `/api/health` from a phone on the tailnet, install the Android debug build, configure the same URL, and verify `/scrape`, offers, and `/apply`. If no device/SDK/Tailscale is available, report exactly which step remains unverified.

- [ ] **Step 4: Record iOS limitation**

On this Windows environment, record that simulator/device build and signing remain to be done on macOS with Xcode; do not mark iOS as build-tested.
