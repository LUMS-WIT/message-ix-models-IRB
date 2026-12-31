"""Run one scenario config end to end, or a folder of configs.

Each run appends one row to ``run_log.csv`` in the output folder and writes
``<id>/indicators.csv`` and ``<id>/flags.csv``. Files from an earlier run of the same
id are removed first, so a failed run never leaves old results behind. With
``report=True`` it also writes a report in the IAMC format.
"""

import datetime as dt
import time
import traceback
from pathlib import Path

import pandas as pd

from message_ix_models.model.pakistan.energy import build
from message_ix_models.model.pakistan.energy.checks import postsolve, presolve
from message_ix_models.model.pakistan.energy.config import MODEL, load
from message_ix_models.model.pakistan.energy.modules import ORDER

LOG_COLUMNS = [
    "id",
    "started",
    "status",
    "flags",
    "errors",
    "objective",
    "version",
    "seconds",
]


def _log(row: dict, out_dir: Path) -> None:
    path = out_dir / "run_log.csv"
    pd.DataFrame([row]).reindex(columns=LOG_COLUMNS).to_csv(
        path, mode="a", header=not path.exists(), index=False
    )


def run_one(
    mp,
    cfg_path,
    out_dir: Path,
    report: bool = False,
    solve: bool = True,
    model_dir: Path | None = None,
) -> dict:
    """Build, check, solve and summarise one config. Returns the run-log row.

    ``model_dir`` is a folder with the GAMS equations of another version of message_ix.
    """
    cfg = load(cfg_path)
    out = Path(out_dir) / cfg.id
    out.mkdir(parents=True, exist_ok=True)
    for name in ["indicators", "flags", *(key for key, _ in ORDER)]:
        (out / f"{name}.csv").unlink(missing_ok=True)
    (out / "traceback.txt").unlink(missing_ok=True)
    row = {
        "id": cfg.id,
        "started": dt.datetime.now().isoformat(timespec="seconds"),
        "status": "",
        "flags": 0,
    }
    t0 = time.time()
    try:
        base = build.build_base(mp, cfg.workbook)
        s = base.clone(
            MODEL,
            cfg.id,
            annotation=f"{cfg.title} | config {cfg.path.name}",
            keep_solution=False,
        )
        results = {}
        for key, module in ORDER:
            if cfg.settings.get(key) is not None:
                result = results[key] = module.apply(s, cfg)
                if isinstance(result, pd.DataFrame) and not result.empty:
                    result.to_csv(out / f"{key}.csv", index=False)
        flags = presolve.run(s, cfg, results.get("solar"))
        if any(f[0] == "error" for f in flags):
            row["status"] = "presolve_error"
        elif solve:
            s.set_as_default()
            s.solve(
                case=f"{MODEL}__{cfg.id}__v{s.version}",
                quiet=True,
                solve_options=cfg.settings.get("solve_options") or {},
                **({"model_dir": Path(model_dir).resolve()} if model_dir else {}),
            )
            ind = postsolve.indicators(s)
            ind.to_csv(out / "indicators.csv")
            flags += postsolve.run(s, cfg, ind)
            row["status"] = "solved"
            row["objective"] = float(s.var("OBJ")["lvl"])
            if report:
                from message_ix_models.model.pakistan.energy.report.iamc import (
                    report as iamc,
                )

                iamc(
                    mp=mp,
                    scen=s,
                    out_dir=str(out),
                    out_file_timestamp=cfg.id,
                    IDEA_format=False,
                )
        else:
            row["status"] = "built"
        row["version"] = s.version
        pd.DataFrame(flags, columns=["severity", "check", "message"]).to_csv(
            out / "flags.csv", index=False
        )
        row["flags"] = len(flags)
        row["errors"] = sum(f[0] == "error" for f in flags)
    except Exception as e:  # keep the batch going; the log says what failed
        row["status"] = (
            f"failed: {type(e).__name__}: {str(e).splitlines()[0] if str(e) else ''}"[
                :300
            ]
        )
        (out / "traceback.txt").write_text(traceback.format_exc())
    row["seconds"] = round(time.time() - t0)
    _log(row, Path(out_dir))
    return row


def summary(out_dir: Path, ids=None, year_cols=(2030, 2035, 2050)) -> pd.DataFrame:
    """One row per run and year: the indicators of every solved run."""
    frames = []
    for d in sorted(Path(out_dir).glob("*/indicators.csv")):
        if ids and d.parent.name not in ids:
            continue
        df = pd.read_csv(d, index_col=0)
        df.index.name = "year"
        frames.append(
            df.loc[df.index.isin(year_cols)].assign(id=d.parent.name).reset_index()
        )
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if not out.empty:
        cols = [c for c in out.columns if c not in ("id", "year", "objective")]
        sig = out.groupby("id")[cols].apply(lambda g: tuple(g.round(2).values.ravel()))
        dup = sig[sig.duplicated(keep=False)]
        if not dup.empty:
            print(
                "WARNING: identical results for different configs:", sorted(dup.index)
            )
    return out
