"""Rooftop solar PV as a technology separate from utility-scale solar.

``.methods.rooftop_solar_pv`` copies the utility-solar parameters to rooftop
technologies and routes rooftop output to the ``final_RT`` level. It does not copy
``relation_activity``, so on its own it leaves rooftop solar outside the solar
curtailment relations. Rooftop then carries no flexibility cost, serves residential,
commercial and industrial demand at any hour, and storage is never needed.

``link_curtailment`` closes that gap: every rooftop resource bin and historical vintage
gets the coefficients of its utility counterpart in ``solar_curtailment_1..3``, scaled by
the flexibility storyline's ``rt_curtailment`` factor. It also adds the 2025 vintages,
which were missing for utility solar as well.
"""

from pathlib import Path

import pandas as pd

from message_ix_models.model.pakistan.energy.config import NODE
from message_ix_models.model.pakistan.energy.methods.rooftop_solar_pv import (
    main as add_rooftop,
)

CURTAILMENT = ["solar_curtailment_1", "solar_curtailment_2", "solar_curtailment_3"]
UT_BINS = [f"solar_res{i}" for i in range(1, 9)]
RT_BINS = [f"solar_res_RT{i}" for i in range(1, 9)]
VINTAGES = [2000, 2005, 2010, 2015, 2020, 2025]
UT_HIST = [f"solar_res_hist_{y}" for y in VINTAGES]
RT_HIST = [f"solar_res_rt_hist_{y}" for y in VINTAGES]


def link_curtailment(s, rt_factor: float) -> pd.DataFrame:
    """Put every solar resource technology into the solar curtailment relations.

    The coefficient of each relation-year is taken from ``solar_res1`` (all utility bins
    share it). Utility technologies get it unchanged.

    Each relation reads ``solar generation - share x grid electricity (elec_t_d) <= 0``:
    solar above a share of the load must be curtailed or stored. Rooftop output reaches
    consumers without passing through ``elec_t_d``, so it is part of the load as well as
    of the solar supply. A rooftop technology therefore gets
    ``rt_factor x coefficient + elec_t_d coefficient`` (for bin 1 in 2030 with
    ``rt_factor`` 1: 1.0 - 0.167). Without the load term, 2025's observed rooftop output
    alone exceeds the first threshold and the model is infeasible. Returns the rows written.
    """
    ra = s.par(
        "relation_activity",
        filters={"relation": CURTAILMENT, "technology": ["solar_res1"]},
    )
    if ra.empty:
        raise ValueError(
            "solar_res1 is not in any solar_curtailment relation; cannot copy coefficients"
        )
    load = s.par(
        "relation_activity",
        filters={"relation": CURTAILMENT, "technology": ["elec_t_d"]},
    )
    key = ["node_rel", "relation", "year_rel", "node_loc", "year_act"]
    load = load[key + ["value"]].rename(columns={"value": "load"})
    techs = set(map(str, s.set("technology")))
    rows = []
    for tec in UT_BINS + UT_HIST:
        if tec in techs:
            rows.append(ra.assign(technology=tec))
    rt = ra.merge(load, on=key, how="left").fillna({"load": 0.0})
    rt["value"] = rt["value"] * rt_factor + rt["load"]
    rt = rt.drop(columns="load")
    for tec in RT_BINS + RT_HIST:
        if tec in techs:
            rows.append(rt.assign(technology=tec))
    out = pd.concat(rows, ignore_index=True)
    # 2025 output is fixed to observed values by historical activity bounds, so new rows
    # (rooftop, and the 2025 utility vintage) apply from the first projection period on.
    existing = s.par("relation_activity", filters={"relation": CURTAILMENT})
    old = set(zip(existing.relation, existing.technology, existing.year_rel))
    is_new = [k not in old for k in zip(out.relation, out.technology, out.year_rel)]
    out = out[~(pd.Series(is_new, index=out.index) & (out.year_rel <= 2025))]
    with s.transact(
        f"rooftop: link solar techs to curtailment relations (rt x{rt_factor})"
    ):
        s.add_par("relation_activity", out)
    return out


