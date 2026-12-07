# database secret and pico settings read from the environment
import pytest

from src.config import DEV_APP_SECRET, DEV_PICO_TOKEN, app_secret, database_url, pico_settings


def test_database_password_with_url_characters_is_used_as_written(monkeypatch):
    password = "dev@/%:# +"
    monkeypatch.setenv("DB_PASSWORD", password)

    assert database_url().password == password


def test_pico_id_without_a_token_is_refused(monkeypatch):
    # given a pico id in env but no token
    monkeypatch.setenv("PICO_DEVICE_ID", "officepico")
    monkeypatch.setenv("PICO_TOKEN", "")

    # when the backend reads its settings then it refuses to start
    with pytest.raises(ValueError):
        pico_settings()


def test_short_pico_token_is_refused(monkeypatch):
    # given a pico token shorter than thirty two characters
    monkeypatch.setenv("PICO_DEVICE_ID", "officepico")
    monkeypatch.setenv("PICO_TOKEN", "too-short")

    # when the backend reads its settings then it refuses to start
    with pytest.raises(ValueError):
        pico_settings()


def test_no_pico_configured_is_allowed(monkeypatch):
    # given no pico in env
    monkeypatch.setenv("PICO_DEVICE_ID", "")
    monkeypatch.setenv("PICO_TOKEN", "")

    # when the backend reads its settings then it starts with no pico
    assert not pico_settings().configured


def test_committed_app_secret_is_refused_in_production(monkeypatch):
    # given env set to production and the app secret committed for local demos
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("APP_SECRET", DEV_APP_SECRET)

    # when the backend reads its settings then it refuses to start
    with pytest.raises(ValueError):
        app_secret()


def test_committed_app_secret_is_accepted_for_a_local_demo(monkeypatch):
    # given no env setting and the committed app secret
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.setenv("APP_SECRET", DEV_APP_SECRET)

    # when the backend reads its settings then it starts with it
    assert app_secret() == DEV_APP_SECRET


def test_private_app_secret_is_accepted_in_production(monkeypatch):
    # given env set to production and a private secret
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("APP_SECRET", "a-private-secret-of-at-least-32-characters")

    # when the backend reads its settings then it starts with it
    assert app_secret() == "a-private-secret-of-at-least-32-characters"


def test_committed_pico_token_is_refused_in_production(monkeypatch):
    # given env set to production and the pico token committed for local demos
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("PICO_DEVICE_ID", "picobricks")
    monkeypatch.setenv("PICO_TOKEN", DEV_PICO_TOKEN)

    # when the backend reads its settings then it refuses to start
    with pytest.raises(ValueError):
        pico_settings()
