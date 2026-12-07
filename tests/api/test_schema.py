# the database the migration builds matches the models
from alembic import command


def test_migrations_build_exactly_the_schema_the_code_expects(migrations):
    command.check(migrations)
