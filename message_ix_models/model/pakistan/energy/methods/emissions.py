"""Accounting of CO2 by end-use sector."""


def add_sector_accounting(scenario):
    """Account CO2 of industry, transport and buildings as separate emissions.

    Limits by sector need these. Each sector gets a relation, a technology and
    an emission type copied from those of total CO2.
    """
    with scenario.transact("Add accounting of CO2 emissions by sector"):
        for sec in ["CO2_ind", "CO2_trp", "CO2_r_c"]:
            tec, emi = f"{sec}_TCE", f"TCE_{sec}"
            scenario.add_set("technology", tec)
            scenario.add_set("type_emission", emi)
            scenario.add_set("emission", emi)
            scenario.add_set("cat_emission", [emi, emi])

            for par in ["relation_lower", "relation_upper"]:
                df = scenario.par(par, filters={"relation": "CO2_Emission"})
                scenario.add_par(par, df.assign(relation=sec))

            df = scenario.par(
                "relation_activity",
                filters={"technology": "CO2_TCE", "relation": "CO2_Emission"},
            )
            scenario.add_par(
                "relation_activity", df.assign(relation=sec, technology=tec)
            )
            df = scenario.par(
                "emission_factor", filters={"technology": "CO2_TCE", "emission": "TCE"}
            )
            scenario.add_par("emission_factor", df.assign(technology=tec, emission=emi))
