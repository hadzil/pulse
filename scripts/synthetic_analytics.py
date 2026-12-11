"""Generate and optionally upload Pulse's fictional November 2026 activity."""

import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import logging
import os
from pathlib import Path
from random import Random
from threading import Event as ThreadEvent
from uuid import NAMESPACE_URL, uuid5


DATASET = "pulse-synthetic-2026-11-v1"
SEED = 20261105
START = datetime(2026, 11, 5, tzinfo=timezone.utc)
END = datetime(2026, 11, 30, tzinfo=timezone.utc)
INCIDENT_START = datetime(2026, 11, 12, tzinfo=timezone.utc)
INCIDENT_END = datetime(2026, 11, 16, tzinfo=timezone.utc)
DEFAULT_HOST = "https://eu.i.posthog.com"
EVENT_TYPES = (
    "signed_up", "list_created", "task_added", "task_completed", "task_done",
    "list_shared", "upgraded",
)


@dataclass(frozen=True)
class AnalyticsEvent:
    name: str
    user_id: str
    timestamp: datetime
    uuid: str
    properties: dict[str, str | bool]


@dataclass
class UserActivity:
    user_id: str
    lists: list[str] = field(default_factory=list)
    tasks: deque[tuple[str, str]] = field(default_factory=deque)
    shares: dict[str, set[str]] = field(default_factory=dict)
    paid: bool = False


def generate_events() -> list[AnalyticsEvent]:
    random = Random(SEED)
    events = []
    users = []
    next_list = 1
    next_task = 1

    def emit(name, user, timestamp, **properties):
        event_id = uuid5(NAMESPACE_URL, f"{DATASET}/event/{len(events) + 1}")
        events.append(AnalyticsEvent(
            name, user.user_id, timestamp, str(event_id),
            {"synthetic": True, "synthetic_dataset": DATASET, **properties},
        ))

    for day_offset in range((END - START).days + 1):
        day = START + timedelta(days=day_offset)
        new_users = []
        for _ in range(50 if day_offset == 0 else 4):
            user = UserActivity(f"{DATASET}-user-{len(users) + 1:03}")
            users.append(user)
            new_users.append(user)
            emit("signed_up", user, day + timedelta(minutes=random.randrange(120)))

        active_count = random.randint(max(40, len(new_users)), min(60, len(users)))
        previous_users = users[:-len(new_users)]
        active = new_users + random.sample(previous_users, active_count - len(new_users))
        completions = [1] * active_count
        for _ in range(random.randint(80, 120) - active_count):
            completions[random.randrange(active_count)] += 1

        for user, task_count in zip(active, completions, strict=True):
            time = day + timedelta(minutes=random.randrange(6 * 60, 22 * 60))

            def action(name, **properties):
                nonlocal time
                time += timedelta(seconds=random.randint(5, 25))
                emit(name, user, time, **properties)

            if not user.lists or random.random() < 0.06:
                list_id = f"{DATASET}-list-{next_list:04}"
                next_list += 1
                user.lists.append(list_id)
                action("list_created", list_id=list_id)

            if not user.paid and random.random() < 0.025:
                user.paid = True
                action("upgraded")

            if random.random() < 0.15:
                shareable = user.lists if user.paid or not user.shares else list(user.shares)
                list_id = random.choice(shareable)
                existing = user.shares.get(list_id, set())
                recipients = [
                    other.user_id for other in users
                    if other is not user and other.user_id not in existing
                ]
                if recipients:
                    recipient_id = random.choice(recipients)
                    user.shares.setdefault(list_id, set()).add(recipient_id)
                    action("list_shared", list_id=list_id, recipient_id=recipient_id)

            backlog = random.randint(1, 3) if random.random() < 0.35 else 0
            for _ in range(max(0, task_count + backlog - len(user.tasks))):
                list_id = random.choice(user.lists)
                task_id = f"{DATASET}-task-{next_task:04}"
                next_task += 1
                user.tasks.append((list_id, task_id))
                action("task_added", list_id=list_id, task_id=task_id)

            for _ in range(task_count):
                list_id, task_id = user.tasks.popleft()
                name = "task_done" if INCIDENT_START <= time < INCIDENT_END else "task_completed"
                action(name, list_id=list_id, task_id=task_id)

    return sorted(events, key=lambda event: event.timestamp)


def print_summary(events: list[AnalyticsEvent]) -> None:
    counts = defaultdict(Counter)
    active = defaultdict(set)
    for event in events:
        day = event.timestamp.date()
        counts[day][event.name] += 1
        active[day].add(event.user_id)
    print("date_utc,active_users," + ",".join(EVENT_TYPES))
    for day, by_type in sorted(counts.items()):
        print(f"{day},{len(active[day])}," + ",".join(str(by_type[name]) for name in EVENT_TYPES))
    totals = Counter(event.name for event in events)
    print(f"total,{len({event.user_id for event in events})},"
          + ",".join(str(totals[name]) for name in EVENT_TYPES))
    print(f"{len(events)} events in {DATASET}")


def upload(events: list[AnalyticsEvent], state_dir: Path) -> int:
    key = os.getenv("POSTHOG_PROJECT_API_KEY", "").strip()
    if not key:
        print("Upload requires POSTHOG_PROJECT_API_KEY.")
        return 1

    # Persist a claim before capture. Even an interrupted attempt blocks reruns.
    project = sha256(key.encode()).hexdigest()
    receipt = state_dir / f"{DATASET}-{project}.receipt"
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        with receipt.open("x", encoding="utf-8") as file:
            file.write("started\n")
    except FileExistsError:
        print("An upload was already attempted for this dataset and key. No events sent.")
        return 1
    except OSError:
        print("Could not claim the upload receipt. No events sent.")
        return 1

    from posthog import Posthog

    # Keep SDK transport errors and configuration out of command output.
    logging.getLogger("posthog").setLevel(logging.CRITICAL + 1)
    failed = ThreadEvent()
    try:
        client = Posthog(
            key,
            host=os.getenv("POSTHOG_HOST", "").strip() or DEFAULT_HOST,
            historical_migration=True,
            max_retries=2,
            on_error=lambda _error, _batch: failed.set(),
        )
        try:
            for event in events:
                admitted = client.capture(
                    event.name,
                    distinct_id=event.user_id,
                    timestamp=event.timestamp,
                    uuid=event.uuid,
                    properties=event.properties,
                    disable_geoip=True,
                    options={"process_person_profile": False},
                )
                if admitted != event.uuid or failed.is_set():
                    failed.set()
                    break
        finally:
            client.shutdown()
        if not failed.is_set():
            with receipt.open("a", encoding="utf-8") as file:
                file.write("drained\n")
            print(f"SDK drained {len(events)} events. Verify ingestion in PostHog.")
            return 0
    except Exception:
        pass

    print("Upload incomplete. The receipt blocks reruns. Check PostHog before retrying.")
    return 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Print counts only (default).")
    mode.add_argument("--upload", action="store_true", help="Explicitly send the dataset.")
    parser.add_argument("--state-dir", type=Path, default=Path(".synthetic-uploads"))
    args = parser.parse_args(argv)
    events = generate_events()
    print_summary(events)
    return upload(events, args.state_dir) if args.upload else 0


if __name__ == "__main__":
    raise SystemExit(main())
