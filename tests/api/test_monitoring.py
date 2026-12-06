"""Monitoring: desks read from the simulator, shown with height, posture and freshness."""
from dataclasses import replace

import pytest

pytestmark = pytest.mark.anyio


# What the dashboard shows


async def test_dashboard_lists_all_seven_desks(alex):
    floor = await alex.desks()

    assert len(floor["items"]) == 7


async def test_desks_are_placed_on_the_floor_plan_four_to_a_row(alex):
    floor = await alex.desks()

    positions = {d["desk_id"]: (d["x"], d["y"]) for d in floor["items"]}
    assert positions == {"desk-1": (0, 0), "desk-2": (1, 0), "desk-3": (2, 0), "desk-4": (3, 0),
                         "desk-5": (0, 1), "desk-6": (1, 1), "desk-7": (2, 1)}


async def test_new_desk_in_the_simulator_takes_the_next_free_position(alex, simulator, office):
    simulator.desks["desk-8"] = replace(simulator.desks["desk-1"], desk_id="desk-8", name="Desk 8")

    await office.wait(seconds=1)

    view = await alex.desk("desk-8")
    assert (view["x"], view["y"]) == (3, 1)


async def test_desk_shows_its_name_from_the_simulator(alex, desk):
    view = await alex.desk(desk)

    assert view["name"] == "Desk 2"


async def test_desk_shows_its_height(alex, desk, simulator, office):
    simulator.set(desk, height_mm=845)

    await office.wait(seconds=1)

    assert (await alex.desk(desk))["height_mm"] == 845


async def test_desk_shows_its_usage_counters(alex, desk, simulator, office):
    simulator.set(desk, activations=12, sit_stand_count=4)

    await office.wait(seconds=1)

    view = await alex.desk(desk)
    assert (view["activations"], view["sit_stand_count"]) == (12, 4)


async def test_unknown_desk_is_not_found(alex):
    response = await alex.get("/api/desks/no-such-desk")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "unknown_desk"


# Posture


@pytest.mark.parametrize("changes, posture", [
    pytest.param({"height_mm": 720}, "seated", id="low and still"),
    pytest.param({"height_mm": 1100}, "standing", id="high and still"),
    pytest.param({"speed_mm_s": 30}, "moving", id="moving"),
    pytest.param({"anti_collision": True}, "error", id="anti-collision flag"),
    pytest.param({"overload_up": True}, "error", id="upward overload"),
    pytest.param({"overload_down": True}, "error", id="downward overload"),
    pytest.param({"position_lost": True}, "error", id="position lost"),
    pytest.param({"source_status": "Collision"}, "error", id="collision status"),
    pytest.param({"source_status": "Calibrating"}, "unknown", id="unrecognised status"),
])
async def test_desk_posture_follows_the_simulator(alex, desk, simulator, office, changes, posture):
    simulator.set(desk, **changes)

    await office.wait(seconds=1)

    assert (await alex.desk(desk))["status"] == posture


async def test_unclaimed_desk_is_standing_from_1000_mm(alex, desk, simulator, office):
    simulator.set(desk, height_mm=1000)

    await office.wait(seconds=1)

    assert (await alex.desk(desk))["status"] == "standing"


async def test_claimants_own_heights_decide_seated_or_standing(alex, claimed_desk, simulator, office):
    await alex.save_preferences(sit_mm=800, stand_mm=1000)  # midpoint 900 mm
    simulator.set(claimed_desk, height_mm=950)

    await office.wait(seconds=1)

    assert (await alex.desk(claimed_desk))["status"] == "standing"


async def test_fault_flag_is_reported_as_an_active_fault(alex, desk, simulator, office):
    simulator.set(desk, position_lost=True)

    await office.wait(seconds=1)

    assert (await alex.desk(desk))["active_fault"]


# Freshness


async def test_desk_data_is_fresh_while_the_simulator_answers(alex, desk, office):
    await office.wait(seconds=10)

    assert (await alex.desk(desk))["continuity"] == "fresh"


async def test_desk_data_turns_stale_five_seconds_after_the_simulator_stops_answering(alex, desk, simulator, office):
    simulator.reachable = False

    await office.wait(seconds=5)

    view = await alex.desk(desk)
    assert (view["continuity"], view["status"]) == ("stale", "stale")


async def test_desk_data_is_still_fresh_four_seconds_into_an_outage(alex, desk, simulator, office):
    simulator.reachable = False

    await office.wait(seconds=4)

    assert (await alex.desk(desk))["continuity"] == "fresh"


async def test_stale_desk_still_shows_its_last_height(alex, desk, simulator, office):
    simulator.set(desk, height_mm=845)
    await office.wait(seconds=1)
    simulator.reachable = False

    await office.wait(seconds=10)

    assert (await alex.desk(desk))["height_mm"] == 845


