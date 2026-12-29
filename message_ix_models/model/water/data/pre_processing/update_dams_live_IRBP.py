"""Apply WAPDA live storage, start years and status to the IRBP dam table (decision D6a).

Run after ``build_infrastructure_IRBP.py`` (which needs the GIS inputs); this script
needs only its outputs. It reads ``storage/dam_overrides_IRBP.csv`` and rewrites:

* ``storage/dams_IRBP.csv``: ``cap_Mm3`` = live storage where WAPDA gives one
  (``cap_basis`` names the source), ``cap_gross_Mm3`` keeps the gross value,
  ``year_model`` / ``status`` / ``hydro_MW`` from the overrides;
* ``storage/dam_storage_capacity_IRBP.csv``: cumulative storage per node and year
  (Pakistani dams in the model; foreign rows kept), in every 5-year step 1990-2070,
  so a dam entering in 2035 is not shifted to 2040;
* ``storage/evapo_loss_reservoir_IRBP.csv`` and ``monthly/storage_monthly_IRBP.csv``:
  ``AV_ratio`` = reservoir area / the volume in the model (live where known), so
  ``value`` = open-water evaporation x A/V is the fraction of the *stored* volume lost.
  The evaporation depth ``ev`` (CWatM potevap x K_OW) is unchanged.

Dams without a WAPDA live figure keep their GDW gross value (flagged in ``cap_basis``).
Backups of the previous files: ``data/water/_archive/storage_IRBP_gross_2026-12-28/``.

    python update_dams_live_IRBP.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

PKG = Path(__file__).resolve().parents[4]
DATA = PKG / "data" / "water"
CODE = "IRBP"
YEARS = list(range(1990, 2071, 5))
IN_MODEL = ["existing", "existing_post2010", "future_baseline"]


def apply_overrides(d: pd.DataFrame, ov: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    if "cap_gross_Mm3" not in d:
        d.insert(d.columns.get_loc("cap_Mm3") + 1, "cap_gross_Mm3", d["cap_Mm3"])
    missing = set(ov.dam) - set(d.dam)
    assert not missing, f"override dams not in dams_{CODE}.csv: {missing}"
    for r in ov.itertuples(index=False):
        m = d.dam == r.dam
        if not np.isnan(r.gross_Mm3):
            d.loc[m, "cap_gross_Mm3"] = r.gross_Mm3
        if not np.isnan(r.live_Mm3):
            d.loc[m, "cap_Mm3"] = r.live_Mm3
            d.loc[m, "cap_basis"] = f"live storage: {r.source}"
        d.loc[m, ["year_model", "status", "hydro_MW"]] = [int(r.year_model), r.status, r.hydro_MW]
        d.loc[m, "hydro_MW_source"] = "WAPDA (dam_overrides_IRBP.csv)"
        d.loc[m, "note"] = r.note
    pk = (d.region == "PAKISTAN") & d.status.isin(IN_MODEL) & ~d.cap_basis.str.startswith("live")
    d.loc[pk, "cap_basis"] = d.loc[pk, "cap_basis"] + " [gross: no live figure, flagged]"
    return d


def capacity(d: pd.DataFrame, old: pd.DataFrame) -> pd.DataFrame:
    m = (d.region == "PAKISTAN") & d.status.isin(IN_MODEL)
    nodes = list(dict.fromkeys(d[m].BCU_name))
    rows = []
    for y in YEARS:
        s = d[m & (d.year_model <= y)].groupby("BCU_name")["cap_Mm3"].sum()
        rows += [(y, b, round(float(s.get(b, 0.0)), 2)) for b in nodes]
    cap = pd.DataFrame(rows, columns=["year", "node", "value"])
    fr = old[~old.node.str.endswith("|PAKISTAN")]
    fr = (fr.pivot(index="node", columns="year", values="value").reindex(columns=YEARS).ffill(axis=1)
          .bfill(axis=1).stack().rename("value").reset_index())
    return pd.concat([fr[["year", "node", "value"]], cap], ignore_index=True).sort_values(["year", "node"])


def evaporation(d: pd.DataFrame, ev: pd.DataFrame) -> pd.DataFrame:
    m = (d.region == "PAKISTAN") & d.status.isin(IN_MODEL)
    allm = d[m]

    def av(sub):  # 1/m
        return (sub.area_km2.sum() * 1e6) / (sub.cap_Mm3.sum() * 1e6)

    av_nat = av(allm[allm.year_model <= 2020])
    ev = ev.copy()
    a = []
    for node, y in zip(ev.node, ev.year):
        sub = allm[(allm.BCU_name == node) & (allm.year_model <= max(y, 2020))]
        a.append(av(sub) if len(sub) else av_nat)
    ev["AV_ratio"] = a
    ev["value"] = ev["ev"] * ev["AV_ratio"]  # F_AREA = 1.0 (build_infrastructure_IRBP.py)
    return ev


def main():
    st = DATA / "storage"
    ov = pd.read_csv(st / f"dam_overrides_{CODE}.csv")
    d = apply_overrides(pd.read_csv(st / f"dams_{CODE}.csv"), ov)
    cap = capacity(d, pd.read_csv(st / f"dam_storage_capacity_{CODE}.csv"))
    ev = evaporation(d, pd.read_csv(st / f"evapo_loss_reservoir_{CODE}.csv"))
    d.to_csv(st / f"dams_{CODE}.csv", index=False)
    cap.to_csv(st / f"dam_storage_capacity_{CODE}.csv", index=False)
    ev.to_csv(st / f"evapo_loss_reservoir_{CODE}.csv", index=False)

    sm_path = DATA / "monthly" / f"storage_monthly_{CODE}.csv"
    if sm_path.exists():
        sm = pd.read_csv(sm_path)
        e = ev.assign(rcp=ev.scenario.map({"historical": "no_climate", "ssp126": "2p6", "ssp370": "7p0"}))
        e = e.groupby(["rcp", "node", "year", "time"], as_index=False)["value"].mean()
        e = e.rename(columns={"time": "month"}).assign(variable="evaporation loss",
                                                       unit="fraction of stored volume")
        rest = sm[sm.variable != "evaporation loss"]
        sm = pd.concat([e.assign(year=e.year.astype(float))[["variable", "rcp", "node", "year", "month",
                                                             "value", "unit"]], rest], ignore_index=True)
        sm.to_csv(sm_path, index=False)

    pk = cap[cap.node.str.endswith("|PAKISTAN")].groupby("year").value.sum()
    ann = ev[ev.scenario == "historical"].groupby(["node", "year"]).value.sum().groupby("node").mean()
    print("Pakistan storage in the model (Mm3):", {y: round(pk[y]) for y in (2020, 2030, 2035, 2070)})
    for n, lab in [("222|PAKISTAN", "Tarbela node"), ("132|PAKISTAN", "Mangla node"),
                   ("221|PAKISTAN", "Diamer-Bhasha node")]:
        print(f"  {lab}: evaporation {ann.get(n, np.nan):.2%} of stored volume per year")


if __name__ == "__main__":
    main()
