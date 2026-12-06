# First assignments for Codex and Claude Code

Both starter branches have already been prepared by the project manager. Use these prompts to review those branches; do not recreate them.

## Codex — review backend scaffold
Copy into Codex after opening both repositories locally:

> Work on BE-01 review only. Read AGENTS.md, docs/PROJECT_SPEC.md, docs/PROGRESS.md, and docs/WORK_PLAN.md. The feat/api-skeleton branch already exists and contains the initial FastAPI health endpoint, Dockerfile, requirements, .env.example, and README. Fetch/check out that branch, inspect Git status, and review the implementation. Run it locally using the README instructions; fix only issues that prevent startup or violate AGENTS.md. Do not add product APIs, database setup, Firebase, Gemini, or GCP resources in this task. Do not deploy or use any personal billing/API key. Report the commands/results and unresolved issues. Keep main unchanged.

## Claude Code — review frontend shell
Copy into Claude Code while in the frontend repository:

> Work on FE-01 review only. Read AGENTS.md, docs/FRONTEND_STATUS.md, and the canonical specification/progress/work plan in the sibling hackathon-ai-backend repository. The feat/marketplace-shell branch already exists with a mock marketplace home, category/search filtering, and a product detail modal. Fetch/check out that branch and inspect Git status. Review the UI and run the existing build/lint commands. Fix only startup/build/lint problems or clear UI defects in this shell. Do not add API calls, authentication, product creation/purchase, dependencies, or change Vercel settings yet. Do not delete Firebase config files. Report commands/results and blockers. Keep main unchanged.

## Coordination after review
1. Work on separate repositories/branches; never edit the same files concurrently.
2. Do not merge either branch until the owner has seen the result and Codex has reviewed it.
3. Next backend work: database connectivity/migrations, then product APIs, then simulated purchase, then ML.
4. Next frontend work: Firebase login, product API integration, listing/purchase flow, then ML results UI, following the exact contract in PROJECT_SPEC.md.
5. If a local repository has uncommitted changes, preserve them and report current branch/status before switching. Do not force push or discard changes.
