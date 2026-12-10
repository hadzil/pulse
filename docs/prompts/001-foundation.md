We are building Pulse, a fictional to-do application for an AI Enablement Engineer technical assessment.

Implement Phase 1 only: the minimal functional application and database foundation.

**Technology stack:**

- Python 3.12, FastAPI, SQLAlchemy 2
- PostgreSQL
- Jinja2 templates and simple CSS
- pytest and Docker Compose

**Functional requirements:**

- User registration and login.
- Create to-do lists.
- Add tasks with optional due dates.
- Mark tasks as completed.
- Share lists with other registered users.
- Free and paid subscription plans.
- Free users can share at most one distinct list; paid users have unlimited shared lists.
- Paid users can configure reminders. Actual notification delivery is out of scope.
- Simulated subscription upgrade, without payment processing.

**Engineering requirements:**

- Separate database models, business logic and HTTP routes.
- Enforce authentication, ownership and sharing permissions server-side.
- Hash passwords securely.
- Provide deterministic synthetic demo data, including alice@example.com, a free user who has reached her sharing limit.
- Prepare a clean analytics interface for future PostHog integration, with events `signed_up`, `list_created`, `task_added`, `task_completed`, `list_shared` and `upgraded`. Do not connect PostHog yet.
- Use environment variables for configuration and secrets.
- Create `.gitignore` and `.env.example`. Never commit actual credentials.
- Application and database must start with `docker compose up`.
- Add a health endpoint and tests covering core business rules.
- Keep dependencies minimal and code readable.

**Workflow:**

1. Inspect the repository.
2. Explain your proposed architecture and file structure before implementation, then wait for my approval.
3. After approval, implement and test the application.
4. Create `DEVLOG.md` and `docs/prompts/001-foundation.md` to preserve the actual development process and this prompt. Do not invent development mistakes or results.
5. Report files created, tests run, actual results and limitations.

Do not implement AI agents, Discord, MCP servers or deployment yet. Do not push to GitHub or commit without my approval.
