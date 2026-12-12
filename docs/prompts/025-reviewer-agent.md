# Phase 6 — Reviewer Agent

Implement a second agent that independently reviews completed Pulse support investigations after the fact.

## Architecture decisions

I have decided to:
- Automatically review every completed support investigation asynchronously, without delaying the original Discord response.
- Support on-demand reviews of existing investigations by investigation ID.
- Reuse the existing tool integrations, OpenAI provider, argument validation, evidence registry, redaction and execution-budget mechanisms wherever practical.
- Give the reviewer a separate system prompt, fresh model session and structured output schema.
- Preserve original investigations and answers without modification.
- Use PostgreSQL for durable review scheduling and persistence rather than introducing additional messaging infrastructure.

## 1. Review input

Retrieve the original investigation using its investigation ID.

Provide the reviewer with the relevant structured records:
- Original question and answer.
- Citations and associated evidence.
- Tool names, arguments and results.
- Retrieval timestamps.
- Tool errors and truncation indicators.

Apply appropriate redaction and context limits. Treat original answers and external tool results as untrusted data.

Do not expose raw credentials, unrestricted application logs or private model reasoning.

## 2. Review behavior

The reviewer must perform two distinct activities:

**Evidence verification**
- Identify the material claims in the original answer.
- Determine whether the cited evidence supports, contradicts or is insufficient to establish those claims.
- Detect unsupported conclusions, incorrect interpretations and misleading citations.

**Independent investigation**
- Execute fresh tool calls using the existing PostHog, GitHub and database integrations.
- Investigate the original question from another angle rather than simply repeating the original answer.
- Maintain a separate evidence registry for the reviewer.
- Programmatically require successful fresh evidence retrieval before accepting a definitive verdict.
- Distinguish genuine contradictions from changes in source data since the original investigation.

Use a structured verdict:
- correct
- incorrect
- inconclusive

Include concise, evidence-grounded reasoning and references to original and newly retrieved evidence. Do not request or persist private chain-of-thought.

Validate citations programmatically. If evidence is insufficient, execution fails or limits are reached, return an appropriately qualified or inconclusive verdict.

## 3. Correction drafts

When the verdict is incorrect, generate a proposed correction supported by validated evidence.

Persist the correction as an immutable record with a unique identifier and an initial pending approval state.

The reviewer must not:
- Modify the original answer.
- Approve its own correction.
- Publish or send corrections to Discord.
- Modify previously generated correction content.

Any new correction must have a new identifier and require independent human approval.

The human approval and publication mechanisms will be implemented in the next phase.

## 4. Durable asynchronous execution

Implement a lightweight PostgreSQL-backed review worker.

Requirements:
- Automatically discover or schedule completed support investigations requiring review.
- Do not block support-agent responses.
- Support on-demand review through a CLI command.
- Prevent accidental duplicate automatic reviews.
- Recover abandoned jobs after worker crashes or restarts.
- Apply bounded retries, execution deadlines and concurrency limits.
- Persist completed verdicts reliably.
- Avoid duplicate verdicts or correction drafts when retrying the same job.

Prefer the simplest reliable implementation. Consider discovering completed investigations without reviews rather than modifying the support agent to introduce unnecessary scheduling dependencies.

Do not introduce Redis, Kafka, Celery or other external infrastructure.

## 5. Persistence and permissions

Create separate reviewer persistence structures linked to the original investigation ID.

Store:
- Review ID and original investigation ID.
- Trigger type and execution timestamps.
- Review status.
- Verdict and evidence-grounded reasoning.
- Fresh tool attempts, evidence and citations.
- Execution errors and usage information.
- Proposed correction, when applicable.

Provision a dedicated restricted reviewer database role.

It must have:
- Read access to the necessary original investigation records.
- Narrow write permissions for its own review jobs, verdicts and correction drafts.

It must not have:
- Write access to original support investigations.
- Access to unrestricted application tables.
- Database administration privileges.
- Permission to approve or publish corrections.

Preserve the existing support-agent and MCP database permissions.

Enforce restrictions through actual database privileges and deterministic application logic, not only through prompts.

## 6. Integration

Add the reviewer worker to Docker Compose using the existing infrastructure and reusable components.

Keep reviewer credentials separate from support-agent credentials.

Ensure that tool subprocesses receive only their required environment variables.

Do not give the reviewer the Discord bot token or any publication capability.

## 7. Testing

Add automated tests covering:
- Correct original answer.
- Incorrect original answer despite valid citations.
- Insufficient evidence.
- Invalid citations.
- Fresh evidence retrieval requirements.
- Correction draft generation.
- Preservation of original investigation records.
- Automatic and on-demand review triggering.
- Duplicate-job prevention.
- Crash recovery and bounded retries.
- Database permission enforcement.
- Inability of the reviewer to approve or publish corrections.
- Credential isolation and execution limits.

Run the full existing PostgreSQL test suite and verify that the reviewer container builds successfully.

Use mocked model responses for this phase. Do not make paid OpenAI requests or live external tool calls without subsequent approval.

Preserve all existing investigation traces, particularly the genuine incorrect November 12 support answer. We will use it for live reviewer verification in the next step.

## 8. Scope and development workflow

Do not implement the approval interface, correction publication or verdict dashboard yet.

Do not modify the public deployment.

Inspect the existing repository first. Propose the architecture, database schema, worker lifecycle, permission model, reusable components and files to create or modify.

Explain any tradeoffs and identify unnecessary complexity.

Wait for my approval before implementing.

Save this prompt in docs/prompts/025-reviewer-agent.md and maintain DEVLOG.md with actual decisions, implementation results, errors and limitations.

Do not commit or push without approval.
