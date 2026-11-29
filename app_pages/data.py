import pandas as pd
import streamlit as st

from src import sheets
from src.ui import PAGES

st.title("Data sheets", icon=":material/table_view:")
st.caption("These are the sheets the engine reads. Edit them here, upload a replacement, or restore an earlier "
           "version. Every save keeps a backup, and the order recalculates as soon as you save.")

keys = list(sheets.SHEETS)
key = st.pills("Sheet", keys, format_func=lambda k: sheets.SHEETS[k].title, default="stock", key="sheet",
               persist_state="session") or "stock"
sh = sheets.SHEETS[key]
st.info(sh.drives, title=f"What {sh.title.lower()} drives", icon=":material/account_tree:")

df = sheets.load(key)
names = dict(zip(sheets.load("catalog")["sku_id"], sheets.load("catalog")["sku_name"]))
show_names = "sku_id" in df and key != "catalog"
t_edit, t_upload, t_history = st.tabs([":material/edit: Edit", ":material/upload: Upload", ":material/history: Backups"])

with t_edit:
    filt = df
    if "site_id" in df:
        sites = ["All"] + sorted(df["site_id"].unique())
        only = st.segmented_control("Kitchen", sites, default="All", key=f"filt_{key}")
        if only and only != "All":
            filt = df[df["site_id"] == only]
    cfg = {}
    for col, kind in sh.columns.items():
        if col in sh.choices:
            cfg[col] = st.column_config.SelectboxColumn(col, options=list(sh.choices[col]), required=True)
        elif kind in ("int", "float"):
            cfg[col] = st.column_config.NumberColumn(col, min_value=0 if col in sh.non_negative else None,
                                                     step=1 if kind == "int" else None, required=True)
        elif kind == "date":
            cfg[col] = st.column_config.DateColumn(col, format="YYYY-MM-DD", required=True)
    view = filt.assign(product=filt["sku_id"].map(names)) if show_names else filt
    order = None
    if show_names:
        order = list(sh.columns)
        order.insert(order.index("sku_id") + 1, "product")
        cfg["product"] = st.column_config.TextColumn("product", disabled=True, help="From the supplier catalogue")
    edited = st.data_editor(view, key=f"editor_{key}", num_rows="dynamic", hide_index=True, height=440,
                            column_config=cfg, column_order=order, alt=f"Editable {sh.title} sheet")
    edited = edited.drop(columns=["product"], errors="ignore")
    merged = pd.concat([df.drop(filt.index), edited]).reset_index(drop=True)
    dirty = not edited.reset_index(drop=True).equals(filt.reset_index(drop=True))
    errs = sheets.validate(key, merged) if dirty else []
    for e in errs:
        st.error(e, icon=":material/error:")
    a, b, _ = st.columns([1, 1, 2])
    if a.button("Save changes", type="primary", icon=":material/save:", disabled=not dirty or bool(errs),
                width="stretch"):
        backup = sheets.save(key, merged)
        st.toast(f"Saved {sh.title}. Backup: {backup}", icon=":material/check_circle:")
        st.rerun()
    b.download_button("Download CSV", df.to_csv(index=False), sh.file, "text/csv", icon=":material/download:",
                      width="stretch")
    if dirty and not errs:
        st.caption(f"{len(merged)} rows after your changes ({len(merged) - len(df):+d}). Not saved yet.")

with t_upload:
    st.write(f"Upload a CSV with these columns: `{'`, `'.join(sh.columns)}`. It replaces the whole sheet.")
    up = st.file_uploader("CSV file", type="csv", key=f"up_{key}")
    if up is not None:
        new = pd.read_csv(up)
        errs = sheets.validate(key, new)
        st.dataframe(new.head(20), hide_index=True, alt="First rows of the uploaded file")
        for e in errs:
            st.error(e, icon=":material/error:")
        if st.button(f"Replace {sh.title}", type="primary", icon=":material/upload:", disabled=bool(errs)):
            st.toast(f"Replaced {sh.title}. Backup: {sheets.save(key, new)}", icon=":material/check_circle:")
            st.rerun()

with t_history:
    bk = sheets.backups(key)
    if not bk:
        st.caption("No backups yet. One is made every time this sheet is saved or changed by the app.")
    else:
        pick = st.selectbox("Backup", bk, key=f"bk_{key}")
        if st.button("Restore this version", icon=":material/restore:"):
            sheets.restore(key, pick)
            st.toast(f"Restored {pick}", icon=":material/restore:")
            st.rerun()

st.subheader("Start over", icon=":material/restart_alt:")


@st.dialog("Reset all sheets to the demo data?", icon=":material/warning:")
def confirm_reset():
    st.write("Every sheet goes back to the original synthetic data: stock, headcount, menu, recipes, catalogue "
             "and the name dictionary. Your current versions are kept as backups.")
    if st.button("Reset everything", type="primary", icon=":material/restart_alt:", width="stretch"):
        sheets.reset_demo_data()
        st.rerun()


st.caption("Undo POS closes, deliveries and edits in one go.")
if st.button("Reset demo data", icon=":material/restart_alt:"):
    confirm_reset()
st.page_link(PAGES["overview"], label="Back to the overview", icon=":material/dashboard:")
