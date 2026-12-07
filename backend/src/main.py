import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress

import httpx
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.api.pico import routes as pico_routes
from src.api.schedules import routes as schedule_routes
from src.services.scheduling import Scheduling
from src.api.events import routes as event_routes
from src.api.commands import routes as command_routes
from src.repositories.commands import CommandRepository
from src.services.desk_control import DeskControl
from src.repositories.events import EventRepository
from src.services.devices import Devices
from src.api.auth import BrowserAuth, routes as auth_routes
from src.api.users import routes as user_routes
from src.repositories.accounts import AccountRepository
from src.services.accounts import Accounts, AccountError
from src.api.desks import routes
from src.api.errors import routes as error_routes
from src.integrations.wifi2ble_client import Wifi2BleClient
from src.repositories.database import Database
from src.repositories.desks import DeskRepository, StorageError
from src.services.monitoring import Monitoring, UnknownDesk
from src.services.presence import Presence
from src.config import app_secret, pico_settings


# builds the whole backend
# tests pass a fake simulator and a fake clock and turn off the background loops
def create_app(source=None, clock=None, background=True):
    database = Database()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    client = None
    # without a fake the backend talks to the real desk simulator over http
    if source is None:
        client = httpx.AsyncClient(base_url=os.environ["SIMULATOR_BASE_URL"],
                                   timeout=1.0, trust_env=False)
        source = Wifi2BleClient(client, os.environ["SIMULATOR_API_KEY"])
    # remembers which dashboards and pico are open right now
    presence = Presence()
    pico = pico_settings()
    timing = {} if clock is None else {"clock": clock, "monotonic": lambda: clock().timestamp()}
    monitor = Monitoring(source, DeskRepository(database.sessions), presence=presence, pico=pico, **timing)

    clocked = {} if clock is None else {"clock": clock}
    control = DeskControl(CommandRepository(database.sessions), source, presence=presence, pico=pico, **clocked)

    scheduling = Scheduling(control)

    # starts the monitor and the move and schedule loops and stops them on shutdown
    @asynccontextmanager
    async def lifespan(app):
        loops = [monitor.run, control.run, scheduling.run] if background else []
        tasks = [asyncio.create_task(loop()) for loop in loops]
        try:
            yield
        finally:
            for task in reversed(tasks):
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            if client is not None:
                await client.aclose()
            await database.engine.dispose()

    app = FastAPI(title="SmartOffice", lifespan=lifespan)

    # stops browsers and proxies from caching any api answer
    @app.middleware("http")
    async def private_api_responses(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "private, no-store"
        return response

    # these turn known errors into the same json error shape for the dashboard
    @app.exception_handler(RequestValidationError)
    async def invalid_fields(request, exc):
        return JSONResponse({"error": {"code": "invalid_fields", "message": "Invalid request parameters"}},
                            status_code=422)

    @app.exception_handler(UnknownDesk)
    async def missing_desk(request, exc):
        return JSONResponse({"error": {"code": "unknown_desk", "message": "Desk not found"}}, status_code=404)

    @app.exception_handler(StorageError)
    async def storage_unavailable(request, exc):
        return JSONResponse({"error": {"code": "storage_unavailable",
                                       "message": "Desk readings are unavailable"}}, status_code=503)

    @app.exception_handler(AccountError)
    async def account_error(request, exc):
        return JSONResponse({"error": {"code": exc.code, "message": str(exc)}}, status_code=exc.status)

    # wires each service to its routes
    accounts = Accounts(AccountRepository(database.sessions), app_secret(), **clocked)
    auth = BrowserAuth(accounts)
    devices = Devices(EventRepository(database.sessions), presence=presence, pico=pico, **clocked)
    app.state.database, app.state.devices = database, devices
    app.state.monitor, app.state.control, app.state.scheduling = monitor, control, scheduling
    app.include_router(schedule_routes(scheduling, auth))
    app.include_router(command_routes(control, auth))
    app.include_router(pico_routes(devices))
    app.include_router(event_routes(devices, auth))
    app.include_router(auth_routes(auth))
    app.include_router(user_routes(accounts, auth))
    app.include_router(routes(monitor, database, accounts, auth))
    app.include_router(error_routes(monitor, auth))
    return app


app = create_app()
