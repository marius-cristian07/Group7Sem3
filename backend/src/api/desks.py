from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict


class EmptyClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")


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
    baseline_posture: str | None
    generation: int
    status: str
    continuity: str
    available: bool


class Reading(TelemetryView):
    observed_at: datetime
    id: int


class ReadingList(BaseModel):
    items: list[Reading]


class SittingView(BaseModel):
    seconds: int
    reminder: Literal["pending", "delivered", "acknowledge", "snooze"] | None


class DeskView(TelemetryView):
    warning_device_online: bool = False
    warning_device: Literal["physical", "mock"] | None = None
    latest_command_id: str | None = None
    sitting: SittingView | None
    desk_id: str
    name: str
    zone: str
    x: int
    y: int
    manufacturer: str
    min_mm: int
    max_mm: int
    last_seen_at: datetime | None
    last_discovered_at: datetime | None
    active_fault: bool
    actionable: bool
    claimed: bool
    claimed_by_me: bool
    available_to_claim: bool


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

    @router.get("/desks/{desk_id}/history", response_model=ReadingList, dependencies=[Depends(auth.current)])
    async def history(desk_id: str, limit: int = Query(50, ge=1, le=200)):
        return await monitor.history(desk_id, limit)

    @router.post("/desks/{desk_id}/claim")
    async def claim(desk_id: str, body: EmptyClaim | None = None, actor=Depends(auth.write)):
        return await accounts.ownership(actor, desk_id)

    @router.delete("/desks/{desk_id}/claim", status_code=204)
    async def release(desk_id: str, actor=Depends(auth.write)):
        await accounts.ownership(actor, desk_id, release=True)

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
