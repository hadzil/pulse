from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
import pytest
from fastapi.testclient import TestClient

from pulse_handoff import storage
from pulse_handoff.cli import run
from pulse_handoff.dashboard import create_app, source_link
from pulse_handoff.provision import provision
from pulse_reviewer.provision import provision as provision_reviewer
from pulse_support.provision import provision as provision_support


OPERATOR = "pulse_review_operator_test"
MALICIOUS = "<script>alert(1)</script>"
CITATIONS = {"E1": [
    {"type": "github", "url": "https://github.com/pulse/demo/pull/42"},
    {"type": "github", "url": "javascript:alert(1)"},
]}


@pytest.fixture
def handoff(engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("Requires actual PostgreSQL role permissions.")
    owner = engine.url.translate_connect_args(username="user", database="dbname")
    dashboard = {**owner, "user": storage.DASHBOARD, "password": "fixture-dashboard-pass"}
    operator = {**owner, "user": OPERATOR, "password": "fixture-operator-pass"}
    with psycopg.connect(**owner, autocommit=True) as db:
        provision_support(db, "fixture-support-pass")
        provision_reviewer(db, "fixture-reviewer-pass")
        try:
            provision(db, dashboard["password"], OPERATOR, operator["password"])
            provision(db, dashboard["password"], OPERATOR, operator["password"])
            yield db, dashboard, operator
        finally:
            db.execute("DROP SCHEMA IF EXISTS pulse_review_handoff CASCADE")
            db.execute("DROP SCHEMA pulse_review CASCADE")
            db.execute("DROP SCHEMA pulse_support_trace CASCADE")
            for role in (storage.DASHBOARD, OPERATOR, "pulse_reviewer", "pulse_support_writer"):
                db.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
                db.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def original(db):
    investigation = uuid4()
    db.execute(
        "INSERT INTO pulse_support_trace.investigations VALUES (%s, %s, %s, 'fixture', now(), '{}')",
        (investigation, uuid4(), MALICIOUS),
    )
    db.execute(
        "INSERT INTO pulse_support_trace.answers VALUES (%s, now(), %s, false, NULL, %s, '{}')",
        (investigation, MALICIOUS, Jsonb(CITATIONS)),
    )
    return investigation


def draft(db, investigation):
    review_id, correction_id = uuid4(), uuid4()
    db.execute(
        "INSERT INTO pulse_review.jobs (id, investigation_id, trigger) VALUES (%s, %s, 'manual')",
        (review_id, investigation),
    )
    db.execute(
        "INSERT INTO pulse_review.results (job_id, verdict, report) VALUES (%s, 'incorrect', %s)",
        (review_id, Jsonb({"text": MALICIOUS, "citations": CITATIONS, "claims": []})),
    )
    db.execute(
        "INSERT INTO pulse_review.corrections (id, job_id, content, citations) VALUES (%s, %s, %s, %s)",
        (correction_id, review_id, MALICIOUS, Jsonb(CITATIONS)),
    )
    return review_id, correction_id


def test_dashboard_history_escaping_source_links_and_bounds(handoff):
    db, dashboard, _ = handoff
    investigation = original(db)
    review_id, correction_id = draft(db, investigation)
    other, _ = draft(db, investigation)
    with TestClient(create_app(dashboard), base_url="http://localhost") as client:
        index = client.get("/")
        assert index.status_code == 200 and str(review_id) in index.text and str(other) in index.text
        detail = client.get(f"/reviews/{review_id}")
        assert detail.status_code == 200 and str(correction_id) in detail.text
        assert "Correction · pending" in detail.text
        assert MALICIOUS not in detail.text and "&lt;script&gt;" in detail.text
        assert 'href="https://github.com/pulse/demo/pull/42"' in detail.text
        assert "javascript:" not in detail.text
        assert detail.headers["cache-control"] == "no-store"
        assert client.get("/?page=101").status_code == 422
        assert client.post(f"/reviews/{review_id}").status_code == 405
        assert client.get("/", headers={"host": "outside.invalid"}).status_code == 400
        assert client.get(f"/reviews/{uuid4()}").status_code == 404


@pytest.mark.parametrize("value", [
    "https://github.com.evil.test/pulse/demo/pull/1",
    "https://github.com@outside.invalid/pulse/demo/pull/1",
    "https://github.com/pulse/demo/pull/1?next=https://outside.invalid",
    "https://github.com/a/b/blob/../../login",
    "http://github.com/pulse/demo/pull/1",
])
def test_source_rejects_untrusted_urls(value):
    assert source_link(value) is None


def test_cli_confirms_exact_draft_and_preserves_history(handoff, capsys):
    db, dashboard, operator = handoff
    investigation = original(db)
    first, approve = draft(db, investigation)
    second, reject = draft(db, investigation)
    snapshots = [db.execute(f"SELECT * FROM {table}").fetchall() for table in (
        "pulse_support_trace.answers", "pulse_review.results", "pulse_review.corrections",
    )]

    def confirm(prompt):
        rendered = capsys.readouterr().out
        assert MALICIOUS in rendered and "https://github.com/pulse/demo/pull/42" in rendered
        return prompt.removeprefix("Type ").removesuffix(" to record this decision: ")

    assert run(SimpleNamespace(action="approve", correction_id=approve), operator, lambda _: "yes") == 1
    assert run(SimpleNamespace(action="approve", correction_id=approve), operator,
               lambda prompt: confirm(prompt) + "\r") == 0
    assert run(SimpleNamespace(action="reject", correction_id=reject), operator, confirm) == 0
    assert run(SimpleNamespace(action="reject", correction_id=approve), operator, confirm) == 1
    assert [storage.review(dashboard, item)["correction_status"] for item in (first, second)] == [
        "approved", "rejected",
    ]
    for item in (approve, reject):
        row = storage.correction(operator, item)
        assert row["operator_id"] == OPERATOR and row["decided_at"].utcoffset() is not None
    assert [db.execute(f"SELECT * FROM {table}").fetchall() for table in (
        "pulse_support_trace.answers", "pulse_review.results", "pulse_review.corrections",
    )] == snapshots


def test_competing_decisions_are_rejected_by_primary_key(handoff):
    db, _, operator = handoff
    _, correction_id = draft(db, original(db))

    def decide(value):
        try:
            storage.decide(operator, correction_id, value)
        except psycopg.errors.UniqueViolation:
            return "duplicate"
        return "recorded"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(decide, ["approved", "rejected"])) == ["duplicate", "recorded"]
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        storage.decide(operator, uuid4(), "approved")


