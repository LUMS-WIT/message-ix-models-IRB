"""
solar_calibration.py
====================
Calibrate solar PV (utility + rooftop) in a MESSAGEix-Pakistan scenario.

THREE DISTINCT CONCEPTS handled here
--------------------------------------
1. historical_new_capacity (GW/yr per vintage)
   The installed base at the first model year. Adjust the 2020 vintage
   to hit a target total capacity in 2025. Single most important number
   for calibration -- everything else follows from it.

2. bound_new_capacity_up (GW/yr per period)
   INSTALLATION RATE ceiling: how much new capacity can physically be
   built in a single 5-year window, limited by supply chains, grid
   infrastructure, installer workforce. Applies separately to UT and RT
   since they have different supply chains and connection routes.
   This governs the pace of growth, not the ultimate ceiling.

3. bound_total_capacity_up (GW total stock)
   TECHNICAL POTENTIAL ceiling: the absolute maximum cumulative installed
   capacity the solar resource can support in Pakistan. Comes from land
   area surveys, irradiation maps, rooftop area assessments. This is the
   right place to encode resource potential -- NOT bound_new_capacity_up.
   Applies to both UT and RT; the split between them is what the model
   optimises within the total potential envelope.

growth_new_capacity_up (fraction per year)
   Controls how fast new additions can grow period-over-period. Works
   together with bound_new_capacity_up: growth governs the ramp-up
   trajectory, the ceiling prevents unbounded compounding.

Usage
-----------------
    from solar_calibration import calibrate_solar_workflow

    # 1. Inspect everything first -- nothing written
    calibrate_solar_workflow(scenario, target_total_gw=27.3)

    # 2. Commit when satisfied
    calibrate_solar_workflow(scenario, target_total_gw=27.3, dry_run=False)

    # 3. Sensitivity scenario -- one number changes everything
    calibrate_solar_workflow(scenario, target_total_gw=20.0, dry_run=False)

    # 4. Growth sensitivity exploration (no writes)
    from solar_calibration import explore_growth_scenarios
    explore_growth_scenarios(scenario, target_gw=27.3, scenarios={...})
"""

import pandas as pd

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _duration_map(scenario):
    """year -> duration_period (years)."""
    dp = scenario.par("duration_period")
    ycol = "year" if "year" in dp.columns else "year_all"
    return {int(r[ycol]): float(r["value"]) for _, r in dp.iterrows()}


def _first_model_year(scenario):
    """Detect first model year from cat_year or scenario attribute."""
    try:
        cy = scenario.set("cat_year", {"type_year": "firstmodelyear"})
        if not cy.empty:
            return int(cy["year_all"].iloc[0])
    except Exception:
        pass
    try:
        return int(scenario.firstmodelyear)
    except Exception:
        pass
    return sorted(int(y) for y in scenario.set("year"))[0]


def _alive_cap_at_year(scenario, node, tech, check_year, dur_map):
    """Total CAP from historical vintages alive at check_year, with detail."""
    hnc = scenario.par(
        "historical_new_capacity", {"node_loc": node, "technology": tech}
    )
    tl = scenario.par("technical_lifetime", {"node_loc": node, "technology": tech})
    total = 0.0
    rows = []
    for _, h in hnc.iterrows():
        vtg = int(h["year_vtg"])
        lr = tl[tl["year_vtg"] == vtg]
        if lr.empty:
            lifetime, alive, contrib = None, False, 0.0
        else:
            lifetime = float(lr["value"].iloc[0])
            alive = vtg + lifetime > check_year
            contrib = float(h["value"]) * dur_map.get(vtg, 5.0) if alive else 0.0
        total += contrib
        rows.append(
            {
                "vintage": vtg,
                "hnc_GW_per_yr": round(float(h["value"]), 6),
                "duration_yr": dur_map.get(vtg, 5.0),
                "lifetime_yr": lifetime,
                "expires_at": (vtg + lifetime) if lifetime else None,
                "alive": alive,
                "CAP_GW": round(contrib, 4),
            }
        )
    detail = pd.DataFrame(rows).sort_values("vintage").reset_index(drop=True)
    return total, detail


