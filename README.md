# AI Stock Research

An AI-powered platform for researching NSE-listed stocks — combining fundamental analysis, technical indicators, valuation models, and LLM-driven research agents into a single unified system.

## Features

- **Market data** — NSE and BSE end-of-day equity Bhavcopy ingestion, incremental candle upserts, and per-stock coverage tracking
- **Fundamentals** — ROE, ROCE, EPS Growth, Revenue CAGR, Debt/Equity, Free Cash Flow
- **Technicals** — RSI, MACD, ADX, ATR, trend/grade classification, support/resistance, momentum, and volume analysis
- **Chart lab** — 1/4/9/16 NSE symbol panels, daily/weekly/monthly aggregation, SMA 20/50/200, Bollinger Bands, RSI 14, replay, price levels, and CSV export
- **Valuation** — DCF, P/E, P/B, EV/EBITDA, PEG, intrinsic value models
- **Screening** — Rule-based stock screener with composable filters
- **Scoring** — Composite quality, growth, risk, and valuation scores
- **Portfolio** — Optimisation, allocation, backtesting, performance attribution
- **AI assistant** — Evidence-grounded research chat with watsonx, OpenAI-compatible provider support, and a deterministic local fallback
- **Usage audit** — PostgreSQL-first model/fallback request, token, latency, and optional cost records; local DuckDB audit fallback while PostgreSQL is unavailable
- **Login and user analytics** — IBM/Cloud Pak OIDC endpoints, consented masked-IP sessions, usage events, and admin analytics dashboard; gated on SSO/PostgreSQL configuration
- **Dashboard** — React/Vite research workstation with ranked tables, charts, filters, and exchange download controls
- **API** — FastAPI REST layer for programmatic access

## AI Configuration

The watsonx client reads `WATSONX_URL`, `WATSONX_PROJECT_ID`, `WATSONX_MODEL_ID`, and either `WATSONX_TOKEN` or `WATSONX_USERNAME` plus `WATSONX_API_KEY` from `.env`. For Cloud Pak for Data 5.0, username/API-key auth uses IBM's `ZenApiKey` scheme; no separate `/icp4d-api/v1/authorize` exchange is used. Never paste credentials into chat or commit them. `/api/chat/status` reports the selected provider/model and missing setting names without returning secret values. A configured status means settings are present; it does not prove the private endpoint is reachable.

IBM/Cloud Pak sign-in uses `AUTH_OIDC_DISCOVERY_URL`, `AUTH_OIDC_CLIENT_ID`, `AUTH_OIDC_CLIENT_SECRET`, `AUTH_OIDC_REDIRECT_URI`, `AUTH_ADMIN_EMAILS`, and a unique `SECRET_KEY`. The login gate is enabled only when these settings are complete and PostgreSQL is reachable. Until then, the app stays in guest mode. OIDC client credentials must be entered locally, not committed.

When provider credentials are absent, endpoint calls fail, or values are still templates, chat runs a local rule-based fallback; it is not an IBM model response. Stock analysis uses available technical data and a rule-based 30-week stage estimate; company fundamentals are not currently in the data store, so the fallback will not issue a buy call without them. The Usage tab records model errors and fallback calls separately. Configure `LLM_INPUT_COST_PER_1M_USD` and `LLM_OUTPUT_COST_PER_1M_USD` from your applicable account pricing to calculate cost; the app does not guess watsonx rates.

For data questions, the assistant retrieves market data internally and makes a separate model call to interpret the results. Stock overviews include available signals and a dated 150-session proxy for the 30-week trend; these are not a confirmed weekly Weinstein classification. The current market database has no verified company financial statements, valuation data, company profiles, or external research sources, so detailed fundamental sections and citations require connecting those sources first.

User activity analytics are opt-in. The app stores a masked IP prefix only for consented sessions, does not call an external GeoIP service, and restricts user/session reports to configured admin emails. `ANALYTICS_RETENTION_DAYS` controls auth/session/event pruning.

## Plans And Razorpay Billing

The app defines Discover (free), Edge, and Intelligence plans. Paid plans are attached to the signed-in IBM/Cloud Pak email; sign-in must be configured before checkout is available. Create monthly and annual plans in Razorpay and set their plan IDs, API credentials, and webhook secret in the backend environment. Set one-time amounts in paise; one-time access lasts 12 months. Never expose the Razorpay secret or webhook secret to the frontend.

