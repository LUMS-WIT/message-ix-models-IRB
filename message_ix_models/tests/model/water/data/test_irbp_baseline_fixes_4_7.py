"""Tests for the 2026-12-28 IRBP baseline tasks 4-7: one SSP switch, domestic water
at 160 l/person/day, WAPDA live storage and baseline dams, fixed annual reservoir
evaporation."""

import pandas as pd
import pytest
import yaml

from message_ix_models.util import package_data_path
from message_ix_models.tests.model.water.conftest import FakeContext


def _cfg(ssp="SSP2", check="error", code="IRBP"):
    return {"basin": {"code": code}, "energy": {"ssp": "SSP2"}, "nexus": {"ssp": ssp, "ssp_check": check}}


def test_input_ssps_all_ssp2():
    from message_ix_models.project.multisector_pak.workflow import input_ssps

    found = input_ssps(_cfg())
    assert found == {"water demand and population": "SSP2", "food demand": "SSP2", "energy model": "SSP2"}
    # IRB has no build_info.yaml: the SSP comes from the ssp2_* file names
    assert input_ssps(_cfg(code="IRB"))["water demand and population"] == "SSP2"


def test_check_ssp_mismatch_stops_or_warns():
    from message_ix_models.project.multisector_pak.workflow import check_ssp

    check_ssp(_cfg())  # match: no error
    with pytest.raises(ValueError, match="nexus.ssp = SSP1"):
        check_ssp(_cfg(ssp="SSP1"))
    check_ssp(_cfg(ssp="SSP1", check="warn"))
    check_ssp(_cfg(ssp="SSP1", check="off"))


def test_config_ssp_is_ssp2():
    from pathlib import Path

    import message_ix_models.project.multisector_pak as npk

    cfg = yaml.safe_load((Path(npk.__file__).parent / "config.yaml").read_text())
    assert cfg["nexus"]["ssp"] == "SSP2" and cfg["energy"]["ssp"] == "SSP2"


def test_domestic_160_lpcd_pakistan_only():
    info = yaml.safe_load(package_data_path("water", "demands", "harmonized", "IRBP", "build_info.yaml").read_text())
    assert info["lpcd_pakistan_urban"] == 160 and info["lpcd_pakistan_rural"] == 160
    assert info["lpcd_foreign_urban"] == 84
    k = pd.read_csv(package_data_path("water", "delineation", "basins_by_region_simpl_IRBP.csv"))
    pak = list(k[k.REGION == "PAKISTAN"].BCU_name)
    d = 0.0
    for v in ("urban_withdrawal2", "rural_withdrawal"):
        t = pd.read_csv(package_data_path("water", "demands", "harmonized", "IRBP",
                                          f"ssp2_regional_{v}_baseline.csv"), index_col=0)
        d += t.loc[2020, pak].sum()
    assert 12_500 < d < 13_800  # MCM/yr: ~225 M people x 160 l/day


def test_baseline_dams_and_live_storage():
    d = pd.read_csv(package_data_path("water", "storage", "dams_IRBP.csv")).set_index("dam")
    assert d.loc["Tarbela", "cap_Mm3"] == 7095 and d.loc["Tarbela", "cap_gross_Mm3"] == 13940
    assert d.loc["Diamer-Bhasha Dam", "year_model"] == 2035
    assert d.loc["Munda Dam", "hydro_MW"] == 800
    for dam in ("Bunji Hydropower Project", "Sharmai Hydropower"):
        assert d.loc[dam, "status"].startswith("excluded")
    cap = pd.read_csv(package_data_path("water", "storage", "dam_storage_capacity_IRBP.csv"))
    dbd = cap[cap.node == "221|PAKISTAN"].set_index("year").value
    assert dbd[2030] < 200 and dbd[2035] > 7000  # Diamer-Bhasha from 2035, not shifted to 2040


def test_apply_overrides_keeps_gross():
    from message_ix_models.model.water.data.pre_processing.update_dams_live_IRBP import apply_overrides

    d = pd.DataFrame({"dam": ["A", "B"], "region": "PAKISTAN", "status": "existing", "cap_Mm3": [100.0, 50.0],
                      "cap_basis": "GDW", "year_model": 1990, "hydro_MW": 0.0, "hydro_MW_source": "",
                      "note": ""})
    ov = pd.DataFrame({"dam": ["A"], "live_Mm3": [60.0], "gross_Mm3": [100.0], "year_model": [1990],
                       "status": ["existing"], "hydro_MW": [10.0], "source": ["src"], "note": ["n"]})
    out = apply_overrides(d, ov).set_index("dam")
    assert out.loc["A", "cap_Mm3"] == 60 and out.loc["A", "cap_gross_Mm3"] == 100
    assert "flagged" in out.loc["B", "cap_basis"]


def test_evaporation_fixed_switch():
    from message_ix_models.model.water.data.storage import evaporation_fixed

    assert evaporation_fixed(FakeContext(regions="IRBP", time="year")) is True
    assert evaporation_fixed(FakeContext(regions="IRBP", time=["year"])) is True
    assert evaporation_fixed(FakeContext(regions="IRB", time="year")) is False
    assert evaporation_fixed(FakeContext(regions="IRBP", time=["1", "2"])) is False
    assert evaporation_fixed(FakeContext(regions="IRBP", reservoir_evaporation_fixed=False)) is False


def test_evaporation_tarbela_in_published_range():
    ev = pd.read_csv(package_data_path("water", "storage", "evapo_loss_reservoir_IRBP.csv"))
    h = ev[(ev.scenario == "historical") & (ev.node == "222|PAKISTAN")]
    ann = h.groupby("year").value.sum().mean()
    assert 0.02 <= ann <= 0.03
