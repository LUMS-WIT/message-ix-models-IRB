Adapt to another country or basin
*********************************

Nobody has yet moved these models to another place from start to finish.
This page lists what you would replace and what is known to be specific to Pakistan.

Another country: the energy model
=================================

The framework, the modules and the report can be reused. The data cannot.

1. **Start from a regional model.** MESSAGEix-Pakistan was made from the South Asia region of MESSAGEix-GLOBIOM.
   For a first model from scratch, follow the `MESSAGEix tutorials <https://docs.messageix.org/en/latest/tutorials.html>`__.
2. **Make your own base workbook** and name it as ``base`` in your scenario files. You need national demand, existing plants, costs, resources and planned projects.
   :doc:`data` shows where each goes.
3. **Reproduce the base year.** Compare generation, fuel use and capacity with national statistics before you run a scenario.
4. **Change the code that names Pakistan.** In :pak:`message_ix_models/model/pakistan/energy`:

   .. list-table::
      :header-rows: 1
      :widths: 40 60

      * - File
        - What to change
      * - ``config.py``
        - Node, model name, base workbook and solar stock
      * - ``methods/solar_sensitivity.py``
        - Node and solar assumptions

   The regions of the report are in :pak:`message_ix_models/data/pakistan/energy/reporting`.
5. **Review the values marked** ``ASSUMPTION`` in the code. They were set for Pakistan.

Another river basin: NEST
=========================

The basin is a setting, and most water and land inputs can be built from global data.
National data are still needed for the energy model, irrigation withdrawals and canals.

:pak:`message_ix_models/project/multisector_pak/DATA_REQUIREMENTS.md` lists every file, its global source,
the ten steps, and the code that is still specific to the Indus.
To see which files a new basin lacks, replace ``XYZ`` with your basin code:

.. code-block:: bash

   mix-models multisector-pak --config my_nest.yaml --set basin.code=XYZ data

If you adapt a model, please :doc:`tell us <contribute>` what you had to change.
