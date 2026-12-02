import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress

import httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from src.api.desks import routes
from src.integrations.wifi2ble_client import Wifi2BleClient
from src.repositories.database import Database
from src.repositories.desks import DeskRepository, StorageError
from src.services.monitoring import Monitoring


def create_app():
    database = Database()
    # HTTPX info logs include request URLs, which carry the vendor credential.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    client = httpx.AsyncClient(base_url=os.environ["SIMULATOR_BASE_URL"],
                               timeout=1.0, trust_env=False)
    source = Wifi2BleClient(client, os.environ["SIMULATOR_API_KEY"])
    monitor = Monitoring(source, DeskRepository(database.sessions))

    @asynccontextmanager
    async def lifespan(app):
        async with client:
            poller = asyncio.create_task(monitor.run())
            try:
                yield
            finally:
                poller.cancel()
                with suppress(asyncio.CancelledError):
                    await poller
                await database.engine.dispose()

    app = FastAPI(title="SmartOffice", lifespan=lifespan)
    @app.exception_handler(StorageError)
    async def storage_unavailable(request, exc):
        return JSONResponse({"error": {"code": "storage_unavailable",
                                       "message": "Desk readings are unavailable"}}, status_code=503)

    app.include_router(routes(monitor, database))
    return app


app = create_app()
