"""Shared-warning cleaning legs with real PostgreSQL locks, frozen time and a recording desk adapter."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date, timedelta
from uuid import uuid4

import pytest

from src.repositories.models import Desk, DeskClaim
from src.repositories.schedules import Operator
from src.services.accounts import AccountError
from src.services.scheduling import Scheduling, window
from test_commands import gate


WINDOW = dict(scope={"all":True},start_local="01:01",end_local="01:02",timezone="Europe/Copenhagen",
              weekdays=[3],raise_mm=1150,return_mm=720,active=True)


class Fleet:
    def __init__(self,g):
        self.rows = {key:replace(g.source.seated,desk_id=key) for key in (g.key,"second","third")}
        self.puts = []

    async def list_desk_ids(self):
        return list(self.rows)

    async def read_desk(self,key):
        return self.rows[key]

    async def set_target_mm(self,key,target):
        self.puts.append((key,target))
        self.rows[key]=replace(self.rows[key],height_mm=target)
        return target


@asynccontextmanager
async def demo():
    async with gate(mode="physical") as g:
        g.fleet=Fleet(g)
        g.monitor.source=g.fleet
        g.control.adapter=g.fleet
        g.service=Scheduling(g.control)
        await g.fresh()
        await g.devices.provision("physical","second","physical","physical-fixture"*4)
        await g.devices.heartbeat("physical")
        async with g.sessions.begin() as s:
            (await s.get(Desk,"third")).zone="Other"
        yield g


async def advance(g, seconds, *, usb=True, console=True):
    for _ in range(seconds):
        await g.fresh(1,console=console)
        if usb:
            await g.devices.heartbeat("physical")
        await g.control.poll_once()


async def warn(g,run,leg,*,screen=True):
    info=await g.service.runs(g.manager,run)
    op=info["operations"][leg]
    pico=(await g.devices.snapshot(desk="second",device_id="physical"))["items"]
    board=next(e for e in pico if e["operation_id"]==op)
    dashboard=next(e for e in (await g.devices.snapshot(actor=g.manager))["items"] if e["operation_id"]==op)
    assert board["desks"]==dashboard["desks"] and board["event_id"]!=dashboard["event_id"]
    with pytest.raises(AccountError):
        await g.devices.respond(dashboard["event_id"], "delivered", actor=g.manager,
                                cid=g.console, operation=uuid4())
    with pytest.raises(AccountError):
        await g.devices.respond(board["event_id"], "delivered", desk=g.key, device_id=g.device)
    await g.devices.respond(board["event_id"],"delivered",desk="second",device_id="physical")
    if screen:
        await g.devices.respond(dashboard["event_id"],"delivered",actor=g.manager,cid=g.console,operation=op)
    return board


@pytest.mark.anyio
async def test_two_legs_restart_and_intervening_move():
    async with demo() as g:
        key=(await g.service.save(g.manager,WINDOW))["schedule_id"]
        # The scheduled tick fires exactly once after reconstruction on the same database.
        g.clock.now+=timedelta(seconds=60)
        await advance(g,1)
        await asyncio.gather(g.service.tick(), g.service.tick())
        g.service=Scheduling(g.control)
        await g.service.tick()
        runs=(await g.service.runs(g.manager))["items"]
        assert len(runs)==1
        run=runs[0]["run_id"]
        raised=await warn(g,run,"raise")
        await advance(g,16)
        assert len(g.fleet.puts)==3
        assert all(d["raise"]["state"]=="completed" for d in (await g.service.runs(g.manager,run))["desks"])
        await g.service.save(g.manager, WINDOW | {"return_mm": 800}, key)
        await g.service.save(g.manager,None,key)
        # Evict the raise reading and return to the original height. The durable
        # last activity timestamp must still disqualify this desk after restart.
        for n in range(24):
            height = 1100 if n % 2 == 0 else 1150
            g.fleet.rows["third"] = replace(g.fleet.rows["third"], height_mm=height)
            await advance(g,1)
        # A claim and release also supersede a return even with the original height restored.
        async with g.sessions.begin() as s:
            s.add(DeskClaim(claim_id=uuid4(),user_id=g.employee.user_id,desk_id="second",claimed_at=g.clock(),
                            interpretation_started_at=g.clock(),released_at=g.clock()))
        g.service=Scheduling(g.control)
        await advance(g,20)
        await g.service.tick()
        await g.service.tick()
        back=await warn(g,run,"return")
        assert back["operation_id"]!=raised["operation_id"] and back["event_id"]!=raised["event_id"]
        assert [d["desk_id"] for d in back["desks"]]==[g.key]
        await advance(g,9)
        assert len(g.fleet.puts)==3
        await advance(g,2)
        assert g.fleet.puts[-1]==(g.key,720) and len(g.fleet.puts)==4
        detail=await g.service.runs(g.manager,run)
        assert [d["return"]["reason"] for d in detail["desks"]].count("intervening_change")==2


@pytest.mark.anyio
@pytest.mark.parametrize("case",["cancel","usb","missing","switch"])
async def test_group_blocks_and_overlap(case):
    async with demo() as g:
        with pytest.raises(AccountError):
            await g.service.start(g.employee,uuid4(),group={"scope":{"all":True},"raise_mm":1100})
        group={"scope":{"desk_ids":[g.key,"second"]},"raise_mm":1100}
        rid=uuid4()
        first=await g.service.start(g.manager,rid,group=group)
        assert await g.service.start(g.manager,rid,group=group)==first
        run=first["run_id"]
        with pytest.raises(AccountError):
            await g.control.create(g.manager,"third",900,uuid4())
        overlap=await g.service.start(g.manager,uuid4(),group={"scope":{"all":True},"raise_mm":1000})
        assert all(d["raise"]["reason"]=="warning_device_busy" for d in
                   (await g.service.runs(g.manager,overlap["run_id"]))["desks"])
        event=await warn(g,run,"raise",screen=case!="missing")
        assert {d["desk_id"] for d in event["desks"]} == {g.key, "second"}
        if case=="cancel":
            for _ in range(2):
                await g.devices.respond(event["event_id"],"cancel",desk="second",device_id="physical")
        elif case=="switch":
            async with g.sessions.begin() as s:
                (await s.get(Operator,1)).session_id=g.employee.session_id
        await advance(g,31 if case=="missing" else 7,usb=case!="usb")
        expected={"cancel":"device_cancel","usb":"device_offline","missing":"receipt_timeout","switch":"active_user_changed"}
        assert all(d["raise"]["reason"]==expected[case] for d in (await g.service.runs(g.manager,run))["desks"])
        assert not g.fleet.puts


@pytest.mark.anyio
async def test_partial_run_now_and_missed_occurrence():
    async with demo() as g:
        g.fleet.rows["second"]=replace(g.fleet.rows["second"],anti_collision=True)
        del g.fleet.rows["third"]
        await advance(g,1)
        key=(await g.service.save(g.manager,WINDOW))["schedule_id"]
        token=uuid4()
        first=await g.service.start(g.manager,token,schedule_id=key)
        assert await g.service.start(g.manager,token,schedule_id=key)==first
        run=first["run_id"]
        await warn(g,run,"raise")
        await advance(g,16)
        assert g.fleet.puts==[(g.key,1150)]
        result=await g.service.runs(g.manager,run)
        assert sorted(d["raise"]["state"] for d in result["desks"])==["blocked","blocked","completed"]
        g.clock.now+=timedelta(minutes=3)
        await g.service.tick()
        assert (await g.service.runs(g.manager,run))["reason"]=="return_decision_required"
        assert any(r["reason"]=="missed_raise" for r in (await g.service.runs(g.manager))["items"])
        assert len(g.fleet.puts)==1
        await g.service.decide_return(g.manager,run)
        await g.service.decide_return(g.manager,run)
        assert len(g.fleet.puts)==1


@pytest.mark.anyio
async def test_cancel_one_raise_and_require_new_return_decision_after_restart():
    async with demo() as g:
        schedule = await g.service.save(g.manager, WINDOW | {"active": False})
        run = (await g.service.start(g.manager, uuid4(), schedule_id=schedule["schedule_id"]))["run_id"]
        await warn(g, run, "raise")
        detail = await g.service.runs(g.manager, run)
        skipped = next(d for d in detail["desks"] if d["desk_id"] == "second")
        await g.control.cancel(g.manager, skipped["raise"]["command_id"])
        await advance(g, 16)
        assert sorted(g.fleet.puts) == sorted([(g.key, 1150), ("third", 1150)])
        await advance(g, int((detail["return_at"] - g.clock()).total_seconds()) + 1)
        g.service = Scheduling(g.control)
        await g.service.tick()
        assert (await g.service.runs(g.manager, run))["reason"] == "return_decision_required"
        await advance(g, 1)
        await g.service.decide_return(g.manager, run)
        event = await warn(g, run, "return")
        assert {d["desk_id"] for d in event["desks"]} == {g.key, "third"}
        await advance(g, 16)
        assert sorted(g.fleet.puts[-2:]) == sorted([(g.key, 720), ("third", 720)])
        assert all(key != "second" for key, _ in g.fleet.puts)


@pytest.mark.anyio
async def test_two_simultaneous_group_requests_have_one_warning():
    async with demo() as g:
        group = {"scope": {"all": True}, "raise_mm": 1100}
        runs = await asyncio.gather(*(g.service.start(g.manager, uuid4(), group=group) for _ in range(2)))
        results = [await g.service.runs(g.manager, r["run_id"]) for r in runs]
        states = [set(d["raise"]["state"] for d in r["desks"]) for r in results]
        assert {"warning"} in states and {"blocked"} in states
        events = (await g.devices.snapshot(desk="second", device_id="physical"))["items"]
        assert len(events) == 1
        await g.devices.respond(events[0]["event_id"], "cancel", desk="second", device_id="physical")
        assert not g.fleet.puts


@pytest.mark.anyio
async def test_late_raise_cannot_dispatch_after_end():
    async with demo() as g:
        await g.service.save(g.manager, WINDOW)
        g.clock.now += timedelta(seconds=109)
        await advance(g, 1)
        await g.service.tick()
        run = (await g.service.runs(g.manager))["items"][0]["run_id"]
        await warn(g, run, "raise")
        await advance(g, 15)
        assert not g.fleet.puts
        detail = await g.service.runs(g.manager, run)
        assert all(m["raise"]["reason"] == "cleaning_window_ended" for m in detail["desks"])


@pytest.mark.anyio
async def test_return_has_its_own_cancellation():
    async with demo() as g:
        schedule = await g.service.save(g.manager, WINDOW | {"active": False})
        run = (await g.service.start(g.manager, uuid4(), schedule_id=schedule["schedule_id"]))["run_id"]
        raise_event = await warn(g, run, "raise")
        await advance(g, 60)
        await g.service.tick()
        return_event = await warn(g, run, "return")
        with pytest.raises(AccountError):
            await g.devices.respond(raise_event["event_id"], "cancel", desk="second", device_id="physical")
        await g.devices.respond(return_event["event_id"], "cancel", desk="second", device_id="physical")
        await advance(g, 16)
        detail = await g.service.runs(g.manager, run)
        assert all(m["raise"]["state"] == "completed" and m["return"]["reason"] == "device_cancel"
                   for m in detail["desks"])
        assert len(g.fleet.puts) == 3 and all(height == 1150 for _, height in g.fleet.puts)


@pytest.mark.anyio
async def test_restart_gap_checks_simulator_activation_counters():
    async with demo() as g:
        schedule = await g.service.save(g.manager, WINDOW | {"active": False})
        run = (await g.service.start(g.manager, uuid4(), schedule_id=schedule["schedule_id"]))["run_id"]
        await warn(g, run, "raise")
        await advance(g, 16)
        # All three desks have the original raised height. One moved during the polling gap.
        g.clock.now += timedelta(seconds=10)
        g.fleet.rows["third"] = replace(g.fleet.rows["third"], activations=2)
        g.service = Scheduling(g.control)
        await advance(g, 34)
        await g.service.tick()
        event = await warn(g, run, "return")
        assert {d["desk_id"] for d in event["desks"]} == {g.key, "second"}
        detail = await g.service.runs(g.manager, run)
        assert next(d for d in detail["desks"] if d["desk_id"] == "third")["return"]["reason"] == "intervening_change"


def test_copenhagen_clock_transitions_and_overnight():
    assert window(date(2026,3,29),WINDOW | {"start_local":"02:20","end_local":"04:00"})[2]=="nonexistent_start"
    a,b,reason=window(date(2026,3,29),WINDOW | {"start_local":"01:00","end_local":"02:20"})
    assert reason=="adjusted_return" and (b-a).total_seconds()==3600
    a,b,_=window(date(2026,10,25),WINDOW | {"start_local":"02:20","end_local":"03:20"})
    assert a.hour==0 and (b-a).total_seconds()==7200
    assert window(date(2026,12,2),WINDOW | {"start_local":"23:00","end_local":"06:00"})[1].day==3
