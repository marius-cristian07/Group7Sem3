# SmartOffice · Group 7

A dashboard for a small office of height-adjustable desks. Employees claim a desk, set sitting and standing
heights and get a reminder after sitting too long. Managers move groups of desks and schedule cleaning windows
that raise every desk and return it afterwards. Every move is announced first on a shared Raspberry Pi Pico W
(PicoBricks, red LED and buzzer) and on the dashboard, and can be cancelled for 10 seconds.

It runs with Docker Compose: a FastAPI backend with PostgreSQL, a React (Vite) dashboard, the supplied
WiFi2BLE desk simulator (7 desks) and, in mock mode, a simulated Pico.

## Quick start (fresh clone)

You need Git and Docker with Compose. No setup step and no `.env` are needed.

```
git clone https://github.com/marius-cristian07/Group7Sem3.git
cd Group7Sem3
docker compose --profile mock up --build
```

Open http://localhost:5173 and sign in with a demo account:

| Role | Email | Password |
|---|---|---|
| Manager | `manager@smartoffice.test` | `demo-manager-password` |
| Employee | `alex@smartoffice.test` | `demo-alex-password` |
| Employee | `sam@smartoffice.test` | `demo-sam-password` |

The backend applies its migration and creates the demo accounts at startup. To press the simulated Pico's
button, run `docker compose attach mock-pico` and type `short` (cancel or acknowledge) or `long` (snooze),
then Enter. Detach with Ctrl-P, Ctrl-Q.

Stop with Ctrl-C, or `docker compose --profile mock down`. That keeps the database; add `--volumes` only if
you want to delete it.

**Settings.** Every setting has a development default in `compose.yaml`. To change one (ports, the Pico),
copy `.env.example` to `.env` and edit it. The committed secrets are for local demos only: with
`ENV=production` the backend refuses to start until `APP_SECRET` and `PICO_TOKEN` are replaced.

**Accounts.** The database migration creates the three demo accounts above. Passwords are stored as plain
text in the `users.password` column on purpose: this is a local demo, not for production.

## Testing with desk errors

The simulator can make desks collide and switch off. Both are off by default. To turn them on, add to `.env`:

```
SIMULATOR_COLLISION_CHANCE=10
SIMULATOR_POWEROFF_CHANCE=5
```

then start as usual with `docker compose --profile mock up --build`. Set both back to `0` (or delete the lines)
and start again to turn them off.

- **Collision** (percent, checked every second a desk moves): the desk stops where it is and shows *Error*. It
  appears in the manager's Error history. The app will not move a desk in error, so it stays blocked until you
  reset the simulator: `docker compose up -d --force-recreate simulator`. The same seven desks come back at
  680 mm, and older errors are marked "before the desk was last reset".
- **Power-off** (percent, checked every 5 s): one random desk disappears for 5 to 120 minutes and shows
  *offline*. Resetting the simulator brings it back too.

## Running the tests

```
docker compose -p smartoffice-test --profile test run --rm --build tests
docker compose -p smartoffice-test --profile test run --rm --build frontend-tests
```

The first runs the API and unit tests (`tests/api`, `tests/unit`) against their own throwaway PostgreSQL, with
a fake desk simulator, a fake Pico and a controllable clock. The second runs the dashboard's Vitest tests. Both
run in containers, so they work the same on Windows, macOS and Linux, and next to a running app. CI
(`.github/workflows/ci.yml`) runs the same commands, then starts the app and runs `alembic check`.

An opt-in smoke test checks a running stack end to end: with `docker compose --profile mock up -d --build --wait`
running, `docker compose --profile test run --rm --no-deps tests python -m pytest -m stack /tests/stack` signs in
as the demo manager and employee and moves one desk on the simulator through the warning and countdown.

Tests have plain-language names and a Given/When/Then shape, one behaviour each.

## Physical mode (the PicoBricks board over USB)

The board connects to the laptop by its own micro-USB cable; `tools/usb_bridge.py` relays between its USB
serial port and the backend.

1. In `.env`, set `PICO_MODE=physical`. `PICO_DEVICE_ID` must match the ID built into the firmware (default
   `picobricks`). For anything beyond a local demo, set a private `PICO_TOKEN` too.
2. Start the app without the mock: `docker compose up -d --build`
3. Install the bridge's one dependency (once, ideally in a virtual environment):
   `python -m pip install -r tools/requirements.txt`
4. Start the bridge and leave it running: `python tools/usb_bridge.py`

