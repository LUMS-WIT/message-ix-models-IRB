"""Tests of :mod:`message_ix_models.model.pakistan.energy`.

These read settings and data files only. Solving a scenario needs a GAMS licence.
"""

from contextlib import nullcontext

import pandas as pd
import pytest
from click.testing import CliRunner

from message_ix_models.model.pakistan.cli import cli
from message_ix_models.model.pakistan.energy.config import (
    BASE,
    DATA,
    SOLAR,
    find,
    load,
)
from message_ix_models.model.pakistan.energy.modules import (
    ORDER,
    parameters,
    rooftop,
)

SCENARIOS = sorted((DATA / "scenarios").glob("*/*.yaml"))


def test_scenarios_supplied():
    assert {p.stem for p in find("published")} == {
        "current-measures",
        "ndc-u",
        "ndc-c",
        "net-zero",
    }
    assert len({p.stem for p in SCENARIOS}) == len(SCENARIOS)


@pytest.mark.parametrize("path", SCENARIOS, ids=lambda p: p.stem)
def test_load(path):
    cfg = load(path)
    assert cfg.id == path.stem
    assert cfg.workbook.exists()
    # Every module has a setting, even if it is None
    assert {name for name, _ in ORDER} <= set(cfg.settings)


def test_base():
    demand = pd.read_excel(BASE, sheet_name="demand")
    assert "R12_PAK" in set(demand["node"])


class Scenario:
    """The methods of :class:`message_ix.Scenario` that ``parameters`` uses."""

    def __init__(self):
        self.data = pd.DataFrame(
            [["R12_PAK", "transport", 2030, 10.0, "GWa"]]
            + [["R12_PAK", "transport", 2035, 20.0, "GWa"]],
            columns=["node", "commodity", "year", "value", "unit"],
        )

    def par_list(self):
        return ["demand"]

    def idx_names(self, name):
        return ["node", "commodity", "year"]

    def par(self, name, filters):
        mask = [self.data[k].isin(v) for k, v in filters.items()]
        return self.data[pd.concat(mask, axis=1).all(axis=1)].copy()

    def add_par(self, name, df):
        self.data = pd.concat([self.data, df]).drop_duplicates(
            self.idx_names(name), keep="last"
        )

    def remove_par(self, name, df):
        self.data = self.data.drop(df.index)

    def transact(self, message):
        return nullcontext()

    def values(self):
        return dict(zip(self.data["year"], self.data["value"]))


@pytest.mark.parametrize(
    "change, expected",
    [
        ("{where: {year: 2030}, value: 5}", {2030: 5, 2035: 20}),
        ("{where: {commodity: transport}, multiply: 2}", {2030: 20, 2035: 40}),
        ("{where: {year: [2035]}, add: 1}", {2030: 10, 2035: 21}),
        ("{where: {year: 2035}, remove: true}", {2030: 10}),
        ("mine.csv", {2030: 10, 2035: 7, 2040: 8}),
    ],
)
def test_parameters(tmp_path, change, expected):
    (tmp_path / "mine.csv").write_text(
        "node;commodity;year;value;unit\n"
        "R12_PAK;transport;2035;7;GWa\nR12_PAK;transport;2040;8;GWa\n"
    )
    path = tmp_path / "MINE.yaml"
    path.write_text(f"parameters: {{demand: {change}}}\n")
    s = Scenario()
    result = parameters.apply(s, load(path))
    assert s.values() == expected
    assert set(result["parameter"]) == {"demand"}


@pytest.mark.parametrize(
    "text, match",
    [
        ("{demnd: mine.csv}", "demnd"),
        ("{demand: {where: {yaer: 2030}, value: 5}}", "yaer"),
        ("{demand: {where: {year: 1900}, value: 5}}", "1900"),
        ("{demand: {where: {year: 2030}}}", "exactly one"),
    ],
)
def test_parameters_error(tmp_path, text, match):
    path = tmp_path / "MINE.yaml"
    path.write_text(f"parameters: {text}\n")
    with pytest.raises(ValueError, match=match):
        parameters.apply(Scenario(), load(path))


@pytest.mark.parametrize("path", SCENARIOS, ids=lambda p: p.stem)
def test_csv_files(path):
    """Every CSV file that a supplied scenario names exists."""
    for change in (load(path).settings["parameters"] or {}).values():
        if isinstance(change, str):
            assert (path.parent / change).is_file()


def test_load_defaults(tmp_path):
    path = tmp_path / "MINE.yaml"
    path.write_text("solar: {rooftop_gw: 20}\n")
    cfg = load(path)
    assert cfg.id == "MINE"
    assert cfg.settings["solar"]["rooftop_gw"] == 20
    assert cfg.settings["solar"]["utility_gw"] == 0.78
    assert cfg.settings["rooftop"]["ssp"] == "SSP2"


def test_solar_optional(tmp_path):
    path = tmp_path / "MINE.yaml"
    path.write_text("reserve_margin: 0.2\n")
    cfg = load(path)
    assert all(cfg.settings[name] is None for name in SOLAR)


def test_rooftop_needs_data(tmp_path):
    path = tmp_path / "MINE.yaml"
    path.write_text("rooftop: {calibration: missing.xlsx}\n")
    with pytest.raises(FileNotFoundError, match="rooftop.calibration"):
        rooftop.apply(None, load(path))


def test_load_misspelt(tmp_path):
    path = tmp_path / "MINE.yaml"
    path.write_text("solar: {rooftop_gigawatt: 20}\n")
    with pytest.raises(ValueError, match="solar.rooftop_gigawatt"):
        load(path)


def test_find_missing():
    with pytest.raises(FileNotFoundError, match="not-a-scenario"):
        find("not-a-scenario")


def test_cli():
    result = CliRunner().invoke(cli, ["energy", "--out", ".", "list"])
    assert result.exit_code == 0, result.output
    assert "net-zero" in result.output
