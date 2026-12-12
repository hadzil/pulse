# Pulse — Evidence-grounded Support Agents

Pulse is a fictional to-do application and AI-powered support workflow built for the Kpler technical assessment.

**Live application** · [pulse-rough-lake-305.fly.dev](https://pulse-rough-lake-305.fly.dev)

## Quick start

From the repository root, with Docker and Docker Compose installed:

```powershell
docker compose up --build -d --wait
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The default setup requires no external credentials. See [Setup and verification](docs/SETUP.md) for demo accounts, agent configuration, Discord integration, and testing.

## Architecture

- **Application** · FastAPI, SQLAlchemy, and PostgreSQL, with server-rendered pages and optional PostHog analytics.
- **Support agent** · OpenAI function calling with three evidence sources: hosted PostHog MCP, read-only GitHub CLI access, and a custom PostgreSQL MCP server.
- **Reviewer** · Independent evidence retrieval, focused claim-level assessment, and deterministic verdict aggregation. A validated contradiction can produce a correction draft that requires explicit human approval.
- **Interfaces** · Discord channel and thread mentions, CLI commands, and a read-only review dashboard.
- **Deployment** · Fly.io and Neon PostgreSQL, with GitHub Actions continuous deployment.

## Design choices

- Lightweight Python orchestration makes tool selection, validation, and execution limits explicit.
- Restricted database roles, scoped credentials, and bounded outputs limit what each component can access or return.
- Persistent investigation traces, citations, and review history make decisions auditable.
- Separate reviewer stages address factual classification errors observed in live testing.
- Automatic and on-demand reviews support deduplication, bounded retries, and human-controlled correction approval.

## Verification

- 142 PostgreSQL tests passed from a clean clone of the public repository.
- 5,854 synthetic PostHog events matched a simulated analytics regression and recovery.
- Support, Discord, and reviewer workflows were verified live.
- The public deployment and GitHub Actions deployment workflow were verified.

## Scope and limitations

- Plan upgrades are simulated. Reminder times can be saved. Payment processing and notification delivery are outside scope.
- The public app uses hosted PostgreSQL. Agents and review history run locally against fictional demo data.
- Automatic reviewing is disabled by default to avoid unexpected processing costs.
- Approved corrections are recorded locally without automatic Discord publication.
- Reviewer assessments depend on the model. Incomplete evidence can yield an inconclusive verdict.

## Development

AI coding tools were used extensively throughout implementation
and testing.

- [Development summary](DEVELOPMENT_SUMMARY.md) — development
  approach, design decisions, challenges and lessons learned.
- [Detailed development log](DEVLOG.md) — implementation history,
  experiments and verification results.
- [Key AI prompts](docs/prompts) — preserved prompts used
  throughout development.