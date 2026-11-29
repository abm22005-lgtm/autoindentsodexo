"""
Streamlit front-end for site chefs and unit managers.
    python -m streamlit run app.py
"""
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from src import llm
from src.chef_instructions import adjustments_frame, parse_instructions
from src.config import DRY_COVER_DAYS, PERISHABLE_COVER_DAYS
from src.data_loader import load_data
from src.exporters import cart_csv, excel_bytes, whatsapp_text
from src.forecast import backtest
from src.order_engine import build_orders
from src.sku_matcher import SkuMatcher, save_alias

STATIC = Path(__file__).parent / "static"
st.set_page_config(page_title="Auto-Indent · Tomorrow's grocery order", page_icon=str(STATIC / "logo-icon.svg"),
                   layout="wide", initial_sidebar_state="collapsed")
st.logo(str(STATIC / "logo.svg"), icon_image=str(STATIC / "logo-icon.svg"), size="large")

# ---------------------------------------------------------------- design tokens
INK, LEAF, SAGE, LINE, MUTED, TURMERIC, CHILI = (
    "#17231C", "#2E6B45", "#F0F3EE", "#DCE2D8", "#55635A", "#B7861A", "#A63D28")

st.html(f"""
<style>
  .lede {{ color: {MUTED}; font-size: 1.06rem; line-height: 1.6; margin: -.4rem 0 .6rem; max-width: 72ch; }}
  .note {{ color: {MUTED}; font-size: .92rem; max-width: 72ch; margin: -.25rem 0 1rem; }}

  /* the calculation chain: the one bold element */
  .chain {{ display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); border-top: 2px solid {INK};
            margin: .25rem 0 1.25rem; font-variant-numeric: tabular-nums; }}
  .step {{ padding: .9rem .9rem .2rem 0; border-right: 1px solid {LINE}; margin-right: .9rem; }}
  .step:last-child {{ border-right: none; }}
  .op {{ color: {LEAF}; font-weight: 700; font-size: 1.05rem; display: block; height: 1.3rem; }}
  .val {{ font-size: 1.85rem; font-weight: 800; letter-spacing: -.02em; line-height: 1.15; display: block;
          overflow-wrap: anywhere; }}
  .step.result .val {{ color: {LEAF}; }}
  .lbl {{ color: {MUTED}; font-size: .86rem; line-height: 1.35; display: block; margin-top: .35rem; }}
  @media (max-width: 900px) {{
    .chain {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .step {{ border-right: none; border-bottom: 1px solid {LINE}; }}
  }}
  .compare h4 {{ font-size: 1rem; margin-bottom: .3rem; }}
  .compare ul {{ padding-left: 1.1rem; color: {INK}; }}
  .compare li {{ margin-bottom: .3rem; }}
  .pill {{ display:inline-block; padding: .05rem .5rem; border-radius: 999px; font-size: .8rem;
           background: #F6EDD8; color: #7A5A0E; }}
</style>
""")


# ---------------------------------------------------------------- helpers
def inr(x: float) -> str:
    x = float(x)
    if x >= 1e7:
        return f"₹{x / 1e7:.2f} Cr"
    if x >= 1e5:
        return f"₹{x / 1e5:.2f} lakh"
    return f"₹{x:,.0f}"


def qty_txt(q: float, unit: str) -> str:
    def trim(v):
        return f"{v:,.1f}".removesuffix(".0")
    if unit == "g":
        return f"{trim(q / 1000)} kg" if q >= 1000 else f"{q:,.0f} g"
    if unit == "ml":
        return f"{trim(q / 1000)} L" if q >= 1000 else f"{q:,.0f} ml"
    return f"{q:,.0f} pcs"


def day(d) -> str:
    """'Mon 30 Nov' without the %-d directive (not supported on Windows)."""
    return f"{d:%a} {d.day} {d:%b}"


def note(text: str):
    st.markdown(f"<p class='note'>{text}</p>", unsafe_allow_html=True)


