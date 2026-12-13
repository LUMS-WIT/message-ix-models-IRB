# 06 Infrastructure: reservoirs, electricity transmission, river-link review, power-plant cooling

Agent: INFRASTRUCTURE. Status: scoping only (2026-12-11). Nothing under `data/`, `model/` or `project/`
was changed. Probes and their outputs are in
`C:/Users/IST/AppData/Local/Temp/claude/s/629371624136/scratchpad/infra/`
(`p3.py` dams -> nodes, `p5.py` plants -> nodes, `p6.py`/`p8.py` OSM lines -> node pairs, results
`dams_to_nodes.csv`, `plants_to_nodes.csv`, `pair_crossings.csv`, `osm_pairs_v1_1_MW.csv`).
Python: conda env `nest-pak` (geopandas 1.2 + pyogrio work; fiona is absent; **numpy.linalg crashes**
(0xc06d007f in `lstsq`/`polyfit`), so avoid numpy linear algebra in build scripts or use Python313).

Short version:
- **Reservoirs.** Every existing IRB dam can be placed in a v1.1 node by its coordinates, so totals are kept
  exactly. Two IRB parents have a single child (PAK_2, PAK_4) and are exact. Small "residual" dams inside
  PAK_1, PAK_10 and PAK_12 need GRanD to locate them; GRanD is **not on disk**. New nodes add Hub (BA_HingolHub)
  and Mirani (BA_Makran). The storage reader already reads `*_IRBP.csv` keyed by BCU_name: no code change is
  needed to load the files.
- **Three storage data defects to flag:** (a) the Tarbela rule curve (">92 % full") is an artefact of the R
  formula; (b) `storage.py:200` averages the monthly evaporation fractions instead of summing them, so the
  annual loss is about 12x too low; (c) the 2030 capacity includes Kalabagh and Akhori (16.1 km3), which are
  not under construction.
- **Transmission.** The R method (OSM lines >= 66 kV, St Clair curve, 500 kV = 706 MW) is reproduced exactly
  from the OSM file on disk (14 of 16 IRB capacities to within 0.1 %). Run on the v1.1 polygons, it shows that
  3 of the 14 capacity rows are on the wrong child pair, ~25 new pairs are missing, and the 15
  Pakistan-foreign rows have no real line (CASA-1000 aside). The transmission rows are currently **inert**
  (no basin-level generation), so this is low priority but cheap to fix.
- **Cooling.** The model reads the global `cooltech_cost_and_shares_country.csv` for basin runs: the `*_IRB`
  copies are never read. Plants are not node-mapped: all cooling water is drawn at R12_PAK and spread over
  basins by runoff share. With IRBP, that puts the cooling water of Karachi/coastal plants into mountain nodes.

---

## 1. Files covered (IRB name -> IRBP name, schema)

| IRB file | IRBP file (name the reader expects) | schema / key / unit / years |
|---|---|---|
| `storage/dam_storage_capacity_GRANDv1.1_M_m3_PID.csv` (108 rows = 12 PIDs x 9 years) | `storage/dam_storage_capacity_IRBP.csv` | `year,node,value`; node = **BCU_name** (`222|PAKISTAN`); Mm3 (gross capacity, cumulative); years 1990, 2000, 2010, 2015, 2020, 2030, 2040, 2050, 2060 (the reader ffills to 2100). **Bug in the IRB file: the year 2000 is written `2e3`**, so pandas reads the year as float. Write integer years. |
| `storage/average_storage_multiplier.csv` (24 rows, PID) | `storage/average_storage_multiplier_IRBP.csv` | `node,avg_strg`; fraction; no year |
| `storage/evapo_loss_reservoir_per_unit_volume.csv` (36 288 rows, PID) | `storage/evapo_loss_reservoir_IRBP.csv` | `scenario,model,node,year,time,unit,ev,AV_ratio,value`; scenarios historical/rcp26/rcp60 x 6 models; years 2010-2060 (10-yearly); time = month 1-12; value = 0.5*ev*AV_ratio (fraction per month) |
| `storage/rule_curves_values.csv` (Tarbela, Mangla x 12 months) | unchanged (keyed by dam name, not node) | `time,DAM_NAME,V_max,V_avg,ratio_avg_max,max_min,diff_on_max` |
| `monthly/storage_monthly_IRB.csv` (5 208 rows; IRB BCU_name keys) | `monthly/storage_monthly_IRBP.csv` | `variable,rcp,node,year,month,value,unit,capacity_MCM`; evaporation rows per node, and rule-curve rows for Tarbela (`22|PAKISTAN` -> **`222|PAKISTAN` = PAK_8_HZ**) and Mangla (`13|PAKISTAN` -> **`132|PAKISTAN` = PAK_1_JK**) |
| NEW (proposed source table) | `storage/dams_IRBP.csv` | one row per dam: `dam,lon,lat,node,BCU_name,cap_Mm3,area_km2,year_online,status,in_IRB,source`. All storage files above are aggregated from it. |
| `network/basin_links_IRBP.csv`, 55 `transmission` rows | same file, transmission rows only | `from_basin,to_basin,link_type,name,distance_km,existing_capacity,capacity_unit(MW),bidirectional,source` |
| `network/basin_links_IRBP.csv`, 41 `river` rows (+ `links_review_v1_1.csv`, 19 items) | same | review only (section 4.3) |
| `ppl_cooling_tech/cooltech_cost_and_shares_country_IRB.csv` (37 rows, `mix_AFG..mix_PAK`) | `..._IRBP.csv` = byte copy | country-keyed. **Not read by the model** (see section 6, item C3) |
| `ppl_cooling_tech/cooltech_cost_and_shares_ssp_msg_IRB.csv` (158 rows) | `..._IRBP.csv` = byte copy | country-keyed |
| `ppl_cooling_tech/power_plant_cooling_impact_MESSAGE_IRB.csv` (4 rows: afghanistan, china, india, pakistan) | `..._IRBP.csv` = byte copy | country-keyed. Read, but the node names never match `R12_PAK` (section 6, item C4) |

## 2. How the IRB files were built (scripts, raw sources, known bugs)

