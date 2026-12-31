"""Global and country models keep their node and mode names; basins use their own."""

import pandas as pd
import pytest

from message_ix_models.model.water.config import Config
from message_ix_models.model.water.build import map_basin
from message_ix_models.model.water.data.infrastructure import add_desalination
from message_ix_models.model.water.data.irrigation import add_irr_structure
from message_ix_models.model.water.data.water_supply import add_water_supply
from message_ix_models.model.water.utils import (
    basin_mode,
    is_basin_node_set,
    parent_region_node,
    region_type,
)
from message_ix_models.tests.model.water.conftest import water_params


@pytest.mark.parametrize(
    "regions, type_reg, region, bcu, node, mode",
    [
        ("R11", "global", "AFR", "1|AFR", "R11_AFR", "M1|AFR"),
        ("R12", "global", "AFR", "1|AFR", "R12_AFR", "M1|AFR"),
        ("ZMB", "country", "Zambia", "1|Eastern", "Zambia", "M1|Eastern"),
        ("IRB", "basin", "PAKISTAN", "22|PAKISTAN", "R12_PAK", "M22_PAKISTAN"),
        ("IRBP", "basin", "INDIA", "3|INDIA", "INDIA", "M3_INDIA"),
    ],
)
def test_names(test_context, regions, type_reg, region, bcu, node, mode):
    c = test_context
    c.regions = regions
    Config.from_context(c).update(type_reg=type_reg, map_ISO_c={"ZMB": "Zambia"})
    assert region_type(regions) == type_reg
    assert is_basin_node_set(c) is (type_reg == "basin")
    assert parent_region_node(pd.Series([region]), c).tolist() == [node]
    assert basin_mode(pd.Series([bcu]), c).tolist() == [mode]


@pytest.mark.parametrize(
    "water_context",
    [
        water_params("R11", RCP="2p6", REL="med", SDG="baseline"),
        water_params("R12", RCP="2p6", REL="med", SDG="baseline"),
        water_params("ZMB", RCP="2p6", REL="med", SDG="baseline"),
    ],
    indirect=True,
)
def test_existing_regions(water_context, water_scenario):
    """Data for existing regions refers only to nodes and modes of the model."""
    c = water_context
    parents = {Config.from_context(c).map_ISO_c[c.regions]} if Config.from_context(c).type_reg == "country" else None

    spec = map_basin(c)["add"].set
    nodes, modes = set(spec["node"]), set(spec["mode"]) | {"M1", "M2", "Mf"}
    region_nodes = {n for n in nodes if not str(n).startswith("B")}
    if parents:
        assert region_nodes == parents
    else:
        assert all(n.startswith(f"{c.regions}_") for n in region_nodes)

    for func in (add_water_supply, add_irr_structure, add_desalination):
        for name, df in func(c).items():
            for col in df.columns:
                if col == "node" or col.startswith("node_"):
                    assert set(df[col]) <= nodes, (func.__name__, name, col)
                elif col == "mode":
                    assert set(df[col]) <= modes, (func.__name__, name)
