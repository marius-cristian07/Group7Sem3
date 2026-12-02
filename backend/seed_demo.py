"""Seed the three configured demo accounts without replacing existing credentials or preferences."""
import asyncio
import os
from uuid import uuid4

from src.repositories.accounts import AccountRepository
from src.repositories.database import Database
from src.services.accounts import PASSWORDS


async def seed():
    accounts = []
    for name in ("MANAGER", "EMPLOYEE_A", "EMPLOYEE_B"):
        email = os.getenv(f"DEMO_{name}_EMAIL", "").strip().lower()
        password = os.getenv(f"DEMO_{name}_PASSWORD", "")
        if not email or not password or any(a["email"] == email for a in accounts):
            raise SystemExit("Configure three distinct demo emails and nonempty passwords.")
        accounts.append(dict(user_id=uuid4(), email=email, password_hash=PASSWORDS.hash(password),
                             role="manager" if name == "MANAGER" else "employee"))
    database = Database()
    try:
        async with AccountRepository(database.sessions).transaction() as db:
            for account in accounts:
                await db.seed(account)
                if (await db.credentials(account["email"]))["role"] != account["role"]:
                    raise SystemExit("Configured demo email already belongs to a different role.")
    finally:
        await database.engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
    print("Demo accounts ready.")
