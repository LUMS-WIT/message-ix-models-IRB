"""Rebuild ``availability/gw_energy_intensity_depth_IRB.csv`` (24 IRB nodes).

The 2026-03 file (thesis port of ``groundwater_harmonize.R``) took ``np.nanmean`` over
a ``rasterio.mask`` output whose cells outside the polygon were 0, not NaN, so the
depths were ~3x too shallow; its rows were keyed by old shapefile ids (``UNK_n``) and
used by position. This script applies the IRBP method (``build_groundwater_IRBP.
fan_depth``: coverage-weighted mean of the Fan et al. 2013 equilibrium water-table
depth per polygon, exactextract) to the 24 IRB polygons (``network/raw/Indus_bcu.shp``
through the verified ``_pid_crosswalk.CROSSWALK``), Fan only (no observed-depth
overrides, as in the original IRB file). Output rows follow
``basins_by_region_simpl_IRB.csv`` and carry a ``BCU_name`` column, so the reader
(``water_supply._align_to_nodes``) joins on it.

    conda run -n irbp-geo python build_gw_depth_IRB.py
"""

import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from _pid_crosswalk import CROSSWALK  # noqa: E402
from build_groundwater_IRBP import AVAIL, WATER, fan_depth  # noqa: E402


def main():
    k = pd.read_csv(WATER / "delineation" / "basins_by_region_simpl_IRB.csv")
    g = gpd.read_file(WATER / "network" / "raw" / "Indus_bcu.shp").to_crs(4326)
    g["node"] = g["PID"].map(CROSSWALK)
    assert g["node"].notna().all()
    g["geometry"] = g.make_valid()
    g = g[["node", "geometry"]].dissolve("node").reset_index()
    fan = fan_depth(g).reindex(k["BCU_name"])
    assert fan["fan_mean"].notna().all(), fan[fan["fan_mean"].isna()]

    old = pd.read_csv(AVAIL / "gw_energy_intensity_depth_IRB.csv")
    pts = g.set_index("node").to_crs("ESRI:54034").representative_point().to_crs(4326)
    depth = fan["fan_mean"].values
    out = pd.DataFrame({
        "ID": k["BCU_name"].values, "PID": k["BCU_name"].values,
        "OUTX": pts.reindex(k["BCU_name"]).x.values, "OUTY": pts.reindex(k["BCU_name"]).y.values,
        "DOWN": "", "REGION": k["REGION"].str.lower().values, "BCU_key": k["BCU_name"].values,
        "table_depth_m": depth,
        "GW_per_MCM_per_day": 0.85 * 9.81 / 86400 * depth,
        "GW_per_km3_per_year": 0.85 * 9.81 / 86400 * depth * 1000 / 365,
        "BCU_name": k["BCU_name"].values,
    })
    cmp = pd.DataFrame({"BCU_name": k["BCU_name"], "old_positional_m": old["table_depth_m"].values,
                        "new_m": depth, "cells": fan["fan_count"].values})
    print(cmp.round(2).to_string(index=False))
    print("mean old/new:", round(old["table_depth_m"].mean(), 2), round(depth.mean(), 2))
    out.to_csv(AVAIL / "gw_energy_intensity_depth_IRB.csv", index=False)
    print("wrote", AVAIL / "gw_energy_intensity_depth_IRB.csv")


if __name__ == "__main__":
    main()
