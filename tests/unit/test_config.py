"""Database, secret, Pico and demo account settings."""
import pytest

from src.config import DEV_APP_SECRET, DEV_PICO_TOKEN, app_secret, database_url, pico_settings
from src.demo import configured_accounts


def test_database_password_with_url_characters_is_used_as_written(monkeypatch):
    password = "dev@/%:# +"
    monkeypatch.setenv("DB_PASSWORD", password)

    assert database_url().password == password


def test_pico_id_without_a_token_is_refused(monkeypatch):
    # Given a Pico ID in .env but no token
    monkeypatch.setenv("PICO_DEVICE_ID", "officepico")
    monkeypatch.setenv("PICO_TOKEN", "")

    # When the backend reads its settings, Then it refuses to start
    with pytest.raises(ValueError):
        pico_settings()


def test_short_pico_token_is_refused(monkeypatch):
    # Given a Pico token shorter than 32 characters
    monkeypatch.setenv("PICO_DEVICE_ID", "officepico")
    monkeypatch.setenv("PICO_TOKEN", "too-short")

    # When the backend reads its settings, Then it refuses to start
    with pytest.raises(ValueError):
        pico_settings()


def test_no_pico_configured_is_allowed(monkeypatch):
    # Given no Pico in .env
    monkeypatch.setenv("PICO_DEVICE_ID", "")
    monkeypatch.setenv("PICO_TOKEN", "")

    # When the backend reads its settings, Then it starts with no Pico
    assert not pico_settings().configured


def test_committed_app_secret_is_refused_in_production(monkeypatch):
    # Given ENV=production and the APP_SECRET committed for local demos
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("APP_SECRET", DEV_APP_SECRET)

    # When the backend reads its settings, Then it refuses to start
    with pytest.raises(ValueError):
        app_secret()


def test_committed_app_secret_is_accepted_for_a_local_demo(monkeypatch):
    # Given no ENV setting and the committed APP_SECRET
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.setenv("APP_SECRET", DEV_APP_SECRET)

    # When the backend reads its settings, Then it starts with it
    assert app_secret() == DEV_APP_SECRET


def test_private_app_secret_is_accepted_in_production(monkeypatch):
    # Given ENV=production and a private secret
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("APP_SECRET", "a-private-secret-of-at-least-32-characters")

    # When the backend reads its settings, Then it starts with it
    assert app_secret() == "a-private-secret-of-at-least-32-characters"


def test_committed_pico_token_is_refused_in_production(monkeypatch):
    # Given ENV=production and the Pico token committed for local demos
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("PICO_DEVICE_ID", "picobricks")
    monkeypatch.setenv("PICO_TOKEN", DEV_PICO_TOKEN)

    # When the backend reads its settings, Then it refuses to start
    with pytest.raises(ValueError):
        pico_settings()


DEMO = dict(DEMO_MANAGER_EMAIL="boss@example.test", DEMO_MANAGER_PASSWORD="demo-manager-password",
            DEMO_EMPLOYEE_A_EMAIL="ann@example.test", DEMO_EMPLOYEE_A_PASSWORD="demo-alex-password",
            DEMO_EMPLOYEE_B_EMAIL="ben@example.test", DEMO_EMPLOYEE_B_PASSWORD="demo-sam-password")


def test_half_configured_demo_accounts_stop_startup(monkeypatch):
    # Given two demo accounts configured and the third missing its password
    for name, value in (DEMO | {"DEMO_EMPLOYEE_B_PASSWORD": ""}).items():
        monkeypatch.setenv(name, value)

    # When the backend starts, Then the seeding step stops it
    with pytest.raises(SystemExit):
        configured_accounts()


def test_committed_demo_passwords_are_refused_in_production(monkeypatch):
    # Given ENV=production and the demo passwords committed for local demos
    monkeypatch.setenv("ENV", "production")
    for name, value in DEMO.items():
        monkeypatch.setenv(name, value)

    # When the backend starts, Then the seeding step stops it
    with pytest.raises(SystemExit):
        configured_accounts()


def test_empty_demo_settings_create_no_accounts(monkeypatch):
    # Given all six demo settings empty
    for name in DEMO:
        monkeypatch.setenv(name, "")

    # When the backend starts, Then the seeding step has no account to create
    assert configured_accounts() == []
