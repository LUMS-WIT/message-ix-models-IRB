"""Command line for the models of Pakistan: ``mix-models pakistan ...``."""

from pathlib import Path

import click


@click.group("pakistan")
def cli():
    """Models of Pakistan's energy, water and land systems.

    The water and land model of the Indus basin has its own command,
    multisector-pak.
    """


@cli.group("energy")
@click.option(
    "--out",
    type=click.Path(file_okay=False, path_type=Path),
    help="Folder for results and the database. Default: pakistan/energy in the "
    "message-ix-models local data folder.",
)
@click.option(
    "--db",
    type=click.Path(path_type=Path),
    help="Database to use instead of the one in the results folder.",
)
@click.pass_obj
def energy(context, out, db):
    """MESSAGEix-Pakistan, the national energy model."""
    from message_ix_models.util import local_data_path

    out = out or local_data_path("pakistan", "energy", context=context)
    click.get_current_context().meta.update(out=out, db=db or out / "db" / "default")


def _meta(key):
    return click.get_current_context().meta[key]


@energy.command("list")
def list_scenarios():
    """List the scenarios supplied with the model."""
    from message_ix_models.model.pakistan.energy.config import DATA, load

    for folder in sorted(p for p in (DATA / "scenarios").iterdir() if p.is_dir()):
        click.echo(folder.name)
        for path in sorted(folder.glob("*.yaml")):
            cfg = load(path)
            click.echo(f"  {cfg.id:18} {cfg.title}")


@energy.command("build")
@click.argument(
    "workbook", required=False, type=click.Path(exists=True, path_type=Path)
)
@click.option("--force", is_flag=True, help="Read the workbook even if unchanged.")
def build_cmd(workbook, force):
    """Read the base, or your own WORKBOOK, into the database.

    "run" does this when needed.
    """
    from message_ix_models.model.pakistan.energy import build
    from message_ix_models.model.pakistan.energy.config import BASE

    mp = build.platform(_meta("db"))
    try:
        s = build.build_base(mp, workbook or BASE, force=force)
        click.echo(f"{s.model}/{s.scenario} v{s.version}: {s.annotation}")
    finally:
        mp.close_db()


@energy.command("export")
@click.argument("parameter")
def export_cmd(parameter):
    """Write one PARAMETER of the base to a CSV file that you can edit.

    Name the file under "parameters" in a scenario to use it.
    """
    import pandas as pd

    from message_ix_models.model.pakistan.energy.config import BASE

    try:
        df = pd.read_excel(BASE, sheet_name=parameter)
    except ValueError:
        raise click.ClickException(f"{parameter!r} is not in the base")
    path = Path(f"{parameter}.csv")
    if path.exists():
        raise click.ClickException(f"{path} exists already")
    df.to_csv(path, index=False)
    click.echo(f"{path}: {len(df)} rows")


@energy.command("run")
@click.argument("scenarios", nargs=-1, required=True)
@click.option("--report", is_flag=True, help="Also write a report in the IAMC format.")
@click.option("--no-solve", is_flag=True, help="Build and check only.")
@click.option(
    "--model-dir",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Folder with the GAMS equations of another message_ix version.",
)
def run_cmd(scenarios, report, no_solve, model_dir):
    """Build, check and solve SCENARIOS.

    Each is the name of a supplied scenario or group (see "list"), a YAML file, or a
    folder of YAML files.
    """
    from message_ix_models.model.pakistan.energy import build, run
    from message_ix_models.model.pakistan.energy.config import find

    try:
        paths = [path for name in scenarios for path in find(name)]
    except FileNotFoundError as e:
        raise click.ClickException(str(e))

    rows = []
    mp = build.platform(_meta("db"))
    try:
        for path in paths:
            row = run.run_one(
                mp,
                path,
                _meta("out"),
                report=report,
                solve=not no_solve,
                model_dir=model_dir,
            )
            rows.append(row)
            click.echo(row)
    finally:
        mp.close_db()
    click.echo(f"Results: {_meta('out')}")
    if any(row["status"] not in ("solved", "built") for row in rows):
        hint = (
            ""
            if model_dir
            else (
                ". The published scenarios need the equations of message_ix 3.9.0: use"
                " --model-dir"
            )
        )
        raise click.ClickException(
            f"not every scenario was solved; see the lines above{hint}"
        )


@energy.command("summary")
def summary_cmd():
    """Print the main results of all solved scenarios."""
    from message_ix_models.model.pakistan.energy.run import summary

    df = summary(_meta("out"))
    click.echo("No solved scenarios" if df.empty else df.to_string(index=False))
