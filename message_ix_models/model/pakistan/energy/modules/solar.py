"""Solar installed base, deployment trajectory and resource limits.

Uses :mod:`.energy.methods.solar_sensitivity`, and writes each setting once.
"""

import pandas as pd

from message_ix_models.model.pakistan.energy.config import NODE
from message_ix_models.model.pakistan.energy.methods import solar_sensitivity as ss

UT, RT = "solar_pv_ppl", "solar_pv_rt_ppl"


def resolve(p: dict | None) -> dict | None:
    """Add the grid-connected total (``installed_gw``) and its rooftop share (``rt_share``).

    Both follow from utility_gw, rooftop_gw (all mapped panels) and offgrid_share.
    Grid-connected solar is utility plus rooftop x (1 - offgrid_share); off-grid panels
    are handled by ``.energy.modules.offgrid``.
    """
    if not p:
        return None
    grid_rt = p["rooftop_gw"] * (1 - p["offgrid_share"])
    total = p["utility_gw"] + grid_rt
    return {**p, "installed_gw": total, "rt_share": grid_rt / total}


def apply(s, cfg) -> pd.DataFrame:
    """Write installed base, growth, installation ceiling and potential from the config.

    Returns the 2025 stock of each segment before and after calibration.
    """
    p = resolve(cfg.settings["solar"])
    ss.calibrate_solar_2025(
        s,
        target_total_gw=p["installed_gw"],
        rt_share=p["rt_share"],
        node=NODE,
        ut_tech=UT,
        rt_tech=RT,
        adjustment_vintage=p["adjustment_vintage"],
        dry_run=False,
        verbose=False,
    )
    if p["growth"]:
        ss.set_solar_growth(
            s, growth_by_period=p["growth"], node=NODE, techs=[UT, RT], dry_run=False
        )
    pinned = _pin_first_year(s, p["installed_gw"], p["rt_share"])
    if p["ut_build"]:
        _ut_build(s, p["ut_build"])
    if p["ceiling_gw"]:
        ss.set_solar_installation_ceiling(
            s,
            ceiling_by_year=p["ceiling_gw"],
            node=NODE,
            ut_rt_split=p["ceiling_rt_share"],
            dry_run=False,
        )
    if p["potential_gw"]:
        ss.set_solar_technical_potential(
            s,
            total_potential_gw=p["potential_gw"],
            node=NODE,
            rt_share=p["potential_rt_share"],
            dry_run=False,
        )
    return pinned


def _ut_build(s, b: dict) -> None:
    """Relax or tighten the build rate of utility solar after the first model year.

    The base workbook inherits the MESSAGE-GLOBIOM defaults for ``solar_pv_ppl``:
    growth_new_capacity_up 0.075 per year and initial_new_capacity_up 0.05 GW per year,
    which hold new utility solar near 0.4 GW per year. ``b`` holds ``growth`` (fraction
    per year, one value or {year: value}) and ``initial_gw_yr`` (GW per year).
    """
    years = sorted(
        int(y)
        for y in s.par(
            "growth_new_capacity_up", filters={"technology": [UT]}
        ).year_vtg.unique()
    )
    first = int(
        s.set("cat_year", filters={"type_year": ["firstmodelyear"]}).year.iloc[0]
    )
    years = [y for y in years if y > first]

    def _value(v, y):
        if isinstance(v, dict):
            ks = sorted(int(k) for k in v)
            return float(v[max([k for k in ks if k <= y] or ks[:1])])
        return float(v)

    with s.transact(f"solar: utility build rate {b}"):
        if b.get("growth") is not None:
            s.add_par(
                "growth_new_capacity_up",
                pd.DataFrame(
                    [
                        {
                            "node_loc": NODE,
                            "technology": UT,
                            "year_vtg": y,
                            "value": _value(b["growth"], y),
                            "unit": "-",
                        }
                        for y in years
                    ]
                ),
            )
        if b.get("initial_gw_yr") is not None:
            s.add_par(
                "initial_new_capacity_up",
                pd.DataFrame(
                    [
                        {
                            "node_loc": NODE,
                            "technology": UT,
                            "year_vtg": y,
                            "value": _value(b["initial_gw_yr"], y),
                            "unit": "GW",
                        }
                        for y in years
                    ]
                ),
            )


