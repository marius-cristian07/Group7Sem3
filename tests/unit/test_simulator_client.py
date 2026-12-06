"""The WiFi2BLE simulator client accepts only well-formed desk replies."""
import httpx
import pytest

from src.integrations.wifi2ble_client import IntegrationError, Wifi2BleClient

pytestmark = pytest.mark.anyio
DESK = "00:00:00:00:00:01"


@pytest.fixture
def anyio_backend():
    return "asyncio"


def reply():
    return {
        "config": {"name": "First", "manufacturer": "Test"},
        "state": {"position_mm": 744, "speed_mms": -32, "status": "Normal",
                  "isPositionLost": False, "isOverloadProtectionUp": False,
                  "isOverloadProtectionDown": False, "isAntiCollision": False},
        "usage": {"activationsCounter": 4, "sitStandCounter": 1},
        "lastErrors": [{"time_s": 120, "errorCode": 93}],
    }


async def read(body):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    async with httpx.AsyncClient(base_url="http://simulator/api/v2/", transport=transport) as client:
        return await Wifi2BleClient(client, "key").read_desk(DESK)


async def test_well_formed_reply_is_read():
    snapshot = await read(reply())

    assert (snapshot.height_mm, snapshot.speed_mm_s, snapshot.activations) == (744, -32, 4)
    assert snapshot.errors == ((120, 93),)


@pytest.mark.parametrize("section, field, value", [
    pytest.param("state", "position_mm", "744", id="height as text"),
    pytest.param("state", "speed_mms", False, id="speed as true or false"),
    pytest.param("state", "isAntiCollision", 1, id="flag as a number"),
    pytest.param("usage", "activationsCounter", None, id="missing counter"),
])
async def test_reply_with_a_wrongly_typed_field_is_rejected(section, field, value):
    body = reply()
    body[section][field] = value

    with pytest.raises(IntegrationError, match="invalid desk snapshot"):
        await read(body)
