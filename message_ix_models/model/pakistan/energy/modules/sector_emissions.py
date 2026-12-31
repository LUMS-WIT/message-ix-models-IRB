"""Accounting of CO2 from industry, transport and buildings.

``sector_emissions: true`` adds the emission types ``TCE_CO2_ind``, ``TCE_CO2_trp`` and
``TCE_CO2_r_c``, so that a scenario can limit each sector with ``bound_emission``.
"""

from message_ix_models.model.pakistan.energy.methods.emissions import (
    add_sector_accounting,
)


def apply(s, cfg) -> None:
    """Add the emission types."""
    if cfg.settings["sector_emissions"]:
        add_sector_accounting(s)
