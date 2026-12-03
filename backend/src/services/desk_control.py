import asyncio
from datetime import UTC, datetime, timedelta
import logging
from uuid import uuid4

from src.integrations.wifi2ble_client import IntegrationError
from src.repositories.desks import StorageError
from src.repositories.schedules import ProcessedRequest
from src.services.accounts import AccountError, Accounts
from src.services.ergonomics import FRESH_FOR, classify

LEASE = timedelta(seconds=6)
RECEIPT_LIMIT = timedelta(seconds=30)
COUNTDOWN = timedelta(seconds=10)
SETTLE_LIMIT = timedelta(seconds=35)
BEFORE_SEND = ("warning", "countdown")
STATIONARY = ("seated", "standing")


def deny(status, code):
    raise AccountError(status, code, code.replace("_", " ").capitalize())


def recent(stamp, now, limit):
    return stamp is not None and timedelta(0) <= now - stamp < limit


def posture(desk, now):
    if desk["continuity"] != "fresh":
        return desk["continuity"]
    if not recent(desk["last_seen_at"], now, FRESH_FOR):
        return "stale"
    return classify(desk, "fresh")


def public(cmd):
    fields = ("command_id", "desk_id", "target_mm", "accepted_mm", "source", "state", "reason",
              "created_at", "updated_at", "warned_at", "cancel_until", "reserved_at", "accepted_at",
              "settled_at", "pico_event_id", "dashboard_event_id", "pico_receipt_at", "dashboard_receipt_at")
    return {f: getattr(cmd, f) for f in fields}


async def transition(db, cmd, state, now, reason=None, **evidence):
    cmd.state, cmd.reason, cmd.updated_at = state, reason, now
    db.record(cmd, evidence)
    if state not in BEFORE_SEND:
        await db.close_warnings(cmd.command_id, now)


async def cancel_locked(db, cmd, now, reason):
    if cmd.state == "cancelled":
        return
    if cmd.state not in BEFORE_SEND:
        deny(409, "too_late_to_cancel" if cmd.reserved_at else "command_closed")
    await transition(db, cmd, "cancelled", now, reason)


async def command_receipt(db, cmd, event, now, actor, cid):
    if cmd.state not in BEFORE_SEND:
        deny(409, "command_closed")
    if cmd.state == "warning" and now >= cmd.warned_at + RECEIPT_LIMIT:
        deny(409, "receipt_timeout")
    if event.event_id == cmd.dashboard_event_id and not cmd.dashboard_receipt_at:
        cmd.dashboard_receipt_at = now
        cmd.console_session, cmd.console_id = actor.session_id, cid
    if event.event_id == cmd.pico_event_id and not cmd.pico_receipt_at:
        cmd.pico_receipt_at = now
    if cmd.state == "warning" and cmd.pico_receipt_at and cmd.dashboard_receipt_at:
        cmd.cancel_until = max(cmd.pico_receipt_at, cmd.dashboard_receipt_at) + COUNTDOWN
        await transition(db, cmd, "countdown", now)


