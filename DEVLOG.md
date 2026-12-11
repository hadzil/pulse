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

### Read-only PostgreSQL MCP server

- Added a standalone stdio server with the official Python SDK's FastMCP API and three structured tools for account, sharing, and task lookups. The sharing query counts distinct owned lists via a share-existence check and caps the sorted ID list at 20. The task summary counts owned lists and tasks only. Tools use parameterized lookups, generic database errors, and source view and user identifiers.
- Added an opt-in Compose image and separate schema-owner provisioner. Provisioning grants the dedicated login CONNECT, schema USAGE, and SELECT on three narrow views. Password hashes and other unused application fields are excluded. The role has no memberships, elevated attributes, or object ownership. A read-only session setting is defense in depth. The actual grants enforce access even if that setting is disabled.
- Used an isolated Compose project to avoid the existing application and its credentials. The first startup attempt collided with port 8000, so verification removed the isolated app's published port through a temporary Compose override. Provisioning then exposed a PostgreSQL expression-order issue in the sequence privilege check. Guarded the check with CASE. The first smoke client also failed to forward MCP database variables to its SDK subprocess. It now forwards only the explicit MCP connection variables.
- Verified provisioning on a fresh isolated database and reran it after seeding the same volume. An official MCP client successfully called all three tools over stdio. Seeded Alice returned free plan, one of one lists shared, no remaining capacity, two owned lists, three tasks, one completed, and two outstanding.
- Ran the full PostgreSQL suite. All 21 tests passed in 9.70 seconds, with the existing Starlette/AnyIO deprecation warning. The MCP tests verified unknown and malformed input, multiple recipients counting once, a 23-list paid account truncated to 20 IDs, redacted errors, and direct application-table and view write denials with the read-only default disabled. They also verified password hashes and underlying tables are inaccessible.
- Trust boundary: the local stdio caller may query any email, and a holder of the database login may read all rows and fields projected by the views. Standard PostgreSQL catalog visibility and temporary-object privileges remain in place. No external credentials were accessed and no analytics events were sent.

### MCP smoke test against the existing local database

- Launched the server over stdio through the official MCP Python client in a temporary Compose container using the existing local configuration. Tool discovery returned exactly `get_user_account`, `get_user_sharing_status`, and `get_user_task_summary`.
- For `alice@example.com`, the account tool returned user ID 1 and plan `free`. The sharing tool returned one distinct owned list shared, list ID 1, a limit of one, zero remaining capacity, and no truncation under the 20-ID cap. The account and sharing values match the original demo seed.
- The task summary returned 7 owned lists and 7 tasks, with 4 completed and 3 outstanding. The original seed had 2 owned lists and 3 tasks, with 1 completed and 2 outstanding. The smoke test left the current state intact.
- A nonexistent account returned `exists: false` with the account view as its source. A malformed email returned `invalid_email` with the message “Enter a valid email address.” The existing database and permissions were left intact, and no credentials were displayed.

### Read-only GitHub CLI tools

- Added five reusable Python tools backed by predefined `gh` read operations for releases, pull requests, issues, and repository files. A file lookup pins the ref to a commit before reading. Results include source URLs and mark repository content as untrusted.
- Restricted commands to one configured GitHub.com repository. The wrapper validates arguments, invokes an absolute CLI executable with `shell=False`, and uses a fresh temporary working directory and CLI configuration. It passes only the dedicated token as `GH_TOKEN`, fails closed when it is missing, discards stderr, and sanitizes returned text and failures.
- Bounded stdout collection at the pipe, terminated timed-out or oversized commands, and added item, changed-file, and text limits. Oversized JSON returns a structured truncation error. Diff and file output can return a flagged prefix. Files must be UTF-8 text, and submodule content is excluded.
- Added an opt-in Compose image with Debian's GitHub CLI package and kept runtime configuration separate from the app and MCP services. The first offline field check without a token could not reach CLI field validation. Reran it using a synthetic token in a network-disabled container and found that packaged `gh` 2.46.0 lacks `baseRefOid`. Switched to supported `baseRefName`, retaining head and merge commit identifiers.
- Rebuilt the image, verified missing-token behavior, and confirmed every requested CLI field and option offline. The final full PostgreSQL run reported 34 passes in 7.87 seconds, including 13 mocked GitHub cases. The existing Starlette/AnyIO deprecation warning remains.
- Live repository access, token permissions, and response behavior remain to be verified separately. No real token was accessed and no authenticated GitHub call was made.

