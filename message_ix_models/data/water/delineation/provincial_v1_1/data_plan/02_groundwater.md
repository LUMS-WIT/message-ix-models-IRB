# 02 Groundwater: IRBP v1.1 data spec (scoping only)

Agent: groundwater. Status: 2026-12-11. Nothing under `data/`, `model/` or `project/` was changed.
Probes, with their outputs, are in
`C:/Users/IST/AppData/Local/Temp/claude/s/629371624136/scratchpad/groundwater/` (`p3.py` ... `p11.py`, `*.csv`).

**Main points**

1. `gw_energy_intensity_depth_IRB.csv` is joined to the nodes **by row position**, not by key
   (water_supply.py:555, :578). Its `BCU_key` labels (`16|PAK` ...) are old shapefile PIDs and do not
   name the node a row is applied to.
2. `historical_new_cap_gw_sw_km3_year_IRB.csv` is **never used by the model**. Its keys (`14|PAK`)
   never match `valid_basins` (`12|PAKISTAN`), so water_supply.py:248 filters out every row. Its
   values are also about 10x too large (Pakistan gw 2 035 km3/yr). Do not split it: rebuild it.
3. In the solved 24-node model, the groundwater that matters is the **irrigation floor** (69.2 km3 =
   67.0 for Pakistan + 2.2 foreign). It comes from `crops/historical_irrigation_withdrawals_IRB.csv`
   x `irrigation_floor_target`. It does not come from the two files above.
4. The Fan et al. 2013 water-table depth assumes no pumping. In Punjab it gives 0.4-10 m, while the
   Mouza Census 2020 reports 14-34 m (median by node). The rasters exist on disk but are **OneDrive
   cloud-only** (not downloaded).

---

## 1. Files covered

| IRB file | IRBP file | schema / units | row order / keys |
|---|---|---|---|
| `availability/gw_energy_intensity_depth_IRB.csv` | `availability/gw_energy_intensity_depth_IRBP.csv` | `ID, PID, OUTX, OUTY, DOWN, REGION, BCU_key, table_depth_m` (m, area-mean WTD), `GW_per_MCM_per_day` (= 0.85*9.81/86400*depth, "GW per MCM/day"), `GW_per_km3_per_year` (= previous x1000/365, GWa per km3). No years. | **24 rows, positional.** The reader takes column `GW_per_km3_per_year` and aligns it by index with `df_node` (rows of `basins_by_region_simpl_{code}.csv`). The snapshot confirms this: B3\|CHINA gets row 3 (`4\|CHN`), B12\|PAKISTAN gets row 12 (`16\|PAK`, depth 0.36 m). `BCU_key`/`ID` = old shapefile UNK_n ids, **not** BCU ids. Row 11 is labelled `14\|PAK` with REGION india_west but is applied to `11\|INDIA_WEST`. IRBP: **51 rows in exactly the order of `basins_by_region_simpl_IRBP.csv`** (2..11, 101, 102, 121..259). Add a `BCU_name` column for humans; the reader ignores it. |
| `availability/historical_new_cap_gw_sw_km3_year_IRB.csv` | `availability/historical_new_cap_gw_sw_km3_year_IRBP.csv` | `BCU_name, hist_cap_gw_km3_year, hist_cap_sw_km3_year` (km3/yr; the reader converts to MCM and divides by ANNUAL_CAPACITY_FACTOR, vintage = last pre-model year) | Keyed. The IRB file uses `1\|AFG ... 30\|PAK` (24 rows, old PID numbering), so **no row matches** `context.valid_basins`. IRBP must use real `BCU_name` (`121\|PAKISTAN`). |
| `infrastructure/historical_capacity_desalination_km3_year_IRB.csv` | (infrastructure agent) | **Byte-identical** to the gw/sw file (md5 `1a011c8216ae698676850ea2852646a5` for both; `cmp` reports identical). It is a placeholder. infrastructure.py:814-835 detects the wrong columns, logs a warning and uses zero desal capacity. Not my file, but it must not be built by copying the gw/sw file. |
| (read, not owned) `crops/historical_irrigation_withdrawals_IRB.csv`, gw rows (`irrigation_gw_diversion`) | IRBP version owned by the irrigation agent | monthly MCM/day rates; annualised with day weights (crops/common.py:261-298), then scaled per country to `irrigation_floor_target` (data/water/crops/config.yaml:81: PAKISTAN gw 67 000, sw 122 000 MCM/yr) | keyed `node` = BCU_name. **This is where groundwater actually enters the 24-node model.** I specify the node split of its gw part (section 4). |
| (read, not owned) `availability/qr_*` | hydrology agent | km3/yr (annual: 5-year columns; monthly: rates) | row-ordered |

