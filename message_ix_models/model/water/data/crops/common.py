"""Shared configuration and data readers for the crop/rainfed/irrigation
technology port (see :mod:`land`, :mod:`rainfed`, :mod:`irrigation_tech` for
the technologies themselves). Mirrors the role :mod:`network`'s top-of-file
``CONFIG``/``_basin_region_map`` play for that module -- one place that
knows how to load the archetype config and read the real, crosswalked CSVs
:mod:`message_ix_models.model.water.data.pre_processing.build_crop_data_IRB`
produces, so ``land.py``/``rainfed.py``/``irrigation_tech.py`` don't each
reimplement it.
"""

import logging

import pandas as pd
import yaml

from message_ix_models.model.water.config import Config
from message_ix_models import Context
from message_ix_models.model.water.utils import basin_region_map, is_basin_code
from message_ix_models.util import package_data_path

log = logging.getLogger(__name__)

# Load configuration (crop list, irrigation-method archetypes, constants)
# once at import time -- same convention as network.CONFIG.
_CONFIG_PATH = package_data_path("water", "crops", "config.yaml")
with open(_CONFIG_PATH) as f:
    CONFIG = yaml.safe_load(f)

#: The 9 modeled crops.
CROPS: list[str] = CONFIG["crops"]

#: The 7 irrigation methods -> per-method archetype dict (currently just
#: ``historical_capacity: bool``).
IRRIGATION_METHODS: dict[str, dict] = CONFIG["irrigation_methods"]

__all__ = [
    "CONFIG",
    "CROPS",
    "IRRIGATION_METHODS",
    "annual_yield_factor",
    "basin_code",
    "basin_region_map",
    "crop_coefficients",
    "country_group_of",
    "crop_land_commodity",
    "crop_tech_name",
    "crop_yield_commodity",
    "irr_tech_name",
    "rainfed_tech_name",
    "read_bottom_up_crop_water_demand",
    "read_crop_food_demand",
    "read_crop_input_data",
    "read_crop_irrigation_water",
    "read_crop_tech_data",
    "read_emission_factor",
    "read_irr_tech_data",
    "read_irrigation_demand_growth",
    "read_land_availability",
]


def crop_tech_name(crop: str) -> str:
    return f"crop_{crop}"


def rainfed_tech_name(crop: str) -> str:
    return f"rainfed_{crop}"


def irr_tech_name(method: str, crop: str) -> str:
    return f"{method}_{crop}"


def crop_land_commodity(crop: str) -> str:
    return f"{crop}_land"


def crop_yield_commodity(crop: str) -> str:
    return f"{crop}_yield"


def country_group_of(node: str) -> str:
    """This basin's IRB country group, from the ``BCU_name`` convention
    every data file here already uses (``"<id>|<REGION>"``, e.g.
    ``"12|PAKISTAN"`` -> ``"PAKISTAN"``). Same split
    ``build_irrigation_demand_lgrip30.region_group_of_irb`` uses -- kept
    here too (not imported from there) since that module's top-level
    surface pulls in an optional geopandas/rasterio dependency this
    package doesn't otherwise need."""
    return node.split("|", 1)[1]


#: Basin code used when no context names one (the original Indus set).
DEFAULT_BASIN_CODE = "IRB"


def basin_code(context: "Context | None" = None) -> str:
    """Basin code of the run (``context.regions``, e.g. ``IRB`` or ``IRBP``).

    Every basin-specific crop file is named ``<stem>_<code>.csv``. Without a
    context, the most recent :class:`.Context` instance is used, and
    :data:`DEFAULT_BASIN_CODE` if there is none or it is not a basin code.
    """
    if context is None:
        try:
            context = Context.get_instance(-1)
        except Exception:
            context = None
    code = getattr(context, "regions", None) if context is not None else None
    # Crop data exists only for basin node sets; any other region set (R12,
    # a country) keeps the original behaviour of reading the Indus files,
    # whose basin names never match that set's basins.
    return code if is_basin_code(code) else DEFAULT_BASIN_CODE


