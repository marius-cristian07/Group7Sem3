# SmartOffice · Group 7

## Database refactor review

On this branch the default Compose project is `smartoffice-db-refactor`. Its PostgreSQL
and simulator data volumes are separate from the original `group7sem3` project.
The local review copy was initialized from the stopped original database and simulator.
On a fresh machine the normal setup creates an empty database and seven simulated desks.
Use the normal launcher with Docker Desktop running. Run only one demo stack on the
default ports at a time. To return to the original local demo after committing the branch:

```powershell
docker compose -p smartoffice-db-refactor stop
git switch main
.\tools\start-physical.ps1
```

Revision 008 updates the live desk on every valid observation, saves the most recent 20
state changes per desk, and retains the latest five distinct simulator errors per desk.
Intermediate heights during continuous motion and idle minute samples no longer accumulate.
Error times displayed are first-observed times. Per-desk fault, gap and activity timestamps
preserve evidence for active commands and cleaning returns after older readings expire.
Events own reminder delivery and responses. A visible console and a responsive Pico still
have to acknowledge each movement warning.

The manager sees the latest run plus any unfinished operations. Successful results show
the requested height, the measured final height and the observation time. Every five minutes
cleanup checks for superseded terminal work. A one-hour grace period allows delayed
responses. Pending returns, unresolved failures and uncertain moves keep their evidence.
Released claims and expired reminder data are removed after dependent work has cleared.
Compact request IDs survive cleanup so duplicate requests cannot dispatch another move.
This small replay index grows with requests. Revision 008 discards historical detail;
rollback uses the original volume or a pre-migration backup.


## Start the MVP on Windows

Install Git, Docker Desktop with Linux containers, and Python 3.11 or later. Open PowerShell in the parent directory and clone the project.

~~~powershell
git clone https://github.com/marius-cristian07/Group7Sem3.git
cd Group7Sem3
~~~

**Software demonstration with the simulated Pico.** On the first run, execute the following from the repository root. Configuration generates per-checkout passwords, simulator credentials and a session secret. Keep `.env` and `.local/` private. Read the manager or employee email and password from your own `.env`. The backend upgrades PostgreSQL at startup. Seeding the three accounts is repeatable.

~~~powershell
python tools/configure.py --pico-mode mock
docker compose up -d --build --wait database simulator backend frontend
docker compose exec -T backend alembic current
docker compose exec -T backend python seed_demo.py
python tools/provision_device.py mock mockunit ee:62:5b:b8:73:1d http://backend:8000
docker compose --profile mock up -d mock-pico
~~~

Open http://localhost:5173. Allow the initial discovery and device heartbeat to finish. Both roles should see seven desks and **Simulated Pico online**. In another terminal run `docker compose attach mock-pico`. During a red warning enter `short` to cancel. During yellow enter `short` to acknowledge or `long` to snooze. Each response carries the original event ID. Detach with Ctrl-P then Ctrl-Q. On later starts use `docker compose --profile mock up -d --wait`.

**Physical demonstration with the shared USB Pico.** Stop a running mock with `docker compose --profile mock stop mock-pico`. Execute the following commands. For a fresh kit, follow the SDK build, flash and COM-port steps in **Run the current physical setup on Windows** below. Use the same public device ID when rebuilding the firmware. A previously flashed matching board only needs its own USB data cable and the host bridge.

~~~powershell
python tools/configure.py --pico-mode physical
docker compose up -d --build --wait database simulator backend frontend
docker compose exec -T backend python seed_demo.py
python tools/provision_device.py physical picobricks cd:fb:1a:53:fb:e6 http://localhost:8000
python -m venv .local/usb-venv
& .local/usb-venv/Scripts/python.exe -m pip install pyserial==3.5
# On a new board, build and flash the firmware as described below before starting the bridge.
& .local/usb-venv/Scripts/python.exe tools/usb_bridge.py
~~~

On later physical starts, plug in the Pico, start Docker Desktop and run this one command from the project directory:

~~~powershell
powershell -ExecutionPolicy Bypass -File .\tools\start-physical.ps1
~~~

The launcher starts the four containers, prints the dashboard link, then runs the USB bridge in that terminal. Keep the terminal open while using the Pico. The bridge waits for a disconnected board and resumes when it reconnects. If a bridge is already producing a fresh heartbeat, the launcher uses that connection. Press Ctrl-C to stop the bridge when finished; the containers keep running. Check **Physical USB Pico online** in the dashboard. A board heartbeat requires a fresh serial response. Unplugging expires the six-second lease. Each backend accepts only its configured device kind. The two example binding IDs use separate registration desks and either selected device covers the whole office. Switch modes while idle, stop the old client, rerun configuration and recreate the backend with the startup commands above. Remove any shell-level PICO_MODE override when using the saved setting.

**Stop and restart.** Stop the bridge with Ctrl-C. Use `docker compose --profile mock stop` to retain the simulator container as well as the PostgreSQL volume. Run the normal start command for the chosen mode to resume. **Disposable reset only.** Running `docker compose --profile mock down --volumes` deletes the selected project's database and simulator container. Use a uniquely named test project and check `docker compose ls` before resetting. To rehearse setup beside an existing demo, use a separate checkout and set these in its PowerShell session **before** the software startup commands.

~~~powershell
$env:COMPOSE_PROJECT_NAME = 'smartoffice-acceptance'
$env:FRONTEND_PORT = '127.0.0.1:15173'
$env:BACKEND_PORT = '127.0.0.1:18000'
~~~

Open http://localhost:15173 for that rehearsal. For the disposable CI suite, run the Stage 2 verification commands below on a fresh mock-mode test database **before provisioning any demo device**. The suite registers its own identities. The browser gates create additional isolated Compose projects. Run both `tests/integration/fleet_gate.py` and `tests/integration/cleaning_browser_gate.py` with the documented Playwright Python environment.

**Short demonstration.** Sign in as an employee, claim a seated desk, save a one-minute sitting limit and observe the yellow reminder. Acknowledge it and restore the original preferences. Request a different height for the claimed desk and watch both receipts and the ten-second countdown. Sign in as manager, check one desk, then several, then use **Select all desks**. Cancel a group warning and inspect each target. Save a disabled one-minute cleaning window and choose **Run now**. Observe the fresh return warning and each eligible desk's settled result. Use the physical section below for USB and button checks.

## Stage 8 acceptance and handover · 3 December 2026

