"""Claim-scoped sitting episodes and durable reminder occurrences."""
from alembic import op

revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE sitting_episodes (
        episode_id uuid PRIMARY KEY, claim_id uuid NOT NULL REFERENCES desk_claims,
        started_at timestamptz NOT NULL, last_valid_at timestamptz NOT NULL,
        ended_at timestamptz, end_reason varchar,
        CONSTRAINT uq_episode_claim UNIQUE (episode_id, claim_id))""")
    op.execute("CREATE UNIQUE INDEX uq_open_episode ON sitting_episodes(claim_id) WHERE ended_at IS NULL")
    op.execute("""CREATE TABLE reminders (
        reminder_id uuid PRIMARY KEY, episode_id uuid NOT NULL, claim_id uuid NOT NULL,
        seq integer NOT NULL CHECK (seq > 0), due_at timestamptz NOT NULL, sent_at timestamptz NOT NULL,
        delivered_at timestamptz, response varchar, response_at timestamptz,
        FOREIGN KEY (episode_id, claim_id) REFERENCES sitting_episodes (episode_id, claim_id),
        CONSTRAINT uq_reminder_sequence UNIQUE (episode_id, seq))""")
    op.create_foreign_key("fk_event_reminder", "events", "reminders", ["reminder_id"], ["reminder_id"])
    op.create_unique_constraint("uq_event_reminder", "events", ["reminder_id"])


def downgrade():
    op.drop_constraint("uq_event_reminder", "events")
    op.drop_constraint("fk_event_reminder", "events")
    op.drop_table("reminders")
    op.drop_table("sitting_episodes")
