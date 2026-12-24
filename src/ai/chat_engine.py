"""
chat_engine.py
--------------
AI-powered chat engine using DeepSeek (or any OpenAI-compatible LLM).

Flow
----
  User question
      │
      ▼  Step 1 — Router
  Is this a data question or a concept question?
      │                        │
      ▼                        ▼
  Step 2 — SQL Gen        Direct answer
  LLM writes DuckDB SQL
      │
      ▼  Step 3 — Execute
  DuckDB runs the SQL → DataFrame
      │
      ▼  Step 4 — Answer
  LLM formats the result in plain English + markdown table hint

The LLM has access to the DuckDB schema (ohlcv + signals tables) and
a snapshot of today's market summary as context.
"""

from __future__ import annotations

import json
import logging
import re
from difflib import get_close_matches
from typing import Any

import pandas as pd

from src.ai.llm.client import LLMClient
from src.database.duckdb_store import get_store

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema description injected into every prompt
# ---------------------------------------------------------------------------

DB_SCHEMA = """
You have access to a DuckDB database with these core tables and view:

TABLE: ohlcv
  symbol   TEXT     -- NSE symbol
  date     DATE     -- trading date
  open, high, low, close  DOUBLE   -- prices in INR
  volume   BIGINT

TABLE: signals   (one row per stock, latest session, Python-scored)
  symbol              TEXT
  sector              TEXT     -- e.g. 'IT', 'Banking', 'Defence', 'Other'
  last_close          DOUBLE
  pct_1d              DOUBLE   -- 1-session % change
  pct_5d              DOUBLE   -- 5-session % change
  pct_20d             DOUBLE   -- 20-session % change
  volume_ratio        DOUBLE   -- today vol / 20d avg vol
  volume_spike        BOOLEAN  -- volume_ratio >= 2
  breakout            BOOLEAN  -- close > prior 20d high
  above_50dma         BOOLEAN  -- price > 50-day MA
  near_52w_high       BOOLEAN  -- within 5% of 52-week high
  big_mover           BOOLEAN  -- |pct_1d| >= 8%
  rsi_14              DOUBLE   -- RSI (14-period)
  green_days_5        INTEGER  -- green candles in last 5 sessions
  gap_pct             DOUBLE   -- today's gap % vs prior close
  breakout_age        INTEGER  -- 0=today, 1=yesterday, 2=2d ago, 99=no recent breakout
  pct_above_50dma     DOUBLE   -- % above/below 50-day MA (negative = below)
  pct_from_52w_high   DOUBLE   -- % below 52-week high
  range_position      DOUBLE   -- position in 52w range (0=low, 100=high)
  atr_pct             DOUBLE   -- 5-day avg true range as % of price (volatility)

  -- 4 Python-computed scores (0-100 each):
  momentum_score      DOUBLE   -- current trend strength (high = strong)
                               --   typical range: 0-78. p75=34, p90=44, max=78
  continuation_prob   DOUBLE   -- empirical prob of >=4% gain next 5 sessions
                               --   typical range: 0-60. p75=18, anything >25 is high
  exhaustion_score    DOUBLE   -- overextension risk (high = likely to reverse)
                               --   typical range: 0-100. p75=12; >30 means overextended
  risk_score          DOUBLE   -- downside risk: liquidity, volatility, gap risk
                               --   typical range: 0-68. p25=20; <25 means low risk
  reward_risk_ratio   DOUBLE   -- continuation_prob / downside_prob (higher = better)
  final_score         DOUBLE   -- composite 0-100 ranking score
  trade_category      TEXT     -- 'High Conviction' / 'Momentum' / 'Early Breakout' /
                               --   'Pullback Candidate' / 'High Risk / High Reward' / 'Watchlist'
  asset_type          TEXT     -- always 'Equity' (ETFs are excluded from this table)

IMPORTANT THRESHOLDS (use these, not guesses):
  High momentum:      momentum_score >= 40    (top 25%)
  Very high momentum: momentum_score >= 50    (top 10%)
  High cont. prob:    continuation_prob >= 25
  Low exhaustion:     exhaustion_score <= 20
  Low risk:           risk_score <= 30
  Fresh breakout:     breakout_age <= 2       (0=today, 1=yesterday, 2=2d ago)
  Volume spike:       volume_ratio >= 2

TABLE: sector_map
  symbol TEXT
  sector TEXT

VIEW: extended_signals
    Latest deterministic technical indicators joined to signals, including
    trend_classification, technical_grade, RSI, MACD, ADX, ATR, entry/stop/targets.

DATA LIMITS
    There are no verified financial statements or valuation tables connected.
    Do not invent ROE, debt, revenue growth, earnings, fair value, or fundamentals.
    There is no native Weinstein-stage column; use 30-week trend evidence only if
    the query provides sufficient OHLCV history, otherwise say stage is uncertain.

Use signals for current metrics. Use ohlcv for historical analysis.
DuckDB SQL syntax. Dates: DATE '2026-04-16'.
"""

