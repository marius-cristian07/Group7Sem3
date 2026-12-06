import asyncio
from datetime import UTC, datetime, timedelta
import logging
import time

from src.integrations.wifi2ble_client import IntegrationError
from src.repositories.desks import StorageError
from src.services.ergonomics import FLAGS, FRESH_FOR, active_fault, classify, observe_sitting

logger = logging.getLogger("uvicorn.error")
SAMPLE_EVERY = timedelta(seconds=60)
FIELDS = ("height_mm", "speed_mm_s", "source_status", *FLAGS, "activations", "sit_stand_count")


def continuity_at(row, now):
    if row["continuity"] == "fresh" and now - row["last_seen_at"] >= FRESH_FOR:
        return "stale"
    return row["continuity"]


def desk_view(row, now, viewer=None, presence=None):
    continuity = continuity_at(row, now)
    claimant = row.get("claimant")
    threshold = (row["sit_mm"] + row["stand_mm"]) / 2 if claimant else 1000
    status = classify(row, continuity, threshold)
    actionable = status in ("seated", "standing")
    sitting = None
    if row.get("started_at") and status == "seated" and claimant == viewer:
        seconds = int((row["last_seen_at"] - row["started_at"]).total_seconds())
        state = row["response"] or ("delivered" if row["delivered_at"] else "pending")
        sitting = dict(seconds=seconds, reminder=state if row["seq"] else None)
    latest = row.get("latest_command_id")
    telemetry = {key: value for key, value in row.items()
                 if key not in ("claimant", "viewer_has_claim", "sit_mm", "stand_mm", "started_at",
                                "seq", "response", "delivered_at", "latest_command_id")}
    device = telemetry.pop("warning_device_id", None)
    online = bool(device and presence and presence.device(device).live(now))
    return dict(telemetry, warning_device_online=online, latest_command_id=str(latest) if latest else None, sitting=sitting, continuity=continuity, status=status, active_fault=active_fault(row),
                actionable=actionable, claimed=claimant is not None, claimed_by_me=claimant is not None and claimant == viewer,
                available_to_claim=bool(row["available"] and actionable and not claimant and not row.get("viewer_has_claim")))


class UnknownDesk(Exception):
    pass


