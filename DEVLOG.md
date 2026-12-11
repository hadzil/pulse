# Pulse Phase 1 development log

## 2026-12-10

- Inspected the repository. It contained only Git metadata, and main had no commits. Proposed the architecture and file structure, then waited for approval before creating project files.
- Implemented the server-rendered app, SQLAlchemy models, service-layer rules, and Compose setup after approval. Applied the follow-up requirements for UTC, post-commit analytics, idempotent demo data, and database readiness.
- Chose read-only access for recipients. Sharing and simulated upgrades lock the owner row in PostgreSQL so concurrent requests cannot let a free owner share a second distinct list. The local Compose setup keeps the database port internal. The README documents future read-only database access.
- The sandbox blocked the initial pip download and Docker API probe. Retried with approved access, installed development dependencies, and started the Compose services.
- The first local pytest run reported 1 failure, 6 passes, and 1 skip. The browser posted an empty optional due date and got HTTP 422. Changed the form handlers to accept blank due dates and reminder times before parsing nonblank input.
- The first attempt to launch the PostgreSQL suite failed at Python startup because PowerShell command quoting truncated the script. Passed the script over standard input on retry. The suite then reported 1 failure and 7 passes because the HTTPS cookie test inherited Compose's local HTTP setting. Made the test explicitly enable HTTPS-only cookies.
- The local SQLite suite then reported 7 passes and 1 PostgreSQL-only skip. The PostgreSQL suite reported 8 passes, including concurrent sharing and repeatable seeding. Both reported one Starlette test client deprecation warning about AnyIO's BlockingPortal.
- Verified Compose startup with `docker compose up --build -d --wait --wait-timeout 120`. PostgreSQL and the application became healthy. Host requests returned `{"status":"ok"}` for `/health` and HTTP 200 for `/login`. Corrected a template encoding issue found in the final file review and rebuilt the app. Both services reached healthy again.
- Phase 1 uses SQLAlchemy table creation for initial startup and an opt-in demo seed command. PostHog, payment processing, notification delivery, and database role provisioning remain outside this phase.

### Sharing feedback

- Manual testing confirmed that the free-plan limit blocks sharing a second distinct list and that the simulated upgrade permits it. The user reported that a successful share had no visible confirmation.
- Added a one-time confirmation after the share redirect and a persistent recipient list on the owner's list page. Added a browser regression test for confirmation, refresh behavior, the free-plan limit, and recipient visibility.
- Rebuilt the Compose app and verified that both services reached healthy. The local pytest suite reported 8 passes and 1 PostgreSQL-only skip. The first PostgreSQL rerun stopped at fixture setup because the disposable test database was missing.
- Created the disposable test database and reran the PostgreSQL suite. All 9 tests passed. Both passing runs reported the existing Starlette test client deprecation warning.

### First-commit verification

- Ran the full suite against the dedicated PostgreSQL test database, including the sharing feedback regression and concurrent sharing test. All 9 tests passed in 12.75 seconds. The existing Starlette and AnyIO deprecation warning remains.
- Rebuilt and recreated both services with `docker compose up --build --force-recreate -d --wait --wait-timeout 120`, retaining the data volume. PostgreSQL became healthy before FastAPI started. Both reported healthy, and host requests returned `{"status":"ok"}` for `/health` and HTTP 200 for `/login`.
- Reviewed the Git candidates for credential literals, common provider key patterns, private keys, embedded connection credentials, and unexpected files. Found only documented loopback development defaults and synthetic test values. The README calls for generated secrets in shared environments and Secure cookies over HTTPS. The app binds to loopback and PostgreSQL has no published host port.
- Verified Git ignores local dotenv files, the virtual environment, test caches, and Python bytecode while allowing `.env.example`. Docker excludes Git metadata, root dotenv files, and development caches from its build context. The Dockerfile copies only the runtime requirements and application tree. Docker's dotenv rule covers root files, so keep local dotenv files at the documented repository-root location.
- All 31 visible candidates belong in the first Phase 1 commit. The repository has an empty index and no commits. Preserved the verification request in `docs/prompts/005-foundation-verification.md`.
- Phase 1 remains a local assessment app. Known local credentials and HTTP cookie settings require replacement for shared use. Schema migrations, a separately provisioned read-only database role, remote analytics, payment processing, and notification delivery remain outside this phase.

### PostHog integration

- Preserved the analytics recorder interface and all six post-commit event triggers. Pinned the official PostHog Python SDK at 8.15.5 and added optional environment configuration with the EU ingestion endpoint as the default. A blank key selects the existing no-op recorder.
- Limited Pulse event properties to per-event allowlists of integer IDs. The actor's persistent database ID becomes a string distinct ID, and the adapter normalizes timestamps to UTC. The adapter disables GeoIP enrichment and person profile processing.
- The FastAPI lifespan owns the configured SDK client and calls its queue-draining shutdown method in a worker thread. Analytics exceptions after commits leave the request successful. Initialization falls back to the no-op recorder on SDK errors, and analytics warnings omit exception details and event payloads.
- Rebuilt and started Compose twice with `.env.example` and an explicitly blank PostHog key, including a final rebuild after formatting the adapter. Both services were healthy and the host `/health` endpoint returned `{"status":"ok"}`.
- Ran the full suite against the disposable Compose PostgreSQL database. All 13 tests passed in 4.69 seconds, with the existing Starlette and AnyIO deprecation warning. The four added tests used mocked SDK clients or factories and covered payload filtering, UTC timestamps, default and custom host configuration, no-op behavior, initialization fallback, successful committed writes during capture failures, and graceful shutdown.
- Automated verification used mocked clients or disabled analytics and sent no events to PostHog. Event delivery is best-effort through the SDK's in-memory queue, so abrupt termination or persistent delivery failures can lose events.

