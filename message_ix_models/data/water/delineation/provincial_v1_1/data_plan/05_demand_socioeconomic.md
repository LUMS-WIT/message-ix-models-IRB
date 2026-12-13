# 05: Municipal and industrial demand, socioeconomic drivers, desalination (IRBP v1.1)

Agent: municipal, industrial demand and socioeconomics. Status: SCOPING ONLY (2026-12-11).
Probe scripts are in `C:/Users/IST/AppData/Local/Temp/claude/s/629371624136/scratchpad/demand/`
(`probe1.py`..`probe5.py`, `snap_demand.csv` = demand parameter of the 24-node solved baseline).

**Main finding:** do not crosswalk-split the IRB demand files. Their columns are spatially
scrambled (section 2). Six IRB nodes have no column, including PAK_9 (Lahore, 34 M people),
and the rural withdrawal the model reads is zero. Rebuild all 39 Pakistani nodes from population.
The foreign nodes should be rebuilt as well (see section 10, deviation D1).

---

## 1. Files covered (IRB name -> IRBP name, schema)

All paths are relative to `data/water/`. Volumes are in **MCM/yr** (the reader writes
`unit="MCM/year"`, `demands.py:433`). They are not in km3.

| IRB file | IRBP file | schema / keys / units / years |
|---|---|---|
| `demands/harmonized/IRB/ssp2_regional_{urban_withdrawal2,urban_return2,rural_withdrawal,rural_return,manufacturing_withdrawal,manufacturing_return}_baseline.csv` (6) | `demands/harmonized/IRBP/` same names | Wide table: the first column has an empty header and holds the year; one column per node `BCU_name`. Units MCM/yr. Years 2010..2070 in decadal steps (7 rows). The reader interpolates 2015..2055 (`demands.py:236`). IRB has **18 columns** but IRB has 24 nodes: `3|CHINA`, `11|INDIA_WEST`, `12|PAKISTAN`, `15|PAKISTAN`, `18|PAKISTAN` and `19|PAKISTAN` are missing. IRBP needs 51 columns, years 2010..2070 or later, decadal or 5-yearly. Column order is free (the files are keyed, not row-ordered). |
| `..._{urban,rural}_connection_rate_baseline.csv`, `..._{urban,rural}_treatment_rate_baseline.csv`, `urban_recycling_rate_baseline.csv` (5) | same | Same wide layout. Fractions 0..1. These are regional (R11 SAS / CPA) values, identical for all South Asian columns (for example rural connection 0.853 in 2010 and 0.894 in 2020; China 0.916). |
| `ssp2_regional_{rural,urban}_withdrawal_baseline.xlsx` (2) | **do not create** | Old 24-column labels (`1|AFG`, `13|IND`, `14|PAK`, ...). The 2010 row is swapped between the urban and rural files. These files are read by mistake (section 6, B1). |
| `ssp2_withdrawals_{2010..2090}.csv` (9) | not needed | Long table `BCU_name, urban_withdrawal, rural_withdrawal, manufacturing_withdrawal` (MCM/yr) on an **older delineation** (`AFG_1, IND_10, IND_13, IND_14, PAK_16..PAK_30, CHN_4..6, IND_7..9`; 24 rows). Manufacturing is 0 throughout. Not read by the model (DATA_LINEAGE: unused). |
| `all_rates_SSP2.csv` | generated | `demands.py:414` writes it at build time, only when SDG != baseline. Long table `node,year,variable,value,time`. Do not build it. |
| `file.html` | skip | 2-byte stub. |
| `crops/population_group_IRB.csv` | `crops/population_group_IRBP.csv` | Long table `region,year,value` (persons). 6 REGION groups. Years 2010, 2020, then 2025..2060 in 5-year steps. The IRB PAKISTAN group (Indus part only) is 164.1 M in 2020 and 176.7 M in 2025. |
| `crops/gdp_per_capita_group_IRB.csv` | `crops/gdp_per_capita_group_IRBP.csv` | `region,year,value`. Value = GDP per person in the currency of `PID_pop_gdp.csv`, assumed to be USD PPP of the harmonised dataset (PAK 2020 = 2 888). Years 2010..2060, decadal. |
| `crops/Pakistan_country_population_all_SSP.csv` | unchanged (input) | `ssp,year,population`, SSP1-5, 2025..2100 in 5-year steps. SSP2 2025 = **248.49 M**. Byte-identical to `~/Downloads/Population_data/` copy. |
| `monthly/sectoral_monthly_profile_IRB.csv` | `monthly/sectoral_monthly_profile_IRBP.csv` (copy) | `sector,type,month,share,note`: 72 rows (3 sectors x withdrawal/return x 12). Flat days/365. Not node-keyed. Only `nest_pakistan/monthly_data.py:94` reads it (a report). |
| `infrastructure/projected_desalination_potential_km3_year_IRB.csv` | `..._IRBP.csv` | `BCU_name,year,desal_km3_year` (km3/yr). 24 nodes x 2020..2090 in 5-year steps. **No `rcp` column**: the R11/R12/ZMB files have one, and the reader then uses the same values for every RCP (`infrastructure.py:779`). Becomes `bound_total_capacity_up` on `extract_salinewater_basin` (`infrastructure.py:882`). |
| `infrastructure/historical_capacity_desalination_km3_year_IRB.csv` | `..._IRBP.csv` | **Verified byte-identical** to `availability/historical_new_cap_gw_sw_km3_year_IRB.csv` (`cmp` = identical): `hist_cap_gw/sw` columns keyed on the old delineation (`13|IND`, `25|PAK`..`30|PAK`). The reader expects `BCU_name,year,tec_type,cap_km3_year` (km3/yr). It logs a warning and uses zero historical capacity (`infrastructure.py:812-831`). |

