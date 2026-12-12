Approved. Proceed with the proposed reviewer architecture.

Keep the implementation simple and maintainable, with the following refinements:

1. Keep automatic review processing disabled by default until we explicitly enable it. Allow controlled on-demand verification of individual investigations without processing the entire historical backlog.
2. Reuse existing orchestration components wherever practical. Avoid duplicating the entire support-agent orchestration loop or introducing unnecessary abstractions. Preserve existing support-agent behavior.
3. Require relevant fresh evidence for definitive verdicts. Successful tool execution alone is insufficient. The verdict must explicitly connect the fresh evidence to the material claims being evaluated.
4. Ensure omitted, truncated or unavailable original evidence cannot silently result in an unjustified definitive verdict.
5. Keep worker concurrency at one by default. Use short claim transactions, bounded leases, claim-token validation and atomic finalization as proposed. Ensure stale workers cannot finalize reclaimed jobs.
6. Keep correction drafts immutable and pending. Do not grant the reviewer any approval or publication capability.
7. Ensure reviewer retries cannot create duplicate final verdicts or correction drafts. Preserve sufficient attempt history for debugging.
8. Preserve all existing investigation traces and database volumes.

Implement the reviewer, run the full PostgreSQL test suite, verify effective database permissions, and build the reviewer Docker image.

Do not start automatic live review processing or make paid OpenAI requests yet.

Provide a detailed implementation report covering:

- Files created and modified.
- Reused components and architectural changes.
- Database schema and permission model.
- Worker lifecycle and crash recovery.
- Verdict and correction validation.
- Actual test results.
- Errors encountered, fixes and remaining limitations.

Save this prompt in docs/prompts/026-reviewer-implementation.md and update DEVLOG.md.

Do not commit or push.
