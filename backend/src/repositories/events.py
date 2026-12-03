from contextlib import asynccontextmanager

from datetime import timedelta

from sqlalchemy import and_, or_, case, func, delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from src.repositories.schedules import Operation, Operator, serialize
from src.repositories.commands import CommandQueries
from src.repositories.device_routing import shared_device
from src.repositories.desks import StorageError
from src.repositories.models import ConsolePresence, ConsoleReceipt, Desk, DeskClaim, DeskCommand, Event, LoginSession, PicoDevice, Reminder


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

    async def lock_delivery(self):
        await serialize(self.session)

    async def device(self, device_id):
        return await self.session.get(PicoDevice, device_id)

    async def selected_device(self):
        return await self.session.scalar(shared_device())

    async def device_of_kind(self, kind):
        return await self.session.scalar(select(PicoDevice).where(PicoDevice.kind == kind)
                                         .order_by(PicoDevice.device_id).limit(1))

    async def provision(self, values):
        await self.session.execute(insert(PicoDevice).values(**values).on_conflict_do_nothing())

    async def command_info(self, ids):
        if not ids:
            return {}
        rows = await self.session.execute(select(DeskCommand.command_id, DeskCommand.target_mm,
            DeskCommand.state, DeskCommand.cancel_until).where(DeskCommand.command_id.in_(ids)))
        return {r.command_id: {"target_mm":r.target_mm, "phase":r.state, "cancel_until":r.cancel_until} for r in rows}

    async def operation_info(self, ids):
        if not ids:
            return {}
        rows = await self.session.execute(select(DeskCommand.operation_id, DeskCommand.command_id, DeskCommand.desk_id, Desk.name,
            DeskCommand.target_mm, DeskCommand.cancel_until).join(Desk, Desk.desk_id == DeskCommand.desk_id)
            .where(DeskCommand.operation_id.in_(ids), DeskCommand.pico_event_id.is_not(None)).order_by(DeskCommand.desk_id))
        info = {}
        for op, command_id, key, name, target, deadline in rows:
            item = info.setdefault(op, dict(target_mm=target, desks=[], cancel_until=None, phase="pending"))
            item["desks"].append(dict(command_id=command_id, desk_id=key, name=name))
            if deadline:
                item.update(cancel_until=deadline, phase="countdown")
        return info

    async def seen(self, device_id, now):
        await self.session.execute(update(PicoDevice).where(PicoDevice.device_id == device_id).values(last_seen_at=now,
            lease_started_at=case((PicoDevice.last_seen_at > now - timedelta(seconds=6),
                                  func.coalesce(PicoDevice.lease_started_at, now)), else_=now)))

    async def issue(self, values):
        await self.session.execute(insert(Event).values(values))

    def operator_reminders(self, now):
        return (select(Reminder.reminder_id).join(DeskClaim, DeskClaim.claim_id == Reminder.claim_id)
                .join(LoginSession, LoginSession.user_id == DeskClaim.user_id)
                .join(Operator, Operator.session_id == LoginSession.session_id)
                .where(DeskClaim.released_at.is_(None), LoginSession.expires_at > now))

    async def operator_owns_reminder(self, reminder_id, now):
        return await self.session.scalar(self.operator_reminders(now).where(Reminder.reminder_id == reminder_id)) is not None

    async def active(self, audience, now, desk=None, owner=None, device_id=None):
        stmt = select(Event).where(Event.audience == audience, Event.expires_at > now, Event.response.is_(None))
        if desk is not None:
            local_event = Event.desk_id == desk
            if device_id is not None:
                stmt = stmt.where(or_(Event.reminder_id.is_(None), Event.reminder_id.in_(self.operator_reminders(now))))
                destination = shared_device().with_only_columns(PicoDevice.device_id).correlate(Event)
                local_event = destination.scalar_subquery() == device_id
            stmt = stmt.outerjoin(DeskCommand, DeskCommand.command_id == Event.command_id).outerjoin(
                Operation, Operation.id == Event.operation_id).where(or_(
                and_(Event.command_id.is_(None), Event.operation_id.is_(None), local_event),
                and_(Event.command_id.is_not(None), DeskCommand.device_id == device_id),
                and_(Event.operation_id.is_not(None), Operation.device_id == device_id)))
        if owner is not None:
            stmt = stmt.where(Event.operation_id.is_(None))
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
            stmt = insert(ConsolePresence).values(session_id=sid, console_id=cid, seen_at=now, lease_started_at=now)
            await self.session.execute(stmt.on_conflict_do_update(index_elements=["session_id","console_id"],
                                                                 set_={"seen_at":now, "lease_started_at":case(
                        (ConsolePresence.seen_at > now - timedelta(seconds=6),
                         func.coalesce(ConsolePresence.lease_started_at, now)), else_=now)}))
        else:
            await self.session.execute(delete(ConsolePresence).where(ConsolePresence.session_id == sid,
                                                                    ConsolePresence.console_id == cid))

    async def console_seen(self, sid, cid):
        return await self.session.scalar(select(ConsolePresence.seen_at).where(ConsolePresence.session_id == sid,
                                                    ConsolePresence.console_id == cid).with_for_update())

    async def receipt(self, event_id, sid, cid, now):
        await self.session.execute(insert(ConsoleReceipt).values(event_id=event_id, session_id=sid,
            console_id=cid, delivered_at=now).on_conflict_do_nothing())
