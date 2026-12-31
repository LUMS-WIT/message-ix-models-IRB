"""The multi-sector pipeline, one function per step.

1. :func:`build_energy` -- the national energy model from its Excel workbook.
2. :func:`relax_energy` -- drop constraints that bind once water enters.
3. :func:`build_nexus` -- clone, add the NEST water/land module.
4. :func:`calibrate_nexus` -- consistency check + documented fixes.
5. :func:`solve` -- solve, with the irrigation floor as a soft bound.

:func:`run` chains 2-5. Each step takes the open platform and the loaded
configuration (:mod:`.config`) and returns the scenario it worked on, so the
steps can also be called from a notebook.
"""

import gc
import logging
import threading
import time
from contextlib import contextmanager

import pandas as pd

from .calibration import calibrate
from .config import expand, nexus_scenario_name, output_dir

log = logging.getLogger(__name__)


def load(mp, cfg: dict, scenario: str, version: int | None = None, retries: int = 4):
    """A scenario of ``cfg["model"]``. Retries briefly: right after the
    platform opens, HSQLDB can still be replaying its log."""
    import message_ix

    for attempt in range(retries):
        try:
            kw = {"version": version} if version else {}
            return message_ix.Scenario(mp, model=cfg["model"], scenario=scenario, **kw)
        except Exception:  # noqa: BLE001
            if attempt == retries - 1:
                raise
            time.sleep(1.5)


@contextmanager
def db_closed_during_gams(mp, enabled: bool = True):
    """Close the Java database while GAMS runs, and reopen it to read the solution.

    HSQLDB holds the whole database in the Java heap. The model input is already in
    a GDX file when GAMS starts, so the database is not needed until GAMS is done.
    Java cannot be restarted within a process; instead the database is closed and
    Java is asked to collect garbage, after which it returns the memory to the
    operating system. Applies to the JDBC backend only (``solve.close_db``).
    """
    from ixmp.backend.jdbc import JDBCBackend
    from ixmp.model import gams

    backend = mp._backend
    if not enabled or not isinstance(backend, JDBCBackend):
        yield
        return

    original = gams.run

    def run_with_db_closed(*args, **kwargs):
        import jpype

        t0 = time.perf_counter()
        backend.close_db()
        gc.collect()
        jpype.java.lang.System.gc()
        log.info(f"[mem] database closed for GAMS ({time.perf_counter() - t0:.0f} s); {memory_now()}")
        try:
            with timed("GAMS (model generation + solver)"):
                return original(*args, **kwargs)
        finally:
            t0 = time.perf_counter()
            backend.open_db()
            log.info(f"[mem] database reopened ({time.perf_counter() - t0:.0f} s); {memory_now()}")

    gams.run = run_with_db_closed
    try:
        yield
    finally:
        gams.run = original


def solve(scen, cfg: dict):
    s = cfg["solve"]
    case = f"{scen.model}__{scen.scenario}__v{scen.version}"
    log.info(f"solving {case}")
    with db_closed_during_gams(scen.platform, enabled=s.get("close_db", False)):
        scen.solve(solve_options=s.get("solve_options", {}), case=case, gams_args=s.get("gams_args", []))
    log.info(f"solved {case}: OBJ = {scen.var('OBJ')['lvl']:.6g}")
    # Each run clones a new version; make the solved one the default so that
    # `report`/`compare` (which load the default version) read this run.
    scen.set_as_default()
    return scen


def build_energy(mp, cfg: dict, solve_it: bool = True):
    """The national energy model as a new version of ``energy.scenario``."""
    import message_ix

    from message_ix_models.util import package_data_path

    e = cfg["energy"]
    path = expand(e["excel"], cfg.get("nest_repo"))
    if not path.exists():
        # Use the copy supplied with message_ix_models
        path = package_data_path("pakistan", "energy", path.name)
    if not path.exists():
        raise FileNotFoundError(f"energy workbook not found: {path} (set energy.excel or nest_repo)")
    scen = message_ix.Scenario(mp, model=cfg["model"], scenario=e["scenario"], version="new")
    log.info(f"reading {path}")
    scen.read_excel(path, add_units=True, commit_steps=False, init_items=True)
    scen.set_as_default()
    if solve_it:
        solve(scen, cfg)
    return scen


