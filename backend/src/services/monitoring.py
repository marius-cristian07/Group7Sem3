import asyncio
import logging
from datetime import UTC, datetime

from src.integrations.wifi2ble_client import IntegrationError
from src.repositories.desks import StorageError

logger = logging.getLogger("uvicorn.error")


class Monitoring:
    def __init__(self, source, desks, clock=lambda: datetime.now(UTC)):
        self.source = source
        self.desks = desks
        self.clock = clock
        self.status = "starting"

    async def poll_once(self):
        try:
            ids = await self.source.list_desk_ids()
            if not ids:
                raise IntegrationError("discovery returned no online desks")
            snapshot = await self.source.read_desk(min(ids))
            await self.desks.save(snapshot, self.clock())
        except (IntegrationError, StorageError) as exc:
            if self.status != "degraded":
                logger.warning("Desk monitoring degraded: %s", exc)
            self.status = "degraded"
        else:
            self.status = "online"

    async def run(self):
        while True:
            await self.poll_once()
            await asyncio.sleep(2)

    async def dashboard(self):
        items = await self.desks.list_desks()
        for item in items:
            item["active_fault"] = item["status"] == "Collision" or any(
                item[flag] for flag in ("position_lost", "overload_up", "overload_down", "anti_collision")
            )
        return {"items": items, "monitoring": self.status}