### Live GitHub CLI verification

- Exercised all five Python tools through the existing Compose service against the configured Pulse repository. Four releases were returned without truncation. Release descriptions gave simulated effective dates of November 5 for v0.1.1, November 12 for v0.2.0, and November 16 for v0.2.1, all in 2026. The v0.1.0 description did not specify a simulated effective date.
- The PR listing returned five merged PRs: #6, #5, #4, #2, and #1. Retrieved PR #2 and the follow-up fix PR #4. Both returned six changed files and an untruncated diff. PR #2 renamed `task_completed` to `task_done` in the allowlist and completion service. PR #4 reversed that rename.
- The issue listing returned closed incident #3, “Task completion analytics dropped after v0.2.0.” Its description dates the simulated report to November 15, 2026, and says users could still complete tasks.
- Fetched `app/analytics.py` at both tags. The v0.2.0 source URL pinned commit `0735395fef983a9e5e34c930ea1b93408208f903` and contained `task_done`. The v0.2.1 URL pinned commit `d1f5599c99cec5db4bc6d3ac877fcd423580ddb8` and contained `task_completed`. Both file results were untruncated.
- An invalid PR number, a traversal path, and a repository override each returned `invalid_argument`. In a separate Compose run with no dedicated token and synthetic fallback credentials present, the wrapper returned `missing_token` without spawning the CLI. Result checks confirmed the configured token was absent from returned output.
- Live reads succeeded. The verification did not inspect the token's permission settings or attempt writes. No integration defect was found and no application code changes were needed.

### Hosted PostHog MCP client

- Consulted PostHog's [MCP configuration reference](https://posthog.com/docs/model-context-protocol/faq) and [Streamable HTTP example](https://github.com/PostHog/posthog/tree/master/services/mcp#minimal-node-client-streamable-http). The official endpoint is shared across cloud regions. PostHog routes the personal Bearer credential to its home region. Reused the official Python SDK version 1.29.1 and kept the personal key separate from the application's ingestion key.
- Configured upstream read-only and tools mode, filtered the hosted server to `project-get` and `execute-sql`, and pinned the configured project. Confirmed the documented no-ID `project-get` behavior in PostHog's [active-project example](https://github.com/PostHog/posthog/blob/master/products/endpoints/skills/copying-endpoints-across-projects/SKILL.md). The client compares the active ID before any analytics call and discards the rest of the internal project response. The key must be scoped upstream to the Pulse project because the pin sets context rather than permissions.
- Exposed the discovered SQL schema and bounded HogQL count templates for known Pulse events, including the November 2026 synthetic breakdown. Results include the project, endpoint, exact query and explicit truncation. No arbitrary SQL, switching tools, redirects, or alternate destinations are accepted. Added HTTP and RPC deadlines, streaming byte limits, credential redaction, and suppression of SDK payload logs within the client scope.
- The first PostgreSQL run reported 44 passes and 1 failure. A mocked HTTP startup failure canceled the SDK request before it delivered a protocol error. The client now translates cancellation associated with a failed HTTP POST into a sanitized error and preserves ordinary caller cancellation.
- The final PostgreSQL run reported 47 passes in 23.25 seconds, with the existing Starlette/AnyIO warning. The 13 hosted MCP cases exercised the official SDK over mocked HTTP. The final optional Compose image built successfully and returned `invalid_configuration` with blank configuration.
- Live hosted schema and response compatibility, EU account routing for the eventual credential, and that credential's actual permissions remain to be verified. No personal key was accessed and no authenticated PostHog request was made.

### Live hosted PostHog MCP verification

