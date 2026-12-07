"""Operations: health checks and the fixed demo accounts."""
from alembic import command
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


def test_the_first_migration_creates_the_demo_accounts_with_the_readme_passwords(database, migrations):
    # Given an empty database, When the migrations build it
    command.downgrade(migrations, "base")
    command.upgrade(migrations, "head")

    # Then the three demo accounts exist with the passwords and roles the README lists
    with database.connect() as sql:
        rows = sql.execute(text("SELECT email, password, role FROM users ORDER BY email")).all()
    assert [tuple(row) for row in rows] == [
        ("alex@smartoffice.test", "demo-alex-password", "employee"),
        ("manager@smartoffice.test", "demo-manager-password", "manager"),
        ("sam@smartoffice.test", "demo-sam-password", "employee"),
    ]
