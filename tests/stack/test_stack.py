"""Smoke test against a running stack in mock mode. Not part of the default test run.

    docker compose --profile mock up -d --build --wait
    docker compose --profile test run --rm --no-deps tests python -m pytest -m stack /tests/stack

It signs in as the demo manager and employee, and moves one desk on the real simulator through the warning
(confirmed by this test as the dashboard and by the mock-pico container as the Pico) and the 10 s countdown.
The desk is left at its new height; the claim is released.
"""
import os
import time
from uuid import uuid4

import httpx
import pytest

pytestmark = pytest.mark.stack
STACK = os.environ.get("STACK_URL", "http://backend:8000")


# The fixed demo accounts the first migration creates (README).
DEMO = {"MANAGER": ("manager@smartoffice.test", "demo-manager-password"),
        "EMPLOYEE_A": ("alex@smartoffice.test", "demo-alex-password")}


class Person:
    """One signed-in dashboard, talking to the stack the way the React app does."""

    def __init__(self, account):
        self.http = httpx.Client(base_url=STACK, headers={"Origin": STACK}, timeout=5)
        email, password = DEMO[account]
        response = self.http.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200, response.text
        self.role = response.json()["role"]
        self.http.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        self.console = str(uuid4())

    def desks(self):
        return self.http.get("/api/desks").json()

    def keep_dashboard_open(self):
        """One second of the dashboard: heartbeat, then confirm every warning it shows."""
        self.http.post("/api/events/heartbeat", json={"console_id": self.console, "visible": True})
        for event in self.http.get("/api/events").json()["items"]:
            self.http.post(f"/api/events/{event['event_id']}/delivered",
                           json={"console_id": self.console, "command_id": event["command_id"],
                                 "operation_id": event["operation_id"]})


def wait_for(check, seconds, step=1.0, between=lambda: None):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        between()
        result = check()
        if result:
            return result
        time.sleep(step)
    return check()


def test_demo_people_see_seven_desks_and_the_mock_pico():
    # Given the stack has started, When the demo manager and employee sign in
    manager, employee = Person("MANAGER"), Person("EMPLOYEE_A")
    assert (manager.role, employee.role) == ("manager", "employee")

    # Then both see 7 desks being monitored, and the simulated Pico online
    floor = wait_for(lambda: (lambda f: f["monitoring"] == "online" and f["items"]
                              and f["items"][0]["warning_device_online"] and f)(employee.desks()), 20)
    assert floor, employee.desks()
    assert len(floor["items"]) == 7 and len(manager.desks()["items"]) == 7
    assert floor["items"][0]["warning_device"] == "mock"


def test_employee_moves_a_claimed_desk_on_the_simulator():
    # Given the employee holds a seated desk with its dashboard open
    alex = Person("EMPLOYEE_A")
    desks = alex.desks()["items"]
    desk = next((d for d in desks if d["claimed_by_me"]), None) or next(d for d in desks if d["available_to_claim"])
    claimed_here = not desk["claimed_by_me"]
    if claimed_here:
        assert alex.http.post(f"/api/desks/{desk['desk_id']}/claim").status_code == 200
    try:
        target = desk["height_mm"] + 40 if desk["height_mm"] + 40 <= desk["max_mm"] else desk["height_mm"] - 40

        # When they request a move
        response = alex.http.post(f"/api/desks/{desk['desk_id']}/move",
                                  json={"target_mm": target, "client_request_id": str(uuid4())})
        assert response.status_code == 202, response.text
        command = response.json()["command_id"]

        # Then it is warned, counted down, sent to the simulator and seen at the new height
        def finished():
            state = alex.http.get(f"/api/commands/{command}").json()["state"]
            return state if state not in ("warning", "countdown", "dispatch_reserved", "moving") else None
        assert wait_for(finished, 90, between=alex.keep_dashboard_open) == "completed"
        assert alex.http.get(f"/api/desks/{desk['desk_id']}").json()["height_mm"] == target
    finally:
        if claimed_here:
            alex.http.delete(f"/api/desks/{desk['desk_id']}/claim")
