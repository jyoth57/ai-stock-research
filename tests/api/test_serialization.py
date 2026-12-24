from __future__ import annotations

import json

import pandas as pd

from src.api.serialization import dataframe_records, json_safe


def test_dataframe_records_converts_missing_and_non_finite_values_to_null():
    frame = pd.DataFrame(
        [{"missing": float("nan"), "infinite": float("inf"), "value": 3.5}]
    )

    records = dataframe_records(frame)

    assert records == [{"missing": None, "infinite": None, "value": 3.5}]
    assert json.dumps(records, allow_nan=False)


def test_json_safe_normalizes_nested_numpy_values():
    result = json_safe({"items": [pd.NA, float("-inf"), 2]})

    assert result == {"items": [None, None, 2]}
    assert json.dumps(result, allow_nan=False)