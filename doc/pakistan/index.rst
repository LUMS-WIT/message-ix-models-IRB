Pakistan: energy, water and land
********************************

This guide shows how to install, run and change two linked models of Pakistan, and how to adapt them to another place.
You do not need to know MESSAGEix to begin.

.. list-table::
   :header-rows: 1
   :widths: 20 40 40

   * -
     - MESSAGEix-Pakistan
     - NEST-Indus
   * - Covers
     - National energy system
     - Water, crops and irrigation in the Indus basin, linked to the energy system
   * - Places
     - One: Pakistan
     - 24 or 49 parts of the basin
   * - Command
     - ``mix-models pakistan energy``
     - ``mix-models multisector-pak``
   * - Time for one run
     - About one minute
     - Several minutes to more than one hour
   * - Status
     - Published
     - Under development

.. toctree::
   :maxdepth: 1
   :hidden:

   install
   quickstart
   structure
   scenarios
   data
   outputs
   nest
   adapt
   troubleshooting
   glossary
   contribute

Where to start
==============

.. list-table::
   :widths: 50 50

   * - I am new here
     - :doc:`install`, then :doc:`quickstart`
   * - I want to understand the models
     - :doc:`structure`
   * - I want the scenarios of the published paper
     - :ref:`pak-published`
   * - I want to test my own assumption
     - :ref:`pak-own`
   * - I want to change a demand, a cost or a limit
     - :ref:`pak-parameters`
   * - I want to find or update input data
     - :doc:`data`
   * - I want to work on water and irrigation
     - :doc:`nest`
   * - I want to use this for another country or basin
     - :doc:`adapt`
   * - Something went wrong
     - :doc:`troubleshooting`

Where things are
================

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Place
     - What it holds
   * - `message-ix-models-IRB <https://github.com/LUMS-WIT/message-ix-models-IRB>`__
     - The current version of both models, their input data and this guide
   * - `Multi-IAM-Pakistan <https://github.com/LUMS-WIT/Multi-IAM-Pakistan>`__
     - The version used in the published paper, with GCAM-Pakistan. It is kept as it was and is archived at https://doi.org/10.5281/zenodo.24577375
   * - `docs.messageix.org <https://docs.messageix.org>`__
     - The MESSAGEix framework: equations, parameters and tutorials

The models are a part of :mod:`message_ix_models`, so the rest of this site applies to them too.
Useful pages are :doc:`/cli`, :doc:`/data` and :doc:`/water/index`.
