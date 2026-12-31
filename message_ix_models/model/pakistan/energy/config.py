"""Scenario configuration: one YAML file per scenario.

Every scenario starts from the same base workbook. A config lists what differs. Keys that are left out
take the defaults below, so a config only states what differs from the reference.
The modules in :data:`SOLAR` are skipped unless the config names at least one of them.

Example::

    id: TF_MOD_LO
    title: Rooftop panels 30 GW, 45 pct off-grid, moderate trajectory, low flexibility
    base: current-measures
    solar:
      rooftop_gw: 30
      offgrid_share: 0.45
      growth: {2025: 0.10, 2030: 0.08, 2035: 0.07, 2045: 0.05, 2055: 0.03}
      ceiling_gw: {2030: 8, 2035: 12, 2040: 16}
      potential_gw: 350
    offgrid: {cf: 0.16, growth: 0.0}
    flexibility:
      level: low

Setting a module to ``null`` skips it. An unknown key raises an error, so a misspelt
setting cannot be ignored without notice.
"""

import copy
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from message_ix_models.util import package_data_path

DATA = package_data_path("pakistan", "energy")
MODEL = "MESSAGEix-Pakistan"
NODE = "R12_PAK"

#: The base: one workbook with all sets and parameters.
BASE = DATA / "MESSAGEix-Pakistan-CurrentMeasures-SSP2.xlsx"

#: Grid flexibility storylines. ``rt_curtailment`` scales the utility-solar
#: coefficients of the solar curtailment relations when they are applied to rooftop.
#: storage_min_gw, rt_curtailment and curtailment_tolerance are scenario-design ASSUMPTIONS
#: from the team's 2026 scenario discussion, not sourced values. The 800 USD/kW storage cost is the inherited
#: MESSAGE-GLOBIOM value for stor_ppl. The declining "high" cost path is an
#: ASSUMPTION still to be sourced (e.g. NREL ATB utility battery storage) before
#: results are published.
FLEXIBILITY = {
    "low": {
        "storage_cost": {2025: 800, 2030: 800, 2050: 800},
        "rt_curtailment": 1.0,
        "storage_min_gw": {2030: 0.5},
    },
    "high": {
        "storage_cost": {2025: 800, 2030: 550, 2040: 400, 2050: 320},
        "rt_curtailment": 0.6,
        "storage_min_gw": {2030: 2.0},
        # Storyline: curtailment tolerance 30% above current levels.
        "curtailment_tolerance": 1.3,
    },
}

DEFAULTS = {
    "base": "current-measures",
    "reserve_margin": 0.15,
    "rooftop": {
        # Workbook with rooftop solar data. It is not supplied with the package.
        "calibration": os.environ.get("PAKISTAN_VRE_CALIBRATION"),
        "ssp": "SSP2",
        "daytime_share": 0.35,
    },
    "solar": {
        # utility_gw: NEPRA State of Industry Report 2025, Table 4 (680 MW + 100 MW
        # K-Electric, June 2025). rooftop_gw: all mapped panels, on and off the grid.
        "utility_gw": 0.78,
        "rooftop_gw": 30,
        "offgrid_share": 0.45,
        "adjustment_vintage": 2020,
        "growth": None,
        "ceiling_gw": None,
        "ceiling_rt_share": 0.5,
        "potential_gw": None,
        "potential_rt_share": 0.3,
        "ut_build": None,
    },
    "offgrid": {"cf": 0.16, "growth": 0.0},
    "flexibility": {"level": "low"},
    "consistency": {"headroom": 1.2},
    "fuels": None,
    "sector_emissions": None,
    "parameters": None,
    "solve_options": {},
}


#: Modules of distributed solar. They are used only if a scenario names one of them.
SOLAR = ("rooftop", "solar", "offgrid", "flexibility")


def _merge(base: dict, over: dict) -> dict:
    """Return ``base`` updated recursively with ``over``."""
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = (
            _merge(out[k], v)
            if isinstance(v, dict) and isinstance(out.get(k), dict)
            else v
        )
    return out


#: Keys accepted per section, where these are not simply the keys of ``DEFAULTS``.
ALLOWED = {
    "rooftop": {*DEFAULTS["rooftop"], "link_curtailment", "drop_floors"},
    "flexibility": {
        "level",
        "storage_cost",
        "rt_curtailment",
        "storage_min_gw",
        "curtailment_tolerance",
        "storage_input",
        "gas_ct_new_up",
    },
    "fuels": {"coal_adder", "gas_adder", "from_year"},
}


def _check_keys(raw: dict, path: Path) -> None:
    """Raise ``ValueError`` for settings that no module reads."""
    unknown = [k for k in raw if k not in DEFAULTS]
    for section, values in raw.items():
        if (
            section in ("solve_options", "parameters")
            or section in unknown
            or not isinstance(values, dict)
        ):
            continue
        allowed = ALLOWED.get(section, set(DEFAULTS[section] or {}))
        unknown += [f"{section}.{k}" for k in values if k not in allowed]
    if unknown:
        raise ValueError(f"{path}: unknown settings {unknown}")


@dataclass
class Config:
    """A scenario: its id, title and resolved module settings."""

    id: str
    title: str
    settings: dict = field(default_factory=dict)
    path: Path | None = None

    @property
    def workbook(self) -> Path:
        """The base, or the user's own workbook, relative to the scenario file."""
        base = self.settings["base"]
        return BASE if base == "current-measures" else self.path.parent / base

    @property
    def flexibility(self) -> dict:
        """Flexibility storyline values, with any explicit overrides from the config."""
        f = self.settings["flexibility"] or {"level": "low"}
        return _merge(
            FLEXIBILITY[f["level"]], {k: v for k, v in f.items() if k != "level"}
        )


def load(path: str | Path) -> Config:
    """Read a config file and fill in defaults."""
    path = Path(path)
    raw = yaml.safe_load(path.read_text())
    cid = raw.pop("id", path.stem)
    title = raw.pop("title", cid)
    _check_keys(raw, path)
    if all(raw.get(name) is None for name in SOLAR):
        raw.update(dict.fromkeys(SOLAR))
    return Config(id=cid, title=title, settings=_merge(DEFAULTS, raw), path=path)


def find(name: str) -> list[Path]:
    """Scenario files for ``name``.

    ``name`` is a YAML file, a folder of YAML files, or the name of a scenario or group of
    scenarios supplied with the package.
    """
    path = Path(name)
    for folder in (path, DATA / "scenarios" / name):
        if folder.is_dir():
            return sorted(folder.glob("*.yaml"))
    if path.is_file():
        return [path]
    if found := sorted((DATA / "scenarios").glob(f"*/{name}.yaml")):
        return found
    raise FileNotFoundError(f"{name!r} is not a file, a folder or a supplied scenario")
