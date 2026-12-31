"""Municipal / manufacturing demand, desalination and socioeconomic groups for IRBP.

Tier B of spec 05 (the harmonised ``water_use_ssp2_*.Rda`` grids and the IIASA
national manufacturing CSVs are not available, so Tier A cannot be run). All 49
IRBP nodes are rebuilt from the node population table written by
``build_node_population_IRBP.py`` (ruling H4). Defaults are decision D5.

Writes (``data/water/``)
------------------------
demands/harmonized/IRBP/
  ssp2_regional_{urban_withdrawal2,urban_return2,rural_withdrawal,rural_return,
  manufacturing_withdrawal,manufacturing_return}_baseline.csv   MCM/yr
  ssp2_regional_{urban,rural}_{connection,treatment}_rate_baseline.csv,
  ssp2_regional_urban_recycling_rate_baseline.csv                fractions
  ssp2_m_water_demands.csv   monthly (only read when context.time != year)
  Wide files: first column (empty header) = year, 2010-2100 in 5-year steps,
  one column per BCU_name in the order of basins_by_region_simpl_IRBP.csv.
  Every file has the same years, because demands.py stacks them into one
  xarray Dataset and fills gaps with 0.
monthly/sectoral_monthly_profile_IRBP.csv      copy of the IRB flat profile
infrastructure/projected_desalination_potential_km3_year_IRBP.csv
infrastructure/historical_capacity_desalination_km3_year_IRBP.csv
crops/population_group_IRBP.csv, crops/gdp_per_capita_group_IRBP.csv
delineation/provincial_v1_2/qa/qa_demand_IRBP.txt

Method
------
- Domestic: urban (rural) withdrawal = urban (rural) population x lpcd x 365e-9
  MCM. Pakistani nodes: default 160 l/person/day for both (decision D5a,
  2026-12-18: the AQUASTAT-implied level); ``--lpcd 84`` gives the old
  IRB-implied level. Foreign nodes: ``--lpcd-foreign`` (default 84, unchanged;
  ``--lpcd-foreign same`` = the Pakistani values, the behaviour before 2026-12-28).
- ``demands/harmonized/IRBP/build_info.yaml`` records the SSP and the lpcd values;
  the multisector-pak workflow checks the SSP against ``nexus.ssp``.
- Returns = withdrawal x the IRB Pakistani return ratio of the same sector and
  year (sum of IRB PAK return / withdrawal columns; flat after 2070).
- Manufacturing (Pakistan): national withdrawal = 1.4 km3 in 2010 (AQUASTAT 2008
  industrial withdrawal) x (GDP|PPP(y) / GDP|PPP(2010)) ** 0.5 (SSP v3 OECD
  ENV-Growth 2023), allocated to the 37 nodes by urban population (D5).
  Foreign nodes: urban population x the Pakistani manufacturing withdrawal per
  urban person of the same year (flagged).
- Rates: the IRB values of the node's region (identical for all columns of a
  region in IRB), interpolated to 5-year steps, flat after 2070.
- Monthly: annual x days-in-month / 365 (the IRB flat profile), stored as
  MCM/day x (1/30) scaling so that demands.py's ``value *= 30`` gives the exact
  monthly volume.
- Desalination potential (bound on ``extract_salinewater_basin``, km3/yr):
  national = the IRB Pakistani 2020 total (0.164 km3/yr) held flat (D5;
  ``--desal-national 0.9`` for the Karachi-gap case), allocated to the coastal
  nodes SD_Karachi, BA_Makran, BA_HingolHub, SD_KotriLB by the gridded urban
  population of their coastal districts; explicit 0 for all other nodes
  (a node missing from the file gets an unlimited bound). No ``rcp`` column, so
  the same values apply to every RCP.
- Historical desalination capacity: 0 for every node (no verified plant data;
  flagged), in the reader schema ``BCU_name,year,tec_type,cap_km3_year``.
- Groups: population = node population summed by REGION (SSP2); GDP per capita
  = SSP v3 GDP|PPP per capita (OECD ENV-Growth 2023, USD2017 PPP; AFG from IIASA
  GDP 2023 / IIASA-WiC population).
"""

from __future__ import annotations

import argparse
import calendar
from pathlib import Path

import numpy as np
import pandas as pd

