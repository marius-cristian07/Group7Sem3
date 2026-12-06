"""Database and Pico settings."""
import pytest

from src.config import database_url, pico_settings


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
