from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint, select, text, or_
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.repositories.models import Base, Desk, DeskClaim, DeskCommand, DeskReading, LoginSession, User


class Schedule(Base):
    __tablename__ = "schedules"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    creator: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"))
    settings: Mapped[dict] = mapped_column(JSONB)
    next_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CleaningRun(Base):
    __tablename__ = "cleaning_runs"
    __table_args__ = (UniqueConstraint("schedule_id","scheduled_at"), UniqueConstraint("actor","request_id"))
    id: Mapped[UUID] = mapped_column(primary_key=True)
    schedule_id: Mapped[UUID | None] = mapped_column(ForeignKey("schedules.id"))
    actor: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"))
    request_id: Mapped[UUID | None]
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    return_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    settings: Mapped[dict] = mapped_column(JSONB)
    reason: Mapped[str | None]
    return_pending: Mapped[bool]


class Operation(Base):
    __tablename__ = "warning_operations"
    __table_args__ = (UniqueConstraint("run_id","leg"),
                      CheckConstraint("leg IN ('raise','return')", name="ck_warning_operations_leg"),
                      CheckConstraint("target_mm > 0", name="ck_warning_operations_target_mm"))
    id: Mapped[UUID] = mapped_column(primary_key=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("cleaning_runs.id"))
    leg: Mapped[str]
    actor: Mapped[UUID] = mapped_column(ForeignKey("users.user_id"))
    session_id: Mapped[UUID | None]
    device_id: Mapped[str | None] = mapped_column(ForeignKey("pico_devices.device_id"))
    target_mm: Mapped[int]


class RunDesk(Base):
    __tablename__ = "run_desks"
    run_id: Mapped[UUID] = mapped_column(ForeignKey("cleaning_runs.id"), primary_key=True)
    desk_id: Mapped[str] = mapped_column(ForeignKey("desks.desk_id"), primary_key=True)
    raise_id: Mapped[UUID | None] = mapped_column(ForeignKey("desk_commands.command_id"),unique=True)
    return_id: Mapped[UUID | None] = mapped_column(ForeignKey("desk_commands.command_id"),unique=True)
    raise_reason: Mapped[str | None]
    return_reason: Mapped[str | None]
    claim_id: Mapped[UUID | None]


class Operator(Base):
    __tablename__ = "active_operator"
    id: Mapped[int] = mapped_column(primary_key=True,autoincrement=False)
    session_id: Mapped[UUID | None]


async def serialize(session):
    # The single demonstration board is shared by all authenticated operators.
    await session.execute(text("SELECT pg_advisory_xact_lock(7817007)"))


async def current_operator(session, now):
    return (await session.execute(select(LoginSession.session_id,User.user_id,User.role)
        .select_from(Operator).join(LoginSession,LoginSession.session_id == Operator.session_id)
        .join(User,User.user_id == LoginSession.user_id).where(LoginSession.expires_at > now))).one_or_none()


async def members(session, operation):
    return list(await session.scalars(select(DeskCommand).where(DeskCommand.operation_id == operation)
                                     .order_by(DeskCommand.desk_id).with_for_update()))


async def scoped_desks(session, scope):
    query = select(Desk.desk_id).order_by(Desk.desk_id)
    if "desk_ids" in scope:
        query = query.where(Desk.desk_id.in_(scope["desk_ids"]))
    elif "zone" in scope:
        query = query.where(Desk.zone == scope["zone"])
    return list(await session.scalars(query))


