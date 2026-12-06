# SmartOffice refactor brief

Repo: `Group7Sem3` · Work on a new branch called `refactor`, created from `main`.
Facts below were checked against the code in the project archive. Anything marked **suspected** still has to be verified by you (grep, tests) before you act on it.

---

## 1. Mission

Three goals, in this order of importance:

1. **Simplify the database.** Fewer tables, fewer columns, no state stored in two places. The current schema has 19 tables and roughly 175 columns, and much of it exists to track the same fact twice.
2. **Remove the PowerShell dependency.** Nothing needed to build, run, test or demo the app may be a `.ps1` file. Everything must work the same on Windows, macOS and Linux using only `docker compose` and `python`.
3. **Replace the tests with more, smaller, readable tests.** Someone who has never seen the code should understand what a test checks from its name and its first five lines.

Also simplify anything else that is clearly more complicated than it needs to be, **as long as every feature in `docs/refactor/CurrentFunctionality.txt` that the dashboard relies on keeps working** (section 3).

This is a student project with a demo database. Optimise for clarity and a small surface area, not for generality.

---

## 2. Ground rules (non-negotiable)

1. **The JSON API is the stable contract.** The React frontend and the Pico bridge talk to it. Change an endpoint or a field only if section 3 lists it as removable, and update the frontend and tests in the same commit.
2. **Do not weaken safety or security behaviour.** Keep: Argon2id passwords, signed sessions, CSRF and Origin checks, manager-only endpoints, "movement is sent only after the warning was received", the 10 second cancellable countdown, one active command per desk, idempotent requests (same request ID gives no duplicate move), error/collision/overload/lost-position flags blocking movement, and the `uncertain` state with manager resolution. Simplify how these are *stored and coded*, not what they guarantee.
3. **Do not change the firmware's behaviour or the USB serial frame protocol** (`embedded/src/*`, `tools/usb_bridge.py` frame format). The physical board cannot be tested in this refactor. Keep `device_id` on the wire. The firmware may only change if the build script needs a path fix.
4. **Do not edit `simulator/vendor/`.** It is the teacher's simulator.
5. **Never print, commit or copy secrets.** `.env`, `.local/api_keys.json` and `.local/physical.json` exist locally and are git-ignored. Do not `cat` them. Do not commit `.local/` or `.vs/`.
6. **Protect the user's demo data.** Never run `docker compose down --volumes` (or `-v`) on the default Compose project. All test runs use their own project name (for example `-p smartoffice-test`) and a throwaway database.
7. **Do not delete a test until its behaviour is covered by a replacement** that you have run green.
8. **Small commits, always green.** Each commit leaves the test suite passing. One idea per commit, imperative message ("Drop console_receipts table").
9. **Report honestly.** Say exactly which commands you ran and what they printed. Do not claim the physical Pico or browser flows work unless you ran them. If Docker is unavailable in your environment, say so and list what you could not verify.

---

## 3. Functionality that must survive

Source of truth: `docs/refactor/CurrentFunctionality.txt`. Summary of the contract the new tests must prove:

| Area | Must keep |
|---|---|
| Accounts | Email and password login for employee and manager. Saved sitting height, standing height, sitting limit (minutes) per user, with the existing range checks. Manager-only: desk error history, group moves, cleaning schedules, resolving `uncertain` commands. |
| Monitoring | Poll the WiFi2BLE simulator (discovery, config, state, usage, errors). Dashboard shows all 7 desks at their floor-plan positions with height, posture (`seated`, `standing`, `moving`, `error`, `unknown`) and freshness (`fresh`, `stale`, `offline`). Stale data stays visible during an outage and recovers. Collision, overload or lost position puts a desk in `error` and blocks movement. |
| Claims | One claim per user, one claimant per desk, claim and release. |
| Sitting reminders | Continuous sitting by the claimant is timed against their limit. A yellow reminder goes to the Pico and dashboard. Acknowledge, or snooze for 10 minutes. Survives a backend restart. |
| Movement | Claimed desk moves to a target height. Red warning to Pico and dashboard, then 10 second countdown, cancellable. Sent only after the warning was received. Unknown outcome after a crash or ambiguous response becomes `uncertain`, which a manager reviews and resolves. Same request ID twice creates one move. |
| Group moves | Manager moves one, several or all desks with one warning and one cancel for the group. Each desk shows its own result. |
| Cleaning | Manager creates, previews, edits and deletes schedules (weekdays, start, end, raise height default 1150, return height default 720, timezone fixed `Europe/Copenhagen`) and can "Run now". A run raises eligible desks, warns again, returns them. Per desk it records why it succeeded, was skipped or failed. Runs and operations can be cancelled. Runs missed while the backend was down are handled. |
| Pico | One shared Pico for the office, `mock` or `physical` mode. No heartbeat for 6 seconds means offline. Button short press cancels or acknowledges, long press snoozes. The single board follows whoever is the current operator (the most recent active login). |
| Operations | `/api/health/live` and `/api/health/ready`. Migrations run at startup. Demo accounts are seeded repeatably. |

