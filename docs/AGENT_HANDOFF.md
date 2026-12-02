# First assignments for Codex and Claude Code

This file turns the project spec into two non-overlapping first tasks. Keep each agent on its own repository and branch.

## Codex — backend setup task
Copy this task into Codex after both repos are open locally:

> Work on backend task BE-01 only. Read ../hackathon-ai-backend/AGENTS.md, docs/PROJECT_SPEC.md, docs/PROGRESS.md, and docs/WORK_PLAN.md. Inspect the backend repo and its Git state first. Create a minimal Python FastAPI service that starts locally and exposes GET /health returning a small JSON success response. Add only the dependencies and Docker support needed for the existing curriculum-aligned Python/FastAPI environment. Add configurable CORS origins via environment variable, but do not put secrets in source. Do not create or modify GCP resources, use personal API keys, or add product features in this task. Work on feat/api-skeleton and report files, run commands, result, and blockers. Keep main unchanged.

## Claude Code — frontend shell task
Copy this task into Claude Code in the frontend repo:

> Work on frontend task FE-01 only. Read AGENTS.md, docs/FRONTEND_STATUS.md, and the canonical spec/progress/work plan from the sibling hackathon-ai-backend repo. Inspect Git status and existing React code before editing. Create a simple, responsive student reuse marketplace shell in the existing React + TypeScript + Vite app: header, product listing cards using local mock data, and navigation/actions placeholders for login, listing, and product detail. Preserve Firebase Auth files/config and existing Vercel setup; do not make API calls yet, do not add dependencies, and do not create or change deployment settings. Remove or bypass only the old feed UI needed to show the marketplace shell. Use feat/marketplace-shell and report files, build/lint commands, result, and blockers. Keep main unchanged.

## Coordination
1. Both agents start on separate branches and separate repositories.
2. Do not merge either branch until Codex has reviewed the changes and the owner has seen the result.
3. Next backend task is API + database design/implementation; next frontend task is Firebase login and API integration against the exact contract in PROJECT_SPEC.md.
4. If a local repo is not current, do not force push or discard local edits. First report the current branch and changes.
