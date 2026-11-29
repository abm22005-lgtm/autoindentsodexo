"""
Core engine: forecast -> meal headcount -> dish portions -> ingredient need
-> SKU mapping -> net of stock -> rounded to pack size -> order lines.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from .chef_instructions import Adjustment
from .config import CATEGORY_BUFFER, DEFAULT_BUFFER, DRY_COVER_DAYS, PERISHABLE_COVER_DAYS
from .data_loader import DataBundle
from .forecast import forecast_pax
from .sku_matcher import SkuMatcher


@dataclass
class OrderResult:
    order_date: pd.Timestamp
    window: list[pd.Timestamp]
    day_pax: pd.DataFrame        # site, date, forecast_pax, adjusted_pax
    meal_pax: pd.DataFrame       # site, date, meal, pax
    need: pd.DataFrame           # ingredient-level requirement
    mapping: pd.DataFrame        # ingredient -> sku
    lines: pd.DataFrame          # full computation per site x sku
    order: pd.DataFrame          # only lines with packs_to_order > 0
    review: pd.DataFrame         # unmapped ingredients needing a human
    summary: pd.DataFrame        # per-site totals


def _apply_day_adjustments(day_pax: pd.DataFrame, adjs: list[Adjustment]) -> pd.DataFrame:
    df = day_pax.copy()
    df["adjusted_pax"] = df["forecast_pax"].astype(float)
    df["adjustment_note"] = ""
    for a in adjs:
        if a.meal is not None:
            continue
        mask = df["date"].eq(a.date) & (df["site_id"].eq(a.site_id) | (a.site_id == "ALL"))
        if a.action == "closed":
            df.loc[mask, "adjusted_pax"] = 0
        elif a.action == "add":
            df.loc[mask, "adjusted_pax"] += a.value
        elif a.action == "pct":
            df.loc[mask, "adjusted_pax"] *= 1 + a.value / 100
        elif a.action == "set":
            df.loc[mask, "adjusted_pax"] = a.value
        df.loc[mask, "adjustment_note"] += a.source_text + " | "
    df["adjusted_pax"] = df["adjusted_pax"].clip(lower=0).round().astype(int)
    df["adjustment_note"] = df["adjustment_note"].str.rstrip(" |")
    return df


def _meal_pax(day_pax: pd.DataFrame, take_rates: pd.DataFrame, adjs: list[Adjustment]) -> pd.DataFrame:
    mp = day_pax[["site_id", "date", "adjusted_pax"]].merge(take_rates, how="cross")
    mp["pax"] = mp["adjusted_pax"] * mp["take_rate"]
    for a in adjs:
        if a.meal is None:
            continue
        mask = mp["date"].eq(a.date) & mp["meal"].eq(a.meal) & (
            mp["site_id"].eq(a.site_id) | (a.site_id == "ALL")
        )
        if a.action == "closed":
            mp.loc[mask, "pax"] = 0
        elif a.action == "add":
            mp.loc[mask, "pax"] += a.value
        elif a.action == "pct":
            mp.loc[mask, "pax"] *= 1 + a.value / 100
        elif a.action == "set":
            mp.loc[mask, "pax"] = a.value
    mp["pax"] = mp["pax"].clip(lower=0).round().astype(int)
    return mp[["site_id", "date", "meal", "pax"]]


def build_orders(
    data: DataBundle,
    order_date,
    site_ids: list[str] | None = None,
    adjustments: list[Adjustment] | None = None,
    perishable_days: int = PERISHABLE_COVER_DAYS,
    dry_days: int = DRY_COVER_DAYS,
    buffers: dict[str, float] | None = None,
    matcher: SkuMatcher | None = None,
    scope: str = "both",
) -> OrderResult:
    """scope: 'perishable' (daily veg/dairy/meat indent), 'dry' (weekly staples) or 'both'."""
    order_date = pd.Timestamp(order_date)
    adjustments = adjustments or []
    buffers = {**CATEGORY_BUFFER, **(buffers or {})}
    site_ids = site_ids or data.sites["site_id"].tolist()
    matcher = matcher or SkuMatcher(data.catalog, data.aliases)

    # Order placed today, delivered tomorrow -> window starts tomorrow
    horizon = max(perishable_days, dry_days)
    window = [order_date + pd.Timedelta(days=i) for i in range(1, horizon + 1)]

    # 1. Forecast headcount, apply chef adjustments
    fc = forecast_pax(data.headcount, window, site_ids, as_of=order_date - pd.Timedelta(days=1))
    day_pax = _apply_day_adjustments(fc, adjustments)
    meal_pax = _meal_pax(day_pax, data.take_rates, adjustments)

    # 2. Explode menu -> dishes -> ingredients
    meal_pax["dow"] = meal_pax["date"].dt.day_of_week
    portions = meal_pax.merge(data.menu, on=["dow", "meal"])
    portions["portions"] = portions["pax"] * portions["share"]
    need = portions.merge(data.recipes, on="dish")
    need["qty"] = need["portions"] * need["qty_per_portion"]
    need = (
        need.groupby(["site_id", "date", "ingredient", "unit"], as_index=False)
        .agg(qty=("qty", "sum"), dishes=("dish", lambda s: ", ".join(sorted(set(s)))))
    )

    # 3. Map ingredients to SKUs
    mapping = matcher.match_all(need["ingredient"].unique())
    need = need.merge(mapping[["ingredient", "sku_id", "method", "confidence"]], on="ingredient", how="left")

    review = (
        need[need["sku_id"].isna()]
        .groupby(["ingredient", "unit"], as_index=False)
        .agg(total_qty=("qty", "sum"), sites=("site_id", "nunique"), dishes=("dishes", "first"))
        .merge(mapping[["ingredient", "confidence", "suggestions"]], on="ingredient")
    )

    # 4. Aggregate within the right cover window per SKU type
    mapped = need.dropna(subset=["sku_id"]).merge(data.catalog, on="sku_id")
    last_perishable = order_date + pd.Timedelta(days=perishable_days)
    last_dry = order_date + pd.Timedelta(days=dry_days)
    in_window = ((mapped["perishable"] == 1) & (mapped["date"] <= last_perishable)) | (
        (mapped["perishable"] == 0) & (mapped["date"] <= last_dry)
    )
    if scope == "perishable":
        in_window &= mapped["perishable"] == 1
    elif scope == "dry":
        in_window &= mapped["perishable"] == 0
    mapped = mapped[in_window].copy()
    mapped["unit_mismatch"] = mapped["unit"] != mapped["pack_unit"]

    lines = (
        mapped.groupby(["site_id", "sku_id"], as_index=False)
        .agg(
            required_qty=("qty", "sum"),
            ingredients=("ingredient", lambda s: ", ".join(sorted(set(s)))),
            match_method=("method", lambda s: ", ".join(sorted(set(s)))),
            min_confidence=("confidence", "min"),
            unit_mismatch=("unit_mismatch", "any"),
        )
        .merge(data.catalog, on="sku_id")
    )
    lines["cover_days"] = lines["perishable"].map({1: perishable_days, 0: dry_days})
    lines["buffer_pct"] = lines["category"].map(buffers).fillna(DEFAULT_BUFFER)
    lines["gross_qty"] = lines["required_qty"] * (1 + lines["buffer_pct"])

    stock = data.stock[["site_id", "sku_id", "on_hand_qty"]]
    lines = lines.merge(stock, on=["site_id", "sku_id"], how="left")
    lines["on_hand_qty"] = lines["on_hand_qty"].fillna(0)
    lines["net_qty"] = (lines["gross_qty"] - lines["on_hand_qty"]).clip(lower=0)
    lines["packs_to_order"] = [
        math.ceil(round(n / p, 6)) if n > 0 else 0 for n, p in zip(lines["net_qty"], lines["pack_size"])
    ]
    lines["order_qty"] = lines["packs_to_order"] * lines["pack_size"]
    lines["line_value_inr"] = lines["packs_to_order"] * lines["price_inr"]
    lines = lines.merge(data.sites[["site_id", "site_name"]], on="site_id")
    lines = lines.sort_values(["site_id", "category", "sku_name"]).reset_index(drop=True)
    for c in ["required_qty", "gross_qty", "net_qty"]:
        lines[c] = lines[c].round(1)

    order = lines[lines["packs_to_order"] > 0].copy()

    # 5. Site summary + guard rails
    summary = (
        data.sites[data.sites["site_id"].isin(site_ids)][["site_id", "site_name", "min_order_value_inr"]]
        .merge(
            order.groupby("site_id", as_index=False).agg(
                order_lines=("sku_id", "count"), order_value_inr=("line_value_inr", "sum")
            ),
            on="site_id", how="left",
        )
        .fillna({"order_lines": 0, "order_value_inr": 0})
    )
    tomorrow = day_pax[day_pax["date"] == window[0]][["site_id", "adjusted_pax"]]
    summary = summary.merge(tomorrow.rename(columns={"adjusted_pax": "pax_tomorrow"}), on="site_id", how="left")
    summary["below_min_order"] = summary["order_value_inr"] < summary["min_order_value_inr"]
    summary["review_items"] = len(review)
    summary["order_lines"] = summary["order_lines"].astype(int)

    return OrderResult(order_date, window, day_pax, meal_pax, need, mapping, lines, order, review, summary)
