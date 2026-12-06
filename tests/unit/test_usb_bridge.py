"""The USB bridge (tools/usb_bridge.py): frames, forwarding and settings, with a fake serial port and backend."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "tools"  # PLUMBING: the bridge is a script, not a package
sys.path.insert(0, str(TOOLS))
import usb_bridge as bridge  # noqa: E402

EID = "9a155296-ce80-4ad9-be9c-d9a67112db48"


class Port:
    """A Pico on the other end of the USB cable: `respond` gives its reply to each frame."""

    def __init__(self, respond):
        self.respond = respond
        self.buffer = bytearray()
        self.sent = []

    def write(self, payload):
        fields = json.loads(payload)
        self.sent.append(fields)
        if fields[0] not in ("commit", "reject"):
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
    """The backend's Pico endpoints, recording every call."""
    device_id = "picobricks"

    def __init__(self, items):
        self.items = items
        self.calls = []

    def retry_cancel(self):
        pass

    def response(self, eid, action):
        return self.request("response", {"event_id": eid, "action": action})[0]

    def request(self, route, body=None):
        self.calls.append((route, body))
        return 200, {"items": self.items}


def reply(fields, action="", device="picobricks"):
    eid = EID if action else ""
    return json.dumps(["pico", fields[1], device, eid, action]).encode() + b"\r\n"


# Frames and forwarding


def test_cancel_on_the_board_is_resent_after_a_lost_reply_and_a_bridge_restart(tmp_path):
    # Given a cancel whose HTTP reply was lost
    first = bridge.Backend("test", "fixture", tmp_path)
    with patch.object(first, "request", side_effect=bridge.BackendUnavailable("offline")):
        with pytest.raises(bridge.BackendUnavailable):
            first.response(EID, "cancel")

    # When the bridge restarts and retries twice
    restarted = bridge.Backend("test", "fixture", tmp_path)
    with patch.object(restarted, "request", return_value=(200, {})) as post:
        restarted.retry_cancel()
        restarted.retry_cancel()

    # Then the same cancel is sent exactly once more, and the journal is cleared
    post.assert_called_once_with("response", {"event_id": EID, "action": "cancel"})
    assert not restarted.journal.exists()


def test_partial_oversized_and_malformed_lines_are_dropped_and_good_frames_kept():
    # Given a frame reader that has seen half a frame
    frames = bridge.Frames()
    assert list(frames.feed(b"[")) == []

    # When the rest arrives with a malformed line and an oversized one
    parsed = list(frames.feed(b'1]\r\ninvalid\n' + b"x" * 900 + b'\n[2]\n'))

    # Then only the two good frames come out, and the buffer stays bounded
    assert parsed == [[1], [2]]
    assert len(frames.line) <= bridge.MAX_LINE


@pytest.mark.parametrize("response", [b"", b"bad\n", reply(["ping", "previous"]),
                                      reply(["ping", "previous"], device="other")],
                         ids=["silent", "garbled", "stale nonce", "other board"])
def test_no_heartbeat_is_sent_without_a_fresh_reply_from_the_matching_pico(response):
    # Given a board that does not answer this ping correctly
    api, port = API([]), Port(lambda fields: response)

    # When the bridge syncs, Then it gives up and tells the backend nothing
    with patch.object(bridge.time, "monotonic", side_effect=[0, 0, 1]):
        with pytest.raises(OSError):
            bridge.sync(port, bridge.Frames(), api)
    assert api.calls == []


def test_board_responses_are_forwarded_with_the_same_event_id():
    # Given a reminder on the board, which the person sees, then snoozes twice
    api, frames = API([{"event_id": EID, "kind": "sitting_reminder", "ttl_ms": 4500}]), bridge.Frames()
    actions = iter(["", "delivered", "", "snooze", "", "snooze"])
    port = Port(lambda fields: reply(fields, next(actions)))

    # When the bridge syncs three times
    for _ in range(3):
        bridge.sync(port, frames, api)

    # Then each answer reaches the backend and is committed on the board, under the same event ID
    assert [body for route, body in api.calls if route == "response"] == [
        {"event_id": EID, "action": action} for action in ("delivered", "snooze", "snooze")]
    assert [frame for frame in port.sent if frame[0] == "commit"] == [
        ["commit", EID, action] for action in ("delivered", "snooze", "snooze")]


