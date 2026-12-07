from datetime import UTC, datetime
from hmac import compare_digest

from src.config import PicoSettings
from src.services.desk_control import BEFORE_SEND, cancel_locked, command_receipt, deny
from src.services.presence import Presence


# compares secrets in constant time so timing gives nothing away
def same(given, expected):
    return given is not None and expected is not None and compare_digest(given.encode(), expected.encode())


# handles the pico and the dashboards answering warnings and reminders
class Devices:

    def __init__(self, repository, clock=lambda: datetime.now(UTC), presence=None, pico=None):
        self.repository = repository
        self.clock = clock
        self.presence = presence or Presence()
        self.pico = pico or PicoSettings("physical", None, None)

    def authenticate(self, device_id, token):
        if not (self.pico.configured and same(device_id, self.pico.device_id) and same(token, self.pico.token)):
            deny(401, "invalid_device_credentials")

    async def heartbeat(self):
        now = self.clock()
        self.presence.device_seen(self.pico.device_id, now)
        return {"server_time": now}

    # a dashboard tab says it is visible or that it was closed
    async def console(self, actor, cid, visible):
        if visible:
            self.presence.console_seen(actor.session_id, cid, self.clock())
        else:
            self.presence.console_closed(actor.session_id, cid)

    # the open warnings and reminders with how long each has left
    # warnings come before reminders
    async def snapshot(self, actor=None):
        now = self.clock()
        owner = actor.user_id if actor and actor.role == "employee" else None
        async with self.repository.transaction() as db:
            items = []
            for note in await db.active(now, pico=actor is None, owner=owner):
                if note.command_id:
                    desk_id, info = await db.command_info(note)
                elif note.run_id:
                    desk_id, info = await db.operation_info(note)
                else:
                    desk_id, info = await db.reminder_desk(note), {}
                items.append(dict(event_id=note.id, desk_id=desk_id, kind=note.kind, command_id=note.command_id,
                                  created_at=note.created_at, expires_at=note.expires_at,
                                  operation_id=note.id if note.run_id else None, phase="pending")
                             | info | {"ttl_ms": int((note.expires_at - now).total_seconds() * 1000)})
            items.sort(key=lambda item: item["kind"] != "movement_warning")
            return {"server_time": now, "items": items}

    # handles an answer to a warning or reminder
    # the pico may cancel or answer reminders and dashboards only confirm they showed a warning
    async def respond(self, eid, action, actor=None, cid=None, command=None, operation=None):
        async with self.repository.transaction() as db:
            await db.lock_delivery()
            note = await db.lock(eid)
            if not note:
                deny(404, "unknown_event")
            cmd = await db.commands.lock(note.command_id) if note.command_id else None
            if operation is not None and operation != (note.id if note.run_id else None) or note.run_id and command is not None:
                deny(409, "warning_identity_mismatch")
            now = self.clock()
            if note.run_id:
                return await self._operation(db, note, action, now, actor, cid, operation)
            reminder = note.kind == "sitting_reminder"
            if actor:
                if actor.role != "manager":
                    claim = await db.commands.claim(cmd.desk_id) if cmd else None
                    if not claim or cmd.actor_id != actor.user_id or claim.user_id != actor.user_id or cmd.claim_id != claim.id:
                        deny(403, "own_command_required")
                if reminder or note.command_id != command or not self.presence.console(actor.session_id, cid).live(now):
                    deny(403, "visible_console_required")
            if reminder and not actor and not await db.operator_owns_reminder(note.id, now):
                deny(409, "active_user_changed")
            if cmd and not actor and action == "cancel":
                await cancel_locked(db.commands, cmd, now, "device_cancel")
                note.response, note.response_at = "cancel", note.response_at or now
                return {"event_id": eid, "result": action}
            if cmd and action != "delivered":
                deny(409, "invalid_movement_action")
            if reminder and note.response == action and action in ("snooze", "acknowledge"):
                return {"event_id": eid, "result": action}
            if now >= note.expires_at:
                deny(409, "event_expired")
            if note.response and note.response != action:
                deny(409, "event_closed")
            if action == "delivered":
                if cmd:
                    await command_receipt(db.commands, cmd, note, now, actor, cid, self.presence)
                else:
                    note.pico_delivered_at = note.pico_delivered_at or now
            elif not actor and reminder and action in ("acknowledge", "snooze"):
                if note.response is None:
                    note.response, note.response_at = action, now
            else:
                deny(409, "invalid_action")
            return {"event_id": eid, "result": action}

    # the same for a group warning which covers several desks at once
    async def _operation(self, db, note, action, now, actor, cid, operation):
        members = await db.scheduling.members(note.run_id, note.leg)
        session = members[0].session_id if members else None
        if actor and (actor.role != "manager" or actor.session_id != session or operation != note.id
                      or not self.presence.console(actor.session_id, cid).live(now)):
            deny(403, "wrong_operation_console")
        result = {"event_id": note.id, "result": action}
        if not actor and action == note.response == "cancel":
            return result
        if now >= note.expires_at or not await db.commands.operator_valid(session, now):
            deny(409, "warning_closed")
        pending = [cmd for cmd in members if cmd.state in BEFORE_SEND]
        if not pending:
            deny(409, "warning_closed")
        if action == "cancel" and not actor:
            for cmd in pending:
                await cancel_locked(db.commands, cmd, now, "device_cancel")
            note.response, note.response_at = "cancel", now
        elif action == "delivered":
            for cmd in pending:
                await command_receipt(db.commands, cmd, note, now, actor, cid, self.presence)
        else:
            deny(409, "invalid_movement_action")
        return result
