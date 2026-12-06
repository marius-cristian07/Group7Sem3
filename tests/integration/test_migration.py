"""Exercise the 001 → 002 upgrade independently of the running polling worker."""
import os
import subprocess
from uuid import uuid4

import pytest
from sqlalchemy import CheckConstraint, create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.schema import CreateSchema, DropSchema

from src.config import database_url
from src.repositories import schedules  # noqa: F401  Registers warning_operations with Base.metadata.
from src.repositories.models import Base

VALUE_CHECKS = {
    "ck_desks_continuity", "ck_desks_baseline_posture", "ck_desks_min_mm", "ck_desks_max_mm",
    "ck_desk_readings_continuity", "ck_desk_readings_baseline_posture", "ck_events_kind", "ck_events_response",
    "ck_sitting_episodes_end_reason", "ck_reminders_response", "ck_desk_commands_state", "ck_desk_commands_source",
    "ck_desk_commands_target_mm", "ck_command_history_state", "ck_warning_operations_leg",
    "ck_warning_operations_target_mm",
}


def stored_checks(conn, schema):
    return set(conn.scalars(text("""SELECT conname FROM pg_constraint WHERE contype='c'
        AND connamespace=(SELECT oid FROM pg_namespace WHERE nspname=:schema)"""), {"schema": schema}))


