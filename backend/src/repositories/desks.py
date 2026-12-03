from contextlib import asynccontextmanager

from sqlalchemy import and_, delete, or_, select, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from src.repositories.device_routing import shared_device
from src.repositories.models import Desk, DeskClaim, DeskError, DeskReading, User, SittingEpisode, Reminder, DeskCommand, Event
from src.repositories.reminders import ReminderQueries


class StorageError(Exception):
    pass


class DeskRepository:
    def __init__(self, sessions):
        self.sessions = sessions

    @asynccontextmanager
    async def _transaction(self):
        try:
            async with self.sessions.begin() as session:
                yield session
        except SQLAlchemyError:
            raise StorageError("desk storage unavailable") from None

    async def discover(self, ids, at, epoch):
        """One poll owner allocates stable row-major slots and records positive sightings."""
        async with self._transaction() as session:
            known = {r.desk_id: r.y * 4 + r.x for r in
                     await session.execute(select(Desk.desk_id, Desk.x, Desk.y))}
            slot = max(known.values(), default=-1) + 1
            for desk_id in sorted(set(ids) - known.keys()):
                session.add(Desk(desk_id=desk_id, name=desk_id, manufacturer="", x=slot % 4, y=slot // 4,
                                 min_mm=680, max_mm=1320, zone="Office", generation=1, source_epoch=epoch,
                                 continuity="unknown"))
                slot += 1
            await session.flush()
            rows = await session.execute(select(Desk.__table__))
            return [dict(row) for row in rows.mappings()]

    @staticmethod
    async def _append_reading(session, key, at, values):
        session.add(DeskReading(desk_id=key, observed_at=at, **values))
        await session.flush()
        older = select(DeskReading.id).where(DeskReading.desk_id == key).order_by(
            DeskReading.observed_at.desc(), DeskReading.id.desc()).offset(20)
        await session.execute(delete(DeskReading).where(DeskReading.id.in_(older)))

    @asynccontextmanager
    async def transition(self, desk_id, generation, state, at):
        async with self._transaction() as session:
            change = dict(continuity=state, last_gap_at=at)
            if state != "stale":
                change["last_activity_at"] = at
            await session.execute(update(Desk).where(Desk.desk_id == desk_id).values(**change))
            await self._append_reading(session, desk_id, at, dict(generation=generation, continuity=state))

            yield ReminderQueries(session)

    @asynccontextmanager
    async def observe(self, snapshot, at, values, generation, epoch, sample, read_started, previous):
        key = snapshot.desk_id
        async with self._transaction() as session:
            old = await session.get(Desk, key, with_for_update=True)
            current = dict(**values, continuity="fresh", generation=generation)
            latest = dict(**current, name=snapshot.name, manufacturer=snapshot.manufacturer,
                          last_seen_at=at, source_epoch=epoch, read_started_at=read_started, prior_stationary_at=previous)
            if any(getattr(old, k) != v for k, v in values.items()) or old.generation != generation:
                latest["last_activity_at"] = at
            if old.generation != generation or values["source_status"] not in ("Collision", "Normal"):
                latest["last_gap_at"] = at
            if values["source_status"] == "Collision" or any(values[k] for k in (
                    "position_lost", "anti_collision", "overload_down", "overload_up")):
                latest["last_fault_at"] = at
            if sample:
                await self._append_reading(session, key, at, current)
            await session.execute(update(Desk).where(Desk.desk_id == key).values(**latest))
            if snapshot.errors:
                order = (DeskError.generation.desc(), DeskError.source_time_s.desc(), DeskError.error_code.desc())
                retained = list((await session.execute(select(DeskError.generation, DeskError.source_time_s,
                    DeskError.error_code).where(DeskError.desk_id == key).order_by(*order))).tuples())
                candidates = {(generation, t, code) for t, code in snapshot.errors}
                newest = set(sorted(candidates.union(retained), reverse=True)[:5])
                for gen, t, code in set(retained) - newest:
                    await session.execute(delete(DeskError).where(DeskError.desk_id == key,
                        DeskError.generation == gen, DeskError.source_time_s == t, DeskError.error_code == code))
                for gen, t, code in newest - set(retained):
                    session.add(DeskError(desk_id=key, generation=gen, source_time_s=t,
                                          error_code=code, first_observed_at=at))

            yield ReminderQueries(session)

    async def _rows(self, statement):
        async with self._transaction() as session:
            return [dict(r) for r in (await session.execute(statement)).mappings()]

    def _floor(self, viewer):
        if viewer is None:
            return select(Desk.__table__)
        viewer_claim = DeskClaim.__table__.alias("viewer_claim")
        has_claim = select(viewer_claim.c.claim_id).where(
            viewer_claim.c.user_id == viewer, viewer_claim.c.released_at.is_(None)).exists()
        active_claim = and_(DeskClaim.desk_id == Desk.desk_id, DeskClaim.released_at.is_(None))
        viewer_user = User.__table__.alias("viewer_user")
        manager = select(viewer_user.c.user_id).where(viewer_user.c.user_id == viewer, viewer_user.c.role == "manager").exists()
        latest_command = (select(DeskCommand.command_id).where(DeskCommand.desk_id == Desk.desk_id,
                          or_(manager, DeskClaim.user_id == viewer))
                          .order_by(DeskCommand.created_at.desc()).limit(1).correlate(Desk, DeskClaim).scalar_subquery())
        latest = (select(Reminder.seq, Event.response, Event.delivered_at).join(Event, Event.reminder_id == Reminder.reminder_id)
                  .where(Reminder.episode_id == SittingEpisode.episode_id)
                  .order_by(Reminder.seq.desc()).limit(1).lateral())
        device = shared_device().subquery()
        return (select(Desk.__table__, device.c.kind.label("warning_device"), device.c.last_seen_at.label("device_seen_at"),
                       DeskClaim.user_id.label("claimant"), User.sit_mm, User.stand_mm,
                       has_claim.label("viewer_has_claim"), SittingEpisode.started_at, latest.c.seq,
                       latest.c.response, latest.c.delivered_at, latest_command.label("latest_command_id"))
                .select_from(Desk).outerjoin(device, true())
                .outerjoin(DeskClaim, active_claim)
                .outerjoin(User, DeskClaim.user_id == User.user_id)
                .outerjoin(SittingEpisode, and_(SittingEpisode.claim_id == DeskClaim.claim_id,
                           DeskClaim.user_id == viewer, SittingEpisode.ended_at.is_(None)))
                .outerjoin(latest, true()))

    async def list_desks(self, viewer=None):
        return await self._rows(self._floor(viewer).order_by(Desk.y, Desk.x))

    async def desk(self, key, viewer=None):
        rows = await self._rows(self._floor(viewer).where(Desk.desk_id == key))
        return rows[0] if rows else None

    async def history(self, key, limit):
        return await self._rows(select(DeskReading.__table__).where(DeskReading.desk_id == key)
                                .order_by(DeskReading.observed_at.desc(), DeskReading.id.desc()).limit(limit))

    async def errors(self, key, limit):
        query = select(DeskError.__table__)
        if key is not None:
            query = query.where(DeskError.desk_id == key)
        return await self._rows(query.order_by(DeskError.first_observed_at.desc(), DeskError.source_time_s.desc(),
                                               DeskError.desk_id, DeskError.generation.desc(),
                                               DeskError.error_code).limit(limit))
