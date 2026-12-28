from types import SimpleNamespace

import pandas as pd
import pytest

from src import fred
from src.fred import fetch_fred_markets, parse_fred_csv


def test_blank_and_dot_holidays_are_dropped():
    out = parse_fred_csv("observation_date,DEXJPUS\n2026-12-17,161.5\n2026-12-18,.\n2026-12-21,\n", "DEXJPUS")
    assert out["date"].tolist() == [pd.Timestamp("2026-12-17")]
    assert out["price"].tolist() == [161.5]


@pytest.mark.parametrize("text", ["<html>busy</html>", "observation_date,DEXJPUS\n", "observation_date,DEXJPUS\n2026-12-17,-1\n"])
def test_unusable_responses_fail_loudly(text):
    with pytest.raises(ValueError):
        parse_fred_csv(text, "DEXJPUS")


def test_markets_carry_units_frequency_and_provenance(monkeypatch):
    def get(url, params, **kwargs):
        text = f"observation_date,{params['id']}\n2026-11-01,29.159\n"
        return SimpleNamespace(text=text, raise_for_status=lambda: None)

    monkeypatch.setattr(fred.requests, "get", get)
    out = fetch_fred_markets(["ASIA_LNG", "USDJPY"]).set_index("market")
    assert out.loc["ASIA_LNG", ["currency", "unit", "frequency"]].tolist() == ["USD", "MMBtu", "monthly"]
    assert out.loc["USDJPY", ["currency", "unit", "frequency"]].tolist() == ["JPY", "JPY/USD", "daily_delayed"]
    assert out["source_type"].eq("public").all()
    assert "PNGASJPUSDM" in out.loc["ASIA_LNG", "source"]
