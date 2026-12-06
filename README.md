# SmartOffice · Group 7

Acceptance, handover and physical evidence records are in [docs/EVIDENCE.md](docs/EVIDENCE.md).

## Run the automated CI checks on Windows

Start Docker Desktop with Linux containers and open PowerShell in the repository root. With Python 3.11 or later installed, run:

~~~powershell
powershell -ExecutionPolicy Bypass -File .\tools\test-all.ps1
~~~

This tests your current files, including uncommitted changes. It creates any missing local configuration and USB test dependencies, then builds a separate mock-mode Compose project with its own simulator, PostgreSQL volume and automatically assigned local ports. You can leave the regular app running.

The command runs the USB bridge, migration, backend and integration checks, then builds and tests the frontend. A successful run removes its test project and prints **PASS: All SmartOffice CI checks passed.** A failure exits with code 1, names the failed check and prints inspection and cleanup commands if test containers were started. Browser walkthroughs, firmware builds and physical Pico observations are separate checks described below.

## Start the MVP on Windows

Install Git, Docker Desktop with Linux containers, and Python 3.11 or later. Open PowerShell in the parent directory and clone the project.

~~~powershell
git clone https://github.com/marius-cristian07/Group7Sem3.git
cd Group7Sem3
~~~

To share the project use `git archive --format=zip -o SmartOffice.zip HEAD`, so .env, .local and .vs are never included.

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

### Proposal requirement coverage

- **Read desk data, store it and show every desk.** The WiFi2BLE adapter reads discovery, configuration, state, usage and errors. The monitor saves readings in PostgreSQL and React displays seven desks at their persisted grid positions. `test_slice.py` compares the original API, database, backend and frontend proxy. The final Chrome fleet gate measured ten source-to-render updates in 0.522–0.752 seconds, retained five disappeared desks, displayed stale observations during outage and recovered with the original placement. Authenticated reading history remains available by API. The team chose to omit reading history from the dashboard.
- **Detect errors and show the manager.** Active fault flags inhibit movement. Managers can inspect dated error history. Chrome recovered from a collision with ten historical errors preserved on replay. The command suite also exercised collision after dispatch, missing telemetry, ambiguous PUTs, manager reconciliation and process death after reservation.
- **Two roles, desk claims and saved heights.** Argon2id login, signed sessions, CSRF, DB ownership constraints and personal preferences are covered by `test_identity.py`. Chrome exercised login, session restoration, claim, release, saving preferences, employee movement and logout. The employee's authenticated group POST returned 403. The manager selected one, several and all desks. Only the manager had desk checkboxes and Select all. Vitest checked empty selection, clearing all and the exact submitted ID set.
- **Determine posture, time continuous sitting and flash a yellow reminder.** The service uses fresh stationary telemetry and the claimant's height preferences. The controllable-clock suite exercised resets, repeat delivery, acknowledgement, ten-minute snooze and restart. The shared board shows the active operator's reminders. Its USB firmware flashes the GP6 pixel for half a second on and half a second off. See the real reminder IDs below.
- **Timed cleaning and return to sitting.** Scheduled occurrences and their target commands persist in PostgreSQL. `test_cleaning.py` covered duplicate ticks, missed or overdue legs, partial success, intervening desk/claim changes, overlapping warnings and operator changes. The manager's Chrome Run now test completed seven raises, restarted the backend, then completed seven eligible returns using a new warning pair. It recorded 14 simulator PUTs. Earliest dispatches were 10.236 and 10.388 seconds after the later receipt.
- **Visible and audible warnings with cancellation.** The dashboard and selected device acknowledge distinct events for the same operation. The later receipt starts the ten-second window. The command tests exercised missing receipts, hidden console, USB lease loss, stale data and cancellation racing dispatch. An ambiguous write remains inhibited for review. The manager's one-desk group request to a desk other than the mock's registration desk was cancelled with a simulated short press and zero PUTs. The hardware evidence follows.

React, USB firmware/bridge and mock are presentation clients. FastAPI validates requests and resolves identities. Monitoring, ownership, reminders, scheduling and command services make business decisions. Repositories own SQL and transactions; the vendor adapter performs the single upstream movement PUT. Inspection found no SQL construction or vendor calls in the API routes and no vendor endpoint in React. The Pico exchange uses the original event ID even when several desk commands share it. This coverage assumes one active operator and seven **simulated** desks. A real office with concurrently occupied desks would need different warning coverage.

