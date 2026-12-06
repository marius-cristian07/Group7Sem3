from contextlib import asynccontextmanager

from sqlalchemy import and_, or_, select, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from src.repositories.models import Desk, DeskClaim, DeskCommand, DeskError, Notification, SittingEpisode, User
from src.repositories.reminders import ReminderQueries


class StorageError(Exception):
    pass


def desk_columns():
    """Every desk column, with the key named desk_id as the API names it."""
    return [column for column in Desk.__table__.c if column.name != "id"] + [Desk.id.label("desk_id")]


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

    async def discover(self, ids):
        """One poll owner allocates stable row-major slots for new desks."""
        async with self._transaction() as session:
            known = {r.id: r.y * 4 + r.x for r in await session.execute(select(Desk.id, Desk.x, Desk.y))}
            slot = max(known.values(), default=-1) + 1
            for desk_id in sorted(set(ids) - known.keys()):
                session.add(Desk(id=desk_id, name=desk_id, x=slot % 4, y=slot // 4, min_mm=680, max_mm=1320,
                                 generation=1, continuity="unknown"))
                slot += 1
            rows = await session.execute(select(*desk_columns()))
            return [dict(row) for row in rows.mappings()]

    @asynccontextmanager
    async def transition(self, desk_id, state, at):
        """The desk turned stale, offline or unknown."""
        async with self._transaction() as session:
            change = dict(continuity=state, last_gap_at=at)
            if state in ("offline", "unknown"):
                change["last_lost_at"] = at
            await session.execute(update(Desk).where(Desk.id == desk_id).values(**change))
            yield ReminderQueries(session)

    @asynccontextmanager
    async def observe(self, snapshot, at, values, generation, read_started, previous, evidence):
        key = snapshot.desk_id
        async with self._transaction() as session:
            latest = dict(**values, **evidence, continuity="fresh", generation=generation, name=snapshot.name,
                          last_seen_at=at, read_started_at=read_started, prior_stationary_at=previous)
            await session.execute(update(Desk).where(Desk.id == key).values(**latest))
            if snapshot.errors:
                errors = [dict(desk_id=key, generation=generation, source_time_s=t,
                               error_code=c, first_observed_at=at) for t, c in set(snapshot.errors)]
                await session.execute(insert(DeskError).values(errors).on_conflict_do_nothing())
            yield ReminderQueries(session)

    async def _rows(self, statement):
        async with self._transaction() as session:
            return [dict(r) for r in (await session.execute(statement)).mappings()]

    def _floor(self, viewer):
        if viewer is None:
            return select(*desk_columns())
        viewer_claim = DeskClaim.__table__.alias("viewer_claim")
        has_claim = select(viewer_claim.c.id).where(
            viewer_claim.c.user_id == viewer, viewer_claim.c.released_at.is_(None)).exists()
        active_claim = and_(DeskClaim.desk_id == Desk.id, DeskClaim.released_at.is_(None))
        viewer_user = User.__table__.alias("viewer_user")
        manager = select(viewer_user.c.id).where(viewer_user.c.id == viewer, viewer_user.c.role == "manager").exists()
        # Run members that were skipped before a command was made have no session and are not shown.
        latest_command = (select(DeskCommand.id).where(DeskCommand.desk_id == Desk.id,
                          DeskCommand.session_id.is_not(None), or_(manager, DeskClaim.user_id == viewer))
                          .order_by(DeskCommand.created_at.desc()).limit(1).correlate(Desk, DeskClaim).scalar_subquery())
        latest = (select(Notification.seq, Notification.response, Notification.pico_delivered_at.label("delivered_at"))
                  .where(Notification.episode_id == SittingEpisode.id)
                  .order_by(Notification.seq.desc()).limit(1).lateral())
        return (select(*desk_columns(), DeskClaim.user_id.label("claimant"), User.sit_mm, User.stand_mm,
                       has_claim.label("viewer_has_claim"), SittingEpisode.started_at, latest.c.seq,
                       latest.c.response, latest.c.delivered_at, latest_command.label("latest_command_id"))
                .select_from(Desk)
                .outerjoin(DeskClaim, active_claim)
                .outerjoin(User, DeskClaim.user_id == User.id)
                .outerjoin(SittingEpisode, and_(SittingEpisode.claim_id == DeskClaim.id,
                           DeskClaim.user_id == viewer, SittingEpisode.ended_at.is_(None)))
                .outerjoin(latest, true()))

    async def list_desks(self, viewer=None):
        return await self._rows(self._floor(viewer).order_by(Desk.y, Desk.x))

    async def desk(self, key, viewer=None):
        rows = await self._rows(self._floor(viewer).where(Desk.id == key))
        return rows[0] if rows else None

    async def errors(self, key, limit):
        query = select(DeskError.__table__)
        if key is not None:
            query = query.where(DeskError.desk_id == key)
        return await self._rows(query.order_by(DeskError.first_observed_at.desc(), DeskError.source_time_s.desc(),
                                               DeskError.desk_id, DeskError.generation.desc(),
                                               DeskError.error_code).limit(limit))
