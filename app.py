"""
Streamlit front-end for site chefs / unit managers.
    streamlit run app.py
"""
import pandas as pd
import plotly.express as px
import streamlit as st

from src import llm
from src.chef_instructions import adjustments_frame, parse_instructions
from src.config import DRY_COVER_DAYS, PERISHABLE_COVER_DAYS
from src.data_loader import load_data
from src.exporters import ORDER_COLS, cart_csv, excel_bytes, whatsapp_text
from src.forecast import backtest
from src.order_engine import build_orders
from src.sku_matcher import SkuMatcher, save_alias

st.set_page_config(page_title="AI Grocery Ordering – Site Kitchens", page_icon="🥬", layout="wide")


@st.cache_data
def get_data():
    return load_data()


@st.cache_resource
def get_matcher(_aliases_len: int):
    d = get_data()
    return SkuMatcher(d.catalog, d.aliases)


data = get_data()
matcher = get_matcher(len(data.aliases))

# ---------------------------------------------------------------- sidebar
st.sidebar.header("Order settings")
order_date = pd.Timestamp(st.sidebar.date_input("Order date", pd.Timestamp("2026-11-29")))
scope_label = st.sidebar.radio(
    "Indent type", ["Daily perishables", "Weekly dry stores", "Both"], index=2,
    help="Perishables (veg, dairy, meat) are ordered daily; staples/spices weekly.",
)
scope = {"Daily perishables": "perishable", "Weekly dry stores": "dry", "Both": "both"}[scope_label]
perishable_days = st.sidebar.slider("Perishable cover (days)", 1, 3, PERISHABLE_COVER_DAYS)
dry_days = st.sidebar.slider("Dry stores cover (days)", 3, 14, DRY_COVER_DAYS)
site_options = data.sites["site_id"] + " · " + data.sites["site_name"]
chosen = st.sidebar.multiselect("Sites", site_options.tolist(), default=site_options.tolist())
site_ids = [c.split(" · ")[0] for c in chosen] or data.sites["site_id"].tolist()

st.sidebar.divider()
if llm.available():
    st.sidebar.success(f"AI fallback: ON ({llm.provider()})")
else:
    st.sidebar.info("AI fallback: OFF – rules + fuzzy matching only.\nSet GEMINI_API_KEY or ANTHROPIC_API_KEY to enable.")

# ---------------------------------------------------------------- header
st.title("🥬 AI Grocery Ordering for Site Kitchens")
st.caption(
    "Forecast headcount → explode cycle menu → map ingredients to Hyperpure SKUs → net of stock → "
    "round to pack size → ready-to-place order. **Demo on synthetic data.**"
)

tab_plan, tab_order, tab_all, tab_review, tab_impact, tab_how = st.tabs(
    ["① Plan & chef notes", "② Site order", "③ All sites", "④ SKU review", "⑤ Impact", "ℹ️ How it works"]
)

# ---------------------------------------------------------------- chef notes (needed before compute)
window = [order_date + pd.Timedelta(days=i) for i in range(1, max(perishable_days, dry_days) + 1)]
with tab_plan:
    st.subheader("Chef / unit-manager notes")
    st.caption("Plain language, one per line. Example: `add 120 pax lunch friday S05`, `site 2 closed saturday`, `S01 reduce 15% thursday`")
    notes = st.text_area(
        "Notes", height=120, label_visibility="collapsed",
        value="add 120 pax lunch friday S05\nS03 event +200 on wed\nsite 2 closed saturday",
    )
adjs, unparsed = parse_instructions(notes, window, order_date)

res = build_orders(
    data, order_date, site_ids=site_ids, adjustments=adjs,
    perishable_days=perishable_days, dry_days=dry_days, matcher=matcher, scope=scope,
)

