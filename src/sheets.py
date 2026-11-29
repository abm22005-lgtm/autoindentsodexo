"""
The 'backend sheets': every CSV the engine reads, what it drives, and safe save / restore.
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

from .config import DATA_DIR, ROOT

HISTORY_DIR = DATA_DIR / ".history"


@dataclass(frozen=True)
class Sheet:
    file: str
    title: str
    drives: str
    columns: dict[str, str]            # column -> dtype ("str", "int", "float", "date")
    keys: tuple[str, ...] = ()
    non_negative: tuple[str, ...] = ()
    choices: dict[str, tuple[str, ...]] = field(default_factory=dict)


SHEETS: dict[str, Sheet] = {
    "stock": Sheet(
        "stock_on_hand.csv", "Stock on hand",
        "Subtracted from every order. Lowered by POS consumption when you close a day, raised when you "
        "receive a delivery. Quantities are in grams, millilitres or pieces.",
        {"site_id": "str", "sku_id": "str", "on_hand_qty": "float", "unit": "str"},
        keys=("site_id", "sku_id"), non_negative=("on_hand_qty",), choices={"unit": ("g", "ml", "pcs")}),
    "headcount": Sheet(
        "headcount_history.csv", "Headcount history",
        "The forecast averages the last four same-weekdays from here. Closing a day on the POS page "
        "adds the actual headcount.",
        {"site_id": "str", "date": "date", "pax": "int"}, keys=("site_id", "date"), non_negative=("pax",)),
    "menu": Sheet(
        "menu_cycle.csv", "Menu cycle",
        "Which dishes are served at each meal on each weekday. Share is the fraction of diners who pick "
        "the dish when there is a choice (0.4 chicken, 0.6 paneer).",
        {"dow": "int", "day": "str", "meal": "str", "dish": "str", "share": "float"},
        non_negative=("share",), choices={"meal": ("Breakfast", "Lunch", "Snacks")}),
    "recipes": Sheet(
        "recipes.csv", "Recipes",
        "Grams (or ml, pieces) of each ingredient per plate. Ingredient names are the chef's words; "
        "name matching maps them to supplier products.",
        {"dish": "str", "ingredient": "str", "qty_per_portion": "float", "unit": "str"},
        non_negative=("qty_per_portion",), choices={"unit": ("g", "ml", "pcs")}),
    "catalog": Sheet(
        "catalog.csv", "Supplier catalogue",
        "Products you can order: pack size, unit and price. Orders round up to these packs.",
        {"sku_id": "str", "sku_name": "str", "category": "str", "pack_size": "float", "pack_unit": "str",
         "price_inr": "float", "perishable": "int"},
        keys=("sku_id",), non_negative=("pack_size", "price_inr"), choices={"pack_unit": ("g", "ml", "pcs")}),
    "take_rates": Sheet(
        "meal_take_rates.csv", "Meal take rates",
        "Share of the day's headcount that eats each meal. Lunch is 1.0 by definition.",
        {"meal": "str", "take_rate": "float"}, keys=("meal",), non_negative=("take_rate",)),
    "sites": Sheet(
        "sites.csv", "Kitchens",
        "Kitchen names, cities and the supplier's minimum order value.",
        {"site_id": "str", "site_name": "str", "city": "str", "segment": "str", "base_pax": "int",
         "operating_days": "str", "min_order_value_inr": "float"}, keys=("site_id",)),
    "qcom": Sheet(
        "qcom_basket.csv", "Trial basket products",
        "The quick-commerce product picked for each item in the trial basket: its pack size, price and "
        "link. Prices are what the product page showed on checked_on for that location; update them here.",
        {"sku_id": "str", "platform": "str", "product_id": "str", "product_name": "str", "pack_size": "float",
         "pack_unit": "str", "price_inr": "float", "url": "str", "location": "str", "checked_on": "date"},
        keys=("sku_id",), non_negative=("pack_size", "price_inr"), choices={"pack_unit": ("g", "ml", "pcs")}),
    "aliases": Sheet(
        "sku_aliases.csv", "Name dictionary",
        "Chef words that map straight to a product (pyaz -> Onion). Approvals on the Name matching page land here.",
        {"alias": "str", "sku_id": "str", "source": "str"}, keys=("alias",)),
}


def load(key: str) -> pd.DataFrame:
    sh = SHEETS[key]
    df = pd.read_csv(DATA_DIR / sh.file)
    for col, kind in sh.columns.items():
        if kind == "date" and col in df:
            df[col] = pd.to_datetime(df[col])
    return df


def validate(key: str, df: pd.DataFrame) -> list[str]:
    """Plain-language problems that would break the engine. Empty list means safe to save."""
    sh, errs = SHEETS[key], []
    missing = [c for c in sh.columns if c not in df.columns]
    if missing:
        return [f"Missing column(s): {', '.join(missing)}."]
    df = df[list(sh.columns)]
    for col, kind in sh.columns.items():
        blank = df[col].isna() | (df[col].astype(str).str.strip() == "")
        if blank.any():
            errs.append(f"{col}: {int(blank.sum())} empty cell(s), first on row {int(blank.idxmax()) + 1}.")
            continue
        if kind in ("int", "float"):
            bad = pd.to_numeric(df[col], errors="coerce").isna()
            if bad.any():
                errs.append(f"{col}: “{df.loc[bad.idxmax(), col]}” on row {int(bad.idxmax()) + 1} is not a number.")
        if kind == "date":
            bad = pd.to_datetime(df[col], errors="coerce").isna()
            if bad.any():
                errs.append(f"{col}: “{df.loc[bad.idxmax(), col]}” on row {int(bad.idxmax()) + 1} is not a date "
                            "(use YYYY-MM-DD).")
    for col in sh.non_negative:
        vals = pd.to_numeric(df[col], errors="coerce")
        if (vals < 0).any():
            errs.append(f"{col}: negative value on row {int((vals < 0).idxmax()) + 1}.")
    for col, allowed in sh.choices.items():
        bad = ~df[col].isin(allowed)
        if bad.any():
            errs.append(f"{col}: “{df.loc[bad.idxmax(), col]}” on row {int(bad.idxmax()) + 1}; "
                        f"use one of {', '.join(allowed)}.")
    if sh.keys and not errs:
        dup = df.duplicated(list(sh.keys), keep=False)
        if dup.any():
            errs.append(f"Duplicate {' + '.join(sh.keys)} on row {int(dup.idxmax()) + 1}; each must appear once.")
    return errs


def save(key: str, df: pd.DataFrame) -> str:
    """Back up the current file, then write the new one atomically. Returns the backup name."""
    sh = SHEETS[key]
    path = DATA_DIR / sh.file
    HISTORY_DIR.mkdir(exist_ok=True)
    backup = HISTORY_DIR / f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    if path.exists():
        backup.write_bytes(path.read_bytes())
    out = df[list(sh.columns)].copy()
    for col, kind in sh.columns.items():
        if kind == "date":
            out[col] = pd.to_datetime(out[col]).dt.strftime("%Y-%m-%d")
    tmp = path.with_suffix(".tmp")
    out.to_csv(tmp, index=False)
    os.replace(tmp, path)
    return backup.name


def backups(key: str) -> list[str]:
    stem = (DATA_DIR / SHEETS[key].file).stem
    return sorted((p.name for p in HISTORY_DIR.glob(f"{stem}_*.csv")), reverse=True) if HISTORY_DIR.exists() else []


def restore(key: str, backup_name: str) -> None:
    src = HISTORY_DIR / backup_name
    save(key, pd.read_csv(src))


def reset_demo_data() -> None:
    """Regenerate every sheet from the synthetic-data script (backs up the current files first)."""
    for key in SHEETS:
        path = DATA_DIR / SHEETS[key].file
        if path.exists():
            HISTORY_DIR.mkdir(exist_ok=True)
            (HISTORY_DIR / f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}_reset.csv").write_bytes(path.read_bytes())
    subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_data.py")], check=True, cwd=ROOT)


def data_version() -> str:
    """Changes whenever any sheet changes; used to refresh cached engine runs."""
    return "|".join(f"{(DATA_DIR / s.file).stat().st_mtime_ns}" for s in SHEETS.values())
