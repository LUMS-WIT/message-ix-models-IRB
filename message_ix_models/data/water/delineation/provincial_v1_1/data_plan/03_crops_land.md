# 03 Crops and land: IRBP v1.1 data spec (scoping only)

Agent: CROPS & LAND. Status: scoping, 2026-12-11. Nothing under `data/`, `model/` or
`project/` was changed. Probes and their outputs are in
`C:/Users/IST/AppData/Local/Temp/claude/s/629371624136/scratchpad/crops/`
(`probe2.py` zonal sums on the 5' grid, `probe5.py` LGRIP30, results in
`zone_totals.csv`, `spam2020_H_by_zone_crop.csv`, `lgrip30_v11_decimated.csv`).

Abbreviations: `<root>` = `C:/Users/IST/Documents/WIT-WORK/message-ix-models-IRB/message_ix_models`,
`<NI>` = `C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/Input`,
"new 9" = the 9 nodes with no IRB parent, "nested 30" = the 30 Pakistani nodes inside an IRB parent.

**Main findings**
1. The IRB crop files are the R model's (NEST `crop_yields.r`, `land_use_maps.r`) *calibrated*
   outputs, crosswalked PID -> BCU_name. They cannot be rebuilt from the grids alone: the GAEZ v3
   rainfed area maps and the maize, fruit and vegetable area and yield maps are not on disk, and the
   area, yield and water figures went through a GAMS calibration (`water_calib.gms`) and a 6-pass
   yield/area loop against food demand.
2. The IRB values for PAK_4, PAK_5 and PAK_10 (`17|`, `18|`, `16|PAKISTAN`) were computed on
   `Indus_irrigated_bcu.shp`, not on the hydrological basins. That file adds the canal commands
   outside the basin (+29 774, +9 848 and +11 375 km2). About 45 500 km2 of these additions lies in
   new-9 nodes (SD_GudduSukkurLB 16 324, SD_KotriLB 14 693, PB_SutlejPanjnadLB 11 800,
   SD_Thar 2 698 km2). **A crosswalk split of IRB crop rows plus a grid fill of the new 9 would
   count these areas twice.** Pakistani crop rows must therefore be rebuilt for all 39 nodes from
   one consistent source.
3. **The 11 vs 22 Mha gap comes mostly from the source data, not the footprint.** On the SAME old
   Indus footprint, SPAM2020 already has 18.6 Mha harvested. The IRBP footprint adds 3.5 Mha
   (about 29 % of the gap to PBS); changing the source and including rainfed crops adds 7.4 Mha
   (about 61 %). Table in section 7.
4. `common.py` is already generic (`<stem>_{basin_code}.csv`, no fallback). Two consequences:
   (a) the flat, non-node files (`crop_tech_data`, `irr_tech_data`, `irrigation_demand_growth`) must
   also exist as `*_IRBP.csv`. Without `crop_tech_data_IRBP.csv`, `annual_yield_factor` falls back to
   1.0 without any warning, and the cropland limit gets no months. (b) The blocker described in
   `irbp_missing_inputs.md` ("hard-coded `*_IRB.csv`") is out of date.
5. `land_limit.py:63` uses an undefined name `context`. The file was modified today at 11:02, so
   this may be an edit in progress (section 6).

---

## 1. Files covered

All files live in `<root>/data/water/crops/`. Node key = `BCU_name`. Files are keyed by name, not
row-ordered. Years are as listed, not the 5-year model grid.

| IRB file | IRBP file | schema / units / years | IRB rows / nodes |
|---|---|---|---|
| `crop_input_data_IRB.csv` | `crop_input_data_IRBP.csv` | `crop,par,node,time,unit,value`; par in {`crop_irr_land_2015`,`crop_rainfed_land_2015`} [Mha], {`irrigation_yield`,`rain-fed_yield`} [kton DW/ Mha]; `time=year` | 751 rows, 24 nodes, 9 crops |
| `crop_irrigation_water_IRB.csv` | `crop_irrigation_water_IRBP.csv` | `crop,node,year,time,value`; MCM/day per Mha (unit column dropped); year 2010,2020..2060 (decadal); time = month 1-12; baseline `historical/ensemble` | 7 464 rows, 21 nodes (no `4|`,`5|CHINA`, `23|PAKISTAN`) |
| `land_availability_IRB.csv` | `land_availability_IRBP.csv` | `node,value,units` [Mha] | 24 |
| `bottom_up_crop_water_demand_IRB.csv` | `..._IRBP.csv` | `node,value,unit` [MCM/year] (net requirement x SPAM irrigated area) | 21 |
| `crop_food_demand_IRB.csv` (from `indus_demands_new.csv`, sector=crop, SSP2) | `crop_food_demand_IRBP.csv` | `crop,node,year,value,unit`; kt; years 2015,2020,2030..2060 | 750 rows, 17 nodes (AFG, IND, PAK; no CHN) |
| `emission_factor_IRB.csv` | `emission_factor_IRBP.csv` | `node,crop,irrigation,value,unit`; kgCO2eq/ha; sparse (absent != 0) | 297 |
| `crop_tech_data_IRB.csv` | `crop_tech_data_IRBP.csv` | `crop,par,time,unit,value`; flat (crop_coef by month, inv/fix/var cost USD/ha) | 135 |
| `irr_tech_data_IRB.csv` | `irr_tech_data_IRBP.csv` | flat | 56 |
| `irrigation_demand_growth_IRB.csv` | `..._IRBP.csv` | `region,year,demand_index` by region group. PAKISTAN must be recomputed (handled by the irrigation / municipal agent; listed here because the crop reader needs it) | 306 |
| `config.yaml` | unchanged | `annual_yield_from_crop_coef: true` (keep), `land_limit_factor: 1.2`, `irrigation_floor_target.PAKISTAN` (see section 5) | - |

