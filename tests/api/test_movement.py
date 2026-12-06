"""Movement: warning first, a cancellable 10 second countdown, then exactly one move.

In these tests the Pico and alex's dashboard are open, so a warning is received
during the first second of waiting. The countdown runs from that moment.
"""
import asyncio
from datetime import datetime, timedelta
from uuid import uuid4

import pytest

pytestmark = pytest.mark.anyio


async def start_move(alex, desk, target_mm=1000):
    response = await alex.move(desk, target_mm)
    assert response.status_code == 202, response.text
    return response.json()["command_id"]


async def uncertain_move(alex, desk, simulator, office):
    """A move whose reply from the simulator was lost, so nobody knows if it happened."""
    simulator.reply = "lost"
    command = await start_move(alex, desk)
    await office.wait(seconds=11)
    return command


# Warning and countdown


async def test_move_request_starts_with_a_warning(alex, claimed_desk, simulator):
    response = await alex.move(claimed_desk, 1000)

    assert response.status_code == 202
    assert response.json()["state"] == "warning"
    assert simulator.moves == []


async def test_warning_is_shown_on_the_pico(alex, claimed_desk, pico, office):
    command = await start_move(alex, claimed_desk)

    await office.wait(seconds=1)

    assert (pico.showing["kind"], pico.showing["command_id"]) == ("movement_warning", command)


async def test_warning_is_shown_on_the_claimants_dashboard(alex, claimed_desk, office):
    command = await start_move(alex, claimed_desk)

    await office.wait(seconds=1)

    assert [w["command_id"] for w in alex.warnings] == [command]


async def test_countdown_starts_when_both_warnings_are_received(alex, claimed_desk, office, clock):
    command = await start_move(alex, claimed_desk)

    await office.wait(seconds=1)

    status = await alex.command(command)
    assert status["state"] == "countdown"
    assert datetime.fromisoformat(status["cancel_until"]) == clock() + timedelta(seconds=10)


async def test_nothing_is_sent_during_the_ten_second_countdown(alex, claimed_desk, simulator, office):
    await start_move(alex, claimed_desk)
    await office.wait(seconds=1)

    await office.wait(seconds=9)

    assert simulator.moves == []


async def test_move_is_sent_when_the_countdown_ends(alex, claimed_desk, simulator, office):
    await start_move(alex, claimed_desk)
    await office.wait(seconds=1)

    await office.wait(seconds=10)

    assert simulator.moves == [(claimed_desk, 1000)]


async def test_desk_reaches_the_target_and_the_command_completes(alex, claimed_desk, office):
    command = await start_move(alex, claimed_desk)

    await office.wait(seconds=12)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("completed", "observed_at_target")
    assert (await alex.desk(claimed_desk))["height_mm"] == 1000


async def test_command_history_lists_every_state_it_passed(alex, claimed_desk, office):
    command = await start_move(alex, claimed_desk)

    await office.wait(seconds=12)

    states = [step["state"] for step in (await alex.command(command))["history"]]
    assert states == ["warning", "countdown", "dispatch_reserved", "moving", "completed"]


# Never sent without both warnings received


async def test_move_is_never_sent_if_the_dashboard_never_shows_the_warning(alex, claimed_desk, simulator, office):
    await alex.close_dashboard()
    command = await start_move(alex, claimed_desk)

    await office.wait(seconds=30)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("blocked", "receipt_timeout")
    assert simulator.moves == []


async def test_move_is_never_sent_if_the_pico_never_shows_the_warning(alex, claimed_desk, pico, simulator, office):
    pico.confirms = False
    command = await start_move(alex, claimed_desk)

    await office.wait(seconds=30)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("blocked", "receipt_timeout")
    assert simulator.moves == []


async def test_confirming_the_warning_again_does_not_extend_the_countdown(alex, claimed_desk, office):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=1)
    deadline = (await alex.command(command))["cancel_until"]
    warning, = alex.warnings
    await office.wait(seconds=3)

    await alex.post(f"/api/events/{warning['event_id']}/delivered",
                    {"console_id": alex.console_id, "command_id": command})

    assert (await alex.command(command))["cancel_until"] == deadline