def test_upgrade_preserves_stage1_identity_and_history():
    schema = "migration_test_" + uuid4().hex
    admin = create_engine(database_url())
    options = "-csearch_path=" + schema
    isolated = create_engine(database_url(), connect_args={"options": options})
    env = dict(os.environ, PGOPTIONS=options)
    with admin.begin() as conn:
        conn.execute(CreateSchema(schema))
    try:
        subprocess.run(["alembic", "upgrade", "001"], check=True, env=env)
        with isolated.begin() as conn:
            conn.execute(text("""INSERT INTO desks
                (desk_id, name, manufacturer, zone, x, y, min_mm, max_mm, last_seen_at,
                 available, generation, height_mm, speed_mm_s, source_status)
                SELECT 'legacy-' || n, 'Desk ' || n, 'Teacher', 'Office', n, 0, 680, 1320,
                       '2026-12-01 10:00:00+00', true, 1, 744, 0, 'Normal'
                FROM generate_series(0, 4) AS n"""))
            conn.execute(text("""INSERT INTO desk_readings
                (desk_id, observed_at, available, generation, height_mm, speed_mm_s, source_status)
                SELECT desk_id, last_seen_at, available, generation, height_mm, speed_mm_s, source_status
                FROM desks"""))
            old = conn.scalars(text("SELECT to_jsonb(r) FROM desk_readings r ORDER BY id")).all()
        subprocess.run(["alembic", "upgrade", "002"], check=True, env=env)
        with isolated.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "002"
            assert conn.scalars(text("SELECT to_jsonb(r) - 'continuity' FROM desk_readings r ORDER BY id")).all() == old
            assert conn.execute(text("SELECT x, y FROM desks ORDER BY desk_id")).all() == [
                (0, 0), (1, 0), (2, 0), (3, 0), (0, 1)
            ]
            assert conn.scalar(text("""SELECT count(*) FROM desks WHERE continuity='fresh'
                AND last_sample_at=last_seen_at AND last_discovered_at IS NULL""")) == 5
            assert conn.scalar(text("SELECT count(*) FROM desk_errors")) == 0
        tables = ("desks", "desk_readings", "desk_errors")
        def snapshot(conn):
            return [conn.scalars(text(f"SELECT to_jsonb(t) FROM {table} t ORDER BY to_jsonb(t)")).all()
                    for table in tables]

        with isolated.begin() as conn:
            conn.execute(text("""INSERT INTO desk_errors (desk_id,generation,source_time_s,error_code,first_observed_at)
                SELECT desk_id, generation, 17, 93, last_seen_at FROM desks"""))
            before = snapshot(conn)
        subprocess.run(["alembic", "upgrade", "003"], check=True, env=env)
        with isolated.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "003"
            assert snapshot(conn) == before
            for table in ("users", "desk_claims", "login_sessions"):
                assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0
        tables += ("users","desk_claims","login_sessions")
        with isolated.begin() as conn:
            conn.execute(text("""INSERT INTO users(user_id,email,password_hash,role)
                VALUES (gen_random_uuid(),'demo@example.test','fixture','employee')"""))
            conn.execute(text("""INSERT INTO desk_claims(claim_id,user_id,desk_id,claimed_at,interpretation_started_at)
                SELECT gen_random_uuid(),user_id,'legacy-0',now(),now() FROM users"""))
            conn.execute(text("""INSERT INTO login_sessions(session_id,user_id,expires_at)
                SELECT gen_random_uuid(),user_id,now()+interval '1 hour' FROM users"""))
            before = snapshot(conn)
        subprocess.run(["alembic","upgrade","004"],check=True,env=env)
        with isolated.connect() as conn:
            assert snapshot(conn) == before
            assert conn.scalar(text("select version_num from alembic_version")) == "004"
        tables += ("events", "pico_devices", "console_presence", "console_receipts")
        with isolated.begin() as conn:
            conn.execute(text("""INSERT INTO events(event_id,desk_id,kind,audience,group_id,created_at,expires_at)
                VALUES (gen_random_uuid(),'legacy-0','diagnostic_nudge','pico',gen_random_uuid(),now(),now())"""))
            before = snapshot(conn)
        subprocess.run(["alembic","upgrade","005"],check=True,env=env)
        with isolated.connect() as conn:
            assert snapshot(conn) == before
            assert conn.scalar(text("select version_num from alembic_version")) == "005"
            assert conn.scalar(text("select count(*) from sitting_episodes")) == 0
        tables += ("sitting_episodes", "reminders")
        with isolated.begin() as conn:
            conn.execute(text("""INSERT INTO pico_devices(device_id,desk_id,kind,token_hash,last_seen_at)
                VALUES ('legacy-pico','legacy-0','physical','fixture',now())"""))
            conn.execute(text("""INSERT INTO console_presence(session_id,console_id,seen_at)
                SELECT session_id,gen_random_uuid(),now() FROM login_sessions"""))
            conn.execute(text("""INSERT INTO sitting_episodes(episode_id,claim_id,started_at,last_valid_at)
                SELECT gen_random_uuid(),claim_id,now(),now() FROM desk_claims"""))
            conn.execute(text("""INSERT INTO reminders(reminder_id,episode_id,claim_id,seq,due_at,sent_at)
                SELECT gen_random_uuid(),episode_id,claim_id,1,now(),now() FROM sitting_episodes"""))
            conn.execute(text("""INSERT INTO events(event_id,desk_id,kind,audience,group_id,created_at,expires_at,reminder_id)
                SELECT gen_random_uuid(),'legacy-0','sitting_reminder','pico',reminder_id,now(),now(),reminder_id FROM reminders"""))
            before = snapshot(conn)
        subprocess.run(["alembic","upgrade","006"],check=True,env=env)
        with isolated.connect() as conn:
            after = snapshot(conn)
            for table, rows in zip(tables, after):
                for row in rows:
                    added = {"desks": ("prior_stationary_at","read_started_at"),
                             "pico_devices": ("lease_started_at",), "console_presence": ("lease_started_at",)}
                    for key in added.get(table, ()):
                        assert row.pop(key) is None
            assert after == before
            assert conn.scalar(text("select version_num from alembic_version")) == "006"
            assert conn.scalar(text("select count(*) from desk_commands")) == 0
        with isolated.begin() as conn:
            conn.execute(text("""INSERT INTO desk_commands(command_id,actor_id,client_request_id,fingerprint,
                desk_id,source,target_mm,generation,state,reason,created_at,updated_at)
                SELECT gen_random_uuid(),user_id,gen_random_uuid(),'fixture','legacy-0','manager',744,1,
                'completed','observed_at_target',now(),now() FROM users"""))
            conn.execute(text("""INSERT INTO command_history(command_id,state,reason,at)
                SELECT command_id,state,reason,updated_at FROM desk_commands"""))
            tables += ("desk_commands","command_history")
            stage6 = snapshot(conn)
        subprocess.run(["alembic","upgrade","007"],check=True,env=env)
        with isolated.connect() as conn:
            for table,rows,expected in zip(tables,snapshot(conn),stage6):
                for row in rows:
                    if table in ("events","desk_commands"):
                        assert row.pop("operation_id") is None
                    if table=="desk_commands":
                        assert row.pop("operator_session") is None
                assert rows==expected
            assert conn.scalar(text("select count(*) from cleaning_runs"))==0
        with isolated.begin() as conn:
            conn.execute(text("""INSERT INTO cleaning_runs(id,actor,start_at,settings,return_pending)
                SELECT gen_random_uuid(),user_id,now(),'{}'::jsonb,false FROM users"""))
            conn.execute(text("""INSERT INTO warning_operations(id,run_id,leg,actor,target_mm)
                SELECT gen_random_uuid(),id,'raise',actor,1150 FROM cleaning_runs"""))
            conn.execute(text("UPDATE reminders SET response='snooze',response_at=now()"))
            conn.execute(text("UPDATE events SET response='snooze',response_at=now() WHERE reminder_id IS NOT NULL"))
            conn.execute(text("UPDATE sitting_episodes SET ended_at=now(),end_reason='released'"))
            conn.execute(text("UPDATE desk_readings SET baseline_posture='seated'"))
            tables += ("cleaning_runs","warning_operations")
            stage7 = snapshot(conn)
        for target, checks in (("008", VALUE_CHECKS), ("007", set()), ("008", VALUE_CHECKS)):
            subprocess.run(["alembic","upgrade" if checks else "downgrade",target],check=True,env=env)
            with isolated.connect() as conn:
                assert conn.scalar(text("select version_num from alembic_version"))==target
                assert snapshot(conn)==stage7
                assert stored_checks(conn,schema) & VALUE_CHECKS==checks
    finally:
        isolated.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()


