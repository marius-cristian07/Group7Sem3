"""The three demo accounts, created at backend startup when they are configured.

Run as `python -m src.demo` before the server starts (see backend/Dockerfile). Existing accounts keep
their password and preferences. With no demo settings at all it does nothing.
"""
import asyncio
import os
from uuid import uuid4

from src.config import DEV_DEMO_PASSWORDS, production
from src.repositories.accounts import AccountRepository
from src.repositories.database import Database
from src.services import accounts as account_service

ACCOUNTS = ("MANAGER", "EMPLOYEE_A", "EMPLOYEE_B")


def configured_accounts():
    settings = [(os.getenv(f"DEMO_{name}_EMAIL", "").strip().lower(), os.getenv(f"DEMO_{name}_PASSWORD", ""))
                for name in ACCOUNTS]
    if not any(email or password for email, password in settings):
        return []
    emails = [email for email, _ in settings]
    if not all(email and password for email, password in settings) or len(set(emails)) != len(emails):
        raise SystemExit("Configure three distinct demo emails and nonempty passwords, or none.")
    if production() and any(password in DEV_DEMO_PASSWORDS for _, password in settings):
        raise SystemExit("ENV=production: replace the committed demo passwords or remove the demo accounts.")
    return [dict(email=email, password=password, role="manager" if name == "MANAGER" else "employee")
            for name, (email, password) in zip(ACCOUNTS, settings)]


async def seed(sessions):
    """Add the configured demo accounts that do not exist yet. Returns how many are configured."""
    accounts = configured_accounts()
    async with AccountRepository(sessions).transaction() as db:
        for account in accounts:
            await db.seed(dict(id=uuid4(), email=account["email"], role=account["role"],
                               password_hash=account_service.PASSWORDS.hash(account["password"])))
            if (await db.credentials(account["email"]))["role"] != account["role"]:
                raise SystemExit("A configured demo email already belongs to a different role.")
    return len(accounts)


async def main():
    database = Database()
    try:
        count = await seed(database.sessions)
    finally:
        await database.engine.dispose()
    print("Demo accounts ready." if count else "No demo accounts configured.")


if __name__ == "__main__":
    asyncio.run(main())
