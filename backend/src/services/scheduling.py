import asyncio
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace
from uuid import uuid4, uuid5
from zoneinfo import ZoneInfo
import logging

from src.repositories.schedules import CleaningRun, Operation, RunDesk, Schedule, ProcessedRequest
from src.repositories.desks import StorageError
from src.services.accounts import Accounts, AccountError
from src.services.desk_control import (BEFORE_SEND, COUNTDOWN, FRESH_FOR, LEASE, RECEIPT_LIMIT,
                                       cancel_locked, command_receipt, deny, posture, STATIONARY)


def resolve(day, wall, zone):
    naive = datetime.combine(day, time.fromisoformat(wall))
    candidate = naive
    while True:
        utc = candidate.replace(tzinfo=zone, fold=0).astimezone(UTC)
        if utc.astimezone(zone).replace(tzinfo=None) == candidate:
            return utc, candidate != naive
        candidate += timedelta(minutes=1)


def window(day, settings):
    zone = ZoneInfo(settings["timezone"])
    start, missing = resolve(day, settings["start_local"], zone)
    overnight = settings["end_local"] < settings["start_local"]
    end, adjusted = resolve(day + timedelta(days=overnight), settings["end_local"], zone)
    return start, end, "nonexistent_start" if missing else "adjusted_return" if adjusted else None


def next_window(settings, after):
    day = after.astimezone(ZoneInfo(settings["timezone"])).date()
    for offset in range(9):
        date = day + timedelta(days=offset)
        if date.isoweekday() in settings["weekdays"]:
            pair = window(date, settings)
            if pair[0] > after:
                return pair
    raise ValueError("No matching weekday")


async def operation_response(db,event,action,now,actor,cid,operation,device_id):
    q = db.scheduling
    op = await q.get(Operation,event.operation_id)
    if actor:
        seen = await db.console_seen(actor.session_id,cid)
        if (actor.role != "manager" or actor.session_id != op.session_id or operation != op.id
                or event.audience != "dashboard" or not seen or seen + LEASE <= now):
            deny(403,"wrong_operation_console")
    elif event.audience != "pico" or op.device_id != device_id:
        deny(403,"wrong_operation_device")
    result = {"event_id":event.event_id,"result":action}
    if not actor and action == event.response == "cancel":
        return result
    if now >= event.expires_at or not await db.commands.operator_valid(op.session_id,now):
        deny(409,"warning_closed")
    rows = await q.members(op.id)
    pending = [row for row in rows if row.state in BEFORE_SEND]
    if not pending:
        deny(409,"warning_closed")
    if action == "cancel" and not actor:
        for row in pending:
            await cancel_locked(db.commands,row,now,"device_cancel")
        event.response,event.response_at = "cancel",now
    elif action == "delivered":
        for row in pending:
            await command_receipt(db.commands,row,event,now,actor,cid)
        event.delivered_at = event.delivered_at or now
    else:
        deny(409,"invalid_movement_action")
    return result


