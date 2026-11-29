import pandas as pd
import plotly.express as px
import streamlit as st

from src.chef_instructions import adjustments_frame
from src.forecast import backtest
from src.ui import DEFAULT_NOTES, INK, LEAF, day, engine, go, site_picker, source_panel, style_fig

st.title("How many people will eat", icon=":material/groups:")
st.caption("The forecast averages the same weekday over the last four weeks, ignoring the busiest and quietest day. "
           "Chefs add what the history can't know, in plain words. Closing a day on the POS page adds the actual "
           "headcount to the history, so the forecast keeps learning.")

if "notes" not in st.session_state:
    st.session_state["notes"] = DEFAULT_NOTES

left, right = st.columns([1, 2], gap="large")
with left:
    st.text_area("Chef's notes, one per line", key="notes", height=150, persist_state="session",
                 help="For example: S01 closed tomorrow, S04 add 50 lunch monday, S06 reduce 10% friday")
data, matcher, res, adjs, unparsed = engine()
with left:
    if adjs:
        a = adjustments_frame(adjs)
        change = [{"closed": "Closed", "add": f"{v:+.0f} people", "pct": f"{v:+.0f}%", "set": f"{v:.0f} people"}[act]
                  for act, v in zip(a["action"], a["value"])]
        st.dataframe(pd.DataFrame({
            "Kitchen": a["site_id"], "Day": a["date"].map(day),
            "Meal": a["meal"].fillna("All meals"), "Change": change,
        }), hide_index=True, alt="How each chef's note changes the forecast")
    for u in unparsed:
        st.warning(f"“{u}” wasn't understood. Give a kitchen, a day and a number, or the word closed.",
                   icon=":material/help:")
    go("orders", "See how the order changes", icon=":material/receipt_long:")

with right:
    sid = site_picker(data)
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
    st.plotly_chart(style_fig(fig, 340), alt=f"Headcount history and forecast for {sid}")
    source_panel("pax_tomorrow")

bt = backtest(data.headcount)
with st.expander(f"Forecast accuracy: off by {bt['mape_model_pct'].mean():.1f}% on average", icon=":material/query_stats:"):
    st.caption(f"Tested on the last two weeks of history. Copying last week's number would be off by "
               f"{bt['mape_naive_pct'].mean():.1f}%.")
    st.dataframe(bt, hide_index=True, width="content", alt="Forecast error by kitchen", column_config={
        "site_id": "Kitchen",
        "mape_model_pct": st.column_config.NumberColumn("This forecast", format="%.1f%%"),
        "mape_naive_pct": st.column_config.NumberColumn("Same as last week", format="%.1f%%"),
    })
    source_panel("forecast_error")
    go("data", "Edit the headcount history", icon=":material/table_view:")
