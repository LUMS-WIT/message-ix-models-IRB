Install
*******

One installation serves both models.

1. Install what Python cannot
=============================

- **Python 3.12** and **git**.
- `Git LFS <https://git-lfs.com>`__, which downloads the large data files.
- **Java**, which the model database uses. `Eclipse Temurin <https://adoptium.net>`__ is a free build.
- **GAMS** with a licence: `download <https://www.gams.com/download/>`__, `academic licences <https://www.gams.com/academics/>`__.
  The demo licence has a size limit that these models exceed.

For NEST-Indus, use a computer with at least 16 GB of memory.

Check that each program is found. Every command should print a version or a help text:

.. code-block:: bash

   python3 --version
   git lfs version
   java -version
   gams

The `installation guide of MESSAGEix <https://docs.messageix.org/en/latest/install.html>`__ has more detail on Java and GAMS.

2. Get the models
=================

On macOS and Linux:

.. code-block:: bash

   git lfs install
   git clone https://github.com/LUMS-WIT/message-ix-models-IRB.git
   python3.12 -m venv pak-env
   source pak-env/bin/activate
   pip install -e "./message-ix-models-IRB[report]" "message_ix==3.11.1" "ixmp==3.11.1" "ixmp4==0.14.0" "sqlalchemy<2.1" pytest

On Windows, in PowerShell:

.. code-block:: powershell

   git lfs install
   git clone https://github.com/LUMS-WIT/message-ix-models-IRB.git
   py -3.12 -m venv pak-env
   pak-env\Scripts\Activate.ps1
   pip install -e "./message-ix-models-IRB[report]" "message_ix==3.11.1" "ixmp==3.11.1" "ixmp4==0.14.0" "sqlalchemy<2.1" pytest

Keep the version numbers: these versions were tested together.
``pytest`` is in the list because ``mix-models`` does not start without it.

.. note:: Do not install ``message-ix-models`` from PyPI. That package does not contain the models of Pakistan.

3. Check
========

.. code-block:: bash

   mix-models pakistan energy list

This prints the names of the supplied scenarios.
The warning that ``message_data is not installed`` is normal: that package is not needed.

Next: :doc:`quickstart`.
