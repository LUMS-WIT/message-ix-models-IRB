"""Zonal statistics of crop / land grids on the IRBP (provincial v1.2) nodes.

Step 1 of 2 of the IRBP crop build (spec ``provincial_v1_1/data_plan/03_crops_land.md``);
step 2 is :mod:`build_crop_data_IRBP`, which turns this table into the model CSVs.

Run in the geospatial env (GDAL, rasterio, geopandas, xarray)::

    conda run -n irbp-geo python build_crop_zonal_IRBP.py [--out PATH] [--skip-lgrip]

Zones
-----
* the 49 IRBP nodes (key ``BCU_name`` from ``basins_by_region_simpl_IRBP.csv``,
  polygons ``provincial_v1_2/nodes_v1_2.gpkg``);
* ``__PAKISTAN``: the Pakistan country boundary (same file as the IRB SPAM build);
* ``OLD:<PID>``: the 24 old IRB basin polygons (``network/raw/Indus_bcu.shp``), used for
  IRB-parity checks where the method is identical (GAEZ cultivated land, SPAM area).

Method
------
All grids are read on the global 5' grid (bbox 60-83 E, 23-38 N). Polygons are rasterized at
10x supersampling, giving each 5' cell an area fraction per zone (partial cells count by area).

* Extensive quantities (areas, production) are area-fraction weighted SUMS.
* Intensive quantities (potential yield, water deficit, kc*ET0-Peff) are weighted MEANS, the
  weight being fraction x SPAM2020 harvested area of the crop bucket and technology (fallback:
  fraction x GAEZ cultivated share, then fraction alone).

Sources (variable names in the output table)
--------------------------------------------
* ``spam2020/H``: SPAM2020 v2r2 harvested area, ha, per SPAM code, tech I / R.
* ``spam2010/H``, ``spam2010/P``: SPAM2010 v2r0 harvested area (ha) and production (t), I / R,
  read directly from the zip archives (``/vsizip/``).
* ``gaez3/cult``, ``gaez3/irrcult``, ``gaez3/rfcult``: GAEZ v3 land cover 2000, cultivated land, ha.
* ``gmia/aei``: GMIA v5 area equipped for irrigation, ha.
* ``gaez3/potyld``: GAEZ v3 agro-climatic potential yield 1961-90, kg DW/ha, irr / rain, 6 crops.
* ``gaez4/wdc``: GAEZ v4 net irrigation requirement under irrigation (``wdcHi``), mm per crop
  cycle, current cropland, 1981-2010 (wheat, cotton, sugarcane, alfalfa, white potato).
* ``clim/et0``, ``clim/p``, ``clim/peff``: monthly mm, CWatM potevap (grass reference ET) and
  ISIMIP3b GFDL-ESM4 pr, ssp370, mean 2015-2024; Peff by the USDA-SCS monthly formula.
  ``clim/net_req``: monthly max(0, ccf_m x ET0_m - Peff_m), mm, per model crop, with ccf from
  ``crop_tech_data_IRB.csv`` (the same coefficients the model uses).
  Same source and USDA-SCS formula as the hydrology agent's pet_monthly / effective_rain files (H5); kept on the grid for irrigated-area weighting.
* ``lgrip30/{water,noncrop,irr,rf}``: LGRIP30 2015 class areas, ha (30 m decimated 9x, nearest).
* ``cell/area``: zone area, ha.

Output: long table ``zone, source, variable, crop, tech, month, value, unit``.
"""

from __future__ import annotations

import argparse
import glob
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import xarray as xr
from affine import Affine
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_origin
from rasterio.windows import Window

HERE = Path(__file__).resolve().parent
PKG = HERE.parents[3]
sys.path.insert(0, str(HERE))
from build_spam2020_crop_harvested_area_IRB import PROJECT_CROP_CROSSWALK  # noqa: E402

DATA = PKG / "data" / "water"
NODES_GPKG = DATA / "delineation" / "provincial_v1_2" / "nodes_v1_2.gpkg"
BASINS_CSV = DATA / "delineation" / "basins_by_region_simpl_IRBP.csv"
OLD_SHP = DATA / "network" / "raw" / "Indus_bcu.shp"
PAK_BDY = Path(r"C:/Users/IST/Documents/WIT-WORK/NEST-Pakistan/NEST_IRB/data/pakistan_country_boundary.geojson")
SPAM20 = Path(r"C:/Users/IST/Documents/Faraz Data/spam2020V2r2_global_harvested_area")
RAW = Path(r"C:/Users/IST/Documents/WIT-WORK/raw_data/IRBP")
SPAM10 = RAW / "spam2010"
GAEZ4 = RAW / "gaez_v4" / "res05" / "CRUTS32" / "Hist" / "8110H"
POTEVAP = RAW / "isimip3b_potevap" / "cwatm_gfdl-esm4_w5e5_ssp370_2015soc-from-histsoc_default_potevap_global_monthly_2015_2100.nc"
PR_DIR = RAW / "isimip3b_climate" / "fallback_global_pr_ssp370"
NI = Path(r"C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/Input")
GAEZ3 = NI / "land_maps_crop_yields"
GMIA = NI / "FAO_global_map_irrigated_areas_v5" / "gmia_v5_aei_pct.asc"
LGRIP = Path(r"C:/Users/IST/Downloads/LGRIP30_001-20260929_051328")
CROP_TECH = DATA / "crops" / "crop_tech_data_IRB.csv"
DEFAULT_OUT = DATA / "crops" / "raw" / "crop_zonal_IRBP.csv"