There is no fossil-groundwater input file. `context.fossil_gw_limit` (node, year, value MCM) is built at
run time from a solved baseline (fossil_groundwater.py:85-110). Earlier variants are in
`C:/Users/IST/Documents/WIT-WORK/NEST-Pakistan/NEST_IRB/outputs/fossil_gw_limit_{fixed2,rrule_muniexempt,strict_muniexempt}.csv`
(keyed `B10|INDIA_WEST` ...; IRB only).

## 2. How the IRB files were built

- Builder: `C:/Users/IST/Documents/WIT-WORK/NEST-Pakistan/NEST_IRB/model/input_data_processing/infrastructure/groundwater_harmonize.py`.
  This is the thesis Python port of `model/water/data/pre_processing/groundwater_harmonize.R` (R12, P: drive).
  The IRB CSVs were uploaded to git on 2026-03-25 (a00f34f7/32c24f81) and 2026-06-19 (d13ec9f5). Paths in
  the script point to `C:\Users\User\Desktop\lums\...` (not on this machine).
- Depth: Fan et al. 2013 `*_model_wtd_v2.nc` is bilinearly regridded to 1/8 deg, then the **mean** over
  each polygon of `basins_by_region_IRB.shp` is taken (shapefile rows = UNK_n order). NA cells are filled
  with the mean over all basins. Energy = 0.85*9.81/86400*depth. (Note: 0.85 multiplies, so it is not a
  pump efficiency in the denominator. As written the formula gives a *smaller* number than the lift
  energy rho*g*h; the fixed 0.0435 GWa/km3 added in the reader dominates anyway.)
- Historical capacity: tot_dem(2010) x gw_fraction. gw_fraction = Wada 30' gw abstraction / PCR-GLOBWB
  withdrawals (2010), polygon mean. tot_dem = urban + rural (`water_demands/harmonized/IRB`) + irrigation
  (`hist_irrigation_withdrawals_IRB.csv`).
  **Bugs:** (a) the R original divides demands by 1000 (MCM to km3) but the port does not. Result:
  Pakistan gw 2 035 / sw 8 015 km3/yr, about 10x the whole R12 South Asia value (gw 213 km3). (b) Keys
  come from the demand CSV headers (`14|PAK`), which never equal BCU_name. (c) gw_fraction is a mean of
  cell ratios, not a sum ratio. Because of (b) the file is silently ignored, so (a) never reached the
  model. Fixing the keys alone would inject ~2 000 km3 of capacity.
- Model consequences in the 24-node snapshot (`LTS_nexus_crop2_v1_solved.xlsx`):
  - `historical_new_capacity` has only `irrigation_gw_diversion` (76 933 MCM/yr capacity = 69 239 MCM
    activity / 0.9) and `irrigation_sw_diversion`. There is **no** `extract_groundwater` /
    `extract_surfacewater` historical capacity.
  - The `hist_irr_withdrawal_*` floor (relation_lower) totals 201.7 km3/yr.
  - Solved groundwater activity in 2030 (km3/yr): irrigation_gw_diversion M1 62.3 + M2 (fossil) 8.9;
    extract_groundwater 4.9; extract_gw_fossil 0.38.
  - gw is concentrated in a few nodes (e.g. B19 17 km3, B12 4.8 km3). The floor is sw+gw per node, so
    the gw/sw split per node is not constrained.

## 3. Raw sources found on disk

