from io import StringIO

import pandas as pd
import pytest

from src import jepx_market_data
from src.jepx_market_data import (
    daily_jepx_intraday_prices,
    daily_jepx_spot_prices,
    intraday_liquidity_by_day,
    normalize_jepx_baseload,
    normalize_jepx_intraday,
    normalize_jepx_spot,
    official_spot_price,
    time_code_label,
)


def test_normalize_jepx_spot_translates_public_csv_schema():
    raw = pd.read_csv(
        StringIO(
            "受渡日,時刻コード,売り入札量(kWh),買い入札量(kWh),約定総量(kWh),システムプライス(円/kWh),"
            "エリアプライス北海道(円/kWh),エリアプライス東北(円/kWh),エリアプライス東京(円/kWh),"
            "エリアプライス中部(円/kWh),エリアプライス北陸(円/kWh),エリアプライス関西(円/kWh),"
            "エリアプライス中国(円/kWh),エリアプライス四国(円/kWh),エリアプライス九州(円/kWh)\n"
            "2026/07/01,1,27474550,22189150,17741050,17.75,17.8,20.1,20.15,20.61,9.5,9.47,9.4,9.3,8.78\n"
        )
    )

    out = normalize_jepx_spot(raw)

    assert out.iloc[0]["delivery_date"] == pd.Timestamp("2026-07-01")
    assert out.iloc[0]["time_code"] == 1
    assert out.iloc[0]["system_price_jpy_kwh"] == 17.75
    assert out.iloc[0]["tokyo_price_jpy_kwh"] == 20.15
    assert out.iloc[0]["kansai_price_jpy_kwh"] == 9.47
    assert out.iloc[0]["hokkaido_price_jpy_kwh"] == 17.8
    assert out.iloc[0]["kyushu_price_jpy_kwh"] == 8.78
    assert out.iloc[0]["contracted_volume_kwh"] == 17741050
    with pytest.raises(ValueError, match="kyushu"):
        normalize_jepx_spot(raw.drop(columns="エリアプライス九州(円/kWh)"))


def test_daily_jepx_spot_prices_returns_standardized_market_history():
    spot = pd.DataFrame(
        {
            "delivery_date": pd.to_datetime(["2026-07-01", "2026-07-01"]),
            "time_code": [1, 2],
            "system_price_jpy_kwh": [10.0, 14.0],
            "tokyo_price_jpy_kwh": [12.0, 16.0],
            "kansai_price_jpy_kwh": [8.0, 10.0],
        }
    )

    out = daily_jepx_spot_prices(spot)

    prices = out.set_index("market")["price"].to_dict()
    assert prices == {
        "JEPX_SYSTEM": 12.0,
        "JEPX_TOKYO": 14.0,
        "JEPX_KANSAI": 9.0,
    }
    assert set(["date", "region", "asset_class", "frequency", "contract", "currency", "unit"]).issubset(out.columns)


def test_daily_jepx_intraday_prices_returns_standardized_market_history():
    intraday = pd.DataFrame(
        {
            "delivery_date": pd.to_datetime(["2026-07-01", "2026-07-01"]),
            "average_price_jpy_kwh": [15.0, 17.0],
        }
    )

    out = daily_jepx_intraday_prices(intraday)

    assert out.iloc[0]["date"] == pd.Timestamp("2026-07-01")
    assert out.iloc[0]["market"] == "JEPX_INTRADAY"
    assert out.iloc[0]["price"] == 16.0
    assert out.iloc[0]["contract"] == "intraday physical"


def test_normalize_jepx_intraday_translates_public_csv_schema():
    raw = pd.read_csv(
        StringIO(
            "年月日,時刻コード,始値(円/kWh),高値(円/kWh),安値(円/kWh),終値(円/kWh),平均(円/kWh),約定量合計(kWh),約定件数\n"
            "2026/04/01,1,20.10,22.61,8.52,9.48,16.72,301050,140\n"
        )
    )

    out = normalize_jepx_intraday(raw)

    assert out.iloc[0]["delivery_date"] == pd.Timestamp("2026-04-01")
    assert out.iloc[0]["time_code"] == 1
    assert out.iloc[0]["average_price_jpy_kwh"] == 16.72
    assert out.iloc[0]["total_volume_kwh"] == 301050
    assert out.iloc[0]["number_of_contracts"] == 140


