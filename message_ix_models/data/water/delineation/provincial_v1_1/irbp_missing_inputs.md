# IRBP: input files still missing (status 2026-12-02, node set v1.1)

Basin code **IRBP** = provincial NEST nodes **v1.1** (51 nodes: 12 transboundary,
39 Pakistani). Transboundary: IRB ids 2-11 unchanged, AFG_1 split into
`101|AFGHAN_SOUTH` (AFG_1_gomal) and `102|AFGHAN_SOUTH` (AFG_1_kurram).
Pakistani ids 121-259 (<IRB parent id><k>; new nodes 251-259). Pakistani ids
were renumbered relative to the superseded v1 IRBP files (archived in
`provincial_v1/irbp/`), so never mix the two.
Present: `node/IRBP.yaml`, `delineation/basins_by_region_simpl_IRBP.csv`,
`delineation/basins_country_IRBP.csv`, `network/basin_links_IRBP.csv`.
Everything below exists only as `*_IRB.csv`. Built with
`build_provincial_nodes_IRB.py`; checked with `mix-models multisector-pak data --basin IRBP`
(no database access).

Two facts shape every item:

* **IRBP covers more land than IRB.** The 9 new nodes (SD_GudduSukkurLB,
  SD_KotriLB, SD_Thar, SD_Karachi, PB_SutlejPanjnadLB, BA_PishinLora,
  BA_KharanChagai, BA_Makran, BA_HingolHub; ~364 000 km2) lie outside the
  Indus footprint and have no IRB parent. A crosswalk split of IRB data cannot
  fill them: they need gridded recomputation or national data.
* **Foreign rows carry over, except AFG_1.** Ids 2-11 (`2|AFGHAN_NORTH` ...
  `11|INDIA_WEST`) are identical in IRB and IRBP, so their rows can be copied
  unchanged. **Every IRB row keyed to `1|AFGHAN_SOUTH` (AFG_1) must be split**
  between `101|AFGHAN_SOUTH` (gomal, 4 067 km2, 22 %) and `102|AFGHAN_SOUTH`
  (kurram, 14 309 km2, 78 %): gridded files by recomputation, tabular files by
  the area shares in `crosswalk_old_new.csv`. Until then an IRBP run has no data
  for the two AFG_1 pieces.
* **Proposed provinces.** Nodes nest inside South Punjab (SP), Bahawalpur (BW)
  and Hazara (HZ) as well as the provinces (except two small merges, 24 and 65
  km2, see `qa_v1_1.txt`). These pieces lie inside IRB parents, so a crosswalk
  split works for them.
  Pakistani ids do not overlap IRB (12-24), so no IRB Pakistani row can be
  matched to an IRBP node by mistake.

Crosswalk weights: `provincial_v1_1/crosswalk_old_new.csv` (area share of each
old PID in each new node) and `node_district_v1_1.csv` (node x district area
and SSP2-2025 population).

## A. Gridded: recompute from the grids for the 51 v1.1 polygons

Use `nodes_v1_1.gpkg`, SUM over cells (not mean). Hydrology CSVs are
**row-ordered** like `basins_by_region_simpl_IRBP.csv` (sorted by BASIN_ID),
not keyed by name.

| IRB file(s) | count | grid source |
|---|---|---|
| `availability/qtot_5y_{2p6,7p0,no_climate}_{low,med,high}_IRB.csv` | 9 | ISIMIP qtot |
| `availability/qtot_5y_m_{2p6,7p0,no_climate}_low_IRB.csv`, `qtot_monthly_{2p6,7p0}_IRB.csv` | 5 | ISIMIP monthly qtot (km3/yr rates) |
| `availability/qr_5y_*`, `qr_5y_m_*`, `qr_monthly_*` | 14 | ISIMIP qr |
| `availability/dis_5y_*`, `dis_5y_m_*`, `dis_monthly_*` | 14 | ISIMIP dis (outlet cell of each node: needs v1.1 outlets) |
| `availability/e-flow_*` (e-flow, e-flow_dis, e-flow_qr, e-flow_qtot; annual and 5y_m) | 24 | from the monthly dis/qtot/qr above |
| `availability/gw_energy_intensity_depth_IRB.csv` | 1 | water-table depth (Fan et al. 2013); note: keyed by `BCU_key` like `1|AFG` plus PID columns, not BCU_name |
| `crops/crop_input_data_IRB.csv` | 1 | SPAM 2010/2020 area and yield |
| `crops/crop_irrigation_water_IRB.csv` | 1 | GAEZ / CROPWAT irrigation requirement |
| `crops/land_availability_IRB.csv` | 1 | GAEZ suitability / land cover |
| `crops/bottom_up_crop_water_demand_IRB.csv` | 1 | derived: requirement x irrigated area |
| `monthly/hydrology_monthly_IRB.csv`, `monthly/irrigation_monthly_IRB.csv` | 2 | rebuild with `build_monthly_data_IRB.py` from the files above |
| `demands/harmonized/IRB/` (urban, rural, manufacturing withdrawal/return, rates) | dir | population/GDP grids (Huang et al. + SSP). A population split of IRB Pakistani columns is possible for the 22 river-basin nodes, but not for the 9 new nodes (Karachi alone is ~18 M people) |
| `infrastructure/projected_desalination_potential_km3_year_IRB.csv` | 1 | distance to coast; IRB has almost no coast, IRBP has Karachi, Makran, Hingol/Hub and the Kotri left bank |

