# 01 Hydrology: surface runoff, recharge, discharge, environmental flows (IRBP v1.1)

Agent: HYDROLOGY. Status: scoping only (2026-12-11). Probes and their outputs are in
`C:/Users/IST/AppData/Local/Temp/claude/s/629371624136/scratchpad/hydrology/`
(`probe_qtot.py`, `probe2.py`, `outlets.py`, `probe_*.csv`). Nothing under `data/`, `model/`
or `project/` was changed.

---------------------------------------------------------------------------------------------
## 1. Files covered (IRB -> IRBP), schema

67 files. The IRBP name is the IRB name with `_IRB` replaced by `_IRBP`.

| group | IRB files | n | columns | value / unit |
|---|---|---|---|---|
| annual | `{qtot,qr,dis}_5y_{2p6,7p0,no_climate}_{low,med,high}_IRB.csv` | 27 | unnamed index + 18 dates `2015-12-31 ... 2100-12-31` (5-year steps) | km3/yr |
| 5-yr monthly | `{qtot,qr,dis}_5y_m_{2p6,7p0,no_climate}_low_IRB.csv` | 9 | index + 216 month-end dates (12 months x 18 years, 2015..2100) | **rate in km3/yr** for that month (not a volume, not MCM) |
| monthly | `{qtot,qr,dis}_monthly_{2p6,7p0}_IRB.csv` (there is no `no_climate`) | 6 | index + 1032 month-end dates 2015-01-31 ... 2100-12-31 | rate in km3/yr |
| e-flow annual | `e-flow_{rcp}`, `e-flow_dis_{rcp}`, `e-flow_qr_{rcp}`, `e-flow_qtot_{rcp}` (rcp = 2p6, 7p0, no_climate) | 12 | like the annual files | km3/yr |
| e-flow 5y_m | `e-flow_5y_m_{rcp}`, `e-flow_{dis,qr,qtot}_5y_m_{rcp}` | 12 | like the 5y_m files | rate in km3/yr |
| monthly long | `monthly/hydrology_monthly_IRB.csv` | 1 | `variable,rcp,rel,node,year,month,value,unit` | **km3 per month (a volume)**, node = BCU_name |

* **Rows**: no key column. The first (unnamed) column is the position 0..N-1, and row *i* is
  row *i* of `delineation/basins_by_region_simpl_<code>.csv`. The readers use positions
  (`water_supply.py:56-73`, `build_monthly_data_IRB.py:85-99`). IRB has 24 rows (BASIN_ID 1..24).
  IRBP must have **51 rows in BASIN_ID order** (2..11, 101, 102, 121..259), with index 0..50.
* `e-flow_{rcp}` is byte-identical to `e-flow_qtot_{rcp}`, and `e-flow_5y_m_{rcp}` to
  `e-flow_qtot_5y_m_{rcp}` (checked with `cmp`).
* `hydrology_monthly_IRB.csv` has 155 520 rows = 30 (variable, rcp, rel) blocks x 24 nodes x
  18 years x 12 months. The variables are qtot, qr (rel = mean/low/med/high), e-flow and
  e-flow_qr (rel = all). There is **no dis**. IRBP will have 51 x 216 x 30 = 330 480 rows.
* **What the model reads**: `qtot_5y_{rcp}_{rel}` and `qtot_5y_m_*` (`water_supply.py:66,111`;
  `demands.py:817,881`); `qr_5y_*` and `qr_5y_m_*` (`demands.py:850,913`); `e-flow_{rcp}` and
  `e-flow_5y_m_{rcp}` (`water_supply.py:1067,1091`); `qtot`/`qr_5y_no_climate_low`
  (`utils.py:282-287`). Only `build_monthly_data_IRB.py` reads the `*_monthly_*` files.
  **No model code reads `dis_*`, `e-flow_dis_*`, `e-flow_qr_*` or `e-flow_qtot_*`.** The dis
  files are only listed in `project/nest_pakistan/basin_data.py:58`.

## 2. How the IRB files were built

Pipeline: ISIMIP3b **CWatM** global 0.5 deg monthly netCDF, then gridded aggregation, then
the pandas post-processing.

