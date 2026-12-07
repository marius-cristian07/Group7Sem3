import asyncio
from datetime import UTC, datetime, time, timedelta
import logging
from types import SimpleNamespace
from uuid import uuid4, uuid5
from zoneinfo import ZoneInfo

from src.repositories.desks import StorageError
from src.repositories.models import CleaningRun, DeskCommand, Notification, Schedule
from src.repositories.schedules import SKIPPED, current_operator, superseded
from src.services.accounts import AccountError, Accounts
from src.services.desk_control import (BEFORE_SEND, COUNTDOWN, FRESH_FOR, RECEIPT_LIMIT, STATIONARY, cancel_locked,
                                       deny, posture)

TIMEZONE = "Europe/Copenhagen"
SETTINGS = ("weekdays", "start_local", "end_local", "raise_mm", "return_mm", "active")


# a saved schedule in the same shape the api accepts
def settings_of(schedule):
    return dict(scope={"all": True}, timezone=TIMEZONE, weekdays=list(schedule.weekdays),
                **{key: getattr(schedule, key) for key in SETTINGS if key != "weekdays"})


# turns a copenhagen clock time into utc
# a time skipped by summer time moves to the next real minute
def resolve(day, wall, zone):
    naive = datetime.combine(day, time.fromisoformat(wall))
    candidate = naive
    while True:
        utc = candidate.replace(tzinfo=zone, fold=0).astimezone(UTC)
        if utc.astimezone(zone).replace(tzinfo=None) == candidate:
            return utc, candidate != naive
        candidate += timedelta(minutes=1)


# the start and end of one cleaning window
# an end before the start means it ends the next day
def window(day, settings):
    zone = ZoneInfo(TIMEZONE)
    start, missing = resolve(day, settings["start_local"], zone)
    overnight = settings["end_local"] < settings["start_local"]
    end, adjusted = resolve(day + timedelta(days=overnight), settings["end_local"], zone)
    return start, end, "nonexistent_start" if missing else "adjusted_return" if adjusted else None


# the next window that starts after the given time
def next_window(settings, after):
    day = after.astimezone(ZoneInfo(TIMEZONE)).date()
    for offset in range(9):
        date = day + timedelta(days=offset)
        if date.isoweekday() in settings["weekdays"]:
            pair = window(date, settings)
            if pair[0] > after:
                return pair
    raise ValueError("No matching weekday")


