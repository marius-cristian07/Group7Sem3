"""Opt-in operator walkthrough for the local teacher simulator, using its current warning device."""
import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path
import time
from uuid import uuid4

from playwright.sync_api import sync_playwright


def exercise(page, base, credentials, mode):
    def get(path):
        response = page.request.get(base + "/api/" + path)
        assert response.ok, (path, response.status)
        return response.json()

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def submit(name, endpoint):
        with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith(endpoint)) as reply:
            button(name).click()
        assert reply.value.ok, (endpoint, reply.value.status, reply.value.text())
        return reply.value.json()

    def login(role):
        page.get_by_label("Email", exact=True).fill(credentials[f"DEMO_{role}_EMAIL"])
        page.get_by_label("Password", exact=True).fill(credentials[f"DEMO_{role}_PASSWORD"])
        session = submit("Sign in", "/auth/login")
        page.reload()
        page.get_by_text(("Physical USB" if mode == "physical" else "Simulated") + " Pico online", exact=True).wait_for()
        return session

    def settled(command_id):
        end = time.monotonic() + 85
        while time.monotonic() < end:
            cmd = get("commands/" + command_id)
            if cmd["state"] == "completed":
                date = datetime.fromisoformat
                later = max(date(cmd[field]) for field in ("pico_receipt_at", "dashboard_receipt_at"))
                assert (date(cmd["cancel_until"]) - later).total_seconds() == 10
                assert date(cmd["reserved_at"]) >= date(cmd["cancel_until"])
                assert cmd["target_mm"] == cmd["accepted_mm"] == cmd["observed_mm"]
                print("Settled", command_id, cmd["observed_mm"], "mm; Pico event", cmd["pico_event_id"], flush=True)
                return cmd
            assert cmd["state"] in ("warning", "countdown", "dispatch_reserved", "moving"), cmd["reason"]
            page.wait_for_timeout(300)
        raise AssertionError(f"Command {command_id} did not settle")

    page.goto(base)
    session = login("EMPLOYEE_A")
    desks = get("desks")["items"]
    assert len(desks) == 7 and all(d["actionable"] for d in desks)
    heights = Counter(d["height_mm"] for d in desks)
    assert len(heights) <= 2 and min(heights) < 1100, "Use a reversible, seated simulator fixture"
    assert not page.get_by_label("Select all desks").count()
    denied = page.request.post(base + "/api/group-moves", headers={"Origin":base,"X-CSRF-Token":session["csrf_token"]},
        data={"scope":{"all":True},"target_mm":1150,"client_request_id":str(uuid4())})
    assert denied.status == 403
    own = next((d for d in desks if d["claimed_by_me"]), None)
    desk = own or next(d for d in desks if d["available_to_claim"])
    page.locator(f'button[data-desk-id="{desk["desk_id"]}"]').click()
    if not own:
        button("Claim desk").click()
        button("Release desk").wait_for()
    height = desk["height_mm"]
    for target in (height + 12 if height < 1300 else height - 12, height):
        page.get_by_label("Target height (mm)", exact=True).fill(str(target))
        cmd = submit("Request movement", "/move")
        settled(cmd["command_id"])
    if not own:
        button("Release desk").click()
        button("Claim desk").wait_for()
    button("Sign out").click()

    login("MANAGER")
    select_all = page.get_by_label("Select all desks")
    select_all.check()
    assert page.locator(".desk-check:checked").count() == 7
    select_all.uncheck()
    assert button("Request group movement").is_disabled()
    common, count = heights.most_common(1)[0]
    assert count >= 2, "Two desks at the same height are required for a reversible group move"
    pair = [d for d in desks if d["height_mm"] == common][:2]
    for d in pair:
        page.get_by_label("Select " + d["name"] + " for group movement", exact=True).check()
    for target in (common + 12 if common < 1300 else common - 12, common):
        page.get_by_label("Group target (mm)").fill(str(target))
        run = submit("Request group movement", "/group-moves")
        result = get("cleaning-runs/" + run["run_id"])
        assert {d["desk_id"] for d in result["desks"]} == {d["desk_id"] for d in pair}
        events = {settled(d["raise"]["command_id"])["pico_event_id"] for d in result["desks"]}
        assert len(events) == 1

    # A reversible whole-office cleaning run needs a common return height for
    # all desks that will move. Already-raised desks get no_op and stay there.
    low, high = min(heights), max(heights)
    if low == high:
        high = 1150
    panel = page.get_by_role("article", name="Cleaning schedules")
    panel.get_by_label("Enabled").uncheck()
    for label, value in (("Start (Copenhagen)", "01:00"), ("End (Copenhagen)", "01:01"),
                         ("Raise height (mm)", str(high)), ("Return height (mm)", str(low))):
        panel.get_by_label(label).fill(value)
    submit("Save schedule", "/schedules")
    run = submit("Run now", "/cleaning-runs")["run_id"]
    raised_desks = {desk["desk_id"] for desk in desks if desk["height_mm"] == low}
    events = []
    for leg in ("raise", "return"):
        end = time.monotonic() + 110
        while time.monotonic() < end:
            result = get("cleaning-runs/" + run)
            eligible = [d[leg] for d in result["desks"] if d["desk_id"] in raised_desks]
            if eligible and all(d.get("command_id") for d in eligible):
                break
            page.wait_for_timeout(300)
        else:
            raise AssertionError(f"Missing {leg} commands for run {run}")
        receipts = {settled(d["command_id"])["pico_event_id"] for d in eligible}
        assert len(receipts) == 1
        events.append(receipts.pop())
        print("Cleaning", run, leg, "operation", result["operations"][leg], "event", events[-1], flush=True)
    assert events[0] != events[1]
    assert {d["desk_id"]:d["height_mm"] for d in get("desks")["items"]} == {d["desk_id"]:d["height_mm"] for d in desks}
    button("Sign out").click()
    button("Sign in").wait_for()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=["physical", "mock"])
    parser.add_argument("--port", type=int, default=5173)
    args = parser.parse_args()
    folder = Path(__file__).resolve().parents[2]
    config = dict(line.split("=", 1) for line in (folder / ".env").read_text().splitlines() if "=" in line)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=args.mode == "mock")
        exercise(browser.new_page(), f"http://localhost:{args.port}", config, args.mode)
        browser.close()