def style_fig(fig, height=320):
    fig.update_layout(
        height=height, margin=dict(l=0, r=0, t=8, b=0), plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Schibsted Grotesk, sans-serif", color=INK, size=13),
        legend=dict(title=None, orientation="h", y=1.08, x=0),
        hoverlabel=dict(font_family="Schibsted Grotesk, sans-serif"),
    )
    fig.update_xaxes(showgrid=False, linecolor=LINE, ticks="", title=None)
    fig.update_yaxes(gridcolor="#E9EEE7", zeroline=False, linecolor=LINE, ticks="")
    return fig


@st.cache_data
def get_data():
    return load_data()


@st.cache_resource
def get_matcher(_aliases_len: int):
    d = get_data()
    return SkuMatcher(d.catalog, d.aliases)


data = get_data()
matcher = get_matcher(len(data.aliases))
SITE_NAME = dict(zip(data.sites["site_id"], data.sites["site_name"]))
site_fmt = lambda s: f"{s}  {SITE_NAME.get(s, 'All kitchens')}"  # noqa: E731

# ---------------------------------------------------------------- sidebar: advanced only
with st.sidebar:
    st.subheader("Advanced", icon=":material/tune:")
    perishable_days = st.slider("Days covered by a fresh order", 1, 3, PERISHABLE_COVER_DAYS,
                                help="Vegetables, dairy, meat and eggs are ordered every day or two.")
    dry_days = st.slider("Days covered by a dry-stores order", 3, 14, DRY_COVER_DAYS,
                         help="Atta, rice, dal, spices and oil are topped up once a week.")
    st.divider()
    if llm.available():
        st.caption(f"AI fallback is on ({llm.provider()}).")
    else:
        st.caption("AI fallback is off. Matching and note-reading run on built-in rules. "
                   "Add a Gemini or Claude key to `.env` to turn it on.")

# ---------------------------------------------------------------- header + global controls
with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    st.badge("Sodexo India pilot rebuild", icon=":material/restaurant:", color="green")
    st.badge("Synthetic data", icon=":material/science:", color="gray")
    st.badge("AI fallback on" if llm.available() else "Rules only", icon=":material/auto_awesome:",
             color="violet" if llm.available() else "gray")
st.title("Tomorrow's grocery order")
lede_slot = st.empty()
h1, h2, _ = st.columns([1, 1.4, 2.6], vertical_alignment="bottom")
order_date = pd.Timestamp(h1.date_input("Order placed on", pd.Timestamp("2026-11-29"), format="DD/MM/YYYY"))
scope_choice = h2.segmented_control("What to order", ["Fresh", "Dry stores", "Both"], default="Both",
                                    help="Fresh: vegetables, dairy, meat. Dry stores: staples, spices, oil.")
scope = {"Fresh": "perishable", "Dry stores": "dry"}.get(scope_choice or "Both", "both")

window = [order_date + pd.Timedelta(days=i) for i in range(1, max(perishable_days, dry_days) + 1)]
DEFAULT_NOTES = "add 120 pax lunch friday S05\nS03 event +200 on wed\nsite 2 closed saturday"
notes = st.session_state.get("notes", DEFAULT_NOTES)
adjs, unparsed = parse_instructions(notes, window, order_date)
res = build_orders(data, order_date, adjustments=adjs, perishable_days=perishable_days,
                   dry_days=dry_days, matcher=matcher, scope=scope)
delivery = res.window[0]
total_value = res.summary["order_value_inr"].sum()
total_pax = int(res.summary["pax_tomorrow"].sum())

lede_slot.markdown(
    f"<p class='lede'>Each cafeteria kitchen needs its groceries ordered every evening. This tool works out the "
    f"order from tomorrow's headcount, the menu and the store room. Delivery on "
    f"<b>{delivery:%A} {delivery.day} {delivery:%B}</b> for {len(res.summary)} kitchens.</p>",
    unsafe_allow_html=True,
)
tab_over, tab_head, tab_kitchen, tab_all, tab_names, tab_time = st.tabs(
    [":material/dashboard: Overview", ":material/groups: Headcount", ":material/shopping_cart: Kitchen order",
     ":material/storefront: All kitchens", ":material/link: Name matching", ":material/schedule: Time saved"])


