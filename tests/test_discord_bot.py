import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import NAMESPACE_URL, uuid5

import discord
import pytest

from pulse_discord.bot import FAILURE, SupportBot, split_reply
from pulse_support.evidence import Redactor
from pulse_support.tools import GITHUB_ENV, MCP_ENV


def make_bot(investigate, **options):
    bot = SupportBot(investigate, **options)
    bot._connection.user = SimpleNamespace(id=42)
    return bot


def message(content="<@42> What changed?", channel_id=10):
    channel = SimpleNamespace(id=channel_id, send=AsyncMock(), typing=MagicMock())
    return SimpleNamespace(
        guild=SimpleNamespace(id=5), author=SimpleNamespace(bot=False),
        webhook_id=None, mentions=[SimpleNamespace(id=42)], content=content, channel=channel,
    )


@pytest.mark.parametrize("kind", ["dm", "bot", "webhook", "other_guild", "no_mention", "implicit"])
def test_ignores_outside_explicit_guild_mentions(kind):
    investigate = AsyncMock()
    bot = make_bot(investigate, allowed_guild_id=5)
    incoming = message()
    if kind == "dm":
        incoming.guild = None
    elif kind == "bot":
        incoming.author.bot = True
    elif kind == "webhook":
        incoming.webhook_id = 1
    elif kind == "other_guild":
        incoming.guild.id = 6
    elif kind == "no_mention":
        incoming.mentions = []
    else:
        incoming.content = "Reply without an explicit mention"
    asyncio.run(bot.on_message(incoming))
    investigate.assert_not_awaited()
    incoming.channel.send.assert_not_awaited()


def test_replies_in_origin_and_reuses_channel_conversation():
    investigate = AsyncMock(return_value="One finding. [E1]\n\nSources\n\n[E1] https://github.com/pulse/example")
    bot = make_bot(investigate)
    first = message("<@!42> What changed? <@42>", channel_id=91)
    second = message(channel_id=91)
    other_thread = message(channel_id=92)

    async def run():
        for incoming in (first, second, other_thread):
            await bot.on_message(incoming)

    asyncio.run(run())
    calls = investigate.await_args_list
    assert calls[0].args == ("What changed?", uuid5(NAMESPACE_URL, "pulse:discord:channel:91"))
    assert calls[0] == calls[1]
    assert calls[1].args[1] != calls[2].args[1]
    first.channel.typing.return_value.__aenter__.assert_awaited_once()
    first.channel.typing.return_value.__aexit__.assert_awaited_once()
    reply = first.channel.send.await_args
    assert reply.args == (investigate.return_value,)
    assert reply.kwargs["allowed_mentions"].to_dict() == {"parse": []}
    assert bot.intents.guild_messages and bot.intents.guilds
    assert not bot.intents.message_content and not bot.intents.dm_messages


def test_empty_question():
    investigate = AsyncMock()
    incoming = message("<@42>")
    asyncio.run(make_bot(investigate).on_message(incoming))
    investigate.assert_not_awaited()
    assert "question" in incoming.channel.send.await_args.args[0]


def test_split_keeps_citations_and_utf16_limit():
    url = "https://github.com/pulse/example/commit/" + "a" * 40
    citation = f"[E1] {url}"
    text = ("😀 " * 665) + "Result [E1]\n\nSources\n\n" + citation
    chunks = list(split_reply(text))
    assert len(chunks) > 1
    assert "".join(chunks) == text
    assert any(citation in chunk for chunk in chunks)
    assert all(len(chunk.encode("utf-16-le")) // 2 <= 2_000 for chunk in chunks)


def test_conversation_and_global_concurrency():
    async def run():
        started = asyncio.Event()
        release = asyncio.Event()

        async def investigate(question, conversation_id):
            started.set()
            await release.wait()
            return "Done"

        bot = make_bot(investigate, max_concurrency=1)
        task = asyncio.create_task(bot.on_message(message()))
        await started.wait()
        same = message()
        other = message(channel_id=11)
        await bot.on_message(same)
        await bot.on_message(other)
        assert "already running" in same.channel.send.await_args.args[0]
        assert "busy" in other.channel.send.await_args.args[0]
        release.set()
        await task
        await bot.on_message(other)
        assert other.channel.send.await_args.args == ("Done",)
        assert not bot.active

    asyncio.run(run())


def test_reservations_release_after_investigation_and_delivery_failures(caplog):
    investigate = AsyncMock(side_effect=[RuntimeError("private data"), "Done", "Again"])
    bot = make_bot(investigate, max_concurrency=1)
    incoming = message()

    async def run():
        await bot.on_message(incoming)
        assert incoming.channel.send.await_args.args == (FAILURE,)
        incoming.channel.send.side_effect = discord.Forbidden(
            SimpleNamespace(status=403, reason="private data"), "private data",
        )
        await bot.on_message(incoming)
        assert not bot.active
        incoming.channel.send.side_effect = None
        await bot.on_message(incoming)
        assert incoming.channel.send.await_args.args == ("Again",)

    asyncio.run(run())
    assert "private data" not in caplog.text
    assert not bot.active


def test_discord_token_is_redacted_and_excluded_from_subprocesses(monkeypatch):
    token = "synthetic-discord-fixture"
    monkeypatch.setenv("DISCORD_BOT_TOKEN", token)
    assert Redactor.from_env().text(f"message {token}") == "message [redacted]"
    assert "DISCORD_BOT_TOKEN" not in MCP_ENV
    assert "DISCORD_BOT_TOKEN" not in GITHUB_ENV