### Repeating the handover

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

To repeat the demonstration, connect the Pico's USB data cable and start the bridge as described below. Keep the manager dashboard visible, request a target different from the current height for all seven healthy desks, and tap GP10 once as soon as the warning starts. Check every desk under **Operation results**. The optional `python tests/integration/physical_group_gate.py` opens a visible Chrome manager dashboard and checks the physical cancellation against the simulator PUT count. It attempts dashboard cancellation after six seconds if the physical response is missing.

## Stage 6 · Individual desk movement

An employee can move their actively claimed desk. A manager can select a desk on the floor plan and request a target in whole millimetres within its reported limits. Start the app and USB bridge using the Windows instructions below. Open the dashboard at `http://localhost:5173`, sign in and select the desk. Employees enter a target under **Desk movement**. Managers check the desk under **Group movement** and enter the target there. Keep your dashboard visible until dispatch. An employee can confirm a warning for their own command and active claim. A manager can control any selected desk. The physical Pico handles movement warnings for every desk, one movement at a time. In mock mode the selected simulated device provides the same shared warning coverage. Claiming a desk and saving preferences remain separate from requesting movement.

The React dashboard calls `POST /api/desks/{desk_id}/move` with `target_mm` and a UUID `client_request_id`. Replaying the same actor, desk, target and ID returns the existing command. The API layer checks the session and CSRF token. The desk-control service applies permissions, interlocks and state transitions. PostgreSQL repositories lock the command and store its events, receipts and append-only history. Only the WiFi2BLE adapter issues the simulator PUT. An already-settled target produces a recorded no-op.

- **Warning and countdown.** The mapped Pico reports delivery after activating the red LED and buzzer. The eligible visible dashboard reports delivery after rendering. Both events carry the command ID. The later valid receipt starts a full 10-second cancellation window. Missing delivery times out after 30 seconds. At dispatch, the service checks the ownership, target, flags, speed and observation timestamps again. Telemetry must be less than five seconds old. Both receiving channels need continuous six-second leases.
- **Cancel and dispatch.** Use the dashboard cancel button or tap GP10. A successful pre-dispatch cancellation guarantees zero upstream PUTs for that command. Cancellation and the conditional dispatch reservation contend for the same database row. After reservation, cancel returns HTTP 409. The USB bridge journals a captured cancellation in the local profile directory and replays its original event ID before renewing device presence. The RGB pixel shows white while a cancel is pending and magenta when the server rejects it. A press that never reaches the host cannot establish a server-side cancellation.
- **Outcome and review.** Fetch state with `GET /api/commands/{id}`. An interrupted interlock can block a known-unsent command. A collision observed after dispatch records a failure. Completion requires a healthy, zero-speed observation at the accepted height from a fetch begun after acceptance. An ambiguous PUT, abandoned reservation or lost confirmation leaves the desk inhibited. A manager can inspect the target, observations and transition history, then submit a review note with `POST /api/commands/{id}/reconcile` after two fresh matching stationary observations. Reconciliation records the reviewer and height. It sends zero PUTs.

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

## Stage 4 · Diagnostic event delivery

The original Stage 4 software checkpoint used Wi-Fi firmware. The current physical setup above uses the USB bridge. In explicitly selected mock mode, provision the mock with `python tools/provision_device.py mock mockunit ee:62:5b:b8:73:1d http://backend:8000` and start it with `docker compose --profile mock up -d mock-pico`. Use `docker compose attach mock-pico` for short/long presses. Detach with Ctrl-P then Ctrl-Q. Both device identities have separate credentials and desk bindings.

**PicoBricks wiring confirmed by the team.** The Pico W drives the active-high red LED on GP7. GP10 uses an internal pull-down with a high pressed level. The buzzer on GP20 uses 1 kHz PWM and zero duty for silence. The single GP6 WS2812 uses RP2040 PIO and RGB (255, 255, 0) for yellow. The supplied OLED is I2C0 on GP4/GP5 at 0x3C. The board revision marking has yet to be recorded.

**USB hardware check.** With the powered board and SWD Debug Probe connected, run `powershell -ExecutionPolicy Bypass -File embedded/bench.ps1`. This loads a separate program into RAM. Look for yellow on the board. A short press starts a five-second red flashing and audible warning. Another press silences it early. From idle tap once to restore yellow. Hold for at least one second and release to clear yellow. A power cycle restores the installed flash image. The probe's own status LED is separate from the GP7 output.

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
