# SmartOffice (Group7Sem3): standing rules for Claude Code

A FastAPI + PostgreSQL backend, a React/Vite dashboard, a vendored WiFi2BLE desk simulator and a Raspberry Pi Pico W (PicoBricks) firmware, run with Docker Compose.

## Current task

A refactor is in progress on branch `refactor`. Read `docs/refactor/BRIEF.md` first and follow its phases. The behaviour that must survive is in `docs/refactor/CurrentFunctionality.txt`.

## Always

- Work on the `refactor` branch. Never commit to `main`.
- Keep the JSON API stable unless `docs/refactor/PLAN.md` (approved by the user) says otherwise. Change the frontend and tests in the same commit as any API change.
- Small commits. Every commit leaves the test suite green.
- Do not delete a test until its behaviour is covered by a replacement you have run.
- No PowerShell, `.ps1` or Windows-only paths in anything you add. Use `docker compose` and `python` with `pathlib`.
- Tests: plain-language names, Given/When/Then, one behaviour each, driven through the HTTP API, fake clock instead of sleeping, real PostgreSQL.

## Never

- Never print, commit or copy `.env`, `.local/api_keys.json`, `.local/physical.json`. Never commit `.local/` or `.vs/`.
- Never run `docker compose down --volumes` on the default project. Test runs use `-p smartoffice-test`.
- Never edit `simulator/vendor/`.
- Never change the firmware's behaviour or the USB serial frame format.
- Never weaken: Argon2id, signed sessions, CSRF/Origin checks, manager-only endpoints, warning-before-move, the 10 s cancellable countdown, one active command per desk, request-ID idempotency, error flags blocking movement, the `uncertain` state.

## Reporting

State exactly which commands you ran and what they printed. Say what you could not verify (the physical Pico and browser flows are not testable here). Do not describe untested things as working.

## Commands (target state; some arrive during the refactor)

- Run the app (mock Pico): `docker compose --profile mock up --build`
- Run all tests: `docker compose -p smartoffice-test --profile test run --rm --build tests`
- Physical Pico: `docker compose up -d --build`, then `python tools/usb_bridge.py`