Configure the Razorpay webhook URL as `https://<api-host>/api/billing/webhook` and subscribe to `order.paid`, `payment.refunded`, and subscription events including `subscription.authenticated`, `subscription.activated`, `subscription.charged`, `subscription.resumed`, `subscription.pending`, `subscription.halted`, `subscription.cancelled`, `subscription.paused`, and `subscription.completed`. Use Razorpay Test Mode and test keys before enabling Live Mode. The app verifies checkout signatures, checks payment/subscription state server-side, processes signed webhook events, and stores current plan entitlement in PostgreSQL.

Backend gates currently protect advanced screening (Edge), historical-pattern analysis (Edge), and AI chat/prediction endpoints (Intelligence). Features marked “Coming soon” in the plan comparison are not implemented or enforced yet. Watchlists are currently local browser state, not per-account storage, so the advertised watchlist counts are not enforced. Discover is the default plan; paid checkout is available only to authenticated OIDC users.

## Current Data And Access

Market history is end-of-day data, not a real-time feed. The existing verified NSE dataset ends on 18-Dec-2026; BSE history is available only after downloading it. Intraday/second/tick data, options/orderflow feeds, and provider billing rates require separate data or account access.

The Data Update view can select NSE, BSE, or both and combine NSE index universes. BSE uses its full equity archive and stores scrips as `BSE_<code>` to avoid mixing exchange prices. The 20-year preset requests that date range; it does not guarantee that each stock traded for that long or that every archive is available. Unavailable weekdays, including holidays and failed requests, are reported and remain retryable. The older NSE historical archive returned HTTP 503 in a local connectivity check.

The downloader inventories existing daily Parquet files, skips verified covered dates, rechecks the latest three sessions for revisions, and upserts changed candles. Full-exchange coverage cannot be inferred safely from existing files alone, so archives without a verified coverage record may need an initial download. Daily candles remain in `data/raw`; weekly output is derived separately in `data/weekly`. The SQLite ledger in `data/cache/market_ingestion.sqlite3` tracks archive coverage and each stock's first/last session, candle count, last check, last file modification, and latest insert/update counts. Inventoried file modification times reflect the filesystem, not the exchange's publication time; first/last dates do not guarantee gap-free history.

Stock screens use the cached common-stock universe derived from official NSE/BSE BhavCopy metadata to exclude ETFs, funds, debt securities, trusts, and other non-company instruments. Refresh the cache locally with `make refresh-stock-universe`; production refreshes it through the existing background worker. The cache is derived metadata, not a replacement for raw Parquet history. If the cache is unavailable, stock-only API routes return an error rather than showing unclassified instruments.

Start a download with automatic updates enabled to save the exchange and universe selection. While the API is running, it checks for a daily update after 19:00 India time and catches up from its recorded coverage after a restart. This is an in-process scheduler, not an operating-system service: the API and machine must be running, and the automatic job does not itself backfill all 20 years. Run a single API worker for scheduled updates. Review unavailable dates and retry them as needed.

PostgreSQL is the transactional store for multi-user identities, sessions, usage audit, and visitor analytics. Compose defines the PostgreSQL service; it must be running and configured before OIDC login and admin analytics are enabled. If it is unavailable in local development, usage audit falls back to `database/duckdb/audit.duckdb`. DuckDB remains the market research store.

## Project Structure

```
ai-stock-research/
├── src/
│   ├── core/          # Config, logging, exceptions, utils
│   ├── data/          # Collectors, loaders, cleaners, transformers
│   ├── database/      # Connection, repository, schema, migrations
│   ├── market/        # OHLCV, corporate actions, indices
│   ├── financials/    # Income statement, balance sheet, ratios
│   ├── technicals/    # Indicators, patterns, momentum
│   ├── valuation/     # DCF, PE, PB, EV/EBITDA
│   ├── screener/      # Filters, rules, engine
│   ├── scoring/       # Quality, growth, risk, overall
│   ├── portfolio/     # Optimizer, backtest, performance
│   ├── research/      # Annual reports, concalls, news
│   ├── ai/            # RAG, embeddings, LLM, agents, chains
│   ├── agents/        # Domain agents + CIO orchestrator
│   ├── api/           # FastAPI routers, schemas, services
│   └── dashboard/     # Streamlit pages, charts, components
├── data/
│   ├── raw/           # Downloaded OHLCV parquet files
│   ├── processed/     # Computed fundamentals parquet files
│   └── reports/       # Generated PDF/HTML reports
├── tests/
├── notebooks/
├── configs/
├── docs/
└── scripts/
```

