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

from src import pos, store, trial  # noqa: E402
from src.chef_instructions import parse_instructions  # noqa: E402
from src.explain import EXPLAIN, SHEET_TITLES  # noqa: E402
from src.sheets import SHEETS  # noqa: E402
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
            "id": ln.sku_id, "packLabel": store.pack_label(ln.pack_size, ln.pack_unit),
            "search": store.search_term(ln.sku_name),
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

# ---- a simulated POS day for one kitchen, after its delivery is received
POS_SITE, SERVICE = "S01", res.window[0]
sales = pos.simulate_day(data, POS_SITE, SERVICE)
bills = sales.drop_duplicates("Invoice No.")
bins = pd.date_range(SERVICE + pd.Timedelta(hours=pos.DAY_START), SERVICE + pd.Timedelta(hours=pos.DAY_END), freq="15min")
per = (bills.set_index("Timestamp").groupby("Category").resample("15min")["Invoice No."].count()
       .unstack(0).reindex(bins, fill_value=0).fillna(0).astype(int))
rev = sales.set_index("Timestamp")["Total"].resample("15min").sum().reindex(bins, fill_value=0)
items = sales.set_index("Timestamp")["Qty"].resample("15min").sum().reindex(bins, fill_value=0)
cart = store.build_cart(res, POS_SITE)
delivered = dict(zip(cart["sku_id"], cart["packs"] * cart["pack_size"]))
by_sku = pos.usage_by_sku(pos.usage(sales, data.recipes), data, POS_SITE, matcher)
by_sku["opening"] = by_sku["on_hand"] + by_sku["sku_id"].map(delivered).fillna(0)
by_sku = by_sku.sort_values("consumed", ascending=False).head(10)
# cumulative usage per 15 minutes for the top products, so the replay can drain the bars
use_t = {}
for b in bins:
    u = pos.usage_by_sku(pos.usage(pos.feed_until(sales, b + pd.Timedelta(minutes=15)), data.recipes),
                         data, POS_SITE, matcher).set_index("sku_id")["consumed"]
    for sku in by_sku["sku_id"]:
        use_t.setdefault(sku, []).append(r(u.get(sku, 0), 0))
pos_day = {
    "site": POS_SITE, "date": SERVICE.strftime("%Y-%m-%d"),
    "forecast": pos.expected_pax(data, POS_SITE, SERVICE), "actual": pos.actual_pax(sales, data.take_rates),
    "times": [b.strftime("%H:%M") for b in bins],
    "meals": {m: per[m].tolist() for m in ["Breakfast", "Lunch", "Snacks"] if m in per},
    "revenue": [r(x, 0) for x in rev], "items": [int(x) for x in items],
    "bills": int(bills.shape[0]), "sold": int(sales["Qty"].sum()), "sales": r(sales["Total"].sum(), 0),
    "sample": sales.head(8).assign(Timestamp=lambda d: d["Timestamp"].dt.strftime("%H:%M"))
              [["Invoice No.", "Timestamp", "Item Name", "Category", "Qty", "Total"]].values.tolist(),
    "stock": [{"sku": x.sku_name, "unit": x.pack_unit, "opening": r(x.opening, 0), "used": use_t[x.sku_id]}
              for x in by_sku.itertuples()],
}

# ---- trial basket: per-person need for the delivery day, so the site can scale it by people
basket = trial.load_basket()
tb = trial.trial_basket(data, matcher, res.window[0], 1, basket)
pp = trial.per_person_need(data, matcher, res.window[0], basket["sku_id"]).set_index("sku_id")
trial_out = {
    "platform": basket["platform"].iloc[0], "location": basket["location"].iloc[0],
    "checked": basket["checked_on"].max().strftime("%Y-%m-%d"), "day": res.window[0].strftime("%Y-%m-%d"),
    "items": [{"id": x.sku_id, "name": x.product_name, "pack": x.pack, "size": r(x.pack_size, 0), "unit": x.pack_unit,
               "price": r(x.price_inr, 0), "url": x.url, "pp": r(pp.loc[x.sku_id, "gross_pp"], 3) if x.sku_id in pp.index else 0,
               "dishes": x.dishes, "qc": r(x.qc_per_kg, 1), "bulk": r(x.bulk_per_kg, 1)}
              for x in tb.itertuples()],
}

# ---- the sheets behind it all
sheets_meta = []
for key, sh in SHEETS.items():
    df = pd.read_csv(ROOT / "data" / sh.file)
    sheets_meta.append({"key": key, "title": sh.title, "file": sh.file, "drives": sh.drives, "rows": len(df),
                        "columns": list(df.columns), "head": df.head(5).astype(str).values.tolist()})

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
    "pos": pos_day,
    "trial": trial_out,
    "sheets": sheets_meta,
    "explain": EXPLAIN,
    "sheetTitles": SHEET_TITLES,
    "suppliers": store.SUPPLIERS,
}

dest = ROOT / "site" / "data.js"
dest.parent.mkdir(exist_ok=True)
dest.write_text("window.SITE_DATA = " + json.dumps(out, ensure_ascii=False) + ";\n", encoding="utf-8")
print(f"wrote {dest} ({dest.stat().st_size / 1024:.0f} KB)")
print(json.dumps({k: out[k] for k in ["totals", "backtest"]}, ensure_ascii=False), "pos:", pos_day["bills"], pos_day["actual"])
