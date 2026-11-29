"""
Point-of-sale feed: simulated Petpooja-style sales -> ingredients consumed -> stock and headcount.

The simulator writes bills in the shape of Petpooja's item-wise sales report, so a real export
(or, later, the partner API) can replace it without touching the rest of the pipeline.

    sales     one row per item on a bill (Invoice No., Timestamp, Item Name, Qty, ...)
    usage     ingredients consumed, from sales x recipes
    by_sku    usage mapped to supplier SKUs, compared with stock on hand
    post_day  writes the day's actuals back to stock_on_hand.csv and headcount_history.csv
"""
from __future__ import annotations

import os
import zlib
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import DATA_DIR
from .data_loader import DataBundle
from .forecast import forecast_pax
from .sku_matcher import SkuMatcher

# Service windows per meal (start, end) as hours of the day
SERVICE_WINDOWS = {"Breakfast": (7.5, 10.0), "Lunch": (12.0, 14.75), "Snacks": (16.0, 18.0)}
DAY_START, DAY_END = 7.0, 18.5

# Indicative cafeteria coupon prices (INR per plate). Synthetic.
DISH_PRICE = {
    "Masala Chai": 12, "Curd": 15, "Green Salad": 15, "Chapati": 8, "Steamed Rice": 20, "Jeera Rice": 25,
    "Veg Pulao": 35, "Kanda Poha": 30, "Idli Sambar": 35, "Aloo Paratha": 40, "Upma": 30,
    "Chicken Curry": 90, "Egg Curry": 60, "Paneer Butter Masala": 80, "Sooji Halwa": 25,
}
DEFAULT_PRICE = 40

PETPOOJA_COLUMNS = ["Invoice No.", "Date", "Timestamp", "Item Name", "Category", "Qty", "Price",
                    "Total", "Order Type", "Area", "site_id"]


def _seed(*parts) -> int:
    return zlib.crc32("|".join(map(str, parts)).encode())


def expected_pax(data: DataBundle, site_id: str, date) -> int:
    """What the forecast expected for this site and day (same method the order engine uses)."""
    date = pd.Timestamp(date)
    fc = forecast_pax(data.headcount, [date], [site_id], as_of=date - pd.Timedelta(days=1))
    return int(fc["forecast_pax"].iloc[0]) if len(fc) else 0


def simulate_day(data: DataBundle, site_id: str, date, actual_vs_forecast: float | None = None,
                 seed: int | None = None) -> pd.DataFrame:
    """
    A full day of bills for one kitchen. One bill = one person's plate for one meal.
    Actual headcount varies around the forecast (sd 6%) unless actual_vs_forecast is given.
    """
    date = pd.Timestamp(date).normalize()
    rng = np.random.default_rng(seed if seed is not None else _seed(site_id, date.date()))
    pax_fc = expected_pax(data, site_id, date)
    ratio = actual_vs_forecast if actual_vs_forecast is not None else rng.normal(1.0, 0.06)
    pax = max(0, int(round(pax_fc * ratio)))
    if pax == 0:
        return pd.DataFrame(columns=PETPOOJA_COLUMNS)

    take = dict(zip(data.take_rates["meal"], data.take_rates["take_rate"]))
    menu = data.menu[data.menu["dow"] == date.day_of_week]
    rows, inv = [], 1
    for meal, (start, end) in SERVICE_WINDOWS.items():
        m = menu[menu["meal"] == meal]
        if m.empty:
            continue
        covers = int(rng.binomial(pax, min(1.0, take.get(meal, 0))))
        fixed = m[m["share"] >= 1.0]["dish"].tolist()
        split = m[m["share"] < 1.0]
        # Arrivals peak in the middle of the window
        hours = rng.normal((start + end) / 2, (end - start) / 5, covers)
        out = (hours < start) | (hours > end)
        hours[out] = rng.uniform(start, end, out.sum())
        hours = np.sort(hours)
        for h in hours:
            items = list(fixed)
            if len(split):
                p = split["share"].to_numpy() / split["share"].sum()
                items.append(rng.choice(split["dish"].to_numpy(), p=p))
            ts = date + pd.Timedelta(hours=float(h))
            for dish in items:
                qty = 2 if dish == "Chapati" else 1
                price = DISH_PRICE.get(dish, DEFAULT_PRICE)
                rows.append((f"{site_id}-{date:%y%m%d}-{inv:05d}", date.date().isoformat(), ts, dish, meal,
                             qty, price, qty * price, "Dine In", "Cafeteria", site_id))
            inv += 1
    return pd.DataFrame(rows, columns=PETPOOJA_COLUMNS).sort_values("Timestamp", ignore_index=True)


def feed_until(sales: pd.DataFrame, clock: pd.Timestamp) -> pd.DataFrame:
    """Bills rung up by the given time of day: the 'live' part of the feed."""
    return sales[sales["Timestamp"] <= clock]


def covers_by_meal(sales: pd.DataFrame) -> pd.Series:
    return sales.groupby("Category")["Invoice No."].nunique()


def actual_pax(sales: pd.DataFrame, take_rates: pd.DataFrame) -> int:
    """
    Back out the day's headcount from covers ÷ take rate. Lunch is the anchor once it is over
    (snacks have started); before that, a meal still being served under-counts, so the highest
    estimate among the meals so far is used.
    """
    covers = covers_by_meal(sales)
    if covers.empty:
        return 0
    take = dict(zip(take_rates["meal"], take_rates["take_rate"]))
    est = {m: n / max(take.get(m, 1.0), 1e-6) for m, n in covers.items()}
    if "Lunch" in est and "Snacks" in est:
        return int(round(est["Lunch"]))
    return int(round(max(est.values())))