def chain_for(site_id: str, sku_name: str):
    """Render the six-step calculation for one order line."""
    o = res.order[(res.order["site_id"] == site_id) & (res.order["sku_name"] == sku_name)]
    if o.empty:
        st.write("Nothing to order for this product.")
        return None
    line = o.iloc[0]
    ings = line["ingredients"].split(", ")
    last_day = order_date + pd.Timedelta(days=int(line["cover_days"]))
    mp = res.meal_pax[(res.meal_pax["site_id"] == site_id) & (res.meal_pax["date"] <= last_day)].copy()
    mp["dow"] = mp["date"].dt.day_of_week
    det = (mp.merge(data.menu, on=["dow", "meal"])
             .merge(data.recipes[data.recipes["ingredient"].isin(ings)], on="dish"))
    det["plates"] = (det["pax"] * det["share"]).round().astype(int)
    det["total"] = det["plates"] * det["qty_per_portion"]
    u = line["pack_unit"]
    days = int(line["cover_days"])
    steps = [
        ("", f"{det['plates'].sum():,}", f"plates over the next {days} day{'s' if days > 1 else ''} use it"),
        ("×", qty_txt(line["required_qty"], u), "needed, at the recipe's quantity per plate"),
        ("+", f"{line['buffer_pct']:.0%}", f"for trimming and spillage, {qty_txt(line['gross_qty'], u)} in all"),
        ("−", qty_txt(line["on_hand_qty"], u), "already in the store room"),
        ("÷", f"{int(line['packs_to_order'])} packs", f"of {qty_txt(line['pack_size'], u)}, always rounded up"),
        ("=", inr(line["line_value_inr"]), f"at ₹{int(line['price_inr'])} a pack"),
    ]
    html = "<div class='chain'>" + "".join(
        f"<div class='step{' result' if i == len(steps) - 1 else ''}'><span class='op'>{op}</span>"
        f"<span class='val'>{val}</span><span class='lbl'>{lbl}</span></div>"
        for i, (op, val, lbl) in enumerate(steps)) + "</div>"
    st.html(html)
    return det, u


# ================================================================ Overview
with tab_over:
    m = st.columns(4)
    m[0].metric("Kitchens", len(res.summary), border=True)
    m[1].metric("People expected tomorrow", f"{total_pax:,}", border=True)
    m[2].metric("Products to order", f"{int(res.summary['order_lines'].sum()):,}", border=True)
    m[3].metric("Order value", inr(total_value), border=True)

    st.subheader("How one line of the order is worked out", icon=":material/calculate:")
    c1, c2, _ = st.columns([1.3, 1.3, 2])
    ov_site = c1.selectbox("Kitchen", res.summary["site_id"], format_func=site_fmt, key="ov_site")
    prods = res.order.loc[res.order["site_id"] == ov_site, "sku_name"].tolist()
    ov_prod = c2.selectbox("Product", prods, key="ov_prod",
                           index=next((i for i, p in enumerate(prods) if p.startswith("Onion")), 0))
    chain_for(ov_site, ov_prod)

    st.subheader("What changes for the chef", icon=":material/compare_arrows:")
    a, b = st.columns(2, gap="medium")
    a.container(border=True, height="stretch").html("""<div class='compare'><h4>By hand, every evening</h4><ul>
        <li>Guess tomorrow's headcount from memory</li>
        <li>Multiply the menu by recipe quantities in a notebook</li>
        <li>Walk the store room to see what is left</li>
        <li>Type each item into the supplier app, translating <i>pyaz</i> into “Onion 1 kg”</li></ul></div>""")
    b.container(border=True, height="stretch").html("""<div class='compare'><h4>With this tool</h4><ul>
        <li>Headcount is forecast from the last four weeks, and the chef adds notes for events</li>
        <li>Quantities come straight from the menu and recipes</li>
        <li>Stock is subtracted and packs are rounded up</li>
        <li>The chef checks the draft and sends it on WhatsApp or as a cart file</li></ul></div>""")

