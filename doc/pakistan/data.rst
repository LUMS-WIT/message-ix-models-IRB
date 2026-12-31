Input data
**********

Find a file
===========

The energy data are in :pak:`message_ix_models/data/pakistan/energy`:

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - File
     - Content
   * - ``MESSAGEix-Pakistan-CurrentMeasures-SSP2.xlsx``
     - The base: all inputs of the energy model
   * - ``MESSAGEix-Pakistan-CurPol.xlsx``
     - The energy model used by NEST-Indus
   * - ``scenarios``
     - The supplied scenarios: YAML and CSV files
   * - ``reporting``
     - Variable names, units and aggregates of the report

The water, crop and basin data are in :pak:`message_ix_models/data/water`.
:doc:`nest` shows how to list the files that a basin uses.

Find a parameter
================

Each sheet of the base is one MESSAGEix set or parameter. The name is the same as in the
`parameter definitions <https://docs.messageix.org/en/latest/model/MESSAGE/parameter_def.html>`__.

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - To change
     - Parameter
   * - Demand
     - ``demand``
   * - Investment, fixed and variable cost
     - ``inv_cost``, ``fix_cost``, ``var_cost``
   * - Fuel use and efficiency
     - ``input``, ``output``
   * - Capacity factor and lifetime
     - ``capacity_factor``, ``technical_lifetime``
   * - Existing plants
     - ``historical_new_capacity``, ``historical_activity``
   * - Limits on use, building and total capacity
     - ``bound_activity_up``, ``bound_new_capacity_up``, ``bound_total_capacity_up`` and their ``_lo`` versions
   * - Speed of growth
     - ``growth_activity_up``, ``growth_new_capacity_up``
   * - Emission limits
     - ``bound_emission``

To see the values of one parameter as a table, write it to a CSV file:

.. code-block:: bash

   mix-models pakistan energy export demand

Change a value
==============

**For a scenario, do not edit the workbook.** Put the change in the scenario file, as shown in :ref:`pak-parameters`.
The base then stays the same for everyone, and your change can be read and repeated.

**To correct or update the base itself:**

1. Work on a git branch.
2. Edit the workbook. Keep the column names, sheet names and units.
3. Run a scenario as usual. The model notices that the workbook has changed and reads it again.
4. Run the published scenarios again, because a new base changes all of them.

**To use a base of your own**, for example for another country, give its path in the scenario file:

.. code-block:: yaml

   base: my_workbook.xlsx

Before you trust the result
===========================

- Record the source of each new value, with its year and unit. A comment in the YAML file is a good place.
- If a lower limit is above an upper limit, the model has no solution.
  The ``consistency`` module repairs some of these conflicts and lists them in ``consistency.csv``.
