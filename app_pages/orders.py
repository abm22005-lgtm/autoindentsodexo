import pandas as pd
import streamlit as st

from src.exporters import excel_bytes, whatsapp_text
from src.ui import chain_for_line, day, engine, go, inr, metric, site_picker

data, matcher, res, adjs, unparsed = engine()
delivery = res.window[0]

st.title("Kitchen order", icon=":material/receipt_long:")
k1, _ = st.columns([1.3, 3])
with k1:
    sid = site_picker(data, options=res.summary["site_id"])
s = res.summary[res.summary["site_id"] == sid].iloc[0]
o = res.order[res.order["site_id"] == sid]

m = st.columns(4)
metric(m[0], "Delivery", day(delivery), "delivery")
metric(m[1], "People tomorrow", f"{int(s['pax_tomorrow']):,}", "pax_tomorrow")
metric(m[2], "Products", int(s["order_lines"]), "products")
metric(m[3], "Order value", inr(s["order_value_inr"]), "order_value")
if s["below_min_order"]:
    st.warning(f"This order is under the supplier's minimum of {inr(s['min_order_value_inr'])}. "
               "Add it to the next order.", icon=":material/warning:")

st.caption("Click a row to see how that line is worked out.")
big = o["pack_unit"].isin(["g", "ml"])
div = big.map({True: 1000, False: 1})
table = pd.DataFrame({
    "Product": o["sku_name"], "Chef's name": o["ingredients"], "Type": o["category"],
    "Unit": o["pack_unit"].map({"g": "kg", "ml": "L", "pcs": "pcs"}),
    "Needed": o["required_qty"] / div, "In store": o["on_hand_qty"] / div, "To buy": o["net_qty"] / div,
    "Packs": o["packs_to_order"], "Cost": o["line_value_inr"],
}).reset_index(drop=True)
sel = st.dataframe(table, hide_index=True, height=380, on_select="rerun", selection_mode="single-row",
                   key="order_table", alt=f"Order lines for {sid}", column_config={
                       "Needed": st.column_config.NumberColumn(format="%.1f", help="For the coming days' menu, before buffer"),
                       "In store": st.column_config.NumberColumn(format="%.1f", help="From the stock sheet"),
                       "To buy": st.column_config.NumberColumn(format="%.1f", help="Needed + trimming buffer − in store"),
                       "Packs": st.column_config.NumberColumn(help="Supplier packs, rounded up"),
                       "Cost": st.column_config.NumberColumn("Cost (₹)", format="localized"),
                   })

prods = table["Product"].tolist()
rows = sel.selection.rows if sel else []
default = rows[0] if rows else next((i for i, p in enumerate(prods) if p.startswith("Onion")), 0)
st.subheader("Check any line", icon=":material/calculate:")
pc, _ = st.columns([1.3, 3])
if prods:
    pick = pc.selectbox("Product", prods, index=default, key=f"ko_prod_{sid}_{default}")
    chain_for_line(data, res, sid, pick, breakdown=True)

st.subheader("Send the order", icon=":material/send:")
c1, c2 = st.columns([3, 2], gap="large")
with c1:
    st.code(whatsapp_text(res, sid), language=None, height=300)
    st.caption("Copy with the icon at the top right of the box and paste into WhatsApp.")
with c2:
    go("cart", "Open the cart for this kitchen", icon=":material/shopping_cart:")
    st.download_button("Download report for all kitchens (Excel)", excel_bytes(res),
                       f"orders_{res.order_date:%Y%m%d}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       icon=":material/table_view:", width="stretch")