| source | path | resolution / years | coverage of 51 nodes | state |
|---|---|---|---|---|
| Fan et al. 2013 WTD (model + obs + paper + readme) | `C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/Input/groundwater_table_depth/Eurasia_model_wtd_v2.nc` (1.04 GB); copies in `.../NEST Indus/data_phase_1/Abdul Moiz's Data/Thesis Data/input/groundwater_table_depth/` | 30 arc-sec, equilibrium (no pumping) | all 51 | **OneDrive cloud-only** (attr 0x401620). Reading it hung while trying to download, so I stopped the probe. The user must mark the folder "Always keep on this device". The nest-pak env's rasterio has the netCDF driver, so it can read the file once downloaded (no netCDF4/h5py in either env). `Asia_obs_wtd.txt` (local) has almost no Pakistan points. |
| Wada et al. gw abstraction 2010 + PCR-GLOBWB Irr/Ind/Dom withdrawals | `.../NEST Indus/Input/Wada_groundwater_abstraction/waterdemand_30min_groundwaterabstraction_million_m3_month.nc` (132 MB), `pcrglobwb_WFDEI_historical_P{Irr,Ind,Dom}WW_monthly_1960_2010.nc4`, `waterdemand_30min_groundwaterdepletion_month_1960-2010_new.nc` | 30 arc-min, monthly to 2010; MCM/month | all 51 (coarse: ~55 km cells, Karachi = 1-2 cells) | cloud-only, same fix |
| R-model historical gw pumping | `.../NEST Indus/Input/Wada_groundwater_abstraction/gw_punping_urb_rur_irr.csv` (local) | 2015, monthly, by old PID (AFG_1...PAK_13), tec irrigation/urban/rural_gw_diversion | IRB only | units unclear (irrigation sum 1.3e9; urban PAK_9 7.9e6), needs checking. Probably the source of the irrigation file's gw rows. |
| Punjab tubewell counts (Siddiqi) | `.../NEST Indus/Input/siddiqi_tubewells_pakistan.csv` | 34 Punjab districts; year not stated (pre-2010 district set); electric 103 149 + diesel 837 922 = **941 071 tubewells** | Punjab only | local |
| Punjab Mouza Census 2020 (PBS, mc2020.pbos.gov.pk), village level | `C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/CLIMEQUITY/Brainstorming/Datasets_miscellaneous/MauzaCensus/Mouza Census Data/<DISTRICT>/*.xlsx` (36 districts; CHOLISTAN file empty) | 26 464 villages; `TubewellCount` (0/1 flag: village irrigates from tubewells), `Avg/Min/MaxDepthOfWater` (feet), `SweetWaterCount`/`BarkishWaterCount` (0/1), `CanalCount`, `CultivatedArea` (acres) | Punjab only (all Punjab nodes incl. PB_SutlejPanjnadLB) | local. Extract: `scratchpad/groundwater/mouza2020_punjab_gw.csv`, district table `mouza2020_punjab_district.csv` |
| Legacy R fossil-gw policy and NEST_IRB limits | `NEST/MESSAGEix/input_data_scripts/water_table_depth.r`; `NEST-Pakistan/NEST_IRB/outputs/fossil_gw_limit_*.csv` | - | IRB | local |
| CWatM Indus groundwater module | `NEST/Community_Water_Model/CWATM/settings_indus5min.ini` [GROUNDWATER] (specificYield, kSatAquifer, recessionCoeff maps) | 5' | basin | **maps not on disk** (only settings). CWatM can output gw abstraction and nonFossil/fossil split, but that requires a run (hydrology agent / CWatM owner). |
| Not found on disk | IGRAC GGIS, WAPDA SCARP monitoring, PCRWR water-quality atlas, Agricultural Census / Agricultural Machinery Census tubewell counts for Sindh/KP/Balochistan, Punjab Irrigation Dept piezometer data, Balochistan (Quetta/Pishin) well data, Karachi groundwater studies | | | external (section 8) |

## 4. Method per node class

General rules:
- Depth is an intensive variable, so it is aggregated as an **area-weighted mean**, not a sum (see
  section 10). Abstraction volumes are aggregated as an area-weighted **sum**.
- Renewable vs fossil is not an input. It is decided in the model (renewable = `groundwater_basin`,
  supplied by qr + seepage; fossil = `extract_gw_fossil` M1 and irrigation gw diversion M2). The inputs
  only set prices (depth), historical capacity and floors/limits.

### 4a. gw_energy_intensity_depth_IRBP.csv (51 rows, positional)

- **Foreign 2-11:** copy the 10 IRB rows. Caution: the IRB rows are in shapefile UNK order, so for each
  target row I must check whether IRB row i really belongs to BCU i. Test: point-in-polygon of
  `OUTX/OUTY` against the IRB polygons. If the order is wrong, recompute from Fan instead of copying.
  The snapshot proves which row the model used, not that the row is correct.
- **AFG_1 split (101, 102):** recompute the Fan mean on each v1.1 polygon. Fallback: copy the AFG_1 value
  (18.6 m) to both (intensive, so no area split).