def _check_btc_lo_conflicts(scenario, node, techs, first_year, dur_map, verbose):
    """Find bound_total_capacity_lo entries that are structurally infeasible
    at the first model year (must be removed) or suspicious at later years."""
    to_remove_list, warnings = [], []
    btc = scenario.par("bound_total_capacity_lo", {"node_loc": node})
    if btc.empty:
        return pd.DataFrame(), []
    btc = btc[btc["technology"].isin(techs)]

    # First model year: always infeasible, flag for removal
    first_yr_rows = btc[btc["year_act"] == first_year]
    if not first_yr_rows.empty:
        if verbose:
            print(
                f"\n[CLEANUP] {len(first_yr_rows)} bound_total_capacity_lo "
                f"rows at first model year ({first_year}) -- structurally "
                "infeasible, will be removed:"
            )
            print(
                first_yr_rows[["technology", "year_act", "value"]].to_string(
                    index=False
                )
            )
        to_remove_list.append(first_yr_rows)

    # Later years: warn if lower bound exceeds historical stock
    # (gap must come from CAP_NEW -- may be fine but worth flagging)
    later = btc[btc["year_act"] > first_year]
    for (tech,), grp in later.groupby(["technology"]):
        hnc = scenario.par(
            "historical_new_capacity", {"node_loc": node, "technology": tech}
        )
        tl = scenario.par("technical_lifetime", {"node_loc": node, "technology": tech})
        for _, row in grp.iterrows():
            yr = int(row["year_act"])
            req = float(row["value"])
            alive = sum(
                float(h["value"]) * dur_map.get(int(h["year_vtg"]), 5.0)
                for _, h in hnc.iterrows()
                if int(h["year_vtg"]) <= yr
                and not tl[tl["year_vtg"] == int(h["year_vtg"])].empty
                and int(h["year_vtg"])
                + float(tl[tl["year_vtg"] == int(h["year_vtg"])]["value"].iloc[0])
                > yr
            )
            if req > alive * 1.05:
                warnings.append(
                    f"  [{tech} @ {yr}] lo={req:.2f} GW, "
                    f"historical alive={alive:.2f} GW, "
                    f"gap={req - alive:.2f} GW must come from CAP_NEW"
                )

    to_remove = (
        pd.concat(to_remove_list, ignore_index=True)
        if to_remove_list
        else pd.DataFrame()
    )
    return to_remove, warnings


# ---------------------------------------------------------------------------
# Growth scenario projection
# ---------------------------------------------------------------------------


def _project_trajectory(base_rate, growth_by_period, dur_map, lifetime_yr, years):
    """Project max CAP_NEW and alive CAP under a growth schedule."""
    years = sorted(years)
    last_g, growth_lookup = 0.0, {}
    for yr in years:
        if yr in growth_by_period:
            last_g = growth_by_period[yr]
        growth_lookup[yr] = last_g

    cap_new, prev_rate, prev_yr = {}, base_rate, years[0]
    cap_new[years[0]] = base_rate
    for yr in years[1:]:
        g = growth_lookup[yr]
        dur = dur_map.get(prev_yr, 5.0)
        prev_rate = prev_rate * (1 + g) ** dur
        cap_new[yr] = prev_rate
        prev_yr = yr

    rows = []
    for yr in years:
        alive = sum(
            v * dur_map.get(vtg, 5.0)
            for vtg, v in cap_new.items()
            if vtg <= yr and vtg + lifetime_yr > yr
        )
        rows.append(
            {
                "year": yr,
                "growth_%_per_yr": round(growth_lookup[yr] * 100, 1),
                "max_cap_new_GW_yr": round(cap_new[yr], 3),
                "max_alive_cap_GW": round(alive, 3),
            }
        )
    return pd.DataFrame(rows)


