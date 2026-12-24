"""chat router — DeepSeek-powered Text-to-SQL AI over NSE DuckDB data"""
from __future__ import annotations
import logging
import re
import time
from difflib import get_close_matches
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from src.api.dependencies.entitlements import require_plan
from src.api.serialization import json_safe
from src.api.services.stock_filter import only_stocks, stock_symbols
from src.ai.usage_store import get_usage, record_usage
from src.core.settings import settings
from src.technicals.weinstein import estimate_weinstein_stage

log = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])
_MODEL_RUNTIME_ERROR: str | None = None


def _configured(value: str | None) -> bool:
    if not value:
        return False
    normalized = value.strip().casefold()
    return bool(normalized) and not any(
        marker in normalized for marker in ("<", ">", "your-", "your_", "...")
    )


class ChatRequest(BaseModel):
    question: str
    history:  list[dict] = []


def _llm_available() -> bool:
    return bool(
        (settings.llm_provider == "watsonx"
         and _configured(settings.watsonx_url)
         and _configured(settings.watsonx_project_id)
         and (_configured(settings.watsonx_token)
              or (_configured(settings.watsonx_username) and _configured(settings.watsonx_api_key))))
        or (settings.llm_provider == "deepseek" and _configured(settings.deepseek_api_key))
        or (settings.llm_provider == "openai"   and _configured(settings.openai_api_key))
        or (settings.llm_provider == "ollama")
    )


@router.post("", dependencies=[Depends(require_plan("intelligence"))])
def chat(req: ChatRequest):
    global _MODEL_RUNTIME_ERROR
    started_at = time.perf_counter()
    question = req.question.casefold()
    contextual_question = req.question
    single_stock_analysis = any(term in question for term in (
        "technical analysis", "fundamental analysis", "buy or no buy", "which stage", "weinstein stage",
    ))
    if single_stock_analysis:
        from src.database.duckdb_store import get_store
        symbols = sorted(set(get_store().get_symbols()) & stock_symbols())
        if _resolve_symbol(req.question, symbols) is None:
            for turn in reversed(req.history[-4:]):
                if turn.get("role") == "user":
                    previous_symbol = _resolve_symbol(str(turn.get("content", "")), symbols)
                    if previous_symbol:
                        contextual_question = f"{req.question} (NSE ticker: {previous_symbol})"
                        break
        if _resolve_symbol(contextual_question, symbols) is None:
            result = _rule_based(req.question)
            usage = {
                "provider": "rules", "model": "ticker-clarification",
                "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
                "input_cost_usd": 0.0, "output_cost_usd": 0.0, "total_cost_usd": 0.0,
                "usage_source": "not_applicable", "cost_status": "no_model_call",
            }
            _record_usage(usage, "clarification", started_at)
            result["usage"] = usage
            return _chat_response(result)

    # ── LLM path ──────────────────────────────────────────────────────────
    if _llm_available():
        try:
            from src.ai.chat_engine import get_engine
            result = get_engine().ask(contextual_question, req.history)
            answer = str(result.get("answer", ""))
            if answer.startswith(("⚠️ LLM error:", "⚠️ Internal error:")):
                _MODEL_RUNTIME_ERROR = _provider_error_code(answer)
                fallback = _rule_based(contextual_question)
                fallback["answer"] = (
                    f"watsonx request failed ({_MODEL_RUNTIME_ERROR}): {_provider_error_hint(_MODEL_RUNTIME_ERROR)} "
                    "Showing deterministic local analysis instead.\n\n"
                    f"{fallback['answer']}"
                )
                usage = _empty_usage()
                _record_usage(usage, "model_error_fallback", started_at)
                fallback["usage"] = usage
                return _chat_response(fallback)
            _MODEL_RUNTIME_ERROR = None
            usage = result.pop("usage", None) or _empty_usage()
            status = "error" if str(result.get("answer", "")).startswith("⚠️") else "success"
            _record_usage(usage, status, started_at)
            result["usage"] = usage
            return _chat_response(result)
        except Exception as exc:
            _MODEL_RUNTIME_ERROR = _provider_error_code(str(exc))
            log.error("LLM chat failed: %s", exc)
            _record_usage(_empty_usage(), "error", started_at)
            fallback = _rule_based(contextual_question)
            fallback["answer"] = (
                f"watsonx request failed ({_MODEL_RUNTIME_ERROR}): {_provider_error_hint(_MODEL_RUNTIME_ERROR)} "
                "Showing deterministic local analysis instead.\n\n"
                f"{fallback['answer']}"
            )
            return {
                **_chat_response(fallback),
                "usage": _empty_usage(),
            }

    # ── Fallback: rule-based when no API key is configured ────────────────
    log.warning("No LLM API key configured — using rule-based fallback")
    result = _rule_based(contextual_question)
    usage = {
        "provider": "rules", "model": "local-fallback",
        "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
        "input_cost_usd": 0.0, "output_cost_usd": 0.0, "total_cost_usd": 0.0,
        "usage_source": "not_applicable", "cost_status": "no_model_call",
    }
    _record_usage(usage, "fallback", started_at)
    result["usage"] = usage
    return _chat_response(result)


