"""Structural checks on a built scenario, before it is solved."""

import pandas as pd

from message_ix_models.model.pakistan.energy.config import NODE
from message_ix_models.model.pakistan.energy.methods import solar_sensitivity as ss
from message_ix_models.model.pakistan.energy.modules.rooftop import (
    CURTAILMENT,
    RT_BINS,
    RT_HIST,
    UT_BINS,
    UT_HIST,
)
from message_ix_models.model.pakistan.energy.modules.solar import resolve


def curtailment_membership(s, cfg):
    """Every solar resource technology must sit in all three curtailment relations."""
    if cfg.settings["rooftop"] is None:
        return []
    if not cfg.settings["rooftop"].get("link_curtailment", True):
        return [("warn", "curtailment_membership", "link_curtailment is off")]
    ra = s.par("relation_activity", filters={"relation": CURTAILMENT})
    have = ra.groupby("technology").relation.nunique()
    techs = set(map(str, s.set("technology")))
    flags = []
    for tec in UT_BINS + RT_BINS + UT_HIST + RT_HIST:
        if tec in techs and have.get(tec, 0) < len(CURTAILMENT):
            flags.append(
                (
                    "error",
                    "curtailment_membership",
                    f"{tec} in {have.get(tec, 0)}/3 curtailment relations",
                )
            )
    return flags


def stock_floor(solar: pd.DataFrame | None):
    """Warn when the 2025 energy balance forces more solar than the config asks for.

    ``solar`` is the table returned by ``.energy.modules.solar.apply``.
    """
    if solar is None or solar.empty:
        return []
    return [
        (
            "warn",
            "stock_floor",
            f"{r.technology}: config {r.target_gw:.1f} GW, 2025 balance needs "
            f"{r.older_gw + r.bin_2025_gw_after:.1f} GW, which the model uses",
        )
        for r in solar[solar.floored].itertuples()
    ]


def installed_base(s, cfg):
    """Capacity recorded on the solar plant technologies must equal the configured stock.

    This checks what the config wrote. The resource bins that generate can hold more: see
    ``stock_floor``.
    """
    p = resolve(cfg.settings["solar"])
    if p is None:
        return []
    dur = ss._duration_map(s)
    first = ss._first_model_year(s)
    ut, _ = ss._alive_cap_at_year(s, NODE, "solar_pv_ppl", first, dur)
    rt, _ = ss._alive_cap_at_year(s, NODE, "solar_pv_rt_ppl", first, dur)
    flags = []
    for name, got, want in (
        ("total", ut + rt, p["installed_gw"]),
        ("rooftop", rt, p["installed_gw"] * p["rt_share"]),
    ):
        if abs(got - want) > 0.01 * max(want, 1):
            flags.append(
                (
                    "error",
                    "installed_base",
                    f"{name} solar alive in {first}: {got:.2f} GW, config {want:.2f} GW",
                )
            )
    return flags


def storage_available(s, cfg):
    """Storage must exist, have a cost and be in the curtailment relations."""
    flags = []
    if "stor_ppl" not in set(map(str, s.set("technology"))):
        return [("error", "storage_available", "stor_ppl missing")]
    if s.par("inv_cost", filters={"technology": ["stor_ppl"]}).empty:
        flags.append(("error", "storage_available", "stor_ppl has no inv_cost"))
    ra = s.par(
        "relation_activity",
        filters={"relation": CURTAILMENT, "technology": ["stor_ppl"]},
    )
    if ra.relation.nunique() < len(CURTAILMENT):
        flags.append(
            (
                "error",
                "storage_available",
                "stor_ppl missing from curtailment relations",
            )
        )
    return flags


CHECKS = [curtailment_membership, installed_base, storage_available]


def run(s, cfg, solar: pd.DataFrame | None = None):
    """Return the flags of all pre-solve checks."""
    return [f for check in CHECKS for f in check(s, cfg)] + stock_floor(solar)
