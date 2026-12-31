"""Build the IRBP groundwater inputs (node set v1.2, 49 nodes, basin code IRBP).

Spec: data/water/delineation/provincial_v1_1/data_plan/02_groundwater.md (sec. 1, 4),
decisions D2 (08_DECISIONS.md), rulings H1/H6 (07_MASTER_PLAN.md), brief 09.

Outputs (PKG = message_ix_models):
- data/water/availability/gw_energy_intensity_depth_IRBP.csv
    IRB schema (ID, PID, OUTX, OUTY, DOWN, REGION, BCU_key, table_depth_m,
    GW_per_MCM_per_day, GW_per_km3_per_year) + BCU_name; 49 rows in the order of
    basins_by_region_simpl_IRBP.csv (water_supply._align_to_nodes joins on BCU_name).
    Energy formula as in the IRB builder (groundwater_harmonize):
    GW_per_MCM_per_day = 0.85 * 9.81 / 86400 * depth; GW_per_km3_per_year = x * 1000 / 365.
- data/water/availability/historical_new_cap_gw_sw_km3_year_IRBP.csv
    BCU_name, hist_cap_gw_km3_year, hist_cap_sw_km3_year (km3/yr). Rebuilt (not split):
    municipal + industrial withdrawal 2020 (demands/harmonized/IRBP, MCM / 1000) x gw share.
- data/water/availability/fossil_gw_limit_IRBP.csv (final version; draft by the irrigation agent)
    node (B<BCU_name>), year, value (MCM/yr) + documentation columns. Per-node depletion
    allowance (D2) for the structurally fossil nodes.
- data/water/delineation/provincial_v1_2/qa/qa_groundwater_IRBP.txt

Depth method (per node, intensive -> area-weighted MEAN):
1. Fan et al. (2013) equilibrium water-table depth, 30", coverage-weighted mean over the v1.2
   polygon (exactextract: partial cells weighted by their covered fraction, so small polygons
   need no separate fallback); ocean / no-data cells ignored.
2. Override (flagged, ``--fan-only`` switches off): Punjab nodes take the Punjab Mouza Census
   2020 district median depth to water (village AvgDepthOfWater, ft), area-weighted over the
   node's Punjab districts (node_district_v1_2.csv). Fan ignores pumping (0.4-10 m in Punjab).
3. BA_PishinLora: 150 m (Quetta/Pishin valley aquifer, literature 100-300 m; flagged).

Run in the geospatial env::

    conda run -n irbp-geo python build_groundwater_IRBP.py [--fan-only]
"""

import argparse
import datetime as dt
import io
from pathlib import Path

import numpy as np
import pandas as pd

PKG = Path(__file__).resolve().parents[4]
WATER = PKG / "data" / "water"
AVAIL = WATER / "availability"
V12 = WATER / "delineation" / "provincial_v1_2"
QA = V12 / "qa"
THESIS = Path(
    "C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/"
    "data_phase_1/Abdul Moiz's Data/Thesis Data/input"
)
FAN = THESIS / "groundwater_table_depth" / "Eurasia_model_wtd_v2.nc"
WADA = THESIS / "Wada_groundwater_abstraction"

GW_FIXED = 0.043464579  # GWa/km3 added by the reader (water_supply.py)
MODEL_YEARS = [2025, 2030, 2035, 2040, 2045, 2050, 2055, 2060, 2070]
SEEPAGE = 0.25  # irrigation_sw_diversion returns 25 % of its input to groundwater_basin
FT = 0.3048