**Explicitly allowed to remove** (the dashboard does not use them):

- Reading history: `GET /api/desks/{id}/history` and the `desk_readings` table, *provided* the move-safety checks in section 4.3 are still answerable.
- Diagnostic events (`diagnostic_warning`, `diagnostic_nudge`) and the `device_admin diagnostic` command. They are developer tools, not in the feature list.
- Everything that exists only to support the removed items above.

Anything else you want to remove must be listed in `PLAN.md` with a reason and the user must approve it.

---

## 4. Database

### 4.1 What is there today

19 tables, defined in `backend/src/repositories/models.py` and `backend/src/repositories/schedules.py` (models are split across two files), created by seven Alembic migrations `001`..`007`:

| Area | Tables |
|---|---|
| Desks and telemetry | `desks`, `desk_readings`, `desk_errors` |
| Accounts | `users`, `login_sessions`, `active_operator` |
| Pico and delivery | `pico_devices`, `events`, `console_presence`, `console_receipts` |
| Claims and sitting | `desk_claims`, `sitting_episodes`, `reminders` |
| Movement | `desk_commands` (about 30 columns), `command_history` |
| Cleaning and groups | `schedules`, `cleaning_runs`, `warning_operations`, `run_desks` |

### 4.2 Where the duplication is (all verified in the code)

- **Telemetry columns are written twice.** A `Telemetry` mixin gives `desks` and `desk_readings` the same 13 columns.
- **Delivery state is stored in four places.** `events.delivered_at/response/response_at`, `reminders.delivered_at/response/response_at`, `desk_commands.pico_receipt_at/dashboard_receipt_at/pico_event_id/dashboard_event_id`, and `console_receipts`. A movement warning is also two `events` rows (one per audience) tied together by `group_id`.
- **Group and cleaning state is stored in five places.** `schedules.settings` (JSONB), `cleaning_runs.settings` (a JSONB copy), `warning_operations` (one row per raise/return leg), `run_desks` (per-desk raise/return command IDs and reasons), plus `operation_id` on both `desk_commands` and `events`. A plain group move also has to create a `cleaning_runs` row because `warning_operations.run_id` is `NOT NULL`.
- **"Who is the operator" is spread over four fields.** `active_operator` (a single-row table with no foreign key), `desk_commands.operator_session`, `warning_operations.session_id`, plus a global advisory lock (`serialize()`, id 7817007) taken on every delivery response.
- **One shared Pico is modelled as many.** `pico_devices` has a unique `desk_id` foreign key, a token hash, a `kind` and `lease_started_at`, and every command, event and run carries a `device_id`. `device_routing.shared_device()` then picks "the first device of the configured kind".
- **Presence leases are persisted though they are ephemeral.** `console_presence` and `pico_devices.lease_started_at` hold 6-second heartbeat state in PostgreSQL. The backend runs with one worker (`--workers 1`).
- **Many `desks` columns look like bookkeeping for the poller**: `available` (duplicates `continuity`), `baseline_posture`, `last_discovered_at`, `last_sample_at`, `source_epoch`, `read_started_at`, `prior_stationary_at`.
- **Naming is inconsistent**: primary keys `id`, `claim_id`, `episode_id`, `command_id`, `event_id`; foreign keys `actor`, `actor_id`, `creator`, `user_id`; `Operation` class vs `warning_operations` table; `CommandTransition` class vs `command_history` table.

### 4.3 Candidate list (verify each one before removing)

