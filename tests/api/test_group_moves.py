"""Group moves: the manager moves several desks with one warning and one cancel for the group.

The manager is the operator in these tests, with the dashboard open and the Pico connected.
"""
import asyncio

import pytest

pytestmark = pytest.mark.anyio

TWO_DESKS = ["desk-1", "desk-2"]


async def start_group(manager, desk_ids=TWO_DESKS, target_mm=1000):
    response = await manager.group_move(desk_ids, target_mm)
    assert response.status_code == 202, response.text
    return response.json()["run_id"]


async def test_group_move_shows_one_warning_for_all_its_desks(manager, pico, office):
    await start_group(manager)

    await office.wait(seconds=1)

    group = [w for w in manager.warnings if w["operation_id"]]
    assert len(group) == 1
    assert [d["desk_id"] for d in group[0]["desks"]] == TWO_DESKS


async def test_pico_shows_the_group_warning(manager, pico, office):
    await start_group(manager)

    await office.wait(seconds=1)

    assert pico.showing["kind"] == "movement_warning"
    assert [d["desk_id"] for d in pico.showing["desks"]] == TWO_DESKS


async def test_nothing_is_sent_during_the_groups_countdown(manager, simulator, office):
    await start_group(manager)
    await office.wait(seconds=1)

    await office.wait(seconds=9)

    assert simulator.moves == []


async def test_all_desks_in_the_group_move_when_the_countdown_ends(manager, simulator, office):
    await start_group(manager)
    await office.wait(seconds=1)

    await office.wait(seconds=10)

    assert sorted(simulator.moves) == [("desk-1", 1000), ("desk-2", 1000)]


async def test_each_desk_shows_its_own_result(manager, office):
    run = await start_group(manager)

    await office.wait(seconds=12)

    assert await manager.results(run) == {"desk-1": ("completed", "observed_at_target"),
                                          "desk-2": ("completed", "observed_at_target")}


async def test_manager_moves_all_desks(manager, simulator, office):
    await start_group(manager, "all")

    await office.wait(seconds=12)

    assert len(simulator.moves) == 7
    assert all(simulator.height(d) == 1000 for d in simulator.desks)


async def test_one_cancel_on_the_dashboard_stops_the_whole_group(manager, simulator, office):
    run = await start_group(manager)
    await office.wait(seconds=1)
    operation = (await manager.run(run))["operations"]["raise"]

    await manager.post(f"/api/operations/{operation}/cancel")
    await office.wait(seconds=12)

    assert await manager.results(run) == {"desk-1": ("cancelled", "browser_cancel"),
                                          "desk-2": ("cancelled", "browser_cancel")}
    assert simulator.moves == []


async def test_one_short_press_on_the_pico_stops_the_whole_group(manager, pico, simulator, office):
    run = await start_group(manager)
    await office.wait(seconds=1)

    await pico.short_press()
    await office.wait(seconds=12)

    assert await manager.results(run) == {"desk-1": ("cancelled", "device_cancel"),
                                          "desk-2": ("cancelled", "device_cancel")}
    assert simulator.moves == []


async def test_one_desk_can_be_cancelled_while_the_rest_of_the_group_moves(manager, simulator, office):
    run = await start_group(manager)
    await office.wait(seconds=1)
    first = (await manager.run(run))["desks"][0]["raise"]["command_id"]

    await manager.cancel(first)
    await office.wait(seconds=12)

    assert simulator.moves == [("desk-2", 1000)]


async def test_desk_in_error_is_blocked_while_the_rest_of_the_group_moves(manager, simulator, office):
    simulator.set("desk-2", anti_collision=True)
    await office.wait(seconds=1)

    run = await start_group(manager)
    await office.wait(seconds=12)

    assert await manager.results(run) == {"desk-1": ("completed", "observed_at_target"),
                                          "desk-2": ("blocked", "error")}


async def test_second_group_during_a_group_warning_is_blocked(manager, office):
    await start_group(manager)

    second = await start_group(manager, ["desk-3"])

    assert await manager.results(second) == {"desk-3": ("blocked", "warning_device_busy")}


async def test_same_request_id_twice_starts_one_group_move(manager, desk):
    first = await manager.group_move([desk], 1000, request_id="6f1c6f1e-6b8a-4a51-9d0e-2b2f8f0b8a11")

    again = await manager.group_move([desk], 1000, request_id="6f1c6f1e-6b8a-4a51-9d0e-2b2f8f0b8a11")

    assert again.json()["run_id"] == first.json()["run_id"]


async def test_unknown_desk_in_the_selection_is_refused(manager):
    response = await manager.group_move(["desk-1", "no-such-desk"], 1000)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unknown_desk_selection"


@pytest.mark.parametrize("body", [
    pytest.param({"scope": {"desk_ids": ["desk-1"]}, "target_mm": 1321}, id="target above 1320 mm"),
    pytest.param({"scope": {"desk_ids": ["desk-1"]}, "target_mm": 679}, id="target below 680 mm"),
    pytest.param({"scope": {"desk_ids": ["desk-1", "desk-1"]}, "target_mm": 1000}, id="same desk twice"),
    pytest.param({"scope": {"desk_ids": []}, "target_mm": 1000}, id="no desks"),
])
async def test_invalid_group_move_is_refused(manager, body):
    response = await manager.post("/api/group-moves", body | {"client_request_id": "6f1c6f1e-6b8a-4a51-9d0e-2b2f8f0b8a11"})

    assert response.status_code == 422


async def test_unplugging_the_pico_during_the_groups_countdown_blocks_every_desk(manager, pico, simulator, office):
    run = await start_group(manager)
    await office.wait(seconds=1)

    pico.unplug()
    await office.wait(seconds=10)

    assert set((await manager.results(run)).values()) == {("blocked", "device_offline")}
    assert simulator.moves == []


async def test_new_sign_in_during_the_groups_countdown_blocks_every_desk(manager, simulator, office):
    run = await start_group(manager)
    await office.wait(seconds=1)

    await office.sign_in("alex")
    await office.wait(seconds=10)

    assert set((await manager.results(run)).values()) == {("blocked", "active_user_changed")}
    assert simulator.moves == []


async def test_group_is_never_sent_if_the_managers_dashboard_never_shows_the_warning(manager, simulator, office):
    await manager.close_dashboard()
    run = await start_group(manager)

    await office.wait(seconds=31)

    assert set((await manager.results(run)).values()) == {("blocked", "receipt_timeout")}
    assert simulator.moves == []


async def test_personal_move_during_a_group_warning_is_refused(manager, office):
    await start_group(manager)

    response = await manager.move("desk-3", 1000)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "warning_device_busy"


async def test_two_group_moves_requested_at_once_show_one_warning(manager, office):
    await asyncio.gather(manager.group_move(["desk-1"], 1000), manager.group_move(["desk-2"], 1000))

    await office.wait(seconds=1)

    assert len([w for w in manager.warnings if w["operation_id"]]) == 1
