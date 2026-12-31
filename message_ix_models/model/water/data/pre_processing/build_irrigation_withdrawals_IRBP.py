"""Build the IRBP irrigation floor, its per-node sw/gw split, the fossil-gw depletion
allowance and the curated canal capacities (IRBP node set v1.2, 49 nodes).

Decision D2 (user, binding, data_plan/08_DECISIONS.md):
- Pakistan only. sw = IRSA canal-head withdrawals, 10-year mean. gw = 55 km3/yr
  (central value of 50-60).
- Cheema et al. (2014) IRR_cw / IRR_gw rasters are the spatial key only (ruling H1).
  Outside the Cheema extent: LGRIP30 irrigated area x the Cheema mean intensity.
- The gw share is enforced per node -> irrigation_sw_gw_split_IRBP.csv.
- Fossil-gw nodes (BA_PishinLora, BA_KharanChagai, SD_Karachi) get a per-node
  depletion allowance -> availability/fossil_gw_limit_IRBP.csv.

Step 1 (zonal statistics, irbp-geo env) is build_irrigation_zonal_IRBP.py; its table
``delineation/provincial_v1_2/qa/irrigation_zonal_IRBP.csv`` is read here. This
script needs only pandas.

Outputs (package data, PKG = message_ix_models):
- data/water/crops/historical_irrigation_withdrawals_IRBP.csv   (IRB schema: node,time,tec,value
  in MCM/day monthly mean rate; 49 nodes x 12 months x 2 tecs)
- data/water/crops/irrigation_sw_gw_split_IRBP.csv              (per-node annual sw/gw, MCM/yr)
- data/water/crops/irr_tech_data_IRBP.csv                       (copy of IRB)
- data/water/crops/irrigation_electricity_fraction_IRBP.csv
- data/water/crops/irrigation_demand_growth_IRBP.csv            (copy of IRB, provisional)
- data/water/availability/fossil_gw_limit_IRBP.csv              (node=B<BCU_name>, year, value MCM/yr)
- data/water/network/raw/canal_capacities_IRBP.csv              (curated canal capacities)
- data/water/delineation/provincial_v1_2/qa/qa_irrigation_IRBP.txt

Usage::

    python build_irrigation_withdrawals_IRBP.py [--wrmd <WRMD_flows_daily_cusecs.csv>]
        [--no-non-ibis-sw]
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

PKG = Path(__file__).resolve().parents[4]
DATA = PKG / "data" / "water"
CROPS = DATA / "crops"
QA_DIR = DATA / "delineation" / "provincial_v1_2" / "qa"
WRMD_DEFAULT = Path(
    "C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/CWatM - Indus/"
    "Hydro-Met_Data_for_LUMS_from_WAPDA/Cleaned_Data/combined/WRMD_flows_daily_cusecs.csv"
)

MAF_TO_MCM = 1233.48184  # 1 million acre-feet
CUSEC_TO_M3S = 0.0283168466
M3S_TO_MCM_YR = 31.536
DAYS = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}
TECS = ["irrigation_sw_diversion", "irrigation_gw_diversion"]

# --- IRSA canal-head withdrawals below rim stations, MAF, from the Pakistan Economic
# Survey tables (source: IRSA). Water year = Kharif (Apr-Sep) + following Rabi (Oct-Mar).
# (Punjab, Sindh, Balochistan, KP)
IRSA = {
    "2015-16": ((32.53, 30.55, 1.62, 0.76), (16.87, 14.57, 0.98, 0.48)),  # ES 2015-16 T2.17
    "2016-17": ((36.39, 32.13, 1.93, 0.92), (15.93, 12.04, 1.10, 0.59)),  # ES 2017-18 T2.17
    "2017-18": ((35.51, 31.37, 2.07, 1.02), (12.76, 9.75, 1.12, 0.53)),   # ES 2017-18 T2.17
    "2018-19": ((29.19, 27.75, 1.69, 0.99), (13.25, 10.10, 0.97, 0.45)),  # ES 2018-19 T2.16
    "2019-20": ((34.42, 28.04, 1.87, 0.91), (14.67, 12.92, 1.24, 0.36)),  # ES 2020-21 T2.16
    "2020-21": ((33.44, 28.80, 2.02, 0.85), (17.42, 12.01, 1.22, 0.57)),  # ES 2021-22 T2.16
    "2021-22": ((33.13, 28.96, 1.94, 1.05), (14.65, 11.08, 1.00, 0.70)),  # ES 2021-22 T2.16
    "2022-23": ((26.14, 15.56, 0.80, 0.76), (15.96, 12.31, 0.80, 0.32)),  # ES 2023-24 T2.13
    "2023-24": ((31.42, 28.00, 1.57, 0.86), (16.61, 12.41, 0.94, 0.63)),  # ES 2023-24 T2.13
    "2024-25": ((31.77, 26.16, 1.59, 0.95), (15.56, 12.15, 1.04, 0.67)),  # ES 2024-25 T2.15
}
IRSA_PROV = ["PB", "SD", "BA", "KP"]
IRSA_SOURCES = (
    "Pakistan Economic Survey, Agriculture chapter, table 'Canal Head Withdrawals (Below Rim "
    "Stations)', source IRSA: 2015-16 (T2.17, FABLE/Data/PakEconSurv/PakEconSurv2015.pdf), "
    "2017-18 (T2.17, MESSAGE-Pakistan/Calibration Documents/economic_survey_2017_18.pdf), "
    "2018-19 (T2.16, finance.gov.pk/survey/chapters_19/2-Agriculture.pdf, downloaded 2026-12-12), "
    "2020-21 (T2.16, Calibration Documents/PES_2020_21.pdf), 2021-22 (T2.16, National Data and "
    "Policies/Policy Documents/Economic Survey 2021-22.pdf), 2023-24 (T2.13, Calibration "
    "Documents/Economic_Survey_2023_24.pdf), 2024-25 (T2.15, finance.gov.pk/survey/chapter_25/"
    "2_agriculture.pdf, downloaded 2026-12-12; Rabi 2024-25 KP printed '.067', read as 0.67)"
)

GW_NATIONAL_MCM = 55000.0
GW_NOTE = (
    "D2 central value 55 km3/yr (range 50-60). National statistic found: Economic Survey 2021-22 "
    "('approximately 50 MAF groundwater is pumped through 1.2 million tubewells' = 61.7 km3, all "
    "uses); minus municipal/industrial gw (~5-6 km3) gives ~56 km3 for irrigation, so 55 is kept."
)

# Province of each node for the IRSA comparison (Islamabad/Hazara counted with KP).
PROV = {"PK-PB": "PB", "PK-SD": "SD", "PK-BA": "BA", "PK-KP": "KP", "PK-IS": "KP",
        "PK-GB": "GB", "PK-JK": "JK"}
# Nodes outside the IBIS (IRSA) system: their sw is additional to the IRSA total
# (KP civil canals above the rim stations, GB/AJK channels, Balochistan hill irrigation).
NON_IBIS_PROV = {"KP", "GB", "JK"}
NON_IBIS_NODES = {"PAK_12_BA", "PAK_5_BA"}
CLOSED_BA = {"BA_PishinLora", "BA_KharanChagai", "BA_Makran", "BA_HingolHub"}
NO_IRRIGATION = {"SD_Karachi"}           # city: Karachi canal water is municipal (demand agent)
SALINE_GW_ZERO = {"SD_Thar"}              # saline/brackish shallow gw (H1, spec 02)
GW_SPRINGS_SW = {"GB", "JK"}              # springs/kuhls counted as sw: no gw extras

# IRB parent (BCU_name) of each v1.2 river-basin parent / new node, for monthly shapes.
IRB_PARENT = {"PAK_1": "13|PAKISTAN", "PAK_2": "14|PAKISTAN", "PAK_3": "15|PAKISTAN",
              "PAK_4": "17|PAKISTAN", "PAK_5": "18|PAKISTAN", "PAK_6": "19|PAKISTAN",
              "PAK_7": "21|PAKISTAN", "PAK_8": "22|PAKISTAN", "PAK_9": "12|PAKISTAN",
              "PAK_10": "16|PAKISTAN", "PAK_11": "22|PAKISTAN", "PAK_12": "20|PAKISTAN",
              "PAK_13": "22|PAKISTAN"}  # PAK_11/13 (GB) have no IRB floor: PAK_8 shape
NEW_PARENT = {"SD_GudduSukkurLB": "PAK_5", "SD_Thar": "PAK_5", "SD_KotriLB": "PAK_4",
              "SD_Karachi": "PAK_4", "PB_SutlejPanjnadLB": "PAK_10", "BA_PishinLora": "PAK_6",
              "BA_KharanChagai": "PAK_6", "BA_Makran": "PAK_6", "BA_HingolHub": "PAK_6"}
# WRMD barrages whose diversions shape the sw of the canal-fed nodes.
WRMD_SHAPE = {"SD_GudduSukkurLB": ["Guddu", "Sukkur"], "SD_Thar": ["Sukkur"],
              "SD_KotriLB": ["Kotri", "Sukkur"], "PB_SutlejPanjnadLB": ["Suleimanki", "Islam", "Panjnad"]}

FOSSIL_NODES = ["BA_PishinLora", "BA_KharanChagai", "SD_Karachi"]
MODEL_YEARS = [2025, 2030, 2035, 2040, 2045, 2050, 2055, 2060, 2070]


FOOTER = """10. Model-code / config changes needed (orchestrator)
a) crops/config.yaml irrigation_floor_target: PAKISTAN {{irrigation_sw_diversion: 122000,
   irrigation_gw_diversion: 67000}} is shared by IRB and IRBP and would rescale this file. For IRBP the
   file is already in absolute D2 units: set the IRBP target to sw {sw}, gw {gw} (factor 1), or key the
   target by basin code (common.py:289-297 reads one dict for all codes). If the user wants sw = IRSA
   exactly (113,007), use sw 113007: the reader then scales the non-IBIS sw (KP/GB/AJK) into it.