## 2. How the IRB files were built (scripts, raw sources, known bugs)

**Demands.** The upstream method is `pre_processing/generate_water_constraints.R`. A Python port
exists in `NEST-Pakistan/NEST_IRB/model/input_data_processing/demands/generate_water_constraints.py`
(BASE = the LUMS thesis machine `C:/Users/User/Desktop/lums/3rd semester/Thesis`). Steps:
1. Read the global harmonised grids `harmonized_rcp_ssp_data/water_use_ssp2_rcp{2,6}_{2010..2090}_data.Rda`
   (0.125 deg). Columns: `xloc, yloc, urban_pop, rural_pop, urban_gdp, rural_gdp`, and monthly
   `urban/rural_withdrawal/return` (Parkinson et al. 2019, MESSAGEix-Nexus). The 12 months are summed
   to MCM/yr, and urban return is capped at 0.92 x withdrawal.
2. Manufacturing = the national IIASA projection
   (`manufacturing_water_demand_results/national/IIASA_water_withdrawal|return_manufacturing_Static.csv`,
   SSP2), spread to cells by their share of national **urban population**.
3. Spatial step: cell **centroids** are joined point-in-polygon (`sjoin intersects`) to
   `Thesis II/Input/Delineation/Data/delineated_basins_new/basins_by_region_IRB.shp`. That is an
   older delineation, with names `PAK_16..PAK_30`, `IND_13`, `IND_14` etc. Not on disk.
4. Wide `ssp2_regional_*` files were written. They then reached this repo as a "team upload
   2026-03" (`message-ix-models-IRB-reorg/.../DATA_LINEAGE.md:48`).

Known bugs, verified on disk:
- **B-D1 Scrambled labels.** Each regional column was relabelled by the *number* in its old name:
  `16|PAKISTAN` = old `PAK_16`, `13|PAKISTAN` = old `IND_13`, and so on. Old rows 25-30 were
  dropped. These numbers do not match the IRB ids (`_pid_crosswalk.py`: 12=PAK_9, 13=PAK_1,
  14=PAK_2, 16=PAK_10, 22=PAK_8, ...). Evidence (`probe3.py`, 2020 withdrawal against
  `PID_pop_gdp.csv` population; domestic = urban + rural):
  - `10|INDIA_WEST` (IND_5, 24 k people): 938 MCM domestic = 106 000 l/person/day.
  - `24|PAKISTAN` (PAK_11, Gilgit, 0.23 M): 2 525 lpcd.
  - `12|PAKISTAN` (PAK_9, Lahore + Gujranwala, 33.8 M): no column at all.
  - `15|PAKISTAN` (Faisalabad/Multan), `18|PAKISTAN` (Sukkur) and `19|PAKISTAN` (PAK_6, 10 M): no column.
  - `14|PAKISTAN` (Sialkot, 13 M): urban demand 0.

  The spatial distribution is meaningless. Even the Pakistani total is incomplete, because old
  rows PAK_25..30 were dropped.
- **B-D2 Rural withdrawal is zero in the model.** See B1 in section 6. Confirmed in the solved
  baseline: `rural_mw` = `rural_disconnected` = 0 at every node and year. `rural_collected_wst`
  is still non-zero (-900 MCM in 2030), so rural *returns* exist without any withdrawal.
