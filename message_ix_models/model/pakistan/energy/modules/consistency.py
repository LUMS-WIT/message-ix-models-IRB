"""Pre-solve bound consistency fixes (``.methods.consistency_check``), made explicit.

The input workbooks do not solve as read: for example the 2030 lower bound on
``hydro_hc`` capacity cannot be reached under its new-capacity limits. Every issue found and fixed is
written to ``consistency.csv`` in the folder of the run. Fixes raise new-capacity limits
to the required value times ``headroom`` and drop first-year total-capacity floors that
history cannot meet.
"""

from message_ix_models.model.pakistan.energy.methods.consistency_check import (
    run_calibration_checks,
)


def apply(s, cfg):
    """Run the checks with auto-fix; return the issue table."""
    c = cfg.settings["consistency"]
    return run_calibration_checks(
        s, fix=True, headroom=c.get("headroom", 1.2), verbose=False
    )