Out of scope (other agents): `historical_irrigation_withdrawals`, `irrigation_electricity_fraction`,
`basin_irrigation_transfers`, `population_group`, `gdp_per_capita_group`.

## 2. How the IRB files were built

* **Python side** (`<root>/model/water/data/pre_processing/`):
  * `build_crop_data_IRB.py` copies the R inputs committed in `data/water/crops/raw/`
    (`crop_input_data.csv`, `crop_irrigation_water_calibrated.csv`, `land_availability_map.csv`,
    ...). It filters to `historical/ensemble`, maps PIDs via `_pid_crosswalk.CROSSWALK` (24 PIDs,
    spatially verified 2026-10-20) and does no recomputation. Flat `crop_tech_data`/`irr_tech_data`:
    the `node` column is dropped.
  * `build_crop_food_demand_IRB.py`: `indus_demands_new.csv` sector=crop, SSP2 -> crosswalk, `kton`->`kt`.
  * `build_fertilizer_weights_IRB.py`: `raw/indus_fertilizer_dat.csv` (regions `PAK|Punjab`, `PAK|Sind region`,
    `PAK|NWFP`, `PAK|Baluchistan`, `IND`) x `raw/fertilizer_emissions.csv`, weighted by province area through
    `raw/Indus_prov_bcu.shp` -> `emission_factor_IRB.csv`.
  * `build_spam2020_crop_harvested_area_IRB.py`: SPAM2020 v2r2 harvested area per old basin, province and
    Pakistan. `PROJECT_CROP_CROSSWALK` maps the 46 SPAM codes to the 9 crops. `fodder` = oilseeds +
    tobacco + REST, which is **not fodder**. Feeds the bottom-up file. No pre_processing script writes
    `bottom_up_crop_water_demand_IRB.csv`; it was built in the NEST-Pakistan crosscheck.
  * `build_lgrip30_basin_shares_IRB.py`, `build_lgrip30_precise_IRB.py`, `build_irrigation_demand_lgrip30.py`:
    LGRIP30 class areas per old basin and province. Used for withdrawal splits and the growth index,
    not for crop area.
* **R side** (the actual source of the numbers): `C:/Users/IST/Documents/WIT-WORK/NEST/MESSAGEix/input_data_scripts/`
  * `land_use_maps.r`: land availability = GAEZ v3 `lr_lco_faocrp00` (% cultivated, 2000) x cell area,
    summed per PID. Crop area 2000 = GAEZ v3 `act2000` harvested area (irrigated `i` and rainfed `_r_`
    maps), x FAO national 2000->2015 growth per crop -> `crop_*_land_2015`.
  * `crop_yields.r`:
    * Polygons = `Indus_irrigated_bcu.shp` (hydrological basins + Cheema `IRR_cw` command cells outside
      the basin, assigned to the boundary PIDs).
    * Yield = **MEAN** over cells of GAEZ v3 `res02_crav6190` agro-climatic potential yield (irr / rain).
    * Food demand = GAEZ 2000 **production** summed per PID x linear FAO trend (+10 % wheat/rice for PAK;
      SSP1/5 = SSP2 x population ratio). This is **not** per-capita x population, whatever the Python
      docstrings say.
    * Water requirement = mean over cells of max(0, kc*ETref - Peff) x 1e4 (from `hydroclimate_input/*`),
      then GAMS calibration against Cheema 2014 canal + groundwater withdrawals (`water_calib.gms`), then
      a cap at the 97th percentile.
    * Finally, yields and rainfed area are calibrated iteratively to the food demand (lines ~986-1187:
      yield / max(kc), deltas limited to +-50 %), and land availability = max(GAEZ cultivated, 2015 crop area).