def explore_growth_scenarios(
    scenario,
    scenarios,
    node="R12_PAK",
    techs=None,
    lifetime_yr=30,
    target_gw=None,
):
    """Compare CAP trajectories under different growth_new_capacity_up schedules.

    Parameters
    ----------
    scenario : message_ix.Scenario
    scenarios : dict  {label: {year_vtg: annual_growth_rate}}
        e.g. {"moderate": {2025: 0.10, 2035: 0.07, 2055: 0.03}}
    techs : list or None
        Technologies to project. Defaults to both UT and RT solar.
    lifetime_yr : float
    target_gw : float or None
        Reference total (UT+RT) shown as a gap column.

    Returns
    -------
    dict of {label: pd.DataFrame}
    """
    if techs is None:
        techs = ["solar_pv_ppl", "solar_pv_rt_ppl"]

    first_year = _first_model_year(scenario)
    dur_map = _duration_map(scenario)
    model_years = sorted(int(y) for y in scenario.set("year") if int(y) >= first_year)

    results = {}
    for tech in techs:
        # Base rate: bound_new_capacity_up at first_year, else latest hnc
        bnc = scenario.par(
            "bound_new_capacity_up", {"node_loc": node, "technology": tech}
        )
        bnc_first = bnc[bnc["year_vtg"] == first_year]
        if not bnc_first.empty:
            base_rate = float(bnc_first["value"].iloc[0])
        else:
            hnc = scenario.par(
                "historical_new_capacity", {"node_loc": node, "technology": tech}
            )
            base_rate = (
                float(hnc.sort_values("year_vtg")["value"].iloc[-1])
                if not hnc.empty
                else 1.0
            )

        print(f"\n{'=' * 65}")
        print(f"Growth scenarios: {tech} @ {node}")
        print(f"Base CAP_NEW at {first_year}: {base_rate:.4f} GW/yr")
        if target_gw:
            print(f"Reference target (total UT+RT): {target_gw} GW")
        print(f"{'=' * 65}")

        tech_results = {}
        for label, growth_by_period in scenarios.items():
            traj = _project_trajectory(
                base_rate, growth_by_period, dur_map, lifetime_yr, model_years
            )
            if target_gw:
                # Show gap relative to each tech's share (half of total if equal split)
                traj["gap_vs_half_target"] = (
                    traj["max_alive_cap_GW"] - target_gw / 2
                ).round(2)
            print(f"\n--- {label} ---")
            print(traj.to_string(index=False))
            tech_results[label] = traj

        results[tech] = tech_results
    return results


# ---------------------------------------------------------------------------
# Setters for growth and capacity bounds -- apply to both techs consistently
# ---------------------------------------------------------------------------


def set_solar_growth(
    scenario,
    growth_by_period,
    node="R12_PAK",
    techs=None,
    dry_run=True,
):
    """Write growth_new_capacity_up for solar technologies.

    Applies the same schedule to all techs in `techs` (default: both UT
    and RT). If you want different rates per tech, call separately with
    tech-specific dicts.
    """
    if techs is None:
        techs = ["solar_pv_ppl", "solar_pv_rt_ppl"]

    rows = [
        {
            "node_loc": node,
            "technology": tech,
            "year_vtg": yr,
            "value": rate,
            "unit": "-",
        }
        for tech in techs
        for yr, rate in growth_by_period.items()
    ]
    df = pd.DataFrame(rows)
    print(f"growth_new_capacity_up ({', '.join(techs)}):")
    print(df.to_string(index=False))
    if dry_run:
        print("\nDRY RUN -- re-call with dry_run=False to commit.\n")
        return df
    with scenario.transact(f"set growth_new_capacity_up solar: {growth_by_period}"):
        scenario.add_par("growth_new_capacity_up", df)
    print("Written.\n")
    return df


