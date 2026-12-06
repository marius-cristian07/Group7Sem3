"""Fixtures for the SmartOffice API tests.

Every test drives the real FastAPI app over HTTP, exactly like the React dashboard
and the Pico do, against a real PostgreSQL database. Two things are fake:

* `simulator` stands in for the WiFi2BLE desk simulator: seven desks, all seated at 720 mm.
* `clock` is the time every part of the backend reads. Nothing in a test sleeps.

How time passes
    `await office.wait(seconds=10)` moves the clock forward. In each step, every
    connected client does what its real counterpart does each second (the Pico and
    every open dashboard send a heartbeat, fetch their events and confirm they showed
    any new warning), then the backend's background loops run once: desk polling,
    the cleaning scheduler and movement dispatch. Waits up to 30 seconds step one
    second at a time; longer waits step four seconds at a time.

Who is the operator
    The single shared Pico follows the most recent sign-in. The user fixtures sign in
    in the order a test lists them, so the last one listed is the operator.
    `await someone.sign_in()` makes them the operator again.

The functions marked PLUMBING reach past the API (to build the app, reset the
database, add users and register the Pico). They are the only code here that
knows about the schema or the service classes.
"""
import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

import src.config
from src.config import database_url
from src.integrations.wifi2ble_client import IntegrationError, Snapshot
from src.main import create_app
import src.services.accounts

ORIGIN = "http://testserver"
SESSION_COOKIE = "smartoffice_session"
PASSWORD = "correct horse battery staple"
PEOPLE = {"manager": "manager", "alex": "employee", "sam": "employee"}
DESK_IDS = [f"desk-{n}" for n in range(1, 8)]
PICO_ID = "officepico"
PICO_TOKEN = "pico-token-for-tests-only-0123456789"
# PLUMBING: the shared Pico's identity comes from the environment, as it does from .env in Compose.
os.environ.update(PICO_DEVICE_ID=PICO_ID, PICO_TOKEN=PICO_TOKEN)
# Argon2id at its lowest cost, so hundreds of sign-ins take milliseconds. Production keeps its own cost.
FAST_ARGON2ID = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
# Wednesday 2 December 2026, 10:00 in Copenhagen.
START = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def advance(self, **delta):
        self.now += timedelta(**delta)


class BackendCrashed(Exception):
    """Raised by the fake simulator to stand in for the backend process dying mid-request."""


class FakeSimulator:
    """The WiFi2BLE simulator. Change desks with `set`; read what the backend sent in `moves`."""

    BackendCrashed = BackendCrashed

    def __init__(self):
        self.desks = {key: Snapshot(key, f"Desk {n}", "Linak", 720, 0, "Normal",
                                    False, False, False, False, 0, 0, ())
                      for n, key in enumerate(DESK_IDS, start=1)}
        self.reachable = True
        self.moves = []              # every (desk_id, target_mm) the backend sent
        self.reply = "accept"        # "accept", "lost", "wrong_height", "crash" or "crash_before_sending"
        self.moves_instantly = True  # False: the desk ignores the move until a test changes it
        self.reads = []              # every desk_id the backend read
        self.reading = 0             # reads in progress right now
        self.most_reads_at_once = 0
        self.garbled = set()         # desks whose replies fail validation
        self.not_found = set()       # desks that are listed but answer 404
        self.key_rejected = False    # True: every request answers 401

    def set(self, desk_id, **changes):
        self.desks[desk_id] = replace(self.desks[desk_id], **changes)

    def height(self, desk_id):
        return self.desks[desk_id].height_mm

    def send_garbage(self, desk_id):
        self.garbled.add(desk_id)

    def answer_not_found(self, desk_id):
        self.not_found.add(desk_id)

    def reject_key(self):
        self.key_rejected = True

    def unplug(self, desk_id):
        self.unplugged = self.desks.pop(desk_id)

    def plug_in(self):
        self.desks[self.unplugged.desk_id] = self.unplugged

    async def list_desk_ids(self):
        if self.key_rejected:
            raise IntegrationError("simulator returned HTTP 401", 401)
        if not self.reachable:
            raise IntegrationError("simulator unavailable or invalid JSON")
        return list(self.desks)

    async def read_desk(self, desk_id):
        self.reads.append(desk_id)
        self.reading += 1
        self.most_reads_at_once = max(self.most_reads_at_once, self.reading)
        try:
            await asyncio.sleep(0)  # let other reads start, as a real network call would
            if self.key_rejected:
                raise IntegrationError("simulator returned HTTP 401", 401)
            if not self.reachable:
                raise IntegrationError("simulator unavailable or invalid JSON")
            if desk_id not in self.desks or desk_id in self.not_found:
                raise IntegrationError("simulator returned HTTP 404", 404)
            if desk_id in self.garbled:
                raise IntegrationError("invalid desk snapshot")
            return self.desks[desk_id]
        finally:
            self.reading -= 1

    async def set_target_mm(self, desk_id, target):
        if self.reply == "crash_before_sending":
            raise BackendCrashed()  # the backend died before its request reached the simulator
        self.moves.append((desk_id, target))
        if self.reply == "crash":
            raise BackendCrashed()
        if self.moves_instantly:
            self.set(desk_id, height_mm=target, activations=self.desks[desk_id].activations + 1)
        if self.reply == "lost":
            raise IntegrationError("movement result unconfirmed")
        return target + 1 if self.reply == "wrong_height" else target