# ---------------------------------------------------------------------------
# System prompt
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = f"""You are QuantAI, an Indian-equity research assistant. A separate application step
executes your SQL and then asks you to interpret the actual returned data.

DATABASE SCHEMA (DuckDB):
{DB_SCHEMA}

DUCKDB DATE SYNTAX (use exactly):
  date + INTERVAL 5 DAY          -- add 5 days
  date - INTERVAL 5 DAY          -- subtract 5 days
  DATE_DIFF('day', date1, date2)  -- difference in days
  STRFTIME(date, '%Y-%m')         -- format date
  DATE_TRUNC('month', date)       -- truncate to month
  CAST('2026-07-01' AS DATE)      -- literal date
  LAG(close, 5) OVER (PARTITION BY symbol ORDER BY date)  -- 5-row lag

TASK:
- For a data question, produce exactly one read-only DuckDB SELECT query in a ```sql block.
- Do not include an explanation, summary, recommendation, or other prose with the query.
- For greetings or general concepts that need no market data, answer naturally without SQL.
- Use only tables and columns listed in the schema. Never invent fundamental fields.
- Return enough columns to answer the user (usually symbol, price/date, relevant metrics, and risk).
- For individual stock analyses, use that exact ticker and include available current technical metrics.
- If a user asks for an investment recommendation, gather the evidence; the next step will provide
    an evidence-based research view, not personalized financial advice.

STRICT RULES:
1. Never print SQL outside the single fenced SQL block for data questions.
2. Never claim a query returned data before it has executed.
3. Use signals for current metrics and ohlcv for historical analysis.
4. Limit broad scans to 30 rows; individual symbol queries may return one row.
5. For historical periods, use LAG/LEAD over ohlcv trading rows.
6. Do not output chain-of-thought or hidden reasoning.
"""

ANSWER_SYSTEM_PROMPT = """You are QuantAI, an Indian-equity research assistant. Answer the user's question directly
using only the supplied query results and context. The SQL has already been executed; never output
SQL, code, JSON, or implementation details.

For a broad stock overview, write a readable research note for a non-specialist. Start with the
stock name or ticker, the latest market-data date, and a short direct assessment. Then use short
sections for the positive evidence, risks, trend stage if supplied, missing fundamentals/valuation,
and what to investigate next. Explain the significance of the strongest few figures in plain
language rather than enumerating every indicator. Prefer short paragraphs and a few bullets; avoid
large tables, repeated conclusions, jargon, and long lists of scores. Use actual blank lines between
Markdown headings, paragraphs, and lists. Include more detail when the question specifically asks
for it, but do not add sections whose evidence is unavailable.
Balance positive and negative evidence, and distinguish what is known from what needs checking.
Tailor depth and sections to the question; for a follow-up, answer it directly instead of repeating
the entire overview. Use prior conversation only to resolve context, never as evidence of market facts.
Explain that a stage estimate is based on 150 trading sessions (roughly 30 weeks, not 3 months),
and is a proxy rather than a confirmed weekly classification.
State that fundamentals and valuation are unavailable if no verified financial fields are supplied.
For a buy question give a cautious, non-personalized research stance, explain missing evidence,
and distinguish a watchlist candidate from a buy decision.

Do not invent prices, metrics, company descriptions, news, sources, images, or facts. Never imply
that data is current beyond the supplied date. Do not infer a trend from a single session's volume
or ATR, invent comparisons or targets, or label an unverified sector as a peer group. RSI indicates
momentum and possible overextension, not a guaranteed reversal. Internal scores and probabilities
are screening estimates, not predictions, expected returns, or independently verified facts.
Use clear Markdown, avoid code and implementation details, and suggest one relevant follow-up question.
If evidence is insufficient, explain exactly what is missing rather than filling gaps with guesses.
"""

# ---------------------------------------------------------------------------
# Chat engine
# ---------------------------------------------------------------------------