RES = 1 / 12
W0, N0, E0, S0 = 60.0, 38.0, 83.0, 23.0
NC, NR = int(round((E0 - W0) / RES)), int(round((N0 - S0) / RES))
COL0, ROW0 = int(round((W0 + 180) / RES)), int(round((90 - N0) / RES))
SUPER = 10
DAYS = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])

#: SPAM2010 codes absent from the 2020 crosswalk, mapped to the 9 model crops.
SPAM10_EXTRA = {"SMIL": "maize", "ACOF": "fruit"}
CODE2CROP = {c: k for k, v in PROJECT_CROP_CROSSWALK.items() for c in v} | SPAM10_EXTRA

#: GAEZ v3 potential-yield folders (6 crops) -> model crop.
GAEZ3_YLD = {"cott": "cotton", "puls": "pulses", "ricw": "rice", "sorg": "fodder", "sugc": "sugarcane", "whea": "wheat"}
#: GAEZ v4 water-deficit crops -> model crop bucket used as weight.
GAEZ4_WD = {"whe": "wheat", "cot": "cotton", "suc": "sugarcane", "alf": "fodder", "wpo": "vegetables"}

rows: list[dict] = []


def emit(zones, values, source, variable, crop="", tech="", month=0, unit=""):
    for z, v in zip(zones, values):
        rows.append(dict(zone=z, source=source, variable=variable, crop=crop, tech=tech, month=month,
                         value=float(v), unit=unit))


def read5(path: str) -> np.ndarray:
    """Window of a global 5' raster, invalid -> 0."""
    with rasterio.open(path) as r:
        assert abs(r.res[0] - RES) < 1e-6, path
        c0 = int(round((W0 - r.bounds.left) / RES))
        r0 = int(round((r.bounds.top - N0) / RES))
        a = r.read(1, window=Window(c0, r0, NC, NR), boundless=True, fill_value=0).astype("float64")
        nd = r.nodata
    a[~np.isfinite(a)] = 0
    if nd is not None:
        a[a == nd] = 0
    a[(a < 0) | (a > 1e30)] = 0
    return a


def zone_fractions():
    """(names, Z[n_zone, NR, NC]) area fractions."""
    tf = from_origin(W0, N0, RES / SUPER, RES / SUPER)

    def frac(geoms):
        m = rasterize([(g, 1) for g in geoms], out_shape=(NR * SUPER, NC * SUPER), transform=tf, fill=0,
                      dtype="uint8")
        return m.reshape(NR, SUPER, NC, SUPER).mean(axis=(1, 3))

    basins = pd.read_csv(BASINS_CSV)
    key = dict(zip(basins["BASIN"], basins["BCU_name"]))
    g = gpd.read_file(NODES_GPKG).to_crs(4326)
    assert set(g["node"]) == set(key), "node set mismatch gpkg vs basins csv"
    names, Z = [], []
    for n in basins["BASIN"]:
        geom = g.loc[g["node"] == n, "geometry"]
        names.append(key[n]); Z.append(frac(list(geom)))
    pak = gpd.read_file(PAK_BDY).to_crs(4326)
    names.append("__PAKISTAN"); Z.append(frac(list(pak.geometry)))
    old = gpd.read_file(OLD_SHP).to_crs(4326)
    for pid, geom in zip(old["PID"], old.geometry):
        names.append(f"OLD:{pid}"); Z.append(frac([geom]))
    return names, np.stack(Z)


def cell_ha() -> np.ndarray:
    lat = N0 - RES * (np.arange(NR) + 0.5)
    R = 6371.0072
    km2 = R ** 2 * np.radians(RES) * (np.sin(np.radians(lat + RES / 2)) - np.sin(np.radians(lat - RES / 2)))
    return np.repeat((km2 * 100)[:, None], NC, axis=1)