def _chat_response(result: dict) -> dict:
    return json_safe({key: value for key, value in result.items() if key != "sql"})


@router.get("/usage")
def chat_usage(
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(100, ge=1, le=500),
):
    result = get_usage(days=days, limit=limit)
    result["pricing_configured"] = (
        settings.llm_input_cost_per_1m_usd is not None
        and settings.llm_output_cost_per_1m_usd is not None
    )
    result["watsonx_model"] = settings.watsonx_model
    return json_safe(result)


@router.get("/status")
def chat_status():
    provider = settings.llm_provider
    model = {
        "watsonx": settings.watsonx_model,
        "deepseek": settings.deepseek_model,
        "openai": settings.openai_model,
        "ollama": settings.ollama_model,
    }.get(provider, "unknown")
    configured = _llm_available()
    missing: list[str] = []
    if provider == "watsonx":
        if not _configured(settings.watsonx_url):
            missing.append("WATSONX_URL")
        if not _configured(settings.watsonx_project_id):
            missing.append("WATSONX_PROJECT_ID")
        if not _configured(settings.watsonx_token) and not _configured(settings.watsonx_username):
            missing.append("WATSONX_USERNAME or WATSONX_TOKEN")
        if not _configured(settings.watsonx_token) and not _configured(settings.watsonx_api_key):
            missing.append("WATSONX_API_KEY or WATSONX_TOKEN")
    return {
        "provider": provider,
        "model": model,
        "configured": configured,
        "mode": "model_error" if configured and _MODEL_RUNTIME_ERROR else "model_configured" if configured else "local_fallback",
        "last_request_failed": bool(configured and _MODEL_RUNTIME_ERROR),
        "last_error_code": _MODEL_RUNTIME_ERROR,
        "last_error_hint": _provider_error_hint(_MODEL_RUNTIME_ERROR) if _MODEL_RUNTIME_ERROR else None,
        "missing_fields": missing,
        "reason": None if configured else "Configure the listed environment variables; values are never returned by this endpoint.",
    }


def _empty_usage() -> dict:
    return {
        "provider": settings.llm_provider,
        "model": settings.watsonx_model if settings.llm_provider == "watsonx" else "unknown",
        "input_tokens": 0, "output_tokens": 0, "total_tokens": 0,
        "input_cost_usd": None, "output_cost_usd": None, "total_cost_usd": None,
        "usage_source": "unavailable", "cost_status": "usage_unavailable",
    }


def _record_usage(usage: dict, status: str, started_at: float) -> None:
    try:
        record_usage(usage, status=status, duration_ms=round((time.perf_counter() - started_at) * 1000))
    except Exception:
        log.exception("Unable to persist LLM usage record")


def _provider_error_code(message: str) -> str:
    normalized = message.casefold()
    if "model_not_supported" in normalized or "model was not found" in normalized or "model_not_found" in normalized:
        return "model_not_available"
    match = re.search(r"\b([45]\d{2})\b", message)
    if match:
        return f"http_{match.group(1)}"
    if any(term in normalized for term in ("getaddrinfo", "name or service not known", "nodename nor servname")):
        return "dns_error"
    if "timeout" in normalized or "timed out" in normalized:
        return "timeout"
    if any(term in normalized for term in ("connecterror", "connection refused", "failed to establish a new connection")):
        return "connection_error"
    if "401" in normalized or "unauthorized" in normalized:
        return "auth_error"
    return "provider_error"