* **Known bugs and quirks**
  * Pakistan 2015 crop area 11.16 Mha (10.65 irrigated, 0.51 rainfed) against national 23.3 Mha cropped.
    Rainfed is almost missing (SPAM: 4.1 Mha on the same footprint).
  * Fodder area 0.00 Mha and fodder demand 4 kt (2015) -> 0 by 2040. Pulses demand 143 kt -> 0 by 2030:
    the linear FAO trend extrapolation goes negative and is clipped at 0.
  * Ratio production (area x yield x sum ccf) / demand in 2015, Pakistan: cotton 1.0, sugarcane 1.0,
    wheat 1.2, rice 1.4, maize 1.4, fodder 1.5, fruit 2.2, vegetables 2.3, pulses 3.8. The surpluses in
    the solved run (sugarcane 2.4x, vegetables 4x) come on top of this, from the irrigation floor and the
    lifetime-50 crop capacity.
  * IRB `crop_irr_land_2015` is in practice "GAEZ 2000 x FAO trend, GAMS-adjusted"; the label 2015 is nominal.

## 3. Raw sources found on disk

| source | path | grid / years | coverage of 51 v1.1 nodes |
|---|---|---|---|
| SPAM2020 v2r2 **harvested area only** (H), 46 crops x A/I/R (138 tif + extras) | `C:/Users/IST/Documents/Faraz Data/spam2020V2r2_global_harvested_area/` | global 5', ha, 2020 | all 51. **No physical area (A), yield (Y) or production (P) layers on disk** |
| SPAM 2010 | not found | - | - |
| GAEZ v4 | **not found** | - | - |
| GAEZ v3 land cover 2000 (% of cell): all cultivated `lrlcofaocrp00`, irrigated `lrlcofaoirr00`, rainfed `lrlcofaocrf00`, forest, grass, urban, water, other | `<NI>/land_maps_crop_yields/lrlcofao*/` (+ zips) | global 5' | all 51 |
| GAEZ v3 actual harvested area 2000, **irrigated only**, 6 crops (cot, fdd, pls, rcw, suc, whe); production: rice, cotton only | `<NI>/land_maps_crop_yields/act2000i*`, `.../PROD/` | global 5', 1000 ha | all 51. Rainfed `_r_` maps and maize/fruit/vegetables **missing** |
| GAEZ v3 agro-climatic potential yield 1961-90, irr + rain, 6 crops (cott, puls, ricw, sorg=fodder, sugc, whea) | `<NI>/land_maps_crop_yields/YIELD/res02crav6190*` | global 5', kg DW/ha | all 51. Maize/fruit/vegetables **missing** |
| R-clipped crop area maps `crop_area_map_<crop>.asc` (9 crops) | `<NI>/` | 66.08-82.50E, 24.0-37.17N, 5' | do **not** cover KharanChagai, Makran, western HingolHub |
| R hydroclimate (ETref, Peff3/10, precip, airtemp; 5 GCMs x hist/rcp26/rcp60; 72 bands = 6 decades x 12) | `<NI>/hydroclimate_input/` | 66.21-82.37E, 24.04-37.04N, ~5' | **misses** west Balochistan (KharanChagai, Makran, most of HingolHub) and the area south of 24.04N (Thar/KotriLB tips) |
| R uncalibrated water requirement | `<NI>/crop_irrigation_water.csv` (vs `crop_irrigation_water_calibrated.csv`) | PID x crop x month | gives calibration ratios |
| GMIA v5 (aei, aai, gw/sw/nc shares, % of cell) | `<NI>/FAO_global_map_irrigated_areas_v5/gmia_v5_*.asc` | global 5', ~2005 | all 51 |
| LGRIP30 2015 (0 water, 1 non-crop, 2 irrigated, 3 rainfed) | `C:/Users/IST/Downloads/LGRIP30_001-20260929_051328/` (global set, 264 tiles; N20/N30 x E60/E70/E80 cover all 51) and `.../LGRIP30_001-20260921_065306/` (4 tiles 60-80E: all Pakistani nodes, not CHN/IND_5/6 east of 80E) | 30 m | all 51 |
| FAO national trend files | `<NI>/land_maps_crop_yields/FAO_hist_national_prod/` (FAOSTAT 2018, AFG/IND/PAK, 6 crops) | - | national |
| PBS statistics | `.../MESSAGE-Pakistan/Calibration Documents/economic_survey_2017_18.pdf` (Tables 2.2 land use, 2.11 irrigated area, crop area/production tables), also 2010-11, 2023-24 | national only | provincial tables **not on disk** |
| Polygons | `provincial_v1_1/nodes_v1_1.gpkg` (EPSG:4326, 51), old `data/water/network/raw/Indus_bcu.shp`, R `<NI>/Indus_irrigated_bcu.shp`, Pakistan `NEST-Pakistan/NEST_IRB/data/pakistan_country_boundary.geojson` | - | - |

