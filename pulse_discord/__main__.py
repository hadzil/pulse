"""Start the Discord transport using the existing Pulse support runtime."""

import asyncio
import logging
import os

from pulse_discord.bot import SupportBot
from pulse_support.config import Limits
from pulse_support.evidence import Redactor
from pulse_support.orchestrator import investigate
from pulse_support.provider import OpenAIProvider
from pulse_support.storage import TraceStore
from pulse_support.tools import execute_tool


async def main():
    token = os.getenv("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        print("Discord bot configuration is missing.")
        return 1
    try:
        guild = os.getenv("DISCORD_ALLOWED_GUILD_ID", "").strip()
        guild_id = int(guild) if guild else None
        concurrency = int(os.getenv("DISCORD_MAX_CONCURRENCY", "2"))
        if (guild_id is not None and guild_id <= 0) or concurrency < 1:
            raise ValueError
        limits = Limits.from_env()
        store = TraceStore.from_env()
        redactor = Redactor.from_env()
        repository = os.getenv("PULSE_GITHUB_REPO", "")
        provider = OpenAIProvider.from_env()
    except Exception:
        print("Discord or support agent configuration is missing or invalid.")
        return 1

    async def investigate_question(question, conversation_id):
        outcome = await investigate(
            question, provider, execute_tool, store, redactor, limits,
            conversation_id=conversation_id, repository=repository,
        )
        return redactor.text(outcome["text"])

    try:
        async with SupportBot(investigate_question, allowed_guild_id=guild_id,
                              max_concurrency=concurrency) as bot:
            await bot.start(token)
    except Exception:
        print("Discord bot could not start or maintain its connection.")
        return 1
    finally:
        await provider.close()
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger().setLevel(logging.WARNING)
    logging.getLogger("pulse_discord").setLevel(logging.INFO)
    discord_logger = logging.getLogger("discord")
    discord_logger.addHandler(logging.NullHandler())
    discord_logger.propagate = False
    raise SystemExit(asyncio.run(main()))
