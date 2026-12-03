"""Bound telemetry storage and keep delivery state in its owning event."""
from alembic import op

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE processed_requests (
        actor_id uuid NOT NULL REFERENCES users, kind varchar NOT NULL, request_id uuid NOT NULL,
        resource_id uuid NOT NULL, payload jsonb NOT NULL, PRIMARY KEY(actor_id,kind,request_id))""")
    op.execute("""ALTER TABLE desks ADD last_activity_at timestamptz, ADD last_gap_at timestamptz,
        ADD last_fault_at timestamptz""")
    op.execute("ALTER TABLE desk_commands ADD observed_mm integer")
    op.execute("""UPDATE desk_commands c SET observed_mm=h.observed_mm FROM command_history h
        WHERE c.command_id=h.command_id AND h.state='completed' AND c.state='completed'""")
    # Capture safety evidence before pruning. A continuity gap at migration can
    # conservatively disqualify an old cleaning return.
    op.execute("""WITH samples AS (SELECT r.*, to_jsonb(r) - ARRAY['id','observed_at'] AS values FROM desk_readings r),
        changes AS (SELECT *, lag(values) OVER (PARTITION BY desk_id ORDER BY observed_at,id) prior FROM samples),
        marks AS (SELECT desk_id, max(observed_at) FILTER (WHERE values IS DISTINCT FROM prior) AS activity,
          max(observed_at) FILTER (WHERE continuity <> 'fresh' OR source_status NOT IN ('Collision','Normal')) AS gap,
          max(observed_at) FILTER (WHERE source_status='Collision' OR anti_collision OR overload_up OR overload_down
                                   OR position_lost) AS fault FROM changes GROUP BY desk_id)
        UPDATE desks d SET last_activity_at=activity,last_gap_at=gap,last_fault_at=fault
        FROM marks WHERE d.desk_id=marks.desk_id""")
    op.execute("""WITH states AS (SELECT id,desk_id,observed_at,jsonb_build_array(continuity,generation,
          CASE WHEN speed_mm_s=0 THEN height_mm END, speed_mm_s<>0,source_status,
          position_lost,overload_up,overload_down,anti_collision) AS value FROM desk_readings),
        changes AS (SELECT *,lag(value) OVER (PARTITION BY desk_id ORDER BY observed_at,id) AS prior FROM states),
        ranked AS (SELECT id,row_number() OVER (PARTITION BY desk_id ORDER BY observed_at DESC,id DESC) AS n
                   FROM changes WHERE value IS DISTINCT FROM prior)
        DELETE FROM desk_readings WHERE id NOT IN (SELECT id FROM ranked WHERE n<=20)""")
    op.execute("""WITH ranked AS (SELECT *,row_number() OVER (PARTITION BY desk_id ORDER BY generation DESC,
        source_time_s DESC,error_code DESC) AS n FROM desk_errors)
        DELETE FROM desk_errors d USING ranked r WHERE (d.desk_id,d.generation,d.source_time_s,d.error_code)=
        (r.desk_id,r.generation,r.source_time_s,r.error_code) AND n>5""")
    op.execute("DROP TRIGGER immutable_history ON command_history")
    op.execute("""CREATE TRIGGER immutable_history BEFORE UPDATE ON command_history
        FOR EACH ROW EXECUTE FUNCTION protect_command_history()""")
    op.drop_table("console_receipts")
    for table, columns in {
        "desks": ("available","baseline_posture","last_discovered_at","last_sample_at"),
        "desk_readings": ("available","baseline_posture"),
        "desk_commands": ("fingerprint",),
        "warning_operations": ("actor","target_mm"),
        "reminders": ("sent_at","delivered_at","response","response_at"),
    }.items():
        for column in columns:
            op.drop_column(table,column)


def downgrade():
    raise RuntimeError("Historical samples cannot be reconstructed. Restore the pre-migration database copy.")