For every row: grep for the column or table in `backend/src`, `frontend/src`, `tests`, decide, and record the decision in `PLAN.md`. Usage counts below are `grep` hit counts in backend/frontend/tests, so a low number means few places to change, not that it is safe.

| Candidate | Why suspected | Suggested action |
|---|---|---|
| `desk_readings` table + history endpoint | Dashboard does not show history. **But** it is read by `DeskControl._interlock/_moving` (`db.observations`) and by `repositories/schedules.superseded()`. | Remove the table only after replacing those uses. They need to answer: "was this desk continuously valid and stationary from time T until now, and did any fault or activity happen since T?" A few timestamps on `desks` (for example `last_activity_at`, `last_gap_at`, `last_fault_at`) can answer that. The old `database-refactor` branch prototyped exactly this (see Appendix B). |
| `desks.available` | Same fact as `continuity != 'offline'` | Drop |
| `desks.baseline_posture`, `last_discovered_at`, `last_sample_at` | Poller bookkeeping, no dashboard use | Drop (sampling goes away with `desk_readings`) |
| `desks.source_epoch`, `read_started_at`, `prior_stationary_at` | Used for restart/reset detection and manager reconcile | Keep only what a test proves is needed; try to make `reconcile` rely on fewer fields |
| `desks.manufacturer` | Not shown by the frontend | Likely drop |
| `desks.activations`, `sit_stand_count` | One frontend use each; backend uses them to detect an unobserved out-and-back move | Keep only if the superseded/return safety check still needs them |
| `console_receipts` | Per-console delivery receipt on top of `events.delivered_at` and `desk_commands.dashboard_receipt_at` | Drop |
| `console_presence`, `pico_devices.lease_started_at`, `pico_devices.last_seen_at` | Ephemeral 6s heartbeats | Move to in-process state (single worker). **Must fail safe**: after a backend restart a move whose receipt predates the restart is blocked as `device_disconnected` / `console_unavailable`, never sent. |
| `pico_devices` table, `device_id` on commands/runs, `tools/provision_device.py`, `device_admin provision`, `.local/physical.json` | One shared Pico | Replace with config (`PICO_MODE`, `PICO_DEVICE_ID`, `PICO_TOKEN` in `.env`) and in-memory presence. Keep `device_id` in the serial protocol and the `/api/pico/...` URLs so the firmware and bridge keep working unchanged. |
| `events` + `reminders` delivery columns | Same state in several places | Merge into one `notifications` table: one row per warning or reminder with `pico_delivered_at`, `dashboard_delivered_at`, `response`, `response_at`, `expires_at`. Group warnings use one row for the whole batch. |
| `desk_commands` | About 30 columns | Drop `fingerprint` if idempotency can be proven with `(actor_id, client_request_id)` plus target; drop `pico_event_id`, `dashboard_event_id`, `console_session`, `console_id`, `operator_session`; drop `stable_at/stable_mm` if derivable. **Keep the reservation concept** (`dispatch_reserved` guarantees at most one PUT, and a crash after reservation becomes `uncertain`). Simplify its representation, not its guarantee. |
| `command_history` | Append-only audit with a plpgsql trigger. `reviewer_id`, `note`, `observed_*` are only filled by manager review | Keep a slim `(command_id, state, at, reason)`. Move reviewer and note onto `desk_commands`. Decide whether the immutability trigger is worth keeping; record the decision. |
| `warning_operations` + `run_desks` + `operation_id` columns | Group/run state spread over four places | Replace with `batch_id` and `leg` (`raise`/`return`) on `desk_commands`, and a small `cleaning_runs` row. Per-desk results are then simply that run's commands. |
| `schedules.settings` and `cleaning_runs.settings` (JSONB) | Untyped, duplicated, timezone is a constant | Real columns: `weekdays`, `start_local`, `end_local`, `raise_mm`, `return_mm`, `active`. Timezone becomes a constant in code. Runs reference the schedule values they used. |
| `active_operator` | Singleton table | Keep the **exact semantics** (login makes that session the operator, logout of that session clears it, it does not fall back to an older session). Simplest representation: `login_sessions.is_operator` with a partial unique index. Prove with a test that behaviour is identical. |
| Diagnostic events | Dev-only (`device_admin diagnostic`, `diagnostic_*` kinds) | Remove from backend, bridge allow-list and mock Pico. Check `embedded/src/main.cpp` still compiles unchanged (it can keep recognising the kinds). |

