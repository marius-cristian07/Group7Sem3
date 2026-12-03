"""Stage 6 interlock with PostgreSQL row locks, a controlled clock, and a recording HTTP transport."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from src.config import database_url
from src.integrations.wifi2ble_client import Wifi2BleClient
from src.repositories.schedules import Operator
from src.repositories.commands import CommandRepository
from src.repositories.desks import DeskRepository
from src.repositories.events import EventRepository
from src.repositories.models import Base, DeskClaim, LoginSession, User
from src.services.accounts import AccountError, Actor
from src.services.desk_control import DeskControl
from src.services.devices import Devices
from src.services.monitoring import Monitoring
from test_sitting_clock import Clock, Source


class Gate:
    def __init__(self, sessions, schema):
        self.sessions, self.schema = sessions, schema
        self.clock, self.source = Clock(), Source()
        self.key = self.source.snapshot.desk_id
        self.manager = Actor(uuid4(), uuid4(), "manager", "fixture")
        self.employee = Actor(uuid4(), uuid4(), "employee", "fixture")
        self.console, self.device = uuid4(), "gate"
        self.monitor = Monitoring(self.source, DeskRepository(sessions), self.clock)
        self.devices = Devices(EventRepository(sessions), self.clock)
        self.puts = []
        self.reply = "ok"
        self.http = httpx.AsyncClient(base_url="http://fixture/", transport=httpx.MockTransport(self.vendor))
        self.control = DeskControl(CommandRepository(sessions), Wifi2BleClient(self.http, "fixture"), self.clock)

    def vendor(self, request):
        assert request.method == "PUT" and request.url.path == f"/fixture/desks/{self.key}/state"
        target = json.loads(request.content)["position_mm"]
        self.puts.append(target)
        if self.reply == "lost":
            raise httpx.ReadTimeout("response lost after acceptance")
        if self.reply == "malformed":
            return httpx.Response(200, json={"position_mm":True})
        return httpx.Response(200, json={"position_mm":target + (self.reply == "mismatch")})

    async def init(self):
        async with self.sessions.begin() as s:
            for a in (self.manager,self.employee):
                s.add(User(user_id=a.user_id,email=a.role+"@test.local",password_hash="fixture",role=a.role))
                await s.flush()
                s.add(LoginSession(session_id=a.session_id,user_id=a.user_id,expires_at=self.clock()+timedelta(days=1)))
            s.add(Operator(id=1, session_id=self.manager.session_id))
        await self.monitor.poll_once()
        await self.devices.provision(self.device,self.key,"mock","fixture"*8)
        await self.fresh()

    async def fresh(self, seconds=0, *, console=True, device=True, telemetry=True):
        self.clock.now += timedelta(seconds=seconds)
        if telemetry:
            await self.monitor.poll_once()
        if device:
            await self.devices.heartbeat(self.device)
        if console:
            await self.devices.presence(self.manager,self.console,True)

    async def activate(self, actor):
        async with self.sessions.begin() as s:
            (await s.get(Operator, 1)).session_id = actor.session_id

    async def create(self, target=752, actor=None, rid=None):
        return await self.control.create(actor or self.manager,self.key,target,rid or uuid4())

    async def receipts(self, c, *, pico=True, console=True):
        if pico:
            await self.devices.respond(c["pico_event_id"],"delivered",desk=self.key,device_id=self.device)
        if console:
            await self.devices.respond(c["dashboard_event_id"],"delivered",actor=self.manager,
                                       cid=self.console,command=c["command_id"])

    async def step(self, seconds, **kw):
        for _ in range(seconds):
            await self.fresh(1, **kw)
            await self.control.poll_once()

    async def read(self,c):
        return await self.control.read(self.manager,c["command_id"])

    async def due(self,c):
        await self.receipts(c)
        await self.step(9)
        await self.fresh(1)


@asynccontextmanager
async def gate(mode="mock"):
    schema = "movement_" + uuid4().hex
    admin = create_async_engine(database_url())
    engine = create_async_engine(database_url(),connect_args={"options":"-csearch_path="+schema})
    g = Gate(async_sessionmaker(engine,expire_on_commit=False),schema)
    async with admin.begin() as c:
        await c.execute(CreateSchema(schema))
    try:
        async with engine.begin() as c:
            await c.run_sync(Base.metadata.create_all)
        with patch.dict(os.environ, PICO_MODE=mode):
            await g.init()
            yield g
    finally:
        await g.http.aclose()
        await engine.dispose()
        async with admin.begin() as c:
            await c.execute(DropSchema(schema,cascade=True))
        await admin.dispose()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_roles_idempotency_and_receipt_deadline():
    async with gate() as g:
        await g.activate(g.employee)
        with pytest.raises(AccountError, match="Claim required"):
            await g.create(actor=g.employee)
        await g.activate(g.manager)
        with pytest.raises(AccountError, match="Target out of range"):
            await g.create(1321)
        assert (await g.create(720))["state"] == "no_op"
        async with g.sessions.begin() as s:
            s.add(DeskClaim(claim_id=uuid4(),user_id=g.employee.user_id,desk_id=g.key,
                            claimed_at=g.clock(),interpretation_started_at=g.clock()))
        await g.activate(g.employee)
        rid = uuid4()
        a,b = await asyncio.gather(g.create(actor=g.employee,rid=rid),g.create(actor=g.employee,rid=rid))
        assert a == b and a["source"] == "personal"
        with pytest.raises(AccountError,match="Request id conflict"):
            await g.create(900,actor=g.employee,rid=rid)
        with pytest.raises(AccountError,match="Desk has active command"):
            await g.create(actor=g.employee)
        async with g.sessions.begin() as s:
            (await s.scalar(select(DeskClaim))).released_at=g.clock()
        await g.control.poll_once()
        assert (await g.read(a))["reason"] == "claim_changed"
        await g.activate(g.manager)
        results = await asyncio.gather(g.create(),g.create(),return_exceptions=True)
        assert sum(isinstance(c,AccountError) and c.status==409 for c in results) == 1
        c = next(c for c in results if isinstance(c,dict))
        await g.receipts(c,console=False)
        await g.step(2)
        with pytest.raises(AccountError):
            await g.devices.respond(c["dashboard_event_id"],"delivered",actor=g.manager,cid=g.console,command=uuid4())
        with pytest.raises(AccountError):
            await g.devices.respond(c["pico_event_id"],"acknowledge",desk=g.key,device_id=g.device)
        await g.receipts(c)
        deadline = (await g.read(c))["cancel_until"]
        assert deadline == g.clock()+timedelta(seconds=10)
        await g.step(9)
        await g.receipts(c)
        assert (await g.read(c))["cancel_until"] == deadline and not g.puts
        await g.step(1)
        assert g.puts == [752] and (await g.read(c))["state"]=="moving"
        with pytest.raises(AccountError, match="Too late"):
            await g.control.cancel(g.manager,c["command_id"])
        await g.control.poll_once()
        assert (await g.read(c))["state"]=="moving"
        g.source.snapshot = replace(g.source.seated,height_mm=752,speed_mm_s=32)
        await g.step(1)
        assert (await g.read(c))["state"]=="moving"
        g.source.snapshot = replace(g.source.snapshot,speed_mm_s=0)
        await g.step(1)
        completed = await g.read(c)
        assert completed["state"]=="completed" and g.puts == [752]
        assert [x["state"] for x in completed["history"]] == [
            "warning", "countdown", "dispatch_reserved", "moving", "completed"]


@pytest.mark.anyio
@pytest.mark.parametrize("case,reason", [
    ("missing_pico","receipt_timeout"), ("missing_console","receipt_timeout"),
    ("hidden","console_unavailable"), ("device","device_offline"), ("gap","stale"),
    ("reconnect","device_disconnected"), ("new_console_lease","console_unavailable"),
])
async def test_block_without_put(case,reason):
    async with gate() as g:
        c = await g.create()
        await g.receipts(c,pico=case!="missing_pico",console=case!="missing_console")
        if case.startswith("missing"):
            await g.step(30)
        elif case=="hidden":
            await g.devices.presence(g.manager,g.console,False)
        elif case in ("reconnect","new_console_lease"):
            # Worker delayed past the previous lease. Renewing it cannot revive the old receipt.
            for _ in range(6):
                await g.fresh(1,device=case!="reconnect",console=case!="new_console_lease")
            await g.fresh()
        else:
            await g.step(6,device=case!="device",telemetry=case!="gap")
        await g.control.poll_once()
        result = await g.read(c)
        assert (result["state"],result["reason"],g.puts) == ("blocked",reason,[])


@pytest.mark.anyio
@pytest.mark.parametrize("reply,reason", [("lost","unconfirmed_put"),("malformed","unconfirmed_put"),
                                          ("mismatch","target_mismatch")])
async def test_uncertain_write_and_review(reply,reason):
    async with gate() as g:
        c = await g.create()
        await g.due(c)
        g.reply = reply
        await g.control.poll_once()
        assert g.puts == [752] and (await g.read(c))["reason"]==reason
        with pytest.raises(AccountError,match="Desk has active command"):
            await g.create()
        with pytest.raises(AccountError):
            await g.control.reconcile(g.employee,c["command_id"],"review")
        with pytest.raises(AccountError):
            await g.control.reconcile(g.manager,c["command_id"],"review")
        await g.step(2)
        result = await g.control.reconcile(g.manager,c["command_id"],"Verified two stable observations at 720 mm")
        history = (await g.read(c))["history"]
        assert [x["state"] for x in history][-2:] == ["uncertain","reviewed"]
        assert history[-1]["reviewer_id"] == g.manager.user_id and history[-1]["observed_mm"] == 720
        assert result["state"]=="reviewed" and g.puts == [752]


@pytest.mark.anyio
async def test_after_dispatch_collision_and_lost_telemetry():
    async with gate() as g:
        c = await g.create()
        await g.due(c)
        await g.control.poll_once()
        g.source.snapshot=replace(g.source.seated,source_status="Collision",anti_collision=True)
        await g.step(1)
        assert (await g.read(c))["state"]=="failed" and g.puts == [752]
        g.source.snapshot=g.source.seated
        await g.fresh(1)
        c = await g.create()
        await g.due(c)
        await g.control.poll_once()
        await g.step(5,telemetry=False)
        assert (await g.read(c))["state"]=="uncertain" and g.puts == [752,752]


@pytest.mark.anyio
async def test_cancel_dispatch_races():
    async with gate() as g:
        for i in range(12):
            c = await g.create()
            await g.due(c)
            before = len(g.puts)
            cancel = g.control.cancel(g.manager,c["command_id"])
            dispatch = g.control.poll_once()
            if i%2:
                _,outcome = await asyncio.gather(dispatch,cancel,return_exceptions=True)
            else:
                outcome,_ = await asyncio.gather(cancel,dispatch,return_exceptions=True)
            result=await g.read(c)
            if isinstance(outcome,AccountError):
                assert outcome.status==409 and result["state"]=="moving" and len(g.puts)==before+1
                g.source.snapshot=replace(g.source.seated,height_mm=752)
                await g.step(1)
                g.source.snapshot=g.source.seated
                await g.fresh(1)
            else:
                assert outcome["state"]==result["state"]=="cancelled" and len(g.puts)==before


@pytest.mark.anyio
async def test_backend_killed_after_reservation(tmp_path):
    async with gate() as g:
        c=await g.create()
        await g.due(c)
        env=dict(os.environ,PGOPTIONS="-csearch_path="+g.schema, GATE_CLOCK=g.clock().isoformat(),
                 GATE_DIR=str(tmp_path), SIMULATOR_BASE_URL="http://127.0.0.1:1/")
        child=Path(__file__).with_name("reservation_worker.py")
        async def launch(mode, marker):
            process=await asyncio.create_subprocess_exec(sys.executable,str(child),mode,env=env)
            try:
                for _ in range(150):
                    if (tmp_path/marker).exists():
                        return process
                    assert process.returncode is None
                    await asyncio.sleep(.1)
                raise AssertionError("Backend did not reach " + marker)
            except BaseException:
                if process.returncode is None:
                    process.kill()
                await process.wait()
                raise
        owner=await launch("pause","reserved")
        assert (await g.read(c))["state"]=="dispatch_reserved"
        owner.kill()
        await owner.wait()
        restarted=await launch("resume","recovered")
        try:
            assert (await g.read(c))["state"]=="uncertain"
            with pytest.raises(AccountError,match="Desk has active command"):
                await g.create()
            assert not (tmp_path/"put").exists()
        finally:
            restarted.terminate()
            await restarted.wait()

@pytest.mark.anyio
async def test_reservation_rechecks_and_blocks_known_unsent():
    async with gate() as g:
        c = await g.create()
        await g.due(c)
        assert await g.control.advance(c["command_id"])
        await g.devices.presence(g.manager,g.console,False)
        await g.control._send_reserved(c["command_id"])
        result = await g.read(c)
        assert result["state"]=="blocked" and result["reserved_at"] and not g.puts


@pytest.mark.anyio
async def test_slow_inflight_read_and_settle_timeout():
    async with gate() as g:
        c = await g.create()
        await g.due(c)
        await g.control.poll_once()
        g.source.snapshot = replace(g.source.seated,height_mm=752)
        # This GET began at acceptance and returned later. A subsequent GET must confirm.
        original = g.source.read_desk
        async def slow(key):
            g.clock.now += timedelta(seconds=1)
            return await original(key)
        g.source.read_desk = slow
        await g.monitor.poll_once()
        await g.control.poll_once()
        assert (await g.read(c))["state"]=="moving"
        g.source.read_desk = original
        await g.step(1)
        assert (await g.read(c))["state"]=="completed"
        c = await g.create(720)
        await g.due(c)
        await g.control.poll_once()
        await g.step(36)
        assert (await g.read(c))["reason"]=="settle_timeout" and g.puts==[752,720]


@pytest.mark.anyio
async def test_shared_board_routes_only_the_selected_command():
    async with gate(mode="physical") as g:
        home = "00:00:00:00:00:02"
        source = Source()
        source.snapshot = replace(source.seated, desk_id=home)
        await Monitoring(source, DeskRepository(g.sessions), g.clock).poll_once()
        await g.fresh()
        await g.devices.provision("shared", home, "physical", "physical-fixture" * 3)
        await g.devices.heartbeat("shared")
        async with g.sessions.begin() as s:
            s.add(DeskClaim(claim_id=uuid4(), user_id=g.employee.user_id, desk_id=g.key,
                            claimed_at=g.clock(), interpretation_started_at=g.clock()))
        await g.activate(g.employee)
        c = await g.create(actor=g.employee)
        assert c["state"] == "warning"
        # Restore fresh telemetry on the board's provisioning desk as well.
        async with g.sessions.begin() as s:
            from src.repositories.models import Desk
            row = await s.get(Desk, home)
            row.available, row.continuity = True, "fresh"
        with pytest.raises(AccountError, match="Active user changed"):
            await g.control.create(g.manager, home, 752, uuid4())
        assert not (await g.devices.snapshot(desk=g.key, device_id=g.device))["items"]
        events = (await g.devices.snapshot(desk=home, device_id="shared"))["items"]
        assert [e["event_id"] for e in events] == [c["pico_event_id"]]
        with pytest.raises(AccountError, match="Wrong audience"):
            await g.devices.respond(c["pico_event_id"], "cancel", desk=g.key, device_id=g.device)
        await g.devices.presence(g.employee, g.console, True)
        await g.devices.respond(c["dashboard_event_id"], "delivered", actor=g.employee,
                                cid=g.console, command=c["command_id"])
        await g.devices.respond(c["pico_event_id"], "delivered", desk=home, device_id="shared")
        assert (await g.read(c))["state"] == "countdown"
        await g.devices.respond(c["pico_event_id"], "cancel", desk=home, device_id="shared")
        assert (await g.read(c))["state"] == "cancelled" and not g.puts
