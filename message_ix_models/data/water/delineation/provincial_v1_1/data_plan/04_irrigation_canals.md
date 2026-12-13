# 04 Irrigation withdrawals (the irrigation floor) and canals: IRBP v1.1 spec

Agent: irrigation withdrawals & canals. Status: SCOPING ONLY (2026-12-11). Nothing under
`data/`, `model/` or `project/` was changed. Probes and their outputs are in
`C:/Users/IST/AppData/Local/Temp/claude/s/629371624136/scratchpad/irrigation/` (p1-p10 `.py`,
`lgrip30_v1_1_nodes_D10.csv`, `cheema_v1_1_nodes.csv`, `irb_floor_split_probe.csv`,
`irbp_floor_proposal_probe.csv`).

## Headline findings

1. **There is a gridded source for the floor on disk.** `IRR_cw.img` / `IRR_gw.img` (1 km, UTM 42N)
   in the old R-model input folder hold canal water and groundwater irrigation in mm/yr. They sum to
   120.6 km3 (cw) and 67.1 km3 (gw, raw with negative cells; 74.7 with negatives clipped). These are
   exactly the "122 km3 canal + 67 km3 groundwater" of Cheema et al. (2014) that `crops/config.yaml`
   uses as the target. They cover the Indus Basin Irrigation System (IBIS), including the Sindh left
   bank and Sutlej left-bank commands that IRB did not have, so they can be summed on the v1.1
   polygons directly (contract method 1).
2. **The current Pakistan target counts India too (config bug, user decision).**
   `config.yaml:81-82` sets `PAKISTAN: {sw 122000, gw 67000}` MCM. But 24.8 km3 cw and 18.5 km3 gw of
   the raster lie in Indian Punjab, Haryana and Rajasthan, outside every node, and another 8.4 cw /
   15.3 gw lie in the IND nodes. **Pakistan's part is 87.6 km3 cw (farm gate) + ~40.8 km3 gw.** The
   sw target of 122 happens to be close to Pakistan's canal-head withdrawal (IRSA ~92-104 MAF =
   114-128 km3), which is the right level because the floor acts on diversion at the source. The gw
   target of 67 is ~1.6x Cheema's Pakistan value. See section 8.
3. **`basin_irrigation_transfers_IRB.csv` is never read by the model.** Only `build_crop_data_IRB.py`
   and the `nest-pak data` list (`basin_data.py:131`) mention it. In the R model it was PCR-GLOBWB
   (Wada) irrigation withdrawal in canal-served cells *outside* the IRB footprint, credited to the
   nearest Pakistani PID: PAK_10 22.6, PAK_4 14.3, PAK_5 8.2 km3/yr (45.0 km3). The two IND_4 rows are
   the Indira Gandhi canal (138 m3/s) and Sutlej-Yamuna Link (136 m3/s) exports, ~4.3 km3/yr each.
   **In IRBP it is superseded** for the Pakistani rows (decision 4).
4. **The 201.7 km3 in memory is the raw file total, not the floor.** Raw annual totals are
   sw 98.27 + gw 37.57 = 135.8 km3 for Pakistan and sw 34.18 + gw 31.67 = 65.9 km3 for the foreign
   nodes, so sw 132.45 + gw 69.24 = 201.7 km3. With `irrigation_floor_target` on, the floor the model
   actually uses is 189 km3 for Pakistan (x1.241 sw, x1.783 gw), or 254.9 km3 with the foreign nodes.
5. **Canal electricity looks 100x too high (code/config, not data).** `network/config.yaml` sets
   `canal_conv` / `canal_lined` / `interbasin_canal` `electricity_intensity_gwa_per_mcm: 0.0033`,
   which is 28.9 kWh/m3. The R model uses 12 MW per MCM/day (`basin_msggdx_technologies.r` ~l.12370),
   which is 0.288 kWh/m3 = 3.3e-5 GWa/MCM. For comparison, `irrigation_source.py` converts 6 MW per
   MCM/day with `mw_per_mcm_day_to_gwa_per_mcm`. IBIS canals run by gravity. With ~40 km3/yr of new
   canal flow in IRBP, this error would dominate results.
6. **Canal head withdrawals are on disk.** WAPDA WRMD daily barrage upstream/downstream flows
   (1976-2026) and IRSA canal-head withdrawals by province (Economic Survey tables) cover Pakistan.
   The WRMD data reproduces IRSA: Punjab ~56 MAF net, Sindh plus Balochistan feeders ~43.5 MAF.

## 1. Files covered (IRB name -> IRBP name, schema)

