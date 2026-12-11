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

## Synthetic November 2026 analytics

The standalone generator simulates November 5–30 in UTC using a fixed seed and fictional identifiers. It emits `task_done` on November 12–15 and `task_completed` on the other dates. Filter on `synthetic = true` and `synthetic_dataset = pulse-synthetic-2026-11-v1` to isolate the dataset in PostHog. The generator runs independently of the app and PostgreSQL.

From the repository root in PowerShell, build the image and preview the counts. Dry-run is the default, and it does not read the PostHog key or initialize the SDK client.

```powershell
docker compose --env-file .env.example build app
docker compose --env-file .env.example run -T --rm --no-deps -v "${PWD}/scripts:/app/scripts:ro" app python -m scripts.synthetic_analytics --dry-run
```

For an eventual upload, configure the destination project's ingestion key and optional host in the ignored root `.env`. Run the following only when ready to ingest.

```powershell
New-Item -ItemType Directory -Force .synthetic-uploads | Out-Null
docker compose --env-file .env run -T --rm --no-deps -v "${PWD}/scripts:/app/scripts:ro" -v "${PWD}/.synthetic-uploads:/state" app python -m scripts.synthetic_analytics --upload --state-dir /state
```

The uploader exclusively claims a local receipt before capture. Keep that directory across runs. Its receipt blocks concurrent and later attempts with the same dataset and project key, even following an interruption. Rotating the key, changing the receipt directory, or deleting a receipt bypasses this local protection. Before deliberately clearing an incomplete receipt, confirm the prior process has stopped and inspect the destination for partial ingestion.

Stable event UUIDs provide a second layer of protection for identical retries. PostHog deduplication is eventual and requires the same UUID, event name, distinct ID, and UTC date. Replays can temporarily affect counts and can trigger downstream consumers again. The UUIDs are tied to the fixed versioned dataset. Preserve the generator version for recovery. See the [PostHog event deduplication documentation](https://posthog.com/docs/data/events#event-deduplication).

The SDK uses historical migration mode and drains pending events at shutdown. A drained receipt reports that no SDK failure was observed. Confirm final counts in PostHog before treating the import as complete.
