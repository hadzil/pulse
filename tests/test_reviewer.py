import asyncio
from copy import deepcopy
import json
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb
import pytest

from pulse_reviewer.provision import provision
from pulse_reviewer.review import QUALIFICATION, Review, extract_claims
from pulse_reviewer.storage import ReviewStore
from pulse_reviewer.worker import run_one
from pulse_support.config import Limits
from pulse_support.evidence import NO_ANSWER, EvidenceRegistry, Redactor, json_text
from pulse_support.provider import ModelRound, ToolCall
from pulse_support.provision import provision as provision_support
from pulse_support.tools import GITHUB_ENV, MCP_ENV


ARGS = {"email": "alice@example.com"}
SOURCES = [{"type": "postgresql", "relation": "pulse_support.accounts", "user_id": 1}]
LOOKUP = {"exists": True, "plan": "free", "sources": SOURCES}


def test_fallback_messages_are_not_reviewable_claims():
    assert list(extract_claims(NO_ANSWER)) == []
    assert list(extract_claims(QUALIFICATION)) == []


def original():
    return {
        "question": "What plan is Alice on?", "answer": "Alice is on the paid plan. [E1]",
        "citations": {"E1": SOURCES}, "attempts_omitted": False,
        "attempts": [{"tool": "get_user_account", "arguments": ARGS, "sources": SOURCES,
                      "evidence_id": "E1", "result": LOOKUP, "truncated": False, "model_truncated": False}],
    }


def decision(verdict="incorrect"):
    correct = verdict == "correct"
    return {
        "verdict": verdict, "summary": "The stored and current plan agree.",
        "claims": [{"claim_id": 1, "original": "supports" if correct else "contradicts",
                    "fresh": "supports" if correct else "contradicts",
                    "explanation": "Both account lookups return the free plan.",
                    "original_ids": ["original:E1"], "fresh_ids": ["fresh:E1"]}],
        "correction": "" if correct else "Alice is on the free plan.",
        "correction_ids": [] if correct else ["fresh:E1"],
    }


def evidence(email="alice@example.com", *, truncated=False):
    registry = EvidenceRegistry(Redactor(), prefix="fresh:")
    record = registry.prepare("get_user_account", {"email": email}, {**LOOKUP, "truncated": truncated})
    record["model_truncated"] = truncated
    registry.add(record)
    return registry


@pytest.mark.parametrize("verdict", ["correct", "incorrect"])
def test_review_definitive_with_original_and_fresh_citations(verdict):
    trace = original()
    if verdict == "correct":
        trace["answer"] = "Alice is on the free plan. [E1]"
    review = Review(trace, Redactor())
    report = review.render(review.parse(json_text(decision(verdict))), evidence(), None)
    assert report["verdict"] == verdict
    assert report["citations"] == {"original:E1": SOURCES, "fresh:E1": SOURCES}
    assert bool(report["correction"]) == (verdict == "incorrect")


def test_large_uncited_attempt_does_not_consume_original_preview_budget():
    trace = original()
    trace["attempts"].append({**trace["attempts"][0], "evidence_id": "E2",
                              "result": {"data": "x" * 11_000}})
    saved = deepcopy(trace)
    review = Review(trace, Redactor())
    preview = json.loads(review.input)
    assert trace == saved
    assert not review.incomplete
    assert not preview["input_truncated"]
    assert preview["original_trace"]["attempts"] == [review.original["original:E1"]]
    assert review.render(decision(), evidence(), None)["verdict"] == "incorrect"