### 4.4 Target shape (a proposal, not a mandate)

Roughly **11 tables** instead of 19. You may do better, but explain every deviation in `PLAN.md`.

```
users            id, email, password_hash, role, sit_mm, stand_mm, sit_limit_min
login_sessions   id, user_id, expires_at, is_operator
desks            id, name, zone, x, y, min_mm, max_mm, <current telemetry>, continuity,
                 generation, last_seen_at, <a few safety timestamps>
desk_errors      desk_id, generation, source_time_s, error_code, first_observed_at  (bounded)
desk_claims      id, user_id, desk_id, claimed_at, released_at   (partial unique: one active per desk, one per user)
sitting_episodes id, claim_id, started_at, last_valid_at, ended_at, end_reason
notifications    id, kind, desk_id, command_id|batch_id|episode_id+seq, created_at, expires_at,
                 pico_delivered_at, dashboard_delivered_at, response, response_at
desk_commands    id, actor_id, client_request_id, desk_id, claim_id, batch_id, run_id, leg,
                 source, target_mm, generation, state, reason, timestamps for the state machine
command_history  id, command_id, state, at, reason
schedules        id, creator_id, weekdays, start_local, end_local, raise_mm, return_mm, active, next_start
cleaning_runs    id, schedule_id, actor_id, scheduled_at, start_at, return_at, reason
```

Conventions to apply everywhere: table names plural snake_case, primary key `id`, foreign keys `<thing>_id`, timestamps `timestamptz` named `<event>_at`, state columns backed by a `CHECK`. Keep the existing partial unique indexes that enforce real rules (one active claim per desk and per user, one active command per desk, one open episode per claim).

### 4.5 Migrations

- The database is demo data: it can be recreated. **Replace migrations `001`..`007` with a single baseline `001_initial`** that creates the final schema. Delete the old versions.
- `tests/integration/test_migration.py` tests the 001 to 002 upgrade of a stage that no longer exists. Delete it. Replace with one test: "an empty database upgrades to head and `alembic check` reports no drift".
- Keep running `alembic upgrade head` at backend startup (the Dockerfile `CMD` already does this).
- Anyone with an existing local volume must recreate it. Say so in the README and in the final report.

### 4.6 Do not

- Do not switch database engine or ORM. Real PostgreSQL features (partial unique indexes, `FOR UPDATE`, advisory locks) are part of the safety design.
- Do not move correctness-critical state to memory. Only presence and heartbeat state may be in-process, and only if it fails safe.
- Do not merge the `database-refactor` remote branch. See Appendix B.

---

## 5. Removing PowerShell

Four `.ps1` files exist. `.github/workflows/ci.yml` already runs the whole test pipeline on Linux without PowerShell, so `test-all.ps1` is just a Windows duplicate of it. The other three are Windows-only launch and build helpers.

| File | What it does today | Replace with |
|---|---|---|
| `tools/test-all.ps1` | Windows wrapper that repeats `ci.yml`: configure, make a venv, run USB tests, `compose up` in a random project, seed, alembic check, pytest, copy tests into the container, frontend build and tests, `compose down` | A `test` Compose profile (section 6). One command, used identically by developers and CI. Delete the script. |
| `tools/start-physical.ps1` | Checks local files, reads `PICO_MODE` from `.env`, `compose up`, finds the dashboard port, detects a running bridge through `Get-CimInstance Win32_Process` (Windows only), runs the bridge from `.local/usb-venv/Scripts/python.exe` (Windows-only path) | `docker compose up -d --build` then `python tools/usb_bridge.py`. The bridge prints the dashboard URL, takes its settings from `.env`, and guards against two copies with a lock file. Needs only `pip install pyserial` (add `tools/requirements.txt`). Delete the script and the `.local/usb-venv` convention. |
| `embedded/build.ps1` | Writes `.local/pico_local.h` from `physical.json`, finds the Pico SDK under `%USERPROFILE%\.pico-sdk`, runs cmake and ninja | `python embedded/build.py`. Reads `PICO_DEVICE_ID` from `.env`, SDK location from `PICO_SDK_PATH` (fall back to `~/.pico-sdk`, using `pathlib`, no `.exe` assumptions). |
| `embedded/bench.ps1` | Hardware bring-up bench: builds `picobricks_bench`, loads it over OpenOCD, uses `arm-none-eabi-nm.exe` | Developer tool, not part of the app. Default: port it to `embedded/bench.py` with the same steps and no `.exe` suffix. If that is not simple, move it under `embedded/tools/` with its commands written in `embedded/README.md`. Say which you did. |