# ---------------------------------------------------------------- tab 1
with tab_plan:
    if adjs:
        st.dataframe(
            adjustments_frame(adjs).assign(date=lambda d: d["date"].dt.date),
            hide_index=True, width="stretch",
        )
    for u in unparsed:
        st.warning(f"Couldn't understand: “{u}” – rephrase with a number, a day and a site.")

    st.subheader("Headcount forecast")
    c1, c2 = st.columns([1, 3])
    site_fc = c1.selectbox("Site", res.summary["site_id"] + " · " + res.summary["site_name"], key="fc_site")
    sid = site_fc.split(" · ")[0]
    hist = data.headcount[data.headcount["site_id"] == sid][["date", "pax"]].assign(series="Actual")
    fc = res.day_pax[res.day_pax["site_id"] == sid]
    plot_df = pd.concat([
        hist.tail(28),
        fc[["date", "forecast_pax"]].rename(columns={"forecast_pax": "pax"}).assign(series="Forecast"),
        fc[["date", "adjusted_pax"]].rename(columns={"adjusted_pax": "pax"}).assign(series="After chef notes"),
    ])
    fig = px.line(plot_df, x="date", y="pax", color="series", line_dash="series", markers=True, height=320,
                  line_dash_map={"Actual": "solid", "Forecast": "dot", "After chef notes": "solid"})
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0), legend_title=None)
    c2.plotly_chart(fig, width="stretch")

    with st.expander("Forecast accuracy (walk-forward backtest, last 2 weeks)"):
        bt = backtest(data.headcount)
        st.dataframe(bt, hide_index=True)
        st.caption(
            f"Avg MAPE – model: **{bt['mape_model_pct'].mean():.1f}%** vs naive 'same day last week': "
            f"**{bt['mape_naive_pct'].mean():.1f}%**"
        )

