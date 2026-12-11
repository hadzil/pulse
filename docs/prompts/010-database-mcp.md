Implement a custom MCP server over the Pulse PostgreSQL database for the future support and reviewer agents.

Inspect the existing application architecture, database models, business rules and Docker Compose configuration before implementation.

Use the official Python MCP SDK with FastMCP. Prefer stdio transport for local agent integration unless there is a concrete reason to choose another transport.

Expose three purpose-built read-only tools:

1. get_user_account(email)
   Return whether the account exists, its user ID and subscription plan.
2. get_user_sharing_status(email)
   Return the user's plan, number of distinct owned lists already shared, applicable sharing limit, remaining sharing capacity and relevant list identifiers. Correctly distinguish distinct shared lists from the number of recipients.
3. get_user_task_summary(email)
   Return aggregate counts of owned lists, total tasks, completed tasks and outstanding tasks.

Security requirements:

- Create a dedicated PostgreSQL login role for the MCP server.
- Enforce read-only access through actual database permissions, not LLM instructions or application conventions alone.
- Prefer granting SELECT only on narrowly scoped database views containing the necessary fields.
- Prevent access to password hashes, underlying unrestricted tables.
- Ensure the role does not inherit elevated privileges.
- Use parameterized queries and validate email inputs.
- Do not expose arbitrary SQL execution.
- Cap tool output sizes and list lengths, explicitly indicating truncation.
- Return structured results with source identifiers suitable for citations.
- Do not expose credentials, connection strings or raw database exceptions in tool responses.
- Keep MCP credentials separate from application database credentials.
- Configure secrets through environment variables and provide safe local development configuration.

Integration requirements:

- Integrate with the existing Docker Compose setup.
- Ensure database permissions can be provisioned for both fresh and existing PostgreSQL volumes without deleting application data.
- Preserve all existing application behavior.
- Provide a reproducible command to launch the MCP server and a way to test it using an actual MCP client.

Testing requirements:

- Verify all three tools against the seeded database.
- Verify Alice's free-plan sharing limit.
- Test unknown users and malformed inputs.
- Verify the MCP database role cannot insert, update or delete records.
- Verify it cannot read password hashes or unauthorized tables.
- Verify output limits.
- Run the existing PostgreSQL test suite.

Update DEVLOG.md with actual implementation decisions, security trade-offs, errors encountered and test results. Save this prompt in docs/prompts/010-database-mcp.md.

Do not implement the LLM agent, Discord integration or reviewer yet. Do not access real external credentials, commit or push.

Provide an implementation report, explain the permission model and identify the key files we should review.