| IRB file | IRBP file | schema / unit / keys | rows | read by model? |
|---|---|---|---|---|
| `crops/historical_irrigation_withdrawals_IRB.csv` | `..._IRBP.csv` | `node,time,tec,value`. node = BCU_name; time = month 1..12; tec in {`irrigation_sw_diversion`,`irrigation_gw_diversion`}; value = **MCM/day** monthly mean rate (one climatology, no year). Reader day-weights to MCM/yr (`common.py:261-298`). Row order irrelevant (keyed). | 490 (21 nodes x 12 x 2, some zero rows) | yes: `common.read_historical_irrigation_withdrawals` -> floor `hist_irr_withdrawal_<node>` (`irrigation_tech.py:614-707`), sw/gw diversion `historical_new_capacity` (`irrigation_source.py:232,283-289`) |
| `crops/basin_irrigation_transfers_IRB.csv` | **not built for IRBP** (superseded, see 4) | `node,units,month,value` (MCM/day), keys 16/17/18 PAKISTAN and 9 INDIA_EAST (twice: IG canal and SYL, so there are duplicate keys) | 60 | **no** (only `build_crop_data_IRB.py:165`, `basin_data.py:131`) |
| `crops/irrigation_demand_growth_IRB.csv` | `..._IRBP.csv` | `region,year,demand_index`, region = REGION group, annual 2010-2060, 1.0 at 2015 | 306 | only if `irrigation_floor_growth: true` (it is false, `config.yaml:68`) |
| `crops/irrigation_electricity_fraction_IRB.csv` | `..._IRBP.csv` | `node,fraction` (grid-electric share of pumping) | 24 | **no** (only `basin_data.py:128`). The values 0.15 for ids 1-5, 12, 21, 23, 24 look like a default fill |
| `crops/irr_tech_data_IRB.csv` | `..._IRBP.csv` | `irr_tech,par,time,unit,value`, not node-keyed (7 methods x 8 pars) | 56 | yes (`common.read_irr_tech_data`) -> copy as is |
| `monthly/irrigation_monthly_IRB.csv` | `..._IRBP.csv` | `source,node,year,month,value,share,unit`, value in **MCM per month**. Three sources: historical canal / tubewell withdrawal (year NaN) and crop water requirement x 2015 irrigated area (years 2010..2060) | 1960 | reference only (`project/nest_pakistan/monthly_data.py:94`) |
| `network/basin_links_IRBP.csv` (canal rows) | same (exists) | `from_basin,to_basin,link_type,name,distance_km,existing_capacity,capacity_unit,bidirectional,source`, capacity in **MCM/year** (= m3/s x 31.536) | 20 `canal_conv`: 10 link canals with capacity, 10 blank | yes: `network.py:141-200, 263-508` |

## 2. How the IRB files were built (scripts, raw sources, known bugs)

* **historical_irrigation_withdrawals**: `build_crop_data_IRB.py:180` filters
  `crops/raw/historical_irrigation_withdrawals_act.csv` (R model, `crop_yields.r` ~l.805: crop water
  requirement x 2010 irrigated area / efficiencies) to the baseline climate and maps PID to BCU_name
  with `_pid_crosswalk.CROSSWALK`. Known issues:
  - The R model's spatial pattern is odd in places. PAK_4 (17|PAKISTAN, Kotri reach) has sw 21.9 km3
    raw on 5,934 km2 of LGRIP30 irrigated land (4.6 m/yr). Cheema gives PAK_4 + SD_KotriLB together
    12.8 km3, and the whole Kotri barrage diverts only 13.65 km3/yr (WRMD, both banks). PAK_12 has
    sw 7.3 km3 raw against Cheema 2.4. Parent-level shares are in section 7.
  - The command areas outside the basin (Sindh left bank, Sutlej left bank) are **not** in the floor;
    they were in the unread transfers file. Scaling to the Cheema total (which includes them) pushes
    their demand into the river nodes PAK_4/5/10.
  - The target in `config.yaml` is the whole-basin total, India included (headline 2).
* **basin_irrigation_transfers**: R `input_data_scripts/irrigation_transfers.r` (Wada PCR-GLOBWB
  PIrrWW 2010 in irrigated cells within 0.3 deg of `indusbasinorg/canals.shp` but outside the basin,
  credited to the nearest Pakistani PID, plus IG canal 138 m3/s and SYL 136 m3/s at IND_4) ->
  `build_crop_data_IRB.py:165` (reshape only).
* **irrigation_demand_growth**: `build_irrigation_demand_growth_IRB.py` = GCAM-style index
  (pop x (gdp_pc)^0.3) from `population_group_IRB.csv` / `gdp_per_capita_group_IRB.csv`
  (`build_pop_gdp_group_IRB.py`). In IRB the PAKISTAN group is the Indus part only.
* **irrigation_electricity_fraction**: `build_crop_data_IRB.py:158` from the R model's
  `irrigation_electricity_fraction.csv` (`indus_electric_share_of_irrigation.pdf`).
* **irr_tech_data**: `build_crop_data_IRB.py` (flat, from R `irr_tech_data.csv`).
* **irrigation_monthly**: `build_monthly_data_IRB.py:143-163` from the withdrawals file plus
  `crop_irrigation_water` x `crop_input_data` (`crop_irr_land_2015`).
* **canal rows**: `build_provincial_nodes_IRB.py:106-127` (10 command/city supply links with
  approximate coordinates, capacity blank by design), `:765-790` (10 inter-river link canals from
  `network/raw/indus_bcu_canals.csv`, capacity in m3/s), `:960-983` writes `basin_links_IRBP.csv`
  with `existing_capacity = cap x 31.536` (MCM/yr) or NaN.
