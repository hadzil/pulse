Approved. Implement the proposed plan with the following additional requirements:

- Detect empty or out-of-coverage cited measurement evidence independently of the model's needs_more_evidence flag. A confident but unsupported answer must not bypass the safeguard.
- Distinguish known dataset coverage from guaranteed telemetry completeness.
- Ensure recovery exhaustion produces a genuinely safe fallback rather than an unsupported conclusion followed by an uncertainty disclaimer.
- Keep the implementation minimal. Reuse existing parsing, orchestration and evidence structures wherever practical.
- Preserve the recently verified reviewer preview fix and its regression tests.
- Do not modify reviewer comparability or introduce new dependencies.
- Run the full isolated PostgreSQL test suite and reproduce evidence classification against the persisted failed investigations.
- Record the actual changes, trade-offs and verification results in DEVLOG.md.

Do not run live agents, commit or push until I review the implementation report.
