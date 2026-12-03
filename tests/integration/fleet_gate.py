"""Opt-in real-simulator/Chrome acceptance gate. Run from a configured Git root."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import uuid

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "simulator/vendor/data/desks_state.json"


def request(port, path, payload=None, *, cookie=None, method=None, login=False):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}
        if cookie:
            headers["Cookie"] = cookie
        connection.request(method or ("GET" if payload is None else "PUT"), path,
                           None if payload is None else json.dumps(payload),
                           headers)
        response = connection.getresponse()
        assert response.status == 200, f"HTTP {response.status}"
        if login:
            return response.getheader("Set-Cookie").split(";", 1)[0]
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


def movement_gate(page, browser, scratch, prefix, env, api, frontend, desk):
    """The real mock receives red while a hidden manager console withholds its receipt."""
    origin = f"http://127.0.0.1:{frontend}"
    cfg = dict(device_id="browsermock", kind="mock", desk_id=desk, token=secrets.token_urlsafe(32))
    subprocess.run(prefix + ["exec","-T","backend","python","-m","src.device_admin","provision"],
                   cwd=ROOT,env=env,input=json.dumps(cfg),text=True,check=True)
    file = scratch/"browser-mock.json"
    file.write_text(json.dumps(cfg | {"backend_url":f"http://127.0.0.1:{api}"}))
    def put_count():
        logs = subprocess.check_output(prefix + ["logs","simulator"],cwd=ROOT,env=env,text=True)
        return logs.count(f"method=PUT desk={desk} ")
    employee = browser.new_context()
    with (scratch/"mock.log").open("w") as log:
        proc = subprocess.Popen([sys.executable,str(ROOT/"tools/mock-pico/main.py"),str(file)],
                                stdout=log,stdin=subprocess.DEVNULL)
        try:
            def online():
                out = subprocess.check_output(prefix + ["exec","-T","backend","python","-m","src.device_admin",
                                                        "status","browsermock"],cwd=ROOT,env=env,text=True)
                return json.loads(out)["online"]
            wait_for(online, "mock heartbeat")
            http = employee.request
            auth = http.post(origin+"/api/auth/login",headers={"Origin":origin},data={
                "email":env["DEMO_EMPLOYEE_A_EMAIL"],"password":env["DEMO_EMPLOYEE_A_PASSWORD"]}).json()
            headers = {"Origin":origin,"X-CSRF-Token":auth["csrf_token"]}
            path = origin+"/api/desks/"+desk
            before = put_count()
            def move(expected):
                reply = http.post(path+"/move",headers=headers,data={"target_mm":744,"client_request_id":str(uuid.uuid4())})
                assert reply.status == expected
                return reply.json()
            move(403)
            assert http.post(path+"/claim",headers=headers).ok
            invalid = http.post(path+"/move",headers=headers,data={"target_mm":744.5,"client_request_id":str(uuid.uuid4())})
            assert invalid.status == 422
            page.evaluate("""() => { Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});
                                      document.dispatchEvent(new Event('visibilitychange')) }""")
            def result(c, state, timeout):
                end = time.monotonic() + timeout
                last = None
                while time.monotonic() < end:
                    reply = http.get(origin + "/api/commands/" + c["command_id"])
                    assert reply.ok, reply.status
                    row = reply.json()
                    if row["state"] != last:
                        print("Movement gate", row["state"], row["reason"], flush=True)
                        last = row["state"]
                    if last == state:
                        return row
                    assert last in ("warning", "countdown", "dispatch_reserved", "moving"), row["reason"]
                    page.wait_for_timeout(250)
                raise AssertionError(f"Expected {state}, last state {last}")
            blocked = result(move(202),"blocked",35)
            assert blocked["reason"]=="receipt_timeout" and blocked["pico_receipt_at"]
            assert blocked["dashboard_receipt_at"] is None and put_count()==before
            page.evaluate("""() => { delete document.visibilityState; document.dispatchEvent(new Event('visibilitychange')) }""")
            c = move(202)
            page.get_by_role("alert").filter(has_text="Movement warning").wait_for()
            done = result(c,"completed",85)
            assert done["source"]=="personal" and done["accepted_mm"]==done["observed_mm"]==744
            assert put_count()==before+1
            assert http.delete(path+"/claim",headers=headers).ok
            print("Hidden manager: mock receipt only, blocked with zero PUTs. Visible manager: personal move settled with one PUT.",flush=True)
        finally:
            proc.terminate()
            proc.wait(timeout=5)
            employee.close()


def run(scratch):
    data = scratch / "data"
    data.mkdir()
    key = secrets.token_hex(32)
    keys = scratch / "keys.json"
    keys.write_text(json.dumps([key]))
    override = scratch / "gate.json"
    override.write_text(json.dumps({"services": {"simulator": {
        "command": ["--host","0.0.0.0","--port","8000","--desks","2","--speed","1","--no-user-simulation",
                    "--desk-collision-chance","0","--desk-poweroff-chance","0"],
        "ports": ["127.0.0.1::8000"], "volumes": [
            {"type": "bind", "source": str(data), "target": "/opt/wifi2ble/data"},
            {"type": "bind", "source": str(keys), "target": "/opt/wifi2ble/config/api_keys.json", "read_only": True}
        ]}}}))
    project = "fleet-gate-" + uuid.uuid4().hex
    env = dict(os.environ, PICO_MODE="mock", BACKEND_PORT="127.0.0.1:0", FRONTEND_PORT="127.0.0.1:0",
               DEMO_MANAGER_EMAIL="manager@gate.test", DEMO_MANAGER_PASSWORD=secrets.token_urlsafe(24),
               DEMO_EMPLOYEE_A_EMAIL="employee@gate.test", DEMO_EMPLOYEE_A_PASSWORD=secrets.token_urlsafe(24),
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
        compose("exec", "-T", "backend", "python", "seed_demo.py")
        credentials = dict(email=env["DEMO_MANAGER_EMAIL"], password=env["DEMO_MANAGER_PASSWORD"])
        cookie = request(api, "/api/auth/login", credentials, method="POST", login=True)

        def read(path):
            return request(api, path, cookie=cookie)

        assert read("/api/desks")["items"] == []
        assert read("/api/health/ready")["status"] == "ready"
        compose("up", "-d", "--wait", "simulator")
        vendor = port("simulator", "8000")
        frontend = port("frontend", "5173")
        base = "/api/v2/" + key + "/desks"
        ids = sorted(request(vendor, base))
        assert len(ids) == 2

        def desks():
            return {r["desk_id"]: r for r in read("/api/desks")["items"]}

        wait_for(lambda: len(desks()) == 2 and all(r["status"] == "seated" for r in desks().values()), "two seated desks")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.goto(f"http://127.0.0.1:{frontend}")

            page.get_by_label("Email", exact=True).fill(credentials["email"])
            page.get_by_label("Password", exact=True).fill(credentials["password"])
            page.get_by_role("button", name="Sign in", exact=True).click()

            def tile(key):
                return page.locator(f'button[data-desk-id="{key}"]')

            tile(ids[0]).wait_for()
            # Simulate the browser visibility transition deterministically in headless Chrome.
            page.evaluate("""() => { Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});
                                      document.dispatchEvent(new Event('visibilitychange')) }""")
            issued = json.loads(compose("exec","-T","backend","python","-m","src.device_admin",
                                       "diagnostic",ids[0],"diagnostic_warning","30"))
            received = []
            page.on("response", lambda r: received.append(r.status) if r.url.endswith(
                issued["dashboard"]+"/delivered") else None)
            page.wait_for_timeout(2500)
            assert not received
            page.evaluate("""() => { delete document.visibilityState;
                                      document.dispatchEvent(new Event('visibilitychange')) }""")
            page.get_by_role("alert").filter(has_text="Diagnostic warning").wait_for()
            page.wait_for_timeout(2500)
            assert 200 in received
            print("Hidden document withheld receipt; visible rendered warning received HTTP 200", flush=True)
            panel = page.get_by_role("article", name="Cleaning schedules")
            group = page.get_by_role("article", name="Manager group controls")
            panel.get_by_label("Enabled").uncheck()
            panel.get_by_role("button", name="Save schedule").click()
            panel.get_by_role("button", name="Run now").click()
            results = page.get_by_role("article", name="Operation results")
            results.wait_for()
            assert results.get_by_text("raise · blocked", exact=False).count() == 2
            with page.expect_response(lambda r: r.url.endswith("/group-moves") and r.status == 202):
                group.get_by_label("Select all desks").check()
                group.get_by_role("button", name="Request group movement").click()
            results.get_by_text("Move · blocked", exact=False).first.wait_for()
            assert results.get_by_text("Move · blocked", exact=False).count() == 2
            print("Manager browser saved an office-wide schedule, used Run now and requested an all-desk group. Both desks reported the missing device.", flush=True)
            movement_gate(page,browser,scratch,prefix,env,api,frontend,ids[0])
            page.get_by_role("button", name="Claim desk", exact=True).click()
            page.get_by_text("Claimed by you", exact=False).wait_for()
            page.get_by_label("Sitting limit (minutes)").fill("37")
            page.get_by_role("button", name="Save preferences").click()
            page.get_by_text("Preferences saved.").wait_for()
            page.reload()
            page.get_by_role("button", name="Release desk").click()
            page.get_by_role("button", name="Claim desk", exact=True).click()
            page.get_by_role("button", name="Release desk").wait_for()
            assert page.get_by_label("Sitting limit (minutes)").input_value() == "37"
            positions = {key: (row["x"], row["y"]) for key, row in desks().items()}
            assert positions == {ids[0]: (0, 0), ids[1]: (1, 0)}
            targets = {key: row['height_mm'] for key,row in desks().items()}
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
            page.get_by_label("Sitting height (mm)").fill("680")
            page.get_by_label("Standing height (mm)").fill("900")
            page.get_by_role("button", name="Save preferences").click()
            tile(ids[0]).get_by_text("standing", exact=True).wait_for()
            personalized = desks()[ids[0]]
            assert personalized["height_mm"] == targets[ids[0]] and personalized["baseline_posture"] == "seated"
            wait_for(lambda: desks()[ids[1]]["status"] == "seated", "unclaimed desk stationary at baseline posture")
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
                tile(key).click()
                detail = page.get_by_role("article", name="Details for " + last[key]["name"], exact=True)
                assert detail.locator("dl time").get_attribute("datetime") == last[key]["last_seen_at"]
            assert read("/api/health/live")["status"] == "live"
            assert read("/api/health/ready")["status"] == "ready"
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
            tile(ids[0]).click()
            page.get_by_role("button", name="Release desk").click()
            wait_for(lambda: not desks()[ids[0]]["claimed_by_me"], "release")
            migrating_claim = next(key for key, row in desks().items() if key not in ids and row["available_to_claim"])
            tile(migrating_claim).click()
            page.get_by_role("button", name="Claim desk", exact=True).click()
            wait_for(lambda: desks()[migrating_claim]["claimed_by_me"], "claim on seeded desk")
            tile(collision).click()
            page.locator("article li").first.wait_for()
            assert "Anti-collision" in page.locator("article dl").inner_text()
            error_path = "/api/errors?desk_id=" + collision
            errors = read(error_path)["items"]
            saved = seeded[collision]["desk_data"]["lastErrors"]
            assert {(e["source_time_s"],e["error_code"]) for e in errors} == {(e["time_s"],e["errorCode"]) for e in saved}
            assert len(errors) == len({(e["generation"],e["source_time_s"],e["error_code"]) for e in errors})
            # Wait for two independent valid observations carrying the identical error buffer.
            previous = desks()[collision]["last_seen_at"]
            for _ in range(2):
                previous = wait_for(lambda: (t if (t := desks()[collision]["last_seen_at"]) != previous else None),
                                    "next observed seed snapshot")
            assert read(error_path)["items"] == errors
            compose("stop", "simulator")
            state_file.write_bytes(clean)
            compose("start", "simulator")
            tile(collision).get_by_text("offline", exact=True).wait_for()
            offline = desks()[collision]
            assert (offline["x"], offline["y"]) == coords[collision] and offline["height_mm"] == 1234
            assert not offline["actionable"]
            assert desks()[migrating_claim]["claimed_by_me"] and desks()[migrating_claim]["status"] == "offline"
            wait_for(lambda: desks()[ids[0]]["status"] == "seated", "healthy remaining desk")
            history_path = "/api/desks/" + collision + "/history"
            history = read(history_path)["items"]
            assert history[0]["status"] == "offline" and history[0]["height_mm"] is None
            assert read(history_path + "?limit=1")["items"] == history[:1]
            print("Disappearance: 2 online, 5 retained offline; collision desk retained height and placement", flush=True)

            compose("stop", "simulator")
            state_file.write_bytes(seeded_bytes)
            compose("start", "simulator")
            wait_for(lambda: desks()[collision]["status"] == "error", "returning seeded desk")
            assert coords == {key: (r["x"], r["y"]) for key, r in desks().items()}
            assert read(error_path)["items"] == errors
            # Supply a later healthy snapshot for the same desk; retain its actual error buffer.
            compose("stop", "simulator")
            seeded[collision]["desk_data"]["state"].update(status="Normal", isAntiCollision=False)
            state_file.write_text(json.dumps(seeded))
            compose("start", "simulator")
            tile(collision).get_by_text("standing", exact=True).wait_for()
            assert not desks()[collision]["active_fault"] and read(error_path)["items"] == errors
            print(f"Collision recovery: standing, {len(errors)} dated errors, unchanged after replay", flush=True)
            assert desks()[migrating_claim]["claimed_by_me"]
            page.get_by_role("button", name="Sign out").click()
            page.get_by_role("button", name="Sign in", exact=True).wait_for()
            browser.close()

        compose("down")
        compose("up", "-d", "--wait")
        api = port("backend", "8000")
        wait_for(lambda: read("/api/desks")["monitoring"] == "online", "restart")
        assert any(r["id"] == history[0]["id"] for r in read(history_path)["items"])
        assert read(error_path)["items"] == errors
        assert read("/api/users/me/preferences")["sit_limit_min"] == 37
        assert desks()[migrating_claim]["claimed_by_me"]
        assert compose("exec", "-T", "backend", "alembic", "current") == "007 (head)"
        print("Restart: revision 007, session, preferences, claim, offline history row and first-observed errors preserved", flush=True)
    finally:
        compose("down", "--volumes")
        assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == fixture_hash


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="fleet-gate-", dir=ROOT / ".local") as directory:
        run(Path(directory))
