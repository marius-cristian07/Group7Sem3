"""USB framing and device evidence, independent of the actual serial driver."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import usb_bridge as bridge


EID = "9a155296-ce80-4ad9-be9c-d9a67112db48"


class Port:
    def __init__(self, respond):
        self.respond = respond
        self.buffer = bytearray()
        self.sent = []

    def write(self, payload):
        fields = json.loads(payload)
        self.sent.append(fields)
        if fields[0] != "commit":
            self.buffer.extend(self.respond(fields))
        return len(payload)

    @property
    def in_waiting(self):
        return len(self.buffer)

    def read(self, size):
        size = min(size, 3)
        data = bytes(self.buffer[:size])
        del self.buffer[:size]
        return data


class API:
    device_id = "picobricks"

    def __init__(self, items):
        self.items = items
        self.calls = []

    def request(self, route, body=None):
        self.calls.append((route, body))
        return 200, {"items":self.items}


def reply(fields, action="", device="picobricks"):
    eid = EID if action else ""
    return json.dumps(["pico", fields[1], device, eid, action]).encode() + b"\r\n"


class BridgeTests(unittest.TestCase):
    def test_partial_oversized_and_malformed(self):
        frames = bridge.Frames()
        self.assertEqual(list(frames.feed(b"[")), [])
        self.assertEqual(list(frames.feed(b'1]\r\ninvalid\n' + b"x"*900 + b'\n[2]\n')), [[1], [2]])
        self.assertLessEqual(len(frames.line), bridge.MAX_LINE)

    def test_no_recent_matching_pico_no_heartbeat(self):
        for response in (b"", b"bad\n", reply(["ping","previous"]), reply(["ping","previous"], device="other")):
            api, port = API([]), Port(lambda fields: response)
            with patch.object(bridge.time, "monotonic", side_effect=[0, 0, 1]):
                with self.assertRaises(OSError):
                    bridge.sync(port, bridge.Frames(), api)
            self.assertEqual(api.calls, [])

    def test_forward_actual_responses_and_stable_ids(self):
        event = {"event_id":EID, "kind":"sitting_reminder", "ttl_ms":4500}
        api, frames = API([event]), bridge.Frames()
        actions = iter(["", "delivered", "", "snooze", "", "snooze"])
        port = Port(lambda fields: reply(fields, next(actions)))
        for _ in range(3):
            bridge.sync(port, frames, api)
        self.assertEqual([body for route, body in api.calls if route == "response"], [
            {"event_id":EID, "action":action} for action in ("delivered", "snooze", "snooze")])
        self.assertEqual([frame for frame in port.sent if frame[0] == "commit"], [
            ["commit", EID, action] for action in ("delivered", "snooze", "snooze")])

    def test_poll_between_heartbeats_requires_the_board(self):
        api, port = API([]), Port(reply)
        bridge.sync(port, bridge.Frames(), api, heartbeat=False)
        self.assertEqual([frame[0] for frame in port.sent], ["ping", "sync"])
        self.assertEqual(api.calls, [("events?first=true", None)])

    def test_malformed_snapshot_does_not_crash_or_change_outputs(self):
        for event in (None, {}, {"event_id": EID, "kind": [], "ttl_ms": 10},
                      {"event_id": EID, "kind": "sitting_reminder", "ttl_ms": None}):
            port = Port(reply)
            with self.assertRaises(bridge.BackendUnavailable):
                bridge.sync(port, bridge.Frames(), API([event]))
            self.assertEqual([frame[0] for frame in port.sent], ["ping"])

    def test_expired_event_clears_and_silent_board_cannot_generate_receipt(self):
        api = API([{"event_id":EID,"kind":"sitting_reminder","ttl_ms":0}])
        port = Port(reply)
        bridge.sync(port, bridge.Frames(), api)
        self.assertEqual(port.sent[-1][2:], ["", "idle", "0"])
        self.assertEqual([route for route, _ in api.calls], ["heartbeat", "events?first=true"])


if __name__ == "__main__":
    unittest.main()