async def superseded(session, cmd, run_desk):
    subsequent = select(DeskCommand.command_id).where(
        DeskCommand.desk_id == cmd.desk_id, DeskCommand.created_at > cmd.created_at)
    if run_desk.return_id:
        subsequent = subsequent.where(DeskCommand.command_id != run_desk.return_id)
    later = await session.scalar(subsequent.limit(1))
    current = await session.scalar(select(DeskClaim.claim_id).where(
        DeskClaim.desk_id == cmd.desk_id, DeskClaim.released_at.is_(None)))
    if current != run_desk.claim_id:
        return True
    changed = await session.scalar(select(DeskClaim.claim_id).where(DeskClaim.desk_id == cmd.desk_id,
        or_((DeskClaim.claimed_at >= cmd.created_at) & DeskClaim.claim_id.is_distinct_from(run_desk.claim_id),
            DeskClaim.released_at >= cmd.created_at)).limit(1))
    if later or changed:
        return True
    reading = DeskReading
    baseline = (await session.execute(select(reading.activations, reading.sit_stand_count).where(
        reading.desk_id == cmd.desk_id, reading.generation == cmd.generation,
        reading.continuity == "fresh", reading.height_mm == cmd.accepted_mm, reading.speed_mm_s == 0,
        reading.observed_at <= cmd.settled_at).order_by(reading.observed_at.desc(), reading.id.desc()).limit(1))).first()
    if baseline is None or None in baseline:
        return True
    # A stale marker has no sensor values. After restart the simulator's monotonic
    # activation counter distinguishes an idle desk from an unobserved out-and-back move.
    changed_sample = or_(
        reading.height_mm.is_distinct_from(cmd.accepted_mm), reading.speed_mm_s.is_distinct_from(0),
        reading.activations.is_distinct_from(baseline.activations),
        reading.sit_stand_count.is_distinct_from(baseline.sit_stand_count),
        reading.anti_collision, reading.position_lost, reading.overload_up, reading.overload_down,
        reading.source_status.is_distinct_from("Normal"))
    observation = await session.scalar(select(reading.id).where(
        reading.desk_id == cmd.desk_id, reading.observed_at > cmd.settled_at,
        or_(reading.generation != cmd.generation, reading.continuity.not_in(("fresh", "stale")),
            (reading.continuity == "fresh") & changed_sample)).limit(1))
    return observation is not None


class SchedulingQueries:
    def __init__(self, session):
        self.session = session

    async def get(self, model, key):
        return await self.session.get(model,key)

    async def add(self,row):
        self.session.add(row)
        await self.session.flush()

    async def command(self,key):
        return await self.get(DeskCommand,key) if key else None

    async def schedules(self):
        return list(await self.session.scalars(select(Schedule).order_by(Schedule.next_start)))

    async def due_schedules(self, now):
        return [s for s in await self.schedules() if s.settings["active"] and s.next_start <= now]

    async def due_returns(self, now):
        return list(await self.session.scalars(select(CleaningRun).where(
            CleaningRun.return_pending,CleaningRun.return_at <= now).order_by(CleaningRun.return_at)))

    async def recent(self):
        return list(await self.session.scalars(select(CleaningRun).order_by(CleaningRun.start_at.desc()).limit(50)))

    async def replay(self,actor,key):
        return await self.session.scalar(select(CleaningRun).where(CleaningRun.actor==actor,CleaningRun.request_id==key))

    async def targets(self,key):
        return list(await self.session.scalars(select(RunDesk).where(RunDesk.run_id==key).order_by(RunDesk.desk_id)))

    async def scope(self,scope):
        return await scoped_desks(self.session,scope)

    async def changed(self,raised,target):
        return await superseded(self.session,raised,target)

    async def operator(self,now):
        return await current_operator(self.session,now)

    async def members(self,op):
        return await members(self.session,op)

    async def warn(self,op,desk,ids,now,expires):
        from src.repositories.models import Event
        for audience,eid in zip(("pico","dashboard"),ids):
            self.session.add(Event(event_id=eid,operation_id=op.id,group_id=op.id,desk_id=desk,
                kind="movement_warning",audience=audience,created_at=now,expires_at=expires))

    async def detail(self,run):
        rows = []
        ops = list(await self.session.scalars(select(Operation).where(Operation.run_id==run.id)))
        for member in await self.targets(run.id):
            row = {"desk_id":member.desk_id}
            for leg in ("raise","return"):
                cmd = await self.command(getattr(member,leg+"_id"))
                reason = getattr(member, leg + "_reason")
                missing_state = "pending"
                if reason:
                    skipped = {"intervening_change", "raise_not_completed", "missed_raise",
                               "nonexistent_start", "manager_unavailable"}
                    missing_state = "skipped" if reason in skipped else "blocked"
                row[leg] = ({"command_id":cmd.command_id,"state":cmd.state,"reason":cmd.reason,
                             "accepted_mm":cmd.accepted_mm,"settled_at":cmd.settled_at} if cmd else
                            {"command_id":None, "state":missing_state, "reason":reason})
            rows.append(row)
        return dict(run_id=run.id,start_at=run.start_at,return_at=run.return_at,reason=run.reason,
            settings=run.settings,desks=rows,operations={o.leg:o.id for o in ops})
