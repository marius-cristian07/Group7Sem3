import argparse
import http.client
import json
import os
import tempfile
from pathlib import Path
import re
import secrets
import time

import serial
from serial.tools import list_ports

# the text shown by help
HELP = """Relay bounded USB CDC frames between the PicoBricks board and the local API.

Run from the repository root after `docker compose up -d --build`: python tools/usb_bridge.py
Settings come from .env (or the environment), with the same defaults as compose.yaml.
"""


# the longest frame either side will accept
MAX_LINE = 256
ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
ACTIONS = {"delivered", "acknowledge", "snooze", "cancel"}
KINDS = {"movement_warning", "diagnostic_warning", "diagnostic_nudge", "sitting_reminder"}


# splits the serial byte stream into json frames one per line
# lines that are too long or not valid json are dropped
class Frames:
    def __init__(self):
        self.line = bytearray()
        self.discard = False

    def feed(self, chunk):
        for byte in chunk:
            if byte == 10:
                packet = bytes(self.line) if not self.discard else b""
                self.line.clear()
                self.discard = False
                try:
                    yield json.loads(packet.decode("ascii"))
                except (UnicodeError, ValueError, RecursionError):
                    pass
            elif len(self.line) == MAX_LINE:
                self.discard = True
            elif not self.discard:
                self.line.append(byte)


# writes one frame and fails if it was not fully written
def send(port, fields):
    frame = json.dumps(fields, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"
    if len(frame) > MAX_LINE or port.write(frame) != len(frame):
        raise OSError("Incomplete serial frame")


# sends a frame with a fresh random nonce and waits for the reply that echoes it
# so an old reply can never be taken for a new one
def exchange(port, frames, device_id, op, *fields):
    nonce = secrets.token_hex(8)
    send(port, [op, nonce, *fields])
    end = time.monotonic() + 0.8
    while time.monotonic() < end:
        for reply in frames.feed(port.read(min(256, port.in_waiting or 1))):
            if (isinstance(reply, list) and len(reply) == 5 and reply[:3] == ["pico", nonce, device_id]
                    and all(isinstance(s, str) for s in reply)):
                eid, action = reply[3:]
                if (not eid and not action) or (ID.fullmatch(eid) and action in ACTIONS and (op == "sync" or action == "cancel")):
                    return eid, action
    raise OSError("Pico handshake timed out")


class BackendUnavailable(Exception):
    pass


ROOT = Path(__file__).resolve().parents[1]
# the same defaults as compose so the bridge and backend agree without an env file
DEFAULTS = dict(PICO_MODE="mock", PICO_DEVICE_ID="picobricks", PICO_TOKEN="dev-only-pico-token-not-for-production-000",
                BACKEND_PORT="8000", FRONTEND_PORT="5173", PICO_SERIAL_PORT="auto")


# defaults then the env file then the environment like docker compose
def settings(env_file=ROOT / ".env", environ=os.environ):
    values = dict(DEFAULTS)
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.strip().partition("=")
            if sep and name in DEFAULTS and not name.startswith("#"):
                values[name] = value.strip().strip("\"'") or DEFAULTS[name]
    values.update({name: environ[name] for name in DEFAULTS if environ.get(name)})
    return values


# locks a file while the bridge runs so two bridges never share a board
def single_instance(path):
    path.parent.mkdir(exist_ok=True)
    handle = path.open("a+")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise SystemExit("Another USB bridge is already running. It reconnects by itself when the Pico is plugged in.")
    return handle


# talks to the pico routes of the local backend
class Backend:
    def __init__(self, device_id, token, directory, port=8000):
        self.device_id = device_id
        self.token = token
        self.port = int(port)
        if not re.fullmatch(r"[A-Za-z0-9]+", self.device_id):
            raise ValueError("Invalid physical device ID")
        self.journal = directory / (self.device_id + "-pending-cancel.json")

    # saves a cancel to disk before sending it
    # so a lost reply or a restart can send the same cancel again
    def remember_cancel(self, eid):
        with tempfile.NamedTemporaryFile(mode="w", dir=self.journal.parent, delete=False) as file:
            json.dump(eid, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(file.name, self.journal)

    # sends a saved cancel that never got through
    def retry_cancel(self):
        if self.journal.exists():
            eid = json.loads(self.journal.read_text())
            if not isinstance(eid,str) or not ID.fullmatch(eid):
                raise ValueError("Invalid pending cancellation journal")
            status, _ = self.request("response", {"event_id":eid, "action":"cancel"})
            self.journal.unlink()
            print(f"{self.device_id} {eid} replayed cancel HTTP {status}", flush=True)

    def response(self, eid, action):
        if action == "cancel":
            self.remember_cancel(eid)
        status, _ = self.request("response", {"event_id":eid, "action":action})
        if action == "cancel":
            self.journal.unlink()
        return status

    # one http call with the pico token
    # refuses oversized answers and treats a closed event as a normal answer
    def request(self, route, body=None):
        conn = http.client.HTTPConnection("localhost", self.port, timeout=1)
        try:
            conn.request("GET" if body is None else "POST", f"/api/pico/{self.device_id}/{route}",
                         json.dumps(body) if body is not None else None,
                         {"Content-Type":"application/json", "Authorization":"Bearer " + self.token})
            reply = conn.getresponse()
            raw = reply.read(8193)
            if len(raw) > 8192:
                raise ValueError("Oversized backend response")
            if reply.status != 200 and not (route == "response" and reply.status == 409):
                raise OSError(f"Backend returned HTTP {reply.status}")
            return reply.status, json.loads(raw)
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise BackendUnavailable(str(exc)) from exc
        finally:
            conn.close()


# one round with the board
# send any saved cancel then ping the board then pass the current event to it
def sync(port, frames, api, *, heartbeat=True):
    api.retry_cancel()
    eid, pending = exchange(port, frames, api.device_id, "ping")
    # the board had a button press waiting so forward that first
    if pending:
        forward(port, api, eid, pending)
        return
    if heartbeat:
        api.request("heartbeat", {})
    start = time.monotonic()
    _, snapshot = api.request("events?first=true")
    selected = ["", "idle", "0"]
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("items"), list):
        raise BackendUnavailable("Invalid backend snapshot")
    if snapshot["items"]:
        event = snapshot["items"][0]
        if (not isinstance(event, dict) or not isinstance(event.get("event_id"), str)
                or not ID.fullmatch(event["event_id"]) or not isinstance(event.get("kind"), str)
                or event["kind"] not in KINDS or type(event.get("ttl_ms")) is not int):
            raise BackendUnavailable("Invalid backend event")
        ttl = event["ttl_ms"] - int((time.monotonic() - start) * 1000)
        if 0 < ttl <= 3600000:
            selected = [event["event_id"], event["kind"], str(ttl)]
    # the board answers with a delivery or a press for that event
    eid, action = exchange(port, frames, api.device_id, "sync", *selected)
    if action:
        if action == "delivered" and eid != selected[0]:
            raise ValueError("Pico delivery ID differs from the active event")
        forward(port, api, eid, action)


# passes a board answer to the backend and tells the board if it was accepted
def forward(port, api, eid, action):
    status = api.response(eid, action)
    send(port, ["commit" if status == 200 else "reject", eid, action])
    print(f"{api.device_id} {eid} {action} HTTP {status}", flush=True)


# finds the pico by its usb id unless a port is set
def choose_port(setting):
    if setting and setting != "auto":
        return setting
    ports = [p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x2e8a, 0x000a)]
    if len(ports) != 1:
        raise OSError("Auto-detection requires one Pico CDC port; set PICO_SERIAL_PORT for multiple boards")
    return ports[0]


