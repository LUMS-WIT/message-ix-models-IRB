import warnings

import pandas as pd

from message_ix_models.util.compat.message_data.get_historical_years import (
    main as get_historical_years,
)
from message_ix_models.util.compat.message_data.get_optimization_years import (
    main as get_optimization_years,
)

warnings.simplefilter(action="ignore", category=FutureWarning)

#  Define Parameters to be updated
par_list = [
    "capacity_factor",
    "growth_activity_lo",
    "growth_new_capacity_up",
    "initial_activity_lo",
    "initial_new_capacity_up",
    "inv_cost",
    "fix_cost",
    "technical_lifetime",
    "relation_total_capacity",
    "soft_new_capacity_up",
    "abs_cost_new_capacity_soft_up",
    "bound_new_capacity_up",
    "bound_new_capacity_lo",
    "bound_activity_lo",
    "bound_activity_up",
    "input",
    "output",
    "historical_new_capacity",
    "historical_activity",
    "bound_total_capacity_lo",
    # "level_cost_new_capacity_soft_up",
    # "relation_activity",
    # "var_cost",
    # "initial_activity_up",
    # "growth_activity_up",
]

# Define mapping from Utility Solar PV to Rooftop Solar PV
mapping_names = {
    "solar_pv_ppl": "solar_pv_rt_ppl",
    "solar_res1": "solar_res_RT1",
    "solar_res2": "solar_res_RT2",
    "solar_res3": "solar_res_RT3",
    "solar_res4": "solar_res_RT4",
    "solar_res5": "solar_res_RT5",
    "solar_res6": "solar_res_RT6",
    "solar_res7": "solar_res_RT7",
    "solar_res8": "solar_res_RT8",
    "solar_res_hist_2000": "solar_res_rt_hist_2000",
    "solar_res_hist_2005": "solar_res_rt_hist_2005",
    "solar_res_hist_2010": "solar_res_rt_hist_2010",
    "solar_res_hist_2015": "solar_res_rt_hist_2015",
    "solar_res_hist_2020": "solar_res_rt_hist_2020",
    "solar_res_hist_2025": "solar_res_rt_hist_2025",
}

# Define rooftop historical technology and MPEN
rt_hist_tecs = [
    "solar_pv_rt_ppl",
    "solar_res_rt_hist_2000",
    "solar_res_rt_hist_2005",
    "solar_res_rt_hist_2010",
    "solar_res_rt_hist_2015",
    "solar_res_rt_hist_2020",
    "solar_res_rt_hist_2025",
]

# Define rooftop solar bins
rt_bins = [
    "solar_res_RT1",
    "solar_res_RT2",
    "solar_res_RT3",
    "solar_res_RT4",
    "solar_res_RT5",
    "solar_res_RT6",
    "solar_res_RT7",
    "solar_res_RT8",
]

# Define utility historical technology and MPEN
ut_hist_tecs = [
    "solar_pv_ppl",
    "solar_res_hist_2000",
    "solar_res_hist_2005",
    "solar_res_hist_2010",
    "solar_res_hist_2015",
    "solar_res_hist_2020",
    "solar_res_hist_2025",
]

# Define utility solar bins
ut_bins = [
    "solar_res1",
    "solar_res2",
    "solar_res3",
    "solar_res4",
    "solar_res5",
    "solar_res6",
    "solar_res7",
    "solar_res8",
]


def _backfill_missing_technical_lifetime(
    scen,
    tech_family,
    verbose=False,
):

    tlife = scen.par(
        "technical_lifetime",
        {
            "technology": tech_family,
        },
    )

    if tlife.empty:
        raise ValueError(
            "Cannot backfill technical_lifetime: "
            "no sibling technology contains a "
            "technical_lifetime."
        )

    present = set(tlife["technology"].astype(str))

    missing = [t for t in tech_family if t not in present]

    if not missing:
        return

    # ------------------------------------------------------------
    # Find a complete sibling technology.
    # ------------------------------------------------------------

    counts = tlife.groupby("technology").size().sort_values(ascending=False)

    reference_tech = counts.index[0]

    reference = tlife[tlife["technology"] == reference_tech].copy()

    if verbose:
        print(f"Using {reference_tech} as technical_lifetime template.")

    # ------------------------------------------------------------
    # Copy ALL lifetime rows, not just one row.
    # ------------------------------------------------------------

    for technology in missing:
        new_df = reference.copy()

        new_df["technology"] = technology

        if verbose:
            print(f"Backfilling technical_lifetime: {reference_tech} -> {technology}")

        scen.add_par(
            "technical_lifetime",
            new_df,
        )


