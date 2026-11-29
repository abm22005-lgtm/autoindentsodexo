import pandas as pd
import streamlit as st

from src.sku_matcher import save_alias
from src.ui import LEAF, engine, go, metric, qty_txt

data, matcher, res, adjs, unparsed = engine()

st.title("Matching chefs' names to supplier products", icon=":material/link:")
st.caption("Chefs write pyaz, tur dal and kadi patta. The tool translates these into the supplier's catalogue. "
           "When it isn't sure, it asks here instead of guessing, and remembers your answer.")
counts = res.mapping["method"].value_counts()
m = st.columns(4)
metric(m[0], "Known names", int(counts.get("alias", 0)), "known_names")
metric(m[1], "Matched by spelling", int(counts.get("fuzzy", 0)), "fuzzy")
metric(m[2], "Matched by AI", int(counts.get("llm", 0)), "ai")
metric(m[3], "Waiting for you", int(counts.get("review", 0)), "review")

if len(res.review):
    options = ["Not sold by this supplier, buy locally"] + (
        data.catalog["sku_id"] + "  " + data.catalog["sku_name"]).tolist()
    for r in res.review.itertuples():
        with st.container(border=True):
            a, b, c = st.columns([1.4, 2, .8], vertical_alignment="bottom")
            a.markdown(f"**{r.ingredient}**")
            a.caption(f"{r.dishes}, {qty_txt(r.total_qty, r.unit)} across {r.sites} kitchens")
            choice = b.selectbox("Supplier product", options, key=f"map_{r.ingredient}")
            if c.button("Save match", key=f"btn_{r.ingredient}", disabled=choice == options[0],
                        icon=":material/save:", width="stretch"):
                save_alias(r.ingredient, choice.split("  ")[0])
                st.toast(f"Saved: {r.ingredient} → {choice.split('  ', 1)[1]}", icon=":material/check_circle:")
                st.rerun()
else:
    st.success("Every ingredient is matched to a supplier product.", icon=":material/check_circle:")

with st.expander("All ingredients and how they were matched", icon=":material/list:"):
    how = {"alias": "Known name", "fuzzy": "Spelling", "llm": "AI", "review": "Waiting"}
    mp = res.mapping
    st.dataframe(pd.DataFrame({
        "Chef's name": mp["ingredient"], "Supplier product": mp["sku_name"].fillna("—"),
        "Matched by": mp["method"].map(how), "Confidence": mp["confidence"] / 100,
    }), hide_index=True, alt="Every ingredient and its matched product", column_config={
        "Confidence": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1, color=LEAF),
    })
go("data", "Edit the name dictionary", icon=":material/table_view:")
