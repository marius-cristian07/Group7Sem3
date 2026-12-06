from dataclasses import dataclass
import os

from sqlalchemy import URL


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ.get("DB_HOST", "database"),
        port=5432,
        database=os.environ["DB_NAME"],
    )


@dataclass(frozen=True)
class PicoSettings:
    """The single shared Pico. Its ID and token come from .env; there is no device table."""
    mode: str                # "physical" or "mock"
    device_id: str | None
    token: str | None

    @property
    def configured(self):
        return self.device_id is not None


def pico_settings() -> PicoSettings:
    mode = os.environ.get("PICO_MODE", "physical")
    if mode not in ("physical", "mock"):
        raise ValueError("PICO_MODE must be physical or mock")
    device_id = os.environ.get("PICO_DEVICE_ID", "").strip() or None
    token = os.environ.get("PICO_TOKEN", "").strip() or None
    if (device_id is None) != (token is None):
        raise ValueError("Set both PICO_DEVICE_ID and PICO_TOKEN, or neither")
    if device_id is not None and not (device_id.isascii() and device_id.isalnum()):
        raise ValueError("PICO_DEVICE_ID must be letters and digits")
    if token is not None and len(token) < 32:
        raise ValueError("PICO_TOKEN must be at least 32 characters")
    return PicoSettings(mode, device_id, token)
