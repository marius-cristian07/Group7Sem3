"""Accounts: signing in, sessions, CSRF and Origin checks, preferences and manager-only access."""
from uuid import uuid4

import pytest

pytestmark = pytest.mark.anyio


# Signing in


async def test_employee_signs_in_with_email_and_password(office):
    browser = office.browser("alex")

    response = await browser.sign_in()

    assert response.status_code == 200
    assert response.json()["role"] == "employee"


async def test_manager_signs_in_with_the_manager_role(office):
    browser = office.browser("manager")

    response = await browser.sign_in()

    assert response.json()["role"] == "manager"


async def test_wrong_password_is_rejected(office):
    browser = office.browser("alex")

    response = await browser.sign_in(password="not the password")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_login"


async def test_unknown_email_gets_the_same_answer_as_a_wrong_password(office):
    browser = office.browser("nobody")

    response = await browser.sign_in()

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_login"


async def test_email_is_matched_regardless_of_case_and_spaces(office):
    browser = office.browser("alex")
    browser.email = "  ALEX@SmartOffice.test "

    response = await browser.sign_in()

    assert response.status_code == 200


async def test_signing_in_from_another_origin_is_refused(office):
    response = await office.request("POST", "/api/auth/login", headers={"Origin": "http://evil.example"},
                                    json={"email": "alex@smartoffice.test", "password": "x"})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "invalid_origin"


# Sessions


async def test_signed_in_user_reads_their_own_identity(alex):
    response = await alex.get("/api/auth/me")

    assert response.json()["user_id"] == alex.user_id
    assert response.json()["role"] == "employee"


async def test_request_without_a_session_is_unauthenticated(office):
    browser = office.browser("alex")

    response = await browser.get("/api/desks")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_session_cookie_is_http_only_and_same_site(office):
    response = await office.browser("alex").sign_in()

    cookie = response.headers["set-cookie"].lower()

    assert "httponly" in cookie and "samesite=lax" in cookie


async def test_session_cookie_is_secure_over_https(office):
    alex = office.browser("alex")

    response = await office.request("POST", "https://office.test/api/auth/login",
                                    headers={"Origin": "https://office.test"},
                                    json={"email": alex.email, "password": "correct horse battery staple"})

    assert response.status_code == 200
    assert "; secure" in response.headers["set-cookie"].lower()


async def test_session_cookie_lasts_eight_hours(office):
    response = await office.browser("alex").sign_in()

    assert "max-age=28800" in response.headers["set-cookie"].lower()


async def test_signing_out_needs_the_csrf_token(alex):
    response = await alex.request("POST", "/api/auth/logout", csrf=False)

    assert response.status_code == 403


async def test_role_change_takes_effect_on_the_next_request(manager, office):
    await office.set_role("manager", "employee")

    response = await manager.get("/api/errors")

    assert response.status_code == 403


async def test_tampered_session_cookie_is_rejected(alex):
    alex.cookie = alex.cookie[:-4] + ("AAAA" if not alex.cookie.endswith("AAAA") else "BBBB")

    response = await alex.get("/api/auth/me")

    assert response.status_code == 401


async def test_signing_out_ends_the_session(alex):
    await alex.sign_out()

    response = await alex.get("/api/auth/me")

    assert response.status_code == 401


async def test_session_expires_after_eight_hours(alex, clock):
    clock.advance(hours=8)

    response = await alex.get("/api/auth/me")

    assert response.status_code == 401


async def test_session_is_still_valid_just_before_eight_hours(alex, clock):
    clock.advance(hours=7, minutes=59)

    response = await alex.get("/api/auth/me")

    assert response.status_code == 200


# CSRF and Origin on changes


async def test_change_without_csrf_token_is_refused(alex, desk):
    response = await alex.request("POST", f"/api/desks/{desk}/claim", csrf=False)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "invalid_csrf"


async def test_change_with_another_sessions_csrf_token_is_refused(alex, sam, desk):
    alex.csrf = sam.csrf

    response = await alex.claim(desk)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "invalid_csrf"


async def test_change_from_another_origin_is_refused(alex, desk):
    response = await alex.request("POST", f"/api/desks/{desk}/claim", origin="http://evil.example")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "invalid_origin"


async def test_change_without_an_origin_header_is_refused(alex, desk):
    response = await alex.request("POST", f"/api/desks/{desk}/claim", origin=None)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "invalid_origin"


# Preferences


async def test_new_user_has_default_preferences(alex):
    preferences = await alex.preferences()

    assert preferences == {"sit_mm": 720, "stand_mm": 1150, "sit_limit_min": 45}


async def test_user_saves_their_preferences(alex):
    await alex.save_preferences(sit_mm=700, stand_mm=1100, sit_limit_min=30)

    preferences = await alex.preferences()

    assert preferences == {"sit_mm": 700, "stand_mm": 1100, "sit_limit_min": 30}


async def test_preferences_belong_to_one_user(alex, sam):
    await alex.save_preferences(sit_mm=700, stand_mm=1100, sit_limit_min=30)

    preferences = await sam.preferences()

    assert preferences == {"sit_mm": 720, "stand_mm": 1150, "sit_limit_min": 45}


@pytest.mark.parametrize("values", [
    pytest.param({"sit_mm": 679}, id="sitting below 680 mm"),
    pytest.param({"stand_mm": 1321}, id="standing above 1320 mm"),
    pytest.param({"sit_mm": 1000, "stand_mm": 1000}, id="sitting not below standing"),
    pytest.param({"sit_limit_min": 0}, id="sitting limit of zero minutes"),
])
async def test_preferences_outside_the_allowed_range_are_rejected(alex, values):
    response = await alex.save_preferences(**values)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_preferences"
    assert await alex.preferences() == {"sit_mm": 720, "stand_mm": 1150, "sit_limit_min": 45}


async def test_preferences_must_be_whole_numbers(alex):
    response = await alex.put("/api/users/me/preferences", {"sit_mm": "720", "stand_mm": 1150, "sit_limit_min": 45})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_fields"


# Manager-only endpoints


@pytest.mark.parametrize("method, path", [
    ("GET", "/api/errors"),
    ("GET", "/api/schedules"),
    ("GET", "/api/cleaning-runs"),
])
async def test_employee_cannot_read_manager_pages(alex, method, path):
    response = await alex.request(method, path)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "manager_required"


async def test_employee_cannot_start_a_group_move(alex, desk):
    response = await alex.group_move([desk], 1000)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "manager_required"


async def test_employee_cannot_save_a_cleaning_schedule(alex):
    response = await alex.save_schedule()

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "manager_required"


async def test_employee_cannot_delete_a_cleaning_schedule(manager, alex):
    # Given a schedule the manager saved
    schedule = (await manager.save_schedule()).json()["schedule_id"]

    # When an employee tries to delete it, Then it is refused
    response = await alex.delete(f"/api/schedules/{schedule}")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "manager_required"


async def test_employee_cannot_resolve_an_uncertain_command(alex):
    response = await alex.resolve(uuid4())

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "manager_required"
