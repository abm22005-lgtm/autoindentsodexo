import time

import pandas as pd
import streamlit as st

from src import store
from src.ui import PAGES, engine, inr, site_picker

data, matcher, res, adjs, unparsed = engine()
cat = data.catalog.set_index("sku_id")
ss = st.session_state
ss.setdefault("store_cart", {})


def set_cart(new: dict):
    """Replace the cart and reset the quantity boxes so they show the new numbers."""
    ss["store_cart"] = dict(new)
    for sku in cat.index:
        ss[f"qty_{sku}"] = int(new.get(sku, 0))


if ss.pop("store_cart_reset", False):
    set_cart(ss["store_cart"])
if "store_pending" in ss:  # cart changes requested after the quantity boxes were drawn
    set_cart(ss.pop("store_pending"))

with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    st.title(store.DEMO_STORE_NAME, icon=":material/local_grocery_store:", width="content")
    st.badge("Demo store", icon=":material/science:", color="orange")
st.caption("A stand-in for a B2B grocery supplier, so the full loop can be shown end to end. "
           "Orders placed here are saved locally and never reach a real supplier.")

top = st.columns([1.3, 1.6, 1.2], vertical_alignment="bottom")
with top[0]:
    sid = site_picker(data, label="Deliver to", options=res.summary["site_id"])
with top[2]:
    if st.button("Fill cart from today's order", icon=":material/bolt:", type="primary", width="stretch"):
        c = store.build_cart(res, sid)
        set_cart({k: int(v) for k, v in zip(c["sku_id"], c["packs"])})
        ss["store_site"] = sid
        ss["store_autofill"] = True
        st.rerun()

# ?fill=S01 opens the store with that kitchen's order already in the cart (handy for demos)
qp_fill = st.query_params.get("fill")
if qp_fill in set(res.summary["site_id"]) and ss.get("store_qp_done") != qp_fill:
    c = store.build_cart(res, qp_fill)
    set_cart({k: int(v) for k, v in zip(c["sku_id"], c["packs"])})
    ss.update(store_qp_done=qp_fill, store_site=qp_fill)
    st.rerun()

# ------------------------------------------------------------------ autofill animation
if ss.pop("store_autofill", False) and ss["store_cart"]:
    with st.status(f"Filling the cart from {ss.get('store_site', sid)}'s order…", expanded=True) as status:
        bar = st.progress(0.0)
        items = list(ss["store_cart"].items())
        line = st.empty()
        for i, (sku, n) in enumerate(items, 1):
            line.caption(f"Added {n} × {cat.loc[sku, 'sku_name']}")
            bar.progress(i / len(items))
            time.sleep(0.02)
        status.update(label=f"Cart filled: {len(items)} products", state="complete", expanded=False)

# ------------------------------------------------------------------ catalogue + cart
shop, basket = st.columns([2.2, 1], gap="large")
with shop:
    q = top[1].text_input("Search the catalogue", placeholder="onion, dal, paneer…", key="store_q")
    cats = sorted(data.catalog["category"].unique())
    pick = st.pills("Category", cats, selection_mode="multi", key="store_cats", label_visibility="collapsed")
    items = data.catalog
    if q:
        items = items[items["sku_name"].str.contains(q, case=False, regex=False)]
    if pick:
        items = items[items["category"].isin(pick)]
    if items.empty:
        st.caption("No products match. Clear the search or the category filter.")
    grid = st.grid(3, min_column_width=200, gap="small", border=True, row_height="content")
    for r in items.itertuples():
        with grid.container(gap="xsmall"):
            st.markdown(f"**{r.sku_name}**")
            st.caption(f"{r.category} · {store.pack_label(r.pack_size, r.pack_unit)} · {inr(r.price_inr)}")
            if f"qty_{r.sku_id}" not in ss:
                ss[f"qty_{r.sku_id}"] = int(ss["store_cart"].get(r.sku_id, 0))
            n = st.number_input("Packs", 0, 999, key=f"qty_{r.sku_id}", label_visibility="collapsed")
            if n != ss["store_cart"].get(r.sku_id, 0):
                if n:
                    ss["store_cart"][r.sku_id] = int(n)
                else:
                    ss["store_cart"].pop(r.sku_id, None)

with basket:
    lines = [(k, v) for k, v in ss["store_cart"].items() if v and k in cat.index]
    total = sum(v * cat.loc[k, "price_inr"] for k, v in lines)
    with st.container(border=True):
        st.subheader("Your cart", icon=":material/shopping_cart:")
        if not lines:
            st.caption("Empty. Fill it from today's order or add products from the catalogue.")
        else:
            st.caption(f"{len(lines)} products for {data.sites.set_index('site_id').loc[sid, 'site_name']}")
            with st.container(height=360, gap="xsmall"):
                for k, v in sorted(lines, key=lambda x: cat.loc[x[0], "category"]):
                    a, b = st.columns([3, 1.3])
                    a.write(f"{v} × {cat.loc[k, 'sku_name']}")
                    b.write(f"{inr(v * cat.loc[k, 'price_inr'])}")
            st.metric("Total", inr(total))
            min_order = float(data.sites.set_index("site_id").loc[sid, "min_order_value_inr"])
            if total < min_order:
                st.warning(f"Minimum order is {inr(min_order)}.", icon=":material/warning:")

            @st.dialog("Place this demo order?", icon=":material/shopping_cart_checkout:")
            def confirm():
                st.write(f"{len(lines)} products, {sum(v for _, v in lines)} packs, **{inr(total)}**, "
                         f"delivered to {sid} on {res.window[0]:%a %d %b}.")
                st.caption("This is a demo store. The order is saved on this computer only.")
                if st.button("Place order", type="primary", icon=":material/check:", width="stretch"):
                    df = pd.DataFrame([{
                        "sku_id": k, "sku_name": cat.loc[k, "sku_name"],
                        "pack": store.pack_label(cat.loc[k, "pack_size"], cat.loc[k, "pack_unit"]),
                        "pack_size": float(cat.loc[k, "pack_size"]), "pack_unit": cat.loc[k, "pack_unit"],
                        "packs": int(v), "price": float(cat.loc[k, "price_inr"]),
                        "line_total": float(v * cat.loc[k, "price_inr"]),
                    } for k, v in lines])
                    order = store.place_demo_order(df, sid, data.sites.set_index("site_id").loc[sid, "site_name"],
                                                   res.window[0])
                    ss["store_pending"] = {}
                    ss["last_order"] = order["order_id"]
                    st.rerun()

            if st.button("Place demo order", type="primary", icon=":material/shopping_cart_checkout:",
                         width="stretch", disabled=total < min_order):
                confirm()
            if st.button("Empty cart", icon=":material/delete:", width="stretch", type="tertiary"):
                ss["store_pending"] = {}
                st.rerun()

if ss.get("last_order"):
    st.success(f"Order {ss['last_order']} placed. Mark it received on the Cart page when it arrives, "
               "and the store room updates.", icon=":material/check_circle:")
    st.page_link(PAGES["cart"], label="Go to deliveries", icon=":material/local_shipping:")