def _provider_error_hint(code: str | None) -> str:
    hints = {
        "model_not_available": "That model ID is not available in this CPD deployment or project; select an enabled model ID.",
        "http_401": "CPD rejected authentication; rotate and verify the API key and ZenApiKey configuration.",
        "http_403": "CPD authenticated the request but denied model/project access.",
        "http_404": "CPD did not find the requested API route or model ID.",
        "http_502": "The CPD gateway returned Bad Gateway; check service health and route configuration.",
        "dns_error": "The CPD host did not resolve from this machine.",
        "timeout": "CPD did not respond before the request timeout.",
        "connection_error": "This machine could not connect to the CPD host.",
    }
    return hints.get(code or "", "Check CPD logs and the selected model/project configuration.")


def _rule_based(q: str) -> dict:
    """Fast pattern-matching fallback used when no LLM key is set."""
    from src.database.duckdb_store import get_store
    q = q.lower()
    if q.strip() in {"hi", "hello", "hey", "good morning", "good afternoon", "good evening"}:
        return {
            "answer": "Hello! I can help screen NSE stocks, explain technical signals, compare tickers, or estimate a 30-week trend stage. Share a ticker for a stock-specific analysis.",
            "data": [], "charts": [], "sql": None,
        }
    store = get_store()
    df = only_stocks(store.get_signals())

    symbols = sorted(set(store.get_symbols()) & stock_symbols())
    symbol = _resolve_symbol(q, symbols)
    analysis_request = any(term in q for term in (
        "analyze", "analyse", "technical", "fundamental", "buy", "no buy", "stage", "weinstein", "review",
    ))
    if analysis_request and not symbol:
        return {
            "answer": (
                "Which NSE ticker should I analyze? The current local dataset supports technical signals and a "
                "rule-based 30-week stage estimate, but it does not contain company fundamentals such as ROE, "
                "debt, cash flow, or earnings growth. Without those fundamentals I will not label a stock a buy."
            ),
            "data": [], "charts": [], "sql": None,
        }

    if symbol and (analysis_request or any(term in q for term in ("about", "check", "rsi", "relative strength"))):
        row = store.get_signal_row(symbol)
        if row:
            rsi = row.get("rsi_14")
            relative_strength = row.get("rel_strength_5d")
            rsi_text = f"{rsi:.1f}" if rsi is not None else "unavailable"
            rs_text = f"{relative_strength:+.2f}%" if relative_strength is not None else "unavailable"
            candles = store.get_ohlcv(symbol)
            stage = estimate_weinstein_stage(candles)
            answer = (
                f"**{symbol}** · ₹{row.get('last_close', 0):,.2f}. "
                f"RSI(14): {rsi_text}; 5-day relative-strength proxy: {rs_text}; "
                f"20-day return: {row.get('pct_20d', 0):+.2f}%; "
                f"momentum score: {row.get('momentum_score', 0):.0f}/100.\n\n"
                f"**Weinstein stage estimate:** {stage['stage']}. {stage['evidence']}\n\n"
                "**Fundamentals:** unavailable in the connected dataset (no verified ROE, debt, cash-flow, or earnings data).\n\n"
                "**Research stance:** No buy call; fundamental diligence is missing. This is a screening summary, not personalized investment advice."
            )
            return {"answer": answer, "data": [{**row, **stage}], "charts": [], "sql": None}

    period_bars = _period_bars(q)
    if period_bars and any(term in q for term in ("move", "moved", "gain", "change", "return", "performance")):
        threshold_match = re.search(r"(?:more than|greater than|over|above|>=?|≥)\s*(\d+(?:\.\d+)?)\s*%", q)
        threshold = float(threshold_match.group(1)) if threshold_match else 8.0
        sql = f"""
            WITH history AS (
                SELECT symbol, date, close,
                       LAG(close, {period_bars}) OVER (PARTITION BY symbol ORDER BY date) AS start_close,
                       ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY date DESC) AS rn
                FROM ohlcv
            )
            SELECT h.symbol, COALESCE(s.sector, 'Other') AS sector, h.date,
                   ROUND(h.close, 2) AS last_close,
                   ROUND((h.close / NULLIF(h.start_close, 0) - 1) * 100, 2) AS period_return_pct
            FROM history h LEFT JOIN signals s USING (symbol)
            WHERE h.rn = 1 AND h.start_close IS NOT NULL
              AND ABS((h.close / NULLIF(h.start_close, 0) - 1) * 100) >= ?
            ORDER BY ABS(period_return_pct) DESC
            LIMIT 50
        """
        result = store.connect().execute(sql, [threshold]).df()
        return {
            "answer": f"Found {len(result)} stocks with an absolute move of at least {threshold:g}% over {_period_label(q)} ({period_bars} trading sessions).",
            "data": result.to_dict(orient="records"), "charts": [], "sql": sql,
        }

    if "rsi" in q or "relative strength" in q or re.search(r"\brs\b", q):
        wants_rs = "relative strength" in q or bool(re.search(r"\brs\b", q))
        columns = ["symbol", "sector", "last_close", "rsi_14", "rel_strength_5d", "pct_20d", "momentum_score"]
        result = df[[column for column in columns if column in df.columns]].copy()
        if "oversold" in q:
            result = result[result["rsi_14"] <= 30].sort_values("rsi_14")
            descriptor = "RSI(14) oversold stocks (≤30)"
        elif "overbought" in q:
            result = result[result["rsi_14"] >= 70].sort_values("rsi_14", ascending=False)
            descriptor = "RSI(14) overbought stocks (≥70)"
        elif wants_rs:
            result = result.sort_values("rel_strength_5d", ascending=False)
            descriptor = "stocks ranked by 5-day relative strength versus the market-median proxy"
        else:
            result = result.sort_values("rsi_14")
            descriptor = "stocks ranked by RSI(14)"
        result = result.head(30)
        return {
            "answer": f"Showing {len(result)} {descriptor}. Relative strength is a 5-day market-median proxy, not NIFTY-relative strength.",
            "data": result.to_dict(orient="records"), "charts": [], "sql": None,
        }

    if any(w in q for w in ["8%", "10%", "mover", "move", "gain"]):
        threshold = 10 if "10%" in q else 8
        result = df[df["pct_1d"].abs() >= threshold]
        return {"answer": f"Found **{len(result)} stocks** that moved ≥{threshold}% in the last session.", "data": result.to_dict(orient="records"), "charts": [], "sql": None}

    if any(w in q for w in ["volume spike", "vol"]):
        result = df[df["volume_spike"]].sort_values("volume_ratio", ascending=False)
        chart = {"type": "bar", "title": "Top Volume Spikes", "data": [{"name": r["symbol"], "value": round(r["volume_ratio"], 1)} for r in result.head(15).to_dict(orient="records")]}
        return {"answer": f"Found **{len(result)} volume spike stocks** (>2× avg volume).", "data": result.head(30).to_dict(orient="records"), "charts": [chart], "sql": None}

    if "breakout" in q:
        result = df[df["breakout"]].sort_values("momentum_score", ascending=False)
        return {"answer": f"Found **{len(result)} breakout stocks**.", "data": result.head(30).to_dict(orient="records"), "charts": [], "sql": None}

    if any(w in q for w in ["top", "best", "momentum", "score"]):
        result = df.head(20)
        chart = {"type": "bar", "title": "Top 20 Momentum Scores", "data": [{"name": r["symbol"], "value": round(r["momentum_score"], 1)} for r in result.to_dict(orient="records")]}
        return {"answer": f"Top **20 momentum stocks** by composite score.", "data": result.to_dict(orient="records"), "charts": [chart], "sql": None}

    adv = int((df["pct_1d"] > 0).sum())
    dec = int((df["pct_1d"] < 0).sum())
    return {
        "answer": (
            f"**Market summary** — {len(df):,} stocks scanned:\n\n"
            f"- 📈 Advancing: **{adv}**\n"
            f"- 📉 Declining: **{dec}**\n"
            f"- ⚡ Volume spikes: **{int(df['volume_spike'].sum())}**\n"
            f"- 🔥 Breakouts: **{int(df['breakout'].sum())}**\n\n"
            "💡 *Configure real credentials for the selected LLM provider in `.env` to enable model-powered chat.*"
        ),
        "data": [], "charts": [], "sql": None,
    }


    # ── Pattern matching ───────────────────────────────────────────────────
    if any(w in q for w in ["move", "mover", "8%", "10%", "gain"]):
        threshold = 10 if "10%" in q else 8
        result = df[df["pct_1d"].abs() >= threshold].reset_index()
        answer = (
            f"Found **{len(result)} stocks** that moved ≥{threshold}% in the last session.\n\n"
            f"These are sorted by absolute move."
        )
        return {"answer": answer, "data": result.to_dict(orient="records"), "charts": []}

    if any(w in q for w in ["volume spike", "volume", "vol"]):
        result = df[df["volume_spike"]].sort_values("volume_ratio", ascending=False).reset_index()
        answer = (
            f"Found **{len(result)} stocks** with volume spike (>2× 20-day average).\n\n"
            f"Top movers by volume ratio are listed below."
        )
        chart = {
            "type": "bar",
            "title": "Top 15 Volume Spikes",
            "data": [{"name": r["symbol"], "value": round(r["volume_ratio"], 1)} for r in result.head(15).to_dict(orient="records")],
        }
        return {"answer": answer, "data": result.head(30).to_dict(orient="records"), "charts": [chart]}

    if "breakout" in q:
        result = df[df["breakout"]].sort_values("momentum_score", ascending=False).reset_index()
        answer = (
            f"Found **{len(result)} breakout stocks** (closing above prior 20-day resistance).\n\n"
            f"Filtered to those with the highest momentum score."
        )
        return {"answer": answer, "data": result.head(30).to_dict(orient="records"), "charts": []}

    if any(w in q for w in ["momentum", "score", "top", "best"]):
        result = df.sort_values("momentum_score", ascending=False).head(20).reset_index()
        chart = {
            "type": "bar",
            "title": "Top 20 Momentum Scores",
            "data": [{"name": r["symbol"], "value": round(r["momentum_score"], 1)} for r in result.to_dict(orient="records")],
        }
        answer = (
            f"Here are the **top {len(result)} momentum stocks** ranked by composite score (0–100).\n\n"
            f"Score factors: trend, volume, position vs 52W high, and relative strength."
        )
        return {"answer": answer, "data": result.to_dict(orient="records"), "charts": [chart]}

    if any(w in q for w in ["sector", "rotation"]):
        answer = (
            "**Sector rotation analysis** requires a sector mapping file.\n\n"
            "Currently, the platform has OHLCV data for all NSE-listed equities. "
            "Add a sector mapping CSV to `data/raw/sector_map.csv` to enable this feature."
        )
        return {"answer": answer, "data": [], "charts": []}

    if any(w in q for w in ["explain", "how", "score", "methodology"]):
        answer = (
            "## Momentum Score Methodology\n\n"
            "The score is a composite 0–100 indicator built from:\n\n"
            "| Factor | Weight | Description |\n"
            "|--------|--------|-------------|\n"
            "| 20-day return | up to 20 pts | Trend strength |\n"
            "| 5-day return | up to 10 pts | Short-term momentum |\n"
            "| Above 50 DMA | 10 pts | Trend filter |\n"
            "| Volume ratio | up to 15 pts | Institutional interest |\n"
            "| Volume spike | 10 pts | Unusual activity |\n"
            "| Near 52W high | 10 pts | Strength filter |\n"
            "| Breakout | 10 pts | Resistance cleared |\n"
            "| Higher lows | 10 pts | Relative strength |\n"
            "| 1-day return | up to 5 pts | Recent strength |"
        )
        return {"answer": answer, "data": [], "charts": []}

    # ── Default: return market summary ────────────────────────────────────
    advancing = int((df["pct_1d"] > 0).sum())
    declining  = int((df["pct_1d"] < 0).sum())
    answer = (
        f"Based on today's NSE scan of **{len(df):,} stocks**:\n\n"
        f"- 📈 **{advancing}** advancing\n"
        f"- 📉 **{declining}** declining\n"
        f"- ⚡ **{int(df['volume_spike'].sum())}** volume spikes\n"
        f"- 🔥 **{int(df['breakout'].sum())}** breakouts\n\n"
        f"Try asking: _'Show me stocks that moved >8%'_ or _'Find breakouts with volume spike'_"
    )
    return {"answer": answer, "data": [], "charts": []}