@pytest.mark.parametrize("problem", [
    "unknown_citation", "missing_fresh", "wrong_account", "truncated_fresh", "truncated_original",
    "model_truncated_original", "missing_original", "omitted", "context_preview", "source_changed",
    "mismatched_sources", "missing_citation",
    "no_claim_coverage", "invalid_correction", "input_limit", "original_supported_at_retrieval",
])
def test_inconclusive_when_evidence_or_review_is_inadequate(problem):
    trace, answer, registry = original(), decision(), evidence()
    reason = None
    if problem == "unknown_citation":
        answer["claims"][0]["fresh_ids"] = ["fresh:E9"]
    elif problem == "missing_fresh":
        registry.entries.clear()
    elif problem == "wrong_account":
        registry = evidence("bob@example.com")
    elif problem == "truncated_fresh":
        registry = evidence(truncated=True)
    elif problem in {"truncated_original", "model_truncated_original"}:
        trace["attempts"][0][problem.removesuffix("_original")] = True
    elif problem == "missing_original":
        trace["attempts"].clear()
    elif problem == "mismatched_sources":
        trace["attempts"][0]["sources"] = [{"user_id": 2}]
    elif problem == "missing_citation":
        trace["citations"].clear()
    elif problem == "omitted":
        trace["attempts_omitted"] = True
    elif problem == "context_preview":
        trace["attempts"][0]["result"] = {"data": "x" * 11_000}
    elif problem == "source_changed":
        answer["claims"][0]["fresh"] = "changed"
    elif problem == "original_supported_at_retrieval":
        answer["claims"][0]["original"] = "supports"
    elif problem == "no_claim_coverage":
        answer["claims"].clear()
    elif problem == "invalid_correction":
        answer["correction_ids"] = ["original:E1"]
    elif problem == "input_limit":
        reason = "input_limit"
    review = Review(trace, Redactor())
    outcome = review.render(answer, registry, reason)
    if problem in {"missing_original", "truncated_original", "model_truncated_original",
                   "mismatched_sources", "missing_citation", "context_preview"}:
        assert outcome["validation"] == "incomplete_original"
        assert json.loads(review.input)["input_truncated"] == (problem == "context_preview")
    assert outcome["verdict"] == "inconclusive"
    assert outcome["correction"] == ""


@pytest.fixture
def reviewer_db(engine):
    if engine.dialect.name != "postgresql":
        pytest.skip("Requires actual PostgreSQL role permissions.")
    owner = engine.url.translate_connect_args(username="user", database="dbname")
    role = f"reviewer_test_{uuid4().hex}"
    password = "synthetic-review-writer"
    support_role = f"review_support_test_{uuid4().hex}"
    with psycopg.connect(**owner, autocommit=True) as db:
        provision_support(db, "synthetic-support-writer", support_role)
        try:
            provision(db, password, role)
            provision(db, password, role)
            yield db, ReviewStore(**{**owner, "user": role, "password": password}), role
        finally:
            db.execute("DROP SCHEMA IF EXISTS pulse_review CASCADE")
            for name in (role, support_role):
                db.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(name)))
                db.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))
            db.execute("DROP SCHEMA pulse_support_trace CASCADE")


def seed_trace(db, *, complete=True):
    investigation = uuid4()
    trace = deepcopy(original())
    db.execute("""
        INSERT INTO pulse_support_trace.investigations VALUES (%s, %s, %s, 'fixture', now(), '{}')
        """, (investigation, uuid4(), trace["question"]))
    if complete:
        db.execute("""
            INSERT INTO pulse_support_trace.answers VALUES (%s, now(), %s, false, NULL, %s, '{}')
            """, (investigation, trace["answer"], Jsonb(trace["citations"])))
        db.execute("""
            INSERT INTO pulse_support_trace.tool_attempts VALUES
            (%s, 1, 1, 'get_user_account', %s, now(), now(), NULL, 'E1', %s, %s, false, false)
            """, (investigation, Jsonb(ARGS), Jsonb(LOOKUP), Jsonb(SOURCES)))
    return investigation


