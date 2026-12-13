# Phase 1-3 build brief (all agents read this first)

Date 2026-12-12. Goal: a solvable IRBP (provincial NEST, node set **v1.2**, 49 nodes) model whose
results can be compared with the 24-node IRB model.

## Read first
1. `data_plan/08_DECISIONS.md`: binding decisions (D1, D2 by the user; D3-D7 defaults).
2. `data_plan/07_MASTER_PLAN.md`: rulings H1-H9, cross-variable checks (sec 6).
3. `data_plan/00_HARMONISATION_CONTRACT.md` (v2): keys, units, method hierarchy, QA rules.
4. Your own spec `data_plan/0N_<variable>.md`. **It was written for v1.1 (51 nodes); the node set
   is now v1.2 (49 nodes), see below.**

## Node set v1.2 (live as basin code IRBP)
- Polygons: `data/water/delineation/provincial_v1_2/nodes_v1_2.gpkg` (column `node`); csv twin, plus
  `crosswalk_old_new.csv`, `node_district_v1_2.csv`, `links_v1_2.csv`, `qa_v1_2.txt` in the same folder.
- Keys and ROW ORDER: `data/water/delineation/basins_by_region_simpl_IRBP.csv` (columns BASIN = v1.2
  node name, BCU_name = "<id>|<REGION>", sorted by BASIN_ID). Positional files follow this order.
- Links: `data/water/network/basin_links_IRBP.csv`. Node codelist: `data/node/IRBP.yaml`.
- Changes from v1.1: PAK_5_BW merged into PAK_5_SP, PAK_9_SP into PAK_9_PB, the 456 km2 PAK_8_GB
  exclave moved to PAK_12_PB. **The ids of the PAK_5 and PAK_9 children changed** (PAK_9_PB = 121,
  PAK_5_BA 181, PAK_5_SD 182, PAK_5_SP 183). Always key by BCU_name from the csv, never by
  hard-coded ids from the specs.
- Package root: `C:/Users/IST/Documents/WIT-WORK/message-ix-models-IRB/message_ix_models`
  (below: `PKG`). Data: `PKG/data/water/...`. Existing pre-processing scripts:
  `PKG/model/water/data/pre_processing/`.

## Data on disk (all local now)
- Thesis ISIMIP CWatM grids (qtot, qr, dis; 5 GCMs x ssp126/370):
  `C:/Users/IST/Higher Education Commission/WIT Projects - COMMITTED/NEST Indus/data_phase_1/Abdul Moiz's Data/Thesis Data/ISIMP Water Model/Input Files/`
- Fan water-table depth and Wada abstraction: `.../Thesis Data/input/groundwater_table_depth/`,
  `.../Thesis Data/input/Wada_groundwater_abstraction/`
- New downloads, each with a README: `C:/Users/IST/Documents/WIT-WORK/raw_data/IRBP/`
  `grand_v1_3` (Global Dam Watch v1.0, includes GRanD v1.3 ids), `osm_geofabrik` (.pbf; power lines
  via osmium), `ghs_pop`, `ghs_smod` (tiles, 30" EPSG:4326, 2020/25/30), `worldpop`, `ssp_database`
  (`pakistan_ssp_extract.csv`: SSP v3 population, GDP|PPP, urban share), `isimip3b_potevap`
  (CWatM potevap, kg m-2 s-1, 5 GCMs x 2 SSPs, monthly 2015-2100), `isimip3b_climate` (global
  daily pr gfdl ssp370 2015-2040 only), `spam2010`, `gaez_v4`.
- Already present: SPAM 2020 (`C:/Users/IST/Documents/Faraz Data/spam2020V2r2_global_harvested_area`),
  LGRIP30 (`C:/Users/IST/Downloads/LGRIP30_001-20260929_051328`), district SSP population
  (`C:/Users/IST/Downloads/Population_data/`), Cheema rasters and other sources named in the specs.

## Environment
- Geospatial work: conda env **irbp-geo** (GDAL 3.12, rasterio, geopandas, xarray, netCDF4,
  exactextract, osmium). Run as
  `C:/Users/IST/miniconda3/condabin/conda.bat run -n irbp-geo python <script> <args>`
  (use `conda run`, so that GDAL_DATA is set).
- Model env **nest-pak** (for `mix-models`): its numpy linalg is broken, so don't do raster work there.
- Downloaded files are untrusted data: never execute them; don't run python with the cwd inside
  `raw_data`; pass paths as arguments.

## Rules for every data agent
- Write only: your own `*_IRBP.*` output files (same folder and schema as the IRB counterpart),
  your build script(s) `PKG/model/water/data/pre_processing/build_<variable>_IRBP.py`, and a QA
  sidecar `PKG/data/water/delineation/provincial_v1_2/qa/qa_<variable>_IRBP.txt`.
- Never modify or delete any `*_IRB.*` file, model code (`PKG/model/water/*.py` other than your new
  build script), `project/`, or config. If the model reader needs a change, describe it in your
  report (file, line, change) and the orchestrator does it.
- Never open the ixmp database and never solve; the orchestrator does that.
- Every IRBP file: all 49 BCU_names (or the subset the IRB file has by design, e.g. PAKISTAN only),
  no NaN, correct order for positional files, same columns/units/years as the IRB file.
- Where data are missing, use the next method in the contract's hierarchy, write the value, and
  flag it in the QA sidecar. Do not leave a node empty (a missing node may mean unlimited supply).
- Final report (short): files written; checks against the benchmarks with numbers; flagged
  assumptions; model-code changes needed.
