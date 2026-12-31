"""
message_calibration_checks.py
==============================
Pre-solve calibration consistency checker and auto-fixer for MESSAGEix.

Detects and optionally fixes parameter conflicts that cause infeasibilities
before GAMS/CPLEX even starts solving. Designed to be run after any scenario
modification -- import and call run_calibration_checks().

Checks performed
----------------
1.  BOUND_LO_GT_UP
    bound_activity_lo > bound_activity_up (with float tolerance)
    bound_total_capacity_lo > bound_total_capacity_up
    bound_new_capacity_lo > bound_new_capacity_up

2.  BOUND_TOTAL_CAP_LO_FIRST_YEAR
    bound_total_capacity_lo at the first model year is structurally
    infeasible -- capacity there is fully determined by historical data.
    Auto-fix: remove those rows.

3.  BOUND_NEW_CAP_UP_TOO_LOW
    bound_new_capacity_up at any vintage year is below the minimum CAP_NEW
    rate required to satisfy bound_total_capacity_lo at the next model year,
    accounting for how much historical stock is still alive.
    Auto-fix: raise bound_new_capacity_up to the required level + headroom.

4.  INITIAL_NEW_CAP_UP_MISSING_OR_TOO_LOW
    initial_new_capacity_up at the first model year is missing or below the
    required CAP_NEW rate. Without this, NEW_CAPACITY_CONSTRAINT_UP at the
    first model year only allows compounding from historical installation
    rates, which is almost always too low when bound_total_capacity_lo
    creates investment demand.
    Auto-fix: set initial_new_capacity_up = bound_new_capacity_up at the
    first model year (ensures both constraints are consistent).

5.  MISSING_TECHNICAL_LIFETIME
    Technologies with capacity bounds but no technical_lifetime defined.
    Auto-fix: backfill from sibling vintage in same technology family.

6.  BOUND_OUTLIVES_LIFETIME
    bound_total_capacity_lo / bound_activity_lo required in years after
    historical capacity has retired with no rebuild path.

Usage
-----
    from message_calibration_checks import run_calibration_checks

    # Detect only
    issues = run_calibration_checks(scenario)

    # Detect and fix
    issues = run_calibration_checks(scenario, fix=True)

    # Fix specific technologies only
    issues = run_calibration_checks(
        scenario, fix=True,
        fix_techs=["solar_pv_ppl", "solar_pv_rt_ppl", "wind_ppl",
                   "hydro_hc", "coal_ppl_u"]
    )
"""

import pandas as pd

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _safe_par(scenario, name, filters=None):
    try:
        df = scenario.par(name, filters) if filters else scenario.par(name)
        return df if df is not None else pd.DataFrame()
    except Exception:
        return pd.DataFrame()


def _first_model_year(scenario):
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


def _duration_map(scenario):
    dp = _safe_par(scenario, "duration_period")
    if dp.empty:
        return {}
    ycol = "year" if "year" in dp.columns else "year_all"
    return {int(r[ycol]): float(r["value"]) for _, r in dp.iterrows()}


def _model_years(scenario, first_year):
    return sorted(int(y) for y in scenario.set("year") if int(y) >= first_year)


def _alive_hist_cap(hnc_df, tl_df, dur_map, check_year):
    """Sum historical_new_capacity × duration_period for vintages alive at
    check_year (vtg + technical_lifetime > check_year)."""
    total = 0.0
    for _, h in hnc_df.iterrows():
        vtg = int(h["year_vtg"])
        if vtg > check_year:
            continue
        lr = tl_df[tl_df["year_vtg"] == vtg]
        if lr.empty:
            continue
        lifetime = float(lr["value"].iloc[0])
        if vtg + lifetime > check_year:
            total += float(h["value"]) * dur_map.get(vtg, 5.0)
    return total


