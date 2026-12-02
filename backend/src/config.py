import os
from sqlalchemy import URL


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ.get("DB_HOST", "database"),
        port=5432,
        database=os.environ["DB_NAME"],
    )