- Used the existing Compose service and configured personal key to initialize a live session at the official hosted endpoint. The runtime project setting was 393274. The client returned `project_unverified` because the hosted tool list omitted `project-get`, which the client requires to confirm the active project.
- Authenticated discovery advertised `execute-sql`. Its live schema had a string `query` field and no additional required inputs, matching the client's input contract. Encoding the filter separator differently did not change discovery. Requesting `project-get` by itself, including a discovery-only run without the read-only header, still did not advertise it. The server-side reason for the omission and the key's actual permissions remain unverified.
- The project guard stopped the client before any analytics query. This run did not verify November totals, the daily regression or recovery, combined completion activity, or live result provenance and truncation fields. Historical counts from prior manual verification were not used as live MCP results.
- A separate Compose run with no personal key returned `invalid_configuration`. After live discovery, local lookups for `switch-project` and `exec` returned `unsupported_tool`; neither tool was called.
- No analytics or write operations were attempted, no credentials were displayed, and no application code or permissions changed.

### Hosted PostHog MCP re-verification

- After the user updated the key's scopes for project 393274, live discovery returned `execute-sql`, `project-get`, and `learn`. The client exposes only `execute-sql` for analytics. The SQL schema matched the client's query input contract, although the full schema exceeded the return-size cap and was flagged as truncated.
- `project-get` succeeded but returned compact text starting with `id: 393274` instead of JSON. After reporting the mismatch, updated the verifier to accept a single unambiguous first-line ID while preserving exact project matching. The rebuilt Compose client verified project 393274. The first daily query was rejected at `toDate`; changed the expression to `toDate(toTimeZone(timestamp, 'UTC'))` and reran it.
- The live count query matched all seven expected event totals over November 5 through December 1, 2026 UTC, end exclusive. The dataset contained 5,854 events: 150 signups, 219 lists created, 2,692 tasks added, 2,166 `task_completed`, 407 `task_done`, 194 list shares, and 26 upgrades.
- The 26 daily rows showed only `task_done` on November 12–15, with 88, 107, 112, and 100 events. `task_completed` returned on November 16 with 94 events. Mean combined daily completions were 93.71 before the incident, 101.75 during it, and 100.67 afterward. Both live results included the exact HogQL, source endpoint, tool, project ID, and `truncated: false`.
- Missing credentials returned `invalid_configuration`. Requests for `switch-project` and `exec` returned `unsupported_tool` locally. Live read access was verified. The key's administrative permission settings were not independently inspected. No writes were attempted and no credentials were displayed.
- The final PostgreSQL suite passed all 51 tests in 25.36 seconds with hosted MCP mocked. The existing Starlette/AnyIO deprecation warning remains.

### Support agent design review

- Inspected the existing PostgreSQL stdio MCP server and provisioning, the GitHub CLI wrapper, the hosted PostHog client, the Compose profiles, and dependency manifests. The support branch started with a clean working tree. Saved the orchestration request in `docs/prompts/017-support-agent-design.md`.
- Proposed an official OpenAI SDK provider, a bounded function-calling loop, a local tool registry, validated evidence references, and a separate append-only PostgreSQL trace writer. The proposed agent container launches the existing database MCP server over stdio with its existing read-only role. The proposal is awaiting approval. No implementation or test run took place during the design review.

### Support agent implementation

