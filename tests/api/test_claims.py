"""Desk claims: one claim per person, one claimant per desk, claim and release."""
import asyncio

import pytest

pytestmark = pytest.mark.anyio


async def test_employee_claims_a_free_desk(alex, desk):
    response = await alex.claim(desk)

    assert response.status_code == 200
    assert response.json()["desk_id"] == desk


async def test_claimed_desk_shows_as_claimed_by_me(alex, desk):
    await alex.claim(desk)

    view = await alex.desk(desk)

    assert view["claimed"] and view["claimed_by_me"]


async def test_others_see_the_desk_as_claimed_by_someone_else(alex, sam, desk):
    await alex.claim(desk)

    view = await sam.desk(desk)

    assert view["claimed"] and not view["claimed_by_me"] and not view["available_to_claim"]


async def test_second_user_cannot_claim_a_claimed_desk(alex, sam, desk):
    await alex.claim(desk)

    response = await sam.claim(desk)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "claim_conflict"


async def test_user_cannot_hold_two_claims(alex, claimed_desk, desk):
    response = await alex.claim(desk)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "claim_conflict"


async def test_user_with_a_claim_sees_other_desks_as_unavailable(alex, claimed_desk, desk):
    view = await alex.desk(desk)

    assert not view["available_to_claim"]


async def test_claiming_your_own_desk_again_returns_the_same_claim(alex, desk):
    first = await alex.claim(desk)

    again = await alex.claim(desk)

    assert again.status_code == 200
    assert again.json()["claim_id"] == first.json()["claim_id"]


async def test_two_people_claiming_one_desk_at_once_get_one_claim(alex, sam, desk):
    responses = await asyncio.gather(alex.claim(desk), sam.claim(desk))

    assert sorted(r.status_code for r in responses) == [200, 409]


async def test_claimant_releases_their_desk(alex, claimed_desk):
    response = await alex.release(claimed_desk)

    assert response.status_code == 204
    assert not (await alex.desk(claimed_desk))["claimed"]


async def test_released_desk_can_be_claimed_by_someone_else(alex, sam, claimed_desk):
    await alex.release(claimed_desk)

    response = await sam.claim(claimed_desk)

    assert response.status_code == 200


async def test_only_the_claimant_can_release_a_desk(alex, sam, claimed_desk):
    response = await sam.release(claimed_desk)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "owner_required"
    assert (await alex.desk(claimed_desk))["claimed_by_me"]


async def test_desk_in_error_cannot_be_claimed(alex, desk, simulator, office):
    simulator.set(desk, anti_collision=True)
    await office.wait(seconds=1)

    response = await alex.claim(desk)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "desk_unavailable"


async def test_moving_desk_cannot_be_claimed(alex, desk, simulator, office):
    simulator.set(desk, speed_mm_s=30)
    await office.wait(seconds=1)

    response = await alex.claim(desk)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "desk_unavailable"


async def test_offline_desk_cannot_be_claimed(alex, desk, simulator, office):
    simulator.unplug(desk)
    await office.wait(seconds=1)

    response = await alex.claim(desk)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "desk_unavailable"


async def test_claiming_an_unknown_desk_is_not_found(alex):
    response = await alex.claim("no-such-desk")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_desk"


async def test_others_do_not_see_who_claimed_a_desk(sam, alex, claimed_desk):
    view = await sam.desk(claimed_desk)

    assert {"user_id", "claimant", "email", "claim_id", "sit_mm"}.isdisjoint(view)


async def test_releasing_a_desk_twice_is_refused(alex, claimed_desk):
    await alex.release(claimed_desk)

    response = await alex.release(claimed_desk)

    assert response.status_code == 403


async def test_desk_with_stale_data_cannot_be_claimed(alex, desk, simulator, office):
    simulator.reachable = False
    await office.wait(seconds=5)

    response = await alex.claim(desk)

    assert response.status_code == 409


async def test_desk_with_an_unrecognised_status_cannot_be_claimed(alex, desk, simulator, office):
    simulator.set(desk, source_status="Calibrating")
    await office.wait(seconds=1)

    response = await alex.claim(desk)

    assert response.status_code == 409
