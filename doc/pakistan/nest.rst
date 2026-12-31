Run NEST-Indus
**************

Complete :doc:`install` first. :doc:`structure` explains what the model contains.

.. warning:: NEST-Indus is under development. Check your results against observations before you use them.

1. Write your settings file
===========================

The default settings contain folders from the developers' computer. Save your own as ``my_nest.yaml``:

.. code-block:: yaml

   platform:
     path: ./nest_db/default
     gams_dir: null
   report:
     output_dir: ./nest_reports/{code}

``gams_dir: null`` uses the GAMS on your ``PATH``.
Keep ``{code}`` as it is: the model replaces it with the code of the basin.

2. Check the inputs
===================

These commands do not build or solve anything. The first lists the input files and where each can come from:

.. code-block:: bash

   mix-models multisector-pak --config my_nest.yaml --set basin.code=IRBP data
   mix-models multisector-pak --config my_nest.yaml --set basin.code=IRBP check

The second should report ``0 required file(s) missing``.
Options such as ``--config`` and ``--set`` go before the command name.

3. Run
======

Build the national energy model once for each database:

.. code-block:: bash

   mix-models multisector-pak --config my_nest.yaml build-energy

Then build, solve and report the model with 49 nodes:

.. code-block:: bash

   mix-models multisector-pak --config my_nest.yaml --set basin.code=IRBP --set nexus.context.crop_demand_enabled=true run -s my_first_run

The scenario is saved as ``my_first_run_IRBP``. For the version with 24 nodes, leave out ``--set basin.code=IRBP``.

The time depends on the computer. On an Apple laptop with 16 GB of memory, this model took about 5 minutes to build, calibrate and solve.
An earlier recorded run took 52 minutes for the same steps, and 16 more to report and export.
Close other programs, because the database and GAMS together can fill 16 GB of memory.

.. note:: Food demand is not calibrated yet. Food that the basin cannot grow is imported at a high placeholder price,
   and this price makes up almost all of the total cost. Do not use the total cost of a run with food demand as a result.

.. _pak-nest-outputs:

4. Read the outputs
===================

Each scenario has a folder in the ``output_dir`` of your settings file:

.. list-table::
   :header-rows: 1
   :widths: 35 65

   * - File
     - Content
   * - ``report_<scenario>.pdf``
     - Charts, maps and checks by theme
   * - ``results_regions.csv``
     - Pakistan, the upstream countries and the whole basin
   * - ``results_nodes.csv``
     - The same quantities for each node
   * - ``river_balance_check.csv``
     - Check of the river water balance
   * - ``calibration_log.csv``
     - Inputs that were repaired before solving

Change a setting
================

Every assumption is in :pak:`message_ix_models/project/multisector_pak/config.yaml`, with a comment that explains it.
Do not edit that file. Put what you want to change in your own file, or change one value for one run with ``--set``.

.. list-table::
   :header-rows: 1
   :widths: 42 18 40

   * - Setting
     - Default
     - Choices or meaning
   * - ``basin.code``
     - ``IRB``
     - ``IRB`` (24 nodes) or ``IRBP`` (49 nodes)
   * - ``nexus.rcp``
     - ``2p6``
     - Climate: ``2p6``, ``7p0`` or ``no_climate``
   * - ``nexus.rel``
     - ``low``
     - Reliability of the water supply: ``low``, ``med`` or ``high``
   * - ``nexus.sdg``
     - ``baseline``
     - ``baseline``, or a policy set that adds environmental flows
   * - ``nexus.context.crop_demand_enabled``
     - ``false``
     - Include food demand and food imports
   * - ``nexus.context.fossil_gw_accounting``
     - ``true``
     - Report fossil groundwater separately
   * - ``nexus.context.external_electricity_cost``
     - by country
     - Price of electricity in the upstream countries, USD/kWh

A low reliability means that *more* water is assumed to be available:
``low``, ``med`` and ``high`` are the 50th, 30th and 10th percentiles of availability.

For example, a warmer climate for one run:

.. code-block:: bash

   mix-models multisector-pak --config my_nest.yaml --set basin.code=IRBP --set nexus.rcp=7p0 run -s warm

The same in a file that you can keep with the outputs:

.. code-block:: yaml

   basin:
     code: IRBP
   nexus:
     rcp: "7p0"

To see the settings that a run would use, replace ``run -s warm`` with ``config``.

Change inputs without building again
====================================

.. code-block:: bash

   mix-models multisector-pak --config my_nest.yaml --set basin.code=IRBP clone -s my_first_run_IRBP -t my_test_IRBP

Edit the copy in Python, as in any `MESSAGEix scenario <https://docs.messageix.org/en/latest/tutorials.html>`__, and close the database.
Then solve and compare:

.. code-block:: bash

   mix-models multisector-pak --config my_nest.yaml --set basin.code=IRBP solve -s my_test_IRBP
   mix-models multisector-pak --config my_nest.yaml --set basin.code=IRBP compare -s my_first_run_IRBP -s my_test_IRBP

All commands
============

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Command
     - What it does
   * - ``data``
     - Lists the input files and shows which are missing
   * - ``check``
     - Checks the inputs, or a built scenario with ``-s NAME``, and writes a PDF
   * - ``build-energy``
     - Reads and solves the national energy model
   * - ``run -s NAME``
     - Builds, calibrates, solves and reports
   * - ``build -s NAME``
     - Builds and calibrates only
   * - ``solve -s NAME``
     - Solves a built scenario
   * - ``report -s NAME``
     - Writes the report again; ``--theme water`` limits it to one theme
   * - ``compare -s A -s B``
     - Compares solved scenarios
   * - ``clone -s A -t B``
     - Copies a scenario
   * - ``export -s NAME``
     - Writes all inputs to Excel
   * - ``list``
     - Lists the scenarios in the database
   * - ``config``
     - Prints the settings in use

Use the full name, with ``_IRBP``, in every command except ``run`` and ``build``.
Add ``--help`` to a command to see its options.
