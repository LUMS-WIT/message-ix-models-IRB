# IRBP v1.1: master data-creation plan (orchestrator)

Status 2026-12-11. Phase 1 (scoping) is done: six variable specs (01-06) in this folder,
harmonised below. Nothing under `data/`, `model/` or `project/` was changed.

## 1. What the specs established together

1. **Recompute, don't split, for Pakistan.** All six agents found that splitting IRB rows by the
   crosswalk is wrong for Pakistani nodes. The 9 new nodes have no parent. The IRB crop polygons of
   PAK_4/5/10 already contain ~45 500 km2 of the new canal-fed nodes, so splitting would double count.
   The IRB demand columns are scrambled, and the IRB gw/sw capacity and desalination files are
   unusable. **Every Pakistani node is rebuilt from one consistent source per variable.** Crosswalk
   copies survive only for intensive anchors (yield calibration ratios, reservoir evaporation rates,
   emission factors by province).
2. **The old checks don't hold, by design.** The v1.1 polygons are larger than their parents
   (PAK_13 +9.8 %, PAK_8 +2 %). National targets now spread over the new nodes. Percentile and e-flow
   files are non-linear. So "children = parent within 1 %" is replaced by national and provincial
   benchmarks (section 6), and by an old-footprint parity check for gridded sums (qtot reproduced to
   0.15 %).
3. **The data change the picture a lot:**

| Quantity (Pakistan) | IRB today | IRBP proposed | Benchmark |
|---|---|---|---|
| Crop area | 11.2 Mha | 22.1 Mha (SPAM2020, 39 nodes) | 23.3 Mha cropped (PBS 2014-15) |
| Local runoff qtot (2015-34 mean) | n/a | 102.7 km3/yr on the 39 nodes (+20 km3 from the 9 new nodes) | rim-station flows (WAPDA, on disk) |
| Irrigation sw, provincial split | Sindh 38 % | Punjab 51.9 / Sindh 43.0 / Bal 4.1 / KP 0.9 % | IRSA 2016-17: 51.8 / 43.7 / 3.0 / 1.5 % |
| Irrigation floor target | 122 sw + 67 gw, **includes India** | decision D2 | Pakistan-only Cheema: 87.6 sw + 40.8 gw (farm gate); IRSA canal heads ~101 MAF ≈ 125 km3 |
| Population | 164 M (Indus part) | 247.4 M district SSP2 2025 (39 nodes: 246.5 + 0.93 M border slivers to reassign) | 248.5 M national file |
| M&I withdrawal reaching the model | ~2.2 km3 (rural = 0, bug) | rebuilt from population, decision D6 | AQUASTAT ~11 km3 |
| Reservoir storage | 26.4 km3 (2020) | 26.4 km3, dams placed by coordinates | |

## 2. Harmonisation rulings (conflicts between specs)