def _get_param_unit(scen, parname, default):
    """Get the unit already used by a MESSAGEix parameter."""
    try:
        df = scen.par(parname)

        if not df.empty and "unit" in df.columns:
            return str(df["unit"].iloc[0])

    except Exception:
        pass

    return default


def _infer_mode_time(
    scen,
    parname,
    reference_techs,
    default_mode="M1",
    default_time="year",
):
    """Infer mode/time convention from existing MESSAGEix rows."""

    try:
        df = scen.par(
            parname,
            {"technology": reference_techs},
        )

        if not df.empty and "mode" in df.columns and "time" in df.columns:
            return (
                df["mode"].mode().iloc[0],
                df["time"].mode().iloc[0],
            )

    except Exception:
        pass

    return default_mode, default_time


def _get_excel_value(
    data,
    *,
    year,
    node,
    technology,
    parameter,
    ssp="all",
    default=None,
):
    """
    Safely retrieve one calibration value.

    Returns `default` if no matching row exists.
    Raises an informative error if multiple rows exist.
    """

    mask = (
        (data["time"] == year)
        & (data["node_loc"] == node)
        & (data["technology"] == technology)
        & (data["SSP"] == ssp)
    )

    matches = data.loc[mask, parameter]

    if matches.empty:
        return default

    if len(matches) > 1:
        raise ValueError(
            f"Multiple calibration rows found:\n"
            f"year={year}, node={node}, "
            f"technology={technology}, "
            f"parameter={parameter}, SSP={ssp}"
        )

    value = matches.iloc[0]

    if pd.isna(value):
        return default

    return float(value)


def _unique_years(*year_lists):
    """Return sorted unique years from several year lists."""
    return sorted({int(y) for years in year_lists for y in years if y is not None})