def _read_crop_csv(stem: str, context: "Context | None" = None) -> pd.DataFrame:
    """Read ``<stem>_<basin code>.csv``, one of the clean crop CSVs (built by
    ``build_crop_data_IRB.py`` for the Indus set).

    Returns an empty frame (with a logged warning) if the file doesn't
    exist -- same safe-no-op convention as :func:`network.read_basin_links`.
    There is deliberately no fallback to another basin's file: node names
    differ between node sets, so a silent fallback would drop every basin.
    """
    filename = f"{stem}_{basin_code(context)}.csv"
    path = package_data_path("water", "crops", filename)
    if not path.exists():
        log.warning(
            "No %s found; crop module adds no technologies from this file.",
            filename,
        )
        return pd.DataFrame()
    return pd.read_csv(path)


def basins_with_crop_data(context: "Context | None" = None) -> set[str]:
    """Every BCU_name present in the real, committed crop data -- independent
    of any one context's ``valid_basins``.

    Used to decide whether this module applies to a given context at all
    (e.g. an R12/global-model context has its own, unrelated basin naming
    that will never overlap with this Indus-specific data): the crop CSVs
    are not region-suffixed like ``basin_links_<regions>.csv``, so without
    this check the module would otherwise appear "applicable" (non-empty
    ``valid_basins``) for any region and silently register 9 crop
    technologies with no real data behind them. See
    :func:`.land.crop_technology_names`.
    """
    df = _read_crop_csv("crop_input_data", context)
    return set(df["node"]) if not df.empty else set()


def _filter_basins(df: pd.DataFrame, context: "Context") -> pd.DataFrame:
    """Filter a node-keyed frame to ``context.water.valid_basins``, if set."""
    if df.empty or "node" not in df.columns:
        return df
    valid_basins = Config.from_context(context).valid_basins
    if not valid_basins:
        return df
    return df[df["node"].isin(valid_basins)].reset_index(drop=True)


def read_crop_input_data(context: "Context") -> pd.DataFrame:
    """Per-crop 2015 land area (irrigated/rainfed) and yield.

    Columns: crop, par, node (BCU_name), time, unit, value. ``par`` in
    {crop_irr_land_2015, crop_rainfed_land_2015, irrigation_yield,
    rain-fed_yield}.
    """
    return _filter_basins(_read_crop_csv("crop_input_data", context), context)


def read_crop_irrigation_water(context: "Context") -> pd.DataFrame:
    """Crop water requirement, MCM/day per Mha, baseline climate scenario.

    Columns: crop, node (BCU_name), year, time, value.
    """
    return _filter_basins(_read_crop_csv("crop_irrigation_water", context), context)


def read_bottom_up_crop_water_demand(context: "Context") -> pd.DataFrame:
    """Bottom-up, crop-area x crop-water-requirement basin water demand
    estimate (MCM/year), built from real SPAM2020 harvested-area data
    crossed with this module's own :func:`read_crop_irrigation_water_annual`
    -- a second, independent estimate alongside the historical-withdrawal
    floor :mod:`.irrigation_tech` already uses, NOT a replacement for it.
    See :mod:`.bottom_up_water_demand`'s module docstring for the full
    method and its honest caveats (net crop water requirement, not gross
    withdrawal; "fodder" in the source data is a stand-in for oilseeds/
    tobacco, not real fodder).

    Columns: node (BCU_name), value (MCM/year), unit.
    """
    return _filter_basins(_read_crop_csv("bottom_up_crop_water_demand", context), context)


def read_crop_irrigation_water_annual(context: "Context") -> pd.DataFrame:
    """Crop water requirement, day-weighted from monthly MCM/day/Mha to an
    annual MCM/Mha total, per (crop, node, year).

    The source data is decadal (year in {2010, 2020, ..., 2060}) --
    :func:`.irrigation_tech.add_irrigation_techs` maps each model year to
    the nearest available year here rather than requiring an exact match.
    """
    return annualize_monthly(read_crop_irrigation_water(context), ["crop", "node", "year"])


def read_land_availability(context: "Context") -> pd.DataFrame:
    """Total available land, Mha. Columns: node (BCU_name), value, units."""
    return _filter_basins(_read_crop_csv("land_availability", context), context)


def read_crop_tech_data(context: "Context | None" = None) -> pd.DataFrame:
    """Per-crop costs/crop coefficient. Flat table (no node dimension --
    applies to every Pakistan basin alike). Columns: crop, par, time, unit,
    value."""
    return _read_crop_csv("crop_tech_data", context)