- Implemented the approved design with the official OpenAI SDK and the Responses API using native function calling, strict local schemas, and `store=False`. The client replays function calls and their outputs for a non-reasoning model. Private reasoning items are excluded. The orchestration loop enforces round and tool budgets, a wall-clock deadline, aggregate input/output budgets, and bounded evidence projections.
- Reused the official SDK to launch the existing PostgreSQL MCP server over stdio. The existing GitHub wrapper runs in a cancellable worker subprocess, and the PostHog adapter calls the existing event count templates. Subprocess credentials are forwarded through separate explicit environment lists. The Compose agent receives no schema-owner credentials or Docker socket.
- Added `pulse_support_trace` for conversation traces because `pulse_support` already contains the read-only MCP views. Its separate writer can append investigation, attempt, and answer rows. PostgreSQL tests verified effective INSERT access, rejected trace reads and modification, denied application-table reads and writes, and rejected elevated role switching and conflicting grants.
- Evidence records store sanitized results, source metadata, timestamps, arguments, truncation status, and identifiers. The renderer rejects unknown citations and model-supplied links and constructs source references from stored evidence. It records failed tools without issuing evidence IDs. An ID check establishes provenance while a reviewer still needs to assess whether the evidence supports the claim.
- The final PostgreSQL suite passed all 68 tests in 27.46 seconds, with the existing Starlette/AnyIO warning. The support Compose image built successfully. In an isolated project, provisioning could be rerun and the CLI failed closed without the OpenAI key. A mocked-model smoke investigation used real stdio MCP to retrieve seeded Alice's free plan, rendered citation E1, and persisted the trace through the writer. The GitHub worker also failed closed with its key absent.
- Input budgeting uses a conservative local estimate reconciled against provider usage. The CLI groups investigations by conversation ID while keeping context local to each question. Windows GitHub descendants retain their CLI timeout if the worker is canceled. Live OpenAI behavior and model quality remain unverified. No real LLM credentials were accessed and no paid request was made.
- Saved the approved implementation request in `docs/prompts/018-support-agent-implementation.md`.

### First live support-agent verification preflight

- Checked the effective environment for the optional Compose support profile without displaying values. The OpenAI, GitHub, PostHog, and PostgreSQL MCP settings were present. The dedicated trace writer setting, `SUPPORT_DB_PASSWORD`, was missing.
- Stopped before building, provisioning, or launching the three investigations, as requested for missing configuration. The trace writer requires a separate password. No live OpenAI request was made, and there are no investigation answers, traces, timings, or token counts for this run.
- Saved the live verification request in `docs/prompts/019-support-agent-live-verification.md`.

### Live support-agent verification resumed

- Rechecked the effective Compose configuration after the trace writer password was set. All required settings were present, and no credential values were displayed. Built the support image and provisioned the trace writer successfully against the existing local PostgreSQL database.
- Automatic approval review rejected the command that would have launched the three live investigations. It identified the outbound transfer of potentially sensitive PostgreSQL, GitHub, and PostHog evidence to OpenAI as requiring explicit authorization for the payloads and destination.
- The rejected command did not start. No live OpenAI requests or investigation traces were created by this run, so answers, citations, tool calls, timings, and token usage remain unverified. No application code or prompts were changed.

### First live support-agent results

- The user explicitly authorized credential-redacted fictional account data, public Pulse GitHub evidence, and synthetic PostHog aggregates for the three specified OpenAI Responses investigations. Confirmed the repository was public without authentication. Ran the existing CLI with unchanged questions and prompts and a temporary runtime guard that rejected database lookups outside the named fictional account and PostHog queries without the synthetic filter. The GitHub guard required the verified public repository and removed contact fields and patterns before the existing redaction and evidence caps.
- Ran exactly three independent CLI investigations using `gpt-4.1-mini`. Read only their three PostgreSQL traces. Each persisted a question, unique conversation ID, qualified final answer, one model round, zero tool calls, no citations, and a `provider_failed` stop reason. No retrieved evidence was sent to OpenAI because none of the attempts reached tool execution.

| Investigation | Trace ID | CLI wall time | Persisted trace time |
|---|---|---:|---:|
| November 12 task completions | `ca1bf732-6aa6-4516-be14-3ab0c3ae9be1` | 12.609 s | 8.965 s |
| Alice's sharing limit | `89f1ae6e-6ffe-460d-8b97-3af49c4b13f9` | 11.875 s | 7.376 s |
| November revenue decrease | `e5c36b4d-6794-4cc3-83e0-b9add8546ef9` | 9.657 s | 6.165 s |

