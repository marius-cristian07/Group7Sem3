"""Cleaning schedules: windows in Copenhagen time that raise the desks, then return them.

The tests start on Wednesday 2 December 2026 at 10:00 in Copenhagen (09:00 UTC). The manager
is the operator, with the dashboard open and the Pico connected.
"""
from datetime import UTC, datetime
from uuid import uuid4

import pytest

pytestmark = pytest.mark.anyio


async def one_minute_schedule(manager, **changes):
    """A schedule whose window lasts one minute and does not start during the test."""
    response = await manager.save_schedule(start_local="18:00", end_local="18:01", **changes)
    assert response.status_code == 201, response.text
    return response.json()["schedule_id"]


async def run_now(manager, schedule_id):
    response = await manager.run_now(schedule_id)
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


def utc(text):
    return datetime.fromisoformat(text).astimezone(UTC)


# Saving, previewing, editing and deleting


async def test_manager_saves_a_schedule(manager):
    await manager.save_schedule(weekdays=[1, 3], start_local="19:00", end_local="05:30")

    saved, = (await manager.get("/api/schedules")).json()["items"]

    assert (saved["weekdays"], saved["start_local"], saved["end_local"]) == ([1, 3], "19:00", "05:30")


async def test_schedule_heights_default_to_1150_and_720_mm(manager):
    await manager.post("/api/schedules", {"scope": {"all": True}, "timezone": "Europe/Copenhagen",
                                          "weekdays": [1], "start_local": "18:00", "end_local": "06:00"})

    saved, = (await manager.get("/api/schedules")).json()["items"]

    assert (saved["raise_mm"], saved["return_mm"]) == (1150, 720)


async def test_schedule_timezone_is_fixed_to_copenhagen(manager):
    response = await manager.save_schedule(timezone="Europe/London")

    assert response.status_code == 422


@pytest.mark.parametrize("changes", [
    pytest.param({"start_local": "18:00", "end_local": "18:00"}, id="start equals end"),
    pytest.param({"raise_mm": 900, "return_mm": 900}, id="return not below raise"),
    pytest.param({"raise_mm": 1400}, id="raise above 1320 mm"),
    pytest.param({"weekdays": []}, id="no weekdays"),
    pytest.param({"weekdays": [1, 1]}, id="same weekday twice"),
    pytest.param({"start_local": "25:00"}, id="not a time"),
])
async def test_invalid_schedule_is_rejected(manager, changes):
    response = await manager.save_schedule(**changes)

    assert response.status_code == 422


async def test_preview_shows_the_next_window_in_utc(manager):
    response = await manager.post("/api/schedules/preview", {
        "scope": {"all": True}, "timezone": "Europe/Copenhagen", "weekdays": [1, 2, 3, 4, 5],
        "start_local": "18:00", "end_local": "06:00"})

    window = response.json()
    assert (utc(window["start_utc"]), utc(window["end_utc"])) == (datetime(2026, 12, 2, 17, tzinfo=UTC),
                                                                  datetime(2026, 12, 3, 5, tzinfo=UTC))


async def test_preview_skips_days_that_are_not_selected(manager):
    response = await manager.post("/api/schedules/preview", {
        "scope": {"all": True}, "timezone": "Europe/Copenhagen", "weekdays": [1],
        "start_local": "18:00", "end_local": "06:00"})

    assert utc(response.json()["start_utc"]) == datetime(2026, 12, 7, 17, tzinfo=UTC)


async def test_preview_flags_a_start_time_skipped_by_the_spring_clock_change(manager, clock):
    clock.now = datetime(2027, 3, 27, 12, tzinfo=UTC)  # the clocks go forward at 02:00 on Sunday 28 March
    await manager.sign_in()

    response = await manager.post("/api/schedules/preview", {
        "scope": {"all": True}, "timezone": "Europe/Copenhagen", "weekdays": [7],
        "start_local": "02:30", "end_local": "04:00"})

    assert response.json()["adjustment"] == "nonexistent_start"
    assert utc(response.json()["start_utc"]) == datetime(2027, 3, 28, 1, tzinfo=UTC)


