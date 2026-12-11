Implement a small analytics event naming refactor for our simulated Pulse product history.

Context:
This change represents the fictional v0.2.0 release, effective November 12, 2026. It intentionally introduces a backward-incompatible analytics event rename for the support agent investigation scenario.

Requirements:

- Rename the emitted task_completed event to task_done in the task completion service.
- Update the analytics event allowlist accordingly so task_done is actually transmitted to PostHog.
- Preserve all event properties and timestamps.
- Do not change task completion business logic, database behavior, authorization or UI behavior.
- Preserve all other analytics event names.
- Inspect existing tests. Do not silently weaken tests or conceal the event contract change. Report which tests are affected and explain any necessary changes.
- Verify that task completion still works and that the renamed event is emitted.
- Run the full PostgreSQL test suite without sending real analytics events.
- Document the intentional simulated regression and actual implementation results in DEVLOG.md.
- Save this prompt in docs/prompts/007-task-event-refactor.md.
- Do not implement the fix yet.
- Do not generate synthetic historical events yet.
- Do not access or print credentials.
- Do not commit or push.

Provide a concise implementation report, including changed files, design decisions and test results.
