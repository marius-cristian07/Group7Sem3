# SmartOffice evidence

These acceptance, handover and evidence records were moved verbatim from README.md.

## Stage 8 acceptance and handover · 3 December 2026

The Stage 7 checkpoint is `3ed8149`. Its review matched the recorded 37-test PostgreSQL/integration run, two-leg restart trace and physical cancellations to the Stage 7 implementation. The hosted job for the ten-second window and manager selection passed on `c529e38`. [GitHub Actions run 47133542909](https://github.com/marius-cristian07/Group7Sem3/actions/runs/47133542909)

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

## Stage 7 group movement and scheduled cleaning

### Physical group cancellation record

The Stage 6 review checkpoint is `caec6c5`. Its isolated Chrome gate exercised the two-to-seven desk fixture and restart. During the Stage 7 seven-desk demonstration, run `9f8ddaed-4cb0-44e6-b6b2-460c0b186bd0` created warning operation `8f7b5f4b-fb4c-4c98-911b-c0d066544d50`. The real Pico reported delivery at 22:34:10.759278 UTC and the visible manager dashboard at 22:34:11.624400 UTC. GP10 returned cancel on Pico event `53a6decf-6864-4b71-8c2b-14d51ee17a58` at 22:34:12.669363 UTC, before the 22:34:26.624400 UTC deadline. All seven desk commands recorded `cancelled / device_cancel`. The simulator log showed zero additional movement PUTs.

On the repeat through the manager group form, operation `1dde6f34-4184-4a1d-badb-b21e4b70e615` again ended with seven device cancellations and zero simulator PUTs. The operator observed the red LED flashing and heard the buzzer sounding with it before tapping GP10.

### Stage 7 software acceptance

All 27 backend unit tests, 37 integration tests, nine React tests and eight USB bridge tests passed locally. The React production build passed.

- Chrome and the teacher simulator exercised **Run now** with seven desks and the supplied mock emulating the shared board in an isolated database. Seven raises settled at 1150 mm and seven returns settled at 720 mm. The two legs had four distinct audience event IDs and exactly 14 movement PUTs. In the final run the backend process restarted between legs. The original run and raise operation survived, the mock reconnected through the stable frontend proxy, and the earliest dispatch reservations followed the later receipt by 15.014 seconds for raising and 15.046 seconds for returning. Reproduce from the configured repo and Playwright environment with `python tests/integration/cleaning_browser_gate.py`.
- PostgreSQL tests with a controlled clock exercised all and zone scope, concurrent requests, duplicate scheduler ticks, overlapping individual and group warnings, missing dashboard receipts, lost USB leases, user changes, and per-desk cancellation. The return excluded a previously cancelled raise, a desk moved away and back and a desk claimed and released. Replaying a raise event during the return failed, and cancelling the correct return event sent zero return PUTs. Faulted and offline desks retained their own results.
- Restart testing exposed a false return exclusion when a polling gap contained a stale marker. The regression now checks the simulator counters at the settled raise and after recovery. In a separate run with the mock disconnected at return time, all seven returns were blocked before dispatch.
- The populated 006-to-007 migration preserved historical data. Alembic reported head 007 and no drift. Making a Stage 7 table unavailable and stopping PostgreSQL each produced liveness 200 and readiness 503. Both checks returned 200 after recovery.
- Chrome verified the manager's zone schedule, Run now and all-desk action, individual employee movement, outage, disappearance, collision recovery and persisted data after restart. Ten source-to-render updates took 0.221 to 1.286 seconds. The Stage 0 HTTP doctest settled in 2.32 seconds. Both isolated simulator profiles exited 0 with the expected settings. The original fixture checksum matched.
- The [hosted Stage 7 suite](https://github.com/marius-cristian07/Group7Sem3/actions/runs/47133542909) passed on `c529e38` with the ten-second window and manager desk selection. Independent team review is pending. Group USB loss was tested by withholding device evidence. The Stage 6 hardware record below covers an actual cable disconnection. The physical button result above and the two-leg mock result are separate observations.

## Stage 6 · Individual desk movement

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

## Stage 5 · Sitting reminders and the USB Pico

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

**Checkpoint review.** Console heartbeat and receipt requests now time out after two seconds so a stalled request can be retried. Five frontend tests and the production build passed. Chrome withheld delivery while hidden and received HTTP 200 after visible rendering.

**Software results.** Alembic reported revision 004 without drift. A populated migration preserved desks, observations, errors, users, sessions and claims. 27 backend tests, five frontend tests, six database-backed integration tests and the Vite build passed. The mock process activated yellow and warning outputs in priority order, came back online with the same warning after its lease expired, preserved the delivery timestamp and recorded cancel, snooze and acknowledge. The diagnostic project's simulator recorded zero PUTs. Chrome's controlled hidden-document check withheld the receipt and visible rendering received HTTP 200. Ten measured updates took 1.003–1.206 seconds. The outage, disappearance, replay and restart regression and the isolated Stage 0 HTTP and fixture checks passed.

**Physical evidence.** The network firmware compiled into a 780,288-byte UF2 in the compile check. OpenOCD detected both cores via the Debug Probe and loaded 8,992 bytes of test code into RAM. The running board reported seven completed GP10 presses at the first counter check. The team observed the yellow light on a tap, then yellow going out and an audible buzzer on the next tap. At this checkpoint the direct Wi-Fi firmware flash and physical HTTP delivery were unverified. The subsequent USB transport checks are recorded in Stage 5. Hosted CI and team review are pending.

## Stage 3 · Identity and ownership

### Local acceptance record · 2 December 2026

- **Stage 2 checkpoint** `f76f6cc`. Review corrected the freshness clock used when a successful discovery reports a missing desk. Stale and offline transitions now share the discovery time reference. Before checkpointing, 16 backend, four frontend and three integration tests passed. Alembic reported no drift. All 50 Git-eligible files passed the local and bundled credential scan.
- **Upgrade**. An existing two-desk revision-002 database upgraded to `003 (head)`. A separate automated migration test compared every field in five desks, five readings and five dated errors before and after revision 003, and checked that the three identity tables started empty. Revision 001 to 002 remained covered. Alembic reported no schema drift.
- **Stage 3 gate**. 27 backend tests, four React tests and five database-backed integration tests passed. The Vite production build passed. Both claim races yielded one 200 and one 409. Direct inserts independently confirmed each partial unique index. Repeated claims kept the original ID, changed ownership received a new ID, and a repeated release was denied. Reseeding preserved all three IDs, hashes and the saved preferences.
- **Access and interpretation**. Anonymous, expired, malformed and revoked sessions returned 401. Wrong, missing and cross-session CSRF tokens, an invalid origin, employee access to manager errors and a nonowner release returned 403. The API picked up a changed role from the database. Validation rejected out-of-range and reversed heights, fractional or nonpositive minutes, missing fields and supplied identity fields. Replaying a valid preference update preserved its interval boundary. The isolated simulator log contained 1,115 GETs and zero PUTs during the API tests. HTTPS cookie behavior was checked at the ASGI boundary.
- **Chrome and monitoring**. Sign-in, claim, save, reload, release, reclaim and sign-out passed through the UI. A changed midpoint classified a claimed desk as standing while its stored baseline stayed seated. A claimed desk kept its owner while offline and on return. A full Compose down/up preserved the current claim, preferences, a separate signed-in session, the offline history row and first-observed errors. Ten changes from the isolated vendor test harness reached the visible floor in **0.984, 1.021, 1.067, 1.065, 1.062, 1.085, 1.100, 1.098, 1.129 and 1.149 seconds** against the three-second target. The test waits for a stationary reading before asserting posture. Collision recovery retained ten distinct errors through replay.
- **Earlier regressions**. Simulator outage retained both stale heights and exact observation times. Reducing the fixture from seven desks to two retained five offline identities. Missing ownership storage and a stopped database each produced readiness 503 and liveness 200, with both returning 200 on recovery. The Stage 0 HTTP doctest settled in 2.34 seconds. Both simulator profiles exited 0 with their expected settings. The shipped fixture passed its checksum check. Git exclusions covered local configuration, snapshots, dependencies, builds and caches. Scans of the 59 Git-eligible files and service logs found no configured credentials.
- **External evidence**. Hosted CI and independent team review are pending. The group accepted its prior physical Pico W experience. This stage added no board measurements or board-to-laptop network trace.

## Stage 2 · Fleet monitoring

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

### Stage 1 acceptance record · 2 December 2026

The Stage 0 checkpoint is `f4937a0`. The commands above ran from a fresh local Git checkout of the Stage 1 candidate, with generated credentials, an empty project-specific PostgreSQL volume and cached base images. The separate review stack used the default ports throughout testing.

- **Startup and migration.** Compose 5.4.0 validated the configuration. Build plus startup to four healthy services took **43.81 seconds**. Alembic reported `001 (head)` and `alembic check` found no schema changes. The six backend tests and one cross-service test passed. The frontend production build passed.
- **Visible reading.** In the disposable project, the test client running inside the backend discovered two IDs and moved the first virtual desk from 680 to 744 mm. The vendor reported 744 mm at zero speed. PostgreSQL, the desk API and headless Chrome 158 all reported **744 mm** for `cd:fb:1a:53:fb:e6`. The browser's observation at `2026-12-02T18:42:30.305175Z` matched a history row at that exact timestamp.
- **Outage and persistence.** After stopping the simulator and reloading Chrome, the page showed “Monitoring interrupted” and the final saved **744 mm** at `2026-12-02T18:42:32.333173Z`. Liveness and readiness both returned 200. After Compose down/up, PostgreSQL still had **24 readings**, latest row ID 24, the same latest timestamp and revision 001. When polling resumed, the recreated clean simulator reported 680 mm and the earlier 744 mm reading remained queryable.
- **Empty and unavailable database.** A separate empty database with the simulator absent returned HTTP 200 with `items: []` and degraded monitoring. Temporarily removing a required table from the test schema made readiness return 503. Stopping that database also returned readiness 503. Liveness remained 200 in both cases.
- **Stage 0 regression.** The README doctest passed on new clean and seeded containers. The clean desk settled at 744 mm in 2.87 seconds. The seeded run returned seven online and the stored collision. Both shutdowns exited 0 and saved the expected independent settings. The captured Stage 1 service logs also passed a scan for local secret values and raw vendor paths.
- **Versions.** PostgreSQL 17.9, CPython 3.13.7, FastAPI 0.121.3, SQLAlchemy 2.0.45, Alembic 1.17.2, psycopg 3.2.12, HTTPX 0.28.1 and Uvicorn 0.38.0. Frontend used Node 22.16.0, npm 10.9.2, React 19.2.0 and Vite 7.3.8. `pip check` passed and npm reported zero known vulnerabilities for the resolved frontend dependencies during the build.

The CI commands passed locally. A hosted GitHub Actions run and independent team review remain unverified. The group accepted prior Pico use for this stage. No new board measurements were taken.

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