async def test_preview_moves_a_return_time_skipped_by_the_spring_clock_change(manager, clock):
    clock.now = datetime(2027, 3, 27, 12, tzinfo=UTC)  # the clocks go forward at 02:00 on Sunday 28 March
    await manager.sign_in()

    response = await manager.post("/api/schedules/preview", {
        "scope": {"all": True}, "timezone": "Europe/Copenhagen", "weekdays": [7],
        "start_local": "01:00", "end_local": "02:20"})

    assert response.json()["adjustment"] == "adjusted_return"
    assert utc(response.json()["end_utc"]) == datetime(2027, 3, 28, 1, tzinfo=UTC)  # 03:00 summer time


async def test_preview_uses_the_first_of_two_repeated_times_in_autumn(manager, clock):
    clock.now = datetime(2027, 10, 30, 12, tzinfo=UTC)  # the clocks go back at 03:00 on Sunday 31 October
    await manager.sign_in()

    response = await manager.post("/api/schedules/preview", {
        "scope": {"all": True}, "timezone": "Europe/Copenhagen", "weekdays": [7],
        "start_local": "02:20", "end_local": "03:20"})

    window = response.json()
    assert (utc(window["start_utc"]), utc(window["end_utc"])) == (datetime(2027, 10, 31, 0, 20, tzinfo=UTC),
                                                                   datetime(2027, 10, 31, 2, 20, tzinfo=UTC))


async def test_manager_edits_a_schedule(manager):
    schedule = (await manager.save_schedule()).json()["schedule_id"]

    await manager.save_schedule(schedule, start_local="19:30", raise_mm=1200)

    saved, = (await manager.get("/api/schedules")).json()["items"]
    assert (saved["start_local"], saved["raise_mm"]) == ("19:30", 1200)


async def test_editing_an_unknown_schedule_is_not_found(manager):
    response = await manager.save_schedule(uuid4())

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_schedule"


async def test_disabling_a_schedule_keeps_it_but_inactive(manager):
    # Given a saved schedule
    schedule = (await manager.save_schedule()).json()["schedule_id"]

    # When the manager saves it as not active
    response = await manager.save_schedule(schedule, active=False)

    # Then it is still listed, switched off
    assert response.status_code == 200
    saved, = (await manager.get("/api/schedules")).json()["items"]
    assert saved["active"] is False


async def test_deleting_a_schedule_removes_it(manager):
    # Given a saved schedule
    schedule = (await manager.save_schedule()).json()["schedule_id"]

    # When the manager deletes it
    response = await manager.delete(f"/api/schedules/{schedule}")

    # Then it is gone
    assert response.status_code == 204
    assert (await manager.get("/api/schedules")).json()["items"] == []


async def test_deleting_a_schedule_keeps_its_past_runs(manager):
    # Given a schedule that has already run
    schedule = await one_minute_schedule(manager)
    run = await run_now(manager, schedule)

    # When the manager deletes the schedule
    await manager.delete(f"/api/schedules/{schedule}")

    # Then the run is still in the history
    assert (await manager.get(f"/api/cleaning-runs/{run}")).status_code == 200
    assert run in [r["run_id"] for r in (await manager.get("/api/cleaning-runs")).json()["items"]]


async def test_deleting_an_unknown_schedule_is_not_found(manager):
    response = await manager.delete(f"/api/schedules/{uuid4()}")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_schedule"


# Run now: raise, then return when the window ends


async def test_run_now_raises_every_desk(manager, simulator, office):
    run = await run_now(manager, await one_minute_schedule(manager))

    await office.wait(seconds=12)

    assert set((await manager.results(run)).values()) == {("completed", "observed_at_target")}
    assert all(simulator.height(d) == 1150 for d in simulator.desks)


