"""
Trial basket: a small, real quick-commerce cart (10-15 items, household packs) worked out by
the same engine as the bulk order. Used to prepare an actual cart on Blinkit for a small group
when a B2B supplier account isn't available yet.

    need per person  = Σ meals: take rate × dish share × grams per plate   (same recipes as bulk)
    gross            = need per person × people × (1 + trimming buffer)
    packs            = ceil(gross ÷ quick-commerce pack size)

Product choices, pack sizes and prices live in data/qcom_basket.csv (editable on the
Data sheets page). Prices are what the product page showed on `checked_on`, for `location`.
"""
from __future__ import annotations

import math

import pandas as pd

from .config import CATEGORY_BUFFER, DATA_DIR, DEFAULT_BUFFER
from .data_loader import DataBundle
from .sku_matcher import SkuMatcher

QCOM_FILE = DATA_DIR / "qcom_basket.csv"
STALE_DAYS = 14


def load_basket(path=QCOM_FILE) -> pd.DataFrame:
    return pd.read_csv(path, parse_dates=["checked_on"])


def per_person_need(data: DataBundle, matcher: SkuMatcher, day, skus) -> pd.DataFrame:
    """Grams (or ml) of each SKU one person uses on `day`, before and after the trimming buffer."""
    day = pd.Timestamp(day)
    menu = data.menu[data.menu["dow"] == day.day_of_week].merge(data.take_rates, on="meal")
    if menu.empty:
        return pd.DataFrame(columns=["sku_id", "need_pp", "gross_pp", "dishes"])
    use = menu.merge(data.recipes, on="dish")
    use["qty"] = use["take_rate"] * use["share"] * use["qty_per_portion"]
    mapping = matcher.match_all(use["ingredient"].unique())[["ingredient", "sku_id"]]
    use = use.merge(mapping, on="ingredient").dropna(subset=["sku_id"])
    use = use[use["sku_id"].isin(set(skus))]
    out = (use.groupby("sku_id", as_index=False)
              .agg(need_pp=("qty", "sum"), dishes=("dish", lambda s: ", ".join(sorted(set(s))))))
    out = out.merge(data.catalog[["sku_id", "category"]], on="sku_id")
    out["buffer"] = out["category"].map(CATEGORY_BUFFER).fillna(DEFAULT_BUFFER)
    out["gross_pp"] = out["need_pp"] * (1 + out["buffer"])
    return out


def pack_label(size: float, unit: str) -> str:
    if unit == "g":
        return f"{size / 1000:g} kg" if size >= 1000 else f"{size:g} g"
    if unit == "ml":
        return f"{size / 1000:g} L" if size >= 1000 else f"{size:g} ml"
    return f"{size:g} pcs"


def trial_basket(data: DataBundle, matcher: SkuMatcher, day, people: int,
                 basket: pd.DataFrame | None = None, today=None) -> pd.DataFrame:
    """One line per basket product: how many packs `people` need for `day`, and what it costs."""
    basket = load_basket() if basket is None else basket
    need = per_person_need(data, matcher, day, basket["sku_id"])
    b = basket.merge(need, on="sku_id", how="left").merge(
        data.catalog[["sku_id", "sku_name", "pack_size", "pack_unit", "price_inr"]]
        .rename(columns={"sku_name": "item", "pack_size": "bulk_pack", "pack_unit": "bulk_unit",
                         "price_inr": "bulk_price"}), on="sku_id")
    b[["need_pp", "gross_pp"]] = b[["need_pp", "gross_pp"]].fillna(0)
    b["dishes"] = b["dishes"].fillna("not on this day's menu")
    b["gross"] = b["gross_pp"] * people
    b["packs"] = [max(1, math.ceil(round(g / p, 6))) if g > 0 else 0 for g, p in zip(b["gross"], b["pack_size"])]
    b["total"] = b["packs"] * b["price_inr"]
    b["pack"] = [pack_label(s, u) for s, u in zip(b["pack_size"], b["pack_unit"])]
    # price per kg / L on each channel, to show what the convenience costs
    b["qc_per_kg"] = b["price_inr"] / b["pack_size"] * 1000
    b["bulk_per_kg"] = b["bulk_price"] / b["bulk_pack"] * 1000
    b["premium"] = b["qc_per_kg"] / b["bulk_per_kg"] - 1
    today = pd.Timestamp(today or pd.Timestamp.today()).normalize()
    b["stale"] = (today - b["checked_on"]).dt.days > STALE_DAYS
    cols = ["sku_id", "item", "product_name", "pack", "pack_size", "pack_unit", "packs", "price_inr", "total",
            "gross", "dishes", "url", "platform", "qc_per_kg", "bulk_per_kg", "premium", "checked_on", "location",
            "stale"]
    return b[cols].sort_values(["packs", "item"], ascending=[False, True], ignore_index=True)


def checklist_text(lines: pd.DataFrame, people: int, day) -> str:
    """A plain checklist to paste into WhatsApp or keep beside the browser while filling the cart."""
    day = pd.Timestamp(day)
    rows = [f"*Trial basket – {people} people, {day:%a} {day.day} {day:%b}*", ""]
    for r in lines[lines["packs"] > 0].itertuples():
        rows.append(f"• {r.packs} × {r.product_name}  (₹{r.total:,.0f})")
    rows += ["", f"*Total: ₹{lines['total'].sum():,.0f}* | {int((lines['packs'] > 0).sum())} items"]
    return "\n".join(rows)
