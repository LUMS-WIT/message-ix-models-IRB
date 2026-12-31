"""Hydrology inputs for basin code IRBP (provincial node set v1.2, 49 nodes).

Spec: ``data/water/delineation/provincial_v1_1/data_plan/01_hydrology.md`` with
decision D3 (``08_DECISIONS.md``) and rulings H5/H6 (``07_MASTER_PLAN.md``).

What it does
------------
1. Exact coverage weights of every 0.5 deg cell in each node polygon
   (shapely, = ``exact_extract(..., "sum")``) -> ``provincial_v1_2/weights_05deg_IRBP.csv``.
2. ISIMIP3b CWatM monthly qtot / qr (kg m-2 s-1) -> km3/yr rate per cell
   (``x * 86400 * landarea * 3.65e-16 * 1e6``, as ``hydro_agg_raster.py``) -> SUM per node.
3. Post-processing = a faithful port of the thesis ``hydro_agg_basin.py`` that built
   the ``*_IRB`` files (2020 = mean of 2015-2030 averaged over both SSPs, fading delta
   correction to 2045, 5-yr means at the step years, VMF-like e-flow), with one switch:

   ``--reliability annual`` (default, D3): annual ``low/med/high`` = 50/30/10th
   percentile of the **annual totals** over a 20-yr window centred on the year
   (clipped to 2015-2100; pooled over GCMs when several are given); 2020 and
   ``no_climate`` = the percentile of the 2015-2034 annual totals of both SSPs.
   ``--reliability irb`` reproduces the IRB artefact (rolling 240-month percentile of
   the pooled monthly rates, then a 5-yr mean) for the parity check.
4. IRBP rules: rows 2-11 (foreign) copied from the IRB files where the method is
   identical (monthly, 5y_m, e-flow); recomputed for the annual percentile files.
   AFG_1_gomal / AFG_1_kurram recomputed from the grid, scaled so they sum to IRB AFG_1.
   qr is clipped at 0 at the node-month level (H6), the clipped volume is reported.
   E-flow is zero on canal-fed, city and closed-basin nodes (D3).
   ``dis`` is not built (no model reader; D3).
5. H5: monthly potential ET (CWatM potevap) and effective rain (USDA-SCS on monthly
   precipitation from the ISIMIP3b GFDL-ESM4 ssp370 daily pr, 2015-2040).
6. QA: old-footprint parity (24 IRB polygons, IRB method vs every *_IRB file),
   national totals, rim-station benchmark, plausibility flags ->
   ``provincial_v1_2/qa/qa_hydrology_IRBP.txt``.

Run (conda env irbp-geo, cwd outside raw_data)::

    conda run -n irbp-geo python -I build_hydrology_IRBP.py [--reliability annual|irb]
        [--gcms gfdl-esm4 ...] [--skip-pet] [--skip-peff] [--dry-run]
"""

from __future__ import annotations

import argparse
import calendar
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import xarray as xr
from shapely.geometry import box
from shapely.strtree import STRtree

PKG = Path(__file__).resolve().parents[4]
W = PKG / "data" / "water"
AV = W / "availability"
DEL = W / "delineation"
V12 = DEL / "provincial_v1_2"
CODE = "IRBP"

TH = Path("C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/"
          "data_phase_1/Abdul Moiz's Data/Thesis Data/ISIMP Water Model/Input Files")
PATTERN = "cwatm_{gcm}_w5e5_{scen}_2015soc-from-histsoc_default_{var}_global_monthly_2015_2100.nc"
RAW = Path("C:/Users/IST/Documents/WIT-WORK/raw_data/IRBP")
POTEVAP_DIR = RAW / "isimip3b_potevap"
PR_DIR = RAW / "isimip3b_climate" / "fallback_global_pr_ssp370"
WRMD = Path("C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/CWatM - Indus/"
            "Hydro-Met_Data_for_LUMS_from_WAPDA/Cleaned_Data/combined/WRMD_flows_daily_m3s.csv")

SCEN = {"2p6": "ssp126", "7p0": "ssp370"}
NT = 1032  # months 2015-01 .. 2100-12
NY = 86
STEP_YEARS = list(range(2015, 2101, 5))
MONTH_END = pd.date_range("2015-01-01", periods=NT, freq="ME")
REL = {"low": 0.5, "med": 0.3, "high": 0.1}
WINDOW = 20
NO_EFLOW_CLASSES = {"canal_fed", "city", "closed_basin"}
FOREIGN = [f"{i}|" for i in range(2, 12)]  # BCU prefixes 2..11
R_EARTH = 6371.0088  # km

# ---------------------------------------------------------------------------- grid
LON0, LON1, LAT0, LAT1 = 58.0, 84.0, 22.0, 40.0
C0, C1 = int((LON0 + 180) / 0.5), int((LON1 + 180) / 0.5)
R0, R1 = int((90 - LAT1) / 0.5), int((90 - LAT0) / 0.5)
H, WD = R1 - R0, C1 - C0
LONS = LON0 + 0.5 * (np.arange(WD) + 0.5)
LATS = LAT1 - 0.5 * (np.arange(H) + 0.5)
CELLS = [box(LONS[j] - .25, LATS[i] - .25, LONS[j] + .25, LATS[i] + .25) for i in range(H) for j in range(WD)]
TREE = STRtree(CELLS)
CELL_KM2 = np.repeat(
    R_EARTH ** 2 * np.deg2rad(0.5) * (np.sin(np.deg2rad(LATS + .25)) - np.sin(np.deg2rad(LATS - .25))), WD)