class Office:
    """The running backend plus the clients connected to it."""

    def __init__(self, clock, simulator):
        self.clock, self.simulator = clock, simulator
        self.connected = []

    async def start(self):
        # PLUMBING: build the app with the fakes and no background tasks.
        self.app = create_app(source=self.simulator, clock=self.clock, background=False)
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=ORIGIN,
                                      trust_env=False)
        # After a restart, the Pico and open dashboards reconnect at once: they never stopped retrying.
        for client in list(self.connected):
            client.last_heartbeat = None
            await client.every_second()
        await self.run_background_loops()

    async def stop(self):
        await self.http.aclose()
        await self.app.state.database.engine.dispose()

    async def restart(self):
        await self.stop()
        await self.start()

    async def run_background_loops(self):
        # PLUMBING: one pass of each loop the app runs in the background.
        await self.app.state.monitor.poll_once()
        await self.app.state.scheduling.tick()
        await self.app.state.control.poll_once()

    async def dispatch_in_two_steps(self, between):
        # PLUMBING: one pass of movement dispatch, stopped after the move is reserved
        # and before it is sent, to run `between` there.
        control = self.app.state.control
        async with control.repository.transaction() as db:
            ids = await db.active_ids()
        reserved = [key for key in ids if await control.advance(key)]
        await between()
        for key in reserved:
            await control._send_reserved(key)

    async def set_role(self, name, role):
        # PLUMBING: roles are changed in the database; there is no API for it.
        async with self.app.state.database.sessions.begin() as session:
            await session.execute(text("UPDATE users SET role = :role WHERE email = :email"),
                                  {"role": role, "email": f"{name}@smartoffice.test"})

    async def request(self, method, path, **kwargs):
        try:
            return await self.http.request(method, path, **kwargs)
        finally:
            self.http.cookies.clear()  # each client sends its own cookie

    async def wait(self, seconds=0, minutes=0):
        remaining = seconds + 60 * minutes
        step = 1 if remaining <= 30 else 4
        while remaining > 0:
            tick = min(step, remaining)
            remaining -= tick
            self.clock.advance(seconds=tick)
            for client in list(self.connected):
                await client.every_second()
            await self.run_background_loops()

    def connect(self, client):
        if client not in self.connected:
            self.connected.append(client)

    def disconnect(self, client):
        if client in self.connected:
            self.connected.remove(client)

    def browser(self, name):
        """A browser on the sign-in page, not signed in yet."""
        return Browser(self, f"{name}@smartoffice.test")

    async def sign_in(self, name):
        browser = self.browser(name)
        response = await browser.sign_in()
        assert response.status_code == 200, response.text
        return browser