def set_solar_installation_ceiling(
    scenario,
    ceiling_by_year,
    node="R12_PAK",
    techs=None,
    ut_rt_split=None,
    dry_run=True,
):
    """Write bound_new_capacity_up (installation rate ceiling per period).

    This is the supply-chain / grid-absorption constraint -- how much new
    solar can physically be BUILT in a single 5-year window. Separate from
    technical potential (use set_solar_technical_potential for that).

    Parameters
    ----------
    ceiling_by_year : dict {year_vtg: GW/yr}
        Total installation ceiling across UT+RT for each period.
    ut_rt_split : float or None
        Fraction of ceiling allocated to RT (default: 0.5 = equal split).
        UT gets (1 - ut_rt_split). Set to None to apply ceiling to each
        tech independently (i.e. ceiling is per-tech, not total).
    techs : list or None
        If ut_rt_split is None, applies ceiling to these techs directly.
    """
    if techs is None:
        techs = ["solar_pv_ppl", "solar_pv_rt_ppl"]

    rows = []
    for yr, total_cap in ceiling_by_year.items():
        if ut_rt_split is not None:
            rt_cap = total_cap * ut_rt_split
            ut_cap = total_cap * (1 - ut_rt_split)
            rows.append(
                {
                    "node_loc": node,
                    "technology": "solar_pv_rt_ppl",
                    "year_vtg": yr,
                    "value": rt_cap,
                    "unit": "GW",
                }
            )
            rows.append(
                {
                    "node_loc": node,
                    "technology": "solar_pv_ppl",
                    "year_vtg": yr,
                    "value": ut_cap,
                    "unit": "GW",
                }
            )
        else:
            for tech in techs:
                rows.append(
                    {
                        "node_loc": node,
                        "technology": tech,
                        "year_vtg": yr,
                        "value": total_cap,
                        "unit": "GW",
                    }
                )

    df = (
        pd.DataFrame(rows)
        .sort_values(["technology", "year_vtg"])
        .reset_index(drop=True)
    )
    print("bound_new_capacity_up (installation rate ceiling):")
    print(df.to_string(index=False))
    if dry_run:
        print("\nDRY RUN -- re-call with dry_run=False to commit.\n")
        return df
    with scenario.transact("set bound_new_capacity_up solar installation ceiling"):
        scenario.add_par("bound_new_capacity_up", df)
    print("Written.\n")
    return df


def set_solar_technical_potential(
    scenario,
    total_potential_gw,
    node="R12_PAK",
    rt_share=0.3,
    techs=None,
    dry_run=True,
):
    """Write bound_total_capacity_up (technical resource potential).

    This is the ABSOLUTE MAXIMUM cumulative installed stock -- the hard
    resource ceiling coming from land area, irradiation surveys, and
    rooftop area assessments. Applied to all future model years.

    Pakistan reference figures (NREL / IRENA):
      Total technical solar potential : ~2,900 GW
      Rooftop specifically            : ~100-300 GW (urban roof area surveys)
      Practically developable by 2070 : scenario-dependent, 200-500 GW

    Parameters
    ----------
    total_potential_gw : float
        Total solar technical potential (UT + RT combined) in GW.
    rt_share : float, default 0.3
        Share allocated to rooftop. RT is more constrained by roof area;
        UT is constrained by land + grid. 30% RT is conservative;
        50% RT reflects strong distributed energy policy.
    """
    if techs is None:
        techs = ["solar_pv_ppl", "solar_pv_rt_ppl"]

    first_year = _first_model_year(scenario)
    model_years = sorted(int(y) for y in scenario.set("year") if int(y) >= first_year)

    rt_pot = total_potential_gw * rt_share
    ut_pot = total_potential_gw * (1 - rt_share)

    rows = []
    for yr in model_years:
        rows.append(
            {
                "node_loc": node,
                "technology": "solar_pv_rt_ppl",
                "year_act": yr,
                "value": rt_pot,
                "unit": "GW",
            }
        )
        rows.append(
            {
                "node_loc": node,
                "technology": "solar_pv_ppl",
                "year_act": yr,
                "value": ut_pot,
                "unit": "GW",
            }
        )

    df = (
        pd.DataFrame(rows)
        .sort_values(["technology", "year_act"])
        .reset_index(drop=True)
    )
    print("bound_total_capacity_up (technical potential):")
    print(
        f"  Total: {total_potential_gw} GW  |  "
        f"RT ({rt_share:.0%}): {rt_pot} GW  |  "
        f"UT ({1 - rt_share:.0%}): {ut_pot} GW"
    )
    print(df.to_string(index=False))
    if dry_run:
        print("\nDRY RUN -- re-call with dry_run=False to commit.\n")
        return df
    with scenario.transact(
        f"set bound_total_capacity_up solar potential={total_potential_gw}GW"
    ):
        scenario.add_par("bound_total_capacity_up", df)
    print("Written.\n")
    return df


