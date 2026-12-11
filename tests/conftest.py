import os

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.db import Base


@pytest.fixture(autouse=True)
def disable_external_analytics(monkeypatch):
    monkeypatch.setenv("POSTHOG_PROJECT_API_KEY", "")


@pytest.fixture
def engine(tmp_path):
    url = os.getenv("PULSE_TEST_DATABASE_URL")
    if url is not None:
        # This URL must point to a dedicated disposable test database.
        engine = create_engine(url)
    else:
        engine = create_engine(f"sqlite:///{tmp_path / 'pulse.db'}")

        @event.listens_for(engine, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys = ON")

    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        if url is not None:
            Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def db(engine):
    with Session(engine) as session:
        yield session
