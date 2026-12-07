from datetime import datetime
from uuid import UUID

from sqlalchemy import (ARRAY, BigInteger, CheckConstraint, DateTime, ForeignKey, Index, SmallInteger,
                        UniqueConstraint, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# every time is stored with its time zone
Stamp = DateTime(timezone=True)
# all states a desk move can be in
# the active ones still hold the desk so no second move can start
COMMAND_STATES = ("warning", "countdown", "dispatch_reserved", "moving", "uncertain", "completed",
                  "failed", "cancelled", "blocked", "no_op", "reviewed", "skipped")
ACTIVE_STATES = ("warning", "countdown", "dispatch_reserved", "moving", "uncertain")


# builds a check that a column holds one of the given words
def one_of(column, values):
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    pass


# one desk with its place on the floor plan and its latest reading
class Desk(Base):
    __tablename__ = "desks"
    __table_args__ = (
        UniqueConstraint("x", "y", name="uq_desks_grid"),
        CheckConstraint(one_of("continuity", ("unknown", "fresh", "stale", "offline")), name="ck_desks_continuity"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    x: Mapped[int]
    y: Mapped[int]
    min_mm: Mapped[int]
    max_mm: Mapped[int]
    height_mm: Mapped[int | None]
    speed_mm_s: Mapped[int | None]
    source_status: Mapped[str | None]
    position_lost: Mapped[bool | None]
    overload_up: Mapped[bool | None]
    overload_down: Mapped[bool | None]
    anti_collision: Mapped[bool | None]
    activations: Mapped[int | None]
    sit_stand_count: Mapped[int | None]
    # goes up when the desk counters drop which means the simulator was reset
    generation: Mapped[int]
    # fresh stale offline or unknown depending on how recently the desk answered
    continuity: Mapped[str]
    last_seen_at: Mapped[datetime | None] = mapped_column(Stamp)
    read_started_at: Mapped[datetime | None] = mapped_column(Stamp)
    prior_stationary_at: Mapped[datetime | None] = mapped_column(Stamp)
    # when the desk last moved failed or had a gap
    # used to tell if a cleaning return would undo someone elses change
    last_activity_at: Mapped[datetime | None] = mapped_column(Stamp)
    last_fault_at: Mapped[datetime | None] = mapped_column(Stamp)
    last_gap_at: Mapped[datetime | None] = mapped_column(Stamp)
    last_lost_at: Mapped[datetime | None] = mapped_column(Stamp)


# each error a desk reported stored once even if it is read many times
class DeskError(Base):
    __tablename__ = "desk_errors"
    __table_args__ = (Index("ix_desk_errors_observed", "first_observed_at"),)
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.id"), primary_key=True)
    generation: Mapped[int] = mapped_column(primary_key=True)
    source_time_s: Mapped[int] = mapped_column(primary_key=True)
    error_code: Mapped[int] = mapped_column(primary_key=True)
    first_observed_at: Mapped[datetime] = mapped_column(Stamp)


# an account with a plain text password and its sit and stand settings
class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("email = lower(trim(email)) AND email <> ''", name="ck_users_email"),
        CheckConstraint(one_of("role", ("manager", "employee")), name="ck_users_role"),
        CheckConstraint("sit_mm >= 680 AND sit_mm < stand_mm AND stand_mm <= 1320 AND sit_limit_min > 0",
                        name="ck_users_preferences"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password: Mapped[str]
    role: Mapped[str]
    sit_mm: Mapped[int] = mapped_column(server_default="720")
    stand_mm: Mapped[int] = mapped_column(server_default="1150")
    sit_limit_min: Mapped[int] = mapped_column(server_default="45")


# a signed in browser
# the newest sign in is the operator who answers the shared pico
class LoginSession(Base):
    __tablename__ = "login_sessions"
    __table_args__ = (
        Index("uq_login_sessions_operator", "is_operator", unique=True, postgresql_where=text("is_operator")),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(Stamp, index=True)
    is_operator: Mapped[bool] = mapped_column(server_default=text("false"))


# a person using a desk
# a desk and a person can each have only one open claim
class DeskClaim(Base):
    __tablename__ = "desk_claims"
    __table_args__ = (
        Index("uq_active_desk", "desk_id", unique=True, postgresql_where=text("released_at IS NULL")),
        Index("uq_active_user", "user_id", unique=True, postgresql_where=text("released_at IS NULL")),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.id"))
    claimed_at: Mapped[datetime] = mapped_column(Stamp)
    # sitting time only counts from here so new settings start a fresh count
    interpretation_started_at: Mapped[datetime] = mapped_column(Stamp)
    released_at: Mapped[datetime | None] = mapped_column(Stamp)


# one stretch of sitting at a claimed desk used for reminders
class SittingEpisode(Base):
    __tablename__ = "sitting_episodes"
    __table_args__ = (
        Index("uq_open_episode", "claim_id", unique=True, postgresql_where=text("ended_at IS NULL")),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    claim_id: Mapped[UUID] = mapped_column(ForeignKey("desk_claims.id"))
    started_at: Mapped[datetime] = mapped_column(Stamp)
    last_valid_at: Mapped[datetime] = mapped_column(Stamp)
    ended_at: Mapped[datetime | None] = mapped_column(Stamp)
    end_reason: Mapped[str | None]


# a weekly cleaning window in copenhagen time
class Schedule(Base):
    __tablename__ = "schedules"
    __table_args__ = (
        CheckConstraint("raise_mm BETWEEN 680 AND 1320 AND return_mm BETWEEN 680 AND 1320 AND return_mm < raise_mm",
                        name="ck_schedules_heights"),
        CheckConstraint("start_local <> end_local", name="ck_schedules_times"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    creator_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    weekdays: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    start_local: Mapped[str]
    end_local: Mapped[str]
    raise_mm: Mapped[int]
    return_mm: Mapped[int]
    active: Mapped[bool]
    next_start_at: Mapped[datetime] = mapped_column(Stamp)


# one cleaning or group move with its raise and optional return
class CleaningRun(Base):
    __tablename__ = "cleaning_runs"
    __table_args__ = (UniqueConstraint("schedule_id", "scheduled_at"), UniqueConstraint("actor_id", "request_id"))
    id: Mapped[UUID] = mapped_column(primary_key=True)
    schedule_id: Mapped[UUID | None] = mapped_column(ForeignKey("schedules.id"))
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    request_id: Mapped[UUID | None]
    scheduled_at: Mapped[datetime | None] = mapped_column(Stamp)
    start_at: Mapped[datetime] = mapped_column(Stamp)
    return_at: Mapped[datetime | None] = mapped_column(Stamp)
    raise_mm: Mapped[int]
    return_mm: Mapped[int | None]
    reason: Mapped[str | None]
    return_pending: Mapped[bool]


# one move of one desk from warning to its final result
# the partial index allows only one active move per desk
class DeskCommand(Base):
    __tablename__ = "desk_commands"
    __table_args__ = (
        UniqueConstraint("actor_id", "client_request_id", name="uq_command_request"),
        Index("uq_command_active_desk", "desk_id", unique=True,
              postgresql_where=text(one_of("state", ACTIVE_STATES))),
        Index("ix_desk_commands_run", "run_id"),
        CheckConstraint(one_of("state", COMMAND_STATES), name="ck_desk_commands_state"),
        CheckConstraint(one_of("source", ("personal", "manager")), name="ck_desk_commands_source"),
        CheckConstraint(one_of("leg", ("raise", "return")), name="ck_desk_commands_leg"),
        CheckConstraint("(run_id IS NULL) = (leg IS NULL)", name="ck_desk_commands_run_leg"),
        CheckConstraint("session_id IS NOT NULL OR (run_id IS NOT NULL AND state IN ('skipped', 'blocked'))",
                        name="ck_desk_commands_session"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    actor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    session_id: Mapped[UUID | None]
    client_request_id: Mapped[UUID]
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.id"))
    claim_id: Mapped[UUID | None] = mapped_column(ForeignKey("desk_claims.id"))
    run_id: Mapped[UUID | None] = mapped_column(ForeignKey("cleaning_runs.id"))
    leg: Mapped[str | None]
    source: Mapped[str]
    target_mm: Mapped[int]
    generation: Mapped[int]
    state: Mapped[str]
    reason: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(Stamp)
    updated_at: Mapped[datetime] = mapped_column(Stamp)
    warned_at: Mapped[datetime | None] = mapped_column(Stamp)
    cancel_until: Mapped[datetime | None] = mapped_column(Stamp)
    reserved_at: Mapped[datetime | None] = mapped_column(Stamp)
    accepted_at: Mapped[datetime | None] = mapped_column(Stamp)
    accepted_mm: Mapped[int | None]
    settled_at: Mapped[datetime | None] = mapped_column(Stamp)
    reviewer_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    review_note: Mapped[str | None]


# every state a move went through and when
class CommandTransition(Base):
    __tablename__ = "command_history"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    command_id: Mapped[UUID] = mapped_column(ForeignKey("desk_commands.id"), index=True)
    state: Mapped[str]
    at: Mapped[datetime] = mapped_column(Stamp)
    reason: Mapped[str | None]


# a movement warning or sitting reminder shown on the pico and dashboard
# each belongs to exactly one move cleaning leg or sitting episode
class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("episode_id", "seq", name="uq_notifications_reminder"),
        UniqueConstraint("run_id", "leg", name="uq_notifications_leg"),
        UniqueConstraint("command_id", name="uq_notifications_command"),
        CheckConstraint(one_of("kind", ("movement_warning", "sitting_reminder")), name="ck_notifications_kind"),
        CheckConstraint(one_of("response", ("cancel", "acknowledge", "snooze", "expired")),
                        name="ck_notifications_response"),
        CheckConstraint(one_of("leg", ("raise", "return")), name="ck_notifications_leg"),
        CheckConstraint("(command_id IS NOT NULL)::int + (run_id IS NOT NULL)::int + (episode_id IS NOT NULL)::int = 1",
                        name="ck_notifications_one_subject"),
        CheckConstraint("(run_id IS NULL) = (leg IS NULL) AND (episode_id IS NULL) = (seq IS NULL)",
                        name="ck_notifications_subject_parts"),
        CheckConstraint("(kind = 'sitting_reminder') = (episode_id IS NOT NULL)", name="ck_notifications_kind_subject"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    kind: Mapped[str]
    command_id: Mapped[UUID | None] = mapped_column(ForeignKey("desk_commands.id"))
    run_id: Mapped[UUID | None] = mapped_column(ForeignKey("cleaning_runs.id"))
    leg: Mapped[str | None]
    episode_id: Mapped[UUID | None] = mapped_column(ForeignKey("sitting_episodes.id"))
    seq: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(Stamp)
    expires_at: Mapped[datetime] = mapped_column(Stamp, index=True)
    pico_delivered_at: Mapped[datetime | None] = mapped_column(Stamp)
    dashboard_delivered_at: Mapped[datetime | None] = mapped_column(Stamp)
    response: Mapped[str | None]
    response_at: Mapped[datetime | None] = mapped_column(Stamp)
