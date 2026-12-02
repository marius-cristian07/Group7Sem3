"""Process-level crash fixture. Runs the application lifespan with a frozen clock and recorded sends."""
import asyncio
from datetime import datetime
import os
from pathlib import Path
import sys

import uvicorn

from src.integrations.wifi2ble_client import Wifi2BleClient
from src.services.desk_control import DeskControl
from src.services.monitoring import Monitoring


async def idle(self):
    await asyncio.Event().wait()


async def recorded(self,key,target):
    Path(os.environ["GATE_DIR"],"put").touch()
    return target


async def pause(self,key):
    Path(os.environ["GATE_DIR"],"reserved").touch()
    await asyncio.Event().wait()


if __name__=="__main__":
    from src.main import create_app
    original = DeskControl.poll_once
    async def poll(self):
        self.clock = lambda: datetime.fromisoformat(os.environ["GATE_CLOCK"])
        await original(self)
        if sys.argv[1]=="resume":
            Path(os.environ["GATE_DIR"],"recovered").touch()
    DeskControl.poll_once = poll
    Monitoring.run = idle
    Wifi2BleClient.set_target_mm = recorded
    if sys.argv[1]=="pause":
        DeskControl._send_reserved = pause
    uvicorn.run(create_app(),host="127.0.0.1",port=0,log_level="error")
