from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import UUID

from pulse_posthog import dataset
from scripts.synthetic_analytics import DATASET, END, EVENT_TYPES, START, generate_events, main, upload


def test_analytics_metadata_matches_generator():
    assert dataset.DATASET == DATASET
    assert dataset.START == START.date()
    assert dataset.END_EXCLUSIVE == END.date() + timedelta(days=1)


def test_dataset_is_reproducible_and_matches_daily_release_history():
    events = generate_events()
    assert events == generate_events()
    assert {event.name for event in events} == set(EVENT_TYPES)
    assert len({event.user_id for event in events}) == 150
    assert len({UUID(event.uuid) for event in events}) == len(events)
    assert events == sorted(events, key=lambda event: event.timestamp)

    daily = defaultdict(list)
    for event in events:
        assert event.timestamp.tzinfo is timezone.utc
        assert event.properties["synthetic"] is True
        assert event.properties["synthetic_dataset"] == DATASET
        assert event.user_id.startswith(f"{DATASET}-user-")
        daily[event.timestamp.date()].append(event)

    assert set(daily) == {
        datetime(2026, 11, 5, tzinfo=timezone.utc).date() + timedelta(days=offset)
        for offset in range(26)
    }
    for day, day_events in daily.items():
        counts = Counter(event.name for event in day_events)
        assert 40 <= len({event.user_id for event in day_events}) <= 60
        if 12 <= day.day <= 15:
            assert 80 <= counts["task_done"] <= 120
            assert counts["task_completed"] == 0
        else:
            assert 80 <= counts["task_completed"] <= 120
            assert counts["task_done"] == 0


def test_dataset_respects_lifecycle_ownership_and_plan_rules():
    users = {}
    lists = {}
    tasks = {}
    completed = set()
    shared = defaultdict(set)
    paid = set()

    for event in generate_events():
        actor = event.user_id
        event_name = event.name
        list_id = event.properties.get("list_id")
        task_id = event.properties.get("task_id")
        if event_name == "signed_up":
            assert actor not in users
            users[actor] = event.timestamp
            continue
        assert users[actor] < event.timestamp

        if event_name == "upgraded":
            assert actor not in paid
            paid.add(actor)
            continue
        if event_name == "list_created":
            assert list_id.startswith(f"{DATASET}-list-")
            assert list_id not in lists
            lists[list_id] = (actor, event.timestamp)
            continue

        owner, created_at = lists[list_id]
        assert actor == owner and created_at < event.timestamp
        if event_name == "list_shared":
            recipient = event.properties["recipient_id"]
            assert recipient != actor and users[recipient] < event.timestamp
            pair = (list_id, recipient)
            assert pair not in shared[actor]
            shared[actor].add(pair)
            if actor not in paid:
                assert {shared_list for shared_list, _ in shared[actor]} == {list_id}
        elif event_name == "task_added":
            assert task_id.startswith(f"{DATASET}-task-")
            assert task_id not in tasks
            tasks[task_id] = (list_id, event.timestamp)
        else:
            task_list, added_at = tasks[task_id]
            assert task_list == list_id and added_at < event.timestamp
            assert task_id not in completed
            completed.add(task_id)

    assert any(len({list_id for list_id, _ in shared[user]}) > 1 for user in paid)


def test_dry_run_never_constructs_sdk_client(tmp_path, capsys):
    with patch("posthog.Posthog") as factory:
        assert main(["--dry-run", "--state-dir", str(tmp_path)]) == 0
        factory.assert_not_called()
    assert "2026-11-12," in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


def test_upload_uses_deterministic_uuid_and_blocks_duplicate_attempt(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTHOG_PROJECT_API_KEY", "synthetic-mock-key")
    event = generate_events()[0]
    with patch("posthog.Posthog") as factory:
        client = factory.return_value
        client.capture.return_value = event.uuid
        assert upload([event], tmp_path) == 0
        assert upload([event], tmp_path) == 1
        factory.assert_called_once()
        assert factory.call_args.kwargs["historical_migration"] is True
        client.capture.assert_called_once()
        assert client.capture.call_args.kwargs["uuid"] == event.uuid
        assert client.capture.call_args.kwargs["timestamp"] == event.timestamp
        client.shutdown.assert_called_once_with()
    assert next(tmp_path.iterdir()).read_text() == "started\ndrained\n"


def test_upload_reports_delivery_failure_after_shutdown_and_keeps_receipt(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv("POSTHOG_PROJECT_API_KEY", "synthetic-mock-key")
    event = generate_events()[0]
    with patch("posthog.Posthog") as factory:
        client = factory.return_value
        client.capture.return_value = event.uuid

        def finish():
            factory.call_args.kwargs["on_error"](RuntimeError("private detail"), [])

        client.shutdown.side_effect = finish
        assert upload([event], tmp_path) == 1
        client.shutdown.assert_called_once_with()
        assert upload([event], tmp_path) == 1
        factory.assert_called_once()
    assert "private detail" not in capsys.readouterr().out
    assert next(tmp_path.iterdir()).read_text() == "started\n"
