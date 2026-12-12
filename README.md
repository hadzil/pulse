# Pulse

Pulse is a server-rendered to-do app and an evidence-grounded support workflow built for the Kpler technical assessment.

- **Web app** manages lists, tasks, sharing, and simulated plan upgrades and reminders.
- **Support** uses scoped PostgreSQL, GitHub, and PostHog lookups, with optional Discord replies.
- **Review** checks support claims against fresh evidence and drafts corrections for explicit human approval. The localhost dashboard shows review history and decision status.

## Run locally

From the repository root with Docker and Docker Compose installed:

```powershell
docker compose up --build -d --wait
```

Open [Pulse](http://127.0.0.1:8000). PostgreSQL stays on the Compose network. Analytics and agent services are opt-in.

See [Setup and verification](docs/SETUP.md) for fictional accounts, optional services, offline tests, and cleanup. The [development log](DEVLOG.md) records the implementation and verified results.
