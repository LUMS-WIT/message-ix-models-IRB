Troubleshooting
***************

Find the message or symptom, then try the fix.
If yours is not here, see :doc:`contribute` for how to ask.

Installation
============

Java or a JVM is not found
   Install a Java Development Kit and set ``JAVA_HOME`` to its folder. Open a new terminal afterwards.

GAMS is not found
   Add the GAMS folder to your ``PATH``. For NEST-Indus you can set ``platform.gams_dir`` instead.

An error from ``ixmp4`` or ``sqlalchemy`` when ``ixmp`` is imported
   The versions are too new for ``ixmp`` 3.11.1. Repeat the ``pip install`` command in :doc:`install` in a new environment.

``No such command 'pakistan'``
   Python is using another copy of ``message-ix-models``. Activate ``pak-env``, or repeat the ``pip install`` command.

``KeyError: 'message_ix_models.testing.cli'``
   Run ``pip install pytest``.

``FileNotFoundError`` for ``default_en.txt`` or ``constants_en.txt``
   The units package has saved the path of an environment that no longer exists.
   Create a new folder and set the variable ``IAM_UNITS_CACHE`` to its path.

An ``.xlsx``, ``.parquet`` or ``.xz`` file cannot be read
   It may be a Git LFS placeholder. Run ``git lfs install`` and ``git lfs pull`` in the ``message-ix-models-IRB`` folder.

Running
=======

The database is locked or in use
   Another program has it open. Close it there with ``mp.close_db()``, or restart that notebook's kernel.

``AttributeError: 'NoneType' object has no attribute 'IxException'`` at the very end
   This appears while Python closes the database, after the files have been written.
   If the line above says ``'status': 'solved'``, ignore it.

Many warnings about ``bound_total_capacity_lo but NO output rows``
   These come from checks on the solar technologies. They do not stop the run.

``Rooftop solar needs a data workbook``
   The scenario uses rooftop solar, whose data are not supplied. See :ref:`pak-solar`.

``unknown settings``
   A setting in the scenario file is misspelt or does not exist. See :ref:`pak-settings`.

``java.lang.OutOfMemoryError`` in NEST-Indus
   Use a separate, small database for each study by changing ``platform.path``, and close other programs.
   The limit on Java memory is set in ``platform.jvmargs``.

No solution
===========

*Infeasible* means that no answer meets all the limits. It usually comes from the data.

1. For a published scenario, use the equations of ``message_ix`` 3.9.0: see :ref:`pak-published`.
2. Undo your last change and run again, to confirm that it is the cause.
3. Look at ``flags.csv`` and ``consistency.csv`` in the output folder.
4. Compare the lower and upper limits of the technology you changed.
   A lower limit above an upper limit, or above what the installed capacity can produce, is a common reason.
5. For NEST-Indus, run ``check -s NAME`` and fix every ``FAIL``.

Different numbers
=================

- Check the versions with ``message-ix show-versions``.
  The equations of ``message_ix`` 3.9.0 and 3.11.1 give different solutions.
- Check the workbook. One changed cell can change the solution.
- Two solutions can have the same total cost and a different mix of technologies. Compare the objective first.
