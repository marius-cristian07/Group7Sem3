from contextlib import asynccontextmanager

from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from src.repositories.commands import CommandQueries
from src.repositories.desks import StorageError
from src.repositories.locks import serialize
from src.repositories.models import Desk, DeskClaim, DeskCommand, LoginSession, Notification, SittingEpisode


class EventRepository:
    def __init__(self, sessions):
        self.sessions = sessions

    @asynccontextmanager
    async def transaction(self):
        try:
            async with self.sessions.begin() as session:
                yield EventQueries(session)
        except SQLAlchemyError:
            raise StorageError("Event storage unavailable") from None


class EventQueries:
    def __init__(self, session):
        self.session = session
        self.commands = CommandQueries(session)
        self.scheduling = self.commands.scheduling

    # only one pico or dashboard answer is handled at a time
    async def lock_delivery(self):
        await serialize(self.session)

    async def lock(self, notification_id):
        return await self.session.scalar(select(Notification).where(Notification.id == notification_id)
                                         .with_for_update())

    # sitting reminders that belong to the operator who holds the pico
    def operator_reminders(self, now):
        return (select(Notification.id).join(SittingEpisode, SittingEpisode.id == Notification.episode_id)
                .join(DeskClaim, DeskClaim.id == SittingEpisode.claim_id)
                .join(LoginSession, LoginSession.user_id == DeskClaim.user_id)
                .where(DeskClaim.released_at.is_(None), LoginSession.is_operator, LoginSession.expires_at > now))

    async def operator_owns_reminder(self, notification_id, now):
        return await self.session.scalar(
            self.operator_reminders(now).where(Notification.id == notification_id)) is not None

    # warnings and reminders still waiting for an answer
    # the pico sees the operators reminders and dashboards only see warnings
    async def active(self, now, pico, owner=None):
        stmt = select(Notification).where(Notification.expires_at > now, Notification.response.is_(None))
        if pico:
            stmt = stmt.where(or_(Notification.episode_id.is_(None), Notification.id.in_(self.operator_reminders(now))))
        else:
            stmt = stmt.where(Notification.kind == "movement_warning")
        if owner is not None:
            stmt = (stmt.join(DeskCommand, DeskCommand.id == Notification.command_id)
                    .join(DeskClaim, DeskClaim.desk_id == DeskCommand.desk_id)
                    .where(DeskClaim.user_id == owner, DeskClaim.released_at.is_(None)))
        return list(await self.session.scalars(stmt.order_by(Notification.created_at, Notification.id)))

    # what a single desk warning should show
    async def command_info(self, notification):
        cmd = await self.session.get(DeskCommand, notification.command_id)
        return cmd.desk_id, {"target_mm": cmd.target_mm, "phase": cmd.state, "cancel_until": cmd.cancel_until}

    # what a group warning should show with every desk in it
    async def operation_info(self, notification):
        rows = (await self.session.execute(select(DeskCommand.id, DeskCommand.desk_id, Desk.name, DeskCommand.target_mm,
            DeskCommand.cancel_until).join(Desk, Desk.id == DeskCommand.desk_id).where(
            DeskCommand.run_id == notification.run_id, DeskCommand.leg == notification.leg,
            DeskCommand.warned_at.is_not(None)).order_by(DeskCommand.desk_id))).all()
        item = dict(target_mm=rows[0].target_mm if rows else None, desks=[], cancel_until=None, phase="pending")
        for command_id, desk_id, name, _, deadline in rows:
            item["desks"].append(dict(command_id=command_id, desk_id=desk_id, name=name))
            if deadline:
                item.update(cancel_until=deadline, phase="countdown")
        return rows[0].desk_id if rows else None, item

    async def reminder_desk(self, notification):
        return await self.session.scalar(select(DeskClaim.desk_id).join(
            SittingEpisode, SittingEpisode.claim_id == DeskClaim.id).where(SittingEpisode.id == notification.episode_id))