## Quick Start

```bash
# 1. Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 2. Install dependencies
make install

# 3. Copy and configure environment
cp .env.example .env

# 4. Download stock data
make ingest SYMBOLS="RELIANCE TCS INFY HDFCBANK"

# 5. Run the dashboard
make run-dashboard

# 6. Run the API
make run-api
```

## Docker

```bash
make docker-up      # Start all services
make docker-logs    # Tail logs
make docker-down    # Stop all services
```

## Deploying the frontend to Vercel

Vercel hosts the React frontend. The FastAPI backend must run separately on a service that supports persistent storage and WebSockets: the API reads market data from local DuckDB/Parquet files and runs a long-lived market update task, which are not durable or continuously available in Vercel Functions.

Import the repository into Vercel with the repository root as the project root. `vercel.json` builds `frontend/` and configures SPA route fallback. Add `wealthsignal.in` under the Vercel project's **Settings → Domains**, then copy the exact DNS records Vercel displays into your registrar. Add `www.wealthsignal.in` too if desired and redirect it to the chosen canonical host. Preserve existing MX and verification records.

The API needs a separate always-on Python web service with WebSocket support. For example, on Render use build command `pip install -r requirements.txt`, start command `uvicorn src.api.main:app --host 0.0.0.0 --port $PORT --workers 1`, and health check `/api/health`. Keep a single service instance and worker because the scheduler is in-process and DuckDB is a local file database. `docker-compose.yml` currently refers to a Dockerfile that is not present; use the native Python runtime unless a Dockerfile is added.

Attach a persistent disk mounted at `/var/data`. Configure the following backend environment variables so all local market and fallback files survive redeploys:

```text
RAW_DATA_DIR=/var/data/raw
DUCKDB_PATH=/var/data/quant.db
AUDIT_DUCKDB_PATH=/var/data/audit.duckdb
MARKET_INGESTION_LEDGER_PATH=/var/data/cache/market_ingestion.sqlite3
STOCK_UNIVERSE_CACHE_PATH=/var/data/cache/stock_universe.json
```

Copy existing `data/raw` Parquet files and `database/duckdb/quant.db` onto the disk, or run the ingestion/build process to populate it. These files are local/ignored and are not uploaded by a normal Git deployment. Keep regular backups. A new Render disk starts empty.

Set the Vercel Production environment variable `VITE_API_BASE_URL` to `https://api.wealthsignal.in/api`, then redeploy the frontend. Add `api.wealthsignal.in` as a custom domain to the API service and use the DNS target shown by that host.

On the backend host, configure `APP_ENV=production`, `DEBUG=false`, a unique `SECRET_KEY`, and `AUTH_FRONTEND_URL` to the exact frontend origin (for example `https://wealthsignal.in`). If enabling login, set the OIDC callback to `https://api.wealthsignal.in/api/auth/callback` and configure PostgreSQL and the provider credentials. The API uses the frontend origin for credentialed CORS and secure session cookies. Keep all secrets in the hosting provider's secret environment settings, never in Vercel's frontend variables or Git. The backend host must accept WebSocket connections for `/ws/chat`. Use HTTPS on both hosts; if cross-site cookies are restricted, keep the frontend and API on subdomains of `wealthsignal.in` and use the apex domain as the canonical frontend origin.

## Development

### Copilot product-improvement workflow

Use the **Experience Improver** agent for a competitor-informed product and UI/UX improvement cycle. It delegates public-source research to **Competitive Researcher**, prioritizes opportunities against the code that actually exists, implements a bounded change, and runs tests/review. Run `/competitive-product-improvement` to start that workflow. Custom agents run when invoked or delegated; they do not run continuously in the background. See `.github/agents/` and `.github/prompts/` for the role definitions and prompt.

```bash
make test           # Run test suite
make test-cov       # Tests with coverage report
make lint           # Ruff linting
make format         # Ruff formatting
make type-check     # mypy
```

## License

MIT
