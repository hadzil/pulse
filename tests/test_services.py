from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from threading import Barrier

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics import NoopAnalytics
from app.models import ListShare, Task, TodoList, User
from app.seed import seed_demo
from app.services import Pulse, RuleError

PASSWORD = "synthetic-test-password"


def accounts(pulse):
    return [pulse.register(f"{name}@example.com", PASSWORD) for name in ("a", "b", "c")]


def test_registration_and_login(db):
    pulse = Pulse(db, NoopAnalytics())
    user_id = pulse.register(" Alice@Example.com ", PASSWORD)
    user = db.get(User, user_id)
    assert user.plan == "free"
    assert user.password_hash.startswith("$argon2id$")
    assert pulse.login("ALICE@example.com", PASSWORD) == user_id
    with pytest.raises(RuleError, match="Invalid"):
        pulse.login("alice@example.com", "wrong")
    with pytest.raises(RuleError, match="already registered"):
        pulse.register("alice@example.com", PASSWORD)


def test_one_distinct_shared_list_until_upgrade(db):
    pulse = Pulse(db, NoopAnalytics())
    alice, bob, carol = accounts(pulse)
    first = pulse.create_list(alice, "First")
    second = pulse.create_list(alice, "Second")
    for email in ("b@example.com", "c@example.com", "b@example.com"):
        pulse.share(alice, first, email)
    with pytest.raises(RuleError, match="share one list"):
        pulse.share(alice, second, "b@example.com")
    db.rollback()
    pulse.upgrade(alice)
    pulse.share(alice, second, "b@example.com")
    assert [item.id for item in pulse.lists(bob)] == [first, second]
    assert [item.id for item in pulse.lists(carol)] == [first]
    assert db.scalar(select(func.count()).select_from(ListShare)) == 3


def test_permissions_and_task_lifecycle(db):
    pulse = Pulse(db, NoopAnalytics())
    alice, bob, carol = accounts(pulse)
    first = pulse.create_list(alice, "First")
    second = pulse.create_list(alice, "Second")
    due_date = date(2030, 1, 15)
    task = pulse.add_task(alice, first, "A task", due_date)
    pulse.share(alice, first, "b@example.com")
    assert pulse.view_list(bob, first)[1][0].due_date == due_date
    for action in (
        lambda: pulse.view_list(carol, first),
        lambda: pulse.add_task(bob, first, "Forbidden"),
        lambda: pulse.complete_task(bob, first, task),
        lambda: pulse.share(bob, first, "c@example.com"),
        lambda: pulse.complete_task(alice, second, task),
        lambda: pulse.set_reminder(bob, first, task, None),
        lambda: pulse.create_list(None, "Anonymous"),
    ):
        with pytest.raises(RuleError):
            action()
    pulse.complete_task(alice, first, task)
    assert db.get(Task, task).completed


def test_reminders_are_paid_and_stored_in_utc(db):
    pulse = Pulse(db, NoopAnalytics())
    alice, _, _ = accounts(pulse)
    list_id = pulse.create_list(alice, "First")
    task_id = pulse.add_task(alice, list_id, "A task")
    reminder = datetime(2030, 1, 15, 15, tzinfo=timezone(timedelta(hours=2)))
    with pytest.raises(RuleError, match="paid plan"):
        pulse.set_reminder(alice, list_id, task_id, reminder)
    db.rollback()
    pulse.upgrade(alice)
    pulse.set_reminder(alice, list_id, task_id, reminder)
    stored = db.get(Task, task_id).reminder_at
    # SQLite drops offsets. PostgreSQL returns an aware timestamp.
    assert stored.replace(tzinfo=stored.tzinfo or timezone.utc) == datetime(
        2030, 1, 15, 13, tzinfo=timezone.utc
    )
    pulse.set_reminder(alice, list_id, task_id, None)
    assert db.get(Task, task_id).reminder_at is None


def test_analytics_observes_committed_rows_and_skips_failed_or_noop_writes(db, engine):
    events = []

    class Recorder:
        def record(self, name, user_id, *, occurred_at, **properties):
            assert occurred_at.utcoffset() == timedelta(0)
            with Session(engine) as reader:
                assert reader.get(User, user_id) is not None
                if "list_id" in properties:
                    assert reader.get(TodoList, properties["list_id"]) is not None
                if "task_id" in properties:
                    task = reader.get(Task, properties["task_id"])
                    assert task is not None
                    assert task.completed == (name == "task_completed")
                if name == "list_shared":
                    assert reader.get(
                        ListShare, (properties["list_id"], properties["recipient_id"])
                    ) is not None
                if name == "upgraded":
                    assert reader.get(User, user_id).plan == "paid"
            events.append(name)

    alice, _, _ = accounts(Pulse(db, NoopAnalytics()))
    pulse = Pulse(db, Recorder())
    pulse.register("d@example.com", PASSWORD)
    list_id = pulse.create_list(alice, "First")
    task_id = pulse.add_task(alice, list_id, "A task")
    pulse.complete_task(alice, list_id, task_id)
    pulse.complete_task(alice, list_id, task_id)
    pulse.share(alice, list_id, "b@example.com")
    pulse.share(alice, list_id, "b@example.com")
    pulse.upgrade(alice)
    pulse.upgrade(alice)
    with pytest.raises(RuleError):
        pulse.register("a@example.com", PASSWORD)
    assert events == [
        "signed_up", "list_created", "task_added",
        "task_completed", "list_shared", "upgraded",
    ]


def test_demo_seed_is_repeatable_and_alice_has_reached_limit(engine, db):
    assert seed_demo(engine, PASSWORD)
    assert not seed_demo(engine, PASSWORD)
    pulse = Pulse(db, NoopAnalytics())
    alice = pulse.login("alice@example.com", PASSWORD)
    assert pulse.actor(alice).plan == "free"
    assert len(pulse.lists(alice)) == 2
    assert db.scalar(select(func.count()).select_from(User)) == 3
    assert db.scalar(select(func.count()).select_from(Task)) == 3
    private = next(item for item in pulse.lists(alice) if item.title == "Personal errands")
    with pytest.raises(RuleError, match="share one list"):
        pulse.share(alice, private.id, "carol@example.com")


def test_concurrent_shares_cannot_bypass_free_limit(db, engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("Requires PostgreSQL row locking.")

    pulse = Pulse(db, NoopAnalytics())
    alice, _, _ = accounts(pulse)
    lists = [pulse.create_list(alice, name) for name in ("First", "Second")]
    barrier = Barrier(2)

    def attempt(list_id):
        with Session(engine) as session:
            barrier.wait(timeout=10)
            try:
                Pulse(session, NoopAnalytics()).share(alice, list_id, "b@example.com")
            except RuleError as error:
                assert error.status == 403
                return False
            return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, lists)) == [False, True]