def _period_bars(question: str) -> int | None:
    match = re.search(r"\blast\s+(\d+)\s+(day|days|week|weeks|month|months|year|years)\b", question)
    if not match:
        return None
    amount = int(match.group(1))
    unit = match.group(2)
    multiplier = 1 if unit.startswith("day") else 5 if unit.startswith("week") else 21 if unit.startswith("month") else 252
    return min(max(amount * multiplier, 1), 2520)


def _period_label(question: str) -> str:
    match = re.search(r"\blast\s+\d+\s+(?:day|days|week|weeks|month|months|year|years)\b", question)
    return match.group(0) if match else "the requested period"


def _weinstein_stage(candles) -> dict[str, Any]:
    """Estimate four-stage trend from the 150-session proxy for a 30-week MA."""
    if len(candles) < 190:
        return {"stage": "Uncertain", "stage_ma_30w": None, "stage_ma_slope_20d_pct": None,
                "stage_price_distance_pct": None, "evidence": "Insufficient price history for a stable 30-week moving average."}

    close = candles["Close"].astype(float)
    ma_30w = close.rolling(150).mean()
    current_ma = float(ma_30w.iloc[-1])
    previous_ma = float(ma_30w.iloc[-21])
    older_ma = float(ma_30w.iloc[-42])
    price = float(close.iloc[-1])
    slope = (current_ma / previous_ma - 1) * 100 if previous_ma else 0.0
    previous_slope = (previous_ma / older_ma - 1) * 100 if older_ma else 0.0
    distance = (price / current_ma - 1) * 100 if current_ma else 0.0

    if price > current_ma and slope >= 0.5:
        stage = "Stage 2 (Advancing)"
        evidence = "Price is above the rising 30-week MA."
    elif price < current_ma and slope <= -0.5:
        stage = "Stage 4 (Declining)"
        evidence = "Price is below the falling 30-week MA."
    elif abs(slope) < 0.5 and abs(distance) <= 5 and previous_slope < 0.5:
        stage = "Stage 1 (Basing)"
        evidence = "The 30-week MA is broadly flat and price is near it."
    elif abs(slope) < 0.5 and price < current_ma and previous_slope >= 0.5:
        stage = "Stage 3 (Topping)"
        evidence = "The 30-week MA has flattened after rising and price is below it."
    else:
        stage = "Uncertain"
        evidence = "The MA slope and price position do not cleanly confirm a stage transition."

    return {
        "stage": stage,
        "stage_ma_30w": round(current_ma, 2),
        "stage_ma_slope_20d_pct": round(slope, 2),
        "stage_price_distance_pct": round(distance, 2),
        "evidence": evidence,
    }


