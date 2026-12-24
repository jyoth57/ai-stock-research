from __future__ import annotations

import pandas as pd


def estimate_weinstein_stage(candles: pd.DataFrame) -> dict[str, float | str | None]:
    """Estimate Weinstein stage using a 150-session proxy for the 30-week MA."""
    if len(candles) < 190 or "Close" not in candles:
        return {
            "stage": "Uncertain",
            "stage_ma_30w": None,
            "stage_ma_slope_20d_pct": None,
            "stage_price_distance_pct": None,
            "evidence": "Insufficient price history for a stable 30-week moving average.",
        }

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
