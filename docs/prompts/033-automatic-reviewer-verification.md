Verify automatic reviewer triggering end-to-end in the existing local Docker Compose environment.

First inspect the implementation and propose a verification plan.

Requirements:

- Identify the exact configuration and commands required to enable automatic discovery.
- Inspect the existing backlog before enabling discovery to avoid unnecessary API costs.
- Perform a controlled test using a new support investigation.
- Verify automatic discovery, job creation, execution, persisted verdict and dashboard visibility.
- Verify repeated discovery does not create duplicate jobs.
- Preserve all existing investigations, reviews, corrections and approval decisions.
- Restore automatic discovery to its disabled default after testing.
- Do not modify the hosted database or expose credentials.
- Do not introduce new features or unnecessary refactoring.

Wait for my approval before executing anything that incurs API costs.

After verification, document the results and any fixes in DEVLOG.md. Also document the successful Fly.io deployment, Neon integration, DATABASE_URL formatting issue and GitHub Actions continuous deployment.

Save the key prompt in docs/prompts using the next available number.
