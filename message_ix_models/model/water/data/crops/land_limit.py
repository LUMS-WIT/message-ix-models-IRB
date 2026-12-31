"""Cropland limit per basin -- port of the R model's ``crop_land`` balance.

In the R model (``NEST/MESSAGEix/basin_msggdx_load_inputs.r``, ~line 108 and
335; ``basin_msggdx_setpardef.r`` ``full_balance``), every rainfed and
irrigated crop technology outputs ``crop_land`` (level ``area``) in each of
its growing months, and that commodity is an *equality* balance against
``land_availability_map.csv x 1.2``, with a ``fallow_crop`` technology taking
whatever is not cropped. So in every month, the area under crops growing in
that month cannot exceed the available land; a basin can still crop twice a
year (wheat in rabi, cotton or rice in kharif) on the same land.

This model runs on annual time steps, so the monthly balance becomes one
relation per basin and calendar month::

    crop_land_<basin>_m<month>:
        sum(ACT of rainfed_<crop> and irr_<method>_<crop>, crops growing in month)
        <= land_limit_factor x land_availability_IRB.csv

``fallow_crop`` is the relation's slack. Growing months are those with a
crop coefficient > 0 (``crop_tech_data_IRB.csv``). The factor is
``land_limit_factor`` in ``data/water/crops/config.yaml`` (null: no limit).
"""

import logging

import pandas as pd
from message_ix import make_df

from message_ix_models.model.water.config import Config
from message_ix_models import Context, ScenarioInfo

from .common import (
    CONFIG,
    CROPS,
    IRRIGATION_METHODS,
    basin_code,
    basins_with_crop_data,
    crop_coefficients,
    irr_tech_name,
    rainfed_tech_name,
    read_crop_input_data,
    read_crop_irrigation_water_annual,
    read_land_availability,
)

log = logging.getLogger(__name__)


def _sanitize(basin: str) -> str:
    return basin.replace("|", "_")


def land_limit_factor(context: "Context") -> "float | None":
    """``context.land_limit_factor`` if set, else ``land_limit_factor`` in the
    crops config: a number, or a mapping keyed by basin code (None: no limit)."""
    value = getattr(context, "land_limit_factor", None)
    if value is None:
        value = CONFIG.get("land_limit_factor")
        if isinstance(value, dict):
            value = value.get(basin_code(context))
    return None if value is None else float(value)


def _limits(context: "Context") -> pd.Series:
    """Basin -> cropland limit (Mha), or empty if the limit is off."""
    factor = land_limit_factor(context)
    basins = set(Config.from_context(context).valid_basins or set()) & basins_with_crop_data(context)
    if factor is None or not basins:
        return pd.Series(dtype=float)
    la = read_land_availability(context)
    la = la[la["node"].isin(basins) & (la["value"] > 0)]
    return la.set_index("node")["value"].astype(float) * float(factor)


def _months_by_crop(context: "Context") -> dict[str, list[int]]:
    ccf = crop_coefficients(context)
    return {c: sorted(ccf.loc[ccf["crop"] == c, "month"].unique()) for c in CROPS}


def land_limit_relation_names(context: "Context") -> list[str]:
    """Every ``crop_land_<basin>_m<month>`` relation (one per basin and month
    in which at least one crop grows)."""
    months = sorted({m for ms in _months_by_crop(context).values() for m in ms})
    return [f"crop_land_{_sanitize(b)}_m{m}" for b in sorted(_limits(context).index) for m in months]


def _crop_tech_nodes(context: "Context") -> pd.DataFrame:
    """(technology, crop, node) for every rainfed and irrigated crop
    technology that exists, using the same node filters as
    :mod:`.rainfed` and :mod:`.irrigation_tech`."""
    df = read_crop_input_data(context)
    water = read_crop_irrigation_water_annual(context)
    rows = []
    for crop in CROPS:
        rain = df[(df["crop"] == crop) & (df["par"] == "rain-fed_yield") & (df["value"] > 0)]
        rows += [(rainfed_tech_name(crop), crop, n) for n in rain["node"].unique()]
        irr = df[(df["crop"] == crop) & (df["par"] == "irrigation_yield") & (df["value"] > 0)]
        nodes = set(irr["node"]) & set(water.loc[water["crop"] == crop, "node"])
        rows += [(irr_tech_name(m, crop), crop, n) for m in IRRIGATION_METHODS for n in sorted(nodes)]
    return pd.DataFrame(rows, columns=["technology", "crop", "node"])


def add_land_limit(context: "Context") -> dict[str, pd.DataFrame]:
    """``relation_activity`` and ``relation_upper`` for the cropland limit."""
    limits = _limits(context)
    if limits.empty:
        return {}
    years = [y for y in ScenarioInfo(context.get_scenario()).Y]
    months = _months_by_crop(context)
    techs = _crop_tech_nodes(context)
    techs = techs[techs["node"].isin(limits.index)]

    act, upper = [], []
    for basin, limit in limits.items():
        t = techs[techs["node"] == basin]
        for m in sorted({m for ms in months.values() for m in ms}):
            growing = t[t["crop"].map(lambda c: m in months.get(c, []))]
            if growing.empty:
                continue
            rel = f"crop_land_{_sanitize(basin)}_m{m}"
            g = growing.merge(pd.DataFrame({"year": years}), how="cross")
            act.append(make_df("relation_activity", relation=rel, node_rel="B" + basin, year_rel=g["year"],
                               node_loc="B" + basin, technology=g["technology"], year_act=g["year"], mode="M1",
                               value=1.0, unit="Mha"))
            upper.append(make_df("relation_upper", relation=rel, node_rel="B" + basin, year_rel=years,
                                 value=limit, unit="Mha"))
    if not act:
        return {}
    log.info(f"cropland limit: {len(limits)} basins, {sum(map(len, upper))} relation bounds")
    return {"relation_activity": pd.concat(act, ignore_index=True),
            "relation_upper": pd.concat(upper, ignore_index=True)}
