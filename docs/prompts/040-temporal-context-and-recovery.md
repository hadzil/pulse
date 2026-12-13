Implement two narrowly scoped improvements based on the latest live diagnostic:

1. Inject the current UTC date dynamically into the support and reviewer instructions. Make the synthetic dataset coverage explicit in the system instructions using the existing shared metadata. Preserve explicitly requested dates and disclose material temporal assumptions.
2. Reuse the existing require_tool provider mechanism during the single support recovery opportunity. Require at least one additional tool call when recovery is triggered and sufficient execution budget remains. Preserve all existing limits and safe fallback behavior. Do not prescribe a particular tool.

Improve the empty-answer fallback wording so it clearly communicates that the available evidence could not establish an answer, rather than suggesting that a partially confirmed answer exists.

Add focused regression tests and run the full isolated PostgreSQL suite.

Preserve all existing changes and historical traces. Do not change reviewer comparability, introduce dependencies, run live agents, commit or push.

Keep the implementation minimal and report the exact changes.
