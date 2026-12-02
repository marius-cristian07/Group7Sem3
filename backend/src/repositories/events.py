from contextlib import asynccontextmanager

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from src.repositories.desks import StorageError
from src.repositories.models import ConsolePresence, ConsoleReceipt, DeskClaim, Event, PicoDevice, Reminder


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

    async def device(self, device_id):
        return await self.session.get(PicoDevice, device_id)

    async def provision(self, values):
        await self.session.execute(insert(PicoDevice).values(**values).on_conflict_do_nothing())

    async def seen(self, device_id, now):
        await self.session.execute(update(PicoDevice).where(PicoDevice.device_id == device_id).values(last_seen_at=now))

    async def issue(self, values):
        await self.session.execute(insert(Event).values(values))

    async def active(self, audience, now, desk=None, owner=None):
        stmt = select(Event).where(Event.audience == audience, Event.expires_at > now, Event.response.is_(None))
        if desk is not None:
            stmt = stmt.where(Event.desk_id == desk)
        if owner is not None:
            stmt = stmt.join(DeskClaim, DeskClaim.desk_id == Event.desk_id).where(
                DeskClaim.user_id == owner, DeskClaim.released_at.is_(None))
        return list(await self.session.scalars(stmt.order_by(Event.created_at, Event.event_id)))

    async def reminder_for_event(self, event_id):
        # All writers lock the reminder before its event.
        return await self.session.scalar(select(Reminder).join(Event, Event.reminder_id == Reminder.reminder_id)
            .where(Event.event_id == event_id).with_for_update(of=Reminder))

    async def record_reminder_response(self, reminder_id, action, at):
        values = {"delivered_at": at} if action == "delivered" else {"response": action, "response_at": at}
        await self.session.execute(update(Reminder).where(Reminder.reminder_id == reminder_id).values(**values))

    async def lock_event(self, event_id):
        return await self.session.scalar(select(Event).where(Event.event_id == event_id).with_for_update())

    async def finish_group(self, group_id, action, now):
        await self.session.execute(update(Event).where(Event.group_id == group_id).values(response=action, response_at=now))

    async def presence(self, sid, cid, now, visible):
        if visible:
            stmt = insert(ConsolePresence).values(session_id=sid, console_id=cid, seen_at=now)
            await self.session.execute(stmt.on_conflict_do_update(index_elements=["session_id","console_id"],
                                                                 set_={"seen_at":now}))
        else:
            await self.session.execute(delete(ConsolePresence).where(ConsolePresence.session_id == sid,
                                                                    ConsolePresence.console_id == cid))

    async def console_seen(self, sid, cid):
        return await self.session.scalar(select(ConsolePresence.seen_at).where(ConsolePresence.session_id == sid,
                                                    ConsolePresence.console_id == cid).with_for_update())

    async def receipt(self, event_id, sid, cid, now):
        await self.session.execute(insert(ConsoleReceipt).values(event_id=event_id, session_id=sid,
            console_id=cid, delivered_at=now).on_conflict_do_nothing())
