Implement the analytics compatibility fix for fictional Pulse release v0.2.1, effective November 16, 2026.

Context:
The previous release renamed task_completed to task_done, breaking existing analytics consumers despite task completion functionality remaining intact.

Requirements:

- Restore the original task_completed event name in the business service and analytics allowlist.
- Preserve event properties, timestamps and business behavior.
- Do not emit both event names, as this could introduce double counting.
- Restore the original event contract in the tests.
- Run the full PostgreSQL test suite without sending real events.
- Document the root cause, fix, compatibility implications and actual test results in DEVLOG.md.
- Save this prompt in docs/prompts/008-task-event-fix.md.
- Do not rewrite or backfill historical events. We need to preserve the simulated incident for investigation.
- Do not access credentials, commit or push.

Provide a concise implementation report.
