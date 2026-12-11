"""Run one Pulse support investigation from a local CLI."""

import argparse
import asyncio
import os
from uuid import UUID

from pulse_support.config import Limits
from pulse_support.evidence import Redactor
from pulse_support.orchestrator import investigate
from pulse_support.provider import OpenAIProvider, ProviderError
from pulse_support.storage import StorageError, TraceStore
from pulse_support.tools import execute_tool


async def main(question, conversation_id):
    try:
        limits = Limits.from_env()
        store = TraceStore.from_env()
        provider = OpenAIProvider.from_env()
    except (ValueError, StorageError, ProviderError):
        print("Support agent configuration is missing or invalid.")
        return 1
    try:
        outcome = await investigate(
            question, provider, execute_tool, store, Redactor.from_env(), limits,
            conversation_id=conversation_id, repository=os.getenv("PULSE_GITHUB_REPO", ""),
        )
    finally:
        await provider.close()
    print(outcome["text"])
    print(f"Investigation {outcome['investigation_id']} | Conversation {outcome['conversation_id']}")
    return 0 if outcome["trace_complete"] else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question")
    parser.add_argument("--conversation-id", type=UUID)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.question, args.conversation_id)))
