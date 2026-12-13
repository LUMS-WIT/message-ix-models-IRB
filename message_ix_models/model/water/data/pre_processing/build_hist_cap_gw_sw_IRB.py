"""Rebuild ``availability/historical_new_cap_gw_sw_km3_year_<code>.csv``.

Replaces the thesis port of ``groundwater_harmonize.R``, whose output (2026-03) had
three bugs (spec ``provincial_v1_1/data_plan/02_groundwater.md`` sec. 2):

(a) demands not divided by 1000 (MCM -> km3), so capacities were ~1000x too large;
(b) keys taken from the old demand headers (``14|PAK``), so no row ever matched a
    model node and the file was silently ignored;
(c) the gw fraction was a mean of cell ratios instead of a sum ratio.

Method (spec 02 sec. 4b). The file feeds the historical capacity of
``extract_groundwater`` / ``extract_surfacewater``, which serve only the municipal and
industrial path (irrigation has its own diversion technologies), so:

    hist_cap_gw(node) = muni_ind_withdrawal_2020(node) * gw_share(node)
    hist_cap_sw(node) = muni_ind_withdrawal_2020(node) * (1 - gw_share(node))

- muni_ind_withdrawal_2020 = urban_withdrawal2 + rural_withdrawal +
  manufacturing_withdrawal for 2020, read from ``demands/harmonized/<code>/`` (MCM/yr,
  / 1000 -> km3/yr), keyed by the csv headers (= BCU_name);
- gw_share = Wada et al. (2014) groundwater abstraction / PCR-GLOBWB total withdrawal
  (Dom + Ind + Irr), year 2010, as a **sum ratio** over each node polygon (cell values
  weighted by the share of the 30' cell inside the polygon). This is the spec's
  fallback; it is dominated by irrigation, so it is an approximation for the municipal
  share. By default one ratio per REGION is used (``--node-shares`` for per node), and
  ``REGION_SHARE`` (statistics) overrides it: PAKISTAN = 0.5.

Polygons: for IRB, ``network/raw/Indus_bcu.shp`` (column PID) through the verified
``_pid_crosswalk.CROSSWALK``; for any other code, ``--polygons`` with a ``BCU_name``
column (or ``node`` column + ``basins_by_region_simpl_<code>.csv`` BASIN -> BCU_name).

Run in the geospatial env::

    conda run -n irbp-geo python build_hist_cap_gw_sw_IRB.py --code IRB
"""

import argparse
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import xarray as xr
from shapely.geometry import box

HERE = Path(__file__).resolve()
PKG = HERE.parents[4]
WATER = PKG / "data" / "water"
WADA = Path(
    "C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/"
    "data_phase_1/Abdul Moiz's Data/Thesis Data/input/Wada_groundwater_abstraction"
)
EQ = "ESRI:54034"  # cylindrical equal area

#: Statistics override the Wada fallback (spec 02 sec. 4b: Pakistan municipal and
#: industrial supply is "about half" groundwater; Punjab cities ~0.9-1, Karachi
#: ~0.1-0.2). Wada's total-water ratio for Pakistan (~0.24) is irrigation-dominated.
REGION_SHARE = {"PAKISTAN": 0.5}


def polygons(code: str, path: str | None) -> gpd.GeoDataFrame:
    if code == "IRB" and path is None:
        import sys

        sys.path.insert(0, str(HERE.parent))
        from _pid_crosswalk import CROSSWALK

        g = gpd.read_file(WATER / "network" / "raw" / "Indus_bcu.shp").to_crs(4326)
        g["BCU_name"] = g["PID"].map(CROSSWALK)
        assert g["BCU_name"].notna().all(), g.loc[g["BCU_name"].isna(), "PID"]
    else:
        g = gpd.read_file(path).to_crs(4326)
        if "BCU_name" not in g.columns:
            keys = pd.read_csv(WATER / "delineation" / f"basins_by_region_simpl_{code}.csv")
            g["BCU_name"] = g["node"].map(dict(zip(keys["BASIN"], keys["BCU_name"])))
    g["geometry"] = g.make_valid()
    return g[["BCU_name", "geometry"]].dissolve("BCU_name").reset_index()


def annual_2010(file: str, var: str, bounds) -> xr.DataArray:
    ds = xr.open_dataset(WADA / file, decode_times=False)
    da = ds[var].isel(time=slice(-12, None)).sum("time")  # 612 months = 1960-2010
    x0, y0, x1, y1 = bounds
    return da.sel(latitude=slice(y1 + 1, y0 - 1), longitude=slice(x0 - 1, x1 + 1)).load()


