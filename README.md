# 🥬 AI Grocery Ordering for Institutional Site Kitchens

**Live case study:** https://abm22005-lgtm.github.io/autoindentsodexo/

Auto-generates the daily / weekly grocery indent for contract-catering site kitchens and maps it to a B2B supplier catalog (Hyperpure-style SKUs). It turns a manual, chef-by-chef ordering routine into a draft the unit manager only has to **review and approve**.

> **Context:** This rebuilds a procurement-digitization pilot from my internship (Growth/Consulting) at Sodexo India.
> **All data in this repository is synthetic.** Site names, prices, headcounts and stock are simulated. No client or company data is included. This is not an official Sodexo or Zomato/Hyperpure product.

---

## The problem

A contract caterer runs hundreds of on-site kitchens (corporate cafeterias, plants, campuses, hospitals). At each site, someone works out tomorrow's grocery order by hand:

- guesses headcount from memory,
- multiplies the cycle menu by recipe quantities in a notebook or Excel,
- checks the store room,
- types the order into the supplier app item by item, translating "pyaz", "tur dal" and "kadi patta" into catalog SKUs.

That takes time, varies from person to person, and leads to over-ordering (wastage) or stock-outs (emergency local buying at higher prices).

## What the tool does

```mermaid
flowchart LR
    A[Headcount history] --> B[Forecast pax<br/>same-weekday trimmed mean]
    N[Chef notes<br/>'add 120 lunch Fri S05'] --> C[Adjusted pax per meal]
    B --> C
    M[Cycle menu + recipes] --> D[Ingredient need<br/>pax × share × g/portion]
    C --> D
    D --> E{SKU matcher}
    E -->|alias| F[Mapped SKUs]
    E -->|fuzzy| F
    E -->|AI, constrained| F
    E -->|low confidence| R[Human review queue]
    R -->|approve → learn alias| E
    F --> G[Net of stock + wastage buffer<br/>round up to pack size]
    S[Stock on hand] --> G
    G --> O[WhatsApp indent · Hyperpure cart CSV · Excel workbook]
```

