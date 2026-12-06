# SmartOffice (Group7Sem3): standing rules for Claude Code

A FastAPI + PostgreSQL backend, a React/Vite dashboard, a vendored WiFi2BLE desk simulator and a Raspberry Pi Pico W (PicoBricks) firmware, run with Docker Compose. `README.md` explains how to run it; `docs/ARCHITECTURE.md` how it fits together.

## Current task

The refactor on branch `refactor` is in its final phase. `docs/refactor/BRIEF.md` has the phases, `docs/refactor/PLAN.md` the approved decisions, `docs/refactor/CHANGES.md` what changed. The behaviour that must survive is in `docs/refactor/CurrentFunctionality.txt` (written before the refactor).

## Always

- Work on the `refactor` branch. Never commit to `main`.
- Keep the JSON API stable unless `docs/refactor/PLAN.md` (approved by the user) says otherwise. Change the frontend and tests in the same commit as any API change.
- Small commits. Every commit leaves the test suite green.
- Do not delete a test until its behaviour is covered by a replacement you have run.
- Cross-platform only: no Windows-only scripts, shells or paths in anything you add. Use `docker compose` and `python` with `pathlib`.
- Tests: plain-language names, Given/When/Then, one behaviour each, driven through the HTTP API, fake clock instead of sleeping, real PostgreSQL.

## Never

- Never print, commit or copy `.env`: it is the one file with secrets (database password, `APP_SECRET`, `PICO_TOKEN`, demo passwords). `.env.example` is the committed template of development defaults. Never commit `.local/` or `.vs/`.
- Never run `docker compose down --volumes` on the default project. Test runs use `-p smartoffice-test`; any other check uses its own `-p` project.
- Never edit `simulator/vendor/`.
- Never change the firmware's behaviour or the USB serial frame format.
- Never weaken: Argon2id, signed sessions, CSRF/Origin checks, manager-only endpoints, warning-before-move, the 10 s cancellable countdown, one active command per desk, request-ID idempotency, error flags blocking movement, the `uncertain` state, the refusal of committed secrets with `ENV=production`.

## Reporting

State exactly which commands you ran and what they printed. Say what you could not verify (the physical Pico and browser flows are not testable here). Do not describe untested things as working.

## Commands

- Run the app (mock Pico, no setup needed): `docker compose --profile mock up --build`
- Run all tests: `docker compose -p smartoffice-test --profile test run --rm --build tests` and `docker compose -p smartoffice-test --profile test run --rm --build frontend-tests`
- Smoke test against a running mock-mode stack (opt-in): `docker compose --profile test run --rm --no-deps tests python -m pytest -m stack /tests/stack`
- Physical Pico: set `PICO_MODE=physical` in `.env`, `docker compose up -d --build`, then `python tools/usb_bridge.py` (needs `pip install -r tools/requirements.txt`)
- Firmware: `python embedded/build.py`