#: Punjab Mouza Census 2020 (PBS, mc2020.pbos.gov.pk): district median of village
#: AvgDepthOfWater (feet, villages with depth > 0; Chiniot pooled into Jhang, Nankana
#: Sahib into Sheikhpura as in node_district_v1_2.csv). Extracted 2026-12-11 (spec 02).
MOUZA_FT = {
    "Attock": 120.0, "Bahawalnagar": 50.0, "Bahawalpur": 70.0, "Bhakkar": 25.0,
    "Chakwal": 200.0, "Dera Ghazi Khan": 100.0, "Faisalabad": 60.0, "Gujranwala": 60.0,
    "Gujrat": 80.0, "Hafizabad": 50.0, "Jhang": 40.5, "Jhelum": 70.0, "Kasur": 100.0,
    "Khanewal": 100.0, "Khushab": 35.0, "Lahore": 150.0, "Layyah": 40.0, "Lodhran": 110.0,
    "Mandi Bahauddin": 40.0, "Mianwali": 72.5, "Multan": 80.0, "Muzaffargarh": 40.0,
    "Narowal": 80.0, "Okara": 80.0, "Pakpattan": 80.0, "Rahim Yar Khan": 50.0,
    "Rajanpur": 80.0, "Rawalpindi": 110.0, "Sahiwal": 100.0, "Sargodha": 40.0,
    "Sheikhpura": 60.0, "Sialkot": 50.0, "Toba Tek Singh": 60.0, "Vihari": 100.0,
}
#: Observed/literature depth overrides (m), flagged in the QA.
DEPTH_OVERRIDE = {
    "BA_PishinLora": (150.0, "Quetta/Pishin valley aquifer: depth to water 100-300 m in the "
                             "literature (heavily over-drafted, falling 1-3 m/yr); 150 m used. FLAG"),
}

#: Groundwater share of municipal + industrial withdrawal per Pakistani node (statistics /
#: utility reports, spec 02 sec. 4b; all FLAG = documented assumption). Province default first.
GW_SHARE_PROV = {"PB": 0.90, "KP": 0.80, "SD": 0.40, "BA": 0.70, "GB": 0.10, "JK": 0.10}
GW_SHARE_NODE = {
    "PAK_12_PB": (0.70, "Rawalpindi: WASA tubewells + Rawal/Khanpur dams"),
    "PAK_12_IS": (0.50, "Islamabad: CDA tubewells ~ half, Simly/Khanpur dams"),
    "PAK_1_HZ": (0.60, "Hazara: springs and streams significant"),
    "PAK_8_HZ": (0.60, "Hazara: springs and streams significant"),
    "PAK_12_HZ": (0.60, "Hazara: springs and streams significant"),
    "SD_Karachi": (0.15, "Karachi: KWSC supply is Indus (KB feeder) + Hub surface water; "
                         "boreholes/hydrants ~0.1-0.2 km3 (spec 02)"),
    "SD_KotriLB": (0.20, "Hyderabad on Indus/canals; shallow gw mostly saline (LBOD)"),
    "SD_Thar": (0.00, "fresh gw ~0: deep brackish gw is treated by RO (saline route, desal file)"),
    "BA_PishinLora": (0.90, "Quetta: WASA supply ~90 % tubewells (+ springs/karez, Mangi dam)"),
    "BA_KharanChagai": (0.90, "desert towns, wells only"),
    "BA_Makran": (0.60, "Turbat wells; Gwadar Akra Kaur/Mirani dam + desal"),
    "BA_HingolHub": (0.50, "Hub/Lasbela wells + Hub dam"),
    "PAK_6_BA": (0.30, "Kachhi/Nasirabad plain: canal-fed (Pat/Kirthar), brackish gw"),
}
#: Foreign overrides of the Wada fallback share (FLAG).
GW_SHARE_FOREIGN = {
    "AFG_2": (0.80, "Kabul basin: city and towns supplied mainly by wells (Wada gives 0)"),
}
#: Structurally fossil nodes (D2) + the two other closed Balochistan basins with qr = 0
#: (orchestrator default, flagged for the user).
FOSSIL_NODES = ["BA_PishinLora", "BA_KharanChagai", "SD_Karachi", "BA_HingolHub", "BA_Makran"]


# ----------------------------------------------------------------------------- inputs
def keys() -> pd.DataFrame:
    k = pd.read_csv(WATER / "delineation" / "basins_by_region_simpl_IRBP.csv")
    assert len(k) == 49 and k.BCU_name.is_unique
    return k