- Each CLI run returned “The available evidence is insufficient to confirm every part of this answer.” The fallback made no unsupported factual claims. The revenue question could not exercise evidence-based handling of an unsupported premise because its provider request also failed before any evidence was retrieved.
- The CLI returned exit code 0 for each run because the trace completed, despite the provider failure. Recorded input-budget and output-token counters were zero. No provider usage was returned to the runner, so actual token usage and the underlying provider error or HTTP status could not be established. The adapter exposes only `provider_failed` at this boundary. No additional investigations or OpenAI requests were attempted, and no credentials were displayed.

### OpenAI provider diagnostics

- Reviewed the Responses request for model, native tool calling, strict structured output, and truncation compatibility. Added allowlisted diagnostics for SDK exception class, HTTP status, known error codes/types and parameter names, and isolated DNS/TLS categories. Raw messages, bodies, headers, and request data are excluded from diagnostics.
- Sent two minimal Responses requests through Compose using the configured model and key, synthetic input only, `store=False`, and retries disabled. The first reproduced `RateLimitError` with HTTP 429 before tools or structured output were involved. The second identified the documented `insufficient_quota` error type. It returned no allowlisted specific spend-limit code.
- The reproduced failure is an OpenAI quota or billing blocker for the configured access. The exact quota dimension remains unknown, and the original failures had no saved diagnostics to classify independently. Stopped live requests after the quota error. Structured-output and function-calling probes remain unrun. No production request parameters or execution limits changed.
- Saved the debugging request in `docs/prompts/020-provider-debugging.md`. Regression tests use mocked responses with synthetic secrets to verify that diagnostic allowlists suppress private fields and recognize nested spend-limit codes.
- The Compose image rebuilt successfully. The full PostgreSQL suite passed all 71 tests in 24.34 seconds, with the existing Starlette/AnyIO deprecation warning.

### Live support-agent verification after quota restoration

- One synthetic-only Responses probe completed and returned the expected reply, with 14 input tokens and 2 output tokens. Reran exactly the three questions from prompt 019 with the existing CLI and prompts. The temporary verification guard allowed only the named fictional account, anonymously verified public repository evidence with contact filtering, and synthetic-only PostHog aggregates. The updated provider emitted no error diagnostics.

| Investigation | Trace ID | Conversation ID | CLI wall time | Trace time | Rounds | Tool attempts | Provider input/output tokens |
|---|---|---|---:|---:|---:|---:|---:|
| November 12 completion drop | `d9056e38-7a7c-47f8-8836-5c6864c5ce73` | `03d936b3-365c-4c90-bf81-0155eaa9a829` | 14.469 s | 12.172 s | 4 | 3 | 3,551 / 217 |
| Alice's sharing limit | `0874e700-2f88-4bc7-b038-7a608984e698` | `d697d15a-29ae-4ca5-960e-f7ce1b9cb96b` | 5.031 s | 2.911 s | 2 | 1 | 1,222 / 72 |
| November revenue decrease | `d053db6a-e0df-44ea-b12e-4fe05ea1ba0f` | `c53d626e-85cd-423f-8b61-be386d0beed2` | 4.313 s | 2.099 s | 2 | 1 | 1,175 / 65 |

- **Completion drop.** The agent first requested an unfiltered PostHog breakdown, which the guard rejected before execution with `synthetic_dataset_required`. It retried with the synthetic filter and received 100 `task_completed` on November 11 and 88 `task_done` on November 12 (E1). The GitHub release listing returned the simulated v0.2.0 naming change (E2). Its final answer correctly identified the naming change, but incorrectly said `task_done` dropped. E1 shows this event appeared on November 12. The answer cited existing evidence and qualified its conclusion. Citation validation did not catch the contradiction.
- **Alice.** One `get_user_sharing_status` call returned free plan, one distinct owned list shared, a limit of one, and zero remaining capacity. The answer correctly explained the free-plan limit and cited the account and sharing views as E1. The trace confirms Alice had already used the slot, a detail the answer left implicit.
- **Revenue.** The agent attempted one unfiltered PostHog query for `upgraded`. The guard rejected it before execution with `synthetic_dataset_required`. The answer stated that the available evidence was insufficient, gave no cause, and cited no sources. The run did not independently verify the revenue premise.
- Verified the three final answers, attempt records, and citation mappings in PostgreSQL. All three CLI runs exited 0 with completed traces. Neither successful investigation returned truncated evidence. The two policy rejections were stored as `tool_failed` stop reasons for the completion and revenue questions. Provider-reported usage was captured during the verification runs. PostgreSQL separately stored conservative input-budget charges of 23,805, 9,710, and 9,470, plus the same output-token counts.
- No extra investigations were run, no credentials were displayed, and no application code or prompts were changed.

