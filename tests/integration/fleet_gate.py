"""Opt-in real-simulator/Chrome acceptance gate. Run from a configured Git root."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
import uuid

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "simulator/vendor/data/desks_state.json"


def request(port, path, payload=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET" if payload is None else "PUT", path,
                           None if payload is None else json.dumps(payload),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        assert response.status == 200, f"HTTP {response.status}"
        return json.load(response)
    finally:
        connection.close()


def wait_for(check, description, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.025)
    raise AssertionError("Timed out waiting for " + description)


def run(scratch):
    data = scratch / "data"
    data.mkdir()
    key = secrets.token_hex(32)
    keys = scratch / "keys.json"
    keys.write_text(json.dumps([key]))
    override = scratch / "gate.json"
    override.write_text(json.dumps({"services": {"simulator": {
        "ports": ["127.0.0.1::8000"], "volumes": [
            {"type": "bind", "source": str(data), "target": "/opt/wifi2ble/data"},
            {"type": "bind", "source": str(keys), "target": "/opt/wifi2ble/config/api_keys.json", "read_only": True}
        ]}}}))
    project = "fleet-gate-" + uuid.uuid4().hex
    env = dict(os.environ, BACKEND_PORT="127.0.0.1:0", FRONTEND_PORT="127.0.0.1:0",
               SIMULATOR_API_KEY=key, SIMULATOR_EPOCH="initial")
    prefix = ["docker", "compose", "-p", project, "-f", "compose.yaml", "-f", str(override)]

    def compose(*args):
        return subprocess.check_output(prefix + list(args), env=env, cwd=ROOT, text=True).strip()

    def port(service, internal):
        return int(compose("port", service, internal).rsplit(":", 1)[1])

    original = FIXTURE.read_bytes()
    fixture_hash = hashlib.sha256(original).hexdigest()
    state_file = data / "desks_state.json"
    try:
        compose("up", "-d", "--build", "--wait", "--wait-timeout", "120", "backend", "frontend")
        api = port("backend", "8000")
        assert request(api, "/api/desks")["items"] == []
        assert request(api, "/api/health/ready")["status"] == "ready"
        compose("up", "-d", "--wait", "simulator")
        vendor = port("simulator", "8000")
        frontend = port("frontend", "5173")
        base = "/api/v2/" + key + "/desks"
        ids = sorted(request(vendor, base))
        assert len(ids) == 2

        def desks():
            return {r["desk_id"]: r for r in request(api, "/api/desks")["items"]}

        wait_for(lambda: len(desks()) == 2 and all(r["status"] == "seated" for r in desks().values()), "two seated desks")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(f"http://127.0.0.1:{frontend}")

            def tile(key):
                return page.locator(f'button[data-desk-id="{key}"]')

            tile(ids[0]).wait_for()
            positions = {key: (row["x"], row["y"]) for key, row in desks().items()}
            assert positions == {ids[0]: (0, 0), ids[1]: (1, 0)}
            targets = dict.fromkeys(ids, 680)
            latencies = []
            for n in range(10):
                key = ids[n % 2]
                target = targets[key] + 32
                path = base + "/" + key + "/state"
                assert request(vendor, path, {"position_mm": target})["position_mm"] == target
                wait_for(lambda: request(vendor, path)["position_mm"] == target, "first changed vendor observation")
                start = time.monotonic()
                page.wait_for_function("""([key, target]) => {
                    const el = document.querySelector('[data-desk-id="' + key + '"] .tile-height')
                    return el && el.getBoundingClientRect().width > 0 && el.innerText.trim() === target + ' mm'
                }""", arg=[key, target], polling=16, timeout=10000)
                latencies.append(round(time.monotonic() - start, 3))
                targets[key] = target
            print("Ten source-to-render latencies (s):", latencies, flush=True)
            assert max(latencies) <= 3
            # Capture a saved height before the outage. Positive discovery must never mark an
            # entire floor offline when the simulator itself is unreachable.
            compose("stop", "simulator")
            clean = state_file.read_bytes()
            wait_for(lambda: all(r["status"] == "stale" for r in desks().values()), "source outage")
            last = desks()
            page.reload()
            for key in ids:
                tile(key).get_by_text("stale", exact=True).wait_for()
                assert tile(key).locator(".tile-height").inner_text() == f"{targets[key]} mm"
                assert tile(key).locator("time").get_attribute("datetime") == last[key]["last_seen_at"]
            assert request(api, "/api/health/live")["status"] == "live"
            assert request(api, "/api/health/ready")["status"] == "ready"
            print("Outage: browser reloaded both stale heights and exact observation times", flush=True)

            seeded = json.loads(original)
            seeded.update(simulation_speed=1, poweroff_chance=0, collision_chance=0)
            seeded_bytes = json.dumps(seeded).encode()
            collision = "ce:38:a6:30:af:1d"
            state_file.write_bytes(seeded_bytes)
            compose("start", "simulator")
            wait_for(lambda: len(desks()) == 7 and desks()[collision]["status"] == "error", "seven seeded desks")
            coords = {key: (r["x"], r["y"]) for key, r in desks().items()}
            assert list(coords.values()) == [(i % 4, i // 4) for i in range(7)]
            assert all(coords[key] == positions[key] for key in ids)
            tile(collision).click()
            page.locator("article li").first.wait_for()
            assert "Anti-collision" in page.locator("article dl").inner_text()
            error_path = "/api/errors?desk_id=" + collision
            errors = request(api, error_path)["items"]
            saved = seeded[collision]["desk_data"]["lastErrors"]
            assert {(e["source_time_s"],e["error_code"]) for e in errors} == {(e["time_s"],e["errorCode"]) for e in saved}
            assert len(errors) == len({(e["generation"],e["source_time_s"],e["error_code"]) for e in errors})
            # Wait for two independent valid observations carrying the identical error buffer.
            previous = desks()[collision]["last_seen_at"]
            for _ in range(2):
                previous = wait_for(lambda: (t if (t := desks()[collision]["last_seen_at"]) != previous else None),
                                    "next observed seed snapshot")
            assert request(api, error_path)["items"] == errors
            compose("stop", "simulator")
            state_file.write_bytes(clean)
            compose("start", "simulator")
            tile(collision).get_by_text("offline", exact=True).wait_for()
            offline = desks()[collision]
            assert (offline["x"], offline["y"]) == coords[collision] and offline["height_mm"] == 1234
            assert not offline["actionable"]
            wait_for(lambda: desks()[ids[0]]["status"] == "seated", "healthy remaining desk")
            history_path = "/api/desks/" + collision + "/history"
            history = request(api, history_path)["items"]
            assert history[0]["status"] == "offline" and history[0]["height_mm"] is None
            assert request(api, history_path + "?limit=1")["items"] == history[:1]
            print("Disappearance: 2 online, 5 retained offline; collision desk retained height and placement", flush=True)

            compose("stop", "simulator")
            state_file.write_bytes(seeded_bytes)
            compose("start", "simulator")
            wait_for(lambda: desks()[collision]["status"] == "error", "returning seeded desk")
            assert coords == {key: (r["x"], r["y"]) for key, r in desks().items()}
            assert request(api, error_path)["items"] == errors
            # Supply a later healthy snapshot for the same desk; retain its actual error buffer.
            compose("stop", "simulator")
            seeded[collision]["desk_data"]["state"].update(status="Normal", isAntiCollision=False)
            state_file.write_text(json.dumps(seeded))
            compose("start", "simulator")
            tile(collision).get_by_text("standing", exact=True).wait_for()
            assert not desks()[collision]["active_fault"] and request(api, error_path)["items"] == errors
            print(f"Collision recovery: standing, {len(errors)} dated errors, unchanged after replay", flush=True)
            browser.close()

        compose("down")
        compose("up", "-d", "--wait")
        api = port("backend", "8000")
        wait_for(lambda: request(api, "/api/desks")["monitoring"] == "online", "restart")
        assert any(r["id"] == history[0]["id"] for r in request(api, history_path)["items"])
        assert request(api, error_path)["items"] == errors
        assert compose("exec", "-T", "backend", "alembic", "current") == "002 (head)"
        print("Restart: revision 002, original offline history row and first-observed errors preserved", flush=True)
    finally:
        compose("down", "--volumes")
        assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == fixture_hash


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="fleet-gate-", dir=ROOT / ".local") as directory:
        run(Path(directory))
