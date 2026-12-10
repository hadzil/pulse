import os
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import make_engine
from app.models import DemoSeed, ListShare, Task, TodoList, User
from app.security import passwords


def seed_demo(engine, password):
    if not 12 <= len(password) <= 128:
        raise ValueError("DEMO_PASSWORD must be between 12 and 128 characters.")

    with Session(engine) as db, db.begin():
        if db.get(DemoSeed, "phase-1") is not None:
            return False
        # A unique marker claims this seed in the same transaction as the data.
        try:
            db.add(DemoSeed(name="phase-1"))
            db.flush()
        except IntegrityError:
            db.rollback()
            return False

        emails = ("alice@example.com", "bob@example.com", "carol@example.com")
        if db.scalar(select(User.id).where(User.email.in_(emails))) is not None:
            raise ValueError("A demo email is already registered. Use a fresh demo database.")

        alice, bob, carol = [
            User(email=email, password_hash=passwords.hash(password), plan=plan)
            for email, plan in zip(emails, ("free", "free", "paid"), strict=True)
        ]
        db.add_all([alice, bob, carol])
        db.flush()
        shared = TodoList(owner_id=alice.id, title="Launch checklist")
        private = TodoList(owner_id=alice.id, title="Personal errands")
        db.add_all([shared, private])
        db.flush()
        db.add_all([
            ListShare(list_id=shared.id, recipient_id=bob.id),
            Task(list_id=shared.id, title="Draft the release notes", completed=True),
            Task(list_id=shared.id, title="Review the checklist", due_date=date(2030, 1, 15)),
            Task(list_id=private.id, title="Pick up groceries"),
        ])
    return True


if __name__ == "__main__":
    engine = make_engine()
    try:
        created = seed_demo(engine, os.environ["DEMO_PASSWORD"])
        print("Demo data created." if created else "Demo data already exists.")
    finally:
        engine.dispose()
