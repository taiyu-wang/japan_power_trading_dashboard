import json
from pathlib import Path

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from src.data_loader import load_forward_curves


ROOT = Path(__file__).resolve().parents[1]


def test_explicit_navigation_has_no_competing_legacy_pages_directory():
    assert not (ROOT / "pages").exists()


@pytest.fixture
def dashboard(monkeypatch):
    def offline(*args, **kwargs):
        raise OSError("Offline smoke test")

    monkeypatch.setattr("src.data_loader.load_published_csv", offline)
    monkeypatch.setattr("src.utils.load_runtime_manifest",
                        lambda: ({"overall_status": "unavailable", "datasets": []}, "Offline test"))
    st.cache_data.clear()
    app = AppTest.from_file(ROOT / "app.py", default_timeout=30).run()
    assert not app.exception
    yield app
    st.cache_data.clear()


@pytest.mark.parametrize("page", [
    "views/1_Power_Market.py", "views/2_Fuel_Dispatch.py", "views/3_Forward_Curves.py",
    "views/4_Weather_Seasonality.py", "views/5_Trading_Signals.py",
    "views/6_Supply_Mix.py", "views/7_Market_Structure.py",
])
def test_all_routes_work_without_network(dashboard, page):
    dashboard.switch_page(page).run()
    assert not dashboard.exception, [error.message for error in dashboard.exception]
    assert dashboard.title


@pytest.mark.parametrize("view", ["Dispatch economics", "Fuel inputs", "Relative value"])
def test_fuel_views_render_without_network(dashboard, view):
    dashboard.switch_page("views/2_Fuel_Dispatch.py").run()
    dashboard.segmented_control[0].set_value(view).run()
    assert not dashboard.exception
    assert dashboard.get("plotly_chart")


@pytest.mark.parametrize("view", ["Generation mix", "Supply shape", "Weather & seasonality"])
def test_fundamental_views_render_without_network(dashboard, view):
    dashboard.switch_page("views/6_Supply_Mix.py").run()
    dashboard.segmented_control[0].set_value(view).run()
    assert not dashboard.exception


def test_analysis_period_survives_page_navigation(dashboard):
    def period():
        return next(control for control in dashboard.selectbox if control.label == "Analysis period")

    period().select("Feb 2026 onward").run()
    dashboard.switch_page("views/2_Fuel_Dispatch.py").run()
    assert period().value == "Feb 2026 onward"
    dashboard.switch_page("views/1_Power_Market.py").run()
    assert period().value == "Feb 2026 onward"
    assert not dashboard.exception


def test_empty_curve_date_selection_does_not_crash(dashboard):
    dashboard.session_state["curve_override"] = load_forward_curves()
    dashboard.switch_page("views/3_Forward_Curves.py").run()
    dates = next(control for control in dashboard.multiselect if control.label == "Curve dates")
    dates.set_value([]).run()
    assert not dashboard.exception
    assert any("at least one curve date" in item.value for item in dashboard.info)


def test_bidding_curve_marker_matches_headline_clearing_price(dashboard):
    dashboard.switch_page("views/7_Market_Structure.py").run()
    for block in (13, 25, 37):
        next(item for item in dashboard.slider if item.label == "Delivery block").set_value(block).run()
        headline = next(item.value for item in dashboard.metric if item.label == "Estimated Clearing")
        layout = json.loads(dashboard.get("plotly_chart")[0].proto.spec)["layout"]
        marker = next(note["text"] for note in layout["annotations"] if "clearing" in note["text"])
        assert marker.split()[-1] == headline.split()[0]


def test_curves_page_keeps_baseload_auctions_without_synthetic_curves(dashboard):
    dashboard.switch_page("views/3_Forward_Curves.py").run()
    assert not dashboard.exception
    assert any("No forward curve loaded" in item.value for item in dashboard.info)
    assert any(item.label == "Auction Records" for item in dashboard.metric)
    assert len(dashboard.get("plotly_chart")) == 1


def test_fuel_page_opens_with_dated_monthly_cost_guide(dashboard):
    dashboard.switch_page("views/2_Fuel_Dispatch.py").run()
    assert any(item.label == "Asia LNG gas cost" for item in dashboard.metric)
    assert any("Monthly cost guide" in item.value for item in dashboard.caption)
    assert not any("Sample" in item.value for item in dashboard.warning)


def test_official_price_sits_beside_the_estimate(dashboard, monkeypatch):
    def spot():
        dates = pd.date_range("2026-05-01", "2026-12-31")
        return pd.DataFrame({"delivery_date": dates, "time_code": 37, "system_price_jpy_kwh": 12.34})

    monkeypatch.setattr("src.data_loader.load_jepx_spot_half_hourly", spot)
    dashboard.switch_page("views/7_Market_Structure.py").run()
    assert not dashboard.exception
    assert [item.label for item in dashboard.metric][:2] == ["Estimated Clearing", "Official JEPX Price"]
    assert dashboard.metric[1].value == "12.34 JPY/kWh"


def test_power_page_shows_half_hourly_area_prices(dashboard):
    dashboard.switch_page("views/1_Power_Market.py").run()
    assert not dashboard.exception
    titles = [json.loads(chart.proto.spec)["layout"]["title"]["text"] for chart in dashboard.get("plotly_chart")]
    assert any("by area" in title for title in titles)
    area = next(control for control in dashboard.selectbox if control.label == "Heatmap area")
    area.select("Kyushu").run()
    assert not dashboard.exception


def test_missing_forecast_is_stated_not_replaced(dashboard):
    dashboard.switch_page("views/4_Weather_Seasonality.py").run()
    assert not dashboard.exception
    assert any("No current forecast" in item.value for item in dashboard.info)
