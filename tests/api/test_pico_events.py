"""The shared Pico: heartbeats, credentials, what it shows, and who it follows (the operator)."""
import pytest

pytestmark = pytest.mark.anyio


# Online and offline


async def test_dashboard_names_the_mock_pico_as_the_warning_device(alex, desk):
    view = await alex.desk(desk)

    assert (view["warning_device"], view["warning_device_online"]) == ("mock", True)


async def test_pico_still_shows_as_online_five_seconds_after_its_last_heartbeat(alex, desk, pico, office):
    pico.unplug()

    await office.wait(seconds=5)

    assert (await alex.desk(desk))["warning_device_online"]


async def test_pico_shows_as_offline_six_seconds_after_its_last_heartbeat(alex, desk, pico, office):
    pico.unplug()

    await office.wait(seconds=6)

    assert not (await alex.desk(desk))["warning_device_online"]


async def test_pico_comes_back_online_with_its_next_heartbeat(alex, desk, pico, office):
    pico.unplug()
    await office.wait(seconds=10)

    await pico.plug_in()

    assert (await alex.desk(desk))["warning_device_online"]


# Credentials


async def test_pico_heartbeat_returns_the_server_time(pico, clock):
    response = await pico.request("POST", "heartbeat", {})

    assert response.status_code == 200
    assert response.json()["server_time"].startswith(clock().date().isoformat())


async def test_pico_with_a_wrong_token_is_rejected(pico):
    response = await pico.request("POST", "heartbeat", {}, token="not-the-token")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_device_credentials"


async def test_unknown_pico_is_rejected(pico):
    response = await pico.request("GET", "events", device_id="someotherpico")

    assert response.status_code == 401


# What the Pico shows


async def test_pico_shows_nothing_when_there_is_nothing_to_show(pico):
    assert await pico.look() is None


async def test_movement_warning_comes_before_a_sitting_reminder(alex, claimed_desk, pico, office):
    await alex.save_preferences(sit_limit_min=1)
    await office.wait(seconds=70)

    await alex.move(claimed_desk, 1000)

    assert (await pico.look())["kind"] == "movement_warning"


async def test_movement_warning_cannot_be_acknowledged_like_a_reminder(alex, claimed_desk, pico):
    await alex.move(claimed_desk, 1000)
    await pico.look()

    response = await pico.respond("acknowledge")

    assert response.status_code == 409


async def test_pico_repeating_a_cancel_is_harmless(alex, claimed_desk, pico):
    await alex.move(claimed_desk, 1000)
    await pico.short_press()

    response = await pico.respond("cancel")

    assert response.status_code == 200


# The operator: the most recent sign-in


async def test_last_person_to_sign_in_becomes_the_operator(manager, alex, desk):
    response = await manager.group_move([desk], 1000)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "active_user_changed"


async def test_signing_in_again_makes_you_the_operator_again(manager, alex, desk):
    await manager.sign_in()

    response = await manager.group_move([desk], 1000)

    assert response.status_code == 202


async def test_operator_signing_out_leaves_no_operator(manager, alex, desk):
    await alex.sign_out()

    response = await manager.group_move([desk], 1000)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "active_user_changed"


async def test_someone_else_signing_out_keeps_the_operator(alex, manager, desk):
    await alex.sign_out()

    response = await manager.group_move([desk], 1000)

    assert response.status_code == 202


async def test_new_sign_in_during_the_countdown_blocks_the_move(alex, claimed_desk, simulator, office):
    command = (await alex.move(claimed_desk, 1000)).json()["command_id"]
    await office.wait(seconds=1)

    await office.sign_in("sam")
    await office.wait(seconds=10)

    assert (await alex.command(command))["reason"] == "active_user_changed"
    assert simulator.moves == []


async def test_pico_shows_a_reminder_only_while_its_owner_is_the_operator(alex, claimed_desk, pico, office):
    await alex.save_preferences(sit_limit_min=1)
    await office.wait(seconds=70)

    await office.sign_in("sam")

    assert await pico.look() is None


async def test_reminder_returns_to_the_pico_when_its_owner_signs_in_again(alex, claimed_desk, pico, office):
    await alex.save_preferences(sit_limit_min=1)
    await office.wait(seconds=70)
    await office.sign_in("sam")

    await alex.sign_in()

    assert (await pico.look())["kind"] == "sitting_reminder"