def relax_energy(mp, cfg: dict):
    """Remove the ``energy.relax`` constraints from the energy baseline
    (idempotent). The removed rows are saved as CSV for reference."""
    scen = load(mp, cfg, cfg["energy"]["scenario"])
    if scen.has_solution():
        scen.remove_solution()
    out = output_dir(cfg, "energy_relaxed")
    removed = []
    with scen.transact("NEST: relax energy constraints that bind with water costs"):
        for par, techs in cfg["energy"].get("relax", {}).items():
            for tec in techs:
                df = scen.par(par, filters={"technology": [tec]})
                if df.empty:
                    continue
                df.to_csv(out / f"removed_{par}_{tec}.csv", index=False)
                scen.remove_par(par, df)
                removed.append(f"{par}[{tec}]")
    log.info("removed: " + (", ".join(removed) or "nothing (already relaxed)"))
    return scen


def input_ssps(cfg: dict) -> dict[str, str]:
    """The SSP each SSP-dependent input of the run was built for.

    - municipal/manufacturing demand, node population and socioeconomic groups:
      ``data/water/demands/harmonized/<code>/build_info.yaml`` (``ssp:``), written by
      the demand builder; without it, the SSP in the file names (``ssp2_*``);
    - food demand: ``food_demand_ssp`` in ``data/water/crops/config.yaml`` (the
      source table only has SSP2 crop demand);
    - national energy model: ``energy.ssp`` in this config.
    """
    import re

    import yaml

    from message_ix_models.util import package_data_path

    code = cfg["basin"]["code"]
    out = {}
    dem = package_data_path("water", "demands", "harmonized", code)
    info = dem / "build_info.yaml"
    if info.exists():
        out["water demand and population"] = str(yaml.safe_load(info.read_text())["ssp"])
    else:
        m = {re.match(r"(ssp\d)_", p.name).group(1).upper() for p in dem.glob("ssp*_*.csv")}
        if len(m) == 1:
            out["water demand and population"] = m.pop()
    crops = yaml.safe_load(package_data_path("water", "crops", "config.yaml").read_text())
    if crops.get("food_demand_ssp"):
        out["food demand"] = str(crops["food_demand_ssp"])
    if cfg["energy"].get("ssp"):
        out["energy model"] = str(cfg["energy"]["ssp"])
    return out


def check_ssp(cfg: dict) -> dict[str, str]:
    """Stop (or warn) when ``nexus.ssp`` differs from the SSP an input was built for.

    ``nexus.ssp_check``: ``error`` (default) raises, ``warn`` logs, ``off`` skips.
    """
    mode = cfg["nexus"].get("ssp_check", "error")
    ssp = cfg["nexus"]["ssp"]
    found = input_ssps(cfg)
    if mode == "off":
        return found
    bad = {k: v for k, v in found.items() if v.upper() != str(ssp).upper()}
    if bad:
        msg = (f"nexus.ssp = {ssp}, but these inputs are built for another SSP: "
               + ", ".join(f"{k} = {v}" for k, v in bad.items())
               + ". Rebuild them (e.g. build_demands_IRBP.py --ssp ...), or set "
               "nexus.ssp_check=warn to run anyway.")
        if mode == "warn":
            log.warning(msg)
        else:
            raise ValueError(msg)
    else:
        log.info(f"SSP check: nexus.ssp = {ssp} matches " + (", ".join(found) or "no inputs"))
    return found


def nexus_context(mp, cfg: dict, scenario: str | None = None):
    """The message_ix_models Context the water module builds from."""
    check_ssp(cfg)
    from message_ix_models import Context
    from message_ix_models.model.water.cli import water_ini
    from message_ix_models.model.water.config import Config

    n, code = cfg["nexus"], cfg["basin"]["code"]
    c = Context()
    c.handle_cli_args(model_name=cfg["model"], scenario_name=cfg["energy"]["scenario"])
    # Let the context use the open database, not the default ixmp platform
    platforms = c.core._platforms
    platforms._platforms[platforms.to_key((), c.core.platform_info)] = mp
    c.update(regions=code)
    water = Config.from_context(c)
    c.region_node_map = dict(cfg["basin"].get("region_node_map") or {})
    c.ssp = n["ssp"]
    water.update(RCP=n["rcp"], SDG=n["sdg"], REL=n["rel"], time=n["time"], nexus_set=n["nexus_set"])
    c.output_model = cfg["model"]
    c.output_scenario = nexus_scenario_name(cfg, scenario)
    for k, v in (n.get("context") or {}).items():
        # Settings of the water module, or additions to them in this repository
        setattr(water if k in Config.__dataclass_fields__ else c, k, v)
    water_ini(c, code, None)
    return c


