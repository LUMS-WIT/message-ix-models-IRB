# UPDATE 2026-12-13 ~15:40 (session closed by the user)

- 03:00 IRBP run failed: INFEASIBLE at B254|PAKISTAN (SD_Karachi) 2070. Surface-water extraction
  had a growth limit but no historical activity. Fixed in water_supply.py (historical activity
  from historical_new_cap_gw_sw_km3_year_<code>.csv, spread over context.time).
- Code checklist below: verified, all OK. One fix added: merge_links_IRBP.py now turns gravity
  canals into canal_feeder (20 rows changed in basin_links_IRBP.csv; Karachi KB feeder + Hub canal stay pumped).
- Hydrology is on --reliability irb (qa_hydrology_IRBP.txt). Monthly data re-run: no change
  (backup in model_snapshots/2026-12-13_irbp_monthly_before_rebuild/). `nest-pak data --basin IRBP`: 0 MISSING.
- pytest tests/model/water: 73 passed / 0 failed in 11 files; NOT run yet: test_irrigation_tech,
  test_land, test_network, test_rainfed, test_water_data, test_water_for_ppl, test_water_supply,
  test_build, test_report, test_utils (use the env's python directly, -o addopts="").
- IRBP solve: NOT DONE. Two attempts (12:36, 13:12) were stopped by Claude Code for low memory
  while still building the model. Logs: NEST-Pakistan/NEST_IRBP/reports/run_LTS_nexus_IRBP_2026-12-13*.log.
  Run it in a normal terminal (not a Claude background job), with Chrome etc. closed:
    conda activate nest-pak
    mix-models nest-pak --set basin.code=IRBP --set nexus.context.crop_demand_enabled=true run -s LTS_nexus_IRBP
  Then: mix-models nest-pak compare -s LTS_nexus_crop2 -s LTS_nexus_crop3 -s LTS_nexus_IRBP
- At 15:36 another Claude session (VS Code) started build_hydrology_IRBP.py --reliability irb; check its
  outcome before solving.

# RESUME HERE (paused 2026-12-12 22:50 by the user: credits)

## Done
- Gate 0: D1 + D2 decided (08_DECISIONS.md). D3-D7 = defaults, not yet confirmed by the user.
- Node set v1.2 (49 nodes) is live as IRBP; build_provincial_nodes_IRB.py defaults to v1_2.
- All IRBP data files are built by the 6 data agents + groundwater. QA reports are in
  data/water/delineation/provincial_v1_2/qa/qa_*_IRBP.txt.
- Canal capacities and transmission rows are merged into network/basin_links_IRBP.csv
  (model/water/data/pre_processing/merge_links_IRBP.py; re-run it after any node rebuild).
- Env irbp-geo (GDAL etc.) works; run it with `conda run -n irbp-geo`.

## Interrupted (verify first)
- The code-fix agent was STOPPED before it sent its final report. Its code changes are in the
  working tree (uncommitted; 42 files differ from HEAD). The pre-fix code backup is in
  WIT-WORK/model_snapshots/2026-12-12_code_before_fixes/ and the IRB data backup in
  model_snapshots/2026-12-12_irb_data_before_fixes/.
  Check each item against the git diff / backup:
  - Section 4 bug table of 07_MASTER_PLAN.md (rural demand, gw/sw hist cap, desal unlimited,
    storage.py:200 evaporation sum, canal electricity + double canal loss, land_limit.py:63
    context, cooling pakistan->R12_PAK, crop multiplier warning, positional joins).
  - IRB hard-codes removed (basin code is a config switch).
  - Items added later: irrigation_floor_target keyed by basin (IRBP sw 116734 / gw 55000);
    per-node gw-share relation hist_irr_gw_withdrawal_<node> (on for IRBP); fossil_gw_limit_<code>
    loader; storage.py:226 Tarbela=222 / Mangla=132 for IRBP; build_monthly_data_IRB.py must
    NOT overwrite monthly/storage_monthly_IRBP.csv; water_for_ppl.py:53 country file per code;
    cooling return flows by ppl_basin_share_<code>; dis_5y optional in basin_data.py:58;
    build_irrigation_demand_growth --code; IRB gw depth file rebuilt with the correct method
    (exactextract, it was ~3x shallow).
  - Run pytest (env nest-pak) on tests/model/water.
- IRB re-solve LTS_nexus_crop3: a first solve finished (report in
  NEST-Pakistan/NEST_IRB/reports/LTS_nexus_crop3/, 22:14). A second rebuild (with the gw depth
  fix) was killed during the build. **Delete or overwrite the partial crop3 version before
  re-running.** DB backup taken before crop3: model_snapshots/2026-12-12_localdb_before_crop3/.
  If the HSQLDB fails to open, restore that backup.

## Next steps
1. Verify the code items above (finish any that are missing), then re-solve IRB:
   `mix-models nest-pak --set nexus.context.crop_demand_enabled=true run -s LTS_nexus_crop3`
2. IRBP inputs: build the monthly data (`build_monthly_data_IRB.py --code IRBP` or `mix-models nest-pak
   --set basin.code=IRBP monthly-data`), then `mix-models nest-pak data --basin IRBP` (0 MISSING).
3. Main IRBP run with the OLD reliability method, for comparability: rebuild the hydrology with
   `build_hydrology_IRBP.py --reliability irb` first, then
   `mix-models nest-pak --set basin.code=IRBP --set nexus.context.crop_demand_enabled=true run -s LTS_nexus_IRBP`
4. `mix-models nest-pak compare -s LTS_nexus_crop2 -s LTS_nexus_crop3 -s LTS_nexus_IRBP`
5. Optional sensitivity: `--reliability annual` -> LTS_nexus_IRBP_rel.

## Open questions for the user
- Confirm the D3-D7 defaults; BA_HingolHub + BA_Makran in the fossil allowance; urban = SMOD 30 only;
  is the desal bound on intake or product; non-IBIS sw added on top of IRSA.
- Field return flow to groundwater (~23 km3/yr "fossil" in Punjab/Sindh is a model-structure
  artefact); not implemented.