PARENTS = (
    "INSERT INTO users(user_id,email,password_hash,role) VALUES (gen_random_uuid(),'checks@example.test','fixture','employee')",
    """INSERT INTO desks(desk_id,name,manufacturer,zone,x,y,min_mm,max_mm,last_seen_at,available,generation,
        continuity,source_epoch) VALUES ('d0','Desk 0','Teacher','Office',0,0,680,1320,now(),true,1,'fresh','initial')""",
    """INSERT INTO desk_claims(claim_id,user_id,desk_id,claimed_at,interpretation_started_at)
        SELECT gen_random_uuid(),user_id,'d0',now(),now() FROM users""",
    """INSERT INTO sitting_episodes(episode_id,claim_id,started_at,last_valid_at)
        SELECT gen_random_uuid(),claim_id,now(),now() FROM desk_claims""",
    """INSERT INTO desk_commands(command_id,actor_id,client_request_id,fingerprint,desk_id,source,target_mm,
        generation,state,created_at,updated_at)
        SELECT gen_random_uuid(),user_id,gen_random_uuid(),'fixture','d0','manager',744,1,'completed',now(),now() FROM users""",
    """INSERT INTO cleaning_runs(id,actor,start_at,settings,return_pending)
        SELECT gen_random_uuid(),user_id,now(),'{}'::jsonb,false FROM users""",
)

