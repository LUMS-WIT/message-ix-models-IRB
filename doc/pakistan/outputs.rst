Read the outputs
****************

Where the files are
===================

Energy runs are saved in ``pakistan/energy/<id>`` inside the folder where you ran the command.
To choose another folder, put ``--out`` before the command name:

.. code-block:: bash

   mix-models pakistan energy --out my_results run quickstart

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - File
     - Content
   * - ``indicators.csv``
     - Main quantities by year
   * - ``flags.csv``
     - Warnings and errors from the checks
   * - ``MESSAGEix-Pakistan_<id>_<id>.xlsx``
     - Full report, with ``--report``
   * - ``parameters.csv``, ``consistency.csv``
     - Every value that the scenario or the repairs changed
   * - ``traceback.txt``
     - Full error message, if the run failed

The folder ``pakistan/energy`` also holds ``run_log.csv``, with one line for each run, and the database.
You can use another database with ``--db``.

NEST-Indus writes to the report folder in your settings file. See :ref:`pak-nest-outputs`.

Load a report in Python
=======================

Reports follow the `IAMC format <https://pyam-iamc.readthedocs.io/en/stable/data.html>`__:
one row for each variable, one column for each year.

.. code-block:: python

   import pyam

   df = pyam.IamDataFrame(
       "pakistan/energy/quickstart/MESSAGEix-Pakistan_quickstart_quickstart.xlsx"
   )

   power = df.filter(variable="Secondary Energy|Electricity|*", region="R12_PAK")
   print(power.timeseries())

   ax = power.filter(year=range(2025, 2051)).plot(color="variable")
   ax.figure.savefig("power.png", bbox_inches="tight")

Points to watch
===============

- **Region.** Use ``R12_PAK``. The report also has a ``World`` region, left over from the global reporting code.
- **Units.** Energy is in PJ per year. Divide by 3.6 to get TWh.
- **Variable names.** List them with ``df.variable``.

The `pyam tutorials <https://pyam-iamc.readthedocs.io/en/stable/tutorials.html>`__ show how to combine scenarios and make other charts.