- **30 nested river-basin nodes + 9 new nodes:** recompute the Fan mean on `nodes_v1_1.gpkg` (method 1).
  Then apply an **observed-depth override where data exist** (flagged as an assumption):
  - Punjab nodes: Mouza Census 2020 median depth by node via `node_district_v1_1.csv`.
  - Other nodes: obs from external sources (section 8).

  Mouza Census median depth by node (m) against Fan in the IRB file:

  | node | Mouza (m) | Fan, IRB parent row (m) |
  |---|---|---|
  | PAK_9_PB | 18.3 | 0.36 |
  | PAK_10_PB | 30.5 | ~9.5 |
  | PAK_3_SP | 18.3 | n/a |
  | PAK_2_PB | 15.2 | n/a |
  | PB_SutlejPanjnadLB | 15.2 | (new node) |
  | PAK_12_PB | 25.9 | n/a |

  Districts: Lahore 150 ft = 46 m, Chakwal 200 ft = 61 m.

  Expected Balochistan values: Quetta/Pishin-Lora 100-300 m (literature, to verify), against Fan
  ~20-40 m. That makes BA_PishinLora the one node where depth changes the price materially (0.04 vs
  0.0435 GWa/km3 fixed term, i.e. about 2x).
- `REGION` column: lower-case region as in IRB (`pakistan`, `afghan_south` ...). It is not used by the
  nexus path.

### 4b. historical_new_cap_gw_sw_km3_year_IRBP.csv (rebuild, do not split)

Purpose: historical capacity of `extract_groundwater` / `extract_surfacewater` (municipal + industrial
path: urban/rural/manufacturing demand to `freshwater_basin`). Irrigation has its own diversion
capacities from the floor file.

Proposal: `hist_cap_gw(node) = muni_ind_withdrawal_2020(node) x gw_share(node)`, and sw = rest. Inputs:
- withdrawals from the demand agent's IRBP `demands/harmonized/IRBP` files (MCM, so **/1000**);
- gw_share from provincial/city statistics, with Wada 30' gw fraction as fallback (sum-ratio over the
  node, not mean of ratios).

Indicative gw shares (to verify):
- Punjab cities ~0.9-1.0 (Lahore almost all gw);
- Peshawar/KP ~0.8;
- Quetta ~0.9 (mostly fossil);
- Karachi ~0.1-0.2 (KB feeder + Hub; private boreholes and tankers);
- Hyderabad/Sukkur ~0.2-0.4;
- Islamabad/Rawalpindi ~0.5.

- **Foreign rows 2-11:** recompute with the same rule from the IRB demand files, with real BCU_name keys.
  Do not copy, because the IRB rows are wrong.
- **AFG_1:** split by population (`node_district_v1_1.csv` has Afghan pieces 0.11 / 0.01 M), or 0.78/0.22 by area.
- Check against the snapshot: modelled extract_groundwater in 2025 is 4.1 km3/yr. Expected IRBP
  Pakistani hist_cap_gw is about 4-6 km3/yr. Order of magnitude: Pakistan municipal+industrial
  withdrawal ~10-12 km3, of which about half is gw.

### 4c. Groundwater part of the irrigation floor (input to the irrigation agent's IRBP withdrawals file)

National target (decision needed, section 8): keep the IRB value of **67 km3/yr** (Cheema et al. 2014,
farm gate, Indus Basin Irrigation System), or use 50-60 km3/yr (national statistics). Cheema's IBIS
**includes** the Sutlej left bank (Bahawalnagar/Bahawalpur/RYK) and the Sindh left-bank canal commands.
In IRB these were absent, so their gw was implicitly packed into the 13 IRB Pakistani parents. In IRBP
the national total must be spread over all 39 nodes. **The IRBP children of IRB parents will therefore
sum to less than the IRB 67 km3. That is correct, not a mass-balance error.** Report check (a) as
"IRB-footprint part < IRB total by the new-node share".

Allocation by node class. Province totals first, then nodes within each province:

| class | nodes | method | indicative gw (km3/yr), to verify |
|---|---|---|---|
| Punjab (river-basin pieces + PB_SutlejPanjnadLB) | PAK_1_PB, PAK_2_PB, PAK_3_PB/SP, PAK_5_SP/BW, PAK_9_PB/SP, PAK_10_PB/SP/BW, PAK_12_PB/SP, PB_SutlejPanjnadLB | Province total (~88-90 % of national) split by **tubewell weight, not area**: Mouza 2020 cultivated area in villages with tubewell irrigation **and** sweet water, x district area share. Cross-check: Siddiqi tubewell counts. Weights by node (Mouza / Siddiqi): PAK_9_PB 12.5 / 24.2 %; PAK_3_PB 12.4 / 8.4 %; PAK_2_PB 12.0 / 16.3 %; PAK_10_PB 10.1 / 8.5 %; PAK_3_SP 9.7 / 9.1 %; PAK_12_PB 8.7 / 2.7 %; **PB_SutlejPanjnadLB 8.3 / 8.9 %**; PAK_1_PB 7.5 / 6.0 %; PAK_10_SP 6.5 / 4.0 %; PAK_12_SP 4.6 / 4.4 %; PAK_5_SP 4.6 / 3.9 %; PAK_10_BW 1.8 / 2.6 %. (Area shares differ a lot, e.g. PB_SutlejPanjnadLB 17.5 %.) Two weightings bracket the uncertainty. Pick one (proposal: mean of the two) and record it. Needs district name map: Sheikhpura/Sheikhupura, Vihari/Vehari; Chiniot and Nankana are not in `node_district_v1_1.csv`, so map them to parent districts. | Punjab ~50-60; PB_SutlejPanjnadLB ~4.5-5 |
| Sindh canal-fed (fresh gw strips) | PAK_4_SD, PAK_5_SD, PAK_6_SD, SD_GudduSukkurLB | Province total (~4-5 km3) split by fresh-gw irrigated area. Proxy: irrigated area (LGRIP30, from the irrigation agent) within ~10-20 km of the Indus/main canals, x (1 - saline fraction). Saline fraction from PCRWR/WAPDA (external). Fallback: Wada 30' gw abstraction sum per node, scaled to the provincial total. | Sindh total 4-5 |
| **Sindh left bank, saline, FLAG** | SD_KotriLB, SD_Thar | Shallow gw is largely saline/brackish (LBOD area, Thar). Irrigation gw ~0 (only skimming wells). Set gw floor ~0 and **flag**. Thar: deep brackish gw used for drinking (RO plants). That is municipal (4b), with the saline supply route (desal/RO), not irrigation. | ~0-0.3 |
| City | SD_Karachi | Irrigation 0 (minor peri-urban). Municipal gw in 4b (Malir/Hub alluvium, boreholes; ~0.1-0.2 km3, to verify; partly brackish). | 0 irrigation |
| KP / Hazara / Islamabad / GB / AJK river-basin pieces | PAK_7_KP, PAK_12_KP/HZ/IS, PAK_1_JK/HZ, PAK_8_*, PAK_11_GB, PAK_13_GB | Crosswalk split of the IRB parent gw (contract method 2) using irrigated-area weights, then rescale so KP totals ~2-3 km3. GB/AJK ~0 (springs/kuhls count as surface water). | KP 2-3; GB/AJK ~0 |
| Balochistan river-basin pieces | PAK_5_BA, PAK_6_BA, PAK_12_BA | Kachhi/Nasirabad plain: canal-fed (Pat/Kirthar), little gw. Hill parts: tubewells + karez. Split by the Balochistan provincial tubewell inventory (external) x district share. | ~0.3-0.6 |
| Balochistan closed basins | BA_PishinLora (Quetta), BA_KharanChagai, BA_Makran, BA_HingolHub | Gw is the main or only irrigation source. Province total ~1.5-2.5 km3 (to verify) split by tubewell counts per district. **BA_PishinLora: abstraction ~2-3x recharge, a heavily depleted fossil aquifer.** Its gw must be allowed to come from the fossil path, otherwise the node is infeasible or forced to import. | PishinLora ~0.5-0.8; others ~0.2-0.5 each |
| Foreign 2-11 | | copy IRB rows (target scaling only applies to PAKISTAN) | 2.2 as now |
| AFG_1 101/102 | | IRB AFG_1 gw (0.351 km3) x area share: 0.078 / 0.274 | 0.35 |

Monthly profile: keep the IRB parent's month pattern for children. New nodes take the nearest canal-fed
parent's pattern, or the Wada monthly pattern of the node.

### 4d. Fossil groundwater (parameterisation, no new input file)

- Two existing paths:
  - `extract_gw_fossil` (municipal path, no water input; var_cost 1000 USD/km3 = 1 per MCM, inv 7808,
    fix 6781 USD/km3 x conversion, lifetime 5 y, electricity 5x the renewable intensity;
    water_supply.py:575-590, 953-984);
  - irrigation gw diversion mode **M2** (var_cost 0.001, `FOSSIL_DEPLETION_COST`, as a tie-break;
    crops/irrigation_source.py).