def apply(s, cfg) -> None:
    """Add rooftop technologies, then link them to the curtailment relations."""
    rt = cfg.settings["rooftop"]
    if not rt["calibration"] or not Path(rt["calibration"]).is_file():
        raise FileNotFoundError(
            "Rooftop solar needs a data workbook that is not supplied with the package. "
            "Give its path as rooftop.calibration in the scenario, or in the "
            "environment variable PAKISTAN_VRE_CALIBRATION."
        )
    add_rooftop(s, path_data_RT=rt["calibration"], ssp=rt["ssp"], verbose=False)
    if rt.get("link_curtailment", True):
        link_curtailment(s, cfg.flexibility["rt_curtailment"])
    if rt.get("daytime_share") is not None:
        cap_daytime_share(s, rt["daytime_share"])
    if rt.get("drop_floors", True):  # False keeps the calibration file's floors
        return drop_floors(s)


def drop_floors(s) -> pd.DataFrame:
    """Remove rooftop ``bound_total_capacity_lo`` after 2025.

    The data workbook sets the whole 2025 installed base as a floor on rooftop capacity
    from 2030 to 2070. That forces rooftop output whatever the scenario.
    The 2025 calibration is kept. Returns the removed rows.
    """
    techs = [
        t
        for t in map(str, s.set("technology"))
        if t in RT_BINS + RT_HIST + ["solar_pv_rt_ppl"]
    ]
    d = s.par("bound_total_capacity_lo", filters={"technology": techs})
    d = d[d.year_act > 2025]
    if not d.empty:
        with s.transact("rooftop: drop total-capacity floors after 2025"):
            s.remove_par("bound_total_capacity_lo", d)
    return d


def describe(s) -> pd.DataFrame:
    """Coefficient of each solar resource technology in each curtailment relation (2030)."""
    ra = s.par(
        "relation_activity", filters={"relation": CURTAILMENT, "node_rel": [NODE]}
    )
    ra = ra[ra.technology.str.startswith("solar_res") & (ra.year_act == 2030)]
    return ra.pivot_table(
        index="technology", columns="relation", values="value", aggfunc="first"
    )


def cap_daytime_share(s, share: float) -> pd.DataFrame:
    """Limit rooftop to the daytime part of each end-use demand.

    ``final_RT`` is balanced over the year, so without this rooftop output can serve
    night-time demand with no storage. For each sector the relation
    ``ACT(sp_el_X_RT) - share x (ACT(sp_el_X) + ACT(sp_el_X_RT)) <= 0`` keeps rooftop
    supply at or below ``share`` of that sector's specific electricity. Both technologies
    produce one unit of useful energy per unit of activity, so their activities add.
    ``share`` is the fraction of demand that coincides with solar hours (assumption; to be
    sourced, e.g. ISMO hourly load). Returns the rows written.
    """
    years = [int(y) for y in s.set("year") if int(y) > 2025]
    rows = []
    for sector in ("RC", "I"):
        rel = f"rt_daytime_share_{sector}"
        for tec, coef in (
            (f"sp_el_{sector}_RT", 1 - share),
            (f"sp_el_{sector}", -share),
        ):
            rows += [
                dict(
                    node_rel=NODE,
                    relation=rel,
                    year_rel=y,
                    node_loc=NODE,
                    technology=tec,
                    year_act=y,
                    mode="M1",
                    value=coef,
                    unit="???",
                )
                for y in years
            ]
    ra = pd.DataFrame(rows)
    up = (
        ra[["node_rel", "relation", "year_rel"]]
        .drop_duplicates()
        .assign(value=0.0, unit="???")
    )
    with s.transact(
        f"rooftop: cap rooftop at {share:.0%} of each sector's demand (daytime)"
    ):
        s.add_set("relation", sorted(ra.relation.unique()))
        s.add_par("relation_activity", ra)
        s.add_par("relation_upper", up)
    return ra
