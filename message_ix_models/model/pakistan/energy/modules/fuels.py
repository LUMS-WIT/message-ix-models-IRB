"""Fuel price sensitivity: a cost adder on coal and gas supply.

The coal and gas prices in the base workbook come from the MESSAGE-GLOBIOM trade chain.
In the reference run the shadow price of coal at the secondary level is 28 USD/kWa in
2030 and 49 USD/kWa in 2050 (3 to 6 USD/MWh thermal), and of gas 76 to 95 USD/kWa
(9 to 11 USD/MWh thermal). These sit well below recent Pakistani import prices, so new
utility solar competes against unrealistically cheap fuel. This module adds a variable
cost (USD/kWa of fuel supplied) to the supply technologies from ``from_year`` on.

The adder values in a config are sensitivity ASSUMPTIONS until sourced (e.g. against
NEPRA fuel cost references or World Bank commodity prices).

Config::

    fuels: {coal_adder: 80, gas_adder: 60, from_year: 2030}
"""

import pandas as pd

from message_ix_models.model.pakistan.energy.config import NODE

COAL = ["coal_imp", "coal_extr", "coal_extr_ch4", "lignite_extr"]
GAS = ["LNG_imp", "gas_imp"] + [f"gas_extr_{i}" for i in range(1, 8)]


def _add(s, techs, adder, from_year) -> pd.DataFrame:
    keys = ["node_loc", "technology", "year_vtg", "year_act", "mode", "time"]
    rows = s.par("output", filters={"technology": techs, "node_loc": [NODE]})[
        keys
    ].drop_duplicates()
    rows = rows[rows.year_act >= from_year]
    vc = s.par("var_cost", filters={"technology": techs, "node_loc": [NODE]})
    out = rows.merge(vc, on=keys, how="left")
    out["value"] = out["value"].fillna(0.0) + adder
    out["unit"] = "USD/kWa"
    return out[keys + ["value", "unit"]]


def apply(s, cfg) -> pd.DataFrame:
    """Write the coal and gas cost adders. Returns the rows written."""
    f = cfg.settings["fuels"]
    y0 = int(f.get("from_year", 2030))
    parts = []
    if f.get("coal_adder"):
        parts.append(_add(s, COAL, float(f["coal_adder"]), y0))
    if f.get("gas_adder"):
        parts.append(_add(s, GAS, float(f["gas_adder"]), y0))
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts, ignore_index=True)
    with s.transact(f"fuels: cost adders {f}"):
        s.add_par("var_cost", df)
    return df
