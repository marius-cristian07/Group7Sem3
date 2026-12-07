from dataclasses import dataclass
import os

from sqlalchemy import URL


# builds the postgres address from the database settings in the environment
def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ.get("DB_HOST", "database"),
        port=5432,
        database=os.environ["DB_NAME"],
    )


# development defaults that are also in compose
# the backend refuses them when env is production
DEV_APP_SECRET = "dev-only-app-secret-not-for-production-0000"
DEV_PICO_TOKEN = "dev-only-pico-token-not-for-production-000"


def production() -> bool:
    return os.environ.get("ENV", "development") == "production"


# the key that signs session cookies and csrf tokens
def app_secret() -> str:
    secret = os.environ.get("APP_SECRET", "")
    if not secret:
        raise ValueError("Set APP_SECRET")
    if production() and (secret == DEV_APP_SECRET or len(secret) < 32):
        raise ValueError("ENV=production: set APP_SECRET to a private value of at least 32 characters")
    return secret


# the one shared pico read from the environment
# mock means the mock pico container and physical means the usb bridge
@dataclass(frozen=True)
class PicoSettings:
    mode: str
    device_id: str | None
    token: str | None

    @property
    def configured(self):
        return self.device_id is not None


# reads and checks the pico settings so a bad setup stops the backend at start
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
    if production() and token == DEV_PICO_TOKEN:
        raise ValueError("ENV=production: set PICO_TOKEN to a private value")
    return PicoSettings(mode, device_id, token)
