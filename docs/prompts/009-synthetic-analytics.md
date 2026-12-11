Implement a standalone synthetic historical analytics generator for Pulse.

Objective:
Populate PostHog with believable fictional user activity matching the simulated GitHub release history, so our future support agent can investigate product and engineering questions.

Dataset requirements:

- Generate historical activity from November 5 through November 30, 2026, using UTC timestamps.
- Simulate approximately 150 fictional users, 40–60 daily active users and 80–120 daily task completions.
- Include all six required event types.
- Maintain coherent user, list and task lifecycles: users sign up before performing actions, lists exist before tasks are added, and tasks are added before completion.
- Respect free and paid plan business rules.
- Use stable synthetic identifiers distinct from real application database IDs.
- Label generated events with a synthetic property.
- Use a fixed random seed for reproducibility.

Release history:

- November 5–11: emit task_completed.
- November 12–15: emit task_done instead of task_completed.
- November 16–30: emit task_completed again.
- Overall task completion activity should remain broadly stable throughout the incident.

Implementation requirements:

- Keep the generator separate from the application business logic and database.
- Use the existing PostHog SDK dependency.
- Read credentials from environment variables.
- Never print or hardcode credentials.
- Provide a dry-run mode showing event counts by date and event type without contacting PostHog.
- Require explicit confirmation or an explicit upload flag before sending events.
- Provide a practical mechanism to prevent duplicate ingestion on accidental reruns. Explain its guarantees and limitations.
- Ensure pending events are flushed before the script exits.
- Add automated tests for event consistency, reproducibility and the regression interval.
- Document how to execute the generator using Docker Compose.
- Update DEVLOG.md with actual decisions and results.
- Save this prompt in docs/prompts/009-synthetic-analytics.md.

Do not upload events yet. Do not access real credentials. Do not commit or push.

Provide an implementation report and exact commands for dry-run and eventual upload.
