"""Zonal statistics for the IRBP irrigation floor (run in the irbp-geo env).

Step 1 of build_irrigation_withdrawals_IRBP.py (file build_irrigation_zonal_IRBP.py). Writes one table, one row per v1.2
node, to ``--out``:

- ``cw_km3`` / ``gw_km3``: Cheema et al. (2014) canal water / groundwater irrigation
  rasters (``IRR_cw.img`` / ``IRR_gw.img``, mm/yr, 1 km, EPSG:32642) summed on the node
  (negative gw cells = net recharge cells, clipped to 0).
- ``lgrip_irr_km2``: LGRIP30 2015 irrigated cropland (class 2) on the node (30 m tiles
  read with 10x nearest decimation, ~300 m; area by latitude).
- ``lgrip_irr_in_cheema_km2``: the part of it inside the Cheema extent (cells where
  IRR_cw has data or IRR_gw != 0).
- ``wada_gwab_mcm`` / ``wada_depl_mcm``: Wada et al. PCR-GLOBWB groundwater abstraction /
  depletion, 30', 2001-2010 mean (MCM/yr), split to nodes by area fraction (0.01 deg).

Usage::

    conda run -n irbp-geo python build_irrigation_zonal_IRBP.py --nodes <nodes_v1_2.gpkg>
        --cheema-dir <indus_model/input> --lgrip-dir <LGRIP30 tiles dir>
        --wada-dir <Wada_groundwater_abstraction> --out <csv>
"""

import argparse
import glob
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import xarray as xr
from affine import Affine
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize


def cheema(g, cheema_dir):
    out, masks = {}, {}
    for f, k in [("IRR_cw.img", "cw"), ("IRR_gw.img", "gw")]:
        r = rasterio.open(Path(cheema_dir) / f)
        a = r.read(1, masked=True)
        valid = ~np.ma.getmaskarray(a)
        a = a.filled(0).astype(float)
        a[~np.isfinite(a)] = 0
        valid &= np.isfinite(a) & (np.abs(a) < 1e20)
        if k == "gw":
            valid &= a != 0
        a[a < 0] = 0
        gg = g.to_crs(r.crs)
        z = rasterize(((geom, i) for geom, i in zip(gg.geometry, gg.nid)), out_shape=a.shape,
                      transform=r.transform, fill=0, dtype="int32")
        vol = a * 1e-3 * abs(r.res[0] * r.res[1]) / 1e9  # mm/yr -> km3/yr
        s = np.bincount(z.ravel(), weights=vol.ravel(), minlength=len(g) + 1)
        out[k] = s[1:]
        out[k + "_outside_nodes"] = s[0]
        masks[k] = (valid, r.transform, a.shape)
    return out, masks


def in_extent(masks, x, y):
    ok = np.zeros(len(x), bool)
    for valid, tr, shape in masks.values():
        col, row = ~tr * (x, y)
        col = np.floor(col).astype(int)
        row = np.floor(row).astype(int)
        inside = (row >= 0) & (row < shape[0]) & (col >= 0) & (col < shape[1])
        hit = np.zeros(len(x), bool)
        hit[inside] = valid[row[inside], col[inside]]
        ok |= hit
    return ok


