"""Build provincial NEST nodes (v0) for the Indus / Pakistan model.

Standalone pre-processing script (not imported by the package). Run with the
``nest-pak`` environment::

    python build_provincial_nodes_IRB.py

What it does
------------
1. Nested provincial split: each Pakistani node of the current 24-node
   delineation (``network/raw/Indus_bcu.shp``, sub-basin x country) is cut by
   the 2019 provinces (geoBoundaries ADM1). Every new node lies inside exactly
   one old node, so data keyed by the old PID can be split with the weights in
   ``crosswalk_old_new.csv`` and results can be summed back to the old nodes.
   Foreign nodes (AFG, CHN, IND) are kept unchanged.
2. Slivers: pieces < SLIVER_KM2 and < SLIVER_SHARE of their parent are merged
   into the largest piece of the same parent (logged). Islamabad is kept.
   Parent area falling outside the Pakistan boundary (digitisation offsets) is
   given to the nearest piece of the same parent.
3. Missing areas: Pakistani land outside the Indus footprint is added as new
   nodes grouped by district (OUTSIDE_GROUPS): canal-fed plains supplied from
   a barrage node, Karachi as a city node, and Balochistan closed/coastal
   basins as water-only nodes. Grouping by district is a placeholder for canal
   command area outlines.
4. Downstream links: computed on the CWatM 5 arcmin LDD (dominant outflow),
   restricted to pieces of the same parent or of the parent's old DOWN node,
   then forced into a tree (no two-way links, no cycles).
5. Supply links for canal-fed nodes and the cross-province canals, located by
   approximate barrage / command coordinates (capacities left blank).

Outputs (``data/water/delineation/provincial_v0/``)
---------------------------------------------------
nodes_v0.gpkg, nodes_v0.csv, crosswalk_old_new.csv, node_district_v0.csv,
links_v0.csv, qa_v0.txt, map_nodes_v0.svg

All thresholds and groupings are proposals (protocol v0.1), not decisions.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd


from shapely.geometry import Point

HERE = Path(__file__).resolve()
PKG = HERE.parents[4]  # .../message_ix_models
WATER = PKG / "data" / "water"
WIT = PKG.parents[1]  # .../WIT-WORK
OUT = WATER / "delineation" / "provincial_v0"
GB = WATER / "delineation" / "raw" / "geoboundaries"
LDD = WIT / "NEST" / "Community_Water_Model" / "riverMasking" / "ldd5min.map"
POP = Path.home() / "Downloads" / "Population_data" / "Pakistan_district_population_all_SSP.csv"

EQ = 6933  # equal-area CRS for areas
SLIVER_KM2 = 1000.0
SLIVER_SHARE = 0.10
MIN_PART_KM2 = 50.0
PROV2 = {"PK-PB": "PB", "PK-SD": "SD", "PK-KP": "KP", "PK-BA": "BA",
         "PK-GB": "GB", "PK-JK": "JK", "PK-IS": "IS"}

# Areas outside the Indus footprint, grouped by district (placeholder for
# canal command areas). type: canal_fed | city | closed_basin
OUTSIDE_GROUPS = {
    "SD_GudduSukkurLB": ("canal_fed", ["Ghotki", "Sukkur", "Khairpur", "Naushehro Feroze",
                                       "Nawabshah", "Sanghar", "Mirpurkhas", "Kashmore",
                                       "Shikarpur", "Jacobabad"]),
    "SD_KotriLB": ("canal_fed", ["Hyderabad", "Matiari", "Tando Allahyar",
                                 "Tando Muhammad Khan", "Badin", "Thatta", "Jamshoro", "Dadu"]),
    "SD_Thar": ("canal_fed", ["Tharparkar", "Umerkot"]),
    "SD_Karachi": ("city", ["Karachi"]),
    "PB_SutlejPanjnadLB": ("canal_fed", ["Bahawalpur", "Rahim Yar Khan", "Bahawalnagar"]),
    "BA_PishinLora": ("closed_basin", ["Quetta", "Pishin", "Qilla Abdullah", "Mastung",
                                       "Ziarat", "Qilla Saifullah"]),
    "BA_KharanChagai": ("closed_basin", ["Chagai", "Nushki", "Kharan", "Panjgur"]),
    "BA_Makran": ("closed_basin", ["Kech", "Gwadar"]),
    "BA_HingolHub": ("closed_basin", ["Lasbela", "Khuzdar", "Kalat", "Awaran"]),
}

# Supply links: (from node or point, to node or point, link_type, name)
# A point is (lon, lat) and is resolved to the node containing it.
SUPPLY_LINKS = [
    ("PAK_5_SD", "SD_GudduSukkurLB", "canal_conv", "Guddu+Sukkur left bank (Ghotki feeder, Rohri, Nara, Khairpur feeders)"),
    ("PAK_5_SD", "SD_Thar", "canal_conv", "Nara canal tail (Thar, Umerkot)"),
    ("PAK_4_SD", "SD_KotriLB", "canal_conv", "Kotri left bank (Fuleli, Pinyari, Akram Wah)"),
    ("PAK_4_SD", "SD_Karachi", "municipal_conv", "KB feeder / Keenjhar to Karachi"),
    ("PAK_10_PB", "PB_SutlejPanjnadLB", "canal_conv", "Sutlej Valley + Panjnad/Abbasia canals"),
    ("BA_HingolHub", "SD_Karachi", "municipal_conv", "Hub dam to Karachi"),
    ((70.86, 30.51), (69.15, 29.03), "canal_conv", "Kachhi canal (Taunsa -> Dera Bugti/Kachhi)"),
    ((69.70, 28.42), (68.20, 28.30), "canal_conv", "Pat Feeder + Desert canal (Guddu -> Nasirabad/Jafarabad)"),
    ((68.85, 27.69), (67.95, 28.05), "canal_conv", "Kirthar canal (Sukkur -> Jhal Magsi/Usta Muhammad)"),
    ((71.38, 32.43), (70.90, 31.85), "canal_conv", "Chashma Right Bank canal (Chashma -> D.I. Khan)"),
]


def km2(g):
    return g.to_crs(EQ).area / 1e6


def load():
    old = gpd.read_file(WATER / "network" / "raw" / "Indus_bcu.shp").to_crs(4326)
    old["geometry"] = old.make_valid()
    prov = gpd.read_file(GB / "geoBoundaries-PAK-ADM1_simplified.geojson").to_crs(4326)
    prov = prov.rename(columns={"shapeISO": "province"})[["province", "geometry"]]
    prov["geometry"] = prov.make_valid()
    dist = gpd.read_file(GB / "geoBoundaries-PAK-ADM2_simplified.geojson").to_crs(4326)
    dist = dist.rename(columns={"shapeName": "district"})[["district", "geometry"]]
    dist["geometry"] = dist.make_valid()
    rp = gpd.GeoDataFrame(geometry=dist.to_crs(EQ).representative_point(), crs=EQ).to_crs(4326)
    dist["province"] = gpd.sjoin(rp, prov, how="left")["province"].values
    return old, prov, dist


def provincial_split(old, prov, log):
    pak = old[old.PID.str.startswith("PAK")]
    pieces = gpd.overlay(pak[["PID", "geometry"]], prov, how="intersection", keep_geom_type=True)
    pieces = pieces.dissolve(by=["PID", "province"], as_index=False)
    pieces["km2"] = km2(pieces)
    # parent area outside the Pakistan boundary -> nearest piece of same parent
    pk = prov.union_all()
    for pid, par in pak.groupby("PID"):
        rest = par.geometry.iloc[0].difference(pk)
        if rest.is_empty:
            continue
        for part in getattr(rest, "geoms", [rest]):
            cand = pieces[pieces.PID == pid]
            dd = cand.to_crs(EQ).distance(gpd.GeoSeries([part], crs=4326).to_crs(EQ).iloc[0])
            j = dd.idxmin() if dd.min() > 0 else cand.loc[dd == 0, "km2"].idxmax()
            pieces.loc[j, "geometry"] = pieces.loc[j, "geometry"].union(part)
    # slivers
    pieces["km2"] = km2(pieces)
    par_km2 = pieces.groupby("PID")["km2"].transform("sum")
    is_main = pieces.province.eq("PK-IS") & pieces.km2.eq(pieces[pieces.province == "PK-IS"].km2.max())
    sl = pieces[(pieces.km2 < SLIVER_KM2) & (pieces.km2 / par_km2 < SLIVER_SHARE) & ~is_main]
    for i, r in sl.iterrows():
        cand = pieces[(pieces.PID == r.PID) & (pieces.index != i) & ~pieces.index.isin(sl.index)]
        j = cand.km2.idxmax()
        log.append(f"sliver merged: {r.PID} {r.province} {r.km2:.0f} km2 -> {pieces.loc[j,'PID']} {pieces.loc[j,'province']}")
        pieces.loc[j, "geometry"] = pieces.loc[j, "geometry"].union(r.geometry)
    pieces = pieces.drop(index=sl.index).reset_index(drop=True)
    pieces["node"] = pieces.PID + "_" + pieces.province.map(PROV2)
    pieces["parent"] = pieces.PID
    pieces["type"] = "river_basin"
    return pieces[["node", "parent", "province", "type", "geometry"]]


def outside_nodes(old, prov, dist, pieces, log):
    foot = old.union_all()
    d2g = {d: g for g, (_, ds) in OUTSIDE_GROUPS.items() for d in ds}
    rows = []
    for _, pr in prov.iterrows():
        rest = pr.geometry.difference(foot)
        if rest.is_empty:
            continue
        parts = gpd.GeoDataFrame(geometry=list(getattr(rest, "geoms", [rest])), crs=4326)
        parts["km2"] = km2(parts)
        parts = parts[parts.km2 >= MIN_PART_KM2]
        if parts.empty:
            continue
        x = gpd.overlay(parts.reset_index(names="part"), dist[["district", "geometry"]], how="intersection")
        x["km2"] = km2(x)
        # a group only takes district parts lying in that district's own province
        dprov = dict(zip(dist.district, dist.province))
        x["group"] = [d2g.get(d) if dprov.get(d) == pr.province else None for d in x.district]
        for _, r in x.iterrows():
            rows.append((r.group, pr.province, r.district, r.geometry, r.km2))
    x = gpd.GeoDataFrame(rows, columns=["group", "province", "district", "geometry", "km2"], crs=4326)
    # pieces whose district has no group: merge into a touching node of the same province
    nogrp = x[x.group.isna()]
    for i, r in nogrp.iterrows():
        cand = pieces[pieces.province == r.province]
        if cand.empty:
            log.append(f"outside area dropped: {r.district} {r.km2:.0f} km2")
            continue
        j = cand.to_crs(EQ).distance(gpd.GeoSeries([r.geometry], crs=4326).to_crs(EQ).iloc[0]).idxmin()
        log.append(f"outside area merged into {pieces.loc[j,'node']}: {r.district} ({r.province}) {r.km2:.0f} km2")
        pieces.loc[j, "geometry"] = pieces.loc[j, "geometry"].union(r.geometry)
    x = x[x.group.notna()]
    new = x.dissolve(by="group", as_index=False, aggfunc={"province": "first"})
    new["type"] = new.group.map(lambda g: OUTSIDE_GROUPS[g][0])
    new["parent"] = "NEW"
    new = new.rename(columns={"group": "node"})
    return pieces, new[["node", "parent", "province", "type", "geometry"]]


def read_ldd(bounds=(60, 23, 83, 38)):
    import rasterio
    from affine import Affine

    with rasterio.open(LDD) as r:
        R = r.transform
        full = r.read(1)
    c0 = int(round((bounds[0] - R.c) / R.a)); c1 = int(round((bounds[2] - R.c) / R.a))
    r0 = int(round((R.f - bounds[3]) / -R.e)); r1 = int(round((R.f - bounds[1]) / -R.e))
    ldd = full[r0:r1, c0:c1]
    T = Affine(R.a, 0, R.c + c0 * R.a, 0, R.e, R.f + r0 * R.e)
    H, W = ldd.shape
    step = {1: (1, -1), 2: (1, 0), 3: (1, 1), 4: (0, -1), 6: (0, 1), 7: (-1, -1), 8: (-1, 0), 9: (-1, 1)}
    down = -np.ones(H * W, int)
    for k, (di, dj) in step.items():
        ii, jj = np.where(ldd == k)
        ni, nj = ii + di, jj + dj
        ok = (ni >= 0) & (ni < H) & (nj >= 0) & (nj < W)
        down[ii[ok] * W + jj[ok]] = ni[ok] * W + nj[ok]
    lat = T.f + T.e * (np.arange(H) + 0.5)
    carea = ((9.26 ** 2) * np.cos(np.radians(lat))[:, None] * np.ones((1, W))).ravel()
    indeg = np.bincount(down[down >= 0], minlength=H * W)
    ups = carea.copy()
    stack = list(np.where(indeg == 0)[0])
    while stack:
        c = stack.pop()
        n = down[c]
        if n >= 0:
            ups[n] += ups[c]
            indeg[n] -= 1
            if indeg[n] == 0:
                stack.append(n)
    return down, ups, T, (H, W)


def downstream_tree(nodes, old, log):
    from rasterio.features import rasterize

    down, ups, T, shape = read_ldd()
    lab = rasterize(((g, i + 1) for i, g in enumerate(nodes.geometry)), out_shape=shape,
                    transform=T, fill=0, dtype="int32").ravel()
    flow = defaultdict(float)
    c = np.where((lab > 0) & (down >= 0))[0]
    n = down[c]
    m = (lab[n] > 0) & (lab[n] != lab[c])
    for a, b, v in zip(lab[c[m]], lab[n[m]], ups[c[m]]):
        flow[(a - 1, b - 1)] += v
    olddown = dict(zip(old.PID, old.DOWN))
    pid_of = dict(zip(nodes.index, nodes.parent.where(nodes.parent != "NEW", None)))
    pid_of.update({i: nodes.loc[i, "node"] for i in nodes.index if nodes.loc[i, "parent"] == "OLD"})
    # parent outlet piece: piece containing old OUTX/OUTY
    outlet_piece = {}
    for _, o in old.iterrows():
        pt = Point(o.OUTX, o.OUTY)
        cand = nodes[nodes.parent.eq(o.PID) | nodes.node.eq(o.PID)]
        if cand.empty:
            continue
        dd = cand.to_crs(EQ).distance(gpd.GeoSeries([pt], crs=4326).to_crs(EQ).iloc[0])
        outlet_piece[o.PID] = dd.idxmin()
    DOWN = {}
    for i, r in nodes.iterrows():
        if r.parent == "NEW":
            DOWN[i] = None  # canal-fed / closed / city: terminal for river routing
            continue
        pid = r.node if r.parent == "OLD" else r.parent
        dpid = olddown.get(pid)
        dpid = None if (dpid is None or (isinstance(dpid, float) and np.isnan(dpid))) else dpid
        allowed = set(nodes.index[(nodes.parent == pid) | (nodes.node == pid)]) - {i}
        if dpid:
            allowed |= set(nodes.index[(nodes.parent == dpid) | (nodes.node == dpid)])
        is_outlet = outlet_piece.get(pid) == i
        if is_outlet:  # the parent's outlet piece must leave the parent
            allowed = {k for k in allowed if (nodes.loc[k, "parent"] == dpid or nodes.loc[k, "node"] == dpid)}
        fl = {b: v for (a, b), v in flow.items() if a == i and b in allowed}
        if fl:
            DOWN[i] = max(fl, key=fl.get)
        elif is_outlet:
            DOWN[i] = outlet_piece.get(dpid) if dpid else None
        else:
            DOWN[i] = outlet_piece.get(pid)
    # break cycles: walk each chain; on a cycle, send the offending piece to its parent outlet
    for i in nodes.index:
        seen = []
        k = i
        while k is not None and k not in seen:
            seen.append(k)
            k = DOWN.get(k)
        if k is not None:  # cycle
            j = seen[-1]
            pid = nodes.loc[j, "parent"]
            tgt = outlet_piece.get(pid) if outlet_piece.get(pid) != j else outlet_piece.get(olddown.get(pid))
            log.append(f"cycle broken: {nodes.loc[j,'node']} -> {nodes.loc[tgt,'node'] if tgt is not None else None}")
            DOWN[j] = tgt
    nodes["DOWN"] = [nodes.loc[DOWN[i], "node"] if DOWN[i] is not None else None for i in nodes.index]
    # share of LDD outflow that follows the chosen DOWN (diagnostic)
    share = []
    for i in nodes.index:
        tot = sum(v for (a, b), v in flow.items() if a == i)
        share.append(np.nan if tot == 0 or DOWN[i] is None else flow.get((i, DOWN[i]), 0) / tot)
    nodes["ldd_share_to_DOWN"] = np.round(share, 2)
    return nodes


def resolve(ref, nodes):
    if isinstance(ref, str):
        return ref if ref in set(nodes.node) else None
    hit = nodes[nodes.contains(Point(*ref))]
    return hit.node.iloc[0] if len(hit) else None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    log: list[str] = []
    old, prov, dist = load()
    pieces = provincial_split(old, prov, log)
    pieces, new = outside_nodes(old, prov, dist, pieces, log)
    foreign = old[~old.PID.str.startswith("PAK")].copy()
    foreign = foreign.assign(node=foreign.PID, parent="OLD", province=foreign.PID.str[:3], type="river_basin")
    nodes = pd.concat([pieces, new, foreign[["node", "parent", "province", "type", "geometry"]]],
                      ignore_index=True)
    nodes = gpd.GeoDataFrame(nodes, crs=4326)
    nodes["area_km2"] = km2(nodes).round(0)
    nodes = downstream_tree(nodes, old, log)

    # population (SSP2 2025), uniform density within district (placeholder for gridded pop)
    nd = gpd.overlay(nodes[["node", "geometry"]], dist, how="intersection", keep_geom_type=True)
    nd["km2"] = km2(nd)
    dkm2 = km2(dist).groupby(dist.district).sum()
    nd["w_area_of_district"] = nd.km2 / nd.district.map(dkm2)
    if POP.exists():
        pop = pd.read_csv(POP)
        pop = pop[(pop.ssp == "SSP2") & (pop.year == 2025)].set_index("district").population
        nd["pop_2025_ssp2"] = nd.w_area_of_district * nd.district.map(pop)
    nd = nd[nd.w_area_of_district > 0.001]
    nodes["pop_2025_ssp2_M"] = (nodes.node.map(nd.groupby("node").pop_2025_ssp2.sum()) / 1e6).round(2) \
        if "pop_2025_ssp2" in nd else np.nan

    # crosswalk old -> new (area share of old node)
    cw = gpd.overlay(old[["PID", "geometry"]], nodes[["node", "geometry"]], how="intersection", keep_geom_type=True)
    cw["km2"] = km2(cw)
    cw["w_area_of_old"] = (cw.km2 / cw.PID.map(km2(old).groupby(old.PID).sum())).round(4)
    cw = cw[cw.w_area_of_old >= 0.001][["PID", "node", "km2", "w_area_of_old"]]

    # links
    links = [dict(from_node=r.node, to_node=r.DOWN, link_type="river", name="DOWN (CWatM LDD, tree)")
             for r in nodes.itertuples() if r.DOWN]
    for a, b, t, nm in SUPPLY_LINKS:
        fa, fb = resolve(a, nodes), resolve(b, nodes)
        if fa is None or fb is None or fa == fb:
            log.append(f"supply link not placed ({nm}): from={fa} to={fb}")
            continue
        links.append(dict(from_node=fa, to_node=fb, link_type=t, name=nm))
    old_canals = pd.read_csv(WATER / "network" / "raw" / "indus_bcu_canals.csv")
    for r in old_canals.itertuples():
        fa, fb = resolve((r.in_x, r.in_y), nodes), resolve((r.out_x, r.out_y), nodes)
        if fa and fb and fa != fb:
            links.append(dict(from_node=fa, to_node=fb, link_type="canal_conv", name=f"link canal: {r.name}",
                              capacity_m3_per_sec=r.capacity_m3_per_sec, length_km=r.length_km))
        else:
            log.append(f"link canal internal to one node now: {r.name} ({fa})")
    links = pd.DataFrame(links)

    # QA
    qa = []
    pakn = nodes[nodes.province.str.startswith("PK")]
    qa.append(f"nodes: {len(nodes)} total, {len(pakn)} Pakistani "
              f"({(pakn['type']=='river_basin').sum()} river-basin, {(pakn['type']=='canal_fed').sum()} canal-fed, "
              f"{(pakn['type']=='city').sum()} city, {(pakn['type']=='closed_basin').sum()} closed-basin)")
    pur = gpd.overlay(pakn[["node", "province", "geometry"]], prov.rename(columns={"province": "p2"}),
                      how="intersection", keep_geom_type=True)
    pur["km2"] = km2(pur)
    t = pur.groupby("node").apply(lambda g: g.loc[g.p2 == g.province.iloc[0], "km2"].sum() / g.km2.sum(),
                                  include_groups=False)
    qa.append(f"province purity: min {t.min():.3f}, nodes <0.98: {', '.join(f'{k}={v:.2f}' for k, v in t[t<0.98].items()) or 'none'}")
    cov = gpd.overlay(prov, gpd.GeoDataFrame(geometry=[pakn.union_all()], crs=4326), how="intersection")
    cov = (km2(cov).groupby(cov.province).sum() / km2(prov).groupby(prov.province).sum() * 100).round(1)
    qa.append("province coverage %: " + ", ".join(f"{k}={v}" for k, v in cov.items()))
    pairs = {(a, b) for a, b in zip(links[links.link_type == "river"].from_node, links[links.link_type == "river"].to_node)}
    qa.append(f"two-way river links: {sum(1 for a,b in pairs if (b,a) in pairs)//2}")
    low = nodes[(nodes.ldd_share_to_DOWN < 0.8)]
    qa.append("nodes where <80% of CWatM outflow follows DOWN (review): "
              + (", ".join(f"{r.node}->{r.DOWN} ({r.ldd_share_to_DOWN})" for r in low.itertuples()) or "none"))
    qa.append("population 2025 SSP2 by province (M, uniform-in-district): " + ", ".join(
        f"{k}={v:.1f}" for k, v in pakn.groupby("province").pop_2025_ssp2_M.sum().items()))
    qa += ["", "log:"] + log

    nodes.to_file(OUT / "nodes_v0.gpkg", driver="GPKG")
    nodes.drop(columns="geometry").to_csv(OUT / "nodes_v0.csv", index=False)
    cw.round({"km2": 1, "w_area_of_old": 4}).to_csv(OUT / "crosswalk_old_new.csv", index=False)
    nd.drop(columns="geometry").round(4).to_csv(OUT / "node_district_v0.csv", index=False)
    links.to_csv(OUT / "links_v0.csv", index=False)
    (OUT / "qa_v0.txt").write_text("\n".join(qa), encoding="utf-8")
    print("\n".join(qa))

    return nodes, links, prov


def plot_map():
    """Write map_nodes_v0.svg from the saved outputs, without matplotlib
    (``python build_provincial_nodes_IRB.py --map``)."""
    nodes = gpd.read_file(OUT / "nodes_v0.gpkg")
    links = pd.read_csv(OUT / "links_v0.csv")
    prov = gpd.read_file(GB / "geoBoundaries-PAK-ADM1_simplified.geojson")
    x0, y0, x1, y1 = 60.5, 23.5, 81.5, 37.5
    S = 60.0  # px per degree

    def xy(x, y):
        return (x - x0) * S, (y1 - y) * S

    def path(geom):
        out = []
        for poly in getattr(geom, "geoms", [geom]):
            for ring in [poly.exterior, *poly.interiors]:
                pts = [xy(*c[:2]) for c in ring.coords]
                out.append("M" + "L".join(f"{a:.1f},{b:.1f}" for a, b in pts) + "Z")
        return "".join(out)

    col = {"river_basin": "#9ecae1", "canal_fed": "#fdae6b", "city": "#de2d26", "closed_basin": "#c7e9c0"}
    W, H = (x1 - x0) * S, (y1 - y0) * S
    sv = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H+40:.0f}" '
          f'font-family="sans-serif"><rect width="100%" height="100%" fill="white"/>',
          '<defs><marker id="a" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">'
          '<path d="M0,0 L6,3 L0,6 Z" fill="#08519c"/></marker>'
          '<marker id="b" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">'
          '<path d="M0,0 L6,3 L0,6 Z" fill="#d94801"/></marker></defs>']
    for r in nodes.itertuples():
        sv.append(f'<path d="{path(r.geometry)}" fill="{col[r.type]}" stroke="white" stroke-width="0.8"/>')
    for g in prov.geometry:
        sv.append(f'<path d="{path(g)}" fill="none" stroke="black" stroke-width="1.3"/>')
    DASH = 'stroke-dasharray="5,3"'
    rp = {r.node: r.geometry.representative_point() for r in nodes.itertuples()}
    for r in links.itertuples():
        if r.from_node in rp and isinstance(r.to_node, str) and r.to_node in rp:
            (a, b), (c, d) = xy(rp[r.from_node].x, rp[r.from_node].y), xy(rp[r.to_node].x, rp[r.to_node].y)
            riv = r.link_type == "river"
            sv.append(f'<line x1="{a:.1f}" y1="{b:.1f}" x2="{c:.1f}" y2="{d:.1f}" '
                      f'stroke="{"#08519c" if riv else "#d94801"}" stroke-width="1.4" '
                      f'{"" if riv else DASH} marker-end="url(#{"a" if riv else "b"})"/>')
    for n, p in rp.items():
        a, b = xy(p.x, p.y)
        sv.append(f'<text x="{a:.1f}" y="{b:.1f}" font-size="9" text-anchor="middle" '
                  f'stroke="white" stroke-width="2.5" paint-order="stroke">{n}</text>')
    lg = [("river_basin", "river-basin node"), ("canal_fed", "canal-fed node (new)"),
          ("city", "city node (new)"), ("closed_basin", "closed/coastal basin (new)")]
    for k, (t, lab) in enumerate(lg):
        sv.append(f'<rect x="{10+k*190}" y="{H+12}" width="14" height="14" fill="{col[t]}"/>'
                  f'<text x="{28+k*190}" y="{H+24}" font-size="12">{lab}</text>')
    sv.append(f'<text x="{W-10}" y="{H+24}" font-size="12" text-anchor="end">blue: river DOWN, '
              f'orange dashed: canal / municipal link</text></svg>')
    (OUT / "map_nodes_v0.svg").write_text(chr(10).join(sv), encoding="utf-8")


if __name__ == "__main__":
    import sys
    plot_map() if "--map" in sys.argv else main()
