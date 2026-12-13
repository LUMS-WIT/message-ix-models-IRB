"""Node population table for the provincial IRBP nodes (v1.2, 49 nodes).

Single source of node population (ruling H4): total, urban and rural persons
per node, SSP1-5, 2010-2100 in 5-year steps.

Method (spec 05 section 4, decision D5)
---------------------------------------
Pakistani nodes (37)
  1. District SSP population (``Pakistan_district_population_all_SSP.csv``,
     126 districts, 2025-2100) x node-district weights. The weight of a node in
     a district is the share of the district's **gridded population** (GHS-POP
     R2023A E2025, 30") that lies in the node (cell-centre rasterisation of the
     2019 geoBoundaries ADM2 polygons and ``nodes_v1_2.gpkg``). This replaces
     the uniform-density area weights of ``node_district_v1_2.csv``.
     District cells that fall in a foreign node polygon (border mismatch) are
     given to the Pakistani node holding most of that district's population.
     Districts with no gridded population fall back to the area weights.
  2. The node sum is rescaled each year to the national file
     (``crops/Pakistan_country_population_all_SSP.csv``; 248.49 M in 2025).
  3. 2010, 2015, 2020: back-cast with each node's 2025-2030 SSP2 growth rate,
     rescaled to the SSP v3 Historical Reference national total (IIASA-WiC
     POP 2023: 192.3 / 209.7 / 225.1 M). Common to all SSPs.
  4. Urban share: GHS-SMOD R2023A V2-0 E2025 class 30 (urban centre; option
     --smod-min 21 for all urban classes 21-30, which give 87 % urban in 2025
     and need a -2.6 logit shift that compresses Karachi to 0.93) gives the
     urban share of the gridded population of each node. A logit shift c(y),
     common to all Pakistani nodes, calibrates the national urban share to
     SSP v3 ``Population|Urban [Share]`` (CDM Urbanization 2024, "SSPx - Review
     Phase 3"; Historical Reference for 2010-2020). The shift keeps the
     ranking of the nodes and keeps shares inside (0, 1).

Foreign nodes (12)
  Gridded population (GHS-POP E2025) of the node polygon minus Pakistan,
  grown with the country SSP v3 population (2025 = 1). Urban share from
  GHS-SMOD, moved with the change of the country's SSP urban-share logit
  since 2025 (rebuild, decision D5).

Outputs
-------
- ``data/water/demands/node_population_IRBP.csv``: node, BCU_name, region,
  ssp, year, total, urban, rural (persons).
- ``delineation/provincial_v1_2/qa/node_district_popweights_IRBP.csv``:
  node x district weights (gridded and area), GHS urban population and a
  coastal flag (used by ``build_demands_IRBP.py`` for desalination).

Run in the ``irbp-geo`` env::

    conda run -n irbp-geo python build_node_population_IRBP.py
"""

from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from rasterio.merge import merge

PKG = Path(__file__).resolve().parents[4]
WATER = PKG / "data" / "water"
V12 = WATER / "delineation" / "provincial_v1_2"
RAW = Path("C:/Users/IST/Documents/WIT-WORK/raw_data/IRBP")
POPDIR = Path.home() / "Downloads" / "Population_data"

YEARS = list(range(2010, 2101, 5))
HIST_YEARS = [2010, 2015, 2020]
SSPS = ["SSP1", "SSP2", "SSP3", "SSP4", "SSP5"]
COUNTRY_ISO = {"AFGHAN_NORTH": "AFG", "AFGHAN_SOUTH": "AFG", "CHINA": "CHN",
               "INDIA_WEST": "IND", "INDIA_EAST": "IND"}
# coastal districts (2019 geoBoundaries names): desalination allocation key
COASTAL_DISTRICTS = ["Karachi", "Thatta", "Badin", "Lasbela", "Gwadar"]
BBOX = (60.0, 23.0, 82.5, 38.5)


