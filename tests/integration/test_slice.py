"""Run in the backend container of a freshly configured disposable Compose project."""
import os
import time
from datetime import datetime

import httpx
from sqlalchemy import create_engine, text

from src.config import database_url


def login(http, origin):
    response = http.post(origin + "/api/auth/login", headers={"Origin": origin}, json={
        "email": os.environ["DEMO_MANAGER_EMAIL"], "password": os.environ["DEMO_MANAGER_PASSWORD"]})
    assert response.status_code == 200


def test_source_database_api_and_frontend_proxy_agree():
    deadline = time.monotonic() + 30
    with httpx.Client(timeout=2, trust_env=False) as http:
        login(http, "http://frontend:5173")
        while time.monotonic() < deadline:
            response = http.get("http://frontend:5173/api/desks")
            if response.is_success and response.json()["monitoring"] == "online" and response.json()["items"]:
                break
            time.sleep(0.5)
        else:
            raise AssertionError("Live monitoring did not produce a persisted reading within 30 seconds")
        response.raise_for_status()
        views = response.json()["items"]
        vendor_url = os.environ["SIMULATOR_BASE_URL"] + os.environ["SIMULATOR_API_KEY"] + "/desks"
        discovery = http.get(vendor_url)
        assert discovery.status_code == 200
        assert {v["desk_id"] for v in views} == set(discovery.json())
        desk_id = min(discovery.json())
        view = next(v for v in views if v["desk_id"] == desk_id)
        snapshot = http.get(vendor_url + "/" + desk_id)
        assert snapshot.status_code == 200
        height = snapshot.json()["state"]["position_mm"]
        assert view["desk_id"] == desk_id and view["height_mm"] == height
        assert http.get("http://backend:8000/api/health/ready").json() == {"status": "ready"}
    engine = create_engine(database_url())
    with engine.connect() as conn:
        assert conn.scalar(text("select version_num from alembic_version")) == "004"
        assert conn.scalar(text("select height_mm from desks where desk_id=:desk"), {"desk": desk_id}) == height
        assert conn.scalar(text("select height_mm from desk_readings where desk_id=:desk and observed_at<=:ts "
                                "order by observed_at desc, id desc limit 1"),
                           {"desk": desk_id, "ts": datetime.fromisoformat(view["last_seen_at"])}) == height
    engine.dispose()


def test_history_and_error_contracts():
    with httpx.Client(base_url="http://backend:8000/api/", timeout=3) as http:
        login(http, "http://backend:8000")
        desk = http.get("desks").json()["items"][0]
        key = desk["desk_id"]
        assert http.get("desks/" + key).json()["desk_id"] == key
        path = f"desks/{key}/history"
        row, = http.get(path, params={"limit": 1}).json()["items"]
        assert row["observed_at"] and row["status"] in ("seated", "standing")
        for endpoint in (path, "errors"):
            for bad_limit in (0, 201):
                invalid = http.get(endpoint, params={"limit": bad_limit})
                assert invalid.status_code == 422 and invalid.json()["error"]["code"] == "invalid_fields"
        missing = http.get("desks/unknown/history")
        assert missing.status_code == 404 and missing.json()["error"]["code"] == "unknown_desk"
        errors = http.get("errors", params={"desk_id": key}).json()["items"]
        assert errors and all(e["desk_id"] == key for e in errors)
        assert len({(e["generation"], e["source_time_s"], e["error_code"]) for e in errors}) == len(errors)
