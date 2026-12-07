# shared test setup
# every test talks to the real backend over http with a real postgres database
# only the desk simulator and the clock are fake so nothing ever sleeps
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
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

import src.config
from src.config import database_url
from src.integrations.wifi2ble_client import IntegrationError, Snapshot
from src.main import create_app

ORIGIN = "http://testserver"
SESSION_COOKIE = "smartoffice_session"
# every test person signs in with this password
PASSWORD = "correct horse battery staple"
PEOPLE = {"manager": "manager", "alex": "employee", "sam": "employee"}
DESK_IDS = [f"desk-{n}" for n in range(1, 8)]
PICO_ID = "officepico"
PICO_TOKEN = "pico-token-for-tests-only-0123456789"
# the backend reads the shared pico from the environment like it does in compose
os.environ.update(PICO_DEVICE_ID=PICO_ID, PICO_TOKEN=PICO_TOKEN)
# wednesday the second of december at ten in the morning copenhagen time
START = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


# the time the whole backend reads and tests move forward by hand
class FakeClock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def advance(self, **delta):
        self.now += timedelta(**delta)


# thrown by the fake simulator to act like the backend died mid request
class BackendCrashed(Exception):
    pass


# stands in for the desk simulator with seven seated desks
# tests change desks with set and read what was sent in moves
class FakeSimulator:

    BackendCrashed = BackendCrashed

    def __init__(self):
        self.desks = {key: Snapshot(key, f"Desk {n}", "Linak", 720, 0, "Normal",
                                    False, False, False, False, 0, 0, ())
                      for n, key in enumerate(DESK_IDS, start=1)}
        self.reachable = True
        # every desk and height the backend asked for
        self.moves = []
        # accept or lost or wrong height or a crash before or after sending
        self.reply = "accept"
        # when false the desk ignores moves until the test changes it
        self.moves_instantly = True
        self.reads = []
        self.reading = 0
        self.most_reads_at_once = 0
        # desks whose replies fail checks and desks that answer not found
        self.garbled = set()
        self.not_found = set()
        # when true every request is refused as unauthorised
        self.key_rejected = False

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
            # lets other reads start like a real network call would
            await asyncio.sleep(0)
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
            raise BackendCrashed()
        self.moves.append((desk_id, target))
        if self.reply == "crash":
            raise BackendCrashed()
        if self.moves_instantly:
            self.set(desk_id, height_mm=target, activations=self.desks[desk_id].activations + 1)
        if self.reply == "lost":
            raise IntegrationError("movement result unconfirmed")
        return target + 1 if self.reply == "wrong_height" else target


# the running backend plus every pico and dashboard connected to it
class Office:

    def __init__(self, clock, simulator):
        self.clock, self.simulator = clock, simulator
        self.connected = []

    # builds the app with the fakes and without background loops
    # after a restart the pico and dashboards reconnect at once
    async def start(self):
        self.app = create_app(source=self.simulator, clock=self.clock, background=False)
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url=ORIGIN,
                                      trust_env=False)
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

    # one pass of the desk monitor the scheduler and the move loop
    async def run_background_loops(self):
        await self.app.state.monitor.poll_once()
        await self.app.state.scheduling.tick()
        await self.app.state.control.poll_once()

    # runs the move loop but stops between reserving and sending
    # so a test can change something right in that gap
    async def dispatch_in_two_steps(self, between):
        # and before it is sent to run between there
        control = self.app.state.control
        async with control.repository.transaction() as db:
            ids = await db.active_ids()
        reserved = [key for key in ids if await control.advance(key)]
        await between()
        for key in reserved:
            await control._send_reserved(key)

    # roles have no api so this changes them in the database
    async def set_role(self, name, role):
        async with self.app.state.database.sessions.begin() as session:
            await session.execute(text("UPDATE users SET role = :role WHERE email = :email"),
                                  {"role": role, "email": f"{name}@smartoffice.test"})

    async def request(self, method, path, **kwargs):
        try:
            return await self.http.request(method, path, **kwargs)
        finally:
            # each client sends its own cookie so the shared client keeps none
            self.http.cookies.clear()

    # moves the clock forward and lets every client and loop do its work
    # one second per step or four seconds per step for long waits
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

    # a browser on the sign in page that is not signed in yet
    def browser(self, name):
        return Browser(self, f"{name}@smartoffice.test")

    async def sign_in(self, name):
        browser = self.browser(name)
        response = await browser.sign_in()
        assert response.status_code == 200, response.text
        return browser


