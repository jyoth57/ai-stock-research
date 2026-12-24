---
name: Competitive Product Improvement
description: "Benchmark WealthSignal against current investing and equity-research products, then implement and validate the highest-value original product or UI improvement."
argument-hint: "Optional audience, workflow, competitor set, or area to prioritize"
agent: "Experience Improver"
---

Run one bounded WealthSignal product-improvement cycle.

1. Inspect current product behavior and relevant code before proposing changes.
2. Research current public competitor experiences using first-party sources and cite URLs plus the date checked. Use a representative sample, not a claim of exhaustive coverage. Mark inaccessible or unverified details clearly.
3. Compare competitor workflows with WealthSignal's implemented capabilities and available data. Do not equate roadmap items with working features.
4. Rank product/UI opportunities by user value, evidence, differentiation, effort, and risk. Present the strongest opportunity and acceptance criteria in a concise progress update.
5. Implement the highest-value safe improvement in this repository. Favor an original, focused slice over a broad redesign.
6. Add/update tests, run relevant checks, request the Reviewer and Testing agents when delegation is available, and correct verified issues.
7. Stop after three unsuccessful implementation/validation cycles or when acceptance criteria pass. Do not deploy or touch production infrastructure, credentials, payment settings, or live data.

Respect `.github/copilot-instructions.md` and the Experience Improver agent's financial-data, provenance, accessibility, licensing, and security constraints. Report source links, changed files, actual checks, and remaining risks.