class Browser:
    """One person's dashboard tab, calling the API the way the React app does."""

    def __init__(self, office, email):
        self.office, self.email = office, email
        self.cookie, self.csrf, self.role, self.user_id = None, "", None, None
        self.console_id = str(uuid4())
        self.warnings = []
        self.confirmed = set()
        self.last_heartbeat = None

    async def request(self, method, path, json=None, *, origin=ORIGIN, csrf=True):
        headers = {"Origin": origin} if origin else {}
        if self.cookie:
            headers["Cookie"] = f"{SESSION_COOKIE}={self.cookie}"
        if csrf and self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        return await self.office.request(method, path, json=json, headers=headers)

    async def get(self, path):
        return await self.request("GET", path)

    async def post(self, path, json=None):
        return await self.request("POST", path, json)

    async def put(self, path, json=None):
        return await self.request("PUT", path, json)

    async def delete(self, path):
        return await self.request("DELETE", path)

    # Signing in and out

    async def sign_in(self, password=PASSWORD):
        response = await self.office.request("POST", "/api/auth/login", headers={"Origin": ORIGIN},
                                             json={"email": self.email, "password": password})
        if response.status_code == 200:
            body = response.json()
            self.cookie = response.cookies[SESSION_COOKIE]
            self.csrf, self.role, self.user_id = body["csrf_token"], body["role"], body["user_id"]
            await self.open_dashboard()
        return response

    async def sign_out(self):
        response = await self.post("/api/auth/logout")
        self.office.disconnect(self)
        return response

    # The dashboard's warning panel

    async def open_dashboard(self):
        self.office.connect(self)
        self.last_heartbeat = None
        await self.every_second()

    async def close_dashboard(self):
        self.office.disconnect(self)
        await self.post("/api/events/heartbeat", {"console_id": self.console_id, "visible": False})

    async def every_second(self):
        # Like EventPanel: a heartbeat every two seconds, the warnings every second.
        now = self.office.clock()
        if self.last_heartbeat is None or now - self.last_heartbeat >= timedelta(seconds=2):
            await self.post("/api/events/heartbeat", {"console_id": self.console_id, "visible": True})
            self.last_heartbeat = now
        response = await self.get("/api/events")
        self.warnings = response.json()["items"] if response.status_code == 200 else []
        for event in self.warnings:
            # Like EventPanel: employees confirm only their own movement warnings.
            if event["event_id"] in self.confirmed or (self.role != "manager" and not event["command_id"]):
                continue
            receipt = await self.post(f"/api/events/{event['event_id']}/delivered", {
                "console_id": self.console_id, "command_id": event["command_id"],
                "operation_id": event["operation_id"]})
            if receipt.status_code == 200:
                self.confirmed.add(event["event_id"])

    # Desks, claims and movement

    async def desks(self):
        return (await self.get("/api/desks")).json()

    async def desk(self, desk_id):
        return (await self.get(f"/api/desks/{desk_id}")).json()

    async def claim(self, desk_id):
        return await self.post(f"/api/desks/{desk_id}/claim")

    async def release(self, desk_id):
        return await self.delete(f"/api/desks/{desk_id}/claim")

    async def move(self, desk_id, target_mm, request_id=None):
        return await self.post(f"/api/desks/{desk_id}/move", {
            "target_mm": target_mm, "client_request_id": str(request_id or uuid4())})

    async def command(self, command_id):
        return (await self.get(f"/api/commands/{command_id}")).json()

    async def cancel(self, command_id):
        return await self.post(f"/api/commands/{command_id}/cancel")

    async def resolve(self, command_id, note="Checked the desk in person"):
        return await self.post(f"/api/commands/{command_id}/reconcile", {"note": note})

    async def preferences(self):
        return (await self.get("/api/users/me/preferences")).json()

    async def save_preferences(self, sit_mm=720, stand_mm=1150, sit_limit_min=45):
        return await self.put("/api/users/me/preferences", {
            "sit_mm": sit_mm, "stand_mm": stand_mm, "sit_limit_min": sit_limit_min})

    # Group moves and cleaning

    async def group_move(self, desk_ids, target_mm, request_id=None):
        scope = {"all": True} if desk_ids == "all" else {"desk_ids": list(desk_ids)}
        return await self.post("/api/group-moves", {
            "scope": scope, "target_mm": target_mm, "client_request_id": str(request_id or uuid4())})

    async def save_schedule(self, schedule_id=None, **changes):
        body = {"scope": {"all": True}, "timezone": "Europe/Copenhagen", "weekdays": [1, 2, 3, 4, 5],
                "start_local": "18:00", "end_local": "06:00", "raise_mm": 1150, "return_mm": 720,
                "active": True} | changes
        if schedule_id:
            return await self.put(f"/api/schedules/{schedule_id}", body)
        return await self.post("/api/schedules", body)

    async def run_now(self, schedule_id, request_id=None):
        return await self.post("/api/cleaning-runs", {
            "schedule_id": schedule_id, "client_request_id": str(request_id or uuid4())})

    async def run(self, run_id):
        return (await self.get(f"/api/cleaning-runs/{run_id}")).json()

    async def results(self, run_id, leg="raise"):
        """Each desk's outcome for one leg of a group move or cleaning run: {desk_id: (state, reason)}."""
        return {d["desk_id"]: (d[leg]["state"], d[leg]["reason"]) for d in (await self.run(run_id))["desks"]}