## 4. Method per node class

General rule. Physical extensive quantities (areas) use method 1: SUM over 5' cells with area-weighted
partial cells (10x supersampled rasterize, as in `probe2.py`). Intensive quantities (yield, MCM/day per
Mha, kgCO2eq/ha) use an area-weighted MEAN (see section 10). Rebuild **all 39 Pakistani nodes** from the
same source. Do not split IRB Pakistani rows (finding 2).

### 4a. Foreign ids 2-11
Copy the IRB rows unchanged in every crop file. The foreign crop data stay GAEZ-2000-based while
Pakistan moves to SPAM2020; accept this and document it.

### 4b. AFG_1 split (`101|`=gomal, `102|`=kurram)
* Areas (`crop_*_land_2015`, `land_availability`): split IRB AFG_1 by the **SPAM2020 share** inside each
  piece, scaled so the two pieces sum to IRB AFG_1. Shares: irrigated harvested 0.0004 / 0.036 Mha
  (about 1/99), all crops 0.003 / 0.055; GAEZ cultivated 0.021 / 0.219. Use the GAEZ cultivated share
  (9 / 91) for land availability. This replaces the 22/78 area share: the contract says gridded files are
  recomputed, and the area share would give gomal ~5x too much cropland.
* Intensive rows (yield, water requirement, emission factor): copy the AFG_1 value to both pieces.
* Food demand (AFG_1 PID present): split by the crop-area share above (consistent with 4d).

### 4c/4d. Pakistani nodes (nested 30 and new 9 treated alike)

**crop_input_data_IRBP**
* Areas: SPAM2020 H, I -> `crop_irr_land_2015`, R -> `crop_rainfed_land_2015`, mapped to the 9 crops with
  `PROJECT_CROP_CROSSWALK`.
* Year: optionally scale each crop to the PBS 2014-15/2015-16 national area for that crop (method 3),
  keeping SPAM's spatial pattern. Decision needed: whether to apply the PBS scaling.
* Fodder: SPAM has no fodder. The SPAM `fodder` bucket (oilseeds/tobacco/REST, 1.57 Mha Pakistan) is a
  misnomer. Options: (i) keep it as is (status quo), or (ii) use real fodder area from PBS / Agricultural
  Census, spread by LGRIP30 cropland minus SPAM. Decision needed (section 8).
* Yields (intensive, kton DW/Mha, the calibrated IRB values are kept as the anchor):
  * Nested 30: copy the IRB parent yield (crosswalk parent from `nodes_v1_1.csv: parent`).
  * New canal-fed nodes: copy from the IRB parent whose R polygon already contained them:
    SD_GudduSukkurLB <- PAK_4/PAK_5 (area-weighted 12 337 : 3 987); SD_KotriLB, SD_Thar <- PAK_4;
    PB_SutlejPanjnadLB <- PAK_5/PAK_10 (5 859 : 5 941).
  * SD_Karachi and the Balochistan new nodes (PishinLora, KharanChagai, Makran, HingolHub): use the
    nearest-parent yield x GAEZ v3 potential-yield ratio (node mean / parent mean) for the 6 crops on disk.
    For maize, fruit and vegetables, apply the wheat ratio (flagged assumption).
* National check: sum over nodes of area x yield x sum(ccf) vs PBS 2015 production per crop. If it is
  off, apply a single national yield scalar per crop, clipped at +-50 % (same limit as R).
* `annual_yield_from_crop_coef: true`: keep. Yields in the file stay the GAEZ-basis yield. The model
  multiplies by sum(ccf) (`common.py:230-239`); do **not** pre-multiply.

**land_availability_IRBP** (Mha, physical)
* Base: GAEZ v3 `lr_lco_faocrp00` (% cultivated) x cell area, summed. Same source as IRB.
  v1.1 Pakistan = 21.25 Mha vs PBS cultivated area 2014-15 = 22.10 Mha.
* Rule: the R rule max(cultivated, sum of harvested area) would inflate the double-cropped Punjab nodes
  (SPAM harvested 14.9 vs cultivated 12.5 Mha). Proposed instead: value = max(GAEZ cultivated,
  peak-month crop area), where peak-month area = max over months of the summed area of crops with ccf > 0
  in that month. This is what `land_limit.py` actually constrains (with the 1.2 factor), so the 2015
  pattern stays feasible.
* Cross-check against LGRIP30 2015 cropland (Pakistan 26.6 Mha: 19.1 irrigated + 7.5 rainfed).
* Decision needed: confirm this rule.

