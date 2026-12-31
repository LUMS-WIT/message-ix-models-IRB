"""Build every ``data/water/crops/*_IRBP.csv`` file the crop module reads (basin code IRBP,
provincial node set v1.2, 49 nodes).

Step 2 of 2; step 1 is :mod:`build_crop_zonal_IRBP` (grid -> zone table). Spec:
``delineation/provincial_v1_1/data_plan/03_crops_land.md``; decisions D4 (``08_DECISIONS.md``).
Plain pandas, runs in any env::

    python build_crop_data_IRBP.py [--zonal PATH] [--yield-source spam2010|irb_parent]
                                   [--pbs-scale] [--out-dir DIR] [--qa PATH]

Files written (same schema, units and years as the IRB twin):
``crop_input_data``, ``crop_irrigation_water``, ``land_availability``,
``bottom_up_crop_water_demand``, ``crop_food_demand``, ``emission_factor``,
``crop_tech_data`` and ``irr_tech_data`` (byte copies), plus
``raw/crop_irrigated_area_by_node_IRBP.csv`` (irrigated area per node for the irrigation agent)
and the QA sidecar ``delineation/provincial_v1_2/qa/qa_crops_IRBP.txt``.

Method (Pakistani nodes, all 37 rebuilt from one source; foreign nodes 2-11 copied from IRB;
AFG_1 split into ``101|`` gomal / ``102|`` kurram):

* Areas ``crop_irr_land_2015`` / ``crop_rainfed_land_2015`` (Mha): SPAM2020 harvested area,
  tech I / R, 46 codes -> 9 crops by ``PROJECT_CROP_CROSSWALK`` (``fodder`` = oilseeds, tobacco,
  REST: NOT fodder, flagged). 2020 areas under the label 2015 (``--pbs-scale`` rescales each crop
  to the PBS 2014-15 national area instead).
* Yields (kton/Mha = kg/ha): ``spam2010`` (default) = SPAM2010 production / harvested area per
  node, crop bucket and tech (fallback province, then Pakistan), divided by sum(ccf) because the
  model multiplies the file yield by sum(ccf) (``annual_yield_from_crop_coef: true``), then one
  national scalar per crop so that the national mean yield matches FAO/PBS 2014-15, clipped to
  [0.5, 1.5] (wheat, rice, cotton, sugarcane, maize; others keep the SPAM2010 yield).
  ``irb_parent`` = spec 03 4c (IRB parent yield copied; new nodes from the R-polygon parent).
* Water requirement (MCM/day per Mha): GAEZ v4 net irrigation requirement (wdcHi, mm/cycle) for
  wheat, cotton, sugarcane, fodder (alfalfa), spread over months with the monthly shape of
  max(0, ccf x ET0 - Peff); maize, rice, pulses, fruit, vegetables = max(0, ccf x ET0 - Peff)
  directly. ET0 = CWatM potevap, P = ISIMIP3b GFDL-ESM4 pr, ssp370, mean 2015-2024, on the 5' grid
  weighted by irrigated crop area (same source and method as the hydrology agent's
  pet_monthly_IRBP / effective_rain files, compared in the QA). Same values for every year, like IRB
  ("historical"). No R/GAMS calibration ratio (see QA: it is a 0.25 floor artefact).
* Land availability (Mha): max(GAEZ v3 cultivated land 2000, peak-month crop area), the
  peak-month area being max over months of the summed area of crops with ccf > 0 that month.
* Bottom-up demand (MCM/yr): sum over crops of irrigated area x annual requirement.
* Food demand (option A): 2015 = rebuilt base-year production (area x yield x sum ccf) per node;
  later years x national index per crop from the IRB PAKISTAN totals; pulses and fodder (whose IRB
  trend falls to 0) x the Pakistan SSP2 population index.
* Emission factor: direct province lookup (PK-PB -> PAK|Punjab, PK-SD -> PAK|Sind region,
  PK-KP/PK-IS -> PAK|NWFP, PK-BA -> PAK|Baluchistan, PK-GB/PK-JK -> PAK|NWFP proxy).
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PKG = HERE.parents[3]
DATA = PKG / "data" / "water"
CROPS_DIR = DATA / "crops"
DELIN = DATA / "delineation"
V12 = DELIN / "provincial_v1_2"
BASINS_CSV = DELIN / "basins_by_region_simpl_IRBP.csv"
NODES_CSV = V12 / "nodes_v1_2.csv"
ZONAL = CROPS_DIR / "raw" / "crop_zonal_IRBP.csv"
QA_PATH = V12 / "qa" / "qa_crops_IRBP.txt"
NODE_POP = [DELIN / "provincial_v1_2" / "node_population_IRBP.csv", DATA / "demands" / "node_population_IRBP.csv",
            DATA / "socioeconomic" / "node_population_IRBP.csv"]
SSP = Path(r"C:/Users/IST/Documents/WIT-WORK/raw_data/IRBP/ssp_database/pakistan_ssp_extract.csv")
PET_CSV = DATA / "availability" / "pet_monthly_IRBP.csv"

sys.path.insert(0, str(HERE))
from _pid_crosswalk import CROSSWALK  # noqa: E402

CROPS = ["cotton", "fodder", "fruit", "maize", "pulses", "rice", "sugarcane", "vegetables", "wheat"]
DAYS = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}
SPAM10_EXTRA = {"SMIL": "maize", "ACOF": "fruit"}
AFG1 = "1|AFGHAN_SOUTH"
AFG_PIECES = {"AFG_1_gomal": "101|AFGHAN_SOUTH", "AFG_1_kurram": "102|AFGHAN_SOUTH"}

#: National benchmarks, Pakistan, FAO units (seed cotton, paddy rice, fresh weight), kt.
#: FAOSTAT 2014 (= PBS 2014-15) from NEST Input/FAO_hist_national_prod; maize bucket adds PBS
#: bajra/jowar; pulses, vegetables, fruit are rounded PBS/FAO orders of magnitude (flagged, weak).
PROD_BENCH = {"wheat": (25979 + 60, "FAOSTAT 2014 wheat + PBS barley"),
              "rice": (10504, "FAOSTAT 2014 paddy"),
              "cotton": (6817, "FAOSTAT 2014 seed cotton (PBS 13.96 M bales lint)"),
              "sugarcane": (62826, "FAOSTAT 2014 = PBS 2014-15"),
              "maize": (4937 + 305 + 115, "PBS 2014-15 maize + bajra + jowar (FAO sorghum 2014)"),
              "pulses": (650, "PBS gram+masoor+moong+mash+FAO pulses nes, approx"),
              "vegetables": (9000, "approx: potato 3.9 + onion 1.7 + other veg (FAO order)"),
              "fruit": (7000, "approx FAO order of magnitude"),
              }
#: PBS 2014-15 national harvested area by crop (Mha), Economic Survey 2017-18 T2.4-2.9.
AREA_BENCH = {"wheat": 9.204, "rice": 2.891, "cotton": 2.961, "sugarcane": 1.141, "maize": 1.142}
#: Area matching PROD_BENCH per model-crop bucket (Mha), for the national yield benchmark:
#: wheat + barley 0.061; maize + bajra 0.469 (2016-17 figure, Econ. Survey T2.10) + jowar 0.195.
AREA_BENCH_BUCKET = {"wheat": 9.204 + 0.061, "rice": 2.891, "cotton": 2.961, "sugarcane": 1.141,
                     "maize": 1.142 + 0.469 + 0.195}
PBS_TOTAL_CROPPED, PBS_CULTIVATED, PBS_IRRIGATED = 23.27, 22.10, 19.28

#: Model crop -> province code -> fertilizer region.
FERT_REGION = {"PK-PB": "PAK|Punjab", "PK-SD": "PAK|Sind region", "PK-KP": "PAK|NWFP", "PK-IS": "PAK|NWFP",
               "PK-BA": "PAK|Baluchistan", "PK-GB": "PAK|NWFP", "PK-JK": "PAK|NWFP"}

#: spec 03 4c: IRB parent of each new node (R-polygon parent, km2 weights) for --yield-source irb_parent.
NEW_PARENT = {"SD_GudduSukkurLB": {"PAK_4": 12337, "PAK_5": 3987}, "SD_KotriLB": {"PAK_4": 1},
              "SD_Thar": {"PAK_4": 1}, "PB_SutlejPanjnadLB": {"PAK_5": 5859, "PAK_10": 5941},
              "SD_Karachi": {"PAK_6": 1}, "BA_PishinLora": {"PAK_12": 1}, "BA_KharanChagai": {"PAK_6": 1},
              "BA_Makran": {"PAK_6": 1}, "BA_HingolHub": {"PAK_6": 1}}

qa: list[str] = []


def log(s=""):
    print(s)
    qa.append(s)


def irb(stem):
    return pd.read_csv(CROPS_DIR / f"{stem}_IRB.csv")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--zonal", default=str(ZONAL))
    ap.add_argument("--yield-source", choices=["spam2010", "irb_parent"], default="spam2010")
    ap.add_argument("--pbs-scale", action="store_true", help="scale SPAM2020 crop areas to PBS 2014-15")
    ap.add_argument("--out-dir", default=str(CROPS_DIR))
    ap.add_argument("--qa", default=str(QA_PATH))
    args = ap.parse_args()
    out = Path(args.out_dir)

    sys.path.insert(0, str(HERE))
    from build_spam2020_crop_harvested_area_IRB import PROJECT_CROP_CROSSWALK
    code2crop = {c: k for k, v in PROJECT_CROP_CROSSWALK.items() for c in v} | SPAM10_EXTRA

    basins = pd.read_csv(BASINS_CSV)
    key = dict(zip(basins["BASIN"], basins["BCU_name"]))
    nodes = pd.read_csv(NODES_CSV).assign(bcu=lambda d: d["node"].map(key))
    assert nodes["bcu"].notna().all() and len(nodes) == 49
    prov = dict(zip(nodes["bcu"], nodes["province"]))
    prov_sp = dict(zip(nodes["bcu"], nodes["province_alt_southpunjab"]))
    pak = [b for b in basins["BCU_name"] if b.endswith("|PAKISTAN")]
    foreign_copy = [b for b in basins["BCU_name"] if not b.endswith("|PAKISTAN") and b not in AFG_PIECES.values()]
    assert len(pak) == 37 and len(foreign_copy) == 10, (len(pak), len(foreign_copy))
    name_of = {v: k for k, v in key.items()}

    z = pd.read_csv(args.zonal, keep_default_na=False, na_values=[""])
    z["crop"] = z["crop"].fillna(""); z["tech"] = z["tech"].fillna("")

    def zget(source, variable):
        return z[(z["source"] == source) & (z["variable"] == variable)]

    log("QA crops IRBP (provincial v1.2, 49 nodes) -- build_crop_data_IRBP.py")
    log(f"zonal table: {args.zonal}")
    log(f"options: yield-source={args.yield_source}, pbs-scale={args.pbs_scale}")
    log("")

    # ---------------------------------------------------------------- coefficients
    tech = irb("crop_tech_data")
    ccf = tech[tech["par"] == "crop_coef"].assign(month=lambda d: d["time"].astype(int))
    ccf_m = ccf.pivot_table(index="crop", columns="month", values="value").reindex(CROPS).fillna(0)
    sum_ccf = ccf_m.clip(lower=0).sum(axis=1)
    assert (sum_ccf > 0).all()

    # ---------------------------------------------------------------- areas (SPAM2020)
    h20 = zget("spam2020", "H").assign(crop9=lambda d: d["crop"].map(code2crop))
    assert h20["crop9"].notna().all()
    area = h20.groupby(["zone", "crop9", "tech"])["value"].sum() / 1e6  # Mha
    area_irr = area.xs("I", level="tech").unstack("crop9").reindex(columns=CROPS).fillna(0)
    area_rf = area.xs("R", level="tech").unstack("crop9").reindex(columns=CROPS).fillna(0)
    if args.pbs_scale:
        tot = (area_irr.loc[pak] + area_rf.loc[pak]).sum()
        for c, a in AREA_BENCH.items():
            f = a / tot[c]
            area_irr[c] *= f; area_rf[c] *= f
            log(f"pbs-scale: {c} x {f:.3f}")

    # ---------------------------------------------------------------- yields
    h10 = zget("spam2010", "H").assign(crop9=lambda d: d["crop"].map(code2crop))
    p10 = zget("spam2010", "P").assign(crop9=lambda d: d["crop"].map(code2crop))
    assert h10["crop9"].notna().all(), h10.loc[h10["crop9"].isna(), "crop"].unique()
    H = h10.groupby(["zone", "crop9", "tech"])["value"].sum()
    P = p10.groupby(["zone", "crop9", "tech"])["value"].sum()
    flags = []

    def spam10_yield(zones, c, t, min_ha=500.0):
        h = sum(H.get((zz, c, t), 0.0) for zz in zones)
        p = sum(P.get((zz, c, t), 0.0) for zz in zones)
        return p / h * 1000 if h >= min_ha else np.nan  # t/ha -> kg/ha (= kt/Mha)

    yld = {}  # (node, crop, tech) -> annual yield kg/ha (before / sum ccf)
    prov_nodes = {}
    for b in pak:
        prov_nodes.setdefault(prov_sp[b], []).append(b)
    for b in pak:
        has_crop = (area_irr.loc[b].sum() + area_rf.loc[b].sum()) > 0
        for c in CROPS:
            for t in ("I", "R"):
                own = area_irr.loc[b, c] if t == "I" else area_rf.loc[b, c]
                if t == "R" and own <= 0 and H.get((b, c, "R"), 0) <= 0:
                    continue  # no rainfed tech where neither SPAM year has rainfed area
                if t == "I" and not has_crop:
                    continue
                y = spam10_yield([b], c, t)
                src = "node"
                if np.isnan(y):
                    y = spam10_yield(prov_nodes[prov_sp[b]], c, t); src = "province"
                if np.isnan(y):
                    y = spam10_yield(["__PAKISTAN"], c, t); src = "pakistan"
                if np.isnan(y) and t == "R":
                    y = 0.5 * spam10_yield(["__PAKISTAN"], c, "I"); src = "0.5 x pakistan irrigated"
                if np.isnan(y):
                    continue
                yld[(b, c, t)] = y
                if src != "node" and own > 0.001:
                    flags.append((b, c, t, src, own))

    if args.yield_source == "irb_parent":
        ci = irb("crop_input_data")
        par = {"I": "irrigation_yield", "R": "rain-fed_yield"}
        for (b, c, t) in list(yld):
            bn = name_of[b]
            parents = NEW_PARENT.get(bn) or {nodes.set_index("bcu").loc[b, "parent"]: 1}
            vals, ws = [], []
            for pp, w in parents.items():
                v = ci[(ci["node"] == CROSSWALK[pp]) & (ci["crop"] == c) & (ci["par"] == par[t])]["value"]
                if len(v) and v.iloc[0] > 0:
                    vals.append(v.iloc[0] * sum_ccf[c]); ws.append(w)
            if vals:
                yld[(b, c, t)] = np.average(vals, weights=ws)

    # national scalar so that production = benchmark (clipped to +-50 %)
    def production(scal):
        prod = {}
        for (b, c, t), y in yld.items():
            a = area_irr.loc[b, c] if t == "I" else area_rf.loc[b, c]
            prod[c] = prod.get(c, 0) + a * y * scal.get(c, 1.0)  # Mha x kg/ha = kt
        return prod

    raw_prod = production({})
    scal = {}
    # The scalar matches the national mean YIELD (benchmark production / benchmark area), not the
    # production: the areas are SPAM2020, so a production scalar would push area differences
    # (e.g. cotton 2020 vs 2014-15) into the yields.
    log("== Yield / production check, Pakistan (kt, kg/ha; FAO units), area x yield x sum(ccf)")
    log(f"{'crop':11s} {'area':>6s} {'raw prod':>9s} {'raw yld':>8s} {'bench yld':>9s} {'scalar':>7s} {'prod':>8s} {'bench prod':>10s}  source")
    for c in CROPS:
        a = area_irr.loc[pak, c].sum() + area_rf.loc[pak, c].sum()
        ry = raw_prod[c] / a
        if c in PROD_BENCH and c in AREA_BENCH_BUCKET:
            bench, srcb = PROD_BENCH[c]
            by = bench / AREA_BENCH_BUCKET[c]
            scal[c] = float(np.clip(by / ry, 0.5, 1.5))
            log(f"{c:11s} {a:6.2f} {raw_prod[c]:9.0f} {ry:8.0f} {by:9.0f} {scal[c]:7.3f} {raw_prod[c] * scal[c]:8.0f} {bench:10.0f}  {srcb}")
        else:
            scal[c] = 1.0
            bench = PROD_BENCH.get(c, (np.nan, ""))[0]
            log(f"{c:11s} {a:6.2f} {raw_prod[c]:9.0f} {ry:8.0f} {'-':>9s} {1.0:7.3f} {raw_prod[c]:8.0f} {bench:10.0f}  "
                + ("no area benchmark: SPAM2010 yield kept" if c != "fodder" else
                   "no benchmark (SPAM 'fodder' bucket = oilseeds/tobacco/REST)"))
    prod = production(scal)
    log(f"yield fallbacks (node data < 500 ha in SPAM2010) on >1 kha of area: {len(flags)}; largest:")
    for f in sorted(flags, key=lambda x: -x[4])[:12]:
        log(f"   {f[0]:16s} {f[1]:10s} {f[2]} <- {f[3]} ({f[4]*1000:.0f} kha)")
    log("")

    # ---------------------------------------------------------------- crop_input_data
    ci_irb = irb("crop_input_data")
    rows = []
    for b in pak:
        for c in CROPS:
            rows.append((c, "crop_irr_land_2015", b, "year", "Mha", area_irr.loc[b, c]))
            rows.append((c, "crop_rainfed_land_2015", b, "year", "Mha", area_rf.loc[b, c]))
            for t, par in (("I", "irrigation_yield"), ("R", "rain-fed_yield")):
                if (b, c, t) in yld:
                    rows.append((c, par, b, "year", "kton DW/ Mha", yld[(b, c, t)] * scal[c] / sum_ccf[c]))
    ci_pak = pd.DataFrame(rows, columns=ci_irb.columns)
    ci_for = ci_irb[ci_irb["node"].isin(foreign_copy)]
    # AFG_1 split: areas by SPAM2020 share of the (crop, tech) in each piece, scaled to AFG_1
    afg = ci_irb[ci_irb["node"] == AFG1]
    tot_share = {}
    for pn, pb in AFG_PIECES.items():
        tot_share[pb] = area_irr.loc[pb].sum() + area_rf.loc[pb].sum()
    s = sum(tot_share.values()); tot_share = {k: v / s for k, v in tot_share.items()}
    afg_rows = []
    afg_crop_share = {}
    for pb in AFG_PIECES.values():
        for _, r in afg.iterrows():
            r = r.copy(); r["node"] = pb
            if r["par"].startswith("crop_"):
                src = area_irr if "irr" in r["par"] else area_rf
                den = sum(src.loc[q, r["crop"]] for q in AFG_PIECES.values())
                sh = src.loc[pb, r["crop"]] / den if den > 0 else tot_share[pb]
                r["value"] = r["value"] * sh
            afg_rows.append(r)
        for c in CROPS:
            den = sum(area_irr.loc[q, c] + area_rf.loc[q, c] for q in AFG_PIECES.values())
            afg_crop_share[(pb, c)] = (area_irr.loc[pb, c] + area_rf.loc[pb, c]) / den if den > 0 else tot_share[pb]
    crop_input = pd.concat([ci_for, pd.DataFrame(afg_rows), ci_pak], ignore_index=True)
    assert crop_input["value"].notna().all()

    # ---------------------------------------------------------------- water requirement
    netreq = zget("clim", "net_req").pivot_table(index=["zone", "crop"], columns="month", values="value")
    wdc = zget("gaez4", "wdc").set_index(["zone", "crop"])["value"]
    pet_note = hydrology_consistency(z, pak)
    req = {}  # (node, crop) -> 12 monthly mm
    gaez_used = {}
    for b in pak:
        for c in CROPS:
            m = netreq.loc[(b, c)].reindex(range(1, 13)).fillna(0).to_numpy()
            if c in ("wheat", "cotton", "sugarcane", "fodder") and np.isfinite(wdc.get((b, c), np.nan)) \
                    and wdc.get((b, c), 0) > 0:
                tot = wdc[(b, c)]
                shape = m if m.sum() > 0 else ccf_m.loc[c].to_numpy().clip(min=0)
                m = tot * shape / shape.sum()
                gaez_used[(b, c)] = tot
            req[(b, c)] = m
    years = sorted(irb("crop_irrigation_water")["year"].unique())
    rows = []
    for (b, c), m in req.items():
        for y in years:
            for k in range(12):
                rows.append((c, b, y, k + 1, m[k] * 10 / DAYS[k + 1]))  # mm/month -> MCM/day per Mha
    w_irb = irb("crop_irrigation_water")
    w_pak = pd.DataFrame(rows, columns=w_irb.columns)
    w_afg = pd.concat([w_irb[w_irb["node"] == AFG1].assign(node=pb) for pb in AFG_PIECES.values()])
    water = pd.concat([w_irb[w_irb["node"].isin(foreign_copy)], w_afg, w_pak], ignore_index=True)
    ann = {k: v.sum() for k, v in req.items()}  # mm/yr = 10 x MCM/Mha

    # ---------------------------------------------------------------- land availability
    cult = zget("gaez3", "cult").set_index("zone")["value"] / 1e6
    grow = (ccf_m > 0)
    la_rows, peak = [], {}
    for b in pak:
        tot = area_irr.loc[b] + area_rf.loc[b]
        pm = max(float((tot * grow[m]).sum()) for m in range(1, 13))
        peak[b] = pm
        la_rows.append((b, max(cult[b], pm), "Mha"))
    la_irb = irb("land_availability")
    la_afg = la_irb[la_irb["node"] == AFG1]["value"].iloc[0]
    cs = {pb: cult[pb] for pb in AFG_PIECES.values()}; ssum = sum(cs.values())
    la = pd.concat([la_irb[la_irb["node"].isin(foreign_copy)],
                    pd.DataFrame([(pb, la_afg * cs[pb] / ssum, "Mha") for pb in AFG_PIECES.values()],
                                 columns=la_irb.columns),
                    pd.DataFrame(la_rows, columns=la_irb.columns)], ignore_index=True)

    # ---------------------------------------------------------------- bottom-up demand
    bu_irb = irb("bottom_up_crop_water_demand")
    bu_rows = [(b, float(sum(area_irr.loc[b, c] * ann[(b, c)] * 10 for c in CROPS)), "MCM/year") for b in pak]
    bu_afg = bu_irb[bu_irb["node"] == AFG1]["value"].iloc[0]
    irr_sh = {pb: area_irr.loc[pb].sum() for pb in AFG_PIECES.values()}; isum = sum(irr_sh.values())
    bu = pd.concat([bu_irb[bu_irb["node"].isin(foreign_copy)],
                    pd.DataFrame([(pb, bu_afg * irr_sh[pb] / isum, "MCM/year") for pb in AFG_PIECES.values()],
                                 columns=bu_irb.columns),
                    pd.DataFrame(bu_rows, columns=bu_irb.columns)], ignore_index=True)

    # ---------------------------------------------------------------- food demand (option A)
    fd_irb = irb("crop_food_demand")
    fyears = sorted(fd_irb["year"].unique())
    nat = fd_irb[fd_irb["node"].str.endswith("|PAKISTAN")].groupby(["crop", "year"])["value"].sum().unstack()
    pop_idx, pop_src = population_index(fyears, pak)
    idx = {}
    for c in CROPS:
        if c in ("pulses", "fodder") or c not in nat.index or nat.loc[c, 2015] <= 0:
            idx[c] = pop_idx
        else:
            idx[c] = (nat.loc[c] / nat.loc[c, 2015]).reindex(fyears).to_numpy()
    fd_rows = []
    base = {}
    for b in pak:
        for c in CROPS:
            d0 = (area_irr.loc[b, c] * yld.get((b, c, "I"), 0)
                  + area_rf.loc[b, c] * yld.get((b, c, "R"), 0)) * scal[c]
            base[(b, c)] = d0
            if d0 <= 1e-6:
                continue
            assert (b, c, "I") in yld, (b, c)  # food_demand.py keeps only pairs with irrigation_yield
            for y, f in zip(fyears, idx[c]):
                fd_rows.append((c, b, y, d0 * f, "kt"))
    fd_afg = []
    for pb in AFG_PIECES.values():
        for _, r in fd_irb[fd_irb["node"] == AFG1].iterrows():
            r = r.copy(); r["node"] = pb; r["value"] = r["value"] * afg_crop_share[(pb, r["crop"])]
            fd_afg.append(r)
    fd = pd.concat([fd_irb[fd_irb["node"].isin(foreign_copy)], pd.DataFrame(fd_afg),
                    pd.DataFrame(fd_rows, columns=fd_irb.columns)], ignore_index=True)

    # ---------------------------------------------------------------- emission factor
    ef_irb = irb("emission_factor")
    fert = pd.read_csv(CROPS_DIR / "raw" / "indus_fertilizer_dat.csv")
    emis = pd.read_csv(CROPS_DIR / "raw" / "fertilizer_emissions.csv")
    co2eq = emis[emis["out"] == "CO2eq"].set_index("fertilizer")["value"]
    fert["e"] = fert["value"] * fert["fertilizer"].map(co2eq).fillna(0)
    rate = fert.groupby(["region", "crop", "irrigation"])["e"].sum()
    ef_rows = []
    for b in pak:
        reg = FERT_REGION[prov[b]]
        for (r_, c, irr_), v in rate.items():
            if r_ == reg:
                ef_rows.append((b, c, irr_, v, "kgCO2eq/ha"))
    ef_afg = pd.concat([ef_irb[ef_irb["node"] == AFG1].assign(node=pb) for pb in AFG_PIECES.values()])
    ef = pd.concat([ef_irb[ef_irb["node"].isin(foreign_copy)], ef_afg,
                    pd.DataFrame(ef_rows, columns=ef_irb.columns)], ignore_index=True)

    # ---------------------------------------------------------------- write
    out.mkdir(parents=True, exist_ok=True)
    files = {"crop_input_data": crop_input, "crop_irrigation_water": water, "land_availability": la,
             "bottom_up_crop_water_demand": bu, "crop_food_demand": fd, "emission_factor": ef}
    for stem in list(files):
        files[stem] = files[stem].infer_objects()
    crop_input, water, la, bu, fd, ef = (files[k] for k in files)
    for stem, df in files.items():
        assert not df.isna().any().any(), stem
        df.to_csv(out / f"{stem}_IRBP.csv", index=False)
    for stem in ("crop_tech_data", "irr_tech_data"):
        shutil.copyfile(CROPS_DIR / f"{stem}_IRB.csv", out / f"{stem}_IRBP.csv")

    # irrigated area per node for the irrigation agent
    lg = z[z["source"] == "lgrip30"].pivot_table(index="zone", columns="variable", values="value") / 1e6
    gm = zget("gmia", "aei").set_index("zone")["value"] / 1e6
    ic = zget("gaez3", "irrcult").set_index("zone")["value"] / 1e6
    ia = pd.DataFrame({"node": basins["BCU_name"], "basin": basins["BASIN"]}).set_index("node")
    ia["spam2020_irr_harvested_Mha"] = area_irr.reindex(ia.index).sum(axis=1)
    ia["spam2020_rf_harvested_Mha"] = area_rf.reindex(ia.index).sum(axis=1)
    ia["lgrip30_irr_Mha"] = lg.get("irr", pd.Series(dtype=float)).reindex(ia.index)
    ia["lgrip30_rf_Mha"] = lg.get("rf", pd.Series(dtype=float)).reindex(ia.index)
    ia["gmia_aei_Mha"] = gm.reindex(ia.index)
    ia["gaez3_irr_cultivated_Mha"] = ic.reindex(ia.index)
    ia["crop_irr_land_2015_Mha"] = ci_pak[ci_pak["par"] == "crop_irr_land_2015"].groupby("node")["value"].sum() \
        .reindex(ia.index)
    ia.loc[ia["crop_irr_land_2015_Mha"].isna(), "crop_irr_land_2015_Mha"] = crop_input[
        crop_input["par"] == "crop_irr_land_2015"].groupby("node")["value"].sum()
    ia["net_irr_req_MCM_yr"] = bu.set_index("node")["value"].reindex(ia.index)
    ia = ia.fillna(0).reset_index()
    ia.to_csv(CROPS_DIR / "raw" / "crop_irrigated_area_by_node_IRBP.csv", index=False)

    # ---------------------------------------------------------------- QA
    qa_checks(z, basins, pak, nodes, area_irr, area_rf, cult, peak, la, crop_input, water, fd, bu, ef, ia,
              sum_ccf, req, gaez_used, pop_src, pet_note, files, out, ccf_m, yld, scal, base)
    Path(args.qa).parent.mkdir(parents=True, exist_ok=True)
    Path(args.qa).write_text("\n".join(qa) + "\n", encoding="utf-8")
    print("wrote", args.qa)


def hydrology_consistency(z, pak) -> str:
    """Compare the gridded ET0 / Peff used here with the hydrology agent's node files (H5).

    Both come from the same data and method (CWatM potevap and ISIMIP3b GFDL-ESM4 pr, ssp370,
    USDA-SCS Peff per cell). The crop build keeps its own gridded version because it weights
    each cell by the irrigated area of the crop, while the hydrology files are node-area means.
    """
    mine = z[(z["source"] == "clim") & z["zone"].isin(pak)]
    et0 = mine[mine["variable"] == "et0"].groupby("zone")["value"].sum()
    pe = mine[mine["variable"] == "peff"].groupby("zone")["value"].sum()
    if not PET_CSV.exists():
        return ("hydrology pet_monthly_IRBP.csv NOT FOUND -> own aggregation of CWatM potevap gfdl-esm4 ssp370"
                " 2015-2024 (FLAG: temporary fallback)")
    pet = pd.read_csv(PET_CSV)
    pet = pet[(pet["rcp"] == "7p0") & pet["year"].between(2015, 2024) & pet["node"].isin(pak)]
    h_et0 = pet.groupby(["node", "month"])["pet_mm"].mean().groupby("node").sum()
    r1 = (et0 / h_et0.reindex(et0.index))
    msg = (f"hydrology pet_monthly_IRBP.csv FOUND (same CWatM potevap source). Annual ET0 here (irrigated-area"
           f" weighted) / hydrology (node-area mean), 37 Pakistani nodes: median {r1.median():.3f},"
           f" range {r1.min():.2f}-{r1.max():.2f}")
    er = PET_CSV.parent / "effective_rain_clim_IRBP.csv"
    if er.exists():
        e = pd.read_csv(er)
        e = e[(e["rcp"] == "7p0") & e["node"].isin(pak)].groupby("node")["peff_mm"].sum()
        r2 = pe / e.reindex(pe.index)
        msg += (f"; annual Peff here (2015-2024, irrigated-weighted) / effective_rain_clim_IRBP (2015-2040, area mean):"
                f" median {r2.median():.3f}, range {r2.min():.2f}-{r2.max():.2f}")
    return msg


def population_index(fyears, pak):
    """Pakistan SSP2 population index (2015 = 1): node_population_IRBP.csv if present (H4), else
    the SSP v3 national series."""
    for p in NODE_POP:
        if p.exists():
            d = pd.read_csv(p)
            ncol = next(c for c in d.columns if c.lower() in ("node", "bcu_name"))
            vcol = next(c for c in d.columns if "total" in c.lower() or c.lower() in ("value", "population"))
            d = d[d[ncol].isin(pak) | d[ncol].astype(str).str.startswith(("PAK", "SD_", "PB_", "BA_"))]
            s = d.groupby("year")[vcol].sum()
            s = s.reindex(range(min(s.index), max(s.index) + 1)).interpolate()
            return (s.reindex(fyears) / s[2015]).to_numpy(), f"{p} (sum of Pakistani nodes)"
    d = pd.read_csv(SSP)
    d = d[(d["iso3"] == "PAK") & (d["variable"] == "Population") & (d["scenario"] == "SSP2")]
    s = d.set_index("year")["value"].sort_index()
    s = s.reindex(range(s.index.min(), s.index.max() + 1)).interpolate()
    return (s.reindex(fyears) / s[2015]).to_numpy(), \
        f"{SSP.name} SSP2 Pakistan (node_population_IRBP.csv not found; same national series as H4)"


def qa_checks(z, basins, pak, nodes, area_irr, area_rf, cult, peak, la, crop_input, water, fd, bu, ef, ia,
              sum_ccf, req, gaez_used, pop_src, pet_note, files, out, ccf_m, yld, scal, base):
    zz = lambda s, v: z[(z["source"] == s) & (z["variable"] == v)]  # noqa: E731
    tot_i, tot_r = area_irr.loc[pak].sum().sum(), area_rf.loc[pak].sum().sum()
    pak_i, pak_r = area_irr.loc["__PAKISTAN"].sum(), area_rf.loc["__PAKISTAN"].sum()
    log("== 1. Crop area, Pakistan (Mha, harvested)")
    log(f"37 Pakistani nodes: total {tot_i + tot_r:.2f} (irrigated {tot_i:.2f}, rainfed {tot_r:.2f})")
    log(f"Pakistan boundary, same grid: {pak_i + pak_r:.2f}  -> nodes/boundary = {(tot_i + tot_r) / (pak_i + pak_r):.3f}"
        " (target within 1 %)")
    ok = 22 <= tot_i + tot_r <= 23
    log(f"benchmark 22-23 Mha: {'PASS' if ok else 'CHECK'}; PBS 2014-15 total cropped {PBS_TOTAL_CROPPED}, "
        f"irrigated {PBS_IRRIGATED}, cultivated {PBS_CULTIVATED}")
    log(f"IRB 24-node crop_input_data Pakistan: 11.16 Mha (10.65 irr / 0.51 rf), GAEZ2000-based")
    log("by crop (irr / rf) vs PBS 2014-15 area:")
    for c in CROPS:
        a_i, a_r = area_irr.loc[pak, c].sum(), area_rf.loc[pak, c].sum()
        bench = AREA_BENCH.get(c)
        log(f"   {c:11s} {a_i:6.3f} / {a_r:6.3f} = {a_i + a_r:6.3f}" +
            (f"   PBS {bench:.3f}  ratio {(a_i + a_r) / bench:.2f}" if bench else ""))
    log("")
    log("== 2. Provincial shares of crop area (SPAM2020, 37 nodes by node province)")
    pv = pd.Series({b: p for b, p in zip(nodes["bcu"], nodes["province"])})
    sh = (area_irr.loc[pak].sum(axis=1) + area_rf.loc[pak].sum(axis=1)).groupby(pv.reindex(pak)).sum()
    cu = cult.reindex(pak).groupby(pv.reindex(pak)).sum()
    lgi = ia.set_index("node").loc[pak, "lgrip30_irr_Mha"].groupby(pv.reindex(pak)).sum()
    lgr = ia.set_index("node").loc[pak, "lgrip30_rf_Mha"].groupby(pv.reindex(pak)).sum()
    h10 = zz("spam2010", "H")
    h10 = h10[h10["zone"].isin(pak)].groupby("zone")["value"].sum().groupby(pv).sum() / 1e6
    log(f"{'prov':6s} {'SPAM20':>7s} {'share':>6s} {'SPAM10':>7s} {'share':>6s} {'GAEZcult':>8s} {'LGRIPirr':>8s} {'LGRIPrf':>8s}")
    for p_ in sh.index:
        log(f"{p_:6s} {sh[p_]:7.2f} {sh[p_] / sh.sum():6.1%} {h10.get(p_, 0):7.2f} {h10.get(p_, 0) / h10.sum():6.1%} "
            f"{cu[p_]:8.2f} {lgi.get(p_, 0):8.2f} {lgr.get(p_, 0):8.2f}")
    log("PBS provincial land-use / crop-area tables are NOT on disk (spec 03 gap 1): the 10 % provincial"
        " check against PBS cannot be run. SPAM2020 vs SPAM2010 provincial shares shown as a consistency"
        " check (both are PBS/Agricultural-Census-constrained at province level by construction).")
    log("")
    log("== 3. Yields: file value x sum(ccf) = annual yield (kg/ha); Pakistan area-weighted, vs PBS 2014-15")
    pbs_y = {"wheat": 2726, "rice": 2422 / 0.67, "cotton": 6817 / 2.961, "sugarcane": 55062, "maize": 4323}
    ci = crop_input[crop_input["node"].isin(pak)]
    for c in CROPS:
        row = []
        for par, apar in (("irrigation_yield", "crop_irr_land_2015"), ("rain-fed_yield", "crop_rainfed_land_2015")):
            y = ci[(ci["crop"] == c) & (ci["par"] == par)].set_index("node")["value"] * sum_ccf[c]
            a = ci[(ci["crop"] == c) & (ci["par"] == apar)].set_index("node")["value"].reindex(y.index).fillna(0)
            row.append(f"{(y * a).sum() / a.sum():8.0f}" if a.sum() > 0 else f"{'-':>8s}")
        log(f"   {c:11s} irr {row[0]}  rf {row[1]}  scalar {scal[c]:.2f}"
            + (f"   PBS/FAO avg {pbs_y[c]:.0f}" if c in pbs_y else ""))
    log(f"sum(ccf) used (crop_tech_data_IRBP = IRB copy): " + ", ".join(f"{c} {sum_ccf[c]:.2f}" for c in CROPS))
    irb_ci = pd.read_csv(CROPS_DIR / "crop_input_data_IRB.csv")
    irb_ci = irb_ci[irb_ci["node"].str.endswith("|PAKISTAN")]
    log("IRB parity (yields, NOT the same method: IRB = GAEZ v3 potential yield, R-calibrated): IRB Pakistan"
        " area-weighted annual irrigated yield (x sum ccf):")
    for c in CROPS:
        y = irb_ci[(irb_ci["crop"] == c) & (irb_ci["par"] == "irrigation_yield")].set_index("node")["value"]
        a = irb_ci[(irb_ci["crop"] == c) & (irb_ci["par"] == "crop_irr_land_2015")].set_index("node")["value"]
        a = a.reindex(y.index).fillna(0)
        log(f"   {c:11s} IRB {((y * a).sum() / a.sum() * sum_ccf[c]) if a.sum() > 0 else float('nan'):8.0f}")
    log("")
    log("== 4. Food demand (option A): 2015 demand / 2015 production = 1.00 by construction")
    f15 = fd[(fd["year"] == 2015) & fd["node"].isin(pak)].groupby("crop")["value"].sum()
    irb_fd = pd.read_csv(CROPS_DIR / "crop_food_demand_IRB.csv")
    irb15 = irb_fd[(irb_fd["year"] == 2015) & irb_fd["node"].str.endswith("|PAKISTAN")].groupby("crop")["value"].sum()
    f60 = fd[(fd["year"] == 2060) & fd["node"].isin(pak)].groupby("crop")["value"].sum()
    for c in CROPS:
        prod = sum(v for (b, cc), v in base.items() if cc == c)
        log(f"   {c:11s} D2015 {f15.get(c, 0):9.0f} kt  prod {prod:9.0f}  ratio {f15.get(c, 0) / prod if prod else 0:.3f}"
            f"   IRB D2015 {irb15.get(c, 0):9.0f}   D2060 {f60.get(c, 0):9.0f}")
    log(f"growth index: IRB PAKISTAN national trend per crop; pulses and fodder: population index from {pop_src}")
    log(f"demand rows: {len(fd)}, nodes {fd['node'].nunique()} (Pakistani {fd['node'].isin(pak).groupby(fd['node']).first().sum()})")
    log("")
    log("== 5. Land availability (Mha): max(GAEZ v3 cultivated 2000, peak-month crop area)")
    las = la.set_index("node")["value"]
    log(f"Pakistan sum: {las.reindex(pak).sum():.2f} (GAEZ cultivated {cult.reindex(pak).sum():.2f}; PBS cultivated "
        f"{PBS_CULTIVATED}; LGRIP30 cropland {ia.set_index('node').loc[pak, ['lgrip30_irr_Mha', 'lgrip30_rf_Mha']].sum().sum():.2f}; IRB 19.29)")
    nb = sum(peak[b] > cult[b] for b in pak)
    log(f"nodes where the peak-month area sets the value: {nb} / 37")
    worst = max(pak, key=lambda b: peak[b] / las[b] if las[b] > 0 else 0)
    log(f"feasibility peak-month area <= 1.2 x land_availability: max ratio {peak[worst] / las[worst]:.3f} ({worst}) -> "
        f"{'PASS' if all(peak[b] <= 1.2 * las[b] + 1e-9 for b in pak) else 'FAIL'}")
    # IRB parity, identical method (GAEZ cultivated on old polygons) -- informational
    irb_la = pd.read_csv(CROPS_DIR / "land_availability_IRB.csv").set_index("node")["value"]
    par = []
    for pid, bcu in CROSSWALK.items():
        if pid.startswith("PAK"):
            v = cult.get(f"OLD:{pid}", np.nan)
            par.append(f"{pid} {v:.2f}/{irb_la[bcu]:.2f}")
    log("IRB parity, GAEZ cultivated recomputed on the OLD IRB polygons / IRB land_availability (R used the"
        " extended Indus_irrigated_bcu polygons and max(cult, crop area), so not identical): " + "; ".join(par))
    log("")
    log("== 6. Crop water requirement (net, mm/yr = 10 x MCM/Mha), Pakistan, weighted by irrigated area")
    log(pet_note)
    for c in CROPS:
        a = area_irr.loc[pak, c]
        v = pd.Series({b: req[(b, c)].sum() for b in pak})
        g = sum(1 for b in pak if (b, c) in gaez_used)
        log(f"   {c:11s} {(v * a).sum() / a.sum() if a.sum() > 0 else v.mean():7.0f} mm/yr  (range {v.min():.0f}-{v.max():.0f};"
            f" GAEZ v4 wdc used in {g} nodes)")
    pot = zz("gaez4", "wdc"); pot = pot[(pot["crop"] == "vegetables")].set_index("zone")["value"]
    a = area_irr.loc[pak, "vegetables"]
    log(f"   check: GAEZ v4 white-potato wdc (Pakistan, veg-irrigated weighted) {(pot.reindex(pak).fillna(0) * a).sum() / a.sum():.0f}"
        " mm/cycle vs computed vegetables above")
    rw = pd.read_csv(CROPS_DIR / "crop_irrigation_water_IRB.csv")
    rw = rw[rw["year"] == 2010].assign(a=lambda d: d["value"] * d["time"].map(DAYS) / 10)
    rw = rw[rw["node"].str.endswith("|PAKISTAN")].groupby(["crop", "node"])["a"].sum()
    log("IRB (R, GAMS-calibrated) Pakistani nodes, mm/yr, mean over nodes: " + ", ".join(
        f"{c} {rw.xs(c).mean():.0f}" for c in CROPS if c in rw.index.get_level_values(0)))
    log("NOTE: the R calibration factor (calibrated / raw) is 0.25 for almost every crop in PAK_1-3, 7-10, 12"
        " (the lower bound of water_calib.gms), 1.3-1.95 in PAK_4. It is a bound artefact, so it is NOT applied;"
        " IRBP requirements are physical net requirements (3-5x IRB in Punjab). The irrigation floor (irrigation"
        " agent) is the withdrawal calibration.")
    log("")
    log("== 7. Bottom-up net irrigation requirement vs irrigated area")
    bus = bu.set_index("node")["value"]
    bu_irb = pd.read_csv(CROPS_DIR / "bottom_up_crop_water_demand_IRB.csv")
    bu_irb_pak = bu_irb.loc[bu_irb["node"].str.endswith("|PAKISTAN"), "value"].sum()
    log(f"Pakistan: {bus.reindex(pak).sum() / 1000:.1f} km3/yr net (IRB 24-node Pakistan: "
        f"{bu_irb_pak / 1000:.1f}"
        " km3/yr). Withdrawal floor comparison: historical_irrigation_withdrawals_IRBP (irrigation agent) "
        + ("present" if (CROPS_DIR / "historical_irrigation_withdrawals_IRBP.csv").exists() else "NOT YET PRESENT"))
    hw = CROPS_DIR / "historical_irrigation_withdrawals_IRBP.csv"
    if hw.exists():
        h = pd.read_csv(hw)
        h = h.assign(a=h["value"] * h["time"].map(DAYS)).groupby("node")["a"].sum()  # MCM/yr (unscaled file)
        r = (bus.reindex(pak) / h.reindex(pak)).replace([np.inf], np.nan)
        log(f"historical_irrigation_withdrawals_IRBP (file values, before the config floor scaling): Pakistan "
            f"{h.reindex(pak).sum() / 1000:.1f} km3/yr; bottom-up net / withdrawal = {bus.reindex(pak).sum() / h.reindex(pak).sum():.2f}"
            f" (IRB 10-25 %); per node median {r.median():.2f}, range {r.min():.2f}-{r.max():.2f}; nodes > 1.0: "
            + ", ".join(f"{b} {v:.2f}" for b, v in r[r > 1].items()))
    log("")
    log("== 8. File completeness (every file common.py reads as <stem>_IRBP.csv)")
    bc = set(basins["BCU_name"])
    for stem in ["crop_input_data", "crop_irrigation_water", "land_availability", "bottom_up_crop_water_demand",
                 "crop_food_demand", "emission_factor", "crop_tech_data", "irr_tech_data",
                 "irrigation_demand_growth", "historical_irrigation_withdrawals"]:
        p = out / f"{stem}_IRBP.csv"
        if not p.exists():
            log(f"   {stem:34s} MISSING (owner: irrigation agent)" if stem in (
                "irrigation_demand_growth", "historical_irrigation_withdrawals") else f"   {stem:34s} MISSING")
            continue
        d = pd.read_csv(p)
        irbd = pd.read_csv(CROPS_DIR / f"{stem}_IRB.csv")
        cols_ok = list(d.columns) == list(irbd.columns)
        msg = f"   {stem:34s} rows {len(d):5d}  cols {'same as IRB' if cols_ok else 'DIFFER ' + str(list(d.columns))}"
        if "node" in d.columns:
            nn = set(d["node"]); extra = nn - bc
            msg += f"  nodes {len(nn)}/49" + (f" UNKNOWN {sorted(extra)}" if extra else "")
        msg += f"  NaN {int(d.isna().sum().sum())}"
        log(msg)
    ccf_sum = ccf_m.clip(lower=0).sum(axis=1)
    log("crop_tech_data_IRBP.csv present -> annual_yield_factor = sum(ccf) (not 1.0): "
        + ", ".join(f"{c} {ccf_sum[c]:.2f}" for c in CROPS))
    ci = crop_input
    miss = []
    for b in pak:
        for c in CROPS:
            for apar, ypar in (("crop_irr_land_2015", "irrigation_yield"), ("crop_rainfed_land_2015", "rain-fed_yield")):
                a = ci[(ci["node"] == b) & (ci["crop"] == c) & (ci["par"] == apar)]["value"].sum()
                y = ci[(ci["node"] == b) & (ci["crop"] == c) & (ci["par"] == ypar)]["value"]
                if a > 0 and (y.empty or y.iloc[0] <= 0):
                    miss.append((b, c, ypar, a))
    log(f"area > 0 without a yield (capacity would be lost): {len(miss)} {miss[:5]}")
    wn = set(zip(water["crop"], water["node"]))
    lost = [(b, c) for b in pak for c in CROPS
            if ci[(ci["node"] == b) & (ci["crop"] == c) & (ci["par"] == "crop_irr_land_2015")]["value"].sum() > 0
            and (c, b) not in wn]
    log(f"irrigated area > 0 without a water requirement row: {len(lost)}")
    sup = set(zip(ci.loc[ci["par"] == "irrigation_yield", "crop"], ci.loc[ci["par"] == "irrigation_yield", "node"]))
    dropped = [(c, n) for c, n in zip(fd["crop"], fd["node"]) if (c, n) not in sup]
    log(f"food-demand rows that food_demand.py would drop (no irrigation_yield): {len(set(dropped))} {sorted(set(dropped))[:6]}")
    log("")
    log("== 9. AFG_1 split (gomal 101 / kurram 102), foreign rows")
    for stem, df in files.items():
        if "node" not in df.columns:
            continue
        irbd = pd.read_csv(CROPS_DIR / f"{stem}_IRB.csv")
        f_new = df[~df["node"].str.endswith("|PAKISTAN") & ~df["node"].isin(AFG_PIECES.values())]
        f_old = irbd[~irbd["node"].str.endswith("|PAKISTAN") & (irbd["node"] != AFG1)]
        same = f_new.reset_index(drop=True).equals(f_old.reset_index(drop=True))
        a_new = df[df["node"].isin(AFG_PIECES.values())]
        a_old = irbd[irbd["node"] == AFG1]
        if stem in ("crop_input_data",):
            ext = a_new[a_new["par"].str.startswith("crop_")]["value"].sum(), a_old[a_old["par"].str.startswith("crop_")]["value"].sum()
        elif stem in ("land_availability", "bottom_up_crop_water_demand", "crop_food_demand"):
            ext = a_new["value"].sum(), a_old["value"].sum()
        else:
            ext = None
        log(f"   {stem:30s} foreign rows identical to IRB: {same}" +
            (f"; AFG pieces sum {ext[0]:.4f} vs AFG_1 {ext[1]:.4f}" if ext else "; AFG pieces = AFG_1 copies"))
    log("")
    log("== 10. Irrigated area per node (Mha) -> raw/crop_irrigated_area_by_node_IRBP.csv")
    log(ia[ia["node"].isin(pak)][["node", "basin", "spam2020_irr_harvested_Mha", "lgrip30_irr_Mha", "gmia_aei_Mha",
                                   "net_irr_req_MCM_yr"]].round(3).to_string(index=False))
    t = ia[ia["node"].isin(pak)].sum(numeric_only=True)
    log(f"Pakistan: SPAM2020 irr harvested {t['spam2020_irr_harvested_Mha']:.2f}, LGRIP30 irr (physical) "
        f"{t['lgrip30_irr_Mha']:.2f}, GMIA AEI {t['gmia_aei_Mha']:.2f}, PBS irrigated 19.28")
    log("")
    log("== Flagged assumptions")
    for s in [
        "SPAM2020 harvested areas used under the label 2015 (no PBS rescaling); cotton 2020 is well below 2014-15.",
        "'fodder' = SPAM oilseeds + tobacco + REST (not real fodder); real fodder (PBS area + feed demand) later (D4).",
        "Yields: SPAM2010 actual yields (production/harvested area) / sum(ccf), national scalar to FAO/PBS 2014-15"
        " (clip 0.5-1.5) applied to the national mean YIELD of wheat, rice, cotton, sugarcane, maize; benchmarks for pulses, vegetables, fruit are approximate. Unit label kept 'kton DW/ Mha'"
        " for schema parity but values are fresh-weight FAO units (seed cotton, paddy).",
        "Water requirement: GAEZ v4 wdcHi for wheat/cotton/sugarcane/fodder(alfalfa proxy); kc x ET0 - Peff for"
        " maize/rice/pulses/fruit/vegetables (no paddy percolation); ET0/P = CWatM potevap + ISIMIP3b pr,"
        " gfdl-esm4 ssp370 2015-2024, aggregated here on the 5' grid with irrigated-area weights (same source and"
        " Peff formula as the hydrology agent's pet_monthly / effective_rain files, see check 6);"
        " values constant over 2010-2060 like IRB; no R/GAMS calibration ratio.",
        "Foreign nodes keep the IRB (GAEZ 2000, R-calibrated) values: method differs from the Pakistani nodes.",
        "Emission factor: PK-GB and PK-JK use the NWFP rates as a proxy; PK-IS uses NWFP (spec 03).",
    ]:
        log(" - " + s)


if __name__ == "__main__":
    main()
