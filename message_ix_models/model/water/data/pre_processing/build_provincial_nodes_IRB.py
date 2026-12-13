"""Build provincial NEST nodes (v0, v1) for the Indus / Pakistan model.

Standalone pre-processing script (not imported by the package). Run with the
``nest-pak`` environment::

    python build_provincial_nodes_IRB.py              # build v1_2 (+ live IRBP files)
    python build_provincial_nodes_IRB.py --version v1_1 # rebuild v1_1 (IRBP copy in provincial_v1_1/irbp/)
    python build_provincial_nodes_IRB.py --version v1 # rebuild v1 (IRBP copy in provincial_v1/irbp/)
    python build_provincial_nodes_IRB.py --map        # SVG maps (add --version for older)
    python build_provincial_nodes_IRB.py --version v0 # rebuild v0 as before

What it does
------------
1. Nested provincial split: each Pakistani node of the current 24-node
   delineation (``network/raw/Indus_bcu.shp``, sub-basin x country) is cut by
   the 2019 provinces (geoBoundaries ADM1). Every new node lies inside exactly
   one old node, so data keyed by the old PID can be split with the weights in
   ``crosswalk_old_new.csv`` and results can be summed back to the old nodes.
   Foreign nodes (AFG, CHN, IND) are kept unchanged.
2. Slivers: pieces < SLIVER_KM2 and < SLIVER_SHARE of their parent are merged
   into the largest piece of the same parent (logged). Islamabad is kept.
   Parent area falling outside the Pakistan boundary (digitisation offsets) is
   given to the nearest piece of the same parent.
3. Missing areas: Pakistani land outside the Indus footprint is added as new
   nodes grouped by district (OUTSIDE_GROUPS): canal-fed plains supplied from
   a barrage node, Karachi as a city node, and Balochistan closed/coastal
   basins as water-only nodes. Grouping by district is a placeholder for canal
   command area outlines.
4. Downstream links: computed on the CWatM 5 arcmin LDD (dominant outflow),
   restricted to pieces of the same parent or of the parent's old DOWN node,
   then forced into a tree (no two-way links, no cycles).
5. Supply links for canal-fed nodes and the cross-province canals, located by
   approximate barrage / command coordinates (capacities left blank).

Outputs (``data/water/delineation/provincial_<version>/``)
---------------------------------------------------------
nodes_<v>.gpkg, nodes_<v>.csv, crosswalk_old_new.csv, node_district_<v>.csv,
links_<v>.csv, qa_<v>.txt, map_nodes_<v>.svg

v1 (frozen node definition) adds, on the same geometry as v0:

6. Two labels per node instead of ``type``: ``water_source`` (river / canal /
   local) and ``main_use`` (irrigation / city / mixed); ``node_class`` keeps
   the descriptive class (river_basin / canal_fed / city / closed_basin /
   transboundary).
7. ``cities``: major cities inside each node, from approximate city points.
8. Karachi as a canal-fed city (Kotri -> KB Feeder -> Keenjhar -> Karachi);
   all supply links use model link types (``canal_conv``), capacities blank
   unless measured.
9. Review pack for river links where < 80 % of the CWatM outflow follows DOWN
   (``links_review_v1.csv``, ``map_links_review_v1.svg``); links unchanged.
10. Basin-definition files for basin code IRBP (same format as IRB):
    ``delineation/basins_by_region_simpl_IRBP.csv``,
    ``delineation/basins_country_IRBP.csv``, ``network/basin_links_IRBP.csv``
    and ``data/node/IRBP.yaml``.

All thresholds and groupings are proposals (protocol v0.1), not decisions.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd


from shapely.geometry import Point

HERE = Path(__file__).resolve()
PKG = HERE.parents[4]  # .../message_ix_models
WATER = PKG / "data" / "water"
WIT = PKG.parents[1]  # .../WIT-WORK
VERSION = "v1_2"
OUT =WATER / "delineation" / f"provincial_{VERSION}"  # reset by set_version()
GB =WATER / "delineation" / "raw" / "geoboundaries"
LDD = WIT / "NEST" / "Community_Water_Model" / "riverMasking" / "ldd5min.map"
POP = Path.home() / "Downloads" / "Population_data" / "Pakistan_district_population_all_SSP.csv"

EQ = 6933  # equal-area CRS for areas
SLIVER_KM2 = 1000.0
SLIVER_SHARE = 0.10
MIN_PART_KM2 = 50.0
PROV2 = {"PK-PB": "PB", "PK-SD": "SD", "PK-KP": "KP", "PK-BA": "BA",
         "PK-GB": "GB", "PK-JK": "JK", "PK-IS": "IS"}

# Areas outside the Indus footprint, grouped by district (placeholder for
# canal command areas). type: canal_fed | city | closed_basin
OUTSIDE_GROUPS = {
    "SD_GudduSukkurLB": ("canal_fed", ["Ghotki", "Sukkur", "Khairpur", "Naushehro Feroze",
                                       "Nawabshah", "Sanghar", "Mirpurkhas", "Kashmore",
                                       "Shikarpur", "Jacobabad"]),
    "SD_KotriLB": ("canal_fed", ["Hyderabad", "Matiari", "Tando Allahyar",
                                 "Tando Muhammad Khan", "Badin", "Thatta", "Jamshoro", "Dadu"]),
    "SD_Thar": ("canal_fed", ["Tharparkar", "Umerkot"]),
    "SD_Karachi": ("city", ["Karachi"]),
    "PB_SutlejPanjnadLB": ("canal_fed", ["Bahawalpur", "Rahim Yar Khan", "Bahawalnagar"]),
    "BA_PishinLora": ("closed_basin", ["Quetta", "Pishin", "Qilla Abdullah", "Mastung",
                                       "Ziarat", "Qilla Saifullah"]),
    "BA_KharanChagai": ("closed_basin", ["Chagai", "Nushki", "Kharan", "Panjgur"]),
    "BA_Makran": ("closed_basin", ["Kech", "Gwadar"]),
    "BA_HingolHub": ("closed_basin", ["Lasbela", "Khuzdar", "Kalat", "Awaran"]),
}

# Supply links: (from node or point, to node or point, link_type, name)
# A point is (lon, lat) and is resolved to the node containing it.
SUPPLY_LINKS = [
    ("PAK_5_SD", "SD_GudduSukkurLB", "canal_feeder", "Guddu+Sukkur left bank (Ghotki feeder, Rohri, Nara, Khairpur feeders)"),
    ("PAK_5_SD", "SD_Thar", "canal_feeder", "Nara canal tail (Thar, Umerkot)"),
    ("PAK_4_SD", "SD_KotriLB", "canal_feeder", "Kotri left bank (Fuleli, Pinyari, Akram Wah)"),
    ("PAK_4_SD", "SD_Karachi", "municipal_conv", "KB feeder / Keenjhar to Karachi"),
    ("PAK_10_PB", "PB_SutlejPanjnadLB", "canal_feeder", "Sutlej Valley + Panjnad/Abbasia canals"),
    ("BA_HingolHub", "SD_Karachi", "municipal_conv", "Hub dam to Karachi"),
    ((70.86, 30.51), (69.15, 29.03), "canal_feeder", "Kachhi canal (Taunsa -> Dera Bugti/Kachhi)"),
    ((69.70, 28.42), (68.20, 28.30), "canal_feeder", "Pat Feeder + Desert canal (Guddu -> Nasirabad/Jafarabad)"),
    ((68.85, 27.69), (67.95, 28.05), "canal_feeder", "Kirthar canal (Sukkur -> Jhal Magsi/Usta Muhammad)"),
    ((71.38, 32.43), (70.90, 31.85), "canal_feeder", "Chashma Right Bank canal (Chashma -> D.I. Khan)"),
]

# ---- v1 additions ---------------------------------------------------------
# v1 supply-link changes (by v0 name): model link type + name. municipal_conv
# is not a link type of network/config.yaml, so both Karachi supplies become
# canal_conv (Karachi's bulk water arrives by open canal / conduit).
V1_LINK_CHANGES = {
    "KB feeder / Keenjhar to Karachi": ("canal_conv", "Kotri - KB Feeder - Keenjhar - Karachi"),
    "Hub dam to Karachi": ("canal_conv", "Hub dam - Hub canal - Karachi"),
}

# node_class -> (water_source, main_use). Named nodes override (none in v1:
# the class rules give the agreed labels for every node).
NODE_LABELS = {
    "river_basin": ("river", "mixed"),
    "transboundary": ("river", "mixed"),
    "canal_fed": ("canal", "irrigation"),
    "city": ("canal", "city"),
    "closed_basin": ("local", "mixed"),
}

# Major cities, APPROXIMATE centre points (lon, lat), placed to ~0.05 deg
# from general knowledge, not surveyed. Used only to flag nodes.
CITIES = {
    "Karachi": (67.01, 24.86), "Lahore": (74.34, 31.55), "Faisalabad": (73.08, 31.42),
    "Rawalpindi": (73.05, 33.60), "Islamabad": (73.06, 33.70), "Gujranwala": (74.19, 32.16),
    "Multan": (71.47, 30.20), "Hyderabad": (68.37, 25.39), "Peshawar": (71.58, 34.01),
    "Quetta": (67.00, 30.19), "Sialkot": (74.53, 32.49), "Sukkur": (68.86, 27.70),
}

# Plain-language reading of the river geography for links where < 80 % of
# the CWatM LDD outflow follows DOWN (review only; the links are not changed).
REVIEW_NOTES = {
    "PAK_1_JK": "Jhelum forms the AJK-KP border near Kohala, so the grid routes some AJK cells via the KP strip; "
                "the river then enters Mangla (AJK-Punjab border) and Punjab. DOWN fits the river.",
    "PAK_1_PB": "Punjab slopes round Mangla drain into the reservoir, which the 5' grid puts in AJK; below Mangla "
                "the Jhelum re-enters Punjab and joins the Chenab at Trimmu (PAK_3). DOWN fits; the AJK alternative "
                "would create a loop.",
    "PAK_10_PB": "Sutlej runs on/across the India-Pakistan border (Ferozepur-Sulemanki), so the grid sends part "
                 "of the Pakistani strip back to India; downstream Panjnad -> Indus near Mithankot. DOWN fits.",
    "PAK_12_BA": "Zhob flows north into the Gomal, which runs along the Afghan border before entering D.I. Khan "
                 "(KP) and the Indus; the grid puts part of that border reach in AFG_1. DOWN fits.",
    "PAK_12_PB": "From Kalabagh to Taunsa the Indus is the KP-Punjab border and the 5' channel lies on the KP "
                 "side, so Punjab cells drain 'into KP'; the main stem goes on Taunsa -> Guddu (PAK_5). DOWN fits.",
    "PAK_5_SD": "Sukkur -> Sehwan the Indus is the border between PAK_5_SD and PAK_6_SD and the grid channel "
                "flips between them; both reaches end at Kotri. PAK_5_SD -> PAK_6_SD -> PAK_4_SD is also defensible.",
    "PAK_6_SD": "Right-bank Sindh (Kirthar torrents, Manchar lake) reaches the Indus near Sehwan above Kotri; "
                "the 72 % to PAK_5_SD is the same border-channel flip as for PAK_5_SD. DOWN fits.",
    "PAK_7_KP": "Kabul and Swat join the Indus at Attock below Tarbela. The 86 % to PAK_8_GB is a grid artefact: "
                "a few Indus main-channel cells fall in PAK_7_KP near the Kohistan border. DOWN fits.",
    "PAK_8_GB": "Indus leaves Diamer (GB) into Kohistan (PAK_8_KP) and then Tarbela (PAK_12_KP); the coarse grid "
                "skips the narrow Kohistan strip for part of the flow. DOWN fits.",
    "PAK_8_KP": "Narrow Kohistan strip: the grid channel crosses back into GB before Tarbela; the river goes "
                "Kohistan -> Tarbela (PAK_12_KP). DOWN fits; the GB alternative would create a loop.",
    "PAK_9_PB": "Ravi crosses the India-Pakistan border several times near Lahore, so the grid sends part back to "
                "India (IND_3); the Ravi joins the Chenab above Sidhnai (PAK_3). DOWN fits.",
    "AFG_1": "Real split: Kurram and Tochi enter KP; the Gomal/Kundar side enters along the Balochistan border "
             "(Zhob). DOWN = PAK_12_KP takes the larger part; a second link to PAK_12_BA could be added.",
    "IND_2": "Chenab enters Pakistan at Marala headworks near Sialkot (Punjab): DOWN fits; the 17 % to IND_3 is "
             "the Ravi-side (Kathua/Ujh) area the delineation put in IND_2 and stays in India.",
}

# ---- v1_1 additions (user decisions of 2026-12-02) ----------------------------
VERSIONS = ["v0", "v1", "v1_1", "v1_2"]
IRBP_VERSION = "v1_2"  # the version whose IRBP files are written to the package data

# Manual DOWN overrides: node -> (new DOWN, reason)
MANUAL_DOWN = {
    "PAK_5_SD": ("PAK_6_SD", "manual override (user, v1.1): from Sukkur to Sehwan the Indus passes the west/right "
                             "bank; CWatM LDD sends 100 % of PAK_5_SD outflow to PAK_6_SD"),
}

# v1_1 review notes for links that are new or changed meaning (priority over REVIEW_NOTES)
REVIEW_NOTES_V11 = {
    "PAK_10_PB": "Sutlej enters near Kasur and runs along the Indian border, then between Pakpattan/Vehari "
                 "(north) and Bahawalnagar (south, BW); the grid sends part back to India.",
    "PAK_10_BW": "Sutlej is the BW / SP-PB border here; the grid channel flips between banks; both reach Panjnad.",
    "PAK_10_SP": "Panjnad joins the Indus at Mithankot (Rajanpur, SP) opposite Rahim Yar Khan (BW); either "
                 "PAK_5 piece is defensible.",
    "PAK_12_KP": "Indus leaves KP at Kalabagh into Mianwali (PB); southern D.I. Khan torrents reach the Indus "
                 "opposite Layyah / D.G. Khan (SP). DOWN fits.",
    "PAK_12_PB": "Set by cycle breaking. Indus runs Mianwali/Bhakkar (PB) -> Layyah/Taunsa (SP); the 5' channel "
                 "lies on the KP side. DOWN fits the river.",
    "PAK_12_SP": "Indus Taunsa -> Mithankot/Guddu (Rajanpur, PAK_5_SP); the grid routes this reach towards the "
                 "Panjnad side (PAK_10_SP). DOWN fits the river.",
    "PAK_3_PB": "Chenab below Trimmu passes Multan/Muzaffargarh (SP) to Panjnad, so PAK_3_PB -> PAK_3_SP -> PAK_10 "
                "would match the river; the LDD sends PAK_3_SP into PAK_3_PB instead. Review.",
    "PAK_5_SP": "Set by cycle breaking. Indus from Mithankot to Guddu and into Sindh. DOWN fits.",
    "PAK_8_GB": "Indus leaves Diamer into Kohistan (PAK_8_HZ) before Tarbela; geography favours PAK_8_HZ over "
                "PAK_12_KP. Review.",
    "PAK_8_HZ": "Kohistan / Battagram drain to the Indus above Tarbela; the Shangla bank (PAK_8_KP) holds the "
                "LDD channel. Defensible.",
    "PAK_8_KP": "Outlet piece with no LDD flow into PAK_12: DOWN = PAK_12 piece nearest the old PAK_8 outlet "
                "point (Tarbela head). Defensible; PAK_12_HZ would also fit.",
    "PAK_9_PB": "Lower Ravi crosses into Khanewal (SP) just before the Chenab confluence; the grid sends part "
                "back to India (IND_3). DOWN fits.",
    "IND_4": "Sutlej enters Pakistan near Kasur (PB); the lower border reach drains to Bahawalnagar (BW). DOWN fits.",
}

# ---- v1_2 (user decision D1, 2026-12-12; data_plan/07_MASTER_PLAN.md, specs 04 sec 4b, 06 sec 4.3) ----
# Node merges: absorbed node -> receiving node
V12_MERGES = {
    "PAK_5_BW": ("PAK_5_SP", "pass-through river strip, 927 km2, no dam/plant (spec 06)"),
    "PAK_9_SP": ("PAK_9_PB", "694 km2, no dam/plant (spec 06)"),
}
# Detached exclaves: node -> receiving node for every part except the largest
V12_EXCLAVES = {"PAK_8_GB": "PAK_12_PB"}  # 456 km2 at Attock / Ghazi-Barotha (Punjab)
MANUAL_DOWN_V12 = {
    "PAK_8_GB": ("PAK_8_HZ", "manual override (D1, v1.2): the upper Indus passes Kohistan (Dasu) to Tarbela; "
                             "the LDD route to PAK_12_KP bypassed Tarbela"),
    "PAK_8_KP": ("PAK_8_HZ", "manual override (D1, v1.2): Shangla bank drains to the Indus above Tarbela"),
    "PAK_8_HZ": ("PAK_12_KP", "manual override (D1, v1.2): Tarbela (PAK_8_HZ) is the outlet of the PAK_8 chain"),
    "PAK_3_PB": ("PAK_3_SP", "manual override (D1, v1.2): Chenab Trimmu -> Multan/Muzaffargarh (SP) -> Panjnad"),
    "PAK_3_SP": ("PAK_10_SP", "manual override (D1, v1.2): Chenab joins the Sutlej at Panjnad"),
    "PAK_10_SP": ("PAK_5_SP", "manual override (D1, v1.2): Panjnad -> Indus at Mithankot (PAK_5_BW merged)"),
    "PAK_9_PB": ("PAK_3_SP", "manual override (D1, v1.2): Ravi joins the Chenab above Sidhnai (PAK_9_SP merged)"),
    "BA_PishinLora": ("BA_KharanChagai", "manual override (D1, v1.2): Pishin Lora drains to Hamun-i-Lora "
                                         "(Chagai); CWatM 30' LDD agrees"),
}
# Supply-link changes (spec 04 sec 4b topology issues): drop by name, then add
V12_DROP_LINKS = {"Nara canal tail (Thar, Umerkot)"}
V12_ADD_LINKS = [
    ("SD_GudduSukkurLB", "SD_Thar", "canal_feeder", "Nara canal tail (Sukkur LB -> Thar, Umerkot)"),
    ("SD_GudduSukkurLB", "SD_KotriLB", "canal_feeder", "Rohri + Nara tail commands (Hyderabad, Matiari, Sanghar, Mirpurkhas)"),
    ("PAK_10_SP", "PB_SutlejPanjnadLB", "canal_feeder", "Panjnad + Abbasia canals (Panjnad barrage LB)"),
    ("IND_4", None, "interbasin_canal", "Indian exports out of the basin (Indira Gandhi canal + SYL, ~8.6 km3/yr)"),
]
V12_LINK_CAPACITY_MCM = {"Indian exports out of the basin (Indira Gandhi canal + SYL, ~8.6 km3/yr)": 8600.0}


def merge_v12(nodes, log):
    """D1 merges: absorb small nodes and re-home detached exclaves."""
    nodes = nodes.copy()
    for src, (dst, why) in V12_MERGES.items():
        if src in set(nodes.node) and dst in set(nodes.node):
            j = nodes.index[nodes.node == dst][0]
            g = nodes.loc[nodes.node == src, "geometry"].iloc[0]
            nodes.loc[j, "geometry"] = nodes.loc[j, "geometry"].union(g).buffer(0)
            nodes = nodes[nodes.node != src]
            log.append(f"v1.2 merge: {src} -> {dst} ({why})")
        else:
            log.append(f"v1.2 merge not applied (node missing): {src} -> {dst}")
    for src, dst in V12_EXCLAVES.items():
        i = nodes.index[nodes.node == src][0]
        parts = gpd.GeoSeries(list(getattr(nodes.loc[i, "geometry"], "geoms", [nodes.loc[i, "geometry"]])), crs=4326)
        if len(parts) < 2:
            log.append(f"v1.2 exclave: {src} is contiguous, nothing moved")
            continue
        a = km2(parts)
        keep = a.idxmax()
        moved = parts.drop(index=keep)
        j = nodes.index[nodes.node == dst][0]
        nodes.loc[i, "geometry"] = parts[keep]
        nodes.loc[j, "geometry"] = nodes.loc[j, "geometry"].union(moved.union_all()).buffer(0)
        log.append(f"v1.2 exclave: {len(moved)} part(s) of {src}, {a.drop(index=keep).sum():.0f} km2 -> {dst}")
    return gpd.GeoDataFrame(nodes.reset_index(drop=True), crs=4326)


# AFG_1 split along the CWatM drainage divide: piece -> downstream node its cells exit to
AFG1_SPLIT = {"AFG_1_kurram": "PAK_12_KP", "AFG_1_gomal": "PAK_12_BA"}

# Proposed provinces as hard node boundaries (2019 geoBoundaries district names).
# Zone codes: SP = South Punjab outside Bahawalpur, BW = Bahawalpur, HZ = Hazara.
SOUTH_PUNJAB = ["Multan", "Khanewal", "Lodhran", "Vihari", "Bahawalpur", "Bahawalnagar", "Rahim Yar Khan",
                "Dera Ghazi Khan", "Layyah", "Muzaffargarh", "Rajanpur"]
BAHAWALPUR = ["Bahawalpur", "Bahawalnagar", "Rahim Yar Khan"]
HAZARA = ["Abbottabad", "Haripur", "Mansehra", "Battagram", "Kohistan", "Torghar"]
NESTED = {"SP", "BW", "HZ"}
NESTED_ON = False  # set by main() for versions >= v1_1
NEST_KEEP_KM2 = 500.0  # a sliver crossing a nested boundary above this size is kept, not merged

# District -> division (approximate, for reporting only). Divisions as of about
# 2019, matching the 2019 district polygons (later splits, e.g. Gujrat division
# 2022, are not applied). Districts not listed here are flagged as unsure.
DIVISIONS = {
    # Punjab
    "Bahawalpur": ["Bahawalpur", "Bahawalnagar", "Rahim Yar Khan"],
    "Dera Ghazi Khan": ["Dera Ghazi Khan", "Layyah", "Muzaffargarh", "Rajanpur"],
    "Multan": ["Multan", "Khanewal", "Lodhran", "Vihari"],
    "Faisalabad": ["Faisalabad", "Chiniot", "Jhang", "Toba Tek Singh"],
    "Gujranwala": ["Gujranwala", "Gujrat", "Hafizabad", "Mandi Bahauddin", "Narowal", "Sialkot"],
    "Lahore": ["Lahore", "Kasur", "Nankana Sahib", "Sheikhpura"],
    "Rawalpindi": ["Rawalpindi", "Attock", "Chakwal", "Jhelum"],
    "Sahiwal": ["Sahiwal", "Okara", "Pakpattan"],
    "Sargodha": ["Sargodha", "Bhakkar", "Khushab", "Mianwali"],
    # Khyber Pakhtunkhwa (merged tribal districts by their post-2018 division)
    "Hazara": ["Abbottabad", "Haripur", "Mansehra", "Battagram", "Kohistan", "Torghar"],
    "Malakand": ["Swat", "Buner", "Chitral", "Lower Dir", "Upper Dir", "Malakand", "Shangla", "Bajaur"],
    "Mardan": ["Mardan", "Swabi"],
    "Peshawar": ["Peshawar", "Charsadda", "Nowshera", "Khyber", "Mohmand"],
    "Kohat": ["Kohat", "Hangu", "Karak", "Kurram", "Orakzai"],
    "Bannu": ["Bannu", "Lakki Marwat", "North Waziristan"],
    "Dera Ismail Khan": ["Dera Ismail Khan", "Tank", "South Waziristan"],
    # Sindh
    "Karachi": ["Karachi"],
    "Hyderabad": ["Hyderabad", "Jamshoro", "Matiari", "Tando Allahyar", "Tando Muhammad Khan", "Dadu"],
    "Mirpur Khas": ["Mirpurkhas", "Umerkot", "Tharparkar"],
    "Sukkur": ["Sukkur", "Khairpur", "Ghotki"],
    "Larkana": ["Larkana", "Qambar Shahdadkot", "Shikarpur", "Jacobabad", "Kashmore"],
    "Shaheed Benazirabad": ["Nawabshah", "Naushehro Feroze", "Sanghar"],
    # Balochistan
    "Quetta": ["Quetta", "Pishin", "Qilla Abdullah"],
    "Makran": ["Kech", "Gwadar", "Panjgur"],
    "Kalat": ["Kalat", "Mastung", "Khuzdar", "Awaran", "Lasbela"],
    "Rakhshan": ["Kharan", "Chagai", "Nushki"],
    "Naseerabad": ["Nasirabad", "Jafarabad", "Jhal Magsi"],
    "Sibi": ["Sibi", "Ziarat"],
    "Zhob": ["Zhob", "Qilla Saifullah"],
    # Gilgit-Baltistan
    "Gilgit": ["Gilgit", "Hunza", "Nagar", "Ghizer"],
    "Baltistan": ["Skardu", "Shigar", "Kharmang", "Ghanche"],
    "Diamer": ["Diamer", "Astore"],
    # Islamabad
    "Islamabad": ["Islamabad Capital Territory"],
}
# Unsure (left without a division): best guess in brackets, to be confirmed
DIVISION_UNSURE = {
    "Thatta": "Banbhore or Hyderabad (Banbhore division created 2014?)",
    "Badin": "Banbhore or Hyderabad",
    "Kachhi": "Naseerabad or Sibi",
    "Dera Bugti": "Sibi?", "Kohlu": "Sibi?",
    "Loralai": "Loralai or Zhob (Loralai division created ~2018-2021)",
    "Barkhan": "Loralai or Zhob", "Musakhel": "Loralai or Zhob",
    "Azad Kashmir": "single polygon in the 2019 data; AJK divisions (Mirpur, Muzaffarabad, Poonch) not resolvable",
}


def at_least(version, ref):
    return VERSIONS.index(version) >= VERSIONS.index(ref)


def km2(g):
    return g.to_crs(EQ).area / 1e6


def load():
    old = gpd.read_file(WATER / "network" / "raw" / "Indus_bcu.shp").to_crs(4326)
    old["geometry"] = old.make_valid()
    prov = gpd.read_file(GB / "geoBoundaries-PAK-ADM1_simplified.geojson").to_crs(4326)
    prov = prov.rename(columns={"shapeISO": "province"})[["province", "geometry"]]
    prov["geometry"] = prov.make_valid()
    dist = gpd.read_file(GB / "geoBoundaries-PAK-ADM2_simplified.geojson").to_crs(4326)
    dist = dist.rename(columns={"shapeName": "district"})[["district", "geometry"]]
    dist["geometry"] = dist.make_valid()
    rp = gpd.GeoDataFrame(geometry=dist.to_crs(EQ).representative_point(), crs=EQ).to_crs(4326)
    dist["province"] = gpd.sjoin(rp, prov, how="left")["province"].values
    return old, prov, dist


def build_zones(prov, dist, log, nested=False):
    """Hard node boundaries: provinces (zone = PROV2 code) or, with ``nested``,
    Punjab split into PB (rest) / SP (South Punjab outside Bahawalpur) / BW
    (Bahawalpur) and KP into KP (rest) / HZ (Hazara). Zone geometry = province
    clipped by the union of its districts; parts < MIN_PART_KM2 left by the
    ADM1/ADM2 digitisation offsets go to the neighbouring zone of the same
    province with the longest contact."""
    rows = []
    for r in prov.itertuples():
        code = PROV2[r.province]
        if not nested or code not in ("PB", "KP"):
            rows.append((r.province, code, r.geometry))
            continue
        sets = {"PB": [("BW", BAHAWALPUR), ("SP", [d for d in SOUTH_PUNJAB if d not in BAHAWALPUR])],
                "KP": [("HZ", HAZARA)]}[code]
        rest = r.geometry
        for z, ds in sets:
            miss = [d for d in ds if d not in set(dist.district)]
            if miss:
                log.append(f"zone {z}: districts not in the 2019 data (assumed inside others): {', '.join(miss)}")
            g = r.geometry.intersection(dist[dist.district.isin(ds)].union_all()).intersection(rest)
            rows.append((r.province, z, g))
            rest = rest.difference(g)
        rows.append((r.province, code, rest))
    z = gpd.GeoDataFrame(rows, columns=["province", "zone", "geometry"], crs=4326)
    if nested:
        moved = 0.0
        for prv in z.province.unique():
            zz = z[z.province == prv]
            if len(zz) < 2:
                continue
            for i, r in zz.iterrows():
                parts = list(getattr(z.loc[i, "geometry"], "geoms", [z.loc[i, "geometry"]]))
                if len(parts) < 2:
                    continue
                pa = gpd.GeoSeries(parts, crs=4326)
                small = km2(pa) < MIN_PART_KM2
                for part in pa[small]:
                    oth = {j: part.buffer(0.01).intersection(z.loc[j, "geometry"]).area for j in zz.index if j != i}
                    j = max(oth, key=oth.get)
                    if oth[j] == 0:
                        continue
                    z.loc[j, "geometry"] = z.loc[j, "geometry"].union(part)
                    z.loc[i, "geometry"] = z.loc[i, "geometry"].difference(part)
                    moved += km2(gpd.GeoSeries([part], crs=4326)).iloc[0]
        log.append(f"zone clean-up: {moved:.0f} km2 of small detached zone parts (ADM1/ADM2 offsets) moved to "
                   f"the touching zone")
    z["geometry"] = z.make_valid()
    return z


def alt_provinces(df):
    """Alternative-province columns from province + zone."""
    df["province_alt_southpunjab"] = np.where(df.zone.isin(["SP", "BW"]), "PK-SP", df.province)
    df["province_alt_bahawalpur"] = np.where(df.zone.eq("BW"), "PK-BW",
                                             np.where(df.zone.eq("SP"), "PK-SP", df.province))
    df["province_alt_hazara"] = np.where(df.zone.eq("HZ"), "PK-HZ", df.province)
    return df


def provincial_split(old, prov, log, zones=None):
    pak = old[old.PID.str.startswith("PAK")]
    nested = zones is not None
    if zones is None:
        zones = prov.assign(zone=prov.province.map(PROV2))
    pieces = gpd.overlay(pak[["PID", "geometry"]], zones[["province", "zone", "geometry"]], how="intersection",
                         keep_geom_type=True)
    pieces = pieces.dissolve(by=["PID", "province", "zone"], as_index=False)
    pieces["km2"] = km2(pieces)
    # parent area outside the Pakistan boundary -> nearest piece of same parent
    pk = prov.union_all()
    for pid, par in pak.groupby("PID"):
        rest = par.geometry.iloc[0].difference(pk)
        if rest.is_empty:
            continue
        for part in getattr(rest, "geoms", [rest]):
            cand = pieces[pieces.PID == pid]
            dd = cand.to_crs(EQ).distance(gpd.GeoSeries([part], crs=4326).to_crs(EQ).iloc[0])
            j = dd.idxmin() if dd.min() > 0 else cand.loc[dd == 0, "km2"].idxmax()
            pieces.loc[j, "geometry"] = pieces.loc[j, "geometry"].union(part)
    # slivers
    pieces["km2"] = km2(pieces)
    par_km2 = pieces.groupby("PID")["km2"].transform("sum")
    is_main = pieces.province.eq("PK-IS") & pieces.km2.eq(pieces[pieces.province == "PK-IS"].km2.max())
    sl = pieces[(pieces.km2 < SLIVER_KM2) & (pieces.km2 / par_km2 < SLIVER_SHARE) & ~is_main]
    kept = []
    for i, r in sl.iterrows():
        cand = pieces[(pieces.PID == r.PID) & (pieces.index != i) & ~pieces.index.isin(sl.index)]
        j = cand.km2.idxmax()
        tz = pieces.loc[j, "zone"]
        if nested and r.zone != tz and (r.zone in NESTED or tz in NESTED):
            if r.km2 > NEST_KEEP_KM2:
                kept.append(i)
                log.append(f"NESTING CONFLICT (kept as own node, decision needed): sliver {r.PID} {r.zone} "
                           f"{r.km2:.0f} km2 would merge into {r.PID} {tz}")
                continue
            log.append(f"NESTING BROKEN by sliver merge: {r.PID} {r.zone} {r.km2:.0f} km2 -> {r.PID} {tz}")
        log.append(f"sliver merged: {r.PID} {r.province} {r.km2:.0f} km2 -> {pieces.loc[j,'PID']} {pieces.loc[j,'province']}"
                   + (f" (zone {r.zone} -> {tz})" if nested else ""))
        pieces.loc[j, "geometry"] = pieces.loc[j, "geometry"].union(r.geometry)
    pieces = pieces.drop(index=sl.index.difference(kept)).reset_index(drop=True)
    pieces["node"] = pieces.PID + "_" + pieces.zone
    pieces["parent"] = pieces.PID
    pieces["node_class"] = "river_basin"
    return pieces[["node", "parent", "province", "zone", "node_class", "geometry"]]


def outside_nodes(old, prov, dist, pieces, log):
    foot = old.union_all()
    d2g = {d: g for g, (_, ds) in OUTSIDE_GROUPS.items() for d in ds}
    rows = []
    for _, pr in prov.iterrows():
        rest = pr.geometry.difference(foot)
        if rest.is_empty:
            continue
        parts = gpd.GeoDataFrame(geometry=list(getattr(rest, "geoms", [rest])), crs=4326)
        parts["km2"] = km2(parts)
        parts = parts[parts.km2 >= MIN_PART_KM2]
        if parts.empty:
            continue
        x = gpd.overlay(parts.reset_index(names="part"), dist[["district", "geometry"]], how="intersection")
        x["km2"] = km2(x)
        # a group only takes district parts lying in that district's own province
        dprov = dict(zip(dist.district, dist.province))
        x["group"] = [d2g.get(d) if dprov.get(d) == pr.province else None for d in x.district]
        for _, r in x.iterrows():
            rows.append((r.group, pr.province, r.district, r.geometry, r.km2))
    x = gpd.GeoDataFrame(rows, columns=["group", "province", "district", "geometry", "km2"], crs=4326)
    # pieces whose district has no group: merge into a touching node of the same province
    nogrp = x[x.group.isna()]
    dzone = district_zones(dist)
    for i, r in nogrp.iterrows():
        cand = pieces[pieces.province == r.province]
        zc = cand[cand.zone == dzone.get(r.district, PROV2.get(r.province))]
        if not zc.empty:
            cand = zc
        elif not cand.empty and NESTED_ON:
            log.append(f"outside area {r.district} has no node of its own zone; nearest node of the province used")
        if cand.empty:
            log.append(f"outside area dropped: {r.district} {r.km2:.0f} km2")
            continue
        j = cand.to_crs(EQ).distance(gpd.GeoSeries([r.geometry], crs=4326).to_crs(EQ).iloc[0]).idxmin()
        log.append(f"outside area merged into {pieces.loc[j,'node']}: {r.district} ({r.province}) {r.km2:.0f} km2")
        pieces.loc[j, "geometry"] = pieces.loc[j, "geometry"].union(r.geometry)
    x = x[x.group.notna()]
    new = x.dissolve(by="group", as_index=False, aggfunc={"province": "first"})
    new["node_class"] = new.group.map(lambda g: OUTSIDE_GROUPS[g][0])
    new["parent"] = "NEW"
    new = new.rename(columns={"group": "node"})
    # zone of a new node: the zone of its districts (all in one zone, checked)
    zs = {g: {dzone[d] for d in OUTSIDE_GROUPS[g][1] if dzone.get(d)} for g in new.node}
    for g, s in zs.items():
        if len(s) > 1:
            log.append(f"NESTING: new node {g} spans zones {sorted(s)}")
    new["zone"] = [sorted(zs[g])[0] for g in new.node]
    return pieces, new[["node", "parent", "province", "zone", "node_class", "geometry"]]


def district_zones(dist, nested=None):
    """District -> zone code (SP / BW / HZ for the proposed provinces, else the
    province code). ``nested`` defaults to the module-level NESTED_ON switch."""
    on = NESTED_ON if nested is None else nested
    out = {}
    for d, p in zip(dist.district, dist.province):
        z = PROV2.get(p)
        if on:
            z = "BW" if d in BAHAWALPUR else "SP" if d in SOUTH_PUNJAB else "HZ" if d in HAZARA else z
        out[d] = z
    return out


def read_ldd(bounds=(60, 23, 83, 38)):
    import rasterio
    from affine import Affine

    with rasterio.open(LDD) as r:
        R = r.transform
        full = r.read(1)
    c0 = int(round((bounds[0] - R.c) / R.a)); c1 = int(round((bounds[2] - R.c) / R.a))
    r0 = int(round((R.f - bounds[3]) / -R.e)); r1 = int(round((R.f - bounds[1]) / -R.e))
    ldd = full[r0:r1, c0:c1]
    T = Affine(R.a, 0, R.c + c0 * R.a, 0, R.e, R.f + r0 * R.e)
    H, W = ldd.shape
    step = {1: (1, -1), 2: (1, 0), 3: (1, 1), 4: (0, -1), 6: (0, 1), 7: (-1, -1), 8: (-1, 0), 9: (-1, 1)}
    down = -np.ones(H * W, int)
    for k, (di, dj) in step.items():
        ii, jj = np.where(ldd == k)
        ni, nj = ii + di, jj + dj
        ok = (ni >= 0) & (ni < H) & (nj >= 0) & (nj < W)
        down[ii[ok] * W + jj[ok]] = ni[ok] * W + nj[ok]
    lat = T.f + T.e * (np.arange(H) + 0.5)
    carea = ((9.26 ** 2) * np.cos(np.radians(lat))[:, None] * np.ones((1, W))).ravel()
    indeg = np.bincount(down[down >= 0], minlength=H * W)
    ups = carea.copy()
    stack = list(np.where(indeg == 0)[0])
    while stack:
        c = stack.pop()
        n = down[c]
        if n >= 0:
            ups[n] += ups[c]
            indeg[n] -= 1
            if indeg[n] == 0:
                stack.append(n)
    return down, ups, T, (H, W)


def downstream_tree(nodes, old, log, overrides=None):
    from rasterio.features import rasterize

    down, ups, T, shape = read_ldd()
    lab = rasterize(((g, i + 1) for i, g in enumerate(nodes.geometry)), out_shape=shape,
                    transform=T, fill=0, dtype="int32").ravel()
    flow = defaultdict(float)
    c = np.where((lab > 0) & (down >= 0))[0]
    n = down[c]
    m = (lab[n] > 0) & (lab[n] != lab[c])
    for a, b, v in zip(lab[c[m]], lab[n[m]], ups[c[m]]):
        flow[(a - 1, b - 1)] += v
    olddown = dict(zip(old.PID, old.DOWN))
    pid_of = dict(zip(nodes.index, nodes.parent.where(nodes.parent != "NEW", None)))
    pid_of.update({i: nodes.loc[i, "node"] for i in nodes.index if nodes.loc[i, "parent"] == "OLD"})
    # parent outlet piece: piece containing old OUTX/OUTY
    outlet_piece = {}
    for _, o in old.iterrows():
        pt = Point(o.OUTX, o.OUTY)
        cand = nodes[nodes.parent.eq(o.PID) | nodes.node.eq(o.PID)]
        if cand.empty:
            continue
        dd = cand.to_crs(EQ).distance(gpd.GeoSeries([pt], crs=4326).to_crs(EQ).iloc[0])
        outlet_piece[o.PID] = dd.idxmin()
    DOWN = {}
    for i, r in nodes.iterrows():
        if r.parent == "NEW":
            DOWN[i] = None  # canal-fed / closed / city: terminal for river routing
            continue
        pid = r.node if r.parent == "OLD" else r.parent
        dpid = olddown.get(pid)
        dpid = None if (dpid is None or (isinstance(dpid, float) and np.isnan(dpid))) else dpid
        allowed = set(nodes.index[(nodes.parent == pid) | (nodes.node == pid)]) - {i}
        if dpid:
            allowed |= set(nodes.index[(nodes.parent == dpid) | (nodes.node == dpid)])
        is_outlet = outlet_piece.get(pid) == i
        if is_outlet:  # the parent's outlet piece must leave the parent
            allowed = {k for k in allowed if (nodes.loc[k, "parent"] == dpid or nodes.loc[k, "node"] == dpid)}
        fl = {b: v for (a, b), v in flow.items() if a == i and b in allowed}
        if fl:
            DOWN[i] = max(fl, key=fl.get)
        elif is_outlet and NESTED_ON and dpid:
            # v1_1: no LDD flow into the downstream parent -> its piece nearest
            # to this parent's outlet point (where the water actually enters)
            o = old[old.PID == pid].iloc[0]
            cand = nodes[nodes.parent.eq(dpid) | nodes.node.eq(dpid)]
            dd = cand.to_crs(EQ).distance(gpd.GeoSeries([Point(o.OUTX, o.OUTY)], crs=4326).to_crs(EQ).iloc[0])
            DOWN[i] = dd.idxmin()
            log.append(f"outlet {r.node}: no LDD flow into {dpid}; DOWN = {nodes.loc[DOWN[i], 'node']} "
                       f"(nearest {dpid} piece to the outlet point)")
        elif is_outlet:
            DOWN[i] = outlet_piece.get(dpid) if dpid else None
        else:
            DOWN[i] = outlet_piece.get(pid)
    idx = dict(zip(nodes.node, nodes.index))
    for n, (tgt, why) in (overrides or {}).items():
        if n in idx and tgt in idx:
            log.append(f"DOWN override: {n} -> {tgt} (was {nodes.loc[DOWN[idx[n]], 'node'] if DOWN[idx[n]] is not None else None})")
            DOWN[idx[n]] = idx[tgt]
        else:
            log.append(f"DOWN override not applied (node missing): {n} -> {tgt}")
    # break cycles: walk each chain; on a cycle, send the offending piece to its parent outlet
    for i in nodes.index:
        seen = []
        k = i
        while k is not None and k not in seen:
            seen.append(k)
            k = DOWN.get(k)
        if k is not None:  # cycle
            j = seen[-1]
            pid = nodes.loc[j, "parent"]
            tgt = outlet_piece.get(pid) if outlet_piece.get(pid) != j else outlet_piece.get(olddown.get(pid))
            log.append(f"cycle broken: {nodes.loc[j,'node']} -> {nodes.loc[tgt,'node'] if tgt is not None else None}")
            DOWN[j] = tgt
    nodes["DOWN"] = [nodes.loc[DOWN[i], "node"] if DOWN[i] is not None else None for i in nodes.index]
    # share of LDD outflow that follows the chosen DOWN (diagnostic)
    # and the main alternative: largest outflow to any other node (unrestricted)
    share, alt, alt_share = [], [], []
    for i in nodes.index:
        out = {b: v for (a, b), v in flow.items() if a == i}
        tot = sum(out.values())
        share.append(np.nan if tot == 0 or DOWN[i] is None else out.get(DOWN[i], 0) / tot)
        oth = {b: v for b, v in out.items() if b != DOWN[i]}
        k = max(oth, key=oth.get) if oth else None
        alt.append(nodes.loc[k, "node"] if k is not None else None)
        alt_share.append(oth[k] / tot if k is not None else np.nan)
    nodes["ldd_share_to_DOWN"] = np.round(share, 2)
    nodes["ldd_alt_node"] = alt
    nodes["ldd_alt_share"] = np.round(alt_share, 2)
    return nodes


def split_afg1(nodes, log):
    """Split AFG_1 along the CWatM 5' drainage divide: every AFG_1 cell is
    followed down the LDD to the first cell outside AFG_1; cells leaving into
    AFG1_SPLIT's target nodes form the two pieces (other exits are logged and
    go with the piece of their nearest classified cell)."""
    from rasterio.features import rasterize
    from shapely.geometry import box

    down, ups, T, shape = read_ldd()
    lab = rasterize(((g, i + 1) for i, g in enumerate(nodes.geometry)), out_shape=shape,
                    transform=T, fill=0, dtype="int32").ravel()
    name = dict(zip(range(1, len(nodes) + 1), nodes.node))
    a = int(nodes.index[nodes.node == "AFG_1"][0]) + 1
    tgt2piece = {t: p for p, t in AFG1_SPLIT.items()}
    cells = np.where(lab == a)[0]
    exit_of = {}
    for c in cells:
        k, n = c, 0
        while k >= 0 and lab[k] == a and n < 10000:
            k, n = down[k], n + 1
        exit_of[c] = name.get(int(lab[k]), "outside") if k >= 0 else "sink"
    ex = pd.Series(exit_of)
    log.append("AFG_1 cells by LDD exit node: " + ", ".join(f"{k}={v}" for k, v in ex.value_counts().items()))
    W = shape[1]
    piece = ex.map(tgt2piece)
    known = piece.dropna()
    for c in piece[piece.isna()].index:  # other exits: nearest classified cell
        d = (known.index // W - c // W) ** 2 + (known.index % W - c % W) ** 2
        piece[c] = known.iloc[int(np.argmin(d))]

    def cellbox(c):
        i, j = divmod(int(c), W)
        x0, y0 = T * (j, i)
        x1, y1 = T * (j + 1, i + 1)
        return box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))

    geom = nodes.loc[nodes.node == "AFG_1", "geometry"].iloc[0]
    pn = list(AFG1_SPLIT)
    g1 = geom.intersection(gpd.GeoSeries([cellbox(c) for c in piece[piece == pn[1]].index]).union_all())
    g0 = geom.difference(g1)
    # detached parts < MIN_PART_KM2 (cell-edge effects) go to the other piece
    for _ in range(2):
        for gi, go in ((0, 1), (1, 0)):
            gs = [g0, g1]
            parts = gpd.GeoSeries(list(getattr(gs[gi], "geoms", [gs[gi]])), crs=4326)
            if len(parts) > 1:
                small = parts[km2(parts) < MIN_PART_KM2]
                if len(small):
                    sm = small.union_all()
                    gs[gi], gs[go] = gs[gi].difference(sm), gs[go].union(sm)
            g0, g1 = gs
    row = nodes[nodes.node == "AFG_1"].iloc[0]
    new = gpd.GeoDataFrame([{**row.to_dict(), "node": pn[0], "parent": "AFG_1", "geometry": g0},
                            {**row.to_dict(), "node": pn[1], "parent": "AFG_1", "geometry": g1}], crs=4326)
    a0, a1 = km2(new).round(0)
    log.append(f"AFG_1 split: {pn[0]} {a0:.0f} km2, {pn[1]} {a1:.0f} km2")
    out = pd.concat([nodes[nodes.node != "AFG_1"], new], ignore_index=True)
    return gpd.GeoDataFrame(out, crs=4326)


def resolve(ref, nodes):
    if isinstance(ref, str):
        return ref if ref in set(nodes.node) else None
    hit = nodes[nodes.contains(Point(*ref))]
    return hit.node.iloc[0] if len(hit) else None


def set_version(version):
    global VERSION, OUT
    VERSION = version
    OUT = WATER / "delineation" / f"provincial_{version}"


def node_labels(nodes):
    """v1: water_source / main_use from node_class, and the cities in each node."""
    lab = nodes.node_class.map(NODE_LABELS)
    nodes.insert(nodes.columns.get_loc("node_class") + 1, "water_source", [w for w, _ in lab])
    nodes.insert(nodes.columns.get_loc("water_source") + 1, "main_use", [u for _, u in lab])
    pts = gpd.GeoDataFrame({"city": list(CITIES)}, geometry=[Point(*p) for p in CITIES.values()], crs=4326)
    hit = gpd.sjoin(pts, nodes[["node", "geometry"]], how="left", predicate="within")
    by_node = hit.dropna(subset=["node"]).groupby("node").city.agg("; ".join)
    nodes["cities"] = nodes.node.map(by_node).fillna("")
    return nodes, hit[["city", "node"]]


def main(version=VERSION):
    global NESTED_ON
    set_version(version)
    v1 = version != "v0"
    v11 = at_least(version, "v1_1")
    v12 = at_least(version, "v1_2")
    NESTED_ON = v11
    OUT.mkdir(parents=True, exist_ok=True)
    log: list[str] = []
    old, prov, dist = load()
    zones = build_zones(prov, dist, log, nested=True) if v11 else None
    pieces = provincial_split(old, prov, log, zones=zones)
    pieces, new = outside_nodes(old, prov, dist, pieces, log)
    foreign = old[~old.PID.str.startswith("PAK")].copy()
    foreign = foreign.assign(node=foreign.PID, parent="OLD", province=foreign.PID.str[:3], zone=foreign.PID.str[:3],
                             node_class="transboundary" if v1 else "river_basin")
    nodes = pd.concat([pieces, new, foreign[["node", "parent", "province", "zone", "node_class", "geometry"]]],
                      ignore_index=True)
    nodes = gpd.GeoDataFrame(nodes, crs=4326)
    if v11:
        nodes = split_afg1(nodes, log)
        nodes["geometry"] = nodes.make_valid().buffer(0)  # zone / split overlays can leave invalid rings
    if v12:
        nodes = merge_v12(nodes, log)
    nodes["area_km2"] = km2(nodes).round(0)
    overrides = ({**MANUAL_DOWN, **MANUAL_DOWN_V12} if v12 else MANUAL_DOWN) if v11 else None
    nodes = downstream_tree(nodes, old, log, overrides=overrides)
    if v1:
        nodes, city_hits = node_labels(nodes)
    if v11:
        nodes = alt_provinces(nodes)
        nodes["down_source"] = [overrides[n][1] if n in overrides and d == overrides[n][0] else
                                ("CWatM LDD tree" if isinstance(d, str) else "") for n, d in zip(nodes.node, nodes.DOWN)]

    # population (SSP2 2025), uniform density within district (placeholder for gridded pop)
    nd = gpd.overlay(nodes[["node", "geometry"]], dist, how="intersection", keep_geom_type=True)
    nd["km2"] = km2(nd)
    dkm2 = km2(dist).groupby(dist.district).sum()
    nd["w_area_of_district"] = nd.km2 / nd.district.map(dkm2)
    if POP.exists():
        pop = pd.read_csv(POP)
        pop = pop[(pop.ssp == "SSP2") & (pop.year == 2025)].set_index("district").population
        nd["pop_2025_ssp2"] = nd.w_area_of_district * nd.district.map(pop)
    nd = nd[nd.w_area_of_district > 0.001]
    nodes["pop_2025_ssp2_M"] = (nodes.node.map(nd.groupby("node").pop_2025_ssp2.sum()) / 1e6).round(2) \
        if "pop_2025_ssp2" in nd else np.nan
    if v11:  # dominant division by area (approximate, reporting only)
        d2div = {d: dv for dv, ds in DIVISIONS.items() for d in ds}
        nd["division"] = nd.district.map(d2div)
        dv = nd.dropna(subset=["division"]).groupby(["node", "division"]).km2.sum().reset_index()
        dv = dv.sort_values("km2").groupby("node").tail(1).set_index("node")
        pk = nodes.province.str.startswith("PK")
        nodes["division"] = nodes.node.map(dv.division).where(pk).fillna("")
        nodes["division_share"] = (nodes.node.map(dv.km2) / km2(nodes).values).round(2).where(pk)

    # crosswalk old -> new (area share of old node)
    cw = gpd.overlay(old[["PID", "geometry"]], nodes[["node", "geometry"]], how="intersection", keep_geom_type=True)
    cw["km2"] = km2(cw)
    cw["w_area_of_old"] = (cw.km2 / cw.PID.map(km2(old).groupby(old.PID).sum())).round(4)
    cw = cw[cw.w_area_of_old >= 0.001][["PID", "node", "km2", "w_area_of_old"]]

    # links
    links = [dict(from_node=r.node, to_node=r.DOWN, link_type="river", name="DOWN (CWatM LDD, tree)")
             for r in nodes.itertuples() if r.DOWN]
    if v11:
        for lk in links:
            if lk["from_node"] in overrides and overrides[lk["from_node"]][0] == lk["to_node"]:
                lk["name"] = "DOWN (manual override)"
                lk["override_reason"] = overrides[lk["from_node"]][1]
    supply = SUPPLY_LINKS
    if v12:
        supply = [s for s in SUPPLY_LINKS if s[3] not in V12_DROP_LINKS] + [s for s in V12_ADD_LINKS if s[1]]
        for a, b, t, nm in V12_ADD_LINKS:
            if b is None:  # sink: water leaves the modelled system
                links.append(dict(from_node=resolve(a, nodes), to_node=None, link_type=t, name=nm,
                                  capacity_mcm=V12_LINK_CAPACITY_MCM.get(nm)))
    for a, b, t, nm in supply:
        fa, fb = resolve(a, nodes), resolve(b, nodes)
        if fa is None or fb is None or fa == fb:
            log.append(f"supply link not placed ({nm}): from={fa} to={fb}")
            continue
        if v1 and nm in V1_LINK_CHANGES:
            t, nm = V1_LINK_CHANGES[nm]
        links.append(dict(from_node=fa, to_node=fb, link_type=t, name=nm))
    old_canals = pd.read_csv(WATER / "network" / "raw" / "indus_bcu_canals.csv")
    for r in old_canals.itertuples():
        fa, fb = resolve((r.in_x, r.in_y), nodes), resolve((r.out_x, r.out_y), nodes)
        if fa and fb and fa != fb:
            links.append(dict(from_node=fa, to_node=fb, link_type="canal_feeder", name=f"link canal: {r.name}",
                              capacity_m3_per_sec=r.capacity_m3_per_sec, length_km=r.length_km))
        else:
            log.append(f"link canal internal to one node now: {r.name} ({fa})")
    links = pd.DataFrame(links)

    # QA
    qa = []
    pakn = nodes[nodes.province.str.startswith("PK")]
    qa.append(f"nodes: {len(nodes)} total, {len(pakn)} Pakistani "
              f"({(pakn['node_class']=='river_basin').sum()} river-basin, {(pakn['node_class']=='canal_fed').sum()} canal-fed, "
              f"{(pakn['node_class']=='city').sum()} city, {(pakn['node_class']=='closed_basin').sum()} closed-basin)")
    if v1:
        for c in ["node_class", "water_source", "main_use"]:
            qa.append(f"{c}: " + ", ".join(f"{k}={v}" for k, v in nodes[c].value_counts().items()))
        qa.append("cities (approximate points): " + ", ".join(f"{r.city}->{r.node}" for r in city_hits.itertuples()))
        sup = links[links.link_type != "river"]
        nofeed = [n for n in nodes.loc[nodes.water_source == "canal", "node"] if n not in set(sup.to_node)]
        qa.append(f"canal-sourced nodes without an incoming canal link: {', '.join(nofeed) or 'none'}")
        qa.append(f"supply/canal links: {len(sup)} ({sup.capacity_m3_per_sec.notna().sum()} with measured "
                  f"capacity, {sup.capacity_m3_per_sec.isna().sum()} blank)")
        qa.append("link types: " + ", ".join(f"{k}={v}" for k, v in links.link_type.value_counts().items()))
        dd = nd.groupby("district").w_area_of_district.max()
        qa.append(f"district purity (largest node share of each district's area): {(dd >= 0.98).sum()} of "
                  f"{len(dd)} districts >= 0.98, min {dd.min():.2f} ({dd.idxmin()})")
    pur = gpd.overlay(pakn[["node", "province", "geometry"]], prov.rename(columns={"province": "p2"}),
                      how="intersection", keep_geom_type=True)
    pur["km2"] = km2(pur)
    t = pur.groupby("node").apply(lambda g: g.loc[g.p2 == g.province.iloc[0], "km2"].sum() / g.km2.sum(),
                                  include_groups=False)
    qa.append(f"province purity: min {t.min():.3f}, nodes <0.98: {', '.join(f'{k}={v:.2f}' for k, v in t[t<0.98].items()) or 'none'}")
    cov = gpd.overlay(prov, gpd.GeoDataFrame(geometry=[pakn.union_all()], crs=4326), how="intersection")
    cov = (km2(cov).groupby(cov.province).sum() / km2(prov).groupby(prov.province).sum() * 100).round(1)
    qa.append("province coverage %: " + ", ".join(f"{k}={v}" for k, v in cov.items()))
    if v11:
        qa += nesting_qa(pakn, zones, nd, log)
    pairs = {(a, b) for a, b in zip(links[links.link_type == "river"].from_node, links[links.link_type == "river"].to_node)}
    qa.append(f"two-way river links: {sum(1 for a,b in pairs if (b,a) in pairs)//2}")
    low = nodes[(nodes.ldd_share_to_DOWN < 0.8)]
    qa.append("nodes where <80% of CWatM outflow follows DOWN (review): "
              + (", ".join(f"{r.node}->{r.DOWN} ({r.ldd_share_to_DOWN})" for r in low.itertuples()) or "none"))
    qa.append("population 2025 SSP2 by province (M, uniform-in-district): " + ", ".join(
        f"{k}={v:.1f}" for k, v in pakn.groupby("province").pop_2025_ssp2_M.sum().items()))
    if v1:
        review = review_pack(nodes)
        review.to_csv(OUT / f"links_review_{version}.csv", index=False)
        irbp_qa = write_irbp(nodes, links, live=(version == IRBP_VERSION))
        qa += ["", "IRBP basin-definition files:"] + irbp_qa
    qa += ["", "log:"] + log

    if not v1:  # v0 file layout
        nodes = nodes.rename(columns={"node_class": "type"}).drop(columns=["ldd_alt_node", "ldd_alt_share"])
    if not v11:  # v0 / v1 file layout
        nodes = nodes.drop(columns="zone")
    else:
        first = ["node", "parent", "province", "province_alt_southpunjab", "province_alt_bahawalpur",
                 "province_alt_hazara", "zone", "division", "division_share"]
        nodes = nodes[first + [c for c in nodes.columns if c not in first]]
        alt_provinces(zones).to_file(OUT / f"zones_{version}.gpkg", driver="GPKG")
    nodes.to_file(OUT / f"nodes_{version}.gpkg", driver="GPKG")
    nodes.drop(columns="geometry").to_csv(OUT / f"nodes_{version}.csv", index=False)
    cw.round({"km2": 1, "w_area_of_old": 4}).to_csv(OUT / "crosswalk_old_new.csv", index=False)
    nd.drop(columns="geometry").round(4).to_csv(OUT / f"node_district_{version}.csv", index=False)
    links.to_csv(OUT / f"links_{version}.csv", index=False)
    (OUT / f"qa_{version}.txt").write_text("\n".join(qa), encoding="utf-8")
    print("\n".join(qa))

    return nodes, links, prov


def nesting_qa(pakn, zones, nd, log):
    """Purity and coverage of the Pakistani nodes for the current and the
    alternative province schemes, nesting conflicts and division flags."""
    qa = []
    z = alt_provinces(zones.copy())
    for col in ["province_alt_southpunjab", "province_alt_bahawalpur", "province_alt_hazara"]:
        x = gpd.overlay(pakn[["node", col, "geometry"]], z[[col, "geometry"]].rename(columns={col: "z2"}),
                        how="intersection", keep_geom_type=True)
        x["km2"] = km2(x)
        t = x.groupby("node").apply(lambda g: g.loc[g.z2 == g[col].iloc[0], "km2"].sum() / g.km2.sum(),
                                    include_groups=False)
        reg = z.dissolve(by=col)
        cov = {}
        for code in sorted(set(z[col]) & {"PK-SP", "PK-BW", "PK-HZ", "PK-PB", "PK-KP"}):
            mine = pakn[pakn[col] == code]
            inter = reg.loc[[code]].intersection(mine.union_all()) if len(mine) else None
            cov[code] = 0.0 if inter is None else round(
                float(km2(gpd.GeoSeries(inter, crs=4326)).sum() / km2(reg.loc[[code]]).sum() * 100), 1)
        qa.append(f"{col}: purity min {t.min():.3f}, nodes <0.98: "
                  f"{', '.join(f'{k}={v:.2f}' for k, v in t[t < 0.98].items()) or 'none'}; "
                  f"coverage by own nodes %: " + ", ".join(f"{k}={v}" for k, v in cov.items()))
    nest = [s for s in log if s.startswith("NESTING")]
    qa.append(f"nesting conflicts / breaks: {len(nest)}" + ("".join(f"\n  {s}" for s in nest)))
    d2div = {d for ds in DIVISIONS.values() for d in ds}
    unsure = sorted(set(nd.loc[nd.node.isin(pakn.node), "district"]) - d2div)
    qa.append("districts without a division (unsure, left blank): " + ", ".join(
        f"{d} [{DIVISION_UNSURE.get(d, 'not listed')}]" for d in unsure))
    return qa


def review_pack(nodes):
    """River links where < 80 % of the CWatM LDD outflow follows DOWN, with the
    main LDD alternative and a note on the river geography (links unchanged)."""
    low = nodes[nodes.ldd_share_to_DOWN < 0.8]
    note = low.node.map(REVIEW_NOTES).fillna("")
    if VERSION != "v1":  # notes were written for the v1 links: keep only where the link is unchanged
        v1 = pd.read_csv(WATER / "delineation" / "provincial_v1" / "links_v1.csv")
        same = set(zip(v1.from_node, v1.to_node))
        note = note.where([(a, b) in same for a, b in zip(low.node, low.DOWN)], "(new in this version: no note yet)")
        new = low.node.map(REVIEW_NOTES_V11)
        note = new.where(new.notna(), note)
    return pd.DataFrame({
        "from_node": low.node, "to_node": low.DOWN, "ldd_share_to_DOWN": low.ldd_share_to_DOWN,
        "ldd_alt_node": low.ldd_alt_node, "ldd_alt_share": low.ldd_alt_share,
        "geography_note": note,
        "decision": "",  # to be filled by the reviewer: keep / change to <node>
    })


# ---- IRBP: basin-definition files in the IRB format --------------------------
IRBP = "IRBP"
COUNTRY_LABEL = {"PAKISTAN": "Pakistan", "AFGHAN_SOUTH": "Afghan South", "AFGHAN_NORTH": "Afghan North",
                 "CHINA": "China", "INDIA_WEST": "India West", "INDIA_EAST": "India East"}


def irbp_ids(nodes):
    """v1 node -> IRBP BCU_name ("<BASIN_ID>|<REGION>").

    Foreign nodes keep their IRB id (1-11), so their rows in IRB input files
    carry over unchanged. Pakistani pieces get <IRB id of parent><k> (e.g.
    PAK_1 = 13 -> 131, 132, 133), new nodes 251.. ; no id collides with an
    IRB Pakistani id (12-24), so IRB rows can never be matched by mistake.
    """
    from _pid_crosswalk import CROSSWALK

    ids = {}
    for r in nodes.itertuples():
        if r.parent == "OLD":
            ids[r.node] = CROSSWALK[r.node]
    for pid, g in nodes[~nodes.parent.isin(["OLD", "NEW"])].groupby("parent"):
        base, region = CROSSWALK[pid].split("|")
        mult = 10 if pid.startswith("PAK") else 100  # split foreign node (AFG_1): 101, 102
        for k, n in enumerate(sorted(g.node), start=1):
            ids[n] = f"{int(base) * mult + k}|{region}"
    for k, n in enumerate([g for g in OUTSIDE_GROUPS if g in set(nodes.node)], start=1):
        ids[n] = f"{250 + k}|PAKISTAN"
    return ids


def centroid_km(geoms, a, b):
    """Great-circle distance between two node centroids (equal-area centroid),
    the method behind network/raw/PID_distances_km.csv."""
    c = gpd.GeoSeries([geoms[a], geoms[b]], crs=4326).to_crs(EQ).centroid.to_crs(4326)
    lo1, la1, lo2, la2 = np.radians([c.iloc[0].x, c.iloc[0].y, c.iloc[1].x, c.iloc[1].y])
    h = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(h))


def write_irbp(nodes, links, live=True):
    """basins_by_region_simpl_IRBP.csv, basins_country_IRBP.csv,
    basin_links_IRBP.csv and node/IRBP.yaml from the nodes and links. ``live``:
    into the package data (the model's IRBP); else into OUT/irbp/ (archive of
    a superseded version)."""
    qa = []
    if live:
        d_del, d_net, d_node = WATER / "delineation", WATER / "network", PKG / "data" / "node"
    else:
        d_del = d_net = d_node = OUT / "irbp"
        d_del.mkdir(parents=True, exist_ok=True)
        qa.append(f"(archive copy, not the live IRBP files: written to provincial_{VERSION}/irbp/)")
    ids = irbp_ids(nodes)
    bid = {n: int(b.split("|")[0]) for n, b in ids.items()}
    reg = {n: b.split("|")[1] for n, b in ids.items()}
    deg2 = nodes.geometry.area  # area in square degrees, as the IRB "area" column
    df = pd.DataFrame({
        "NAME": [f"{n} - {IRBP}" for n in nodes.node],
        "BASIN": nodes.node.values,
        "REGION": nodes.node.map(reg).values,
        "BASIN_ID": nodes.node.map(bid).values,
        "area": deg2.values,
        "area_km2": km2(nodes).values,
        "BCU_name": nodes.node.map(ids).values,
    }).sort_values("BASIN_ID").reset_index(drop=True)
    df.to_csv(d_del / f"basins_by_region_simpl_{IRBP}.csv", index=False)
    dc = df.copy()
    dc.insert(0, "FID_basins", range(1, len(dc) + 1))
    dc.insert(0, "Shape *", "Polygon")
    dc.insert(0, "FID", range(1, len(dc) + 1))
    dc.to_csv(d_del / f"basins_country_{IRBP}.csv", index=False)

    # links: river (non-terminal), canals; transmission routes mapped from IRB
    geoms = dict(zip(nodes.node, nodes.geometry))
    rows = []
    for r in links.itertuples():
        if r.link_type == "interbasin_canal" and not isinstance(r.to_node, str):
            cap = getattr(r, "capacity_mcm", np.nan)
            rows.append(dict(from_basin=ids[r.from_node], to_basin=np.nan, link_type=r.link_type,
                             name=f"sink: {r.from_node} ({r.name})", distance_km=100.0,
                             existing_capacity=cap, capacity_unit="MCM/year", bidirectional="false",
                             source=f"provincial_{VERSION}: spec 04 sec 4b; capacity approximate (literature), "
                                    "not forced (no lower bound)"))
            continue
        if not isinstance(r.to_node, str):
            continue  # terminal node: no sink row (IRB has none for its outlet either)
        if r.link_type not in ("river", "canal_conv", "canal_feeder"):
            qa.append(f"link not written (link type {r.link_type} not in network/config.yaml): {r.name}")
            continue
        cap = getattr(r, "capacity_m3_per_sec", np.nan)
        dist_km = r.length_km if r.link_type != "river" and pd.notna(getattr(r, "length_km", np.nan)) \
            else centroid_km(geoms, r.from_node, r.to_node)
        lf = f"provincial_{VERSION}/links_{VERSION}.csv"
        why = getattr(r, "override_reason", np.nan)
        src = (f"{lf}: {why}" if isinstance(why, str) else
               f"{lf}: CWatM 5' LDD, tree" if r.link_type == "river" else
               "network/raw/indus_bcu_canals.csv, located by head/tail coordinates" if pd.notna(cap) else
               f"{lf}: approximate barrage/command location; capacity not known")
        rows.append(dict(from_basin=ids[r.from_node], to_basin=ids[r.to_node], link_type=r.link_type,
                         name=f"{VERSION + ' DOWN' if r.link_type == 'river' else 'canal'}: {r.from_node}->{r.to_node}"
                              + ("" if r.link_type == "river" else f" ({r.name})")
                              + (" (manual override)" if isinstance(why, str) else ""),
                         distance_km=round(float(dist_km), 1),
                         existing_capacity=round(cap * 31.536, 1) if pd.notna(cap) else np.nan,
                         capacity_unit="MCM/year", bidirectional="false", source=src))
    # transmission: IRB route between parents -> the touching child pair with the
    # longest shared border (else the nearest pair); capacity copied unchanged
    tr = pd.read_csv(WATER / "network" / f"basin_links_IRB.csv", dtype=str)
    tr = tr[tr.link_type == "transmission"]
    from _pid_crosswalk import CROSSWALK

    pid_of = {v: k for k, v in CROSSWALK.items()}
    kids = defaultdict(list)
    for r in nodes.itertuples():
        kids[r.node if r.parent == "OLD" else r.parent].append(r.node)
    eq = nodes.set_index("node").geometry.to_crs(EQ).make_valid()
    for r in tr.itertuples():
        A, B = kids[pid_of[r.from_basin]], kids[pid_of[r.to_basin]]
        best = max(((a, b) for a in A for b in B),
                   key=lambda p: (eq[p[0]].intersection(eq[p[1]]).length, -eq[p[0]].distance(eq[p[1]])))
        a, b = best
        rows.append(dict(from_basin=ids[a], to_basin=ids[b], link_type="transmission",
                         name=f"transmission route mapped from IRB {pid_of[r.from_basin]}|{pid_of[r.to_basin]}: {a}|{b}",
                         distance_km=round(float(centroid_km(geoms, a, b)), 1),
                         existing_capacity=r.existing_capacity, capacity_unit="MW", bidirectional="true",
                         source="basin_links_IRB.csv transmission row; endpoints = child pair with longest shared "
                                f"border ({VERSION} geometry), to be checked against the grid map"))
    bl = pd.DataFrame(rows)
    bl.to_csv(d_net / f"basin_links_{IRBP}.csv", index=False)

    # node codelist, same layout as node/IRB.yaml
    parent = {"PAKISTAN": "R12_PAK"}
    y = [f"# Basin code list for IRBP (provincial NEST nodes {VERSION}).", "#",
         "# Written by model/water/data/pre_processing/build_provincial_nodes_IRB.py.",
         "# Basin nodes '<id>|<REGION>'; Pakistani ids: <IRB parent id><k>, new nodes 251+.",
         f"# The {VERSION} node name is given in 'name'.", "", "World:", "  name: World",
         "  description: IRBP basin regions (Indus + Pakistani provinces)", ""]
    for rg in ["AFGHAN_SOUTH", "AFGHAN_NORTH", "CHINA", "INDIA_EAST", "INDIA_WEST"]:
        y += [f"{rg}:", "  parent: World", f"  name: {COUNTRY_LABEL[rg]}", ""]
    y += ["R12_PAK:", "  parent: World", "  name: Pakistan", ""]
    for r in df.itertuples():
        y += [f'"{r.BCU_name}":', f"  parent: {parent.get(r.REGION, r.REGION)}",
              f"  name: Basin {r.BASIN_ID} {r.BASIN}", f"  area: '{r.area_km2}'", ""]
    (d_node / f"{IRBP}.yaml").write_text("\n".join(y), encoding="utf-8")

    bcu = set(df.BCU_name)
    qa.append(f"basins: {len(df)} ({(df.REGION == 'PAKISTAN').sum()} PAKISTAN), BCU_name unique: "
              f"{df.BCU_name.is_unique}, overlap with IRB Pakistani ids 12-24: "
              f"{sorted(set(df.BASIN_ID) & set(range(12, 25))) or 'none'}")
    qa.append(f"area km2: IRBP {df.area_km2.sum():.0f} (IRB file "
              f"{pd.read_csv(WATER / 'delineation' / 'basins_by_region_simpl_IRB.csv').area_km2.sum():.0f})")
    qa.append("basin_links rows: " + ", ".join(f"{k}={v}" for k, v in bl.link_type.value_counts().items())
              + f"; all endpoints defined: {set(bl.from_basin) | set(bl.to_basin) <= bcu}")
    rv = bl[bl.link_type == "river"]
    rp = set(zip(rv.from_basin, rv.to_basin))
    qa.append(f"river: two-way pairs {sum(1 for a, b in rp if (b, a) in rp) // 2}, nodes with >1 DOWN "
              f"{int((rv.from_basin.value_counts() > 1).sum())}")
    return qa


def plot_map(review=False):
    """Write map_nodes_<v>.svg (or, with ``review``, map_links_review_<v>.svg:
    the river links of links_review_<v>.csv in red, their main LDD alternative
    dashed purple) from the saved outputs, without matplotlib
    (``python build_provincial_nodes_IRB.py --map``)."""
    v = VERSION
    nodes = gpd.read_file(OUT / f"nodes_{v}.gpkg")
    links = pd.read_csv(OUT / f"links_{v}.csv")
    prov = gpd.read_file(GB / "geoBoundaries-PAK-ADM1_simplified.geojson")
    cls = "type" if "type" in nodes else "node_class"
    rev = pd.read_csv(OUT / f"links_review_{v}.csv") if review else None
    x0, y0, x1, y1 = 60.5, 23.5, 81.5, 37.5
    S = 60.0  # px per degree

    def xy(x, y):
        return (x - x0) * S, (y1 - y) * S

    def path(geom):
        out = []
        for poly in getattr(geom, "geoms", [geom]):
            for ring in [poly.exterior, *poly.interiors]:
                pts = [xy(*c[:2]) for c in ring.coords]
                out.append("M" + "L".join(f"{a:.1f},{b:.1f}" for a, b in pts) + "Z")
        return "".join(out)

    col = {"river_basin": "#9ecae1", "canal_fed": "#fdae6b", "city": "#de2d26", "closed_basin": "#c7e9c0",
           "transboundary": "#d9d9d9"}
    W, H = (x1 - x0) * S, (y1 - y0) * S
    mk = {"a": "#08519c", "b": "#d94801", "r": "#cb181d", "p": "#6a51a3", "g": "#9e9e9e"}
    sv = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H+56:.0f}" '
          f'font-family="sans-serif"><rect width="100%" height="100%" fill="white"/>', "<defs>"
          + "".join(f'<marker id="{k}" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">'
                    f'<path d="M0,0 L6,3 L0,6 Z" fill="{c}"/></marker>' for k, c in mk.items()) + "</defs>"]
    for r in nodes.itertuples():
        sv.append(f'<path d="{path(r.geometry)}" fill="{col[getattr(r, cls)]}" stroke="white" stroke-width="0.8"/>')
    for g in prov.geometry:
        sv.append(f'<path d="{path(g)}" fill="none" stroke="black" stroke-width="1.3"/>')
    zf = OUT / f"zones_{v}.gpkg"
    if zf.exists():  # proposed provinces (South Punjab, Bahawalpur, Hazara): dashed magenta
        zz = gpd.read_file(zf)
        for code in ["PK-SP", "PK-HZ"]:
            col_ = "province_alt_southpunjab" if code == "PK-SP" else "province_alt_hazara"
            sv.append(f'<path d="{path(zz[zz[col_] == code].union_all())}" fill="none" stroke="#c51b7d" '
                      f'stroke-width="2.2" stroke-dasharray="7,4"/>')
        sv.append(f'<path d="{path(zz[zz.zone == "BW"].union_all())}" fill="none" stroke="#c51b7d" '
                  f'stroke-width="1.4" stroke-dasharray="2,3"/>')
    DASH = 'stroke-dasharray="5,3"'
    rp = {r.node: r.geometry.representative_point() for r in nodes.itertuples()}

    def line(f, t, colour, m, width=1.4, dash=""):
        (a, b), (c, d) = xy(rp[f].x, rp[f].y), xy(rp[t].x, rp[t].y)
        sv.append(f'<line x1="{a:.1f}" y1="{b:.1f}" x2="{c:.1f}" y2="{d:.1f}" stroke="{colour}" '
                  f'stroke-width="{width}" {dash} marker-end="url(#{m})"/>')
        return (a + c) / 2, (b + d) / 2

    for r in links.itertuples():
        if r.from_node in rp and isinstance(r.to_node, str) and r.to_node in rp:
            riv = r.link_type == "river"
            if review:
                if riv:
                    line(r.from_node, r.to_node, mk["g"], "g", 1.0)
            else:
                line(r.from_node, r.to_node, mk["a" if riv else "b"], "a" if riv else "b", 1.4, "" if riv else DASH)
    if review:
        for r in rev.itertuples():
            if isinstance(r.ldd_alt_node, str) and r.ldd_alt_node in rp:
                line(r.from_node, r.ldd_alt_node, mk["p"], "p", 1.8, DASH)
            mx, my = line(r.from_node, r.to_node, mk["r"], "r", 3.0)
            sv.append(f'<text x="{mx:.1f}" y="{my-4:.1f}" font-size="10" fill="{mk["r"]}" font-weight="bold" '
                      f'stroke="white" stroke-width="2.5" paint-order="stroke">{r.ldd_share_to_DOWN:.2f}</text>')
    elif "cities" in nodes:
        for c, (lon, lat) in CITIES.items():
            a, b = xy(lon, lat)
            sv.append(f'<circle cx="{a:.1f}" cy="{b:.1f}" r="3" fill="black"/>'
                      f'<text x="{a+5:.1f}" y="{b+3:.1f}" font-size="9" font-style="italic" '
                      f'stroke="white" stroke-width="2" paint-order="stroke">{c}</text>')
    for n, p in rp.items():
        a, b = xy(p.x, p.y)
        sv.append(f'<text x="{a:.1f}" y="{b:.1f}" font-size="9" text-anchor="middle" '
                  f'stroke="white" stroke-width="2.5" paint-order="stroke">{n}</text>')
    lg = [("river_basin", "river-basin node"), ("canal_fed", "canal-fed node"),
          ("city", "city node"), ("closed_basin", "closed/coastal basin")]
    if cls == "node_class":
        lg.append(("transboundary", "transboundary node"))
    for k, (t, lab) in enumerate(lg):
        sv.append(f'<rect x="{10+k*150}" y="{H+12}" width="14" height="14" fill="{col[t]}"/>'
                  f'<text x="{28+k*150}" y="{H+24}" font-size="12">{lab}</text>')
    note = ("red: river link to review (label = share of CWatM outflow following DOWN), purple dashed: main "
            "CWatM alternative, grey: other river links") if review else \
        "blue: river DOWN, orange dashed: canal link, dots: approx. city points"
    if zf.exists():
        note += "; magenta dashed: proposed South Punjab / Hazara, dotted: Bahawalpur"
    sv.append(f'<text x="10" y="{H+48}" font-size="12">{note}</text></svg>')
    name = f"map_links_review_{v}.svg" if review else f"map_nodes_{v}.svg"
    (OUT / name).write_text(chr(10).join(sv), encoding="utf-8")


if __name__ == "__main__":
    import sys

    if "--version" in sys.argv:
        set_version(sys.argv[sys.argv.index("--version") + 1])
    if "--map" in sys.argv:
        plot_map()
        if (OUT / f"links_review_{VERSION}.csv").exists():
            plot_map(review=True)
    else:
        main(VERSION)
