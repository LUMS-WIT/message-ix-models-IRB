"""Small tests for the 2026-12-12 bug fixes (IRBP plan, 07_MASTER_PLAN sec. 4)."""

from types import SimpleNamespace

import pandas as pd
import pytest


def test_demand_csv_takes_precedence_over_xlsx(tmp_path):
    from message_ix_models.model.water.data.demands import _select_demand_files

    (tmp_path / "ssp2_regional_rural_withdrawal_baseline.csv").write_text(",1|A\n2020,1\n")
    pd.DataFrame({"x": [1]}).to_excel(
        tmp_path / "ssp2_regional_rural_withdrawal_baseline.xlsx", index=False
    )
    pd.DataFrame({"x": [1]}).to_excel(
        tmp_path / "ssp2_regional_only_xlsx_baseline.xlsx", index=False
    )
    files = _select_demand_files(tmp_path)
    assert files["rural_withdrawal_baseline"].suffix == ".csv"
    assert files["only_xlsx_baseline"].suffix == ".xlsx"


def test_desal_bound_missing_node_is_zero_and_years_filled():
    from message_ix_models.model.water.data.infrastructure import _complete_desal_bound

    b = pd.DataFrame(
        {"node_loc": ["Ba", "Ba"], "technology": "extract_salinewater_basin",
         "year_act": [2030, 2040], "value": [5.0, 7.0], "unit": "MCM/year"}
    )
    out = _complete_desal_bound(b, ["Ba", "Bb"], [2030, 2040, 2050]).set_index(
        ["node_loc", "year_act"]
    )["value"]
    assert out[("Ba", 2050)] == 7.0  # last value carried forward
    assert out[("Bb", 2030)] == 0.0 and out[("Bb", 2050)] == 0.0  # never unbounded
    assert len(out) == 6


def test_reservoir_evaporation_months_are_summed(monkeypatch):
    from message_ix_models.model.water.data import storage

    df = pd.DataFrame(
        [("h", "m", "B1", 2010, t, 0.01) for t in range(1, 13)]
        + [("h", "m", "B1", 2020, t, 0.03) for t in range(1, 13)],
        columns=["scenario", "model", "node", "year", "time", "value"],
    )
    monkeypatch.setattr(storage, "_read_storage_csv", lambda *a, **k: df)
    out = storage.read_self_discharge_fraction(SimpleNamespace()).set_index("node")
    assert out.loc["B1", "fraction"] == pytest.approx((0.12 + 0.36) / 2)


def test_named_dams_per_basin_code():
    from message_ix_models.model.water.data.storage import named_dam_nodes

    assert named_dam_nodes(SimpleNamespace(regions="IRB"))["Tarbela"] == "22|PAKISTAN"
    assert named_dam_nodes(SimpleNamespace(regions="IRBP"))["Mangla"] == "132|PAKISTAN"


def test_align_to_nodes_keyed_and_positional():
    from message_ix_models.model.water.data.water_supply import _align_to_nodes

    nodes = pd.DataFrame({"BCU_name": ["2|X", "3|X"]}, index=[0, 1])
    keyed = pd.DataFrame({"BCU_name": ["3|X", "1|X", "2|X"], "v": [3.0, 1.0, 2.0]})
    assert _align_to_nodes(keyed, nodes, [], "f")["v"].tolist() == [2.0, 3.0]
    with pytest.raises(ValueError):
        _align_to_nodes(keyed.iloc[:2], nodes, [], "f")
    positional = pd.DataFrame({"v": [1.0, 2.0, 3.0]})
    out = _align_to_nodes(positional, nodes, ["1|X", "2|X", "3|X"], "f")
    assert out["v"].tolist() == [2.0, 3.0]  # by position in the full file, not 0..n
    with pytest.raises(ValueError):
        _align_to_nodes(positional.iloc[:2], nodes, ["1|X", "2|X", "3|X"], "f")