1. **Grid aggregation, thesis R script.** The only record is
   `<ISIMP Water Model>/.Rhistory`. It uses `terra` + `exactextractr` on
   `Output Files/{var}_monthly_{gcm}_{scen}[_future].nc`: these are cell values already
   converted to km3/yr by the logic of `hydro_agg_raster.py` (qtot, qr:
   `x * 86400 * landarea[m2] * 3.65e-16 * 1e6`; dis: `x * 0.031556952`). The output is
   `Output/{var}_{gcm}_{scen}_output.csv`, with 24 basins x 1032 months.
   * The history shows `exact_extract(..., "mean")`. The **mean->sum fix of 2026-10-20**
     (memory `supply-and-crosswalk-fix`) made qtot and qr a SUM. My probe confirms qtot is
     now a coverage-weighted SUM (see section 7).
   * **dis is still a polygon MEAN of the cell discharge.** That has no physical meaning.
     For example, 17|PAKISTAN (PAK_4, the delta) shows 26.8 km3/yr in 2020, and the IRB total
     of 194 km3/yr is meaningless. Nobody reads it, but it must not be copied as "outlet flow".
   * The repo copy `pre_processing/hydro_agg_spatial.R` is an old R11 stub with
     `<-`/`< -` typos and IIASA paths. It is **not** what built IRB.
2. **Post-processing**: `<ISIMP Water Model>/hydro_agg_basin.py`. This is the
   pandas-3/IRB port of the repo's `pre_processing/hydro_agg_basin.py`, which is the ZMB
   version with `var` fixed to `qr`. It uses **one GCM only (gfdl-esm4)**: ssp126 -> `2p6` and
   ssp370 -> `7p0`.
   * `val_2020` = per-calendar-month mean of 2015-2030 (192 months), averaged over the two
     scenarios. The 2020 columns of every file are set to `val_2020`, so both rcps agree in 2020.
   * "Bias correction": the delta between ssp370 and val_2020 is subtracted with a weight of
     1.0, 0.8, ... 0.2 that fades out by 2045. Each 5-year-step year column is then replaced by
     the mean of its 5 years.
   * `_5y_m_` = those year columns (a 5-yr mean per calendar month). The `low` tag in the
     5y_m name means nothing: the values are means.
   * `no_climate` = val_2020 repeated (annual = mean of val_2020).
   * **Percentile artefact (flag, not fixed):** annual `low/med/high` =
     `rolling(240 months).quantile(0.5/0.3/0.1)` of the **monthly rates pooled over all months**,
     then a 5-yr mean. Only the 2020 column is a true mean. qtot 2p6 IRB totals
     (km3/yr): 2020 = 216.5 for all three; 2050: low 155.2, med 86.9, high 46.4, against a
     5y_m mean of 211.2. The model's annual supply uses `low`, about 30 % below the mean.
   * **e-flow** = a Variable-Monthly-Flow-like rule on each node's **local monthly qtot** (or qr,
     or dis). Per calendar year, MAF = the mean of that year's 12 months; the e-flow is 60 % of a
     month's flow if Q <= 0.4 MAF, 45 % if 0.4 < Q <= 0.8 MAF, and 20 % if Q > 0.8 MAF.
     Annual = `resample('5Y').mean()` of the monthly e-flow. That is noisy (it mixes raw years),
     e.g. AFG_1 e-flow 2p6 jumps 0.49 -> 0.75 -> 0.70 -> 1.05.
     The 5y_m loop meant to average 5 years, but only the last iteration survives (a no-op).
   * **qr has negative values** (capillary rise / net recharge), e.g. 15|PAK -0.037 and
     20|PAK -0.138 km3/yr (2050 high). The model clips e-flow at 0 but not qr.
3. **Monthly long file**: `pre_processing/build_monthly_data_IRB.py` (`hydrology()`).
   * Volume = rate x days/365.
   * `rel = mean` comes from the `_5y_m_` files.
   * `rel = low/med/high` = 50th/30th/10th percentile **per calendar month** over a 20-yr window
     (the correct version of the reliability idea). For no_climate, the window is 2015-2034 of
     both rcps.
   * `CODE = "IRB"` is a module constant. `hydrology(code)` is generic, but
     `storage()` (lines 170-181) maps via the IRB PID `CROSSWALK`.
4. `generate_water_constraints*.R` (NEST R reference) cover demands, desalination, coast and
   WSI. They do **not** build the hydrology availability or e-flow files and are not needed here.

## 3. Raw sources found on disk