async def test_monitoring_reports_degraded_during_a_simulator_outage(alex, simulator, office):
    simulator.reachable = False

    await office.wait(seconds=5)

    floor = await alex.desks()
    assert floor["monitoring"] == "degraded"
    assert floor["diagnostic"]


async def test_desks_recover_when_the_simulator_answers_again(alex, desk, simulator, office):
    simulator.reachable = False
    await office.wait(seconds=10)

    simulator.reachable = True
    await office.wait(seconds=6)

    floor = await alex.desks()
    assert floor["monitoring"] == "online"
    assert (await alex.desk(desk))["continuity"] == "fresh"


async def test_desk_missing_from_the_simulator_goes_offline(alex, desk, simulator, office):
    simulator.unplug(desk)

    await office.wait(seconds=1)

    view = await alex.desk(desk)
    assert (view["continuity"], view["status"]) == ("offline", "offline")


async def test_offline_desk_comes_back_when_the_simulator_lists_it_again(alex, desk, simulator, office):
    simulator.unplug(desk)
    await office.wait(seconds=1)

    simulator.plug_in()
    await office.wait(seconds=1)

    assert (await alex.desk(desk))["continuity"] == "fresh"


async def test_one_desk_sending_bad_data_does_not_stop_the_others(alex, simulator, office):
    simulator.send_garbage("desk-1")
    simulator.set("desk-2", height_mm=845)

    await office.wait(seconds=6)

    assert (await alex.desk("desk-1"))["continuity"] == "stale"
    other = await alex.desk("desk-2")
    assert (other["continuity"], other["height_mm"]) == ("fresh", 845)


async def test_desk_that_answers_not_found_goes_offline(alex, desk, simulator, office):
    simulator.answer_not_found(desk)

    await office.wait(seconds=1)

    assert (await alex.desk(desk))["continuity"] == "offline"


async def test_desk_that_cannot_be_read_is_retried_less_and_less_often(desk, simulator, office):
    simulator.answer_not_found(desk)
    simulator.reads.clear()

    await office.wait(seconds=20)

    # Retries after 1, 2, 4 and then every 5 seconds, instead of every second.
    assert simulator.reads.count(desk) == 6


async def test_simulator_is_asked_about_at_most_two_desks_at_once(simulator, office):
    await office.wait(seconds=1)

    assert simulator.most_reads_at_once == 2


async def test_rejected_simulator_key_is_reported(alex, simulator, office):
    simulator.reject_key()

    await office.wait(seconds=1)

    floor = await alex.desks()
    assert (floor["monitoring"], floor["diagnostic"]) == ("degraded", "simulator authentication failed (401)")


# Error history (manager only)


async def test_manager_sees_a_desks_error_history(manager, desk, simulator, office):
    simulator.set(desk, errors=((120, 93),))
    await office.wait(seconds=1)

    response = await manager.get(f"/api/errors?desk_id={desk}")

    errors = [(e["desk_id"], e["source_time_s"], e["error_code"]) for e in response.json()["items"]]
    assert errors == [(desk, 120, 93)]


async def test_error_history_records_each_error_once(manager, desk, simulator, office):
    simulator.set(desk, errors=((120, 93),))

    await office.wait(seconds=5)

    assert len((await manager.get(f"/api/errors?desk_id={desk}")).json()["items"]) == 1


async def test_error_seen_again_after_a_simulator_reset_is_recorded_again(manager, desk, simulator, office):
    simulator.set(desk, errors=((120, 93),), activations=4)
    await office.wait(seconds=1)

    simulator.set(desk, activations=0)  # counters going down mean the simulator was reset
    await office.wait(seconds=1)

    errors = (await manager.get(f"/api/errors?desk_id={desk}")).json()["items"]
    assert sorted(e["generation"] for e in errors) == [1, 2]


async def test_claimants_midpoint_itself_counts_as_standing(alex, claimed_desk, simulator, office):
    await alex.save_preferences(sit_mm=800, stand_mm=1000)
    simulator.set(claimed_desk, height_mm=900)

    await office.wait(seconds=1)

    assert (await alex.desk(claimed_desk))["status"] == "standing"


async def test_error_history_can_be_filtered_to_one_desk(manager, desk, simulator, office):
    simulator.set(desk, errors=((120, 93),))
    simulator.set("desk-5", errors=((300, 11),))
    await office.wait(seconds=1)

    response = await manager.get("/api/errors?desk_id=desk-5")

    assert [e["error_code"] for e in response.json()["items"]] == [11]


@pytest.mark.parametrize("limit", [0, 201])
async def test_error_history_limit_must_be_between_1_and_200(manager, limit):
    response = await manager.get(f"/api/errors?limit={limit}")

    assert response.status_code == 422
