"""Stage 3 gate. Run against a disposable, freshly seeded Compose database."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import os
import subprocess
from threading import Barrier
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from src.config import database_url

ORIGIN = "http://frontend:5173"
COOKIE = "smartoffice_session"
PREFS = "users/me/preferences"
DEFAULTS = {"sit_mm": 720, "stand_mm": 1150, "sit_limit_min": 45}


def client(stack):
    return stack.enter_context(httpx.Client(base_url=ORIGIN + "/api/", headers={"Origin": ORIGIN},
                                           trust_env=False, timeout=5))


def sign_in(browser, name):
    login = browser.post("auth/login", json={"email": " " + os.environ[f"DEMO_{name}_EMAIL"].upper() + " ",
                                             "password": os.environ[f"DEMO_{name}_PASSWORD"]})
    assert login.status_code == 200
    actor = login.json()
    assert set(actor) == {"user_id", "role", "csrf_token"}
    browser.headers["X-CSRF-Token"] = actor["csrf_token"]
    assert browser.get("auth/me").json() == actor
    flags = login.headers["set-cookie"].lower()
    assert "httponly" in flags and "samesite=lax" in flags and "max-age=" in flags
    return actor


def check_error(response, status):
    assert response.status_code == status
    assert set(response.json()["error"]) == {"code", "message"}


def test_session_role_and_csrf_boundaries():
    engine = create_engine(database_url())
    try:
        with ExitStack() as stack:
            employee, manager, anonymous = (client(stack) for _ in range(3))
            for route in ("auth/me", "desks", "desks/unknown", "desks/unknown/history", "errors", PREFS):
                check_error(anonymous.get(route), 401)
            check_error(anonymous.post("desks/unknown/claim"), 401)
            check_error(anonymous.put(PREFS, json=DEFAULTS), 401)
            check_error(anonymous.post("auth/login", json={"email":os.environ["DEMO_MANAGER_EMAIL"],
                                                          "password":uuid4().hex}), 401)
            user = sign_in(employee, "EMPLOYEE_A")
            admin = sign_in(manager, "MANAGER")
            assert (user["role"], admin["role"]) == ("employee", "manager")
            check_error(employee.get("errors"), 403)
            check_error(employee.post("desks/unknown/claim", json={"user_id":admin["user_id"], "role":"manager"}), 422)
            anonymous.cookies.set(COOKIE, employee.cookies.get(COOKIE) + "invalid")
            check_error(anonymous.get("auth/me"), 401)
            assert manager.get("errors").status_code == 200
            assert employee.get("desks").status_code == 200
            for headers in ({"X-CSRF-Token": ""}, {"X-CSRF-Token": "invalid"},
                            {"X-CSRF-Token": admin["csrf_token"]}, {"Origin": "https://other.invalid"}):
                check_error(employee.put(PREFS, json=DEFAULTS, headers=headers), 403)
                check_error(employee.post("desks/unknown/claim", headers=headers), 403)
                check_error(employee.delete("desks/unknown/claim", headers=headers), 403)
                check_error(employee.post("auth/logout", headers=headers), 403)
            del employee.headers["Origin"]
            check_error(employee.put(PREFS, json=DEFAULTS), 403)
            employee.headers["Origin"] = ORIGIN
            check_error(employee.post("desks/missing/claim"), 404)
            cookie = employee.cookies.get(COOKIE)
            assert employee.post("auth/logout").status_code == 204
            assert not employee.cookies.get(COOKIE)
            anonymous.cookies.set(COOKIE, cookie)
            check_error(anonymous.get("auth/me"), 401)
            with engine.begin() as conn:
                conn.execute(text("UPDATE users SET role='employee' WHERE user_id=:uid"), {"uid":admin["user_id"]})
            try:
                assert manager.get("auth/me").json()["role"] == "employee"
                check_error(manager.get("errors"), 403)
            finally:
                with engine.begin() as conn:
                    conn.execute(text("UPDATE users SET role='manager' WHERE user_id=:uid"), {"uid":admin["user_id"]})
            with engine.begin() as conn:
                conn.execute(text("UPDATE login_sessions SET expires_at=now() - interval '1 second' WHERE user_id=:uid"),
                             {"uid": admin["user_id"]})
            check_error(manager.get("auth/me"), 401)
            check_error(manager.get("errors"), 401)
    finally:
        engine.dispose()


def race(*calls):
    barrier = Barrier(len(calls))
    def attempt(call):
        barrier.wait(timeout=5)
        return call()
    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(attempt, calls))


def test_claim_races_preferences_and_seed():
    engine = create_engine(database_url())
    try:
        with ExitStack() as stack:
            a, b = client(stack), client(stack)
            users = [sign_in(a, "EMPLOYEE_A"), sign_in(b, "EMPLOYEE_B")]
            desks = a.get("desks").json()["items"]
            assert len(desks) >= 2 and all(d["available_to_claim"] for d in desks)
            paths = [f"desks/{d['desk_id']}/claim" for d in desks[:2]]
            p, q = paths
            results = race(lambda: a.post(p), lambda: b.post(p))
            assert sorted(r.status_code for r in results) == [200, 409]
            winner = 0 if results[0].is_success else 1
            owner, other = (a, b) if winner == 0 else (b, a)
            claim = results[winner].json()
            assert owner.post(p).json() == claim
            assert owner.get(p[:-6]).json()["claimed_by_me"]
            other_view = other.get(p[:-6]).json()
            assert not other_view["claimed_by_me"] and not other_view["available_to_claim"]
            assert {"user_id", "claimant", "email", "claim_id", "sit_mm"}.isdisjoint(other_view)
            check_error(other.delete(p), 403)
            with engine.connect() as conn:
                assert conn.scalar(text("SELECT count(*) FROM desk_claims WHERE released_at IS NULL")) == 1
                # Exercise the actual database constraints independently of the service locks.
                for desk_id, uid, index in ((desks[0]["desk_id"], users[1-winner]["user_id"], "uq_active_desk"),
                                            (desks[1]["desk_id"], users[winner]["user_id"], "uq_active_user")):
                    with pytest.raises(IntegrityError) as error, conn.begin_nested():
                        conn.execute(text("""INSERT INTO desk_claims
                            (claim_id,user_id,desk_id,claimed_at,interpretation_started_at)
                            VALUES (:claim,:uid,:desk,now(),now())"""), dict(claim=uuid4(), uid=uid, desk=desk_id))
                    assert error.value.orig.diag.constraint_name == index
            assert owner.delete(p).status_code == 204
            check_error(owner.delete(p), 403)
            results = race(lambda: a.post(p), lambda: a.post(q))
            assert sorted(r.status_code for r in results) == [200, 409]
            winner_path = p if results[0].is_success else q
            new = a.post(winner_path).json()
            assert new["claim_id"] != claim["claim_id"]
            assert a.get(PREFS).json() == b.get(PREFS).json() == DEFAULTS
            for changes in ({"sit_mm":679}, {"stand_mm":1321}, {"stand_mm":720}, {"sit_mm":1200},
                            {"sit_limit_min":0}, {"sit_limit_min":1.5}, {"sit_mm":"700"}, {"sit_mm":True},
                            {"role":"manager"}, {"user_id":users[1]["user_id"]}):
                check_error(a.put(PREFS, json=DEFAULTS | changes), 422)
            check_error(a.put(PREFS, json={"sit_mm":700}), 422)
            profile = {"sit_mm":680, "stand_mm":900, "sit_limit_min":25}
            def boundary():
                with engine.connect() as conn:
                    return conn.scalar(text("SELECT interpretation_started_at FROM desk_claims WHERE claim_id=:id"),
                                       {"id":new["claim_id"]})
            original = boundary()
            assert a.put(PREFS, json=profile).json() == profile
            changed = boundary()
            assert changed > original
            assert a.put(PREFS, json=profile).json() == profile and boundary() == changed
            def identities():
                with engine.connect() as conn:
                    return conn.execute(text("SELECT user_id,password_hash FROM users ORDER BY email")).all()
            seeded = identities()
            assert len(seeded) == 3 and all(row.password_hash.startswith("$argon2id$") for row in seeded)
            subprocess.run(["python", "seed_demo.py"], check=True)
            assert identities() == seeded
            assert a.get(PREFS).json() == profile and b.get(PREFS).json() == DEFAULTS
            assert a.post(winner_path).json() == new
            assert a.delete(winner_path).status_code == 204
            assert b.post(winner_path).json()["claim_id"] != new["claim_id"]
            assert b.delete(winner_path).status_code == 204
            assert a.put(PREFS, json=DEFAULTS).status_code == 200
    finally:
        engine.dispose()
