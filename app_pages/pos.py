import pandas as pd
import streamlit as st

from src import pos
from src.sheets import data_version
from src.ui import LEAF, PAGES, engine, get_data, inr, metric, qty_txt, site_picker

data, matcher, res, adjs, unparsed = engine()
ss = st.session_state


@st.cache_data(show_spinner=False, max_entries=32)
def simulated(version: str, site_id: str, date: str) -> pd.DataFrame:
    return pos.simulate_day(get_data(version), site_id, date)


st.title("POS live feed", icon=":material/point_of_sale:")
st.caption("Sales from the kitchen's POS, rung up through the day. Each item sold uses up ingredients from the "
           "store room. Closing the day writes the actual headcount and the new stock back to the sheets, so "
           "tomorrow's forecast and order learn from today.")

c = st.columns([1.3, 1, 1.4, 1.3], vertical_alignment="bottom")
with c[0]:
    sid = site_picker(data)
service_day = c[1].date_input("Service day", value=res.window[0], key="pos_day", format="DD/MM/YYYY",
                              help="The day the food is served. By default, the delivery day of the current order.")
source = c[2].segmented_control("Sales from", ["Simulated Petpooja", "Upload report"], default="Simulated Petpooja",
                                key="pos_source", help="Petpooja's partner API needs credentials from Petpooja. "
                                "Until then, simulate a day or upload the item-wise sales report as CSV.")
speed = c[3].segmented_control("Speed", ["1×", "5×", "20×"], default="5×", key="pos_speed",
                               help="Simulated minutes per second: 1× = 3 min, 5× = 15 min, 20× = 60 min")

if source == "Upload report":
    up = st.file_uploader("Petpooja item-wise sales report (CSV)", type="csv", key="pos_upload",
                          help="Needs at least Invoice No., Timestamp, Item Name and Qty.")
    if up is None:
        st.caption("Columns used: Invoice No., Date, Timestamp, Item Name, Category, Qty, Price, Total. "
                   "Download a sample from a simulated day below to see the shape.")
        st.download_button("Download a sample report", simulated(data_version(), sid, str(service_day))
                           .to_csv(index=False), f"petpooja_sample_{sid}_{service_day}.csv", "text/csv",
                           icon=":material/download:")
        st.stop()
    try:
        sales = pos.read_sales_report(up)
    except ValueError as e:
        st.error(f"That file can't be read: {e}", icon=":material/error:")
        st.stop()
else:
    sales = simulated(data_version(), sid, str(service_day))

# reset the clock when the kitchen, day or source changes
run_key = (sid, str(service_day), source)
if ss.get("pos_run") != run_key:
    start = pos.DAY_START if source != "Upload report" else pos.DAY_END
    at = st.query_params.get("at", "")  # ?at=12:45 opens the feed at that time of day
    if len(at) == 5 and at[2] == ":" and at.replace(":", "").isdigit():
        start = min(pos.DAY_END, max(pos.DAY_START, int(at[:2]) + int(at[3:]) / 60))
    ss.update(pos_run=run_key, pos_clock=start, pos_playing=False, pos_closed=None)

forecast = pos.expected_pax(data, sid, service_day)
take = dict(zip(data.take_rates["meal"], data.take_rates["take_rate"]))
forecast_covers = int(sum(forecast * take.get(m, 0) for m in pos.SERVICE_WINDOWS))

if sales.empty:
    st.info(f"{sid} is closed on {service_day:%A}, so there are no sales. Pick another day or kitchen.",
            icon=":material/event_busy:")
    st.stop()

b = st.columns([1, 1, 1, 3])
if b[0].button("Pause" if ss.pos_playing else "Start service", icon=":material/pause:" if ss.pos_playing
               else ":material/play_arrow:", type="primary", width="stretch", disabled=ss.pos_clock >= pos.DAY_END):
    ss.pos_playing = not ss.pos_playing
    st.rerun()
if b[1].button("Restart", icon=":material/replay:", width="stretch"):
    ss.update(pos_clock=pos.DAY_START, pos_playing=False, pos_closed=None)
    st.rerun()
if b[2].button("Jump to close", icon=":material/fast_forward:", width="stretch"):
    ss.update(pos_clock=pos.DAY_END, pos_playing=False)
    st.rerun()

STEP = {"1×": 0.05, "5×": 0.25, "20×": 1.0}