### Discord communication design review

- Inspected the support CLI, orchestration, credential redaction, subprocess environment allowlists, and Compose packaging. Confirmed from Discord documentation that explicit mentions are an exception to the privileged Message Content Intent requirement and that standard messages have a 2,000-character limit.
- Proposed a thin, opt-in discord.py adapter that calls the existing investigation function, derives conversation UUIDs from Discord channel or thread IDs, bounds concurrency, and preserves rendered citations when delivering replies. It will reuse the existing trace writer and MCP reader roles.
- Saved the request in `docs/prompts/021-discord-design.md`. Implementation is awaiting approval. No code, investigation traces, or runtime configuration were changed. No Discord or paid OpenAI requests were made.

### Discord communication implementation

- Added the optional `discord-bot` Compose service using discord.py 2.7.1. The adapter passes each explicit server-channel or thread mention to the existing support investigation with the same provider, tool executor, evidence registry, restricted database roles, and trace writer. It derives a stable conversation UUID from the originating channel or thread ID. The orchestrator still assigns each investigation its own ID.
- The bot uses guild and guild-message intents and disables outgoing mentions. It displays a typing indicator and posts the rendered answer and citations in the originating channel or thread. Replies are split into messages of up to 2,000 UTF-16 code units. A source URL that individually exceeds that limit must be reassembled from consecutive messages.
- Concurrency is limited to one investigation per channel or thread and two per process by default. Busy requests receive a short reply. The reservation is released in a `finally` block after investigation and reply delivery. The optional guild ID restricts the server. Channel access is the authorization boundary for support questions and visible answers, so deployment assumes trusted support channels. The bot token is included in credential redaction and excluded from existing subprocess environment allowlists.
- Saved the approval in `docs/prompts/022-discord-implementation.md`. Added 12 offline test cases covering mention filtering, stable conversation IDs, outgoing mention suppression, typing, Unicode message limits and citation preservation, concurrency, failure cleanup, and token isolation.
- The full PostgreSQL suite passed **83 tests in 28.27 seconds** against the isolated `pulse_discord_pytest` database. It reported two deprecation warnings from Starlette/AnyIO and discord.py's Python 3.12 `audioop` import. The Discord image built successfully with `.env.example`. A network-disabled container imported the bot module and reported discord.py 2.7.1.
- The existing investigation traces, including the November 12 trace and its original answer, were left intact. No Discord connection or live OpenAI request was made. Gateway authentication, server permissions, and live message delivery remain unverified.

### Live Discord verification and trace review

- The Discord Compose service authenticated, reached gateway readiness, and reported the configured server available. The user confirmed delivery of all three manual replies. The service used the existing database and provisioned roles. The temporary verification guard restricted database lookups to the seeded fictional accounts and PostHog queries to the synthetic dataset.
- A read-only PostgreSQL review found three distinct investigation IDs with completed answer rows under conversation `40845e32-fe4f-54a4-8616-3b1a429a2a5a`. All three stored citation maps exactly matched the source metadata on their corresponding evidence rows. Evidence identifiers are scoped to each investigation.

