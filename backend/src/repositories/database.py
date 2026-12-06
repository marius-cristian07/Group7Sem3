from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.repositories.schedules import Schedule, CleaningRun, Operation, RunDesk, Operator
from src.config import database_url
from src.repositories.models import Desk, DeskReading, DeskError, DeskClaim, LoginSession, User, PicoDevice, Event, ConsolePresence, ConsoleReceipt, SittingEpisode, Reminder, DeskCommand, CommandTransition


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
                if revision != "008":
                    return False
                await session.execute(select(Desk).limit(0))
                await session.execute(select(DeskReading).limit(0))
                await session.execute(select(DeskError).limit(0))
                for model in (User, LoginSession, DeskClaim, PicoDevice, Event, ConsolePresence, ConsoleReceipt, SittingEpisode, Reminder, DeskCommand, CommandTransition, Schedule, CleaningRun, Operation, RunDesk, Operator):
                    await session.execute(select(model).limit(0))
                return True
        except SQLAlchemyError:
            return False
