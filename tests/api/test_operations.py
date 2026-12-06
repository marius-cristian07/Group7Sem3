"""Operations: health checks and repeatable demo accounts."""
import pytest

pytestmark = pytest.mark.anyio


async def test_live_check_answers_without_signing_in(office):
    response = await office.request("GET", "/api/health/live")

    assert response.json() == {"status": "live"}


async def test_ready_check_answers_when_the_database_is_migrated(office):
    response = await office.request("GET", "/api/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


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
