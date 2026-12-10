import re

from fastapi.testclient import TestClient

from app.main import create_app


def token(response):
    return re.search(r'name="csrf" value="([^"]+)"', response.text)[1]


def test_sharing_feedback_and_recipient_visibility(engine, monkeypatch):
    monkeypatch.setenv("SESSION_HTTPS_ONLY", "true")
    app = create_app(engine=engine, session_secret="synthetic-test-secret")
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as owner, TestClient(
        app, base_url="https://testserver", follow_redirects=False
    ) as recipient:
        for client, email in ((owner, "alice@example.com"), (recipient, "bob@example.com")):
            response = client.post("/register", data={
                "email": email, "password": "synthetic-test-password",
                "csrf": token(client.get("/register")),
            })
            assert response.status_code == 303

        csrf = token(owner.get("/"))
        path = owner.post("/lists", data={"title": "Launch", "csrf": csrf}).headers["location"]
        second = owner.post("/lists", data={"title": "Private", "csrf": csrf}).headers["location"]
        assert "No recipients yet." in owner.get(path).text
        share = {"email": "bob@example.com", "csrf": csrf}
        response = owner.post(path + "/share", data=share)
        assert response.status_code == 303
        assert response.headers["location"] == path
        confirmed = owner.get(path).text
        assert '<p role="status">List shared.</p>' in confirmed
        assert "<li>bob@example.com</li>" in confirmed

        refreshed = owner.get(path).text
        assert "List shared." not in refreshed
        assert "<li>bob@example.com</li>" in refreshed
        assert owner.post(second + "/share", data=share).status_code == 403
        assert "List shared." not in owner.get(second).text
        assert "No recipients yet." in owner.get(second).text

        shared_view = recipient.get(path)
        assert shared_view.status_code == 200
        assert "View only" in shared_view.text
        assert "<h2>Sharing</h2>" not in shared_view.text


def test_browser_flow_and_csrf(engine, monkeypatch):
    monkeypatch.setenv("SESSION_HTTPS_ONLY", "true")
    app = create_app(engine=engine, session_secret="synthetic-test-secret")
    with TestClient(app, base_url="https://testserver", follow_redirects=False) as client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/").headers["location"] == "/login"
        data = {"email": "alice@example.com", "password": "synthetic-test-password"}
        assert client.post("/register", data={**data, "csrf": "forged"}).status_code == 403
        data["csrf"] = token(client.get("/register"))
        registered = client.post("/register", data=data)
        assert registered.status_code == 303
        assert "httponly" in registered.headers["set-cookie"].lower()
        assert "secure" in registered.headers["set-cookie"].lower()
        csrf = token(client.get("/"))
        assert csrf != data["csrf"]
        assert client.post("/lists", data={"title": "Rejected", "csrf": "bad"}).status_code == 403
        created = client.post("/lists", data={"title": "Launch", "csrf": csrf})
        path = created.headers["location"]
        assert client.post(path + "/tasks", data={
            "title": "Pack", "due_date": "", "csrf": csrf,
        }).status_code == 303
        detail = client.get(path).text
        task_path = re.search(r'action="([^"]+)/complete"', detail)[1]
        assert client.post(task_path + "/complete", data={"csrf": csrf}).status_code == 303
        assert "Completed" in client.get(path).text
        assert client.post("/upgrade", data={"csrf": csrf}).status_code == 303
        reminder = task_path + "/reminder"
        assert client.post(reminder, data={
            "reminder_at": "2030-01-15T13:00", "csrf": csrf,
        }).status_code == 303
        assert 'value="2030-01-15T13:00"' in client.get(path).text
        assert client.post(reminder, data={"reminder_at": "", "csrf": csrf}).status_code == 303
        assert 'value="2030-01-15T13:00"' not in client.get(path).text
        assert client.post("/logout", data={"csrf": csrf}).status_code == 303
        assert client.get(path).headers["location"] == "/login"
        data["csrf"] = token(client.get("/login"))
        assert client.post("/login", data=data).status_code == 303
