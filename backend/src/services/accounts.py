from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
from uuid import UUID, uuid4

from itsdangerous import BadData, URLSafeTimedSerializer

from src.repositories.accounts import ClaimConflict
from src.services.monitoring import UnknownDesk, desk_view


# a sign in lasts eight hours
SESSION_SECONDS = 8 * 60 * 60


class AccountError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def unauthenticated():
    return AccountError(401, "unauthenticated", "Sign in to continue")


def conflict():
    return AccountError(409, "claim_conflict", "This desk or account already has an active claim")


# who made a request with their session and csrf token
@dataclass(frozen=True)
class Actor:
    user_id: UUID
    session_id: UUID
    role: str
    csrf_token: str

    def public(self):
        return dict(user_id=self.user_id, role=self.role, csrf_token=self.csrf_token)


class Accounts:
    # signs cookies and derives csrf tokens from the app secret
    def __init__(self, repository, secret, clock=lambda: datetime.now(UTC)):
        self.repository = repository
        self.clock = clock
        self.signer = URLSafeTimedSerializer(secret, salt="smartoffice-session", signer_kwargs={"digest_method": hashlib.sha256})
        self.csrf_key = hmac.digest(secret.encode(), b"smartoffice-csrf", "sha256")

    def _actor(self, uid, sid, role):
        return Actor(uid, sid, role, hmac.digest(self.csrf_key, sid.bytes, "sha256").hex())

    # compares the plain password in constant time then starts a session
    async def login(self, email, password):
        async with self.repository.transaction() as db:
            user = await db.credentials(email.strip().lower())
        if not user or not hmac.compare_digest(user["password"].encode(), password.encode()):
            raise AccountError(401, "invalid_login", "Email or password is incorrect")
        uid, sid, now = user["user_id"], uuid4(), self.clock()
        async with self.repository.transaction() as db:
            await db.start_session(sid, uid, now, now + timedelta(seconds=SESSION_SECONDS))
        return self._actor(uid, sid, user["role"]), self.signer.dumps([uid.hex, sid.hex])

    # checks the cookie signature and that the session still exists
    async def restore(self, cookie):
        if not cookie:
            raise unauthenticated()
        try:
            uid, sid = (UUID(value) for value in self.signer.loads(cookie, max_age=SESSION_SECONDS))
        except (BadData, TypeError, ValueError):
            raise unauthenticated() from None
        async with self.repository.transaction() as db:
            role = await db.role(sid, uid, self.clock())
        if role is None:
            raise unauthenticated()
        return self._actor(uid, sid, role)

    @staticmethod
    def require_manager(actor):
        if actor.role != "manager":
            raise AccountError(403, "manager_required", "Manager access required")

    async def logout(self, actor):
        async with self.repository.transaction() as db:
            await db.end_session(actor.session_id)

    async def preferences(self, actor, values=None):
        async with self.repository.transaction() as db:
            current = await db.preferences(actor.user_id, lock=values is not None)
            if values is None or values == current:
                return current
            if not (680 <= values["sit_mm"] < values["stand_mm"] <= 1320 and
                    0 < values["sit_limit_min"] <= 2147483647):
                raise AccountError(422, "invalid_preferences", "Use heights from 680 to 1320 mm, sitting below standing, and positive minutes")
            await db.save_preferences(actor.user_id, values, self.clock())
            return values

    # claims or releases a desk while holding locks so two people cannot race
    # only a fresh still desk without faults can be claimed
    async def ownership(self, actor, key, *, release=False):
        uid = actor.user_id
        try:
            async with self.repository.transaction() as db:
                await db.preferences(uid, lock=True)
                desk = await db.lock_desk(key)
                if desk is None:
                    raise UnknownDesk()
                claims = await db.active_claims(uid, key)
                own = next((c for c in claims if c["user_id"] == uid and c["desk_id"] == key), None)
                now = self.clock()
                if release:
                    if not own:
                        raise AccountError(403, "owner_required", "Only the current claimant can release this desk")
                    await db.close_claim(own["claim_id"], now)
                    return
                if own:
                    return {k: own[k] for k in ("claim_id", "desk_id", "claimed_at")}
                if claims:
                    raise conflict()
                if not desk_view(desk, now)["actionable"]:
                    raise AccountError(409, "desk_unavailable", "A fresh, stationary, fault-free desk is required")
                claim = dict(claim_id=uuid4(), desk_id=key, claimed_at=now)
                await db.add_claim(uid, claim)
                return claim
        except ClaimConflict:
            raise conflict() from None
