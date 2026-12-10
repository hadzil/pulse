import os

from sqlalchemy import URL


def database_url():
    return os.getenv("DATABASE_URL") or URL.create(
        "postgresql+psycopg",
        username=os.getenv("PGUSER", "pulse"),
        password=os.getenv("PGPASSWORD"),
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        database=os.getenv("PGDATABASE", "pulse"),
    )
