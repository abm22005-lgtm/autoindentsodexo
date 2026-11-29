import pandas as pd
import plotly.express as px
import streamlit as st

from src.ui import LEAF, PAGES, engine, inr, source_panel, style_fig

data, matcher, res, adjs, unparsed = engine()

st.title("Every kitchen's order", icon=":material/storefront:")
st.caption("The regional view. Click a kitchen to open its order. Combined quantities help when negotiating "
           "prices with the supplier.")
t = res.summary.sort_values("order_value_inr", ascending=False).reset_index(drop=True)
sel = st.dataframe(pd.DataFrame({
    "Kitchen": t["site_id"], "Name": t["site_name"], "People tomorrow": t["pax_tomorrow"],
    "Products": t["order_lines"], "Order value": t["order_value_inr"],
    "Status": t["below_min_order"].map({True: "Under supplier minimum", False: "Ready to send"}),
}), hide_index=True, on_select="rerun", selection_mode="single-row", key="kitchen_table",
    alt="Order value by kitchen", column_config={
        "Order value": st.column_config.ProgressColumn(
            "Order value (₹)", format="localized", min_value=0, max_value=float(t["order_value_inr"].max()), color=LEAF),
    })
if sel and sel.selection.rows:
    st.session_state["site"] = t.loc[sel.selection.rows[0], "site_id"]
    st.switch_page(PAGES["orders"])
source_panel("order_value", inr(t["order_value_inr"].sum()))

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
    st.plotly_chart(style_fig(fig, 330), alt="Order spend by product type")
with c2:
    st.markdown("**Largest combined lines**")
    cons = (res.order.groupby("sku_name", as_index=False)
            .agg(packs=("packs_to_order", "sum"), value=("line_value_inr", "sum"))
            .sort_values("value", ascending=False).head(10))
    st.dataframe(cons, hide_index=True, alt="Ten largest products across all kitchens", column_config={
        "sku_name": "Product", "packs": "Packs",
        "value": st.column_config.NumberColumn("Value (₹)", format="localized"),
    })
