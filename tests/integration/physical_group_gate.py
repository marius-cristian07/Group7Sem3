"""Opt-in USB group cancel demo with the local teacher simulator and a visible Chrome window."""
import subprocess
import time
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    root = Path(__file__).resolve().parents[2]
    env = dict(line.split("=",1) for line in (root/".env").read_text().splitlines() if "=" in line)
    base = "http://localhost:5173"
    def puts():
        return subprocess.check_output(["docker","compose","logs","simulator"],text=True,cwd=root).count("method=PUT ")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome",headless=False)
        page = browser.new_page()
        page.goto(base)
        page.get_by_label("Email",exact=True).fill(env["DEMO_MANAGER_EMAIL"])
        page.get_by_label("Password",exact=True).fill(env["DEMO_MANAGER_PASSWORD"])
        with page.expect_response(lambda r:r.url.endswith("/auth/login")) as login:
            page.get_by_role("button",name="Sign in",exact=True).click()
        headers = {"Origin":base,"X-CSRF-Token":login.value.json()["csrf_token"]}
        page.get_by_role("region", name="Office desk positions").wait_for()
        before = puts()
        desks = page.request.get(base + "/api/desks").json()["items"]
        assert len(desks) == 7 and all(d["actionable"] and d["height_mm"] != 1173 for d in desks)
        panel = page.get_by_role("article", name="Manager group controls")
        panel.get_by_label("Select all desks").check()
        panel.get_by_label("Group target (mm)").fill("1173")
        with page.expect_response(lambda r: r.request.method == "POST" and r.url.endswith("/group-moves")) as created:
            panel.get_by_role("button", name="Request group movement").click()
        response = created.value
        assert response.status == 202,response.status
        run = response.json()["run_id"]
        url = base+"/api/cleaning-runs/"+run
        end = time.monotonic()+6
        while True:
            result = page.request.get(url).json()
            targets = [d["raise"] for d in result["desks"]]
            cancelled = [d for d in targets if d["reason"]=="device_cancel"]
            if len(cancelled) == len(targets) == 7:
                break
            if time.monotonic()>end:
                op = result["operations"]["raise"]
                page.request.post(base+"/api/operations/"+op+"/cancel",headers=headers)
                raise AssertionError("Group button cancellation was not confirmed before the browser fallback")
            page.wait_for_timeout(150)
        count = puts()-before
        print("Run",run,"operation",result["operations"]["raise"],"device-cancelled",len(cancelled),"PUT delta",count)
        assert count==0
        browser.close()


if __name__=="__main__":
    main()