# ---------------------------------------------------------------- tab 2
with tab_order:
    pick = st.selectbox("Site", res.summary["site_id"] + " · " + res.summary["site_name"], key="order_site")
    sid = pick.split(" · ")[0]
    s = res.summary[res.summary["site_id"] == sid].iloc[0]
    o = res.order[res.order["site_id"] == sid]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Delivery", f"{res.window[0]:%a %d %b}")
    m2.metric("Pax tomorrow", f"{int(s['pax_tomorrow']):,}")
    m3.metric("Order lines", int(s["order_lines"]))
    m4.metric("Order value", f"₹{s['order_value_inr']:,.0f}")
    if s["below_min_order"]:
        st.warning(f"Below minimum order value (₹{s['min_order_value_inr']:,.0f}). Club with the next indent.")

    big = o["pack_unit"].isin(["g", "ml"])
    div = big.map({True: 1000, False: 1})
    show = pd.DataFrame({
        "Category": o["category"],
        "Hyperpure SKU": o["sku_name"],
        "Chef's name": o["ingredients"],
        "Unit": o["pack_unit"].map({"g": "kg", "ml": "L", "pcs": "pcs"}),
        "Need": (o["required_qty"] / div).round(1),
        "Buffer": (o["buffer_pct"] * 100).round(0).astype(int).astype(str) + "%",
        "In stock": (o["on_hand_qty"] / div).round(1),
        "To buy": (o["net_qty"] / div).round(1),
        "Packs": o["packs_to_order"],
        "₹/pack": o["price_inr"],
        "Value ₹": o["line_value_inr"],
        "Matched by": o["match_method"],
    })
    st.dataframe(show, hide_index=True, width="stretch", height=420)

    c1, c2 = st.columns([3, 2])
    with c1:
        st.markdown("**WhatsApp-ready indent**")
        st.code(whatsapp_text(res, sid), language=None)
    with c2:
        st.markdown("**Downloads**")
        st.download_button("Hyperpure cart (CSV)", cart_csv(res, sid), f"cart_{sid}_{order_date:%Y%m%d}.csv", "text/csv")
        st.download_button(
            "Full workbook – all sites (Excel)", excel_bytes(res), f"orders_{order_date:%Y%m%d}.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

# ---------------------------------------------------------------- tab 3
with tab_all:
    t = res.summary.copy()
    a1, a2, a3 = st.columns(3)
    a1.metric("Sites", len(t))
    a2.metric("Total order value", f"₹{t['order_value_inr'].sum():,.0f}")
    a3.metric("Order lines", int(t["order_lines"].sum()))
    st.dataframe(t, hide_index=True, width="stretch")
    spend = res.order.groupby("category", as_index=False)["line_value_inr"].sum().sort_values("line_value_inr")
    fig = px.bar(spend, x="line_value_inr", y="category", orientation="h", height=340,
                 labels={"line_value_inr": "Order value (₹)", "category": ""})
    fig.update_layout(margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(fig, width="stretch")
    st.markdown("**Consolidated by SKU** (for a central buyer / price negotiation)")
    cons = (res.order.groupby(["category", "sku_name"], as_index=False)
            .agg(packs=("packs_to_order", "sum"), value_inr=("line_value_inr", "sum"), sites=("site_id", "nunique"))
            .sort_values("value_inr", ascending=False))
    st.dataframe(cons, hide_index=True, width="stretch")

# ---------------------------------------------------------------- tab 4
with tab_review:
    st.subheader("Ingredient → SKU mapping")
    st.caption("Exact alias → fuzzy match → AI (if key set) → human review. Approvals are saved and reused next time.")
    mp = res.mapping
    counts = mp["method"].value_counts()
    cols = st.columns(4)
    labels = {"alias": "Exact alias", "fuzzy": "Fuzzy match", "llm": "AI match", "review": "Needs review"}
    for col, method in zip(cols, labels):
        col.metric(labels[method], int(counts.get(method, 0)))

    if len(res.review):
        st.markdown("**Needs a human decision**")
        for r in res.review.itertuples():
            with st.container(border=True):
                qty = f"{r.total_qty / 1000:,.1f} {'kg' if r.unit == 'g' else 'L'}" if r.unit in ("g", "ml") else f"{r.total_qty:,.0f} {r.unit}"
                st.markdown(f"**{r.ingredient}** · used in {r.dishes} · {qty} across {r.sites} site(s) this cycle")
                options = ["— Not in catalog (buy locally) —"] + data.catalog["sku_id"].add(" · ").add(data.catalog["sku_name"]).tolist()
                choice = st.selectbox("Map to", options, key=f"map_{r.ingredient}")
                if r.suggestions:
                    st.caption(f"Suggestions: {r.suggestions}")
                if st.button("Approve mapping", key=f"btn_{r.ingredient}", disabled=choice.startswith("—")):
                    save_alias(r.ingredient, choice.split(" · ")[0])
                    st.cache_data.clear()
                    st.cache_resource.clear()
                    st.rerun()
    else:
        st.success("Every ingredient is mapped to a SKU.")
    with st.expander("Full mapping table"):
        st.dataframe(mp, hide_index=True, width="stretch")

# ---------------------------------------------------------------- tab 5
with tab_impact:
    st.subheader("Time-saved calculator")
    st.caption("Enter numbers from your own time study (stopwatch the manual indent vs. reviewing the tool's draft).")
    c1, c2, c3, c4 = st.columns(4)
    n_sites = c1.number_input("Sites", 1, 2000, 10)
    orders_wk = c2.number_input("Indents per site per week", 1, 21, 6)
    manual_min = c3.number_input("Manual minutes per indent", 1, 240, 15)
    tool_min = c4.number_input("Minutes to review tool draft", 0, 240, 9)
    saved_hrs = n_sites * orders_wk * (manual_min - tool_min) / 60
    k1, k2, k3 = st.columns(3)
    k1.metric("Hours saved / week", f"{saved_hrs:,.1f}")
    k2.metric("Hours saved / year", f"{saved_hrs * 52:,.0f}")
    k3.metric("Time cut per indent", f"{(manual_min - tool_min) / manual_min:.0%}")
    st.caption("Scale-up view: Sodexo India operates ~1,200 sites – change 'Sites' to see the network-level effect.")

# ---------------------------------------------------------------- tab 6
with tab_how:
    st.markdown(
        """
**Pipeline**
1. **Forecast** – same-weekday trimmed mean of last 4 weeks per site (drops the single highest/lowest day to ignore events).
2. **Chef notes** – plain-language notes → structured adjustments (rules first, AI fallback).
3. **Menu explosion** – meal pax × dish share × recipe grams per portion → ingredient need per day.
4. **SKU mapping** – messy names (*pyaz, tur dal, kadi patta*) → catalog SKUs via alias → fuzzy → AI → human review.
5. **Netting** – need × (1 + wastage buffer by category) − stock on hand.
6. **Pack rounding** – round up to Hyperpure pack sizes; flag orders below minimum value.
7. **Outputs** – WhatsApp indent, Hyperpure cart CSV, Excel workbook for the unit manager.

**Guard rails** – AI can only choose from catalog candidates; every AI decision is labelled; unknown items never
silently enter an order.

*All data in this demo is synthetic. Not an official Sodexo or Zomato/Hyperpure product.*
"""
    )