PKG = Path(__file__).resolve().parents[4]
WATER = PKG / "data" / "water"
IRB_DEM = WATER / "demands/harmonized/IRB"
RAW = Path("C:/Users/IST/Documents/WIT-WORK/raw_data/IRBP")
QA = WATER / "delineation/provincial_v1_2/qa"

YEARS = list(range(2010, 2101, 5))
DEMAND_VARS = ["urban_withdrawal2", "urban_return2", "rural_withdrawal", "rural_return",
               "manufacturing_withdrawal", "manufacturing_return"]
RATE_VARS = ["urban_connection_rate", "rural_connection_rate", "urban_treatment_rate",
             "rural_treatment_rate", "urban_recycling_rate"]
REGION_IRB_COL = {"PAKISTAN": "13|PAKISTAN", "INDIA_WEST": "10|INDIA_WEST",
                  "INDIA_EAST": "9|INDIA_EAST", "AFGHAN_NORTH": "2|AFGHAN_NORTH",
                  "AFGHAN_SOUTH": "1|AFGHAN_SOUTH", "CHINA": "4|CHINA"}
COUNTRY_ISO = {"PAKISTAN": "PAK", "AFGHAN_NORTH": "AFG", "AFGHAN_SOUTH": "AFG",
               "CHINA": "CHN", "INDIA_WEST": "IND", "INDIA_EAST": "IND"}
COASTAL_NODES = ["SD_Karachi", "BA_Makran", "BA_HingolHub", "SD_KotriLB"]
MCM_PER_PERSON_LPCD = 365e-9  # persons x l/day -> MCM/yr
# Karachi supply benchmarks (spec 05 section 4; literature, to be replaced by the
# curated canal CSV of the irrigation agent): km3/yr
KARACHI_SUPPLY = {"KB Feeder / Keenjhar (IRSA ~1 200 cusecs)": 1.07,
                  "Hub dam / Hub canal (~100 MGD)": 0.166,
                  "K-IV phase 1 (+260 MGD, not yet in service)": 0.43}
AQUASTAT = {"municipal": 9.65, "industrial": 1.4}  # km3/yr, Pakistan 2008


def wide(df_long, value, order):
    t = df_long.pivot(index="year", columns="BCU_name", values=value)[order]
    t.index.name = None
    return t


def interp_years(s: pd.Series, years=YEARS) -> pd.Series:
    """Linear interpolation on the year index, flat outside the data range."""
    x = s.index.values.astype(float)
    return pd.Series(np.interp(years, x, s.values.astype(float)), index=years)


