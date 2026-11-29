"""Trial basket: small real-world cart worked out from the same menu and recipes."""
import math

import pandas as pd
import pytest

from src import sheets, trial
from src.data_loader import load_data
from src.sku_matcher import SkuMatcher

MONDAY = pd.Timestamp("2026-11-30")


@pytest.fixture(scope="module")
def data():
    return load_data()


@pytest.fixture(scope="module")
def matcher(data):
    return SkuMatcher(data.catalog, data.aliases, use_llm=False)


def test_basket_sheet_is_valid():
    assert sheets.validate("qcom", sheets.load("qcom")) == []
    assert 10 <= len(trial.load_basket()) <= 15


def test_every_basket_item_is_used_on_monday(data, matcher):
    lines = trial.trial_basket(data, matcher, MONDAY, 20, today=MONDAY)
    assert (lines["packs"] >= 1).all()
    assert (lines["total"] == lines["packs"] * lines["price_inr"]).all()
    assert not lines["stale"].any()


def test_packs_cover_the_need_and_scale_with_people(data, matcher):
    small = trial.trial_basket(data, matcher, MONDAY, 20).set_index("sku_id")
    big = trial.trial_basket(data, matcher, MONDAY, 100).set_index("sku_id").loc[small.index]
    assert (small["packs"] * small["pack_size"] >= small["gross"] - 1e-6).all()
    assert (big["packs"] >= small["packs"]).all()
    assert big["total"].sum() > small["total"].sum()


def test_per_person_need_matches_recipes(data, matcher):
    pp = trial.per_person_need(data, matcher, MONDAY, ["HP-DRY-007"]).set_index("sku_id")
    # Kanda Poha: 60 g poha a plate, breakfast take rate 0.45
    assert math.isclose(pp.loc["HP-DRY-007", "need_pp"], 60 * 0.45)


def test_old_prices_are_flagged(data, matcher):
    lines = trial.trial_basket(data, matcher, MONDAY, 20, today=MONDAY + pd.Timedelta(days=30))
    assert lines["stale"].all()


def test_checklist_lists_items_and_total(data, matcher):
    lines = trial.trial_basket(data, matcher, MONDAY, 20)
    text = trial.checklist_text(lines, 20, MONDAY)
    assert f"₹{lines['total'].sum():,.0f}" in text
    assert text.count("•") == int((lines["packs"] > 0).sum())
