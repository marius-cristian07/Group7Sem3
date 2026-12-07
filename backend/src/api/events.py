from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel


# the dashboard tells the backend it is open and visible
class Presence(BaseModel):
    console_id: UUID
    visible: bool


# the dashboard confirms it showed a movement warning
class Receipt(BaseModel):
    console_id: UUID
    operation_id: UUID | None = None
    command_id: UUID | None = None


def routes(devices, auth):
    router = APIRouter(prefix="/api/events")

    # the warnings and reminders the signed in person should see now
    @router.get("")
    async def events(actor=Depends(auth.current)):
        return await devices.snapshot(actor=actor)

    @router.post("/heartbeat", status_code=204)
    async def heartbeat(data: Presence, actor=Depends(auth.write)):
        await devices.console(actor, data.console_id, data.visible)

    @router.post("/{eid}/delivered")
    async def delivered(eid: UUID, data: Receipt, actor=Depends(auth.write)):
        return await devices.respond(eid, "delivered", actor=actor, cid=data.console_id, command=data.command_id, operation=data.operation_id)

    return router