def ssp_series(ext, iso, variable, model, scen):
    s = ext[(ext.iso3 == iso) & (ext.variable == variable) & (ext.model == model)]
    hist = s[s.scenario == "Historical Reference"].set_index("year").value
    fut = s[s.scenario == scen].set_index("year").value
    return fut.combine_first(hist).sort_index()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--population", type=Path, default=WATER / "demands/node_population_IRBP.csv")
    ap.add_argument("--weights", type=Path, default=QA / "node_district_popweights_IRBP.csv")
    ap.add_argument("--ssp-extract", type=Path, default=RAW / "ssp_database/pakistan_ssp_extract.csv")
    ap.add_argument("--ssp", default="SSP2", help="population/GDP scenario (file names stay ssp2_*)")
    ap.add_argument("--lpcd", type=float, default=160.0,
                    help="Pakistan domestic l/person/day (160 = D5a, AQUASTAT; 84 = old IRB-implied)")
    ap.add_argument("--lpcd-rural", type=float, default=None, help="Pakistan rural l/person/day (default = --lpcd)")
    ap.add_argument("--lpcd-foreign", default="84",
                    help="l/person/day at foreign nodes (default 84); 'same' = the Pakistani values")
    ap.add_argument("--mfg-2010-km3", type=float, default=AQUASTAT["industrial"])
    ap.add_argument("--mfg-gdp-elasticity", type=float, default=0.5)
    ap.add_argument("--desal-national", type=float, default=None,
                    help="national desalination potential, km3/yr (default: IRB PAK 2020 total, 0.164)")
    ap.add_argument("--out-root", type=Path, default=WATER)
    a = ap.parse_args(argv)
    lpcd_u, lpcd_r = a.lpcd, (a.lpcd_rural if a.lpcd_rural is not None else a.lpcd)

    keys = pd.read_csv(WATER / "delineation/basins_by_region_simpl_IRBP.csv")
    order = list(keys.BCU_name)
    bcu2reg = dict(zip(keys.BCU_name, keys.REGION))
    bcu2node = dict(zip(keys.BCU_name, keys.BASIN))
    pop = pd.read_csv(a.population)
    pop = pop[(pop.ssp == a.ssp) & pop.year.isin(YEARS)].copy()
    assert set(pop.BCU_name) == set(order) and len(pop) == 49 * len(YEARS)
    ext = pd.read_csv(a.ssp_extract)
    qa = []

    # ------------------------------------------------------------ return ratios (IRB PAK)
    irb = {v: pd.read_csv(IRB_DEM / f"ssp2_regional_{v}_baseline.csv", index_col=0)
           for v in DEMAND_VARS + RATE_VARS}
    pakcols = lambda t: [c for c in t.columns if c.endswith("|PAKISTAN")]  # noqa: E731
    ratio = {}
    for sec, (w_, r_) in {"urban": ("urban_withdrawal2", "urban_return2"),
                          "rural": ("rural_withdrawal", "rural_return"),
                          "manufacturing": ("manufacturing_withdrawal", "manufacturing_return")}.items():
        rr = irb[r_][pakcols(irb[r_])].sum(axis=1) / irb[w_][pakcols(irb[w_])].sum(axis=1)
        ratio[sec] = interp_years(rr)
    qa.append("Return ratios (IRB PAK columns, return/withdrawal; flat after 2070): "
              + "; ".join(f"{k} {v[2010]:.3f}->{v[2070]:.3f}" for k, v in ratio.items()))

    # ------------------------------------------------------------ manufacturing national
    gdp = ssp_series(ext, "PAK", "GDP|PPP", "OECD ENV-Growth 2023", a.ssp)
    gdp = interp_years(gdp[gdp.index >= 2010])
    mfg_nat = a.mfg_2010_km3 * 1e3 * (gdp / gdp[2010]) ** a.mfg_gdp_elasticity  # MCM/yr
    pk = pop[pop.region == "PAKISTAN"]
    urb_nat = pk.groupby("year").urban.sum()
    mfg_per_urb = mfg_nat / urb_nat  # MCM per urban person

    d = pop.copy()
    is_pak = d.region == "PAKISTAN"
    if str(a.lpcd_foreign).lower() == "same":
        f_u, f_r = lpcd_u, lpcd_r
    else:
        f_u = f_r = float(a.lpcd_foreign)
    d["lpcd_u"] = np.where(is_pak, lpcd_u, f_u)
    d["lpcd_r"] = np.where(is_pak, lpcd_r, f_r)
    d["urban_withdrawal2"] = d.urban * d.lpcd_u * MCM_PER_PERSON_LPCD
    d["rural_withdrawal"] = d.rural * d.lpcd_r * MCM_PER_PERSON_LPCD
    d["manufacturing_withdrawal"] = d.urban * d.year.map(mfg_per_urb)
    d["urban_return2"] = d.urban_withdrawal2 * d.year.map(ratio["urban"])
    d["rural_return"] = d.rural_withdrawal * d.year.map(ratio["rural"])
    d["manufacturing_return"] = d.manufacturing_withdrawal * d.year.map(ratio["manufacturing"])

    out = a.out_root / "demands/harmonized/IRBP"
    out.mkdir(parents=True, exist_ok=True)
    tables = {}
    for v in DEMAND_VARS:
        t = wide(d, v, order)
        tables[v] = t
        t.to_csv(out / f"ssp2_regional_{v}_baseline.csv")
    for v in RATE_VARS:
        src = irb[v]
        cols = {}
        for b in order:
            reg = bcu2reg[b]
            col = REGION_IRB_COL[reg]
            same = src[[c for c in src.columns if c.endswith("|" + reg)]]
            assert np.allclose(same.values, same[[col]].values), f"{v}: IRB {reg} columns differ"
            cols[b] = interp_years(src[col])
        t = pd.DataFrame(cols)[order]
        tables[v] = t
        t.to_csv(out / f"ssp2_regional_{v}_baseline.csv")
    info = {"ssp": a.ssp, "lpcd_pakistan_urban": lpcd_u, "lpcd_pakistan_rural": lpcd_r,
            "lpcd_foreign_urban": f_u, "lpcd_foreign_rural": f_r}
    (out / "build_info.yaml").write_text(
        "# Written by build_demands_IRBP.py; the multisector-pak workflow checks ssp against nexus.ssp.\n"
        "# File names stay ssp2_* whatever the SSP.\n"
        + "".join(f"{k}: {v}\n" for k, v in info.items()))

    # ------------------------------------------------------------ monthly
    prof = pd.read_csv(WATER / "monthly/sectoral_monthly_profile_IRB.csv")
    (a.out_root / "monthly").mkdir(exist_ok=True)
    prof.to_csv(a.out_root / "monthly/sectoral_monthly_profile_IRBP.csv", index=False)
    rows = []
    for v, sec, typ in [("urban_withdrawal2", "urban", "withdrawal"), ("urban_return2", "urban", "return"),
                        ("rural_withdrawal", "rural", "withdrawal"), ("rural_return", "rural", "return"),
                        ("manufacturing_withdrawal", "industry", "withdrawal"),
                        ("manufacturing_return", "industry", "return")]:
        psec = "manufacturing" if sec == "industry" else sec
        sh = prof[(prof.sector == psec) & (prof.type == typ)].set_index("month").share
        assert len(sh) == 12 and abs(sh.sum() - 1) < 1e-6
        lg = tables[v].stack().rename("annual").reset_index()
        lg.columns = ["year", "pid", "annual"]
        for m, s in sh.items():
            rows.append(lg.assign(scenario=a.ssp, sector=sec, type=typ, month=str(m),
                                  value=lg.annual * s / 30.0, units="mcm_per_day"))
    mdf = pd.concat(rows)[["scenario", "sector", "type", "pid", "year", "month", "value", "units"]]
    mdf.to_csv(out / "ssp2_m_water_demands.csv", index=False)

    # ------------------------------------------------------------ desalination
    infra = a.out_root / "infrastructure"
    irb_des = pd.read_csv(WATER / "infrastructure/projected_desalination_potential_km3_year_IRB.csv")
    irb_pak = irb_des[irb_des.BCU_name.str.endswith("|PAKISTAN")].groupby("year").desal_km3_year.sum()
    nat_des = a.desal_national if a.desal_national is not None else float(irb_pak[2020])
    w = pd.read_csv(a.weights)
    ucol = [c for c in w.columns if c.startswith("ghs_urban_")][0]
    key = w[w.coastal & w.node.isin(COASTAL_NODES)].groupby("node")[ucol].sum().reindex(COASTAL_NODES).fillna(0)
    share = key / key.sum()
    dyears = list(range(2020, 2111, 5))
    proj = pd.DataFrame([(b, y, nat_des * share.get(bcu2node[b], 0.0)) for b in order for y in dyears],
                        columns=["BCU_name", "year", "desal_km3_year"])
    proj.to_csv(infra / "projected_desalination_potential_km3_year_IRBP.csv", index=False)
    hist = pd.DataFrame([(b, y, t, 0.0) for b in order for y in (2010, 2015, 2020)
                         for t in ("membrane", "distillation")],
                        columns=["BCU_name", "year", "tec_type", "cap_km3_year"])
    hist.to_csv(infra / "historical_capacity_desalination_km3_year_IRBP.csv", index=False)

    # ------------------------------------------------------------ groups
    grp = pop.groupby(["region", "year"]).total.sum().rename("value").reset_index()
    grp.to_csv(a.out_root / "crops/population_group_IRBP.csv", index=False)
    g_rows = []
    for reg in sorted(set(keys.REGION)):
        iso = COUNTRY_ISO[reg]
        gpc = ssp_series(ext, iso, "GDP|PPP [per capita]", "OECD ENV-Growth 2023", a.ssp)
        src = "OECD ENV-Growth 2023 GDP|PPP per capita"
        if gpc.empty:
            g = ssp_series(ext, iso, "GDP|PPP", "IIASA GDP 2023", a.ssp)
            p = ssp_series(ext, iso, "Population", "IIASA-WiC POP 2023", a.ssp)
            gpc = (g * 1e3 / p).dropna()  # bn USD / M persons -> USD/person
            src = "IIASA GDP 2023 / IIASA-WiC POP 2023"
        gpc = interp_years(gpc[gpc.index >= 2010].dropna())
        g_rows += [(reg, y, gpc[y]) for y in YEARS]
        qa.append(f"GDP per capita {reg} ({iso}): {src}; 2020 {gpc[2020]:.0f}, 2050 {gpc[2050]:.0f} USD2017 PPP")
    pd.DataFrame(g_rows, columns=["region", "year", "value"]).to_csv(
        a.out_root / "crops/gdp_per_capita_group_IRBP.csv", index=False)

    # ------------------------------------------------------------ QA
    write_qa(a, pop, d, tables, mfg_nat, ratio, nat_des, share, irb_pak, qa, lpcd_u, lpcd_r, keys)