**crop_irrigation_water_IRBP** (MCM/day per Mha, intensive)
* Preferred: recompute raw max(0, kc*ETref - Peff) on v1.1 from CWatM / ISIMIP climate covering the full
  domain (dependency on the hydrology agent). Take the mean over cells weighted by SPAM irrigated area
  (R used a plain mean over cells with yield > 0). Then apply the R calibration ratio
  calibrated / raw (`<NI>/crop_irrigation_water.csv` vs `..._calibrated.csv`) of the IRB parent per crop
  and month. For the new nodes, use the ratio of the parent named under yields above.
* Fallback, if no full-domain climate grid is delivered:
  * nested 30: copy the parent value;
  * new canal-fed nodes: copy from the R-polygon parent (as for yields);
  * West Balochistan (KharanChagai, Makran, HingolHub, PishinLora) and Karachi: the R hydroclimate grids
    do not cover them. Copy PAK_6 (`19|PAKISTAN`) as a flagged assumption, irrigated area there is small
    (SPAM I 0.25 Mha in total).
* Years 2010..2060 decadal, months 1-12; also build `rcp26`/`rcp60` if the climate scenarios are needed
  (the IRB build keeps only `historical/ensemble`).

**bottom_up_crop_water_demand_IRBP** (MCM/yr): sum over crops of `crop_irr_land_2015` (IRBP) x the
annualised requirement (day-weighted, `common.annualize_monthly`). Write it with the same build script
(the IRB file had no script).

**crop_food_demand_IRBP** (kt), see also the task note on the population split.
* IRB demand is production-based per PID (GAEZ 2000 production x FAO trend), not population-based.
  Two options:
  * **A (recommended)**: D(node, crop, 2015) = base-year production of the new `crop_input_data_IRBP`
    (area x yield x sum ccf), so the base-year ratio is 1.0 by construction. Growth to 2060 from a
    national index per crop, `D_PAK(y)/D_PAK(2015)`. For pulses and fodder, where the IRB trend falls to
    0, use the recomputed PAKISTAN population index (`population_group_IRBP`) instead.
  * **B (population split, as asked)**: D(node) = D_PAK x pop_share(node). pop_share = sum of
    `pop_2025_ssp2` by node in `node_district_v1_1.csv` over the 39 Pakistani nodes. Total 247.4 M;
    0.93 M sit in Pakistani-district slivers inside foreign nodes (AFG_1_kurram 0.11 M, IND_1 0.33 M, ...)
    and must be reassigned to the adjacent Pakistani node or dropped.
    Shares: PAK_9_PB 15.0 %, PAK_7_KP 8.6 %, **SD_Karachi 7.5 %**, PAK_2_PB 5.3 %; new 9 together 23.2 %.
  * **Why B is wrong as it stands**: the crop demand is a hard `demand` per node (`food_demand.py:225`,
    `node_loc = "B"+node`), with only a per-node import technology and no transport of crops between
    nodes. Karachi (7.5 % of demand, ~0 cropland) would import everything at the import price, and
    surpluses in Punjab could not serve it. B is only valid if crop demand moves to one national market
    node, or if crop transfers between nodes are added (code decision, section 8).
* D_PAK national total: either the IRB PAKISTAN totals (17 PIDs; their extended polygons already include
  most of the canal commands) rescaled to the 2015 base production of option A, or PBS national
  production x trend. Decision needed.
* **Can IRBP data fix the known issues?**
  * Production surplus in the base year: yes, with option A the base-year surplus disappears. The
    surplus in later years (sugarcane 2.4x, vegetables 4x) is driven by the irrigation floor and the
    lifetime-50 crop capacity, which this data cannot fix (irrigation agent and model design).
  * Fodder ~0: no, not from these grids. SPAM has no fodder class and LGRIP30 has no crop types. It
    needs PBS fodder area and yield plus a livestock feed demand (link to FABLE-Pakistan).

**emission_factor_IRBP**: each v1.1 node has a single province, so look the factor up directly. No
area weighting is needed:
* PK-PB / SP / BW -> `PAK|Punjab`
* PK-SD -> `PAK|Sind region`
* PK-KP / HZ / IS -> `PAK|NWFP`
* PK-BA -> `PAK|Baluchistan`
* PK-GB / PK-JK: no source row, so leave them absent (IRB convention), or use the NWFP proxy (decision).

The contract says to copy the parent value; that would carry mixed-province weights into single-province
children (section 10).

**Flat files** `crop_tech_data_IRBP.csv`, `irr_tech_data_IRBP.csv`: byte copies of the IRB files.
`irrigation_demand_growth_IRBP.csv`: copy the foreign regions; PAKISTAN is recomputed by its owner.

## 5. Dependencies

Needs from others:
* **Hydrology / CWatM**: monthly ETref and effective precipitation (3-day and 10-day, or CWatM's own
  effective rainfall) on a grid covering 60.8-82.5E, 23.6-37.1N, decadal 2010-2060, hist / 2p6 / 7p0.
  Without them `crop_irrigation_water` uses the fallback (copied values).
