"""Changes to parameters of the base, given in the scenario file.

Each entry names a parameter and says how to change it::

    parameters:
      # Rows from a CSV file, which replace rows with the same index or are added
      bound_emission: limits.csv
      # One change to the rows that match ``where``: value, multiply, add or remove
      demand:
        where: {commodity: transport, year: [2030, 2035]}
        multiply: 1.1
      # Several changes, in order
      inv_cost:
        - {where: {technology: solar_pv_ppl}, multiply: 0.8}
        - {where: {technology: wind_ppl}, multiply: 0.9}

The path of a CSV file is relative to the scenario file.
"""

import pandas as pd

ACTIONS = ("value", "multiply", "add", "remove")


def _from_csv(s, name: str, path) -> pd.DataFrame:
    # Accept files with either delimiter
    df = pd.read_csv(path, sep=None, engine="python")
    expected = {*s.idx_names(name), "value", "unit"}
    if set(df.columns) != expected:
        raise ValueError(
            f"{path}: columns are {sorted(df.columns)}; {name} needs {sorted(expected)}"
        )
    return df


def _change(s, name: str, change: dict) -> tuple[str, pd.DataFrame]:
    """Return the action and the changed rows, or the rows to remove."""
    where = change.get("where", {})
    action = [k for k in change if k != "where"]
    if len(action) != 1 or action[0] not in ACTIONS:
        raise ValueError(f"parameters.{name}: give exactly one of {', '.join(ACTIONS)}")
    if unknown := set(where) - set(s.idx_names(name)):
        raise ValueError(
            f"parameters.{name}: {sorted(unknown)} not in {s.idx_names(name)}"
        )
    where = {k: v if isinstance(v, list) else [v] for k, v in where.items()}
    df = s.par(name, filters=where)
    for dim, labels in where.items():
        if missing := {str(x) for x in labels} - set(df[dim].astype(str)):
            raise ValueError(
                f"parameters.{name}: no rows with {dim} {sorted(missing)} match"
            )
    number = change[action[0]]
    if action[0] == "value":
        df["value"] = float(number)
    elif action[0] == "multiply":
        df["value"] *= number
    elif action[0] == "add":
        df["value"] += number
    return action[0], df


def apply(s, cfg) -> pd.DataFrame:
    """Apply the changes in order. Return every row written or removed."""
    done = []
    known = set(s.par_list())
    for name, changes in cfg.settings["parameters"].items():
        if name not in known:
            raise ValueError(f"parameters: {name!r} is not a MESSAGEix parameter")
        for change in changes if isinstance(changes, list) else [changes]:
            if isinstance(change, str):
                action, df = "csv", _from_csv(s, name, cfg.path.parent / change)
            else:
                action, df = _change(s, name, change)
            with s.transact(f"parameters: {name} ({action})"):
                (s.remove_par if action == "remove" else s.add_par)(name, df)
            done.append(df.assign(parameter=name, action=action))
    return pd.concat(done, ignore_index=True)