def node_sums(g: gpd.GeoDataFrame, grids: dict) -> pd.DataFrame:
    ref = next(iter(grids.values()))
    lats, lons = ref["latitude"].values, ref["longitude"].values
    cells = []
    for i, la in enumerate(lats):
        for j, lo in enumerate(lons):
            cells.append((i, j, box(lo - 0.25, la - 0.25, lo + 0.25, la + 0.25)))
    cg = gpd.GeoDataFrame(
        {"i": [c[0] for c in cells], "j": [c[1] for c in cells]},
        geometry=[c[2] for c in cells],
        crs=4326,
    )
    cg["cell_area"] = cg.to_crs(EQ).area
    ov = gpd.overlay(cg, g, how="intersection")
    ov["w"] = ov.to_crs(EQ).area / ov["cell_area"]
    for name, da in grids.items():
        v = np.nan_to_num(da.values)
        ov[name] = v[ov["i"], ov["j"]] * ov["w"]
    return ov.groupby("BCU_name")[list(grids)].sum()


def muni_ind_2020(code: str) -> pd.Series:
    d = WATER / "demands" / "harmonized" / code
    total = None
    for stem in ("urban_withdrawal2", "rural_withdrawal", "manufacturing_withdrawal"):
        df = pd.read_csv(d / f"ssp2_regional_{stem}_baseline.csv", index_col=0)
        s = df.loc[2020] if 2020 in df.index else df.interpolate().loc[2020]
        total = s if total is None else total.add(s, fill_value=0)
    return total / 1000.0  # MCM/yr -> km3/yr


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--code", default="IRB")
    ap.add_argument("--polygons", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument(
        "--node-shares", action="store_true",
        help="use the node-level Wada sum ratio instead of the region ratio",
    )
    a = ap.parse_args()

    keys = pd.read_csv(WATER / "delineation" / f"basins_by_region_simpl_{a.code}.csv")
    g = polygons(a.code, a.polygons)
    b = g.total_bounds
    grids = {
        "gwab": annual_2010("waterdemand_30min_groundwaterabstraction_million_m3_month.nc", "gwab", b),
        "dom": annual_2010("pcrglobwb_WFDEI_historical_PDomWW_monthly_1960_2010.nc4", "PDomWW", b),
        "ind": annual_2010("pcrglobwb_WFDEI_historical_PIndWW_monthly_1960_2010.nc4", "PIndWW", b),
        "irr": annual_2010("pcrglobwb_WFDEI_historical_PIrrWW_monthly_1960_2010.nc4", "PIrrWW", b),
    }
    s = node_sums(g, grids)
    s["ww"] = s[["dom", "ind", "irr"]].sum(axis=1)
    s["gw_share"] = (s["gwab"] / s["ww"].where(s["ww"] > 0)).clip(0, 1)
    # nodes without withdrawal in the grids: region mean share
    reg = keys.set_index("BCU_name")["REGION"]
    s = s.reindex(keys["BCU_name"])
    s["REGION"] = reg
    tot = s.groupby("REGION")[["gwab", "ww"]].transform("sum")
    s["gw_share_region"] = (tot["gwab"] / tot["ww"]).clip(0, 1).fillna(0.5)
    s["gw_share"] = s["gw_share"].fillna(s["gw_share_region"])
    if not a.node_shares:
        # Default: one share per REGION. The IRB demand columns are spatially
        # scrambled (spec 05, B-D1), so a node-level share would be spurious.
        s["gw_share"] = s["gw_share_region"]
    for region, share in REGION_SHARE.items():
        s.loc[s["REGION"] == region, "gw_share"] = share

    dem = muni_ind_2020(a.code).reindex(keys["BCU_name"])
    missing = dem[dem.isna()].index.tolist()
    if missing:
        print(f"WARNING: no 2020 municipal/industrial demand for {missing}; set to 0")
    dem = dem.fillna(0.0)

    out = pd.DataFrame(
        {
            "BCU_name": keys["BCU_name"].values,
            "hist_cap_gw_km3_year": (dem * s["gw_share"]).values,
            "hist_cap_sw_km3_year": (dem * (1 - s["gw_share"])).values,
        }
    )
    path = Path(a.out) if a.out else (
        WATER / "availability" / f"historical_new_cap_gw_sw_km3_year_{a.code}.csv"
    )
    out.to_csv(path, index=False)
    qa = s[["REGION", "gwab", "ww", "gw_share_region", "gw_share"]].assign(muni_ind_2020_km3=dem)
    print(qa.round(3).to_string())
    print(out.round(4).to_string(index=False))
    print("totals km3/yr:", out[["hist_cap_gw_km3_year", "hist_cap_sw_km3_year"]].sum().round(3).to_dict())
    print("PAKISTAN:", out[out.BCU_name.str.endswith("PAKISTAN")][["hist_cap_gw_km3_year", "hist_cap_sw_km3_year"]].sum().round(3).to_dict())
    print("wrote", path)


if __name__ == "__main__":
    main()
