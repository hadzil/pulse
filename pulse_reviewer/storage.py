"""Short PostgreSQL transactions for durable review execution."""

import os
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from pulse_support.storage import StorageError


ROLE = "pulse_reviewer"
MAX_ATTEMPTS = 3


class ReviewStore:
    def __init__(self, **connection):
        self.settings = connection

    @classmethod
    def from_env(cls):
        password = os.getenv("REVIEWER_DB_PASSWORD")
        if not password or password in (os.getenv("MCP_DB_PASSWORD"), os.getenv("SUPPORT_DB_PASSWORD")):
            raise StorageError("Configure a separate reviewer password.")
        return cls(host=os.getenv("REVIEWER_DB_HOST", "localhost"),
                   port=os.getenv("REVIEWER_DB_PORT", "5432"),
                   dbname=os.getenv("REVIEWER_DB_NAME", "pulse"), user=ROLE, password=password)

    async def connect(self):
        return await psycopg.AsyncConnection.connect(
            **self.settings, row_factory=dict_row, connect_timeout=3,
            options="-c statement_timeout=2500 -c lock_timeout=1500",
        )

    async def enqueue(self, investigation_id):
        async with await self.connect() as conn:
            result = await conn.execute("""
                INSERT INTO pulse_review.jobs (id, investigation_id, trigger)
                SELECT %s, investigation_id, 'manual' FROM pulse_support_trace.answers
                WHERE investigation_id = %s RETURNING id
                """, (uuid4(), investigation_id))
            return await result.fetchone()

    async def discover(self):
        async with await self.connect() as conn:
            rows = await conn.execute("""
                SELECT a.investigation_id FROM pulse_support_trace.answers a
                WHERE NOT EXISTS (SELECT 1 FROM pulse_review.jobs j
                                  WHERE j.investigation_id = a.investigation_id
                                    AND j.trigger = 'automatic')
                ORDER BY a.finished_at, a.investigation_id LIMIT 20
                """)
            for row in await rows.fetchall():
                await conn.execute("""
                    INSERT INTO pulse_review.jobs (id, investigation_id, trigger)
                    VALUES (%s, %s, 'automatic') ON CONFLICT DO NOTHING
                    """, (uuid4(), row["investigation_id"]))

    async def claim(self, lease_seconds, *, automatic=False, job_id=None):
        if lease_seconds <= 0:
            raise ValueError("Lease must be positive.")
        async with await self.connect() as conn:
            while True:
                cursor = await conn.execute("""
                    SELECT id, investigation_id, attempt, status FROM pulse_review.jobs
                    WHERE (%s::boolean OR trigger = 'manual')
                      AND (%s::uuid IS NULL OR id = %s)
                      AND ((status = 'queued' AND available_at <= clock_timestamp())
                           OR (status = 'running' AND lease_until <= clock_timestamp()))
                    ORDER BY available_at, created_at, id LIMIT 1 FOR UPDATE SKIP LOCKED
                    """, (automatic, job_id, job_id))
                job = await cursor.fetchone()
                if not job:
                    return None
                if job["status"] == "running":
                    await self._outcome(conn, job, "lease_expired", {})
                if job["attempt"] >= MAX_ATTEMPTS:
                    await conn.execute("""
                        INSERT INTO pulse_review.results (job_id, verdict, report)
                        VALUES (%s, 'inconclusive', %s)
                        """, (job["id"], Jsonb({
                            "verdict": "inconclusive", "stop_reason": "lease_expired",
                            "text": "The review exhausted its attempts after worker interruptions.",
                        })))
                    await self._finish_job(conn, job, "failed")
                    return None
                job["attempt"] += 1
                job["claim_token"] = uuid4()
                await conn.execute("""
                    UPDATE pulse_review.jobs
                    SET status = 'running', attempt = %s, claim_token = %s,
                        lease_until = clock_timestamp() + %s * interval '1 second'
                    WHERE id = %s
                    """, (job["attempt"], job["claim_token"], lease_seconds, job["id"]))
                await conn.execute("INSERT INTO pulse_review.executions (job_id, attempt) VALUES (%s, %s)",
                                   (job["id"], job["attempt"]))
                return job

    async def load(self, investigation_id):
        async with await self.connect() as conn:
            result = await conn.execute("""
                SELECT i.question, i.started_at::text, a.finished_at::text, a.answer,
                       a.qualified, a.stop_reason, a.citations
                FROM pulse_support_trace.investigations i
                JOIN pulse_support_trace.answers a ON a.investigation_id = i.id
                WHERE i.id = %s
                """, (investigation_id,))
            trace = await result.fetchone()
            if trace is None:
                raise StorageError("Completed support trace unavailable.")
            result = await conn.execute("""
                SELECT ordinal, round_number, tool, arguments, started_at::text, finished_at::text,
                       error, evidence_id, result, sources, truncated, model_truncated
                FROM pulse_support_trace.tool_attempts WHERE investigation_id = %s
                ORDER BY ordinal LIMIT 33
                """, (investigation_id,))
            attempts = await result.fetchall()
            return {**trace, "attempts": attempts[:32], "attempts_omitted": len(attempts) > 32}

    async def _owns_claim(self, conn, job):
        cursor = await conn.execute("""
            SELECT id FROM pulse_review.jobs WHERE id = %s AND status = 'running'
              AND claim_token = %s AND lease_until > clock_timestamp() FOR UPDATE
            """, (job["id"], job["claim_token"]))
        return await cursor.fetchone() is not None

    async def record_tool(self, job, row):
        trace = {**row, "started_at": row["started_at"].isoformat(),
                 "finished_at": row["finished_at"].isoformat()}
        async with await self.connect() as conn:
            if not await self._owns_claim(conn, job):
                raise StorageError("Review claim expired.")
            await conn.execute("""
                INSERT INTO pulse_review.tool_attempts (job_id, attempt, ordinal, trace)
                VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
                """, (job["id"], job["attempt"], row["ordinal"], Jsonb(trace)))

    @staticmethod
    async def _outcome(conn, job, error, usage, diagnostics=None):
        await conn.execute("""
            INSERT INTO pulse_review.execution_outcomes (job_id, attempt, error, usage, diagnostics)
            VALUES (%s, %s, %s, %s, %s)
            """, (job["id"], job["attempt"], error, Jsonb(usage),
                  Jsonb(diagnostics) if diagnostics is not None else None))

    @staticmethod
    async def _finish_job(conn, job, state):
        await conn.execute("""
            UPDATE pulse_review.jobs SET status = %s, claim_token = NULL, lease_until = NULL,
                finished_at = clock_timestamp() WHERE id = %s
            """, (state, job["id"]))

    async def finalize(self, job, report, *, retry=False):
        async with await self.connect() as conn:
            if not await self._owns_claim(conn, job):
                return False
            await self._outcome(conn, job, report.get("stop_reason"), report.get("usage", {}),
                                report.get("diagnostics"))
            if retry and job["attempt"] < MAX_ATTEMPTS:
                await conn.execute("""
                    UPDATE pulse_review.jobs SET status = 'queued', claim_token = NULL,
                        lease_until = NULL, available_at = clock_timestamp() + %s * interval '1 second'
                    WHERE id = %s
                    """, (5 * job["attempt"], job["id"]))
                return True
            await conn.execute("""
                INSERT INTO pulse_review.results (job_id, verdict, report) VALUES (%s, %s, %s)
                """, (job["id"], report["verdict"],
                      Jsonb({key: value for key, value in report.items() if key != "diagnostics"})))
            if report.get("correction"):
                await conn.execute("""
                    INSERT INTO pulse_review.corrections (id, job_id, content, citations)
                    VALUES (%s, %s, %s, %s)
                    """, (uuid4(), job["id"], report["correction"], Jsonb(report["correction_citations"])))
            await self._finish_job(conn, job, "completed")
            return True