| # | Conflict | Ruling |
|---|---|---|
| H1 | **Spatial key for irrigation gw.** Groundwater spec: tubewell weights (Mouza Census / Siddiqi). Irrigation spec: Cheema `IRR_gw` raster. | **Cheema `IRR_gw` is the primary key**, because it is the same source as sw, so each node's sw/gw is coherent. Mouza/Siddiqi are the cross-check: PB_SutlejPanjnadLB gets 6.6 % from Cheema against 8.3-8.9 % of Punjab from tubewells, roughly consistent. Tubewell or depth weights are used only outside the Cheema extent (GB, AJK, Hazara, most of PAK_7_KP, the BA_* closed basins, SD_Karachi). Cheema already gives SD_Thar 0.00 and SD_KotriLB 0.62 km3, which agrees with the saline flag. |
| H2 | **AFG_1 split.** Groundwater used the 22/78 area share; hydrology found the grid split is 8/92, crops 9/91 and irrigation 1.1/98.9. | No area shares. **Each variable uses its own physical key:** runoff and recharge from the grid, crops from SPAM shares, irrigation sw and gw from LGRIP30 / Cheema (the groundwater spec's AFG rows must follow the irrigation key). Pieces are scaled to sum to AFG_1. |
| H3 | **National targets** are used by three specs (irrigation, groundwater, crops), each with a different reading of "122 + 67". | **One decision (D2), one number in `config.yaml`,** consumed by all three. The irrigation spec owns the floor file; groundwater consumes its gw split; crops consumes the total for the surplus check. |
| H4 | **Population.** Demand and crops each built a population split. | The **demand spec's node population table** (`build_node_population_IRBP.py`, total/urban/rural 2010-2100) is the single source. Crops (food demand, growth index), groundwater (city wells) and the energy side read it. |
| H5 | **Gap: potential evaporation / reference ET is owned by no spec**, yet crops needs it (crop water need, west Balochistan outside the R grids) and infrastructure needs it (reservoir evaporation). | **Added to hydrology's scope:** monthly potential ET and effective rain on the 51 nodes from ISIMIP3b forcing / CWatM, same row order. |
| H6 | **Negative qr** (capillary rise). | Clip at 0 for the renewable-gw bound and report the clipped volume. A note only, not a decision. |
| H7 | **Desalination files.** Both the groundwater and demand specs touched them. | Owned by the demand spec. Both files must list all 51 nodes with zeros inland: a missing node gets **unlimited** saline extraction (`infrastructure.py:882`). |
| H8 | **Karachi supply chain** spans demand, irrigation (KB Feeder, Hub canal), infrastructure (Hub dam in BA_HingolHub) and groundwater. | Irrigation's curated canal CSV is the single source of link capacities. Demand runs a Karachi balance check: demand ≤ KB + Hub + K-IV + desal + gw. |
| H9 | **Contract units and aggregation.** | Contract v2: keep IRB units (monthly availability files are km3/yr rates; `hydrology_monthly` is km3 per month). Intensive variables use an area- or crop-weighted MEAN. The child = parent check is dropped. |

## 3. Decisions needed from the user (grouped; recommendation first)

**D1 Node set freeze → v1.2** (blocks every gridded build, because the polygons change)
- Keep PAK_12_HZ (it holds Khanpur and doesn't touch PAK_12_KP). Merge PAK_5_BW → PAK_5_SP and PAK_9_SP → PAK_9_PB. Merge the detached 456 km2 PAK_8_GB piece at Attock.
- River links: PAK_8_GB → PAK_8_HZ (the upper Indus currently bypasses Tarbela). Chenab PAK_3_PB → PAK_3_SP → PAK_10_SP.
- Check whether BA_PishinLora drains into BA_KharanChagai.
- Canal topology fixes from spec 04 §11: Rohri/Nara tails inside SD_KotriLB; the Panjnad offtake; Indian export canals as sink rows.

**D2 National irrigation targets** (the floor drives most results)
- (a) **Recommended:** Pakistan-only. sw anchored to IRSA canal-head withdrawals (10-year mean); gw 50-60 km3 (national statistics). Cheema rasters are used only as the spatial key.
- (b) Pakistan-only Cheema farm-gate values: 87.6 sw / 40.8 gw.
- (c) Keep 122 / 67, which includes Indian Punjab.
- Also: enforce the gw share per node (recommended yes) or only sw+gw combined.
- Also: fossil-gw nodes (Pishin-Lora, Kharan, Karachi): a per-node depletion allowance (recommended) or the municipal-exempt rule.

**D3 Hydrology**
- Percentile artefact: replace it with true ensemble quantiles of annual totals (recommended), or keep it for comparability.
- GCMs: gfdl-esm4 only for the first build (parity with IRB), then the 5-GCM ensemble.
- `dis`: drop it from the build, since no model code reads it. Compute routed flows only to validate against the rim stations.
- E-flows: none for canal-fed, city or closed nodes. A Kotri delta minimum flow becomes a separate scenario.

**D4 Crops**
- Food demand option A (recommended): 2015 demand equals rebuilt 2015 production, grown with a national index.
- Fodder: add it later from PBS fodder area plus a feed demand (flagged).
- Land-availability rule: as in spec 03.

**D5 Demand and socioeconomics**
- Municipal demand per person: about 84 l/day (current) or about 160 (AQUASTAT-implied).
- Population anchor: district sum rescaled to the national file (recommended).
- Rebuild the foreign nodes (recommended).
- Desalination bound: 0.16 km3 or sized to Karachi's gap (~0.9 km3).
- Manufacturing allocation proxy.

**D6 Infrastructure**
- Remove Kalabagh and Akhori from the 2030 baseline (recommended); add Gomal Zam.
- Fix the evaporation aggregation.
- Drop the 12 India and 2 of 3 Afghanistan transmission rows (keep CASA-1000).
- Map power plants to nodes with a thermal-share table (`ppl_basin_share_IRBP.csv`) and set seawater-cooling shares.

**D7 Fix the pre-existing model bugs for IRB as well** (section 4). Recommended yes. This changes the
24-node baseline, so re-solve it as `LTS_nexus_crop3` for an apples-to-apples IRB vs IRBP comparison.
The 2026-12-02 snapshot keeps the old one.

## 4. Code fixes (Phase 1, small, before the data build)

The bugs below affect IRB today, not only IRBP:

| Bug | Where | Effect today |
|---|---|---|
| Rural withdrawal read as zero (an xlsx overwrites the csv; keys don't match) | `demands.py:204-223` | rural_mw = 0 in the solved baseline |
| gw/sw historical capacity never matched (`14\|PAK` keys); values ~10× too large | `water_supply.py:248`, data file | no historical extraction capacity |
| Desalination historical file is a copy of the gw/sw file; a missing node gets unlimited saline extraction | `infrastructure.py:882` | 0 desal; unlimited risk |
| Reservoir evaporation fractions averaged, not summed (~12× low) | `storage.py:200` | evaporation loss understated |
| Canal electricity 0.0033 GWa/MCM = 28.9 kWh/m3 (R: ~0.29); double 25 % canal loss | `network/config.yaml`, network chain | canal energy ~100× too high |
| `context` undefined → NameError when the cropland limit is on (**the file was edited today at 11:02; check with the user**) | `crops/land_limit.py:63` | crash |
| Cooling climate impact compares "pakistan" with R12_PAK; `*_IRB` cooling files never read | `water_for_ppl.py:362, 53`; `build.py:188` | no-op |
| Missing `*_IRBP` crop files → yield multiplier silently 1.0 | `crops/common.py:238` | silent |
| Positional joins (depth file, e-flow cap) | `water_supply.py:555,578, 1131-1135` | fragile |

IRB hard-codes that block IRBP: `storage.py:226-228`, `build_monthly_data_IRB.py:61,173,177`,
`config.yaml:26/38/119`, `build_provincial_nodes_IRB.py:986`, `demands.py:200` (needs
`harmonized/IRBP/`), and local PAKISTAN→R12_PAK maps in `water_for_ppl.py:74` and
`water_supply.py:163,225`. Also, `basin_data.py` under-lists the files it checks. Spec 06 §6 gives a
one-line fix for each.

## 5. Build plan (dependency order)

```
Gate 0  decisions D1-D7 · node set v1.2 frozen · OneDrive files hydrated · downloads started
  │
Phase 1  code fixes (§4) + IRB baseline re-solve (D7)                       ~2 d
  │
Phase 2  foundation tables (parallel)                                       ~1.5 d
  ├─ node population table            build_node_population_IRBP.py   (demand)
  ├─ 0.5°/1 km coverage-weight tables  (part of build_hydrology_IRBP)  (hydrology)
  └─ dams table dams_IRBP.csv          build_infrastructure_IRBP storage (infra)
  │
Phase 3  variable builds (parallel where arrows allow)                      ~5-7 d wall-clock
  ├─ hydrology: qtot/qr/e-flow (+PET, H5)    build_hydrology_IRBP.py          2 d
  ├─ crops/land                              build_crop_zonal_IRBP.py,
  │                                          build_crop_data_IRBP.py          2-2.5 d
  ├─ irrigation floor sw/gw  ← crops area    build_irrigation_withdrawals_IRBP.py 1.5 d
  ├─ canal capacities (verified rows only)   build_canal_capacities_IRBP.py   rolling
  ├─ groundwater  ← irrigation gw split, qr  build_groundwater_IRBP.py        1.5 d
  ├─ demand + desal  ← population            build_demands_IRBP.py,
  │                                          build_desalination_IRBP.py       3-4 d
  └─ infrastructure  ← PET, links            build_infrastructure_IRBP.py     3-5 d
  │
Phase 4  assemble + validate                                                ~2 d
  build_monthly_data_IRB --code IRBP · multisector-pak data --basin IRBP (0 MISSING) ·
  cross-variable checks (§6) · build/solve IRBP · compare with IRB (national, provincial)
```

The work totals about 16-20 agent-days; with parallel agents, about 2 weeks of elapsed time after
Gate 0. Each build script writes `*_IRBP.csv` plus a QA sidecar (`qa_<variable>_IRBP.txt`) with its
checks.

## 6. Cross-variable checks (orchestrator, Phase 4)

1. Population: 39 nodes = national anchor (no border slivers lost); Karachi 18.5 M.
2. Crop area 22-23 Mha; provincial shares within 10 % of PBS where available.
3. Irrigation floor per node ≤ crop water requirement × irrigated area / efficiency × 1.5 (flag
   outliers). Provincial sw split within 3 points of IRSA.
4. sw floor of the canal-fed nodes ≤ sum of incoming canal capacities (otherwise infeasible or forced
   investment).
5. Per-node gw ≤ recharge + seepage + allowed fossil (D2). Saline nodes ~0.
6. Karachi balance (H8). M&I national total vs AQUASTAT.
7. Hydrology: old-footprint parity < 0.5 %; routed flows vs WAPDA rim stations.
8. Storage 26.4 km3 (2020) preserved; each dam in exactly one node.
9. Every `*_IRBP` file: 51 rows / BCU_names, correct order for positional files, no NaN.
10. Base-year solve: no slack on the floor; crop surplus ratio by crop (sugarcane and vegetables were
    2.4× / 4×).

## 7. Data to obtain

**On your machine, cloud-only. Set "Always keep on this device":**
- the thesis `ISIMP Water Model/Input Files` folder (1.24 GB for gfdl parity, 7.4 GB for the 5-GCM
  ensemble);
- the Fan et al. water-table rasters and the Wada abstraction folder (~1.5 GB).

**Free downloads:**
- GRanD v1.3
- a Geofabrik Pakistan OSM extract (power lines)
- WorldPop or GHS-POP + GHS-SMOD
- IIASA SSP database (Pakistan GDP and urbanisation)
- ISIMIP3b potential ET / climate forcing (H5)
- optional: GAEZ v4, SPAM 2010

**From people or institutions:**
- the harmonised water-use grids (.Rda) and the IIASA manufacturing CSVs (IIASA `P:/ene.model` or the
  LUMS thesis machine)
- canal design discharges and command-area maps (IRSA, WAPDA, provincial irrigation departments,
  KW&SC)
- tubewell counts for Sindh, KP and Balochistan
- a fresh/saline groundwater map (PCRWR / WAPDA SCARP)
- Quetta aquifer data; Karachi groundwater use
- desalination plant list
- a curated power-plant list (NEPRA / NTDC)
- Census 2017/2023 district urban/rural tables

## 8. Agent roster for Phase 3

The same six variable agents, each now **allowed to write only its own `*_IRBP.csv` outputs, its
build script and its QA sidecar**. Each agent works to its spec plus this plan's rulings. The
orchestrator runs the §6 checks after each delivery and rejects any file that fails them.
