# BizIT 3.6 — Animated identity

- Original vector logo from the supplied HTML. Original red #E73446; dark/light wordmark; separate mascot inside the B. Brand mark on entrance, role choice, recovery, sidebar, launcher and favicon. The static launcher/sidebar logo is deliberately not animated.
- 15 supplied SVG states in each theme, plus a sleep state (16 total). Embedded CSS is extracted and scoped to the mascot, and SVG paint-server IDs are unique. No new scripts from the uploaded HTML are run. The two original design files are preserved under `docs/brand/` (not public assets).
- At entrance the mascot starts asleep, wakes on pointer movement/focus, follows the pointer, and falls asleep after inactivity. Successful role selection (or login with a selected role) stages the character while the cabinet loads and moves it to the real mascot dock using Web Animations. No automatic role change or auth bypass. A welcome mascot is used when there are no chats. Reduced motion skips the flight. Resizing, navigating or timeouts clean up the overlay. Mobile retains a compact character next to the composer.
- Chat activity: thinking while generating an answer, listening when recording, speaking while playing audio (audio-dependent mouth movement when available), voice transcription, file reading, photo processing, completion, error, clarification on empty speech and concern when no match is returned. Idle/interest/joy are interactive states; other source expressions are available in the shared library without inventing user emotions.
- No changes to matching weights, backend business logic, or network policy. Version metadata is bumped to 3.6.0; LAN access remains the same as v3.5.

## Checks

`npm test` — 8 passed. `pytest -q tests --ignore=tests/test_telegram.py --ignore=tests/test_timeweb.py --ignore=tests/test_tts.py` — 133 passed.

`python -m scripts.check_brand_browser` — 3 Chromium scenarios (customer desktop, provider mobile viewport, reduced motion). Real frontend modules and CSS are loaded into an in-memory browser page; API calls are bridged to a real FastAPI TestClient using a temporary SQLite database. This avoids prohibited browser network navigation in the testing environment. This is not a full HTTP/CSP end-to-end browser test or a test of physical devices. Screenshots are actual browser renders from this harness, not design mockups. Real Polza AI, physical microphone, Safari, deployed HTTP/CSP, Telegram, Timeweb and TTS were not re-tested in this iteration. The browser test requires playwright and Chromium; set CHROMIUM_EXECUTABLE for a system binary.

For normal use: `bash BizIT.command`. Migrate your existing `.env` and database by backup, as described in START_HERE.md. No user DB or secret is included in this archive.
