from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict


class DeviceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    action: Literal["delivered","acknowledge","snooze","cancel"]


def routes(devices):
    router = APIRouter(prefix="/api/pico/{device_id}")

    async def scoped(device_id: str, authorization: str = Header("")):
        scheme, _, token = authorization.partition(" ")
        return await devices.authenticate(device_id, token if scheme.lower() == "bearer" else "")

    @router.get("/events")
    async def events(desk=Depends(scoped), first: bool = Query(False)):
        snapshot = await devices.snapshot(desk=desk)
        if first:
            snapshot["items"] = snapshot["items"][:1]
        return snapshot

    @router.post("/heartbeat")
    async def heartbeat(device_id: str, desk=Depends(scoped)):
        return await devices.heartbeat(device_id)

    @router.post("/response")
    async def respond(data: DeviceResponse, desk=Depends(scoped)):
        return await devices.respond(data.event_id, data.action, desk=desk)

    return router
