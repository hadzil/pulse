Implement the Discord communication layer for the existing Pulse support agent.

Use discord.py and reuse the existing investigate() orchestration function. Do not duplicate the investigation logic or introduce another agent framework.

Requirements:

- Respond only to explicit bot mentions in server channels and threads.
- Ignore bot-generated messages, direct messages and messages without mentions.
- Extract the question by removing the bot mention.
- Reply in the originating channel or thread, preserving citations.
- Use stable conversation identifiers derived from the Discord channel or thread ID, while preserving unique investigation IDs.
- Handle Discord's message length limits without losing citations.
- Provide a typing indicator while an investigation is running.
- Prevent overlapping investigations within the same conversation and bound global concurrency.
- Handle empty questions and investigation failures gracefully.

Security:

- Read DISCORD_BOT_TOKEN from the environment and add it to the existing secret redaction configuration.
- Never expose the Discord token to the model, subprocesses, traces or logs.
- Use minimal Discord gateway intents. Explicit mentions should not require privileged Message Content Intent.
- Support an optional allowed server ID to restrict bot usage.
- Disable outgoing mentions to prevent model-generated mass notifications.
- Do not retrieve unrelated Discord messages or conversation history.

Deployment and verification:

- Add a separate Discord service to Docker Compose, reusing existing support infrastructure and restricted database permissions.
- Update .env.example with placeholders only.
- Add focused automated tests using mocked Discord messages and investigation execution.
- Run the full PostgreSQL test suite and build the Discord service.
- Preserve the existing investigation traces for reviewer testing.
- Do not connect to Discord or make paid model requests until explicitly authorized.
- Save this prompt and update DEVLOG.md with actual implementation decisions, limitations and test results.

Keep the implementation minimal. Inspect the existing architecture, propose the implementation plan and wait for approval before modifying code. Do not commit or push.
