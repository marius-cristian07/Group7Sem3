"""USB framing and device evidence, independent of the actual serial driver."""
import json
from pathlib import Path
import sys
import tempfile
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
        if fields[0] not in ("commit","reject"):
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

    def retry_cancel(self):
        pass

    def response(self, eid, action):
        return self.request("response", {"event_id":eid, "action":action})[0]

    def request(self, route, body=None):
        self.calls.append((route, body))
        return 200, {"items":self.items}


def reply(fields, action="", device="picobricks"):
    eid = EID if action else ""
    return json.dumps(["pico", fields[1], device, eid, action]).encode() + b"\r\n"


class BridgeTests(unittest.TestCase):
    def test_cancel_survives_lost_http_reply_and_host_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            first = bridge.Backend("test", "fixture", Path(directory))
            with patch.object(first,"request",side_effect=bridge.BackendUnavailable("offline")):
                with self.assertRaises(bridge.BackendUnavailable):
                    first.response(EID,"cancel")
            restarted = bridge.Backend("test", "fixture", Path(directory))
            with patch.object(restarted,"request",return_value=(200,{})) as post:
                restarted.retry_cancel()
                restarted.retry_cancel()
                post.assert_called_once_with("response",{"event_id":EID,"action":"cancel"})
            self.assertFalse(restarted.journal.exists())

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

    def test_pending_cancel_is_forwarded_before_heartbeat_or_new_warning(self):
        for status, result in ((200,"commit"),(409,"reject")):
            api, port = API([]), Port(lambda fields: reply(fields,"cancel"))
            api.request = lambda route,body: (api.calls.append((route,body)) or (status,{}))
            bridge.sync(port, bridge.Frames(), api)
            self.assertEqual(api.calls, [("response", {"event_id":EID, "action":"cancel"})])
            self.assertEqual(port.sent[-1], [result,EID,"cancel"])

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


class SettingsTests(unittest.TestCase):
    def test_settings_in_env_file_are_used(self):
        # Given an .env file that selects the physical Pico on another backend port
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text("PICO_MODE=physical\nBACKEND_PORT=18000\n# PICO_SERIAL_PORT=COM7\n", encoding="utf-8")

            # When the bridge reads its settings
            values = bridge.settings(env, environ={})

        # Then it uses them, and the defaults for the rest
        self.assertEqual((values["PICO_MODE"], values["BACKEND_PORT"], values["PICO_SERIAL_PORT"]),
                         ("physical", "18000", "auto"))

    def test_environment_overrides_the_env_file(self):
        # Given an .env file and an environment that disagree on the port
        with tempfile.TemporaryDirectory() as directory:
            env = Path(directory) / ".env"
            env.write_text("BACKEND_PORT=18000\n", encoding="utf-8")

            # When the bridge reads its settings
            values = bridge.settings(env, environ={"BACKEND_PORT": "28000"})

        # Then the environment wins, as it does for Docker Compose
        self.assertEqual(values["BACKEND_PORT"], "28000")

    def test_defaults_match_compose(self):
        # Given compose.yaml's defaults, When compared with the bridge's,
        # Then the bridge and the backend agree on a fresh clone with no .env
        compose = (Path(__file__).resolve().parents[2] / "compose.yaml").read_text(encoding="utf-8")
        for name in ("PICO_DEVICE_ID", "PICO_TOKEN", "BACKEND_PORT", "FRONTEND_PORT", "PICO_MODE"):
            self.assertIn("${%s:-%s}" % (name, bridge.DEFAULTS[name]), compose)

    def test_second_bridge_is_refused(self):
        # Given one bridge holding the lock
        with tempfile.TemporaryDirectory() as directory:
            lock = Path(directory) / "usb_bridge.lock"
            first = bridge.single_instance(lock)
            try:
                # When a second one starts, Then it stops with a message
                with self.assertRaises(SystemExit):
                    bridge.single_instance(lock)
            finally:
                first.close()


if __name__ == "__main__":
    unittest.main()