# One accepted row per constrained table; each invalid case overrides a single column.
VALID = {
    "desks": dict(desk_id="'d1'", name="'Desk 1'", manufacturer="'Teacher'", zone="'Office'", x="1", y="0",
                  min_mm="680", max_mm="1320", last_seen_at="now()", available="true", generation="1",
                  continuity="'fresh'", source_epoch="'initial'", baseline_posture="'seated'"),
    "desk_readings": dict(desk_id="'d0'", observed_at="now()", available="true", generation="1",
                          continuity="'stale'", baseline_posture="'standing'"),
    "events": dict(event_id="gen_random_uuid()", desk_id="'d0'", group_id="gen_random_uuid()",
                   kind="'diagnostic_nudge'", audience="'pico'", created_at="now()", expires_at="now()",
                   response="'acknowledge'"),
    "sitting_episodes": dict(episode_id="gen_random_uuid()", claim_id="(SELECT claim_id FROM desk_claims)",
                             started_at="now()", last_valid_at="now()", ended_at="now()", end_reason="'released'"),
    "reminders": dict(reminder_id="gen_random_uuid()", episode_id="(SELECT episode_id FROM sitting_episodes)",
                      claim_id="(SELECT claim_id FROM desk_claims)", seq="1", due_at="now()", sent_at="now()",
                      response="'snooze'"),
    "desk_commands": dict(command_id="gen_random_uuid()", actor_id="(SELECT user_id FROM users)",
                          client_request_id="gen_random_uuid()", fingerprint="'fixture'", desk_id="'d0'",
                          source="'personal'", target_mm="744", generation="1", state="'cancelled'",
                          created_at="now()", updated_at="now()"),
    "command_history": dict(command_id="(SELECT command_id FROM desk_commands)", state="'warning'", at="now()"),
    "warning_operations": dict(id="gen_random_uuid()", run_id="(SELECT id FROM cleaning_runs)", leg="'return'",
                               actor="(SELECT user_id FROM users)", target_mm="720"),
}

INVALID = {
    "ck_desks_continuity": ("desks", "continuity", "'lost'"),
    "ck_desks_baseline_posture": ("desks", "baseline_posture", "'lying'"),
    "ck_desks_min_mm": ("desks", "min_mm", "0"),
    "ck_desks_max_mm": ("desks", "max_mm", "680"),
    "ck_desk_readings_continuity": ("desk_readings", "continuity", "'lost'"),
    "ck_desk_readings_baseline_posture": ("desk_readings", "baseline_posture", "'lying'"),
    "ck_events_kind": ("events", "kind", "'broadcast'"),
    "ck_events_response": ("events", "response", "'delivered'"),
    "ck_sitting_episodes_end_reason": ("sitting_episodes", "end_reason", "'seated'"),
    "ck_reminders_response": ("reminders", "response", "'delivered'"),
    "ck_desk_commands_state": ("desk_commands", "state", "'pending'"),
    "ck_desk_commands_source": ("desk_commands", "source", "'pico'"),
    "ck_desk_commands_target_mm": ("desk_commands", "target_mm", "0"),
    "ck_command_history_state": ("command_history", "state", "'pending'"),
    "ck_warning_operations_leg": ("warning_operations", "leg", "'lower'"),
    "ck_warning_operations_target_mm": ("warning_operations", "target_mm", "0"),
}


def insert(conn, table, row):
    conn.execute(text(f"INSERT INTO {table}({','.join(row)}) VALUES ({','.join(row.values())})"))


def test_value_constraints_reject_invalid_values():
    assert set(INVALID) == VALUE_CHECKS
    schema = "migration_test_" + uuid4().hex
    admin = create_engine(database_url())
    options = "-csearch_path=" + schema
    isolated = create_engine(database_url(), connect_args={"options": options})
    env = dict(os.environ, PGOPTIONS=options)
    with admin.begin() as conn:
        conn.execute(CreateSchema(schema))
    try:
        subprocess.run(["alembic", "upgrade", "head"], check=True, env=env)
        with isolated.begin() as conn:
            # alembic check does not compare CHECK constraints; compare the names directly.
            declared = {c.name for t in Base.metadata.tables.values() for c in t.constraints
                        if isinstance(c, CheckConstraint) and c.name and c.name.startswith("ck_")}
            stored = {name for name in stored_checks(conn, schema) if name.startswith("ck_")}
            assert declared == stored and VALUE_CHECKS <= stored
            for statement in PARENTS:
                conn.execute(text(statement))
            for name, (table, column, bad) in INVALID.items():
                accepted = conn.begin_nested()
                insert(conn, table, VALID[table])
                accepted.rollback()
                with pytest.raises(IntegrityError) as rejected:
                    with conn.begin_nested():
                        insert(conn, table, VALID[table] | {column: bad})
                assert rejected.value.orig.diag.constraint_name == name, (name, rejected.value)
    finally:
        isolated.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()
