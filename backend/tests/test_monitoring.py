from contextlib import asynccontextmanager
import asyncio
from types import SimpleNamespace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI

from src.api.desks import routes
from src.config import database_url
from src.integrations.wifi2ble_client import IntegrationError, Wifi2BleClient
from src.services.monitoring import Monitoring, classify, FIELDS, FLAGS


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
        self.rows = {}
        self.samples = []
        self.errors_seen = set()

    async def discover(self, ids, at, epoch):
        for key in sorted(ids):
            row = self.rows.setdefault(key, dict.fromkeys(FIELDS, None))
            if "desk_id" not in row:
                row.update(desk_id=key, name=key, manufacturer="", zone="Office", x=len(self.rows)-1, y=0,
                           min_mm=680, max_mm=1320, generation=1, available=True, continuity="unknown",
                           source_epoch=epoch, baseline_posture=None, last_seen_at=None, last_sample_at=None)
            row["last_discovered_at"] = at
        return await self.list_desks()

    async def active_profile(self, key):
        return None

    @asynccontextmanager
    async def observe(self, snapshot, at, values, generation, epoch, sample, read_started, previous):
        row = self.rows[snapshot.desk_id]
        row.update(values, last_seen_at=at, continuity="fresh", name=snapshot.name, available=True,
                   source_epoch=epoch, generation=generation)
        self.errors_seen.update((snapshot.desk_id, generation, *error) for error in snapshot.errors)
        if sample:
            row["last_sample_at"] = at
            self.samples.append((snapshot.desk_id, at, "fresh"))

        yield self

    @asynccontextmanager
    async def transition(self, key, generation, state, at):
        self.rows[key].update(continuity=state, available=state != "offline")
        self.samples.append((key, at, state))

        yield self

    async def list_desks(self, viewer=None):
        return [r.copy() for r in self.rows.values()]


@pytest.mark.anyio
async def test_routes_poll_all_and_read_persisted_state_during_source_failure():
    requests = []
    ids = [SECOND, FIRST]
    clock = [NOW]
    denied = False
    def upstream(request):
        requests.append(request.url.raw_path)
        if denied:
            return httpx.Response(401)
        return httpx.Response(200, json=ids if request.url.path.endswith("/desks") else payload())

    async with httpx.AsyncClient(base_url="http://vendor/api/v2/", transport=httpx.MockTransport(upstream)) as client:
        repo = MemoryDesks()
        monitor = Monitoring(Wifi2BleClient(client, "test"), repo, lambda: clock[0])
        app = FastAPI()
        def signed_in():
            return SimpleNamespace(user_id="viewer")
        app.include_router(routes(monitor, None, None, SimpleNamespace(current=signed_in, write=signed_in)))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://app") as browser:
            assert (await browser.get("/api/desks")).json()["items"] == []
            await monitor.poll_once()
            view = (await browser.get("/api/desks")).json()
            assert view["monitoring"] == "online"
            assert [r["desk_id"] for r in view["items"]] == [FIRST, SECOND]
            assert view["items"][0]["speed_mm_s"] == -32
            assert view["items"][0]["active_fault"] is False
            assert view["items"][0]["status"] == "moving"
            assert len(requests) == 3 and f"/api/v2/test/desks/{FIRST}".encode() in requests
            clock[0] += timedelta(seconds=5)
            assert (await browser.get("/api/desks")).json()["items"][0]["status"] == "stale"
            ids.remove(FIRST)
            await monitor.poll_once()
            assert (await browser.get("/api/desks")).json()["items"][0]["status"] == "offline"
            denied = True
            await monitor.poll_once()
            clock[0] += timedelta(seconds=6)
            view = (await browser.get("/api/desks")).json()
            assert [r["status"] for r in view["items"]] == ["offline", "stale"]
            assert view["diagnostic"] == "simulator authentication failed (401)"
            assert view["items"][1]["height_mm"] == 744 and not view["items"][1]["actionable"]