#: The 2025-vintage bins that hold the first-year stock, and the older bins still alive.
HIST = {
    UT: ("solar_res_hist_2025", ["solar_res_hist_2015", "solar_res_hist_2020"]),
    RT: (
        "solar_res_rt_hist_2025",
        ["solar_res_rt_hist_2015", "solar_res_rt_hist_2020"],
    ),
}
#: Capacity parameters scaled to the configured stock. Activity bounds are kept: 2025
#: generation is pinned to the calibrated energy balance, so lowering it leaves 2025
#: demand unmet (infeasible, found 2026-12-24 for grid rooftop below ~13 GW).
SCALED = [
    "historical_new_capacity",
    "bound_new_capacity_lo",
    "bound_new_capacity_up",
    "initial_new_capacity_up",
]
#: The capacity floor is the calibrated 2025 generation divided by the bin's own
#: capacity factor; a smaller stock cannot deliver it.


def _pin_first_year(s, total_gw: float, rt_share: float) -> pd.DataFrame:
    """Scale the 2025-vintage solar bins so the 2025 stock matches the configured installed base.

    ``calibrate_solar_2025`` writes historical_new_capacity for ``solar_pv_ppl`` and
    ``solar_pv_rt_ppl``, but generation in 2025 comes from the bins ``solar_res_hist_2025``
    and ``solar_res_rt_hist_2025``, whose capacity and activity are fixed by bounds read
    from the workbook. So the installed-base and rooftop-share settings had no effect:
    nine configs from 27.3 to 35 GW gave identical results (found 2026-12-24). This step
    sets the 2025-vintage capacity of each bin to the target minus the 2015 and 2020
    stock, and scales its activity bounds by the same factor (capacity factor unchanged).
    """
    dur = 5
    out = []
    for tech, target in ((UT, total_gw * (1 - rt_share)), (RT, total_gw * rt_share)):
        new, older = HIST[tech]
        # The older bins' historical_new_capacity overstates their stock (38 GW of 2020
        # utility solar); their 2025 activity bounds are what hold it, so the alive
        # stock is bound_activity_up / capacity_factor (matches the solved CAP).
        first = int(
            s.set("cat_year", filters={"type_year": ["firstmodelyear"]}).year.iloc[0]
        )
        ba = s.par(
            "bound_activity_up",
            filters={"technology": older, "node_loc": [NODE], "year_act": [first]},
        )
        cf = s.par(
            "capacity_factor",
            filters={"technology": older, "node_loc": [NODE], "year_act": [first]},
        )
        cf = cf.groupby("technology").value.first()
        alive = (ba.groupby("technology").value.sum() / cf).fillna(0)
        old_gw = float(alive.sum())
        # Cut the older bins' recorded capacity to what their activity bounds use, so no
        # idle historical stock is carried and reported.
        hn = s.par(
            "historical_new_capacity", filters={"technology": older, "node_loc": [NODE]}
        )
        hn = hn.assign(value=hn.technology.map(alive).fillna(0) / dur)
        with s.transact(f"solar: older {tech} bins set to their active stock"):
            s.add_par("historical_new_capacity", hn)
        h = s.par(
            "historical_new_capacity", filters={"technology": [new], "node_loc": [NODE]}
        )
        cur_gw = float(h.value.sum()) * dur
        act = s.par(
            "bound_activity_lo",
            filters={"technology": [new], "node_loc": [NODE], "year_act": [first]},
        )
        bcf = s.par(
            "capacity_factor",
            filters={"technology": [new], "node_loc": [NODE], "year_act": [first]},
        )
        # A bin without ``output`` has no activity variable, so its activity bounds do
        # not bind and set no floor. The workbook's utility 2025 bin is such a bin: its
        # bound (6.5 GWa) implied a 46 GW "floor" that the model never used (2026-12-24).
        live = not s.par(
            "output", filters={"technology": [new], "node_loc": [NODE]}
        ).empty
        floor = (
            float(act.value.sum()) / float(bcf.value.iloc[0])
            if live and not bcf.empty
            else 0.0
        )
        want = max(target - old_gw, floor, 0.0)
        f = want / cur_gw if cur_gw > 0 else 0.0
        out.append(
            {
                "technology": tech,
                "target_gw": target,
                "older_gw": round(old_gw, 3),
                "bin_2025_gw_before": round(cur_gw, 3),
                "floor_gw": round(floor, 3),
                "bin_2025_gw_after": round(want, 3),
                "floored": want > target - old_gw + 1e-6,
                "bin_has_output": live,
                "factor": round(f, 4),
            }
        )
        with s.transact(
            f"solar: 2025 stock of {new} scaled by {f:.3f} to {want:.2f} GW"
        ):
            for par in SCALED:
                d = s.par(par, filters={"technology": [new], "node_loc": [NODE]})
                if not d.empty:
                    s.add_par(par, d.assign(value=d.value * f))
        if live:
            _link_first_vintage(s, tech, new, want / dur, first)
    # No unplanned new solar in the calibration year: its stock is the data above. The
    # older historical bins take no new capacity in any year; new solar goes to the
    # resource bins.
    from message_ix_models.model.pakistan.energy.modules.rooftop import (
        RT_BINS,
        RT_HIST,
        UT_BINS,
        UT_HIST,
    )

    model_years = [int(y) for y in s.set("year") if int(y) >= first]
    hist_old = [
        h
        for h in UT_HIST + RT_HIST
        if not h.endswith(str(first)) and h in set(map(str, s.set("technology")))
    ]
    # The first-year bins hold one vintage. They carry no inv_cost, so without this bound
    # the model added free idle capacity to them after 2025 (to 2,100 GW by 2070) to raise
    # the growth headroom of solar_pv_rt_ppl, once they were in its capacity relation.
    techs = set(map(str, s.set("technology")))
    hist_new = [h for h in UT_HIST + RT_HIST if h.endswith(str(first)) and h in techs]
    rows = (
        [(b, first) for b in UT_BINS + RT_BINS]
        + [(h, y) for h in hist_old for y in model_years]
        + [(h, y) for h in hist_new for y in model_years if y > first]
    )
    _drop_floors_after_retirement(s, hist_old)
    with s.transact(
        "solar: no unplanned new solar in the calibration year or in historical bins"
    ):
        s.add_par(
            "bound_new_capacity_up",
            pd.DataFrame(
                [
                    {
                        "node_loc": NODE,
                        "technology": b,
                        "year_vtg": y,
                        "value": 0.0,
                        "unit": "GW",
                    }
                    for b, y in rows
                ]
            ),
        )
    return pd.DataFrame(out)