async def test_dashboard_confirming_a_warning_for_another_command_is_refused(alex, claimed_desk, office):
    await start_move(alex, claimed_desk)
    await office.wait(seconds=1)
    warning, = alex.warnings

    response = await alex.post(f"/api/events/{warning['event_id']}/delivered",
                               {"console_id": alex.console_id, "command_id": str(uuid4())})

    assert response.status_code == 403


async def test_dashboard_that_is_not_open_cannot_confirm_a_warning(alex, claimed_desk, office):
    await alex.close_dashboard()
    command = await start_move(alex, claimed_desk)
    warning, = (await alex.get("/api/events")).json()["items"]

    response = await alex.post(f"/api/events/{warning['event_id']}/delivered",
                               {"console_id": alex.console_id, "command_id": command})

    assert response.status_code == 403


async def test_move_is_blocked_when_no_pico_is_connected(alex, claimed_desk, pico, office):
    pico.unplug()
    await office.wait(seconds=6)

    response = await alex.move(claimed_desk, 1000)

    assert (response.json()["state"], response.json()["reason"]) == ("blocked", "device_offline_or_unmapped")


async def test_unplugging_the_pico_during_the_countdown_blocks_the_move(alex, claimed_desk, pico, simulator, office):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=1)

    pico.unplug()
    await office.wait(seconds=10)

    assert (await alex.command(command))["reason"] == "device_offline"
    assert simulator.moves == []


async def test_closing_the_dashboard_during_the_countdown_blocks_the_move(alex, claimed_desk, simulator, office):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=1)

    await alex.close_dashboard()
    await office.wait(seconds=10)

    assert (await alex.command(command))["reason"] == "console_unavailable"
    assert simulator.moves == []


async def test_backend_restart_during_the_countdown_blocks_the_move(alex, claimed_desk, simulator, office, clock):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=1)

    await office.stop()
    clock.advance(seconds=3)  # the backend is down for three seconds
    await office.start()      # the Pico and the dashboard reconnect at once
    await office.wait(seconds=10)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("blocked", "device_disconnected")
    assert simulator.moves == []


# Cancelling


async def test_cancelling_during_the_countdown_stops_the_move(alex, claimed_desk, simulator, office):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=1)

    response = await alex.cancel(command)
    await office.wait(seconds=12)

    assert response.json()["state"] == "cancelled"
    assert simulator.moves == []


async def test_short_press_on_the_pico_cancels_the_move(alex, claimed_desk, pico, simulator, office):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=1)

    await pico.short_press()
    await office.wait(seconds=12)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("cancelled", "device_cancel")
    assert simulator.moves == []


async def test_cancelling_after_the_move_was_sent_is_too_late(alex, claimed_desk, office):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=11)

    response = await alex.cancel(command)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "too_late_to_cancel"


# Who may move what


async def test_employee_cannot_move_a_desk_they_have_not_claimed(alex, desk):
    response = await alex.move(desk, 1000)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "claim_required"


async def test_employee_cannot_read_another_persons_command(sam, alex, claimed_desk):
    command = await start_move(alex, claimed_desk)

    response = await sam.get(f"/api/commands/{command}")

    assert response.status_code == 403


@pytest.mark.parametrize("target_mm", [679, 1321])
async def test_target_outside_the_desk_range_is_refused(alex, claimed_desk, target_mm):
    response = await alex.move(claimed_desk, target_mm)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "target_out_of_range"


async def test_move_to_the_current_height_does_nothing(alex, claimed_desk, simulator):
    response = await alex.move(claimed_desk, 720)

    assert (response.json()["state"], response.json()["reason"]) == ("no_op", "already_at_target")
    assert simulator.moves == []


async def test_releasing_the_claim_during_the_countdown_blocks_the_move(manager, alex, claimed_desk,
                                                                       simulator, office):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=1)

    await alex.release(claimed_desk)
    await office.wait(seconds=10)

    assert (await manager.command(command))["reason"] == "claim_changed"
    assert simulator.moves == []


# Desk faults block movement