Also collapse the multi-step setup, which currently needs four separate commands:

- `tools/configure.py` generates secrets, writes `.env` and `.local/api_keys.json`. Replace with committed dev defaults: `compose.yaml` uses `${VAR:-default}`, and `.env.example` is a copy-paste file. `docker compose up --build` must work on a fresh clone with no setup step. For anything that is not a local demo (`ENV=production`), the backend must refuse to start with the default `APP_SECRET`.
- The simulator needs `config/api_keys.json`. Generate it inside the simulator container's start command from `SIMULATOR_API_KEY`, removing the host bind mount of `.local/api_keys.json`. Do not edit `simulator/vendor/`.
- `backend/seed_demo.py` is a separate manual step. Run the same idempotent seeding at backend startup when demo credentials are configured (default on in the dev Compose setup).
- `tools/provision_device.py`, `src/device_admin.py` and `.local/physical.json`: replaced by `.env` settings (section 4.3). Delete.
- `.github/workflows/ci.yml` should end up calling the same single test command as developers, nothing more.

Mock mode (`PICO_MODE=mock`, the `mock-pico` container) must keep working as the no-hardware default so anyone can demo the whole app with `docker compose --profile mock up --build`. Keep the real USB bridge for physical mode.

---

## 6. Tests

### 6.1 Today (so you know what you are replacing)

- `backend/tests/` (2 files, 304 lines): unit tests using hand-written in-memory fakes.
- `tests/integration/` (about 2,200 lines): 8 pytest modules, plus 6 script "gates" that are not pytest (`fleet_gate.py`, `handover_browser_gate.py`, `cleaning_browser_gate.py` need Playwright and a browser; `physical_move_gate.py`, `physical_group_gate.py` need a real board; `reservation_worker.py` is a subprocess helper). They only run by copying the folder into the backend container with `docker compose cp` after the stack is up. They cross-import each other (`from test_sitting_clock import Clock, Source`), build a throwaway schema by hand, wire repositories and services together manually, and assert the migration version `"007"`. Because they test internals, **every one of them will break when the schema changes.**
- `tests/usb/test_bridge.py`: 8 `unittest` tests of the serial bridge.
- `frontend/src/FloorPlan.test.jsx`: the only frontend test file.
- The previous session reported 28 backend, 8 USB, 31 integration and 13 frontend tests passing. Treat that as a baseline to reproduce in Phase 0, not as a fact.

### 6.2 Target

```
tests/
  unit/        pure functions, no DB, no Docker, milliseconds
               posture classification, schedule window and DST maths, reminder timing,
               countdown/receipt rules, USB frame parsing
  api/         one file per feature area in CurrentFunctionality.txt
               test_accounts.py  test_monitoring.py  test_claims.py  test_reminders.py
               test_movement.py  test_group_moves.py test_cleaning.py test_pico_events.py
               real PostgreSQL, the real FastAPI app, a fake desk source and a fake clock,
               everything driven through HTTP exactly as the frontend does
  conftest.py  fixtures only: database, app client, fake clock, fake desks, users, claims
frontend/src/  component tests next to components (login, claim button, movement warning flow)
```

Rules for every test:

1. **Name states behaviour in plain words**: `test_second_user_cannot_claim_a_claimed_desk`, not `test_claims_3`.
2. **Given / When / Then**, as three short blocks separated by blank lines or comments. About 25 lines at most. One behaviour per test.
3. **Go through the HTTP API**, not repositories or services. This is what makes the tests survive the refactor and what makes them readable.
4. **Fixtures hide plumbing, not meaning**: `manager`, `employee`, `claimed_desk`, `clock.advance(seconds=10)`, `simulator.set_height("desk-1", 720)`. No hand-built schemas inside test bodies. No `subprocess`, no `docker` calls, no copying files into containers, no importing one test module from another.
5. **Time is a fixture.** Countdown, reminder, stale/offline and cleaning-window tests advance a fake clock and never sleep.
6. **Real PostgreSQL, not SQLite.** The safety design relies on partial unique indexes and row locks. Use a throwaway database per test session (a Compose service on `tmpfs`) and truncate or roll back between tests.
7. **Concurrency tests live in pytest** using `asyncio.gather` on the same request (for example two simultaneous move requests with one request ID produce one command). That replaces `reservation_worker.py`.
8. Add `docs/functionality-coverage.md`: a table that maps **every bullet in `CurrentFunctionality.txt`** to the test names that prove it. A bullet with no test is a gap to fix before finishing.

