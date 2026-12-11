from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app.analytics import NoopAnalytics, PostHogAnalytics, create_analytics
from app.main import create_app
from test_http import token


def test_posthog_event_payloads():
    client = Mock()
    analytics = PostHogAnalytics(client)
    timestamp = datetime(2030, 1, 15, 15, tzinfo=timezone(timedelta(hours=2)))
    expected_timestamp = datetime(2030, 1, 15, 13, tzinfo=timezone.utc)
    cases = {
        "signed_up": {},
        "list_created": {"list_id": 2},
        "task_added": {"list_id": 2, "task_id": 3},
        "task_done": {"list_id": 2, "task_id": 3},
        "list_shared": {"list_id": 2, "recipient_id": 9},
        "upgraded": {},
    }

    for event, expected_properties in cases.items():
        analytics.record(
            event, 7, occurred_at=timestamp,
            list_id=2, task_id=3, recipient_id=9,
            email="synthetic@example.com", password="synthetic", title="Private",
        )
        client.capture.assert_called_once_with(
            event, distinct_id="7", timestamp=expected_timestamp,
            properties=expected_properties, disable_geoip=True,
            options={"process_person_profile": False},
        )
        client.reset_mock()

    analytics.record("task_added", 7, occurred_at=timestamp, task_id="Private")
    assert client.capture.call_args.kwargs["properties"] == {}
    client.reset_mock()
    analytics.record("task_completed", 7, occurred_at=timestamp, list_id=2, task_id=3)
    analytics.record("unsupported_event", 7, occurred_at=timestamp)
    client.capture.assert_not_called()


def test_without_key_uses_noop():
    with patch("app.analytics.Posthog") as factory:
        assert isinstance(create_analytics(), NoopAnalytics)
    factory.assert_not_called()


def test_initialization_failure_uses_noop(monkeypatch, caplog):
    monkeypatch.setenv("POSTHOG_PROJECT_API_KEY", "synthetic-project-key")
    monkeypatch.delenv("POSTHOG_HOST", raising=False)
    with patch("app.analytics.Posthog", side_effect=RuntimeError("private detail")) as factory:
        assert isinstance(create_analytics(), NoopAnalytics)
    assert factory.call_args.kwargs["host"] == "https://eu.i.posthog.com"
    assert "initialization failed" in caplog.text
    assert "private detail" not in caplog.text


def test_capture_failure_preserves_success_and_app_shuts_down_client(
    engine, monkeypatch, caplog
):
    monkeypatch.setenv("POSTHOG_PROJECT_API_KEY", "synthetic-project-key")
    monkeypatch.setenv("POSTHOG_HOST", "https://ingestion.example.test")
    monkeypatch.setenv("SESSION_HTTPS_ONLY", "true")
    with patch("app.analytics.Posthog") as factory:
        sdk = factory.return_value
        sdk.capture.side_effect = RuntimeError("private detail")
        app = create_app(engine=engine, session_secret="synthetic-test-secret")
        with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
            response = client.post("/register", data={
                "email": "alice@example.com", "password": "synthetic-test-password",
                "csrf": token(client.get("/register")),
            })
            assert response.status_code == 303
            csrf = token(client.get("/"))
            response = client.post("/lists", data={"title": "Launch", "csrf": csrf})
            assert response.status_code == 303
            assert "Launch" in client.get(response.headers["location"]).text
            assert [call.args[0] for call in sdk.capture.call_args_list] == [
                "signed_up", "list_created",
            ]
            sdk.shutdown.assert_not_called()
        sdk.shutdown.assert_called_once_with()
        factory.assert_called_once()
        assert factory.call_args.args == ("synthetic-project-key",)
        assert factory.call_args.kwargs["host"] == "https://ingestion.example.test"
    assert "Analytics recording failed" in caplog.text
    assert "private detail" not in caplog.text
