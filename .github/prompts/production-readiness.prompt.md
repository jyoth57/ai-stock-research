---
name: WealthSignal Production Readiness
description: "Assess WealthSignal for 50 initial users and a safe path to future scale; produce evidence-based priorities and implement approved improvements incrementally."
argument-hint: "Optional focus area, deployment target, or acceptance constraint"
agent: "agent"
---

# Task: Production-readiness assessment for WealthSignal

Assess the repository's readiness to support 50 initial users, with a path to future scaling.

## Workflow

1. Inspect repository instructions, architecture docs, application code, tests, CI, and deployment configuration relevant to the assessment.
2. If custom agent delegation is available, ask the Architect agent for a read-only architecture assessment, the Security agent for a defensive security review, and the Testing agent for validation gaps. If delegation is unavailable, perform these reviews sequentially as distinct review passes; do not claim agents were invoked.
3. Produce a prioritized plan with evidence, acceptance criteria, risk, and focused validation for each proposed improvement.
4. Do not begin implementation until the user approves an improvement. Then use the Implementer role for one improvement at a time.
5. After each approved change, run the focused tests, perform a security review, request an independent Reviewer pass when available, repair verified defects, and repeat validation.
6. Stop after three unsuccessful improvement cycles or when the approved acceptance criteria pass.

## Assessment Areas

- Authentication, authorization, roles, and subscription entitlements
- API reliability, database use, data persistence, and background ingestion
- AI provider fallback, external dependencies, and observability
- Frontend build and API integration
- Automated tests, GitHub Actions, and deployment readiness
- Data provenance, privacy, secrets, and operational recovery

## Constraints

- Preserve existing functionality and the DuckDB/Parquet market-data architecture unless an approved change justifies otherwise.
- Do not modify production infrastructure, credentials, payment configurations, or live data without explicit approval.
- Do not invent market facts, provider behavior, or test evidence.
- Keep recommendations and changes scoped to the goal of 50 initial users; call out assumptions and future-scale trade-offs.

## Final Report

Report completed and approved changes, changed files, exact tests/checks and results, unresolved risks, and prioritized recommendations. Clearly separate findings from implemented work and unverified assumptions.
