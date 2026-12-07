from datetime import timedelta

# something counts as present if it checked in within six seconds
LEASE = timedelta(seconds=6)


# tracks when something last checked in and since when it has been there without a break
class Lease:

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
        return self.live(now) and self.started_at <= moment


# kept in memory only
# which picos and dashboard tabs are open and who confirmed each warning
class Presence:
    def __init__(self):
        self.devices = {}
        self.consoles = {}
        self.confirmed_by = {}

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