* **What a blank capacity does** (`network.py:472-490`): `historical_new_capacity` is written only if
  `existing_capacity` is not NaN. A blank row gets the full technology (input, output with 0.75
  efficiency, electricity, costs `5000 USD/MCM/km x distance`, lifetime 50 years) but **no capacity**,
  so every MCM it carries must come from new investment (`CAP_NEW`). Unlike the R model
  (`basin_msggdx_technologies.r` ~l.12425-12437), the Python port writes no `bound_total_capacity_lo`
  (keep historical canals) and no `bound_activity_lo` (minimum 20 % flow). Two rows have the same
  from/to pair (Pat Feeder+Desert and Kirthar, both 183->191). `_dedupe_technology_names`
  (`network.py:100-117`) handles this with a `#2` suffix. Historical capacity is set at one vintage
  (the last year before the first model year) and lasts 50 years.

## 3. Raw sources found on disk

| source | path | content | resolution / years | covers 51 nodes? |
|---|---|---|---|---|
| **Cheema et al. (2014) canal / groundwater irrigation rasters** | `C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/Model Development/Code Files/indus_model/input/IRR_cw.img`, `IRR_gw.img` | irrigation water by source, mm/yr (cw 188-1787 mm; gw -350..1937 mm, negatives = net recharge cells) | 1 km, EPSG:32642; year presumably 2007 (Cheema 2014), **provenance and unit to confirm** | IBIS command only (valid cells: 255,928 cw / 197,245 gw). Zero / outside: GB, AJK, Hazara, most of PAK_7_KP (27 % in extent), BA_PishinLora (17 %), BA_HingolHub, Makran, Kharan, SD_Karachi; SD_KotriLB 77 % in extent |
| **LGRIP30 2015** (irrigated / rainfed cropland) | `C:/Users/IST/Downloads/LGRIP30_001-20260921_065306/LGRIP30_2015_N{20,30}E{60,70}_*.tif` (plus a global tile set in `.../LGRIP30_001-20260929_051328/`) | classes 0 water, 1 non-crop, 2 irrigated, 3 rainfed | 30 m, 2015; tiles span 20-40N, 60-80E | all Pakistani and AFG/IND nodes; CHN nodes partly outside (no irrigation there anyway) |
| **WAPDA WRMD rim-station / barrage flows** | `C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/CWatM - Indus/Hydro-Met_Data_for_LUMS_from_WAPDA/Cleaned_Data/combined/WRMD_flows_daily_cusecs.csv` (raw: `WRMD data for LUMS/Discharge data for LUMS 1976 to Date.xlsx`) | daily upstream / downstream (cusecs) at 15 barrages (Jinnah = "Kalabagh", Taunsa, Guddu, Sukkur, Kotri, Rasul, Marala, Khanki, Qadirabad, Trimmu, Panjnad, Balloki, Suleimanki, Sidhnai, Islam), Tarbela/Mangla/Chashma in/out, Ravi at Shahdra, Kabul at Nowshera | daily, Apr 1976 - Sep 2026, ~100 % coverage 2010-20 (Islam 83 %, Taunsa 96 %) | barrage level, so canal head by barrage (both banks combined); maps to nodes through the commands |
| **IRSA canal head withdrawals by province** | `C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/MESSAGE-Pakistan/Calibration Documents/Economic_Survey_2023_24.pdf` (Table 2.13), also `economic_survey_2017_18.pdf`, `Economic_Survey_2010-2011.pdf`, `FABLE/Data/PakEconSurv/Economic Survey 2000-2001.pdf` | MAF by province, Kharif / Rabi | seasonal, 2 years per survey | province level |
| Canal geometry (no names or capacities) | `.../indus_model/input/indusbasinorg/canals.shp` (137 polylines, EPSG:4326, bbox 67.2-74.7E, 24.1-34.5N); `Hakra_Disty_command(_area).shp` (Hakra distributary command polygons only, 72.3-73.4E) | main canal lines; one local command map | - | no command-area polygons for IBIS |
| Inter-river link canals | `data/water/network/raw/indus_bcu_canals.csv`, `.../indus_model/input/indus_inter_river_canals.csv` | 10 link canals, capacity in m3/s (Indus Waters settlement plan) | - | already in IRBP |
| R-model irrigation inputs | `.../indus_model/input/historical_irrigation_withdrawals_act.csv`, `basin_irrigation_transfers.csv`, `electric_share_of_irrigation.csv`, `irrigation_electricity_fraction.csv`, `Indus_irrigated_bcu.shp`, `FAO_global_map_irrigated_areas_v5/irr_area_pct11.tif`, `Wada_groundwater_abstraction/gw_punping_urb_rur_irr.csv` | as named | - | IRB PIDs only |
| LGRIP30 shares on IRB polygons (previous work) | `C:/Users/IST/Documents/WIT-WORK/NEST-Pakistan/NEST_IRB/data/lgrip30_{basin,province}_shares_IRB.csv`, `.../outputs/crosscheck_spam_vs_lgrip30_province.csv` | IRB-polygon zonal stats | - | IRB polygons only |

