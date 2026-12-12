Proceed with the proposed fixes.

Make original evidence IDs consistently namespaced throughout the reviewer input, and provide the allowed citation IDs for each claim. Keep validation strict.

Improve the reviewer instructions to establish facts from fresh evidence before assessing original conclusions. For numerical comparisons, explicitly compare the same metric or event across periods. Assess distinct factual assertions separately where practical.

Do not hardcode the November 12 incident or its expected verdict.

Add regression tests for citation formatting and claim validation. Rerun the PostgreSQL suite and the two targeted live reviews under the existing authorization and synthetic-data guard.

Preserve all previous traces and reviews. Report the actual results, remaining limitations and any rejected proposals.

Update DEVLOG and save the prompt. Do not commit or push.