* **Dam capacity**: `NEST/MESSAGEix/input_data_scripts/storage_capacity.r` lines 1-121. It takes GRanD v1.1
  points (`P:/is-wel/shared_data_sources/raw_data/grand_v1_1/GRanD_dams_v1_1`, CAP_REP in Mm3) inside
  `Indus_bcu.shp`, plus the projects with storage in `indus_future_hydro_projects.csv`, and sums them by PID.
  YEAR < 2020 -> 2020, anything later or "proposed" -> 2030. Cumulative. Reverse-engineered composition
  (by matching the future-project list):
  * PAK_8 = 13 940 (Tarbela, GRanD original gross) + 2030: Diamer-Bhasha 10 500 + Dasu 800 + Bunji 200 = 25 440.
  * PAK_12 = 1 790.6 (Chashma, Khanpur, Rawal, Simly + ~0.7 km3 of unidentified small dams) + 2030: Kalabagh
    7 500 + Akhori 8 600 = 17 890.6.
  * PAK_7 = 49.3 (Warsak) + 2030: Munda/Mohmand 900 + Sharmai 300 = 1 249.3.
  * PAK_1 = 7 382.3 (Mangla 7 250, pre-raising, + 132.3 unidentified).
  * PAK_2 = 271.1, PAK_4 = 2 526.5, PAK_9 = 259.7, PAK_10 = 148.8 (dams unidentified without GRanD).
  * Foreign: AFG_2 625, IND_2 285 (985 from 2030), IND_3 3 670, IND_4 18 279.3.
  * Pakistani total 26 368 Mm3 (2020) and 55 168 Mm3 (2030).
* **Known bugs and limits:**
  * `2e3` year label.
  * GRanD v1.1 stops around 2011: Gomal Zam (2013), Satpara (2013) and Darawat (2014) are missing.
  * Tarbela is the original gross volume, before sedimentation; Mangla is before the 2012 raising.
  * Future dams are baked into `bound_activity_up` as if they existed from 2030, including Kalabagh (shelved)
    and Akhori (not started).
* **Average storage multiplier**: `storage_capacity.r` lines 123-171. `1 - V(h_max-h_avg)/V_max` for Tarbela
  (0.8065) and Mangla (0.6129). Every other PID gets their mean, 0.7097.
* **Evaporation**: `storage_capacity.r` lines ~175-245. ev from CWatM `evap_metersperday_<model>_<scen>.tif`
  per PID; AV_ratio = dam area/volume (1/m; Tarbela 1.7e-5, so 237 km2, which is plausible); PIDs without
  dams get the mean AV, 2.38e-4. Value = 0.5*ev*AV (Liu et al. 2018).
  * The ev unit is labelled `MCM_per_day`, but the magnitudes (11-57) do not scale with basin area, so the
    label looks wrong (it behaves like an intensive rate).
  * The resulting Tarbela loss is 0.0002 per month, about 0.24 %/yr even when summed, against ~2-3 %/yr
    expected (1.5-2 m/yr open-water evaporation x 250 km2 / 13.9 km3). **Flag: the ev unit or scaling is
    suspect.**
* **Rule curves**: `storage_capacity.r` lines 248-300.
  * The script computes `h_avg = level / mean(level) * 470 ft` (Tarbela; 490 ft Mangla). That is a ratio of
    **elevations above sea level** (1 380-1 550 ft) applied to dam height, then `V = 0.678 (A h)^0.9229`,
    shifted so that max = V_max.
  * Because elevations vary only ~11 % around their mean, the "fill ratio" can never fall below ~0.92 for
    Tarbela (0.77 for Mangla).
  * **Observed** (WAPDA levels file on disk, 535 daily values 2017-18): Tarbela 1 380-1 550 ft, median
    1 437 ft, 25th percentile 1 396 ft, i.e. at or near dead level (~1 390-1 400 ft) for a large part of the
    year.
  * **So the >92 % full curve is an artefact, not an operating rule.** The model uses it only as a
    diagnostic (`storage.py:213-246`, `validate_storage_initial`), and `project/nest_pakistan/monthly_data.py:137`
    already warns about it. It must not become a bound.
* **storage_monthly_IRB.csv**: `pre_processing/build_monthly_data_IRB.py:170-181` (`storage()`); maps PID via
  `CROSSWALK` (lines 57, 70, 173, 177).
* **Transmission rows (IRB)**: `NEST/MESSAGEix/input_data_scripts/transmission.r`.
  * Inputs are OSM `power=line/cable/minor_line` for the basin bbox (`basin_transmission/Indus_osm_power_lines.shp`,
    1 793 segments, ~2017 vintage) and the St Clair curve fit `MW = 0.0034 kV^2 - 0.316 kV + 13.2`
    (66 kV -> 7, 132 kV -> 31, 220 kV -> 108, 500 kV -> 706 MW).
  * MW is summed per pair of PIDs crossed by each line, giving `existing_routes.csv` (72 rows).
  * IRB `basin_links_IRB.csv` keeps 55 pairs and **drops 4 exits to "outside the basin"**: PAK_4|PAK 1 520 MW,
    PAK_5|PAK 108, PAK_6|PAK 201, PAK_10|IND 62.
  * Those exits now land **inside** IRBP (Karachi / Kotri LB / Guddu-Sukkur LB / Balochistan).
* **IRBP transmission rows**: `build_provincial_nodes_IRB.py:~986`. Each IRB row is mapped to the child pair
  with the longest shared border.

## 3. Raw sources found on disk

| source | path | coverage / notes |
|---|---|---|
| WAPDA reservoir levels 2017-18 (Tarbela, Mangla daily) | `C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/Input/storage/wapda_indus_reservoir_levels.csv` (also `.../Input/wapda_indus_reservoir_levels.csv`) | 535 days; only 2 dams |
| Future hydro projects (coords, storage km3, opening) | `.../NEST Indus/Input/powerplants/indus_future_hydro_projects.csv` | 28 rows; Pakistan + Indian J&K; storage only for DB, Kalabagh, Munda, Bunji, Dasu, Akhori, Sharmai, Pakal Dul, Bursar |
| Legacy storage outputs (same as package) | `.../NEST Indus/Input/storage/*.csv`, map PDFs `dam_storage_capacity_GRANDv1.1_M_m3*.pdf` | PDF labels only dams > 7 000 Mm3 |
| Old PID polygons | `.../NEST Indus/Input/Indus_bcu.shp` | used to verify the dam -> PID composition |
| **GRanD v1.1/v1.3 points** | **not found** on C: (searched `*grand*`); was at `P:/is-wel/shared_data_sources/raw_data/grand_v1_1` | **needed** to locate the residual small dams (section 8) |
| OSM power lines (>= 66 kV, voltage attribute) | `.../NEST Indus/Input/basin_transmission/Indus_osm_power_lines.shp` | 1 793 segments; 220 kV 367, 500 kV 65, 132 kV 425, untagged 567. **Clipped to the Indus BCU extent**: no lines in SD_Thar, PB_SutlejPanjnadLB, BA_Makran, BA_KharanChagai; partial in SD_Karachi (south limit 24.91 N), BA_HingolHub |
| R transmission outputs | `.../basin_transmission/existing_routes.csv`, `.../Input/PID_distances_km.csv`, `transmission_costs.xlsx` | PID-keyed |
| Power plants (unit level, coords, cooling) | `.../NEST Indus/Input/powerplants/POWER_PLANTS_2016_Raptis.csv` | 145 PK units, 9 990 MW only (about 1/3 of PK capacity); several geocodes wrong (Port Qasim coal in SD_GudduSukkurLB, Thar SSRL in PB_SutlejPanjnadLB) |
| Coal plant tracker Feb 2017 | `.../powerplants/GCPT_Feb2017.csv` | 79 PK units, many "approximate" coordinates |
| Indus power plants (Raptis subset with PID) | `.../NEST Indus/Input/Indus_power_plants.shp` | 1 375 units; only within the Indus footprint (min lon 67.78, so Karachi is missing) |
| IIASA PP v3.6 | `.../powerplants/IIASAPP_v3.6/IIASAPP.csv` | OneDrive cloud-only (read timed out); not checked |
| Global hydropower plants | `.../powerplants/global_hydropower_plants.shp` | MW + country; no storage, no CRS |

