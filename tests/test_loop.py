"""The closed loop: order -> cart -> delivery -> POS sales -> stock and headcount."""
import shutil

import pandas as pd
import pytest

from src import pos, sheets, store
from src.config import DATA_DIR
from src.data_loader import load_data
from src.order_engine import build_orders
from src.sku_matcher import SkuMatcher

OD = pd.Timestamp("2026-11-29")
SERVICE = pd.Timestamp("2026-11-30")


@pytest.fixture()
def tmp_data(tmp_path, monkeypatch):
    d = tmp_path / "data"
    shutil.copytree(DATA_DIR, d, ignore=shutil.ignore_patterns(".history"))
    monkeypatch.setattr(store, "ORDERS_DIR", tmp_path / "orders")
    monkeypatch.setattr(sheets, "DATA_DIR", d)
    monkeypatch.setattr(sheets, "HISTORY_DIR", d / ".history")
    return d


@pytest.fixture(scope="module")
def data():
    return load_data()


@pytest.fixture(scope="module")
def matcher(data):
    return SkuMatcher(data.catalog, data.aliases, use_llm=False)


@pytest.fixture(scope="module")
def res(data, matcher):
    return build_orders(data, OD, matcher=matcher)


def test_simulated_day_is_repeatable_and_close_to_forecast(data):
    a = pos.simulate_day(data, "S01", SERVICE)
    b = pos.simulate_day(data, "S01", SERVICE)
    pd.testing.assert_frame_equal(a, b)
    fc = pos.expected_pax(data, "S01", SERVICE)
    assert abs(pos.actual_pax(a, data.take_rates) - fc) / fc < 0.2
    assert set(a["Category"]) == {"Breakfast", "Lunch", "Snacks"}


def test_closed_kitchen_has_no_sales(data):
    assert pos.simulate_day(data, "S01", "2026-11-29").empty  # corporate site, Sunday


def test_feed_until_only_shows_bills_so_far(data):
    sales = pos.simulate_day(data, "S03", SERVICE)
    noon = pos.feed_until(sales, SERVICE + pd.Timedelta(hours=12))
    assert set(noon["Category"]) == {"Breakfast"}
    assert len(noon) < len(sales)


def test_usage_follows_recipes(data):
    sales = pd.DataFrame({"Invoice No.": ["a", "b"], "Item Name": ["Kanda Poha", "Kanda Poha"], "Qty": [1, 1],
                          "Category": ["Breakfast"] * 2, "Timestamp": [SERVICE] * 2, "Total": [30, 30]})
    u = pos.usage(sales, data.recipes).set_index("ingredient")
    assert u.loc["pyaz", "qty"] == 2 * 25.0


def test_cart_matches_order(res):
    cart = store.build_cart(res, "S01")
    o = res.order[res.order["site_id"] == "S01"]
    assert cart["line_total"].sum() == o["line_value_inr"].sum()
    assert store.search_term("Onion (Nashik Red) 1 kg") == "Onion"
    assert store.recompute(cart.assign(packs=0)).empty
    assert "SKU Code" in store.bulk_upload_csv(cart)


def test_receive_then_close_day_updates_sheets(tmp_data, res, matcher):
    data = load_data(tmp_data)
    cart = store.build_cart(res, "S01")
    order = store.place_demo_order(cart, "S01", "Tech Park A", res.window[0])
    before = data.stock.query("site_id == 'S01'")["on_hand_qty"].sum()
    store.receive_order(order, data, data_dir=tmp_data)
    data = load_data(tmp_data)
    received = data.stock.query("site_id == 'S01'")["on_hand_qty"].sum()
    assert received > before
    assert store.list_orders()[0]["status"] == "Received"

    sales = pos.simulate_day(data, "S01", SERVICE)
    by_sku = pos.usage_by_sku(pos.usage(sales, data.recipes), data, "S01", matcher)
    r = pos.post_day(data, "S01", SERVICE, sales, by_sku, data_dir=tmp_data)
    after = load_data(tmp_data)
    assert after.stock.query("site_id == 'S01'")["on_hand_qty"].sum() < received
    assert (after.stock["on_hand_qty"] >= 0).all()
    rec = after.headcount[(after.headcount["site_id"] == "S01") & (after.headcount["date"] == SERVICE)]
    assert int(rec["pax"].iloc[0]) == r.pax_recorded


def test_sheet_validation_catches_bad_rows():
    df = sheets.load("stock")
    assert sheets.validate("stock", df) == []
    bad = df.copy()
    bad.loc[0, "on_hand_qty"] = -5
    bad.loc[1, "unit"] = "kg"
    errs = sheets.validate("stock", bad)
    assert any("negative" in e for e in errs) and any("unit" in e for e in errs)
    assert sheets.validate("stock", df.drop(columns=["unit"]))[0].startswith("Missing column")
    assert "Duplicate" in sheets.validate("stock", pd.concat([df, df.head(1)]))[0]


def test_sheet_save_keeps_backup(tmp_data):
    df = sheets.load("take_rates")
    name = sheets.save("take_rates", df.assign(take_rate=df["take_rate"].round(2)))
    assert (tmp_data / ".history" / name).exists()
    assert sheets.backups("take_rates")[0] == name