- Both emit `fossil_groundwater` (accounting ON by default). A limit is applied only with
  `context.fossil_gw_limit`, derived from an IRBP baseline (R shares 0.5/0.1/0.1/0.1/0).
- Known (not re-diagnosed): a zero cap in 2060/2070 is infeasible because some city water is all fossil.
  Hence the "muniexempt" variants.
- For IRBP, the depth file feeds the fossil electricity input too (x5). BA_PishinLora's depth therefore
  matters twice.
- Proposal, for the user to decide: carry a per-node **depletion allowance** in the limit for
  structurally fossil nodes (BA_PishinLora, BA_KharanChagai, SD_Karachi municipal). Basis: aquifer
  storage / remaining-life data, so the 2060 zero share does not apply there. Until data exist, use the
  muni-exempt rule.

### 4e. Recharge (qr): owned by the hydrology agent. How I use it

- qr (km3/yr; monthly rates, x days/365) enters as negative `demand` on `groundwater_basin`
  (demands.py:845-990), i.e. the renewable pool. Irrigation seepage (25 % of sw diversions) is added
  endogenously.
- qr also sets `share_low_lim_GWat` = 0.95 x qr/(qtot+qr) (demands.py:993-1007): lower bound on
  extract_groundwater's share of municipal extraction.
- I need from hydrology: qr per v1.1 node, SUM over cells, same row order.
- I use it to compute the expected fossil share per node = max(0, gw_target - qr - seepage) / gw_target.
  This is a check, not an input.
- IRB qr (no_climate med, 2020) Pakistani sum = **12.4 km3/yr** (all IRB 33.2). This is far below
  literature Indus recharge (~50-60 km3, mostly canal/field seepage, which the model adds itself).
  Flag the annual percentile artefact.
- For closed basins (Pishin-Lora), qr will be tiny, so nearly all abstraction will show as fossil. That
  is expected.

## 5. Dependencies

**Needed from others:**

| agent | input |
|---|---|
| hydrology | qr (annual + monthly) per v1.1 node; v1.1 polygons and outlets (for depth) |
| irrigation & canals | IRBP `historical_irrigation_withdrawals` frame (node x month x tec), where I supply the gw node split; LGRIP30 irrigated area per node; decision on the national floor target |
| municipal/industrial demand | IRBP urban/rural/manufacturing withdrawals (MCM) per node for 4b; city water-source shares (Karachi, Quetta, Lahore) |
| infrastructure | desal capacity file (must NOT be a copy of gw/sw); Thar/Karachi RO plants |
| crops/land | none directly |

**Provided to others:**
- depth / energy intensity by node (also usable by the energy agent for tubewell electricity: Punjab
  tubewells are ~70-90 % diesel, see the Siddiqi counts, which matters for `irrigation_electricity_fraction`);
- gw floor split by node;
- hist_cap_gw/sw by node;
- saline-gw flags (SD_KotriLB, SD_Thar, parts of SD_GudduSukkurLB, PAK_6_SD, Punjab brackish villages:
  Mouza flag 17 % of villages).

## 6. Model-reader / code blockers (report only; nothing changed)

1. **Positional join**, model/water/data/water_supply.py:555 and :578:
   `value=(df_gwt["GW_per_km3_per_year"] + 0.043464579)` aligned by index with `df_node`, with no key
   merge. If `filter_basins_by_region` (line 210) keeps a subset without resetting the index, rows
   misalign. Too few rows give NaN. The IRBP file must have exactly 51 rows in BCU order. Recommended
   code fix (later): merge on a `BCU_name` column.
2. water_supply.py:343 (cooling nexus_set) uses the mean of all rows; harmless.
3. water_supply.py:244-249: `df_hist` filtered by `BCU_name in valid_basins`. With the IRB key style
   nothing passes, so there is no `historical_new_capacity` for extract_groundwater/surfacewater (the
   snapshot confirms this). For IRBP, correct keys will **switch it on for the first time**. Expect
   behaviour changes: less new investment in extract_* in 2025-2035. Run a before/after comparison.
4. water_supply.py:225 `REGION_NODE_MAP = {"PAKISTAN": "R12_PAK"}` is local and hard-coded (fine for IRBP,
   because REGION is unchanged).
5. irrigation_gw_diversion electricity is a flat 16 MW/(MCM/day) (crops/irrigation_source.py TECH_DATA),
   independent of depth. The depth file only affects extract_groundwater/extract_gw_fossil, so most
   pumping (irrigation) ignores node depth. Possible later change: scale it by node depth.
