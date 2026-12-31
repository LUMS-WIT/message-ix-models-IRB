# IRBP decisions (Gate 0)

Status 2026-12-12. These are binding for every Phase 1-4 build. The node set is now **v1.2**
(`delineation/provincial_v1_2/`), written live as basin code IRBP by
`build_provincial_nodes_IRB.py` (default version v1_2). The previous live v1.1 IRBP files are
backed up in `WIT-WORK/model_snapshots/2026-12-12_irbp_v1_1_live/`.

## Decided by the user (2026-12-12)

**D1 Node set v1.2: accepted as recommended.**
- Merges: PAK_5_BW -> PAK_5_SP, PAK_9_SP -> PAK_9_PB. The 456 km2 PAK_8_GB exclave at
  Attock/Ghazi-Barotha -> PAK_12_PB. PAK_12_HZ is kept.
- River DOWN overrides: PAK_8_GB -> PAK_8_HZ, PAK_8_KP -> PAK_8_HZ, PAK_8_HZ -> PAK_12_KP (Tarbela
  is the outlet of the PAK_8 chain), PAK_3_PB -> PAK_3_SP -> PAK_10_SP, PAK_10_SP -> PAK_5_SP,
  PAK_9_PB -> PAK_3_SP, BA_PishinLora -> BA_KharanChagai (Pishin Lora -> Hamun-i-Lora).
- Canals: the Nara tail is routed SD_GudduSukkurLB -> SD_Thar (no longer from PAK_5_SD).
  Rohri + Nara tail commands: SD_GudduSukkurLB -> SD_KotriLB. Panjnad + Abbasia:
  PAK_10_SP -> PB_SutlejPanjnadLB. Indian exports: `interbasin_canal` sink from 9|INDIA_EAST,
  8 600 MCM/yr, approximate and not forced.
- Result: 49 nodes (37 PAKISTAN, 12 transboundary). **IRBP ids changed for the PAK_5 and PAK_9
  children**, so v1.1-keyed files must not be reused. Side effect: with the exclave in
  PAK_12_PB, PAK_7_KP (Kabul) now drains to PAK_12_PB (the Attock confluence).

**D2 Irrigation targets: accepted as recommended.**
- Pakistan only. sw = IRSA canal-head withdrawals, 10-year mean (one number in `config.yaml`);
  gw = 50-60 km3 national (use 55 as the central value unless the statistics give better).
- Cheema `IRR_sw` / `IRR_gw` rasters are the spatial key only (ruling H1).
- **The gw share is enforced per node.**
- Fossil-gw nodes (BA_PishinLora, BA_KharanChagai, SD_Karachi) get a **per-node depletion
  allowance**, not the municipal-exempt rule.

## Defaults applied so that the model can run (not yet confirmed by the user)

These are the plan's recommendations. Each one is a single switch in config so it can be
changed later.
- D3: true ensemble quantiles; gfdl-esm4 only for the first build; `dis` dropped from the build
  (routed flows for validation only); no e-flow on canal-fed, city or closed nodes.
- D4: food demand option A; fodder later; land rule as in spec 03.
- D5: municipal 84 l/person/day (current value, comparable with IRB); population = district sum
  rescaled to the national file; foreign nodes rebuilt; desalination bound 0.16 km3 (current);
  manufacturing allocated by urban population.
- D6: Kalabagh and Akhori out of the 2030 baseline, Gomal Zam in; evaporation aggregation fixed;
  drop 12 India + 2 of 3 Afghanistan transmission rows (keep CASA-1000); thermal-share table for
  plants.
- D7: the bug fixes are applied to IRB too; IRB is re-solved as `LTS_nexus_crop3`. The
  2026-12-02 snapshot (`LTS_nexus_crop2`) stays as the old baseline.

## Decided with the supervisor (2026-12-18)

The defaults above were reviewed one by one. Decisions, and what they change:

- **D3a** availability: percentiles of annual totals (already the IRBP default).
- **D3b** climate: modular switch, single GCM (default gfdl-esm4 for the IRB comparison), ensemble mean, driest or wettest; driest/wettest chosen on basin-total runoff over a fixed window per RCP; one GCM drives flow, recharge, crop water and evaporation.
- **D3c** delta: switch none / historical / eflow. Baseline = historical flow below Kotri as a soft minimum with lower priority than the irrigation floor (shortfall reported); eflow as a scenario.
- **D4a** food demand: option A; FABLE link later. **D4b** fodder: later, with the FABLE link.
- **D5a** domestic water: 160 l/person/day now; separate urban/rural values once sourced. Add a Karachi tanker technology.
- **D5b** desalination: decided by the model; technical limit only, coastal nodes only, growth limit.
- **D5c** population: district data scaled to the national SSP total. Check `nexus.ssp` (SSP1 in config) against the SSP2 files.
- **D6a** dams: baseline = existing + under construction (Diamer-Bhasha, Dasu, Mohmand = "Munda Dam" in dams_IRBP.csv, from 2030). Kalabagh and Akhori as storage-option scenarios. Use live storage consistently.
- **D6b** evaporation: aggregation fix kept; recompute from climate data and real reservoir areas.
- **D6c** transmission: only real lines (CASA-1000).
- **D7** IRB fixes: confirmed; `LTS_nexus_crop3` is "IRB (revised)".
- **D8 (new)** time resolution: modular year / season / month; seasonal primary, monthly built and tested; energy model stays annual.
- **D9 (new)** policy switches: Water Apportionment Accord, Indus Waters Treaty, delta flow, dams.

Follow-up projects are listed in NEST-Pakistan `NEST_IRBP/docs/IRBP_MODEL_GUIDE.md`, section 7.
