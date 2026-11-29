"""Load all master/transaction data into one bundle."""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .config import DATA_DIR


@dataclass
class DataBundle:
    sites: pd.DataFrame
    headcount: pd.DataFrame
    catalog: pd.DataFrame
    recipes: pd.DataFrame
    menu: pd.DataFrame
    take_rates: pd.DataFrame
    aliases: pd.DataFrame
    stock: pd.DataFrame


def load_data(data_dir: Path = DATA_DIR) -> DataBundle:
    hc = pd.read_csv(data_dir / "headcount_history.csv", parse_dates=["date"])
    return DataBundle(
        sites=pd.read_csv(data_dir / "sites.csv"),
        headcount=hc,
        catalog=pd.read_csv(data_dir / "catalog.csv"),
        recipes=pd.read_csv(data_dir / "recipes.csv"),
        menu=pd.read_csv(data_dir / "menu_cycle.csv"),
        take_rates=pd.read_csv(data_dir / "meal_take_rates.csv"),
        aliases=pd.read_csv(data_dir / "sku_aliases.csv"),
        stock=pd.read_csv(data_dir / "stock_on_hand.csv"),
    )