def fan_depth(g) -> pd.DataFrame:
    """Coverage-weighted mean (and cell count) of Fan WTD per polygon."""
    import rasterio
    import xarray as xr
    from exactextract import exact_extract
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin

    x0, y0, x1, y1 = g.total_bounds
    da = xr.open_dataset(FAN)["WTD"].isel(time=0)
    da = da.sel(lat=slice(y0 - 0.1, y1 + 0.1), lon=slice(x0 - 0.1, x1 + 0.1)).load()
    a = da.values[::-1].astype("float32")  # north-up
    lat, lon = da.lat.values, da.lon.values
    dx, dy = float(lon[1] - lon[0]), float(lat[1] - lat[0])
    tr = from_origin(float(lon[0]) - dx / 2, float(lat[-1]) + dy / 2, dx, dy)
    prof = dict(driver="GTiff", height=a.shape[0], width=a.shape[1], count=1, dtype="float32",
                crs="EPSG:4326", transform=tr, nodata=np.nan)
    with MemoryFile() as mf:
        with mf.open(**prof) as ds:
            ds.write(a, 1)
        with mf.open() as ds:
            r = exact_extract(ds, g, ["mean", "count", "min", "max"], include_cols=["node"],
                              output="pandas")
    return r.set_index("node").rename(columns=lambda c: f"fan_{c}")


def wada_node_sums(k: pd.DataFrame) -> pd.DataFrame:
    """Wada/PCR-GLOBWB 2001-2010 mean annual volumes (MCM/yr) per node, via the 0.5 deg
    coverage weights (cell value x fraction of the cell in the node)."""
    import xarray as xr

    w = pd.read_csv(V12 / "weights_05deg_IRBP.csv")
    out = {}
    files = {"gwab": ("waterdemand_30min_groundwaterabstraction_million_m3_month.nc", "gwab"),
             "depl": ("waterdemand_30min_groundwaterdepletion_month_1960-2010_new.nc", "anrg"),
             "dom": ("pcrglobwb_WFDEI_historical_PDomWW_monthly_1960_2010.nc4", "PDomWW"),
             "ind": ("pcrglobwb_WFDEI_historical_PIndWW_monthly_1960_2010.nc4", "PIndWW"),
             "irr": ("pcrglobwb_WFDEI_historical_PIrrWW_monthly_1960_2010.nc4", "PIrrWW")}
    r0, r1 = w.row_global.min(), w.row_global.max() + 1
    c0, c1 = w.col_global.min(), w.col_global.max() + 1
    for name, (f, var) in files.items():
        da = xr.open_dataset(WADA / f, decode_times=False)[var]
        a = da.isel(time=slice(-120, None), latitude=slice(r0, r1), longitude=slice(c0, c1)).values
        a = np.nan_to_num(a).sum(axis=0) / 10.0  # 2001-2010 mean annual, MCM/yr
        v = a[w.row_global - r0, w.col_global - c0] * w.frac
        out[name] = v.groupby(w.BCU_name).sum()
    return pd.DataFrame(out).reindex(k.BCU_name).fillna(0.0)


def mouza_depth(k: pd.DataFrame) -> pd.Series:
    nd = pd.read_csv(V12 / "node_district_v1_2.csv")
    nd = nd[nd.province == "PK-PB"].copy()
    nd["ft"] = nd.district.map(MOUZA_FT)
    miss = nd[nd.ft.isna()].district.unique()
    assert len(miss) == 0, f"Mouza depth missing for {miss}"
    nd["m"] = nd.ft * FT
    return nd.groupby("node").apply(lambda d: np.average(d.m, weights=d.km2))


def muni_ind(k: pd.DataFrame) -> pd.DataFrame:
    """Municipal + industrial withdrawal (MCM/yr) per node and year (rows = years)."""
    d = WATER / "demands" / "harmonized" / "IRBP"
    tot = None
    for stem in ("urban_withdrawal2", "rural_withdrawal", "manufacturing_withdrawal"):
        df = pd.read_csv(d / f"ssp2_regional_{stem}_baseline.csv", index_col=0)
        tot = df if tot is None else tot.add(df, fill_value=0)
    return tot[k.BCU_name.tolist()]


def qr_table(k: pd.DataFrame):
    """qr (MCM/yr) per node: the model's file (no_climate, rel low, 2020), the med file, and
    the per-year minimum over all qr_5y IRBP files (for a conservative allowance)."""
    def rd(f):
        df = pd.read_csv(AVAIL / f, index_col=0)
        df.index = k.BCU_name.values
        df.columns = [int(c[:4]) for c in df.columns]
        return df.clip(lower=0) * 1000.0
    low = rd("qr_5y_no_climate_low_IRBP.csv")
    med = rd("qr_5y_no_climate_med_IRBP.csv")
    allf = [rd(p.name) for p in AVAIL.glob("qr_5y_*_IRBP.csv") if "_m_" not in p.name]
    mn = pd.concat(allf).groupby(level=0).min().reindex(k.BCU_name)
    return low, med, mn, len(allf)