@pytest.mark.anyio
async def test_sampling_and_404_backoff():
    clock = [NOW]
    code = [200]
    reads = []
    body = payload()
    body["state"]["speed_mms"] = 0
    def upstream(request):
        if request.url.path.endswith("/desks"):
            return httpx.Response(200, json=[FIRST])
        reads.append(clock[0])
        return httpx.Response(code[0], json=body)
    async with httpx.AsyncClient(base_url="http://vendor/api/v2/", transport=httpx.MockTransport(upstream)) as client:
        repo = MemoryDesks()
        monitor = Monitoring(Wifi2BleClient(client, "test"), repo, lambda: clock[0], lambda: (clock[0]-NOW).total_seconds())
        for second in range(61):
            clock[0] = NOW + timedelta(seconds=second)
            await monitor.poll_once()
        assert len(repo.samples) == 2 and repo.rows[FIRST]["last_seen_at"] == clock[0]
        assert len(repo.errors_seen) == 1
        body["usage"]["activationsCounter"] -= 1
        await monitor.poll_once()
        assert len(repo.errors_seen) == 2 and repo.rows[FIRST]["generation"] == 2
        monitor.epoch = "after-explicit-reset"
        await monitor.poll_once()
        assert repo.rows[FIRST]["generation"] == 3
        code[0] = 404
        for second in range(61, 80):
            clock[0] = NOW + timedelta(seconds=second)
            await monitor.poll_once()
        assert [int((d-NOW).total_seconds()) for d in reads if d > NOW+timedelta(seconds=60)] == [61,62,64,68,73,78]
        assert repo.rows[FIRST]["continuity"] == "offline"
        assert sum(state == "offline" for _, _, state in repo.samples) == 1


@pytest.mark.parametrize("continuity,source,flag,speed,height,expected", [
    ("offline","Collision",True,32,999,"offline"), ("stale","Collision",True,32,999,"stale"),
    ("fresh","NewState",False,32,999,"unknown"), ("fresh","Collision",False,32,999,"error"),
    ("fresh","Normal",True,32,999,"error"), ("fresh","Normal",False,-32,999,"moving"),
    ("fresh","Normal",False,0,999,"seated"), ("fresh","Normal",False,0,1000,"standing"),
])
def test_precedence(continuity, source, flag, speed, height, expected):
    row = dict(source_status=source, speed_mm_s=speed, height_mm=height, **dict.fromkeys(FLAGS, flag))
    assert classify(row, continuity) == expected


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_two_read_limit_and_malformed_desk_does_not_block_others():
    ids = [f"00:00:00:00:00:{i:02x}" for i in range(7)]
    calls = peak = 0
    broken = False
    clock = [NOW]
    async def upstream(request):
        nonlocal calls, peak
        if request.url.path.endswith("/desks"):
            return httpx.Response(200, json=list(reversed(ids)))
        calls += 1
        peak = max(peak, calls)
        await asyncio.sleep(.005)
        calls -= 1
        body = payload()
        if broken and request.url.path.endswith(ids[0]):
            del body["state"]["position_mm"]
        return httpx.Response(200, json=body)
    async with httpx.AsyncClient(base_url="http://vendor/api/v2/", transport=httpx.MockTransport(upstream)) as client:
        repo = MemoryDesks()
        monitor = Monitoring(Wifi2BleClient(client, "test"), repo, lambda: clock[0])
        await monitor.poll_once()
        broken = True
        clock[0] += timedelta(seconds=5)
        await monitor.poll_once()
        assert peak == 2 and list(repo.rows) == ids
        rows = (await monitor.dashboard())["items"]
        assert rows[0]["status"] == "stale" and rows[0]["height_mm"] == 744
        assert rows[0]["last_seen_at"] == NOW and rows[0]["last_discovered_at"] == clock[0]
        assert all(r["last_seen_at"] == clock[0] for r in rows[1:])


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