@pytest.mark.parametrize("status, result", [(200, "commit"), (409, "reject")])
def test_pending_cancel_is_forwarded_before_any_heartbeat_or_warning(status, result):
    # Given a board holding a cancel press
    api, port = API([]), Port(lambda fields: reply(fields, "cancel"))
    api.request = lambda route, body: (api.calls.append((route, body)) or (status, {}))

    # When the bridge syncs
    bridge.sync(port, bridge.Frames(), api)

    # Then the cancel is the only call, and the board learns whether it was accepted
    assert api.calls == [("response", {"event_id": EID, "action": "cancel"})]
    assert port.sent[-1] == [result, EID, "cancel"]


def test_poll_between_heartbeats_still_needs_the_board_to_answer():
    # Given a board that answers, When the bridge polls without a heartbeat
    api, port = API([]), Port(reply)
    bridge.sync(port, bridge.Frames(), api, heartbeat=False)

    # Then it pinged the board before asking the backend for events
    assert [frame[0] for frame in port.sent] == ["ping", "sync"]
    assert api.calls == [("events?first=true", None)]


@pytest.mark.parametrize("event", [None, {}, {"event_id": EID, "kind": [], "ttl_ms": 10},
                                   {"event_id": EID, "kind": "sitting_reminder", "ttl_ms": None}],
                         ids=["null", "empty", "bad kind", "bad ttl"])
def test_malformed_snapshot_changes_nothing_on_the_board(event):
    # Given a backend snapshot with a malformed event
    port = Port(reply)

    # When the bridge syncs, Then it stops before sending the board anything but the ping
    with pytest.raises(bridge.BackendUnavailable):
        bridge.sync(port, bridge.Frames(), API([event]))
    assert [frame[0] for frame in port.sent] == ["ping"]


def test_expired_event_clears_the_board_and_sends_no_receipt():
    # Given an event whose time is up, and a board that says nothing back
    api = API([{"event_id": EID, "kind": "sitting_reminder", "ttl_ms": 0}])
    port = Port(reply)

    # When the bridge syncs
    bridge.sync(port, bridge.Frames(), api)

    # Then the board is told to go idle, and no receipt is invented
    assert port.sent[-1][2:] == ["", "idle", "0"]
    assert [route for route, _ in api.calls] == ["heartbeat", "events?first=true"]


# Settings


def test_settings_in_the_env_file_are_used(tmp_path):
    # Given an .env file that selects the physical Pico on another backend port
    env = tmp_path / ".env"
    env.write_text("PICO_MODE=physical\nBACKEND_PORT=18000\n# PICO_SERIAL_PORT=COM7\n", encoding="utf-8")

    # When the bridge reads its settings
    values = bridge.settings(env, environ={})

    # Then it uses them, and the defaults for the rest
    assert (values["PICO_MODE"], values["BACKEND_PORT"], values["PICO_SERIAL_PORT"]) == ("physical", "18000", "auto")


def test_environment_overrides_the_env_file(tmp_path):
    # Given an .env file and an environment that disagree on the port
    env = tmp_path / ".env"
    env.write_text("BACKEND_PORT=18000\n", encoding="utf-8")

    # When the bridge reads its settings, Then the environment wins, as it does for Docker Compose
    assert bridge.settings(env, environ={"BACKEND_PORT": "28000"})["BACKEND_PORT"] == "28000"


def test_bridge_defaults_match_compose():
    # Given compose.yaml's defaults, When compared with the bridge's,
    # Then the bridge and the backend agree on a fresh clone with no .env
    compose = (TOOLS.parent / "compose.yaml").read_text(encoding="utf-8")
    for name in ("PICO_DEVICE_ID", "PICO_TOKEN", "BACKEND_PORT", "FRONTEND_PORT", "PICO_MODE"):
        assert "${%s:-%s}" % (name, bridge.DEFAULTS[name]) in compose


def test_second_bridge_is_refused(tmp_path):
    # Given one bridge holding the lock
    first = bridge.single_instance(tmp_path / "usb_bridge.lock")
    try:
        # When a second one starts, Then it stops with a message
        with pytest.raises(SystemExit):
            bridge.single_instance(tmp_path / "usb_bridge.lock")
    finally:
        first.close()
