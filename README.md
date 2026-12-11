# Pulse

Pulse is a server-rendered to-do app for a technical assessment.

## Start the app

Run `docker compose up --build` and open <http://localhost:8000>. Compose waits for PostgreSQL, then starts the app and checks `/health`. The app creates its initial tables on startup. PostgreSQL keeps its data in a named volume.

Compose defaults are for local development and bind the app to localhost. Copy `.env.example` to `.env` to override them. Use a generated session secret and database password for any shared environment. Set `SESSION_HTTPS_ONLY=true` when serving the app over HTTPS. The app uses `DATABASE_URL` when supplied and otherwise builds its connection from the PostgreSQL environment variables. Compose does not publish the database port.

## Load synthetic data

After the app is healthy, run this command. Replace the placeholder with a synthetic password of at least 12 characters.

```sh
docker compose exec -e DEMO_PASSWORD='<synthetic-password>' app python -m app.seed
```

Sign in as `alice@example.com` with that password. Alice is on the free plan and has already shared Launch checklist with `bob@example.com`. She also owns Personal errands. Share Launch checklist with `carol@example.com` to see that the free plan allows another recipient on the same list. Sharing Personal errands requires the simulated upgrade. All three demo accounts use the supplied password. The seed runs in one transaction, preserves changes made to demo records on later runs, and stops if a demo address was registered before seeding.

## Run tests

Install the development dependencies with Python 3.12 and run pytest from the repository root.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests use temporary SQLite databases by default. To run the same suite with PostgreSQL row locking, set `PULSE_TEST_DATABASE_URL` to a **dedicated disposable PostgreSQL database**. The suite creates and drops application tables there. Use a SQLAlchemy URL beginning with `postgresql+psycopg://`.

## Phase 1 behavior

Owners manage tasks and sharing. Recipients can view the lists shared with them. Due dates are calendar dates. Paid users can store or clear UTC reminder times. Billing and reminder delivery are simulated and out of scope, respectively.

Runtime PostgreSQL credentials stay server-side. The local Compose database user bootstraps the schema. For a future read-only integration, provision separate credentials with database CONNECT and schema USAGE, grant SELECT only on the approved tables or views, and exclude password hashes. The application does not create that role in Phase 1. Schema changes after this initial foundation will need migrations.

## Optional PostHog analytics

Set `POSTHOG_PROJECT_API_KEY` in your local `.env` or application environment to enable analytics. Use the project's ingestion key. `POSTHOG_HOST` defaults to `https://eu.i.posthog.com`. Leaving the key blank keeps the no-op recorder active.

Pulse queues six events after successful database commits. Events use the actor's database ID as a string distinct ID, UTC timestamps, and an allowlist of numeric list, task, and recipient IDs. GeoIP enrichment and person profile processing are disabled for these events. Capture failures leave the committed operation successful. Graceful shutdown drains the SDK queue on a best-effort basis. Delivery can be lost on persistent ingestion failures or abrupt termination.