class ChatEngine:
    def __init__(self) -> None:
        self._llm = LLMClient()
        self._store = get_store()

    def _market_summary(self) -> str:
        """One-line market context injected into every message."""
        try:
            df = self._store.get_signals()
            adv = int((df["pct_1d"] > 0).sum())
            dec = int((df["pct_1d"] < 0).sum())
            spikes = int(df["volume_spike"].sum())
            breaks = int(df["breakout"].sum())
            return (
                f"[Today's market: {len(df):,} stocks scanned | "
                f"Advancing: {adv} | Declining: {dec} | "
                f"Volume spikes: {spikes} | Breakouts: {breaks}]"
            )
        except Exception:
            return "[Market data available in DuckDB]"

    def _extract_sql(self, text: str) -> str | None:
        """Extract the first SQL block from an LLM response."""
        m = re.search(r"```sql\s*(.*?)```", text, re.DOTALL | re.IGNORECASE)
        if m:
            return m.group(1).strip()
        # fallback: look for SELECT without fences
        m = re.search(r"(SELECT\s+.+?;)", text, re.DOTALL | re.IGNORECASE)
        return m.group(1).strip() if m else None

    def _run_sql(self, sql: str) -> tuple[pd.DataFrame, str | None]:
        """Execute SQL against DuckDB. Returns (df, error_message)."""
        try:
            df = self._store.execute_sql(sql)
            return df, None
        except Exception as exc:
            return pd.DataFrame(), str(exc)

    def _normalize_symbol_filters(self, sql: str) -> tuple[str, list[tuple[str, str]]]:
        """Correct close ticker spellings only inside symbol equality filters."""
        symbols = self._store.get_symbols()
        symbol_set = {symbol.upper() for symbol in symbols}
        aliases = {"FORCEMOTOR": "FORCEMOT", "FORCEMOTORS": "FORCEMOT"}
        corrections: list[tuple[str, str]] = []

        def replace_symbol(match: re.Match[str]) -> str:
            requested = match.group(3).strip().upper()
            if requested in symbol_set:
                return match.group(0)
            candidate = aliases.get(requested)
            if candidate not in symbol_set:
                possible = get_close_matches(requested, list(symbol_set), n=1, cutoff=0.88)
                candidate = possible[0] if possible else None
            if not candidate:
                return match.group(0)
            corrections.append((requested, candidate))
            return f"{match.group(1)}{match.group(2)}{candidate}{match.group(2)}"

        pattern = re.compile(r"(\bsymbol\s*=\s*)(['\"])([^'\"]+)\2", re.IGNORECASE)
        return pattern.sub(replace_symbol, sql), corrections

    def _df_to_chart_spec(self, df: pd.DataFrame, question: str) -> list[dict]:
        """Generate a simple chart spec from the result DataFrame."""
        charts = []
        # If there's a symbol column + one numeric column, make a bar chart
        if "symbol" in df.columns:
            if df["symbol"].nunique() < 2 or df["symbol"].duplicated().any():
                return []
            num_cols = [c for c in df.columns if df[c].dtype in ("float64", "int64") and c != "symbol"]
            if num_cols:
                val_col = num_cols[0]
                data = [
                    {"name": str(row["symbol"]), "value": round(float(row[val_col]), 2)}
                    for _, row in df.head(20).iterrows()
                ]
                charts.append({
                    "type": "bar",
                    "title": f"{val_col} by stock",
                    "data": data,
                })
        return charts

    def _momentum_screen_fallback(self, question: str) -> dict[str, Any]:
        """Direct SQL screen used when the LLM refuses to answer."""
        sql = """
SELECT symbol, sector, last_close,
       momentum_score, continuation_prob, exhaustion_score, risk_score,
       pct_1d, pct_5d, volume_ratio, breakout_age, rsi_14
FROM signals
WHERE momentum_score >= 40
  AND continuation_prob >= 20
  AND exhaustion_score <= 25
  AND risk_score <= 40
ORDER BY continuation_prob DESC, momentum_score DESC
LIMIT 30
"""
        result_df, _ = self._run_sql(sql.strip())
        answer = (
            f"**Top {len(result_df)} risk-adjusted momentum candidates** — "
            f"high continuation probability, low exhaustion, low risk.\n\n"
            f"Sorted by empirical continuation probability (% of historical similar setups that gained ≥4%)."
        )
        charts = self._df_to_chart_spec(result_df, question)
        return {"answer": answer, "data": result_df.to_dict(orient="records"),
                "charts": charts, "sql": sql.strip()}

    def _reframe(self, question: str) -> str:
        """Reframe prediction-style questions as data screening requests."""
        triggers = ["will go up", "will rise", "will gain", "likely to move", "likely to go",
                    "possible stocks", "probability of", "predict", "forecast"]
        prefix = ("Screen for stocks with the strongest momentum signals today: high momentum_score, "
                  "volume_spike=true, breakout=true, above_50dma=true. Rank by momentum_score DESC. "
                  "Original request: ")
        q_lower = question.lower()
        if any(t in q_lower for t in triggers):
            return prefix + question
        return question

    def ask(
        self,
        question: str,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        """
        Process a user question. Returns:
          { "answer": str, "data": list[dict], "charts": list[dict], "sql": str|None }
                Data questions use separate planning and interpretation calls.
        """
        try:
            return self._ask_inner(question, history)
        except Exception as exc:
            log.exception("ChatEngine.ask() unhandled error")
            return {"answer": f"⚠️ Internal error: {exc}", "data": [], "charts": [], "sql": None}

    def _ask_inner(
        self,
        question: str,
        history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        history = history or []

        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        for turn in history[-4:]:
            messages.append({"role": turn["role"], "content": turn["content"]})

        reframed = self._reframe(question)
        messages.append({
            "role": "user",
            "content": f"{self._market_summary()}\n\nScreening request: {reframed}",
        })

        log.info("ChatEngine: planning query — %s", question[:80])
        try:
            llm_reply, usage = self._llm.chat_with_usage(messages, temperature=0.0)
        except Exception as exc:
            return {"answer": f"⚠️ LLM error: {exc}", "data": [], "charts": [], "sql": None}

        sql = self._extract_sql(llm_reply)
        if not sql:
            answer = _clean_model_answer(llm_reply)
            return {"answer": answer or "I couldn't form a useful answer. Try naming an NSE ticker or metric.",
                    "data": [], "charts": [], "sql": None, "usage": usage}

        sql, symbol_corrections = self._normalize_symbol_filters(sql)
        result_df, query_error = self._run_sql(sql)
        log.info("Internal research query returned %d rows (error=%s)", len(result_df), bool(query_error))

        if query_error:
            repair_messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "assistant", "content": llm_reply},
                {"role": "user", "content": (
                    f"User request: {question}\nThe internal query failed with: {query_error}\n"
                    "Return only a corrected read-only DuckDB SELECT query in a sql code block."
                )},
            ]
            try:
                repaired_reply, repair_usage = self._llm.chat_with_usage(repair_messages, temperature=0.0)
                usage = _combine_usage(usage, repair_usage)
                repaired_sql = self._extract_sql(repaired_reply)
                if repaired_sql:
                    repaired_sql, repaired_corrections = self._normalize_symbol_filters(repaired_sql)
                    repaired_df, query_error = self._run_sql(repaired_sql)
                    if not query_error:
                        sql, result_df = repaired_sql, repaired_df
                        symbol_corrections.extend(repaired_corrections)
            except Exception as exc:
                log.warning("Internal query repair failed: %s", type(exc).__name__)

        if query_error:
            return {
                "answer": "I couldn't retrieve the requested market data. Check the ticker or narrow the request and try again.",
                "data": [], "charts": [], "sql": None, "usage": usage,
            }
        if result_df.empty:
            return {
                "answer": "I checked the available market data, but no rows matched this request. Try a different ticker, period, or threshold.",
                "data": [], "charts": [], "sql": None, "usage": usage,
            }

        records = json.loads(result_df.head(30).to_json(orient="records", date_format="iso"))
        stage_context = None
        signal_context = None
        market_as_of = records[0].get("date") or records[0].get("as_of")
        symbols = list(dict.fromkeys(str(row.get("symbol", "")) for row in records if row.get("symbol")))
        is_stock_overview = len(symbols) == 1 and any(term in question.lower() for term in (
            "stock", "about", "analy", "review", "stage", "weinstein", "buy", "fundamental",
        ))
        if is_stock_overview:
            symbol = symbols[0]
            try:
                if hasattr(self._store, "get_signal_row"):
                    signal_context = self._store.get_signal_row(symbol)
                if hasattr(self._store, "get_ohlcv"):
                    from src.technicals.weinstein import estimate_weinstein_stage
                    candles = self._store.get_ohlcv(symbol)
                    stage_context = estimate_weinstein_stage(candles)
                    if not candles.empty and "Date" in candles:
                        market_as_of = str(candles["Date"].iloc[-1])
            except Exception:
                log.exception("Could not load additional stock context for %s", symbol)

        corrections_text = ", ".join(f"{old} → {new}" for old, new in symbol_corrections)
        context_records = records
        if is_stock_overview and not any(term in question.lower() for term in (
            "score", "probability", "reward", "risk ratio", "atr", "all metrics", "volume trend",
        )):
            overview_fields = {
                "symbol", "date", "last_close", "pct_1d", "pct_5d", "pct_20d", "rsi_14",
                "volume_ratio", "above_50dma", "pct_above_50dma", "near_52w_high",
                "pct_from_52w_high", "breakout",
            }
            context_records = [{key: value for key, value in records[0].items() if key in overview_fields}]
            if signal_context:
                signal_context = {key: value for key, value in signal_context.items() if key in overview_fields}

        result_context = {
            "user_question": question,
            "market_as_of": str(market_as_of or "unknown"),
            "ticker_resolution": corrections_text or None,
            "fundamental_data_available": False,
            "recent_conversation_for_context_only": history[-4:],
            "latest_technical_signals": signal_context,
            "technical_stage_estimate": stage_context,
            "evidence_notes": (
                "volume_ratio compares the latest session only with its recent average; "
                "a 150-session moving average represents roughly 30 weeks of trading."
            ),
            "query_results": context_records,
        }
        answer_messages = [
            {"role": "system", "content": ANSWER_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(result_context, ensure_ascii=False, default=str)},
        ]
        try:
            answer_text, answer_usage = self._llm.chat_with_usage(answer_messages, temperature=0.1)
            usage = _combine_usage(usage, answer_usage)
            answer = _clean_model_answer(answer_text) or _local_result_summary(records)
        except Exception as exc:
            log.warning("Result interpretation failed: %s", type(exc).__name__)
            answer = _local_result_summary(records)

        if corrections_text:
            answer = f"Ticker matched to {corrections_text}.\n\n{answer}"
        charts = self._df_to_chart_spec(result_df, question)
        return {"answer": answer, "data": records, "charts": charts, "sql": None, "usage": usage}


