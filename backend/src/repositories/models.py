from datetime import datetime
from uuid import UUID

from sqlalchemy import ForeignKeyConstraint, CheckConstraint, text, BigInteger, DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


# Mirrors migration 008; names and expressions must match it.
STATES = "'warning','countdown','dispatch_reserved','moving','uncertain','completed','blocked','no_op','cancelled','failed','reviewed'"
CONTINUITY = "'unknown','fresh','stale','offline'"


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
    read_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    prior_stationary_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("x", "y", name="uq_desks_grid"),
        CheckConstraint(f"continuity IN ({CONTINUITY})", name="ck_desks_continuity"),
        CheckConstraint("baseline_posture IN ('seated','standing')", name="ck_desks_baseline_posture"),
        CheckConstraint("min_mm > 0", name="ck_desks_min_mm"),
        CheckConstraint("max_mm > min_mm", name="ck_desks_max_mm"),
    )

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
    __table_args__ = (
        Index("ix_desk_readings_desk_time", "desk_id", "observed_at"),
        CheckConstraint(f"continuity IN ({CONTINUITY})", name="ck_desk_readings_continuity"),
        CheckConstraint("baseline_posture IN ('seated','standing')", name="ck_desk_readings_baseline_posture"),
    )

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
    lease_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    device_id: Mapped[str] = mapped_column(primary_key=True)
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.desk_id"), unique=True)
    token_hash: Mapped[str] = mapped_column(unique=True)
    kind: Mapped[str]
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Event(Base):
    operation_id: Mapped[UUID | None] = mapped_column(ForeignKey("warning_operations.id"))
    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_audience_expiry", "audience", "expires_at"),
        CheckConstraint("kind IN ('movement_warning','sitting_reminder','diagnostic_warning','diagnostic_nudge')",
                        name="ck_events_kind"),
        CheckConstraint("response IN ('cancel','acknowledge','snooze','expired')", name="ck_events_response"),
    )
    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.desk_id"))
    group_id: Mapped[UUID]
    kind: Mapped[str]
    audience: Mapped[str]
    command_id: Mapped[UUID | None] = mapped_column(ForeignKey("desk_commands.command_id"))
    reminder_id: Mapped[UUID | None] = mapped_column(ForeignKey("reminders.reminder_id"), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response: Mapped[str | None]
    response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ConsolePresence(Base):
    __tablename__ = "console_presence"
    lease_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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


class SittingEpisode(Base):
    __tablename__ = "sitting_episodes"
    __table_args__ = (
        Index("uq_open_episode", "claim_id", unique=True, postgresql_where=text("ended_at IS NULL")),
        UniqueConstraint("episode_id", "claim_id", name="uq_episode_claim"),
        CheckConstraint("end_reason IN ('standing','moving','error','unknown','stale','offline',"
                        "'preferences_changed','released')", name="ck_sitting_episodes_end_reason"),
    )
    episode_id: Mapped[UUID] = mapped_column(primary_key=True)
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("desk_claims.claim_id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_valid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None]


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (
        ForeignKeyConstraint(["episode_id", "claim_id"], ["sitting_episodes.episode_id", "sitting_episodes.claim_id"]),
        UniqueConstraint("episode_id", "seq", name="uq_reminder_sequence"),
        CheckConstraint("response IN ('acknowledge','snooze','expired')", name="ck_reminders_response"),
    )
    reminder_id: Mapped[UUID] = mapped_column(primary_key=True)
    episode_id: Mapped[UUID]
    claim_id: Mapped[UUID]
    seq: Mapped[int]
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    response: Mapped[str | None]
    response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class DeskCommand(Base):
    operation_id: Mapped[UUID | None] = mapped_column(ForeignKey("warning_operations.id"))
    operator_session: Mapped[UUID | None]
    __tablename__ = "desk_commands"
    __table_args__ = (
        UniqueConstraint("actor_id", "client_request_id", name="uq_command_request"),
        Index("uq_command_active_desk", "desk_id", unique=True, postgresql_where=text(
            "state IN ('warning','countdown','dispatch_reserved','moving','uncertain')")),
        CheckConstraint(f"state IN ({STATES})", name="ck_desk_commands_state"),
        CheckConstraint("source IN ('manager','personal')", name="ck_desk_commands_source"),
        CheckConstraint("target_mm > 0", name="ck_desk_commands_target_mm"),
    )
    command_id: Mapped[UUID] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"))
    client_request_id: Mapped[UUID]
    fingerprint: Mapped[str]
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.desk_id"))
    device_id: Mapped[str | None] = mapped_column(ForeignKey("pico_devices.device_id"))
    claim_id: Mapped[UUID | None] = mapped_column(ForeignKey("desk_claims.claim_id"))
    source: Mapped[str]
    target_mm: Mapped[int]
    generation: Mapped[int]
    state: Mapped[str]
    reason: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    warned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reserved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_mm: Mapped[int | None]
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pico_event_id: Mapped[UUID | None] = mapped_column(ForeignKey("events.event_id", use_alter=True, name="fk_cmd_pico_event", deferrable=True, initially="DEFERRED"))
    dashboard_event_id: Mapped[UUID | None] = mapped_column(ForeignKey("events.event_id", use_alter=True, name="fk_cmd_dashboard_event", deferrable=True, initially="DEFERRED"))
    pico_receipt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dashboard_receipt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    console_session: Mapped[UUID | None]
    console_id: Mapped[UUID | None]
    stable_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stable_mm: Mapped[int | None]


class CommandTransition(Base):
    __tablename__ = "command_history"
    __table_args__ = (CheckConstraint(f"state IN ({STATES})", name="ck_command_history_state"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    command_id: Mapped[UUID] = mapped_column(ForeignKey("desk_commands.command_id"), index=True)
    state: Mapped[str]
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None]
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.user_id"))
    note: Mapped[str | None]
    observed_mm: Mapped[int | None]
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