# cleaning schedules and group moves built from single desk moves
class Scheduling:
    def __init__(self, control):
        self.control = control
        self.repository = control.repository
        self.clock = control.clock
        self.started_at = self.clock()

    def preview(self, settings):
        start, end, adjustment = next_window(settings, self.clock())
        return dict(start_utc=start, end_utc=end, adjustment=adjustment)

    async def schedules(self, actor):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            rows = await db.scheduling.schedules()
            return {"items": [dict(schedule_id=s.id, **settings_of(s), preview=self.preview(settings_of(s)))
                              for s in rows]}

    # deletes a schedule for good while its past runs stay in the history
    async def delete(self, actor, key):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            if not await db.scheduling.get(Schedule, key):
                deny(404, "unknown_schedule")
            await db.scheduling.delete_schedule(key)

    async def save(self, actor, settings, key=None):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            row = await q.get(Schedule, key) if key else None
            if key and not row:
                deny(404, "unknown_schedule")
            preview = self.preview(settings)
            values = {name: settings[name] for name in SETTINGS}
            if row:
                for name, value in values.items():
                    setattr(row, name, value)
                row.next_start_at = preview["start_utc"]
            else:
                row = Schedule(id=uuid4(), creator_id=actor.user_id, next_start_at=preview["start_utc"], **values)
                await q.add(row)
            return dict(schedule_id=row.id, preview=preview)

    # records a desk that was left out of a leg and why
    async def skip(self, db, run, actor, desk_id, leg, reason, now):
        desk = await db.desk(desk_id)
        await db.scheduling.add(DeskCommand(
            id=uuid4(), actor_id=actor.user_id, session_id=None, client_request_id=uuid5(run.id, f"{leg}/{desk_id}"),
            desk_id=desk_id, run_id=run.id, leg=leg, source="manager",
            target_mm=run.return_mm if leg == "return" else run.raise_mm, generation=desk["generation"],
            state="skipped" if reason in SKIPPED else "blocked", reason=reason, created_at=now, updated_at=now))

    # starts the raise or the return for every desk in a run
    # all warned desks share one warning on the pico
    async def leg(self, db, run, actor, leg, desks):
        q = db.scheduling
        now = self.clock()
        target = run.return_mm if leg == "return" else run.raise_mm
        busy = bool(desks) and await db.device_busy()
        warned = False
        for desk_id in desks:
            reason = None
            # a desk is only lowered if nothing changed it since it was raised
            if leg == "return":
                raised = await q.leg_command(run.id, "raise", desk_id)
                if not raised or raised.state != "completed":
                    reason = "raise_not_completed"
                else:
                    desk = await db.desk(desk_id)
                    if (posture(desk, now) not in STATIONARY or desk["height_mm"] != raised.accepted_mm
                            or desk["generation"] != raised.generation or await superseded(db.session, raised)):
                        reason = "intervening_change"
            reason = reason or ("warning_device_busy" if busy else None)
            if not reason:
                try:
                    cmd = await self.control.create_locked(db, actor, desk_id, target,
                                                           uuid5(run.id, f"{leg}/{desk_id}"), run, leg)
                    warned = warned or cmd["state"] == "warning"
                except AccountError as error:
                    reason = error.code
            if reason:
                await self.skip(db, run, actor, desk_id, leg, reason, now)
        if warned:
            await q.add(Notification(id=uuid4(), kind="movement_warning", run_id=run.id, leg=leg, created_at=now,
                                     expires_at=now + RECEIPT_LIMIT + COUNTDOWN + FRESH_FOR))

    async def group_desks(self, q, group):
        desks = await q.desks(group["desk_ids"])
        if group["desk_ids"] is not None and set(desks) != set(group["desk_ids"]):
            deny(422, "unknown_desk_selection")
        return desks

    # a manager starts a cleaning now or a group move
    # the same request id returns the run already made
    async def start(self, actor, key, *, schedule_id=None, group=None):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            existing = await q.replay(actor.user_id, key)
            if existing:
                if existing.schedule_id != schedule_id or group and (
                        existing.raise_mm != group["raise_mm"]
                        or set(await q.run_desks(existing.id)) != set(await self.group_desks(q, group))):
                    deny(409, "request_id_conflict")
                return {"run_id": existing.id}
            if not await db.operator_valid(actor.session_id, self.clock()):
                deny(409, "active_user_changed")
            now = self.clock()
            if schedule_id:
                s = await q.get(Schedule, schedule_id)
                if not s:
                    deny(404, "unknown_schedule")
                start_wall, end_wall = (datetime.combine(now.date(), time.fromisoformat(wall))
                                        for wall in (s.start_local, s.end_local))
                end = now + timedelta(seconds=(end_wall - start_wall).seconds)
                run = await self.new_run(db, actor, s.raise_mm, s.return_mm, now, end, await q.desks(),
                                         schedule_id, key)
            else:
                run = await self.new_run(db, actor, group["raise_mm"], None, now, None,
                                         await self.group_desks(q, group), request=key)
            return {"run_id": run.id}

    # creates a run and either starts its raise or skips every desk
    async def new_run(self, db, actor, raise_mm, return_mm, start, end, desks, schedule_id=None, request=None,
                      scheduled=None, reason=None, skip=False):
        run = CleaningRun(id=uuid4(), actor_id=actor.user_id, request_id=request, schedule_id=schedule_id,
                          scheduled_at=scheduled, start_at=start, return_at=end, raise_mm=raise_mm,
                          return_mm=return_mm, reason=reason, return_pending=end is not None and not skip)
        await db.scheduling.add(run)
        if skip:
            for desk_id in desks:
                await self.skip(db, run, actor, desk_id, "raise", reason, start)
                await self.skip(db, run, actor, desk_id, "return", "raise_not_completed", start)
        else:
            await self.leg(db, run, actor, "raise", desks)
        return run

    # starts due schedules and lowers desks whose window has ended
    # without a signed in manager the run is skipped
    async def tick(self):
        async with self.repository.transaction() as db:
            q = db.scheduling
            now = self.clock()
            operator = await current_operator(db.session, now)
            manager = operator if operator and operator.role == "manager" else None
            for s in await q.due_schedules(now):
                due, settings = s.next_start_at, settings_of(s)
                start, end, reason = window(due.astimezone(ZoneInfo(TIMEZONE)).date(), settings)
                if now - due > timedelta(seconds=60) or now >= end:
                    reason = "missed_raise"
                elif not manager:
                    reason = "manager_unavailable"
                await self.new_run(db, manager or SimpleNamespace(user_id=s.creator_id), s.raise_mm, s.return_mm,
                                   start, end, await q.desks(), s.id, scheduled=due, reason=reason,
                                   skip=reason not in (None, "adjusted_return"))
                s.next_start_at = next_window(settings, now)[0]
            for run in await q.due_returns(now):
                run.return_pending = False
                for raised in await q.leg_commands(run.id, "raise"):
                    if raised.state in BEFORE_SEND:
                        await cancel_locked(db, raised, now, "cleaning_window_ended")
                # after a restart or a delay a manager must confirm the return
                if run.return_at < self.started_at or now - run.return_at > timedelta(seconds=5) or not manager:
                    run.reason = "return_decision_required"
                else:
                    await self.leg(db, run, manager, "return", await q.run_desks(run.id))

    # a manager confirms lowering the desks of a run that waited
    async def decide_return(self, actor, key):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            run = await q.get(CleaningRun, key)
            if not run:
                deny(404, "unknown_run")
            if not await db.operator_valid(actor.session_id, self.clock()):
                deny(409, "active_user_changed")
            if run.reason == "return_decision_required":
                await self.leg(db, run, actor, "return", await q.run_desks(run.id))
                run.reason = "return_authorized"
            elif run.reason != "return_authorized":
                deny(409, "return_not_due")
            return {"run_id": key}

    async def runs(self, actor, key=None):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            if key is None:
                return {"items": [dict(run_id=r.id, start_at=r.start_at, reason=r.reason) for r in await q.recent()]}
            run = await q.get(CleaningRun, key)
            if not run:
                deny(404, "unknown_run")
            return await q.detail(run)

    # cancels every desk in a group warning that has not been sent yet
    async def cancel(self, actor, key):
        Accounts.require_manager(actor)
        async with self.repository.transaction() as db:
            q = db.scheduling
            warning = await q.get(Notification, key)
            if not warning or warning.run_id is None:
                deny(404, "unknown_operation")
            if not await db.operator_valid(actor.session_id, self.clock()):
                deny(409, "active_user_changed")
            rows = await q.leg_commands(warning.run_id, warning.leg)
            pending = [row for row in rows if row.state in BEFORE_SEND]
            if not pending and not any(row.state == "cancelled" for row in rows):
                deny(409, "too_late_to_cancel")
            for row in pending:
                await cancel_locked(db, row, self.clock(), "browser_cancel")
            return {"operation_id": key}

    # checks the schedules once a second
    async def run(self):
        while True:
            try:
                await self.tick()
            except StorageError:
                logging.getLogger("uvicorn.error").warning("Cleaning schedule storage unavailable")
            await asyncio.sleep(1)
