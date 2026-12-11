Approve the proposed architecture. Proceed with implementation with the following adjustments:

- Use the Responses API instead of Chat Completions, with native function calling and store=False.
- Keep the implementation simple, readable and easy to explain. Avoid unnecessary abstractions and dependencies.
- Restrict subprocess environments to the credentials they actually require.
- Verify the effective database permissions of the trace writer.
- Ensure execution limits, citation validation and aggregate context limits are enforced programmatically.

Follow the remaining requirements from prompt 017.

Run the full test suite, build the Compose image and report the results and remaining limitations.

Do not make live OpenAI API requests yet.

Update DEVLOG.md and save this prompt as docs/prompts/018-support-agent-implementation.md.

Do not commit or push.
