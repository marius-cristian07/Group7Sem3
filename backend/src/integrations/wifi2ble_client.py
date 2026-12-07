from dataclasses import dataclass
from typing import Annotated

import httpx
from pydantic import BaseModel, ConfigDict, StringConstraints, TypeAdapter, ValidationError


# any problem talking to the simulator with the http status when there was one
class IntegrationError(Exception):

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


# desk ids look like bluetooth addresses such as six pairs of hex digits
DeskId = Annotated[str, StringConstraints(pattern=r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")]
discovery = TypeAdapter(list[DeskId])


# the json shapes the simulator sends checked strictly so bad data is caught early
class VendorRecord(BaseModel):
    model_config = ConfigDict(strict=True)


class Config(VendorRecord):
    name: str
    manufacturer: str


class State(VendorRecord):
    position_mm: int
    speed_mms: int
    status: str
    isPositionLost: bool
    isOverloadProtectionUp: bool
    isOverloadProtectionDown: bool
    isAntiCollision: bool


class Usage(VendorRecord):
    activationsCounter: int
    sitStandCounter: int


class HistoricalError(VendorRecord):
    time_s: int
    errorCode: int


class SnapshotPayload(VendorRecord):
    config: Config
    state: State
    usage: Usage
    lastErrors: list[HistoricalError]


# one desk reading turned into the names the backend uses
@dataclass(frozen=True)
class Snapshot:
    desk_id: str
    name: str
    manufacturer: str
    height_mm: int
    speed_mm_s: int
    source_status: str
    position_lost: bool
    overload_up: bool
    overload_down: bool
    anti_collision: bool
    activations: int
    sit_stand_count: int
    errors: tuple[tuple[int, int], ...]


# talks to the supplied desk simulator over its rest api
# the api key is part of every path
class Wifi2BleClient:
    def __init__(self, http: httpx.AsyncClient, api_key: str):
        self.http = http
        self.desks_path = f"{api_key}/desks"

    # any http error or bad json becomes an integration error
    async def _get(self, path):
        try:
            response = await self.http.get(path)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            raise IntegrationError(f"simulator returned HTTP {code}", code) from None
        except (httpx.RequestError, ValueError, UnicodeError):
            raise IntegrationError("simulator unavailable or invalid JSON") from None

    async def list_desk_ids(self) -> list[str]:
        payload = await self._get(self.desks_path)
        try:
            return discovery.validate_python(payload, strict=True)
        except ValidationError:
            raise IntegrationError("invalid discovery response") from None

    # asks the desk to move and returns the height the simulator accepted
    # if the answer is unclear the move counts as unconfirmed
    async def set_target_mm(self, desk_id: str, target: int) -> int:
        try:
            response = await self.http.put(f"{self.desks_path}/{desk_id}/state", json={"position_mm": target},
                                           follow_redirects=False)
            response.raise_for_status()
            body = response.json()
            if response.status_code != 200 or not isinstance(body, dict) or type(body.get("position_mm")) is not int:
                raise ValueError()
            return body["position_mm"]
        except (httpx.HTTPError, ValueError, UnicodeError):
            raise IntegrationError("movement result unconfirmed") from None

    async def read_desk(self, desk_id: str) -> Snapshot:
        payload = await self._get(f"{self.desks_path}/{desk_id}")
        try:
            desk = SnapshotPayload.model_validate(payload)
        except ValidationError:
            raise IntegrationError("invalid desk snapshot") from None
        return Snapshot(
            desk_id=desk_id, name=desk.config.name, manufacturer=desk.config.manufacturer,
            height_mm=desk.state.position_mm, speed_mm_s=desk.state.speed_mms,
            source_status=desk.state.status, position_lost=desk.state.isPositionLost,
            overload_up=desk.state.isOverloadProtectionUp,
            overload_down=desk.state.isOverloadProtectionDown,
            anti_collision=desk.state.isAntiCollision, activations=desk.usage.activationsCounter,
            sit_stand_count=desk.usage.sitStandCounter,
            errors=tuple((error.time_s, error.errorCode) for error in desk.lastErrors),
        )