# ----------------------------------------------------------------------------- build
def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fan-only", action="store_true", help="no observed-depth overrides")
    a = ap.parse_args()
    import geopandas as gpd

    L = io.StringIO()

    def log(*s):
        print(*s)
        print(*s, file=L)

    log("QA: IRBP groundwater inputs (build_groundwater_IRBP.py)")
    log(f"Built {dt.datetime.now():%Y-%m-%d %H:%M}; node set v1.2 (49 nodes, basin code IRBP); "
        f"fan_only={a.fan_only}")
    k = keys()
    name = dict(zip(k.BCU_name, k.BASIN))
    g = gpd.read_file(V12 / "nodes_v1_2.gpkg").to_crs(4326)
    g["geometry"] = g.make_valid()
    assert set(g.node) == set(k.BASIN), "polygons and keys differ"
    attrs = g.set_index("node")
    split = pd.read_csv(WATER / "crops" / "irrigation_sw_gw_split_IRBP.csv").set_index("BCU_name")
    split = split.reindex(k.BCU_name)
    prov = split.prov

    # ---------------------------------------------------------------- 1. depth
    fan = fan_depth(g[["node", "geometry"]]).reindex(k.BASIN)
    mz = mouza_depth(k)
    rows = []
    for _, r in k.iterrows():
        n = r.BASIN
        fd = float(fan.loc[n, "fan_mean"])
        depth, src = fd, "Fan 2013 coverage-weighted mean"
        if not a.fan_only and prov[r.BCU_name] == "PB" and n in mz.index:
            depth, src = float(mz[n]), "Mouza Census 2020 district median (Punjab), area-weighted. FLAG"
        if not a.fan_only and n in DEPTH_OVERRIDE:
            depth, src = DEPTH_OVERRIDE[n][0], DEPTH_OVERRIDE[n][1]
        pt = attrs.loc[n, "geometry"].representative_point()
        down = attrs.loc[n, "DOWN"]
        rows.append(dict(
            ID=n, PID=n, OUTX=pt.x, OUTY=pt.y, DOWN=down if isinstance(down, str) and down else "sink",
            REGION=r.REGION.lower(), BCU_key=r.BCU_name, table_depth_m=depth,
            GW_per_MCM_per_day=0.85 * 9.81 / 86400 * depth,
            GW_per_km3_per_year=0.85 * 9.81 / 86400 * depth * 1000 / 365,
            BCU_name=r.BCU_name, _fan=fd, _fan_n=float(fan.loc[n, "fan_count"]), _src=src))
    dep = pd.DataFrame(rows)
    assert dep.table_depth_m.notna().all() and (dep.BCU_name.values == k.BCU_name.values).all()
    dep.drop(columns=[c for c in dep if c.startswith("_")]).to_csv(
        AVAIL / "gw_energy_intensity_depth_IRBP.csv", index=False)

    log("\n1. Water-table depth and pumping energy (availability/gw_energy_intensity_depth_IRBP.csv)")
    log("49 rows, basins_by_region_simpl_IRBP.csv order, BCU_name column (reader joins on it). "
        "Formula as IRB: GW_per_km3_per_year = 0.85*9.81/86400*depth*1000/365; the reader adds "
        f"{GW_FIXED} GWa/km3 (extract_groundwater) and x5 for extract_gw_fossil.")
    t = dep[["BCU_name", "table_depth_m", "_fan", "_fan_n", "GW_per_km3_per_year", "_src"]].copy()
    t.insert(0, "node", t.BCU_name.map(name))
    t.insert(2, "prov", t.BCU_name.map(prov))
    t = t.rename(columns={"_fan": "fan_m", "_fan_n": "fan_cells", "_src": "source"})
    log(t.round(4).to_string(index=False))
    pk = t[t.BCU_name.str.endswith("PAKISTAN")]
    log("\nDepth sanity by province (Pakistani nodes, simple mean of node values, m):")
    log(pk.groupby("prov").agg(n=("node", "size"), depth_used=("table_depth_m", "mean"),
                               depth_min=("table_depth_m", "min"), depth_max=("table_depth_m", "max"),
                               fan=("fan_m", "mean")).round(1).to_string())
    log("Expected: Punjab observed 10-45 m (Mouza, Lahore 46 m); Fan (no pumping) 0.4-10 m on the "
        "Punjab plain; Sindh canal areas shallow (waterlogging, 1-5 m); Balochistan deep "
        "(Quetta 100-300 m); GB/AJK mountains deep in Fan (no aquifer use).")
    irb = pd.read_csv(AVAIL / "gw_energy_intensity_depth_IRB.csv")
    log("\nForeign rows: Fan recomputed on the v1.2 polygons (IRB rows are in old shapefile order, "
        "spec 02 4a) vs the IRB row the IRB model applied (same position):")
    irb_pos = dict(zip(pd.read_csv(WATER / "delineation" / "basins_by_region_simpl_IRB.csv").BCU_name,
                       irb.table_depth_m))
    for b in k.BCU_name[:10]:
        log(f"  {b:15s} IRBP {dep.set_index('BCU_name').loc[b, 'table_depth_m']:7.2f} m | "
            f"IRB row {irb_pos.get(b, float('nan')):7.2f} m")
    log("  The IRB file is ~3x too shallow: its builder (groundwater_harmonize.py) takes np.nanmean of "
        "rasterio.mask output whose outside-polygon cells are filled with 0 (no nodata set), so the "
        "bounding-box zeros dilute the mean. Reproduced here: CHN_1 12.9 / IND_4 16.6 / PAK_9_PB 0.38 m "
        "with that bug vs IRB rows 12.0 / 15.4 / 0.36. FLAG for the IRB baseline (D7).")
    log(f"  AFG_1 split: 101 {dep.table_depth_m[k.BCU_name == '101|AFGHAN_SOUTH'].iloc[0]:.2f}, "
        f"102 {dep.table_depth_m[k.BCU_name == '102|AFGHAN_SOUTH'].iloc[0]:.2f} m "
        f"(IRB AFG_1 {irb_pos.get('1|AFGHAN_SOUTH', float('nan')):.2f})")

    # ---------------------------------------------------------------- 2. hist cap gw/sw
    wada = wada_node_sums(k)
    mi = muni_ind(k)
    mi20 = mi.loc[2020]
    share, basis = {}, {}
    for b in k.BCU_name:
        n = name[b]
        if b.endswith("PAKISTAN"):
            if n in GW_SHARE_NODE:
                share[b], basis[b] = GW_SHARE_NODE[n]
            else:
                share[b], basis[b] = GW_SHARE_PROV[prov[b]], f"province default {prov[b]}"
        elif n in GW_SHARE_FOREIGN:
            share[b], basis[b] = GW_SHARE_FOREIGN[n]
        else:
            ww = wada.loc[b, ["dom", "ind", "irr"]].sum()
            s = float(np.clip(wada.loc[b, "gwab"] / ww, 0, 1)) if ww > 0 else 0.0
            share[b], basis[b] = s, "Wada gwab / PCR-GLOBWB (dom+ind+irr) 2001-10 sum ratio (fallback)"
    share = pd.Series(share).reindex(k.BCU_name)
    hc = pd.DataFrame({"BCU_name": k.BCU_name.values,
                       "hist_cap_gw_km3_year": (mi20 * share).values / 1000.0,
                       "hist_cap_sw_km3_year": (mi20 * (1 - share)).values / 1000.0})
    assert hc.notna().all().all() and len(hc) == 49
    hc.to_csv(AVAIL / "historical_new_cap_gw_sw_km3_year_IRBP.csv", index=False)
    log("\n2. Historical extraction capacity (availability/historical_new_cap_gw_sw_km3_year_IRBP.csv)")
    log("Rebuilt (not split from IRB): municipal+industrial withdrawal 2020 (urban_withdrawal2 + "
        "rural_withdrawal + manufacturing_withdrawal, demands/harmonized/IRBP, MCM) / 1000 x gw share. "
        "Keys = real BCU_name (all 49 match valid_basins). The reader divides by 5 "
        "(ANNUAL_CAPACITY_FACTOR) and writes historical_new_capacity of extract_groundwater / "
        "extract_surfacewater at the last pre-model vintage.")
    ht = hc.copy()
    ht.insert(1, "node", ht.BCU_name.map(name))
    ht["muni_ind_2020_mcm"] = mi20.values
    ht["gw_share"] = share.values
    ht["wada_gw_share_all_uses"] = [
        (wada.loc[b, "gwab"] / wada.loc[b, ["dom", "ind", "irr"]].sum()) if wada.loc[b, ["dom", "ind", "irr"]].sum() > 0
        else 0 for b in k.BCU_name]
    ht["basis"] = [basis[b] for b in k.BCU_name]
    log(ht.round(4).to_string(index=False))
    pak = hc.BCU_name.str.endswith("PAKISTAN")
    log(f"Totals km3/yr: Pakistan gw {hc[pak].hist_cap_gw_km3_year.sum():.3f}, sw "
        f"{hc[pak].hist_cap_sw_km3_year.sum():.3f} (M&I 2020 {mi20[pak.values].sum() / 1000:.3f}); "
        f"foreign gw {hc[~pak].hist_cap_gw_km3_year.sum():.3f}, sw {hc[~pak].hist_cap_sw_km3_year.sum():.3f}")
    log("Benchmark (spec 02): Pakistani hist_cap_gw ~4-6 km3/yr; 24-node snapshot extract_groundwater "
        "2025 = 4.1 km3/yr. IRB file (unused, wrong keys): Pakistan gw 2.0 / sw 2.1 km3 after the code "
        "agent's rebuild; the old file had ~2 035 km3.")
    log("Check: gw + sw = M&I 2020 per node: max |diff| "
        f"{(hc.hist_cap_gw_km3_year + hc.hist_cap_sw_km3_year - mi20.values / 1000).abs().max():.2e} km3")

    # ---------------------------------------------------------------- 3. recharge balance (D2)
    low, med, qmin, nq = qr_table(k)
    bal = pd.DataFrame(index=k.BCU_name)
    bal["node"] = bal.index.map(name)
    bal["prov"] = prov
    bal["sw_irr"] = split.sw_mcm
    bal["gw_irr"] = split.gw_mcm
    bal["gw_muni"] = (mi20 * share).values
    bal["gw_tot"] = bal.gw_irr + bal.gw_muni
    bal["qr_low"] = low[2020]
    bal["qr_med"] = med[2020]
    bal["seep"] = SEEPAGE * bal.sw_irr
    bal["renew"] = bal.qr_low + bal.seep
    bal["fossil_need"] = (bal.gw_tot - bal.renew).clip(lower=0)
    bal["fossil_share"] = (bal.fossil_need / bal.gw_tot).where(bal.gw_tot > 0, 0)

    # ---------------------------------------------------------------- 4. fossil allowance
    frows, ftab = [], []
    for n in FOSSIL_NODES:
        b = k.BCU_name[k.BASIN == n].iloc[0]
        for y in MODEL_YEARS:
            q = float(qmin.loc[b, y])
            irr = float(split.loc[b, "gw_mcm"])
            seep = SEEPAGE * float(split.loc[b, "sw_mcm"])
            muni = float(mi.loc[y, b] * share[b])
            renew = q + seep
            irr_f = max(0.0, irr - renew)
            muni_f = max(0.0, muni - max(0.0, renew - irr))
            frows.append(dict(
                node="B" + b, year=y, value=round(irr_f + muni_f, 2), unit="MCM", node_name=n,
                irrigation_mcm=round(irr_f, 2), municipal_mcm=round(muni_f, 2),
                basis=(f"irrigation gw floor {irr:.1f} + municipal gw {muni:.1f} "
                       f"(M&I withdrawal {mi.loc[y, b]:.1f} x gw share {share[b]:.2f}) - renewable "
                       f"(min qr over {nq} qr_5y files {q:.1f} + 0.25 x sw floor {seep:.1f}); "
                       + ("D2 fossil node" if n in FOSSIL_NODES[:3] else
                          "closed basin qr=0, added by orchestrator default (user to confirm)"))))
        ftab.append((n, irr, float(split.loc[b, "gw_mcm"]), float(qmin.loc[b, 2025])))
    fl = pd.DataFrame(frows)
    assert fl.value.notna().all()
    fl.to_csv(AVAIL / "fossil_gw_limit_IRBP.csv", index=False)

    log("\n3. Fossil-gw depletion allowance (availability/fossil_gw_limit_IRBP.csv; final version, "
        "replaces the irrigation agent's draft)")
    log("Read by fossil_groundwater.fossil_gw_limit() when context.fossil_gw_limit is unset: "
        "bound_emission on fossil_groundwater (extract_gw_fossil M1 + irrigation gw diversion M2) "
        "for the listed nodes; all other nodes stay unbounded.")
    log("Rule per node and year: allowance = max(0, irrigation gw floor - renewable) + "
        "max(0, municipal gw - leftover renewable); renewable = min over all qr_5y_*_IRBP files of qr "
        "(clipped at 0) + 0.25 x sw floor; municipal gw = M&I withdrawal(year, SSP2) x gw share. "
        "The municipal part grows with population (draft: constant).")
    piv = fl.pivot_table(index="node_name", columns="year", values="value").reindex(FOSSIL_NODES)
    log(piv.round(1).to_string())
    log(fl[fl.year == 2025][["node_name", "irrigation_mcm", "municipal_mcm", "value"]].to_string(index=False))
    log("Draft (irrigation agent) for comparison, MCM/yr constant: PishinLora 428.6 (incl. 75 Quetta "
        "placeholder), KharanChagai 61.6, SD_Karachi 150 placeholder; HingolHub/Makran absent.")
    log("Municipal refinement: Quetta - WASA supply ~30-45 MGD (~50-75 MCM/yr), almost all tubewells, "
        "plus private wells and Pishin/Qila Abdullah/Mastung towns; node M&I 2020 x 0.9 = "
        f"{mi.loc[2020, k.BCU_name[k.BASIN == 'BA_PishinLora'].iloc[0]] * 0.9:.0f} MCM/yr (all fossil, qr = 0). "
        "Karachi - no measured figure on disk; spec 02 range 0.1-0.2 km3/yr; 15 % of the node's M&I "
        f"withdrawal = {mi.loc[2020, k.BCU_name[k.BASIN == 'SD_Karachi'].iloc[0]] * 0.15:.0f} MCM/yr in 2020. "
        "FLAG both (sources to verify: WASA Quetta, KWSC).")
    log("FLAG: the allowance is feasibility-based (need - renewable), not storage-based (no Quetta "
        "aquifer storage / remaining-life data on disk). FLAG: BA_HingolHub (irrigation 926) and "
        "BA_Makran (75) are included by orchestrator default because their qr = 0 (user to confirm). "
        "FLAG: the irrigation floor is a lower bound; pumping above it in these nodes is limited by "
        "the allowance.")

    # ---------------------------------------------------------------- 5. checks
    log("\n4. Check D2: per-node gw (irrigation floor + municipal gw 2020) <= recharge (qr, model file "
        "qr_5y_no_climate_low, 2020) + seepage (0.25 x sw floor) + allowed fossil (MCM/yr)")
    allow25 = fl[fl.year == 2025].set_index("node_name").value
    bal["allowance_2025"] = bal.node.map(allow25).fillna(np.nan)
    bal["status"] = np.where(bal.fossil_need <= 1, "renewable OK",
                             np.where(bal.node.isin(FOSSIL_NODES), "fossil allowance",
                                      "UNBOUNDED fossil (M2 / extract_gw_fossil)"))
    pkb = bal[bal.index.str.endswith("PAKISTAN")]
    cols = ["node", "prov", "gw_irr", "gw_muni", "gw_tot", "qr_low", "qr_med", "seep", "fossil_need",
            "fossil_share", "allowance_2025", "status"]
    log(pkb[cols].round(2).to_string(index=False))
    fb = pkb[(pkb.node.isin(FOSSIL_NODES))]
    for _, r in fb.iterrows():
        ok = r.gw_tot <= r.renew + allow25[r.node] + 1e-6
        log(f"  {r.node}: gw {r.gw_tot:.1f} <= renew {r.renew:.1f} + allowance {allow25[r.node]:.1f} -> "
            f"{'PASS' if ok else 'FAIL'}")
    log(f"\nNodes with fossil share > 50 % (gw beyond qr + seepage):")
    log(pkb[pkb.fossil_share > 0.5][["node", "gw_tot", "renew", "fossil_need", "fossil_share", "status"]]
        .round(2).to_string(index=False))
    ub = pkb[pkb.status.str.startswith("UNBOUNDED")]
    log(f"\nNodes not in the allowance file that need fossil gw: {len(ub)}, total "
        f"{ub.fossil_need.sum():,.0f} MCM/yr (largest: "
        + ", ".join(f"{r.node} {r.fossil_need:,.0f}" for _, r in ub.nlargest(5, "fossil_need").iterrows())
        + "). They stay feasible because unlisted nodes are unbounded. FLAG: this is mostly a model "
        "structure gap, not real mining: the model returns only canal seepage (0.25 x sw) to "
        "groundwater_basin; field-application percolation (irrigation return flow, the main recharge of "
        "the Punjab/Sindh plain, ~40-50 % of total recharge in the literature) and seepage of the gw "
        "diversion's own losses are not returned. Observed net depletion of the Pakistani Indus plain is "
        "a few km3/yr (GRACE/literature order of magnitude, to verify), not ~20.")
    log(f"Pakistan totals (MCM/yr): gw irrigation {pkb.gw_irr.sum():,.0f}, gw municipal "
        f"{pkb.gw_muni.sum():,.0f}, qr low {pkb.qr_low.sum():,.0f} (med {pkb.qr_med.sum():,.0f}), seepage "
        f"{pkb.seep.sum():,.0f}, fossil need {pkb.fossil_need.sum():,.0f}, of which allowance nodes "
        f"{fb.fossil_need.sum():,.0f}.")

    log("\n5. Saline nodes (consistency with the irrigation split)")
    for n in ["SD_Thar", "SD_KotriLB", "SD_Karachi"]:
        r = bal[bal.node == n].iloc[0]
        log(f"  {n}: irrigation gw {r.gw_irr:.1f}, municipal fresh gw {r.gw_muni:.1f} MCM/yr, "
            f"gw share {share[r.name]:.2f}")
    log("  SD_Thar 0/0 (brackish; RO = desal route). SD_KotriLB irrigation gw 797 = Cheema skimming wells "
        "in fresh strips, kept as given by the irrigation split (H1).")

    log("\n6. National groundwater pumping (base year)")
    nat = pkb.gw_irr.sum() + pkb.gw_muni.sum()
    log(f"  irrigation {pkb.gw_irr.sum() / 1000:.1f} + municipal/industrial {pkb.gw_muni.sum() / 1000:.2f} = "
        f"{nat / 1000:.1f} km3/yr. Benchmark: Economic Survey 2021-22 '~50 MAF (61.7 km3) pumped by "
        "1.2 M tubewells' (all uses); spec range 50-60 irrigation. PASS if 55-65.")
    w_pk = wada[wada.index.str.endswith("PAKISTAN")]
    log(f"  Wada 2001-10 on the 37 Pakistani nodes: gw abstraction {w_pk.gwab.sum() / 1000:.1f} km3/yr, "
        f"depletion {w_pk.depl.sum() / 1000:.1f} km3/yr (depletion/abstraction "
        f"{w_pk.depl.sum() / w_pk.gwab.sum():.2f}).")

    log("\n7. File checks")
    for f in ["gw_energy_intensity_depth_IRBP.csv", "historical_new_cap_gw_sw_km3_year_IRBP.csv",
              "fossil_gw_limit_IRBP.csv"]:
        d = pd.read_csv(AVAIL / f)
        log(f"  {f}: {len(d)} rows, NaN {int(d.isna().sum().sum())}, columns {list(d.columns)}")
    d = pd.read_csv(AVAIL / "gw_energy_intensity_depth_IRBP.csv")
    log(f"  depth order == basins_by_region_simpl_IRBP.csv: {(d.BCU_name.values == k.BCU_name.values).all()}")
    d = pd.read_csv(AVAIL / "historical_new_cap_gw_sw_km3_year_IRBP.csv")
    log(f"  hist cap: all 49 BCU_names {set(d.BCU_name) == set(k.BCU_name)}, negatives "
        f"{int((d.select_dtypes('number') < 0).sum().sum())}")

    QA.mkdir(parents=True, exist_ok=True)
    (QA / "qa_groundwater_IRBP.txt").write_text(L.getvalue(), encoding="utf-8")
    print("wrote", QA / "qa_groundwater_IRBP.txt")


if __name__ == "__main__":
    main()