# ================================================================ Headcount
with tab_head:
    st.subheader("How many people will eat", icon=":material/groups:")
    note("The forecast averages the same weekday over the last four weeks, ignoring the busiest and quietest day. "
         "Chefs add what the history can't know, in plain words.")
    left, right = st.columns([1, 2], gap="large")
    with left:
        st.text_area("Chef's notes, one per line", value=DEFAULT_NOTES, key="notes", height=150,
                     help="For example: S01 closed tomorrow, S04 add 50 lunch monday, S06 reduce 10% friday")
        if adjs:
            a = adjustments_frame(adjs)
            change = []
            for act, v in zip(a["action"], a["value"]):
                change.append({"closed": "Closed", "add": f"{v:+.0f} people", "pct": f"{v:+.0f}%",
                               "set": f"{v:.0f} people"}[act])
            st.dataframe(pd.DataFrame({
                "Kitchen": a["site_id"], "Day": a["date"].map(day),
                "Meal": a["meal"].fillna("All meals"), "Change": change,
            }), hide_index=True, width="stretch")
        for u in unparsed:
            st.warning(f"“{u}” wasn't understood. Give a kitchen, a day and a number, or the word closed.",
                       icon=":material/help:")
    with right:
        sid = st.selectbox("Kitchen", res.summary["site_id"], format_func=site_fmt, key="fc_site")
        fc = res.day_pax[res.day_pax["site_id"] == sid]
        hist = data.headcount[data.headcount["site_id"] == sid][["date", "pax"]].tail(28).assign(series="Last 4 weeks")
        plot_df = pd.concat([
            hist,
            fc[["date", "forecast_pax"]].rename(columns={"forecast_pax": "pax"}).assign(series="Forecast"),
            fc[["date", "adjusted_pax"]].rename(columns={"adjusted_pax": "pax"}).assign(series="With chef's notes"),
        ])
        fig = px.line(plot_df, x="date", y="pax", color="series", line_dash="series", markers=True,
                      labels={"pax": "People"},
                      color_discrete_map={"Last 4 weeks": "#9AA89F", "Forecast": INK, "With chef's notes": LEAF},
                      line_dash_map={"Last 4 weeks": "solid", "Forecast": "dot", "With chef's notes": "solid"})
        fig.update_traces(marker_size=5)
        st.plotly_chart(style_fig(fig, 340), width="stretch")

    bt = backtest(data.headcount)
    with st.expander(f"Forecast accuracy: off by {bt['mape_model_pct'].mean():.1f}% on average", icon=":material/query_stats:"):
        note(f"Tested on the last two weeks of history. Copying last week's number would be off by "
             f"{bt['mape_naive_pct'].mean():.1f}%.")
        st.dataframe(bt, hide_index=True, width="content", column_config={
            "site_id": "Kitchen",
            "mape_model_pct": st.column_config.NumberColumn("This forecast", format="%.1f%%"),
            "mape_naive_pct": st.column_config.NumberColumn("Same as last week", format="%.1f%%"),
        })