def usage(sales: pd.DataFrame, recipes: pd.DataFrame) -> pd.DataFrame:
    """Ingredients consumed: items sold x grams per portion."""
    if sales.empty:
        return pd.DataFrame(columns=["ingredient", "unit", "qty", "dishes"])
    sold = sales.groupby("Item Name", as_index=False)["Qty"].sum().rename(columns={"Item Name": "dish"})
    # recipe quantities are per plate; chapati is rung up per piece (2 a plate)
    sold["plates"] = np.where(sold["dish"] == "Chapati", sold["Qty"] / 2, sold["Qty"])
    u = sold.merge(recipes, on="dish")
    u["qty"] = u["plates"] * u["qty_per_portion"]
    return (u.groupby(["ingredient", "unit"], as_index=False)
             .agg(qty=("qty", "sum"), dishes=("dish", lambda s: ", ".join(sorted(set(s))))))


def usage_by_sku(use: pd.DataFrame, data: DataBundle, site_id: str, matcher: SkuMatcher) -> pd.DataFrame:
    """Consumption per supplier SKU, against the store room."""
    cols = ["sku_id", "sku_name", "category", "pack_unit", "consumed", "on_hand", "left", "ingredients"]
    if use.empty:
        return pd.DataFrame(columns=cols)
    mapping = matcher.match_all(use["ingredient"].unique())[["ingredient", "sku_id"]]
    u = use.merge(mapping, on="ingredient").dropna(subset=["sku_id"])
    u = (u.groupby("sku_id", as_index=False)
          .agg(consumed=("qty", "sum"), ingredients=("ingredient", lambda s: ", ".join(sorted(set(s))))))
    stock = data.stock[data.stock["site_id"] == site_id][["sku_id", "on_hand_qty"]]
    u = (u.merge(data.catalog[["sku_id", "sku_name", "category", "pack_unit"]], on="sku_id")
          .merge(stock, on="sku_id", how="left")
          .rename(columns={"on_hand_qty": "on_hand"}))
    u["on_hand"] = u["on_hand"].fillna(0)
    u["left"] = u["on_hand"] - u["consumed"]
    return u[cols].sort_values("left", ignore_index=True)


@dataclass
class PostResult:
    stock_rows_changed: int
    pax_recorded: int
    shortfalls: list[str]


def post_day(data: DataBundle, site_id: str, date, sales: pd.DataFrame, by_sku: pd.DataFrame,
             data_dir=DATA_DIR) -> PostResult:
    """
    Close the day: subtract consumption from stock (never below zero) and record the actual
    headcount, so tomorrow's forecast and order both learn from today.
    """
    date = pd.Timestamp(date).normalize()
    stock = data.stock.copy()
    shortfalls = []
    for r in by_sku.itertuples():
        mask = (stock["site_id"] == site_id) & (stock["sku_id"] == r.sku_id)
        if mask.any():
            new = stock.loc[mask, "on_hand_qty"] - r.consumed
            if (new < 0).any():
                shortfalls.append(r.sku_name)
            stock.loc[mask, "on_hand_qty"] = new.clip(lower=0).round(1)
        elif r.consumed > 0:
            shortfalls.append(r.sku_name)
    _atomic_csv(stock, data_dir / "stock_on_hand.csv")

    pax = actual_pax(sales, data.take_rates)
    hc = data.headcount[~((data.headcount["site_id"] == site_id) & (data.headcount["date"] == date))]
    hc = pd.concat([hc, pd.DataFrame({"site_id": [site_id], "date": [date], "pax": [pax]})])
    hc = hc.sort_values(["site_id", "date"]).assign(date=lambda d: d["date"].dt.strftime("%Y-%m-%d"))
    _atomic_csv(hc, data_dir / "headcount_history.csv")
    return PostResult(len(by_sku), pax, shortfalls)


def _atomic_csv(df: pd.DataFrame, path) -> None:
    tmp = path.with_suffix(".tmp")
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)


# ------------------------------------------------------------------ real POS connector (slot)
class PetpoojaConnector:
    """
    Slot for Petpooja's partner API. Petpooja issues app_key / app_secret / access_token to
    approved integration partners. Once those are in .env, implement fetch_sales() to return
    a DataFrame with PETPOOJA_COLUMNS; everything downstream (usage, stock, forecast) already
    works with that shape. Until then, upload the item-wise sales report as CSV instead.
    """
    ENV_KEYS = ("PETPOOJA_APP_KEY", "PETPOOJA_APP_SECRET", "PETPOOJA_ACCESS_TOKEN", "PETPOOJA_RESTAURANT_ID")

    @classmethod
    def configured(cls) -> bool:
        return all(os.getenv(k) for k in cls.ENV_KEYS)

    def fetch_sales(self, date) -> pd.DataFrame:  # pragma: no cover - needs partner credentials
        raise NotImplementedError("Petpooja partner credentials are not configured. See PetpoojaConnector.")


def read_sales_report(file) -> pd.DataFrame:
    """Read an uploaded Petpooja item-wise sales report (CSV) into the feed's shape."""
    df = pd.read_csv(file)
    missing = {"Invoice No.", "Timestamp", "Item Name", "Qty"} - set(df.columns)
    if missing:
        raise ValueError(f"Missing columns: {', '.join(sorted(missing))}")
    df["Timestamp"] = pd.to_datetime(df["Timestamp"])
    for col, default in [("Category", ""), ("Price", 0), ("Total", 0), ("Order Type", "Dine In"),
                         ("Area", ""), ("Date", df["Timestamp"].dt.date.astype(str)), ("site_id", "")]:
        if col not in df:
            df[col] = default
    return df[PETPOOJA_COLUMNS].sort_values("Timestamp", ignore_index=True)