* **Municipal / demographics**: `population_group_IRBP` (national PAKISTAN) and the node population
  table (`node_district_v1_1.csv`, already present) for food-demand option B or the growth index.
* **Irrigation & canals**:
  * `irrigation_floor_target.PAKISTAN` (config.yaml: Cheema 122 + 67 km3, Indus Basin only) must be
    re-based for all of Pakistan. It drives the crop surplus.
  * `historical_irrigation_withdrawals_IRBP` should be split with the same irrigated area I use
    (SPAM I or LGRIP30 irrigated), so that crop area and the water floor agree.
  * `irrigation_demand_growth_IRBP`.
* **Infrastructure**: none.

Provides to others:
* Per-node irrigated area: SPAM I, LGRIP30 irrigated, GMIA AEI and GAEZ irrigated-cultivated
  (`zone_totals.csv`, `lgrip30_v11_decimated.csv`), for withdrawal splits and groundwater/surface-water
  shares (GMIA `aeigw/aeisw` available).
* Crop area by month (from ccf) for monthly irrigation demand (`build_monthly_data_IRB.py` ->
  `irrigation_monthly_IRBP`).

## 6. Model-reader / code blockers

* `model/water/data/crops/common.py:96-132`: `basin_code()` + `_read_crop_csv()` read
  `<stem>_{IRBP}.csv`, with **no fallback** (empty frame and a warning). This is already IRBP-ready.
  Consequence: every crop file, including the flat ones, must exist as `_IRBP`:
  * `crop_tech_data` (read at `common.py:216`): if missing, `crop_coefficients` is empty, so
    `annual_yield_factor` returns 1.0 without any warning (`common.py:238-239`) and the land limit has
    no months;
  * `irr_tech_data` (`:318`): if missing, there are no irrigation method parameters;
  * `irrigation_demand_growth` (`:332`).
* `common.py:290-297`: the floor scaling uses `irrigation_floor_target` keyed by country group
  (`PAKISTAN`), so with IRBP, Cheema's Indus-only target is applied to all of Pakistan (section 5).
* `model/water/data/crops/land_limit.py:62-63`: `_months_by_crop()` takes no argument but calls
  `crop_coefficients(context)`. `context` is not defined in the module, so this raises NameError whenever
  the cropland limit is active (IRB and IRBP alike). It is called at lines 70 and 96. The file mtime is
  2026-12-11 11:02, so this may be an edit in progress: owner to confirm. Fix: `_months_by_crop(context)`.
* `model/water/data/crops/food_demand.py:178-198`: drops demand rows without an `irrigation_yield` for
  that (crop, node). Under option B, nodes with demand but no irrigated yield (Karachi, GB) would lose
  their demand without any warning. `:219-225` places demand per node (see 4d).
* `model/water/data/crops/irrigation_source.py:208` reads `basins_by_region_simpl_{context.regions}.csv`:
  OK for IRBP.
* `project/nest_pakistan/basin_data.py:96-137` lists the crop files with `{code}`. OK.
  `irbp_missing_inputs.md` "Code blockers" bullet 1 is out of date.
* Build scripts are IRB-only:
  * `_pid_crosswalk.CROSSWALK` (24 old PIDs) is imported by `build_crop_data_IRB.py`,
    `build_crop_food_demand_IRB.py`, `build_spam2020_*`, `build_fertilizer_weights_IRB.py`;
  * `build_spam2020_*` defaults to `Indus_bcu.shp` (`DEFAULT_BASIN_SHAPEFILE`, ~line 86).

  A new IRBP script should take the polygons from `nodes_v1_1.gpkg` and its keys from
  `basins_by_region_simpl_IRBP.csv` (`BASIN` -> `BCU_name`).

## 7. Checks and benchmarks (computed; Mha)

Gap decomposition, Pakistan (harvested area unless noted):

| quantity | total | irrigated | rainfed |
|---|---|---|---|
| IRB `crop_input_data` 2015, 9 crops, R extended polygons | **11.16** | 10.65 | 0.51 |
| SPAM2020 H (46 crops), old IRB Pakistani hydrological footprint | 18.60 | 14.47 | 4.13 |
| SPAM2020 H, v1.1 39 Pakistani nodes | **22.12** | 17.36 | 4.76 |
| of which new 9 | 3.52 | 2.89 | 0.63 |
| of which nested 30 (= old footprint, check OK to 0.01) | 18.60 | 14.47 | 4.13 |
| SPAM2020 H, Pakistan boundary | 22.03 | 17.30 | 4.73 |
| **PBS 2014-15** total cropped area / cultivated / net sown / area irrigated (Econ. Survey 2017-18 T2.2, T2.11) | **23.27** / 22.10 / 15.46 | 19.28 | - |
| LGRIP30 2015 physical cropland, Pakistan boundary (v1.1 sum 19.15 / 7.49; new 9: 3.84 / 2.18) | 26.6 | 19.08 | 7.48 |
| GAEZ v3 cultivated 2000, v1.1 Pakistan (new 9: 3.10) | 21.25 | 14.40 | 6.85 |
| GMIA v5 area equipped for irrigation, v1.1 Pakistan (new 9: 4.53) | - | 16.72 | - |
| IRB `land_availability`, Pakistan | 19.29 | - | - |