## 2026-12-11

- The user manually configured the PostHog project token in the Git-ignored `.env` file, restarted Docker Compose, performed actions in Pulse, and verified that the resulting events appeared in PostHog Cloud.

### Simulated v0.2.0 analytics regression

- Implemented the fictional release effective November 12, 2026. A task's first completion now emits `task_done` after the database commit, and the PostHog allowlist accepts that name with the original `list_id`, `task_id`, and UTC timestamp handling. Other event names and task completion behavior are unchanged.
- This intentionally breaks the analytics contract. Consumers filtering only for `task_completed` would miss new completions after the fictional release. No compatibility alias, dual emission, or historical events were added.
- Updated the service test to require `task_done` in the exact post-commit event sequence and still verify the committed completion state and duplicate suppression. Updated the mocked PostHog payload test to require the renamed event with the same IDs and UTC timestamp, and explicitly reject the retired event name.
- Ran the full suite against the disposable Compose PostgreSQL database using the example configuration. All 13 tests passed in 5.74 seconds, including the existing browser task completion test. The existing Starlette/AnyIO deprecation warning remains. No real credentials were accessed and no events were sent to PostHog during this run.
- During manual regression verification, the user could select `task_done` in PostHog, but initially saw no matching events. The user verified the event allowlist inside the running Docker container. After waiting and reloading PostHog, the event appeared. The cause of the delay remained undetermined. Verification required no code changes.

### Simulated v0.2.1 analytics compatibility fix

- Fictional release effective November 16, 2026. The root cause was the v0.2.0 rename in both the task completion service and the PostHog allowlist. Task completion still worked, but consumers filtering for `task_completed` missed new events.
- Restored `task_completed` as the sole completion event in both locations. It still fires after the successful commit with the same list ID, task ID, and UTC timestamp. The service and adapter tests again require the original event, and the mocked adapter test verifies it rejects `task_done`.
- Existing consumers receive new completions under the original name. Events from the simulated incident remain under `task_done`, so a query filtering only for `task_completed` still misses that interval. No dual emission, rewrite, or backfill was performed.
- Ran the full suite against the disposable Compose PostgreSQL database using the example configuration. All 13 tests passed in 4.92 seconds, with one existing Starlette/AnyIO deprecation warning. The run accessed no real credentials and sent no events to PostHog.

### Standalone synthetic analytics generator

- Added a standalone Python CLI with a fixed seed and UTC event timestamps. It simulates signups, list ownership and sharing, task creation and completion, and one-way upgrades without calling Pulse services or touching application tables. Synthetic user, list, and task IDs are namespaced, and all events carry the synthetic dataset label.
- The default dry run prints counts by UTC date and event type before any credential lookup or SDK initialization. An explicit `--upload` uses the existing PostHog SDK in historical migration mode and drains pending events at shutdown. A persistent local receipt blocks repeated and interrupted attempts for the same dataset and key. Stable UUIDs let PostHog eventually deduplicate identical retries. Key rotation or loss of the receipt bypasses the local block, and draining does not prove hosted ingestion.
- Ran the dry run in Python and through Docker Compose. Both produced 5,854 events for 150 users between November 5 and 30, 2026, with 42–60 daily active users and 82–120 daily completions. There were 407 `task_done` events, all on November 12–15, and 2,166 `task_completed` events outside that interval.
- All 18 PostgreSQL suite tests passed in 6.78 seconds. The five added tests cover seed reproducibility, the release timeline, lifecycles and plan rules, offline dry run, and the mocked uploader's receipt, UUID, and shutdown behavior. The existing Starlette/AnyIO deprecation warning remains.
- Documented dry-run and eventual upload commands in the README and saved the request in `docs/prompts/009-synthetic-analytics.md`. The implementation checks used no real credentials and uploaded no events.

### Synthetic analytics upload and manual verification

- The user uploaded 5,854 historical events with the synthetic analytics generator. The SDK reported that it drained all events without observing delivery errors. The historical events appeared in PostHog Activity.
- PostHog Trends showed the expected November 12–15 regression and November 16 recovery. Its displayed counts were lower than expected. The reason for the discrepancy was undetermined.
- The user independently verified ingestion with a HogQL query filtered by `synthetic_dataset` and grouped by event name. All seven event counts matched the dry run exactly, totaling 5,854 events.
- The upload and verification required no retry or code modification. Live duplicate ingestion remains untested.
