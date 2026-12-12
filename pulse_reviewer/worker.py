"""Run reviews serially and leave crash recovery to the durable lease."""

import asyncio

import psycopg

from pulse_reviewer.review import Review
from pulse_reviewer.storage import MAX_ATTEMPTS
from pulse_support.orchestrator import run_investigation
from pulse_support.storage import StorageError


class ReviewAttempt:
    """Adapt shared tool-attempt callbacks to the claimed reviewer job."""

    def __init__(self, store, job):
        self.store = store
        self.job = job

    async def start(self, _):
        pass

    async def attempt(self, _, row):
        try:
            await self.store.record_tool(self.job, row)
        except psycopg.Error:
            raise StorageError("Reviewer tool trace could not be written.") from None

    async def finish(self, _, outcome):
        pass


async def run_one(store, provider, tools, redactor, limits, repository, *, automatic=False, job_id=None):
    # Reserve time for loading, bounded storage operations, and finalization.
    job = await store.claim(limits.seconds + 25, automatic=automatic, job_id=job_id)
    if job is None:
        return None
    try:
        async with asyncio.timeout(5):
            trace = await store.load(job["investigation_id"])
    except (TimeoutError, psycopg.Error, StorageError):
        outcome = {"verdict": "inconclusive", "text": "The original investigation could not be loaded.",
                   "stop_reason": "original_unavailable", "usage": {}}
    else:
        review = Review(trace, redactor)
        outcome = await run_investigation(
            trace["question"], provider, tools, ReviewAttempt(store, job), redactor, limits,
            repository=repository, review=review,
        )
    report = {key: value for key, value in outcome.items()
              if key not in {"investigation_id", "conversation_id", "finished_at", "trace_complete"}}
    retry = report["stop_reason"] in {"provider_failed", "trace_unavailable", "original_unavailable"}
    if not await store.finalize(job, report, retry=retry):
        return None
    return "retry_scheduled" if retry and job["attempt"] < MAX_ATTEMPTS else report["verdict"]