def write_qa(a, pop, d, tables, mfg_nat, ratio, nat_des, share, irb_pak, notes, lpcd_u, lpcd_r, keys):
    L = []
    P = L.append
    P(f"qa_demand_IRBP.txt  (build_node_population_IRBP.py + build_demands_IRBP.py; ssp={a.ssp}, "
      f"lpcd urban {lpcd_u:g} / rural {lpcd_r:g})")
    P("=" * 100)
    allpop = pd.read_csv(a.population)
    nat = pd.read_csv(WATER / "crops/Pakistan_country_population_all_SSP.csv")
    P("\n[1] Population: sum of the 37 PAK nodes vs the national anchor (country file 2025-2100; "
      "SSP v3 Historical Reference 2010-2020)")
    for ssp in ["SSP1", "SSP2"]:
        s = allpop[(allpop.ssp == ssp) & (allpop.region == "PAKISTAN")].groupby("year").total.sum()
        n = nat[nat.ssp == ssp].set_index("year").population
        dev = ((s.reindex(n.index) / n - 1).abs().max())
        P(f"  {ssp}: 2010 {s[2010]/1e6:.2f}  2020 {s[2020]/1e6:.2f}  2025 {s[2025]/1e6:.2f} (anchor "
          f"{n[2025]/1e6:.2f})  2050 {s[2050]/1e6:.2f} (anchor {n[2050]/1e6:.2f})  2100 {s[2100]/1e6:.2f}; "
          f"max |dev| 2025-2100 = {dev:.2e}")
    nodes = sorted(set(allpop.node))
    P(f"  nodes per ssp/year: {allpop.groupby(['ssp','year']).node.nunique().unique().tolist()} (49 expected); "
      f"NaN: {int(allpop.isna().sum().sum())}; ssps: {sorted(allpop.ssp.unique())}")
    p25 = pop[pop.year == 2025].set_index("node")
    P("\n[2] Check points, SSP2 2025 (total M, urban share)")
    cities = {"SD_Karachi": "Karachi", "PAK_9_PB": "Lahore+Gujranwala", "PAK_3_PB": "Faisalabad",
              "PAK_12_PB": "Rawalpindi", "PAK_12_IS": "Islamabad", "PAK_3_SP": "Multan",
              "PAK_4_SD": "Hyderabad", "PAK_7_KP": "Peshawar", "BA_PishinLora": "Quetta",
              "PAK_2_PB": "Sialkot", "PAK_5_SD": "Sukkur"}
    for n, c in cities.items():
        r = p25.loc[n]
        flag = "" if r.urban / r.total >= 0.5 else "  (node urban share < 0.5: the city is a minority of a large node)"
        P(f"  {n:20s} {c:18s} {r.total/1e6:6.2f} M  urban {r.urban/r.total:.3f}{flag}")
    k = pop[pop.node == "SD_Karachi"].set_index("year")
    P(f"  SD_Karachi: 2020 {k.total[2020]/1e6:.2f}  2025 {k.total[2025]/1e6:.2f}  2050 {k.total[2050]/1e6:.2f} M "
      "(benchmark: 18.5 M 2025 SSP2 district; Census 2023 Karachi division 20.4 M)")
    w = pd.read_csv(a.weights)
    P("\n[3] Gridded (GHS-POP 2025) vs area weights in split districts (w_pop / w_area)")
    for dname in ["Hyderabad", "Rawalpindi", "Quetta", "Jhang", "Thatta", "Lasbela", "Jamshoro", "Karachi",
                  "Chakwal", "Dadu"]:
        s = w[w.district == dname]
        P(f"  {dname:11s} " + ", ".join(f"{r.node} {r.w_pop:.3f}/{r.w_area:.3f}" for r in s.itertuples()
                                        if r.w_pop > 0.005 or r.w_area > 0.005))
    P("  ICT (PAK_12_IS) = whole Islamabad district: 3.94 M SSP2 2025 vs Census 2023 2.36 M; the district table "
      "itself is high (within-district weights cannot fix it) -> FLAG")

    P("\n[4] Demands, Pakistan (37 nodes), km3/yr")
    pk = d[d.region == "PAKISTAN"].groupby("year")[["urban_withdrawal2", "rural_withdrawal",
                                                    "manufacturing_withdrawal", "urban_return2",
                                                    "rural_return", "manufacturing_return"]].sum() / 1e3
    pk["M&I"] = pk.urban_withdrawal2 + pk.rural_withdrawal + pk.manufacturing_withdrawal
    P(pk.loc[[2010, 2020, 2025, 2030, 2050, 2070, 2100]].round(3).to_string())
    m20 = pk.loc[2020, "M&I"]
    bench = AQUASTAT["municipal"] + AQUASTAT["industrial"]
    P(f"  2020 M&I {m20:.2f} km3 vs AQUASTAT (2008) {bench:.2f} km3 (municipal 9.65 + industrial 1.4): "
      f"gap {bench - m20:+.2f} km3 ({m20/bench:.0%} of benchmark). Domestic {pk.loc[2020,'urban_withdrawal2']+pk.loc[2020,'rural_withdrawal']:.2f} km3 "
      f"at {lpcd_u:g} lpcd; with --lpcd 160 domestic would be "
      f"{(pk.loc[2020,'urban_withdrawal2']+pk.loc[2020,'rural_withdrawal'])*160/lpcd_u:.2f} km3.")
    P("  IRB files (24-node, PAK columns) 2020: urban 1.80 + rural 1.54 + manufacturing 0.42 = 3.76 km3 "
      "(model receives ~2.2 km3, rural lost)")
    P(f"  Manufacturing national: 2010 {mfg_nat[2010]/1e3:.2f}, 2020 {mfg_nat[2020]/1e3:.2f}, "
      f"2050 {mfg_nat[2050]/1e3:.2f}, 2100 {mfg_nat[2100]/1e3:.2f} km3 "
      f"(AQUASTAT 1.4 km3 at 2010 x GDP^{a.mfg_gdp_elasticity}; SSP v3 OECD GDP|PPP)")
    fo = d[d.region != "PAKISTAN"].groupby("year")[["urban_withdrawal2", "rural_withdrawal",
                                                   "manufacturing_withdrawal"]].sum().sum(axis=1) / 1e3
    P(f"  Foreign nodes (12), total withdrawal: 2020 {fo[2020]:.2f}, 2050 {fo[2050]:.2f} km3 (rebuilt, D5)")
    for n in notes:
        P("  " + n)

    P("\n[5] File checks")
    for v, t in tables.items():
        ok = (t.shape[1] == 49 and list(t.columns) == list(keys.BCU_name) and not t.isna().any().any()
              and list(t.index) == YEARS)
        P(f"  {v:26s} cols {t.shape[1]} years {t.index.min()}-{t.index.max()} ({len(t)}) NaN "
          f"{int(t.isna().sum().sum())} min {t.values.min():.4g} max {t.values.max():.4g} -> {'OK' if ok else 'FAIL'}")
    for sec, (wv, rv) in {"urban": ("urban_withdrawal2", "urban_return2"), "rural": ("rural_withdrawal", "rural_return"),
                          "manufacturing": ("manufacturing_withdrawal", "manufacturing_return")}.items():
        P(f"  withdrawal >= return ({sec}): {bool((tables[wv] >= tables[rv]).all().all())}")
    lp = (tables["urban_withdrawal2"] + tables["rural_withdrawal"]) / \
         pop.pivot(index="year", columns="BCU_name", values="total")[tables["urban_withdrawal2"].columns] / \
         MCM_PER_PERSON_LPCD
    P(f"  domestic lpcd range over nodes/years: {np.nanmin(lp.values):.1f}-{np.nanmax(lp.values):.1f} (20-400 required)")
    P("  no .xlsx written in demands/harmonized/IRBP (the reader prefers csv; IRB xlsx bug B1 avoided)")

    P("\n[6] Desalination")
    P(f"  national potential {nat_des:.4f} km3/yr flat 2020-2110 (IRB PAK sum: 2020 {irb_pak[2020]:.4f} -> "
      f"2090 {irb_pak[2090]:.4f}; declining IRB trend not kept)")
    P("  allocation (gridded urban population of coastal districts): "
      + ", ".join(f"{n} {s:.3f} ({s*nat_des:.4f})" for n, s in share.items()))
    P("  all other 45 nodes (incl. foreign) written as explicit 0 (no unlimited saline extraction); "
      "historical capacity = 0 everywhere (unverified; Gwadar ~1.2 MGD = ~0.002 km3/yr and idle Karachi units "
      "not entered) -> FLAG")
    P("  NOTE: the bound applies to extract_salinewater_basin, i.e. saline INTAKE. With membrane recovery "
      "0.35 (desalination.csv, mid) the freshwater output is <= "
      f"{nat_des*0.35:.3f} km3/yr. For ~0.9 km3/yr of product use --desal-national {0.9/0.35:.2f}.")

    P("\n[7] Karachi balance (H8), SSP2, km3/yr")
    kd = d[d.node == "SD_Karachi"].set_index("year")[["urban_withdrawal2", "rural_withdrawal", "manufacturing_withdrawal"]] / 1e3  # km3
    tot = kd.urban_withdrawal2 + kd.rural_withdrawal + kd.manufacturing_withdrawal
    sup = sum(KARACHI_SUPPLY.values())
    des = nat_des * share.get("SD_Karachi", 0) * 0.35
    for y in [2020, 2025, 2030, 2050]:
        P(f"  {y}: demand {tot[y]:.3f} (urban {kd.urban_withdrawal2[y]:.3f}, rural {kd.rural_withdrawal[y]:.3f}, "
          f"mfg {kd.manufacturing_withdrawal[y]:.3f})")
    P("  supply: " + "; ".join(f"{k} {v:.3f}" for k, v in KARACHI_SUPPLY.items())
      + f"; desal product <= {des:.3f}; local gw: from the groundwater agent (fossil allowance, D2)")
    P(f"  KB+Hub+K-IV+desal = {sup + des:.3f} km3/yr vs 2025 demand {tot[2025]:.3f}: "
      f"{'demand <= supply' if tot[2025] <= sup + des else 'demand > supply'} (2050 demand {tot[2050]:.3f}). "
      "KWSC demand benchmark ~1 200 MGD = 1.99 km3/yr; at 84 lpcd the model demand is below it -> FLAG. "
      "Link capacities are literature values; the irrigation agent's curated canal CSV is the single source.")

    P("\n[8] Assumptions / flags")
    for s in [
        "Tier A impossible: harmonised Rda grids and IIASA manufacturing CSVs not on disk -> Tier B (population x intensity).",
        f"Domestic, Pakistan: {lpcd_u:g} lpcd urban and {lpcd_r:g} lpcd rural (D5a); foreign nodes {a.lpcd_foreign} lpcd; flat over time.",
        "Population anchor = country file (crops/Pakistan_country_population_all_SSP.csv), 2025-2100 (D5); "
        "district table is 0.43 % lower; 2010-2020 national = SSP v3 Historical Reference (IIASA-WiC).",
        "Urban key = GHS-SMOD class 30 (urban centre). Classes 21-30 give 87 % urban for Pakistan in 2025 vs SSP v3 "
        "40.9 %; the logit calibration would then compress the shares (Karachi 0.93). Option --smod-min 21.",
        "Within-district weights from GHS-POP 2025, fixed over time; WorldPop not used (cross-check only possible).",
        "Foreign population = GHS-POP 2025 in the node minus Pakistan x country SSP v3 growth; AFG_1 split by gridded "
        "population (101 gomal / 102 kurram).",
        "Manufacturing: AQUASTAT 1.4 km3 (2008) placed at 2010, GDP elasticity 0.5 (assumption); foreign nodes use "
        "the Pakistani per-urban-person value.",
        "Return ratios of all nodes = IRB Pakistani ratios; rates = IRB regional values, flat after 2070.",
        "Demand files are always read as ssp2_* (demands.py ignores context.ssp). build_info.yaml records "
        f"ssp={a.ssp}; the multisector-pak workflow stops if nexus.ssp differs. Rerun with --ssp SSPx to write "
        "another SSP into the same file names.",
        "Population groups: PAKISTAN is now the whole country (IRB: Indus part, 164 M in 2020); GDP per capita in "
        "USD2017 PPP (IRB: PID_pop_gdp currency, PAK 2020 = 2 888). build_irrigation_demand_growth uses ratios only.",
    ]:
        P("  - " + s)
    QA.mkdir(parents=True, exist_ok=True)
    (QA / "qa_demand_IRBP.txt").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


if __name__ == "__main__":
    main()
