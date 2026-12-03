"""Opt-in live Pico/Chrome gate. Operate only a desk in the local teacher simulator."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import time

from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("success","cancel","unplug"))
    parser.add_argument("--target", type=int)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    env = dict(line.split("=", 1) for line in (root/".env").read_text().splitlines()
               if "=" in line and not line.startswith("#"))
    binding = json.loads((root/".local/physical.json").read_text())
    desk = binding["desk_id"]
    base = "http://localhost:5173"

    def puts():
        logs = subprocess.check_output(["docker","compose","logs","--no-color","simulator"],text=True,cwd=root)
        return logs.count(f"method=PUT desk={desk} ")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=False)
        page = browser.new_page()
        page.goto(base)
        page.get_by_label("Email", exact=True).fill(env["DEMO_MANAGER_EMAIL"])
        page.get_by_label("Password", exact=True).fill(env["DEMO_MANAGER_PASSWORD"])
        page.get_by_role("button", name="Sign in", exact=True).click()
        page.locator(f'button[data-desk-id="{desk}"]').click()
        page.bring_to_front()
        assert page.evaluate("document.visibilityState") == "visible"
        def read(path):
            result = page.request.get(base + "/api/" + path)
            assert result.ok, result.status
            return result.json()
        initial = read("desks/" + desk)["height_mm"]
        target = args.target if args.target is not None else (initial + 32 if initial <= 1288 else initial - 32)
        assert target != initial
        before = puts()
        page.locator(f'button[data-desk-id="{desk}"] + input.desk-check').check()
        page.get_by_label("Group target (mm)").fill(str(target))
        with page.expect_response(lambda r:r.url.endswith("/group-moves") and r.request.method == "POST") as response:
            page.get_by_role("button", name="Request group movement", exact=True).click()
        assert response.value.status == 202, response.value.status
        run = read("cleaning-runs/" + response.value.json()["run_id"])
        member, = run["desks"]
        assert member["desk_id"] == desk
        cid = member["raise"]["command_id"]
        print("Command", cid, "desk", desk, "from", initial, "to", target, flush=True)
        end = time.monotonic() + 55
        last = None
        while time.monotonic() < end:
            cmd = read("commands/" + cid)
            state = cmd["state"]
            if last != state:
                print(state, cmd["reason"], "at", cmd["updated_at"], flush=True)
                last = state
            if state not in ("warning", "countdown", "dispatch_reserved", "moving"):
                break
            page.wait_for_timeout(200)
        after = puts()
        print(json.dumps({k:cmd[k] for k in ("state","reason","pico_event_id","pico_receipt_at","dashboard_receipt_at",
            "cancel_until","reserved_at","accepted_mm","settled_at","observed_mm","observed_status")}), flush=True)
        print("Simulator PUT delta:", after-before, flush=True)
        if args.case == "success":
            assert state == "completed" and after-before == 1
            date = datetime.fromisoformat
            later = max(date(cmd["pico_receipt_at"]), date(cmd["dashboard_receipt_at"]))
            assert (date(cmd["cancel_until"])-later).total_seconds() == 10
            assert date(cmd["reserved_at"]) >= date(cmd["cancel_until"])
            assert cmd["observed_mm"] == cmd["accepted_mm"] == target
        elif args.case == "cancel":
            assert state == "cancelled" and cmd["reason"] == "device_cancel" and after == before
        else:
            assert state == "blocked" and cmd["reason"] in ("device_offline","device_disconnected") and after == before
        browser.close()


if __name__ == "__main__":
    main()
