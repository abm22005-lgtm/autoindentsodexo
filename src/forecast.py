"""
Headcount (pax) forecasting.

Method: same-weekday trimmed mean over the last N weeks.
Site cafeterias have a strong weekly rhythm (Friday dip, thin Saturday),
so a weekday-aware average beats "copy last week" and is easy for a
site manager to understand and trust.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import FORECAST_LOOKBACK_WEEKS


def _trimmed_mean(values: np.ndarray) -> float:
    values = np.sort(values)
    if len(values) >= 4:          # drop the single highest & lowest (events, holidays)
        values = values[1:-1]
    return float(values.mean()) if len(values) else 0.0


def forecast_pax(
    headcount: pd.DataFrame,
    target_dates: list[pd.Timestamp],
    site_ids: list[str] | None = None,
    as_of: pd.Timestamp | None = None,
    lookback_weeks: int = FORECAST_LOOKBACK_WEEKS,
) -> pd.DataFrame:
    """Return DataFrame[site_id, date, dow, forecast_pax] using history up to `as_of`."""
    hist = headcount.copy()
    hist["date"] = pd.to_datetime(hist["date"])
    if as_of is not None:
        hist = hist[hist["date"] <= pd.Timestamp(as_of)]
    if site_ids is None:
        site_ids = sorted(hist["site_id"].unique())

    cutoff = hist["date"].max() - pd.Timedelta(weeks=lookback_weeks)
    recent = hist[hist["date"] > cutoff].copy()
    recent["dow"] = recent["date"].dt.day_of_week

    rows = []
    for site in site_ids:
        site_hist = recent[recent["site_id"] == site]
        for d in target_dates:
            d = pd.Timestamp(d)
            same_day = site_hist.loc[site_hist["dow"] == d.day_of_week, "pax"].to_numpy()
            rows.append((site, d, d.day_of_week, int(round(_trimmed_mean(same_day)))))
    return pd.DataFrame(rows, columns=["site_id", "date", "dow", "forecast_pax"])


def backtest(headcount: pd.DataFrame, test_weeks: int = 2) -> pd.DataFrame:
    """
    Walk-forward backtest: for each of the last `test_weeks` weeks, forecast
    using only data before that week. Compares against the naive
    'same day last week' baseline. Returns per-site MAPE for both.
    """
    hc = headcount.copy()
    hc["date"] = pd.to_datetime(hc["date"])
    end = hc["date"].max()
    results = []
    for w in range(test_weeks, 0, -1):
        week_start = end - pd.Timedelta(days=7 * w - 1)
        week_dates = pd.date_range(week_start, week_start + pd.Timedelta(days=6))
        as_of = week_start - pd.Timedelta(days=1)
        fc = forecast_pax(hc, list(week_dates), as_of=as_of)
        actual = hc[hc["date"].isin(week_dates)]
        merged = actual.merge(fc, on=["site_id", "date"], how="left")
        last_week = hc[["site_id", "date", "pax"]].copy()
        last_week["date"] = last_week["date"] + pd.Timedelta(days=7)
        merged = merged.merge(
            last_week.rename(columns={"pax": "naive_pax"}), on=["site_id", "date"], how="left"
        )
        results.append(merged)
    res = pd.concat(results, ignore_index=True).dropna(subset=["naive_pax"])
    res = res[res["pax"] > 0]
    res["ape_model"] = (res["forecast_pax"] - res["pax"]).abs() / res["pax"]
    res["ape_naive"] = (res["naive_pax"] - res["pax"]).abs() / res["pax"]
    out = res.groupby("site_id")[["ape_model", "ape_naive"]].mean().mul(100).round(1)
    out.columns = ["mape_model_pct", "mape_naive_pct"]
    return out.reset_index()