def crop_coefficients(context: "Context | None" = None) -> pd.DataFrame:
    """Monthly crop coefficient per crop, growing months only (ccf > 0).
    Columns: crop, month (int), ccf."""
    df = read_crop_tech_data(context)
    if df.empty:
        return pd.DataFrame(columns=["crop", "month", "ccf"])
    df = df[df["par"] == "crop_coef"].assign(month=lambda d: d["time"].astype(int),
                                             ccf=lambda d: d["value"].astype(float))
    return df[df["ccf"] > 0][["crop", "month", "ccf"]].reset_index(drop=True)


def annual_yield_factor(context: "Context | None" = None) -> dict[str, float]:
    """Crop -> multiplier from the GAEZ yield to the annual yield.

    The sum of the crop coefficients over the growing months when
    ``annual_yield_from_crop_coef`` is on (see config.yaml), else 1.
    """
    calib = yield_calibration(context)
    if not CONFIG.get("annual_yield_from_crop_coef", False):
        return {c: calib.get(c, 1.0) for c in CROPS}
    s = crop_coefficients(context).groupby("crop")["ccf"].sum()
    missing = [c for c in CROPS if c not in s.index]
    if missing:
        # A silent 1.0 understates annual yields by the sum of the crop
        # coefficients (~3-6x), e.g. when crop_tech_data_<code>.csv is absent.
        raise ValueError(
            f"annual_yield_from_crop_coef is on but crop_tech_data_{basin_code(context)}"
            f".csv has no crop_coef rows for {missing}"
        )
    return {c: float(s[c]) * calib.get(c, 1.0) for c in CROPS}


def _by_code(name: str, context: "Context | None") -> dict:
    """Setting ``name`` for this basin code: ``context.<name>`` if set (``{}`` turns
    it off), else config.yaml. The mapping is keyed by basin code."""
    value = getattr(context, name, None)
    if value is None:
        value = CONFIG.get(name)
    return (value or {}).get(basin_code(context)) or {}


def yield_calibration(context: "Context | None" = None) -> dict[str, float]:
    """Crop -> base-year multiplier on the irrigated and rainfed yield
    (``crop_yield_calibration``, config.yaml). Constant over time."""
    return {c: float(v) for c, v in _by_code("crop_yield_calibration", context).items()}


def read_crop_food_demand(context: "Context") -> pd.DataFrame:
    """Real, population-driven crop food-demand trajectory -- ported from
    NEST's ``indus_demands_new.csv`` (``sector=='crop'``), see
    ``pre_processing/build_crop_food_demand_IRB.py`` for the full
    provenance. AFG/IND/PAK basins only (no China -- matches the source
    data's real coverage), decadal years 2015-2060.

    Columns: crop, node (BCU_name), year, value (kt), unit.
    """
    return _filter_basins(_read_crop_csv("crop_food_demand", context), context)


#: Days per month (non-leap approximation -- matches the level of precision
#: already used elsewhere in this port, e.g. the R model's own day-count
#: conventions). Used to day-weight monthly MCM/day-style raw data into a
#: real annual total, rather than a naive sum-of-12-values.
DAYS_IN_MONTH = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}


def annualize_monthly(df: pd.DataFrame, group_cols: list[str], month_col: str = "time") -> pd.DataFrame:
    """Day-weight and sum a monthly ``value`` column (MCM/day-style) into a
    real annual total (MCM/year-style) per ``group_cols``.

    Both :func:`read_crop_irrigation_water` and the historical irrigation
    withdrawal data are monthly MCM/day rates -- this is shared rather than
    reimplemented per caller.
    """
    if df.empty:
        return df
    weighted = df.assign(_annual=df["value"] * df[month_col].map(DAYS_IN_MONTH))
    return weighted.groupby(group_cols, as_index=False)["_annual"].sum().rename(
        columns={"_annual": "value"}
    )


def floor_target(context: "Context | None" = None) -> dict:
    """Country -> {tec: MCM/yr} irrigation floor target for this basin code.

    ``irrigation_floor_target`` (context, else config.yaml) is either keyed by
    basin code (``{IRB: {PAKISTAN: {...}}, IRBP: {...}}``) or directly by country.
    """
    target = getattr(context, "irrigation_floor_target", None) or CONFIG.get("irrigation_floor_target")
    if not target:
        return {}
    code = basin_code(context)
    if code in target:
        return target[code] or {}
    if any(is_basin_code(k) for k in target):
        return {}  # keyed by code, but not this one: no scaling
    return target