async def test_desk_in_error_blocks_movement(alex, claimed_desk, simulator, office):
    simulator.set(claimed_desk, anti_collision=True)
    await office.wait(seconds=1)

    response = await alex.move(claimed_desk, 1000)

    assert (response.json()["state"], response.json()["reason"]) == ("blocked", "error")


async def test_fault_during_the_countdown_blocks_the_move(alex, claimed_desk, simulator, office):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=1)

    simulator.set(claimed_desk, overload_up=True)
    await office.wait(seconds=10)

    assert (await alex.command(command))["reason"] == "error"
    assert simulator.moves == []


async def test_stale_desk_blocks_movement(alex, claimed_desk, simulator, office):
    simulator.reachable = False
    await office.wait(seconds=5)

    response = await alex.move(claimed_desk, 1000)

    assert (response.json()["state"], response.json()["reason"]) == ("blocked", "stale")


async def test_collision_while_moving_fails_the_command(alex, claimed_desk, simulator, office):
    simulator.moves_instantly = False
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=11)

    simulator.set(claimed_desk, height_mm=800, anti_collision=True)
    await office.wait(seconds=1)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("failed", "observed_collision")


async def test_move_that_does_not_settle_within_35_seconds_becomes_uncertain(alex, claimed_desk, simulator, office):
    simulator.moves_instantly = False  # the desk never reaches the target
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=11)

    await office.wait(seconds=36)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("uncertain", "settle_timeout")


async def test_losing_sight_of_a_moving_desk_makes_the_move_uncertain(alex, claimed_desk, simulator, office):
    simulator.moves_instantly = False
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=11)
    simulator.set(claimed_desk, height_mm=800, speed_mm_s=30)
    await office.wait(seconds=1)

    simulator.reachable = False
    await office.wait(seconds=6)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("uncertain", "observations_interrupted")


async def test_reading_that_started_before_the_move_was_accepted_does_not_complete_it(alex, claimed_desk, simulator,
                                                                                     office):
    simulator.moves_instantly = False
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=11)  # the move was accepted during this last second
    simulator.set(claimed_desk, height_mm=1000)

    await office.run_background_loops()  # a reading taken at the same moment as the acceptance

    assert (await alex.command(command))["state"] == "moving"


@pytest.mark.parametrize("cancel_first", [True, False], ids=["cancel first", "dispatch first"])
async def test_cancel_at_the_moment_the_countdown_ends_sends_at_most_once(alex, claimed_desk, simulator, office,
                                                                         clock, cancel_first):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=10)
    clock.advance(seconds=1)  # the countdown has just ended

    cancel, dispatch = alex.cancel(command), office.run_background_loops()
    results = await asyncio.gather(*((cancel, dispatch) if cancel_first else (dispatch, cancel)))
    cancelled = results[0 if cancel_first else 1]

    assert (cancelled.status_code, len(simulator.moves)) in ((200, 0), (409, 1))


async def test_closing_the_dashboard_after_the_move_is_reserved_still_blocks_it(alex, claimed_desk, simulator,
                                                                               office, clock):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=10)
    clock.advance(seconds=1)

    await office.dispatch_in_two_steps(between=alex.close_dashboard)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("blocked", "console_unavailable")
    assert simulator.moves == []


# One move per request and per desk


async def test_same_request_id_twice_creates_one_move(alex, claimed_desk, simulator, office):
    request_id = uuid4()

    first = await alex.move(claimed_desk, 1000, request_id)
    second = await alex.move(claimed_desk, 1000, request_id)
    await office.wait(seconds=12)

    assert first.json()["command_id"] == second.json()["command_id"]
    assert simulator.moves == [(claimed_desk, 1000)]


async def test_same_request_id_sent_twice_at_once_creates_one_move(alex, claimed_desk):
    request_id = uuid4()

    first, second = await asyncio.gather(alex.move(claimed_desk, 1000, request_id),
                                         alex.move(claimed_desk, 1000, request_id))

    assert first.status_code == second.status_code == 202
    assert first.json()["command_id"] == second.json()["command_id"]


