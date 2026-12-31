"""Checks on a solved scenario, read from the solution (not from the IAMC report).

``indicators`` returns the per-year numbers the checks and the scenario summary use.
Generation is read from the activity of the solar resource technologies, capacity from
``CAP`` of the solar power plant technologies, so the two cannot drift apart the way the
reported variables did in August 2026.
"""

import pandas as pd

from message_ix_models.model.pakistan.energy.config import NODE
from message_ix_models.model.pakistan.energy.modules.rooftop import (
    RT_BINS,
    RT_HIST,
    UT_BINS,
    UT_HIST,
)

GWA_TWH = 8.76
YEARS = [2025, 2030, 2035, 2040, 2050]
#: Heuristic upper bound on the annual solar capacity factor; compare with the
#: capacity factors in VRE_calibration_SSP_dev_v14.xlsx and tighten if needed.
MAX_SOLAR_CF = 0.27
#: Largest acceptable fall between consecutive periods for these quantities.
MAX_DROP = 0.30


def _act(s, techs) -> pd.Series:
    a = s.var("ACT", filters={"technology": techs, "node_loc": [NODE]})
    return a.groupby("year_act").lvl.sum() if not a.empty else pd.Series(dtype=float)


def _cap(s, techs) -> pd.Series:
    c = s.var("CAP", filters={"technology": techs, "node_loc": [NODE]})
    return c.groupby("year_act").lvl.sum() if not c.empty else pd.Series(dtype=float)


def _elec_input(s, techs) -> pd.Series:
    """Electricity drawn by ``techs`` per year (GWa): activity times input coefficient."""
    a = s.var("ACT", filters={"technology": techs, "node_loc": [NODE]})
    i = s.par(
        "input",
        filters={"technology": techs, "node_loc": [NODE], "commodity": ["electr"]},
    )
    if a.empty or i.empty:
        return pd.Series(dtype=float)
    m = a.merge(
        i, on=["node_loc", "technology", "year_vtg", "year_act", "mode", "time"]
    )
    return (m.lvl * m.value).groupby(m.year_act).sum()


def indicators(s) -> pd.DataFrame:
    """Key per-year results, in TWh, GW and Mt CO2."""
    out = pd.DataFrame(index=YEARS)
    out["solar_ut_twh"] = _act(s, UT_BINS + UT_HIST) * GWA_TWH
    out["solar_rt_twh"] = _act(s, RT_BINS + RT_HIST) * GWA_TWH
    # Capacity from the generating bins: the 2025 bins are outside the solar_ppl_res
    # relations, so CAP of solar_pv_ppl / solar_pv_rt_ppl undercounts the stock.
    out["solar_ut_gw"] = _cap(s, UT_BINS + UT_HIST)
    out["solar_rt_gw"] = _cap(s, RT_BINS + RT_HIST)
    out["offgrid_gw"] = _cap(s, ["solar_offgrid"])
    out["offgrid_twh"] = _act(s, ["solar_offgrid"]) * GWA_TWH
    out["storage_gw"] = _cap(s, ["stor_ppl"])
    # The activity of a curtailment step is the solar output above its threshold; only the
    # input share of it (0.15, 0.25, 0.35) is electricity lost.
    out["curtail_twh"] = (
        _elec_input(
            s, ["solar_curtailment1", "solar_curtailment2", "solar_curtailment3"]
        )
        * GWA_TWH
    )
    out["coal_twh"] = (
        _act(s, ["coal_ppl", "coal_ppl_u", "coal_adv", "coal_adv_ccs"]) * GWA_TWH
    )
    out["gas_twh"] = _act(s, ["gas_cc", "gas_ct", "gas_ppl", "gas_cc_ccs"]) * GWA_TWH
    out["grid_twh"] = _act(s, ["elec_t_d"]) * GWA_TWH
    emi = s.var(
        "EMISS", filters={"node": [NODE], "emission": ["CO2"], "type_tec": ["all"]}
    )
    if not emi.empty:
        # EMISS is in the model's emission unit (Mt C for MESSAGE-GLOBIOM); convert to CO2.
        out["co2_mt"] = emi.groupby("year").lvl.sum() * 44 / 12
    obj = s.var("OBJ")["lvl"]
    out["objective"] = obj
    return out.fillna(0.0).round(3)


def run(s, cfg, ind: pd.DataFrame | None = None):
    ind = indicators(s) if ind is None else ind
    flags = []
    cap = ind.solar_ut_gw + ind.solar_rt_gw
    gen = ind.solar_ut_twh + ind.solar_rt_twh
    cf = (gen / (cap * GWA_TWH)).where(cap > 0)
    for y, v in cf.items():
        if v > MAX_SOLAR_CF:
            flags.append(
                (
                    "error",
                    "solar_cf",
                    f"{y}: solar CF {v:.2f} > {MAX_SOLAR_CF} ({gen[y]:.0f} TWh on {cap[y]:.1f} GW)",
                )
            )
    for side in ("ut", "rt"):
        c, g = ind[f"solar_{side}_gw"], ind[f"solar_{side}_twh"]
        for y in YEARS:
            if c[y] > 0 and g[y] / (c[y] * GWA_TWH) > MAX_SOLAR_CF:
                flags.append(
                    (
                        "error",
                        f"solar_cf_{side}",
                        f"{y}: {side} CF {g[y] / (c[y] * GWA_TWH):.2f}",
                    )
                )
    for col in ("gas_twh", "grid_twh"):
        s_ = ind[col]
        for a, b in zip(YEARS, YEARS[1:]):
            if s_[a] > 1 and s_[b] < (1 - MAX_DROP) * s_[a]:
                flags.append(
                    ("warn", f"drop_{col}", f"{a}->{b}: {s_[a]:.0f} -> {s_[b]:.0f} TWh")
                )
    if (ind.storage_gw <= 1e-6).all():
        flags.append(("warn", "storage_zero", "no storage built in any year"))
    return flags