| Step | Logic |
|---|---|
| **1. Forecast** | Per site, per weekday: trimmed mean of the last 4 same-weekdays (drops the highest and lowest day, so one-off events don't skew it). Walk-forward backtest compares it with the naive "same day last week" method. |
| **2. Chef notes** | Plain-language notes become structured adjustments: `S03 event +200 on wed`, `site 2 closed saturday`, `S01 reduce 15% thursday`, `S08 expect 300 lunch 2026-12-03`. Rules run first; an LLM is the fallback, and its output is schema-validated. |
| **3. Menu explosion** | meal pax × dish share (e.g. 40% choose chicken) × recipe grams per portion → ingredient need per site per day. |
| **4. SKU matching** | Runs as a cascade: **exact alias → fuzzy (rapidfuzz + token-subset rule) → AI (can only choose from the candidates) → human review**. Approved mappings are saved and become exact aliases next time. |
| **5. Netting** | need × (1 + category wastage buffer) − stock on hand. Perishables cover 2 days, dry stores 7 (configurable). |
| **6. Pack rounding** | Rounds up to supplier pack sizes and flags orders below the minimum order value. |
| **7. Outputs** | WhatsApp-ready indent, per-site cart CSV, and a consolidated Excel workbook (site summary, order lines, SKU consolidation, review queue, forecast, mapping). |

**Guard rails**
- The AI never invents SKUs.
- Unknown items (e.g. *hing*, *chole masala*) never slip into an order silently. They go to review, or get flagged as "buy locally".
- Every line shows how it was matched (`alias / fuzzy / llm`).

## The daily loop

The order is one step in a loop that learns from what actually happened:

```
forecast headcount -> draft the order -> fill the cart -> receive the delivery
        ^                                                        |
        |                                                        v
 close the day  <-  POS sales use up stock through the day  <----+
 (actual headcount -> headcount history, consumption -> stock on hand)
```

| Step | Where | What happens |
|---|---|---|
| **Cart** | Cart & checkout | The order becomes an editable cart at supplier pack sizes. Send it to the demo store, open each item in the supplier's own search (Hyperpure, Blinkit, Zepto, Instamart), or download a bulk-upload CSV. |
| **Demo store** | Demo store | *Mandi Direct*, a stand-in B2B store. "Fill cart from today's order" loads every line; placing an order saves it locally. No real supplier is contacted. |
| **Receive** | Cart & checkout | "Mark received" adds the delivered packs to the kitchen's stock on hand. |
| **POS** | POS live feed | A simulated Petpooja feed rings up bills through the day (one bill = one plate). Sales × recipes = ingredients used, shown against stock in real time. You can also upload a real Petpooja item-wise sales report as CSV. |
| **Close the day** | POS live feed | Writes the actual headcount (lunch covers ÷ lunch take rate) to the headcount history and subtracts consumption from stock, so tomorrow's forecast and order start from facts. |
| **Sheets** | Data sheets | Edit, upload or restore every CSV the engine reads, with validation and automatic backups. |

Every number in the app has a **Show the math** panel: what it means, the formula, which sheets it comes from, and a link to the page where you change it. The showcase site uses the same explanations (`src/explain.py`).

### Two buckets: bulk order and trial basket

The Cart page (and the site's cart section) has a toggle:

- **Bulk order**: the kitchen's full order at B2B supplier pack sizes (5 kg buckets, 15 L tins, 25 kg sacks).
- **Trial basket**: 12 everyday items (onion, potato, tomato, green chilli, coriander, ginger, toned milk, curd, toor dal, poha, atta, tea) in household packs, each linked to the exact product page on Blinkit for Hinjewadi Phase 1, Pune. Quantities come from the same menu and recipes: `ceil(people × per-person need × (1 + buffer) ÷ pack size)`. 20 people on the Monday menu comes to about ₹1,300.

The trial basket exists because quick-commerce needs no business account: it is the way to run the loop for real before a B2B supplier account (which needs a HoReCa licence) is in place. The page also shows what that convenience costs, item by item: quick-commerce is about 40% more per kg than the bulk catalogue for this basket.

Product picks and prices live in `data/qcom_basket.csv` (editable on the Data sheets page, with the date each price was checked; prices older than 14 days are flagged). Nothing places the order automatically: each line opens the product, you add it, review the cart and pay in the app.

**Real integrations.** Hyperpure, Blinkit, Zepto and Instamart don't publish a cart API, and Petpooja's API is for approved partners. Both have connector slots ready (`SupplierConnector` in `src/store.py`, `PetpoojaConnector` in `src/pos.py`): add the credentials to `.env` and implement one method each.

**Demo links:** `/store?fill=S01` opens the demo store with S01's cart filled; `/pos?at=13:15` opens the POS feed at 13:15.

## Screenshots

| Overview | Cart & checkout |
|---|---|
| ![](docs/10_overview.png) | ![](docs/11_cart.png) |

| Demo store | POS live feed |
|---|---|
| ![](docs/12_store.png) | ![](docs/15_pos.png) |

| Data sheets | Kitchen order |
|---|---|
| ![](docs/13_data.png) | ![](docs/14_orders.png) |

## Run it

```bash
pip install -r requirements.txt
python scripts/generate_data.py      # (re)create synthetic data – already included
python -m streamlit run app.py       # web app
python run.py                        # CLI: writes outputs/ for all 10 sites
python -m pytest -q                  # 28 tests
```

**Optional AI fallback:** copy `.env.example` to `.env` and set `GEMINI_API_KEY` or `ANTHROPIC_API_KEY`. Without a key, everything still works using rules and fuzzy matching only.

## Showcase site

`site/` is a static, one-page case study of the project: the problem, the pipeline, a "show the math" calculator, the headcount forecast, name matching, an editable cart with supplier links, a replay of a simulated POS day, the data sheets, and an impact calculator. Every number opens a panel with its formula and source. All of it comes from the engine.

```bash
python scripts/export_site_data.py      # refresh site/data.js from the engine
python -m http.server 8000 --directory site
```

Open http://localhost:8000. The folder has no build step and no external requests, so it can go straight onto GitHub Pages, Netlify or Vercel.

## Repository layout

```
├── app.py                    Streamlit entry point: navigation + order settings
├── app_pages/                overview, headcount, orders, kitchens, matching, cart, store, pos, data, impact
├── run.py                    CLI batch run
├── src/
│   ├── pos.py                Petpooja-format POS simulator, consumption, close-the-day
│   ├── store.py              cart, supplier search links, bulk CSV, demo store orders, receiving
│   ├── trial.py              trial basket: household packs for N people, quick-commerce links and premium
│   ├── trial_ui.py           the Trial basket half of the Cart page
│   ├── sheets.py             sheet definitions, validation, save with backup, reset
│   ├── explain.py            "show the math" text for every number (app + site)
│   ├── ui.py                 shared Streamlit helpers and the cached engine run
│   ├── forecast.py           headcount forecast + backtest
│   ├── chef_instructions.py  free-text notes → adjustments (rules + LLM fallback)
│   ├── sku_matcher.py        ingredient → SKU cascade, alias learning
│   ├── order_engine.py       menu explosion, netting, pack rounding, guard rails
│   ├── exporters.py          Excel / cart CSV / WhatsApp text
│   ├── llm.py                Gemini / Claude over plain HTTPS (no SDK)
│   └── config.py             buffers, cover days, thresholds
├── data/                     synthetic CSVs (10 sites, 10 weeks history, 45 SKUs, 140 recipe lines)
├── outputs/                  sample generated orders
├── site/                     static showcase site (index.html, styles.css, main.js, data.js)
├── docs/                     screenshots, time-study template
└── tests/                    pytest suite
```

## Pilot impact

In the pilot across **10 sites**, the tool saved about **6 hours per week** of manual ordering time. Impact was measured as manual indent time vs. time to review the tool's draft. `docs/time_study_template.csv` is the format to log it in, and the **Time saved** page in the app recalculates it at any scale (e.g. ~1,200 sites network-wide).

## Design choices & trade-offs

- **Simple forecast on purpose:** site managers need to trust and override the number, so a weekday-aware trimmed mean was picked over a black-box model. It beats the naive baseline in the backtest, and chef notes cover known events.
- **AI only where rules break:** messy ingredient names and free-text notes. Deterministic logic handles everything else, so results are reproducible.
- **Learning loop:** each human approval becomes an alias, so the review queue shrinks week by week.

## Limitations / next steps

- No live supplier API: the cart goes out as a file, search links or the demo store. Next step is a partner integration through `SupplierConnector`.
- The POS feed is simulated (or uploaded as CSV). Next step is Petpooja partner credentials through `PetpoojaConnector`.
- Add yield factors per ingredient (e.g. onion peel loss) instead of category-level buffers.
- Price-change and substitution alerts when a SKU is out of stock.