async def test_same_request_id_with_a_different_height_is_refused(alex, claimed_desk):
    request_id = uuid4()
    await alex.move(claimed_desk, 1000, request_id)

    response = await alex.move(claimed_desk, 1100, request_id)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "request_id_conflict"


async def test_second_move_while_one_is_active_is_refused(alex, claimed_desk):
    await start_move(alex, claimed_desk)

    response = await alex.move(claimed_desk, 1100)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "desk_has_active_command"


async def test_two_different_moves_at_once_create_one_command(alex, claimed_desk):
    responses = await asyncio.gather(alex.move(claimed_desk, 1000), alex.move(claimed_desk, 1100))

    assert sorted(r.status_code for r in responses) == [202, 409]


# Unknown outcome becomes uncertain


@pytest.mark.parametrize("reply, reason", [
    pytest.param("lost", "unconfirmed_put", id="reply lost"),
    pytest.param("wrong_height", "target_mismatch", id="reply with another height"),
])
async def test_unclear_reply_from_the_simulator_makes_the_move_uncertain(alex, claimed_desk, simulator, office,
                                                                          reply, reason):
    simulator.reply = reply
    command = await start_move(alex, claimed_desk)

    await office.wait(seconds=12)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("uncertain", reason)


async def test_backend_crash_after_reserving_the_move_makes_it_uncertain(alex, claimed_desk, simulator, office):
    simulator.reply = "crash_before_sending"
    command = await start_move(alex, claimed_desk)
    with pytest.raises(simulator.BackendCrashed):
        await office.wait(seconds=11)

    simulator.reply = "accept"
    await office.restart()
    await office.wait(seconds=5)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("uncertain", "reservation_without_result")
    assert simulator.moves == []


async def test_backend_crash_while_sending_the_move_does_not_send_it_again(alex, claimed_desk, simulator, office):
    simulator.reply = "crash"
    command = await start_move(alex, claimed_desk)
    with pytest.raises(simulator.BackendCrashed):
        await office.wait(seconds=11)

    simulator.reply = "accept"
    await office.restart()
    await office.wait(seconds=5)

    status = await alex.command(command)
    assert (status["state"], status["reason"]) == ("uncertain", "reservation_without_result")
    assert simulator.moves == [(claimed_desk, 1000)]


async def test_uncertain_move_blocks_new_moves_on_that_desk(alex, claimed_desk, simulator, office):
    await uncertain_move(alex, claimed_desk, simulator, office)

    response = await alex.move(claimed_desk, 720)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "desk_has_active_command"


async def test_manager_resolves_an_uncertain_move_once_the_desk_is_seen_still(manager, alex, claimed_desk,
                                                                              simulator, office):
    command = await uncertain_move(alex, claimed_desk, simulator, office)
    await office.wait(seconds=2)

    response = await manager.resolve(command)

    assert response.status_code == 200
    assert (response.json()["state"], response.json()["reason"]) == ("reviewed", "manager_reconciled")


async def test_uncertain_move_cannot_be_resolved_before_two_still_observations(manager, alex, claimed_desk,
                                                                              simulator, office):
    command = await uncertain_move(alex, claimed_desk, simulator, office)

    response = await manager.resolve(command)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "two_stationary_observations_required"


async def test_resolving_needs_a_note(manager, alex, claimed_desk, simulator, office):
    command = await uncertain_move(alex, claimed_desk, simulator, office)
    await office.wait(seconds=2)

    response = await manager.resolve(command, note="")

    assert response.status_code == 422


async def test_move_that_is_not_uncertain_cannot_be_resolved(manager, alex, claimed_desk, office):
    command = await start_move(alex, claimed_desk)
    await office.wait(seconds=12)

    response = await manager.resolve(command)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "command_not_uncertain"


async def test_desk_can_move_again_after_its_uncertain_move_is_resolved(manager, alex, claimed_desk,
                                                                       simulator, office):
    command = await uncertain_move(alex, claimed_desk, simulator, office)
    await office.wait(seconds=2)
    await manager.resolve(command)

    response = await alex.move(claimed_desk, 720)

    assert response.status_code == 202