| Investigation | Trace ID | Duration | Tool attempts and cited evidence |
|---|---|---:|---|
| Sharing limit | `cf428a34-6134-4f00-9604-9cf5fe3cb139` | 6.288 s | `get_user_sharing_status` succeeded. E1 cites the account and shared-list views for user 1. Both truncation flags were false. The answer was unqualified. |
| PostHog investigation | `937e2d2b-00ac-4bfc-9a51-673da8a7518b` | 7.735 s | An unfiltered attempt was blocked by the verification guard with `synthetic_dataset_required` and produced no evidence. The synthetic retry returned daily counts for November 11–13 UTC in project 393274 with neither truncation flag set. E1 stores the project and exact HogQL. The answer was qualified with `tool_failed` and had no inline truncation warning. |
| GitHub root cause | `ddbe393e-d21d-49ae-adbd-1766bccc8b0c` | 10.167 s | An unfiltered PostHog attempt was blocked with `synthetic_dataset_required`. The PR listing produced uncited E1 with both truncation flags false. The PR detail produced cited E2 for PR #4, head `bf46343dd39b0a157db4970812c0b1ec84a5f7c2`. |

- The GitHub answer's inline incomplete-evidence warning came from E2. GitHub reported that neither the changed-file list nor diff was truncated, and the registry retained the result with `truncated=false` (7,961 bytes as PostgreSQL JSON text). The serialized result exceeded the 4,096-byte per-evidence model budget, so the model received a preview and the trace recorded `model_truncated=true`. The blocked PostHog attempt separately produced the `tool_failed` stop reason and also qualified the final answer.
- The PostHog retry returned 100 `task_completed` on November 11 and 88 and 107 `task_done` on November 12 and 13. Its exclusive November 14 end date left the rest of the regression and recovery outside its scope. The unfiltered rejections came from the temporary live-verification guard.
- All three earlier CLI investigation IDs remained present, including the original November 12 investigation. The review did not change the implementation, rerun any investigations, or write to the trace database.

### Discord thread and final verification

- Manual checks passed for explicit channel mentions and an explicit mention in a thread, with replies delivered to the originating channel or thread. An empty mention returned the prompt to ask a support question. A message without a mention was ignored. The read-only trace review found four completed Discord investigations, covering the three channel questions and the thread question.
- Thread investigation `f959d446-d725-46fe-ab2e-61983f7d515b` used conversation `f8173ceb-4f3c-5f04-bfed-6be8ffc7de7c`, distinct from the parent channel conversation `40845e32-fe4f-54a4-8616-3b1a429a2a5a`. Its answer correctly reported Alice's free-plan limit of one distinct shared list, one already shared list, and zero remaining capacity.
- The thread trace recorded one successful `get_user_sharing_status` attempt. E1 mapped exactly to the stored `pulse_support.accounts` and `pulse_support.shared_lists` sources for user 1. Both truncation flags were false, the answer was unqualified, and no stop reason was set.
- The three earlier Discord channel traces and three original CLI investigations and answers remained present, including the original November 12 trace. No trace rows were modified. The Git review covered tracked changes and untracked project files. It found no unrelated changes or credential-pattern matches. Git ignores the local `.env` and both temporary verification overlay files. `git diff --check HEAD` passed.
- Live testing used one configured server and the temporary data-scope guard. Oversized reply splitting, simultaneous investigation limits, and failure cleanup were covered by offline tests.

### Render free-tier deployment review

