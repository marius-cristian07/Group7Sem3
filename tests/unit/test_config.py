"""Database settings."""
from src.config import database_url


def test_database_password_with_url_characters_is_used_as_written(monkeypatch):
    password = "dev@/%:# +"
    monkeypatch.setenv("DB_PASSWORD", password)

    assert database_url().password == password