**ISIMIP3b CWatM grids (the raw IRB source).** Folder:
`C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/data_phase_1/Abdul Moiz's Data/Thesis Data/ISIMP Water Model/`
(a SharePoint/OneDrive-synced folder, "Thesis Data").

| item | detail |
|---|---|
| `Input Files/cwatm_{gcm}_w5e5_{ssp126,ssp370}_2015soc-from-histsoc_default_{dis,qr,qtot}_global_monthly_2015_2100.nc` | 30 files: 5 GCMs (gfdl-esm4, ipsl-cm6a-lr, mpi-esm1-2-hr, mri-esm2-0, ukesm1-0-ll) x 2 SSPs x 3 vars. 1 GHM (CWatM v2.7). Global 0.5 deg, 720x360, 1032 monthly steps 2015-01 .. 2100-12. qtot/qr in kg m-2 s-1, dis in m3 s-1. 221-268 MB each, 7.4 GB in total |
| `Input Files/landareamaskmap0.nc` | 0.5 deg land area of each cell (m2), local |
| `Output Files/*.nc` | 30 converted files (km3/yr), 1.07-2.14 GB each, about 53 GB. Not needed |
| `Output/*_output.csv`, `R Output Files/` | the 24-basin series and 5y/e-flow CSVs (= the IRB files) |

* **Only 2 files are local**: `qtot gfdl-esm4 ssp126` and `landareamaskmap0.nc`
  (attribute Archive+ReparsePoint). The other 28 raw files and all `Output Files` are
  **cloud-only placeholders** (attribute 0x401000 = OFFLINE|RECALL_ON_DATA_ACCESS). Opening
  one downloads it.
* For IRB parity (gfdl only), 5 more raw files must be hydrated: qtot ssp370, qr x2, dis x2,
  1.24 GB. The full 5-GCM ensemble needs 7.4 GB. C: has 265 GB free.
* **Coverage**: the grids are global, so all 51 nodes are covered, including the 9 new nodes,
  the Makran coast and Karachi. Coastal cells have a NaN land area, which is handled.
* No historical (1850-2014) files, no ssp585, and no ISIMIP3a obsclim run are on disk.
* If the cloud copies are lost, the same files are on data.isimip.org: ISIMIP3b > OutputData >
  water_global > CWatM > `<gcm>` > future, same file names. The path pattern is
  `https://files.isimip.org/ISIMIP3b/OutputData/water_global/CWatM/<gcm>/future/<filename>`
  (verify on the portal). Sizes as in the table above.
  The ISIMIP "cutout by bounding box" service (58-84E, 22-40N) reduces each file to about
  1-2 MB.
  For a historical benchmark, add ISIMIP3a CWatM `obsclim` + `histsoc` dis/qtot monthly
  (about 3 files, about 1 GB).

**Routing grids**: `C:/Users/IST/Documents/WIT-WORK/NEST/Community_Water_Model/riverMasking/`:
* `ldd.map` + `ups.map`: CWatM **30'** LDD and upstream area, the same network as the ISIMIP
  CWatM run;
* `ldd5min.map` + `ups_5min.map`: 5', the grid used for the v1.1 DOWN tree.

`CWATM_init/indus5min_*` are CWatM 5' Indus state files (init only, not time series).

**Observed flows for benchmarks** (not inputs):
`.../WIT Projects - COMMITTED/CWatM - Indus/Hydro-Met_Data_for_LUMS_from_WAPDA/Cleaned_Data/combined/`
* `WRMD_flows_daily_m3s.csv`: rim stations and barrages (Tarbela, Mangla, Marala, Nowshera,
  Kalabagh, Chashma, Guddu, Sukkur, Kotri u/s and d/s, Panjnad, etc.);
* `SWHP_discharge_daily_m3s.csv`: 18 upper-basin gauges, from 2005.