# ---------------------------------------------------------------------------
# 2025 installed base calibration
# ---------------------------------------------------------------------------


def calibrate_solar_2025(
    scenario,
    target_total_gw,
    rt_share=0.5,
    node="R12_PAK",
    ut_tech="solar_pv_ppl",
    rt_tech="solar_pv_rt_ppl",
    adjustment_vintage=2020,
    dry_run=True,
    verbose=True,
):
    """Calibrate the 2025 installed solar base and remove infeasible bounds."""
    sep = "=" * 65
    first_year = _first_model_year(scenario)
    dur_map = _duration_map(scenario)
    dur_adj = dur_map.get(adjustment_vintage, 5.0)
    target_rt = target_total_gw * rt_share
    target_ut = target_total_gw * (1.0 - rt_share)

    if verbose:
        print(sep)
        print("SOLAR 2025 INSTALLED BASE CALIBRATION")
        print(sep)
        print(f"  Target total       : {target_total_gw:.2f} GW")
        print(f"  RT ({rt_share:.0%})            : {target_rt:.2f} GW")
        print(f"  UT ({1 - rt_share:.0%})            : {target_ut:.2f} GW")
        print(f"  Adjustment vintage : {adjustment_vintage}")
        print(f"  First model year   : {first_year}")
        print(f"  Dry run            : {dry_run}\n")

    current_rt, detail_rt = _alive_cap_at_year(
        scenario, node, rt_tech, first_year, dur_map
    )
    current_ut, detail_ut = _alive_cap_at_year(
        scenario, node, ut_tech, first_year, dur_map
    )

    if verbose:
        print(f"[AUDIT] Current alive capacity at {first_year}:")
        print(f"  {rt_tech:<30}: {current_rt:.3f} GW")
        print(f"  {ut_tech:<30}: {current_ut:.3f} GW")
        print(
            f"  {'Total':<30}: {current_rt + current_ut:.3f} GW  "
            f"(target: {target_total_gw:.3f} GW)\n"
        )
        print(f"[AUDIT] RT vintage breakdown:\n{detail_rt.to_string(index=False)}\n")
        print(f"[AUDIT] UT vintage breakdown:\n{detail_ut.to_string(index=False)}\n")

    pre_adj_rt = detail_rt[detail_rt["vintage"] < adjustment_vintage]["CAP_GW"].sum()
    pre_adj_ut = detail_ut[detail_ut["vintage"] < adjustment_vintage]["CAP_GW"].sum()

    new_hnc_rt = (target_rt - pre_adj_rt) / dur_adj
    new_hnc_ut = (target_ut - pre_adj_ut) / dur_adj

    if verbose:
        print(
            f"[ADJUST] Vintages < {adjustment_vintage}: "
            f"RT={pre_adj_rt:.3f} GW, UT={pre_adj_ut:.3f} GW"
        )
        print(
            f"[ADJUST] Required HNC at {adjustment_vintage} vintage "
            f"(÷ duration {dur_adj:.0f}y):"
        )
        print(
            f"  RT: {new_hnc_rt:.4f} GW/yr  "
            f"→ CAP contribution: {new_hnc_rt * dur_adj:.3f} GW"
        )
        print(
            f"  UT: {new_hnc_ut:.4f} GW/yr  "
            f"→ CAP contribution: {new_hnc_ut * dur_adj:.3f} GW"
        )
        print(
            f"  Projected total: {pre_adj_rt + new_hnc_rt * dur_adj + pre_adj_ut + new_hnc_ut * dur_adj:.3f} GW\n"
        )

    if new_hnc_rt < 0 or new_hnc_ut < 0:
        print(
            "WARNING: pre-adjustment vintages already exceed target. "
            "Reduce earlier historical_new_capacity or lower target."
        )

    # Check bound_total_capacity_lo conflicts
    to_remove, btc_warnings = _check_btc_lo_conflicts(
        scenario, node, [ut_tech, rt_tech], first_year, dur_map, verbose
    )
    if btc_warnings:
        print(
            "\n[INFO] Later-year bound_total_capacity_lo entries where "
            "historical cap < required (gap must come from CAP_NEW):"
        )
        for w in btc_warnings:
            print(w)
        print()

    # Reconciliation
    if verbose:
        print(sep)
        print("RECONCILIATION")
        print(sep)
        for tech, hnc, target, pre in [
            (rt_tech, new_hnc_rt, target_rt, pre_adj_rt),
            (ut_tech, new_hnc_ut, target_ut, pre_adj_ut),
        ]:
            proj = pre + hnc * dur_adj
            print(
                f"  {tech}: {pre:.3f} + {hnc:.4f}×{dur_adj:.0f} = "
                f"{proj:.3f} GW  (target {target:.3f}, diff {proj - target:+.4f})"
            )
        print()

    if dry_run:
        print(sep)
        print("DRY RUN -- re-call with dry_run=False to commit.")
        print(sep)
        return

    # Write everything in one transaction
    df_hnc = pd.DataFrame(
        [
            {
                "node_loc": node,
                "technology": rt_tech,
                "year_vtg": adjustment_vintage,
                "value": new_hnc_rt,
                "unit": "GW",
            },
            {
                "node_loc": node,
                "technology": ut_tech,
                "year_vtg": adjustment_vintage,
                "value": new_hnc_ut,
                "unit": "GW",
            },
        ]
    )
    with scenario.transact(
        f"solar_calibration: target={target_total_gw}GW "
        f"rt_share={rt_share} vintage={adjustment_vintage}"
    ):
        scenario.add_par("historical_new_capacity", df_hnc)
        if not to_remove.empty:
            scenario.remove_par("bound_total_capacity_lo", to_remove)

    print(sep)
    print("COMMITTED")
    print(f"  historical_new_capacity written for {rt_tech} and {ut_tech}.")
    if not to_remove.empty:
        print(
            f"  Removed {len(to_remove)} infeasible bound_total_capacity_lo "
            f"rows at {first_year}."
        )
    print(sep)