b) Per-node gw share (D2): today the model has ONE floor per node, hist_irr_withdrawal_<node> = sw+gw
   (irrigation_source.py:300-307 relation_activity on all FLOOR_TECHS; irrigation_tech.py:665-699
   relation_lower = sw+gw). To enforce the split add a second relation per node, e.g.
   hist_irr_gw_withdrawal_<node> with relation_activity 1 on irrigation_gw_diversion and
   smart_irrigation_gw_diversion (modes M1, M2) and relation_lower = the gw annual value from
   read_historical_irrigation_withdrawals (tec == irrigation_gw_diversion), plus the same for sw
   (or sw only = floor - gw). Data: this file (tec column) or crops/irrigation_sw_gw_split_IRBP.csv.
c) Fossil allowance: no reader loads availability/fossil_gw_limit_IRBP.csv. Load it into
   context.fossil_gw_limit (columns node, year, value) before build (e.g. multisector-pak cli option /
   workflow); fossil_groundwater.add_fossil_groundwater then writes bound_emission for the 3 nodes.
   Nodes not in the file stay unbounded.
d) Canal capacities: merge network/raw/canal_capacities_IRBP.csv capacity_mcm_yr into the
   basin_links_IRBP.csv canal rows (from_basin/to_basin/name). Two PAK_5_SD->PAK_6_BA rows exist
   (Pat+Desert 7,704 verified; Kirthar 1,965 provisional): match by name.
e) Spec 04 B4: canal_conv efficiency 0.75 followed by irrigation_sw_diversion 0.75 counts conveyance
   twice for canal-fed nodes; the floors here are at canal-head level, so with B4 unfixed the implied
   barrage withdrawal for SD_GudduSukkurLB/KotriLB/Thar/PB_SutlejPanjnadLB is floor/0.75 (tails x0.75^2).
   Spec 04 B2: canal electricity 0.0033 GWa/MCM is ~100x too high.
