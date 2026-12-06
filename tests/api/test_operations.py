"""Operations: health checks and repeatable demo accounts."""
import pytest
from sqlalchemy import text

pytestmark = pytest.mark.anyio


async def test_live_check_answers_without_signing_in(office):
    response = await office.request("GET", "/api/health/live")

    assert response.json() == {"status": "live"}


async def test_ready_check_answers_when_the_database_is_migrated(office):
    response = await office.request("GET", "/api/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


async def test_ready_check_fails_when_the_database_is_not_at_the_newest_migration(office):
    # Given a database whose recorded migration is not the newest one
    sessions = office.app.state.database.sessions
    async with sessions.begin() as session:  # PLUMBING: there is no API to change the schema version
        head = await session.scalar(text("SELECT version_num FROM alembic_version"))
        await session.execute(text("UPDATE alembic_version SET version_num = 'older'"))
    try:
        # When the readiness check runs
        response = await office.request("GET", "/api/health/ready")
    finally:
        async with sessions.begin() as session:
            await session.execute(text("UPDATE alembic_version SET version_num = :head"), {"head": head})

    # Then it reports the database as not ready
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unready"


async def test_api_responses_are_not_cached(office):
    response = await office.request("GET", "/api/health/live")

    assert response.headers["cache-control"] == "private, no-store"


async def test_seeded_demo_manager_can_sign_in(office, seed_demo_accounts):
    await seed_demo_accounts("demo password")

    response = await office.browser("demo-manager").sign_in("demo password")

    assert response.json()["role"] == "manager"


async def test_seeding_demo_accounts_twice_is_harmless(office, seed_demo_accounts):
    await seed_demo_accounts("demo password")

    await seed_demo_accounts("demo password")

    assert (await office.browser("demo-alex").sign_in("demo password")).status_code == 200


async def test_seeding_again_keeps_an_existing_password(office, seed_demo_accounts):
    await seed_demo_accounts("first password")

    await seed_demo_accounts("second password")

    assert (await office.browser("demo-sam").sign_in("first password")).status_code == 200
