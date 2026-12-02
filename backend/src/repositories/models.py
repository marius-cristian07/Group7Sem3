from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, text, BigInteger, DateTime, ForeignKey, Index, UniqueConstraint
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


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(trim(email)) AND email <> ''", name="ck_normalized_email"),
        CheckConstraint("role IN ('manager','employee')", name="ck_user_role"),
        CheckConstraint("sit_mm >= 680 AND sit_mm < stand_mm AND stand_mm <= 1320 AND sit_limit_min > 0",
                        name="ck_preferences"),
    )
    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[str]
    sit_mm: Mapped[int] = mapped_column(server_default="720")
    stand_mm: Mapped[int] = mapped_column(server_default="1150")
    sit_limit_min: Mapped[int] = mapped_column(server_default="45")


class LoginSession(Base):
    __tablename__ = "login_sessions"
    session_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class PicoDevice(Base):
    __tablename__ = "pico_devices"
    device_id: Mapped[str] = mapped_column(primary_key=True)
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.desk_id"), unique=True)
    token_hash: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(Base):
    __tablename__ = "events"
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.desk_id"))
    group_id: Mapped[UUID]
    kind: Mapped[str]
    audience: Mapped[str]
    command_id: Mapped[UUID | None]
    reminder_id: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response: Mapped[str | None]
    response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConsolePresence(Base):
    __tablename__ = "console_presence"
    session_id: Mapped[UUID] = mapped_column(ForeignKey("login_sessions.session_id", ondelete="CASCADE"), primary_key=True)
    console_id: Mapped[UUID] = mapped_column(primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ConsoleReceipt(Base):
    __tablename__ = "console_receipts"
    event_id: Mapped[UUID] = mapped_column(ForeignKey("events.event_id"), primary_key=True)
    session_id: Mapped[UUID] = mapped_column(primary_key=True)
    console_id: Mapped[UUID] = mapped_column(primary_key=True)
    delivered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DeskClaim(Base):
    __tablename__ = "desk_claims"
    __table_args__ = (
        Index("uq_active_desk", "desk_id", unique=True, postgresql_where=text("released_at IS NULL")),
        Index("uq_active_user", "user_id", unique=True, postgresql_where=text("released_at IS NULL")),
    )
    claim_id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"))
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.desk_id"))
    claimed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    interpretation_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
