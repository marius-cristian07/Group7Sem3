"""Run the actual monitoring, account and device services against a private PostgreSQL schema."""
import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from src.config import database_url
from src.integrations.wifi2ble_client import Snapshot
from src.repositories.accounts import AccountRepository
from src.repositories.desks import DeskRepository
from src.repositories.events import EventRepository
from src.repositories.models import Base, Event, Reminder, SittingEpisode, User
from src.services.accounts import AccountError, Accounts
from src.services.devices import Devices
from src.services.monitoring import Monitoring


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 2, tzinfo=UTC)

    def __call__(self):
        return self.now


class Source:
    seated = Snapshot("00:00:00:00:00:01", "Desk", "Course", 720, 0, "Normal",
                      False, False, False, False, 0, 0, ())
    snapshot = seated
    online = True

    async def list_desk_ids(self):
        return [self.snapshot.desk_id] if self.online else []

    async def read_desk(self, key):
        return self.snapshot


def test_sitting_clock():
    asyncio.run(isolated_gate())


async def isolated_gate():
    schema = "sitting_test_" + uuid4().hex
    admin = create_async_engine(database_url())
    engine = create_async_engine(database_url(), connect_args={"options": "-csearch_path=" + schema})
    async with admin.begin() as conn:
        await conn.execute(CreateSchema(schema))
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await exercise(async_sessionmaker(engine, expire_on_commit=False))
    finally:
        await engine.dispose()
        async with admin.begin() as conn:
            await conn.execute(DropSchema(schema, cascade=True))
        await admin.dispose()


async def exercise(sessions):
    clock, source = Clock(), Source()
    key = source.seated.desk_id
    actor = SimpleNamespace(user_id=uuid4(), role="employee")
    accounts = Accounts(AccountRepository(sessions), "clock-fixture", clock)
    devices = Devices(EventRepository(sessions), clock)

    def worker():
        return Monitoring(source, DeskRepository(sessions), clock)

    monitor = worker()
    async def tick(seconds=0):
        clock.now += timedelta(seconds=seconds)
        await monitor.poll_once()
        assert monitor.status == "online"

    async def advance(seconds):
        while seconds:
            step = min(4, seconds)
            await tick(step)
            seconds -= step

    async def events():
        return (await devices.snapshot(desk=key))["items"]

    async def history():
        async with sessions() as session:
            return (await session.execute(select(Reminder.seq, Reminder.due_at, Event.created_at.label("sent_at"), Event.response_at).join(Event, Event.reminder_id == Reminder.reminder_id).order_by(Event.created_at, Reminder.seq))).all()

    async with sessions.begin() as session:
        session.add(User(user_id=actor.user_id, email="clock@example.test", password_hash="fixture", role=actor.role))
    await tick()
    assert not (await monitor.detail(key, actor.user_id))["sitting"]
    await accounts.ownership(actor, key)
    await tick(1)
    await tick(5)
    assert (await monitor.detail(key, actor.user_id))["sitting"]["seconds"] == 5
    await advance(2694)
    assert await events() == [] and await history() == []
    monitor = worker()
    await tick(1)
    first, = await events()
    monitor = worker()
    await tick()
    await tick(1)
    same, = await events()
    assert first["event_id"] == same["event_id"]
    row, = await history()
    assert row.seq == 1 and row.due_at == row.sent_at == first["created_at"]
    for seq in (1, 2):
        event, = await events()
        eid = event["event_id"]
        await devices.respond(eid, "delivered", desk=key)
        await devices.respond(eid, "snooze", desk=key)
        responded = clock()
        await advance(599)
        assert not await events()
        await devices.respond(eid, "snooze", desk=key)
        assert (await history())[-1].response_at == responded
        monitor = worker()
        await tick(1)
        await tick()
        new, = await events()
        assert new["event_id"] != eid and len(await history()) == seq + 1
    await devices.respond(new["event_id"], "acknowledge", desk=key)
    await advance(2701)
    assert not await events() and len(await history()) == 3
    normal = await accounts.preferences(actor)
    assert normal["sit_limit_min"] == 45
    demo = normal | {"sit_limit_min": 1}
    await accounts.preferences(actor, demo)
    assert not (await monitor.detail(key, actor.user_id))["sitting"]

    for reason in ("standing", "moving", "error", "unknown", "offline", "stale", "preferences_changed", "released"):
        await tick(1)
        await advance(60)
        event, = await events()
        assert event["kind"] == "sitting_reminder"
        if reason == "stale":
            monitor = worker()
            await tick(6)
        elif reason == "released":
            await accounts.ownership(actor, key, release=True)
        elif reason == "preferences_changed":
            await accounts.preferences(actor, demo | {"sit_mm": 721})
        else:
            source.online = reason != "offline"
            source.snapshot = replace(source.seated, height_mm=1200 if reason == "standing" else 720,
                                      speed_mm_s=32 if reason == "moving" else 0,
                                      anti_collision=reason == "error",
                                      source_status="Unknown" if reason == "unknown" else "Normal")
            await tick(1)
        assert not await events()
        with pytest.raises(AccountError) as expired:
            await devices.respond(event["event_id"], "snooze", desk=key)
        assert expired.value.status == 409
        async with sessions() as session:
            episode = await session.scalar(select(SittingEpisode).join(Reminder)
                .where(Reminder.reminder_id == event["reminder_id"]))
            ended = await session.get(Event, event["event_id"])
            assert episode.end_reason == reason
            assert ended.expires_at == episode.ended_at and ended.response == "expired"
        source.online, source.snapshot = True, source.seated
    await accounts.preferences(actor, normal)
