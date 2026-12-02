"""Store the latest desk state and its UTC observations."""
from alembic import op
import sqlalchemy as sa

revision = "001"
down_revision = None
branch_labels = None
depends_on = None


def telemetry_columns():
    return [
        sa.Column("height_mm", sa.Integer()),
        sa.Column("speed_mm_s", sa.Integer()),
        sa.Column("source_status", sa.String()),
        sa.Column("position_lost", sa.Boolean()),
        sa.Column("overload_up", sa.Boolean()),
        sa.Column("overload_down", sa.Boolean()),
        sa.Column("anti_collision", sa.Boolean()),
        sa.Column("activations", sa.Integer()),
        sa.Column("sit_stand_count", sa.Integer()),
        sa.Column("baseline_posture", sa.String()),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
    ]


def upgrade():
    op.create_table(
        "desks",
        sa.Column("desk_id", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("manufacturer", sa.String(), nullable=False),
        sa.Column("zone", sa.String(), nullable=False),
        sa.Column("x", sa.Integer(), nullable=False),
        sa.Column("y", sa.Integer(), nullable=False),
        sa.Column("min_mm", sa.Integer(), nullable=False),
        sa.Column("max_mm", sa.Integer(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        *telemetry_columns(),
        sa.UniqueConstraint("x", "y", name="uq_desks_grid"),
    )
    op.create_table(
        "desk_readings",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("desk_id", sa.String(), sa.ForeignKey("desks.desk_id"), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        *telemetry_columns(),
    )
    op.create_index("ix_desk_readings_desk_time", "desk_readings", ["desk_id", "observed_at"])


def downgrade():
    op.drop_table("desk_readings")
    op.drop_table("desks")