The Stage 7 checkpoint is `3ed8149`. Its review matched the recorded 37-test PostgreSQL/integration run, two-leg restart trace and physical cancellations to the Stage 7 implementation. The hosted job for the ten-second window and manager selection passed on `c529e38`. [GitHub Actions run 47133542909](https://github.com/marius-cristian07/Group7Sem3/actions/runs/47133542909)

### Proposal requirement coverage

- **Read desk data, store it and show every desk.** The WiFi2BLE adapter reads discovery, configuration, state, usage and errors. The monitor saves readings in PostgreSQL and React displays seven desks at their persisted grid positions. `test_slice.py` compares the original API, database, backend and frontend proxy. The final Chrome fleet gate measured ten source-to-render updates in 0.522–0.752 seconds, retained five disappeared desks, displayed stale observations during outage and recovered with the original placement. Authenticated reading history remains available by API. The team chose to omit reading history from the dashboard.
- **Detect errors and show the manager.** Active fault flags inhibit movement. Managers can inspect dated error history. Chrome recovered from a collision with ten historical errors preserved on replay. The command suite also exercised collision after dispatch, missing telemetry, ambiguous PUTs, manager reconciliation and process death after reservation.
- **Two roles, desk claims and saved heights.** Argon2id login, signed sessions, CSRF, DB ownership constraints and personal preferences are covered by `test_identity.py`. Chrome exercised login, session restoration, claim, release, saving preferences, employee movement and logout. The employee's authenticated group POST returned 403. The manager selected one, several and all desks. Only the manager had desk checkboxes and Select all. Vitest checked empty selection, clearing all and the exact submitted ID set.
- **Determine posture, time continuous sitting and flash a yellow reminder.** The service uses fresh stationary telemetry and the claimant's height preferences. The controllable-clock suite exercised resets, repeat delivery, acknowledgement, ten-minute snooze and restart. The shared board shows the active operator's reminders. Its USB firmware flashes the GP6 pixel for half a second on and half a second off. See the real reminder IDs below.
- **Timed cleaning and return to sitting.** Scheduled occurrences and their target commands persist in PostgreSQL. `test_cleaning.py` covered duplicate ticks, missed or overdue legs, partial success, intervening desk/claim changes, overlapping warnings and operator changes. The manager's Chrome Run now test completed seven raises, restarted the backend, then completed seven eligible returns using a new warning pair. It recorded 14 simulator PUTs. Earliest dispatches were 10.236 and 10.388 seconds after the later receipt.
- **Visible and audible warnings with cancellation.** The dashboard and selected device acknowledge distinct events for the same operation. The later receipt starts the ten-second window. The command tests exercised missing receipts, hidden console, USB lease loss, stale data and cancellation racing dispatch. An ambiguous write remains inhibited for review. The manager's one-desk group request to a desk other than the mock's registration desk was cancelled with a simulated short press and zero PUTs. The hardware evidence follows.

React, USB firmware/bridge and mock are presentation clients. FastAPI validates requests and resolves identities. Monitoring, ownership, reminders, scheduling and command services make business decisions. Repositories own SQL and transactions; the vendor adapter performs the single upstream movement PUT. Inspection found no SQL construction or vendor calls in the API routes and no vendor endpoint in React. The Pico exchange uses the original event ID even when several desk commands share it. This coverage assumes one active operator and seven **simulated** desks. A real office with concurrently occupied desks would need different warning coverage.

### Physical acceptance on the PicoBricks Pico W

- The release SDK build produced a 73,216-byte `smartoffice.uf2`. OpenOCD verified the flashed image via SWD. The host bridge received fresh CDC challenges on the Pico's own USB connection. The operator saw flashing yellow and confirmed flashing red with audible pulses.
- Sitting event `97cce34e-a50b-437e-909b-ef1ce366c118` was delivered at episode second 60 and acknowledged by a quick tap. A second one-minute event, `c3bba5c7-6528-41ae-b8c9-2f453c758e0c`, recorded snooze after a long press. Each exercise restored and re-read the original 720/1150 mm preferences and 45-minute threshold.
- Unplugging with the bridge running produced an offline observation 6.37 seconds after the last heartbeat. Yellow resumed after replug. The original diagnostic event `e67e3dd1-5c1a-4018-be47-5f6adfada7f2` retained its delivery and received the long-press response.
- Employee command `abf3d697-dcd3-4c58-8d23-359301e18caf` received its dashboard warning at 15:30:47.901629 UTC and Pico warning at 15:30:48.284472. Cancellation closed at 15:30:58.284472, dispatch was reserved at 15:30:58.406000, and a fresh observation confirmed 812 mm at 15:31:00.490165. A separate warned command restored 800 mm. A manager selected two desks, moved both from 1200 to 1212 mm on one Pico warning, and restored both through a new warned operation.
- On the final seven-desk cancellation, run `39908f07-3c52-4adb-ad0d-ef3f0e0d8150` created operation `06c62967-061b-426c-ac16-76d2d90a14ae`. For example, command `6039104f-6469-4d3f-b195-8ef954439c8d` shared Pico event `34fbf608-0ad8-4383-b1b8-35e30615cab8` and dashboard event `37f8479f-26be-4488-9c63-5cda5da3e4ce`. The later receipt was 15:37:57.905558 UTC. GP10 cancelled at 15:37:59.410412, ahead of the 15:38:07.905558 deadline. All seven recorded `device_cancel`. The simulator log delta was zero PUTs.
- Cleaning run `9b0f9f4d-e1e7-4acf-b8b4-c2b9244ffae0` issued physical warning `324509ba-3784-48b5-bf79-bcb98a20f718` to raise and fresh warning `da2a40fc-bd79-4b8f-8a2f-f68c8461737a` to return. The one desk below 1200 mm rose and returned to 800 mm. The six already at 1200 mm stayed there. The walkthrough compared all seven final heights with their starting values. The demo retains this history and the disabled schedule used for Run now.

### Repeating the handover

**Clean local setup passed.** A fresh local Git clone of the checkpoint received the review candidate's changes. Configuration generated new credentials there. The `smartoffice-acceptance` Compose project used its own volumes and loopback ports 15173/18000. It started at revision 007, seeded the three accounts, discovered seven desks and showed the authenticated shared mock online. The walkthrough completed the employee and manager journeys, seven raises and seven returns. Stopping and restarting the project preserved the setup and the walkthrough passed again. The original demonstration database and simulator were kept separate.

Through `docker compose attach mock-pico`, a short press acknowledged event `6f8e3b6a-f873-4488-90bd-1bbb667e7023` on a different desk from the mock's registration. After selecting physical mode in that isolated project, the still-running mock's authenticated heartbeat received HTTP 403. The selected physical device stayed offline until hardware evidence would be available.

**Local software checks passed.** The GitHub Actions command set ran against another disposable project. Results were 8 USB bridge tests, 27 backend tests, 37 database/API integration tests in 238.43 seconds, 10 Vitest tests and a successful production Vite build. Alembic reported `007 (head)` and no drift. Fresh migration and incremental upgrades with populated earlier revisions preserved readings, users, active claims, device events, reminders and commands. This stage added no schema migration. The Stage 0 HTTP doctest exercised the teacher simulator in clean and restored modes; the measured target settled in 3.22 seconds. The fleet, restart/cleaning and operator Playwright gates ran separately. The desktop used Docker Compose 5.4.0, Python 3.13.7, PostgreSQL 17.9, Node 22.16.0 and Playwright's Chrome driver.

**Sign-off pending.** Stage 8 has local software and physical results. Its hosted workflow awaits a published revision. A teammate still needs to clone that revision on another computer, follow the startup and verification steps, and record their OS, revision, device mode and results. An independent reviewer should trace one of the command IDs above through both receipts, its deadline, disposition and telemetry or zero-PUT result, then record their name and conclusion. Advanced reports, maintenance flagging and physical LINAK desk validation are outside this MVP.

Use the configured checkout, Google Chrome and the browser environment below. The operator walkthrough drives real UI controls and writes to the simulator. Use a disposable seeded office for a teammate rehearsal. It moves the claimed desk and a selected pair out and back, runs a disabled cleaning schedule and checks the original heights at the end.

~~~powershell
python -m venv .local/browser-venv
& .local/browser-venv/Scripts/python.exe -m pip install playwright==1.56.0
& .local/browser-venv/Scripts/python.exe tests/integration/handover_browser_gate.py --mode mock --port 15173
~~~

For the default demo URL use port 5173. For the connected kit use `--mode physical --port 5173`, let movement warnings finish, then use `physical_group_gate.py` separately to test GP10 cancellation. For a firmware rebuild, the Windows build script expects the Raspberry Pi Pico SDK tools under `%USERPROFILE%\.pico-sdk`: SDK 2.3.1, Arm toolchain 15_2_Rel1, CMake 4.3.4, Ninja 1.13.2 and picotool 2.3.1. The SWD flashing command below uses OpenOCD 0.12.0+dev. A flashed matching board needs only pyserial 3.5 on the host.

## Stage 7 group movement and scheduled cleaning

Open the [local dashboard](http://localhost:5173) and sign in as the manager. Check the desks on the floor plan or use **Select all desks** under **Group movement**, enter a target in millimetres and select **Request group movement**. Under **Cleaning schedules**, choose the weekdays, Copenhagen start and end times, raise height and return height. Review the resolved times and select **Save schedule**. **Run now** starts the saved configuration immediately and uses the configured wall-clock duration for the return. Editing or disabling a schedule affects future starts. **Operation results** keeps the original run and each desk's raise and return outcome.

### One shared USB Pico in the simulated office

The seven simulated desks share one PicoBricks Pico W and one active operator. This warning coverage is specific to the single-user demonstration. The most recent successful login selects the movement operator. Signing out clears that session's authority. To take control in an older browser session, sign out and sign in again. Employees can move their own claimed desk. Managers can move an individual desk or a group. Keep the manager dashboard visible and the USB bridge running during a group warning.

- Each group request fixes its desk membership in PostgreSQL. Each leg has its own operation ID. Eligible desk commands have independent IDs and share a pair of audience-specific warning event IDs. The dashboard lists the affected desks. The existing bridge delivers one event to the Pico and forwards the board's original event ID on receipt or button response.
- The later valid receipt starts a full 10-second cancellation window. GP10 or **Cancel group movement** cancels all still-pending commands covered by that warning. **Cancel desk** cancels one pending command. Each cancelled command sends zero simulator PUTs. A command already reserved for dispatch is too late to cancel. Individual results show which desks moved.
- Creating an operation, accepting a receipt or cancellation, changing operators and reserving dispatch are serialized through PostgreSQL. An overlapping request receives explicit blocked outcomes. The command service rechecks operator identity, permissions, dashboard and device leases, target and desk telemetry. A lost lease or change of operator invalidates the warning. A new login cannot adopt a pending countdown.
- The scheduler checks once per second. It stores UTC instants, the effective schedule, the original scope and per-desk results. For an overnight window, the end is on the next local date. A missing spring-forward start is skipped, a missing end advances to the first valid minute, and an ambiguous autumn time uses its first occurrence. Manual request IDs and scheduled occurrence keys prevent duplicate operations.
- A raise over 60 seconds late is recorded as missed. A return already overdue at process startup, delayed beyond five seconds during operation, or due without an active manager awaits **Authorize overdue return**. Successful raises qualify for a new return warning only if their height, claim and observed movement history still match. Following a backend polling gap, the service also checks the simulator activation and sit/stand counters against the settled raise. A changed counter rules out a return even when the height is the same again. A currently stale desk is ineligible. Both warning receipts and the full cancellation window are required again. Run results retain skipped, blocked, cancelled, failed and uncertain outcomes.
- The HTTP API validates sessions, CSRF and input. The scheduling service coordinates the existing desk-command service. Repositories own transactions and event routing, and the WiFi2BLE adapter sends the individual simulator requests. USB CDC, board firmware and the host bridge use their existing bounded event-ID protocol.

### Physical group cancellation record

The Stage 6 review checkpoint is `caec6c5`. Its isolated Chrome gate exercised the two-to-seven desk fixture and restart. During the Stage 7 seven-desk demonstration, run `9f8ddaed-4cb0-44e6-b6b2-460c0b186bd0` created warning operation `8f7b5f4b-fb4c-4c98-911b-c0d066544d50`. The real Pico reported delivery at 22:34:10.759278 UTC and the visible manager dashboard at 22:34:11.624400 UTC. GP10 returned cancel on Pico event `53a6decf-6864-4b71-8c2b-14d51ee17a58` at 22:34:12.669363 UTC, before the 22:34:26.624400 UTC deadline. All seven desk commands recorded `cancelled / device_cancel`. The simulator log showed zero additional movement PUTs.

On the repeat through the manager group form, operation `1dde6f34-4184-4a1d-badb-b21e4b70e615` again ended with seven device cancellations and zero simulator PUTs. The operator observed the red LED flashing and heard the buzzer sounding with it before tapping GP10.

To repeat the demonstration, connect the Pico's USB data cable and start the bridge as described below. Keep the manager dashboard visible, request a target different from the current height for all seven healthy desks, and tap GP10 once as soon as the warning starts. Check every desk under **Operation results**. The optional `python tests/integration/physical_group_gate.py` opens a visible Chrome manager dashboard and checks the physical cancellation against the simulator PUT count. It attempts dashboard cancellation after six seconds if the physical response is missing.

### Stage 7 software acceptance

All 27 backend unit tests, 37 integration tests, nine React tests and eight USB bridge tests passed locally. The React production build passed.

- Chrome and the teacher simulator exercised **Run now** with seven desks and the supplied mock emulating the shared board in an isolated database. Seven raises settled at 1150 mm and seven returns settled at 720 mm. The two legs had four distinct audience event IDs and exactly 14 movement PUTs. In the final run the backend process restarted between legs. The original run and raise operation survived, the mock reconnected through the stable frontend proxy, and the earliest dispatch reservations followed the later receipt by 15.014 seconds for raising and 15.046 seconds for returning. Reproduce from the configured repo and Playwright environment with `python tests/integration/cleaning_browser_gate.py`.
- PostgreSQL tests with a controlled clock exercised all and zone scope, concurrent requests, duplicate scheduler ticks, overlapping individual and group warnings, missing dashboard receipts, lost USB leases, user changes, and per-desk cancellation. The return excluded a previously cancelled raise, a desk moved away and back and a desk claimed and released. Replaying a raise event during the return failed, and cancelling the correct return event sent zero return PUTs. Faulted and offline desks retained their own results.
- Restart testing exposed a false return exclusion when a polling gap contained a stale marker. The regression now checks the simulator counters at the settled raise and after recovery. In a separate run with the mock disconnected at return time, all seven returns were blocked before dispatch.
- The populated 006-to-007 migration preserved historical data. Alembic reported head 007 and no drift. Making a Stage 7 table unavailable and stopping PostgreSQL each produced liveness 200 and readiness 503. Both checks returned 200 after recovery.
- Chrome verified the manager's zone schedule, Run now and all-desk action, individual employee movement, outage, disappearance, collision recovery and persisted data after restart. Ten source-to-render updates took 0.221 to 1.286 seconds. The Stage 0 HTTP doctest settled in 2.32 seconds. Both isolated simulator profiles exited 0 with the expected settings. The original fixture checksum matched.
- The [hosted Stage 7 suite](https://github.com/marius-cristian07/Group7Sem3/actions/runs/47133542909) passed on `c529e38` with the ten-second window and manager desk selection. Independent team review is pending. Group USB loss was tested by withholding device evidence. The Stage 6 hardware record below covers an actual cable disconnection. The physical button result above and the two-leg mock result are separate observations.

## Stage 6 · Individual desk movement

An employee can move their actively claimed desk. A manager can select a desk on the floor plan and request a target in whole millimetres within its reported limits. Start the app and USB bridge using the Windows instructions below. Open the dashboard at `http://localhost:5173`, sign in and select the desk. Employees enter a target under **Desk movement**. Managers check the desk under **Group movement** and enter the target there. Keep your dashboard visible until dispatch. An employee can confirm a warning for their own command and active claim. A manager can control any selected desk. The physical Pico handles movement warnings for every desk, one movement at a time. In mock mode the selected simulated device provides the same shared warning coverage. Claiming a desk and saving preferences remain separate from requesting movement.

The React dashboard calls `POST /api/desks/{desk_id}/move` with `target_mm` and a UUID `client_request_id`. Replaying the same actor, desk, target and ID returns the existing command. The API layer checks the session and CSRF token. The desk-control service applies permissions, interlocks and state transitions. PostgreSQL repositories lock the command and store its events, receipts and append-only history. Only the WiFi2BLE adapter issues the simulator PUT. An already-settled target produces a recorded no-op.

- **Warning and countdown.** The mapped Pico reports delivery after activating the red LED and buzzer. The eligible visible dashboard reports delivery after rendering. Both events carry the command ID. The later valid receipt starts a full 10-second cancellation window. Missing delivery times out after 30 seconds. At dispatch, the service checks the ownership, target, flags, speed and observation timestamps again. Telemetry must be less than five seconds old. Both receiving channels need continuous six-second leases.
- **Cancel and dispatch.** Use the dashboard cancel button or tap GP10. A successful pre-dispatch cancellation guarantees zero upstream PUTs for that command. Cancellation and the conditional dispatch reservation contend for the same database row. After reservation, cancel returns HTTP 409. The USB bridge journals a captured cancellation in the local profile directory and replays its original event ID before renewing device presence. The RGB pixel shows white while a cancel is pending and magenta when the server rejects it. A press that never reaches the host cannot establish a server-side cancellation.
- **Outcome and review.** Fetch state with `GET /api/commands/{id}`. An interrupted interlock can block a known-unsent command. A collision observed after dispatch records a failure. Completion requires a healthy, zero-speed observation at the accepted height from a fetch begun after acceptance. An ambiguous PUT, abandoned reservation or lost confirmation leaves the desk inhibited. A manager can inspect the target, observations and transition history, then submit a review note with `POST /api/commands/{id}/reconcile` after two fresh matching stationary observations. Reconciliation records the reviewer and height. It sends zero PUTs.

### Stage 6 acceptance record · 2 December 2026

**Shared Pico verification.** Using only an employee browser for DESK 6743, the physical board and the employee session confirmed both warnings. Command `b4795528-385e-43d7-bdb3-97ed20ca651e` settled at 1016 mm. Command `23720b57-e4a4-4ac3-a5d7-81068d7a0764` restored 1000 mm, and the temporary claim was released. GP10 was not pressed during these two moves. The earlier desk-specific runs below document the original Stage 6 setup.

**Physical Pico and local teacher simulator.** The Pico W on PicoBricks used its own USB CDC port (COM10). A visible Chrome manager dashboard and the bound board received the movement warnings. The team observed GP7 flashing and heard the PWM buzzer pulse with it. All times below are UTC. A PUT count is the change in the simulator’s request log for the selected desk during that command.

- **Completed move.** Command `759c9b9d-3ed3-4abd-b62c-9da27d7b7a37` moved the simulated desk from 680 to 712 mm. Pico event `2ea50e72-7984-42a3-a2da-9778e8ddb413` was delivered at 20:52:28.946986 and the dashboard at 20:52:29.231866. The deadline was 20:52:44.231866. Reservation occurred at 20:52:44.403705, 15.172 seconds after the later receipt. Exactly one PUT was sent. The desk was observed settled at 712 mm at 20:52:46.667357.
- **Physical cancellation.** Command `914099d5-fd33-42ec-b221-e53076ea9308` had a deadline of 20:53:57.491625. The board returned cancel on event `df16625a-6b35-419e-bf16-3841f6162479` at 20:53:54.927720. The result was `cancelled / device_cancel`, 2.564 seconds before the deadline, with zero reservations and zero PUTs.
- **Physical USB loss.** Both warnings were delivered for command `d0eafa23-ae5a-43c8-875a-382650717420`. Unplugging the Pico’s own cable while the bridge remained running produced `blocked / device_offline` at 20:56:26.043342, before the 20:56:35.197632 deadline. There were zero reservations and zero PUTs. Reconnecting restored board-generated heartbeats on COM10.
- **Restoration.** A separate request returned the simulator to its starting 680 mm through the full interlock. One PUT was sent and the desk was observed settled at 21:01:19.649048. The physical board supplied warnings and input. All height changes were exercised on the teacher simulator.

**Local software results.** All 27 backend tests, 24 integration tests (16 Stage 6 cases), eight USB bridge tests and nine React tests passed. The frontend production build passed. Upgrading a populated Stage 5 schema to 006 preserved all existing rows. Alembic reported head 006 with no model drift. Removing the command history table from the disposable schema and stopping PostgreSQL each produced liveness 200 and readiness 503. Both returned 200 after each recovery.

- The PostgreSQL suite exercised concurrent creates and 12 cancellation-versus-dispatch races. It covered both missing receipts, hidden and disconnected consoles, USB lease loss, reconnect, stale telemetry and changed claims. Every successful pre-reservation cancellation and every known-unsent block had zero recorded PUTs.
- Injecting a collision after dispatch recorded one PUT and `failed`. Losing the HTTP response after recording the vendor write produced `uncertain` with exactly one PUT. Invalid replies, mismatched acceptance, lost telemetry and settling timeout also inhibited new requests. A killed backend with a committed reservation and no send recovered as uncertain with zero PUTs across both processes. Manager review required fresh stable observations and a note, and preserved the original outcome.
- Chrome measured ten source-to-render updates at 1.488–1.775 seconds. With the manager hidden, the mapped mock received the warning and the command blocked with zero PUTs. With the manager visible, the employee’s claimed desk settled at 744 mm with one PUT. An earlier repeat timed out at the browser test’s 28-second limit without recording its final state. The updated test reports every observed transition, fails immediately on an unexpected terminal state and allows time for delivery, countdown and settling.
- The one-minute mock reminder regression reached yellow and accepted a short press. The isolated clean and seeded Stage 0 simulator checks passed. The baseline move settled in 3.17 seconds and the original fixture checksum was unchanged. Git ignored the local credentials, runtime data and build products. The configured-secret scan found zero matching files across 94 Git-eligible paths and the 72,704-byte UF2.
- Stage 5 checkpoint `8ca68e9` includes the bridge fix for malformed event snapshots. The Stage 6 software gates exercised late-cancel rejection and replay of a locally journaled cancellation across a host restart. The physical checks above exercised successful button cancellation and an interrupted USB lease. Visibility of the white pending and magenta late-cancel indicators has not been independently observed. Hosted CI and independent team sign-off are pending.

**Reproduce the gates.** Use the disposable Compose and Playwright instructions under **Stage 2 verification** for the automated suite. The movement tests use real PostgreSQL, a controlled clock, a recording vendor adapter and an isolated process-kill test. The browser test exercises a personal move through the shipped mock and checks a hidden manager dashboard on a separate fixture. Run the serial tests with `python -m unittest discover -s tests/usb -v` in the pyserial environment.

To repeat the physical gate, connect the configured board, leave its bridge running, and use the Playwright Python environment from the repo root. Each invocation opens a visible manager console. Run one case at a time on the local simulator with a target different from the current height. Keep the console visible. For `success`, allow the countdown to finish. For `cancel`, tap GP10 with a few seconds remaining. For `unplug`, remove only the Pico’s USB cable when red starts, leave it disconnected for ten seconds and reconnect. Each command prints the event ID, receipt and reservation times, outcome and simulator PUT delta.

~~~powershell
python tests/integration/physical_move_gate.py success --target 712
python tests/integration/physical_move_gate.py cancel --target 744
python tests/integration/physical_move_gate.py unplug --target 744
python tests/integration/physical_move_gate.py success --target 680
~~~

## Stage 5 · Sitting reminders and the USB Pico

The backend tracks **time at sitting height while claimed** from compatible fresh observations, including polls between stored history samples. PostgreSQL migration 005 stores one open episode per claim and one reminder per episode and sequence. A pending event’s expiry follows the latest valid reading by five seconds. Standing, movement, active faults, unknown/stale/offline telemetry, changed preferences and release end the episode. A short press acknowledges it for that episode. A long press schedules another reminder ten minutes later if sitting continues. The normal user limit is 45 minutes.

### Run the current physical setup on Windows

1. In PowerShell, open the repository directory. Connect the Pico W's own micro-USB port to the laptop with a data cable. The SWD Debug Probe can stay attached.
2. Run the physical startup commands at the top through the pyserial installation, then build the firmware. Provisioning preserves an existing matching device identity and token. It upgrades an old local profile to localhost and adds `serial_port`.

~~~powershell
powershell -ExecutionPolicy Bypass -File embedded/build.ps1
~~~

3. Flash via SWD with the following commands. Alternatively hold BOOTSEL while connecting the Pico's own USB cable, release it when RPI-RP2 appears, and copy `.local/firmware/smartoffice.uf2` to that drive. The firmware embeds the public device ID. The bearer token stays in the laptop's ignored physical profile.

~~~powershell
$ocd = Join-Path $env:USERPROFILE '.pico-sdk/openocd/0.12.0+dev'
& "$ocd/openocd.exe" -s "$ocd/scripts" -f interface/cmsis-dap.cfg -f target/rp2040.cfg -c "adapter speed 1000" -c "program .local/firmware/smartoffice.elf verify reset exit"
~~~

4. List the ports, then start the bridge and leave that terminal running. On this kit, the Pico CDC port is COM10 (USB 2E8A:000A) and the probe is COM9 (2E8A:000C). Windows Device Manager also lists them under **Ports (COM & LPT)**. Automatic selection requires exactly one Pico CDC port. Set `serial_port` to the desired COM name in `.local/physical.json`, or append `--port COM10` to the bridge command. Close other serial monitors before starting it.

~~~powershell
& .local/usb-venv/Scripts/python.exe -m serial.tools.list_ports -v
& .local/usb-venv/Scripts/python.exe tools/usb_bridge.py
~~~

5. In another terminal run `docker compose exec -T backend python -m src.device_admin status picobricks`. A recent heartbeat proves a round trip through the actual board. Issue diagnostics with the following commands. Keep a manager's dashboard visible for the dashboard warning receipt. On yellow, hold GP10 for at least one second and release to snooze. During red, look for the red LED and buzzer pulsing together and tap GP10 briefly to cancel. Compare the printed Pico event IDs with the database rows.

~~~powershell
docker compose exec -T backend python -m src.device_admin diagnostic cd:fb:1a:53:fb:e6 diagnostic_nudge 120
docker compose exec -T backend python -m src.device_admin diagnostic cd:fb:1a:53:fb:e6 diagnostic_warning 120
docker compose exec -T database psql -U smartoffice -d smartoffice -c "select event_id,kind,delivered_at,response,response_at from events where audience='pico' order by created_at desc limit 6"
~~~

6. For the one-minute demo, open http://localhost:5173 and sign in as the claimant of DESK 4486, or claim the available desk when fresh and seated. Save the original preferences, set **Sitting limit (minutes)** to **1**, save and watch the timer. After 60 seconds of uninterrupted sitting, confirm yellow and a delivered sitting reminder. With the bridge running, unplug only the Pico's USB data cable for at least eight seconds. Check status for offline, then reconnect. Confirm online, the same event ID and one original delivery timestamp. Tap once to acknowledge, check the dashboard feedback, and restore the original settings. Release the desk only if claimed for the demo.

### Architecture and serial contract

The Pico and its laptop bridge form one presentation client. The bridge calls the existing scoped HTTP endpoints on localhost. FastAPI extracts identity, services make timing and response decisions, and repositories handle PostgreSQL transactions. The mock continues to use the same HTTP contract. USB CDC carries newline-delimited ASCII JSON arrays of at most 256 bytes. Debug messages go to the laptop log. The firmware polls the debounced button independently of HTTP.

The host sends `["ping",nonce]` and checks the board's fresh 16-hex-digit challenge response and configured identity before each eligible heartbeat. Events are polled every second, heartbeats every two seconds and retry delays grow to five seconds. The bridge fetches the highest-priority event, subtracts elapsed fetch time and sends `["sync",nonce,event_id,kind,ttl_ms_string]`. An empty ID, idle kind and zero TTL clear the outputs. The board answers `["pico",nonce,device_id,event_id,action]`, using empty trailing fields for idle. It reports delivery after activating the outputs and retries button actions with their original IDs. The bridge forwards actual board responses and confirms a terminal HTTP result with `["commit",event_id,action]`. Partial frames are buffered and malformed or oversized lines discarded. Reopening the port starts a fresh handshake and fetch. The backend's six-second lease bounds offline detection.

### Stage 5 acceptance record · 2 December 2026

The Stage 5 checkpoint review corrected malformed snapshot handling in the USB bridge. Invalid JSON field types now preserve the current output until its expiry and allow the next poll to retry. All six bridge tests passed after the fix.

**Software.** The Stage 4 review checkpoint is `7058a67`. Its review reran 27 backend, five React and six integration tests. At revision 005, 27 backend tests, nine React tests, eight PostgreSQL/integration tests, five USB bridge tests and the production frontend build passed locally. Alembic reported no drift. The populated 004 → 005 upgrade retained the prior desks, observations, users, sessions, claims and diagnostic event.

- The controllable-clock gate used the same monitoring, account and device services as the app and a private PostgreSQL schema. At 44:59 there was no nudge. At 45:00 the worker created one. Recreated workers and duplicate polls preserved its ID. Repeated snoozes yielded one new sequence each after exactly ten minutes. A duplicate response preserved the original response time. Acknowledgement suppressed subsequent reminders for the episode.
- Timely adjacent samples across worker restarts retained continuity. Standing, movement, active faults, unknown data, disappearance, a six-second gap, preference changes and release ended the episode and expired outstanding events. Late responses returned HTTP 409. Another viewer received no personal sitting timer.
- The shipped mock disconnected before its one-minute reminder came due. The worker created event `982dc178-f33a-4fcc-8ea4-988871c824b3` after 60.057 seconds. Reconnecting the mock produced yellow, a delivery receipt and a short-press acknowledgement. The Chrome fleet regression measured ten source-to-render updates from 0.884 to 1.845 seconds and passed hidden-console, outage, disappearance, error replay and restart checks.
- In the disposable Stage 5 project, temporarily renaming the reminders table and stopping PostgreSQL each returned liveness 200 and readiness 503. Both checks returned 200 after each recovery. The simulator log contained zero PUTs during the Stage 5 API and reminder tests.
- The isolated Stage 0 HTTP regression settled in 3.07 seconds. Clean and seeded simulators both exited 0 with their expected settings. The shipped fixture SHA-256 remained `081dba7f44b365b0e19affa0914ab4dc1180182de0e354465a6e1e26b781122b`. The USB firmware and RAM bench built locally. The configured-secret scan found no matches in the 86 Git-eligible project files or the 72,192-byte USB UF2.

**Physical USB evidence.** The Pico W on PicoBricks enumerated on COM10 and the Debug Probe on COM9. OpenOCD reported a reset-init option warning, then verified the programmed flash and reset the board. The running firmware answered fresh challenges as `picobricks`. A USB-only build removed Wi-Fi credentials from the active setup. Observations below are from the team operating GP10 and from matching board-generated responses in PostgreSQL. All times here are UTC.

- The team observed GP7 flashing and heard the buzzer pulse with it. A short press canceled warning `9fc84a2d-6512-4aae-9a53-394f22c07f8a`. The first transition failed to show visible yellow. After correcting WS2812 frame timing and reflashing, the team observed yellow. The long press snoozed diagnostic `88a84435-bfa8-4c80-8191-cb44cc4e2b21`. A quick tap acknowledged `045e94f4-508d-4302-83ce-aab87ad0c8af` and the team saw yellow go out.
- Unplugging the Pico's own cable left the bridge running. The last heartbeat was at 20:32:46.691, offline was observed at 20:32:53.014, and the next board heartbeat arrived at 20:33:03.455. The same nudge `21b7fb71-9961-4684-af41-8ea2f2171903` returned on reconnect with its original 20:31:53.701 delivery timestamp. The team observed yellow go out after pressing GP10. The firmware classified that press as snooze.
- With a one-minute profile, event `c339a559-3fc6-41fe-be43-03cfa4428bab` came due after 60.964 seconds and the physical long press snoozed it. A diagnostic was displayed ahead of it. In a separate run with diagnostics cleared, `e43d8034-4af2-45c7-8053-3b20fb7a3dea` was created at 60.067 seconds and delivered at 60.614 seconds. The team confirmed visible yellow and its disappearance on a quick tap. The backend recorded acknowledge on the same ID. Both runs restored and re-read the original 720 mm sitting height, 1111 mm standing height and 45-minute limit. The existing claim was preserved.

The final bridge also forwarded a real receipt for four-second nudge `a3116ab9-3809-4da3-81c0-c7a8526d9bf5`. The backend recorded expiry without a button response.

Hosted CI, independent team review and the printed PicoBricks revision are unverified. The ten-minute snooze recurrence was timed with the controlled clock. The physical board was exercised for one-minute delivery and both button durations.

## Stage 4 · Diagnostic event delivery

**At the Stage 4 checkpoint, software was verified and physical acceptance was pending.** The USB bench observations below cover yellow, button input and audible output. The configured network flash, heartbeat, simultaneous flashing red and sound, short/long responses linked to backend event IDs, and disconnect/reconnect were pending at that checkpoint.

Stage 3 checkpoint `4fac541` includes the revised employee desk names and the dashboard without reading history. Its release review reran 27 backend and five frontend tests. The earlier acceptance record is below.

The original Stage 4 software checkpoint used Wi-Fi firmware. The current physical setup above uses the USB bridge. In explicitly selected mock mode, provision the mock with `python tools/provision_device.py mock mockunit ee:62:5b:b8:73:1d http://backend:8000` and start it with `docker compose --profile mock up -d mock-pico`. Use `docker compose attach mock-pico` for short/long presses. Detach with Ctrl-P then Ctrl-Q. Both device identities have separate credentials and desk bindings.

**PicoBricks wiring confirmed by the team.** The Pico W drives the active-high red LED on GP7. GP10 uses an internal pull-down with a high pressed level. The buzzer on GP20 uses 1 kHz PWM and zero duty for silence. The single GP6 WS2812 uses RP2040 PIO and RGB (255, 255, 0) for yellow. The supplied OLED is I2C0 on GP4/GP5 at 0x3C. The board revision marking has yet to be recorded.

**USB hardware check.** With the powered board and SWD Debug Probe connected, run `powershell -ExecutionPolicy Bypass -File embedded/bench.ps1`. This loads a separate program into RAM. Look for yellow on the board. A short press starts a five-second red flashing and audible warning. Another press silences it early. From idle tap once to restore yellow. Hold for at least one second and release to clear yellow. A power cycle restores the installed flash image. The probe's own status LED is separate from the GP7 output.

**Checkpoint review.** Console heartbeat and receipt requests now time out after two seconds so a stalled request can be retried. Five frontend tests and the production build passed. Chrome withheld delivery while hidden and received HTTP 200 after visible rendering.

**Software results.** Alembic reported revision 004 without drift. A populated migration preserved desks, observations, errors, users, sessions and claims. 27 backend tests, five frontend tests, six database-backed integration tests and the Vite build passed. The mock process activated yellow and warning outputs in priority order, came back online with the same warning after its lease expired, preserved the delivery timestamp and recorded cancel, snooze and acknowledge. The diagnostic project's simulator recorded zero PUTs. Chrome's controlled hidden-document check withheld the receipt and visible rendering received HTTP 200. Ten measured updates took 1.003–1.206 seconds. The outage, disappearance, replay and restart regression and the isolated Stage 0 HTTP and fixture checks passed.

**Physical evidence.** The network firmware compiled into a 780,288-byte UF2 in the compile check. OpenOCD detected both cores via the Debug Probe and loaded 8,992 bytes of test code into RAM. The running board reported seven completed GP10 presses at the first counter check. The team observed the yellow light on a tap, then yellow going out and an audible buzzer on the next tap. At this checkpoint the direct Wi-Fi firmware flash and physical HTTP delivery were unverified. The subsequent USB transport checks are recorded in Stage 5. Hosted CI and team review are pending.

## Stage 3 · Identity and ownership

### Run the current version

From the Git root, run the following for a new clone or an existing Stage 2 database.

~~~sh
python tools/configure.py
docker compose up -d --build --wait
docker compose exec -T backend python seed_demo.py
~~~

Open the [SmartOffice sign-in page](http://localhost:5173). Use one matching email and password pair from the local `.env` file, under `DEMO_MANAGER`, `DEMO_EMPLOYEE_A` or `DEMO_EMPLOYEE_B`. Setup generates a separate password for each account. Repeating the seed preserves account IDs, password hashes, preferences and claims.

Both roles can view the floor, select a desk, see its latest observation, claim or release their own desk and save personal settings. Managers can also read historical office errors. A claim requires an available, fresh, stationary and fault-free desk. Employees can see availability and their own claim on the floor. The API keeps other claimants’ identities private.

The initial preferences are 720 mm sitting, 1150 mm standing and 45 minutes. Healthy stationary observations at or above the claimant’s midpoint display as standing. History retains the 1000 mm baseline for comparisons across claims. A changed preference advances the current claim’s interpretation start. A release closes the claim, and the next claimant receives a new claim ID. These boundaries identify which future personal actions and sitting intervals belong to the current settings and owner. All three ownership operations write only to PostgreSQL.

### Authentication and storage

Migration `003` adds `users`, `login_sessions` and `desk_claims`. Normalized emails are unique. PostgreSQL checks roles and preference ranges and enforces a partial unique index on each of desk ID and user ID for open claims. The service locks the user then the desk in the same transaction. An owner retry returns the original claim. Contention returns 409 and a nonowner release returns 403.

Login uses Argon2id and creates an eight-hour signed session. Each request loads the session and current role from PostgreSQL. Logout revokes the stored session. HTTPS sets the Secure cookie flag. Cookies are HttpOnly and SameSite=Lax. The browser uses its own origin through the frontend proxy. Login checks Origin, and authenticated changes also require the session’s `X-CSRF-Token` from login or `GET /api/auth/me`. Use HTTP only for local development on the team’s private test LAN.

### Local acceptance record · 2 December 2026

- **Stage 2 checkpoint** `f76f6cc`. Review corrected the freshness clock used when a successful discovery reports a missing desk. Stale and offline transitions now share the discovery time reference. Before checkpointing, 16 backend, four frontend and three integration tests passed. Alembic reported no drift. All 50 Git-eligible files passed the local and bundled credential scan.
- **Upgrade**. An existing two-desk revision-002 database upgraded to `003 (head)`. A separate automated migration test compared every field in five desks, five readings and five dated errors before and after revision 003, and checked that the three identity tables started empty. Revision 001 to 002 remained covered. Alembic reported no schema drift.
- **Stage 3 gate**. 27 backend tests, four React tests and five database-backed integration tests passed. The Vite production build passed. Both claim races yielded one 200 and one 409. Direct inserts independently confirmed each partial unique index. Repeated claims kept the original ID, changed ownership received a new ID, and a repeated release was denied. Reseeding preserved all three IDs, hashes and the saved preferences.
- **Access and interpretation**. Anonymous, expired, malformed and revoked sessions returned 401. Wrong, missing and cross-session CSRF tokens, an invalid origin, employee access to manager errors and a nonowner release returned 403. The API picked up a changed role from the database. Validation rejected out-of-range and reversed heights, fractional or nonpositive minutes, missing fields and supplied identity fields. Replaying a valid preference update preserved its interval boundary. The isolated simulator log contained 1,115 GETs and zero PUTs during the API tests. HTTPS cookie behavior was checked at the ASGI boundary.
- **Chrome and monitoring**. Sign-in, claim, save, reload, release, reclaim and sign-out passed through the UI. A changed midpoint classified a claimed desk as standing while its stored baseline stayed seated. A claimed desk kept its owner while offline and on return. A full Compose down/up preserved the current claim, preferences, a separate signed-in session, the offline history row and first-observed errors. Ten changes from the isolated vendor test harness reached the visible floor in **0.984, 1.021, 1.067, 1.065, 1.062, 1.085, 1.100, 1.098, 1.129 and 1.149 seconds** against the three-second target. The test waits for a stationary reading before asserting posture. Collision recovery retained ten distinct errors through replay.
- **Earlier regressions**. Simulator outage retained both stale heights and exact observation times. Reducing the fixture from seven desks to two retained five offline identities. Missing ownership storage and a stopped database each produced readiness 503 and liveness 200, with both returning 200 on recovery. The Stage 0 HTTP doctest settled in 2.34 seconds. Both simulator profiles exited 0 with their expected settings. The shipped fixture passed its checksum check. Git exclusions covered local configuration, snapshots, dependencies, builds and caches. Scans of the 59 Git-eligible files and service logs found no configured credentials.
- **External evidence**. Hosted CI and independent team review are pending. The group accepted its prior physical Pico W experience. This stage added no board measurements or board-to-laptop network trace.

To reproduce the software checks, select a disposable Compose project using the shell examples below. Run the verification commands and then the separate Chrome gate in the next section. Use a fresh project or a clean test database for the demo-account race tests.

## Stage 2 · Fleet monitoring

From the Git root run `python tools/configure.py`, `docker compose config --quiet` and `docker compose up -d --build --wait`. Open the [floor plan](http://localhost:5173). Select a desk to see its most recent observation, safety flags, counters, reading history and dated source errors. The clean simulator starts with two seated desks at 680 mm.

The backend runs one discovery cycle per second with one-second HTTP timeouts, at most two concurrent detail reads and no overlapping cycles. Failing reads retry at intervals of 1, 2, 4 and then 5 seconds. Successful discovery records which identities are present. A missing ID or detail 404 marks a desk offline. Failed discovery keeps the last saved floor and exposes a redacted diagnostic. A 401 identifies a simulator key configuration problem.

The API computes freshness on each read. A good observation expires at five seconds even if polling stops. Display precedence is offline, stale or unknown, active fault, motion, then stationary posture. A stationary healthy desk at or above 1000 mm is standing. The last height, source status, flags and UTC observation time remain available through an outage. Only fresh, stationary healthy readings are actionable. Stage 2 has read-only application routes.

**Storage.** Migration `002` adds per-desk discovery and sample times, continuity state, source epoch and `desk_errors`. Existing observations retain their original payloads and timestamps. Discovery can create an identity before its first valid snapshot, so last-seen and telemetry can be null. New desks take persistent positions in sorted order across four columns. Missing and returning identities keep their slots. The latest valid time advances every successful read. History records first observations, changes, continuity boundaries and 60-second stationary samples. Boundary rows have nullable telemetry. Historical errors use the unique tuple (desk ID, generation, source seconds, error code) and preserve the first UTC observation. A counter rollback starts another generation. For an explicit source reset, set a new stable `SIMULATOR_EPOCH` label in `.env` and recreate the backend. A reset without a changed epoch or observable rollback cannot be inferred.

**Read API.** `GET /api/desks` includes the most recent successful discovery time in this process, monitoring state, and the persisted floor. `GET /api/desks/{id}` returns one desk. `GET /api/desks/{id}/history` and `GET /api/errors?desk_id={id}` return newest-first lists. Both default to 50 entries and allow limits from 1 through 200. Omitting the errors filter returns office-wide history. These are development-stage views. Manager authorization and claims belong to Stage 3.

### Stage 2 verification

Run the integration suite in a disposable Compose project (the shell and PowerShell project settings appear below). The migration test creates and removes its own PostgreSQL schema. The separate browser gate creates its own Compose project, key, database volume, writable fixture copies and ephemeral loopback ports. Its movement requests go directly to its virtual desks.

~~~sh
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python seed_demo.py
docker compose exec -T backend alembic current
docker compose exec -T backend alembic check
docker compose exec -T backend python -m pytest -q tests
docker compose cp tests/integration backend:/tmp/integration
docker compose cp tools/mock-pico/main.py backend:/tmp/integration/mock_pico.py
docker compose exec -T backend python -m pytest -q /tmp/integration
docker compose exec -T frontend npm test -- --run
docker compose exec -T frontend npm run build
~~~

For the browser gate, install Google Chrome on the Docker host. From the configured Git root run `python -m venv .local/browser-venv`. Use `.local/browser-venv/bin/python` on POSIX or `.\.local\browser-venv\Scripts\python.exe` in PowerShell in place of `PYTHON` below.

~~~sh
PYTHON -m pip install playwright==1.56.0
PYTHON tests/integration/fleet_gate.py
~~~

### Stage 2 acceptance record · 2 December 2026

Stage 1 checkpoint `f8cbd39` passed six backend tests, the cross-service test, Alembic checks and the frontend build. The checkpoint review strengthened the live-source assertion and scanned the 44 publishable files for local secrets and outputs. No layer bypass was found. The earlier Chrome and persistence results are recorded below.

- Seven real revision-001 readings, IDs 1–7 at 680 mm, retained the same checksum across revision 002 for every original field (`89f50dc12c13c88cd84b7059d4daacd5`). A second automated upgrade verified five legacy desk positions and all five original readings, including wrapping the fifth desk to row two. Alembic reported `002 (head)` with no schema drift.
- **16 backend tests, 4 React component tests and 3 integration tests passed.** The Vite production build passed. Tests covered read-time freshness with polling stopped, the two-read concurrency ceiling, 404, malformed telemetry, 401, bounded backoff, sparse sampling, counter rollback, explicit resets, response bounds and late UI responses.
- Chrome measured ten alternating 32 mm changes on the two clean desks. Seconds from the first changed vendor GET to the visible matching desk height were **1.905, 1.949, 1.900, 1.916, 1.946, 1.984, 0.986, 1.025, 1.048, 1.066**. All ten met the three-second target on this machine.
- With the source stopped, both desks became stale and a browser reload retained their exact saved heights and observation times. Liveness and readiness stayed at HTTP 200. Switching the isolated fixture from seven desks to two retained five offline identities. On reappearance all seven had their original coordinates. The 1234 mm collision desk retained ten unique, dated source errors through identical polls, disappearance and replay. A subsequent healthy snapshot displayed standing with the same history.
- Compose down/up preserved the error first-observed times and the offline history row. The original shipped fixture was hash-checked. The Stage 0 HTTP regression settled in 2.09 seconds. Both profiles shut down cleanly with their original independent settings.
- Removing the new error table from the disposable schema and then stopping PostgreSQL each produced readiness 503 and liveness 200. The review stack remained healthy. Its service logs contained none of the configured secrets or raw vendor URLs.

The group accepted prior Pico use. Physical connections and board-to-laptop HTTP were not remeasured. The hosted GitHub Actions workflow and independent team review have not been verified.

## Stage 1 checkpoint · One persisted desk

From the repository root, run these commands in PowerShell or a POSIX shell. Use Docker in Linux-container mode and Python 3 for local configuration. The setup command also upgrades an existing Stage 0 configuration. It keeps existing credentials, generates missing local secrets, and checks that the backend and simulator share a key.

~~~sh
python tools/configure.py
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose exec backend alembic current
~~~

Open the [desk monitor](http://localhost:5173) or [desk API](http://localhost:8000/api/desks). The dashboard shows the desk ID, observed height in mm and observation time in UTC. The clean simulator starts with two desks. One backend worker reads the first sorted ID, using one timeout-bound HTTP client. It waits two seconds between polls. Each successful observation updates the latest desk and inserts its reading in one PostgreSQL transaction. Browser refreshes read saved data through the Vite proxy.

**Runtime and configuration.** PostgreSQL and the simulator use internal Compose DNS. Only Vite (5173) and FastAPI (8000) publish host ports. Override `FRONTEND_PORT` and `BACKEND_PORT` for parallel projects. `.env.example` lists the database settings, simulator URL and key, application secret and host ports. Credentials belong in the ignored `.env` and `.local/api_keys.json`. The backend constructs its connection URL from separate values. When entering a password with literal dollar signs in a Compose env file, enclose the value in single quotes.

**Migration 001.** `desks` stores identity, grid coordinates, configured 680–1320 mm limits and the latest telemetry. `desk_readings` stores the observation timestamp, source state, four safety flags and counters. Each reading references its desk. Coordinates are unique and readings are indexed by desk ID and observation time. The initial generation is 1. Baseline posture is reserved for Stage 2. `status` currently carries the vendor status. The API also returns a top-level `monitoring` value of `starting`, `online` or `degraded`. An empty database returns HTTP 200 with `items: []`.

**Health and fixtures.** `/api/health/live` checks the backend process. `/api/health/ready` checks PostgreSQL, revision 001 and both tables. An unavailable simulator changes monitoring to degraded while the API continues serving the last observation. The simulator health check performs authenticated, read-only discovery inside its container. Its active data is disposable across container recreation. The shipped snapshot stays at a separate fixture path. PostgreSQL uses the project-scoped named `postgres_data` volume. Use `docker compose down` followed by `docker compose up -d` to preserve the database.

### Reproduce the Stage 1 gate

Use a fresh clone configured as above and a **dedicated disposable project**. Example shell settings:

~~~sh
export COMPOSE_PROJECT_NAME="so-test-$(python -c 'import uuid; print(uuid.uuid4().hex)')"
export BACKEND_PORT=18000 FRONTEND_PORT=15173
~~~

~~~powershell
$env:COMPOSE_PROJECT_NAME = 'so-test-' + [guid]::NewGuid().ToString('N')
$env:BACKEND_PORT = '18000'
$env:FRONTEND_PORT = '15173'
~~~

In that terminal start the stack and run the same checks as CI:

~~~sh
docker compose config --quiet
docker compose up -d --build --wait --wait-timeout 120
docker compose ps
docker compose exec -T backend python seed_demo.py
docker compose exec -T backend alembic current
docker compose exec -T backend alembic check
docker compose exec -T backend python -m pytest -q tests
docker compose cp tests/integration backend:/tmp/integration
docker compose cp tools/mock-pico/main.py backend:/tmp/integration/mock_pico.py
docker compose exec -T backend python -m pytest -q /tmp/integration
docker compose exec -T frontend npm run build
~~~

The integration test makes authenticated discovery and detail requests from inside the backend, then compares the vendor height with the latest desk and the timestamp-matched reading in PostgreSQL and the desk API through Vite. Open the dashboard on the selected frontend port to confirm the same desk and height. Run `docker compose stop simulator`, wait for the monitoring status to change, and reload the dashboard. Compare its time and height with the last saved reading. Run `docker compose down`, then `docker compose up -d --wait` and `docker compose exec -T backend alembic current`. Check the earlier observation still exists. With the default local database name/user, inspect recent readings with:

~~~sh
docker compose exec -T database psql -U smartoffice -d smartoffice -c "select id, desk_id, observed_at, height_mm from desk_readings order by id desc limit 10"
~~~

**Disposable reset.** After verifying that `docker compose ls` identifies your specific test project, use `docker compose -p YOUR_DISPOSABLE_PROJECT down --volumes` to remove its database. CI creates a unique project per run and removes only its own volume. A normal project shutdown preserves readings.

### Stage 1 acceptance record · 2 December 2026

The Stage 0 checkpoint is `f4937a0`. The commands above ran from a fresh local Git checkout of the Stage 1 candidate, with generated credentials, an empty project-specific PostgreSQL volume and cached base images. The separate review stack used the default ports throughout testing.

- **Startup and migration.** Compose 5.4.0 validated the configuration. Build plus startup to four healthy services took **43.81 seconds**. Alembic reported `001 (head)` and `alembic check` found no schema changes. The six backend tests and one cross-service test passed. The frontend production build passed.
- **Visible reading.** In the disposable project, the test client running inside the backend discovered two IDs and moved the first virtual desk from 680 to 744 mm. The vendor reported 744 mm at zero speed. PostgreSQL, the desk API and headless Chrome 158 all reported **744 mm** for `cd:fb:1a:53:fb:e6`. The browser's observation at `2026-12-02T18:42:30.305175Z` matched a history row at that exact timestamp.
- **Outage and persistence.** After stopping the simulator and reloading Chrome, the page showed “Monitoring interrupted” and the final saved **744 mm** at `2026-12-02T18:42:32.333173Z`. Liveness and readiness both returned 200. After Compose down/up, PostgreSQL still had **24 readings**, latest row ID 24, the same latest timestamp and revision 001. When polling resumed, the recreated clean simulator reported 680 mm and the earlier 744 mm reading remained queryable.
- **Empty and unavailable database.** A separate empty database with the simulator absent returned HTTP 200 with `items: []` and degraded monitoring. Temporarily removing a required table from the test schema made readiness return 503. Stopping that database also returned readiness 503. Liveness remained 200 in both cases.
- **Stage 0 regression.** The README doctest passed on new clean and seeded containers. The clean desk settled at 744 mm in 2.87 seconds. The seeded run returned seven online and the stored collision. Both shutdowns exited 0 and saved the expected independent settings. The captured Stage 1 service logs also passed a scan for local secret values and raw vendor paths.
- **Versions.** PostgreSQL 17.9, CPython 3.13.7, FastAPI 0.121.3, SQLAlchemy 2.0.45, Alembic 1.17.2, psycopg 3.2.12, HTTPX 0.28.1 and Uvicorn 0.38.0. Frontend used Node 22.16.0, npm 10.9.2, React 19.2.0 and Vite 7.3.8. `pip check` passed and npm reported zero known vulnerabilities for the resolved frontend dependencies during the build.

The CI commands passed locally. A hosted GitHub Actions run and independent team review remain unverified. The group accepted prior Pico use for this stage. No new board measurements were taken.

## Stage 0 review

This baseline exercises the teacher’s WiFi2BLE simulator over HTTP. The group accepted prior successful Pico use for Stage 1 entry and waived a repeat wiring check. The inventory below distinguishes the software evidence from physical measurements that were not recorded in this run.

### Decisions from the source review

- The proposal requires one physical Pico W for the prototype, a yellow reminder, a flashing red warning with sound, and local user input. Neither the proposal nor the handoff supplies an accessory revision, GPIO map, buzzer type, or reachable LAN. Record these from the course kit below. Physical LINAK desk access is optional.
- The handoff sketches a four-service environment first. The plan puts the simulator baseline first. The simulator is an external system at the data-access/integration boundary. In later stages the backend adapter will call it, business services will own movement decisions, and the dashboard and Pico will use the presentation/API layer.
- Start the teacher program as a process from its runtime root. It parses arguments at module scope and resolves `config/api_keys.json` and `data/desks_state.json` against the working directory. Running it directly in the tracked vendor directory would use and eventually rewrite the teaching fixture.
- `--desks` specifies a minimum. A saved state restores the clock speed and both fault probabilities. Disabling users alone leaves the power-off thread running. The clean profile uses empty writable data, two desks, speed 1, simulated users off and both fault chances 0. The seeded profile copies the seven-desk snapshot to its own writable data and restores speed 60 and probabilities 0.03/0.03. Discovery returns only currently online desks.
- Use literal colon-separated IDs and a path without a query string. The handler splits the raw path. Discovery returns IDs, full reads return four sections, and a successful PUT reports the accepted target. Poll fresh state until position equals target and speed is zero. A historical E93 can appear on a healthy clean desk.

### Teacher import and local diff

Source archive SHA-256: `d5e7d31ca3d060a4ec0b1a3d63db4bda442494fcd4375c1bb177ee9ffc01dd9b`.
`simulator/vendor` contains the five Python modules, MIT license (Krzysztof Sierszecki, SDU, 2024), upstream README, OpenAPI and original JSON fixture. The archive’s Git metadata, editor settings, configuration, certificates and smoke script with a demo key were excluded.

- `simulator/main.py` adds `--host`, default `localhost`. The image passes `0.0.0.0` and starts Python directly as PID 1 on port 8000.
- `simulator/simple_rest_server.py` removes request/body dumps and suppresses the standard HTTP handler's raw access/error text. Its replacement access record contains the method, a desk ID of the expected form when available, HTTP status and milliseconds to response headers. Vendor startup, movement and persistence diagnostics remain available.
- Desk motion, users, state manager, wire routes and payloads retain the teacher implementation. The Docker context allowlist admits just the runtime, license and fixture. The image stores the fixture at `/opt/wifi2ble/fixtures/desks_state.json`. Its active `data/` starts empty. Docker sends SIGINT on stop so worker threads join and save state.

## Reproduce the baseline

Use Docker in Linux-container mode and Python 3 (the commands use `python`). Start in the Git root containing this README. Initial setup is shared by POSIX shells and PowerShell. Run the first command once per fresh clone. It creates a random URL-safe development key in a JSON array and the same `SIMULATOR_API_KEY` in the local backend environment file. Both files are ignored and outside the `simulator` build context.

~~~sh
python tools/configure.py
docker build -f simulator/Dockerfile -t smartoffice-stage0:baseline simulator
~~~

Choose a fresh run identifier in the current terminal. Each run gets two private writable container filesystems and two ephemeral loopback ports. Existing runs can stay up.

**POSIX shell**

~~~sh
run="so-$(python -c 'import uuid; print(uuid.uuid4().hex)')"
export SMARTOFFICE_RUN="$run"
~~~

**PowerShell**

~~~powershell
$run = 'so-' + [guid]::NewGuid().ToString('N')
$env:SMARTOFFICE_RUN = $run
~~~

**Both shells** — run each command from the same terminal. Stop if a command fails. `docker cp` seeds only the newly created second container. `--mount` requires the local key file to exist.

~~~sh
docker run -d --name "$run-clean" -p 127.0.0.1::8000 --mount "type=bind,source=$PWD/.local/api_keys.json,target=/opt/wifi2ble/config/api_keys.json,readonly" smartoffice-stage0:baseline --host 0.0.0.0 --port 8000 --desks 2 --speed 1 --no-user-simulation --desk-collision-chance 0 --desk-poweroff-chance 0
docker create --name "$run-seeded" -p 127.0.0.1::8000 --mount "type=bind,source=$PWD/.local/api_keys.json,target=/opt/wifi2ble/config/api_keys.json,readonly" smartoffice-stage0:baseline
docker cp simulator/vendor/data/desks_state.json "$run-seeded:/opt/wifi2ble/data/desks_state.json"
docker start "$run-seeded"
python -m doctest -f README.md
~~~

The executable transcript below checks the isolated HTTP servers. It makes one 744 mm request on the first clean virtual desk and one out-of-range request on the second to check clamping. Run it once per fresh pair. A successful doctest exits 0 and saves the observed bodies, statuses and timing to `.local/<run>-wire.txt` with credentials replaced by labels. Repeat with a new run identifier to test another clean start.

~~~pycon
>>> import http.client, json, os, secrets, subprocess, time
>>> from pathlib import Path
>>> run = os.environ["SMARTOFFICE_RUN"]
>>> def docker(*args):
...     return subprocess.check_output(["docker", *args], stderr=subprocess.STDOUT, text=True)
>>> def port(profile):
...     return int(docker("port", run + "-" + profile, "8000/tcp").strip().rsplit(":", 1)[1])
>>> ports = {name: port(name) for name in ("clean", "seeded")}
>>> key, = json.loads(Path(".local/api_keys.json").read_text())
>>> assert ("SIMULATOR_API_KEY=" + key) in Path(".env").read_text().splitlines()
>>> wrong = secrets.token_hex(32)
>>> trace = []
>>> def request(method="GET", suffix="", *, profile="clean", token=key, payload=None):
...     path = "/api/v2/" + token + "/desks" + suffix
...     conn = http.client.HTTPConnection("127.0.0.1", ports[profile], timeout=3)
...     try:
...         conn.request(method, path, json.dumps(payload) if payload is not None else None,
...                      {"Content-Type": "application/json"})
...         response = conn.getresponse()
...         data = json.loads(response.read())
...         label = "<local>" if token == key else "<wrong>"
...         trace.append(f"{profile} {method} /api/v2/{label}/desks{suffix} -> {response.status} {json.dumps(data)}")
...         return response.status, data
...     finally:
...         conn.close()
>>> def discover(profile):
...     for attempt in range(40):
...         try:
...             return request(profile=profile)
...         except ConnectionError:
...             if attempt == 39:
...                 raise
...             time.sleep(0.25)
>>> first, second = "cd:fb:1a:53:fb:e6", "ee:62:5b:b8:73:1d"
>>> assert discover("clean") == (200, [first, second])
>>> status, desk = request(suffix="/" + first)
>>> assert status == 200 and set(desk) == {"config", "state", "usage", "lastErrors"}
>>> assert desk["state"]["position_mm"] == 680 and desk["state"]["speed_mms"] == 0
>>> assert desk["state"]["status"] == "Normal" and not desk["state"]["isAntiCollision"]
>>> assert {"time_s": 120, "errorCode": 93} in desk["lastErrors"]
>>> start = time.monotonic()
>>> assert request("PUT", "/" + first + "/state", payload={"position_mm": 744}) == (200, {"position_mm": 744})
>>> while time.monotonic() - start < 10:
...     status, state = request(suffix="/" + first + "/state")
...     assert status == 200
...     if (state["position_mm"], state["speed_mms"]) == (744, 0):
...         break
...     time.sleep(0.25)
... else:
...     raise AssertionError("Desk did not settle at 744 mm within 10 seconds")
>>> trace.append(f"settled after {time.monotonic() - start:.2f} s")
>>> assert request(suffix="/00:00:00:00:00:00")[0] == 404
>>> assert request(token=wrong)[0] == 401
>>> assert request("POST")[0] == 405
>>> assert request("PUT", "/" + second + "/state", payload={"position_mm": 1500}) == (200, {"position_mm": 1320})
>>> fixture = json.loads(Path("simulator/vendor/data/desks_state.json").read_text())
>>> stored = {k: v["desk_data"] for k, v in fixture.items() if isinstance(v, dict)}
>>> collision = "ce:38:a6:30:af:1d"
>>> assert len(stored) == 7
>>> assert [k for k, v in stored.items() if v["state"]["isAntiCollision"]] == [collision]
>>> assert stored[collision]["state"]["status"] == "Collision"
>>> status, online = discover("seeded")
>>> assert status == 200 and set(online) <= stored.keys()
>>> trace.append(f"seeded stored={sorted(stored)} online={online} collision={collision}")
>>> for profile in ports:
...     logs = docker("logs", run + "-" + profile)
...     assert all(value not in logs for value in (key, wrong, "/api/v2/"))
...     assert "status=200" in logs
...     if profile == "clean":
...         assert "status=401" in logs and "desk=" + first + " status=200 elapsed_ms=" in logs
>>> _ = Path(".local", run + "-wire.txt").write_text("\n".join(trace) + "\n", encoding="utf-8")

~~~

**Graceful shutdown and saved settings** — both shells. Keep the same `run` variable. The two copied JSON files are private run outputs. Check for the expected printed pairs `clean (1, 0.0, 0.0)` and `seeded (60, 0.03, 0.03)`. Docker reports exit code 0 for each container. Once the files are saved, the last command removes only this pair of stopped containers.

~~~sh
docker stop --timeout 15 "$run-clean" "$run-seeded"
docker inspect --format '{{.State.ExitCode}}' "$run-clean" "$run-seeded"
docker cp "$run-clean:/opt/wifi2ble/data/desks_state.json" ".local/$run-clean.json"
docker cp "$run-seeded:/opt/wifi2ble/data/desks_state.json" ".local/$run-seeded.json"
python -c "
import json, os
from pathlib import Path
fields = ('simulation_speed', 'collision_chance', 'poweroff_chance')
for profile, expected in [('clean', (1, 0, 0)), ('seeded', (60, .03, .03))]:
    path = Path('.local', os.environ['SMARTOFFICE_RUN'] + '-' + profile + '.json')
    state = json.loads(path.read_text())
    actual = tuple(state[field] for field in fields)
    print(profile, actual)
    assert actual == expected
"
docker rm "$run-clean" "$run-seeded"
~~~

## Recorded software evidence · 2 December 2026

Starting revision `4d897aade1931521c9b3e392a2ffef2f1aa015bb`. Review covers the Stage 0 working tree. Docker Engine 29.7.2 built the image with CPython 3.13.7. The HTTP and persistence checks passed twice with independent data. A fresh container inspection verified empty active data and config directories and fixture SHA-256 `081dba7f44b365b0e19affa0914ab4dc1180182de0e354465a6e1e26b781122b`.

First run, redacted wire transcript (repeated identical polls omitted):

~~~text
GET /api/v2/<local>/desks -> 200 ["cd:fb:1a:53:fb:e6","ee:62:5b:b8:73:1d"]
GET /api/v2/<local>/desks/cd:fb:1a:53:fb:e6 -> 200
{"config":{"name":"DESK 4486","manufacturer":"Desk-O-Matic Co."},"state":{"position_mm":680,"speed_mms":0,"status":"Normal","isPositionLost":false,"isOverloadProtectionUp":false,"isOverloadProtectionDown":false,"isAntiCollision":false},"usage":{"activationsCounter":25,"sitStandCounter":1},"lastErrors":[{"time_s":120,"errorCode":93}]}
PUT .../cd:fb:1a:53:fb:e6/state {"position_mm":744} -> 200 {"position_mm":744}
GET .../cd:fb:1a:53:fb:e6/state -> 200   position_mm/speed_mms: 680/0, 712/32, 744/32, 744/0
Time from PUT to observed 744/0: 2.34 s (repeat: 2.35 s)
GET .../00:00:00:00:00:00 -> 404 {"error":"Desk not found"}
GET /api/v2/<wrong>/desks -> 401 {"error":"Unauthorized"}
POST /api/v2/<local>/desks -> 405 {"error":"Method Not Allowed"}
PUT .../ee:62:5b:b8:73:1d/state {"position_mm":1500} -> 200 {"position_mm":1320}
~~~

- Both seeded runs loaded a separate copy of the seven-desk fixture. Discovery reported six online on the first run and seven on the second. The stored collision was `ce:38:a6:30:af:1d`, `1234 mm`, `status="Collision"`, `isAntiCollision=true`. The missing online ID in the first run was `91:17:a4:3b:f4:4d`.
- All four containers exited 0 after SIGINT. Saved clean settings were `(1, 0.0, 0.0)` and seeded settings were `(60, 0.03, 0.03)`. Captured stdout/stderr contained successful and denied requests, zero occurrences of either test key and zero raw vendor URL paths.
- Native Windows Python 3.13.7 also served the two default desks on loopback with `--host` omitted. GET on `/lastErrors` returned an array despite the vendor OpenAPI's generic category object schema. A malformed route returned 400, DELETE and PATCH returned 405, and the base handler returned 501 for HEAD. The DEBUG capture contained neither the request key nor a raw vendor path.
- All seven unmodified vendor files matched the ZIP byte for byte, including the MIT license and fixture. The nine-file vendor inventory contained no nested repository or bundled config. The publishable files passed a scan for the ZIP's demo keys and the generated local key.
- The installed Raspberry Pi SDK's stock blink example compiled for `pico_w` and produced `blink.uf2` (522,752 bytes) in a temporary build. The laptop also served `/probe.txt` on its own interface at port 8000 and read the expected marker over HTTP. Physical observations are recorded separately below.

## Stage 0 physical evidence

The original Stage 0 LAN probe and direct board-to-host Wi-Fi HTTP test were never witnessed. The team's USB transport decision supersedes that path. Current wiring, USB setup and observations appear above. The PicoBricks revision marking is still unrecorded.
