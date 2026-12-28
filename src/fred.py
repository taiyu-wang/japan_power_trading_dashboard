from __future__ import annotations

from collections.abc import Iterable
from io import StringIO

import numpy as np
import pandas as pd
import requests


FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
FRED_START = "2023-04-01"
# "daily_delayed" marks daily observations that are released in batches, days later.
FRED_MARKETS = {
    "USDJPY": dict(series="DEXJPUS", publisher="Federal Reserve", region="Japan", asset_class="FX", frequency="daily_delayed", contract="spot", currency="JPY", unit="JPY/USD"),
    "BRENT": dict(series="DCOILBRENTEU", publisher="US EIA", region="Global", asset_class="Fuel", frequency="daily_delayed", contract="spot", currency="USD", unit="bbl"),
    "ASIA_LNG": dict(series="PNGASJPUSDM", publisher="IMF", region="Asia", asset_class="Fuel", frequency="monthly", contract="monthly average", currency="USD", unit="MMBtu"),
    "NEWCASTLE_COAL": dict(series="PCOALAUUSDM", publisher="IMF", region="Australia", asset_class="Fuel", frequency="monthly", contract="monthly average", currency="USD", unit="tonne"),
}


def parse_fred_csv(text: str, series: str) -> pd.DataFrame:
    frame = pd.read_csv(StringIO(text))
    if list(frame.columns) != ["observation_date", series]:
        raise ValueError(f"FRED returned an unexpected format for {series}.")
    out = pd.DataFrame(
        {
            "date": pd.to_datetime(frame["observation_date"], errors="coerce"),
            "price": pd.to_numeric(frame[series], errors="coerce"),
        }
    ).dropna()
    if out.empty or not np.isfinite(out["price"]).all() or out["price"].le(0).any():
        raise ValueError(f"FRED returned no usable prices for {series}.")
    return out.reset_index(drop=True)


def fetch_fred_markets(markets: Iterable[str], timeout: int = 30) -> pd.DataFrame:
    frames = []
    for market in markets:
        spec = dict(FRED_MARKETS[market])
        series, publisher = spec.pop("series"), spec.pop("publisher")
        response = requests.get(FRED_CSV_URL, params={"id": series, "cosd": FRED_START}, timeout=timeout)
        response.raise_for_status()
        frames.append(
            parse_fred_csv(response.text, series).assign(
                market=market, **spec, source_type="public", source=f"{publisher} via FRED {series}"
            )
        )
    return pd.concat(frames, ignore_index=True).sort_values(["market", "date"]).reset_index(drop=True)