**Coverage of the 51 nodes:**
* Dams: complete for the large ones from the coordinates in this spec (sections 4.1 and 7). Residuals need
  GRanD.
* Transmission: OSM covers about 42 of 51 nodes; refresh it for the south and west.
* Plants: there is no complete, correctly geocoded national list on disk.

## 4. Method per node class

### 4.1 Reservoirs (dam capacity, multiplier, evaporation, rule curves)

**Principle (method 1, recompute by point-in-polygon):** dam capacity is a point attribute, so assigning
each dam to the v1.1 polygon that contains its coordinates **conserves the IRB totals exactly**. A
crosswalk area split of dam capacity is wrong (it would spread Tarbela over GB/KP). Probe results
(`dams_to_nodes.csv`; approximate public coordinates, to be replaced by GRanD v1.3 coordinates):

| dam | lon, lat | Mm3 (IRB basis) | v1.1 node (BCU_name) | old PID | note |
|---|---|---|---|---|---|
| Tarbela | 72.69, 34.09 | 13 940 | PAK_8_HZ (222) | PAK_8 | dam on the HZ/KP border; reservoir mostly Haripur/Kohistan side |
| Mangla | 73.64, 33.14 | 7 250 | PAK_1_JK (132) | PAK_1 | AJK (Mirpur): correct |
| Chashma | 71.45, 32.43 | ~870 (verify) | PAK_12_PB (205) | PAK_12 | |
| Khanpur | 72.93, 33.80 | ~130 | PAK_12_HZ (202) | PAK_12 | the only reason PAK_12_HZ has storage |
| Rawal | 73.12, 33.70 | ~58 | PAK_12_IS (203) | PAK_12 | Islamabad supply |
| Simly | 73.34, 33.72 | ~35 | PAK_12_PB (205) | PAK_12 | Islamabad supply (point near IS border: verify) |
| Warsak | 71.36, 34.17 | 49.3 | PAK_7_KP (211) | PAK_7 | PAK_7 has only one child: exact |
| Gomal Zam (2013) | 69.88, 32.10 | ~1 406 gross (1.14 MAF) | PAK_12_KP (204) | PAK_12 | **not in IRB** (post-GRanD v1.1) |
| Hub | 66.96, 25.25 | 857 | BA_HingolHub (259) | none (new node) | serves Karachi via Hub canal (irrigation agent's blank canal row) |
| Mirani | 62.77, 25.98 (approx.) | ~370 | BA_Makran (258) | none (new node) | |
| PAK_4 residual (unknown dams) | n/a | 2 526.5 | PAK_4_SD (171) | PAK_4 | single child: exact whatever the dams are (Kinjhar/Haleji lakes?) |
| PAK_2 residual | n/a | 271.1 | PAK_2_PB (141) | PAK_2 | single child: exact |
| PAK_9 residual | n/a | 259.7 | PAK_9_PB (121) | PAK_9 | assumption (PAK_9_SP is a 694 km2 sliver) |
| PAK_10 residual | n/a | 148.8 | **unknown** (161/162/163) | PAK_10 | needs GRanD |
| PAK_1 residual | n/a | 132.3 | **unknown** (likely PAK_1_PB) | PAK_1 | needs GRanD |
| PAK_12 residual | n/a | ~698 | **unknown** (PB/KP/IS) | PAK_12 | needs GRanD |
| Diamer-Bhasha (future) | 73.737, 35.521 | 10 500 | PAK_8_GB (221) | PAK_8 | dam site on the GB/KP (Kohistan) border: verify |
| Dasu (future) | 73.193, 35.317 | 800 | PAK_8_HZ (222) | PAK_8 | |
| Bunji (future) | 74.616, 35.636 | 200 | PAK_8_GB (221) | PAK_8 | |
| Kalabagh (proposed) | 71.614, 32.956 | 7 500 | PAK_12_PB (205) | PAK_12 | politically shelved |
| Akhori (future) | 72.453, 33.690 | 8 600 | PAK_12_PB (205) | PAK_12 | not started |
| Munda/Mohmand (future) | 71.533, 34.353 | 900 (WAPDA: ~1.29 MAF gross) | PAK_7_KP (211) | PAK_7 | under construction |
| Sharmai (future) | 72.005, 35.277 | 300 | PAK_7_KP (211) | PAK_7 | |
| Kurram Tangi (future, not in IRB) | 70.37, 33.18 | ~1 450 | PAK_12_KP (204) | PAK_12 | user decision |
| Nai Gaj (future, not in IRB) | 67.6, 26.9 | ~370 | PAK_6_SD (192) | PAK_6 | user decision |

Node classes:
* **Foreign ids 2-11**: copy the rows (AFG_2, IND_2, IND_3, IND_4) with the node renamed PID -> BCU_name
  (`2|AFGHAN_NORTH`, `8|INDIA_WEST`, `6|INDIA_WEST`, `9|INDIA_EAST`). Note IND_3 -> `6|INDIA_WEST` and
  IND_1 -> `7|...` (the CROSSWALK is not ordinal).
* **AFG_1 split**: AFG_1 has no dam rows, so there is nothing to split. For the evaporation and multiplier
  rows (intensive), copy the AFG_1 values to both `101|` and `102|`.
* **30 nested river-basin nodes**: capacity by dam point, as in the table above (exact for single-child
  parents and the named dams).
  * The residuals need GRanD. Until then, put each residual in the child that holds the parent's largest dam
    and flag it.
  * Multiplier and evaporation are intensive, so **copy the parent value** to every child.
  * The reader only uses them where capacity > 0 (`storage.py:205-210`), so in practice only for 222, 221,
    132, 205, 202, 203, 204, 211, 171, 141, 121, 16x and 133.
  * Tarbela's 0.8065 goes to PAK_8_HZ; Mangla's 0.6129 to PAK_1_JK; others 0.7097.
  * If GRanD is obtained, recompute AV_ratio per node from the dams it actually holds.
* **9 new nodes**: only BA_HingolHub (Hub) and BA_Makran (Mirani) have storage. Others: no rows; the reader
  then builds no reservoir there.
  * Their ev is not in the IRB file. **Preferred:** recompute from the ISIMIP/CWatM potential evaporation grid
    on the v1.1 polygons (hydrology agent).
  * **Fallback (flagged):** ev of PAK_6 (the nearest arid parent) x dam AV_ratio (GRanD AREA_REP / CAP_REP),
    or the IRB mean AV of 2.38e-4.
  * Multiplier 0.7097 (flagged assumption).
* **Rule curves**: rows unchanged, re-keyed to 222 (Tarbela) and 132 (Mangla). **Keep the flag.** Proposed
  rebuild (optional, for monthly time):
  * Convert WAPDA levels to live volume with the WAPDA elevation-capacity tables (not on disk; WAPDA/IRSA
    publish them).
  * Or use the IRSA daily reservoir-storage reports directly.
  * The fill ratio should then swing from ~0 (dead level, Mar-May) to 1 (Aug-Sep).
* **storage_monthly_IRBP.csv**: generated from the IRBP storage files (node already BCU_name), not through
  `CROSSWALK` (section 6, item S3).

**Capacity data vintage (user decision U1):**
* Keep GRanD-v1.1 basis (reproducible, but Tarbela overstated by sedimentation, Mangla understated without
  the 2012 raising, three 2013-14 dams missing).
* Or update to GRanD v1.3 + WAPDA live/gross storage (Tarbela ~6-6.5 MAF live today, Mangla ~7.3 MAF after
  raising; the national live storage often cited is ~13.7 MAF, ~16.9 km3, against 26.4 km3 gross in the IRB
  file).

**Future dams (user decision U2):** move Kalabagh, Akhori, Kurram Tangi and Nai Gaj out of the baseline into a
"new dams" scenario. Keep Mohmand, Dasu and DB with realistic online years (DB is in the IRB 2030 bin;
WAPDA targets ~2029-2032).

### 4.2 Electricity transmission (55 rows)

**Context:** in the current build these rows are **structurally inert**.
* `network/config.yaml` transmission archetype: "will carry no meaningful flow until a basin-located
  electricity generation technology exists".
* Water technologies draw electricity from the region node (`crops/irrigation_source.py:205-214`,
  `electricity_origin`), not from basin nodes.
* So wrong routes cost model size only, not results.
* **Leakage risk later:** once basin-level generation exists, the 12 IND-PAK and 3 AFG-PAK rows (blank
  capacity, so investable) would let Pakistani basins import the costed external supply that foreign region
  nodes get (`external_electricity.py`).

**Proposed method (method 1, recompute):** run the R algorithm in Python on the v1.1 polygons.
1. Lines: OSM `power=line|cable` with voltage >= 66 kV (>= 220 kV for an NTDC-only variant). **Refresh the
   extract for all of Pakistan** (Geofabrik `pakistan-latest`, or the Overpass query of
   `transmission.r:40-55` with the whole-Pakistan bbox), because the disk copy is clipped to the Indus.
   Add the ±660 kV HVDC Matiari-Lahore (4 000 MW, 2021), which is non-adjacent: a "long link" row
   PAK_4_SD/SD_KotriLB -> PAK_9_PB. Add the 500 kV Thar-Matiari and Port Qasim-Matiari lines if OSM lacks
   them.
2. MW per circuit: St Clair fit (66 kV 7, 132 kV 31, 220 kV 108, 500 kV 706 MW), as in IRB; HVDC at its
   rating.
3. For each line, the ordered sequence of nodes it crosses (split the line at node boundaries and sort by
   distance along the line). Add its MW to each **consecutive** pair. The R code adds a line crossing more
   than 2 polygons to every touching pair, which over-counts.
4. `existing_capacity` = sum of MW per pair (as `historical_new_capacity` in 2015, as IRB).
   `distance_km` = centroid-to-centroid (as now) or the line length.
5. Candidate corridors without lines: keep only between grid-connected adjacent nodes, blank capacity
   (investable).
   * Drop PAK-IND rows.
   * Keep AFG_2|PAK_7_KP for CASA-1000 (1 300 MW HVDC, Torkham-Nowshera) as a future option.
   * Treat GB nodes as off-grid except the DB/Dasu evacuation corridor PAK_8_GB|PAK_8_HZ.
6. QA: the sum over children pairs of each IRB parent pair equals the IRB capacity, where geometry allows.

**Validation done** (`p8.py`, disk OSM, IRB PIDs): the method reproduces IRB to within 0.1 % for 14 of 16
pairs. Examples: PAK_1|PAK_12 2 118 (IRB 2 118), PAK_10|PAK_3 4 562 (4 560), PAK_5|PAK_6 3 041 (3 040),
PAK_12|PAK_7 31 (31). The exceptions are PAK_3|PAK_9 4 454 against 3 040 (multi-polygon over-count, see
step 3) and IND_2|IND_4 3 527, which is absent from IRB. Same method on v1.1 (`osm_pairs_v1_1_MW.csv`).

**Rows that look wrong** (IRBP mapping vs OSM-on-v1.1):

| IRBP row | existing MW | problem | proposed |
|---|---|---|---|
| 202 PAK_12_HZ - 222 PAK_8_HZ | 2 118 | 0 HV crossings; the Tarbela 500 kV lines go to PAK_12_PB (through the 456 km2 PAK_8_GB exclave, see section 8) | **PAK_8_HZ - PAK_12_PB 2 118** |
| 205 PAK_12_PB - 151 PAK_3_PB | 2 334 | OSM gives only 217 MW here; 2 118 crosses PAK_12_SP-PAK_3_SP (D.G. Khan-Muzaffargarh 500 kV) | **PAK_12_SP-PAK_3_SP 2 118 + PAK_12_PB-PAK_3_PB 217** |
| 162 PAK_10_PB - 121 PAK_9_PB | 2 149 | OSM: PAK_10_PB-PAK_9_PB ~737, the rest is PAK_10_SP-PAK_9_SP/PAK_9_PB | split after step-3 sequencing |
| 171 PAK_4_SD - 183 PAK_5_SD | blank | no line; the Sindh 500 kV goes PAK_5_SD-PAK_6_SD-PAK_4_SD (both rows exist) | drop |
| 133 PAK_1_PB - 241 PAK_11_GB | blank | GB is not on the NTDC grid; 28 km border only | drop (or future) |
| 241-231, 241-221, 231-221 (GB internal) | blank | GB isolated 66/132 kV grid | drop, or keep as candidates |
| 131 PAK_1_HZ - 222 PAK_8_HZ | blank | no HV line | candidate only |
| 163 PAK_10_SP - 206 PAK_12_SP; 163 - 184 PAK_5_SP | blank | no line across (24 km border for 163-184) | candidate only |
| 201 PAK_12_BA - 191 PAK_6_BA | blank | 132 kV Zhob-Loralai only | candidate |
| 102 AFG_1_kurram - 204; 2 AFG_2 - 204 | blank | no interconnection | drop |
| 2 AFG_2 - 211 PAK_7_KP | blank | CASA-1000 (under construction) | keep, future 1 300 MW |
| 12 IND_x/PAK rows (IND_1-132/241/141, IND_2-132/141/121, IND_3-121, IND_4-162/121, IND_5-231, IND_6-241/231) | blank | no India-Pakistan interconnector (LoC/border) | **drop**, or `bound_new_capacity_up = 0` |
| 16 foreign-foreign rows | 3 with MW | irrelevant to Pakistan; harmless | copy |

**Missing rows** (OSM-on-v1.1 evidence, MW lower bounds, to be re-run with the refreshed OSM):
* PAK_10_SP-PAK_3_SP is already present.
* New intra-parent pairs:
  * PAK_12_IS-PAK_12_PB 706
  * PAK_12_KP-PAK_12_PB 139
  * PAK_12_SP-PAK_5_SP 2 118 (present as the 206-184 row: OK)
  * PAK_3_PB-PAK_3_SP 706
  * PAK_9_PB-PAK_9_SP 1 412
  * PAK_10_SP-PAK_9_SP 1 412
  * PAK_10_PB-PAK_10_SP 1 031
  * PAK_5_SD-PAK_5_SP 1 552 (Guddu-Muzaffargarh 500 kV)
  * PAK_8_HZ-PAK_8_KP 854
  * PAK_1_JK-PAK_1_PB 108
  * PAK_6_BA-PAK_6_SD 108 (Dadu-Khuzdar 220 kV)
  * PAK_5_BA-PAK_5_SD/SP 108
* New-node pairs:
  * PAK_4_SD-SD_KotriLB 1 521
  * SD_Karachi-SD_KotriLB 1 521 (Jamshoro-Karachi 500/220 kV)
  * BA_HingolHub-SD_Karachi/PAK_4_SD ~1 412 (Jamshoro-Hub 500 kV; over-counted until step 3)
  * PAK_5_SD-SD_GudduSukkurLB 108
  * BA_PishinLora-PAK_6_BA 108 (Sibi-Quetta 220 kV)
* Not in OSM coverage at all (need the refresh/NTDC map):
  * SD_Thar-PAK_4_SD/SD_KotriLB (Thar coal evacuation 500 kV to Matiari, ~4 GW)
  * SD_Karachi-PAK_4_SD/SD_KotriLB (Port Qasim-Matiari 500 kV)
  * PB_SutlejPanjnadLB-PAK_5_SP/PAK_10_SP (Rahim Yar Khan, Bahawalpur 220/500 kV)
  * BA_Makran (Gwadar: Iran import 132 kV, not NTDC)
  * HVDC Matiari-Lahore (long link)
* These also absorb the 4 dropped IRB exits (PAK_4|PAK 1 520 is in effect the Jamshoro-Karachi corridor).

### 4.3 River-link review items (`links_review_v1_1.csv`, 19 items) and the 3 nesting conflicts

The infrastructure criterion I add is this: **a reservoir node must receive all of its upstream inflow**,
otherwise storage is bypassed.

| # | link (DOWN) | recommendation |
|---|---|---|
| 1 | PAK_1_JK -> PAK_1_PB (0.76) | accept (Mangla is in JK; releases to PB) |
| 2 | PAK_1_PB -> PAK_3_PB (0.48) | accept (the alternative creates a loop) |
| 3 | PAK_10_BW -> PAK_10_SP (0.61) | accept |
| 4 | PAK_10_PB -> PAK_10_BW (0.41) | accept (the share back to India is an artefact) |
| 5 | PAK_10_SP -> PAK_5_BW (0.44) | change to **PAK_10_SP -> PAK_5_SP** if PAK_5_BW is merged (see conflicts); otherwise accept |
| 6 | PAK_12_BA -> PAK_12_KP (0.68) | accept |
| 7 | PAK_12_KP -> PAK_12_PB (0.76) | accept |
| 8 | PAK_12_PB -> PAK_12_SP (cycle break) | accept |
| 9 | PAK_12_SP -> PAK_5_SP (cycle break) | accept (Taunsa -> Guddu) |
| 10 | PAK_3_PB -> PAK_10_BW (0.62) | **change**: PAK_3_PB -> PAK_3_SP -> PAK_10_SP. The Chenab passes Jhang -> Multan/Muzaffargarh (SP) -> Panjnad; it never enters Bahawalpur. Reverse the current PAK_3_SP -> PAK_3_PB link. Otherwise Chenab water skips the SP node that holds Kot Addu/Muzaffargarh (~3 GW thermal) and Multan |
| 11 | PAK_5_SP -> PAK_5_SD (cycle break) | accept |
| 12 | PAK_6_SD -> PAK_4_SD (0.27) | accept (Manchar lake is in PAK_6_SD) |
| 13 | PAK_7_KP -> PAK_12_KP (0.01) | accept (Kabul joins below Tarbela) |
| 14 | PAK_8_GB -> PAK_12_KP (0.43) | **change to PAK_8_GB -> PAK_8_HZ (strong)**. Otherwise the whole upper Indus (GB) bypasses Tarbela (PAK_8_HZ) and the future Dasu (PAK_8_HZ) |
| 15 | PAK_8_HZ -> PAK_8_KP (0.74) | change to **PAK_8_KP -> PAK_8_HZ** and **PAK_8_HZ -> PAK_12_KP** (Tarbela outlet), so that the Tarbela node is the outlet of the PAK_8 chain. Acceptable alternative: keep 15/16 as they are (KP gets the release); only #14 is essential |
| 16 | PAK_8_KP -> PAK_12_KP (0.0) | see #15 |
| 17 | PAK_9_PB -> PAK_9_SP (0.44) | accept; becomes PAK_9_PB -> PAK_3_SP if PAK_9_SP is merged |
| 18 | IND_2 -> PAK_2_PB | accept |
| 19 | IND_4 -> PAK_10_PB | accept |

Nesting conflicts:
* **PAK_12_HZ (993 km2): keep as its own node.**
  * It does **not touch PAK_12_KP** (shared border 0 km; neighbours PAK_8_HZ 102 km, PAK_12_PB 80 km,
    PAK_12_IS 27 km, PAK_1_HZ 8 km), so the sliver rule would create a non-contiguous node.
  * It holds Khanpur dam (~130 Mm3, supplying Islamabad/Rawalpindi).
  * The only alternative is to merge it into PAK_12_PB, which breaks KP/HZ nesting.
* **PAK_5_BW (927 km2, 0.42 M people): merge into PAK_5_SP** (shared border 164 km), unless the Bahawalpur
  province variant is a must-report. It holds no dam and no plant; it is a pass-through river strip.
  * Report BW via district shares.
  * Link #5 becomes PAK_10_SP -> PAK_5_SP.
  * Do not merge it into PB_SutlejPanjnadLB (no IRB parent, so it would break the crosswalk).
* **PAK_9_SP (694 km2, 0.52 M people): merge into PAK_9_PB** (89 km border), with DOWN -> PAK_3_SP. It holds no
  dam and no plant. Keep it only if the South-Punjab variant must be exact.
* (Not a conflict, but found here) **PAK_8_GB has a detached 456 km2 exclave** around 72.3-72.6 E,
  33.8-34.0 N (Attock/Ghazi-Barotha). It comes from qa log "sliver merged: PAK_8 PK-PB 456 km2 -> PAK_8 PK-GB".
  * Merge it into a contiguous node instead: PAK_12_PB or PAK_8_HZ.
  * It carries the Tarbela-Ghazi 500 kV lines and Ghazi-Barotha (1 450 MW), and it distorts the transmission
    mapping.

### 4.4 Power-plant cooling

* Files: byte copies `*_IRB.csv` -> `*_IRBP.csv` (country-keyed; contract section B).
* **Node mapping of plants: the energy model has one Pakistani node (R12_PAK).**
  * `water_for_ppl.py` puts cooling technologies on R12_PAK. `_add_nexus_params` (lines 631-680) sends the
    cooling return flow from R12_PAK to basins by the **qtot share** from `map_basin_region_wat`
    (`water_supply.py:~36-70`).
  * So no plant is node-mapped today. Result (probe `p5.py`) of where the key plants fall in v1.1:

| plant | MW | fuel / cooling | v1.1 node |
|---|---|---|---|
| KANUPP K-2/K-3 | 2 200 | nuclear, seawater once-through | SD_Karachi |
| Port Qasim EPC + Lucky + Bin Qasim (KE) | 1 320 + 660 + 1 260 | coal/gas, seawater OT | SD_Karachi |
| Hub (HUBCO oil + China Power Hub coal) | ~2 600 | seawater OT | BA_HingolHub (Lasbela coast; the point falls just offshore, nearest node SD_Karachi; use province = BA) |
| Jamshoro TPS (+660 coal) | ~1 500 | river / tower | PAK_4_SD |
| Thar Block I + II | ~2 640 (and rising) | coal, towers (mine / saline groundwater) | SD_Thar |
| Sahiwal coal | 1 320 | towers (canal water) | PAK_10_PB |
| Chashma C-1..C-4 | 1 330 | nuclear, river | PAK_12_PB |
| Guddu | ~2 400 | gas | PAK_5_SD |
| Kot Addu, Muzaffargarh | 1 600 + 1 350 | gas/oil | PAK_3_SP |
| Haveli Bahadur Shah, Trimmu, Balloki, Bhikki (RLNG) | ~4 900 | towers | PAK_2_PB, PAK_3_PB, PAK_9_PB, PAK_9_PB |
| Uch | 1 137 | gas | PAK_6_BA |
| Rahim Yar Khan coal (proposed) | 1 320 | ? | PB_SutlejPanjnadLB |
| Tarbela, Ghazi-Barotha, Dasu (hydro) | 4 888, 1 450, 4 320 | hydro | PAK_8_HZ (Ghazi in the PAK_8_GB exclave) |
| Mangla, Neelum-Jhelum, Karot | 1 000, 969, 720 | hydro | PAK_1_JK |

  * About 8 GW (nuclear + coal + oil/gas, seawater-cooled) sits in coastal SD_Karachi/BA_HingolHub. They
    withdraw **no freshwater**, but the qtot-share allocation sends their return flows to the mountain nodes.
  * Freshwater-cooled thermal is concentrated in PAK_3_SP, PAK_9_PB, PAK_4_SD, SD_Thar and PAK_12_PB.
* **Does the energy model need node mapping of plants?** Not for v1.1 feasibility. Cooling water is about
  0.05 km3/yr per 3 GW of tower-cooled coal, which is tiny next to irrigation (~100+ km3).
  * Recommendation: keep the single R12_PAK node.
  * **Replace the qtot share** for `reg_to_basin` / cooling withdrawals by a **thermal-capacity share per node
    and cooling type**: a new small file `ppl_cooling_tech/ppl_basin_share_IRBP.csv`
    (`node,cooling,share`, from a curated plant list). Saline/OT capacity is mapped to coastal nodes only.
  * Full plant node mapping (sub-national energy nodes) is a separate energy-model project (PyPSA-Pakistan
    has a bus map), outside this data plan.
* **National cooling-share check (flag):** `cooltech_cost_and_shares_country_IRB.csv` has `mix_PAK`
  coal_ppl = 100 % cl_fresh, 0 % ot_saline.
  * Actual coal is ~8.6 GW (Port Qasim, Hub, Lucky, Thar, Sahiwal, Jamshoro), of which ~3.3 GW (~38 %) is
    seawater once-through.
  * Nuclear ot_saline is about 0.62 (K-2/K-3 against Chashma); the file gives nuc_lc 1.0 and nuc_hc 0.51.
  * This is a national (copy) file, so the fix is a user decision (U5), not an IRBP-split item.

## 5. Dependencies

Needs from others:
* **Orchestrator / delineation:**
  * decisions on the 3 nesting conflicts and the PAK_8_GB exclave (they change dam/plant/line assignments);
  * the final river DOWN for #10, #14 and #15.
* **Hydrology:** ISIMIP/CWatM potential-evaporation (or open-water evaporation) aggregated to the v1.1
  polygons, monthly, per climate scenario. That gives ev for BA_HingolHub/BA_Makran, and a recompute for all
  nodes if U3 = recompute. It is a MEAN over the node (rate), not a sum.
* **Irrigation & canals:**
  * Hub canal (BA_HingolHub -> SD_Karachi) and KB feeder rows; their capacities determine whether Hub/Kinjhar
    storage can reach Karachi;
  * the Chashma Right Bank canal head at the Chashma node (PAK_12_PB).
* **Demand agent:** Karachi municipal demand. Desalination (seawater) co-locates with the KANUPP/Port Qasim
  outfalls (shared coastal node SD_Karachi).

Provides to others:
* the dam -> node table (`dams_IRBP.csv`): irrigation (canal heads below Tarbela/Mangla/Chashma), hydrology
  (reservoir nodes need a correct DOWN), demand (Islamabad: Rawal/Simly/Khanpur; Karachi: Hub);
* the plant -> node table (curated) and the proposed `ppl_basin_share_IRBP.csv`;
* the corrected transmission rows for `basin_links_IRBP.csv`. Coordinate with whoever runs
  `build_provincial_nodes_IRB.py`, which writes this shared file.

## 6. Model-reader / code blockers (file:line), and the IRB hard-code list for the orchestrator

The `irbp_missing_inputs.md` "Code blockers" list is **partly stale**: `crops/common.py`, `water_for_ppl.py`
(GLB node) and `cli.py` are already generalised. Current state (grep of `model/water` and
`project/nest_pakistan`; docstrings and comments excluded):

Storage:
* **S1** `model/water/data/storage.py:142,155-164`: `PID_BASIN_CODE = "IRB"`; for any other code it reads
  `storage/<stem>_<code>.csv` keyed by BCU_name. **Not a blocker**: provide `dam_storage_capacity_IRBP.csv`,
  `average_storage_multiplier_IRBP.csv`, `evapo_loss_reservoir_IRBP.csv`. Fix: none.
* **S2** `storage.py:226-228` (`validate_storage_initial`): `named_dam_pid = {"Tarbela": "PAK_8", "Mangla": "PAK_1"}`
  through the PID crosswalk; with IRBP it is silently skipped. Fix: read the dam -> node mapping from
  `dams_IRBP.csv` (or a `{code: {dam: BCU_name}}` dict: IRBP Tarbela `222|PAKISTAN`, Mangla `132|PAKISTAN`).
* **S3** `pre_processing/build_monthly_data_IRB.py:57,61,70,173,177`: `storage()` maps PID -> IRB BCU via
  `CROSSWALK`; `CODE = "IRB"`. Fix: for code != IRB, read `storage/evapo_loss_reservoir_<code>.csv`
  (already BCU-keyed) and take the rule-curve node from `dams_<code>.csv`.
* **S4 (bug, not IRB-specific)** `storage.py:198-201`: `storage_self_discharge` = `.mean()` over months of
  monthly loss fractions, so the annual loss is ~1/12 of the true value. Fix: mean over models/scenarios/years
  of the **sum over the 12 months**. Also review the ev unit (section 2).

Cooling:
* **C1** `model/water/data/water_for_ppl.py:53-54` and `model/water/build.py:186-190`: for `type_reg ==
  "basin"` the cost/share file is `cooltech_cost_and_shares_country.csv` (global, no code suffix), so
  `*_IRB.csv`/`*_IRBP.csv` cooling copies are **never read**. Fix: prefer
  `cooltech_cost_and_shares_country_{code}.csv` if it exists, else the global one (the global file has the
  same `mix_PAK` column).
* **C2** `water_for_ppl.py:74`, `water_supply.py:163, 225`: local `REGION_NODE_MAP = {"PAKISTAN": "R12_PAK"}`
  ignores `context.region_node_map`. Harmless for IRBP (same REGION names). Fix: use
  `utils.region_node_map(context)`, as `infrastructure.py:304` and `irrigation.py:95` already do.
* **C3** `water_for_ppl.py:350-358`: reads `power_plant_cooling_impact_MESSAGE_{regions}.csv` (exists for
  IRBP once copied).
* **C4 (bug, not IRB-specific)** `water_for_ppl.py:362-377`: impact `node` values are `afghanistan`,
  `china`, `india`, `pakistan`, compared with `cap_fact["node_loc"]` (`R12_PAK`), so the climate impact on
  freshwater cooling is a **no-op**. Fix: map `pakistan -> region_node_map` value before matching.
* **C5** `water_for_ppl.py:631-680` (`_add_nexus_params`): R12_PAK -> basin distribution by qtot share. Fix
  (optional): use `ppl_basin_share_<code>.csv` when present.

Other code paths that hard-code IRB:

| # | file:line | what | one-line fix |
|---|---|---|---|
| H1 | `project/nest_pakistan/config.yaml:26` | `basin: code: IRB` | set `IRBP` for IRBP runs (or the CLI `--basin IRBP` override) |
| H2 | `project/nest_pakistan/config.yaml:38, 119` | `NEST_IRB/...` workbook and report `output_dir` | add `NEST_IRBP/` output dir so IRB and IRBP reports don't overwrite each other |
| H3 | `model/water/data/crops/common.py:93` | `DEFAULT_BASIN_CODE = "IRB"` fallback (only when the context is not a basin code) | none; OK |
| H4 | `model/water/utils.py:68` | `BASIN_CODES = ("IRB", "IRBP")` | none; OK |
| H5 | `project/nest_pakistan/basin_data.py:190-199` | `LEGACY_IRB` PID file names | none; add the missing storage/monthly items (already listed at 151-164) |
| H6 | `model/water/data/storage.py:142, 226-228` | S1/S2 above | see S2 |
| H7 | `model/water/data/pre_processing/build_monthly_data_IRB.py:61, 173, 177` | S3 | see S3 |
| H8 | `model/water/data/pre_processing/build_provincial_nodes_IRB.py:986-990` | reads `basin_links_IRB.csv` + CROSSWALK to map transmission | replace the transmission section with the OSM-on-v1.1 recompute (section 4.2) |
| H9 | `model/water/data/pre_processing/build_*_IRB.py` (crop_data :86/216-229, crop_food_demand :66-84, fertilizer_weights :79-177, pop_gdp_group :103-198, irrigation_demand_growth :69-71, spam2020 :80/233, irrigation_demand_lgrip30 :103/168, basin_links :79-150) | PID `CROSSWALK` + hard-coded `*_IRB.csv` outputs | build scripts are IRB-specific by design; IRBP needs `--code` + v1.1 crosswalk inputs (other agents' specs) |
| H10 | `model/water/data/demands.py:200` | `demands/harmonized/<regions>/` directory (only `IRB/` exists) | demand agent creates `harmonized/IRBP/` |
| H11 | `model/water/data/water_for_ppl.py:53`, `model/water/build.py:188-189` | C1 | see C1 |
| H12 | `model/water/data/water_for_ppl.py:74`, `water_supply.py:163, 225` | C2 | see C2 |
| H13 | `model/water/data/network.py:149` | `basin_links_{regions}.csv` | none; OK |
| H14 | `project/nest_pakistan/monthly_data.py:15, 94` | imports `build_monthly_data_IRB`, expects `storage_monthly_<code>` | OK once S3 is fixed |

## 7. Checks and benchmarks

* **Totals:** sum over IRBP Pakistani nodes of dam capacity inside the old footprint = IRB Pakistani total:
  26 368.3 Mm3 (2020), 55 168.3 Mm3 (2030), exact by construction (point assignment). Children of each parent
  sum to the parent exactly (e.g. PAK_8 children 13 940 in 2020; 25 440 in 2030 = 13 940 + 800 HZ + 10 700 GB).
* IRBP 2020 total = 26 368 + Hub 857 + Mirani ~370 (+ Gomal Zam ~1 406 if U1 = update): ~27.6-29.0 km3 gross.
* National benchmark: WAPDA live storage ~13.7 MAF (~16.9 km3) for Tarbela + Mangla + Chashma. Gross against
  live explains most of the gap; report both.
* **Foreign rows** identical to IRB after the PID -> BCU rename (AFG_2 625; IND_2 285/985; IND_3 3 670;
  IND_4 18 279.3).
* **Multiplier sanity:** Tarbela rule-curve annual mean 0.950 against multiplier 0.8065; Mangla 0.880 against
  0.613. Both rule-curve values are artefacts (section 2). The observed 2017-18 Tarbela median level is
  1 437 ft, near the bottom third of the live range.
* **Evaporation:** after fix S4, Tarbela annual loss should be ~2-3 % of the volume. With the current file it
  is 0.24 %/yr (sum) or 0.02 % (mean). Treat the ev magnitude as suspect.
* **Transmission:** the method reproduces 14 of 16 IRB capacities to within 0.1 % (section 4.2). After the
  refresh, check that the sum over children pairs of each IRB parent pair is within 1 % of the IRB MW, and
  that SD_Karachi, SD_Thar and PB_SutlejPanjnadLB each get at least one >= 220 kV link.
* **Cooling:** `*_IRBP.csv` byte-identical to `*_IRB.csv`. Thermal capacity by node from the curated list
  should add up to the NEPRA/NTDC installed thermal capacity (~25-28 GW, 2023), within 5 %.

## 8. Gaps needing external data or a user decision

1. **GRanD v1.3** (free, CC-BY 4.0; globaldamwatch.org / SEDAC) to locate the residual dams: PAK_12 ~698,
   PAK_1 132, PAK_10 149 Mm3, plus the area for AV ratios (Hub, Mirani). Not on disk.
2. **U1 capacity vintage**: GRanD-v1.1 as is, or GRanD v1.3 + WAPDA (sedimented Tarbela, raised Mangla, plus
   Gomal Zam, Satpara, Darawat, Sabakzai).
3. **U2 future dams**: drop Kalabagh and Akhori (16.1 km3) from the baseline; put DB/Dasu/Mohmand on
   realistic years.
4. **U3 evaporation**: copy parent values (fast) or recompute with the hydrology grids and fix S4.
5. Rule curves: WAPDA elevation-capacity tables or IRSA daily storage, to replace the artefact (optional;
   needed only with monthly time).
6. **Refreshed OSM power lines for all of Pakistan** (Geofabrik) and the NTDC grid map / Power System
   Statistics (2023), for Thar, Karachi coast, RYK/Bahawalpur and Balochistan. HVDC Matiari-Lahore as a
   long-distance row: needs a decision on non-adjacent links in `basin_links`.
7. Curated Pakistani plant list with verified coordinates and cooling type (NEPRA State of Industry, NTDC
   PSS, GEM Global Coal/Gas trackers, PRIS for nuclear). Raptis 2016 has ~10 GW only and wrong geocodes.
8. **U4**: drop the IND-PAK and AFG-PAK (except CASA) transmission rows: yes/no.
9. **U5**: correct `mix_PAK` cooling shares (coal ot_saline ~0.38, nuclear ~0.62) in the national file:
   yes/no.
10. Nesting decisions (section 4.3) and the PAK_8_GB 456 km2 exclave fix: delineation owner.

## 9. Effort and proposed build scripts

`model/water/data/pre_processing/build_infrastructure_IRBP.py` (one script, three sub-commands, env `nest-pak`
geopandas/pyogrio, no numpy.linalg):

```
python -m message_ix_models.model.water.data.pre_processing.build_infrastructure_IRBP storage \
    --code IRBP --dams storage/dams_IRBP.csv [--grand <GRanD_dams_v1_3.shp>] \
    [--vintage grand11|wapda] [--future baseline|all] [--evap copy|grid:<csv from hydrology>]
  -> storage/dams_IRBP.csv (if built from GRanD), dam_storage_capacity_IRBP.csv,
     average_storage_multiplier_IRBP.csv, evapo_loss_reservoir_IRBP.csv
python -m ...build_infrastructure_IRBP transmission --code IRBP --osm <pakistan power lines .gpkg/.shp> \
    [--min-kv 66] [--drop-foreign] [--hvdc network/raw/hvdc_links.csv]
  -> network/raw/transmission_IRBP.csv (rows merged into basin_links_IRBP.csv by
     build_provincial_nodes_IRB.py, replacing its "longest shared border" mapping)
python -m ...build_infrastructure_IRBP cooling --code IRBP [--plants <curated plants csv>]
  -> byte copies of the 3 ppl_cooling_tech *_IRB files; optional ppl_basin_share_IRBP.csv
```
then `build_monthly_data_IRB.py --code IRBP` (after fix S3), giving `monthly/storage_monthly_IRBP.csv`.
QA: `mix-models nest-pak data --basin IRBP`, plus the checks in section 7 as asserts.

Effort:
* Storage with copy-evap and disk coordinates: 0.5 day.
* With GRanD v1.3 + WAPDA vintage: +1 day.
* Transmission recompute: 1 day (+0.5 day for the OSM refresh/HVDC).
* Cooling copies: 0.1 day; plant curation + basin share: 1-2 days.
* Code fixes S2/S3/S4/C1/C4: ~0.5 day (owner: orchestrator / code).

## 10. Contract deviations

* **Dam capacity is not split by crosswalk weights** (contract method 2). It is assigned by coordinates
  (method 1, point-in-polygon), which is the physically correct form of "recompute" for point assets and
  conserves the parent totals exactly.
* Evaporation and multiplier (intensive) **copy** the parent value to the children instead of splitting them,
  and the 9 new nodes need method 1/4. Copying is valid only because these are rates, not volumes.
* Transmission is recomputed from line geometry (method 1) rather than by keeping the IRB-row remap. Same
  algorithm and MW curve as IRB, so it reproduces IRB.
* Adding Hub, Mirani (new nodes) and, if U1 = update, Gomal Zam etc. means the IRBP Pakistani total exceeds
  IRB inside the old footprint by Gomal Zam's ~1.4 km3. That breaks the "sum = IRB Pakistani total inside the
  footprint" check by design; report the check with and without the post-2011 dams.
