from datetime import UTC, datetime

import httpx
import pytest
from fastapi import FastAPI

from src.api.desks import routes
from src.config import database_url
from src.integrations.wifi2ble_client import IntegrationError, Wifi2BleClient
from src.services.monitoring import Monitoring


FIRST = "00:00:00:00:00:01"
SECOND = "00:00:00:00:00:02"
NOW = datetime(2026, 12, 2, tzinfo=UTC)


def payload():
    return {
        "config": {"name": "First", "manufacturer": "Test"},
        "state": {"position_mm": 744, "speed_mms": -32, "status": "Normal",
                  "isPositionLost": False, "isOverloadProtectionUp": False,
                  "isOverloadProtectionDown": False, "isAntiCollision": False},
        "usage": {"activationsCounter": 4, "sitStandCounter": 1},
        "lastErrors": [{"time_s": 120, "errorCode": 93}],
    }


class MemoryDesks:
    def __init__(self):
        self.items = []

    async def save(self, snapshot, observed_at):
        self.items = [dict(desk_id=snapshot.desk_id, name=snapshot.name, height_mm=snapshot.height_mm,
                           speed_mm_s=snapshot.speed_mm_s, status=snapshot.source_status,
                           position_lost=False, overload_up=False, overload_down=False, anti_collision=False,
                           last_seen_at=observed_at, available=True, x=0, y=0, zone="Office")]

    async def list_desks(self):
        return [row.copy() for row in self.items]


@pytest.mark.anyio
async def test_routes_use_storage_and_keep_last_reading_after_source_failure():
    requests = []
    offline = False

    def upstream(request):
        requests.append(request.url.raw_path)
        if offline:
            raise httpx.ConnectError("unavailable")
        return httpx.Response(200, json=[SECOND, FIRST] if request.url.path.endswith("/desks") else payload())

    async with httpx.AsyncClient(base_url="http://vendor/api/v2/", transport=httpx.MockTransport(upstream)) as client:
        monitor = Monitoring(Wifi2BleClient(client, "test"), MemoryDesks(), lambda: NOW)
        app = FastAPI()
        app.include_router(routes(monitor, None))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app") as browser:
            assert (await browser.get("/api/desks")).json() == {"items": [], "monitoring": "starting"}
            await monitor.poll_once()
            view = (await browser.get("/api/desks")).json()
            assert view["monitoring"] == "online"
            assert view["items"][0]["speed_mm_s"] == -32
            assert view["items"][0]["active_fault"] is False
            assert requests == [b"/api/v2/test/desks", f"/api/v2/test/desks/{FIRST}".encode()]
            offline = True
            await monitor.poll_once()
            assert (await browser.get("/api/desks")).json() == {"items": view["items"], "monitoring": "degraded"}
            assert len(requests) == 3


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
@pytest.mark.parametrize("section,field,value", [
    ("state", "position_mm", "744"), ("state", "speed_mms", False),
    ("state", "isAntiCollision", 1), ("usage", "activationsCounter", None),
])
async def test_invalid_telemetry_is_rejected(section, field, value):
    body = payload()
    body[section][field] = value
    async with httpx.AsyncClient(base_url="http://vendor/api/v2/", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=body)
    )) as client:
        with pytest.raises(IntegrationError, match="invalid desk snapshot"):
            await Wifi2BleClient(client, "test").read_desk(FIRST)


def test_database_credentials_are_not_interpreted_as_url_syntax(monkeypatch):
    password = "dev@/%:# +"
    monkeypatch.setenv("DB_PASSWORD", password)
    assert database_url().password == password