def _resolve_symbol(question: str, symbols: list[str]) -> str | None:
    normalized = question.upper()
    symbol_set = {symbol.upper() for symbol in symbols}
    aliases = {"FORCEMOTOR": "FORCEMOT", "FORCEMOTORS": "FORCEMOT"}
    if re.search(r"\bFORCE[\s_-]*MOTORS?\b", normalized) and "FORCEMOT" in symbol_set:
        return "FORCEMOT"

    ignored = {
        "A", "AN", "AND", "ABOUT", "ANALYSE", "ANALYSIS", "ANALYZE", "BUY", "CHECK",
        "DO", "FUNDAMENTAL", "FUNDAMENTALS", "IN", "IS", "IT", "ME", "NO", "OR",
        "PRICE", "RELATIVE", "REVIEW", "RS", "RSI", "SHARE", "SHARES", "SHOW", "STAGE",
        "STOCK", "STOCKS", "TECHNICAL", "TELL", "THE", "THAN", "WHICH", "WITH",
        "LAST", "MONTH", "MONTHS", "MOVED", "MORE",
    }
    tokens = re.findall(r"[A-Z0-9&.-]+", normalized)
    for token in tokens:
        if token in ignored:
            continue
        candidate = aliases.get(token, token)
        if candidate in symbol_set:
            return candidate
    for token in tokens:
        if len(token) < 5 or token in ignored:
            continue
        matches = get_close_matches(token, list(symbol_set), n=1, cutoff=0.86)
        if matches:
            return matches[0]
    return None