6. `basin_data.py:67-73` lists both gw files as "recommended". `historical_new_cap...` source is
   described as Huang et al., but it was actually Wada fractions. Cosmetic.
7. crops/common.py:289-297: the floor scaling `irrigation_floor_target` is keyed by country =
   `node.split("|")[1]`. For IRBP this is still `PAKISTAN`, so the 67 km3 is automatically spread over
   all 39 nodes in proportion to the file's gw values. **Therefore the relative gw split across nodes in
   the IRBP withdrawals file is what matters**, not its absolute level.

## 7. Checks and benchmarks

Computed (probes):

| quantity | value |
|---|---|
| IRB raw gw irrigation (file, annualised) | Pakistan 37.6 km3, foreign 31.7 (IND_4 28.8 incl. Indian East) |
| After target scaling (factor 1.783) | Pakistan **67.0**; in model 69.2 = 67.0 + AFG_1 0.35 + IND_3 1.87 + IND_2 0.01 (the 24-node crop run excludes AFG_2 and IND_4) |
| IRB parent gw floor (km3/yr) | PAK_10 18.8, PAK_9 14.9, PAK_6 7.4, PAK_5 7.3, PAK_2 5.7, PAK_4 5.0, PAK_3 4.1, PAK_1 1.6, PAK_7 1.25, PAK_8 0.5, PAK_12 0.36, PAK_11/13 0 |
| IRB historical_new_cap gw/sw (unused) | Pakistan 2 034.6 / 8 015.3 km3; foreign 1 310.6 / 5 314.5. Wrong by ~10x |
| Snapshot gw activity 2030 | irrigation 71.2 (M2 fossil 8.9); municipal 4.9 + fossil 0.38 |
| Fan depth, IRB Pakistani rows | 0.36-39 m; Punjab rows ~0.4-10 m |
| Mouza 2020 Punjab depth | district medians 25-200 ft (8-61 m), node medians 14-34 m; brackish flag 17 % of villages |
| Punjab tubewells (Siddiqi, 34 districts) | 0.94 M (89 % diesel) |

Literature benchmarks, to verify:
- national gw withdrawal ~50-60 km3/yr (Punjab ~90 %);
- Cheema et al. 2014: 67 km3 farm-gate gw in IBIS;
- Pakistan ~1.2-1.4 M tubewells (Punjab ~85 %).

**How the 39 Pakistani nodes should add up** (irrigation gw floor, after scaling):
- the sum over 39 nodes = national target T (67 km3, or the decided value);
- Punjab nodes ≈ 0.88-0.90 T;
- Sindh ≈ 0.06-0.08 T, of which SD_KotriLB + SD_Thar ≈ 0;
- KP + Islamabad ≈ 0.03-0.04 T;
- Balochistan ≈ 0.03 T (BA_PishinLora largest);
- GB/AJK/Karachi ≈ 0.

Checks the build must print:
1. Sum of the 30 nested children vs IRB Pakistani 67 km3. Expected **lower** by the new-node share
   (~5.5-7 km3: PB_SutlejPanjnadLB ~5, Sindh LB ~1, Balochistan closed ~1.5). Report it, do not force it to 1 %.
2. Children of each IRB parent sum to the parent **before** the national rebalancing (1 %).
3. Foreign rows identical; 101 + 102 = AFG_1.
4. Province totals within the literature bands above.
5. Depth file has 51 rows and its order matches `basins_by_region_simpl_IRBP.csv` (assert on a `BCU_name` column).
6. hist_cap_gw + sw = municipal+industrial 2020 withdrawal per node (exact); Pakistani gw ~4-6 km3.
7. Per node: gw target vs qr (+25 % sw seepage). List nodes with expected fossil share > 50 % (expected: BA_PishinLora, BA_KharanChagai, maybe SD_Karachi).

## 8. Gaps needing external data or a user decision

1. **User:** download (on OneDrive, "Always keep on this device")
   `.../NEST Indus/Input/groundwater_table_depth/` (Eurasia nc only is needed, 1 GB) and
   `.../Wada_groundwater_abstraction/` (~470 MB).
2. **User decision:** national irrigation gw target for IRBP: 67 km3 (Cheema 2014, IBIS), or a national
   statistic (50-60 km3). And whether the floor gw split should be enforced per node (currently only
   sw+gw combined per node).
3. External: tubewell counts for Sindh, KP and Balochistan by district (Agricultural Machinery Census
   2004/2019, provincial Development Statistics, Balochistan Irrigation Dept). Punjab is covered by
   Mouza 2020 + Siddiqi.
