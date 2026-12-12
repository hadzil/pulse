# Pulse setup

Run these commands from the repository root in PowerShell. Use Docker with Compose and Git. Host-side tests also need Python 3.12. The Docker PostgreSQL recipe below keeps the test runtime inside containers.

## Setup order

1. Start the default app and database, then seed a fictional account if needed.
2. Pick the optional services you want. Copy the sample configuration if you need persistent local settings. The default application works with no dotenv file.
3. If using the support agent or Discord, provision database MCP first and then the support trace writer. Provision the reviewer after the support schema, and the dashboard/operator after the reviewer schema.
4. Perform offline checks before configuring live credentials.

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    Copy-Item -LiteralPath .env.example -Destination .env
}
```

For a disposable local demo, the following PowerShell session settings supply distinct passwords for every optional database role. Keep the same shell open for subsequent commands. For longer-lived settings, put your own generated values in the ignored `.env` instead.

```powershell
$env:MCP_DB_PASSWORD = [guid]::NewGuid().ToString('N')
$env:SUPPORT_DB_PASSWORD = [guid]::NewGuid().ToString('N')
$env:REVIEWER_DB_PASSWORD = [guid]::NewGuid().ToString('N')
$env:REVIEWER_MCP_DB_PASSWORD = [guid]::NewGuid().ToString('N')
$env:HANDOFF_DASHBOARD_PASSWORD = [guid]::NewGuid().ToString('N')
$env:HANDOFF_OPERATOR_PASSWORD = [guid]::NewGuid().ToString('N')
$env:REVIEWER_AUTOMATIC = 'false'
docker compose up --build -d --wait
docker compose build mcp support-agent reviewer review-dashboard review-handoff-provision
docker compose run -T --rm mcp-provision
docker compose run -T --rm support-provision
docker compose run -T --rm reviewer-provision
docker compose run -T --rm review-handoff-provision
docker compose up -d review-dashboard
```

The app and dashboard use localhost ports 8000 and 8081. If either is occupied, use a separate Docker host or override that service's host port and image tag in a temporary Compose override. A distinct project name isolates the database volume and network. Explicit image tags and fixed host ports still need separate settings when running two full stacks side by side.

## Start the app

Run `docker compose up --build -d --wait` and open <http://127.0.0.1:8000>. Compose waits for PostgreSQL, then starts the app and checks `/health`. The app creates its initial tables on startup. PostgreSQL keeps its data in a named volume.

Compose defaults are for local development and bind the app to localhost. Copy `.env.example` to `.env` to override them. Use a generated session secret and database password for any shared environment. Set `SESSION_HTTPS_ONLY=true` when serving the app over HTTPS. Supply `DATABASE_URL` directly to the hosted app. The default local Compose app uses the internal PostgreSQL service and does not forward `DATABASE_URL` from `.env`. Compose does not publish the database port.

## Load synthetic data

After the app is healthy, seed the fictional accounts. The shown password is for a disposable local demo. Change it before sharing access.

```sh
docker compose exec -e DEMO_PASSWORD=local-fictional-demo-only app python -m app.seed
```

Sign in as `alice@example.com` with that password. Alice is on the free plan and has already shared Launch checklist with `bob@example.com`. She also owns Personal errands. Share Launch checklist with `carol@example.com` to see that the free plan allows another recipient on the same list. Sharing Personal errands requires the simulated upgrade. All three demo accounts use the supplied password. The seed runs in one transaction, preserves changes made to demo records on later runs, and stops if a demo address was registered before seeding.

## Run tests

Install the development dependencies with Python 3.12 and run pytest from the repository root.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests use temporary SQLite databases by default. To run the same suite with PostgreSQL row locking, set `PULSE_TEST_DATABASE_URL` to a **dedicated disposable PostgreSQL database**. The suite creates and drops application tables there. Use a SQLAlchemy URL beginning with `postgresql+psycopg://`.

### Offline verification

With the optional databases provisioned and the fictional accounts seeded, run the stdio MCP smoke command below. You can also build the external integration images and check their entry points before adding any credentials.

```powershell
docker compose --env-file .env.example build github-tools posthog-mcp discord-bot
docker compose --env-file .env.example run -T --rm --no-deps github-tools gh --version
docker compose --env-file .env.example run -T --rm --no-deps posthog-mcp python -m pulse_posthog --help
docker compose run -T --rm --no-deps support-agent python -m pulse_support --help
docker compose run -T --rm --no-deps reviewer python -m pulse_reviewer --help
docker compose run -T --rm --no-deps review-operator --help
```

