from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import compare_digest
from uuid import uuid4

from src.services.accounts import AccountError
from src.services.desk_control import cancel_locked, command_receipt
from src.services.presence import Presence
WARNING = "diagnostic_warning"
NUDGE = "diagnostic_nudge"


def fail(status, code):
    raise AccountError(status, code, code.replace("_", " ").capitalize())


def public(event):
    return {key:getattr(event, key) for key in ("event_id","desk_id","kind","command_id","reminder_id",
            "created_at","expires_at","operation_id")} | {"phase":"pending"}


class Devices:
    def __init__(self, repository, clock=lambda: datetime.now(UTC), presence=None):
        self.repository = repository
        self.presence = presence or Presence()
        self.clock = clock

    async def provision(self, device_id, desk, kind, token):
        if kind not in ("physical","mock") or len(token) < 32 or not device_id.isascii() or not device_id.isalnum():
            fail(422, "invalid_configuration")
        digest = sha256(token.encode()).hexdigest()
        async with self.repository.transaction() as db:
            await db.lock_delivery()
            existing = await db.device_of_kind(kind)
            if existing and existing.device_id != device_id:
                fail(409, "binding_conflict")
            await db.provision(dict(device_id=device_id, desk_id=desk, kind=kind, token_hash=digest))
            row = await db.device(device_id)
            if not row or (row.desk_id,row.kind,row.token_hash) != (desk,kind,digest):
                fail(409, "binding_conflict")

    async def authenticate(self, device_id, token):
        async with self.repository.transaction() as db:
            row = await db.device(device_id)
            if not row or not token or not compare_digest(row.token_hash, sha256(token.encode()).hexdigest()):
                fail(401, "invalid_device_credentials")
            selected = await db.selected_device()
            if selected is None or selected.device_id != device_id:
                fail(403, "inactive_device")
            return row.desk_id

    async def heartbeat(self, device_id):
        now = self.clock()
        self.presence.device_seen(device_id, now)
        return {"server_time":now}

    async def status(self, device_id):
        async with self.repository.transaction() as db:
            device = await db.device(device_id)
            if not device:
                fail(404, "unknown_device")
            selected = await db.selected_device()
            lease = self.presence.device(device_id)
            return {"selected":device == selected, "kind":device.kind, "desk_id":device.desk_id,"last_seen_at":lease.seen_at,
                    "online":device == selected and lease.live(self.clock())}

    async def issue_diagnostic(self, desk, kind, seconds):
        if kind not in (WARNING, NUDGE) or not 1 <= seconds <= 3600:
            fail(422, "invalid_diagnostic")
        now, group = self.clock(), uuid4()
        rows = [dict(event_id=uuid4(),group_id=group,desk_id=desk,kind=kind,audience=audience,
                     created_at=now,expires_at=now+timedelta(seconds=seconds))
                for audience in (("pico","dashboard") if kind == WARNING else ("pico",))]
        async with self.repository.transaction() as db:
            await db.issue(rows)
        return {r["audience"]:str(r["event_id"]) for r in rows}

    async def snapshot(self, desk=None, actor=None, device_id=None):
        now = self.clock()
        async with self.repository.transaction() as db:
            events = await db.active("pico" if desk else "dashboard", now, desk,
                                     actor.user_id if actor and actor.role == "employee" else None, device_id)
            info = await db.command_info([e.command_id for e in events if e.command_id])
            info.update(await db.operation_info([e.operation_id for e in events if e.operation_id]))
            events.sort(key=lambda e: (e.kind != "movement_warning", e.kind != WARNING))
            return {"server_time":now, "items":[public(e) | info.get(e.operation_id or e.command_id, {}) |
                    {"ttl_ms":int((e.expires_at-now).total_seconds()*1000)} for e in events]}

    async def console(self, actor, cid, visible):
        if visible:
            self.presence.console_seen(actor.session_id, cid, self.clock())
        else:
            self.presence.console_closed(actor.session_id, cid)

    async def respond(self, eid, action, desk=None, actor=None, cid=None, command=None, device_id=None, operation=None):
        async with self.repository.transaction() as db:
            await db.lock_delivery()
            cmd = await db.commands.for_event(eid)
            reminder = await db.reminder_for_event(eid)
            event = await db.lock_event(eid)
            if not event:
                fail(404, "unknown_event")
            if operation is not None and operation != event.operation_id or event.operation_id and command is not None:
                fail(409, "warning_identity_mismatch")
            if event.operation_id:
                from src.services.scheduling import operation_response
                return await operation_response(db,event,action,self.clock(),actor,cid,operation,device_id,self.presence)
            if actor:
                if actor.role != "manager":
                    claim = await db.commands.claim(cmd.desk_id) if cmd else None
                    if not claim or cmd.actor_id != actor.user_id or claim.user_id != actor.user_id or cmd.claim_id != claim.claim_id:
                        fail(403, "own_command_required")
                if (event.audience != "dashboard" or event.command_id != command
                        or not self.presence.console(actor.session_id, cid).live(self.clock())):
                    fail(403, "visible_console_required")
            else:
                matches = event.desk_id == desk
                if cmd:
                    matches = cmd.device_id == device_id
                elif device_id is not None:
                    destination = await db.commands.warning_device()
                    matches = destination is not None and destination.device_id == device_id
                if event.audience != "pico" or not matches:
                    fail(403, "wrong_audience")
            now = self.clock()
            if reminder and device_id and not await db.operator_owns_reminder(reminder.reminder_id, now):
                fail(409, "active_user_changed")
            if cmd and not actor and action == "cancel":
                await cancel_locked(db.commands, cmd, now, "device_cancel")
                event.response, event.response_at = "cancel", event.response_at or now
                return {"event_id":eid, "result":action}
            if cmd and action != "delivered":
                fail(409, "invalid_movement_action")
            if reminder and event.response == action and action in ("snooze", "acknowledge"):
                return {"event_id":eid, "result":action}
            if now >= event.expires_at:
                fail(409, "event_expired")
            if event.response and event.response != action:
                fail(409, "event_closed")
            if action == "delivered":
                if cmd:
                    await command_receipt(db.commands, cmd, event, now, actor, cid, self.presence)
                if actor:
                    await db.receipt(eid, actor.session_id, cid, now)
                event.delivered_at = event.delivered_at or now
                if reminder:
                    await db.record_reminder_response(reminder.reminder_id, action, event.delivered_at)
            elif not actor and action in (("cancel",) if event.kind == WARNING else ("acknowledge","snooze")):
                if event.response is None:
                    await db.finish_group(event.group_id, action, now)
                    if reminder:
                        await db.record_reminder_response(reminder.reminder_id, action, now)
            else:
                fail(409, "invalid_action")
            return {"event_id":eid,"result":action}
