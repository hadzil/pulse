Perform a final integration smoke test of the Pulse database MCP server against the existing local Docker Compose database.

Use the official MCP client over stdio to launch the MCP server and:

1. Discover and list the three available tools.
2. Call get_user_account for [alice@example.com](mailto:alice@example.com).
3. Call get_user_sharing_status for [alice@example.com](mailto:alice@example.com).
4. Call get_user_task_summary for [alice@example.com](mailto:alice@example.com).
5. Test a nonexistent account and a malformed email.

Report the actual structured tool responses.

Use the existing environment configuration without displaying credentials. Do not reset the database, modify application data or change permissions.

If Alice's current state differs from the original demo seed, report the discrepancy rather than silently correcting it.

Record the actual verification results in DEVLOG.md and save this prompt in docs/prompts/011-database-mcp-verification.md.

Do not commit or push.
