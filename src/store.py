"""
Supplier cart: turn a kitchen's order into a cart, hand it to a supplier, and receive the delivery.

Three ways out, from most to least automated:
    SupplierConnector   slot for a supplier's partner API (none of the q-commerce apps offer a public one)
    bulk_upload_csv     a file in the shape B2B portals accept for bulk ordering
    search_links        one link per item that opens the supplier's own search for that product

The demo store (place_demo_order) records orders locally so the full loop can be shown
end to end. It never contacts a real supplier.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from urllib.parse import quote_plus

import pandas as pd

from .config import DATA_DIR, OUTPUT_DIR
from .data_loader import DataBundle
from .order_engine import OrderResult

SUPPLIERS = {
    "Hyperpure": "https://www.hyperpure.com/in/search?q={q}",
    "Blinkit": "https://blinkit.com/s/?q={q}",
    "Zepto": "https://www.zeptonow.com/search?query={q}",
    "Swiggy Instamart": "https://www.swiggy.com/instamart/search?query={q}",
}
DEMO_STORE_NAME = "Mandi Direct"
ORDERS_DIR = OUTPUT_DIR / "demo_orders"
_PACK = re.compile(r"\s*\d+(\.\d+)?\s*(kg|g|l|ml|pcs)\b.*$", re.I)
_PAREN = re.compile(r"\s*\(.*?\)")


def search_term(sku_name: str) -> str:
    """'Onion (Nashik Red) 1 kg' -> 'Onion'; what a buyer would type into a supplier's search box."""
    return _PAREN.sub("", _PACK.sub("", sku_name)).strip() or sku_name


def pack_label(size: float, unit: str) -> str:
    if unit == "g":
        return f"{size / 1000:g} kg" if size >= 1000 else f"{size:g} g"
    if unit == "ml":
        return f"{size / 1000:g} L" if size >= 1000 else f"{size:g} ml"
    return f"{size:g} pcs"


def build_cart(res: OrderResult, site_id: str) -> pd.DataFrame:
    """One line per SKU with packs, price and the reason it is in the cart."""
    o = res.order[res.order["site_id"] == site_id]
    cart = pd.DataFrame({
        "sku_id": o["sku_id"], "sku_name": o["sku_name"], "category": o["category"],
        "pack": [pack_label(s, u) for s, u in zip(o["pack_size"], o["pack_unit"])],
        "pack_size": o["pack_size"], "pack_unit": o["pack_unit"],
        "packs": o["packs_to_order"].astype(int), "price": o["price_inr"],
        "line_total": o["line_value_inr"], "for": o["ingredients"],
        "needed": o["net_qty"], "match": o["match_method"],
    }).reset_index(drop=True)
    cart["search"] = cart["sku_name"].map(search_term)
    return cart


def recompute(cart: pd.DataFrame) -> pd.DataFrame:
    cart = cart.copy()
    cart["packs"] = cart["packs"].fillna(0).clip(lower=0).astype(int)
    cart["line_total"] = cart["packs"] * cart["price"]
    return cart[cart["packs"] > 0].reset_index(drop=True)


def search_links(term: str) -> dict[str, str]:
    return {name: tpl.format(q=quote_plus(term)) for name, tpl in SUPPLIERS.items()}


def bulk_upload_csv(cart: pd.DataFrame) -> str:
    out = pd.DataFrame({
        "SKU Code": cart["sku_id"], "Product Name": cart["sku_name"], "Pack": cart["pack"],
        "Quantity": cart["packs"], "Unit Price (INR)": cart["price"], "Line Total (INR)": cart["line_total"],
    })
    return out.to_csv(index=False)


# ------------------------------------------------------------------ demo store orders
def place_demo_order(cart: pd.DataFrame, site_id: str, site_name: str, delivery) -> dict:
    ORDERS_DIR.mkdir(parents=True, exist_ok=True)
    n = len(list(ORDERS_DIR.glob("*.json"))) + 1
    order = {
        "order_id": f"MD-{datetime.now():%y%m%d}-{n:04d}",
        "store": DEMO_STORE_NAME, "site_id": site_id, "site_name": site_name,
        "placed_at": datetime.now().isoformat(timespec="seconds"),
        "delivery": pd.Timestamp(delivery).date().isoformat(),
        "status": "Placed", "items": int(len(cart)), "packs": int(cart["packs"].sum()),
        "total_inr": float(cart["line_total"].sum()),
        "lines": cart[["sku_id", "sku_name", "pack", "pack_size", "pack_unit", "packs", "price", "line_total"]]
        .to_dict("records"),
    }
    _write(order)
    return order


def list_orders() -> list[dict]:
    if not ORDERS_DIR.exists():
        return []
    orders = [json.loads(p.read_text(encoding="utf-8")) for p in ORDERS_DIR.glob("*.json")]
    return sorted(orders, key=lambda o: o["placed_at"], reverse=True)


def receive_order(order: dict, data: DataBundle, data_dir=DATA_DIR) -> int:
    """Add a delivered order to the kitchen's store room. Returns the number of stock rows touched."""
    if order["status"] == "Received":
        return 0
    stock = data.stock.copy()
    for ln in order["lines"]:
        qty = ln["packs"] * ln["pack_size"]
        mask = (stock["site_id"] == order["site_id"]) & (stock["sku_id"] == ln["sku_id"])
        if mask.any():
            stock.loc[mask, "on_hand_qty"] += qty
        else:
            stock = pd.concat([stock, pd.DataFrame([{"site_id": order["site_id"], "sku_id": ln["sku_id"],
                                                     "on_hand_qty": qty, "unit": ln["pack_unit"]}])])
    tmp = (data_dir / "stock_on_hand.csv").with_suffix(".tmp")
    stock.sort_values(["site_id", "sku_id"]).to_csv(tmp, index=False)
    os.replace(tmp, data_dir / "stock_on_hand.csv")
    order["status"] = "Received"
    order["received_at"] = datetime.now().isoformat(timespec="seconds")
    _write(order)
    return len(order["lines"])


def _write(order: dict) -> None:
    (ORDERS_DIR / f"{order['order_id']}.json").write_text(json.dumps(order, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ real supplier connector (slot)
class SupplierConnector:
    """
    Slot for a supplier's ordering API. Hyperpure, Blinkit, Zepto and Instamart do not publish
    a public cart API; B2B partners get integration access by agreement. When that exists,
    implement submit() to post the cart and return the supplier's order reference.
    """
    def __init__(self, name: str):
        self.name = name

    def configured(self) -> bool:
        return bool(os.getenv(f"{self.name.upper().replace(' ', '_')}_API_KEY"))

    def submit(self, cart: pd.DataFrame) -> str:  # pragma: no cover - needs partner access
        raise NotImplementedError(f"No {self.name} ordering API is configured.")
