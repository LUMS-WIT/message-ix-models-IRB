"""Build the IRBP (provincial NEST, node set v1.2) infrastructure inputs.

Sub-commands (run each, or ``all``)::

    conda run -n irbp-geo python build_infrastructure_IRBP.py pet          # PET per node (fallback)
    conda run -n irbp-geo python build_infrastructure_IRBP.py storage      # dams + storage files
    conda run -n irbp-geo python build_infrastructure_IRBP.py transmission # network/raw/transmission_IRBP.csv
    conda run -n irbp-geo python build_infrastructure_IRBP.py cooling      # plants, basin shares, cooling twins
    conda run -n irbp-geo python build_infrastructure_IRBP.py qa           # qa_infrastructure_IRBP.txt

Standalone (no message_ix_models import), so it runs in the geospatial env ``irbp-geo``.
Spec: ``delineation/provincial_v1_1/data_plan/06_infrastructure.md``; decisions D6 in
``08_DECISIONS.md``. Raw data: ``WIT-WORK/raw_data/IRBP`` (GDW v1.0 = GRanD v1.3 ids,
OSM Geofabrik 2026-12-11, ISIMIP3b CWatM potevap).

Outputs (all keyed by BCU_name of ``basins_by_region_simpl_IRBP.csv``):

* ``storage/dams_IRBP.csv`` one row per dam (source table)
* ``storage/dam_storage_capacity_IRBP.csv`` ``year,node,value`` (Mm3, cumulative gross)
* ``storage/average_storage_multiplier_IRBP.csv`` ``node,avg_strg``
* ``storage/evapo_loss_reservoir_IRBP.csv`` ``scenario,model,node,year,time,unit,ev,AV_ratio,value``
  with ev = open-water evaporation (m/month) = PET x K_OW, AV_ratio = reservoir area / volume (1/m),
  value = ev x AV_ratio = fraction of the stored volume lost in the month. **Sum the 12 months** for
  the annual loss (do not average them).
* ``monthly/storage_monthly_IRBP.csv`` (same schema as the IRB file)
* ``network/raw/transmission_IRBP.csv`` (transmission rows; the orchestrator merges them into
  ``basin_links_IRBP.csv``)
* ``ppl_cooling_tech/ppl_plants_IRBP.csv`` curated plant list (OSM), ``ppl_basin_share_IRBP.csv``,
  and the IRBP twins of the cooling files.
"""

from __future__ import annotations

import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
PKG = HERE.parents[4]  # .../message_ix_models
DATA = PKG / "data" / "water"
WIT = PKG.parents[1]  # .../WIT-WORK
RAW = WIT / "raw_data" / "IRBP"
NEST_IN = Path(
    r"C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/Input"
)
CODE = "IRBP"
V12 = DATA / "delineation" / "provincial_v1_2"
QA_DIR = V12 / "qa"
SCRATCH = Path(tempfile.gettempdir()) / "irbp_infra_cache"

GDW_SHP = RAW / "grand_v1_3" / "extracted" / "GDW_v1_0_shp" / "GDW_barriers_v1_0.shp"
POTEVAP = RAW / "isimip3b_potevap"
OSM_PBF = RAW / "osm_geofabrik" / "pakistan-261211.osm.pbf"
FUTURE_HYDRO = NEST_IN / "powerplants" / "indus_future_hydro_projects.csv"
OSMIUM = Path(sys.executable).parent / "Library" / "bin" / "osmium.exe"

#: Open-water coefficient applied to CWatM potevap (grass reference ET, Penman-Monteith).
#: Literature range 1.05-1.2 (e.g. Allen et al. 1998 FAO-56 Kw ~1.05 for shallow water,
#: up to ~1.2 in hot, dry, windy climates). Central value 1.1.
K_OW = 1.10
#: Area factor: loss = E x A(full) / V(full) x F_AREA. IRB used 0.5 (Liu et al. 2018); we use 1.0
#: because the fraction is applied to the *stored* volume and A/V rises as a reservoir draws down
#: (A ~ V^(2/3)), so A_full/V_full is already a lower bound. Flagged in QA.
F_AREA = 1.0
PET_SCEN = {"ssp126": "2p6", "ssp370": "7p0"}
GCM = "gfdl-esm4"
CAP_YEARS = [1990, 2000, 2010, 2015, 2020, 2030, 2040, 2050, 2060]
EVAP_YEARS = [2010, 2020, 2030, 2040, 2050, 2060]

#: IRB storage parents (GRanD v1.1 basis, Mm3, 2020) -- from dam_storage_capacity_GRANDv1.1_M_m3_PID.csv
#: (read at run time; these PIDs keep their 2020 totals exactly).
#: IRB-basis overrides (GRanD v1.1 values that GDW v1.3 has updated).
IRB_BASIS_OVERRIDE = {4707: (7250.0, "Mangla: GRanD v1.1 pre-raising 7250 Mm3 kept for IRB parity; "
                                    "GDW v1.3 = 9120 after the 2012 raising")}
#: Post-2010 GRanD dams that exist today: entered from 2030 (D6: Gomal Zam in the 2030 baseline);
#: kept out of 2015/2020 so that the 2020 old-footprint total stays = IRB 26 368 Mm3.
POST2010_IN_2030 = {7070: "Gomal Zam (2013)", 7072: "Satpara (2011)", 7069: "Darawat (2013)"}
#: GRanD records excluded from the model, with reason.
EXCLUDE = {
    7068: "Allai Khwar: run-of-river headpond (0.12 km2); GDW 150 Mm3 is implausible",
    7389: "Nai Gaj: under construction (GDW year 2022 is the planned year); user decision U2",
}
#: Future storage projects (indus_future_hydro_projects.csv, storage_km3 > 0) -> (model year, status)
FUTURE = {
    "Diamer-Bhasha Dam": (2030, "future_baseline"),
    "Dasu Dam": (2030, "future_baseline"),
    "Bunji Hydropower Project": (2030, "future_baseline"),
    "Munda Dam": (2030, "future_baseline"),
    "Sharmai Hydropower": (2030, "future_baseline"),
    "Kalabagh Dam": (None, "excluded_D6 (new-dams scenario only)"),
    "Akhori Dam": (None, "excluded_D6 (new-dams scenario only)"),
}
#: Extra candidates, not in IRB (approx. public coordinates / WAPDA PC-1 gross storage), excluded
CANDIDATES = [
    ("Kurram Tangi", 70.37, 33.18, 1450.0, 83.4, "candidate (not in IRB; user decision U2), WAPDA"),
]
#: Hydropower MW (WAPDA / literature) where GDW POWER_MW = -99 (all Pakistani GRanD records).
HYDRO_MW = {
    4702: (4888, "WAPDA: Tarbela T1-T4 (T5 1410 MW under construction)"),
    4707: (1000, "WAPDA: Mangla 1000 MW (refurbishment to 1310 MW ongoing)"),
    4714: (184, "WAPDA: Chashma low-head hydel 184 MW"),
    4701: (243, "WAPDA: Warsak 243 MW"),
    4712: (22, "WAPDA: Rasul 22 MW"),
    4710: (96, "WAPDA: Jinnah 96 MW"),
    7070: (17.4, "WAPDA: Gomal Zam 17.4 MW"),
    7072: (17.4, "WAPDA: Satpara 17.36 MW (4 units)"),
    4703: (0, "no power house"),
    4723: (0, "no power house"),
    7071: (0, "no power house"),
}

DAYS = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])


# ----------------------------------------------------------------------------- helpers
def basins() -> pd.DataFrame:
    b = pd.read_csv(DATA / "delineation" / f"basins_by_region_simpl_{CODE}.csv")
    return b[["BASIN", "REGION", "BASIN_ID", "BCU_name"]]