class Pico:
    """The shared office Pico in mock mode, calling /api/pico/... the way tools/mock-pico does."""

    def __init__(self, office):
        self.office = office
        self.showing = None
        self.confirmed = set()
        self.last_heartbeat = None
        self.confirms = True  # False: the board fetches warnings but never confirms showing them

    async def request(self, method, route, json=None, token=PICO_TOKEN, device_id=PICO_ID):
        return await self.office.request(method, f"/api/pico/{device_id}/{route}", json=json,
                                         headers={"Authorization": f"Bearer {token}"})

    async def plug_in(self):
        self.office.connect(self)
        self.last_heartbeat = None
        await self.every_second()

    def unplug(self):
        self.office.disconnect(self)

    async def every_second(self):
        # Like tools/mock-pico: a heartbeat every two seconds, the events every second.
        now = self.office.clock()
        if self.last_heartbeat is None or now - self.last_heartbeat >= timedelta(seconds=2):
            await self.request("POST", "heartbeat", {})
            self.last_heartbeat = now
        await self.look()

    async def look(self):
        """Fetch the one event the board shows, and confirm that it showed it."""
        response = await self.request("GET", "events?first=true")
        items = response.json()["items"]
        self.showing = items[0] if items else None
        if self.confirms and self.showing and self.showing["event_id"] not in self.confirmed:
            if (await self.respond("delivered")).status_code == 200:
                self.confirmed.add(self.showing["event_id"])
        return self.showing

    async def respond(self, action):
        return await self.request("POST", "response", {"event_id": self.showing["event_id"], "action": action})

    async def short_press(self):
        """Cancels a movement warning, or acknowledges a sitting reminder."""
        await self.look()
        return await self.respond("cancel" if self.showing["kind"] == "movement_warning" else "acknowledge")

    async def long_press(self):
        """Snoozes a sitting reminder. A movement warning ignores it."""
        await self.look()
        if self.showing["kind"] == "movement_warning":
            return None
        return await self.respond("snooze")


# Fixtures


@pytest.fixture
def anyio_backend():
    return "asyncio"


def alembic_config():
    # PLUMBING: the backend's migration settings.
    return Config(Path(src.config.__file__).resolve().parents[1] / "alembic.ini")


@pytest.fixture(scope="session")
def database():
    """A new database for this test worker, built by running every migration."""
    name = f"{os.environ['DB_NAME']}_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"
    server = create_engine(database_url(), poolclass=NullPool, isolation_level="AUTOCOMMIT")
    with server.connect() as sql:
        sql.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        sql.execute(text(f'CREATE DATABASE "{name}"'))
    server.dispose()
    os.environ["DB_NAME"] = name  # every app the tests build connects here
    command.upgrade(alembic_config(), "head")
    engine = create_engine(database_url(), poolclass=NullPool)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def password_hash():
    # PLUMBING: the app hashes a dummy password at start-up; use the cheap hasher for that too.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(src.services.accounts, "PASSWORDS", FAST_ARGON2ID)
        yield FAST_ARGON2ID.hash(PASSWORD)


@pytest.fixture
def clean_database(database, password_hash):
    # PLUMBING: empty every table, then add the three demo people.
    with database.begin() as sql:
        tables = sql.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                                  "AND tablename <> 'alembic_version'")).scalars().all()
        sql.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
        for name, role in PEOPLE.items():
            sql.execute(text("INSERT INTO users (id, email, password_hash, role) "
                             "VALUES (:id, :email, :hash, :role)"),
                        dict(id=uuid4(), email=f"{name}@smartoffice.test", hash=password_hash, role=role))
    return database


@pytest.fixture
def migrations(database):
    """Alembic, pointed at this worker's database."""
    return alembic_config()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def simulator():
    return FakeSimulator()


@pytest.fixture
async def office(clean_database, clock, simulator):
    office = Office(clock, simulator)
    await office.start()
    office.pico = Pico(office)
    await office.pico.plug_in()
    yield office
    await office.stop()


@pytest.fixture
def pico(office):
    return office.pico


@pytest.fixture
async def manager(office):
    return await office.sign_in("manager")


@pytest.fixture
async def alex(office):
    return await office.sign_in("alex")


@pytest.fixture
async def sam(office):
    return await office.sign_in("sam")


@pytest.fixture
def seed_demo_accounts(office, monkeypatch):
    """Runs the demo account seeding with the given password for demo-manager, demo-alex and demo-sam."""
    async def seed(password):
        for setting, name in (("MANAGER", "demo-manager"), ("EMPLOYEE_A", "demo-alex"), ("EMPLOYEE_B", "demo-sam")):
            monkeypatch.setenv(f"DEMO_{setting}_EMAIL", f"{name}@smartoffice.test")
            monkeypatch.setenv(f"DEMO_{setting}_PASSWORD", password)
        # PLUMBING: the seeding step the backend runs at startup (python -m src.demo).
        from src.demo import seed as seed_at_startup
        await seed_at_startup(office.app.state.database.sessions)
    return seed


@pytest.fixture
def desk():
    """An unclaimed desk, seated at 720 mm."""
    return DESK_IDS[1]


@pytest.fixture
async def claimed_desk(alex):
    """A desk that alex holds the claim on, seated at 720 mm."""
    response = await alex.claim(DESK_IDS[2])
    assert response.status_code == 200, response.text
    return DESK_IDS[2]