# ---------------------------------------------------------------------------
# Master workflow -- single entry point
# ---------------------------------------------------------------------------


def calibrate_solar_workflow(
    scenario,
    # --- Installed base ---
    target_total_gw,
    rt_share=0.5,
    adjustment_vintage=2020,
    # --- Installation rate ceiling (bound_new_capacity_up) ---
    installation_ceiling=None,
    ceiling_rt_share=0.5,
    # --- Technical potential (bound_total_capacity_up) ---
    technical_potential_gw=None,
    potential_rt_share=0.3,
    # --- Growth schedule (growth_new_capacity_up) ---
    growth_by_period=None,
    # --- Common ---
    node="R12_PAK",
    ut_tech="solar_pv_ppl",
    rt_tech="solar_pv_rt_ppl",
    dry_run=True,
    verbose=True,
):
    """Single-function workflow: calibrate installed base + all solar bounds.

    Call with dry_run=True first to inspect, then dry_run=False to commit.
    Only the parameters you provide are written -- omit any to leave the
    corresponding scenario parameter untouched.

    Parameters
    ----------
    target_total_gw : float
        Total (UT+RT) installed solar at 2025 in GW. Required.
    rt_share : float, default 0.5
        RT fraction of target_total_gw for the installed base.
    adjustment_vintage : int, default 2020
        Vintage year adjusted to hit target_total_gw.
    installation_ceiling : dict or None
        {year_vtg: GW/yr} for bound_new_capacity_up (total UT+RT).
        Split by ceiling_rt_share. Omit to leave existing values.
        Example: {2030: 8, 2035: 12, 2040: 16, 2045: 16, 2050: 16}
    ceiling_rt_share : float, default 0.5
        RT fraction of each installation ceiling value.
    technical_potential_gw : float or None
        Total solar resource potential in GW for bound_total_capacity_up.
        Omit to leave existing values.
        Pakistan reference: NREL estimate ~2,900 GW total.
    potential_rt_share : float, default 0.3
        RT fraction of technical_potential_gw.
    growth_by_period : dict or None
        {year_vtg: annual_growth_rate} for growth_new_capacity_up.
        Applied to both UT and RT. Omit to leave existing values.
        Example: {2025: 0.10, 2030: 0.08, 2035: 0.07, 2045: 0.05}
    dry_run : bool, default True
    verbose : bool, default True
    """
    sep = "=" * 65
    print(sep)
    print("SOLAR CALIBRATION WORKFLOW")
    print(f"Mode: {'DRY RUN (nothing written)' if dry_run else 'COMMIT'}")
    print(sep + "\n")

    # Step 1: Installed base
    print("STEP 1: Installed base (historical_new_capacity)")
    print("-" * 50)
    calibrate_solar_2025(
        scenario,
        target_total_gw=target_total_gw,
        rt_share=rt_share,
        node=node,
        ut_tech=ut_tech,
        rt_tech=rt_tech,
        adjustment_vintage=adjustment_vintage,
        dry_run=dry_run,
        verbose=verbose,
    )

    # Step 2: Growth schedule
    if growth_by_period is not None:
        print("\nSTEP 2: Growth schedule (growth_new_capacity_up)")
        print("-" * 50)
        set_solar_growth(
            scenario,
            growth_by_period=growth_by_period,
            node=node,
            techs=[ut_tech, rt_tech],
            dry_run=dry_run,
        )
    else:
        print("\nSTEP 2: growth_new_capacity_up -- skipped (not provided)\n")

    # Step 3: Installation rate ceiling
    if installation_ceiling is not None:
        print("STEP 3: Installation rate ceiling (bound_new_capacity_up)")
        print("-" * 50)
        set_solar_installation_ceiling(
            scenario,
            ceiling_by_year=installation_ceiling,
            node=node,
            ut_rt_split=ceiling_rt_share,
            dry_run=dry_run,
        )
    else:
        print("STEP 3: bound_new_capacity_up -- skipped (not provided)\n")

    # Step 4: Technical potential
    if technical_potential_gw is not None:
        print("STEP 4: Technical potential (bound_total_capacity_up)")
        print("-" * 50)
        set_solar_technical_potential(
            scenario,
            total_potential_gw=technical_potential_gw,
            node=node,
            rt_share=potential_rt_share,
            dry_run=dry_run,
        )
    else:
        print("STEP 4: bound_total_capacity_up -- skipped (not provided)\n")

    print(sep)
    print(
        f"Workflow complete. {'Nothing written (dry run).' if dry_run else 'All changes committed.'}"
    )
    if dry_run:
        print("Re-call with dry_run=False to commit.")
    else:
        print("Next: rerun bound consistency checker, then solve.")
    print(sep)