These commands check packaging. The test suite below exercises the support CLI flow, Discord behavior, reviewer and correction workflow, permission boundaries, and external clients with fixtures and mocks. Paid OpenAI requests and live Discord, GitHub, and PostHog connections require separate credentials and authorization. Keep automatic review off during offline or targeted testing.

### Isolated PostgreSQL suite in Docker

This recipe tests committed `HEAD` from a temporary snapshot. It uses a unique Compose project and a fresh PostgreSQL volume and mounts only the committed snapshot into the test container. It requires package registry access to build the image and install test dependencies.

```powershell
$project = "pulse-test-$([guid]::NewGuid().ToString('N').Substring(0, 10))"
$auditDir = Join-Path ([System.IO.Path]::GetTempPath()) $project
$checkout = Join-Path $auditDir 'checkout'
$testImage = "${project}-app:local"
$oldDbPassword = $env:POSTGRES_PASSWORD
New-Item -ItemType Directory -Path $auditDir -ErrorAction Stop | Out-Null
try {
    git archive --format=zip -o (Join-Path $auditDir 'snapshot.zip') HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Cannot archive committed HEAD.' }
    Expand-Archive -LiteralPath (Join-Path $auditDir 'snapshot.zip') -DestinationPath $checkout
    Push-Location -LiteralPath $checkout
    try {
        $env:POSTGRES_PASSWORD = 'local-development-only'
        docker compose -p $project --env-file .env.example up -d --wait db
        if ($LASTEXITCODE -ne 0) { throw 'Test PostgreSQL did not start.' }
        docker build -t $testImage .
        if ($LASTEXITCODE -ne 0) { throw 'Test image build failed.' }
        $run = @(
            '--rm', '--network', "${project}_default",
            '-e', 'PULSE_TEST_DATABASE_URL=postgresql+psycopg://pulse:local-development-only@db/pulse',
            '-e', 'POSTHOG_PROJECT_API_KEY=', '-v', "${checkout}:/audit:ro",
            '-w', '/audit', $testImage, 'sh', '-ec',
            'python -m pip install -r requirements-dev.txt && python -m pip check && python -m pytest -q -p no:cacheprovider'
        )
        docker run @run
        if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL tests failed.' }
    } finally {
        docker compose -p $project --env-file .env.example --profile '*' down --volumes --remove-orphans
        docker image inspect $testImage 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { docker image rm $testImage }
        Pop-Location
    }
} finally {
    $env:POSTGRES_PASSWORD = $oldDbPassword
    $resolved = (Resolve-Path -LiteralPath $auditDir).Path
    $tempRoot = (Resolve-Path -LiteralPath ([System.IO.Path]::GetTempPath())).Path
    $entry = Get-Item -LiteralPath $resolved
    if ($resolved -ne (Join-Path $tempRoot $project) -or
        ($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint)) {
        throw 'Unexpected test checkout path.'
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
```

## Live integration setup

Start with the database-only tools. Add external credentials only for the live paths you intend to use. Keep them in the ignored `.env` or the appropriate hosting secret store.

| Integration | Configuration |
|---|---|
| Support and Discord | `OPENAI_API_KEY`, optional `OPENAI_MODEL`, and the separately provisioned support and MCP passwords |
| Discord gateway | `DISCORD_BOT_TOKEN` and optional `DISCORD_ALLOWED_GUILD_ID`. Grant the bot access only to trusted support channels. |
| GitHub | `PULSE_GITHUB_REPO` and a dedicated read-only `PULSE_GITHUB_TOKEN` |
| PostHog query | `POSTHOG_PROJECT_ID` and a project-scoped `POSTHOG_PERSONAL_API_KEY` with project and query read access |
| PostHog ingestion | Optional `POSTHOG_PROJECT_API_KEY`. Leave it blank for an offline demo. |
| Reviewer live tools | Separate `REVIEWER_OPENAI_API_KEY`, `REVIEWER_GITHUB_TOKEN`, and `REVIEWER_POSTHOG_PERSONAL_API_KEY` for the sources you use. `REVIEWER_OPENAI_MODEL` defaults to `gpt-4.1-mini`. |

## Phase 1 behavior

Owners manage tasks and sharing. Recipients can view the lists shared with them. Due dates are calendar dates. Paid users can store or clear UTC reminder times. Billing and reminder delivery are simulated and out of scope, respectively.

Runtime PostgreSQL credentials stay server-side. The local Compose database user bootstraps the schema. Schema changes after this initial foundation will need migrations.

## Optional PostgreSQL MCP server