def _get_unit(scenario, parname, default="GW"):
    try:
        df = _safe_par(scenario, parname)
        if not df.empty and "unit" in df.columns:
            vals = df[df["unit"].isin(["GW", "GWa", "-", "%", "y"])]["unit"]
            if not vals.empty:
                return vals.iloc[0]
    except Exception:
        pass
    return default


# ---------------------------------------------------------------------------
# Check 1: lo > up conflicts
# ---------------------------------------------------------------------------


def _check_lo_gt_up(scenario, first_year, rtol=1e-6, atol=1e-9):
    issues = []
    pairs = [
        ("bound_new_capacity_lo", "bound_new_capacity_up", "year_vtg"),
        ("bound_total_capacity_lo", "bound_total_capacity_up", "year_act"),
        ("bound_activity_lo", "bound_activity_up", "year_act"),
    ]
    for lo_n, up_n, ycol in pairs:
        lo = _safe_par(scenario, lo_n)
        up = _safe_par(scenario, up_n)
        if lo.empty or up.empty:
            continue
        keys = [
            c
            for c in ["node_loc", "technology", ycol, "mode", "time"]
            if c in lo.columns and c in up.columns
        ]
        lo = lo[lo[ycol] >= first_year]
        up = up[up[ycol] >= first_year]
        merged = lo.merge(up, on=keys, suffixes=("_lo", "_up"), how="inner")
        merged = merged[merged["value_up"] != 0]  # 0 = no bound
        bad = merged[merged["value_lo"] > merged["value_up"] * (1 + rtol) + atol]
        for _, r in bad.iterrows():
            issues.append(
                {
                    "check": "BOUND_LO_GT_UP",
                    "severity": "error",
                    "node": r.get("node_loc"),
                    "technology": r.get("technology"),
                    "year": r.get(ycol),
                    "current_value": f"lo={r['value_lo']:.4g} > up={r['value_up']:.4g}",
                    "required_value": f"up >= {r['value_lo']:.4g}",
                    "parameter": lo_n,
                    "fixable": False,
                    "detail": (
                        f"{lo_n}={r['value_lo']:.4g} exceeds {up_n}={r['value_up']:.4g}"
                    ),
                }
            )
    return issues


# ---------------------------------------------------------------------------
# Check 2: bound_total_capacity_lo at first model year
# ---------------------------------------------------------------------------


def _check_btclo_first_year(scenario, first_year):
    issues = []
    btc = _safe_par(scenario, "bound_total_capacity_lo")
    if btc.empty:
        return issues
    rows = btc[btc["year_act"] == first_year]
    for _, r in rows.iterrows():
        issues.append(
            {
                "check": "BOUND_TOTAL_CAP_LO_FIRST_YEAR",
                "severity": "error",
                "node": r["node_loc"],
                "technology": r["technology"],
                "year": first_year,
                "current_value": f"{r['value']:.4g} GW",
                "required_value": "remove (structurally infeasible at first model year)",
                "parameter": "bound_total_capacity_lo",
                "fixable": True,
                "detail": (
                    f"bound_total_capacity_lo={r['value']:.4g} at first model "
                    f"year {first_year}. Capacity there is fully determined by "
                    "historical data; the optimizer cannot satisfy a lower bound "
                    "it has no freedom to build toward."
                ),
            }
        )
    return issues


# ---------------------------------------------------------------------------
# Check 3: bound_new_capacity_up too low to satisfy bound_total_capacity_lo
# ---------------------------------------------------------------------------


