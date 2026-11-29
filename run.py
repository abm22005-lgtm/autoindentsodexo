"""
Command-line run: generate orders for all sites and write outputs/.

    python run.py                                  # today = 2026-11-29 (demo date)
    python run.py --date 2026-11-29 --scope perishable
    python run.py --notes "add 120 pax lunch friday S05; site 2 closed saturday"
"""
import argparse

import pandas as pd

from src.chef_instructions import adjustments_frame, parse_instructions
from src.config import DRY_COVER_DAYS, OUTPUT_DIR, PERISHABLE_COVER_DAYS
from src.data_loader import load_data
from src.exporters import cart_csv, excel_bytes, whatsapp_text
from src.order_engine import build_orders

DEMO_NOTES = "add 120 pax lunch friday S05; S03 event +200 on wed; site 2 closed saturday"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-11-29", help="order date (delivery = next day)")
    ap.add_argument("--scope", default="both", choices=["both", "perishable", "dry"])
    ap.add_argument("--perishable-days", type=int, default=PERISHABLE_COVER_DAYS)
    ap.add_argument("--dry-days", type=int, default=DRY_COVER_DAYS)
    ap.add_argument("--notes", default=DEMO_NOTES, help="chef notes, ';' separated")
    a = ap.parse_args()

    data = load_data()
    od = pd.Timestamp(a.date)
    window = [od + pd.Timedelta(days=i) for i in range(1, max(a.perishable_days, a.dry_days) + 1)]
    adjs, unparsed = parse_instructions(a.notes, window, od)
    res = build_orders(data, od, adjustments=adjs, perishable_days=a.perishable_days,
                       dry_days=a.dry_days, scope=a.scope)

    OUTPUT_DIR.mkdir(exist_ok=True)
    (OUTPUT_DIR / f"orders_{od:%Y%m%d}.xlsx").write_bytes(excel_bytes(res))
    for site in res.summary["site_id"]:
        (OUTPUT_DIR / f"whatsapp_{site}_{od:%Y%m%d}.txt").write_text(whatsapp_text(res, site), encoding="utf-8")
        (OUTPUT_DIR / f"cart_{site}_{od:%Y%m%d}.csv").write_text(cart_csv(res, site), encoding="utf-8")

    print(f"Order date {od.date()} | delivery {res.window[0].date()} | scope={a.scope}")
    if adjs:
        print("\nChef adjustments applied:")
        print(adjustments_frame(adjs)[["site_id", "date", "action", "value", "meal", "source_text"]].to_string(index=False))
    if unparsed:
        print("\nCould not parse:", unparsed)
    print("\n" + res.summary[["site_id", "site_name", "pax_tomorrow", "order_lines", "order_value_inr", "below_min_order"]].to_string(index=False))
    print(f"\nTotal order value: ₹{res.summary['order_value_inr'].sum():,.0f}")
    if len(res.review):
        print(f"Needs review (not in catalog): {', '.join(res.review['ingredient'])}")
    print(f"\nFiles written to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