def climate_5min():
    """Monthly ET0, P (mm, 12 x NR x NC) on the 5' grid (0.5 deg values repeated), mean 2015-2024."""
    ds = xr.open_dataset(POTEVAP, decode_times=False)
    sub = ds["potevap"].sel(lat=slice(N0, S0), lon=slice(W0, E0)).isel(time=slice(0, 120)).values  # 2015-2024
    et0 = sub.reshape(10, 12, *sub.shape[1:]).mean(axis=0) * 86400 * DAYS[:, None, None]  # mm/month
    lat_h = ds["lat"].sel(lat=slice(N0, S0)).values
    ds.close()
    # precipitation, daily -> monthly sums -> 2015-2024 mean
    mon = np.zeros((12,) + et0.shape[1:])
    nyr = 0
    for f in sorted(glob.glob(str(PR_DIR / "*_pr_global_daily_20*.nc"))):
        d = xr.open_dataset(f, decode_times=xr.coders.CFDatetimeCoder(use_cftime=True))
        p = d["pr"].sel(lat=slice(N0, S0), lon=slice(W0, E0))
        p = p.sel(time=p["time.year"] <= 2024)
        if p.sizes["time"] == 0:
            d.close(); continue
        ym = (p["time.year"] * 100 + p["time.month"]).rename("ym")
        ms = (p * 86400).groupby(ym).sum("time")
        for key, arr in zip(ms["ym"].values, ms.values):
            mon[int(key) % 100 - 1] += arr
        nyr += len(set(int(k) // 100 for k in ms["ym"].values))
        d.close()
    assert nyr == 10, f"expected 10 years of pr 2015-2024, got {nyr}"
    pr = mon / nyr
    assert abs(lat_h[0] - (N0 - 0.25)) < 1e-6
    rep = lambda a: np.repeat(np.repeat(a, 6, axis=-2), 6, axis=-1)  # noqa: E731  0.5 deg -> 5'
    et0_5, pr_5 = rep(et0), rep(pr)
    assert et0_5.shape[1:] == (NR, NC), et0_5.shape
    return et0_5, pr_5


def peff_usda(p: np.ndarray) -> np.ndarray:
    """USDA-SCS effective rainfall (monthly mm), as in FAO CROPWAT."""
    return np.where(p <= 250, p * (125 - 0.2 * p) / 125, 125 + 0.1 * p)


def lgrip_pass(names, skip: bool):
    if skip:
        return
    basins = pd.read_csv(BASINS_CSV)
    key = dict(zip(basins["BASIN"], basins["BCU_name"]))
    g = gpd.read_file(NODES_GPKG).to_crs(4326)
    labels = [key[n] for n in g["node"]]
    pak = gpd.read_file(PAK_BDY).to_crs(4326)
    shapes = [(geo, i + 1) for i, geo in enumerate(g.geometry)]
    tiles = sorted(glob.glob(str(LGRIP / "LGRIP30_2015_N[23]0E[678]0_*.tif")))
    assert len(tiles) == 6, tiles
    F = 9
    acc = np.zeros((len(g) + 1, 4)); accp = np.zeros(4)
    for t in tiles:
        with rasterio.open(t) as r:
            h, w = r.height // F, r.width // F
            a = r.read(1, out_shape=(h, w), resampling=Resampling.nearest)
            tf = r.transform * Affine.scale(r.width / w, r.height / h)
        lab = rasterize(shapes, out_shape=(h, w), transform=tf, fill=0, dtype="int32")
        pm = rasterize([(geo, 1) for geo in pak.geometry], out_shape=(h, w), transform=tf, fill=0, dtype="uint8")
        lat = tf.f + tf.e * (np.arange(h) + 0.5)
        pxa = (abs(tf.a) * 111.32 * np.cos(np.radians(lat))) * (abs(tf.e) * 110.574) * 100  # ha
        A = np.repeat(pxa[:, None], w, axis=1)
        for c in range(4):
            m = a == c
            acc[:, c] += np.bincount(lab[m], weights=A[m], minlength=len(g) + 1)
            accp[c] += A[m & (pm == 1)].sum()
        print("lgrip", Path(t).name, "done", flush=True)
    for c, nm in enumerate(["water", "noncrop", "irr", "rf"]):
        emit(labels, acc[1:, c], "lgrip30", nm, unit="ha")
        emit(["__PAKISTAN"], [accp[c]], "lgrip30", nm, unit="ha")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--skip-lgrip", action="store_true")
    args = ap.parse_args()

    names, Z = zone_fractions()
    A = cell_ha()
    zsum = lambda a: (Z * a[None]).sum(axis=(1, 2))  # noqa: E731
    emit(names, zsum(A), "cell", "area", unit="ha")
    print("zones", len(names), flush=True)

    # --- SPAM2020 harvested area
    spam20 = {}
    for f in sorted(SPAM20.glob("spam2020_V2r2_global_H_*_[IR].tif")):
        code, tech = f.stem.split("_")[-2:]
        a = read5(str(f)); spam20[(code, tech)] = a
        emit(names, zsum(a), "spam2020", "H", crop=code, tech=tech, unit="ha")
    bucket = {}
    for (code, tech), a in spam20.items():
        k = (CODE2CROP.get(code, "other"), tech)
        bucket[k] = bucket.get(k, 0) + a
    print("spam2020 done", len(spam20), flush=True)

    # --- SPAM2010 harvested area and production, from the zips
    for var, zipname in [("H", "spam2010v2r0_global_harv_area.geotiff.zip"),
                         ("P", "spam2010v2r0_global_prod.geotiff.zip")]:
        zp = SPAM10 / zipname
        import zipfile
        members = [m for m in zipfile.ZipFile(zp).namelist() if m.endswith(("_I.tif", "_R.tif"))]
        for m in members:
            code, tech = Path(m).stem.split("_")[-2:]
            a = read5(f"/vsizip/{zp.as_posix()}/{m}")
            emit(names, zsum(a), "spam2010", var, crop=code, tech=tech, unit="ha" if var == "H" else "t")
        print("spam2010", var, len(members), flush=True)

    # --- GAEZ v3 land cover, GMIA
    for k, p in {"cult": "lrlcofaocrp00_all_cultivated/lr_lco_faocrp00.tif",
                 "irrcult": "lrlcofaoirr00_irrigated_cultivated land/*.tif",
                 "rfcult": "lrlcofaocrf00_rain_fed_cultivated_land/*.tif"}.items():
        a = read5(glob.glob(str(GAEZ3 / p))[0])
        if k == "cult":
            cult = a / 100
        emit(names, zsum(a / 100 * A), "gaez3", k, unit="ha")
    emit(names, zsum(read5(str(GMIA)) / 100 * A), "gmia", "aei", unit="ha")

    def wmean(x, w_list):
        """Weighted mean per zone with fallback weights."""
        out = np.full(len(names), np.nan)
        valid = np.isfinite(x)
        x = np.where(valid, x, 0.0)
        for w in w_list:
            w = w * valid  # ocean / no-data cells (e.g. CWatM potevap) carry no weight
            num = (Z * (w * x)[None]).sum(axis=(1, 2)); den = (Z * w[None]).sum(axis=(1, 2))
            ok = np.isnan(out) & (den > 0)
            out[ok] = num[ok] / den[ok]
        return out

    ones = np.ones((NR, NC))
    # --- GAEZ v3 potential yields (kg DW/ha)
    for code, crop in GAEZ3_YLD.items():
        for tech, sub, t2 in [("I", "000a", "irr"), ("R", "150b", "rain")]:
            f = glob.glob(str(GAEZ3 / "YIELD" / f"res02crav6190i{code}{sub}yld_{t2}_*" / "*.tif"))[0]
            a = read5(f)
            valid = (a > 0).astype(float)
            emit(names, wmean(a, [bucket.get((crop, tech), 0) * valid, cult * valid, valid]), "gaez3", "potyld",
                 crop=crop, tech=tech, unit="kg DW/ha")

    # --- GAEZ v4 net irrigation requirement under irrigation (mm / crop cycle)
    for code, crop in GAEZ4_WD.items():
        a = read5(str(GAEZ4 / f"wdcHi_{code}.tif"))
        valid = (a > 0).astype(float)
        emit(names, wmean(a, [bucket.get((crop, "I"), 0) * valid, cult * valid, valid]), "gaez4", "wdc",
             crop=crop, tech="I", unit="mm/cycle")
    print("gaez done", flush=True)

    # --- climate: ET0, P, Peff, net requirement per model crop and month
    et0, pr = climate_5min()
    peff = peff_usda(pr)
    ccf = pd.read_csv(CROP_TECH)
    ccf = ccf[ccf["par"] == "crop_coef"].assign(month=lambda d: d["time"].astype(int))
    allI = sum(v for (c, t), v in bucket.items() if t == "I")
    for m in range(12):
        for var, arr in [("et0", et0[m]), ("p", pr[m]), ("peff", peff[m])]:
            emit(names, wmean(arr, [allI, cult, ones]), "clim", var, month=m + 1, unit="mm/month")
    for crop in sorted(ccf["crop"].unique()):
        kc = ccf[ccf["crop"] == crop].set_index("month")["value"]
        w = [bucket.get((crop, "I"), 0), allI, cult, ones]
        for m in range(12):
            req = np.maximum(0.0, float(kc.get(m + 1, 0)) * et0[m] - peff[m])
            emit(names, wmean(req, w), "clim", "net_req", crop=crop, tech="I", month=m + 1, unit="mm/month")
    print("climate done", flush=True)

    lgrip_pass(names, args.skip_lgrip)

    out = pd.DataFrame(rows)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.out, index=False)
    print("wrote", args.out, len(out))


if __name__ == "__main__":
    main()
