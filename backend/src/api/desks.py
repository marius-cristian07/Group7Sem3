from datetime import datetime
from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class DeskView(BaseModel):
    desk_id: str
    name: str
    zone: str
    x: int
    y: int
    height_mm: int
    speed_mm_s: int
    status: str
    last_seen_at: datetime
    available: bool
    active_fault: bool


class DeskList(BaseModel):
    items: list[DeskView]
    monitoring: Literal["starting", "online", "degraded"]


def routes(monitor, database):
    router = APIRouter(prefix="/api")

    @router.get("/desks", response_model=DeskList)
    async def desks():
        return await monitor.dashboard()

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
