import asyncio
from datetime import UTC, datetime, timedelta
import logging
from uuid import uuid4

from src.config import PicoSettings
from src.integrations.wifi2ble_client import IntegrationError
from src.repositories.desks import StorageError
from src.services.accounts import AccountError, Accounts
from src.services.ergonomics import FRESH_FOR, classify
from src.services.presence import Presence

# the pico and dashboard have thirty seconds to show a warning
# then people get ten seconds to cancel and the desk thirty five to arrive
RECEIPT_LIMIT = timedelta(seconds=30)
COUNTDOWN = timedelta(seconds=10)
SETTLE_LIMIT = timedelta(seconds=35)
BEFORE_SEND = ("warning", "countdown")
STATIONARY = ("seated", "standing")
# desk stamps that mean something happened to the desk
EVIDENCE = ("last_activity_at", "last_fault_at", "last_gap_at")


# stops the request with an error code and a readable message made from it
def deny(status, code):
    raise AccountError(status, code, code.replace("_", " ").capitalize())


def recent(stamp, now, limit):
    return stamp is not None and timedelta(0) <= now - stamp < limit


# the desk state now treating an old reading as stale
def posture(desk, now):
    if desk["continuity"] != "fresh":
        return desk["continuity"]
    if not recent(desk["last_seen_at"], now, FRESH_FOR):
        return "stale"
    return classify(desk, "fresh")


# true if the desk moved failed or lost track after the given time
def disturbed_since(desk, moment):
    return any(desk[key] is not None and desk[key] > moment for key in EVIDENCE)


def fault_reason(desk):
    return "observed_collision" if desk["source_status"] == "Collision" or desk["anti_collision"] else "observed_fault"


# the move as the api returns it including when each screen showed the warning
def public(cmd, warning=None):
    fields = ("desk_id", "target_mm", "accepted_mm", "source", "state", "reason", "created_at", "updated_at",
              "warned_at", "cancel_until", "reserved_at", "accepted_at", "settled_at")
    return {"command_id": cmd.id, **{f: getattr(cmd, f) for f in fields},
            "pico_receipt_at": warning.pico_delivered_at if warning else None,
            "dashboard_receipt_at": warning.dashboard_delivered_at if warning else None}


# which state a move may go to next
# anything not listed here is refused
TRANSITIONS = {
    "warning": {"countdown", "cancelled", "blocked"},
    "countdown": {"dispatch_reserved", "cancelled", "blocked", "no_op"},
    "dispatch_reserved": {"moving", "uncertain", "blocked", "no_op"},
    "moving": {"completed", "failed", "uncertain"},
    "uncertain": {"reviewed"},
}


async def transition(db, cmd, state, now, reason=None):
    if state not in TRANSITIONS.get(cmd.state, ()):
        raise RuntimeError(f"Command {cmd.id} cannot go from {cmd.state} to {state}")
    cmd.state, cmd.reason, cmd.updated_at = state, reason, now
    db.record(cmd)
    if state not in BEFORE_SEND:
        await db.close_warnings(cmd, now)


# a move can only be cancelled before it is sent to the desk
async def cancel_locked(db, cmd, now, reason):
    if cmd.state == "cancelled":
        return
    if cmd.state not in BEFORE_SEND:
        deny(409, "too_late_to_cancel" if cmd.reserved_at else "command_closed")
    await transition(db, cmd, "cancelled", now, reason)


# records that the pico or dashboard showed the warning
# once both have shown it the ten second countdown starts
async def command_receipt(db, cmd, warning, now, actor, cid, presence):
    if cmd.state not in BEFORE_SEND:
        deny(409, "command_closed")
    if cmd.state == "warning" and now >= cmd.warned_at + RECEIPT_LIMIT:
        deny(409, "receipt_timeout")
    if actor:
        warning.dashboard_delivered_at = warning.dashboard_delivered_at or now
        presence.confirm(cmd.id, actor.session_id, cid)
    else:
        warning.pico_delivered_at = warning.pico_delivered_at or now
    if cmd.state == "warning" and warning.pico_delivered_at and warning.dashboard_delivered_at:
        cmd.cancel_until = max(warning.pico_delivered_at, warning.dashboard_delivered_at) + COUNTDOWN
        await transition(db, cmd, "countdown", now)