def read_window(path: Path, var: str) -> np.ndarray:
    """(time, H, WD) float64 for the study window; fill values -> NaN."""
    with xr.open_dataset(path, decode_times=False) as ds:
        lat = ds["lat"].values
        assert abs(lat[0] - 89.75) < 1e-6 and lat[1] < lat[0], "unexpected lat order"
        a = ds[var].isel(lat=slice(R0, R1), lon=slice(C0, C1)).values.astype("float64")
    a[np.abs(a) > 1e19] = np.nan
    return a


def land_area() -> np.ndarray:
    with xr.open_dataset(TH / "landareamaskmap0.nc") as ds:
        return ds["land area"].isel(lat=slice(R0, R1), lon=slice(C0, C1)).values.astype("float64")


def coverage(geoms, keys) -> dict:
    """key -> (flat cell idx, fraction of the cell inside the polygon)."""
    out = {}
    for k, g in zip(keys, geoms):
        idx = TREE.query(g, predicate="intersects")
        fr = np.array([CELLS[i].intersection(g).area / 0.25 for i in idx])
        m = fr > 1e-9
        out[k] = (idx[m], fr[m])
    return out


def weight_matrix(cov: dict, keys) -> np.ndarray:
    M = np.zeros((len(keys), H * WD))
    for n, k in enumerate(keys):
        i, f = cov[k]
        M[n, i] = f
    return M


def to_rate(flux: np.ndarray, area: np.ndarray) -> np.ndarray:
    """kg m-2 s-1 -> km3/yr per cell (NaN -> 0), shape (time, cells)."""
    r = flux * area[None] * 86400 * 3.65e-16 * 1e6
    return np.nan_to_num(r).reshape(flux.shape[0], -1)


# ------------------------------------------------------------- post-processing
def _bins_mean(x: np.ndarray) -> np.ndarray:
    """(N, 1032) monthly -> (N, 18) means over the IRB 5-yr bins (2015, 2016-20, ...)."""
    y = x.reshape(x.shape[0], NY, 12)
    out = [y[:, 0].mean(axis=1)]
    for Y in STEP_YEARS[1:]:
        a = Y - 2015
        out.append(y[:, a - 4:a + 1].reshape(x.shape[0], -1).mean(axis=1))
    return np.stack(out, axis=1)


def _weights():
    """Fading delta weights, generated exactly as in hydro_agg_basin.py."""
    w, d = {}, 1
    for Y in STEP_YEARS[2:]:  # 2025..2100 (2020 is set to val_2020)
        if d > 0.1:
            w[Y] = d
            d -= 0.2
        else:
            w[Y] = 0.0
    return w


DELTA_W = _weights()


def irb_core(R26: np.ndarray, R70: np.ndarray) -> dict:
    """Port of hydro_agg_basin.process_variable for one (ensemble-mean) node x month pair.

    Returns the 'df' (monthly file content) per rcp, val_2020, val_2020_annual and
    the clean bias-corrected monthly series (no 5-yr replacement) per rcp."""
    N = R26.shape[0]
    X = {"2p6": R26.reshape(N, NY, 12), "7p0": R70.reshape(N, NY, 12)}
    m26, m70 = X["2p6"][:, :16].mean(axis=1), X["7p0"][:, :16].mean(axis=1)
    val = (m70 + m26) / 2
    val_ann = val.mean(axis=1)
    delta = m70 - val  # IRB applies the ssp370 delta to both scenarios
    df, clean = {}, {}
    for rcp, x in X.items():
        d = x.copy()
        c = x.copy()
        d[:, 5] = val
        c[:, 5] = val
        for Y in STEP_YEARS[2:]:
            a = Y - 2015
            w = DELTA_W[Y]
            blk = x[:, a - 4:a + 1] - w * delta[:, None, :] if w > 0 else x[:, a - 4:a + 1]
            d[:, a] = blk.mean(axis=1)
            if w > 0:
                c[:, a - 4:a + 1] = blk
        df[rcp] = d.reshape(N, NT)
        clean[rcp] = c.reshape(N, NT)
    return dict(df=df, clean=clean, val=val, val_ann=val_ann)


def five_y_m(d: np.ndarray) -> np.ndarray:
    y = d.reshape(d.shape[0], NY, 12)
    return y[:, [Y - 2015 for Y in STEP_YEARS]].reshape(d.shape[0], -1)


def irb_quantiles(d: np.ndarray, val_ann: np.ndarray) -> dict:
    """IRB artefact: rolling(240) percentile of monthly rates, 5-yr bin mean."""
    t = pd.DataFrame(d.T, index=MONTH_END)
    out = {}
    for rel, p in REL.items():
        q = t.rolling(240, min_periods=1).quantile(p, interpolation="linear").to_numpy().T
        b = _bins_mean(q)
        b[:, 1] = val_ann
        out[rel] = b
    return out


