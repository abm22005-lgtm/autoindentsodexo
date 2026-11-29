"""Shared Streamlit helpers: cached engine run, formatting, and 'where does this come from' panels."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from .chef_instructions import parse_instructions
from .data_loader import load_data
from .explain import EXPLAIN, SHEET_TITLES
from .order_engine import build_orders
from .sheets import data_version
from .sku_matcher import SkuMatcher

INK, LEAF, LINE, MUTED = "#17231C", "#2E6B45", "#DCE2D8", "#55635A"
DEFAULT_NOTES = "add 120 pax lunch friday S05\nS03 event +200 on wed\nsite 2 closed saturday"

PAGES = {
    "overview": "app_pages/overview.py", "headcount": "app_pages/headcount.py", "orders": "app_pages/orders.py",
    "kitchens": "app_pages/kitchens.py", "matching": "app_pages/matching.py", "cart": "app_pages/cart.py",
    "store": "app_pages/store.py", "pos": "app_pages/pos.py", "data": "app_pages/data.py",
    "impact": "app_pages/impact.py",
}
PAGE_LABEL = {
    "overview": "Overview", "headcount": "Headcount", "orders": "Kitchen order", "kitchens": "All kitchens",
    "matching": "Name matching", "cart": "Cart & checkout", "store": "Demo store", "pos": "POS live feed",
    "data": "Data sheets", "impact": "Time saved",
}


# ------------------------------------------------------------------ formatting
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
        return f"{trim(q / 1000)} kg" if abs(q) >= 1000 else f"{q:,.0f} g"
    if unit == "ml":
        return f"{trim(q / 1000)} L" if abs(q) >= 1000 else f"{q:,.0f} ml"
    return f"{q:,.0f} pcs"


def day(d) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def note(text: str):
    st.caption(text)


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


# ------------------------------------------------------------------ data + engine
@st.cache_data(show_spinner=False, max_entries=4)
def get_data(version: str):
    return load_data()


@st.cache_resource(show_spinner=False, max_entries=4)
def get_matcher(version: str):
    d = get_data(version)
    return SkuMatcher(d.catalog, d.aliases)


@st.cache_data(show_spinner="Working out the order…", max_entries=16)
def _run(version: str, order_date: str, scope: str, p_days: int, d_days: int, notes: str):
    data = get_data(version)
    od = pd.Timestamp(order_date)
    window = [od + pd.Timedelta(days=i) for i in range(1, max(p_days, d_days) + 1)]
    adjs, unparsed = parse_instructions(notes, window, od)
    res = build_orders(data, od, adjustments=adjs, perishable_days=p_days, dry_days=d_days,
                       matcher=get_matcher(version), scope=scope)
    return res, adjs, unparsed


def settings() -> dict:
    ss = st.session_state
    return dict(order_date=ss.get("order_date", pd.Timestamp("2026-11-29").date()),
                scope={"Fresh": "perishable", "Dry stores": "dry"}.get(ss.get("scope") or "Both", "both"),
                p_days=ss.get("p_days", 2), d_days=ss.get("d_days", 7), notes=ss.get("notes", DEFAULT_NOTES))


def engine():
    """(data, matcher, result, adjustments, unparsed) for the current settings and sheets."""
    v = data_version()
    s = settings()
    res, adjs, unparsed = _run(v, str(s["order_date"]), s["scope"], s["p_days"], s["d_days"], s["notes"])
    return get_data(v), get_matcher(v), res, adjs, unparsed


def site_fmt(data):
    names = dict(zip(data.sites["site_id"], data.sites["site_name"]))
    return lambda s: f"{s}  {names.get(s, s)}"


def site_picker(data, label="Kitchen", key="site", options=None):
    """One kitchen choice shared by every page."""
    opts = list(options if options is not None else data.sites["site_id"])
    if st.session_state.get(key) not in opts:
        st.session_state[key] = opts[0]
    return st.selectbox(label, opts, format_func=site_fmt(data), key=key, persist_state="session")


# ------------------------------------------------------------------ provenance
def source_panel(key: str, value: str | None = None, label: str = "Show the math"):
    """Popover that says what a number means, how it is calculated and where to change it."""
    e = EXPLAIN[key]
    with st.popover(label, icon=":material/info:", type="tertiary"):
        st.markdown(f"**{e['title']}**" + (f" · {value}" if value else ""))
        st.write(e["what"])
        st.code(e["formula"], language=None, wrap_lines=True)
        if e["sources"]:
            st.caption("Comes from: " + ", ".join(SHEET_TITLES[s] for s in e["sources"]))
        st.page_link(PAGES[e["page"]], label=f"Change it on {PAGE_LABEL[e['page']]}", icon=":material/arrow_forward:")


def metric(col, label: str, value, key: str, **kw):
    """A bordered metric with its 'how is this worked out' panel underneath."""
    with col.container(border=True, gap="xsmall", height="stretch"):
        st.metric(label, value, **kw)
        source_panel(key, str(value))


def go(page_key: str, label: str | None = None, icon=":material/arrow_forward:", **kw):
    st.page_link(PAGES[page_key], label=label or PAGE_LABEL[page_key], icon=icon, **kw)


def chain_html(steps) -> str:
    """The six-step calculation strip. steps: [(operator, value, label)]."""
    return "<div class='chain'>" + "".join(
        f"<div class='step{' result' if i == len(steps) - 1 else ''}'><span class='op'>{op}</span>"
        f"<span class='val'>{val}</span><span class='lbl'>{lbl}</span></div>"
        for i, (op, val, lbl) in enumerate(steps)) + "</div>"


CSS = f"""
<style>
  .lede {{ color: {MUTED}; font-size: 1.06rem; line-height: 1.6; margin: -.4rem 0 .6rem; max-width: 72ch; }}
  .chain {{ display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); border-top: 2px solid {INK};
            margin: .25rem 0 .5rem; font-variant-numeric: tabular-nums; }}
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
  .compare ul {{ padding-left: 1.1rem; }}
  .compare li {{ margin-bottom: .3rem; }}
  .clock {{ font-size: 2.6rem; font-weight: 800; letter-spacing: -.03em; font-variant-numeric: tabular-nums; line-height: 1; }}
