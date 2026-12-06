"""Reject values the application never writes in closed-value and height columns."""
from alembic import op

revision = "008"
down_revision = "007"
branch_labels = None
depends_on = None

STATES = "'warning','countdown','dispatch_reserved','moving','uncertain','completed','blocked','no_op','cancelled','failed','reviewed'"
CONTINUITY = "'unknown','fresh','stale','offline'"

CONSTRAINTS = (
    ("ck_desks_continuity", "desks", f"continuity IN ({CONTINUITY})"),
    ("ck_desks_baseline_posture", "desks", "baseline_posture IN ('seated','standing')"),
    ("ck_desks_min_mm", "desks", "min_mm > 0"),
    ("ck_desks_max_mm", "desks", "max_mm > min_mm"),
    ("ck_desk_readings_continuity", "desk_readings", f"continuity IN ({CONTINUITY})"),
    ("ck_desk_readings_baseline_posture", "desk_readings", "baseline_posture IN ('seated','standing')"),
    ("ck_events_kind", "events",
     "kind IN ('movement_warning','sitting_reminder','diagnostic_warning','diagnostic_nudge')"),
    ("ck_events_response", "events", "response IN ('cancel','acknowledge','snooze','expired')"),
    ("ck_sitting_episodes_end_reason", "sitting_episodes",
     "end_reason IN ('standing','moving','error','unknown','stale','offline','preferences_changed','released')"),
    ("ck_reminders_response", "reminders", "response IN ('acknowledge','snooze','expired')"),
    ("ck_desk_commands_state", "desk_commands", f"state IN ({STATES})"),
    ("ck_desk_commands_source", "desk_commands", "source IN ('manager','personal')"),
    ("ck_desk_commands_target_mm", "desk_commands", "target_mm > 0"),
    ("ck_command_history_state", "command_history", f"state IN ({STATES})"),
    ("ck_warning_operations_leg", "warning_operations", "leg IN ('raise','return')"),
    ("ck_warning_operations_target_mm", "warning_operations", "target_mm > 0"),
)


def upgrade():
    # Plain ADD CONSTRAINT validates every existing row; a violation aborts the upgrade.
    for name, table, condition in CONSTRAINTS:
        op.create_check_constraint(name, table, condition)


def downgrade():
    for name, table, _ in reversed(CONSTRAINTS):
        op.drop_constraint(name, table, type_="check")
