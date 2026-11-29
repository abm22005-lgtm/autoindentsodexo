"""
Auto-Indent: grocery ordering for site kitchens.
    python -m streamlit run app.py

The loop: headcount forecast -> order -> cart -> delivery received -> POS sales consume stock
-> day closed -> headcount and stock updated -> next order.
"""
from pathlib import Path

import pandas as pd
import streamlit as st

from src import llm
from src.pos import PetpoojaConnector
from src.ui import CSS, DEFAULT_NOTES, PAGES

STATIC = Path(__file__).parent / "static"
st.set_page_config(page_title="Auto-Indent", page_icon=str(STATIC / "logo-icon.svg"), layout="wide",
                   initial_sidebar_state="expanded")
st.logo(str(STATIC / "logo.svg"), icon_image=str(STATIC / "logo-icon.svg"), size="large")
st.html(CSS)

# Shared settings, initialised once per session
for k, v in {"order_date": pd.Timestamp("2026-11-29").date(), "scope": "Both", "p_days": 2, "d_days": 7,
             "notes": DEFAULT_NOTES}.items():
    if k not in st.session_state:
        st.session_state[k] = v


def page(key, title, icon, help_):
    return st.Page(PAGES[key], title=title, icon=icon, help=help_, default=key == "overview")


nav = st.navigation({
    "": [page("overview", "Overview", ":material/dashboard:",
              "Today's order at a glance and the full loop from headcount to POS. Every step links to its page.")],
    "Plan": [
        page("headcount", "Headcount", ":material/groups:",
             "Forecast of who will eat, with chef's notes for events and closures."),
        page("orders", "Kitchen order", ":material/receipt_long:",
             "One kitchen's order line by line, with the math behind any line."),
        page("kitchens", "All kitchens", ":material/storefront:",
             "Every kitchen's order side by side. Click a row to open that kitchen."),
        page("matching", "Name matching", ":material/link:",
             "How chef words map to supplier products, and the review queue."),
    ],
    "Buy": [
        page("cart", "Cart & checkout", ":material/shopping_cart:",
             "Edit the cart, then send it to the demo store, open supplier search links or download a bulk file."),
        page("store", "Demo store", ":material/local_grocery_store:",
             "A demo B2B store where the cart fills itself from the order. No real order is placed."),
    ],
    "Run": [
        page("pos", "POS live feed", ":material/point_of_sale:",
             "Simulated Petpooja sales through the day, what they consume, and closing the day."),
        page("data", "Data sheets", ":material/table_view:",
             "Edit, upload or restore the sheets the engine reads: stock, menu, recipes, catalogue and more."),
    ],
    "Results": [page("impact", "Time saved", ":material/schedule:", "Hours saved by checking a draft instead of ordering by hand.")],
}, position="sidebar")

with st.sidebar:
    st.subheader("Order settings", icon=":material/tune:")
    st.date_input("Order placed on", key="order_date", format="DD/MM/YYYY")
    st.segmented_control("What to order", ["Fresh", "Dry stores", "Both"], key="scope",
                         help="Fresh: vegetables, dairy, meat. Dry stores: staples, spices, oil.")
    st.slider("Days a fresh order covers", 1, 3, key="p_days",
              help="Vegetables, dairy, meat and eggs are ordered every day or two.")
    st.slider("Days a dry-stores order covers", 3, 14, key="d_days",
              help="Atta, rice, dal, spices and oil are topped up once a week.")
    st.caption(f"AI fallback {'on (' + llm.provider() + ')' if llm.available() else 'off: rules and fuzzy matching only'}. "
               f"Petpooja API {'connected' if PetpoojaConnector.configured() else 'not connected: simulated feed'}.")

nav.run()

st.space("large")
st.caption("Demo on synthetic data for 10 fictional kitchens. Not an official Sodexo, Zomato/Hyperpure or Petpooja product.")
