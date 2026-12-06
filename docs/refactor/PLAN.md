# Refactor plan (Phase 2) — for approval

Status: **approved 2026-12-06**, with one change: difference 3 in 2.1 is not accepted. `desks.last_lost_at` is added and the cleaning-return check keeps today's exact offline rule. All other [approve] items are approved. Phases 0 and 1 are done (see `BASELINE.md` and `docs/functionality-coverage.md`).

Everything below keeps every behaviour that the Phase 1 suite (205 tests, all green on the current code) checks, except the items marked **[approve]**. Those change what the API returns or what the system does, and need your yes or no.

Grep counts are whole-word hits in `backend/src` / `frontend/src` / `tests/api`, taken on commit `327f63f`.

---

## 1. Result in numbers

| | Today | After |
|---|---|---|
| Tables | 19 | **11** |
| Columns | 175 | **113** |
| Migrations | 7 (`001`..`007`) | 1 (`001_initial`) |
| Endpoints removed | | 1 (`GET /api/desks/{id}/history`) |

---

## 2. The final schema

Conventions: plural snake_case tables, primary key `id`, foreign keys `<thing>_id`, timestamps `timestamptz` named `<event>_at`, every state or kind column has a `CHECK`.

### `users` (7 columns)
`id uuid PK`, `email varchar UNIQUE`, `password_hash`, `role`, `sit_mm int default 720`, `stand_mm int default 1150`, `sit_limit_min int default 45`.
Keeps the three CHECKs: normalised email, `role IN ('manager','employee')`, `680 <= sit_mm < stand_mm <= 1320 AND sit_limit_min > 0`.

### `login_sessions` (4)
`id uuid PK`, `user_id FK users`, `expires_at` (indexed), `is_operator bool NOT NULL default false`.
Partial unique index `uq_one_operator ON (is_operator) WHERE is_operator`: at most one operator.