4. External: saline/fresh gw map (PCRWR, WAPDA SCARP / IWMI fresh-saline zones) for the Sindh split and
   the Punjab brackish fringe.
5. External: observed water-table depth for KP, Sindh and Balochistan (WAPDA SCARP Monitoring
   Organisation, PCRWR Quetta studies), plus Quetta/Pishin aquifer storage and drawdown (for the depletion allowance).
6. External: Karachi groundwater abstraction and quality (KWSC); Thar RO plant capacities (shared with infrastructure).
7. Units of `gw_punping_urb_rur_irr.csv` (R model) to be confirmed before use.
8. Decision: per-node fossil depletion allowance (4d) vs keeping the muni-exempt rule.

## 9. Effort estimate and proposed build script

Script: `model/water/data/pre_processing/build_groundwater_IRBP.py`, single file, runnable in the nest-pak env.

```
python build_groundwater_IRBP.py \
    --nodes   data/water/delineation/provincial_v1_1/nodes_v1_1.gpkg \
    --order   data/water/delineation/basins_by_region_simpl_IRBP.csv \
    --wtd     "<OneDrive>/NEST Indus/Input/groundwater_table_depth/Eurasia_model_wtd_v2.nc" \
    --wada    "<OneDrive>/NEST Indus/Input/Wada_groundwater_abstraction" \
    --mouza   "<OneDrive>/CLIMEQUITY/.../Mouza Census Data" \
    --tubewells "<OneDrive>/NEST Indus/Input/siddiqi_tubewells_pakistan.csv" \
    --obs-depth data/water/raw/groundwater/obs_depth_by_node.csv   # optional overrides, documented
    --province-gw data/water/raw/groundwater/province_gw_targets.csv  # T and province shares (decision 2)
    --demands data/water/demands/harmonized/IRBP \
    --irb-dir data/water/availability \
    --out-dir data/water/availability \
    [--floor-gw-out <scratch>/gw_floor_split_IRBP.csv] [--check-only]
```

- Outputs: `gw_energy_intensity_depth_IRBP.csv` (51 rows, positional, plus a `BCU_name` column);
  `historical_new_cap_gw_sw_km3_year_IRBP.csv` (BCU_name keys); `gw_floor_split_IRBP.csv` (node, gw
  share, gw km3, method, flag), which goes to the irrigation agent's withdrawals builder; and a check
  report (section 7).
- Raster handling:
  - read netCDF via rasterio's netCDF driver (no netCDF4 in the env);
  - for Fan, use per-polygon masked mean with all-touched=False plus a fractional-area fallback for small polygons (Karachi 3 558 km2, PAK_9_SP 694 km2);
  - for Wada 30', use area-weighted fractional cell sums (needed: PAK_12_IS is 893 km2, under one cell).
- Effort: ~1.5 days once the rasters are local and decisions 2 and 8 are made:
  - depth 0.5 d;
  - floor split incl. district name mapping and Mouza/Siddiqi weights 0.5 d;
  - hist_cap 0.25 d (after the demand agent delivers);
  - checks 0.25 d.

  Sindh/Balochistan splits stay at "documented assumption" quality until gap 3/4 data arrive.

## 10. Contract deviations

1. **Depth is aggregated as an area-weighted mean, not a SUM** (the contract's gridded rule). Water-table
   depth is intensive; summing would be meaningless. Abstraction volumes (Wada) are summed.
2. **Positional file**: the depth file is row-ordered (like the hydrology CSVs), even though it carries
   key-like columns. I keep it positional to match the reader and add a `BCU_name` column for
   verification.
3. **historical_new_cap_gw_sw: rebuilt, not split.** The inventory (B) says "split by withdrawal share",
   but the IRB file is unit-wrong (~10x) and unmatched (keys). Splitting it would propagate the error.
   Foreign rows 2-11 are therefore **not** copied from IRB either (contract rule "foreign rows identical
   to IRB" deliberately broken for this file). Instead they are recomputed with real keys.
4. Mass-balance check (a): the IRBP children of IRB parents will intentionally sum to less than the IRB
   Pakistani irrigation gw total, because the national target is now spread over the 9 new nodes as well.
5. Observed-depth overrides (Mouza Census for Punjab) replace a gridded product (Fan) that ignores
   pumping. This is method 3 over method 1, justified because Fan underestimates pumped-aquifer depth
   by 5-50x in Punjab. Flagged; keep a `--fan-only` switch for comparison.
