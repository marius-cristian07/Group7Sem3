"""Desk bindings, events and visible console leases."""
from alembic import op

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE pico_devices (
        device_id varchar PRIMARY KEY, desk_id varchar UNIQUE NOT NULL REFERENCES desks,
        token_hash varchar NOT NULL UNIQUE, kind varchar NOT NULL CHECK (kind IN ('physical','mock')),
        last_seen_at timestamptz)""")
    op.execute("""CREATE TABLE events (
        event_id uuid PRIMARY KEY, desk_id varchar NOT NULL REFERENCES desks, kind varchar NOT NULL,
        audience varchar NOT NULL CHECK (audience IN ('pico','dashboard')), group_id uuid NOT NULL,
        command_id uuid, reminder_id uuid, created_at timestamptz NOT NULL, expires_at timestamptz NOT NULL,
        delivered_at timestamptz, response varchar, response_at timestamptz)""")
    op.execute("""CREATE TABLE console_presence (
        session_id uuid REFERENCES login_sessions ON DELETE CASCADE, console_id uuid,
        seen_at timestamptz NOT NULL, PRIMARY KEY(session_id,console_id))""")
    op.execute("""CREATE TABLE console_receipts (
        event_id uuid REFERENCES events, session_id uuid NOT NULL, console_id uuid NOT NULL,
        delivered_at timestamptz NOT NULL, PRIMARY KEY(event_id,session_id,console_id))""")


def downgrade():
    for table in ("console_receipts","console_presence","events","pico_devices"):
        op.drop_table(table)
