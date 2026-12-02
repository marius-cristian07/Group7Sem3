"""Persist shared warning operations, cleaning windows and their fixed desk targets."""
from alembic import op

revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE schedules(id uuid PRIMARY KEY, creator uuid NOT NULL REFERENCES users,
        settings jsonb NOT NULL, next_start timestamptz NOT NULL)""")
    op.execute("""CREATE TABLE cleaning_runs(id uuid PRIMARY KEY, schedule_id uuid REFERENCES schedules,
        actor uuid NOT NULL REFERENCES users, request_id uuid, scheduled_at timestamptz,
        start_at timestamptz NOT NULL, return_at timestamptz, settings jsonb NOT NULL, reason varchar,
        return_pending boolean NOT NULL, UNIQUE(schedule_id,scheduled_at), UNIQUE(actor,request_id))""")
    op.execute("""CREATE TABLE warning_operations(id uuid PRIMARY KEY, run_id uuid NOT NULL REFERENCES cleaning_runs,
        leg varchar NOT NULL, actor uuid NOT NULL REFERENCES users, session_id uuid,
        device_id varchar REFERENCES pico_devices, target_mm integer NOT NULL, UNIQUE(run_id,leg))""")
    op.execute("ALTER TABLE desk_commands ADD COLUMN operation_id uuid REFERENCES warning_operations, ADD COLUMN operator_session uuid")
    op.execute("ALTER TABLE events ADD COLUMN operation_id uuid REFERENCES warning_operations")
    op.execute("""CREATE TABLE run_desks(run_id uuid REFERENCES cleaning_runs, desk_id varchar REFERENCES desks,
        raise_id uuid UNIQUE REFERENCES desk_commands, return_id uuid UNIQUE REFERENCES desk_commands,
        raise_reason varchar, return_reason varchar, claim_id uuid, PRIMARY KEY(run_id,desk_id))""")
    op.execute("CREATE TABLE active_operator(id integer PRIMARY KEY, session_id uuid)")
    op.execute("""INSERT INTO active_operator VALUES (1,(SELECT session_id FROM login_sessions
        WHERE expires_at > now() ORDER BY expires_at DESC LIMIT 1))""")
    # Old pending warnings have no initiating session evidence.
    op.execute("""WITH closed AS (UPDATE desk_commands SET state='blocked',reason='operator_revalidation',
        updated_at=now() WHERE state IN ('warning','countdown') RETURNING command_id,updated_at)
        INSERT INTO command_history(command_id,state,reason,at) SELECT command_id,'blocked','operator_revalidation',updated_at FROM closed""")
    op.execute("UPDATE events SET expires_at=now() WHERE command_id IN (SELECT command_id FROM desk_commands WHERE reason='operator_revalidation')")


def downgrade():
    op.drop_table("active_operator")
    op.drop_table("run_desks")
    op.drop_column("events","operation_id")
    op.drop_column("desk_commands","operator_session")
    op.drop_column("desk_commands","operation_id")
    op.drop_table("warning_operations")
    op.drop_table("cleaning_runs")
    op.drop_table("schedules")
