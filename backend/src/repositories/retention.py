"""Prune completed work under the same advisory lock as dispatch and scheduler ticks."""
from sqlalchemy import text


async def prune(session, now):
    async def execute(sql):
        await session.execute(text(sql), {"now": now})

    # Keep a short grace period for in-flight HTTP replies and USB retransmissions.
    await execute("""CREATE TEMP TABLE retired_runs ON COMMIT DROP AS
        SELECT r.id FROM cleaning_runs r WHERE r.start_at < :now - interval '1 hour'
        AND r.id <> (SELECT id FROM cleaning_runs ORDER BY start_at DESC,id DESC LIMIT 1)
        AND NOT return_pending AND reason IS DISTINCT FROM 'return_decision_required'
        AND NOT EXISTS (SELECT FROM warning_operations o JOIN desk_commands c ON c.operation_id=o.id
            WHERE o.run_id=r.id AND (c.updated_at >= :now - interval '1 hour' OR
            c.state IN ('warning','countdown','dispatch_reserved','moving','uncertain','failed')))
        LIMIT 100""")
    await execute("""CREATE TEMP TABLE retired_commands ON COMMIT DROP AS
        SELECT c.command_id FROM desk_commands c WHERE
        c.state IN ('completed','cancelled','no_op','blocked','reviewed')
        AND (c.operation_id IN (SELECT id FROM warning_operations WHERE run_id IN (SELECT id FROM retired_runs))
        OR (c.operation_id IS NULL AND c.updated_at < :now - interval '1 hour'
            AND EXISTS (SELECT FROM desk_commands newer WHERE newer.desk_id=c.desk_id
                        AND newer.created_at>c.created_at)))
        AND NOT EXISTS (SELECT FROM run_desks rd JOIN cleaning_runs r ON r.id=rd.run_id
            WHERE rd.desk_id=c.desk_id AND r.start_at<=c.created_at AND
            (r.return_pending OR r.reason='return_decision_required' OR EXISTS (
             SELECT FROM desk_commands active WHERE active.command_id=rd.return_id
             AND active.state IN ('warning','countdown','dispatch_reserved','moving','uncertain'))))""")
    # Keep entire group if one of its commands still proves an intervening move.
    await execute("""DELETE FROM retired_runs r WHERE EXISTS (SELECT FROM warning_operations o
        JOIN desk_commands c ON c.operation_id=o.id WHERE o.run_id=r.id AND c.command_id NOT IN
        (SELECT command_id FROM retired_commands))""")
    await execute("""DELETE FROM retired_commands t USING desk_commands c, warning_operations o
        WHERE t.command_id=c.command_id AND c.operation_id=o.id AND o.run_id NOT IN (SELECT id FROM retired_runs)""")
    await execute("""INSERT INTO processed_requests SELECT actor,'run',request_id,id,
        CASE WHEN schedule_id IS NULL THEN settings ELSE jsonb_build_object('schedule_id',schedule_id) END
        FROM cleaning_runs WHERE id IN (SELECT id FROM retired_runs) AND request_id IS NOT NULL""")
    await execute("""INSERT INTO processed_requests SELECT actor_id,'command',client_request_id,command_id,
        jsonb_build_object('desk_id',desk_id,'target_mm',target_mm) FROM desk_commands
        WHERE command_id IN (SELECT command_id FROM retired_commands)""")
    await execute("DELETE FROM run_desks WHERE run_id IN (SELECT id FROM retired_runs)")
    await execute("DELETE FROM command_history WHERE command_id IN (SELECT command_id FROM retired_commands)")
    await execute("""UPDATE desk_commands SET pico_event_id=NULL,dashboard_event_id=NULL
        WHERE command_id IN (SELECT command_id FROM retired_commands)""")
    await execute("""DELETE FROM events WHERE command_id IN (SELECT command_id FROM retired_commands)
        OR operation_id IN (SELECT id FROM warning_operations WHERE run_id IN (SELECT id FROM retired_runs))""")
    await execute("DELETE FROM desk_commands WHERE command_id IN (SELECT command_id FROM retired_commands)")
    await execute("DELETE FROM warning_operations WHERE run_id IN (SELECT id FROM retired_runs)")
    await execute("DELETE FROM cleaning_runs WHERE id IN (SELECT id FROM retired_runs)")
    await execute("""DELETE FROM command_history h USING desk_commands c WHERE h.command_id=c.command_id
        AND c.state='completed' AND c.observed_mm IS NOT NULL""")
    await execute("""DELETE FROM events WHERE kind LIKE 'diagnostic_%' AND expires_at < :now - interval '1 hour'""")
    ended = "SELECT episode_id FROM sitting_episodes WHERE ended_at < :now - interval '1 hour'"
    await execute(f"DELETE FROM events WHERE reminder_id IN (SELECT reminder_id FROM reminders WHERE episode_id IN ({ended}))")
    await execute(f"DELETE FROM reminders WHERE episode_id IN ({ended})")
    await execute(f"DELETE FROM sitting_episodes WHERE episode_id IN ({ended})")
    await execute("""DELETE FROM desk_claims d WHERE released_at < :now - interval '1 hour'
        AND NOT EXISTS (SELECT FROM sitting_episodes s WHERE s.claim_id=d.claim_id)
        AND NOT EXISTS (SELECT FROM desk_commands c WHERE c.claim_id=d.claim_id)
        AND NOT EXISTS (SELECT FROM run_desks rd JOIN cleaning_runs r ON r.id=rd.run_id
            WHERE rd.claim_id=d.claim_id OR (rd.desk_id=d.desk_id AND d.released_at>=r.start_at
            AND (r.return_pending OR r.reason='return_decision_required' OR EXISTS (
                SELECT FROM desk_commands c WHERE c.command_id=rd.return_id AND
                c.state IN ('warning','countdown','dispatch_reserved','moving','uncertain')))))""")