### 6.3 How tests run (no PowerShell)

Provide one command that works on any OS with Docker:

```
docker compose -p smartoffice-test --profile test run --rm --build tests
```

- A `tests` service (profile `test`) builds the backend image, depends on a `test-database` service (Postgres on `tmpfs`, healthcheck) and runs `pytest`. No simulator, no Pico and no frontend are needed because the API tests use fakes.
- A second service runs `npm test -- --run` for the frontend.
- `tests/usb` becomes pure unit tests (frame parsing needs no serial port).
- Optionally one opt-in smoke test (marker `stack`) that talks to a running full stack: log in, list 7 desks, move one on the simulator. Not required.
- CI runs the same command. `docker compose config --quiet`, `alembic check` and the frontend build stay as separate short steps.
- **Delete the Playwright "gate" scripts and the two `physical_*_gate.py` scripts** unless the user asks to keep them. If kept, move them to `tests/manual/` with a README and keep them out of the default run.

Target: more tests than today (28 + 31 + 13 + 8 = 80 reported), each shorter, with the suite running in well under a minute.

---

## 7. Other simplification (do after the database work)

Only where it clearly reduces code without changing behaviour:

- **Backend structure.** Models are split across `models.py` and `repositories/schedules.py`; put all models in one file or one package. `Database.ready()` probes every model with `select ... limit 0`; replace with `SELECT 1` plus a check that the Alembic revision is head.
- **Duplicated helpers and constants.** `deny()` (desk_control.py) and `fail()` (devices.py) are the same function. `LEASE = timedelta(seconds=6)` is defined in both `desk_control.py` and `devices.py`. `devices.py` imports `scheduling` inside a function to avoid a circular import. Fix the layering rather than hiding the cycle.
- **`DeskControl`** (320 lines) mixes the state machine, interlock checks and storage calls. The state machine should be readable as one table of transitions.
- **Dead code** after the database work: unused repository methods, unused API response fields (for example `last_discovered_at`, `baseline_posture` in `DeskView`), the diagnostic path.
- **Dependencies.** `backend/requirements.txt` is a full freeze that includes `pytest` in the runtime image. Split into direct runtime deps and `requirements-dev.txt` for tests.
- **README.md** is 610 lines (83 KB) of "Stage 0..8 acceptance records" and Windows-only instructions. Replace it with a README of roughly 100 lines: what it is, quick start (`docker compose up --build`), mock vs physical, how to run tests, project layout. Move the stage logs to `docs/history/` or delete them (they are in git history). Add `docs/ARCHITECTURE.md` with the new schema as a **Mermaid `erDiagram`** (renders on GitHub). The old diagram is `docs/refactor/database-before.svg` and no generator for it exists in the repo, so do not try to regenerate it.
- **Repo hygiene.** Add `.gitattributes` with `* text=auto eol=lf`. Make sure `.vs/` is ignored.
- **Frontend.** About 800 lines across 10 source files plus one test file. Only touch it for removed endpoints, renamed fields, or obvious duplication. Do not redesign.

Out of scope: new features, UI redesign, changing the simulator, changing firmware behaviour, replacing the Vite dev server in the container.

---

## 8. Phases

Work through these in order. **Stop after Phase 2** and wait for the user.

### Phase 0: Baseline (no behaviour change)

