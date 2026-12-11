"""Mention handling and bounded replies for Pulse support."""

import logging
import re
from uuid import NAMESPACE_URL, uuid5

import discord


LOG = logging.getLogger(__name__)
MESSAGE_LIMIT = 2_000
FAILURE = "Pulse could not finish this investigation. Please try again."


def split_reply(text):
    """Keep normal source URLs and citation IDs intact across message boundaries."""
    while text:
        units = 0
        end = 0
        for character in text:
            units += 2 if ord(character) > 0xFFFF else 1
            if units > MESSAGE_LIMIT:
                break
            end += 1
        if end < len(text):
            prefix = text[:end]
            line_end = prefix.rfind("\n")
            if line_end >= 0 and prefix[:line_end].strip():
                end = line_end + 1
            elif not (text[end - 1].isspace() or text[end].isspace()):
                word_end = max(prefix.rfind(" "), prefix.rfind("\t"))
                if word_end >= 0 and prefix[:word_end].strip():
                    end = word_end + 1
        yield text[:end]
        text = text[end:]


class SupportBot(discord.Client):
    def __init__(self, investigate_question, *, allowed_guild_id=None, max_concurrency=2):
        if max_concurrency < 1:
            raise ValueError("Discord concurrency must be positive.")
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none(),
                         max_messages=None)
        self.investigate_question = investigate_question
        self.allowed_guild_id = allowed_guild_id
        self.max_concurrency = max_concurrency
        self.active = set()

    async def on_ready(self):
        LOG.info("Discord authentication and gateway readiness confirmed.")
        if self.allowed_guild_id is not None:
            guild = self.get_guild(self.allowed_guild_id)
            if guild is None or guild.unavailable:
                LOG.warning("The configured Discord server is unavailable to the bot.")
            else:
                LOG.info("The configured Discord server is available to the bot.")

    async def on_message(self, message):
        if (self.user is None or message.guild is None or message.author.bot
                or message.webhook_id is not None
                or (self.allowed_guild_id is not None and message.guild.id != self.allowed_guild_id)
                or all(user.id != self.user.id for user in message.mentions)):
            return
        question, mentions = re.subn(rf"<@!?{self.user.id}>", "", message.content)
        if not mentions:
            return
        question = question.strip()
        channel = message.channel
        conversation_id = uuid5(NAMESPACE_URL, f"pulse:discord:channel:{channel.id}")
        if not question:
            await self.send_reply(channel, "Mention me with a Pulse support question.")
            return
        if conversation_id in self.active:
            await self.send_reply(channel, "An investigation is already running here.")
            return
        if len(self.active) >= self.max_concurrency:
            await self.send_reply(channel, "Pulse support is busy. Please try again shortly.")
            return

        self.active.add(conversation_id)
        try:
            try:
                async with channel.typing():
                    answer = await self.investigate_question(question, conversation_id)
            except Exception:
                LOG.warning("Discord investigation failed.")
                answer = FAILURE
            await self.send_reply(channel, answer)
        finally:
            self.active.discard(conversation_id)

    async def send_reply(self, channel, text):
        try:
            for chunk in split_reply(text):
                if chunk.strip():
                    await channel.send(chunk, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            LOG.warning("Discord reply delivery failed.")
