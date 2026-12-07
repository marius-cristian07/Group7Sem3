from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict


# a persons sit and stand heights and how long they may sit before a reminder
class Preferences(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    sit_mm: int
    stand_mm: int
    sit_limit_min: int


def routes(accounts, auth):
    router = APIRouter(prefix="/api/users/me")

    @router.get("/preferences", response_model=Preferences)
    async def get_preferences(actor=Depends(auth.current)):
        return await accounts.preferences(actor)

    @router.put("/preferences", response_model=Preferences)
    async def save_preferences(values: Preferences, actor=Depends(auth.write)):
        return await accounts.preferences(actor, values.model_dump())

    return router
