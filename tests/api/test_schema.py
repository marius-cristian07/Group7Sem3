"""The database schema built by the migrations."""
from alembic import command


def test_migrations_build_exactly_the_schema_the_code_expects(migrations):
    command.check(migrations)  # raises if the models and the migrated database differ
