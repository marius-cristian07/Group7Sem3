"""Account identity, revocable sessions and exclusive desk ownership."""
from alembic import op
import sqlalchemy as sa


revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("users",
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("sit_mm", sa.Integer(), nullable=False, server_default="720"),
        sa.Column("stand_mm", sa.Integer(), nullable=False, server_default="1150"),
        sa.Column("sit_limit_min", sa.Integer(), nullable=False, server_default="45"),
        sa.CheckConstraint("email = lower(trim(email)) AND email <> ''", name="ck_normalized_email"),
        sa.CheckConstraint("role IN ('manager','employee')", name="ck_user_role"),
        sa.CheckConstraint("sit_mm >= 680 AND sit_mm < stand_mm AND stand_mm <= 1320 AND sit_limit_min > 0",
                           name="ck_preferences"))
    op.create_table("login_sessions",
        sa.Column("session_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_login_sessions_expires_at", "login_sessions", ["expires_at"])
    op.create_table("desk_claims",
        sa.Column("claim_id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("desk_id", sa.String(), sa.ForeignKey("desks.desk_id"), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("interpretation_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True)))
    for column, index in (("desk_id", "uq_active_desk"), ("user_id", "uq_active_user")):
        op.create_index(index, "desk_claims", [column], unique=True,
                        postgresql_where=sa.text("released_at IS NULL"))


def downgrade():
    op.drop_table("desk_claims")
    op.drop_table("login_sessions")
    op.drop_table("users")