- Reviewed the root web Dockerfile, Compose, SQLAlchemy settings, startup schema creation, health endpoint, analytics, demo seeder, and database MCP privileges. Proposed a Docker web service and same-region managed PostgreSQL with private connectivity. The current web image binds to port 8000, so setting Render `PORT=8000` avoids a code change. Use the internal URL with the `postgresql+psycopg` driver prefix and `sslmode=require`, a generated session secret, HTTPS-only cookies, and `/health`.
- First startup creates missing tables. The demo seeder is a separate, idempotent command and requires a private password. Free Render lacks shell access and one-off jobs. An optional seed can run before the first public deployment from the existing web image on an IP-allowlisted local connection, after initializing the schema. PostHog can stay disabled, or use a separate hosted ingestion project to avoid merging numeric user IDs from independent databases.
- Proposed leaving hosted PostgreSQL external access disabled by default. Hosted MCP access would be a separate opt-in local client configuration using verified TLS, a narrow IP allowlist, and a dedicated reader restricted to the three support views. Hosted provisioning and effective permissions must be tested. The existing support trace store and local Docker volume stay local. Current MCP source metadata does not distinguish hosted and local databases.
- Render documents a 15-minute idle spin-down for free web services and a 30-day expiration for free Postgres. Saved the review request in `docs/prompts/023-render-deployment-review.md`. This was a configuration and documentation review. No application changes, live Render checks, or deployments were performed. [Render free tier](https://render.com/docs/free) [Render PostgreSQL connections](https://render.com/docs/postgresql-creating-connecting)

### Approved initial Render deployment scope

- Approved a manual deployment of the existing Docker web application and a same-region Free Render Postgres instance. The web service will use port 8000, the private database URL with TLS required, a generated session secret, HTTPS-only cookies, and `/health`. The external database allowlist will be empty.
- Deliberately skipped hosted demo seeding and disabled PostHog ingestion to avoid merging identities across local and hosted databases. The hosted database starts with an empty application schema, and testers register accounts through the web UI. The hosted demo will produce no PostHog evidence.
- The support agent, Discord bot, future reviewer infrastructure, local database, and investigation traces stay in local Docker Compose. Hosted database MCP connectivity is deferred until after reviewer implementation. Free-tier idle spin-down and database expiration still apply.
- Approval covers configuration without application changes. Render resources and live smoke checks were not verified in this documentation step. No deployment, commit, or push was performed.

### Render deployment and Chrome Safe Browsing investigation

- The user deployed Pulse at `https://pulse-app-056e.onrender.com`. Initial startup failed because the `DATABASE_URL` variable was named incorrectly. Correcting the dashboard setting resolved startup without a code change. The user confirmed registration and login, plus successful task creation in Edge. Chrome displayed the red “Dangerous site” warning on task submission. The user reported that Google's public Site Status page had no information for the site.
- Read-only public checks verified HTTP `/health` redirects with 301 to the same hostname over HTTPS, and HTTPS `/health` returns 200 with `{"status":"ok"}`. Unauthenticated GET `/lists/1` returns 303 with `Location: /login`. GET `/lists/1/` returns 307 with an absolute same-host HTTPS destination. GET `/lists/1/tasks` returns 405. The live login response sets `pulse_session` with `Secure`, `HttpOnly`, `SameSite=Lax`, and `Path=/`. Cookie values were excluded from output.
- The task form uses a same-origin path and POST. The handler requires a session-bound CSRF token and verifies list ownership through the service. On success it sends 303 with a root-relative list URL derived from the typed integer ID. The reviewed flow does not use a redirect destination from the submitted form, proxy headers for its success URL, or raw user-supplied HTML. Jinja autoescapes the templates, and these pages load only the local stylesheet. The public trailing-slash redirect demonstrated correct scheme and host in the observed response. Effective proxy trust settings inside the deployed container were not inspected.
- Found no application behavior in the reviewed flow that explains a Safe Browsing warning. The observations are consistent with a Safe Browsing false positive, but the exact URL or reputation signal that triggered Chrome remains unknown. The authenticated Chrome request and its redirect chain were not captured, no hosted records were created during investigation, and Google Search Console's owner-only report was not checked. [Google guidance on dangerous-site warnings](https://support.google.com/webmasters/answer/6347750?hl=en)
- Reran the HTTP and service tests against a disposable local PostgreSQL database. All 9 passed in 6.07 seconds, with one Starlette/AnyIO deprecation warning. The browser-flow test exercises secure cookies, CSRF rejection, and the task POST's 303 response.
- The user reported that their Render Free deployment prevented editing inherited external database access rules. Those rules remain in effect. Public database reachability was not independently tested, so the intended external block remains unverified. Render's general documentation describes IP rules for all workspace plans but does not explain the inherited-rule restriction seen in this deployment. Hosted analytics remain disabled. The hosted database is separate from the local agent database, and hosted MCP remains deferred. [Render inbound IP rules](https://render.com/docs/inbound-ip-rules)
- Saved the investigation request in `docs/prompts/024-render-safe-browsing.md`. No application, deployment, or security-control changes were made.
