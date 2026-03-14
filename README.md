# Agentic Portfolio Risk Orchestrator

Production-oriented monorepo scaffold for the portfolio risk platform described in:

- `Agentic_Portfolio_Risk_Orchestrator_Deployment_Blueprint.docx`
- `Agentic_Portfolio_Risk_Orchestrator_Codex_Implementation_Pack.docx`

The implementation follows the blueprint's core constraints:

- LangGraph for durable orchestration
- deterministic Python risk engines for VaR, CVaR, liquidity, and credit calculations
- FastAPI for APIs
- PostgreSQL-compatible persistence with Alembic migrations
- Redis-compatible cache abstraction
- OpenRouter as the only LLM gateway
- route-specific execution across SQL, vector retrieval, simulation, graph synthesis, and control-plane paths
- route audit and LLM audit persistence for replay and explainability
- AWS-ready runtime with env-based credentials for local use and IAM/default credential chain for production

## Repository layout

- `apps/api-gateway` FastAPI entrypoint and REST endpoints
- `apps/orchestrator` LangGraph supervisor, routing, and workflow persistence
- `apps/risk-engines` deterministic exposure, liquidity, credit, and Monte Carlo logic
- `apps/ingestion` ingestion service skeleton for Kafka-triggered workflows
- `apps/alerts` thresholding and alert lifecycle logic
- `apps/retrieval` approved-document retrieval and citation assembly
- `apps/ui` Next.js dashboard scaffold
- `packages/contracts` shared typed contracts
- `packages/shared` config, logging, AWS secret resolution, cache, and database models
- `infra/terraform` AWS infrastructure scaffold
- `infra/helm` Kubernetes deployment scaffold
- `docs` ADRs and runbooks
- `tests` unit and integration coverage

## Quick start

1. Create a virtual environment and install dependencies:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -e .[dev]
```

2. Copy `.env.example` to `.env` and fill in the values you have.

3. Run the API:

```powershell
uvicorn apro_api_gateway.main:app --reload
```

4. Open the docs:

- API: `http://localhost:8000/docs`
- Health: `http://localhost:8000/api/v1/health`

## Environment and secrets

Local development can use an `.env` file. Production should prefer IAM roles and AWS Secrets Manager.

- If `OPENROUTER_API_KEY` is set directly, the app uses it.
- If `OPENROUTER_API_KEY` is empty and `OPENROUTER_API_KEY_SECRET_ID` is set, the app fetches the secret from AWS Secrets Manager using the default `boto3` credential chain.
- AWS credentials can therefore come from:
  - `.env` values like `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`
  - `AWS_PROFILE`
  - ECS/EKS/EC2 IAM roles in production

## Representative endpoints

- `GET /api/v1/risk/summary/{portfolio_id}`
- `POST /api/v1/risk/query`
- `POST /api/v1/risk/simulate`
- `POST /api/v1/simulate/var`
- `POST /api/v1/simulate/cvar`
- `POST /api/v1/simulate/stress`
- `POST /api/v1/simulate/liquidity-runoff`
- `GET /api/v1/alerts`
- `POST /api/v1/alerts/{alert_id}/ack`
- `GET /api/v1/workflows/{run_id}`
- `POST /api/v1/ingestion/portfolio`
- `POST /api/v1/ingestion/risk-run`
- `GET /api/v1/health`

## Quality gates

- deterministic-first risk math
- grounded-only synthesis mode
- persisted workflow checkpoints for replay
- route audit and LLM audit records in the operational database
- tests for routing, risk engines, and API flows
- infra and deployment scaffolding for AWS/EKS

## Notes

- Demo portfolio seed data is enabled by default for local testing.
- The current implementation is an MVP scaffold aligned to the blueprint, with infra modules and service boundaries ready for production hardening.
