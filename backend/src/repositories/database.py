from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import database_url
from src.repositories.models import (CleaningRun, CommandTransition, Desk, DeskClaim, DeskCommand, DeskError, LoginSession,
                                     Notification, Schedule, SittingEpisode, User)


class Database:
    def __init__(self):
        self.engine = create_async_engine(
            database_url(), pool_pre_ping=True, pool_timeout=3,
            connect_args={"connect_timeout": 3},
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def ready(self):
        try:
            async with self.sessions() as session:
                revision = await session.scalar(text("SELECT version_num FROM alembic_version"))
                if revision != "001":
                    return False
                for model in (Desk, DeskError, User, LoginSession, DeskClaim, SittingEpisode, Schedule, CleaningRun,
                              DeskCommand, CommandTransition, Notification):
                    await session.execute(select(model).limit(0))
                return True
        except SQLAlchemyError:
            return False