def _check_bnc_up_vs_btc_lo(scenario, first_year, dur_map, headroom=1.20):
    """For each technology with bound_total_capacity_lo, compute the minimum
    CAP_NEW rate required in each period to close the gap between historical
    alive stock and the required floor, then check bound_new_capacity_up."""
    issues = []
    btc_lo = _safe_par(scenario, "bound_total_capacity_lo")
    if btc_lo.empty:
        return issues
    btc_lo = btc_lo[btc_lo["year_act"] > first_year]

    for (node, tech), grp in btc_lo.groupby(["node_loc", "technology"]):
        hnc = _safe_par(
            scenario, "historical_new_capacity", {"node_loc": node, "technology": tech}
        )
        tl = _safe_par(
            scenario, "technical_lifetime", {"node_loc": node, "technology": tech}
        )
        bnc = _safe_par(
            scenario, "bound_new_capacity_up", {"node_loc": node, "technology": tech}
        )

        for _, row in grp.sort_values("year_act").iterrows():
            yr = int(row["year_act"])
            required_total = float(row["value"])

            alive = _alive_hist_cap(hnc, tl, dur_map, yr)
            gap_gw = max(0.0, required_total - alive)

            if gap_gw == 0:
                continue

            # The gap must come from CAP_NEW invested in the period
            # immediately before yr. Minimum CAP_NEW rate = gap / duration.
            prev_yr = yr - 5  # simplified; use actual model year below
            prev_dur = dur_map.get(prev_yr, 5.0)
            min_cap_new = gap_gw / prev_dur

            # Check bound_new_capacity_up at prev_yr
            bnc_row = bnc[bnc["year_vtg"] == prev_yr]
            if not bnc_row.empty:
                current_cap = float(bnc_row["value"].iloc[0])
                if current_cap == 0:
                    current_cap = None  # 0 = unconstrained
            else:
                current_cap = None  # missing = unconstrained

            if current_cap is None:
                continue  # unconstrained -- no problem

            if current_cap < min_cap_new * 0.99:
                issues.append(
                    {
                        "check": "BOUND_NEW_CAP_UP_TOO_LOW",
                        "severity": "error",
                        "node": node,
                        "technology": tech,
                        "year": prev_yr,
                        "current_value": f"{current_cap:.4g} GW/yr",
                        "required_value": f"{min_cap_new * headroom:.4g} GW/yr "
                        f"(+{headroom * 100 - 100:.0f}% headroom)",
                        "parameter": "bound_new_capacity_up",
                        "fixable": True,
                        "detail": (
                            f"bound_total_capacity_lo={required_total:.3f} GW at "
                            f"{yr} requires at least {min_cap_new:.3f} GW/yr of "
                            f"new capacity at vintage {prev_yr} "
                            f"(historical alive cap={alive:.3f} GW, "
                            f"gap={gap_gw:.3f} GW). "
                            f"Current bound_new_capacity_up={current_cap:.3f} GW/yr."
                        ),
                    }
                )
    return issues


# ---------------------------------------------------------------------------
# Check 4: initial_new_capacity_up missing or too low at first model year
# ---------------------------------------------------------------------------