# keeps the board and backend in step about once a second with a heartbeat every two
# reconnects and waits longer after each failure up to five seconds
def run(api, serial_port):
    last_error = None
    delay = 1
    while True:
        try:
            api.retry_cancel()
            name = choose_port(serial_port)
            with serial.Serial(name, 115200, timeout=0.05, write_timeout=0.3) as port:
                port.reset_input_buffer()
                frames = Frames()
                next_beat = 0
                while True:
                    start = time.monotonic()
                    try:
                        beat = start >= next_beat
                        sync(port, frames, api, heartbeat=beat)
                        if beat:
                            next_beat = start + 2
                    # the port stays open and the board keeps showing its last event until it expires
                    except BackendUnavailable as exc:
                        message = str(exc)
                        if message != last_error:
                            print(f"Waiting: {message}", flush=True)
                        last_error = message
                        time.sleep(delay)
                        delay = min(5, delay * 2)
                        continue
                    if last_error != "":
                        print(f"{api.device_id} responsive on {name}", flush=True)
                    last_error = ""
                    delay = 1
                    time.sleep(max(0, 1 - (time.monotonic() - start)))
        except (OSError, ValueError, KeyError, BackendUnavailable, http.client.HTTPException) as exc:
            message = str(exc)
            if message != last_error:
                print(f"Waiting: {message}", flush=True)
            last_error = message
            time.sleep(delay)
            delay = min(5, delay * 2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=HELP)
    parser.add_argument("--port", help="The Pico's serial port, e.g. COM7 or /dev/ttyACM0 (default: PICO_SERIAL_PORT)")
    args = parser.parse_args()
    config = settings()
    if config["PICO_MODE"] != "physical":
        raise SystemExit("Set PICO_MODE=physical in .env, then run docker compose up -d --build.")
    local = ROOT / ".local"
    lock = single_instance(local / "usb_bridge.lock")
    # the saved cancel lives in the local folder
    api = Backend(config["PICO_DEVICE_ID"], config["PICO_TOKEN"], local, config["BACKEND_PORT"])
    print(f"SmartOffice dashboard: http://localhost:{config['FRONTEND_PORT']}", flush=True)
    print("Leave this running while using the Pico. It reconnects when the Pico is unplugged and plugged in.", flush=True)
    try:
        run(api, args.port or config["PICO_SERIAL_PORT"])
    except KeyboardInterrupt:
        pass
