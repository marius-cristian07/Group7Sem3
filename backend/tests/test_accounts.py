from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

from fastapi import FastAPI
import httpx
import pytest

from src.api.auth import BrowserAuth, routes
from src.services.accounts import AccountError, Accounts, Actor
from src.services.monitoring import FLAGS, desk_view


NOW = datetime(2026, 12, 2, tzinfo=UTC)
HEALTHY = dict(available=True, continuity="fresh", last_seen_at=NOW, source_status="Normal",
               speed_mm_s=0, height_mm=900, **dict.fromkeys(FLAGS, False))


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
def ownership():
    queries = AsyncMock()
    queries.active_claims.return_value = []
    @asynccontextmanager
    async def transaction():
        yield queries
    return Accounts(Mock(transaction=transaction), uuid4().hex, clock=lambda: NOW), queries


@pytest.mark.anyio
@pytest.mark.parametrize("changes", [
    {"available":False}, {"continuity":"offline"}, {"continuity":"unknown"},
    {"last_seen_at":NOW - timedelta(seconds=5)}, {"speed_mm_s":32}, {"position_lost":True},
    {"source_status":"Collision"}, {"source_status":"Unrecognized"}, {"height_mm":None},
])
async def test_unusable_observation_prevents_claim(ownership, changes):
    accounts, queries = ownership
    queries.lock_desk.return_value = HEALTHY | changes
    actor = Actor(uuid4(), uuid4(), "employee", "")
    with pytest.raises(AccountError) as caught:
        await accounts.ownership(actor, "desk")
    assert caught.value.status == 409 and caught.value.code == "desk_unavailable"
    queries.add_claim.assert_not_awaited()


def test_desk_claim_status_is_independent_of_claim_eligibility():
    viewer, other = uuid4(), uuid4()
    for claimant in (None, viewer, other):
        row = HEALTHY | dict(continuity="offline", claimant=claimant, viewer_has_claim=True,
                             sit_mm=720, stand_mm=1150)
        view = desk_view(row, NOW, viewer)
        assert view["claimed"] == (claimant is not None)
        assert view["claimed_by_me"] == (claimant == viewer)
        assert not view["available_to_claim"]
        assert "claimant" not in view


def test_claim_midpoint_includes_equality_without_overriding_freshness_or_faults():
    uid = uuid4()
    claimed = HEALTHY | dict(sit_mm=700, stand_mm=1100, claimant=uid)
    assert desk_view(HEALTHY, NOW)["status"] == "seated"
    assert desk_view(claimed, NOW, uid)["status"] == "standing"
    assert desk_view(claimed | {"height_mm":899}, NOW, uid)["status"] == "seated"
    assert desk_view(claimed | {"anti_collision":True}, NOW, uid)["status"] == "error"
    assert desk_view(claimed, NOW + timedelta(seconds=5), uid)["status"] == "stale"


@pytest.mark.anyio
async def test_https_cookie_and_cross_origin_login():
    accounts = AsyncMock()
    accounts.login.return_value = (Actor(uuid4(), uuid4(), "employee", "csrf"), "signed")
    app = FastAPI()
    app.include_router(routes(BrowserAuth(accounts)))
    # Production maps this service exception to a 403 envelope in the composition root.
    async with httpx.AsyncClient(base_url="https://office.test", transport=httpx.ASGITransport(app=app)) as client:
        data = {"email":"person@office.test", "password":"example"}
        with pytest.raises(AccountError) as denied:
            await client.post("/api/auth/login", json=data, headers={"Origin":"https://other.test"})
        assert denied.value.status == 403
        response = await client.post("/api/auth/login", json=data, headers={"Origin":"https://office.test"})
        assert response.status_code == 200 and "; secure" in response.headers["set-cookie"].lower()