There is also `CWatM - Indus/data/Processed_Discharge/` (daily 1995-2020, QC'd).

## 4. Method per node class

**General method (all 51 nodes, recompute from the grids).**
* Window 58-84E, 22-40N (52 x 36 cells), read with rasterio's netCDF driver. The nest-pak
  env has no netCDF4, but GDAL reads it. Do not call `rasterio.windows.from_bounds`; index
  rows and columns directly.
* Cell km3/yr as in IRB.
* **Exact coverage weights**: area of (0.5 deg cell box ∩ node polygon) / box area, with
  shapely + STRtree. This is equivalent to `exact_extract(..., "sum")` and has no new
  dependency.
* SUM over cells -> a node monthly series (51 x 1032) per var/scen. Then the **unchanged**
  `hydro_agg_basin.py` logic (bias correction, 5y_m, no_climate, percentiles, e-flow), so that
  IRBP is IRB-comparable. The percentile artefact is kept behind a flag (section 8).
  Then `build_monthly_data_IRB.hydrology("IRBP")`.
* qtot and qr are additive local fluxes, so area weighting is valid even for nodes smaller than
  one cell. A small node just gets the density of the cells it overlaps (no sub-cell detail).

| class | nodes | qtot / qr | dis | e-flow |
|---|---|---|---|---|
| foreign 2-11 | 10 | **copy IRB rows** (the contract). The recompute matches IRB within 0.15 % per row anyway | see dis rule | copy |
| AFG_1 split | 101 gomal, 102 kurram | **recompute** the monthly series, then rescale the two series so they sum to the IRB AFG_1 monthly row (a 0.01 % correction), then the pipeline. **Do not area-split**: the grid gives gomal 0.270 and kurram 3.099 km3/yr (8 % / 92 %), against area shares of 22 / 78 %, so an area split overstates gomal 2.8x | " | recompute from the split series |
| 30 nested river-basin nodes | 121-241 | recompute (method 1). A crosswalk split is not needed and would be worse: runoff density varies strongly inside parents (2015: PAK_12_IS has 0.68 km3 per 1000 km2, PAK_12_SP 0.08, PAK_9_SP 0.02) | " | recompute |
| 9 new nodes | 251-259 | recompute (the only option) | none or local only, see below | recompute; decision for canal-fed and city nodes (section 8) |

**dis per v1.1 node (task 3).** The 0.5 deg outlet cell **does not work** for v1.1:
* **35 of 51** nodes have fewer than 10 equivalent 0.5 deg cells; **11** have fewer than 3:
  PAK_1_HZ, PAK_10_BW, PAK_11_GB, PAK_12_IS, PAK_12_HZ, PAK_5_BA, PAK_5_BW, PAK_8_KP,
  PAK_9_SP, SD_Karachi (1.27 eq. cells, about 46 cells at 5'), AFG_1_gomal.
* **4** nodes own no cell by majority (PAK_12_IS, PAK_12_HZ, PAK_5_BW, PAK_9_SP).
* On the ISIMIP 30' LDD, the exit of the main channel goes to the node's DOWN for only
  **21 of 41** nodes that have a DOWN. Upstream area at the chosen exit vs the node's
  cumulative upstream area: ratio 0.03-13 off for 17 nodes.
* At 0.5 deg the **canal-fed nodes own Indus main-stem cells**. SD_GudduSukkurLB's exit cell has
  715 000 km2 upstream, SD_KotriLB's 839 000 km2 and PB_SutlejPanjnadLB's 279 000 km2. An
  outlet-cell dis would hand them the whole Indus.

Proposal: **dis_IRBP = naturalised routed flow on the v1.1 node tree**,
dis_out(n) = qtot(n) + sum of dis_out(u) over all u with DOWN(u) = n, monthly, from the
recomputed qtot. The DOWN tree comes from `nodes_v1_1.csv` / the river rows of
`basin_links_IRBP.csv`.
* This matches what MESSAGE routes. It is free of grid resolution and gives zero upstream
  inflow to closed and canal-fed nodes by construction.
* It ignores channel losses, withdrawals and lag. It must be labelled "routed local runoff
  (naturalised)", not CWatM dis.
* Optional QA layer: CWatM 30' dis at **snapped gauge cells** (snap each WRMD rim station to
  the 0.5 deg cell within 2 cells whose `ups.map` is closest to the gauge's catchment area).
  Use it only for benchmarks, not as a node input.
* Note: CWatM `2015soc ... default` dis and qtot include human water use, so CWatM dis is not
  natural flow either.

**Closed basins (BA_PishinLora, BA_KharanChagai, BA_Makran, BA_HingolHub) and canal-fed nodes
(SD_GudduSukkurLB, SD_KotriLB, SD_Thar, PB_SutlejPanjnadLB, SD_Karachi) (task 4).**
* Their qtot is **local runoff only**: rain plus, in the CWatM default run, irrigation-induced
  runoff. No river inflow: DOWN is blank and no river link points to them.
  2015-2034 mean qtot (km3/yr, gfdl ssp126):

  | node | km3/yr |
  |---|---|
  | BA_HingolHub | 3.29 |
  | BA_KharanChagai | 3.35 |
  | BA_Makran | 1.84 |
  | BA_PishinLora | 1.15 |
  | PB_SutlejPanjnadLB | 2.10 |
  | SD_GudduSukkurLB | 2.31 |
  | SD_Karachi | 0.19 |
  | SD_KotriLB | 2.79 |
  | SD_Thar | 3.26 |
  | **total** | **20.3** |

  Single years vary 0.07-12.8 per node.
* Implications:
  * (a) Canal-fed and Karachi supply in the model must come from the canal links. Their
    capacities are still blank (irrigation and canals agent), so until then these nodes see only
    local runoff, which is a small, erratic, monsoon-only supply.
  * (b) Closed basins: unused runoff must be allowed to leave. Nodes without DOWN already exist
    (PAK_4_SD), so the balance should work, but check that their surface balance is not an
    equality with zero outflow.
  * (c) The 30' LDD sends BA_PishinLora into BA_KharanChagai (Pishin Lora -> Hamun-i-Lora) and
    SD_Thar into SD_KotriLB. Flag these for the links review; the first may be a real missing
    river link.
  * (d) Thar 3.3 km3/yr (132 mm/yr) and Kotri-LB coastal cells at 200-330 mm/yr look high for
    desert or arid coast. This is a plausibility flag on the GHM (gfdl-esm4 wet monsoon years,
    "default" soc).
  * (e) The e-flow rule on local runoff has no river to protect in canal-fed or city nodes
    (decision in section 8).
  * (f) Routed dis for these nodes = own qtot.

## 5. Dependencies (needs / provides)

Needs:
* **Network/links** (orchestrator, links review): a final DOWN tree. The 19 open river-review
  rows and the 3 nesting conflicts change routed dis and e-flow_dis. BA_PishinLora's DOWN is a
  question.
* **Groundwater agent**: a decision on negative qr (clip at 0, or keep as capillary rise), and
  whether qr stays the "renewable groundwater" supply. I provide qr; they own its use.
* **Irrigation and canals agent**: canal capacities for the canal-fed nodes (hydrology gives
  them no river water).
* **Infrastructure agent**: `irrigation_monthly` and `storage_monthly` (the other parts of
  `build_monthly_data_IRB.py`) need IRBP crop files and a dam -> v1.1 node assignment.
  `storage()` uses the IRB `CROSSWALK`.

Provides:
* the 67 hydrology files;
* a **51 x cell coverage-weight table** for the 0.5 deg grid
  (`weights_IRBP_0p5deg.csv`: node, lon, lat, frac, cell_km2), reusable by any agent
  aggregating 0.5 deg ISIMIP grids;
* routed naturalised flow per node and month, for rim-station checks and the demand/supply
  scarcity index (`utils.py:282`);
* e-flow per node.

## 6. Model-reader / code blockers

* `model/water/data/pre_processing/build_monthly_data_IRB.py:59` `CODE = "IRB"` with no CLI
  argument. `storage()` at 170-181 maps through `_pid_crosswalk.CROSSWALK`. With IRBP, call
  `hydrology("IRBP")` alone, or add `--code` and make storage optional.
* `model/water/data/water_supply.py:1131-1135`: e-flow is capped at 70 % of availability using
  `np.where` on two separately sorted frames (`eflow_df`, `dmd_df`), which relies on positional
  alignment. Check that it still lines up with 51 nodes. Not new, but more nodes means more
  risk.
* Monthly branch (`water_supply.py:111,1091`, `demands.py:881,913`): the `_5y_m_` values are
  km3/yr **rates**. The known issue (memory, 2026-10-30) is that the monthly branch treats them
  as volumes. This is not IRBP-specific, but it blocks any monthly IRBP run.
* Positional readers (`water_supply.py:56-73`): IRBP files must have exactly 51 rows in
  `basins_by_region_simpl_IRBP.csv` order. A wrong order is silent.
* `project/nest_pakistan/basin_data.py:58` lists `dis_5y`, which nothing consumes. Fine, but do
  not treat its "present" status as a model check.
* `pre_processing/hydro_agg_spatial.R` and `hydro_agg_basin.py` in the repo are not the scripts
  that built IRB (ZMB/R11 stubs). The real port lives only in the OneDrive thesis folder; it
  should be brought into the repo as part of the build script.

## 7. Checks and benchmarks (computed in the probe)

Raw gfdl-esm4 ssp126 qtot, 2015 = the mean of the 12 monthly rates.

| check | result |
|---|---|
| Method reproduces IRB: my SUM on the 24 IRB polygons (`network/raw/Indus_bcu.shp`) vs `qtot_monthly_2p6_IRB.csv`, 2015 | **204.58 vs 204.56 km3/yr**; per basin 0.9993-1.0015; worst month 0.64 % (CHN_3). PAK 13 rows: 76.99 vs 77.00 |
| v1.1 nodes in the old footprint (42) vs IRB | 204.97 (+0.2 %): 30 Pakistani nested 77.38, 12 foreign + AFG split 127.58 |
| Children vs old parent polygon | identical for 21 parents. **PAK_13 +9.8 %, PAK_8 +2.0 %, PAK_12 +0.26 %**, because the v1.1 polygons are larger than their parents (nodes `area_km2` > crosswalk `km2`: PAK_13_GB 9760 vs 9257, PAK_8_GB 53 959 vs 51 592, PAK_12_BA 29 747 vs 29 288). The contract's "within 1 %" check **fails by construction** for these parents: the orchestrator should accept it with this reason, or compare against parent areas clipped to the old footprint |
| AFG_1 pieces sum to AFG_1 | 0.2697 + 3.0985 = 3.3682 = AFG_1 (exact) |
| Overlaps between the 51 polygons | none (max cell coverage sum 1.000) |
| 9 new nodes | 24.4 km3/yr (2015); **20.3** (2015-34 mean) |
| All 39 Pakistani nodes | 101.8 (2015), **102.7** (2015-34 mean). All 51: 229.4 / 250.8 |
| Percentile artefact (IRB) | 2050 2p6: low 155.2 / med 86.9 / high 46.4 vs mean 211.2 km3/yr |
| Cells per node | 35 of 51 under 10 eq. cells, 11 under 3, 4 with no majority cell (section 4) |
| 30' outlet vs DOWN | 21 of 41 agree |

Checks the build script must run:
1. Rows 2-11 identical to IRB (byte-level, after reordering).
2. Pieces 101 + 102 = IRB AFG_1, for the linear products (monthly, 5y_m, 2020, no_climate)
   within 0.01 %. **Percentile and e-flow files are non-linear, so children never sum exactly
   to parents.** Report the difference, do not force it.
3. Sum of the 30 nested Pakistani nodes vs the IRB Pakistani rows (12-24), per parent, with the
   footprint excess above as a known offset.
4. National benchmarks, still to compute:
   * WRMD rim-station inflow (Indus at Tarbela + Kabul at Nowshera + Jhelum at Mangla + Chenab
     at Marala; about 140-145 MAF, about 175 km3/yr, to be computed from
     `WRMD_flows_daily_m3s.csv`) vs routed IRBP dis at PAK_8_KP/PAK_12_KP, PAK_7_KP,
     PAK_1_PB and PAK_2_PB;
   * Kotri downstream vs routed dis at PAK_4_SD (naturalised, so expect it to be much larger);
   * AQUASTAT Pakistan internal renewable water (about 55 km3/yr, to verify) vs 102.7 km3/yr of
     local qtot on all Pakistani nodes. That is a factor of about 2, likely glacier/snow melt
     plus GHM bias: flag it.
5. Kharif share of runoff: IRB has 71 % against 80-85 % observed (memory). Recompute for IRBP.

## 8. Gaps needing external data or a user decision

1. **Hydrate the grids**: right-click "Always keep on this device" on `Input Files` (5 files,
   1.24 GB, for gfdl parity; 28 files, 7.4 GB, for the ensemble). A scoping agent should not
   trigger the download.
2. **Percentile artefact**: keep it for IRB parity (default) or switch the annual low/med/high
   to the per-calendar-month percentile method already used in `hydrology_monthly`. User
   decision. It changes annual supply by about +30 % (low) to +350 % (high).
3. **GCM**: gfdl-esm4 only (IRB parity) or the 5-GCM mean / driest GCM. The files exist (cloud).
4. **dis**: approve "routed naturalised local runoff" as dis_IRBP, or drop the dis and
   e-flow_dis files for IRBP, since the model does not read them.
5. **e-flow policy**:
   * canal-fed and city nodes: VMF on local runoff (consistent) or 0 (no river)?
   * Indus delta: the Water Apportionment Accord 1991 / Kotri downstream requirement
     (10 MAF/yr, about 12.3 km3/yr, per the 2005 study, to verify) as a separate constraint at
     PAK_4_SD. Local-runoff VMF there is under 0.5 km3/yr (PAK_4_SD local qtot is about 1 km3/yr) and does not protect the delta.
6. **Negative qr**: clip or keep (with the groundwater agent).
7. **Physics owner**: the contract says CWatM. When the CWatM-Indus 5' runs exist, replace
   ISIMIP 0.5 deg. At 5', SD_Karachi has about 46 cells and all v1.1 nodes resolve. The build
   script should take any monthly qtot/qr grid (`--grid-pattern`).
8. **Plausibility**: high qtot in Thar and the coastal Kotri LB (section 4d). Accept, or
   cross-check with GLDAS/ERA5-Land runoff.

## 9. Effort estimate and proposed build script

**Effort**: about 1.5 days to code and run (gfdl parity), plus 0.5 day for QA and benchmarks.
Add 0.5 day for the ensemble option. Runtime: under 2 minutes per var/scen (the probe aggregates
240 months in about 8 s).

**Script**: `model/water/data/pre_processing/build_hydrology_IRBP.py`. It brings in the thesis
`hydro_agg_basin.py` logic as functions; the old repo stubs are left untouched. Run it in the
nest-pak env, `python -I`, with no new packages (rasterio netCDF driver, geopandas, shapely).

```
python -m message_ix_models.model.water.data.pre_processing.build_hydrology_IRBP \
    --code IRBP \
    --nodes data/water/delineation/provincial_v1_1/nodes_v1_1.gpkg \
    --grid-dir "<...>/ISIMP Water Model/Input Files" \
    --grid-pattern "cwatm_{gcm}_w5e5_{scen}_2015soc-from-histsoc_default_{var}_global_monthly_2015_2100.nc" \
    --gcm gfdl-esm4            # or: --gcm ensemble
    --vars qtot qr             # dis is derived (--dis-method routed|outlet|skip, default routed)
    --reliability legacy       # legacy = IRB percentile artefact | monthly = per-calendar-month
    --copy-foreign-from IRB    # rows 2-11 copied, AFG_1 split rescaled to IRB
    --out data/water/availability --monthly-out data/water/monthly
    [--dry-run] [--check-only] [--write-weights]
```

Inputs:
* the grids above, plus `landareamaskmap0.nc`;
* `basins_by_region_simpl_IRBP.csv` (row order) and `nodes_v1_1.gpkg` (geometry, DOWN);
* the IRB availability files (foreign rows and AFG_1 rescaling);
* optionally `ldd.map`/`ups.map` and WRMD flows for QA.

Outputs:
* the 66 `availability/*_IRBP.csv` files (section 1, 51 rows, IRB column layout);
* `monthly/hydrology_monthly_IRBP.csv`, via `build_monthly_data_IRB.hydrology("IRBP")`;
* `availability/qa/hydrology_IRBP_qa.txt` (all section-7 checks);
* optionally `availability/qa/weights_IRBP_0p5deg.csv` (or under `delineation/provincial_v1_1/`,
  orchestrator's choice).

## 10. Contract deviations

* **Monthly units**: the contract says MCM for monthly files. The IRB `availability/*_5y_m_*`
  and `*_monthly_*` files are **km3/yr rates**, and `hydrology_monthly` is **km3 per month**.
  I keep the IRB units, because the readers expect them.
* **Foreign rows**: copied (per the contract). The recompute agrees within 0.15 %, so this is a
  choice, not a need.
* **"Children = parent within 1 %"**: not achievable for PAK_13 (+9.8 %) and PAK_8 (+2.0 %),
  because the v1.1 polygons exceed the old parents. It is also mathematically not expected for
  the percentile and e-flow files (non-linear).
* **dis "outlet cell of each node"**: replaced by routed local runoff on the node tree, because
  the 0.5 deg outlet is unresolvable for most v1.1 nodes (section 4). This needs orchestrator
  approval.
* **Method hierarchy**: for nested river nodes I use method 1 (recompute), not a crosswalk
  split. This is allowed, and preferred because the runoff density inside parents is
  heterogeneous.