Not found on disk (searched WIT-WORK, OneDrive, OneDrive-HEC, the HEC SharePoint sync, Downloads,
Desktop; C: is the only drive): IRSA canal-wise daily or 10-daily withdrawals, canal command area
shapefiles for the IBIS, any table of canal design discharges (cusecs) apart from the 10 link canals,
or the Water Apportionment Accord tables.

## 4. Method per node class

### 4a. Floor (historical_irrigation_withdrawals_IRBP)

Proposed spatial key: **Cheema rasters summed on the v1.1 polygons** (method 1). They split water by
source (sw/gw), carry water intensity and not just area, and include the new canal-fed nodes. The
total is set nationally by `irrigation_floor_target` in the reader (`common.py:289-297`), so the
absolute values in the file only set the distribution between nodes. Keep the IRB schema (monthly
MCM/day).

| node class | sw (canal) | gw (tubewell) | monthly shape |
|---|---|---|---|
| Foreign ids 2-11 | copy IRB rows unchanged | copy | copy |
| AFG_1 split (`101`/`102`) | split `1|AFGHAN_SOUTH` by **LGRIP30 irrigated** share: kurram 462 km2 (98.9 %), gomal 5 km2 (1.1 %). Area shares (78/22) would put 22 % of the irrigation on almost no irrigated land: see deviation 10 | same | parent's |
| 30 nested river-basin nodes inside IBIS | Cheema cw on the node. Fallback (contract method 2): split the IRB parent by Cheema cw share within the parent, else by LGRIP30 irrigated share | Cheema gw (negatives clipped to 0) | IRB parent's monthly profile, per tec |
| Nested nodes outside IBIS (PAK_1_JK, PAK_1_HZ, PAK_8_*, PAK_11/13_GB, PAK_12_BA/IS/HZ, PAK_5_BA, upper PAK_7_KP) | 0 from Cheema. **Gap**: KP civil canals (Swat, Kabul River, Warsak) and AJK/GB channels. Use LGRIP30 irrigated x IBIS cw intensity (0.47 m/yr), or provincial statistics, flagged | LGRIP30 irrigated x IBIS gw intensity (0.22 m/yr), flagged | IRB parent's |
| New canal-fed nodes (SD_GudduSukkurLB, SD_KotriLB, SD_Thar, PB_SutlejPanjnadLB) | Cheema cw (10.12 / 9.79 / 1.69 / 6.48 km3 farm gate). The sw must arrive **through the canal links**: there is no local runoff source | Cheema gw (2.28 / 0.62 / 0.00 / 2.69) | sw: WRMD seasonal profile of the source barrages (Guddu+Sukkur; Kotri; Suleimanki+Islam+Panjnad), from up-down flows 2010-2020. gw: profile of the nearest canal-fed parent (PAK_5 / PAK_4 / PAK_10) |
| SD_Karachi | ~0 irrigation (Cheema 0.03 km3). Karachi's canal water is municipal (demand agent) | 0 | - |
| New Balochistan closed basins (PishinLora, KharanChagai, Makran, HingolHub) | 0 canal from the Indus. Local karez / spate / Hub left-bank irrigation not covered | **Gap**: Pishin-Lora / Quetta valley pumping is large and depleting. LGRIP30 irrigated (344 / 63 / 72 / 900 km2) x 0.22 m gives only ~0.3 km3, which is probably too low. Needs Balochistan Irrigation Dept / WAPDA groundwater studies | flat or nearest |

What the proposed key does (probe `irbp_floor_proposal_probe.csv`, with today's targets 122/67
applied by the reader). Selected nodes, km3/yr:

| node | sw | gw | | node | sw | gw |
|---|---|---|---|---|---|---|
| SD_GudduSukkurLB | 14.1 | 3.7 | | PAK_9_PB | 9.5 | 11.7 |
| SD_KotriLB | 13.7 | 1.0 | | PAK_10_SP | 8.4 | 8.8 |
| PAK_6_SD | 13.7 | 4.2 | | PAK_10_PB | 6.5 | 6.3 |
| PB_SutlejPanjnadLB | 9.0 | 4.3 | | PAK_3_SP | 6.0 | 2.1 |
| PAK_6_BA (Pat/Kirthar/Kachhi) | 5.1 | 2.8 | | PAK_2_PB | 5.5 | 5.6 |
| PAK_5_SD | 4.5 | 2.9 | | PAK_4_SD | 4.1 | 1.8 |
| SD_Thar | 2.4 | 0.0 | | PAK_12_KP (CRBC) | 0.3 | 0.1 |

