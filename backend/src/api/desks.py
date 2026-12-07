from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict


# claiming a desk takes no fields so any extra field is refused
class EmptyClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")


# the latest reading the simulator gave for a desk
class TelemetryView(BaseModel):
    height_mm: int | None
    speed_mm_s: int | None
    source_status: str | None
    position_lost: bool | None
    overload_up: bool | None
    overload_down: bool | None
    anti_collision: bool | None
    activations: int | None
    sit_stand_count: int | None
    generation: int
    status: str
    continuity: str


# how long the person at the desk has been sitting and their reminder state
class SittingView(BaseModel):
    seconds: int
    reminder: Literal["pending", "delivered", "acknowledge", "snooze"] | None


# everything the dashboard shows about one desk
class DeskView(TelemetryView):
    warning_device_online: bool = False
    warning_device: Literal["physical", "mock"] | None = None
    latest_command_id: str | None = None
    sitting: SittingView | None
    desk_id: str
    name: str
    x: int
    y: int
    min_mm: int
    max_mm: int
    last_seen_at: datetime | None
    active_fault: bool
    actionable: bool
    claimed: bool
    claimed_by_me: bool
    available_to_claim: bool


# all desks plus whether the monitor can reach the simulator
class DeskList(BaseModel):
    items: list[DeskView]
    monitoring: Literal["starting", "online", "degraded"]
    diagnostic: str | None
    last_discovery_at: datetime | None


def routes(monitor, database, accounts, auth):
    router = APIRouter(prefix="/api")

    @router.get("/desks", response_model=DeskList)
    async def desks(actor=Depends(auth.current)):
        return await monitor.dashboard(actor.user_id)

    @router.get("/desks/{desk_id}", response_model=DeskView)
    async def detail(desk_id: str, actor=Depends(auth.current)):
        return await monitor.detail(desk_id, actor.user_id)

    # claim makes the desk yours and release gives it back
    @router.post("/desks/{desk_id}/claim")
    async def claim(desk_id: str, body: EmptyClaim | None = None, actor=Depends(auth.write)):
        return await accounts.ownership(actor, desk_id)

    @router.delete("/desks/{desk_id}/claim", status_code=204)
    async def release(desk_id: str, actor=Depends(auth.write)):
        await accounts.ownership(actor, desk_id, release=True)

    # live means the process runs and ready means the database is usable too
    @router.get("/health/live")
    async def live():
        return {"status": "live"}

    @router.get("/health/ready")
    async def ready():
        if await database.ready():
            return {"status": "ready"}
        return JSONResponse({"error": {"code": "database_unready",
                                       "message": "Database schema unavailable"}}, status_code=503)

    return router
