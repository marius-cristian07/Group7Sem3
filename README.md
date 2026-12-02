# SmartOffice · Group 7

## Stage 4 · Diagnostic event delivery

**Checkpoint status: software verified; physical acceptance pending.** The USB bench observations below cover yellow, button input and audible output. The configured network flash, heartbeat, simultaneous flashing red and sound, short/long responses linked to backend event IDs, and disconnect/reconnect are pending.

Stage 3 checkpoint `4fac541` includes the revised employee desk names and the dashboard without reading history. Its release review reran 27 backend and five frontend tests. The earlier acceptance record is below.

Start the application and seed the accounts using the Stage 3 commands below. From the Git root, provision one binding per desk. These examples use the two clean demo desks and this laptop's current Wi-Fi IPv4 address. A different LAN requires the laptop's address on that network.

~~~powershell
python tools/provision_device.py physical picobricks cd:fb:1a:53:fb:e6 http://192.168.1.221:8000
python tools/provision_device.py mock mockunit ee:62:5b:b8:73:1d http://backend:8000
docker compose --profile mock up -d mock-pico
~~~

Provisioning generates separate tokens in ignored `.local/physical.json` and `.local/mock.json`. PostgreSQL stores token hashes. Repeating the same binding is safe. A conflicting desk, device or kind is refused. The mock reads its configuration through a read-only mount. To operate it interactively, run `docker compose attach mock-pico`, type `short` or `long` followed by Enter and detach with Ctrl-P then Ctrl-Q.

**PicoBricks wiring confirmed by the team.** The Pico W drives the active-high red LED on GP7. GP10 uses an internal pull-down with a high pressed level. The buzzer on GP20 uses 1 kHz PWM and zero duty for silence. The single GP6 WS2812 uses RP2040 PIO and RGB (255, 255, 0) for yellow. The supplied OLED is I2C0 on GP4/GP5 at 0x3C. The board revision marking has yet to be recorded.

**USB hardware check.** With the powered board and SWD Debug Probe connected, run `powershell -ExecutionPolicy Bypass -File embedded/bench.ps1`. This loads a separate program into RAM. Look for yellow on the board. A short press starts a five-second red flashing and audible warning. Another press silences it early. From idle tap once to restore yellow. Hold for at least one second and release to clear yellow. A power cycle restores the installed flash image. The probe's own status LED is separate from the GP7 output.

**Run the network firmware.** The Pico W joins a private 2.4 GHz WPA2 network that can reach the laptop. Enter `wifi_ssid` and `wifi_password` locally in `.local/physical.json`. USB can load and debug the program. This application's HTTP transport uses Wi-Fi. Test a laptop or phone on that LAN against `http://192.168.1.221:8000/api/health/ready`. The Pico needs access to TCP 8000 on the private network. Keep the generated header, build and UF2 local because the network build embeds the device credentials.

1. With the installed Windows Pico toolchain, run `powershell -ExecutionPolicy Bypass -File embedded/build.ps1`. The helper selects Pico SDK 2.3.1, pico_w and the installed Arm GNU 15.2.Rel1 toolchain. The UF2 is `.local/firmware/smartoffice.uf2`. A compile check with empty Wi-Fi fields can use `-CompileCheck`. Rebuild with the populated configuration before flashing for network tests.
2. To install through BOOTSEL, unplug the Pico W's USB, hold BOOTSEL as you plug it into the laptop, then release when RPI-RP2 appears. Copy the configured UF2 to that drive. Alternatively use the connected SWD probe and the following PowerShell commands to install and verify the configured ELF in flash.

   ~~~powershell
   $ocd = Join-Path $env:USERPROFILE '.pico-sdk/openocd/0.12.0+dev'
   & "$ocd/openocd.exe" -s "$ocd/scripts" -f interface/cmsis-dap.cfg -f target/rp2040.cfg -c "adapter speed 1000" -c "program .local/firmware/smartoffice.elf verify reset exit"
   ~~~