# ================================================================ Kitchen order
with tab_kitchen:
    k1, _ = st.columns([1.3, 3])
    sid = k1.selectbox("Kitchen", res.summary["site_id"], format_func=site_fmt, key="order_site")
    s = res.summary[res.summary["site_id"] == sid].iloc[0]
    o = res.order[res.order["site_id"] == sid]

    m = st.columns(4)
    m[0].metric("Delivery", day(delivery), border=True)
    m[1].metric("People tomorrow", f"{int(s['pax_tomorrow']):,}", border=True)
    m[2].metric("Products", int(s["order_lines"]), border=True)
    m[3].metric("Order value", inr(s["order_value_inr"]), border=True)
    if s["below_min_order"]:
        st.warning(f"This order is under the supplier's minimum of {inr(s['min_order_value_inr'])}. "
                   "Add it to the next order.", icon=":material/warning:")

    big = o["pack_unit"].isin(["g", "ml"])
    div = big.map({True: 1000, False: 1})
    unit = o["pack_unit"].map({"g": "kg", "ml": "L", "pcs": "pcs"})
    table = pd.DataFrame({
        "Product": o["sku_name"], "Chef's name": o["ingredients"], "Type": o["category"], "Unit": unit,
        "Needed": o["required_qty"] / div, "In store": o["on_hand_qty"] / div, "To buy": o["net_qty"] / div,
        "Packs": o["packs_to_order"], "Cost": o["line_value_inr"],
    })
    st.dataframe(table, hide_index=True, width="stretch", height=420, column_config={
        "Needed": st.column_config.NumberColumn(format="%.1f", help="For the coming days' menu, before buffer"),
        "In store": st.column_config.NumberColumn(format="%.1f"),
        "To buy": st.column_config.NumberColumn(format="%.1f", help="Needed + trimming buffer − in store"),
        "Packs": st.column_config.NumberColumn(help="Supplier packs, rounded up"),
        "Cost": st.column_config.NumberColumn("Cost (₹)", format="localized"),
    })

    st.subheader("Check any line", icon=":material/calculate:")
    prods = o["sku_name"].tolist()
    pc, _ = st.columns([1.3, 3])
    pick = pc.selectbox("Product", prods, key="ko_prod",
                        index=next((i for i, p in enumerate(prods) if p.startswith("Onion")), 0))
    out = chain_for(sid, pick)
    if out is not None:
        det, u = out
        with st.expander("Day-by-day breakdown", icon=":material/calendar_month:"):
            st.dataframe(pd.DataFrame({
                "Day": det["date"].map(day), "Meal": det["meal"], "Dish": det["dish"],
                "Plates": det["plates"], "Per plate": det["qty_per_portion"].astype(str) + " " + det["unit"],
                "Total": [qty_txt(q, u) for q in det["total"]],
            }), hide_index=True, width="stretch")

    st.subheader("Send the order", icon=":material/send:")
    c1, c2 = st.columns([3, 2], gap="large")
    with c1:
        st.code(whatsapp_text(res, sid), language=None, height=300)
        st.caption("Copy with the icon at the top right of the box and paste into WhatsApp.")
    with c2:
        st.download_button("Download supplier cart (CSV)", cart_csv(res, sid),
                           f"cart_{sid}_{order_date:%Y%m%d}.csv", "text/csv",
                           icon=":material/download:", width="stretch")
        st.download_button("Download report for all kitchens (Excel)", excel_bytes(res),
                           f"orders_{order_date:%Y%m%d}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           icon=":material/table_view:", width="stretch")

# ================================================================ All kitchens
with tab_all:
    st.subheader("Every kitchen's order", icon=":material/storefront:")
    note("The regional view. Combined quantities help when negotiating prices with the supplier.")
    t = res.summary.sort_values("order_value_inr", ascending=False)
    st.dataframe(pd.DataFrame({
        "Kitchen": t["site_id"], "Name": t["site_name"], "People tomorrow": t["pax_tomorrow"],
        "Products": t["order_lines"], "Order value": t["order_value_inr"],
        "Status": t["below_min_order"].map({True: "Under supplier minimum", False: "Ready to send"}),
    }), hide_index=True, width="stretch", column_config={
        "Order value": st.column_config.ProgressColumn(
            "Order value (₹)", format="localized", min_value=0, max_value=float(t["order_value_inr"].max()), color=LEAF),
    })

    c1, c2 = st.columns([3, 2], gap="large")
    with c1:
        st.markdown("**Spend by product type**")
        spend = res.order.groupby("category", as_index=False)["line_value_inr"].sum().sort_values("line_value_inr")
        spend["label"] = spend["line_value_inr"].map(inr)
        fig = px.bar(spend, x="line_value_inr", y="category", orientation="h", text="label",
                     color_discrete_sequence=[LEAF])
        fig.update_traces(textposition="outside", cliponaxis=False)
        fig.update_xaxes(visible=False, range=[0, spend["line_value_inr"].max() * 1.22])
        fig.update_yaxes(title=None, showgrid=False)
        st.plotly_chart(style_fig(fig, 330), width="stretch")
    with c2:
        st.markdown("**Largest combined lines**")
        cons = (res.order.groupby("sku_name", as_index=False)
                .agg(packs=("packs_to_order", "sum"), value=("line_value_inr", "sum"))
                .sort_values("value", ascending=False).head(10))
        st.dataframe(cons, hide_index=True, width="stretch", column_config={
            "sku_name": "Product", "packs": "Packs",
            "value": st.column_config.NumberColumn("Value (₹)", format="localized"),
        })

# ================================================================ Name matching
with tab_names:
    st.subheader("Matching chefs' names to supplier products", icon=":material/link:")
    note("Chefs write pyaz, tur dal and kadi patta. The tool translates these into the supplier's catalogue. "
         "When it isn't sure, it asks here instead of guessing, and remembers your answer.")
    counts = res.mapping["method"].value_counts()
    m = st.columns(4)
    m[0].metric("Known names", int(counts.get("alias", 0)),
                help="Already in the dictionary, e.g. pyaz is Onion", border=True)
    m[1].metric("Matched by spelling", int(counts.get("fuzzy", 0)),
                help="e.g. sona masuri rice matched to Sona Masoori Rice", border=True)
    m[2].metric("Matched by AI", int(counts.get("llm", 0)), help="Only when the AI fallback is on", border=True)
    m[3].metric("Waiting for you", int(counts.get("review", 0)), border=True)

    if len(res.review):
        options = ["Not sold by this supplier, buy locally"] + (
            data.catalog["sku_id"] + "  " + data.catalog["sku_name"]).tolist()
        for r in res.review.itertuples():
            with st.container(border=True):
                a, b, c = st.columns([1.4, 2, .8], vertical_alignment="bottom")
                a.markdown(f"**{r.ingredient}**  \n<span style='color:{MUTED};font-size:.88rem'>"
                           f"{r.dishes}, {qty_txt(r.total_qty, r.unit)} across {r.sites} kitchens</span>",
                           unsafe_allow_html=True)
                choice = b.selectbox("Supplier product", options, key=f"map_{r.ingredient}")
                if c.button("Save match", key=f"btn_{r.ingredient}", disabled=choice == options[0],
                            icon=":material/save:", width="stretch"):
                    save_alias(r.ingredient, choice.split("  ")[0])
                    st.cache_data.clear()
                    st.cache_resource.clear()
                    st.rerun()
    else:
        st.success("Every ingredient is matched to a supplier product.", icon=":material/check_circle:")

    with st.expander("All ingredients and how they were matched", icon=":material/list:"):
        how = {"alias": "Known name", "fuzzy": "Spelling", "llm": "AI", "review": "Waiting"}
        mp = res.mapping
        st.dataframe(pd.DataFrame({
            "Chef's name": mp["ingredient"], "Supplier product": mp["sku_name"].fillna("—"),
            "Matched by": mp["method"].map(how), "Confidence": mp["confidence"] / 100,
        }), hide_index=True, width="stretch", column_config={
            "Confidence": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1, color=LEAF),
        })

