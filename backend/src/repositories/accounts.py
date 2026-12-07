from contextlib import asynccontextmanager

from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.repositories.locks import serialize
from src.repositories.desks import StorageError, desk_columns
from src.repositories.reminders import ReminderQueries
from src.repositories.models import Desk, DeskClaim, LoginSession, User


# raised when the database refuses a second open claim
class ClaimConflict(Exception):
    pass


class AccountRepository:
    def __init__(self, sessions):
        self.sessions = sessions

    # one database transaction that turns database errors into simple app errors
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
        return await self._one(select(User.id.label("user_id"), User.role, User.password)
                               .where(User.email == email))

    # the new sign in becomes the operator and expired sessions are cleaned up
    async def start_session(self, sid, uid, now, expires):
        await serialize(self.session)
        await self.session.execute(update(LoginSession).where(LoginSession.is_operator).values(is_operator=False))
        await self.session.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
        await self.session.execute(insert(LoginSession).values(id=sid, user_id=uid, expires_at=expires,
                                                               is_operator=True))

    # the role of a session that still exists and has not expired
    async def role(self, sid, uid, now):
        return await self.session.scalar(select(User.role).join(LoginSession).where(
            LoginSession.id == sid, User.id == uid, LoginSession.expires_at > now))

    async def end_session(self, sid):
        await serialize(self.session)
        await self.session.execute(delete(LoginSession).where(LoginSession.id == sid))

    async def preferences(self, uid, lock=False):
        stmt = select(User.sit_mm, User.stand_mm, User.sit_limit_min).where(User.id == uid)
        return await self._one(stmt.with_for_update() if lock else stmt)

    # new settings restart the sitting count for the desk the person holds
    async def save_preferences(self, uid, values, now):
        await self.session.execute(update(User).where(User.id == uid).values(**values))
        claim_id = await self.session.scalar(update(DeskClaim).where(DeskClaim.user_id == uid,
            DeskClaim.released_at.is_(None)).values(interpretation_started_at=now).returning(DeskClaim.id))
        if claim_id:
            await ReminderQueries(self.session).end_episode(claim_id, "preferences_changed", now)

    async def lock_desk(self, key):
        return await self._one(select(*desk_columns()).where(Desk.id == key).with_for_update())

    async def active_claims(self, uid, key):
        rows = await self.session.execute(select(DeskClaim.id.label("claim_id"), DeskClaim.user_id, DeskClaim.desk_id,
            DeskClaim.claimed_at).where(DeskClaim.released_at.is_(None), or_(DeskClaim.user_id == uid, DeskClaim.desk_id == key)))
        return [dict(row) for row in rows.mappings()]

    async def add_claim(self, uid, claim):
        await self.session.execute(insert(DeskClaim).values(id=claim["claim_id"], desk_id=claim["desk_id"],
            claimed_at=claim["claimed_at"], user_id=uid, interpretation_started_at=claim["claimed_at"]))

    # releasing a desk also ends any sitting episode on it
    async def close_claim(self, claim_id, now):
        await self.session.execute(update(DeskClaim).where(DeskClaim.id == claim_id).values(released_at=now))
        await ReminderQueries(self.session).end_episode(claim_id, "released", now)
