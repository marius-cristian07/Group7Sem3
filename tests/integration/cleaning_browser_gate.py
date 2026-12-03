"""Opt-in seven-desk simulator test with Chrome and the mock in the shared-board slot."""
import json
import os
from datetime import datetime
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

from playwright.sync_api import sync_playwright

from fleet_gate import ROOT, wait_for


def main():
    project = "cleaning-gate-" + uuid4().hex
    env = dict(os.environ, PICO_MODE="mock", FRONTEND_PORT="127.0.0.1:0", BACKEND_PORT="127.0.0.1:0",
               DEMO_MANAGER_EMAIL="manager@cleaning.test", DEMO_MANAGER_PASSWORD=secrets.token_urlsafe(24))

    def compose(*args, **kwargs):
        return subprocess.check_output(["docker", "compose", "-p", project, *args],
                                       cwd=ROOT, env=env, text=True, **kwargs).strip()

    def url(service, internal):
        return "http://" + compose("port", service, internal)

    try:
        compose("up", "-d", "--build", "--wait")
        compose("exec", "-T", "backend", "python", "seed_demo.py")
        base = url("frontend", "5173")
        with tempfile.TemporaryDirectory(dir=ROOT / ".local") as tmp, sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.goto(base)
            page.get_by_label("Email", exact=True).fill(env["DEMO_MANAGER_EMAIL"])
            page.get_by_label("Password", exact=True).fill(env["DEMO_MANAGER_PASSWORD"])
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.get_by_role("region", name="Office desk positions").wait_for()

            def get(path):
                response = page.request.get(base + "/api/" + path)
                assert response.ok, response.status
                return response.json()

            desks = get("desks")["items"]
            assert len(desks) == 7
            # The explicitly selected software board serves all seven desks.
            binding = dict(device_id="emulatedboard", desk_id=desks[0]["desk_id"], kind="mock",
                           token=secrets.token_urlsafe(32))
            compose("exec", "-T", "backend", "python", "-m", "src.device_admin", "provision",
                    input=json.dumps(binding))
            profile = Path(tmp) / "mock.json"
            profile.write_text(json.dumps(binding | {"backend_url": base}))
            with (Path(tmp) / "mock.log").open("w") as log:
                mock = subprocess.Popen([sys.executable, str(ROOT / "tools/mock-pico/main.py"), str(profile)],
                                        stdin=subprocess.PIPE, stdout=log, text=True)
                try:
                    wait_for(lambda: json.loads(compose("exec", "-T", "backend", "python", "-m",
                        "src.device_admin", "status", binding["device_id"]))["online"], "mock heartbeat")
                    page.get_by_text("Simulated Pico online", exact=True).wait_for()
                    # A manager can use the group UI for one different desk.
                    chosen = desks[-1]
                    page.get_by_label("Select " + chosen["name"] + " for group movement").check()
                    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/group-moves")) as created:
                        page.get_by_role("button", name="Request group movement").click()
                    detail = get("cleaning-runs/" + created.value.json()["run_id"])
                    member, = detail["desks"]
                    assert member["desk_id"] == chosen["desk_id"] != binding["desk_id"]
                    path = "commands/" + member["raise"]["command_id"]
                    wait_for(lambda: get(path)["state"] == "countdown", "both receipts for selected desk")
                    mock.stdin.write("short\n")
                    mock.stdin.flush()
                    wait_for(lambda: get(path)["reason"] == "device_cancel", "mock button cancellation")
                    assert "method=PUT desk=" not in compose("logs", "simulator")
                    print("Selected single desk, shared mock button cancelled, zero PUTs", flush=True)
                    panel = page.get_by_role("article", name="Cleaning schedules")
                    panel.get_by_label("Enabled").uncheck()
                    panel.get_by_label("Start (Copenhagen)").fill("01:00")
                    panel.get_by_label("End (Copenhagen)").fill("01:02")
                    panel.get_by_role("button", name="Save schedule").click()
                    with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/cleaning-runs")) as started:
                        panel.get_by_role("button", name="Run now").click()
                    assert started.value.status == 202
                    run = started.value.json()["run_id"]
                    seen = []
                    for leg in ("raise", "return"):
                        end = time.monotonic() + 180
                        while True:
                            detail = get("cleaning-runs/" + run)
                            rows = [member[leg] for member in detail["desks"]]
                            states = [row["state"] for row in rows]
                            assert all(s in ("pending", "warning", "countdown", "dispatch_reserved", "moving",
                                             "completed") for s in states), rows
                            if states == ["completed"] * 7:
                                break
                            assert time.monotonic() < end, states
                            page.wait_for_timeout(500)
                        commands = [get("commands/" + r["command_id"]) for r in rows]
                        events = {(c["dashboard_event_id"], c["pico_event_id"]) for c in commands}
                        assert len(events) == 1
                        seen.append(events.pop())
                        delays = []
                        for c in commands:
                            latest = max(datetime.fromisoformat(c[k]) for k in ("dashboard_receipt_at", "pico_receipt_at"))
                            delays.append((datetime.fromisoformat(c["reserved_at"]) - latest).total_seconds())
                            assert c["accepted_mm"] == c["target_mm"] and c["settled_at"]
                        assert min(delays) >= 10
                        print(leg, "7 observed completions; earliest reservation after later receipt",
                              round(min(delays), 3), "s", flush=True)
                        if leg == "raise":
                            compose("restart", "backend")
                            wait_for(lambda: page.request.get(base + "/api/health/ready").ok,
                                     "backend ready after raise", timeout=25)
                            # The frontend proxy keeps its ephemeral host port when the backend restarts.
                            wait_for(lambda: json.loads(compose("exec", "-T", "backend", "python", "-m",
                                "src.device_admin", "status", binding["device_id"]))["online"],
                                     "fresh emulated board heartbeat after restart", timeout=25)
                            assert get("cleaning-runs/" + run)["operations"]["raise"] == detail["operations"]["raise"]
                            print("Restarted the backend between legs and recovered the original raise operation", flush=True)
                    assert len(set(seen[0] + seen[1])) == 4
                    assert compose("logs", "simulator").count("method=PUT desk=") == 14
                    print("Two operation-specific warning pairs, 14 simulator PUTs", flush=True)
                finally:
                    mock.stdin.close()
                    mock.terminate()
                    mock.wait(timeout=10)
            browser.close()
    finally:
        compose("down", "--volumes")


if __name__ == "__main__":
    main()
