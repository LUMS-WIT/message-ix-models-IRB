"""Checks run before and after every solve.

Each check returns a list of flags ``(severity, check, message)``. Severity ``error``
stops a run before the solve (pre-solve) or marks its results unusable (post-solve);
``warn`` is reported and kept in the run log.
"""