class DeskControl:
    def __init__(self, repository, adapter, clock=lambda: datetime.now(UTC)):
        self.repository = repository
        self.adapter = adapter
        self.clock = clock

    async def create(self, actor, key, target, request_id):
        async with self.repository.transaction() as db:
            return await self.create_locked(db, actor, key, target, request_id)

    async def create_locked(self, db, actor, key, target, request_id, operation=None, events=None):
        role = await db.actor_lock(actor.user_id)
        cmd = await db.replay(actor.user_id, request_id)
        if cmd:
            if (cmd.desk_id, cmd.target_mm) != (key, target):
                deny(409, "request_id_conflict")
            return public(cmd)
        archived = await db.scheduling.get(ProcessedRequest, (actor.user_id, "command", request_id))
        if archived:
            if archived.payload != {"desk_id":key,"target_mm":target}:
                deny(409, "request_id_conflict")
            return {"command_id":archived.resource_id,"state":"archived","desk_id":key,"target_mm":target}
        if not await db.operator_valid(actor.session_id, self.clock()):
            deny(409, "active_user_changed")
        desk = await db.desk(key)
        if not desk:
            deny(404, "unknown_desk")
        claim = await db.claim(key)
        if operation and role != "manager":
            deny(403, "manager_required")
        if role != "manager" and (not claim or claim.user_id != actor.user_id):
            deny(403, "claim_required")
        if type(target) is not int or not desk["min_mm"] <= target <= desk["max_mm"]:
            deny(422, "target_out_of_range")
        if await db.active_ids(key):
            deny(409, "desk_has_active_command")
        device = await db.warning_device()
        now = self.clock()
        status = posture(desk, now)
        state, reason = "warning", None
        if status not in STATIONARY:
            state, reason = "blocked", status
        elif target == desk["height_mm"]:
            state, reason = "no_op", "already_at_target"
        elif not device or not recent(device.last_seen_at, now, LEASE):
            state, reason = "blocked", "device_offline_or_unmapped"
        elif operation and device.device_id != operation.device_id:
            state, reason = "blocked", "different_warning_device"
        elif not operation and await db.device_busy(device.device_id):
            deny(409, "warning_device_busy")
        cmd = await db.add(dict(command_id=uuid4(), actor_id=actor.user_id, client_request_id=request_id,
            operation_id=operation.id if operation else None, operator_session=actor.session_id, desk_id=key, device_id=device.device_id if device else None,
            claim_id=claim.claim_id if role != "manager" else None, source="manager" if role == "manager" else "personal",
            generation=desk["generation"], state=state, reason=reason, created_at=now, updated_at=now,
            target_mm=target))
        if state == "warning":
            cmd.warned_at, cmd.pico_event_id, cmd.dashboard_event_id = now, *(events or (uuid4(), uuid4()))
            if not operation:
                db.warn(cmd, now + RECEIPT_LIMIT + COUNTDOWN + FRESH_FOR)
        db.record(cmd, {"observed_mm":desk["height_mm"], "observed_at":desk["last_seen_at"]})
        return public(cmd)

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
            return public(cmd) | {"history": [dict(row) for row in await db.history(key)],
                "observed_mm": cmd.observed_mm if cmd.state == "completed" else desk["height_mm"],
                "observed_at": cmd.settled_at if cmd.state == "completed" else desk["last_seen_at"],
                "observed_status": posture(desk, self.clock()),
                "stable_since":desk["prior_stationary_at"] if cmd.state == "uncertain" else cmd.stable_at,
                "stable_mm":desk["height_mm"] if cmd.state == "uncertain" and desk["prior_stationary_at"] else cmd.stable_mm}

    async def cancel(self, actor, key):
        async with self.repository.transaction() as db:
            cmd = await self._authorized(db, actor, key)
            if not await db.operator_valid(actor.session_id, self.clock()):
                deny(409, "active_user_changed")
            if cmd.operation_id:
                Accounts.require_manager(actor)
            await cancel_locked(db, cmd, self.clock(), "browser_cancel")
            return public(cmd)

    @staticmethod
    def _stable(cmd, desk, now):
        previous = desk["prior_stationary_at"]
        return (posture(desk, now) in STATIONARY and recent(previous, now, FRESH_FOR)
                and cmd.updated_at < previous < desk["last_seen_at"])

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
            cmd.stable_at, cmd.stable_mm = desk["prior_stationary_at"], desk["height_mm"]
            await transition(db, cmd, "reviewed", now, "manager_reconciled", reviewer_id=actor.user_id,
                             note=note.strip(), observed_mm=desk["height_mm"], observed_at=desk["last_seen_at"])
            return public(cmd)

    async def _interlock(self, db, cmd, desk):
        if not await db.operator_valid(cmd.operator_session, self.clock()):
            return "active_user_changed"
        device = await db.warning_device()
        if cmd.operation_id:
            invalid = await db.operation_interruption(cmd, self.clock())
            if invalid:
                return invalid
        role = await db.actor_role(cmd.actor_id)
        claim = await db.claim(cmd.desk_id)
        console = None
        if cmd.dashboard_receipt_at:
            console = await db.command_console(cmd.console_session, cmd.console_id, self.clock(), cmd.actor_id)
        samples = await db.observations(cmd.desk_id, cmd.created_at)
        now = self.clock()  # Read after lock acquisition and immediately before the decision.
        status = posture(desk, now)
        if status not in STATIONARY:
            return status
        changed_during_warning = any(
            desk.get(field) and desk[field] > cmd.created_at
            for field in ("last_activity_at", "last_gap_at", "last_fault_at")
        )
        if (desk["generation"] != cmd.generation or changed_during_warning or
                any(classify(r, r["continuity"]) not in STATIONARY for r in samples)):
            return "telemetry_interrupted"
        if not desk["min_mm"] <= cmd.target_mm <= desk["max_mm"]:
            return "target_out_of_range"
        if cmd.source == "personal" and (not claim or claim.claim_id != cmd.claim_id or claim.user_id != cmd.actor_id):
            return "claim_changed"
        if cmd.source == "manager" and role != "manager":
            return "role_changed"
        if not device or device.device_id != cmd.device_id or not recent(device.last_seen_at, now, LEASE):
            return "device_offline"
        if cmd.pico_receipt_at and (not device.lease_started_at or device.lease_started_at > cmd.pico_receipt_at):
            return "device_disconnected"
        if cmd.dashboard_receipt_at and (not console or console.expires_at <= now or not recent(console.seen_at, now, LEASE)
                or not console.lease_started_at or console.lease_started_at > cmd.dashboard_receipt_at):
            return "console_unavailable"
        if cmd.state == "dispatch_reserved" and now < cmd.cancel_until:
            return "countdown_not_elapsed"
        if cmd.cancel_until and now >= cmd.cancel_until + FRESH_FOR:
            return "dispatch_window_expired"
        return None

    async def _moving(self, db, cmd, desk):
        readings = await db.observations(cmd.desk_id, cmd.reserved_at)
        now = self.clock()
        if desk.get("last_fault_at") and desk["last_fault_at"] > cmd.reserved_at and not any(
            classify(r, r["continuity"]) == "error" for r in readings
        ):
            await transition(db, cmd, "failed", now, "observed_fault")
            return
        if desk.get("last_gap_at") and desk["last_gap_at"] > cmd.reserved_at:
            await transition(db, cmd, "uncertain", now, "observations_interrupted")
            return
        for reading in readings:
            status = classify(reading, reading["continuity"])
            if status == "error":
                reason = "observed_collision" if reading["source_status"] == "Collision" or reading["anti_collision"] else "observed_fault"
                await transition(db, cmd, "failed", now, reason, observed_mm=reading["height_mm"],
                                 observed_at=reading["observed_at"])
                return
            if status not in (*STATIONARY, "moving") or reading["generation"] != cmd.generation:
                await transition(db, cmd, "uncertain", now, "observations_interrupted")
                return
        status = posture(desk, now)
        if status == "error":
            reason = "observed_collision" if desk["source_status"] == "Collision" or desk["anti_collision"] else "observed_fault"
            await transition(db, cmd, "failed", now, reason, observed_mm=desk["height_mm"],
                             observed_at=desk["last_seen_at"])
        elif status not in (*STATIONARY, "moving") or desk["generation"] != cmd.generation:
            await transition(db, cmd, "uncertain", now, "observations_interrupted")
        elif now - cmd.reserved_at > SETTLE_LIMIT:
            await transition(db, cmd, "uncertain", now, "settle_timeout")
        elif status in STATIONARY and desk["read_started_at"] and desk["read_started_at"] > cmd.accepted_at and desk["height_mm"] == cmd.accepted_mm:
            cmd.observed_mm = desk["height_mm"]
            cmd.settled_at = desk["last_seen_at"]
            await transition(db, cmd, "completed", now, "observed_at_target", observed_mm=desk["height_mm"],
                             observed_at=cmd.settled_at)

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
                        await transition(db, cmd, "no_op", now, "already_at_target",
                                         observed_mm=desk["height_mm"], observed_at=desk["last_seen_at"])
                        return False
                    return await db.reserve_if_due(cmd, now)
            return False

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
                await transition(db, cmd, "no_op", self.clock(), "already_at_target",
                                 observed_mm=desk["height_mm"], observed_at=desk["last_seen_at"])
                return
            # The reservation is already durable. Hold the operator and desk locks
            # through the bounded PUT so a new login cannot overtake the final check.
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
                # Only this invocation observed its own reservation commit succeed.
                await self._send_reserved(key)

    async def run(self):
        while True:
            try:
                await self.poll_once()
            except StorageError:
                logging.getLogger("uvicorn.error").warning("Command storage unavailable")
            await asyncio.sleep(.25)