def test_effective_permissions_and_public_grant_audit(handoff):
    db, dashboard, operator = handoff
    _, correction_id = draft(db, original(db))
    for settings in (dashboard, operator):
        with psycopg.connect(**settings, autocommit=True) as runtime:
            for query in (
                "SELECT password_hash FROM public.users",
                "SELECT * FROM pulse_review.corrections",
                "UPDATE pulse_review_handoff.decisions SET decision = 'approved'",
                "DELETE FROM pulse_review_handoff.decisions",
                "INSERT INTO pulse_review_handoff.decisions (correction_id, decision, operator_id) "
                "VALUES (%s, 'approved', 'forged')",
                "INSERT INTO pulse_review_handoff.decisions (correction_id, decision, decided_at) "
                "VALUES (%s, 'approved', clock_timestamp())",
            ):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    runtime.execute(query, (correction_id,) if "%s" in query else None)
    for settings in (dashboard, {**operator, "user": "pulse_reviewer", "password": "fixture-reviewer-pass"},
                     {**operator, "user": "pulse_support_writer", "password": "fixture-support-pass"}):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            storage.decide(settings, correction_id, "approved")
    db.execute("GRANT SELECT (email) ON public.users TO PUBLIC")
    try:
        with pytest.raises(ValueError, match="Effective PostgreSQL grants"):
            provision(db, dashboard["password"], OPERATOR, operator["password"])
    finally:
        db.execute("REVOKE SELECT (email) ON public.users FROM PUBLIC")
