# Shared instructions for Codex and Claude Code

Read docs/PROJECT_SPEC.md, docs/PROGRESS.md, and docs/WORK_PLAN.md before editing.

- This is a solo UTTC AI-course project. React + Python, Gemini API, Vercel, Cloud Run, and Cloud SQL are mandatory. Use UTTC-managed credentials, project, and billing for Google services.
- Keep main deployable. Use one focused branch per task: feat/<task> or fix/<task>. Do not edit the same files as another agent concurrently.
- Inspect existing code before changing it. Prefer small, beginner-explainable changes; do not replace the app or framework without updating the spec.
- Never commit .env, credentials, service-account JSON, Firebase private keys, or real user data. Use placeholders in .env.example.
- Never use personal billing or API keys. Gemini API integration is mandatory for submission; use only UTTC-provided credentials or UTTC-managed Vertex AI access billed to UTTC. If access/quota is missing, stop and report the blocker; do not omit the integration or claim completion. Keep marketplace basics usable during a temporary Gemini outage.
- Cloud Run and Cloud SQL are mandatory deployment targets. Reuse UTTC-managed resources where possible; if needed, create resources only in the approved UTTC project after verifying billing and permissions. Never create personal-billed resources.
- Purchases are simulated. Never collect card details or call a payment provider.
- Finish required features and deployment before optional features.
- Keep the FE/BE contract synchronized with docs/PROJECT_SPEC.md.
- On completion, report changed files, behavior, verification performed, remaining issues, and branch/commit. Do not claim a feature works unless it was demonstrated.

5. `docs/NEXT_IMPLEMENTATION.md` — next backend/frontend task prompts and coordination plan.