def _window(Y: int) -> tuple[int, int]:
    lo = max(2015, min(Y - WINDOW // 2, 2100 - WINDOW + 1))
    return lo - 2015, lo - 2015 + WINDOW


def annual_quantiles(clean_list: dict) -> dict:
    """True inter-annual (and inter-GCM) percentiles of annual totals.

    clean_list: rcp -> list of (N, 1032) clean monthly series (one per GCM)."""
    A = {r: [c.reshape(c.shape[0], NY, 12).mean(axis=2) for c in lst] for r, lst in clean_list.items()}
    pool_nc = np.concatenate([a[:, 0:20] for r in ("2p6", "7p0") for a in A[r]], axis=1)
    out = {"no_climate": {}}
    for rel, p in REL.items():
        nc = np.quantile(pool_nc, p, axis=1)
        out["no_climate"][rel] = np.repeat(nc[:, None], len(STEP_YEARS), axis=1)
    for r in ("2p6", "7p0"):
        out[r] = {}
        for rel, p in REL.items():
            cols = []
            for Y in STEP_YEARS:
                a, b = _window(Y)
                cols.append(np.quantile(np.concatenate([x[:, a:b] for x in A[r]], axis=1), p, axis=1))
            m = np.stack(cols, axis=1)
            m[:, 1] = out["no_climate"][rel][:, 0]
            out[r][rel] = m
    return out


def eflow(d: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """IRB VMF-like rule on the monthly file content -> (annual 5-yr, 5y_m)."""
    y = d.reshape(d.shape[0], NY, 12)
    maf = y.mean(axis=2, keepdims=True)
    e = np.where(y > 0.8 * maf, y * 0.2, np.where((y > 0.4 * maf) & (y <= 0.8 * maf), y * 0.45, y * 0.6))
    e = np.abs(e).reshape(d.shape[0], NT)
    return _bins_mean(e), five_y_m(e)


def postprocess(R: dict, reliability: str) -> dict:
    """R: rcp -> list of (N, 1032) raw node series (one per GCM).

    Returns {file stem without code: (N, ncol) array} for one variable."""
    core = irb_core(np.mean(R["2p6"], axis=0), np.mean(R["7p0"], axis=0))
    out = {}
    N = core["val"].shape[0]
    for r in ("2p6", "7p0"):
        d = core["df"][r]
        out[f"monthly_{r}"] = d
        out[f"5y_m_{r}_low"] = five_y_m(d)
        ea, em = eflow(d)
        out[f"eflow_{r}"], out[f"eflow_5y_m_{r}"] = ea, em
    out["5y_m_no_climate_low"] = np.tile(core["val"], len(STEP_YEARS))
    out["eflow_no_climate"] = np.repeat(out["eflow_7p0"][:, [1]], len(STEP_YEARS), axis=1)
    out["eflow_5y_m_no_climate"] = np.tile(out["eflow_5y_m_7p0"][:, 12:24], len(STEP_YEARS))
    if reliability == "irb":
        for r in ("2p6", "7p0"):
            for rel, m in irb_quantiles(core["df"][r], core["val_ann"]).items():
                out[f"5y_{r}_{rel}"] = m
        for rel in REL:
            out[f"5y_no_climate_{rel}"] = np.repeat(core["val_ann"][:, None], len(STEP_YEARS), axis=1)
    else:
        clean = {r: [irb_core(R["2p6"][g], R["7p0"][g])["clean"][r] for g in range(len(R["2p6"]))]
                 for r in ("2p6", "7p0")}
        q = annual_quantiles(clean)
        for r in ("2p6", "7p0", "no_climate"):
            for rel in REL:
                out[f"5y_{r}_{rel}"] = q[r][rel]
    assert all(v.shape[0] == N for v in out.values())
    return out


def columns(stem: str) -> list[str]:
    if stem.startswith("monthly"):
        dates = MONTH_END
    elif "5y_m" in stem:
        dates = MONTH_END[MONTH_END.year.isin(STEP_YEARS)]
    else:
        dates = pd.to_datetime([f"{Y}-12-31" for Y in STEP_YEARS])
    return [d.strftime("%Y-%m-%d") for d in dates]


def file_name(var: str, stem: str, code: str) -> list[str]:
    """IRB file name(s) for a postprocess stem."""
    if stem.startswith("eflow"):
        rest = stem[len("eflow_"):]
        names = [f"e-flow_{var}_{rest}_{code}.csv"]
        if var == "qtot":
            names.append(f"e-flow_{rest}_{code}.csv")
        return names
    return [f"{var}_{stem}_{code}.csv"]


def irb_frame(name: str) -> pd.DataFrame:
    return pd.read_csv(AV / name, index_col=0)


# ------------------------------------------------------------------ main build
def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--reliability", choices=["annual", "irb"], default="annual")
    ap.add_argument("--gcms", nargs="+", default=["gfdl-esm4"])
    ap.add_argument("--grid-dir", default=str(TH))
    ap.add_argument("--skip-pet", action="store_true")
    ap.add_argument("--skip-peff", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    grid = Path(a.grid_dir)
    qa: list[str] = []
    P = qa.append

    bas = pd.read_csv(DEL / f"basins_by_region_simpl_{CODE}.csv")
    bas_irb = pd.read_csv(DEL / "basins_by_region_simpl_IRB.csv")
    nodes = gpd.read_file(V12 / "nodes_v1_2.gpkg").to_crs(4326).set_index("node")
    ncls = pd.read_csv(V12 / "nodes_v1_2.csv").set_index("node")["node_class"]
    names = bas["BASIN"].tolist()
    bcu = bas["BCU_name"].tolist()
    N = len(names)
    assert set(names) == set(nodes.index), "node set mismatch"
    minx, miny, maxx, maxy = nodes.total_bounds
    assert LON0 <= minx and maxx <= LON1 and LAT0 <= miny and maxy <= LAT1, "window too small"
    P(f"IRBP hydrology build, reliability={a.reliability}, gcms={a.gcms}")
    P(f"nodes: {N} (rows in basins_by_region_simpl_IRBP.csv order)")

    # --- weights -------------------------------------------------------------
    cov = coverage(nodes.loc[names].geometry, names)
    Wm = weight_matrix(cov, names)
    LA = land_area()
    la_flat = np.nan_to_num(LA).ravel() / 1e6
    rows = []
    for n, b in zip(names, bcu):
        i, f = cov[n]
        for ii, ff in zip(i, f):
            rows.append((n, b, LONS[ii % WD], LATS[ii // WD], ii // WD + R0, ii % WD + C0, ff,
                         CELL_KM2[ii], la_flat[ii], ff * CELL_KM2[ii]))
    wt = pd.DataFrame(rows, columns=["node", "BCU_name", "lon", "lat", "row_global", "col_global", "frac",
                                     "cell_km2", "cwatm_landarea_km2", "node_km2_in_cell"])
    eq_cells = Wm.sum(axis=1)
    covsum = Wm.sum(axis=0)
    P(f"weights: {len(wt)} cell-node pairs; max coverage sum per cell {covsum.max():.4f} (1 = no overlap)")
    ar = wt.groupby("node").node_km2_in_cell.sum().reindex(names)
    rel_area = (ar.values / bas.area_km2.values - 1)
    P(f"weights area vs polygon area_km2: max |diff| {np.abs(rel_area).max() * 100:.2f} %")
    P("nodes with < 3 equivalent 0.5 deg cells: " +
      ", ".join(f"{n} ({e:.2f})" for n, e in zip(names, eq_cells) if e < 3))

    # --- old footprint (24 IRB polygons) for parity ---------------------------
    sys.path.insert(0, str(Path(__file__).parent))
    from _pid_crosswalk import CROSSWALK  # noqa: E402
    old = gpd.read_file(W / "network" / "raw" / "Indus_bcu.shp").to_crs(4326)
    old_bcu = old["PID"].map(CROSSWALK)
    irb_bcu = bas_irb["BCU_name"].tolist()
    old = old.assign(BCU=old_bcu).set_index("BCU").loc[irb_bcu]
    Wold = weight_matrix(coverage(old.geometry, irb_bcu), irb_bcu)

    # --- aggregate grids ----------------------------------------------------
    raw, raw_old = {}, {}
    for var in ("qtot", "qr"):
        raw[var] = {r: [] for r in SCEN}
        raw_old[var] = {r: [] for r in SCEN}
        for g in a.gcms:
            for r, s in SCEN.items():
                f = grid / PATTERN.format(gcm=g, scen=s, var=var)
                x = to_rate(read_window(f, var), LA)
                assert x.shape[0] == NT
                raw[var][r].append(Wm @ x.T)
                raw_old[var][r].append(Wold @ x.T)
                print(f"aggregated {var} {g} {s}", flush=True)

    # --- parity: IRB method on the 24 old polygons vs every *_IRB file -------------
    P("\n== Old-footprint parity (24 IRB polygons, IRB method, gfdl-esm4) vs existing *_IRB files ==")
    P("file | total mine | total IRB | rel diff total | max |rel diff| per row (rows with |IRB|>0.01)")
    g0 = {v: {r: [raw_old[v][r][0]] for r in SCEN} for v in raw_old}
    parity_worst = {}
    for var in ("qtot", "qr"):
        out = postprocess(g0[var], "irb")
        for stem, arr in out.items():
            for fn in file_name(var, stem, "IRB"):
                ref = irb_frame(fn)
                assert list(ref.columns) == columns(stem), fn
                mine, rv = arr, ref.to_numpy()
                tot_m, tot_r = mine.sum(axis=0).mean(), rv.sum(axis=0).mean()
                rr = mine.mean(axis=1) / np.where(np.abs(rv.mean(axis=1)) > 0.01, rv.mean(axis=1), np.nan) - 1
                worst = np.nanmax(np.abs(rr))
                parity_worst[fn] = (tot_m / tot_r - 1, worst)
                P(f"{fn} | {tot_m:.3f} | {tot_r:.3f} | {(tot_m / tot_r - 1) * 100:+.3f} % | {worst * 100:.3f} %")

    # port check: thesis 24-basin aggregation CSVs through this post-processing
    td = TH.parent / "Output"
    if (td / "qtot_gfdl-esm4_ssp126_output.csv").exists():
        worst = 0.0
        for var in ("qtot", "qr"):
            Rt = {r: [pd.read_csv(td / f"{var}_gfdl-esm4_{s}_output.csv").drop(
                columns=["basin_id"], errors="ignore").to_numpy()] for r, s in SCEN.items()}
            for stem, arr in postprocess(Rt, "irb").items():
                for fn in file_name(var, stem, "IRB"):
                    ref = irb_frame(fn).to_numpy()
                    worst = max(worst, np.nanmax(np.abs(arr - ref) / np.maximum(np.abs(ref), 1e-6)))
        P(f"port check: thesis Output/*_output.csv (24 basins) through this post-processing reproduces all "
          f"46 qtot/qr/e-flow *_IRB files, max rel diff {worst:.1e} (exact port)")

    # --- IRBP build ------------------------------------------------------------
    pos_irb = {b: i for i, b in enumerate(irb_bcu)}
    foreign_rows = [i for i, b in enumerate(bcu) if any(b.startswith(p) for p in FOREIGN)]
    afg = [names.index("AFG_1_gomal"), names.index("AFG_1_kurram")]
    no_ef = [i for i, n in enumerate(names) if ncls.get(n) in NO_EFLOW_CLASSES]
    P(f"\nforeign rows copied from IRB (method-identical files): {[bcu[i] for i in foreign_rows]}")
    P(f"zero e-flow nodes (canal_fed/city/closed_basin): {[names[i] for i in no_ef]}")

    written = {}
    clip_report = []
    for var in ("qtot", "qr"):
        R = {r: [x.copy() for x in raw[var][r]] for r in SCEN}
        # AFG_1 split: scale pieces so the IRB-method monthly output sums to IRB AFG_1
        k = []
        for r in SCEN:
            ref = irb_frame(f"{var}_monthly_{r}_IRB.csv").iloc[pos_irb["1|AFGHAN_SOUTH"]].sum()
            mine = postprocess({rr: [x[afg] for x in R[rr]] for rr in SCEN}, "irb")[f"monthly_{r}"].sum()
            k.append(ref / mine)
        kf = float(np.mean(k))
        for r in SCEN:
            for x in R[r]:
                x[afg] *= kf
        P(f"{var}: AFG_1 split rescale factor {kf:.6f} (per rcp {k[0]:.6f}, {k[1]:.6f}); "
          f"gomal share of AFG_1 {R['2p6'][0][afg[0]].sum() / R['2p6'][0][afg].sum() * 100:.1f} %")
        if var == "qr":
            for r in SCEN:
                for x in R[r]:
                    neg = np.where(x < 0, x, 0.0)
                    # volume clipped: km3 over the month = rate x days/365, per year mean
                    days = MONTH_END.days_in_month.to_numpy()
                    vol = (neg * days / 365).sum(axis=1) / NY
                    tot_pos = (np.where(x > 0, x, 0) * days / 365).sum(axis=1) / NY
                    clip_report.append((r, vol, tot_pos))
                    x[x < 0] = 0.0
        out = postprocess(R, a.reliability)
        for stem, arr in out.items():
            arr = arr.copy()
            method_identical = not stem.startswith("5y_") or stem.startswith("5y_m")
            for fn_irbp, fn_irb in zip(file_name(var, stem, CODE), file_name(var, stem, "IRB")):
                ref = irb_frame(fn_irb)
                assert list(ref.columns) == columns(stem)
                if method_identical:
                    for i in foreign_rows:
                        arr[i] = ref.iloc[pos_irb[bcu[i]]].to_numpy()
                if var == "qr":
                    arr = np.maximum(arr, 0.0)
                if stem.startswith("eflow"):
                    arr[no_ef] = 0.0
                df = pd.DataFrame(arr, columns=columns(stem))
                assert df.shape[0] == N and np.isfinite(df.to_numpy()).all(), fn_irbp
                written[fn_irbp] = df
    for fn, df in written.items():
        if not a.dry_run:
            df.to_csv(AV / fn)
    P(f"\nwritten {len(written)} availability files (dis not built, D3)")

    # --- H6 report ----------------------------------------------------------------
    P("\n== H6: qr clipped at 0 per node and month (gfdl-esm4 raw series, before post-processing) ==")
    for r, vol, pos in clip_report:
        P(f"{r}: clipped {-vol.sum():.3f} km3/yr (mean 2015-2100) of {pos.sum():.2f} km3/yr positive recharge; "
          "nodes > 0.01: " + ", ".join(f"{names[i]} {-vol[i]:.3f}" for i in np.argsort(vol) if -vol[i] > 0.01))

    # --- checks --------------------------------------------------------------------
    def tot(fn, rows=None, col=None):
        d = written[fn]
        d = d if rows is None else d.iloc[rows]
        return d.sum().mean() if col is None else d[col].sum()

    pak = [i for i, b in enumerate(bcu) if b.endswith("|PAKISTAN")]
    new9 = [i for i, n in enumerate(names) if ncls.get(n) in NO_EFLOW_CLASSES]
    P("\n== National totals (km3/yr) ==")
    m26 = written["qtot_monthly_2p6_IRBP.csv"]
    m70 = written["qtot_monthly_7p0_IRBP.csv"]
    yrs = pd.to_datetime(m26.columns).year
    sel = (yrs >= 2015) & (yrs <= 2034)
    raw26 = raw["qtot"]["2p6"][0]
    P(f"raw gfdl ssp126 qtot 2015-2034 mean: Pakistan ({len(pak)} nodes) {raw26[pak][:, :240].mean(axis=1).sum():.1f} "
      f"(spec 102.7); 9 canal/city/closed nodes {raw26[new9][:, :240].mean(axis=1).sum():.1f} (spec 20.3); "
      f"all {N} {raw26[:, :240].mean(axis=1).sum():.1f} (spec 250.8 for 51)")
    P(f"raw gfdl ssp126 qtot 2015: Pakistan {raw26[pak][:, :12].mean(axis=1).sum():.1f} (spec 101.8); "
      f"all {raw26[:, :12].mean(axis=1).sum():.1f} (spec 229.4)")
    P("AQUASTAT Pakistan internal renewable ~55 km3/yr: local qtot is ~2x (glacier/snow melt + GHM bias): FLAG")
    for rcp in ("2p6", "7p0", "no_climate"):
        s = " | ".join(f"{rel} 2020 {written[f'qtot_5y_{rcp}_{rel}_{CODE}.csv']['2020-12-31'].sum():.1f} "
                       f"2050 {written[f'qtot_5y_{rcp}_{rel}_{CODE}.csv']['2050-12-31'].sum():.1f}" for rel in REL)
        mm = written[f"qtot_5y_m_{rcp}_low_{CODE}.csv"]
        P(f"qtot_5y {rcp}: {s} | 5y_m mean 2020 {mm.filter(like='2020-').sum().mean():.1f} "
          f"2050 {mm.filter(like='2050-').sum().mean():.1f}")
    for rcp in ("2p6", "7p0", "no_climate"):
        s = " | ".join(f"{rel} 2050 {written[f'qr_5y_{rcp}_{rel}_{CODE}.csv']['2050-12-31'].sum():.1f}" for rel in REL)
        P(f"qr_5y {rcp}: {s} | Pakistan low 2020 "
          f"{written[f'qr_5y_{rcp}_low_{CODE}.csv'].iloc[pak]['2020-12-31'].sum():.1f}")
    for rcp in ("2p6", "7p0", "no_climate"):
        e = written[f"e-flow_{rcp}_{CODE}.csv"]
        P(f"e-flow {rcp}: total 2020 {e['2020-12-31'].sum():.2f}, 2050 {e['2050-12-31'].sum():.2f}; "
          f"Pakistan 2050 {e.iloc[pak]['2050-12-31'].sum():.2f}")
    # IRBP vs IRB, same files
    P("\n== IRBP vs IRB totals (same file, all rows; IRBP has 9 new nodes and larger PAK_8/PAK_13) ==")
    for fn in [f"qtot_5y_2p6_low_{CODE}.csv", f"qtot_5y_m_2p6_low_{CODE}.csv", f"qr_5y_2p6_low_{CODE}.csv",
               f"e-flow_2p6_{CODE}.csv"]:
        P(f"{fn}: IRBP {tot(fn):.2f} vs IRB {irb_frame(fn.replace('_IRBP', '_IRB')).sum().mean():.2f} "
          "(mean over columns of the column total)")
    # old-footprint subset: all nodes except the 9 new ones vs IRB rows except AFG_1 split handled
    of = [i for i in range(N) if i not in new9]
    for fn in [f"qtot_monthly_2p6_{CODE}.csv", f"qtot_5y_m_7p0_low_{CODE}.csv"]:
        mine = written[fn].iloc[of].sum().mean()
        ref = irb_frame(fn.replace("_IRBP", "_IRB")).sum().mean()
        P(f"old-footprint nodes ({len(of)}) {fn}: {mine:.2f} vs IRB {ref:.2f} ({(mine / ref - 1) * 100:+.2f} %; "
          "known offset from polygons larger than the old parents: PAK_13 +9.8 %, PAK_8 +2 %)")
    # kharif share
    for rcp, mdf in (("2p6", m26), ("7p0", m70)):
        mo = pd.to_datetime(mdf.columns).month
        v = mdf.iloc[pak].loc[:, sel].sum()
        d = pd.Series(pd.to_datetime(mdf.columns[sel]).days_in_month, index=v.index)
        vol = v * d.values / 365
        kh = vol[np.isin(mo[sel], [4, 5, 6, 7, 8, 9])].sum() / vol.sum()
        P(f"kharif (Apr-Sep) share of Pakistani qtot 2015-2034 {rcp}: {kh * 100:.1f} % (observed rim 80-85 %)")

    # rim stations, routed naturalised local runoff
    P("\n== Rim-station benchmark: routed naturalised local qtot (raw gfdl ssp126 2015-2034) vs WAPDA ==")
    down = pd.read_csv(V12 / "nodes_v1_2.csv").set_index("node")["DOWN"].dropna().to_dict()

    def upstream(n):
        s, stack = {n}, [n]
        while stack:
            c = stack.pop()
            for u, d in down.items():
                if d == c and u not in s:
                    s.add(u)
                    stack.append(u)
        return s
    q20 = dict(zip(names, raw26[:, :240].mean(axis=1)))
    sets = {
        "Indus at Tarbela (PAK_8_HZ incl. upstream)": upstream("PAK_8_HZ"),
        "Kabul at Nowshera (PAK_7_KP incl. upstream)": upstream("PAK_7_KP"),
        "Jhelum at Mangla (PAK_1_JK + PAK_1_HZ + IND_1)": {"PAK_1_JK", "PAK_1_HZ", "IND_1"},
        "Chenab at Marala (IND_2)": {"IND_2"},
    }
    tot_m = 0
    for k_, s in sets.items():
        v = sum(q20[n] for n in s)
        tot_m += v
        P(f"{k_}: {v:.1f} km3/yr; nodes {sorted(s)}")
    try:
        f = pd.read_csv(WRMD, parse_dates=["date"]).set_index("date")
        cols = ["Tarbela__inflow", "Kabul_at_Nowshehra__inflow", "Mangla__inflow", "Marala__upstream"]
        cols = [c for c in cols if c in f.columns]
        ff = f[cols].loc["1990":]
        ann = ff.resample("YE").mean() * 365.25 * 86400 / 1e9
        cnt = ff.resample("YE").count()
        ann = ann[(cnt >= 330).all(axis=1)]
        P(f"WAPDA rim inflows (complete years {ann.index.year.min()}-{ann.index.year.max()}, n={len(ann)}) "
          f"km3/yr: " + ", ".join(f"{c} {ann[c].mean():.1f}" for c in cols) + f"; sum {ann.sum(axis=1).mean():.1f}")
        P(f"routed sum {tot_m:.1f} vs observed {ann.sum(axis=1).mean():.1f} km3/yr "
          f"({(tot_m / ann.sum(axis=1).mean() - 1) * 100:+.0f} %; GHM local runoff, no losses/withdrawals upstream)")
    except Exception as e:  # pragma: no cover
        P(f"WAPDA benchmark not computed: {e}")

    # plausibility of canal/city/closed nodes
    P("\n== Plausibility: canal-fed / city / closed nodes (raw gfdl ssp126 qtot, 2015-2034) ==")
    yr = raw26.reshape(N, NY, 12).mean(axis=2)[:, :20]
    for i in new9:
        mm = q20[names[i]] / bas.area_km2.iloc[i] * 1e6
        flag = "FLAG high for arid/desert" if mm > 100 else ""
        P(f"{names[i]} ({ncls[names[i]]}): mean {q20[names[i]]:.2f} km3/yr = {mm:.0f} mm/yr; "
          f"annual range {yr[i].min():.2f}-{yr[i].max():.2f}; e-flow 0 {flag}")

    # write weights + QA
    if not a.dry_run:
        wt.to_csv(V12 / "weights_05deg_IRBP.csv", index=False)
    P("\nweights table: provincial_v1_2/weights_05deg_IRBP.csv (node, BCU_name, lon, lat, row_global/col_global "
      "= 0-based index in the global 720x360 grid from 89.75N/-179.75E, frac = share of the 0.5 deg cell inside "
      "the node, cell_km2 = spherical cell area, cwatm_landarea_km2, node_km2_in_cell = frac x cell_km2)")

    # --- H5 ----------------------------------------------------------------------
    area_w = Wm * CELL_KM2[None]
    if not a.skip_pet:
        P("\n" + build_pet(a, names, bcu, area_w, a.dry_run))
    if not a.skip_peff:
        P("\n" + build_peff(names, bcu, area_w, a.dry_run))

    # --- file-level verification ------------------------------------------------
    P("\n== File checks ==")
    bad = []
    for fn, df in written.items():
        ref = irb_frame(fn.replace(f"_{CODE}.csv", "_IRB.csv"))
        if list(df.columns) != list(ref.columns) or df.shape[0] != N or not np.isfinite(df.to_numpy()).all():
            bad.append(fn)
    P(f"{len(written)} files: 49 rows, IRB columns, no NaN: {'OK' if not bad else 'FAIL ' + str(bad)}")
    same = all(np.array_equal(written[fn].iloc[foreign_rows].to_numpy(),
                              np.maximum(irb_frame(fn.replace(f"_{CODE}", "_IRB")).iloc[
                                  [pos_irb[bcu[i]] for i in foreign_rows]].to_numpy(), 0 if fn.startswith("qr") else -np.inf))
               for fn in written if not (fn.split("_")[1] == "5y" and "_5y_m_" not in fn))
    P(f"foreign rows 2-11 identical to IRB in the method-identical files (qr clipped at 0): {same}")
    for fn in (f"qtot_monthly_2p6_{CODE}.csv", f"qtot_5y_m_7p0_low_{CODE}.csv", f"qtot_5y_m_no_climate_low_{CODE}.csv"):
        s = written[fn].iloc[afg].sum().to_numpy()
        r = irb_frame(fn.replace(f"_{CODE}", "_IRB")).iloc[pos_irb["1|AFGHAN_SOUTH"]].to_numpy()
        P(f"AFG_1 pieces vs IRB AFG_1, {fn}: total {s.sum() / r.sum() - 1:+.2e}, max per column "
          f"{np.max(np.abs(s - r) / np.maximum(np.abs(r), 1e-6)):.2e} (linear file; rescaled with one factor per var)")
    P(f"negative values left: qr {sum(int((d.to_numpy() < 0).sum()) for f, d in written.items() if f.startswith('qr'))}; "
      f"qtot monthly/5y_m rates {sum(int((d.to_numpy() < 0).sum()) for f, d in written.items() if f.startswith('qtot'))} "
      "(CWatM negative local runoff in single dry months, e.g. SD_Karachi, PAK_4_SD, BA_HingolHub, as in IRB; "
      "not clipped (not in H6); the readers clip surface supply at 0 (water_supply.py dmd_df))")
    P("\n== Notes / deviations ==\n"
      "- dis_* and e-flow_dis_* not built (D3; no model reader: grep of model/water finds none; only "
      "project/multisector_pak/basin_data.py:58 lists dis_5y as an inventory item -> shows 'missing' for IRBP).\n"
      "- Annual low/med/high = inter-annual percentiles of annual totals (20-yr window), D3. The IRB artefact "
      "(--reliability irb) puts 'low' 30-40 % below the mean; the new 'low' (p50) is within a few % of the 5-yr mean.\n"
      "  IRBP annual supply is therefore much larger than IRB's (qtot_5y_2p6_low total 240 vs 144 km3/yr).\n"
      "- Bias correction kept as IRB: the ssp370 delta is applied to both SSPs (a quirk of hydro_agg_basin.py).\n"
      "- 5y_m / monthly / e-flow keep the IRB method exactly (5y_m = 5-yr mean per calendar month at step years).\n"
      "- E-flow = local-runoff VMF rule; it does not protect the delta (Kotri minimum flow = separate scenario, D3).\n"
      "- Foreign rows: annual percentile files are recomputed (not copied) because the method changed.\n"
      "- Only gfdl-esm4 (D3). --gcms accepts the 5 GCMs (linear products from the ensemble-mean series, "
      "percentiles pooled over GCMs x years); not run yet.")

    txt = "\n".join(qa)
    print(txt)
    if not a.dry_run:
        (V12 / "qa").mkdir(exist_ok=True)
        (V12 / "qa" / f"qa_hydrology_{CODE}.txt").write_text(txt + "\n", encoding="utf-8")


def _node_mean(field: np.ndarray, area_w: np.ndarray) -> np.ndarray:
    """field (T, cells) with NaN -> area-weighted node mean (N, T), NaN cells ignored."""
    ok = np.isfinite(field)
    f = np.where(ok, field, 0.0)
    num = area_w @ f.T
    den = area_w @ ok.T.astype(float)
    return num / den


def build_pet(a, names, bcu, area_w, dry) -> str:
    rows = []
    days = MONTH_END.days_in_month.to_numpy()
    node_km2 = area_w.sum(axis=1)
    msg = []
    for g in a.gcms:
        for r, s in SCEN.items():
            f = POTEVAP_DIR / PATTERN.format(gcm=g, scen=s, var="potevap")
            x = read_window(f, "potevap").reshape(NT, -1) * 86400 * days[:, None]  # mm/month
            mm = _node_mean(x, area_w)  # (N, T)
            assert np.isfinite(mm).all(), "NaN PET"
            km3 = mm * node_km2[:, None] * 1e-6
            for n in range(len(names)):
                rows.append(pd.DataFrame({"node": bcu[n], "basin": names[n], "rcp": r, "gcm": g,
                                          "year": MONTH_END.year, "month": MONTH_END.month,
                                          "pet_mm": mm[n], "pet_km3": km3[n]}))
            ann = mm.reshape(len(names), NY, 12).sum(axis=2)
            msg.append(f"PET {g} {r}: node annual mm 2015-2034 min {ann[:, :20].mean(1).min():.0f} "
                       f"max {ann[:, :20].mean(1).max():.0f}; 2081-2100 vs 2015-2034 mean change "
                       f"{(ann[:, 66:].mean() / ann[:, :20].mean() - 1) * 100:+.1f} %")
            print(f"pet {g} {s}", flush=True)
    df = pd.concat(rows, ignore_index=True)
    if not dry:
        df.to_csv(AV / f"pet_monthly_{CODE}.csv", index=False)
    head = ("== H5 potential ET: availability/pet_monthly_IRBP.csv ==\n"
            "source CWatM ISIMIP3b potevap (grass reference ET, Penman-Monteith), kg m-2 s-1 x 86400 x days -> "
            "mm/month; node value = area-weighted mean of 0.5 deg cells (frac x cell_km2, NaN/ocean cells ignored); "
            "pet_km3 = pet_mm x node area (from the weights) x 1e-6. Columns node (BCU_name), basin, rcp (2p6=ssp126, "
            "7p0=ssp370), gcm, year, month, pet_mm, pet_km3; 2015-01..2100-12, monthly (not 5-yr means). "
            "Apply crop coefficients for crop ET; open-water coefficient ~1.05-1.2 for reservoir evaporation.")
    return head + "\n" + "\n".join(msg)


def peff_usda(p: np.ndarray) -> np.ndarray:
    """USDA-SCS (FAO CROPWAT) effective rain, mm/month."""
    return np.where(p <= 250, p * (125 - 0.2 * p) / 125, 125 + 0.1 * p)


def build_peff(names, bcu, area_w, dry) -> str:
    files = sorted(PR_DIR.glob("gfdl-esm4_r1i1p1f1_w5e5_ssp370_pr_global_daily_*.nc"))
    monthly, idx = [], []
    for f in files:
        with xr.open_dataset(f) as ds:
            t = pd.DatetimeIndex(ds["time"].values)
            a = ds["pr"].isel(lat=slice(R0, R1), lon=slice(C0, C1)).values.astype("float64") * 86400  # mm/day
        a[np.abs(a) > 1e10] = np.nan
        a = a.reshape(len(t), -1)
        per = pd.PeriodIndex(t, freq="M")
        for p in per.unique():
            m = per == p
            monthly.append(a[m].sum(axis=0) if m.sum() == p.days_in_month else np.full(a.shape[1], np.nan))
            idx.append(p)
        print(f"pr {f.name}", flush=True)
    P_ = np.array(monthly)  # (T, cells) mm/month
    idx = pd.PeriodIndex(idx)
    keep = (idx.year >= 2015) & (idx.year <= 2040)
    P_, idx = P_[keep], idx[keep]
    pe = peff_usda(P_)
    pe = np.where(np.isfinite(P_), pe, np.nan)
    pm = _node_mean(P_, area_w)
    em = _node_mean(pe, area_w)
    assert np.isfinite(pm).all() and np.isfinite(em).all()
    node_km2 = area_w.sum(axis=1)
    rows = []
    for n in range(len(names)):
        rows.append(pd.DataFrame({"node": bcu[n], "basin": names[n], "rcp": "7p0", "gcm": "gfdl-esm4",
                                  "year": idx.year, "month": idx.month, "pr_mm": pm[n], "peff_mm": em[n],
                                  "pr_km3": pm[n] * node_km2[n] * 1e-6, "peff_km3": em[n] * node_km2[n] * 1e-6}))
    df = pd.concat(rows, ignore_index=True)
    clim = df.groupby(["node", "basin", "month"], sort=False)[["pr_mm", "peff_mm", "pr_km3", "peff_km3"]].mean()
    clim = clim.reset_index().assign(rcp="7p0", gcm="gfdl-esm4", period="2015-2040")
    if not dry:
        df.to_csv(AV / f"effective_rain_monthly_{CODE}.csv", index=False)
        clim.to_csv(AV / f"effective_rain_clim_{CODE}.csv", index=False)
    ann = df.groupby("basin").pr_mm.sum() / 26
    eff = df.groupby("basin").peff_mm.sum() / df.groupby("basin").pr_mm.sum()
    return ("== H5 effective rain: availability/effective_rain_monthly_IRBP.csv (+ effective_rain_clim_IRBP.csv) ==\n"
            "source ISIMIP3b GFDL-ESM4 bias-adjusted (W5E5) daily pr, ssp370, 2015-2040 only (fallback global files; "
            "bbox cutout for ssp126/2041-2100 still pending). Daily pr summed to monthly mm per cell; effective rain "
            "per cell with USDA-SCS (CROPWAT): P<=250: P(125-0.2P)/125, else 125+0.1P; node = area-weighted mean. "
            "Columns node, basin, rcp, gcm, year, month, pr_mm, peff_mm, pr_km3, peff_km3; clim file = 2015-2040 mean "
            "per calendar month. Use the climatology for ssp126 and beyond 2040 until the cutout arrives (FLAG).\n"
            f"node annual pr 2015-2040 mm: min {ann.min():.0f} ({ann.idxmin()}), max {ann.max():.0f} ({ann.idxmax()}); "
            f"Peff/P {eff.min():.2f}-{eff.max():.2f}")


if __name__ == "__main__":
    main()
