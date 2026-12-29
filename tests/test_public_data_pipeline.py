import json

import pandas as pd
import pytest

from src.public_data_pipeline import (
    PublishedArtifact,
    build_default_collectors,
    collect_jepx_baseload,
    collect_jepx_intraday,
    collect_jepx_spot,
    collect_supply_mix,
    jepx_fiscal_year,
    publish_artifacts,
    run_collectors,
    trim_latest_days,
)


NOW = pd.Timestamp("2026-07-01 00:00:00", tz="UTC")


def weather_artifact() -> PublishedArtifact:
    return PublishedArtifact(
        dataset_id="weather",
        label="Tokyo/Kansai weather",
        source="Open-Meteo",
        filename="weather_temperatures.csv",
        observation_column="date",
        stale_after_days=3,
        frame=pd.DataFrame({"date": ["2026-06-30"], "temperature_mean_c": [25.0]}),
    )


def test_publish_artifacts_writes_csv_and_manifest(tmp_path):
    manifest = publish_artifacts([weather_artifact()], tmp_path, fetched_at=NOW)

    assert (tmp_path / "weather_temperatures.csv").exists()
    saved = json.loads((tmp_path / "manifest.json").read_text())
    assert saved == manifest
    assert saved["datasets"][0]["dataset_id"] == "weather"
    assert saved["datasets"][0]["status"] == "current"


def test_compact_offer_history_retains_31_days_and_replaces_revised_delivery_dates(tmp_path):
    def artifact(dates, value):
        return PublishedArtifact(
            dataset_id="jepx_offer_stack_curves", label="Compact curves", source="JEPX",
            filename="curves.csv", observation_column="delivery_date", stale_after_days=4,
            frame=pd.DataFrame({"delivery_date": dates, "time_code": 1, "price": value}),
        )
    dates = pd.date_range("2026-08-20", periods=40)
    publish_artifacts([artifact(dates, 10)], tmp_path, fetched_at=NOW)
    manifest = publish_artifacts([artifact(pd.date_range("2026-09-28", periods=3), 20)], tmp_path, fetched_at=NOW)
    saved = pd.read_csv(tmp_path / "curves.csv", parse_dates=["delivery_date"])
    assert saved["delivery_date"].min() == pd.Timestamp("2026-08-31")
    assert len(saved) == 31
    assert not saved.duplicated(["delivery_date", "time_code"]).any()
    assert saved.loc[saved["delivery_date"].eq("2026-09-28"), "price"].tolist() == [20]
    assert manifest["datasets"][0]["row_count"] == 31


def test_run_collectors_keeps_previous_record_when_one_collector_fails(tmp_path):
    previous_news = {
        "dataset_id": "news",
        "label": "Japan power news",
        "source": "Official public feeds",
        "artifact": "power_news.csv",
        "row_count": 1,
        "observation_start": "2026-06-29",
        "observation_end": "2026-06-29",
        "fetched_at": "2026-06-29T00:00:00+00:00",
        "stale_after_days": 2,
        "status": "current",
    }
    (tmp_path / "power_news.csv").write_text("published_at,title\n2026-06-29,Existing item\n")
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "version": 1,
                "generated_at": "2026-06-29T00:00:00+00:00",
                "overall_status": "current",
                "warnings": [],
                "datasets": [previous_news],
            }
        )
    )

    def failed_news():
        raise RuntimeError("feed unavailable")

    manifest = run_collectors(
        {"weather": lambda: [weather_artifact()], "news": failed_news},
        tmp_path,
        now=NOW,
    )

    records = {record["dataset_id"]: record for record in manifest["datasets"]}
    assert set(records) == {"weather", "news"}
    assert (tmp_path / "power_news.csv").exists()
    assert any("news" in warning and "RuntimeError" in warning for warning in manifest["warnings"])
    assert manifest["overall_status"] == "partial"