</style>
"""


def chain_for_line(data, res, site_id: str, sku_name: str, breakdown: bool = False):
    """Render the six-step calculation for one order line, each step with its source."""
    o = res.order[(res.order["site_id"] == site_id) & (res.order["sku_name"] == sku_name)]
    if o.empty:
        st.write("Nothing to order for this product.")
        return
    line = o.iloc[0]
    ings = line["ingredients"].split(", ")
    last_day = res.order_date + pd.Timedelta(days=int(line["cover_days"]))
    mp = res.meal_pax[(res.meal_pax["site_id"] == site_id) & (res.meal_pax["date"] <= last_day)].copy()
    mp["dow"] = mp["date"].dt.day_of_week
    det = (mp.merge(data.menu, on=["dow", "meal"])
             .merge(data.recipes[data.recipes["ingredient"].isin(ings)], on="dish"))
    det["plates"] = (det["pax"] * det["share"]).round().astype(int)
    det["total"] = det["plates"] * det["qty_per_portion"]
    u, days = line["pack_unit"], int(line["cover_days"])
    steps = [
        ("", f"{det['plates'].sum():,}", f"plates over the next {days} day{'s' if days > 1 else ''} use it"),
        ("×", qty_txt(line["required_qty"], u), "needed, at the recipe's quantity per plate"),
        ("+", f"{line['buffer_pct']:.0%}", f"for trimming and spillage, {qty_txt(line['gross_qty'], u)} in all"),
        ("−", qty_txt(line["on_hand_qty"], u), "already in the store room"),
        ("÷", f"{int(line['packs_to_order'])} packs", f"of {qty_txt(line['pack_size'], u)}, always rounded up"),
        ("=", inr(line["line_value_inr"]), f"at ₹{int(line['price_inr'])} a pack"),
    ]
    st.html(chain_html(steps))
    cols = st.columns(6, gap="small")
    for c, key in zip(cols, ["plates", "needed", "buffer", "in_store", "packs", "cost"]):
        with c:
            source_panel(key, label="Source")
    if breakdown:
        with st.expander("Day-by-day breakdown", icon=":material/calendar_month:"):
            st.dataframe(pd.DataFrame({
                "Day": det["date"].map(day), "Meal": det["meal"], "Dish": det["dish"],
                "Plates": det["plates"], "Per plate": det["qty_per_portion"].astype(str) + " " + det["unit"],
                "Total": [qty_txt(q, u) for q in det["total"]],
            }), hide_index=True, alt="Day-by-day plates and quantities for this product")