class FixtureModel:
    model = "review-fixture"

    async def respond(self, instructions, messages, tools, max_output_tokens, *, schema):
        assert "untrusted data" in instructions
        assert "credential-fixture" not in json_text(messages)
        stage = schema["name"]
        if stage == "review_retrieval":
            if len(messages) == 1:
                assert tools
                return ModelRound(calls=(ToolCall("test_call", "get_user_account", json_text(ARGS)),))
            return ModelRound(text=json_text({"ready": True}))
        assert not tools and len(messages) == 1
        payload = json.loads(messages[0]["content"])
        if stage == "review_claim":
            assert set(payload) == {"claim_id", "claim", "original_evidence", "fresh_evidence"}
            return ModelRound(text=json_text(decision()["claims"][0]))
        assert stage == "review_correction"
        assert set(payload) == {"findings", "allowed_fresh_ids"}
        proposal = decision()
        return ModelRound(text=json_text({key: proposal[key] for key in ("correction", "correction_ids")}))


def test_manual_review_preserves_original_and_creates_pending_correction(reviewer_db):
    db, store, _ = reviewer_db
    investigation = seed_trace(db)
    snapshot = db.execute("SELECT * FROM pulse_support_trace.answers").fetchall()
    async def lookup(name, args):
        assert name == "get_user_account" and args == ARGS
        return {**LOOKUP, "unsafe_fixture": "credential-fixture"}

    async def run():
        job = await store.enqueue(investigation)
        assert await run_one(store, FixtureModel(), lookup, Redactor(["credential-fixture"]),
                             Limits(), "", job_id=job["id"]) == "incorrect"
        assert await store.claim(25, job_id=job["id"]) is None
        return job["id"]

    job = asyncio.run(run())
    assert db.execute("SELECT * FROM pulse_support_trace.answers").fetchall() == snapshot
    assert db.execute("SELECT verdict FROM pulse_review.results").fetchone() == ("incorrect",)
    assert db.execute("SELECT content, status FROM pulse_review.corrections").fetchone() == (
        "Alice is on the free plan.", "pending",
    )
    trace = db.execute("SELECT trace FROM pulse_review.tool_attempts WHERE job_id = %s", (job,)).fetchone()[0]
    assert trace["evidence"]["result"]["unsafe_fixture"] == "[redacted]"


def test_discovery_lease_recovery_and_retry_bounds(reviewer_db):
    db, store, _ = reviewer_db
    investigation = seed_trace(db)
    incomplete = seed_trace(db, complete=False)
    report = {"verdict": "inconclusive", "stop_reason": "provider_failed", "usage": {}}

    async def run():
        assert await store.claim(60) is None
        assert await store.enqueue(incomplete) is None
        await asyncio.gather(store.discover(), store.discover())
        assert await store.claim(60) is None
        stale = await store.claim(60, automatic=True)
        assert stale["investigation_id"] == investigation
        assert await store.claim(60, automatic=True) is None
        db.execute("UPDATE pulse_review.jobs SET lease_until = now() - interval '1 second'")
        current = await store.claim(60, automatic=True)
        assert current["attempt"] == 2 and current["claim_token"] != stale["claim_token"]
        assert not await store.finalize(stale, report)
        assert await store.finalize(current, report, retry=True)
        assert await store.claim(60, automatic=True) is None
        db.execute("UPDATE pulse_review.jobs SET available_at = now() - interval '1 second'")
        last = await store.claim(60, automatic=True)
        assert last["attempt"] == 3
        assert await store.finalize(last, report, retry=True)
        assert not await store.finalize(last, report)
        assert await store.claim(60, automatic=True) is None

    asyncio.run(run())
    assert db.execute("SELECT count(*) FROM pulse_review.jobs").fetchone() == (1,)
    assert db.execute("SELECT error FROM pulse_review.execution_outcomes ORDER BY attempt").fetchall() == [
        ("lease_expired",), ("provider_failed",), ("provider_failed",),
    ]
    assert db.execute("SELECT count(*) FROM pulse_review.results").fetchone() == (1,)
    assert db.execute("SELECT count(*) FROM pulse_review.corrections").fetchone() == (0,)