# runs every desk move as a small state machine
# warning then countdown then sending then moving then a final result
class DeskControl:
    def __init__(self, repository, adapter, clock=lambda: datetime.now(UTC), presence=None, pico=None):
        self.repository = repository
        self.adapter = adapter
        self.clock = clock
        self.presence = presence or Presence()
        self.pico = pico or PicoSettings("physical", None, None)

    def device_lease(self):
        return self.presence.device(self.pico.device_id) if self.pico.configured else None

    async def create(self, actor, key, target, request_id):
        async with self.repository.transaction() as db:
            return await self.create_locked(db, actor, key, target, request_id)

    # checks who may move the desk and if it is safe then creates the move
    # the same request id returns the same move instead of a new one
    async def create_locked(self, db, actor, key, target, request_id, run=None, leg=None):
        role = await db.actor_lock(actor.user_id)
        cmd = await db.replay(actor.user_id, request_id)
        if cmd:
            if (cmd.desk_id, cmd.target_mm) != (key, target):
                deny(409, "request_id_conflict")
            return public(cmd, await db.warning(cmd))
        if not await db.operator_valid(actor.session_id, self.clock()):
            deny(409, 'active_user_changed')
        desk = await db.desk(key)
        if not desk:
            deny(404, "unknown_desk")
        claim = await db.claim(key)
        if run and role != "manager":
            deny(403, "manager_required")
        if role != "manager" and (not claim or claim.user_id != actor.user_id):
            deny(403, "claim_required")
        if type(target) is not int or not desk["min_mm"] <= target <= desk["max_mm"]:
            deny(422, "target_out_of_range")
        if await db.active_ids(key):
            deny(409, "desk_has_active_command")
        lease = self.device_lease()
        now = self.clock()
        status = posture(desk, now)
        state, reason = "warning", None
        # a desk that is moving faulty or not answering is never moved
        if status not in STATIONARY:
            state, reason = "blocked", status
        elif target == desk["height_mm"]:
            state, reason = "no_op", "already_at_target"
        elif lease is None or not lease.live(now):
            state, reason = "blocked", "device_offline_or_unmapped"
        elif not run and await db.device_busy():
            deny(409, "warning_device_busy")
        cmd = await db.add(dict(id=uuid4(), actor_id=actor.user_id, session_id=actor.session_id,
            client_request_id=request_id, desk_id=key, claim_id=claim.id if claim else None,
            run_id=run.id if run else None, leg=leg, source="manager" if role == "manager" else "personal",
            generation=desk["generation"], state=state, reason=reason, created_at=now, updated_at=now,
            target_mm=target))
        if state == "warning":
            cmd.warned_at = now
            if not run:
                db.warn(cmd, now + RECEIPT_LIMIT + COUNTDOWN + FRESH_FOR)
        db.record(cmd)
        return public(cmd, await db.warning(cmd))

    # employees can only see and cancel moves on the desk they hold
    async def _authorized(self, db, actor, key):
        cmd = await db.lock(key)
        if not cmd:
            deny(404, "unknown_command")
        if actor.role != "manager":
            await db.desk(cmd.desk_id)
            claim = await db.claim(cmd.desk_id)
            if not claim or claim.user_id != actor.user_id:
                deny(403, "claim_required")
        return cmd

    async def read(self, actor, key):
        async with self.repository.transaction() as db:
            cmd = await self._authorized(db, actor, key)
            desk = await db.desk(cmd.desk_id)
            uncertain = cmd.state == "uncertain"
            return public(cmd, await db.warning(cmd)) | {
                "history": [dict(row) for row in await db.history(key)],
                "observed_mm": desk["height_mm"], "observed_at": desk["last_seen_at"],
                "observed_status": posture(desk, self.clock()),
                "stable_since": desk["prior_stationary_at"] if uncertain else None,
                "stable_mm": desk["height_mm"] if uncertain and desk["prior_stationary_at"] else None}

    async def cancel(self, actor, key):
        async with self.repository.transaction() as db:
            cmd = await self._authorized(db, actor, key)
            if not await db.operator_valid(actor.session_id, self.clock()):
                deny(409, "active_user_changed")
            if cmd.run_id:
                Accounts.require_manager(actor)
            await cancel_locked(db, cmd, self.clock(), "browser_cancel")
            return public(cmd, await db.warning(cmd))

    # true when the desk has stood still at one height for two readings after the move
    @staticmethod
    def _stable(cmd, desk, now):
        previous = desk["prior_stationary_at"]
        return (posture(desk, now) in STATIONARY and recent(previous, now, FRESH_FOR)
                and cmd.updated_at < previous < desk["last_seen_at"])

    # a manager closes an uncertain move after checking the desk stands still
    async def reconcile(self, actor, key, note):
        Accounts.require_manager(actor)
        if not note.strip():
            deny(422, "review_note_required")
        async with self.repository.transaction() as db:
            cmd = await self._authorized(db, actor, key)
            if cmd.state != "uncertain":
                deny(409, "command_not_uncertain")
            desk = await db.desk(cmd.desk_id)
            now = self.clock()
            if not self._stable(cmd, desk, now):
                deny(409, "two_stationary_observations_required")
            cmd.reviewer_id, cmd.review_note = actor.user_id, note.strip()
            await transition(db, cmd, "reviewed", now, "manager_reconciled")
            return public(cmd, await db.warning(cmd))

    # the safety checks run again just before sending
    # returns why the move must stop or nothing when it may go on
    async def _interlock(self, db, cmd, desk):
        if not await db.operator_valid(cmd.session_id, self.clock()):
            return "active_user_changed"
        if cmd.run_id:
            invalid = await db.operation_interruption(cmd, self.clock())
            if invalid:
                return invalid
        role = await db.actor_role(cmd.actor_id)
        claim = await db.claim(cmd.desk_id)
        warning = await db.warning(cmd)
        confirmer = self.presence.confirmer(cmd.id)
        console_session = confirmer and await db.console_session_valid(confirmer[0], self.clock(), cmd.actor_id)
        lease = self.device_lease()
        now = self.clock()
        status = posture(desk, now)
        if status not in STATIONARY:
            return status
        if desk["generation"] != cmd.generation or disturbed_since(desk, cmd.created_at):
            return "telemetry_interrupted"
        if not desk["min_mm"] <= cmd.target_mm <= desk["max_mm"]:
            return "target_out_of_range"
        if cmd.source == "personal" and (not claim or claim.id != cmd.claim_id or claim.user_id != cmd.actor_id):
            return "claim_changed"
        if cmd.source == "manager" and role != "manager":
            return "role_changed"
        if lease is None or not lease.live(now):
            return "device_offline"
        pico_receipt = warning.pico_delivered_at if warning else None
        dashboard_receipt = warning.dashboard_delivered_at if warning else None
        if pico_receipt and not lease.unbroken_since(pico_receipt, now):
            return "device_disconnected"
        if dashboard_receipt and (not console_session or not console_session.expires_at > now
                or not self.presence.console(*confirmer).unbroken_since(dashboard_receipt, now)):
            return "console_unavailable"
        if cmd.state == "dispatch_reserved" and now < cmd.cancel_until:
            return "countdown_not_elapsed"
        if cmd.cancel_until and now >= cmd.cancel_until + FRESH_FOR:
            return "dispatch_window_expired"
        return None

    # watches a sent move until the desk arrives fails or the result is unclear
    async def _moving(self, db, cmd, desk):
        now = self.clock()
        lost = sorted((stamp, order, outcome) for order, (stamp, outcome) in enumerate(
            ((desk["last_fault_at"], "failed"), (desk["last_gap_at"], "uncertain")))
            if stamp is not None and stamp > cmd.reserved_at)
        if lost and lost[0][2] == "failed":
            await transition(db, cmd, "failed", now, fault_reason(desk))
            return
        if lost or desk["generation"] != cmd.generation:
            await transition(db, cmd, "uncertain", now, "observations_interrupted")
            return
        status = posture(desk, now)
        if status == "error":
            await transition(db, cmd, "failed", now, fault_reason(desk))
        elif status not in (*STATIONARY, "moving"):
            await transition(db, cmd, "uncertain", now, "observations_interrupted")
        elif now - cmd.reserved_at > SETTLE_LIMIT:
            await transition(db, cmd, "uncertain", now, "settle_timeout")
        elif status in STATIONARY and desk["read_started_at"] and desk["read_started_at"] > cmd.accepted_at and desk["height_mm"] == cmd.accepted_mm:
            cmd.settled_at = desk["last_seen_at"]
            await transition(db, cmd, "completed", now, "observed_at_target")

    # moves one command forward by one step
    # returns true when it is ready to be sent to the desk
    async def advance(self, key):
        async with self.repository.transaction() as db:
            cmd = await db.lock(key)
            if not cmd or cmd.state not in (*BEFORE_SEND, "dispatch_reserved", "moving"):
                return False
            if cmd.state == "dispatch_reserved":
                await transition(db, cmd, "uncertain", self.clock(), "reservation_without_result")
                return False
            desk = await db.desk(cmd.desk_id)
            if cmd.state == "moving":
                await self._moving(db, cmd, desk)
            elif cmd.state in BEFORE_SEND:
                reason = await self._interlock(db, cmd, desk)
                now = self.clock()
                if not reason and cmd.state == "warning" and now >= cmd.warned_at + RECEIPT_LIMIT:
                    reason = "receipt_timeout"
                if reason:
                    await transition(db, cmd, "blocked", now, reason)
                elif cmd.state == "countdown" and now >= cmd.cancel_until:
                    if cmd.target_mm == desk["height_mm"]:
                        await transition(db, cmd, "no_op", now, "already_at_target")
                        return False
                    return await db.reserve_if_due(cmd, now)
            return False

    # checks everything once more then tells the simulator to move the desk
    # if the answer is unclear the move becomes uncertain instead of guessing
    async def _send_reserved(self, key):
        async with self.repository.transaction() as db:
            cmd = await db.lock(key)
            if cmd.state != "dispatch_reserved":
                return
            desk = await db.desk(cmd.desk_id)
            reason = await self._interlock(db, cmd, desk)
            if reason:
                await transition(db, cmd, "blocked", self.clock(), reason)
                return
            if cmd.target_mm == desk["height_mm"]:
                await transition(db, cmd, "no_op", self.clock(), "already_at_target")
                return
            target = cmd.target_mm
            try:
                accepted = await self.adapter.set_target_mm(cmd.desk_id, target)
            except IntegrationError:
                accepted = None
            now = self.clock()
            cmd.accepted_mm = accepted
            if accepted != target:
                await transition(db, cmd, "uncertain", now, "unconfirmed_put" if accepted is None else "target_mismatch")
            else:
                cmd.accepted_at = now
                await transition(db, cmd, "moving", now)

    async def poll_once(self):
        async with self.repository.transaction() as db:
            ids = await db.active_ids()
        for key in ids:
            if await self.advance(key):
                await self._send_reserved(key)

    # checks all active moves four times a second
    async def run(self):
        while True:
            try:
                await self.poll_once()
            except StorageError:
                logging.getLogger("uvicorn.error").warning("Command storage unavailable")
            await asyncio.sleep(.25)