# ================================================================ Time saved
with tab_time:
    st.subheader("Time saved", icon=":material/schedule:")
    note("Time a chef making the order by hand, then time them checking the tool's draft. "
         "Enter both and the saving scales with the number of kitchens.")
    c = st.columns(4)
    n_sites = c[0].number_input("Kitchens", 1, 2000, 10)
    orders_wk = c[1].number_input("Orders per kitchen each week", 1, 21, 6)
    manual_min = c[2].number_input("Minutes per order by hand", 1, 240, 15)
    tool_min = c[3].number_input("Minutes to check the draft", 0, 240, 9)
    saved = n_sites * orders_wk * (manual_min - tool_min) / 60
    m = st.columns(4)
    m[0].metric("Hours saved each week", f"{saved:,.1f}", border=True)
    m[1].metric("Hours saved each year", f"{saved * 52:,.0f}", border=True)
    m[2].metric("Faster per order", f"{(manual_min - tool_min) / manual_min:.0%}", border=True)
    m[3].metric("Full-time roles freed", f"{saved / 40:,.1f}", help="At 40 hours a week", border=True)
    st.caption("Set kitchens to 1,200, roughly Sodexo India's network, to see the effect at scale.")

st.space("large")
st.caption("Demo on synthetic data for 10 fictional kitchens. Not an official Sodexo or Hyperpure product.")