The local server uses the official Python SDK with FastMCP over stdio. It exposes account, sharing, and task summary lookups by email. A missing account returns `exists: false`. Paid users have a null sharing limit and remaining capacity, indicating unlimited sharing. The sharing tool returns an exact count and at most 20 sorted IDs with a truncation flag. Results cite the view and user ID where available.

Set a separate generated `MCP_DB_PASSWORD` in the ignored root `.env` file. Then build and provision the optional service.

```powershell
docker compose build mcp
docker compose run -T --rm mcp-provision
```

The provisioner waits for the application schema to be ready and runs with the local schema owner's credentials. It can be rerun against an existing volume and does not change application records. Rerun it after changing the MCP password. The MCP server container receives only its own database configuration.

Use the following as the stdio launch command. From an MCP host, set the executable to `docker` and pass the rest as arguments. Run it from the repository root.

```powershell
docker compose run -T --rm mcp
```

To check all three tools using the official MCP client, seed the synthetic accounts if needed and run the check command.

```powershell
docker compose exec -T -e DEMO_PASSWORD=local-fictional-demo-only app python -m app.seed
docker compose run -T --rm mcp python -m pulse_mcp.check alice@example.com python -m pulse_mcp.server
```

The optional provisioner grants `pulse_mcp_reader` database CONNECT, USAGE on `pulse_support`, and SELECT on three views. The role has no memberships or elevated role attributes. The views omit password hashes, recipient emails, titles, due dates, and reminders. Application-table writes and direct reads are denied by PostgreSQL, independently of the connection's read-only default. The provisioner rejects conflicting application relation, schema, and sequence privileges. It does not change cluster-wide defaults such as catalog visibility or PostgreSQL's public temporary-table privilege.

Treat the stdio client as trusted support tooling. It can request any email, and direct possession of the database login allows reading all rows projected by the views, including account emails needed for lookup. The server has no public port or per-customer authorization layer.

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

## Optional GitHub tools

`pulse_github.tools.GitHubTools` is a Python integration for the support and reviewer agents. It exposes five methods. Release and issue listings include descriptions, PR listings include merged PRs, and PR detail includes changed files and a diff. File lookups resolve the supplied branch, tag, or commit to a commit SHA and cite the file at that commit.

Configure `PULSE_GITHUB_REPO` as `owner/repo` for one GitHub.com repository. Supply `PULSE_GITHUB_TOKEN` through the process environment or the ignored root `.env` when using Compose. Use a fine-grained token scoped to that repository with read access to Contents, Pull requests, and Issues. The wrapper supplies only the dedicated token to `gh`, uses a temporary CLI configuration and working directory, and fails closed if the token is missing. It does not use a normal `gh auth login`, generic GitHub credentials, application secrets, or MCP database credentials.

On the host, install `gh` on PATH and call the Python methods. The optional Compose image packages the CLI independently of the app and MCP images. Build it or check the installed CLI version without a token as follows.

```powershell
docker compose --env-file .env.example build github-tools
docker compose --env-file .env.example run -T --rm --no-deps -e PULSE_GITHUB_TOKEN= github-tools gh --version
```

Once live verification is authorized and configured, callers can use the container to exercise the wrapper.

```powershell
docker compose run -T --rm --no-deps github-tools python -c "from pulse_github.tools import GitHubTools; print(GitHubTools().list_releases())"
```

Each command has an 8-second timeout. Lists cap at 20 items, changed-file lists at 50, descriptions at 1,500 characters, diffs at 24 KiB, and file text at 16 KiB. Metadata over the 256 KiB collection cap returns a structured truncation error. A result marked `truncated` contains an incomplete list or text prefix. Text support is limited to UTF-8 repository files, and submodules are excluded. Results mark repository text as untrusted. Use it as evidence, and keep it out of agent instructions and executable commands.

## Optional hosted PostHog MCP client

The client uses the official Python MCP SDK with Streamable HTTP at `https://mcp.posthog.com/mcp`. PostHog documents this shared URL for US and EU Cloud and routes based on the credential. For Pulse, configure an EU Cloud personal API key scoped to the Pulse project and read-only access, including project read and query read. Set `POSTHOG_PERSONAL_API_KEY` and the numeric `POSTHOG_PROJECT_ID` in the ignored root `.env` or process environment. The application's ingestion key is separate. [PostHog MCP authentication and project scoping](https://posthog.com/docs/model-context-protocol/faq)

