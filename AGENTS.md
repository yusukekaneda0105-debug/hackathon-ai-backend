# Shared instructions for Codex and Claude Code

Read docs/PROJECT_SPEC.md, docs/PROGRESS.md, and docs/WORK_PLAN.md before editing.

- This is a solo UTTC AI-course project. Follow the agreed React + Python + Gemini API (organizer-provided key only), Vercel + Cloud Run + Cloud SQL stack.
- Keep main deployable. Use one focused branch per task: feat/<task> or fix/<task>. Do not edit the same files as another agent concurrently.
- Inspect existing code before changing it. Prefer small, beginner-explainable changes; do not replace the app or framework without updating the spec.
- Never commit .env, credentials, service-account JSON, Firebase private keys, or real user data. Use placeholders in .env.example.
- Never use personal billing/API keys. Use Gemini only after confirming the organizer-provided key and its covered quota. Core flows must still work if Gemini is unavailable.
- Purchases are simulated. Never collect card details or call a payment provider.
- Finish required features and deployment before optional features.
- Keep the FE/BE contract synchronized with docs/PROJECT_SPEC.md.
- On completion, report changed files, behavior, verification performed, remaining issues, and branch/commit. Do not claim a feature works unless it was demonstrated.

5. `docs/NEXT_IMPLEMENTATION.md` — next backend/frontend task prompts and coordination plan.