def read_historical_irrigation_withdrawals(context: "Context") -> pd.DataFrame:
    """Historical sw/gw irrigation diversion activity, day-weighted to an
    annual total per (node, tec).

    Columns: node (BCU_name), tec (irrigation_sw_diversion /
    irrigation_gw_diversion), value (MCM/year).
    """
    df = _filter_basins(_read_crop_csv("historical_irrigation_withdrawals", context), context)
    df = annualize_monthly(df, ["node", "tec"])
    # Scale to observed country totals (irrigation_floor_target, config.yaml).
    # The factor comes from the full file, so it doesn't depend on which
    # basins this build includes.
    target = floor_target(context)
    if target and not df.empty:
        full = annualize_monthly(_read_crop_csv("historical_irrigation_withdrawals", context), ["node", "tec"])
        full = full.assign(country=full["node"].str.split("|").str[1])
        total = full.groupby(["country", "tec"])["value"].sum()
        country = df["node"].str.split("|").str[1]
        factor = [target.get(c, {}).get(t, total.get((c, t), 0)) / total[(c, t)] if total.get((c, t), 0) > 0
                  else 1.0 for c, t in zip(country, df["tec"])]
        df = df.assign(value=df["value"] * pd.Series(factor, index=df.index))
    return _split_canal_floor_by_province(df, context)


def _split_canal_floor_by_province(df: pd.DataFrame, context: "Context") -> pd.DataFrame:
    """Rescale the canal (sw) floor so that provinces get the published shares
    (``canal_floor_province_shares``, config.yaml).

    The total of the listed provinces is unchanged, and so is the split between
    the nodes of one province. Provinces not listed (GB, AJK) and other countries
    keep their values.
    """
    shares = _by_code("canal_floor_province_shares", context)
    if not shares or df.empty:
        return df
    split = _read_crop_csv("irrigation_sw_gw_split", context)
    prov = df["node"].map(split.set_index("BCU_name")["prov"])
    mask = (df["tec"] == "irrigation_sw_diversion") & prov.isin(list(shares))
    current = df[mask].groupby(prov[mask])["value"].sum()
    missing = [p for p in shares if not current.get(p, 0) > 0]
    if missing:
        raise ValueError(f"canal_floor_province_shares: no canal water in {missing}")
    norm = sum(shares.values())
    factor = {p: current.sum() * v / norm / current[p] for p, v in shares.items()}
    return df.assign(value=df["value"].where(~mask, df["value"] * prov.map(factor)))


def read_emission_factor(context: "Context") -> pd.DataFrame:
    """Real, basin-level fertilizer-emission factors per crop (Phase 4,
    ``pre_processing/build_fertilizer_weights_IRB.py``).

    Columns: node (BCU_name), crop, irrigation (irrigated/rainfed), value
    (kgCO2eq/ha), unit. Not every (basin, crop, irrigation) combination is
    present -- basins with no fertilizer data in any overlapping province
    (e.g. purely Afghan/Chinese basins) are absent, not zero-filled; see
    the build script's docstring.
    """
    return _filter_basins(_read_crop_csv("emission_factor", context), context)


def read_irr_tech_data(context: "Context | None" = None) -> pd.DataFrame:
    """Per-irrigation-method costs/efficiency/lifetime. Flat table (no node
    dimension -- applies to every basin alike). Columns: irr_tech, par,
    time, unit, value."""
    return _read_crop_csv("irr_tech_data", context)


def read_irrigation_demand_growth(context: "Context | None" = None) -> pd.DataFrame:
    """Dimensionless irrigation-demand growth index per (IRB country group,
    year), 1.0 at year 2015 -- see
    ``pre_processing/build_irrigation_demand_growth_IRB.py`` for how it's
    built (a GCAM-AgLU-style population/GDP index, reusing
    ``build_irrigation_demand_lgrip30.gcam_demand_index``). Not filtered by
    basin (there is no ``node`` column -- ``region`` is one of the 6 IRB
    country groups, see :func:`country_group_of`).

    Columns: region, year, demand_index.
    """
    return _read_crop_csv("irrigation_demand_growth", context)
