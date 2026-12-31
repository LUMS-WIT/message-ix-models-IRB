Scenarios
*********

Every scenario starts from the same base workbook. A YAML file lists what differs from it.

List the supplied scenarios with:

.. code-block:: bash

   mix-models pakistan energy list

.. list-table::
   :header-rows: 1
   :widths: 25 50 25

   * - Group
     - Content
     - Status
   * - ``published``
     - Current Measures, two NDC scenarios and Net Zero
     - Published
   * - ``examples``
     - ``quickstart``, ``fuel-price`` and ``transport-demand``
     - For learning

``run`` takes the name of a scenario, the name of a group, a YAML file or a folder of YAML files, and accepts several at once.

.. _pak-published:

Run the published scenarios
===========================

These are the scenarios of `Yaseen et al. (2026) <https://doi.org/10.1088/1748-9326/aed177>`__:

.. list-table::
   :header-rows: 1
   :widths: 25 45 30

   * - Name
     - Scenario
     - What differs from the base
   * - ``current-measures``
     - Current Measures (CM)
     - Nothing
   * - ``ndc-u``
     - NDC-Unconditional (NDC-U)
     - Limits on greenhouse gases; electricity up to 85% of transport
   * - ``ndc-c``
     - NDC-Conditional (NDC-C)
     - Tighter limits; electricity up to 90% of transport
   * - ``net-zero``
     - Net Zero (NZ)
     - Limits on greenhouse gases, on CO2 and on CO2 by sector; electricity up to 90% of transport

In the base, electricity can supply up to 70% of transport.
The files are in :pak:`message_ix_models/data/pakistan/energy/scenarios/published`. This is the content of ``ndc-u.yaml``:

.. code-block:: yaml

   id: ndc-u
   title: NDC-Unconditional (NDC-U)
   parameters:
     # Total greenhouse gases in tC: the limit in CO2-equivalent x 12/44
     bound_emission: ndc-u_bound_emission.csv
     # Largest share of electricity in transport; 0.7 in the base
     share_commodity_up:
       where: {shares: UE_transport_electric, year_act: [2030, 2035, 2040, 2045, 2050, 2055, 2060, 2070]}
       value: 0.85
   consistency: null

The four scenarios were solved with the equations of ``message_ix`` 3.9.0. With 3.11.1 they have no solution.
You do not need a second installation. Download the older equations once:

.. code-block:: bash

   pip download "message_ix==3.9.0" --no-deps
   python -m zipfile -e message_ix-3.9.0-py3-none-any.whl message_ix_3.9.0

Then point to them:

.. code-block:: bash

   mix-models pakistan energy run published --report --model-dir message_ix_3.9.0/message_ix/model

To confirm that your installation reproduces the model, compare the objective of each run:

.. list-table::
   :header-rows: 1
   :widths: 50 50

   * - Scenario
     - Objective
   * - ``current-measures``
     - 24,215.66
   * - ``ndc-u``
     - 24,206.09
   * - ``ndc-c``
     - 32,399.47
   * - ``net-zero``
     - 47,199.09

The original notebooks and the GCAM-Pakistan setup are in
`Multi-IAM-Pakistan <https://github.com/LUMS-WIT/Multi-IAM-Pakistan>`__. The scenarios here give the same objectives and reports as its workbooks.

.. _pak-own:

Make your own scenario
======================

No code has to change.

1. Write the file
-----------------

Save this as ``MORE_TRANSPORT.yaml`` in your work folder:

.. code-block:: yaml

   id: MORE_TRANSPORT
   title: 10 percent more transport demand from 2030
   parameters:
     demand:
       where: {commodity: transport, year: [2030, 2035, 2040, 2045, 2050, 2055, 2060, 2070]}
       multiply: 1.1

Everything else is as in ``quickstart``.
Give each scenario its own ``id``: the output folder has that name, and a second run with the same ``id`` replaces the first.

2. Check it, then solve it
--------------------------

.. code-block:: bash

   mix-models pakistan energy run MORE_TRANSPORT.yaml --no-solve
   mix-models pakistan energy run MORE_TRANSPORT.yaml

The first command builds and checks the scenario without solving it. The second gives an objective of about 24,401.9.
The file ``parameters.csv`` in the output folder lists every value that was changed.

A misspelt name stops the run and is named in the error:

.. code-block:: text

   parameters.demand: ['yaer'] not in ['node', 'commodity', 'level', 'year', 'time']

3. Compare
----------

.. code-block:: bash

   mix-models pakistan energy summary

