from sqlalchemy import delete, or_, select, update

from src.repositories.models import (CleaningRun, Desk, DeskClaim, DeskCommand, LoginSession, Notification, Schedule,
                                     User)

SKIPPED = {"intervening_change", "raise_not_completed", "missed_raise", "nonexistent_start", "manager_unavailable"}


async def current_operator(session, now):
    """The most recent sign-in, if it has not expired. There is no fallback to an older one."""
    return (await session.execute(select(LoginSession.id.label("session_id"), User.id.label("user_id"), User.role)
        .join(User, User.id == LoginSession.user_id)
        .where(LoginSession.is_operator, LoginSession.expires_at > now))).one_or_none()


async def superseded(session, raised, returning=None):
    """Has anything touched the desk since its raise settled? Then it is not returned: a later command, a claim
    change, a new generation, or activity, a fault or a lost connection after `settled_at`."""
    later = select(DeskCommand.id).where(DeskCommand.desk_id == raised.desk_id,
                                         DeskCommand.created_at > raised.created_at,
                                         DeskCommand.session_id.is_not(None))
    if returning is not None:
        later = later.where(DeskCommand.id != returning.id)
    if await session.scalar(later.limit(1)):
        return True
    current = await session.scalar(select(DeskClaim.id).where(
        DeskClaim.desk_id == raised.desk_id, DeskClaim.released_at.is_(None)))
    if current != raised.claim_id:
        return True
    changed = await session.scalar(select(DeskClaim.id).where(DeskClaim.desk_id == raised.desk_id,
        or_((DeskClaim.claimed_at >= raised.created_at) & DeskClaim.id.is_distinct_from(raised.claim_id),
            DeskClaim.released_at >= raised.created_at)).limit(1))
    if changed:
        return True
    desk = (await session.execute(select(Desk.generation, Desk.last_activity_at, Desk.last_fault_at,
                                         Desk.last_lost_at).where(Desk.id == raised.desk_id))).one()
    if desk.generation != raised.generation:
        return True
    # A stale gap alone does not count: the first reading after it is compared with the last one
    # before it, and the activation counter shows an unobserved out-and-back move.
    return any(stamp is not None and stamp > raised.settled_at
               for stamp in (desk.last_activity_at, desk.last_fault_at, desk.last_lost_at))


def leg_result(cmd):
    if cmd is None:
        return {"command_id": None, "state": "pending", "reason": None}
    if cmd.session_id is None:  # skipped or refused before a command could be made
        return {"command_id": None, "state": cmd.state, "reason": cmd.reason}
    return {"command_id": cmd.id, "state": cmd.state, "reason": cmd.reason,
            "accepted_mm": cmd.accepted_mm, "settled_at": cmd.settled_at}


class SchedulingQueries:
    def __init__(self, session):
        self.session = session

    async def get(self, model, key):
        return await self.session.get(model, key)

    async def add(self, row):
        self.session.add(row)
        await self.session.flush()

    async def delete_schedule(self, key):
        # Its runs stay in the history: they copied the heights they need when they started.
        await self.session.execute(update(CleaningRun).where(CleaningRun.schedule_id == key).values(schedule_id=None))
        await self.session.execute(delete(Schedule).where(Schedule.id == key))

    async def schedules(self):
        return list(await self.session.scalars(select(Schedule).order_by(Schedule.next_start_at)))

    async def due_schedules(self, now):
        return list(await self.session.scalars(select(Schedule).where(
            Schedule.active, Schedule.next_start_at <= now).order_by(Schedule.next_start_at)))

    async def due_returns(self, now):
        return list(await self.session.scalars(select(CleaningRun).where(
            CleaningRun.return_pending, CleaningRun.return_at <= now).order_by(CleaningRun.return_at)))

    async def recent(self):
        return list(await self.session.scalars(select(CleaningRun).order_by(CleaningRun.start_at.desc()).limit(50)))

    async def replay(self, actor, key):
        return await self.session.scalar(select(CleaningRun).where(CleaningRun.actor_id == actor,
                                                                   CleaningRun.request_id == key))

    async def desks(self, desk_ids=None):
        query = select(Desk.id).order_by(Desk.id)
        if desk_ids is not None:
            query = query.where(Desk.id.in_(desk_ids))
        return list(await self.session.scalars(query))

    async def run_desks(self, run_id):
        """The desks in a run: every one has a raise command, even if it was skipped."""
        return list(await self.session.scalars(select(DeskCommand.desk_id).where(
            DeskCommand.run_id == run_id, DeskCommand.leg == "raise").order_by(DeskCommand.desk_id)))

    async def leg_command(self, run_id, leg, desk_id):
        return await self.session.scalar(select(DeskCommand).where(
            DeskCommand.run_id == run_id, DeskCommand.leg == leg, DeskCommand.desk_id == desk_id))

    async def leg_commands(self, run_id, leg):
        return list(await self.session.scalars(select(DeskCommand).where(
            DeskCommand.run_id == run_id, DeskCommand.leg == leg).order_by(DeskCommand.desk_id).with_for_update()))

    async def members(self, run_id, leg):
        """The commands that were part of the leg's warning."""
        return [cmd for cmd in await self.leg_commands(run_id, leg) if cmd.warned_at is not None]

    async def detail(self, run):
        rows = []
        for desk_id in await self.run_desks(run.id):
            row = {"desk_id": desk_id}
            for leg in ("raise", "return"):
                row[leg] = leg_result(await self.leg_command(run.id, leg, desk_id))
            rows.append(row)
        warnings = await self.session.scalars(select(Notification).where(Notification.run_id == run.id))
        return dict(run_id=run.id, start_at=run.start_at, return_at=run.return_at, reason=run.reason,
                    settings=dict(raise_mm=run.raise_mm, return_mm=run.return_mm), desks=rows,
                    operations={w.leg: w.id for w in warnings})
