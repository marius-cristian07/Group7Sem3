from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query
from pydantic import BaseModel, ConfigDict


# what the pico reports back after showing or answering an event
class DeviceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    action: Literal["delivered","acknowledge","snooze","cancel"]


def routes(devices):
    router = APIRouter(prefix="/api/pico/{device_id}")

    # the pico sends its token as a bearer header
    async def authenticated(device_id: str, authorization: str = Header("")):
        scheme, _, token = authorization.partition(" ")
        devices.authenticate(device_id, token if scheme.lower() == "bearer" else "")

    # the pico polls here and on its first poll after start only gets one event
    @router.get("/events", dependencies=[Depends(authenticated)])
    async def events(first: bool = Query(False)):
        snapshot = await devices.snapshot()
        if first:
            snapshot["items"] = snapshot["items"][:1]
        return snapshot

    # keeps the pico marked online
    @router.post("/heartbeat", dependencies=[Depends(authenticated)])
    async def heartbeat():
        return await devices.heartbeat()

    @router.post("/response", dependencies=[Depends(authenticated)])
    async def respond(data: DeviceResponse):
        return await devices.respond(data.event_id, data.action)

    return router
