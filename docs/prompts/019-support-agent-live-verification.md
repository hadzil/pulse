Perform the first live end-to-end verification of the support agent.

Use the existing OpenAI API key and configured integrations. I authorize live OpenAI API requests for this verification.

1. Check the required environment variables without displaying their values. Identify any missing configuration and stop if user action is required.
2. Build and provision the support agent using the existing Docker Compose configuration.
3. Run three independent investigations through the existing CLI:
   - "Task completions dropped on November 12, 2026. What changed that day?"
   - "Why can't [alice@example.com](mailto:alice@example.com) share another list?"
   - "Why did Pulse revenue decrease in November 2026?"
4. Verify the actual answers, citations, tool selection, persisted investigation traces and handling of insufficient evidence.
5. Report execution time, tool calls, token usage, errors and any unexpected behaviour.

Do not provide the expected answers or root causes to the agent. Do not modify the agent's prompts or implementation before establishing the initial live results.

Limit testing to these three investigations. Never display credentials.

Record the actual results in DEVLOG.md and save this prompt as docs/prompts/019-support-agent-live-verification.md.

Do not commit or push.
