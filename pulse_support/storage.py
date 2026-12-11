"""Append-only persistence using the dedicated support writer."""

import os

import psycopg
from psycopg.types.json import Jsonb


WRITER = "pulse_support_writer"
SCHEMA = "pulse_support_trace"
TABLES = ("investigations", "tool_attempts", "answers")


class StorageError(Exception):
    pass


class TraceStore:
    def __init__(self, **connection):
        self._connection = connection

    @classmethod
    def from_env(cls):
        password = os.getenv("SUPPORT_DB_PASSWORD")
        if not password or password == os.getenv("MCP_DB_PASSWORD"):
            raise StorageError("Configure a separate support trace writer password.")
        return cls(
            host=os.getenv("SUPPORT_DB_HOST", "localhost"),
            port=os.getenv("SUPPORT_DB_PORT", "5432"),
            dbname=os.getenv("SUPPORT_DB_NAME", "pulse"),
            user=WRITER, password=password,
        )

    async def _append(self, query, values):
        try:
            async with await psycopg.AsyncConnection.connect(
                **self._connection, connect_timeout=3,
                options="-c statement_timeout=2000 -c lock_timeout=1500",
            ) as connection:
                await connection.execute(query, values)
        except (psycopg.Error, ValueError):
            raise StorageError("The support trace could not be written.") from None

    async def start(self, investigation):
        await self._append(
            """INSERT INTO pulse_support_trace.investigations
               (id, conversation_id, question, model, started_at, limits)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (investigation["id"], investigation["conversation_id"], investigation["question"],
             investigation["model"], investigation["started_at"], Jsonb(investigation["limits"])),
        )

    async def attempt(self, investigation_id, row):
        evidence = row.get("evidence") or {}
        await self._append(
            """INSERT INTO pulse_support_trace.tool_attempts
               (investigation_id, ordinal, round_number, tool, arguments, started_at,
                finished_at, error, evidence_id, result, sources, truncated, model_truncated)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT DO NOTHING""",
            (investigation_id, row["ordinal"], row["round_number"], row["tool"],
             Jsonb(row["arguments"]) if row["arguments"] is not None else None,
             row["started_at"], row["finished_at"], row["error"], evidence.get("evidence_id"),
             Jsonb(evidence["result"]) if evidence else None, Jsonb(evidence.get("sources", [])),
             evidence.get("truncated", False), evidence.get("model_truncated", False)),
        )

    async def finish(self, investigation_id, outcome):
        await self._append(
            """INSERT INTO pulse_support_trace.answers
               (investigation_id, finished_at, answer, qualified, stop_reason, citations, usage)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (investigation_id, outcome["finished_at"], outcome["text"], outcome["qualified"],
             outcome["stop_reason"], Jsonb(outcome["citations"]), Jsonb(outcome["usage"])),
        )