def lgrip(g, lgrip_dir, masks, D=10):
    n = len(g) + 1
    irr = np.zeros(n)
    irr_in = np.zeros(n)
    tiles = []
    for t in ["N20E60", "N20E70", "N30E60", "N30E70"]:
        tiles += glob.glob(str(Path(lgrip_dir) / f"LGRIP30_2015_{t}_*.tif"))
    to_utm = Transformer.from_crs(4326, 32642, always_xy=True)
    for path in tiles:
        r = rasterio.open(path)
        h, w = r.height // D, r.width // D
        a = r.read(1, out_shape=(h, w), resampling=Resampling.nearest)
        tr = r.transform * Affine.scale(r.width / w, r.height / h)
        z = rasterize(((geom, i) for geom, i in zip(g.geometry, g.nid)), out_shape=(h, w),
                      transform=tr, fill=0, dtype="int32")
        lat = tr.f + tr.e * (np.arange(h) + 0.5)
        pa = (abs(tr.a) * 111.32 * np.cos(np.radians(lat))) * (abs(tr.e) * 110.57)  # km2
        rows, cols = np.nonzero((a == 2) & (z > 0))
        area = pa[rows]
        ids = z[rows, cols]
        irr += np.bincount(ids, weights=area, minlength=n)
        lon = tr.c + tr.a * (cols + 0.5)
        la = tr.f + tr.e * (rows + 0.5)
        x, y = to_utm.transform(lon, la)
        ok = in_extent(masks, np.asarray(x), np.asarray(y))
        irr_in += np.bincount(ids[ok], weights=area[ok], minlength=n)
        print(Path(path).name, "irrigated cells in nodes", len(rows))
    return irr[1:], irr_in[1:]


def wada(g, wada_dir):
    res = 0.01
    lon0, lon1, lat0, lat1 = 60.0, 82.0, 23.0, 38.0
    w, h = int(round((lon1 - lon0) / res)), int(round((lat1 - lat0) / res))
    tr = Affine(res, 0, lon0, 0, -res, lat1)
    z = rasterize(((geom, i) for geom, i in zip(g.geometry, g.nid)), out_shape=(h, w),
                  transform=tr, fill=0, dtype="int32")
    k = 50  # 0.5 deg / 0.01
    H, W = h // k, w // k
    # fraction of each 0.5 deg cell in each node
    frac = np.zeros((len(g) + 1, H, W))
    zz = z.reshape(H, k, W, k)
    for i in range(1, len(g) + 1):
        frac[i] = (zz == i).sum(axis=(1, 3)) / (k * k)
    out = {}
    for f, var, key in [
        ("waterdemand_30min_groundwaterabstraction_million_m3_month.nc", "gwab", "wada_gwab_mcm"),
        ("waterdemand_30min_groundwaterdepletion_month_1960-2010_new.nc", "anrg", "wada_depl_mcm"),
    ]:
        d = xr.open_dataset(Path(wada_dir) / f, decode_times=False)[var]
        d = d.isel(time=slice(-120, None))  # 2001-2010, monthly
        d = d.sel(latitude=slice(lat1, lat0), longitude=slice(lon0, lon1))
        ann = (d.sum("time") / 10.0).values  # MCM/yr
        ann = np.nan_to_num(ann)
        assert ann.shape == (H, W), ann.shape
        out[key] = (frac[1:] * ann[None]).sum(axis=(1, 2))
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--nodes", required=True)
    p.add_argument("--cheema-dir", required=True)
    p.add_argument("--lgrip-dir", required=True)
    p.add_argument("--wada-dir", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    g = gpd.read_file(a.nodes).to_crs(4326)
    g["nid"] = np.arange(1, len(g) + 1)
    ch, masks = cheema(g, a.cheema_dir)
    print("Cheema outside nodes km3: cw %.2f gw %.2f" % (ch["cw_outside_nodes"], ch["gw_outside_nodes"]))
    irr, irr_in = lgrip(g, a.lgrip_dir, masks)
    wd = wada(g, a.wada_dir)
    df = pd.DataFrame({
        "node": g["node"], "province": g["province"], "parent": g["parent"],
        "node_class": g["node_class"], "cw_km3": ch["cw"], "gw_km3": ch["gw"],
        "lgrip_irr_km2": irr, "lgrip_irr_in_cheema_km2": irr_in,
        "wada_gwab_mcm": wd["wada_gwab_mcm"], "wada_depl_mcm": wd["wada_depl_mcm"],
    })
    df.to_csv(a.out, index=False)
    print(df.round(3).to_string())


if __name__ == "__main__":
    main()
