import pandas as pd
import streamlit as st

from src import store, trial_ui
from src.exporters import whatsapp_text
from src.sheets import data_version
from src.ui import PAGES, day, engine, get_data, inr, metric, site_picker

data, matcher, res, adjs, unparsed = engine()
delivery = res.window[0]

st.title("Cart & checkout", icon=":material/shopping_cart:")
bucket = st.segmented_control(
    "Bucket", [":material/local_shipping: Bulk order", ":material/shopping_basket: Trial basket"],
    default=":material/local_shipping: Bulk order", key="cart_bucket", persist_state="session",
    help="Bulk order: the kitchen's full order at supplier pack sizes. "
         "Trial basket: 12 items in household packs, linked to real quick-commerce products.")
if bucket and "Trial" in bucket:
    trial_ui.render(data, matcher, res)
    st.stop()
st.caption("The cart is filled from the kitchen's order. Change any quantity, then send it on one of three ways. "
           "When the delivery arrives, mark it received so the store room is up to date for the POS.")

c, _ = st.columns([1.3, 3])
with c:
    sid = site_picker(data, options=res.summary["site_id"])
site_name = data.sites.set_index("site_id").loc[sid, "site_name"]
base = store.build_cart(res, sid)

if base.empty:
    st.info("Nothing to order for this kitchen on this date. Try another kitchen or order date.", icon=":material/info:")
    st.stop()

# ------------------------------------------------------------------ editable cart
st.subheader(f"Cart for {site_name}", icon=":material/list_alt:")
st.caption("Edit the Packs column. Set a line to 0 to drop it.")
edited = st.data_editor(
    base[["sku_name", "category", "pack", "packs", "price", "line_total", "for"]],
    key=f"cart_editor_{sid}_{res.order_date:%Y%m%d}", hide_index=True, num_rows="fixed",
    disabled=["sku_name", "category", "pack", "price", "line_total", "for"], alt=f"Editable cart for {sid}",
    column_config={
        "sku_name": "Product", "category": "Type", "pack": "Pack",
        "packs": st.column_config.NumberColumn("Packs", min_value=0, step=1, help="Rounded up from the order"),
        "price": st.column_config.NumberColumn("Price (₹)", format="localized"),
        "line_total": st.column_config.NumberColumn("Total at draft (₹)", format="localized"),
        "for": st.column_config.TextColumn("Chef's name", help="The recipe ingredients this product covers"),
    })
cart = store.recompute(base.assign(packs=edited["packs"].to_numpy()))
changed = int((edited["packs"].to_numpy() != base["packs"].to_numpy()).sum())

m = st.columns(4)
metric(m[0], "Delivery", day(delivery), "delivery")
metric(m[1], "Products", len(cart), "products")
metric(m[2], "Packs", f"{int(cart['packs'].sum()):,}", "packs")
metric(m[3], "Cart total", inr(cart["line_total"].sum()), "order_value",
       delta=f"{changed} line{'s' if changed != 1 else ''} edited" if changed else None, delta_color="off")

# ------------------------------------------------------------------ three ways out
st.subheader("Send it", icon=":material/send:")
t_store, t_links, t_file = st.tabs([":material/local_grocery_store: Demo store (fills itself)",
                                    ":material/open_in_new: Supplier search links",
                                    ":material/download: Bulk upload file"])
with t_store:
    st.write(f"Open **{store.DEMO_STORE_NAME}**, a demo B2B store, with this cart already filled. "
             "You can review it there and place a demo order. Nothing is sent to a real supplier.")
    if st.button(f"Fill the cart in {store.DEMO_STORE_NAME}", type="primary", icon=":material/bolt:"):
        st.session_state["store_cart"] = dict(zip(cart["sku_id"], cart["packs"].astype(int)))
        st.session_state["store_site"] = sid
        st.session_state["store_autofill"] = True
        st.session_state["store_cart_reset"] = True
        st.switch_page(PAGES["store"])
with t_links:
    st.write("Each link opens that supplier's own search for the product, so you can add it to your real cart "
             "there. None of these apps offers a public API to fill a cart automatically.")
    links = pd.DataFrame({"Product": cart["sku_name"], "Packs": cart["packs"]})
    for name in store.SUPPLIERS:
        links[name] = [store.search_links(t)[name] for t in cart["search"]]
    st.dataframe(links, hide_index=True, alt="Supplier search links for each product", column_config={
        name: st.column_config.LinkColumn(name, display_text="Search ↗") for name in store.SUPPLIERS})
with t_file:
    st.write("A file in the shape B2B portals accept for bulk ordering, plus the WhatsApp text for the supplier's "
             "sales rep.")
    a, b = st.columns(2)
    a.download_button("Download bulk upload file (CSV)", store.bulk_upload_csv(cart),
                      f"cart_{sid}_{res.order_date:%Y%m%d}.csv", "text/csv", icon=":material/download:",
                      width="stretch", type="primary")
    with b.popover("WhatsApp text", icon=":material/chat:", width="stretch"):
        st.code(whatsapp_text(res, sid), language=None)

for name in store.SUPPLIERS:
    if store.SupplierConnector(name).configured():
        st.success(f"{name} API key found. Direct ordering can be switched on in src/store.py.", icon=":material/link:")

# ------------------------------------------------------------------ orders + receiving
st.subheader("Orders and deliveries", icon=":material/local_shipping:")
orders = [o for o in store.list_orders() if o["site_id"] == sid]
if not orders:
    st.caption("No orders placed for this kitchen yet. Orders placed in the demo store show up here.")
for o in orders:
    with st.container(border=True):
        a, b, c = st.columns([2.2, 1.4, 1.2], vertical_alignment="center")
        a.markdown(f"**{o['order_id']}** · {o['items']} products, {o['packs']} packs")
        a.caption(f"Placed {o['placed_at'].replace('T', ' ')} · delivery {o['delivery']}")
        b.markdown(f"**{inr(o['total_inr'])}**")
        if o["status"] == "Received":
            b.badge("Received", icon=":material/check:", color="green")
            c.caption(f"Added to stock {o.get('received_at', '').replace('T', ' ')}")
        else:
            b.badge("Awaiting delivery", icon=":material/schedule:", color="orange")
            if c.button("Mark received", key=f"recv_{o['order_id']}", icon=":material/inventory:", width="stretch",
                        help="Adds every pack to this kitchen's stock on hand"):
                n = store.receive_order(o, get_data(data_version()))
                st.toast(f"{n} products added to the store room", icon=":material/inventory:")
                st.rerun()