- B-D3: `ssp2_withdrawals_*` manufacturing = 0, probably a country-code mismatch in the
  manufacturing loop.
- Socioeconomic vintage: the harmonised grids use the old (2012) SSP2. The new district table
  is SSP v3-like and grows much faster. PAK nested nodes in 2050: 283 M with the district table,
  against 230 M for the Indus PIDs in `PID_pop_gdp`.

**Model totals (24-node solved baseline LTS_nexus_crop2, whole basin, MCM/yr):**

| year | urban_mw | urban_disconnected | industry_mw | rural_mw |
|---|---|---|---|---|
| 2030 | 3 330 | 366 | 1 623 | 0 |
| 2050 | 6 521 | 314 | 3 649 | 0 |

Pakistani columns of the IRB files in 2020: urban 1 802, rural 1 540, manufacturing 417
= **3.76 km3/yr**. Only 2.2 km3 of that reaches the model, because rural is lost (B-D2).

**Return ratios** (PAK, from IRB, usable as defaults):

| sector | 2010 | 2070 |
|---|---|---|
| urban return/withdrawal | 0.277 | 0.379 |
| rural return/withdrawal | 0.280 | 0.384 |
| manufacturing return/withdrawal | 0.850 | 0.889 |

**Population/GDP groups.** Built by `pre_processing/build_pop_gdp_group_IRB.py`:
- Input: `crops/PID_pop_gdp.csv` (correctly keyed by R PID; decadal 2010..2060; `total_pop`,
  `urban_gdp`, `rural_gdp`, `total_gdp`; no urban population).
- PIDs are summed into the 6 REGION groups.
- The PAKISTAN population is then rebased from 2025 onward on the growth of the national SSP2
  file (anchor = IRB 2025 value; capped at 2060).
- Docstring: the district join was "not done". The script has no basin argument and its output
  names are hard-coded (`DEFAULT_POP_OUT`, lines 109-111).

**Desalination potential.** The IRB file was made by `NEST-Pakistan/.../delineation/desalination.py`,
a simplified port of `desalination.R`:
1. A national regression of desalination capacity on log GDP and log WSI, using the *global-mean*
   WSI with no coast term.
2. The result is split across a country's basins by **area share**.

So the potential lands in landlocked nodes: AFG_NORTH 0.146, CHINA 0.127, INDIA 0.155 and
PAKISTAN 0.164 km3/yr in 2020. The Pakistani series *declines* to 0.108 km3/yr in 2090, which is
implausible. `desalination.R` itself does mask by coast distance (<= 1.5 deg) using
Hanasaki et al. 2015 and DesalData 2016. All of its inputs sit on `P:/ene.model/...`, which is
not mounted.

## 3. Raw sources found on disk

| source | path | resolution / years | coverage of 51 nodes |
|---|---|---|---|
| District SSP population | `C:/Users/IST/Downloads/Population_data/Pakistan_district_population_all_SSP.csv` (and `.zip`) | 126 districts (2019 geoBoundaries names), SSP1-5, 2025..2100 in 5-year steps | All 39 PAK nodes through `node_district_v1_1.csv`. SSP2 sum = 247.43 M in 2025, 368.5 M in 2050, 489.7 M in 2100. No 2010/2020. No foreign countries. |
| Province SSP population | same folder, `Pakistan_province_population_all_SSP.csv` | 7 provinces | Sums exactly to the district table. |
| Country SSP population | same folder and `crops/` | national | 248.49 M in 2025, 1.06 M (0.4 %) more than the district/province sum. **Source mismatch to resolve.** |
| Node x district weights | `delineation/provincial_v1_1/node_district_v1_1.csv` | 256 rows, 126 districts; `km2, w_area_of_district, pop_2025_ssp2` (**uniform density within each district**) | Coverage of every district >= 0.99. 0.013 M are lost to the 0.001 cut. |
| PID population/GDP | `crops/PID_pop_gdp.csv` | 24 R PIDs, decadal 2010..2060 | Foreign nodes (correct keys); AFG_1 is split by area. |
| Old full demand table | `demands/harmonized/IRB/ssp2_withdrawals_20*.csv` | old 24-unit delineation | Pakistani totals only (urban 2.34 + rural 2.70 = 5.04 km3 in 2020); not usable per node. |
| R11 urban share | `NEST-Pakistan/messageix_PAK/data/legacy/default_pop_urban_rural.csv` | MESSAGE R11 regions, 1990..2110 | SAS: 35.7 % in 2020, 52.6 % in 2050 (region, not Pakistan). |
| NEST R reference method | `NEST/MESSAGEix/input_data_scripts/demands.r` | same harmonised Rda inputs (`input/` folder **absent**) | method only |

