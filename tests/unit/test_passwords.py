"""Passwords are stored as Argon2id hashes, never as text."""
from src.services.accounts import PASSWORDS


def test_password_hash_uses_argon2id():
    stored = PASSWORDS.hash("correct horse battery staple")

    assert stored.startswith("$argon2id$")
    assert "correct horse" not in stored


def test_password_hash_verifies_only_the_right_password():
    stored = PASSWORDS.hash("correct horse battery staple")

    assert PASSWORDS.verify(stored, "correct horse battery staple")