1. `git switch main && git switch -c refactor`.
2. `git status` currently shows 14 modified files. `git diff --ignore-cr-at-eol` is **empty**, so they are line-ending changes only (CRLF versus LF). Add `.gitattributes` (`* text=auto eol=lf`), run `git add --renormalize .` and commit this on its own as "Normalise line endings" so later diffs are readable. Do not discard anything.
3. Put the three provided files in `docs/refactor/` if they are not already there: `BRIEF.md` (this file), `CurrentFunctionality.txt`, `database-before.svg`. The SVG is a 170 KB Graphviz picture. You do not need to read it: `backend/src/repositories/models.py` and the migrations are the source of truth, and Appendix A summarises them.
4. Run the existing suite once with the **current** tooling in a separate Compose project, record what passed in `docs/refactor/BASELINE.md` (commands and counts). Do not touch the default project's volume.

Exit: branch exists, baseline recorded, clean working tree.

### Phase 1: Safety net

Write the new `tests/api` suite (section 6) **against the current code** and make it green. These tests go through HTTP only, so they must pass unchanged after the refactor. Add the `test` Compose profile and `docs/functionality-coverage.md`. Keep the old tests for now. Do not change production code, except small hooks for the fake clock or fake desk source if the app does not already accept them (`DeskControl` and `Monitoring` already take a `clock`).

Exit: one command runs the new suite green on the old code; every bullet in `CurrentFunctionality.txt` is mapped to tests or listed as a documented gap.

### Phase 2: Plan, then stop

Write `docs/refactor/PLAN.md`:

- Final table list with columns, keys and indexes, and an **old to new mapping** (every old table and column: kept, renamed, merged into X, or dropped, with the reason and the grep evidence).
- Endpoints and response fields to be removed or changed.
- What moves to in-process state and why that fails safe.
- Risks and anything you could not decide.

Then **stop and ask the user to approve** before starting Phase 3.

### Phase 3: Database and backend

Small steps, each green against the Phase 1 suite: new baseline migration and models, then one area at a time (telemetry and desks, delivery/notifications, commands, cleaning and batches, presence and Pico config, accounts and operator). Remove dead code as it becomes dead. Delete old tests only when their behaviour is covered.

### Phase 4: Tooling

Section 5: Compose defaults, startup seeding, simulator key generation, `usb_bridge.py` and `embedded/build.py`, CI. Delete every `.ps1`, `tools/configure.py`, `tools/provision_device.py`, `backend/seed_demo.py`, `src/device_admin.py`. Verify on a clean clone that `docker compose up --build` reaches a working dashboard with demo logins.

### Phase 5: Tests and docs cleanup

Remove the old test files, gates and `test_migration.py`. Add the unit tests and frontend component tests. Finish the coverage table. Rewrite the README, add `docs/ARCHITECTURE.md` with the Mermaid ERD, and write `docs/refactor/CHANGES.md` listing every removed feature, endpoint, table and script.

### Phase 6: Final verification

Run from a fresh clone of the branch: the one test command, `docker compose up --build`, login as manager and employee, claim, move, cancel, group move, run a cleaning schedule in mock mode. Then write the report in section 9.

---

## 9. Definition of done

- [ ] `grep -ri "powershell\|\.ps1"` finds nothing outside `docs/history` and `CHANGES.md`.
- [ ] Fresh clone: `docker compose up --build` works with no setup step. `docker compose -p smartoffice-test --profile test run --rm --build tests` is green. CI calls that same command.
- [ ] Table count is at most 12 (or every extra table is justified in `PLAN.md`). One baseline migration. `alembic check` is clean.
- [ ] Every bullet of `CurrentFunctionality.txt` maps to at least one named test, or is listed as a gap with the reason.
- [ ] No test imports another test module, shells out to Docker, or builds its own schema.
- [ ] API contract unchanged except the removals approved in `PLAN.md`; frontend builds and its tests pass.
- [ ] Serial protocol and firmware behaviour untouched; `simulator/vendor` untouched.
- [ ] No secrets or `.local/` content committed.

**Final report format** (keep it short): what changed in numbers (tables 19 to N, columns, lines of code, scripts removed, tests before and after); the exact commands you ran and their results; what is **not verified** (physical Pico, browser flows, anything needing hardware); features removed; anything the user must do by hand (for example recreate the local database volume, re-flash is **not** needed).

---

## 10. Decisions already made (defaults the user can veto)