**Not found on disk:**
- Harmonised grids (`harmonized_rcp_ssp_data/*.Rda`) and the IIASA national manufacturing CSVs.
- Any gridded population: WorldPop, GHS-POP, LandScan, SSP grids, Huang et al.
- GHS-SMOD or another urban mask, and any gridded GDP (Kummu 2018, Wang and Sun 2022).
- Pakistan Census 2017 or 2023 district tables (urban/rural split).
- The district SSP table's provenance (no README in `Population_data`).
- Any KWSC/K-IV documents, AQUASTAT tables, Jones et al. 2019, DesalData or Hanasaki desalination data.
- The old `basins_by_region_IRB.shp` (thesis).

## 4. Method per node class

### Common building block: node population P(n, y), urban/rural split, 5-year steps 2010..2100

1. **Population per node, 2025..2100.** P = sum over districts of district SSP2(y) x w(n, d).
   - Replace the uniform-in-district weight w = area share with a **gridded population share**
     (WorldPop 2020 1 km UN-adjusted, or GHS-POP 2020). Use area-weighted partial cells, SUM.
     This matters for the split districts: Hyderabad (2.92 M) is now split 72/28 between PAK_4_SD
     and SD_KotriLB by area; Quetta, Jhang, Rawalpindi, Thatta and Lasbela are similar.
   - Keep the weights fixed over time.
   - Fallback if no grid is obtained: keep the current area weights and flag them.
2. **Reassign Pakistani population that falls in foreign polygons.** 0.93 M people sit in foreign
   polygons because of border mismatch (Kasur 0.14 M -> IND_4, Azad Kashmir 0.33 M -> IND_1,
   Kurram 0.08 M -> AFG_1_kurram, Mohmand/Bajaur -> AFG_2, ...). Move each to the largest
   Pakistani node of the same district. Without this the PAK node sum is 246.49 M, not 247.43 M.
3. **2010 and 2020** (the district table starts in 2025). Back-cast with each district's 2025-2030
   growth rate, or with Census 2017 district totals (external). The model only needs 2020 onward
   (first model year 2025), plus 2010 for the reader's interpolation.
4. **National total.** Decide whether to scale to the country file (248.49 M) or keep the
   district sum (247.43 M), and record the choice. Optional calibration: Census 2023 is about
   2-3 % higher than SSP2 2025 at province level (see section 7). Scale the 2025 level and keep
   the SSP2 growth rates.