def live():
    if ss.pos_playing:
        ss.pos_clock = min(pos.DAY_END, ss.pos_clock + STEP.get(speed or "5×", 0.25))
        if ss.pos_clock >= pos.DAY_END:
            ss.pos_playing = False
            st.rerun()
    clock = pd.Timestamp(service_day) + pd.Timedelta(hours=ss.pos_clock)
    now = pos.feed_until(sales, clock)
    covers = now["Invoice No."].nunique()

    top = st.columns([1.2, 1, 1, 1, 1])
    with top[0].container(border=True, height="stretch"):
        st.caption(f"{service_day:%a %d %b} · {'live' if ss.pos_playing else 'paused' if ss.pos_clock < pos.DAY_END else 'day over'}")
        st.html(f"<div class='clock'>{clock:%H:%M}</div>")
    metric(top[1], "Covers so far", f"{covers:,}", "covers",
           delta=f"of ~{forecast_covers:,} forecast", delta_color="off")
    metric(top[2], "Items sold", f"{int(now['Qty'].sum()):,}", "consumed")
    top[3].metric("Sales", inr(now["Total"].sum()), border=True, height="stretch")
    metric(top[4], "Headcount estimate", f"{pos.actual_pax(now, data.take_rates):,}", "actual_pax",
           delta=f"forecast {forecast:,}", delta_color="off")

    left, right = st.columns([1.5, 1], gap="large")
    with left:
        st.markdown("**Covers every 15 minutes**")
        if covers:
            per = (now.drop_duplicates("Invoice No.").set_index("Timestamp").groupby("Category")
                   .resample("15min")["Invoice No."].count().unstack(0).fillna(0))
            per.index = per.index.strftime("%H:%M")
            st.bar_chart(per, height=230, alt="Covers per 15 minutes by meal", x_label="", y_label="Covers")
        else:
            st.caption("Service hasn't started. Breakfast opens at 07:30.")
        st.markdown("**Latest bills**")
        recent = now.tail(60).groupby("Invoice No.", sort=False).agg(
            Time=("Timestamp", "first"), Meal=("Category", "first"),
            Items=("Item Name", lambda s: ", ".join(s)), Total=("Total", "sum")).tail(6).iloc[::-1]
        if len(recent):
            recent["Time"] = recent["Time"].dt.strftime("%H:%M")
            st.dataframe(recent, alt="Six most recent bills", column_config={
                "Total": st.column_config.NumberColumn("₹", format="localized")})
    with right:
        st.markdown("**What today's sales used from the store room**")
        by_sku = pos.usage_by_sku(pos.usage(now, data.recipes), data, sid, matcher)
        if by_sku.empty:
            st.caption("Nothing used yet.")
        else:
            show = by_sku.head(12).copy()
            show["Used"] = [qty_txt(q, u) for q, u in zip(show["consumed"], show["pack_unit"])]
            show["In store"] = [qty_txt(q, u) for q, u in zip(show["on_hand"], show["pack_unit"])]
            show["Share used"] = (show["consumed"] / show["on_hand"].where(show["on_hand"] > 0)).fillna(9.99).clip(upper=1)
            st.dataframe(show[["sku_name", "Used", "In store", "Share used"]], hide_index=True, height=360,
                         alt="Stock used by today's sales", column_config={
                             "sku_name": "Product",
                             "Share used": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1,
                                                                           color=LEAF)})
            short = int((by_sku["left"] < 0).sum())
            if short:
                st.warning(f"{short} product{'s' if short > 1 else ''} used more than the store room holds. "
                           "Receive the delivery for this day on the Cart page first, or the stock will floor at zero.",
                           icon=":material/inventory_2:")


st.fragment(run_every=1 if ss.pos_playing else None)(live)()

# ------------------------------------------------------------------ close the day
st.subheader("Close the day", icon=":material/task_alt:")
clock = pd.Timestamp(service_day) + pd.Timedelta(hours=ss.pos_clock)
so_far = pos.feed_until(sales, clock)
pax = pos.actual_pax(so_far, data.take_rates)
st.write(f"Closing writes **{pax:,} people** (forecast was {forecast:,}) to the headcount history for "
         f"{service_day:%a %d %b}, and subtracts what was used from {sid}'s stock on hand. "
         "The order for the next delivery recalculates straight away.")
done = ss.get("pos_closed")
if done:
    st.success(f"Day closed: {done['pax']:,} people recorded, {done['rows']} stock lines updated.",
               icon=":material/check_circle:")
    if done["short"]:
        st.caption("Floored at zero (used more than was in stock): " + ", ".join(done["short"]))
    with st.container(horizontal=True):
        st.page_link(PAGES["headcount"], label="See the forecast learn", icon=":material/groups:")
        st.page_link(PAGES["orders"], label="See the next order", icon=":material/receipt_long:")
        st.page_link(PAGES["data"], label="Check the stock sheet", icon=":material/table_view:")
else:
    if st.button("Close the day", icon=":material/task_alt:", type="primary",
                 disabled=so_far.empty, help="Writes today's actual headcount and consumption to the sheets"):
        by_sku = pos.usage_by_sku(pos.usage(so_far, data.recipes), data, sid, matcher)
        r = pos.post_day(data, sid, service_day, so_far, by_sku)
        ss.pos_closed = {"pax": r.pax_recorded, "rows": r.stock_rows_changed, "short": r.shortfalls}
        ss.pos_playing = False
        st.rerun()

with st.expander("Connect a real Petpooja account", icon=":material/link:"):
    st.write("Petpooja shares its API with approved integration partners. With access, add these to `.env` and "
             "implement `PetpoojaConnector.fetch_sales()` in `src/pos.py`; the rest of the loop already works "
             "with Petpooja's item-wise report shape.")
    st.code("\n".join(f"{k}=" for k in pos.PetpoojaConnector.ENV_KEYS), language="bash")
    st.caption("Status: " + ("credentials found" if pos.PetpoojaConnector.configured() else "not connected"))