The table has one row for each scenario in 2030, 2035 and 2050.
Read ``flags.csv`` in the output folder as well. It lists what the checks found.

.. _pak-parameters:

Change any parameter
====================

Under ``parameters``, name a MESSAGEix parameter and say how to change it. There are two ways.

**In the YAML file**, for a simple change. ``where`` selects rows. Then give one action:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Action
     - Effect on the selected rows
   * - ``value: 5``
     - Sets the value to 5
   * - ``multiply: 1.1``
     - Multiplies the value by 1.1
   * - ``add: 2``
     - Adds 2 to the value
   * - ``remove: true``
     - Removes the rows

Several changes to one parameter are written as a list and applied in order:

.. code-block:: yaml

   parameters:
     inv_cost:
       - {where: {technology: solar_pv_ppl}, multiply: 0.8}
       - {where: {technology: wind_ppl}, multiply: 0.9}

**In a CSV file**, for a table of values. Write the table of the base to a file:

.. code-block:: bash

   mix-models pakistan energy export demand

Edit ``demand.csv``, delete the rows that you did not change, and name the file in the scenario.
The path is relative to the YAML file:

.. code-block:: yaml

   parameters:
     demand: demand.csv

Rows with the same labels replace those of the base. Other rows are added.

The `parameter definitions <https://docs.messageix.org/en/latest/model/MESSAGE/parameter_def.html>`__ explain each parameter.
:doc:`data` lists those that are changed most often.

.. _pak-settings:

Settings
========

Settings that you leave out keep their default. Set a module to ``null`` to skip it.

.. list-table::
   :header-rows: 1
   :widths: 30 20 50

   * - Setting
     - Default
     - Meaning
   * - ``id``, ``title``
     - file name
     - Name and description
   * - ``parameters``
     - none
     - Changes to parameters of the base: see :ref:`pak-parameters`
   * - ``reserve_margin``
     - ``0.15``
     - Reserve capacity above peak demand
   * - ``fuels.coal_adder``, ``fuels.gas_adder``, ``fuels.from_year``
     - off
     - Extra cost of coal and gas supply, USD/kWa
   * - ``sector_emissions``
     - ``false``
     - Count CO2 by sector, so that ``bound_emission`` can limit ``TCE_CO2_ind``, ``TCE_CO2_trp`` and ``TCE_CO2_r_c``
   * - ``consistency.headroom``
     - ``1.2``
     - Margin used when conflicting limits are repaired
   * - ``solve_options``
     - none
     - Options passed to the solver
   * - ``base``
     - supplied base
     - Path of your own workbook, relative to the YAML file

.. _pak-solar:

Rooftop and off-grid solar
--------------------------

These settings model distributed solar separately from utility-scale solar.
They are used only if the scenario names ``rooftop``, ``solar``, ``offgrid`` or ``flexibility``. The others then take their default.

.. warning:: This part is preliminary. It needs a workbook of rooftop solar data that is **not supplied**.
   Give the path of your own as ``rooftop.calibration``, or in the environment variable ``PAKISTAN_VRE_CALIBRATION``.
   To ask about the data, see :doc:`contribute`.

.. list-table::
   :header-rows: 1
   :widths: 30 20 50

   * - Setting
     - Default
     - Meaning
   * - ``rooftop.calibration``
     - none
     - Path of the workbook of rooftop solar data
   * - ``rooftop.ssp``
     - ``SSP2``
     - Pathway used for the rooftop data
   * - ``rooftop.daytime_share``
     - ``0.35``
     - Largest share of a sector's specific electricity that rooftop solar can supply
   * - ``solar.utility_gw``
     - ``0.78``
     - Utility-scale solar in 2025, GW
   * - ``solar.rooftop_gw``
     - ``30``
     - All mapped panels in 2025, on and off the grid, GW
   * - ``solar.offgrid_share``
     - ``0.45``
     - Share of those panels that is off the grid
   * - ``solar.growth``
     - none
     - Yearly growth of new capacity, by start year
   * - ``solar.ceiling_gw``
     - none
     - Largest installation per year, GW
   * - ``solar.potential_gw``
     - none
     - Technical potential, GW
   * - ``offgrid.cf``, ``offgrid.growth``
     - ``0.16``, ``0.0``
     - Capacity factor and yearly growth of off-grid solar
   * - ``flexibility.level``
     - ``low``
     - ``low`` or ``high``: cost of storage, minimum storage and curtailment

The complete list of settings, with the source or assumption behind each default, is in
:pak:`message_ix_models/model/pakistan/energy/config.py`.
