"""Queue a specific review or run the opt-in PostgreSQL worker."""

import argparse
import asyncio
import os
from uuid import UUID

import psycopg

from pulse_reviewer.storage import ReviewStore
from pulse_reviewer.worker import run_one
from pulse_support.config import Limits
from pulse_support.evidence import Redactor
from pulse_support.provider import OpenAIProvider, ProviderError
from pulse_support.storage import StorageError
from pulse_support.tools import execute_tool


async def main(args):
    store = ReviewStore.from_env()
    if args.command == "enqueue":
        job = await store.enqueue(args.investigation_id)
        if job is None:
            print("No completed investigation found.")
            return 1
        print(job["id"])
        return 0
    automatic = args.job is None and os.getenv("REVIEWER_AUTOMATIC", "").lower() == "true"
    limits = Limits.from_env("REVIEWER")
    if limits.seconds > 300:
        raise ValueError("Reviewer timeout must be at most 300 seconds.")
    provider = OpenAIProvider.from_env(key_env="REVIEWER_OPENAI_API_KEY", model_env="REVIEWER_OPENAI_MODEL")
    redactor = Redactor.from_env()
    try:
        while True:
            try:
                if automatic:
                    await store.discover()
                verdict = await run_one(store, provider, execute_tool, redactor, limits,
                                        os.getenv("PULSE_GITHUB_REPO", ""),
                                        automatic=automatic, job_id=args.job)
            except (psycopg.Error, StorageError):
                print("Reviewer database operation failed.", flush=True)
                if args.job is not None:
                    return 1
            else:
                if args.job is not None:
                    print(f"Review attempt outcome: {verdict or 'no eligible job'}")
                    return 0 if verdict else 1
            await asyncio.sleep(5)
    finally:
        await provider.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("enqueue").add_argument("investigation_id", type=UUID)
    commands.add_parser("work").add_argument("--job", type=UUID)
    try:
        raise SystemExit(asyncio.run(main(parser.parse_args())))
    except (psycopg.Error, ProviderError, StorageError, ValueError):
        print("Reviewer configuration or database operation failed.")
        raise SystemExit(1) from None