def mosaic(folder: Path, product: str, epoch: int):
    zips = sorted(folder.glob(f"GHS_{product}_E{epoch}_*.zip"))
    srcs = []
    for z in zips:
        tif = [n for n in zipfile.ZipFile(z).namelist() if n.endswith(".tif")][0]
        srcs.append(rasterio.open(f"/vsizip/{z.as_posix()}/{tif}"))
    arr, tr = merge(srcs, bounds=BBOX)
    nod = srcs[0].nodata
    for s in srcs:
        s.close()
    a = arr[0].astype("float64")
    if nod is not None:
        a[arr[0] == nod] = np.nan
    return a, tr


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def expit(x):
    return 1 / (1 + np.exp(-x))


def solve_shift(pop, u, target):
    """c such that sum(pop * expit(logit(u) + c)) / sum(pop) = target."""
    lo, hi = -15.0, 15.0
    lu = logit(u)
    for _ in range(100):
        c = (lo + hi) / 2
        s = (pop * expit(lu + c)).sum() / pop.sum()
        lo, hi = (c, hi) if s < target else (lo, c)
    return (lo + hi) / 2


def ssp_series(ext, iso, variable, model, scen):
    s = ext[(ext.iso3 == iso) & (ext.variable == variable) & (ext.model == model)]
    hist = s[s.scenario == "Historical Reference"].set_index("year").value
    fut = s[s.scenario == scen].set_index("year").value
    return fut.combine_first(hist).sort_index()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--nodes", default=V12 / "nodes_v1_2.gpkg", type=Path)
    ap.add_argument("--districts", type=Path,
                    default=WATER / "delineation/raw/geoboundaries/geoBoundaries-PAK-ADM2_simplified.geojson")
    ap.add_argument("--district-pop", type=Path, default=POPDIR / "Pakistan_district_population_all_SSP.csv")
    ap.add_argument("--national-pop", type=Path, default=WATER / "crops/Pakistan_country_population_all_SSP.csv")
    ap.add_argument("--ssp-extract", type=Path, default=RAW / "ssp_database/pakistan_ssp_extract.csv")
    ap.add_argument("--ghs-pop", type=Path, default=RAW / "ghs_pop/tiles")
    ap.add_argument("--ghs-smod", type=Path, default=RAW / "ghs_smod/tiles")
    ap.add_argument("--epoch", type=int, default=2025)
    ap.add_argument("--smod-min", type=int, default=30,
                    help="lowest GHS-SMOD class counted as urban key (30 = urban centre; 21 = all urban classes)")
    ap.add_argument("--anchor", choices=["country", "district"], default="country")
    ap.add_argument("--out", type=Path, default=WATER / "demands/node_population_IRBP.csv")
    ap.add_argument("--weights-out", type=Path, default=V12 / "qa/node_district_popweights_IRBP.csv")
    a = ap.parse_args(argv)

    keys = pd.read_csv(WATER / "delineation/basins_by_region_simpl_IRBP.csv")
    node2bcu = dict(zip(keys.BASIN, keys.BCU_name))
    node2reg = dict(zip(keys.BASIN, keys.REGION))
    nodes = gpd.read_file(a.nodes).to_crs(4326)
    assert set(nodes.node) == set(keys.BASIN), "node set mismatch with basins_by_region_simpl_IRBP.csv"
    dist = gpd.read_file(a.districts).to_crs(4326).rename(columns={"shapeName": "district"})

    pop, tr = mosaic(a.ghs_pop, "POP", a.epoch)
    smod, tr2 = mosaic(a.ghs_smod, "SMOD", a.epoch)
    assert pop.shape == smod.shape and np.allclose(tr.to_gdal(), tr2.to_gdal(), atol=1e-6), "grids differ"
    pop = np.nan_to_num(pop, nan=0.0)
    pop[pop < 0] = 0
    urban = np.where(smod >= a.smod_min, pop, 0.0)

    nodes = nodes.reset_index(drop=True)
    dist = dist.reset_index(drop=True)
    nid = rasterize(((g, i + 1) for i, g in enumerate(nodes.geometry)), out_shape=pop.shape,
                    transform=tr, fill=0, dtype="int32")
    did = rasterize(((g, i + 1) for i, g in enumerate(dist.geometry)), out_shape=pop.shape,
                    transform=tr, fill=0, dtype="int32")
    df = pd.DataFrame({"n": nid.ravel(), "d": did.ravel(), "pop": pop.ravel(), "urb": urban.ravel()})
    df = df[(df["pop"] > 0) & ((df.n > 0) | (df.d > 0))]
    g = df.groupby(["n", "d"])[["pop", "urb"]].sum().reset_index()
    g["node"] = g.n.map(lambda i: nodes.node[i - 1] if i > 0 else None)
    g["district"] = g.d.map(lambda i: dist.district[i - 1] if i > 0 else None)

    pak_nodes = set(keys.BASIN[keys.REGION == "PAKISTAN"])
    # ---------------------------------------------------------------- PAK weights
    pk = g[g.district.notna()].copy()
    pk["foreign_poly"] = ~pk.node.isin(pak_nodes)
    w = pk[~pk.foreign_poly & pk.node.notna()].groupby(["node", "district"])[["pop", "urb"]].sum()
    moved = pk[pk.foreign_poly | pk.node.isna()].groupby("district")[["pop", "urb"]].sum()
    log = []
    for d, r in moved.iterrows():
        if d in w.index.get_level_values("district"):
            tgt = w.xs(d, level="district")["pop"].idxmax()
            w.loc[(tgt, d), ["pop", "urb"]] += r[["pop", "urb"]].values
            log.append(f"{d}: {r['pop']:.0f} gridded people outside PAK node polygons -> {tgt}")
    w = w.reset_index()
    w["w_pop"] = w["pop"] / w.groupby("district")["pop"].transform("sum")
    area = pd.read_csv(V12 / "node_district_v1_2.csv")
    area = area[area.node.isin(pak_nodes)]
    area["w_area"] = area.w_area_of_district / area.groupby("district").w_area_of_district.transform("sum")
    w = w.merge(area[["node", "district", "w_area"]], on=["node", "district"], how="outer")
    w["w_area"] = w.w_area.fillna(0)
    nopop = set(area.district) - set(w.dropna(subset=["w_pop"]).district)
    w["w_pop"] = w.w_pop.fillna(0)
    for d in nopop:  # fallback: area weights
        w.loc[w.district == d, "w_pop"] = w.loc[w.district == d, "w_area"]
        log.append(f"{d}: no gridded population, area weights used")
    w[["pop", "urb"]] = w[["pop", "urb"]].fillna(0)
    w["coastal"] = w.district.isin(COASTAL_DISTRICTS)

    dp = pd.read_csv(a.district_pop)
    missing = set(dp.district) - set(w.district)
    assert not missing, f"districts without node: {missing}"
    nat = pd.read_csv(a.national_pop)
    ext = pd.read_csv(a.ssp_extract)

    # urban share of gridded population per PAK node (epoch)
    un = w.groupby("node")[["pop", "urb"]].sum()
    u_raw = (un.urb / un["pop"]).reindex(sorted(pak_nodes)).fillna(0)

    rows = []
    for ssp in SSPS:
        d = dp[dp.ssp == ssp].pivot_table(index="district", columns="year", values="population")
        P = pd.DataFrame({y: (w.w_pop * w.district.map(d[y])).groupby(w.node).sum() for y in d.columns})
        if a.anchor == "country":
            ntot = nat[nat.ssp == ssp].set_index("year").population
            P = P * (ntot.reindex(P.columns) / P.sum()).values
        rows.append((ssp, P))
    # back-cast (SSP2 2025-2030 node growth), common to all SSPs
    P2 = dict(rows)["SSP2"]
    r = (P2[2030] / P2[2025])
    hist_nat = ssp_series(ext, "PAK", "Population", "IIASA-WiC POP 2023", "SSP2") * 1e6
    hist = {}
    for y in HIST_YEARS:
        b = P2[2025] * r ** ((y - 2025) / 5)
        hist[y] = b * hist_nat[y] / b.sum()
    out = []
    shifts = {}
    for ssp, P in rows:
        for y in HIST_YEARS:
            P[y] = hist[y]
        P = P[sorted(P.columns)]
        ush = ssp_series(ext, "PAK", "Population|Urban [Share]", "CDM Urbanization 2024",
                         f"{ssp} - Review Phase 3") / 100
        for y in YEARS:
            p = P[y].reindex(u_raw.index)
            c = solve_shift(p.values, u_raw.values, ush[y])
            shifts[(ssp, y)] = (c, ush[y])
            uy = expit(logit(u_raw.values) + c)
            for n, pt, uu in zip(p.index, p.values, uy):
                out.append((n, ssp, y, pt, pt * uu))

    # ---------------------------------------------------------------- foreign
    paku = dist.union_all()
    for _, nr in nodes[~nodes.node.isin(pak_nodes)].iterrows():
        geom = nr.geometry.difference(paku)
        m = rasterize([(geom, 1)], out_shape=pop.shape, transform=tr, fill=0, dtype="uint8") == 1
        p0, u0 = pop[m].sum(), urban[m].sum()
        iso = COUNTRY_ISO[node2reg[nr.node]]
        for ssp in SSPS:
            cp = ssp_series(ext, iso, "Population", "IIASA-WiC POP 2023", ssp)
            cu = ssp_series(ext, iso, "Population|Urban [Share]", "CDM Urbanization 2024",
                            f"{ssp} - Review Phase 3") / 100
            sh0 = u0 / p0 if p0 > 0 else 0.0
            for y in YEARS:
                pt = p0 * cp[y] / cp[a.epoch]
                uu = expit(logit(sh0) + logit(cu[y]) - logit(cu[a.epoch])) if p0 > 0 else 0.0
                out.append((nr.node, ssp, y, pt, pt * uu))
        log.append(f"foreign {nr.node}: GHS pop {p0/1e6:.3f} M (minus Pakistan), urban share {u0/max(p0,1):.3f}")

    res = pd.DataFrame(out, columns=["node", "ssp", "year", "total", "urban"])
    res["rural"] = res.total - res.urban
    res.insert(1, "BCU_name", res.node.map(node2bcu))
    res.insert(2, "region", res.node.map(node2reg))
    order = {n: i for i, n in enumerate(keys.BASIN)}
    res = res.sort_values(["ssp", "year"], kind="stable")
    res = res.iloc[np.lexsort((res.node.map(order), res.year, res.ssp))]
    res[["total", "urban", "rural"]] = res[["total", "urban", "rural"]].round(1)
    assert res.notna().all().all() and len(res) == 49 * len(SSPS) * len(YEARS)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    res.to_csv(a.out, index=False)
    a.weights_out.parent.mkdir(parents=True, exist_ok=True)
    w.rename(columns={"pop": f"ghs_pop_{a.epoch}", "urb": f"ghs_urban_{a.epoch}"}).round(5).to_csv(a.weights_out, index=False)

    # ---------------------------------------------------------------- QA print
    print("\n".join(log))
    print("logit shifts (SSP2): " + ", ".join(f"{y}: c={shifts[('SSP2', y)][0]:+.2f} share={shifts[('SSP2', y)][1]:.3f}"
                                             for y in [2010, 2020, 2025, 2050, 2100]))
    print(f"GHS-SMOD raw national urban share (PAK, {a.epoch}): {un.urb.sum()/un['pop'].sum():.3f}")
    print(f"wrote {a.out} ({len(res)} rows); {a.weights_out}")


if __name__ == "__main__":
    main()
