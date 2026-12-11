Perform live end-to-end verification of the hosted PostHog MCP client using the dedicated personal API key and project ID already configured in .env.

Use the actual implementation through the prepared Docker Compose service.

Verify:

1. Successful MCP session initialization against the official hosted endpoint.
2. Successful verification of active project ID 393274.
3. Discovery of the allowlisted execute-sql tool and compatibility of its actual input schema.
4. Retrieval of total event counts for the synthetic dataset between November 5 and December 1, 2026, end exclusive.
5. Confirm that task_completed returns 2166 events and task_done returns 407 events.
6. Retrieve the daily breakdown and verify that task_completed disappears between November 12 and 15 while task_done appears.
7. Confirm that combined completion activity remains relatively stable during the regression.
8. Verify that results include the exact HogQL query, project ID and truncation status.
9. Verify that missing credentials and unsupported tool requests fail closed.

Do not attempt write operations. Do not expose credentials in output, logs or reports.

If live verification fails, identify the exact cause and report it before changing the implementation or requesting additional permissions.

Distinguish verified runtime behavior from unverified credential permissions.

Update DEVLOG.md with actual verification results and save this prompt in docs/prompts/015-posthog-verification.md.

Do not commit or push.
