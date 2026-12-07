from pathlib import Path

from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import database_url

MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


# one connection pool for the whole backend
class Database:
    def __init__(self):
        self.engine = create_async_engine(
            database_url(), pool_pre_ping=True, pool_timeout=3,
            connect_args={"connect_timeout": 3},
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        # the newest migration so the ready check can compare against it
        self.head = ScriptDirectory(str(MIGRATIONS)).get_current_head()

    # ready means postgres answers and has run the newest migration
    async def ready(self):
        try:
            async with self.sessions() as session:
                await session.execute(text("SELECT 1"))
                return await session.scalar(text("SELECT version_num FROM alembic_version")) == self.head
        except SQLAlchemyError:
            return False
