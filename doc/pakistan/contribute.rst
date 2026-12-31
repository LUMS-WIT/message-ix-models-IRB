Cite, ask and contribute
************************

Cite
====

If you use **MESSAGEix-Pakistan**, please cite the study:

   Yaseen, A., Awais, M., Niazi, H., Bint Khalil, J., Manzoor, T., & Muhammad, A. (2026).
   Decarbonization pathways and equity implications of Pakistan's climate ambition.
   *Environmental Research Letters*, 22, 014008. https://doi.org/10.1088/1748-9326/aed177

.. code-block:: bibtex

   @article{yaseen2026pakistan,
     title   = {Decarbonization pathways and equity implications of {Pakistan's} climate ambition},
     author  = {Yaseen, Arfa and Awais, Muhammad and Niazi, Hassan and {Bint Khalil}, Joudat and Manzoor, Talha and Muhammad, Abubakr},
     journal = {Environmental Research Letters},
     volume  = {22},
     pages   = {014008},
     year    = {2026},
     doi     = {10.1088/1748-9326/aed177}
   }

If you use the exact version of the paper, cite its archive as well: https://doi.org/10.5281/zenodo.24577375

**NEST-Indus** has no publication of its own yet. Please cite this repository and the two papers it builds on:

   Vinca, A., Parkinson, S., Byers, E., Burek, P., Khan, Z., Krey, V., et al. (2020).
   The NExus Solutions Tool (NEST) v1.0: an open platform for optimizing multi-scale energy-water-land system transformations.
   *Geoscientific Model Development*, 13, 1095-1121. https://doi.org/10.5194/gmd-13-1095-2020

   Awais, M., Vinca, A., Byers, E., Frank, S., Fricko, O., Boere, E., et al. (2024).
   MESSAGEix-GLOBIOM nexus module: integrating water sector and climate impacts.
   *Geoscientific Model Development*, 17, 2447-2469. https://doi.org/10.5194/gmd-17-2447-2024

Both models use the **MESSAGEix framework**:

   Huppmann, D., Gidden, M., Fricko, O., Kolp, P., Orthofer, C., Pimmer, M., et al. (2019).
   The MESSAGEix Integrated Assessment Model and the ix modeling platform (ixmp):
   An open framework for integrated and cross-cutting analysis of energy, climate, the environment, and sustainable development.
   *Environmental Modelling & Software*, 112, 143-156. https://doi.org/10.1016/j.envsoft.2018.11.012

The report of the energy model is adapted from the reporting code of MESSAGEix-GLOBIOM for the ENGAGE project.

MESSAGEix-Pakistan was supported by the European Commission Directorate-General for Climate Action under the COMMITTED project
(Service Contract No. 14020241/2022/884157/SER/CLIMA.A.2).

Ask or report
=============

Open an issue on `GitHub <https://github.com/LUMS-WIT/message-ix-models-IRB/issues>`__.
For an error, include the command, the last 30 lines of output and the result of ``message-ix show-versions``.

Propose a change
================

1. Fork the repository and create a branch.
2. Make one change at a time. Give the source, year and unit of new data.
3. Solve at least one scenario before and after, and give both objectives in the pull request.
4. Run the tests: ``pip install pytest-cov``, then ``pytest message_ix_models/tests/model/pakistan``.
5. Update the page of this guide that describes what you changed. The pages are in :pak:`doc/pakistan`.

Please keep these out of the repository: passwords, folder names from your own computer, databases, output files
and data that you may not share.
:doc:`/develop` has the conventions for code in this package.
Changes that are useful for every country belong in the
`main repository <https://github.com/iiasa/message-ix-models>`__ of ``message-ix-models``.

Preview this guide
==================

In the ``message-ix-models-IRB`` folder:

.. code-block:: bash

   pip install sphinx sphinx-rtd-theme sphinxcontrib-bibtex
   sphinx-build -b html doc doc/_build/html

Open ``doc/_build/html/pakistan/index.html`` in a browser.
The first build takes several minutes, and warnings about other pages are normal.