def _combine_usage(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    combined = dict(first)
    for key in ("input_tokens", "output_tokens", "total_tokens"):
        combined[key] = int(first.get(key, 0) or 0) + int(second.get(key, 0) or 0)
    for key in ("input_cost_usd", "output_cost_usd", "total_cost_usd"):
        combined[key] = first.get(key) + second.get(key) if first.get(key) is not None and second.get(key) is not None else None
    combined["usage_source"] = "estimated" if "estimated" in (first.get("usage_source"), second.get("usage_source")) else "provider"
    combined["cost_status"] = "configured" if combined["total_cost_usd"] is not None else "rate_not_configured"
    return combined


def _clean_model_answer(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"(?im)^\s*(?:sql|query)\s*:\s*.*$", "", text)
    text = text.strip()
    if re.match(r"(?is)^\s*(select|with)\b", text):
        return ""
    return re.sub(r"\n{3,}", "\n\n", text)


def _local_result_summary(records: list[dict[str, Any]]) -> str:
    if not records:
        return "The query returned no matching rows."
    if len(records) == 1:
        row = records[0]
        symbol = row.get("symbol", "The selected stock")
        close = row.get("last_close", row.get("price"))
        close_text = f"₹{float(close):,.2f}" if close is not None else "price unavailable"
        parts = [f"{symbol} is at {close_text} in the latest available data."]
        for field, label, suffix in (
            ("pct_1d", "1-day move", "%"),
            ("pct_20d", "20-day move", "%"),
            ("rsi_14", "RSI(14)", ""),
            ("momentum_score", "momentum score", "/100"),
        ):
            value = row.get(field)
            if value is not None:
                parts.append(f"{label}: {float(value):.1f}{suffix}.")
        if row.get("stage"):
            parts.append(f"Stage estimate: {row['stage']}. {row.get('evidence', '')}")
        parts.append("Fundamentals are unavailable in the connected dataset; this is not a buy recommendation.")
        return " ".join(parts)
    symbols = ", ".join(str(row.get("symbol")) for row in records[:5] if row.get("symbol"))
    suffix = f" Leading rows: {symbols}." if symbols else ""
    return f"The query returned {len(records)} matching rows.{suffix} See the attached results table for the evidence."


# Module-level singleton
_engine: ChatEngine | None = None


def get_engine() -> ChatEngine:
    global _engine
    if _engine is None:
        _engine = ChatEngine()
    return _engine