def test_cooling_impact_node_mapping():
    from message_ix_models.model.water.data.water_for_ppl import _impact_to_model_nodes

    ctx = SimpleNamespace(region_node_map={"PAKISTAN": "R12_PAK"})
    df = pd.DataFrame(
        {"node": ["pakistan", "india", "R12_SAS"], "2025s": [0.99, 41.0, 0.98],
         "2050s": [0.98, 40.0, 0.97], "2070s": [0.97, 39.0, 0.96]}
    )
    out = _impact_to_model_nodes(df, ctx)
    assert out["node"].tolist() == ["R12_PAK", "R12_SAS"]  # 41 is not a multiplier


def test_annual_yield_factor_raises_without_crop_coefficients(monkeypatch):
    from message_ix_models.model.water.data.crops import common

    monkeypatch.setitem(common.CONFIG, "annual_yield_from_crop_coef", True)
    monkeypatch.setattr(
        common, "crop_coefficients", lambda context=None: pd.DataFrame(columns=["crop", "month", "ccf"])
    )
    with pytest.raises(ValueError, match="crop_coef"):
        common.annual_yield_factor(SimpleNamespace(regions="IRB"))


def test_land_limit_months_take_context():
    from message_ix_models.model.water.data.crops.land_limit import _months_by_crop

    months = _months_by_crop(SimpleNamespace(regions="IRB"))
    assert months and all(isinstance(v, list) for v in months.values())


def test_nexus_scenario_name_suffix():
    from message_ix_models.project.nest_pakistan.config import load_config, nexus_scenario_name

    cfg = load_config()
    assert nexus_scenario_name(cfg, "LTS_nexus_crop3") == "LTS_nexus_crop3"
    cfg["basin"]["code"] = "IRBP"
    assert nexus_scenario_name(cfg, "LTS_nexus_crop3") == "LTS_nexus_crop3_IRBP"
    assert nexus_scenario_name(cfg, "x_IRBP") == "x_IRBP"


def test_cooling_shares_basin_file_overrides(monkeypatch):
    from message_ix_models.model.water.utils import read_cooling_cost_shares

    ctx = SimpleNamespace(type_reg="basin", regions="IRB")
    df = read_cooling_cost_shares(ctx)
    base = pd.read_csv(
        __import__("message_ix_models.util", fromlist=["x"]).package_data_path(
            "water", "ppl_cooling_tech", "cooltech_cost_and_shares_country.csv"
        )
    )
    assert df.shape == base.shape
    # Parents with data in the IRB file still sum to 1 for PAK
    s = df.groupby("utype")["mix_PAK"].sum()
    assert s["coal_ppl"] == pytest.approx(1.0)


def test_floor_target_keyed_by_basin_code():
    from message_ix_models.model.water.data.crops.common import floor_target

    t = {"IRB": {"PAKISTAN": {"irrigation_sw_diversion": 1}}, "IRBP": {"PAKISTAN": {"irrigation_sw_diversion": 2}}}
    assert floor_target(SimpleNamespace(regions="IRBP", irrigation_floor_target=t))["PAKISTAN"] == {
        "irrigation_sw_diversion": 2
    }
    flat = {"PAKISTAN": {"irrigation_sw_diversion": 3}}
    assert floor_target(SimpleNamespace(regions="IRB", irrigation_floor_target=flat)) == flat
    # shipped config: IRB keeps the Cheema targets
    assert floor_target(SimpleNamespace(regions="IRB"))["PAKISTAN"]["irrigation_gw_diversion"] == 67000


def test_gw_share_per_node_default_by_code():
    from message_ix_models.model.water.data.crops.irrigation_source import gw_share_per_node

    assert gw_share_per_node(SimpleNamespace(regions="IRBP")) is True
    assert gw_share_per_node(SimpleNamespace(regions="IRB")) is False
    assert gw_share_per_node(SimpleNamespace(regions="IRB", irrigation_gw_share_per_node=True)) is True


def test_fossil_gw_limit_file_loaded_for_irbp():
    from message_ix_models.model.water.data.fossil_groundwater import fossil_gw_limit

    assert fossil_gw_limit(SimpleNamespace(regions="IRB")) is None
    lim = fossil_gw_limit(SimpleNamespace(regions="IRBP"))
    assert lim is not None and lim["node"].str.startswith("B").all()
