"""Individual movement commands and correlated delivery evidence."""
from alembic import op

revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE desks ADD COLUMN read_started_at timestamptz, ADD COLUMN prior_stationary_at timestamptz")
    for table in ("console_presence", "pico_devices"):
        op.execute(f"ALTER TABLE {table} ADD COLUMN lease_started_at timestamptz")
    op.execute("""CREATE TABLE desk_commands (
        command_id uuid PRIMARY KEY, actor_id uuid NOT NULL REFERENCES users, client_request_id uuid NOT NULL,
        fingerprint varchar NOT NULL, desk_id varchar NOT NULL REFERENCES desks, device_id varchar REFERENCES pico_devices,
        claim_id uuid REFERENCES desk_claims, source varchar NOT NULL, target_mm integer NOT NULL,
        generation integer NOT NULL, state varchar NOT NULL, reason varchar, created_at timestamptz NOT NULL,
        updated_at timestamptz NOT NULL, warned_at timestamptz, cancel_until timestamptz, reserved_at timestamptz,
        accepted_at timestamptz, accepted_mm integer, settled_at timestamptz, pico_event_id uuid,
        dashboard_event_id uuid, pico_receipt_at timestamptz, dashboard_receipt_at timestamptz,
        console_session uuid, console_id uuid, stable_at timestamptz, stable_mm integer,
        CONSTRAINT uq_command_request UNIQUE(actor_id, client_request_id),
        CONSTRAINT fk_cmd_pico_event FOREIGN KEY(pico_event_id) REFERENCES events DEFERRABLE INITIALLY DEFERRED,
        CONSTRAINT fk_cmd_dashboard_event FOREIGN KEY(dashboard_event_id) REFERENCES events DEFERRABLE INITIALLY DEFERRED)""")
    op.execute("""CREATE UNIQUE INDEX uq_command_active_desk ON desk_commands(desk_id)
        WHERE state IN ('warning','countdown','dispatch_reserved','moving','uncertain')""")
    op.create_foreign_key("fk_event_command", "events", "desk_commands", ["command_id"], ["command_id"])
    op.create_index("ix_events_audience_expiry", "events", ["audience","expires_at"])
    op.execute("""CREATE TABLE command_history (
        id bigserial PRIMARY KEY, command_id uuid NOT NULL REFERENCES desk_commands,
        state varchar NOT NULL, at timestamptz NOT NULL, reason varchar, reviewer_id uuid REFERENCES users,
        note varchar, observed_mm integer, observed_at timestamptz)""")
    op.create_index("ix_command_history_command_id", "command_history", ["command_id"])
    op.execute("""CREATE FUNCTION protect_command_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Command history is append-only'; END; $$""")
    op.execute("""CREATE TRIGGER immutable_history BEFORE DELETE OR UPDATE ON command_history
        FOR EACH ROW EXECUTE FUNCTION protect_command_history()""")


def downgrade():
    op.drop_column("desks", "prior_stationary_at")
    op.drop_column("desks", "read_started_at")
    op.drop_table("command_history")
    op.execute("DROP FUNCTION protect_command_history()")
    op.drop_index("ix_events_audience_expiry", table_name="events")
    op.drop_constraint("fk_event_command", "events")
    op.drop_table("desk_commands")
    for table in ("pico_devices", "console_presence"):
        op.drop_column(table, "lease_started_at")