def _drop_floors_after_retirement(s, bins: list) -> pd.DataFrame:
    """Remove capacity and activity floors on historical bins once their vintage has retired.

    The workbook keeps ``bound_total_capacity_lo`` (0.06 and 0.14 GW) and
    ``bound_activity_lo`` on the 2015 and 2020 utility bins to 2070. The 2015 vintage
    retires in 2045 (30-year lifetime), so the model rebuilt it to meet the floor; with new
    capacity in these bins blocked the run was infeasible (TOTAL_CAPACITY_BOUND_LO,
    solar_res_hist_2015, 2045). Returns the removed rows.
    """
    removed = []
    for b in bins:
        vtg = int(b.rsplit("_", 1)[1])
        lt = s.par(
            "technical_lifetime",
            filters={"technology": [b], "node_loc": [NODE], "year_vtg": [vtg]},
        )
        if lt.empty:
            continue
        end = vtg + int(lt.value.iloc[0])
        for par in ("bound_total_capacity_lo", "bound_activity_lo"):
            d = s.par(par, filters={"technology": [b], "node_loc": [NODE]})
            d = d[d.year_act.astype(int) >= end]
            if not d.empty:
                with s.transact(
                    f"solar: {par} on {b} dropped from {end} (vintage retired)"
                ):
                    s.remove_par(par, d)
                removed.append(d.assign(par=par))
    return pd.concat(removed, ignore_index=True) if removed else pd.DataFrame()


