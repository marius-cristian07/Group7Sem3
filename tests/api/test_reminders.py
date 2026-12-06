"""Sitting reminders: continuous sitting by the claimant is timed against their limit.

In these tests alex's sitting limit is one minute. Alex claims the desk at the start
and is the operator, so the shared Pico shows alex's reminders.
"""
import pytest

pytestmark = pytest.mark.anyio


@pytest.fixture
async def sitting_desk(alex, claimed_desk):
    """alex's claimed desk at sitting height, with alex's sitting limit set to one minute."""
    await alex.save_preferences(sit_limit_min=1)
    return claimed_desk


async def test_dashboard_shows_how_long_the_claimant_has_been_sitting(alex, sitting_desk, office):
    await office.wait(seconds=10)

    assert (await alex.desk(sitting_desk))["sitting"]["seconds"] == 9


async def test_only_the_claimant_sees_their_sitting_time(sam, alex, sitting_desk, office):
    await office.wait(seconds=10)

    assert (await sam.desk(sitting_desk))["sitting"] is None


async def test_no_reminder_before_the_sitting_limit(alex, sitting_desk, pico, office):
    await office.wait(seconds=50)

    assert pico.showing is None
    assert (await alex.desk(sitting_desk))["sitting"]["reminder"] is None


async def test_reminder_appears_on_the_pico_after_the_sitting_limit(alex, sitting_desk, pico, office):
    await office.wait(seconds=70)

    assert pico.showing["kind"] == "sitting_reminder"


async def test_dashboard_shows_the_reminder_once_the_pico_has_it(alex, sitting_desk, office):
    await office.wait(seconds=70)

    assert (await alex.desk(sitting_desk))["sitting"]["reminder"] == "delivered"


async def test_dashboard_shows_the_reminder_as_waiting_while_the_pico_is_unplugged(alex, sitting_desk,
                                                                                   pico, office):
    pico.unplug()

    await office.wait(seconds=70)

    assert (await alex.desk(sitting_desk))["sitting"]["reminder"] == "pending"


async def test_short_press_acknowledges_the_reminder(alex, sitting_desk, pico, office):
    await office.wait(seconds=70)

    await pico.short_press()

    assert (await alex.desk(sitting_desk))["sitting"]["reminder"] == "acknowledge"
    assert await pico.look() is None


async def test_acknowledged_reminder_does_not_return_while_still_sitting(alex, sitting_desk, pico, office):
    await office.wait(seconds=70)
    await pico.short_press()

    await office.wait(minutes=3)

    assert pico.showing is None


async def test_long_press_snoozes_the_reminder(alex, sitting_desk, pico, office):
    await office.wait(seconds=70)

    await pico.long_press()

    assert (await alex.desk(sitting_desk))["sitting"]["reminder"] == "snooze"
    assert await pico.look() is None


async def test_snoozed_reminder_returns_after_ten_minutes(alex, sitting_desk, pico, office):
    await office.wait(seconds=70)
    first = (await pico.look())["event_id"]
    await pico.long_press()

    await office.wait(minutes=9, seconds=50)
    assert pico.showing is None
    await office.wait(seconds=20)

    assert pico.showing["kind"] == "sitting_reminder"
    assert pico.showing["event_id"] != first


async def test_standing_up_ends_the_sitting_time(alex, sitting_desk, simulator, office):
    await office.wait(seconds=10)

    simulator.set(sitting_desk, height_mm=1100)
    await office.wait(seconds=1)

    assert (await alex.desk(sitting_desk))["sitting"] is None


async def test_sitting_time_starts_again_after_standing_up(alex, sitting_desk, simulator, office):
    await office.wait(seconds=20)
    simulator.set(sitting_desk, height_mm=1100)
    await office.wait(seconds=1)

    simulator.set(sitting_desk, height_mm=720)
    await office.wait(seconds=5)

    assert (await alex.desk(sitting_desk))["sitting"]["seconds"] == 4


async def test_standing_up_clears_an_unanswered_reminder(alex, sitting_desk, pico, simulator, office):
    await office.wait(seconds=70)

    simulator.set(sitting_desk, height_mm=1100)
    await office.wait(seconds=1)

    assert await pico.look() is None


async def test_releasing_the_desk_clears_an_unanswered_reminder(alex, sitting_desk, pico, office):
    await office.wait(seconds=70)

    await alex.release(sitting_desk)

    assert await pico.look() is None


async def test_changing_preferences_starts_the_sitting_time_again(alex, sitting_desk, office):
    await office.wait(seconds=30)

    await alex.save_preferences(sit_limit_min=2)
    await office.wait(seconds=1)

    assert (await alex.desk(sitting_desk))["sitting"]["seconds"] == 0


async def test_reminder_survives_a_backend_restart(alex, sitting_desk, pico, office):
    await office.wait(seconds=70)
    before = (await pico.look())["event_id"]

    await office.restart()

    assert (await pico.look())["event_id"] == before


async def test_sitting_time_keeps_counting_across_a_backend_restart(alex, sitting_desk, pico, office):
    await office.wait(seconds=40)

    await office.restart()
    await office.wait(seconds=30)

    assert pico.showing["kind"] == "sitting_reminder"


@pytest.mark.parametrize("changes", [
    pytest.param({"speed_mm_s": 30}, id="moving"),
    pytest.param({"anti_collision": True}, id="error"),
    pytest.param({"source_status": "Calibrating"}, id="unknown status"),
])
async def test_reminder_is_cleared_when_the_desk_stops_reading_as_seated(alex, sitting_desk, pico, simulator, office,
                                                                         changes):
    await office.wait(seconds=70)

    simulator.set(sitting_desk, **changes)
    await office.wait(seconds=1)

    assert await pico.look() is None


async def test_reminder_is_cleared_when_the_desk_goes_offline(alex, sitting_desk, pico, simulator, office):
    await office.wait(seconds=70)

    simulator.unplug(sitting_desk)
    await office.wait(seconds=1)

    assert await pico.look() is None


async def test_reminder_is_cleared_when_the_desk_data_turns_stale(alex, sitting_desk, pico, simulator, office):
    await office.wait(seconds=70)

    simulator.reachable = False
    await office.wait(seconds=6)

    assert await pico.look() is None


async def test_answering_a_cleared_reminder_is_refused(alex, sitting_desk, pico, simulator, office):
    await office.wait(seconds=70)
    await pico.look()
    simulator.set(sitting_desk, height_mm=1100)
    await office.wait(seconds=1)

    response = await pico.respond("snooze")

    assert response.status_code == 409


async def test_snoozed_reminder_cannot_then_be_acknowledged(alex, sitting_desk, pico, office):
    await office.wait(seconds=70)
    await pico.long_press()

    response = await pico.respond("acknowledge")

    assert response.status_code == 409
