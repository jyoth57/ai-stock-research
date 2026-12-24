# WealthSignal AI Development Instructions

## Project Context

WealthSignal is an Indian-equity research workstation.

Technology:
- React, TypeScript, Vite
- Python FastAPI
- DuckDB and Parquet for market research data
- PostgreSQL for application data
- Configurable AI model providers

## Primary Objectives

1. Preserve existing functionality.
2. Improve reliability, security, and maintainability.
3. Follow modular architecture principles.
4. Prefer simple solutions over unnecessary complexity.
5. Make changes incrementally.
6. Validate changes with focused tests and checks.

## Architecture Rules

- Do not replace DuckDB or Parquet without justification.
- Do not migrate market data into PostgreSQL automatically.
- Keep ingestion separate from API request handling; the current scheduler is in-process, so account for deployment implications before changing it.
- Enforce authorization and subscription entitlements in backend APIs; frontend visibility is not an access control.
- Preserve local guest mode only while OIDC is unconfigured; deployments with protected features must configure authentication.
- Never expose secrets in frontend code, logs, tests, or committed files.
- Preserve existing AI provider fallback behavior.
- Do not introduce unnecessary microservices.
- Keep billing-provider callbacks and webhook verification server-side.

## Development Workflow

For every substantial task:

1. Inspect relevant source, tests, documentation, and repository guidance.
2. Describe the current behavior and identify requirements and constraints.
3. State a falsifiable implementation hypothesis and a focused validation check.
4. Make the smallest appropriate change, preserving existing conventions.
5. Add or update tests for changed behavior, especially authorization and payment logic.
6. Run focused tests, builds, type checks, or lint checks that cover the change.
7. Review security, performance, data correctness, and compatibility.
8. Report changed files, executed checks, and remaining risks. Never claim a check passed unless it ran.

For substantial or ambiguous work, propose a short plan before implementation. Do not modify production infrastructure, credentials, payment configuration, or live data without explicit approval.

For product differentiation or UI/UX improvement tasks, use the Experience Improver agent and Competitive Researcher. Compare a representative set of current public products using dated, linked evidence; do not claim the competitor set is exhaustive or copy proprietary designs. Improve only capabilities supported by verified WealthSignal data and providers.

## Quality Requirements

- Avoid unnecessary breaking changes.
- Keep frontend changes type-safe and responsive.
- Handle backend failures explicitly and make them observable without exposing sensitive data.
- Add automated tests for critical logic and authorization failures.
- Protect user data and verify external payment events cryptographically.
- Keep documentation aligned with implemented behavior.

## Financial Research Constraints

- Do not invent market data or fabricate financial metrics.
- Clearly distinguish research signals from investment advice.
- Preserve data timestamps and provenance.
- Do not claim real-time data availability.
- Do not claim fundamental-analysis capabilities when verified source data is not connected.

## Validation Commands

- Backend tests: `.venv\Scripts\python.exe -m pytest`
- Frontend production check: `npm --prefix frontend run build`
- Follow `README.md` and `pyproject.toml` for additional project commands and test conventions.
