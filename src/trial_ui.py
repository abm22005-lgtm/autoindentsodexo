"""The Trial basket half of the Cart page: a small, real quick-commerce cart."""
from __future__ import annotations

import plotly.express as px
import streamlit as st

from . import trial
from .ui import LEAF, PAGES, metric, style_fig


def render(data, matcher, res):
    st.caption("A small, real cart for a quick-commerce app: 12 everyday items in household packs, worked out from "
               "the same menu and recipes as the bulk order. Use it to cook for a small group, or to show the loop "
               "end to end, until a B2B supplier account is in place.")

    basket = trial.load_basket()
    c = st.columns([1, 1, 2], vertical_alignment="bottom")
    people = c[0].number_input("People", 5, 300, 20, step=5, key="trial_people", persist_state="session",
                               help="How many people the basket feeds for one day")
    service = c[1].date_input("For the menu of", value=res.window[0], key="trial_day", format="DD/MM/YYYY",
                              help="The day's cycle menu decides which ingredients are needed")
    loc = basket["location"].iloc[0]
    c[2].caption(f"Prices from {basket['platform'].iloc[0]}, {loc}, checked "
                 f"{basket['checked_on'].max():%d %b %Y}.")

    lines = trial.trial_basket(data, matcher, service, int(people), basket)
    if lines["stale"].any():
        st.warning(f"Some prices were last checked more than {trial.STALE_DAYS} days ago. Update them on the Data "
                   "sheets page (Trial basket products) before ordering.", icon=":material/history:")

    edited = st.data_editor(
        lines[["product_name", "pack", "packs", "price_inr", "total", "dishes", "url"]],
        key=f"trial_editor_{people}_{service}", hide_index=True, num_rows="fixed",
        disabled=["product_name", "pack", "price_inr", "total", "dishes", "url"], alt="Editable trial basket",
        column_config={
            "product_name": st.column_config.TextColumn("Product"),
            "pack": "Pack",
            "packs": st.column_config.NumberColumn("Packs", min_value=0, step=1,
                                                   help="Worked out for the number of people; change freely"),
            "price_inr": st.column_config.NumberColumn("Price (₹)", format="localized"),
            "total": st.column_config.NumberColumn("Total at draft (₹)", format="localized"),
            "dishes": st.column_config.TextColumn("Used in"),
            "url": st.column_config.LinkColumn("Product page", display_text="Open ↗",
                                               help="Opens this exact product, not a search"),
        })
    lines = lines.assign(packs=edited["packs"].to_numpy())
    lines["total"] = lines["packs"] * lines["price_inr"]
    keep = lines[lines["packs"] > 0]
    bulk_equiv = (keep["packs"] * keep["pack_size"] * keep["bulk_per_kg"] / 1000).sum()
    premium = keep["total"].sum() / bulk_equiv - 1 if bulk_equiv else 0

    m = st.columns(4)
    metric(m[0], "Items", len(keep), "trial_packs")
    metric(m[1], "Packs", int(keep["packs"].sum()), "trial_packs")
    metric(m[2], "Basket total", f"₹{keep['total'].sum():,.0f}", "trial_total")
    metric(m[3], "Premium over bulk", f"+{premium:.0%}", "premium",
           help="What the same quantities cost more than at bulk catalogue prices")

    # ------------------------------------------------------------------ prepare the real cart
    st.subheader("Prepare the real cart", icon=":material/shopping_basket:")
    a, b = st.columns([1.4, 1], gap="large")
    with a:
        st.markdown(
            f"1. Open {basket['platform'].iloc[0]}, set the delivery location to **{loc}**, and log in.\n"
            "2. Open each product below and add the number of packs shown.\n"
            f"3. Check that the cart total is close to **₹{keep['total'].sum():,.0f}**. Prices move during the day.\n"
            "4. Review the cart and pay in the app. Nothing here places the order for you.")
        grid = st.grid(3, min_column_width=180, gap="small")
        for r in keep.itertuples():
            grid.link_button(f"{r.packs} × {r.product_name}", r.url, icon=":material/open_in_new:", width="stretch")
    with b:
        st.code(trial.checklist_text(keep, int(people), service), language=None)
        st.caption("Copy the checklist with the icon at the top right, or download it for later.")
        out = keep[["product_name", "pack", "packs", "price_inr", "total", "url"]].rename(columns={
            "product_name": "Product", "pack": "Pack", "packs": "Packs", "price_inr": "Price (INR)",
            "total": "Total (INR)", "url": "Link"})
        st.download_button("Download the basket (CSV)", out.to_csv(index=False),
                           f"trial_basket_{people}p_{service}.csv", "text/csv", icon=":material/download:",
                           width="stretch")

    # ------------------------------------------------------------------ what convenience costs
    st.subheader("What quick-commerce costs, item by item", icon=":material/percent:")
    st.caption("Price per kg or litre against the bulk B2B catalogue. The gap is why a canteen should move to a "
               "supplier account once it has one; for a small trial it buys speed and no paperwork.")
    cmp = keep.assign(label=keep["product_name"].str.replace(r"\s+\d.*$", "", regex=True)).sort_values("premium")
    fig = px.bar(cmp, x="premium", y="label", orientation="h", text=cmp["premium"].map(lambda p: f"+{p:.0%}"),
                 color_discrete_sequence=[LEAF])
    fig.update_traces(textposition="outside", cliponaxis=False,
                      hovertemplate="%{y}: %{x:+.0%} vs bulk<extra></extra>")
    fig.update_xaxes(visible=False, range=[0, cmp["premium"].max() * 1.25])
    fig.update_yaxes(title=None)
    st.plotly_chart(style_fig(fig, 34 * len(cmp) + 40), alt="Quick-commerce price premium over bulk, by item")
    st.page_link(PAGES["data"], label="Change products or prices on Data sheets", icon=":material/table_view:")
