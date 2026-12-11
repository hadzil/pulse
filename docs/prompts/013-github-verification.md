Perform live end-to-end verification of the existing GitHub CLI tool layer against the configured Pulse repository using the dedicated read-only token already stored in .env.

Use the actual GitHubTools implementation, preferably through the prepared Docker Compose service.

Verify all five tools:

1. list_releases — Retrieve the four existing releases and their simulated effective dates.
2. list_pull_requests — Retrieve the repository's merged pull requests.
3. get_pull_request — Identify and retrieve the task event naming regression PR, including its changed files and diff.
4. list_issues — Retrieve the closed task completion analytics incident.
5. get_repository_file — Retrieve app/analytics.py at v0.2.0 and v0.2.1. Confirm that the event name changed from task_done back to task_completed and that both responses contain valid commit-specific source URLs.

Additionally:

- Verify that removing the dedicated token from the tool's runtime environment causes it to fail closed, without using the developer's existing authentication.
- Verify that invalid arguments are rejected.
- Confirm that no credentials appear in tool results.
- Do not attempt any write operations against the real repository.
- Do not print, expose or copy the actual token.
- Do not modify application code unless a genuine integration defect is discovered. Report any such defect before fixing it.

Report the actual results of every check, including any failures or limitations. Distinguish successful read access from independent verification of the token's permission settings.

Update DEVLOG.md with actual verification results and save this prompt in docs/prompts/013-github-verification.md.

Do not commit or push.
