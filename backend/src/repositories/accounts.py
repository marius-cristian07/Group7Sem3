from contextlib import asynccontextmanager

from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.repositories.schedules import Operator, serialize
from src.repositories.desks import StorageError
from src.repositories.reminders import ReminderQueries
from src.repositories.models import Desk, DeskClaim, LoginSession, User


class ClaimConflict(Exception):
    pass


class AccountRepository:
    def __init__(self, sessions):
        self.sessions = sessions

    @asynccontextmanager
    async def transaction(self):
        try:
            async with self.sessions.begin() as session:
                yield AccountQueries(session)
        except IntegrityError as exc:
            if getattr(exc.orig, "diag", None) and exc.orig.diag.constraint_name in ("uq_active_desk", "uq_active_user"):
                raise ClaimConflict() from None
            raise StorageError("Account storage unavailable") from None
        except SQLAlchemyError:
            raise StorageError("Account storage unavailable") from None


class AccountQueries:
    def __init__(self, session):
        self.session = session

    async def _one(self, statement):
        row = (await self.session.execute(statement)).mappings().one_or_none()
        return dict(row) if row is not None else None

    async def seed(self, values):
        await self.session.execute(pg_insert(User).values(**values).on_conflict_do_nothing(index_elements=["email"]))

    async def credentials(self, email):
        return await self._one(select(User.user_id, User.role, User.password_hash).where(User.email == email))

    async def start_session(self, sid, uid, now, expires):
        await serialize(self.session)
        await self.session.execute(pg_insert(Operator).values(id=1, session_id=sid).on_conflict_do_update(index_elements=['id'],set_={'session_id':sid}))
        await self.session.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
        await self.session.execute(insert(LoginSession).values(session_id=sid, user_id=uid, expires_at=expires))

    async def role(self, sid, uid, now):
        return await self.session.scalar(select(User.role).join(LoginSession).where(
            LoginSession.session_id == sid, User.user_id == uid, LoginSession.expires_at > now))

    async def end_session(self, sid):
        await serialize(self.session)
        await self.session.execute(update(Operator).where(Operator.session_id == sid).values(session_id=None))
        await self.session.execute(delete(LoginSession).where(LoginSession.session_id == sid))

    async def preferences(self, uid, lock=False):
        stmt = select(User.sit_mm, User.stand_mm, User.sit_limit_min).where(User.user_id == uid)
        return await self._one(stmt.with_for_update() if lock else stmt)

    async def save_preferences(self, uid, values, now):
        await self.session.execute(update(User).where(User.user_id == uid).values(**values))
        claim_id = await self.session.scalar(update(DeskClaim).where(DeskClaim.user_id == uid,
            DeskClaim.released_at.is_(None)).values(interpretation_started_at=now).returning(DeskClaim.claim_id))
        if claim_id:
            await ReminderQueries(self.session).end_episode(claim_id, "preferences_changed", now)

    async def lock_desk(self, key):
        return await self._one(select(Desk.__table__).where(Desk.desk_id == key).with_for_update())

    async def active_claims(self, uid, key):
        rows = await self.session.execute(select(DeskClaim.__table__).where(DeskClaim.released_at.is_(None),
            or_(DeskClaim.user_id == uid, DeskClaim.desk_id == key)))
        return [dict(row) for row in rows.mappings()]

    async def add_claim(self, uid, claim):
        await self.session.execute(insert(DeskClaim).values(**claim, user_id=uid,
            interpretation_started_at=claim["claimed_at"]))

    async def close_claim(self, claim_id, now):
        await self.session.execute(update(DeskClaim).where(DeskClaim.claim_id == claim_id).values(released_at=now))
        await ReminderQueries(self.session).end_episode(claim_id, "released", now)
