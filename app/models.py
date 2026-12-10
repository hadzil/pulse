from datetime import date, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("plan IN ('free', 'paid')"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    plan: Mapped[str] = mapped_column(String(4), default="free")


class TodoList(Base):
    __tablename__ = "todo_lists"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(120))


class ListShare(Base):
    __tablename__ = "list_shares"

    list_id: Mapped[int] = mapped_column(ForeignKey("todo_lists.id"), primary_key=True)
    recipient_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"), primary_key=True, index=True
    )


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    list_id: Mapped[int] = mapped_column(ForeignKey("todo_lists.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    due_date: Mapped[date | None]
    completed: Mapped[bool] = mapped_column(default=False)
    reminder_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

class DemoSeed(Base):
    __tablename__ = "demo_seeds"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
