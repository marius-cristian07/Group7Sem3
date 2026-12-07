from contextlib import asynccontextmanager
from uuid import uuid4

from sqlalchemy import or_, select, update
from sqlalchemy.exc import SQLAlchemyError

from src.repositories.desks import StorageError
from src.repositories.locks import serialize
from src.repositories.models import (ACTIVE_STATES, CleaningRun, CommandTransition, Desk, DeskClaim, DeskCommand,
                                     LoginSession, Notification, User)
from src.repositories.schedules import SchedulingQueries, current_operator, superseded

# states where a move is still being announced or sent to a desk
SENDING = ("warning", "countdown", "dispatch_reserved", "moving")


class CommandRepository:
    def __init__(self, sessions):
        self.sessions = sessions

    # every command transaction takes the global lock so moves never race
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

    # says why a cleaning leg must stop
    # the window ended or someone changed the desk since it was raised
    async def operation_interruption(self, cmd, now):
        if cmd.leg == "raise":
            run = await self.session.get(CleaningRun, cmd.run_id)
            if run.return_at and now >= run.return_at:
                return "cleaning_window_ended"
        else:
            raised = await self.scheduling.leg_command(cmd.run_id, "raise", cmd.desk_id)
            if await superseded(self.session, raised, cmd):
                return "intervening_change"

    # true when this session is still the one holding the pico
    async def operator_valid(self, sid, now):
        active = await current_operator(self.session, now)
        return active is not None and active.session_id == sid

    async def actor_lock(self, uid):
        return await self.session.scalar(select(User.role).where(User.id == uid).with_for_update())

    # finds a move already made with this request id so retries return it
    async def replay(self, uid, request_id):
        return await self.session.scalar(select(DeskCommand).where(
            DeskCommand.actor_id == uid, DeskCommand.client_request_id == request_id))

    async def desk(self, key):
        return (await self.session.execute(select(Desk.__table__).where(Desk.id == key)
                                           .with_for_update())).mappings().one_or_none()

    async def claim(self, key):
        return await self.session.scalar(select(DeskClaim).where(
            DeskClaim.desk_id == key, DeskClaim.released_at.is_(None)))

    # true while any move is still warning counting down or moving
    async def device_busy(self):
        return await self.session.scalar(select(DeskCommand.id).where(DeskCommand.state.in_(SENDING)).limit(1))

    # the session that confirmed the warning must still be signed in
    async def console_session_valid(self, sid, now, actor_id):
        return (await self.session.execute(select(LoginSession.expires_at)
            .join(User, User.id == LoginSession.user_id)
            .where(LoginSession.id == sid, LoginSession.expires_at > now,
                   or_(User.role == "manager", User.id == actor_id)))).one_or_none()

    async def actor_role(self, uid):
        return await self.session.scalar(select(User.role).where(User.id == uid))

    # moves that still need work
    # uncertain ones wait for a manager so the loop skips them
    async def active_ids(self, desk=None):
        stmt = select(DeskCommand.id).where(DeskCommand.state.in_(ACTIVE_STATES))
        if desk is not None:
            stmt = stmt.where(DeskCommand.desk_id == desk)
        else:
            stmt = stmt.where(DeskCommand.state != "uncertain")
        return list(await self.session.scalars(stmt))

    async def lock(self, key):
        return await self.session.scalar(select(DeskCommand).where(DeskCommand.id == key).with_for_update())

    async def add(self, values):
        command = DeskCommand(**values)
        self.session.add(command)
        await self.session.flush()
        return command

    def warn(self, cmd, expires):
        self.session.add(Notification(id=uuid4(), kind="movement_warning", command_id=cmd.id,
                                      created_at=cmd.created_at, expires_at=expires))

    async def warning(self, cmd):
        if cmd.warned_at is None:
            return None
        await self.session.flush()
        where = ((Notification.run_id == cmd.run_id) & (Notification.leg == cmd.leg) if cmd.run_id
                 else Notification.command_id == cmd.id)
        return await self.session.scalar(select(Notification).where(where))

    # moves a command from countdown to sending only once even if two loops try
    async def reserve_if_due(self, cmd, at):
        won = await self.session.scalar(update(DeskCommand).where(
            DeskCommand.id == cmd.id, DeskCommand.state == "countdown",
            DeskCommand.cancel_until <= at, DeskCommand.reserved_at.is_(None)
        ).values(state="dispatch_reserved", reserved_at=at, updated_at=at).returning(DeskCommand.id))
        if won is None:
            return False
        self.record(cmd)
        await self.close_warnings(cmd, at)
        return True

    # ends the warning once no desk in it is still counting down
    async def close_warnings(self, command, now):
        await self.session.flush()
        if command.run_id:
            pending = await self.session.scalar(select(DeskCommand.id).where(
                DeskCommand.run_id == command.run_id, DeskCommand.leg == command.leg,
                DeskCommand.state.in_(("warning", "countdown"))).limit(1))
            if not pending:
                await self.session.execute(update(Notification).where(
                    Notification.run_id == command.run_id, Notification.leg == command.leg).values(expires_at=now))
        else:
            await self.session.execute(update(Notification).where(Notification.command_id == command.id)
                                       .values(expires_at=now))

    # adds the current state to the move history
    def record(self, cmd):
        self.session.add(CommandTransition(command_id=cmd.id, state=cmd.state, at=cmd.updated_at, reason=cmd.reason))

    async def history(self, key):
        return (await self.session.execute(select(CommandTransition.__table__).where(
            CommandTransition.command_id == key).order_by(CommandTransition.id))).mappings().all()
