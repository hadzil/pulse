Based on the confirmed read-only diagnostic, propose a minimal implementation plan addressing temporal grounding, evidence sufficiency and premature support investigation finalization.

Requirements:

1. Expose authoritative synthetic dataset coverage in the analytics tool description, using shared dataset metadata where practical. Instruct the agent to resolve unspecified dates using available temporal context and disclose assumptions where relevant. Never silently override an explicitly requested year.
2. Distinguish empty analytics results, out-of-coverage queries, partial coverage and valid observations. Do not equate missing telemetry with absence of underlying user activity.
3. Strengthen support instructions to challenge unsupported premises, distinguish proxy metrics from business measurements, and consult independent sources when explaining release-related changes or establishing metric semantics. Upgrade events alone do not establish revenue.
4. Introduce at most one bounded recovery opportunity when the agent attempts to finalize using insufficient or incorrectly scoped measurement evidence. Preserve all existing execution budgets.
5. Prevent deterministic comparison helpers from generating misleading zero comparisons outside established dataset coverage.
6. Add regression tests for these behaviors, including explicitly requested historical dates, ambiguous dates, empty results and exhausted recovery budgets.

Do not hardcode expected answers or incident-specific logic. Do not force GitHub calls for every question. Preserve permissions, secrets handling, output caps and historical traces.

Do not modify reviewer comparability yet.

Present the proposed implementation, affected files, trade-offs and test strategy before writing code.