async def test_run_returns_the_desks_when_its_window_ends(manager, simulator, office):
    run = await run_now(manager, await one_minute_schedule(manager))

    await office.wait(minutes=1, seconds=30)

    assert set((await manager.results(run, "return")).values()) == {("completed", "observed_at_target")}
    assert all(simulator.height(d) == 720 for d in simulator.desks)


async def test_run_uses_the_schedules_heights(manager, simulator, office):
    run = await run_now(manager, await one_minute_schedule(manager, raise_mm=1200, return_mm=750))

    await office.wait(minutes=1, seconds=30)

    assert {height for _, height in simulator.moves} == {1200, 750}


async def test_desk_in_error_is_left_out_of_the_raise_with_its_reason(manager, simulator, office):
    simulator.set("desk-2", anti_collision=True)
    await office.wait(seconds=1)

    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=12)

    results = await manager.results(run)
    assert results["desk-2"] == ("blocked", "error")
    assert results["desk-1"] == ("completed", "observed_at_target")


async def test_desk_that_was_not_raised_is_skipped_on_return(manager, simulator, office):
    simulator.set("desk-2", anti_collision=True)
    await office.wait(seconds=1)

    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(minutes=1, seconds=30)

    assert (await manager.results(run, "return"))["desk-2"] == ("skipped", "raise_not_completed")


async def test_desk_claimed_during_the_window_is_not_returned(sam, manager, simulator, office):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=12)

    await sam.claim("desk-1")
    await office.wait(minutes=1, seconds=20)

    assert (await manager.results(run, "return"))["desk-1"] == ("skipped", "intervening_change")
    assert simulator.height("desk-1") == 1150


async def test_desk_moved_by_hand_during_the_window_is_not_returned(manager, simulator, office):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=12)

    simulator.set("desk-1", height_mm=900)
    await office.wait(minutes=1, seconds=20)

    assert (await manager.results(run, "return"))["desk-1"] == ("skipped", "intervening_change")
    assert simulator.height("desk-1") == 900


async def test_desk_moved_away_and_back_during_the_window_is_not_returned(manager, simulator, office):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=12)
    moved_twice = simulator.desks["desk-1"].activations + 2

    simulator.set("desk-1", activations=moved_twice)  # same height as before: only the counter shows it
    await office.wait(minutes=1, seconds=20)

    assert (await manager.results(run, "return"))["desk-1"] == ("skipped", "intervening_change")
    assert simulator.height("desk-1") == 1150


async def test_same_request_id_twice_starts_one_run(manager):
    schedule = await one_minute_schedule(manager)
    request_id = uuid4()

    first = await manager.run_now(schedule, request_id)
    again = await manager.run_now(schedule, request_id)

    assert again.json()["run_id"] == first.json()["run_id"]


# Cancelling a run


async def test_cancelling_the_raise_warning_stops_every_desk(manager, simulator, office):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=1)
    operation = (await manager.run(run))["operations"]["raise"]

    await manager.post(f"/api/operations/{operation}/cancel")
    await office.wait(seconds=12)

    assert set((await manager.results(run)).values()) == {("cancelled", "browser_cancel")}
    assert simulator.moves == []


async def test_cancelling_the_return_warning_leaves_the_desks_raised(manager, pico, simulator, office):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(minutes=1, seconds=4)

    await pico.short_press()
    await office.wait(seconds=15)

    assert set((await manager.results(run, "return")).values()) == {("cancelled", "device_cancel")}
    assert all(simulator.height(d) == 1150 for d in simulator.desks)


# Scheduled windows, missed windows and restarts


async def test_window_starts_by_itself_at_its_start_time(manager, simulator, office):
    await manager.save_schedule(weekdays=[3], start_local="10:01", end_local="10:03")

    await office.wait(minutes=1, seconds=20)

    assert len((await manager.get("/api/cleaning-runs")).json()["items"]) == 1
    assert all(simulator.height(d) == 1150 for d in simulator.desks)