class Monitoring:
    def __init__(self, source, desks, clock=lambda: datetime.now(UTC), monotonic=time.monotonic,
                 epoch="initial", presence=None):
        self.source = source
        self.desks = desks
        self.presence = presence
        self.clock = clock
        self.monotonic = monotonic
        self.epoch = epoch
        self.status = "starting"
        self.last_discovery = None
        self.diagnostic = None
        self.retry = {}

    def _backoff(self, key):
        previous, _ = self.retry.get(key, (0, 0))
        delay = min(5, max(1, previous * 2))
        self.retry[key] = (delay, self.monotonic() + delay)

    def _due(self, key):
        return self.monotonic() >= self.retry.get(key, (0, 0))[1]

    def _health(self, message=None):
        if message and message != self.diagnostic:
            logger.warning("Desk monitoring degraded: %s", message)
        self.diagnostic = message
        self.status = "degraded" if message else "online"

    async def _transition(self, desk_id, generation, state, at):
        async with self.desks.transition(desk_id, generation, state, at) as db:
            await observe_sitting(db, desk_id, at, continuity=state)

    async def _expire(self, row, at):
        if row["continuity"] == "fresh" and continuity_at(row, at) == "stale":
            await self._transition(row["desk_id"], row["generation"], "stale", row["last_seen_at"] + FRESH_FOR)
            row["continuity"] = "stale"

    async def _offline(self, row, at):
        if row["continuity"] != "offline":
            await self._transition(row["desk_id"], row["generation"], "offline", at)

    async def _record(self, row, snapshot, at, read_started):
        # A replacement sample arriving exactly at the boundary proves continuity.
        if row["last_seen_at"] is not None and at - row["last_seen_at"] > FRESH_FOR:
            await self._expire(row, at)
        values = {f: getattr(snapshot, f) for f in FIELDS}
        status = classify(values, "fresh")
        values["baseline_posture"] = status if status in ("seated", "standing") else None
        reset = row["source_epoch"] != self.epoch or any(
            row[k] is not None and values[k] < row[k] for k in ("activations", "sit_stand_count")
        )
        changed = any(row[k] != v for k, v in values.items())
        heartbeat = snapshot.speed_mm_s == 0 and (
            row["last_sample_at"] is None or at - row["last_sample_at"] >= SAMPLE_EVERY
        )
        sample = row["continuity"] != "fresh" or changed or heartbeat or reset
        previous = None
        if (not reset and status in ("seated","standing") and classify(row,row["continuity"]) in ("seated","standing")
                and row["height_mm"] == snapshot.height_mm and at - row["last_seen_at"] < FRESH_FOR):
            previous = row["last_seen_at"]
        async with self.desks.observe(snapshot, at, values, row["generation"] + int(reset), self.epoch,
                                      sample, read_started, previous) as db:
            await observe_sitting(db, snapshot.desk_id, at, values)

    async def _read(self, row, slots):
        key = row["desk_id"]
        async with slots:
            if not self._due(key):
                await self._expire(row, self.clock())
                return "desk read in backoff"
            read_started = self.clock()
            try:
                snapshot = await self.source.read_desk(key)
            except IntegrationError as exc:
                await self._expire(row, self.clock())
                self._backoff(key)
                if exc.status == 404:
                    await self._offline(row, self.clock())
                elif row["continuity"] == "offline":
                    await self._transition(key, row["generation"], "unknown", self.clock())
                return "simulator authentication failed (401)" if exc.status == 401 else str(exc)
            self.retry.pop(key, None)
            await self._record(row, snapshot, self.clock(), read_started)
            return None

    async def _cycle(self):
        ids = None
        if self._due(None):
            try:
                ids = set(await self.source.list_desk_ids())
            except IntegrationError as exc:
                self._backoff(None)
                self._health("simulator authentication failed (401)" if exc.status == 401 else str(exc))
            else:
                self.retry.pop(None, None)
                self.last_discovery = self.clock()
        if ids is None:
            for row in await self.desks.list_desks():
                await self._expire(row, self.clock())
            return

        rows = await self.desks.discover(ids, self.last_discovery, self.epoch)
        online = []
        for row in rows:
            if row["desk_id"] in ids:
                online.append(row)
            else:
                await self._expire(row, self.last_discovery)
                self.retry.pop(row["desk_id"], None)
                await self._offline(row, self.last_discovery)
        slots = asyncio.Semaphore(2)
        # Finish all tasks before leaving the cycle, including on a storage failure.
        results = await asyncio.gather(*(self._read(row, slots) for row in online), return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                raise result
        auth = "simulator authentication failed (401)"
        if auth in results:
            self._backoff(None)
            self._health(auth)
        else:
            self._health(next((reason for reason in results if reason), None))

    async def poll_once(self):
        try:
            await self._cycle()
        except StorageError as exc:
            self._health(str(exc))

    async def run(self):
        while True:
            start = self.monotonic()
            await self.poll_once()
            await asyncio.sleep(max(0, 1 - (self.monotonic() - start)))

    async def dashboard(self, viewer=None):
        rows = await self.desks.list_desks(viewer)
        now = self.clock()
        interrupted = self.last_discovery is not None and now - self.last_discovery >= FRESH_FOR
        return dict(items=[desk_view(row, now, viewer, self.presence) for row in rows],
                    monitoring="degraded" if interrupted else self.status, diagnostic=self.diagnostic,
                    last_discovery_at=self.last_discovery)

    async def detail(self, key, viewer=None):
        row = await self.desks.desk(key, viewer)
        if row is None:
            raise UnknownDesk()
        return desk_view(row, self.clock(), viewer, self.presence)

    async def history(self, key, limit):
        if await self.desks.desk(key) is None:
            raise UnknownDesk()
        rows = await self.desks.history(key, limit)
        return {"items": [dict(row, status=classify(row, row["continuity"])) for row in rows]}

    async def errors(self, key, limit):
        return {"items": await self.desks.errors(key, limit)}
