# IRBP v1.1 data plan: shared harmonisation contract (all agents)

Owner: master orchestrator. Every variable agent MUST follow this. If a rule
cannot be met for your variable, say so under "Contract deviations" in your spec;
do not silently change it.

## Paths
- Package root: `C:/Users/IST/Documents/WIT-WORK/message-ix-models-IRB/message_ix_models`
- Water data: `<root>/data/water/` (IRB inputs = `*_IRB.csv`)
- Node set: `<root>/data/water/delineation/provincial_v1_1/`
  (`nodes_v1_1.csv/.gpkg`, `zones_v1_1.gpkg`, `crosswalk_old_new.csv`,
  `node_district_v1_1.csv`, `links_v1_1.csv`, `links_review_v1_1.csv`, `qa_v1_1.txt`)
- Inventory of missing inputs (start here): `provincial_v1_1/irbp_missing_inputs.md`
- IRBP definition files: `data/node/IRBP.yaml`, `data/water/delineation/basins_by_region_simpl_IRBP.csv`,
  `basins_country_IRBP.csv`, `data/water/network/basin_links_IRBP.csv`
- Build scripts: `<root>/model/water/data/pre_processing/`
- Model readers (what the model actually consumes): `<root>/model/water/data/` and
  `<root>/project/nest_pakistan/`
- Reference NEST R model: `C:/Users/IST/Documents/WIT-WORK/NEST/MESSAGEix`, CWatM: `NEST/Community_Water_Model`
- 24-node solved baseline (for benchmarks): `C:/Users/IST/Documents/WIT-WORK/model_snapshots/2026-12-02_24node_baseline/`
- Your output: `provincial_v1_1/data_plan/<NN>_<variable>.md` (the ONLY file you write)

## Phase rule
SCOPING ONLY. Do not create, modify or delete anything under `data/`, `model/` or
`project/` except your one spec file. Small read-only probes (open a raster, sum
a column, count rows) are encouraged and must go in a scratch directory under
`C:/Users/IST/AppData/Local/Temp/claude/s/629371624136/scratchpad/<variable>/`.

## Keys
- Node key in model files = `BCU_name` from `basins_by_region_simpl_IRBP.csv`
  (e.g. `132|PAKISTAN`, `2|AFGHAN_NORTH`). Human name = `BASIN` column (e.g. `PAK_1_PB`).
- Hydrology CSVs are ROW-ORDERED by `BASIN_ID` (no key column): ordering must match
  `basins_by_region_simpl_IRBP.csv` exactly.
- Foreign ids 2-11 unchanged from IRB -> copy rows. `1|AFGHAN_SOUTH` (AFG_1) is
  split into `101|AFGHAN_SOUTH` (gomal, 22 %) and `102|AFGHAN_SOUTH` (kurram, 78 %).
- Pakistani ids 121-259; never mix with old IRB Pakistani ids 12-24 or the superseded v1 ids.
- Region groups (`REGION`): unchanged, but the PAKISTAN group now means ALL of Pakistan.

## Units and conventions (keep IRB units unless you justify a change)
- Water volumes: km3/yr in annual files and MCM in monthly files: check each IRB file's
  actual unit and state it.
- ISIMIP monthly values are RATES in km3/yr: monthly volume = rate x days/365.
- Gridded aggregation: SUM over cells (never mean), with area-weighted partial cells.
- Climate scenarios: `2p6`, `7p0`, `no_climate`. Reliability: `low`/`med`/`high`.
  (Known artefact: the annual low/med/high are percentiles of the monthly rates. Flag
  it, do not fix it silently.)
- Years: same as the IRB file (5-year steps 2020..2100 unless the file says otherwise).
- Currency: as the IRB file (model_currency_year = 2010).

## Methods hierarchy for each node class
1. Recompute from the grids on the v1.1 polygons (preferred for anything physical).
2. Crosswalk split of IRB rows (area / irrigated-area / population weights): ONLY valid for
   the 30 river-basin nodes nested in an IRB parent, NOT for the 9 new nodes
   (SD_GudduSukkurLB, SD_KotriLB, SD_Thar, SD_Karachi, PB_SutlejPanjnadLB, BA_PishinLora,
   BA_KharanChagai, BA_Makran, BA_HingolHub).
3. National / provincial statistics (IRSA, WAPDA, PBS, Agri census, provincial irrigation depts).
4. Documented assumption (flagged as such, with how to test it).
Physics owner = CWatM; NEST owns decisions. Do not invent numbers: leave blank + flag.

## Mass-balance / consistency checks every spec must propose
- Sum over IRBP Pakistani nodes vs (a) the IRB Pakistani total, for the part inside the old
  footprint, and (b) the national total from statistics.
- Sum of children == parent IRB value (for crosswalk splits), within 1 %.
- Foreign rows identical to IRB (except the AFG_1 split, whose two pieces sum to AFG_1).

## Spec template (use these headings)
1. Files covered (IRB name -> IRBP name, schema: columns, keys, units, years, row order)
2. How the IRB file was built (script, raw source, known bugs)
3. Raw sources found on disk (absolute paths, resolution, years, coverage of all 51 nodes?)
4. Method per node class (foreign / AFG split / nested river-basin / 9 new nodes)
5. Dependencies on other agents' outputs (and what you provide to others)
6. Model-reader / code blockers for this variable (file:line)
7. Checks and benchmarks (numbers where you could compute them)
8. Gaps needing external data or a user decision
9. Effort estimate and proposed build script name/CLI
10. Contract deviations

---
## v2 amendments (2026-12-11, after Phase 1; these override the text above)
- **Units:** keep IRB units exactly. Monthly availability files (`*_5y_m_*`, `*_monthly_*`) are km3/yr
  RATES; `monthly/hydrology_monthly` is km3 per month. The "MCM in monthly files" line above is wrong.
- **Aggregation:** SUM applies to volumes and areas. Intensive variables (depth, yield, requirement per
  Mha, emission factor, evaporation rate) use an area- or crop-weighted MEAN.
- **Method:** all 39 Pakistani nodes are recomputed from one consistent source per variable (method 1/3).
  A crosswalk copy is allowed only for intensive anchors. Point assets (dams) are assigned by coordinates.
- **AFG_1:** split by each variable's physical key, never by the 22/78 area share; pieces sum to AFG_1.
- **Checks:** "children = parent within 1 %" is dropped. Use old-footprint parity for gridded sums (<0.5 %)
  and the national/provincial benchmarks in 07_MASTER_PLAN.md §6.
- **Single sources:** population = the demand agent's node population table; national irrigation
  targets = one config value (decision D2); canal capacities = the irrigation agent's curated CSV;
  irrigation gw spatial key = Cheema IRR_gw (tubewell weights outside its extent).
- **Coverage:** every IRBP file lists all 51 nodes (zeros where not applicable, e.g. desalination inland).
- Rulings H1-H9 in 07_MASTER_PLAN.md §2 are binding.
