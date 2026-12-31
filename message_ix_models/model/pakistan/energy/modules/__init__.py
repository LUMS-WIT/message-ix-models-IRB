"""Modules that change one aspect of a scenario, each with ``apply(scenario, config)``."""

from message_ix_models.model.pakistan.energy.modules import (
    consistency,
    flexibility,
    fuels,
    offgrid,
    parameters,
    reserve_margin,
    rooftop,
    sector_emissions,
    solar,
)

#: Order in which the modules are applied. A module whose setting is ``null`` is skipped.
ORDER = [
    ("sector_emissions", sector_emissions),
    ("parameters", parameters),
    ("reserve_margin", reserve_margin),
    ("rooftop", rooftop),
    ("solar", solar),
    ("offgrid", offgrid),
    ("flexibility", flexibility),
    ("fuels", fuels),
    ("consistency", consistency),
]