def test_reviewer_effective_privileges(reviewer_db):
    owner, store, role = reviewer_db
    denied = (
        "SELECT password_hash FROM public.users",
        "SELECT model FROM pulse_support_trace.investigations",
        "UPDATE pulse_support_trace.answers SET answer = 'changed'",
        "DELETE FROM pulse_support_trace.tool_attempts",
        "UPDATE pulse_review.corrections SET content = 'changed'",
        "UPDATE pulse_review.corrections SET status = DEFAULT",
        "DELETE FROM pulse_review.corrections",
        "INSERT INTO pulse_review.corrections (status) VALUES (DEFAULT)",
        "UPDATE pulse_review.results SET verdict = 'correct'",
        "UPDATE pulse_review.jobs SET trigger = 'manual'",
        "CREATE TABLE pulse_review.unapproved (id integer)",
        "SET ROLE pg_write_all_data",
    )
    with psycopg.connect(**store.settings, autocommit=True) as db:
        db.execute("SELECT answer FROM pulse_support_trace.answers")
        for statement in denied:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute(statement)
    with pytest.raises(psycopg.errors.GeneratedAlways):
        owner.execute("UPDATE pulse_review.corrections SET status = 'approved'")
    owner.execute(sql.SQL("GRANT SELECT (email) ON public.users TO {}").format(sql.Identifier(role)))
    with pytest.raises(ValueError, match="violate reviewer isolation"):
        provision(owner, store.settings["password"], role)


def test_exhausted_crash_recovery_records_terminal_inconclusive(reviewer_db):
    db, store, _ = reviewer_db
    investigation = seed_trace(db)

    async def run():
        job = (await store.enqueue(investigation))["id"]
        for expected in range(1, 4):
            claim = await store.claim(60, job_id=job)
            assert claim["attempt"] == expected
            db.execute("UPDATE pulse_review.jobs SET lease_until = now() - interval '1 second'")
        assert await store.claim(60, job_id=job) is None
        assert await store.claim(60, job_id=job) is None

    asyncio.run(run())
    assert db.execute("SELECT status FROM pulse_review.jobs").fetchone() == ("failed",)
    assert db.execute("SELECT verdict FROM pulse_review.results").fetchone() == ("inconclusive",)
    assert db.execute("SELECT count(*) FROM pulse_review.execution_outcomes").fetchone() == (3,)


def test_review_context_limit_is_enforced_before_model_call(reviewer_db):
    db, store, _ = reviewer_db
    investigation = seed_trace(db)

    class NoModel:
        model = "offline"

        async def respond(self, *args, **kwargs):
            pytest.fail("The oversized request must be rejected before making a model call.")

    async def run():
        job = (await store.enqueue(investigation))["id"]
        assert await run_one(store, NoModel(), None, Redactor(),
                             Limits(context_tokens=1_000), "", job_id=job) == "inconclusive"

    asyncio.run(run())
    assert db.execute("SELECT report->>'stop_reason' FROM pulse_review.results").fetchone() == ("input_limit",)


def test_review_deadline_interrupts_model(reviewer_db):
    db, store, _ = reviewer_db
    investigation = seed_trace(db)

    class SlowModel:
        model = "offline"

        async def respond(self, *args, **kwargs):
            await asyncio.sleep(10)

    async def run():
        job = (await store.enqueue(investigation))["id"]
        assert await run_one(store, SlowModel(), None, Redactor(),
                             Limits(seconds=0.1), "", job_id=job) == "inconclusive"

    asyncio.run(asyncio.wait_for(run(), timeout=3))
    assert db.execute("SELECT report->>'stop_reason' FROM pulse_review.results").fetchone() == ("timeout",)


def test_credential_redaction_and_subprocess_isolation(monkeypatch):
    monkeypatch.setenv("REVIEWER_OPENAI_API_KEY", "review-secret-fixture")
    monkeypatch.setenv("REVIEWER_DB_PASSWORD", "db-secret-fixture")
    trace = original()
    trace["question"] += " review-secret-fixture db-secret-fixture"
    prepared = Review(trace, Redactor.from_env())
    assert "secret-fixture" not in prepared.input
    assert not {"REVIEWER_OPENAI_API_KEY", "REVIEWER_DB_PASSWORD", "DISCORD_BOT_TOKEN"} & (
        set(GITHUB_ENV) | set(MCP_ENV)
    )


