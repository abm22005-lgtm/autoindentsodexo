"""
Generate the SYNTHETIC dataset used by the tool.

Nothing here is real Sodexo or Hyperpure data. Site names are fictional,
prices are indicative placeholders, and headcounts are simulated.
Run:  python scripts/generate_data.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
DATA = Path(__file__).resolve().parents[1] / "data"
HISTORY_END = pd.Timestamp("2026-11-28")   # last day of history (Saturday)
HISTORY_WEEKS = 10

rng = np.random.default_rng(SEED)

# --------------------------------------------------------------------------
# 1. Sites (10 pilot sites, fictional)
# --------------------------------------------------------------------------
SITES = [
    # site_id, site_name, city, segment, base_pax
    ("S01", "Tech Park A - Hinjewadi", "Pune", "Corporate", 850),
    ("S02", "IT Campus B - Magarpatta", "Pune", "Corporate", 620),
    ("S03", "Mfg Plant C - Chakan", "Pune", "Manufacturing", 1400),
    ("S04", "Bank Ops D - BKC", "Mumbai", "Corporate", 480),
    ("S05", "Pharma Plant E - Taloja", "Navi Mumbai", "Manufacturing", 950),
    ("S06", "GCC Office F - Powai", "Mumbai", "Corporate", 700),
    ("S07", "Engineering College G", "Nashik", "Education", 1100),
    ("S08", "Hospital H - Andheri", "Mumbai", "Healthcare", 380),
    ("S09", "Auto Plant I - Ranjangaon", "Pune", "Manufacturing", 1250),
    ("S10", "Tech Park J - Thane", "Thane", "Corporate", 560),
]
sites = pd.DataFrame(SITES, columns=["site_id", "site_name", "city", "segment", "base_pax"])
# Manufacturing / healthcare / education run 6-7 days; offices mostly 5 + thin Saturday
sites["operating_days"] = sites["segment"].map(
    {"Corporate": "Mon-Sat", "Manufacturing": "Mon-Sun", "Education": "Mon-Sat", "Healthcare": "Mon-Sun"}
)
sites["min_order_value_inr"] = 1500

# --------------------------------------------------------------------------
# 2. Daily headcount history
# --------------------------------------------------------------------------
DOW_PATTERN = {
    "Corporate":     [0.90, 1.00, 1.03, 1.00, 0.82, 0.30, 0.00],
    "Manufacturing": [1.00, 1.00, 1.00, 1.00, 0.98, 0.92, 0.70],
    "Education":     [1.00, 1.00, 1.00, 0.98, 0.95, 0.60, 0.00],
    "Healthcare":    [1.00, 1.00, 1.00, 1.00, 1.00, 0.95, 0.90],
}
dates = pd.date_range(HISTORY_END - pd.Timedelta(days=7 * HISTORY_WEEKS - 1), HISTORY_END, freq="D")
rows = []
for s in sites.itertuples():
    trend = np.linspace(0.97, 1.03, len(dates))  # mild growth
    for i, d in enumerate(dates):
        factor = DOW_PATTERN[s.segment][d.day_of_week]
        if factor == 0:
            continue
        pax = s.base_pax * factor * trend[i] * rng.normal(1.0, 0.05)
        # occasional events / holidays
        if rng.random() < 0.02:
            pax *= rng.choice([0.4, 1.35])
        rows.append((s.site_id, d.date(), int(round(pax))))
headcount = pd.DataFrame(rows, columns=["site_id", "date", "pax"])

# --------------------------------------------------------------------------
# 3. Catalog (Hyperpure-style SKUs; prices are indicative placeholders)
# --------------------------------------------------------------------------
# sku_id, sku_name, category, pack_size, pack_unit(base: g/ml/pcs), price_inr, perishable
CATALOG = [
    ("HP-VEG-001", "Onion (Nashik Red) 1 kg", "Vegetables", 1000, "g", 34, 1),
    ("HP-VEG-002", "Potato (Jyoti) 1 kg", "Vegetables", 1000, "g", 30, 1),
    ("HP-VEG-003", "Tomato (Hybrid) 1 kg", "Vegetables", 1000, "g", 32, 1),
    ("HP-VEG-004", "Green Chilli 500 g", "Vegetables", 500, "g", 40, 1),
    ("HP-VEG-005", "Coriander Leaves 250 g", "Vegetables", 250, "g", 22, 1),
    ("HP-VEG-006", "Curry Leaves 100 g", "Vegetables", 100, "g", 12, 1),
    ("HP-VEG-007", "Ginger 500 g", "Vegetables", 500, "g", 55, 1),
    ("HP-VEG-008", "Garlic (Peeled) 500 g", "Vegetables", 500, "g", 95, 1),
    ("HP-VEG-009", "Capsicum Green 1 kg", "Vegetables", 1000, "g", 60, 1),
    ("HP-VEG-010", "Carrot (Ooty) 1 kg", "Vegetables", 1000, "g", 48, 1),
    ("HP-VEG-011", "French Beans 1 kg", "Vegetables", 1000, "g", 70, 1),
    ("HP-VEG-012", "Cucumber 1 kg", "Vegetables", 1000, "g", 36, 1),
    ("HP-VEG-013", "Cauliflower 1 kg", "Vegetables", 1000, "g", 40, 1),
    ("HP-VEG-014", "Lemon 250 g", "Vegetables", 250, "g", 28, 1),
    ("HP-FRZ-001", "Green Peas Frozen 1 kg", "Frozen", 1000, "g", 120, 1),
    ("HP-DRY-001", "Chakki Atta (Whole Wheat) 10 kg", "Staples", 10000, "g", 420, 0),
    ("HP-DRY-002", "Basmati Rice (Daily) 5 kg", "Staples", 5000, "g", 450, 0),
    ("HP-DRY-003", "Sona Masoori Rice 25 kg", "Staples", 25000, "g", 1350, 0),
    ("HP-DRY-004", "Toor Dal 1 kg", "Staples", 1000, "g", 150, 0),
    ("HP-DRY-005", "Rajma (Red Kidney Beans) 1 kg", "Staples", 1000, "g", 140, 0),
    ("HP-DRY-006", "Kabuli Chana 1 kg", "Staples", 1000, "g", 130, 0),
    ("HP-DRY-007", "Poha (Thick) 1 kg", "Staples", 1000, "g", 60, 0),
    ("HP-DRY-008", "Sooji (Rava) 1 kg", "Staples", 1000, "g", 48, 0),
    ("HP-DRY-009", "Sugar 5 kg", "Staples", 5000, "g", 230, 0),
    ("HP-DRY-010", "Iodised Salt 1 kg", "Staples", 1000, "g", 22, 0),
    ("HP-DRY-011", "Roasted Peanuts 1 kg", "Staples", 1000, "g", 160, 0),
    ("HP-DRY-012", "Moong Dal 1 kg", "Staples", 1000, "g", 140, 0),
    ("HP-OIL-001", "Refined Sunflower Oil 15 L Tin", "Oils & Ghee", 15000, "ml", 2250, 0),
    ("HP-OIL-002", "Pure Ghee 1 L", "Oils & Ghee", 1000, "ml", 620, 0),
    ("HP-SPC-001", "Turmeric Powder 500 g", "Spices", 500, "g", 120, 0),
    ("HP-SPC-002", "Red Chilli Powder 500 g", "Spices", 500, "g", 160, 0),
    ("HP-SPC-003", "Garam Masala 500 g", "Spices", 500, "g", 260, 0),
    ("HP-SPC-004", "Cumin Seeds (Jeera) 500 g", "Spices", 500, "g", 190, 0),
    ("HP-SPC-005", "Mustard Seeds 500 g", "Spices", 500, "g", 70, 0),
    ("HP-SPC-006", "Coriander Powder 500 g", "Spices", 500, "g", 110, 0),
    ("HP-SPC-007", "Kasuri Methi 100 g", "Spices", 100, "g", 60, 0),
    ("HP-DAI-001", "Paneer (Fresh) 1 kg", "Dairy", 1000, "g", 360, 1),
    ("HP-DAI-002", "Curd (Dahi) 5 kg Bucket", "Dairy", 5000, "g", 320, 1),
    ("HP-DAI-003", "Toned Milk 1 L", "Dairy", 1000, "ml", 56, 1),
    ("HP-DAI-004", "Fresh Cream 1 L", "Dairy", 1000, "ml", 240, 1),
    ("HP-DAI-005", "Table Butter 500 g", "Dairy", 500, "g", 270, 1),
    ("HP-BEV-001", "CTC Tea 1 kg", "Beverages", 1000, "g", 420, 0),
    ("HP-MEA-001", "Chicken Curry Cut 1 kg", "Meat & Eggs", 1000, "g", 240, 1),
    ("HP-MEA-002", "Eggs Tray (30 pcs)", "Meat & Eggs", 30, "pcs", 190, 1),
    ("HP-RTC-001", "Idli Batter 1 kg", "Ready to Cook", 1000, "g", 80, 1),
]
catalog = pd.DataFrame(
    CATALOG, columns=["sku_id", "sku_name", "category", "pack_size", "pack_unit", "price_inr", "perishable"]
)

# --------------------------------------------------------------------------
# 4. Recipes: ingredient names are written the way site chefs actually write
#    them (Hindi / short forms / typos). The SKU matcher has to resolve these.
# --------------------------------------------------------------------------
# dish, ingredient (as written by chef), qty_per_portion, unit
RECIPES = [
    # Breakfast
    ("Kanda Poha", "poha mota", 60, "g"), ("Kanda Poha", "pyaz", 25, "g"), ("Kanda Poha", "aloo", 15, "g"),
    ("Kanda Poha", "mungfali", 8, "g"), ("Kanda Poha", "oil", 6, "ml"), ("Kanda Poha", "haldi", 0.5, "g"),
    ("Kanda Poha", "rai", 0.5, "g"), ("Kanda Poha", "hari mirch", 2, "g"), ("Kanda Poha", "kadi patta", 0.5, "g"),
    ("Kanda Poha", "dhaniya", 2, "g"), ("Kanda Poha", "nimbu", 3, "g"), ("Kanda Poha", "sugar", 2, "g"),
    ("Upma", "rava", 55, "g"), ("Upma", "pyaz", 15, "g"), ("Upma", "oil", 6, "ml"), ("Upma", "rai", 0.5, "g"),
    ("Upma", "kadi patta", 0.5, "g"), ("Upma", "hari mirch", 2, "g"), ("Upma", "adrak", 1, "g"),
    ("Upma", "green peas", 8, "g"), ("Upma", "salt", 1.5, "g"),
    ("Idli Sambar", "idli batter", 120, "g"), ("Idli Sambar", "tur dal", 18, "g"), ("Idli Sambar", "tamatar", 15, "g"),
    ("Idli Sambar", "pyaz", 10, "g"), ("Idli Sambar", "sambar masala", 2, "g"), ("Idli Sambar", "oil", 3, "ml"),
    ("Idli Sambar", "rai", 0.3, "g"), ("Idli Sambar", "kadi patta", 0.5, "g"),
    ("Aloo Paratha", "atta", 70, "g"), ("Aloo Paratha", "aloo", 60, "g"), ("Aloo Paratha", "ghee", 6, "ml"),
    ("Aloo Paratha", "hari mirch", 1, "g"), ("Aloo Paratha", "dhaniya", 2, "g"), ("Aloo Paratha", "salt", 1.5, "g"),
    ("Aloo Paratha", "dahi", 50, "g"),
    ("Bread Omelette", "anda", 2, "pcs"), ("Bread Omelette", "pyaz", 15, "g"), ("Bread Omelette", "oil", 4, "ml"),
    ("Bread Omelette", "hari mirch", 1, "g"),
    ("Masala Chai", "chai patti", 3, "g"), ("Masala Chai", "doodh", 80, "ml"), ("Masala Chai", "chini", 8, "g"),
    ("Masala Chai", "adrak", 1, "g"),
    # Lunch mains
    ("Dal Tadka", "toor dal", 35, "g"), ("Dal Tadka", "tamatar", 15, "g"), ("Dal Tadka", "pyaz", 10, "g"),
    ("Dal Tadka", "ghee", 3, "ml"), ("Dal Tadka", "jeera", 0.8, "g"), ("Dal Tadka", "lehsun", 2, "g"),
    ("Dal Tadka", "haldi", 0.5, "g"), ("Dal Tadka", "lal mirch powder", 0.8, "g"), ("Dal Tadka", "salt", 1.5, "g"),
    ("Dal Tadka", "dhaniya", 1.5, "g"),
    ("Moong Dal Fry", "moong dal", 35, "g"), ("Moong Dal Fry", "tamatar", 12, "g"), ("Moong Dal Fry", "ghee", 3, "ml"),
    ("Moong Dal Fry", "jeera", 0.8, "g"), ("Moong Dal Fry", "haldi", 0.5, "g"), ("Moong Dal Fry", "salt", 1.5, "g"),
    ("Jeera Rice", "basmati chawal", 75, "g"), ("Jeera Rice", "jeera", 1, "g"), ("Jeera Rice", "ghee", 3, "ml"),
    ("Jeera Rice", "salt", 1, "g"),
    ("Steamed Rice", "sona masuri rice", 80, "g"),
    ("Chapati", "atta", 60, "g"), ("Chapati", "oil", 2, "ml"),
    ("Paneer Butter Masala", "paneer", 60, "g"), ("Paneer Butter Masala", "tamatar", 50, "g"),
    ("Paneer Butter Masala", "pyaz", 25, "g"), ("Paneer Butter Masala", "butter", 8, "g"),
    ("Paneer Butter Masala", "fresh cream", 10, "ml"), ("Paneer Butter Masala", "kasuri methi", 0.5, "g"),
    ("Paneer Butter Masala", "garam masala", 1, "g"), ("Paneer Butter Masala", "adrak", 2, "g"),
    ("Paneer Butter Masala", "lehsun", 2, "g"), ("Paneer Butter Masala", "lal mirch powder", 1, "g"),
    ("Mix Veg Sabzi", "gajar", 25, "g"), ("Mix Veg Sabzi", "beans", 25, "g"), ("Mix Veg Sabzi", "phool gobhi", 30, "g"),
    ("Mix Veg Sabzi", "green peas", 15, "g"), ("Mix Veg Sabzi", "shimla mirch", 15, "g"),
    ("Mix Veg Sabzi", "pyaz", 15, "g"), ("Mix Veg Sabzi", "tamatar", 20, "g"), ("Mix Veg Sabzi", "oil", 6, "ml"),
    ("Mix Veg Sabzi", "dhania powder", 1, "g"), ("Mix Veg Sabzi", "haldi", 0.5, "g"),
    ("Aloo Gobi", "aloo", 50, "g"), ("Aloo Gobi", "phool gobhi", 50, "g"), ("Aloo Gobi", "pyaz", 15, "g"),
    ("Aloo Gobi", "oil", 6, "ml"), ("Aloo Gobi", "haldi", 0.5, "g"), ("Aloo Gobi", "jeera", 0.5, "g"),
    ("Rajma Masala", "rajma", 40, "g"), ("Rajma Masala", "pyaz", 25, "g"), ("Rajma Masala", "tamatar", 30, "g"),
    ("Rajma Masala", "oil", 6, "ml"), ("Rajma Masala", "adrak", 2, "g"), ("Rajma Masala", "lehsun", 2, "g"),
    ("Rajma Masala", "garam masala", 1, "g"), ("Rajma Masala", "hing", 0.1, "g"),
    ("Chole", "kabuli chana", 40, "g"), ("Chole", "pyaz", 25, "g"), ("Chole", "tamatar", 30, "g"),
    ("Chole", "oil", 6, "ml"), ("Chole", "chole masala", 2, "g"), ("Chole", "adrak", 2, "g"),
    ("Chicken Curry", "chicken", 120, "g"), ("Chicken Curry", "pyaz", 40, "g"), ("Chicken Curry", "tamatar", 30, "g"),
    ("Chicken Curry", "dahi", 20, "g"), ("Chicken Curry", "oil", 8, "ml"), ("Chicken Curry", "adrak", 3, "g"),
    ("Chicken Curry", "lehsun", 3, "g"), ("Chicken Curry", "garam masala", 1.5, "g"),
    ("Chicken Curry", "lal mirch powder", 1.5, "g"),
    ("Egg Curry", "anda", 2, "pcs"), ("Egg Curry", "pyaz", 30, "g"), ("Egg Curry", "tamatar", 30, "g"),
    ("Egg Curry", "oil", 6, "ml"), ("Egg Curry", "garam masala", 1, "g"),
    ("Veg Pulao", "basmati chawal", 70, "g"), ("Veg Pulao", "gajar", 15, "g"), ("Veg Pulao", "beans", 15, "g"),
    ("Veg Pulao", "green peas", 15, "g"), ("Veg Pulao", "ghee", 4, "ml"), ("Veg Pulao", "jeera", 0.5, "g"),
    ("Curd", "dahi", 80, "g"),
    ("Green Salad", "kheera", 40, "g"), ("Green Salad", "gajar", 20, "g"), ("Green Salad", "pyaz", 15, "g"),
    ("Green Salad", "nimbu", 3, "g"),
    # Snacks
    ("Vada Pav Style Aloo Bonda", "aloo", 70, "g"), ("Vada Pav Style Aloo Bonda", "besan", 20, "g"),
    ("Vada Pav Style Aloo Bonda", "oil", 15, "ml"), ("Vada Pav Style Aloo Bonda", "hari mirch", 2, "g"),
    ("Sooji Halwa", "rava", 30, "g"), ("Sooji Halwa", "ghee", 10, "ml"), ("Sooji Halwa", "chini", 25, "g"),
    ("Sooji Halwa", "doodh", 50, "ml"),
]
recipes = pd.DataFrame(RECIPES, columns=["dish", "ingredient", "qty_per_portion", "unit"])

# --------------------------------------------------------------------------
# 5. 7-day cycle menu. share = fraction of that meal's diners taking the dish
# --------------------------------------------------------------------------
MENU = []
week = {
    0: {"Breakfast": ["Kanda Poha", "Masala Chai"], "Lunch": ["Dal Tadka", "Jeera Rice", "Chapati", "Mix Veg Sabzi", "Curd", "Green Salad"], "Snacks": ["Vada Pav Style Aloo Bonda", "Masala Chai"]},
    1: {"Breakfast": ["Idli Sambar", "Masala Chai"], "Lunch": ["Rajma Masala", "Steamed Rice", "Chapati", "Aloo Gobi", "Curd", "Green Salad"], "Snacks": ["Sooji Halwa", "Masala Chai"]},
    2: {"Breakfast": ["Aloo Paratha", "Masala Chai"], "Lunch": ["Moong Dal Fry", "Veg Pulao", "Chapati", "Chicken Curry", "Paneer Butter Masala", "Green Salad"], "Snacks": ["Vada Pav Style Aloo Bonda", "Masala Chai"]},
    3: {"Breakfast": ["Upma", "Masala Chai"], "Lunch": ["Chole", "Steamed Rice", "Chapati", "Mix Veg Sabzi", "Curd", "Green Salad"], "Snacks": ["Sooji Halwa", "Masala Chai"]},
    4: {"Breakfast": ["Bread Omelette", "Kanda Poha", "Masala Chai"], "Lunch": ["Dal Tadka", "Jeera Rice", "Chapati", "Egg Curry", "Paneer Butter Masala", "Green Salad"], "Snacks": ["Vada Pav Style Aloo Bonda", "Masala Chai"]},
    5: {"Breakfast": ["Idli Sambar", "Masala Chai"], "Lunch": ["Rajma Masala", "Steamed Rice", "Chapati", "Aloo Gobi", "Curd"], "Snacks": ["Masala Chai"]},
    6: {"Breakfast": ["Kanda Poha", "Masala Chai"], "Lunch": ["Dal Tadka", "Veg Pulao", "Chapati", "Mix Veg Sabzi", "Curd"], "Snacks": ["Masala Chai"]},
}
SPLIT_SHARE = {  # veg / non-veg or two-option splits
    ("Chicken Curry",): 0.40, ("Paneer Butter Masala",): 0.60, ("Egg Curry",): 0.35,
    ("Bread Omelette",): 0.40,
}
for dow, meals in week.items():
    for meal, dishes in meals.items():
        for dish in dishes:
            share = SPLIT_SHARE.get((dish,), 1.0)
            if dish == "Kanda Poha" and dow == 4:
                share = 0.60
            if dish == "Paneer Butter Masala" and dow == 4:
                share = 0.65
            MENU.append((dow, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][dow], meal, dish, share))
menu = pd.DataFrame(MENU, columns=["dow", "day", "meal", "dish", "share"])

meal_take_rates = pd.DataFrame(
    [("Breakfast", 0.45), ("Lunch", 1.00), ("Snacks", 0.55)], columns=["meal", "take_rate"]
)

# --------------------------------------------------------------------------
# 6. Alias dictionary (seed). The matcher learns new aliases into this file.
# --------------------------------------------------------------------------
ALIASES = [
    ("pyaz", "HP-VEG-001"), ("kanda", "HP-VEG-001"), ("aloo", "HP-VEG-002"), ("batata", "HP-VEG-002"),
    ("tamatar", "HP-VEG-003"), ("hari mirch", "HP-VEG-004"), ("dhaniya", "HP-VEG-005"), ("kothimbir", "HP-VEG-005"),
    ("kadi patta", "HP-VEG-006"), ("adrak", "HP-VEG-007"), ("lehsun", "HP-VEG-008"), ("shimla mirch", "HP-VEG-009"),
    ("gajar", "HP-VEG-010"), ("phool gobhi", "HP-VEG-013"), ("nimbu", "HP-VEG-014"), ("kheera", "HP-VEG-012"),
    ("atta", "HP-DRY-001"), ("basmati chawal", "HP-DRY-002"), ("tur dal", "HP-DRY-004"), ("toor dal", "HP-DRY-004"),
    ("poha mota", "HP-DRY-007"), ("rava", "HP-DRY-008"), ("chini", "HP-DRY-009"), ("mungfali", "HP-DRY-011"),
    ("haldi", "HP-SPC-001"), ("lal mirch powder", "HP-SPC-002"), ("jeera", "HP-SPC-004"), ("rai", "HP-SPC-005"),
    ("dhania powder", "HP-SPC-006"), ("dahi", "HP-DAI-002"), ("doodh", "HP-DAI-003"), ("chai patti", "HP-BEV-001"),
    ("anda", "HP-MEA-002"), ("oil", "HP-OIL-001"),
]
aliases = pd.DataFrame(ALIASES, columns=["alias", "sku_id"])
aliases["source"] = "seed"

# --------------------------------------------------------------------------
# 7. Opening stock on hand per site (simulated physical count)
# --------------------------------------------------------------------------
stock_rows = []
for s in sites.itertuples():
    for c in catalog.itertuples():
        # dry goods: 0-2 packs on shelf; perishables: mostly empty
        if c.perishable:
            packs = rng.choice([0, 0, 0, 0.5, 1])
        else:
            packs = rng.choice([0, 0.5, 1, 1.5, 2])
        if packs:
            stock_rows.append((s.site_id, c.sku_id, round(packs * c.pack_size, 1), c.pack_unit))
stock = pd.DataFrame(stock_rows, columns=["site_id", "sku_id", "on_hand_qty", "unit"])

# --------------------------------------------------------------------------
DATA.mkdir(exist_ok=True)
sites.to_csv(DATA / "sites.csv", index=False)
headcount.to_csv(DATA / "headcount_history.csv", index=False)
catalog.to_csv(DATA / "catalog.csv", index=False)
recipes.to_csv(DATA / "recipes.csv", index=False)
menu.to_csv(DATA / "menu_cycle.csv", index=False)
meal_take_rates.to_csv(DATA / "meal_take_rates.csv", index=False)
aliases.to_csv(DATA / "sku_aliases.csv", index=False)
stock.to_csv(DATA / "stock_on_hand.csv", index=False)

print(f"Wrote synthetic data to {DATA}")
for f in sorted(DATA.glob("*.csv")):
    print(f"  {f.name:<24} {len(pd.read_csv(f)):>5} rows")
