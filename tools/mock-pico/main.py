import http.client
import json
import os
import queue
import sys
import threading
import time
from urllib.parse import urlsplit


# the simulated shared pico used in mock mode
# type short or long then enter in the attached container to press the button
def run(config):
    origin = urlsplit(config["backend_url"])
    path = "/api/pico/" + config["device_id"]
    # one call to the pico routes of the backend with the token
    def request(endpoint, body=None):
        conn = http.client.HTTPConnection(origin.hostname, origin.port or 80, timeout=1)
        try:
            conn.request("GET" if body is None else "POST", path + endpoint,
                         None if body is None else json.dumps(body),
                         {"Authorization":"Bearer " + config["token"],"Content-Type":"application/json"})
            res = conn.getresponse()
            return res.status, json.loads(res.read(65536))
        finally:
            conn.close()

    presses = queue.Queue()
    # reads button presses typed on the console in the background
    def buttons():
        for line in sys.stdin:
            presses.put(line.strip())
    threading.Thread(target=buttons, daemon=True).start()
    current = None
    deadline = beat = poll = 0
    delivered = set()
    pending = None
    delay = 1
    while True:
        now = time.monotonic()
        # the event ran out of time so go back to idle
        if current and now >= deadline:
            current = None
            print("idle", flush=True)
        while not presses.empty():
            press = presses.get()
            # a short press cancels a warning or acknowledges a reminder and a long press snoozes
            if current and not pending and press in ("short","long"):
                warning = current["kind"] in ("diagnostic_warning", "movement_warning")
                if not warning or press == "short":
                    action = "cancel" if warning else ("snooze" if press == "long" else "acknowledge")
                    pending = dict(event_id=current["event_id"], action=action)
        # about once a second send any press then fetch the event and confirm it was shown
        if now >= poll:
            try:
                if pending:
                    status, result = request("/response", pending)
                    if status not in (200,409): raise OSError("response unavailable")
                    print("response",pending["event_id"],pending["action"],status,flush=True)
                    pending = None
                status, snapshot = request("/events?first=true")
                if status != 200: raise OSError("snapshot unavailable")
                event = next(iter(snapshot["items"]),None)
                if event is not None and now + event["ttl_ms"]/1000 <= time.monotonic(): event = None
                if event and (not current or current["event_id"] != event["event_id"]):
                    print(event["event_id"], "red flash + buzzer" if event["kind"] in ("diagnostic_warning", "movement_warning") else "yellow", "operation", event.get("operation_id") or "-",flush=True)
                if current and not event: print("idle",flush=True)
                current = event
                if event:
                    deadline = now + event["ttl_ms"]/1000
                    if event["event_id"] not in delivered:
                        status,_ = request("/response",dict(event_id=event["event_id"],action="delivered"))
                        if status == 200: delivered.add(event["event_id"])
                else: delivered.clear()
                if now >= beat:
                    status,_ = request("/heartbeat",{})
                    if status != 200: raise OSError("heartbeat unavailable")
                    beat = now + 2
                delay = 1
            # on failure wait longer each time up to five seconds
            except (OSError,ValueError,http.client.HTTPException):
                delay = min(5,delay*2)
            poll = now + delay
        time.sleep(.025)


if __name__ == "__main__":
    run(dict(backend_url=os.environ.get("BACKEND_URL", "http://backend:8000"),
             device_id=os.environ["PICO_DEVICE_ID"], token=os.environ["PICO_TOKEN"]))
