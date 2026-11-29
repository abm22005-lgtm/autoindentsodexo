"""Output formats: Excel workbook, Hyperpure cart CSV, WhatsApp-ready summary."""
from __future__ import annotations

import io

import pandas as pd

from .order_engine import OrderResult

ORDER_COLS = [
    "site_id", "site_name", "sku_id", "sku_name", "category", "ingredients", "cover_days",
    "required_qty", "buffer_pct", "gross_qty", "on_hand_qty", "net_qty", "pack_size", "pack_unit",
    "packs_to_order", "order_qty", "price_inr", "line_value_inr", "match_method", "min_confidence",
]


def _fmt_qty(qty: float, unit: str) -> str:
    if unit == "g":
        return f"{qty / 1000:.1f} kg" if qty >= 1000 else f"{qty:.0f} g"
    if unit == "ml":
        return f"{qty / 1000:.1f} L" if qty >= 1000 else f"{qty:.0f} ml"
    return f"{qty:.0f} pcs"


def excel_bytes(res: OrderResult) -> bytes:
    buf = io.BytesIO()
    consolidated = (
        res.order.groupby(["sku_id", "sku_name", "category", "pack_unit"], as_index=False)
        .agg(packs=("packs_to_order", "sum"), value_inr=("line_value_inr", "sum"), sites=("site_id", "nunique"))
        .sort_values(["category", "sku_name"])
    )
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        res.summary.to_excel(xw, sheet_name="Site Summary", index=False)
        res.order[ORDER_COLS].to_excel(xw, sheet_name="Order Lines", index=False)
        consolidated.to_excel(xw, sheet_name="Consolidated by SKU", index=False)
        res.review.to_excel(xw, sheet_name="Review Queue", index=False)
        res.day_pax.to_excel(xw, sheet_name="Headcount Forecast", index=False)
        res.mapping.to_excel(xw, sheet_name="SKU Mapping", index=False)
        for ws in xw.book.worksheets:
            ws.freeze_panes = "A2"
            for col in ws.columns:
                width = max(len(str(c.value or "")) for c in col[:200])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 45)
    return buf.getvalue()


def cart_csv(res: OrderResult, site_id: str) -> str:
    """Flat cart list in the shape a buyer enters on the Hyperpure app."""
    o = res.order[res.order["site_id"] == site_id]
    return o[["sku_id", "sku_name", "packs_to_order", "price_inr", "line_value_inr"]].to_csv(index=False)


def whatsapp_text(res: OrderResult, site_id: str) -> str:
    o = res.order[res.order["site_id"] == site_id]
    s = res.summary[res.summary["site_id"] == site_id].iloc[0]
    delivery = res.window[0]
    lines = [
        f"*Indent – {s['site_name']}*",
        f"Delivery: {delivery:%a %d %b %Y} | Pax tomorrow: {int(s['pax_tomorrow'])}",
        "",
    ]
    for cat, grp in o.groupby("category"):
        lines.append(f"_{cat}_")
        for r in grp.itertuples():
            lines.append(f"• {r.sku_name} × {r.packs_to_order}  ({_fmt_qty(r.net_qty, r.pack_unit)} needed)")
        lines.append("")
    lines.append(f"*Total: ₹{s['order_value_inr']:,.0f}* | {int(s['order_lines'])} items")
    if s["below_min_order"]:
        lines.append(f"⚠️ Below min order value ₹{s['min_order_value_inr']:,.0f} – club with next order")
    if len(res.review):
        lines.append(f"⚠️ {len(res.review)} item(s) not in catalog – buy locally: " + ", ".join(res.review["ingredient"]))
    return "\n".join(lines)
