"""Merge curated canal capacities (and, when present, transmission rows) into
network/basin_links_IRBP.csv.

Run after build_provincial_nodes_IRB.py (which rewrites basin_links_IRBP.csv
without capacities). Idempotent: re-running gives the same file.

    python merge_links_IRBP.py

Inputs (network/raw/):
  canal_capacities_IRBP.csv  from build_irrigation_withdrawals_IRBP.py (irrigation agent)
  transmission_IRBP.csv      from the infrastructure agent (optional): replaces
                             all transmission rows when present
"""
from pathlib import Path

import pandas as pd

NET = Path(__file__).resolve().parents[4] / "data" / "water" / "network"

# The two PAK_5_SD -> PAK_6_BA rows are told apart by a keyword in the name.
KEYWORDS = {("182|PAKISTAN", "191|PAKISTAN"): {"Pat Feeder": "Pat Feeder", "Kirthar": "Kirthar"}}

#: Canal link types. Existing gravity canals are ``canal_feeder`` (5 % seepage, no
#: pumping; the 25 % head-to-farm loss is in irrigation_sw_diversion). Only the two
#: Karachi bulk-water conduits stay ``canal_conv`` (pumped).
CANAL_TYPES = ("canal_conv", "canal_feeder")
PUMPED = ("Karachi",)


def _gravity_to_feeder(bl: pd.DataFrame) -> pd.DataFrame:
    """canal_conv -> canal_feeder for every gravity canal (idempotent)."""
    m = bl.link_type.eq("canal_conv") & ~bl.name.str.contains("|".join(PUMPED), regex=True)
    return bl.assign(link_type=bl.link_type.mask(m, "canal_feeder"))


def main():
    bl = pd.read_csv(NET / "basin_links_IRBP.csv", dtype={"existing_capacity": float})
    cap = pd.read_csv(NET / "raw" / "canal_capacities_IRBP.csv")
    bl = _gravity_to_feeder(bl)
    log = []
    canal = bl.link_type.isin(CANAL_TYPES)
    for r in cap.itertuples():
        m = canal & bl.from_basin.eq(r.from_basin) & bl.to_basin.eq(r.to_basin)
        kw = KEYWORDS.get((r.from_basin, r.to_basin))
        if kw:
            key = next(k for k in kw if k in r.name)
            m &= bl.name.str.contains(kw[key], regex=False)
        if m.sum() != 1:
            log.append(f"NOT MERGED ({m.sum()} matches): {r.from_node}->{r.to_node} {r.name}")
            continue
        i = bl.index[m][0]
        old = bl.at[i, "existing_capacity"]
        if pd.notna(old) and "link canal" in bl.at[i, "name"]:
            log.append(f"kept measured capacity {old} for {bl.at[i, 'name']}")
            continue
        bl.at[i, "existing_capacity"] = round(r.capacity_mcm_yr, 1)
        bl.at[i, "source"] = (f"network/raw/canal_capacities_IRBP.csv ({'verified' if r.verified == 'yes' else 'PROVISIONAL, not verified'}): "
                              f"{r.source}")
        log.append(f"merged {r.from_node}->{r.to_node}: {r.capacity_mcm_yr:.0f} MCM/yr (verified={r.verified})")
    tr = NET / "raw" / "transmission_IRBP.csv"
    if tr.exists():
        t = pd.read_csv(tr, dtype=str)
        bl = pd.concat([bl[bl.link_type != "transmission"], t[[c for c in bl.columns if c in t.columns]]],
                       ignore_index=True)
        log.append(f"transmission rows replaced from {tr.name}: {len(t)}")
    blank = bl[bl.link_type.isin(CANAL_TYPES) & bl.existing_capacity.isna()]
    log.append(f"canal rows still without capacity: {len(blank)}" +
               "".join(f"\n  {n}" for n in blank.name))
    bl.to_csv(NET / "basin_links_IRBP.csv", index=False)
    print("\n".join(log))


if __name__ == "__main__":
    main()