def update_calibration(
    scen,
    nodes,
    path_data_RT,
    ssp,
    verbose,
    s_n,
    m_t,
    h_y,
    f_y,
    h_t,
    h_b,
):

    with scen.transact("update RT calibration"):
        # ============================================================
        # LOAD CALIBRATION DATA
        # ============================================================

        data = pd.read_excel(
            path_data_RT,
            sheet_name=s_n,
        )

        data.columns = [str(c).strip() for c in data.columns]

        required_columns = {
            "time",
            "node_loc",
            "technology",
            "SSP",
        }

        missing_columns = required_columns - set(data.columns)

        if missing_columns:
            raise ValueError(
                f"{s_n}: missing required columns: {sorted(missing_columns)}"
            )

        # ------------------------------------------------------------
        # Normalize key columns
        # ------------------------------------------------------------

        data["time"] = pd.to_numeric(
            data["time"],
            errors="coerce",
        )

        data["node_loc"] = data["node_loc"].astype(str).str.strip()

        data["technology"] = data["technology"].astype(str).str.strip()

        data["SSP"] = data["SSP"].astype(str).str.strip()

        # ============================================================
        # NODE MAPPING
        # ============================================================

        node_r11_map = {
            "PAK": "SAS",
        }

        def get_r11_node(node):
            parts = str(node).split("_")

            if len(parts) > 1:
                return node_r11_map.get(
                    parts[1],
                    parts[1],
                )

            return node

        # ============================================================
        # YEAR / TECHNOLOGY MAPPING
        # ============================================================

        # Example:
        #
        # 2015 -> solar_res_rt_hist_2015
        # 2020 -> solar_res_rt_hist_2020
        # 2025 -> solar_res_rt_hist_2025
        #
        year_to_hist_tec = {}

        for tec in h_t:
            parts = str(tec).split("_")

            if parts[-1].isdigit():
                year_to_hist_tec[int(parts[-1])] = tec

        # 2025 is explicitly required because it is the observed
        # rooftop-solar stock year in your calibration.

        hist_years = _unique_years(
            h_y,
            [2020],
            [2025],
        )

        # ============================================================
        # PARAMETER METADATA
        # ============================================================

        units = {
            "historical_new_capacity": _get_param_unit(
                scen,
                "historical_new_capacity",
                "GW",
            ),
            "historical_activity": _get_param_unit(
                scen,
                "historical_activity",
                "GWa",
            ),
            "bound_activity_lo": _get_param_unit(
                scen,
                "bound_activity_lo",
                "GWa",
            ),
            "bound_activity_up": _get_param_unit(
                scen,
                "bound_activity_up",
                "GWa",
            ),
            "bound_new_capacity_lo": _get_param_unit(
                scen,
                "bound_new_capacity_lo",
                "GW",
            ),
            "bound_new_capacity_up": _get_param_unit(
                scen,
                "bound_new_capacity_up",
                "GW",
            ),
            "bound_total_capacity_lo": _get_param_unit(
                scen,
                "bound_total_capacity_lo",
                "GW",
            ),
        }

        mode_hact, time_hact = _infer_mode_time(
            scen,
            "historical_activity",
            [m_t] + h_t,
        )

        mode_bal, time_bal = _infer_mode_time(
            scen,
            "bound_activity_lo",
            [m_t] + h_t,
        )

        mode_bau, time_bau = _infer_mode_time(
            scen,
            "bound_activity_up",
            [m_t] + h_t + h_b,
        )

        # ============================================================
        # 1. HISTORICAL NEW CAPACITY
        # ============================================================

        if verbose:
            print("\n==============================")
            print("historical_new_capacity")
            print("==============================")

        rows = []

        for node in nodes:
            r11_node = get_r11_node(node)

            for year in hist_years:
                lookup_tec = year_to_hist_tec.get(
                    year,
                    m_t,
                )

                # Calibration data normally stores the historical
                # lower bound as the amount to add.

                val = _get_excel_value(
                    data,
                    year=year,
                    node=r11_node,
                    technology=lookup_tec,
                    parameter="bound_new_capacity_lo",
                    ssp="all",
                    default=None,
                )

                if val is None:
                    if verbose:
                        print(
                            f"WARNING: no historical_new_capacity "
                            f"calibration for "
                            f"{node}, {lookup_tec}, {year}"
                        )

                    # Do not invent historical additions.
                    continue

                rows.append(
                    {
                        "node_loc": node,
                        "technology": lookup_tec,
                        "year_vtg": year,
                        "value": val,
                        "unit": units["historical_new_capacity"],
                    }
                )

        if rows:
            scen.add_par(
                "historical_new_capacity",
                pd.DataFrame(rows),
            )

        # ============================================================
        # 2. HISTORICAL ACTIVITY
        # ============================================================

        if verbose:
            print("\n==============================")
            print("historical_activity")
            print("==============================")

        rows = []

        for node in nodes:
            r11_node = get_r11_node(node)

            for year in hist_years:
                lookup_tec = year_to_hist_tec.get(
                    year,
                    m_t,
                )

                val = _get_excel_value(
                    data,
                    year=year,
                    node=r11_node,
                    technology=lookup_tec,
                    parameter="bound_activity_lo",
                    ssp="all",
                    default=None,
                )

                if val is None:
                    continue

                rows.append(
                    {
                        "node_loc": node,
                        "technology": lookup_tec,
                        "year_act": year,
                        "mode": mode_hact,
                        "time": time_hact,
                        "value": val,
                        "unit": units["historical_activity"],
                    }
                )

        if rows:
            scen.add_par(
                "historical_activity",
                pd.DataFrame(rows),
            )

        # ============================================================
        # 3. BOUND ACTIVITY LOWER
        # ============================================================

        if verbose:
            print("\n==============================")
            print("bound_activity_lo")
            print("==============================")

        rows = []

        for node in nodes:
            r11_node = get_r11_node(node)

            for year in hist_years:
                lookup_tec = year_to_hist_tec.get(
                    year,
                    m_t,
                )

                val = _get_excel_value(
                    data,
                    year=year,
                    node=r11_node,
                    technology=lookup_tec,
                    parameter="bound_activity_lo",
                    ssp="all",
                    default=None,
                )

                if val is None:
                    continue

                rows.append(
                    {
                        "node_loc": node,
                        "technology": lookup_tec,
                        "year_act": year,
                        "mode": mode_bal,
                        "time": time_bal,
                        "value": val,
                        "unit": units["bound_activity_lo"],
                    }
                )

        if rows:
            scen.add_par(
                "bound_activity_lo",
                pd.DataFrame(rows),
            )

        # ============================================================
        # 4. BOUND ACTIVITY UPPER
        # ============================================================

        if verbose:
            print("\n==============================")
            print("bound_activity_up")
            print("==============================")

        rows = []

        for node in nodes:
            r11_node = get_r11_node(node)

            for year in hist_years:
                lookup_tec = year_to_hist_tec.get(
                    year,
                    m_t,
                )

                val = _get_excel_value(
                    data,
                    year=year,
                    node=r11_node,
                    technology=lookup_tec,
                    parameter="bound_activity_up",
                    ssp="all",
                    default=None,
                )

                if val is None:
                    continue

                rows.append(
                    {
                        "node_loc": node,
                        "technology": lookup_tec,
                        "year_act": year,
                        "mode": mode_bau,
                        "time": time_bau,
                        "value": val,
                        "unit": units["bound_activity_up"],
                    }
                )

        if rows:
            scen.add_par(
                "bound_activity_up",
                pd.DataFrame(rows),
            )

        # ============================================================
        # 5. BOUND NEW CAPACITY LOWER
        # ============================================================

        if verbose:
            print("\n==============================")
            print("bound_new_capacity_lo")
            print("==============================")

        rows = []

        for node in nodes:
            r11_node = get_r11_node(node)

            for year in hist_years:
                lookup_tec = year_to_hist_tec.get(
                    year,
                    m_t,
                )

                val = _get_excel_value(
                    data,
                    year=year,
                    node=r11_node,
                    technology=lookup_tec,
                    parameter="bound_new_capacity_lo",
                    ssp="all",
                    default=None,
                )

                if val is None:
                    continue

                rows.append(
                    {
                        "node_loc": node,
                        "technology": lookup_tec,
                        "year_vtg": year,
                        "value": val,
                        "unit": units["bound_new_capacity_lo"],
                    }
                )

        if rows:
            scen.add_par(
                "bound_new_capacity_lo",
                pd.DataFrame(rows),
            )

        # ============================================================
        # 6. BOUND NEW CAPACITY UPPER
        # ============================================================

        if verbose:
            print("\n==============================")
            print("bound_new_capacity_up")
            print("==============================")

        rows = []

        for node in nodes:
            r11_node = get_r11_node(node)

            for year in hist_years:
                lookup_tec = year_to_hist_tec.get(
                    year,
                    m_t,
                )

                val = _get_excel_value(
                    data,
                    year=year,
                    node=r11_node,
                    technology=lookup_tec,
                    parameter="bound_new_capacity_up",
                    ssp="all",
                    default=None,
                )

                if val is None:
                    continue

                rows.append(
                    {
                        "node_loc": node,
                        "technology": lookup_tec,
                        "year_vtg": year,
                        "value": val,
                        "unit": units["bound_new_capacity_up"],
                    }
                )

        if rows:
            scen.add_par(
                "bound_new_capacity_up",
                pd.DataFrame(rows),
            )

        # ============================================================
        # 7. TOTAL CAPACITY LOWER BOUND
        # ============================================================

        if verbose:
            print("\n==============================")
            print("bound_total_capacity_lo")
            print("==============================")

        rows = []

        # IMPORTANT:
        # We do NOT use the old:
        #
        #     for technology in h_t:
        #
        # and blindly apply the value to every future year.
        #
        # Instead, each technology/year is checked against the
        # calibration file.

        for node in nodes:
            r11_node = get_r11_node(node)

            for technology in h_t:
                for year in hist_years + list(f_y):
                    val = _get_excel_value(
                        data,
                        year=year,
                        node=r11_node,
                        technology=technology,
                        parameter="bound_total_capacity_lo",
                        ssp="all",
                        default=None,
                    )

                    if val is None:
                        continue

                    # The constraint applies from this year onward.
                    active_years = [y for y in f_y if y >= year]

                    for year_act in active_years:
                        rows.append(
                            {
                                "node_loc": node,
                                "technology": technology,
                                "year_act": year_act,
                                "value": val,
                                "unit": units["bound_total_capacity_lo"],
                            }
                        )

        if rows:
            df = pd.DataFrame(rows)

            # Avoid duplicate parameter keys.
            df = df.sort_values(
                [
                    "node_loc",
                    "technology",
                    "year_act",
                ]
            ).drop_duplicates(
                subset=[
                    "node_loc",
                    "technology",
                    "year_act",
                ],
                keep="last",
            )

            scen.add_par(
                "bound_total_capacity_lo",
                df,
            )

        # ============================================================
        # 8. CAPACITY FACTOR
        # ============================================================

        if verbose:
            print("\n==============================")
            print("capacity_factor")
            print("==============================")

        rows = []

        for node in nodes:
            r11_node = get_r11_node(node)

            for year_vtg in hist_years:
                technology = year_to_hist_tec.get(year_vtg)

                if technology is None:
                    continue

                # Find calibration CF for the vintage.
                val = _get_excel_value(
                    data,
                    year=year_vtg,
                    node=r11_node,
                    technology=technology,
                    parameter="capacity_factor",
                    ssp="all",
                    default=None,
                )

                if val is None:
                    # Fallback: use the latest available
                    # calibration value for this technology.
                    candidate = data.loc[
                        (data["node_loc"] == r11_node)
                        & (data["technology"] == technology)
                        & (data["SSP"] == "all")
                    ]

                    candidate = candidate.dropna(subset=["capacity_factor"])

                    if candidate.empty:
                        if verbose:
                            print(f"WARNING: no capacity_factor for {technology}")
                        continue

                    candidate = candidate.sort_values("time")

                    val = float(candidate["capacity_factor"].iloc[-1])

                # A vintage remains active for all
                # model years after its vintage year.

                for year_act in f_y:
                    if year_act < year_vtg:
                        continue

                    rows.append(
                        {
                            "node_loc": node,
                            "technology": technology,
                            "year_vtg": year_vtg,
                            "year_act": year_act,
                            "time": "year",
                            "value": val,
                            "unit": "-",
                        }
                    )

        if rows:
            df = pd.DataFrame(rows)

            df = df.drop_duplicates(
                subset=[
                    "node_loc",
                    "technology",
                    "year_vtg",
                    "year_act",
                    "time",
                ],
                keep="last",
            )

            scen.add_par(
                "capacity_factor",
                df,
            )

        # ============================================================
        # 9. VALIDATION
        # ============================================================

        if verbose:
            print("\n")
            print("=" * 70)
            print("RT CALIBRATION VALIDATION")
            print("=" * 70)

        # Technologies with total capacity bounds must have
        # a mechanism capable of producing capacity.

        bound_df = scen.par(
            "bound_total_capacity_lo",
            {
                "node_loc": nodes,
                "technology": h_t,
            },
        )

        for technology in h_t:
            bnd = bound_df[bound_df["technology"] == technology]

            if bnd.empty:
                continue

            # Check output
            out = scen.par(
                "output",
                {
                    "node_loc": nodes,
                    "technology": technology,
                },
            )

            # Check CF
            cf = scen.par(
                "capacity_factor",
                {
                    "node_loc": nodes,
                    "technology": technology,
                },
            )

            if out.empty:
                print(
                    f"WARNING: {technology} has "
                    f"bound_total_capacity_lo but "
                    f"NO output rows."
                )

            if cf.empty:
                print(
                    f"WARNING: {technology} has "
                    f"bound_total_capacity_lo but "
                    f"NO capacity_factor rows."
                )

        if verbose:
            print("=" * 70)
            print("RT CALIBRATION COMPLETE")
            print("=" * 70)


