import streamlit as st

from src.config import ROOT
from src.ui import metric

st.title("Time saved", icon=":material/schedule:")
st.caption("Time a chef making the order by hand, then time them checking the tool's draft. Enter both and the "
           "saving scales with the number of kitchens. The pilot measured about 15 minutes by hand and 9 to check.")
c = st.columns(4)
n_sites = c[0].number_input("Kitchens", 1, 2000, 10, key="imp_sites", persist_state="session")
orders_wk = c[1].number_input("Orders per kitchen each week", 1, 21, 6, key="imp_orders", persist_state="session")
manual_min = c[2].number_input("Minutes per order by hand", 1, 240, 15, key="imp_manual", persist_state="session")
tool_min = c[3].number_input("Minutes to check the draft", 0, 240, 9, key="imp_tool", persist_state="session")
saved = n_sites * orders_wk * (manual_min - tool_min) / 60
m = st.columns(4)
metric(m[0], "Hours saved each week", f"{saved:,.1f}", "hours_week")
metric(m[1], "Hours saved each year", f"{saved * 52:,.0f}", "hours_week")
metric(m[2], "Faster per order", f"{(manual_min - tool_min) / manual_min:.0%}", "hours_week")
metric(m[3], "Full-time roles freed", f"{saved / 40:,.1f}", "hours_week", help="At 40 hours a week")
st.caption("Set kitchens to 1,200, roughly Sodexo India's network, to see the effect at scale.")
st.download_button("Download the time-study template", (ROOT / "docs" / "time_study_template.csv").read_text(encoding="utf-8"),
                   "time_study_template.csv", "text/csv", icon=":material/download:",
                   help="Log manual minutes and review minutes per indent to measure the saving yourself")