### `desks` (24)
`id varchar PK` (the simulator's desk ID), `name`, `x`, `y` (`UNIQUE(x, y)`), `min_mm`, `max_mm`,
current telemetry: `height_mm`, `speed_mm_s`, `source_status`, `position_lost`, `overload_up`, `overload_down`, `anti_collision`, `activations`, `sit_stand_count`,
`generation int`, `continuity` (`CHECK IN ('unknown','fresh','stale','offline')`), `last_seen_at`,
`read_started_at`, `prior_stationary_at` (kept, see 2.1),
safety evidence that replaces `desk_readings`: `last_activity_at`, `last_fault_at`, `last_gap_at`, `last_lost_at` (see 2.1).

### `desk_errors` (5)
Unchanged: `PK (desk_id, generation, source_time_s, error_code)`, `first_observed_at` (indexed). The composite key is what de-duplicates errors, so it stays instead of an `id` column. No bounding: the API already returns at most 200.

### `desk_claims` (6)
`id uuid PK`, `user_id FK`, `desk_id FK`, `claimed_at`, `interpretation_started_at`, `released_at`.
Keeps both partial unique indexes: one active claim per desk, one per user.
`interpretation_started_at` stays (the brief's target drops it). It is set to "now" when the claimant changes preferences, so a desk reading taken before the change cannot start a sitting episode under the new limits. `observe_sitting` reads it.

### `sitting_episodes` (6)
`id uuid PK`, `claim_id FK`, `started_at`, `last_valid_at`, `ended_at`, `end_reason`. Keeps the partial unique "one open episode per claim".

### `notifications` (13): replaces `events`, `reminders`, `console_receipts` and the receipt columns on `desk_commands`
`id uuid PK`, `kind` (`CHECK IN ('movement_warning','sitting_reminder')`),
the subject, exactly one of: `command_id FK` (one personal move), `run_id FK` + `leg` (one group or cleaning leg), `episode_id FK` + `seq` (one reminder; `UNIQUE(episode_id, seq)`),
`created_at`, `expires_at` (indexed), `pico_delivered_at`, `dashboard_delivered_at`, `response` (`CHECK IN ('cancel','acknowledge','snooze','expired')`), `response_at`.
A `CHECK` enforces the "exactly one subject" rule.
One row per warning or reminder, shown to both the Pico and the dashboard under the same ID. Today a movement warning is two `events` rows tied by `group_id`.

### `desk_commands` (23)
`id uuid PK`, `actor_id FK users`, `session_id` (the operator session that created it; see 4.2), `client_request_id`, `desk_id FK`, `claim_id FK` (the claimant's claim for personal moves; for group and cleaning moves, the desk's claim at the moment the run started), `run_id FK cleaning_runs` + `leg` (`CHECK IN ('raise','return')`), `source` (`CHECK IN ('personal','manager')`), `target_mm`, `generation`, `state` (`CHECK` over the 11 states), `reason`,
`created_at`, `updated_at`, `warned_at`, `cancel_until`, `reserved_at`, `accepted_at`, `accepted_mm`, `settled_at`, `reviewer_id FK users`, `review_note`.
Keeps `UNIQUE(actor_id, client_request_id)` and the partial unique "one active command per desk" (`state IN ('warning','countdown','dispatch_reserved','moving','uncertain')`). Index on `run_id`.
The reservation stays exactly as today: the `UPDATE … WHERE state='countdown' AND reserved_at IS NULL … RETURNING` is still the only grant to send, and a crash after it still leaves `dispatch_reserved`, which becomes `uncertain`.

### `command_history` (5)
`id bigserial PK`, `command_id FK` (indexed), `state`, `at`, `reason`.

### `schedules` (9): JSONB `settings` becomes real columns
`id uuid PK`, `creator_id FK users`, `weekdays smallint[]`, `start_local` and `end_local` (`'HH:MM'` text, as the API sends them), `raise_mm`, `return_mm`, `active`, `next_start_at`.
CHECKs: heights 680..1320, `return_mm < raise_mm`, `start_local <> end_local`. The timezone becomes a constant in code (`Europe/Copenhagen`); the scope is always "all desks" for schedules today, so it is not stored.

### `cleaning_runs` (11): one row per Run now, scheduled window or group move
`id uuid PK`, `schedule_id FK` (null for a group move), `actor_id FK`, `request_id`, `scheduled_at`, `start_at`, `return_at` (null for a group move), `raise_mm` and `return_mm` (the heights this run used, copied because the schedule can be edited later), `reason`, `return_pending`.
Keeps `UNIQUE(schedule_id, scheduled_at)` and `UNIQUE(actor_id, request_id)`.
Per-desk results are the run's `desk_commands`. A desk that was skipped (no manager on duty, missed window, raise not completed, intervening change, device busy) also gets a command row, in state `skipped` or `blocked` with its reason, instead of a `run_desks` row.

### 2.1 How the move-safety checks work without `desk_readings`

Three readers use reading history today. Each question can be answered from four timestamps that the poller updates on `desks` in the same transaction as the desk row:

- `last_activity_at`: a fresh reading whose values (height, speed, flags, status, counters) differ from the stored ones, or whose posture is moving or error.
- `last_fault_at`: a fresh reading whose posture is error.
- `last_gap_at`: the desk turned stale, offline or unknown, or its generation changed.
- `last_lost_at`: the desk turned offline or unknown (not merely stale).

| Reader today | Question | New check |
|---|---|---|
| `DeskControl._interlock`: readings since `created_at` | Was the desk still and fresh the whole time since the request? | none of the three timestamps is after `created_at`, and the generation is unchanged |
| `DeskControl._moving`: readings since `reserved_at` | Did it fault, or did we lose sight of it, while moving? | `last_fault_at > reserved_at` → `failed`; `last_gap_at > reserved_at` or generation changed → `uncertain` |
| `superseded()` (before a cleaning return) | Has anything touched the desk since its raise settled? | `last_activity_at`, `last_fault_at` or `last_lost_at` after `settled_at`, or generation changed. Claims and later commands are still checked as today. |

Because the stored values survive a stale period, the first reading after a gap is compared with the last one before it. An unobserved out-and-back move still shows up through the activation counter, which is today's reasoning.

`read_started_at` stays: a move completes only on a reading that started after the simulator accepted it. `prior_stationary_at` stays: the manager's "two still observations" rule for resolving an uncertain move needs it.

**[approve] Small differences from reading history:**
1. *Stricter:* before sending, a still desk whose stored values changed (for example its height changed between two readings without a moving reading) now counts as interrupted. Today only a reading whose posture is not seated or standing does.
2. *Reason text:* if a fault appears and clears between two dispatch checks, a move fails as `observed_fault` even when the fault was a collision. If the desk is still in error when checked, the reason is `observed_collision` as today.
3. ~~*Relaxed:* offline judged by counters~~ **Not approved.** `last_lost_at` keeps today's rule: a desk that went offline or unknown after its raise settled is not returned; a desk that was only stale is judged by its values and counters.

---

## 3. Old to new mapping

### Tables

| Old table | New | Reason |
|---|---|---|
| `desks` | `desks` | slimmed (below) |
| `desk_readings` | **dropped** | allowed by the brief; safety evidence moves to 4 timestamps on `desks` (2.1) |
| `desk_errors` | `desk_errors` | unchanged |
| `users`, `login_sessions` | same | PK renamed `id`; `is_operator` added |
| `active_operator` | merged into `login_sessions.is_operator` | singleton table without FK |
| `pico_devices` | **dropped** → `.env` (`PICO_MODE`, `PICO_DEVICE_ID`, `PICO_TOKEN`) + in-memory presence | one shared board; `device_id` stays in the URL and the serial protocol |
| `events`, `reminders`, `console_receipts` | merged into `notifications` | delivery state was in four places |
| `console_presence` | **dropped** → in-memory presence | 6-second heartbeat state (section 5) |
| `desk_claims`, `sitting_episodes` | same | PK renamed `id` |
| `desk_commands` | `desk_commands` | 30 → 23 columns |
| `command_history` | `command_history` | 9 → 5 columns; trigger dropped |
| `schedules` | `schedules` | JSONB → columns |
| `cleaning_runs` | `cleaning_runs` | JSONB copy → two height columns |
| `warning_operations`, `run_desks` | **dropped** → `desk_commands.run_id` + `leg`, `notifications.run_id` + `leg` | group state was in five places |

### Columns, table by table

**`desks`** (27 → 24)

| Column | Decision | Evidence / reason |
|---|---|---|
| `desk_id` | renamed `id` | API field stays `desk_id` |
| `name`, `x`, `y`, `min_mm`, `max_mm`, `last_seen_at` | kept | shown by the frontend (name 17, x 14, y 6, min/max 1 each, last_seen_at 6 frontend hits) |
| `height_mm`, `speed_mm_s`, `source_status`, 4 flags | kept | posture, faults, shown in desk detail |
| `activations`, `sit_stand_count` | kept | shown in desk detail (1 frontend hit each); the return check relies on `activations` |
| `generation`, `continuity` | kept | generation: reset detection (37 backend hits); continuity: freshness (35) |
| `read_started_at`, `prior_stationary_at` | kept | completion rule and resolve rule (2.1) |
| `manufacturer` | **dropped [approve]** | 0 frontend hits; written by the poller, returned in `DeskView` only |
| `zone` | **dropped [approve]** | always `"Office"`; the only reader is a `zone` scope that the API no longer accepts (`Window.scope` is `All`, groups are `All` or `desk_ids`). The frontend's `s.scope.zone` reads the schedule scope, which stays `{"all": true}` |
| `available` | **dropped** | same fact as `continuity != 'offline'` (brief) |
| `baseline_posture` | **dropped** | 0 frontend hits; only written (4 backend hits) |
| `last_discovered_at` | **dropped** | 0 frontend hits; only written and returned |
| `last_sample_at` | **dropped** | sampling cadence for `desk_readings` |
| `source_epoch` | **dropped [approve]** | with `SIMULATOR_EPOCH`, a manual "I reset the simulator" label that bumps the generation. A real simulator restart already bumps it, because the counters go down. If they were 0, nothing moved, and any height change still counts as activity. No test needs it |
| (new) `last_activity_at`, `last_fault_at`, `last_gap_at`, `last_lost_at` | added | replace `desk_readings` (2.1) |

**`desk_readings`** (16): all dropped with the table.

**`desk_errors`** (5): all kept.

**`users`** (7): `user_id` → `id`; the rest kept.

**`login_sessions`** (3 → 4): `session_id` → `id`; `user_id`, `expires_at` kept; `is_operator` added.

**`active_operator`** (2): `session_id` → `login_sessions.is_operator`; `id` dropped.

**`pico_devices`** (6): `device_id` → `PICO_DEVICE_ID`; `token_hash` → `PICO_TOKEN` (compared in constant time); `kind` → `PICO_MODE`; `desk_id` dropped (one board serves every desk; nothing reads the binding except diagnostics); `last_seen_at` and `lease_started_at` → in memory.

**`events`** (13) → `notifications`

| Column | Decision |
|---|---|
| `event_id` | → `notifications.id` |
| `kind` | kept; `diagnostic_warning` and `diagnostic_nudge` removed (allowed) |
| `audience` | dropped: one row now serves both audiences |
| `group_id` | dropped: it only paired the two audience rows |
| `command_id` | kept |
| `reminder_id` | → `episode_id` + `seq` |
| `operation_id` | → `run_id` + `leg` |
| `desk_id` | dropped: derived from the command, claim or run (the API still returns `desk_id`) |
| `created_at`, `expires_at`, `response`, `response_at` | kept |
| `delivered_at` | → `pico_delivered_at` and `dashboard_delivered_at` |

**`reminders`** (9) → `notifications`: `reminder_id` → `id`; `episode_id`, `seq` kept; `claim_id` dropped (reachable through the episode); `sent_at` → `created_at`; `due_at` dropped (written only, read by no code); `delivered_at`, `response`, `response_at` were copies of the event's, now stored once.

**`console_presence`** (4) and **`console_receipts`** (4): dropped (in memory, section 5; and `dashboard_delivered_at`).

**`desk_claims`** (6): `claim_id` → `id`; the rest kept.

**`sitting_episodes`** (6): `episode_id` → `id`; the rest kept.

**`desk_commands`** (30 → 23)

| Column | Decision | Reason |
|---|---|---|
| `command_id` | → `id` | |
| `actor_id`, `client_request_id`, `desk_id`, `claim_id`, `source`, `target_mm`, `generation`, `state`, `reason`, `created_at`, `updated_at`, `warned_at`, `cancel_until`, `reserved_at`, `accepted_at`, `accepted_mm`, `settled_at` | kept | state machine and reservation. `warned_at` also marks which members of a group leg were in its warning |
| `operator_session` | → `session_id` | see 4.2 |
| `fingerprint` | dropped | the replay check compares `(desk_id, target_mm)`, which is what the SHA-256 covered |
| `device_id` | dropped | one board |
| `operation_id` | → `run_id` + `leg` | |
| `pico_event_id`, `dashboard_event_id` | dropped | the notification points at the command |
| `pico_receipt_at`, `dashboard_receipt_at` | → `notifications.*_delivered_at` | API fields kept, read through the notification |
| `console_session`, `console_id` | → in memory | which open dashboard confirmed the warning (section 5) |
| `stable_at`, `stable_mm` | dropped | only for the API after a review; see 4.1 |
| (new) `reviewer_id`, `review_note` | added | moved from `command_history` |

**`command_history`** (9 → 5): `id`, `command_id`, `state`, `at`, `reason` kept. `reviewer_id` and `note` → `desk_commands`. `observed_mm` and `observed_at` dropped (written as evidence, shown nowhere: the frontend lists `at`, `state`, `reason`). **[approve]** The append-only trigger is dropped: no code updates or deletes history, and it is not one of the guarantees in the brief. Say if you want it kept; it is two statements in the migration.

**`schedules`** (4 → 9): `id` kept; `creator` → `creator_id`; `settings` → `weekdays`, `start_local`, `end_local`, `raise_mm`, `return_mm`, `active` (`scope` and `timezone` are constants); `next_start` → `next_start_at`.

**`cleaning_runs`** (10 → 11): `actor` → `actor_id`; `settings` → `raise_mm`, `return_mm`; the others kept.

**`warning_operations`** (7): `id` → the notification ID (4.1); `run_id`, `leg` → on commands and notifications; `actor` dropped (the commands have `actor_id`); `session_id` → `desk_commands.session_id`; `device_id` dropped; `target_mm` dropped (on each command).

**`run_desks`** (7): `run_id`, `desk_id` → the command row; `raise_id`, `return_id` → the commands with that `run_id` and `leg`; `raise_reason`, `return_reason` → that command's `reason`; `claim_id` → `desk_commands.claim_id` on the raise command.

---

## 4. API changes

No endpoint path changes except one removal. The frontend, the mock Pico and the USB bridge keep working unchanged except where noted.

### 4.1 Removed or changed

| Change | Who uses it today | Status |
|---|---|---|
| `GET /api/desks/{id}/history` removed | no frontend use; old `test_slice.py` only | allowed by the brief |
| `DeskView`: remove `available`, `baseline_posture`, `last_discovered_at`, `manufacturer`, `zone` | 0 frontend hits each | **[approve]** |
| `GET /api/commands/{id}`: remove `pico_event_id`, `dashboard_event_id` | 0 frontend hits | **[approve]** |
| `GET /api/commands/{id}` `history[]` items: only `id`, `command_id`, `state`, `at`, `reason` (drop `reviewer_id`, `note`, `observed_mm`, `observed_at`) | frontend reads `id`, `at`, `state`, `reason` | **[approve]** |
| `GET /api/commands/{id}`: `stable_since` and `stable_mm` are null once a command is reviewed (today they keep the values found at review) | frontend shows them only while `uncertain` | **[approve]** |
| `GET /api/events` and `/api/pico/{id}/events` items: remove `reminder_id` | 0 frontend, bridge or mock uses | **[approve]** |
| A movement warning has **one** ID for the Pico and the dashboard (today two). For group warnings, `operation_id` equals that ID | the frontend and the bridge only echo the ID back | **[approve]**: field names unchanged |
| `GET /api/cleaning-runs/{id}` `operations`: lists only legs that showed a warning (a leg with every desk skipped has nothing to cancel) | 0 frontend uses | **[approve]** |
| Diagnostic events, `src/device_admin.py diagnostic` | developer tool | allowed by the brief |

### 4.2 Kept, with a different representation

- **Operator.** Login sets `is_operator` on the new session and clears it on the old one; logout deletes the session, so no older session takes over. The partial unique index allows one operator at most. Each command keeps the `session_id` that created it, and the interlock checks that this session is still the unexpired operator, exactly as today.
  I kept this one column rather than the brief's idea of dropping `operator_session`. The alternative is to block every pending command inside the login transaction, which puts command logic into accounts code. Today's `warning_operations.session_id` is no longer needed, because every command in a group leg carries the session.
- **The global advisory lock** (`serialize()`) stays. It is what makes a login and a dispatch exclusive (a new login cannot slip in between the final check and the PUT). The brief keeps advisory locks as part of the safety design.
- **Group operations.** `operation_id` in events, in `POST /api/operations/{id}/cancel` and in the delivered body is now the group warning's notification ID.
- **Pico authentication.** `/api/pico/{device_id}/…` URLs are unchanged. The backend accepts the request when `device_id == PICO_DEVICE_ID` and the bearer token equals `PICO_TOKEN`; otherwise `401 invalid_device_credentials` as today. `warning_device` on the dashboard is `PICO_MODE`, or null when no token is configured.

---

## 5. In-process state, and why it fails safe

The backend runs one worker (`--workers 1`). A small `Presence` object in the app holds:

- the Pico's `last_seen_at` and `lease_started_at` (a lease restarts when 6 seconds pass without a heartbeat);
- each open dashboard's lease, keyed by `(session_id, console_id)`;
- which dashboard confirmed each movement warning (today `desk_commands.console_session` and `console_id`).

Each rule only ever allows sending when this state proves a receipt, so losing it blocks:

| After a backend restart | Result |
|---|---|
| The Pico's lease starts again at its first heartbeat, after the warning was received | `device_disconnected`: blocked, nothing sent |
| No dashboard lease, or no record of which dashboard confirmed | `console_unavailable`: blocked, nothing sent |
| The dashboard shows the Pico offline until its first heartbeat (≤ 2 s) | display only |

**[approve] This is stricter than today.** Today the leases are in PostgreSQL, so a backend restart during a countdown does not block the move if the heartbeats carry on. After the change, the brief's fail-safe rule applies: any move whose receipt predates the restart is blocked. I will add the test `test_backend_restart_during_the_countdown_blocks_the_move` when this lands.

Correctness state (claims, commands, reservations, notifications, episodes, runs) stays in PostgreSQL.

---

## 6. Migration

- `backend/migrations/versions/001_initial.py` creates the schema above; `001`..`007` are deleted. `alembic upgrade head` still runs at startup, and `alembic check` must report no drift.
- `tests/integration/test_migration.py` goes. The new suite already builds every worker's database from empty with `alembic upgrade head`. I will add a test that `alembic check` reports no drift.
- **Existing local databases cannot upgrade** (their revision `007` no longer exists). **[approve]** I propose renaming the Compose volume (`postgres_data` → `smartoffice_db`). `docker compose up` then starts on a fresh, empty database by itself, and the old volume stays untouched until you delete it (`docker volume rm group7sem3_postgres_data`). Nobody has to run `down --volumes`. README and the final report will say so.
- Re-flashing the Pico is **not** needed: set `PICO_DEVICE_ID` in `.env` to the `device_id` already in `.local/physical.json`, and `PICO_TOKEN` to its `token`.

---

## 7. Phase 3 order (each step green on the Phase 1 suite)

0. Add the tests that only the old suites cover today, so the old ones can go (section 8), plus the out-and-back counter test (9.1). All run green against the current code first.
1. New models in one module (`repositories/models.py`), the `001_initial` migration, and the volume rename. Then each area in turn: desks and telemetry evidence (removes `desk_readings` and the history endpoint); `notifications`; commands; runs and schedules; presence and Pico config (mock-pico, bridge and compose get `PICO_*` from `.env`); accounts and operator.
   The schema can only change in one go, so step 1 is one commit with all code paths updated. After it, each further commit removes dead code area by area.
2. Delete `tests/integration/*` and `backend/tests/*` in that commit (the schema change breaks them), with the coverage below.
3. Update the `PLUMBING` functions in `tests/conftest.py` (user insert, Pico registration). The test bodies do not change.

---

## 8. Old tests and what replaces them

| Old test | Covered by |
|---|---|
| `test_commands.py` (13 cases) | `api/test_movement.py`, `api/test_pico_events.py` |
| `test_cleaning.py` (11 cases) | `api/test_cleaning.py`, `api/test_group_moves.py`; the DST cases → a unit test of `window()` (to add) |
| `test_sitting_clock.py`, `test_sitting_mock.py` | `api/test_reminders.py` |
| `test_identity.py` | `api/test_accounts.py`, `api/test_claims.py`, `api/test_operations.py` |
| `test_delivery.py` | diagnostic delivery: removed feature |
| `test_slice.py` | `api/test_monitoring.py`; history contract: removed feature |
| `test_migration.py` | removed (brief); replaced by the per-worker `alembic upgrade head` + an `alembic check` test |
| `backend/tests/test_accounts.py` | claim eligibility and midpoint → `api/test_claims.py`, `api/test_monitoring.py`. **To add:** `test_session_cookie_is_secure_over_https` |
| `backend/tests/test_monitoring.py` | posture precedence → `api/test_monitoring.py`. **To add:** `test_one_failing_desk_does_not_stop_the_others` (API), unit tests for simulator payload validation and for database URL escaping |
| `tests/usb/test_bridge.py` | moved to `tests/unit/test_usb_bridge.py` (Phase 5), every assertion kept |
| Playwright and physical gates | deleted (brief default 6); not part of any run today |

---

## 9. Risks and open points

1. **Reading-history equivalence** (2.1). The three listed differences are the only ones I found; the suite proves the common paths. A desk whose height changed between two polls without a moving reading is covered (`test_desk_moved_by_hand_during_the_window_is_not_returned`). A desk moved out and back to the same height is caught only by its activation counter, and **no test covers that today**. I will add `test_desk_moved_away_and_back_during_the_window_is_not_returned` in step 0, against the current code, before the schema changes.
2. **Restart is now stricter** (section 5).
3. **Schema change in one commit.** It is unavoidable (one baseline migration), so that commit is large. The Phase 1 suite is the check that nothing else moved.
4. **Physical Pico not testable here.** The serial protocol and firmware do not change; the bridge only changes where it reads `device_id` and `token` from. I cannot verify it on a board.
5. **`.env` for the physical board** must get `PICO_DEVICE_ID` and `PICO_TOKEN` (section 6); otherwise the dashboard says "No warning device configured", and movement is blocked as today when no device is provisioned.
6. **Group replay check.** Today a repeated group request conflicts if its saved JSON differs. After the change it conflicts if the target height or the set of desks differs. `{"all": true}` and an explicit list of all seven desks then count as the same request.

### Decisions (2026-12-06)

1. Differences 1 and 2 in 2.1: approved. Difference 3: not approved; `last_lost_at` is added.
2. Drop `desks.manufacturer`, `desks.zone`, `desks.source_epoch` (and `SIMULATOR_EPOCH`): approved.
3. The response-field removals in 4.1: approved.
4. Drop the `command_history` append-only trigger: approved.
5. A restart during a countdown blocks the move: approved. The restart test and the out-and-back test are added before the schema change.
6. Rename the Compose volume: approved.

## 10. Notes added during Phase 3

- **Order.** The restart test cannot pass while the leases are in PostgreSQL. Presence moves into memory in its own commit, together with the restart test, before the schema commit. That commit stops using `console_presence`, the lease columns of `pico_devices` and `desk_commands.console_session`/`console_id`; the schema commit then drops them.
- **`GET /api/cleaning-runs/{id}` `settings`.** Today it echoes the JSON copy stored on the run (for a group move, `scope` and `raise_mm`; for a cleaning run, the schedule's whole settings). With the JSON column gone it becomes `{"raise_mm": …, "return_mm": …}` (`return_mm` null for a group move). Neither the frontend nor any test reads it. This was missing from 4.1.
- **Run members without a command.** A desk skipped or blocked before a command could exist (missed raise, manager unavailable, `raise_not_completed`, `intervening_change`, `warning_device_busy`, refused claim) is stored as a `desk_commands` row with `session_id` NULL and state `skipped` or `blocked`, instead of the old `run_desks` row. The check constraint `ck_desk_commands_session` allows a NULL session only for such rows. They are never sent, are not shown as a desk's latest command, and do not count as a later command in the return check. The run detail shows `command_id: null` for them, as before.
- **Pico identity.** `pico_devices` and `src/device_admin.py` are gone. The backend reads `PICO_MODE`, `PICO_DEVICE_ID` and `PICO_TOKEN` from the environment and refuses to start if only one of the last two is set or the token is shorter than 32 characters. `tools/provision_device.py` still writes `.local/<mode>.json` for the bridge and the mock, then copies the ID and token into `.env` (via `tools/configure.py --pico-mode`) without printing them. The backend must be restarted to pick them up.
- **Volume.** The database volume is renamed `smartoffice_db`. An existing `postgres_data` volume is left alone and is not migrated: the single `001` migration starts from empty, and the demo seed recreates the users.
- **Suites and CI.** `tests/integration/` and `backend/tests/` are deleted (every test mapped in `old-tests.md`). CI runs the `tests` and `frontend-tests` Compose services, then starts the app and runs `alembic check`. `tools/test-all.ps1` and the README sections that use `device_admin`, `SIMULATOR_EPOCH` or the old gate scripts are out of date until Phase 4.

## 11. Notes added during Phase 4

- **Defaults.** Every setting has a committed development default in `compose.yaml`; `.env` is optional and `.env.example` lists the same values. `PICO_MODE` now defaults to `mock` (it was `physical`), so `docker compose --profile mock up --build` on a fresh clone shows a working simulated Pico. `PICO_DEVICE_ID` defaults to `picobricks`, the ID already built into the board's firmware, so no re-flash is needed. The demo accounts use `${VAR-default}`: unset means the default, set-but-empty in `.env` means no demo accounts.
- **Production.** With `ENV=production` the backend refuses the committed `APP_SECRET` and `PICO_TOKEN`, and the startup seeding refuses the committed demo passwords. The brief asked only for `APP_SECRET`; the other two are the same kind of known value.
- **Seeding.** `backend/seed_demo.py` became `src/demo.py`, run by the Dockerfile `CMD` between `alembic upgrade head` and `uvicorn`. Half-configured demo accounts stop startup, as the old script did.
- **Simulator key.** `simulator/Dockerfile` writes `config/api_keys.json` from `SIMULATOR_API_KEY` at container start. The host bind mount of `.local/api_keys.json` is gone. `simulator/vendor/` is unchanged.
- **USB bridge.** `python tools/usb_bridge.py` reads `PICO_MODE`, `PICO_DEVICE_ID`, `PICO_TOKEN`, `BACKEND_PORT`, `FRONTEND_PORT` and `PICO_SERIAL_PORT` from the environment, else `.env`, else the same defaults as `compose.yaml` (a test checks they match). It refuses to run unless `PICO_MODE=physical`, prints the dashboard URL, and holds `.local/usb_bridge.lock` (`fcntl` or `msvcrt`, released by the OS if the bridge dies). The pending-cancel journal stays in `.local/`. `tools/requirements.txt` pins `pyserial`. The serial frames are unchanged.
- **Firmware tooling.** `embedded/build.py` replaces `build.ps1` with the same steps; `bench.ps1` was **ported** to `embedded/bench.py` (same OpenOCD commands, no `.exe` names). `build.py` built the firmware here, and its `smartoffice.uf2` differs from the one `build.ps1` built on 2026-12-03 only in the compiled-in build date. The bench image was built and its two symbols found; loading it needs the debug probe and was not run.
- **Deleted.** `tools/configure.py`, `tools/provision_device.py`, `tools/start-physical.ps1`, `tools/test-all.ps1`, `embedded/build.ps1`, `embedded/bench.ps1`, `backend/seed_demo.py`. `.local/physical.json`, `.local/mock.json`, `.local/api_keys.json` and `.local/usb-venv` are no longer read by anything.

## 12. Phase 5 list

1. **Done.** `tests/usb` folded into `tests/unit/test_usb_bridge.py`; the `tests` service mounts `tools/` and `compose.yaml` and installs `pyserial`. `pytest` and its dependencies moved from `requirements.txt` to `requirements-dev.txt`.
2. **Done in Phase 6** (`tests/stack/test_stack.py`, marker `stack`; it moves one desk, not a group). Optional end-to-end stack smoke test (pytest marker `stack`, not in the default run): against a running `docker compose --profile mock up` stack, sign in as the demo manager and an employee, list the 7 desks, see the mock Pico online, and move one desk on the simulator through the warning and countdown. This is the check done by hand in Phase 3 and 4 (`smartoffice-check`, `smartoffice-fresh`).
3. **Done.** Component tests for the operation results (where the run detail changed), signing in, claiming, and the movement warning (receipt, countdown, cancel): 16 → 23 frontend tests. The coverage table is finished. The dashboard's unreachable "Diagnostic warning" title is gone.
4. **Done.** New `README.md`: fresh-clone start, tests, physical mode, firmware build, layout. The stage records moved to `docs/history/stage-records.md` with a note that their commands are historical. Added `docs/ARCHITECTURE.md` with the Mermaid `erDiagram`, and `docs/refactor/CHANGES.md` listing every removed feature, endpoint, table and script.
5. **Done**, with one part partly done. `Database.ready()` is `SELECT 1` plus the head revision; one `deny()`; `requirements.txt` split; the unused `leg_warning` removed. **Partly:** `DeskControl`'s allowed state changes are now one `TRANSITIONS` table that `transition()` enforces, but the module was not split into state machine, interlocks and storage: that is a larger change to safety code than this phase warrants.
