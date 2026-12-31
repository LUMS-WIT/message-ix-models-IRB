"""Off-grid solar: panels that serve demand outside the grid.

Satellite mapping counts every panel, but a large part of Pakistan's imported solar runs
off-grid: at least 11.5 GW (IEEFA, June 2025) and possibly over 24 GW including
unregistered systems (industry analysts, late 2025). That output does not reduce grid
demand. It serves homes, farms and businesses with no or unreliable supply, and is
treated here as additional electricity demand (assumption agreed with the team,
2026-12-24): a separate level ``final_OG`` with its own demand, met only by
``solar_offgrid``. Grid demand is unchanged.

Config::

    solar: {rooftop_gw: 30, offgrid_share: 0.45}
    offgrid: {cf: 0.16, growth: 0.0}

``growth`` is the annual growth of off-grid demand after the first model year
(ASSUMPTION; 0 holds it at the 2025 level).
"""

import pandas as pd

from message_ix_models.model.pakistan.energy.config import NODE

TECH, LEVEL, COMM = "solar_offgrid", "final_OG", "electr"
LIFETIME = 25


def apply(s, cfg) -> pd.DataFrame:
    """Add the off-grid technology, its level and its demand. Returns a one-row summary."""
    sol, og = cfg.settings["solar"], cfg.settings["offgrid"]
    if not sol or not sol["rooftop_gw"] or not sol["offgrid_share"]:
        return pd.DataFrame()
    gw = sol["rooftop_gw"] * sol["offgrid_share"]
    cf = float(og["cf"])
    growth = float(og["growth"])
    years = sorted(int(y) for y in s.set("year"))
    first = int(
        s.set("cat_year", filters={"type_year": ["firstmodelyear"]}).year.iloc[0]
    )
    hist_vtg = max(y for y in years if y < first)
    dur = first - hist_vtg
    model_years = [y for y in years if y >= first]
    va = [
        (v, a)
        for v in [hist_vtg] + model_years
        for a in model_years
        if a >= v and a - v < LIFETIME
    ]
    va_set = set(va)
    base = dict(node_loc=NODE, technology=TECH)
    rt_inv = s.par(
        "inv_cost", filters={"technology": ["solar_res_RT1"], "node_loc": [NODE]}
    )
    rt_fix = s.par(
        "fix_cost", filters={"technology": ["solar_res_RT1"], "node_loc": [NODE]}
    )
    demand = {y: gw * cf * (1 + growth) ** (y - first) for y in model_years}
    with s.transact(f"offgrid: {gw:.1f} GW off-grid solar, demand at level {LEVEL}"):
        if LEVEL not in set(s.set("level")):
            s.add_set("level", LEVEL)
        s.add_set("technology", TECH)
        s.add_par(
            "output",
            pd.DataFrame(
                [
                    {
                        **base,
                        "year_vtg": v,
                        "year_act": a,
                        "mode": "M1",
                        "node_dest": NODE,
                        "commodity": COMM,
                        "level": LEVEL,
                        "time": "year",
                        "time_dest": "year",
                        "value": 1.0,
                        "unit": "-",
                    }
                    for v, a in va
                ]
            ),
        )
        s.add_par(
            "capacity_factor",
            pd.DataFrame(
                [
                    {
                        **base,
                        "year_vtg": v,
                        "year_act": a,
                        "time": "year",
                        "value": cf,
                        "unit": "-",
                    }
                    for v, a in va
                ]
            ),
        )
        s.add_par(
            "technical_lifetime",
            pd.DataFrame(
                [
                    {**base, "year_vtg": v, "value": LIFETIME, "unit": "y"}
                    for v in [hist_vtg] + model_years
                ]
            ),
        )
        s.add_par(
            "historical_new_capacity",
            pd.DataFrame(
                [{**base, "year_vtg": hist_vtg, "value": gw / dur, "unit": "GW"}]
            ),
        )
        s.add_par("inv_cost", rt_inv[rt_inv.year_vtg >= first].assign(technology=TECH))
        fix = rt_fix.assign(technology=TECH)
        fix = fix[
            [(int(v), int(a)) in va_set for v, a in zip(fix.year_vtg, fix.year_act)]
        ]
        if not fix.empty:
            s.add_par("fix_cost", fix)
        s.add_par(
            "demand",
            pd.DataFrame(
                [
                    {
                        "node": NODE,
                        "commodity": COMM,
                        "level": LEVEL,
                        "year": y,
                        "time": "year",
                        "value": v,
                        "unit": "GWa",
                    }
                    for y, v in demand.items()
                ]
            ),
        )
    return pd.DataFrame(
        [
            {
                "offgrid_gw": gw,
                "cf": cf,
                "growth": growth,
                "demand_2025_twh": demand[first] * 8.76,
            }
        ]
    )
