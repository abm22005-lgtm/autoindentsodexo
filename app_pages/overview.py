import streamlit as st

from src import store
from src.ui import chain_for_line, engine, go, inr, metric, site_fmt

data, matcher, res, adjs, unparsed = engine()
delivery = res.window[0]
total_value = res.summary["order_value_inr"].sum()

with st.container(horizontal=True, gap="small"):
    st.badge("Sodexo India pilot rebuild", icon=":material/restaurant:", color="green")
    st.badge("Synthetic data", icon=":material/science:", color="gray")
st.title("Tomorrow's grocery order")
st.markdown(
    f"<p class='lede'>Every evening each cafeteria kitchen orders tomorrow's groceries. This tool drafts that order "
    f"from the headcount forecast, the menu and the store room, fills a supplier cart, and learns from what the "
    f"POS actually sold. Delivery on <b>{delivery:%A} {delivery.day} {delivery:%B}</b> for {len(res.summary)} kitchens.</p>",
    unsafe_allow_html=True)

m = st.columns(4)
metric(m[0], "Kitchens", len(res.summary), "kitchens")
metric(m[1], "People expected tomorrow", f"{int(res.summary['pax_tomorrow'].sum()):,}", "pax_tomorrow")
metric(m[2], "Products to order", f"{int(res.summary['order_lines'].sum()):,}", "products")
metric(m[3], "Order value", inr(total_value), "order_value")

# ------------------------------------------------------------------ the loop
st.subheader("The daily loop", icon=":material/autorenew:")
st.caption("Each step feeds the next. Open any step to see its numbers or change its inputs.")
orders = store.list_orders()
pending = sum(o["status"] == "Placed" for o in orders)
steps = [
    ("1", "Forecast headcount", "groups", f"{int(res.summary['pax_tomorrow'].sum()):,} people tomorrow", "headcount"),
    ("2", "Draft the order", "receipt_long", f"{int(res.summary['order_lines'].sum())} lines, {inr(total_value)}", "orders"),
    ("3", "Fill the cart", "shopping_cart", "Edit, then send to a supplier", "cart"),
    ("4", "Receive delivery", "local_shipping",
     f"{pending} order{'s' if pending != 1 else ''} awaiting delivery" if orders else "No orders placed yet", "cart"),
    ("5", "Sell on the POS", "point_of_sale", "Sales use up stock through the day", "pos"),
    ("6", "Close the day", "task_alt", "Actual headcount and stock feed tomorrow", "pos"),
]
loop = st.grid(6, min_column_width=150, gap="small", border=True)
for n, title, icon, line, page in steps:
    with loop.container(gap="xsmall"):
        st.markdown(f":material/{icon}: **{n} · {title}**")
        st.caption(line)
        go(page, "Open", icon=":material/arrow_forward:")

# ------------------------------------------------------------------ one line, in full
st.subheader("How one line of the order is worked out", icon=":material/calculate:")
c1, c2, _ = st.columns([1.3, 1.3, 2])
site_ids = res.summary["site_id"].tolist()
if st.session_state.get("site") not in site_ids:
    st.session_state["site"] = site_ids[0]
sid = c1.selectbox("Kitchen", site_ids, format_func=site_fmt(data), key="site", persist_state="session")
prods = res.order.loc[res.order["site_id"] == sid, "sku_name"].tolist()
if prods:
    prod = c2.selectbox("Product", prods, key="ov_prod",
                        index=next((i for i, p in enumerate(prods) if p.startswith("Onion")), 0))
    chain_for_line(data, res, sid, prod)
else:
    st.info("Nothing to order for this kitchen on this date.", icon=":material/info:")

st.subheader("What changes for the chef", icon=":material/compare_arrows:")
a, b = st.columns(2)
a.container(border=True, height="stretch").html("""<div class='compare'><h4>By hand, every evening</h4><ul>
    <li>Guess tomorrow's headcount from memory</li>
    <li>Multiply the menu by recipe quantities in a notebook</li>
    <li>Walk the store room to see what is left</li>
    <li>Type each item into the supplier app, translating <i>pyaz</i> into “Onion 1 kg”</li></ul></div>""")
b.container(border=True, height="stretch").html("""<div class='compare'><h4>With this tool</h4><ul>
    <li>Headcount is forecast from the last four weeks, and the chef adds notes for events</li>
    <li>Quantities come straight from the menu and recipes</li>
    <li>Stock is tracked from deliveries and POS sales, and packs are rounded up</li>
    <li>The cart is filled automatically; the manager checks it and sends it</li></ul></div>""")
