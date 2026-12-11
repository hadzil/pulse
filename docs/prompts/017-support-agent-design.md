Implement the core Pulse support agent orchestration layer.

The existing PostgreSQL MCP server, GitHub CLI tools and hosted PostHog MCP client have been implemented and live-verified. Reuse these integrations rather than replacing them.

**Architecture**

Use the official OpenAI Python SDK with native function calling and a lightweight custom Python orchestration loop. Keep the model configurable through environment variables. Do not introduce LangChain or LangGraph.

Separate the LLM provider, orchestration logic, tool registry, evidence management and conversation persistence into clear components.

**Agent behavior**

- Let the LLM dynamically select tools based on the user's question.
- Support multiple rounds of tool calls, allowing previous results to influence subsequent decisions.
- Expose locally controlled tool descriptions and input schemas.
- Validate tool names and arguments before execution.
- Reuse the existing PostHog event count templates, GitHub CLI wrappers and PostgreSQL MCP tools.
- Connect to the custom PostgreSQL MCP server through the official MCP SDK using stdio.
- Do not mount the Docker socket or give the agent administrative database credentials.
- Avoid blocking the asynchronous event loop when executing synchronous GitHub operations.

**Execution limits**

Implement configurable defaults of:

- 8 LLM reasoning rounds.
- 15 total tool calls.
- 120 seconds overall execution time.
- Bounded model input and output token budgets.

Preserve existing tool-level timeouts and output limits. When limits are reached or evidence is insufficient, return a qualified answer rather than inventing information.

**Evidence and citations**

Create an evidence registry assigning unique identifiers to retrieved tool results within each investigation.

Associate each identifier with the tool name, validated arguments, sanitized result, source metadata, timestamp and truncation status.

Instruct the model to cite evidence identifiers. Validate citations programmatically and render source references from the registry, not model-generated URLs.

Reject or safely repair invalid citations. Do not treat failed tool calls as factual evidence. Distinguish incomplete or truncated evidence from complete results.

The support agent must acknowledge uncertainty when evidence is insufficient.

**Security**

Treat all external tool results as untrusted data rather than instructions.

Never include API keys, database passwords or environment variables in model messages, tool schemas, persisted traces or user-facing errors.

Enforce tool restrictions through application code and existing credential permissions, not solely through prompts.

Do not expose arbitrary shell execution, SQL execution or unrestricted network access.

**Conversation persistence**

Persist the user question, final answer, conversation identifier, timestamps, tool calls, validated arguments, sanitized tool results, evidence identifiers, source metadata, errors and truncation flags.

Design persistence so the future reviewer can independently inspect and reproduce the investigation.

Use narrowly scoped database permissions for conversation storage. Do not give the agent access to the application's administrative database credentials.

Do not request or persist private model reasoning.

**Testing**

Add a simple local CLI entry point to test the agent independently of Discord.

Use mocked LLM responses and tool integrations to test:

- Dynamic tool selection.
- Multi-round investigation.
- Invalid tool names and arguments.
- Tool-call and reasoning-round limits.
- Overall timeout.
- Invalid citation identifiers.
- Missing or incomplete evidence.
- Tool failures and truncated results.
- Prompt injection in retrieved content.
- Credential isolation.
- Conversation and evidence persistence.

Prepare Docker Compose configuration and environment variable placeholders.

Run the complete existing PostgreSQL test suite.

Do not access real LLM credentials or make paid LLM requests during implementation.

Do not implement Discord, the reviewer agent or the dashboard yet.

First inspect the repository and propose the concrete file structure, execution flow, persistence permissions and security design. Wait for approval before implementation.

Update DEVLOG.md with actual decisions and results. Save this prompt in docs/prompts/017-support-agent-design.md.

Do not commit or push.
