"""
Ingredient -> Hyperpure SKU matching.

Chefs write "pyaz", "tur dal", "sona masuri rice"; the catalog says
"Onion (Nashik Red) 1 kg". Matching runs as a cascade, cheapest first:

  1. alias      exact hit in the learned alias dictionary          (confidence 100)
  2. fuzzy      rapidfuzz score vs SKU names + aliases >= threshold
  3. llm        LLM picks from the top fuzzy candidates only        (needs API key)
  4. review     nothing confident -> human review queue with top-3 suggestions

Approved review decisions are written back to data/sku_aliases.csv,
so the system gets better every week (human-in-the-loop learning).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from rapidfuzz import fuzz, process

from . import llm
from .config import DATA_DIR, FUZZY_AUTO_ACCEPT, FUZZY_SUGGEST

_PACK_RE = re.compile(r"\b\d+(\.\d+)?\s*(kg|g|l|ml|pcs)\b|\(.*?\)|tin|bucket|tray", re.I)


def normalize(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def core_name(sku_name: str) -> str:
    """'Onion (Nashik Red) 1 kg' -> 'onion'"""
    return normalize(_PACK_RE.sub(" ", sku_name))


@dataclass
class Match:
    ingredient: str
    sku_id: str | None
    method: str              # alias | fuzzy | llm | review
    confidence: float
    suggestions: list[tuple[str, str, float]] = field(default_factory=list)  # (sku_id, name, score)


class SkuMatcher:
    def __init__(self, catalog: pd.DataFrame, aliases: pd.DataFrame, use_llm: bool = True):
        self.catalog = catalog.set_index("sku_id")
        self.alias_map = {normalize(a): s for a, s in zip(aliases["alias"], aliases["sku_id"])}
        self.use_llm = use_llm and llm.available()
        # search space: SKU core names + full names + every alias
        self._choices: list[str] = []
        self._choice_sku: list[str] = []
        for sku_id, row in self.catalog.iterrows():
            for name in {core_name(row["sku_name"]), normalize(row["sku_name"])}:
                self._choices.append(name)
                self._choice_sku.append(sku_id)
        for alias, sku_id in self.alias_map.items():
            self._choices.append(alias)
            self._choice_sku.append(sku_id)
        self._cache: dict[str, Match] = {}

    # ------------------------------------------------------------------
    def _candidates(self, q: str, limit: int = 8) -> list[tuple[str, str, float]]:
        hits = process.extract(q, self._choices, scorer=_score, limit=limit * 3)
        seen, out = set(), []
        for _, score, idx in hits:
            sku = self._choice_sku[idx]
            if sku in seen:
                continue
            seen.add(sku)
            out.append((sku, self.catalog.at[sku, "sku_name"], round(float(score), 1)))
            if len(out) == limit:
                break
        return out

    def match(self, ingredient: str) -> Match:
        q = normalize(ingredient)
        if q in self._cache:
            return self._cache[q]

        if q in self.alias_map:
            m = Match(ingredient, self.alias_map[q], "alias", 100.0)
        else:
            cands = self._candidates(q)
            # Token-subset rule: "salt" is fully inside "iodised salt". If exactly one
            # SKU contains all query tokens, that is a strong signal; if several do
            # ("beans" -> French Beans AND Rajma/Kidney Beans) it is ambiguous -> review.
            q_tokens = set(q.split())
            subset_skus = [
                sku for sku, row in self.catalog.iterrows()
                if len(q) >= 4 and q_tokens <= set(core_name(row["sku_name"]).split())
            ]
            if len(subset_skus) == 1:
                sku = subset_skus[0]
                prior = max([c[2] for c in cands if c[0] == sku], default=0.0)
                cands = [(sku, self.catalog.at[sku, "sku_name"], max(92.0, prior))] + [
                    c for c in cands if c[0] != sku
                ]
            elif len(subset_skus) > 1:
                cands = [
                    (s, self.catalog.at[s, "sku_name"], 75.0) for s in subset_skus
                ] + [c for c in cands if c[0] not in subset_skus]
            best = cands[0] if cands else None
            if best and best[2] >= FUZZY_AUTO_ACCEPT:
                m = Match(ingredient, best[0], "fuzzy", best[2], cands[:3])
            else:
                m = None
                if self.use_llm and cands:
                    m = self._llm_match(ingredient, cands)
                if m is None:
                    sugg = [c for c in cands if c[2] >= FUZZY_SUGGEST][:3]
                    m = Match(ingredient, None, "review", best[2] if best else 0.0, sugg)
        self._cache[q] = m
        return m

    def _llm_match(self, ingredient: str, cands) -> Match | None:
        options = "\n".join(f"- {sku}: {name}" for sku, name, _ in cands)
        prompt = (
            "You map ingredient names written by Indian institutional-kitchen chefs "
            "(often Hindi/Marathi, short forms or typos) to a supplier catalog.\n"
            f'Ingredient: "{ingredient}"\n'
            f"Candidate SKUs (choose ONLY from these):\n{options}\n\n"
            'Return {"sku_id": "<id or null>", "confidence": <0-100>, "reason": "<short>"}. '
            "Use null if none is the same product (e.g. a different spice blend)."
        )
        try:
            out = llm.ask_json(prompt)
            sku = out.get("sku_id")
            conf = float(out.get("confidence", 0))
            valid = {c[0] for c in cands}
            if sku in valid and conf >= 70:
                return Match(ingredient, sku, "llm", conf, cands[:3])
        except Exception:
            return None
        return None

    def match_all(self, ingredients) -> pd.DataFrame:
        rows = []
        for ing in sorted(set(ingredients)):
            m = self.match(ing)
            rows.append({
                "ingredient": ing,
                "sku_id": m.sku_id,
                "sku_name": self.catalog.at[m.sku_id, "sku_name"] if m.sku_id else None,
                "method": m.method,
                "confidence": m.confidence,
                "suggestions": "; ".join(f"{s} {n} ({sc:.0f})" for s, n, sc in m.suggestions),
            })
        return pd.DataFrame(rows)


def _score(a: str, b: str, **kwargs) -> float:
    """Blend: token_set handles 'chicken' vs 'chicken curry cut';
    plain ratio guards against 'masala' matching every masala."""
    return 0.6 * fuzz.token_set_ratio(a, b) + 0.4 * fuzz.ratio(a, b) if a and b else 0.0


def save_alias(alias: str, sku_id: str, data_dir: Path = DATA_DIR, source: str = "approved") -> None:
    """Persist a human-approved mapping so it is an exact alias hit next time."""
    path = data_dir / "sku_aliases.csv"
    df = pd.read_csv(path)
    df = df[df["alias"].map(normalize) != normalize(alias)]
    df = pd.concat([df, pd.DataFrame([{"alias": normalize(alias), "sku_id": sku_id, "source": source}])])
    df.to_csv(path, index=False)
