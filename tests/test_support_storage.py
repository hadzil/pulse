import asyncio
from uuid import uuid4

import psycopg
from psycopg import sql
import pytest

from pulse_support.config import Limits
from pulse_support.evidence import Redactor, json_text
from pulse_support.orchestrator import investigate
from pulse_support.provider import ModelRound, ToolCall
from pulse_support.provision import provision
from pulse_support.storage import TraceStore


@pytest.fixture
def writer(engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("Requires actual PostgreSQL role permissions.")
    owner = engine.url.translate_connect_args(username="user", database="dbname")
    role = f"support_writer_test_{uuid4().hex}"
    password = "synthetic-support-writer-password"
    with psycopg.connect(**owner, autocommit=True) as db:
        provision(db, password, role)
        try:
            provision(db, password, role)
            yield db, {**owner, "user": role, "password": password}, role
        finally:
            db.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(role)))
            db.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
            db.execute("""DROP TABLE pulse_support_trace.answers, pulse_support_trace.tool_attempts,
                                     pulse_support_trace.investigations""")
            db.execute("DROP SCHEMA pulse_support_trace")


class FixtureModel:
    model = "synthetic-model"

    def __init__(self):
        self.rounds = 0

    async def respond(self, *_):
        self.rounds += 1
        if self.rounds == 1:
            return ModelRound(calls=(ToolCall("call_1", "get_user_account",
                                              '{"email":"alice@example.com"}'),))
        return ModelRound(text=json_text({
            "claims": [{"text": "Alice is on the free plan.", "evidence_ids": ["E1"]}],
            "needs_more_evidence": False,
        }))


def test_real_trace_persistence_and_effective_writer_permissions(writer):
    owner, runtime, _ = writer
    conversation_id = uuid4()

    async def lookup(_, __):
        return {"exists": True, "plan": "free", "password_hash": "sensitive-private-hash",
                "sources": [{"relation": "pulse_support.accounts", "user_id": 1}]}

    result = asyncio.run(investigate(
        "Check Alice's plan.", FixtureModel(), lookup, TraceStore(**runtime), Redactor(), Limits(),
        conversation_id=conversation_id,
    ))
    assert result["trace_complete"]
    row = owner.execute("""
        SELECT i.conversation_id, i.question, i.model, i.started_at,
               t.arguments, t.evidence_id, t.result, t.sources, t.truncated,
               a.answer, a.citations, a.finished_at
        FROM pulse_support_trace.investigations i
        JOIN pulse_support_trace.tool_attempts t ON t.investigation_id = i.id
        JOIN pulse_support_trace.answers a ON a.investigation_id = i.id
        WHERE i.id = %s
    """, (result["investigation_id"],)).fetchone()
    assert row[:3] == (conversation_id, "Check Alice's plan.", "synthetic-model")
    assert row[4:6] == ({"email": "alice@example.com"}, "E1")
    assert row[6]["exists"] and "password_hash" not in row[6]
    assert row[7] == [{"type": "postgresql", "relation": "pulse_support.accounts", "user_id": 1}]
    assert row[8] is False and row[9] == result["text"]
    assert row[10]["E1"] == row[7] and row[3] <= row[11]

    with psycopg.connect(**runtime, autocommit=True) as db:
        for statement in (
            "SELECT * FROM pulse_support_trace.investigations",
            "SELECT * FROM pulse_support_trace.tool_attempts",
            "SELECT * FROM pulse_support_trace.answers",
            "UPDATE pulse_support_trace.investigations SET question = 'modified'",
            "DELETE FROM pulse_support_trace.tool_attempts",
            "TRUNCATE TABLE pulse_support_trace.answers",
            "SELECT password_hash FROM public.users",
            "INSERT INTO public.users (email, password_hash, plan) VALUES ('x', 'x', 'free')",
            "UPDATE public.users SET plan = 'paid'",
            "DELETE FROM public.tasks",
            "CREATE TABLE pulse_support_trace.unapproved (id integer)",
            "SET ROLE pg_read_all_data",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(statement)


def test_provision_refuses_existing_unauthorized_writer_grants(writer):
    owner, runtime, role = writer
    identifier = sql.Identifier(role)
    owner.execute(sql.SQL("GRANT SELECT (email) ON public.users TO {}").format(identifier))
    try:
        with pytest.raises(ValueError, match="violate trace writer isolation"):
            provision(owner, runtime["password"], role)
    finally:
        owner.execute(sql.SQL("REVOKE SELECT (email) ON public.users FROM {}").format(identifier))
