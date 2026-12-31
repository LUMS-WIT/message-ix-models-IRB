Quick start
***********

This page takes you to one solved energy scenario. Complete :doc:`install` first.

1. Solve a scenario
===================

Make a folder for your work and run the command there:

.. code-block:: bash

   mkdir my-work
   cd my-work
   mix-models pakistan energy run quickstart --report

The first run reads the input workbook into a database and took about one minute on an Apple laptop.
The log is long and contains warnings that do not stop the run. Look for the line that starts with ``{'id':``

.. code-block:: text

   {'id': 'quickstart', ..., 'status': 'solved', 'flags': 0, 'objective': 24283.037109375, ...}

``solved`` means that it worked. The objective is the total cost that the model minimises.
With the versions in :doc:`install`, it should be close to 24,283.0. If you see something else, go to :doc:`troubleshooting`.

2. Look at the outputs
======================

.. code-block:: bash

   mix-models pakistan energy summary

This prints solar, storage, coal, gas, total generation and the objective for every scenario that you have solved.
The files are in ``pakistan/energy/quickstart`` inside your work folder. :doc:`outputs` explains each file.

.. note:: ``quickstart`` is for learning. It uses the inputs of Current Measures, with conflicting limits repaired,
   so its numbers differ from the paper. For the published scenarios, see :ref:`pak-published`.

Next steps
==========

- :ref:`Make your own scenario <pak-own>`
- :doc:`Understand the structure of the models <structure>`
- :doc:`Run NEST-Indus <nest>`
