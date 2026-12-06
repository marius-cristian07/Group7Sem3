"""Who is connected right now: the shared Pico and each open dashboard.

The backend runs one worker, so this lives in memory. Losing it can only block
movement, never allow it: after a restart every lease starts again, so a warning
that was confirmed before the restart no longer proves that the device or the
dashboard stayed connected, and its move is blocked instead of sent.
"""
from datetime import timedelta

LEASE = timedelta(seconds=6)


class Lease:
    """A connection that renews itself with a heartbeat at least every six seconds."""

    def __init__(self):
        self.seen_at = None
        self.started_at = None

    def renew(self, now):
        if not self.live(now):
            self.started_at = now
        self.seen_at = now

    def live(self, now):
        return self.seen_at is not None and timedelta(0) <= now - self.seen_at < LEASE

    def unbroken_since(self, moment, now):
        """True if the connection has been up, without a gap, since `moment`."""
        return self.live(now) and self.started_at <= moment


class Presence:
    def __init__(self):
        self.devices = {}        # device_id -> Lease
        self.consoles = {}       # (session_id, console_id) -> Lease
        self.confirmed_by = {}   # command_id -> (session_id, console_id) of the dashboard that showed its warning

    def device_seen(self, device_id, now):
        self.devices.setdefault(device_id, Lease()).renew(now)

    def device(self, device_id):
        return self.devices.get(device_id) or Lease()

    def console_seen(self, session_id, console_id, now):
        self.consoles.setdefault((session_id, console_id), Lease()).renew(now)

    def console_closed(self, session_id, console_id):
        self.consoles.pop((session_id, console_id), None)

    def console(self, session_id, console_id):
        return self.consoles.get((session_id, console_id)) or Lease()

    def confirm(self, command_id, session_id, console_id):
        self.confirmed_by.setdefault(command_id, (session_id, console_id))

    def confirmer(self, command_id):
        return self.confirmed_by.get(command_id)