def build_nexus(mp, cfg: dict, scenario: str | None = None):
    """Clone the (relaxed) energy baseline and add the NEST water/land module."""
    from message_ix_models.model.water.build import main as water_build

    name = nexus_scenario_name(cfg, scenario)
    context = nexus_context(mp, cfg, name)
    base = load(mp, cfg, cfg["energy"]["scenario"])
    scen = base.clone(model=cfg["model"], scenario=name, keep_solution=False)
    log.info(f"cloned {base.scenario} v{base.version} -> {scen.scenario} v{scen.version}")
    water_build(context, scen)
    return scen


def calibrate_nexus(scen, cfg: dict) -> pd.DataFrame:
    changes = calibrate(scen, cfg)
    path = output_dir(cfg, scen.scenario) / "calibration_log.csv"
    changes.to_csv(path, index=False)
    log.info(f"{len(changes)} calibration change(s); log: {path}")
    return changes


def _used_gb() -> float:
    """Private memory (GB) of this process, Java included, and of its children (GAMS, CPLEX)."""
    import psutil

    total, me = 0, psutil.Process()
    for p in [me, *me.children(recursive=True)]:
        try:
            m = p.memory_info()
            total += getattr(m, "private", m.rss)
        except psutil.Error:  # the child has just ended
            pass
    return total / 1e9


def memory_now() -> str:
    import psutil

    return f"used {_used_gb():.1f} GB, free RAM {psutil.virtual_memory().available / 1e9:.1f} GB"


class timed:
    """Log wall-clock time and peak memory of one workflow step: ``with timed("build"): ...``.

    Memory is sampled every `interval` seconds: the peak of :func:`_used_gb` and the
    lowest free RAM of the PC during the step.
    """

    def __init__(self, step: str, interval: float = 5.0):
        self.step, self.interval = step, interval

    def _sample(self):
        import psutil

        while True:
            self.peak = max(self.peak, _used_gb())
            self.free = min(self.free, psutil.virtual_memory().available / 1e9)
            if self._stop.wait(self.interval):
                return

    def __enter__(self):
        self.t0 = time.perf_counter()
        self.peak, self.free = 0.0, float("inf")
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()
        log.info(f"[time] {self.step}: start")
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join()
        log.info(f"[time] {self.step}: {(time.perf_counter() - self.t0) / 60:.1f} min")
        log.info(f"[mem] {self.step}: peak {self.peak:.1f} GB, lowest free RAM {self.free:.1f} GB")
        return False


def export_excel(scen, cfg: dict):
    """Write all sets and parameters of `scen` to one Excel workbook (the input
    baseline; read back with ``Scenario.read_excel``)."""
    path = output_dir(cfg, scen.scenario) / f"{scen.scenario}_v{scen.version}.xlsx"
    with timed("export to Excel"):
        scen.to_excel(path)
    log.info(f"wrote {path}")
    return path


def clone(mp, cfg: dict, source: str, target: str, version: int | None = None):
    """Copy a built scenario under a new name, without its solution, so inputs
    can be changed and re-solved without rebuilding the water module."""
    base = load(mp, cfg, source, version)
    scen = base.clone(model=cfg["model"], scenario=target, keep_solution=False)
    log.info(f"cloned {base.scenario} v{base.version} -> {scen.scenario} v{scen.version}")
    return scen


def run(mp, cfg: dict, scenario: str | None = None, relax: bool = True):
    """Relax the energy baseline, build, calibrate and solve the nexus."""
    if relax:
        with timed("relax energy baseline"):
            relax_energy(mp, cfg)
    with timed("build nexus"):
        scen = build_nexus(mp, cfg, scenario)
    with timed("calibrate"):
        calibrate_nexus(scen, cfg)
    with timed("solve (write GDX + GAMS + read solution)"):
        solve(scen, cfg)
    return scen
