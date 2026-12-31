"""Grid flexibility: storage cost and minimum storage build-out.

Storage (``stor_ppl``) produces only a dummy commodity. It is built when the solar and
wind curtailment relations, the operating reserve or the reserve margin require it, so
its cost and those relations decide how much the model builds. The rooftop share of the
curtailment relations is set in ``.energy.modules.rooftop``.
"""

import numpy as np
import pandas as pd

from message_ix_models.model.pakistan.energy.config import NODE

STOR = "stor_ppl"


def _interp(points: dict, years) -> dict:
    xs = sorted(points)
    return {y: float(np.interp(y, xs, [points[x] for x in xs])) for y in years}


def apply(s, cfg) -> None:
    """Write the storage cost path and the minimum installed storage."""
    f = cfg.flexibility
    inv = s.par("inv_cost", filters={"technology": [STOR], "node_loc": [NODE]})
    model_years = [
        int(y)
        for y in s.set("cat_year", filters={"type_year": ["firstmodelyear"]}).year
    ]
    first = model_years[0] if model_years else 2025
    inv = inv[inv.year_vtg >= first].copy()
    path = _interp(f["storage_cost"], inv.year_vtg.unique())
    inv["value"] = inv.year_vtg.map(path)
    with s.transact(
        f"flexibility: storage cost and minimum ({cfg.settings['flexibility']['level']})"
    ):
        s.add_par("inv_cost", inv)
        if f.get("storage_min_gw"):
            lo = pd.DataFrame(
                [
                    {
                        "node_loc": NODE,
                        "technology": STOR,
                        "year_act": y,
                        "value": v,
                        "unit": "GW",
                    }
                    for y, v in f["storage_min_gw"].items()
                ]
            )
            s.add_par("bound_total_capacity_lo", lo)
        if f.get("storage_input") is not None:
            # Electricity drawn per unit of storage activity (its losses). The global
            # value 0.25 is a 75% round trip; Li-ion is about 0.10 to 0.15.
            i = s.par("input", filters={"technology": [STOR], "node_loc": [NODE]})
            i = i[i.year_act >= first].assign(value=float(f["storage_input"]))
            s.add_par("input", i)
        if f.get("curtailment_tolerance", 1.0) != 1.0:
            _scale_tolerance(s, float(f["curtailment_tolerance"]), first)
        if f.get("gas_ct_new_up") is not None:
            # Cap on new gas turbines (GW per year), the cheaper competitor for firm
            # capacity and operating reserve.
            up = pd.DataFrame(
                [
                    {
                        "node_loc": NODE,
                        "technology": "gas_ct",
                        "year_vtg": y,
                        "value": float(f["gas_ct_new_up"]),
                        "unit": "GW",
                    }
                    for y in inv.year_vtg.unique()
                ]
            )
            s.add_par("bound_new_capacity_up", up)


def _scale_tolerance(s, k: float, first: int) -> None:
    """Raise the share of grid electricity that solar and wind may supply before curtailment.

    Each curtailment relation reads ``VRE generation - share x elec_t_d <= curtailment``.
    The grid coefficients (``elec_t_d``, ``h2_elec``) are multiplied by ``k``. Rooftop
    bins carry the grid coefficient inside their own (rooftop output is also load,
    see ``.energy.modules.rooftop.link_curtailment``), so they move by the same amount.
    Must run inside a transaction, after the rooftop module.
    """
    rels = [f"{v}_curtailment_{i}" for v in ("solar", "wind") for i in (1, 2, 3)]
    ra = s.par("relation_activity", filters={"relation": rels})
    ra = ra[ra.year_rel > first]
    grid = ra[ra.technology.isin(["elec_t_d", "h2_elec"])]
    load = grid[grid.technology == "elec_t_d"].set_index(["relation", "year_rel"]).value
    rt = ra[ra.technology.str.contains("_RT|_rt_", regex=True)].copy()
    rt["value"] = (
        rt.value
        + (k - 1) * rt.set_index(["relation", "year_rel"]).index.map(load).values
    )
    s.add_par(
        "relation_activity",
        pd.concat([grid.assign(value=grid.value * k), rt], ignore_index=True),
    )
