import pandas as pd
import pytest

from src.chef_instructions import parse_instructions
from src.data_loader import load_data
from src.forecast import backtest, forecast_pax
from src.order_engine import build_orders
from src.sku_matcher import SkuMatcher

OD = pd.Timestamp("2026-11-29")
WINDOW = [OD + pd.Timedelta(days=i) for i in range(1, 8)]


@pytest.fixture(scope="module")
def data():
    return load_data()


@pytest.fixture(scope="module")
def matcher(data):
    return SkuMatcher(data.catalog, data.aliases, use_llm=False)


@pytest.mark.parametrize("ingredient,sku", [
    ("pyaz", "HP-VEG-001"), ("tur dal", "HP-DRY-004"), ("sona masuri rice", "HP-DRY-003"),
    ("salt", "HP-DRY-010"), ("chicken", "HP-MEA-001"), ("Green Peas", "HP-FRZ-001"),
])
def test_matcher_maps_messy_names(matcher, ingredient, sku):
    assert matcher.match(ingredient).sku_id == sku


@pytest.mark.parametrize("ingredient", ["hing", "chole masala", "besan"])
def test_matcher_never_guesses_unknowns(matcher, ingredient):
    m = matcher.match(ingredient)
    assert m.sku_id is None and m.method == "review"


def test_forecast_respects_closed_days(data):
    fc = forecast_pax(data.headcount, WINDOW, ["S01"], as_of=OD - pd.Timedelta(days=1))
    sunday = fc[fc["date"].dt.day_of_week == 6]
    assert (sunday["forecast_pax"] == 0).all()        # corporate site closed Sunday
    assert (fc[fc["date"].dt.day_of_week < 5]["forecast_pax"] > 500).all()


def test_backtest_beats_naive_on_average(data):
    bt = backtest(data.headcount)
    assert bt["mape_model_pct"].mean() < bt["mape_naive_pct"].mean()


def test_parse_instructions():
    adjs, unparsed = parse_instructions(
        "add 120 pax lunch friday S05\nsite 2 closed saturday\nS01 reduce 15% thursday\nhello", WINDOW, OD
    )
    assert unparsed == ["hello"]
    a = {x.site_id: x for x in adjs}
    assert a["S05"].action == "add" and a["S05"].value == 120 and a["S05"].meal == "Lunch"
    assert a["S05"].date == pd.Timestamp("2026-12-04")
    assert a["S02"].action == "closed"
    assert a["S01"].action == "pct" and a["S01"].value == -15


def test_order_rounds_up_to_packs_and_nets_stock(data, matcher):
    res = build_orders(data, OD, matcher=matcher)
    o = res.order
    assert (o["order_qty"] >= o["net_qty"] - 1e-6).all()                 # never under-order
    assert ((o["order_qty"] - o["net_qty"]) < o["pack_size"]).all()      # never more than one extra pack
    assert (o["net_qty"] <= o["gross_qty"]).all()
    assert len(res.review) == 4                                          # besan, chole/sambar masala, hing


def test_closing_a_site_removes_its_perishable_need(data, matcher):
    tomorrow = WINDOW[0]
    base = build_orders(data, OD, site_ids=["S01"], perishable_days=1, scope="perishable", matcher=matcher)
    adjs, _ = parse_instructions(f"S01 closed {tomorrow.date()}", WINDOW, OD)
    closed = build_orders(data, OD, site_ids=["S01"], adjustments=adjs, perishable_days=1,
                          scope="perishable", matcher=matcher)
    assert base.summary["order_value_inr"].iloc[0] > 0
    assert closed.summary["order_value_inr"].iloc[0] == 0
