"""The SmartOffice schema: eleven tables (the models are in src/repositories/models.py).

This single baseline replaces migrations 001-007. A database built by those
cannot be upgraded; Compose now uses a new volume, so it starts empty.

It also writes the three demo accounts with the passwords in the README. Passwords are stored as plain
text on purpose: this is a local demo.
"""
from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision = "001"
down_revision = None
branch_labels = None
depends_on = None

DEMO_ACCOUNTS = [
    ("manager@smartoffice.test", "demo-manager-password", "manager"),
    ("alex@smartoffice.test", "demo-alex-password", "employee"),
    ("sam@smartoffice.test", "demo-sam-password", "employee"),
]


def upgrade():
    op.create_table('desks',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('name', sa.String(), nullable=False),
    sa.Column('x', sa.Integer(), nullable=False),
    sa.Column('y', sa.Integer(), nullable=False),
    sa.Column('min_mm', sa.Integer(), nullable=False),
    sa.Column('max_mm', sa.Integer(), nullable=False),
    sa.Column('height_mm', sa.Integer(), nullable=True),
    sa.Column('speed_mm_s', sa.Integer(), nullable=True),
    sa.Column('source_status', sa.String(), nullable=True),
    sa.Column('position_lost', sa.Boolean(), nullable=True),
    sa.Column('overload_up', sa.Boolean(), nullable=True),
    sa.Column('overload_down', sa.Boolean(), nullable=True),
    sa.Column('anti_collision', sa.Boolean(), nullable=True),
    sa.Column('activations', sa.Integer(), nullable=True),
    sa.Column('sit_stand_count', sa.Integer(), nullable=True),
    sa.Column('generation', sa.Integer(), nullable=False),
    sa.Column('continuity', sa.String(), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('read_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('prior_stationary_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_activity_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_fault_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_gap_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_lost_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("continuity IN ('unknown', 'fresh', 'stale', 'offline')", name='ck_desks_continuity'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('x', 'y', name='uq_desks_grid')
    )
    users = op.create_table('users',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('email', sa.String(), nullable=False),
    sa.Column('password', sa.String(), nullable=False),
    sa.Column('role', sa.String(), nullable=False),
    sa.Column('sit_mm', sa.Integer(), server_default='720', nullable=False),
    sa.Column('stand_mm', sa.Integer(), server_default='1150', nullable=False),
    sa.Column('sit_limit_min', sa.Integer(), server_default='45', nullable=False),
    sa.CheckConstraint("email = lower(trim(email)) AND email <> ''", name='ck_users_email'),
    sa.CheckConstraint("role IN ('manager', 'employee')", name='ck_users_role'),
    sa.CheckConstraint('sit_mm >= 680 AND sit_mm < stand_mm AND stand_mm <= 1320 AND sit_limit_min > 0', name='ck_users_preferences'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email')
    )
    op.bulk_insert(users, [dict(id=uuid4(), email=email, password=password, role=role)
                           for email, password, role in DEMO_ACCOUNTS])
    op.create_table('desk_claims',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('desk_id', sa.String(), nullable=False),
    sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('interpretation_started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('released_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['desk_id'], ['desks.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_active_desk', 'desk_claims', ['desk_id'], unique=True, postgresql_where=sa.text('released_at IS NULL'))
    op.create_index('uq_active_user', 'desk_claims', ['user_id'], unique=True, postgresql_where=sa.text('released_at IS NULL'))
    op.create_table('desk_errors',
    sa.Column('desk_id', sa.String(), nullable=False),
    sa.Column('generation', sa.Integer(), nullable=False),
    sa.Column('source_time_s', sa.Integer(), nullable=False),
    sa.Column('error_code', sa.Integer(), nullable=False),
    sa.Column('first_observed_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['desk_id'], ['desks.id'], ),
    sa.PrimaryKeyConstraint('desk_id', 'generation', 'source_time_s', 'error_code')
    )
    op.create_index('ix_desk_errors_observed', 'desk_errors', ['first_observed_at'], unique=False)
    op.create_table('login_sessions',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('is_operator', sa.Boolean(), server_default=sa.text('false'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_login_sessions_expires_at'), 'login_sessions', ['expires_at'], unique=False)
    op.create_index('uq_login_sessions_operator', 'login_sessions', ['is_operator'], unique=True, postgresql_where=sa.text('is_operator'))
    op.create_table('schedules',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('creator_id', sa.Uuid(), nullable=False),
    sa.Column('weekdays', sa.ARRAY(sa.SmallInteger()), nullable=False),
    sa.Column('start_local', sa.String(), nullable=False),
    sa.Column('end_local', sa.String(), nullable=False),
    sa.Column('raise_mm', sa.Integer(), nullable=False),
    sa.Column('return_mm', sa.Integer(), nullable=False),
    sa.Column('active', sa.Boolean(), nullable=False),
    sa.Column('next_start_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('raise_mm BETWEEN 680 AND 1320 AND return_mm BETWEEN 680 AND 1320 AND return_mm < raise_mm', name='ck_schedules_heights'),
    sa.CheckConstraint('start_local <> end_local', name='ck_schedules_times'),
    sa.ForeignKeyConstraint(['creator_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('cleaning_runs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('schedule_id', sa.Uuid(), nullable=True),
    sa.Column('actor_id', sa.Uuid(), nullable=False),
    sa.Column('request_id', sa.Uuid(), nullable=True),
    sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('start_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('return_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('raise_mm', sa.Integer(), nullable=False),
    sa.Column('return_mm', sa.Integer(), nullable=True),
    sa.Column('reason', sa.String(), nullable=True),
    sa.Column('return_pending', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['schedule_id'], ['schedules.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('actor_id', 'request_id'),
    sa.UniqueConstraint('schedule_id', 'scheduled_at')
    )
    op.create_table('sitting_episodes',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('claim_id', sa.Uuid(), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('last_valid_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('end_reason', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['claim_id'], ['desk_claims.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('uq_open_episode', 'sitting_episodes', ['claim_id'], unique=True, postgresql_where=sa.text('ended_at IS NULL'))
    op.create_table('desk_commands',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('actor_id', sa.Uuid(), nullable=False),
    sa.Column('session_id', sa.Uuid(), nullable=True),
    sa.Column('client_request_id', sa.Uuid(), nullable=False),
    sa.Column('desk_id', sa.String(), nullable=False),
    sa.Column('claim_id', sa.Uuid(), nullable=True),
    sa.Column('run_id', sa.Uuid(), nullable=True),
    sa.Column('leg', sa.String(), nullable=True),
    sa.Column('source', sa.String(), nullable=False),
    sa.Column('target_mm', sa.Integer(), nullable=False),
    sa.Column('generation', sa.Integer(), nullable=False),
    sa.Column('state', sa.String(), nullable=False),
    sa.Column('reason', sa.String(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('warned_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('cancel_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reserved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('accepted_mm', sa.Integer(), nullable=True),
    sa.Column('settled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('reviewer_id', sa.Uuid(), nullable=True),
    sa.Column('review_note', sa.String(), nullable=True),
    sa.CheckConstraint("leg IN ('raise', 'return')", name='ck_desk_commands_leg'),
    sa.CheckConstraint("session_id IS NOT NULL OR (run_id IS NOT NULL AND state IN ('skipped', 'blocked'))", name='ck_desk_commands_session'),
    sa.CheckConstraint("source IN ('personal', 'manager')", name='ck_desk_commands_source'),
    sa.CheckConstraint("state IN ('warning', 'countdown', 'dispatch_reserved', 'moving', 'uncertain', 'completed', 'failed', 'cancelled', 'blocked', 'no_op', 'reviewed', 'skipped')", name='ck_desk_commands_state'),
    sa.CheckConstraint('(run_id IS NULL) = (leg IS NULL)', name='ck_desk_commands_run_leg'),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['claim_id'], ['desk_claims.id'], ),
    sa.ForeignKeyConstraint(['desk_id'], ['desks.id'], ),
    sa.ForeignKeyConstraint(['reviewer_id'], ['users.id'], ),
    sa.ForeignKeyConstraint(['run_id'], ['cleaning_runs.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('actor_id', 'client_request_id', name='uq_command_request')
    )
    op.create_index('ix_desk_commands_run', 'desk_commands', ['run_id'], unique=False)
    op.create_index('uq_command_active_desk', 'desk_commands', ['desk_id'], unique=True, postgresql_where=sa.text("state IN ('warning', 'countdown', 'dispatch_reserved', 'moving', 'uncertain')"))
    op.create_table('command_history',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('command_id', sa.Uuid(), nullable=False),
    sa.Column('state', sa.String(), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reason', sa.String(), nullable=True),
    sa.ForeignKeyConstraint(['command_id'], ['desk_commands.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_command_history_command_id'), 'command_history', ['command_id'], unique=False)
    op.create_table('notifications',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(), nullable=False),
    sa.Column('command_id', sa.Uuid(), nullable=True),
    sa.Column('run_id', sa.Uuid(), nullable=True),
    sa.Column('leg', sa.String(), nullable=True),
    sa.Column('episode_id', sa.Uuid(), nullable=True),
    sa.Column('seq', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('pico_delivered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('dashboard_delivered_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('response', sa.String(), nullable=True),
    sa.Column('response_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("(kind = 'sitting_reminder') = (episode_id IS NOT NULL)", name='ck_notifications_kind_subject'),
    sa.CheckConstraint("kind IN ('movement_warning', 'sitting_reminder')", name='ck_notifications_kind'),
    sa.CheckConstraint("leg IN ('raise', 'return')", name='ck_notifications_leg'),
    sa.CheckConstraint("response IN ('cancel', 'acknowledge', 'snooze', 'expired')", name='ck_notifications_response'),
    sa.CheckConstraint('(command_id IS NOT NULL)::int + (run_id IS NOT NULL)::int + (episode_id IS NOT NULL)::int = 1', name='ck_notifications_one_subject'),
    sa.CheckConstraint('(run_id IS NULL) = (leg IS NULL) AND (episode_id IS NULL) = (seq IS NULL)', name='ck_notifications_subject_parts'),
    sa.ForeignKeyConstraint(['command_id'], ['desk_commands.id'], ),
    sa.ForeignKeyConstraint(['episode_id'], ['sitting_episodes.id'], ),
    sa.ForeignKeyConstraint(['run_id'], ['cleaning_runs.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('command_id', name='uq_notifications_command'),
    sa.UniqueConstraint('episode_id', 'seq', name='uq_notifications_reminder'),
    sa.UniqueConstraint('run_id', 'leg', name='uq_notifications_leg')
    )
    op.create_index(op.f('ix_notifications_expires_at'), 'notifications', ['expires_at'], unique=False)


def downgrade():
    for table in ("notifications", "command_history", "desk_commands", "sitting_episodes", "cleaning_runs",
                  "schedules", "login_sessions", "desk_errors", "desk_claims", "users", "desks"):
        op.drop_table(table)
