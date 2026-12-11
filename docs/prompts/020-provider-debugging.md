Diagnose the OpenAI provider failure observed during prompt 019.

All three investigations stopped at the first Responses API round with provider_failed.

The current provider adapter suppresses exceptions, preventing diagnosis.

1. Inspect the provider implementation and identify potential request compatibility issues.
2. Add minimal, sanitized error diagnostics that expose only safe information, such as exception class, HTTP status and allowlisted API error codes. Never expose raw exception messages, request bodies, headers or credentials.
3. Run one minimal live Responses API request using the configured model and API key, without tools, structured outputs or retrieved evidence.
4. If successful, progressively isolate whether structured outputs or native function calling cause the failure.
5. Identify the actual root cause before making unrelated implementation changes.
6. Apply the smallest necessary fix and add regression tests.

I authorize up to five diagnostic OpenAI API requests containing only synthetic test inputs and local tool definitions. Stop if billing, API permissions or other user action is required.

Preserve credential isolation, store=False and existing execution limits.

Report the actual root cause, changes and test results. Update DEVLOG.md and save this prompt as docs/prompts/020-provider-debugging.md.

Do not commit or push.
