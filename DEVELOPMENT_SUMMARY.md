# Development Summary

## 1. Approach and project decomposition

I approached the assessment as a series of independently verifiable components rather than attempting to build the entire system in one iteration.

I divided the work into seven main phases:

1. Build the Pulse application and establish its business rules.
2. Create a simulated release history, analytics regression and corresponding PostHog dataset.
3. Implement and verify the three evidence integrations independently.
4. Build the support agent and its evidence and trace management.
5. Integrate Discord as the communication interface.
6. Implement the independent reviewer and human approval workflow.
7. Deploy the application and verify reproducibility from a clean repository clone.

Each phase followed a similar process: inspect the existing implementation, propose a design, review the proposal, implement, test and verify before moving forward.

This helped isolate integration failures and avoid debugging several unfamiliar components simultaneously.

## 2. How I worked with AI

I used ChatGPT and Codex throughout the assessment to explore technical approaches, accelerate implementation and investigate issues encountered during development.

For substantial changes, I followed a plan-first approach, reviewing proposed solutions and their trade-offs before proceeding with implementation. Most of the code and automated tests were generated using Codex.

I complemented automated testing with manual verification of the application, external integrations and agent behavior. I also separated offline verification from live execution to control costs and avoid unintended external operations.

Throughout development, I preserved the commit history, key prompts and a detailed development log, including failed experiments and the reasoning behind subsequent changes.

## 3. Important design decisions

**Lightweight orchestration:** I chose explicit Python orchestration rather than introducing a larger agent framework. This makes tool execution, evidence handling, execution limits and reviewer coordination easier to inspect.

**Permission-based security:** Read-only access is enforced through restricted PostgreSQL roles and scoped external credentials, rather than relying solely on model instructions. Tool interfaces restrict available operations and bound returned data.

**Evidence and auditability:** Support answers reference evidence collected during investigations. Original answers and tool results are preserved separately from subsequent reviews and corrections, allowing mistakes to be investigated without rewriting history.

**Human approval:** The reviewer can draft a correction but cannot approve or publish it. Approval is performed separately and recorded in PostgreSQL.

**Reproducibility:** External integrations are optional, allowing the application and offline tests to run without paid services or external credentials.

## 4. Where the AI got things wrong

The most interesting failure occurred during reviewer development.

The simulated November 12 release renamed the `task_completed` analytics event to `task_done`. During a live investigation, the support agent correctly identified the rename but incorrectly claimed that `task_done` had decreased.

The underlying PostHog evidence showed the opposite:

| Event | November 11 | November 12 |
|---|---:|---:|
| task_completed | 100 | 0 |
| task_done | 0 | 88 |

The answer contained valid citations, but those citations did not support every factual assertion.

The initial reviewer also struggled to detect this mistake. It encountered citation namespace errors, attempted to produce verdicts without retrieving fresh evidence and repeatedly classified the incorrect assertion as supported.

Several incremental improvements were implemented:

- Explicitly namespaced original and fresh evidence.
- Required fresh evidence for definitive verdicts.
- Added deterministic comparisons between identical event names.
- Decomposed answers into individual sentence-level claims.

Although these changes improved validation, the reviewer still produced an incorrect semantic verdict in the observed incident.

A focused diagnostic then showed that the same model could correctly classify the isolated assertion when presented with the relevant counts outside the broader review task.

This motivated a change in architecture rather than another prompt-only adjustment. The final reviewer separates evidence retrieval, focused claim assessment, deterministic verdict aggregation and correction drafting.

The subsequent live verification correctly classified the November 12 answer as incorrect, confirmed a valid account-sharing answer and returned an inconclusive verdict for a question about revenue that the available evidence could not establish.

This was the main lesson of the project: valid citations, structured outputs and correct intermediate calculations do not necessarily guarantee a correct final judgment. Reducing the complexity of individual model tasks and enforcing appropriate constraints in code can improve reliability.

The final reviewer still depends on model judgment and is not guaranteed to detect every factual error.

