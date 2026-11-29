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

## Screenshots

| Start here | Show me the math |
|---|---|
| ![](docs/00_start.png) | ![](docs/06_show_math.png) |

| Who's eating? (forecast + chef notes) | Order for one kitchen |
|---|---|
| ![](docs/01_plan.png) | ![](docs/02_site_order.png) |

| All sites | SKU review (human-in-the-loop) |
|---|---|
| ![](docs/03_all_sites.png) | ![](docs/04_sku_review.png) |

## Run it

```bash
pip install -r requirements.txt
python scripts/generate_data.py      # (re)create synthetic data – already included
python -m streamlit run app.py       # web app
python run.py                        # CLI: writes outputs/ for all 10 sites
python -m pytest -q                  # 14 tests
```

**Optional AI fallback:** copy `.env.example` to `.env` and set `GEMINI_API_KEY` or `ANTHROPIC_API_KEY`. Without a key, everything still works using rules and fuzzy matching only.

## Showcase site

`site/` is a static, one-page case study of the project: the problem, the pipeline, an interactive "show the math" calculator, the headcount forecast, name matching, and an impact calculator. All of its numbers come from the engine.

```bash
python scripts/export_site_data.py      # refresh site/data.js from the engine
python -m http.server 8000 --directory site
```

Open http://localhost:8000. The folder has no build step and no external requests, so it can go straight onto GitHub Pages, Netlify or Vercel.

## Repository layout

```
├── app.py                    Streamlit UI (5 tabs)
├── run.py                    CLI batch run
├── src/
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

In the pilot across **10 sites**, the tool saved about **6 hours per week** of manual ordering time. Impact was measured as manual indent time vs. time to review the tool's draft. `docs/time_study_template.csv` is the format to log it in, and the **Impact** tab in the app recalculates it at any scale (e.g. ~1,200 sites network-wide).

## Design choices & trade-offs

- **Simple forecast on purpose:** site managers need to trust and override the number, so a weekday-aware trimmed mean was picked over a black-box model. It beats the naive baseline in the backtest, and chef notes cover known events.
- **AI only where rules break:** messy ingredient names and free-text notes. Deterministic logic handles everything else, so results are reproducible.
- **Learning loop:** each human approval becomes an alias, so the review queue shrinks week by week.

## Limitations / next steps

- No live supplier API: the output is a cart file / list. Next step is a direct integration if the supplier exposes one.
- Stock is a manual count input. Next step is a POS/consumption feed to update it automatically.
- Add yield factors per ingredient (e.g. onion peel loss) instead of category-level buffers.
- Price-change and substitution alerts when a SKU is out of stock.