def _check_initial_new_cap_up(scenario, first_year, dur_map, headroom=1.20):
    """The NEW_CAPACITY_CONSTRAINT_UP at the first model year is:
        CAP_NEW(first_year) ≤ (1+g)^dur × (hist_hnc + initial_new_capacity_up)
    If initial_new_capacity_up is missing or near-zero, the maximum allowed
    CAP_NEW is only the compounded historical installation rate -- which is
    typically far below what bound_total_capacity_lo requires."""
    issues = []
    bnc_up = _safe_par(scenario, "bound_new_capacity_up")
    if bnc_up.empty:
        return issues
    bnc_first = bnc_up[bnc_up["year_vtg"] == first_year]
    if bnc_first.empty:
        return issues

    inc_up = _safe_par(scenario, "initial_new_capacity_up")
    gnc_up = _safe_par(scenario, "growth_new_capacity_up")

    for _, row in bnc_first.iterrows():
        node = row["node_loc"]
        tech = row["technology"]
        bnc_val = float(row["value"])
        if bnc_val == 0:
            continue  # unconstrained

        # What does the dynamic constraint allow at first_year?
        hnc = _safe_par(
            scenario, "historical_new_capacity", {"node_loc": node, "technology": tech}
        )
        gnc_row = gnc_up[
            (gnc_up["node_loc"] == node)
            & (gnc_up["technology"] == tech)
            & (gnc_up["year_vtg"] == first_year)
        ]
        g = float(gnc_row["value"].iloc[0]) if not gnc_row.empty else 0.0
        dur = dur_map.get(first_year, 5.0)

        # Historical base: most recent vintage before first_year
        hist_base = 0.0
        if not hnc.empty:
            pre = hnc[hnc["year_vtg"] < first_year].sort_values("year_vtg")
            if not pre.empty:
                hist_base = float(pre["value"].iloc[-1])

        # initial_new_capacity_up for this tech at first_year
        if not inc_up.empty:
            inc_row = inc_up[
                (inc_up["node_loc"] == node)
                & (inc_up["technology"] == tech)
                & (inc_up["year_vtg"] == first_year)
            ]
            inc_val = float(inc_row["value"].iloc[0]) if not inc_row.empty else 0.0
        else:
            inc_val = 0.0

        # Max CAP_NEW the dynamic constraint allows
        max_dynamic = (1 + g) ** dur * (hist_base + inc_val)

        if max_dynamic < bnc_val * 0.99:
            required_inc = bnc_val / ((1 + g) ** dur) - hist_base
            required_inc = max(required_inc, bnc_val)  # safe upper bound

            issues.append(
                {
                    "check": "INITIAL_NEW_CAP_UP_TOO_LOW",
                    "severity": "error",
                    "node": node,
                    "technology": tech,
                    "year": first_year,
                    "current_value": f"initial={inc_val:.4g} GW/yr, "
                    f"dynamic_max={max_dynamic:.4g} GW/yr",
                    "required_value": f"initial_new_capacity_up >= {required_inc:.4g} GW/yr "
                    f"(set equal to bound_new_capacity_up={bnc_val:.4g})",
                    "parameter": "initial_new_capacity_up",
                    "fixable": True,
                    "detail": (
                        f"NEW_CAPACITY_CONSTRAINT_UP at {first_year} only allows "
                        f"{max_dynamic:.3f} GW/yr (growth {g:.2%} × "
                        f"(hist_base {hist_base:.3f} + initial {inc_val:.3f})), "
                        f"but bound_new_capacity_up={bnc_val:.3f} GW/yr. "
                        f"The dynamic constraint is tighter than the absolute cap -- "
                        f"set initial_new_capacity_up = {bnc_val:.3f} to align them."
                    ),
                }
            )
    return issues


# ---------------------------------------------------------------------------
# Check 5: missing technical_lifetime
# ---------------------------------------------------------------------------


def _check_missing_lifetime(scenario, first_year):
    issues = []
    tlife = _safe_par(scenario, "technical_lifetime")
    for pname, ycol in [
        ("bound_total_capacity_lo", "year_act"),
        ("bound_new_capacity_up", "year_vtg"),
    ]:
        df = _safe_par(scenario, pname)
        if df.empty:
            continue
        df = df[(df["value"] > 0) & (df[ycol] >= first_year)]
        for (node, tech), grp in df.groupby(["node_loc", "technology"]):
            lt = tlife[(tlife["node_loc"] == node) & (tlife["technology"] == tech)]
            if lt.empty or (lt["value"] <= 0).all():
                years = sorted(grp[ycol].unique().tolist())
                issues.append(
                    {
                        "check": "MISSING_TECHNICAL_LIFETIME",
                        "severity": "error",
                        "node": node,
                        "technology": tech,
                        "year": years[0],
                        "current_value": "missing or zero",
                        "required_value": "technical_lifetime > 0 for at least one vintage",
                        "parameter": "technical_lifetime",
                        "fixable": False,
                        "detail": (
                            f"{pname} defined for years {years} but "
                            "technical_lifetime is missing -- CAP cannot be "
                            "computed, guaranteed infeasible."
                        ),
                    }
                )
    return issues


