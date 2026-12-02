from contextlib import asynccontextmanager

from sqlalchemy import or_, select, update
from sqlalchemy.exc import SQLAlchemyError

from src.repositories.desks import StorageError
from src.repositories.schedules import serialize, current_operator, SchedulingQueries
from src.repositories.device_routing import movement_device
from src.repositories.models import (CommandTransition, ConsolePresence, Desk, DeskClaim, DeskCommand,
                                     DeskReading, Event, LoginSession, PicoDevice, User)

ACTIVE = ("warning", "countdown", "dispatch_reserved", "moving", "uncertain")


class CommandRepository:
    def __init__(self, sessions):
        self.sessions = sessions

    @asynccontextmanager
    async def transaction(self):
        try:
            async with self.sessions.begin() as session:
                await serialize(session)
                yield CommandQueries(session)
        except SQLAlchemyError:
            raise StorageError("Command storage unavailable") from None


class CommandQueries:
    def __init__(self, session):
        self.session = session
        self.scheduling = SchedulingQueries(session)

    async def operation_interruption(self, cmd, now):
        from src.repositories.schedules import CleaningRun, Operation, RunDesk, superseded
        op = await self.session.get(Operation, cmd.operation_id)
        if op.leg == "raise":
            run = await self.session.get(CleaningRun, op.run_id)
            if run.return_at and now >= run.return_at:
                return "cleaning_window_ended"
        else:
            member = await self.session.get(RunDesk, (op.run_id, cmd.desk_id))
            raised = await self.session.get(DeskCommand, member.raise_id)
            if await superseded(self.session, raised, member):
                return "intervening_change"

    async def operator_valid(self, sid, now):
        active = await current_operator(self.session, now)
        return active is not None and active.session_id == sid

    async def actor_lock(self, uid):
        return await self.session.scalar(select(User.role).where(User.user_id == uid).with_for_update())

    async def replay(self, uid, request_id):
        return await self.session.scalar(select(DeskCommand).where(
            DeskCommand.actor_id == uid, DeskCommand.client_request_id == request_id))

    async def desk(self, key):
        return (await self.session.execute(select(Desk.__table__).where(Desk.desk_id == key)
                                           .with_for_update())).mappings().one_or_none()

    async def claim(self, key):
        return await self.session.scalar(select(DeskClaim).where(
            DeskClaim.desk_id == key, DeskClaim.released_at.is_(None)))

    async def device(self, key):
        return await self.session.scalar(movement_device(key).with_for_update())

    async def device_busy(self, device_id):
        return await self.session.scalar(select(DeskCommand.command_id).where(
            DeskCommand.device_id == device_id, DeskCommand.state.in_(("warning","countdown","dispatch_reserved","moving"))
        ).limit(1))

    async def command_console(self, sid, cid, now, actor_id):
        return (await self.session.execute(select(ConsolePresence.seen_at, ConsolePresence.lease_started_at,
            LoginSession.expires_at).join(LoginSession, LoginSession.session_id == ConsolePresence.session_id)
            .join(User, User.user_id == LoginSession.user_id)
            .where(ConsolePresence.session_id == sid, ConsolePresence.console_id == cid,
                   LoginSession.expires_at > now, or_(User.role == "manager", User.user_id == actor_id)).with_for_update(of=ConsolePresence))).one_or_none()

    async def actor_role(self, uid):
        return await self.session.scalar(select(User.role).where(User.user_id == uid))

    async def active_ids(self, desk=None):
        stmt = select(DeskCommand.command_id).where(DeskCommand.state.in_(ACTIVE))
        if desk is not None:
            stmt = stmt.where(DeskCommand.desk_id == desk)
        else:
            stmt = stmt.where(DeskCommand.state != "uncertain")
        return list(await self.session.scalars(stmt))

    async def lock(self, key):
        return await self.session.scalar(select(DeskCommand).where(DeskCommand.command_id == key).with_for_update())

    async def for_event(self, eid):
        return await self.session.scalar(select(DeskCommand).join(Event, Event.command_id == DeskCommand.command_id)
            .where(Event.event_id == eid).with_for_update(of=DeskCommand))

    async def add(self, values):
        command = DeskCommand(**values)
        self.session.add(command)
        await self.session.flush()
        return command

    def warn(self, cmd, expires):
        for eid, audience in ((cmd.pico_event_id, "pico"), (cmd.dashboard_event_id, "dashboard")):
            self.session.add(Event(event_id=eid, group_id=cmd.command_id, command_id=cmd.command_id,
                desk_id=cmd.desk_id, kind="movement_warning", audience=audience,
                created_at=cmd.created_at, expires_at=expires))

    async def reserve_if_due(self, cmd, at):
        # The command row is already locked; this predicate is the sole send grant.
        won = await self.session.scalar(update(DeskCommand).where(
            DeskCommand.command_id == cmd.command_id, DeskCommand.state == "countdown",
            DeskCommand.cancel_until <= at, DeskCommand.reserved_at.is_(None)
        ).values(state="dispatch_reserved", reserved_at=at, updated_at=at).returning(DeskCommand.command_id))
        if won is None:
            return False
        self.record(cmd, {})
        await self.close_warnings(cmd.command_id, at)
        return True

    async def close_warnings(self, command_id, now):
        await self.session.flush()
        command = await self.session.get(DeskCommand, command_id)
        if command.operation_id:
            pending = await self.session.scalar(select(DeskCommand.command_id).where(
                DeskCommand.operation_id == command.operation_id, DeskCommand.state.in_(("warning","countdown"))).limit(1))
            if not pending:
                await self.session.execute(update(Event).where(Event.operation_id == command.operation_id).values(expires_at=now))
        else:
            await self.session.execute(update(Event).where(Event.command_id == command_id).values(expires_at=now))

    def record(self, cmd, evidence):
        self.session.add(CommandTransition(command_id=cmd.command_id, state=cmd.state,
            at=cmd.updated_at, reason=cmd.reason, **evidence))

    async def history(self, key):
        return (await self.session.execute(select(CommandTransition.__table__).where(
            CommandTransition.command_id == key).order_by(CommandTransition.id))).mappings().all()

    async def observations(self, key, since):
        return (await self.session.execute(select(DeskReading.__table__).where(DeskReading.desk_id == key,
            DeskReading.observed_at > since).order_by(DeskReading.observed_at, DeskReading.id))).mappings().all()
