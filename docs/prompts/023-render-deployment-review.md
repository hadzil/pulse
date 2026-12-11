Inspect the current Pulse application configuration and Dockerfile for deployment on Render's free tier.

I intend to deploy only the Pulse web application and a managed PostgreSQL database. The support agent, Discord bot and future reviewer will continue running locally through Docker Compose.

Check:

- HTTP port binding and Render PORT compatibility.
- PostgreSQL connection configuration and TLS requirements.
- Secure session cookies and session secret configuration.
- Health check endpoint.
- Database initialization on first startup.
- PostHog event ingestion configuration.
- Demo account seeding without exposing credentials.
- Whether the hosted database can safely be queried by the local read-only database MCP server, without compromising our existing local investigation traces.

Prefer minimal changes and preserve existing local functionality.

Propose the deployment architecture, required environment variables and exact manual Render setup steps. Explain any limitations or security tradeoffs.

Save the prompt and update DEVLOG.md. Wait for approval before modifying code. Do not deploy, commit or push.