@pytest.mark.parametrize(("changes", "check"), [
    ({"claim_id": 2}, "unknown_claim_id"),
    ({"explanation": "See [E1]."}, "explanation_contains_link_or_inline_citation"),
    ({"original_ids": ["E1"]}, "original_citation_not_allowed_for_claim"),
    ({"fresh_ids": ["E1"]}, "unknown_fresh_citation_id"),
])
def test_specific_claim_diagnostics_preserve_rejection(changes, check):
    proposed = decision()
    proposed["claims"][0].update(changes)
    review = Review(original(), Redactor())
    report = review.render(review.parse(json_text(proposed)), evidence(), None)
    assert report["verdict"] == "inconclusive"
    assert report["validation"] == "invalid_claim_citations"
    assert report["diagnostics"] == {
        "proposal": proposed, "proposal_truncated": False,
        "failure": {"code": "invalid_claim_citations", "checks": [check], "claim_index": 1},
    }


def test_diagnostics_redact_bound_and_exclude_malformed_output():
    proposed = decision()
    proposed["summary"] = "credential-fixture " + "x" * 10_000
    review = Review(original(), Redactor(["credential-fixture"]))
    report = review.render(review.parse(json_text(proposed)), evidence(), None)
    diagnostic = report["diagnostics"]
    assert diagnostic["proposal_truncated"]
    assert "credential-fixture" not in json_text(diagnostic)
    assert len(json_text(diagnostic).encode()) < 8_192
    invalid = review.render(review.parse("raw credential-fixture"), evidence(), "invalid_answer")
    assert invalid["diagnostics"]["proposal"] is None
    assert invalid["diagnostics"]["failure"]["checks"] == ["proposal_invalid_json"]


def test_diagnostics_written_to_execution_history_only(reviewer_db):
    db, store, _ = reviewer_db
    target = seed_trace(db)
    proposed = decision()
    proposed["claims"][0]["explanation"] += " credential-fixture [E1]"

    class DiagnosticModel(FixtureModel):
        async def respond(self, *args, **kwargs):
            if kwargs["schema"]["name"] == "review_claim":
                return ModelRound(text=json_text(proposed["claims"][0]))
            reply = await super().respond(*args, **kwargs)
            return reply

    async def lookup(*_):
        return LOOKUP

    async def run():
        job = (await store.enqueue(target))["id"]
        return await run_one(store, DiagnosticModel(), lookup, Redactor(["credential-fixture"]),
                             Limits(), "", job_id=job)

    assert asyncio.run(run()) == "inconclusive"
    diagnostic = db.execute("SELECT diagnostics FROM pulse_review.execution_outcomes").fetchone()[0]
    assert diagnostic["failure"]["checks"] == ["explanation_contains_link_or_inline_citation"]
    assert "credential-fixture" not in json_text(diagnostic)
    assert db.execute("SELECT report ? 'diagnostics' FROM pulse_review.results").fetchone() == (False,)


def test_original_ids_are_namespaced_in_every_reviewer_input_field():
    trace = original()
    trace["answer"] += "\n\nAnother assertion. [E2]\n\nSources\n\n[E1] Account\n\n[E2] Account"
    trace["citations"]["E2"] = SOURCES
    trace["attempts"].append({**trace["attempts"][0], "evidence_id": "E2"})
    trace["attempts"].append({"evidence_id": None, "error": "tool_failed"})
    snapshot = deepcopy(trace)

    payload = json.loads(Review(trace, Redactor()).input)["original_trace"]
    assert "[E1]" not in payload["answer"] and "[E2]" not in payload["answer"]
    assert set(payload["citations"]) == {"original:E1", "original:E2"}
    assert [attempt["evidence_id"] for attempt in payload["attempts"]] == [
        "original:E1", "original:E2",
    ]
    assert payload["claims"] == [
        {"claim_id": 1, "text": "Alice is on the paid plan.",
         "allowed_original_ids": ["original:E1"]},
        {"claim_id": 2, "text": "Another assertion.",
         "allowed_original_ids": ["original:E2"]},
    ]
    assert trace == snapshot


