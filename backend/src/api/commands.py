from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictInt


# the request id makes retries of the same move safe
class Move(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_mm: StrictInt
    client_request_id: UUID


# the note a manager writes when settling an uncertain move
class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(min_length=1, max_length=1000)


def routes(control, auth):
    router = APIRouter(prefix="/api")

    @router.post("/desks/{desk_id}/move", status_code=202)
    async def move(desk_id: str, body: Move, actor=Depends(auth.write)):
        return await control.create(actor, desk_id, body.target_mm, body.client_request_id)

    @router.get("/commands/{key}")
    async def read(key: UUID, actor=Depends(auth.current)):
        return await control.read(actor, key)

    @router.post("/commands/{key}/cancel")
    async def cancel(key: UUID, actor=Depends(auth.write)):
        return await control.cancel(actor, key)

    # a manager settles a move whose result is uncertain
    @router.post("/commands/{key}/reconcile")
    async def review(key: UUID, body: Review, actor=Depends(auth.write)):
        return await control.reconcile(actor, key, body.note)

    return router
