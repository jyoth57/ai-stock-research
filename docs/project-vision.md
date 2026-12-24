# MarketLens AI Project Vision

Updated: 2026-12-20

## Product Goal

Build an Indian-equity research workstation where deterministic, testable analytics are the source of market facts and AI is a bounded assistant for querying and explaining those facts. The product is a research tool, not an order-execution system or investment-advice service.

## Product Principles

- Prices, indicators, rankings, and risk calculations come from code and versioned data, not LLM-generated numbers.
- Every displayed result should be traceable to an as-of date and source.
- Unavailable market data is shown as unavailable rather than fabricated.
- External model calls, data entitlements, and user analytics are explicit and auditable.
- Personal data collection requires user notice and consent, with restricted admin access and a retention policy.

## Current Implementation

- NSE UDiFF final Bhavcopy ZIP ingestion for daily EQ candles; source data is merged by symbol/date and DuckDB ingestion removes duplicate rows.
- Active DuckDB research database has 1,368,921 unique OHLCV candles through 18-Dec-2026, 2,906 equity signals, and 2,411 technical snapshots.
- React chart lab supports up to 16 selected symbols, daily/weekly/monthly views, SMA 20/50/200, Bollinger Bands, RSI 14, historical replay, manual horizontal levels, and CSV export.
- Screeners cover current momentum, volume spikes, breakouts, large daily moves, technical scans, and sector summaries.
- Chat has a watsonx client and token/cost instrumentation. Cloud Pak for Data 5.0 username/API-key authentication uses a ZenApiKey header, and the client strips copied `/icp4d-api/v1/authorize` or `/openapi/v1/authorize` suffixes from the host base. The previous live inference attempt returned 502 before this auth correction; successful IBM inference still needs verification with a rotated key because the displayed key was exposed. The rule-based fallback handles period-based movers, ticker analysis, RSI/relative strength, and 30-week stage estimates while explicitly marking unavailable fundamentals.
- Usage records are stored in PostgreSQL when available, with a separate DuckDB audit fallback for local development. Token counts are provider-reported when available and estimated only when the provider omits them. Cost is shown only when explicit input/output rates are configured.
- IBM/Cloud Pak OIDC login, signed sessions, consent capture, masked-IP handling, admin-only analytics routes, and a login screen are implemented. They remain disabled until OIDC settings and PostgreSQL are configured.
- Admin analytics reports users, sessions, consented top views, and average session duration. A minute heartbeat updates session duration only for consented users.

## Target Architecture

- PostgreSQL: user identities, OIDC mapping, sessions, consent, login events, model usage, and web-usage events.
- DuckDB: local analytical OHLCV, features, signal snapshots, and research queries.
- Parquet: durable source/history interchange and reproducible research inputs.
- FastAPI: authenticated data/query APIs and bounded AI provider routing.
- React: screeners, multi-chart workspace, AI assistant, and admin usage/analytics views.
- NSE/licensed provider adapters: source-specific market data with freshness, entitlement, and validation metadata.

## Login And Analytics Policy

Sign-in uses IBM/Cloud Pak OIDC when configured. Visitor analytics are opt-in, admin-only, and stored in PostgreSQL. The approved privacy default is a masked IP prefix, no third-party GeoIP lookup, and no precise location collection. Session duration is derived from session timestamps and a consented heartbeat. `ANALYTICS_RETENTION_DAYS` controls cleanup of old auth/session/event records. OIDC discovery URL/client credentials, admin emails, a strong session secret, and PostgreSQL must be set before enabling this in a deployment.

## External Requirements And Known Gaps

- Real watsonx use requires a valid, reachable endpoint, project, model ID, and token or username/API-key pair in local environment configuration. The corrected host resolves, but live inference has not yet been verified after the ZenApiKey/auth-path fix; rotate the exposed key before the next provider call. Pricing rates are account-specific and are not inferred.
- IBM/Cloud Pak OIDC requires a discovery URL, client ID, client secret, redirect URI, and an admin email allow-list.
- PostgreSQL must be running before multi-user authentication and visitor analytics can be enabled. The local Docker engine was unavailable during the current development session, so PostgreSQL-backed writes have not been tested against a live server; SQLite test mode covers the repository logic.
- Real-time, intraday, sub-minute, tick, options, footprint, TPO, crypto, bond, and yield-curve features require appropriate licensed providers and feed contracts.
- The current NSE data is end-of-day; the latest verified session is 18-Dec-2026.

## Next Milestones

1. Configure and verify the user's watsonx endpoint/model and account-specific token pricing.
2. Configure OIDC/PostgreSQL and verify a real IBM/Cloud Pak login callback.
3. Configure exact watsonx model pricing and verify provider-reported tokens/cost against the account.
4. Add provider-backed alerts and entitlement checks.
5. Integrate licensed intraday/options/orderflow data before building features that depend on those feeds.
6. Add database migrations, automated live-PostgreSQL/OIDC tests, and deployment hardening.