The final smoke test exposed two different failure modes. In one investigation, the reviewer returned `inconclusive` with `incomplete_original` even though all three claims had complete citations. I reproduced the failure without a model call. An uncited GitHub pull request result pushed the serialized preview from 7,451 to 12,867 bytes, exceeding the 10,000-byte limit.

I limited the preview to cited attempts while retaining the full investigation history and the existing completeness checks. A new live review of the same investigation returned `correct`. The reviewer found support for each of the three claims in both the original evidence and fresh evidence it retrieved independently.

The second failure was semantic. Both agents interpreted 26 simulated upgrades as evidence of revenue. Pulse processes no payments. Independently retrieving the same count reinforced the same mistake.

### Adversarial testing and recovery

When I omitted the year, the agents repeatedly queried November 2023 for a 2026 scenario. Support accepted the premise that users had stopped completing tasks and drew a negative conclusion about recovery from empty results. The reviewer even proposed a correction claiming that empty queries contained counts. The integrations worked and execution budget remained.

I added shared dataset bounds, checks for empty or incorrectly scoped measurements, safer comparisons and one retry within the existing budget. The first live retest suppressed the false claim but ended with a disclaimer because the model skipped the optional tool call. I then supplied both agents with the current UTC date and dataset window, required a tool call during recovery and clarified the fallback.

In the final five support cases, the agent challenged the November 12 premise using PostHog and GitHub, explained Alice’s limit and safely abstained for an explicit 2023 query despite an irrelevant account lookup. It distinguished the November 16 instrumentation fix from activity recovery but missed a useful comparison. Recorded completions averaged 100.67 per day after release versus 93.71 before the incident. It still suggested that upgrades indicated revenue.

These general checks add complexity and can cause conservative abstention. They cannot guarantee that a model chooses relevant evidence or interprets it correctly. Reviewer comparability also limits independent challenges when the original query used the wrong dates or evidence source.

## 5. Other challenges and abandoned approaches

The hosted PostHog MCP integration required adjustments to credential scopes, project verification and the accepted query syntax. Live verification exposed compatibility differences that mocked tests had not identified.

The first live OpenAI investigations failed because of insufficient API quota. Sanitized provider diagnostics helped identify the issue without exposing credentials or raw request data.

The initial public deployment used Render. After encountering a Chrome Safe Browsing warning and subsequent account suspension, I moved the application to Fly.io with Neon PostgreSQL. The exact cause of the warning and suspension was not established.

I deliberately avoided rewriting the application around these deployment issues when the available evidence did not establish an application defect.

## 6. Scope and deliberate trade-offs

I prioritized the mandatory assessment requirements, evidence quality, security boundaries and reproducibility over additional user-facing features.

The following were deliberately simplified or left outside the scope:

- Real payment processing and reminder delivery.
- Continuous cloud hosting of the Discord and reviewer services.
- Automatic publication of approved corrections.
- A separate web chat interface and daily digest.
- Production-scale infrastructure and comprehensive operational monitoring.

The public application uses hosted PostgreSQL, while the local agent environment uses its own database containing fictional accounts and investigation history. This keeps the assessment environment reproducible but means the agents do not inspect accounts created on the public deployment.

Automatic reviewer discovery is disabled by default to avoid unexpected processing costs.

## 7. Final verification

The final suite passed all 174 tests against an isolated PostgreSQL database. The earlier clean clone of the public repository passed all 142 tests available at that point.

Live verification covered the three evidence integrations, support investigations, Discord channel and thread mentions, manual and automatic reviewer execution, correction approval and dashboard visibility.

The final automatic reviews supported the November 12 explanation and Alice’s sharing limit. They left the explicit 2023 abstention inconclusive and correctly separated 26 upgrades from the unsupported revenue inference. I gave the November 16 review a qualified pass. It accepted the instrumentation fix but missed the higher post-release daily average.

I retained GPT-4.1-mini and froze the architecture for submission. Further work on semantic reasoning, reviewer comparability and quantitative analysis is deferred.

The application was publicly deployed, and its GitHub Actions deployment workflow was verified.

The detailed chronological record, including failed attempts, test results and implementation changes, is available in [DEVLOG.md](DEVLOG.md). Key AI prompts are preserved in [docs/prompts](docs/prompts).
