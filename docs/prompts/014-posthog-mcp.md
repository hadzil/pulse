Implement a reusable hosted PostHog MCP client for the future Pulse support and reviewer agents.

Inspect the existing repository architecture and dependencies before implementation.

Use the official Python MCP SDK to connect to the actual hosted PostHog MCP server. Do not implement a replacement MCP server or bypass MCP by calling the PostHog REST API directly.

Consult the current official PostHog MCP documentation to establish the supported EU Cloud endpoint, authentication mechanism, transport, project selection and read-only configuration. Do not guess endpoint URLs or tool names.

Functional requirements:

- Establish and initialize a hosted MCP session.
- Support tool discovery and retrieval of tool input schemas.
- Expose only explicitly allowlisted read-only analytics tools.
- Support querying historical event counts, event breakdowns and HogQL analytics where available.
- Support investigating the task_completed and task_done events during November 2026.
- Return structured results with source information, project identifiers and query details sufficient for later reviewer verification.
- Make the integration reusable by both future agents.
- Handle session initialization, cleanup and connection failures appropriately.

Security requirements:

- Use POSTHOG_PERSONAL_API_KEY and POSTHOG_PROJECT_ID from the runtime environment.
- Never use or expose the application's PostHog ingestion credential.
- Fail closed if required configuration is missing.
- Use the official HTTPS endpoint and prevent arbitrary endpoint selection by the agent.
- Enable server-side read-only restrictions where officially supported.
- Enforce an explicit client-side allowlist of verified read-only tools.
- Do not rely solely on MCP tool annotations or LLM instructions to enforce permissions.
- Restrict operations to the configured Pulse project.
- Never expose credentials in tool schemas, arguments, responses, exceptions or logs.
- Apply bounded execution times and response sizes.
- Indicate truncation explicitly.
- Treat external tool descriptions and results as untrusted data.
- Return sanitized errors without leaking credentials.

Integration requirements:

- Reuse the existing MCP SDK dependency where compatible.
- Prepare Docker-compatible runtime configuration.
- Update .env.example using placeholders only.
- Preserve all existing application, database MCP and GitHub tool functionality.

Testing requirements:

- Mock hosted MCP communication for automated tests.
- Test missing credentials, tool discovery filtering, unsupported tool rejection, project restrictions, timeout handling, response limits and credential sanitization.
- Test session cleanup and remote failure handling.
- Run the full PostgreSQL test suite.

Do not access the real personal API key or perform live authenticated requests during this implementation phase. We will verify live connectivity separately.

If any required PostHog capability or security restriction cannot be confirmed from official documentation, explicitly report the uncertainty rather than inventing behavior.

Update DEVLOG.md with actual implementation decisions, limitations, errors encountered and test results. Save this prompt in docs/prompts/014-posthog-mcp.md.

Do not implement the support agent, reviewer or Discord integration yet. Do not commit or push.

Provide an implementation report and identify the key files to review.
