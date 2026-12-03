"""One real minute through HTTP, the running polling worker and the shipped mock Pico."""
import json
from contextlib import ExitStack
from pathlib import Path
import secrets
import subprocess
import sys
import time
from uuid import uuid4

from sqlalchemy import create_engine, text

from src.config import database_url
from test_identity import PREFS, client, sign_in


def wait(check, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.25)
    raise AssertionError("Timed out waiting for " + check.__name__)


def test_one_minute_with_disconnected_mock(tmp_path):
    mock = Path(__file__).with_name("mock_pico.py")
    assert mock.is_file(), "Copy tools/mock-pico/main.py beside this test as mock_pico.py"
    engine = create_engine(database_url())
    with ExitStack() as stack:
        stack.callback(engine.dispose)
        browser, other = client(stack), client(stack)
        sign_in(browser, "EMPLOYEE_A")
        sign_in(other, "EMPLOYEE_B")
        normal = browser.get(PREFS).json()
        desk = next(d for d in browser.get("desks").json()["items"]
                    if d["available_to_claim"] and d["height_mm"] < (normal["sit_mm"] + normal["stand_mm"]) / 2)
        key = desk["desk_id"]
        ownership = "desks/" + key + "/claim"
        binding = dict(device_id=uuid4().hex, desk_id=key, kind="mock", token=secrets.token_urlsafe(32))
        subprocess.run([sys.executable, "-m", "src.device_admin", "provision"], input=json.dumps(binding),
                       text=True, check=True)
        def remove_binding():
            with engine.begin() as conn:
                conn.execute(text("DELETE FROM pico_devices WHERE device_id=:id"), {"id":binding["device_id"]})
        stack.callback(remove_binding)
        config = tmp_path / "device.json"
        config.write_text(json.dumps(binding | {"backend_url":"http://backend:8000"}))
        output = tmp_path / "outputs.log"
        def connect():
            log = stack.enter_context(output.open("a"))
            process = subprocess.Popen([sys.executable, "-u", str(mock), str(config)],
                                       stdin=subprocess.PIPE, stdout=log, text=True)
            stack.callback(disconnect, process)
            return process
        def disconnect(process):
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
            process.stdin.close()
        def online():
            with engine.connect() as conn:
                return conn.scalar(text("""SELECT last_seen_at > now() - interval '6 seconds'
                    FROM pico_devices WHERE device_id=:id"""), {"id":binding["device_id"]})
        device = connect()
        wait(online, 10)
        disconnect(device)
        assert browser.put(PREFS, json=normal | {"sit_limit_min":1}).is_success
        stack.callback(lambda: browser.put(PREFS, json=normal).raise_for_status())
        claim = browser.post(ownership)
        claim.raise_for_status()
        stack.callback(lambda: browser.delete(ownership).raise_for_status())
        claim_id = claim.json()["claim_id"]
        def first_event():
            with engine.connect() as conn:
                return conn.execute(text("""SELECT e.event_id, e.delivered_at, r.seq, e.created_at AS sent_at, s.started_at
                    FROM events e JOIN reminders r USING(reminder_id) JOIN sitting_episodes s USING(episode_id)
                    WHERE r.claim_id=:id"""), {"id":claim_id}).one_or_none()
        initial = wait(first_event, 75)
        assert not online() and initial.seq == 1 and initial.delivered_at is None
        assert 60 <= (initial.sent_at - initial.started_at).total_seconds() < 65
        desk_url = "desks/" + key
        assert browser.get(desk_url).json()["sitting"]["reminder"] == "pending"
        assert other.get(desk_url).json()["sitting"] is None
        # The other employee was the most recent login. Sharing the Pico must
        # not let them acknowledge the first employee's sitting reminder.
        device = connect()
        wait(online, 10)
        endpoint = "pico/" + binding["device_id"]
        headers = {"Authorization": "Bearer " + binding["token"]}
        assert browser.get(endpoint + "/events", headers=headers).json()["items"] == []
        assert browser.post(endpoint + "/response", headers=headers,
                            json={"event_id":str(initial.event_id),"action":"acknowledge"}).status_code == 409
        sign_in(browser, "EMPLOYEE_A")
        wait(lambda: first_event().delivered_at, 10)
        assert str(initial.event_id) + " yellow" in output.read_text()
        assert browser.get(desk_url).json()["sitting"]["reminder"] == "delivered"
        device.stdin.write("short\n")
        device.stdin.flush()
        wait(lambda: browser.get(desk_url).json()["sitting"]["reminder"] == "acknowledge", 10)
        assert first_event().event_id == initial.event_id
        print("Mock yellow and short press confirmed for", initial.event_id,
              "after", (initial.sent_at - initial.started_at).total_seconds(), "seconds")
