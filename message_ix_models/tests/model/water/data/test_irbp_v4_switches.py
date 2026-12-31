"""Baseline v4 switches: canal floor split by province, base-year yields."""

import pytest

from message_ix_models.model.water.data.crops import common
from message_ix_models.tests.model.water.conftest import FakeContext


def _sw(ctx):
    df = common.read_historical_irrigation_withdrawals(ctx)
    prov = common._read_crop_csv("irrigation_sw_gw_split", ctx).set_index("BCU_name")["prov"]
    df = df.assign(prov=df["node"].map(prov))
    return df.groupby(["tec", "prov"])["value"].sum()


def test_canal_floor_split():
    new = _sw(FakeContext(regions="IRBP"))
    old = _sw(FakeContext(regions="IRBP", canal_floor_province_shares={}))
    sw, gw = "irrigation_sw_diversion", "irrigation_gw_diversion"
    provs = ["PB", "SD", "KP", "BA"]
    total = new[sw][provs].sum()
    assert total == pytest.approx(old[sw][provs].sum())
    for p, share in zip(provs, (0.4701, 0.4280, 0.0735, 0.0283)):
        assert new[sw][p] / total == pytest.approx(share, abs=1e-3)
    # Other provinces, countries and groundwater are unchanged
    for p in ("GB", "JK", "IND", "AFG"):
        assert new[sw][p] == pytest.approx(old[sw][p])
    assert new[gw].to_dict() == pytest.approx(old[gw].to_dict())


def test_yield_calibration():
    new = common.annual_yield_factor(FakeContext(regions="IRBP"))
    old = common.annual_yield_factor(FakeContext(regions="IRBP", crop_yield_calibration={}))
    ratio = {c: new[c] / old[c] for c in new}
    assert ratio.pop("wheat") == pytest.approx(0.782)
    assert ratio.pop("maize") == pytest.approx(1.544)
    assert ratio.pop("sugarcane") == pytest.approx(1.254)
    assert all(v == pytest.approx(1.0) for v in ratio.values())


def test_irb_unchanged():
    ctx = FakeContext(regions="IRB")
    assert common.yield_calibration(ctx) == {}
    assert common._by_code("canal_floor_province_shares", ctx) == {}