1. Start from `main`, not from the remote `database-refactor` branch.
2. Drop reading history and the `desk_readings` table, keeping equivalent move-safety evidence.
3. Squash migrations to one baseline; local databases are recreated.
4. Remove the `pico_devices` table and the provisioning flow; keep `device_id` on the wire.
5. Commit working dev defaults so no setup script is needed.
6. Delete the Playwright and physical-board gate scripts.
7. Port `build.ps1` to Python; port or park `bench.ps1`.
8. Keep operator semantics exactly as they are today (latest login wins, logout clears), only simplify the storage.

---

## Appendix A: current schema, compact

`desks`(desk_id PK varchar, name, manufacturer, zone, x, y, min_mm, max_mm, last_seen_at, last_discovered_at, last_sample_at, source_epoch, read_started_at, prior_stationary_at + telemetry: height_mm, speed_mm_s, source_status, position_lost, overload_up, overload_down, anti_collision, activations, sit_stand_count, baseline_posture, available, generation, continuity; UNIQUE(x,y))
`desk_readings`(id bigint, desk_id FK, observed_at + the same telemetry)
`desk_errors`(PK desk_id, generation, source_time_s, error_code; first_observed_at)
`users`(user_id uuid, email unique, password_hash, role, sit_mm, stand_mm, sit_limit_min; 3 CHECKs)
`login_sessions`(session_id, user_id FK, expires_at) · `active_operator`(id=1, session_id, no FK)
`pico_devices`(device_id PK, desk_id FK unique, token_hash unique, kind, last_seen_at, lease_started_at)
`events`(event_id, desk_id FK, kind, audience pico|dashboard, group_id, command_id FK, reminder_id FK unique, operation_id FK, created_at, expires_at, delivered_at, response, response_at)
`console_presence`(PK session_id, console_id; seen_at, lease_started_at) · `console_receipts`(PK event_id, session_id, console_id; delivered_at)
`desk_claims`(claim_id, user_id FK, desk_id FK, claimed_at, interpretation_started_at, released_at; 2 partial unique indexes)
`sitting_episodes`(episode_id, claim_id FK, started_at, last_valid_at, ended_at, end_reason; partial unique on open episode)
`reminders`(reminder_id, episode_id, claim_id composite FK, seq, due_at, sent_at, delivered_at, response, response_at; UNIQUE(episode_id, seq))
`desk_commands`(command_id, actor_id, client_request_id, fingerprint, desk_id, device_id, claim_id, operation_id, operator_session, source, target_mm, generation, state, reason, created_at, updated_at, warned_at, cancel_until, reserved_at, accepted_at, accepted_mm, settled_at, pico_event_id, dashboard_event_id, pico_receipt_at, dashboard_receipt_at, console_session, console_id, stable_at, stable_mm; UNIQUE(actor_id, client_request_id); partial unique one active command per desk)
`command_history`(id, command_id FK, state, at, reason, reviewer_id, note, observed_mm, observed_at; append-only trigger)
`schedules`(id, creator FK, settings jsonb, next_start) · `cleaning_runs`(id, schedule_id FK, actor FK, request_id, scheduled_at, start_at, return_at, settings jsonb, reason, return_pending; UNIQUE(schedule_id, scheduled_at), UNIQUE(actor, request_id))
`warning_operations`(id, run_id FK, leg, actor, session_id, device_id, target_mm; UNIQUE(run_id, leg)) · `run_desks`(PK run_id, desk_id; raise_id, return_id, raise_reason, return_reason, claim_id)

## Appendix B: the existing `database-refactor` branch

`origin/database-refactor` has one commit on top of `74d6fe5` ("Bound desk history and retire superseded operations safely"). The UML you were given matches `main` (Alembic 001 to 007), so work from `main`.

That commit is useful as a **reference**, not a base:

- Good ideas to reuse: `last_activity_at`, `last_gap_at`, `last_fault_at` on `desks` as safety evidence in place of full history; dropping `console_receipts`, `desks.available`, `baseline_posture`, `last_discovered_at`, `last_sample_at`, `desk_commands.fingerprint`, and the delivery columns on `reminders`; bounding `desk_errors` to the newest 5 per desk.
- Not what we want: it adds a `processed_requests` table and a `retention.py` module, keeps 20 readings per desk, and ships a data-migrating `008` rather than a clean baseline, so it grows the code it was meant to shrink.

Read it with `git show origin/database-refactor`, borrow ideas, and do not merge or cherry-pick it.
