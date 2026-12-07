# SmartOffice - Group 7

SmartOffice is a dashboard for seven simulated height-adjustable desks. Employees can claim a desk, save their sitting and standing heights, and get a reminder when they have been sitting too long. Managers can move desks together and schedule cleaning windows that raise the desks and return them afterwards.

A physical PicoBricks board connected to the computer by USB flashes and buzzes before a desk moves. Tap its button during the ten-second countdown to cancel the move.

## First-time setup

1. Install Python 3 and Docker Desktop, then start Docker Desktop. Open the project folder containing `compose.yaml` in VS Code and open a PowerShell terminal there.
2. Install the USB bridge dependency.

   ```powershell
   python -m pip install -r tools/requirements.txt
   ```

3. If the project folder has no `.env` file, run `Copy-Item .env.example .env`. Open `.env`, set `PICO_MODE=physical`, and save it.
4. If the board already has the SmartOffice firmware, plug it in with a micro-USB data cable. For a new board, first install Pico SDK 2.3.1, the Arm toolchain 15_2_Rel1, CMake and Ninja. The build script uses the Raspberry Pi Pico VS Code extension's tool folders. Run `python embedded/build.py`, hold **BOOTSEL** while plugging in the board, then copy `.local/firmware/smartoffice.uf2` to the `RPI-RP2` drive. The board restarts automatically.

## Run with the PicoBricks board

With Docker Desktop running and the board connected, run both commands from the project folder.

```powershell
docker compose up -d --build
python tools/usb_bridge.py
```

Leave the USB bridge running. Open [the dashboard](http://localhost:5173) and sign in with a demo account.

| Account | Email | Password |
| --- | --- | --- |
| Manager | `manager@smartoffice.test` | `demo-manager-password` |
| Employee (Alex) | `alex@smartoffice.test` | `demo-alex-password` |
| Employee (Sam) | `sam@smartoffice.test` | `demo-sam-password` |

To stop, press **Ctrl+C** in the bridge terminal, then run `docker compose down`.
