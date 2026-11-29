"""Central configuration: paths and business defaults."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "outputs"

# Ordering windows (days of consumption one order must cover)
PERISHABLE_COVER_DAYS = 2      # veg, dairy, meat: frequent small drops
DRY_COVER_DAYS = 7             # staples, spices, oil: weekly top-up

# Wastage / trim buffer added on top of theoretical recipe need
CATEGORY_BUFFER = {
    "Vegetables": 0.08,   # peeling, trimming, spoilage
    "Frozen": 0.03,
    "Dairy": 0.05,
    "Meat & Eggs": 0.05,
    "Ready to Cook": 0.05,
    "Staples": 0.02,
    "Oils & Ghee": 0.03,
    "Spices": 0.02,
    "Beverages": 0.02,
}
DEFAULT_BUFFER = 0.05

# SKU matching
FUZZY_AUTO_ACCEPT = 88   # >= this: auto-map, no review
FUZZY_SUGGEST = 60       # >= this: show as suggestion in review queue

# Forecasting
FORECAST_LOOKBACK_WEEKS = 4
