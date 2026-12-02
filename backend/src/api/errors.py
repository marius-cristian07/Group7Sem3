from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel


class DeskErrorView(BaseModel):
    desk_id: str
    generation: int
    source_time_s: int
    error_code: int
    first_observed_at: datetime


class ErrorList(BaseModel):
    items: list[DeskErrorView]


def routes(monitor, auth):
    router = APIRouter(prefix="/api")

    @router.get("/errors", response_model=ErrorList, dependencies=[Depends(auth.manager)])
    async def errors(desk_id: str | None = None, limit: int = Query(50, ge=1, le=200)):
        return await monitor.errors(desk_id, limit)

    return router
