import os

from sqlalchemy import select

from src.repositories.models import PicoDevice


def shared_device():
    # Keep one destination across the office, even after its heartbeat expires.
    mode = os.environ.get("PICO_MODE", "physical")
    if mode not in ("physical", "mock"):
        raise ValueError("PICO_MODE must be physical or mock")
    return select(PicoDevice).where(PicoDevice.kind == mode).order_by(PicoDevice.device_id).limit(1)
