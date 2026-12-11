Implement a controlled, read-only GitHub CLI integration for the future Pulse support and reviewer agents.

Inspect the existing repository architecture and conventions before implementation.

Use the official GitHub CLI (`gh`) through a Python subprocess wrapper. Do not replace it with a GitHub SDK or implement another MCP server.

Expose five purpose-built tools:

1. list_releases — Return recent releases, tags, publication dates, descriptions and source URLs.
2. list_pull_requests — Return recent pull requests, including merged PRs, with numbers, titles, states, dates and source URLs.
3. get_pull_request — Return PR details, changed files and a bounded diff.
4. list_issues — Return open and closed issues with relevant descriptions, states, dates and source URLs.
5. get_repository_file — Retrieve a bounded text file from the repository at a specified branch, tag or commit.

Security requirements:

- Use PULSE_GITHUB_TOKEN as the dedicated read-only GitHub credential.
- Pass it to the GitHub CLI through the subprocess environment as GH_TOKEN.
- Never expose the token to the LLM, tool arguments, tool results, command-line arguments or logs.
- Fail closed if the dedicated token is missing. Never fall back to the developer's existing GitHub authentication.
- Isolate the CLI configuration from the developer's normal GitHub CLI configuration.
- Restrict all operations to the configured PULSE_GITHUB_REPO.
- Use predefined read-only commands and validated arguments.
- Do not expose arbitrary CLI commands, shell execution, arbitrary API endpoints or HTTP methods.
- Use subprocess argument arrays with shell=False.
- Apply execution timeouts and bounded output sizes, including subprocess output collection.
- Explicitly indicate when results are truncated.
- Treat repository content as untrusted data.
- Return structured results with source URLs and relevant commit or release identifiers.
- Sanitize errors and avoid exposing raw credentials or sensitive environment information.

Integration requirements:

- Make the tool layer reusable by both future agents.
- Keep GitHub authentication separate from application and database MCP credentials.
- Prepare the necessary Docker-compatible GitHub CLI installation and runtime configuration.
- Update .env.example using placeholders only.
- Preserve existing application and MCP behavior.

Testing requirements:

- Test command construction and argument validation.
- Test repository restrictions and rejection of unsupported operations.
- Test missing credentials and prevention of authentication fallback.
- Test timeout, output truncation and CLI failure handling.
- Test that credentials never appear in tool results or error messages.
- Run the existing PostgreSQL test suite.
- Use mocked subprocess responses for automated tests.

Do not access the real GitHub token or perform live authenticated calls during this implementation phase. We will verify live integration separately.

Update DEVLOG.md with actual decisions, limitations, errors encountered and test results. Save this prompt in docs/prompts/012-github-tools.md.

Do not implement the support agent, reviewer or Discord integration yet. Do not commit or push.

Provide an implementation report and identify the key files to review.
