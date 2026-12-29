"""Tests for the 2026-12-27 IRBP baseline fixes: per-node canal floor, fossil
groundwater only at listed nodes, cropland limit factor per basin code."""

from types import SimpleNamespace

import pandas as pd


def test_sw_share_per_node_default_by_code():
    from message_ix_models.model.water.data.crops.irrigation_source import (
        sw_floor_relation_names,
        sw_share_per_node,
    )

    assert sw_share_per_node(SimpleNamespace(regions="IRBP")) is True
    assert sw_share_per_node(SimpleNamespace(regions="IRB")) is False
    assert sw_share_per_node(SimpleNamespace(regions="IRBP", irrigation_sw_share_per_node=False)) is False
    assert sw_share_per_node(SimpleNamespace(regions="IRBP", irrigation_source_layer=False)) is False
    assert sw_floor_relation_names(SimpleNamespace(regions="IRB")) == []


def test_fossil_unlisted_default_and_override():
    from message_ix_models.model.water.data.fossil_groundwater import fossil_gw_unlisted

    assert fossil_gw_unlisted(SimpleNamespace(regions="IRBP")) == "zero"
    assert fossil_gw_unlisted(SimpleNamespace(regions="IRB")) == "unbounded"
    assert fossil_gw_unlisted(SimpleNamespace(regions="IRBP", fossil_gw_unlisted="unbounded")) == "unbounded"


def test_zero_for_unlisted_nodes_same_country_only():
    from message_ix_models.model.water.data.fossil_groundwater import _zero_for_unlisted

    df = pd.DataFrame({"node": ["B1|PAKISTAN", "B1|PAKISTAN"], "year": [2030, 2040], "value": [5.0, 6.0]})
    ctx = SimpleNamespace(valid_basins=["1|PAKISTAN", "2|PAKISTAN", "3|INDIA_WEST"])
    out = _zero_for_unlisted(ctx, df)
    added = out[out["node"] == "B2|PAKISTAN"]
    assert sorted(added["year"]) == [2030, 2040] and (added["value"] == 0).all()
    assert "B3|INDIA_WEST" not in set(out["node"])
    assert out.loc[out["node"] == "B1|PAKISTAN", "value"].tolist() == [5.0, 6.0]


def test_land_limit_factor_by_code_and_override():
    from message_ix_models.model.water.data.crops.land_limit import land_limit_factor

    assert land_limit_factor(SimpleNamespace(regions="IRBP")) == 1.0
    assert land_limit_factor(SimpleNamespace(regions="IRB")) == 1.2
    assert land_limit_factor(SimpleNamespace(regions="IRBP", land_limit_factor=1.1)) == 1.1


def test_irrigation_water_factor_by_code_and_override():
    from message_ix_models.model.water.data.crops.irrigation_tech import irrigation_water_factor

    assert irrigation_water_factor(SimpleNamespace(regions="IRBP")) == 0.72
    assert irrigation_water_factor(SimpleNamespace(regions="IRB")) == 1.0
    assert irrigation_water_factor(SimpleNamespace(regions="IRBP", irrigation_water_factor=1.0)) == 1.0


def test_canal_lifetime_by_code():
    from message_ix_models.model.water.data.crops.irrigation_source import technical_lifetime

    assert technical_lifetime(SimpleNamespace(regions="IRBP"), "irrigation_sw_diversion") == 100
    assert technical_lifetime(SimpleNamespace(regions="IRB"), "irrigation_sw_diversion") == 50
    assert technical_lifetime(SimpleNamespace(regions="IRBP"), "irrigation_gw_diversion") == 20
    assert technical_lifetime(SimpleNamespace(regions="IRBP", irrigation_canal_lifetime=60),
                              "smart_irrigation_sw_diversion") == 60


def test_historical_capacity_per_year():
    from message_ix_models.model.water.utils import historical_capacity_per_year, vintage_duration

    assert vintage_duration([2010, 2015, 2020, 2025], 2020) == 5
    assert vintage_duration([2010, 2015, 2020], 2010) == 1
    assert historical_capacity_per_year(SimpleNamespace(regions="IRBP")) is True
    assert historical_capacity_per_year(SimpleNamespace(regions="IRB")) is False
