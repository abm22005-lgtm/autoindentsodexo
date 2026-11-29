"""
Export the numbers the showcase site (site/) needs, straight from the engine.
    python scripts/export_site_data.py
Writes site/data.js so the page works when opened as a plain file (no server, no fetch).
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.chef_instructions import parse_instructions  # noqa: E402
from src.data_loader import load_data  # noqa: E402
from src.exporters import whatsapp_text  # noqa: E402
from src.forecast import backtest  # noqa: E402
from src.order_engine import build_orders  # noqa: E402
from src.sku_matcher import SkuMatcher  # noqa: E402

ORDER_DATE = pd.Timestamp("2026-11-29")
NOTES = "add 120 pax lunch friday S05\nS03 event +200 on wed\nsite 2 closed saturday"

data = load_data()
matcher = SkuMatcher(data.catalog, data.aliases, use_llm=False)
window = [ORDER_DATE + pd.Timedelta(days=i) for i in range(1, 8)]
adjs, _ = parse_instructions(NOTES, window, ORDER_DATE)
res = build_orders(data, ORDER_DATE, adjustments=adjs, matcher=matcher)


def r(x, n=1):
    return round(float(x), n)


# ---- per-site order lines for the "show the math" calculator
lines = {}
for sid, o in res.order.groupby("site_id"):
    rows = []
    for ln in o.itertuples():
        last_day = ORDER_DATE + pd.Timedelta(days=int(ln.cover_days))
        mp = res.meal_pax[(res.meal_pax["site_id"] == sid) & (res.meal_pax["date"] <= last_day)].copy()
        mp["dow"] = mp["date"].dt.day_of_week
        det = (mp.merge(data.menu, on=["dow", "meal"])
                 .merge(data.recipes[data.recipes["ingredient"].isin(ln.ingredients.split(", "))], on="dish"))
        plates = int((det["pax"] * det["share"]).round().sum())
        rows.append({
            "sku": ln.sku_name, "chef": ln.ingredients, "cat": ln.category, "unit": ln.pack_unit,
            "plates": plates, "need": r(ln.required_qty), "buffer": r(ln.buffer_pct, 3),
            "stock": r(ln.on_hand_qty), "pack": r(ln.pack_size), "price": r(ln.price_inr, 0),
            "packs": int(ln.packs_to_order), "value": r(ln.line_value_inr, 0), "days": int(ln.cover_days),
        })
    lines[sid] = sorted(rows, key=lambda d: -d["value"])

# ---- headcount history + forecast
hc = {}
for sid in data.sites["site_id"]:
    h = data.headcount[data.headcount["site_id"] == sid].tail(28)
    f = res.day_pax[res.day_pax["site_id"] == sid]
    hc[sid] = {
        "hist": [[d.strftime("%Y-%m-%d"), int(p)] for d, p in zip(h["date"], h["pax"])],
        "fc": [[d.strftime("%Y-%m-%d"), int(p), int(a)]
               for d, p, a in zip(f["date"], f["forecast_pax"], f["adjusted_pax"])],
    }

bt = backtest(data.headcount)
m = res.mapping
examples = []
for method in ["alias", "fuzzy", "review"]:
    for row in m[m["method"] == method].head(3).itertuples():
        examples.append({"ing": row.ingredient, "sku": None if pd.isna(row.sku_name) else row.sku_name,
                         "method": method, "conf": r(row.confidence, 0)})

out = {
    "orderDate": ORDER_DATE.strftime("%Y-%m-%d"),
    "delivery": res.window[0].strftime("%Y-%m-%d"),
    "sites": [
        {"id": s.site_id, "name": s.site_name, "city": s.city, "segment": s.segment,
         "pax": int(sm.pax_tomorrow), "lines": int(sm.order_lines), "value": r(sm.order_value_inr, 0),
         "belowMin": bool(sm.below_min_order)}
        for s, sm in zip(data.sites.itertuples(),
                         res.summary.set_index("site_id").loc[data.sites["site_id"]].reset_index().itertuples())
    ],
    "totals": {"pax": int(res.summary["pax_tomorrow"].sum()), "lines": int(res.summary["order_lines"].sum()),
               "value": r(res.summary["order_value_inr"].sum(), 0), "skus": len(data.catalog),
               "recipes": len(data.recipes)},
    "lines": lines,
    "headcount": hc,
    "backtest": {"model": r(bt["mape_model_pct"].mean()), "naive": r(bt["mape_naive_pct"].mean())},
    "matching": {"counts": {k: int(v) for k, v in m["method"].value_counts().items()}, "examples": examples},
    "whatsapp": whatsapp_text(res, "S01"),
}

dest = ROOT / "site" / "data.js"
dest.parent.mkdir(exist_ok=True)
dest.write_text("window.SITE_DATA = " + json.dumps(out, ensure_ascii=False) + ";\n", encoding="utf-8")
print(f"wrote {dest} ({dest.stat().st_size / 1024:.0f} KB)")
print(json.dumps({k: out[k] for k in ["totals", "backtest", "matching"]}, indent=1, ensure_ascii=False))