def test_build_default_collectors_filters_requested_lanes():
    collectors = build_default_collectors(NOW, selected={"weather", "news"})

    assert list(collectors) == ["weather", "weather_forecast", "news"]


def test_collect_supply_mix_publishes_complete_month_and_latest_complete_day(monkeypatch):
    rows = []
    for area in ["Tokyo", "Kansai"]:
        for date in pd.date_range("2026-06-30", "2026-07-01", freq="D"):
            for period in range(1, 49):
                rows.append(
                    {
                        "datetime": date + pd.Timedelta(minutes=30 * (period - 1)),
                        "date": date,
                        "period_id": period,
                        "area": area,
                        "area_demand_mw": 1000,
                        "nuclear_mw": 100,
                        "gas_mw": 300,
                        "coal_mw": 200,
                        "oil_mw": 10,
                        "thermal_other_mw": 20,
                        "hydro_mw": 50,
                        "geothermal_mw": 5,
                        "biomass_mw": 20,
                        "solar_mw": 50,
                        "solar_curtailment_mw": 0,
                        "wind_mw": 5,
                        "wind_curtailment_mw": 0,
                        "pumped_storage_mw": 0,
                        "battery_storage_mw": 0,
                        "interconnector_mw": 0,
                        "other_mw": 5,
                        "total_mw": 1000,
                    }
                )
    monkeypatch.setattr(
        "src.public_data_pipeline.fetch_tokyo_kansai_half_hourly_supply",
        lambda: pd.DataFrame(rows),
    )

    artifacts = collect_supply_mix(pd.Timestamp("2026-07-02", tz="UTC"))
    by_id = {artifact.dataset_id: artifact for artifact in artifacts}

    assert set(by_id) == {"supply_mix", "supply_mix_daily_shape", "supply_mix_residual_thermal"}
    assert by_id["supply_mix"].frame["month"].max() == pd.Timestamp("2026-06-01")
    assert by_id["supply_mix_daily_shape"].frame["date"].max() == pd.Timestamp("2026-07-01")
    assert by_id["supply_mix_residual_thermal"].frame["month"].max() == pd.Timestamp("2026-06-01")


def spot_frame(year):
    return pd.DataFrame(
        {
            "delivery_date": pd.to_datetime([f"{year}-07-01"]),
            "time_code": [1],
            "system_price_jpy_kwh": [12.0],
            "tokyo_price_jpy_kwh": [14.0],
            "kansai_price_jpy_kwh": [10.0],
        }
    )


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        ("2026-12-31 22:30", 2026),
        ("2027-01-01 02:00", 2026),
        ("2027-03-31 14:59", 2026),
        ("2027-03-31 15:00", 2027),  # 1 April 00:00 in Japan
        ("2027-04-01 02:00", 2027),
    ],
)
def test_jepx_fiscal_year_runs_april_to_march_in_japan_time(now, expected):
    assert jepx_fiscal_year(pd.Timestamp(now, tz="UTC")) == expected


def test_january_run_requests_only_published_jepx_files(monkeypatch):
    calls = {"spot": [], "intraday": [], "baseload": []}

    def spot(year):
        calls["spot"].append(year)
        return spot_frame(year)

    def intraday(year):
        calls["intraday"].append(year)
        return pd.DataFrame({"delivery_date": pd.to_datetime(["2027-01-01"])})

    def baseload(year, missing_ok=False):
        calls["baseload"].append((year, missing_ok))
        return pd.DataFrame({"trade_date": pd.to_datetime([f"{year - 1}-10-16"])})

    monkeypatch.setattr("src.public_data_pipeline.fetch_jepx_spot_fiscal_year", spot)
    monkeypatch.setattr("src.public_data_pipeline.fetch_jepx_intraday_year", intraday)
    monkeypatch.setattr("src.public_data_pipeline.fetch_jepx_baseload_year", baseload)
    january = pd.Timestamp("2027-01-01 02:00", tz="UTC")

    spot_artifact = collect_jepx_spot(january)[0]
    collect_jepx_intraday(january)
    baseload_artifact = collect_jepx_baseload(january)[0]

    assert calls["spot"] == [2025, 2026]
    assert calls["intraday"] == [2026]
    assert calls["baseload"] == [(2025, False), (2026, False), (2027, True)]
    assert spot_artifact.filename == "jepx_spot_daily.csv"
    assert set(spot_artifact.frame["market"]) == {"JEPX_SYSTEM", "JEPX_TOKYO", "JEPX_KANSAI"}
    assert baseload_artifact.frame["trade_date"].max() == pd.Timestamp("2026-10-16")


