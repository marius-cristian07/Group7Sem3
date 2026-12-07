from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from src.services.accounts import Accounts


# every request body here refuses fields it does not know
class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class All(Body):
    all: Literal[True]


# a list of desks without repeats sorted so the same group looks the same
class SelectedDesks(Body):
    desk_ids: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_desks(self):
        if len(set(self.desk_ids)) != len(self.desk_ids):
            raise ValueError("Duplicate desk")
        self.desk_ids.sort()
        return self


# the height range the simulator desks can reach and a clock time like eighteen hundred
Height = Annotated[StrictInt, Field(ge=680,le=1320)]
Wall = Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]


# a weekly cleaning window that raises desks at the start and lowers them at the end
class Window(Body):
    scope: All
    timezone: Literal["Europe/Copenhagen"]
    weekdays: list[Annotated[StrictInt, Field(ge=1,le=7)]] = Field(min_length=1,max_length=7)
    start_local: Wall
    end_local: Wall
    raise_mm: Height = 1150
    return_mm: Height = 720
    active: bool = True

    @model_validator(mode="after")
    def valid(self):
        if self.start_local == self.end_local or self.raise_mm <= self.return_mm:
            raise ValueError("Choose different times and a lower return height")
        if len(set(self.weekdays)) != len(self.weekdays):
            raise ValueError("Duplicate weekday")
        return self


# start a saved cleaning schedule now
class Manual(Body):
    schedule_id: UUID
    client_request_id: UUID


# move all desks or some desks to one height
class Group(Body):
    scope: All | SelectedDesks
    target_mm: Height
    client_request_id: UUID


def routes(service,auth):
    router = APIRouter(prefix="/api")

    @router.get("/schedules")
    async def schedules(actor=Depends(auth.current)):
        return await service.schedules(actor)

    # shows when the next window would start and end before saving it
    @router.post("/schedules/preview")
    async def preview(body: Window,actor=Depends(auth.write)):
        Accounts.require_manager(actor)
        return service.preview(body.model_dump())

    @router.post("/schedules",status_code=201)
    async def save(body: Window,actor=Depends(auth.write)):
        return await service.save(actor,body.model_dump())

    @router.put("/schedules/{key}")
    async def update(key: UUID,body: Window,actor=Depends(auth.write)):
        return await service.save(actor,body.model_dump(),key)

    @router.delete("/schedules/{key}",status_code=204)
    async def delete(key: UUID,actor=Depends(auth.write)):
        await service.delete(actor,key)

    @router.post("/group-moves",status_code=202)
    async def move(body: Group,actor=Depends(auth.write)):
        return await service.start(actor,body.client_request_id,group={"desk_ids":getattr(body.scope,"desk_ids",None),"raise_mm":body.target_mm})

    @router.post("/cleaning-runs",status_code=202)
    async def start(body: Manual,actor=Depends(auth.write)):
        return await service.start(actor,body.client_request_id,schedule_id=body.schedule_id)

    @router.get("/cleaning-runs")
    async def runs(actor=Depends(auth.current)):
        return await service.runs(actor)

    @router.get("/cleaning-runs/{key}")
    async def detail(key:UUID,actor=Depends(auth.current)):
        return await service.runs(actor,key)

    # lowers the desks of a cleaning run back to the return height
    @router.post("/cleaning-runs/{key}/return")
    async def resume(key:UUID,actor=Depends(auth.write)):
        return await service.decide_return(actor,key)

    # cancels a group move or cleaning run while its warning counts down
    @router.post("/operations/{key}/cancel")
    async def cancel(key:UUID,actor=Depends(auth.write)):
        return await service.cancel(actor,key)

    return router