The connection requests PostHog's read-only tools mode, pins the project ID, and filters to `project-get` and `execute-sql`. It checks the active project with an internal `project-get` call and uses only the returned ID. The client exposes the discovered SQL schema and bounded HogQL count queries over approved Pulse events. It excludes project switching, raw caller-supplied SQL, and arbitrary tool calls. The project pin selects context. The personal key's project scope provides the upstream access boundary. [PostHog MCP tools reference](https://posthog.com/docs/model-context-protocol/tools)

Build the optional image without real credentials. After live verification is authorized and configured, run discovery or the November UTC event breakdown for the synthetic dataset.

```powershell
docker compose --env-file .env.example build posthog-mcp
docker compose run -T --rm --no-deps posthog-mcp
docker compose run -T --rm --no-deps posthog-mcp python -m pulse_posthog --november
```

In Python, use `async with connect_posthog() as client` after importing `connect_posthog` from `pulse_posthog.client`. Use `discover_tools()` and `get_tool_schema("execute-sql")` for metadata, `event_counts(start, end, daily=True)` with Python dates for a bounded breakdown, or `november_completion_counts()` for the incident. Date ranges use UTC with an exclusive end. The query and verified project ID are included in each result.

RPCs have a 15-second deadline. HTTP requests have a 12-second deadline and a 256 KiB response cap. The returned schema or result payload is capped at 24 KiB. A result with `truncated: true` can omit oversized data entirely. Treat remote descriptions and results as untrusted evidence. Offline tests mock hosted MCP. Live access requires a configured project and dedicated credentials.

## Optional support agent CLI

The CLI uses the OpenAI Responses API with native function calling and `store=False`. It reuses the PostgreSQL MCP server, GitHub CLI wrapper, and hosted PostHog event templates. It is intended for trusted local operators. A caller can ask about any Pulse account. Each CLI run investigates one question, and `--conversation-id` groups investigations without reloading earlier turns.

Set `SUPPORT_DB_PASSWORD` in the ignored root `.env` to a separate generated password. Provision the database MCP role if needed, then create the append-only trace role.

```powershell
docker compose build mcp support-agent
docker compose run -T --rm mcp-provision
docker compose run -T --rm support-provision
```

Once live OpenAI use is authorized, configure `OPENAI_API_KEY` and optionally `OPENAI_MODEL`. The default is `gpt-4.1-mini`. Choose a Responses model that supports function calling and structured outputs without private-reasoning replay. Set the existing read-only GitHub, PostgreSQL MCP, and PostHog credentials for the sources you want to use.

```powershell
docker compose run -T --rm support-agent python -m pulse_support "Why did task completion analytics drop on November 12, 2026?"
```

The default limits are 8 model rounds, 15 tool attempts, 120 seconds overall, an estimated 20,000 input tokens per request and 100,000 across the run, and 1,024 output tokens per round and 8,192 across the run. The corresponding `SUPPORT_*` environment settings are in `compose.yaml`. The agent counts serialized context conservatively and reconciles with provider-reported usage. The provider enforces the requested output cap. Citation IDs resolve to retrieved evidence, which is independently reviewable for whether it supports a claim.

Trace records live in the separate `pulse_support_trace` schema. The CLI's login may insert investigation, tool attempt, and final answer rows. It cannot read or modify existing traces or app records. The reviewer can later receive separate read access. Support credentials are separate from schema-owner credentials. The GitHub subprocess receives only GitHub configuration and OS execution variables. The PostgreSQL MCP subprocess receives only its lookup connection configuration and the SDK's standard process variables. Compose runs the GitHub worker in its own process group for cancellation. Windows host execution can stop the worker, while a running `gh` child retains its own CLI timeout.

## Optional Discord support bot

The bot is intended for trusted support channels and threads. Anyone who can mention the bot in a channel it can read can ask about any Pulse account. Replies and citations are visible to everyone who can read the channel. Restrict its channel and thread permissions accordingly. Set `DISCORD_ALLOWED_GUILD_ID` in the ignored `.env` to restrict the bot to one server. An empty value permits any server the bot joins. Keep privileged Message Content Intent disabled. The bot uses guild and guild-message intents for explicit mentions.

The bot uses the same support-agent settings and pre-provisioned roles as the CLI. Configure `DISCORD_BOT_TOKEN` in the ignored `.env`. The process permits one investigation per channel or thread and defaults to two concurrent investigations globally. Set `DISCORD_MAX_CONCURRENCY` to adjust the global limit. These limits apply to one bot process. The channel or thread ID determines the conversation UUID. Each mention starts a separate investigation without loading Discord history.

```powershell
docker compose --env-file .env.example build discord-bot
```

Once Discord and live OpenAI use are authorized, start the bot with `docker compose --profile discord up -d discord-bot` and mention it with a support question. The bot posts plain messages with mentions disabled. Long answers are split at line or word boundaries where possible. A single source URL longer than the message limit is sent across consecutive messages and must be reassembled to use it.

## Optional local reviewer

The reviewer reads completed support traces and stores independent reviews in `pulse_review`. Configure a dedicated `REVIEWER_DB_PASSWORD`. Set `REVIEWER_MCP_DB_PASSWORD` to provision the optional separate view-only reader for fresh account lookups. The reviewer can also use its own `REVIEWER_OPENAI_API_KEY`, `REVIEWER_GITHUB_TOKEN`, and `REVIEWER_POSTHOG_PERSONAL_API_KEY`. Use the existing configured repository and PostHog project with separately scoped read-only credentials. Provision after the support trace schema exists. Use the investigation ID printed by the support CLI.

```powershell
docker compose build reviewer
docker compose run -T --rm reviewer-provision
$investigationId = Read-Host 'Investigation UUID'
$reviewId = docker compose run -T --rm reviewer python -m pulse_reviewer enqueue $investigationId
if ($LASTEXITCODE -ne 0) { throw 'Review enqueue failed.' }
$reviewId
```

Enqueue prints a review ID and makes no model request. Once live verification is authorized, run only that job using the returned ID.

```powershell
docker compose run -T --rm reviewer python -m pulse_reviewer work --job $reviewId
```

If the attempt reports `retry_scheduled`, wait for the backoff and repeat the same command with the same review ID. The persistent worker can process pending manual jobs serially. Set `REVIEWER_AUTOMATIC=true` before starting that worker only if you intend to discover every completed investigation, including the backlog. A targeted `--job` always disables automatic processing. Run a single worker process for serial execution across the queue. Multiple processes can safely claim distinct jobs but each has its own concurrency of one.

An earlier manual review does not satisfy automatic deduplication. Once live use is authorized and you intend to process the backlog, the following starts automatic discovery:

```powershell
$env:REVIEWER_AUTOMATIC = 'true'
docker compose up -d reviewer
```

Stop the worker and set `REVIEWER_AUTOMATIC` back to `false` in the shell and, if set there, in `.env`.

```powershell
docker compose stop reviewer
$env:REVIEWER_AUTOMATIC = 'false'
```

Each claim leases the job for the configured deadline plus time for database operations. A lost lease permits another attempt, up to three. A stale claim cannot finalize a result. Retries can repeat provider or tool calls. Each job has at most one final verdict and one pending correction. The reviewer cannot update original records or approve, edit, or publish a correction.

## Local review dashboard and human decisions

After provisioning the support and reviewer schemas, set distinct `HANDOFF_DASHBOARD_PASSWORD` and `HANDOFF_OPERATOR_PASSWORD` values in the ignored `.env`. The default operator login is `pulse_review_operator`. An individual operator can use a separate login such as `pulse_review_operator_alex` by setting `HANDOFF_OPERATOR_USER` and provisioning with a distinct password. Use the same login when running the CLI.

```powershell
docker compose build review-dashboard review-handoff-provision
docker compose run --rm review-handoff-provision
docker compose up -d review-dashboard
```

Open `http://127.0.0.1:8081/` on the local machine. The dashboard renders stored history with a view-only PostgreSQL login. The loopback port assumes a trusted local machine and Docker network. Anyone who can reach the dashboard on that machine can read the exposed review history.

Use the correction UUID shown in the dashboard. Inspect the draft, then choose one decision command.

```powershell
$correctionId = Read-Host 'Correction UUID'
docker compose run --rm review-operator inspect $correctionId
```

```powershell
docker compose run --rm review-operator approve $correctionId
```

```powershell
docker compose run --rm review-operator reject $correctionId
```

The CLI shows the stored draft and citations before asking for the exact action and UUID. PostgreSQL attributes the decision to the authenticated login, sets its timestamp, and permits one append-only decision per draft. The reviewer, support agent, and dashboard have no permission to record decisions. Someone with direct access to an operator login can record a decision outside the CLI, so keep operator credentials private. Approval records are local and do not publish replies.

## Teardown

Stop and remove this project's containers and network while keeping its PostgreSQL history. Include all profiles so containers started explicitly through an optional profile are also removed.

```powershell
docker compose --profile '*' down --remove-orphans
```

For a **disposable** project only, specify the same project name and any override files you used for startup. Add `--volumes` to remove its database. This deletes that project's accounts, investigations, results, and decisions. Remove only project-specific image tags you built for the disposable run. Shared image aliases can belong to another checkout.

```powershell
$project = Read-Host 'Enter the disposable Compose project name'
if ($project -match '^pulse-(audit|test)-[a-z0-9-]+$') {
    docker compose -p $project --profile '*' down --volumes --remove-orphans
}
```