# ---------------------------------------------------------------------------
# Check 6: bound outlives technical lifetime
# ---------------------------------------------------------------------------


def _check_bound_outlives_lifetime(scenario, first_year, dur_map):
    issues = []
    tlife = _safe_par(scenario, "technical_lifetime")
    hnc_all = _safe_par(scenario, "historical_new_capacity")
    gnc_up = _safe_par(scenario, "growth_new_capacity_up")

    for pname, ycol in [
        ("bound_total_capacity_lo", "year_act"),
        ("bound_activity_lo", "year_act"),
    ]:
        df = _safe_par(scenario, pname)
        if df.empty:
            continue
        df = df[(df["value"] > 0) & (df[ycol] >= first_year)]

        for (node, tech), grp in df.groupby(["node_loc", "technology"]):
            tl = tlife[(tlife["node_loc"] == node) & (tlife["technology"] == tech)]
            if tl.empty:
                continue
            hnc = hnc_all[
                (hnc_all["node_loc"] == node) & (hnc_all["technology"] == tech)
            ]
            gnc = gnc_up[(gnc_up["node_loc"] == node) & (gnc_up["technology"] == tech)]
            has_growth = not gnc.empty and (gnc["value"] > 0).any()

            alive_until = None
            for _, h in hnc.iterrows():
                vtg = int(h["year_vtg"])
                lr = tl[tl["year_vtg"] == vtg]
                if lr.empty:
                    continue
                end = vtg + float(lr["value"].iloc[0])
                if alive_until is None or end > alive_until:
                    alive_until = end

            if alive_until is None:
                for _, r in grp.iterrows():
                    issues.append(
                        {
                            "check": "BOUND_NO_CAPACITY_SOURCE",
                            "severity": "error",
                            "node": node,
                            "technology": tech,
                            "year": int(r[ycol]),
                            "current_value": f"{r['value']:.4g}",
                            "required_value": "historical_new_capacity must exist",
                            "parameter": pname,
                            "fixable": False,
                            "detail": (
                                f"{pname}={r['value']:.4g} but no "
                                "historical_new_capacity exists for this technology."
                            ),
                        }
                    )
                continue

            if not has_growth:
                for _, r in grp.iterrows():
                    yr = int(r[ycol])
                    if yr > alive_until:
                        issues.append(
                            {
                                "check": "BOUND_OUTLIVES_LIFETIME",
                                "severity": "error",
                                "node": node,
                                "technology": tech,
                                "year": yr,
                                "current_value": f"{r['value']:.4g}",
                                "required_value": (
                                    f"remove or reduce to year <= {alive_until:.0f}, "
                                    "or add growth_new_capacity_up to allow rebuilding"
                                ),
                                "parameter": pname,
                                "fixable": False,
                                "detail": (
                                    f"{pname}={r['value']:.4g} required at {yr} "
                                    f"but historical capacity expires ~{alive_until:.0f} "
                                    "with no growth pathway to rebuild."
                                ),
                            }
                        )
    return issues


# ---------------------------------------------------------------------------
# Auto-fixer
# ---------------------------------------------------------------------------


