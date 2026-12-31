Structure of the models
***********************

Both models find the cheapest way to meet given demands within technical, resource and policy limits.
They use the equations of MESSAGEix, which are documented with the
`framework <https://docs.messageix.org/en/latest/model/MESSAGE/model_core.html>`__.
What is specific to Pakistan is the data and the modules described here.

MESSAGEix-Pakistan
==================

.. list-table::
   :widths: 30 70

   * - Places
     - One node, ``R12_PAK``
   * - Model years
     - 2025 to 2060 in steps of five years, then 2070
   * - Historical data
     - Up to 2020
   * - Time within a year
     - None: each year is one period
   * - Unit of energy
     - GWa in the model, PJ per year in the report
   * - Population and economy
     - SSP2

It was made by downscaling the South Asia region of :doc:`MESSAGEix-GLOBIOM </global/index>`.

From resource to demand
-----------------------

Energy moves through *levels*. A technology takes a commodity from one level and delivers one at another:

.. code-block:: text

   resource  ->  primary  ->  secondary  ->  final  ->  useful
   coal in       mined        electricity    delivered  heat, light,
   the ground    coal         and fuels      energy     transport

   import and export add or remove commodities along the way

.. list-table::
   :header-rows: 1
   :widths: 25 35 40

   * - Step
     - What happens
     - Example technologies
   * - To primary
     - Extraction
     - ``coal_extr``, ``gas_extr_1``
   * - To secondary
     - Power plants, refineries, hydrogen
     - ``coal_ppl``, ``gas_cc``, ``hydro_lc``, ``nuc_hc``, ``solar_pv_ppl``, ``wind_ppl``, ``ref_hil``, ``h2_elec``
   * - To final
     - Transmission and distribution
     - ``elec_t_d``, ``gas_t_d``
   * - To useful
     - Use by homes, industry and transport
     - ``elec_rc``, ``gas_i``, ``foil_trp``, ``elec_trp``

Seven useful demands drive the model:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Commodity
     - Demand
   * - ``rc_therm``
     - Heat in homes and commerce, including cooking
   * - ``rc_spec``
     - Electricity for lighting and appliances in homes and commerce
   * - ``i_therm``
     - Heat in industry
   * - ``i_spec``
     - Electricity for machines in industry
   * - ``i_feed``
     - Fuels used as raw material in industry
   * - ``transport``
     - Transport
   * - ``non-comm``
     - Firewood and other fuel that is not bought

*Relations* are limits that join several technologies. The model uses them for the reserve margin,
for the curtailment of solar and wind, and for emission limits.

One base, many scenarios
------------------------

There is one **base**: an Excel workbook with every input of the model.
A **scenario** is a short YAML file that lists only what differs from the base. Long tables are in CSV files next to it.

.. code-block:: text

   base workbook  +  scenario.yaml  +  tables.csv   ->  scenario in the database  ->  outputs

So the difference between two scenarios can be read in a few lines, and anyone with the files can reproduce them.
:doc:`scenarios` shows how. ``mix-models pakistan energy run`` does the following:

1. Reads the base into a database. This happens once, and again if the workbook changes.
2. Copies that base and applies the modules below, in this order.
3. Checks the scenario, solves it with GAMS, and checks the solution.
4. Writes the output files.

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Module
     - What it does
   * - ``sector_emissions``
     - Counts CO2 of industry, transport and buildings separately, so that each can be limited
   * - ``parameters``
     - Changes any parameter of the base, from the YAML file or a CSV file
   * - ``reserve_margin``
     - Requires capacity above peak demand
   * - ``rooftop``
     - Adds rooftop solar as technologies separate from utility-scale solar. This and the next three are optional and need extra data: see :ref:`pak-solar`
   * - ``solar``
     - Sets the solar stock in 2025, its growth, the yearly limit on installation and the technical potential
   * - ``offgrid``
     - Adds solar that serves its owner without feeding the grid
   * - ``flexibility``
     - Sets the cost of storage and a minimum amount of it
   * - ``fuels``
     - Adds a cost to coal and gas
   * - ``consistency``
     - Finds limits that contradict each other, repairs them and lists every change

NEST-Indus
==========

NEST-Indus starts from the energy model and adds the water and land of the Indus basin.
It follows the Nexus Solutions Tool (`Vinca et al., 2020 <https://doi.org/10.5194/gmd-13-1095-2020>`__) and uses the
:doc:`water module </water/index>` of MESSAGEix-GLOBIOM (`Awais et al., 2024 <https://doi.org/10.5194/gmd-17-2447-2024>`__).

.. list-table::
   :header-rows: 1
   :widths: 30 35 35

   * -
     - ``IRB``
     - ``IRBP``
   * - Nodes
     - 24
     - 49: 37 in Pakistan, 12 upstream in India, Afghanistan and China
   * - Divided by
     - River drainage
     - River drainage and province
   * - Canal-fed areas outside the drainage, such as Bahawalpur, Karachi and Thar
     - Left out
     - Included
   * - Use it for
     - Comparison with earlier work
     - New work, and any question about provinces

How water and energy meet
-------------------------

.. code-block:: text

   rivers, groundwater,    ->  canals, pumps,   ->  farms, cities, villages,
   dams, desalination          treatment            industry, power plants
                                   ^                          |
                                   |  electricity             |  cooling water
                                   +---- national energy model <

In Pakistan, pumping, treatment and distribution take electricity from the national energy model, and power plants need cooling water.
The upstream countries have no energy model here. Their water sector buys electricity at a fixed price for each country.

What it does not represent yet
------------------------------

- Seasons: each period is one representative year, so dams do not fill and empty.
- The Indus Waters Treaty and the 1991 Water Apportionment Accord.
- Food demand from FABLE-Pakistan.

Where the code and data are
===========================

.. code-block:: text

   message_ix_models/
   |-- model/
   |   |-- pakistan/
   |   |   |-- cli.py               the command "mix-models pakistan"
   |   |   `-- energy/
   |   |       |-- config.py        settings, defaults and their sources
   |   |       |-- build.py         workbook to database
   |   |       |-- run.py           one scenario from start to end
   |   |       |-- modules/         one file for each module above
   |   |       |-- methods/         the calculations that the modules use
   |   |       |-- checks/          checks before and after solving
   |   |       `-- report/          report in the IAMC format
   |   `-- water/                   water and land technologies
   |-- project/
   |   `-- multisector_pak/         the command "mix-models multisector-pak"
   |       |-- config.yaml          every NEST-Indus setting
   |       |-- workflow.py          build and solve
   |       |-- calibration.py       repairs of conflicting inputs
   |       `-- report/              PDF and CSV reports
   `-- data/
       |-- pakistan/energy/         base workbook, scenarios, report settings
       `-- water/                   water, crop and basin data
