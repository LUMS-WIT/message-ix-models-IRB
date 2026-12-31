"""Project database and base scenarios.

All runs use a dedicated local HSQLDB database, so they never touch the default ixmp
platform. A base scenario is read from its workbook once and reused by every run: each
run clones it, which takes seconds instead of the minutes ``read_excel`` needs.
"""

import hashlib
from pathlib import Path

import ixmp
import message_ix

from message_ix_models.model.pakistan.energy.config import MODEL


def platform(path: Path) -> ixmp.Platform:
    """Open the database at ``path``, creating it on first use."""
    path.parent.mkdir(parents=True, exist_ok=True)
    return ixmp.Platform(backend="jdbc", driver="hsqldb", path=str(path))


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def build_base(mp, workbook: Path, force: bool = False) -> message_ix.Scenario:
    """Return the base scenario from ``workbook``, reading the workbook only if it changed.

    The workbook digest is stored in the scenario's annotation; a different digest, or
    ``force``, triggers a fresh read into a new version.
    """
    digest = _digest(workbook)
    name = f"base__{workbook.stem}"
    try:
        s = message_ix.Scenario(mp, MODEL, name)
        if not force and digest in (s.annotation or ""):
            return s
    except Exception:
        pass
    s = message_ix.Scenario(
        mp, MODEL, name, version="new", annotation=f"{workbook.name} sha256:{digest}"
    )
    s.read_excel(str(workbook), add_units=True, commit_steps=False, init_items=True)
    if s.has_solution():
        s.remove_solution()
    s.set_as_default()
    return s
