# What the refactor changed

Branch `refactor`, December 2026. The behaviour in `CurrentFunctionality.txt` is kept. This file lists what was
removed or changed on purpose, each approved in `PLAN.md` or allowed by `BRIEF.md`. The state before the schema
change is tagged `pre-schema-change`.

## In numbers

| | Before | After |
|---|---|---|
| Tables | 19 | 11 |
| Columns | 175 | 113 |
| Migrations | 7 (`001`–`007`) | 1 (`001_initial`) |
| PowerShell scripts | 4 | 0 |
| Setup steps before `docker compose up` | 4 (`configure.py`, compose, seed, provision) | 0 |
| Tests (pytest/Vitest cases, as counted in `BASELINE.md`) | 86: 28 backend, 37 integration (needed the full stack), 13 frontend, 8 USB | 317: 294 API and unit (incl. the USB bridge), 23 frontend; none needs the full stack |

## Database

Dropped tables:

| Table | Replaced by |
|---|---|
| `desk_readings` | Four timestamps on `desks` (`last_activity_at`, `last_fault_at`, `last_gap_at`, `last_lost_at`); reading history is no longer kept |
| `events`, `reminders`, `console_receipts` | `notifications`: one row per warning or reminder, shared by the Pico and the dashboard |
| `pico_devices` | `PICO_MODE`, `PICO_DEVICE_ID`, `PICO_TOKEN` in the environment; connection leases in memory |
| `console_presence` | In memory (`services/presence.py`) |
| `active_operator` | `login_sessions.is_operator` |
| `warning_operations` | The `notifications` row of a run's leg |
| `run_desks` | `desk_commands` rows of the run; a desk skipped before any command existed is a row with no session |

Dropped columns, among others: `desks.manufacturer`, `desks.zone`, `desks.source_epoch`, `desks.last_sample_at`,
`desks.last_discovered_at`; `command_history.reviewer_id`, `note` (moved to `desk_commands`), `observed_mm`,
`observed_at`; the JSON `settings` of schedules and runs (now real columns). The append-only trigger on
`command_history` is gone. `PLAN.md` section 3 maps every old column.

The Compose database volume is renamed from `postgres_data` to `smartoffice_db`, and the seven migrations are
squashed into one. An existing database is not upgraded: the app starts on a new, empty volume and seeds the
demo accounts again. The old volume is left untouched; delete it yourself when you no longer need it.

## API

| Change | Notes |
|---|---|
| `GET /api/desks/{id}/history` removed | Reading history is no longer stored; the dashboard never used it |
| Desk responses: `available`, `baseline_posture`, `last_discovered_at`, `manufacturer`, `zone` removed | Unused by the dashboard |
| `GET /api/commands/{id}`: `pico_event_id` and `dashboard_event_id` removed; `history[]` items have only `id`, `command_id`, `state`, `at`, `reason`; `stable_since`/`stable_mm` are null once reviewed | |
| Event items (`/api/events`, `/api/pico/{id}/events`): `reminder_id` removed | |
| A movement warning has one ID for the Pico and the dashboard (before: two); for a group warning `operation_id` is that ID | Field names unchanged |
| `GET /api/cleaning-runs/{id}`: `settings` is `{raise_mm, return_mm}`; `operations` lists only legs that showed a warning | Unused by the dashboard |
| Repeating a group move request with the same ID conflicts only if the target height or the set of desks differs | `{"all": true}` and a list of all desks now count as the same request |

## Behaviour

- **Restart during a countdown.** Connection leases are in memory, so after a backend restart a move whose
  countdown has not finished is blocked (`device_disconnected` or `console_unavailable`) instead of being sent.
  This fails safe.
- **Stricter check before sending.** A still desk whose stored values changed between two readings, with no
  moving reading between them, now blocks the move.
- **Fault reason.** If a fault appears and clears between two dispatch checks, the move fails as
  `observed_fault` even when the fault was a collision.
- **Production.** With `ENV=production` the backend refuses the committed `APP_SECRET`, `PICO_TOKEN` and demo
  passwords.
- **Default Pico mode** is `mock` (it was `physical`).

## Removed features

- Reading history and its once-a-minute sampling.
- Diagnostic events (`diagnostic_warning`, `diagnostic_nudge`) and `python -m src.device_admin diagnostic`.
  The bridge and firmware still understand those kinds; the backend no longer sends them.
- Registering more than one Pico, or Pico devices of different kinds at once. There is one shared Pico.
- `SIMULATOR_EPOCH`, the manual "simulator reset" label. A real simulator reset is still detected from its
  counters going down.

## Scripts and files

| Removed | Use instead |
|---|---|
| `tools/test-all.ps1` | `docker compose -p smartoffice-test --profile test run --rm --build tests` (and `frontend-tests`) |
| `tools/start-physical.ps1` | `docker compose up -d --build`, then `python tools/usb_bridge.py` |
| `embedded/build.ps1`, `embedded/bench.ps1` | `python embedded/build.py`, `python embedded/bench.py` |
| `tools/configure.py` | Nothing: `compose.yaml` has working defaults; `.env.example` lists them |
| `tools/provision_device.py`, `backend/src/device_admin.py`, `backend/src/repositories/device_routing.py` | `PICO_DEVICE_ID` and `PICO_TOKEN` in `.env` |
| `backend/seed_demo.py` | `python -m src.demo`, run by the backend at startup |
| `.local/api_keys.json` | Written inside the simulator container from `SIMULATOR_API_KEY` |
| `.local/physical.json`, `.local/mock.json`, `.local/usb-venv` | `.env`; any Python with `pip install -r tools/requirements.txt` |
| `tests/integration/` (incl. `test_migration.py`), `backend/tests/` | `tests/api`, `tests/unit`; `old-tests.md` maps every old test |
| Playwright gates (`fleet_gate.py`, `handover_browser_gate.py`, `cleaning_browser_gate.py`) and `physical_move_gate.py`, `physical_group_gate.py` | Not replaced; browser and hardware checks are manual |
| `README.md` stage records | Moved to `docs/history/stage-records.md` |

## Upgrading an existing checkout

1. Pull the branch. Your `.env` keeps working; settings it does not have take the defaults.
2. For the physical board, add `PICO_MODE=physical`. The default `PICO_DEVICE_ID=picobricks` matches a board
   flashed before the refactor, so it does not need reflashing.
3. `docker compose up -d --build` starts on the new `smartoffice_db` volume with the demo accounts. The old
   `postgres_data` volume is not read.
4. Run the bridge with `python tools/usb_bridge.py`, using any Python with pyserial, for example the old
   `.local/usb-venv`.
