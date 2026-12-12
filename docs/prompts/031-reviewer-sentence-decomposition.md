Approved. Implement the proposed sentence-level claim decomposition.

Preserve the exact original wording, inherit the appropriate paragraph citations, and require an assessment for every extracted claim.

Handle ambiguous sentence boundaries conservatively, including email addresses, decimals and version numbers.

Keep the existing verdict aggregation and strict validation. Add regression tests for compound paragraphs containing both supported and contradicted assertions.

Run the full PostgreSQL suite and rerun the November 12 and Alice reviews under the existing authorization and synthetic-data guard.

Preserve all previous records. Report the extracted claims, individual assessments, final verdicts and any pending correction.

Update DEVLOG and save the prompt. Do not commit or push.