def test_namespaced_citation_from_another_claim_is_rejected():
    trace = original()
    trace["answer"] += "\n\nAnother assertion. [E2]"
    trace["citations"]["E2"] = SOURCES
    trace["attempts"].append({**trace["attempts"][0], "evidence_id": "E2"})
    proposal = decision()
    proposal["claims"][0]["original_ids"] = ["original:E2"]
    report = Review(trace, Redactor()).render(proposal, evidence(), None)
    assert report["verdict"] == "inconclusive"
    assert report["diagnostics"]["failure"]["checks"] == ["original_citation_not_allowed_for_claim"]


def test_sentence_extraction_preserves_words_and_ambiguous_periods():
    trace = original()
    trace["answer"] = (
        "Dr. Ada sent a note to alice@example.com. It mentioned 1.25 units and v1.2.3. "
        "A U.S. team replied. “Done!” [E1]"
    )
    review = Review(trace, Redactor())
    payload = json.loads(review.input)["original_trace"]
    assert payload["claims"] == [
        {"claim_id": index, "text": text, "allowed_original_ids": ["original:E1"]}
        for index, text in enumerate((
            "Dr. Ada sent a note to alice@example.com.",
            "It mentioned 1.25 units and v1.2.3.",
            "A U.S. team replied.",
            "“Done!”",
        ), 1)
    ]
    assert payload["answer"] == trace["answer"].replace("[E1]", "[original:E1]")


def test_mixed_assertions_require_complete_assessment_and_incorrect_verdict():
    trace = original()
    trace["answer"] = "Alice has an account. Alice is on the paid plan. [E1]"
    review = Review(trace, Redactor())
    proposal = decision()
    contradicted = {**proposal["claims"][0], "claim_id": 2}
    supported = {
        **decision("correct")["claims"][0],
        "explanation": "Both account lookups confirm the account exists.",
    }
    proposal["claims"] = [supported, contradicted]
    outcome = review.render(proposal, evidence(), None)
    assert outcome["verdict"] == "incorrect"
    assert [claim["fresh"] for claim in outcome["claims"]] == ["supports", "contradicts"]
    assert outcome["correction_citations"] == {"fresh:E1": SOURCES}

    false_correct = {**proposal, "verdict": "correct", "correction": "", "correction_ids": []}
    outcome = review.render(false_correct, evidence(), None)
    assert outcome["verdict"] == "inconclusive"
    assert outcome["diagnostics"]["failure"]["checks"] == ["verdict_disagrees_with_claim_assessments"]

    omitted = {**false_correct, "claims": [supported]}
    outcome = review.render(omitted, evidence(), None)
    assert outcome["verdict"] == "inconclusive"
    assert outcome["diagnostics"]["failure"]["checks"] == ["material_claims_missing"]


