import asyncio
from datetime import UTC, datetime
import logging
import time

from src.integrations.wifi2ble_client import IntegrationError
from src.repositories.desks import StorageError
from src.services.ergonomics import FLAGS, FRESH_FOR, active_fault, classify, observe_sitting

logger = logging.getLogger("uvicorn.error")
COUNTERS = ("activations", "sit_stand_count")
FIELDS = ("height_mm", "speed_mm_s", "source_status", *FLAGS, *COUNTERS)
# query columns used to build the view but not sent to the browser
HIDDEN = ("claimant", "viewer_has_claim", "sit_mm", "stand_mm", "started_at", "seq", "response", "delivered_at",
          "latest_command_id")


# a fresh desk turns stale when it has not answered for five seconds
def continuity_at(row, now):
    if row["continuity"] == "fresh" and now - row["last_seen_at"] >= FRESH_FOR:
        return "stale"
    return row["continuity"]


# turns a database row into what the dashboard shows for one desk
# the sit or stand line is halfway between the claimants two heights
def desk_view(row, now, viewer=None, warning_device=None, warning_device_online=False):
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
    telemetry = {key: value for key, value in row.items() if key not in HIDDEN}
    return dict(telemetry, warning_device=warning_device, warning_device_online=warning_device_online,
                latest_command_id=str(latest) if latest else None, sitting=sitting, continuity=continuity,
                status=status, active_fault=active_fault(row), actionable=actionable,
                claimed=claimant is not None, claimed_by_me=claimant is not None and claimant == viewer,
                available_to_claim=actionable and not claimant and not row.get("viewer_has_claim"))


# stamps when the desk moved failed or lost track so later moves can tell
def evidence(row, values, status, reset, at):
    found = {}
    if any(row[k] != v for k, v in values.items()) or status in ("moving", "error"):
        found["last_activity_at"] = at
    if status == "error":
        found["last_fault_at"] = at
    if status == "unknown" or reset:
        found["last_gap_at"] = at
    return found


class UnknownDesk(Exception):
    pass


# reads every desk from the simulator about once a second and stores it
class Monitoring:
    def __init__(self, source, desks, clock=lambda: datetime.now(UTC), monotonic=time.monotonic,
                 presence=None, pico=None):
        self.source = source
        self.desks = desks
        self.clock = clock
        self.monotonic = monotonic
        self.presence = presence
        self.pico = pico
        self.status = "starting"
        self.last_discovery = None
        self.diagnostic = None
        self.retry = {}

    # waits longer after each failure up to five seconds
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

    async def _transition(self, desk_id, state, at):
        async with self.desks.transition(desk_id, state, at) as db:
            await observe_sitting(db, desk_id, at, continuity=state)

    async def _expire(self, row, at):
        if row["continuity"] == "fresh" and continuity_at(row, at) == "stale":
            await self._transition(row["desk_id"], "stale", row["last_seen_at"] + FRESH_FOR)
            row["continuity"] = "stale"

    async def _offline(self, row, at):
        if row["continuity"] != "offline":
            await self._transition(row["desk_id"], "offline", at)

    # saves a reading
    # counters going down means the simulator restarted so the generation goes up
    async def _record(self, row, snapshot, at, read_started):
        if row["last_seen_at"] is not None and at - row["last_seen_at"] > FRESH_FOR:
            await self._expire(row, at)
        values = {f: getattr(snapshot, f) for f in FIELDS}
        status = classify(values, "fresh")
        reset = any(row[k] is not None and values[k] < row[k] for k in COUNTERS)
        previous = None
        if (not reset and status in ("seated", "standing") and classify(row, row["continuity"]) in ("seated", "standing")
                and row["height_mm"] == snapshot.height_mm and at - row["last_seen_at"] < FRESH_FOR):
            previous = row["last_seen_at"]
        found = evidence(row, values, status, reset, at)
        async with self.desks.observe(snapshot, at, values, row["generation"] + int(reset), read_started,
                                      previous, found) as db:
            await observe_sitting(db, snapshot.desk_id, at, values)

    # reads one desk and marks it offline if the simulator no longer has it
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
                    await self._transition(key, "unknown", self.clock())
                return "simulator authentication failed (401)" if exc.status == 401 else str(exc)
            self.retry.pop(key, None)
            await self._record(row, snapshot, self.clock(), read_started)
            return None

    # one round that lists the desks then reads two at a time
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

        rows = await self.desks.discover(ids)
        online = []
        for row in rows:
            if row["desk_id"] in ids:
                online.append(row)
            else:
                await self._expire(row, self.last_discovery)
                self.retry.pop(row["desk_id"], None)
                await self._offline(row, self.last_discovery)
        slots = asyncio.Semaphore(2)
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

    # polls once a second for as long as the backend runs
    async def run(self):
        while True:
            start = self.monotonic()
            await self.poll_once()
            await asyncio.sleep(max(0, 1 - (self.monotonic() - start)))

    # which pico warns about moves and whether it is online now
    def _device(self, now):
        if self.pico is None or not self.pico.configured:
            return dict(warning_device=None, warning_device_online=False)
        lease = self.presence.device(self.pico.device_id) if self.presence else None
        return dict(warning_device=self.pico.mode, warning_device_online=bool(lease and lease.live(now)))

    async def dashboard(self, viewer=None):
        rows = await self.desks.list_desks(viewer)
        now = self.clock()
        interrupted = self.last_discovery is not None and now - self.last_discovery >= FRESH_FOR
        return dict(items=[desk_view(row, now, viewer, **self._device(now)) for row in rows],
                    monitoring="degraded" if interrupted else self.status, diagnostic=self.diagnostic,
                    last_discovery_at=self.last_discovery)

    async def detail(self, key, viewer=None):
        row = await self.desks.desk(key, viewer)
        if row is None:
            raise UnknownDesk()
        now = self.clock()
        return desk_view(row, now, viewer, **self._device(now))

    async def errors(self, key, limit):
        return {"items": await self.desks.errors(key, limit)}