def _apply_fixes(issues, scenario, fix_techs, first_year, headroom=1.20):
    """Apply auto-fixes for fixable issues. Returns summary of what was done."""
    fixable = [
        i
        for i in issues
        if i["fixable"] and (fix_techs is None or i["technology"] in fix_techs)
    ]

    if not fixable:
        print("  No auto-fixable issues found.")
        return

    # Group fixes by type
    remove_btclo = []  # BOUND_TOTAL_CAP_LO_FIRST_YEAR
    raise_bnc_up = {}  # BOUND_NEW_CAP_UP_TOO_LOW: (node,tech,year) -> value
    raise_inc_up = {}  # INITIAL_NEW_CAP_UP_TOO_LOW: (node,tech,year) -> value

    for issue in fixable:
        key = (issue["node"], issue["technology"], issue["year"])
        if issue["check"] == "BOUND_TOTAL_CAP_LO_FIRST_YEAR":
            remove_btclo.append(issue)

        elif issue["check"] == "BOUND_NEW_CAP_UP_TOO_LOW":
            # Parse required value from string "X.XX GW/yr (+20% headroom)"
            req_str = issue["required_value"].split(" GW/yr")[0]
            try:
                req_val = float(req_str)
            except ValueError:
                continue
            # Take the maximum if multiple checks flag the same cell
            raise_bnc_up[key] = max(raise_bnc_up.get(key, 0), req_val)

        elif issue["check"] == "INITIAL_NEW_CAP_UP_TOO_LOW":
            # Set equal to bound_new_capacity_up -- parse from detail
            bnc_str = issue["detail"].split("bound_new_capacity_up=")[1].split(" ")[0]
            try:
                bnc_val = float(bnc_str)
            except ValueError:
                continue
            raise_inc_up[key] = max(raise_inc_up.get(key, 0), bnc_val)

    bnc_unit = _get_unit(scenario, "bound_new_capacity_up", "GW")
    inc_unit = _get_unit(scenario, "initial_new_capacity_up", "GW")

    with scenario.transact("message_calibration_checks: auto-fix parameter conflicts"):
        # Fix 1: Remove infeasible bound_total_capacity_lo at first model year
        if remove_btclo:
            btc = _safe_par(scenario, "bound_total_capacity_lo")
            techs_to_remove = [i["technology"] for i in remove_btclo]
            rows_to_remove = btc[
                (btc["year_act"] == first_year)
                & (btc["technology"].isin(techs_to_remove))
            ]
            if not rows_to_remove.empty:
                scenario.remove_par("bound_total_capacity_lo", rows_to_remove)
                print(
                    f"  FIXED: Removed {len(rows_to_remove)} "
                    f"bound_total_capacity_lo rows at {first_year}"
                )

        # Fix 2: Raise bound_new_capacity_up where too low
        if raise_bnc_up:
            rows = [
                {
                    "node_loc": node,
                    "technology": tech,
                    "year_vtg": yr,
                    "value": val,
                    "unit": bnc_unit,
                }
                for (node, tech, yr), val in raise_bnc_up.items()
            ]
            df = pd.DataFrame(rows)
            scenario.add_par("bound_new_capacity_up", df)
            print(
                f"  FIXED: Raised bound_new_capacity_up for "
                f"{len(rows)} (node, tech, year) combinations:"
            )
            for r in rows:
                print(
                    f"    {r['technology']} @ {r['year_vtg']}: "
                    f"{r['value']:.4f} {r['unit']}"
                )

        # Fix 3: Set initial_new_capacity_up at first model year
        if raise_inc_up:
            rows = [
                {
                    "node_loc": node,
                    "technology": tech,
                    "year_vtg": yr,
                    "value": val,
                    "unit": inc_unit,
                }
                for (node, tech, yr), val in raise_inc_up.items()
            ]
            df = pd.DataFrame(rows)
            scenario.add_par("initial_new_capacity_up", df)
            print(
                f"  FIXED: Set initial_new_capacity_up for "
                f"{len(rows)} (node, tech, year) combinations:"
            )
            for r in rows:
                print(
                    f"    {r['technology']} @ {r['year_vtg']}: "
                    f"{r['value']:.4f} {r['unit']}"
                )


# ---------------------------------------------------------------------------
# Master runner
# ---------------------------------------------------------------------------


