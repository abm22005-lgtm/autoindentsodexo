"""
Turn free-text chef / site-manager notes into structured headcount adjustments.

Examples it understands (case-insensitive, one per line or separated by ';'):
    add 120 pax lunch friday S05
    S03 event +200 on wed
    site 2 closed saturday
    S01 reduce 15% thursday
    S08 expect 300 lunch 2026-12-03
    extra 40 breakfast tomorrow          (no site -> applies to default site / all sites)

Rule-based parsing runs first (fast, deterministic, offline). If a line
cannot be parsed and an LLM key is configured, the LLM is asked to return
the same JSON schema; its output is validated before use.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

import pandas as pd

from . import llm

DAYS = {
    "mon": 0, "monday": 0, "tue": 1, "tues": 1, "tuesday": 1, "wed": 2, "wednesday": 2,
    "thu": 3, "thur": 3, "thurs": 3, "thursday": 3, "fri": 4, "friday": 4,
    "sat": 5, "saturday": 5, "sun": 6, "sunday": 6,
}
MEALS = {"breakfast": "Breakfast", "nashta": "Breakfast", "lunch": "Lunch", "snacks": "Snacks", "snack": "Snacks"}


@dataclass
class Adjustment:
    site_id: str          # "S03" or "ALL"
    date: pd.Timestamp
    action: str           # add | pct | set | closed
    value: float
    meal: str | None      # None = whole day
    source_text: str
    parsed_by: str = "rules"


def _resolve_date(text: str, window: list[pd.Timestamp], today: pd.Timestamp):
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if m:
        return pd.Timestamp(m.group(1))
    m = re.search(r"\b(\d{1,2})[/-](\d{1,2})\b", text)
    if m:
        return pd.Timestamp(year=today.year, month=int(m.group(2)), day=int(m.group(1)))
    if "day after tomorrow" in text:
        return today + pd.Timedelta(days=2)
    if "tomorrow" in text or "kal" in text.split():
        return today + pd.Timedelta(days=1)
    for word in re.findall(r"[a-z]+", text):
        if word in DAYS:
            for d in window:
                if d.day_of_week == DAYS[word]:
                    return d
    return None


def _parse_line(line: str, window, today, default_site: str) -> Adjustment | None:
    t = line.lower().strip()
    if not t:
        return None
    site = default_site
    m = re.search(r"\b(?:s|site[\s-]?)(\d{1,2})\b", t)
    if m:
        site = f"S{int(m.group(1)):02d}"
        t_wo_site = t[: m.start()] + " " + t[m.end():]
    else:
        t_wo_site = t
    date = _resolve_date(t_wo_site, window, today)
    if date is None:
        return None
    meal = next((v for k, v in MEALS.items() if re.search(rf"\b{k}\b", t)), None)

    # strip dates so their digits are not read as pax numbers
    nums_text = re.sub(r"\d{4}-\d{2}-\d{2}|\b\d{1,2}[/-]\d{1,2}\b", " ", t_wo_site)

    if re.search(r"\b(closed|holiday|shut|band|off)\b", t):
        return Adjustment(site, date, "closed", 0, meal, line)
    m = re.search(r"([+-]?\d+(?:\.\d+)?)\s*%", nums_text)
    if m:
        val = float(m.group(1))
        if re.search(r"\b(reduce|less|down|cut|minus|kam)\b", t) and val > 0:
            val = -val
        return Adjustment(site, date, "pct", val, meal, line)
    m = re.search(r"([+-]?\d+)", nums_text)
    if not m:
        return None
    val = float(m.group(1))
    if re.search(r"\b(expect|set|only|total|exactly)\b", t):
        return Adjustment(site, date, "set", abs(val), meal, line)
    if re.search(r"\b(reduce|less|minus|cut|kam)\b", t) and val > 0:
        val = -val
    return Adjustment(site, date, "add", val, meal, line)


def _llm_parse(line: str, window, today, default_site: str) -> Adjustment | None:
    days = ", ".join(f"{d.date()} ({d.day_name()})" for d in window)
    prompt = (
        "Convert a cafeteria site manager's note into a headcount adjustment.\n"
        f'Note: "{line}"\nToday: {today.date()}. Valid dates: {days}.\n'
        f"Default site if none mentioned: {default_site}. Site ids look like S01..S10.\n"
        'Return {"site_id": str, "date": "YYYY-MM-DD", "action": "add|pct|set|closed", '
        '"value": number, "meal": "Breakfast|Lunch|Snacks|null"} or {"skip": true} if not an adjustment.'
    )
    try:
        out = llm.ask_json(prompt)
        if out.get("skip"):
            return None
        if out["action"] not in {"add", "pct", "set", "closed"}:
            return None
        meal = out.get("meal") if out.get("meal") in {"Breakfast", "Lunch", "Snacks"} else None
        return Adjustment(
            out["site_id"], pd.Timestamp(out["date"]), out["action"], float(out.get("value", 0)),
            meal, line, "llm",
        )
    except Exception:
        return None


def parse_instructions(
    text: str, window: list[pd.Timestamp], today: pd.Timestamp, default_site: str = "ALL"
) -> tuple[list[Adjustment], list[str]]:
    """Return (adjustments, unparsed_lines)."""
    window = [pd.Timestamp(d) for d in window]
    adjustments, unparsed = [], []
    for line in re.split(r"[\n;]+", text or ""):
        line = line.strip()
        if not line:
            continue
        adj = _parse_line(line, window, pd.Timestamp(today), default_site)
        if adj is None and llm.available():
            adj = _llm_parse(line, window, pd.Timestamp(today), default_site)
        if adj is None:
            unparsed.append(line)
        else:
            adjustments.append(adj)
    return adjustments, unparsed


def adjustments_frame(adjs: list[Adjustment]) -> pd.DataFrame:
    cols = ["site_id", "date", "action", "value", "meal", "source_text", "parsed_by"]
    return pd.DataFrame([asdict(a) for a in adjs], columns=cols)
