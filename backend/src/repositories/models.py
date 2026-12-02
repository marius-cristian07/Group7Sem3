from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Telemetry:
    continuity: Mapped[str]
    height_mm: Mapped[int | None]
    speed_mm_s: Mapped[int | None]
    source_status: Mapped[str | None]
    position_lost: Mapped[bool | None]
    overload_up: Mapped[bool | None]
    overload_down: Mapped[bool | None]
    anti_collision: Mapped[bool | None]
    activations: Mapped[int | None]
    sit_stand_count: Mapped[int | None]
    baseline_posture: Mapped[str | None]
    available: Mapped[bool]
    generation: Mapped[int]


class Desk(Telemetry, Base):
    __tablename__ = "desks"
    __table_args__ = (UniqueConstraint("x", "y", name="uq_desks_grid"),)

    desk_id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    manufacturer: Mapped[str]
    zone: Mapped[str]
    x: Mapped[int]
    y: Mapped[int]
    min_mm: Mapped[int]
    max_mm: Mapped[int]
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_discovered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sample_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_epoch: Mapped[str]


class DeskReading(Telemetry, Base):
    __tablename__ = "desk_readings"
    __table_args__ = (Index("ix_desk_readings_desk_time", "desk_id", "observed_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.desk_id"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DeskError(Base):
    __tablename__ = "desk_errors"
    __table_args__ = (Index("ix_desk_errors_observed", "first_observed_at"),)
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.desk_id"), primary_key=True)
    generation: Mapped[int] = mapped_column(primary_key=True)
    source_time_s: Mapped[int] = mapped_column(primary_key=True)
    error_code: Mapped[int] = mapped_column(primary_key=True)
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