def test_jepx_market_lane_isolates_a_failing_dataset(monkeypatch, tmp_path):
    def unavailable(year, missing_ok=False):
        raise RuntimeError("baseload down")

    monkeypatch.setattr("src.public_data_pipeline.fetch_jepx_spot_fiscal_year", spot_frame)
    monkeypatch.setattr(
        "src.public_data_pipeline.fetch_jepx_intraday_year",
        lambda year: pd.DataFrame({"delivery_date": pd.to_datetime(["2026-07-01"])}),
    )
    monkeypatch.setattr("src.public_data_pipeline.fetch_jepx_baseload_year", unavailable)

    manifest = run_collectors(build_default_collectors(NOW, {"jepx_market"}), tmp_path, now=NOW)

    assert {record["dataset_id"] for record in manifest["datasets"]} == {"jepx_spot_daily", "jepx_spot_half_hourly", "jepx_intraday"}
    assert manifest["warnings"] == ["jepx_baseload collector failed: RuntimeError."]


def test_trim_latest_days_keeps_bounded_delivery_window():
    frame = pd.DataFrame(
        {
            "delivery_date": pd.date_range("2026-06-01", periods=12, freq="D"),
            "value": range(12),
        }
    )

    trimmed = trim_latest_days(frame, "delivery_date", days=7)

    assert trimmed["delivery_date"].min() == pd.Timestamp("2026-06-06")
    assert trimmed["delivery_date"].max() == pd.Timestamp("2026-06-12")


def test_fuel_fx_lane_isolates_daily_and_monthly_series(monkeypatch, tmp_path):
    def fetch(markets):
        if "ASIA_LNG" in markets:
            raise RuntimeError("down")
        return pd.DataFrame({"date": pd.to_datetime(["2026-06-26"]), "market": ["USDJPY"], "price": [160.0]})

    monkeypatch.setattr("src.public_data_pipeline.fetch_fred_markets", fetch)
    manifest = run_collectors(build_default_collectors(NOW, {"fuel_fx"}), tmp_path, now=NOW)
    assert [(r["dataset_id"], r["status"]) for r in manifest["datasets"]] == [("fx_crude_daily", "current")]
    assert manifest["warnings"] == ["fuel_monthly collector failed: RuntimeError."]


def test_spot_publishes_daily_history_and_a_bounded_half_hourly_file(monkeypatch):
    def spot(year):
        dates = pd.date_range(f"{year}-04-01", periods=200)
        return pd.DataFrame({"delivery_date": dates, "time_code": 1, "system_price_jpy_kwh": 10.0,
                             "hokkaido_price_jpy_kwh": 11.0, "source": "JEPX"})

    monkeypatch.setattr("src.public_data_pipeline.fetch_jepx_spot_fiscal_year", spot)
    daily, half_hourly = collect_jepx_spot(NOW)
    assert set(daily.frame["market"]) == {"JEPX_SYSTEM", "JEPX_HOKKAIDO"}
    assert half_hourly.dataset_id == "jepx_spot_half_hourly"
    assert half_hourly.frame["delivery_date"].nunique() == 92
    assert half_hourly.frame["delivery_date"].max() == daily.frame["date"].max()