3. Run `docker compose exec -T backend python -m src.device_admin status picobricks`. A fresh UTC heartbeat and `online: true` establish that this board reached the backend. Sign in as a manager and keep the dashboard tab visible.
4. Send a two-minute reminder, then a warning to the same desk. Each command prints its event IDs. Look for yellow first, then flashing red with sound and a dashboard warning. Short-press the board during red to cancel. The still-active reminder should return. Hold the button at least one second and release to snooze it. Send another nudge and short-press to acknowledge.

   ~~~powershell
   docker compose exec -T backend python -m src.device_admin diagnostic cd:fb:1a:53:fb:e6 diagnostic_nudge 120
   docker compose exec -T backend python -m src.device_admin diagnostic cd:fb:1a:53:fb:e6 diagnostic_warning 120
   docker compose exec -T database psql -U smartoffice -d smartoffice -c "select event_id, audience, delivered_at, response, response_at from events order by created_at desc limit 10"
   ~~~
5. With a fresh warning active, disconnect board power including any auxiliary supply. Check device status after six seconds for offline. Restore power before expiry. Verify the same Pico event ID returns and its original delivery timestamp persists. Let a diagnostic expire and check the outputs clear. Hide the dashboard tab, issue another warning and check the dashboard event has no receipt until a manager renders it visibly. Record the event IDs, observed colors and sound, short/long presses, both connectivity transitions, LAN address, board revision, date and observer.

**Checkpoint review.** Console heartbeat and receipt requests now time out after two seconds so a stalled request can be retried. Five frontend tests and the production build passed. Chrome withheld delivery while hidden and received HTTP 200 after visible rendering.

**Software results.** Alembic reported revision 004 without drift. A populated migration preserved desks, observations, errors, users, sessions and claims. 27 backend tests, five frontend tests, six database-backed integration tests and the Vite build passed. The mock process activated yellow and warning outputs in priority order, came back online with the same warning after its lease expired, preserved the delivery timestamp and recorded cancel, snooze and acknowledge. The diagnostic project's simulator recorded zero PUTs. Chrome's controlled hidden-document check withheld the receipt and visible rendering received HTTP 200. Ten measured updates took 1.003–1.206 seconds. The outage, disappearance, replay and restart regression and the isolated Stage 0 HTTP and fixture checks passed.

**Physical evidence.** The network firmware compiled into a 780,288-byte UF2 in the compile check. OpenOCD detected both cores via the Debug Probe and loaded 8,992 bytes of test code into RAM. The running board reported seven completed GP10 presses at the first counter check. The team observed the yellow light on a tap, then yellow going out and an audible buzzer on the next tap. The network firmware flash, physical HTTP delivery and physical offline/reconnect gate require separate verification. Hosted CI and team review are pending.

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

**Runtime and configuration.** PostgreSQL and the simulator use internal Compose DNS. Only Vite (5173) and FastAPI (8000) publish host ports. Override `FRONTEND_PORT` and `BACKEND_PORT` for parallel projects. `.env.example` lists the database settings, simulator URL and key, application secret reserved for later stages, and optional Pico address. Credentials belong in the ignored `.env` and `.local/api_keys.json`. The backend constructs its connection URL from separate values. When entering a password with literal dollar signs in a Compose env file, enclose the value in single quotes.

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
docker run -d --name "$run-clean" -p 127.0.0.1::8000 --mount "type=bind,source=$PWD/.local/api_keys.json,target=/opt/wifi2ble/config/api_keys.json,readonly" smartoffice-stage0:baseline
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

## Physical Pico W · pending

Use the actual kit, its revision-specific course pinout, the course blink/buzzer example, and a USB data cable. The supplied materials do not include that pinout or example. Fill in the inventory as measurements are made. Record a component as missing if the kit lacks it and identify the replacement required before Stage 4.

| Item | To record from the physical kit | Status |
| --- | --- | --- |
| Pico W and accessory board | Model and revision printed on each board, course pinout filename/revision | Pending |
| Yellow output | LED type, GPIO(s) or bus/address, channel(s), active polarity, observed yellow | Pending |
| Red output | GPIO or bus/channel, active polarity, observed red flash | Pending |
| Buzzer | Part/type (active or passive), GPIO/driver, active level or PWM frequency, audible on/off | Pending |
| Button | GPIO, pull-up/down, idle and pressed levels, press/release observation | Pending |
| Toolchain | Host build used Pico SDK 2.3.1, Arm GNU Toolchain 15.2.Rel1 (GCC 15.2.1), CMake 4.3.4, Ninja 1.13.2, picotool 2.3.1 | Build passed; record versions on the flashing machine |
| Test LAN | LAN label, 2.4 GHz Wi-Fi mode, laptop and Pico IPv4, time, board HTTP status/body and laptop access line | Pending |

