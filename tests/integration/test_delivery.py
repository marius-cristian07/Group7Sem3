"""Exercise both device identities and console leases on an isolated database."""
import json
import os
import secrets
import subprocess
import time
from contextlib import ExitStack
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, text

from src.config import database_url
from test_identity import client, sign_in


def test_diagnostic_delivery():
    def admin(*args, data=None, success=True):
        result = subprocess.run(["python","-m","src.device_admin",*args],input=json.dumps(data),
                                text=True,capture_output=True)
        assert (result.returncode == 0) == success
        return result.stdout
    engine = create_engine(database_url())
    with ExitStack() as stack:
        manager, employee = client(stack),client(stack)
        sign_in(manager,"MANAGER")
        sign_in(employee,"EMPLOYEE_A")
        desks = [d["desk_id"] for d in manager.get("desks").json()["items"]]
        bindings = []
        mode = os.environ.get("PICO_MODE", "physical")
        for desk,kind in zip(desks,(mode, "physical" if mode == "mock" else "mock")):
            cfg = dict(device_id=uuid4().hex, desk_id=desk, kind=kind, token=secrets.token_urlsafe(32))
            bindings.append(cfg)
            admin("provision", data=cfg)
        a,b = bindings
        def call(cfg,path,body=None,token=None):
            return manager.request("GET" if body is None else "POST",f"pico/{cfg['device_id']}/{path}",
                headers={"Authorization":"Bearer "+ (token or cfg["token"])},json=body)
        admin("provision",data=a | dict(kind="mock",device_id=uuid4().hex),success=False)
        assert call(a,"events",token=b["token"]).status_code == 401
        assert call(a,"heartbeat",{}).status_code == 200
        # Presence lives in the backend process: read it through the dashboard.
        def online():
            return manager.get("desks").json()["items"][0]["warning_device_online"]
        assert online()
        ids = [json.loads(admin("diagnostic",desks[0],kind,"60")) for kind in ("diagnostic_nudge","diagnostic_warning")]
        nudge,warn = ids
        rows = call(a,"events").json()["items"]
        assert [r["event_id"] for r in rows] == [warn["pico"],nudge["pico"]]
        assert call(b,"events").status_code == 403
        assert call(b,"heartbeat",{}).status_code == 403
        assert employee.get("events").json()["items"] == []
        assert manager.get("events").json()["items"][0]["event_id"] == warn["dashboard"]
        cid = str(uuid4())
        receipt = {"console_id":cid,"command_id":None}
        url = f"events/{warn['dashboard']}/delivered"
        def presence(visible):
            return manager.post("events/heartbeat",json={"console_id":cid,"visible":visible})
        assert manager.post(url,json=receipt).status_code == 403
        assert presence(True).status_code == 204
        assert manager.post(url,json=receipt | {"command_id":str(uuid4())}).status_code == 403
        for _ in range(2):
            assert manager.post(url,json=receipt).status_code == 200
        assert employee.post(url,json=receipt).status_code == 403
        assert presence(False).status_code == 204
        assert manager.post(url,json=receipt).status_code == 403
        response = dict(event_id=warn["pico"], action="delivered")
        assert call(b,"response",response).status_code == 403
        for action in ("delivered","delivered","cancel","cancel"):
            assert call(a,"response",response | {"action":action}).status_code == 200
        assert not manager.get("events").json()["items"]
        assert call(a,"events").json()["items"][0]["event_id"] == nudge["pico"]
        response = dict(event_id=nudge["pico"],action="snooze")
        assert call(a,"response",response).status_code == 200
        assert call(a,"response",response | {"action":"acknowledge"}).status_code == 409
        with engine.begin() as conn:
            assert conn.scalar(text("select count(*) from console_receipts where event_id=:eid"),{"eid":warn["dashboard"]}) == 1
            conn.execute(text("update events set expires_at=now() where event_id=:id"),{"id":nudge["pico"]})
        time.sleep(6)  # no heartbeat for six seconds
        assert not online()
        # A stale selected board never hands its lease to the other kind.
        assert call(b,"heartbeat",{}).status_code == 403
        assert not json.loads(admin("status",b["device_id"]))["selected"]
        assert call(a,"response",response).status_code == 409
        with engine.begin() as conn:
            conn.execute(text("delete from pico_devices where device_id in (:a,:b)"),{"a":a["device_id"],"b":b["device_id"]})
    engine.dispose()