What closes the gap to PBS (12.1 Mha):
* footprint (new 9): +3.5 (29 %);
* source and method (SPAM2020, all crops, rainfed included) on the same footprint: +7.4 (61 %);
* residual: about 1.2 (10 %), consistent with fodder, which SPAM lacks, plus the 2015 vs 2020 difference.

SPAM2020 irrigated crop area by crop, Pakistan (Mha): wheat 6.09 (+2.80 rainfed), rice 3.25, cotton 2.17,
maize-group 1.41 (+0.57), sugarcane 1.15, "fodder" bucket 1.07 (+0.50), fruit 0.99, vegetables 0.69,
pulses 0.48 (+0.75).

IRB, Pakistan (irr / rf, Mha): wheat 4.95 / 0.15, rice 2.03, cotton 1.84 / 0.17, sugarcane 0.63 / 0.11,
maize 0.58 / 0.06, pulses 0.40, vegetables 0.21, fodder 0.00.

Provincial (v1.1 nodes grouped by `province`):

| province | SPAM H all (I / R) | LGRIP30 irr / rf | GAEZ cultivated | PBS cropped |
|---|---|---|---|---|
| Punjab (incl. SP, BW) | 14.93 (11.61 / 3.33); of which South Punjab alt 6.16 | 11.84 / 1.90 | 12.50 | blank: not on disk |
| Sindh | 3.58 (3.21 / 0.37) | 5.11 / 2.66 | 2.71 | blank |
| KP (incl. HZ) | 2.09 (1.57 / 0.52) | 1.16 / 1.54 | 3.48 | blank |
| Balochistan | 1.37 (0.93 / 0.44) | 0.88 / 1.33 | 1.79 | blank |
| GB / AJK / ICT | 0.05 / 0.07 / 0.03 | 0.04 / 0.09 / 0.03 | 0.22 / 0.52 / 0.05 | blank |

Notes:
* GMIA Sindh (5.20) and LGRIP30 Sindh (5.11 irrigated) are far above SPAM I (3.21). Check SPAM Sindh
  against the PBS / Sindh crop reporting figures before choosing.
* The v1.1 Pakistani area of 879 229 km2 matches the boundary file's 873 891 km2 (+0.6 %: coast and merges).

Checks the build must run:
1. Sum of the 39 Pakistani nodes vs the Pakistan-boundary zonal total (same grid): within 1 %.
2. Nested 30 vs SPAM on the old IRB footprint: within 1 % (done: 18.60 vs 18.60).
3. National area per crop vs PBS 2014-15 / 2015-16; total cropped vs 23.27, irrigated vs 19.28.
4. Production check: sum(area x yield x sum ccf) per crop vs PBS production; ratio to demand = 1.00 in
   2015 under option A.
5. Foreign rows byte-identical to IRB; AFG pieces sum to AFG_1 (areas, demand) and are equal for
   intensive rows.
6. Land feasibility: peak-month crop area <= 1.2 x land_availability in every node.
7. Bottom-up demand vs `historical_irrigation_withdrawals_IRBP` per node. In IRB the ratio was 10-25 %;
   report it, do not force it.

## 8. Gaps needing external data or a user decision

1. **PBS provincial land use and crop areas** (Agricultural Statistics of Pakistan / provincial Crop
   Reporting Services): not on disk. Needed for the provincial benchmark and for per-crop scaling.
2. **Fodder**: real fodder area and green-fodder yield (PBS) and a feed demand (FABLE-Pakistan). Decide
   whether the SPAM `fodder` bucket (oilseeds/tobacco/REST) is kept as "fodder", renamed, or split.
3. **Food demand option A vs B**, and the national total D_PAK (IRB rescaled vs PBS production x trend).
   B needs a code change (national market node or crop transfers between nodes).
