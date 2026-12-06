# Next implementation tasks

Prepared 2026-12-03. These tasks follow the successful local FE build and BE /health startup. Do not deploy yet.

## Codex task: database and product API

Use the existing BE scaffold as the starting point. Create a new branch from feat/api-skeleton named feat/products-db-api. Read AGENTS.md and docs/PROJECT_SPEC.md first.

Copy/paste task:

> Implement backend task BE-02: local MySQL + the first marketplace APIs. Start from feat/api-skeleton and create feat/products-db-api. Inspect current files and Git state before changes. Follow docs/PROJECT_SPEC.md. Use MySQL 8 in a local Docker Compose service, SQLAlchemy async and a migration tool (prefer the curriculum-aligned approach). Avoid port 3306 conflicts by publishing the local DB on a different host port. Add users/products/purchases schema, seed clearly fictional demo products, and endpoints for GET product list/detail, authenticated POST product, and authenticated simulated POST purchase. Reuse Firebase Authentication by verifying Firebase ID tokens in Python; do not accept caller-supplied seller/buyer IDs. Read Firebase project ID from an environment variable and fail with a clear configuration error if missing. Preserve no-card purchase behavior, prevent self-purchase and double purchase, and use a DB transaction. Add safe .env.example placeholders and update docs/PROGRESS.md with implemented routes, local startup instructions, and unresolved issues. Do not commit real keys, personal credentials, or real user data. Do not create or modify GCP resources or deploy. Run the documented local startup and API smoke checks; report exact commands/results and any blockers. Keep main and feat/api-skeleton unchanged.

## Claude Code task: Firebase authentication UI

Work in the FE repo on a new branch based on feat/marketplace-shell, named feat/firebase-auth-ui. Read that repo's AGENTS.md and the canonical product spec.

Copy/paste task:

> Implement FE-02: add Firebase email/password sign-up, login, logout, and visible signed-in state to the existing marketplace shell. Base your branch on feat/marketplace-shell. Inspect src/firebase and existing environment variable names without printing or copying any secret values. Reuse the existing Firebase setup only if it is valid for this repo; do not invent config values. Keep the current marketplace look and mock browsing. Do not add backend calls yet; the product API/auth integration will be a separate task after the backend contract is ready. Never put private keys or secret tokens in source, commits, logs, or chat. If Firebase config is absent, document the exact variable names needed and stop before inventing values. Run the existing frontend production build; report results and files changed. Do not change Vercel settings or deploy. Keep main and feat/marketplace-shell unchanged.

## Coordination after these tasks
1. Codex owns backend files and database/API contract. Claude Code owns frontend auth/UI files. Do not edit overlapping files.
2. When BE-02 is ready, review the routes and schemas against PROJECT_SPEC.md, then give Claude a separate FE-03 task to connect product listing, creation, purchase, price estimate, and similar products.
3. Cloud Run, Cloud SQL, Vercel, and Gemini integration are mandatory for submission. Keep cloud settings unchanged during this local implementation task; after the local FE→API→DB path works, deploy using the confirmed UTTC-managed project, credentials, and billing.
4. Keep the sample seed catalog separate from the ML training dataset; document each source and its limitations.
