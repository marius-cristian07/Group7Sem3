"""Exercise the 001 → 002 upgrade independently of the running polling worker."""
import os
import subprocess
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.schema import CreateSchema, DropSchema

from src.config import database_url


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
        subprocess.run(["alembic","upgrade","008"],check=True,env=env)
        with isolated.connect() as conn:
            assert conn.scalar(text("select count(*) from desks")) == 5
            assert conn.scalar(text("select count(*) from desk_commands")) == 1
            assert conn.scalar(text("select count(*) from reminders")) == 1
            assert conn.scalar(text("select count(*) from desk_errors")) == 5
            assert conn.scalar(text("select version_num from alembic_version")) == "008"
    finally:
        isolated.dispose()
        with admin.begin() as conn:
            conn.execute(DropSchema(schema, cascade=True))
        admin.dispose()
