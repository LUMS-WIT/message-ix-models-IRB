"""Reserve margin for the electricity grid (relation ``res_marg``)."""

from message_ix_models.model.pakistan.energy.config import NODE
from message_ix_models.model.pakistan.energy.methods.reserve_margin import (
    update_reserve_margin,
)


def apply(s, cfg) -> None:
    """Write the res_marg coefficient of elec_t_d for the configured contingency."""
    update_reserve_margin(s, [NODE], contin=cfg.settings["reserve_margin"])
