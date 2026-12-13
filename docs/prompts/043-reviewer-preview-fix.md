Implement a minimal fix for the confirmed reviewer preview truncation issue.

Requirements:

- Construct the reviewer preview using cited original evidence rather than all exploratory tool attempts.
- Preserve the complete persisted investigation and all original tool attempts.
- Preserve existing completeness checks for missing citations, inconsistent sources and truncated cited evidence.
- Keep the existing 10,000-byte preview limit.
- Continue returning inconclusive when required cited evidence genuinely exceeds the budget.
- Do not change prompts, model configuration, database schemas or unrelated behavior.

Add regression tests demonstrating that:

1. Large uncited evidence does not cause an otherwise complete investigation to become incomplete.
2. Missing or truncated cited evidence still causes an inconclusive review.
3. Oversized required cited evidence still triggers the existing safeguard.

Run the full automated test suite and reproduce reviewer initialization against the affected investigation without external API calls.

Update DEVLOG.md with the diagnosis, fix and verification results. Do not commit or push until I review the changes.
