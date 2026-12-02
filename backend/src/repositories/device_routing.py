from sqlalchemy import or_, select

from src.repositories.models import PicoDevice


def movement_device(key):
    # A provisioned physical board serves the whole floor, including while offline.
    return (select(PicoDevice).where(or_(PicoDevice.kind == "physical", PicoDevice.desk_id == key))
            .order_by((PicoDevice.kind == "physical").desc(), PicoDevice.device_id).limit(1))