#: Capacity relation that holds each solar plant's capacity equal to its resource bins.
CAP_REL = {UT: "solar_ppl_res", RT: "solar_ppl_res_RT"}


def _link_first_vintage(
    s, tech: str, new: str, cap_new_gw_yr: float, first: int
) -> None:
    """Count the first-year bin in its plant's capacity relation and fix the plant's 2025 build.

    ``solar_ppl_res_RT`` holds CAP(solar_pv_rt_ppl) equal to the summed capacity of the
    rooftop bins and the 2015 and 2020 historical bins, but not the 2025 bin. The growth
    limit on ``solar_pv_rt_ppl`` (``growth_new_capacity_up`` 0.40 per year to 2030) needs a
    2025 build to allow any 2030 build, so the model built 2025 plant capacity and matched
    it with idle new capacity in the older historical bins (4.7 to 14.8 GW). Blocking those
    bins left 2030 rooftop growth at ``initial_new_capacity_up`` (0.05 GW per year) and every
    run infeasible (2026-12-24). With the 2025 bin in the relation, the plant's 2025 build
    equals the observed 2025 stock and is fixed to it here.

    The bin also gets a capacity floor equal to that stock until its lifetime ends. Inside
    the relation, the model otherwise retired the 2025 stock in 2030 and reused the plant
    capacity for higher-yield new bins, which sidesteps the installation ceiling: in the
    conservative trajectory, 2050 rooftop fell from 78 to 60 GW and coal rose by 34 TWh.
    """
    rel = CAP_REL[tech]
    have = s.par(
        "relation_total_capacity", filters={"relation": [rel], "technology": [tech]}
    )
    years = sorted(int(y) for y in have.year_rel.unique() if int(y) >= first)
    if not years:
        return
    with s.transact(
        f"solar: {new} counted in {rel}; {tech} 2025 build fixed to {cap_new_gw_yr * 5:.2f} GW"
    ):
        s.add_par(
            "relation_total_capacity",
            pd.DataFrame(
                [
                    {
                        "relation": rel,
                        "node_rel": NODE,
                        "year_rel": y,
                        "technology": new,
                        "value": -1.0,
                        "unit": "???",
                    }
                    for y in years
                ]
            ),
        )
        for par in ("bound_new_capacity_lo", "bound_new_capacity_up"):
            s.add_par(
                par,
                pd.DataFrame(
                    [
                        {
                            "node_loc": NODE,
                            "technology": tech,
                            "year_vtg": first,
                            "value": cap_new_gw_yr,
                            "unit": "GW",
                        }
                    ]
                ),
            )
        lt = s.par(
            "technical_lifetime",
            filters={"technology": [new], "node_loc": [NODE], "year_vtg": [first]},
        )
        end = first + int(lt.value.iloc[0]) if not lt.empty else first
        stock = (
            cap_new_gw_yr * 5 * 0.999
        )  # just under the stock, so rounding cannot make it infeasible
        s.add_par(
            "bound_total_capacity_lo",
            pd.DataFrame(
                [
                    {
                        "node_loc": NODE,
                        "technology": new,
                        "year_act": y,
                        "value": stock,
                        "unit": "GW",
                    }
                    for y in years
                    if first < y < end
                ]
            ),
        )