def main(
    scen,
    path_data_RT,
    ssp="SSP2",
    verbose=False,
):
    """Add Rooftop Solar PV RES.

    The purpose of this script is to create seperate representation of Utility Scale Solar PV (UT) and Rooftop Solar PV (RT)

    Following steps are performed
    1.) Copy parameters from UT to RT based on par_list (above)
    2.) Link RT formulation to "PE_total_traditional" relation
    3.) Transfer RT formulation from secondary to "final_RT" level
    4.) Create new sp_el_RC_RT and sp_el_I_RT link to connect RC and Industry sectors with RT
    5,6.) Add calibration for historical and future parameters for RT and UT

    Parameters
    ----------
    scen : :class:`message_ix.Scenario`
        scenario to which changes should be applies
    ssp : string
        specify for which SSP the parameters should be added
    path_data_RT : path
        specify for which SSP the parameters should be added
    verbose : boolean (default=False)
        option whether to primnt onscreen messages.
    """

    # Define nodes
    nodes = sorted(
        [
            x
            for x in set(scen.set("node"))
            if not any([y in x for y in ["GLB", "World"]])
        ]
    )

    # STEP1: Copy UT parameters to RT
    with scen.transact("Copy parameters from source scenario"):
        scen.add_set("technology", rt_hist_tecs + rt_bins)
        scen.add_set("technology", ut_hist_tecs)
        scen.add_set("technology", ["sp_el_RC_RT", "sp_el_I_RT"])
        scen.add_set("level", "final_RT")
        scen.add_set("relation", "solar_ppl_res_RT")

        for parname in par_list:
            if verbose:
                print("Working on ... " + str(parname))
                print(scen.idx_names(parname))

            node_idx = [x for x in scen.idx_names(parname) if "node" in x]
            base_df = scen.par(
                parname,
                {
                    node_idx[0]: nodes,
                    "technology": ut_hist_tecs + ut_bins,
                },
            )
            if base_df.empty:
                continue

            # Keep only technologies which have
            # a valid mapping.

            base_df = base_df[base_df["technology"].isin(mapping_names)].copy()

            base_df["technology"] = base_df["technology"].map(mapping_names)

            if parname == "relation_total_capacity":
                base_df["relation"] = "solar_ppl_res_RT"

            if not base_df.empty:
                scen.add_par(
                    parname,
                    base_df,
                )

        #  backfill technical_lifetime for any vintage-bin
        _backfill_missing_technical_lifetime(
            scen,
            [t for t in ut_hist_tecs if "solar_res_hist" in t],
            verbose=verbose,
        )
        _backfill_missing_technical_lifetime(
            scen,
            [t for t in rt_hist_tecs if "solar_res_rt_hist" in t],
            verbose=verbose,
        )

    # STEP2: Hack to add relation activity to make sure solar_pv_rt_ppl is not thrown out
    with scen.transact("Adding relation_activity entry for MPEN tech"):
        base_df = scen.par(
            "relation_activity",
            {
                "relation": "PE_total_traditional",
                "technology": "solar_pv_ppl",
            },
        )
        base_df["technology"] = "solar_pv_rt_ppl"
        scen.add_par("relation_activity", base_df)

    # hack to limit relation values
    with scen.transact("Adding bounds on relation mpen"):
        base_df = scen.par(
            "relation_upper",
            {
                "relation": "solar_ppl_res",
            },
        )
        base_df["relation"] = "solar_ppl_res_RT"
        scen.add_par("relation_upper", base_df)

        base_df = scen.par(
            "relation_lower",
            {
                "relation": "solar_ppl_res",
            },
        )
        base_df["relation"] = "solar_ppl_res_RT"
        scen.add_par("relation_lower", base_df)

    node_idx = ["node_loc"]

    # STEP3: modify RT outputs and energy system levels
    with scen.transact("modify outputs"):
        # ------------------------------------------------------------
        # First modify outputs that already exist
        # ------------------------------------------------------------

        existing_output = scen.par(
            "output",
            {
                "node_loc": nodes,
                "technology": rt_hist_tecs + rt_bins,
            },
        )
        if not existing_output.empty:
            scen.remove_par(
                "output",
                existing_output,
            )

            existing_output = existing_output.copy()

            existing_output["level"] = "final_RT"

            scen.add_par(
                "output",
                existing_output,
            )
        # ------------------------------------------------------------
        # Construct missing historical rooftop output rows
        # ------------------------------------------------------------

        output_rows = []

        historical_rt_techs = [t for t in rt_hist_tecs if "solar_res_rt_hist_" in t]

        # Get model years
        model_years = sorted(
            set(
                get_historical_years(
                    scen,
                    year_min=2000,
                )
                + get_optimization_years(scen)
            )
        )

        for node in nodes:
            for technology in historical_rt_techs:
                # Extract vintage year
                parts = technology.split("_")

                if not parts[-1].isdigit():
                    continue

                year_vtg = int(parts[-1])

                for year_act in model_years:
                    if year_act < year_vtg:
                        continue

                    output_rows.append(
                        {
                            "node_loc": node,
                            "technology": technology,
                            "year_vtg": year_vtg,
                            "year_act": year_act,
                            "mode": "M1",
                            "node_dest": node,
                            "commodity": "electr",
                            "level": "final_RT",
                            "time": "year",
                            "time_dest": "year",
                            "value": 1.0,
                            "unit": "GWa",
                        }
                    )

        if output_rows:
            output_df = pd.DataFrame(output_rows)

            # Only add keys which do not already exist.
            existing = scen.par(
                "output",
                {
                    "node_loc": nodes,
                    "technology": historical_rt_techs,
                },
            )

            if not existing.empty:
                key_cols = [
                    "node_loc",
                    "technology",
                    "year_vtg",
                    "year_act",
                    "mode",
                    "node_dest",
                    "commodity",
                    "level",
                    "time",
                    "time_dest",
                ]

                existing_keys = set(
                    map(
                        tuple,
                        existing[key_cols].astype(str).values,
                    )
                )

                output_df = output_df[
                    ~output_df[key_cols]
                    .astype(str)
                    .apply(tuple, axis=1)
                    .isin(existing_keys)
                ]

            if not output_df.empty:
                scen.add_par(
                    "output",
                    output_df,
                )

    # STEP4: Create new sp_el_RC_RT and sp_el_I_RT link to connect RC and Industry sectors
    with scen.transact("create new link for sp_el_rc and sp_el_I"):
        # sp_el_rc <<<-
        base_df = scen.par(
            "input",
            {
                node_idx[0]: nodes,
                "technology": "sp_el_RC",
            },
        )
        base_df["technology"] = "sp_el_RC_RT"
        base_df["level"] = "final_RT"
        scen.add_par("input", base_df)

        base_df = scen.par(
            "output",
            {
                node_idx[0]: nodes,
                "technology": "sp_el_RC",
            },
        )
        base_df["technology"] = "sp_el_RC_RT"
        base_df["commodity"] = "rc_spec"
        scen.add_par("output", base_df)

        # sp_el_I <<<-
        base_df = scen.par(
            "input",
            {
                node_idx[0]: nodes,
                "technology": "sp_el_I",
            },
        )
        base_df["technology"] = "sp_el_I_RT"
        base_df["level"] = "final_RT"
        scen.add_par("input", base_df)

        base_df = scen.par(
            "output",
            {
                node_idx[0]: nodes,
                "technology": "sp_el_I",
            },
        )
        base_df["technology"] = "sp_el_I_RT"
        base_df["commodity"] = "i_spec"
        scen.add_par("output", base_df)

    # STEP5: Update calibration for RT
    update_calibration(
        scen,
        nodes,
        path_data_RT,
        ssp,
        verbose,
        s_n="solar_pv_rt_ppl_RT",
        m_t="solar_pv_rt_ppl",
        h_y=get_historical_years(scen, year_min=2000),
        f_y=get_optimization_years(scen),
        h_t=rt_hist_tecs,
        h_b=rt_bins,
    )

    # STEP6: Update calibration for UT
    update_calibration(
        scen,
        nodes,
        path_data_RT,
        ssp,
        verbose,
        s_n="solar_pv_ppl_UT",
        m_t="solar_pv_ppl",
        h_y=get_historical_years(scen, year_min=2000),
        f_y=get_optimization_years(scen),
        h_t=ut_hist_tecs,
        h_b=ut_bins,
    )

    # STEP7: Update relation_activity for HFCs
    with scen.transact(
        "create new relation activity links for sp_el_rc_RT and sp_el_I_RT"
    ):
        # sp_el_RC_RT <<<-
        base_df = scen.par(
            "relation_activity",
            {
                node_idx[0]: nodes,
                "technology": "sp_el_RC",
            },
        )
        base_df["technology"] = "sp_el_RC_RT"
        scen.add_par("relation_activity", base_df)

        # sp_el_I_RT <<<-
        base_df = scen.par(
            "relation_activity",
            {
                node_idx[0]: nodes,
                "technology": "sp_el_I",
            },
        )
        base_df["technology"] = "sp_el_I_RT"
        scen.add_par("relation_activity", base_df)
