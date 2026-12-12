Approved. Implement the proposed minimal reproducibility and CI security fixes.

Documentation:

- Fix PowerShell-incompatible command placeholders.
- Provide a dependency-ordered setup walkthrough with copy-paste commands.
- Document offline verification, live integration setup, isolated PostgreSQL testing and complete teardown.
- Document the missing optional configuration variables and their defaults in .env.example.

CI security:

- Set explicit least-privilege GitHub Actions permissions.
- Pin actions to verified full commit SHAs.
- Preserve the existing successful Fly.io deployment behavior.

Keep detailed operational instructions in docs/SETUP.md so the final README can remain concise and satisfy Kpler's one-page requirement.

Do not change application logic, introduce features or unnecessarily modify dependencies.

Verify the changes, run the relevant checks, preserve the existing data and document the results in DEVLOG.md.

Save this approval in docs/prompts. Report the final changes before committing.
