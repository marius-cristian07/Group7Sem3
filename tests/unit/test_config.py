"""Database, secret, Pico and demo account settings."""
import pytest

from src.config import DEV_APP_SECRET, DEV_PICO_TOKEN, app_secret, database_url, pico_settings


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
