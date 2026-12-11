The PostHog personal API key permissions have been updated to include query:read and project:read, restricted to project 393274.

Repeat the live hosted PostHog MCP verification from prompt 015 using Docker Compose.

First verify whether project-get is now advertised and whether active project verification succeeds.

If successful, complete all previously blocked analytics verification checks, including the expected event totals, daily breakdown, regression period and recovery.

If project-get is still unavailable, report the discovered tool names and investigate the discrepancy without changing the implementation or requesting broader permissions.

Do not expose credentials or attempt write operations.

Update DEVLOG.md with the actual results and save this prompt as docs/prompts/016-posthog-reverification.md.

Do not commit or push.
