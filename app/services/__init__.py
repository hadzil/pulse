from datetime import datetime, timezone
import logging
import re

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError

from app.models import ListShare, Task, TodoList, User
from app.security import passwords, valid_password

logger = logging.getLogger(__name__)


class RuleError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def normalize_email(email):
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise RuleError("Enter a valid email address.")
    return email


def clean_title(title, limit):
    title = title.strip()
    if not 1 <= len(title) <= limit:
        raise RuleError(f"Enter a title between 1 and {limit} characters.")
    return title


class Pulse:
    def __init__(self, db, analytics):
        self.db = db
        self.analytics = analytics

    def _commit(self, event, user_id, **properties):
        self.db.commit()
        try:
            self.analytics.record(
                event, user_id, occurred_at=datetime.now(timezone.utc), **properties
            )
        except Exception:
            logger.warning("Analytics recording failed for %s.", event)

    def register(self, email, password):
        email = normalize_email(email)
        if not 12 <= len(password) <= 128:
            raise RuleError("Use a password between 12 and 128 characters.")
        user = User(email=email, password_hash=passwords.hash(password))
        self.db.add(user)
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise RuleError("This email is already registered.", 409) from exc
        user_id = user.id
        self._commit("signed_up", user_id)
        return user_id

    def login(self, email, password):
        user = self.db.scalar(select(User).where(User.email == email.strip().lower()))
        if not valid_password(user.password_hash if user else None, password):
            raise RuleError("Invalid email or password.", 401)
        return user.id

    def actor(self, user_id):
        user = self.db.get(User, user_id) if isinstance(user_id, int) else None
        if user is None:
            raise RuleError("Please sign in.", 401)
        return user

    def lists(self, user_id):
        self.actor(user_id)
        shared = select(ListShare.list_id).where(ListShare.recipient_id == user_id)
        return self.db.scalars(
            select(TodoList)
            .where((TodoList.owner_id == user_id) | TodoList.id.in_(shared))
            .order_by(TodoList.id)
        ).all()

    def _list(self, user_id, list_id, *, owner_only=False):
        self.actor(user_id)
        todo_list = self.db.get(TodoList, list_id)
        if todo_list is None:
            raise RuleError("List not found.", 404)
        if todo_list.owner_id != user_id:
            if owner_only or self.db.get(ListShare, (list_id, user_id)) is None:
                raise RuleError("You do not have access to this action.", 403)
        return todo_list

    def view_list(self, user_id, list_id):
        todo_list = self._list(user_id, list_id)
        tasks = self.db.scalars(
            select(Task).where(Task.list_id == list_id).order_by(Task.id)
        ).all()
        return todo_list, tasks

    def sharing_recipients(self, user_id, list_id):
        self._list(user_id, list_id, owner_only=True)
        return self.db.scalars(
            select(User.email)
            .join(ListShare, ListShare.recipient_id == User.id)
            .where(ListShare.list_id == list_id)
            .order_by(User.email)
        ).all()

    def create_list(self, user_id, title):
        self.actor(user_id)
        todo_list = TodoList(owner_id=user_id, title=clean_title(title, 120))
        self.db.add(todo_list)
        self.db.flush()
        list_id = todo_list.id
        self._commit("list_created", user_id, list_id=list_id)
        return list_id

    def add_task(self, user_id, list_id, title, due_date=None):
        self._list(user_id, list_id, owner_only=True)
        task = Task(list_id=list_id, title=clean_title(title, 200), due_date=due_date)
        self.db.add(task)
        self.db.flush()
        task_id = task.id
        self._commit("task_added", user_id, list_id=list_id, task_id=task_id)
        return task_id

    def _owned_task(self, user_id, list_id, task_id, *, lock=False):
        self._list(user_id, list_id, owner_only=True)
        task = self.db.get(Task, task_id, populate_existing=lock, with_for_update=lock)
        if task is None or task.list_id != list_id:
            raise RuleError("Task not found.", 404)
        return task

    def complete_task(self, user_id, list_id, task_id):
        task = self._owned_task(user_id, list_id, task_id, lock=True)
        if not task.completed:
            task.completed = True
            self._commit("task_completed", user_id, list_id=list_id, task_id=task_id)

    def _lock_user(self, user_id):
        self.actor(user_id)
        return self.db.get(User, user_id, populate_existing=True, with_for_update=True)

    def share(self, user_id, list_id, email):
        self._list(user_id, list_id, owner_only=True)
        owner = self._lock_user(user_id)
        recipient = self.db.scalar(select(User).where(User.email == normalize_email(email)))
        if recipient is None:
            raise RuleError("No registered user has this email.", 404)
        if recipient.id == user_id:
            raise RuleError("You already own this list.")
        if self.db.get(ListShare, (list_id, recipient.id)) is not None:
            return

        # The owner lock serializes sharing requests across all lists they own.
        shared_lists = select(ListShare.list_id).join(TodoList).where(
            TodoList.owner_id == user_id
        )
        already_shared = self.db.scalar(select(exists(shared_lists.where(
            ListShare.list_id == list_id
        ))))
        if owner.plan == "free" and not already_shared and self.db.scalar(
            select(exists(shared_lists))
        ):
            raise RuleError("The free plan can share one list. Upgrade to share more.", 403)
        recipient_id = recipient.id
        self.db.add(ListShare(list_id=list_id, recipient_id=recipient_id))
        self._commit("list_shared", user_id, list_id=list_id, recipient_id=recipient_id)

    def upgrade(self, user_id):
        user = self._lock_user(user_id)
        if user.plan == "free":
            user.plan = "paid"
            self._commit("upgraded", user_id)

    def set_reminder(self, user_id, list_id, task_id, reminder_at):
        task = self._owned_task(user_id, list_id, task_id, lock=True)
        if self.actor(user_id).plan != "paid":
            raise RuleError("Reminders require the paid plan.", 403)
        if reminder_at is not None:
            if reminder_at.utcoffset() is None:
                raise RuleError("Provide a reminder time with a UTC offset.")
            reminder_at = reminder_at.astimezone(timezone.utc)
        task.reminder_at = reminder_at
        self.db.commit()

