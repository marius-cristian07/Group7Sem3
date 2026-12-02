"""Retain discovery, observation boundaries and deduplicated source errors."""
from alembic import op
import sqlalchemy as sa

revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade():
    for table in ("desks", "desk_readings"):
        op.add_column(table, sa.Column("continuity", sa.String()))
        op.execute(f"UPDATE {table} SET continuity = CASE WHEN available THEN 'fresh' ELSE 'offline' END")
        op.alter_column(table, "continuity", nullable=False)
    for name in ("last_discovered_at", "last_sample_at"):
        op.add_column("desks", sa.Column(name, sa.DateTime(timezone=True)))
    op.add_column("desks", sa.Column("source_epoch", sa.String()))
    op.execute("""UPDATE desks SET source_epoch = 'initial',
               last_sample_at = (SELECT max(observed_at) FROM desk_readings r WHERE r.desk_id = desks.desk_id)""")
    op.alter_column("desks", "source_epoch", nullable=False)
    op.alter_column("desks", "last_seen_at", nullable=True)
    # Stage 1 assigned successive columns on row zero.
    op.execute("UPDATE desks SET y = x / 4, x = x % 4 WHERE y = 0 AND x >= 4")
    op.create_table(
        "desk_errors",
        sa.Column("desk_id", sa.String(), sa.ForeignKey("desks.desk_id"), primary_key=True),
        sa.Column("generation", sa.Integer(), primary_key=True),
        sa.Column("source_time_s", sa.Integer(), primary_key=True),
        sa.Column("error_code", sa.Integer(), primary_key=True),
        sa.Column("first_observed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_desk_errors_observed", "desk_errors", ["first_observed_at"])


def downgrade():
    # The 001 NOT NULL constraint intentionally rejects never-observed identities.
    op.alter_column("desks", "last_seen_at", nullable=False)
    op.drop_table("desk_errors")
    for name in ("source_epoch", "last_sample_at", "last_discovered_at", "continuity"):
        op.drop_column("desks", name)
    op.drop_column("desk_readings", "continuity")