async def test_window_is_skipped_when_no_manager_is_the_operator(manager, alex, simulator, office):
    await manager.save_schedule(weekdays=[3], start_local="10:01", end_local="10:03")

    await office.wait(minutes=1, seconds=4)

    run, = (await manager.get("/api/cleaning-runs")).json()["items"]
    assert run["reason"] == "manager_unavailable"
    assert set((await manager.results(run["run_id"])).values()) == {("skipped", "manager_unavailable")}
    assert simulator.moves == []


async def test_window_missed_while_the_backend_was_down_is_recorded_as_missed(manager, simulator, office, clock):
    await manager.save_schedule(weekdays=[3], start_local="10:01", end_local="10:03")

    await office.stop()
    clock.advance(minutes=5)
    await office.start()

    run, = (await manager.get("/api/cleaning-runs")).json()["items"]
    assert run["reason"] == "missed_raise"
    assert simulator.moves == []


async def test_raise_that_cannot_finish_before_the_window_ends_is_not_sent(manager, simulator, office, clock):
    await manager.save_schedule(weekdays=[3], start_local="10:01", end_local="10:02")
    await office.stop()
    clock.advance(minutes=1, seconds=59)
    await office.start()

    await office.wait(seconds=12)

    run, = (await manager.get("/api/cleaning-runs")).json()["items"]
    assert set((await manager.results(run["run_id"])).values()) == {("cancelled", "cleaning_window_ended")}
    assert simulator.moves == []


async def test_return_overdue_after_a_restart_waits_for_a_manager_decision(manager, simulator, office, clock):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=12)

    await office.stop()
    clock.advance(minutes=2)
    await office.start()

    assert (await manager.run(run))["reason"] == "return_decision_required"
    assert all(simulator.height(d) == 1150 for d in simulator.desks)


async def test_manager_authorises_an_overdue_return(manager, simulator, office, clock):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=12)
    await office.stop()
    clock.advance(minutes=2)
    await office.start()

    await manager.post(f"/api/cleaning-runs/{run}/return")
    await office.wait(seconds=12)

    assert set((await manager.results(run, "return")).values()) == {("completed", "observed_at_target")}
    assert all(simulator.height(d) == 720 for d in simulator.desks)


async def test_window_starts_only_once_even_after_a_restart(manager, office):
    await manager.save_schedule(weekdays=[3], start_local="10:01", end_local="10:03")
    await office.wait(minutes=1, seconds=4)

    await office.restart()
    await office.wait(seconds=10)

    assert len((await manager.get("/api/cleaning-runs")).json()["items"]) == 1


async def test_editing_the_schedule_during_a_run_keeps_the_runs_return_height(manager, simulator, office):
    schedule = await one_minute_schedule(manager)
    await run_now(manager, schedule)
    await office.wait(seconds=12)

    await manager.save_schedule(schedule, start_local="18:00", end_local="18:01", return_mm=800)
    await office.wait(minutes=1, seconds=20)

    assert all(simulator.height(d) == 720 for d in simulator.desks)


async def test_desk_claimed_and_released_during_the_window_is_not_returned(sam, manager, simulator, office):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=12)

    await sam.claim("desk-1")
    await sam.release("desk-1")
    await office.wait(minutes=1, seconds=20)

    assert (await manager.results(run, "return"))["desk-1"] == ("skipped", "intervening_change")
    assert simulator.height("desk-1") == 1150


async def test_cancelling_a_raise_that_has_finished_is_too_late(manager, office):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=12)
    operation = (await manager.run(run))["operations"]["raise"]

    response = await manager.post(f"/api/operations/{operation}/cancel")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "too_late_to_cancel"


async def test_authorising_an_overdue_return_twice_returns_the_desks_once(manager, simulator, office, clock):
    run = await run_now(manager, await one_minute_schedule(manager))
    await office.wait(seconds=12)
    await office.stop()
    clock.advance(minutes=2)
    await office.start()

    await manager.post(f"/api/cleaning-runs/{run}/return")
    await manager.post(f"/api/cleaning-runs/{run}/return")
    await office.wait(seconds=12)

    assert len([move for move in simulator.moves if move[1] == 720]) == len(simulator.desks)
