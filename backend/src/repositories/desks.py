from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from src.integrations.wifi2ble_client import Snapshot
from src.repositories.models import Desk, DeskReading


class StorageError(Exception):
    pass


class DeskRepository:
    def __init__(self, sessions):
        self.sessions = sessions

    @asynccontextmanager
    async def _transaction(self):
        try:
            async with self.sessions.begin() as session:
                yield session
        except SQLAlchemyError:
            raise StorageError("desk storage unavailable") from None

    async def save(self, snapshot: Snapshot, observed_at: datetime):
        values = asdict(snapshot)
        desk_id = values.pop("desk_id")
        name = values.pop("name")
        manufacturer = values.pop("manufacturer")
        async with self._transaction() as session:
            desk = await session.get(Desk, desk_id)
            if desk is None:
                last_x = await session.scalar(select(func.max(Desk.x)))
                desk = Desk(desk_id=desk_id, x=0 if last_x is None else last_x + 1,
                            y=0, zone="Office", min_mm=680, max_mm=1320, generation=1)
                session.add(desk)
            desk.name = name
            desk.manufacturer = manufacturer
            desk.last_seen_at = observed_at
            desk.available = True
            for column, value in values.items():
                setattr(desk, column, value)
            await session.flush()
            session.add(DeskReading(desk_id=desk_id, observed_at=observed_at,
                                    available=True, generation=desk.generation, **values))

    async def list_desks(self):
        statement = select(
            Desk.desk_id, Desk.name, Desk.zone, Desk.x, Desk.y, Desk.height_mm,
            Desk.speed_mm_s, Desk.source_status.label("status"), Desk.last_seen_at,
            Desk.available, Desk.position_lost, Desk.overload_up, Desk.overload_down, Desk.anti_collision,
        ).order_by(Desk.desk_id)
        async with self._transaction() as session:
            return [dict(row) for row in (await session.execute(statement)).mappings()]