# one persons dashboard tab calling the api the way the react app does
class Browser:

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


    # signing in and out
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


    # the warning panel of the dashboard
    async def open_dashboard(self):
        self.office.connect(self)
        self.last_heartbeat = None
        await self.every_second()

    async def close_dashboard(self):
        self.office.disconnect(self)
        await self.post("/api/events/heartbeat", {"console_id": self.console_id, "visible": False})

    # like the event panel a heartbeat every two seconds and warnings every second
    # employees confirm only warnings for their own moves
    async def every_second(self):
        now = self.office.clock()
        if self.last_heartbeat is None or now - self.last_heartbeat >= timedelta(seconds=2):
            await self.post("/api/events/heartbeat", {"console_id": self.console_id, "visible": True})
            self.last_heartbeat = now
        response = await self.get("/api/events")
        self.warnings = response.json()["items"] if response.status_code == 200 else []
        for event in self.warnings:
            if event["event_id"] in self.confirmed or (self.role != "manager" and not event["command_id"]):
                continue
            receipt = await self.post(f"/api/events/{event['event_id']}/delivered", {
                "console_id": self.console_id, "command_id": event["command_id"],
                "operation_id": event["operation_id"]})
            if receipt.status_code == 200:
                self.confirmed.add(event["event_id"])


    # desks claims and movement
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


    # group moves and cleaning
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

    # each desks state and reason for one leg of a run
    async def results(self, run_id, leg="raise"):
        return {d["desk_id"]: (d[leg]["state"], d[leg]["reason"]) for d in (await self.run(run_id))["desks"]}


# the shared pico in mock mode calling the api like the mock pico container
class Pico:

    def __init__(self, office):
        self.office = office
        self.showing = None
        self.confirmed = set()
        self.last_heartbeat = None
        # when false the board fetches warnings but never says it showed them
        self.confirms = True

    async def request(self, method, route, json=None, token=PICO_TOKEN, device_id=PICO_ID):
        return await self.office.request(method, f"/api/pico/{device_id}/{route}", json=json,
                                         headers={"Authorization": f"Bearer {token}"})

    async def plug_in(self):
        self.office.connect(self)
        self.last_heartbeat = None
        await self.every_second()

    def unplug(self):
        self.office.disconnect(self)

    # a heartbeat every two seconds and the events every second
    async def every_second(self):
        now = self.office.clock()
        if self.last_heartbeat is None or now - self.last_heartbeat >= timedelta(seconds=2):
            await self.request("POST", "heartbeat", {})
            self.last_heartbeat = now
        await self.look()

    # fetches the one event the board shows and confirms it showed it
    async def look(self):
        response = await self.request("GET", "events?first=true")
        items = response.json()["items"]
        self.showing = items[0] if items else None
        if self.confirms and self.showing and self.showing["event_id"] not in self.confirmed:
            if (await self.respond("delivered")).status_code == 200:
                self.confirmed.add(self.showing["event_id"])
        return self.showing

    async def respond(self, action):
        return await self.request("POST", "response", {"event_id": self.showing["event_id"], "action": action})

    # a short press cancels a warning or acknowledges a reminder
    async def short_press(self):
        await self.look()
        return await self.respond("cancel" if self.showing["kind"] == "movement_warning" else "acknowledge")

    # a long press snoozes a reminder and does nothing to a warning
    async def long_press(self):
        await self.look()
        if self.showing["kind"] == "movement_warning":
            return None
        return await self.respond("snooze")


@pytest.fixture
def anyio_backend():
    return "asyncio"


# the migration settings the backend itself uses
def alembic_config():
    return Config(Path(src.config.__file__).resolve().parents[1] / "alembic.ini")


# a fresh database per test worker built by running the migration
@pytest.fixture(scope="session")
def database():
    name = f"{os.environ['DB_NAME']}_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"
    server = create_engine(database_url(), poolclass=NullPool, isolation_level="AUTOCOMMIT")
    with server.connect() as sql:
        sql.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        sql.execute(text(f'CREATE DATABASE "{name}"'))
    server.dispose()
    # every app the tests build connects to this database
    os.environ["DB_NAME"] = name
    command.upgrade(alembic_config(), "head")
    engine = create_engine(database_url(), poolclass=NullPool)
    yield engine
    engine.dispose()


# empties every table then adds the three test people
@pytest.fixture
def clean_database(database):
    with database.begin() as sql:
        tables = sql.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                                  "AND tablename <> 'alembic_version'")).scalars().all()
        sql.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
        for name, role in PEOPLE.items():
            sql.execute(text("INSERT INTO users (id, email, password, role) "
                             "VALUES (:id, :email, :password, :role)"),
                        dict(id=uuid4(), email=f"{name}@smartoffice.test", password=PASSWORD, role=role))
    return database


@pytest.fixture
def migrations(database):
    return alembic_config()


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def simulator():
    return FakeSimulator()


# the backend with the pico already plugged in
# the person signed in last becomes the operator who holds the pico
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


# a free desk sitting at seven hundred twenty millimetres
@pytest.fixture
def desk():
    return DESK_IDS[1]


# a desk alex has claimed
@pytest.fixture
async def claimed_desk(alex):
    response = await alex.claim(DESK_IDS[2])
    assert response.status_code == 200, response.text
    return DESK_IDS[2]