5. **Urban/rural split.**
   - Base year: Census 2023 urban share per district, placed inside split districts with
     GHS-SMOD urban clusters.
   - Future: shift urban shares so the national urban share follows the SSP2 urbanisation
     projection for Pakistan (Jiang and O'Neill 2017, NCAR; external).
   - Cities named in `qa_v1_1.txt`: Karachi -> SD_Karachi, Lahore and Gujranwala -> PAK_9_PB,
     Faisalabad -> PAK_3_PB, Rawalpindi -> PAK_12_PB, Islamabad -> PAK_12_IS, Multan -> PAK_3_SP,
     Hyderabad -> PAK_4_SD, Peshawar -> PAK_7_KP, Quetta -> BA_PishinLora, Sialkot -> PAK_2_PB,
     Sukkur -> PAK_5_SD. These are the check points.
   - SD_Karachi = Karachi district: **18.48 M in 2025 (SSP2), 21.0 M in 2050**, about 95-100 % urban.
6. **Withdrawal intensities.**
   - Per-capita urban and rural withdrawal (l/person/day) by year: either from the harmonised
     dataset at national level (Tier A below), or a documented assumption calibrated to the
     national benchmark.
   - Then urban_withdrawal2 = urban population x urban lpcd x 365e-9 x 1e3 (MCM/yr). Rural likewise.
   - Returns = withdrawal x the IRB PAK return ratios (section 2).
   - The 2020 benchmark gap is about 1.9x: IRB-implied domestic is about 84 lpcd
     (5.04 km3 / 164 M), against about 160 lpcd from AQUASTAT municipal (9.65 km3 / about 165 M
     in 2008). **User decision U1.**
7. **Manufacturing.**
   - National SSP2 total: the IIASA static projection if it can be obtained; otherwise calibrate
     2010 to the AQUASTAT industrial value (about 1.4 km3) and grow it with GDP.
   - Allocation: the existing method uses urban population share. Better: urban population x an
     industrial weight (district share of large-scale manufacturing employment or value added,
     from the PBS Census of Manufacturing Industries / Labour Force Survey). This gives Karachi
     (plus Port Qasim and Hub/Lasbela industry in BA_HingolHub), Lahore/Sheikhupura/Kasur,
     Faisalabad and Sialkot/Gujranwala their dominant shares.
   - Return = withdrawal x 0.85-0.89.
8. **Rates** (connection, treatment, recycling): copy the IRB PAKISTAN value (identical for every
   Pakistani column) to all 39 nodes. Optional refinement: use PBS PSLM/MICS provincial piped-water
   and sanitation shares, keeping the same national trajectory.

### Node classes

| class | nodes | method |
|---|---|---|
| Foreign, unchanged (ids 2-11) | AFG_2, CHN_1-3, IND_1-6 | Contract says copy, **but the IRB foreign columns are scrambled too** (`10|INDIA_WEST` = 938 MCM for 24 k people; `3|CHINA` and `11|INDIA_WEST` missing). Proposal (deviation D1): rebuild from `PID_pop_gdp.csv` population x country-level per-capita intensities taken from the IRB data (IND/AFG/CHN column totals / PID population). Rates: copy the IRB rows. Best option: Tier A recomputation from the grids. |
| AFG_1 split | 101 (gomal 22 %), 102 (kurram 78 %) | Split the AFG_1 rebuilt value by area share (`crosswalk_old_new.csv`). Better: the population share from WorldPop, since Khost/Paktia people live mostly in the Kurram part. Children must sum to the parent. |
| Nested river-basin nodes (30) | PAK_1_*, PAK_2_PB ... PAK_9_SP | **No crosswalk split of IRB columns** (deviation D2; IRB columns are unusable, section 2). Use the common block above. A check against IRB parents is only possible for population (section 7), not for withdrawal. |
| 9 new nodes | SD_Karachi (city), 4 canal-fed (SD_GudduSukkurLB 10.9 M, SD_KotriLB 6.0 M, SD_Thar 3.0 M, PB_SutlejPanjnadLB 10.4 M), 4 closed basins (BA_PishinLora 4.4 M incl. Quetta, BA_KharanChagai 1.2 M, BA_Makran 1.3 M, BA_HingolHub 1.5 M) | Same common block. These nodes hold 57.3 M people in 2025 (23 % of Pakistan) and 100.4 M in 2070. SD_Karachi needs a city-specific check: KWSC supply ~650 MGD (imperial) = 1.08 km3/yr, against demand ~1 200 MGD = 1.99 km3/yr. Supply comes from the Indus via the KB Feeder/Keenjhar (IRSA allocation ~1 200 cusecs = 1.07 km3/yr) plus Hub dam (~100 MGD). K-IV phase 1 adds +260 MGD = +0.43 km3/yr. Urban demand in SD_Karachi should equal the demand figure, with supply limits set by the infrastructure links (not by the demand). |

**Tier A (preferred, method 1).** Obtain the harmonised `water_use_ssp2_rcp{2,6}_*_data.Rda`
grids and the IIASA manufacturing CSVs, from the LUMS thesis machine or IIASA `P:/ene.model`.
- Re-run the Python port on `nodes_v1_1.gpkg` with **area-weighted partial cells** instead of
  the centroid join (nodes as small as 694-893 km2 are only 4-6 cells of 0.125 deg).
- Then rescale each Pakistani node's urban/rural withdrawal by the ratio of district-SSP2 to
  grid population. This keeps the harmonised intensities and returns, gives the foreign nodes
  correctly, and also yields `ssp2_m_water_demands.csv` (monthly) for free.

**Tier B (fallback, method 3/4).** Use the common block above with documented intensities.

### Population/GDP groups (IRBP)

| item | method |
|---|---|
| Foreign groups | Copy from IRB, but replace AFGHAN_SOUTH by the sum of 101 + 102 (unchanged total). |
| PAKISTAN population, 2025..2060 (or to 2100) | National SSP2 = district sum, or the country file, per decision U2. |
| PAKISTAN population, 2010 and 2020 | IRB PAK value x (national 2025 / IRB PAK 2025) = x 1.406, or Census 2017/2023 interpolation. |
| PAKISTAN GDP per capita | Needs a national SSP2 GDP (IIASA SSP database v3, external). Interim: IRB Indus GDP per capita. Flag it: Karachi is richer, so this understates. |

Extend `build_pop_gdp_group_IRB.py` with `--basin` and `--pak-source district|country`.

### Desalination

- **Potential (IRBP).** Use the national PAK series: the sum of the IRB PAK columns
  (0.164 km3/yr in 2020) or a rerun of `desalination.R` with a coast mask.
  - Allocate it only to the **coastal nodes** SD_Karachi, BA_HingolHub (Hub/Lasbela coast),
    BA_Makran (Gwadar, Pasni, Ormara) and SD_KotriLB (Thatta/Badin creeks), by coastal urban
    population (Karachi about 90 %).
  - Write an **explicit 0 for every other node, foreign included**. A node missing from the file
    gets *no* bound, so it gets unlimited saline extraction (`infrastructure.py:882-895` bounds
    only nodes listed in `df_proj`, while the technology is built for every node).
  - Option for later: brackish-groundwater RO in SD_Thar (Sindh govt RO plants) as a separate
    small potential. Add the `rcp` column.
  - Flag: the declining trend and the size, 0.16 km3/yr against a Karachi gap of about 0.9 km3/yr
    (user decision U4).
- **Historical capacity (IRBP).** Write the reader's schema `BCU_name,year,tec_type,cap_km3_year`:
  - membrane rows for SD_Karachi (industrial/power-plant RO units; DHA Cogen 4 MGD is now
    idle) and BA_Makran (Gwadar plant, about 1.2 MGD imperial, commissioned around 2023 -> about
    0.002 km3/yr);
  - 0 elsewhere.
  - Values must be verified (DesalData / Jones et al. 2019 country totals); leave them blank if
    unverified.

## 5. Dependencies on other agents (and what this agent provides)

This agent needs:
- **Infrastructure / canals (04, 06):** KB Feeder -> Karachi and Hub canal capacities (they cap
  Karachi supply; demand stays at about 2 km3), K-IV timing, and the Hub dam assignment
  (BA_HingolHub vs SD_Karachi). The desalination historical-capacity value can come from either
  agent; this spec claims it, and 06 should not duplicate it.
- **Groundwater (02):** urban groundwater dependence. Lahore WASA is about 100 % tubewells;
  Quetta is fossil-dependent (memory note: B23 city water all fossil). Fossil caps must exempt
  municipal use.
- **Hydrology (01):** none for demand. The basin ordering in `basins_by_region_simpl_IRBP.csv` is
  only used for checks.

This agent provides:
- `node_population_IRBP.csv` (node, year, total/urban/rural population, SSP2; 2010..2100).
  Proposed as a shared intermediate under `delineation/provincial_v1_1/`.
  - Crops (03) uses it to split `crop_food_demand` by population and for the
    `irrigation_demand_growth` index.
  - Energy (nest-pak electricity linkage) can use it for residential demand.
- Corrected population weights per node x district (gridded rather than uniform) for every agent
  that splits by population.
- The `population_group_IRBP` / `gdp_per_capita_group_IRBP` files.

## 6. Model-reader / code blockers (file:line)

- **B1 `model/water/data/demands.py:204-223`.** The glob reads `ssp2_regional_*.csv` **and**
  `*.xlsx`. The `.xlsx` with the same stem (`rural_withdrawal_baseline`) overwrites the csv in the
  dict `d`. Its keys are `1|AFG`, ..., so after the `valid_basins` filter (line 252) and
  `fillna(0)` (line 253) all rural withdrawal becomes 0. For IRBP: ship no `.xlsx`. Code fix
  (later phase): read csv only, or raise on duplicate stems.
- **B2 `demands.py:252-253`.** Nodes missing from a file are silently dropped or set to 0. Add a
  completeness check (all `valid_basins` present in every variable). Without it, a missing
  column in IRBP repeats the IRB error with no warning.
- **B3 `demands.py:236`.** Interpolation runs only for 2015..2055. If the horizon runs past 2070,
  provide every model year explicitly (5-year steps to 2100).
- **B4 `demands.py:259-293` (monthly branch).** Needs `harmonized/<code>/ssp2_m_water_demands.csv`,
  which does not exist for IRB or IRBP. It also uses `value *= 30` (MCM/day to month; wrong for
  28/31-day months; use days/365 shares instead). Any monthly IRBP run would raise
  FileNotFoundError. Tier A produces this file; Tier B can derive it from the flat
  `sectoral_monthly_profile`.
- **B5 `model/water/data/infrastructure.py:882-895`.** The desalination bound applies only to nodes
  present in the projected file, while `extract_salinewater_basin` is built for every node (line
  ~845). The IRBP file must list all 51 nodes (zeros inland).
- **B6 `infrastructure.py:812-831`.** The historical desalination placeholder falls back to zero
  silently (only a log warning). Fine once the IRBP file has the right schema.
- **B7 `pre_processing/build_pop_gdp_group_IRB.py:108-111`.** Paths are hard-coded to `_IRB`, the
  script has no `--basin` option, and the PAK cap year is 2060.
- B8 `project/nest_pakistan/basin_data.py`: the inventory lists no `demands/harmonized/{code}/`
  directory check, so the nest-pak data check cannot see that IRBP demands are missing. Add the 11
  required `ssp2_regional_*` stems.

## 7. Checks and benchmarks

Numbers computed in this phase (`probe4.py`, `probe5.py`):

| check | value |
|---|---|
| District SSP2 sum, 2025 / 2050 / 2070 | 247.43 / 368.5 / 443.1 M |
| Country file 2025 | 248.49 M (+0.4 %, unexplained) |
| Sum over the 39 PAK nodes, 2025 (current uniform weights) | 246.49 M; + 0.93 M in foreign polygons = 247.42 M (matches the district sum to 0.01 %). The task's "~250 M" is **246.5 M before reassignment**. |
| By class, 2025 | river-basin 189.2, canal-fed 30.4, city 18.5, closed-basin 8.4 M |
| Nested sum vs IRB parent population (PID, interpolated 2025) | PAK_9 1.03, PAK_10 0.94, PAK_12 1.14, PAK_7 **1.42**, PAK_1 1.16, PAK_4 1.21, PAK_13 0.40, PAK_11 0.80. Footprint and source (SSP vintage) differ, so the 1 % child = parent rule **cannot** apply to population or demand (deviation D2). |
| Province 2025 SSP2 vs Census 2023 (census figures from memory, to verify against PBS) | Punjab 126.7 vs 127.7; Sindh 54.9 vs 55.7; KP 41.2 vs 40.9; Balochistan 14.7 vs 14.9; **ICT 3.94 vs 2.36** (the district polygon or grid assigns Rawalpindi-fringe people to ICT: check); Karachi 18.48 vs 20.4 (census division). |
| IRB PAK M&I, 2020 | 3.76 km3/yr in the files (urban 1.80, rural 1.54, manufacturing 0.42). Model actually receives about 2.2 km3 (rural lost). |
| AQUASTAT benchmark (verify) | Pakistan 2008: municipal 9.65 + industrial 1.4 = **~11 km3/yr** (total withdrawal 183.5). IRB covers about 34 % of it, partly because it covers only the Indus area (164 M of about 165-170 M people then), but mostly because of low intensities. |
| Karachi alone | supply 1.08 km3/yr, demand about 2.0 km3/yr, about 29 % of the IRB Pakistani M&I total |

Checks the build must run:
1. The sum of P over the 39 PAK nodes equals the district SSP2 total for every year (0.1 %).
   Foreign polygons must hold 0 Pakistani population after reassignment.
2. Every city in `qa_v1_1.txt` lies in a node whose urban share is at least 0.5.
3. Node lpcd (urban, rural) is between 20 and 400. Flag outliers; the IRB data has
   106 000 lpcd at node 10.
4. National M&I in 2020: target 10-13 km3/yr (AQUASTAT) or the user-chosen benchmark.
   Manufacturing is 1.2-2 km3. Karachi urban demand in 2020 is about 1.9-2.0 km3 (KWSC).
5. Every model variable file has 51 columns and no NaN. Withdrawal >= return for each node, year
   and sector.
6. AFG 101 + 102 = the rebuilt AFG_1 value. Foreign rows: either identical to IRB (if the copy
   rule is kept) or documented as rebuilt.
7. Desalination potential: inland nodes = 0; coastal sum = national series; all 51 nodes present.
8. After a build: rerun `mix-models nest-pak data --basin IRBP` and compare `urban_mw`,
   `rural_mw` and `industry_mw` in the parameter with the files. `rural_mw` must be > 0.

## 8. Gaps needing external data or a user decision

External data:
- E1 Harmonised Rda grids (`water_use_ssp2_rcp{2,6}_*_data.Rda`) and the IIASA national
  manufacturing CSVs. Sources: the LUMS thesis machine (`C:/Users/User/Desktop/lums/3rd
  semester/Thesis/Input Files/`) or IIASA `P:/ene.model`. They unlock Tier A, the monthly file
  and the foreign nodes.
- E2 Gridded population: WorldPop 2020 PAK 1 km UN-adjusted (about 10 MB) or GHS-POP 2020, plus
  GHS-SMOD.
- E3 Pakistan Census 2023 (and 2017) district tables: total, urban and rural (PBS).
- E4 SSP2 urbanisation (Jiang and O'Neill 2017) and national SSP2 GDP (IIASA SSP database v3)
  for Pakistan.
- E5 Benchmarks: AQUASTAT municipal/industrial (verify 9.65 / 1.4 km3), KWSC/K-IV figures,
  Lahore/Faisalabad WASA production, and PBS CMI district industry shares.
- E6 Desalination plant list (DesalData / Jones et al. 2019; Gwadar, Karachi units) for
  historical capacity.
- E7 Provenance of the district SSP table (which grid, which SSP vintage), and the reason for the
  1.06 M gap to the country file.

User decisions:
- U1 Per-capita intensity level: harmonised (about 84 lpcd domestic) or calibrated to AQUASTAT
  (about 160 lpcd). This roughly doubles municipal demand.
- U2 National population anchor: district sum (247.4 M) or country file (248.5 M); Census 2023
  recalibration yes/no.
- U3 Rebuild foreign nodes (recommended, D1) or copy the scrambled IRB rows (contract).
- U4 Desalination bound: keep the regression potential (0.16 km3/yr) or a policy scenario sized
  to Karachi's deficit. Include brackish RO in Thar?
- U5 Manufacturing allocation: urban population (as before) or an industrial-weighted proxy.

## 9. Effort estimate and proposed build scripts

| script (in `model/water/data/pre_processing/`) | content | effort |
|---|---|---|
| `build_node_population_IRBP.py --nodes provincial_v1_1 --pop <district SSP csv> [--popgrid worldpop.tif] [--urban census2023_urban.csv] [--anchor district\|country]` | Node x year population (total/urban/rural) with gridded weights and the foreign-polygon reassignment. Writes `delineation/provincial_v1_1/node_population_v1_1.csv`. | 0.5 day (area weights); +0.5 day with grid and census |
| `build_demands_IRBP.py --basin IRBP --tier A\|B [--rda-dir ...] [--mf-csv ...] [--lpcd-calib aquastat\|harmonised] --out data/water/demands/harmonized/IRBP` | 11 `ssp2_regional_*` csv files (51 columns, 2010..2100 in 5-year steps), no xlsx; plus `ssp2_m_water_demands.csv` (Tier A) and a QA printout of the section 7 checks. | Tier B 1 day; Tier A 1.5-2 days (Rda reading via pyreadr, partial-cell weights) |
| `build_pop_gdp_group_IRB.py` (+ `--basin IRBP --pak-source`) | Group files for IRBP | 2 h |
| `build_desalination_IRBP.py --basin IRBP --national-from IRB\|R` | Projected potential (51 nodes, `rcp` column, coastal allocation) and historical capacity in the reader schema | 0.5 day (+ plant data search) |
| copy | `monthly/sectoral_monthly_profile_IRBP.csv` | minutes |

Python: the global Python 3.13 (geopandas is available, as in `build_provincial_nodes_IRB.py`).
For Tier A, `pyreadr` must be installed. The scripts follow the `build_*_IRB.py` style: CLI
arguments and no network access.

## 10. Contract deviations

- **D1 Foreign rows are not copied unchanged.** The IRB foreign demand columns are scrambled or
  missing (section 2): `3|CHINA` and `11|INDIA_WEST` have no column, and `10|INDIA_WEST` holds
  another unit's demand. Rebuilding them is proposed (U3). Rate files *can* be copied, because
  their values are regional.
- **D2 No crosswalk split for the 30 nested nodes, and no child = parent 1 % check for
  withdrawals.** The IRB parent values are not spatially valid. Population checks against the IRB
  parents are reported for information only.
- **D3 Desalination potential foreign rows are set to 0** instead of copied. Landlocked
  AFG/CHN/IND units carry an area-allocated national potential, which is physically wrong.
- D4 Socioeconomic years run 2010..2100 in 5-year steps, more than the IRB decadal 2010..2070.
  Superset only; the reader accepts it.
- Units unchanged: demands in MCM/yr, desalination in km3/yr, population in persons, GDP per
  capita in the `PID_pop_gdp` currency.