def test_intraday_liquidity_by_day_calculates_range_and_activity():
    intraday = pd.DataFrame(
        {
            "delivery_date": pd.to_datetime(["2026-04-01", "2026-04-01"]),
            "time_code": [1, 2],
            "opening_price_jpy_kwh": [10, 12],
            "highest_price_jpy_kwh": [15, 18],
            "lowest_price_jpy_kwh": [8, 9],
            "last_price_jpy_kwh": [11, 13],
            "average_price_jpy_kwh": [12, 14],
            "total_volume_kwh": [1000, 3000],
            "number_of_contracts": [10, 30],
        }
    )
    spot = pd.DataFrame({"date": pd.to_datetime(["2026-04-01"]), "market": ["JEPX_SYSTEM"], "price": [13.0]})

    out = intraday_liquidity_by_day(intraday, spot)

    assert out.iloc[0]["intraday_average_price"] == 13
    assert out.iloc[0]["spot_price"] == 13
    assert out.iloc[0]["spot_intraday_spread"] == 0
    assert out.iloc[0]["total_volume_mwh"] == 4
    assert out.iloc[0]["number_of_contracts"] == 40


def test_normalize_jepx_baseload_translates_public_csv_schema():
    raw = pd.read_csv(
        StringIO(
            "商品名,基準価格エリア,約定日,約定価格(円/kWh),約定量(MW)\n"
            "BY2501B3,東京,2024/08/30,15.60,41.0\n"
            "BY2502B9,九州,2024/10/18,-,-\n"
        )
    )

    out = normalize_jepx_baseload(raw, fiscal_year=2025)

    assert out.iloc[0]["product_name"] == "BY2501B3"
    assert out.iloc[0]["area"] == "Tokyo"
    assert out.iloc[0]["trade_date"] == pd.Timestamp("2024-08-30")
    assert out.iloc[0]["clearing_price_jpy_kwh"] == 15.60
    assert out.iloc[1]["area"] == "Kyushu"
    assert pd.isna(out.iloc[1]["clearing_price_jpy_kwh"])


def test_unpublished_baseload_file_is_empty_only_when_allowed(monkeypatch):
    monkeypatch.setattr("src.jepx_market_data._fetch_jepx_csv", lambda *args, **kwargs: pd.DataFrame())

    assert jepx_market_data.fetch_jepx_baseload_year(2027, missing_ok=True).empty
    with pytest.raises(ValueError):
        jepx_market_data.fetch_jepx_baseload_year(2027)


def test_official_price_matches_the_area_group_or_stays_unknown():
    spot = pd.DataFrame(
        {
            "delivery_date": pd.to_datetime(["2026-12-29"]),
            "time_code": [37],
            "system_price_jpy_kwh": [26.98],
            "tokyo_price_jpy_kwh": [27.5],
            "tohoku_price_jpy_kwh": [27.5],
            "kansai_price_jpy_kwh": [18.55],
        }
    )
    day = pd.Timestamp("2026-12-29")
    assert official_spot_price(spot, day, 37, "System Price") == 26.98
    assert official_spot_price(spot, day, 37, "Tohoku / Tokyo") == 27.5
    assert official_spot_price(spot, day, 37, "Tokyo / Kansai") is None  # members cleared apart
    assert official_spot_price(spot, day, 36, "System Price") is None
    assert official_spot_price(pd.DataFrame(), day, 37, "System Price") is None


def test_time_codes_are_labelled_with_their_start_time():
    assert [time_code_label(code) for code in (1, 37, 48)] == ["00:00", "18:00", "23:30"]
