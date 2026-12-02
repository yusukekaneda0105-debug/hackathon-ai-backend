# 学生向けリユースフリマ — Backend

UTTC AIコースの個人開発プロジェクトです。合意済みの設計と作業計画は次を参照してください。

- [Project specification](docs/PROJECT_SPEC.md)
- [Current progress](docs/PROGRESS.md)
- [Work plan](docs/WORK_PLAN.md)
- [Agent handoff prompts](docs/AGENT_HANDOFF.md)

## Local development

Requirements: Python 3.13+.

1. Create/activate a virtual environment.
2. Install dependencies: pip install -r requirements.txt
3. Copy .env.example to .env if using a local environment loader.
4. Start the API: uvicorn app.main:app --reload --port 8080
5. Open http://localhost:8080/health or http://localhost:8080/docs

The initial scaffold only implements the health endpoint. Product, database, authentication, and ML routes are planned, not yet complete.

## Deployment and secrets

Target: Cloud Run + Cloud SQL (MySQL), using UTTC-managed resources only after access and cost coverage are confirmed. Do not create billable cloud resources or use a personal API key without explicit confirmation. Never commit .env or credentials.