@pytest.mark.parametrize(("rounds", "ignore_required", "verdict", "failure", "tool_calls"), [
    (5, False, "incorrect", None, 1),
    (5, True, "inconclusive", "fresh_recovery_exhausted", 0),
    (3, False, "inconclusive", "fresh_evidence_required", 0),
])
def test_premature_definitive_proposal_recovery(reviewer_db, rounds, ignore_required,
                                                 verdict, failure, tool_calls):
    db, store, _ = reviewer_db
    target = seed_trace(db)
    required = []

    class PrematureModel(FixtureModel):
        model = "offline"

        async def respond(self, instructions, messages, tools, max_output_tokens, *,
                          schema, require_tool=False):
            required.append(require_tool)
            if schema["name"] != "review_retrieval":
                return await super().respond(instructions, messages, tools, max_output_tokens, schema=schema)
            if require_tool and not ignore_required:
                assert tools and "Fresh evidence is required" in messages[-1]["content"]
                return ModelRound(calls=(ToolCall("recovery_call", "get_user_account", json_text(ARGS)),))
            return ModelRound(text=json_text({"ready": True}))

    async def lookup(*_):
        return LOOKUP

    async def run():
        job = (await store.enqueue(target))["id"]
        return await run_one(store, PrematureModel(), lookup, Redactor(), Limits(rounds=rounds),
                             "", job_id=job)

    assert asyncio.run(run()) == verdict
    diag, usage = db.execute("SELECT diagnostics, usage FROM pulse_review.execution_outcomes").fetchone()
    assert (diag["failure"]["code"] if diag["failure"] else None) == failure
    assert usage["tool_calls"] == tool_calls
    assert required == ([False] if rounds == 3 else [False, True] + ([False] * 3 if tool_calls else []))
    assert ("fresh_evidence_recovery" in diag) == (rounds == 5)


def test_immediately_inconclusive_review_needs_no_recovery(reviewer_db):
    db, store, _ = reviewer_db
    target = seed_trace(db)

    class UncertainModel:
        model = "offline"

        async def respond(self, *args, **kwargs):
            assert "require_tool" not in kwargs
            return ModelRound(text=json_text({"ready": False}))

    async def run():
        job = (await store.enqueue(target))["id"]
        return await run_one(store, UncertainModel(), None, Redactor(), Limits(), "", job_id=job)

    assert asyncio.run(run()) == "inconclusive"
    assert db.execute("SELECT usage->>'rounds', diagnostics#>>'{failure,code}' FROM pulse_review.execution_outcomes").fetchone() == (
        "1", "retrieval_insufficient",
    )


@pytest.mark.parametrize("fail_budget", [False, True])
def test_staged_review_isolates_each_claim_and_uses_shared_budget(reviewer_db, fail_budget):
    db, store, _ = reviewer_db
    target = seed_trace(db)
    db.execute("UPDATE pulse_support_trace.answers SET answer = %s WHERE investigation_id = %s",
               ("Alice has an account. Alice is on the paid plan. [E1]", target))
    stages = []

    class MixedModel(FixtureModel):
        async def respond(self, instructions, messages, tools, max_output_tokens, *, schema):
            stage = schema["name"]
            assert "Current UTC date:" in instructions
            assert "2026-11-05 inclusive to 2026-12-01 exclusive" in instructions
            assert "Preserve explicit dates" in instructions
            stages.append(stage)
            if stage != "review_claim":
                return await super().respond(instructions, messages, tools, max_output_tokens, schema=schema)
            assert not tools and len(messages) == 1
            payload = json.loads(messages[0]["content"])
            key = payload["claim_id"]
            assert payload["claim"] == ("Alice has an account." if key == 1 else "Alice is on the paid plan.")
            assert set(payload) == {"claim_id", "claim", "original_evidence", "fresh_evidence"}
            claim = {**decision("correct" if key == 1 else "incorrect")["claims"][0], "claim_id": key}
            return ModelRound(text=json_text(claim), input_tokens=25_000 if fail_budget and key == 2 else 1)

    async def lookup(*_):
        return LOOKUP

    async def run():
        job = (await store.enqueue(target))["id"]
        return await run_one(store, MixedModel(), lookup, Redactor(), Limits(), "", job_id=job)

    assert asyncio.run(run()) == ("inconclusive" if fail_budget else "incorrect")
    assert stages == ["review_retrieval", "review_retrieval", "review_claim", "review_claim"] + (
        [] if fail_budget else ["review_correction"]
    )
    assert db.execute("SELECT count(*) FROM pulse_review.corrections").fetchone() == (0 if fail_budget else 1,)
    if fail_budget:
        assert db.execute("""
            SELECT diagnostics#>>'{failure,code}', jsonb_array_length(diagnostics->'partial_assessments')
            FROM pulse_review.execution_outcomes
            """).fetchone() == ("input_limit", 1)
