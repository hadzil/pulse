from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session

from app.config import database_url


class Base(DeclarativeBase):
    pass


def make_engine(url=None):
    return create_engine(url or database_url(), pool_pre_ping=True)


def get_db(request: Request):
    with Session(request.app.state.engine) as db:
        yield db