The 4 new canal-fed nodes take **39.2 km3 sw** (32 % of Pakistan's sw floor). This is close to the
45 km3 of the old R-model transfers.

### 4b. Canal links (basin_links_IRBP canal rows)

* Keep the 10 measured link canals. Missing: BS-II (Balloki-Sulemanki II), UCC/BRBD upper parts,
  Lower Jhelum feeder (orchestrator to decide whether to add them).
* Fill the 10 blank rows **only from verified sources**. Until then they stay blank (the model
  invests). Literature design values to verify are listed below. **They are not data. Every value
  needs verification.** Conversion: 1 cusec = 0.02832 m3/s, so 1,000 cusecs = 28.3 m3/s = 893 MCM/yr.

| link (from -> to) | canals | design discharge, literature (NEEDS VERIFICATION) | ~MCM/yr if confirmed | verify against |
|---|---|---|---|---|
| PAK_5_SD -> SD_GudduSukkurLB | Ghotki Feeder (Guddu LB); Rohri, Khairpur East, Khairpur West (Sukkur LB); Nara if routed here | Ghotki ~8,490; Rohri ~10,887; Khairpur E ~2,094; Khairpur W ~1,940 cusecs. Sum without Nara ~23,400 (663 m3/s); with Nara ~37,000 | ~20,900 (without Nara) / ~33,100 (with) | Sindh Irrigation Dept / SIDA barrage pages; World Bank Sindh Barrages Improvement Project and Sukkur Barrage rehabilitation documents; IRSA |
| PAK_5_SD -> SD_Thar | Nara canal (tail: Thar, Umerkot) | Nara head ~13,649 cusecs (386 m3/s) is only an upper bound; tail share unknown | <=12,200 | SIDA Nara Canal Area Water Board |
| PAK_4_SD -> SD_KotriLB | Fuleli, Pinyari, Akram Wah (Lined Channel) | Fuleli ~14,350; Pinyari ~13,636; Akram Wah ~4,100 cusecs, ~32,100 total (909 m3/s) | ~28,700 | SIDA Kotri barrage; Left Bank Canals AWB; WB Sindh Barrages project (Kotri) |
| PAK_4_SD -> SD_Karachi | KB Feeder -> Keenjhar -> K-I..K-III conduits | Karachi bulk system ~650 MGD (~1,200 cusecs Indus allocation, ~34 m3/s). K-IV phase I +260 MGD under construction. The KB Feeder itself is larger (irrigation + Keenjhar) | ~1,080 (city supply) | KWSC / KW&SC; WAPDA K-IV PC-1 |
| BA_HingolHub -> SD_Karachi | Hub dam -> Hub canal | Karachi share ~100 MGD (~5.3 m3/s). Delivery depends on the dam level | ~166 | WAPDA Hub dam; KW&SC |
| PAK_10_PB -> PB_SutlejPanjnadLB | Sutlej Valley Project: Fordwah, Eastern Sadiqia (Suleimanki LB), Bahawal, Qaim (Islam LB), Panjnad, Abbasia (Panjnad LB) | individual values too uncertain to quote. Order of 20,000-30,000 cusecs total (570-850 m3/s) | ~18,000-27,000 | Punjab Irrigation Dept canal list (design discharge), Bahawalpur zone; IRSA |
| PAK_12_SP -> PAK_6_BA | Kachhi canal (Taunsa) | design ~6,000 cusecs (170 m3/s). Phase I is built to a fraction of this | <=5,360 | WAPDA Kachhi Canal PC-1; IRSA |
| PAK_5_SD -> PAK_6_BA | Pat Feeder + Desert (Guddu RB) | Pat Feeder ~6,700 cusecs after remodelling; Desert shared with Sindh (Jacobabad). Balochistan's Accord share for all its Indus canals is 3.87 MAF/yr (4.77 km3, 151 m3/s average) | Pat ~6,000; cap the Balochistan total by the Accord | Balochistan Irrigation Dept; IRSA; Water Apportionment Accord 1991 |
| PAK_5_SD -> PAK_6_BA (#2) | Kirthar canal (from the North West canal, Sukkur RB) | Kirthar ~2,400 cusecs?; NW canal head ~5,145 | ~2,100 | SIDA; Balochistan ID |
| PAK_12_PB -> PAK_12_KP | Chashma Right Bank Canal | ~4,500-5,000 cusecs (127-142 m3/s) | ~4,000-4,500 | WAPDA / ADB CRBC project documents; KP Irrigation Dept |

Topology issues (for the orchestrator / links owner, found here):
* **Nodes are not commands.** SD_KotriLB contains Rohri and Nara tail commands (Hyderabad, Matiari,
  Tando Allahyar, Mirpurkhas, Sanghar). Evidence: its Cheema cw (9.79 farm gate, ~14 at the head)
  roughly equals Kotri barrage's whole diversion (13.65 km3, both banks including the KB Feeder).
  A link from the Sukkur LB (PAK_5_SD or SD_GudduSukkurLB) to SD_KotriLB is needed, or a
  command-share split of the node's floor.
* Nara is named in two rows (GudduSukkurLB and Thar). Do not count it twice: route
  `SD_GudduSukkurLB -> SD_Thar`, or give the Thar row only the tail share.
* The Panjnad/Abbasia offtake is at Panjnad barrage (Panjnad junction, PAK_10_SP / PAK_3_SP), not
  in PAK_10_PB. Islam is on the BW / SP reach. Consider 2-3 source rows.
* Pat Feeder + Desert come from Guddu. Check that Guddu sits in PAK_5_SD (not PAK_5_SP/BA).
* Conveyance is counted twice. A canal-fed node's sw passes `canal_conv` (efficiency 0.75) and then
  `irrigation_sw_diversion` (efficiency 0.75, seepage 0.25), so 56 % reaches the field, against
  ~70 % in reality (Cheema farm gate / WRMD head = 0.69). Proposal: a `canal_feeder` link type with
  efficiency ~0.95, no pumping and gravity costs, or efficiency 1 on command feeders.
* India's exports out of the basin (IG canal + SYL, ~8.6 km3/yr from IND_4) are in neither
  `basin_links_IRB.csv` nor `basin_links_IRBP.csv`. They could be `interbasin_canal` SINK rows from
  `9|INDIA_EAST` (owner: hydrology / links agent).

### 4c. Other files
* `irrigation_electricity_fraction_IRBP`: copy parent values to children. New canal-fed nodes take
  the parent of their source (SD_GudduSukkurLB, SD_Thar <- PAK_5 0.05; SD_KotriLB <- PAK_4 0.15;
  PB_SutlejPanjnadLB <- PAK_10 0.31). **Balochistan closed basins: not PAK_6 (0.03).**
  Quetta / Pishin tubewells are largely grid-electric and subsidised. Use provincial data
  (Balochistan tubewell census / QESCO). The file is not read by the model, so this is low priority.
* `irr_tech_data_IRBP`: copy as is.
* `irrigation_demand_growth_IRBP`: rebuild with `build_irrigation_demand_growth_IRB.py` using an
  all-Pakistan PAKISTAN population / GDP group (from the crops / demand agent's
  `population_group_IRBP.csv`). It is off by default, so low priority.
* `irrigation_monthly_IRBP`: run `build_monthly_data_IRB.py --code IRBP` once the floor file and the
  crops agent's `crop_irrigation_water_IRBP` / `crop_input_data_IRBP` exist.

## 5. Dependencies

Needs:
* Crops / land agent: `crop_input_data_IRBP` (irrigated area 2015), `crop_irrigation_water_IRBP`
  (for the monthly reference and the bottom-up cross-check), `population_group_IRBP` /
  `gdp_per_capita_group_IRBP` (growth index).
* Groundwater agent: gw floor (decision on the gw target); fossil vs renewable split for Pishin-Lora;
  `historical_new_cap_gw_sw_km3_year_IRBP` is split by my sw/gw node shares.
* Hydrology agent: canal-fed nodes get no runoff-based sw. Confirm the e-flow and availability
  treatment for nodes whose `water_source` is `canal`.
* Infrastructure / links owner: canal topology fixes (4b), the canal electricity bug, dam-to-node
  mapping (Hub dam -> BA_HingolHub, Chashma -> PAK_12_PB) for the Karachi links.
* Municipal / industrial agent: Karachi bulk supply (KB Feeder 650 MGD, Hub 100 MGD) uses the same
  two links. Agree the capacities.

Provides: per-node sw/gw floor and shares (all 39 Pakistani nodes), monthly sw profiles from WRMD,
the canal-capacity verification table, and province benchmarks.

## 6. Model-reader / code blockers

| # | where | issue | severity |
|---|---|---|---|
| B1 | `data/water/crops/config.yaml:81-82` with `common.py:289-297` | `irrigation_floor_target.PAKISTAN` = Cheema whole-basin total (India included). Pakistan-only: cw 87.6 (farm gate), gw ~40.8. The sw floor acts at the source (canal head), where IRSA gives 114-128 km3 | high (decision) |
| B2 | `data/water/network/config.yaml:39,53,69` | `electricity_intensity_gwa_per_mcm: 0.0033` = 28.9 kWh/m3. R model: 12 MW per MCM/day = 3.3e-5 GWa/MCM. ~100x too high for gravity canals | high (bug) |
| B3 | `network.py:472-490` | blank capacity -> no `historical_new_capacity`, so new investment is needed. Also no `bound_total_capacity_lo` / `bound_activity_lo` as in R (~l.12425-12437) | medium |
| B4 | `network/config.yaml` canal_conv (0.75) with `irrigation_source.py:117` (sw diversion 0.75) | conveyance loss counted twice for canal-fed nodes | medium |
| B5 | `irrigation_tech.py:665` (`set(all_withdrawal.node) & set(hist_lookup.index)`) | a node with no row in the floor file gets **no floor**; zero rows are skipped (`base_floor <= 0`). The new nodes must be in the file | info |
| B6 | `common.py:124` | already uses `basin_code(context)`, so IRBP crop files are picked up. The "hard-coded `*_IRB.csv`" blocker in `irbp_missing_inputs.md` is **out of date** for crops | info |
| B7 | `basin_data.py:131` | lists `basin_irrigation_transfers` as an item. Mark it superseded for IRBP so the MISSING count does not include it | low |
| B8 | `irrigation_electricity_fraction`, `basin_irrigation_transfers` | no model reader at all | info |
| B9 | nest-pak env `rasterio.transform.xy` crashes (0xc06d007f). Use the affine directly (as in the probe p7) | tooling |

## 7. Checks and benchmarks (computed)

**National canal head (sw source level).**
* IRSA (Economic Survey 2023-24, Table 2.13), MAF: Kharif 2023 + Rabi 2023-24 = Punjab 48.03,
  Sindh 40.41, Balochistan 2.51, KP 1.49, **total 92.44 MAF = 114.0 km3**. Shares: Punjab 52.0 %,
  Sindh 43.7 %, Balochistan 2.7 %, KP 1.6 %.
* Kharif 2022 (flood year) + Rabi 2022-23 = 72.64 MAF.
* Economic Survey 2017-18, Table 2.17: Kharif 2016 + Rabi 2016-17 = Punjab 52.32, Sindh 44.17,
  Balochistan 3.03, KP 1.51, **total 101.03 MAF = 124.6 km3** (51.8 / 43.7 / 3.0 / 1.5 %).
  Kharif 2017 + Rabi 2017-18 = 94.13 MAF (Punjab 48.27, Sindh 41.12, Balochistan 3.19, KP 1.55).
* Long-run IRSA averages are usually quoted as ~100-104 MAF (123-128 km3).
* Water Apportionment Accord 1991: Punjab 55.94, Sindh 48.76, KP 5.78 (+3.0 civil canals),
  Balochistan 3.87 MAF.

**WRMD barrage diversions, upstream minus downstream, Apr 2010 - Mar 2020 mean (probes p2, p5).**
* Gross: Punjab barrages 110.2 km3, Sindh barrages 53.6 km3 (43.5 MAF, includes the Balochistan
  feeders).
* Link canal transfers removed by mass balance: RQ 10.2, QB 14.8, BS <=11.1, TS 6.7. The MR, SMB
  and TP balances come out slightly negative (noise).
* **Punjab net ~68.9 km3 (55.9 MAF)**. With Sindh + Balochistan 43.5 MAF and KP (not observed)
  ~1.5-4 MAF, the total is ~101-103 MAF, consistent with IRSA.
* Sukkur 28.6, Kotri 13.65, Guddu 11.4, Jinnah (Thal) 5.3, Taunsa 9.0 km3.
* Sindh barrages' monthly profile (MCM/day): Jan 49, Feb 83, Mar 84, Apr 78, May 120, Jun 223,
  Jul 303, Aug 255, Sep 228, Oct 144, Nov 103, Dec 88.

**Cheema rasters on v1.1 (Pakistan only, km3/yr).** cw 87.6 = PB 45.4 (51.8 %; PB 21.7 + SP 23.6),
SD 37.7 (43.0 %), BA 3.7 (4.2 %), KP 0.8 (0.9 %). gw 40.8 = PB 29.6, SD 8.4, BA 1.7, KP 1.0.
* cw / WRMD head = 0.69 overall, which fits farm-gate data (Sindh 0.77, Punjab 0.66).
* Thal (PAK_12_PB/SP, Cheema 2.2 vs Jinnah 5.3 head) and CRBC / KP look low in Cheema. Flag.

**Current IRB floor split by province** (IRB parents split by LGRIP30 irrigated share, scaled
122/67, new nodes empty): PB 59.5 %, SD 32.0 %, BA 5.5 %, KP 2.6 % of sw+gw. sw only: PB 52.9 %,
SD 38.2 %, BA 6.0 %, KP 2.7 %. The Sindh share is low because the left-bank commands are missing.

**Proposed IRBP split** (Cheema key, sw only): PB 51.9 %, SD 43.0 %, BA 4.1 %, KP 0.9 %. This
matches IRSA 2023-24 (52.0 / 43.7 / 2.7 / 1.6). KP is too low; see gaps.

**IRB parents vs Cheema groups** (each parent plus its associated new nodes, share of Pakistan sw):

| | PAK_4 | PAK_5 | PAK_10 | PAK_12 |
|---|---|---|---|---|
| IRB | 22.3 % | 12.2 % | 19.6 % | 7.4 % |
| Cheema | 14.6 % | 19.9 % | 23.0 % | 2.8 % |

All other parents agree within ~2 points.

**LGRIP30 irrigated area on v1.1** (D=10 decimation, ~300 m): Pakistan 191,581 km2 (IRB footprint
153,139; new nodes 38,442). By node class: canal-fed SD_GudduSukkurLB 15,548, PB_SutlejPanjnadLB
10,584, SD_KotriLB 9,043, SD_Thar 1,778 km2.

Checks the build script must run:
1. Sum over the 39 Pakistani nodes = national target (after the reader's scaling), and before
   scaling equal to the Cheema Pakistan total within 1 %.
2. Children of each IRB parent (Cheema-based) against the IRB parent: report the ratio. Not
   required to match, because the key changes. Under the fallback crosswalk method, require a match
   within 1 %.
3. Foreign rows byte-identical to IRB. `101 + 102 == 1|AFGHAN_SOUTH` per (time, tec).
4. Province shares of sw against IRSA (latest 3-5 years from the Economic Survey tables), within
   +-5 points.
5. Each blank / filled canal link: the node's sw floor / 0.75 must be <= capacity (else infeasible
   or forced investment). Today: GudduSukkurLB ~18.8 km3 at the head against ~20.9-33.1 (literature);
   KotriLB ~18.2 against ~28.7; Sutlej LB ~12.1 against ~18-27; PAK_6_BA ~6.7 against the Accord
   4.77 (**over**: Cheema BA cw 3.6 is above the Balochistan IRSA 2.5 MAF = 3.1 km3).
6. Monthly: sum over months x days = annual, by node and tec.

## 8. Gaps needing external data or a user decision

1. **D1 national targets (user).** sw: keep 122 (≈ canal head) or set it from IRSA (e.g. a
   2016-2024 mean, ~114-128 km3)? gw: 67 (Cheema whole basin, India included) or Pakistan-only
   ~41 (Cheema) / ~50-60 km3 (literature)? Recommend renaming the config key comment to say it is
   the canal-head level.
2. **D2 spatial key (user / orchestrator).** Cheema recompute (recommended) or contract method 2
   (IRB parent split by LGRIP30). Method 2 leaves the R-model anomalies (PAK_4, PAK_12) in place
   and cannot fill the 4 canal-fed nodes.
3. **Canal design discharges for the 10 blank links.** Literature values above need verification
   from IRSA, WAPDA, SIDA, Punjab ID, Balochistan ID, KP ID, KW&SC. Also canal-wise IRSA daily
   withdrawals (the WRMD file is barrage level only), so each barrage's diversion can be split by
   bank and command.
4. **IBIS canal command area shapefile** (Punjab ID / SIDA / WAPDA, or IWMI / PCRWR command maps).
   Needed to split node floors by source barrage (SD_KotriLB is fed by Kotri and Sukkur LB).
5. Non-IBIS irrigation: KP civil canals, Balochistan Pishin-Lora / Quetta groundwater, Hub left bank,
   GB/AJK channels. Use provincial statistics (Agricultural Statistics of Pakistan, irrigated area
   by source and district: PBS) as a check.
6. Provenance of `IRR_cw/gw.img`: confirm the paper, the year (2007?), the unit (mm/yr), and whether
   cw is farm gate or canal head. Copy it into `data/water/crops/raw/` with a README.
7. Balochistan: Cheema cw on PAK_6_BA (3.6 km3) is above IRSA Balochistan (2.5 MAF = 3.1 km3) and
   the Accord. Check the command boundary.

## 9. Effort estimate and proposed build scripts

* `model/water/data/pre_processing/build_irrigation_withdrawals_IRBP.py` (~1.5 days incl. QA), in
  the nest-pak env (geopandas, rasterio; avoid `rasterio.transform.xy`). CLI:
  ```
  python build_irrigation_withdrawals_IRBP.py \
      --nodes data/water/delineation/provincial_v1_1/nodes_v1_1.gpkg \
      --cheema-cw <raw>/IRR_cw.img --cheema-gw <raw>/IRR_gw.img \
      --lgrip30 "<Downloads>/LGRIP30_001-20260921_065306/*.tif" \
      --wrmd "<HEC>/.../combined/WRMD_flows_daily_cusecs.csv" --wrmd-years 2010-2019 \
      --irb-file data/water/crops/historical_irrigation_withdrawals_IRB.csv \
      --key cheema|lgrip-parent  --out-dir data/water/crops  --code IRBP  [--check-only]
  ```
  Writes `historical_irrigation_withdrawals_IRBP.csv` (IRB schema, monthly MCM/day),
  `irrigation_electricity_fraction_IRBP.csv`, `irr_tech_data_IRBP.csv` (copy), and
  `provincial_v1_1/qa_irrigation_v1_1.txt` (checks 1-6, province against IRSA).
* `build_canal_capacities_IRBP.py` (~0.5 day plus the time to collect sources): reads a curated
  `data/water/network/raw/irbp_canal_capacities.csv` (`from_node,to_node,name,canal,cusecs,source,
  verified`), sums the verified canals per link, converts cusecs x 0.0283168 x 31.536 = MCM/yr, and
  passes them to `build_provincial_nodes_IRB.py` (`:960-983`, `existing_capacity`). Unverified rows
  stay blank.
* Rebuild `irrigation_demand_growth_IRBP.csv` with `build_irrigation_demand_growth_IRB.py`
  (pop / GDP paths for IRBP) and `irrigation_monthly_IRBP.csv` with `build_monthly_data_IRB.py
  --code IRBP` once the crops agent delivers. Each takes minutes.
* No IRBP version of `basin_irrigation_transfers` (superseded).

## 10. Contract deviations

1. **AFG_1 split of the floor by LGRIP30 irrigated share** (98.9 / 1.1), not area (78 / 22).
   Irrigation sits almost entirely in Kurram. Testable: compare with SPAM 2020 irrigated area
   (`crosscheck_spam_vs_lgrip30_province.csv` has the AFG rows).
2. **Nested nodes recomputed from the Cheema grid** (method 1) instead of crosswalk-splitting IRB
   parents (method 2). Children will not sum to the IRB parents (e.g. the PAK_4 group falls from
   22 % to 15 % of Pakistan sw). The reader's national scaling keeps the national total. Method 2 is
   kept as the `--key lgrip-parent` fallback.
3. **IRB units kept** (monthly MCM/day for the floor, MCM/year for canal capacity). No change.