## B. Tabular: split or copy with the crosswalk

| IRB file | what to do |
|---|---|
| `crops/historical_irrigation_withdrawals_IRB.csv` | split parent rows by irrigated-area share (LGRIP30), not plain area; new canal-fed nodes need canal-head data (`irrigation floor`) |
| `availability/historical_new_cap_gw_sw_km3_year_IRB.csv` | split by withdrawal share; keyed `1|AFG` style |
| `crops/crop_food_demand_IRB.csv` | split by population (`node_district_v1_1.csv`) |
| `crops/irrigation_electricity_fraction_IRB.csv`, `crops/emission_factor_IRB.csv` | copy parent value to each child; new nodes: take the nearest canal-fed parent |
| `crops/population_group_IRB.csv`, `gdp_per_capita_group_IRB.csv`, `irrigation_demand_growth_IRB.csv` | keyed by region group (REGION unchanged in IRBP). Copy foreign groups; **recompute PAKISTAN**: IRB's PAKISTAN group is the Indus part only (164 M in 2020), IRBP covers all of Pakistan (district SSP table) |
| `crops/crop_tech_data_IRB.csv`, `crops/irr_tech_data_IRB.csv`, `monthly/sectoral_monthly_profile_IRB.csv` | not node-keyed: copy as is |
| `ppl_cooling_tech/cooltech_cost_and_shares_country_IRB.csv`, `cooltech_cost_and_shares_ssp_msg_IRB.csv`, `power_plant_cooling_impact_MESSAGE_IRB.csv` | country-keyed: copy as is |

## C. Infrastructure: needs external data

| item | missing |
|---|---|
| `network/basin_links_IRBP.csv`, 10 canal rows | capacities blank (not invented): Guddu+Sukkur left bank feeders, Nara tail, Kotri left bank, KB Feeder to Karachi, Hub canal to Karachi, Sutlej Valley + Panjnad/Abbasia, Kachhi, Pat Feeder + Desert, Kirthar, Chashma Right Bank. Source: IRSA / WAPDA / provincial irrigation departments. The 10 link canals keep their measured capacities. Until filled, `network.py` writes no `historical_new_capacity` for these rows, so the model would have to *invest* in every canal that feeds the canal-fed nodes and Karachi |
| `network/basin_links_IRBP.csv`, 55 transmission rows | IRB routes mapped to the child pair with the longest shared border; check against the NTDC grid map |
| `network/basin_links_IRBP.csv`, 19 river rows | open review items in `links_review_v1_1.csv`; plus 3 nesting conflicts (PAK_12_HZ, PAK_5_BW, PAK_9_SP kept as small own nodes) awaiting a decision |
| `storage/dam_storage_capacity_GRANDv1.1_M_m3_PID.csv`, `monthly/storage_monthly_IRB.csv` | dams are keyed by old PID; assign each dam to a v1.1 node by coordinates (Tarbela, Mangla, Chashma, Hub, ...) |
| `crops/basin_irrigation_transfers_IRB.csv` | canal command transfers for 9, 16, 17, 18 (IRB ids); redo for v1.1 with command-area maps |
| `infrastructure/historical_capacity_desalination_km3_year_IRB.csv` | Karachi desalination plants. Note: the IRB file is byte-identical to `historical_new_cap_gw_sw_km3_year_IRB.csv` (gw/sw columns), so it looks like a placeholder copy |

## Code blockers (not files; this note does not change any code)

* `model/water/data/crops/common.py` reads hard-coded `*_IRB.csv` crop file
  names, not `*_{context.regions}.csv`. An IRBP run would use the IRB crop files:
  foreign rows would still match, Pakistani rows would match nothing (silently
  no crops in Pakistan).
* `model/water/data/storage.py` maps dams through the IRB PID crosswalk
  (`_pid_crosswalk.CROSSWALK`); with IRBP, no dam would match.
* `model/water/data/water_for_ppl.py` tests `context.regions == "IRB"` to pick
  the `R12_GLB` node; with IRBP it would look for `IRBP_GLB`.
* `model/water/cli.py` sets `type_reg = "basin"` only for `IRB`. The multisector-pak
  workflow sets it itself, so this matters only for `mix-models water-ix`.
* `project/multisector_pak/basin_data.py` (the `multisector-pak data` list) does not
  list `monthly/*`, `*_5y_m_*`, `dis_monthly`, `bottom_up_crop_water_demand`,
  `cooltech_cost_and_shares_ssp_msg` or the storage files, so its MISSING count
  understates the gap. Its current output for IRBP: 4 spatial files present,
  11 required and 14 recommended or optional files missing.