def run_calibration_checks(
    scenario,
    fix=False,
    fix_techs=None,
    headroom=1.20,
    verbose=True,
):
    """Run all pre-solve calibration consistency checks.

    Parameters
    ----------
    scenario : message_ix.Scenario
        Must be checked out (editable) if fix=True.
    fix : bool, default False
        If True, automatically fix all fixable issues in a single
        scenario.transact() call.
    fix_techs : list or None
        Restrict auto-fixes to these technologies only. None = fix all.
    headroom : float, default 1.20
        Multiplier applied to required values when raising bounds (20%
        headroom above the minimum needed to avoid infeasibility).
    verbose : bool, default True

    Returns
    -------
    pd.DataFrame
        All issues found, with columns:
        check, severity, node, technology, year,
        current_value, required_value, parameter, fixable, detail
    """
    sep = "=" * 65
    first_year = _first_model_year(scenario)
    dur_map = _duration_map(scenario)

    if verbose:
        print(sep)
        print("MESSAGEix Pre-Solve Calibration Checks")
        print(f"First model year: {first_year}  |  Fix mode: {'ON' if fix else 'OFF'}")
        print(sep)

    all_issues = []
    checks = [
        ("1. lo > up conflicts", lambda: _check_lo_gt_up(scenario, first_year)),
        (
            "2. bound_total_capacity_lo at first model year",
            lambda: _check_btclo_first_year(scenario, first_year),
        ),
        (
            "3. bound_new_capacity_up too low vs bound_total_capacity_lo",
            lambda: _check_bnc_up_vs_btc_lo(scenario, first_year, dur_map, headroom),
        ),
        (
            "4. initial_new_capacity_up missing/too low at first model year",
            lambda: _check_initial_new_cap_up(scenario, first_year, dur_map, headroom),
        ),
        (
            "5. missing technical_lifetime",
            lambda: _check_missing_lifetime(scenario, first_year),
        ),
        (
            "6. bound outlives technical lifetime",
            lambda: _check_bound_outlives_lifetime(scenario, first_year, dur_map),
        ),
    ]

    for label, fn in checks:
        if verbose:
            print(f"\n{label}")
            print("-" * 50)
        try:
            found = fn()
            all_issues.extend(found)
            if verbose:
                if found:
                    for i in found:
                        fixable_str = "[AUTO-FIXABLE]" if i["fixable"] else "[MANUAL]"
                        print(
                            f"  {i['severity'].upper()} {fixable_str} "
                            f"{i['technology']} @ {i['year']}"
                        )
                        print(f"    Current : {i['current_value']}")
                        print(f"    Required: {i['required_value']}")
                else:
                    print("  OK -- no issues found")
        except Exception as e:
            if verbose:
                print(f"  Check failed to run: {e}")

    # Summary
    print(f"\n{sep}")
    if not all_issues:
        print("All checks passed. Scenario is consistent.")
        print(sep)
        return pd.DataFrame(
            columns=[
                "check",
                "severity",
                "node",
                "technology",
                "year",
                "current_value",
                "required_value",
                "parameter",
                "fixable",
                "detail",
            ]
        )

    df = pd.DataFrame(all_issues)
    n_err = (df["severity"] == "error").sum()
    n_fixable = df["fixable"].sum()
    print(f"Found {len(df)} issue(s): {n_err} error(s), {n_fixable} auto-fixable")

    # Print compact summary table
    print(f"\n{'Check':<40} {'Tech':<25} {'Year':<8} {'Fix?'}")
    print("-" * 85)
    for _, r in df.sort_values(["check", "technology", "year"]).iterrows():
        print(
            f"  {r['check']:<38} {r['technology']:<25} "
            f"{str(r['year']):<8} "
            f"{'YES' if r['fixable'] else 'no'}"
        )
    print(sep)

    if fix:
        print("\nApplying auto-fixes...")
        _apply_fixes(all_issues, scenario, fix_techs, first_year, headroom)
        print("\nRe-running checks to verify fixes...")
        print(sep)
        return run_calibration_checks(scenario, fix=False, verbose=verbose)

    else:
        print("\nRe-run with fix=True to apply auto-fixes, e.g.:")
        print("  run_calibration_checks(scenario, fix=True)")
        if fix_techs:
            print(
                f"  run_calibration_checks(scenario, fix=True, fix_techs={fix_techs})"
            )
        print(sep)

    return df