class Scheduling:
    def __init__(self, control):
        self.control = control
        self.repository = control.repository
        self.clock = control.clock
        self.started_at = self.clock()
        self.next_cleanup = self.started_at

    def preview(self, settings):
        start,end,adjustment = next_window(settings,self.clock())
        return dict(start_utc=start,end_utc=end,adjustment=adjustment)

    async def schedules(self, actor):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            rows = await db.scheduling.schedules()
            return {"items":[dict(schedule_id=s.id,**s.settings,preview=self.preview(s.settings)) for s in rows]}

    async def save(self, actor, settings, key=None):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            row = await q.get(Schedule,key) if key else None
            if key and not row:
                deny(404,"unknown_schedule")
            if settings is None:
                row.settings = row.settings | {"active":False}
                return
            preview = self.preview(settings)
            if row:
                row.settings,row.next_start = settings,preview["start_utc"]
            else:
                row = Schedule(id=uuid4(),creator=actor.user_id,settings=settings,next_start=preview["start_utc"])
                await q.add(row)
            return dict(schedule_id=row.id,preview=preview)

    async def leg(self, db, run, actor, leg):
        q = db.scheduling
        now = self.clock()
        target = run.settings["return_mm" if leg == "return" else "raise_mm"]
        targets = await q.targets(run.id)
        mapping = await db.warning_device() if targets else None
        op = Operation(id=uuid4(),run_id=run.id,leg=leg,
                       session_id=actor.session_id,device_id=mapping.device_id if mapping else None)
        await q.add(op)
        busy = mapping and await db.device_busy(mapping.device_id)
        ready = []
        events = uuid4(),uuid4()
        for member in targets:
            reason = None
            if leg == "return":
                raised = await q.command(member.raise_id)
                if not raised or raised.state != "completed":
                    reason = "raise_not_completed"
                else:
                    desk = await db.desk(member.desk_id)
                    if (posture(desk,now) not in STATIONARY or desk["height_mm"] != raised.accepted_mm
                            or desk["generation"] != raised.generation or await q.changed(raised,member)):
                        reason = "intervening_change"
            reason = reason or ("warning_device_busy" if busy else None)
            if not reason:
                try:
                    cmd = await self.control.create_locked(db,actor,member.desk_id,target,
                        uuid5(op.id,member.desk_id),op,events)
                    setattr(member,leg+"_id",cmd["command_id"])
                    if cmd["state"] == "warning":
                        ready.append(member.desk_id)
                except AccountError as error:
                    reason = error.code
            setattr(member,leg+"_reason",reason)
        if ready:
            await q.warn(op,ready[0],events,now,now+RECEIPT_LIMIT+COUNTDOWN+FRESH_FOR)
        return op

    async def start(self, actor, key, *, schedule_id=None, group=None):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            archived = await q.get(ProcessedRequest, (actor.user_id, "run", key))
            if archived:
                if archived.payload != (group or {"schedule_id":str(schedule_id)}):
                    deny(409,"request_id_conflict")
                return {"run_id":archived.resource_id,"state":"archived"}
            existing = await q.replay(actor.user_id,key)
            if existing:
                if existing.schedule_id != schedule_id or (group and existing.settings != group):
                    deny(409,"request_id_conflict")
                return {"run_id":existing.id}
            if not await db.operator_valid(actor.session_id,self.clock()):
                deny(409,"active_user_changed")
            now = self.clock()
            end = None
            if schedule_id:
                s = await q.get(Schedule,schedule_id)
                if not s:
                    deny(404,"unknown_schedule")
                settings = s.settings
                start_wall, end_wall = (datetime.combine(now.date(), time.fromisoformat(settings[k]))
                                        for k in ("start_local", "end_local"))
                end = now + timedelta(seconds=(end_wall - start_wall).seconds)
            else:
                settings = group
            run = await self.new_run(db,actor,settings,now,end,schedule_id,key)
            return {"run_id":run.id}

    async def new_run(self, db, actor, settings, start, end, schedule_id=None, request=None,
                      scheduled=None, reason=None, skip=False):
        q = db.scheduling
        run = CleaningRun(id=uuid4(),actor=actor.user_id,request_id=request,schedule_id=schedule_id,
            scheduled_at=scheduled,start_at=start,return_at=end,settings=settings,reason=reason,
            return_pending=end is not None and not skip)
        await q.add(run)
        scope = settings["scope"]
        desks = await q.scope(scope)
        if "desk_ids" in scope and set(desks) != set(scope["desk_ids"]):
            deny(422, "unknown_desk_selection")
        for key in desks:
            claim = await db.claim(key)
            await q.add(RunDesk(run_id=run.id,desk_id=key,claim_id=claim.claim_id if claim else None,
                                 raise_reason=reason if skip else None,
                                 return_reason="raise_not_completed" if skip else None))
        if not skip:
            await self.leg(db,run,actor,"raise")
        return run

    async def tick(self):
        async with self.repository.transaction() as db:
            q = db.scheduling
            now = self.clock()
            if now >= self.next_cleanup:
                await q.prune(now)
                self.next_cleanup = now + timedelta(minutes=5)
            operator = await q.operator(now)
            manager = operator if operator and operator.role == "manager" else None
            for s in await q.due_schedules(now):
                due = s.next_start
                start,end,reason = window(due.astimezone(ZoneInfo(s.settings["timezone"])).date(),s.settings)
                if now - due > timedelta(seconds=60) or now >= end:
                    reason = "missed_raise"
                elif not manager:
                    reason = "manager_unavailable"
                await self.new_run(db,manager or SimpleNamespace(user_id=s.creator),s.settings,start,end,
                    s.id,scheduled=due,reason=reason,skip=reason not in (None,"adjusted_return"))
                s.next_start = next_window(s.settings,now)[0]
            for run in await q.due_returns(now):
                run.return_pending = False
                # A raise still waiting for its warning cannot start after the cleaning window.
                for member in await q.targets(run.id):
                    raised = await q.command(member.raise_id)
                    if raised and raised.state in BEFORE_SEND:
                        await cancel_locked(db, raised, now, "cleaning_window_ended")
                if run.return_at < self.started_at or now-run.return_at > timedelta(seconds=5) or not manager:
                    run.reason = "return_decision_required"
                else:
                    await self.leg(db,run,manager,"return")

    async def decide_return(self,actor,key):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            run = await q.get(CleaningRun,key)
            if not run:
                deny(404,"unknown_run")
            if not await db.operator_valid(actor.session_id,self.clock()):
                deny(409,"active_user_changed")
            if run.reason == "return_decision_required":
                await self.leg(db,run,actor,"return")
                run.reason = "return_authorized"
            elif run.reason != "return_authorized":
                deny(409,"return_not_due")
            return {"run_id":key}

    async def runs(self,actor,key=None):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            if key is None:
                return {"items":[dict(run_id=r.id,start_at=r.start_at,reason=r.reason) for r in await q.recent()]}
            r = await q.get(CleaningRun,key)
            if not r:
                deny(404,"unknown_run")
            return await q.detail(r)

    async def cancel(self,actor,key):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            op = await q.get(Operation,key)
            if not op:
                deny(404,"unknown_operation")
            if not await db.operator_valid(actor.session_id,self.clock()):
                deny(409,"active_user_changed")
            rows = await q.members(key)
            pending = [row for row in rows if row.state in BEFORE_SEND]
            if not pending and not any(row.state=="cancelled" for row in rows):
                deny(409,"too_late_to_cancel")
            for row in pending:
                await cancel_locked(db,row,self.clock(),"browser_cancel")
            return {"operation_id":key}

    async def run(self):
        while True:
            try:
                await self.tick()
            except StorageError:
                logging.getLogger("uvicorn.error").warning("Cleaning schedule storage unavailable")
            await asyncio.sleep(1)