### 1. Verify the accessory board

1. With USB disconnected, match the board revision and header orientation to the course pinout. Trace each LED channel, buzzer and button to its GP number and ground. Record GP numbers separately from physical header numbers. For an addressable LED record its data GPIO and color order. For an RGB LED record common anode/cathode. Use the course driver's wiring and drive levels.
2. Open the **course** blink/buzzer project in its configured Pico SDK environment. Select `pico_w`. Set the example's pin definitions, polarities and buzzer drive to the verified inventory. Build the course example from its root with `cmake -S . -B build-stage0 -DPICO_BOARD=pico_w` followed by `cmake --build build-stage0`, or select its existing Pico extension build preset. Record the SDK, compiler and generated UF2 filename.
3. Hold BOOTSEL while plugging in the Pico W over USB, release it when the `RPI-RP2` drive appears, and copy the example's UF2 to that drive. After restart, use the example to flash the accessory red output, then display yellow (both red and green for an RGB LED). Record each observed color. Switch the buzzer on and off using the example's active-buzzer output or its passive-buzzer PWM setting. Record whether it starts and stops audibly.
4. Use the course button example/input diagnostic with the recorded pull configuration. Read idle, hold the button, then release it. Record all three levels and the corresponding serial output or indicator transition. Attach the observations, witness and date. The onboard LED blink build establishes host toolchain readiness only.

### 2. Verify Pico-to-laptop HTTP

1. Connect the laptop to an approved 2.4 GHz test LAN that allows peer traffic. Find its Wi-Fi adapter's IPv4 address with `ipconfig` (Windows), `ip -4 addr` (Linux), or Network settings (macOS). Substitute that numeric address for `LAPTOP_IP` below. Use an isolated directory containing only the marker file.
2. From the SmartOffice Git root run the following in a terminal and leave the server running. Allow inbound TCP 8000 on the test/private network if the laptop firewall prompts.

~~~sh
python -c "from pathlib import Path; p=Path('.local/lan-probe'); p.mkdir(parents=True,exist_ok=True); (p/'probe.txt').write_text('smartoffice-stage0-ok\n')"
python -m http.server 8000 --bind LAPTOP_IP --directory .local/lan-probe
~~~

3. In the course Pico W HTTP client example, set the Wi-Fi network and password locally, host to the laptop's numeric IPv4, port to `8000` and GET path to `/probe.txt`. Use plain HTTP for this marker. If the kit supplies only a blink example, use a local full copy of Raspberry Pi's `pico-examples` matched to your installed SDK. In `pico_w/wifi/http_client/picow_http_client.c` set `HOST` to the laptop IP and `URL_REQUEST` to `"/probe.txt"`. Set `req1.port = 8000;` before the first synchronous request. Retain its header/body print callbacks and that single request, then proceed to the result check and cleanup. Remove the example's repeat, asynchronous and TLS requests from this diagnostic copy. [Raspberry Pi HTTP client example](https://github.com/raspberrypi/pico-examples/tree/master/pico_w/wifi/http_client)
4. For the Raspberry Pi example, place `set(WIFI_SSID "your-test-SSID" CACHE STRING "")` and `set(WIFI_PASSWORD "your-test-password" CACHE STRING "")` on separate lines in a private local `wifi.cmake` outside Git. From the full examples root configure with `cmake -S . -B build-lan -DPICO_BOARD=pico_w -DPICO_STDIO_USB=1 -C /absolute/path/to/wifi.cmake`, then run `cmake --build build-lan --target picow_http_client`. Keep the resulting UF2 and CMake cache local. Flash `build-lan/pico_w/wifi/http_client/picow_http_client.uf2` via BOOTSEL. With the course example, build and flash its corresponding client target instead.
5. Open the board's USB serial console (115200 baud for the course serial monitor), reset the board, and let it join the same LAN. Capture `HTTP/1.0 200 OK` and `smartoffice-stage0-ok` at the board and `GET /probe.txt HTTP/1.x` with status 200 from the board's address at the laptop. If serial enumeration misses boot output, leave the monitor attached and repeat the request. Record the network label, both addresses, time and the two matching observations. If the LAN isolates clients, repeat on an approved non-isolated LAN. Stop the laptop server with Ctrl+C. Leave this gate pending until the board supplies the evidence.