4. **Land availability rule** (peak-month vs R's max(cultivated, sum of harvested)); GAEZ 2000 vs
   LGRIP30 2015 as the base.
5. **Climate grids for crop water requirement** over west Balochistan (from the hydrology agent), else
   the flagged copy fallback.
6. Missing GAEZ v3 maize/fruit/vegetable yields: re-download from GAEZ v3/v4 or keep the ratio
   assumption. GAEZ v4 or SPAM2020 yield/production layers (not on disk) would allow an independent
   yield check.
7. Whether to scale SPAM2020 areas to 2015 (PBS) or keep the 2020 areas under the label `_2015`.
8. Emission factors for GB/AJK (absent vs proxy).
9. SPAM vs GMIA/LGRIP irrigated area in Sindh (SPAM 3.2 vs 5.1-5.2 Mha).

## 9. Effort estimate and proposed scripts

Two scripts in `<root>/model/water/data/pre_processing/`, nest-pak env (geopandas 1.2, rasterio 1.4;
uses `rasterize`, not `from_bounds` windows):

1. `build_crop_zonal_IRBP.py`: grids to one long table, about 0.5 day.
   * `python build_crop_zonal_IRBP.py --nodes <root>/data/water/delineation/provincial_v1_1/nodes_v1_1.gpkg --basins <root>/data/water/delineation/basins_by_region_simpl_IRBP.csv --spam-dir "C:/Users/IST/Documents/Faraz Data/spam2020V2r2_global_harvested_area" --gaez-dir "<NI>/land_maps_crop_yields" --gmia "<NI>/FAO_global_map_irrigated_areas_v5/gmia_v5_aei_pct.asc" --lgrip30-dir C:/Users/IST/Downloads/LGRIP30_001-20260929_051328 [--climate-dir <from hydrology>] --out <scratch or data>/crop_zonal_IRBP.csv`
   * Output columns: `node(BCU_name), source, variable, crop, tech, value, unit`. Contents:
     * area-weighted SUMS: SPAM H by crop x tech, GAEZ cultivated / irrigated-cultivated, GMIA, LGRIP30
       classes;
     * area-weighted MEANS: GAEZ potential yields; kc*ETref - Peff if a climate grid is given.
   * Runtime: about 1 min on the 5' grid. LGRIP30 at full 30 m takes longer; at ~270 m decimation it
     took about 3 min.
2. `build_crop_data_IRBP.py`: assembles the model CSVs, about 1.5-2 days including checks.
   * `python build_crop_data_IRBP.py --zonal crop_zonal_IRBP.csv --irb-dir <root>/data/water/crops --crosswalk <root>/data/water/delineation/provincial_v1_1/crosswalk_old_new.csv --nodes <root>/data/water/delineation/provincial_v1_1/nodes_v1_1.csv --node-pop <root>/data/water/delineation/provincial_v1_1/node_district_v1_1.csv --raw-r "<NI>" --food-demand {A,B} --land-rule {peak_month,r_max} [--pbs-scaling pbs_2015.csv] --out-dir <root>/data/water/crops --check`
   * Writes `crop_input_data_IRBP`, `land_availability_IRBP`, `crop_irrigation_water_IRBP`,
     `bottom_up_crop_water_demand_IRBP`, `crop_food_demand_IRBP`, `emission_factor_IRBP`,
     `crop_tech_data_IRBP`, `irr_tech_data_IRBP` (copies), plus `crop_qa_IRBP.txt` with checks 1-7.
   * Holds a hard-coded map from IRBP new node to R-polygon parent (section 4c), with the overlap
     km2 as weights.

Total: about 2-2.5 working days after decisions 2-4 are made; +0.5 day if the CWatM climate recompute is
included.

## 10. Contract deviations

1. **Intensive variables are aggregated by an area-weighted MEAN, not a SUM**: yield, water requirement
   per Mha, emission factor per ha. A sum would be physically wrong for per-area rates. Weights: SPAM
   irrigated or rainfed area of the crop. Areas themselves are summed.
2. **Pakistani crop rows are not split by the crosswalk, even for the nested 30.** The IRB values for
   PAK_4/5/10 include areas now in the new nodes (R `Indus_irrigated_bcu.shp`). Splitting would double
   count them, and the IRB areas are a different source (GAEZ 2000) from the SPAM-based new nodes. IRB
   yields and the R calibration ratios are kept as intensive anchors (copied from the parent).
3. **The AFG_1 split for gridded crop files uses SPAM / GAEZ crop shares, not the 22/78 area share**: the
   contract's "gridded files by recomputation". Pieces are still scaled to sum to AFG_1.
4. **The emission factor uses a direct province lookup by node**, not "copy parent value". The result is
   more exact because each v1.1 node lies in one province.
5. **Food demand: population split (as in `irbp_missing_inputs.md` B) is not recommended as the default**
   (production-based option A instead), because the model has no crop transport between nodes. The
   population split is specified (4d option B) for use if that changes.
6. `crop_irrigation_water` keeps the IRB decadal years 2010-2060 and `bottom_up` is a single snapshot,
   as in IRB, not the 5-year grid.
