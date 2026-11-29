"""
Where every number comes from. Used by the app's 'How is this worked out?' panels
and exported to the showcase site, so both always tell the same story.

Each entry: what it means, the formula, which sheets feed it, and where to change it.
'page' is the app page (file stem in app_pages/) where the inputs can be changed.
"""
EXPLAIN: dict[str, dict] = {
    "kitchens": dict(
        title="Kitchens",
        what="Kitchens with an order for the delivery day.",
        formula="count of kitchens in the Kitchens sheet",
        sources=["sites"], page="data"),
    "delivery": dict(
        title="Delivery day",
        what="Orders are placed in the evening and delivered the next morning.",
        formula="order date + 1 day (change the order date in the sidebar)",
        sources=[], page="overview"),
    "pax_tomorrow": dict(
        title="People expected tomorrow",
        what="Forecast headcount for the delivery day, after the chef's notes.",
        formula="trimmed mean of the last 4 same-weekdays (drop highest and lowest) ± chef's notes",
        sources=["headcount"], page="headcount"),
    "products": dict(
        title="Products to order",
        what="Order lines across kitchens with at least one pack to buy.",
        formula="count of (kitchen, product) where packs to order > 0",
        sources=["menu", "recipes", "stock", "catalog"], page="orders"),
    "order_value": dict(
        title="Order value",
        what="What the draft order costs at catalogue prices.",
        formula="Σ packs to order × pack price",
        sources=["catalog"], page="cart"),
    "plates": dict(
        title="Plates",
        what="Plates that use this product over the days the order covers.",
        formula="Σ over days and meals: headcount × meal take rate × dish share",
        sources=["headcount", "take_rates", "menu"], page="headcount"),
    "needed": dict(
        title="Needed",
        what="Raw quantity for those plates, straight from the recipes.",
        formula="Σ plates × grams per plate",
        sources=["recipes"], page="data"),
    "buffer": dict(
        title="Trimming buffer",
        what="Extra for peeling, trimming and spillage, set per product type.",
        formula="vegetables 8%, dairy/meat/ready-to-cook 5%, frozen/oil 3%, staples/spices/beverages 2%",
        sources=[], page="data"),
    "in_store": dict(
        title="In the store room",
        what="Current stock for this kitchen. Falls when the POS day is closed, rises when a delivery is received.",
        formula="stock on hand sheet",
        sources=["stock"], page="pos"),
    "packs": dict(
        title="Packs",
        what="Supplier packs to buy, always rounded up so the kitchen never runs short.",
        formula="ceil((needed × (1 + buffer) − in store) ÷ pack size)",
        sources=["catalog", "stock"], page="cart"),
    "cost": dict(
        title="Line cost",
        what="Packs × catalogue price.",
        formula="packs × price per pack",
        sources=["catalog"], page="data"),
    "forecast_error": dict(
        title="Forecast error",
        what="Average % gap between forecast and actual headcount in a walk-forward backtest "
             "over the last two weeks, compared with copying last week's number.",
        formula="mean(|forecast − actual| ÷ actual)",
        sources=["headcount"], page="headcount"),
    "known_names": dict(
        title="Known names",
        what="Chef words already in the name dictionary, matched exactly.",
        formula="ingredient found in Name dictionary sheet",
        sources=["aliases"], page="matching"),
    "fuzzy": dict(
        title="Matched by spelling",
        what="Close spellings of a catalogue product, accepted automatically at 88/100 or above.",
        formula="0.6 × token-set ratio + 0.4 × plain ratio (rapidfuzz)",
        sources=["catalog"], page="matching"),
    "ai": dict(
        title="Matched by AI",
        what="Only when an AI key is set. The model picks from the fuzzy shortlist and cannot invent a product.",
        formula="LLM choice among top candidates, schema-checked",
        sources=["catalog"], page="matching"),
    "review": dict(
        title="Waiting for you",
        what="Ingredients the tool won't guess. Approving one saves it to the name dictionary.",
        formula="confidence below 60, or no candidate",
        sources=["aliases"], page="matching"),
    "hours_week": dict(
        title="Hours saved each week",
        what="Time saved by checking a draft instead of building the order by hand.",
        formula="kitchens × orders a week × (minutes by hand − minutes to check) ÷ 60",
        sources=[], page="impact"),
    "covers": dict(
        title="Covers so far",
        what="Bills rung up on the POS today. One bill is one person's plate for one meal.",
        formula="count of distinct invoice numbers",
        sources=[], page="pos"),
    "actual_pax": dict(
        title="Actual headcount",
        what="Today's headcount backed out of the POS covers. Closing the day writes it to the headcount history.",
        formula="lunch covers ÷ lunch take rate once lunch is over; mid-day, the highest of (meal covers ÷ take rate)",
        sources=["take_rates"], page="pos"),
    "consumed": dict(
        title="Consumed",
        what="Ingredients used by what was sold, mapped to supplier products.",
        formula="Σ items sold × grams per plate, grouped by product",
        sources=["recipes", "aliases"], page="pos"),
}

EXPLAIN.update({
    "trial_packs": dict(
        title="Trial basket packs",
        what="Household packs for a small group, worked out from the same menu and recipes as the bulk order.",
        formula="ceil(people × Σ meals (take rate × dish share × grams per plate) × (1 + buffer) ÷ pack size)",
        sources=["menu", "recipes", "take_rates", "qcom"], page="cart"),
    "trial_total": dict(
        title="Trial basket total",
        what="What the basket costs at the quick-commerce prices last checked for that location.",
        formula="Σ packs × quick-commerce price",
        sources=["qcom"], page="data"),
    "premium": dict(
        title="Quick-commerce premium",
        what="How much more each kg or litre costs on quick-commerce than in the bulk B2B catalogue. "
             "It is the price of skipping a supplier account.",
        formula="(quick-commerce ₹/kg ÷ bulk catalogue ₹/kg) − 1, weighted by basket spend",
        sources=["qcom", "catalog"], page="cart"),
})

SHEET_TITLES = {
    "sites": "Kitchens", "headcount": "Headcount history", "menu": "Menu cycle", "recipes": "Recipes",
    "catalog": "Supplier catalogue", "take_rates": "Meal take rates", "stock": "Stock on hand",
    "aliases": "Name dictionary", "qcom": "Trial basket products",
}