"""


def node_parent(r):
    return r.parent if r.parent in IRB_PARENT else NEW_PARENT.get(r.node)


def parent_cwr():
    """IRB parent BCU_name -> crop irrigation requirement, MCM per Mha harvested per year
    (crop_irrigation_water_IRB 2010, weighted by crop_irr_land_2015)."""
    cin = pd.read_csv(CROPS / "crop_input_data_IRB.csv")
    land = cin[cin.par == "crop_irr_land_2015"].set_index(["node", "crop"])["value"]
    cw = pd.read_csv(CROPS / "crop_irrigation_water_IRB.csv")
    cw = cw[cw.year == 2010].assign(d=lambda d: d.value * d.time.astype(int).map(DAYS))
    req = cw.groupby(["node", "crop"])["d"].sum()
    out = {}
    for p in set(IRB_PARENT.values()):
        if p not in land.index.get_level_values(0) or p not in req.index.get_level_values(0):
            out[p] = np.nan
            continue
        j = pd.concat([land.xs(p, level="node"), req.xs(p, level="node")], axis=1, keys=["a", "r"]).dropna()
        out[p] = (j.a * j.r).sum() / j.a.sum() if j.a.sum() > 0 else np.nan
    return out


def irsa_table():
    rows = {wy: np.add(*v) for wy, v in IRSA.items()}
    df = pd.DataFrame(rows, index=IRSA_PROV).T
    df["total"] = df.sum(axis=1)
    return df


def shape_from_rows(df):
    """Monthly volume shares (sum 1) from MCM/day rows (time, value)."""
    v = df.set_index("time")["value"].reindex(range(1, 13)).fillna(0) * pd.Series(DAYS)
    return v / v.sum() if v.sum() > 0 else None


def wrmd_shapes(path, start="2015-04-01", end="2025-03-31"):
    if not Path(path).exists():
        return {}, {}
    w = pd.read_csv(path, parse_dates=["date"])
    w = w[(w.date >= start) & (w.date <= end)]
    out, mean_m3s = {}, {}
    for b in ["Guddu", "Sukkur", "Kotri", "Suleimanki", "Islam", "Panjnad"]:
        d = (w[f"{b}__upstream"] - w[f"{b}__downstream"]).clip(lower=0) * CUSEC_TO_M3S
        out[b] = d.groupby(w.date.dt.month).mean()  # m3/s monthly mean
        mean_m3s[b] = float(d.mean())
    return out, mean_m3s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wrmd", default=str(WRMD_DEFAULT))
    ap.add_argument("--no-non-ibis-sw", action="store_true",
                    help="put the non-IBIS sw inside the IRSA total instead of on top")
    a = ap.parse_args()
    qa = []

    def log(s=""):
        print(s)
        qa.append(s)

    basins = pd.read_csv(DATA / "delineation" / "basins_by_region_simpl_IRBP.csv")
    bcu = dict(zip(basins.BASIN, basins.BCU_name))
    z = pd.read_csv(QA_DIR / "irrigation_zonal_IRBP.csv")
    assert set(z.node) == set(basins.BASIN), "zonal table / basins mismatch"
    irb = pd.read_csv(CROPS / "historical_irrigation_withdrawals_IRB.csv")

    log("QA: IRBP irrigation floor (historical_irrigation_withdrawals_IRBP) and canals")
    log(f"Built {pd.Timestamp.now():%Y-%m-%d %H:%M} by model/water/data/pre_processing/"
        "build_irrigation_withdrawals_IRBP.py (zonal step: build_irrigation_zonal_IRBP.py)")
    log("Node set v1.2 (49 nodes, basin code IRBP). Decision D2 applied.")
    log()

    # ------------------------------------------------------------------ national targets
    it = irsa_table()
    mean = it.mean()
    sw_ibis = float(mean["total"]) * MAF_TO_MCM
    log("1. National targets")
    log("IRSA canal-head withdrawals, MAF (water year = Kharif + following Rabi):")
    log(it.round(2).to_string())
    log(f"10-year mean 2015-16..2024-25: {mean['total']:.2f} MAF = {sw_ibis:,.0f} MCM/yr "
        f"(1 MAF = {MAF_TO_MCM} MCM)")
    irsa_share = 100 * mean[IRSA_PROV] / mean["total"]
    log("IRSA provincial shares (10-yr mean), %: " + ", ".join(f"{p} {irsa_share[p]:.2f}" for p in IRSA_PROV))
    log("Sources: " + IRSA_SOURCES)
    log(f"gw national = {GW_NATIONAL_MCM:,.0f} MCM/yr. " + GW_NOTE)
    log()

    # ------------------------------------------------------------------ spatial keys
    pk = z[z.province.str.startswith("PK-")].copy()
    pk["prov"] = pk.province.map(PROV)
    pk["out_km2"] = (pk.lgrip_irr_km2 - pk.lgrip_irr_in_cheema_km2).clip(lower=0)
    icw = pk.cw_km3.sum() / pk.lgrip_irr_in_cheema_km2.sum()  # km3 per km2 = 1e3 m
    igw = pk.gw_km3.sum() / pk.lgrip_irr_in_cheema_km2.sum()
    non_ibis = pk.prov.isin(NON_IBIS_PROV) | pk.node.isin(NON_IBIS_NODES)
    closed = pk.node.isin(CLOSED_BA)

    # Outside the Cheema extent the IBIS mean intensity is damped by the crop water
    # requirement of the node's IRB parent relative to the IBIS mean (hill nodes need less
    # irrigation per ha than the plains), never raised above it.
    cwr = parent_cwr()
    pk["cwr"] = [cwr.get(IRB_PARENT[node_parent(r)], np.nan) for _, r in pk.iterrows()]
    ib_mask = ~(non_ibis | closed) & pk.cwr.notna()
    cwr_ibis = (pk.cwr[ib_mask] * pk.lgrip_irr_in_cheema_km2[ib_mask]).sum() / pk.lgrip_irr_in_cheema_km2[ib_mask].sum()
    pk["damp"] = (pk.cwr / cwr_ibis).clip(upper=1.0).fillna(1.0)

    # sw key (km3/yr, farm gate, Cheema scale)
    pk["sw_ibis_key"] = np.where(non_ibis | closed, 0.0, pk.cw_km3)
    pk["sw_non_ibis_key"] = np.where(non_ibis, pk.cw_km3 + pk.out_km2 * icw * pk.damp, 0.0)
    # gw key
    gw_extra = np.where(non_ibis & ~pk.prov.isin(GW_SPRINGS_SW), pk.out_km2 * igw * pk.damp, 0.0)
    pk["gw_key"] = pk.gw_km3 + gw_extra
    pk.loc[closed, "gw_key"] = pk.loc[closed, "lgrip_irr_km2"] * (icw + igw) * pk.loc[closed, "damp"]  # all-gw basins
    for n in NO_IRRIGATION:
        pk.loc[pk.node == n, ["sw_ibis_key", "sw_non_ibis_key", "gw_key"]] = 0.0
    pk.loc[pk.node.isin(SALINE_GW_ZERO), "gw_key"] = 0.0

    # scale
    f_sw = sw_ibis / (pk.sw_ibis_key.sum() * 1e3)
    if a.no_non_ibis_sw:
        f_sw = sw_ibis / ((pk.sw_ibis_key.sum() + pk.sw_non_ibis_key.sum()) * 1e3)
    pk["sw_mcm"] = (pk.sw_ibis_key + pk.sw_non_ibis_key) * 1e3 * f_sw
    pk["sw_ibis_mcm"] = pk.sw_ibis_key * 1e3 * f_sw
    f_gw = GW_NATIONAL_MCM / (pk.gw_key.sum() * 1e3)
    pk["gw_mcm"] = pk.gw_key * 1e3 * f_gw
    sw_total = pk.sw_mcm.sum()

    log("2. Spatial key and scaling")
    log(f"Cheema Pakistan totals on v1.2 nodes: cw {pk.cw_km3.sum():.2f} km3, gw (negatives clipped) "
        f"{pk.gw_km3.sum():.2f} km3 (spec 04: 87.6 / 40.8 on v1.1).")
    log(f"LGRIP30 irrigated Pakistan: {pk.lgrip_irr_km2.sum():,.0f} km2, of which in the Cheema extent "
        f"{pk.lgrip_irr_in_cheema_km2.sum():,.0f} km2. Mean intensity in extent: cw {icw*1e3:.3f} m/yr, "
        f"gw {igw*1e3:.3f} m/yr.")
    log("IBIS nodes: sw key = Cheema cw; the sum is scaled to the IRSA 10-yr mean "
        f"(factor {f_sw:.4f}; canal head / farm gate).")
    log("Non-IBIS nodes (KP incl. Hazara and Islamabad, GB, AJK, PAK_12_BA, PAK_5_BA): sw = Cheema cw + "
        "LGRIP30 irrigated outside the Cheema extent x the cw intensity, scaled by the same factor and "
        + ("put INSIDE the IRSA total (--no-non-ibis-sw)." if a.no_non_ibis_sw else
           "added ON TOP of the IRSA total (IRSA covers only canals below the rim stations; KP civil "
           "canals alone have a 3.0 MAF Accord allocation outside it). FLAG."))
    log("Balochistan closed basins (PishinLora, KharanChagai, Makran, HingolHub): no Indus canal water; "
        "irrigation treated as all-groundwater (tubewell/karez): gw key = LGRIP30 irrigated x (cw + gw "
        "intensity). FLAG: LGRIP30 likely under-counts orchards; no Balochistan tubewell census on disk.")
    log(f"Outside-extent intensities are damped by min(1, CWR(IRB parent) / IBIS mean CWR {cwr_ibis:,.0f} "
        "MCM/Mha); damping per node: " + ", ".join(
            f"{n} {d:.2f}" for n, d in zip(pk.node, pk.damp) if d < 0.999 and (n in set(pk.node[non_ibis | closed]))))
    log("gw: Cheema gw (negatives clipped) + for non-IBIS nodes outside GB/AJK the LGRIP30 irrigated "
        "outside the extent x gw intensity; SD_Thar 0 (saline), SD_Karachi 0 (no irrigation); "
        f"scaled to {GW_NATIONAL_MCM:,.0f} (factor {f_gw:.4f}).")
    log(f"RESULT Pakistan: sw {sw_total:,.0f} MCM/yr (IBIS {pk.sw_ibis_mcm.sum():,.0f} = IRSA; non-IBIS "
        f"{sw_total - pk.sw_ibis_mcm.sum():,.0f}), gw {pk.gw_mcm.sum():,.0f} MCM/yr, total "
        f"{sw_total + pk.gw_mcm.sum():,.0f}.")
    log()

    # ------------------------------------------------------------------ monthly shapes
    irb_shape = {}
    for (node, tec), g in irb.groupby(["node", "tec"]):
        s = shape_from_rows(g)
        if s is not None:
            irb_shape[(node, tec)] = s

    def parent_shape(irb_node, tec):
        for t in [tec] + [x for x in TECS if x != tec]:
            if (irb_node, t) in irb_shape:
                return irb_shape[(irb_node, t)]
        return irb_shape[("22|PAKISTAN", tec)]

    wr, wr_mean = wrmd_shapes(a.wrmd)
    if not wr:
        log("WARNING: WRMD file not found; canal-fed sw uses the parent shape.")

    rows = []
    shape_src = {}
    for _, r in pk.iterrows():
        par = r.parent if r.parent in IRB_PARENT else NEW_PARENT.get(r.node)
        irb_par = IRB_PARENT[par]
        for tec, col in zip(TECS, ["sw_mcm", "gw_mcm"]):
            s = parent_shape(irb_par, tec)
            src = f"IRB {irb_par} {tec.split('_')[1]}"
            if tec == TECS[0] and r.node in WRMD_SHAPE and wr:
                v = sum(wr[b] for b in WRMD_SHAPE[r.node]) * pd.Series(DAYS)
                s = v / v.sum()
                src = "WRMD " + "+".join(WRMD_SHAPE[r.node]) + " diversions 2015-25"
            shape_src[(r.node, tec)] = src
            annual = float(r[col])
            for m in range(1, 13):
                rows.append((bcu[r.node], m, tec, annual * s[m] / DAYS[m]))
    # foreign rows
    foreign = z[~z.province.str.startswith("PK-")]
    kur = float(z.loc[z.node == "AFG_1_kurram", "lgrip_irr_km2"].iloc[0])
    gom = float(z.loc[z.node == "AFG_1_gomal", "lgrip_irr_km2"].iloc[0])
    afg_share = {"AFG_1_kurram": kur / (kur + gom), "AFG_1_gomal": gom / (kur + gom)}
    for _, r in foreign.iterrows():
        src = "1|AFGHAN_SOUTH" if r.node in afg_share else bcu[r.node]
        mult = afg_share.get(r.node, 1.0)
        for tec in TECS:
            g = irb[(irb.node == src) & (irb.tec == tec)].set_index("time")["value"]
            for m in range(1, 13):
                rows.append((bcu[r.node], m, tec, float(g.get(m, 0.0)) * mult))
    out = pd.DataFrame(rows, columns=["node", "time", "tec", "value"])
    order = {b: i for i, b in enumerate(basins.BCU_name)}
    out = out.sort_values(["node", "tec", "time"], key=lambda c: c.map(order) if c.name == "node" else c)
    assert out.node.nunique() == 49 and len(out) == 49 * 24 and out.value.notna().all()
    out.to_csv(CROPS / "historical_irrigation_withdrawals_IRBP.csv", index=False)

    # ------------------------------------------------------------------ split file
    split = pk[["node", "prov", "node_class", "sw_mcm", "gw_mcm", "sw_ibis_mcm"]].copy()
    split.insert(0, "BCU_name", split.node.map(bcu))
    split["gw_share"] = (split.gw_mcm / (split.sw_mcm + split.gw_mcm)).fillna(0.0)
    split["ibis"] = ~(non_ibis | closed).values
    split["method"] = np.select(
        [split.node.isin(NO_IRRIGATION), closed.values, non_ibis.values],
        ["no irrigation (city)", "all-gw closed basin: LGRIP30 x Cheema intensity",
         "non-IBIS: Cheema + LGRIP30 outside extent x intensity"],
        "Cheema IRR_cw / IRR_gw")
    fr = []
    for _, r in foreign.iterrows():
        g = out[out.node == bcu[r.node]].assign(d=lambda d: d.value * d.time.map(DAYS))
        s = g.groupby("tec")["d"].sum()
        fr.append(dict(BCU_name=bcu[r.node], node=r.node, prov=r.province, node_class="transboundary",
                       sw_mcm=s[TECS[0]], gw_mcm=s[TECS[1]], sw_ibis_mcm=0.0,
                       gw_share=s[TECS[1]] / (s.sum()) if s.sum() > 0 else 0.0, ibis=False,
                       method="IRB rows copied" + (" x LGRIP30 AFG_1 share" if r.node in afg_share else "")))
    split = pd.concat([split, pd.DataFrame(fr)], ignore_index=True)
    split["unit"] = "MCM/yr"
    split = split.sort_values("BCU_name", key=lambda c: c.map(order))
    split.round(3).to_csv(CROPS / "irrigation_sw_gw_split_IRBP.csv", index=False)

    # ------------------------------------------------------------------ copies
    pd.read_csv(CROPS / "irr_tech_data_IRB.csv").to_csv(CROPS / "irr_tech_data_IRBP.csv", index=False)
    # irrigation_demand_growth_IRBP: built by build_irrigation_demand_growth_IRB.py --code IRBP
    # from the IRBP population/GDP groups; copy the IRB index only as a fallback.
    if not (CROPS / "irrigation_demand_growth_IRBP.csv").exists():
        pd.read_csv(CROPS / "irrigation_demand_growth_IRB.csv").to_csv(
            CROPS / "irrigation_demand_growth_IRBP.csv", index=False)
    ef = pd.read_csv(CROPS / "irrigation_electricity_fraction_IRB.csv").set_index("node")["fraction"]
    efr = []
    for b, n in zip(basins.BCU_name, basins.BASIN):
        if b in ef.index:
            v = ef[b]
        elif n.startswith("AFG_1"):
            v = ef["1|AFGHAN_SOUTH"]
        else:
            par = n.rsplit("_", 1)[0] if n.startswith("PAK_") else NEW_PARENT[n]
            v = 0.15 if n in CLOSED_BA else ef[IRB_PARENT[par]]
        efr.append((b, v))
    pd.DataFrame(efr, columns=["node", "fraction"]).to_csv(
        CROPS / "irrigation_electricity_fraction_IRBP.csv", index=False)

    # ------------------------------------------------------------------ checks
    log("3. Per-node floor (MCM/yr) and sw/gw split")
    show = split[["node", "BCU_name", "prov", "sw_mcm", "gw_mcm", "gw_share", "method"]].copy()
    show["monthly_sw_shape"] = [shape_src.get((n, TECS[0]), "IRB rows") for n in show.node]
    log(show.round(3).to_string(index=False))
    log()

    # annual re-read from the written monthly file = split
    chk = out.assign(d=out.value * out.time.map(DAYS)).groupby(["node", "tec"])["d"].sum().unstack()
    sp = split.set_index("BCU_name")
    err = max(abs(chk[TECS[0]] - sp.sw_mcm).max(), abs(chk[TECS[1]] - sp.gw_mcm).max())
    log(f"Check monthly file: day-weighted annual = split file, max abs diff {err:.2e} MCM. "
        f"49 nodes x 12 x 2 = {len(out)} rows, NaN {int(out.value.isna().sum())}.")
    irbf = irb.assign(d=irb.value * irb.time.map(DAYS))
    for nn in ["9|INDIA_EAST", "6|INDIA_WEST", "2|AFGHAN_NORTH"]:
        a1 = irbf[irbf.node == nn]["d"].sum()
        a2 = float(chk.loc[nn].sum())
        log(f"Check foreign {nn}: IRB {a1:,.1f} = IRBP {a2:,.1f} MCM/yr (copied, not in the PAKISTAN target).")
    a1 = irbf[irbf.node == "1|AFGHAN_SOUTH"]["d"].sum()
    a2 = float(chk.loc[["101|AFGHAN_SOUTH", "102|AFGHAN_SOUTH"]].sum().sum())
    log(f"Check AFG_1 split (LGRIP30 irrigated kurram {afg_share['AFG_1_kurram']:.4f} / gomal "
        f"{afg_share['AFG_1_gomal']:.4f}): 101+102 = {a2:,.2f} vs IRB 1|AFGHAN_SOUTH {a1:,.2f}.")
    ind = chk.loc[[b for b in chk.index if "INDIA" in b]].sum()
    log(f"India rows (copied): sw {ind[TECS[0]]:,.0f} + gw {ind[TECS[1]]:,.0f} MCM/yr. The reader's target "
        "is keyed by country (PAKISTAN), so India is not scaled into the Pakistan target.")
    log()

    log("4. Provincial sw split vs IRSA (10-yr mean), target within 3 points")
    ib = pk.groupby("prov")["sw_ibis_mcm"].sum()
    al = pk.groupby("prov")["sw_mcm"].sum()
    worst = 0.0
    for p in IRSA_PROV:
        s_ib = 100 * ib.get(p, 0) / ib.sum()
        s_al = 100 * al.get(p, 0) / al.sum()
        worst = max(worst, abs(s_ib - irsa_share[p]))
        log(f"  {p}: IRSA {irsa_share[p]:6.2f} | IBIS floor {s_ib:6.2f} (diff {s_ib - irsa_share[p]:+.2f}) | "
            f"all sw incl. non-IBIS {s_al:6.2f} (diff {s_al - irsa_share[p]:+.2f})")
    for p in ["GB", "JK"]:
        log(f"  {p}: all sw {100 * al.get(p, 0) / al.sum():.2f} % (not in IRSA)")
    log(f"  PASS (IBIS part): max |diff| {worst:.2f} points" if worst <= 3 else
        f"  FAIL: max |diff| {worst:.2f} points")
    log("  The all-sw column is not comparable with IRSA (KP civil canals, GB/AJK are outside IRSA).")
    log()

    # ------------------------------------------------------------------ CWR plausibility check
    log("5. Per-node floor <= crop water requirement x irrigated area / efficiency x 1.5")
    ci, eff = 1.5, 0.4675
    log(f"No crop-agent IRBP numbers on disk yet; used IRB crop_irrigation_water (2010) weighted by IRB "
        f"crop_irr_land_2015 per IRB parent (MCM per Mha harvested), x LGRIP30 irrigated area x cropping "
        f"intensity {ci} / efficiency {eff} (config field_efficiency_conv) x 1.5.")
    flag = []
    for _, r in pk.iterrows():
        par = r.parent if r.parent in IRB_PARENT else NEW_PARENT.get(r.node)
        c = cwr.get(IRB_PARENT[par], np.nan)
        bound = c * r.lgrip_irr_km2 * 1e-4 * ci / eff * 1.5  # km2 -> Mha
        floor = r.sw_mcm + r.gw_mcm
        if floor > 0 and (not np.isfinite(bound) or floor > bound):
            flag.append((r.node, floor, bound))
    if flag:
        for n, f_, b_ in flag:
            log(f"  FLAG {n}: floor {f_:,.0f} > bound {b_:,.0f} MCM/yr (ratio {f_ / b_:.2f})")
    else:
        log("  PASS: no node above the bound.")
    tot_bound = sum(cwr.get(IRB_PARENT[r.parent if r.parent in IRB_PARENT else NEW_PARENT.get(r.node)], 0)
                    * r.lgrip_irr_km2 * 1e-4 * ci / eff for _, r in pk.iterrows())
    log(f"  Pakistan: floor {sw_total + pk.gw_mcm.sum():,.0f} vs CWR x area x CI / eff (no 1.5) "
        f"{tot_bound:,.0f} MCM/yr.")
    log()

    # ------------------------------------------------------------------ canals
    cap = canal_capacities(pk.set_index("node"), wr_mean, wr, log)
    cap.insert(2, "from_basin", cap.from_node.map(bcu))
    cap.insert(3, "to_basin", cap.to_node.map(bcu))
    cap.to_csv(DATA / "network" / "raw" / "canal_capacities_IRBP.csv", index=False)
    log()

    # ------------------------------------------------------------------ fossil allowance
    t = gw_vs_recharge(pk, basins, log)
    log()
    fossil_allowance(pk.set_index("node"), bcu, log, t)

    log()
    log(FOOTER.format(sw=round(sw_total), gw=round(pk.gw_mcm.sum())))
    (QA_DIR / "qa_irrigation_IRBP.txt").write_text("\n".join(qa) + "\n", encoding="utf-8")


# ============================================================================ canals
#: Curated canal design discharges. verified = yes only for values read directly from an
#: official page of the operating agency. Each row is one model link (from, to as in
#: basin_links_IRBP.csv); components are listed in `name`.
SINDH_GUDDU = "Sindh Irrigation Dept, Guddu Barrage page, irrigation.sindh.gov.pk/public/guddubarrage (read 2026-12-12)"
SINDH_SUKKUR = "Sindh Irrigation Dept, Sukkur Barrage left bank page, irrigation.sindh.gov.pk/public/SukkurLeftBankRegion (read 2026-12-12)"
SINDH_KOTRI = "Sindh Irrigation Dept, Kotri Barrage salient features, irrigation.sindh.gov.pk/public/KotriBarrage (read 2026-12-12)"


def canal_capacities(pk, wr_mean, wr, log):
    c = CUSEC_TO_M3S
    rows = []

    def add(fr, to, name, cusecs, source, verified, note=""):
        rows.append(dict(from_node=fr, to_node=to, name=name, cusecs=round(cusecs, 1),
                         capacity_m3_s=round(cusecs * c, 2),
                         capacity_mcm_yr=round(cusecs * c * M3S_TO_MCM_YR, 1),
                         source=source, verified=verified, note=note))

    gs_head = {"Ghotki Feeder": 8450, "Rohri": 10887, "Nara": 13649, "Khairpur Feeder East": 2094,
               "Khairpur Feeder West": 1940}
    add("PAK_5_SD", "SD_GudduSukkurLB",
        "Ghotki Feeder 8450 (Guddu LB) + Rohri 10887 + Nara 13649 + Khairpur Feeder East 2094 + West 1940 (Sukkur LB)",
        sum(gs_head.values()), SINDH_GUDDU + "; " + SINDH_SUKKUR, "yes",
        "all Guddu+Sukkur left-bank heads; the Rohri/Nara tails pass on to SD_KotriLB / SD_Thar (rows below are part of this water, not additional)")
    add("PAK_4_SD", "SD_KotriLB", "Fuleli 14350 + Pinyari 13800 + Lined Channel (Akram Wah) 4100 (Kotri LB)",
        14350 + 13800 + 4100, SINDH_KOTRI, "yes",
        "the page lists 'Lined Channel' 4,100 cs without naming it; = Akram Wah head regulator design (inferred)")
    add("PAK_5_SD", "PAK_6_BA", "Balochistan supply from Guddu: Pat Feeder RD-109 6700, Uch 700, Manuthi 600, "
        "Frontier 71.31, Desert 334, Noor Wah 198, Begari 99R 18.42, Seer Wah 5.82",
        8627.55, SINDH_GUDDU + " (table 'Balochistan water supply')", "yes",
        "Balochistan share only; the Sindh part of the Desert Pat Feeder (13,275 cs) stays inside PAK_5_SD/PAK_6_SD")

    # pass-through tails from SD_GudduSukkurLB, derived from the node need (no double counting:
    # tail rows together <= Rohri + Nara head, Thar <= Nara).
    peak = 1.0
    if wr:
        s = (wr["Guddu"] + wr["Sukkur"] + wr["Kotri"])
        peak = float(s.max() / s.mean())
    kotri_mean = wr_mean.get("Kotri", np.nan)
    kotri_lb_share = (14350 + 13800 + 4100) / (14350 + 13800 + 4100 + 9100)
    kotri_lb_mcm = kotri_mean * kotri_lb_share * M3S_TO_MCM_YR if np.isfinite(kotri_mean) else 0.0
    # Kotri LB canals also feed PAK_4_SD? No: PAK_4_SD is the right bank (KB Feeder). The LB canals
    # serve SD_KotriLB, so the KotriLB need not met by them comes from Sukkur (Rohri/Nara tails).
    thar_need = pk.loc["SD_Thar", "sw_mcm"]
    kotri_need = max(0.0, pk.loc["SD_KotriLB", "sw_mcm"] - kotri_lb_mcm)
    to_cus = 1 / (c * M3S_TO_MCM_YR)
    thar_cus = min(thar_need * peak * to_cus, gs_head["Nara"])
    kotri_cus = min(kotri_need * peak * to_cus, gs_head["Rohri"] + gs_head["Nara"] - thar_cus)
    add("SD_GudduSukkurLB", "SD_Thar", "Nara canal tail (Mithrao/Thar commands)", thar_cus,
        f"derived: SD_Thar sw floor {thar_need:,.0f} MCM/yr x WRMD Sindh peak/mean {peak:.2f}; bounded by Nara head 13,649 cs (verified)",
        "no", "provisional; replace with SIDA Nara Canal AWB branch design discharges")
    add("SD_GudduSukkurLB", "SD_KotriLB", "Rohri + Nara tail commands (Hyderabad, Matiari, Sanghar, Mirpurkhas)",
        kotri_cus,
        f"derived: SD_KotriLB sw floor {pk.loc['SD_KotriLB', 'sw_mcm']:,.0f} minus Kotri LB supply "
        f"{kotri_lb_mcm:,.0f} (WRMD Kotri diversion 2015-25 x LB design share {kotri_lb_share:.3f}) x peak {peak:.2f}; "
        "bounded by Rohri + Nara head minus the Thar row",
        "no", "provisional; replace with SIDA Rohri / Nara branch (Jamrao) design discharges")

    add("PAK_10_SP", "PB_SutlejPanjnadLB", "Panjnad canal 10484 + Abbasia canal 1064 (Panjnad barrage LB)",
        10484 + 1064,
        "Punjab Irrigation Dept Flood Fighting Plan 2025 (ffc.gov.pk), 'maximum authorized discharge', quoted via web search; document not opened",
        "no", "Abbasia Link 5,600 cs (same barrage) excluded to avoid counting the Abbasia command twice; older gazetteer: Panjnad 7,769 cs")
    add("PAK_10_PB", "PB_SutlejPanjnadLB",
        "Sutlej Valley LB canals: Fordwah, Eastern Sadiqia (Suleimanki LB), Bahawal, Qaim (Islam LB)",
        15000,
        "literature order of magnitude (spec 04 sec 4b: 20,000-30,000 cs incl. Panjnad/Abbasia, which now have their own row)",
        "no", "provisional; replace with Punjab Irrigation Dept Bahawalpur zone canal schedule")
    add("PAK_12_SP", "PAK_6_BA", "Kachhi canal (Taunsa)", 6000,
        "Auditor General of Pakistan, PAR on Kachhi Canal Project 2017-18 (peak head discharge 6,000 cs), quoted via web search",
        "no", "full design; Phase I delivers only part of it")
    add("PAK_5_SD", "PAK_6_BA", "Kirthar canal (North West canal, Sukkur RB): Balochistan share", 2200,
        "Dawn (press), Balochistan entitlement 2,200 cs at Garang regulator", "no",
        "NW canal design 9,600 cs (press)")
    add("PAK_12_PB", "PAK_12_KP", "Chashma Right Bank canal (gravity)", 4879,
        "WAPDA salient-features table (138.16 cumecs), quoted via web search; WAPDA feeder 2,613 cs for lift-cum-gravity",
        "no", "provisional")
    add("PAK_4_SD", "SD_Karachi", "KB Feeder - Keenjhar - Karachi bulk (city share)", 1200,
        "Karachi Indus allocation ~1,200 cs (~650 MGD), spec 04 sec 4b literature", "no",
        "municipal (demand agent); K-IV phase I would add ~260 MGD")
    add("BA_HingolHub", "SD_Karachi", "Hub dam - Hub canal (Karachi share)", 100 * 4546.09 / 86400 / c,
        "~100 MGD Karachi share of the Hub canal, spec 04 sec 4b literature", "no",
        "delivery depends on the Hub dam level")
    df = pd.DataFrame(rows)

    log("6. Canal capacities (network/raw/canal_capacities_IRBP.csv)")
    log(df[["from_node", "to_node", "cusecs", "capacity_mcm_yr", "verified"]].to_string(index=False))
    log("verified=yes: values read directly from Sindh Irrigation Dept pages. verified=no: provisional "
        "(literature or derived), so the canal-fed nodes are not cut off; replace when verified.")
    log("The existing 10 inter-river link canals in basin_links_IRBP.csv are unchanged (not in this file).")
    log()
    log("Check: sw floor of canal-fed nodes <= incoming canal capacity (annual MCM/yr).")
    log("canal_conv efficiency 0.75 (network/config.yaml): a node can receive at most 0.75 x capacity.")
    inflow = df.groupby("to_node")["capacity_mcm_yr"].sum()
    outflow = df.groupby("from_node")["capacity_mcm_yr"].sum()
    for n in ["SD_GudduSukkurLB", "SD_KotriLB", "SD_Thar", "PB_SutlejPanjnadLB", "SD_Karachi", "PAK_6_BA"]:
        f = pk.loc[n, "sw_mcm"]
        cin = inflow.get(n, 0.0)
        need = f + (outflow.get(n, 0.0) / 0.75 * 0.0)  # own need; pass-through shown below
        ok = "PASS" if f <= 0.75 * cin else ("PASS at cap only" if f <= cin else "FAIL")
        log(f"  {n}: sw floor {f:,.0f} | incoming cap {cin:,.0f} | 0.75 x cap {0.75 * cin:,.0f} -> {ok}")
    gs = pk.loc["SD_GudduSukkurLB", "sw_mcm"]
    tails = pk.loc["SD_Thar", "sw_mcm"] + kotri_need
    log(f"  SD_GudduSukkurLB own + tail needs: {gs:,.0f} + {tails:,.0f} = {gs + tails:,.0f} vs 0.75 x head cap "
        f"{0.75 * inflow['SD_GudduSukkurLB']:,.0f} (the tails pass canal_conv twice: x0.75 x0.75)")
    log("  PAK_6_BA has local river supply as well; its sw floor need not all come through canals.")
    return df


def gw_vs_recharge(pk, basins, log):
    """Check (master plan 6.5): gw floor vs qr + 25 % seepage of the sw floor."""
    f = DATA / "availability" / "qr_5y_no_climate_med_IRBP.csv"
    log("8. gw floor vs renewable recharge (qr_5y_no_climate_med_IRBP, 2020 column, km3/yr -> MCM/yr; "
        "seepage = 0.25 x sw floor, as irrigation_sw_diversion returns it to the aquifer)")
    if not f.exists():
        log("  qr_IRBP not on disk: skipped")
        return None
    q = pd.read_csv(f, index_col=0)
    col = [c for c in q.columns if c.startswith("2020")][0]
    qr = pd.Series(q[col].values * 1e3, index=basins.BASIN.values)  # positional, BASIN_ID order
    t = pk.set_index("node")[["sw_mcm", "gw_mcm"]].copy()
    t["qr"] = qr.reindex(t.index).clip(lower=0)
    t["renew"] = t.qr + 0.25 * t.sw_mcm
    t["fossil_need"] = (t.gw_mcm - t.renew).clip(lower=0)
    t["fossil_share"] = (t.fossil_need / t.gw_mcm).where(t.gw_mcm > 0, 0)
    log(f"  Pakistan: gw floor {t.gw_mcm.sum():,.0f}; qr {t.qr.sum():,.0f}; seepage {0.25 * t.sw_mcm.sum():,.0f}; "
        f"fossil need (sum over nodes) {t.fossil_need.sum():,.0f} MCM/yr")
    s = t[t.fossil_need > 1].sort_values("fossil_need", ascending=False)
    log("  Nodes whose gw floor exceeds qr + seepage (MCM/yr):")
    log(s.round(1).to_string())
    for n in FOSSIL_NODES:
        log(f"  {n}: qr {t.loc[n, 'qr']:,.1f}, fossil need {t.loc[n, 'fossil_need']:,.1f} MCM/yr for irrigation (allowance: see 9)")
    log("  FLAG: all four Balochistan closed basins have qr = 0 in the hydrology file, so their whole gw floor "
        "is fossil; BA_HingolHub and BA_Makran are not in the D2 fossil list (decision needed).")
    log("  FLAG: IBIS Punjab nodes (PAK_9_PB, PAK_10_SP/PB, PAK_2_PB) need ~15 km3/yr beyond qr + seepage: the "
        "55 km3 gw floor relies on the M2 (fossil) mode there unless the groundwater agent adds recharge "
        "(e.g. rain/field return flow). Report to the groundwater agent.")
    return t


# ============================================================================ fossil
def fossil_allowance(pk, bcu, log, t=None):
    """Per-node depletion allowance (MCM/yr) for the structurally fossil nodes."""
    # fossil fraction of irrigation gw:
    #  PishinLora: abstraction ~2-3x recharge (spec 02, literature to verify) -> 1 - 1/2.5 = 0.6
    #  KharanChagai, Karachi: Wada PCR-GLOBWB depletion / abstraction 2001-2010 on the node
    rec = []
    muni = {  # municipal fossil part, MCM/yr, provisional (for the groundwater agent to replace)
        "BA_PishinLora": (75.0, 0.6, "Quetta municipal gw ~75 MCM/yr (~45 MGD, WASA, to verify) x fossil 0.6"),
        "BA_KharanChagai": (0.0, 0.0, "no city"),
        "SD_Karachi": (150.0, None, "Karachi municipal gw ~0.1-0.2 km3 (spec 02, to verify) x Wada fossil fraction"),
    }
    for n in FOSSIL_NODES:
        r = pk.loc[n]
        wada_frac = r.wada_depl_mcm / r.wada_gwab_mcm if r.wada_gwab_mcm > 0 else 0.0
        frac = 0.6 if n == "BA_PishinLora" else wada_frac
        irr = r.gw_mcm * frac
        need = float(t.loc[n, "fossil_need"]) if t is not None else 0.0
        qr0 = t is not None and float(t.loc[n, "qr"]) < 1.0
        if need > irr:  # the node's gw floor cannot be met from qr + seepage otherwise
            irr, frac = need, need / r.gw_mcm if r.gw_mcm > 0 else frac
        m_vol, m_frac, m_note = muni[n]
        m_frac = wada_frac if m_frac is None else m_frac
        if qr0 and m_vol > 0:
            m_frac = 1.0
        m = m_vol * m_frac
        rec.append(dict(node_name=n, irr_gw_floor=r.gw_mcm, fossil_frac_irr=frac, irr=irr, muni=m,
                        wada_gwab=r.wada_gwab_mcm, wada_depl=r.wada_depl_mcm, note=m_note))
    t = pd.DataFrame(rec)
    rows = []
    for _, r in t.iterrows():
        for y in MODEL_YEARS:
            rows.append(dict(node="B" + bcu[r.node_name], year=y, value=round(r.irr + r.muni, 2), unit="MCM",
                             node_name=r.node_name, irrigation_mcm=round(r.irr, 2), municipal_mcm=round(r.muni, 2),
                             basis=f"irrigation gw floor {r.irr_gw_floor:.1f} x fossil fraction "
                                   f"{r.fossil_frac_irr:.2f} + municipal ({r.note}); constant over years"))
    pd.DataFrame(rows).to_csv(DATA / "availability" / "fossil_gw_limit_IRBP.csv", index=False)
    log("9. Fossil-gw depletion allowance (availability/fossil_gw_limit_IRBP.csv), MCM/yr, constant 2025-2070")
    log(t.round(3).to_string(index=False))
    log("Format = context.fossil_gw_limit (node 'B<BCU_name>', year, value MCM/yr) for "
        "fossil_groundwater.add_fossil_groundwater (bound_emission on fossil_groundwater = extract_gw_fossil "
        "M1 + irrigation gw diversion M2). Extra columns are documentation. No reader loads this file yet.")
    log("Rule: irrigation part = max(gw floor x fossil fraction, gw floor - qr - 0.25 x sw floor) (section 8), "
        "so the gw floor is feasible; fossil fraction 0.6 for PishinLora (literature: abstraction ~2.5x "
        "recharge, Wada gives 0.38), Wada depletion/abstraction 2001-2010 elsewhere. Municipal part: "
        "placeholder volume x fossil fraction (1.0 where qr = 0), for the groundwater agent to replace.")


if __name__ == "__main__":
    main()