def node_polys():
    import geopandas as gpd

    g = gpd.read_file(V12 / "nodes_v1_2.gpkg")[["node", "geometry"]].to_crs(4326)
    b = basins().rename(columns={"BASIN": "node"})
    g = g.merge(b, on="node", how="inner")
    assert len(g) == 49, len(g)
    return g


def assign_points(pts, polys, name="node"):
    """Point-in-polygon; points outside every polygon (coast, edges) go to the nearest polygon."""
    import geopandas as gpd

    j = gpd.sjoin(pts, polys[[name, "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated(keep="first")].drop(columns="index_right")
    miss = j[name].isna()
    j["node_method"] = np.where(miss, "nearest", "within")
    if miss.any():
        a = pts[miss].to_crs(3857)
        n = gpd.sjoin_nearest(a, polys[[name, "geometry"]].to_crs(3857), how="left", distance_col="dist_m")
        n = n[~n.index.duplicated(keep="first")]
        j.loc[miss, name] = n[name].values
        j.loc[miss, "node_method"] = ["nearest (%.1f km)" % (d / 1000) for d in n["dist_m"].values]
    for c in ("BCU_name", "REGION"):
        if c in polys:
            j[c] = j[name].map(polys.set_index(name)[c])
    return j


def write(df: pd.DataFrame, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    print(f"wrote {path} ({len(df)} rows)")


def qa_lines() -> list:
    p = SCRATCH / "qa_lines.txt"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def qa_add(section: str, lines: list):
    SCRATCH.mkdir(exist_ok=True)
    (SCRATCH / f"qa_{section}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


# ----------------------------------------------------------------------------- PET
def pet() -> pd.DataFrame:
    """Node-mean CWatM potevap (gfdl-esm4, ssp126/ssp370), mm/month, area-weighted MEAN
    (intensive). Uses the hydrology agent's ``availability/pet_monthly_IRBP.csv`` if present."""
    out = SCRATCH / "pet_node_monthly_gfdl.csv"
    hyd = DATA / "availability" / "pet_monthly_IRBP.csv"
    if hyd.exists() and "--own-pet" not in sys.argv:
        h = pd.read_csv(hyd)
        h = h[h.gcm == GCM]
        inv = {v: k for k, v in PET_SCEN.items()}
        h = h.assign(ssp=h["rcp"].map(inv))[["ssp", "node", "year", "month", "pet_mm"]]
        print(f"PET source: {hyd} (hydrology agent)")
        return h
    if out.exists():
        return pd.read_csv(out)
    import xarray as xr
    from exactextract import exact_extract
    import rasterio
    from rasterio.transform import from_origin

    g = node_polys()
    lat0, lat1, lon0, lon1 = 23.0, 38.0, 60.0, 82.0
    frames = []
    for ssp in PET_SCEN:
        f = POTEVAP / (f"cwatm_{GCM}_w5e5_{ssp}_2015soc-from-histsoc_default_potevap_global_monthly_2015_2100.nc")
        ds = xr.open_dataset(f, decode_times=False)
        da = ds["potevap"].sel(lat=slice(lat1, lat0), lon=slice(lon0, lon1))
        arr = da.values.astype("float64")  # (t, y, x), kg m-2 s-1
        lats, lons = da["lat"].values, da["lon"].values
        ny, nx = len(lats), len(lons)
        if not frames:  # weights once
            SCRATCH.mkdir(exist_ok=True)
            tif = SCRATCH / "grid.tif"
            tr = from_origin(float(lons[0]) - 0.25, float(lats[0]) + 0.25, 0.5, 0.5)
            idx = np.arange(ny * nx, dtype="float64").reshape(ny, nx)
            with rasterio.open(tif, "w", driver="GTiff", height=ny, width=nx, count=1, dtype="float64",
                               crs="EPSG:4326", transform=tr) as dst:
                dst.write(idx, 1)
            r = exact_extract(str(tif), g, ["values", "coverage"], include_cols=["BCU_name"], output="pandas")
            W = {}
            for _, row in r.iterrows():
                cells = np.asarray(row["values"]).astype(int)
                cov = np.asarray(row["coverage"])
                yy = cells // nx
                w = cov * np.cos(np.deg2rad(lats[yy]))
                W[row["BCU_name"]] = (cells, w / w.sum())
        flat = arr.reshape(arr.shape[0], -1)
        nt = flat.shape[0]
        yr = 2015 + np.arange(nt) // 12
        mo = np.arange(nt) % 12 + 1
        sec = DAYS[mo - 1] * 86400.0
        for bcu, (cells, w) in W.items():
            v = np.nansum(flat[:, cells] * w, axis=1) * sec  # mm/month
            frames.append(pd.DataFrame({"ssp": ssp, "node": bcu, "year": yr, "month": mo, "pet_mm": v}))
        ds.close()
    df = pd.concat(frames, ignore_index=True)
    write(df, out)
    return df


# ----------------------------------------------------------------------------- storage
def dams() -> pd.DataFrame:
    import geopandas as gpd

    polys = node_polys()
    old = gpd.read_file(DATA / "network" / "raw" / "Indus_bcu.shp").to_crs(4326)[["PID", "geometry"]]
    irb = pd.read_csv(DATA / "storage" / "dam_storage_capacity_GRANDv1.1_M_m3_PID.csv")
    irb["year"] = irb["year"].astype(float).astype(int)
    irb20 = irb[irb.year == 2020].set_index("node")["value"]

    g = gpd.read_file(GDW_SHP, bbox=(60, 23, 82, 38))
    g = g[g["GRAND_ID"] > 0].copy()
    g = assign_points(g, polys)
    g = g[g["node_method"] == "within"].copy()  # GRanD dams inside the 49 nodes only
    g = gpd.sjoin(g, old, how="left", predicate="within").drop(columns="index_right")
    g = g[~g.index.duplicated(keep="first")]

    rows = []
    for _, d in g.iterrows():
        gid = int(d.GRAND_ID)
        cap_gdw = d.CAP_REP if d.CAP_REP > 0 else d.CAP_MCM
        name = d.DAM_NAME if isinstance(d.DAM_NAME, str) else (d.RES_NAME if isinstance(d.RES_NAME, str) else f"GRanD {gid}")
        rows.append(dict(
            dam=name, grand_id=gid, gdw_id=int(d.GDW_ID), lon=round(d.geometry.x, 5), lat=round(d.geometry.y, 5),
            node=d.node, BCU_name=d.BCU_name, region=d.REGION, old_pid=d.PID if isinstance(d.PID, str) else "",
            river=d.RIVER if isinstance(d.RIVER, str) else "", year_dam=int(d.YEAR_DAM),
            cap_gdw_Mm3=float(cap_gdw) if cap_gdw > 0 else 0.0, cap_rep_flag=bool(d.CAP_REP > 0),
            node_method=d.node_method, area_km2=float(d.AREA_SKM) if d.AREA_SKM > 0 else np.nan, main_use=d.MAIN_USE if isinstance(d.MAIN_USE, str) else "",
        ))
    df = pd.DataFrame(rows)
    df["region"] = df["region"].astype(str)
    # --- status and IRB-basis capacity
    df["status"] = "existing"
    df["year_model"] = 1990
    df["cap_Mm3"] = df["cap_gdw_Mm3"]
    df["note"] = ""
    for gid, why in EXCLUDE.items():
        m = df.grand_id == gid
        df.loc[m, ["status", "note"]] = ["excluded", why]
    for gid, why in POST2010_IN_2030.items():
        m = df.grand_id == gid
        df.loc[m, ["status", "year_model", "note"]] = ["existing_post2010", 2030,
                                                       f"{why}: not in GRanD v1.1/IRB; entered from 2030 (D6) so the 2020 IRB parity holds"]
    df.loc[df.cap_gdw_Mm3 <= 0, ["status", "note"]] = ["excluded", "barrage, no storage in GDW"]
    for gid, (v, why) in IRB_BASIS_OVERRIDE.items():
        m = df.grand_id == gid
        df.loc[m, ["cap_Mm3", "note"]] = [v, why]
    df["cap_basis"] = np.where(df.cap_rep_flag, "GDW CAP_REP", "GDW CAP_MCM (estimated)")
    df.loc[df.grand_id.isin(IRB_BASIS_OVERRIDE), "cap_basis"] = "GRanD v1.1 (IRB)"

    # Calibrate to the IRB parent totals (2020) inside the old footprint: dams with an estimated
    # capacity (CAP_REP = -99) absorb the residual (GRanD v1.1 vs v1.3 differences).
    ex = df.status == "existing"
    for pid, tot in irb20.items():
        if not pid.startswith("PAK"):  # foreign: informational GDW values; file copies the IRB row
            continue
        m = ex & (df.old_pid == pid)
        if not m.any():
            print(f"WARNING: IRB parent {pid} ({tot} Mm3) has no GRanD dam inside; residual unplaced")
            continue
        fixed = m & (df.cap_rep_flag | df.grand_id.isin(IRB_BASIS_OVERRIDE))
        absorb = m & ~fixed
        resid = tot - df.loc[fixed, "cap_Mm3"].sum()
        if absorb.any() and resid > 0:
            sh = df.loc[absorb, "cap_gdw_Mm3"] / df.loc[absorb, "cap_gdw_Mm3"].sum()
            df.loc[absorb, "cap_Mm3"] = resid * sh
            df.loc[absorb, "cap_basis"] = f"IRB {pid} residual (GRanD v1.1 parity), split by GDW CAP_MCM"
        elif abs(resid) > 0.05:
            k = tot / df.loc[m, "cap_Mm3"].sum()
            df.loc[m & ~df.grand_id.isin(IRB_BASIS_OVERRIDE), "cap_Mm3"] *= k
            df.loc[m, "cap_basis"] += f"; scaled x{k:.3f} to IRB {pid}"
    # Foreign GRanD dams: informational (the capacity file copies the IRB foreign rows)
    foreign = df.region != "PAKISTAN"
    df.loc[foreign & (df.status == "existing"), "status"] = "foreign_info"
    df.loc[foreign, "note"] = df.loc[foreign, "note"].where(df.loc[foreign, "note"] != "",
                                                            "foreign node: capacity file copies the IRB node row")
    # Pakistani GRanD dams outside the old IRB footprint (new nodes): Hub, Mirani
    newfoot = ~foreign & (df.old_pid == "") & (df.status == "existing")
    df.loc[newfoot, "note"] = "new IRBP node (outside the IRB footprint)"
    df["source"] = "GDW v1.0 (GRanD v1.3 id), point-in-polygon v1.2"

    # --- future projects
    fut = pd.read_csv(FUTURE_HYDRO, encoding="latin-1")
    fut = fut[fut["storage_km3"].fillna(0) > 0].drop_duplicates("project name")
    frows = []
    for _, f in fut.iterrows():
        nm = f["project name"].strip()
        if f.Country != "Pakistan":
            continue
        yr, st = FUTURE.get(nm, (None, "excluded (not in FUTURE map)"))
        frows.append(dict(dam=nm, grand_id=0, gdw_id=0, lon=f.x, lat=f.y, cap_gdw_Mm3=f.storage_km3 * 1000,
                          cap_Mm3=f.storage_km3 * 1000, area_km2=np.nan, year_dam=-99,
                          status=st if yr is None else st, year_model=yr if yr else 9999,
                          cap_basis="indus_future_hydro_projects.csv (IRB)", hydro_MW=f.capacity_MW,
                          hydro_MW_source="indus_future_hydro_projects.csv", note=f"opening: {f.opening}",
                          source="NEST Indus Input/powerplants/indus_future_hydro_projects.csv"))
    for nm, x, y, cap, mw, st in CANDIDATES:
        frows.append(dict(dam=nm, grand_id=0, gdw_id=0, lon=x, lat=y, cap_gdw_Mm3=cap, cap_Mm3=cap, area_km2=np.nan,
                          year_dam=-99, status="excluded_candidate", year_model=9999, cap_basis="WAPDA (approx.)",
                          hydro_MW=mw, hydro_MW_source="WAPDA", note=st, source="spec 06 sec 4.1"))
    fdf = pd.DataFrame(frows)
    fg = gpd.GeoDataFrame(fdf, geometry=gpd.points_from_xy(fdf.lon, fdf.lat), crs=4326)
    fg = assign_points(fg, polys)
    fg = gpd.sjoin(fg, old, how="left", predicate="within").drop(columns="index_right")
    fg = fg[~fg.index.duplicated(keep="first")]
    fdf = pd.DataFrame(fg.drop(columns="geometry"))
    fdf["old_pid"] = fdf["PID"].fillna("")
    fdf["region"] = fdf["REGION"]
    df = pd.concat([df, fdf[[c for c in fdf.columns if c in df.columns or c in ("hydro_MW", "hydro_MW_source")]]],
                   ignore_index=True)

    # --- hydropower MW (GDW POWER_MW is -99 for every Pakistani record)
    if "hydro_MW" not in df:
        df["hydro_MW"] = np.nan
        df["hydro_MW_source"] = ""
    for gid, (mw, src) in HYDRO_MW.items():
        m = df.grand_id == gid
        df.loc[m, ["hydro_MW", "hydro_MW_source"]] = [mw, src + " [GDW -99, flagged]"]
    df["hydro_MW_source"] = df["hydro_MW_source"].fillna("")
    df.loc[df.hydro_MW.isna(), "hydro_MW_source"] = "unknown (GDW -99)"

    # --- reservoir area for evaporation (A/V). Missing area: national capacity-weighted A/V of the
    # Pakistani GRanD dams with an area (flagged).
    pk = (df.region == "PAKISTAN") & (df.grand_id > 0) & df.area_km2.notna() & (df.cap_gdw_Mm3 > 0) & (df.status != "excluded")
    av_nat = df.loc[pk, "area_km2"].sum() / df.loc[pk, "cap_gdw_Mm3"].sum()  # km2/Mm3 = 1e-3 /m... see below
    df["area_source"] = np.where(df.area_km2.notna(), "GDW AREA_SKM", "")
    miss = df.area_km2.isna()
    df.loc[miss, "area_km2"] = df.loc[miss, "cap_gdw_Mm3"] * av_nat
    df.loc[miss, "area_source"] = f"estimated: cap x national A/V {av_nat:.4f} km2/Mm3 (flagged)"
    df["AV_per_m"] = df["area_km2"] * 1e6 / (df["cap_gdw_Mm3"] * 1e6)
    df["in_IRB"] = df.old_pid.ne("") & df.status.isin(["existing", "foreign_info"]) | df.status.str.startswith("future") \
        | df.status.str.startswith("excluded_D6")
    cols = ["dam", "grand_id", "gdw_id", "lon", "lat", "node", "BCU_name", "region", "old_pid", "river", "year_dam",
            "year_model", "status", "cap_Mm3", "cap_gdw_Mm3", "cap_basis", "area_km2", "area_source", "AV_per_m",
            "hydro_MW", "hydro_MW_source", "main_use", "in_IRB", "node_method", "note", "source"]
    df = df[cols].sort_values(["region", "BCU_name", "cap_Mm3"], ascending=[True, True, False]).reset_index(drop=True)
    df["year_model"] = df["year_model"].astype(int)
    df["cap_Mm3"] = df["cap_Mm3"].round(2)
    write(df, DATA / "storage" / f"dams_{CODE}.csv")
    return df


def in_model(df: pd.DataFrame) -> pd.Series:
    return (df.region == "PAKISTAN") & df.status.isin(["existing", "existing_post2010", "future_baseline"])


def storage():
    b = basins()
    d = dams()
    irb = pd.read_csv(DATA / "storage" / "dam_storage_capacity_GRANDv1.1_M_m3_PID.csv")
    irb["year"] = irb["year"].astype(float).astype(int)
    pid2bcu = b.set_index("BASIN")["BCU_name"]

    # --- capacity
    m = in_model(d)
    rows = []
    for y in CAP_YEARS:
        s = d[m & (d.year_model <= y)].groupby("BCU_name")["cap_Mm3"].sum()
        for bcu in d[m].BCU_name.unique():
            rows.append((y, bcu, round(float(s.get(bcu, 0.0)), 2)))
    cap = pd.DataFrame(rows, columns=["year", "node", "value"])
    fr = irb[~irb.node.str.startswith("PAK")].copy()
    fr["node"] = fr["node"].map(pid2bcu)
    assert fr.node.notna().all()
    cap = pd.concat([fr[["year", "node", "value"]], cap], ignore_index=True)
    order = {k: i for i, k in enumerate(b.BCU_name)}
    cap = cap.sort_values(["year", "node"], key=lambda s: s.map(order) if s.name == "node" else s).reset_index(drop=True)
    cap["year"] = cap["year"].astype(int)
    write(cap, DATA / "storage" / f"dam_storage_capacity_{CODE}.csv")

    # --- average storage multiplier (intensive; IRB values: Tarbela node 0.8065, Mangla node 0.6129)
    mult = pd.read_csv(DATA / "storage" / "average_storage_multiplier.csv").set_index("node")["avg_strg"]
    other = mult["PAK_2"]
    am = pd.DataFrame({"node": b.BCU_name, "avg_strg": other})
    tarb = d.loc[d.grand_id == 4702, "BCU_name"].iloc[0]
    mang = d.loc[d.grand_id == 4707, "BCU_name"].iloc[0]
    am.loc[am.node == tarb, "avg_strg"] = mult["PAK_8"]
    am.loc[am.node == mang, "avg_strg"] = mult["PAK_1"]
    write(am, DATA / "storage" / f"average_storage_multiplier_{CODE}.csv")

    # --- evaporation
    p = pet()
    p["E_m"] = p["pet_mm"] / 1000.0 * K_OW
    clim = []
    for y in EVAP_YEARS:
        lo, hi = max(y - 5, 2015), max(y + 4, 2019)
        w = p[(p.year >= lo) & (p.year <= hi)].groupby(["ssp", "node", "month"], as_index=False)["E_m"].mean()
        w["year"] = y
        clim.append(w)
    clim = pd.concat(clim)
    base = p[(p.year >= 2015) & (p.year <= 2024)].groupby(["node", "month"], as_index=False)["E_m"].mean()
    # A/V per node and year (dams online that year); nodes without dams: national capacity-weighted A/V
    allm = d[m]
    def av(sub):
        return (sub.area_km2.sum() * 1e6) / (sub.cap_gdw_Mm3.sum() * 1e6)
    av_nat = av(allm[allm.year_model <= 2020])
    avr = {}
    for y in EVAP_YEARS:
        on = allm[allm.year_model <= max(y, 2020)]
        for bcu in b.BCU_name:
            sub = on[on.BCU_name == bcu]
            avr[(bcu, y)] = av(sub) if len(sub) else av_nat
    rows = []
    for (ssp, bcu, mo, E, y) in clim[["ssp", "node", "month", "E_m", "year"]].itertuples(index=False):
        a = avr[(bcu, y)]
        rows.append((ssp, GCM, bcu, y, mo, "unitless", E, a, E * a * F_AREA))
    for (bcu, mo, E) in base[["node", "month", "E_m"]].itertuples(index=False):
        for y in EVAP_YEARS:
            a = avr[(bcu, y)]
            rows.append(("historical", GCM, bcu, y, mo, "unitless", E, a, E * a * F_AREA))
    ev = pd.DataFrame(rows, columns=["scenario", "model", "node", "year", "time", "unit", "ev", "AV_ratio", "value"])
    ev = ev.sort_values(["scenario", "node", "year", "time"], key=lambda s: s.map(order) if s.name == "node" else s)
    write(ev.reset_index(drop=True), DATA / "storage" / f"evapo_loss_reservoir_{CODE}.csv")

    # --- monthly storage file (same schema as storage_monthly_IRB.csv)
    sm = ev.copy()
    sm["rcp"] = sm["scenario"].map({"historical": "no_climate", "ssp126": "2p6", "ssp370": "7p0"})
    sm = sm.groupby(["rcp", "node", "year", "time"], as_index=False)["value"].mean()
    sm = sm.rename(columns={"time": "month"}).assign(variable="evaporation loss", unit="fraction of stored volume")
    sm["year"] = sm["year"].astype(float)
    r = pd.read_csv(DATA / "storage" / "rule_curves_values.csv")
    r = r.assign(node=r["DAM_NAME"].map({"Tarbela": tarb, "Mangla": mang}), month=r["time"].astype(int),
                 variable="rule curve: " + r["DAM_NAME"], value=r["ratio_avg_max"], unit="fill ratio",
                 capacity_MCM=r["V_max"], rcp=np.nan, year=np.nan)
    cols = ["variable", "rcp", "node", "year", "month", "value", "unit"]
    sm = pd.concat([sm[cols], r[cols + ["capacity_MCM"]]], ignore_index=True)
    write(sm, DATA / "monthly" / f"storage_monthly_{CODE}.csv")

    # --- QA
    q = ["STORAGE"]
    pkcap = cap[cap.node.str.endswith("|PAKISTAN")]
    oldfoot = d[m & (d.old_pid != "")]
    for y in (2020, 2030):
        tot = pkcap[pkcap.year == y].value.sum()
        of = oldfoot[oldfoot.year_model <= y].cap_Mm3.sum()
        irbt = irb[(irb.year == y) & irb.node.str.startswith("PAK")].value.sum()
        q.append(f"  {y}: IRBP Pakistan total {tot:,.1f} Mm3; inside the old IRB footprint {of:,.1f}; IRB Pakistan {irbt:,.1f}")
    q.append("  2030 difference to IRB = -Kalabagh 7500 - Akhori 8600 + Gomal Zam 1410 + Satpara 115 + Darawat 150 (D6)")
    for pid in sorted(irb.node.unique()):
        if not pid.startswith("PAK"):
            continue
        t = irb[(irb.node == pid) & (irb.year == 2020)].value.iloc[0]
        s = d[m & (d.old_pid == pid) & (d.year_model <= 2020)].cap_Mm3.sum()
        q.append(f"  parent {pid:7s} 2020: IRB {t:9.1f}  IRBP children {s:9.1f}  diff {s - t:+.2f}")
    dup = d[d.status != "excluded"].duplicated(["dam", "lon", "lat"]).sum()
    q.append(f"  dams in the table: {len(d)}; in the model: {int(m.sum())}; duplicated dams: {dup}; "
             f"each dam has exactly one node: {d.node.notna().all() and not d.index.duplicated().any()}")
    q.append(f"  Tarbela -> {b.set_index('BCU_name').loc[tarb, 'BASIN']} ({tarb}); Mangla -> "
             f"{b.set_index('BCU_name').loc[mang, 'BASIN']} ({mang})")
    for nm in ("Diamer-Bhasha Dam", "Dasu Dam", "Bunji Hydropower Project", "Munda Dam", "Sharmai Hydropower",
               "Kalabagh Dam", "Akhori Dam"):
        r_ = d[d.dam == nm].iloc[0]
        q.append(f"  {nm}: {r_.node} ({r_.node_method}), {r_.cap_Mm3:.0f} Mm3, status {r_.status}")
    q.append("  Node capacity 2020 / 2030 (Mm3):")
    pv = cap.pivot_table(index="node", columns="year", values="value")
    for bcu, rr in pv.iterrows():
        q.append(f"    {b.set_index('BCU_name').loc[bcu, 'BASIN']:18s} {bcu:16s} {rr[2020]:10.1f} {rr[2030]:10.1f}")
    ann = ev.groupby(["scenario", "node", "year"])["value"].sum().groupby(["scenario", "node"]).mean().unstack(0)
    q.append(f"  Evaporation: E_ow = CWatM potevap ({GCM}) x K_OW {K_OW}; value = E_ow x A/V x {F_AREA} (IRB used 0.5)")
    q.append("  Annual loss (SUM of 12 months, mean over years) for reservoir nodes, % of stored volume per year:")
    for bcu in pv.index:
        if bcu.endswith("|PAKISTAN"):
            nm = b.set_index('BCU_name').loc[bcu, 'BASIN']
            q.append(f"    {nm:18s} hist {100 * ann.loc[bcu, 'historical']:6.2f}  ssp126 {100 * ann.loc[bcu, 'ssp126']:6.2f}"
                     f"  ssp370 {100 * ann.loc[bcu, 'ssp370']:6.2f}   A/V(2020) {avr[(bcu, 2020)]:.4f} 1/m")
    e_t = p[(p.node == tarb) & (p.year <= 2024)].groupby(["ssp", "year"]).pet_mm.sum().mean()
    q.append(f"  PAK_8_HZ node-mean potevap 2015-24: {e_t:.0f} mm/yr; node mean includes the Kohistan mountains, so"
             " Tarbela's loss (~1.5 %/yr) is at the low end of the 2-3 %/yr expected at the dam site (flag)")
    hi = [b.set_index('BCU_name').loc[n_, 'BASIN'] for n_ in pv.index if n_.endswith('|PAKISTAN') and ann.loc[n_, 'historical'] > 0.2]
    q.append(f"  Nodes with loss > 20 %/yr (shallow barrage ponds / flat reservoirs, physical but large): {hi}")
    q.append(f"  National capacity-weighted A/V (2020 set) {av_nat:.4f} 1/m used for nodes without dams and for "
             "future dams without area (flagged)")
    qa_add("storage", q)
    print("\n".join(q))


# ----------------------------------------------------------------------------- OSM
def osm_power():
    """Extract power=line/cable/plant from the Geofabrik pbf with osmium; GeoJSON cache."""
    SCRATCH.mkdir(exist_ok=True)
    gj = SCRATCH / "power_pakistan.geojson"
    if not gj.exists():
        pbf = SCRATCH / "power_pakistan.osm.pbf"
        subprocess.run([str(OSMIUM), "tags-filter", str(OSM_PBF), "nwr/power=line,minor_line,cable,plant,generator",
                        "-o", str(pbf), "--overwrite"], check=True)
        subprocess.run([str(OSMIUM), "export", str(pbf), "-o", str(gj), "-f", "geojson", "--overwrite",
                        "--add-unique-id=type_id"], check=True)
    import geopandas as gpd

    return gpd.read_file(gj)


def _kv(v):
    if not isinstance(v, str):
        return np.nan
    vals = []
    for t in v.replace(",", ";").split(";"):
        try:
            vals.append(float(t))
        except ValueError:
            pass
    return max(vals) / 1000.0 if vals else np.nan


def st_clair(kv):
    return 0.0034 * kv ** 2 - 0.316 * kv + 13.2


MIN_PIECE_DEG = 0.005  # ~0.5 km


def irb_transmission_on_v12(polys, dist) -> pd.DataFrame:
    """IRB transmission rows mapped to v1.2: each IRB PID pair -> the child pair with the longest
    shared border (same rule as build_provincial_nodes_IRB.py), read from basin_links_IRB.csv so the
    result does not depend on the (merged) basin_links_IRBP.csv."""
    sys.path.insert(0, str(HERE.parent))
    from _pid_crosswalk import CROSSWALK  # noqa: E402
    inv = {v: k for k, v in CROSSWALK.items()}
    nd = pd.read_csv(V12 / "nodes_v1_2.csv")
    kids = {}
    for r in nd.itertuples():
        pid = r.node if r.parent == "OLD" else r.parent
        kids.setdefault(pid, []).append(r.node)
    P = polys.to_crs(6933).set_index("node")
    bcu = polys.set_index("node")["BCU_name"]
    irb = pd.read_csv(DATA / "network" / "basin_links_IRB.csv")
    irb = irb[irb.link_type == "transmission"]
    rows = []
    for r in irb.itertuples():
        pa, pc = inv[r.from_basin], inv[r.to_basin]
        best, bl = None, -1.0
        for x in kids.get(pa, []):
            for y in kids.get(pc, []):
                l_ = P.loc[x, "geometry"].buffer(1000).intersection(P.loc[y, "geometry"].boundary).length
                if l_ > bl:
                    best, bl = (x, y), l_
        x, y = best
        rows.append(dict(from_basin=bcu[x], to_basin=bcu[y], link_type="transmission",
                         name=f"transmission route mapped from IRB {pa}|{pc}: {x}|{y}", distance_km=dist(bcu[x], bcu[y]),
                         existing_capacity=r.existing_capacity, capacity_unit="MW", bidirectional=True,
                         source=f"basin_links_IRB.csv transmission row; child pair with longest shared border ({bl/1000:.0f} km)"))
    return pd.DataFrame(rows)


def transmission():
    import geopandas as gpd
    from pyproj import Geod
    from shapely.geometry import MultiLineString
    from shapely.ops import linemerge

    b = basins()
    bid = b.set_index("BCU_name")["BASIN_ID"]
    name = b.set_index("BCU_name")["BASIN"]
    polys = node_polys()
    g = osm_power()
    lines = g[g.power.isin(["line", "cable"])].copy()
    lines["kv"] = lines["voltage"].map(_kv)
    lines = lines[(lines.kv >= 66) & lines.geometry.type.isin(["LineString", "MultiLineString"])]
    polys_m = polys.copy()
    adj = {}
    sidx = polys_m.sindex
    for i, p in polys_m.iterrows():
        for j in sidx.query(p.geometry.buffer(0.01), predicate="intersects"):
            if j != i:
                adj.setdefault(p.BCU_name, set()).add(polys_m.loc[j, "BCU_name"])

    pair_mw, pair_n, pair_kv = {}, {}, {}
    hv = []
    for kv, grp in lines.groupby("kv"):
        parts = [g_ for geom in grp.geometry for g_ in (geom.geoms if hasattr(geom, "geoms") else [geom])]
        merged = linemerge(MultiLineString(parts)) if len(parts) > 1 else parts[0]
        geoms = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
        for ln in geoms:
            hits = polys_m[polys_m.intersects(ln)]
            if len(hits) < 2:
                continue
            seq = []
            for _, h in hits.iterrows():
                inter = ln.intersection(h.geometry)
                parts = list(inter.geoms) if hasattr(inter, "geoms") else [inter]
                for pt in parts:
                    if pt.is_empty or pt.length < MIN_PIECE_DEG:  # skip slivers where a line hugs a border
                        continue
                    seq.append((ln.project(pt.interpolate(0.5, normalized=True)), h.BCU_name))
            seq = [s for _, s in sorted(seq)]
            seq = [s for k, s in enumerate(seq) if k == 0 or s != seq[k - 1]]
            if kv >= 600:  # HVDC: one long link between the end nodes
                if len(seq) >= 2:
                    hv.append((seq[0], seq[-1], kv))
                continue
            seen = set()
            for a, c in zip(seq[:-1], seq[1:]):
                key = tuple(sorted((a, c), key=lambda x: bid[x]))
                if c not in adj.get(a, set()):
                    print(f"  non-adjacent consecutive pair skipped: {name[a]}-{name[c]} ({kv} kV)")
                    continue
                if key in seen:  # a line weaving along a border counts once per pair
                    continue
                seen.add(key)
                pair_mw[key] = pair_mw.get(key, 0) + st_clair(kv)
                pair_n[key] = pair_n.get(key, 0) + 1
                pair_kv[key] = max(pair_kv.get(key, 0), kv)

    cent = polys.set_index("BCU_name").geometry.representative_point()
    geod = Geod(ellps="WGS84")

    def dist(a, c):
        return round(geod.inv(cent[a].x, cent[a].y, cent[c].x, cent[c].y)[2] / 1000, 1)

    cur = irb_transmission_on_v12(polys, dist)
    isp = lambda s: s.endswith("|PAKISTAN")
    out = []
    # 1. foreign-foreign rows: unchanged
    ff = cur[~cur.from_basin.map(isp) & ~cur.to_basin.map(isp)]
    out.append(ff.assign(source=ff.source + "; kept unchanged (foreign-foreign)"))
    # 2. CASA-1000 kept (AFG_2 - PAK_7_KP), blank capacity
    casa = cur[(cur.from_basin == "2|AFGHAN_NORTH") & (cur.to_basin == "211|PAKISTAN")].copy()
    casa["name"] = "CASA-1000 HVDC (Kabul-Nowshera/Peshawar; 1300 MW, under construction): AFG_2|PAK_7_KP"
    casa["source"] = "D6: kept (CASA-1000); blank capacity = investable; no line in OSM yet"
    out.append(casa)
    dropped = cur[(cur.from_basin.map(isp) != cur.to_basin.map(isp))]
    dropped = dropped[~dropped.index.isin(casa.index)]
    # 3. Pakistani pairs from OSM
    rows = []
    for (a, c), mw in sorted(pair_mw.items(), key=lambda kv_: (bid[kv_[0][0]], bid[kv_[0][1]])):
        if not (isp(a) and isp(c)):
            continue
        rows.append(dict(from_basin=a, to_basin=c, link_type="transmission",
                         name=f"OSM HV lines {name[a]}|{name[c]} ({pair_n[(a, c)]} crossing(s), max {pair_kv[(a, c)]:.0f} kV)",
                         distance_km=dist(a, c), existing_capacity=round(mw), capacity_unit="MW", bidirectional=True,
                         source="OSM Geofabrik 2026-12-11 power=line/cable >=66 kV, linemerged per voltage, consecutive "
                                "node pairs along each line; MW = St Clair 0.0034kV^2-0.316kV+13.2 (as IRB transmission.r)"))
    hv_pairs = {}
    ends = sorted({n_ for a, c, _ in hv for n_ in (a, c) if isp(n_)})
    if len(ends) >= 2:
        a, c = max(((x, y) for x in ends for y in ends if x < y), key=lambda xy: dist(*xy))
        hv_pairs[tuple(sorted((a, c), key=lambda x: bid[x]))] = max(k for _, _, k in hv)
    for (a, c), kv in hv_pairs.items():
        rows.append(dict(from_basin=a, to_basin=c, link_type="transmission",
                         name=f"HVDC +-660 kV Matiari-Lahore (long link, non-adjacent) {name[a]}|{name[c]}",
                         distance_km=dist(a, c), existing_capacity=4000, capacity_unit="MW", bidirectional=True,
                         source="OSM 660 kV line end nodes; rating 4000 MW (NTDC, 2021)"))
    osm = pd.DataFrame(rows)
    # 4. existing IRBP Pakistani rows with no OSM line: candidates with blank capacity
    pk = cur[cur.from_basin.map(isp) & cur.to_basin.map(isp)]
    have = {tuple(sorted((r.from_basin, r.to_basin))) for r in osm.itertuples()}
    drop_pairs = {tuple(sorted(("171|PAKISTAN", "182|PAKISTAN"))), tuple(sorted(("133|PAKISTAN", "241|PAKISTAN")))}
    cand = []
    for r in pk.itertuples():
        k = tuple(sorted((r.from_basin, r.to_basin)))
        if k in have or tuple(sorted(k, key=lambda x: bid[x])) in pair_mw:
            continue
        if k in drop_pairs:
            dropped = pd.concat([dropped, pk[pk.index == r.Index]])
            continue
        cand.append(dict(from_basin=r.from_basin, to_basin=r.to_basin, link_type="transmission",
                         name=f"candidate corridor {name[r.from_basin]}|{name[r.to_basin]} (no HV line in OSM)",
                         distance_km=r.distance_km, existing_capacity=np.nan, capacity_unit="MW", bidirectional=True,
                         source="IRBP row kept as candidate (blank capacity = investable); no OSM >=66 kV crossing"))
    res = pd.concat(out + [osm, pd.DataFrame(cand)], ignore_index=True)
    res = res[["from_basin", "to_basin", "link_type", "name", "distance_km", "existing_capacity", "capacity_unit",
               "bidirectional", "source"]]
    write(res, DATA / "network" / "raw" / f"transmission_{CODE}.csv")

    # QA
    q = ["TRANSMISSION"]
    q.append(f"  current IRBP transmission rows {len(cur)}: kept foreign-foreign {len(ff)}, CASA-1000 1, "
             f"dropped {len(dropped)} (PAK-IND/AFG + no-line rows)")
    for r in dropped.itertuples():
        q.append(f"    dropped: {name[r.from_basin]}|{name[r.to_basin]}")
    q.append(f"  OSM Pakistani pairs with capacity: {len(osm)} (total {osm.existing_capacity.sum():,.0f} MW); "
             f"candidates (blank) {len(cand)}")
    for r in osm.itertuples():
        q.append(f"    {name[r.from_basin]:18s} {name[r.to_basin]:18s} {r.existing_capacity:7.0f} MW  {r.name.split('(')[-1].rstrip(')')}")
    nodes_all = set(b.BCU_name)
    bad = set(res.from_basin) | set(res.to_basin)
    q.append(f"  all endpoints exist in basins_by_region_simpl_IRBP.csv: {bad <= nodes_all}")
    for nn in ("SD_Karachi", "SD_Thar", "PB_SutlejPanjnadLB"):
        bc = b.set_index("BASIN").loc[nn, "BCU_name"]
        hit = [k for k in pair_kv if bc in k and pair_kv[k] >= 220]
        q.append(f"  {nn}: >=220 kV links: {len(hit)}")
    # parity with the IRB parent pairs (IRB MW from the 2017 OSM clip)
    irbl = pd.read_csv(DATA / "network" / "basin_links_IRB.csv")
    irbl = irbl[(irbl.link_type == "transmission") & irbl.existing_capacity.notna()]
    nd = pd.read_csv(V12 / "nodes_v1_2.csv").set_index("node")["parent"]
    n2p = {n_: (pp if pp not in ("OLD", "NEW") else (n_ if pp == "OLD" else None)) for n_, pp in nd.items()}
    sys.path.insert(0, str(HERE.parent))
    from _pid_crosswalk import CROSSWALK  # noqa: E402  (plain dict, no package import)
    bb = {v: k for k, v in CROSSWALK.items()}
    q.append("  IRB parent pair (2017 OSM clip) vs sum of IRBP child pairs (2026 OSM):")
    from collections import defaultdict
    agg = defaultdict(float)
    for r in osm.itertuples():
        pa, pc = n2p.get(name[r.from_basin]), n2p.get(name[r.to_basin])
        if pa and pc and pa != pc:
            agg[tuple(sorted((pa, pc)))] += r.existing_capacity
    for r in irbl.itertuples():
        pa, pc = r.from_basin, r.to_basin
        k = tuple(sorted((bb[pa], bb[pc])))
        if not (k[0].startswith("PAK") and k[1].startswith("PAK")):
            continue
        q.append(f"    {k[0]}|{k[1]}: IRB {r.existing_capacity:7.0f}  IRBP {agg.get(k, 0):7.0f}")
    qa_add("transmission", q)
    print("\n".join(q))


# ----------------------------------------------------------------------------- cooling
COASTAL_OT = ["Port Qasim", "China Power Hub", "Lucky Electric", "Bin Qasim", "KANUPP", "Hub Power Plant",
              "Korangi Combined Cycle"]
#: reciprocating engines / open-cycle gas turbines: radiator / no cooling water
AIR = ["SITE Gas Turbine", "Korangi Town Gas Engine", "Gul Ahmed", "Anoud", "Tapal"]
#: point-in-polygon corrections (5' node boundaries at the plant sites; province from public sources)
NODE_OVERRIDE = {
    "Guddu Thermal Power Station": ("PAK_5_SD", "Guddu TPS is in Kashmore district (Sindh); point falls in PAK_5_SP"),
    "Hub Power Plant": ("BA_HingolHub", "HUBCO is at Hub, Lasbela (Balochistan); point falls in SD_Karachi"),
}
NON_POWER = ["Plutonium", "Heavy Water"]
FUEL = {"coal": "coal", "biomass;coal": "coal", "gas": "gas", "oil": "oil", "gas;oil": "oil", "oil;gas": "oil",
        "diesel": "oil", "nuclear": "nuclear", "biomass": "biomass"}


def plants() -> pd.DataFrame:
    import geopandas as gpd
    import re

    g = osm_power()
    p = g[g.power == "plant"].copy()
    p["pt"] = p.geometry.representative_point()

    def mw(s):
        if not isinstance(s, str):
            return np.nan
        m_ = re.match(r"\s*([\d.]+)\s*(MW|GW|kW|W)?", s.replace(",", ""))
        if not m_:
            return np.nan
        return float(m_.group(1)) * {"GW": 1000, "MW": 1, "kW": 1e-3, "W": 1e-6}[m_.group(2) or "W"]

    p["MW"] = p["plant:output:electricity"].map(mw)

    def key(i):  # osmium areas: a<2*way_id> (closed ways) / a<2*rel_id+1> (relations)
        t, n = i[0], int(i[1:])
        return ("w", n // 2) if (t == "a" and n % 2 == 0) else (("r", (n - 1) // 2) if t == "a" else (t, n))

    p["k"] = p["id"].map(key)
    p = p.sort_values("id").drop_duplicates("k", keep="first")
    p["fuel"] = p["plant:source"].map(FUEL)
    p["name_"] = p.get("name:en", pd.Series(index=p.index, dtype=object)).fillna(p["name"])
    p = p[(p.MW >= 10) & p.fuel.notna() & ~p.name_.fillna("").str.contains("|".join(NON_POWER))]
    pts = gpd.GeoDataFrame(p[["id", "name_", "fuel", "plant:source", "MW", "start_date"]], geometry=p["pt"], crs=4326)
    j = assign_points(pts, node_polys())
    nd = pd.read_csv(V12 / "nodes_v1_2.csv").set_index("node")["province"]
    for nm, (nn, why) in NODE_OVERRIDE.items():
        m_ = j.name_ == nm
        j.loc[m_, "node"] = nn
        j.loc[m_, "node_method"] = "override: " + why
    bmap = basins().set_index("BASIN")["BCU_name"]
    j["BCU_name"] = j["node"].map(bmap)
    j["province"] = j["node"].map(nd)
    coastal = j.name_.fillna("").str.contains("|".join(COASTAL_OT)) & j.node.isin(["SD_Karachi", "BA_HingolHub"])
    j["cooling"] = np.where(coastal, "ot_saline", "cl_fresh")
    j.loc[j.name_.str.contains("Chashma|Chamsa", na=False), "cooling"] = "ot_fresh"
    air = j.name_.fillna("").str.contains("|".join(AIR))
    j.loc[air, "cooling"] = "air"
    j["cooling_basis"] = np.where(coastal, "coastal seawater once-through (name list + coastal node)",
                                  "inland: closed-loop freshwater assumed (no NEPRA list)")
    j.loc[j.cooling == "ot_fresh", "cooling_basis"] = "Chashma nuclear: once-through from Chashma reservoir/canal (assumed)"
    j.loc[j.cooling == "air", "cooling_basis"] = "engines / open-cycle GT: radiator, no cooling water (assumed)"
    j["lon"] = j.geometry.x.round(5)
    j["lat"] = j.geometry.y.round(5)
    out = pd.DataFrame(j.drop(columns="geometry")).rename(columns={"name_": "plant", "id": "osm_id"})
    out = out[["plant", "osm_id", "fuel", "plant:source", "MW", "start_date", "lon", "lat", "node", "BCU_name",
               "province", "node_method", "cooling", "cooling_basis"]].sort_values(["fuel", "MW"], ascending=[True, False])
    out["source"] = "OSM Geofabrik 2026-12-11 power=plant (plant:output:electricity >= 10 MW), deduplicated"
    write(out, DATA / "ppl_cooling_tech" / f"ppl_plants_{CODE}.csv")
    return out


def cooling():
    b = basins()
    p = plants()
    th = p[p.fuel.isin(["coal", "gas", "oil", "nuclear", "biomass"])]
    rows = []
    for cool, grp in [("all_thermal", th), ("freshwater", th[th.cooling.isin(["cl_fresh", "ot_fresh"])]),
                      ("cl_fresh", th[th.cooling == "cl_fresh"]), ("ot_fresh", th[th.cooling == "ot_fresh"]),
                      ("ot_saline", th[th.cooling == "ot_saline"]), ("air", th[th.cooling == "air"])]:
        s = grp.groupby("BCU_name").MW.sum()
        tot = s.sum()
        for bcu in b.BCU_name:
            rows.append((bcu, cool, round(float(s.get(bcu, 0.0)) / tot, 6) if tot else 0.0, round(float(s.get(bcu, 0.0)), 1)))
    sh = pd.DataFrame(rows, columns=["node", "cooling", "share", "capacity_MW"])
    write(sh, DATA / "ppl_cooling_tech" / f"ppl_basin_share_{CODE}.csv")

    # Cooling twins: byte copies, except mix_PAK seawater shares for coal and nuclear (D6)
    src = DATA / "ppl_cooling_tech"
    for stem in ("cooltech_cost_and_shares_ssp_msg", "power_plant_cooling_impact_MESSAGE"):
        shutil.copyfile(src / f"{stem}_IRB.csv", src / f"{stem}_{CODE}.csv")
        print(f"copied {stem}_IRB.csv -> {stem}_{CODE}.csv")
    cs = pd.read_csv(src / "cooltech_cost_and_shares_country_IRB.csv")
    q_sh = {}
    for fuel, techs in (("coal", ["coal_ppl", "coal_ppl_u", "coal_adv"]), ("nuclear", ["nuc_lc", "nuc_hc"])):
        f = th[th.fuel == fuel]
        sal = f[f.cooling == "ot_saline"].MW.sum() / f.MW.sum()
        otf = f[f.cooling == "ot_fresh"].MW.sum() / f.MW.sum()
        q_sh[fuel] = (sal, otf, f.MW.sum())
        for t in techs:
            m_ = cs.utype == t
            opts = set(cs.loc[m_, "cooling"])
            new = {"ot_saline": sal, "ot_fresh": otf, "cl_fresh": 1 - sal - otf, "air": 0.0}
            if "ot_fresh" not in opts:
                new["cl_fresh"] += new.pop("ot_fresh")
            if "cl_fresh" not in opts:
                new["ot_fresh"] = new.get("ot_fresh", 0) + new.pop("cl_fresh")
            for c, v in new.items():
                cs.loc[m_ & (cs.cooling == c), "mix_PAK"] = v
    write(cs, src / f"cooltech_cost_and_shares_country_{CODE}.csv")

    # QA: capacity by province / fuel vs the energy model (24-node snapshot, R12_PAK)
    q = ["POWER PLANTS / COOLING"]
    q.append(f"  OSM thermal plants >= 10 MW kept: {len(p)}; {th.MW.sum():,.0f} MW (hydro/solar/wind not cooling-relevant, not listed)")
    for nm, (nn, why) in NODE_OVERRIDE.items():
        q.append(f"  node override: {nm} -> {nn} ({why})")
    q.append("  Thermal capacity (MW) by province and fuel (OSM; NEPRA list not available -> flagged):")
    pv = th.pivot_table(index="province", columns="fuel", values="MW", aggfunc="sum", fill_value=0)
    pv["total"] = pv.sum(axis=1)
    for prov, r in pv.iterrows():
        q.append("    " + f"{prov:6s} " + "  ".join(f"{c} {r[c]:7.0f}" for c in pv.columns))
    q.append("  Thermal capacity by node (MW, cooling):")
    for (bcu, nodename), grp in th.groupby(["BCU_name", "node"]):
        q.append(f"    {nodename:18s} {grp.MW.sum():7.0f}  " + ", ".join(f"{k} {v:.0f}" for k, v in grp.groupby('cooling').MW.sum().items()))
    for fuel, (sal, otf, tot) in q_sh.items():
        q.append(f"  mix_PAK {fuel}: ot_saline {sal:.3f}, ot_fresh {otf:.3f}, cl_fresh {1 - sal - otf:.3f} "
                 f"(of {tot:,.0f} MW); IRB file had coal ot_saline 0, nuc_hc ot_saline 0.511")
    snap = Path(tempfile.gettempdir())  # optional snapshot comparison done by qa()
    qa_add("cooling", q)
    print("\n".join(q))


# ----------------------------------------------------------------------------- QA
def energy_model_capacity() -> list:
    """Installed capacity 2020 in the 24-node snapshot (R12_PAK historical_new_capacity x 5 yr,
    vintages within a 30-40 yr lifetime). Needs the extracted sheet csv (see --snapshot)."""
    f = SCRATCH / "snap_historical_new_capacity.csv"
    if not f.exists():
        return ["  energy-model comparison skipped (no snapshot extract)"]
    h = pd.read_csv(f)
    h = h[h.node_loc == "R12_PAK"]
    life = {"coal": 40, "gas": 30, "oil": 30, "nuclear": 60, "hydro": 60}
    grp = {"coal": ["coal_ppl", "coal_ppl_u", "coal_adv", "coal_adv_ccs", "igcc"],
           "gas": ["gas_cc", "gas_ct", "gas_ppl", "gas_htfc"], "oil": ["foil_ppl", "loil_ppl", "loil_cc"],
           "nuclear": ["nuc_lc", "nuc_hc"], "hydro": ["hydro_lc", "hydro_hc"]}
    out = ["  Energy model (24-node snapshot LTS_nexus_crop2, R12_PAK) installed 2020 ~ sum(historical_new_capacity x 5)"
           " over vintages 2020-lifetime+5..2020, GW:"]
    for k, techs in grp.items():
        s = h[h.technology.isin(techs) & (h.year_vtg > 2020 - life[k]) & (h.year_vtg <= 2020)].value.sum() * 5
        pl = pd.read_csv(DATA / "ppl_cooling_tech" / f"ppl_plants_{CODE}.csv")
        osm_ = pl[pl.fuel == k].MW.sum() / 1000 if k != "oil" else pl[pl.fuel.isin(["oil"])].MW.sum() / 1000
        out.append(f"    {k:8s} model {s:6.2f} GW   OSM list {osm_:6.2f} GW" + ("" if k != "hydro" else " (hydro not listed)"))
    out.append("  Gap: the snapshot's 2020 vintages miss post-2020 plants (Thar 2.6 GW coal, K-2/K-3 2.2 GW nuclear,"
               " Port Qasim/CPH counted?) and the OSM list includes retired/standby units (Muzaffargarh, Guddu old"
               " blocks, Jamshoro). Shares, not totals, are used from the plant list. Province split in the energy"
               " model: none (single node R12_PAK), so the province check is OSM vs NEPRA, which is not on disk (flag).")
    return out


def qa():
    lines = [f"qa_infrastructure_IRBP.txt  (build_infrastructure_IRBP.py, node set v1.2, {pd.Timestamp.today():%Y-%m-%d})", ""]
    for s in ("storage", "transmission", "cooling"):
        f = SCRATCH / f"qa_{s}.txt"
        lines += (f.read_text(encoding="utf-8").splitlines() if f.exists() else [f"{s}: not run"]) + [""]
    lines += ["ENERGY MODEL COMPARISON"] + energy_model_capacity() + [""]
    lines += FLAGS
    QA_DIR.mkdir(parents=True, exist_ok=True)
    (QA_DIR / "qa_infrastructure_IRBP.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {QA_DIR / 'qa_infrastructure_IRBP.txt'}")


FLAGS = [
    "FLAGS / ASSUMPTIONS",
    "  F1 Capacity basis = IRB (GRanD v1.1) so the 2020 old-footprint total equals IRB 26 368 Mm3: Mangla kept at"
    " 7 250 (GDW v1.3: 9 120 after the 2012 raising); Tarbela gross 13 940 (no sedimentation); dams with an"
    " estimated GDW capacity (CAP_REP -99: Jinnah, Kalri/Keenjhar, Balloki, Islam, Sulemanki, Darunta) absorb the"
    " residual of their IRB parent.",
    "  F2 Gomal Zam (2013), Satpara (2011), Darawat (2013) exist today but enter from 2030 (D6 'Gomal Zam in the"
    " 2030 baseline'; keeps the 2020 parity). Kalabagh, Akhori out of the baseline (D6). Nai Gaj, Kurram Tangi:"
    " excluded candidates (U2). Allai Khwar excluded (implausible GDW storage).",
    "  F3 Hub (BA_HingolHub, 1 060 Mm3 CAP_REP) and Mirani (BA_Makran, 373) are new-node dams in 2020: the IRBP"
    " Pakistan total is 26 368 + 1 433 = 27 801 Mm3.",
    "  F4 Hydropower MW: GDW POWER_MW is -99 for all Pakistani dams; MW from WAPDA (HYDRO_MW in the script) and the"
    " IRB future-projects list. Flagged in dams_IRBP.csv (hydro_MW_source).",
    "  F5 Evaporation: PET = the hydrology agent's availability/pet_monthly_IRBP.csv (CWatM potevap gfdl-esm4,"
    " 2p6/7p0, node area-weighted mean); an independent aggregation in this script (--own-pet) agrees to within"
    " 0.3 % per node. 'historical' = 2015-2024 mean of both SSPs (ISIMIP3b future files have no historical run);"
    " year 2010 uses 2015-2019. K_OW = 1.10 (range 1.05-1.2); area factor 1.0 instead of IRB's 0.5; node-mean"
    " PET (mountain nodes understate the valley-floor reservoir PET). Value is per MONTH: the reader must SUM the"
    " 12 months (storage.py:198-201 fix).",
    "  F6 Future dams without area (Diamer-Bhasha, Dasu, Bunji, Munda, Sharmai): area = capacity x national A/V.",
    "  F7 Transmission capacities from the 2026 OSM (not the 2017 clip used for IRB): lines built after 2015 are"
    " counted as existing (historical_new_capacity 2015). Parallel circuits mapped as separate OSM ways count"
    " separately; double-circuit lines mapped as one way count once (as IRB).",
    "  F8 Power plants: NEPRA/NTDC list not available; curated from OSM (>= 10 MW, deduplicated). Cooling:"
    " coastal plants in SD_Karachi/BA_HingolHub = ot_saline by name list; Chashma nuclear = ot_fresh; all"
    " other inland thermal = cl_fresh (assumption). mix_PAK for coal/nuclear in cooltech_cost_and_shares_country_IRBP"
    " set from this list (U5 default); other techs unchanged from IRB.",
]


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("pet", "all"):
        pet()
    if cmd in ("storage", "all"):
        storage()
    if cmd in ("transmission", "all"):
        transmission()
    if cmd in ("cooling", "all"):
        cooling()
    if cmd in ("qa", "all"):
        qa()
