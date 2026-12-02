"""Run in the backend container of a freshly configured disposable Compose project."""
import os
import time
from datetime import datetime

import httpx
from sqlalchemy import create_engine, text

from src.config import database_url


def test_source_database_api_and_frontend_proxy_agree():
    deadline = time.monotonic() + 30
    with httpx.Client(timeout=2, trust_env=False) as http:
        while time.monotonic() < deadline:
            response = http.get("http://frontend:5173/api/desks")
            if response.is_success and response.json()["monitoring"] == "online" and response.json()["items"]:
                break
            time.sleep(0.5)
        else:
            raise AssertionError("Live monitoring did not produce a persisted reading within 30 seconds")
        response.raise_for_status()
        view, = response.json()["items"]
        vendor_url = os.environ["SIMULATOR_BASE_URL"] + os.environ["SIMULATOR_API_KEY"] + "/desks"
        discovery = http.get(vendor_url)
        assert discovery.status_code == 200
        desk_id = min(discovery.json())
        snapshot = http.get(vendor_url + "/" + desk_id)
        assert snapshot.status_code == 200
        height = snapshot.json()["state"]["position_mm"]
        assert view["desk_id"] == desk_id and view["height_mm"] == height
        assert http.get("http://backend:8000/api/health/ready").json() == {"status": "ready"}
    engine = create_engine(database_url())
    with engine.connect() as conn:
        assert conn.scalar(text("select version_num from alembic_version")) == "001"
        assert conn.scalar(text("select height_mm from desks where desk_id=:desk"), {"desk": desk_id}) == height
        assert conn.scalar(text("select height_mm from desk_readings where desk_id=:desk and observed_at=:ts"),
                           {"desk": desk_id, "ts": datetime.fromisoformat(view["last_seen_at"])}) == height
    engine.dispose()
