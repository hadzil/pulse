Approved. Implement the proposed staged reviewer workflow.

Keep retrieval as the only tool-enabled stage. Use fresh, focused model calls for individual claim assessments and derive the overall verdict deterministically.

Preserve strict evidence validation, shared execution budgets, original trace immutability and human approval requirements. Handle ambiguous claims and insufficient evidence conservatively.

Reuse existing components and avoid unnecessary abstractions or database migrations.

Add regression tests for stage isolation, verdict aggregation, budget exhaustion and correction generation.

Run the full PostgreSQL suite and rerun the three original targeted investigations using GPT-4.1-mini and the existing synthetic-data guard.

Report individual assessments, final verdicts, pending corrections, token usage and latency.

Update DEVLOG and save the prompt. Do not commit or push.
