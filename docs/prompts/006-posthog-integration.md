Implement the PostHog analytics integration for Pulse.

Requirements:

- Inspect the existing analytics abstraction in app/analytics.py and preserve its interface where practical.
- Integrate the official PostHog Python SDK.
- Configure POSTHOG_PROJECT_API_KEY and POSTHOG_HOST through environment variables.
- Use [https://eu.i.posthog.com](https://eu.i.posthog.com) as the default ingestion endpoint.
- Preserve all six existing event names and their business semantics.
- Use stable user IDs as distinct IDs and UTC timestamps.
- Do not send passwords, email addresses, task titles or other unnecessary personal data.
- Preserve the no-op analytics implementation when no project key is configured, so docker compose up works without external credentials.
- Analytics failures must not cause successful database operations to appear unsuccessful to users.
- Manage the SDK lifecycle and flush pending events during graceful application shutdown.
- Update Compose configuration, dependencies and .env.example using placeholders only.
- Add tests using mocked analytics clients. Tests must not send real events.
- Run the full PostgreSQL test suite and verify Docker Compose startup.
- Update DEVLOG.md with actual decisions, results and limitations.
- Save this prompt in docs/prompts/006-posthog-integration.md.

Do not implement the simulated regression, synthetic event generator, MCP integration or agents yet.

Do not access or print real credentials. Do not commit or push changes.

Report the implementation, tests and remaining limitations.