The bridge prints the dashboard URL, reconnects by itself when the board is unplugged and plugged back in,
and refuses to start a second copy. It finds the Pico's USB port automatically (USB ID 2E8A:000A). With more
than one board attached, list the ports with `python -m serial.tools.list_ports -v` and pass `--port COM10`
(or `/dev/ttyACM0`), or set `PICO_SERIAL_PORT` in `.env`.

On the board, a red flash with the buzzer is a movement warning: tap GP10 to cancel. A flashing yellow pixel
(GP6) is a sitting reminder: tap to acknowledge, hold for a second to snooze.

## Building and flashing the firmware

Only needed for a new board or a firmware change. The firmware is in `embedded/` (C++, Pico SDK).

```
python embedded/build.py
```

It writes the device ID from `PICO_DEVICE_ID` into `.local/pico_local.h` and builds
`.local/firmware/smartoffice.uf2`. It expects the Pico SDK 2.3.1 and Arm toolchain 15_2_Rel1 under
`~/.pico-sdk` (as installed by the VS Code Raspberry Pi Pico extension), or set `PICO_SDK_PATH` and
`PICO_TOOLCHAIN_PATH`. cmake and ninja come from `~/.pico-sdk` if present, otherwise from `PATH`.

To flash, hold BOOTSEL while plugging in the board's USB cable and copy `smartoffice.uf2` to the RPI-RP2
drive. With a CMSIS-DAP debug probe you can use OpenOCD instead:

```
openocd -s <openocd>/scripts -f interface/cmsis-dap.cfg -f target/rp2040.cfg -c "adapter speed 1000" -c "program .local/firmware/smartoffice.elf verify reset exit"
```

The ID is compiled in, so changing `PICO_DEVICE_ID` means rebuilding and reflashing. The token stays on the
laptop. `python embedded/bench.py` builds the hardware bring-up bench and loads it into RAM through the probe.

## Upgrading from `main`

- **New database volume.** The seven old migrations are replaced by one, and the database lives in the new
  `smartoffice_db` volume. The old `postgres_data` volume is left untouched and is not read: the app starts empty
  and creates the demo accounts again. Don't run `down --volumes` unless you mean to delete the data.
- **No setup scripts.** `tools/configure.py`, `tools/provision_device.py`, `backend/seed_demo.py`,
  `src/device_admin.py` and every `.ps1` script are gone; use the commands above.
- **`.env` is optional.** An existing `.env` keeps working; anything it leaves out takes the default. For the board
  add `PICO_MODE=physical`: the default `PICO_DEVICE_ID=picobricks` matches boards flashed before, so no reflash is
  needed. The old settings files (`.local/physical.json`, `mock.json`, `api_keys.json`) are no longer read.
- **Plain-text passwords, fixed demo accounts.** The first migration now creates the demo accounts with the
  passwords above and stores passwords as plain text (`users.password`). The `DEMO_*` settings and the startup
  seeding step are gone; delete any `DEMO_*` lines from your `.env`. A database created before this change still
  has the old `password_hash` column: recreate it with `docker compose --profile mock down --volumes` (this deletes
  its data) and start again.
- **The simulator always starts the same seven desks** (`simulator/start.py` fixes its random seed), so restarting it
  no longer adds new desks. A database from before keeps the old random desks as *offline* tiles; recreate it to
  remove them. Desk errors are off unless `SIMULATOR_COLLISION_CHANCE` / `SIMULATOR_POWEROFF_CHANCE` are set.
- **`DELETE /api/schedules/{id}` now deletes the schedule.** It used to only disable it; disable one with
  `PUT /api/schedules/{id}` and `"active": false`. Runs of a deleted schedule stay in Recent moves.
- **Removed from the API:** `GET /api/desks/{id}/history` (reading history is no longer stored), diagnostic events,
  and the unused desk fields `available`, `baseline_posture`, `last_discovered_at`, `manufacturer` and `zone`.

## Project layout

| Path | What it is |
|---|---|
| `backend/src/api` | HTTP routes (FastAPI) |
| `backend/src/services` | Monitoring, desk control (the move state machine), scheduling, reminders, accounts, the Pico |
| `backend/src/repositories` | PostgreSQL access (SQLAlchemy); all models in `models.py` |
| `backend/migrations` | Alembic; one baseline migration |
| `frontend/src` | The React dashboard |
| `tests/api`, `tests/unit` | The test suite; `tests/conftest.py` holds the fakes |
| `tools/usb_bridge.py`, `tools/mock-pico` | The USB bridge (physical mode) and the simulated Pico (mock mode) |
| `embedded/` | Pico W firmware and its build scripts |
| `simulator/` | The supplied desk simulator (`vendor/` is not edited) |
